"""What Ellie says after looking something up: the tool's own sentence, word for word.

The model still chooses what to look up. It used to retell the result too, and that is where most wrong
answers came from: of 13 wrong answers to 76 questions, 11 had the right one in the tool's sentence.

A few lookups get their text written here instead, from the same data, because the stored sentence
would not do on its own. When there is nothing fit to show, the model puts the result into words.
"""
import re
import sqlite3

import craft_rules as cr
import engineer_unlocks as eu
import query_functions as qf

# a question about how far the ship goes, as opposed to one about what is fitted to it
_ABOUT_RANGE = re.compile(r"\bju?mp|\bhow far\b|\brange of (my|the|this) ship\b", re.IGNORECASE)
_ABOUT_FITTINGS = re.compile(r"\b(drive|booster|fitted|engineer\w*|experimental|effects?|modules?|how many jumps)\b",
                             re.IGNORECASE)
_ASKS_WHO = re.compile(r"\bwho\b|\b(which|what) engineers?\b", re.IGNORECASE)
_ASKS_WHAT_IT_DOES = re.compile(r"\beffects?\b|\bwhat (does|do|will|would)\b.*\bdo\b", re.IGNORECASE)
_SLOT_ID = re.compile(r"\b(?:Slot\d+_Size\d+|(?:Tiny|Small|Medium|Large|Huge)(?:Mining)?Hardpoint\d+|Military\d+)\b")
_COUNT_WORDS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def _listed(names):
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def _blueprint(question, result):
    """The cost, and what the upgrade does."""
    effects = (result.get("effect") or "").splitlines()
    if effects:
        return f"{result['summary']} Effects: {', '.join(effects)}."
    if _ASKS_WHAT_IT_DOES.search(question):
        return f"{result['summary']} Ellie has no effect figures for this one."
    return result["summary"]


def _experimental_effect(question, result):
    """The cost, and what the effect does. The spreadsheet writes that as a list, one change to a line."""
    lines = [line.strip() for line in (result.get("description") or "").splitlines() if line.strip()]
    if len(lines) > 1:
        return f"{result['summary']} Effects: {', '.join(lines)}."
    return " ".join([result["summary"], *lines])


def _standing(engineer):
    """'Mel Brandon (known)', 'Didi Vatermann (unlocked, rank 3)'."""
    about = engineer.get("status")
    if about == "unlocked" and engineer.get("rank") is not None:
        about += f", rank {engineer['rank']}"
    return f"{engineer['name']} ({about})" if about else engineer["name"]


def _who_can(engineers):
    usable = [e["name"] for e in engineers if e["usable"]]
    others = [_standing(e) for e in engineers if not e["usable"]]
    said = [f"You can use {_listed(usable)} for it."] if usable else []
    if others:
        said.append(f"Not open to you yet: {_listed(others)}.")
    return " ".join(said)


def _plan(question, result):
    """The stored sentence names one engineer at most, and none when the upgrade is already done."""
    engineers = result.get("engineers")
    if engineers and (result.get("steps") == [] or _ASKS_WHO.search(question)):
        return f"{result['summary']} {_who_can(engineers)}"
    return result["summary"]


def _ranking(question, result):
    """The stored summary runs to some 200 words; this is who to unlock next, and who after."""
    if not result.get("engineers"):
        return result["summary"]
    first, *rest = result["engineers"]
    about = first["stage"]
    if first.get("station") and first.get("system"):
        about += f", at {first['station']} in {first['system']}"
    adds = first["adds"]
    said = f"Unlock {first['name']} next ({about}): that adds {adds['blueprint_grades']} blueprint grades you can't reach now"
    if adds.get("in_blueprints_you_craft"):                  # why it can come ahead of a bigger number
        said += f", {adds['in_blueprints_you_craft']} of them in blueprints you craft"
    said += "."
    if first.get("not_done") and first["stage"] != "Invited":        # the game's invitation wins over the sheet
        said += f" Still to do: {'; '.join(first['not_done'])}."
    if first.get("cannot_check"):
        said += f" Ellie can't check: {'; '.join(first['cannot_check'])}."
    if rest:
        then = ["{} ({} more)".format(e["name"], e["adds"]["blueprint_grades"]) for e in rest]
        said += f" After that: {_listed(then)}."
    if result.get("stale"):
        note = eu.freshness(result.get("as_of"))["note"]
        said += f" {note}" if note else ""
    return said


