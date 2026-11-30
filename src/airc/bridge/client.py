"""Async OPC UA client for the PLC's ``GVL_Bridge`` (ADR 0003, ADR 0008).

One cycle is one batched read of the PLC outputs (with the alarm summary) and one batched write
of the inputs. A message (vision, decision, triage) is written member by member in one request
and its ``seq`` in a second request, so the PLC never sees a new sequence number with old
members.
"""

import asyncio
import contextlib
from collections.abc import Sequence
from typing import Any, cast

from asyncua import ua
from asyncua.client.client import Client
from asyncua.common.node import Node

from airc.bridge.messages import (
    CaptureMsg,
    DecisionMsg,
    PackMLCommand,
    PlcDiagnostics,
    PlcInputs,
    PlcOutputs,
    Six,
    TriageMsg,
    VisionMsg,
)
from airc.bridge.tags import TagMap

OUTPUT_TAGS = (
    "joint_sp_deg",
    "setpoint_seq",
    "belt_pos_mm",
    "belt_vel_mm_s",
    "vacuum_on",
    "state",
    "mode",
    "capture.seq",
    "capture.part_id",
    "capture.belt_pos_mm",
    "bin_empty_seq",  # optional: read as None from a PLC application built before it
)
DIAG_TAGS = (
    "diag.newest_alarm",
    "diag.error_active",
    "diag.critical_active",
    "diag.pick_step",
    "diag.worst_joint",
    "diag.following_error_deg",
)
INPUT_TAGS = (
    "heartbeat",
    "twin_active",
    "joint_fb_deg",
    "joint_torque_nm",
    "feedback_seq",
    "feedback_for_seq",
    "pe1",
    "pe2",
    "vacuum_ok",
    "bin_full",
    "door_closed",
    "estop_ok",
    "decision_active",
)
VISION_MEMBERS = (
    "vision.part_id",
    "vision.valid",
    "vision.cls",
    "vision.confidence",
    "vision.x_mm",
    "vision.y_mm",
    "vision.theta_deg",
)
DECISION_MEMBERS = (
    "decision.part_id",
    "decision.quality",
    "decision.quality_prob",
    "decision.ident_reliable",
)
TRIAGE_MEMBERS = ("triage.alarm", "triage.advice", "triage.confidence", "triage.ai")
# Per-node answers to a write: the variable is missing (CODESYS: BadNodeIdUnknown; asyncua's
# server: BadUserAccessDenied) or read-only. For stTriage (optional: older PLC applications
# have none) that is an UnknownTagError; for every other write a lost connection, since CODESYS
# also answers BadNodeIdUnknown for a short time after a download or online change.
_NODE_ERRORS = (
    ua.uaerrors.BadNodeIdUnknown,
    ua.uaerrors.BadUserAccessDenied,
    ua.uaerrors.BadNotWritable,
)
_COMM_ERRORS = (OSError, TimeoutError, asyncio.TimeoutError, ua.UaError, ConnectionError)


class BridgeDisconnectedError(ConnectionError):
    """The OPC UA connection to the PLC is lost; call :meth:`BridgeClient.ensure_connected`."""


class UnknownTagError(LookupError):
    """The PLC application has no such writable variable (e.g. built before the tag was added).

    The connection stays open: the PLC answered, it just does not know the node.
    """


def _six(value: object) -> Six:
    seq = cast("Sequence[float]", value)
    return (seq[0], seq[1], seq[2], seq[3], seq[4], seq[5])


def _counters(value: object) -> tuple[int, ...] | None:
    """An array of counters, or None when the PLC does not publish the variable."""
    if not isinstance(value, list | tuple):
        return None
    return tuple(int(x) for x in cast("Sequence[int]", value))


def _diag(values: Sequence[Any]) -> PlcDiagnostics:
    return PlcDiagnostics(
        newest_alarm=int(values[0]),
        error_active=bool(values[1]),
        critical_active=bool(values[2]),
        pick_step=int(values[3]),
        worst_joint=int(values[4]),
        following_error_deg=_six(values[5]),
    )


