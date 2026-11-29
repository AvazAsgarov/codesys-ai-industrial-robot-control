"""Vision service: answers the PLC's capture requests from rendered camera frames.

The runner snapshots the twin when the PLC asks for a capture and submits it; a worker thread
renders the inspection camera at that instant, detects the parts in a region of interest
around photo-eye PE1, turns the chosen part's mask into its belt pose through the (calibrated)
camera model and hands back a :class:`VisionMsg`. The bridge cycle never waits for it.
"""

import contextlib
import logging
import queue
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

import mujoco
import numpy as np
from numpy.typing import NDArray

from airc.bridge.messages import CaptureMsg, VisionMsg
from airc.twin.cell import CellGeometry
from airc.twin.config import PartClass, TwinConfig
from airc.twin.twin import Twin
from airc.vision.camera import CameraModel
from airc.vision.detector import Detection, Detector
from airc.vision.pose import mask_pose
from airc.vision.render import Frame, FrameRenderer

MAX_DISTANCE_MM = 150.0  # a detection farther from PE1 (at capture) is not the captured part
ROI_PX = 640  # detector input: a native-resolution window around PE1
AXIS_PX = 30.0  # half length of the image segment that turns theta into the belt frame
MIN_CONFIDENCE = 0.6  # default of ``vision.min_confidence``; = GVL_Params.rConfidenceThreshold
CROP_MARGIN = 0.10  # crop of the chosen part (for THX-02 in Phase 4): box + 10 %
CALIBRATED = Path("config/calibration/cam_inspect.json")

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class CaptureJob:
    """The twin's state at a capture request."""

    capture: CaptureMsg
    belt_pos_mm: float  # conveyor position when the snapshot was taken
    qpos: NDArray[np.float64]
    qvel: NDArray[np.float64]
    mocap_pos: NDArray[np.float64]
    mocap_quat: NDArray[np.float64]
    truth: list[tuple[int, int, float, float, float]] = field(
        default_factory=list[tuple[int, int, float, float, float]]
    )  # (pid, cls, x, y, theta) of the parts on the belt

    @classmethod
    def snapshot(cls, twin: Twin, capture: CaptureMsg, belt_pos_mm: float) -> "CaptureJob":
        """Copy what the renderer needs (cheap: a few hundred floats)."""
        d = twin.data
        truth = [(p.pid, p.cls, p.x_mm, p.y_mm, p.theta_deg) for p in twin.parts() if p.on_belt]
        return cls(
            capture=capture,
            belt_pos_mm=belt_pos_mm,
            qpos=d.qpos.copy(),
            qvel=d.qvel.copy(),
            mocap_pos=d.mocap_pos.copy(),
            mocap_quat=d.mocap_quat.copy(),
            truth=truth,
        )


@dataclass(frozen=True)
class VisionResult:
    """The answer to one capture, with what the evaluation needs."""

    msg: VisionMsg
    latency_ms: float
    detections: int
    crop: NDArray[np.uint8]  # the chosen part (empty if none)
    error: str | None = None
    job: CaptureJob | None = None


def _wrap_theta(deg: float) -> float:
    return (deg + 90.0) % 180.0 - 90.0


Roi = tuple[slice, slice]  # rows, columns of the full camera image


def pe1_roi(camera: CameraModel, geo: CellGeometry, cfg: TwinConfig) -> Roi:
    """The detector's window: ``ROI_PX`` square, native resolution, centred on PE1 if it fits.

    The centre is where the camera sees PE1 on the belt's centre line at half the mean part
    height; the window is shifted inside the image where it would cross the border.
    """
    heights = [c.height_mm for c in cfg.parts.classes]
    pe1 = (
        np.array(
            [
                geo.belt_origin_x + geo.pe1_x,
                geo.belt_origin_y,
                geo.belt_surface_z + np.mean(heights) / 2,
            ]
        )
        * 1e-3
    )
    u, v = camera.project(pe1)
    half = ROI_PX // 2
    cam = cfg.camera
    u0 = max(int(min(max(round(u) - half, 0), cam.width_px - ROI_PX)), 0)
    v0 = max(int(min(max(round(v) - half, 0), cam.height_px - ROI_PX)), 0)
    return slice(v0, v0 + ROI_PX), slice(u0, u0 + ROI_PX)


