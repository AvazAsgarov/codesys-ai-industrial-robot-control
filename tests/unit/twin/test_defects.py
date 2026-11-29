"""Defective parts in the twin: quality ground truth and visible defect marks (headless)."""

import numpy as np
import pytest

from airc.twin.config import TwinConfig
from airc.twin.scene import PART_GROUP
from airc.twin.twin import PartQuality, PartSpec, Twin

HOME_RAD = np.radians([0.0, -30.0, 60.0, 0.0, 60.0, 0.0])


def _marks(twin: Twin, pid: int, kind: str) -> list[int]:
    """Geom ids of the part's ``kind`` marks (rework or scrap)."""
    body = twin.part_body_id(pid)
    prefix = f"{twin.model.body(body).name}_{kind}_"
    return [
        g
        for g in range(twin.model.ngeom)
        if int(twin.model.geom_bodyid[g]) == body and twin.model.geom(g).name.startswith(prefix)
    ]


def _shown(twin: Twin, geoms: list[int]) -> list[bool]:
    return [bool(twin.model.geom_rgba[g, 3] > 0) for g in geoms]


def test_parts_are_ok_by_default() -> None:
    twin = Twin()
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=200.0))
    assert PartSpec(cls=0, y_mm=0.0, theta_deg=0.0).quality == "ok"
    assert twin.part(pid).quality == "ok"
    assert not any(_shown(twin, _marks(twin, pid, "rework")))
    assert not any(_shown(twin, _marks(twin, pid, "scrap")))


@pytest.mark.parametrize("parts", ["placeholder", "catalogue"])
@pytest.mark.parametrize("cls", [0, 1, 2])
def test_defect_marks_follow_the_quality(parts: str, cls: int) -> None:
    twin = Twin(cfg=TwinConfig.load(parts="catalogue" if parts == "catalogue" else "placeholder"))
    rework = twin.spawn(PartSpec(cls=cls, y_mm=-60.0, theta_deg=0.0, x_mm=200.0, quality="rework"))
    scrap = twin.spawn(PartSpec(cls=cls, y_mm=60.0, theta_deg=0.0, x_mm=400.0, quality="scrap"))
    assert twin.part(rework).quality == "rework"
    assert twin.part(scrap).quality == "scrap"
    assert _marks(twin, rework, "rework")
    assert all(_shown(twin, _marks(twin, rework, "rework")))
    assert not any(_shown(twin, _marks(twin, rework, "scrap")))
    assert all(_shown(twin, _marks(twin, scrap, "scrap")))
    assert not any(_shown(twin, _marks(twin, scrap, "rework")))


def test_marks_are_visual_only() -> None:
    twin = Twin()
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=200.0, quality="scrap"))
    for g in _marks(twin, pid, "scrap") + _marks(twin, pid, "rework"):
        assert twin.model.geom_contype[g] == 0
        assert twin.model.geom_conaffinity[g] == 0
        assert twin.model.geom_group[g] != PART_GROUP  # suction ray and photo-eyes ignore them


def test_marks_lie_on_the_top_face() -> None:
    twin = Twin()
    part = twin.cfg.parts.classes[0]
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=200.0, quality="scrap"))
    top = (part.grip_height_mm - part.height_mm / 2) * 1e-3
    for g in _marks(twin, pid, "scrap"):
        z = float(twin.model.geom_pos[g, 2])
        assert top - 0.001 <= z <= top + 0.002


def test_a_recycled_body_loses_its_old_marks() -> None:
    twin = Twin()
    pids = [
        twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=100.0 + 80 * k, quality="scrap"))
        for k in range(twin.cfg.parts.pool_per_class)
    ]
    body = twin.part_body_id(pids[0])
    twin.remove_part(pids[0])
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=900.0))
    assert twin.part_body_id(pid) == body
    assert twin.part(pid).quality == "ok"
    assert not any(_shown(twin, _marks(twin, pid, "scrap")))


def test_quality_of_a_part_dropped_into_a_bin() -> None:
    twin = Twin()
    pid = twin.drop_into_bin(PartSpec(cls=1, y_mm=0.0, theta_deg=0.0, quality="rework"), 3)
    for _ in range(50):
        twin.step(HOME_RAD, 0.0, 0.0, False)
    truth = twin.part(pid)
    assert (truth.quality, truth.in_bin) == ("rework", 3)


def test_marks_do_not_change_the_grip() -> None:
    cases: list[tuple[Twin, PartQuality]] = [(Twin(), "ok"), (Twin(), "scrap")]
    for twin, quality in cases:
        twin.set_joint_positions(HOME_RAD)
        pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=200.0, quality=quality))
        twin.place_part_under_cup(pid, gap_mm=3.0)
        twin.step(HOME_RAD, 0.0, 0.0, vacuum_on=True)
        assert twin.part(pid).held


def _part_alpha(twin: Twin, body: int) -> list[float]:
    return [
        float(twin.model.geom_rgba[g, 3])
        for g in range(twin.model.ngeom)
        if int(twin.model.geom_bodyid[g]) == body and twin.model.geom_group[g] == PART_GROUP
    ]


def test_parked_parts_are_transparent_and_spawned_ones_opaque() -> None:
    twin = Twin()
    parked = twin.model.body("part_0_0").id
    assert _part_alpha(twin, parked) == [0.0]
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=200.0))
    body = twin.part_body_id(pid)
    assert _part_alpha(twin, body) == [1.0]
    twin.remove_part(pid)
    assert _part_alpha(twin, body) == [0.0]
