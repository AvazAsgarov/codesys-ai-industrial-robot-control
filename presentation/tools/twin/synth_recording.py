"""A synthetic recording in the format of ``record_trajectory.py``, from the title loop's script.

For testing the clip renderers without the soft-PLC: one 14 s pick-and-place cycle (a can picked
from the moving belt into the Type C bin), sampled at 30 fps, with plausible PLC
fields (EXECUTE, the pick steps, the vacuum, a capture of the next can at PE1, bin counts). The
motion is scripted, not a PLC run.

Usage: ``python tools/uv_run.py --group vision python synth_recording.py <out path without ext>``
"""

import json
import sys
from pathlib import Path

import numpy as np
from record_trajectory import QUALITY_CODE
from title_loop import FPS, N, Loop

DT = 1.0 / FPS  # the script is defined per 30 fps frame
STEPS = (  # (from s, PickStep)
    (0.0, 3), (4.9, 4), (6.4, 5), (6.8, 6), (7.2, 7), (7.3, 8), (8.0, 9), (10.15, 10), (10.4, 11), (11.0, 2),
)


def step_at(t: float) -> int:
    s = 3
    for t0, v in STEPS:
        if t >= t0:
            s = v
    return s


def main(out: Path) -> None:
    loop = Loop()
    tw, sc = loop.twin, loop.script
    arrays: dict[str, list[np.ndarray]] = {k: [] for k in ("t", "qpos", "mocap_pos", "mocap_quat", "slot_state", "slot_pid")}
    lines = []
    pe1_t = (300.0 - (sc.part_x_mm(0, 1))) / 100.0  # the next can reaches PE1
    n = N
    for k in range(n):
        t = k * DT
        loop.pose(k)
        held = sc.t_grip <= t < sc.t_release
        placed = t >= sc.t_release + 0.6
        slots = len(tw._slots)  # noqa: SLF001
        st = np.full(slots, -1, np.int8)
        sp = np.full(slots, -1, np.int32)
        parts = []
        for pid, a in tw._active.items():  # noqa: SLF001
            visible = float(tw.model.geom_rgba[tw._shapes[a.slot][0], 3]) > 0  # noqa: SLF001
            if not visible:
                continue
            st[a.slot] = QUALITY_CODE[a.quality]
            sp[a.slot] = pid
            p = tw.part(pid)
            parts.append({"pid": pid, "slot": a.slot, "cls": p.cls, "quality": p.quality, "x_mm": round(p.x_mm, 1),
                          "y_mm": round(p.y_mm, 1), "z_mm": round(p.z_mm, 1), "theta_deg": round(p.theta_deg, 1),
                          "on_belt": bool(p.on_belt and not (pid == loop.cans[0] and held)),
                          "held": bool(pid == loop.cans[0] and held),
                          "in_bin": 2 if (pid == loop.cans[0] and placed) else None})
        arrays["t"].append(np.array(t))
        arrays["qpos"].append(tw.data.qpos.astype(np.float32))
        arrays["mocap_pos"].append(tw.data.mocap_pos.astype(np.float32).ravel())
        arrays["mocap_quat"].append(tw.data.mocap_quat.astype(np.float32).ravel())
        arrays["slot_state"].append(st)
        arrays["slot_pid"].append(sp)
        cap = {"seq": 1 if t >= pe1_t else 0, "part_id": 2 if t >= pe1_t else 0, "belt_pos_mm": 0.0}
        lines.append(json.dumps({
            "i": k, "t": round(t, 4), "cycle": k + 1,
            "plc": {"joint_sp_deg": np.degrees(tw.joint_positions_rad()).round(3).tolist(), "setpoint_seq": k,
                    "belt_pos_mm": 100.0 * t, "belt_vel_mm_s": 100.0, "vacuum_on": held, "capture": cap,
                    "state": 6, "mode": 1, "diag": {"newest_alarm": 0, "error_active": False, "critical_active": False,
                                                    "pick_step": step_at(t), "worst_joint": 0,
                                                    "following_error_deg": [0.0] * 6}},
            "twin": {"joint_pos_rad": tw.joint_positions_rad().round(5).tolist(), "pe1": False, "pe2": False,
                     "vacuum_ok": held, "bin_counts": [0, 0, 1 if placed else 0, 0, 0, 0],
                     "bin_full": [False] * 6},
            "faults": {"door_closed": True, "estop_ok": True, "bridge_lost": False},
            "parts": parts,
        }, separators=(",", ":")))
    out.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out.with_suffix(".npz"), **{k: np.stack(v) for k, v in arrays.items()})
    out.with_suffix(".jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    meta = {
        "format": "airc-trajectory/1", "synthetic": True, "argv": ["synth_recording.py"], "fps": 0,
        "samples": n, "duration_s": (n - 1) * DT, "cycles": n,
        "model": {"nq": int(tw.model.nq), "parts": "catalogue", "classes": [c.name for c in tw.cfg.parts.classes],
                  "pool_per_class": tw.cfg.parts.pool_per_class, "slots": [s.body for s in tw._slots],  # noqa: SLF001
                  "joint_qpos_adr": [int(a) for a in tw._qadr], "bin_capacity": tw.capacity},  # noqa: SLF001
        "events": [{"t": round(pe1_t, 3), "kind": "vision", "msg": {"part_id": 2, "cls": 2, "valid": True}}],
        "report": {"decisions": [{"part_id": 1, "quality": 1, "source": 1}, {"part_id": 2, "quality": 1, "source": 1}]},
    }
    out.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out}.npz/.jsonl/.json ({n} samples)")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
