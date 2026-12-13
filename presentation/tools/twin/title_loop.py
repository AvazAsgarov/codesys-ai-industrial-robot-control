"""Title loop: the camera sways around the dressed cell, the robot waves hello, then picks a can
from the moving belt, drops it into the Type C bin and returns. Seamless: every motion is periodic
in the loop length, so the frame after the last one is the first one.

The motion is scripted offline (no PLC): joint keyframes with cosine easing, the pick tracks the
belt with the IK of ``deckkit`` (tool vertical, cup face on the part top), and the part follows the
cup while held. Parts move on the belt at 100 mm/s, one per 1400 mm (the loop length): when the
picked can is in the bin, the next can has taken its place at the start.

Usage: ``python tools/uv_run.py --group vision python title_loop.py [check|frames|video]``
- check: a few frames at 960x540 with the slide's title zones drawn in, and the robot's extent;
- video: all frames at 1920x1080, encoded to assets/video/title-loop.mp4 + .jpg/.png poster.
"""

import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import cv2
import mujoco
import numpy as np
from deckkit import CAN, MM, VIDEO, PartSpec, Shot, Twin, free_camera, grip_z, ik, make_twin

FPS = 30
T = 14.0  # loop length (s)
N = round(T * FPS)
BELT_V = 0.1  # m/s
X0_MM = 750.0  # the can's belt position at t = 0 (the next one starts 1400 mm behind it)
Y_MM = -10.0
BIN = 2  # Type C (can)
SCRATCH = Path(__file__).resolve().parent / "_frames_title"
# slide 01 zones (1920x1080): the robot must stay inside ROBOT_BOX; the title covers the bottom
# left, the logo the top left, the top 80 px are cropped
WAVE_END = 4.9
ROBOT_BOX = (1080, 180, 1840, 980)  # slide 01: the robot, the gripper and the pick window
COVERED = ((96, 690, 1080, 960), (1370, 70, 1820, 170), (96, 70, 660, 140))  # title, chips, logo
# camera: front three-quarter view, slow sway; ``fit`` finds the distance and the framing shift
CAM = {"az": 80.0, "sway": 9.0, "el": -9.0, "dist": 2.593, "right": 0.699, "up": -0.003}  # from fit()


def deg(*v: float) -> np.ndarray:
    return np.radians(np.array(v, dtype=np.float64))


@dataclass
class Key:
    t: float
    q: np.ndarray


def ease(a: np.ndarray, b: np.ndarray, s: float) -> np.ndarray:
    s = min(1.0, max(0.0, s))
    return a + (b - a) * (0.5 - 0.5 * np.cos(np.pi * s))


class Script:
    """Joint positions over the loop (s -> rad), and where the can is."""

    def __init__(self, twin: Twin) -> None:
        self.twin = twin
        g = twin.geo
        self.part_h = twin.cfg.parts.classes[CAN].height_mm * MM
        self.grip_above = grip_z(twin, CAN) - twin.belt_top_m  # grip surface above the belt
        bx, by = g.bin_drop_xy[BIN]
        self.bin_xy = np.array([bx * MM, by * MM])
        # poses
        self.rest = ik(twin, np.array([-0.10, -0.55, 0.30]))  # the PLC's ready pose
        # arm out to the image right at shoulder height, tool up: a raised hand, waved in the
        # image plane by J5
        self.wave = deg(-22.0, -22.0, 36.0, 0.0, -84.0, 0.0)
        self.t_track0, self.t_grip, self.t_track1 = 6.4, 7.2, 8.0  # track the belt: down, grip, up
        self.above = 0.09  # the cup this far above the part top before and after the grip
        self.q_track0 = ik(twin, self.tcp_target(self.t_track0), seed=self.rest)
        self.track: dict[int, np.ndarray] = {}
        q = self.q_track0
        for i in range(round(self.t_track0 * FPS), round(self.t_track1 * FPS) + 1):
            q = ik(twin, self.tcp_target(i / FPS), seed=q, quiet=True)
            self.track[i] = q
        self.q_track1 = self.track[round(self.t_track1 * FPS)]
        self.q_bin = ik(twin, np.array([*self.bin_xy, 0.30]), seed=self.q_track1)
        self.t_bin, self.t_release, self.t_leave = 9.9, 10.15, 10.4
        self.q_bin_up = ik(twin, np.array([*self.bin_xy, 0.36]), seed=self.q_bin)

    def part_x_mm(self, t: float, k: int = 0) -> float:
        return X0_MM + BELT_V * 1000 * t - 1400.0 * k

    def tcp_target(self, t: float) -> np.ndarray:
        """Above the moving can: down to its top by the grip time, back up after it."""
        x, y = self.belt_xy(self.part_x_mm(t), Y_MM)
        if t <= self.t_grip:
            h = self.above * (1 - (0.5 - 0.5 * np.cos(np.pi * (t - self.t_track0) / (self.t_grip - self.t_track0))))
        else:
            h = self.above * (0.5 - 0.5 * np.cos(np.pi * (t - self.t_grip) / (self.t_track1 - self.t_grip)))
        return np.array([x, y, self.twin.belt_top_m + self.grip_above + h])

    def belt_xy(self, x_mm: float, y_mm: float) -> tuple[float, float]:
        g = self.twin.geo
        return (g.belt_origin_x + x_mm) * MM, (g.belt_origin_y + y_mm) * MM

    def q(self, i: int) -> np.ndarray:  # noqa: PLR0911
        t = i / FPS
        rest, wave = self.rest, self.wave
        if t < 0.8:
            return rest
        if t < 2.0:
            return ease(rest, wave, (t - 0.8) / 1.2)
        if t < WAVE_END:  # wave: J1 sways, J4 rolls the forearm, J5 flexes the "hand", J6 turns
            s = (t - 2.0) / (WAVE_END - 2.0)
            env = np.sin(np.pi * s) ** 2  # starts and ends at rest
            ph = 2 * np.pi * 2 * s
            return wave + env * deg(
                8 * np.sin(ph + 0.8), 0, 0, 10 * np.sin(ph), 32 * np.sin(ph), 70 * np.sin(ph)
            )
        if t < self.t_track0:
            return ease(wave, self.q_track0, (t - WAVE_END) / (self.t_track0 - WAVE_END))
        if t <= self.t_track1:
            return self.track[i]
        if t < self.t_bin:
            return ease(self.q_track1, self.q_bin, (t - self.t_track1) / (self.t_bin - self.t_track1))
        if t < self.t_leave:
            return self.q_bin
        if t < 11.0:
            return ease(self.q_bin, self.q_bin_up, (t - self.t_leave) / 0.6)
        return ease(self.q_bin_up, rest, (t - 11.0) / (T - 0.6 - 11.0))


