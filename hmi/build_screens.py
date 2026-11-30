"""Builds the operator screen descriptions (hmi/*.json) for the CODESYS HMI tool.

Four pages (ISA-101: few, calm pages; colour only for abnormal states):
Overview (the line, bins, efficiency, camera and AI, Suspend / Unsuspend), Robot (measured
joints, jog, speed), Alarms (alarm lists, the advice and who gave it, emptying full bins) and
System (login, recipes, shift reset).

The screens bind only to GVL_HmiView / GVL_HmiPanel / GVL_Bridge; texts, permissions and state
groups come from FB_HmiView and FB_HmiPanel (no logic in the visualization). Layout rules that
keep the native export readable: no STRING values in value cards (STRINGs only in the top bar),
counts with 0 decimals and short units, at most six rows of lamps per three grid rows, cards
two or more columns wide.
Run: python hmi/build_screens.py
"""

import json
from collections.abc import Iterable
from pathlib import Path

HERE = Path(__file__).parent
ACCENT = "#2F5D8A"

# GVL_AlarmDefs order (row i = E_AlarmId i): short label, ISA-18.2 priority
ALARMS = [
    ("Emergency stop pressed", "critical"),
    ("Safety door open", "critical"),
    ("Twin bridge lost", "critical"),
    ("Robot axis error", "critical"),
    ("Conveyor axis error", "error"),
    ("Following error warning", "warning"),
    ("Following error fault", "critical"),
    ("Joint feedback stale", "critical"),
    ("No vacuum at grip", "error"),
    ("Vacuum lost in transfer", "error"),
    ("Part passed unpicked", "warning"),
    ("A bin is full", "warning"),
    ("No vision result", "warning"),
    ("AI decision late", "warning"),
    ("Low vision confidence", "warning"),
    ("Part queue full", "error"),
]
TONE = {"critical": "alarm", "error": "alarm", "warning": "warn"}
TRIAGE = [
    "Release the emergency stop",
    "Close the safety door",
    "Check the twin bridge",
    "Empty the full bin",
    "Check the gripper",
    "Check the camera",
    "Check the robot",
    "Call maintenance",
]
BINS = ["Type A (box)", "Type B (jar)", "Type C (can)", "Rework", "Scrap", "Quarantine"]
BIN_VALUES = ["uiGood", None, None, "uiRework", "uiScrap", "uiQuarantine"]
JOINT_RANGE = (180, 180, 180, 360, 180, 360)  # bar scale per joint [deg]: wrist axes turn further


def alarm_lamps(rows: Iterable[int]) -> list[dict[str, str]]:
    """Alarm rows as lamps (lit while active or unacknowledged); the card gives the priority."""
    return [
        {
            "label": ALARMS[i - 1][0],
            "on": f"GVL_HmiView.axAlarm[{i}]",
            "tone": TONE[ALARMS[i - 1][1]],
        }
        for i in rows
    ]


machine = {
    "states": [
        {"on": "GVL_HmiView.xAborted", "text": "Aborted", "tone": "alarm", "icon": "fault"},
        {"on": "GVL_HmiView.xHeld", "text": "Suspended", "tone": "warn", "icon": "pause"},
        {"on": "GVL_HmiView.xActing", "text": "Changing state", "tone": "warn"},
        {"on": "GVL_HmiView.xManual", "text": "Manual", "tone": "accent", "icon": "manual"},
        {"on": "GVL_HmiView.xExecute", "text": "Execute", "tone": "neutral", "icon": "play"},
        {"on": "GVL_HmiView.xIdle", "text": "Idle", "tone": "neutral"},
    ],
    "idle": {"text": "Stopped", "tone": "neutral", "icon": "stop"},
    "detail": "GVL_HmiView.sPickStep",
    "start": "GVL_HmiPanel.xStart",
    "stop": "GVL_HmiPanel.xStop",
    "reset": "GVL_HmiPanel.xReset",
    "mode": {
        "variable": "GVL_HmiPanel.iModeSelect",
        "options": ["Production", "Maintenance", "Manual"],
        "values": ["1", "2", "3"],
    },
}
info = [
    {"label": "State", "value": "GVL_HmiView.sState"},
    {"label": "Mode", "value": "GVL_HmiView.sMode"},
    {"label": "User", "value": "GVL_HmiView.sUser"},
    {"label": "Message", "value": "GVL_HmiView.sDenied"},
]


