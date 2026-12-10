"""
The pure rules behind "what can I craft now?": which upgrades are a legal next step for a fitted module,
whether each one is ready, blocked or short, who would be needed, and the sentences that say so. No
database here: query_functions.py reads the tables and passes plain values in.

A "unit" is one fitted module, or several identical ones:
  {"module": "thrusters", "slots": ["MainEngines"],
   "fitted": None, or {"upgrade", "grade", "effect", "recognised", "finished"},
   "upgrades": [{"upgrade", "grade", "kind", ...assess()}], "effects": [{"effect", ...assess()}],
   "switches": [{"upgrade", "grade", "kind", ...assess()}]}
"""
import re
from collections import Counter

NEXT_GRADE_QUALITY = 0.85          # every move up a grade in the commander's journal happened at 0.85 or more
NAMES_SHOWN = 3
OTHERS = ("other", "others")
MORE = ("more", "more")


def name_list(names, joiner="or", rest=OTHERS, limit=NAMES_SHOWN):
    """'A', 'A or B', 'A, B or C', and past `limit` names 'A, B, C or 2 others'."""
    shown, hidden = list(names[:limit]), len(names) - limit
    if hidden > 0:
        shown.append(f"{hidden} {rest[0] if hidden == 1 else rest[1]}")
    if len(shown) < 2:
        return "".join(shown)
    return ", ".join(shown[:-1]) + f" {joiner} {shown[-1]}"


def graded_candidates(fitted, grade, quality, offered):
    """The legal next steps for one module, as (blueprint, grade, kind). `fitted` is the blueprint it
    carries (None when unengineered); `offered` is {blueprint: the grades some engineer offers on this
    kind of module}. kind: 'new' (unengineered), 'next' (up a grade), 'finish' (more rolls on the same
    grade) or 'switch' (another blueprint, from grade 1). The caller drops 'finish' when 'next' is ready."""
    starts = sorted(name for name, grades in offered.items() if 1 in grades)
    if not fitted:
        return [(name, 1, "new") for name in starts]
    quality = 1.0 if quality is None else quality
    # without a recorded grade there is no telling what comes next, so only switches are offered
    grades = offered.get(fitted, set()) if grade else set()
    grade = grade or 0
    found = []
    if quality >= NEXT_GRADE_QUALITY and grade + 1 in grades:
        found.append((fitted, grade + 1, "next"))
    if quality < 1 and grade in grades:
        found.append((fitted, grade, "finish"))
    return found + [(name, 1, "switch") for name in starts if name != fitted]


def who_is_needed(offers, grade):
    """What has to happen before anyone can apply this grade, as words that follow 'until'; None when an
    engineer can already do it, or when nobody offers it. `offers` are
    {"name", "status", "rank", "usable"} for the engineers who offer it. At most three are named."""
    if not offers or any(o["usable"] for o in offers):
        return None
    unlocked = [o for o in offers if o["status"] == "unlocked"]
    low = [o["name"] for o in unlocked if o["rank"] is not None]
    unread = [o["name"] for o in unlocked if o["rank"] is None]
    locked = [o["name"] for o in offers if o["status"] != "unlocked"]
    clauses, room, left_over = [], NAMES_SHOWN, 0
    for kind, names in (("low", low), ("unread", unread), ("locked", locked)):
        if not names:
            continue
        if not room:
            left_over += len(names)
            continue
        listed = name_list(names, limit=room)
        room -= min(room, len(names))
        if kind == "low":
            clauses.append(f"you rank {listed} up to rank {grade}")
        elif kind == "unread":
            clauses.append(f"the journal has shown {listed}'s rank" if len(names) == 1
                           else f"the journal has shown the rank of {listed}")
        else:
            clauses.append(f"you unlock {listed}")
    if left_over:
        clauses.append("1 other engineer is ready for it" if left_over == 1
                       else f"one of {left_over} other engineers is ready for it")
    return ", or ".join(clauses)


