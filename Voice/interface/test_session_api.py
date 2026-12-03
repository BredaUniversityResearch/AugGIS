"""Tests for the helper's calls to the session host's layer API (session_api.py), and how the download and
measure steps use them. No server is asked: httpx.MockTransport stands in for the host.

    python -m pytest Voice/interface
"""

import asyncio
import json
import os

import httpx
import pytest

import conversation
import session_api

REAL_CLIENT = httpx.AsyncClient

WIND_FARMS_MANIFEST = {
    "id": 3, "kind": "Vector", "sortOrder": 3, "name": "Wind Farms", "short": "WF", "tags": ["Polygon", "Electricity"],
    "types": [{"name": "Production"}, {"name": "Planned"}],
    "data": {"objects": [
        {"points": [[0, 0], [1000, 0], [1000, 1000]], "gaps": None, "types": [1], "metadata": {"NAME": "Borssele"}},
        {"points": [[2000, 2000], [3000, 2000], [3000, 3000]], "gaps": None, "types": [0], "metadata": None},
    ]},
    "assets": [],
}
DEPTH_MANIFEST = {
    "id": 4, "kind": "Raster", "sortOrder": 4, "name": "Depth", "short": "D", "tags": ["Bathymetry", "ValueMap"],
    "types": None, "data": {"coordinate0": [0, 0], "coordinate1": [10, 10]},
    "assets": [{"key": "raster", "contentType": "image/png", "length": 8}],
}
PNG = b"\x89PNG\r\n\x1a\nfake"


class Host:
    """A fake session host: GET /layers/{id}, GET /layers/{id}/assets/raster, POST /layers."""

    def __init__(self, status: int = 200, reachable: bool = True):
        self.status = status
        self.reachable = reachable
        self.layers = {3: WIND_FARMS_MANIFEST, 4: DEPTH_MANIFEST}
        self.uploads: list[dict] = []
        self.hosts_asked: list[str] = []
        self.next_id = 100

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.hosts_asked.append(request.url.host)
        if not self.reachable:
            raise httpx.ConnectError("refused", request=request)
        path = request.url.path
        if request.method == "POST":
            self.uploads.append({"params": dict(request.url.params), "type": request.headers["content-type"],
                                 "body": json.loads(request.content)})
            if self.status != 200:
                return httpx.Response(self.status, text="The file contains no geometry.")
            stored_id = self.next_id
            self.next_id += 1
            self.layers[stored_id] = {"id": stored_id, "kind": "Vector", "name": request.url.params["name"],
                                      "tags": ["Polygon"], "data": {"objects": []}}
            return httpx.Response(200, json={"stored": True, "layerId": stored_id})
        if "/assets/" in path:
            return httpx.Response(200, content=PNG)
        layer_id = int(path.rsplit("/", 1)[-1])
        if layer_id not in self.layers:
            return httpx.Response(404, text="Layer not found")
        return httpx.Response(200, json=self.layers[layer_id])


@pytest.fixture
def host(monkeypatch):
    fake = Host()

    def fake_client(**kwargs):
        return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

    monkeypatch.setattr(session_api.httpx, "AsyncClient", fake_client)
    return fake


SESSION = {"host": "192.168.1.20", "table": [{"id": 3, "name": "Wind Farms"}, {"id": 4, "name": "Depth"},
                                             {"id": 99, "name": "Gone"}]}
ENTRY = {"name": "Wind Farms (Polygons) (EMODnet)", "short": "Wind Farms (Polygons) (EMODnet)", "tags": ["Polygon"],
         "types": [{"name": "Production"}], "data": [{"points": [[0, 0], [5, 0], [5, 5]], "types": [0]}]}


def test_parse_session_keeps_only_well_formed_layers():
    table = json.dumps([{"id": 3, "name": " Wind Farms "}, {"id": "x", "name": "Bad id"}, {"id": 5}, "junk"])
    session = session_api.parse_session(" 10.0.0.2 ", table)
    assert session == {"host": "10.0.0.2", "table": [{"id": 3, "name": "Wind Farms", "types": []}]}


def test_parse_session_keeps_each_layers_types_and_their_colours():
    fields = {"polygonColor": "#FF0400", "lineColor": "#000000", "pointColor": None, "colour": None}
    table = json.dumps([{"id": 3, "name": "Wind Farms", "types": [{"name": " Planned ", "colour": "#FF0400",
                                                                "fields": fields},
                                                               {"name": "Built", "fields": {"texture": "x"}},
                                                               {"colour": "#000000"}, "junk"]}])
    session = session_api.parse_session("", table)
    assert session["table"][0]["types"] == [{"name": "Planned", "colour": "#FF0400", "fields": fields},
                                            {"name": "Built", "colour": ""}]


