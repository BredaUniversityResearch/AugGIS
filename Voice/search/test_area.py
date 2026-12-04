"""Tests for area.py and the layer boxes catalogue.py reads from the servers' capabilities."""

import xml.etree.ElementTree as ElementTree

import pytest

import area
import catalogue
from testkit import COAST

USA = [-124.73, 24.96, -66.97, 49.37]


def test_region_in_degrees_is_the_belgian_and_dutch_coast():
    west, south, east, north = area.region_in_degrees(COAST)
    assert 2.26 < west < 2.28
    assert 4.90 < east < 4.92
    assert 51.10 < south < 51.11
    assert 52.61 < north < 52.62


@pytest.mark.parametrize("layer_box, expected", [
    ([-16.59, 24.74, 27.73, 65.47], "yes"),
    (USA, "no"),
    (catalogue.SEA_BOXES["balticline"], "no"),
    (None, "unknown"),
])
def test_on_map(layer_box, expected):
    assert area.on_map(layer_box, area.region_in_degrees(COAST)) == expected


def test_box_words():
    words = area.box_words(USA)
    assert "124.7 W" in words
    assert "67.0 W" in words
    assert "25.0 N" in words
    assert "49.4 N" in words


WMTS = ('<Layer xmlns:ows="http://www.opengis.net/ows/1.1"><ows:WGS84BoundingBox>'
        "<ows:LowerCorner>{}</ows:LowerCorner><ows:UpperCorner>{}</ows:UpperCorner>"
        "</ows:WGS84BoundingBox></Layer>")
WMS = ('<Layer xmlns="http://www.opengis.net/wms"><EX_GeographicBoundingBox>'
       "<westBoundLongitude>-16.59</westBoundLongitude><eastBoundLongitude>27.73</eastBoundLongitude>"
       "<southBoundLatitude>24.74</southBoundLatitude><northBoundLatitude>65.47</northBoundLatitude>"
       "</EX_GeographicBoundingBox></Layer>")


@pytest.mark.parametrize("xml, reader, expected", [
    (WMTS.format("0.0 0.0", "-1.0 -1.0"), catalogue.wmts_box, None),
    (WMTS.format("-124.73 24.96", "-66.97 49.37"), catalogue.wmts_box, USA),
    (WMS, catalogue.wms_box, [-16.59, 24.74, 27.73, 65.47]),
])
def test_capabilities_box(xml, reader, expected):
    """The tile cache's placeholder box 0 0 / -1 -1 counts as no box."""
    assert reader(ElementTree.fromstring(xml)) == expected
