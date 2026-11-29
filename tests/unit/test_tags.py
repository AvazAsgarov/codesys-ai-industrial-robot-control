"""The OPC UA tag map (config/opcua_tags.yaml) against the PLC sources."""

import re
from pathlib import Path

import pytest

from airc.bridge.tags import TagMap

REPO = Path(__file__).resolve().parents[2]
GVL_BRIDGE = REPO / "plc" / "src" / "Comm" / "GVL_Bridge.st"
TYPES = REPO / "plc" / "src" / "Types"
# OPC UA variant of each IEC type the tag map uses (CODESYS publishes an enum as Int32)
IEC_VARIANT = {
    "BOOL": "Boolean",
    "BYTE": "Byte",
    "INT": "Int16",
    "UINT": "UInt16",
    "DINT": "Int32",
    "UDINT": "UInt32",
    "REAL": "Float",
    "LREAL": "Double",
}


def _declarations(path: Path, start: str, end: str) -> dict[str, str]:
    """``name: TYPE`` of every declaration between the lines ``start`` and ``end``."""
    out: dict[str, str] = {}
    inside = False
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("//", 1)[0].strip()
        if line.startswith(start):
            inside = True
        elif line.startswith(end):
            inside = False
        elif inside and (m := re.match(r"(\w+)\s*:\s*([\w.]+)", line)):
            out[m.group(1)] = m.group(2)
    return out


def _variant(iec_type: str) -> str:
    if iec_type.startswith("E_"):
        assert (TYPES / f"{iec_type}.st").is_file(), iec_type
        return "Int32"
    return IEC_VARIANT[iec_type]


def test_tag_map_has_every_gvl_bridge_var() -> None:
    tags = TagMap.load()
    paths = {tag.path for tag in tags.tags.values()}
    variables = _declarations(GVL_BRIDGE, "VAR_GLOBAL", "END_VAR")
    assert "xTwinActive" in variables
    for var in variables:
        full = f"GVL_Bridge.{var}"
        assert any(p == full or p.startswith(full + ".") for p in paths), full


def test_node_id_uses_the_codesys_prefix() -> None:
    tags = TagMap.load()
    assert tags.node_id("state") == (
        "ns=4;s=|var|CODESYS Control Win V3 x64.Application.GVL_Bridge.eState"
    )
    assert tags.tags["vision.seq"].path == "GVL_Bridge.stVision.udiSeq"
    assert tags.tags["joint_fb_deg"].variant == "Double"


def test_unknown_tag_raises() -> None:
    with pytest.raises(KeyError, match="no_such_tag"):
        TagMap.load().node_id("no_such_tag")


def test_triage_tags_map_st_triage_msg() -> None:
    assert _declarations(GVL_BRIDGE, "VAR_GLOBAL", "END_VAR")["stTriage"] == "ST_TriageMsg"
    members = _declarations(TYPES / "ST_TriageMsg.st", "STRUCT", "END_STRUCT")
    assert "udiSeq" in members
    covered: set[str] = set()
    for name, tag in TagMap.load().tags.items():
        if not name.startswith("triage."):
            continue
        parent, member = tag.path.rsplit(".", 1)
        assert parent == "GVL_Bridge.stTriage", name
        assert member in members, f"{name}: ST_TriageMsg has no {member}"
        assert tag.variant == _variant(members[member]), f"{name}: {members[member]}"
        covered.add(member)
    assert covered == set(members)  # every member of the message has its tag
