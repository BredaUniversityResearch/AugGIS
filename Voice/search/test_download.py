"""Tests for emodnet.py and download.py, the EMODnet download of shapes, groups and pictures.

fetch.get_shapes, fetch.get_legend and fetch.get_picture are swapped for functions that hand back
saved data or a picture made here. They are swapped in fetch.py because that is where download.py
looks them up.
"""

import asyncio
import base64
import time

import pytest
from PIL import Image

import colours
import download
import emodnet
import fetch
import group
from testkit import COAST, assert_auggis_can_load, png, saved
from refused import Refused

SERVER = "https://ows.emodnet-humanactivities.eu/wms"
WIND_FARMS = {"source": "emodnet", "name": "windfarmspoly", "spoken": "Wind Farms", "kind": "shapes", "url": SERVER,
              "wfs_name": "emodnet:windfarmspoly", "wfs_url": "https://ows.emodnet-humanactivities.eu/wfs"}
POWER_CABLES = {"source": "emodnet", "name": "powercables", "url": SERVER, "spoken": "Power Cables", "kind": "group"}
VESSELS = {"source": "emodnet", "name": "vesseldensity_allavg", "spoken": "Vessel Density", "kind": "picture",
           "url": SERVER}

SEE_THROUGH = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
RED = Image.new("RGBA", (8, 8), (255, 0, 0, 255))


def fake_fetch(monkeypatch, legend=None, collection=None, picture: bytes = b"") -> None:
    async def fake_legend(client, layer):
        return legend

    async def fake_shapes(client, layer, title, region):
        return collection

    async def fake_picture(client, layer, title, region, width, height):
        return picture

    monkeypatch.setattr(fetch, "get_legend", fake_legend)
    monkeypatch.setattr(fetch, "get_shapes", fake_shapes)
    monkeypatch.setattr(fetch, "get_picture", fake_picture)


def slow_member(monkeypatch, failing: str) -> None:
    """Every member's shapes are lines.json, except the member called failing, which is too slow."""

    async def fake_shapes(client, layer, title, region):
        if layer["wfs_name"] == failing:
            raise Refused(504, "EMODnet did not send " + title + " in time; try again in a minute.")
        return saved("lines.json")

    monkeypatch.setattr(fetch, "get_shapes", fake_shapes)


def member(name: str) -> dict:
    layer = {"source": "emodnet", "wfs_name": name, "wfs_url": "https://ows.emodnet-humanactivities.eu/wfs"}
    return {"name": name, "title": "Cables " + name, "rules": [], "layer": layer}


def download_members(to_fetch: list[dict]) -> dict:
    return asyncio.run(download.download_members(None, "Power Cables", to_fetch, [], COAST, "emodnet",
                                                 time.perf_counter()))


@pytest.mark.parametrize("legend, types, outcome", [
    (saved("legend_simple.json")["Legend"], ["Approved", "Production", "Other"], colours.COLOURS_FROM_LEGEND),
    (None, ["Wind Farms"], colours.COLOURS_NO_LEGEND),
], ids=["with legend", "legend did not load"])
def test_shape_layer(monkeypatch, legend, types, outcome):
    fake_fetch(monkeypatch, legend, saved("polygons.json"))
    result = asyncio.run(emodnet.download_shape_layer(WIND_FARMS, COAST))
    assert_auggis_can_load(result["layer"])
    assert result["kind"] == "shapes"
    assert result["title"] == "Wind Farms"
    assert result["matched"] == 2
    assert result["objects"] == 3
    assert result["held_back"] == ""
    assert result["colours"] == outcome
    assert [type_entry["name"] for type_entry in result["layer"]["types"]] == types
    assert set(result["timings_ms"]) == {"shapes", "legend", "convert", "total"}


def test_failed_member_is_named(monkeypatch):
    slow_member(monkeypatch, "pcablesshom")
    result = download_members([member("pcablesrijks"), member("pcablesshom")])
    assert result["kind"] == "group"
    assert [type_entry["name"] for type_entry in result["layer"]["types"]] == ["Cables pcablesrijks"]
    skipped = result["skipped_members"]
    assert [one["name"] for one in skipped] == ["pcablesshom"]
    assert "in time" in skipped[0]["reason"]
    assert set(result["timings_ms"]) == {"shapes", "convert", "total"}


def test_every_member_failed_is_refused(monkeypatch):
    slow_member(monkeypatch, "pcablesshom")
    with pytest.raises(Refused) as refused:
        download_members([member("pcablesshom")])
    assert refused.value.status == 502
    assert "Power Cables" in refused.value.message
    assert "in time" in refused.value.message


