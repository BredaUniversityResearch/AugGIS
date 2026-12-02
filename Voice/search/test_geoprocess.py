"""Tests for geoprocess.py, on shapes made here, so no server is asked.

    python -m pytest Voice/search

Squares are given in metres (EPSG:3035), so a 1,000 m square is 1 km².
"""

import pytest

import geoprocess
import measure
from refused import Refused

REGION = [0.0, 0.0, 10_000.0, 10_000.0]


def square(x: float, y: float, side: float, name: str = "") -> dict:
    ring = [[x, y], [x + side, y], [x + side, y + side], [x, y + side], [x, y]]
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def line(points: list[list[float]], name: str = "") -> dict:
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "LineString", "coordinates": points}}


def shapes(*features) -> list:
    return measure.shapes_in_region({"type": "FeatureCollection", "features": list(features)}, REGION)


def run(op: str, a: list, b: list | None = None, distance: float | None = None) -> dict:
    if b is None:
        return geoprocess.run(op, "Farms", a, "", [], distance, REGION)
    return geoprocess.run(op, "Farms", a, "Sites", b, distance, REGION)


def test_buffer_grows_a_square_and_says_how_much_was_added():
    result = run("buffer", shapes(square(4000, 4000, 1000)), distance=500)
    # 1 km² + 4 strips of 0.5 km² + 4 quarter circles of radius 500 m, drawn with straight segments.
    assert 3.77 < result["value"] < 3.79
    assert result["title"] == "500 m around Farms"
    assert "more than the layer itself" in result["line"]


def test_a_buffer_is_cut_to_the_region():
    result = run("buffer", shapes(square(0, 0, 1000)), distance=1000)
    # Only the quarter that points into the region is kept: 1 + 1 + 1 km² and a quarter circle.
    assert 3.77 < result["value"] < 3.79


def test_dissolve_counts_overlapping_shapes_once():
    result = run("dissolve", shapes(square(0, 0, 1000), square(500, 0, 1000)))
    assert result["value"] == 1.5
    assert len(result["shapes"]) == 1


def test_intersect_gives_the_shared_area_as_one_shape():
    result = run("intersect", shapes(square(0, 0, 1000, "North")), shapes(square(500, 0, 1000)))
    assert result["value"] == 0.5
    assert result["unit"] == "km²"
    assert result["title"] == "Farms inside Sites"


def test_intersect_of_lines_and_areas_gives_the_lines_inside():
    route = line([[0, 500], [3000, 500]], "Route")
    result = run("intersect", shapes(route), shapes(square(1000, 0, 1000)))
    assert result["value"] == 1.0
    assert result["unit"] == "km"


def test_an_empty_overlap_is_refused_with_the_distance_between_the_layers():
    with pytest.raises(Refused) as refused:
        run("intersect", shapes(square(0, 0, 1000)), shapes(square(3000, 0, 1000)))
    assert refused.value.status == 422
    assert "2.0 km" in refused.value.message


def test_a_sliver_between_nearly_matching_outlines_is_not_an_overlap():
    with pytest.raises(Refused):
        run("intersect", shapes(square(0, 0, 1000)), shapes(square(999, 0, 1000)))


def test_clip_keeps_each_shape_and_its_name():
    farms = shapes(square(0, 0, 1000, "North"), square(5000, 5000, 1000, "Far"))
    result = run("clip", farms, shapes(square(500, 0, 1000)))
    assert len(result["shapes"]) == 1
    assert result["details"] == ["North"]
    assert result["value"] == 0.5


def test_difference_takes_the_other_layer_out():
    result = run("difference", shapes(square(0, 0, 1000, "North")), shapes(square(500, 0, 1000)))
    assert result["value"] == 0.5
    assert result["details"] == ["North"]


def test_difference_of_one_shape_says_shape_not_shapes():
    result = run("difference", shapes(square(0, 0, 1000, "North")), shapes(square(500, 0, 1000)))
    assert "in 1 shape" in result["line"]
    assert "1 shapes" not in result["line"]


def test_difference_with_nothing_left_is_refused():
    with pytest.raises(Refused) as refused:
        run("difference", shapes(square(0, 0, 1000)), shapes(square(0, 0, 2000)))
    assert "nothing is left" in refused.value.message


def test_union_and_symmetric_difference():
    a = shapes(square(0, 0, 1000))
    b = shapes(square(500, 0, 1000))
    assert run("union", a, b)["value"] == 1.5
    assert run("symmetric_difference", a, b)["value"] == 1.0


