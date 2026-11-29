"""THX-02 quality evaluation: asking, recording, replaying and scoring (no network)."""

import asyncio
import json
from pathlib import Path

import httpx
import numpy as np
import pytest

from airc.common.config import DecisionConfig
from airc.decision.recorder import Recorder, ReplaySource
from airc.decision.service import DecisionService
from airc.decision.thx02 import Thx02Client
from airc.evaluation.quality_eval import QualityOutcome, QualitySample, ask_all, score
from airc.twin.twin import PartQuality
from tests.unit.decision.conftest import BASE_URL, FakeSleep, answer, transport

NAMES = ("probiotic_box", "vitamin_jar", "coffee_can")
API = DecisionConfig(mode="api", base_url=BASE_URL)


def _sample(pid: int, quality: PartQuality, *, detected: bool = True) -> QualitySample:
    crop = np.full((12, 10, 3), pid * 20, dtype=np.uint8) if detected else np.zeros((0, 0, 3))
    return QualitySample(
        part_id=pid,
        cls=pid % 3,
        quality=quality,
        detected_cls=pid % 3 if detected else None,
        confidence=0.9 if detected else 0.0,
        crop=crop.astype(np.uint8),
    )


def _outcome(truth: PartQuality, predicted: PartQuality | None) -> QualityOutcome:
    return QualityOutcome(
        part_id=1,
        cls=0,
        quality=truth,
        detected_cls=0,
        confidence=0.9,
        predicted=predicted,
        reason=None if predicted else "timeout",
        quality_prob=0.8 if predicted else 0.0,
        ident_reliable=True,
        latency_ms=150.0,
    )


def test_score_confusion_matrix_and_accuracy() -> None:
    outcomes = [
        _outcome("ok", "ok"),
        _outcome("ok", "rework"),
        _outcome("rework", "rework"),
        _outcome("scrap", "rework"),
        _outcome("scrap", None),
    ]
    result = score(outcomes)
    assert result["confusion"]["truth"] == ["ok", "rework", "scrap"]
    assert result["confusion"]["predicted"] == ["ok", "rework", "scrap", "none"]
    assert result["confusion"]["matrix"] == [[1, 1, 0, 0], [0, 1, 0, 0], [0, 1, 0, 1]]
    assert result["asked"] == 5
    assert result["answered"] == 4
    assert result["accuracy"] == pytest.approx(2 / 5)  # no answer counts as wrong
    assert result["accuracy_answered"] == pytest.approx(2 / 4)
    assert result["recall"] == {"ok": 0.5, "rework": 1.0, "scrap": 0.0}
    # defective (rework or scrap) vs ok, over the answered parts
    assert result["defect_detection"]["recall"] == pytest.approx(2 / 2)
    assert result["defect_detection"]["precision"] == pytest.approx(2 / 3)
    assert result["fallback_reasons"] == {"timeout": 1}


def _api(handler, recorder: Recorder | None = None) -> DecisionService:
    client = Thx02Client(BASE_URL, transport=transport(handler), sleep=FakeSleep())
    return DecisionService(API, client=client, recorder=recorder)


def test_ask_records_and_replays_the_same_answers(tmp_path: Path) -> None:
    sent: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        state = json.loads(json.loads(request.content)["state"])
        sent.append(state["detected_class"])
        quality = "scrap" if state["detected_class"] == "vitamin_jar" else "ok"
        return httpx.Response(200, json=answer(quality, 0.7))

    samples = [_sample(1, "ok"), _sample(2, "scrap"), _sample(3, "rework"), _sample(4, "ok")]
    recording = tmp_path / "rec.jsonl"

    async def live() -> list[QualityOutcome]:
        svc = _api(handler, Recorder(recording, run_id="q", seed=401))
        try:
            return await ask_all(svc, samples, NAMES, deadline_s=30.0)
        finally:
            await svc.aclose()

    first = asyncio.run(live())
    assert sent == ["vitamin_jar", "coffee_can", "probiotic_box", "vitamin_jar"]
    assert [o.predicted for o in first] == ["scrap", "ok", "ok", "scrap"]
    assert [o.quality for o in first] == ["ok", "scrap", "rework", "ok"]
    assert len(recording.read_text(encoding="utf-8").splitlines()) == 4

    replay = DecisionService(
        DecisionConfig(mode="replay", replay_file=recording), replay=ReplaySource.load(recording)
    )
    again = asyncio.run(ask_all(replay, samples, NAMES, deadline_s=30.0))
    assert [o.predicted for o in again] == [o.predicted for o in first]
    assert [o.quality_prob for o in again] == [o.quality_prob for o in first]


def test_undetected_part_is_not_asked() -> None:
    calls: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json=answer("ok"))

    async def run() -> list[QualityOutcome]:
        svc = _api(handler)
        try:
            return await ask_all(svc, [_sample(5, "scrap", detected=False)], NAMES, 30.0)
        finally:
            await svc.aclose()

    (outcome,) = asyncio.run(run())
    assert calls == []
    assert outcome.predicted is None
    assert outcome.reason == "not detected"
    assert score([outcome])["detection"]["scrap"]["detected"] == 0
