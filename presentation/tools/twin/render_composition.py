"""Raw clips of one deck video composition (presentation/video-src/shots.json) from ONE recording.

Every shot of the composition is cut from the same continuous window of a recording
(``record_trajectory.py``): composition time c maps to recording time ``t0 + c``, and each clip
covers [start - handle, end + handle]. The cameras are those of the shot list, as data (``CAMS``
below): "same as still X" is exactly that still's ``free_camera`` from ``render_deck.py``; a follow
camera tracks the hero part's top or the TCP with an offset, a dead zone and a zero-lag smoothing.

Output, ``presentation/assets/renders/clips/<composition>/``:
- ``<shot>.mp4``: H.264 crf 12, yuv420p, 30 fps, no audio, no text; 2560 x 1440 (3840 x 2160 for
  the close-ups the edit crops);
- ``<shot>_grab.png``: the shot's middle frame;
- ``clip.json``: the source recording, t0, the hero part, and per shot its camera, ranges and a
  per-frame sidecar (times, ePickStep, eState, xVacuumOk, TCP and hero-part pixels, bin counts);
- camera-eye only: per part the capture frame as ``ai/cam_inspect_full_<part>_2x.png`` (clean), its
  detector window, overlays, crops and ``ai/ai_<part>.json`` (re-run of YOLOE on the recorded
  capture state), plus ``ai_<part>.json`` here with ``mask_polygon_px`` and THX-02's recorded
  quality for that part.

Usage (from the repository; below-normal priority, one clip after the other):
    python tools/uv_run.py --group vision python render_composition.py <composition> \\
        --rec <recording without extension> --hero <PLC part id> --align <event>@<composition s> \\
        [--next <PLC part id>] [--second <PLC part id>] [--shots id,id] [--grab-only] [--draft]
  events: capture (the hero's capture at PE1), grip, release, waitpart (the hero's WaitPart),
  estop (the first E-stop); or ``--t0 <recording s>``.
  camera-eye: ``--parts ok_box=<id>,rework_jar=<id>,scrap_can=<id>`` instead of --hero/--align.
"""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import mujoco
import numpy as np
from deckkit import DECK, RENDERS, Shot, free_camera, make_twin, project_free
from record_trajectory import load
from render_clip import Playback, _gauss, below_normal_priority

from airc.bridge.messages import PackMLState, PickStep

