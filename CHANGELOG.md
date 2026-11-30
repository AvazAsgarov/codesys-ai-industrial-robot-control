# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Showcase dressing of the twin for the viewer and the video (`airc run --showcase/--plain`, on
  by default with `--viewer` or `--record`): stands under the robot, the belt and the bins, the
  photo-eye bodies with their beams, the inspection camera on its mast at the exact `cam_inspect`
  pose, a tiled floor and a sky. Visual only (geom group 2, no collisions, no new bodies); the
  inspection camera's renderer leaves that group out and the model keeps the plain model's
  extent and centre, so `cam_inspect` images stay the same pixel for pixel.
- "Empty full bins" on the Alarms page (Maintenance and up; Operator and logged-out users get
  `Maintenance login needed`, no full bin `No bin is full`). Before, a bin that reached its
  capacity suspended the cell for the rest of the run. The PLC empties every bin whose full sensor
  is on (`FB_Bin.Empty`: the Overview counter restarts, the production statistics keep their
  totals) and counts it per bin in the new OPC UA output `GVL_Bridge.audiBinEmptySeq`; the runner
  empties that bin in the twin (`Twin.empty_bin`), the full sensor clears and the cell unsuspends
  by itself. The run report keeps the parts placed per bin (`TwinState.bin_placed`) and counts the
  bins emptied. A PLC application without the new output still runs (the counters read as None).

### Changed

- Alarms page: the advice card shows who gave the advice ("Advice from": THX-02 (AI) or Rule
  (fallback)) and THX-02's confidence; the card is now "Advice for the alarm" instead of "AI
  advice for the alarm", which was wrong whenever the rule answered. New
  `GVL_HmiView.xTriageRule`; `rTriageConfPct` is 0 unless THX-02 gave the advice.
- Robot page: the joint bars show the joint positions the twin measures
  (`GVL_Bridge.aJointPosFb`) with the PLC's setpoint as the bar's marker; before, they showed
  only the setpoints. The robot status card has a "Twin connected / Twin off" lamp.
- System page: the PIN keypad is one row of keys on a wider card, so all keys fit (the "0" key
  was cut off); PIN digits and Session sit under it.
- Overview: a "Pause" card with Suspend and Unsuspend (Operator and up), which had no button
  before; Suspend is refused outside Execute (`Suspend only in Execute`) and Unsuspend outside
  Suspended (`The cell is not suspended`). System: "Shift reset" (Engineer only) and "Parts this
  shift". The System page's "Logged in as" lamp names the new Maintenance right.
- `airc run` ends a normal run by writing `twin_active` FALSE (with `decision_active` FALSE): the
  PLC goes back to loopback feedback. Before, the frozen feedback of the ended twin tripped
  FeedbackStale and then BridgeLost and aborted the cell, even from Stopped (the robot stays
  enabled in Stopped, so the joint monitor kept supervising). A cancelled or crashed run still
  trips the PLC's watchdogs.
- PLC specs: 103 cases (`hmi_access.json` 12, `hmi_ai.json` 4, `hmi_review.json` 6).
  `tests/unit/test_hmi_screens.py` checks that every panel command has a control on a page.
- The suction gripper is visible: the flange capsule that hid the cup is shortened and a steel
  flange plate, a thin tool body with a vacuum port and black rubber bellows lead to the cup.
  Visual only: the cup geom, the TCP site and the flange body's mass properties are unchanged
  (explicit inertial of the former plain tool), so the suction ray, the PLC kinematics and the
  servo dynamics stay as they were. The TCP marker site moved to site group 4 (hidden by default).
- HMI roles are a real three-step hierarchy (ADR 0010). Operator runs the cell (Reset, Start,
  Suspend, Unsuspend, Acknowledge); Maintenance adds Clear, mode change, jog and speed override;
  Engineer adds recipe apply (the process parameters) and the shift reset of the production
  statistics. Before, Engineer had exactly the Maintenance rights. Maintenance is refused a
  recipe apply or a shift reset with `Engineer login needed`. Stop and Abort stay open to everyone,
  and the jog arming is unchanged.
