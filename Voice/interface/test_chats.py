"""Tests for the two chats: the private chat may only ask, the group chat says who spoke, undo takes back the
speaker's own change, a map reset ends undo, and a made layer goes on the map.

    python -m pytest Voice/interface
"""

import pytest

import conversation
from chatkit import ANSWER, PLAN_ANSWER, UNDO, YES, Fake, hide

HIDE_BATHYMETRY = hide(["Bathymetry"])
HIDE_CABLES = hide(["Cables"])
PLAN = {"action": "plan", "layers": {"wrecks": "Bathymetry"},
        "steps": [{"op": "heatmap", "of": "wrecks", "distance": 5000, "as": "heat"}, {"op": "peaks", "of": "heat"}]}
COLOUR = {"action": "answer", "operations": [{"action": "colour", "layers": ["Cables"], "colour": "red"}],
          "layers": [], "reply": "Done."}
SESSION = {"host": "", "table": [{"id": 4, "name": "Cables", "types": [{"name": "Power", "colour": "#000000"}]}]}


@pytest.mark.parametrize("step, reply", [
    (HIDE_BATHYMETRY, conversation.PRIVATE_NO_MAP),
    (COLOUR, conversation.PRIVATE_NO_MAP),
    ({"action": "download", "id": "E4", "reply": "Downloaded."}, conversation.PRIVATE_REPLIES["download"]),
    (PLAN, conversation.PRIVATE_REPLIES["plan"]),
])
def test_the_private_chat_never_changes_the_map(say, found, step, reply):
    fake = Fake([step])
    result = say(fake, "download and make a heatmap and hide bathymetry", found, mode="private", session=SESSION)

    assert result["operations"] == []
    assert result["downloads"] == []
    assert result["measures"] == []
    assert result["reply"] == reply
    assert len(fake.messages) == 1
    assert fake.downloads == []
    assert fake.plans == []
    assert fake.uploads == []


def test_the_group_chat_changes_the_map_and_says_who_spoke(say):
    fake = Fake([HIDE_BATHYMETRY])
    result = say(fake, "hide bathymetry", speaker="Anna")

    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]
    assert result["speaker"] == "Anna"
    assert "Anna said: hide bathymetry" in fake.messages[0]
    assert "This is the group chat" in fake.messages[0]


def test_a_layer_not_on_the_map_is_not_claimed_as_done(say):
    show = {"action": "answer", "operations": [{"action": "show", "layers": ["Heatmap (computed)"]}], "layers": [],
            "reply": "I have turned on the heatmap for you."}
    result = say(Fake([show]), "turn on the heatmap", speaker="Anna")

    assert result["operations"] == []
    assert result["reply"] == conversation.NOT_ON_MAP_REPLY
    assert "not on the map" in result["problems"][-1]


def test_making_a_layer_puts_each_geometry_on_the_map(say):
    answer = dict(PLAN_ANSWER)
    answer["more_layers"] = [{"name": "Peaks (lines) (computed)", "short": "Peaks (lines) (computed)",
                              "tags": ["Line"], "types": [], "data": [{"points": [[0, 0], [1, 1]], "types": [0]}]}]
    fake = Fake([PLAN, ANSWER], plan_answer=answer)
    result = say(fake, "make a heatmap of bathymetry and its peaks", speaker="Anna", session=SESSION)

    assert fake.plans[0]["layers"] == {"wrecks": {"map_name": "Bathymetry"}}
    assert fake.plans[0]["steps"] == PLAN["steps"]
    made = result["measures"][0]
    assert made["ok"] is True
    assert made["value"] == 3
    assert made["plan_ops"] == ["heatmap", "peaks"]
    uploaded = []
    for upload in fake.uploads:
        uploaded.append(upload["params"]["name"])
    assert uploaded == [PLAN_ANSWER["layer"]["name"], "Peaks (lines) (computed)"]
    assert fake.uploads[0]["params"]["short"] == PLAN_ANSWER["layer"]["short"]
    assert fake.uploads[0]["body"]["features"][0]["geometry"] == {"type": "Point", "coordinates": [1, 2]}
    assert PLAN_ANSWER["layer"]["short"] in result["state"]["changes"][-1]["added"]
    assert "Your plan made a new layer" in fake.messages[1]


