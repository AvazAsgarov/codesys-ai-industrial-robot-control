"""Bring the edit's inputs into video-src/assets/ (git-ignored) and keep the placeholders in step.

Run from presentation/video-src:  python -I tools/sync_assets.py [--force]

- fonts: the deck's woff2 files -> assets/fonts/
- stills: every still the compositions show as an image -> assets/stills/ (same sub-paths as in
  presentation/assets/renders/)
- footage: for every shot of shots.json -> assets/footage/<shot>.mp4. The raw clip
  presentation/assets/renders/clips/<composition>/<shot>.mp4 is used when it exists (re-encoded to
  H.264 yuv420p 30 fps, 1 s handles kept); otherwise the shot's still becomes a static placeholder of
  the same length. Swapping a placeholder for the real clip is therefore a file drop + this script.
- HMI captures for the fault scenario: presentation/assets/shots/fault/<n>_*.png when they exist,
  else the old 960 x 540 captures from docs/images (placeholders) -> assets/hmi/<n>.png
- AI overlay data for camera-eye: mask outline (from the overlay images, or the clip's
  ai_<part>.json "mask_polygon_px" when the render agent provides it), box, pick point, yaw, pose
  -> written into compositions/camera-eye.html between the AI_DATA markers.
"""

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

HERE = Path(__file__).resolve().parents[1]  # presentation/video-src
DECK = HERE.parent  # presentation
REPO = DECK.parent
RENDERS = DECK / "assets" / "renders"
CLIPS = RENDERS / "clips"
OUT = HERE / "assets"
FORCE = "--force" in sys.argv

FONTS = ["geist-mono-latin.woff2", "instrument-sans-latin.woff2", "bricolage-grotesque-latin.woff2"]
STILLS = [
    *(f"thx02/thx02_crop_{p}_2x.png" for p in ("ok_box", "rework_jar", "scrap_can", "scrap_box")),
    "thx02/thx02_reference_probiotic_box.png",
    "thx02/thx02_reference_vitamin_jar.png",
    "thx02/thx02_reference_coffee_can.png",
]
LOGOS = ["huggingface.png", "codesys.png"]
AI_PARTS = {"ok": "ok_box", "rework": "rework_jar", "scrap": "scrap_can"}
# fault-scenario HMI captures per variant: assets/hmi/<fault>/<n>.png (n = the timing file's hmi_captures);
# placeholders until the live captures exist: the old 960 x 540 captures from docs/images
HMI_VARIANTS = {"estop": 6, "door": 6, "bridge": 6, "binfull": 4}


def newer(src: Path, dst: Path) -> bool:
    return FORCE or not dst.exists() or src.stat().st_mtime > dst.stat().st_mtime


def copy(src: Path, dst: Path) -> None:
    if not src.exists():
        print(f"  missing: {src}")
        return
    if newer(src, dst):
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        print(f"  copied {src.relative_to(REPO)}")


