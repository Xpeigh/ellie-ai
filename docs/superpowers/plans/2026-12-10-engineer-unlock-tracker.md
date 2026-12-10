# Engineer Unlock Tracker Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ellie answers "which engineer should I unlock next?" and "what's left to unlock <engineer>?" from the commander's own journal, Coriolis and the optional engineers sheet.

**Architecture:** The journal watcher stores two new facts (rank progress, and the set of blueprints ever crafted). A new pure module, `engineer_unlocks.py`, reads requirement lines, orders engineers greedily and words the summaries. `query_functions.py` reads the tables and calls it: `get_engineer` gains the commander's standing, and a new tool `next_engineer_unlocks` ranks.

**Tech Stack:** Python 3.13, SQLite, pytest, Ollama (`bonsai-2:4b`) for the local benchmark. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-11-13-engineer-unlock-tracker-design.md`

## Global Constraints

- The model never states a number the code did not compute: every figure a tool returns is also written into its `summary`.
- Tools are read-only. Only the watcher, the backfill and setup write.
- Every tool function in `DISPATCH` (except `player_state`) has `@_needs_setup` directly above its `def`; a guard test enforces it.
- `get_engineer` returns every key it returns today, unchanged; new keys are only added.
- Requirement lines are ticked only for referrals and ranks. Every other line is quoted exactly as the sheet words it with `met: None`.
- The journal's stage wins over the sheet's text.
- `STALE_AFTER_DAYS = 7`; `limit` is 1 to 10, default 5.
- Tests use temporary databases and never open `elite-dangerous.db`.
- Run the suite with `python -m pytest tests` (the bare `pytest` at the root imports a script that calls Ollama). Baseline: 746 passed.
- Commit locally; do not push or merge without the owner.
- Work on a branch `engineer-unlock-tracker` cut from `main`.

## Review Focus

1. **An install that pulled the update but has not run setup or the watcher:** `engineer_progress` has no `rank_progress` column. `plan_upgrade` and `get_engineer` must keep working, not raise "no such column". (Task 5)
2. **A database with the sheet but no journal tables** (the README's manual setup): `get_engineer` must still give location and unlocks, and say the watcher has not run. (Task 5)
3. **Names as a commander types them:** "Tod McQuinn", "Colonel Bris Dekker", "felicity farseer" resolve; a blank or unknown name returns `found: False` and never matches the first row. (Task 5)
4. **A small model's `limit`:** `"3"`, `"None"`, `0`, `50`, `2.5` each give a sensible default or a plain reason, never a crash. (Task 6)
5. **An engineer with no requirement text** (NULL or empty `prerequisites`): an empty requirements list and a summary that still reads. (Task 3)

## File Structure

| File | Responsibility |
|---|---|
| `journal_watcher.py` (modify) | Schema + migration; store `RankProgress`; `record_craft` |
| `crafted_from_journal.py` (create) | Backfill the crafted set from every journal file |
| `setup.py` (modify) | Run the backfill when the set is empty; list the table |
| `engineer_unlocks.py` (create) | Pure: names, requirement ticks, freshness, greedy order, summaries |
| `query_functions.py` (modify) | Read tables; `get_engineer` standing; `next_engineer_unlocks` |
| `ellie_chat.py` (modify) | Tool schema, dispatch, `get_engineer` description |

---

### Task 1: The watcher stores rank progress and crafted blueprints

**Files:**
- Modify: `journal_watcher.py` (`build_schema`, the `EngineerCraft` and `EngineerProgress` branches of `process_event`)
- Modify: `tests/test_plan_upgrade.py:29` (positional insert)
- Test: `tests/test_journal_watcher_engineers.py`

**Interfaces:**
- Produces: table `engineer_progress(engineer_name, rank_stage, rank_value, last_updated, rank_progress)`; table `crafted_blueprints(fdname TEXT PRIMARY KEY, last_crafted TEXT)`; `journal_watcher.record_craft(conn, event) -> None`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_journal_watcher_engineers.py`:

```python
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
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_journal_watcher_engineers.py -q`
Expected: FAIL, `no such column: rank_progress` and `no such table: crafted_blueprints`.

- [ ] **Step 3: Implement**

In `journal_watcher.py` `build_schema`, replace the `engineer_progress` statement with:

```sql
        CREATE TABLE IF NOT EXISTS engineer_progress (
            engineer_name TEXT PRIMARY KEY, rank_stage TEXT, rank_value INTEGER,
            last_updated TEXT, rank_progress INTEGER
        );

        -- every blueprint the commander has ever crafted: a SET, because the
        -- watcher replays a journal file on every start and counts would double
        CREATE TABLE IF NOT EXISTS crafted_blueprints (
            fdname TEXT PRIMARY KEY, last_crafted TEXT
        );
```

After the `commander_status` column migration loop, add:

```python
    existing = {row[1] for row in conn.execute("PRAGMA table_info(engineer_progress)")}
    if "rank_progress" not in existing:
        conn.execute("ALTER TABLE engineer_progress ADD COLUMN rank_progress INTEGER")
```

Above `process_event`, add:

```python
def record_craft(conn, event):
    """Remember that the commander has crafted this blueprint, keeping the latest time. An
    experimental-effect craft is not a blueprint craft. Replaying events changes nothing."""
    blueprint = event.get("BlueprintName")
    if not blueprint or event.get("ApplyExperimentalEffect"):
        return
    conn.execute(
        "INSERT INTO crafted_blueprints (fdname, last_crafted) VALUES (?, ?) "
        "ON CONFLICT(fdname) DO UPDATE SET "
        "last_crafted = MAX(COALESCE(last_crafted, ''), COALESCE(excluded.last_crafted, ''))",
        (blueprint, event.get("timestamp")),
    )
    conn.commit()
```

In the `EngineerCraft` branch, after the ingredients loop, add `record_craft(conn, event)`.

In the `EngineerProgress` branch, replace the `conn.execute(...)` call with:

```python
            conn.execute(
                "INSERT INTO engineer_progress (engineer_name, rank_stage, rank_value, last_updated, rank_progress) "
                "VALUES (?,?,?,?,?) "
                "ON CONFLICT(engineer_name) DO UPDATE SET "
                "rank_stage = COALESCE(excluded.rank_stage, rank_stage), "
                "rank_value = COALESCE(excluded.rank_value, rank_value), "
                "rank_progress = COALESCE(excluded.rank_progress, rank_progress), "
                "last_updated = excluded.last_updated",
                (name, eng.get("Progress"), eng.get("Rank"), now, eng.get("RankProgress")),
            )
```

In `tests/test_plan_upgrade.py`, the helper `_engineer` inserts positionally; make it name its columns:

