"""BridgeClient against an in-process OPC UA server shaped like the PLC."""

import asyncio

import pytest

from airc.bridge.client import BridgeClient, BridgeDisconnectedError, UnknownTagError
from airc.bridge.messages import (
    AlarmId,
    DecisionMsg,
    PackMLCommand,
    PlcInputs,
    Quality,
    TriageAdvice,
    TriageMsg,
    VisionMsg,
)
from airc.bridge.tags import TagMap
from tests.integration.fake_plc import FakePlc, free_port

INPUTS = PlcInputs(
    heartbeat=True,
    twin_active=True,
    joint_fb_deg=(1.0, 2.0, 3.0, 4.0, 5.0, 6.0),
    joint_torque_nm=(0.5, 0.5, 0.5, 0.5, 0.5, 0.5),
    feedback_seq=7,
    feedback_for_seq=5,
    pe1=True,
    pe2=False,
    vacuum_ok=False,
    bin_full=(False, True, False, False, False, False),
    door_closed=True,
    estop_ok=True,
)


def test_round_trip_outputs_and_inputs() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            await plc.set("joint_sp_deg", [10.0, -20.0, 30.0, 0.0, 45.0, 0.0])
            await plc.set("setpoint_seq", 42)
            await plc.set("belt_pos_mm", 123.5)
            await plc.set("state", 6)
            await plc.set("capture.seq", 3)
            await plc.set("capture.part_id", 9)
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            out = await client.read_outputs()
            assert out.joint_sp_deg == (10.0, -20.0, 30.0, 0.0, 45.0, 0.0)
            assert out.setpoint_seq == 42
            assert out.belt_pos_mm == pytest.approx(123.5)
            assert out.state == 6
            assert (out.capture.seq, out.capture.part_id) == (3, 9)
            await client.write_inputs(INPUTS)
            assert await plc.get("joint_fb_deg") == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
            assert await plc.get("feedback_for_seq") == 5
            assert await plc.get("bin_full") == [False, True, False, False, False, False]
            assert await plc.get("twin_active") is True
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_vision_seq_written_last() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            vision = VisionMsg(
                seq=1,
                part_id=9,
                valid=True,
                cls=2,
                confidence=0.9,
                x_mm=300.0,
                y_mm=-10.0,
                theta_deg=15.0,
            )
            await client.write_vision(vision)
            assert await plc.get("vision.part_id") == 9
            assert await plc.get("vision.cls") == 2
            assert plc.write_log[-1] == "vision.seq"
            assert "vision.part_id" in plc.write_log[:-1]
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_decision_seq_written_last() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            msg = DecisionMsg(
                seq=4, part_id=11, quality=Quality.REWORK, quality_prob=0.75, ident_reliable=False
            )
            await client.write_decision(msg)
            assert await plc.get("decision.part_id") == 11
            assert await plc.get("decision.quality") == 2
            assert await plc.get("decision.quality_prob") == pytest.approx(0.75)
            assert await plc.get("decision.ident_reliable") is False
            assert await plc.get("decision.seq") == 4
            assert plc.write_log[-1] == "decision.seq"
            assert "decision.quality" in plc.write_log[:-1]
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_outputs_carry_the_alarm_summary() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            await plc.set("diag.newest_alarm", int(AlarmId.DOOR_OPEN))
            await plc.set("diag.critical_active", True)
            await plc.set("diag.pick_step", 7)
            await plc.set("diag.worst_joint", 2)
            await plc.set("diag.following_error_deg", [0.0, 1.5, 0.0, 0.0, 0.0, 0.0])
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            out = await client.read_outputs()  # one request per cycle, diagnostics included
            assert out.diag == await client.read_diag()
            assert out.diag.newest_alarm == AlarmId.DOOR_OPEN
            assert (out.diag.error_active, out.diag.critical_active) == (False, True)
            assert (out.diag.pick_step, out.diag.worst_joint) == (7, 2)
            assert out.diag.following_error_deg[1] == pytest.approx(1.5)
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_outputs_carry_the_bin_empty_counters() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            await plc.set("bin_empty_seq", [0, 0, 3, 0, 0, 1])
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            out = await client.read_outputs()
            assert out.bin_empty_seq == (0, 0, 3, 0, 0, 1)
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_outputs_of_a_plc_without_bin_empty_counters() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), _without("bin_empty_seq"))  # built before "Empty full bins"
        await plc.start()
        try:
            await plc.set("setpoint_seq", 12)
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            out = await client.read_outputs()
            assert out.bin_empty_seq is None
            assert out.setpoint_seq == 12
            assert client.connected
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_triage_seq_written_last() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            msg = TriageMsg(
                seq=3,
                alarm=AlarmId.VACUUM_LOST,
                advice=TriageAdvice.CHECK_GRIPPER,
                confidence=0.75,
                ai=True,
            )
            await client.write_triage(msg)
            assert await plc.get("triage.alarm") == 10
            assert await plc.get("triage.advice") == 5
            assert await plc.get("triage.confidence") == pytest.approx(0.75)
            assert await plc.get("triage.ai") is True
            assert await plc.get("triage.seq") == 3
            assert plc.write_log[-1] == "triage.seq"
            assert set(plc.write_log[:-1]) == {
                "triage.alarm",
                "triage.advice",
                "triage.confidence",
                "triage.ai",
            }
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_triage_to_a_plc_without_st_triage_keeps_the_connection() -> None:
    full = TagMap.load()
    old = TagMap(
        namespace_prefix=full.namespace_prefix,
        tags={k: v for k, v in full.tags.items() if not k.startswith("triage.")},
    )

    async def scenario() -> None:
        plc = FakePlc(free_port(), old)  # a PLC application built before alarm triage
        await plc.start()
        try:
            client = BridgeClient(plc.endpoint, full)
            await client.connect()
            msg = TriageMsg(1, AlarmId.ESTOP, TriageAdvice.RELEASE_ESTOP, 1.0, ai=False)
            with pytest.raises(UnknownTagError, match="triage"):
                await client.write_triage(msg)
            assert client.connected
            await client.read_outputs()
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def _without(prefix: str) -> TagMap:
    full = TagMap.load()
    return TagMap(
        namespace_prefix=full.namespace_prefix,
        tags={k: v for k, v in full.tags.items() if not k.startswith(prefix)},
    )


