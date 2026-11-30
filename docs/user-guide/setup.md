# Setup: from a fresh clone to a running cell

This guide sets up everything needed to run the robot cell on a new Windows computer: the
CODESYS soft-PLC with the operator HMI, the MuJoCo digital twin, the camera with YOLOE and the
THX-02 decision layer. It is written so that a person or an AI coding agent can follow it step
by step; every step ends with a check. An AI agent should also read [`AGENTS.md`](../../AGENTS.md).

Time: about 45 minutes, most of it downloads (CODESYS ~1.5 GB, Python packages ~2 GB).

## 1. What you need

| Item | Version | Why |
|---|---|---|
| Windows 10 or 11, 64-bit | | CODESYS Control Win (the soft-PLC) runs only on Windows |
| 16 GB RAM, 4+ CPU cores, ~15 GB free disk | | twin, camera model and CODESYS run at the same time; no GPU needed (OpenVINO on CPU) |
| Administrator rights | once | to install CODESYS and disable one firewall rule |
| CODESYS Development System | **V3.5 SP22 Patch 4** (3.5.22.40), 64-bit | IDE and the soft-PLC runtime; free, runs in demo mode without a licence |
| CODESYS SoftMotion add-on | **4.20.x** | robot kinematics and motion blocks used by the PLC project |
| Git | any recent | clone the repository |
| uv | latest | installs Python 3.12 and all packages |
| Internet | | package downloads, the YOLOE weights (first export), the THX-02 API |
| Tectonic (optional) | 0.17+ | only to build the paper PDF |

Python does not have to be installed separately: uv downloads Python 3.12 for this project.
(`python` must still be on `PATH` to run the small helper scripts in `tools/`; any Python 3.10+
works for those, or use `uv run python ...`.)

## 2. Install the tools

### 2.1 Git and uv

```powershell
winget install Git.Git
winget install astral-sh.uv
```

Open a **new** terminal afterwards so `git` and `uv` are on `PATH`.
Check: `git --version` and `uv --version` print a version.

### 2.2 CODESYS V3.5 SP22 Patch 4 with SoftMotion

