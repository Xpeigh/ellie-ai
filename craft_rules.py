"""
The pure rules behind "what can I craft now?": which upgrades are a legal next step for a fitted module,
whether each one is ready, blocked or short, and who would be needed. No database here:
query_functions.py reads the tables and passes plain values in.
"""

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
    grade = grade or 0
    quality = 1.0 if quality is None else quality
    grades = offered.get(fitted, set())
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