SHOTS = DECK / "video-src" / "shots.json"
ENCODER_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)  # 0: normal
CLOSE = {"fr-pick", "fr-lift", "sm-pick", "sm-lift", "sm-return", "ds-hold"}  # 3840 x 2160 (cropped)
DROP_Z = 0.30  # the PLC's bin drop pose height (TCP)
WIDE = {"lookat": [-0.42, -0.05, -0.12], "d": 3.0, "az": 96.0, "el": -22.0}  # hero_front_wide
BELT_LOW = {"lookat": [-0.88, -0.55, 0.02], "d": 1.15, "az": 72.0, "el": -34.0}  # conveyor (620 mm)
PICK = {"follow": "part:hero", "offset": [0.0, 0.0, 0.045], "d": 0.44, "az": 118.0, "el": -9.0}
CLOSE_3Q = {"lookat": [-0.3, -0.12, 0.12], "d": 1.95, "az": 128.0, "el": -21.0}  # hero_3q_close
BELT_MIXED = {"lookat": [-0.80, -0.55, 0.03], "d": 1.45, "az": 105.0, "el": -28.0}  # conveyor (700 mm)
# a release seen from the operator side of the bins: the can lands, the arm reaches in from above
OP_RELEASE = {"bin": 4, "offset": [0.0, 0.0, -0.17], "d": 0.8, "az": 90.0, "el": -35.0}
BINS_OP = {"lookat": [0.0, 0.53, 0.06], "d": 1.45, "az": 90.0, "el": -55.0}  # bins_operator_side
LIFT = {"follow": "tcp", "offset": [0.0, 0.0, -0.07], "d": 0.55, "az": 118.0, "el": -6.0}
TRANSFER = {"follow": "tcp", "offset": [-0.1, -0.05, -0.17], "d": 1.35, "az": 284.0, "el": -31.0, "smooth_s": 0.8}
DROP = {"bin": "hero", "offset": [0.0, 0.0, -0.09], "d": 0.62, "az": 300.0, "el": -30.0}
CAMS: dict[str, dict[str, Any]] = {
    # full-run
    "fr-wide": WIDE,
    "fr-infeed": {"lookat": [-0.45, -0.05, 0.05], "d": 2.75, "az": 52.0, "el": -24.0},
    "fr-belt": BELT_LOW,
    "fr-pick": PICK,
    "fr-lift": LIFT,
    "fr-transfer": TRANSFER,
    "fr-drop": DROP,
    "fr-cycle2": CLOSE_3Q,
    "fr-out": WIDE,
    # softmotion
    "sm-pick": PICK,
    "sm-lift": LIFT,
    "sm-move": TRANSFER,
    "sm-release": DROP,
    # hero_px of sm-return is the part it follows (the next one), not pid 8 in its bin
    "sm-return": {**PICK, "follow": "part:next", "offset": [0.0, 0.0, 0.045], "hero": "next"},
    # defect-sorting (S = hero, R = second)
    "ds-belt": BELT_LOW,
    "ds-hold": PICK,  # follows S (the hero) as fr-pick
    "ds-drop": {**DROP, "bin": 4, "offset": [-0.1, -0.05, -0.17], "d": 1.35, "az": 284.0, "el": -31.0},
    "ds-rpick": CLOSE_3Q,
    # defect-sorting, windowed: R = rework part, S = scrap part (heroes of their blocks)
    "ds-rbelt": {**BELT_LOW, "hero": "R"},
    "ds-rwide": {**CLOSE_3Q, "hero": "R"},
    # the bins_operator_side camera looks past the arm reaching into Rework (the arm and the base
    # fill the frame): the release is shown as ds-srelease, at the Rework drop pose
    # Rework lies just beside the robot: from azimuth 90 its column fills half the frame
    "ds-rrelease": {**OP_RELEASE, "bin": 3, "az": 115.0, "hero": "R"},
    "ds-sbelt": {**BELT_MIXED, "hero": "S"},
    "ds-swide": {**DROP, "bin": 4, "offset": [-0.1, -0.05, -0.17], "d": 1.35, "az": 284.0, "el": -31.0, "hero": "S"},
    "ds-srelease": {**OP_RELEASE, "bin": 4, "hero": "S"},
    "ds-rework": {"lookat": [0.0, 0.53, 0.06], "d": 1.45, "az": 90.0, "el": -55.0},
    # fault-scenario
    "fs-robot": CLOSE_3Q,
    # camera-eye: the fixed inspection camera as the detector sees it (plain twin, 2x)
    "ce-ok": {"camera": "cam_inspect", "part": "ok_box"},
    "ce-rework": {"camera": "cam_inspect", "part": "rework_jar"},
    "ce-scrap": {"camera": "cam_inspect", "part": "scrap_can"},
}


# --- the recording --------------------------------------------------------------------------------
class Recording:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.arrays, self.meta = load(path)
        self.t = self.arrays["t"].astype(np.float64)
        self.lines = [json.loads(x) for x in path.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines()]

    def k(self, t: float) -> int:
        return int(np.clip(np.searchsorted(self.t, t, side="right") - 1, 0, len(self.t) - 1))

    def capture_time(self, plc_id: int) -> float:
        prev = None
        for ln in self.lines:
            cap = ln["plc"]["capture"]
            if cap["part_id"] == plc_id and cap["seq"] != prev and cap["seq"] != 0:
                return float(ln["t"])
            prev = cap["seq"]
        raise SystemExit(f"no capture of PLC part {plc_id} in the recording")

    def twin_pid(self, plc_id: int, pe1_x: float) -> int:
        """The twin part at PE1 when the PLC captured part ``plc_id``."""
        ln = self.lines[self.k(self.capture_time(plc_id))]
        near = [p for p in ln["parts"] if p["on_belt"]]
        if not near:
            raise SystemExit(f"no part on the belt at the capture of PLC part {plc_id}")
        return min(near, key=lambda p: abs(p["x_mm"] - pe1_x))["pid"]

    def part_track(self, pid: int) -> list[dict[str, Any] | None]:
        out = []
        for ln in self.lines:
            out.append(next((p for p in ln["parts"] if p["pid"] == pid), None))
        return out

    def event_time(self, kind: str, pid: int | None, plc_id: int | None) -> float:
        if kind == "capture":
            assert plc_id is not None
            return self.capture_time(plc_id)
        if kind == "estop":
            return next(float(ln["t"]) for ln in self.lines if not ln["faults"]["estop_ok"])
        assert pid is not None
        track = self.part_track(pid)
        grip = next((i for i, p in enumerate(track) if p and p["held"]), None)
        if grip is None:
            raise SystemExit(f"twin part {pid} is never held")
        if kind == "grip":
            return float(self.lines[grip]["t"])
        if kind == "release":
            i = next(i for i in range(grip, len(track)) if track[i] and not track[i]["held"])
            return float(self.lines[i]["t"])
        if kind == "waitpart":
            for i in range(grip, 0, -1):
                if self.lines[i]["plc"]["diag"]["pick_step"] == PickStep.WAIT_PART and (
                    self.lines[i - 1]["plc"]["diag"]["pick_step"] != PickStep.WAIT_PART
                ):
                    return float(self.lines[i]["t"])
            raise SystemExit("no WaitPart before the grip")
        raise SystemExit(f"unknown event {kind}")

    def final_bin(self, pid: int) -> int | None:
        for p in reversed(self.part_track(pid)):
            if p and p["in_bin"] is not None:
                return int(p["in_bin"])
        return None


