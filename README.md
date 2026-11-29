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

| Digital twin (showcase camera) | Robot page |
|---|---|
| ![Twin](docs/images/twin_showcase_clean.png) | ![Robot page](docs/images/hmi_robot_live.png) |

| Alarms with AI advice | System: login and recipes |
|---|---|
| ![Alarms page](docs/images/hmi_alarms_live.png) | ![System page](docs/images/hmi_system_live.png) |

## Results

- **Sorting (end to end on the soft-PLC, 5 minutes):**
  - simulator ground truth: 29 parts, 28 placed, 0 wrong;
  - camera + YOLOE: 29 parts, 28 placed, 0 wrong.
- **Quality sorting with defective parts** (camera + YOLOE + THX-02, started from the HMI):
  26 parts, 23 placed, 22 judged correctly, no stop.
- **THX-02 quality, measured on held-out parts:** accuracy 0.92 and 0.95. The rework recall is
  1.00 and the scrap recall is 0.75 and 0.85
  ([quality architecture](docs/architecture/quality.md)).
- **Vision benchmark (951 rendered parts):** mAP@0.5 of 0.997 and a mean position error of 2.0 mm.
- **Tests:**
  - 97 PLC test cases run in the CODESYS simulation (`tests/plc/`);
  - about 350 Python tests.

## Set it up

**Requirements:**
- Windows 10/11 x64;
- CODESYS V3.5 SP22 Patch 4 with SoftMotion 4.20 (free, demo mode);
- Git;
- uv.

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
  - [overview](docs/architecture/architecture.md)
  - [PLC](docs/architecture/plc.md)
  - [twin and bridge](docs/architecture/twin-bridge.md)
  - [vision](docs/architecture/vision.md)
  - [quality sorting](docs/architecture/quality.md)
- Decisions: [`docs/adr/`](docs/adr/)
- Verification: [`docs/verification.md`](docs/verification.md)
- PLC project workflow: [`plc/scripts/README.md`](plc/scripts/README.md)
- Changes: [`CHANGELOG.md`](CHANGELOG.md)

Copyright (C) 2026 Avaz Asgarov. Licensed under the GNU Affero General Public License v3.0.
