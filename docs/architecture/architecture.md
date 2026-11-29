# Architecture

![System architecture: control layers and data flows](diagrams/system-layers.svg)

*Editable source: [`diagrams/system-layers.drawio`](diagrams/system-layers.drawio).* The diagram
and the table show the system as built (v0.8). The
[system design](../specs/2026-11-23-system-design.md) is the design-stage plan; where the build
differs, the ADRs record why.

## Layers

| Layer | Runs | Cycle | Responsibility |
|---|---|---|---|
| **L3 Supervisory AI** | THX-02 client in the decision worker thread + THX-02 hosted API | async: per part, 2.5 s deadline; per alarm episode, 3 s deadline | Quality (ok / rework / scrap) and identification check per part; first corrective action for an alarm (triage). Without an answer: the PLC's rule and the bridge's rule advice ([ADR 0006](../adr/0006-thx02-hosted-decision-layer.md)) |
| **L2 Perception** | Vision worker thread | once per part, at PE1; detector about 170 ms on CPU | YOLOE-26s-seg with visual prompts, no training, OpenVINO ([ADR 0009](../adr/0009-yoloe-visual-prompts.md)); pose (x, y, θ) on the belt from the mask |
| **L1 Integration** | Python OPC UA bridge (`airc run`) | 20 ms | Tag exchange, heartbeat, part records, run report and THX-02 recording |
| **L0 Control** | CODESYS Control Win V3 x64 soft-PLC | `MainTask` 4 ms, `CommTask` 50 ms, `VISU_TASK` 100 ms ([ADR 0007](../adr/0007-plc-task-model-alarms-recipes.md)) | PackML, SoftMotion axis group, conveyor tracking, alarms, interlocks, watchdogs, production statistics; WebVisu HMI with four pages and a PIN login for Operator, Maintenance and Engineer ([ADR 0010](../adr/0010-operator-hmi.md)) |
| **Plant** | MuJoCo digital twin | 2 ms physics, 10 steps per bridge cycle; camera rendered once per capture | Robot servo joints, belt, parts, suction gripper, photo-eyes, bins; inspection camera `cam_inspect` 750 mm from PE1, tilted 25° down the belt ([vision](vision.md)) |

**Rule:** a slower layer never blocks a faster one. The PLC never waits on vision or AI; a late
decision triggers the fallback policy.

## Safety and security: what this is and is not

- **Safety is modelled, not certified.** The E-stop, the safety door, the bridge and feedback
  watchdogs (500 ms) and the following-error limits are Structured Text in the ordinary PLC
  tasks (`FB_SafetyMonitor`, `FB_BridgeWatchdog`, `FB_JointMonitor`), driven by simulated
  signals. There is no safety PLC, no SIL/PL rating and no physical fence, door or E-stop button
  in the twin (they are signals). See [PLC architecture](plc.md).
- **OPC UA is anonymous and unencrypted, bound to the loopback interface only**, and the
  installer's firewall rule is disabled; `airc plc start` refuses to start while that rule is
  enabled ([ADR 0008](../adr/0008-softplc-runtime-and-opcua-security.md)). OPC UA writes to
  `GVL_Hmi` do not pass the HMI's role checks.
- **The HMI login is a classroom demo:** fixed PINs in `GVL_Config`, not a security measure
  ([ADR 0010](../adr/0010-operator-hmi.md)).
- **THX-02 is an external hosted service** that needs internet; only rendered images and
  synthetic cell data are sent to it. Without it the PLC's rule decides
  ([ADR 0006](../adr/0006-thx02-hosted-decision-layer.md)).

## Who is master of what

| Quantity | Master | Followers |
|---|---|---|
| Joint setpoints, TCP pose, conveyor position | PLC (SoftMotion virtual drives) | Twin servo joints track them |
| Measured joint position, velocity, torque | Twin (simulated servos) | PLC supervises (following error, stall) |
| Physical object state | Twin | PLC learns via simulated sensors |
| Part identity, class, quality, destination | Vision + THX-02, written into the PLC part queue | PLC owns the record once written |

## Life of a part

1. The twin spawns a part upstream.
2. Photo-eye PE1 → the PLC latches the belt position, assigns a part id and requests a capture.
3. The vision service detects the part and computes its belt coordinates.
4. The bridge writes the record to the PLC and sends crop + metadata to THX-02 asynchronously,
   with a reference image of a good part of the detected class (`assets/quality_refs/`).
5. THX-02 returns quality and identification reliability; the bridge writes them into the record.
6. The PLC selects the bin: quarantine (uncertain) → rework / scrap (defective) → type bin (good).
7. The robot tracks the belt, picks with suction and places the part; bin sensors confirm.

Details: [system design §4](../specs/2026-11-23-system-design.md) and the
[architecture decision records](../adr/).

## Glossary: one thing, several names

The same item has different names in the PLC, the HMI, the configuration and the docs:

| Item | PLC (`E_Bin`, class index) | HMI | Configuration and docs |
|---|---|---|---|
| Part type A | `TypeA`, class 0 | Type A (box), Box | `probiotic_box` (`config/parts.yaml`) |
| Part type B | `TypeB`, class 1 | Type B (jar), Jar | `vitamin_jar` |
| Part type C | `TypeC`, class 2 | Type C (can), Can | `coffee_can` |
| Good part | `E_Quality.Ok` | Good (AI quality lamp) | `ok` (THX-02 answer, scenario defects) |
| Stained part | `E_Quality.Rework` | Rework | `rework` |
| Burnt part | `E_Quality.Scrap` | Scrap | `scrap` |
| Start page | - | page `Overview`, title "Sorting cell" | Overview |
| Fast recipe | `HighSpeed` (`GVL_Recipe_Cell.asNames`) | High speed | HighSpeed |
| An alarm | text in `GVL_AlarmDefs` (e.g. "Connection to the digital twin bridge lost") | short label (e.g. "Twin bridge lost") | `E_AlarmId` name (e.g. `BridgeLost`) |

`type_a`, `type_b` and `type_c` in `config/twin.yaml` are the Phase 2 placeholder shapes, used
only by tests and by a scenario that sets `parts: placeholder`; the scenarios in
`config/scenarios/` use the scanned parts.
