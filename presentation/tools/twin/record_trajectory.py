"""Trajectory recorder: run ``airc run`` and save the twin's state for offline renders.

It hooks the runner the way the video recorder does (``Runner._record`` is called every bridge
cycle with the PLC outputs and the twin state; nothing in the cycle waits for it) and keeps, at
``--fps`` samples per second of run time (0: every 20 ms cycle):

- ``qpos`` (arm and every part body), mocap poses, and per part slot whether it is shown and with
  which defect marks: enough to rebuild the scene exactly for any camera;
- the PLC outputs (joint setpoints, belt position and speed, vacuum, capture request, PackML
  state and mode, diagnostics) and the twin's sensors (PE1, PE2, vacuum OK, bin counts);
- the parts: who is where (pid, slot, class, quality, on belt / held / in bin);
- events: spawns, vision answers (with the crop sent to THX-02), faults applied, and at the end
  the decisions and alarm advice of the run.

Output ``<out>.npz`` (arrays), ``<out>.jsonl`` (one line per sample), ``<out>.json`` (meta and
events), ``<out>_crops/`` (THX-02 crops by PLC part id).

Usage (from the repository, the soft-PLC running):
    python tools/uv_run.py --group vision python <this>/record_trajectory.py --out <dir/name> \
        [--fps 30] -- --vision yoloe --decision thx02 --scenario config/scenarios/p6_quality.yaml \
        --duration 40
Everything after ``--`` goes to ``airc run`` unchanged (``--viewer`` and ``--record`` work too).

Without the soft-PLC: ``--dry-run`` starts the repository's in-process fake PLC (the one the
integration tests use) on a free port, drives a little motion on it (belt at 100 mm/s, a slow J1
sway, state EXECUTE) and runs the same ``airc run`` command against it.

Check a recording: ``record_trajectory.py check <dir/name>`` renders three frames from it with the
deck look (``<out>_check_*.png``).
"""

import argparse
import asyncio
import contextlib
import json
import subprocess
import sys
import threading
import time
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

import airc
import airc.cli as cli
from airc.runner import Runner
from airc.twin.scene import DEFECT_KINDS
from airc.twin.twin import Twin
from airc.vision import models

QUALITY_CODE = {"ok": 0, "rework": 1, "scrap": 2}


def _plain(x: Any) -> Any:  # noqa: ANN401
    """JSON-ready copy of dataclasses, pydantic models (e.g. a scenario's fault), enums, paths,
    tuples and numpy values; anything else unknown becomes its ``str``."""
    if is_dataclass(x) and not isinstance(x, type):
        return {k: _plain(v) for k, v in asdict(x).items()}
    if hasattr(x, "model_dump") and not isinstance(x, type):
        return _plain(x.model_dump())
    if isinstance(x, Path):
        return x.as_posix()
    if isinstance(x, dict):
        return {str(k): _plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_plain(v) for v in x]
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, (np.floating, np.integer, np.bool_)):
        return x.item()
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    return str(x)


