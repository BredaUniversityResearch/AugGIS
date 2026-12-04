"""Tests for session_api.py, the helper's calls to the session host's layer API. httpx.MockTransport stands in
for the host.

    python -m pytest Voice/interface
"""

import asyncio
import json
import os
import re

import httpx
import pytest

import conversation
import session_api
from chatkit import REAL_CLIENT

WIND_FARMS = {
    "id": 3, "kind": "Vector", "name": "Wind Farms", "short": "WF", "tags": ["Polygon"],
    "types": [{"name": "Production"}, {"name": "Planned"}],
    "data": {"objects": [
        {"points": [[0, 0], [1000, 0], [1000, 1000]], "types": [1], "metadata": {"NAME": "Borssele"}},
        {"points": [[2000, 2000], [3000, 2000], [3000, 3000]], "types": [0], "metadata": None},
    ]},
    "assets": [],
}
DEPTH = {
    "id": 4, "kind": "Raster", "name": "Depth", "short": "D", "tags": ["Bathymetry"], "types": None,
    "data": {"coordinate0": [0, 0], "coordinate1": [10, 10]},
    "assets": [{"key": "raster", "contentType": "image/png", "length": 8}],
}
PNG = b"\x89PNG\r\n\x1a\nfake"
REFUSAL = "The file contains no geometry."

# The real pen palette (Assets/MSP/ScriptableObjects/ToolStation/PenColorPalette.asset) as Unity writes it.
PEN_TYPES = [{"name": "Red", "colour": "#FF0400FF"}, {"name": "Green", "colour": "#3AFF00FF"},
             {"name": "Blue", "colour": "#1300FFFF"}, {"name": "Black", "colour": "#0A0A0AFF"},
             {"name": "Magenta", "colour": "#FF00FAFF"}, {"name": "Yellow", "colour": "#FFFE02FF"},
             {"name": "White", "colour": "#FFFFFFFF"}, {"name": "Other"}]
PALETTE_ASSET = os.path.join(os.path.dirname(__file__), "..", "..", "Assets", "MSP", "ScriptableObjects", "ToolStation",
                             "PenColorPalette.asset")
DRAWING = {"id": -1, "kind": "Vector", "name": "Drawing", "tags": ["Line", "Drawing"], "types": PEN_TYPES,
           "data": {"objects": [{"points": [[0, 0], [500, 0], [500, 800]], "types": [0],
                                 "metadata": {"colour": "#FF0400FF", "width": 0.004, "closed": False}}]}}
DRAWING_AREAS = {"id": -3, "kind": "Vector", "name": "Drawing areas", "tags": ["Polygon", "Drawing"], "types": PEN_TYPES,
                 "data": {"objects": [{"points": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]], "types": [2],
                                       "metadata": {"colour": "#1300FFFF", "width": 0.004, "closed": True}}]}}
PLACED_TOOLS = {"id": -2, "kind": "Vector", "name": "Placed tools", "tags": ["Point", "Placeable"],
                "types": [{"name": "WindTurbinePawn"}],
                "data": {"objects": [{"points": [[2500, 2500]], "types": [0], "metadata": {"entry": "WindTurbinePawn"}}]}}

SESSION = {"host": "192.168.1.20", "table": [{"id": 3, "name": "Wind Farms"}, {"id": 4, "name": "Depth"},
                                             {"id": 99, "name": "Gone"}]}
SCENE_SESSION = {"host": "192.168.1.20", "table": [{"id": 3, "name": "Wind Farms"}, {"id": -1, "name": "Drawing"},
                                                   {"id": -3, "name": "Drawing areas"},
                                                   {"id": -2, "name": "Placed tools"}]}
ENTRY = {"name": "Wind Farms (Polygons) (EMODnet)", "short": "Wind Farms (Polygons) (EMODnet)", "tags": ["Polygon"],
         "types": [{"name": "Production"}], "data": [{"points": [[0, 0], [5, 0], [5, 5]], "types": [0]}]}


class Host:
    """A fake session host: GET /layers, GET /layers/{id}, POST /layers."""

    def __init__(self):
        self.status = 200
        self.reachable = True
        self.timeout_writes = False
        self.layers = {3: WIND_FARMS, 4: DEPTH}
        self.uploads: list[dict] = []
        self.hosts_asked: list[str] = []
        self.next_id = 100

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.hosts_asked.append(request.url.host)
        if not self.reachable:
            raise httpx.ConnectError("refused", request=request)
        if request.method == "POST":
            if self.timeout_writes:
                raise httpx.ReadTimeout("timed out after store", request=request)
            return self.store(request)
        if request.url.path == "/layers":
            entries = [{"id": k, "name": v.get("name", ""), "short": v.get("short", "")}
                       for k, v in self.layers.items()]
            return httpx.Response(200, json=entries)
        last = request.url.path.rsplit("/", 1)[-1]
        if not re.fullmatch(r"-?\d+", last):
            return httpx.Response(200, content=PNG)
        layer_id = int(last)
        if layer_id not in self.layers:
            return httpx.Response(404, text="Layer not found")
        return httpx.Response(200, json=self.layers[layer_id])

    def store(self, request: httpx.Request) -> httpx.Response:
        self.uploads.append({"params": dict(request.url.params), "type": request.headers["content-type"],
                             "body": json.loads(request.content)})
        if self.status != 200:
            return httpx.Response(self.status, text=REFUSAL)
        stored_id = self.next_id
        self.next_id += 1
        self.layers[stored_id] = {"id": stored_id, "kind": "Vector", "name": request.url.params["name"],
                                  "tags": ["Polygon"], "data": {"objects": []}}
        return httpx.Response(200, json={"stored": True, "layerId": stored_id})


