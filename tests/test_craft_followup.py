"""A reply that only names a module, right after Ellie talked about crafting, is looked up in code and
answered with the prepared summary, word for word. Left to itself the small model skipped the lookup
more often than not and made an answer up. A fake `chat` stands in for Ollama."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import ellie_chat as ec
import query_functions as qf

from test_craft_options import _today, ship  # noqa: F401  (fixtures: the fitted ship, a fixed date)
from test_ellie_chat_loop import FakeChat, answer, content_of, fresh_history, roles, tool_call


def _after(monkeypatch, *responses, question="What can I craft now?"):
    """A conversation whose only turn so far is `question`, answered by the fake model."""
    monkeypatch.setattr(ec, "chat", FakeChat(*responses))
    history = fresh_history()
    ec.ask_ellie(question, history)
    return history


def _after_the_overview(monkeypatch):
    return _after(monkeypatch, tool_call("craft_options"), answer("Which module do you want to hear about?"))


def _ask(monkeypatch, history, reply, *responses):
    """Ellie's answer, and the fake model so a test can see whether it was asked at all."""
    model = FakeChat(*responses)
    monkeypatch.setattr(ec, "chat", model)
    said, _ = ec.ask_ellie(reply, history)
    return said, model


@pytest.mark.parametrize("reply, module", [
    ("I wanna know about the armour", "armour"),
    ("the armour", "armour"),
    ("armour", "armour"),
    ("What can I do to my armour?", "armour"),
    ("Tell me about the armor", "armor"),
    ("thrusters", "thrusters"),
    ("I wanna know about the thrusters", "thrusters"),
    ("What can I do to my thrusters?", "thrusters"),
    ("power plant please", "power plant"),
    ("what about my power plant?", "power plant"),
    ("How about the power plant, Ellie?", "power plant"),
    ("Let's look at the power plant", "power plant"),
    ("Can I do anything with my power plant?", "power plant"),
    ("Is my armour engineered?", "armour"),
    ("and the thrusters?", "thrusters"),
    ("The Thrusters.", "thrusters"),
    ("ok, the armour one", "armour"),
    ("my drives", "drives"),
    ("Let’s do the armour", "armour"),            # the curly apostrophe a phone types
    ("just the armour", "armour"),
    ("actually the armour", "armour"),
    ("cool, what about the armour", "armour"),
    ("yep armour", "armour"),
    ("armour plz", "armour"),
    ("give me the armour", "armour"),
    ("i'll take the armour", "armour"),
    ("what about the armour instead?", "armour"),
    ("what are my options for the armour?", "armour"),
    ("let's start with the thrusters", "thrusters"),
    ("i meant the thrusters", "thrusters"),
    ("the thrusters on my ship", "thrusters"),
    ("can we look at the thrusters", "thrusters"),
    ("what can we do with the thrusters?", "thrusters"),
    ("what about the thrusters too?", "thrusters"),
    ("what upgrades are available for my thrusters?", "thrusters"),
    ("can i upgrade my thrusters?", "thrusters"),
    ("my engine", "thrusters"),
    ("lets do the power plant first", "power plant"),
    ("the experimental effect on my power plant", "power plant"),
    ("experimental effects for my power plant", "power plant"),
    ("what experimental effects can i put on my power plant?", "power plant"),
    ("what can i add to my power plant?", "power plant"),
])
def test_a_reply_that_names_a_module_is_answered_word_for_word(ship, monkeypatch, reply, module):
    history = _after_the_overview(monkeypatch)
    said, model = _ask(monkeypatch, history, reply)
    assert said == qf.craft_options(module)["summary"]
    assert model.calls == []


@pytest.mark.parametrize("reply", [
    "how much does lightweight armour cost?",
    "who can engineer my thrusters?",
    "what do I need for my thrusters?",
    "I don't want the armour",
    "not the armour",
    "can I sell my fuel tank?",
    "remove the engineering on my thrusters",
    "armour and thrusters",
    "the first one",
    "yes, tell me more",
    "how do I unlock Chloe Sedesi?",
    "what's my jump range?",
    "what can I craft?",
    "everything",
    "no",
    "I am",
    "hi",
    "???",
    # how a module is doing, not what can be crafted on it
    "how are my shields?",
    "how's my power plant",
    "are my shields up?",
    "shields up!",
    "is my armour ok?",
    "is my fuel tank full?",
    "what's on my cargo rack?",
    # buying, fitting, or what a thing is
    "can i get a shield booster?",
    "how do i get a docking computer",
    "could i put on a shield booster?",
    "put a cargo rack on",
    "what is a fuel scoop?",
    "what's my power plant?",
    "what's the fsd for?",
    "what are thrusters?",
    "what engineer for my frame shift drive?",
    # remarks that happen to mention one
    "thanks for the info on the thrusters",
    "i like my thrusters",
    "i know about the armour",
    "my armour is engineered now thanks",
    "no armour",
])
def test_any_other_reply_still_goes_to_the_model(ship, monkeypatch, reply):
    history = _after_the_overview(monkeypatch)
    said, model = _ask(monkeypatch, history, reply, answer("from the model"))
    assert said == "from the model"
    assert len(model.calls) == 1