def ffmpeg(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def footage(comp: str, shot: dict, handle: float, fps: int, comp_len: float) -> None:
    dst = OUT / "footage" / f"{shot['id']}.mp4"
    dst.parent.mkdir(parents=True, exist_ok=True)
    length = comp_len + 4  # a still placeholder long enough for any data-media-start
    raw = CLIPS / comp / f"{shot['id']}.mp4"
    if raw.exists():
        if not newer(raw, dst) and not dst.with_suffix(".placeholder").exists():
            return
        try:  # a clip the render agent is still writing fails here: keep the placeholder for now
            ffmpeg(["-i", str(raw), "-an", "-vf", f"fps={fps},format=yuv420p", "-c:v", "libx264",
                    "-preset", "medium", "-crf", "14", "-g", str(fps), "-threads", "4", str(dst) + ".tmp.mp4"])
            Path(str(dst) + ".tmp.mp4").replace(dst)
            dst.with_suffix(".placeholder").unlink(missing_ok=True)
            print(f"  clip   {shot['id']} <- {raw.relative_to(DECK)}")
            return
        except subprocess.CalledProcessError:
            print(f"  clip   {shot['id']}: {raw.name} not readable yet, placeholder kept")
            Path(str(dst) + ".tmp.mp4").unlink(missing_ok=True)
    still = RENDERS / shot["still"]
    m = re.match(r"ai/cam_inspect_full_(\w+)_2x\.png", shot["still"])
    if m:
        still = clean_frame(m.group(1))
    stamp = dst.with_suffix(".placeholder")
    key = f"{shot['still']}|{length:.2f}|{still.stat().st_mtime:.0f}"
    if not FORCE and dst.exists() and stamp.exists() and stamp.read_text() == key:
        return
    ffmpeg(["-loop", "1", "-framerate", str(fps), "-i", str(still), "-t", f"{length:.3f}",
            "-vf", "scale=1920:1080:flags=lanczos,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast",
            "-tune", "stillimage", "-crf", "12", "-g", str(fps), "-threads", "2", str(dst)])
    stamp.write_text(key)
    print(f"  placeholder {shot['id']} <- {shot['still']} ({length:.1f} s)")


def clean_frame(part: str) -> Path:
    """The capture frame (2560 x 1440, no drawn detector window) -> assets/stills/ai/cam_clean_<part>_2x.png."""
    src = RENDERS / "ai" / f"cam_inspect_full_{part}_2x.png"
    dst = OUT / "stills" / "ai" / f"cam_clean_{part}_2x.png"
    copy(src, dst)
    return dst


def mask_outline(part: str) -> list[list[int]]:
    """Outer contour of the YOLOE mask, in px of the 1280 x 1280 detector-window image (x2)."""
    raw = cv2.imread(str(RENDERS / f"cam_{part}_roi_1280.png")).astype(np.int32)
    ovl = cv2.imread(str(RENDERS / "ai" / f"ai_{part}_overlay.png")).astype(np.int32)
    d = np.abs(raw - ovl).sum(axis=2)
    m = ((d > 40) & (d < 300)).astype(np.uint8) * 255  # the tint; the drawn lines are brighter
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    cs, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    c = max(cs, key=cv2.contourArea)
    c = cv2.approxPolyDP(c, 1.5, True)
    return c.reshape(-1, 2).tolist()


def vision_events() -> dict:
    """The run's vision answers by PLC part id (what GVL_Bridge.stVision carried): x, y, theta, confidence."""
    meta = CLIPS / "camera-eye" / "clip.json"
    if not meta.exists():
        return {}
    rec = Path(json.loads(meta.read_text(encoding="utf-8"))["source_recording"]).with_suffix(".json")
    if not rec.exists():
        return {}
    ev = json.loads(rec.read_text(encoding="utf-8"))["events"]
    return {e["msg"]["part_id"]: e["msg"] for e in ev if e["kind"] == "vision"}


def ai_data() -> dict:
    data = {}
    vision = vision_events()
    for q, part in AI_PARTS.items():
        meta = json.loads((RENDERS / "ai" / f"ai_{part}.json").read_text(encoding="utf-8"))
        clip_meta = CLIPS / "camera-eye" / f"ai_{part}.json"
        if clip_meta.exists():
            meta.update(json.loads(clip_meta.read_text(encoding="utf-8")))
        poly = meta.get("mask_polygon_px") or mask_outline(part)
        x0, y0 = meta["window_in_full_frame_px"][:2]  # detector window in the 1280 x 720 frame
        off = (2 * x0, 2 * y0)  # -> px of the 2560 x 1440 frame (the roi images are x2 already)

        def full(p: list[float]) -> list[int]:
            return [round(p[0] + off[0]), round(p[1] + off[1])]

        crop = cv2.imread(str(RENDERS / "thx02" / f"thx02_crop_{part}_2x.png"))
        frame = cv2.imread(str(RENDERS / "ai" / f"cam_inspect_full_{part}_2x.png"))
        hit = cv2.minMaxLoc(cv2.matchTemplate(frame, crop, cv2.TM_CCOEFF_NORMED))  # where the crop was cut
        msg = vision.get(int(meta.get("plc_part_id") or -1))
        if msg:  # the recorded vision answer, not the overlay's re-measurement
            meta["pick_belt_mm"] = {"x": msg["x_mm"], "y": msg["y_mm"], "theta_deg": msg["theta_deg"]}
            meta["confidence"] = msg["confidence"]
        data[q] = {
            "part": part,
            "label": meta["label"],
            "verdict": meta.get("thx02_quality") or meta["truth_belt_mm"]["quality"].capitalize(),
            "cls": meta["plc_class"],
            "conf": round(meta["confidence"], 2),
            "mask": [full(p) for p in poly],
            "box": full(meta["box_xyxy_px"][:2]) + full(meta["box_xyxy_px"][2:]),
            "pick": full(meta["pick_point_px"]),
            "yaw_tip": full(meta["yaw_arrow_tip_px"]),
            "pose": meta["pick_belt_mm"],
            "pid": meta.get("plc_part_id"),
            "window": [2 * v for v in meta["window_in_full_frame_px"]],
            "crop": [*hit[3], crop.shape[1], crop.shape[0]],
            "crop_match": round(hit[1], 3),
        }
    return data


def write_ai(data: dict) -> None:
    f = HERE / "compositions" / "camera-eye.html"
    if not f.exists():
        return
    txt = f.read_text(encoding="utf-8")
    block = "/* AI_DATA:BEGIN (written by tools/sync_assets.py) */\n      const AI = " + json.dumps(
        data, separators=(",", ":")) + ";\n      /* AI_DATA:END */"
    new = re.sub(r"/\* AI_DATA:BEGIN.*?/\* AI_DATA:END \*/", lambda _: block, txt, flags=re.S)
    if new != txt:
        f.write_text(new, encoding="utf-8")
        print("  camera-eye.html: AI data updated")


def media_starts(cfg: dict) -> None:
    """data-media-start of every footage <video> = its data-start minus the clip's own start (clip.json
    composition_range_s; placeholders start 1 s before their shot). Loop-in layers carry data-loop-period: they
    show the clip one period earlier."""
    for comp in cfg["compositions"]:
        if comp.startswith("fault-scenario"):  # one robot clip cut into segments: fault_variants.py sets them
            continue
        f = HERE / "compositions" / f"{comp}.html"
        meta = CLIPS / comp / "clip.json"
        ranges = {}
        if meta.exists():
            try:
                ranges = {k: s["composition_range_s"][0] for k, s in json.loads(meta.read_text(encoding="utf-8"))["shots"].items()}
            except (ValueError, KeyError):
                ranges = {}
        shots = {s["id"]: s for s in cfg["compositions"][comp]["shots"]}
        txt = f.read_text(encoding="utf-8")

        def fix(m: re.Match) -> str:
            tag = m.group(0)
            shot = re.search(r'src="assets/footage/([\w-]+)\.mp4"', tag).group(1)
            start = float(re.search(r'data-start="([\d.]+)"', tag).group(1))
            period = re.search(r'data-loop-period="([\d.]+)"', tag)
            t0 = start - (float(period.group(1)) if period else 0.0)
            foot, stamp = OUT / "footage" / f"{shot}.mp4", OUT / "footage" / f"{shot}.placeholder"
            real = foot.exists() and (not stamp.exists() or stamp.stat().st_mtime < foot.stat().st_mtime - 1)
            clip0 = ranges.get(shot) if real else None
            if clip0 is None:
                clip0 = shots[shot]["start"] - 1.0 if shot in shots else t0 - 1.0
            ms = round(t0 - clip0, 3)
            return re.sub(r'data-media-start="[^"]*"', f'data-media-start="{ms:g}"', tag)

        new = re.sub(r'<video[^>]*src="assets/footage/[^"]+"[^>]*>', fix, txt)
        if new != txt:
            f.write_text(new, encoding="utf-8")
            print(f"  {comp}: data-media-start updated")


def tracks(cfg: dict) -> None:
    """Per-frame hero part and TCP positions from each clip.json sidecar, in stage px (1920 x 1080) every 0.1 s
    of composition time, written into the composition between the TRACKS markers (follow cameras, part pins)."""
    for comp in cfg["compositions"]:
        meta = CLIPS / comp / "clip.json"
        f = HERE / "compositions" / f"{comp}.html"
        if not meta.exists() or "TRACKS:BEGIN" not in f.read_text(encoding="utf-8"):
            continue
        out = {}
        for shot, s in json.loads(meta.read_text(encoding="utf-8"))["shots"].items():
            k = 1920 / s["width"]
            side = s.get("sidecar") or []
            rows = side[::3]
            out[shot] = {"t0": round(rows[0]["t_comp"], 3) if rows else 0, "dt": 0.1,
                         "hero": [[round(r["hero_px"][0] * k), round(r["hero_px"][1] * k)] if r.get("hero_px") else 0 for r in rows],
                         "tcp": [[round(r["tcp_px"][0] * k), round(r["tcp_px"][1] * k)] if r.get("tcp_px") else 0 for r in rows]}
        txt = f.read_text(encoding="utf-8")
        block = ("/* TRACKS:BEGIN (written by tools/sync_assets.py from clip.json) */\n      const TRACKS = "
                 + json.dumps(out, separators=(",", ":")) + ";\n      /* TRACKS:END */")
        new = re.sub(r"/\* TRACKS:BEGIN.*?/\* TRACKS:END \*/", lambda _: block, txt, flags=re.S)
        if new != txt:
            f.write_text(new, encoding="utf-8")
            print(f"  {comp}: tracks updated")


def main() -> None:
    cfg = json.loads((HERE / "shots.json").read_text(encoding="utf-8"))
    print("fonts, stills, logos")
    for f in FONTS:
        copy(DECK / "assets" / "fonts" / f, OUT / "fonts" / f)
    for s in STILLS:
        copy(RENDERS / s, OUT / "stills" / s)
    for f in LOGOS:
        copy(DECK / "assets" / "logos" / f, OUT / "logos" / f)
    copy(DECK / "assets" / "vendor" / "gsap.min.js", OUT / "vendor" / "gsap.min.js")  # offline renders: no CDN
    for part in AI_PARTS.values():
        clean_frame(part)
    print("HMI captures")
    for k in HMI_VARIANTS:
        for png in sorted((DECK / "assets" / "shots" / "fault" / k).glob("*.png")):
            copy(png, OUT / "hmi" / k / png.name)
    print("footage")
    for comp, c in cfg["compositions"].items():
        for shot in c["shots"]:
            footage(comp, shot, cfg["handle_s"], cfg["fps"], c["duration"])
    print("media starts")
    media_starts(cfg)
    print("tracks")
    tracks(cfg)
    print("AI overlay data")
    write_ai(ai_data())


if __name__ == "__main__":
    main()
