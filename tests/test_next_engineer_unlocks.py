import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ingest_excel as ie
import ingest_ship_modules as ism
import journal_watcher as jw
import query_functions as qf

# Elvira (unlocked) has one row. Marsha: four. Ram Tah: two, both also Marsha's. Etienne: two of his own.
ROWS = [
    ("fsd", "FSD_LongRange", 5, "Elvira Martuuk"),
    ("c", "Weapon_Overcharged", 1, "Marsha Hicks"), ("c", "Weapon_Overcharged", 5, "Marsha Hicks"),
    ("cc", "Limpet_Light", 1, "Marsha Hicks"), ("cc", "Limpet_Light", 5, "Marsha Hicks"),
    ("cc", "Limpet_Light", 1, "Ram Tah"), ("cc", "Limpet_Light", 5, "Ram Tah"),
    ("kw", "Scanner_Wide", 1, "Etienne Dorn"), ("kw", "Scanner_Wide", 5, "Etienne Dorn"),
]


def _db(tmp_path, monkeypatch, sheet=True, journal=True, history=()):
    path = str(tmp_path / "n.db")
    conn = sqlite3.connect(path)
    jw.build_schema(conn)
    ism.build_schema(conn)
    conn.executemany("INSERT INTO blueprint_engineers (grp, fdname, grade, engineer) VALUES (?,?,?,?)", ROWS)
    if sheet:
        ie.build_schema(conn)
        conn.execute("INSERT INTO engineers VALUES (?,?,?,?,?,?,?)",
                     ("Marsha Hicks", "ship_module", "Colonia Region", "The Watchtower", "Tir",
                      "1/3 progress to G4 with Elvira Martuuk\nExplorer rank ≥ Surveyor\nProvide 10 units of Osmium", None))
    if journal:
        jw.process_event(conn, {"event": "Rank", "Combat": 3, "Trade": 9, "Explore": 7, "Federation": 7, "Empire": 12, "CQC": 0})
        jw.process_event(conn, {"event": "EngineerProgress", "Engineers": [
            {"Engineer": "Elvira Martuuk", "Progress": "Unlocked", "Rank": 5, "RankProgress": 0},
            {"Engineer": "Marsha Hicks", "Progress": "Invited"}]})
    for blueprint in history:
        jw.record_craft(conn, {"timestamp": "2026-11-01T00:00:00Z", "BlueprintName": blueprint})
    conn.commit()
    conn.close()
    monkeypatch.setattr(qf, "DB_PATH", path)
    return path


def test_it_ranks_greedily_with_stage_location_and_requirements(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    r = qf.next_engineer_unlocks()
    assert r["found"] is True
    assert [e["name"] for e in r["engineers"]] == ["Marsha Hicks", "Etienne Dorn"]
    first = r["engineers"][0]
    assert first["stage"] == "Invited" and first["system"] == "Tir" and first["station"] == "The Watchtower"
    assert first["adds"] == {"blueprint_grades": 4, "in_blueprints_you_craft": 0, "at_grade_5": 2}
    assert first["not_done"] == [] and first["cannot_check"] == ["Provide 10 units of Osmium"]
    assert r["engineers"][1]["stage"] == "not met"
    assert (r["reachable_now"], r["total_blueprint_grades"], r["still_out_of_reach_after_these"]) == (1, 7, 0)
    assert r["nothing_more_from"] == [{"name": "Ram Tah", "blueprint_grades_on_their_own": 2}]


def test_the_summary_carries_the_numbers_and_the_limits(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    s = qf.next_engineer_unlocks()["summary"]
    assert s.startswith("Unlock next: Marsha Hicks (Invited, at The Watchtower, Tir) adds 4 blueprint grades")
    assert "Then: Etienne Dorn (not met) adds 2 blueprint grades" in s
    assert "reach 1 of 7 blueprint grades today" in s
    assert "Ram Tah (2 on their own)" in s
    assert "No crafting history yet" in s
    assert "Odyssey" in s and "ranking up" in s


@pytest.mark.parametrize("stage, wording", [
    ("Invited", "The sheet says not done: Combat rank ≥ Elite (you are Competent), but the game has already "
                "invited you, so go by the game."),
    ("Known", "Not done yet: Combat rank ≥ Elite (you are Competent)."),
])
def test_an_unmet_line_is_worded_by_what_the_game_says(tmp_path, monkeypatch, stage, wording):
    path = _db(tmp_path, monkeypatch)
    conn = sqlite3.connect(path)
    conn.execute("UPDATE engineers SET prerequisites = 'Combat rank ≥ Elite'")
    conn.execute("UPDATE engineer_progress SET rank_stage = ? WHERE engineer_name = 'Marsha Hicks'", (stage,))
    conn.commit()
    conn.close()
    assert wording in qf.next_engineer_unlocks()["summary"]


def test_crafting_history_changes_the_order(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch, history=["Scanner_Wide"])
    r = qf.next_engineer_unlocks()
    assert [e["name"] for e in r["engineers"]] == ["Etienne Dorn", "Marsha Hicks"]
    assert "No crafting history" not in r["summary"]
    assert "(2 in blueprints you craft, 1 at grade 5)" in r["summary"]


@pytest.mark.parametrize("limit, count", [(1, 1), ("1", 1), ("None", 2), (None, 2), ("", 2), (10, 2), (2.0, 2)])
def test_a_limit_a_small_model_might_pass(tmp_path, monkeypatch, limit, count):
    _db(tmp_path, monkeypatch)
    assert len(qf.next_engineer_unlocks(limit)["engineers"]) == count


@pytest.mark.parametrize("limit", [0, 50, -1, 2.5, "lots"])
def test_a_bad_limit_gets_a_plain_reason(tmp_path, monkeypatch, limit):
    _db(tmp_path, monkeypatch)
    r = qf.next_engineer_unlocks(limit)
    assert r["found"] is False and "limit" in r["reason"]


def test_without_the_sheet_it_still_ranks_and_says_what_is_missing(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch, sheet=False)
    r = qf.next_engineer_unlocks()
    assert [e["name"] for e in r["engineers"]] == ["Marsha Hicks", "Etienne Dorn"]
    assert "system" not in r["engineers"][0]
    assert "engineers spreadsheet" in r["summary"]


def test_without_journal_data_it_does_not_rank(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch, journal=False)
    r = qf.next_engineer_unlocks()
    assert r["found"] is False and "python journal_watcher.py" in r["reason"]


def test_old_journal_data_is_flagged(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    conn = sqlite3.connect(path)
    conn.execute("UPDATE engineer_progress SET last_updated = '2026-09-21T13:12:09Z'")
    conn.commit()
    conn.close()
    r = qf.next_engineer_unlocks()
    assert r["stale"] is True and r["as_of"] == "2026-09-21T13:12:09Z"
    assert "last read on 2026-09-21" in r["summary"]


def test_everything_unlocked_says_so(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    conn = sqlite3.connect(path)
    for name in ("Marsha Hicks", "Etienne Dorn"):
        jw.process_event(conn, {"event": "EngineerProgress", "Engineer": name, "Progress": "Unlocked", "Rank": 1})
    conn.close()
    r = qf.next_engineer_unlocks()
    assert r["engineers"] == [] and r["summary"].startswith("Your unlocked engineers already reach every blueprint grade")


def test_without_the_engineer_lists_it_says_to_run_setup(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    conn = sqlite3.connect(path)
    conn.execute("DELETE FROM blueprint_engineers")
    conn.commit()
    conn.close()
    r = qf.next_engineer_unlocks()
    assert r["found"] is False and "python setup.py" in r["reason"]
