# Done: fault-scenario robot clips (fs-<fault>)

All four finished on 2026-11-30 (estop, door before the pause; bridge, binfull at 10:22-10:35).
Nothing is running. Each folder `presentation/assets/renders/clips/fault-scenario-<fault>/` has
`fs-<fault>.mp4` (2560 x 1440, 30 fps), `fs-<fault>_grab.png`, `clip.json` (frame0_t_rec,
events_t_clip, per-frame sidecar, arm_bbox_px_1920), `fs-<fault>.DONE` and the empty `DONE`.

| fault | frames | frame 0 (rec s) | fault (clip s) | Execute again (clip s) | arm extent (1920 px) |
|---|---|---|---|---|---|
| estop | 1184 | 54.50 | 4.00 | 35.46 | x 551..1336, y 334..857 |
| door | 1184 | 54.50 | 4.00 | 35.46 | x 551..1336, y 334..857 |
| bridge | 1147 | 54.50 | 4.00 | 34.22 | x 551..1336, y 334..857 |
| binfull | 570 | 56.91 | 4.00 | 15.01 | x 551..1370, y 222..857 |

Camera (one for all four, `render_faults.py` `CAM`): free_camera(lookat=[-0.066, 0.1897, 0.3806],
distance=2.8755, azimuth=128, elevation=-21); the edit's robot window x 510..1410 (width 900).

To re-render one: delete its `fs-<fault>.DONE` and `DONE`, then (from C:\dev\airc-twinfix)
`python tools\uv_run.py --group vision python C:\dev\airc-deck\presentation\tools\twin\render_faults.py <fault> --normal`.
