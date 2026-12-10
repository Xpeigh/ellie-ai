"""The ranking on the real Coriolis data. The counts come from the owner's Coriolis clone of 2026-11-13: if a newer
clone changes them, check the new figures by hand and update them here."""
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import journal_watcher as jw
import query_functions as qf

UNLOCKED = ["Broo Tarquin", "Didi Vatermann", "Elvira Martuuk", "Felicity Farseer", "Hera Tani", "Lei Cheung",
            "Liz Ryder", "Marco Qwent", "Selene Jean", "The Dweller", "Tod 'The Blaster' McQuinn", "Zacariah Nemo"]


CRAFTED = ["Armour_Advanced", "Engine_Dirty", "FSD_LongRange", "PowerDistributor_HighCapacity",
           "PowerDistributor_PriorityEngines", "PowerPlant_Boosted", "PowerPlant_Stealth", "Sensor_Expanded",
           "Sensor_LightWeight", "ShieldGenerator_Optimised", "Weapon_HighCapacity", "Weapon_RapidFire",
           "Weapon_ShortRange"]


def _commander(path, crafted=()):
    conn = sqlite3.connect(path)
    for name in UNLOCKED:
        jw.process_event(conn, {"event": "EngineerProgress", "Engineer": name, "Progress": "Unlocked", "Rank": 5})
    for blueprint in crafted:
        jw.record_craft(conn, {"timestamp": "2026-11-05T00:00:00Z", "BlueprintName": blueprint})
    conn.close()


def _picks(result):
    return [(e["name"], e["adds"]["in_blueprints_you_craft"], e["adds"]["blueprint_grades"], e["adds"]["at_grade_5"])
            for e in result["engineers"]]


def test_with_the_commanders_crafts_the_order_is_the_specs(coriolis_db):
    """Spec 6.5: twelve unlocked and thirteen blueprints crafted."""
    _commander(coriolis_db, CRAFTED)
    r = qf.next_engineer_unlocks(10)
    assert (r["total_blueprint_grades"], r["reachable_now"], r["still_out_of_reach_after_these"]) == (907, 602, 0)
    assert _picks(r) == [("Marsha Hicks", 9, 94, 22), ("Etienne Dorn", 6, 99, 23),
                         ("Petra Olmanova", 4, 92, 20), ("Mel Brandon", 2, 20, 5)]


def test_without_craft_history_the_order_goes_by_blueprint_grades_alone(coriolis_db):
    _commander(coriolis_db)
    r = qf.next_engineer_unlocks(10)
    assert _picks(r) == [("Ram Tah", 0, 127, 15), ("Etienne Dorn", 0, 99, 23), ("Marsha Hicks", 0, 46, 22),
                         ("Mel Brandon", 0, 20, 5), ("Petra Olmanova", 0, 13, 5)]
    assert sum(e["adds"]["blueprint_grades"] for e in r["engineers"]) == 305
    assert "On their own they would open 94." in r["summary"]          # Marsha, who adds only 46 here