def page(name: str, title: str, subtitle: str, icon: str, widgets: list[dict]) -> dict:
    """One page with the shared frame: top bar info and the machine bar."""
    return {
        "name": name,
        "title": title,
        "subtitle": subtitle,
        "icon": icon,
        "size": "1920x1080",
        "accent": ACCENT,
        "info": info,
        "machine": machine,
        "widgets": widgets,
    }


def bin_card(i: int) -> dict:
    """A bin counter: parts in bin i (since the PLC started or the bin was last emptied)."""
    return {
        "type": "value",
        "title": BINS[i],
        "at": [1 + 2 * i, 4, 2, 2],
        "value": f"PRG_Main.fbCell.aBins[{i}].uiCount",
        "unit": "pcs",
        "decimals": 0,
        "bands": [{"from": 0, "tone": "accent"}, {"from": 27, "tone": "warn"}],
    }


overview = page(
    "Overview",
    "Sorting cell",
    "Robot pick-and-place line",
    "home",
    [
        {
            "type": "line",
            "title": "Line",
            "at": [1, 1, 12, 3],
            "stations": [
                {
                    "name": "Conveyor",
                    "tag": "CV-101",
                    "symbol": "conveyor",
                    "on": "GVL_HmiView.xBeltRunning",
                    "fault": "GVL_HmiView.axAlarmActive[5]",
                    "screen": "Robot",
                },
                {
                    "name": "Camera",
                    "tag": "PE-1",
                    "symbol": "camera",
                    "on": "GVL_Bridge.xPE1",
                    "warning": "GVL_HmiView.axAlarm[13]",
                    "screen": "Alarms",
                },
                {
                    "name": "Robot",
                    "tag": "R-1",
                    "symbol": "robot6",
                    "on": "GVL_HmiView.xRobotMoving",
                    "fault": "GVL_HmiView.axAlarmActive[4]",
                    "warning": "GVL_HmiView.axAlarmActive[6]",
                    "manual": "GVL_HmiView.xManual",
                    "screen": "Robot",
                },
                {
                    "name": "Gripper",
                    "tag": "VG-1",
                    "symbol": "gripper",
                    "on": "GVL_Bridge.xVacuumOn",
                    "fault": "GVL_HmiView.axAlarm[10]",
                    "warning": "GVL_HmiView.axAlarm[9]",
                    "screen": "Robot",
                },
                {
                    "name": "Bins",
                    "tag": "BN-1..6",
                    "symbol": "bin",
                    "on": "GVL_HmiView.xExecute",
                    "warning": "GVL_HmiView.xAnyBinFull",
                    "screen": "Alarms",
                },
            ],
        },
        *[bin_card(i) for i in range(6)],
        {
            "type": "value",
            "title": "Efficiency (OEE)",
            "icon": "power",
            "at": [1, 6, 2, 3],
            "value": "GVL_HmiView.rOeePct",
            "unit": "%",
            "decimals": 0,
            "min": 0,
            "max": 100,
        },
        {
            "type": "value",
            "title": "Parts per minute",
            "icon": "speed",
            "at": [3, 6, 2, 3],
            "value": "GVL_HmiView.rPartsPerMin",
            "unit": "/min",
            "decimals": 1,
            "min": 0,
            "max": 10,
        },
        {
            "type": "status",
            "title": "Camera sees",
            "icon": "info",
            "at": [5, 6, 2, 3],
            "items": [
                {"label": "Box", "on": "GVL_HmiView.axVisionClass[0]", "tone": "accent"},
                {"label": "Jar", "on": "GVL_HmiView.axVisionClass[1]", "tone": "accent"},
                {"label": "Can", "on": "GVL_HmiView.axVisionClass[2]", "tone": "accent"},
            ],
        },
        {
            "type": "status",
            "title": "AI quality",
            "icon": "check",
            "at": [7, 6, 2, 3],
            "items": [
                {"label": "Good", "on": "GVL_HmiView.axDecisionQuality[1]"},
                {"label": "Rework", "on": "GVL_HmiView.axDecisionQuality[2]", "tone": "warn"},
                {"label": "Scrap", "on": "GVL_HmiView.axDecisionQuality[3]", "tone": "warn"},
            ],
        },
        {
            "type": "status",
            "title": "Safety",
            "icon": "warning",
            "at": [9, 6, 2, 3],
            "items": [
                {"label": "E-stop released", "off": "E-STOP PRESSED", "on": "GVL_Bridge.xEStopOk"},
                {"label": "Door closed", "off": "DOOR OPEN", "on": "GVL_Bridge.xDoorClosed"},
                {"label": "Twin connected", "off": "Twin off", "on": "GVL_Bridge.xTwinActive"},
                {"label": "Alarm pending", "on": "GVL_HmiView.xAnyAlarm", "tone": "warn"},
            ],
        },
        {  # with the cell's state; the bottom bar of the frame holds only Reset, Start and Stop
            "type": "buttons",
            "title": "Pause",
            "icon": "pause",
            "at": [11, 6, 2, 3],
            "items": [
                {"label": "Suspend", "variable": "GVL_HmiPanel.xSuspend", "icon": "pause"},
                {"label": "Unsuspend", "variable": "GVL_HmiPanel.xUnsuspend", "icon": "play"},
            ],
        },
    ],
)

