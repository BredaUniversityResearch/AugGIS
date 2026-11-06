"""Tests for download.py, the fetch-then-convert steps EMODnet and the team GeoServer share.

    python -m pytest Voice/search

fetch.get_shapes, fetch.get_legend and fetch.get_picture are swapped for functions that hand
back saved data from test_data/, so no server is asked. They are swapped in fetch.py because
that is where download.py looks them up.
"""

import asyncio
import json
import time
from pathlib import Path

import pytest

import download
import fetch
from refused import Refused
from test_convert import assert_auggis_can_load

DATA = Path(__file__).parent / "test_data"
REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
WIND_FARMS = {"source": "emodnet", "name": "windfarmspoly", "url": "https://ows.emodnet-humanactivities.eu/wms",
              "wfs_name": "emodnet:windfarmspoly", "wfs_url": "https://ows.emodnet-humanactivities.eu/wfs"}


def saved(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def fake_shapes_and_legend(monkeypatch, legend: list[dict] | None) -> None:
    """Answer the shape request with polygons.json and the legend request with this legend."""

    async def fake_shapes(client, layer, title, region):
        return saved("polygons.json")

    async def fake_legend(client, layer):
        return legend

    monkeypatch.setattr(fetch, "get_shapes", fake_shapes)
    monkeypatch.setattr(fetch, "get_legend", fake_legend)


def member(name: str) -> dict:
    layer = {"source": "emodnet", "wfs_name": name, "wfs_url": "https://ows.emodnet-humanactivities.eu/wfs"}
    return {"name": name, "title": "Cables " + name, "rules": [], "layer": layer}


def fail_one_member(monkeypatch, failing: str) -> None:
    """Answer every member's shapes with lines.json, except the member called failing, which is too slow."""

    async def fake_shapes(client, layer, title, region):
        if layer["wfs_name"] == failing:
            raise Refused(504, "EMODnet did not send " + title + " in time; try again in a minute.")
        return saved("lines.json")

    monkeypatch.setattr(fetch, "get_shapes", fake_shapes)


def test_download_shapes_builds_the_entry_and_times_each_step(monkeypatch):
    fake_shapes_and_legend(monkeypatch, saved("legend_simple.json")["Legend"])
    result = asyncio.run(download.download_shapes(None, WIND_FARMS, "Wind Farms", REGION, time.perf_counter()))
    assert_auggis_can_load(result["layer"])
    assert result["kind"] == "shapes"
    assert result["title"] == "Wind Farms"
    assert result["matched"] == 2
    assert result["held_back"] == ""
    assert [type_entry["name"] for type_entry in result["layer"]["types"]] == ["Approved", "Production", "Other"]
    assert set(result["timings_ms"]) == {"shapes", "legend", "convert", "total"}


def test_download_shapes_without_a_legend_still_gives_the_shapes(monkeypatch):
    fake_shapes_and_legend(monkeypatch, None)
    result = asyncio.run(download.download_shapes(None, WIND_FARMS, "Wind Farms", REGION, time.perf_counter()))
    assert result["objects"] == 3
    assert result["colours"] == "single colour, the legend did not load"


def test_download_members_names_a_member_whose_download_failed(monkeypatch):
    fail_one_member(monkeypatch, "pcablesshom")
    to_fetch = [member("pcablesrijks"), member("pcablesshom")]
    result = asyncio.run(download.download_members(None, "Power Cables", to_fetch, [], REGION, "emodnet",
                                                   time.perf_counter()))
    assert result["kind"] == "group"
    assert [type_entry["name"] for type_entry in result["layer"]["types"]] == ["Cables pcablesrijks"]
    assert result["skipped_members"] == [{"name": "pcablesshom", "title": "Cables pcablesshom",
                                          "reason": "EMODnet did not send Cables pcablesshom in time; try again "
                                                    + "in a minute."}]
    assert set(result["timings_ms"]) == {"shapes", "convert", "total"}


def test_download_members_refuses_when_every_member_failed(monkeypatch):
    fail_one_member(monkeypatch, "pcablesshom")
    with pytest.raises(Refused) as refused:
        asyncio.run(download.download_members(None, "Power Cables", [member("pcablesshom")], [], REGION, "emodnet",
                                              time.perf_counter()))
    assert refused.value.status == 502
    assert refused.value.message.startswith("None of the 1 layers in Power Cables could be downloaded: EMODnet")


def test_fetch_picture_refuses_a_picture_that_cannot_be_read(monkeypatch):
    async def fake_get_picture(client, layer, title, region, width, height):
        return b"not a png"

    monkeypatch.setattr(fetch, "get_picture", fake_get_picture)
    with pytest.raises(Refused) as refused:
        asyncio.run(download.fetch_picture(None, WIND_FARMS, "Wind Farms", REGION, time.perf_counter()))
    assert refused.value.status == 502
    assert refused.value.message == "EMODnet sent a picture of Wind Farms that cannot be read."