- `FB_HmiPanel` has a new output `xMayEngineer`, shown as `GVL_HmiView.xMayEngineer`.
- System page: the "Logged in as" lamps name each role's rights ("Maintenance: + mode, jog,
  speed", "Engineer: + recipes, shift reset").
- PLC specs: `hmi_access.json` has 10 cases (Maintenance refused a recipe and a shift reset,
  Engineer applies a recipe and resets the shift; the Maintenance case applies its recipes as
  Engineer); `production.json` and `hmi_review.json` log in as Engineer for the shift reset.

### Fixed

- Documentation matches the built system: the architecture diagram and layer table (one 4 ms
  `MainTask`, `CommTask` 50 ms, `VISU_TASK` 100 ms; YOLOE visual prompts; the 25° inspection
  camera; THX-02 quality and alarm triage; the HMI login; the 20 ms OPC UA bridge), the PLC test
  counts (99 cases; the last full run is 78/78 on v0.7.0), the end-to-end results in the README
  (from `docs/verification.md`; an unsourced quality-run claim removed), the THX-02 live results
  in the verification limits, and the four HMI pages (what they show and do not show).
- Demo runbook: restart the soft-PLC shortly before the talk (demo licence), check the network
  for THX-02, keep a recorded video, what happens offline; HighSpeed only as an Apply.
- New docs sections: safety and security (modelled, not certified; anonymous OPC UA on loopback)
  and a glossary of the part, quality and page names (`docs/architecture/architecture.md`).
- `twin_demo_frame.png` (parked parts next to the cell) is replaced by a render of the dressed twin
  (`twin_cell_render.png`) in the README and the paper.

### Removed

- `CommTask` (cyclic 50 ms) and its program `PRG_Comm`, which was empty ("until Phase 2") and
  never ran anything: the bridge exchange needs no PLC task of its own. Tasks now:
  `SoftMotion_PlanningTask`, `MainTask` (4 ms: `PRG_Main`, `PRG_Tests`, `PRG_Recipe_Cell`) and
  `VISU_TASK` (100 ms). `PRG_Tests`' header named a "TestTask 10 ms" that does not exist; it runs
  in `MainTask`.

## [0.8.0] - 2026-11-29

### Added

- Alarm triage (ADR 0006, "Alarm triage"): when the cell stops on an alarm, the bridge asks
  THX-02 once per alarm episode for the operator's first corrective action (one text-only
  question over eight actions, in the decision worker's thread, from the same rate-limit budget)
  and writes it to `GVL_Bridge.stTriage` (`ST_TriageMsg`, `E_TriageAdvice`). Advisory only; the
  PLC shows it on the HMI. Without THX-02 (off, failed, later than `triage_deadline_s` = 3 s)
  the bridge's rule advice is written with `xAi` FALSE and confidence 1.0.
- OPC UA tags `triage.seq`, `triage.alarm`, `triage.advice`, `triage.confidence`, `triage.ai`;
  `BridgeClient.write_triage`; `TriageMsg`, `TriageAdvice`, `AlarmId`, `AlarmClass` mirrors of the
  PLC types.
- Triage exchanges are recorded in the run's JSONL (`"kind": "triage"`) and replayed by
  `airc run --decision replay:<file>`; the run report prints triage requests, THX-02 answers
  and rule fallbacks.
- `tools/triage_live_check.py`: one live THX-02 triage per alarm type against the rule mapping
  (`experiments/results/triage_thx02.json`: 12 of 13 agree; QueueOverflow -> EmptyBin).
- Defective parts in the twin: `PartSpec`/`PartTruth` carry a quality (`ok`, `rework`, `scrap`)
  and a scenario can supply defects (`spawn.defects: {rework, scrap}`, own seeded stream, default
  none). Defects are visible to the cameras: a dark stain (rework) or a charred burn over about
  half of the top (scrap), as visual-only geoms shown per spawn. New scenario `p6_quality`
  (15 % rework, 15 % scrap).
