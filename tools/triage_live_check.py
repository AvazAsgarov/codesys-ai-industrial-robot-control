"""Ask the hosted THX-02 once per alarm type and compare its advice with the bridge's rule.

Run: ``python tools/uv_run.py --group vision python tools/triage_live_check.py``

Each request carries a synthetic but realistic cell context for one alarm (the same text-only
request the runner sends, see :mod:`airc.decision.triage`); no image, no personal data. One
question per request, i.e. one decision of the free tier each, paced by the client-side rate
limit of ``config/cell.yaml``. Writes ``experiments/results/triage_thx02.json``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from airc.bridge.messages import AlarmClass, AlarmId, PackMLMode, PackMLState, PickStep
from airc.common.config import load_config
from airc.decision.ratelimit import TokenBucket
from airc.decision.thx02 import Thx02Client, Thx02Error
from airc.decision.triage import (
    DECISIONS_PER_TRIAGE,
    TriageContext,
    alarm_class,
    alarm_name,
    build_triage_request,
    parse_triage_response,
    rule_advice,
)

OUT = Path("experiments/results/triage_thx02.json")
ZERO = (0.0, 0.0, 0.0, 0.0, 0.0, 0.0)
S = PackMLState


def _ctx(  # noqa: PLR0913 - one scenario's fields
    alarm: AlarmId,
    state: PackMLState,
    step: PickStep,
    *,
    events: tuple[str, ...],
    worst: int = 1,
    error: tuple[float, ...] = ZERO,
    gap_ms: float = 20.0,
    reconnects: int = 0,
) -> TriageContext:
    cls = alarm_class(alarm)
    six = (error[0], error[1], error[2], error[3], error[4], error[5])
    return TriageContext(
        alarm=alarm,
        state=state,
        mode=PackMLMode.PRODUCTION,
        error_active=cls == AlarmClass.ERROR,
        critical_active=cls == AlarmClass.CRITICAL,
        pick_step=step,
        worst_joint=worst,
        following_error_deg=six,
        events=events,
        bridge_gap_ms=gap_ms,
        bridge_reconnects=reconnects,
    )


def _ev(*pairs: tuple[float, str]) -> tuple[str, ...]:
    return tuple(f"{t:+.2f} s {text}" for t, text in pairs)


def _alarm(alarm: AlarmId) -> str:
    return f"alarm {alarm_name(alarm)} ({alarm_class(alarm).name.title()})"


EXEC = (-6.40, "state EXECUTE")
SCENARIOS: list[TriageContext] = [
    _ctx(
        AlarmId.ESTOP,
        S.ABORTING,
        PickStep.MOVE_TO_BIN,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.ESTOP)), (0.0, "state ABORTING")),
        worst=2,
        error=(0.1, 0.4, 0.2, 0.0, 0.0, 0.0),
    ),
    _ctx(
        AlarmId.DOOR_OPEN,
        S.ABORTING,
        PickStep.WAIT_PART,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.DOOR_OPEN)), (0.0, "state ABORTING")),
    ),
    _ctx(
        AlarmId.BRIDGE_LOST,
        S.ABORTED,
        PickStep.ABORTED,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.BRIDGE_LOST)), (0.0, "state ABORTED")),
        gap_ms=1840.0,
        reconnects=1,
    ),
    _ctx(
        AlarmId.FEEDBACK_STALE,
        S.ABORTING,
        PickStep.APPROACH,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.FEEDBACK_STALE)), (0.0, "state ABORTING")),
        gap_ms=310.0,
    ),
    _ctx(
        AlarmId.BIN_FULL,
        S.SUSPENDED,
        PickStep.WAIT_PART,
        events=_ev(EXEC, (-0.02, _alarm(AlarmId.BIN_FULL)), (0.0, "state SUSPENDED")),
    ),
    _ctx(
        AlarmId.VACUUM_NO_GRIP,
        S.STOPPING,
        PickStep.GRIP,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.VACUUM_NO_GRIP)), (0.0, "state STOPPING")),
    ),
    _ctx(
        AlarmId.VACUUM_LOST,
        S.STOPPING,
        PickStep.MOVE_TO_BIN,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.VACUUM_LOST)), (0.0, "state STOPPING")),
        worst=1,
        error=(0.6, 0.3, 0.2, 0.1, 0.0, 0.0),
    ),
    _ctx(
        AlarmId.VISION_MISSING,
        S.STOPPING,
        PickStep.WAIT_PART,
        events=_ev(
            EXEC,
            (-4.10, _alarm(AlarmId.VISION_MISSING)),
            (-1.30, "alarm PartMissed (Warning)"),
            (-0.02, _alarm(AlarmId.VISION_MISSING)),
            (0.0, "state STOPPING"),
        ),
    ),
    _ctx(
        AlarmId.LOW_CONFIDENCE,
        S.STOPPING,
        PickStep.WAIT_PART,
        events=_ev(EXEC, (-0.40, _alarm(AlarmId.LOW_CONFIDENCE)), (0.0, "state STOPPING")),
    ),
    _ctx(
        AlarmId.AXIS_GROUP_ERROR,
        S.ABORTING,
        PickStep.DESCEND,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.AXIS_GROUP_ERROR)), (0.0, "state ABORTING")),
        worst=3,
        error=(0.2, 0.9, 2.4, 0.3, 0.1, 0.0),
    ),
    _ctx(
        AlarmId.FOLLOWING_ERROR_FAULT,
        S.ABORTING,
        PickStep.LIFT,
        events=_ev(
            EXEC,
            (-0.30, _alarm(AlarmId.FOLLOWING_ERROR_WARN)),
            (0.0, _alarm(AlarmId.FOLLOWING_ERROR_FAULT)),
            (0.0, "state ABORTING"),
        ),
        worst=2,
        error=(0.4, 6.8, 1.1, 0.2, 0.0, 0.0),
    ),
    _ctx(
        AlarmId.CONVEYOR_ERROR,
        S.STOPPING,
        PickStep.WAIT_PART,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.CONVEYOR_ERROR)), (0.0, "state STOPPING")),
    ),
    _ctx(
        AlarmId.QUEUE_OVERFLOW,
        S.STOPPING,
        PickStep.APPROACH,
        events=_ev(EXEC, (0.0, _alarm(AlarmId.QUEUE_OVERFLOW)), (0.0, "state STOPPING")),
    ),
]


async def _ask(client: Thx02Client, limiter: TokenBucket, ctx: TriageContext) -> dict[str, Any]:
    body = build_triage_request(ctx, model=client.model)
    rule = rule_advice(ctx.alarm)
    row: dict[str, Any] = {
        "alarm": alarm_name(ctx.alarm),
        "alarm_class": alarm_class(ctx.alarm).name.title(),
        "rule": rule.plc_name,
        "state": json.loads(body["state"]),
    }
    await limiter.acquire(DECISIONS_PER_TRIAGE)
    try:
        raw, latency_ms = await client.post(body)
        triage = parse_triage_response(raw, alarm=ctx.alarm, latency_ms=latency_ms)
    except (Thx02Error, ValueError) as exc:
        return row | {"thx02": None, "error": str(exc), "agree": None}
    probs = {k: round(v, 4) for k, v in triage.probabilities.items()}
    return row | {
        "thx02": triage.advice.plc_name,
        "confidence": round(triage.confidence, 4),
        "probabilities": dict(sorted(probs.items(), key=lambda kv: -kv[1])),
        "agree": triage.advice == rule,
        "latency_ms": round(latency_ms, 1),
        "response_model": triage.model,
        "response": raw,
    }


async def main(out: Path) -> None:
    """Run every scenario against the API and write the agreement table."""
    cfg = load_config().decision
    key = os.environ.get(cfg.api_key_env) or None
    limiter = TokenBucket(cfg.rate_limit_per_min, burst=cfg.burst)
    started = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    t0 = time.perf_counter()
    async with Thx02Client(
        cfg.base_url, model=cfg.model, timeout_s=10.0, api_key=key, max_retry_wait_s=5.0
    ) as client:
        rows = [await _ask(client, limiter, ctx) for ctx in SCENARIOS]
    answered = [r for r in rows if r["thx02"] is not None]
    agree = sum(bool(r["agree"]) for r in answered)
    result = {
        "command": "python tools/uv_run.py --group vision python tools/triage_live_check.py",
        "endpoint": f"POST {cfg.base_url}/v1/decide",
        "model": cfg.model,
        "date": started,
        "tier": "key" if key else "free (no key)",
        "content": "synthetic cell context only (text), no image",
        "requests": len(rows),
        "answered": len(answered),
        "agree": agree,
        "agreement": round(agree / len(answered), 4) if answered else None,
        "wall_s": round(time.perf_counter() - t0, 1),
        "rows": rows,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"{'alarm':<22}{'rule':<17}{'THX-02':<17}{'p':>6}  agree")
    for r in rows:
        p = f"{r['confidence']:.2f}" if r["thx02"] else "-"
        print(f"{r['alarm']:<22}{r['rule']:<17}{r['thx02'] or r['error']:<17}{p:>6}  {r['agree']}")
    print(f"agreement {agree}/{len(answered)} answered of {len(rows)} -> {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="THX-02 alarm triage vs the rule advice.")
    parser.add_argument("--out", type=Path, default=OUT)
    asyncio.run(main(parser.parse_args().out))
