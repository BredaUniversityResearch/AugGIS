"""Tests for a download said to the headset: the result that goes back, the download step in a
turn, and the region field of POST /voice.

    python -m pytest Voice/interface

No server is asked. A fake (httpx.MockTransport) answers for the language model and the search
service, so these run without the containers.
"""

import asyncio
import importlib.util
import json
import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

import conversation
import session_api

HERE = Path(__file__).parent
REAL_CLIENT = httpx.AsyncClient
REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
RESULT_FIELDS = {"ok", "source", "name", "title", "kind", "features", "objects", "line", "took_ms"}

WIND_FARMS = {"id": "E4", "source": "emodnet", "group": "Human Activities", "name": "windfarmspoly",
              "spoken": "Wind Farms (Polygons)", "kind": "shapes"}
CABLES = {"id": "G7", "source": "geoserver", "group": "North Sea", "name": "northsee:NS_Telecom_Cables_Emodnet_2026",
          "spoken": "NS Telecom Cables Emodnet 2026", "kind": "unknown"}

SHAPES_ANSWER = {
    "kind": "shapes", "source": "emodnet", "name": "windfarmspoly", "region": REGION,
    "title": "Wind Farms (Polygons)", "features": 48, "objects": 51, "skipped": 0, "matched": 48,
    "held_back": "", "geometry": "polygons", "colours": "legend",
    "layer": {"name": "Wind Farms (Polygons)", "short": "Wind Farms (Polygons)", "tags": ["Polygon"],
              "types": [{"name": "Production"}], "data": [{"points": [[1, 2], [3, 4]], "types": [0]}]},
    "timings_ms": {"shapes": 900, "legend": 300, "convert": 5, "total": 910},
}
GROUP_ANSWER = {
    "kind": "group", "source": "geoserver", "name": CABLES["name"], "region": REGION,
    "title": "Telecom Cables 2026", "features": 120, "objects": 130, "skipped": 0,
    "geometry": "lines", "colours": "one per member", "held_back": "",
    "members": [{"title": "a", "objects": 0}, {"title": "b", "objects": 100}, {"title": "c", "objects": 30},
                {"title": "d", "objects": 0}], "skipped_members": [],
    "layer": {"name": "Telecom Cables", "data": [{"points": [[5, 6]], "types": [0]}]},
    "timings_ms": {"total": 2000},
}
PICTURE_ANSWER = {
    "kind": "picture", "source": "geoserver", "name": "northsee:NS_Bathymetry_Raster", "region": REGION,
    "title": "Bathymetry Raster", "key": "geoserver_bathymetry", "width": 1024, "height": 939,
    "bytes": 50000, "png_base64": "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==",
    "layer": {"name": "Bathymetry", "data": "Rastermaps/geoserver_bathymetry.png"},
    "timings_ms": {"picture": 700, "total": 800},
}
OVERLAP_ANSWER = {
    "op": "overlap", "value": 55.62, "unit": "km²",
    "line": "55.62 km² of Wind Farms (Polygons) (EMODnet) lies inside NS Telecom Cables Emodnet 2026 (team GeoServer).",
    "details": ["Princess Elisabeth Zone"], "took_ms": 1200,
}


def assert_nothing_of_the_layer(result: dict) -> None:
    """A download result holds counts and one line, never the layer itself."""
    assert set(result) == RESULT_FIELDS
    text = json.dumps(result)
    for field in ("layer", "png_base64", "data", "points", "types", "members", "colours"):
        assert '"' + field + '"' not in text
    assert "iVBORw0KGgo" not in text


def test_shapes_give_their_counts_in_one_line():
    result = conversation.download_result(WIND_FARMS, 200, SHAPES_ANSWER, 910)
    assert result == {
        "ok": True, "source": "emodnet", "name": "windfarmspoly", "title": "Wind Farms (Polygons)",
        "kind": "shapes", "features": 48, "objects": 51,
        "line": "Wind Farms (Polygons) (Human Activities, EMODnet) downloads: 48 shapes, 51 objects.",
        "took_ms": 910,
    }
    assert_nothing_of_the_layer(result)


def test_a_group_counts_only_the_members_that_gave_objects():
    result = conversation.download_result(CABLES, 200, GROUP_ANSWER, 2000)
    assert result["ok"] is True
    assert result["kind"] == "group"
    assert result["line"] == "Telecom Cables 2026 (North Sea, team GeoServer) downloads: 2 layers merged, 130 objects."
    assert result["features"] == 120
    assert result["objects"] == 130
    assert_nothing_of_the_layer(result)


def test_a_picture_gives_its_size_and_not_the_png():
    layer = {"source": "geoserver", "name": "northsee:NS_Bathymetry_Raster", "spoken": "NS Bathymetry Raster",
             "group": "North Sea"}
    result = conversation.download_result(layer, 200, PICTURE_ANSWER, 800)
    assert result["ok"] is True
    assert result["kind"] == "picture"
    assert result["line"] == "Bathymetry Raster (North Sea, team GeoServer) downloads: a picture of 1024×939. Putting downloaded pictures on the map is coming soon."
    assert result["features"] == 0
    assert result["objects"] == 0
    assert_nothing_of_the_layer(result)


def test_a_refusal_is_a_result_with_the_refusal_sentence():
    sentence = "Nothing from Wind Farms (Polygons) lies in this region."
    result = conversation.download_result(WIND_FARMS, 422, {"error": sentence}, 300)
    assert result == {
        "ok": False, "source": "emodnet", "name": "windfarmspoly", "title": "Wind Farms (Polygons)",
        "kind": "", "features": 0, "objects": 0, "line": "Not downloaded. " + sentence + " (Human Activities, EMODnet)",
        "took_ms": 300,
    }


def test_a_refusal_without_a_sentence_still_gets_one():
    result = conversation.download_result(WIND_FARMS, 500, {}, 10)
    assert result["ok"] is False
    assert result["line"] == "Not downloaded. The download of Wind Farms (Polygons) failed (HTTP 500). (Human Activities, EMODnet)"