def test_a_missing_node_on_any_other_write_is_a_lost_connection() -> None:
    # CODESYS answers BadNodeIdUnknown for a short time after a download or online change:
    # reconnect (and resolve the nodes again) instead of giving up on the tag
    async def scenario() -> None:
        plc = FakePlc(free_port(), _without("vision."))
        await plc.start()
        try:
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            msg = VisionMsg(1, 7, True, 0, 0.9, 100.0, 0.0, 0.0)
            with pytest.raises(BridgeDisconnectedError):
                await client.write_vision(msg)
            assert not client.connected
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_reconnects_after_server_restart() -> None:
    async def scenario() -> None:
        port = free_port()
        plc = FakePlc(port, TagMap.load())
        await plc.start()
        client = BridgeClient(plc.endpoint, TagMap.load(), backoff_s=(0.2, 0.5))
        await client.connect()
        await plc.stop()
        with pytest.raises(BridgeDisconnectedError):
            await client.read_outputs()
        plc = FakePlc(port, TagMap.load())
        await plc.start()
        try:
            await plc.set("setpoint_seq", 77)
            await client.ensure_connected(timeout_s=10.0)
            assert (await client.read_outputs()).setpoint_seq == 77
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())


def test_send_command_writes_the_hmi_command() -> None:
    async def scenario() -> None:
        plc = FakePlc(free_port(), TagMap.load())
        await plc.start()
        try:
            client = BridgeClient(plc.endpoint, TagMap.load())
            await client.connect()
            await client.send_command(PackMLCommand.START)
            assert await plc.get("hmi.command") == 2
            await client.close()
        finally:
            await plc.stop()

    asyncio.run(scenario())