class Recorder:
    """Collects samples from the runner's cycle (cheap copies; written at the end)."""

    def __init__(self, out: Path, fps: float) -> None:
        self.out, self.fps = out, fps
        self.t0: float | None = None
        self.next_t = 0.0
        self.cycle = 0
        self.twin: Twin | None = None
        self.runner: Runner | None = None
        self.arrays: dict[str, list[np.ndarray]] = {
            k: [] for k in ("t", "qpos", "mocap_pos", "mocap_quat", "slot_state", "slot_pid")
        }
        self.lines: list[str] = []
        self.events: list[dict[str, Any]] = []

    def now(self) -> float:
        return 0.0 if self.t0 is None else time.perf_counter() - self.t0

    # --- hooks -----------------------------------------------------------------------------------
    def on_cycle(self, runner: Runner, out: object, state: object) -> None:
        if self.t0 is None:
            self.t0 = time.perf_counter()
            self.twin, self.runner = runner.twin, runner
        self.cycle += 1
        t = self.now()
        if self.fps > 0:
            if t + 1e-9 < self.next_t:
                return
            self.next_t += 1.0 / self.fps
            if self.next_t <= t:  # late: no burst
                self.next_t = t + 1.0 / self.fps
        tw = runner.twin
        d = tw.data
        slots = len(tw._slots)  # noqa: SLF001
        slot_state = np.full(slots, -1, np.int8)
        slot_pid = np.full(slots, -1, np.int32)
        parts = []
        for pid, a in tw._active.items():  # noqa: SLF001
            slot_state[a.slot] = QUALITY_CODE[a.quality]
            slot_pid[a.slot] = pid
            p = tw.part(pid)
            parts.append(
                {
                    "pid": pid,
                    "slot": a.slot,
                    "cls": p.cls,
                    "quality": p.quality,
                    "x_mm": round(p.x_mm, 1),
                    "y_mm": round(p.y_mm, 1),
                    "z_mm": round(p.z_mm, 1),
                    "theta_deg": round(p.theta_deg, 1),
                    "on_belt": p.on_belt,
                    "held": p.held,
                    "in_bin": p.in_bin,
                }
            )
        self.arrays["t"].append(np.array(t))
        self.arrays["qpos"].append(d.qpos.astype(np.float32))
        self.arrays["mocap_pos"].append(d.mocap_pos.astype(np.float32).ravel())
        self.arrays["mocap_quat"].append(d.mocap_quat.astype(np.float32).ravel())
        self.arrays["slot_state"].append(slot_state)
        self.arrays["slot_pid"].append(slot_pid)
        self.lines.append(
            json.dumps(
                _plain({
                    "i": len(self.lines),
                    "t": round(t, 4),
                    "cycle": self.cycle,
                    "plc": _plain(out),
                    "twin": {
                        k: v for k, v in _plain(state).items() if k not in ("joint_torque_nm",)
                    },
                    "faults": {
                        "door_closed": runner.door_closed,
                        "estop_ok": runner.estop_ok,
                        "bridge_lost": runner.bridge_lost,
                    },
                    "parts": parts,
                }),
                separators=(",", ":"),
            )
        )

    def event(self, kind: str, **data: Any) -> None:  # noqa: ANN401
        self.events.append({"t": round(self.now(), 4), "cycle": self.cycle, "kind": kind, **_plain(data)})

    def on_vision(self, result: object) -> None:
        msg = getattr(result, "msg", None)
        crop = getattr(result, "crop", None)
        name = None
        if msg is not None and crop is not None and getattr(crop, "size", 0):
            folder = self.out.parent / f"{self.out.name}_crops"
            folder.mkdir(parents=True, exist_ok=True)
            name = f"part_{msg.part_id:05d}_seq{msg.seq}.png"
            cv2.imwrite(str(folder / name), np.ascontiguousarray(crop[:, :, ::-1]))
        self.event(
            "vision",
            msg=msg,
            latency_ms=getattr(result, "latency_ms", None),
            detections=getattr(result, "detections", None),
            crop=name,
        )

    # --- output ----------------------------------------------------------------------------------
    def save(self, argv: list[str], report: object | None) -> None:
        self.out.parent.mkdir(parents=True, exist_ok=True)
        n = len(self.lines)
        if n == 0:
            print("recorder: no cycle ran, nothing saved", file=sys.stderr)
            return
        np.savez_compressed(
            self.out.with_suffix(".npz"), **{k: np.stack(v) for k, v in self.arrays.items()}
        )
        self.out.with_suffix(".jsonl").write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        tw = self.twin
        assert tw is not None
        meta = {
            "format": "airc-trajectory/1",
            "airc_version": airc.__version__,
            "git_commit": _git_commit(),
            "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "argv": argv,
            "fps": self.fps,
            "samples": n,
            "duration_s": float(self.arrays["t"][-1]),
            "cycles": self.cycle,
            "model": {
                "nq": int(tw.model.nq),
                "parts": "catalogue" if tw.cfg.parts.classes[0].shape == "mesh" else "placeholder",
                "classes": [c.name for c in tw.cfg.parts.classes],
                "pool_per_class": tw.cfg.parts.pool_per_class,
                "slots": [s.body for s in tw._slots],  # noqa: SLF001
                "joint_qpos_adr": [int(a) for a in tw._qadr],  # noqa: SLF001
                "bin_capacity": tw.capacity,
            },
            "slot_state_codes": {"-1": "hidden", **{str(v): k for k, v in QUALITY_CODE.items()}},
            "events": self.events,
            "report": _report(report),
        }
        self.out.with_suffix(".json").write_text(json.dumps(meta, indent=1) + "\n", encoding="utf-8")
        print(f"recorder: {n} samples over {meta['duration_s']:.1f} s -> {self.out}.npz/.jsonl/.json")


def _report(report: object | None) -> Any:  # noqa: ANN401
    if report is None:
        return None
    keep = {}
    for k, v in vars(report).items():
        if k == "vision":  # crops are saved as files
            keep[k] = [_plain(getattr(r, "msg", None)) for r in v]
        elif k != "cycle_ms":
            keep[k] = _plain(v)
    return keep


