"""Tests for changing the colour a layer's type shows: the check of a colour operation, its undo, and what the
model is told about the types on the map.

    python -m pytest Voice/interface

A fake (httpx.MockTransport) answers for the language model, so these run without the containers.
"""

import asyncio
import json
from pathlib import Path

import httpx

import checks
import conversation

HERE = Path(__file__).parent
REAL_CLIENT = httpx.AsyncClient

MAP = ["Wind Farms", "Cables"]
TYPES = {"Wind Farms": ["Planned", "Built"], "Cables": ["Power"]}
TABLE = [
    {"id": 3, "name": "Wind Farms", "types": [{"name": "Planned", "colour": "#85E2EC33"},
                                               {"name": "Built", "colour": "#2B7DA0FF"}]},
    {"id": 4, "name": "Cables", "types": [{"name": "Power", "colour": "#000000"}]},
]


class FakeModel:
    """Answers for the BUas language model from a script of replies, and records what it was sent."""

    def __init__(self, replies: list[dict]):
        self.replies = list(replies)
        self.messages: list[str] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/init_assistant"):
            return httpx.Response(200, json={"chat_key": "k"})
        body = json.loads(request.content)
        self.messages.append(body["message"])
        return httpx.Response(200, text=json.dumps(self.replies.pop(0)))


def say(monkeypatch, fake: FakeModel, sentence: str, state: dict, table: list[dict], mode: str = "group") -> dict:
    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    session = {"host": "", "table": table}
    return asyncio.run(conversation.turn(sentence, MAP, state, None, "", MAP, mode, "Anna", session))


def colour_answer(operations: list[dict]) -> dict:
    return {"action": "answer", "operations": operations, "layers": [], "reply": "Done."}


def test_a_colour_operation_names_the_types_and_the_colour_code():
    raw = [{"action": "colour", "layers": ["wind farms"], "types": ["planned"], "colour": "Red"}]
    assert checks.valid_operations(raw, MAP, TYPES) == [
        {"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"], "colour": "#FF0400", "name": "red"}]


def test_a_colour_operation_with_no_types_colours_every_type():
    raw = [{"action": "colour", "layers": ["Wind Farms"], "colour": "blue"}]
    operations = checks.valid_operations(raw, MAP, TYPES)
    assert operations[0]["types"] == ["Planned", "Built"]


def test_a_colour_operation_on_two_layers_becomes_one_per_layer():
    raw = [{"action": "colour", "layers": ["Wind Farms", "Cables"], "types": [], "colour": "grey"}]
    operations = checks.valid_operations(raw, MAP, TYPES)
    assert [operation["layers"] for operation in operations] == [["Wind Farms"], ["Cables"]]
    assert operations[1]["types"] == ["Power"]


def test_another_word_for_a_listed_colour_is_that_colour():
    raw = [{"action": "colour", "layers": ["Cables"], "colour": "pink"}]
    assert checks.valid_operations(raw, MAP, TYPES)[0]["name"] == "magenta"


def test_a_colour_operation_with_an_unknown_colour_or_type_is_dropped():
    raw = [{"action": "colour", "layers": ["Cables"], "colour": "sunset"},
           {"action": "colour", "layers": ["Cables"], "types": ["Telecom"], "colour": "red"},
           {"action": "colour", "layers": ["Cables"], "colour": 3}]
    assert checks.valid_operations(raw, MAP, TYPES) == []


def test_a_colour_operation_needs_the_types_the_headset_sent():
    raw = [{"action": "colour", "layers": ["Cables"], "colour": "red"}]
    assert checks.valid_operations(raw, MAP) == []


def test_a_colour_code_keeps_the_name_it_was_given():
    raw = [{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": "#000000",
            "name": "Recolouring undone", "undo": True}]
    operation = checks.valid_operations(raw, MAP, TYPES)[0]
    assert operation["colour"] == "#000000"
    assert operation["name"] == "Recolouring undone"
    assert operation["undo"] is True


