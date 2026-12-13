"""fs-robot clips of the live fault runs: the static hero_3q_close camera, 2560 x 1440, 30 fps,
from 4 s before the fault to 4 s after the cell is back in Execute; nothing hidden.

Reads ``assets/video/fault-scenario-<fault>.ops.json`` (the fault time) and
``recordings/fault_<fault>`` (when Execute comes back). Writes
``assets/renders/clips/fault-scenario-<fault>/fs-<fault>.mp4`` + ``clip.json`` (with the
recording time of frame 0, the per-frame sidecar and the arm's extent).

Usage: ``python tools/uv_run.py --group vision python render_faults.py estop [door bridge binfull]``
"""

import json
import os
import sys
import time
from pathlib import Path

from deckkit import DECK, RENDERS
from render_clip import below_normal_priority
from render_composition import Recording, render_shot

import numpy as np
from deckkit import free_camera, make_twin
from render_clip import Playback
from render_composition import arm_extent

from airc.bridge.messages import PackMLState

HERE = Path(__file__).resolve().parent
PAD_S = 4.0
FPS = 30.0
FAULTS = ["estop", "door", "bridge", "binfull"]
# one static camera for all four faults, hero_3q_close's direction pulled back so the whole arm
# (top, the frozen transfer, the move to Quarantine) stays inside a 900 x 1080 window of the
# 1920 x 1080 frame with >= 40 px margin (``fit`` computes it)
CAM = {"lookat": [-0.066, 0.1897, 0.3806], "d": 2.8755, "az": 128.0, "el": -21.0}  # from fit()
# the arm over all four faults (1920 eq.): x 550..1370, y 222..858 -> edit window x 510..1410
WINDOW_W, MARGIN = 900, 40


def windows() -> list[tuple[str, Recording, float, float, float]]:
    out = []
    for fault in FAULTS:
        ops = json.loads((DECK / "assets" / "video" / f"fault-scenario-{fault}.ops.json").read_text(encoding="utf-8"))
        t_fault = next(s["t"] for s in ops["steps"] if s["event"] == "fault")
        rec = Recording(HERE / "recordings" / f"fault_{fault}")
        back = next(
            float(ln["t"]) for ln in rec.lines
            if ln["t"] > t_fault + 0.5 and ln["plc"]["state"] == PackMLState.EXECUTE
        )
        out.append((fault, rec, t_fault, t_fault - PAD_S, back + PAD_S))
    return out


def extent(cam: dict, wins: list, step: int = 3) -> list[float]:
    twin = make_twin(beauty=False, dressed=False)
    box = [1e9, 1e9, -1e9, -1e9]
    c = free_camera(cam["lookat"], cam["d"], cam["az"], cam["el"])
    for _, rec, _, t0, t1 in wins:
        play = Playback(twin, rec.arrays)
        for t in np.arange(t0, t1, step / FPS):
            play.apply(float(t))
            box = arm_extent(twin, c, 1920, 1080, box)
    return box


def fit() -> None:
    """Distance and look-at shift so the arm's extent over all four faults fits the window."""
    wins = windows()
    cam = dict(CAM)
    for it in range(6):
        b = extent(cam, wins)
        w, h = b[2] - b[0], b[3] - b[1]
        scale = max(w / (WINDOW_W - 2 * MARGIN), h / (1080 - 2 * MARGIN))
        print(f"  iter {it}: extent {np.round(b)} scale {scale:.3f} cam {cam}", flush=True)
        cam["d"] = round(cam["d"] * scale, 4)
        mpp = 2 * cam["d"] * np.tan(np.radians(22.5)) / 1080  # metres per pixel at the look-at
        du, dv = (b[0] + b[2]) / 2 - 960, (b[1] + b[3]) / 2 - 540
        az, el = np.radians(cam["az"]), np.radians(cam["el"])
        right = np.array([np.sin(az), -np.cos(az), 0.0])
        fwd = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        up = np.cross(right, fwd)
        look = np.array(cam["lookat"]) + right * du * mpp / scale - up * dv * mpp / scale
        cam["lookat"] = [round(float(v), 4) for v in look]
    b = extent(cam, wins, 1)
    print("CAM =", cam, "extent (1920 eq.):", [round(v) for v in b])


