"""Ellie says what was looked up, word for word. The model still chooses the lookup; it no longer gets
to retell the result, which is where most wrong answers came from. A fake `chat` stands in for Ollama."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ellie_chat as ec
import query_functions as qf

from test_ellie_chat_loop import FakeChat, answer, content_of, fresh_history, roles, tool_call
from test_simulate_module_swap import _db

RETOLD = "The model's own retelling."
BLUEPRINT = {"found": True, "summary": "cannon, Overcharged, grade 5, per roll: 1 Zirconium."}


def _ask(monkeypatch, question, results, *responses):
    """One turn in which the fake model gets `results` (one per lookup it makes) and then answers."""
    waiting = list(results)
    monkeypatch.setattr(ec, "call_tool", lambda name, args: waiting.pop(0))
    model = FakeChat(*responses)
    monkeypatch.setattr(ec, "chat", model)
    said, history = ec.ask_ellie(question, fresh_history())
    return said, history, model


def _one(monkeypatch, tool, result, question="a question"):
    said, _, _ = _ask(monkeypatch, question, [result], tool_call(tool), answer(RETOLD))
    return said


# --- the rule ---------------------------------------------------------------------------------

def test_a_prepared_answer_is_shown_as_written_not_retold(monkeypatch):
    said, history, _ = _ask(monkeypatch, "what does it cost?", [BLUEPRINT], tool_call("get_blueprint"), answer(RETOLD))
    assert said == "Cannon, Overcharged, grade 5, per roll: 1 Zirconium."
    assert content_of(history[-1]) == said                  # the model sees what the commander saw
    assert roles(history) == ["system", "user", "assistant", "tool", "assistant"]
    assert RETOLD not in str(history)


@pytest.mark.parametrize("tool", ["missing_materials", "get_engineer", "plan_upgrade", "craft_options",
                                  "get_ship_info"])
def test_every_lookup_with_a_summary_is_shown_that_way(monkeypatch, tool):
    assert _one(monkeypatch, tool, {"found": True, "summary": "Exactly this: 4 Selenium."}) == "Exactly this: 4 Selenium."


@pytest.mark.parametrize("result", [
    {"found": False, "reason": "Ellie doesn't know a module called 'x'."},
    {"found": False, "variants": [{"symbol": "a"}, {"symbol": "b"}]},
    {"error": "unknown tool 'x'"},
    {"found": True},
])
def test_with_nothing_prepared_the_model_answers(monkeypatch, result):
    assert _one(monkeypatch, "get_blueprint", result) == RETOLD


def test_the_status_dump_is_still_put_into_words_by_the_model(monkeypatch):
    assert _one(monkeypatch, "player_state", {"status": {"credits": 5}}) == RETOLD


def test_an_answer_with_no_lookup_is_the_models(monkeypatch):
    said, _, _ = _ask(monkeypatch, "hello", [], answer("Hello, commander."))
    assert said == "Hello, commander."


def test_a_failed_first_try_is_left_out(monkeypatch):
    said, _, _ = _ask(monkeypatch, "q", [{"found": False, "reason": "no such upgrade"}, BLUEPRINT],
                      tool_call("get_blueprint"), tool_call("get_blueprint"), answer(RETOLD))
    assert said == "Cannon, Overcharged, grade 5, per roll: 1 Zirconium."


def test_two_lookups_are_both_shown_once_each(monkeypatch):
    first, second = {"found": True, "summary": "First."}, {"found": True, "summary": "Second."}
    said, _, _ = _ask(monkeypatch, "q", [first, second, first],
                      tool_call("get_engineer"), tool_call("get_engineer"), tool_call("get_engineer"), answer(RETOLD))
    assert said == "First.\n\nSecond."


def test_when_the_last_lookup_failed_the_model_explains(monkeypatch):
    said, _, _ = _ask(monkeypatch, "q", [BLUEPRINT, {"found": False, "reason": "no such engineer"}],
                      tool_call("get_blueprint"), tool_call("get_engineer"), answer(RETOLD))
    assert said == RETOLD


@pytest.mark.parametrize("silence", [answer(""), answer("cut off mid", done_reason="length")])
def test_a_model_that_trails_off_after_a_lookup_is_not_asked_again(monkeypatch, silence):
    said, _, model = _ask(monkeypatch, "q", [BLUEPRINT], tool_call("get_blueprint"), silence)
    assert said == "Cannon, Overcharged, grade 5, per roll: 1 Zirconium."
    assert len(model.calls) == 2


def test_a_model_stuck_calling_tools_still_gives_what_it_found(monkeypatch):
    rounds = ec.MAX_TOOL_ROUNDS
    said, _, _ = _ask(monkeypatch, "q", [BLUEPRINT] * rounds, *[tool_call("get_blueprint")] * rounds)
    assert said == "Cannon, Overcharged, grade 5, per roll: 1 Zirconium."


# --- lookups whose stored text would not do as it stands -------------------------------------

def test_a_blueprint_also_says_what_it_does(monkeypatch):
    result = {**BLUEPRINT, "effect": "Damage +70%\nThermal load +15%"}
    assert _one(monkeypatch, "get_blueprint", result) == (
        "Cannon, Overcharged, grade 5, per roll: 1 Zirconium. Effects: Damage +70%, Thermal load +15%.")


def test_an_experimental_effect_also_says_what_it_does(monkeypatch):
    result = {"found": True, "summary": "frame shift drive, Mass Manager, each time it is applied: 3 Galvanising Alloys.",
              "description": "Increases optimised mass at the cost of module health."}
    assert _one(monkeypatch, "get_experimental_effect", result) == (
        "Frame shift drive, Mass Manager, each time it is applied: 3 Galvanising Alloys. "
        "Increases optimised mass at the cost of module health.")


OFFERING = [{"name": "Elvira Martuuk", "status": "unlocked", "usable": True},
            {"name": "Felicity Farseer", "status": "unlocked", "usable": True},
            {"name": "Mel Brandon", "status": "known", "usable": False}]
WHO = " You can use Elvira Martuuk and Felicity Farseer for it. Not open to you yet: Mel Brandon (known)."


def test_an_upgrade_already_done_still_says_who_offers_it(monkeypatch):
    result = {"found": True, "summary": "frame shift drive, Increased range: no rolls are needed.",
              "steps": [], "from_grade": 5, "target_grade": 5, "engineers": OFFERING}
    assert _one(monkeypatch, "plan_upgrade", result) == "Frame shift drive, Increased range: no rolls are needed." + WHO


@pytest.mark.parametrize("question, extra", [
    ("Which engineers can take my FSD to grade 5?", WHO),
    ("who can do it", WHO),
    ("Plan my FSD to grade 5", ""),
])
def test_asking_who_can_do_a_plan_names_all_of_them(monkeypatch, question, extra):
    result = {"found": True, "summary": "FSD, grade 0 to 5. Elvira Martuuk can do it.", "steps": [{"grade": 1}],
              "engineers": OFFERING}
    assert _one(monkeypatch, "plan_upgrade", result, question) == "FSD, grade 0 to 5. Elvira Martuuk can do it." + extra


def _ranked(name, grades, stage="Invited", not_done=(), station="The Watchtower", system="Tir", craft=0, unknown=()):
    return {"name": name, "stage": stage, "adds": {"blueprint_grades": grades, "in_blueprints_you_craft": craft},
            "not_done": list(not_done), "cannot_check": list(unknown), "station": station, "system": system}


def test_the_engineer_ranking_is_cut_to_what_was_asked(monkeypatch):
    result = {"found": True, "summary": "x " * 600, "stale": False, "as_of": "2026-12-10T00:00:00Z",
              "engineers": [_ranked("Marsha Hicks", 94), _ranked("Etienne Dorn", 99), _ranked("Mel Brandon", 30)]}
    assert _one(monkeypatch, "next_engineer_unlocks", result) == (
        "Unlock Marsha Hicks next (Invited, at The Watchtower in Tir): that adds 94 blueprint grades "
        "you can't reach now. After that: Etienne Dorn (99 more) and Mel Brandon (30 more).")


def test_the_engineer_ranking_says_what_is_still_to_do(monkeypatch):
    result = {"found": True, "summary": "long", "stale": False, "as_of": "2026-12-10T00:00:00Z",
              "engineers": [_ranked("Petra Olmanova", 92, "Known", ["Combat rank Expert (you are Competent)"],
                                    station=None, system=None)]}
    assert _one(monkeypatch, "next_engineer_unlocks", result) == (
        "Unlock Petra Olmanova next (Known): that adds 92 blueprint grades you can't reach now. "
        "Still to do: Combat rank Expert (you are Competent).")


def test_a_ranking_with_nobody_left_keeps_its_own_sentence(monkeypatch):
    result = {"found": True, "summary": "Your unlocked engineers already reach every blueprint grade.", "engineers": []}
    assert _one(monkeypatch, "next_engineer_unlocks", result) == result["summary"]


def test_a_module_swap_names_the_modules_not_their_codes(tmp_path, monkeypatch):
    monkeypatch.setattr(qf, "DB_PATH", qf.DB_PATH)          # _db points it elsewhere; put it back after
    _db(tmp_path)
    result = qf.simulate_module_swap(module_group="frame shift drive", module_class=8, module_rating="A",
                                     variant="int_hyperdrive_overcharge_size8_class5")
    said = _one(monkeypatch, "simulate_module_swap", result)
    assert said.startswith("Caspian Explorer: swapping your 8A Frame Shift Drive")
    assert " for an 8A Frame Shift Drive" in said
    assert "int_" not in said and "FrameShiftDrive" not in said
    assert said.endswith(result["summary"].split(": ", 2)[2])   # every figure as the tool wrote it


@pytest.mark.parametrize("question, shown", [
    ("What's my jump range?", True),
    ("how far can I jump right now", True),
    ("What thrusters do I have?", False),
    ("Is my power plant engineered?", False),
])
def test_the_loadout_sentence_only_answers_jump_range_questions(monkeypatch, question, shown):
    result = {"found": True, "summary": "Caspian Explorer: jump range now 71.53 ly.", "modules": []}
    assert _one(monkeypatch, "get_current_loadout", result, question) == (result["summary"] if shown else RETOLD)


def test_a_material_count_is_a_plain_sentence(monkeypatch):
    result = {"found": True, "material_name": "iron", "category": "Raw", "count": 229}
    assert _one(monkeypatch, "get_material_count", result) == "You have 229 Iron."


def test_a_distance_is_a_plain_sentence(monkeypatch):
    result = {"found": True, "from": "Kruger 60", "to": "Sol", "distance_ly": 13.08}
    assert _one(monkeypatch, "distance_to_system", result) == "Sol is 13.08 light years from you in Kruger 60."


@pytest.mark.parametrize("tool", ["get_material_count", "distance_to_system"])
def test_a_count_or_distance_that_was_not_found_goes_to_the_model(monkeypatch, tool):
    assert _one(monkeypatch, tool, {"found": False, "material_name": "unobtanium"}) == RETOLD


@pytest.mark.parametrize("new, said_as", [
    ("4D Sensors", "for 4D Sensors"), ("6A Thrusters", "for 6A Thrusters"),
    ("5A Fuel Scoop", "for a 5A Fuel Scoop"), ("8A Power Plant", "for an 8A Power Plant"),
])
def test_a_swap_reads_as_english(monkeypatch, new, said_as):
    monkeypatch.setattr(qf, "module_words", lambda symbol: {"old": "7A Fuel Scoop", "new": new}[symbol])
    result = {"found": True, "summary": "Ship: swapping old for new in Radar: max 1 -> 2 ly.",
              "added": {"symbol": "new"}, "removed": {"item": "old"}, "slot": "Radar"}
    assert _one(monkeypatch, "simulate_module_swap", result) == f"Ship: swapping your 7A Fuel Scoop {said_as}: max 1 -> 2 ly."


def test_the_ranking_says_why_the_first_comes_first_and_what_cannot_be_checked(monkeypatch):
    result = {"found": True, "summary": "long", "stale": False,
              "engineers": [_ranked("Marsha Hicks", 94, craft=9, unknown=["Provide 10 units of Osmium"])]
              + [_ranked(n, 5) for n in ("B", "C", "D", "E", "F")]}
    assert _one(monkeypatch, "next_engineer_unlocks", result) == (
        "Unlock Marsha Hicks next (Invited, at The Watchtower in Tir): that adds 94 blueprint grades "
        "you can't reach now, 9 of them in blueprints you craft. Ellie can't check: Provide 10 units of Osmium. "
        "After that: B (5 more), C (5 more), D (5 more), E (5 more) and F (5 more).")


# --- two things asked, one of which only the model can put into words ----------------------------

def test_half_a_question_is_never_silently_dropped(monkeypatch):
    two = [{"status": {"credits": 5}}, {"found": True, "from": "A", "to": "Sol", "distance_ly": 1.0}]
    both = tool_call("player_state")
    both.message.tool_calls.append(tool_call("distance_to_system").message.tool_calls[0])
    said, _, _ = _ask(monkeypatch, "my credits, and how far is Sol?", two, both, answer(RETOLD))
    assert said == RETOLD


def test_one_of_two_that_failed_side_by_side_is_not_dropped(monkeypatch):
    two = [{"found": False, "reason": "no system called Beagle Point"},
           {"found": True, "from": "A", "to": "Sol", "distance_ly": 1.0}]
    both = tool_call("distance_to_system")
    both.message.tool_calls.append(tool_call("distance_to_system").message.tool_calls[0])
    said, _, _ = _ask(monkeypatch, "how far are Beagle Point and Sol?", two, both, answer(RETOLD))
    assert said == RETOLD


def test_the_overview_is_not_repeated_once_one_module_was_looked_up(monkeypatch):
    overview = {"found": True, "scope": "ship", "summary": "Lots of modules; which module?"}
    module = {"found": True, "scope": "module", "summary": "Your thrusters: Dirty grade 3."}
    said, _, _ = _ask(monkeypatch, "thrusters?", [overview, module],
                      tool_call("craft_options"), tool_call("craft_options"), answer(RETOLD))
    assert said == "Your thrusters: Dirty grade 3."


def test_several_engineers_are_each_kept_short(monkeypatch):
    engineers = [{"found": True, "name": n, "summary": f"{n} is at X. {n} offers: a long list. Read today."}
                 for n in ("Mel Brandon", "Professor Palin")]
    said, _, _ = _ask(monkeypatch, "where are they?", engineers,
                      tool_call("get_engineer"), tool_call("get_engineer"), answer(RETOLD))
    assert said == "Mel Brandon is at X.\n\nProfessor Palin is at X."


# --- gaps in what the stored sentence says ----------------------------------------------------

@pytest.mark.parametrize("question, extra", [
    ("What does Dirty do on thrusters?", " Ellie has no effect figures for this one."),
    ("what are the effects of dirty drives", " Ellie has no effect figures for this one."),
    ("What does Dirty cost?", ""),
])
def test_asked_what_a_blueprint_does_with_no_figures_it_says_so(monkeypatch, question, extra):
    result = {"found": True, "summary": "Thrusters, Dirty, grade 5, per roll: 1 Cadmium.", "effect": None}
    assert _one(monkeypatch, "get_blueprint", result, question) == result["summary"] + extra


def test_an_effect_written_as_lines_reads_as_a_list(monkeypatch):
    result = {"found": True, "summary": "Cannon, High Yield Shell: 5 Nickel.",
              "description": "Damage partially explosive\nRate of fire -10%\nDamage -35%"}
    assert _one(monkeypatch, "get_experimental_effect", result) == (
        "Cannon, High Yield Shell: 5 Nickel. Effects: Damage partially explosive, Rate of fire -10%, Damage -35%.")


def test_ship_info_gives_the_internal_slot_sizes(monkeypatch):
    result = {"found": True, "summary": "Anaconda: 14 internal slots.", "internal_slots": {
        "total": 14, "sizes": {"7": 1, "6": 3}, "reserved": [{"name": "Military", "class": 5},
                                                            {"name": "PlanetaryApproachSuite", "class": 1}]}}
    assert _one(monkeypatch, "get_ship_info", result) == (
        "Anaconda: 14 internal slots. Internal slot sizes: one size 7 and three size 6, "
        "plus Military (size 5) and Planetary Approach Suite (size 1).")


@pytest.mark.parametrize("question, shown", [
    ("jump range?", True),
    ("Can I make a 70 light year jump right now?", True),
    ("how far could I jump with everything on board", True),
    ("Is my jump drive engineered?", False),
    ("Do I have a Guardian jump booster fitted?", False),
    ("What experimental effect is on my frame shift drive? I want more jump range", False),
    ("How many jumps can I make with the fuel I have?", False),
])
def test_only_a_question_about_range_gets_the_range(monkeypatch, question, shown):
    result = {"found": True, "summary": "Jump range now 71.53 ly.", "modules": []}
    assert _one(monkeypatch, "get_current_loadout", result, question) == (result["summary"] if shown else RETOLD)


def _swap_result(**changes):
    return {"found": True, "added": {"symbol": "new"}, "removed": {"item": "old"}, "slot": "Radar",
            "new_power_margin": 3.0, "power_unknown_modules": [], "unmodeled_blueprint_effects": [],
            "summary": "Ship: swapping old for new in Radar: max 1 -> 2 ly.", **changes}


def test_a_swap_whose_power_could_not_be_checked_says_so(monkeypatch):
    monkeypatch.setattr(qf, "module_words", lambda symbol: "5A Power Plant")
    said = _one(monkeypatch, "simulate_module_swap",
                _swap_result(new_power_margin=None, power_unknown_modules=["x_free", "y_free"]))
    assert said.endswith("Power was not checked: Ellie has no power figure for 2 of your modules.")


def test_a_swap_does_not_print_stat_codes_or_slot_ids(monkeypatch):
    monkeypatch.setattr(qf, "module_words", lambda symbol: "5A Shield Generator")
    result = _swap_result(
        unmodeled_blueprint_effects=["brokenregen", "kinres"],
        summary="Ship: swapping old for new in Radar: max 1 -> 2 ly. Not reflected in these numbers: brokenregen, kinres. "
                "Slot15_Size1 isn't fitted in your current loadout.")
    said = _one(monkeypatch, "simulate_module_swap", result)
    assert "brokenregen" not in said and "Slot15_Size1" not in said
    assert "The blueprint's other stat changes are not in these numbers." in said
    assert "slot 15 isn't fitted" in said.lower()


@pytest.mark.parametrize("symbol, words", [
    ("hpt_cloudscanner_size0_class1", "0E Wake Scanner"),
    ("hpt_flakmortar_fixed_medium", "2B Remote Release Flak Launcher"),
    ("int_sensors_size4_class2", "4D Sensors"),
])
def test_a_module_with_no_name_of_its_own_is_called_by_its_kind(coriolis_db, symbol, words):
    assert qf.module_words(symbol) == words