def _swap(question, result):
    """The stored sentence names modules, slots and stats by their internal codes, and says nothing when
    power could not be worked out."""
    added, removed, slot = result["added"]["symbol"], result["removed"]["item"], result["slot"]
    where = cr.slot_words(slot)
    where = f" in {where}" if where != slot else ""          # a core slot is named by its module already
    new = qf.module_words(added)
    if not new.endswith("s"):                                # "4D Sensors" takes no article
        new = f"{'an' if new.startswith(('8', '11')) else 'a'} {new}"
    if removed:
        coded, plain = f"swapping {removed} for {added} in {slot}", f"swapping your {qf.module_words(removed)} for {new}{where}"
    else:
        coded, plain = f"adding {added} in {slot}", f"adding {new}{where}"
    said = result["summary"].replace(coded, plain, 1)
    left_out = result.get("unmodeled_blueprint_effects")
    if left_out:
        said = said.replace(f"Not reflected in these numbers: {', '.join(left_out)}.",
                            "The blueprint's other stat changes are not in these numbers.")
    said = _SLOT_ID.sub(lambda found: cr.slot_words(found[0]), said)
    unknown = result.get("power_unknown_modules")
    if unknown and result.get("new_power_margin") is None:
        said += f" Power was not checked: Ellie has no power figure for {len(unknown)} of your modules."
    return said


def _ship(question, result):
    """The stored sentence only counts the internal slots; their sizes are what decides what fits."""
    slots = result.get("internal_slots") or {}
    if not slots.get("sizes"):
        return result["summary"]
    sizes = [f"{_COUNT_WORDS[n] if n < len(_COUNT_WORDS) else n} size {size}" for size, n in slots["sizes"].items()]
    said = f"{result['summary']} Internal slot sizes: {_listed(sizes)}"
    reserved = [f"{re.sub(r'(?<=[a-z])(?=[A-Z])', ' ', r['name'])} (size {r['class']})" for r in slots.get("reserved", [])]
    if reserved:
        said += f", plus {_listed(reserved)}"
    return said + "."


def _loadout(question, result):
    """Its sentence is only about jump range; everything else it holds goes to the model."""
    asks_range = _ABOUT_RANGE.search(question) and not _ABOUT_FITTINGS.search(question)
    return result["summary"] if asks_range else None


def _material_count(question, result):
    name = result["material_name"]
    return f"You have {result['count']} {name.title() if name.islower() else name}."


def _distance(question, result):
    return f"{result['to']} is {result['distance_ly']} light years from you in {result['from']}."


_WRITERS = {
    "get_blueprint": _blueprint,
    "get_experimental_effect": _experimental_effect,
    "plan_upgrade": _plan,
    "next_engineer_unlocks": _ranking,
    "simulate_module_swap": _swap,
    "get_current_loadout": _loadout,
    "get_ship_info": _ship,
}
# lookups with no summary of their own
_FROM_FIELDS = {"get_material_count": _material_count, "distance_to_system": _distance}


def _sentence(question, tool, result):
    if not isinstance(result, dict):
        return None
    if tool in _FROM_FIELDS:
        said = _FROM_FIELDS[tool](question, result) if result.get("found") else None
    elif not result.get("summary"):
        said = None
    else:
        try:
            said = _WRITERS.get(tool, lambda q, r: r["summary"])(question, result)
        except (KeyError, TypeError, sqlite3.Error):
            said = result["summary"]                 # plainer, but every figure in it is right
    return said[0].upper() + said[1:] if said else None


def _is_craft(tool, result, scope):
    return tool == "craft_options" and isinstance(result, dict) and result.get("scope") == scope


def _briefly(result):
    """An engineer without the long list of what they offer, for when several are shown together."""
    summary = result.get("summary")
    return {**result, "summary": summary.split(f" {result.get('name')} offers:")[0]} if summary else result


def answer(question, rounds):
    """What to show for one turn, or None to let the model word it. `rounds` has one list of
    (tool, result) for each reply in which the model looked something up.

    Whatever was asked has to be in what is shown, so a lookup with nothing to show is only left out
    when the model went back afterwards and the same lookup then found something."""
    looked = [(n, tool, result) for n, lookups in enumerate(rounds) for tool, result in lookups]
    engineers = [result for _, tool, result in looked if tool == "get_engineer" and isinstance(result, dict)]
    said = []
    for n, tool, result in looked:
        # the whole-ship overview was only the way to the one module looked up after it
        if _is_craft(tool, result, "ship") and any(m > n and _is_craft(t, r, "module") for m, t, r in looked):
            continue
        if tool == "get_engineer" and len(engineers) > 1 and isinstance(result, dict):
            result = _briefly(result)
        said.append((n, tool, _sentence(question, tool, result)))
    for n, tool, sentence in said:
        if sentence is None and not any(m > n and t == tool and s for m, t, s in said):
            return None
    shown = list(dict.fromkeys(s for _, _, s in said if s))
    if len(engineers) > 1 and shown:                          # the date was cut with each list: say it once
        stale = [e["your_status"]["as_of"] for e in engineers if e.get("your_status", {}).get("stale")]
        if stale:
            shown.append(eu.freshness(stale[0])["note"])
    return "\n\n".join(shown) or None
