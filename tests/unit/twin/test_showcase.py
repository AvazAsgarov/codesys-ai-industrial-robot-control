"""The visible suction tool and the showcase dressing are visual only."""

import mujoco
import numpy as np
import pytest

from airc.twin.config import TwinConfig
from airc.twin.scene import CUP_LENGTH_M, SHOWCASE_GROUP
from airc.twin.twin import PartSpec, Twin

HOME_RAD = np.radians([0.0, -30.0, 60.0, 0.0, 60.0, 0.0])

# the flange body as it was before the tool became visible: a plain capsule up to the cup
PLAIN_TOOL = """<mujoco><worldbody><body name="link6"><freejoint/>
  <geom type="capsule" fromto="0 0 0 {cup_start} 0 0" size="0.025" density="2700"/>
  <geom type="cylinder" fromto="{cup_start} 0 0 {d6} 0 0" size="{cup_r}" mass="0.05"/>
</body></worldbody></mujoco>"""


def _inertia_tensor(model: mujoco.MjModel, body: int) -> np.ndarray:
    rot = np.zeros(9)
    mujoco.mju_quat2Mat(rot, model.body_iquat[body])
    r = rot.reshape(3, 3)
    return r @ np.diag(model.body_inertia[body]) @ r.T


def _tool_geoms(model: mujoco.MjModel) -> list[int]:
    link6 = model.body("link6").id
    cup = model.geom("cup").id
    return [g for g in range(model.ngeom) if model.geom_bodyid[g] == link6 and g != cup]


def test_tcp_and_cup_are_unchanged() -> None:
    twin = Twin()
    m = twin.model
    d6 = twin.geo.robot_d6 * 0.001
    cup_r = twin.cfg.suction.cup_radius_mm * 0.001
    link6, tcp, cup = m.body("link6").id, m.site("tcp").id, m.geom("cup").id
    assert m.site_bodyid[tcp] == link6
    np.testing.assert_allclose(m.site_pos[tcp], [d6, 0.0, 0.0])
    np.testing.assert_allclose(m.site_quat[tcp], [1.0, 0.0, 0.0, 0.0])
    assert m.geom_bodyid[cup] == link6
    assert m.geom_type[cup] == mujoco.mjtGeom.mjGEOM_CYLINDER
    np.testing.assert_allclose(m.geom_size[cup, :2], [cup_r, CUP_LENGTH_M / 2])
    np.testing.assert_allclose(m.geom_pos[cup], [d6 - CUP_LENGTH_M / 2, 0.0, 0.0], atol=1e-12)
    assert (m.geom_contype[cup], m.geom_conaffinity[cup], m.geom_group[cup]) == (4, 2, 0)


def test_tool_keeps_the_mass_properties_of_the_plain_tool() -> None:
    twin = Twin()
    d6 = twin.geo.robot_d6 * 0.001
    plain = mujoco.MjModel.from_xml_string(
        PLAIN_TOOL.format(
            cup_start=d6 - CUP_LENGTH_M, d6=d6, cup_r=twin.cfg.suction.cup_radius_mm * 0.001
        )
    )
    ref, link6 = plain.body("link6").id, twin.model.body("link6").id
    assert twin.model.body_mass[link6] == pytest.approx(plain.body_mass[ref], rel=1e-5)
    np.testing.assert_allclose(twin.model.body_ipos[link6], plain.body_ipos[ref], atol=1e-6)
    np.testing.assert_allclose(
        _inertia_tensor(twin.model, link6), _inertia_tensor(plain, ref), rtol=1e-4, atol=1e-9
    )