# --- cameras ---------------------------------------------------------------------------------------
def part_top(play: Playback, pid: int, t: float) -> np.ndarray:
    """The grip surface of twin part ``pid`` at time ``t`` (state applied), NaN when absent."""
    twin = play.twin
    k = int(np.clip(np.searchsorted(play.t, t, side="right") - 1, 0, len(play.t) - 1))
    slots = np.flatnonzero(play.a["slot_pid"][k] == pid)
    if len(slots) == 0:
        return np.full(3, np.nan)
    slot = int(slots[0])
    pos = twin.data.xpos[twin._body[slot]].copy()  # noqa: SLF001
    c = twin.cfg.parts.classes[twin._slots[slot].cls]  # noqa: SLF001
    return pos + np.array([0.0, 0.0, (c.grip_height_mm - c.height_mm / 2) * 0.001])


def camera_track(cam: dict[str, Any], times: np.ndarray, play: Playback, ctx: dict[str, Any], fps: float) -> np.ndarray:
    """Per frame: lookat x, y, z, distance, azimuth, elevation."""
    n = len(times)
    tw = play.twin
    if "lookat" in cam:
        return np.tile([*cam["lookat"], cam["d"], cam["az"], cam["el"]], (n, 1)).astype(np.float64)
    if "bin" in cam:
        b = ctx["bins"].get(cam.get("hero", "hero")) if cam["bin"] == "hero" else int(cam["bin"])
        if b is None:
            raise SystemExit("the hero part never reached a bin: give the bin")
        bx, by = tw.geo.bin_drop_xy[b]
        look = np.array([bx * 0.001, by * 0.001, DROP_Z]) + np.array(cam["offset"])
        return np.tile([*look, cam["d"], cam["az"], cam["el"]], (n, 1))
    target = cam["follow"]
    pts = []
    for t in times:
        play.apply(float(t))
        if target == "tcp":
            pts.append(tw.data.site_xpos[tw.model.site("tcp").id].copy())
        else:
            pts.append(part_top(play, ctx["pid"][target.split(":")[1]], float(t)))
    pts = np.array(pts)
    bad = np.isnan(pts).any(axis=1)  # the part not spawned yet / recycled: hold the nearest
    if bad.all():
        raise SystemExit(f"{target} is never in the cell in this window")
    good = np.flatnonzero(~bad)
    for i in np.flatnonzero(bad):
        pts[i] = pts[good[np.argmin(np.abs(good - i))]]
    pts += np.array(cam.get("offset", [0.0, 0.0, 0.0]))
    dead = float(cam.get("dead_m", 0.0 if target.startswith("part") else 0.02))
    look = np.empty_like(pts)
    cur = pts[0].copy()
    for i, p in enumerate(pts):
        d = p - cur
        dist = np.linalg.norm(d)
        if dist > dead:
            cur = cur + d * (1 - dead / dist)
        look[i] = cur
    look = _gauss(look, float(cam.get("smooth_s", 0.4 if target == "tcp" else 0.25)) * fps)
    return np.column_stack([look, np.full(n, cam["d"]), np.full(n, cam["az"]), np.full(n, cam["el"])])


