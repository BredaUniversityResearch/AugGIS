"""Tests for geoserver.py, which downloads a team GeoServer layer with its login.

    python -m pytest Voice/search

The answers in test_data/geoserver_*.* were saved from the team GeoServer on 2026-10-27 and
hold no login. A fake server (httpx.MockTransport) answers from them, so no server is asked;
it also records every request, so the tests can check what would have been sent.
"""

import asyncio
import base64
import io
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

import fetch
import geoserver
from refused import Refused
from test_convert import assert_auggis_can_load

DATA = Path(__file__).parent / "test_data"
REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
FAKE_LOGIN = ("test-user", "test-password")

WIND_FARMS = {"source": "geoserver", "name": "northsee:NS_Wind_Farms_Implemented",
              "spoken": "Wind Farms Implemented", "kind": "unknown"}
TELECOM = {"source": "geoserver", "name": "northsee:NS_Telecom_Cables_Emodnet_2026",
           "spoken": "Telecom Cables 2026", "kind": "unknown"}
BATHYMETRY = {"source": "geoserver", "name": "northsee:NS_Bathymetry_Raster", "spoken": "NS Bathymetry Raster",
              "kind": "unknown"}
BY_NAME = {
    ("geoserver", "northsee:emodnet_rijkscables"): {"spoken": "Telecommunication Cables - NL Rijkswaterstaat"},
}


def saved_text(name: str) -> str:
    return (DATA / name).read_text(encoding="utf-8")


def red_square_png() -> bytes:
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((3, 3), (255, 0, 0, 255))
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