robot = page(
    "Robot",
    "Robot",
    "6-axis arm R-1, measured joints",
    "machine",
    [
        *[  # the twin's measured position; the marker is the PLC's setpoint
            {
                "type": "bar",
                "title": f"Joint {j}",
                "at": [2 * j - 1, 1, 2, 3],
                "value": f"GVL_Bridge.aJointPosFb[{j}]",
                "set": f"GVL_Bridge.aJointPosSp[{j}]",
                "min": -JOINT_RANGE[j - 1],
                "max": JOINT_RANGE[j - 1],
                "unit": "deg",
                "decimals": 0,
            }
            for j in range(1, 7)
        ],
        *[
            {
                "type": "buttons",
                "title": title,
                "icon": "manual",
                "at": [col, 4, 3, 3],
                "items": [
                    item
                    for j in joints
                    for item in (
                        {
                            "label": f"J{j} -",
                            "variable": f"GVL_HmiPanel.axJogMinus[{j}]",
                            "action": "tap",
                        },
                        {
                            "label": f"J{j} +",
                            "variable": f"GVL_HmiPanel.axJogPlus[{j}]",
                            "action": "tap",
                        },
                    )
                ],
            }
            for title, col, joints in (
                ("Jog J1 to J3", 1, (1, 2, 3)),
                ("Jog J4 to J6", 4, (4, 5, 6)),
            )
        ],
        {
            "type": "status",
            "title": "Robot",
            "icon": "info",
            "at": [7, 4, 3, 3],
            "items": [
                {
                    "label": "Jog allowed",
                    "off": "Jog locked",
                    "on": "GVL_HmiView.xJogPermitted",
                    "tone": "accent",
                },
                {"label": "Moving", "off": "At rest", "on": "GVL_HmiView.xRobotMoving"},
                {"label": "Vacuum on", "off": "Vacuum off", "on": "GVL_Bridge.xVacuumOn"},
                {"label": "Twin connected", "off": "Twin off", "on": "GVL_Bridge.xTwinActive"},
                {
                    "label": "Following error",
                    "on": "GVL_HmiView.axAlarmActive[6]",
                    "tone": "warn",
                },
            ],
        },
        {
            "type": "setpoint",
            "title": "Speed override",
            "icon": "speed",
            "at": [10, 4, 3, 3],
            "variable": "GVL_HmiPanel.rOverride",
            "min": 0.1,
            "max": 1.0,
            "step": 0.1,
            "decimals": 1,
        },
        {
            "type": "value",
            "title": "Largest following error, last minute",
            "icon": "machine",
            "at": [1, 7, 6, 2],
            "value": "GVL_HmiView.arFollowErrHistory[12]",
            "unit": "deg",
            "decimals": 2,
            "bands": [
                {"from": 0, "tone": "accent"},
                {"from": 2, "tone": "warn"},
                {"from": 5, "tone": "alarm"},
            ],
        },
        {
            "type": "value",
            "title": "Belt speed",
            "icon": "speed",
            "at": [7, 7, 6, 2],
            "value": "GVL_Bridge.lrBeltVel",
            "unit": "mm/s",
            "decimals": 0,
        },
    ],
)