class Fake:
    """Answers for the BUas language model and the search service, from a script of model replies."""

    def __init__(self, model_replies: list[dict], download_status: int = 200, download_answer: dict | None = None,
                 version: str = "v1", download_fails: bool = False, lookup_status: int = 200,
                 measure_status: int = 200, measure_answer: dict | None = None):
        self.model_replies = list(model_replies)
        self.download_status = download_status
        self.download_answer = download_answer
        if download_answer is None:
            self.download_answer = SHAPES_ANSWER
        self.version = version
        self.download_fails = download_fails
        self.lookup_status = lookup_status
        self.measure_status = measure_status
        self.measure_answer = measure_answer
        if measure_answer is None:
            self.measure_answer = OVERLAP_ANSWER
        self.messages: list[str] = []
        self.downloads: list[dict] = []
        self.searches: list[str] = []
        self.measures: list[dict] = []
        # The session host's layer API (port 50124): what was uploaded, and the table's layers by id.
        self.uploads: list[dict] = []
        self.host_status = 200
        self.host_layers: dict[int, dict] = {}

    def host_answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST" and path == "/layers":
            self.uploads.append({"params": dict(request.url.params), "host": request.url.host,
                                 "body": json.loads(request.content)})
            if self.host_status != 200:
                return httpx.Response(self.host_status, text="Layer upload refused")
            return httpx.Response(200, json={"stored": True, "layerId": 7})
        layer_id = int(path.rsplit("/", 1)[-1])
        if layer_id not in self.host_layers:
            return httpx.Response(404, text="Layer not found")
        return httpx.Response(200, json=self.host_layers[layer_id])

    def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.port == session_api.HOST_PORT:
            return self.host_answer(request)
        if path.endswith("/init_assistant"):
            return httpx.Response(200, json={"chat_key": "k-new"})
        body = json.loads(request.content)
        if path.endswith("/ask_assistant"):
            self.messages.append(body["message"])
            return httpx.Response(200, text=json.dumps(self.model_replies.pop(0)))
        if path == "/search":
            self.searches.append(body["query"])
            results = {"geoserver": [dict(CABLES, meaning=0.7)], "emodnet": [dict(WIND_FARMS, meaning=0.9)]}
            return httpx.Response(200, json={"query": body["query"], "version": self.version,
                                             "nothing_close": False, "results": results})
        if path == "/layers":
            if self.lookup_status != 200:
                return httpx.Response(self.lookup_status, json={"error": "the layer list is not ready yet"})
            found = []
            for layer in (WIND_FARMS, CABLES):
                if layer["id"] in body["ids"]:
                    found.append(layer)
            return httpx.Response(200, json={"version": self.version, "layers": found})
        if path == "/download":
            self.downloads.append(body)
            if self.download_fails:
                raise httpx.ReadTimeout("too slow", request=request)
            return httpx.Response(self.download_status, json=self.download_answer)
        if path == "/measure":
            self.measures.append(body)
            return httpx.Response(self.measure_status, json=self.measure_answer)
        return httpx.Response(404, json={"error": "no such path " + path})


# Stands in for whoever keeps a conversation (a headset or the session host): each conversation's state by
# a test id. The helper keeps nothing, so run_turn sends the kept state and keeps the state that comes back.
STORE: dict[str, dict] = {}


def kept_turn(sentence: str, layers: list[str], ticket: dict, region=None, region_problem: str = "",
              shown=None) -> dict:
    """conversation.turn with the state kept in STORE under the ticket's id; the answer gets {"id"} back."""
    conversation_id = ticket.get("id")
    if not conversation_id:
        conversation_id = "new-" + str(len(STORE) + 1)
    state = STORE.get(conversation_id, {})
    result = asyncio.run(conversation.turn(sentence, layers, state, region, region_problem, shown))
    STORE[conversation_id] = result["state"]
    result["conversation"] = {"id": conversation_id}
    return result


def run_turn(monkeypatch, fake: Fake, sentence: str, ticket: dict, region=None) -> dict:
    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    return kept_turn(sentence, ["Bathymetry"], ticket, region)


FOUND_TICKET = {"id": "k1"}
EARLIER_SEARCH = ('Search results for "wind farms":\nE4: Wind Farms (Polygons) (Human Activities), closeness 0.90, '
                  + "on the map's area: yes")


@pytest.fixture(autouse=True)
def conversation_k1_found_two_layers():
    """Conversation k1 searched for wind farms earlier and found E4 and G7; every test starts with only that."""
    STORE.clear()
    state = conversation.new_state()
    state["history"] = [
        {"who": "auggis", "text": "The user said: find wind farms"},
        {"who": "model", "text": '{"action": "search", "query": "wind farms"}'},
        {"who": "auggis", "text": EARLIER_SEARCH},
    ]
    state["found"] = ["E4", "G7"]
    state["scores"] = {"E4": 0.9, "G7": 0.7}
    state["version"] = "v1"
    STORE["k1"] = state
    yield
    STORE.clear()


def test_download_of_a_layer_found_earlier_gives_its_line_as_the_reply(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": "Downloading it."}])
    region = [3800000.0, 3140000.0, 3900000.0, 3200000.0]
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET, region)

    assert fake.downloads == [{"source": "emodnet", "name": "windfarmspoly", "region": region}]
    assert len(result["downloads"]) == 1
    assert result["downloads"][0]["line"] == ("Wind Farms (Polygons) (Human Activities, EMODnet) downloads: "
                                             + "48 shapes, 51 objects. It is on the map for everyone, hidden at first: turn it on in the layer menu under Other.")
    assert result["reply"] == result["downloads"][0]["line"]
    assert_nothing_of_the_layer(result["downloads"][0])
    assert result["operations"] == []
    assert result["picks"] == {"geoserver": [], "emodnet": []}
    assert result["conversation"] == {"id": "k1"}
    assert STORE["k1"]["found"] == ["E4", "G7"]


def test_a_download_without_a_region_uses_the_belgian_box(monkeypatch):
    fake = Fake([{"action": "download", "id": "e4", "reply": ""}])
    run_turn(monkeypatch, fake, "download the wind farms", FOUND_TICKET)
    assert fake.downloads[0]["region"] == REGION