def crop_roi(frame: Frame, roi: Roi) -> Frame:
    """The window ``roi`` of a full camera frame (contiguous copies)."""
    return Frame(
        rgb=np.ascontiguousarray(frame.rgb[roi]),
        bodies=np.ascontiguousarray(frame.bodies[roi]),
    )


@dataclass(frozen=True)
class BeltPose:
    """A detection's pose on the belt (belt frame) and its image pose in the full frame."""

    x_mm: float
    y_mm: float
    theta_deg: float  # belt frame, wrapped to [-90, 90)
    u: float  # mask centroid in the full image
    v: float
    z_mm: float  # height above the belt of the plane the centroid is mapped onto


RECT_STEP_DEG = 0.25  # angular resolution of the outline's minimum-area rectangle


def _outline(mask: NDArray[np.bool_]) -> tuple[NDArray[np.intp], NDArray[np.intp]]:
    """Rows and columns of the mask's boundary pixels."""
    inner = mask.copy()
    inner[1:-1, 1:-1] = (
        mask[1:-1, 1:-1] & mask[:-2, 1:-1] & mask[2:, 1:-1] & mask[1:-1, :-2] & mask[1:-1, 2:]
    )
    vs, us = np.nonzero(mask & ~inner)
    return vs, us


def rect_yaw(
    mask: NDArray[np.bool_],
    roi: Roi,
    camera: CameraModel,
    geo: CellGeometry,
    size_mm: tuple[float, ...],
) -> float:
    """Yaw of a box-like part (belt frame, degrees, modulo 180) from its mask.

    The outline is mapped onto the plane of the part's top; its minimum-area rectangle gives
    the sides' direction (modulo 90 deg). The side faces seen through the tilted camera stretch
    the outline away from the camera's ground point; predicting the outline's extent along each
    side from the part's footprint plus that stretch tells which side is the part's own x axis.
    """
    sx, sy, h = size_mm[0], size_mm[1], size_mm[-1]
    vs, us = _outline(mask)
    pts = camera.pixels_to_belt(
        (us + roi[1].start).astype(np.float64), (vs + roi[0].start).astype(np.float64), h, geo
    )
    angles = np.radians(np.arange(0.0, 90.0, RECT_STEP_DEG))
    axes_u = np.stack([np.cos(angles), np.sin(angles)], 1)
    axes_v = np.stack([-np.sin(angles), np.cos(angles)], 1)
    ext_u = np.ptp(pts @ axes_u.T, axis=0)
    ext_v = np.ptp(pts @ axes_v.T, axis=0)
    best = int(np.argmin(ext_u * ext_v))
    u, v, eu, ev = axes_u[best], axes_v[best], float(ext_u[best]), float(ext_v[best])
    cam_h = camera.position_m[2] / 1e-3 - geo.belt_surface_z
    nadir = np.array(
        [
            camera.position_m[0] / 1e-3 - geo.belt_origin_x,
            camera.position_m[1] / 1e-3 - geo.belt_origin_y,
        ]
    )
    stretch = (h / cam_h) * (nadir - pts.mean(axis=0))  # base edge offset at the top plane
    k = 1.0 - h / cam_h  # the base is seen smaller than the top by this factor

    def extent(side: float, s: float) -> float:
        return max(side / 2, s + k * side / 2) + max(side / 2, -s + k * side / 2)

    su, sv = float(stretch @ u), float(stretch @ v)
    x_along_u = abs(extent(sx, su) - eu) + abs(extent(sy, sv) - ev)
    x_along_v = abs(extent(sy, su) - eu) + abs(extent(sx, sv) - ev)
    yaw = float(np.degrees(angles[best])) + (0.0 if x_along_u <= x_along_v else 90.0)
    return _wrap_theta(yaw)


