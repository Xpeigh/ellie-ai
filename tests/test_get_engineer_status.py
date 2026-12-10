import sqlite3
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ingest_excel as ie
import journal_watcher as jw
import query_functions as qf

SHEET = [
    ("Marco Qwent", "Sirius", "Qwent Research Base", "1/3 progress to G4 with Elvira Martuuk\nProvide 25 units of Modular Terminals"),
    ("Lori Jameson", "Shinrarta Dezhra", "Jameson Base", "1/3 progress to G4 with Marco Qwent\nCombat rank ≥ Dangerous\nFounders World Permit"),
    ('Tod "The Blaster" McQuinn', "Wolf 397", "Trophy Camp", "Public Knowledge"),
    ("Coloner Bris Dekker", "Sol", "Dekker's Yard", "Sol Permit"),
    ("Felicity Farseer", "Deciat", "Farseer Inc.", "Public Knowledge"),
]
OLD_KEYS = {"name", "engineer_type", "region", "station", "system", "prerequisites", "notes", "unlocks_by_grade", "found"}


def _db(tmp_path, monkeypatch, journal=True):
    path = str(tmp_path / "e.db")
    conn = sqlite3.connect(path)
    if journal:
        jw.build_schema(conn)
    ie.build_schema(conn)
    for name, system, station, prerequisites in SHEET:
        conn.execute("INSERT INTO engineers VALUES (?,?,?,?,?,?,?)",
                     (name, "ship_module", "Core Systems", station, system, prerequisites, None))
    conn.execute("INSERT INTO engineer_unlocks VALUES ('Lori Jameson', 1, 'Sensors')")
    conn.commit()
    conn.close()
    monkeypatch.setattr(qf, "DB_PATH", path)
    return path


def _play(path, *events):
    conn = sqlite3.connect(path)
    for event in events:
        jw.process_event(conn, event)
    conn.close()


def _progress(name, stage, rank=None, progress=None):
    event = {"event": "EngineerProgress", "Engineer": name, "Progress": stage}
    if rank is not None:
        event.update(Rank=rank, RankProgress=progress or 0)
    return event


RANKS = {"event": "Rank", "Combat": 3, "Trade": 9, "Explore": 7, "Federation": 7, "Empire": 12, "CQC": 0}


