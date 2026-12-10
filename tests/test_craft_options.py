"""craft_options against the real Coriolis data: the fitted ship, the materials held, the engineers met."""
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import blueprint_mapping as bm
import engineer_unlocks as eu
import query_functions as qf

NOW = "2026-12-10T00:00:00Z"
THRUSTERS = "int_engine_size7_class2"
PLANT = "int_powerplant_size5_class5"
ARMOUR = "explorer_nx_armour_grade1"
LASER = "hpt_pulselaser_gimbal_medium"
RAIL = "hpt_railgun_fixed_medium"
MULTI = "hpt_multicannon_gimbal_medium"
BIWEAVE = "int_shieldgenerator_size5_class3_fast"
RACK = "int_cargorack_size6_class1"
TANK = "int_fueltank_size5_class3"


@pytest.fixture(autouse=True)
def _today(monkeypatch):
    monkeypatch.setattr(eu, "utcnow", lambda: datetime(2026, 12, 11, tzinfo=timezone.utc))


def _run(path, sql, params=()):
    conn = sqlite3.connect(path)
    conn.execute(sql, params)
    conn.commit()
    conn.close()


def _fit(path, slot, item, blueprint=None, level=None, quality=1.0, effect=None):
    _run(path, "INSERT OR REPLACE INTO current_loadout_modules VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
         (slot, item, 1, 1, 1.0, 0, blueprint, level, quality if blueprint else None, effect, None, NOW))


def _meet(path, name, stage="Unlocked", rank=5, when=NOW):
    _run(path, "INSERT OR REPLACE INTO engineer_progress (engineer_name, rank_stage, rank_value, last_updated) VALUES (?,?,?,?)",
         (name, stage, rank if stage == "Unlocked" else None, when))


def _stock(path, count=60):
    """`count` of every material any blueprint or effect asks for."""
    conn = sqlite3.connect(path)
    names = set()
    for table in ("coriolis_blueprints", "coriolis_experimental_effects"):
        for (text,) in conn.execute(f"SELECT materials_json FROM {table}"):
            names |= set(qf._split_materials(text)[0])
    for name in names:
        conn.execute("INSERT OR REPLACE INTO materials_inventory VALUES (?,?,?,?,?)",
                     (bm.squash(name), "Raw", name, count, NOW))
    conn.commit()
    conn.close()


@pytest.fixture
def ship(coriolis_db):
    """Dirty thrusters at grade 3 with nobody to take them further, a finished power plant with no
    experimental effect, unengineered armour, an empty cargo rack and a fuel tank."""
    _fit(coriolis_db, "MainEngines", THRUSTERS, "Engine_Dirty", 3, effect="special_engine_lightweight")
    _fit(coriolis_db, "PowerPlant", PLANT, "PowerPlant_Stealth", 5)
    _fit(coriolis_db, "Armour", ARMOUR)
    _fit(coriolis_db, "Slot02_Size6", RACK)
    _fit(coriolis_db, "FuelTank", TANK)
    _fit(coriolis_db, "PaintJob", "paintjob_explorer_nx_default")
    _stock(coriolis_db)
    _meet(coriolis_db, "Hera Tani")
    _meet(coriolis_db, "Selene Jean")
    for name in ("Chloe Sedesi", "Professor Palin"):
        _meet(coriolis_db, name, "Invited")
    _meet(coriolis_db, "Mel Brandon", "Known")
    return coriolis_db


def test_the_overview_of_a_ship(ship):
    r = qf.craft_options()
    assert r["found"] is True and r["scope"] == "ship" and r["stale"] is False and r["as_of"] == NOW
    assert r["summary"] == (
        "You can engineer your armour (5 grade 1 upgrades) or add an experimental effect to your power plant. "
        "Your thrusters can't go to grade 4 until you unlock Chloe Sedesi, Mel Brandon or Professor Palin. "
        "1 module could switch to a different upgrade; which module do you want to hear about?")
    assert [e["module"] for e in r["ready"]] == ["armour"]
    assert [e["module"] for e in r["effects"]] == ["power plant"]
    assert [(e["module"], e["grade"]) for e in r["blocked"]] == [("thrusters", 4)]
    assert "cargo rack" not in json.dumps(r) and "fuel tank" not in json.dumps(r)
    assert len(json.dumps(r)) < 3000