def test_a_module_name_out_of_the_blue_goes_to_the_model(ship, monkeypatch):
    said, model = _ask(monkeypatch, fresh_history(), "armour", answer("from the model"))
    assert said == "from the model"


def test_once_something_else_has_been_looked_up_a_bare_name_goes_to_the_model(ship, monkeypatch):
    history = _after_the_overview(monkeypatch)
    _ask(monkeypatch, history, "what's my jump range?", tool_call("get_ship_info"), answer("40 light years"))
    said, _ = _ask(monkeypatch, history, "armour", answer("from the model"))
    assert said == "from the model"


def test_it_still_works_when_ellie_asks_which_module_again_without_looking_anything_up(ship, monkeypatch):
    history = _after_the_overview(monkeypatch)
    _ask(monkeypatch, history, "yes, tell me more", answer("Sure. Which module do you want to hear about?"))
    said, model = _ask(monkeypatch, history, "the armour")
    assert said == qf.craft_options("armour")["summary"] and model.calls == []


def test_a_name_that_answers_a_different_question_goes_to_the_model(ship, monkeypatch):
    history = _after_the_overview(monkeypatch)
    _ask(monkeypatch, history, "how much does grade 5 cost?", answer("Which module do you want the cost for?"))
    said, _ = _ask(monkeypatch, history, "thrusters", answer("from the model"))
    assert said == "from the model"


def test_one_module_after_another(ship, monkeypatch):
    history = _after_the_overview(monkeypatch)
    _ask(monkeypatch, history, "the armour")
    said, model = _ask(monkeypatch, history, "and the thrusters?")
    assert said == qf.craft_options("thrusters")["summary"] and model.calls == []


def test_it_also_follows_a_question_about_one_module(ship, monkeypatch):
    history = _after(monkeypatch, tool_call("craft_options", module_name="armour"), answer("Not engineered."),
                     question="What can I do to my armour?")
    said, model = _ask(monkeypatch, history, "what about my thrusters?")
    assert said == qf.craft_options("thrusters")["summary"] and model.calls == []


def test_a_module_that_is_not_fitted_is_said_so(ship, monkeypatch):
    history = _after_the_overview(monkeypatch)
    said, model = _ask(monkeypatch, history, "what about my pulse laser?")
    assert said == "Pulse laser: You don't have one fitted on this ship." and model.calls == []


def test_the_model_sees_the_lookup_and_the_answer_afterwards(ship, monkeypatch):
    history = _after_the_overview(monkeypatch)
    said, _ = _ask(monkeypatch, history, "the armour")
    assert roles(history[-4:]) == ["user", "assistant", "tool", "assistant"]
    assert history[-3]["tool_calls"] == [
        {"function": {"name": "craft_options", "arguments": {"module_name": "armour"}}}]
    assert history[-2] == {"role": "tool", "tool_name": "craft_options", "content": ec.STALE_PREFIX + said}
    assert content_of(history[-1]) == said
    _, model = _ask(monkeypatch, history, "who can do that?", answer("Selene Jean"))
    assert said in json.dumps(model.calls[0]["messages"], default=str)


def test_the_history_ollama_is_sent_is_one_it_accepts(ship, monkeypatch):
    """The hand-made lookup goes through the same message types the Ollama client validates."""
    from ollama import Message

    history = _after_the_overview(monkeypatch)
    _ask(monkeypatch, history, "the armour")
    for message in history[-4:]:
        Message.model_validate(message)


def test_every_name_ellie_calls_a_module_by_is_picked_out_of_a_reply(coriolis_db):
    conn = qf._connect()
    try:
        groups = [r[0] for r in conn.execute("SELECT grp FROM module_blueprints UNION SELECT grp FROM module_specials")]
        labels = [qf._craft_label(conn, grp) for grp in groups]
    finally:
        conn.close()
    lost = [(label, reply) for label in labels
            for reply in (label, f"what about my {label}?", f"I wanna know about the {label}s please")
            if ec.craft_followup.module_asked_about(reply) not in (label, label + "s")]
    assert lost == []


@pytest.mark.parametrize("reply, module", [
    ("distro", "power distributor"),
    ("my power distro", "power distributor"),
    ("what about my shield gen?", "shield generator"),
    ("the engine", "thrusters"),
    ("heat sink", "heat sink launcher"),
])
def test_what_players_call_a_module_for_short(coriolis_db, reply, module):
    assert ec.craft_followup.module_asked_about(reply) == module


def test_a_long_paste_is_left_to_the_model(coriolis_db):
    assert ec.craft_followup.module_asked_about("please " * 300 + "armour") is None


def test_a_broken_database_does_not_end_the_chat(ship, monkeypatch, tmp_path):
    history = _after_the_overview(monkeypatch)
    broken = tmp_path / "broken.db"
    broken.write_text("this is not a database " * 100)
    monkeypatch.setattr(qf, "DB_PATH", str(broken))
    said, _ = _ask(monkeypatch, history, "the armour", answer("from the model"))
    assert said == "from the model"

