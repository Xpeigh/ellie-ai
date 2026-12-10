"""Picks the module out of a reply that does nothing but name one.

After saying what can be crafted, Ellie asks which module to look at, and the reply is often just its
name. The small model skipped the lookup for such a reply more often than not and made an answer up,
so ellie_chat does that lookup in code.

Deliberately narrow: the reply has to be a module's name, optionally inside one of the ways of asking
listed here. Anything else ("how are my shields?", "can I get a shield booster?") is a different
question and stays with the model.
"""
import re

import query_functions as qf

# Said before the question itself; any number of them.
_OPENERS = (
    "ok", "okay", "yes", "yeah", "yep", "yea", "sure", "alright", "so", "um", "uh", "hmm", "oh", "hey", "hi",
    "ellie", "cool", "great", "nice", "well", "and", "then", "also", "now", "actually", "just", "next", "sorry",
    "thanks", "please",
)

# Ways of asking what can be done to a module; at most one.
_ASKING = (
    r"(?:what|how) about",
    r"tell me(?: (?:more )?about)?",
    r"(?:i )?(?:wanna|want to) (?:know|hear) (?:more )?about",
    r"i'd like to (?:know|hear) (?:more )?about",
    r"i (?:want|meant|choose|pick)",
    r"i'll (?:take|do|go with)",
    r"let(?:'s|s)? (?:look at|do|go with|start with|see|check(?: out)?)",
    r"(?:can|could) (?:we|you|i) (?:look at|check|see|upgrade|engineer|improve)",
    r"(?:show|give) me",
    r"check(?: out)?|look at|start with|go with|upgrade|engineer|improve|more about|about",
    r"what (?:can|could) (?:i|we) (?:do|craft|add|put|get|upgrade) (?:to|with|for|on)",
    r"(?:can|could) (?:i|we) do anything (?:to|with|for)",
    r"anything (?:(?:i|we) can do )?(?:to|with|for|on)",
    r"(?:what|which) (?:options|upgrades|experimental effects?)"
    r"(?: are (?:there|available)| can (?:i|we) (?:get|put|add))? (?:for|on|to)",
    r"what are (?:my|the) (?:options|upgrades) (?:for|on)",
    r"(?:the )?(?:options|upgrades|experimental effects?|info|information|details) (?:for|on|about)",
    r"is",                                      # only as "is my armour engineered?", checked below
)

# Said after the name; any number of them.
_AFTER = (
    "please", "pls", "plz", "thanks", "one", "then", "too", "instead", "first", "now", "ellie", "as well",
    "engineered", "module", "upgrade", "upgrades", "options", "experimental effects", "experimental effect",
    "experimental", "on my ship", "on this ship",
)

_NICKNAMES = {
    "distro": "power distributor", "power distro": "power distributor", "power dist": "power distributor",
    "shield gen": "shield generator", "engine": "thrusters",
    "heat sink": "heat sink launcher", "heatsink": "heat sink launcher",
}

_BEFORE_NAME = re.compile(rf"(?:(?:{'|'.join(_OPENERS)}) )*(?:(?:{'|'.join(_ASKING)}) )?(?:(?:the|my|your) )?")
_AFTER_NAME = re.compile(rf"(?: (?:{'|'.join(_AFTER)}))*")
_IS = re.compile(r"\bis (?:(?:the|my|your) )?$")
_MOST_WORDS = 20                 # no way of naming one module is longer; a pasted paragraph is not looked at


def module_asked_about(reply):
    """The module `reply` names, if it asks nothing else; otherwise None."""
    words = re.findall(r"[a-z0-9][a-z0-9'\-]*", reply.lower().replace("’", "'"))
    if len(words) > _MOST_WORDS:
        return None
    # longest name first: "module reinforcement package" ends in nothing that could be set aside
    for length in range(len(words), 0, -1):
        for start in range(len(words) - length + 1):
            before = "".join(word + " " for word in words[:start])
            after = "".join(" " + word for word in words[start + length:])
            if not (_BEFORE_NAME.fullmatch(before) and _AFTER_NAME.fullmatch(after)):
                continue
            if _IS.search(before) and not after.startswith(" engineered"):
                continue
            name = " ".join(words[start:start + length])
            name = _NICKNAMES.get(name, name)
            if qf.is_module_name(name):
                return name
    return None
