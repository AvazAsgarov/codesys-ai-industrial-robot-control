"""MJCF of the cell, generated from the PLC geometry and ``config/twin.yaml``.

World frame = robot base frame of the PLC (Z up), in metres. The arm is a generic 6-axis arm with a
spherical wrist. At all joints zero the upper arm points up (+Z) and the forearm and tool point
forward (+X), as in CODESYS; the joint directions are those measured against CODESYS
(``airc.twin.kinematics.JOINT_AXES``).

Collision groups (contype/conaffinity bits): environment 1, parts 2, suction cup 4. The arm's links
are visual only; parts collide with the environment, each other and the cup.

Every part body also carries thin, visual-only defect marks on its top face (geom group
``DEFECT_GROUP``, no collisions, outside the parts' group so the suction ray and the photo-eyes
never see them): a small stain for ``rework`` and a charred burn over about half of the top for
``scrap``. They are built transparent; the twin shows the set that matches a spawned part's
quality. Parked part bodies (the pool not in use) are made transparent by the twin as well.
"""

from dataclasses import dataclass

import numpy as np

from airc.twin.cell import CellGeometry
from airc.twin.config import PartClass, TwinConfig
from airc.twin.kinematics import JOINT_AXES

MM = 0.001
FLOOR_Z = -0.8  # the belt and the bins stand on frames; the floor is 0.8 m below their tops
PART_GROUP = 3
DEFECT_GROUP = 5  # visual-only defect marks on the parts' top faces
DEFECT_KINDS = ("rework", "scrap")
MARK_HALF_THICK_M = 0.0003
MARK_LIFT_M = 0.0002  # lowest mark centre above the top face (pokes through an uneven scan)
LAYER_M = 0.0002  # a mark of a later layer lies this much higher (no z-fighting)
ROUND_ASPECT = 0.05  # a mesh whose top-view sides differ less than this is treated as round
BROWN = (0.28, 0.16, 0.07)
DARK_BROWN = (0.16, 0.09, 0.05)
CHAR = (0.04, 0.03, 0.03)


@dataclass(frozen=True)
class DefectMark:
    """One flat blot (thin ellipsoid) on a part's top face.

    ``x``/``y`` (centre) and ``a``/``b`` (semi-axes) are fractions of the top's half extents
    along the part's x and y; ``yaw_deg`` turns the blot; a higher ``layer`` lies on top.
    """

    kind: str  # rework | scrap
    x: float
    y: float
    a: float
    b: float
    yaw_deg: float
    rgb: tuple[float, float, float]
    layer: int = 0


# rework: a small stain; scrap: a charred burn with a scorched rim over about half of the top,
# off centre. Every blot stays within 85 % of a round top's radius. Thin dark lines (scratches)
# were tried and dropped: they made YOLOE lose or confuse the jar and the can.
DEFECT_MARKS = (
    DefectMark("rework", -0.30, 0.30, 0.24, 0.16, 25.0, DARK_BROWN),
    DefectMark("rework", -0.18, 0.40, 0.10, 0.08, 0.0, DARK_BROWN),
    DefectMark("scrap", 0.2, 0.0, 0.637, 0.54, 15.0, BROWN),
    DefectMark("scrap", 0.388, 0.225, 0.315, 0.24, -30.0, BROWN),
    DefectMark("scrap", -0.025, -0.188, 0.33, 0.255, 50.0, BROWN),
    DefectMark("scrap", -0.138, 0.262, 0.15, 0.105, 30.0, BROWN),
    DefectMark("scrap", 0.575, -0.075, 0.135, 0.195, 10.0, BROWN),
    DefectMark("scrap", 0.215, 0.0, 0.54, 0.435, 20.0, CHAR, 1),
    DefectMark("scrap", 0.365, 0.203, 0.255, 0.195, -35.0, CHAR, 1),
    DefectMark("scrap", -0.003, -0.165, 0.27, 0.21, 55.0, CHAR, 1),
    DefectMark("scrap", 0.44, -0.203, 0.165, 0.135, 0.0, CHAR, 1),
    DefectMark("scrap", -0.1, 0.225, 0.105, 0.075, 30.0, CHAR, 1),
)


@dataclass(frozen=True)
class PartSlot:
    """A pre-built part body in the model (parked until spawned)."""

    body: str
    weld: str
    cls: int
    park_xyz: tuple[float, float, float]


