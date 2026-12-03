# Slide briefs

Each slide agent builds ONE slide, following CONTRACT.md and the design spec. These briefs say WHAT the slide
must show. The HOW is the agent's craft: layout, motion, interaction. Every slide is visual first; text is minimal.
Facts beyond what is listed here: the feature catalogue (local working file, not in the repo)
(verified catalogue, with sources). Never invent numbers.

## 01 Title (state Idle)
- "Industrial Robot Control System", huge.
- The BHOS logo (assets/brand/bhos-navy.png) at the top left.
- No team names, no subtitle (one tiny mono label is allowed, e.g. "PLC · HMI · AI").
- The full-bleed or dominant visual is the title loop video `assets/video/title-loop.mp4`, with its poster
  `assets/renders/recon/02_hero_cell_3q_from_infeed.png` until the video exists. Compose so the robot is the star and
  the title sits on a clean area (a paper panel, or a lime swatch over the image).
- Subtle motion on entry. Two live chips: `GVL_Bridge.eState = IDLE` → it ticks to `EXECUTE` after a few
  seconds, and `GVL_Bridge.ePickStep = …` cycling.

## 02 What we built (state Starting)
- One sentence at most, e.g. "A PLC sorts a moving line by type and by quality."
- Video `assets/video/full-run.mp4`, with the poster `assets/renders/recon/01c_hero_cell_3q_close.png`, large.
- Three stat blocks:
  - **28/29** parts placed end to end on the soft-PLC, **0** wrong bins;
  - **6** bins;
  - **3** part types × 3 qualities.

  Choose the best three; this is the only "overview numbers" moment.

## 03 The system at a glance (state Starting)
A hub diagram.
- **Centre:** the CODESYS soft-PLC (logo assets/logos/codesys.png; mono "IEC 61131-3 · PackML · SoftMotion").
- **Around it:**
  - the MuJoCo digital twin (logo mujoco.png), linked over "OPC UA · 20 ms";
  - camera + YOLOE (ultralytics.png; OpenVINO logo if present in assets/logos/);
  - THX-02 (huggingface.png; "HAL-X THX-02");
  - the operator HMI (CODESYS web visu).
- **Steps:**
  1. twin ↔ PLC (setpoints out, feedback in);
  2. camera → PLC (part type + pose);
  3. THX-02 → PLC (quality, alarm advice);
  4. HMI ↔ PLC (commands, view).

  Each link lights up and a pulse travels along it. The PLC stays visibly in charge: "AI advises. The PLC decides."
  (the only sentence).

## 04 The journey of one part (state Execute, section "FLOW")
Lane flow, like src/_ref/control-room-2.png, in the Launch palette.
- **Lanes:**
  - Digital twin: conveyor CV-101 → photo-eye PE-1 → camera;
  - Vision + AI: YOLOE → THX-02;
  - Soft-PLC: decide bin (PackML Execute);
  - back in the twin: robot R-1 (6 axes) → bin (BN-1…6).
- Icons from the sprite, animated: the belt rollers turn, the lens sweeps, the arm moves, the bin lid drops.
- A part travels the wires with a little snap; at each node, chips update with real variable names:
  - `udiPartId = 27`;
  - `xPE1 = TRUE`;
  - `class = can`;
  - `eQuality = Ok`;
  - `eBin = TypeC`;
  - `ePickStep = Grip`;
  - `uiCount[TypeC] +1`.
- It loops through 3 cases: box ok → TypeA, jar rework → Rework, can scrap → Scrap.
- Optional steps: highlight each lane.
- Timing facts, at most two:
  - decision deadline 2.5 s, otherwise the PLC's fallback rule;
  - THX-02 answers in ~175 ms (p50).

## 05 The PLC (state Execute, section "PLC")
- CODESYS V3.5 SP22 soft-PLC, IEC 61131-3 Structured Text, object-oriented.
- **Visual:** the plc/src structure as a calm architecture map. Layers top to bottom:
  - Programs (PRG_Main);
  - Process (FB_SortingCell, FB_PickSequence, FB_PartTracker);
  - Equipment (FB_Robot, FB_Conveyor, FB_VacuumGripper, FB_PhotoEye, FB_Bin, FB_SafetyMonitor);
  - Framework (FB_PackMLStateMachine, FB_AlarmHandler);
  - Comm (GVL_Bridge, OPC UA);
  - HMI (FB_HmiPanel, FB_HmiView, FB_HmiAccess).
- **Tasks, as a timing strip:** MainTask 4 ms (motion bus cycle), CommTask 50 ms, VISU 100 ms.
- **Stats:**
  - **97/97 PLC tests pass** in the CODESYS simulation;
  - 20 function blocks;
  - 50 OPC UA tags.
- No code.

