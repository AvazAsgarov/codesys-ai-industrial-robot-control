"""Shared helpers for the deck renders and videos of the MuJoCo twin (offline, no PLC).

The twin is built with its showcase dressing (``Twin(showcase=True)``: stands, photo-eyes, the
camera mast, floor tiles, sky) and the visible suction tool. For the deck only, the MJCF is then
post-processed in this process: three studio lights instead of the twin's single top light, a
softer headlight, bigger shadow maps, and specular materials on the robot, belt and bins (their
colours stay the twin's). Nothing in the repository changes.

Run from the repository: ``python tools/uv_run.py --group vision python <this folder>/<script>``.
"""

import json
import os
import re
import sys
from collections.abc import Callable
from pathlib import Path

import cv2
import mujoco
import numpy as np

import airc.twin.twin as twin_mod
from airc.twin.config import TwinConfig
from airc.twin.scene import DEFECT_GROUP, MM, PART_GROUP, SHOWCASE_GROUP, build_mjcf
from airc.twin.twin import PartSpec, Twin

DECK = Path(__file__).resolve().parents[2]  # presentation/
RENDERS = DECK / "assets" / "renders"
VIDEO = DECK / "assets" / "video"
W, H = 1920, 1080
SS = 2  # supersampling factor of the stills (rendered at 2x, downscaled with area averaging)
HOME = np.radians([0.0, -30.0, 60.0, 0.0, 60.0, 0.0])
BOX, JAR, CAN = 0, 1, 2
BIN_NAMES = ("Type A", "Type B", "Type C", "Rework", "Scrap", "Quarantine")

CELL_CENTRE = np.array([-0.45, -0.05, 0.0])
# Floor tiles and sky of the deck renders (the twin's own showcase floor is "white"): albedos;
# the lit floor renders about 10 % brighter. Chosen with DECK_FLOOR (environment) or FLOOR.
FLOORS = {
    "white": None,
    "a": {"tile": (0.60, 0.59, 0.556), "line": (0.52, 0.51, 0.48), "sky_top": (0.85, 0.84, 0.81), "sky_bottom": (0.72, 0.71, 0.68)},
    "b": {"tile": (0.39, 0.388, 0.375), "line": (0.33, 0.328, 0.317), "sky_top": (0.72, 0.715, 0.70), "sky_bottom": (0.52, 0.515, 0.50)},
    "c": {"tile": (0.56, 0.585, 0.61), "line": (0.48, 0.505, 0.53), "sky_top": (0.88, 0.91, 0.94), "sky_bottom": (0.68, 0.72, 0.76)},
}
FLOOR = "a"  # warm concrete, chosen for the deck (2026-11-30)
LIGHTS = (
    # key: warm, from the front left and high, with shadows. A directional light's shadow map
    # is centred on the line through its pos: that line passes through CELL_CENTRE
    '<light name="key" pos="-1.73 -2.53 2.88" dir="0.32 0.62 -0.72" directional="true" '
    'castshadow="true" diffuse="0.72 0.69 0.64" specular="0.35 0.35 0.33"/>\n    '
    # fill: cool, from the front right, no shadows
    '<light name="fill" pos="2 -2 2" dir="-0.55 0.45 -0.5" directional="true" '
    'castshadow="false" diffuse="0.26 0.28 0.31" specular="0 0 0"/>\n    '
    # rim: from behind the bins, separates the arm from the background
    '<light name="rim" pos="0.4 3 2.5" dir="-0.1 -0.8 -0.5" directional="true" '
    'castshadow="false" diffuse="0.30 0.30 0.30" specular="0.45 0.45 0.45"/>'
)


