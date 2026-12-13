"""Deck stills of the dressed twin (1920x1080 PNG unless noted) -> presentation/assets/renders/.

Usage: ``python tools/uv_run.py --group vision python render_deck.py <shot|all> [...]``
Shots: hero, gripper, hold, conveyor, bins, parts, sensors.
Images carry no text; where the deck labels things, a JSON next to the image gives the pixel
anchors (x, y in the 1920x1080 image).
"""

import sys

import cv2
import numpy as np
from deckkit import (
    BIN_NAMES,
    BOX,
    CAN,
    CELL_CENTRE,
    HOME,
    JAR,
    MM,
    RENDERS,
    PartSpec,
    Shot,
    belt_xy,
    free_camera,
    grip_z,
    ik,
    make_twin,
    populate_cell,
    save,
    save_json,
    settle,
)

DECK_BG = np.array([0xEC, 0xEB, 0xE4], np.float32)  # --slide-bg (RGB)


def hero() -> None:
    twin = make_twin()
    ids = populate_cell(twin)
    p = twin.part(ids["b3"])
    x, y = belt_xy(twin, p.x_mm, p.y_mm)
    q = ik(twin, np.array([x, y, grip_z(twin, p.cls) + 0.06]))
    settle(twin, q)
    s = Shot(twin)
    save(
        s.rgb(free_camera([-0.45, -0.05, 0.05], 2.75, 52.0, -24.0)),
        RENDERS / "hero" / "hero_3q_infeed.png",
    )
    save(
        s.rgb(free_camera([-0.3, -0.12, 0.12], 1.95, 128.0, -21.0)),
        RENDERS / "hero" / "hero_3q_close.png",
    )
    save(
        s.rgb(free_camera([-0.42, -0.05, -0.12], 3.0, 96.0, -22.0)),
        RENDERS / "hero" / "hero_front_wide.png",
    )
    s.close()


def gripper() -> None:
    twin = make_twin()
    pid = twin.spawn(PartSpec(CAN, y_mm=0, theta_deg=0, x_mm=1250))
    twin.spawn(PartSpec(BOX, y_mm=-20, theta_deg=25, x_mm=1080))
    twin.spawn(PartSpec(JAR, y_mm=60, theta_deg=0, x_mm=1400))
    p = twin.part(pid)
    x, y = belt_xy(twin, p.x_mm, p.y_mm)
    ik(twin, np.array([x, y, grip_z(twin, CAN) + 0.035]))
    tcp = twin.tcp_position_m()
    s = Shot(twin)
    save(
        s.rgb(free_camera(tcp - [0.0, 0.0, 0.045], 0.44, 118.0, -9.0)),
        RENDERS / "gripper" / "gripper_above_part.png",
    )
    s.close()
    # holding: the can lifted 150 mm above the belt, welded to the cup
    twin = make_twin()
    pid = twin.spawn(PartSpec(CAN, y_mm=0, theta_deg=0, x_mm=1250))
    twin.spawn(PartSpec(BOX, y_mm=-20, theta_deg=25, x_mm=1080))
    twin.spawn(PartSpec(JAR, y_mm=60, theta_deg=0, x_mm=1400))
    p = twin.part(pid)
    x, y = belt_xy(twin, p.x_mm, p.y_mm)
    q = ik(twin, np.array([x, y, grip_z(twin, CAN) + 0.15]))
    twin.place_part_under_cup(pid, gap_mm=0.0)
    twin.step(q, 0.0, 0.0, True)
    assert twin.part(pid).held
    settle_held(twin, q)
    tcp = twin.tcp_position_m()
    s = Shot(twin)
    save(
        s.rgb(free_camera(tcp - [0.0, 0.0, 0.07], 0.55, 118.0, -6.0)),
        RENDERS / "gripper" / "gripper_holding_part.png",
    )
    s.close()


def settle_held(twin, q: np.ndarray, cycles: int = 20) -> None:  # noqa: ANN001
    for _ in range(cycles):
        twin.step(q, 0.0, 0.0, True)


def hold() -> None:
    twin = make_twin()
    populate_cell(twin)
    bx, by = twin.geo.bin_drop_xy[4]  # Scrap
    q = ik(twin, np.array([bx * MM, by * MM, 0.30]))
    settle(twin, q, 40)
    held = twin.spawn(PartSpec(BOX, y_mm=0, theta_deg=0, x_mm=1900, quality="scrap"))
    twin.set_joint_positions(q)
    twin.place_part_under_cup(held, gap_mm=0.0)
    twin.step(q, 0.0, 0.0, True)
    settle_held(twin, q)
    tcp = twin.tcp_position_m()
    s = Shot(twin)
    # from behind the bins (the arm would hide them from the operator side)
    save(
        s.rgb(free_camera(tcp - [0.1, 0.05, 0.17], 1.35, 284.0, -31.0)),
        RENDERS / "hold" / "hold_scrap_over_scrap_bin.png",
    )
    save(
        s.rgb(free_camera(tcp - [0.0, 0.0, 0.09], 0.62, 300.0, -30.0)),
        RENDERS / "hold" / "hold_scrap_close.png",
    )
    s.close()


