# Running the demo

A 10-minute live demonstration of the cell: CODESYS soft-PLC with the operator HMI, the MuJoCo
digital twin, camera-based picking with YOLOE and quality sorting with THX-02. Everything runs on
this laptop; only THX-02 is reached over the internet, and nothing of the cell is reachable from
the network.

## Before the demo (once, about 5 minutes)

```powershell
copy .env.example .env                                                      # test credentials for the local soft-PLC
python tools/uv_run.py --group vision airc vision export --prompts visual   # detector to OpenVINO (~1 min)
python tools/uv_run.py airc plc start                                       # CODESYS Control Win (soft-PLC)
python tools/uv_run.py airc plc deploy                                      # download the PLC application (~3 min)
```

Close other heavy programs and extra HMI browser tabs before the demo: the twin, the camera model
and CODESYS share the laptop, and an overloaded laptop makes the twin lag.

**Record a backup video** while you rehearse, in case the network or the laptop fails on the day
(see [Recording a video](#recording-a-video-instead)).

## Shortly before the talk (about 10 minutes before)

1. **Restart the soft-PLC.** The CODESYS demo licence stops the runtime about 2 hours after it
   started. A restart begins a new 2-hour window; the program stays on the PLC, so no new deploy
   is needed:

   ```powershell
   python tools/uv_run.py airc plc stop
   python tools/uv_run.py airc plc start
   python tools/uv_run.py airc plc status     # OPC UA port open, PackML state 2 (Stopped)
   ```

   `airc plc stop` ends the process hard, so the retained values start from their initial values:
   the recipe is Standard again (`config/runtime.yaml`).
2. **Check the network for THX-02.** THX-02 is a hosted API (`https://api.hal-x.ai`, free tier
   without a key: 60 decisions per minute per IP; the hosted model is not version-pinned). Check
   that the laptop reaches it, for example `Test-NetConnection api.hal-x.ai -Port 443` shows
   `TcpTestSucceeded : True`. Avoid a shared network where many devices use the same public IP.
3. Have the backup video ready to play.

**If THX-02 is offline** the cell keeps running: each part waits for the 2.5 s decision
deadline, then the PLC's rule decides (the part goes to its type bin, or to Quarantine if vision
was unsure), and "AI decision late" lights on the Alarms page. The "AI quality" lamps stay dark,
and defective parts are **not** sorted out: they go to their type bins. The alarm advice comes
from the rule mapping instead of THX-02. To avoid the wait and the "AI decision late" lamps,
restart the twin with `--decision off`, say that quality sorting needs THX-02, and show the
backup video for it.

## The demo

1. **Start the twin** (with the 3D view). The quality scenario mixes in defective parts (15 %
   rework with a stain, 15 % scrap with a burn mark):

   ```powershell
   python tools/uv_run.py --group vision airc run --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml --viewer --duration 900
   ```

2. **Open the operator HMI** in a browser: <http://127.0.0.1:8081/webvisu.htm>
   (native CODESYS visualization, served by the soft-PLC). Four pages on the left rail:
   Overview (titled "Sorting cell"), Robot, Alarms, System. The top bar shows State, Mode, User
   and Message (the reason a command was refused, for 5 s).
3. **Log in** on the System page: choose the role, type the PIN on the keypad, press **Log in**.
   Demo PINs: Operator 1111, Maintenance 2222, Engineer 3333 (`GVL_Config`). The top bar shows the
   user. Each role has the rights of the one before it: Operator runs the cell; Maintenance adds
   Clear, mode, jog and speed override; Engineer adds the recipes and the shift reset. Without a
   login only Stop and Abort work; a refused command shows its reason in the top bar.
4. On the bottom bar press **Reset** (state goes Stopped → Idle), then **Start** (Starting →
   Execute; the robot homes and goes to its ready pose, the belt starts).
5. Parts arrive on the belt. At photo-eye PE1 the PLC asks the camera; YOLOE answers with the
   class and position, THX-02 with the quality (ok / rework / scrap); the PLC picks the bin and
   the robot picks the moving part. On the Overview the bin counters, OEE and parts per minute
   count up, and the "Camera sees" (Box / Jar / Can) and "AI quality" (Good / Rework / Scrap)
   lamps show the last answers.
6. **Show a fault:** press **Abort** on the Alarms page, or run the fault scenario instead of the
   quality scenario (`--scenario config/scenarios/p2_faults.yaml`: E-stop at 60 s, full bin at
   120 s, lost bridge at 180 s, open door at 240 s). The cell aborts and the alarm lamp lights on
   the Alarms page; under it, **Advice for the alarm** shows the first corrective action and
   **Advice from** who gave it: THX-02 (with its confidence) or the rule mapping if THX-02 is off
   or late. Recover: **Acknowledge all**, **Clear** (needs Maintenance), **Reset**, **Start**.
   A bin that really fills up suspends the cell: **Empty full bins** (Maintenance) empties it and
   the cell resumes by itself (the scenario's injected full bin is a stuck sensor and stays full
   until the fault ends).
7. **Manual mode** (Maintenance login): Stop, select **Manual** in the bottom bar, Reset, Start;
   the jog buttons on the Robot page move single joints (`Jog allowed` lamp). The speed override
   also needs Maintenance; the recipe (System page: Standard / High speed, only when stopped)
   needs the Engineer login, and Maintenance gets `Engineer login needed`.
   Show **High speed** only as an Apply (the Belt speed and Robot speed cards change from 100 to
   200 mm/s and 500 to 800 mm/s), then apply Standard again: the HighSpeed recipe is only tested
   for writing its values, not in production, and at 200 mm/s parts come faster than the robot
   picks.

A bin holds 30 parts and a full bin suspends the cell, so a live run of more than about 15
minutes needs **Empty full bins** on the Alarms page (Maintenance); the cell then resumes by itself.

## What the HMI shows, and what it does not

The four pages show exactly what `hmi/build_screens.py` describes:

| Page | Cards |
|---|---|
| Overview ("Sorting cell") | the line (conveyor, camera, robot, gripper, bins), six bin counters, OEE, parts per minute, Camera sees, AI quality, Safety (E-stop, door, twin connected, alarm pending), Pause (Suspend / Unsuspend) |
| Robot | measured joints J1-J6 (the bar's marker is the PLC setpoint), jog J1-J6, robot status lamps (Jog allowed, Moving, Vacuum on, Twin connected, Following error), speed override, largest following error of the last minute, belt speed |
| Alarms | P1 critical, P2 error and P3 warning lamps, Advice for the alarm, Advice from (THX-02 (AI) / Rule (fallback)), THX-02 confidence, Acknowledge all / Clear / Abort / Empty full bins |
| System | role, PIN keypad, PIN digits, Log in / Log out, logged-in role, Shift reset, parts this shift, recipe selector, Apply, belt and robot speed |

Every page has the machine bar (state and pick step), the top bar (State, Mode, User, Message)
and the bottom bar (mode selector, Reset, Start, Stop).

Not on any page, although the PLC prepares or accepts them: the newest alarm text, alarm time
stamps and history, the OEE factors (availability, performance, quality), the counts per
quality, the vision confidence and pose, the AI decision probability and the AI/fallback
counters. The design's eight screens (spec §9.2) became these four pages
([ADR 0010](adr/0010-operator-hmi.md)). The top-right "Login" button of the generated frame
belongs to CODESYS's own visualization user management, which this build does not use; log in on
the System page. (The README screenshots paint over that button and the "Demo mode" badge.)

## Recording a video instead

```powershell
python tools/uv_run.py --group vision airc run --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml --duration 600 --record experiments/demo/demo.mp4
```

Then press Reset and Start on the HMI; the video shows the showcase camera with time, PLC state
and placed parts. Videos are not committed (`.gitignore`).

## What to point out (PLC course)

- IEC 61131-3 Structured Text, object-oriented: function blocks with methods and properties,
  interfaces (`I_AlarmSink`), enums, structs; thin programs (`PRG_Main`).
- PackML (ISA-TR88.00.02) state machine with modes Production / Maintenance / Manual.
- CODESYS SoftMotion: a 6-axis kinematic group, conveyor tracking, `MC_` motion blocks.
- Alarm handling after ISA-18.2: priorities P1-P3, latching until the condition is gone and the
  alarm is acknowledged, one-shot events.
- Watchdogs: bridge heartbeat (500 ms), joint following-error monitor, stale feedback. The safety
  logic is modelled in the PLC program, not certified.
- ISA-101 HMI: grey screens, colour only for abnormal states; login with roles and auto-logout
  in Structured Text (`FB_HmiAccess`, `FB_HmiPanel`), OEE in `FB_ProductionStats`.
- Tests: 103 PLC test cases in 16 files for the CODESYS simulation (`tests/plc/*.json`; last full
  run 103/103 on 2026-11-30) plus end-to-end tests on the real soft-PLC.
