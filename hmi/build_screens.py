"""Builds the operator screen descriptions (hmi/*.json) for the CODESYS HMI tool.

Four pages (ISA-101: few, calm pages; colour only for abnormal states):
Overview (the line, bins, efficiency, camera and AI), Robot (joints, jog, speed), Alarms (alarm
lists and the AI's advice) and System (login and recipes).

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
    ("Robot axis group error", "critical"),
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
PREFIX = {"critical": "P1", "error": "P2", "warning": "P3"}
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
    """Alarm rows as lamps (lit while active or unacknowledged), with the priority prefix."""
    return [
        {
            "label": f"{PREFIX[ALARMS[i - 1][1]]} {ALARMS[i - 1][0]}",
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
    """A bin counter: parts placed in bin i since the PLC started."""
    return {
        "type": "value",
        "title": BINS[i],
        "at": [1 + 2 * i, 3, 2, 3],
        "value": f"PRG_Main.fbCell.aBins[{i}].uiCount",
        "unit": "pcs",
        "decimals": 0,
        "min": 0,
        "max": 30,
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
            "at": [1, 1, 12, 2],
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
            "at": [1, 6, 3, 3],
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
            "at": [4, 6, 3, 3],
            "value": "GVL_HmiView.rPartsPerMin",
            "unit": "/min",
            "decimals": 1,
            "min": 0,
            "max": 10,
        },
        {
            "type": "status",
            "title": "Camera and AI",
            "icon": "info",
            "at": [7, 6, 3, 3],
            "items": [
                {"label": "Camera: box", "on": "GVL_HmiView.axVisionClass[0]", "tone": "accent"},
                {"label": "Camera: jar", "on": "GVL_HmiView.axVisionClass[1]", "tone": "accent"},
                {"label": "Camera: can", "on": "GVL_HmiView.axVisionClass[2]", "tone": "accent"},
                {"label": "AI: quality ok", "on": "GVL_HmiView.axDecisionQuality[1]"},
                {"label": "AI: rework", "on": "GVL_HmiView.axDecisionQuality[2]", "tone": "warn"},
                {"label": "AI: scrap", "on": "GVL_HmiView.axDecisionQuality[3]", "tone": "warn"},
            ],
        },
        {
            "type": "status",
            "title": "Safety",
            "icon": "warning",
            "at": [10, 6, 3, 3],
            "items": [
                {"label": "E-stop released", "off": "E-STOP PRESSED", "on": "GVL_Bridge.xEStopOk"},
                {"label": "Door closed", "off": "DOOR OPEN", "on": "GVL_Bridge.xDoorClosed"},
                {"label": "Twin connected", "off": "Twin off", "on": "GVL_Bridge.xTwinActive"},
                {"label": "Alarm pending", "on": "GVL_HmiView.xAnyAlarm", "tone": "warn"},
            ],
        },
    ],
)

robot = page(
    "Robot",
    "Robot",
    "6-axis arm R-1",
    "machine",
    [
        *[
            {
                "type": "bar",
                "title": f"Joint {j}",
                "at": [2 * j - 1, 1, 2, 3],
                "value": f"GVL_Bridge.aJointPosSp[{j}]",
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
                            "mode": "tap",
                        },
                        {
                            "label": f"J{j} +",
                            "variable": f"GVL_HmiPanel.axJogPlus[{j}]",
                            "mode": "tap",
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
                {
                    "label": "Following error warning",
                    "on": "GVL_HmiView.axAlarmActive[6]",
                    "tone": "warn",
                },
                {
                    "label": "Following error fault",
                    "on": "GVL_HmiView.axAlarmActive[7]",
                    "tone": "alarm",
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
            "min": 0,
            "max": 6,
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
            "min": 0,
            "max": 250,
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
            "title": "AI advice for the alarm (THX-02 or rule)",
            "icon": "info",
            "at": [1, 5, 8, 4],
            "items": [
                {"label": text, "on": f"GVL_HmiView.axTriage[{i}]", "tone": "accent"}
                for i, text in enumerate(TRIAGE, start=1)
            ],
        },
        {
            "type": "buttons",
            "title": "Alarm handling",
            "at": [9, 5, 4, 4],
            "items": [
                {"label": "Acknowledge all", "variable": "GVL_HmiPanel.xAckAll", "icon": "check"},
                {"label": "Clear", "variable": "GVL_HmiPanel.xClear", "icon": "reset"},
                {"label": "Abort", "variable": "GVL_HmiPanel.xAbort", "icon": "stop"},
            ],
        },
    ],
)

system = page(
    "System",
    "System",
    "Login and recipes",
    "settings",
    [
        {
            "type": "mode",
            "title": "Role",
            "icon": "user",
            "at": [1, 1, 6, 2],
            "variable": "GVL_HmiPanel.iLoginRole",
            "options": ["Operator", "Maintenance", "Engineer"],
            "values": ["1", "2", "3"],
        },
        {
            "type": "setpoint",
            "title": "PIN",
            "icon": "login",
            "at": [1, 3, 3, 3],
            "variable": "GVL_HmiPanel.diPin",
            "min": 0,
            "max": 9999,
            "step": 1,
            "decimals": 0,
        },
        {
            "type": "buttons",
            "title": "Session",
            "at": [4, 3, 3, 3],
            "items": [
                {"label": "Log in", "variable": "GVL_HmiPanel.xLogin", "icon": "login"},
                {"label": "Log out", "variable": "GVL_HmiPanel.xLogout", "icon": "user"},
            ],
        },
        {
            "type": "status",
            "title": "Logged in as",
            "icon": "user",
            "at": [7, 1, 6, 5],
            "items": [
                {
                    "label": "Not logged in: Stop and Abort only",
                    "on": "GVL_HmiView.xLoggedOut",
                    "tone": "warn",
                },
                {
                    "label": "Operator: run the cell",
                    "on": "GVL_HmiView.xRoleOperator",
                    "tone": "accent",
                },
                {
                    "label": "Maintenance: + mode, jog, recipes",
                    "on": "GVL_HmiView.xRoleMaintenance",
                    "tone": "accent",
                },
                {
                    "label": "Engineer: all rights",
                    "on": "GVL_HmiView.xRoleEngineer",
                    "tone": "accent",
                },
            ],
        },
        {
            "type": "mode",
            "title": "Recipe",
            "icon": "recipe",
            "at": [1, 6, 4, 3],
            "variable": "GVL_HmiPanel.iRecipeSelect",
            "options": ["Standard", "HighSpeed"],
            "values": ["0", "1"],
        },
        {
            "type": "buttons",
            "title": "Recipe",
            "at": [5, 6, 2, 3],
            "items": [{"label": "Apply", "variable": "GVL_HmiPanel.xRecipeApply", "icon": "check"}],
        },
        {
            "type": "value",
            "title": "Belt speed (recipe)",
            "icon": "speed",
            "at": [7, 6, 3, 3],
            "value": "GVL_HmiView.rBeltSpeed",
            "unit": "mm/s",
            "decimals": 0,
        },
        {
            "type": "value",
            "title": "Robot speed (recipe)",
            "icon": "speed",
            "at": [10, 6, 3, 3],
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
