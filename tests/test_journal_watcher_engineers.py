import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import journal_watcher as jw


def _conn(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "w.db"))
    jw.build_schema(conn)
    return conn


def _progress(conn, name):
    return conn.execute(
        "SELECT rank_stage, rank_value, rank_progress FROM engineer_progress WHERE engineer_name = ?", (name,)).fetchone()


def _crafted(conn):
    return conn.execute("SELECT fdname, last_crafted FROM crafted_blueprints ORDER BY fdname").fetchall()


def _craft(blueprint, when, **extra):
    return {"timestamp": when, "event": "EngineerCraft", "BlueprintName": blueprint, "Level": 3, "Ingredients": [], **extra}


def test_rank_progress_is_stored_from_the_startup_snapshot_and_from_a_single_update(tmp_path):
    conn = _conn(tmp_path)
    jw.process_event(conn, {"event": "EngineerProgress", "Engineers": [
        {"Engineer": "Marco Qwent", "Progress": "Unlocked", "Rank": 3, "RankProgress": 52},
        {"Engineer": "Petra Olmanova", "Progress": "Known"}]})
    assert _progress(conn, "Marco Qwent") == ("Unlocked", 3, 52)
    assert _progress(conn, "Petra Olmanova") == ("Known", None, None)
    jw.process_event(conn, {"event": "EngineerProgress", "Engineer": "Marco Qwent", "Rank": 3, "RankProgress": 80})
    assert _progress(conn, "Marco Qwent") == ("Unlocked", 3, 80)


def test_an_update_without_rank_progress_does_not_blank_it(tmp_path):
    conn = _conn(tmp_path)
    jw.process_event(conn, {"event": "EngineerProgress", "Engineer": "Marco Qwent", "Progress": "Unlocked", "Rank": 3, "RankProgress": 52})
    jw.process_event(conn, {"event": "EngineerProgress", "Engineer": "Marco Qwent", "Progress": "Unlocked"})
    assert _progress(conn, "Marco Qwent") == ("Unlocked", 3, 52)


def test_a_rank_up_that_gives_no_progress_forgets_the_old_ranks_progress(tmp_path):
    """The game's mid-session update after a rank-up is just {"Engineer": ..., "Rank": 3}."""
    conn = _conn(tmp_path)
    jw.process_event(conn, {"event": "EngineerProgress", "Engineers": [
        {"Engineer": "Marco Qwent", "Progress": "Unlocked", "Rank": 2, "RankProgress": 90}]})
    jw.process_event(conn, {"event": "EngineerProgress", "Engineer": "Marco Qwent", "Rank": 2})
    assert _progress(conn, "Marco Qwent") == ("Unlocked", 2, 90)             # same rank: still true
    jw.process_event(conn, {"event": "EngineerProgress", "Engineer": "Marco Qwent", "Rank": 3})
    assert _progress(conn, "Marco Qwent") == ("Unlocked", 3, None)           # the 90% belonged to rank 2


def test_an_older_database_gains_the_column_and_keeps_its_rows(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "old.db"))
    conn.execute("CREATE TABLE engineer_progress (engineer_name TEXT PRIMARY KEY, rank_stage TEXT, rank_value INTEGER, last_updated TEXT)")
    conn.execute("INSERT INTO engineer_progress VALUES ('Liz Ryder', 'Unlocked', 5, '2026-09-21T13:12:09Z')")
    conn.commit()
    jw.build_schema(conn)
    jw.build_schema(conn)                                   # a second run changes nothing
    assert _progress(conn, "Liz Ryder") == ("Unlocked", 5, None)
    jw.process_event(conn, {"event": "EngineerProgress", "Engineer": "Liz Ryder", "Rank": 5, "RankProgress": 0})
    assert _progress(conn, "Liz Ryder") == ("Unlocked", 5, 0)


def test_a_craft_is_remembered_once_with_its_latest_time_however_often_it_is_replayed(tmp_path):
    conn = _conn(tmp_path)
    events = [_craft("FSD_LongRange", "2026-11-02T10:00:00Z"), _craft("Engine_Dirty", "2026-11-03T10:00:00Z"),
              _craft("FSD_LongRange", "2026-11-04T10:00:00Z")]
    for event in events + events:                           # the watcher replays a file on every start
        jw.process_event(conn, event)
    jw.process_event(conn, _craft("FSD_LongRange", "2023-01-01T00:00:00Z"))      # an older file read later
    assert _crafted(conn) == [("Engine_Dirty", "2026-11-03T10:00:00Z"), ("FSD_LongRange", "2026-11-04T10:00:00Z")]


def test_an_experimental_effect_or_a_craft_with_no_blueprint_is_not_remembered(tmp_path):
    conn = _conn(tmp_path)
    jw.process_event(conn, _craft("FSD_LongRange", "2026-11-02T10:00:00Z", ApplyExperimentalEffect="special_fsd_heavy"))
    jw.process_event(conn, {"timestamp": "2026-11-02T10:00:00Z", "event": "EngineerCraft", "Ingredients": []})
    assert _crafted(conn) == []
