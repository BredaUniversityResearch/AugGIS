"""Tests for measure.py on made-up shapes in a 10 km box."""

import asyncio

import pytest

import measure
from testkit import BOX, line, point, shapes, square
from refused import Refused


def test_shapes_in_region():
    """Shapes outside are dropped, shapes across the edge are cut, broken geometries are skipped."""
    found = shapes(square(20_000, 20_000, 1000), square(9_500, 0, 1000, "Edge"))
    assert [one.name for one in found] == ["Edge"]
    assert found[0].geometry.area == 500 * 1000

    bowtie = {"type": "Feature", "properties": {},
              "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1000, 1000], [1000, 0], [0, 1000], [0, 0]]]}}
    nothing = {"type": "Feature", "properties": {}, "geometry": None}
    found = shapes(bowtie, nothing)
    assert len(found) == 1
    assert found[0].geometry.area == 500_000


@pytest.mark.parametrize("op, features, value, unit", [
    ("area", [square(0, 0, 1000), square(500, 0, 1000)], 1.5, "km²"),
    ("length", [line([[0, 0], [3000, 0]]), line([[0, 100], [0, 1100]])], 4.0, "km"),
    ("count", [square(0, 0, 100, "A"), square(500, 0, 100, "B")], 2, "shapes"),
])
def test_measure_one_layer(op, features, value, unit):
    """Overlapping shapes count once."""
    result = measure.answer(op, "Farms", shapes(*features), "", [])
    assert result["value"] == value
    assert result["unit"] == unit
    assert "edge" not in result["line"]


@pytest.mark.parametrize("op, feature, value, whole", [
    ("area", square(9_000, 1_000, 2_000, "Borssele"), 3.0, "5.00 km²"),
    ("length", line([[5_000, 5_000], [15_000, 5_000]], "Cable"), 5.0, "10.0 km"),
])
def test_shape_past_edge_measured_whole(op, feature, value, whole):
    result = measure.answer(op, "Farms", shapes(square(1_000, 1_000, 1_000), feature), "", [])
    assert result["value"] == value
    assert "past the map's edge" in result["line"]
    assert whole in result["line"]
    assert feature["properties"]["name"] in result["line"]


@pytest.mark.parametrize("a, b, value, unit, details, share", [
    ([square(0, 0, 1000, "Inside"), square(5000, 5000, 1000, "Outside")], [square(500, 0, 2000)],
     0.5, "km²", ["Inside"], "25.0%"),
    ([square(0, 0, 1000, "One"), square(500, 0, 1000, "Two")], [square(0, 0, 2000)],
     1.5, "km²", ["One", "Two"], "100.0%"),
    ([square(0, 0, 1000)], [square(5000, 0, 1000)], 0.0, "km²", [], ""),
    ([line([[0, 250], [3000, 250]], "Cable A"), line([[0, 9000], [3000, 9000]], "Cable B")], [square(0, 0, 500)],
     0.5, "km", ["Cable A"], "8.3%"),
], ids=["areas", "overlapping areas count once", "nothing shared", "lines in areas"])
def test_overlap(a, b, value, unit, details, share):
    result = measure.answer("overlap", "Farms", shapes(*a), "Natura", shapes(*b))
    assert result["value"] == value
    assert result["unit"] == unit
    assert result["details"] == details
    assert share in result["line"]


@pytest.mark.parametrize("op, a, b, hint", [
    ("overlap", [square(0, 0, 500)], [line([[0, 0], [1000, 0]])], ""),
    ("compare", [square(0, 0, 1000)], [line([[0, 0], [10, 10]])], "holds lines"),
    ("count", [], [], "Farms"),
], ids=["overlap of areas with lines", "compare areas with lines", "nothing on the map"])
def test_refused(op, a, b, hint):
    with pytest.raises(Refused) as refused:
        measure.answer(op, "Farms", shapes(*a), "Cables", shapes(*b))
    assert refused.value.status == 422
    assert hint in refused.value.message


def test_distance_within_one_shape_is_refused():
    farm = shapes(square(0, 0, 100, "A"))
    with pytest.raises(Refused) as refused:
        measure.answer("distance", "Farms", farm, "Farms", farm)
    assert refused.value.status == 422


def test_against_each_other_layer():
    farms = shapes(square(0, 0, 1000, "Farm"))
    others = [
        ("Natura", shapes(square(500, 0, 1000))),
        ("Cables", shapes(line([[0, 500], [3000, 500]], "Cable"))),
        ("Wrecks", shapes(square(5000, 0, 100))),
        ("Empty", []),
    ]
    result = measure.answer_against("Farms", farms, others)
    assert result["value"] == 2
    assert result["details"] == ["Natura", "Cables"]
    assert "0.50 km²" in result["line"]
    assert "Farm" in result["line"]
    assert "4.0 km" in result["line"]
    assert "Empty" in result["line"]


def test_inside_lists_shapes_that_touch():
    cables = shapes(line([[0, 500], [3000, 500]], "Crossing"), line([[0, 9000], [3000, 9000]], "Far"))
    result = measure.answer("inside", "Cables", cables, "Farms", shapes(square(1000, 0, 1000)))
    assert result["value"] == 1
    assert result["details"] == ["Crossing"]


FARMS_IN_A_ROW = [square(0, 0, 100, "A"), square(1100, 0, 100, "B"), square(3100, 0, 100, "C")]


@pytest.mark.parametrize("a, b_title, b, value, words", [
    ([square(0, 0, 1000, "Near farm"), square(8000, 8000, 1000, "Far farm")], "Cables",
     [line([[1968, 0], [1968, 1000]], "Cable 1")], 968, ["968 m", "Near farm", "Cable 1"]),
    ([square(0, 0, 1000)], "Sites", [square(500, 0, 1000)], 0, []),
    (FARMS_IN_A_ROW, "Farms", FARMS_IN_A_ROW, 1967, ["2.0 km", "1.0 km", "A and B"]),
], ids=["closest pair", "touching", "within one layer"])
def test_distance(a, b_title, b, value, words):
    """Within one layer it is the average gap over every pair, plus the closest pair."""
    result = measure.answer("distance", "Farms", shapes(*a), b_title, shapes(*b))
    assert result["value"] == value
    for word in words:
        assert word in result["line"]


@pytest.mark.parametrize("first, second, matched, only_in_one", [
    ([square(0, 0, 1000, "Alpha"), square(3000, 0, 1000, "Beta")],
     [square(100, 0, 1000, "Alpha 2"), square(6000, 0, 1000, "Gamma")], 1, ["Beta", "Gamma"]),
    ([square(0, 0, 2000, "Farm")],
     [square(0, 0, 1000), square(1000, 0, 1000), square(0, 1000, 1000), square(1000, 1000, 1000)], 1, []),
    ([square(0, 0, 1000, "A")], [square(600, 0, 1000, "B")], 0, ["A", "B"]),
    ([line([[0, 500], [3000, 500]], "Near"), line([[0, 5000], [3000, 5000]], "Far")],
     [line([[0, 550], [3000, 550]]), line([[0, 5600], [3000, 5600]])], 1, ["Far"]),
    ([point(1000, 1000, "Here"), point(5000, 5000, "There")], [point(1080, 1000)], 1, ["There"]),
], ids=["areas", "one shape drawn as parcels", "small overlap", "lines within 100 m", "points within 100 m"])
def test_compare(first, second, matched, only_in_one):
    result = measure.answer("compare", "A", shapes(*first), "B", shapes(*second))
    assert result["value"] == matched
    assert result["details"] == only_in_one


@pytest.mark.parametrize("layer, words", [
    ({"source": "emodnet", "spoken": "Wind Farms (Polygons)", "abstract": "Offshore wind farms in Europe."},
     ["(EMODnet)", "Offshore wind farms in Europe."]),
    ({"source": "geoserver", "spoken": "Wind Farms"}, ["(team GeoServer)", "no description"]),
])
def test_describe(layer, words):
    result = measure.describe(layer)
    assert result["value"] is None
    for word in words:
        assert word in result["line"]


def test_long_description_cut_at_sentence_end():
    short = measure.shortened(("One sentence here. " * 200).strip())
    assert len(short) <= measure.MAX_DESCRIPTION_CHARS + 2
    assert short.endswith("here. …")


def test_table_layer_measured_on_its_own_shapes():
    collection = {"type": "FeatureCollection", "features": [square(1_000, 1_000, 1_000, "Mine")]}
    layer = {"source": "table", "name": "My Zones", "spoken": "My Zones", "geojson": collection}
    assert measure.title_of(layer) == "My Zones"
    assert asyncio.run(measure.collection_of(layer, BOX)) is collection
    result = asyncio.run(measure.measure_layers("area", layer, None, BOX))
    assert result["value"] == 1.0


@pytest.mark.parametrize("properties, name", [
    ({"name": "n/a"}, ""),
    ({"name": " N/A "}, ""),
    ({"name": "unknown"}, ""),
    ({"name": "KARINA"}, "KARINA"),
    ({"NAME": "KARINA"}, "KARINA"),
])
def test_name_of(properties, name):
    assert measure.name_of(properties) == name