class BridgeClient:
    """Reads PLC outputs and writes PLC inputs over OPC UA."""

    def __init__(
        self,
        endpoint: str,
        tags: TagMap,
        timeout_s: float = 2.0,
        backoff_s: tuple[float, float] = (0.5, 8.0),
    ) -> None:
        """Create a client (not connected yet).

        Args:
            endpoint: OPC UA endpoint of the PLC, e.g. ``opc.tcp://127.0.0.1:4840``.
            tags: The tag map.
            timeout_s: Request timeout.
            backoff_s: First and maximum delay between reconnect attempts.
        """
        self._endpoint = endpoint
        self._tags = tags
        self._timeout_s = timeout_s
        self._backoff_s = backoff_s
        self._client: Client | None = None
        self._nodes: dict[str, Node] = {}

    @property
    def connected(self) -> bool:
        """True while a session is open."""
        return self._client is not None

    async def connect(self) -> None:
        """Open a session and resolve every tag's node."""
        client = Client(self._endpoint, timeout=self._timeout_s)
        await client.connect()
        self._client = client
        self._nodes = {name: client.get_node(self._tags.node_id(name)) for name in self._tags.tags}

    async def ensure_connected(self, timeout_s: float | None = None) -> None:
        """Reconnect with exponential backoff until connected (or ``timeout_s`` passes).

        Raises:
            BridgeDisconnectedError: If no connection could be made within ``timeout_s``.
        """
        if self._client is not None:
            return
        loop = asyncio.get_running_loop()
        deadline = None if timeout_s is None else loop.time() + timeout_s
        delay, max_delay = self._backoff_s
        while True:
            try:
                await self.connect()
                return
            except _COMM_ERRORS as exc:
                if deadline is not None and loop.time() + delay > deadline:
                    msg = f"PLC not reachable at {self._endpoint}"
                    raise BridgeDisconnectedError(msg) from exc
                await asyncio.sleep(delay)
                delay = min(delay * 2, max_delay)

    async def close(self) -> None:
        """Close the session (ignores errors of an already dead connection)."""
        client, self._client = self._client, None
        if client is not None:
            with contextlib.suppress(*_COMM_ERRORS):
                await client.disconnect()

    async def _lost(self, exc: BaseException) -> BridgeDisconnectedError:
        client, self._client = self._client, None
        if client is not None:
            with contextlib.suppress(*_COMM_ERRORS):
                await client.disconnect()
        return BridgeDisconnectedError(f"connection to the PLC lost: {exc}")

    def _require(self) -> Client:
        if self._client is None:
            msg = "not connected to the PLC"
            raise BridgeDisconnectedError(msg)
        return self._client

    async def read_outputs(self) -> PlcOutputs:
        """Read every PLC output and the alarm summary in one request.

        A variable the PLC application does not have reads as None (asyncua returns no value
        for a node the server does not know); only ``bin_empty_seq`` may be missing.
        """
        names = OUTPUT_TAGS + DIAG_TAGS
        client = self._require()
        try:
            values: list[Any] = await client.read_values([self._nodes[n] for n in names])
        except _COMM_ERRORS as exc:
            raise await self._lost(exc) from exc
        v = dict(zip(names, values, strict=True))
        return PlcOutputs(
            joint_sp_deg=_six(v["joint_sp_deg"]),
            setpoint_seq=int(v["setpoint_seq"]),
            belt_pos_mm=float(v["belt_pos_mm"]),
            belt_vel_mm_s=float(v["belt_vel_mm_s"]),
            vacuum_on=bool(v["vacuum_on"]),
            state=int(v["state"]),
            mode=int(v["mode"]),
            capture=CaptureMsg(
                seq=int(v["capture.seq"]),
                part_id=int(v["capture.part_id"]),
                belt_pos_mm=float(v["capture.belt_pos_mm"]),
            ),
            diag=_diag(values[len(OUTPUT_TAGS) :]),
            bin_empty_seq=_counters(v["bin_empty_seq"]),
        )

    def _value(self, name: str, value: object) -> ua.DataValue:
        variant = getattr(ua.VariantType, self._tags.tags[name].variant)
        return ua.DataValue(ua.Variant(value, variant))

    async def _write(
        self, names: Sequence[str], values: Sequence[object], *, optional: bool = False
    ) -> None:
        """Write the tags in one request (``optional``: a missing node is an UnknownTagError)."""
        client = self._require()
        try:
            await client.write_values(
                [self._nodes[n] for n in names],
                [self._value(n, v) for n, v in zip(names, values, strict=True)],
            )
        except _NODE_ERRORS as exc:
            if not optional:  # e.g. an online change in progress: reconnect and resolve again
                raise await self._lost(exc) from exc
            msg = f"the PLC application has no writable variable for {', '.join(names)}"
            raise UnknownTagError(msg) from exc  # the PLC answered for the node: link is fine
        except _COMM_ERRORS as exc:
            raise await self._lost(exc) from exc

    async def write_inputs(self, inp: PlcInputs) -> None:
        """Write every PLC input in one request."""
        values: list[object] = [
            inp.heartbeat,
            inp.twin_active,
            list(inp.joint_fb_deg),
            list(inp.joint_torque_nm),
            inp.feedback_seq,
            inp.feedback_for_seq,
            inp.pe1,
            inp.pe2,
            inp.vacuum_ok,
            list(inp.bin_full),
            inp.door_closed,
            inp.estop_ok,
            inp.decision_active,
        ]
        await self._write(INPUT_TAGS, values)

    async def write_vision(self, msg: VisionMsg) -> None:
        """Write a vision message: members first, then its sequence number."""
        await self._write(
            VISION_MEMBERS,
            [msg.part_id, msg.valid, msg.cls, msg.confidence, msg.x_mm, msg.y_mm, msg.theta_deg],
        )
        await self._write(("vision.seq",), [msg.seq])

    async def write_decision(self, msg: DecisionMsg) -> None:
        """Write a quality decision: members first, then its sequence number."""
        await self._write(
            DECISION_MEMBERS,
            [msg.part_id, int(msg.quality), msg.quality_prob, msg.ident_reliable],
        )
        await self._write(("decision.seq",), [msg.seq])

    async def write_triage(self, msg: TriageMsg) -> None:
        """Write an alarm triage advice: members first, then its sequence number.

        Raises:
            UnknownTagError: If the PLC application has no ``GVL_Bridge.stTriage`` yet.
            BridgeDisconnectedError: If the connection is lost.
        """
        await self._write(
            TRIAGE_MEMBERS,
            [int(msg.alarm), int(msg.advice), msg.confidence, msg.ai],
            optional=True,
        )
        await self._write(("triage.seq",), [msg.seq], optional=True)

    async def send_command(self, command: PackMLCommand) -> None:
        """Send an operator command (the PLC consumes it within one cycle)."""
        await self._write(("hmi.command",), [int(command)])

    async def acknowledge_alarms(self) -> None:
        """Acknowledge all alarms, as the operator's alarm-ack button does."""
        await self._write(("hmi.alarm_ack",), [True])

    async def read_diag(self) -> PlcDiagnostics:
        """Read the cell's alarm summary, pick step and joint following errors."""
        client = self._require()
        try:
            values: list[Any] = await client.read_values([self._nodes[n] for n in DIAG_TAGS])
        except _COMM_ERRORS as exc:
            raise await self._lost(exc) from exc
        return _diag(values)
