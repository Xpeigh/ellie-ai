"""The sentences "what can I craft now?" answers with, built from plain data."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import craft_rules as cr

LOCKED = [{"name": n, "status": "invited", "rank": None, "usable": False}
          for n in ("Chloe Sedesi", "Mel Brandon", "Professor Palin")]
NEEDS = "you unlock Chloe Sedesi, Mel Brandon or Professor Palin"


def _item(status, rolls=3, engineers=("Hera Tani",), lacking=None):
    return {"status": status, "rolls": 0 if status == "short" else rolls,
            "engineers": list(engineers) if status != "blocked" else [],
            "offers": LOCKED if status == "blocked" else [],
            "needs": NEEDS if status == "blocked" else None,
            "lacking": (lacking or {"Selenium": 2}) if status == "short" else {}}


def up(name, grade, kind, status="ready", **more):
    return {"upgrade": name, "grade": grade, "kind": kind, **_item(status, **more)}


def fx(name, status="ready", **more):
    return {"effect": name, **_item(status, **more)}


def unit(module, slots, fitted=None, upgrades=(), effects=(), switches=(), recognised=True, finished=None):
    if fitted:
        upgrade, grade, effect = fitted
        fitted = {"upgrade": upgrade, "grade": grade, "effect": effect, "recognised": recognised,
                  "finished": not upgrades if finished is None else finished}
    return {"module": module, "slots": [slots] if isinstance(slots, str) else list(slots), "fitted": fitted,
            "upgrades": list(upgrades), "effects": list(effects), "switches": list(switches)}


def sentences(text):
    return re.split(r"(?<=[.?!])\s+", text)


def numbers_are_all_in_the_data(report):
    data = json.dumps({k: v for k, v in report.items() if k != "summary"})
    return set(re.findall(r"\d+", report["summary"])) <= set(re.findall(r"\d+", data))


def the_owner_s_ship():
    return [
        unit("pulse laser", "MediumHardpoint5", ("Rapid fire", 5, None),
             effects=[fx("Oversized"), fx("Stripped Down")], switches=[up("Sturdy", 1, "switch")]),
        unit("thrusters", "MainEngines", ("Dirty", 3, "Drag Drives"), upgrades=[up("Dirty", 4, "next", "blocked")]),
        unit("armour", "Armour", upgrades=[up(n, 1, "new", rolls=r) for n, r in
             [("Blast resistant", 5), ("Heavy duty", 3), ("Kinetic resistant", 8), ("Lightweight", 2), ("Thermal resistant", 4)]]),
        unit("power plant", "PowerPlant", ("Low emissions", 5, None),
             effects=[fx("Monstered")], switches=[up("Armoured", 1, "switch")]),
    ]


def test_the_overview_says_what_can_be_done_what_is_blocked_and_asks_which_module():
    report = cr.ship_report(the_owner_s_ship())
    assert report["summary"] == (
        "You can engineer your armour (5 grade 1 upgrades) or add an experimental effect to your power plant "
        "or pulse laser. Your thrusters can't go to grade 4 until you unlock Chloe Sedesi, Mel Brandon or "
        "Professor Palin. 2 modules could switch to a different upgrade; which module do you want to hear about?")
    assert report["switch_modules"] == 2
    assert numbers_are_all_in_the_data(report)


def test_the_lists_hold_one_entry_per_module_and_keep_blocked_effects_with_the_upgrades():
    report = cr.ship_report(the_owner_s_ship())
    assert [e["module"] for e in report["ready"]] == ["armour"]
    assert report["ready"][0]["options"] == 5 and report["ready"][0]["engineers"] == "Hera Tani"
    assert [e["module"] for e in report["effects"]] == ["power plant", "pulse laser"]
    assert report["blocked"] == [{"module": "thrusters", "what": "Dirty", "grade": 4, "needs": NEEDS}]
    assert report["short"] == []

    waiting = cr.ship_report([unit("power plant", "PowerPlant", ("Low emissions", 5, None), effects=[fx("Monstered", "blocked")])])
    assert waiting["effects"] == []
    assert waiting["blocked"] == [{"module": "power plant", "what": "experimental effect", "needs": NEEDS}]


def test_next_grades_come_first_then_unengineered_modules_then_effects():
    report = cr.ship_report([
        unit("heat sink launcher", "TinyHardpoint1", upgrades=[up("Ammo capacity", 1, "new")]),
        unit("power plant", "PowerPlant", ("Low emissions", 5, None), effects=[fx("Monstered")]),
        unit("fuel scoop", "Slot01_Size7", ("Shielded", 2, None), upgrades=[up("Shielded", 3, "next")]),
    ])
    assert report["summary"].startswith(
        "You can take your fuel scoop to grade 3, engineer your heat sink launcher (1 grade 1 upgrade) "
        "or add an experimental effect to your power plant.")


def test_at_most_three_modules_are_named_core_then_weapons_then_optional_then_utility():
    slots = [("heat sink launcher", "TinyHardpoint1"), ("fuel scoop", "Slot01_Size7"), ("pulse laser", "MediumHardpoint5"),
             ("thrusters", "MainEngines"), ("power plant", "PowerPlant")]
    report = cr.ship_report([unit(m, s, ("X", 1, "e"), upgrades=[up("X", 2, "next")]) for m, s in slots])
    assert report["summary"].startswith(
        "You can take your power plant to grade 2, take your thrusters to grade 2 or take your pulse laser to grade 2, "
        "and 2 more.")
    assert report["more_modules"] == 2
    assert numbers_are_all_in_the_data(report)


def test_several_modules_waiting_are_counted():
    report = cr.ship_report([
        unit("thrusters", "MainEngines", ("Dirty", 3, "e"), upgrades=[up("Dirty", 4, "next", "blocked")]),
        unit("sensors", "Radar", upgrades=[up("Light weight", 1, "new", "blocked")]),
    ])
    assert report["summary"] == (
        f"Nothing new to craft right now. Your thrusters can't go to grade 4 until {NEEDS}, and 1 other module "
        "needs an engineer too. Which module do you want to hear about?")
    assert report["other_waiting_modules"] == 1


@pytest.mark.parametrize("blocked_unit, words", [
    (unit("armour", "Armour", upgrades=[up("Heavy duty", 1, "new", "blocked")]), "Your armour can't be engineered until "),
    (unit("thrusters", "MainEngines", ("Dirty", 3, "e"), upgrades=[up("Dirty", 3, "finish", "blocked")]),
     "Your thrusters can't finish grade 3 until "),
    (unit("power plant", "PowerPlant", ("Low emissions", 5, None), effects=[fx("Monstered", "blocked")]),
     "Your power plant can't take an experimental effect until "),
])
def test_the_blocked_sentence_says_what_is_blocked(blocked_unit, words):
    assert words in cr.ship_report([blocked_unit])["summary"]


def test_with_nothing_blocked_the_second_sentence_says_what_is_short():
    report = cr.ship_report([unit("thrusters", "MainEngines", ("Dirty", 3, "e"), upgrades=[up("Dirty", 4, "next", "short")])])
    assert report["summary"] == (
        "Nothing new to craft right now. For your thrusters you are short 2 Selenium (grade 4). "
        "Which module do you want to hear about?")
    assert report["short"] == [{"module": "thrusters", "what": "Dirty", "grade": 4, "lacking": "2 Selenium"}]


def test_with_nothing_at_all_to_do_the_question_still_comes():
    done = unit("thrusters", "MainEngines", ("Dirty", 5, "Drag Drives"))
    assert cr.ship_report([done])["summary"] == "Nothing new to craft right now. Which module do you want to hear about?"
    assert cr.ship_report([])["summary"] == "Nothing new to craft right now. Which module do you want to hear about?"


def test_identical_modules_are_named_once_with_a_count_and_different_ones_by_their_slot():
    pair = unit("pulse laser", ["MediumHardpoint1", "MediumHardpoint2"], ("Rapid fire", 2, "e"),
                upgrades=[up("Rapid fire", 3, "next")])
    other = unit("pulse laser", "MediumHardpoint5", ("Sturdy", 1, "e"), upgrades=[up("Sturdy", 2, "next")])
    assert "take your 2 pulse lasers to grade 3" in cr.ship_report([pair])["summary"]
    both = cr.ship_report([pair, other])["summary"]
    assert "take your 2 pulse lasers to grade 3 or take your pulse laser in medium hardpoint 5 to grade 2" in both


@pytest.mark.parametrize("slot, words", [
    ("MediumHardpoint5", "medium hardpoint 5"), ("TinyHardpoint1", "utility mount 1"),
    ("Slot06_Size5", "slot 6"), ("Military01", "military slot 1"), ("PowerPlant", "PowerPlant"),
])
def test_a_slot_has_words(slot, words):
    assert cr.slot_words(slot) == words


def _two_pairs(status="ready"):
    return [unit("pulse laser", [f"MediumHardpoint{a}", f"MediumHardpoint{a + 1}"], ("Rapid fire", grade, "e"),
                 upgrades=[up("Rapid fire", grade + 1, "next", status)]) for a, grade in ((1, 3), (3, 1))]


def test_two_pairs_in_different_states_are_told_apart_by_their_slots():
    report = cr.ship_report(_two_pairs())
    assert report["summary"].startswith(
        "You can take your 2 pulse lasers in medium hardpoints 1 and 2 to grade 4 or take your "
        "2 pulse lasers in medium hardpoints 3 and 4 to grade 2.")
    assert numbers_are_all_in_the_data(report)


def test_both_pairs_are_counted_when_both_are_waiting_for_an_engineer():
    report = cr.ship_report(_two_pairs("blocked"))
    assert "Your 2 pulse lasers in medium hardpoints 1 and 2 can't go to grade 4 until " in report["summary"]
    assert "and 2 other modules need an engineer too." in report["summary"]
    assert report["other_waiting_modules"] == 2


def test_modules_of_one_kind_in_different_kinds_of_slot_name_each_slot():
    mixed = unit("hull reinforcement package", ["Military01", "Slot04_Size5"], ("Heavy duty", 1, "e"))
    plain = unit("hull reinforcement package", ["Slot05_Size5", "Slot06_Size5"], ("Heavy duty", 2, "e"))
    names = [f["module"] for f in cr.module_report([mixed, plain])["fitted"]]
    assert names == ["2 hull reinforcement packages in military slot 1 and slot 4",
                     "2 hull reinforcement packages in slots 5 and 6"]


# --- one module ---

def test_a_module_whose_next_grade_is_blocked():
    report = cr.module_report([unit("thrusters", "MainEngines", ("Dirty", 3, "Drag Drives"),
                                    upgrades=[up("Dirty", 4, "next", "blocked")],
                                    switches=[up("Clean", 1, "switch"), up("Reinforced", 1, "switch")])])
    assert report["summary"] == (
        f"Your thrusters: Dirty grade 3 with Drag Drives, and grade 4 has to wait until {NEEDS}. "
        "You could also switch to Clean or Reinforced, starting again at grade 1.")
    assert report["module"] == "thrusters"
    assert report["switches"] == [{"module": "thrusters", "options": 2, "what": "Clean, Reinforced", "grade": 1}]
    assert numbers_are_all_in_the_data(report)


@pytest.mark.parametrize("upgrades, text", [
    ([up("Dirty", 4, "next", rolls=12)], "and you can take it to grade 4 now with Hera Tani (materials for 12 rolls)."),
    ([up("Dirty", 4, "next", rolls=1)], "and you can take it to grade 4 now with Hera Tani (materials for 1 roll)."),
    ([up("Dirty", 3, "finish", rolls=2)], "and you can finish grade 3 now with Hera Tani (materials for 2 rolls)."),
    ([up("Dirty", 4, "next", "blocked"), up("Dirty", 3, "finish", rolls=2)],
     f"and you can finish grade 3 now with Hera Tani (materials for 2 rolls); grade 4 waits until {NEEDS}."),
    ([up("Dirty", 4, "next", "short"), up("Dirty", 3, "finish", rolls=2)],
     "and you can finish grade 3 now with Hera Tani (materials for 2 rolls); for grade 4 you are short 2 Selenium."),
    ([up("Dirty", 3, "finish", "blocked")], f"and finishing grade 3 has to wait until {NEEDS}."),
    ([up("Dirty", 4, "next", "short")], "and for grade 4 you are short 2 Selenium."),
    ([up("Dirty", 3, "finish", "short")], "and to finish grade 3 you are short 2 Selenium."),
    ([{**up("Dirty", 4, "next", "short"), "needs": NEEDS}],
     f"and for grade 4 you are short 2 Selenium, and it also has to wait until {NEEDS}."),
])
def test_the_next_step_of_an_engineered_module(upgrades, text):
    report = cr.module_report([unit("thrusters", "MainEngines", ("Dirty", 3, None), upgrades=upgrades)])
    assert report["summary"] == f"Your thrusters: Dirty grade 3, {text}"
    assert numbers_are_all_in_the_data(report)


def test_a_finished_module_names_its_effects_and_who_should_apply_them():
    names = ["Double Braced", "Monstered", "Stripped Down", "Thermal Spread", "Another"]
    report = cr.module_report([unit("power plant", "PowerPlant", ("Low emissions", 5, None),
                                    effects=[fx(n) for n in names])])
    assert report["summary"] == (
        "Your power plant: Low emissions grade 5, which is fully upgraded. You could add Double Braced, Monstered, "
        "Stripped Down or 2 more; Hera Tani should be able to apply it at their base.")
    assert report["more_effects"] == 2
    assert numbers_are_all_in_the_data(report)


@pytest.mark.parametrize("effects, text", [
    ([fx("Monstered", "blocked")], f"Its experimental effects have to wait until {NEEDS}."),
    ([fx("Monstered", "short")], "For an experimental effect you are short 2 Selenium (Monstered)."),
])
def test_effects_that_are_not_ready_say_why(effects, text):
    report = cr.module_report([unit("power plant", "PowerPlant", ("Low emissions", 5, None), effects=effects)])
    assert sentences(report["summary"])[1] == text


def test_an_unrecognised_blueprint_is_reported_and_nothing_is_offered():
    report = cr.module_report([unit("sensors", "Radar", ("Sensor_Mystery", 2, None), recognised=False)])
    assert report["summary"] == "Your sensors: Sensor_Mystery grade 2, which Ellie has no upgrade data for."
    assert numbers_are_all_in_the_data(report)


def test_an_unengineered_module_lists_what_it_can_start():
    report = cr.module_report([the_owner_s_ship()[2]])
    assert report["summary"] == (
        "Your armour: not engineered yet, and you can start Blast resistant (5 rolls), Heavy duty (3 rolls), "
        "Kinetic resistant (8 rolls) or 2 more at grade 1 with Hera Tani.")
    assert report["more_upgrades"] == 2
    assert numbers_are_all_in_the_data(report)


def test_when_different_engineers_do_different_upgrades_each_is_named():
    report = cr.module_report([unit("armour", "Armour", upgrades=[
        up("Heavy duty", 1, "new", engineers=("Liz Ryder",)), up("Lightweight", 1, "new", engineers=("Selene Jean",))])])
    assert report["summary"] == (
        "Your armour: not engineered yet, and you can start Heavy duty (3 rolls with Liz Ryder) or "
        "Lightweight (3 rolls with Selene Jean) at grade 1.")


@pytest.mark.parametrize("upgrades, text", [
    ([up("Heavy duty", 1, "new", "blocked")], f"starting Heavy duty has to wait until {NEEDS}."),
    ([up("Heavy duty", 1, "new", "short")], "you are short 2 Selenium for Heavy duty."),
])
def test_an_unengineered_module_with_nothing_ready_says_why(upgrades, text):
    report = cr.module_report([unit("armour", "Armour", upgrades=upgrades)])
    assert report["summary"] == f"Your armour: not engineered yet, and {text}"


def test_an_unengineered_module_names_at_most_three_blocked_upgrades():
    names = ["Blast resistant", "Heavy duty", "Kinetic resistant", "Lightweight", "Thermal resistant"]
    report = cr.module_report([unit("armour", "Armour", upgrades=[up(n, 1, "new", "blocked") for n in names])])
    assert report["summary"] == (
        "Your armour: not engineered yet, and starting Blast resistant, Heavy duty, Kinetic resistant or 2 more "
        f"has to wait until {NEEDS}.")
    assert report["more_upgrades"] == 2
    assert numbers_are_all_in_the_data(report)


def test_modules_in_different_states_get_one_sentence_each_by_slot():
    lasers = [unit("pulse laser", f"MediumHardpoint{n}", ("Rapid fire", n, "e")) for n in (4, 2, 1, 3, 5)]
    report = cr.module_report(lasers)
    assert sentences(report["summary"]) == [
        "Your pulse laser in medium hardpoint 1: Rapid fire grade 1 with e, which is fully upgraded.",
        "Your pulse laser in medium hardpoint 2: Rapid fire grade 2 with e, which is fully upgraded.",
        "Your pulse laser in medium hardpoint 3: Rapid fire grade 3 with e, which is fully upgraded; and 2 more.",
    ]
    assert numbers_are_all_in_the_data(report)


def test_with_several_modules_a_ready_experimental_effect_is_still_mentioned():
    report = cr.module_report([
        unit("pulse laser", "MediumHardpoint1", ("Rapid fire", 5, "Stripped Down")),
        unit("pulse laser", "MediumHardpoint2", ("Rapid fire", 5, None), effects=[fx("Oversized"), fx("Multi-servos")]),
    ])
    assert sentences(report["summary"]) == [
        "Your pulse laser in medium hardpoint 1: Rapid fire grade 5 with Stripped Down, which is fully upgraded.",
        "Your pulse laser in medium hardpoint 2: Rapid fire grade 5, which is fully upgraded; you could also add an "
        "experimental effect, such as Oversized.",
    ]
    assert numbers_are_all_in_the_data(report)


def test_identical_modules_are_them_not_it():
    slots = ["MediumHardpoint1", "MediumHardpoint2"]
    pair = unit("pulse laser", slots, ("Rapid fire", 2, None), upgrades=[up("Rapid fire", 3, "next")],
                effects=[fx("Oversized", "blocked")])
    assert cr.module_report([pair])["summary"] == (
        "Your 2 pulse lasers: Rapid fire grade 2, and you can take them to grade 3 now with Hera Tani "
        f"(materials for 3 rolls). Their experimental effects have to wait until {NEEDS}.")
    unknown = unit("pulse laser", slots, ("Rapid fire", 2, "e"), finished=False)
    assert cr.module_report([unknown])["summary"].endswith("and Ellie has no cost recorded for their next step.")


def test_past_three_modules_the_one_with_something_to_do_is_not_left_out():
    boosters = [unit("shield booster", f"TinyHardpoint{n}", ("Heavy duty", 5, "e")) for n in (1, 2, 3)]
    boosters.append(unit("shield booster", "TinyHardpoint4", upgrades=[up("Heavy duty", 1, "new")]))
    report = cr.module_report(boosters)
    said = sentences(report["summary"])
    assert [s.split(":")[0] for s in said] == [f"Your shield booster in utility mount {n}" for n in (1, 2, 4)]
    assert "you can start Heavy duty" in said[-1] and said[-1].endswith("; and 1 more.")
    assert report["more_modules"] == 1
    assert numbers_are_all_in_the_data(report)


def test_no_summary_runs_past_three_sentences():
    full = unit("power plant", "PowerPlant", ("Low emissions", 4, None), upgrades=[up("Low emissions", 5, "next")],
                effects=[fx("Monstered")], switches=[up("Armoured", 1, "switch")])
    for report in (cr.ship_report(the_owner_s_ship()), cr.module_report([full]),
                   cr.module_report(the_owner_s_ship())):
        assert len(sentences(report["summary"])) <= 3, report["summary"]


def test_long_lists_are_cut_and_say_how_many_were_left_out():
    many = [unit("pulse laser", f"MediumHardpoint{n}", ("Rapid fire", 1, "e"), upgrades=[up("Rapid fire", n, "next")])
            for n in range(1, 10)]
    report = cr.ship_report(many)
    assert len(report["ready"]) == 6 and report["ready_not_listed"] == 3