def test_a_one_shot_download_searches_first_then_downloads_what_it_found(monkeypatch):
    fake = Fake([
        {"action": "search", "query": "wind farms"},
        {"action": "download", "id": "E4", "reply": "Downloading the wind farms."},
    ])
    result = run_turn(monkeypatch, fake, "download the wind farms", {})

    assert fake.searches == ["wind farms"]
    assert fake.downloads[0]["name"] == "windfarmspoly"
    assert result["downloads"][0]["ok"] is True
    assert len(result["searches"]) == 1
    search = result["searches"][0]
    assert search["query"] == "wind farms"
    assert search["nothing_close"] is False
    # Every layer the search gave goes back to the headset, not only the model's picks.
    assert search["results"]["emodnet"][0]["id"] == "E4"
    assert search["results"]["emodnet"][0]["spoken"] == "Wind Farms (Polygons)"
    assert search["results"]["geoserver"][0]["id"] == "G7"


def test_a_download_of_an_id_nobody_found_is_sent_back_to_the_model(monkeypatch):
    fake = Fake([
        {"action": "download", "id": "E999", "reply": "Downloading."},
        {"action": "search", "query": "wind farms"},
        {"action": "download", "id": "E4", "reply": "Downloading."},
    ])
    result = run_turn(monkeypatch, fake, "download the wind farms", {})

    assert "E999" in fake.messages[1]
    assert "No search in this conversation found" in fake.messages[1]
    assert result["problems"] == ["the model asked to download E999, which no search in this conversation found"]
    assert len(fake.downloads) == 1
    assert result["downloads"][0]["name"] == "windfarmspoly"


def test_a_refused_download_is_a_result_and_not_an_error(monkeypatch):
    sentence = "Nothing from Wind Farms (Polygons) lies in this region."
    fake = Fake([{"action": "download", "id": "E4", "reply": "Downloading."}], download_status=422,
                download_answer={"error": sentence})
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)

    assert result["downloads"][0]["ok"] is False
    assert result["downloads"][0]["kind"] == ""
    assert result["downloads"][0]["line"] == "Not downloaded. " + sentence + " (Human Activities, EMODnet)"
    assert result["reply"] == result["downloads"][0]["line"]


def test_a_download_the_search_service_never_finishes_is_a_result(monkeypatch):
    fake = Fake([{"action": "download", "id": "G7", "reply": "Downloading."}], download_fails=True)
    result = run_turn(monkeypatch, fake, "download the cables", FOUND_TICKET)

    assert result["downloads"][0]["ok"] is False
    assert result["downloads"][0]["source"] == "geoserver"
    assert "did not finish" in result["downloads"][0]["line"]
    assert "ReadTimeout" in result["downloads"][0]["line"]


def test_a_download_after_the_layer_list_changed_is_refused(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": "Downloading."}], version="v2")
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)

    assert fake.downloads == []
    assert result["downloads"][0]["ok"] is False
    assert "has changed" in result["downloads"][0]["line"]


def test_a_search_turn_downloads_nothing(monkeypatch):
    fake = Fake([
        {"action": "search", "query": "wind farms"},
        {"action": "answer", "operations": [], "layers": ["E4"], "reply": "I found wind farms on EMODnet."},
    ])
    result = run_turn(monkeypatch, fake, "find wind farms", {})

    assert fake.downloads == []
    assert result["downloads"] == []
    assert result["reply"] == "I found wind farms on EMODnet."
    assert result["picks"]["emodnet"][0]["name"] == "windfarmspoly"


def load_interface_app():
    """The interface's app.py, under its own name, because the search service also has an app.py."""
    spec = importlib.util.spec_from_file_location("interface_app", HERE / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_download_that_also_changes_the_map_does_both(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "operations": [{"action": "hide", "layers": ["bathymetry"]}],
                  "reply": "Hiding it and downloading."}])
    result = run_turn(monkeypatch, fake, "hide bathymetry and download the first one", FOUND_TICKET)

    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]
    assert result["downloads"][0]["ok"] is True
    assert result["reply"] == result["downloads"][0]["line"]


def test_the_next_sentence_tells_the_model_how_the_download_went(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}])
    first = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)
    line = first["downloads"][0]["line"]
    assert "Your download gave: " + line in STORE["k1"]["history"][-1]["text"]

    fake = Fake([{"action": "answer", "operations": [], "layers": [], "reply": "It gave 48 shapes."}])
    run_turn(monkeypatch, fake, "did that work?", first["conversation"])
    assert "Your download gave: " + line in fake.messages[0]


def test_the_caller_gets_the_whole_state_back_and_the_helper_keeps_nothing(monkeypatch):
    fake = Fake([
        {"action": "search", "query": "wind farms"},
        {"action": "answer", "operations": [], "layers": ["E4"], "reply": "Found them."},
    ])
    result = asyncio.run(run_turn_raw(monkeypatch, fake, "find wind farms", {}))

    assert result["state"]["found"] == ["G7", "E4"]
    assert len(result["state"]["history"]) == 4
    assert "conversation" not in result


async def run_turn_raw(monkeypatch, fake: Fake, sentence: str, state: dict) -> dict:
    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    return await conversation.turn(sentence, ["Bathymetry"], state)


def test_a_broken_state_starts_a_new_conversation():
    state = conversation.state_from({"history": "not a list", "turn": "seven", "found": ["E4"]})
    assert state["history"] == []
    assert state["turn"] == 0
    assert state["found"] == ["E4"]


def test_every_sentence_sends_the_whole_history_to_a_fresh_model_conversation(monkeypatch):
    fake = Fake([{"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "layers": [],
                  "reply": "Hidden."}])
    first = run_turn(monkeypatch, fake, "hide bathymetry", FOUND_TICKET)
    fake = Fake([{"action": "answer", "operations": [], "layers": [], "reply": "Yes, I hid it."}])
    run_turn(monkeypatch, fake, "did you hide it?", first["conversation"])

    message = fake.messages[0]
    assert "The conversation so far" in message
    assert message.index("find wind farms") < message.index("hide bathymetry") < message.index("did you hide it?")
    assert "You: " in message


