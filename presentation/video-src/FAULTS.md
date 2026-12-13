# Video edit: the fault-scenario videos are done (10:34)

All four were rendered by the detached runner at full priority and checked by it: duration, 1920x1080, video only,
faststart, and the poster equals frame 0. Review frames are in `_frames/review_faults/`.

| Video | Length | Size |
|---|---|---|
| fault-scenario-estop.mp4 | 20.2 s | 2.3 MB |
| fault-scenario-door.mp4 | 20.2 s | 2.3 MB |
| fault-scenario-bridge.mp4 | 21.0 s | 2.2 MB |
| fault-scenario-binfull.mp4 | 12.9 s | 1.6 MB |

Each has a `.jpg` poster (frame 0) and a `.timing.json` in `presentation/assets/video/`.

**Re-render after a change**: delete `assets/video/fault-scenario-<fault>.mp4`, then run
`powershell -NoProfile -ExecutionPolicy Bypass -File tools/start_faults_offline.ps1` from `presentation/video-src`.
The runner skips faults whose video is newer than its clip and passes the check. It takes about 3–4 min per video.

## As it was (runner notes)

## Already shipped

These are in `presentation/assets/video/`, each with a frame-0 poster:

| File | Length |
|---|---|
| full-run | 33.4 s |
| softmotion | 12.0 s |
| camera-eye | 20.8 s |
| camera-eye-square | 20.8 s |
| defect-sorting | 16.0 s |
| title-loop | 14 s |

## Running now

`tools/run_faults_offline.py` runs as a detached process (started by `tools/start_faults_offline.ps1` through WMI). It needs no network: GSAP and the fonts are local, and npm prefers its offline cache. For each fault in turn (estop, door, bridge, binfull) it:

1. Waits for the render agent's clip: `presentation/assets/renders/clips/fault-scenario-<fault>/fs-<fault>.mp4`, plus `clip.json`, plus a `DONE` marker.
2. Runs `tools/fault_variants.py`, which rebuilds the composition and `assets/video/fault-scenario-<fault>.timing.json` from the ops file and the clip offset.
3. Runs `tools/sync_assets.py`, which copies the clip and the HMI captures in.
4. Runs `tools/deliver.py fault-scenario-<fault>`, which renders, encodes and writes the frame-0 poster.
5. Checks the result: the duration matches the timing file, 1920 x 1080, video only, faststart, the poster equals frame 0, and the file is 12 MB or less.

## Check progress

- `logs/faults_status.json`: per fault, `waiting` / `rendering` / `done` / `failed`, with the check results and the runner's pid.
- `logs/run_faults.log`: one line per step. `logs/<fault>.log`: the full tool output.
- Is the runner alive? `Get-Process -Id <pid from faults_status.json>`

## Restart

Run `powershell -File tools/start_faults_offline.ps1` from `presentation/video-src`. It is safe to run again: a fault whose video is newer than its clip and passes the check is skipped.

To run a single pass in the foreground without waiting for clips: `python -I tools/run_faults_offline.py --once`.

## What the variant tables hold (`tools/fault_variants.py`)

- **Source**: everything comes from the live runs.
  - `fault-scenario-<fault>.ops.json` gives the event times, the eState changes and the screenshot times.
  - The rings are boxes measured on the new HMI build: P1 rows, advice rows, the THX-02 confidence, Ack / Clear / Empty full bins / Reset / Start.
- **Advice**, as recorded:
  - estop: ReleaseEStop, 97 %
  - door: CloseDoor, 99 %
  - bridge: CheckRobot, 98 %. The bridge ring goes Twin bridge lost, then Following error fault, then "Check the robot".
  - binfull: EmptyBin, 99 %
- **Causes**: GVL_Bridge.xEStopOk, GVL_Bridge.xDoorClosed, fbCell.fbWatchdog.xLost, GVL_Bridge.axBinFull[0].
- **Honest time compression**: real time runs inside each segment, and the film cuts between operator steps (the PIN logins are skipped). The robot pane's clock shows the real time since the fault and flashes at every cut. The segments are listed in each timing file (`real_from` / `real_to`).

| Fault | Film | Real walk |
|---|---|---|
| estop | 20.2 s | 31.4 s |
| door | 20.2 s | 31.4 s |
| bridge | 21.0 s | 29.8 s |
| binfull | 12.9 s | 11.0 s |

- **Layout**: the robot pane is 900 px wide and shows the pulled-back camera's window x 510–1410 at 1:1. The HMI pane is 1006 px wide.
