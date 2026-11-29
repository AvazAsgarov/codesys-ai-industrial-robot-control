"""THX-02 quality benchmark (``airc eval quality``): ok / rework / scrap from the vision crop.

Each sample is one part of a random class and a given quality (the qualities in equal shares,
shuffled) lying near photo-eye PE1 at a random pose, rendered by the inspection camera with the
seeded image randomisation. The detector (by default the cell's YOLOE with visual prompts) runs
on the same window around PE1 that the vision worker uses, and the part's crop is cut exactly as
the vision worker cuts it (:func:`airc.vision.service.crop_part`). Every detected part is then
asked through the cell's :class:`~airc.decision.service.DecisionService` (live API under the
client rate limit and recorded, or replayed from a recording), one part at a time.

Scores: the confusion matrix truth x answer (``none`` = no AI answer, the rule fallback),
accuracy over all asked parts and over the answered ones, recall per quality, and defect
detection (rework or scrap vs ok). Detection of the class on defective parts is reported too.
"""

import json
import math
import time
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

from airc.bridge.messages import DecisionSource, Quality
from airc.decision.service import DecisionService, PartRequest, crop_to_png
from airc.evaluation.metrics import Box, iou, percentile_summary
from airc.twin.config import TwinConfig
from airc.twin.twin import PartQuality, PartSpec, Twin
from airc.vision.camera import CameraModel
from airc.vision.detector import Detection, Detector
from airc.vision.render import FrameRenderer, Randomisation
from airc.vision.service import crop_part, crop_roi, pe1_roi

QUALITIES: tuple[PartQuality, ...] = ("ok", "rework", "scrap")
BY_QUALITY: dict[Quality, PartQuality] = {
    Quality.OK: "ok",
    Quality.REWORK: "rework",
    Quality.SCRAP: "scrap",
}
X_RANGE_MM = 30.0  # part centre: PE1 +- this along the belt (where the capture happens)
Y_RANGE_MM = 50.0  # and +- this across it (the scenarios' y_offset_mm)
MATCH_IOU = 0.3  # a detection overlapping the part's true box this much is the part
NOT_DETECTED = "not detected"


@dataclass(frozen=True)
class QualitySample:
    """One rendered part: its truth and what the vision worker would hand on."""

    part_id: int
    cls: int
    quality: PartQuality
    detected_cls: int | None  # None: the detector did not find the part
    confidence: float
    crop: NDArray[np.uint8]  # empty when not detected


@dataclass(frozen=True)
class QualityOutcome:
    """A sample's truth and THX-02's answer (``predicted`` None: no AI answer)."""

    part_id: int
    cls: int
    quality: PartQuality
    detected_cls: int | None
    confidence: float
    predicted: PartQuality | None
    reason: str | None  # why there is no AI answer
    quality_prob: float
    ident_reliable: bool
    latency_ms: float


def _qualities(rng: np.random.Generator, parts: int) -> list[PartQuality]:
    """``parts`` qualities in (nearly) equal shares, shuffled."""
    out: list[PartQuality] = [QUALITIES[i % len(QUALITIES)] for i in range(parts)]
    order = rng.permutation(parts)
    return [out[int(i)] for i in order]


def _true_box(mask: NDArray[np.bool_]) -> tuple[float, float, float, float]:
    vs, us = np.nonzero(mask)
    return float(us.min()), float(vs.min()), float(us.max() + 1), float(vs.max() + 1)


def _match(dets: Sequence[Detection], box: tuple[float, float, float, float]) -> Detection | None:
    """The part's detection: the class-bearing one that overlaps its true box most."""
    best, best_iou = None, MATCH_IOU
    for det in dets:
        if det.cls is None:
            continue
        overlap = iou(Box(*det.box_xyxy), Box(*box))
        if overlap >= best_iou:
            best, best_iou = det, overlap
    return best


