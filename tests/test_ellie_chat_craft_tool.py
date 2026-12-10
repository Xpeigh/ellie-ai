import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ellie_chat as ec


def _tool(name):
    return next(t["function"] for t in ec.TOOLS if t["function"]["name"] == name)


def test_the_craft_tool_is_registered_with_an_optional_module_name():
    tool = _tool("craft_options")
    assert "craft_options" in ec.DISPATCH
    assert tool["description"] == (
        "What the commander can craft or upgrade right now on their ship or on one module of it. Use it whenever no "
        "blueprint is named, for example 'What can I craft?', 'Can I upgrade anything?', 'What can I do to my "
        "thrusters?' or 'Anything for my power plant?'. When its summary ends with a question, ask the commander "
        "that question.")
    assert list(tool["parameters"]["properties"]) == ["module_name"]
    assert tool["parameters"].get("required", []) == []


def test_call_tool_reaches_it_with_and_without_a_module(monkeypatch):
    calls = []
    monkeypatch.setitem(ec.DISPATCH, "craft_options", lambda **kw: calls.append(kw) or {"found": False})
    ec.call_tool("craft_options", {})
    ec.call_tool("craft_options", {"module_name": "thrusters"})
    assert calls == [{}, {"module_name": "thrusters"}]