## 06 PackML (state Execute, section "PLC")
- An interactive ISA-TR88 PackML state machine, drawn cleanly (the 17 states; emphasise the main loop Stopped →
  Resetting → Idle → Starting → Execute and the Abort/Clear and Suspend paths).
- Steps walk through a real run:
  1. Reset → Idle;
  2. Start → Execute;
  3. a bin is full → Suspended → auto Unsuspend;
  4. E-stop → Aborting → Aborted → Clear → Stopped.

  The current state glows lime; a mono chip shows `GVL_Bridge.eState = …`.
- Modes as three pills: Production (100 %), Maintenance (25 % speed), Manual (jog only). Mode change only when
  Stopped, Idle or Aborted.

## 07 SoftMotion: picking from a moving belt (state Execute, section "PLC")
- Video `assets/video/softmotion.mp4`, with the poster `assets/renders/recon/04_gripper_above_part.png`, as the
  hero.
- Beside it, the pick sequence as a vertical step list that lights in sync with the video, or on click steps:
  Wait part → Track belt (MC_TrackConveyorBelt) → Approach → Descend → Grip (vacuum) → Lift → Move to bin → Release.
- Small facts:
  - 6-axis kinematics (SM3_Robotics);
  - the conveyor is a virtual axis;
  - the pick window is PE2 to the window end.
- Labels for "6-axis" and "vacuum gripper" only if they point at something real in the video.

## 08 Which bin? (state Execute, section "PLC")
- An animated decision tree (F_SelectBin):
  1. vision missing or confidence < 0.6 → Quarantine;
  2. AI says identification unreliable → Quarantine;
  3. quality Scrap → Scrap;
  4. quality Rework → Rework;
  5. else the type bin: Box → A, Jar → B, Can → C.
- A part token falls through the tree on each step into one of 6 bins drawn at the bottom (use the bins icon or a
  clean drawing).
- Fallback: no AI answer within 2.5 s → the PLC's rule decides (the part counts as ok).

## 09 Safety and alarms (state Execute, section "PLC")
- **Three columns of priority (ISA-18.2):**
  - **P1 critical → Abort:** E-stop, safety door, twin bridge lost, robot axis error, following error > 5°, joint
    feedback stale;
  - **P2 error → Stop:** conveyor axis error, no vacuum at grip, vacuum lost in transfer, part queue full;
  - **P3 warning → keeps running:** following error > 2°, part passed unpicked, a bin is full (→ Suspend), no
    vision result, AI decision late, low vision confidence.
- Icons from the sprite (estop, door, bridge, warning, bell, shield).
- One line: "Stop and Abort work for everyone, even logged out."
- Steps reveal P1, then P2, then P3.
- Watchdog fact: the bridge heartbeat is 500 ms.

## 14 What the camera sees (state Execute, section "AI")
- The YOLOE overlay `assets/renders/recon/12_ok_box_ai_overlay.png`, or the scrap one, big, with HTML annotations:
  mask → class + confidence → pick point and yaw.
- Logos: Ultralytics, OpenVINO (if present).
- **Stats:**
  - mAP@0.5 **0.997**;
  - position error **2.0 mm** mean (3.1 mm p95);
  - 951 rendered parts.
- **Contrast:** text prompts 0.138, COCO YOLO 0.058. This shows why visual prompts were chosen; use it as a small
  bar comparison.
- Sources line: "Parts: Google Scanned Objects (CC BY 4.0) · YOLOE (Ultralytics)".

## 15 Quality with THX-02 (state Execute, section "AI")
- **Visuals:**
  - the ok / rework / scrap close-ups (assets/renders/recon/10_parts_ok_rework_scrap.png or the extras);
  - the reference + crop pair (12_scrap_box_thx02_input_pair.png).
- **Story in 2 steps:**
  1. the crop alone → accuracy **0.42**;
  2. with a good part as the reference → **0.92** / **0.95** (two held-out sets of 60).
- Rework recall 1.00. Defect precision 1.00 (no good part called defective).
- Logo: Hugging Face. Mono label "HAL-X THX-02".

## 16 AI advice on alarms (state Execute, section "AI")
- When an alarm stops the cell, THX-02 suggests the first action (e.g. E-stop → "Release the emergency stop", bin
  full → "Empty the full bin").
- **12 of 13** alarm types match the engineers' rule table (confidence 0.93–1.00, ~140 ms).
- If THX-02 is late (> 3 s) or offline, the rule answers. The advice is shown only while its alarm is pending.
- Visual: an alarm card → the advice card animation; a small table of 3–4 examples.
- The line "AI advises. The PLC decides." appears here or on slide 03, not both: use "Advisory only" here.

