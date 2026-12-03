"""Bring the soft-PLC back to Stopped after a recording and leave it there without a twin.

When the twin's bridge ends, the PLC's bridge watchdog aborts the cell (BridgeLost), even from
Stopped. Here the bridge inputs are written as the bridge probe does (heartbeat toggling,
``twin_active`` FALSE: the PLC uses its loopback feedback and the watchdog is off), the alarms are
acknowledged, an abort is cleared (or the cell stopped), and the inputs stay ``twin_active`` FALSE
when this ends, so the cell stays in Stopped.

Usage: ``python tools/uv_run.py python plc_park.py``
"""

import asyncio

from airc.bridge.client import BridgeClient
from airc.bridge.messages import ZERO6, PackMLCommand, PackMLState, PlcInputs
from airc.bridge.tags import TagMap
from airc.common.config import load_config


async def main() -> None:
    client = BridgeClient(load_config().plc.opcua_endpoint, TagMap.load())
    await client.ensure_connected(timeout_s=10.0)
    i = 0

    async def beat(seconds: float) -> PackMLState:
        nonlocal i
        out = await client.read_outputs()
        for _ in range(round(seconds / 0.02)):
            out = await client.read_outputs()
            await client.write_inputs(
                PlcInputs(
                    heartbeat=bool(i % 2), twin_active=False, joint_fb_deg=out.joint_sp_deg,
                    joint_torque_nm=ZERO6, feedback_seq=i, feedback_for_seq=out.setpoint_seq,
                    pe1=False, pe2=False, vacuum_ok=False, bin_full=(False,) * 6,  # type: ignore[arg-type]
                    door_closed=True, estop_ok=True,
                )
            )
            i += 1
            await asyncio.sleep(0.02)
        return PackMLState(out.state)

    state = await beat(1.0)
    print("state:", state.name)
    await client.acknowledge_alarms()
    if state in (PackMLState.ABORTED, PackMLState.ABORTING, PackMLState.CLEARING):
        await client.send_command(PackMLCommand.NONE)
        await beat(0.3)
        await client.send_command(PackMLCommand.CLEAR)
    elif state != PackMLState.STOPPED:
        await client.send_command(PackMLCommand.STOP)
    for _ in range(30):
        state = await beat(0.5)
        if state == PackMLState.STOPPED:
            break
    print("state with twin_active FALSE:", state.name)
    await asyncio.sleep(3.0)
    out = await client.read_outputs()
    d = await client.read_diag()
    print("state 3 s after the last write:", PackMLState(out.state).name, "newest alarm", d.newest_alarm)
    await client.close()


if __name__ == "__main__":
    asyncio.run(main())