def test_group_names_members_by_spoken_name(monkeypatch):
    legend = [
        {"layerName": "pcablesrijks", "title": "Power  Cables - NL   Rijkswaterstaat",
         "rules": [{"symbolizers": [{"Line": {"stroke": "#666666"}}]}]},
        {"layerName": "pcablespicture", "title": "Power Cables picture", "rules": []},
    ]
    fake_fetch(monkeypatch, legend, saved("lines.json"))
    layers_by_server = {
        (SERVER, "pcablesrijks"): {"name": "pcablesrijks", "url": SERVER, "kind": "shapes",
                                   "spoken": "Power Cables - NL Rijkswaterstaat"},
        (SERVER, "pcablespicture"): {"name": "pcablespicture", "url": SERVER, "kind": "picture",
                                     "spoken": "Power Cables picture"},
    }
    result = asyncio.run(emodnet.download_group(POWER_CABLES, COAST, layers_by_server))
    assert result["kind"] == "group"
    assert [type_entry["name"] for type_entry in result["layer"]["types"]] == ["Power Cables - NL Rijkswaterstaat"]
    assert result["skipped_members"] == [{"name": "pcablespicture", "title": "Power Cables picture",
                                          "reason": "only a picture"}]


def test_picture(monkeypatch):
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((2, 2), (255, 0, 0, 255))
    fake_fetch(monkeypatch, picture=png(image))
    result = asyncio.run(emodnet.download_picture(VESSELS, COAST))
    assert result["kind"] == "picture"
    assert result["layer"]["data"] == "Rastermaps/emodnet_vesseldensity_allavg.png"
    assert (result["width"], result["height"]) == (1024, 936)
    assert base64.b64decode(result["png_base64"]) == png(image)
    assert result["bytes"] == len(png(image))


def group_without_server_list(layer: dict, region: list[float]):
    return emodnet.download_group(layer, region, {})


COASTLINE_LEGEND = [{"layerName": "ne_10m_coastline", "title": "ne_10m_coastline", "rules": []}]


@pytest.mark.parametrize("job, layer, picture, status, words", [
    (emodnet.download_picture, VESSELS, png(SEE_THROUGH), 422, ["Vessel Density", "empty"]),
    (emodnet.download_picture, VESSELS, b"not a png", 502, ["Vessel Density", "cannot be read"]),
    (emodnet.download_picture, dict(VESSELS, source="geoserver"), png(RED), 422, ["team GeoServer"]),
    (emodnet.download_shape_layer, dict(WIND_FARMS, kind="unknown"), b"", 422, ["Wind Farms"]),
    (emodnet.download_shape_layer, dict(WIND_FARMS, kind="picture"), b"", 422, ["not a shape layer"]),
    (group_without_server_list, POWER_CABLES, b"", 422, ["ne_10m_coastline", "not in the layer list",
                                                         group.AS_PICTURE_HINT]),
], ids=["empty picture", "unreadable picture", "team GeoServer layer", "kind unknown", "not shapes",
        "group without shape members"])
def test_refused(monkeypatch, job, layer, picture, status, words):
    fake_fetch(monkeypatch, COASTLINE_LEGEND, saved("lines.json"), picture)
    with pytest.raises(Refused) as refused:
        asyncio.run(job(layer, COAST))
    assert refused.value.status == status
    for word in words:
        assert word in refused.value.message


def test_download_layer_routes_each_kind(monkeypatch):
    asked = []

    async def fake_picture(layer, region):
        asked.append("picture")
        return {}

    async def fake_group(layer, region, by_server):
        asked.append("group")
        return {}

    async def fake_shapes(layer, region):
        asked.append("shapes")
        return {}

    monkeypatch.setattr(emodnet, "download_picture", fake_picture)
    monkeypatch.setattr(emodnet, "download_group", fake_group)
    monkeypatch.setattr(emodnet, "download_shape_layer", fake_shapes)
    asyncio.run(emodnet.download_layer(WIND_FARMS, COAST, False, {}))
    asyncio.run(emodnet.download_layer(WIND_FARMS, COAST, True, {}))
    asyncio.run(emodnet.download_layer(VESSELS, COAST, False, {}))
    asyncio.run(emodnet.download_layer(POWER_CABLES, COAST, False, {}))
    assert asked == ["shapes", "picture", "picture", "group"]
