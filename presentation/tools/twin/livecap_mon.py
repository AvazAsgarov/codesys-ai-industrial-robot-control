"""PLC monitor for the live HMI capture: prints one JSON line per change of the cell's state.

Reads GVL_Bridge over its own OPC UA session every 50 ms (state, mode, newest alarm, the triage
advice, the safety inputs, the full-bin sensors and empty counters) and prints a line whenever a
value changes, stamped with ``time.perf_counter()`` (one clock for every process on Windows, so
the capture driver can put the lines on the recording's time axis). Runs until killed.

Usage (from the repository, the soft-PLC running): ``.venv/Scripts/python livecap_mon.py``
"""

import asyncio
import json
import sys
import time

from asyncua import Client

from airc.common.config import load_config

P = "ns=4;s=|var|CODESYS Control Win V3 x64.Application.GVL_Bridge."
NODES = {
    "state": "eState",
    "mode": "eMode",
    "alarm": "eNewestAlarm",
    "alarm_critical": "xAlarmCritical",
    "alarm_error": "xAlarmError",
    "triage_alarm": "stTriage.eAlarm",
    "triage_advice": "stTriage.eAdvice",
    "triage_conf": "stTriage.rConfidence",
    "triage_ai": "stTriage.xAi",
    "triage_seq": "stTriage.udiSeq",
    "estop_ok": "xEStopOk",
    "door_closed": "xDoorClosed",
    "twin_active": "xTwinActive",
    "bin_full": "axBinFull",
    "bin_empty_seq": "audiBinEmptySeq",
    "vacuum_on": "xVacuumOn",
}


def _plain(v: object) -> object:
    if isinstance(v, float):
        return round(v, 4)
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    return v


async def main() -> None:
    client = Client(load_config().plc.opcua_endpoint, timeout=4)
    await client.connect()
    nodes = [client.get_node(P + path) for path in NODES.values()]
    last: dict[str, object] = {}
    try:
        while True:
            t = time.perf_counter()
            try:
                values = await client.read_values(nodes)
            except Exception as exc:  # noqa: BLE001 - keep watching; the line says why
                print(json.dumps({"perf": t, "read_failed": type(exc).__name__}), flush=True)
                await asyncio.sleep(0.2)
                continue
            now = {k: _plain(v) for k, v in zip(NODES, values, strict=True)}
            changed = {k: v for k, v in now.items() if last.get(k) != v}
            if changed:
                print(json.dumps({"perf": round(t, 4), "changed": sorted(changed), **now}), flush=True)
                last = now
            await asyncio.sleep(max(0.0, 0.05 - (time.perf_counter() - t)))
    finally:
        await client.disconnect()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        sys.exit(0)
