import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import engineer_unlocks as eu

# have: unlocked. big: rows 1-4. sub: rows 1-2, both inside big's. other: rows 5-6.
OFFERS = {
    ("a", "BP1", 1): {"have"},
    ("a", "BP2", 1): {"big", "sub"},
    ("a", "BP2", 5): {"big", "sub"},
    ("a", "BP3", 1): {"big"},
    ("a", "BP3", 5): {"big"},
    ("b", "BP4", 1): {"other"},
    ("b", "BP5", 5): {"other"},
}
NAMES = {k: k.title() for k in ("have", "big", "sub", "other")}


def _order(used=(), stages=None, limit=10, unlocked=("have",), offers=OFFERS):
    return eu.unlock_order(offers, set(unlocked), set(used), stages or {}, NAMES, limit)


def _picks(result):
    return [(p["key"], p["adds"]["blueprint_grades"]) for p in result["picks"]]


def test_each_pick_is_credited_only_with_what_the_ones_above_leave():
    result = _order()
    assert _picks(result) == [("big", 4), ("other", 2)]
    assert result["total"] == 7 and result["reachable_now"] == 1 and result["still_open"] == 0
    assert sum(p["adds"]["blueprint_grades"] for p in result["picks"]) == result["total"] - result["reachable_now"]
    assert [(n["key"], n["on_its_own"]["blueprint_grades"]) for n in result["nothing_more"]] == [("sub", 2)]


def test_blueprints_you_craft_come_first():
    result = _order(used={"BP4"})
    assert _picks(result) == [("other", 2), ("big", 4)]
    assert result["picks"][0]["adds"] == {"blueprint_grades": 2, "in_blueprints_you_craft": 1, "at_grade_5": 1}


def test_on_its_own_counts_ignore_the_picks_above():
    result = _order(used={"BP4"})
    big = result["picks"][1]
    assert big["on_its_own"] == {"blueprint_grades": 4, "in_blueprints_you_craft": 0, "at_grade_5": 2}


def test_ties_go_to_invited_then_known_then_name():
    offers = {("a", "X", 1): {"zed"}, ("a", "Y", 1): {"amy"}, ("a", "Z", 1): {"bob"}}
    names = {"zed": "Zed", "amy": "Amy", "bob": "Bob"}
    result = eu.unlock_order(offers, set(), set(), {"zed": "Invited", "bob": "Known"}, names, 10)
    assert [p["key"] for p in result["picks"]] == ["zed", "bob", "amy"]
    result = eu.unlock_order(offers, set(), set(), {}, names, 10)
    assert [p["key"] for p in result["picks"]] == ["amy", "bob", "zed"]


def test_limit_stops_the_list_and_says_what_is_still_open():
    result = _order(limit=1)
    assert _picks(result) == [("big", 4)] and result["still_open"] == 2
    assert [n["key"] for n in result["nothing_more"]] == ["sub"]          # "other" still adds, so it is not listed here
    assert sum(p["adds"]["blueprint_grades"] for p in result["picks"]) == result["total"] - result["reachable_now"] - result["still_open"]


def test_an_unlocked_engineer_is_never_listed_and_nothing_open_means_no_picks():
    result = _order(unlocked=("have", "big", "other"))
    assert result["picks"] == [] and result["nothing_more"] == [] and result["still_open"] == 0
    assert result["reachable_now"] == result["total"] == 7