- The run report judges bins by type and quality: expected bin = type bin for ok parts, Rework or
  Scrap for defective ones; new counts `quality_correct` and `quality_wrong`.
- `airc eval quality`: THX-02's ok/rework/scrap answers on rendered vision crops, with confusion
  matrix and accuracy, recorded and replayable (`--replay`). First result on seed 401: accuracy
  0.42 (ok 20/20, rework 5/20, scrap 0/20), see `docs/architecture/quality.md`.
- THX-02 gets a reference image of a good part of the detected class with every crop
  (`assets/quality_refs/<class>.png`, rendered by `tools/render_quality_refs.py`, configured as
  `decision.reference_dir`), and the quality question compares the two and names the visible
  defects (small dark stain -> rework, large black burn or hole -> scrap). Tuned on dev seeds 400
  and 403 only. Held out, 60 parts each: seed 401 accuracy 0.42 -> 0.92 (ok 20/20, rework 20/20,
  scrap 15/20), fresh seed 402 0.33 -> 0.95 (ok 20/20, rework 20/20, scrap 17/20).

### Changed

- The bridge reads the alarm summary (`diag.*`) in the same request as the other PLC outputs
  every cycle (`PlcOutputs.diag`).

### Fixed

- Vision ignores class detections below `vision.min_confidence` (0.6, the PLC's
  `rConfidenceThreshold`) before choosing the part nearest PE1, so a low-confidence fragment
  (a "can" on a burn mark) no longer hides the real part or sends a guessed class (wrong grip
  height, "No vacuum at grip"); with nothing confident left the part is answered "not seen".
- The twin's parked pool parts are transparent, so the showcase camera no longer shows them as
  dropped parts next to the cell.
- Alarm triage follows the PLC's episode: it ends when no Error/Critical alarm is pending (a
  full bin: when the cell is no longer suspended), so an E-stop pressed again while still
  Aborted is triaged again; an Error/Critical alarm pending again is a new cause. An operator
  Suspend is no longer triaged with an old newest alarm (Suspended needs a full bin). No triage is
  asked once the PLC turned out to have no `stTriage`, and a superseded triage is cancelled.
- A missing or read-only node on any write other than the triage advice is again a lost
  connection that the runner reconnects from (CODESYS answers BadNodeIdUnknown for a short time
  after a download or online change); only `write_triage` raises `UnknownTagError`.
- Long runs judge every part: a pool body recycled for a new spawn keeps its part's ground truth
  (`Twin.recycled_parts`, as it was when recycled), so `quality_correct`, `quality_wrong`,
  `wrong_bin`, `missed` and `lost` add up to all parts again, not only the last eight per class.
- Triage replay by alarm id answers an alarm's episodes in recorded order (each record once)
  instead of giving every episode the alarm's last answer.

## [0.7.0] - 2026-11-25

Phase 6 — Verification and validation.

### Added

- `docs/verification.md`: what was verified on the final build (78/78 PLC simulation tests,
  CI, the three soft-PLC end-to-end tests, live runs from the HMI, vision benchmark, reviews).

### Fixed

- The soft-PLC end-to-end tests built the twin with the Phase 2 placeholder parts; every grip
  failed against the Phase 3 PLC. They now load the scenario's parts, like `airc run`.
- `airc plc start` adopts a CODESYS Control already running from another checkout instead of
  starting a second instance that competes for the OPC UA port.
- The speed override on the Robot page is no longer gated to a user group the demo build has
  no accounts for; the PLC's interlocks protect the machine (ADR 0010).

## [0.6.0] - 2026-11-25

Phase 4 — Decision layer.

### Added

- THX-02 decision service (ADR 0006): one `POST /v1/decide` per part with the quality and
  identification questions, client-side rate limit (50 decisions = 25 parts per minute), per-part
  deadline with the rule fallback, JSONL record and replay of every exchange.