def render_quality_samples(
    seed: int,
    parts: int,
    twin_cfg: TwinConfig,
    detector: Detector | None = None,
) -> Iterator[QualitySample]:
    """Render ``parts`` single-part samples; the same seed and configuration give the same ones.

    Args:
        seed: Seed of classes, qualities, poses and the image randomisation.
        parts: Number of samples (part ids 1..parts).
        twin_cfg: Twin configuration with catalogue parts.
        detector: Finds the part in the window (``None``: the true box, as an oracle would).

    Yields:
        One sample after another (the renderer lives as long as the iterator).
    """
    twin = Twin(cfg=twin_cfg)
    camera = CameraModel.from_mujoco(twin.model, twin.data, "cam_inspect")
    roi = pe1_roi(camera, twin.geo, twin_cfg)
    rng = np.random.default_rng(seed)
    qualities = _qualities(rng, parts)
    renderer = FrameRenderer(twin.model, "cam_inspect", twin_cfg)
    try:
        for index, quality in enumerate(qualities):
            spec = PartSpec(
                cls=int(rng.integers(len(twin_cfg.parts.classes))),
                x_mm=twin.geo.pe1_x + float(rng.uniform(-X_RANGE_MM, X_RANGE_MM)),
                y_mm=float(rng.uniform(-Y_RANGE_MM, Y_RANGE_MM)),
                theta_deg=float(rng.uniform(-180.0, 180.0)),
                quality=quality,
            )
            pid = twin.spawn(spec)
            window = crop_roi(renderer.render(twin.data, Randomisation.draw(rng)), roi)
            mask = window.bodies == twin.part_body_id(pid)
            twin.remove_part(pid)
            truth = Detection("truth", spec.cls, 1.0, _true_box(mask), mask)
            det = truth if detector is None else _match(detector.detect(window.rgb), truth.box_xyxy)
            yield QualitySample(
                part_id=index + 1,
                cls=spec.cls,
                quality=quality,
                detected_cls=None if det is None else det.cls,
                confidence=0.0 if det is None else det.confidence,
                crop=np.zeros((0, 0, 3), np.uint8) if det is None else crop_part(window.rgb, det),
            )
    finally:
        renderer.close()


NEUTRAL = Randomisation(  # the reference images: no image randomisation
    light_scale=1.0, light_tilt_deg=(0.0, 0.0), noise_sigma=0.0, blur_sigma_px=0.0
)


def render_reference_crops(twin_cfg: TwinConfig) -> dict[str, NDArray[np.uint8]]:
    """One good (``ok``) part per class, as the cell's reference images for THX-02.

    Each part lies at PE1 on the belt centre line at yaw 0, rendered by ``cam_inspect`` without
    the image randomisation and cut like the vision worker cuts a crop (true box + margin).

    Args:
        twin_cfg: Twin configuration with catalogue parts.

    Returns:
        Class name -> RGB crop, in class order.
    """
    twin = Twin(cfg=twin_cfg)
    camera = CameraModel.from_mujoco(twin.model, twin.data, "cam_inspect")
    roi = pe1_roi(camera, twin.geo, twin_cfg)
    renderer = FrameRenderer(twin.model, "cam_inspect", twin_cfg)
    out: dict[str, NDArray[np.uint8]] = {}
    try:
        for cls, part in enumerate(twin_cfg.parts.classes):
            pid = twin.spawn(PartSpec(cls=cls, x_mm=twin.geo.pe1_x, y_mm=0.0, theta_deg=0.0))
            window = crop_roi(renderer.render(twin.data, NEUTRAL), roi)
            mask = window.bodies == twin.part_body_id(pid)
            twin.remove_part(pid)
            box = Detection("reference", cls, 1.0, _true_box(mask), mask)
            out[part.name] = crop_part(window.rgb, box)
    finally:
        renderer.close()
    return out


