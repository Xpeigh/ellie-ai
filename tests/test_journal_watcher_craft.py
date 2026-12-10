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