def test_a_refused_plan_puts_nothing_on_the_map(say):
    fake = Fake([PLAN, ANSWER], plan_status=422)
    result = say(fake, "make a heatmap of bathymetry", speaker="Anna", session=SESSION)

    assert result["measures"][0]["ok"] is False
    assert result["measures"][0]["line"].startswith("Not made.")
    assert fake.uploads == []


def test_undo_takes_back_the_speakers_own_change(say):
    first = say(Fake([HIDE_BATHYMETRY]), "hide bathymetry", speaker="Anna")
    second = say(Fake([HIDE_CABLES]), "hide the cables", first["state"], speaker="Ben")

    own = say(Fake([UNDO]), "undo that", second["state"], speaker="Anna")
    assert own["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert "your change from turn 1" in own["reply"]

    other = say(Fake([UNDO]), "undo that", own["state"], speaker="Carl")
    assert other["operations"] == [{"action": "show", "layers": ["Cables"]}]
    assert "Ben's change from turn 2" in other["reply"]


@pytest.mark.parametrize("turns", [
    [(HIDE_BATHYMETRY, "hide bathymetry"), (ANSWER, "how big is it"),
     ({"action": "undo", "turn": 2, "reply": ""}, "undo that")],
    [(HIDE_BATHYMETRY, "hide bathymetry"), (HIDE_CABLES, "hide the cables"),
     ({"action": "undo", "turn": 2, "reply": ""}, "undo that"), ({"action": "undo", "turn": 3, "reply": ""}, "undo that")],
])
def test_undo_naming_a_turn_without_a_change_takes_back_the_latest(say, turns):
    state = {}
    for step, sentence in turns:
        result = say(Fake([step]), sentence, state, shown=["Bathymetry", "Cables"], speaker="Anna")
        state = result["state"]

    assert result["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert "turn 1" in result["reply"]
    assert "changed nothing" not in result["reply"]


def test_only_the_asker_can_say_yes(say):
    asked = say(Fake([hide(["Bathymetry"], confirm=True)]), "hide bathymetry", speaker="Anna")
    assert asked["kind"] == "confirm"

    other = say(Fake([YES]), "yes", asked["state"], speaker="Ben")
    assert other["operations"] == []
    assert "Only Anna" in other["reply"]

    own = say(Fake([YES]), "yes", other["state"], speaker="Anna")
    assert own["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]


def test_a_map_reset_is_a_turn_and_ends_undo(say):
    first = say(Fake([HIDE_BATHYMETRY]), "hide bathymetry", speaker="Anna")
    done = conversation.map_reset(first["state"], "Ben")

    assert done["response"]["kind"] == "map_reset"
    assert done["response"]["turn"] == 2
    assert "Ben" in done["response"]["reply"]
    assert done["state"]["changes"] == []
    assert "can no longer be undone" in done["state"]["history"][-1]["text"]


def test_a_broken_reply_is_asked_again_with_what_was_wrong(say):
    broken = '{"action": "measure", "op": "count_in", "of": "Bathymetry", "with": "Cables"}'
    fake = Fake([broken, HIDE_BATHYMETRY])
    result = say(fake, "hide bathymetry", speaker="Anna")

    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]
    assert "of, op, with" in fake.messages[1]


def test_looking_up_fields_or_a_description_is_not_a_measure():
    notes = {"measures": [{"op": "describe"}, {"op": "fields"}, {"op": "fields"}, {"op": "area"}, {"op": "overlap"}]}
    assert conversation.counted_measures(notes) == 2


def test_history_keeps_the_newest_entries_that_fit():
    short = [{"who": "auggis", "text": "hello"}, {"who": "model", "text": "{}"}]
    assert conversation.history_lines(short) == "AugGIS: hello\nYou: {}"

    history = []
    for number in range(400):
        history.append({"who": "auggis", "text": "Turn " + str(number) + " " + "x" * 200})
    text = conversation.history_lines(history)
    assert len(text.encode("utf-8")) <= conversation.MAX_HISTORY_BYTES + 200
    assert text.startswith(conversation.HISTORY_CUT)
    assert "Turn 399 " in text
    assert "Turn 0 " not in text
