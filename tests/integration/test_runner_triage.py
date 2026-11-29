"""Alarm triage in the runner, against the in-process fake PLC (no network, no render).

The tests drive the PLC's PackML state and alarm summary over OPC UA as the soft-PLC would and
check what the runner writes to ``GVL_Bridge.stTriage``: one advice per alarm episode, the
bridge's rule when THX-02 is off or late, and never a longer bridge cycle.
"""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from airc.bridge.client import BridgeClient
from airc.bridge.messages import AlarmId, PackMLState, TriageAdvice
from airc.bridge.tags import TagMap
from airc.common.config import DecisionConfig
from airc.decision.recorder import Recorder, ReplaySource
from airc.decision.result import Decision
from airc.decision.service import DecisionService, PartRequest
from airc.decision.thx02 import Thx02Client
from airc.decision.triage import ADVICE_CRITERIA, TRIAGE_QUESTION, Triage, TriageContext
from airc.decision.worker import DecisionBackend, DecisionWorker
from airc.runner import Runner, RunReport, run_precise
from airc.twin.scenario import Fault, Scenario
from airc.twin.twin import Twin
from tests.integration.fake_plc import FakePlc, free_port

NO_SPAWN = Scenario.model_validate(
    {"name": "test", "seed": 1, "spawn": {"pitch_mm": 1e9, "jitter_mm": 0}}
)
EXECUTE = int(PackMLState.EXECUTE)
Step = tuple[float, dict[str, Any]]  # (seconds after the previous step, tag values)


@dataclass
class FakeTriageService:
    """Answers each triage with ``advice`` after ``delay_s`` (``blocking``: sleeps the thread)."""

    advice: TriageAdvice = TriageAdvice.CHECK_ROBOT
    delay_s: float = 0.0
    blocking: bool = False
    contexts: list[TriageContext] = field(default_factory=list[TriageContext])

    async def decide(self, part: PartRequest, *, deadline_s: float | None = None) -> Decision:
        raise AssertionError("no parts in these tests")

    async def triage(self, ctx: TriageContext, *, deadline_s: float | None = None) -> Triage:
        self.contexts.append(ctx)
        if self.blocking:
            time.sleep(self.delay_s)
        else:
            await asyncio.sleep(self.delay_s)
        return Triage(ctx.alarm, self.advice, 0.6, ai=True, latency_ms=self.delay_s * 1000.0)

    async def aclose(self) -> None:
        pass


@dataclass(frozen=True)
class Written:
    seq: int
    alarm: int
    advice: int
    confidence: float
    ai: bool


def _triages(plc: FakePlc) -> list[Written]:
    """Every triage message the runner wrote, from the server's write log (seq last)."""
    out: list[Written] = []
    current: dict[str, Any] = {}
    for name, value in plc.write_values:
        if name.startswith("triage."):
            current[name.removeprefix("triage.")] = value
        if name == "triage.seq":
            out.append(Written(**current))
            current = {}
    return out


async def _drive(  # noqa: PLR0913 - the test knobs
    plc: FakePlc,
    steps: list[Step],
    tail_s: float,
    *,
    factory: Callable[[], DecisionBackend] | None = None,
    triage_deadline_s: float = 3.0,
    scenario: Scenario = NO_SPAWN,
) -> RunReport:
    """Run the runner while ``steps`` change the PLC; ``tail_s`` more after the last step."""
    worker = (
        DecisionWorker(factory, deadline_s=2.5, triage_deadline_s=triage_deadline_s)
        if factory is not None
        else None
    )
    try:
        await plc.set("state", EXECUTE)
        client = BridgeClient(plc.endpoint, TagMap.load())
        runner = Runner(client, Twin(), scenario, decision=worker)
        duration = 0.3 + sum(d for d, _ in steps) + tail_s
        task = asyncio.create_task(runner.run(duration_s=duration))
        await asyncio.sleep(0.3)  # the runner sees Execute first
        for delay, values in steps:
            await asyncio.sleep(delay)
            for name, value in values.items():
                await plc.set(name, value)
        return await task
    finally:
        if worker is not None:
            worker.close()


def _run(  # noqa: PLR0913 - the test knobs
    steps: list[Step],
    tail_s: float = 0.3,
    factory: Callable[[], DecisionBackend] | None = None,
    triage_deadline_s: float = 3.0,
    *,
    precise: bool = False,
    scenario: Scenario = NO_SPAWN,
    plc_tags: TagMap | None = None,
) -> tuple[RunReport, list[Written]]:
    async def main() -> tuple[RunReport, list[Written]]:
        plc = FakePlc(free_port(), plc_tags if plc_tags is not None else TagMap.load())
        await plc.start()
        try:
            report = await _drive(
                plc,
                steps,
                tail_s,
                factory=factory,
                triage_deadline_s=triage_deadline_s,
                scenario=scenario,
            )
            return report, _triages(plc)
        finally:
            await plc.stop()

    return run_precise(main()) if precise else asyncio.run(main())