def project_named(model: Any, data: Any, cam: str, p: np.ndarray, w: int, h: int) -> list[int] | None:  # noqa: ANN401
    c = model.camera(cam).id
    pos, mat = data.cam_xpos[c], data.cam_xmat[c].reshape(3, 3)
    v = mat.T @ (p - pos)  # camera frame: x right, y up, looks along -z
    if v[2] >= 0:
        return None
    f = (h / 2) / np.tan(np.radians(model.cam_fovy[c]) / 2)
    return [round(w / 2 + f * v[0] / -v[2]), round(h / 2 - f * v[1] / -v[2])]


# --- rendering -------------------------------------------------------------------------------------
def arm_extent(twin: Any, cam: Any, w: int, h: int, box: list[float]) -> list[float]:  # noqa: ANN401
    """Grow ``box`` by the arm (links 1-6 padded by their radius, the TCP) seen by ``cam``."""
    m = twin.model
    az, el = np.radians(cam.azimuth), np.radians(cam.elevation)
    fwd = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    pos = np.array(cam.lookat) - cam.distance * fwd
    f = (h / 2) / np.tan(np.radians(m.vis.global_.fovy) / 2)
    pts = [(twin.data.xpos[m.body(f"link{k}").id], 0.085) for k in range(1, 7)]
    pts.append((twin.data.site_xpos[m.site("tcp").id], 0.03))
    for p, r in pts:
        z = (p - pos) @ fwd
        if z <= 0.02:
            continue
        u, v = project_free(m, cam, p, w, h)
        pad = f * r / z
        box = [min(box[0], u - pad), min(box[1], v - pad), max(box[2], u + pad), max(box[3], v + pad)]
    return box



def sidecar_row(rec: Recording, t: float, play: Playback, cam: Any, w: int, h: int, ctx: dict[str, Any]) -> dict[str, Any]:  # noqa: ANN401
    tw = play.twin
    ln = rec.lines[rec.k(t)]
    step, state = ln["plc"]["diag"]["pick_step"], ln["plc"]["state"]

    def px(p: np.ndarray) -> list[int] | None:
        if np.isnan(p).any():
            return None
        if isinstance(cam, str):
            return project_named(tw.model, tw.data, cam, p, w, h)
        az, el = np.radians(cam.azimuth), np.radians(cam.elevation)
        fwd = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        if (p - (np.array(cam.lookat) - cam.distance * fwd)) @ fwd <= 0.02:
            return None  # behind (or at) the camera: no pixel
        return list(project_free(tw.model, cam, p, w, h))

    hero = ctx["pid"].get(ctx.get("hero_key", "hero"))
    return {
        "t_rec": round(t, 4),
        "ePickStep": int(step),
        "ePickStep_name": PickStep(step).name if step in PickStep._value2member_map_ else str(step),
        "eState": int(state),
        "eState_name": PackMLState(state).name if state in PackMLState._value2member_map_ else str(state),
        "xVacuumOk": bool(ln["twin"]["vacuum_ok"]),
        "tcp_px": px(tw.data.site_xpos[tw.model.site("tcp").id].copy()),
        "hero_px": px(part_top(play, hero, t)) if hero is not None else None,
        "bin_counts": ln["twin"]["bin_counts"],
    }


def encode(path: Path, w: int, h: int, fps: float) -> subprocess.Popen:
    return subprocess.Popen(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
         "-r", f"{fps:g}", "-i", "-", "-an", "-c:v", "libx264", "-preset", "slow", "-crf", "12",
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)],
        stdin=subprocess.PIPE,
        creationflags=ENCODER_PRIORITY,
    )


