import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ellie_chat as ec


def _tool(name):
    return next(t["function"] for t in ec.TOOLS if t["function"]["name"] == name)


def test_the_ranking_tool_is_registered_with_an_optional_limit():
    tool = _tool("next_engineer_unlocks")
    assert "next_engineer_unlocks" in ec.DISPATCH
    assert tool["description"] == (
        "Which engineer the commander should unlock next: ranks the engineers they have not unlocked by how many "
        "new blueprints each would open. Use it when the commander asks who to unlock next without naming an engineer.")
    assert list(tool["parameters"]["properties"]) == ["limit"]
    assert tool["parameters"].get("required", []) == []


def test_get_engineer_says_it_covers_where_the_commander_stands():
    assert _tool("get_engineer")["description"] == (
        "Look up an engineer by name (for example 'Who is Hera Tani?'): location, prerequisites to unlock, what "
        "blueprints/upgrades they offer, and what the commander still has to do to unlock them.")


def test_call_tool_reaches_it_with_no_arguments(monkeypatch):
    calls = []
    monkeypatch.setitem(ec.DISPATCH, "next_engineer_unlocks", lambda **kw: calls.append(kw) or {"found": False})
    ec.call_tool("next_engineer_unlocks", {})
    assert calls == [{}]