```python
    conn.execute("INSERT OR REPLACE INTO engineer_progress (engineer_name, rank_stage, rank_value, last_updated) VALUES (?,?,?,?)",
                 (name, stage, rank, "2026-11-08T00:00:00Z"))
```

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest tests -q`
Expected: PASS, 751 passed.

- [ ] **Step 5: Commit**

```bash
git add journal_watcher.py tests/test_journal_watcher_engineers.py tests/test_plan_upgrade.py
git commit -m "Watcher: store engineer rank progress and the set of crafted blueprints"
```

---

### Task 2: Backfill the crafted set from the journals, and have setup run it

**Files:**
- Create: `crafted_from_journal.py`
- Modify: `setup.py` (`STEP_TABLES`, `ensure_live_tables` message, new `setup_craft_history`, `main`)
- Modify: `tests/test_setup_corrections.py:89` (the stubbed step list: without this, `main()` would run the new step against the real database)
- Test: `tests/test_craft_history.py`

**Interfaces:**
- Consumes: `journal_watcher.build_schema`, `journal_watcher.record_craft`, `journal_watcher.JOURNAL_DIR`.
- Produces: `crafted_from_journal.backfill(conn, journal_dir) -> int` (blueprints stored afterwards); `setup.setup_craft_history(journal_dir=None) -> bool`.

The spec says the backfill orders events by timestamp because journal file names do not sort by time (F10). `record_craft` keeps the maximum timestamp, so the result does not depend on file order at all; no sort is needed, and the first test pins that.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_craft_history.py`:

```python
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


def test_setup_leaves_a_filled_table_alone(tmp_path, monkeypatch, capsys):
    path = tmp_path / "s.db"
    monkeypatch.setattr(setup_script, "DB_PATH", path)
    setup_script.ensure_live_tables()
    conn = sqlite3.connect(str(path))
    jw.record_craft(conn, _craft("Engine_Dirty", "2026-01-01T00:00:00Z"))
    conn.close()
    assert setup_script.setup_craft_history(_journals(tmp_path / "journals")) is True
    assert _rows(path) == [("Engine_Dirty", "2026-01-01T00:00:00Z")]
    assert "already has 1" in capsys.readouterr().out


def test_setup_says_so_when_there_is_no_journal_folder(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(setup_script, "DB_PATH", tmp_path / "s.db")
    setup_script.ensure_live_tables()
    assert setup_script.setup_craft_history(tmp_path / "nowhere") is False
    assert "No journal folder" in capsys.readouterr().out


def test_the_readiness_report_lists_the_table_and_main_runs_the_step():
    assert "crafted_blueprints" in next(t for g, t in setup_script.STEP_TABLES.items() if g.startswith("Live state"))
    import inspect
    assert "setup_craft_history()" in inspect.getsource(setup_script.main)
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_craft_history.py -q`
Expected: FAIL, `No module named 'crafted_from_journal'`.

- [ ] **Step 3: Implement**

Create `crafted_from_journal.py`:

```python
"""
Fill the list of blueprints you have ever crafted from YOUR OWN journals. journal_watcher.py keeps it
current, but it only reads your latest journal; this reads all of them once. setup.py runs it when the
list is empty.

    python crafted_from_journal.py                  # your journal folder
    python crafted_from_journal.py "D:\\Journals"    # another folder
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path

import journal_watcher as jw


def backfill(conn, journal_dir):
    """Record every EngineerCraft in every journal file. Returns how many blueprints are stored
    afterwards. The order files are read in does not matter: the latest time is kept."""
    for path in Path(journal_dir).glob("Journal.*.log"):
        with open(path, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                if '"EngineerCraft"' not in line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if event.get("event") == "EngineerCraft":
                    jw.record_craft(conn, event)
    return conn.execute("SELECT COUNT(*) FROM crafted_blueprints").fetchone()[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description="List the blueprints you have crafted, from your journals.")
    parser.add_argument("journal_dir", nargs="?", default=str(jw.JOURNAL_DIR))
    args = parser.parse_args(argv)
    conn = sqlite3.connect(jw.DB_PATH, timeout=30)
    try:
        jw.build_schema(conn)
        print(f"crafted_blueprints: {backfill(conn, args.journal_dir)} blueprints")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

In `setup.py`: add `"crafted_blueprints"` to the "Live state" list in `STEP_TABLES`; change the print in `ensure_live_tables` to `print("commander_status / materials_inventory / engineer_progress / crafted_blueprints ready.")`; add after `ensure_live_tables`:

```python
def setup_craft_history(journal_dir=None):
    """Which blueprints you have crafted, from all your journals. Only needed while the list is
    empty: journal_watcher.py adds to it as you play."""
    _heading("Craft history (from your journals)")
    existing = _table_count("crafted_blueprints")
    if existing:
        print(f"crafted_blueprints already has {existing} blueprints -- the journal watcher keeps it current.")
        return True
    sys.path.insert(0, str(SCRIPT_DIR))
    import crafted_from_journal
    import journal_watcher as jw

    folder = Path(journal_dir) if journal_dir else jw.JOURNAL_DIR
    if not folder.is_dir():
        print(f"No journal folder at {folder} -- skipping. Ellie will rank engineers without your craft history.")
        return False
    conn = sqlite3.connect(DB_PATH)
    try:
        count = crafted_from_journal.backfill(conn, folder)
    finally:
        conn.close()
    print(f"crafted_blueprints: {count} blueprints found in your journals.")
    return True
```

In `main()`, add `setup_craft_history()` on the line after `ensure_live_tables()`.

In `tests/test_setup_corrections.py`, add `"setup_craft_history"` to the tuple of stubbed step names in `test_main_runs_the_corrections_step_after_the_tables_are_built`.

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest tests -q`
Expected: PASS, 756 passed.

- [ ] **Step 5: Commit**

```bash
git add crafted_from_journal.py setup.py tests/test_craft_history.py tests/test_setup_corrections.py
git commit -m "Backfill the crafted-blueprint list from the journals; setup runs it when empty"
```

---

### Task 3: Requirement ticks, freshness and the standing summary (pure)

**Files:**
- Create: `engineer_unlocks.py`
- Test: `tests/test_engineer_requirements.py`

**Interfaces:**
- Consumes: `blueprint_mapping.engineer_key`.
- Produces:
  - `name_keys(name) -> set[str]`
  - `find_engineer(engineers, name) -> dict | None`, where `engineers` is `{engineer_key: {"name", "stage", "rank", "rank_progress"}}`
  - `check_requirements(prerequisites, engineers, ladders) -> list[{"text", "kind", "met", "detail"}]`, where `ladders` is `{"combat" | "trader" | "explorer" | "imperial navy" | "federal navy": (rank_names, current_int_or_None)}`
  - `freshness(as_of) -> {"as_of", "stale", "note"}`, `utcnow()` (tests replace it), `NOT_RUN_NOTE`, `STALE_AFTER_DAYS`
  - `standing_summary(name, station, system, status, requirements, note) -> str`, where `status` has `stage` ("Unlocked", "Invited", "Known", "not met", "unknown"), `rank`, `rank_progress`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_engineer_requirements.py`:

```python
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import blueprint_mapping as bm
import engineer_unlocks as eu
import query_functions as qf


def _engineers(*rows):
    return {bm.engineer_key(n): {"name": n, "stage": s, "rank": r, "rank_progress": p} for n, s, r, p in rows}


def _ladders(combat=3, trader=9, explorer=7, empire=12, federal=7):
    return {"combat": (qf.COMBAT_RANKS, combat), "trader": (qf.TRADE_RANKS, trader),
            "explorer": (qf.EXPLORE_RANKS, explorer), "imperial navy": (qf.EMPIRE_RANKS, empire),
            "federal navy": (qf.FEDERATION_RANKS, federal)}


