"""Tests for the two chats: the private chat may only ask, the group chat says who spoke, undo takes back the
speaker's own change, a map reset ends undo, and making layers is coming soon.

    python -m pytest Voice/interface

A fake (httpx.MockTransport) answers for the language model, so these run without the containers. The helper
keeps nothing, so each test carries the state from one sentence to the next itself.
"""

import asyncio
import json
from pathlib import Path

import httpx

import conversation

HERE = Path(__file__).parent
REAL_CLIENT = httpx.AsyncClient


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


def say(monkeypatch, fake: FakeModel, sentence: str, state: dict, mode: str, speaker: str = "") -> dict:
    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    return asyncio.run(conversation.turn(sentence, ["Bathymetry", "Cables"], state, None, "", ["Bathymetry", "Cables"],
                                         mode, speaker))


HIDE = {"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "layers": [],
        "reply": "Hid Bathymetry."}
HIDE_CABLES = {"action": "answer", "operations": [{"action": "hide", "layers": ["Cables"]}], "layers": [],
               "reply": "Hid the cables."}
UNDO = {"action": "undo", "reply": ""}
PLAN = {"action": "plan", "layers": {"wrecks": "Bathymetry"},
        "steps": [{"op": "heatmap", "of": "wrecks", "distance": 5000, "as": "heat"}, {"op": "peaks", "of": "heat"}]}
ANSWER = {"action": "answer", "operations": [], "layers": [], "reply": "Done."}


def test_the_private_chat_never_changes_the_map(monkeypatch):
    result = say(monkeypatch, FakeModel([HIDE]), "hide bathymetry", {}, "private")
    assert result["operations"] == []
    assert result["reply"] == conversation.PRIVATE_NO_MAP
    assert "private chat" in result["problems"][-1]


def test_the_private_chat_refuses_a_download_with_a_fixed_reply(monkeypatch):
    download = {"action": "download", "id": "E4", "operations": [], "reply": "Downloaded."}
    fake = FakeModel([download])
    result = say(monkeypatch, fake, "download the wind farms", {}, "private")
    assert result["downloads"] == []
    assert result["reply"] == conversation.PRIVATE_REPLIES["download"]
    assert len(fake.messages) == 1


def test_the_private_chat_refuses_to_make_a_layer(monkeypatch):
    result = say(monkeypatch, FakeModel([PLAN]), "make a heatmap", {}, "private")
    assert result["measures"] == []
    assert result["reply"] == conversation.PRIVATE_REPLIES["plan"]


def test_making_a_layer_is_coming_soon_and_says_what_it_would_make(monkeypatch):
    fake = FakeModel([PLAN, ANSWER])
    result = say(monkeypatch, fake, "make a heatmap of bathymetry and its peaks", {}, "group", "Anna")
    made = result["measures"][0]
    assert made["ok"] is True
    assert made["value"] is None
    assert made["line"] == "Coming soon: a heatmap of Bathymetry (5,000 m radius), then the peaks of that."
    assert made["plan_ops"] == ["heatmap", "peaks"]
    assert "coming soon" in fake.messages[1]


def test_the_group_chat_changes_the_map_and_says_who_spoke(monkeypatch):
    fake = FakeModel([HIDE])
    result = say(monkeypatch, fake, "hide bathymetry", {}, "group", "Anna")
    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]
    assert result["speaker"] == "Anna"
    assert "Anna said: hide bathymetry" in fake.messages[0]
    assert "This is the group chat" in fake.messages[0]


def test_undo_takes_back_the_speakers_own_change_not_the_latest(monkeypatch):
    first = say(monkeypatch, FakeModel([HIDE]), "hide bathymetry", {}, "group", "Anna")
    second = say(monkeypatch, FakeModel([HIDE_CABLES]), "hide the cables", first["state"], "group", "Ben")
    undone = say(monkeypatch, FakeModel([UNDO]), "undo that", second["state"], "group", "Anna")
    assert undone["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert undone["reply"] == "Undid your change from turn 1: show Bathymetry."


def test_undo_with_no_own_change_says_whose_it_took_back(monkeypatch):
    first = say(monkeypatch, FakeModel([HIDE_CABLES]), "hide the cables", {}, "group", "Ben")
    undone = say(monkeypatch, FakeModel([UNDO]), "undo that", first["state"], "group", "Anna")
    assert undone["reply"] == "Undid Ben's change from turn 1: show Cables."


def test_a_fields_look_up_does_not_use_up_the_measures():
    notes = {"measures": [{"op": "fields"}, {"op": "fields"}, {"op": "overlap"}]}
    assert conversation.counted_measures(notes) == 1


def test_a_map_reset_is_a_turn_and_ends_undo(monkeypatch):
    first = say(monkeypatch, FakeModel([HIDE]), "hide bathymetry", {}, "group", "Anna")
    assert first["state"]["changes"] != []
    done = conversation.map_reset(first["state"], "Ben")
    assert done["response"]["kind"] == "map_reset"
    assert done["response"]["turn"] == 2
    assert "Ben reset the map" in done["response"]["reply"]
    assert done["state"]["changes"] == []
    assert done["state"]["turn"] == 2
    assert "can no longer be undone" in done["state"]["history"][-1]["text"]
