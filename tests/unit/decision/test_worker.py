"""DecisionWorker: decisions in their own thread and event loop, never raising to the caller."""

import asyncio
import time

import numpy as np
import pytest
from numpy.typing import NDArray

from airc.bridge.messages import AlarmId, DecisionSource, PackMLState, Quality, TriageAdvice
from airc.decision.result import Decision
from airc.decision.service import PartRequest
from airc.decision.triage import Triage, TriageContext
from airc.decision.worker import DecisionJob, DecisionWorker

CROP = np.full((8, 8, 3), 200, dtype=np.uint8)


class Echo:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.parts: list[PartRequest] = []
        self.deadlines: list[float | None] = []
        self.closed = False

    async def decide(self, part: PartRequest, *, deadline_s: float | None = None) -> Decision:
        del deadline_s
        self.parts.append(part)
        if self.error is not None:
            raise self.error
        return Decision(part.part_id, Quality.SCRAP, 0.9, True, DecisionSource.AI, 5.0)

    async def triage(self, ctx: TriageContext, *, deadline_s: float | None = None) -> Triage:
        self.deadlines.append(deadline_s)
        if self.error is not None:
            raise self.error
        return Triage(ctx.alarm, TriageAdvice.CHECK_ROBOT, 0.6, ai=True, latency_ms=5.0)

    async def aclose(self) -> None:
        self.closed = True


def _wait(worker: DecisionWorker, n: int = 1, timeout_s: float = 5.0) -> list[Decision]:
    out: list[Decision] = []
    end = time.monotonic() + timeout_s
    while len(out) < n and time.monotonic() < end:
        out += worker.poll()
        time.sleep(0.01)
    return out


def _job(
    part_id: int = 3, captured_at: float | None = None, crop: NDArray[np.uint8] = CROP
) -> DecisionJob:
    at = time.perf_counter() if captured_at is None else captured_at
    return DecisionJob(part_id, crop, "box", 0.8, captured_at=at)


def test_decides_in_the_worker_and_closes_the_service() -> None:
    echo = Echo()
    worker = DecisionWorker(lambda: echo, deadline_s=2.5)
    try:
        worker.submit(_job())
        [decision] = _wait(worker)
    finally:
        worker.close()
    assert decision.part_id == 3
    assert decision.source == DecisionSource.AI
    assert echo.parts[0].crop_png.startswith(b"\x89PNG")
    assert echo.closed


def test_no_time_left_falls_back_without_asking() -> None:
    echo = Echo()
    worker = DecisionWorker(lambda: echo, deadline_s=0.5)
    try:
        worker.submit(_job(captured_at=time.perf_counter() - 1.0))
        [decision] = _wait(worker)
    finally:
        worker.close()
    assert decision.source == DecisionSource.FALLBACK
    assert decision.reason == "no time left"
    assert echo.parts == []


def test_service_error_becomes_a_fallback() -> None:
    worker = DecisionWorker(lambda: Echo(RuntimeError("boom")), deadline_s=2.5)
    try:
        worker.submit(_job())
        worker.submit(_job(4, crop=np.zeros((0, 0, 3), dtype=np.uint8)))  # empty crop
        decisions = _wait(worker, 2)
    finally:
        worker.close()
    assert [d.source for d in decisions] == [DecisionSource.FALLBACK] * 2
    assert all(d.reason is not None and d.reason.startswith("error") for d in decisions)


def test_factory_error_is_raised_by_the_constructor() -> None:
    def broken() -> Echo:
        msg = "no recording"
        raise FileNotFoundError(msg)

    with pytest.raises(FileNotFoundError, match="no recording"):
        DecisionWorker(broken, deadline_s=2.5)


CTX = TriageContext(
    alarm=AlarmId.CONVEYOR_ERROR,
    state=PackMLState.STOPPING,
    mode=1,
    error_active=True,
    critical_active=False,
    pick_step=3,
    worst_joint=1,
    following_error_deg=(0.0, 0.0, 0.0, 0.0, 0.0, 0.0),
    events=(),
    bridge_gap_ms=20.0,
    bridge_reconnects=0,
)


def _wait_triage(worker: DecisionWorker, timeout_s: float = 5.0) -> list[tuple[int, Triage]]:
    out: list[tuple[int, Triage]] = []
    end = time.monotonic() + timeout_s
    while not out and time.monotonic() < end:
        out += worker.poll_triage()
        time.sleep(0.01)
    return out


def test_triage_in_the_worker_with_its_deadline() -> None:
    echo = Echo()
    worker = DecisionWorker(lambda: echo, deadline_s=2.5, triage_deadline_s=3.0)
    try:
        job = worker.submit_triage(CTX)
        [(done, triage)] = _wait_triage(worker)
    finally:
        worker.close()
    assert done == job
    assert (triage.alarm, triage.advice, triage.ai) == (5, TriageAdvice.CHECK_ROBOT, True)
    assert echo.deadlines == [3.0]
    assert worker.poll() == []  # triage answers never mix with part decisions


def test_triage_error_becomes_the_rule_fallback() -> None:
    worker = DecisionWorker(lambda: Echo(RuntimeError("boom")), deadline_s=2.5)
    try:
        worker.submit_triage(CTX)
        [(_, triage)] = _wait_triage(worker)
    finally:
        worker.close()
    assert (triage.advice, triage.ai, triage.confidence) == (
        TriageAdvice.CALL_MAINTENANCE,
        False,
        1.0,
    )
    assert triage.reason is not None
    assert triage.reason.startswith("error")


class SlowTriage(Echo):
    def __init__(self) -> None:
        super().__init__()
        self.cancelled = 0

    async def triage(self, ctx: TriageContext, *, deadline_s: float | None = None) -> Triage:
        try:
            await asyncio.sleep(5.0)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise
        return await super().triage(ctx, deadline_s=deadline_s)


def test_a_cancelled_triage_stops_and_gives_no_answer() -> None:
    slow = SlowTriage()
    worker = DecisionWorker(lambda: slow, deadline_s=2.5)
    try:
        job = worker.submit_triage(CTX)
        time.sleep(0.1)  # the request is under way
        worker.cancel_triage(job)
        worker.cancel_triage(job)  # again, or for an unknown job: nothing happens
        worker.cancel_triage(99)
        time.sleep(0.1)
        assert slow.cancelled == 1
        assert worker.poll_triage() == []
    finally:
        worker.close()
