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

The suction tool on the flange (steel flange, tool body, rubber bellows) is visual only: the cup
geom, the TCP site and the flange's mass properties are those of the plain tool it replaced.

The optional showcase dressing (``build_mjcf(..., showcase=True)``, for the viewer and the
video) adds visual-only geoms in ``SHOWCASE_GROUP``: stands under the robot, the belt and the
bins, the photo-eye bodies with their beams, the inspection camera on its mast, a tiled floor and
a sky. The inspection camera's renderer does not draw that group, so its images stay the same.
"""

import math
from dataclasses import dataclass

import mujoco
import numpy as np

from airc.twin.cell import CellGeometry
from airc.twin.config import PartClass, TwinConfig
from airc.twin.kinematics import JOINT_AXES

MM = 0.001
FLOOR_Z = -0.8  # the belt and the bins stand on frames; the floor is 0.8 m below their tops
SHOWCASE_GROUP = 2  # visual-only showcase dressing (stands, sensors, camera mast, floor tiles)
PART_GROUP = 3
DEFECT_GROUP = 5  # visual-only defect marks on the parts' top faces
LINK_DENSITY = 2700.0  # kg/m3 of the arm's links (aluminium)
CUP_LENGTH_M = 0.012  # the suction cup's height; its face is the TCP
CUP_MASS_KG = 0.05
PLAIN_TOOL_RADIUS_M = 0.025  # the former plain tool: a capsule from the flange to the cup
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


def _tool_inertial(d6: float, cup_r: float) -> str:
    """Mass properties of the flange body as the former plain tool had them (link6 frame).

    That tool was a capsule (radius 25 mm, link density) from the wrist centre to the cup plus
    the 50 g cup; the visible tool keeps its mass, centre of mass and inertia, so the servo
    dynamics stay as tuned (``config/twin.yaml``).
    """
    r, h = PLAIN_TOOL_RADIUS_M, d6 - CUP_LENGTH_M
    m_cyl = LINK_DENSITY * math.pi * r * r * h
    m_sph = LINK_DENSITY * 4.0 / 3.0 * math.pi * r**3
    m_cap = m_cyl + m_sph
    axial = m_cyl * r * r / 2 + m_sph * 2 * r * r / 5
    perp = m_cyl * (3 * r * r + h * h) / 12 + m_sph * (2 * r * r / 5 + h * h / 4 + 3 * h * r / 8)
    x_cap, x_cup = h / 2, d6 - CUP_LENGTH_M / 2
    mass = m_cap + CUP_MASS_KG
    com = (m_cap * x_cap + CUP_MASS_KG * x_cup) / mass
    axial += CUP_MASS_KG * cup_r * cup_r / 2
    perp += m_cap * (x_cap - com) ** 2
    perp += CUP_MASS_KG * ((3 * cup_r * cup_r + CUP_LENGTH_M**2) / 12 + (x_cup - com) ** 2)
    return (
        f'<inertial pos="{_f(com, 0, 0)}" mass="{mass:.6g}" diaginertia="{_f(axial, perp, perp)}"/>'
    )


def _tool(d6: float, cup_r: float) -> str:
    """Visible suction tool from the wrist to the cup (link6 frame, X = approach direction).

    An orange adapter, a steel flange plate, a thin steel tool body with a side vacuum port and
    black rubber bellows that end at the cup. Visual only: no collisions (classes ``link`` and
    ``tool``), and the body's mass comes from :func:`_tool_inertial`. The cup itself is the
    ``cup`` geom.
    """
    cup = d6 - CUP_LENGTH_M
    bellows = cup - 0.026
    out = [
        '<geom type="capsule" fromto="0 0 0 0.02 0 0" size="0.032" class="link"/>',
        '<geom type="cylinder" fromto="0.04 0 0 0.05 0 0" size="0.036" class="tool" '
        'material="tool_steel"/>',
        f'<geom type="cylinder" fromto="{_f(0.05, 0, 0, bellows, 0, 0)}" size="0.016" '
        f'class="tool" material="tool_steel"/>',
        f'<geom type="cylinder" fromto="{_f(bellows - 0.018, 0, 0.012, bellows - 0.018, 0, 0.03)}"'
        f' size="0.006" class="tool" material="tool_steel"/>',
    ]
    ring = (cup - bellows) / 4
    for k in range(4):  # bellows: wide and narrow rubber rings
        radius = cup_r * (0.95 if k % 2 == 0 else 0.7)
        x0 = bellows + k * ring
        out.append(
            f'<geom type="cylinder" fromto="{_f(x0, 0, 0, x0 + ring, 0, 0)}" '
            f'size="{radius:.6g}" class="tool" material="tool_rubber"/>'
        )
    return "\n                  ".join(out)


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
                  {_tool_inertial(d6, cup_r)}
                  {_tool(d6, cup_r)}
                  <geom name="cup" type="cylinder" fromto="{_f(d6 - CUP_LENGTH_M, 0, 0, d6, 0, 0)}"
                        size="{cup_r:.6g}" contype="4" conaffinity="2" rgba="0.1 0.1 0.1 1"
                        mass="{CUP_MASS_KG:g}"/>
                  <site name="tcp" pos="{_f(d6, 0, 0)}" size="0.005" group="4"/>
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


def _inspect_pose(geo: CellGeometry, cfg: TwinConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Target point on the belt at PE1, optical centre and view direction of ``cam_inspect``."""
    c = cfg.camera
    tilt = np.radians(c.tilt_deg)
    target = np.array([geo.belt_origin_x + geo.pe1_x, geo.belt_origin_y, geo.belt_surface_z]) * MM
    view = np.array([np.sin(tilt), 0.0, -np.cos(tilt)])  # down the belt and down
    return target, target - view * c.distance_mm * MM, view


