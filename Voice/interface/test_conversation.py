"""Tests for conversation.py: downloads, measures, undo, confirm and uploads, through whole turns against a Fake.

    python -m pytest Voice/interface
"""

import asyncio
import importlib.util
import json

import pytest
from fastapi.testclient import TestClient

import conversation
from chatkit import (ANSWER, BELGIAN_BOX, CABLES, DOWNLOAD_E4, HERE, MAP_LAYERS, OVERLAP_ANSWER, SHAPES_ANSWER,
                      UNDO, WIND_FARMS, YES, Fake, hide)

GROUP_ANSWER = {
    "kind": "group", "source": "geoserver", "name": CABLES["name"], "title": "Telecom Cables 2026",
    "features": 120, "objects": 130, "skipped": 0, "geometry": "lines", "colours": "one per member", "held_back": "",
    "members": [{"title": "a", "objects": 0}, {"title": "b", "objects": 100}, {"title": "c", "objects": 30}],
    "skipped_members": [], "layer": {"name": "Telecom Cables", "data": [{"points": [[5, 6]], "types": [0]}]},
}
PICTURE_ANSWER = {
    "kind": "picture", "source": "geoserver", "name": "northsee:NS_Bathymetry_Raster", "title": "Bathymetry Raster",
    "key": "geoserver_bathymetry", "width": 1024, "height": 939, "bytes": 50000, "png_base64": "iVBORw0KGgoAAAANSU",
    "layer": {"name": "Bathymetry", "data": "Rastermaps/geoserver_bathymetry.png"},
}
RESULT_FIELDS = {"ok", "source", "name", "title", "kind", "features", "objects", "line", "took_ms"}
HIDE_ALL = hide(MAP_LAYERS)


def assert_no_layer_inside(result: dict) -> None:
    """A download result holds counts and one line, never the layer itself."""
    assert set(result) == RESULT_FIELDS
    text = json.dumps(result)
    for field in ("layer", "png_base64", "data", "points", "members", "colours"):
        assert '"' + field + '"' not in text


@pytest.mark.parametrize("layer, answer, objects", [
    (WIND_FARMS, SHAPES_ANSWER, 51),
    (CABLES, GROUP_ANSWER, 130),
    (CABLES, PICTURE_ANSWER, 0),
])
def test_download_result(layer, answer, objects):
    result = conversation.download_result(layer, 200, answer, 900)
    assert result["ok"] is True
    assert result["kind"] == answer["kind"]
    assert result["objects"] == objects
    assert answer["title"] in result["line"]
    assert_no_layer_inside(result)


@pytest.mark.parametrize("status, answer, said", [
    (422, {"error": "Nothing lies in this region."}, "Nothing lies in this region."),
    (500, {}, "HTTP 500"),
])
def test_download_result_refused(status, answer, said):
    result = conversation.download_result(WIND_FARMS, status, answer, 300)
    assert result["ok"] is False
    assert result["kind"] == ""
    assert said in result["line"]
    assert_no_layer_inside(result)


@pytest.mark.parametrize("region, sent", [
    ([3800000.0, 3140000.0, 3900000.0, 3200000.0], [3800000.0, 3140000.0, 3900000.0, 3200000.0]),
    (None, BELGIAN_BOX),
])
def test_download_found_layer(say, found, region, sent):
    fake = Fake([DOWNLOAD_E4])
    asked = say(fake, "download the first one", found, region=region)
    assert asked["kind"] == "confirm"
    assert fake.downloads == []

    fake_yes = Fake([YES])
    result = say(fake_yes, "yes", asked["state"], region=region)
    assert fake_yes.downloads == [{"source": "emodnet", "name": "windfarmspoly", "region": sent}]
    download = result["downloads"][0]
    assert download["ok"] is True
    assert result["reply"] == download["line"]
    assert result["operations"] == []
    assert result["state"]["found"] == ["E4", "G7"]
    assert "Your download gave: " + download["line"] in result["state"]["history"][-1]["text"]


