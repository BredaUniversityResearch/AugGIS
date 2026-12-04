"""Tests for how catalogue.py tells shape layers, layer groups and pictures apart.

The XML is cut down from EMODnet Human Activities' real WMS capabilities.
"""

import json
import xml.etree.ElementTree as ElementTree

import pytest

import catalogue

SHAPE_NAMES = ["emodnet:windfarmspoly", "emodnet:pipelines", "tno:sediment", "bgs:sediment"]

WIND_FARMS = """<Layer xmlns="http://www.opengis.net/wms" queryable="1">
  <Name>windfarmspoly</Name><Title>Wind Farms (Polygons)</Title>
  <Style><Name>windfarmspoly</Name><Title>windfarmspoly</Title></Style>
</Layer>"""

POWER_CABLES = """<Layer xmlns="http://www.opengis.net/wms" queryable="1">
  <Name>powercables</Name><Title>Power Cables</Title>
  <Style><Name>default-style-powercables</Name><Title>powercables style</Title></Style>
</Layer>"""

NESTED_GROUP = """<Layer xmlns="http://www.opengis.net/wms">
  <Name>bgs:submerged_landscapes</Name><Title>Submerged landscapes</Title>
  <Layer><Name>bgs:peat</Name><Title>Peat</Title></Layer>
</Layer>"""


@pytest.mark.parametrize("wms, wfs", [
    ("https://ows.emodnet-humanactivities.eu/wms", "https://ows.emodnet-humanactivities.eu/wfs"),
    ("https://geo.vliz.be/geoserver/Emodnetbio/wms", "https://geo.vliz.be/geoserver/Emodnetbio/wfs"),
])
def test_wfs_address(wms, wfs):
    assert catalogue.wfs_address(wms) == wfs


@pytest.mark.parametrize("name, twin", [
    ("windfarmspoly", "emodnet:windfarmspoly"),
    ("tno:sediment", "tno:sediment"),
    ("sediment", None),
    ("routedensity_01", None),
])
def test_shape_twin(name, twin):
    """A bare name in two workspaces (sediment) is not guessed; a picture layer has no twin."""
    by_bare_name = catalogue.names_without_workspace(SHAPE_NAMES)
    assert catalogue.shape_twin(name, SHAPE_NAMES, by_bare_name) == twin


@pytest.mark.parametrize("xml, name, is_group", [
    (POWER_CABLES, "powercables", True),
    (NESTED_GROUP, "bgs:submerged_landscapes", True),
    (WIND_FARMS, "windfarmspoly", False),
])
def test_is_layer_group(xml, name, is_group):
    assert catalogue.is_layer_group(ElementTree.fromstring(xml), name) == is_group


@pytest.mark.parametrize("xml, description", [
    ("<Layer><Name>w</Name><Abstract>Offshore wind farms.\n\n  Updated   every year.</Abstract></Layer>",
     "Offshore wind farms. Updated every year."),
    ("<Layer><Name>w</Name></Layer>", ""),
])
def test_description_on_one_line(xml, description):
    assert catalogue.description_of(ElementTree.fromstring(xml)) == description


def test_saved_list_gets_current_server_addresses(tmp_path, monkeypatch):
    old_physics = "https://geoserver.emodnet-physics.eu/geoserver/emodnet/wms"
    saved_list = [{
        "source": "emodnet", "group": "Physics", "name": "EP_PLATFORMS", "kind": "shapes",
        "url": old_physics, "wfs_url": catalogue.wfs_address(old_physics), "wfs_name": "EMODnet:EP_PLATFORMS",
    }]
    cache = tmp_path / "catalogue.json"
    cache.write_text(json.dumps(saved_list), encoding="utf-8")
    monkeypatch.setattr(catalogue, "CACHE", cache)

    layer = catalogue.saved_layers("emodnet", "Physics")[0]
    assert layer["url"] == catalogue.EMODNET_SERVERS["Physics"]
    assert layer["wfs_url"] == "https://prod-geoserver.emodnet-physics.eu/geoserver/EMODnet/wfs"
