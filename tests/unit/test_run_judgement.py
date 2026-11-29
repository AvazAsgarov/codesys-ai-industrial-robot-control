"""Judging where a run put its parts: expected bin by type AND quality (spec 7.2)."""

import numpy as np
import pytest

from airc.bridge.client import BridgeClient
from airc.bridge.messages import Bin
from airc.bridge.tags import TagMap
from airc.runner import Runner, RunReport, expected_bin, judge_parts
from airc.twin.scenario import Scenario
from airc.twin.twin import PartQuality, PartSpec, PartTruth, Twin

BELT_TOP = 800.0
BELT_LENGTH = 2100.0
NO_SPAWN = Scenario.model_validate(
    {"name": "test", "seed": 1, "spawn": {"pitch_mm": 1e9, "jitter_mm": 0}}
)


def _part(
    cls: int, in_bin: int | None, quality: PartQuality = "ok", x: float = 500.0, z: float = 900.0
) -> PartTruth:
    return PartTruth(
        pid=1,
        cls=cls,
        x_mm=x,
        y_mm=0.0,
        z_mm=z,
        theta_deg=0.0,
        on_belt=False,
        held=False,
        in_bin=in_bin,
        quality=quality,
    )


@pytest.mark.parametrize(
    ("cls", "quality", "bin_"),
    [
        (0, "ok", Bin.TYPE_A),
        (1, "ok", Bin.TYPE_B),
        (2, "ok", Bin.TYPE_C),
        (1, "rework", Bin.REWORK),
        (2, "scrap", Bin.SCRAP),
    ],
)
def test_expected_bin(cls: int, quality: PartQuality, bin_: Bin) -> None:
    assert expected_bin(cls, quality) == bin_


def _judge(*parts: PartTruth) -> RunReport:
    report = RunReport()
    judge_parts(report, list(parts), BELT_TOP, BELT_LENGTH)
    return report


def test_defect_free_run_is_judged_as_before() -> None:
    report = _judge(_part(0, 0), _part(1, 2), _part(2, 5), _part(1, None, z=0.0))
    assert report.wrong_bin == 2  # a type bin of another class, and quarantine
    assert report.lost == 1
    assert report.quality_correct == 2  # ok parts in a type bin
    assert report.quality_wrong == 0


def test_defective_parts_are_judged_by_quality() -> None:
    report = _judge(
        _part(0, Bin.REWORK, "rework"),  # right
        _part(1, Bin.SCRAP, "scrap"),  # right
        _part(2, Bin.TYPE_C, "scrap"),  # defective in a type bin
        _part(0, Bin.SCRAP, "ok"),  # ok part scrapped
        _part(1, Bin.SCRAP, "rework"),  # wrong disposition
        _part(2, Bin.QUARANTINE, "rework"),  # not identified: no quality judgement
    )
    assert report.wrong_bin == 4
    assert report.quality_correct == 2
    assert report.quality_wrong == 3


def test_missed_part_ran_off_the_belt_end() -> None:
    report = _judge(_part(0, None, x=BELT_LENGTH + 50.0, z=0.0))
    assert (report.missed, report.lost, report.quality_correct, report.quality_wrong) == (
        1,
        0,
        0,
        0,
    )


def test_recycled_pool_parts_are_still_judged() -> None:
    # more parts into bins than the pool has bodies: the oldest bodies are recycled
    twin = Twin()
    n = twin.cfg.parts.pool_per_class + 2
    home = np.radians([0.0, -30.0, 60.0, 0.0, 60.0, 0.0])
    for k in range(n):  # two ok parts of class 0 per bin, Type A first (recycled first)
        twin.drop_into_bin(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0), bin_index=k // 2)
        for _ in range(50):
            twin.step(home, 0.0, 0.0, False)
    assert len(twin.parts()) == twin.cfg.parts.pool_per_class
    runner = Runner(BridgeClient("opc.tcp://127.0.0.1:1", TagMap.load()), twin, NO_SPAWN)
    report = runner._finish()  # pyright: ignore[reportPrivateUsage]
    assert sum(report.bin_counts) == n
    assert report.quality_correct + report.quality_wrong == n  # no Quarantine here
    assert (report.quality_correct, report.quality_wrong) == (6, 4)  # rework, scrap: wrong
    assert report.wrong_bin == n - 2  # all but the two in Type A
