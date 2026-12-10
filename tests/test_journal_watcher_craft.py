"""What the watcher does when materials are traded and when a module is crafted."""
import json
import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import journal_watcher as jw


def _conn(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "watch.db"))
    jw.build_schema(conn)
    return conn


# a real MaterialTrade line, trimmed to the fields the watcher reads
TRADE = {
    "timestamp": "2026-09-20T10:00:00Z", "event": "MaterialTrade",
    "Paid": {"Material": "scandatabanks", "Material_Localised": "Classified Scan Databanks",
             "Category": "Encoded", "Quantity": 6},
    "Received": {"Material": "encryptionarchives", "Material_Localised": "Atypical Encryption Archives",
                 "Category": "Encoded", "Quantity": 1},
}


def _material(conn, key):
    return conn.execute("SELECT display_name, count FROM materials_inventory WHERE material_name = ?", (key,)).fetchone()


def test_a_material_first_got_by_trade_is_stored_under_the_name_the_game_shows(tmp_path):
    conn = _conn(tmp_path)
    jw.process_event(conn, TRADE)
    assert _material(conn, "encryptionarchives") == ("Atypical Encryption Archives", 1)
    assert _material(conn, "scandatabanks") == ("Classified Scan Databanks", 0)
    conn.close()


def test_a_trade_with_no_localised_name_falls_back_to_the_journal_s_key(tmp_path):
    conn = _conn(tmp_path)
    jw.process_event(conn, {"event": "MaterialTrade",
                            "Received": {"Material": "iron", "Category": "Raw", "Quantity": 3}})
    assert _material(conn, "iron") == ("iron", 3)
    conn.close()


FSD = "int_hyperdrive_overcharge_size8_class5_overchargebooster_mkii"
ARMOUR = "explorer_nx_armour_grade1"


def _ship(conn):
    """A drive at grade 4 (Mass 208 from a base of 160), unengineered armour, a laser in a hardpoint."""
    jw.process_event(conn, {
        "event": "Loadout", "Ship": "explorer_nx", "ShipID": 48, "UnladenMass": 1286.3,
        "CargoCapacity": 64, "MaxJumpRange": 73.96, "FuelCapacity": {"Main": 128.0, "Reserve": 1.14},
        "Modules": [
            {"Slot": "FrameShiftDrive", "Item": FSD, "On": True, "Priority": 0, "Health": 1.0,
             "Engineering": {"BlueprintName": "FSD_LongRange", "Level": 4, "Quality": 1.0,
                             "ExperimentalEffect": "special_fsd_heavy",
                             "Modifiers": [{"Label": "Mass", "Value": 208.0, "OriginalValue": 160.0}]}},
            {"Slot": "Armour", "Item": ARMOUR, "On": True, "Priority": 1, "Health": 1.0},
            {"Slot": "MediumHardpoint5", "Item": "hpt_pulselaser_gimbal_medium", "On": True, "Priority": 0, "Health": 1.0},
        ],
    })


def _craft(slot, module, blueprint, level, modifiers=None, quality=1.0, **extra):
    event = {"timestamp": "2026-12-10T12:00:00Z", "event": "EngineerCraft", "Slot": slot, "Module": module,
             "BlueprintName": blueprint, "Level": level, "Quality": quality, "Ingredients": []}
    if modifiers is not None:
        event["Modifiers"] = modifiers
    event.update(extra)
    return event


def _fitted(conn, slot):
    return conn.execute(
        "SELECT engineering_blueprint, engineering_level, engineering_quality, engineering_experimental, "
        "engineering_modifiers_json FROM current_loadout_modules WHERE slot = ?", (slot,)).fetchone()


def _totals(conn):
    return conn.execute("SELECT unladen_mass, cargo_capacity, max_jump_range FROM current_loadout WHERE id = 1").fetchone()


