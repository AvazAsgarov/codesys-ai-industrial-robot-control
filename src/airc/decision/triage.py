"""Alarm triage: THX-02 suggests the operator's corrective action when the cell stops (spec 7.2).

Advisory only: the advice goes to ``GVL_Bridge.stTriage`` and the PLC shows it on the HMI; it
never commands the PLC. One text-only request per alarm episode carries the cell context as
``state`` (alarm, PackML state and mode, pick step, recent events, worst joint, bridge health)
and one ``choice`` question over the eight advice values. It costs one decision of the free
tier, from the same client-side budget as the part decisions. Without an AI answer (mode off,
late, error) the bridge's rule mapping is used (:func:`rule_advice`, confidence 1.0, ``xAi``
FALSE), so the HMI always shows an advice.
"""

import json
from dataclasses import dataclass, field
from typing import Any, cast

from airc.bridge.messages import (
    ALARM_DEFS,
    AlarmClass,
    AlarmId,
    PackMLMode,
    PackMLState,
    PickStep,
    Six,
    TriageAdvice,
    TriageMsg,
)
from airc.decision.thx02 import Thx02ResponseError

TRIAGE_QUESTION = "advice"
DECISIONS_PER_TRIAGE = 1  # one question; the free tier counts each one
JOINTS = 6
HEARTBEAT_WATCHDOG_MS = 500.0  # the PLC's bridge watchdog (FB_BridgeWatchdog)
ADVICE_CRITERIA: dict[str, str] = {
    "release_estop": (
        "The emergency stop is pressed: make sure the cell is safe, release the E-stop, "
        "acknowledge the alarm and reset the cell"
    ),
    "close_door": (
        "The safety door is open: make sure nobody is inside the cell, close the door, "
        "acknowledge the alarm and reset the cell"
    ),
    "check_bridge": (
        "The link to the digital twin is lost or its joint feedback is stale: check the "
        "bridge process, the OPC UA connection and the heartbeat"
    ),
    "empty_bin": "An output bin is full: empty the bin; the cell then resumes on its own",
    "check_gripper": (
        "The vacuum gripper did not grip or dropped a part: check the suction cup, the vacuum "
        "supply and the part position"
    ),
    "check_vision": (
        "The camera or the detector gave no or unreliable results: check the camera, the "
        "lighting and the vision service"
    ),
    "check_robot": (
        "The robot axes report an error or a large following error: check for a collision or "
        "a blocked joint, then reset the axis group"
    ),
    "call_maintenance": (
        "None of the above fits, e.g. a conveyor axis error or a full part queue: call maintenance"
    ),
}
ADVICE_BY_KEY: dict[str, TriageAdvice] = {
    "release_estop": TriageAdvice.RELEASE_ESTOP,
    "close_door": TriageAdvice.CLOSE_DOOR,
    "check_bridge": TriageAdvice.CHECK_BRIDGE,
    "empty_bin": TriageAdvice.EMPTY_BIN,
    "check_gripper": TriageAdvice.CHECK_GRIPPER,
    "check_vision": TriageAdvice.CHECK_VISION,
    "check_robot": TriageAdvice.CHECK_ROBOT,
    "call_maintenance": TriageAdvice.CALL_MAINTENANCE,
}
RULES: dict[AlarmId, TriageAdvice] = {
    AlarmId.ESTOP: TriageAdvice.RELEASE_ESTOP,
    AlarmId.DOOR_OPEN: TriageAdvice.CLOSE_DOOR,
    AlarmId.BRIDGE_LOST: TriageAdvice.CHECK_BRIDGE,
    AlarmId.FEEDBACK_STALE: TriageAdvice.CHECK_BRIDGE,
    AlarmId.BIN_FULL: TriageAdvice.EMPTY_BIN,
    AlarmId.VACUUM_NO_GRIP: TriageAdvice.CHECK_GRIPPER,
    AlarmId.VACUUM_LOST: TriageAdvice.CHECK_GRIPPER,
    AlarmId.VISION_MISSING: TriageAdvice.CHECK_VISION,
    AlarmId.LOW_CONFIDENCE: TriageAdvice.CHECK_VISION,
    AlarmId.AXIS_GROUP_ERROR: TriageAdvice.CHECK_ROBOT,
    AlarmId.FOLLOWING_ERROR_WARN: TriageAdvice.CHECK_ROBOT,
    AlarmId.FOLLOWING_ERROR_FAULT: TriageAdvice.CHECK_ROBOT,
}
INSTRUCTIONS = (
    "A vision-guided pick-and-place robot cell stopped on the alarm described in the state. "
    "Which corrective action should the operator take first?"
)

Json = dict[str, Any]


def alarm_name(alarm: int) -> str:
    """The PLC name of an alarm id (``EStop``), or ``unknown (n)``."""
    try:
        return AlarmId(alarm).plc_name
    except ValueError:
        return f"unknown ({alarm})"


def alarm_class(alarm: int) -> AlarmClass:
    """The class of an alarm id (``GVL_AlarmDefs``); an unknown id counts as Info."""
    try:
        return ALARM_DEFS[AlarmId(alarm)][0]
    except ValueError:
        return AlarmClass.INFO


def _mode_name(mode: int) -> str:
    try:
        return PackMLMode(mode).name.title()
    except ValueError:
        return f"unknown ({mode})"


def _step_name(step: int) -> str:
    try:
        return PickStep(step).plc_name
    except ValueError:
        return f"unknown ({step})"