@pytest.fixture
def host(monkeypatch):
    fake = Host()

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(session_api.httpx, "AsyncClient", fake_client)
    return fake


@pytest.fixture
def scene(host):
    host.layers[-1] = DRAWING
    host.layers[-3] = DRAWING_AREAS
    host.layers[-2] = PLACED_TOOLS
    return host


def run(call):
    return asyncio.run(call)


def test_parse_session_keeps_well_formed_layers_and_their_types():
    fields = {"polygonColor": "#FF0400", "lineColor": "#000000", "pointColor": None, "colour": None}
    types = [{"name": " Planned ", "colour": "#FF0400", "fields": fields}, {"name": "Built", "fields": {"texture": "x"}},
             {"colour": "#000000"}, "junk"]
    table = json.dumps([{"id": 3, "name": " Wind Farms ", "types": types}, {"id": "x", "name": "Bad id"}, {"id": 5},
                        "junk", {"id": 6, "name": "Depth"}])
    session = session_api.parse_session(" 10.0.0.2 ", table)

    assert session["host"] == "10.0.0.2"
    assert session["table"][1] == {"id": 6, "name": "Depth", "types": []}
    assert len(session["table"]) == 2
    assert session["table"][0]["name"] == "Wind Farms"
    assert session["table"][0]["types"] == [{"name": "Planned", "colour": "#FF0400", "fields": fields},
                                            {"name": "Built", "colour": ""}]


@pytest.mark.parametrize("host_text, table, kept_host", [
    ("", "not json", ""),
    ("", '{"a": 1}', ""),
    ("", "", ""),
    ("8.8.8.8", "[]", ""),
    ("evil.example.com", "[]", ""),
    ("192.168.1.20", "[]", "192.168.1.20"),
    ("10.0.0.5", "[]", "10.0.0.5"),
    ("127.0.0.1", "[]", "127.0.0.1"),
])
def test_parse_session_keeps_only_a_local_host(host_text, table, kept_host):
    assert session_api.parse_session(host_text, table) == {"host": kept_host, "table": []}


def test_manifest_to_geojson():
    collection = session_api.manifest_to_geojson(WIND_FARMS)
    assert len(collection["features"]) == 2
    assert collection["features"][0]["properties"] == {"NAME": "Borssele", "auggis_type": "Planned"}
    assert collection["features"][0]["geometry"]["coordinates"][0][-1] == [0, 0]
    assert session_api.manifest_to_geojson(DEPTH) is None


def test_scene_layers_carry_types_from_table_and_skip_recolouring():
    table = json.dumps([
        {"id": 3, "name": "Wind Farms", "shown": True, "types": [{"name": "Planned", "colour": "#FF0400"}]},
        {"id": -2, "name": "Placed tools", "types": [{"name": "MapPawn(Clone)"}]},
    ])
    session = session_api.parse_session("192.168.1.20", table)

    assert session["table"][0]["shown"] is True
    assert session["table"][1]["scene"] is True
    assert session["table"][1]["types"] == [{"name": "MapPawn(Clone)", "colour": ""}]
    assert "MapPawn(Clone)" in conversation.types_section(session["table"])
    assert "Placed tools" not in conversation.table_types(session["table"])


@pytest.mark.parametrize("session, name, geometry, properties", [
    (SESSION, "wind farms", "Polygon", {"auggis_type": "Planned"}),
    (SCENE_SESSION, "Drawing", "LineString", {"auggis_type": "Red", "auggis_colour": "#FF0400FF"}),
    (SCENE_SESSION, "Drawing areas", "Polygon", {"auggis_type": "Blue"}),
    (SCENE_SESSION, "placed tools", "Point", {"auggis_type": "WindTurbinePawn"}),
])
def test_table_geojson(scene, session, name, geometry, properties):
    collection = run(session_api.table_geojson(session, name))
    feature = collection["features"][0]
    assert feature["geometry"]["type"] == geometry
    for key, value in properties.items():
        assert feature["properties"][key] == value


@pytest.mark.parametrize("session, name", [
    (SESSION, "Shipping"),
    (SESSION, "Gone"),
    (SESSION, "Depth"),
    (SCENE_SESSION, "Drawing"),
])
def test_table_geojson_without_shapes_is_none(host, session, name):
    assert run(session_api.table_geojson(session, name)) is None


def test_unreachable_host_tries_the_docker_host_then_gives_none(host):
    host.reachable = False
    assert run(session_api.table_geojson(SESSION, "Wind Farms")) is None
    assert host.hosts_asked == ["192.168.1.20", "host.docker.internal"]
    assert session_api.addresses("") == ["http://host.docker.internal:50124"]


