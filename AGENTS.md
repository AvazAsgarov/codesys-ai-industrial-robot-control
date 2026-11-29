# AGENTS.md

Instructions for AI coding agents (Claude Code, Codex, Cursor, Copilot and others) working in this
repository. Humans: start with [`README.md`](README.md) and
[`docs/user-guide/setup.md`](docs/user-guide/setup.md).

## What this project is

A vision-guided 6-axis robot sorting cell. A CODESYS soft-PLC (IEC 61131-3 Structured Text,
PackML, SoftMotion) controls the cell; a MuJoCo digital twin (Python) simulates it and talks to
the PLC over OPC UA; a camera in the twin with YOLOE identifies the parts; the hosted THX-02 model
judges their quality and advises on alarms; the operator uses a native CODESYS web HMI.

| Part | Where |
|---|---|
| PLC project (binary) and its text export | `plc/RobotCell.project`, `plc/src/` |
| PLC test specs (CODESYS simulation) | `tests/plc/*.json` |
| HMI screen descriptions | `hmi/build_screens.py`, `hmi/*.json` |
| Python package `airc` (twin, bridge, vision, decision, CLI) | `src/airc/` |
| Configuration | `config/*.yaml`, `.env` (local) |
| Design, architecture, decisions | `docs/specs/`, `docs/architecture/`, `docs/adr/` |

## Setting the project up on a new computer

Follow [`docs/user-guide/setup.md`](docs/user-guide/setup.md) in order. Summary for an agent:

1. Run `python tools/check_setup.py` first. It needs only the standard library. It lists every
   requirement as `OK` or `MISS` together with the fixing command. Run it again after each step.
2. Steps you can run yourself:
   - `winget install Git.Git` and `winget install astral-sh.uv`
   - `uv sync --group vision`
   - `copy .env.example .env`
   - `python tools/uv_run.py --group vision airc vision export --prompts visual`
   - `python tools/uv_run.py airc plc start`, then `... airc plc deploy`, then `... airc plc status`
3. Steps the **human must do** (ask them, do not try to automate around them):
   - Download and install CODESYS 3.5.22.40 (64-bit) from the CODESYS Store. This needs their
     account and administrator rights.
   - Add the **CODESYS SoftMotion 4.20** add-on with the CODESYS Installer (a GUI).
   - Disable the soft-PLC's inbound firewall rule in an administrator PowerShell. The exact
     command is in setup section 2.3 and in the `check_setup.py` output.
4. Done when:
   - `check_setup.py` prints `ready`;
   - `airc plc status` shows the OPC UA port open and PackML state 2;
   - <http://127.0.0.1:8081/webvisu.htm> shows the HMI;
   - optionally, the end-to-end test in setup section 6 passes.

## Rules for working in the code

- **Always run commands through `python tools/uv_run.py ...`.** Some machines set
  `UV_PROJECT_ENVIRONMENT` for another project, and the wrapper clears it.
- **Run the checks** before committing:
  - `python tools/uv_run.py pytest`
  - `python tools/uv_run.py ruff check .`
  - `python tools/uv_run.py ruff format --check .`
  - `python tools/uv_run.py pyright`

  The pre-commit hooks run the same.
- **Configuration lives in `config/*.yaml`.** Never hard-code paths, IP addresses or endpoints in
  Python.
- **Never commit:**
  - `.env` or other secrets;
  - model weights (`models/`, `*.pt`) or videos;
  - `.venv`;
  - CODESYS build artefacts.
- **PLC changes:**
  - Edit the project in CODESYS, never the files in `plc/src/` by hand.
  - Re-export `plc/src/` after the change.
  - Keep the PLC specs in `tests/plc/` passing.
  - Deploy with `airc plc deploy`.
- **HMI changes:** edit `hmi/build_screens.py` and regenerate the pages. Do not edit the
  generated `Visu_*` objects or `PRG_HMI_*` programs.
- **Do not change the safety behaviour to get past an alarm.** This covers the E-stop, the door,
  the bridge watchdog, the following-error limits and the role checks.
- **Only synthetic images and data go to THX-02.**
- **Write everything in English.**
- **Write tests first** for new behaviour: pytest for Python, a `tests/plc/*.json` case for PLC
  function blocks.

## Useful commands

```powershell
python tools/check_setup.py                                   # is this computer ready?
python tools/uv_run.py airc --help                            # all CLI commands
python tools/uv_run.py airc plc start | stop | status | deploy
python tools/uv_run.py --group vision airc run --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml --viewer
python tools/uv_run.py airc run --vision oracle               # without camera and AI, fastest
python tools/uv_run.py pytest -m codesys tests/integration/test_e2e_local.py -s   # end-to-end, needs the soft-PLC
```
