"""
Fill the list of blueprints you have ever crafted from YOUR OWN journals. journal_watcher.py keeps it
current, but it only reads your latest journal; this reads all of them. setup.py runs it every time, and
running it again is harmless.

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