def test_upload_sends_geojson_in_the_maps_coordinates(host):
    uploaded = run(session_api.upload_layer(SESSION, ENTRY))
    assert uploaded["name"] == ENTRY["short"]
    upload = host.uploads[0]
    assert upload["params"] == {"name": ENTRY["name"], "short": ENTRY["short"], "tags": "Downloaded",
                                "crs": "dataset", "typeProperty": "auggis_type"}
    assert upload["type"] == "application/geo+json"
    assert upload["body"]["features"][0]["properties"]["auggis_type"] == "Production"


@pytest.mark.parametrize("status, reachable, said", [
    (400, True, ["400", REFUSAL]),
    (200, False, ["did not answer", "192.168.1.20"]),
])
def test_upload_that_fails_says_why(host, status, reachable, said):
    host.status = status
    host.reachable = reachable
    uploaded = run(session_api.upload_layer(SESSION, ENTRY))
    assert uploaded["name"] == ""
    assert uploaded["line"].startswith("It could not be put on the map")
    for part in said:
        assert part in uploaded["line"]


def test_a_download_is_uploaded_once(host):
    on_table = {"host": "192.168.1.20", "table": [{"id": 7, "name": ENTRY["name"]}]}
    assert run(session_api.upload_download(on_table, ENTRY))["name"] == ""
    assert host.uploads == []

    first = run(session_api.upload_download(SESSION, ENTRY))
    again = run(session_api.upload_download(SESSION, ENTRY))
    assert first["name"] == ENTRY["name"]
    assert again["name"] == ""
    assert len(host.uploads) == 1


@pytest.mark.parametrize("taken, sent", [
    ([], "Heatmap (computed)"),
    (["Heatmap (computed)", "Heatmap (computed) (2)"], "Heatmap (computed) (3)"),
])
def test_a_made_layer_gets_a_free_name(host, taken, sent):
    made = {"name": "Heatmap (computed)", "tags": ["Polygon"], "types": [],
            "data": [{"points": [[0, 0], [1, 0], [1, 1]], "types": [0]}]}
    table = []
    for number, name in enumerate(taken):
        table.append({"id": 7 + number, "name": name})
    run(session_api.upload_made({"host": "192.168.1.20", "table": table}, made))
    assert host.uploads[0]["params"]["name"] == sent
    assert made["name"] == "Heatmap (computed)"


def test_upload_timeout_does_not_retry_fallback(host):
    host.timeout_writes = True
    uploaded = run(session_api.upload_layer(SESSION, ENTRY))
    assert uploaded["name"] == ""
    assert host.hosts_asked == ["192.168.1.20"]


def test_upload_refusal_has_no_double_dot(host):
    host.status = 400
    uploaded = run(session_api.upload_layer(SESSION, ENTRY))
    assert not uploaded["line"].endswith("..")


@pytest.mark.parametrize("name, reachable, has_shapes", [
    ("Wind Farms", True, True),
    ("Wind Farms", False, False),
    ("Depth", True, False),
])
def test_map_ref(host, name, reachable, has_shapes):
    host.reachable = reachable
    ref = run(conversation.map_ref(name, SESSION))
    assert ref["map_name"] == name
    assert ("geojson" in ref) is has_shapes


def unity_hex(channel: str) -> str:
    """One colour channel (0 to 1) as ColorUtility.ToHtmlStringRGBA writes it: times 255, rounded half to even."""
    return format(round(float(channel) * 255), "02X")


def test_pen_types_match_the_real_palette():
    if not os.path.exists(PALETTE_ASSET):
        pytest.skip("the Unity project is not beside the helper (the helper's container)")
    with open(PALETTE_ASSET, encoding="utf-8") as file:
        text = file.read()
    entry = re.compile(r"- m_name: (.+)\n\s+m_color: \{r: ([\d.e-]+), g: ([\d.e-]+), b: ([\d.e-]+), a: ([\d.e-]+)\}")
    real = []
    for name, red, green, blue, alpha in entry.findall(text):
        colour = "#" + unity_hex(red) + unity_hex(green) + unity_hex(blue) + unity_hex(alpha)
        real.append({"name": name.strip(), "colour": colour})
    real.append({"name": "Other"})
    assert PEN_TYPES == real


def test_layer_names_look_past_negative_ids(scene):
    scene.layers[4] = dict(DEPTH, name="Uploaded later")
    names = run(session_api.layer_names(SCENE_SESSION))
    assert "uploaded later" in names
    assert "drawing areas" in names


def test_layer_names_reads_all_ids_in_one_call(host):
    host.layers[1] = dict(WIND_FARMS, id=1, name="Left out on the headset")
    host.layers[50] = dict(WIND_FARMS, id=50, name="Uploaded after a large gap", short="Far")
    session = {"host": "192.168.1.20", "table": [{"id": 3, "name": "Wind Farms"}, {"id": 4, "name": "Depth"}]}
    names = run(session_api.layer_names(session))

    assert {"left out on the headset", "uploaded after a large gap", "far"} <= names
    assert len(host.hosts_asked) == 1