def test_the_layers_found_earlier_are_in_the_history_before_the_next_sentence(monkeypatch):
    fake = Fake([{"action": "answer", "operations": [], "layers": ["E4"], "reply": "• Wind Farms (Polygons)"}])
    run_turn(monkeypatch, fake, "only the EMODnet ones", FOUND_TICKET)

    message = fake.messages[0]
    assert "E4: Wind Farms (Polygons)" in message
    assert message.index("E4: Wind Farms") < message.index("Someone said: only the EMODnet ones")
    assert fake.searches == []


def test_a_new_conversation_has_no_history(monkeypatch):
    STORE.clear()
    fake = Fake([{"action": "answer", "operations": [], "layers": [], "reply": "Hidden."}])
    run_turn(monkeypatch, fake, "hide bathymetry", {})
    assert "The conversation so far" not in fake.messages[0]


def test_a_turn_that_never_gives_a_step_still_says_something(monkeypatch):
    fake = Fake([])
    replies = []
    for _ in range(4):
        replies.append({"not": "a step"})
    fake.model_replies = replies
    result = run_turn(monkeypatch, fake, "hide bathymetry", FOUND_TICKET)

    assert result["reply"] == conversation.NO_STEP_REPLY
    assert result["downloads"] == []


def test_downloads_of_unfound_ids_until_the_step_limit_say_so(monkeypatch):
    replies = []
    for _ in range(conversation.MAX_STEPS_PER_TURN):
        replies.append({"action": "download", "id": "E9999", "reply": ""})
    fake = Fake(replies)
    result = run_turn(monkeypatch, fake, "download layer E9999", FOUND_TICKET)

    assert fake.downloads == []
    assert result["problems"][-1] == "the model kept asking to download layers no search found, and never answered"
    assert result["reply"] == conversation.NO_STEP_REPLY


def test_a_failed_lookup_of_the_id_is_a_result_and_not_an_error(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}], lookup_status=503)
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)

    assert fake.downloads == []
    assert result["downloads"][0]["ok"] is False
    assert result["downloads"][0]["source"] == "emodnet"
    assert "could not look it up" in result["downloads"][0]["line"]


def test_an_id_the_catalogue_does_not_have_is_not_called_a_changed_list(monkeypatch):
    STORE["k1"]["found"] = ["G99"]
    STORE["k1"]["scores"] = {"G99": 0.5}
    fake = Fake([{"action": "download", "id": "G99", "reply": ""}])
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)

    assert result["downloads"][0]["ok"] is False
    assert result["downloads"][0]["source"] == "geoserver"
    assert result["downloads"][0]["line"] == "Not downloaded. The layer list has no layer G99. Search again. (team GeoServer)"


def test_a_layer_list_change_still_names_the_server(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}], version="v2")
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)
    assert result["downloads"][0]["source"] == "emodnet"


def test_an_answer_without_its_counts_is_a_result_and_not_an_error(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}], download_answer={"kind": "shapes"})
    result = run_turn(monkeypatch, fake, "download the first one", FOUND_TICKET)

    assert result["downloads"][0]["ok"] is False
    assert "came back without its counts" in result["downloads"][0]["line"]


def test_a_download_slower_than_the_deadline_is_stopped(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}])

    async def slow_answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/download":
            await asyncio.sleep(1)
        return fake.answer(request)

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(slow_answer), **kwargs)

    monkeypatch.setattr(conversation, "DOWNLOAD_DEADLINE", 0.1)
    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    result = kept_turn("download the first one", ["Bathymetry"], FOUND_TICKET)

    assert result["downloads"][0]["ok"] is False
    assert "took longer than 0.1 seconds" in result["downloads"][0]["line"]


def test_a_bad_region_refuses_only_the_download(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "operations": [{"action": "hide", "layers": ["Bathymetry"]}],
                  "reply": ""}])

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    result = kept_turn("hide bathymetry and download the first one", ["Bathymetry"], FOUND_TICKET, None,
                       "region must be 4 numbers")

    assert fake.downloads == []
    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]
    assert result["downloads"][0]["ok"] is False
    assert "region the headset sent is unreadable" in result["downloads"][0]["line"]


def test_voice_does_not_refuse_a_sentence_for_a_bad_region(monkeypatch):
    app_module = load_interface_app()
    calls = []

    async def fake_turn(sentence, map_layers, ticket, region, region_problem, shown=None, mode="group", speaker="", session=None):
        calls.append({"region": region, "problem": region_problem})
        return {"operations": [], "picks": {"geoserver": [], "emodnet": []}, "reply": "", "downloads": [],
                "searches": [], "conversation": ticket, "problems": []}

    monkeypatch.setattr(app_module.conversation, "turn", fake_turn)
    client = TestClient(app_module.app)
    for region in ("1,2,3", "nan,1,2,3", "10,0,5,5", "a,b,c,d"):
        response = client.post("/voice", data={"text": "hide bathymetry", "region": region})
        assert response.status_code == 200
        assert calls[-1]["region"] is None
        assert "region must be" in calls[-1]["problem"]

    response = client.post("/voice", data={"text": "hide bathymetry", "region": "1,2,3,4"})
    assert response.status_code == 200
    assert calls[-1] == {"region": [1.0, 2.0, 3.0, 4.0], "problem": ""}


def test_the_download_time_is_not_counted_as_the_model_time(monkeypatch):
    app_module = load_interface_app()

    async def fake_turn(sentence, map_layers, ticket, region, region_problem, shown=None, mode="group", speaker="", session=None):
        await asyncio.sleep(0.3)
        download = conversation.download_result(WIND_FARMS, 200, SHAPES_ANSWER, 250)
        return {"operations": [], "picks": {"geoserver": [], "emodnet": []}, "reply": download["line"],
                "downloads": [download], "searches": [], "conversation": ticket, "problems": []}

    monkeypatch.setattr(app_module.conversation, "turn", fake_turn)
    response = TestClient(app_module.app).post("/voice", data={"text": "download the first one"})
    timings = response.json()["timings_ms"]
    assert timings["download"] == 250
    assert 0 <= timings["llm"] < 250


