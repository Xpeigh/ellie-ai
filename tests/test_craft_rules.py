"""The pure rules behind "what can I craft now?": next steps, ready/blocked/short, and who is needed."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import craft_rules as cr

# one blueprint offered at every grade, one that stops at grade 3, and a preset nobody offers at grade 1
OFFERED = {"Dirty": {1, 2, 3, 4, 5}, "Strong": {1, 2, 3}, "Preset": {5}}


def test_an_unengineered_module_can_start_each_blueprint_at_grade_1():
    assert cr.graded_candidates(None, None, None, OFFERED) == [("Dirty", 1, "new"), ("Strong", 1, "new")]


@pytest.mark.parametrize("quality, expected", [
    (1.0, [("Dirty", 4, "next")]),
    (None, [("Dirty", 4, "next")]),                                  # no quality recorded counts as finished
    (0.85, [("Dirty", 4, "next"), ("Dirty", 3, "finish")]),
    (0.84, [("Dirty", 3, "finish")]),
    (0.0, [("Dirty", 3, "finish")]),
])
def test_the_next_grade_opens_at_a_quality_of_0_85(quality, expected):
    found = cr.graded_candidates("Dirty", 3, quality, OFFERED)
    assert [c for c in found if c[2] != "switch"] == expected


def test_a_finished_top_grade_has_no_upgrade_and_an_unfinished_one_can_be_finished():
    assert cr.graded_candidates("Dirty", 5, 1.0, OFFERED) == [("Strong", 1, "switch")]
    assert cr.graded_candidates("Dirty", 5, 0.5, OFFERED) == [("Dirty", 5, "finish"), ("Strong", 1, "switch")]


def test_a_blueprint_whose_highest_grade_is_below_5_stops_there():
    assert cr.graded_candidates("Strong", 3, 1.0, OFFERED) == [("Dirty", 1, "switch")]


def test_switches_start_again_at_grade_1_and_never_offer_a_preset():
    found = cr.graded_candidates("Dirty", 2, 1.0, OFFERED)
    assert [c for c in found if c[2] == "switch"] == [("Strong", 1, "switch")]
    assert not any(name == "Preset" for name, _, _ in cr.graded_candidates(None, None, None, OFFERED))


def test_a_preset_that_is_fitted_offers_nothing_but_the_switches():
    assert cr.graded_candidates("Preset", 5, 1.0, OFFERED) == [("Dirty", 1, "switch"), ("Strong", 1, "switch")]


@pytest.mark.parametrize("grade, quality", [(None, None), (None, 0.5), (0, 0.0)])
def test_with_no_grade_recorded_no_next_step_is_guessed(grade, quality):
    assert [c for c in cr.graded_candidates("Dirty", grade, quality, OFFERED) if c[2] != "switch"] == []


@pytest.mark.parametrize("names, text", [
    ([], ""), (["A"], "A"), (["A", "B"], "A or B"), (["A", "B", "C"], "A, B or C"),
    (["A", "B", "C", "D"], "A, B, C or 1 other"), (["A", "B", "C", "D", "E"], "A, B, C or 2 others"),
])
def test_at_most_three_names_are_listed(names, text):
    assert cr.name_list(names) == text


def test_a_list_can_end_with_and_n_more():
    assert cr.name_list(["A", "B", "C", "D", "E"], "and", cr.MORE) == "A, B, C and 2 more"


def _offer(name, status="unlocked", rank=5, grade=5):
    return {"name": name, "status": status, "rank": rank, "usable": status == "unlocked" and (rank or 0) >= grade}


def test_nobody_is_needed_when_someone_is_usable_or_nobody_offers_it():
    assert cr.who_is_needed([_offer("A"), _offer("B", "invited", None)], 5) is None
    assert cr.who_is_needed([], 5) is None


def test_locked_engineers_are_to_be_unlocked():
    offers = [_offer("A", "invited", None), _offer("B", "known", None), _offer("C", "not met", None)]
    assert cr.who_is_needed(offers, 4) == "you unlock A, B or C"


def test_an_unlocked_engineer_below_the_grade_is_to_be_ranked_up():
    assert cr.who_is_needed([_offer("A", rank=3, grade=5), _offer("B", "invited", None)], 5) == (
        "you rank A up to rank 5, or you unlock B")


def test_an_unknown_rank_is_not_called_too_low():
    assert cr.who_is_needed([_offer("A", rank=None)], 3) == "the journal has shown A's rank"
    assert cr.who_is_needed([_offer("A", rank=None), _offer("B", rank=None)], 3) == (
        "the journal has shown the rank of A or B")


def test_no_more_than_three_engineers_are_named():
    locked = [_offer(n, "invited", None) for n in "ABCDE"]
    assert cr.who_is_needed(locked, 5) == "you unlock A, B, C or 2 others"
    mixed = [_offer(n, rank=1, grade=5) for n in "ABC"] + [_offer("D", "invited", None)]
    assert cr.who_is_needed(mixed, 5) == "you rank A, B or C up to rank 5, or 1 other engineer is ready for it"


COST = {"Iron": 2, "Nickel": 1}


@pytest.mark.parametrize("held, offers, status, rolls, lacking", [
    ({"Iron": 2, "Nickel": 1}, [_offer("A")], "ready", 1, {}),
    ({"Iron": 9, "Nickel": 9}, [_offer("A")], "ready", 4, {}),
    ({"Iron": 9, "Nickel": 9}, [_offer("A", "invited", None)], "blocked", 4, {}),
    ({"Iron": 9, "Nickel": 9}, [_offer("A", rank=2, grade=5)], "blocked", 4, {}),
    ({"Iron": 9, "Nickel": 9}, [_offer("A", rank=None)], "blocked", 4, {}),
    ({"Iron": 1, "Nickel": 1}, [_offer("A")], "short", 0, {"Iron": 1}),
    ({}, [_offer("A", "invited", None)], "short", 0, {"Iron": 2, "Nickel": 1}),
])
def test_ready_needs_one_roll_of_materials_and_an_engineer(held, offers, status, rolls, lacking):
    found = cr.assess(COST, held, offers, 5)
    assert (found["status"], found["rolls"], found["lacking"]) == (status, rolls, lacking)


def test_a_short_step_with_no_engineer_also_says_who_is_needed():
    assert cr.assess(COST, {}, [_offer("A", "invited", None)], 5)["needs"] == "you unlock A"
    assert cr.assess(COST, {}, [_offer("A")], 5)["needs"] is None


def test_a_step_with_no_recorded_cost_is_left_out():
    assert cr.assess({}, {}, [_offer("A")], 1) is None
    assert cr.assess({"Iron": 0}, {}, [_offer("A")], 1) is None