def belt_pose(
    det: Detection, roi: Roi, camera: CameraModel, geo: CellGeometry, classes: Sequence[PartClass]
) -> BeltPose:
    """Pixel -> belt pose of a detection found in the window ``roi``.

    The mask centroid is mapped onto the plane at half the class height (the mean height for a
    detection without class). The yaw of a part comes from the outline's rectangle on the
    plane of its top (:func:`rect_yaw`); a detection without class gets the mask's principal
    axis (it is not picked).

    Raises:
        ValueError: If the mask is empty.
    """
    pose = mask_pose(det.mask)
    u = pose.u + roi[1].start
    v = pose.v + roi[0].start
    heights = [c.height_mm for c in classes]
    z = (heights[det.cls] if det.cls is not None else float(np.mean(heights))) / 2
    x, y = camera.pixel_to_belt(u, v, z, geo)
    if det.cls is not None:
        theta = rect_yaw(det.mask, roi, camera, geo, classes[det.cls].size_mm)
    else:
        t = np.radians(pose.theta_deg)
        du, dv = AXIS_PX * np.cos(t), -AXIS_PX * np.sin(t)  # image v points down
        x1, y1 = camera.pixel_to_belt(u - du, v - dv, z, geo)
        x2, y2 = camera.pixel_to_belt(u + du, v + dv, z, geo)
        theta = _wrap_theta(float(np.degrees(np.arctan2(y2 - y1, x2 - x1))))
    return BeltPose(x, y, theta, u, v, z)