def assess(cost, held, offers, grade):
    """Where one roll stands, from its cost {material: quantity}, what is held {material: count} and the
    engineers who offer it. None when no cost is recorded. 'ready' needs the materials for one roll AND
    an engineer who can; without the materials it is 'short', otherwise 'blocked'."""
    cost = {name: quantity for name, quantity in cost.items() if quantity > 0}
    if not cost:
        return None
    rolls = min(held.get(name, 0) // quantity for name, quantity in cost.items())
    engineers = [o["name"] for o in offers if o["usable"]]
    status = "short" if rolls == 0 else ("ready" if engineers else "blocked")
    lacking = {name: quantity - held.get(name, 0) for name, quantity in cost.items() if held.get(name, 0) < quantity}
    return {"status": status, "rolls": rolls, "engineers": engineers, "offers": offers,
            "needs": who_is_needed(offers, grade), "lacking": lacking}


# ---------------------------------------------------------------------------
# Naming and ordering
# ---------------------------------------------------------------------------

LIST_CAP = 6                       # entries per list in a result: the model has to read all of it
CORE_SLOTS = ("armour", "powerplant", "mainengines", "frameshiftdrive", "lifesupport", "powerdistributor",
              "radar", "fueltank")


def slot_order(slot):
    """Sort key: core slots, then weapons, then optional slots, then utility mounts."""
    name = slot.lower()
    if name in CORE_SLOTS:
        return 0, CORE_SLOTS.index(name)
    number = re.search(r"\d+", name)
    place = int(number[0]) if number else 0
    if "hardpoint" in name:
        return (3 if name.startswith("tiny") else 1), place
    return 2, place


def slot_words(slot):
    """'medium hardpoint 5', 'utility mount 1', 'slot 6', 'military slot 1'; a core slot is returned
    as it is."""
    found = re.match(r"(?i)(tiny|small|medium|large|huge)(?:mining)?hardpoint0*(\d+)", slot)
    if found:
        size = found[1].lower()
        return f"utility mount {found[2]}" if size == "tiny" else f"{size} hardpoint {found[2]}"
    found = re.match(r"(?i)(slot|military)0*(\d+)", slot)
    if not found:
        return slot
    return f"{'slot' if found[1].lower() == 'slot' else 'military slot'} {found[2]}"


def _slots_words(slots):
    """'medium hardpoint 5', 'medium hardpoints 1 and 2', or 'military slot 1 and slot 4' when they
    are not of one kind."""
    words = [slot_words(s) for s in sorted(slots, key=lambda s: (slot_order(s), s))]
    parts = [w.rsplit(" ", 1) for w in words]
    if len(words) > 1 and all(len(p) == 2 for p in parts) and len({p[0] for p in parts}) == 1:
        return f"{parts[0][0]}s {_join([p[1] for p in parts], 'and')}"
    return _join(words, "and")


def _prepared(units):
    """The units in slot order, each with the words it is called by. No two share a name: a single
    module is told apart by its slot when the ship has others of its kind, and identical ones by
    their slots when another set of the same size has them too."""
    ordered = sorted(units, key=lambda u: min(slot_order(s) for s in u["slots"]))
    kinds = Counter(u["module"] for u in ordered)
    plain = []
    for u in ordered:
        label, count = u["module"], len(u["slots"])
        plain.append(f"{count} {label if label.endswith('s') else label + 's'}" if count > 1 else label)
    taken = Counter(plain)
    named = []
    for u, name in zip(ordered, plain):
        if (taken[name] > 1) if len(u["slots"]) > 1 else (kinds[u["module"]] > 1):
            name = f"{name} in {_slots_words(u['slots'])}"
        named.append({**u, "name": name})
    return named


def _modules(units):
    """How many fitted modules these units stand for."""
    return sum(len(u["slots"]) for u in units)


def _s(count):
    return "" if count == 1 else "s"


def _join(words, joiner="or"):
    return name_list(words, joiner, limit=len(words))


def _amounts(lacking):
    return _join([f"{quantity} {name}" for name, quantity in lacking.items()], "and")


def _rolls(count):
    return f"{count} roll{_s(count)}"


def _with_status(items, status):
    return [i for i in items if i["status"] == status]


def _needs_of_new(blocked):
    """Who is needed to engineer an unengineered module: the engineers of every blocked grade 1, once each."""
    offers = {o["name"]: o for item in blocked for o in item["offers"]}
    return who_is_needed([offers[name] for name in sorted(offers)], 1)


def _also_waits(needs):
    return f", and it also has to wait until {needs}" if needs else ""


# ---------------------------------------------------------------------------
# The compact lists in a result
# ---------------------------------------------------------------------------

def _listing(units):
    """{"ready", "effects", "blocked", "short"}, one entry per module in each. "effects" holds the ready
    ones; a blocked or short effect sits with the upgrades."""
    ready, effects, blocked, short = [], [], [], []

    def lacking(item):
        entry = {"lacking": _amounts(item["lacking"])}
        if item["needs"]:
            entry["needs"] = item["needs"]
        return entry

    for u in units:
        name = u["name"]
        if u["fitted"]:
            for item in u["upgrades"]:
                entry = {"module": name, "what": item["upgrade"], "grade": item["grade"]}
                if item["status"] == "ready":
                    ready.append({**entry, "rolls": item["rolls"], "engineers": name_list(item["engineers"])})
                elif item["status"] == "blocked":
                    blocked.append({**entry, "needs": item["needs"]})
                else:
                    short.append({**entry, **lacking(item)})
        elif u["upgrades"]:
            can, waiting = _with_status(u["upgrades"], "ready"), _with_status(u["upgrades"], "blocked")
            if can:
                engineers = sorted({e for item in can for e in item["engineers"]})
                ready.append({"module": name, "grade": 1, "options": len(can), "engineers": name_list(engineers),
                              "what": ", ".join(f"{i['upgrade']} ({_rolls(i['rolls'])})" for i in can)})
            elif waiting:
                blocked.append({"module": name, "grade": 1, "what": ", ".join(i["upgrade"] for i in waiting),
                                "needs": _needs_of_new(waiting)})
            else:
                first = u["upgrades"][0]
                short.append({"module": name, "what": first["upgrade"], "grade": 1, **lacking(first)})
        if u["effects"]:
            can, waiting = _with_status(u["effects"], "ready"), _with_status(u["effects"], "blocked")
            if can:
                effects.append({"module": name, "options": len(can), "what": ", ".join(e["effect"] for e in can),
                                "engineers": name_list(can[0]["engineers"])})
            elif waiting:
                blocked.append({"module": name, "what": "experimental effect", "needs": waiting[0]["needs"]})
            else:
                first = u["effects"][0]
                short.append({"module": name, "what": f"experimental effect {first['effect']}", **lacking(first)})

    result = {}
    for key, entries in (("ready", ready), ("effects", effects), ("blocked", blocked), ("short", short)):
        result[key] = entries[:LIST_CAP]
        if len(entries) > LIST_CAP:
            result[f"{key}_not_listed"] = len(entries) - LIST_CAP
    return result


# ---------------------------------------------------------------------------
# The whole ship
# ---------------------------------------------------------------------------

def _now_sentence(units):
    """(sentence, how many modules it leaves unnamed): next grades first, then unengineered, then effects."""
    graded, new, effects = [], [], []
    for u in units:
        can = _with_status(u["upgrades"], "ready")
        if can:
            (graded if u["fitted"] else new).append((u, can))
        if _with_status(u["effects"], "ready"):
            effects.append((u, None))
    entries = graded + new + effects
    if not entries:
        return "Nothing new to craft right now.", 0
    shown, mentioned = [], {}
    for u, _ in entries:
        mentioned[u["name"]] = u
        if u["name"] not in shown and len(shown) < NAMES_SHOWN:
            shown.append(u["name"])
    phrases, for_effects = [], []
    for u, can in entries:
        if u["name"] not in shown:
            continue
        if can is None:
            for_effects.append(u["name"])
        elif not u["fitted"]:
            phrases.append(f"engineer your {u['name']} ({len(can)} grade 1 upgrade{_s(len(can))})")
        elif can[0]["kind"] == "next":
            phrases.append(f"take your {u['name']} to grade {can[0]['grade']}")
        else:
            phrases.append(f"finish grade {can[0]['grade']} on your {u['name']}")
    if for_effects:
        phrases.append(f"add an experimental effect to your {_join(for_effects)}")
    hidden = _modules([u for name, u in mentioned.items() if name not in shown])
    more = f", and {hidden} more" if hidden else ""
    return f"You can {_join(phrases)}{more}.", hidden


def _held_up(units, status):
    """(unit, what, item) for the first thing on each unit with this status, upgrades of engineered modules
    first, then unengineered modules, then effects."""
    graded, new, effects, seen = [], [], [], set()
    for u in units:
        found = _with_status(u["upgrades"], status)
        if found and u["fitted"]:
            graded.append((u, found[0]["kind"], found[0]))
        elif found and not _with_status(u["upgrades"], "ready") and (status == "blocked" or not _with_status(u["upgrades"], "blocked")):
            new.append((u, "new", {**found[0], "needs": _needs_of_new(found) if status == "blocked" else found[0]["needs"]}))
    for u in units:
        found = _with_status(u["effects"], status)
        if found and not _with_status(u["effects"], "ready"):
            effects.append((u, "effect", found[0]))
    ordered = []
    for entry in graded + new + effects:
        if entry[0]["name"] not in seen:
            seen.add(entry[0]["name"])
            ordered.append(entry)
    return ordered


def _blocked_sentence(units):
    """(sentence or None, how many other modules wait for an engineer). With nothing blocked, it says
    what is short instead."""
    blocked = _held_up(units, "blocked")
    if blocked:
        u, what, item = blocked[0]
        cannot = {"next": f"go to grade {item.get('grade')}", "finish": f"finish grade {item.get('grade')}",
                  "new": "be engineered", "effect": "take an experimental effect"}[what]
        others = _modules([entry[0] for entry in blocked[1:]])
        too = f", and {others} other module{_s(others)} need{'s' if others == 1 else ''} an engineer too" if others else ""
        return f"Your {u['name']} can't {cannot} until {item['needs']}{too}.", others
    short = _held_up(units, "short")
    if not short:
        return None, 0
    u, what, item = short[0]
    missing = _amounts(item["lacking"])
    if what == "effect":
        text = f"For an experimental effect on your {u['name']} you are short {missing}"
    elif what == "new":
        text = f"For your {u['name']} you are short {missing} ({item['upgrade']}, grade 1)"
    else:
        text = f"For your {u['name']} you are short {missing} (grade {item['grade']})"
    return f"{text}{_also_waits(item['needs'])}.", 0


def ship_report(units):
    """The overview of the fitted ship: the lists, and a summary of at most three sentences that ends
    by asking which module to look at."""
    units = _prepared(units)
    now, hidden = _now_sentence(units)
    waiting, others = _blocked_sentence(units)
    switching = _modules([u for u in units if _with_status(u["switches"], "ready")])
    if switching:
        ask = f"{switching} module{_s(switching)} could switch to a different upgrade; which module do you want to hear about?"
    else:
        ask = "Which module do you want to hear about?"
    report = {**_listing(units), "switch_modules": switching}
    if hidden:
        report["more_modules"] = hidden
    if others:
        report["other_waiting_modules"] = others
    report["summary"] = " ".join(s for s in (now, waiting, ask) if s)
    return report


# ---------------------------------------------------------------------------
# One module
# ---------------------------------------------------------------------------

def _new_words(u, report):
    can = _with_status(u["upgrades"], "ready")
    if can:
        if len(can) > NAMES_SHOWN:
            report["more_upgrades"] = len(can) - NAMES_SHOWN
        if len({tuple(i["engineers"]) for i in can}) == 1:
            options = [f"{i['upgrade']} ({_rolls(i['rolls'])})" for i in can]
            return f"you can start {name_list(options, 'or', MORE)} at grade 1 with {name_list(can[0]['engineers'])}"
        options = [f"{i['upgrade']} ({_rolls(i['rolls'])} with {name_list(i['engineers'])})" for i in can]
        return f"you can start {name_list(options, 'or', MORE)} at grade 1"
    waiting = _with_status(u["upgrades"], "blocked")
    if waiting:
        if len(waiting) > NAMES_SHOWN:
            report["more_upgrades"] = len(waiting) - NAMES_SHOWN
        names = name_list([i["upgrade"] for i in waiting], "or", MORE)
        return f"starting {names} has to wait until {_needs_of_new(waiting)}"
    if u["upgrades"]:
        first = u["upgrades"][0]
        return f"you are short {_amounts(first['lacking'])} for {first['upgrade']}{_also_waits(first['needs'])}"
    return "Ellie has no cost recorded for its upgrades"


def _step_words(item):
    """What stands between the commander and one upgrade that is not ready."""
    grade, finishing = item["grade"], item["kind"] == "finish"
    if item["status"] == "blocked":
        return f"{'finishing ' if finishing else ''}grade {grade} has to wait until {item['needs']}"
    start = f"to finish grade {grade}" if finishing else f"for grade {grade}"
    return f"{start} you are short {_amounts(item['lacking'])}{_also_waits(item['needs'])}"


def _can_words(item, u):
    them = "them" if len(u["slots"]) > 1 else "it"
    action = f"finish grade {item['grade']}" if item["kind"] == "finish" else f"take {them} to grade {item['grade']}"
    return f"you can {action} now with {name_list(item['engineers'])} (materials for {_rolls(item['rolls'])})"


def _carries(fitted):
    if not fitted:
        return "not engineered"
    effect = f" with {fitted['effect']}" if fitted["effect"] else ""
    if not fitted["grade"]:
        return f"{fitted['upgrade']}{effect}, grade not recorded"
    return f"{fitted['upgrade']} grade {fitted['grade']}{effect}"


def _step_sentence(u, report):
    """What the module carries now, and its next upgrade."""
    head, fitted = f"Your {u['name']}: ", u["fitted"]
    if not fitted:
        return f"{head}not engineered yet, and {_new_words(u, report)}."
    head += _carries(fitted)
    if not fitted["recognised"]:
        return f"{head}, which Ellie has no upgrade data for."
    whose = "their" if len(u["slots"]) > 1 else "its"
    if not fitted["grade"]:
        return f"{head}, so Ellie can't say what {whose} next step is."
    if not u["upgrades"]:
        done = ", which is fully upgraded" if fitted["finished"] else f", and Ellie has no cost recorded for {whose} next step"
        return f"{head}{done}."
    first = u["upgrades"][0]                                      # the next grade, or else finishing this one
    if first["status"] == "ready":
        return f"{head}, and {_can_words(first, u)}."
    finish = next((i for i in u["upgrades"][1:] if i["status"] == "ready"), None)
    if finish is None:
        return f"{head}, and {_step_words(first)}."
    if first["status"] == "blocked":
        later = f"grade {first['grade']} waits until {first['needs']}"
    else:
        later = _step_words(first)
    return f"{head}, and {_can_words(finish, u)}; {later}."


def _effect_sentence(u, report):
    if not u["effects"]:
        return None
    can = _with_status(u["effects"], "ready")
    if can:
        if len(can) > NAMES_SHOWN:
            report["more_effects"] = len(can) - NAMES_SHOWN
        return (f"You could add {name_list([e['effect'] for e in can], 'or', MORE)}; "
                f"{name_list(can[0]['engineers'])} should be able to apply it at their base.")
    waiting = _with_status(u["effects"], "blocked")
    if waiting:
        whose = "Their" if len(u["slots"]) > 1 else "Its"
        return f"{whose} experimental effects have to wait until {waiting[0]['needs']}."
    first = u["effects"][0]
    return (f"For an experimental effect you are short {_amounts(first['lacking'])} ({first['effect']})"
            f"{_also_waits(first['needs'])}.")


def _switch_sentence(u, report):
    names = [i["upgrade"] for i in _with_status(u["switches"], "ready")]
    if not names:
        return None
    if len(names) > NAMES_SHOWN:
        report["more_switches"] = len(names) - NAMES_SHOWN
    return f"You could also switch to {name_list(names, 'or', MORE)}, starting again at grade 1."


def _one_of_several(u, report):
    """The one sentence a module gets when several are described. A ready experimental effect has to
    be in it, or a fully upgraded module sounds like there is nothing left to do."""
    sentence = _step_sentence(u, report)
    can = _with_status(u["effects"], "ready")
    if can:
        sentence = f"{sentence[:-1]}; you could also add an experimental effect, such as {can[0]['effect']}."
    return sentence


def _which_to_describe(units):
    """At most three of them, in slot order. Past three, any with something to craft now are picked
    first, so that none of those hides behind "and N more"."""
    can_now = [u for u in units if _with_status(u["upgrades"], "ready") or _with_status(u["effects"], "ready")]
    picked = (can_now + [u for u in units if u not in can_now])[:NAMES_SHOWN]
    return [u for u in units if u in picked]


def module_report(units):
    """The detail for the module asked about. One unit gets up to three sentences (upgrade, effects,
    switches); several units in different states get one sentence each, at most three."""
    units = _prepared(units)
    report = _listing(units)
    report["module"] = " and ".join(dict.fromkeys(u["module"] for u in units))
    report["fitted"] = [{"module": u["name"], "carries": _carries(u["fitted"])} for u in units][:LIST_CAP]
    switches = [(u, _with_status(u["switches"], "ready")) for u in units]
    report["switches"] = [{"module": u["name"], "options": len(can), "what": ", ".join(i["upgrade"] for i in can),
                           "grade": 1} for u, can in switches if can][:LIST_CAP]
    report["switch_modules"] = _modules([u for u, can in switches if can])
    if len(units) == 1:
        said = [_step_sentence(units[0], report), _effect_sentence(units[0], report), _switch_sentence(units[0], report)]
    else:
        shown = _which_to_describe(units)
        said = [_one_of_several(u, report) for u in shown]
        left = _modules([u for u in units if u not in shown])
        if left:
            report["more_modules"] = left
            said[-1] = f"{said[-1][:-1]}; and {left} more."
    report["summary"] = " ".join(s for s in said if s)
    return report