alarms = page(
    "Alarms",
    "Alarms",
    "P1 critical, P2 error, P3 warning",
    "alarm",
    [
        {
            "type": "status",
            "title": "P1 critical",
            "icon": "alarm",
            "at": [1, 1, 4, 4],
            "items": alarm_lamps((1, 2, 3, 4, 7, 8)),
        },
        {
            "type": "status",
            "title": "P2 error",
            "icon": "alarm",
            "at": [5, 1, 4, 4],
            "items": alarm_lamps((5, 9, 10, 16)),
        },
        {
            "type": "status",
            "title": "P3 warning",
            "icon": "warning",
            "at": [9, 1, 4, 4],
            "items": alarm_lamps((6, 11, 12, 13, 14, 15)),
        },
        {
            "type": "status",
            "title": "Advice for the alarm",
            "icon": "info",
            "at": [1, 5, 6, 4],
            "items": [
                {"label": text, "on": f"GVL_HmiView.axTriage[{i}]", "tone": "accent"}
                for i, text in enumerate(TRIAGE, start=1)
            ],
        },
        {
            "type": "status",
            "title": "Advice from",
            "icon": "info",
            "at": [7, 5, 2, 2],
            "items": [
                {"label": "THX-02 (AI)", "on": "GVL_HmiView.xTriageAi", "tone": "accent"},
                {"label": "Rule (fallback)", "on": "GVL_HmiView.xTriageRule", "tone": "accent"},
            ],
        },
        {
            "type": "value",
            "title": "THX-02 confidence",
            "icon": "info",
            "at": [7, 7, 2, 2],
            "value": "GVL_HmiView.rTriageConfPct",
            "unit": "%",
            "decimals": 0,
        },
        {
            "type": "buttons",
            "title": "Alarm handling",
            "at": [9, 5, 4, 4],
            "items": [
                {"label": "Acknowledge all", "variable": "GVL_HmiPanel.xAckAll", "icon": "check"},
                {"label": "Clear", "variable": "GVL_HmiPanel.xClear", "icon": "reset"},
                {"label": "Abort", "variable": "GVL_HmiPanel.xAbort", "icon": "stop"},
                {
                    "label": "Empty full bins",
                    "variable": "GVL_HmiPanel.xEmptyFullBins",
                    "icon": "level",
                },
            ],
        },
    ],
)

