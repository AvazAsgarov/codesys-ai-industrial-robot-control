"""Command-line interface: ``airc``."""

import json
import os
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, Annotated, Any, Protocol

import typer
import yaml

from airc import __version__
from airc.bridge.client import BridgeClient
from airc.bridge.tags import TagMap
from airc.common.config import ConfigError, DecisionConfig, load_config
from airc.decision.service import DecisionService, load_references
from airc.decision.worker import DecisionWorker
from airc.plc import runtime
from airc.plc.runtime import RuntimeSettings, load_runtime_settings
from airc.runner import Runner, RunReport, raise_priority, run_precise
from airc.twin.config import TwinConfig
from airc.twin.scenario import Scenario
from airc.twin.twin import Twin

if TYPE_CHECKING:
    import mujoco.viewer
from airc.vision.service import VisionWorker

app = typer.Typer(
    name="airc",
    help="AI Industrial Robot Control: services for the robotic sorting cell.",
    no_args_is_help=True,
    pretty_exceptions_enable=False,
)
config_app = typer.Typer(help="Inspect the cell configuration.", no_args_is_help=True)
app.add_typer(config_app, name="config")
plc_app = typer.Typer(
    help="Run and deploy the soft-PLC (CODESYS Control Win).", no_args_is_help=True
)
app.add_typer(plc_app, name="plc")

EXIT_CONFIG_ERROR = 2
EXIT_PLC_ERROR = 3
VISION_WARMUP_S = 120.0  # loading and compiling the detector on the CPU


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"airc {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the version and exit.",
        ),
    ] = False,
) -> None:
    """AI Industrial Robot Control."""


@config_app.command("show")
def config_show(
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Path to a cell.yaml (default: config/cell.yaml)."),
    ] = None,
) -> None:
    """Validate the configuration and print it as YAML."""
    try:
        cfg = load_config(config)
    except ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None
    # The types-PyYAML stubs leave one safe_dump parameter partially unknown.
    dumped: str = yaml.safe_dump(  # pyright: ignore[reportUnknownMemberType]
        cfg.model_dump(mode="json"), sort_keys=False
    )
    typer.echo(dumped.rstrip())


def _runtime_settings() -> RuntimeSettings:
    try:
        return load_runtime_settings()
    except ConfigError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None


@plc_app.command("start")
def plc_start(
    allow_network: Annotated[
        bool,
        typer.Option(
            "--allow-network", help="Start even if a firewall rule exposes the runtime (unsafe)."
        ),
    ] = False,
) -> None:
    """Start the soft-PLC as a console process (applies config/runtime.yaml first)."""
    settings = _runtime_settings()
    try:
        pid = runtime.start(settings, allow_network=allow_network)
    except RuntimeError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_PLC_ERROR) from None
    typer.echo(f"soft-PLC running (pid {pid})")


@plc_app.command("unthrottle-ide")
def plc_unthrottle_ide() -> None:
    """Exempt the CODESYS IDE (and its simulation) from Windows timer throttling."""
    pids = runtime.unthrottle_ide()
    typer.echo(f"exempted: {', '.join(map(str, pids))}" if pids else "no CODESYS IDE running")


@plc_app.command("stop")
def plc_stop() -> None:
    """Stop the soft-PLC started by `airc plc start`."""
    typer.echo("soft-PLC stopped" if runtime.stop() else "soft-PLC was not running")


@plc_app.command("status")
def plc_status() -> None:
    """Show whether the soft-PLC process and its ports are up."""
    st = runtime.status(_runtime_settings())
    typer.echo(f"pid: {st.pid}  alive: {st.process_alive}")
    typer.echo(f"programming port open: {st.programming_port_open}")
    typer.echo(f"OPC UA port open: {st.opcua_port_open}")
    typer.echo(f"PackML state (GVL_Bridge.eState): {st.packml_state}")
    if st.main_task_period_ms is not None:
        typer.echo(f"MainTask period: {st.main_task_period_ms:.2f} ms (configured 4 ms)")


@plc_app.command("deploy")
def plc_deploy(
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Path to a cell.yaml (default: config/cell.yaml)."),
    ] = None,
) -> None:
    """Download the PLC application to the running soft-PLC and start it (takes minutes)."""
    try:
        cfg = load_config(config)
        log = runtime.deploy(_runtime_settings(), cfg.plc.project_file)
    except (ConfigError, RuntimeError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_PLC_ERROR) from None
    typer.echo(log.rstrip())


