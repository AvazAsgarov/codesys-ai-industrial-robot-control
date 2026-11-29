"""Parked parts (the pool not on the belt) are invisible; spawned and lost parts are seen."""

import numpy as np
import pytest

from airc.twin.config import TwinConfig
from airc.twin.twin import PartSpec, Twin
from airc.vision.render import FrameRenderer

pytestmark = pytest.mark.render


@pytest.fixture(scope="module")
def setup() -> tuple[Twin, FrameRenderer]:
    twin = Twin(cfg=TwinConfig.load(parts="catalogue"))
    try:
        renderer = FrameRenderer(twin.model, "cam_showcase")
    except Exception as exc:  # no OpenGL context on this machine (e.g. a headless CI runner)
        pytest.skip(f"no OpenGL context: {exc}")
    return twin, renderer


def _seen_bodies(twin: Twin, renderer: FrameRenderer) -> set[int]:
    return {int(b) for b in np.unique(renderer.render(twin.data).bodies)}


def _part_bodies(twin: Twin) -> set[int]:
    return {twin.model.body(f"part_{c}_{k}").id for c in range(3) for k in range(8)}


def test_parked_parts_are_not_in_the_showcase_view(setup: tuple[Twin, FrameRenderer]) -> None:
    twin, renderer = setup
    assert not _seen_bodies(twin, renderer) & _part_bodies(twin)


def test_spawned_part_is_seen_and_hidden_again_when_parked(
    setup: tuple[Twin, FrameRenderer],
) -> None:
    twin, renderer = setup
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=twin.geo.pe1_x))
    body = twin.part_body_id(pid)
    twin.step(twin.joint_positions_rad(), 0.0, 0.0, False)
    assert _seen_bodies(twin, renderer) & _part_bodies(twin) == {body}
    twin.remove_part(pid)
    assert not _seen_bodies(twin, renderer) & _part_bodies(twin)