def _git_commit() -> str | None:
    try:
        return subprocess.run(
            ["git", "-C", str(models.repo_root()), "rev-parse", "HEAD"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def install(rec: Recorder) -> dict[str, Any]:
    """Wrap the runner and the twin; returns what the run reported (filled after the run)."""
    result: dict[str, Any] = {}
    orig_record, orig_request, orig_apply = Runner._record, Runner._request_decision, Runner._apply  # noqa: SLF001
    orig_spawn, orig_finish = Twin.spawn, Runner._finish  # noqa: SLF001

    def record(self: Runner, out: Any, state: Any) -> None:  # noqa: ANN401
        orig_record(self, out, state)
        rec.on_cycle(self, out, state)

    def request(self: Runner, result_: Any) -> None:  # noqa: ANN401
        rec.on_vision(result_)
        orig_request(self, result_)

    def apply(self: Runner, event: Any) -> None:  # noqa: ANN401
        rec.event("fault", fault=event.fault, start=event.start)
        orig_apply(self, event)

    def spawn(self: Twin, spec: Any) -> int:  # noqa: ANN401
        pid = orig_spawn(self, spec)
        rec.event("spawn", pid=pid, spec=spec)
        return pid

    def finish(self: Runner) -> Any:  # noqa: ANN401
        report = orig_finish(self)
        result["report"] = report
        return report

    Runner._record = record  # type: ignore[method-assign]  # noqa: SLF001
    Runner._request_decision = request  # type: ignore[method-assign]  # noqa: SLF001
    Runner._apply = apply  # type: ignore[method-assign]  # noqa: SLF001
    Runner._finish = finish  # type: ignore[method-assign]  # noqa: SLF001
    Twin.spawn = spawn  # type: ignore[method-assign]
    return result


# --- dry run: the repository's fake PLC --------------------------------------------------------
def start_fake_plc() -> tuple[str, threading.Event]:
    """The integration tests' in-process OPC UA server, with a little motion, in a thread."""
    sys.path.insert(0, str(models.repo_root()))
    from airc.bridge.tags import TagMap  # noqa: PLC0415
    from tests.integration.fake_plc import FakePlc, free_port  # noqa: PLC0415

    ready, stop = threading.Event(), threading.Event()
    box: dict[str, str] = {}

    async def serve() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        box["endpoint"] = plc.endpoint
        await plc.set("state", 6)  # EXECUTE
        ready.set()
        t0, belt = time.perf_counter(), 0.0
        try:
            while not stop.is_set():
                t = time.perf_counter() - t0
                belt = 100.0 * t  # mm, 100 mm/s
                j1 = 20.0 * np.sin(2 * np.pi * t / 6.0)
                await plc.set("joint_sp_deg", [j1, -30.0, 60.0, 0.0, 60.0, 0.0])
                await plc.set("belt_pos_mm", belt)
                await plc.set("belt_vel_mm_s", 100.0)
                await asyncio.sleep(0.02)
        finally:
            await plc.stop()

    threading.Thread(target=lambda: asyncio.run(serve()), name="fake-plc", daemon=True).start()
    if not ready.wait(30):
        raise RuntimeError("fake PLC did not start")
    return box["endpoint"], stop


def operate(rec: Recorder, endpoint: str, duration_s: float, start_after_s: float, stop_lead_s: float) -> threading.Thread:
    """The operator, over OPC UA as the e2e tests do: Reset + Start after ``start_after_s``, Stop
    ``stop_lead_s`` before the run ends (so the cell is left in Stopped, not aborted by the bridge's
    end)."""
    from airc.bridge.client import BridgeClient  # noqa: PLC0415
    from airc.bridge.messages import PackMLCommand, PackMLState  # noqa: PLC0415
    from airc.bridge.tags import TagMap  # noqa: PLC0415

    async def wait(control: Any, wanted: PackMLState, timeout_s: float) -> bool:  # noqa: ANN401
        for _ in range(int(timeout_s * 10)):
            if PackMLState((await control.read_outputs()).state) == wanted:
                return True
            await asyncio.sleep(0.1)
        return False

    async def go() -> None:
        control = BridgeClient(endpoint, TagMap.load())
        await control.connect()
        try:
            while rec.t0 is None:  # the twin's bridge cycle runs (after the detector's warm-up)
                await asyncio.sleep(0.1)
            t0 = rec.t0
            await asyncio.sleep(start_after_s)
            state = PackMLState((await control.read_outputs()).state)
            if state == PackMLState.ABORTED:
                await control.send_command(PackMLCommand.CLEAR)
                await wait(control, PackMLState.STOPPED, 15)
            elif state != PackMLState.STOPPED:
                await control.send_command(PackMLCommand.STOP)
                await wait(control, PackMLState.STOPPED, 60)
            await control.send_command(PackMLCommand.RESET)
            ok = await wait(control, PackMLState.IDLE, 15)
            await control.send_command(PackMLCommand.START)
            ok = ok and await wait(control, PackMLState.EXECUTE, 60)
            rec.event("operator", cmd="reset+start", reached_execute=ok)
            print(f"operator: Reset + Start -> Execute {ok} at {time.perf_counter() - t0:.1f} s", flush=True)
            await asyncio.sleep(max(0.0, duration_s - stop_lead_s - (time.perf_counter() - t0)))
            await control.send_command(PackMLCommand.STOP)
            ok = await wait(control, PackMLState.STOPPED, stop_lead_s - 3.0)
            rec.event("operator", cmd="stop", reached_stopped=ok)
            print(f"operator: Stop -> Stopped {ok} at {time.perf_counter() - t0:.1f} s", flush=True)
        finally:
            await control.close()

    th = threading.Thread(target=lambda: asyncio.run(go()), name="operator", daemon=True)
    th.start()
    return th


def main() -> int:
    argv = sys.argv[1:]
    run_args: list[str] = []
    if "--" in argv:
        k = argv.index("--")
        argv, run_args = argv[:k], argv[k + 1 :]
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True, help="output path without extension")
    p.add_argument("--fps", type=float, default=0.0, help="samples per second of run time (default 0: every 20 ms bridge cycle)")
    p.add_argument("--dry-run", action="store_true", help="against the tests' fake PLC")
    p.add_argument("--operate", action="store_true", help="Reset + Start the cell, Stop it before the end")
    p.add_argument("--start-after", type=float, default=3.0, help="s after launch before Reset + Start")
    p.add_argument("--stop-lead", type=float, default=30.0, help="Stop this many s before the run ends")
    args = p.parse_args(argv)
    stop = None
    if args.dry_run:
        endpoint, stop = start_fake_plc()
        real = cli.load_config

        def load_config(*a: Any, **k: Any) -> Any:  # noqa: ANN401
            cfg = real(*a, **k)
            return cfg.model_copy(update={"plc": cfg.plc.model_copy(update={"opcua_endpoint": endpoint})})

        cli.load_config = load_config  # type: ignore[assignment]
        if "--duration" not in run_args and "-d" not in run_args:
            run_args += ["--duration", "8"]
        print(f"dry run: fake PLC at {endpoint}")
    rec = Recorder(args.out.resolve(), args.fps)
    result = install(rec)
    if args.operate and not args.dry_run:
        k = run_args.index("--duration") if "--duration" in run_args else run_args.index("-d")
        operate(rec, cli.load_config().plc.opcua_endpoint, float(run_args[k + 1]), args.start_after, args.stop_lead)
    try:
        with contextlib.suppress(SystemExit):
            cli.app(["run", *run_args], prog_name="airc", standalone_mode=False)
    except KeyboardInterrupt:
        print("interrupted: saving what was recorded")
    finally:
        if stop is not None:
            stop.set()
        rec.save(["airc", "run", *run_args], result.get("report"))
    return 0


# --- reading a recording back ------------------------------------------------------------------
def load(path: Path) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
    arrays = dict(np.load(path.with_suffix(".npz")))
    meta = json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))
    return arrays, meta