def test_one_shot_download_searches_first(say):
    fake = Fake([{"action": "search", "query": "wind farms"}, {"action": "download", "id": "e4", "reply": ""}])
    asked = say(fake, "download the wind farms")

    assert fake.searches == ["wind farms"]
    assert asked["kind"] == "confirm"
    assert fake.downloads == []
    results = asked["searches"][0]["results"]
    assert results["emodnet"][0]["id"] == "E4"
    assert results["geoserver"][0]["id"] == "G7"

    fake_yes = Fake([YES])
    result = say(fake_yes, "yes", asked["state"])
    assert fake_yes.downloads[0]["name"] == "windfarmspoly"
    assert result["downloads"][0]["ok"] is True


@pytest.mark.parametrize("options, layer_id, source, said", [
    ({"download_status": 422, "download_answer": {"error": "Nothing lies here."}}, "E4", "emodnet", "Nothing lies here."),
    ({"download_fails": True}, "G7", "geoserver", "did not finish"),
    ({"download_delay": 1}, "E4", "emodnet", "took longer than"),
    ({"version": "v2"}, "E4", "emodnet", "has changed"),
    ({"lookup_status": 503}, "E4", "emodnet", "could not look it up"),
    ({"download_answer": {"kind": "shapes"}}, "E4", "emodnet", "came back without its counts"),
    ({}, "G99", "geoserver", "has no layer G99"),
])
def test_download_failure_is_a_result(say, found, monkeypatch, options, layer_id, source, said):
    monkeypatch.setattr(conversation, "DOWNLOAD_DEADLINE", 0.2)
    found["found"].append("G99")
    asked = say(Fake([{"action": "download", "id": layer_id, "reply": "Downloading."}]), "download the first one", found)
    result = say(Fake([YES], **options), "yes", asked["state"])

    download = result["downloads"][0]
    assert download["ok"] is False
    assert download["source"] == source
    assert said in download["line"]
    assert result["reply"] == download["line"]