def test_merge_puts_both_layers_shapes_in_one_layer():
    result = run("merge", shapes(square(0, 0, 1000, "A")), shapes(square(3000, 0, 1000, "B")))
    assert len(result["shapes"]) == 2
    assert result["details"] == ["A", "B"]


def test_centroid_gives_one_point_inside_each_shape():
    result = run("centroid", shapes(square(0, 0, 1000, "A"), square(3000, 0, 1000, "B")))
    assert result["value"] == 2
    assert result["unit"] == "points"


def test_hull_closes_the_gap_between_two_squares():
    result = run("hull", shapes(square(0, 0, 1000), square(2000, 0, 1000)))
    assert result["value"] == 3.0


def test_simplify_drops_points_on_a_straight_edge():
    ring = [[0, 0], [500, 1], [1000, 0], [1000, 1000], [0, 1000], [0, 0]]
    bumpy = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
    result = run("simplify", shapes(bumpy), distance=10)
    assert "5 points" in result["line"]


def test_an_area_operation_on_lines_is_refused():
    route = line([[0, 500], [3000, 500]])
    with pytest.raises(Refused) as refused:
        run("union", shapes(route), shapes(square(0, 0, 1000)))
    assert refused.value.status == 422


def test_a_missing_layer_or_distance_is_refused():
    farms = shapes(square(0, 0, 1000))
    with pytest.raises(Refused):
        run("clip", farms)
    with pytest.raises(Refused):
        run("buffer", farms)
    with pytest.raises(Refused):
        run("buffer", farms, distance=-5)
    with pytest.raises(Refused):
        run("grow", farms)


def test_the_entry_is_one_computed_layer_in_one_colour():
    result = run("intersect", shapes(square(0, 0, 1000)), shapes(square(500, 0, 1000)))
    built = geoprocess.entry_of(result["title"], result["shapes"], REGION)
    layer = built["layer"]
    assert layer["name"] == "Farms inside Sites (computed)"
    assert layer["tags"] == ["Polygon"]
    assert len(layer["types"]) == 1
    assert built["objects"] == 1
    assert layer["data"][0]["types"] == [0]


def farm(x: float, y: float, side: float, properties: dict) -> dict:
    feature = square(x, y, side)
    feature["properties"] = properties
    return feature


def test_combine_makes_one_object_per_feature_and_keeps_the_ones_only_in_one():
    first = shapes(square(0, 0, 1000, "Alpha"), square(3000, 0, 1000, "Beta"))
    second = shapes(square(50, 0, 1000, "Alpha 2"), square(6000, 0, 1000, "Gamma"))
    result = run("combine", first, second)
    assert len(result["shapes"]) == 3
    assert result["details"] == ["Alpha", "Beta", "Gamma"]
    assert result["title"] == "Farms combined with Sites"
    assert "3 features" in result["line"]
    assert "1 in both" in result["line"]
    assert "1 only in the first: Beta." in result["line"]
    assert "1 only in the second: Gamma." in result["line"]


def test_combine_fills_each_sources_missing_data():
    first = shapes(farm(0, 0, 1000, {"Name": "Mermaid", "Capacity_i": "224-305", "Height_m": "150"}))
    second = shapes(farm(50, 0, 1000, {"name": "Mermaid", "power_mw": 369.6, "status": "Production", "notes": None}))
    made = run("combine", first, second)["shapes"][0]
    assert made.properties["Capacity_i"] == "224-305"
    assert made.properties["power_mw"] == 369.6
    assert made.properties["status"] == "Production"
    assert "notes" not in made.properties
    assert made.properties["found in"] == "both"


def test_combine_keeps_a_different_value_under_the_other_sources_name():
    first = shapes(farm(0, 0, 1000, {"name": "Mermaid", "status": "authorised"}))
    second = shapes(farm(50, 0, 1000, {"name": "Mermaid", "status": "Production"}))
    made = run("combine", first, second)["shapes"][0]
    assert made.properties["status"] == "authorised"
    assert made.properties["status (Sites)"] == "Production"
    assert "name (Sites)" not in made.properties


def test_combine_joins_a_farm_and_its_parcels_into_one_object_with_both_outlines():
    whole = shapes(farm(0, 0, 2000, {"name": "Borssele"}))
    parcels = shapes(farm(0, 0, 1000, {"name": "Kavel I"}), farm(1000, 0, 1000, {"name": "Kavel II"}),
                     farm(0, 1400, 1000, {"name": "Kavel III"}))
    result = run("combine", whole, parcels)
    assert len(result["shapes"]) == 1
    made = result["shapes"][0]
    assert made.properties["name"] == "Borssele"
    assert made.properties["name (Sites)"] == "Kavel I; Kavel II; Kavel III"
    assert made.geometry.area == 4_400_000