system = page(
    "System",
    "System",
    "Login, recipes and shift",
    "settings",
    [
        {
            "type": "mode",
            "at": [1, 1, 6, 2],
            "title": "Role",
            "icon": "user",
            "variable": "GVL_HmiPanel.iLoginRole",
            "options": ["Operator", "Maintenance", "Engineer"],
            "values": ["1", "2", "3"],
        },
        {  # one row of keys: the toolkit lays out buttons in a row, two columns or one
            "type": "buttons",
            "at": [1, 3, 6, 2],
            "title": "PIN keypad",
            "icon": "login",
            "items": [
                *[
                    {"label": str(d), "variable": f"GVL_HmiPanel.axPinKey[{d}]", "action": "tap"}
                    for d in (1, 2, 3, 4, 5, 6, 7, 8, 9, 0)
                ],
                {
                    "label": "C",
                    "variable": "GVL_HmiPanel.xPinClear",
                    "action": "tap",
                    "icon": "reset",
                },
            ],
        },
        {
            "type": "value",
            "at": [1, 5, 3, 2],
            "title": "PIN digits",
            "icon": "login",
            "value": "GVL_HmiPanel.iPinDigits",
            "unit": "of 4",
            "decimals": 0,
        },
        {
            "type": "buttons",
            "at": [4, 5, 3, 2],
            "title": "Session",
            "icon": "user",
            "items": [
                {
                    "label": "Log in",
                    "variable": "GVL_HmiPanel.xLogin",
                    "action": "tap",
                    "icon": "login",
                },
                {
                    "label": "Log out",
                    "variable": "GVL_HmiPanel.xLogout",
                    "action": "tap",
                    "icon": "user",
                },
            ],
        },
        {
            "type": "status",
            "at": [7, 1, 6, 4],
            "title": "Logged in as",
            "icon": "user",
            "items": [
                {
                    "label": "Nobody: only Stop and Abort",
                    "on": "GVL_HmiView.xLoggedOut",
                    "tone": "warn",
                },
                {
                    "label": "Operator: runs the cell",
                    "on": "GVL_HmiView.xRoleOperator",
                    "tone": "accent",
                },
                {
                    "label": "Maintenance: + mode, jog, speed, empty bins",
                    "on": "GVL_HmiView.xRoleMaintenance",
                    "tone": "accent",
                },
                {
                    "label": "Engineer: + recipes, shift reset",
                    "on": "GVL_HmiView.xRoleEngineer",
                    "tone": "accent",
                },
            ],
        },
        {
            "type": "buttons",
            "at": [7, 5, 3, 2],
            "title": "Shift",
            "icon": "time",
            "items": [
                {
                    "label": "Shift reset",
                    "variable": "GVL_HmiPanel.xShiftReset",
                    "action": "tap",
                    "icon": "reset",
                }
            ],
        },
        {
            "type": "value",
            "at": [10, 5, 3, 2],
            "title": "Parts this shift",
            "icon": "count",
            "value": "GVL_HmiView.uiTotal",
            "unit": "pcs",
            "decimals": 0,
        },
        {
            "type": "mode",
            "at": [1, 7, 4, 2],
            "title": "Recipe",
            "icon": "recipe",
            "variable": "GVL_HmiPanel.iRecipeSelect",
            "options": ["Standard", "High speed"],
            "values": ["0", "1"],
        },
        {
            "type": "buttons",
            "at": [5, 7, 2, 2],
            "title": "Load recipe",
            "icon": "recipe",
            "items": [
                {
                    "label": "Apply",
                    "variable": "GVL_HmiPanel.xRecipeApply",
                    "action": "tap",
                    "icon": "check",
                }
            ],
        },
        {
            "type": "value",
            "at": [7, 7, 3, 2],
            "title": "Belt speed",
            "icon": "speed",
            "value": "GVL_HmiView.rBeltSpeed",
            "unit": "mm/s",
            "decimals": 0,
        },
        {
            "type": "value",
            "at": [10, 7, 3, 2],
            "title": "Robot speed",
            "icon": "speed",
            "value": "GVL_HmiView.rLinVelocity",
            "unit": "mm/s",
            "decimals": 0,
        },
    ],
)

PAGES = (overview, robot, alarms, system)

if __name__ == "__main__":
    for old in HERE.glob("*.json"):
        old.unlink()
    for screen in PAGES:
        path = HERE / f"{screen['name']}.json"
        path.write_text(json.dumps(screen, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("written:", ", ".join(s["name"] for s in PAGES))
