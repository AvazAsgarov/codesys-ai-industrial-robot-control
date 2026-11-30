"""The operator screens (hmi/*.json, from hmi/build_screens.py) against the PLC's panel.

The screens hold no logic: every command FB_HmiPanel turns into a cell command needs a control on
some page, or the right exists only on paper (the role slide, ADR 0010).
"""

import json
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GVL_HMI_PANEL = REPO / "plc" / "src" / "Hmi" / "GVL_HmiPanel.st"
SCREENS = sorted((REPO / "hmi").glob("*.json"))
NOT_ON_A_SCREEN = {"diPin"}  # typed with the keypad; the screen shows only iPinDigits


def _panel_variables() -> list[str]:
    names: list[str] = []
    inside = False
    for raw in GVL_HMI_PANEL.read_text(encoding="utf-8").splitlines():
        line = raw.split("//", 1)[0].strip()
        if line.startswith("VAR_GLOBAL"):
            inside = True
        elif line.startswith("END_VAR"):
            inside = False
        elif inside and (m := re.match(r"(\w+)\s*:", line)):
            names.append(m.group(1))
    return names


def _bindings() -> set[str]:
    """Every GVL_HmiPanel variable a page binds, without its array index."""
    text = "\n".join(p.read_text(encoding="utf-8") for p in SCREENS)
    return set(re.findall(r"GVL_HmiPanel\.(\w+)", text))


def test_screens_exist() -> None:
    assert {p.stem for p in SCREENS} == {"Overview", "Robot", "Alarms", "System"}


def test_every_panel_command_has_a_control() -> None:
    variables = _panel_variables()
    assert {"xStart", "xSuspend", "xShiftReset"} <= set(variables)
    missing = [v for v in variables if v not in NOT_ON_A_SCREEN and v not in _bindings()]
    assert not missing, f"panel variables without a control on any page: {missing}"


def test_suspend_and_unsuspend_sit_with_the_cell_and_shift_reset_on_system() -> None:
    pages = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in SCREENS}

    def page_of(variable: str) -> set[str]:
        return {name for name, page in pages.items() if variable in json.dumps(page["widgets"])}

    assert page_of("GVL_HmiPanel.xSuspend") == {"Overview"}
    assert page_of("GVL_HmiPanel.xUnsuspend") == {"Overview"}
    assert page_of("GVL_HmiPanel.xShiftReset") == {"System"}
    assert page_of("GVL_HmiPanel.xEmptyFullBins") == {"Alarms"}
