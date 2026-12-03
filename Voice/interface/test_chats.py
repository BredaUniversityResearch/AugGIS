"""Tests for the two chats: the private chat may only ask, the group chat says who spoke, undo takes back the
speaker's own change, a map reset ends undo, and a made layer goes on the map.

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


class FakeModelAndServices(FakeModel):
    """FakeModel, plus the search service's /plan and the session host's POST /layers."""

    def __init__(self, replies: list[dict], plan_status: int = 200):
        super().__init__(replies)
        self.plans: list[dict] = []
        self.uploads: list[dict] = []
        self.plan_status = plan_status

    def answer(self, request: httpx.Request) -> httpx.Response:
        if request.url.port == 50124:
            self.uploads.append({"params": dict(request.url.params), "body": json.loads(request.content)})
            return httpx.Response(200, json={"stored": True, "layerId": 12})
        if request.url.path == "/plan":
            self.plans.append(json.loads(request.content))
            if self.plan_status != 200:
                return httpx.Response(self.plan_status, json={"error": "Bathymetry has no points to make a heatmap of."})
            return httpx.Response(200, json={
                "kind": "shapes", "title": "Peaks", "value": 3, "unit": "peaks", "line": "3 peaks of the heatmap.",
                "details": [], "steps": [{"line": "A heatmap of Bathymetry."}, {"line": "3 peaks of the heatmap."}],
                "layer": {"name": "Peaks", "short": "Peaks", "tags": ["Point"], "types": [{"name": "Peak"}],
                          "data": [{"points": [[1, 2]], "types": [0]}]},
                "objects": 3, "took_ms": 900})
        return super().answer(request)


def test_making_a_layer_runs_the_plan_and_puts_the_layer_on_the_map(monkeypatch):
    fake = FakeModelAndServices([PLAN, ANSWER])
    result = say(monkeypatch, fake, "make a heatmap of bathymetry and its peaks", {}, "group", "Anna")
    assert fake.plans[0]["layers"] == {"wrecks": {"map_name": "Bathymetry"}}
    assert fake.plans[0]["steps"] == PLAN["steps"]
    made = result["measures"][0]
    assert made["ok"] is True
    assert made["value"] == 3
    assert made["line"].startswith("A heatmap of Bathymetry. 3 peaks of the heatmap. It is on the map for everyone")
    assert made["plan_ops"] == ["heatmap", "peaks"]
    assert fake.uploads[0]["params"]["name"] == "Peaks"
    assert fake.uploads[0]["body"]["features"][0]["geometry"] == {"type": "Point", "coordinates": [1, 2]}
    assert "Your plan made a new layer" in fake.messages[1]


def test_a_plan_the_search_refuses_puts_nothing_on_the_map(monkeypatch):
    fake = FakeModelAndServices([PLAN, ANSWER], plan_status=422)
    result = say(monkeypatch, fake, "make a heatmap of bathymetry", {}, "group", "Anna")
    made = result["measures"][0]
    assert made["ok"] is False
    assert made["line"].startswith("Not made. ")
    assert fake.uploads == []


def test_turning_on_a_layer_not_in_the_list_does_not_claim_it_was_done(monkeypatch):
    show = {"action": "answer", "operations": [{"action": "show", "layers": ["Heatmap (computed)"]}], "layers": [],
            "reply": "I have turned on the heatmap for you."}
    result = say(monkeypatch, FakeModel([show]), "turn on the heatmap", {}, "group", "Anna")
    assert result["operations"] == []
    assert result["reply"] == conversation.NOT_ON_MAP_REPLY
    assert "not on the map" in result["problems"][-1]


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


def test_a_plan_that_makes_two_geometries_puts_both_on_the_map(monkeypatch):
    fake = FakeModelAndServices([PLAN, ANSWER])
    real_answer = fake.answer

    def with_split(request):
        response = real_answer(request)
        if request.url.path == "/plan":
            body = response.json()
            body["more_layers"] = [{"name": "Peaks (lines) (computed)", "short": "Peaks (lines) (computed)",
                                    "tags": ["Line"], "types": [], "data": [{"points": [[0, 0], [1, 1]], "types": [0]}]}]
            return httpx.Response(200, json=body)
        return response

    fake.answer = with_split
    result = say(monkeypatch, fake, "merge them", {}, "group", "Anna")
    assert [upload["params"]["name"] for upload in fake.uploads] == ["Peaks", "Peaks (lines) (computed)"]
    assert "Peaks (lines) (computed): It is on the map" in result["measures"][0]["line"]


MERGE_PLAN = {"action": "plan", "layers": {"a": "Bathymetry", "b": "Cables"},
              "steps": [{"op": "buffer", "of": "b", "distance": 500, "as": "near"},
                        {"op": "merge", "of": "a", "with": "near"}]}


def test_a_merge_nobody_asked_for_goes_back_to_the_model_and_makes_nothing(monkeypatch):
    fake = FakeModelAndServices([MERGE_PLAN, ANSWER])
    result = say(monkeypatch, fake, "the wreck locations", {}, "group", "Anna")
    assert fake.plans == []
    assert fake.uploads == []
    assert "did not ask to merge" in fake.messages[1]
    assert "merge nobody asked for" in result["problems"][-1]


def test_a_merge_the_sentence_asks_for_runs(monkeypatch):
    fake = FakeModelAndServices([MERGE_PLAN, ANSWER])
    say(monkeypatch, fake, "merge the cables zone and bathymetry into one layer", {}, "group", "Anna")
    assert len(fake.plans) == 1


def test_a_made_layer_is_recorded_under_its_short_name(monkeypatch):
    fake = FakeModelAndServices([PLAN, ANSWER])
    real_answer = fake.answer

    def with_short(request):
        response = real_answer(request)
        if request.url.path == "/plan":
            body = response.json()
            body["layer"]["name"] = "Peaks of Heatmap of Worldwide wreck locations (EMODnet) (computed)"
            body["layer"]["short"] = "Peaks of Heatmap… (computed)"
            return httpx.Response(200, json=body)
        return response

    fake.answer = with_short
    result = say(monkeypatch, fake, "make a heatmap of bathymetry and its peaks", {}, "group", "Anna")
    assert fake.uploads[0]["params"]["short"] == "Peaks of Heatmap… (computed)"
    assert result["state"]["changes"][-1]["added"] == ["Peaks of Heatmap… (computed)"]


def test_the_history_keeps_only_the_newest_entries_that_fit():
    history = []
    for number in range(400):
        history.append({"who": "auggis", "text": "Turn " + str(number) + " " + "x" * 200})
    text = conversation.history_lines(history)
    assert len(text.encode("utf-8")) <= conversation.MAX_HISTORY_BYTES + 200
    assert text.startswith(conversation.HISTORY_CUT)
    assert "Turn 399 " in text
    assert "Turn 0 " not in text


def test_a_short_history_is_written_whole():
    history = [{"who": "auggis", "text": "hello"}, {"who": "model", "text": "{}"}]
    assert conversation.history_lines(history) == "AugGIS: hello\nYou: {}"


def test_only_the_asker_can_say_yes(monkeypatch):
    confirm = dict(HIDE, confirm=True)
    asked = say(monkeypatch, FakeModel([confirm]), "hide bathymetry", {}, "group", "Anna")
    assert asked["kind"] == "confirm"
    other = say(monkeypatch, FakeModel([{"action": "yes", "reply": ""}]), "yes", asked["state"], "group", "Ben")
    assert other["operations"] == []
    assert "Only Anna" in other["reply"]
    own = say(monkeypatch, FakeModel([{"action": "yes", "reply": ""}]), "yes", other["state"], "group", "Anna")
    assert own["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]


def test_undo_naming_a_turn_that_changed_nothing_takes_back_the_latest_change(monkeypatch):
    first = say(monkeypatch, FakeModel([HIDE]), "hide bathymetry", {}, "group", "Anna")
    asked = say(monkeypatch, FakeModel([ANSWER]), "how big is it", first["state"], "group", "Anna")
    result = say(monkeypatch, FakeModel([{"action": "undo", "turn": 2, "reply": ""}]), "undo that", asked["state"],
                 "group", "Anna")
    assert result["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert result["reply"].startswith("Turn 2 changed nothing, so the latest change was undone. Undid your change from turn 1")
