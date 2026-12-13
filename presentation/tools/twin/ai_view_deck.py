"""What the AI sees: cam_inspect at PE1, YOLOE (visual prompts, OpenVINO), pick pose, THX-02 input.

Same path as ``airc run --vision yoloe`` (``VisionWorker._answer``): the plain twin (as in a run),
FrameRenderer -> the 640x640 window around PE1 -> OpenVinoDetector -> min confidence and the
distance to PE1 -> belt_pose -> crop_part. For display, the same camera is also rendered at twice
the resolution (2560x1440), so the 640 px window becomes a sharp 1280x1280 image; the overlays are
drawn on that, from the detection made on the real 640 px window.

Writes to presentation/assets/renders/:
- cam_<case>_roi_1280.png: the window, sharp, no overlay;
- ai/ai_<case>_overlay.png: mask, box, pick point and yaw, no text (the deck labels it);
- ai/ai_<case>_overlay_labeled.png: the same with the class and confidence chip;
- ai/ai_<case>.json: the detection, the pick pose, the truth and pixel anchors (1280 image);
- ai/cam_inspect_full_<case>.png (+ _2x): the whole camera image, the window marked (no text);
- thx02/: the reference of the class and the crop THX-02 receives (exact, and a sharp 2x one).

Usage: ``python tools/uv_run.py --group vision python ai_view_deck.py [case,...|all]``
"""

import os
import sys

os.environ.setdefault("OMP_NUM_THREADS", "2")  # gentle: other work runs on this laptop

import cv2
import mujoco
import numpy as np
from deckkit import RENDERS, save, save_json

import airc.twin.twin as twin_mod
from airc.common.config import load_config
from airc.twin.catalogue import PartCatalogue
from airc.twin.config import TwinConfig
from airc.twin.scene import build_mjcf
from airc.twin.twin import PartSpec, Twin
from airc.vision import models
from airc.vision.camera import CameraModel
from airc.vision.detector import Detection, LabelMap, OpenVinoDetector
from airc.vision.pose import mask_pose
from airc.vision.render import FrameRenderer
from airc.vision.service import CALIBRATED, MAX_DISTANCE_MM, belt_pose, crop_part, crop_roi, pe1_roi

MM = 0.001
K = 2  # display scale of the sharp render
CLASS_RGB = {0: (255, 200, 60), 1: (40, 170, 255), 2: (120, 230, 120)}
LIME = (217, 255, 92)  # deck accent, used for the pick marker
INK = (12, 12, 13)
CASES = {
    "ok_box": PartSpec(0, y_mm=-15.0, theta_deg=25.0, quality="ok"),
    "scrap_box": PartSpec(0, y_mm=10.0, theta_deg=-20.0, quality="scrap"),
    "rework_jar": PartSpec(1, y_mm=20.0, theta_deg=0.0, quality="rework"),
    "scrap_can": PartSpec(2, y_mm=-20.0, theta_deg=0.0, quality="scrap"),
}


def big_twin() -> Twin:
    """The plain twin with a 2560x1440 offscreen buffer (nothing else changed)."""

    def build(geo: object, cfg: object, showcase: bool = False) -> str:
        xml = build_mjcf(geo, cfg, showcase=showcase)  # type: ignore[arg-type]
        return xml.replace(
            '<global offwidth="1920" offheight="1080"/>',
            '<global offwidth="2560" offheight="1440"/>',
        )

    twin_mod.build_mjcf = build  # type: ignore[assignment]
    try:
        return Twin(cfg=TwinConfig.load(parts="catalogue"))
    finally:
        twin_mod.build_mjcf = build_mjcf


def render_2x(twin: Twin) -> np.ndarray:
    c = twin.cfg.camera
    r = mujoco.Renderer(twin.model, c.height_px * K, c.width_px * K)
    opt = mujoco.MjvOption()
    opt.geomgroup[:] = 1  # as FrameRenderer (the plain twin has no showcase group)
    r.update_scene(twin.data, camera="cam_inspect", scene_option=opt)
    rgb = r.render()
    r.close()
    return rgb


def world(twin: Twin, x_mm: float, y_mm: float, z_mm: float) -> np.ndarray:
    g = twin.geo
    return np.array(
        [
            (g.belt_origin_x + x_mm) * MM,
            (g.belt_origin_y + y_mm) * MM,
            (g.belt_surface_z + z_mm) * MM,
        ]
    )


def choose(dets: list[Detection], roi, camera, twin: Twin, min_conf: float):  # noqa: ANN001, ANN201
    """The detection the vision worker would answer with (travel 0)."""
    best = None
    for det in dets:
        if det.cls is not None and det.confidence < min_conf:
            continue
        pose = belt_pose(det, roi, camera, twin.geo, twin.cfg.parts.classes)
        distance = abs(pose.x_mm - twin.geo.pe1_x)
        if distance > MAX_DISTANCE_MM:
            continue
        key = distance + (0.0 if det.cls is not None else 1e6)
        if best is None or key < best[0]:
            best = (key, det, pose)
    return None if best is None or best[1].cls is None else (best[1], best[2])