def test_a_craft_updates_the_fitted_module_and_the_ship_s_empty_mass(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    mods = [{"Label": "Mass", "Value": 256.0, "OriginalValue": 160.0}]
    jw.process_event(conn, _craft("FrameShiftDrive", FSD, "FSD_LongRange", 5, mods, quality=0.5))
    blueprint, level, quality, effect, stored = _fitted(conn, "FrameShiftDrive")
    assert (blueprint, level, quality) == ("FSD_LongRange", 5, 0.5)
    assert effect == "special_fsd_heavy"            # same blueprint, the event does not carry it: kept
    assert json.loads(stored) == mods
    mass, cargo, max_range = _totals(conn)
    assert mass == pytest.approx(1286.3 + 48.0)
    assert cargo == 64
    assert max_range is None                        # the old maximum no longer describes this ship
    conn.close()


def test_replaying_the_same_craft_changes_nothing_the_second_time(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    craft = _craft("FrameShiftDrive", FSD, "FSD_LongRange", 5, [{"Label": "Mass", "Value": 256.0, "OriginalValue": 160.0}])
    jw.process_event(conn, craft)
    first = (_fitted(conn, "FrameShiftDrive"), _totals(conn))
    jw.process_event(conn, craft)
    assert (_fitted(conn, "FrameShiftDrive"), _totals(conn)) == first
    conn.close()


def test_a_craft_for_a_different_module_than_the_slot_holds_changes_nothing(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    before = (_fitted(conn, "FrameShiftDrive"), _totals(conn))
    jw.process_event(conn, _craft("FrameShiftDrive", "int_hyperdrive_size5_class5", "FSD_LongRange", 5,
                                  [{"Label": "Mass", "Value": 30.0, "OriginalValue": 20.0}]))
    assert (_fitted(conn, "FrameShiftDrive"), _totals(conn)) == before
    conn.close()


def test_the_slot_item_is_compared_whatever_its_case(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    jw.process_event(conn, _craft("FrameShiftDrive", FSD.upper(), "FSD_LongRange", 5))
    assert _fitted(conn, "FrameShiftDrive")[1] == 5
    conn.close()


def test_a_new_blueprint_without_an_effect_clears_the_old_one(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    jw.process_event(conn, _craft("FrameShiftDrive", FSD, "FSD_Shielded", 1, []))
    assert _fitted(conn, "FrameShiftDrive")[:4] == ("FSD_Shielded", 1, 1.0, None)
    assert _totals(conn)[0] == pytest.approx(1286.3 - 48.0)        # the new drive is back at its base mass
    conn.close()


def test_applying_an_experimental_effect_records_it(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    jw.process_event(conn, _craft("MediumHardpoint5", "hpt_pulselaser_gimbal_medium", "Weapon_RapidFire", 1,
                                  [{"Label": "Mass", "Value": 3.6, "OriginalValue": 4.0}],
                                  ApplyExperimentalEffect="special_weapon_lightweight",
                                  ExperimentalEffect="special_weapon_lightweight"))
    assert _fitted(conn, "MediumHardpoint5")[3] == "special_weapon_lightweight"
    assert _totals(conn)[0] == pytest.approx(1286.3 - 0.4)          # a first craft: the base is the old mass
    conn.close()


def test_armour_mass_moves_by_the_modifier_s_own_base(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    jw.process_event(conn, _craft("Armour", ARMOUR, "Armour_HeavyDuty", 1,
                                  [{"Label": "Mass", "Value": 52.0, "OriginalValue": 40.0}]))
    assert _totals(conn)[0] == pytest.approx(1286.3 + 12.0)
    conn.close()


def test_a_craft_that_changes_cargo_capacity_moves_it(tmp_path):
    conn = _conn(tmp_path)
    _ship(conn)
    jw.process_event(conn, _craft("MediumHardpoint5", "hpt_pulselaser_gimbal_medium", "Weapon_Sturdy", 1,
                                  [{"Label": "CargoCapacity", "Value": 80.0, "OriginalValue": 64.0}]))
    assert _totals(conn)[1] == pytest.approx(80.0)
    conn.close()


# Review focus: the watcher replays whatever the journal holds, including a craft before any Loadout.
def test_a_craft_with_no_loadout_captured_is_ignored_without_error(tmp_path):
    conn = _conn(tmp_path)
    jw.process_event(conn, _craft("FrameShiftDrive", FSD, "FSD_LongRange", 5))
    assert conn.execute("SELECT COUNT(*) FROM current_loadout_modules").fetchone()[0] == 0
    conn.close()


@pytest.mark.parametrize("stored", ["null", "not json", "{}", '[1, 2]', '[{"Label": "Mass", "Value": "heavy"}]'])
def test_odd_stored_modifiers_and_unknown_totals_do_not_stop_the_update(tmp_path, stored):
    conn = _conn(tmp_path)
    _ship(conn)
    conn.execute("UPDATE current_loadout_modules SET engineering_modifiers_json = ? WHERE slot = 'FrameShiftDrive'", (stored,))
    conn.execute("UPDATE current_loadout SET unladen_mass = NULL, cargo_capacity = NULL")
    conn.commit()
    jw.process_event(conn, _craft("FrameShiftDrive", FSD, "FSD_LongRange", 5,
                                  [{"Label": "Mass", "Value": 256.0, "OriginalValue": 160.0}]))
    assert _fitted(conn, "FrameShiftDrive")[1] == 5
    assert _totals(conn) == (None, None, None)
    conn.close()