def _abort(alarm: AlarmId) -> dict[str, Any]:
    return {
        "diag.newest_alarm": int(alarm),
        "diag.critical_active": True,
        "state": int(PackMLState.ABORTING),
    }


def test_one_rule_advice_per_alarm_episode_with_the_service_off() -> None:
    report, written = _run(
        [
            (0.0, _abort(AlarmId.ESTOP)),
            (0.2, {"state": int(PackMLState.ABORTED)}),
            (0.2, {"diag.critical_active": False}),  # E-stop released and acknowledged
            (0.2, {"state": EXECUTE}),  # the episode ends in Execute
            (0.2, _abort(AlarmId.ESTOP)),  # pressed again: same alarm id, a new episode
            (0.2, {"state": int(PackMLState.ABORTED)}),
        ]
    )
    assert written == [
        Written(1, int(AlarmId.ESTOP), int(TriageAdvice.RELEASE_ESTOP), 1.0, ai=False),
        Written(2, int(AlarmId.ESTOP), int(TriageAdvice.RELEASE_ESTOP), 1.0, ai=False),
    ]
    assert (report.triage_requests, report.triage_ai, report.triage_fallbacks) == (2, 0, 2)


def test_an_alarm_that_recurs_before_execute_is_triaged_again() -> None:
    report, written = _run(
        [
            (0.0, _abort(AlarmId.ESTOP)),
            (0.2, {"state": int(PackMLState.ABORTED)}),
            (0.2, {"diag.critical_active": False}),  # released and acknowledged: advice consumed
            (0.2, {"diag.critical_active": True}),  # pressed again while still Aborted
        ]
    )
    assert [(w.seq, w.alarm) for w in written] == [(1, int(AlarmId.ESTOP)), (2, int(AlarmId.ESTOP))]
    assert report.triage_requests == 2


def test_an_operator_suspend_is_not_triaged() -> None:
    _, written = _run(
        [
            (0.0, {"diag.newest_alarm": int(AlarmId.PART_MISSED)}),  # unacknowledged warning
            (0.2, {"state": int(PackMLState.SUSPENDING)}),  # operator Suspend, no bin full
            (0.2, {"state": int(PackMLState.SUSPENDED)}),
        ]
    )
    assert written == []


def _bin_full_then_operator_suspend(scenario: Scenario = NO_SPAWN) -> list[Written]:
    _, written = _run(
        [
            (0.0, {"diag.newest_alarm": int(AlarmId.BIN_FULL)}),
            (0.0, {"state": int(PackMLState.SUSPENDED)}),
            (0.2, {"state": EXECUTE}),  # bin emptied: the episode ends
            (0.3, {"state": int(PackMLState.SUSPENDING)}),  # BinFull is still the newest alarm
            (0.2, {"state": int(PackMLState.SUSPENDED)}),
        ],
        scenario=scenario,
    )
    return written


def test_a_stale_bin_full_is_not_triaged_on_an_operator_suspend() -> None:
    written = _bin_full_then_operator_suspend()
    assert [w.alarm for w in written] == [int(AlarmId.BIN_FULL)]


def test_a_bin_that_fills_again_is_triaged_again() -> None:
    # the runner reports bin 0 full from 0.6 s (while executing) until after the second suspend
    full = NO_SPAWN.model_copy(
        update={
            "faults": (
                Fault.model_validate(
                    {"at_s": 0.6, "kind": "block_bin", "duration_s": 1.0, "target": 0}
                ),
            )
        }
    )
    written = _bin_full_then_operator_suspend(full)
    assert [(w.seq, w.alarm) for w in written] == [
        (1, int(AlarmId.BIN_FULL)),
        (2, int(AlarmId.BIN_FULL)),
    ]


def test_no_triage_is_asked_once_the_plc_has_no_st_triage() -> None:
    full = TagMap.load()
    old = TagMap(  # a PLC application built before alarm triage
        namespace_prefix=full.namespace_prefix,
        tags={k: v for k, v in full.tags.items() if not k.startswith("triage.")},
    )
    service = FakeTriageService(delay_s=0.05)
    report, written = _run(
        [
            (0.0, _abort(AlarmId.ESTOP)),  # asked: the runner learns at the write
            (0.3, {"diag.newest_alarm": int(AlarmId.DOOR_OPEN)}),  # not asked any more
        ],
        factory=lambda: service,
        plc_tags=old,
    )
    assert written == []
    assert [c.alarm for c in service.contexts] == [AlarmId.ESTOP]
    assert report.triage_requests == 1