## 17 The digital twin (state Execute, section "TWIN")
- MuJoCo digital twin.
- Renders:
  - 02_hero_cell_3q_from_infeed;
  - 11b_sensors_labeled, or better an unlabelled one from extras with HTML labels;
  - 05_robot_holding_scrap_over_bin;
  - 06b_conveyor_parts_front.
- Show the sensors (PE1 camera trigger, PE2 pick window start, camera), the vacuum gripper, the 6 bins.
- The bridge runs a 20 ms cycle over OPC UA (config/twin.yaml bridge_period_s); PLC kinematics = twin kinematics within 0.5 mm / 0.1° (11 reference
  poses); camera calibration 0.06 px RMS.
- Interactive: steps switch the hero image between angles (crossfade) with hotspot labels.
- Logo: MuJoCo.

## 18 Scenarios (state Completing)
- Faults tested on the real soft-PLC, each recovered with 0 parts lost:
  - E-stop → Abort;
  - door open → Abort;
  - bin full → Suspend, auto-resume;
  - bridge lost → Abort.
- Video `assets/video/fault-scenario.mp4` (split screen: HMI and robot), with a poster from recon until it exists.
- A timeline strip under the video: alarm → AI advice → Acknowledge → Clear → Reset → Start.
- Also "20-minute live run: 78 sorted, 0 wrong, 0 missed, 0 lost".

## 19 Team (state Complete)
- Three people, photos uncropped (no face-crop circles; use the full images with a consistent frame):
  - Avaz Asgarov (assets/team/avaz.png);
  - Kazim Mammadli (kazim.jpg, only 400x400: keep the cards ≤ 400 px wide);
  - Punhan Gulubayli (punhan.png).
- Names only, no role lines (owner, 2026-11-30).
- The BHOS logo.

## 20 Live demo (state Complete)
- A big "Live demo", with the robot loop video or a still in the background, a lime accent, and nothing else.

## 21 Thank you (state Complete)
- "Thank you." huge.
- QR code (assets/icons/qr-github.svg when it exists; until then a placeholder square) and the URL
  github.com/AvazAsgarov/codesys-ai-industrial-robot-control.
- The BHOS logo.

## HMI slides 10–13 (state Execute, section "HMI")
Shared rules:
- The screenshots live in assets/hmi/<page>.png (overview, robot, alarms, system). Until the real 1920×1080 captures
  arrive they are the old 960×540 live shots (blurry, with warnings lit): build the layout now, place every hotspot
  in percent of the image (left/top %), so the swap to 1920×1080 keeps positions. The captures will have the CODESYS
  "Demo mode" corner and the frame's "Login" button masked.
- The screenshot is the hero: big, in a device-like frame, sharp. Steps highlight one region at a time (a lime ring
  or a dimmed surround with a clear window, optionally a smooth zoom into the region) with a 2–4 word label that
  points at the real control. Labels say what the operator gets, not code.
- Facts and page contents: FEATURES.md section 2 (2.1 frame, 2.2–2.5 pages). Name things as the HMI names them.
- No text that repeats the title; no paragraph text; chips with real GVL_Hmi / GVL_HmiView variable names are welcome.

### 10 HMI: Overview
- Page "Overview" (title "Sorting cell"). 4–5 steps, e.g.: PackML state and mode; the line mimic (belt, parts,
  robot, bins); bin fill and counters; production/OEE; the command bar (Reset, Start, Stop, Abort). Choose what the
  page really shows.

### 12 HMI: Robot
- Page "Robot" (title "Robot", "6-axis arm R-1"). Steps: joint bars (measured positions, PLC setpoint as a marker), jog per axis
  (Manual mode, Maintenance and up), speed override, following error. Make clear jog only works in Manual mode.

### 13 HMI: Alarms + AI advice
- Page "Alarms". Steps: the alarm list with P1 red / P2 / P3 amber and timestamps; the AI advice card for the active
  alarm (it shows only while its alarm is pending; THX-02 or the rule as fallback); Acknowledge all and Clear.
- Do not repeat slide 16's numbers (12 of 13); this slide is about what the operator sees and does.

### 11 HMI: Roles (moved before Robot and Alarms: they depend on roles)
- Three role images (assets/ai/operator.png, maintenance.png, engineer.png: transparent 3D renders) with each role's
  rights as a ladder (each role adds to the one before), exactly:
  - everyone (logged out): Stop, Abort;
  - Operator: + Reset, Start, Suspend, Unsuspend, Acknowledge;
  - Maintenance: + Clear, mode change, jog, speed override;
  - Engineer: + recipes (process parameters), shift reset.
- The PIN keypad from the System page (crop of assets/hmi/system.png) shows how to log in; do not print the PINs.
- Roles live in Structured Text (FB_HmiAccess / FB_HmiPanel), not in CODESYS user management: one mono line at most.