def test_costs_are_the_ones_get_blueprint_reports(ship):
    _stock(ship, 7)
    needed = qf.get_blueprint("armour", "Heavy duty", 1)["materials"]
    rolls = min(7 // quantity for quantity in needed.values())
    assert f"Heavy duty ({rolls} roll{'' if rolls == 1 else 's'})" in qf.craft_options()["ready"][0]["what"]


def test_one_module_in_detail(ship):
    r = qf.craft_options("thrusters")
    assert r["found"] is True and r["scope"] == "module" and r["module"] == "thrusters"
    assert r["summary"] == (
        "Your thrusters: Dirty grade 3 with Stripped Down, and grade 4 has to wait until you unlock Chloe Sedesi, "
        "Mel Brandon or Professor Palin.")


# Review focus: a small model passes the commander's own words, article and all.
@pytest.mark.parametrize("typed", ["Thrusters", "my thrusters", "The Thrusters", "your engines", "  thrusters  "])
def test_the_commander_s_words_for_a_module_work(ship, typed):
    assert qf.craft_options(typed)["module"] == "thrusters"


@pytest.mark.parametrize("typed", [None, "", "   ", "None", "null", "my ship", "ship", "everything", "all"])
def test_no_module_or_the_whole_ship_gives_the_overview(ship, typed):
    assert qf.craft_options(typed)["scope"] == "ship"


@pytest.mark.parametrize("typed", [5, True, "warp coil"])
def test_a_name_that_means_no_module_says_so_and_does_not_raise(ship, typed):
    r = qf.craft_options(typed)
    assert r["found"] is False and r["reason"].startswith("Ellie doesn't know a module called ")


def test_a_module_not_fitted_and_one_with_nothing_to_do(ship):
    assert qf.craft_options("rail gun")["reason"] == "You don't have one fitted on this ship."
    assert qf.craft_options("fuel tank")["reason"] == "Ellie has no upgrade data for it."
    assert qf.craft_options("cargo rack")["reason"] == "Ellie has no upgrade data for it."


@pytest.mark.parametrize("typed", ["shields", "shield", "shield generator", "my shields"])
def test_the_shield_words_find_a_bi_weave(ship, typed):
    _fit(ship, "Slot06_Size5", BIWEAVE, "ShieldGenerator_Optimised", 5, effect="special_shield_regenerative")
    r = qf.craft_options(typed)
    assert r["found"] is True and r["module"] == "bi-weave shield generator"


def test_effects_come_from_who_offers_the_fitted_grade(ship):
    _run(ship, "DELETE FROM engineer_progress WHERE engineer_name = 'Hera Tani'")
    _meet(ship, "Marco Qwent", rank=3)                     # offers Low emissions up to grade 4 only
    r = qf.craft_options("power plant")
    assert "Its experimental effects have to wait until " in r["summary"] and "Hera Tani" in r["summary"]
    _fit(ship, "PowerPlant", PLANT, "PowerPlant_Stealth", 3)
    assert "Marco Qwent should be able to apply it at their base." in qf.craft_options("power plant")["summary"]


def test_a_module_that_has_an_effect_is_offered_none_and_an_unengineered_one_none(ship):
    assert qf.craft_options("thrusters")["effects"] == []
    assert qf.craft_options("armour")["effects"] == []


def test_effects_with_no_recorded_cost_are_not_offered(ship):
    _fit(ship, "MediumHardpoint1", RAIL, "Weapon_LongRange", 5)
    _meet(ship, "Tod 'The Blaster' McQuinn")
    r = qf.craft_options("rail gun")
    assert r["effects"] and "Legacy" not in r["effects"][0]["what"]


def test_a_multi_cannon_on_the_journal_s_name_reaches_its_next_grade(ship):
    _fit(ship, "MediumHardpoint1", MULTI, "Weapon_Overcharged", 3)
    _meet(ship, "Marsha Hicks")
    assert "take your multi-cannon to grade 4" in qf.craft_options()["summary"]
    assert qf.craft_options("multi-cannon")["fitted"] == [{"module": "multi-cannon", "carries": "Overcharged grade 3"}]


def test_a_blueprint_ellie_does_not_know_is_reported_and_nothing_offered(ship):
    _fit(ship, "Radar", "int_sensors_size6_class2", "Sensor_Mystery", 2)
    r = qf.craft_options("sensors")
    assert r["summary"] == "Your sensors: Sensor_Mystery grade 2, which Ellie has no upgrade data for."
    assert r["ready"] == r["effects"] == r["blocked"] == r["short"] == r["switches"] == []


def test_identical_modules_are_grouped_and_different_ones_kept_apart(ship):
    for slot in ("MediumHardpoint1", "MediumHardpoint2"):
        _fit(ship, slot, LASER, "Weapon_RapidFire", 2, effect="special_weapon_lightweight")
    _meet(ship, "Broo Tarquin")
    assert "take your 2 pulse lasers to grade 3" in qf.craft_options()["summary"]
    _fit(ship, "MediumHardpoint2", LASER, "Weapon_Sturdy", 1, effect="special_weapon_lightweight")
    summary = qf.craft_options("pulse laser")["summary"]
    assert "Your pulse laser in medium hardpoint 1: Rapid fire grade 2" in summary
    assert "Your pulse laser in medium hardpoint 2: Sturdy grade 1" in summary


def test_the_next_grade_waits_for_quality_and_finishing_is_offered_when_it_is_blocked(ship):
    _fit(ship, "MainEngines", THRUSTERS, "Engine_Dirty", 3, quality=0.9, effect="special_engine_lightweight")
    _meet(ship, "Felicity Farseer", rank=3)
    r = qf.craft_options("thrusters")
    assert "you can finish grade 3 now with Felicity Farseer" in r["summary"] and "grade 4 waits until" in r["summary"]


# Review focus: a Loadout can leave a grade or quality out.
@pytest.mark.parametrize("quality", [None, 0.5])
def test_a_fitted_blueprint_with_no_grade_says_so_and_guesses_nothing(ship, quality):
    _fit(ship, "PowerPlant", PLANT, "PowerPlant_Stealth", None, quality=quality)
    assert qf.craft_options()["found"] is True
    summary = qf.craft_options("power plant")["summary"]
    assert summary.startswith(
        "Your power plant: Low emissions, grade not recorded, so Ellie can't say what its next step is.")
    assert "grade 0" not in summary and "fully upgraded" not in summary


# Review focus: a ship an engineer can do nothing with.
def test_a_ship_with_nothing_to_engineer(coriolis_db):
    _fit(coriolis_db, "FuelTank", TANK)
    _stock(coriolis_db)
    _meet(coriolis_db, "Hera Tani")
    assert qf.craft_options()["summary"] == "Nothing new to craft right now. Which module do you want to hear about?"


# Review focus: materials the commander has never held at all.
def test_materials_never_held_make_a_step_short_with_the_amounts(ship):
    _run(ship, "DELETE FROM materials_inventory")
    _run(ship, "INSERT INTO materials_inventory VALUES ('unobtainium', 'Raw', 'Unobtainium', 1, ?)", (NOW,))
    r = qf.craft_options()
    assert r["ready"] == [] and r["effects"] == [] and r["short"]
    assert r["summary"].startswith("Nothing new to craft right now.")
    assert all(re.match(r"\d+ \D", e["lacking"]) for e in r["short"])


@pytest.mark.parametrize("table, words", [
    ("current_loadout_modules", "Ellie has no ship loadout yet"),
    ("materials_inventory", "Ellie has no materials list yet"),
    ("engineer_progress", "Ellie has no engineer data from your journal yet"),
])
def test_missing_journal_data_says_what_to_run(ship, table, words):
    _run(ship, f"DELETE FROM {table}")
    r = qf.craft_options()
    assert r["found"] is False and r["reason"].startswith(words) and "python journal_watcher.py" in r["reason"]


def test_missing_ship_tables_give_the_setup_message(ship):
    _run(ship, "DROP TABLE module_stats")
    assert "python setup.py" in qf.craft_options()["reason"]


def test_old_journal_data_is_said_once_after_the_answer(ship):
    _run(ship, "UPDATE engineer_progress SET last_updated = '2026-11-01T00:00:00Z'")
    r = qf.craft_options()
    assert r["stale"] is True
    assert r["summary"].endswith(
        "which module do you want to hear about? Your journal data was last read on 2026-11-01: "
        "run `python journal_watcher.py` to bring it up to date.")


def test_every_name_ellie_calls_a_module_by_can_be_asked_about(coriolis_db):
    conn = qf._connect()
    try:
        groups = [r[0] for r in conn.execute("SELECT grp FROM module_blueprints UNION SELECT grp FROM module_specials")]
        lost = [(grp, name) for grp in groups for name in (qf._craft_label(conn, grp), qf._craft_label(conn, grp) + "s")
                if grp not in qf._craft_groups(conn, name)]
    finally:
        conn.close()
    assert lost == []


@pytest.mark.parametrize("item, asked", [
    ("hpt_multicannon_fixed_small_advanced", "multi-cannon"),
    ("hpt_multicannon_fixed_small_advanced", "my advanced multi-cannons"),
    ("hpt_dumbfiremissilerack_fixed_small_advanced", "missile rack"),
    ("hpt_dumbfiremissilerack_fixed_small_advanced", "advanced missile rack"),
])
def test_the_advanced_weapons_are_found_by_either_name(ship, item, asked):
    _fit(ship, "SmallHardpoint1", item)
    result = qf.craft_options(asked)
    assert result["found"], result
    assert result["module"].startswith("advanced ")



def test_with_the_next_grade_ready_finishing_this_one_is_not_offered(ship):
    _fit(ship, "MainEngines", THRUSTERS, "Engine_Dirty", 3, quality=0.9, effect="special_engine_lightweight")
    _meet(ship, "Professor Palin")
    result = qf.craft_options("thrusters")
    assert [(e["what"], e["grade"]) for e in result["ready"]] == [("Dirty", 4)]


def test_every_name_ellie_calls_a_module_by_works_in_the_other_tools(coriolis_db):
    conn = qf._connect()
    try:
        groups = [r[0] for r in conn.execute("SELECT grp FROM module_blueprints UNION SELECT grp FROM module_specials")]
        lost = [(grp, name) for grp in groups for name in (qf._craft_label(conn, grp), qf._craft_label(conn, grp) + "s")
                if grp not in qf._resolve_module_groups(conn, name)]
    finally:
        conn.close()
    assert lost == []