def test_only_alarm_stops_are_triaged_and_a_new_alarm_is_triaged_again() -> None:
    _, written = _run(
        [
            (0.0, {"diag.newest_alarm": int(AlarmId.PART_MISSED)}),  # warning: keeps executing
            (0.2, {"state": int(PackMLState.STOPPING)}),  # operator Stop, no alarm active
            (0.2, {"state": int(PackMLState.STOPPED)}),
            (0.2, {"state": EXECUTE}),
            (0.2, {"diag.newest_alarm": int(AlarmId.BIN_FULL)}),  # warning that suspends
            (0.0, {"state": int(PackMLState.SUSPENDED)}),
            (0.2, {"state": EXECUTE}),
            (0.2, _abort(AlarmId.ESTOP)),
            (0.2, {"diag.newest_alarm": int(AlarmId.DOOR_OPEN)}),  # a second cause while aborted
        ]
    )
    assert [(w.alarm, w.advice) for w in written] == [
        (int(AlarmId.BIN_FULL), int(TriageAdvice.EMPTY_BIN)),
        (int(AlarmId.ESTOP), int(TriageAdvice.RELEASE_ESTOP)),
        (int(AlarmId.DOOR_OPEN), int(TriageAdvice.CLOSE_DOOR)),
    ]
    assert [w.seq for w in written] == [1, 2, 3]


def test_an_error_alarm_is_triaged_once_while_the_cell_stops() -> None:
    report, written = _run(
        [
            (0.0, {"diag.newest_alarm": int(AlarmId.VACUUM_NO_GRIP), "diag.error_active": True}),
            (0.1, {"state": int(PackMLState.STOPPING)}),  # the state follows the alarm
            (0.2, {"state": int(PackMLState.STOPPED)}),
        ]
    )
    assert [(w.alarm, w.advice) for w in written] == [
        (int(AlarmId.VACUUM_NO_GRIP), int(TriageAdvice.CHECK_GRIPPER))
    ]
    assert report.triage_requests == 1


def test_thx02_advice_is_written_with_its_confidence() -> None:
    service = FakeTriageService(advice=TriageAdvice.CHECK_ROBOT, delay_s=0.1)
    report, written = _run(
        [(0.0, _abort(AlarmId.FOLLOWING_ERROR_FAULT) | {"diag.worst_joint": 3})],
        tail_s=0.5,
        factory=lambda: service,
    )
    assert len(written) == 1
    w = written[0]
    assert (w.alarm, w.advice, w.ai) == (7, int(TriageAdvice.CHECK_ROBOT), True)
    assert abs(w.confidence - 0.6) < 1e-6
    assert (report.triage_requests, report.triage_ai, report.triage_fallbacks) == (1, 1, 0)
    [ctx] = service.contexts
    assert ctx.alarm == AlarmId.FOLLOWING_ERROR_FAULT
    assert ctx.state == PackMLState.ABORTING
    assert ctx.critical_active
    assert ctx.worst_joint == 3
    assert any("FollowingErrorFault" in e for e in ctx.events)
    assert any("EXECUTE" in e for e in ctx.events)
    assert ctx.bridge_gap_ms < 200.0


def test_late_thx02_gives_the_rule_and_never_delays_the_cycle() -> None:
    # the service blocks its thread for 1.2 s; the runner stops waiting at 0.2 + 0.5 s grace
    service = FakeTriageService(advice=TriageAdvice.CALL_MAINTENANCE, delay_s=1.2, blocking=True)
    report, written = _run(
        [(0.0, _abort(AlarmId.DOOR_OPEN))],
        tail_s=1.5,
        factory=lambda: service,
        triage_deadline_s=0.2,
        precise=True,
    )
    assert written == [
        Written(1, int(AlarmId.DOOR_OPEN), int(TriageAdvice.CLOSE_DOOR), 1.0, ai=False)
    ]  # the late AI answer is dropped: one advice per episode
    assert (report.triage_requests, report.triage_ai, report.triage_fallbacks) == (1, 0, 1)
    assert report.max_gap_ms < 100.0


def _triage_response(choice: str) -> dict[str, Any]:
    return {
        "model": "THX-02",
        "answers": {
            TRIAGE_QUESTION: {
                "type": "choice",
                "choice": choice,
                "confidence": 0.5,
                "probabilities": {k: (0.65 if k == choice else 0.05) for k in ADVICE_CRITERIA},
            }
        },
    }


def test_replay_answers_triage_from_the_recording(tmp_path: Path) -> None:
    path = tmp_path / "run.jsonl"
    calls: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(200, json=_triage_response("check_bridge"))

    api = DecisionConfig(mode="api", base_url="https://thx.test")

    def live() -> DecisionService:
        client = Thx02Client(api.base_url, transport=httpx.MockTransport(handler))
        return DecisionService(api, client=client, recorder=Recorder(path, run_id="live"))

    def replayed() -> DecisionService:
        cfg = DecisionConfig(mode="replay", replay_file=path)
        return DecisionService(cfg, replay=ReplaySource.load(path))

    steps: list[Step] = [(0.0, _abort(AlarmId.BRIDGE_LOST))]
    _, first = _run(steps, tail_s=0.5, factory=live)
    _, again = _run(steps, tail_s=0.5, factory=replayed)
    assert len(calls) == 1  # the replay never calls the API
    expected = (int(AlarmId.BRIDGE_LOST), int(TriageAdvice.CHECK_BRIDGE), True)
    assert [(w.alarm, w.advice, w.ai) for w in first] == [expected]
    assert [(w.alarm, w.advice, w.ai) for w in again] == [expected]
    assert abs(again[0].confidence - 0.65) < 1e-6