MAP = ["Bathymetry", "Wind Farms", "Shipping Lanes"]


def run_map_turn(monkeypatch, fake: Fake, sentence: str, ticket: dict, shown) -> dict:
    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    return kept_turn(sentence, MAP, ticket, None, "", shown)


def test_the_reverse_of_a_hide_shows_only_the_layers_that_were_on():
    operations = [{"action": "hide", "layers": ["Bathymetry", "Wind Farms"]}]
    assert conversation.reverse_of(operations, ["Bathymetry"]) == [{"action": "show", "layers": ["Bathymetry"]}]


def test_the_reverse_of_a_show_hides_only_the_layers_that_were_off():
    operations = [{"action": "show", "layers": ["Bathymetry", "Wind Farms"]}]
    assert conversation.reverse_of(operations, ["Bathymetry"]) == [{"action": "hide", "layers": ["Wind Farms"]}]


def test_the_reverse_of_a_toggle_toggles_back():
    operations = [{"action": "toggle", "layers": ["Bathymetry", "Wind Farms"]}]
    reverse = conversation.reverse_of(operations, ["Bathymetry"])
    assert reverse == [{"action": "show", "layers": ["Bathymetry"]}, {"action": "hide", "layers": ["Wind Farms"]}]


def test_without_the_shown_layers_the_reverse_flips_each_action():
    operations = [{"action": "hide", "layers": ["Bathymetry"]}, {"action": "show", "layers": ["Wind Farms"]}]
    reverse = conversation.reverse_of(operations, None)
    assert reverse == [{"action": "show", "layers": ["Bathymetry"]}, {"action": "hide", "layers": ["Wind Farms"]}]