def part_slots(cfg: TwinConfig) -> list[PartSlot]:
    """All part bodies of the pool, in model order."""
    slots: list[PartSlot] = []
    for cls, part in enumerate(cfg.parts.classes):
        for k in range(cfg.parts.pool_per_class):
            park = (3.0 + 0.15 * k, 3.0 + 0.3 * cls, FLOOR_Z + part.height_mm * MM / 2)
            slots.append(PartSlot(f"part_{cls}_{k}", f"suck_{cls}_{k}", cls, park))
    return slots


def _f(*values: float) -> str:
    return " ".join(f"{v:.6g}" for v in values)


def _robot(geo: CellGeometry, cfg: TwinConfig) -> str:
    a1, d1, a2 = geo.robot_a1 * MM, geo.robot_d1 * MM, geo.robot_a2 * MM
    a3, d3, d4, d6 = geo.robot_a3 * MM, geo.robot_d3 * MM, geo.robot_d4 * MM, geo.robot_d6 * MM
    cup_r = cfg.suction.cup_radius_mm * MM
    s = cfg.servo

    def joint(i: int) -> str:
        axis = " ".join(str(v) for v in JOINT_AXES[i])
        lo, hi = s.range_deg[i]
        return (
            f'<joint name="j{i + 1}" axis="{axis}" range="{_f(lo, hi)}" limited="true" '
            f'damping="{s.friction[i]:g}" armature="{s.armature[i]:g}"/>'
        )

    return f"""
    <body name="base">
      <geom type="cylinder" size="0.15 0.2" pos="0 0 -0.2" class="link"/>
      <body name="link1" gravcomp="1">
        {joint(0)}
        <geom type="capsule" fromto="{_f(0, 0, 0.05, 0, 0, d1)}" size="0.08" class="link"/>
        <geom type="capsule" fromto="{_f(0, 0, d1, a1, 0, d1)}" size="0.07" class="link"/>
        <body name="link2" pos="{_f(a1, 0, d1)}" gravcomp="1">
          {joint(1)}
          <geom type="capsule" fromto="{_f(0, 0, 0, 0, 0, a2)}" size="0.06" class="link"/>
          <body name="link3" pos="{_f(0, 0, a2)}" gravcomp="1">
            {joint(2)}
            <geom type="capsule" fromto="{_f(0, 0, 0, 0, 0, a3)}" size="0.055" class="link"/>
            <body name="link4" pos="{_f(0, d3, a3)}" gravcomp="1">
              {joint(3)}
              <geom type="capsule" fromto="{_f(0, 0, 0, d4, 0, 0)}" size="0.045" class="link"/>
              <body name="link5" pos="{_f(d4, 0, 0)}" gravcomp="1">
                {joint(4)}
                <geom type="sphere" size="0.045" class="link"/>
                <body name="link6" gravcomp="1">
                  {joint(5)}
                  <geom type="capsule" fromto="{_f(0, 0, 0, d6 - 0.012, 0, 0)}" size="0.025"
                        class="link"/>
                  <geom name="cup" type="cylinder" fromto="{_f(d6 - 0.012, 0, 0, d6, 0, 0)}"
                        size="{cup_r:.6g}" contype="4" conaffinity="2" rgba="0.1 0.1 0.1 1"
                        mass="0.05"/>
                  <site name="tcp" pos="{_f(d6, 0, 0)}" size="0.005"/>
                </body>
              </body>
            </body>
          </body>
        </body>
      </body>
    </body>"""


def _belt(geo: CellGeometry, cfg: TwinConfig) -> str:
    length, width, thick = (
        cfg.belt.length_mm * MM,
        cfg.belt.width_mm * MM,
        cfg.belt.thickness_mm * MM,
    )
    cx = geo.belt_origin_x * MM + length / 2
    cy = geo.belt_origin_y * MM
    top = geo.belt_surface_z * MM
    return (
        f'<geom name="belt" type="box" size="{_f(length / 2, width / 2, thick / 2)}" '
        f'pos="{_f(cx, cy, top - thick / 2)}" class="env" rgba="0.2 0.2 0.22 1"/>'
    )


CALIB_SQUARES = (10, 7)  # checkerboard squares: 9 x 6 inner corners
CALIB_SQUARE_M = 0.025
CALIB_TEXREPEAT = (CALIB_SQUARES[0] / 2, CALIB_SQUARES[1] / 2)  # the built-in checker is 2 x 2
CALIB_TOP_M = 0.003  # board surface above the body origin
CALIB_PARK = (0.0, 0.0, -5.0)  # out of every camera's view


