# Running the demo

A 10-minute live demonstration of the cell: CODESYS soft-PLC with the operator HMI, the MuJoCo
digital twin and camera-based picking with YOLOE. Everything runs on this laptop; nothing is
reachable from the network.

## Before the demo (once, about 5 minutes)

```powershell
copy .env.example .env                                                      # test credentials for the local soft-PLC
python tools/uv_run.py --group vision airc vision export --prompts visual   # detector to OpenVINO (~1 min)
python tools/uv_run.py airc plc start                                       # CODESYS Control Win (soft-PLC)
python tools/uv_run.py airc plc deploy                                      # download the PLC application (~3 min)
```

The soft-PLC runs in demo mode for about 2 hours; after that, `airc plc stop` and `airc plc start`
again (no new deploy). Close other heavy programs and extra HMI browser tabs before the demo: the
twin, the camera model and CODESYS share the laptop, and an overloaded laptop makes the twin lag.

## The demo

1. **Start the twin** (with the 3D view). The quality scenario mixes in defective parts (15 %
   rework with a stain, 15 % scrap with a burn mark):

   ```powershell
   python tools/uv_run.py --group vision airc run --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml --viewer --duration 900
   ```

2. **Open the operator HMI** in a browser: <http://127.0.0.1:8081/webvisu.htm>
   (native CODESYS visualization, served by the soft-PLC). Four pages on the left rail:
   Overview, Robot, Alarms, System.
3. **Log in** on the System page: choose the role, type the PIN, press **Log in**. Demo PINs:
   Operator 1111, Maintenance 2222, Engineer 3333 (`GVL_Config`). The top bar shows the user.
   Each role has the rights of the one before it: Operator runs the cell; Maintenance adds Clear,
   mode, jog and speed override; Engineer adds the recipes and the shift reset. Without a login
   only Stop and Abort work; a refused command shows its reason in the top bar.
4. On the bottom bar press **Reset** (state goes Stopped → Idle), then **Start** (Starting →
   Execute; the robot homes and goes to its ready pose, the belt starts).
5. Parts arrive on the belt. At photo-eye PE1 the PLC asks the camera; YOLOE answers with the
   class and position, THX-02 with the quality (ok / rework / scrap); the PLC picks the bin and
   the robot picks the moving part. On the Overview the bin counters, OEE and parts per minute
   count up, and the "Camera sees" and "AI quality" lamps show the last answers.
6. **Show a fault:** press the E-stop in the twin's fault scenario
   (`--scenario config/scenarios/p2_faults.yaml`) or Abort on the HMI. The cell aborts and the
   alarm lamp lights on the Alarms page; under it, **AI advice for the alarm** shows the first
   corrective action (THX-02, or the rule mapping if THX-02 is off or late). Recover:
   **Acknowledge all**, **Clear** (needs Maintenance), **Reset**, **Start**.
7. **Manual mode** (Maintenance login): Stop, select **Manual** in the bottom bar, Reset, Start;
   the jog buttons on the Robot page move single joints (`Jog allowed` lamp). The speed override
   also needs Maintenance; the recipe (System page: Standard / High speed, only when stopped)
   needs the Engineer login, and Maintenance gets `Engineer login needed`.

## Recording a video instead

```powershell
python tools/uv_run.py --group vision airc run --vision yoloe --duration 300 --record experiments/demo/demo.mp4
```

Then press Reset and Start on the HMI; the video shows the showcase camera with time, PLC state
and placed parts.

## What to point out (PLC course)

- IEC 61131-3 Structured Text, object-oriented: function blocks with methods and properties,
  interfaces (`I_AlarmSink`), enums, structs; thin programs (`PRG_Main`).
- PackML (ISA-TR88.00.02) state machine with modes Production / Maintenance / Manual.
- CODESYS SoftMotion: a 6-axis kinematic group, conveyor tracking, `MC_` motion blocks.
- Alarm handling after ISA-18.2 (priorities P1-P3, acknowledge, newest alarm in the top bar).
- Watchdogs: bridge heartbeat (500 ms), joint following-error monitor, stale feedback.
- ISA-101 HMI: grey screens, colour only for abnormal states; login with roles and auto-logout
  in Structured Text (`FB_HmiAccess`, `FB_HmiPanel`), OEE in `FB_ProductionStats`.
- Tests: 90+ PLC test cases run in the CODESYS simulation (`tests/plc/*.json`) plus end-to-end
  tests on the real soft-PLC.