def test_undo_puts_back_the_real_earlier_state(monkeypatch):
    STORE.clear()
    fake = Fake([{"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry", "Wind Farms"]}],
                  "layers": [], "reply": "Hidden."}])
    first = run_map_turn(monkeypatch, fake, "hide bathymetry and the wind farms", {}, ["Bathymetry"])

    fake = Fake([{"action": "undo", "reply": "Put back."}])
    second = run_map_turn(monkeypatch, fake, "undo that", first["conversation"], [])

    # Wind Farms was already off, so undo leaves it off.
    assert second["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert second["reply"] == "Undid your change from turn 1: show Bathymetry."
    assert "Turn 1 changed the map: hide Bathymetry, Wind Farms." in fake.messages[0]


def test_undo_by_turn_number_picks_that_change(monkeypatch):
    STORE.clear()
    fake = Fake([{"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "layers": [],
                  "reply": "Hidden."}])
    first = run_map_turn(monkeypatch, fake, "hide bathymetry", {}, ["Bathymetry", "Shipping Lanes"])
    fake = Fake([{"action": "answer", "operations": [{"action": "hide", "layers": ["Shipping Lanes"]}], "layers": [],
                  "reply": "Hidden."}])
    run_map_turn(monkeypatch, fake, "hide the shipping lanes", first["conversation"], ["Shipping Lanes"])

    fake = Fake([{"action": "undo", "turn": 1, "reply": ""}])
    third = run_map_turn(monkeypatch, fake, "undo the bathymetry one", first["conversation"], [])

    assert third["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert third["reply"] == "Undid your change from turn 1: show Bathymetry."
    kept = STORE[first["conversation"]["id"]]
    assert [change["turn"] for change in kept["changes"]] == [2]


def test_undo_with_nothing_to_undo_says_so_and_changes_nothing(monkeypatch):
    STORE.clear()
    fake = Fake([{"action": "undo", "reply": "Undone."}])
    result = run_map_turn(monkeypatch, fake, "undo that", {}, [])

    assert result["operations"] == []
    assert result["reply"] == conversation.NOTHING_TO_UNDO


def test_an_undone_change_cannot_be_undone_twice(monkeypatch):
    STORE.clear()
    fake = Fake([{"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "layers": [],
                  "reply": "Hidden."}])
    first = run_map_turn(monkeypatch, fake, "hide bathymetry", {}, ["Bathymetry"])
    run_map_turn(monkeypatch, Fake([{"action": "undo", "reply": ""}]), "undo that", first["conversation"], [])

    result = run_map_turn(monkeypatch, Fake([{"action": "undo", "reply": ""}]), "undo that", first["conversation"],
                          ["Bathymetry"])
    assert result["operations"] == []
    assert result["reply"] == conversation.NOTHING_TO_UNDO


def test_the_undo_step_is_read_with_or_without_a_turn():
    import checks
    assert checks.parse_step('{"action": "undo", "turn": 3, "reply": "ok"}') == {"action": "undo", "turn": 3,
                                                                                  "reply": "ok"}
    assert checks.parse_step('{"action": "undo", "reply": "ok"}')["turn"] is None
    assert checks.parse_step('{"action": "undo", "turn": "3", "reply": "ok"}')["turn"] is None


HIDE_ALL = {"action": "answer", "operations": [{"action": "hide", "layers": MAP}], "layers": [], "reply": "Hidden."}
HIDE_ALL_WORDS = "hide Bathymetry, Wind Farms, Shipping Lanes"


def answer_hiding(layers: list[str], **extra) -> dict:
    step = {"action": "answer", "operations": [{"action": "hide", "layers": layers}], "layers": [], "reply": "Hidden."}
    step.update(extra)
    return step


def test_the_runner_stops_a_step_that_names_a_next_step_the_table_does_not_allow(monkeypatch):
    async def jumps_to_apply(notes):
        return {"kind": "clarify", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "next": "apply"}

    monkeypatch.setitem(conversation.STEPS, "ask_back", jumps_to_apply)
    fake = Fake([{"action": "ask", "question": "Which one?", "options": []}])
    result = run_map_turn(monkeypatch, fake, "show the cables", FOUND_TICKET, MAP)

    assert result["kind"] == "failed"
    assert result["operations"] == []
    assert result["reply"] == conversation.NO_STEP_REPLY
    assert result["problems"][-1] == "the step ask_back named apply next, which the step table does not allow"
    assert STORE["k1"]["changes"] == []


def test_every_step_the_model_can_lead_to_is_in_the_table():
    for following in conversation.ROUTES.values():
        assert following in conversation.EDGES["model"]
    for name, allowed in conversation.EDGES.items():
        assert name in conversation.STEPS
        for following in allowed:
            assert following == "end" or following in conversation.STEPS


def test_a_change_of_3_layers_waits_for_a_yes(monkeypatch):
    result = run_map_turn(monkeypatch, Fake([HIDE_ALL]), "hide everything", FOUND_TICKET, MAP)

    assert result["kind"] == "confirm"
    assert result["operations"] == []
    assert result["reply"] == "This will " + HIDE_ALL_WORDS + ". Say yes or no."
    kept = STORE["k1"]
    assert kept["waiting"] == {"turn": 1, "operations": [{"action": "hide", "layers": MAP}], "speaker": "Someone"}
    assert kept["changes"] == []
    assert "waits for a yes or no" in kept["history"][-1]["text"]


def test_the_model_can_ask_to_confirm_a_change_of_one_layer(monkeypatch):
    fake = Fake([answer_hiding(["Bathymetry"], confirm=True)])
    result = run_map_turn(monkeypatch, fake, "hide the bathymetry I just showed", FOUND_TICKET, MAP)

    assert result["kind"] == "confirm"
    assert result["operations"] == []
    assert STORE["k1"]["waiting"]["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]


def test_a_change_of_2_layers_is_applied_at_once(monkeypatch):
    result = run_map_turn(monkeypatch, Fake([answer_hiding(["Bathymetry", "Wind Farms"])]), "hide those two",
                          FOUND_TICKET, MAP)
    assert result["kind"] == "done"
    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry", "Wind Farms"]}]


def test_yes_applies_the_waiting_change_and_records_it_for_undo(monkeypatch):
    run_map_turn(monkeypatch, Fake([HIDE_ALL]), "hide everything", FOUND_TICKET, MAP)
    fake = Fake([{"action": "yes", "reply": ""}])
    result = run_map_turn(monkeypatch, fake, "yeah go ahead", FOUND_TICKET, ["Bathymetry", "Wind Farms"])

    assert ("You asked to confirm: " + HIDE_ALL_WORDS + ". Is this a yes, a no, or a new request?") in fake.messages[0]
    assert result["kind"] == "confirmed"
    assert result["turn"] == 2
    assert result["operations"] == [{"action": "hide", "layers": MAP}]
    assert result["reply"] == "Done: " + HIDE_ALL_WORDS + "."
    kept = STORE["k1"]
    assert kept["waiting"] is None
    assert kept["changes"] == [{"turn": 2, "did": [{"action": "hide", "layers": MAP}],
                                "undo": [{"action": "show", "layers": ["Bathymetry", "Wind Farms"]}], "speaker": "Someone"}]

    undone = run_map_turn(monkeypatch, Fake([{"action": "undo", "reply": ""}]), "undo that", FOUND_TICKET, [])
    assert undone["kind"] == "undone"
    assert undone["operations"] == [{"action": "show", "layers": ["Bathymetry", "Wind Farms"]}]


def test_yes_skips_a_layer_that_left_the_map_since_the_question(monkeypatch):
    run_map_turn(monkeypatch, Fake([HIDE_ALL]), "hide everything", FOUND_TICKET, MAP)
    fake = Fake([{"action": "yes", "reply": "Hidden."}])

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    result = kept_turn("yes", ["Bathymetry", "Wind Farms"], FOUND_TICKET, None, "", MAP)
    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry", "Wind Farms"]}]


def test_no_drops_the_waiting_change(monkeypatch):
    run_map_turn(monkeypatch, Fake([HIDE_ALL]), "hide everything", FOUND_TICKET, MAP)
    result = run_map_turn(monkeypatch, Fake([{"action": "no", "reply": ""}]), "hold on", FOUND_TICKET, MAP)

    assert result["kind"] == "cancelled"
    assert result["operations"] == []
    assert result["reply"] == conversation.CANCELLED_REPLY
    kept = STORE["k1"]
    assert kept["waiting"] is None
    assert kept["changes"] == []
    assert "was dropped" in kept["history"][-1]["text"]


def test_a_new_request_drops_the_waiting_change_and_is_handled(monkeypatch):
    run_map_turn(monkeypatch, Fake([HIDE_ALL]), "hide everything", FOUND_TICKET, MAP)
    fake = Fake([answer_hiding(["Shipping Lanes"])])
    result = run_map_turn(monkeypatch, fake, "actually only the shipping lanes", FOUND_TICKET, MAP)

    assert result["kind"] == "done"
    assert result["operations"] == [{"action": "hide", "layers": ["Shipping Lanes"]}]
    kept = STORE["k1"]
    assert kept["waiting"] is None
    assert [change["turn"] for change in kept["changes"]] == [2]
    assert kept["history"][-1]["text"] == conversation.WAITING_DROPPED.replace("{change}", HIDE_ALL_WORDS)


def test_a_yes_with_nothing_waiting_is_sent_back_to_the_model(monkeypatch):
    fake = Fake([{"action": "yes", "reply": ""}, {"action": "answer", "operations": [], "layers": [], "reply": "Yes?"}])
    result = run_map_turn(monkeypatch, fake, "yes", FOUND_TICKET, MAP)

    assert conversation.NOTHING_WAITING in fake.messages[1]
    assert result["kind"] == "done"
    assert result["operations"] == []


def test_a_failed_turn_keeps_the_change_waiting(monkeypatch):
    run_map_turn(monkeypatch, Fake([HIDE_ALL]), "hide everything", FOUND_TICKET, MAP)
    result = run_map_turn(monkeypatch, Fake([{"not": "a step"}, {"not": "a step"}]), "mm", FOUND_TICKET, MAP)

    assert result["kind"] == "failed"
    assert STORE["k1"]["waiting"]["operations"] == [{"action": "hide", "layers": MAP}]


def test_an_ask_ends_the_turn_with_its_question_and_choices(monkeypatch):
    fake = Fake([{"action": "ask", "question": "Which cables: power or telecom?",
                  "options": ["Power Cables", "Telecom Cables"]}])
    result = run_map_turn(monkeypatch, fake, "show the cables", FOUND_TICKET, MAP)

    assert result["kind"] == "clarify"
    assert result["reply"] == "Which cables: power or telecom?"
    assert result["choices"] == ["Power Cables", "Telecom Cables"]
    assert result["operations"] == []


def test_a_follow_up_names_its_turn_and_how_it_was_understood(monkeypatch):
    run_map_turn(monkeypatch, Fake([answer_hiding(["Shipping Lanes"])]), "hide the shipping lanes", FOUND_TICKET, MAP)
    understood = "hide the wind farms as well as the shipping lanes"
    fake = Fake([answer_hiding(["Wind Farms"], follows=1, understood=understood)])
    result = run_map_turn(monkeypatch, fake, "and the wind farms too", FOUND_TICKET, MAP)

    assert result["kind"] == "follow-up"
    assert result["turn"] == 2
    assert result["follows"] == 1
    assert result["understood"] == understood
    assert result["operations"] == [{"action": "hide", "layers": ["Wind Farms"]}]


def test_a_follow_up_of_a_turn_that_has_not_happened_is_not_one(monkeypatch):
    fake = Fake([answer_hiding(["Wind Farms"], follows=5, understood="hide the wind farms")])
    result = run_map_turn(monkeypatch, fake, "and the wind farms", FOUND_TICKET, MAP)
    assert result["follows"] is None
    assert result["kind"] == "done"


def test_a_measure_of_two_found_layers_goes_to_the_model_and_the_caller(monkeypatch):
    fake = Fake([{"action": "measure", "op": "overlap", "a": "E4", "b": "g7"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "About 56 km² of them."}])
    result = run_turn(monkeypatch, fake, "how much of the wind farms lies in the cables", FOUND_TICKET)

    assert fake.measures == [{"op": "overlap", "a": {"source": "emodnet", "name": "windfarmspoly"},
                              "b": {"source": "geoserver", "name": CABLES["name"]}, "others": [], "region": REGION,
                              "field": "", "name": "", "order": "", "count": None}]
    assert result["kind"] == "measured"
    assert result["operations"] == []
    assert result["reply"] == "About 56 km² of them."
    measured = result["measures"][0]
    assert measured == {"ok": True, "op": "overlap", "a": "Wind Farms (Polygons)", "b": CABLES["spoken"],
                        "value": 55.62, "unit": "km²", "line": OVERLAP_ANSWER["line"],
                        "details": ["Princess Elisabeth Zone"], "working": "", "took_ms": measured["took_ms"]}
    assert "Your measure gave: " + OVERLAP_ANSWER["line"] in fake.messages[1]
    kept = STORE["k1"]
    assert kept["changes"] == []
    assert "Your measure gave: " + OVERLAP_ANSWER["line"] in conversation.history_lines(kept["history"])


def test_a_measure_of_found_layers_tells_the_model_it_was_the_online_layer(monkeypatch):
    fake = Fake([{"action": "measure", "op": "overlap", "a": "E4", "b": "G7"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "About 56 km²."}])
    run_turn(monkeypatch, fake, "how much of the wind farms lies in the cables", FOUND_TICKET)
    assert "measured on the online layer from EMODnet and team GeoServer" in fake.messages[1]


def test_a_measure_of_a_map_layer_and_a_found_layer_sends_both(monkeypatch):
    fake = Fake([{"action": "measure", "op": "overlap", "a": "Bathymetry", "b": "E4"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "About 56 km²."}])
    run_turn(monkeypatch, fake, "how much of the bathymetry lies in the wind farms", FOUND_TICKET)
    assert fake.measures[0]["a"] == {"map_name": "Bathymetry"}
    assert fake.measures[0]["b"] == {"source": "emodnet", "name": "windfarmspoly"}


def test_a_measure_answered_without_a_reply_shows_its_line(monkeypatch):
    count = {"op": "count", "value": 4, "unit": "shapes", "line": "4 wind farms lie in the region.", "details": []}
    fake = Fake([{"action": "measure", "op": "count", "a": "E4"},
                 {"action": "answer", "operations": [], "layers": [], "reply": ""}], measure_answer=count)
    result = run_turn(monkeypatch, fake, "how many wind farms", FOUND_TICKET)

    assert fake.measures[0]["b"] is None
    assert result["reply"] == "4 wind farms lie in the region."


def test_a_measure_of_an_id_nobody_found_is_sent_back_to_the_model(monkeypatch):
    fake = Fake([{"action": "measure", "op": "count", "a": "E999"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "I need to search first."}])
    result = run_turn(monkeypatch, fake, "how many layer E999", FOUND_TICKET)

    assert fake.measures == []
    assert result["measures"] == []
    assert result["problems"] == ["the model asked to measure E999, which is not on the map and no search found"]
    assert "No search in this conversation found a layer with the id E999" in fake.messages[1]


def test_a_measure_of_two_layers_with_one_named_is_sent_back(monkeypatch):
    fake = Fake([{"action": "measure", "op": "distance", "a": "E4"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "Which layer?"}])
    run_turn(monkeypatch, fake, "how far are the wind farms", FOUND_TICKET)

    assert fake.measures == []
    assert "needs two layers" in fake.messages[1]


def test_a_refused_measure_passes_its_sentence_on(monkeypatch):
    sentence = "Nothing from Wind Farms (Polygons) lies in this region."
    fake = Fake([{"action": "measure", "op": "area", "a": "E4"},
                 {"action": "answer", "operations": [], "layers": [], "reply": ""}],
                measure_status=422, measure_answer={"error": sentence})
    result = run_turn(monkeypatch, fake, "how big are the wind farms", FOUND_TICKET)

    measured = result["measures"][0]
    assert measured["ok"] is False
    assert measured["value"] is None
    assert measured["line"] == "Not measured. " + sentence
    assert "Your measure gave: Not measured. " + sentence in fake.messages[1]
    assert result["reply"] == measured["line"]


def test_the_measure_time_is_not_counted_as_the_model_time(monkeypatch):
    app_module = load_interface_app()

    async def fake_turn(sentence, map_layers, ticket, region, region_problem, shown=None, mode="group", speaker="", session=None):
        await asyncio.sleep(0.3)
        measured = conversation.measure_result("count", ["Wind Farms"], 200, {"line": "4.", "value": 4}, 250)
        return {"operations": [], "picks": {"geoserver": [], "emodnet": []}, "reply": "4.", "downloads": [],
                "measures": [measured], "searches": [], "conversation": ticket, "problems": []}

    monkeypatch.setattr(app_module.conversation, "turn", fake_turn)
    response = TestClient(app_module.app).post("/voice", data={"text": "how many wind farms"})
    timings = response.json()["timings_ms"]
    assert timings["measure"] == 250
    assert 0 <= timings["llm"] < 250


def test_a_layer_on_the_map_is_measured_by_its_name_without_a_search(monkeypatch):
    STORE.clear()
    fake = Fake([
        {"action": "measure", "op": "against", "a": "wind farms"},
        {"action": "answer", "operations": [], "layers": [], "reply": "Done."},
    ])
    result = run_map_turn(monkeypatch, fake, "check the wind farms against everything", {}, [])

    assert fake.searches == []
    assert fake.measures[0]["a"] == {"map_name": "Wind Farms"}
    assert fake.measures[0]["others"] == [{"map_name": "Bathymetry"}, {"map_name": "Shipping Lanes"}]
    assert result["measures"][0]["ok"] is True


def test_a_measure_of_a_table_layer_sends_its_own_shapes_and_says_so(monkeypatch):
    fake = Fake([{"action": "measure", "op": "area", "a": "Bathymetry"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "About 12 km² on the table."}])
    fake.host_layers[1] = {"id": 1, "kind": "Vector", "name": "Bathymetry", "tags": ["Polygon"], "types": [],
                           "data": {"objects": [{"points": [[0, 0], [10, 0], [10, 10]], "types": [0]}]}}

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    session = {"host": "10.0.0.5", "table": [{"id": 1, "name": "Bathymetry"}]}
    asyncio.run(conversation.turn("how big is the bathymetry", ["Bathymetry"], {}, None, "", None, "group", "Anna",
                                  session))
    sent = fake.measures[0]["a"]
    assert sent["map_name"] == "Bathymetry"
    assert sent["geojson"]["features"][0]["geometry"]["type"] == "Polygon"
    assert "Bathymetry was measured on its own data on the table" in fake.messages[1]


def test_a_download_with_a_session_uploads_to_that_host(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}])

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    session = {"host": "10.0.0.5", "table": []}
    result = asyncio.run(conversation.turn("download the first one", ["Bathymetry"], STORE["k1"], None, "", None,
                                           "group", "Anna", session))
    assert fake.uploads[0]["host"] == "10.0.0.5"
    assert fake.uploads[0]["params"]["crs"] == "dataset"
    assert result["downloads"][0]["line"].endswith("turn it on in the layer menu under Other.")


def test_a_download_the_host_refuses_says_it_is_not_on_the_map(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}])
    fake.host_status = 503

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    result = asyncio.run(conversation.turn("download the first one", ["Bathymetry"], STORE["k1"], None, "", None,
                                           "group", "Anna", {"host": "10.0.0.5", "table": []}))
    assert "It could not be put on the map: the session host answered 503" in result["downloads"][0]["line"]
    assert result["downloads"][0]["ok"] is True