def test_combine_keeps_one_line_for_a_pipeline_both_sources_draw():
    first = shapes(line([[0, 500], [3000, 500]], "Short"))
    second = shapes(line([[0, 540], [4000, 540]], "Long"))
    result = run("combine", first, second)
    assert len(result["shapes"]) == 1
    assert result["value"] == 4.0
    assert result["shapes"][0].properties["found in"] == "both"


def test_combine_keeps_a_stretch_only_one_source_draws():
    first = shapes(line([[0, 500], [3000, 500]], "Long"))
    second = shapes(line([[1000, 540], [5000, 540]], "Longer"))
    result = run("combine", first, second)
    assert len(result["shapes"]) == 1
    assert result["value"] == 4.9


def test_combine_gives_the_same_outlines_in_either_order():
    first = shapes(square(0, 0, 1000), square(3000, 0, 1000))
    second = shapes(square(200, 0, 1000), square(6000, 0, 1000))
    one_way = run("combine", first, second)
    other_way = run("combine", second, first)
    assert one_way["value"] == other_way["value"]
    assert len(one_way["shapes"]) == len(other_way["shapes"])


def test_the_combined_entry_carries_the_data_to_the_headset():
    first = shapes(farm(0, 0, 1000, {"Name": "Mermaid", "Height_m": "150"}))
    second = shapes(farm(50, 0, 1000, {"name": "Mermaid", "power_mw": 369.6}))
    result = run("combine", first, second)
    built = geoprocess.entry_of(result["title"], result["shapes"], REGION)
    data = built["layer"]["data"][0]["metadata"]
    assert data["Height_m"] == "150"
    assert data["power_mw"] == "369.6"
    assert data["found in"] == "both"


def test_clip_keeps_each_shapes_data():
    farms = shapes(farm(0, 0, 1000, {"name": "North", "status": "Production"}))
    result = run("clip", farms, shapes(square(500, 0, 1000)))
    assert result["shapes"][0].properties["status"] == "Production"


def test_combine_of_areas_with_lines_is_refused():
    with pytest.raises(Refused) as refused:
        run("combine", shapes(square(0, 0, 1000)), shapes(line([[0, 500], [3000, 500]])))
    assert refused.value.status == 422


def test_a_merge_tags_each_shape_with_its_layer_and_colours_by_it():
    farms = shapes(square(1_000, 1_000, 1_000, "Farm"))
    zones = shapes(square(5_000, 5_000, 1_000, "Zone"))
    result = geoprocess.run("merge", "Wind Farms", farms, "Natura", zones, None, REGION)
    assert [one.properties["from"] for one in result["shapes"]] == ["Wind Farms", "Natura"]
    titles = [planned["title"] for planned in result["planned"]]
    assert titles == ["Wind Farms", "Natura"]
    built = geoprocess.entry_of(result["title"], result["shapes"], REGION, result["planned"])
    types = [item["types"][0] for item in built["layer"]["data"]]
    assert types == [0, 1]
    assert built["layer"]["types"][0]["polygonColor"] != built["layer"]["types"][1]["polygonColor"]


def test_a_combine_is_coloured_by_where_each_shape_was_found():
    a = shapes(square(1_000, 1_000, 1_000, "Same"), square(7_000, 7_000, 500, "Only A"))
    b = shapes(square(1_000, 1_000, 1_000, "Same"))
    result = geoprocess.run("combine", "EMODnet farms", a, "Team farms", b, None, REGION)
    assert [planned["title"] for planned in result["planned"]] == ["both", "EMODnet farms", "Team farms"]


def test_a_merge_of_areas_and_lines_comes_back_as_two_named_layers():
    farms = shapes(square(1_000, 1_000, 1_000, "Farm"))
    cables = shapes(line([[0, 5_000], [9_000, 5_000]], "Cable"))
    result = geoprocess.run("merge", "Wind Farms", farms, "Cables", cables, None, REGION)
    built = geoprocess.entry_of(result["title"], result["shapes"], REGION, result["planned"])
    assert built["layer"]["name"] == "Wind Farms with Cables (computed)"
    assert built["layer"]["tags"] in (["Polygon"], ["Line"])
    assert len(built["more_layers"]) == 1
    extra = built["more_layers"][0]
    assert extra["name"].startswith("Wind Farms with Cables (")
    assert extra["name"].endswith(") (computed)")
    assert extra["tags"] != built["layer"]["tags"]