def beautify(
    xml: str,
    width: int = W * SS,
    height: int = H * SS,
    samples: int = 4,
    extent: float = 3.2,
    centre: tuple[float, float, float] = (-0.45, 0.0, 0.0),
) -> str:
    """Deck lighting and materials on a copy of the twin's MJCF (visual changes only)."""
    xml = xml.replace(
        '<global offwidth="1920" offheight="1080"/>',
        f'<global offwidth="{width}" offheight="{height}"/>\n'
        f'    <quality shadowsize="8192" offsamples="{samples}" numslices="72" numstacks="36"/>\n'
        '    <headlight ambient="0.30 0.30 0.30" diffuse="0.12 0.12 0.12" specular="0 0 0"/>\n'
        '    <map znear="0.004" zfar="100" shadowclip="1.5"/>',
    )
    # the showcase model pins the plain model's statistic (with the parked part pool): a
    # tighter one around the cell gives sharper shadows here
    stat = f'<statistic extent="{extent:g}" center="{centre[0]:g} {centre[1]:g} {centre[2]:g}"/>'
    if "<statistic " in xml:
        xml = re.sub(r"<statistic [^>]*/>", stat, xml)
    else:
        xml = xml.replace("<visual>", stat + "\n  <visual>", 1)
    fl = FLOORS[os.environ.get("DECK_FLOOR", FLOOR)]
    if fl is not None and "dress_tiles" in xml:

        def rgb(v: tuple[float, float, float]) -> str:
            return f"{v[0]:.3f} {v[1]:.3f} {v[2]:.3f}"

        xml = re.sub(r'(<texture name="dress_sky"[^>]*?)rgb1="[^"]*" rgb2="[^"]*"',
                     rf'\1rgb1="{rgb(fl["sky_top"])}" rgb2="{rgb(fl["sky_bottom"])}"', xml)
        xml = re.sub(r'(<texture name="dress_tiles"[^>]*?)rgb1="[^"]*" rgb2="[^"]*" mark="edge" markrgb="[^"]*"',
                     rf'\1rgb1="{rgb(fl["tile"])}" rgb2="{rgb(fl["tile"])}" mark="edge" markrgb="{rgb(fl["line"])}"', xml)
    # a far horizon: the tiled floor reaches 150 m (the wide shots show no sky band)
    xml = xml.replace('<geom type="plane" size="25 25 0.1"', '<geom type="plane" size="150 150 0.1"')
    if 'material="dress_floor"' in xml:  # the tiled floor lies 1 mm above the plain one: no
        # z-fighting far away (visual only; the plain floor still collides)
        xml, n_floor = re.subn(r'(<geom name="floor"[^>]*?pos=")0 0 -0\.8"', r'\g<1>0 0 -0.85"', xml)
        assert n_floor == 1, "the twin's floor changed"
    n_light = xml.count('<light pos="0 0 3" dir="0 0 -1" directional="true"/>')
    assert n_light == 1, "the twin's light changed"
    xml = xml.replace('<light pos="0 0 3" dir="0 0 -1" directional="true"/>', LIGHTS)
    xml = xml.replace(
        "</asset>",
        '  <material name="b_robot" specular="0.55" shininess="0.65" reflectance="0"/>\n'
        '    <material name="b_belt" specular="0.15" shininess="0.2"/>\n'
        '    <material name="b_bin" specular="0.35" shininess="0.45"/>\n'
        "  </asset>",
    )
    xml = xml.replace(
        'rgba="0.92 0.55 0.1 1" density="2700"/>',
        'rgba="0.92 0.55 0.1 1" density="2700" material="b_robot"/>',
    )
    xml = re.sub(r'(<geom name="belt"[^>]*?)(/>)', r'\1 material="b_belt"\2', xml)
    return re.sub(r'(<geom name="bin\d_\d"[^>]*?)(/>)', r'\1 material="b_bin"\2', xml)


def make_twin(
    beauty: bool = True, dressed: bool = True, parts: str = "catalogue", **kw: object
) -> Twin:
    """A twin with the scanned parts, dressed for the deck (``beauty=False``: as the twin is)."""

    def build(geo: object, cfg: object, showcase: bool = False) -> str:
        xml = build_mjcf(geo, cfg, showcase=dressed)  # type: ignore[arg-type]
        return beautify(xml, **kw) if beauty else xml  # type: ignore[arg-type]

    twin_mod.build_mjcf = build  # type: ignore[assignment]
    try:
        return Twin(cfg=TwinConfig.load(parts=parts))  # type: ignore[arg-type]
    finally:
        twin_mod.build_mjcf = build_mjcf


# --- kinematics --------------------------------------------------------------------------------
DOWN = np.array([0.0, 0.0, -1.0])


def _ik_once(twin: Twin, target: np.ndarray, seed: np.ndarray, iters: int = 300) -> np.ndarray:
    """Joint angles with the cup face (TCP) at ``target`` (world, m), the tool pointing down."""
    m, d = twin.model, twin.data
    q = seed.astype(np.float64).copy()
    site = m.site("tcp").id
    lo = np.radians([r[0] for r in twin.cfg.servo.range_deg])
    hi = np.radians([r[1] for r in twin.cfg.servo.range_deg])
    dadr = twin._dadr
    jacp, jacr = np.zeros((3, m.nv)), np.zeros((3, m.nv))
    for _ in range(iters):
        twin.set_joint_positions(q)
        e_pos = target - d.site_xpos[site]
        approach = d.site_xmat[site].reshape(3, 3)[:, 0]  # flange x = tool approach
        e_rot = np.cross(approach, DOWN)
        if np.linalg.norm(e_pos) < 1e-6 and np.linalg.norm(e_rot) < 1e-6:
            break
        mujoco.mj_jacSite(m, d, jacp, jacr, site)
        jac = np.vstack([jacp[:, dadr], jacr[:, dadr]])
        dq = jac.T @ np.linalg.solve(jac @ jac.T + 1e-3 * np.eye(6), np.concatenate([e_pos, e_rot]))
        q = np.clip(q + 0.7 * dq, lo, hi)
    return q


