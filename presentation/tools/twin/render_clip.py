"""Render a recorded run (``record_trajectory.py``) as a raw clip of the dressed twin.

A shot is data: a JSON spec (``shots/*.json``) with the time range in the recording, the output
size and frame rate, and a camera path:

- ``static``: ``lookat``, ``distance``, ``azimuth``, ``elevation`` (MuJoCo free camera, degrees);
- ``dolly``: ``from`` and ``to`` (each a static camera), eased over the range (a push-in or a
  pull-out);
- ``keys``: ``keys`` = [{"u": 0..1, <static camera>}, ...], eased between neighbours;
- ``orbit``: ``lookat``, ``distance``, ``elevation`` and ``azimuth`` = [from, to];
- ``follow``: ``target`` ("tcp" or "body:<name>") plus ``offset`` [m], ``distance``, ``azimuth``,
  ``elevation`` (optionally ``azimuth_to``/``distance_to`` for a drift). The look-at point keeps
  still while the target stays within ``dead_zone_m`` of it, then trails it; the path is then
  smoothed with a zero-lag Gaussian of ``smooth_s`` seconds. The camera never jitters.

``ease`` is ``cosine`` (default) or ``linear``. The robot and the parts come from the recording
(interpolated between samples; a part that jumps, e.g. a spawn, is not smeared). The scene is the
dressed twin with the deck lights (``deckkit``); nothing is overlaid.

Output (``<out-root>/<name>/``): ``<name>.mp4`` (H.264 crf 12, yuv420p, master for the edit),
``clip.json`` (fps, size, source recording, time range, camera spec), ``<name>_grab.png`` (the
middle frame); ``--png`` also keeps every frame. Runs at below-normal priority.

Usage (from the repository):
    python tools/uv_run.py --group vision python <this> <shot.json> --rec <recording path without
        extension> [--t0 S] [--t1 S] [--out-root DIR] [--ss 2] [--png] [--grab-only]
"""

import argparse
import ctypes
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import mujoco
import numpy as np
from deckkit import RENDERS, Shot, free_camera, make_twin
from record_trajectory import QUALITY_CODE, load

BELOW_NORMAL = 0x00004000
JUMP_M = 0.05  # a part moving more than this between two samples was placed, not carried


def below_normal_priority() -> None:
    if sys.platform == "win32":
        k = ctypes.WinDLL("kernel32")
        k.SetPriorityClass(k.GetCurrentProcess(), BELOW_NORMAL)


# --- the recorded state at any time --------------------------------------------------------------
class Playback:
    def __init__(self, twin: Any, arrays: dict[str, np.ndarray]) -> None:  # noqa: ANN401
        self.twin, self.a = twin, arrays
        self.t = arrays["t"].astype(np.float64)
        self.free = [int(q) for q in twin._free_q]  # noqa: SLF001
        self.inv = {v: k for k, v in QUALITY_CODE.items()}
        # nothing of a real run is hidden: every recorded part is shown as recorded

    def apply(self, t: float) -> None:
        a, tw = self.a, self.twin
        k = int(np.clip(np.searchsorted(self.t, t, side="right") - 1, 0, len(self.t) - 1))
        k1 = min(k + 1, len(self.t) - 1)
        span = self.t[k1] - self.t[k]
        w = 0.0 if span <= 0 else float(np.clip((t - self.t[k]) / span, 0.0, 1.0))
        q0, q1 = a["qpos"][k].astype(np.float64), a["qpos"][k1].astype(np.float64)
        q = q0 + (q1 - q0) * w
        for adr in self.free:  # free joints: no smear on a jump, unit quaternion
            if np.linalg.norm(q1[adr : adr + 3] - q0[adr : adr + 3]) > JUMP_M:
                q[adr : adr + 7] = (q0 if w < 0.5 else q1)[adr : adr + 7]
                continue
            qa, qb = q0[adr + 3 : adr + 7], q1[adr + 3 : adr + 7]
            if qa @ qb < 0:
                qb = -qb
            qq = qa + (qb - qa) * w
            q[adr + 3 : adr + 7] = qq / max(np.linalg.norm(qq), 1e-12)
        d = tw.data
        d.qpos[:] = q
        d.mocap_pos[:] = a["mocap_pos"][k].reshape(d.mocap_pos.shape)
        d.mocap_quat[:] = a["mocap_quat"][k].reshape(d.mocap_quat.shape)
        kk = k if w < 0.5 else k1
        for slot, code in enumerate(a["slot_state"][kk]):
            tw._show(slot, code >= 0, self.inv.get(int(code), "ok"))  # noqa: SLF001
        mujoco.mj_forward(tw.model, d)