def _calibration_board() -> str:
    """Checkerboard on a white backing, moved by a mocap body; no collisions (geom group 4)."""
    sx, sy = (n * CALIB_SQUARE_M / 2 for n in CALIB_SQUARES)
    return (
        f'<body name="calib_board" mocap="true" pos="{_f(*CALIB_PARK)}">'
        f'<geom type="box" size="{_f(sx + 0.025, sy + 0.025, 0.001)}" rgba="1 1 1 1" '
        f'contype="0" conaffinity="0" group="4"/>'
        f'<geom type="box" size="{_f(sx, sy, 0.0015)}" pos="0 0 0.0015" '
        f'material="calib_checker" contype="0" conaffinity="0" group="4"/></body>'
    )


def _cameras(geo: CellGeometry, cfg: TwinConfig) -> str:
    """``cam_inspect`` over photo-eye PE1 (tilted to look down the belt) and ``cam_showcase``."""
    c = cfg.camera
    tilt = np.radians(c.tilt_deg)
    target = np.array([geo.belt_origin_x + geo.pe1_x, geo.belt_origin_y, geo.belt_surface_z]) * MM
    view = np.array([np.sin(tilt), 0.0, -np.cos(tilt)])  # down the belt and down
    pos = target - view * c.distance_mm * MM
    right = np.array([np.cos(tilt), 0.0, np.sin(tilt)])  # image right: belt +X
    up = np.array([0.0, 1.0, 0.0])  # image up: belt +Y
    showcase = target + np.array([0.9, -1.6, 1.1])
    return (
        f'<camera name="cam_inspect" pos="{_f(*pos)}" xyaxes="{_f(*right, *up)}" '
        f'fovy="{c.fovy_deg:g}"/>\n    '
        f'<camera name="cam_showcase" pos="{_f(*showcase)}" mode="targetbody" '
        f'target="link1" fovy="50"/>'
    )


def _bins(geo: CellGeometry, cfg: TwinConfig) -> str:
    w, d, h = (v * MM for v in cfg.bins.size_mm)
    t = cfg.bins.wall_mm * MM
    out: list[str] = []
    for i, (x_mm, y_mm) in enumerate(geo.bin_drop_xy):
        x, y = x_mm * MM, y_mm * MM
        walls = [
            (x, y, -t / 2, w / 2 + t, d / 2 + t, t / 2),  # bottom, top surface at z = 0
            (x - w / 2 - t / 2, y, h / 2, t / 2, d / 2 + t, h / 2),
            (x + w / 2 + t / 2, y, h / 2, t / 2, d / 2 + t, h / 2),
            (x, y - d / 2 - t / 2, h / 2, w / 2, t / 2, h / 2),
            (x, y + d / 2 + t / 2, h / 2, w / 2, t / 2, h / 2),
        ]
        for k, (px, py, pz, sx, sy, sz) in enumerate(walls):
            out.append(
                f'<geom name="bin{i}_{k}" type="box" size="{_f(sx, sy, sz)}" '
                f'pos="{_f(px, py, pz)}" class="env" rgba="0.55 0.55 0.58 1"/>'
            )
    return "\n    ".join(out)


def _part_assets(cfg: TwinConfig) -> str:
    """Meshes, textures and materials of the scanned part classes."""
    out: list[str] = []
    for cls, part in enumerate(cfg.parts.classes):
        if part.shape == "mesh":
            out.append(f'<mesh name="part_mesh_{cls}" file="{part.mesh_file}"/>')
            out.append(f'<texture name="part_tex_{cls}" type="2d" file="{part.texture_file}"/>')
            out.append(f'<material name="part_mat_{cls}" texture="part_tex_{cls}"/>')
    return "\n    ".join(out)


def _part_geom(cls: int, part: PartClass, friction: float) -> str:
    common = (
        f'contype="2" conaffinity="7" group="{PART_GROUP}" friction="{friction:g} 0.005 0.0001"'
    )
    if part.shape == "mesh":  # collides as the convex hull of the scan
        return f'<geom type="mesh" mesh="part_mesh_{cls}" material="part_mat_{cls}" {common}/>'
    common += f' rgba="{_f(*part.rgba)}"'
    if part.shape == "box":
        sx, sy, sz = (v * MM / 2 for v in part.size_mm)
        return f'<geom type="box" size="{_f(sx, sy, sz)}" {common}/>'
    radius, height = part.size_mm[0] * MM / 2, part.size_mm[1] * MM / 2
    return f'<geom type="cylinder" size="{_f(radius, height)}" {common}/>'