def test_a_mixed_layer_goes_on_the_map_as_one_layer_per_geometry(monkeypatch):
    mixed = dict(SHAPES_ANSWER)
    mixed["more_layers"] = [{"name": "Wind Farms (Polygons) (EMODnet) (lines)", "short": "x", "tags": ["Line"],
                             "types": [], "data": [{"points": [[0, 0], [1, 1]], "types": [0]}]}]
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}], download_answer=mixed)

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    result = asyncio.run(conversation.turn("download the first one", ["Bathymetry"], STORE["k1"], None, "", None,
                                           "group", "Anna", {"host": "10.0.0.5", "table": []}))
    names = [upload["params"]["name"] for upload in fake.uploads]
    assert names == ["Wind Farms (Polygons)", "Wind Farms (Polygons) (EMODnet) (lines)"]
    assert fake.uploads[1]["body"]["features"][0]["geometry"]["type"] == "LineString"
    assert "(lines): It is on the map for everyone" in result["downloads"][0]["line"]


def test_undo_right_after_a_download_hides_the_new_layer_and_says_it_cannot_be_deleted(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}])

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    session = {"host": "10.0.0.5", "table": []}
    first = asyncio.run(conversation.turn("download the first one", ["Bathymetry"], STORE["k1"], None, "", None,
                                          "group", "Anna", session))
    change = first["state"]["changes"][-1]
    assert change["added"] == ["Wind Farms (Polygons)"]

    fake.model_replies = [{"action": "undo", "reply": ""}]
    layers = ["Bathymetry", "Wind Farms (Polygons)"]
    second = asyncio.run(conversation.turn("undo that", layers, first["state"], None, "", ["Bathymetry", "Wind Farms (Polygons)"],
                                           "group", "Anna", session))
    assert second["operations"] == [{"action": "hide", "layers": ["Wind Farms (Polygons)"]}]
    assert second["reply"].startswith("Your layer from turn 1 is hidden: Wind Farms (Polygons).")
    assert "cannot be deleted from the session yet" in second["reply"]


def test_a_download_the_table_already_has_records_nothing_to_undo(monkeypatch):
    fake = Fake([{"action": "download", "id": "E4", "reply": ""}])

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
    session = {"host": "10.0.0.5", "table": [{"id": 3, "name": "Wind Farms (Polygons)"}]}
    result = asyncio.run(conversation.turn("download the first one", ["Bathymetry"], STORE["k1"], None, "", None,
                                           "group", "Anna", session))
    assert result["state"]["changes"] == []
    assert fake.uploads == []
