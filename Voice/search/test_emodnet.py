"""Tests for emodnet.py, which downloads an EMODnet layer as shapes, a group or a picture.

    python -m pytest Voice/search

A fake server answers the requests: fetch.get_legend, fetch.get_shapes and fetch.get_picture
are swapped for functions that hand back saved data or a picture made here, so no server is
asked. They are swapped in fetch.py because that is where download.py looks them up.
"""

import asyncio
import base64
import io
import json
from pathlib import Path

import pytest
from PIL import Image

import emodnet
import fetch
import group
from refused import Refused

DATA = Path(__file__).parent / "test_data"
REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
SERVER = "https://ows.emodnet-humanactivities.eu/wms"
POWER_CABLES = {"source": "emodnet", "name": "powercables", "url": SERVER, "spoken": "Power Cables", "kind": "group"}

VESSELS = {"source": "emodnet", "name": "vesseldensity_allavg", "spoken": "Vessel Density", "kind": "picture",
           "url": "https://ows.emodnet-humanactivities.eu/wms"}


def saved(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def png(image: Image.Image) -> bytes:
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def fake_server(monkeypatch, legend: list[dict], collection: dict) -> None:
    """Answer emodnet.download_group's legend and shape requests from saved data, so no server is asked."""

    async def fake_legend(client, layer):
        return legend

    async def fake_shapes(client, layer, title, region):
        return collection

    monkeypatch.setattr(fetch, "get_legend", fake_legend)
    monkeypatch.setattr(fetch, "get_shapes", fake_shapes)


def test_download_group_names_members_by_their_spoken_name_and_lists_the_skipped_ones(monkeypatch):
    legend = [
        {"layerName": "pcablesrijks", "title": "Power  Cables - NL   Rijkswaterstaat",
         "rules": [{"symbolizers": [{"Line": {"stroke": "#666666"}}]}]},
        {"layerName": "pcablespicture", "title": "Power Cables picture", "rules": []},
    ]
    fake_server(monkeypatch, legend, saved("lines.json"))
    layers_by_server = {
        (SERVER, "pcablesrijks"): {"name": "pcablesrijks", "url": SERVER, "kind": "shapes",
                                   "spoken": "Power Cables - NL Rijkswaterstaat"},
        (SERVER, "pcablespicture"): {"name": "pcablespicture", "url": SERVER, "kind": "picture",
                                     "spoken": "Power Cables picture"},
    }
    result = asyncio.run(emodnet.download_group(POWER_CABLES, REGION, layers_by_server))
    assert result["kind"] == "group"
    assert [type_entry["name"] for type_entry in result["layer"]["types"]] == ["Power Cables - NL Rijkswaterstaat"]
    assert result["skipped_members"] == [{"name": "pcablespicture", "title": "Power Cables picture",
                                          "reason": "only a picture"}]


def test_a_group_with_no_shape_members_is_refused_with_the_picture_way_out(monkeypatch):
    legend = [{"layerName": "ne_10m_coastline", "title": "ne_10m_coastline", "rules": []}]
    fake_server(monkeypatch, legend, saved("lines.json"))
    with pytest.raises(Refused) as refused:
        asyncio.run(emodnet.download_group(POWER_CABLES, REGION, {}))
    assert refused.value.status == 422
    assert "ne_10m_coastline (ne_10m_coastline) is not in the layer list" in refused.value.message
    assert refused.value.message.endswith(group.AS_PICTURE_HINT)


def fake_picture(monkeypatch, image: Image.Image) -> None:
    """Answer emodnet.download_picture's GetMap from a picture made here, so no server is asked."""

    async def fake_get_picture(client, layer, title, region, width, height):
        return png(image)

    monkeypatch.setattr(fetch, "get_picture", fake_get_picture)


def test_download_picture_returns_the_entry_and_the_png_as_base64(monkeypatch):
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((2, 2), (255, 0, 0, 255))
    fake_picture(monkeypatch, image)
    result = asyncio.run(emodnet.download_picture(VESSELS, REGION))
    assert result["kind"] == "picture"
    assert result["layer"]["data"] == "Rastermaps/emodnet_vesseldensity_allavg.png"
    assert (result["width"], result["height"]) == (1024, 936)
    assert base64.b64decode(result["png_base64"]) == png(image)
    assert result["bytes"] == len(png(image))


def test_download_picture_refuses_a_fully_see_through_picture(monkeypatch):
    fake_picture(monkeypatch, Image.new("RGBA", (8, 8), (0, 0, 0, 0)))
    with pytest.raises(Refused) as refused:
        asyncio.run(emodnet.download_picture(VESSELS, REGION))
    assert refused.value.status == 422
    assert refused.value.message.startswith("Nothing from Vessel Density lies in this region: its picture is empty.")


def test_download_picture_refuses_the_team_geoserver(monkeypatch):
    fake_picture(monkeypatch, Image.new("RGBA", (8, 8), (255, 0, 0, 255)))
    geoserver = dict(VESSELS, source="geoserver")
    with pytest.raises(Refused) as refused:
        asyncio.run(emodnet.download_picture(geoserver, REGION))
    assert refused.value.status == 422


def test_download_layer_sends_each_kind_its_own_way(monkeypatch):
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
    shapes = dict(VESSELS, kind="shapes")
    asyncio.run(emodnet.download_layer(shapes, REGION, False, {}))
    asyncio.run(emodnet.download_layer(shapes, REGION, True, {}))
    asyncio.run(emodnet.download_layer(VESSELS, REGION, False, {}))
    asyncio.run(emodnet.download_layer(POWER_CABLES, REGION, False, {}))
    assert asked == ["shapes", "picture", "picture", "group"]