def rule_advice(alarm: int) -> TriageAdvice:
    """The bridge's rule mapping from an alarm to the advice (unknown: call maintenance)."""
    try:
        return RULES.get(AlarmId(alarm), TriageAdvice.CALL_MAINTENANCE)
    except ValueError:
        return TriageAdvice.CALL_MAINTENANCE


@dataclass(frozen=True)
class TriageContext:
    """What the runner knows about the cell when it asks for a triage."""

    alarm: int  # E_AlarmId: the PLC's newest alarm
    state: int  # E_PackMLState
    mode: int  # E_PackMLMode
    error_active: bool
    critical_active: bool
    pick_step: int  # E_PickStep
    worst_joint: int  # 1..6 (0: none)
    following_error_deg: Six
    events: tuple[str, ...]  # the last state and alarm changes, oldest first, relative times
    bridge_gap_ms: float  # time since the previous exchange with the PLC
    bridge_reconnects: int  # OPC UA reconnects in this run so far

    def state_json(self) -> str:
        """The cell context as the request's ``state`` text (JSON)."""
        try:
            cls, text = ALARM_DEFS[AlarmId(self.alarm)]
            alarm_class, alarm_text = cls.name.title(), text
        except ValueError:
            alarm_class, alarm_text = "unknown", ""
        try:
            state = PackMLState(self.state).name
        except ValueError:
            state = f"unknown ({self.state})"
        joint = self.worst_joint
        error = self.following_error_deg[joint - 1] if 1 <= joint <= JOINTS else 0.0
        context = {
            "cell": "6-axis robot picks parts from a conveyor into bins by vision; PackML PLC",
            "alarm": {
                "id": self.alarm,
                "name": alarm_name(self.alarm),
                "class": alarm_class,
                "text": alarm_text,
            },
            "packml_state": state,
            "mode": _mode_name(self.mode),
            "pick_step": _step_name(self.pick_step),
            "alarms_active": {"error": self.error_active, "critical": self.critical_active},
            "worst_joint": {"joint": joint, "following_error_deg": round(error, 3)},
            "recent_events": list(self.events),
            "bridge": {
                "heartbeat_ok": self.bridge_gap_ms < HEARTBEAT_WATCHDOG_MS,
                "gap_ms": round(self.bridge_gap_ms, 1),
                "watchdog_ms": HEARTBEAT_WATCHDOG_MS,
                "reconnects": self.bridge_reconnects,
            },
        }
        return json.dumps(context)


@dataclass(frozen=True)
class Triage:
    """The advice for one alarm and where it came from."""

    alarm: int
    advice: TriageAdvice
    confidence: float  # probability of the chosen option (rule: 1.0)
    ai: bool
    latency_ms: float
    reason: str | None = None  # why the rule was used
    model: str | None = None
    probabilities: dict[str, float] = field(default_factory=dict[str, float])

    def to_msg(self, seq: int) -> TriageMsg:
        """The ``ST_TriageMsg`` for this advice with sequence number ``seq``."""
        return TriageMsg(
            seq=seq, alarm=self.alarm, advice=self.advice, confidence=self.confidence, ai=self.ai
        )


def fallback_triage(alarm: int, *, reason: str, latency_ms: float = 0.0) -> Triage:
    """The rule advice for an alarm THX-02 did not answer (confidence 1.0, not AI)."""
    return Triage(
        alarm=alarm,
        advice=rule_advice(alarm),
        confidence=1.0,
        ai=False,
        latency_ms=latency_ms,
        reason=reason,
    )


def build_triage_request(ctx: TriageContext, *, model: str = "thx-02") -> Json:
    """Build the ``/v1/decide`` body for one alarm: text state, one choice, no image."""
    return {
        "model": model,
        "state": ctx.state_json(),
        "questions": {
            TRIAGE_QUESTION: {
                "type": "choice",
                "instructions": INSTRUCTIONS,
                "criteria": dict(ADVICE_CRITERIA),
            }
        },
    }


def _probability(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not 0.0 <= value <= 1.0:
        msg = f"{what} is not a probability: {value!r}"
        raise Thx02ResponseError(msg)
    return float(value)


def parse_triage_response(raw: Json, *, alarm: int, latency_ms: float) -> Triage:
    """Turn a ``/v1/decide`` response into an AI :class:`Triage`.

    Raises:
        Thx02ResponseError: If the advice answer is missing or not in the documented shape.
    """
    answers = raw.get("answers")
    answer = (
        cast("dict[str, Any]", answers).get(TRIAGE_QUESTION) if isinstance(answers, dict) else None
    )
    if not isinstance(answer, dict):
        msg = f"response lacks the {TRIAGE_QUESTION!r} answer"
        raise Thx02ResponseError(msg)
    answer = cast("dict[str, Any]", answer)
    choice = answer.get("choice")
    probs_raw = answer.get("probabilities")
    if choice not in ADVICE_BY_KEY or not isinstance(probs_raw, dict):
        msg = f"unexpected advice answer: {answer!r}"
        raise Thx02ResponseError(msg)
    probs = {
        str(k): _probability(v, f"probability of {k}")
        for k, v in cast("dict[str, Any]", probs_raw).items()
    }
    key = cast("str", choice)
    if key not in probs:
        msg = f"advice {key!r} has no probability"
        raise Thx02ResponseError(msg)
    return Triage(
        alarm=alarm,
        advice=ADVICE_BY_KEY[key],
        confidence=probs[key],
        ai=True,
        latency_ms=latency_ms,
        model=str(raw.get("model", "")),
        probabilities=probs,
    )