def _naturalness(q: np.ndarray) -> float:
    """Lower is a more natural pick pose: unwound wrist, wrist bent down, upper arm forward."""
    d = np.degrees(q)
    return abs(d[3]) + abs(d[5]) + 0.5 * abs(d[4] - 75.0) + 2.0 * max(0.0, -10.0 - d[1])


def ik(
    twin: Twin, target: np.ndarray, seed: np.ndarray | None = None, quiet: bool = False
) -> np.ndarray:
    """Multi-seed IK (tool down); the arm is left at the solution.

    With a seed that converges, that solution is kept (smooth paths); otherwise the most natural
    converged pose wins (see :func:`_naturalness`).
    """
    j1 = np.degrees(np.arctan2(target[1], target[0]))
    site = twin.model.site("tcp").id

    def solve(sd: np.ndarray) -> tuple[np.ndarray, float]:
        q = _ik_once(twin, target, sd)
        twin.set_joint_positions(q)
        approach = twin.data.site_xmat[site].reshape(3, 3)[:, 0]
        err = np.linalg.norm(target - twin.data.site_xpos[site]) + 0.1 * np.linalg.norm(
            approach - DOWN
        )
        return q, float(err)

    best = None
    if seed is not None:
        q, err = solve(seed)
        if err < 5e-4:
            best = q
    if best is None:
        cands = []
        for a in (-20, 0, 20, 40):
            for b in (20, 50, 80, 110):
                for c in (30, 60, 90):
                    q, err = solve(np.radians([j1, a, b, 0.0, c, 0.0]))
                    cands.append((err > 5e-4, _naturalness(q) if err <= 5e-4 else err, q))
        cands.sort(key=lambda t: (t[0], t[1]))
        best = cands[0][2]
    twin.set_joint_positions(best)
    if not quiet:
        res = np.linalg.norm(target - twin.data.site_xpos[site]) * 1000
        print(f"  ik residual {res:.2f} mm, q = {np.degrees(best).round(1)}", file=sys.stderr)
    return best


def belt_xy(twin: Twin, x_mm: float, y_mm: float) -> tuple[float, float]:
    return ((twin.geo.belt_origin_x + x_mm) * MM, (twin.geo.belt_origin_y + y_mm) * MM)


def grip_z(twin: Twin, cls: int) -> float:
    return twin.belt_top_m + twin.cfg.parts.classes[cls].grip_height_mm * MM


def put_in_bin(twin: Twin, spec: PartSpec, bin_index: int, dx: float, dy: float) -> int:
    """A part placed upright on the floor of a bin."""
    bx, by = twin.geo.bin_drop_xy[bin_index]
    h = twin.cfg.parts.classes[spec.cls].height_mm * MM
    return twin._add(spec, np.array([bx * MM + dx, by * MM + dy, h / 2 + 0.002]))


def settle(twin: Twin, q: np.ndarray, cycles: int = 60) -> None:
    for _ in range(cycles):
        twin.step(q, 0.0, 0.0, False)


def populate_cell(twin: Twin) -> dict[str, int]:
    """Mixed parts on the belt and a few in their bins (as after a few minutes of a run)."""
    ids = {
        "b1": twin.spawn(PartSpec(BOX, y_mm=-40, theta_deg=20, x_mm=150)),
        "j1": twin.spawn(PartSpec(JAR, y_mm=60, theta_deg=0, x_mm=330, quality="rework")),
        "c1": twin.spawn(PartSpec(CAN, y_mm=-50, theta_deg=0, x_mm=520)),
        "b2": twin.spawn(PartSpec(BOX, y_mm=30, theta_deg=-35, x_mm=720, quality="scrap")),
        "j2": twin.spawn(PartSpec(JAR, y_mm=-70, theta_deg=0, x_mm=900)),
        "c2": twin.spawn(PartSpec(CAN, y_mm=40, theta_deg=0, x_mm=1080, quality="scrap")),
        "b3": twin.spawn(PartSpec(BOX, y_mm=-10, theta_deg=10, x_mm=1290)),
    }
    put_in_bin(twin, PartSpec(BOX, 0, 0), 0, 0.0, -0.06)
    put_in_bin(twin, PartSpec(BOX, 0, 90), 0, 0.0, 0.07)
    put_in_bin(twin, PartSpec(JAR, 0, 0), 1, -0.03, -0.08)
    put_in_bin(twin, PartSpec(JAR, 0, 0), 1, 0.03, 0.0)
    put_in_bin(twin, PartSpec(JAR, 0, 0), 1, -0.02, 0.08)
    put_in_bin(twin, PartSpec(CAN, 0, 0), 2, 0.0, -0.07)
    put_in_bin(twin, PartSpec(CAN, 0, 0), 2, 0.0, 0.05)
    put_in_bin(twin, PartSpec(JAR, 0, 0, quality="rework"), 3, 0.0, -0.05)
    put_in_bin(twin, PartSpec(CAN, 0, 0, quality="scrap"), 4, 0.0, 0.05)
    put_in_bin(twin, PartSpec(BOX, 0, 0, quality="scrap"), 4, 0.0, -0.06)
    return ids