def render_shot(  # noqa: PLR0913
    rec: Recording, shot: dict[str, Any], comp: str, t0: float, ctx: dict[str, Any], out: Path,
    fps: float, handle: float, grab_only: bool, draft: bool, times_override: np.ndarray | None = None,
) -> dict[str, Any]:
    sid = shot["id"]
    cam = shot.get("cam") or CAMS[sid]  # a shot may bring its own camera
    named = cam.get("camera")
    if named:  # camera-eye: the plain twin at 2x, as the detector renders it
        from ai_view_deck import big_twin  # noqa: PLC0415

        w, h, ss = 2560, 1440, 1.0
        twin = big_twin()
    else:
        w, h = (3840, 2160) if sid in CLOSE else (2560, 1440)
        ss = 1.0 if sid in CLOSE else 1.5
        if draft:
            w, h, ss = w // 4, h // 4, 1.0
        twin = make_twin(parts=rec.meta["model"]["parts"], width=round(w * ss), height=round(h * ss),
                         samples=8 if ss == 1.0 else 4)
    if twin.model.nq != rec.meta["model"]["nq"]:
        raise SystemExit("the recording was made with another part pool")
    play = Playback(twin, rec.arrays)
    ctx = {**ctx, "hero_key": cam.get("hero", "hero")}
    if times_override is not None:
        times = times_override
    elif "rec_in" in shot:  # the shot list gives the recording window (handles included)
        n = round((shot["rec_out"] - shot["rec_in"]) * fps)
        times = shot["rec_in"] + np.arange(n) / fps
        t0 = shot["rec_in"] - (shot["start"] - handle)  # recording time of the shot's video 0
    else:
        n = round((shot["end"] - shot["start"] + 2 * handle) * fps)
        times = t0 + float(shot.get("recording_offset_s", 0.0)) + shot["start"] - handle + np.arange(n) / fps
    if times[0] < rec.t[0] - 1e-6 or times[-1] > rec.t[-1] + 1e-6:
        print(f"  warning: {sid} needs {times[0]:.2f}..{times[-1]:.2f} s, the recording has "
              f"{rec.t[0]:.2f}..{rec.t[-1]:.2f} s (clamped)")
    track = None if named else camera_track(cam, times, play, ctx, fps)
    out.mkdir(parents=True, exist_ok=True)
    mid = len(times) // 2
    sidecar_only = ctx.get("sidecar_only", False)
    frames = [mid] if grab_only else range(len(times))
    renderer = None
    if named:
        renderer = mujoco.Renderer(twin.model, h, w)
        opt = mujoco.MjvOption()
        opt.geomgroup[:] = 1
    else:
        shot_r = Shot(twin, w, h, ss)
    fname = shot.get("file_id", sid)  # the output's name (default: the shot id)
    ff = None if (grab_only or sidecar_only) else encode(out / f"{fname}.mp4", w, h, fps)
    side = []
    arm_box = [1e9, 1e9, -1e9, -1e9]
    t_start = time.perf_counter()
    for k in frames:
        t = float(times[k])
        play.apply(t)
        if named:
            assert renderer is not None
            cam_obj: Any = named
            if not sidecar_only:
                renderer.update_scene(twin.data, camera=named, scene_option=opt)
                rgb = renderer.render()
        else:
            assert track is not None
            cam_obj = free_camera(track[k, :3], *track[k, 3:])
            if not sidecar_only:
                rgb = shot_r.rgb(cam_obj)
        if ff is not None:
            assert ff.stdin is not None
            ff.stdin.write(np.ascontiguousarray(rgb).tobytes())
        if k == mid and not sidecar_only:
            cv2.imwrite(str(out / f"{fname}_grab.png"), rgb[:, :, ::-1])
        row = sidecar_row(rec, t, play, cam_obj, w, h, ctx)
        if not isinstance(cam_obj, str):
            arm_box = arm_extent(twin, cam_obj, w, h, arm_box)
        row = {"k": int(k), "t_clip": round(k / fps, 4),
               "t_comp": round(t - t0 - shot.get("recording_offset_s", 0.0), 4), "t_window": round(t - t0, 4), **row}
        side.append(row)
        if k % 90 == 0 and not grab_only:
            print(f"    {sid}: frame {k}/{len(times)}", flush=True)
    if ff is not None:
        assert ff.stdin is not None
        ff.stdin.close()
        if ff.wait() != 0:
            raise SystemExit("ffmpeg failed")
    if renderer is not None:
        renderer.close()
    else:
        shot_r.close()
    info = {
        "file": f"{fname}.mp4",
        "frame0_t_rec": round(float(times[0]), 4),
        "width": w,
        "height": h,
        "fps": fps,
        "frames": len(times),
        "composition_range_s": [
            round(float(times[0] - t0 - shot.get("recording_offset_s", 0.0)), 3),
            round(float(times[-1] - t0 - shot.get("recording_offset_s", 0.0)), 3),
        ],
        "window_range_s": [round(float(times[0] - t0), 3), round(float(times[-1] - t0), 3)],
        "recording_range_s": [round(float(times[0]), 3), round(float(times[-1]), 3)],
        "handle_s": handle,
        "camera": cam,
        "camera_note": shot.get("camera", ""),
        "render": {"supersampling": ss, "seconds": round(time.perf_counter() - t_start, 1)},
        "arm_bbox_px": [round(v) for v in arm_box] if arm_box[0] < 1e8 else None,
        "arm_bbox_px_1920": [round(v * 1920 / w) for v in arm_box] if arm_box[0] < 1e8 else None,
        "arm_bbox_note": "the arm's links (centres padded by 85 mm) and the cup over every rendered frame",
        "sidecar": side,
    }
    print(f"  {sid}: {len(times)} frames {w}x{h} -> {out / (fname + '.mp4')}" + (" (grab only)" if grab_only else ""))
    return info