class VisionWorker:
    """A thread that owns the renderer and the detector (OpenGL and OpenVINO stay in it)."""

    def __init__(
        self,
        twin: Twin,
        detector_factory: Callable[[], Detector],
        camera: CameraModel | None = None,
        frame_hook: Callable[[Frame], None] | None = None,
        min_confidence: float = MIN_CONFIDENCE,
    ) -> None:
        """Start the worker.

        Args:
            twin: The twin whose model is rendered (its data is never touched).
            detector_factory: Creates the detector inside the worker thread.
            camera: Camera model for pixel -> belt; default: the calibrated one
                (``config/calibration/cam_inspect.json``) if present, else the exact model.
            frame_hook: Test hook, called with each detector input (region of interest).
            min_confidence: A class detection below this is ignored; with none left the part is
                answered "not seen" (the PLC lets it pass instead of picking a guessed class).
        """
        self._twin = twin
        self._factory = detector_factory
        self._hook = frame_hook
        self._min_confidence = min_confidence
        self._camera = camera if camera is not None else self._default_camera(twin)
        self._jobs: queue.Queue[CaptureJob | None] = queue.Queue()
        self._done: queue.Queue[VisionResult] = queue.Queue()
        self._seq = 0
        self._classes = twin.cfg.parts.classes
        self._roi = pe1_roi(self._camera, twin.geo, twin.cfg)
        self.ready = threading.Event()  # set once the renderer and the detector are loaded
        self._thread = threading.Thread(target=self._run, name="vision", daemon=True)
        self._thread.start()

    @staticmethod
    def _default_camera(twin: Twin) -> CameraModel:
        from airc.vision.models import repo_root  # noqa: PLC0415

        path = repo_root() / CALIBRATED
        if path.is_file():
            return CameraModel.load(path)
        return CameraModel.from_mujoco(twin.model, twin.data, "cam_inspect")

    def submit(self, job: CaptureJob) -> None:
        """Queue a capture (returns at once)."""
        self._jobs.put(job)

    def poll(self) -> list[VisionResult]:
        """Results finished since the last poll, in submission order (never blocks)."""
        out: list[VisionResult] = []
        with contextlib.suppress(queue.Empty):
            while True:
                out.append(self._done.get_nowait())
        return out

    def close(self) -> None:
        """Stop the thread (pending jobs are dropped)."""
        self._jobs.put(None)
        self._thread.join(timeout=10.0)

    # --- worker thread ---------------------------------------------------------------------------
    def _run(self) -> None:
        model = self._twin.model
        data = mujoco.MjData(model)
        renderer: FrameRenderer | None = None
        detector: Detector | None = None
        # load both now: building the detector takes seconds, the first capture must not wait
        try:
            renderer = FrameRenderer(model, "cam_inspect", self._twin.cfg)
            detector = self._factory()
            self.ready.set()
        except Exception:  # retried at the first capture, which then answers "not seen"
            _log.exception("vision warm-up failed")
        while True:
            job = self._jobs.get()
            if job is None:
                break
            t0 = time.perf_counter()
            self._seq += 1
            try:
                if renderer is None:
                    renderer = FrameRenderer(model, "cam_inspect", self._twin.cfg)
                if detector is None:
                    detector = self._factory()
                data.qpos[:] = job.qpos
                data.qvel[:] = job.qvel
                data.mocap_pos[:] = job.mocap_pos
                data.mocap_quat[:] = job.mocap_quat
                mujoco.mj_forward(model, data)
                frame = renderer.render(data)
                result = self._answer(job, frame, detector, t0)
            except Exception as exc:  # the cell must keep running: answer "not seen"
                _log.exception("vision failed for part %s", job.capture.part_id)
                result = VisionResult(
                    msg=self._invalid(job),
                    latency_ms=(time.perf_counter() - t0) * 1000.0,
                    detections=0,
                    crop=np.zeros((0, 0, 3), dtype=np.uint8),
                    error=repr(exc),
                    job=job,
                )
            self._done.put(result)
        if renderer is not None:
            renderer.close()

    def _invalid(self, job: CaptureJob) -> VisionMsg:
        return VisionMsg(self._seq, job.capture.part_id, False, 0, 0.0, 0.0, 0.0, 0.0)

    def _answer(self, job: CaptureJob, frame: Frame, detector: Detector, t0: float) -> VisionResult:
        roi = crop_roi(frame, self._roi)
        if self._hook is not None:
            self._hook(roi)
        detections = detector.detect(roi.rgb)
        travel = job.belt_pos_mm - job.capture.belt_pos_mm
        pe1 = self._twin.geo.pe1_x
        best: tuple[float, Detection, float, float, float] | None = None
        for det in detections:
            if det.cls is not None and det.confidence < self._min_confidence:
                continue  # a guessed class (e.g. a fragment on a burn mark) is not the part
            pose = belt_pose(det, self._roi, self._camera, self._twin.geo, self._classes)
            distance = abs(pose.x_mm - travel - pe1)
            if distance > MAX_DISTANCE_MM:
                continue
            key = distance + (0.0 if det.cls is not None else 1e6)  # a part before anything else
            if best is None or key < best[0]:
                best = (key, det, pose.x_mm - travel, pose.y_mm, pose.theta_deg)
        latency = (time.perf_counter() - t0) * 1000.0
        if best is None or best[1].cls is None:
            return VisionResult(
                self._invalid(job), latency, len(detections), np.zeros((0, 0, 3), np.uint8), job=job
            )
        _, det, x, y, theta = best
        assert det.cls is not None
        msg = VisionMsg(
            seq=self._seq,
            part_id=job.capture.part_id,
            valid=True,
            cls=det.cls,
            confidence=det.confidence,
            x_mm=x,
            y_mm=y,
            theta_deg=theta,
        )
        return VisionResult(msg, latency, len(detections), crop_part(roi.rgb, det), job=job)


def crop_part(rgb: NDArray[np.uint8], det: Detection) -> NDArray[np.uint8]:
    """The crop of a detected part sent to THX-02: its box plus ``CROP_MARGIN`` on each side."""
    x0, y0, x1, y1 = det.box_xyxy
    mx, my = (x1 - x0) * CROP_MARGIN, (y1 - y0) * CROP_MARGIN
    h, w = rgb.shape[:2]
    r0, r1 = max(int(y0 - my), 0), min(int(y1 + my) + 1, h)
    c0, c1 = max(int(x0 - mx), 0), min(int(x1 + mx) + 1, w)
    return rgb[r0:r1, c0:c1].copy()