class FakeGeoServer:
    """Answers DescribeLayer, GetFeature, GetLegendGraphic and GetMap from saved answers."""

    def __init__(self, describe: str, legend: str = "geoserver_legend_windfarms.json",
                 shapes: str = "geoserver_windfarms.json", status: int = 200):
        self.describe = describe
        self.legend = legend
        self.shapes = shapes
        self.status = status
        self.requests: list[httpx.Request] = []

    def answer(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.status != 200:
            return httpx.Response(self.status, text="<html>Unauthorized</html>")
        asked = request.url.params.get("request")
        if asked == "DescribeLayer":
            return httpx.Response(200, text=saved_text(self.describe))
        if asked == "GetLegendGraphic":
            return httpx.Response(200, text=saved_text(self.legend), headers={"content-type": "application/json"})
        if asked == "GetFeature":
            return httpx.Response(200, text=saved_text(self.shapes), headers={"content-type": "application/json"})
        if asked == "GetMap":
            return httpx.Response(200, content=red_square_png(), headers={"content-type": "image/png"})
        return httpx.Response(400, text="unexpected request")

    def asked(self, kind: str) -> list[httpx.Request]:
        found = []
        for request in self.requests:
            if request.url.params.get("request") == kind:
                found.append(request)
        return found


def use_fake(monkeypatch, fake: FakeGeoServer) -> None:
    """Point geoserver.py at the fake server and give it a login."""
    monkeypatch.setenv("GEOSERVER_USER", FAKE_LOGIN[0])
    monkeypatch.setenv("GEOSERVER_PASSWORD", FAKE_LOGIN[1])

    def fake_client(auth):
        return httpx.AsyncClient(transport=httpx.MockTransport(fake.answer), auth=auth)

    monkeypatch.setattr(geoserver, "make_client", fake_client)


def refused(job) -> Refused:
    with pytest.raises(Refused) as caught:
        asyncio.run(job)
    return caught.value


def test_a_missing_login_is_refused_before_anything_is_asked(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_windfarms.json")
    use_fake(monkeypatch, fake)
    monkeypatch.delenv("GEOSERVER_PASSWORD")
    answer = refused(geoserver.download_layer(WIND_FARMS, REGION, False, {}))
    assert answer.status == 503
    assert answer.message == geoserver.NO_LOGIN
    assert fake.requests == []


def test_the_login_goes_with_every_request_and_only_to_the_geoserver(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_windfarms.json")
    use_fake(monkeypatch, fake)
    asyncio.run(geoserver.download_layer(WIND_FARMS, REGION, False, {}))
    expected = "Basic " + base64.b64encode(":".join(FAKE_LOGIN).encode()).decode()
    assert len(fake.requests) == 3
    for request in fake.requests:
        assert request.headers["authorization"] == expected
        assert request.url.host == "geo.mspchallenge.info"


def test_a_refused_login_says_where_the_login_is_set(monkeypatch):
    use_fake(monkeypatch, FakeGeoServer("geoserver_describe_windfarms.json", status=401))
    answer = refused(geoserver.download_layer(WIND_FARMS, REGION, False, {}))
    assert answer.status == 502
    assert answer.message == fetch.LOGIN_REFUSED
    assert "Voice/.env" in answer.message


def test_a_layer_the_geoserver_does_not_have_is_refused_plainly(monkeypatch):
    use_fake(monkeypatch, FakeGeoServer("geoserver_no_such_layer.xml"))
    layer = {"source": "geoserver", "name": "northsee:NS_Pipelines_DT", "spoken": "Pipelines DT"}
    answer = refused(geoserver.download_layer(layer, REGION, False, {}))
    assert answer.status == 404
    assert answer.message.startswith("The team GeoServer says it has no layer northsee:NS_Pipelines_DT (Pipelines DT).")
    assert "read-only login may not read it" in answer.message


def test_kind_of_reads_the_describe_answer_the_way_msp_does():
    def descriptions(name):
        return json.loads(saved_text(name))["layerDescriptions"]

    assert geoserver.kind_of(descriptions("geoserver_describe_windfarms.json")) == "shapes"
    assert geoserver.kind_of(descriptions("geoserver_describe_bathymetry.json")) == "picture"
    assert geoserver.kind_of(descriptions("geoserver_describe_passed_on.json")) == "picture"
    assert geoserver.kind_of(descriptions("geoserver_describe_telecom_group.json")) == "group"
    assert geoserver.served_as(descriptions("geoserver_describe_passed_on.json")) == "WMS"
    assert geoserver.served_as(descriptions("geoserver_describe_telecom_group.json")) == "group of 4"


def test_a_shape_layer_becomes_one_vector_layer_named_after_the_team_geoserver(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_windfarms.json")
    use_fake(monkeypatch, fake)
    result = asyncio.run(geoserver.download_layer(WIND_FARMS, REGION, False, {}))
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert result["kind"] == "shapes"
    assert result["served_as"] == "WFS"
    assert entry["name"] == "Wind Farms Implemented (team GeoServer)"
    assert entry["tags"] == ["Polygon"]
    assert result["objects"] == 14
    assert entry["types"][0]["polygonColor"] == "#AAAAAAFF"
    assert entry["types"][0]["lineColor"] == "#000000FF"
    assert "describe" in result["timings_ms"]


def test_the_shape_request_asks_for_epsg_3035_with_the_region_easting_first(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_windfarms.json")
    use_fake(monkeypatch, fake)
    asyncio.run(geoserver.download_layer(WIND_FARMS, REGION, False, {}))
    shapes = fake.asked("GetFeature")[0]
    assert shapes.url.path == "/geoserver/wfs"
    assert shapes.url.params["typeNames"] == "northsee:NS_Wind_Farms_Implemented"
    assert shapes.url.params["srsName"] == "EPSG:3035"
    assert shapes.url.params["bbox"] == "3797132.00,3137432.00,3965925.00,3291676.00,EPSG:3035"


def test_a_group_merges_its_members_with_their_spoken_names_and_a_colour_each(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_telecom_group.json", legend="geoserver_legend_telecom_group.json",
                         shapes="lines.json")
    use_fake(monkeypatch, fake)
    result = asyncio.run(geoserver.download_layer(TELECOM, REGION, False, BY_NAME))
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert result["kind"] == "group"
    assert result["served_as"] == "group of 4"
    assert entry["name"] == "Telecom Cables 2026 (team GeoServer)"
    assert entry["tags"] == ["Line"]
    names = [type_entry["name"] for type_entry in entry["types"]]
    assert names[1] == "Telecommunication Cables - NL Rijkswaterstaat"
    assert names[0] == "Telecommunication Cables - DE BSH-CONTIS"
    line_colours = [type_entry["lineColor"] for type_entry in entry["types"]]
    assert line_colours[0] == "#0000FFFF"
    assert len(set(line_colours)) == 4
    assert "3 member(s) had the same colour" in result["colours"]
    assert "several legend rules" not in result["colours"]
    assert len(fake.asked("GetFeature")) == 4


def test_a_raster_comes_back_as_a_picture_with_a_geoserver_key(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_bathymetry.json")
    use_fake(monkeypatch, fake)
    result = asyncio.run(geoserver.download_layer(BATHYMETRY, REGION, False, {}))
    assert result["kind"] == "picture"
    assert result["served_as"] == "WCS"
    assert result["key"] == "geoserver_NS_Bathymetry_Raster"
    assert result["layer"]["name"] == "NS Bathymetry Raster (team GeoServer)"
    assert result["layer"]["data"] == "Rastermaps/geoserver_NS_Bathymetry_Raster.png"
    picture_request = fake.asked("GetMap")[0]
    assert picture_request.url.path == "/geoserver/wms"
    assert picture_request.url.params["srs"] == "EPSG:3035"
    assert picture_request.url.params["bbox"] == "3797132.00,3137432.00,3965925.00,3291676.00"


def test_as_picture_draws_a_shape_layer_instead(monkeypatch):
    fake = FakeGeoServer("geoserver_describe_windfarms.json")
    use_fake(monkeypatch, fake)
    result = asyncio.run(geoserver.download_layer(WIND_FARMS, REGION, True, {}))
    assert result["kind"] == "picture"
    assert result["served_as"] == "WFS"
    assert fake.asked("GetFeature") == []


def test_member_rules_find_a_member_by_its_name_without_the_workspace():
    legend = json.loads(saved_text("geoserver_legend_telecom_group.json"))["Legend"]
    rules = geoserver.member_rules(legend, "northsee:emodnet_rijkscables")
    assert [rule["title"] for rule in rules] == ["Opaque Raster", "Grey Polygon", "Blue Line", "Red Square Point"]
    assert geoserver.member_rules(legend, "northsee:not_a_member") == []
    assert geoserver.member_rules(None, "northsee:emodnet_rijkscables") == []