def apply(twin: Twin, arrays: dict[str, np.ndarray], i: int) -> None:
    """Put sample ``i`` of a recording into a twin built like the recorded one."""
    import mujoco  # noqa: PLC0415

    d = twin.data
    d.qpos[:] = arrays["qpos"][i]
    d.mocap_pos[:] = arrays["mocap_pos"][i].reshape(d.mocap_pos.shape)
    d.mocap_quat[:] = arrays["mocap_quat"][i].reshape(d.mocap_quat.shape)
    inv = {v: k for k, v in QUALITY_CODE.items()}
    for slot, code in enumerate(arrays["slot_state"][i]):
        twin._show(slot, code >= 0, inv.get(int(code), "ok"))  # type: ignore[arg-type]  # noqa: SLF001
    mujoco.mj_forward(twin.model, d)


def check(path: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from deckkit import Shot, free_camera, make_twin  # noqa: PLC0415

    arrays, meta = load(path)
    twin = make_twin()
    assert twin.model.nq == meta["model"]["nq"], "the recording needs the same part pool"
    assert DEFECT_KINDS
    s = Shot(twin, 960, 540, 1)
    n = len(arrays["t"])
    for k, i in enumerate((0, n // 2, n - 1)):
        apply(twin, arrays, i)
        rgb = s.rgb(free_camera([-0.45, -0.05, 0.05], 2.75, 52.0, -24.0))
        out = path.parent / f"{path.name}_check_{k}.png"
        cv2.imwrite(str(out), rgb[:, :, ::-1])
        print("wrote", out, f"(t {arrays['t'][i]:.2f} s)")
    s.close()


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "check":
        check(Path(sys.argv[2]).resolve())
        sys.exit(0)
    sys.exit(main())