def _open_viewer(twin: Twin) -> "mujoco.viewer.Handle":
    """The MuJoCo viewer on the twin: 3D view only, with the parts and their defect marks.

    The side panels start hidden (Tab / Shift+Tab show them). The viewer shows geom groups 0-2
    by default (the cell and its showcase dressing); the parts and the defect marks live in
    their own groups.
    """
    import mujoco.viewer  # noqa: PLC0415 - GUI libraries only when asked for

    from airc.twin.scene import DEFECT_GROUP, PART_GROUP  # noqa: PLC0415

    handle = mujoco.viewer.launch_passive(
        twin.model, twin.data, show_left_ui=False, show_right_ui=False
    )
    with handle.lock():
        handle.opt.geomgroup[PART_GROUP] = 1
        handle.opt.geomgroup[DEFECT_GROUP] = 1
    return handle


@app.command("run")
def run_cell(  # noqa: PLR0913, PLR0917 - one parameter per command-line option
    scenario: Annotated[
        Path, typer.Option("--scenario", "-s", help="Scenario YAML (config/scenarios/...).")
    ] = Path("config/scenarios/p2_demo.yaml"),
    duration: Annotated[
        float | None, typer.Option("--duration", "-d", help="Seconds (default: the scenario's).")
    ] = None,
    viewer: Annotated[bool, typer.Option("--viewer", help="Open the MuJoCo viewer.")] = False,
    vision: Annotated[
        str,
        typer.Option(
            "--vision",
            help="Who answers captures: 'yoloe' (camera + YOLOE visual prompts, needs "
            "`airc vision export`) or 'oracle' (simulator ground truth).",
        ),
    ] = "oracle",
    decision: Annotated[
        str,
        typer.Option(
            "--decision",
            help="Quality decisions and alarm triage: 'thx02' (hosted API, config/cell.yaml "
            "decision block; optional key from the environment variable named there), "
            "'replay:<path>' (answer both from a recording) or 'off' (the PLC's fallback rule "
            "decides parts, the bridge's rule gives the alarm advice). Needs --vision yoloe.",
        ),
    ] = "off",
    record: Annotated[
        Path | None,
        typer.Option(
            "--record", help="Record a video of the run to this .mp4 file (rendered off-cycle)."
        ),
    ] = None,
    record_fps: Annotated[
        float, typer.Option("--record-fps", help="Frames per second of the video.")
    ] = 10.0,
    record_camera: Annotated[
        str, typer.Option("--record-camera", help="Scene camera to record.")
    ] = "cam_showcase",
    showcase: Annotated[
        bool | None,
        typer.Option(
            "--showcase/--plain",
            help="Visual-only dressing for the viewer and the video: stands, photo-eye bodies, "
            "the camera on its mast, a tiled floor and a sky (default: on with --viewer or "
            "--record). The inspection camera's images do not change.",
        ),
    ] = None,
) -> None:
    """Run the digital twin against the soft-PLC through the OPC UA bridge."""
    try:
        cfg = load_config()
        scen = Scenario.load(scenario)
        decision_cfg = _decision_config(cfg.decision, decision)
    except (ConfigError, OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None
    if vision not in ("oracle", "yoloe"):
        typer.echo("error: --vision oracle|yoloe", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR)
    if decision_cfg is not None and vision != "yoloe":
        typer.echo("error: --decision needs --vision yoloe (the oracle has no image)", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR)
    twin = Twin(
        cfg=TwinConfig.load(parts=scen.parts),
        bin_capacity=scen.bin_capacity,
        showcase=use_showcase(showcase, viewer=viewer, record=record),
    )
    client = BridgeClient(
        cfg.plc.opcua_endpoint, TagMap.load(), timeout_s=twin.cfg.bridge_timeout_s
    )
    try:
        decider = _decision_worker(decision_cfg, scen) if decision_cfg is not None else None
    except (OSError, ValueError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None
    recorder = _video_recorder(twin, record, record_fps, record_camera)
    worker = _vision_worker(twin, cfg.vision.min_confidence) if vision == "yoloe" else None
    runner = Runner(client, twin, scen, vision=worker, decision=decider, recorder=recorder)
    handle = None
    if viewer:
        handle = _open_viewer(twin)
        runner.after_cycle = handle.sync
    raise_priority()
    try:
        report = run_precise(runner.run(duration_s=duration or scen.duration_s))
    except KeyboardInterrupt:
        typer.echo("interrupted")
        raise typer.Exit(1) from None
    finally:
        if handle is not None:
            handle.close()
        if worker is not None:
            worker.close()
        if decider is not None:
            decider.close()
        if recorder is not None:  # closed by the runner already, unless it never started
            recorder.close()
            typer.echo(f"video: {recorder.frames_written} frames -> {record}")
    _print_report(report, decisions=decider is not None)


def use_showcase(choice: bool | None, *, viewer: bool, record: Path | None) -> bool:
    """Whether the twin gets the showcase dressing: as chosen, else with a viewer or a video."""
    return choice if choice is not None else viewer or record is not None


def _print_report(report: RunReport, *, decisions: bool) -> None:
    typer.echo(
        f"cycles {report.cycles}, overruns {report.overruns}, reconnects {report.reconnects}, "
        f"cycle {report.cycle_ms_mean:.1f} ms mean / {report.cycle_ms_p95:.1f} ms p95, "
        f"longest gap {report.max_gap_ms:.0f} ms"
    )
    typer.echo(
        f"parts spawned {report.spawned} (skipped {report.spawn_skipped}), captures "
        f"{report.captures}, bins {report.bin_counts}, emptied by the operator "
        f"{report.bins_emptied}, wrong bin {report.wrong_bin}, "
        f"missed {report.missed}, lost {report.lost}; quality (type bins = ok, Rework, Scrap) "
        f"right {report.quality_correct}, wrong {report.quality_wrong}"
    )
    if decisions:
        typer.echo(
            f"decisions requested {report.decision_requests}, answered {len(report.decisions)}, "
            f"written {report.decisions_written}, fallbacks {report.decision_fallbacks}, "
            f"dropped {report.decisions_dropped}, latency {report.decision_latency_ms_p50:.0f} ms "
            f"p50 / {report.decision_latency_ms_p95:.0f} ms p95"
        )
    typer.echo(
        f"alarm triage requested {report.triage_requests}, THX-02 {report.triage_ai}, "
        f"rule {report.triage_fallbacks}"
    )


def _decision_config(base: DecisionConfig, choice: str) -> DecisionConfig | None:
    """The ``decision`` block for ``--decision thx02|replay:<path>|off`` (``None``: off).

    Raises:
        ValueError: If the choice is unknown or the resulting block is invalid.
    """
    if choice == "off":
        return None
    if choice == "thx02":
        update: dict[str, object] = {"mode": "api"}
    elif choice.startswith("replay:") and len(choice) > len("replay:"):
        update = {"mode": "replay", "replay_file": Path(choice.removeprefix("replay:")).resolve()}
    else:
        msg = f"--decision thx02|replay:<path>|off, got {choice!r}"
        raise ValueError(msg)
    return DecisionConfig.model_validate(base.model_dump() | update)


def _decision_worker(cfg: DecisionConfig, scen: Scenario) -> DecisionWorker:
    """THX-02 (or its recording) in its own thread; the API key never leaves the environment."""
    run_id = f"{scen.name}-{time.strftime('%Y%m%dT%H%M%S')}"
    if cfg.mode == "api":
        key = "set" if os.environ.get(cfg.api_key_env) else "not set, free tier"
        typer.echo(f"decision: {cfg.model} at {cfg.base_url} (${cfg.api_key_env}: {key})")
    else:
        typer.echo(f"decision: replay of {cfg.replay_file}")
    return DecisionWorker(
        lambda: DecisionService.from_config(cfg, run_id=run_id, seed=scen.seed),
        deadline_s=cfg.deadline_s,
        triage_deadline_s=cfg.triage_deadline_s,
    )


def _video_recorder(twin: Twin, path: Path | None, fps: float, camera: str) -> Any:  # noqa: ANN401
    """The recorder for `--record` (None without it); a bad camera or path exits with code 2."""
    if path is None:
        return None
    from airc.video import VideoRecorder  # noqa: PLC0415 - OpenCV only when recording

    try:
        return VideoRecorder(twin, path, fps=fps, camera=camera)
    except (ValueError, OSError, RuntimeError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None


class _Ready(Protocol):
    ready: threading.Event


def _wait_for_vision(worker: _Ready, timeout_s: float = VISION_WARMUP_S) -> bool:
    """Wait until the detector is loaded, so the first part is answered before its deadline."""
    typer.echo("loading the detector ...")
    if worker.ready.wait(timeout_s):
        return True
    typer.echo(f"vision not ready after {timeout_s:.0f} s: the first captures may go unanswered")
    return False


def _vision_worker(twin: Twin, min_confidence: float) -> "VisionWorker":
    """Camera + YOLOE (visual prompts) on OpenVINO, in its own thread."""
    from airc.twin.catalogue import PartCatalogue  # noqa: PLC0415
    from airc.vision import models  # noqa: PLC0415
    from airc.vision.detector import LabelMap, OpenVinoDetector  # noqa: PLC0415

    labels = LabelMap.for_slugs(PartCatalogue.load())
    worker = VisionWorker(
        twin,
        lambda: OpenVinoDetector(models.yoloe_dir("visual"), labels),
        min_confidence=min_confidence,
    )
    _wait_for_vision(worker)  # the first part must not wait for the model to load
    return worker


@app.command("calibrate")
def calibrate_camera(
    poses: Annotated[int, typer.Option(help="Checkerboard views.")] = 15,
    seed: Annotated[int, typer.Option(help="Seed of the board poses.")] = 7,
    out: Annotated[Path, typer.Option(help="Calibration study (JSON).")] = Path(
        "experiments/results/calibration.json"
    ),
    model: Annotated[Path, typer.Option(help="Calibrated camera for the vision service.")] = Path(
        "config/calibration/cam_inspect.json"
    ),
) -> None:
    """Calibrate the inspection camera with a checkerboard and compare with the exact camera."""
    from airc.vision.calibration import compare, run_calibration  # noqa: PLC0415 - OpenCV
    from airc.vision.camera import CameraModel  # noqa: PLC0415

    twin = Twin()
    truth = CameraModel.from_mujoco(twin.model, twin.data, "cam_inspect")
    try:
        cal = run_calibration(twin, poses=poses, seed=seed)
    except RuntimeError as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(1) from None
    report = compare(cal.camera, truth)
    study = {
        "command": f"airc calibrate --poses {poses} --seed {seed}",
        "seed": seed,
        "poses": poses,
        "views": cal.views,
        "rms_px": round(cal.rms_px, 4),
        "distortion": [round(float(d), 6) for d in cal.dist],
        "focal_error_pct": round(report.focal_error_pct, 4),
        "principal_point_error_px": round(report.principal_point_error_px, 3),
        "position_error_mm": round(report.position_error_mm, 3),
        "rotation_error_deg": round(report.rotation_error_deg, 4),
        "k_calibrated": cal.camera.k.round(3).tolist(),
        "k_true": truth.k.round(3).tolist(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(study, indent=2) + "\n", encoding="utf-8")
    cal.camera.save(model, note=f"airc calibrate --poses {poses} --seed {seed}")
    typer.echo(
        f"{cal.views} views, RMS {cal.rms_px:.3f} px, focal error {report.focal_error_pct:+.3f} %, "
        f"position error {report.position_error_mm:.2f} mm, rotation error "
        f"{report.rotation_error_deg:.3f} deg -> {out}, {model}"
    )


vision_app = typer.Typer(help="Detectors: export to OpenVINO.", no_args_is_help=True)
app.add_typer(vision_app, name="vision")


@vision_app.command("export")
def vision_export(
    prompts: Annotated[
        str,
        typer.Option(
            help="YOLOE prompts: 'visual' (example renders, default), 'classes' (text, the 3 "
            "parts) or 'candidates' (text, all)."
        ),
    ] = "visual",
    precision: Annotated[str, typer.Option(help="fp32 or fp16.")] = "fp32",
) -> None:
    """Download the weights and export YOLOE-26 (with prompts) and YOLO26 to OpenVINO."""
    from airc.twin.catalogue import PartCatalogue  # noqa: PLC0415
    from airc.vision import models  # noqa: PLC0415

    if prompts not in ("visual", "classes", "candidates") or precision not in ("fp32", "fp16"):
        typer.echo("error: --prompts visual|classes|candidates, --precision fp32|fp16", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR)
    cat = PartCatalogue.load()
    parts = cat.classes if prompts == "classes" else cat.candidates
    prec: models.Precision = "fp16" if precision == "fp16" else "fp32"
    if prompts == "visual":
        yoloe = models.export_yoloe_visual([p.slug for p in cat.classes], prec)
    else:
        yoloe = models.export_yoloe([p.prompt for p in parts], prompts, prec)
    coco = models.export_coco(prec)
    typer.echo(f"exported {yoloe} and {coco}")


eval_app = typer.Typer(help="Benchmarks against simulator ground truth.", no_args_is_help=True)
app.add_typer(eval_app, name="eval")


@eval_app.command("vision")
def eval_vision(  # noqa: PLR0913, PLR0917 - one parameter per CLI option
    detector: Annotated[
        str,
        typer.Option(
            help="yoloe-visual (the cell's), yoloe (text prompts), yolo26 (COCO) or oracle "
            "(true masks)."
        ),
    ] = "yoloe-visual",
    prompts: Annotated[
        str, typer.Option(help="Text prompt set of --detector yoloe: 'classes' or 'candidates'.")
    ] = "classes",
    seed: Annotated[int, typer.Option(help="Dataset seed (tuning 300, test 301).")] = 300,
    frames: Annotated[int, typer.Option(help="Rendered frames.")] = 200,
    tilt: Annotated[
        float | None, typer.Option(help="Camera tilt in degrees (default: config/twin.yaml).")
    ] = None,
    classes: Annotated[
        str | None,
        typer.Option(help="Candidate slugs as the classes, comma-separated (default: parts.yaml)."),
    ] = None,
    device: Annotated[str, typer.Option(help="OpenVINO device.")] = "intel:cpu",
    quarter_turns: Annotated[
        int,
        typer.Option(help="Turn the window counter-clockwise (1: far end of the belt at the top)."),
    ] = 0,
    out: Annotated[
        Path | None,
        typer.Option(help="Result JSON (default: experiments/results/vision_<detector>_<seed>)."),
    ] = None,
) -> None:
    """Benchmark a zero-shot detector on rendered frames of the window around PE1."""
    from airc.evaluation.dataset import render_dataset  # noqa: PLC0415 - rendering, models
    from airc.evaluation.vision_eval import (  # noqa: PLC0415
        DETECTORS,
        OracleDetector,
        evaluate,
        make_detector,
    )
    from airc.twin.config import TwinConfig  # noqa: PLC0415
    from airc.vision.detector import ModelsMissingError  # noqa: PLC0415

    if detector not in DETECTORS or prompts not in ("classes", "candidates") or frames < 1:
        typer.echo(
            f"error: --detector {'|'.join(DETECTORS)}, --prompts classes|candidates, --frames >= 1",
            err=True,
        )
        raise typer.Exit(EXIT_CONFIG_ERROR)
    slugs = [s.strip() for s in classes.split(",")] if classes else None
    try:
        cfg = TwinConfig.load(parts="catalogue", classes=slugs)
        if tilt is not None:
            cfg = cfg.with_camera_tilt(tilt)
        det = make_detector(detector, prompts, cfg, device=device, quarter_turns=quarter_turns)
    except (KeyError, ValueError, ModelsMissingError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None
    hook = det.see if isinstance(det, OracleDetector) else None
    result = evaluate(det, render_dataset(seed, frames, cfg), frame_hook=hook)
    command = f"airc eval vision --detector {detector} --prompts {prompts} --seed {seed} " + (
        f"--frames {frames}"
        + (f" --tilt {tilt:g}" if tilt is not None else "")
        + (f" --classes {classes}" if classes else "")
        + (f" --quarter-turns {quarter_turns}" if quarter_turns else "")
    )
    record: dict[str, Any] = {
        "command": command,
        "seed": seed,
        "device": device,
        "camera": "exact",
        "quarter_turns": quarter_turns,
        **result,
    }
    path = out if out is not None else Path(f"experiments/results/vision_{detector}_{seed}.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    typer.echo(
        f"{detector}: mAP@0.5 {record['mAP50']}, pose {record['pose_mm']['mean']} mm mean, "
        f"latency {record['latency_ms']['p50']} ms p50 -> {path}"
    )


QUALITY_DEADLINE_S = 120.0  # per part: the benchmark waits out the rate limit, no fallback
QUALITY_TIMEOUT_S = 10.0  # per HTTP call: the benchmark measures judgement, not latency


@eval_app.command("quality")
def eval_quality(  # noqa: PLR0913, PLR0917 - one parameter per CLI option
    seed: Annotated[int, typer.Option(help="Sample seed (prompt tuning 400, test 401).")] = 401,
    parts: Annotated[int, typer.Option(help="Rendered parts (ok/rework/scrap in thirds).")] = 60,
    replay: Annotated[
        Path | None,
        typer.Option(help="Answer from this recording instead of calling the THX-02 API."),
    ] = None,
    detector: Annotated[
        str, typer.Option(help="yoloe-visual (the cell's, gives the crop box) or oracle.")
    ] = "yoloe-visual",
    device: Annotated[str, typer.Option(help="OpenVINO device.")] = "intel:cpu",
    out: Annotated[
        Path | None,
        typer.Option(help="Result JSON (default: experiments/results/quality_thx02_<seed>.json)."),
    ] = None,
) -> None:
    """Ask THX-02 about rendered ok/rework/scrap parts and score its quality answers.

    Live, every exchange is recorded next to the result (``<out>.jsonl``) so the evaluation can
    be replayed offline with ``--replay``.
    """
    import asyncio  # noqa: PLC0415

    from airc.evaluation.metrics import percentile_summary  # noqa: PLC0415
    from airc.evaluation.quality_eval import (  # noqa: PLC0415 - rendering, models
        api_latencies,
        ask_all,
        render_quality_samples,
        score,
    )
    from airc.evaluation.vision_eval import json_ready, make_detector  # noqa: PLC0415
    from airc.vision.detector import ModelsMissingError  # noqa: PLC0415

    if detector not in ("yoloe-visual", "oracle") or parts < 1:
        typer.echo("error: --detector yoloe-visual|oracle, --parts >= 1", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR)
    path = out if out is not None else Path(f"experiments/results/quality_thx02_{seed}.json")
    recording = path.with_suffix(".jsonl")
    try:
        base = load_config().decision
        choice = f"replay:{replay}" if replay is not None else "thx02"
        cfg = _decision_config(base, choice)
        assert cfg is not None
        if cfg.mode == "api":
            cfg = cfg.model_copy(
                update={
                    "record_dir": recording.parent,
                    "request_timeout_s": max(cfg.request_timeout_s, QUALITY_TIMEOUT_S),
                }
            )
        twin_cfg = TwinConfig.load(parts="catalogue")
        det = None if detector == "oracle" else make_detector(detector, "", twin_cfg, device=device)
    except (ConfigError, OSError, ValueError, ModelsMissingError) as exc:
        typer.echo(f"error: {exc}", err=True)
        raise typer.Exit(EXIT_CONFIG_ERROR) from None
    if cfg.mode == "api":
        recording.unlink(missing_ok=True)  # a fresh recording for a fresh live run
        key = "set" if os.environ.get(cfg.api_key_env) else "not set, free tier"
        typer.echo(
            f"asking {cfg.model} at {cfg.base_url} (${cfg.api_key_env}: {key}), at most "
            f"{cfg.rate_limit_per_min:g} decisions/min; recording -> {recording}"
        )
    names = [c.name for c in twin_cfg.parts.classes]
    service = DecisionService.from_config(cfg, run_id=recording.stem, seed=seed)

    async def ask() -> Any:  # noqa: ANN401 - the outcomes
        try:
            samples = render_quality_samples(seed, parts, twin_cfg, det)
            return await ask_all(service, samples, names, QUALITY_DEADLINE_S)
        finally:
            await service.aclose()

    started = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    outcomes = asyncio.run(ask())
    command = f"airc eval quality --seed {seed} --parts {parts} --detector {detector}" + (
        f" --replay {replay.as_posix()}" if replay is not None else ""
    )
    record: dict[str, Any] = {
        "command": command,
        "seed": seed,
        "parts": parts,
        "detector": detector,
        "classes": names,
        "mode": cfg.mode,
        "model": cfg.model,
        "started": started,
        "recording": (replay if replay is not None else recording).as_posix(),
        "references": sorted(load_references(cfg.reference_dir)),
        **score(outcomes),
        "api_latency_ms": percentile_summary(
            api_latencies(replay or recording, [o.part_id for o in outcomes if o.predicted])
        ),
        "outcomes": [
            {
                "part_id": o.part_id,
                "cls": o.cls,
                "quality": o.quality,
                "detected_cls": o.detected_cls,
                "predicted": o.predicted,
                "quality_prob": o.quality_prob,
                "reason": o.reason,
            }
            for o in outcomes
        ],
    }
    record = json_ready(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    typer.echo(
        f"THX-02 quality: accuracy {record['accuracy']} ({record['answered']}/{record['asked']} "
        f"answered), confusion {record['confusion']['matrix']} -> {path}"
    )