# --- camera paths ----------------------------------------------------------------------------------
def _ease(u: float, kind: str) -> float:
    u = min(1.0, max(0.0, u))
    return u if kind == "linear" else 0.5 - 0.5 * np.cos(np.pi * u)


def _static(c: dict[str, Any]) -> np.ndarray:
    return np.array([*c["lookat"], c["distance"], c["azimuth"], c["elevation"]], np.float64)


def _keys(keys: list[dict[str, Any]], u: float, ease: str) -> np.ndarray:
    us = [k["u"] for k in keys]
    if u <= us[0]:
        return _static(keys[0])
    for a, b in zip(keys, keys[1:], strict=False):
        if u <= b["u"]:
            s = _ease((u - a["u"]) / max(b["u"] - a["u"], 1e-9), ease)
            return _static(a) + (_static(b) - _static(a)) * s
    return _static(keys[-1])


def _gauss(path: np.ndarray, sigma_frames: float) -> np.ndarray:
    if sigma_frames <= 0:
        return path
    r = max(1, int(3 * sigma_frames))
    x = np.arange(-r, r + 1)
    kern = np.exp(-(x**2) / (2 * sigma_frames**2))
    kern /= kern.sum()
    padded = np.pad(path, ((r, r), (0, 0)), mode="edge")
    return np.stack([np.convolve(padded[:, j], kern, mode="valid") for j in range(path.shape[1])], 1)


def camera_path(spec: dict[str, Any], times: np.ndarray, play: Playback, fps: float) -> np.ndarray:
    """Per frame: lookat x, y, z, distance, azimuth, elevation."""
    cam = spec["camera"]
    kind, ease = cam["type"], cam.get("ease", "cosine")
    n = len(times)
    u = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(1)
    if kind == "static":
        return np.repeat(_static(cam)[None], n, 0)
    if kind == "dolly":
        keys = [{"u": 0.0, **cam["from"]}, {"u": 1.0, **cam["to"]}]
        return np.stack([_keys(keys, x, ease) for x in u])
    if kind == "keys":
        return np.stack([_keys(cam["keys"], x, ease) for x in u])
    if kind == "orbit":
        a0, a1 = cam["azimuth"]
        return np.stack(
            [np.array([*cam["lookat"], cam["distance"], a0 + (a1 - a0) * _ease(x, ease), cam["elevation"]]) for x in u]
        )
    if kind == "follow":
        tw = play.twin
        target = cam.get("target", "tcp")
        pts = []
        for t in times:
            play.apply(float(t))
            if target == "tcp":
                pts.append(tw.data.site_xpos[tw.model.site("tcp").id].copy())
            elif target.startswith("body:"):
                pts.append(tw.data.xpos[tw.model.body(target[5:]).id].copy())
            else:
                raise ValueError(f"unknown follow target {target!r}")
        pts = np.array(pts) + np.array(cam.get("offset", [0.0, 0.0, 0.0]))
        dead = float(cam.get("dead_zone_m", 0.04))
        look = np.empty_like(pts)
        cur = pts[0].copy()
        for i, p in enumerate(pts):  # dead zone: move only when the target leaves the sphere
            d = p - cur
            dist = np.linalg.norm(d)
            if dist > dead:
                cur = cur + d * (1 - dead / dist)
            look[i] = cur
        look = _gauss(look, float(cam.get("smooth_s", 0.5)) * fps)
        dist0, dist1 = cam["distance"], cam.get("distance_to", cam["distance"])
        az0, az1 = cam["azimuth"], cam.get("azimuth_to", cam["azimuth"])
        e = np.array([_ease(x, ease) for x in u])
        return np.column_stack(
            [look, dist0 + (dist1 - dist0) * e, az0 + (az1 - az0) * e, np.full(n, cam["elevation"])]
        )
    raise ValueError(f"unknown camera type {kind!r}")


