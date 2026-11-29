import importlib.util
from pathlib import Path
from types import ModuleType

TOOL = Path(__file__).resolve().parents[2] / "tools" / "check_setup.py"


def _load_tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_setup", TOOL)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_runtime_paths_expands_environment_variables():
    text = (
        "executable: C:/Program Files/CODESYS/x.exe\n"
        "data_dir: ${APPDATA}/CODESYS\n"
        "ide_executable: ${PF}/CODESYS.exe\n"
    )
    paths = _load_tool().runtime_paths(text, {"PF": "D:/apps"})
    assert paths["executable"] == Path("C:/Program Files/CODESYS/x.exe")
    assert paths["ide_executable"] == Path("D:/apps/CODESYS.exe")


def test_runtime_paths_of_the_repository_config():
    text = (TOOL.parents[1] / "config" / "runtime.yaml").read_text(encoding="utf-8")
    paths = _load_tool().runtime_paths(text, {})
    assert paths["executable"].name == "CODESYSControlService.exe"
    assert paths["ide_executable"].name == "CODESYS.exe"


def test_env_file_needs_both_plc_keys(tmp_path: Path):
    tool = _load_tool()
    env = tmp_path / ".env"
    assert not tool.check_env_file(env).ok  # missing file
    env.write_text("# comment\nAIRC_PLC_USER=airc\n", encoding="utf-8")
    assert not tool.check_env_file(env).ok  # password missing
    env.write_text("AIRC_PLC_USER=airc\nAIRC_PLC_PASSWORD=test-only\n", encoding="utf-8")
    assert tool.check_env_file(env).ok


def test_env_file_keys_skips_comments_and_blank_lines():
    keys = _load_tool().env_file_keys("\n# x=1\nA=1\nB = two words\n")
    assert keys == {"A": "1", "B": "two words"}
