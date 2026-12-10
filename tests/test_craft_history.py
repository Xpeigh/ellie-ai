import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import crafted_from_journal as cfj
import journal_watcher as jw
import setup as setup_script


def _craft(blueprint, when):
    return {"timestamp": when, "event": "EngineerCraft", "BlueprintName": blueprint, "Level": 1}


def _journals(folder):
    """One old-style file name (sorts LAST by name, is earliest by time) and one new-style."""
    folder.mkdir()
    (folder / "Journal.221223180621.01.log").write_text(
        json.dumps(_craft("FSD_LongRange", "2022-12-23T18:00:00Z")) + "\n"
        + json.dumps(_craft("Sensor_LongRange", "2022-12-23T18:05:00Z")) + "\n", encoding="utf-8")
    (folder / "Journal.2026-11-05T184528.01.log").write_text(
        json.dumps(_craft("FSD_LongRange", "2026-11-05T19:00:00Z")) + "\n"
        + "not json\n" + json.dumps({"event": "Music"}) + "\n", encoding="utf-8")
    return folder


def _rows(path):
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute("SELECT fdname, last_crafted FROM crafted_blueprints ORDER BY fdname").fetchall()
    finally:
        conn.close()


def test_the_backfill_reads_every_file_and_keeps_the_latest_time_whatever_the_file_names(tmp_path):
    path = tmp_path / "b.db"
    conn = sqlite3.connect(str(path))
    jw.build_schema(conn)
    folder = _journals(tmp_path / "journals")
    assert cfj.backfill(conn, folder) == 2
    assert cfj.backfill(conn, folder) == 2                   # running it again changes nothing
    conn.close()
    assert _rows(path) == [("FSD_LongRange", "2026-11-05T19:00:00Z"), ("Sensor_LongRange", "2022-12-23T18:05:00Z")]


def test_setup_fills_an_empty_table_without_asking(tmp_path, monkeypatch, capsys):
    path = tmp_path / "s.db"
    monkeypatch.setattr(setup_script, "DB_PATH", path)
    monkeypatch.setattr(setup_script, "_ask_yes_no", lambda *a, **k: (_ for _ in ()).throw(AssertionError("asked")))
    setup_script.ensure_live_tables()
    assert setup_script.setup_craft_history(_journals(tmp_path / "journals")) is True
    assert len(_rows(path)) == 2
    assert "2 blueprints" in capsys.readouterr().out


def test_setup_adds_older_crafts_even_after_the_watcher_has_recorded_one(tmp_path, monkeypatch, capsys):
    """Starting the watcher before setup puts the latest journal's crafts in the table first."""
    path = tmp_path / "s.db"
    monkeypatch.setattr(setup_script, "DB_PATH", path)
    setup_script.ensure_live_tables()
    conn = sqlite3.connect(str(path))
    jw.record_craft(conn, _craft("Engine_Dirty", "2026-01-01T00:00:00Z"))
    conn.close()
    assert setup_script.setup_craft_history(_journals(tmp_path / "journals")) is True
    assert [name for name, _ in _rows(path)] == ["Engine_Dirty", "FSD_LongRange", "Sensor_LongRange"]
    assert "3 blueprints" in capsys.readouterr().out


def test_setup_says_so_when_there_is_no_journal_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup_script, "DB_PATH", tmp_path / "s.db")
    setup_script.ensure_live_tables()
    assert setup_script.setup_craft_history(tmp_path / "nowhere") is False
    assert "No journal folder" in capsys.readouterr().out


def test_the_readiness_report_lists_the_table_and_main_runs_the_step():
    assert "crafted_blueprints" in next(t for g, t in setup_script.STEP_TABLES.items() if g.startswith("Live state"))
    import inspect
    assert "setup_craft_history()" in inspect.getsource(setup_script.main)