@pytest.mark.parametrize("region_problem, downloaded", [("", True), ("region must be 4 numbers", False)])
def test_download_with_operations(say, found, region_problem, downloaded):
    step = {"action": "download", "id": "E4", "operations": [{"action": "hide", "layers": ["bathymetry"]}],
            "reply": ""}
    asked = say(Fake([step]), "hide bathymetry and download the first one", found, region_problem=region_problem)
    assert asked["kind"] == "confirm"
    fake_yes = Fake([YES])
    result = say(fake_yes, "yes", asked["state"], region_problem=region_problem)

    assert result["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]
    assert result["downloads"][0]["ok"] is downloaded
    assert len(fake_yes.downloads) == int(downloaded)


@pytest.mark.parametrize("step, sentence, told, problem", [
    ({"action": "download", "id": "E999", "reply": ""}, "download layer E999", "No search in this conversation found",
     "which no search in this conversation found"),
    ({"action": "measure", "op": "count", "a": "E999"}, "how many layer E999", "a layer with the id E999",
     "not on the map and no search found"),
    ({"action": "measure", "op": "distance", "a": "E4"}, "how far are the wind farms", "needs two layers", ""),
    (YES, "yes", conversation.NOTHING_WAITING, ""),
])
def test_sent_back_to_the_model(say, found, step, sentence, told, problem):
    fake = Fake([step, ANSWER])
    result = say(fake, sentence, found, speaker="Anna")

    assert told in fake.messages[1]
    assert problem in " ".join(result["problems"])
    assert fake.downloads == []
    assert fake.measures == []
    assert fake.plans == []
    assert result["operations"] == []
    assert result["reply"] == "Done."


def test_search_and_answer(say):
    fake = Fake([{"action": "search", "query": "wind farms"}, {"action": "answer", "operations": [], "layers": ["E4"],
                                                               "reply": "I found wind farms."}])
    result = say(fake, "find wind farms")

    assert "The conversation so far" not in fake.messages[0]
    assert fake.downloads == []
    assert result["reply"] == "I found wind farms."
    assert result["picks"]["emodnet"][0]["name"] == "windfarmspoly"
    assert result["state"]["found"] == ["G7", "E4"]
    assert len(result["state"]["history"]) == 4


def test_history_reaches_the_model(say, found):
    asked = say(Fake([DOWNLOAD_E4]), "download the first one", found)
    first = say(Fake([YES]), "yes", asked["state"])
    fake = Fake([ANSWER])
    say(fake, "did that work?", first["state"])

    message = fake.messages[0]
    assert "Your download gave: " + first["downloads"][0]["line"] in message
    assert "E4: Wind Farms (Polygons)" in message
    assert message.index("find wind farms") < message.index("download the first one") < message.index("did that")


def test_search_results_say_which_layers_have_a_description():
    layer = {"id": "E204", "spoken": "Wind Farms", "group": "Human activities", "meaning": 0.77, "on_map": "yes",
             "has_description": True}
    found = {"query": "wind farms", "nothing_close": False, "results": {"geoserver": [], "emodnet": [layer]}}
    assert "E204: Wind Farms (Human activities)" in conversation.results_message(found)
    assert "description: yes" in conversation.results_message(found)
    assert conversation.search_results(found)["emodnet"][0]["has_description"] is True


def test_a_broken_state_starts_empty():
    state = conversation.state_from({"history": "not a list", "turn": "seven", "found": ["E4"]})
    assert state["history"] == []
    assert state["turn"] == 0
    assert state["found"] == ["E4"]


@pytest.mark.parametrize("reply, problem", [
    ({"not": "a step"}, ""),
    ({"action": "download", "id": "E9999", "reply": ""}, "never answered"),
])
def test_a_turn_without_a_step(say, found, reply, problem):
    fake = Fake([reply] * conversation.MAX_STEPS_PER_TURN)
    result = say(fake, "download layer E9999", found)

    assert result["reply"] == conversation.NO_STEP_REPLY
    assert result["downloads"] == []
    assert fake.downloads == []
    assert problem in result["problems"][-1]


NO_PICKS = {"geoserver": [], "emodnet": []}


def load_interface_app():
    """The interface's app.py under its own name, because the search service also has an app.py."""
    spec = importlib.util.spec_from_file_location("interface_app", HERE / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("region, sent, problem", [
    ("1,2,3", None, "region must be"),
    ("nan,1,2,3", None, "region must be"),
    ("10,0,5,5", None, "region must be"),
    ("a,b,c,d", None, "region must be"),
    ("1,2,3,4", [1.0, 2.0, 3.0, 4.0], ""),
])
def test_voice_reads_the_region(monkeypatch, region, sent, problem):
    app_module = load_interface_app()
    calls = []

    async def fake_turn(sentence, map_layers, state, region, region_problem, *rest):
        calls.append({"region": region, "problem": region_problem})
        return {"operations": [], "picks": NO_PICKS, "reply": "", "downloads": [], "searches": []}

    monkeypatch.setattr(app_module.conversation, "turn", fake_turn)
    response = TestClient(app_module.app).post("/voice", data={"text": "hide bathymetry", "region": region})

    assert response.status_code == 200
    assert calls[0]["region"] == sent
    assert problem in calls[0]["problem"]


@pytest.mark.parametrize("kind", ["download", "measure"])
def test_service_time_is_not_model_time(monkeypatch, kind):
    app_module = load_interface_app()

    async def fake_turn(*args):
        await asyncio.sleep(0.3)
        result = {"operations": [], "picks": NO_PICKS, "reply": "", "downloads": [], "measures": [], "searches": []}
        if kind == "download":
            result["downloads"].append(conversation.download_result(WIND_FARMS, 200, SHAPES_ANSWER, 250))
        else:
            result["measures"].append(conversation.measure_result("count", ["Wind Farms"], 200, {"line": "4.", "value": 4}, 250))
        return result

    monkeypatch.setattr(app_module.conversation, "turn", fake_turn)
    timings = TestClient(app_module.app).post("/voice", data={"text": "go"}).json()["timings_ms"]
    assert timings[kind] == 250
    assert 0 <= timings["llm"] < 250


@pytest.mark.parametrize("operations, shown, reverse", [
    ([{"action": "hide", "layers": ["Bathymetry", "Cables"]}], ["Bathymetry"],
     [{"action": "show", "layers": ["Bathymetry"]}]),
    ([{"action": "show", "layers": ["Bathymetry", "Cables"]}], ["Bathymetry"],
     [{"action": "hide", "layers": ["Cables"]}]),
    ([{"action": "toggle", "layers": ["Bathymetry", "Cables"]}], ["Bathymetry"],
     [{"action": "show", "layers": ["Bathymetry"]}, {"action": "hide", "layers": ["Cables"]}]),
    ([{"action": "hide", "layers": ["Bathymetry"]}, {"action": "show", "layers": ["Cables"]}], None,
     [{"action": "show", "layers": ["Bathymetry"]}, {"action": "hide", "layers": ["Cables"]}]),
    ([{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": "#FF0400", "name": "red"}], ["Cables"],
     []),
])
def test_reverse_of(operations, shown, reverse):
    assert conversation.reverse_of(operations, shown) == reverse


def test_undo(say):
    first = say(Fake([hide(["Bathymetry", "Wind Farms"])]), "hide bathymetry and the wind farms", shown=["Bathymetry"])
    second = say(Fake([hide(["Cables"])]), "hide the cables", first["state"], shown=["Cables"])

    fake = Fake([{"action": "undo", "turn": 1, "reply": ""}])
    undone = say(fake, "undo the first one", second["state"], shown=[])
    assert "Turn 1 changed the map" in fake.messages[0]
    assert undone["kind"] == "undone"
    assert undone["operations"] == [{"action": "show", "layers": ["Bathymetry"]}]
    assert "turn 1" in undone["reply"]
    assert [change["turn"] for change in undone["state"]["changes"]] == [2]

    latest = say(Fake([UNDO]), "undo that", undone["state"], shown=[])
    assert latest["operations"] == [{"action": "show", "layers": ["Cables"]}]

    nothing = say(Fake([UNDO]), "undo that", latest["state"], shown=["Bathymetry", "Cables"])
    assert nothing["operations"] == []
    assert nothing["reply"] == conversation.NOTHING_TO_UNDO


@pytest.mark.parametrize("step", [UNDO, {"action": "undo", "turn": 1, "reply": ""}])
def test_undo_with_nothing_to_undo(say, step):
    result = say(Fake([step]), "undo that", shown=[])
    assert result["operations"] == []
    assert result["reply"] == conversation.NOTHING_TO_UNDO


@pytest.mark.parametrize("step, kind", [
    (HIDE_ALL, "confirm"),
    (hide(["Bathymetry"], confirm=True), "confirm"),
    (hide(["Bathymetry", "Wind Farms"]), "done"),
])
def test_big_changes_wait_for_a_yes(say, step, kind):
    result = say(Fake([step]), "hide them", shown=MAP_LAYERS)
    assert result["kind"] == kind
    if kind == "confirm":
        assert result["operations"] == []
        assert result["state"]["waiting"]["operations"] == step["operations"]
        assert result["state"]["changes"] == []
    else:
        assert result["operations"] == step["operations"]


def test_yes_applies_the_waiting_change(say):
    asked = say(Fake([HIDE_ALL]), "hide everything", shown=MAP_LAYERS)
    fake = Fake([YES])
    left = ["Bathymetry", "Wind Farms", "Cables"]
    result = say(fake, "yeah go ahead", asked["state"], layers=left, shown=["Bathymetry", "Wind Farms"])

    assert "You asked to confirm" in fake.messages[0]
    assert result["kind"] == "confirmed"
    assert result["operations"] == [{"action": "hide", "layers": left}]
    assert result["state"]["waiting"] is None

    undone = say(Fake([UNDO]), "undo that", result["state"], shown=[])
    assert undone["operations"] == [{"action": "show", "layers": ["Bathymetry", "Wind Farms"]}]


@pytest.mark.parametrize("replies, kind, still_waiting", [
    ([{"action": "no", "reply": ""}], "cancelled", False),
    ([hide(["Shipping Lanes"])], "done", False),
    ([{"not": "a step"}, {"not": "a step"}], "failed", True),
])
def test_what_happens_to_a_waiting_change(say, replies, kind, still_waiting):
    asked = say(Fake([HIDE_ALL]), "hide everything", shown=MAP_LAYERS)
    result = say(Fake(replies), "hmm", asked["state"], shown=MAP_LAYERS)

    assert result["kind"] == kind
    assert (result["state"]["waiting"] is not None) is still_waiting
    for change in result["state"]["changes"]:
        assert change["did"] != HIDE_ALL["operations"]
    if not still_waiting:
        assert "was dropped" in result["state"]["history"][-1]["text"]


def test_an_ask_ends_the_turn_with_its_choices(say, found):
    step = {"action": "ask", "question": "Which cables: power or telecom?", "options": ["Power", "Telecom"]}
    result = say(Fake([step]), "show the cables", found)

    assert result["kind"] == "clarify"
    assert result["reply"] == step["question"]
    assert result["choices"] == ["Power", "Telecom"]
    assert result["operations"] == []


@pytest.mark.parametrize("follows, kind", [(1, "follow-up"), (5, "done")])
def test_follow_up(say, follows, kind):
    first = say(Fake([hide(["Shipping Lanes"])]), "hide the shipping lanes")
    step = hide(["Wind Farms"], follows=follows, understood="hide the wind farms as well")
    result = say(Fake([step]), "and the wind farms too", first["state"])

    assert result["kind"] == kind
    assert result["operations"] == [{"action": "hide", "layers": ["Wind Farms"]}]
    if kind == "follow-up":
        assert result["follows"] == 1
        assert result["understood"] == "hide the wind farms as well"
    else:
        assert result["follows"] is None


def test_measure(say, found):
    fake = Fake([{"action": "measure", "op": "overlap", "a": "E4", "b": "g7"},
                 {"action": "answer", "operations": [], "layers": [], "reply": "About 56 km²."}])
    result = say(fake, "how much of the wind farms lies in the cables", found)

    sent = fake.measures[0]
    assert sent["op"] == "overlap"
    assert sent["a"] == {"source": "emodnet", "name": "windfarmspoly"}
    assert sent["b"] == {"source": "geoserver", "name": CABLES["name"]}
    assert sent["region"] == BELGIAN_BOX
    assert result["kind"] == "measured"
    assert result["reply"] == "About 56 km²."
    measured = result["measures"][0]
    assert measured["ok"] is True
    assert measured["value"] == 55.62
    assert measured["unit"] == "km²"
    assert isinstance(measured["took_ms"], int)
    assert measured["took_ms"] >= 0
    assert "Your measure gave: " + OVERLAP_ANSWER["line"] in fake.messages[1]
    assert "measured on the online layer" in fake.messages[1]
    assert result["state"]["changes"] == []


@pytest.mark.parametrize("step, a, b, others", [
    ({"op": "overlap", "a": "Bathymetry", "b": "E4"}, {"map_name": "Bathymetry"},
     {"source": "emodnet", "name": "windfarmspoly"}, []),
    ({"op": "count", "a": "E4"}, {"source": "emodnet", "name": "windfarmspoly"}, None, []),
    ({"op": "against", "a": "wind farms"}, {"map_name": "Wind Farms"}, None,
     [{"map_name": "Bathymetry"}, {"map_name": "Shipping Lanes"}, {"map_name": "Cables"}]),
])
def test_measure_sends_the_layers(say, found, step, a, b, others):
    fake = Fake([dict(step, action="measure"), ANSWER])
    say(fake, "measure it", found)

    assert fake.searches == []
    assert fake.measures[0]["a"] == a
    assert fake.measures[0]["b"] == b
    assert fake.measures[0]["others"] == others


def test_measure_refused(say, found):
    fake = Fake([{"action": "measure", "op": "area", "a": "E4"}, dict(ANSWER, reply="")], measure_status=422,
                measure_answer={"error": "Nothing lies in this region."})
    result = say(fake, "how big are the wind farms", found)

    measured = result["measures"][0]
    assert measured["ok"] is False
    assert measured["value"] is None
    assert "Nothing lies in this region." in measured["line"]
    assert measured["line"] in fake.messages[1]
    assert result["reply"] == measured["line"]


def test_measure_survives_a_change_that_asks_first(say, found):
    fake = Fake([{"action": "measure", "op": "overlap", "a": "E4", "b": "G7"},
                 hide(["Bathymetry"], confirm=True, reply="About 56 km². Hidden.")])
    result = say(fake, "hide bathymetry and how much of the wind farms lies in the cables", found)

    assert result["kind"] == "confirm"
    assert result["operations"] == []
    assert result["reply"].startswith(OVERLAP_ANSWER["line"])


def test_measure_of_a_table_layer_sends_its_shapes(say):
    fake = Fake([{"action": "measure", "op": "area", "a": "Bathymetry"}, ANSWER])
    fake.host_layers[1] = {"id": 1, "kind": "Vector", "name": "Bathymetry", "tags": ["Polygon"], "types": [],
                           "data": {"objects": [{"points": [[0, 0], [10, 0], [10, 10]], "types": [0]}]}}
    session = {"host": "10.0.0.5", "table": [{"id": 1, "name": "Bathymetry"}]}
    say(fake, "how big is the bathymetry", session=session)

    sent = fake.measures[0]["a"]
    assert sent["map_name"] == "Bathymetry"
    assert sent["geojson"]["features"][0]["geometry"]["type"] == "Polygon"
    assert "measured on its own data on the table" in fake.messages[1]


def test_download_uploads_each_geometry_to_the_host(say, found):
    mixed = dict(SHAPES_ANSWER)
    mixed["more_layers"] = [{"name": "Wind Farms (lines)", "short": "x", "tags": ["Line"], "types": [],
                             "data": [{"points": [[0, 0], [1, 1]], "types": [0]}]}]
    asked = say(Fake([DOWNLOAD_E4]), "download the first one", found, session={"host": "10.0.0.5", "table": []})
    fake = Fake([YES], download_answer=mixed)
    result = say(fake, "yes", asked["state"], session={"host": "10.0.0.5", "table": []})

    assert [upload["host"] for upload in fake.uploads] == ["10.0.0.5", "10.0.0.5"]
    assert fake.uploads[0]["params"]["crs"] == "dataset"
    assert fake.uploads[0]["params"]["name"] == "Wind Farms (Polygons)"
    assert fake.uploads[1]["body"]["features"][0]["geometry"]["type"] == "LineString"
    assert result["state"]["changes"][-1]["added"] == ["Wind Farms (Polygons)", "x"]


def test_download_the_host_refuses(say, found):
    asked = say(Fake([DOWNLOAD_E4]), "download the first one", found, session={"host": "10.0.0.5", "table": []})
    fake = Fake([YES], host_status=503)
    result = say(fake, "yes", asked["state"], session={"host": "10.0.0.5", "table": []})

    download = result["downloads"][0]
    assert download["ok"] is True
    assert "could not be put on the map" in download["line"]
    assert "503" in download["line"]


def test_download_already_on_the_table(say, found):
    session = {"host": "10.0.0.5", "table": [{"id": 3, "name": "Wind Farms (Polygons)"}]}
    asked = say(Fake([DOWNLOAD_E4]), "download the first one", found, session=session)
    fake = Fake([YES])
    result = say(fake, "yes", asked["state"], session=session)

    assert fake.uploads == []
    assert result["state"]["changes"] == []


def test_undo_of_a_download_hides_the_new_layer(say, found):
    session = {"host": "10.0.0.5", "table": []}
    asked = say(Fake([DOWNLOAD_E4]), "download the first one", found, session=session)
    first = say(Fake([YES]), "yes", asked["state"], session=session)
    layers = MAP_LAYERS + ["Wind Farms (Polygons)"]
    second = say(Fake([UNDO]), "undo that", first["state"], layers=layers, shown=layers, session=session)

    assert second["operations"] == [{"action": "hide", "layers": ["Wind Farms (Polygons)"]}]
    assert "cannot be deleted" in second["reply"]


def test_measure_scene_layer_from_table_not_in_map_layers(say):
    session = {
        "host": "10.0.0.5",
        "table": [
            {"id": 3, "name": "Bathymetry", "shown": True, "types": []},
            {"id": -1, "name": "Drawings", "scene": True, "types": [{"name": "Red", "colour": ""}]},
        ],
    }
    fake = Fake([
        {"action": "measure", "op": "count", "a": "Drawings"},
        {"action": "answer", "operations": [], "layers": [], "reply": "There are 2 drawings."},
    ])
    fake.host_layers[-1] = {
        "id": -1, "kind": "Vector", "name": "Drawings", "tags": ["Line"], "types": [],
        "data": {"objects": [{"points": [[0, 0], [10, 0]], "types": [0]}]},
    }
    result = say(fake, "how many drawings are there", layers=["Bathymetry"], session=session)

    assert result["kind"] == "measured"
    assert len(result["measures"]) == 1
    assert fake.measures[0]["a"]["map_name"] == "Drawings"