def _cameras(geo: CellGeometry, cfg: TwinConfig) -> str:
    """``cam_inspect`` over photo-eye PE1 (tilted to look down the belt) and ``cam_showcase``."""
    c = cfg.camera
    tilt = np.radians(c.tilt_deg)
    target, pos, _ = _inspect_pose(geo, cfg)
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


ROBOT_BASE_BOTTOM_Z = -0.4  # the arm's base cylinder stands on a pedestal from the floor
RAIL_TOP_M = 0.008  # the belt's side rails stand this far above the belt surface


DRESS_MATERIALS = {  # name: rgba, specular, shininess
    "frame": ((0.30, 0.31, 0.33, 1.0), 0.3, 0.4),
    "steel": ((0.62, 0.64, 0.67, 1.0), 0.8, 0.8),
    "sensor": ((0.95, 0.72, 0.10, 1.0), 0.4, 0.5),
    "dark": ((0.10, 0.11, 0.12, 1.0), 0.5, 0.6),
    "reflector": ((0.80, 0.10, 0.10, 1.0), 0.6, 0.6),
}


def _showcase_assets() -> str:
    """Sky, floor tiles and the materials of the showcase dressing."""
    out = [
        '<texture name="dress_sky" type="skybox" builtin="gradient" rgb1="0.94 0.94 0.92" '
        'rgb2="0.70 0.71 0.70" width="512" height="512"/>',
        '<texture name="dress_tiles" type="2d" builtin="checker" rgb1="0.80 0.80 0.78" '
        'rgb2="0.80 0.80 0.78" mark="edge" markrgb="0.66 0.66 0.64" width="512" height="512"/>',
        '<material name="dress_floor" texture="dress_tiles" texrepeat="2 2" texuniform="true"/>',
        '<material name="dress_beam" rgba="1 0.1 0.1 0.7" emission="1"/>',
    ]
    out += [
        f'<material name="dress_{name}" rgba="{_f(*rgba)}" specular="{spec:g}" '
        f'shininess="{shine:g}"/>'
        for name, (rgba, spec, shine) in DRESS_MATERIALS.items()
    ]
    return "\n    ".join(out)


def _box(pos: tuple[float, ...], size: tuple[float, ...], material: str) -> str:
    return (
        f'<geom type="box" pos="{_f(*pos)}" size="{_f(*size)}" class="dress" '
        f'material="{material}"/>'
    )


def _rod(a: tuple[float, ...], b: tuple[float, ...], radius: float, material: str) -> str:
    return (
        f'<geom type="cylinder" fromto="{_f(*a, *b)}" size="{radius:.6g}" class="dress" '
        f'material="{material}"/>'
    )