def test_a_locked_engineer_gets_stage_ticks_and_a_summary_beside_the_old_keys(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    _play(path, RANKS, _progress("Marco Qwent", "Unlocked", 3, 52), _progress("Lori Jameson", "Known"))
    r = qf.get_engineer("Lori Jameson")
    assert r["found"] is True and OLD_KEYS <= set(r)
    assert r["system"] == "Shinrarta Dezhra" and r["unlocks_by_grade"] == {1: "Sensors"}
    assert r["your_status"]["stage"] == "Known" and r["your_status"]["stale"] is False
    assert [(q["kind"], q["met"]) for q in r["requirements"]] == [("referral", True), ("rank", False), ("other", None)]
    assert "Not done: Combat rank ≥ Dangerous (you are Competent)." in r["summary"]
    assert "Ellie can't check: Founders World Permit." in r["summary"]
    assert "Your journal data was last read on" in r["summary"] and "bring it up to date" not in r["summary"]


def test_an_unlocked_engineer_gives_rank_and_progress_and_no_checklist(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    _play(path, _progress("Marco Qwent", "Unlocked", 3, 52))
    r = qf.get_engineer("Marco Qwent")
    assert r["your_status"] == {"stage": "Unlocked", "rank": 3, "rank_progress": 52,
                                "as_of": r["your_status"]["as_of"], "stale": False}
    assert "requirements" not in r
    assert r["summary"].startswith("You have unlocked Marco Qwent (rank 3, 52% to the next).")


def test_an_engineer_the_journal_has_never_mentioned_is_not_met(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    _play(path, _progress("Marco Qwent", "Unlocked", 3, 52))
    assert qf.get_engineer("Felicity Farseer")["your_status"]["stage"] == "not met"


@pytest.mark.parametrize("typed, found", [
    ("Tod McQuinn", 'Tod "The Blaster" McQuinn'), ("tod 'the blaster' mcquinn", 'Tod "The Blaster" McQuinn'),
    ("Colonel Bris Dekker", "Coloner Bris Dekker"), ("felicity farseer", "Felicity Farseer"),
    ("Felicty Farseer", "Felicity Farseer")])
def test_names_resolve_however_they_are_spelled(tmp_path, monkeypatch, typed, found):
    _db(tmp_path, monkeypatch)
    assert qf.get_engineer(typed)["name"] == found


@pytest.mark.parametrize("typed", ["", "   ", "Nobody At All", None])
def test_a_blank_or_unknown_name_is_not_found(tmp_path, monkeypatch, typed):
    _db(tmp_path, monkeypatch)
    assert qf.get_engineer(typed) == {"found": False, "name": typed}


def test_the_journals_spelling_of_a_name_finds_its_status(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    _play(path, _progress("Tod 'The Blaster' McQuinn", "Unlocked", 5), _progress("Colonel Bris Dekker", "Invited"))
    assert qf.get_engineer("Tod McQuinn")["your_status"]["stage"] == "Unlocked"
    assert qf.get_engineer("Colonel Bris Dekker")["your_status"]["stage"] == "Invited"


def test_with_the_sheet_but_no_journal_tables_it_still_answers_and_says_so(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch, journal=False)
    r = qf.get_engineer("Lori Jameson")
    assert r["found"] is True and r["system"] == "Shinrarta Dezhra"
    assert r["your_status"]["stage"] == "unknown" and r["your_status"]["stale"] is True
    assert "python journal_watcher.py" in r["summary"]
    assert [q["met"] for q in r["requirements"]] == [None, None, None]


def test_a_database_without_the_new_column_still_works(tmp_path, monkeypatch):
    """An install that pulled the update but has not run setup or the watcher."""
    path = _db(tmp_path, monkeypatch, journal=False)
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE engineer_progress (engineer_name TEXT PRIMARY KEY, rank_stage TEXT, rank_value INTEGER, last_updated TEXT)")
    conn.execute("INSERT INTO engineer_progress VALUES ('Marco Qwent', 'Unlocked', 3, '2026-09-21T13:12:09Z')")
    conn.commit()
    conn.row_factory = sqlite3.Row
    assert qf._commander_engineers(conn)["marcoqwent"]["rank_progress"] is None
    conn.close()
    r = qf.get_engineer("Lori Jameson")
    assert r["found"] is True
    assert r["requirements"][0]["met"] is None                  # progress unknown, not "no"
    assert "2026-09-21" in r["summary"]


def test_every_offering_is_listed_not_just_one_per_grade(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    conn = sqlite3.connect(path)
    conn.executemany("INSERT INTO engineer_unlocks VALUES ('Felicity Farseer', ?, ?)",
                     [(5, "Frame Shift Drive"), (3, "Thrusters"), (3, "Sensors"), (1, "Shield Booster")])
    conn.commit()
    conn.close()
    r = qf.get_engineer("Felicity Farseer")
    assert r["unlocks_by_grade"] == {1: "Shield Booster", 3: "Sensors, Thrusters", 5: "Frame Shift Drive"}
    assert ("Felicity Farseer offers: Frame Shift Drive up to grade 5; Sensors, Thrusters up to grade 3; "
            "Shield Booster up to grade 1.") in r["summary"]


def test_an_odyssey_engineers_upgrades_are_in_the_summary(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO engineers VALUES (?,?,?,?,?,?,?)",
                 ("Domino Green", "odyssey", "Core Systems", "The Jackrabbit", "Orishis", "Travel 100ly", None))
    conn.executemany("INSERT INTO personal_upgrades (engineer_name, upgrade) VALUES ('Domino Green', ?)",
                     [("Greater range",), ("Stability",)])
    conn.commit()
    conn.close()
    assert "Domino Green offers: Greater range, Stability." in qf.get_engineer("Domino Green")["summary"]


def test_below_rank_five_it_says_the_higher_grades_need_more_rank(tmp_path, monkeypatch):
    path = _db(tmp_path, monkeypatch)
    _play(path, _progress("Marco Qwent", "Unlocked", 3, 52))
    assert "Their grades above 3 may need more rank with them first." in qf.get_engineer("Marco Qwent")["summary"]
    _play(path, _progress("Marco Qwent", "Unlocked", 5))
    assert "more rank" not in qf.get_engineer("Marco Qwent")["summary"]