def test_tool_is_visible_and_never_collides() -> None:
    twin = Twin(cfg=TwinConfig.load(parts="catalogue"))
    m = twin.model
    tool = _tool_geoms(m)
    assert len(tool) >= 5  # flange, body, port, bellows
    assert all(m.geom_contype[g] == 0 and m.geom_conaffinity[g] == 0 for g in tool)
    assert all(m.geom_group[g] == 0 and m.geom_rgba[g, 3] > 0 for g in tool)
    # a part pushed up into the tool touches the cup only
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=900.0))
    twin.set_joint_positions(HOME_RAD)
    twin.place_part_under_cup(pid, gap_mm=-20.0)
    mujoco.mj_forward(m, twin.data)
    n = twin.data.ncon
    touched = {int(g) for g in (*twin.data.contact.geom1[:n], *twin.data.contact.geom2[:n])}
    assert m.geom("cup").id in touched
    assert not touched & set(tool)


def test_suction_still_grips_at_the_cup_face() -> None:
    twin = Twin()
    pid = twin.spawn(PartSpec(cls=0, y_mm=0.0, theta_deg=0.0, x_mm=900.0))
    twin.step(HOME_RAD, 0.0, 0.0, False)
    twin.place_part_under_cup(pid, gap_mm=3.0)
    assert twin.step(twin.joint_positions_rad(), 0.0, 0.0, True).vacuum_ok


def test_showcase_dressing_is_visual_only() -> None:
    plain, dressed = Twin(), Twin(showcase=True)
    assert not (plain.model.geom_group == SHOWCASE_GROUP).any()
    extra = np.flatnonzero(dressed.model.geom_group == SHOWCASE_GROUP)
    assert len(extra) == dressed.model.ngeom - plain.model.ngeom > 20
    assert (dressed.model.geom_contype[extra] == 0).all()
    assert (dressed.model.geom_conaffinity[extra] == 0).all()
    assert (dressed.model.geom_bodyid[extra] == 0).all()  # static: no new bodies or joints
    assert (dressed.model.nbody, dressed.model.nq) == (plain.model.nbody, plain.model.nq)
    assert dressed.model.stat.extent == plain.model.stat.extent  # same clipping and shadows
    np.testing.assert_array_equal(dressed.model.stat.center, plain.model.stat.center)
    # the same run gives the same physics and sensors
    states = []
    for twin in (plain, dressed):
        twin.spawn(PartSpec(cls=1, y_mm=10.0, theta_deg=0.0, x_mm=250.0))
        sp = HOME_RAD.copy()
        trace = []
        for k in range(60):
            sp[0] = HOME_RAD[0] + 0.01 * k
            s = twin.step(sp, belt_pos_m=0.002 * k, belt_vel_m_s=0.1, vacuum_on=False)
            trace.append((s.pe1, s.pe2, s.vacuum_ok))
        states.append((twin.data.qpos.copy(), trace))
    np.testing.assert_array_equal(states[0][0], states[1][0])
    assert states[0][1] == states[1][1]
    assert any(pe1 for pe1, _, _ in states[0][1])  # the part passed PE1


@pytest.mark.render
def test_showcase_keeps_the_inspection_image() -> None:
    from airc.vision.render import FrameRenderer  # noqa: PLC0415 - OpenGL only here

    frames = []
    for showcase in (False, True):
        twin = Twin(cfg=TwinConfig.load(parts="catalogue"), showcase=showcase)
        twin.spawn(PartSpec(cls=0, y_mm=10.0, theta_deg=25.0, x_mm=twin.geo.pe1_x, quality="scrap"))
        twin.spawn(PartSpec(cls=1, y_mm=-60.0, theta_deg=0.0, x_mm=twin.geo.pe1_x - 170.0))
        twin.step(twin.joint_positions_rad(), 0.0, 0.0, False)
        try:
            renderer = FrameRenderer(twin.model, "cam_inspect", twin.cfg)
        except Exception as exc:  # no OpenGL context on this machine
            pytest.skip(f"no OpenGL context: {exc}")
        frames.append(renderer.render(twin.data))
        renderer.close()
    np.testing.assert_array_equal(frames[0].rgb, frames[1].rgb)
    np.testing.assert_array_equal(frames[0].bodies, frames[1].bodies)