def test_parse_session_survives_garbage():
    assert session_api.parse_session("", "not json") == {"host": "", "table": []}
    assert session_api.parse_session("", '{"a": 1}') == {"host": "", "table": []}
    assert session_api.parse_session("", "") == {"host": "", "table": []}


def test_addresses_try_the_headsets_host_then_the_docker_host():
    assert session_api.addresses("10.0.0.2") == ["http://10.0.0.2:50124", "http://host.docker.internal:50124"]
    assert session_api.addresses("") == ["http://host.docker.internal:50124"]


def test_a_vector_manifest_becomes_geojson_with_type_names():
    collection = session_api.manifest_to_geojson(WIND_FARMS_MANIFEST)
    assert len(collection["features"]) == 2
    assert collection["features"][0]["properties"] == {"NAME": "Borssele", "auggis_type": "Planned"}
    assert collection["features"][0]["geometry"]["coordinates"][0][-1] == [0, 0]


def test_a_raster_manifest_has_no_shapes():
    assert session_api.manifest_to_geojson(DEPTH_MANIFEST) is None


def test_table_layer_by_name_any_case(host):
    collection = asyncio.run(session_api.table_geojson(SESSION, "wind farms"))
    assert collection["type"] == "FeatureCollection"
    assert host.hosts_asked == ["192.168.1.20"]


def test_table_layer_that_is_not_on_the_table_or_gone_is_none(host):
    assert asyncio.run(session_api.table_geojson(SESSION, "Shipping")) is None
    assert asyncio.run(session_api.table_geojson(SESSION, "Gone")) is None
    assert asyncio.run(session_api.table_geojson(SESSION, "Depth")) is None


def test_unreachable_host_tries_docker_host_then_gives_none(host):
    host.reachable = False
    assert asyncio.run(session_api.table_geojson(SESSION, "Wind Farms")) is None
    assert host.hosts_asked == ["192.168.1.20", "host.docker.internal"]


def test_upload_sends_geojson_in_the_maps_coordinates(host):
    line = asyncio.run(session_api.upload_layer(SESSION, ENTRY))["line"]
    assert line.startswith("It is on the map for everyone")
    upload = host.uploads[0]
    assert upload["params"] == {"name": ENTRY["name"], "short": ENTRY["short"], "tags": "Downloaded",
                                "crs": "dataset", "typeProperty": "auggis_type"}
    assert upload["type"] == "application/geo+json"
    assert upload["body"]["features"][0]["properties"]["auggis_type"] == "Production"


def test_upload_refused_says_why(host):
    host.status = 400
    line = asyncio.run(session_api.upload_layer(SESSION, ENTRY))["line"]
    assert line == "It could not be put on the map: the session host answered 400 The file contains no geometry.."


def test_upload_to_an_unreachable_host_says_so(host):
    host.reachable = False
    line = asyncio.run(session_api.upload_layer(SESSION, ENTRY))["line"]
    assert line.startswith("It could not be put on the map: the session host's layer API did not answer at ")
    assert "192.168.1.20" in line


def test_export_writes_every_layer_and_an_index(host, monkeypatch, tmp_path):
    monkeypatch.setattr(session_api, "EXPORT_DIR", str(tmp_path))
    result = asyncio.run(session_api.export_table(SESSION))
    assert result["layers"] == 2
    assert result["skipped"] == ["Gone"]
    assert "Skipped, because the host could not give them: Gone." in result["line"]
    folder = tmp_path / os.listdir(tmp_path)[0]
    names = sorted(os.listdir(folder))
    assert names == ["3 Wind Farms.geojson", "3 Wind Farms.manifest.json", "4 Depth.manifest.json",
                     "4 Depth.raster.png", "index.json"]
    assert (folder / "4 Depth.raster.png").read_bytes() == PNG
    index = json.loads((folder / "index.json").read_text())
    assert [layer["name"] for layer in index["layers"]] == ["Wind Farms", "Depth"]


def test_export_with_an_unreachable_host_raises(host, monkeypatch, tmp_path):
    host.reachable = False
    monkeypatch.setattr(session_api, "EXPORT_DIR", str(tmp_path))
    with pytest.raises(session_api.HostUnreachable):
        asyncio.run(session_api.export_table(SESSION))


