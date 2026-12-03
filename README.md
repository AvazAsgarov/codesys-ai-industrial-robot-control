# codesys-ai-industrial-robot-control

Vision-guided 6-axis robot cell: CODESYS SoftMotion PLC, YOLOE perception, THX-02 decision layer, MuJoCo digital twin, ISA-101 HMI.

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)

A CODESYS soft-PLC controls a robot cell that picks three kinds of products from a moving belt.
It sorts them by type and by quality:
- good parts go to their type bin;
- stained parts go to Rework;
- burnt parts go to Scrap;
- doubtful parts go to Quarantine.

The PLC is written in IEC 61131-3 Structured Text with PackML and SoftMotion. The cell itself is
a MuJoCo digital twin connected to the PLC over OPC UA. A camera in the twin and YOLOE (visual
prompts, no training) tell the PLC what each part is and where it lies. THX-02 judges each part's
quality and suggests the first corrective action when an alarm stops the cell.

The operator works the cell from a native CODESYS web HMI with four pages: Overview, Robot,
Alarms and System. Login with roles (Operator, Maintenance, Engineer) is implemented in
Structured Text.

![Operator HMI, live](docs/images/hmi_overview_live.png)

| Digital twin (showcase dressing) | Robot page |
|---|---|
| ![Twin](docs/images/twin_cell_render.png) | ![Robot page](docs/images/hmi_robot_live.png) |

| Alarms: E-stop, advice from THX-02 | System: login, recipes and shift |
|---|---|
| ![Alarms page](docs/images/hmi_alarms_live.png) | ![System page](docs/images/hmi_system_live.png) |

HMI screenshots: WebVisu at 1920x1080 during a live run with camera, YOLOE and THX-02
(2026-11-30). The CODESYS "Demo mode" badge and the frame's unused Login button in the top-right
corner are painted over.

## Results

- **Sorting (end to end on the soft-PLC, 5 minutes, v0.7.0):**
  - simulator ground truth: 30 parts spawned, 29 placed, 0 wrong, 0 missed, 0 lost;
  - camera + YOLOE: 30 parts captured, 28 placed, 0 wrong, 0 missed, 0 lost.
- **Live from the HMI (camera + YOLOE, 20 minutes):** 87 parts captured, 78 sorted, 0 wrong,
  0 missed, 0 lost ([verification](docs/verification.md)).
- **THX-02 quality, measured on held-out parts (live, 2026-11-29):** accuracy 0.92 and 0.95. The
  rework recall is 1.00 and the scrap recall is 0.75 and 0.85
  ([quality architecture](docs/architecture/quality.md)). Alarm triage: THX-02 chose the rule's
  action for 12 of 13 alarm types.
- **Vision benchmark (951 rendered parts):** mAP@0.5 of 0.997 and a mean position error of 2.0 mm.
- **Tests:**
  - 103 PLC test cases in 16 files for the CODESYS simulation (`tests/plc/`); the last full run
    is 103/103 (2026-11-30; two files needed a rerun, see [verification](docs/verification.md));
  - about 360 Python tests (CI).

Runs end on a timer, so the last parts are still on the belt. Quality sorting with defective
parts and THX-02 runs live (see the demo), but no end-to-end run of it is recorded as a results
file yet. Safety logic is modelled, not certified; see
[safety and security](docs/architecture/architecture.md#safety-and-security-what-this-is-and-is-not).

## Set it up

**Requirements:**
- Windows 10/11 x64;
- CODESYS V3.5 SP22 Patch 4 with SoftMotion 4.20 (free, demo mode);
- Git;
- uv;
- internet for THX-02 (free tier, 60 decisions per minute per IP); without it the PLC's rule
  decides.

The full step-by-step guide is [**docs/user-guide/setup.md**](docs/user-guide/setup.md). AI
coding agents should also read [**AGENTS.md**](AGENTS.md).

Short version, once CODESYS is installed and its inbound firewall rule is disabled:

```powershell
git clone https://github.com/AvazAsgarov/codesys-ai-industrial-robot-control.git
cd codesys-ai-industrial-robot-control
uv sync --group vision
copy .env.example .env
python tools/uv_run.py --group vision airc vision export --prompts visual   # camera model, once
python tools/check_setup.py                                                 # must print "ready"
python tools/uv_run.py airc plc start                                       # soft-PLC (keep its window open)
python tools/uv_run.py airc plc deploy                                      # load the PLC program (~3 min)
python tools/uv_run.py --group vision airc run --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml --viewer --duration 900
```

**Operate the cell from the HMI** at <http://127.0.0.1:8081/webvisu.htm>:
1. On the **System** page, choose a role, type its PIN and press **Log in**. The demo PINs are
   Operator 1111, Maintenance 2222 and Engineer 3333.
2. Press **Reset**, then **Start**.

The classroom demo, and what to point out in it, is in [`docs/demo.md`](docs/demo.md).

## Documentation

- Design: [`docs/specs/2026-11-23-system-design.md`](docs/specs/2026-11-23-system-design.md)
- Architecture:
  - [overview, safety and security, glossary](docs/architecture/architecture.md)
  - [PLC](docs/architecture/plc.md)
  - [twin and bridge](docs/architecture/twin-bridge.md)
  - [vision](docs/architecture/vision.md)
  - [quality sorting](docs/architecture/quality.md)
- Decisions: [`docs/adr/`](docs/adr/)
- Verification: [`docs/verification.md`](docs/verification.md)
- PLC project workflow: [`plc/scripts/README.md`](plc/scripts/README.md)
- Changes: [`CHANGELOG.md`](CHANGELOG.md)

Copyright (C) 2026 Avaz Asgarov. Licensed under the GNU Affero General Public License v3.0.