def camera_eye(rec: Recording, comp: dict[str, Any], args: argparse.Namespace, out: Path, fps: float, handle: float) -> dict[str, Any]:
    """Per part: the ride-in to PE1, the capture on the frame at the shot's end; the AI stills."""
    from ai_view_deck import analyze, big_twin  # noqa: PLC0415

    from airc.common.config import load_config  # noqa: PLC0415
    from airc.twin.catalogue import PartCatalogue  # noqa: PLC0415
    from airc.vision import models  # noqa: PLC0415
    from airc.vision.detector import LabelMap, OpenVinoDetector  # noqa: PLC0415

    parts = dict(kv.split("=") for kv in args.parts.split(","))
    decisions = {int(d["part_id"]): d for d in (rec.meta.get("report") or {}).get("decisions", [])}
    detector = None if args.grab_only else OpenVinoDetector(models.yoloe_dir("visual"), LabelMap.for_slugs(PartCatalogue.load()))
    pe1 = big_twin().geo.pe1_x
    shots_out = {}
    for shot in comp["shots"]:
        sid = shot["id"]
        part = CAMS[sid]["part"]
        if part not in parts:
            continue
        plc_id = int(parts[part])
        t_cap = rec.capture_time(plc_id)
        n = round((shot["end"] - shot["start"] + 2 * handle) * fps)
        k_cap = round((shot["end"] - shot["start"] + handle) * fps)  # the capture on the shot's end
        times = t_cap + (np.arange(n) - k_cap) / fps
        t0 = t_cap - shot["end"]
        ctx = {"pid": {"hero": rec.twin_pid(plc_id, pe1)}, "bins": {}, "hero_bin": None}
        info = render_shot(rec, shot, "camera-eye", t0, ctx, out, fps, handle, args.grab_only, False, times)
        info["capture"] = {"plc_part_id": plc_id, "t_rec": round(t_cap, 4), "frame": k_cap}
        d = decisions.get(plc_id)
        quality = None
        if d is not None:
            from airc.bridge.messages import Quality  # noqa: PLC0415

            quality = Quality(int(d["quality"])).name.title()
        info["thx02_quality"] = quality
        if detector is not None:
            twin = big_twin()
            Playback(twin, rec.arrays).apply(t_cap)
            tp = next(q for q in rec.lines[rec.k(t_cap)]["parts"] if q["pid"] == ctx["pid"]["hero"])
            truth = {"x": tp["x_mm"], "y": tp["y_mm"],
                     "theta_deg": round(((tp["theta_deg"] + 90.0) % 180.0) - 90.0, 1), "quality": tp["quality"]}
            ai = analyze(twin, part, detector, load_config().vision.min_confidence, None,
                         extra={"truth_belt_mm": truth, "thx02_quality": quality,
                                "thx02_source": d.get("source") if d else None,
                                "plc_part_id": plc_id, "source_recording": str(rec.path)})
            if ai is not None:
                (out / f"ai_{part}.json").write_text(json.dumps(
                    {"mask_polygon_px": ai["mask_polygon_px"], "thx02_quality": quality,
                     "plc_part_id": plc_id, "capture_t_rec": round(t_cap, 4)}, indent=1) + "\n", encoding="utf-8")
        shots_out[sid] = info
    return shots_out


