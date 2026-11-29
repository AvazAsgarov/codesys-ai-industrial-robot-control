"""Alarm triage: PLC mirrors, rule fallback, THX-02 request and answer (no network)."""

import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from airc.bridge.messages import (
    ALARM_DEFS,
    AlarmId,
    PackMLState,
    TriageAdvice,
    TriageMsg,
)
from airc.decision.thx02 import Thx02ResponseError
from airc.decision.triage import (
    ADVICE_BY_KEY,
    ADVICE_CRITERIA,
    TRIAGE_QUESTION,
    TriageContext,
    build_triage_request,
    fallback_triage,
    parse_triage_response,
    rule_advice,
)

REPO = Path(__file__).resolve().parents[3]
TYPES = REPO / "plc" / "src" / "Types"


def _plc_enum(name: str) -> dict[str, int]:
    text = (TYPES / f"{name}.st").read_text(encoding="utf-8")
    return {k: int(v) for k, v in re.findall(r"(\w+) := (\d+)", text)}


BASE = TriageContext(
    alarm=AlarmId.ESTOP,
    state=PackMLState.ABORTING,
    mode=1,
    error_active=False,
    critical_active=True,
    pick_step=7,
    worst_joint=3,
    following_error_deg=(0.1, 0.2, 1.5, 0.0, 0.0, 0.0),
    events=("-1.20 s state EXECUTE", "0.00 s alarm EStop (Critical)"),
    bridge_gap_ms=20.0,
    bridge_reconnects=0,
)


def _ctx(**kw: object) -> TriageContext:
    return replace(BASE, **kw)


def test_alarm_ids_mirror_the_plc_enum() -> None:
    assert {a.plc_name: a.value for a in AlarmId} == _plc_enum("E_AlarmId")


def test_alarm_classes_mirror_the_plc_definitions() -> None:
    text = (REPO / "plc" / "src" / "Config" / "GVL_AlarmDefs.st").read_text(encoding="utf-8")
    classes = re.findall(r"eClass := E_AlarmClass\.(\w+)", text)
    assert [ALARM_DEFS[a][0].name.title() for a in AlarmId] == classes


def test_triage_advice_values_are_the_fixed_interface() -> None:
    assert {a.plc_name: a.value for a in TriageAdvice} == {
        "None": 0,
        "ReleaseEStop": 1,
        "CloseDoor": 2,
        "CheckBridge": 3,
        "EmptyBin": 4,
        "CheckGripper": 5,
        "CheckVision": 6,
        "CheckRobot": 7,
        "CallMaintenance": 8,
    }
    path = TYPES / "E_TriageAdvice.st"
    if path.exists():  # added by the PLC branch: it must match
        assert _plc_enum("E_TriageAdvice") == {a.plc_name: a.value for a in TriageAdvice}


@pytest.mark.parametrize(
    ("alarm", "advice"),
    [
        (AlarmId.ESTOP, TriageAdvice.RELEASE_ESTOP),
        (AlarmId.DOOR_OPEN, TriageAdvice.CLOSE_DOOR),
        (AlarmId.BRIDGE_LOST, TriageAdvice.CHECK_BRIDGE),
        (AlarmId.FEEDBACK_STALE, TriageAdvice.CHECK_BRIDGE),
        (AlarmId.BIN_FULL, TriageAdvice.EMPTY_BIN),
        (AlarmId.VACUUM_NO_GRIP, TriageAdvice.CHECK_GRIPPER),
        (AlarmId.VACUUM_LOST, TriageAdvice.CHECK_GRIPPER),
        (AlarmId.VISION_MISSING, TriageAdvice.CHECK_VISION),
        (AlarmId.LOW_CONFIDENCE, TriageAdvice.CHECK_VISION),
        (AlarmId.AXIS_GROUP_ERROR, TriageAdvice.CHECK_ROBOT),
        (AlarmId.FOLLOWING_ERROR_WARN, TriageAdvice.CHECK_ROBOT),
        (AlarmId.FOLLOWING_ERROR_FAULT, TriageAdvice.CHECK_ROBOT),
        (AlarmId.CONVEYOR_ERROR, TriageAdvice.CALL_MAINTENANCE),
        (AlarmId.PART_MISSED, TriageAdvice.CALL_MAINTENANCE),
        (AlarmId.DECISION_FALLBACK, TriageAdvice.CALL_MAINTENANCE),
        (AlarmId.QUEUE_OVERFLOW, TriageAdvice.CALL_MAINTENANCE),
        (99, TriageAdvice.CALL_MAINTENANCE),  # unknown id
    ],
)
def test_rule_advice(alarm: int, advice: TriageAdvice) -> None:
    assert rule_advice(alarm) is advice


