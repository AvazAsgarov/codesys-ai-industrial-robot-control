"""Slide 03b: 15 s of a recorded run, as a clip of the twin plus the signals the PLC got.

Writes ``assets/video/measure.mp4`` / ``.jpg`` (the footage) and ``measure.timing.json`` (the build
inlines it into the slide): the recorded traces and, every 0.1 s, the pixels of the things that move
(joints, cup, the part), so the slide can pin its markers on them. Nothing is smoothed or invented: the
signals are the recording's, the ruler end is the PLC's own estimate (FB_PartTracker.CurrentX).

Usage (from the repository):
    python tools/uv_run.py --group vision python presentation/tools/twin/render_measure.py
        --rec <folder>/deck_quality_1 [--grab 1.5 6 12.5 --out DIR]
"""

import argparse
import json
import math
import subprocess
from bisect import bisect_right
from pathlib import Path

import cv2
import numpy as np
from deckkit import MM, VIDEO, Shot, free_camera, make_twin, project_free
from record_trajectory import load
from render_clip import Playback, below_normal_priority

PART = 41  # the box of the clip (PLC part id); the recording's part before it and after it stay in
LEAD, LENGTH, FPS, STEP = 1.0, 15.0, 30, 0.1
FW, FH = 988, 852  # the slide's frame
CAM = ([-0.55, -0.12, 0.10], 2.35, 34.0, -23.6)
POSTER_S = 12.5  # the next part breaks PE1 while the cup holds this one