1. Create a free account on the CODESYS Store (<https://store.codesys.com>) and download
   **CODESYS 64 3.5.22.40** (CODESYS Development System V3.5 SP22 Patch 4, 64-bit).
2. Run the installer as administrator with the default options. It installs the IDE to
   `C:\Program Files\CODESYS 3.5.22.40\` together with **CODESYS Control Win V3 x64** (the soft-PLC,
   with its OPC UA server and web server for the HMI).
3. Start the **CODESYS Installer** (Start menu), select the installation *CODESYS 3.5.22.40*,
   choose **Change** → **Browse**, search for **CODESYS SoftMotion**, install version **4.20.x**
   and accept the licence. Close CODESYS while the installer runs.
4. Do not install a licence: everything runs in **demo mode** (the soft-PLC stops after about
   2 hours; then restart it, see section 7).

Check: these two files exist (the paths are also in [`config/runtime.yaml`](../../config/runtime.yaml);
change them there if you installed somewhere else):

```text
C:\Program Files\CODESYS 3.5.22.40\CODESYS\Common\CODESYS.exe
C:\Program Files\CODESYS 3.5.22.40\GatewayPLC\CODESYSControlService.exe
```

### 2.3 Firewall: keep the soft-PLC private

The soft-PLC accepts anonymous OPC UA connections (local lab setup, [ADR 0008](../adr/0008-softplc-runtime-and-opcua-security.md)),
so it must not be reachable from the network. The CODESYS installer adds an inbound firewall rule
for it; disable that rule once, in an **administrator** PowerShell:

```powershell
Get-NetFirewallApplicationFilter -Program "C:\Program Files\CODESYS 3.5.22.40\GatewayPLC\CODESYSControlService.exe" | Get-NetFirewallRule | Where-Object Direction -eq Inbound | Disable-NetFirewallRule
```

`airc plc start` refuses to start while such a rule is enabled.

## 3. Get the project

```powershell
git clone https://github.com/AvazAsgarov/codesys-ai-industrial-robot-control.git
cd codesys-ai-industrial-robot-control
uv sync --group vision
copy .env.example .env
```

- `uv sync --group vision` creates `.venv` with Python 3.12 and every package, including
  Ultralytics, PyTorch (CPU) and OpenVINO for the camera.
- `.env` holds the user name and password of the **local** soft-PLC's first user. The example
  values work; you may choose any test values. `.env` is never committed.
- If `UV_PROJECT_ENVIRONMENT` is set on your computer (for another project), uv would install into
  that environment. Run the commands through the wrapper instead, which clears it:
  `python tools/uv_run.py <command>`. All commands below use the wrapper for that reason.

Then export the camera model (downloads the YOLOE weights once, ~1 minute):

```powershell
python tools/uv_run.py --group vision airc vision export --prompts visual
```

Check the whole setup:

```powershell
python tools/check_setup.py
```

It lists every requirement with `OK` or `MISS` and the command that fixes a missing one, and ends
with `ready`.

## 4. Start the soft-PLC and load the program

```powershell
python tools/uv_run.py airc plc start     # CODESYS Control Win as a console process
python tools/uv_run.py airc plc deploy    # builds the project headless and downloads it (~3 min)
python tools/uv_run.py airc plc status
```

- `plc start` opens a console window: that is the soft-PLC. Leave it open; closing it stops the PLC.
- `plc deploy` copies `plc/RobotCell.project` to a temporary folder, opens it in CODESYS without a
  window, creates the soft-PLC user from `.env`, downloads the application and starts it. It ends
  with `DEPLOY OK`. The program stays on the soft-PLC as a boot application, so after a restart of
  the PLC you do not have to deploy again.
- Check: `plc status` shows `OPC UA port open: True` and `PackML state ... 2` (Stopped).

The operator HMI now runs at <http://127.0.0.1:8081/webvisu.htm> (any browser on this computer).

## 5. Run the cell

Start the digital twin with the camera, YOLOE and THX-02, with the 3D view:

```powershell
python tools/uv_run.py --group vision airc run --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml --viewer --duration 900
```

Wait until the twin window shows the cell (about 30 s, the camera model loads first). Then, on
the HMI:

1. **System** page: choose the role, type the PIN on the keypad, press **Log in**.
   Demo PINs (classroom values in `GVL_Config`): Operator **1111**, Maintenance **2222**,
   Engineer **3333**. The top bar shows the user. Each role has the rights of the one before it:
   Operator runs the cell (Reset, Start, Acknowledge); Maintenance adds Clear, the mode, jog and
   the speed override; Engineer adds the recipes. Stop and Abort work for everyone. (Suspend,
   Unsuspend and the shift reset of the statistics are rights in the PLC but have no button on the
   four pages.)
2. Bottom bar: **Reset** (Stopped → Idle), then **Start** (Starting → Execute).
3. Parts come along the belt; the robot sorts them. Overview shows the bin counters, OEE,
   parts per minute, the camera's class and the AI's quality decision.

If the cell shows **Aborted** (for example the twin was started after the PLC, or an E-stop):
Alarms page → **Acknowledge all** → **Clear** (needs Maintenance) → **Reset** → **Start**.

Other useful options:

| Option | Effect |
|---|---|
| `--vision oracle` | the simulator's ground truth instead of the camera (fastest, no model needed) |
| `--decision off` | no THX-02: the PLC's rule decides (identified parts go to their type bin) |
| `--scenario config/scenarios/p2_demo.yaml` | parts without defects |
| `--scenario config/scenarios/p2_faults.yaml` | injects an E-stop, a full bin, a lost bridge and an open door |
| `--record demo.mp4` | records a video of the showcase camera |

The full classroom demo with what to point out is in [`docs/demo.md`](../demo.md).

THX-02 needs internet but no key (free tier, 60 decisions per minute per IP; the hosted model is
not version-pinned). With a key, set the environment variable `HALX_API_KEY`. Offline, the PLC's
rule decides every part after the 2.5 s deadline and defective parts are not sorted out (see
[`docs/demo.md`](../demo.md)).

## 6. Check that it works

```powershell
python tools/uv_run.py pytest                      # ~360 Python tests, a few minutes
python tools/uv_run.py pytest -m codesys tests/integration/test_e2e_local.py -k sorts_by_class -s
```

The second command runs a 5-minute end-to-end test against the running soft-PLC (it starts the
twin and the cell by itself). Expected: about 30 parts spawned, 29 placed, `wrong 0` (the v0.7.0
record is in [`docs/verification.md`](../verification.md)).

The PLC itself is tested in CODESYS's simulation with the specs in `tests/plc/*.json` (103 cases
in 16 files; the latest full run is in [`docs/verification.md`](../verification.md)); those run
through the CODESYS MCP toolkit used during development (see
[`plc/scripts/README.md`](../../plc/scripts/README.md)), not through pytest.

## 7. Daily use and troubleshooting

| Situation | What to do |
|---|---|
| HMI page does not load | `airc plc status`; if the PLC is not running: `airc plc start` |
| Soft-PLC stopped after ~2 h | demo licence: `airc plc stop`, then `airc plc start` (no new deploy needed); before a demo, restart it anyway |
| "AI decision late" on every part, AI quality lamps dark | THX-02 is not reachable: check the internet connection, or run with `--decision off` |
| `plc start` refuses: firewall rule | section 2.3 |
| Port 8081 or 4840 already in use | another program uses it; stop it, or change `WebServerPortNr` in `config/runtime.yaml` |
| HMI shows the old screens | the browser cached them: reload the page (Ctrl+F5) |
| Cell goes to Aborted right after Start | start the twin first, wait until its window shows the cell, then Reset/Start |
| "Following error" or "No vacuum at grip" alarms | the computer is overloaded: close other heavy programs and extra browser tabs with the HMI |
| `Maintenance login needed` in the top bar | the command needs a higher role: log in as Maintenance (2222) |
| `Engineer login needed` in the top bar | recipes and the shift reset need the Engineer role: log in as Engineer (3333) |
| `uv` installs into a strange folder | `UV_PROJECT_ENVIRONMENT` is set: use `python tools/uv_run.py ...` |
| Stop everything | close the twin window (or Ctrl+C), then `python tools/uv_run.py airc plc stop` |

## 8. Changing the PLC program

Open `plc/RobotCell.project` in CODESYS 3.5.22.40 (device: CODESYS Control Win V3 x64). Do not
edit `plc/src/` by hand: it is the text export of the project for reviews. After a change, export
it again and run `airc plc deploy`. Details: [`plc/scripts/README.md`](../../plc/scripts/README.md).

The HMI screens are generated: `hmi/build_screens.py` describes the four pages; they are exported
into the project as native CODESYS visualizations ([ADR 0010](../adr/0010-operator-hmi.md)).

## 9. Build the paper (optional)

```powershell
powershell -ExecutionPolicy Bypass -File tools\build_paper.ps1
```

Needs Tectonic on `PATH`. Output: `paper\build\main.pdf`. The paper is a draft, not finished: the
author block, the abstract, the introduction, the related work and the conclusion are placeholders,
and parts of the other sections still describe the v0.7.0 build (three HMI pages, 78 PLC tests).

## Configuration reference

| File | Contents |
|---|---|
| `config/cell.yaml` | OPC UA endpoint, vision and THX-02 settings |
| `config/runtime.yaml` | CODESYS paths, soft-PLC ports and runtime settings |
| `config/twin.yaml`, `config/parts.yaml` | the twin's geometry and the part types |
| `config/scenarios/*.yaml` | part supply, defects and injected faults per run |
| `config/opcua_tags.yaml` | the OPC UA variables exchanged with the PLC |
| `.env` | soft-PLC user and password (local, never committed) |

`airc` finds `config/cell.yaml` in the repository from any folder; override with `--config <file>`
or the `AIRC_CONFIG` environment variable.