def test_fallback_triage_is_certain_and_not_ai() -> None:
    t = fallback_triage(AlarmId.DOOR_OPEN, reason="mode off", latency_ms=3.0)
    assert (t.alarm, t.advice, t.confidence, t.ai) == (2, TriageAdvice.CLOSE_DOOR, 1.0, False)
    assert t.reason == "mode off"
    assert t.to_msg(5) == TriageMsg(
        seq=5, alarm=2, advice=TriageAdvice.CLOSE_DOOR, confidence=1.0, ai=False
    )


def test_request_is_one_text_only_choice_over_the_eight_advices() -> None:
    body = build_triage_request(_ctx(), model="thx-02")
    assert body["model"] == "thx-02"
    assert "images" not in body
    assert list(body["questions"]) == [TRIAGE_QUESTION]
    q = body["questions"][TRIAGE_QUESTION]
    assert q["type"] == "choice"
    assert q["instructions"]
    assert list(q["criteria"]) == list(ADVICE_CRITERIA)
    assert {ADVICE_BY_KEY[k] for k in q["criteria"]} == set(TriageAdvice) - {TriageAdvice.NONE}
    assert all(len(text) > 20 for text in q["criteria"].values())


def test_request_state_carries_the_cell_context() -> None:
    state = json.loads(build_triage_request(_ctx())["state"])
    assert state["alarm"] == {
        "id": 1,
        "name": "EStop",
        "class": "Critical",
        "text": "Emergency stop pressed",
    }
    assert state["packml_state"] == "ABORTING"
    assert state["mode"] == "Production"
    assert state["pick_step"] == "Grip"
    assert state["alarms_active"] == {"error": False, "critical": True}
    assert state["worst_joint"] == {"joint": 3, "following_error_deg": 1.5}
    assert state["recent_events"] == ["-1.20 s state EXECUTE", "0.00 s alarm EStop (Critical)"]
    assert state["bridge"]["heartbeat_ok"] is True
    assert state["bridge"]["reconnects"] == 0


def test_request_reports_a_late_heartbeat() -> None:
    state = json.loads(build_triage_request(_ctx(bridge_gap_ms=900.0))["state"])
    assert state["bridge"]["heartbeat_ok"] is False


def _answer(choice: str = "close_door", p: float = 0.7) -> dict[str, object]:
    rest = (1.0 - p) / (len(ADVICE_CRITERIA) - 1)
    probs = {k: (p if k == choice else rest) for k in ADVICE_CRITERIA}
    return {
        "model": "THX-02",
        "answers": {
            TRIAGE_QUESTION: {
                "type": "choice",
                "choice": choice,
                "confidence": 0.5,
                "probabilities": probs,
            }
        },
        "latency_ms": 90.0,
    }


def test_parse_answer() -> None:
    t = parse_triage_response(_answer("check_robot", 0.64), alarm=7, latency_ms=150.0)
    assert t.alarm == 7
    assert t.advice is TriageAdvice.CHECK_ROBOT
    assert t.confidence == pytest.approx(0.64)
    assert t.ai is True
    assert t.model == "THX-02"
    assert t.latency_ms == 150.0
    assert set(t.probabilities) == set(ADVICE_CRITERIA)


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"answers": {}},
        {"answers": {TRIAGE_QUESTION: {"choice": "dance", "probabilities": {"dance": 1.0}}}},
        {"answers": {TRIAGE_QUESTION: {"choice": "close_door", "probabilities": {}}}},
        {"answers": {TRIAGE_QUESTION: {"choice": "close_door", "probabilities": {"x": 0.5}}}},
        {
            "answers": {
                TRIAGE_QUESTION: {"choice": "check_robot", "probabilities": {"check_robot": 2}}
            }
        },
    ],
)
def test_parse_rejects_bad_answers(raw: dict[str, object]) -> None:
    with pytest.raises(Thx02ResponseError):
        parse_triage_response(raw, alarm=1, latency_ms=1.0)
