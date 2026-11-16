"""Tests for measure.py, on shapes made here, so no server is asked.

    python -m pytest Voice/search

Squares are given in metres (EPSG:3035), so a 1,000 m square is 1 km².
"""

import pytest

import measure
from refused import Refused

REGION = [0.0, 0.0, 10_000.0, 10_000.0]


def square(x: float, y: float, side: float, name: str = "") -> dict:
    ring = [[x, y], [x + side, y], [x + side, y + side], [x, y + side], [x, y]]
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def line(points: list[list[float]], name: str = "") -> dict:
    return {"type": "Feature", "properties": {"NAME": name}, "geometry": {"type": "LineString", "coordinates": points}}


def shapes(*features) -> list:
    return measure.shapes_in_region({"type": "FeatureCollection", "features": list(features)}, REGION)


def test_shapes_outside_the_region_are_dropped_and_shapes_across_its_edge_are_cut():
    found = shapes(square(20_000, 20_000, 1000), square(9_500, 0, 1000, "Edge"))
    assert len(found) == 1
    assert found[0].name == "Edge"
    assert found[0].geometry.area == 500 * 1000


def test_area_counts_overlapping_shapes_once():
    result = measure.answer("area", "Farms", shapes(square(0, 0, 1000), square(500, 0, 1000)), "", [])
    assert result["value"] == 1.5
    assert result["unit"] == "km²"
    assert "1.50 km²" in result["line"]


def test_length_of_lines_in_km():
    result = measure.answer("length", "Cables", shapes(line([[0, 0], [3000, 0]]), line([[0, 100], [0, 1100]])), "", [])
    assert result["value"] == 4.0
    assert "4.0 km" in result["line"]


def test_count_names_the_shapes():
    result = measure.answer("count", "Farms", shapes(square(0, 0, 100, "A"), square(500, 0, 100, "B")), "", [])
    assert result["value"] == 2
    assert result["line"] == "2 shapes of Farms lie on the map's area: A, B."


def test_overlap_gives_the_shared_area_its_share_and_which_shapes():
    farms = shapes(square(0, 0, 1000, "Inside"), square(5000, 5000, 1000, "Outside"))
    natura = shapes(square(500, 0, 2000, "Site"))
    result = measure.answer("overlap", "Farms", farms, "Natura", natura)
    assert result["value"] == 0.5
    assert result["details"] == ["Inside"]
    assert "(25.0% of its area on the map)" in result["line"]


def test_overlap_with_nothing_shared_says_so():
    result = measure.answer("overlap", "Farms", shapes(square(0, 0, 1000)), "Natura", shapes(square(5000, 0, 1000)))
    assert result["value"] == 0.0
    assert result["line"] == "None of Farms lies inside Natura on the map's area."


def test_overlap_of_lines_with_areas_gives_the_km_inside():
    cables = shapes(line([[0, 250], [3000, 250]], "Cable A"), line([[0, 9000], [3000, 9000]], "Cable B"))
    result = measure.answer("overlap", "Cables", cables, "Natura", shapes(square(0, 0, 500)))
    assert result["value"] == 0.5
    assert result["unit"] == "km"
    assert result["details"] == ["Cable A"]
    assert "(8.3% of its length on the map)" in result["line"]


def test_overlap_of_areas_with_lines_is_refused():
    with pytest.raises(Refused) as refused:
        measure.answer("overlap", "Natura", shapes(square(0, 0, 500)), "Cables", shapes(line([[0, 0], [1000, 0]])))
    assert refused.value.status == 422


def test_against_compares_one_layer_with_each_other_layer():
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
    assert "Natura: 0.50 km² shared" in result["line"]
    assert "Cables: 1 shapes touch it: Farm" in result["line"]
    assert "Wrecks: no contact, closest 4.0 km" in result["line"]
    assert "Empty: nothing of it on the map" in result["line"]


def test_inside_lists_the_shapes_that_touch():
    cables = shapes(line([[0, 500], [3000, 500]], "Crossing"), line([[0, 9000], [3000, 9000]], "Far"))
    result = measure.answer("inside", "Cables", cables, "Farms", shapes(square(1000, 0, 1000)))
    assert result["value"] == 1
    assert result["details"] == ["Crossing"]


def test_distance_names_the_closest_pair():
    farms = shapes(square(0, 0, 1000, "Near farm"), square(8000, 8000, 1000, "Far farm"))
    cables = shapes(line([[1968, 0], [1968, 1000]], "Cable 1"))
    result = measure.answer("distance", "Farms", farms, "Cables", cables)
    assert result["value"] == 968
    assert result["line"] == "The closest Farms comes to Cables is 968 m, between Near farm and Cable 1."


def test_distance_of_touching_layers_is_zero():
    result = measure.answer("distance", "Farms", shapes(square(0, 0, 1000)), "Sites", shapes(square(500, 0, 1000)))
    assert result["value"] == 0
    assert "touch or overlap" in result["line"]


def test_a_layer_with_nothing_on_the_map_is_refused_in_words():
    with pytest.raises(Refused) as refused:
        measure.answer("count", "Farms", [], "", [])
    assert refused.value.message == "Nothing of Farms lies on the map's area."


def test_a_broken_geometry_is_skipped_not_fatal():
    bowtie = {"type": "Feature", "properties": {},
              "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1000, 1000], [1000, 0], [0, 1000], [0, 0]]]}}
    nothing = {"type": "Feature", "properties": {}, "geometry": None}
    found = shapes(bowtie, nothing)
    assert len(found) == 1
    assert found[0].geometry.area == 500_000
