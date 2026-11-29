"""Rendered quality samples and `airc eval quality` from a recording (needs OpenGL; render)."""

import asyncio
import json
from pathlib import Path

import cv2
import httpx
import numpy as np
import pytest
from typer.testing import CliRunner

from airc.cli import app
from airc.common.config import DecisionConfig, load_config
from airc.decision.recorder import Recorder
from airc.decision.service import DecisionService, load_references
from airc.decision.thx02 import Thx02Client
from airc.evaluation.quality_eval import (
    QualitySample,
    ask_all,
    render_quality_samples,
    render_reference_crops,
)
from airc.twin.config import TwinConfig
from tests.unit.decision.conftest import BASE_URL, FakeSleep, answer, transport

pytestmark = pytest.mark.render


@pytest.fixture(scope="module")
def cfg() -> TwinConfig:
    return TwinConfig.load(parts="catalogue")


def _samples(cfg: TwinConfig, seed: int, n: int) -> list[QualitySample]:
    try:
        return list(render_quality_samples(seed, n, cfg))
    except Exception as exc:  # no OpenGL context on this machine (e.g. a headless CI runner)
        if "OpenGL" in repr(exc) or "GL" in type(exc).__name__:
            pytest.skip(f"no OpenGL context: {exc}")
        raise


def test_samples_are_seeded_balanced_and_cropped(cfg: TwinConfig) -> None:
    a, b = _samples(cfg, 5, 6), _samples(cfg, 5, 6)
    assert sorted(s.quality for s in a) == ["ok", "ok", "rework", "rework", "scrap", "scrap"]
    assert [s.part_id for s in a] == [1, 2, 3, 4, 5, 6]
    for sa, sb in zip(a, b, strict=True):
        assert (sa.cls, sa.quality) == (sb.cls, sb.quality)
        assert np.array_equal(sa.crop, sb.crop)
        assert sa.detected_cls == sa.cls  # the oracle box
        assert sa.crop.ndim == 3
        assert min(sa.crop.shape[:2]) >= 40


def test_reference_crops_are_one_good_part_per_class(cfg: TwinConfig) -> None:
    try:
        refs = render_reference_crops(cfg)
    except Exception as exc:  # no OpenGL context on this machine
        if "OpenGL" in repr(exc) or "GL" in type(exc).__name__:
            pytest.skip(f"no OpenGL context: {exc}")
        raise
    assert list(refs) == [c.name for c in cfg.parts.classes]
    again = render_reference_crops(cfg)
    shipped = load_config().decision.reference_dir
    assert shipped is not None
    for name, crop in refs.items():
        assert crop.ndim == 3
        assert min(crop.shape[:2]) >= 40
        assert np.array_equal(crop, again[name])  # no randomisation: the same every time
        png = cv2.imdecode(np.frombuffer((shipped / f"{name}.png").read_bytes(), np.uint8), 1)
        assert png is not None
        assert png.shape == crop.shape  # the shipped reference is this render


def test_cli_eval_quality_replays_a_recording(cfg: TwinConfig, tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=answer("rework", 0.6))

    recording = tmp_path / "rec.jsonl"
    samples = _samples(cfg, 400, 3)
    names = [c.name for c in cfg.parts.classes]

    async def record() -> None:
        client = Thx02Client(BASE_URL, transport=transport(handler), sleep=FakeSleep())
        svc = DecisionService(
            DecisionConfig(mode="api", base_url=BASE_URL),
            client=client,
            recorder=Recorder(recording, run_id="t", seed=400),
            references=load_references(load_config().decision.reference_dir),  # as the CLI
        )
        try:
            await ask_all(svc, samples, names, deadline_s=30.0)
        finally:
            await svc.aclose()

    asyncio.run(record())
    out = tmp_path / "quality.json"
    args = ["eval", "quality", "--seed", "400", "--parts", "3", "--detector", "oracle"]
    res = CliRunner().invoke(app, [*args, "--replay", str(recording), "--out", str(out)])
    assert res.exit_code == 0, res.output
    result = json.loads(out.read_text(encoding="utf-8"))
    assert result["mode"] == "replay"
    assert result["references"] == sorted(names)  # a good part per class went with each crop
    assert result["answered"] == 3
    assert [row[1] for row in result["confusion"]["matrix"]] == [1, 1, 1]  # all said rework
    assert result["accuracy"] == pytest.approx(1 / 3, abs=1e-3)
    assert result["api_latency_ms"]["n"] == 3  # round trips from the recording
    assert "decision_latency_ms" in result  # includes the rate-limit wait