def _one(line, engineers=None, ladders=None):
    [result] = eu.check_requirements(line, engineers if engineers is not None else {}, ladders or _ladders())
    return result


REFERRAL = "1/3 progress to G4 with Marco Qwent"


@pytest.mark.parametrize("rank, progress, met", [
    (5, 0, True), (4, 0, True), (3, 52, True), (3, 34, True), (3, 33, False), (3, 20, False), (2, 90, False)])
def test_a_referral_needs_the_grade_or_enough_progress_towards_it(rank, progress, met):
    result = _one(REFERRAL, _engineers(("Marco Qwent", "Unlocked", rank, progress)))
    assert result["kind"] == "referral" and result["met"] is met
    assert result["text"] == REFERRAL
    assert result["detail"].startswith(f"Marco Qwent is rank {rank}")


def test_the_referral_detail_says_the_progress_below_rank_5_only():
    assert _one(REFERRAL, _engineers(("Marco Qwent", "Unlocked", 3, 52)))["detail"] == "Marco Qwent is rank 3 at 52%"
    assert _one(REFERRAL, _engineers(("Marco Qwent", "Unlocked", 5, 0)))["detail"] == "Marco Qwent is rank 5"


@pytest.mark.parametrize("engineers, met, detail", [
    (_engineers(("Marco Qwent", "Invited", None, None)), False, "Marco Qwent is invited, not unlocked"),
    (_engineers(("Liz Ryder", "Unlocked", 5, 0)), False, "Marco Qwent has not been met"),
    (_engineers(("Marco Qwent", "Unlocked", None, None)), None, "Marco Qwent's rank isn't known yet"),
    (_engineers(("Marco Qwent", "Unlocked", 3, None)), None, "Marco Qwent is rank 3; the progress to rank 4 isn't known yet"),
    ({}, None, "no engineer data from your journal yet"),
])
def test_a_referral_that_cannot_be_met_or_judged_says_why(engineers, met, detail):
    result = _one(REFERRAL, engineers)
    assert result["met"] is met and result["detail"] == detail


def test_the_referrer_is_found_despite_the_quote_style():
    mine = _engineers(("Tod 'The Blaster' McQuinn", "Unlocked", 5, 0))
    assert _one('1/3 progress to G4 with Tod "The Blaster" McQuinn', mine)["met"] is True


@pytest.mark.parametrize("line, met", [
    ("Combat rank ≥ Competent", True), ("Combat rank ≥ Expert", False), ("Combat rank ≥ Dangerous", False),
    ("Trader rank ≥ Merchant", True),          # commander is Elite I, above the named ranks
    ("Trader rank ≥ Elite", True), ("Explorer rank ≥ Surveyor", True),
    ("Imperial Navy Rank ≥ Outsider", True), ("Federal Navy Rank ≥ Midshipman", True)])
def test_rank_lines_compare_against_the_commanders_rank(line, met):
    result = _one(line)
    assert result["kind"] == "rank" and result["met"] is met and result["detail"].startswith("you are ")


def test_an_unknown_commander_rank_is_not_a_no():
    result = _one("Combat rank ≥ Expert", ladders=_ladders(combat=None))
    assert result["met"] is None and result["detail"] == "your rank isn't known yet"


@pytest.mark.parametrize("line", [
    "Provide 50 units of Bromellite", "≥ Friendly with Alliance", "Alioth permit", "Public Knowledge",
    "Travel ≥ 5kly from start system", "Combat rank ≥ Sergeant", "Mining rank ≥ Elite"])
def test_everything_else_is_quoted_and_never_guessed(line):
    assert _one(line) == {"text": line, "kind": "other", "met": None, "detail": "Ellie can't see this"}


@pytest.mark.parametrize("text", [None, "", "\n  \n"])
def test_no_requirement_text_gives_an_empty_list_and_a_summary_that_still_reads(text):
    assert eu.check_requirements(text, {}, _ladders()) == []
    summary = eu.standing_summary("Ram Tah", None, "Meene", {"stage": "Invited", "rank": None, "rank_progress": None}, [], None)
    assert summary == "Ram Tah is not unlocked: the game lists you as Invited. Ram Tah is in Meene."


def test_the_summary_lists_done_not_done_and_unchecked_lines():
    reqs = eu.check_requirements(
        "1/3 progress to G4 with Marco Qwent\nCombat rank ≥ Expert\nProvide 25 units of Kongga Ale",
        _engineers(("Marco Qwent", "Unlocked", 3, 52)), _ladders())
    summary = eu.standing_summary("Lori Jameson", "Jameson Base", "Shinrarta Dezhra",
                                  {"stage": "Known", "rank": None, "rank_progress": None}, reqs, None)
    assert "Lori Jameson is not unlocked: the game lists you as Known." in summary
    assert "at Jameson Base, Shinrarta Dezhra." in summary
    assert "Done: 1/3 progress to G4 with Marco Qwent (Marco Qwent is rank 3 at 52%)." in summary
    assert "Not done: Combat rank ≥ Expert (you are Competent)." in summary
    assert "Ellie can't check: Provide 25 units of Kongga Ale." in summary
    assert "disagree" not in summary


# The four real cases (spec F4) where the sheet and the game disagree
@pytest.mark.parametrize("referrer", [
    ("Selene Jean", "Unlocked", 1, 0), ("Juri Ishmaak", "Invited", None, None)])
def test_when_the_game_has_invited_you_the_game_wins(referrer):
    reqs = eu.check_requirements(f"1/3 progress to G4 with {referrer[0]}", _engineers(referrer), _ladders())
    assert reqs[0]["met"] is False                     # the cross is kept
    summary = eu.standing_summary("Bill Turner", None, "Alioth", {"stage": "Invited", "rank": None, "rank_progress": None}, reqs, None)
    assert "The sheet and the game disagree: the game has already invited you, so go by the game." in summary


@pytest.mark.parametrize("status, expected", [
    ({"stage": "Unlocked", "rank": 3, "rank_progress": 52}, "You have unlocked Marco Qwent (rank 3, 52% to the next)."),
    ({"stage": "Unlocked", "rank": 5, "rank_progress": 0}, "You have unlocked Marco Qwent (rank 5)."),
    ({"stage": "Unlocked", "rank": None, "rank_progress": None}, "You have unlocked Marco Qwent."),
    ({"stage": "not met", "rank": None, "rank_progress": None}, "You haven't met Marco Qwent yet."),
])
def test_the_summary_opens_with_where_you_stand(status, expected):
    assert eu.standing_summary("Marco Qwent", None, None, status, None, None) == expected


def test_the_date_is_always_given_and_only_older_than_seven_days_asks_for_a_refresh(monkeypatch):
    monkeypatch.setattr(eu, "utcnow", lambda: datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc))
    assert eu.freshness("2026-12-03T12:00:00Z") == {"as_of": "2026-12-03T12:00:00Z", "stale": False,
                                                    "note": "Your journal data was last read on 2026-12-03."}
    old = eu.freshness("2026-12-03T11:59:59Z")
    assert old["stale"] is True
    assert old["note"] == "Your journal data was last read on 2026-12-03: run `python journal_watcher.py` to bring it up to date."