def edges(rows: list[dict], t0: float, get) -> dict:  # noqa: ANN001
    """A BOOL as its value at 0 and the times it changes."""
    v = [bool(get(r)) for r in rows]
    return {
        "v0": int(v[0]),
        "at": [round(r["t"] - t0, 2) for r, a, b in zip(rows[1:], v, v[1:], strict=False) if a != b],
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--rec", type=Path, required=True)
    p.add_argument("--grab", type=float, nargs="*")
    p.add_argument("--data-only", action="store_true", help="write the timing.json, keep the footage")
    p.add_argument("--out", type=Path, default=VIDEO)
    args = p.parse_args()
    below_normal_priority()
    arrays, meta = load(args.rec.resolve())
    rows = [json.loads(x) for x in args.rec.with_suffix(".jsonl").open(encoding="utf-8")]
    vision = [e for e in meta["events"] if e["kind"] == "vision" and e["msg"]["valid"]]
    mine = next(e for e in vision if e["msg"]["part_id"] == PART)
    k0 = next(i for i, r in enumerate(rows) if r["plc"]["capture"]["part_id"] == PART)
    while rows[k0 - 1]["twin"]["pe1"]:
        k0 -= 1
    t0 = rows[k0]["t"] - LEAD
    capture = next(r["plc"]["capture"] for r in rows if r["plc"]["capture"]["part_id"] == PART)
    win = [r for r in rows if t0 <= r["t"] <= t0 + LENGTH]
    ts = [r["t"] for r in rows]

    ss = 1.5
    w, h = round(FW * ss), round(FH * ss)
    twin = make_twin(parts=meta["model"]["parts"], width=2 * w, height=2 * h)
    play = Playback(twin, arrays)
    shot = Shot(twin, w, h, 2)
    cam = free_camera(CAM[0], *CAM[1:])
    g, d = twin.geo, twin.data
    half = twin.cfg.belt.width_mm / 2

    def px(q: object) -> list[int]:
        x, y = project_free(twin.model, cam, np.asarray(q, float), FW * 4, FH * 4)
        return [round(x / 4), round(y / 4)]

    def belt(x: float, y: float, z: float = 0.0) -> list[int]:
        return px([(g.belt_origin_x + x) * MM, (g.belt_origin_y + y) * MM, twin.belt_top_m + z * MM])

    if args.grab:
        for t in args.grab:
            play.apply(t0 + t)
            cv2.imwrite(str(args.out / f"measure_{t:g}.png"), shot.rgb(cam)[:, :, ::-1])
        return

    grip = next(r["t"] for r in win if r["twin"]["vacuum_ok"] and r["t"] > t0 + LEAD + 8)
    track: dict[str, list] = {"joints": [], "cup": [], "ruler": [], "travel": []}
    joints: list[list[float]] = [[], [], []]
    belt_mm: list[float] = []
    tcp = twin.model.site("tcp").id
    for i in range(round(LENGTH / STEP) + 1):
        t = t0 + i * STEP
        play.apply(t)
        r = rows[max(0, bisect_right(ts, t) - 1)]
        track["joints"].append([c for k in (0, 1, 2, 4) for c in px(d.xanchor[twin.model.joint(f"j{k + 1}").id])])
        track["cup"].append(px(d.site_xpos[tcp]))
        at = rows[max(0, bisect_right(ts, min(t, grip)) - 1)]
        travel = max(0.0, at["plc"]["belt_pos_mm"] - capture["belt_pos_mm"])
        track["ruler"].append(belt(mine["msg"]["x_mm"] + travel, half))
        track["travel"].append(round(travel))
        for q, rad in zip(joints, r["twin"]["joint_pos_rad"], strict=False):
            q.append(round(math.degrees(rad), 1))
        belt_mm.append(round(r["plc"]["belt_pos_mm"]))
    lens = twin.model.camera("cam_inspect").id
    zpe = twin.cfg.photo_eye_height_mm
    data = {
        "source": args.rec.name,
        "t0_rec": round(t0, 3),
        "duration_s": LENGTH,
        "poster_s": POSTER_S,
        "step_s": STEP,
        "pe1": edges(win, t0, lambda r: r["twin"]["pe1"]),
        "pe2": edges(win, t0, lambda r: r["twin"]["pe2"]),
        "vac": edges(win, t0, lambda r: r["twin"]["vacuum_ok"]),
        "vac_on": edges(win, t0, lambda r: r["plc"]["vacuum_on"]),
        "vel": sorted({round(r["plc"]["belt_vel_mm_s"], 1) for r in win}),
        "pose": [
            {"at": round(e["t"] - t0, 2), "part": e["msg"]["part_id"], "x": round(e["msg"]["x_mm"], 1),
             "y": round(e["msg"]["y_mm"], 1), "yaw": round(e["msg"]["theta_deg"], 2)}
            for e in vision if t0 - 11 < e["t"] < t0 + LENGTH
        ],
        "joints": joints,
        "belt": belt_mm,
        "px": {
            "pe1": [belt(g.pe1_x, -half - 36, zpe), belt(g.pe1_x, half + 20, zpe)],
            "pe2": [belt(g.pe2_x, -half - 36, zpe), belt(g.pe2_x, half + 20, zpe)],
            "lens": px(d.cam_xpos[lens]),
            "view": [belt(g.pe1_x + dx, dy) for dx, dy in ((-190, -half), (190, -half), (190, half), (-190, half))],
            "zero": belt(mine["msg"]["x_mm"], half),
            **track,
        },
    }  # fmt: skip
    (args.out / "measure.timing.json").write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    if args.data_only:
        return
    play.apply(t0 + POSTER_S)
    cv2.imwrite(str(args.out / "measure.jpg"), shot.rgb(cam)[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 90])
    ff = subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
         "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-g", "15", "-pix_fmt", "yuv420p", "-an",
         "-movflags", "+faststart", str(args.out / "measure.mp4")],
        stdin=subprocess.PIPE,
    )  # fmt: skip
    assert ff.stdin is not None
    for i in range(round(LENGTH * FPS)):
        play.apply(t0 + i / FPS)
        ff.stdin.write(np.ascontiguousarray(shot.rgb(cam)).tobytes())
        if i % 60 == 0:
            print(f"frame {i}", flush=True)
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")


if __name__ == "__main__":
    main()