def main(faults: list[str], normal_priority: bool = False) -> None:
    """Render the faults one after the other; restart-safe.

    Each clip is written under a temporary name and renamed when complete, then clip.json
    (atomically) and the DONE marker ``fs-<fault>.DONE``; a fault with a DONE marker is skipped.
    """
    import render_composition  # noqa: PLC0415

    if normal_priority:
        render_composition.ENCODER_PRIORITY = 0
    else:
        below_normal_priority()
    for fault, rec, t_fault, _, _ in windows():
        if fault not in faults:
            continue
        out = RENDERS / "clips" / f"fault-scenario-{fault}"
        done = out / f"fs-{fault}.DONE"
        if done.exists():
            (out / "DONE").touch()
            print(f"{fault}: done already ({done}), skipped", flush=True)
            continue
        out.mkdir(parents=True, exist_ok=True)
        for stale in out.glob(f"fs-{fault}.partial*"):  # a killed earlier attempt
            stale.unlink()
        back = next(
            float(ln["t"]) for ln in rec.lines
            if ln["t"] > t_fault + 0.5 and ln["plc"]["state"] == PackMLState.EXECUTE
        )
        held = next((p["pid"] for p in rec.lines[rec.k(t_fault)]["parts"] if p["held"]), None)
        rec_in, rec_out = t_fault - PAD_S, back + PAD_S
        shot = {"id": "fs-robot", "file_id": f"fs-{fault}.partial", "start": 0.0, "end": rec_out - rec_in - 2.0,
                "rec_in": rec_in, "rec_out": rec_out, "cam": CAM,
                "camera": f"static, one camera for all four faults: hero_3q_close's direction pulled back: {CAM}"}
        pid = {"hero": held} if held is not None else {}
        ctx = {"pid": pid, "bins": {k: rec.final_bin(v) for k, v in pid.items()}}
        print(f"{fault}: rendering {rec_in:.2f}..{rec_out:.2f} s", flush=True)
        info = render_shot(rec, shot, f"fault-scenario-{fault}", 0.0, ctx, out, FPS, 1.0, False, False)
        os.replace(out / f"fs-{fault}.partial.mp4", out / f"fs-{fault}.mp4")
        os.replace(out / f"fs-{fault}.partial_grab.png", out / f"fs-{fault}_grab.png")
        info["file"] = f"fs-{fault}.mp4"
        info["composition_range_s"] = [0.0, round(info["frames"] / FPS, 3)]
        summary = {
            "composition": f"fault-scenario-{fault}",
            "source_recording": str(rec.path),
            "source_meta": {k: rec.meta.get(k) for k in ("argv", "recorded_at", "git_commit")},
            "frame0_t_rec": round(rec_in, 4),
            "events_t_rec": {"fault": t_fault, "back_in_execute": round(back, 3)},
            "events_t_clip": {"fault": round(t_fault - rec_in, 3), "back_in_execute": round(back - rec_in, 3)},
            "hero": {"twin_pids": pid, "note": "hero = the part on the cup when the fault came (if any)"},
            "edit_window_px_1920": {"x": [510, 1410], "width": 900, "note": "the arm over all four faults: x 550..1370, y 222..858"},
            "hidden_twin_pids": [],
            "shots": {f"fs-{fault}": info},
        }
        tmp = out / "clip.json.tmp"
        tmp.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, out / "clip.json")
        box = info["arm_bbox_px_1920"]
        done.write_text(json.dumps({"fault": fault, "frames": info["frames"], "arm_bbox_px_1920": box,
                                    "finished": time.strftime("%Y-%m-%dT%H:%M:%S")}) + "\n", encoding="utf-8")
        (out / "DONE").touch()  # the edit's offline runner waits for this empty file
        print(f"{fault}: DONE frame 0 = {rec_in:.2f} s, fault at {t_fault - rec_in:.2f} s, Execute again at "
              f"{back - rec_in:.2f} s, {info['frames']} frames; arm extent x {box[0]}..{box[2]}, "
              f"y {box[1]}..{box[3]} (1920 eq.)", flush=True)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if args[:1] == ["fit"]:
        fit()
    else:
        main(args or FAULTS, normal_priority="--normal" in sys.argv)