def _top_half_extents(part: PartClass) -> tuple[float, float]:
    """Half extents (m) of a part's top face; a round top gets its radius twice."""
    sx, sy = part.size_mm[0] * MM / 2, part.size_mm[1] * MM / 2
    if part.shape == "cylinder":
        return sx, sx
    if part.shape == "mesh" and abs(sx - sy) <= ROUND_ASPECT * max(sx, sy):
        r = min(sx, sy)
        return r, r
    return sx, sy


def _defect_marks(body: str, part: PartClass) -> str:
    """The transparent rework and scrap marks of one part body, on its top face (body frame).

    Geoms are named ``<body>_<kind>_<n>``; the twin shows a kind by making its marks opaque.
    """
    hx, hy = _top_half_extents(part)
    top = (part.grip_height_mm - part.height_mm / 2) * MM + MARK_LIFT_M
    count: dict[str, int] = dict.fromkeys(DEFECT_KINDS, 0)
    out: list[str] = []
    for mark in DEFECT_MARKS:
        size = (mark.a * hx, mark.b * hy, MARK_HALF_THICK_M)
        pos = (mark.x * hx, mark.y * hy, top + mark.layer * LAYER_M)
        out.append(
            f'<geom name="{body}_{mark.kind}_{count[mark.kind]}" type="ellipsoid" '
            f'size="{_f(*size)}" pos="{_f(*pos)}" euler="0 0 {mark.yaw_deg:g}" '
            f'rgba="{_f(*mark.rgb)} 0" contype="0" conaffinity="0" group="{DEFECT_GROUP}"/>'
        )
        count[mark.kind] += 1
    return "".join(out)


def _parts(cfg: TwinConfig) -> tuple[str, str]:
    bodies: list[str] = []
    welds: list[str] = []
    for slot in part_slots(cfg):
        part = cfg.parts.classes[slot.cls]
        bodies.append(
            f'<body name="{slot.body}" pos="{_f(*slot.park_xyz)}"><freejoint/>'
            f"{_part_geom(slot.cls, part, cfg.parts.friction)}"
            f"{_defect_marks(slot.body, part)}"
            f'<inertial pos="0 0 0" mass="{cfg.parts.mass_kg:g}" '
            f'diaginertia="{_f(1e-4, 1e-4, 1e-4)}"/></body>'
        )
        welds.append(f'<weld name="{slot.weld}" body1="link6" body2="{slot.body}" active="false"/>')
    return "\n    ".join(bodies), "\n    ".join(welds)


def build_mjcf(geo: CellGeometry, cfg: TwinConfig) -> str:
    """Return the cell as an MJCF document."""
    s = cfg.servo
    actuators = "\n    ".join(
        f'<position name="a{i + 1}" joint="j{i + 1}" kp="{s.kp[i]:g}" kv="{s.kv[i]:g}" '
        f'forcelimited="true" '
        f'forcerange="{_f(-s.torque_limit[i], s.torque_limit[i])}" '
        f'ctrllimited="false"/>'
        for i in range(6)
    )
    part_bodies, welds = _parts(cfg)
    return f"""<mujoco model="sorting_cell">
  <compiler angle="degree" autolimits="true"/>
  <asset>
    {_part_assets(cfg)}
    <texture name="calib_checker" type="2d" builtin="checker" rgb1="0 0 0" rgb2="1 1 1"
             width="512" height="512"/>
    <material name="calib_checker" texture="calib_checker" texrepeat="{_f(*CALIB_TEXREPEAT)}"/>
  </asset>
  <option timestep="{cfg.physics_timestep_s:g}" gravity="0 0 -9.81" integrator="implicitfast"/>
  <visual>
    <global offwidth="1920" offheight="1080"/>
  </visual>
  <default>
    <default class="link">
      <geom contype="0" conaffinity="0" rgba="0.92 0.55 0.1 1" density="2700"/>
    </default>
    <default class="env">
      <geom contype="1" conaffinity="2" friction="0.8 0.005 0.0001"/>
    </default>
  </default>
  <worldbody>
    <light pos="0 0 3" dir="0 0 -1" directional="true"/>
    <geom name="floor" type="plane" size="6 6 0.1" pos="{_f(0, 0, FLOOR_Z)}" class="env"
          rgba="0.75 0.75 0.75 1"/>
    {_belt(geo, cfg)}
    {_cameras(geo, cfg)}
    {_calibration_board()}
    {_bins(geo, cfg)}
    {_robot(geo, cfg)}
    {part_bodies}
  </worldbody>
  <equality>
    {welds}
  </equality>
  <actuator>
    {actuators}
  </actuator>
</mujoco>
"""