# --- main ------------------------------------------------------------------------------------------
def main() -> int:
    p = argparse.ArgumentParser(description="Render a recording as a raw clip.")
    p.add_argument("shot", type=Path, help="shot spec (JSON)")
    p.add_argument("--rec", type=Path, required=True, help="recording path without extension")
    p.add_argument("--t0", type=float, help="start in the recording (s), overrides the spec")
    p.add_argument("--t1", type=float, help="end in the recording (s), overrides the spec")
    p.add_argument("--out-root", type=Path, default=RENDERS / "clips")
    p.add_argument("--name", help="clip name (default: the spec's)")
    p.add_argument("--ss", type=int, help="supersampling (default: the spec's, else 2)")
    p.add_argument("--png", action="store_true", help="also keep every frame as PNG")
    p.add_argument("--grab-only", action="store_true", help="render only the middle frame")
    args = p.parse_args()
    below_normal_priority()
    spec = json.loads(args.shot.read_text(encoding="utf-8"))
    rec = args.rec.resolve()
    arrays, meta = load(rec)
    fps = float(spec.get("fps", 30))
    w, h = int(spec.get("width", 1920)), int(spec.get("height", 1080))
    ss = args.ss or int(spec.get("ss", 2))
    tr = spec.get("time") or {}
    t_rec = arrays["t"]
    t0 = args.t0 if args.t0 is not None else (tr.get("t0") if tr.get("t0") is not None else float(t_rec[0]))
    t1 = args.t1 if args.t1 is not None else (tr.get("t1") if tr.get("t1") is not None else float(t_rec[-1]))
    t1 = min(t1, float(t_rec[-1]))
    n = max(1, int(np.floor((t1 - t0) * fps)) + 1)
    times = t0 + np.arange(n) / fps
    twin = make_twin(parts=meta["model"]["parts"], width=w * ss, height=h * ss)
    if twin.model.nq != meta["model"]["nq"]:
        raise SystemExit(f"model mismatch: nq {twin.model.nq} vs recorded {meta['model']['nq']}")
    play = Playback(twin, arrays)
    path = camera_path(spec, times, play, fps)
    name = args.name or spec["name"]
    out = args.out_root / name
    out.mkdir(parents=True, exist_ok=True)
    shot = Shot(twin, w, h, ss)
    mid = n // 2
    if args.grab_only:
        play.apply(float(times[mid]))
        c = path[mid]
        cv2.imwrite(str(out / f"{name}_grab.png"), shot.rgb(free_camera(c[:3], *c[3:]))[:, :, ::-1])
        print("wrote", out / f"{name}_grab.png")
        return 0
    if args.png:
        (out / "frames").mkdir(exist_ok=True)
    mp4 = out / f"{name}.mp4"
    ff = subprocess.Popen(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
            "-s", f"{w}x{h}", "-r", f"{fps:g}", "-i", "-", "-c:v", "libx264", "-preset", "slow",
            "-crf", "12", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(mp4),
        ],
        stdin=subprocess.PIPE,
        creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
    )
    assert ff.stdin is not None
    t_start = time.perf_counter()
    for i, t in enumerate(times):
        play.apply(float(t))
        c = path[i]
        rgb = shot.rgb(free_camera(c[:3], *c[3:]))
        ff.stdin.write(np.ascontiguousarray(rgb).tobytes())
        if i == mid:
            cv2.imwrite(str(out / f"{name}_grab.png"), rgb[:, :, ::-1])
        if args.png:
            cv2.imwrite(str(out / "frames" / f"f{i:05d}.png"), rgb[:, :, ::-1])
        if i % 60 == 0:
            print(f"  frame {i}/{n}", flush=True)
    ff.stdin.close()
    if ff.wait() != 0:
        raise SystemExit("ffmpeg failed")
    shot.close()
    clip = {
        "name": name,
        "file": mp4.name,
        "codec": "H.264 (libx264, crf 12, yuv420p), master for the edit",
        "width": w,
        "height": h,
        "fps": fps,
        "frames": n,
        "duration_s": round(n / fps, 3),
        "source_recording": str(rec),
        "source_meta": {k: meta.get(k) for k in ("argv", "recorded_at", "git_commit", "fps", "duration_s")},
        "time_range_s": [round(t0, 3), round(float(times[-1]), 3)],
        "camera": spec["camera"],
        "description": spec.get("description", ""),
        "grab": f"{name}_grab.png (frame {mid})",
        "render": {"supersampling": ss, "scene": "dressed twin, deck lights (deckkit)", "seconds": round(time.perf_counter() - t_start, 1)},
    }
    (out / "clip.json").write_text(json.dumps(clip, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {mp4} ({n} frames, {mp4.stat().st_size // 1024} KiB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