- Decision worker in `airc run --decision thx02|replay:<path>|off` (default `off`, needs
  `--vision yoloe`): each part vision saw is decided in the worker's own thread and event loop,
  so the 20 ms bridge cycle never waits; only AI decisions that arrive before the part reaches
  the pick window are written to the PLC (`write_decision`), fallbacks never are. The optional
  API key is read from the environment variable named in `config/cell.yaml` and never printed.
- Run report: decision requests, answers, written, fallbacks, dropped, latency p50/p95.
- Bridge input `decision_active` (`GVL_Bridge.xDecisionActive`): TRUE every cycle while a
  decision service is configured, so the PLC waits for `stDecision` up to its deadline; FALSE
  without one (and on shutdown), so the PLC decides each part by its rule as soon as vision has
  identified it. Needs a PLC with `xDecisionActive` (Phase 5).

## [0.5.0] - 2026-11-25

Phase 5 — Operator HMI.

### Added

- Native CODESYS visualization (TargetVisu + WebVisu): Overview, Robot and Alarms pages after
  ISA-101, generated from screen descriptions (`hmi/build_screens.py`, ADR 0010); WebVisu at
  <http://127.0.0.1:8081/webvisu.htm>.
- `FB_HmiPanel` (panel buttons and mode selector -> cell commands) and `FB_HmiView` (texts,
  state groups, alarm rows, equipment signals for the screens); PLC tests `hmi.json`.
- `airc run --record demo.mp4`: video of the live cell from the showcase camera.
- `docs/demo.md`: how to run the classroom demo.

### Changed

- Without an AI decision service (`GVL_Bridge.xDecisionActive` FALSE) the PLC decides an
  identified part with its rule at once instead of waiting for the decision deadline.
- The soft-PLC's web server listens on 127.0.0.1:8081 (8080 is often taken).
- The vision worker loads its renderer and detector when it starts, so the first capture is
  answered in time.

## [0.4.0] - 2026-11-25

Phase 3 — Vision.

### Added

- Three scanned products as part types (Google Scanned Objects, CC BY 4.0): probiotic box,
  vitamin jar, coffee can; meshes and textures in the twin, pick height per class in the PLC.
- Inspection camera `cam_inspect` and a showcase camera in the twin; offscreen renderer with
  segmentation ground truth and seeded lighting randomisation.
- Camera calibration in the twin (`airc calibrate`): checkerboard, OpenCV, 0.06 px RMS.
- Vision service: a worker thread renders the camera at each capture, YOLOE-26s-seg on OpenVINO
  detects the parts in a window around PE1, the mask gives the belt pose; the bridge cycle never
  waits for it (`airc run --vision yoloe`).
- YOLOE visual prompts from rendered reference views, no training (ADR 0009); text prompts and
  YOLO26 COCO as baselines.
- Rendered benchmark `airc eval vision`: mAP@0.5 0.997 with visual prompts (text prompts 0.138,
  COCO 0.058), position error 2.0 mm mean, box orientation 1.0° p95; text-prompt tuning study
  (`tools/tune_vision.py`).

### Changed

- The PLC picks only parts with a valid vision result; others run to the end of the belt.
- The bin drop height is 300 mm, so the tallest part clears the bin wall.

## [0.3.0] - 2026-11-24

Phase 2 — Digital twin and OPC UA bridge.

### Added

- Soft-PLC on CODESYS Control Win V3 x64 as a console process, started, deployed and checked by
  `airc plc start|deploy|status|stop` (headless IDE script); OPC UA anonymous on localhost only
  (ADR 0008).
- OPC UA bridge: single-source tag map (`config/opcua_tags.yaml`), batched async client with
  reconnect, operator commands over `GVL_Hmi`.
