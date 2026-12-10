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
    ({"stage": "Unlocked", "rank": 3, "rank_progress": 52}, "You have unlocked Marco Qwent (rank 3, 52% to the next). Their grades above 3 may need more rank with them first."),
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