def test_safe_file_name():
    assert session_api.safe_file_name("Wind/Farms: 2026?") == "Wind_Farms_ 2026_"
    assert session_api.safe_file_name("///") == "_"
    assert session_api.safe_file_name("") == "layer"


def test_map_ref_carries_the_tables_shapes(host):
    ref = asyncio.run(conversation.map_ref("Wind Farms", SESSION))
    assert ref["map_name"] == "Wind Farms"
    assert ref["geojson"]["type"] == "FeatureCollection"


def test_map_ref_falls_back_to_the_name_when_the_host_is_down(host):
    host.reachable = False
    assert asyncio.run(conversation.map_ref("Wind Farms", SESSION)) == {"map_name": "Wind Farms"}


def test_map_ref_for_a_raster_is_by_name(host):
    assert asyncio.run(conversation.map_ref("Depth", SESSION)) == {"map_name": "Depth"}


def test_a_download_already_on_the_table_is_not_added_again(host):
    session = {"host": "192.168.1.20", "table": [{"id": 7, "name": ENTRY["name"]}]}
    line = asyncio.run(session_api.upload_download(session, ENTRY))["line"]
    assert line == "It is already on the map as " + ENTRY["name"] + ", so it was not added again."
    assert host.uploads == []


def test_a_download_not_on_the_table_is_uploaded(host):
    line = asyncio.run(session_api.upload_download(SESSION, ENTRY))["line"]
    assert line.startswith("It is on the map for everyone")
    assert len(host.uploads) == 1


def test_a_made_layer_with_a_taken_name_gets_a_number(host):
    made = {"name": "Heatmap (computed)", "short": "Heatmap (computed)", "tags": ["Polygon"], "types": [],
            "data": [{"points": [[0, 0], [1, 0], [1, 1]], "types": [0]}]}
    session = {"host": "192.168.1.20", "table": [{"id": 7, "name": "Heatmap (computed)"},
                                                 {"id": 8, "name": "Heatmap (computed) (2)"}]}
    line = asyncio.run(session_api.upload_made(session, made))["line"]
    assert line.startswith("Named Heatmap (computed) (3), because the table already has one by that name.")
    assert host.uploads[0]["params"]["name"] == "Heatmap (computed) (3)"
    assert made["name"] == "Heatmap (computed)"


def test_a_made_layer_with_a_free_name_keeps_it(host):
    made = {"name": "Zone (computed)", "tags": ["Polygon"], "types": [],
            "data": [{"points": [[0, 0], [1, 0], [1, 1]], "types": [0]}]}
    line = asyncio.run(session_api.upload_made(SESSION, made))["line"]
    assert line.startswith("It is on the map")
    assert host.uploads[0]["params"]["name"] == "Zone (computed)"


def test_a_public_or_named_host_is_ignored():
    assert session_api.parse_session("8.8.8.8", "[]")["host"] == ""
    assert session_api.parse_session("evil.example.com", "[]")["host"] == ""
    assert session_api.parse_session("192.168.1.20", "[]")["host"] == "192.168.1.20"
    assert session_api.parse_session("10.0.0.5", "[]")["host"] == "10.0.0.5"
    assert session_api.parse_session("127.0.0.1", "[]")["host"] == "127.0.0.1"


def test_the_same_download_sent_again_at_once_is_not_uploaded_twice(host):
    first = asyncio.run(session_api.upload_download(SESSION, ENTRY))
    again = asyncio.run(session_api.upload_download(SESSION, ENTRY))
    assert first["name"] == ENTRY["name"]
    assert again["line"].startswith("It is already on the map as ")
    assert len(host.uploads) == 1


def test_an_asset_key_cannot_leave_the_export_folder(host, monkeypatch, tmp_path):
    monkeypatch.setattr(session_api, "EXPORT_DIR", str(tmp_path))
    host.layers[4] = dict(DEPTH_MANIFEST, assets=[{"key": "../../escape", "contentType": "image/png"}])
    asyncio.run(session_api.export_table({"host": "192.168.1.20", "table": [{"id": 4, "name": "Depth"}]}))
    folder = tmp_path / os.listdir(tmp_path)[0]
    written = os.listdir(folder)
    assert any(name.endswith(".png") for name in written)
    assert not (tmp_path.parent / "escape.png").exists()