def conveyor() -> None:
    twin = make_twin()
    populate_cell(twin)
    twin.set_joint_positions(HOME)
    x, y = belt_xy(twin, 700, 0)
    s = Shot(twin)
    save(
        s.rgb(free_camera([x, y, 0.03], 1.45, 105.0, -28.0)),
        RENDERS / "conveyor" / "conveyor_mixed_parts.png",
    )
    x, y = belt_xy(twin, 620, 0)
    save(
        s.rgb(free_camera([x, y, 0.02], 1.15, 72.0, -34.0)),
        RENDERS / "conveyor" / "conveyor_mixed_parts_low.png",
    )
    s.close()


def bins() -> None:
    twin = make_twin()
    populate_cell(twin)
    q = ik(twin, np.array([0.0, -0.45, 0.30]))  # the arm leans over the belt, out of the view
    settle(twin, q, 60)
    s = Shot(twin)
    cam = free_camera([0.0, 0.53, 0.06], 1.45, 90.0, -55.0)
    rgb = s.rgb(cam)
    save(rgb, RENDERS / "bins" / "bins_operator_side.png")
    anchors = {}
    h = twin.cfg.bins.size_mm[2] * MM
    d = twin.cfg.bins.size_mm[1] * MM
    for (bx, by), name in zip(twin.geo.bin_drop_xy, BIN_NAMES, strict=True):
        front = np.array([bx * MM, by * MM - d / 2, h])  # top of the front wall (operator side)
        centre = np.array([bx * MM, by * MM, 0.0])
        anchors[name] = {"front_top": s.project(cam, front), "floor_centre": s.project(cam, centre)}
    save_json(
        {
            "image": "bins_operator_side.png",
            "order_left_to_right": list(BIN_NAMES),
            "anchors_px": anchors,
        },
        RENDERS / "bins" / "bins_operator_side.json",
    )
    bgr = rgb[:, :, ::-1].copy()
    for name, a in anchors.items():
        u, v = a["front_top"]
        label(bgr, name, u, v + 64, 0.75)
    save(bgr[:, :, ::-1], RENDERS / "bins" / "bins_operator_side_labeled.png")
    s.close()