- MuJoCo digital twin generated from the PLC geometry: 6-axis arm with simulated servo drives
  (PD + velocity feed-forward, torque limits), conveyor carried by the PLC belt position, suction
  gripper, ray-cast photo-eyes, bins with fill level. Kinematics verified against CODESYS
  SoftMotion on 11 reference poses (0.5 mm / 0.1°).
- `airc run`: 20 ms twin-bridge cycle with a ground-truth stand-in for vision, seeded part supply
  and fault injection (E-stop, door, dropped part, full bin, lost bridge, blocked joint).
- Flight recorder in `airc run`: the last 50 cycles are logged when the cell leaves Execute through
  a fault.
- End-to-end tests on the real soft-PLC (`pytest -m codesys`): sorting by class, and recovery
  from an E-stop, a full bin, a lost bridge and an opened door.

### Changed

- `FB_JointMonitor` compares joint feedback with the setpoint sample it answers (128-sample
  history), so transport delay is not counted as following error; an error must persist for
  3 cycles (12 ms), so a torn OPC UA write cannot abort the cell.
  Feedback older than the setpoint history (a bridge hiccup within the watchdog) is not judged;
  if it stays that old for the feedback timeout it is stale.
- `airc plc start` refuses to start while a firewall rule exposes the runtime (`--allow-network`).

### Fixed

- HMI commands written during a PLC cycle could be lost (`PRG_Main` now clears only the command it
  has read).
- `airc plc stop` could kill an unrelated process that reused the runtime's process id.
- `airc plc deploy` could report success from the previous run's log.
- Parts stopped spawning for minutes after a PLC restart (the supply now follows belt travel).
- A capture whose vision write failed was never answered.
- Clearing could hang after a SoftMotion lag error: a reset answered "no error to reset" kept the
  fault latched, and re-enabling an already enabled group failed. The TCP lag tolerance is now set
  to 10 mm (the twin's servo lag is supervised by `FB_JointMonitor`).
- After an abort with a part on the cup, recovery lifts straight up and goes through the ready
  pose before the point-to-point move to Quarantine (a direct move could leave the working
  area); a reset after a real group error no longer re-latches the fault in the same cycle.

## [0.2.0] - 2026-11-23

Phase 1 — PLC core.

### Added

- SoftMotion base project (reproducible build script): 6-axis articulated robot
  (`AxisGroup_Robot`, `Kin_ArticulatedRobot_6DOF`), conveyor axis, drive limits.
- PackML state machine (17 states, modes Production / Maintenance / Manual).
- Latching alarm handler with Critical / Error / Warning classes mapped to PackML.
- Equipment: robot (PLCopen-style command interface), conveyor, vacuum gripper, photo-eye, bins,
  safety monitor, joint following-error and feedback supervision, camera trigger.
- Part tracking with vision/decision message intake, deadline fallback and bin selection.
- Tracked pick-and-place sequence (`MC_TrackConveyorBelt`) from the moving belt.
- Sorting cell unit with interlocks, bridge watchdog and manual jogging.
- Standard and HighSpeed recipes.
- Fault recovery: errors stop the robot before resting in Error; a part still on the cup goes to
  quarantine after a reset; picks are abandoned at the window end; one-shot event alarms.
- 58 simulation test cases in `tests/plc/` (validated in CI) and ADR 0007.

## [0.1.0] - 2026-11-23

Phase 0 — Foundation.

### Added

- Approved system design, Phase 0 plan, conventions and six architecture decision records.
- Python package `airc`: validated, immutable cell configuration (`config/cell.yaml`,
  `--config`, `AIRC_CONFIG`) and the `airc` command-line interface.
- Quality gates: ruff, pyright (strict), pre-commit hooks with secret detection.
- IEEE paper skeleton (IEEEtran, ten sections, verified references) built with Tectonic.
- CI: Python checks on Ubuntu and Windows; paper PDF build and artifact.
- CODESYS project skeleton (Control Win V3 x64; 2/10/50 ms tasks) with a text export in `plc/src/`.
- Architecture diagram, setup guide, `CLAUDE.md` and project skills.
