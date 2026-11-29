"""Check that this computer is ready to run the cell; print what is missing and how to fix it.

Standard library only, so it runs on a fresh clone before ``uv sync``:

    python tools/check_setup.py

Exit code 0 when every required item is present, 1 otherwise. Items marked "optional" never fail
the check. See docs/user-guide/setup.md for the full setup.
"""

import os
import re
import shutil
import socket
import subprocess
import sys
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = REPO_ROOT / "models" / "yoloe-26s-seg-visual-fp32_openvino_model"
ENV_KEYS = ("AIRC_PLC_USER", "AIRC_PLC_PASSWORD")
PORTS = {4840: "OPC UA", 8081: "WebVisu", 11740: "PLC programming"}


@dataclass(frozen=True)
class Check:
    """One line of the report."""

    name: str
    ok: bool
    fix: str = ""  # what to do when not ok
    required: bool = True


def runtime_paths(runtime_yaml: str, environ: Mapping[str, str]) -> dict[str, Path]:
    """The ``executable`` and ``ide_executable`` paths of ``config/runtime.yaml`` (vars expanded).

    A tiny line parser, so the check needs no YAML library.
    """
    out: dict[str, Path] = {}
    for key in ("executable", "ide_executable"):
        m = re.search(rf"^{key}:\s*(.+?)\s*$", runtime_yaml, flags=re.MULTILINE)
        if m:
            value = m.group(1).strip().strip("'\"")
            value = re.sub(r"\$\{(\w+)\}", lambda g: environ.get(g.group(1), g.group(0)), value)
            out[key] = Path(value)
    return out


def env_file_keys(text: str) -> dict[str, str]:
    """``KEY=value`` pairs of a ``.env`` file (comments and blank lines skipped)."""
    pairs: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        pairs[key.strip()] = value.strip()
    return pairs


def check_env_file(path: Path) -> Check:
    """``.env`` exists and sets the soft-PLC user and password."""
    fix = "copy .env.example .env   (then pick any test user name and password)"
    if not path.is_file():
        return Check(".env with AIRC_PLC_USER / AIRC_PLC_PASSWORD", False, fix)
    keys = env_file_keys(path.read_text(encoding="utf-8"))
    ok = all(keys.get(k) for k in ENV_KEYS)
    return Check(".env with AIRC_PLC_USER / AIRC_PLC_PASSWORD", ok, fix)


def _firewall_inbound_allowed(executable: Path) -> bool | None:
    """True if an enabled inbound Allow rule exists for ``executable``; None if unknown."""
    if os.name != "nt":
        return None
    target = str(executable).replace("'", "''")
    script = (
        "Get-NetFirewallApplicationFilter | Where-Object { "
        f"[Environment]::ExpandEnvironmentVariables($_.Program) -eq '{target}' }} | "
        'Get-NetFirewallRule | ForEach-Object { "$($_.Enabled)|$($_.Action)|$($_.Direction)" }'
    )
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            check=False,
            timeout=60,
        ).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    return any(
        [p.strip() for p in line.split("|")] == ["True", "Allow", "Inbound"]
        for line in out.splitlines()
    )


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def run_checks() -> list[Check]:
    """All checks, in setup order."""
    checks: list[Check] = []
    checks.append(
        Check(
            f"Windows (this is {sys.platform})",
            os.name == "nt",
            "CODESYS Control Win and the deploy only run on Windows 10/11 x64",
        )
    )
    for tool, fix in (
        ("git", "winget install Git.Git"),
        ("uv", "winget install astral-sh.uv   (then open a new terminal)"),
    ):
        checks.append(Check(f"{tool} on PATH", shutil.which(tool) is not None, fix))
    checks.append(
        Check(
            "Python environment (.venv)",
            (REPO_ROOT / ".venv").is_dir(),
            "uv sync --group vision   (uv downloads Python 3.12 itself)",
        )
    )
    checks.append(
        Check(
            "UV_PROJECT_ENVIRONMENT not set",
            "UV_PROJECT_ENVIRONMENT" not in os.environ,
            "Remove-Item Env:UV_PROJECT_ENVIRONMENT   (or use python tools/uv_run.py ...)",
            required=False,
        )
    )
    runtime_yaml = (REPO_ROOT / "config" / "runtime.yaml").read_text(encoding="utf-8")
    paths = runtime_paths(runtime_yaml, os.environ)
    codesys_fix = (
        "install CODESYS V3.5 SP22 Patch 4 (64-bit) with the CODESYS Installer, "
        "add-on 'CODESYS SoftMotion' 4.20; see docs/user-guide/setup.md"
    )
    for key, label in (("ide_executable", "CODESYS IDE"), ("executable", "CODESYS Control Win")):
        path = paths.get(key)
        checks.append(Check(f"{label} at {path}", path is not None and path.is_file(), codesys_fix))
    checks.append(check_env_file(REPO_ROOT / ".env"))
    checks.append(
        Check(
            "YOLOE model exported (models/)",
            MODEL_DIR.is_dir(),
            "python tools/uv_run.py --group vision airc vision export --prompts visual",
        )
    )
    control = paths.get("executable")
    if control is not None and control.is_file():
        allowed = _firewall_inbound_allowed(control)
        checks.append(
            Check(
                "no inbound firewall rule for the soft-PLC",
                allowed is False,
                "as admin: Get-NetFirewallApplicationFilter -Program "
                f"'{control}' | Get-NetFirewallRule | Where-Object Direction -eq Inbound | "
                "Disable-NetFirewallRule"
                if allowed
                else "could not read the firewall rules (run in Windows PowerShell)",
            )
        )
    for port, what in PORTS.items():
        checks.append(
            Check(
                f"port {port} ({what}) in use: {'yes' if _port_in_use(port) else 'no'}",
                True,
                required=False,
            )
        )
    checks.append(
        Check(
            "tectonic on PATH (only to build the paper)",
            shutil.which("tectonic") is not None,
            "https://github.com/tectonic-typesetting/tectonic/releases",
            required=False,
        )
    )
    return checks


def main() -> int:
    """Print the report; 0 if every required check passed."""
    checks = run_checks()
    for c in checks:
        mark = "OK  " if c.ok else ("MISS" if c.required else "info")
        print(f"[{mark}] {c.name}")
        if not c.ok and c.fix:
            print(f"        fix: {c.fix}")
    missing = [c for c in checks if c.required and not c.ok]
    print("\nready" if not missing else f"\n{len(missing)} required item(s) missing")
    return 0 if not missing else 1


if __name__ == "__main__":
    sys.exit(main())
