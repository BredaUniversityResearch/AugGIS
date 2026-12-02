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
    assert "Cables: touched by 1 shape: Farm" in result["line"]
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


def point(x: float, y: float, name: str = "") -> dict:
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Point", "coordinates": [x, y]}}


def test_compare_matches_shapes_in_both_and_names_the_ones_only_in_one():
    first = shapes(square(0, 0, 1000, "Alpha"), square(3000, 0, 1000, "Beta"))
    second = shapes(square(100, 0, 1000, "Alpha 2"), square(6000, 0, 1000, "Gamma"))
    result = measure.answer("compare", "Farms (team GeoServer)", first, "Farms (EMODnet)", second)
    assert result["value"] == 1
    assert "has 2 shapes on the map's area and Farms (EMODnet) has 2: 1 of the first and 1 of the second match" in result["line"]
    assert "Only in Farms (team GeoServer): 1 shape: Beta." in result["line"]
    assert "Only in Farms (EMODnet): 1 shape: Gamma." in result["line"]
    assert "0.90 km² in both" in result["line"]
    assert result["details"] == ["Beta", "Gamma"]


def test_compare_matches_one_shape_with_the_parcels_it_is_drawn_as_in_the_other():
    whole = shapes(square(0, 0, 2000, "Farm"))
    parcels = shapes(square(0, 0, 1000), square(1000, 0, 1000), square(0, 1000, 1000), square(1000, 1000, 1000))
    result = measure.answer("compare", "A", whole, "B", parcels)
    assert result["value"] == 1
    assert "has 1 shape on the map's area and B has 4: 1 of the first and 4 of the second match" in result["line"]
    assert "Only in" not in result["line"]


def test_compare_does_not_match_a_shape_that_only_overlaps_a_little():
    result = measure.answer("compare", "A", shapes(square(0, 0, 1000)), "B", shapes(square(600, 0, 1000)))
    assert result["value"] == 0


def test_compare_matches_lines_within_100_m_and_not_further():
    first = shapes(line([[0, 500], [3000, 500]], "Near"), line([[0, 5000], [3000, 5000]], "Far"))
    second = shapes(line([[0, 550], [3000, 550]]), line([[0, 5600], [3000, 5600]]))
    result = measure.answer("compare", "A", first, "B", second)
    assert result["value"] == 1
    assert "Only in A: 1 shape: Far." in result["line"]
    assert "Lengths: 6.0 km and 6.0 km." in result["line"]


def test_compare_matches_points_within_100_m():
    first = shapes(point(1000, 1000, "Here"), point(5000, 5000, "There"))
    second = shapes(point(1080, 1000))
    result = measure.answer("compare", "A", first, "B", second)
    assert result["value"] == 1
    assert "Only in A: 1 shape: There." in result["line"]


def test_compare_of_areas_with_lines_is_refused_in_words():
    with pytest.raises(Refused) as refused:
        measure.answer("compare", "Farms", shapes(square(0, 0, 1000)), "Cables", shapes(line([[0, 0], [10, 10]])))
    assert refused.value.status == 422
    assert "Farms holds areas and Cables holds lines" in refused.value.message

def test_describe_reads_the_servers_description():
    layer = {"source": "emodnet", "spoken": "Wind Farms (Polygons)", "abstract": "Offshore wind farms in Europe."}
    result = measure.describe(layer)
    assert result["line"] == "Wind Farms (Polygons) (EMODnet), as its server describes it: Offshore wind farms in Europe."
    assert result["value"] is None


def test_describe_says_when_the_server_gives_none():
    layer = {"source": "geoserver", "spoken": "Wind Farms"}
    assert measure.describe(layer)["line"] == "Wind Farms (team GeoServer) has no description on its server."


def test_a_long_description_is_cut_at_a_sentence_end():
    text = "One sentence here. " * 200
    short = measure.shortened(text.strip())
    assert len(short) <= measure.MAX_DESCRIPTION_CHARS + 2
    assert short.endswith("here. …")


def test_area_says_what_shapes_cut_by_the_edge_measure_whole():
    collection = {"type": "FeatureCollection", "features": [
        square(1_000, 1_000, 1_000, "Inside"),
        square(9_000, 1_000, 2_000, "Borssele"),
    ]}
    shapes = measure.shapes_in_region(collection, REGION)
    result = measure.answer("area", "Wind Farms", shapes, "", [])
    assert result["value"] == 3.0
    assert result["line"].endswith("1 shape: Borssele reaches past the map's edge; measured whole, it is 5.00 km².")
    assert "whole = " in result["working"]


def test_area_wholly_inside_adds_nothing():
    collection = {"type": "FeatureCollection", "features": [square(1_000, 1_000, 1_000, "Inside")]}
    shapes = measure.shapes_in_region(collection, REGION)
    result = measure.answer("area", "Wind Farms", shapes, "", [])
    assert "edge" not in result["line"]
    assert "whole" not in result["working"]


def test_length_says_what_lines_cut_by_the_edge_measure_whole():
    line = {"type": "Feature", "properties": {"name": "Cable"},
            "geometry": {"type": "LineString", "coordinates": [[5_000, 5_000], [15_000, 5_000]]}}
    shapes = measure.shapes_in_region({"type": "FeatureCollection", "features": [line]}, REGION)
    result = measure.answer("length", "Cables", shapes, "", [])
    assert result["value"] == 5.0
    assert result["line"].endswith("measured whole, it is 10.0 km.")


def test_a_table_layer_is_measured_on_the_shapes_it_came_with():
    import asyncio
    collection = {"type": "FeatureCollection", "features": [square(1_000, 1_000, 1_000, "Mine")]}
    layer = {"source": "table", "name": "My Zones", "spoken": "My Zones", "geojson": collection}
    assert measure.title_of(layer) == "My Zones"
    assert asyncio.run(measure.collection_of(layer, REGION)) is collection
    result = asyncio.run(measure.measure_layers("area", layer, None, REGION))
    assert result["value"] == 1.0
    assert result["line"].startswith("My Zones covers 1.00 km²")



def test_placeholder_names_count_as_no_name():
    assert measure.name_of({"name": "n/a"}) == ""
    assert measure.name_of({"name": " N/A "}) == ""
    assert measure.name_of({"name": "unknown"}) == ""
    assert measure.name_of({"name": "KARINA"}) == "KARINA"