# --- rendering ---------------------------------------------------------------------------------
def scene_option() -> mujoco.MjvOption:
    """The cell, its dressing, the parts and their defect marks; no sites, no calibration board."""
    opt = mujoco.MjvOption()
    opt.geomgroup[:] = 0
    for g in (0, SHOWCASE_GROUP, PART_GROUP, DEFECT_GROUP):
        opt.geomgroup[g] = 1
    opt.sitegroup[:] = 0
    return opt


def free_camera(
    lookat: object, distance: float, azimuth: float, elevation: float
) -> mujoco.MjvCamera:
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_FREE
    cam.lookat[:] = lookat
    cam.distance, cam.azimuth, cam.elevation = distance, azimuth, elevation
    return cam


class Shot:
    """Renders free-camera views of a twin at ``ss`` times the output size, downscaled."""

    def __init__(self, twin: Twin, w: int = W, h: int = H, ss: int = SS) -> None:
        self.twin, self.w, self.h, self.ss = twin, w, h, ss
        self.r = mujoco.Renderer(twin.model, round(h * ss), round(w * ss))
        self.opt = scene_option()
        self._seg: mujoco.Renderer | None = None

    def rgb(self, cam: mujoco.MjvCamera | str) -> np.ndarray:
        self.r.update_scene(self.twin.data, camera=cam, scene_option=self.opt)
        big = self.r.render()
        if self.ss == 1:
            return big
        return cv2.resize(big, (self.w, self.h), interpolation=cv2.INTER_AREA)

    def coverage(self, cam: mujoco.MjvCamera, bodies: list[int]) -> np.ndarray:
        """Fraction (0..1) of each output pixel covered by the given bodies (anti-aliased alpha)."""
        if self._seg is None:
            self._seg = mujoco.Renderer(self.twin.model, round(self.h * self.ss), round(self.w * self.ss))
            self._seg.enable_segmentation_rendering()
        self._seg.update_scene(self.twin.data, camera=cam, scene_option=self.opt)
        seg = self._seg.render()
        geom = np.where(seg[:, :, 1] == mujoco.mjtObj.mjOBJ_GEOM, seg[:, :, 0], -1)
        body = np.where(geom >= 0, self.twin.model.geom_bodyid[np.maximum(geom, 0)], -1)
        mask = np.isin(body, bodies).astype(np.float32)
        return cv2.resize(mask, (self.w, self.h), interpolation=cv2.INTER_AREA)

    def project(self, cam: mujoco.MjvCamera, p: np.ndarray) -> tuple[int, int]:
        """Output pixel of a world point seen by a free camera (pinhole, the model's fovy)."""
        return project_free(self.twin.model, cam, p, self.w, self.h)

    def close(self) -> None:
        self.r.close()
        if self._seg is not None:
            self._seg.close()


def project_free(
    model: mujoco.MjModel, cam: mujoco.MjvCamera, p: np.ndarray, w: int, h: int
) -> tuple[int, int]:
    """Pixel of a world point in a free camera (the scene's GL camera is offset by half the IPD)."""
    az, el = np.radians(cam.azimuth), np.radians(cam.elevation)
    fwd = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
    pos = np.array(cam.lookat) - cam.distance * fwd
    right = np.cross(fwd, [0.0, 0.0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, fwd)
    f = (h / 2) / np.tan(np.radians(model.vis.global_.fovy) / 2)
    v = np.asarray(p, dtype=np.float64) - pos
    z = v @ fwd
    return round(w / 2 + f * (v @ right) / z), round(h / 2 - f * (v @ up) / z)


def save(rgb: np.ndarray, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(
        str(path), rgb[:, :, ::-1] if rgb.shape[2] == 3 else rgb[:, :, [2, 1, 0, 3]]
    )  # RGB(A) in
    print("wrote", path.relative_to(DECK))


def save_json(data: object, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    print("wrote", path.relative_to(DECK))


def smoothstep(t: float) -> float:
    """Cosine easing 0..1 (zero velocity at both ends)."""
    t = min(1.0, max(0.0, t))
    return 0.5 - 0.5 * np.cos(np.pi * t)


Easing = Callable[[float], float]
