# Verification and validation (Phase 6)

What was checked, how, and with what result. Sections 1 to 5 were recorded on the v0.7.0 build
(2026-11-25); section 6 and the PLC full run in section 1 are later (2026-11-29/30). Every
number comes from a run on this laptop (Core Ultra 7 255U, 16 GB, no GPU; CODESYS V3.5 SP22
Patch 4) or from CI.

## 1. PLC logic in the CODESYS simulation

The specs in `tests/plc/*.json` hold **103 test cases in 16 files**
([PLC architecture](architecture/plc.md#simulation-tests)). They run in the CODESYS simulation
(real compiler, real SoftMotion libraries), each file in its own simulation session, through the
CODESYS MCP toolkit (not in CI).

**Latest full run: 103 / 103 passed (2026-11-30, the HMI catalogue fixes build)**, every file on a
fresh simulation; two files needed a rerun, and the failures are listed below:

| File | Cases | Result |
|---|---|---|
| `types` | 1 | 1 / 1 |
| `motion_smoke` | 1 | 1 / 1 |
| `recipes` | 2 | 2 / 2 |
| `alarms` | 7 | 7 / 7 |
| `equipment` | 6 | 6 / 6 |
| `production` | 3 | 3 / 3 |
| `hmi_ai` | 4 | 4 / 4 |
| `motion` | 8 | 8 / 8 |
| `joint_monitor` | 10 | 10 / 10 |
| `pick` | 7 | 7 / 7 |
| `hmi` | 7 | 7 / 7 |
| `hmi_review` | 6 | 6 / 6 |
| `cell` | 9 | 9 / 9 on the second run (first run 8 / 9) |
| `tracking` | 12 | 12 / 12 |
| `packml` | 8 | 8 / 8 |
| `hmi_access` | 12 | 12 / 12 on the third run (first 11 / 12, second 9 / 12) |
| **Total** | **103** | **103 / 103** |

Failures seen on the way (not fixed, they did not repeat on the next run of the file):

- `cell` / `bridge_loss_aborts_cell`, once: the cell aborted, but the newest alarm was
  AxisGroupError instead of BridgeLost, the vacuum was already off and the part did not reach the
  Quarantine bin after the restart; the abort came at a different point of the transfer.
- `hmi_access`: a panel command written by the test had no effect, once in each of two runs: the
  final Stop of `panel_suspend_unsuspend_for_operator_shift_reset_for_engineer` (the cell stayed
  in Execute), and in the next run the second recipe apply of
  `maintenance_changes_mode_and_override_engineer_applies_recipes` (Standard after HighSpeed; the
  belt stayed at 200 mm/s), which also failed the two cases after it that expect Standard. The
  same cases passed in the other runs; the cause is not known (the specs write several variables
  in one step, and the simulation runs in real time on a laptop shared with other jobs).
- `production` was first interrupted by a CODESYS hang (the toolkit restarted CODESYS); the
  run on a new simulation passed 3 / 3.

The new cases failed on the code before this change (2026-11-30): `hmi_access` (Empty full bins,
Suspend and Unsuspend refused with a reason), `hmi_ai` (advice source: `xTriageRule` missing,
`rTriageConfPct` 100 for a rule's advice) and `hmi_review` (Empty full bins and the automatic
unsuspend).

Earlier full run: 78 / 78 on v0.7.0 (2026-11-25), the 12 files that existed then.

The `HighSpeed` recipe (belt 200 mm/s, robot 800 mm/s) is tested only for writing its values
(`recipes.json`, `hmi_access.json`); no production run with it is recorded. At about 9 s per pick
and one part per 1000 mm of belt, 200 mm/s brings a part every 5 s, faster than one robot picks.

## 2. Python: unit and integration tests

`pytest` (with ruff, ruff format and pyright) on every pull request, on Ubuntu and Windows
runners. Rendering tests need an OpenGL context, which hosted runners lack: CI sets
`AIRC_SKIP_RENDER=1` and they run locally. The bridge loop is tested against a mock PLC
(`tests/integration/`): cycle timing, reconnect, capture answering, vision and decision workers
that never block the 20 ms cycle, video recorder.

## 3. End to end on the soft-PLC

`pytest -m codesys` drives CODESYS Control Win V3 x64 (the deployed application) with the twin
over OPC UA, starting the cell as an operator would (Clear, Reset, Start):

| Test | Scenario | Result |
|---|---|---|
| `test_e2e_sorts_by_class` | 300 s, ground-truth vision | pass: 30 spawned, 29 placed (11/8/10), 0 wrong, 0 missed, 0 lost; longest gap 34 ms |
| `test_e2e_faults_abort_and_recover` | E-stop, full bin, lost bridge, door open | pass: aborted (E-stop, 6 s), suspended (bin full, 16 s, resumed by itself), aborted (bridge lost, 6 s), aborted (door, 9 s), each recovered; 0 lost, 0 reconnects; the part on the cup at an abort went to Quarantine as designed |
| `test_e2e_picks_at_vision_positions` | 300 s, camera + YOLOE | pass: 30 captured, 30 valid answers, 28 placed (11/8/9), 0 wrong, 0 missed, 0 lost; position error \|dx\|+\|dy\| 2.2 mm mean; vision answer 561 ms mean; longest gap 312 ms |

## 4. Live operation from the HMI

Started with Reset and Start on the native CODESYS visualization (WebVisu):

| Run | Vision | Captured | Sorted | Wrong / missed / lost | Bridge cycle | Longest gap |
|---|---|---|---|---|---|---|
| 20 min | YOLOE | 87 | 78 (30/23/25) | 0 / 0 / 0 | 8.1 ms mean, 13.0 ms p95 | 256 ms |
| 6 min, recorded | YOLOE | 34 | 28 | 0 / 0 / 0 | 6.3 ms mean, 10.1 ms p95 | 199 ms |
| 2.5 min, Phase 4 bridge | YOLOE | 14 | 11 | 0 / 0 / 0 | 8.0 ms mean, 11.2 ms p95 | 200 ms |

Runs end on a timer, so the remaining captured parts were still on the belt or on their way to
a bin. In the 20-minute run bin A reached its capacity of 30 and the cell suspended, as designed.
The PLC's bridge watchdog is 500 ms; no run lost the bridge.

## 5. Vision benchmark

`airc eval vision --seed 301 --frames 500` (951 rendered parts, exact ground truth):
YOLOE visual prompts mAP@0.5 0.997, position error 2.0 mm mean / 3.1 mm p95, box orientation
1.0° p95; text prompts 0.138; YOLO26 COCO 0.058 (`docs/architecture/vision.md`).

The end-to-end tests in section 3 and the live runs in section 4 ran without THX-02 (the PLC's
rule sorted by class) and without defective parts.

## 6. THX-02, live on the free tier (v0.8.0, 2026-11-29)

THX-02 was called live, without an API key, on the hosted free tier:

- Quality on rendered crops of held-out parts (60 parts per seed, 20 ok / 20 rework / 20 scrap),
  with a reference image of a good part: accuracy 0.92 (seed 401) and 0.95 (seed 402), rework
  recall 1.00, no good part called defective; API round trip p50 174-177 ms
  (`experiments/results/quality_thx02_ref_40{1,2}.json`, [quality sorting](architecture/quality.md)).
- Alarm triage, one synthetic context per alarm type: THX-02 chose the rule's action for 12 of
  13 (`experiments/results/triage_thx02.json`, [ADR 0006](adr/0006-thx02-hosted-decision-layer.md)).

The cell runs live with THX-02 and defective parts (`p6_quality`, [demo](demo.md)), but no
end-to-end run of it is recorded as a results file.

## 7. Reviews

Each phase ended with an independent review of the whole branch; findings were fixed test-first
or recorded. Phase 5: no high-severity findings; the mode selector, the vision warm-up and the
test harness's decision flag were fixed.

## Found in this phase

- The end-to-end tests built the twin with the Phase 2 placeholder parts while the PLC picks at
  the scanned products' heights since Phase 3, so every grip failed ("vacuum not reached"). The
  live runs were not affected (`airc run` loads the scenario's parts). Fixed: the tests load the
  scenario's parts like the CLI.
- `airc plc start` keeps the runtime's process id per checkout, so a second checkout (a git
  worktree) started a second CODESYS Control next to the first; the two competed for the OPC UA
  port and a run lost its connection. Fixed: `start` adopts a runtime that is already running.
- Only the speed override was gated by user group (the HMI tool keeps access rights per card,
  not per button), and the demo build has no visualization accounts; the gate was removed and
  ADR 0010 states that the PLC protects the machine.

## Limits

- Simulation only: no real robot, camera or field bus. The vision results hold for rendered
  images; transfer to a real camera is not shown.
- Safety is modelled, not certified: the E-stop, door, watchdog and following-error logic is
  Structured Text in the ordinary PLC tasks, driven by simulated signals
  ([architecture](architecture/architecture.md#safety-and-security-what-this-is-and-is-not)).
- OPC UA is anonymous and unencrypted on the loopback interface only
  ([ADR 0008](adr/0008-softplc-runtime-and-opcua-security.md)).
- THX-02 is a hosted model that is not version-pinned: its numbers hold for the date they were
  measured (2026-11-29). It needs internet; offline, the PLC's rule decides.
- The soft-PLC runs under the CODESYS demo licence (stops after about 2 hours).