async def ask_all(
    service: DecisionService,
    samples: Iterable[QualitySample],
    class_names: Sequence[str],
    deadline_s: float,
) -> list[QualityOutcome]:
    """Ask the decision service about every detected sample, one after another.

    Args:
        service: The cell's decision service (mode ``api`` or ``replay``).
        samples: The samples; an undetected one is not asked (the cell would quarantine it).
        class_names: Class index -> the name sent as the detected class.
        deadline_s: Time budget per part, including the wait for the rate limit.

    Returns:
        One outcome per sample, in order.
    """
    out: list[QualityOutcome] = []
    for s in samples:
        predicted: PartQuality | None = None
        reason: str | None = NOT_DETECTED
        prob, reliable, latency = 0.0, True, 0.0
        if s.detected_cls is not None and s.crop.size > 0:
            t0 = time.perf_counter()
            part = PartRequest(
                s.part_id, crop_to_png(s.crop), class_names[s.detected_cls], s.confidence
            )
            decision = await service.decide(part, deadline_s=deadline_s)
            latency = (time.perf_counter() - t0) * 1000.0
            if decision.source == DecisionSource.AI:
                predicted, reason = BY_QUALITY[decision.quality], None
                prob, reliable = decision.quality_prob, decision.ident_reliable
                latency = decision.latency_ms
            else:
                reason = decision.reason or "fallback"
        out.append(
            QualityOutcome(
                part_id=s.part_id,
                cls=s.cls,
                quality=s.quality,
                detected_cls=s.detected_cls,
                confidence=s.confidence,
                predicted=predicted,
                reason=reason,
                quality_prob=prob,
                ident_reliable=reliable,
                latency_ms=latency,
            )
        )
    return out


def _ratio(num: float, den: float) -> float:
    return num / den if den else math.nan


def _detection(outcomes: Sequence[QualityOutcome]) -> dict[str, dict[str, Any]]:
    """Per quality: parts, detected, detected with the right class, confidence."""
    out: dict[str, dict[str, Any]] = {}
    for q in QUALITIES:
        group = [o for o in outcomes if o.quality == q]
        found = [o for o in group if o.detected_cls is not None]
        out[q] = {
            "parts": len(group),
            "detected": len(found),
            "class_correct": sum(o.detected_cls == o.cls for o in found),
            "confidence": percentile_summary([o.confidence for o in found]),
        }
    return out


def score(outcomes: Sequence[QualityOutcome]) -> dict[str, Any]:
    """Confusion matrix and accuracies of the asked (detected) parts; detection per quality."""
    asked = [o for o in outcomes if o.reason != NOT_DETECTED]
    answered = [o for o in asked if o.predicted is not None]
    columns = [*QUALITIES, "none"]
    matrix = [
        [sum(o.quality == t and (o.predicted or "none") == p for o in asked) for p in columns]
        for t in QUALITIES
    ]
    correct = sum(o.predicted == o.quality for o in asked)
    defect_truth = [o.quality != "ok" for o in answered]
    defect_said = [o.predicted != "ok" for o in answered]
    hits = sum(t and s for t, s in zip(defect_truth, defect_said, strict=True))
    return {
        "asked": len(asked),
        "answered": len(answered),
        "accuracy": _ratio(correct, len(asked)),
        "accuracy_answered": _ratio(correct, len(answered)),
        "confusion": {"truth": list(QUALITIES), "predicted": columns, "matrix": matrix},
        "recall": {q: _ratio(matrix[i][i], sum(matrix[i])) for i, q in enumerate(QUALITIES)},
        "defect_detection": {
            "precision": _ratio(hits, sum(defect_said)),
            "recall": _ratio(hits, sum(defect_truth)),
        },
        "fallback_reasons": dict(Counter(o.reason for o in asked if o.predicted is None)),
        "quality_prob_mean": float(np.mean([o.quality_prob for o in answered]))
        if answered
        else math.nan,
        "ident_reliable_share": _ratio(sum(o.ident_reliable for o in answered), len(answered)),
        "decision_latency_ms": percentile_summary([o.latency_ms for o in answered]),
        "detection": _detection(outcomes),
    }


def api_latencies(recording: Path, part_ids: Iterable[int]) -> list[float]:
    """API round trips (ms) of the answered exchanges of these parts in a recording.

    The decision latency of :func:`ask_all` also holds the wait for the client rate limit; the
    recording keeps the round trip alone.
    """
    wanted = set(part_ids)
    out: list[float] = []
    for line in recording.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        if record.get("response") is not None and int(record["part_id"]) in wanted:
            out.append(float(record["latency_ms"]))
    return out