def test_no_journal_data_says_the_watcher_has_not_run():
    assert eu.freshness(None) == {"as_of": None, "stale": True, "note": eu.NOT_RUN_NOTE}


@pytest.mark.parametrize("typed", ['Tod "The Blaster" McQuinn', "Tod 'The Blaster' McQuinn", "Tod McQuinn", "tod mcquinn"])
def test_a_nickname_may_be_left_out(typed):
    assert eu.name_keys(typed) & eu.name_keys('Tod "The Blaster" McQuinn')


def test_misspellings_match_and_a_blank_name_matches_nothing():
    assert eu.name_keys("Colonel Bris Dekker") & eu.name_keys("Coloner Bris Dekker")
    assert eu.name_keys("") == set() and eu.name_keys(None) == set()
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_engineer_requirements.py -q`
Expected: FAIL, `No module named 'engineer_unlocks'`.

- [ ] **Step 3: Implement**

Create `engineer_unlocks.py`:

```python
"""
The engineer unlock tracker's pure parts: reading the requirement lines in the engineers sheet, saying
where the commander stands, saying how old the journal data is, and (below) ordering which engineer to
unlock next. No database here: query_functions.py reads the tables and passes plain values in.
"""
import re
from datetime import datetime, timedelta, timezone

from blueprint_mapping import engineer_key

STALE_AFTER_DAYS = 7
NOT_RUN_NOTE = ("Ellie has no engineer data from your journal yet: run `python journal_watcher.py` once "
                "(the game doesn't need to be running).")
CANT_CHECK = "Ellie can't see this"

_NICKNAME = re.compile(r"""\s+["'“‘][^"'“”‘’]+["'”’](?=\s)""")
_REFERRAL = re.compile(r"^(\d+)\s*/\s*(\d+)\s+progress\s+to\s+G([1-5])\s+with\s+(.+)$", re.IGNORECASE)
_RANK = re.compile(r"^(Combat|Trader|Explorer|Imperial Navy|Federal Navy)\s+rank\s*(?:≥|>=)\s*(.+)$", re.IGNORECASE)


def name_keys(name):
    """The keys an engineer's name can be found by: as written, and without a quoted nickname
    ('Tod "The Blaster" McQuinn' is also 'Tod McQuinn'). Empty for a blank name."""
    keys = {engineer_key(name), engineer_key(_NICKNAME.sub("", name or ""))}
    keys.discard("")
    return keys


def find_engineer(engineers, name):
    """The entry of {engineer_key: entry} for this name, however it is spelled; None when absent."""
    wanted = name_keys(name)
    for key in wanted:
        if key in engineers:
            return engineers[key]
    return next((e for e in engineers.values() if wanted & name_keys(e["name"])), None)


def _rank_text(who, rank, progress):
    return f"{who} is rank {rank}" + (f" at {progress}%" if progress is not None and rank < 5 else "")


def _check_referral(match, engineers):
    """(met, detail) for 'N/M progress to G# with X': X is at rank # or above, or one rank below it
    with at least N/M of the way there."""
    needed, of, grade, who = int(match[1]), int(match[2]), int(match[3]), match[4].strip()
    if not engineers:
        return None, "no engineer data from your journal yet"
    other = find_engineer(engineers, who)
    if other is None or not other["stage"]:
        return False, f"{who} has not been met"
    if other["stage"] != "Unlocked":
        return False, f"{who} is {other['stage'].lower()}, not unlocked"
    rank, progress = other["rank"], other["rank_progress"]
    if rank is None:
        return None, f"{who}'s rank isn't known yet"
    if rank >= grade:
        return True, _rank_text(who, rank, progress)
    if rank < grade - 1:
        return False, _rank_text(who, rank, progress)
    if progress is None:
        return None, f"{who} is rank {rank}; the progress to rank {grade} isn't known yet"
    return progress * of >= 100 * needed, _rank_text(who, rank, progress)


def _check_rank(match, ladders):
    """(met, detail) for 'Combat rank ≥ Expert', or None when the ladder or rank name is not one we know."""
    names, mine = ladders.get(match[1].lower(), ([], None))
    lowered = [n.lower() for n in names]
    wanted = match[2].strip().lower()
    if wanted not in lowered:
        return None
    if mine is None:
        return None, "your rank isn't known yet"
    have = names[mine] if 0 <= mine < len(names) else f"above {names[-1]}"
    return mine >= lowered.index(wanted), f"you are {have}"


def check_requirements(prerequisites, engineers, ladders):
    """One {"text", "kind", "met", "detail"} per line of the sheet's requirement text. Only referrals
    and ranks are judged; every other line is quoted with met None."""
    checked = []
    for line in (prerequisites or "").splitlines():
        text = line.strip()
        if not text:
            continue
        referral, rank = _REFERRAL.match(text), _RANK.match(text)
        kind, outcome = "other", None
        if referral:
            kind, outcome = "referral", _check_referral(referral, engineers)
        elif rank:
            outcome = _check_rank(rank, ladders)
            kind = "rank" if outcome else "other"
        met, detail = outcome if outcome else (None, CANT_CHECK)
        checked.append({"text": text, "kind": kind, "met": met, "detail": detail})
    return checked


def utcnow():
    return datetime.now(timezone.utc)


