"""Tests for geoserver.py, which downloads a team GeoServer layer with its login.

The answers in test_data/geoserver_*.* were saved from the team GeoServer and hold no login.
A fake server (httpx.MockTransport) answers from them and records every request.
"""

import asyncio
import base64
import json

import httpx
import pytest
from PIL import Image

import fetch
import geoserver
from testkit import COAST, DATA, assert_auggis_can_load, png
from refused import Refused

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


def red_dot_png() -> bytes:
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((3, 3), (255, 0, 0, 255))
    return png(image)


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
            return httpx.Response(200, content=red_dot_png(), headers={"content-type": "image/png"})
        return httpx.Response(400, text="unexpected request")

    def asked(self, kind: str) -> list[httpx.Request]:
        found = []
        for request in self.requests:
            if request.url.params.get("request") == kind:
                found.append(request)
        return found


def use_fake(monkeypatch, fake: FakeGeoServer) -> FakeGeoServer:
    """Point geoserver.py at the fake server and give it a login."""
    monkeypatch.setenv("GEOSERVER_USER", FAKE_LOGIN[0])
    monkeypatch.setenv("GEOSERVER_PASSWORD", FAKE_LOGIN[1])

    def fake_client(auth):
        return httpx.AsyncClient(transport=httpx.MockTransport(fake.answer), auth=auth)

    monkeypatch.setattr(geoserver, "make_client", fake_client)
    return fake


def download(layer: dict, as_picture: bool = False, by_name: dict | None = None) -> dict:
    if by_name is None:
        by_name = {}
    return asyncio.run(geoserver.download_layer(layer, COAST, as_picture, by_name))


def test_missing_login_asks_nothing(monkeypatch):
    fake = use_fake(monkeypatch, FakeGeoServer("geoserver_describe_windfarms.json"))
    monkeypatch.delenv("GEOSERVER_PASSWORD")
    with pytest.raises(Refused) as refused:
        download(WIND_FARMS)
    assert refused.value.status == 503
    assert refused.value.message == geoserver.NO_LOGIN
    assert fake.requests == []


def test_login_goes_only_to_the_geoserver(monkeypatch):
    fake = use_fake(monkeypatch, FakeGeoServer("geoserver_describe_windfarms.json"))
    download(WIND_FARMS)
    expected = "Basic " + base64.b64encode(":".join(FAKE_LOGIN).encode()).decode()
    assert len(fake.requests) == 3
    for request in fake.requests:
        assert request.headers["authorization"] == expected
        assert request.url.host == "geo.mspchallenge.info"


@pytest.mark.parametrize("fake, status, words", [
    (FakeGeoServer("geoserver_describe_windfarms.json", status=401), 502, [fetch.LOGIN_REFUSED, "Voice/.env"]),
    (FakeGeoServer("geoserver_no_such_layer.xml"), 404, ["northsee:NS_Wind_Farms_Implemented", "read-only login"]),
], ids=["login refused", "no such layer"])
def test_refused(monkeypatch, fake, status, words):
    use_fake(monkeypatch, fake)
    with pytest.raises(Refused) as refused:
        download(WIND_FARMS)
    assert refused.value.status == status
    for word in words:
        assert word in refused.value.message


@pytest.mark.parametrize("name, kind, served", [
    ("geoserver_describe_windfarms.json", "shapes", "WFS"),
    ("geoserver_describe_bathymetry.json", "picture", "WCS"),
    ("geoserver_describe_passed_on.json", "picture", "WMS"),
    ("geoserver_describe_telecom_group.json", "group", "group of 4"),
])
def test_describe_answer(name, kind, served):
    """Read the way MSP's GeoServerCommunicator reads it."""
    descriptions = json.loads(saved_text(name))["layerDescriptions"]
    assert geoserver.kind_of(descriptions) == kind
    assert geoserver.served_as(descriptions) == served


def test_shape_layer(monkeypatch):
    fake = use_fake(monkeypatch, FakeGeoServer("geoserver_describe_windfarms.json"))
    result = download(WIND_FARMS)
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

    shapes = fake.asked("GetFeature")[0]
    assert shapes.url.path == "/geoserver/wfs"
    assert shapes.url.params["typeNames"] == "northsee:NS_Wind_Farms_Implemented"
    assert shapes.url.params["srsName"] == "EPSG:3035"
    assert shapes.url.params["bbox"] == "3797132.00,3137432.00,3965925.00,3291676.00,EPSG:3035"


def test_group_member_names_and_colours(monkeypatch):
    fake = use_fake(monkeypatch, FakeGeoServer("geoserver_describe_telecom_group.json",
                                               legend="geoserver_legend_telecom_group.json", shapes="lines.json"))
    result = download(TELECOM, by_name=BY_NAME)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert result["kind"] == "group"
    assert result["served_as"] == "group of 4"
    assert entry["name"] == "Telecom Cables 2026 (team GeoServer)"
    assert entry["tags"] == ["Line"]
    names = [type_entry["name"] for type_entry in entry["types"]]
    assert names[0] == "Telecommunication Cables - DE BSH-CONTIS"
    assert names[1] == "Telecommunication Cables - NL Rijkswaterstaat"
    line_colours = [type_entry["lineColor"] for type_entry in entry["types"]]
    assert line_colours == ["#0000FFFF"] * 4
    assert "several legend rules" not in result["colours"]
    assert len(fake.asked("GetFeature")) == 4


def test_pictures(monkeypatch):
    """A raster comes back as a picture; as_picture draws a shape layer as one too."""
    fake = use_fake(monkeypatch, FakeGeoServer("geoserver_describe_bathymetry.json"))
    result = download(BATHYMETRY)
    assert result["kind"] == "picture"
    assert result["served_as"] == "WCS"
    assert result["key"] == "geoserver_NS_Bathymetry_Raster"
    assert result["layer"]["name"] == "NS Bathymetry Raster (team GeoServer)"
    assert result["layer"]["data"] == "Rastermaps/geoserver_NS_Bathymetry_Raster.png"
    picture_request = fake.asked("GetMap")[0]
    assert picture_request.url.path == "/geoserver/wms"
    assert picture_request.url.params["srs"] == "EPSG:3035"
    assert picture_request.url.params["bbox"] == "3797132.00,3137432.00,3965925.00,3291676.00"

    fake = use_fake(monkeypatch, FakeGeoServer("geoserver_describe_windfarms.json"))
    result = download(WIND_FARMS, as_picture=True)
    assert result["kind"] == "picture"
    assert result["served_as"] == "WFS"
    assert fake.asked("GetFeature") == []


@pytest.mark.parametrize("legend_file, name, titles", [
    ("geoserver_legend_telecom_group.json", "northsee:emodnet_rijkscables",
     ["Opaque Raster", "Grey Polygon", "Blue Line", "Red Square Point"]),
    ("geoserver_legend_telecom_group.json", "northsee:not_a_member", []),
    (None, "northsee:emodnet_rijkscables", []),
])
def test_member_rules(legend_file, name, titles):
    """A group's legend names its members without their workspace."""
    legend = None
    if legend_file is not None:
        legend = json.loads(saved_text(legend_file))["Legend"]
    assert [rule["title"] for rule in geoserver.member_rules(legend, name)] == titles
