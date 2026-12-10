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
_STAGE_ORDER = {"Invited": 0, "Known": 1}          # anything else ("not met") comes after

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


def offer_sentence(name, by_grade=None, upgrades=None):
    """What an engineer offers, as a sentence: ship engineers highest grade first."""
    if by_grade:
        listed = "; ".join(f"{by_grade[grade]} up to grade {grade}" for grade in sorted(by_grade, reverse=True))
    else:
        listed = ", ".join(upgrades or [])
    return f"{name} offers: {listed}." if listed else ""


def standing_summary(name, station, system, status, requirements, note, offers=""):
    """The paragraph the model reads back: where the commander stands with one engineer. It carries
    what the engineer offers too, because only the summary is kept for follow-up questions."""
    stage, parts = status["stage"], []
    if stage == "Unlocked":
        rank, progress = status["rank"], status["rank_progress"]
        detail = ""
        if rank is not None:
            further = f", {progress}% to the next" if rank < 5 and progress is not None else ""
            detail = f" (rank {rank}{further})"
        parts.append(f"You have unlocked {name}{detail}.")
        if rank is not None and rank < 5:
            parts.append(f"Their grades above {rank} may need more rank with them first.")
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
    if offers:
        parts.append(offers)
    if note:
        parts.append(note)
    return " ".join(parts)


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