def run_case(name: str, spec: PartSpec, detector: OpenVinoDetector, min_conf: float) -> None:
    twin = big_twin()
    pid = twin.spawn(
        PartSpec(spec.cls, spec.y_mm, spec.theta_deg, x_mm=twin.geo.pe1_x, quality=spec.quality)
    )
    twin.step(twin.joint_positions_rad(), 0.0, 0.0, False)
    analyze(twin, name, detector, min_conf, pid)


def analyze(  # noqa: PLR0915
    twin: Twin, name: str, detector: OpenVinoDetector, min_conf: float, pid: int | None = None,
    extra: dict | None = None,
) -> dict | None:
    """Everything the deck shows of one capture, for the twin's current state (scripted or
    replayed from a recording): the clean 2x camera frame, the window, the overlays, the crops."""
    cal = models.repo_root() / CALIBRATED
    camera = (
        CameraModel.load(cal)
        if cal.is_file()
        else CameraModel.from_mujoco(twin.model, twin.data, "cam_inspect")
    )
    truth = twin.part(pid) if pid is not None else None
    renderer = FrameRenderer(twin.model, "cam_inspect", twin.cfg)
    frame = renderer.render(twin.data)
    renderer.close()
    sharp = render_2x(twin)
    roi = pe1_roi(camera, twin.geo, twin.cfg)
    r0, c0 = roi[0].start, roi[1].start
    win = crop_roi(frame, roi)
    dets = detector.detect(win.rgb)
    for d in dets:
        print(f"  {name}: {d.label} cls={d.cls} conf={d.confidence:.3f}")
    big = sharp[r0 * K : roi[0].stop * K, c0 * K : roi[1].stop * K].copy()
    save(big, RENDERS / f"cam_{name}_roi_1280.png")
    full = frame.rgb.copy()
    cv2.rectangle(full, (c0, r0), (roi[1].stop - 1, roi[0].stop - 1), LIME, 3)
    save(full, RENDERS / "ai" / f"cam_inspect_full_{name}.png")
    save(sharp, RENDERS / "ai" / f"cam_inspect_full_{name}_2x.png")  # clean: the capture frame
    full2 = sharp.copy()
    cv2.rectangle(full2, (c0 * K, r0 * K), (roi[1].stop * K - 1, roi[0].stop * K - 1), LIME, 6)
    save(full2, RENDERS / "ai" / f"cam_inspect_full_{name}_2x_window.png")
    chosen = choose(dets, roi, camera, twin, min_conf)
    if chosen is None:
        print(f"  {name}: no part above the confidence threshold")
        return None
    det, pose = chosen
    color = CLASS_RGB.get(det.cls, (255, 255, 255))
    mask = cv2.resize(det.mask.astype(np.uint8), None, fx=K, fy=K, interpolation=cv2.INTER_NEAREST)
    mask = cv2.GaussianBlur(mask.astype(np.float32), (0, 0), 1.0) > 0.5
    over = big.astype(np.float32)
    over[mask] = 0.6 * over[mask] + 0.4 * np.array(color, np.float32)
    over = over.astype(np.uint8)
    contours, _ = cv2.findContours(mask.astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    cv2.drawContours(over, contours, -1, color, 3, cv2.LINE_AA)
    x0, y0, x1, y1 = (round(v * K) for v in det.box_xyxy)
    cv2.rectangle(over, (x0, y0), (x1, y1), color, 3, cv2.LINE_AA)
    grip = twin.cfg.parts.classes[det.cls].grip_height_mm

    def px(p: np.ndarray) -> tuple[int, int]:
        u, v = camera.project(p)
        return round((u - c0) * K), round((v - r0) * K)

    th = np.radians(pose.theta_deg)
    centre = px(world(twin, pose.x_mm, pose.y_mm, grip))
    half = 60.0
    a = px(world(twin, pose.x_mm - half * np.cos(th), pose.y_mm - half * np.sin(th), grip))
    b = px(world(twin, pose.x_mm + half * np.cos(th), pose.y_mm + half * np.sin(th), grip))
    cv2.line(over, a, b, INK, 9, cv2.LINE_AA)
    cv2.arrowedLine(over, centre, b, INK, 9, cv2.LINE_AA, tipLength=0.3)
    cv2.line(over, a, b, LIME, 5, cv2.LINE_AA)
    cv2.arrowedLine(over, centre, b, LIME, 5, cv2.LINE_AA, tipLength=0.3)
    cv2.circle(over, centre, 13, INK, -1, cv2.LINE_AA)
    cv2.circle(over, centre, 9, LIME, -1, cv2.LINE_AA)
    save(over, RENDERS / "ai" / f"ai_{name}_overlay.png")
    lab = over.copy()
    text = f"{det.label}  {det.confidence:.2f}"
    font, scale, thick = cv2.FONT_HERSHEY_DUPLEX, 1.1, 2
    (tw, tht), _ = cv2.getTextSize(text, font, scale, thick)
    ly = y0 - 14 if y0 - tht - 28 > 0 else y1 + tht + 20
    cv2.rectangle(lab, (x0 - 2, ly - tht - 12), (x0 + tw + 18, ly + 10), color, -1)
    cv2.putText(lab, text, (x0 + 8, ly), font, scale, INK, thick, cv2.LINE_AA)
    save(lab, RENDERS / "ai" / f"ai_{name}_overlay_labeled.png")
    mp = mask_pose(det.mask)
    poly = max(contours, key=cv2.contourArea)
    poly = cv2.approxPolyDP(poly, 1.5, True).reshape(-1, 2).tolist()
    truth_json = None
    if truth is not None:
        truth_json = {
            "x": round(truth.x_mm, 1),
            "y": round(truth.y_mm, 1),
            "theta_deg": round(((truth.theta_deg + 90.0) % 180.0) - 90.0, 1),
            "quality": truth.quality,
        }
    info = {
            "image": f"ai_{name}_overlay.png",
            "size_px": [big.shape[1], big.shape[0]],
            "note": "the detector ran on the 640x640 window; pixels here are x2",
            "label": det.label,
            "plc_class": det.cls,
            "confidence": round(float(det.confidence), 3),
            "box_xyxy_px": [x0, y0, x1, y1],
            "mask_centroid_px": [round(mp.u * K), round(mp.v * K)],
            "pick_point_px": list(centre),
            "yaw_arrow_tip_px": list(b),
            "pick_belt_mm": {
                "x": round(pose.x_mm, 1),
                "y": round(pose.y_mm, 1),
                "theta_deg": round(pose.theta_deg, 1),
            },
            "truth_belt_mm": truth_json,
            "window_in_full_frame_px": [c0, r0, roi[1].stop, roi[0].stop],
            "mask_polygon_px": poly,
            "mask_polygon_note": "outer contour of the YOLOE mask, px of the 1280 x 1280 window image",
            **(extra or {}),
    }
    save_json(info, RENDERS / "ai" / f"ai_{name}.json")
    crop = crop_part(win.rgb, det)  # exactly what THX-02 receives
    save(crop, RENDERS / "thx02" / f"thx02_crop_{name}.png")
    bx0, by0, bx1, by1 = det.box_xyxy
    mx, my = (bx1 - bx0) * 0.1, (by1 - by0) * 0.1  # crop_part's margin, in the sharp render
    sx0, sy0 = max(int((bx0 - mx) * K), 0), max(int((by0 - my) * K), 0)
    sx1, sy1 = (
        min(int((bx1 + mx) * K) + K, big.shape[1]),
        min(int((by1 + my) * K) + K, big.shape[0]),
    )
    save(big[sy0:sy1, sx0:sx1], RENDERS / "thx02" / f"thx02_crop_{name}_2x.png")
    print(
        f"  {name}: pose x {pose.x_mm:.1f} y {pose.y_mm:.1f} th {pose.theta_deg:.1f} | truth "
        f"{truth_json} | crop {crop.shape[1]}x{crop.shape[0]}"
    )
    return info


def references() -> None:
    ref_dir = load_config().decision.reference_dir
    if ref_dir is None:
        return
    for p in sorted(ref_dir.glob("*.png")):
        img = cv2.imread(str(p))
        save(img[:, :, ::-1], RENDERS / "thx02" / f"thx02_reference_{p.stem}.png")


def pair(name: str, ref_slug: str) -> None:
    """Reference and crop side by side on the panel colour, no text (the deck labels them)."""
    ref = cv2.imread(str(RENDERS / "thx02" / f"thx02_reference_{ref_slug}.png"))[:, :, ::-1]
    crop = cv2.imread(str(RENDERS / "thx02" / f"thx02_crop_{name}_2x.png"))[:, :, ::-1]
    h = 600

    def fit(im: np.ndarray) -> np.ndarray:
        return cv2.resize(
            im, (round(im.shape[1] * h / im.shape[0]), h), interpolation=cv2.INTER_CUBIC
        )

    a, b = fit(ref), fit(crop)
    pad = 48
    canvas = np.full(
        (h + 2 * pad, a.shape[1] + b.shape[1] + 3 * pad, 3), (0xFA, 0xF9, 0xF5), np.uint8
    )
    canvas[pad : pad + h, pad : pad + a.shape[1]] = a
    canvas[pad : pad + h, 2 * pad + a.shape[1] : 2 * pad + a.shape[1] + b.shape[1]] = b
    save(canvas, RENDERS / "thx02" / f"thx02_pair_{name}.png")


def main(which: str) -> None:
    min_conf = load_config().vision.min_confidence
    detector = OpenVinoDetector(
        models.yoloe_dir("visual"), LabelMap.for_slugs(PartCatalogue.load())
    )
    detector.detect(np.zeros((640, 640, 3), np.uint8))  # warm-up
    for name, spec in CASES.items():
        if which == "all" or name in which.split(","):
            run_case(name, spec, detector, min_conf)
    references()
    for name in ("ok_box", "scrap_box"):
        if (RENDERS / "thx02" / f"thx02_crop_{name}_2x.png").is_file():
            pair(name, "probiotic_box")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "all")
