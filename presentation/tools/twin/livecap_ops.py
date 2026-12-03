"""Operator-step times of a live fault run -> assets/video/fault-scenario-<fault>.ops.json.

Joins the capture log (``recordings/fault_<fault>.capture.json``: clicks, screenshots, the PLC
monitor's state changes over OPC UA) with the recording (``recordings/fault_<fault>.json/.jsonl``:
the fault events and the PLC state of every 20 ms bridge cycle). All times are seconds from the
recording's first bridge cycle (t = 0 of the .jsonl / .npz).

Usage: ``python livecap_ops.py estop|door|bridge|binfull``
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DECK = HERE.parents[1]
STATE = {1: "CLEARING", 2: "STOPPED", 3: "STARTING", 4: "IDLE", 5: "SUSPENDED", 6: "EXECUTE",
         7: "STOPPING", 8: "ABORTING", 9: "ABORTED", 13: "SUSPENDING", 14: "UNSUSPENDING", 15: "RESETTING"}
ALARM = ["None", "EStop", "DoorOpen", "BridgeLost", "AxisGroupError", "ConveyorError",
         "FollowingErrorWarn", "FollowingErrorFault", "FeedbackStale", "VacuumNoGrip", "VacuumLost",
         "PartMissed", "BinFull", "VisionMissing", "DecisionFallback", "LowConfidence", "QueueOverflow"]
CAUSE = {"estop": ("estop_ok", False), "door": ("door_closed", False), "bridge": ("twin_active", None),
         "binfull": ("bin_full", None)}
# fault_variants.py's capture numbers -> our files
CAPTURES = {"abort": ["0", "1", "2", "3", "4", "5"], "suspend": ["0", "1", "2", "3"]}
BINS = ["TypeA", "TypeB", "TypeC", "Rework", "Scrap", "Quarantine"]
# boxes [x, y, w, h] measured on the new build's 1920 x 1080 captures (Alarms page and bottom bar)
BOXES = {
    "p1_row": "[160, 165 + 43.6 * i, 300, 44], i = 0 Emergency stop pressed, 1 Safety door open, 2 Twin bridge lost",
    "p3_row_bin_full": [1344, 252, 250, 44],
    "p3_row_following_error_warning": [1344, 165, 300, 44],
    "advice_row": "[160, 600 + 43.6 * i, 330, 44], i = 0 Release the emergency stop, 1 Close the safety door, "
                  "2 Check the twin bridge, 3 Empty the full bin",
    "advice_from_thx02": [1050, 600, 240, 44],
    "advice_from_rule": [1050, 644, 240, 44],
    "thx02_confidence_value": [1040, 840, 260, 80],
    "ack": [1350, 701, 255, 67],
    "clear": [1619, 701, 255, 67],
    "abort": [1350, 782, 255, 67],
    "empty": [1619, 782, 255, 67],
    "reset": [1272, 999, 199, 67],
    "start": [1485, 999, 199, 67],
    "stop": [1698, 999, 199, 67],
    "rail_overview": [12, 99, 101, 87], "rail_robot": [12, 192, 101, 87], "rail_alarms": [12, 285, 101, 87],
    "rail_system": [12, 378, 101, 87],
    "system_role_operator": [178, 197, 268, 66], "system_role_maintenance": [449, 197, 268, 66],
    "system_role_engineer": [719, 197, 268, 66], "system_keypad_row": [174, 415, 817, 67],
    "system_log_in": [615, 632, 181, 67], "system_log_out": [810, 632, 181, 67],
    "note": "fault_variants.py's placeholder BTN['empty'] = [1346, 782, ...] is the Abort button in the new "
            "layout; Empty full bins is the right-hand button of the second row",
}


def main(k: str) -> None:
    rec = HERE / "recordings" / f"fault_{k}"
    cap = json.loads((HERE / "recordings" / f"fault_{k}.capture.json").read_text(encoding="utf-8"))
    meta = json.loads(rec.with_suffix(".json").read_text(encoding="utf-8"))
    lines = [json.loads(x) for x in rec.with_suffix(".jsonl").read_text(encoding="utf-8").splitlines()]
    kind = "suspend" if k == "binfull" else "abort"

    # PLC state per bridge cycle (the recording) - no samples while the bridge is lost
    rec_states, prev = [], None
    for ln in lines:
        st = ln["plc"]["state"]
        if st != prev:
            rec_states.append({"t": ln["t"], "eState": STATE.get(st, str(st)),
                               "newest_alarm": ALARM[ln["plc"]["diag"]["newest_alarm"]]})
            prev = st
    gaps = [(round(a["t"], 3), round(b["t"], 3)) for a, b in zip(lines, lines[1:], strict=False) if b["t"] - a["t"] > 0.25]
    faults = [e for e in meta["events"] if e["kind"] == "fault"]
    ev = cap["events"]
    clicks = [e for e in ev if e["kind"] == "click"]
    shots = [e for e in ev if e["kind"] == "shot" and "/shots/fault/" in e["file"]]
    opc = cap["eState"]

    def first(pred, items, after=-1e9):  # noqa: ANN001, ANN202
        return next((x for x in items if x["t"] > after and pred(x)), None)

    t_exec0 = first(lambda s: s["eState"] == "EXECUTE", opc)["t"]
    if kind == "abort":
        t_fault = next(f["t"] for f in faults if f["start"])
        t_fixed = next(f["t"] for f in faults if not f["start"])
    else:  # the full sensor of the bin the third part filled
        t_fault = first(lambda s: any(s["bin_full"]), cap["inputs"])["t"]
        t_fixed = first(lambda s: not any(s["bin_full"]), cap["inputs"], t_fault)["t"]
    t_left = first(lambda s: s["eState"] != "EXECUTE", opc, t_exec0)["t"]
    t_back = first(lambda s: s["eState"] == "EXECUTE", opc, t_left)["t"]
    adv = first(lambda a: a["advice"] != "None", cap["triage"], t_fault - 0.5)
    t_alarms = first(lambda c: c["target"] == "rail:alarms", clicks, t_fault)["t"]

    def click(target: str, after: float = -1e9) -> float | None:
        c = first(lambda c: c["target"] == target, clicks, after)
        return c["t"] if c else None

    steps = [("execute_first", t_exec0, "the cell reaches Execute (Reset + Start over OPC UA by the recorder)"),
             ("fault", t_fault, "fault injected by the scenario" if kind == "abort" else "the third Type B part fills its bin: full sensor TRUE"),
             ("left_execute", t_left, "eState leaves Execute (OPC UA monitor)"),
             ("alarms", t_alarms, "operator opens the Alarms page"),
             ("advice", adv["t"] if adv else None, f"advice written: {adv['text']} ({adv['source']}, {adv['confidence']})" if adv else "no advice"),
             ("fixed", t_fixed, "the cause removed (scenario: E-stop released / door closed / bridge back)" if kind == "abort" else "bin emptied: full sensor FALSE")]
    if kind == "abort":
        t_op = click("log_in", t_fault)
        steps += [("login_operator", t_op, "Log in pressed (Operator, PIN typed before)"),
                  ("ack", click("ack_all", t_fault), "Acknowledge all"),
                  ("login_maintenance", click("log_in", t_op + 0.01), "Log in pressed (Maintenance)"),
                  ("clear", click("clear", t_fault), "Clear"),
                  ("reset", click("reset", t_fault), "Reset"),
                  ("start", click("start", t_fault), "Start"),
                  ("execute", t_back, "back in Execute")]
    else:
        unsusp = first(lambda s: s["eState"] == "UNSUSPENDING", opc, t_left)
        steps += [("login_maintenance", click("log_in", t_fault), "Log in pressed (Maintenance)"),
                  ("empty", click("empty_full_bins", t_fault), "Empty full bins"),
                  ("unsuspend", unsusp["t"] if unsusp else None, "eState UNSUSPENDING"),
                  ("execute", t_back, "back in Execute")]
    files = {Path(s["file"]).stem: s for s in shots}
    if k == "binfull":
        full = first(lambda s: any(s["bin_full"]), cap["inputs"])["bin_full"].index(True)
        cause = {"variable": f"GVL_Bridge.axBinFull[{full}]", "bin": BINS[full], "bad": "TRUE", "good": "FALSE",
                 "how": f"bin_capacity 3 in the scenario: the third part placed in the {BINS[full]} bin sets the "
                        "twin's full sensor; Empty full bins (FB_Bin.Empty, audiBinEmptySeq) makes the bridge empty "
                        "the twin's bin"}
    else:
        fk = next(f["fault"] for f in faults if f["start"])
        var = {"estop": "GVL_Bridge.xEStopOk", "door": "GVL_Bridge.xDoorClosed",
               "bridge": "GVL_Bridge.xHeartbeat (stops toggling) -> PLC bridge watchdog"}[k]
        cause = {"variable": var, "bad": "FALSE" if k != "bridge" else "no heartbeat",
                 "good": "TRUE" if k != "bridge" else "heartbeat again",
                 "how": f"scenario fault {fk['kind']} at {fk['at_s']} s for {fk['duration_s']} s (the e2e tests' "
                        "mechanism: the twin runner's FaultTimeline)"}
    ops = {
        "fault": k,
        "kind": kind,
        "cause": cause,
        "hmi_boxes_measured": BOXES,
        "clock": "seconds from the recording's first 20 ms bridge cycle (t = 0 of recordings/fault_<fault>.jsonl/.npz)",
        "recording": f"presentation/tools/twin/recordings/fault_{k}",
        "scenario": str(Path(cap["scenario"]).relative_to(DECK.parent)).replace("\\", "/"),
        "recovery_s": round(t_back - t_left, 3),
        "recovery_note": "eState leaves Execute -> eState back in Execute (OPC UA monitor, 50 ms poll)",
        "suggested_video_start": round(t_fault - 3.0, 3),
        "steps": [{"event": n, "t": None if t is None else round(t, 3), "what": w} for n, t, w in steps],
        "fault_variants_E": {n: (None if t is None else round(t - (t_fault - 3.0), 3)) for n, t, _ in steps
                             if n not in ("execute_first", "left_execute", "login_operator", "login_maintenance")},
        "fault_variants_E_note": "the same events relative to suggested_video_start (the fault at 3.0 s)",
        "hmi_captures": [{"n": n, "file": files[n]["file"], "t": files[n]["t"]} for n in CAPTURES[kind] if n in files],
        "screenshots": [{"name": Path(s["file"]).stem, "file": s["file"], "t": s["t"], "what": s["note"],
                         "eState": s["plc_state"], "newest_alarm": s["alarm"], "advice": s["advice"],
                         "advice_source": None if s["advice"] == "None" else ("THX-02" if s["advice_ai"] else "Rule"),
                         "advice_confidence": None if s["advice"] == "None" else s["advice_conf"]}
                        for s in shots],
        "clicks": [{"t": c["t"], "target": c["target"], "x": c["x"], "y": c["y"]} for c in clicks],
        "eState_opcua": opc,
        "eState_recording": rec_states,
        "recording_gaps": gaps,
        "advice": cap["triage"],
        "scenario_faults": faults,
        "inputs": cap["inputs"],
    }
    out = DECK / "assets" / "video" / f"fault-scenario-{k}.ops.json"
    out.write_text(json.dumps(ops, indent=1) + "\n", encoding="utf-8")
    print(out, "recovery", ops["recovery_s"], "s")
    for s in ops["steps"]:
        print(f"  {s['event']:<18} {s['t']}")


if __name__ == "__main__":
    main(sys.argv[1])