def main() -> int:
    p = argparse.ArgumentParser(description="Raw clips of one composition from one recording.")
    p.add_argument("composition")
    p.add_argument("--rec", type=Path, required=True)
    p.add_argument("--hero", type=int, help="PLC part id of the hero part (P, or S)")
    p.add_argument("--next", type=int, help="PLC part id of the next part (softmotion's return)")
    p.add_argument("--second", type=int, help="PLC part id of the second part (R in defect-sorting)")
    p.add_argument("--pids", help="twin part ids instead: hero=<pid>,next=<pid>,second=<pid>")
    p.add_argument("--align", help="<event>@<composition s>: capture|grip|release|waitpart|estop")
    p.add_argument("--t0", type=float, help="recording time of composition time 0")
    p.add_argument("--parts", help="camera-eye: ok_box=<id>,rework_jar=<id>,scrap_can=<id>")
    p.add_argument("--shots", help="only these shot ids")
    p.add_argument("--out-root", type=Path, default=RENDERS / "clips")
    p.add_argument("--grab-only", action="store_true", help="the middle frame of each shot only")
    p.add_argument("--draft", action="store_true", help="quarter size, no supersampling")
    p.add_argument("--sidecar-only", action="store_true", help="recompute clip.json's sidecars, no frames")
    args = p.parse_args()
    below_normal_priority()
    cfg = json.loads(SHOTS.read_text(encoding="utf-8"))
    comp = cfg["compositions"][args.composition]
    fps, handle = float(cfg["fps"]), float(cfg["handle_s"])
    rec = Recording(args.rec.resolve())
    out = args.out_root / args.composition
    summary: dict[str, Any] = {"composition": args.composition, "source_recording": str(rec.path),
                               "source_meta": {k: rec.meta.get(k) for k in ("argv", "recorded_at", "git_commit", "synthetic")}}
    if args.composition == "camera-eye":
        summary["shots"] = camera_eye(rec, comp, args, out, fps, handle)
        summary["hidden_twin_pids"] = []
    else:
        pe1 = make_twin(beauty=False, dressed=False).geo.pe1_x
        pid = {}
        for key, plc in (("hero", args.hero), ("next", args.next), ("second", args.second)):
            if plc is not None:
                pid[key] = rec.twin_pid(plc, pe1)
        if args.pids:
            pid.update({k: int(v) for k, v in (kv.split("=") for kv in args.pids.split(","))})
        if args.t0 is not None:
            t0 = args.t0
        elif args.align:
            kind, at = args.align.split("@")
            t0 = rec.event_time(kind, pid.get("hero"), args.hero) - float(at)
        else:  # windowed shot list: every shot has rec_in / rec_out
            t0 = 0.0
        ctx = {"pid": pid, "bins": {k: rec.final_bin(v) for k, v in pid.items()}, "sidecar_only": args.sidecar_only}
        ctx["hero_bin"] = ctx["bins"].get("hero")
        summary.update({"t0_rec_s": round(t0, 4), "align": args.align, "hero": {
            "plc_ids": {"hero": args.hero, "next": args.next, "second": args.second}, "twin_pids": pid,
            "hero_bin": ctx["hero_bin"]}, "hidden_twin_pids": [],
            "hidden_note": "nothing hidden: every part of the recorded run is shown as recorded"})
        only = set(args.shots.split(",")) if args.shots else None
        summary["shots"] = {}
        for shot in comp["shots"]:
            if only and shot["id"] not in only:
                continue
            summary["shots"][shot["id"]] = render_shot(rec, shot, args.composition, t0, ctx, out, fps, handle,
                                                       args.grab_only, args.draft)
    clip_json = out / "clip.json"
    if clip_json.exists() and args.sidecar_only:  # only the sidecars change
        old = json.loads(clip_json.read_text(encoding="utf-8"))
        for sid, info in summary["shots"].items():
            old["shots"][sid]["sidecar"] = info["sidecar"]
        old["hidden_twin_pids"] = []
        summary = old
    elif clip_json.exists() and args.shots:  # keep the other shots' entries
        old = json.loads(clip_json.read_text(encoding="utf-8"))
        old.get("shots", {}).update(summary["shots"])
        summary["shots"] = old["shots"]
    out.mkdir(parents=True, exist_ok=True)
    clip_json.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    print("wrote", clip_json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