# The scene layers as Kevin's providers serve them (DrawingLayerPayloadProvider, PlaceableLayerPayloadProvider):
# palette colours as types plus "Other", each line's own colour, width and closed in its metadata.
PEN_TYPES = [{"name": "Red", "colour": "#FF0000FF"}, {"name": "Blue", "colour": "#0000FFFF"}, {"name": "Other"}]
DRAWING_MANIFEST = {
    "id": -1, "kind": "Vector", "sortOrder": 1, "name": "Drawing", "short": "Drawing", "tags": ["Line", "Drawing"],
    "types": PEN_TYPES,
    "data": {"objects": [
        {"points": [[0, 0], [500, 0], [500, 800]], "gaps": None, "types": [0],
         "metadata": {"colour": "#FF0000FF", "width": 0.004, "closed": False}},
    ]},
}
DRAWING_AREAS_MANIFEST = {
    "id": -3, "kind": "Vector", "sortOrder": 1, "name": "Drawing areas", "short": "Drawing areas",
    "tags": ["Polygon", "Drawing"], "types": PEN_TYPES,
    "data": {"objects": [
        {"points": [[0, 0], [1000, 0], [1000, 1000], [0, 1000]], "gaps": None, "types": [1],
         "metadata": {"colour": "#0000FFFF", "width": 0.004, "closed": True}},
    ]},
}
PLACED_TOOLS_MANIFEST = {
    "id": -2, "kind": "Vector", "sortOrder": 1, "name": "Placed tools", "short": "PlacedTools",
    "tags": ["Point", "Placeable"], "types": [{"name": "WindTurbinePawn"}],
    "data": {"objects": [
        {"points": [[2500, 2500]], "gaps": None, "types": [0], "metadata": {"entry": "WindTurbinePawn", "heading": 90}},
    ]},
}
SCENE_SESSION = {"host": "192.168.1.20", "table": [
    {"id": 3, "name": "Wind Farms", "types": []}, {"id": -1, "name": "Drawing", "types": []},
    {"id": -3, "name": "Drawing areas", "types": []}, {"id": -2, "name": "Placed tools", "types": []}]}


def scene_host(host):
    host.layers[-1] = DRAWING_MANIFEST
    host.layers[-3] = DRAWING_AREAS_MANIFEST
    host.layers[-2] = PLACED_TOOLS_MANIFEST
    return host


def test_drawn_lines_come_as_lines_with_their_pen_colour(host):
    scene_host(host)
    collection = asyncio.run(session_api.table_geojson(SCENE_SESSION, "Drawing"))
    feature = collection["features"][0]
    assert feature["geometry"]["type"] == "LineString"
    assert feature["properties"]["auggis_type"] == "Red"
    assert feature["properties"]["auggis_colour"] == "#FF0000FF"


def test_drawn_areas_come_as_polygons(host):
    scene_host(host)
    collection = asyncio.run(session_api.table_geojson(SCENE_SESSION, "Drawing areas"))
    feature = collection["features"][0]
    assert feature["geometry"]["type"] == "Polygon"
    assert feature["properties"]["auggis_type"] == "Blue"


def test_placed_tools_come_as_points_named_by_their_tool(host):
    scene_host(host)
    collection = asyncio.run(session_api.table_geojson(SCENE_SESSION, "placed tools"))
    feature = collection["features"][0]
    assert feature["geometry"] == {"type": "Point", "coordinates": [2500, 2500]}
    assert feature["properties"]["auggis_type"] == "WindTurbinePawn"


def test_the_scene_layers_negative_ids_do_not_stop_the_search_for_new_uploads(host):
    scene_host(host)
    host.layers[4] = dict(DEPTH_MANIFEST, name="Uploaded later", short="Uploaded later")
    names = asyncio.run(session_api.layer_names(SCENE_SESSION))
    assert "uploaded later" in names
    assert "drawing areas" in names


def test_a_host_without_the_scene_layers_falls_back_to_the_online_layer(host):
    assert asyncio.run(session_api.table_geojson(SCENE_SESSION, "Drawing")) is None


def test_export_includes_the_scene_layers(host, monkeypatch, tmp_path):
    scene_host(host)
    monkeypatch.setattr(session_api, "EXPORT_DIR", str(tmp_path))
    asyncio.run(session_api.export_table(SCENE_SESSION))
    written = os.listdir(tmp_path / os.listdir(tmp_path)[0])
    assert any(name.startswith("-1 Drawing") for name in written)
    assert any(name.startswith("-2 Placed tools") for name in written)