def _belt_frame(geo: CellGeometry, cfg: TwinConfig) -> list[str]:
    """Side rails, end rollers and legs of the belt."""
    x0, length = geo.belt_origin_x * MM, cfg.belt.length_mm * MM
    y0, half_w = geo.belt_origin_y * MM, cfg.belt.width_mm * MM / 2
    top, thick = geo.belt_surface_z * MM, cfg.belt.thickness_mm * MM
    rail_bottom = top - thick - 0.016
    rail_half = (top + RAIL_TOP_M - rail_bottom) / 2
    out: list[str] = []
    for side in (-1, 1):
        y = y0 + side * (half_w + 0.008)
        out.append(
            _box(
                (x0 + length / 2, y, rail_bottom + rail_half),
                (length / 2 + 0.02, 0.008, rail_half),
                "dress_steel",
            )
        )
        for k in range(4):  # legs
            x = x0 + 0.06 + k * (length - 0.12) / 3
            out.append(
                _box(
                    (x, y, (FLOOR_Z + rail_bottom) / 2),
                    (0.02, 0.02, (rail_bottom - FLOOR_Z) / 2),
                    "dress_frame",
                )
            )
    for k in range(4):  # cross braces near the floor
        x = x0 + 0.06 + k * (length - 0.12) / 3
        out.append(_box((x, y0, FLOOR_Z + 0.15), (0.015, half_w, 0.015), "dress_frame"))
    for x in (x0, x0 + length):  # rollers at the ends of the belt
        out.append(
            _rod(
                (x, y0 - half_w, top - thick / 2),
                (x, y0 + half_w, top - thick / 2),
                thick / 2 + 0.003,
                "dress_steel",
            )
        )
    return out


def _bin_table(geo: CellGeometry, cfg: TwinConfig) -> list[str]:
    """A table under the six bins."""
    w, d, _ = (v * MM for v in cfg.bins.size_mm)
    t = cfg.bins.wall_mm * MM
    xs = [x * MM for x, _ in geo.bin_drop_xy]
    ys = [y * MM for _, y in geo.bin_drop_xy]
    x_lo, x_hi = min(xs) - w / 2 - t - 0.02, max(xs) + w / 2 + t + 0.02
    y_lo, y_hi = min(ys) - d / 2 - t - 0.02, max(ys) + d / 2 + t + 0.02
    top = -t
    out = [
        _box(
            ((x_lo + x_hi) / 2, (y_lo + y_hi) / 2, top - 0.015),
            ((x_hi - x_lo) / 2, (y_hi - y_lo) / 2, 0.015),
            "dress_frame",
        )
    ]
    leg_half = (top - 0.03 - FLOOR_Z) / 2
    for x in (x_lo + 0.03, (x_lo + x_hi) / 2, x_hi - 0.03):
        for y in (y_lo + 0.03, y_hi - 0.03):
            out.append(_box((x, y, FLOOR_Z + leg_half), (0.02, 0.02, leg_half), "dress_frame"))
    out.append(
        _box(
            ((x_lo + x_hi) / 2, (y_lo + y_hi) / 2, FLOOR_Z + 0.15),
            ((x_hi - x_lo) / 2 - 0.03, 0.015, 0.015),
            "dress_frame",
        )
    )
    return out


def _photo_eyes(geo: CellGeometry, cfg: TwinConfig) -> list[str]:
    """PE1 and PE2: a sensor on the outer side of the belt, a reflector opposite, the beam."""
    x0, y0 = geo.belt_origin_x * MM, geo.belt_origin_y * MM
    half_w = cfg.belt.width_mm * MM / 2
    z = (geo.belt_surface_z + cfg.photo_eye_height_mm) * MM
    rail_top = (geo.belt_surface_z * MM) + RAIL_TOP_M
    y_sensor, y_reflector = y0 - half_w - 0.02, y0 + half_w + 0.02  # the twin's beam: see Twin
    out: list[str] = []
    for pe_x in (geo.pe1_x, geo.pe2_x):
        x = x0 + pe_x * MM
        out += [
            _box((x, y_sensor - 0.016, z + 0.004), (0.014, 0.016, 0.026), "dress_sensor"),
            _box(
                (x, y_sensor - 0.016, (rail_top + z - 0.022) / 2),
                (0.01, 0.01, (z - 0.022 - rail_top) / 2 + 0.03),
                "dress_frame",
            ),
            _box((x, y_reflector + 0.004, z), (0.014, 0.004, 0.018), "dress_reflector"),
            _rod((x, y_sensor, z), (x, y_reflector, z), 0.0015, "dress_beam"),
        ]
    return out


