"""Screenshot deck states to PNG files (headless Chrome).

Usage (standard library only; Playwright is used when it is installed, else the Chrome CLI):
    python -I presentation/tools/shoot.py 5 5.1 5.2          deep links #5, #5.1, #5.2 (static)
    python -I presentation/tools/shoot.py 90.0-4             a range of steps: 90.0 ... 90.4
    python -I presentation/tools/shoot.py --walk 90 nnnnNppppp
          open #90, then click: n = next, p = prev, N / P = next / previous slide; one PNG per click
    python -I presentation/tools/shoot.py --live --wait 2500 5.2
          real animation instead of ?static, shot after --wait ms
    python -I presentation/tools/shoot.py --build --html _slide-05.html 5.0-3
          run build.py first (--only from the file name), then shoot that file

PNG files go to presentation/_shots/ (or --out): "05.2.png", "walk-90-03-n-91.1.png" (click 3 was
"n" and landed on #91.1). Static shots use ?static: every animation shows its final state.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHROME = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
FLAGS = [
    "--headless=new",
    "--disable-gpu",
    "--hide-scrollbars",
    "--allow-file-access-from-files",
    "--force-device-scale-factor=1",
    "--window-size=1920,1080",
]
STATE = re.compile(r"^(\d+[a-z]?)(?:\.(\d+)(?:-(\d+))?)?$")


def expand(specs: list[str]) -> list[tuple[str, int]]:
    """Turn ["5", "90.0-4"] into [("5", 0), ("90", 0), ("90", 1), ...]."""
    out: list[tuple[str, int]] = []
    for spec in specs:
        m = STATE.match(spec)
        if not m:
            sys.exit(f"not a state: {spec} (use N, N.K or N.A-B)")
        n, a, b = m.group(1), int(m.group(2) or 0), m.group(3)
        out.extend((n, k) for k in range(a, (int(b) if b else a) + 1))
    return out


def url_for(html: Path, n: str, k: int, *, live: bool, nav: str = "") -> str:
    """Return the file:// URL of one state."""
    q = [] if live else ["static"]
    if nav:
        q.append(f"nav={nav}")
    query = ("?" + "&".join(q)) if q else ""
    return f"{html.as_uri()}{query}#{n}" + (f".{k}" if k else "")


def has_playwright() -> bool:
    """True when the Python Playwright package can be imported."""
    try:
        import playwright.sync_api  # noqa: F401, PLC0415
    except ImportError:
        return False
    return True


# --------------------------------------------------------------------------------------------
# Playwright: one browser for all shots, real key presses for walks
# --------------------------------------------------------------------------------------------
def shoot_playwright(args: argparse.Namespace, html: Path, out: Path) -> list[Path]:
    """Take the shots with Playwright and return the files written."""
    from playwright.sync_api import sync_playwright  # noqa: PLC0415

    files: list[Path] = []
    keys = {"n": "ArrowRight", "p": "ArrowLeft", "N": "Shift+ArrowRight", "P": "Shift+ArrowLeft"}
    with sync_playwright() as p:
        browser = p.chromium.launch(
            executable_path=str(CHROME) if CHROME.is_file() else None,
            args=["--allow-file-access-from-files", "--disable-gpu"],
        )
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.on("console", lambda m: m.type == "error" and print(f"  console error: {m.text}"))
        page.on("pageerror", lambda e: print(f"  page error: {e}"))

        def ready(url: str) -> None:
            page.goto(url)
            page.wait_for_function(
                "document.documentElement.dataset.deck === 'ready'", timeout=15000
            )
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(args.wait if args.live else 120)

        if args.walk:
            n = args.walk
            ready(url_for(html, n, 0, live=args.live))
            first = out / f"walk-{n}-00-start-{page.evaluate('location.hash').lstrip('#')}.png"
            page.screenshot(path=str(first))
            files.append(first)
            for i, c in enumerate(args.states[0] if args.states else "", start=1):
                page.keyboard.press(keys[c])
                page.wait_for_timeout(args.wait if args.live else 120)
                h = page.evaluate("location.hash").lstrip("#")
                f = out / f"walk-{n}-{i:02d}-{c}-{h}.png"
                page.screenshot(path=str(f))
                files.append(f)
        else:
            for n, k in expand(args.states):
                ready(url_for(html, n, k, live=args.live))
                f = out / f"{n.zfill(2)}.{k}.png"
                page.screenshot(path=str(f))
                files.append(f)
        browser.close()
    return files


# --------------------------------------------------------------------------------------------
# Chrome CLI fallback: one process per shot (walks replay the clicks with ?nav=)
# --------------------------------------------------------------------------------------------
def chrome_shot(url: str, png: Path, budget: int) -> None:
    """Run headless Chrome once and write one screenshot."""
    cmd = [str(CHROME), *FLAGS, f"--virtual-time-budget={budget}", f"--screenshot={png}", url]
    subprocess.run(cmd, check=False, capture_output=True, timeout=120)


def shoot_cli(args: argparse.Namespace, html: Path, out: Path) -> list[Path]:
    """Take the shots with the Chrome command line and return the files written."""
    files: list[Path] = []
    budget = max(args.wait, 1500) + 1500 if args.live else 6000
    if args.walk:
        seq = args.states[0] if args.states else ""
        for i in range(len(seq) + 1):
            tag = "start" if i == 0 else seq[i - 1]
            f = out / f"walk-{args.walk}-{i:02d}-{tag}.png"
            chrome_shot(url_for(html, args.walk, 0, live=args.live, nav=seq[:i]), f, budget)
            files.append(f)
    else:
        for n, k in expand(args.states):
            f = out / f"{n.zfill(2)}.{k}.png"
            chrome_shot(url_for(html, n, k, live=args.live), f, budget)
            files.append(f)
    return files


def main(argv: list[str]) -> int:
    """Command line entry point."""
    ap = argparse.ArgumentParser(description="Screenshot deck states.")
    ap.add_argument("states", nargs="*", help="N, N.K or N.A-B; with --walk: the click string")
    ap.add_argument("--walk", metavar="N", help="start at slide N and click through the given keys")
    ap.add_argument("--html", default="index.html", help="deck file inside presentation/")
    ap.add_argument("--out", default=str(ROOT / "_shots"), help="output folder")
    ap.add_argument("--live", action="store_true", help="real animation instead of ?static")
    ap.add_argument("--wait", type=int, default=2500, help="ms to wait per live shot")
    ap.add_argument("--build", action="store_true", help="run build.py first")
    ap.add_argument(
        "--cli", action="store_true", help="force the Chrome command line (no Playwright)"
    )
    args = ap.parse_args(argv)
    if not args.states and not args.walk:
        ap.print_help()
        return 2
    if args.walk and args.states and not re.fullmatch(r"[nNpP]+", args.states[0]):
        sys.exit("--walk takes one click string made of n, p, N and P")

    html = (ROOT / args.html).resolve()
    if args.build:
        m = re.fullmatch(r"_slide-([\da-z-]+)\.html", html.name)
        extra = ["--only", m.group(1).replace("-", ",")] if m else []
        subprocess.run(
            [sys.executable, "-I", str(ROOT / "build.py"), "--quiet", *extra], check=True
        )
    if not html.is_file():
        sys.exit(f"no {html}; run build.py first")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    use_pw = has_playwright() and not args.cli
    files = shoot_playwright(args, html, out) if use_pw else shoot_cli(args, html, out)
    for f in files:
        print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