def freshness(as_of):
    """{"as_of", "stale", "note"} for the newest time the watcher wrote engineer data."""
    if not as_of:
        return {"as_of": None, "stale": True, "note": NOT_RUN_NOTE}
    try:
        when = datetime.strptime(as_of, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return {"as_of": as_of, "stale": False, "note": None}
    stale = utcnow() - when > timedelta(days=STALE_AFTER_DAYS)
    note = f"Your journal data was last read on {when.date().isoformat()}"
    note += ": run `python journal_watcher.py` to bring it up to date." if stale else "."
    return {"as_of": as_of, "stale": stale, "note": note}


def standing_summary(name, station, system, status, requirements, note):
    """The paragraph the model reads back: where the commander stands with one engineer."""
    stage, parts = status["stage"], []
    if stage == "Unlocked":
        rank, progress = status["rank"], status["rank_progress"]
        detail = ""
        if rank is not None:
            further = f", {progress}% to the next" if rank < 5 and progress is not None else ""
            detail = f" (rank {rank}{further})"
        parts.append(f"You have unlocked {name}{detail}.")
    elif stage == "not met":
        parts.append(f"You haven't met {name} yet.")
    elif stage != "unknown":
        parts.append(f"{name} is not unlocked: the game lists you as {stage}.")
    if system:
        parts.append(f"{name} is at {station}, {system}." if station else f"{name} is in {system}.")
    requirements = requirements or []
    for label, met in (("Done", True), ("Not done", False)):
        lines = [f"{r['text']} ({r['detail']})" for r in requirements if r["met"] is met]
        if lines:
            parts.append(f"{label}: " + "; ".join(lines) + ".")
    unchecked = [r["text"] for r in requirements if r["met"] is None]
    if unchecked:
        parts.append("Ellie can't check: " + "; ".join(unchecked) + ".")
    if stage == "Invited" and any(r["met"] is False for r in requirements):
        parts.append("The sheet and the game disagree: the game has already invited you, so go by the game.")
    if note:
        parts.append(note)
    return " ".join(parts)
```

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_engineer_requirements.py -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add engineer_unlocks.py tests/test_engineer_requirements.py
git commit -m "Engineer requirements: tick referrals and ranks, quote the rest, say how old the data is"
```

---

### Task 4: The greedy unlock order (pure)

**Files:**
- Modify: `engineer_unlocks.py`
- Test: `tests/test_unlock_order.py`

**Interfaces:**
- Produces: `unlock_order(offers, unlocked, used, stages, names, limit) -> dict`
  - `offers`: `{(grp, fdname, grade): set of engineer keys}`; `unlocked`: set of keys; `used`: set of fdnames; `stages`: `{key: "Invited" | "Known" | None}`; `names`: `{key: display name}` for every key in `offers`; `limit`: int
  - returns `{"total", "reachable_now", "still_open", "picks": [{"key", "adds", "on_its_own"}], "nothing_more": [{"key", "on_its_own"}]}`; `adds` and `on_its_own` are `{"blueprint_grades", "in_blueprints_you_craft", "at_grade_5"}`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_unlock_order.py`:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import engineer_unlocks as eu

# have: unlocked. big: rows 1-4. sub: rows 1-2, both inside big's. other: rows 5-6.
OFFERS = {
    ("a", "BP1", 1): {"have"},
    ("a", "BP2", 1): {"big", "sub"},
    ("a", "BP2", 5): {"big", "sub"},
    ("a", "BP3", 1): {"big"},
    ("a", "BP3", 5): {"big"},
    ("b", "BP4", 1): {"other"},
    ("b", "BP5", 5): {"other"},
}
NAMES = {k: k.title() for k in ("have", "big", "sub", "other")}


def _order(used=(), stages=None, limit=10, unlocked=("have",), offers=OFFERS):
    return eu.unlock_order(offers, set(unlocked), set(used), stages or {}, NAMES, limit)


def _picks(result):
    return [(p["key"], p["adds"]["blueprint_grades"]) for p in result["picks"]]


def test_each_pick_is_credited_only_with_what_the_ones_above_leave():
    result = _order()
    assert _picks(result) == [("big", 4), ("other", 2)]
    assert result["total"] == 7 and result["reachable_now"] == 1 and result["still_open"] == 0
    assert sum(p["adds"]["blueprint_grades"] for p in result["picks"]) == result["total"] - result["reachable_now"]
    assert [(n["key"], n["on_its_own"]["blueprint_grades"]) for n in result["nothing_more"]] == [("sub", 2)]


def test_blueprints_you_craft_come_first():
    result = _order(used={"BP4"})
    assert _picks(result) == [("other", 2), ("big", 4)]
    assert result["picks"][0]["adds"] == {"blueprint_grades": 2, "in_blueprints_you_craft": 1, "at_grade_5": 1}


def test_on_its_own_counts_ignore_the_picks_above():
    result = _order(used={"BP4"})
    big = result["picks"][1]
    assert big["on_its_own"] == {"blueprint_grades": 4, "in_blueprints_you_craft": 0, "at_grade_5": 2}


def test_ties_go_to_invited_then_known_then_name():
    offers = {("a", "X", 1): {"zed"}, ("a", "Y", 1): {"amy"}, ("a", "Z", 1): {"bob"}}
    names = {"zed": "Zed", "amy": "Amy", "bob": "Bob"}
    result = eu.unlock_order(offers, set(), set(), {"zed": "Invited", "bob": "Known"}, names, 10)
    assert [p["key"] for p in result["picks"]] == ["zed", "bob", "amy"]
    result = eu.unlock_order(offers, set(), set(), {}, names, 10)
    assert [p["key"] for p in result["picks"]] == ["amy", "bob", "zed"]


def test_limit_stops_the_list_and_says_what_is_still_open():
    result = _order(limit=1)
    assert _picks(result) == [("big", 4)] and result["still_open"] == 2
    assert [n["key"] for n in result["nothing_more"]] == ["sub"]          # "other" still adds, so it is not listed here
    assert sum(p["adds"]["blueprint_grades"] for p in result["picks"]) == result["total"] - result["reachable_now"] - result["still_open"]


def test_an_unlocked_engineer_is_never_listed_and_nothing_open_means_no_picks():
    result = _order(unlocked=("have", "big", "other"))
    assert result["picks"] == [] and result["nothing_more"] == [] and result["still_open"] == 0
    assert result["reachable_now"] == result["total"] == 7
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_unlock_order.py -q`
Expected: FAIL, `module 'engineer_unlocks' has no attribute 'unlock_order'`.

- [ ] **Step 3: Implement**

Add to `engineer_unlocks.py` (constant beside the others, function at the end):

```python
_STAGE_ORDER = {"Invited": 0, "Known": 1}          # anything else ("not met") comes after
```

```python
def unlock_order(offers, unlocked, used, stages, names, limit):
    """Which engineer to unlock next, greedily: take whoever opens the most blueprint grades in
    blueprints the commander crafts (then most overall, then Invited before Known, then name), count
    those as reached, and repeat. Counts overlap between engineers, so each pick's "adds" is only what
    the picks above it leave."""
    open_rows = {row for row, who in offers.items() if not who & unlocked}
    theirs = {}
    for row in open_rows:
        for key in offers[row]:
            theirs.setdefault(key, set()).add(row)

    def counts(rows):
        return {"blueprint_grades": len(rows),
                "in_blueprints_you_craft": sum(1 for r in rows if r[1] in used),
                "at_grade_5": sum(1 for r in rows if r[2] == 5)}

    remaining, left, picks = set(open_rows), set(theirs), []

    def rank(key):
        adds = theirs[key] & remaining
        return (-sum(1 for r in adds if r[1] in used), -len(adds), _STAGE_ORDER.get(stages.get(key), 2), names[key])

    while left and len(picks) < limit:
        best = min(left, key=rank)
        adds = theirs[best] & remaining
        if not adds:
            break
        picks.append({"key": best, "adds": counts(adds), "on_its_own": counts(theirs[best])})
        left.discard(best)
        remaining -= adds
    spent = sorted((k for k in left if not theirs[k] & remaining), key=lambda k: (-len(theirs[k]), names[k]))
    return {"total": len(offers), "reachable_now": len(offers) - len(open_rows), "still_open": len(remaining),
            "picks": picks, "nothing_more": [{"key": k, "on_its_own": counts(theirs[k])} for k in spent]}
```

- [ ] **Step 4: Run to verify they pass**

Run: `python -m pytest tests/test_unlock_order.py -q`
Expected: PASS, 6 passed.

- [ ] **Step 5: Commit**

```bash
git add engineer_unlocks.py tests/test_unlock_order.py
git commit -m "Greedy unlock order: each engineer credited with what it adds beyond the ones above"
```

---

### Task 5: `get_engineer` says where the commander stands

**Files:**
- Modify: `query_functions.py` (`get_engineer`, `_commander_engineers`, new helpers, import)
- Test: `tests/test_get_engineer_status.py`

**Interfaces:**
- Consumes: everything Task 3 produces.
- Produces: `_commander_engineers(conn)` entries gain `"rank_progress"`; `_has_table(conn, name) -> bool`; `_journal_engineers(conn) -> (engineers, as_of)` ({} and None when there is no table); `_rank_ladders(conn) -> ladders`. `get_engineer` result gains `your_status`, `requirements` (absent when unlocked) and `summary`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_get_engineer_status.py`:

```python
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
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_get_engineer_status.py -q`
Expected: FAIL, `KeyError: 'your_status'`.

- [ ] **Step 3: Implement**

In `query_functions.py`, add `import engineer_unlocks as eu` beside the other local imports.

Replace `get_engineer` with:

```python
def _has_table(conn, name):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def _journal_engineers(conn):
    """(engineers, as_of) from the journal: {} and None when the watcher has never created the table."""
    if not _has_table(conn, "engineer_progress"):
        return {}, None
    as_of = conn.execute("SELECT MAX(last_updated) FROM engineer_progress").fetchone()[0]
    return _commander_engineers(conn), as_of


def _rank_ladders(conn):
    """Each rank ladder a requirement line can name, with the commander's rank on it (None if unknown)."""
    row = conn.execute("SELECT * FROM commander_status WHERE id = 1").fetchone() if _has_table(conn, "commander_status") else None
    mine = lambda column: row[column] if row else None
    return {"combat": (COMBAT_RANKS, mine("combat_rank")), "trader": (TRADE_RANKS, mine("trade_rank")),
            "explorer": (EXPLORE_RANKS, mine("explore_rank")), "imperial navy": (EMPIRE_RANKS, mine("empire_rank")),
            "federal navy": (FEDERATION_RANKS, mine("federation_rank"))}


def _sheet_engineer(conn, name):
    """The sheet's row for an engineer: the exact name first, then any spelling of it."""
    rows = conn.execute("SELECT * FROM engineers").fetchall()
    typed = (name or "").strip().lower()
    exact = next((r for r in rows if r["name"].lower() == typed), None)
    if exact:
        return exact
    wanted = eu.name_keys(name)
    return next((r for r in rows if wanted & eu.name_keys(r["name"])), None)


def _engineer_standing(conn, row):
    """What get_engineer adds about the commander: stage and rank, the requirement ticks, a summary."""
    engineers, as_of = _journal_engineers(conn)
    fresh = eu.freshness(as_of)
    mine = eu.find_engineer(engineers, row["name"])
    stage = ((mine and mine["stage"]) or "not met") if engineers else "unknown"
    status = {"stage": stage, "rank": mine["rank"] if mine else None,
              "rank_progress": mine["rank_progress"] if mine else None,
              "as_of": fresh["as_of"], "stale": fresh["stale"]}
    standing = {"your_status": status}
    requirements = None
    if stage != "Unlocked":
        requirements = eu.check_requirements(row["prerequisites"], engineers, _rank_ladders(conn))
        standing["requirements"] = requirements
    standing["summary"] = eu.standing_summary(row["name"], row["station"], row["system"], status, requirements, fresh["note"])
    return standing


@_needs_setup
def get_engineer(name: str) -> dict:
    """An engineer's location, prerequisites, what they unlock, and where the commander stands with them."""
    conn = _connect()
    try:
        row = _sheet_engineer(conn, name)
        if not row:
            return {"found": False, "name": name}

        result = dict(row)
        if row["engineer_type"] == "ship_module":
            unlocks = conn.execute(
                "SELECT grade, item FROM engineer_unlocks WHERE engineer_name = ? ORDER BY grade",
                (row["name"],),
            ).fetchall()
            result["unlocks_by_grade"] = {u["grade"]: u["item"] for u in unlocks}
        else:
            upgrades = conn.execute(
                "SELECT upgrade FROM personal_upgrades WHERE engineer_name = ?", (row["name"],)
            ).fetchall()
            result["upgrades"] = [u["upgrade"] for u in upgrades]
        result.update(_engineer_standing(conn, row))
    finally:
        conn.close()
    result["found"] = True
    return result
```

Replace `_commander_engineers` with:

```python
def _commander_engineers(conn):
    """{engineer_key: {"name", "stage", "rank", "rank_progress"}} from the journal-fed engineer_progress
    table ({} when empty). A database from before rank_progress was stored reads it as unknown."""
    columns = {r[1] for r in conn.execute("PRAGMA table_info(engineer_progress)")}
    progress = "rank_progress" if "rank_progress" in columns else "NULL AS rank_progress"
    return {engineer_key(r["engineer_name"]): {"name": r["engineer_name"], "stage": r["rank_stage"],
                                               "rank": r["rank_value"], "rank_progress": r["rank_progress"]}
            for r in conn.execute(f"SELECT engineer_name, rank_stage, rank_value, {progress} FROM engineer_progress")}
```

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest tests -q`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add query_functions.py tests/test_get_engineer_status.py
git commit -m "get_engineer says where the commander stands and what is left to unlock them"
```

---

### Task 6: The `next_engineer_unlocks` tool, registered

The function and its registration land together: a guard test requires every `@_needs_setup` function to be in `DISPATCH`.

**Files:**
- Modify: `query_functions.py` (new tool), `engineer_unlocks.py` (`ranking_summary`), `ellie_chat.py` (`TOOLS`, `DISPATCH`, `get_engineer` description)
- Modify: `tests/test_query_snapshot.py` (`TOOL_CALLS`), `tests/conftest.py` (`NEEDS_CORIOLIS_DATA`)
- Test: `tests/test_next_engineer_unlocks.py`, `tests/test_unlocks_real_data.py`, `tests/test_ellie_chat_unlock_tools.py`

**Interfaces:**
- Consumes: `eu.unlock_order`, `eu.check_requirements`, `eu.freshness`, `_journal_engineers`, `_rank_ladders`, `_has_table`, `_unset`, `_coerce_int_in_range`.
- Produces: `next_engineer_unlocks(limit=5) -> {"found", "engineers", "reachable_now", "total_blueprint_grades", "still_out_of_reach_after_these", "nothing_more_from", "as_of", "stale", "summary"}`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_next_engineer_unlocks.py`:

```python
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
```

Create `tests/test_unlocks_real_data.py`:

```python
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
```

These counts come from the owner's Coriolis clone of 2026-11-13. If a newer clone changes them, check the new figures by hand and update the test with a note.

Add `"test_unlocks_real_data.py",` to `NEEDS_CORIOLIS_DATA` in `tests/conftest.py`.

Create `tests/test_ellie_chat_unlock_tools.py`:

```python
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ellie_chat as ec


def _tool(name):
    return next(t["function"] for t in ec.TOOLS if t["function"]["name"] == name)


def test_the_ranking_tool_is_registered_with_an_optional_limit():
    tool = _tool("next_engineer_unlocks")
    assert "next_engineer_unlocks" in ec.DISPATCH
    assert tool["description"] == (
        "Which engineer the commander should unlock next: ranks the engineers they have not unlocked by how many "
        "new blueprints each would open. Use it when the commander asks who to unlock next without naming an engineer.")
    assert list(tool["parameters"]["properties"]) == ["limit"]
    assert tool["parameters"].get("required", []) == []


def test_get_engineer_says_it_covers_where_the_commander_stands():
    assert _tool("get_engineer")["description"] == (
        "Get an engineer's location, prerequisites to unlock, what blueprints/upgrades they offer, and what the "
        "commander still has to do to unlock them.")


def test_call_tool_reaches_it_with_no_arguments(monkeypatch):
    calls = []
    monkeypatch.setitem(ec.DISPATCH, "next_engineer_unlocks", lambda **kw: calls.append(kw) or {"found": False})
    ec.call_tool("next_engineer_unlocks", {})
    assert calls == [{}]
```

In `tests/test_query_snapshot.py`, add to `TOOL_CALLS`:

```python
    "next_engineer_unlocks": lambda: qf.next_engineer_unlocks(),
```

- [ ] **Step 2: Run to verify they fail**

Run: `python -m pytest tests/test_next_engineer_unlocks.py tests/test_unlocks_real_data.py tests/test_ellie_chat_unlock_tools.py -q`
Expected: FAIL, `has no attribute 'next_engineer_unlocks'`.

- [ ] **Step 3: Implement**

Add to `engineer_unlocks.py`:

```python
def ranking_summary(result, notes):
    """The paragraph the model reads back for "who should I unlock next", with every figure in it."""
    parts = []
    for i, e in enumerate(result["engineers"]):
        where = f", at {e['station']}, {e['system']}" if e.get("station") and e.get("system") else ""
        adds = e["adds"]
        text = (f"{'Unlock next' if i == 0 else 'Then'}: {e['name']} ({e['stage']}{where}) adds "
                f"{adds['blueprint_grades']} blueprint grades you can't reach now "
                f"({adds['in_blueprints_you_craft']} in blueprints you craft, {adds['at_grade_5']} at grade 5).")
        alone = e["on_its_own"]["blueprint_grades"]
        if alone != adds["blueprint_grades"]:
            text += f" On their own they would open {alone}."
        if e.get("not_done"):
            lines = "; ".join(e["not_done"])
            if e["stage"] == "Invited":              # the game wins over the sheet
                text += f" The sheet says not done: {lines}, but the game has already invited you, so go by the game."
            else:
                text += f" Not done yet: {lines}."
        parts.append(text)
    if not result["engineers"]:
        parts.append("Your unlocked engineers already reach every blueprint grade any engineer offers.")
    else:
        parts.append(f"Your unlocked engineers reach {result['reachable_now']} of {result['total_blueprint_grades']} "
                     f"blueprint grades today; {result['still_out_of_reach_after_these']} would still be out of reach "
                     "after the engineers listed.")
    if result["nothing_more_from"]:
        others = ", ".join(f"{o['name']} ({o['blueprint_grades_on_their_own']} on their own)"
                           for o in result["nothing_more_from"])
        parts.append(f"These add nothing beyond the engineers listed: {others}.")
    return " ".join(parts + notes)
```

Add to `query_functions.py`, after `get_engineer`:

```python
@_needs_setup
def next_engineer_unlocks(limit: int = 5) -> dict:
    """Which locked engineer to unlock next, in greedy order: each one is credited with the blueprint
    grades it adds beyond the ones listed above it."""
    count = 5
    if _unset(limit) is not None:
        count, problem = _coerce_int_in_range(limit, 1, 10, "limit")
        if problem:
            return {"found": False, "reason": problem}
    conn = _connect()
    try:
        offers, names = {}, {}
        for r in conn.execute("SELECT grp, fdname, grade, engineer FROM blueprint_engineers"):
            key = engineer_key(r["engineer"])
            offers.setdefault((r["grp"], r["fdname"], r["grade"]), set()).add(key)
            names[key] = ENGINEER_ALIASES.get(squash(r["engineer"]), r["engineer"])
        engineers, as_of = _journal_engineers(conn)
        crafted = ({r[0] for r in conn.execute("SELECT fdname FROM crafted_blueprints")}
                   if _has_table(conn, "crafted_blueprints") else set())
        sheet = ({engineer_key(r["name"]): dict(r) for r in conn.execute("SELECT * FROM engineers")}
                 if _has_table(conn, "engineers") else {})
        ladders = _rank_ladders(conn)
    finally:
        conn.close()
    if not offers:
        return {"found": False, "reason": "Ellie has no list of which engineers offer which blueprint yet. Run `python setup.py`."}
    if not engineers:
        return {"found": False, "reason": eu.NOT_RUN_NOTE}

    names.update({k: e["name"] for k, e in engineers.items() if k in names})      # the journal's spelling
    stages = {k: e["stage"] for k, e in engineers.items()}
    unlocked = {k for k, stage in stages.items() if stage == "Unlocked"}
    order = eu.unlock_order(offers, unlocked, crafted, stages, names, count)
    listed = []
    for pick in order["picks"]:
        key = pick["key"]
        entry = {"name": names[key], "stage": stages.get(key) or "not met",
                 "adds": pick["adds"], "on_its_own": pick["on_its_own"]}
        row = sheet.get(key)
        if row:
            checked = eu.check_requirements(row["prerequisites"], engineers, ladders)
            entry.update(system=row["system"], station=row["station"],
                         not_done=[f"{c['text']} ({c['detail']})" for c in checked if c["met"] is False],
                         cannot_check=[c["text"] for c in checked if c["met"] is None])
        listed.append(entry)

    fresh = eu.freshness(as_of)
    result = {
        "found": True, "engineers": listed, "reachable_now": order["reachable_now"],
        "total_blueprint_grades": order["total"], "still_out_of_reach_after_these": order["still_open"],
        "nothing_more_from": [{"name": names[o["key"]], "blueprint_grades_on_their_own": o["on_its_own"]["blueprint_grades"]}
                              for o in order["nothing_more"]],
        "as_of": fresh["as_of"], "stale": fresh["stale"],
    }
    notes = ["Every blueprint grade counts the same, however useful.",
             "An engineer you have unlocked still needs ranking up before they offer their higher grades.",
             "Odyssey suit and weapon engineers aren't ranked."]
    notes.append("'Blueprints you craft' means a blueprint you have crafted before, on any module." if crafted
                 else "No crafting history yet, so the order goes by blueprint grades alone.")
    if not sheet:
        notes.append("Locations and unlock requirements need your engineers spreadsheet.")
    if fresh["note"]:
        notes.append(fresh["note"])
    result["summary"] = eu.ranking_summary(result, notes)
    return result
```

Make sure `squash` and `ENGINEER_ALIASES` are in the existing `from blueprint_mapping import (...)` list.

In `ellie_chat.py`, change the `get_engineer` description to:

```python
            "description": "Get an engineer's location, prerequisites to unlock, what blueprints/upgrades they offer, and what the commander still has to do to unlock them.",
```

Append to `TOOLS`:

```python
    {
        "type": "function",
        "function": {
            "name": "next_engineer_unlocks",
            "description": "Which engineer the commander should unlock next: ranks the engineers they have not unlocked by how many new blueprints each would open. Use it when the commander asks who to unlock next without naming an engineer.",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "description": "How many engineers to list, 1 to 10; only when the commander says"}},
            },
        },
    },
```

and to `DISPATCH`:

```python
    "next_engineer_unlocks": qf.next_engineer_unlocks,
```

- [ ] **Step 4: Run the whole suite**

Run: `python -m pytest tests -q`
Expected: PASS. If a chat-history trimming test fails because the extra tool schema makes the prompt larger, fix the test's sizing, not the budget, and say so in the commit.

- [ ] **Step 5: Commit**

```bash
git add query_functions.py engineer_unlocks.py ellie_chat.py tests/
git commit -m "next_engineer_unlocks: who to unlock next, registered as a tool"
```

---

### Task 7: Benchmark, wording, docs and the real-data check

**Files:**
- Modify: `.superpowers/bench/bench_v2.py`, `.superpowers/bench/bench_models.py` (git-ignored; not committed)
- Modify: `README.md`, `docs/blueprint-data.md`, the spec (if wording changes)
- Modify if tuned: `ellie_chat.py`, `tests/test_ellie_chat_unlock_tools.py`

- [ ] **Step 1: Add the benchmark questions**

In `bench_v2.py` `build_questions`, after the P block:

```python
    # U: the engineer unlock tracker
    NEXT = "next_engineer_unlocks"
    first_pick = lambda: {"any_words": [qf.next_engineer_unlocks()["engineers"][0]["name"]]} if hasattr(qf, "next_engineer_unlocks") else {"any_words": ["?"]}
    add("U1", "U", T("Which engineer should I unlock next?", {NEXT}, key=first_pick))
    add("U2", "U", T("Who should I unlock next to get more blueprints?", {NEXT}, key=first_pick))
    add("U3", "U", T("What do I still need to do to unlock Petra Olmanova?", {"get_engineer"}, _has("petra"), key=lambda: {"any_words": ["Progenitor", "Expert"]}))
    add("U4", "U", T("How far am I from unlocking Bill Turner?", {"get_engineer"}, _has("turner"), key=lambda: {"any_words": ["Bromellite", "Selene", "Alliance", "invited"]}))
    add("U5", "U", T("What's left to unlock Colonel Bris Dekker?", {"get_engineer"}, _has("dekker"), key=lambda: {"any_words": ["Permit", "Juri", "Federation", "invited"]}))
    add("U6", "U", T("Which engineers can take my FSD to Increased Range grade 5?", {"plan_upgrade"}, _has("fsd", "frame", "range")))
```

In `bench_models.py` `prepare_db`, before `jw.replay_journal(conn, chosen)`:

```python
    try:
        import crafted_from_journal as _cfj
        _cfj.backfill(conn, jw.JOURNAL_DIR)
    except ImportError:
        pass                                    # the control copy predates the tracker
```

- [ ] **Step 2: Run the benchmark, new code and control**

Make the control copy (`main`, the code without this feature) in a temporary folder, `CONTROL`:

```bash
CONTROL="$(mktemp -d)" && git archive main | tar -x -C "$CONTROL" && cygpath -m "$CONTROL"
```

Run each (Ollama running, `bonsai-2:4b` pulled), giving the second the path the command above printed:

```bash
BENCH_CODE_DIR="C:/Users/bodro/OneDrive/Documents/Ellie AI" python .superpowers/bench/bench_v2.py --models bonsai-2:4b --trials 5 --cats D,P,U
BENCH_CODE_DIR="$(cygpath -m "$CONTROL")" python .superpowers/bench/bench_v2.py --models bonsai-2:4b --trials 5 --cats D,P
```

Expected: every U question passes at least 4 of 5 trials (the spec's bar is 2 of 3); D and P totals no more than 5 points below the control.

- [ ] **Step 3: Tune only if a bar is missed**

Change one description at a time in `ellie_chat.py`, rerun the affected ids with `--ids`, then the whole of D, P and U once at the end. Update the pinned strings in `tests/test_ellie_chat_unlock_tools.py` to match, and amend spec section 6.7 with what was learned. Record the final numbers in the commit message.

- [ ] **Step 4: Documentation**

In `README.md`: change "(the 11 tools)" to "(the 12 tools)"; add `next_engineer_unlocks` to the tools sentence after `get_engineer`; in step 3 change "but `get_engineer` has no data to read." to "but `get_engineer` has no data to read, and `next_engineer_unlocks` ranks without locations or requirements."

Append to `docs/blueprint-data.md`:

```markdown
## Engineer unlocks

`next_engineer_unlocks` counts **blueprint grades**: one blueprint at one grade on one kind of module, as
Coriolis lists engineers. It orders the engineers you have not unlocked greedily, so each one's figure is
what it adds beyond those listed above it. Blueprints you have crafted before come first. An engineer you
have unlocked counts at any rank.

`get_engineer` ticks two kinds of requirement from your journal: referrals ("1/3 progress to G4 with X")
and ranks. Everything else is quoted from your spreadsheet. Where the spreadsheet and the game disagree
about whether you have been invited, the game wins.

The journal watcher keeps this current. `python setup.py` fills the list of blueprints you have crafted
from your older journals.
```

- [ ] **Step 5: Real-data check**

Copy the live database to the scratchpad and bring the copy up to date (never write to the live one here):

```bash
python -c "
import shutil, sqlite3, journal_watcher as jw, crafted_from_journal as cfj, query_functions as qf
p = r'<scratchpad>/live-copy.db'
shutil.copyfile('elite-dangerous.db', p)
c = sqlite3.connect(p); c.row_factory = sqlite3.Row; jw.build_schema(c); cfj.backfill(c, jw.JOURNAL_DIR); jw.replay_journal(c, jw.find_latest_journal()); c.close()
qf.DB_PATH = p
print(qf.next_engineer_unlocks()['summary'])
print(qf.get_engineer('Bill Turner')['summary'])
print(qf.get_engineer('Marco Qwent')['summary'])
"
```

Compare with spec F4, F6 and F7. The commander may have unlocked more since 2026-11-05; explain any difference from the journal rather than assuming a bug.

- [ ] **Step 6: Mutation checks**

Show each guard can fail: make the one-line change, run the named test file, see it FAIL, then restore the file with `git checkout -- <file>` (commit any wording changes first).

| File | One-line change | Must fail |
|---|---|---|
| `engineer_unlocks.py` | `progress * of >= 100 * needed` → `True` | `tests/test_engineer_requirements.py` |
| `engineer_unlocks.py` | delete `remaining -= adds` | `tests/test_unlock_order.py` |
| `engineer_unlocks.py` | `> timedelta(days=STALE_AFTER_DAYS)` → `>= timedelta(days=STALE_AFTER_DAYS)` | `tests/test_engineer_requirements.py` |
| `engineer_unlocks.py` | `e["stage"] == "Invited"` → `False` | `tests/test_next_engineer_unlocks.py` |
| `journal_watcher.py` | delete `or event.get("ApplyExperimentalEffect")` | `tests/test_journal_watcher_engineers.py` |

Expected: each run FAILs; `git status` is clean afterwards.

- [ ] **Step 7: Final run and commit**

Run: `python -m pytest tests -q`
Expected: PASS.

```bash
git add README.md docs/ ellie_chat.py tests/
git commit -m "Document the unlock tracker; benchmark results"
```