def test_a_colour_change_that_is_not_an_undo_carries_no_undo_mark():
    raw = [{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": "red"}]
    operation = checks.valid_operations(raw, MAP, TYPES)[0]
    assert "undo" not in operation


def test_show_and_hide_still_work_beside_a_colour_operation():
    raw = [{"action": "hide", "layers": ["Cables"]}, {"action": "colour", "layers": ["Cables"], "colour": "red"}]
    operations = checks.valid_operations(raw, MAP, TYPES)
    assert operations[0] == {"action": "hide", "layers": ["Cables"]}
    assert operations[1]["action"] == "colour"


def test_the_reverse_of_a_colour_change_puts_back_each_types_earlier_colour():
    operations = [{"action": "colour", "layers": ["Wind Farms"], "types": ["Planned", "Built"], "colour": "#FF0400",
                   "name": "red"}]
    assert conversation.colour_reverse(operations, TABLE) == [
        {"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"], "colour": "#85E2EC33",
         "name": conversation.RECOLOUR_UNDONE, "undo": True},
        {"action": "colour", "layers": ["Wind Farms"], "types": ["Built"], "colour": "#2B7DA0FF",
         "name": conversation.RECOLOUR_UNDONE, "undo": True}]


def test_the_reverse_puts_back_each_colour_field_when_the_headset_sent_them():
    fields = {"polygonColor": "#3FB950FF", "lineColor": "#000000", "pointColor": "#FFFFFF", "colour": None}
    table = [{"id": 1, "name": "Cables", "types": [{"name": "Power", "colour": "#3FB950FF", "fields": fields}]}]
    operations = [{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": "#FF0400", "name": "red"}]
    reverse = conversation.colour_reverse(operations, table)
    assert reverse[0]["fields"] == fields

    # The undo keeps them through the check, so the headset sets each field instead of one colour.
    checked = checks.valid_operations(reverse, MAP, TYPES)
    assert checked[0]["fields"] == fields


def test_colour_fields_of_the_wrong_shape_are_not_kept():
    assert checks.valid_fields({"polygonColor": "#000000", "lineColor": None}) == {"polygonColor": "#000000",
                                                                                   "lineColor": None}
    assert checks.valid_fields({"texture": "#000000"}) is None
    assert checks.valid_fields({"polygonColor": "red"}) is None
    assert checks.valid_fields({}) is None
    assert checks.valid_fields("#000000") is None


def test_the_show_and_hide_reverse_ignores_a_colour_operation():
    operations = [{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": "#FF0400", "name": "red"}]
    assert conversation.reverse_of(operations, ["Cables"]) == []


def test_colouring_sends_the_operation_and_undo_puts_the_colour_back(monkeypatch):
    colour = {"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"], "colour": "red"}
    first = say(monkeypatch, FakeModel([colour_answer([colour])]), "make the planned wind farms red", {}, TABLE)
    assert first["operations"] == [{"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"],
                                    "colour": "#FF0400", "name": "red"}]

    # The headset now sends the new colour; undo still puts back the one from before the change.
    after = json.loads(json.dumps(TABLE))
    after[0]["types"][0]["colour"] = "#FF0400"
    second = say(monkeypatch, FakeModel([{"action": "undo", "reply": ""}]), "undo that", first["state"], after)
    assert second["operations"] == [{"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"],
                                     "colour": "#85E2EC33", "name": conversation.RECOLOUR_UNDONE,
                                     "undo": True}]
    assert second["reply"] == "Undid your change from turn 1: recolouring undone for Wind Farms (Planned)."


def test_the_model_is_told_the_types_and_their_colours(monkeypatch):
    fake = FakeModel([colour_answer([])])
    say(monkeypatch, fake, "what colour are the cables", {}, TABLE)
    assert '"Cables": {"Power": "#000000"}' in fake.messages[0]


def test_the_private_chat_does_not_change_colours(monkeypatch):
    colour = {"action": "colour", "layers": ["Cables"], "colour": "red"}
    result = say(monkeypatch, FakeModel([colour_answer([colour])]), "make the cables red", {}, TABLE, "private")
    assert result["operations"] == []
    assert result["reply"] == conversation.PRIVATE_NO_MAP


def test_a_layer_with_very_many_types_lists_only_the_first_ones():
    many = []
    for number in range(conversation.MAX_TYPES_SHOWN + 5):
        many.append({"name": "Type " + str(number), "colour": "#000000"})
    section = conversation.types_section([{"id": 1, "name": "Depth", "types": many}])
    assert "Type 24" in section
    assert "Type 25" not in section
    assert "and 5 more types" in section
