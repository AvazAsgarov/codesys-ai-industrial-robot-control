"""DecisionService.triage: alarm advice from THX-02, its fallback, recording and replay."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from airc.bridge.messages import AlarmId, PackMLState, TriageAdvice
from airc.common.config import DecisionConfig
from airc.decision.ratelimit import TokenBucket
from airc.decision.recorder import Recorder, ReplaySource
from airc.decision.service import DecisionService
from airc.decision.thx02 import Thx02Client
from airc.decision.triage import ADVICE_CRITERIA, TRIAGE_QUESTION, TriageContext
from tests.unit.decision.conftest import BASE_URL, FakeSleep, answer, transport

API = DecisionConfig(mode="api", base_url=BASE_URL, triage_deadline_s=3.0)


def _ctx(alarm: AlarmId = AlarmId.DOOR_OPEN, events: tuple[str, ...] = ()) -> TriageContext:
    return TriageContext(
        alarm=alarm,
        state=PackMLState.ABORTED,
        mode=1,
        error_active=False,
        critical_active=True,
        pick_step=3,
        worst_joint=1,
        following_error_deg=(0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
        events=events,
        bridge_gap_ms=20.0,
        bridge_reconnects=0,
    )


def triage_answer(choice: str = "close_door", p: float = 0.8) -> dict[str, object]:
    rest = (1.0 - p) / (len(ADVICE_CRITERIA) - 1)
    return {
        "model": "THX-02",
        "answers": {
            TRIAGE_QUESTION: {
                "type": "choice",
                "choice": choice,
                "confidence": 0.7,
                "probabilities": {k: (p if k == choice else rest) for k in ADVICE_CRITERIA},
            }
        },
        "latency_ms": 80.0,
    }


def _service(handler, cfg: DecisionConfig = API, **kw) -> DecisionService:
    client = Thx02Client(cfg.base_url, transport=transport(handler), sleep=FakeSleep())
    return DecisionService(cfg, client=client, **kw)


def test_triage_from_the_api_is_recorded(tmp_path: Path):
    sent: list[dict[str, object]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json=triage_answer("close_door", 0.83))

    path = tmp_path / "r.jsonl"
    t = asyncio.run(_service(handler, recorder=Recorder(path, run_id="t")).triage(_ctx()))
    assert t.ai is True
    assert t.alarm == AlarmId.DOOR_OPEN
    assert t.advice is TriageAdvice.CLOSE_DOOR
    assert t.confidence == pytest.approx(0.83)
    assert t.reason is None
    assert "images" not in sent[0]
    line = json.loads(path.read_text(encoding="utf-8"))
    assert line["kind"] == "triage"
    assert line["part_id"] == AlarmId.DOOR_OPEN  # the subject of a triage record is the alarm
    assert line["response"]["answers"][TRIAGE_QUESTION]["choice"] == "close_door"


def test_triage_costs_one_decision_of_the_shared_budget(fake_sleep: FakeSleep):
    starts: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        starts.append(fake_sleep.now)
        body = json.loads(request.content)
        if TRIAGE_QUESTION in body["questions"]:
            return httpx.Response(200, json=triage_answer())
        return httpx.Response(200, json=answer())

    bucket = TokenBucket(60.0, burst=2.0, clock=fake_sleep.clock, sleep=fake_sleep)

    async def scenario():
        svc = _service(handler, limiter=bucket)
        await svc.triage(_ctx())  # 1 token
        await svc.triage(_ctx())  # 1 token: the burst of 2 is used up
        await svc.triage(_ctx())  # waits 1 s for one token at 60 per minute

    asyncio.run(scenario())
    assert starts == pytest.approx([0.0, 0.0, 1.0])


def test_triage_deadline_falls_back_to_the_rule():
    async def handler(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(5.0)
        return httpx.Response(200, json=triage_answer())

    cfg = DecisionConfig(mode="api", base_url=BASE_URL, triage_deadline_s=0.05)
    t = asyncio.run(_service(handler, cfg).triage(_ctx(AlarmId.BIN_FULL)))
    assert t.ai is False
    assert t.advice is TriageAdvice.EMPTY_BIN
    assert t.confidence == 1.0
    assert t.reason == "deadline"


def test_triage_error_falls_back_with_the_reason():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(500, json={"error": {"type": "server", "message": "boom"}})

    t = asyncio.run(_service(handler).triage(_ctx(AlarmId.VACUUM_LOST)))
    assert t.ai is False
    assert t.advice is TriageAdvice.CHECK_GRIPPER
    assert t.reason is not None
    assert t.reason.startswith("error")


def test_triage_mode_off_never_calls_the_api():
    def handler(request: httpx.Request) -> httpx.Response:
        raise AssertionError("mode off must not call the API")

    t = asyncio.run(_service(handler, DecisionConfig(mode="off")).triage(_ctx(AlarmId.ESTOP)))
    assert (t.ai, t.advice, t.reason) == (False, TriageAdvice.RELEASE_ESTOP, "mode off")


def test_triage_replay(tmp_path: Path):
    path = tmp_path / "run.jsonl"

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=triage_answer("check_robot", 0.61))

    async def live():
        svc = _service(handler, recorder=Recorder(path, run_id="r"))
        return await svc.triage(_ctx(AlarmId.CONVEYOR_ERROR, events=("-0.50 s state EXECUTE",)))

    first = asyncio.run(live())

    def replay() -> DecisionService:  # each replayed run loads the recording
        cfg = DecisionConfig(mode="replay", replay_file=path)
        return DecisionService(cfg, replay=ReplaySource.load(path))

    same = asyncio.run(replay().triage(_ctx(AlarmId.CONVEYOR_ERROR, ("-0.50 s state EXECUTE",))))
    # another run: the event times differ, so the request hash does not match; the alarm does
    ctx = _ctx(AlarmId.CONVEYOR_ERROR, ("-0.70 s state EXECUTE",))
    other = asyncio.run(replay().triage(ctx))
    missing = asyncio.run(replay().triage(_ctx(AlarmId.ESTOP)))
    for t in (same, other):
        assert (t.ai, t.advice, t.confidence) == (True, first.advice, first.confidence)
    assert first.advice is TriageAdvice.CHECK_ROBOT
    assert (missing.ai, missing.advice, missing.reason) == (
        False,
        TriageAdvice.RELEASE_ESTOP,
        "not recorded",
    )