def _camera_mast(geo: CellGeometry, cfg: TwinConfig) -> list[str]:
    """The inspection camera at the exact ``cam_inspect`` pose, on a mast beside the belt."""
    _, pos, view = _inspect_pose(geo, cfg)
    housing = pos - view * 0.07
    zaxis = _f(*view)
    y_mast = geo.belt_origin_y * MM + cfg.belt.width_mm * MM / 2 + 0.25
    arm_z = housing[2] + 0.06
    hx = float(housing[0])
    return [
        f'<geom type="box" pos="{_f(*housing)}" size="0.03 0.026 0.046" zaxis="{zaxis}" '
        f'class="dress" material="dress_dark"/>',
        f'<geom type="cylinder" pos="{_f(*(pos - view * 0.012))}" size="0.017 0.012" '
        f'zaxis="{zaxis}" class="dress" material="dress_dark"/>',
        _box(
            (hx, housing[1], (housing[2] + 0.02 + arm_z) / 2),
            (0.012, 0.012, (arm_z - housing[2] - 0.02) / 2 + 0.012),
            "dress_frame",
        ),
        _box(
            (hx, (housing[1] + y_mast) / 2, arm_z),
            (0.014, abs(y_mast - housing[1]) / 2 + 0.014, 0.014),
            "dress_frame",
        ),
        _rod((hx, y_mast, FLOOR_Z), (hx, y_mast, arm_z + 0.02), 0.02, "dress_frame"),
        _rod((hx, y_mast, FLOOR_Z), (hx, y_mast, FLOOR_Z + 0.02), 0.14, "dress_frame"),
    ]


def _showcase(geo: CellGeometry, cfg: TwinConfig) -> str:
    """Visual-only dressing for the viewer and the video (geom group ``SHOWCASE_GROUP``)."""
    out = [
        f'<geom type="plane" size="25 25 0.1" pos="{_f(0, 0, FLOOR_Z + 0.001)}" class="dress" '
        f'material="dress_floor"/>',
        _rod((0, 0, FLOOR_Z), (0, 0, ROBOT_BASE_BOTTOM_Z), 0.17, "dress_frame"),
        _rod((0, 0, FLOOR_Z), (0, 0, FLOOR_Z + 0.03), 0.28, "dress_frame"),
        _rod((0, 0, ROBOT_BASE_BOTTOM_Z - 0.02), (0, 0, ROBOT_BASE_BOTTOM_Z), 0.2, "dress_frame"),
        *_belt_frame(geo, cfg),
        *_bin_table(geo, cfg),
        *_photo_eyes(geo, cfg),
        *_camera_mast(geo, cfg),
    ]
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


def build_mjcf(geo: CellGeometry, cfg: TwinConfig, showcase: bool = False) -> str:
    """Return the cell as an MJCF document.

    Args:
        geo: Cell geometry (from the PLC sources).
        cfg: Twin configuration.
        showcase: Add the visual-only showcase dressing (geom group ``SHOWCASE_GROUP``, a sky).
            The model then keeps the plain model's extent and centre (``<statistic>``): they set
            every camera's clipping planes and the shadow map, so the inspection camera's
            images stay the same pixel for pixel.
    """
    s = cfg.servo
    statistic = ""
    if showcase:
        plain = mujoco.MjModel.from_xml_string(build_mjcf(geo, cfg)).stat
        centre = " ".join(repr(float(v)) for v in plain.center)
        statistic = f'<statistic extent="{float(plain.extent)!r}" center="{centre}"/>'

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
    <material name="tool_steel" rgba="0.62 0.64 0.67 1" specular="0.8" shininess="0.8"/>
    <material name="tool_rubber" rgba="0.08 0.08 0.09 1" specular="0.1" shininess="0.1"/>
    {_showcase_assets() if showcase else ""}
  </asset>
  <option timestep="{cfg.physics_timestep_s:g}" gravity="0 0 -9.81" integrator="implicitfast"/>
  {statistic}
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
    <default class="tool">
      <geom contype="0" conaffinity="0"/>
    </default>
    <default class="dress">
      <geom contype="0" conaffinity="0" group="{SHOWCASE_GROUP}"/>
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
    {_showcase(geo, cfg) if showcase else ""}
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