class Loop:
    def __init__(self) -> None:
        self.twin = make_twin()
        self.script = Script(self.twin)
        tw = self.twin
        tw.set_joint_positions(self.script.rest)
        self.cans = [tw.spawn(PartSpec(CAN, y_mm=Y_MM, theta_deg=0.0, x_mm=X0_MM)) for _ in range(2)]
        m = tw.model
        self.link6 = m.body("link6").id
        # the can's pose in the flange frame at the grip (the cup face is on its top then)
        sc = self.script
        i_grip = round(sc.t_grip * FPS)
        self._arm(sc.q(i_grip))
        p6, r6 = tw.data.xpos[self.link6].copy(), tw.data.xmat[self.link6].reshape(3, 3).copy()
        pos = np.array([*sc.belt_xy(sc.part_x_mm(i_grip / FPS), Y_MM), self.z_belt])
        self.rel = (r6.T @ (pos - p6), r6.T.copy())

    @property
    def z_belt(self) -> float:
        return self.twin.belt_top_m + self.script.part_h / 2 + 0.0005

    def _arm(self, q: np.ndarray) -> None:
        tw = self.twin
        for j, adr in enumerate(tw._qadr):  # noqa: SLF001
            tw.data.qpos[adr] = q[j]
        mujoco.mj_kinematics(tw.model, tw.data)

    def _flange_pose(self, q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Pose of the held can for arm pose ``q``."""
        self._arm(q)
        p6, r6 = self.twin.data.xpos[self.link6], self.twin.data.xmat[self.link6].reshape(3, 3)
        quat = np.zeros(4)
        mujoco.mju_mat2Quat(quat, (r6 @ self.rel[1]).flatten())
        return p6 + r6 @ self.rel[0], quat

    def _set_part(self, pid: int, pos: np.ndarray, quat: np.ndarray, visible: bool = True) -> None:
        tw = self.twin
        slot = tw._active[pid].slot  # noqa: SLF001
        tw._show(slot, visible)  # noqa: SLF001 - transparent while off the belt
        q = tw._free_q[slot]  # noqa: SLF001
        tw.data.qpos[q : q + 3] = pos
        tw.data.qpos[q + 3 : q + 7] = quat

    def pose(self, i: int) -> None:
        """Set the arm and the parts for frame ``i``."""
        tw, sc = self.twin, self.script
        t = i / FPS
        ident = np.array([1.0, 0.0, 0.0, 0.0])
        # the next can (k = 1): on the belt once it reaches the infeed
        x1 = sc.part_x_mm(t, 1)
        self._set_part(self.cans[1], np.array([*sc.belt_xy(x1, Y_MM), self.z_belt]), ident, x1 >= 50.0)
        # the picked can (k = 0): on the belt, held, then falling into the bin below its rim
        held_from, held_to = round(sc.t_grip * FPS), round(sc.t_release * FPS)
        if i < held_from:
            pos, quat = np.array([*sc.belt_xy(sc.part_x_mm(t), Y_MM), self.z_belt]), ident
        elif i < held_to:
            pos, quat = self._flange_pose(sc.q(i))
        else:
            pos, quat = self._flange_pose(sc.q(held_to))
            pos[2] = max(sc.part_h / 2 + 0.001, pos[2] - 0.5 * 9.81 * (t - sc.t_release) ** 2)
        self._set_part(self.cans[0], pos, quat)
        self._arm(sc.q(i))
        mujoco.mj_forward(tw.model, tw.data)


def camera(i: int, cam: dict[str, float] | None = None) -> mujoco.MjvCamera:
    """A slow sway (period = the loop) around a front three-quarter view of the robot."""
    c = CAM if cam is None else cam
    s = 2 * np.pi * i / N
    az = c["az"] + c["sway"] * np.sin(s)
    el = c["el"] - 1.5 * np.sin(s + 0.6)
    target = np.array([0.0, 0.0, 0.45])  # the robot's centre
    a = np.radians(az)
    right = np.array([np.sin(a), -np.cos(a), 0.0])  # camera right (horizontal)
    look = target - right * c["right"] - np.array([0.0, 0.0, c["up"]])
    return free_camera(look, c["dist"], az, el)


LINK_R = 0.085  # padding around link centres (m)


def robot_points(tw: Twin, loop: "Loop | None" = None) -> list[tuple[np.ndarray, float]]:
    """Points of the robot (with a padding radius), its pedestal and the pick window."""
    m = tw.model
    pts = [(tw.data.xpos[m.body(f"link{k}").id].copy(), LINK_R) for k in range(1, 7)]
    pts.append((tw.data.site_xpos[m.site("tcp").id].copy(), 0.03))
    for dx, dy in ((0.15, 0), (-0.15, 0), (0, 0.15), (0, -0.15)):
        pts.append((np.array([dx, dy, -0.4]), 0.0))  # bottom of the orange base (the dark
        # pedestal below it may run under the frame's lower edge)
    if loop is not None:  # the can while it is on the belt in the pick window, or held
        slot = tw._active[loop.cans[0]].slot  # noqa: SLF001
        q = tw._free_q[slot]  # noqa: SLF001
        p = tw.data.qpos[q : q + 3].copy()
        pe2 = (tw.geo.belt_origin_x + tw.geo.pe2_x) * 0.001
        if p[2] > 0.0 and p[0] >= pe2:  # from PE2 (the pick window's start) on
            pts.append((p, 0.05))
    return pts


def bbox(loop: "Loop", cam: dict[str, float], step: int = 3) -> list[float]:
    from deckkit import project_free  # noqa: PLC0415

    tw = loop.twin
    f = 540 / np.tan(np.radians(tw.model.vis.global_.fovy) / 2)
    box = [1e9, 1e9, -1e9, -1e9]
    for i in range(0, N, step):
        loop.pose(i)
        c = camera(i, cam)
        az, el = np.radians(c.azimuth), np.radians(c.elevation)
        fwd = np.array([np.cos(el) * np.cos(az), np.cos(el) * np.sin(az), np.sin(el)])
        pos = np.array(c.lookat) - c.distance * fwd
        for p, r in robot_points(tw, loop):
            u, v = project_free(tw.model, c, p, 1920, 1080)
            pad = f * r / max((p - pos) @ fwd, 1e-3)
            box = [min(box[0], u - pad), min(box[1], v - pad), max(box[2], u + pad), max(box[3], v + pad)]
    return [round(b) for b in box]


def fit() -> None:
    """Find the distance and the shifts that fill ROBOT_BOX with the robot over the whole loop."""
    loop = Loop()
    cam = dict(CAM)
    tx0, ty0, tx1, ty1 = ROBOT_BOX
    for it in range(8):
        b = bbox(loop, cam)
        w, h = b[2] - b[0], b[3] - b[1]
        scale = max(w / (tx1 - tx0), h / (ty1 - ty0))
        print(f"  iter {it}: bbox {b} scale {scale:.3f} cam {np.round(list(cam.values()), 3)}")
        cam["dist"] *= scale
        # pixel offset of the box centre -> shift in metres at the robot's distance
        mpp = 2 * cam["dist"] * np.tan(np.radians(loop.twin.model.vis.global_.fovy) / 2) / 1080
        du = (b[0] + b[2]) / 2 - (tx0 + tx1) / 2
        dv = (b[1] + b[3]) / 2 - (ty0 + ty1) / 2
        cam["right"] -= du * mpp / scale
        cam["up"] += dv * mpp / scale
    print("CAM =", {k: round(v, 4) for k, v in cam.items()}, "bbox", bbox(loop, cam, 1))


def check() -> None:
    loop = Loop()
    s = Shot(loop.twin, 960, 540, 1)
    print("robot extent over the loop (px, 1920x1080):", bbox(loop, CAM, 1), "target:", ROBOT_BOX)
    out = Path(__file__).resolve().parent / "_check"
    out.mkdir(exist_ok=True)
    for i in (0, 60, 75, 90, 110, 130, 160, 200, 216, 240, 280, 300, 330, 380):
        loop.pose(i)
        rgb = s.rgb(camera(i))[:, :, ::-1].copy()
        for x0, y0, x1, y1 in COVERED:
            cv2.rectangle(rgb, (x0 // 2, y0 // 2), (x1 // 2, y1 // 2), (60, 60, 200), 2)
        bx = ROBOT_BOX
        cv2.rectangle(rgb, (bx[0] // 2, bx[1] // 2), (bx[2] // 2, bx[3] // 2), (60, 200, 60), 2)
        cv2.putText(rgb, f"{i / FPS:.1f}s", (10, 530), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        cv2.imwrite(str(out / f"title_{i:03d}.png"), rgb)
    s.close()
    print("seamless:", np.allclose(loop.script.q(0), loop.script.q(N - 1), atol=np.radians(2)))


def video() -> None:
    loop = Loop()
    box = bbox(loop, CAM, 1)
    print("robot bbox over the loop:", box)
    if SCRATCH.exists():
        shutil.rmtree(SCRATCH)
    SCRATCH.mkdir()
    s = Shot(loop.twin)
    for i in range(N):
        loop.pose(i)
        cv2.imwrite(str(SCRATCH / f"f{i:04d}.png"), s.rgb(camera(i))[:, :, ::-1])
        if i % 30 == 0:
            print(f"frame {i}/{N}", flush=True)
    s.close()
    VIDEO.mkdir(parents=True, exist_ok=True)
    mp4 = VIDEO / "title-loop.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(SCRATCH / "f%04d.png"),
            "-c:v", "libx264", "-preset", "slow", "-crf", "20", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(mp4),
        ],
        check=True,
    )
    first = cv2.imread(str(SCRATCH / "f0000.png"))
    cv2.imwrite(str(VIDEO / "title-loop.png"), first)
    cv2.imwrite(str(VIDEO / "title-loop.jpg"), first, [cv2.IMWRITE_JPEG_QUALITY, 90])
    print("wrote", mp4, mp4.stat().st_size // 1024, "KiB")
    master(box)


def master(box: list[int]) -> None:
    """The crf-12 master for the edit, its first frame and clip.json; then drop the frames."""
    clip = VIDEO.parent / "renders" / "clips" / "title-loop"
    clip.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS), "-i", str(SCRATCH / "f%04d.png"),
            "-c:v", "libx264", "-preset", "slow", "-crf", "12", "-pix_fmt", "yuv420p",
            "-movflags", "+faststart", str(clip / "title-loop_master.mp4"),
        ],
        check=True,
    )
    shutil.copyfile(SCRATCH / "f0000.png", clip / "title-loop_first_frame.png")
    shutil.copyfile(SCRATCH / f"f{N // 2:04d}.png", clip / "title-loop_mid_frame.png")
    info = {
        "name": "title-loop",
        "file": "title-loop_master.mp4",
        "codec": "H.264 (libx264, crf 12, yuv420p), master quality for editing",
        "width": 1920,
        "height": 1080,
        "fps": FPS,
        "frames": N,
        "duration_s": T,
        "seamless_loop": True,
        "loop_note": "periodic motion: the frame after the last one is the first one",
        "content": "dressed cell, front three-quarter view, camera sway +-9 deg; 0.8-4.9 s the robot "
        "raises the arm and waves (J1, J4, J5, J6); 6.4-8.0 s it picks a can from the moving belt "
        "(100 mm/s); 9.9 s over the Type C bin, 10.15 s release; back to the ready pose by 14 s",
        "robot_bbox_px": box,
        "robot_bbox_note": "arm, gripper, orange base and the can in the pick window, over every "
        "frame (links padded by their radius); the dark pedestal below may run under y 980",
        "camera": CAM,
        "motion_source": "scripted offline (joint keyframes, cosine easing, IK tracking the belt)",
        "script": "presentation/tools/twin/title_loop.py",
        "delivered_edit": "assets/video/title-loop.mp4 (crf 20) + title-loop.jpg/.png poster",
    }
    (clip / "clip.json").write_text(json.dumps(info, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(SCRATCH)
    print("wrote", clip / "title-loop_master.mp4")


if __name__ == "__main__":
    {"check": check, "video": video, "fit": fit}[sys.argv[1] if len(sys.argv) > 1 else "check"]()