def label(bgr: np.ndarray, text: str, u: int, v: int, scale: float = 0.9) -> None:
    font, thick = cv2.FONT_HERSHEY_DUPLEX, 2
    (tw, th), base = cv2.getTextSize(text, font, scale, thick)
    x0, y0 = u - tw // 2 - 14, v - th - 12
    over = bgr.copy()
    cv2.rectangle(over, (x0, y0), (x0 + tw + 28, v + base + 8), (13, 12, 12), -1)
    cv2.addWeighted(over, 0.85, bgr, 0.15, 0, bgr)
    cv2.putText(bgr, text, (u - tw // 2, v), font, scale, (250, 249, 245), thick, cv2.LINE_AA)


def sensors() -> None:
    twin = make_twin()
    twin.spawn(PartSpec(BOX, y_mm=-10, theta_deg=15, x_mm=twin.geo.pe1_x - 5))  # breaking PE1
    twin.spawn(PartSpec(CAN, y_mm=50, theta_deg=0, x_mm=660, quality="rework"))
    twin.spawn(PartSpec(JAR, y_mm=-40, theta_deg=0, x_mm=twin.geo.pe2_x + 20))  # at PE2
    twin.set_joint_positions(HOME)
    x, y = belt_xy(twin, 650, 0)
    s = Shot(twin)
    cam = free_camera([x - 0.2, y, 0.2], 1.85, 112.0, -17.0)
    save(s.rgb(cam), RENDERS / "sensors" / "sensors_overview.png")
    g = twin.geo
    half_w = twin.cfg.belt.width_mm * MM / 2
    z = (g.belt_surface_z + twin.cfg.photo_eye_height_mm) * MM
    _, cam_pos, view = inspect_pose(twin)
    anchors = {
        "PE1": s.project(
            cam,
            np.array(
                [(g.belt_origin_x + g.pe1_x) * MM, g.belt_origin_y * MM - half_w - 0.036, z + 0.03]
            ),
        ),
        "PE2": s.project(
            cam,
            np.array(
                [(g.belt_origin_x + g.pe2_x) * MM, g.belt_origin_y * MM - half_w - 0.036, z + 0.03]
            ),
        ),
        "PE1_beam_mid": s.project(
            cam, np.array([(g.belt_origin_x + g.pe1_x) * MM, g.belt_origin_y * MM, z])
        ),
        "PE2_beam_mid": s.project(
            cam, np.array([(g.belt_origin_x + g.pe2_x) * MM, g.belt_origin_y * MM, z])
        ),
        "camera": s.project(cam, cam_pos - view * 0.07),
        "camera_target_on_belt": s.project(cam, cam_pos + view * twin.cfg.camera.distance_mm * MM),
    }
    save_json(
        {"image": "sensors_overview.png", "anchors_px": anchors},
        RENDERS / "sensors" / "sensors_overview.json",
    )
    s.close()


def inspect_pose(twin):  # noqa: ANN001, ANN201
    from airc.twin.scene import _inspect_pose  # noqa: PLC0415

    return _inspect_pose(twin.geo, twin.cfg)


def parts() -> None:
    """Each type x quality alone on a neutral studio floor: RGBA cut-outs and a 3x3 grid.

    The part stands on the plain twin's floor far from the cell; its shadow is lifted from a
    render without the part and laid (softened) onto the slide colour.
    """
    names = {BOX: "box", JAR: "jar", CAN: "can"}
    quals = ("ok", "rework", "scrap")
    dist = {BOX: 0.40, JAR: 0.25, CAN: 0.28}  # each class fills its tile (not to scale)
    size, out_cell = 900, 600
    tiles: dict[tuple[str, str], np.ndarray] = {}
    for cls, cname in names.items():
        h = make_twin(dressed=False).cfg.parts.classes[cls].height_mm * MM
        pos = np.array([2.0, -2.0, -0.8 + h / 2 + 0.0005])
        for ql in quals:
            twin = make_twin(dressed=False, extent=0.8, centre=tuple(pos))
            twin.model.light_pos[:] += pos - CELL_CENTRE  # the shadow map around the part
            twin.set_joint_positions(HOME)
            pid = twin._add(PartSpec(cls, 0, 200.0 if cls == BOX else 0.0, quality=ql), pos)
            body = twin.part_body_id(pid)
            cam = free_camera(pos + [0.0, 0.0, 0.005], dist[cls], 90.0, -48.0)
            s = Shot(twin, size, size)
            rgb = s.rgb(cam).astype(np.float32)
            alpha = s.coverage(cam, [body])
            slot = twin._active[pid].slot
            twin.model.geom_rgba[twin._shapes[slot], 3] = 0.0
            for geoms in twin._marks[slot].values():
                twin.model.geom_rgba[geoms, 3] = 0.0
            empty = s.rgb(cam).astype(np.float32)
            s.close()
            shade = np.clip(rgb.mean(axis=2) / np.maximum(empty.mean(axis=2), 1.0), 0.0, 1.0)
            shade = np.where(alpha > 0.01, 1.0, shade)
            shade = cv2.GaussianBlur(shade, (0, 0), 4.0)
            ys, xs = np.nonzero(alpha > 0.5)
            cx, cy = int(xs.mean()), int(ys.mean())
            # cut-out: the part only, cropped to its outline
            pad = 16
            x0, x1 = max(0, xs.min() - pad), min(size, xs.max() + pad)
            y0, y1 = max(0, ys.min() - pad), min(size, ys.max() + pad)
            rgba = np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8)[y0:y1, x0:x1]
            save(rgba, RENDERS / "parts" / "cutouts" / f"{cname}_{ql}.png")
            # tile: on the slide colour with the part's own soft shadow, centred on the part
            bg = DECK_BG[None, None, :] * shade[:, :, None]
            comp = rgb * alpha[:, :, None] + bg * (1 - alpha[:, :, None])
            half = 310
            cx, cy = min(max(cx, half), size - half), min(max(cy, half), size - half)
            tile = np.clip(comp, 0, 255).astype(np.uint8)[
                cy - half : cy + half, cx - half : cx + half
            ]
            tiles[(cname, ql)] = cv2.resize(
                tile, (out_cell, out_cell), interpolation=cv2.INTER_AREA
            )
            save(tiles[(cname, ql)], RENDERS / "parts" / "tiles" / f"{cname}_{ql}.png")
    grid = np.full((3 * out_cell, 3 * out_cell, 3), DECK_BG, np.uint8)
    for r, cname in enumerate(names.values()):
        for c, ql in enumerate(quals):
            grid[r * out_cell : (r + 1) * out_cell, c * out_cell : (c + 1) * out_cell] = tiles[
                (cname, ql)
            ]
    save(grid, RENDERS / "parts" / "parts_grid_3x3.png")
    save_json(
        {
            "image": "parts_grid_3x3.png",
            "size_px": [3 * out_cell, 3 * out_cell],
            "rows_top_to_bottom": list(names.values()),
            "columns_left_to_right": list(quals),
            "cell_px": out_cell,
            "background": "#ECEBE4",
            "notes": "rework = small stain, scrap = charred burn on the top face; each type is "
            "zoomed to fill its row (not to scale); cutouts/*.png are RGBA",
        },
        RENDERS / "parts" / "parts_grid_3x3.json",
    )


SHOTS = {
    "hero": hero,
    "gripper": gripper,
    "hold": hold,
    "conveyor": conveyor,
    "bins": bins,
    "sensors": sensors,
    "parts": parts,
}

if __name__ == "__main__":
    which = sys.argv[1:] or ["all"]
    for name, fn in SHOTS.items():
        if "all" in which or name in which:
            print(f"--- {name}")
            fn()
