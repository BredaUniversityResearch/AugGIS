"""Tests for convert.py, which turns downloaded shapes and a legend into an AugGIS layer entry.

    python -m pytest Voice/search

They read the saved answers in test_data/ and ask no server, so they run without the
containers. Each entry is checked against what AugGIS needs to show a layer: the rules are
in assert_auggis_can_load, which test_group.py and test_geoserver.py use too.
"""

import json
from pathlib import Path

import pytest

import colours
import convert
from refused import Refused

DATA = Path(__file__).parent / "test_data"
REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]


def saved(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def rules(name: str) -> list[dict]:
    return saved(name)["Legend"][0]["rules"]


def is_point(value) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(isinstance(n, (int, float)) for n in value)


def assert_auggis_can_load(entry: dict) -> None:
    """The rules a vector layer entry must keep for AugGIS to load and draw it.

    ALayer.Validate drops a layer without "short" or "tags". The display methods pick a
    layer by its geometry tag, so it needs exactly one of Polygon, Line, Point.
    ADisplayMethod reads types[object.types[0]] without checking the index. VectorObject
    reads "metadata", not "meta", and loops over "gaps" without checking for null.
    """
    assert entry["name"]
    assert entry["short"]
    geometry_tags = [tag for tag in entry["tags"] if tag in ("Polygon", "Line", "Point")]
    assert len(geometry_tags) == 1
    assert entry["types"]
    assert entry["data"]

    for index, type_entry in enumerate(entry["types"]):
        assert type_entry["value"] == index
        for field in ("polygonColor", "lineColor", "pointColor"):
            colour = type_entry[field]
            assert colour.startswith("#") and len(colour) == 9
            int(colour[1:], 16)

    for vector_object in entry["data"]:
        assert set(vector_object) == {"points", "gaps", "types", "metadata"}
        assert vector_object["points"]
        assert all(is_point(point) for point in vector_object["points"])
        assert isinstance(vector_object["gaps"], list)
        for gap in vector_object["gaps"]:
            assert all(is_point(point) for point in gap)
        assert 0 <= vector_object["types"][0] < len(entry["types"])
        assert isinstance(vector_object["metadata"], dict)
        if geometry_tags == ["Point"]:
            assert len(vector_object["points"]) == 1

    json.dumps(entry)


def test_multipolygon_becomes_one_object_per_part_with_the_hole_as_a_gap():
    result = convert.build_entry("Wind Farms (Polygons)", saved("polygons.json"), rules("legend_simple.json"), REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)

    assert entry["tags"] == ["Polygon"]
    assert entry["name"] == "Wind Farms (Polygons) (EMODnet)"
    assert entry["short"] == entry["name"]
    assert result["features"] == 2
    assert result["objects"] == 3

    first_part, second_part, other_feature = entry["data"]
    assert len(first_part["gaps"]) == 1
    assert first_part["gaps"][0][0] == [3802000, 3142000]
    assert second_part["gaps"] == []
    assert second_part["points"][0] == [3820000, 3160000]


def test_legend_rules_become_types_and_shapes_get_the_rule_they_match():
    result = convert.build_entry("Wind Farms (Polygons)", saved("polygons.json"), rules("legend_simple.json"), REGION)
    entry = result["layer"]
    assert result["colours"] == colours.COLOURS_FROM_LEGEND

    names = [type_entry["name"] for type_entry in entry["types"]]
    assert names == ["Approved", "Production", "Other"]
    production = entry["types"][1]
    assert production["polygonColor"] == "#E6B77433"
    assert production["lineColor"] == "#B87500FF"

    assert entry["data"][0]["types"] == [1]
    assert entry["data"][1]["types"] == [1]
    assert entry["data"][2]["types"] == [2]


def test_metadata_keeps_attributes_as_text_and_drops_empty_ones():
    result = convert.build_entry("Wind Farms", saved("polygons.json"), rules("legend_simple.json"), REGION)
    first = result["layer"]["data"][0]["metadata"]
    assert first == {"name": "Borssele Kavel V", "status": "Production", "n_turbines": "2"}


def test_rules_after_one_without_a_filter_are_never_reached():
    result = convert.build_entry("Aggregates", saved("polygons.json"), rules("legend_no_filter.json"), REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert [type_entry["name"] for type_entry in entry["types"]] == ["Aggregates"]
    assert entry["types"][0]["polygonColor"] == "#C8A27A80"
    assert all(vector_object["types"] == [0] for vector_object in entry["data"])


def test_complex_rules_give_one_colour_from_the_first_rule():
    result = convert.build_entry("Fishing", saved("polygons.json"), rules("legend_complex.json"), REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert result["colours"] == colours.COLOURS_COMPLEX
    assert len(entry["types"]) == 1
    assert entry["types"][0]["name"] == "Fishing"
    assert entry["types"][0]["polygonColor"] == "#C8F760FF"


def test_a_legend_that_did_not_load_gives_one_grey_colour():
    result = convert.build_entry("Wind Farms", saved("polygons.json"), None, REGION)
    assert_auggis_can_load(result["layer"])
    assert result["colours"] == colours.COLOURS_NO_LEGEND
    assert len(result["layer"]["types"]) == 1


def test_points_outside_the_region_are_left_out():
    result = convert.build_entry("Platforms", saved("points.json"), rules("legend_points_lines.json"), REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Point"]
    assert result["objects"] == 2
    assert result["skipped"] == 1
    assert entry["data"][0]["points"] == [[3850000, 3200000]]


def test_point_colours_come_from_the_mark_or_a_spare_colour_for_an_icon():
    result = convert.build_entry("Platforms", saved("points.json"), rules("legend_points_lines.json"), REGION)
    types = result["layer"]["types"]
    operational = types[1]
    removed = types[2]
    assert removed["pointColor"] == "#8284B8CC"
    assert operational["pointColor"] == colours.SPARE_COLOURS[1] + "FF"
    assert result["layer"]["data"][0]["types"] == [1]
    assert result["layer"]["data"][1]["types"] == [2]


def test_multilinestring_becomes_one_object_per_line_with_the_top_line_colour():
    result = convert.build_entry("Pipelines", saved("lines.json"), rules("legend_points_lines.json"), REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Line"]
    assert result["objects"] == 2
    assert entry["types"][0]["lineColor"] == "#007800FF"
    assert entry["data"][0]["gaps"] == []


def test_shapes_of_another_geometry_become_a_layer_of_their_own():
    collection = saved("polygons.json")
    point = saved("points.json")["features"][1]
    collection["features"].append(point)
    result = convert.build_entry("Wind Farms", collection, rules("legend_simple.json"), REGION)
    assert result["layer"]["tags"] == ["Polygon"]
    assert len(result["more_layers"]) == 1
    extra = result["more_layers"][0]
    assert extra["tags"] == ["Point"]
    assert extra["name"] == result["layer"]["name"] + " (points)"
    assert len(extra["data"]) == 1
    assert result["objects"] == len(result["layer"]["data"]) + 1
    assert_auggis_can_load(extra)


def test_a_layer_of_one_geometry_has_no_more_layers():
    result = convert.build_entry("Wind Farms", saved("polygons.json"), rules("legend_simple.json"), REGION)
    assert result["more_layers"] == []


def test_nothing_in_the_region_is_refused():
    empty = {"type": "FeatureCollection", "features": []}
    with pytest.raises(Refused) as refused:
        convert.build_entry("Wind Farms", empty, None, REGION)
    assert refused.value.status == 422
    assert refused.value.message == "Nothing from Wind Farms lies in this region."


def test_only_points_outside_the_region_is_refused():
    collection = saved("points.json")
    del collection["features"][1]
    collection["features"][0]["geometry"]["coordinates"] = [[4500000, 3200000]]
    with pytest.raises(Refused):
        convert.build_entry("Platforms", collection, None, REGION)


def test_shapes_with_no_coordinates_are_skipped():
    collection = saved("polygons.json")
    empty_shapes = [
        {"type": "Polygon", "coordinates": []},
        {"type": "MultiPolygon", "coordinates": [[]]},
        None,
    ]
    for geometry in empty_shapes:
        collection["features"].append({"type": "Feature", "geometry": geometry, "properties": None})
    result = convert.build_entry("Wind Farms", collection, rules("legend_simple.json"), REGION)
    assert_auggis_can_load(result["layer"])
    assert result["skipped"] == 3


def test_a_point_with_no_position_is_skipped():
    collection = saved("points.json")
    collection["features"].append({"type": "Feature", "geometry": {"type": "Point", "coordinates": []}, "properties": {}})
    collection["features"].append({"type": "Feature", "geometry": {"type": "MultiPoint", "coordinates": [[]]}, "properties": {}})
    result = convert.build_entry("Platforms", collection, None, REGION)
    assert_auggis_can_load(result["layer"])


def test_metadata_writes_a_nested_value_as_json():
    values = convert.metadata({"links": ["a", "b"], "owner": {"name": "BSH"}, "active": True})
    assert values == {"links": '["a", "b"]', "owner": '{"name": "BSH"}', "active": "True"}


def test_a_generic_style_line_layer_gets_the_blue_line_not_one_colour_for_complex_rules():
    generic = saved("geoserver_legend_telecom_group.json")["Legend"][0]["rules"]
    result = convert.build_entry("Cables", saved("lines.json"), generic, REGION, "geoserver")
    assert result["colours"] == colours.COLOURS_FROM_LEGEND
    assert result["layer"]["types"][0]["lineColor"] == "#0000FFFF"
    assert result["layer"]["name"] == "Cables (team GeoServer)"


def test_a_layer_whose_first_shape_is_a_point_keeps_the_geometry_most_shapes_have():
    collection = saved("polygons.json")
    point = saved("points.json")["features"][1]
    collection["features"].insert(0, point)
    result = convert.build_entry("Wind Farms", collection, rules("legend_simple.json"), REGION)
    assert result["layer"]["tags"] == ["Polygon"]
    assert result["skipped"] == 0
    assert result["geometry"] == ("polygons; the layer mixed geometries, so these became layers of their own, "
                                  + "because an AugGIS layer holds one geometry: 1 points")
    assert_auggis_can_load(result["layer"])


def test_a_layer_of_one_geometry_says_only_its_geometry():
    result = convert.build_entry("Wind Farms", saved("polygons.json"), rules("legend_simple.json"), REGION)
    assert result["geometry"] == "polygons"


def test_held_back_names_the_shapes_the_server_did_not_send():
    assert convert.held_back_sentence("Wind Farms", 48, 48) == ""
    assert convert.held_back_sentence("Wind Farms", None, 48) == ""
    assert convert.held_back_sentence("Wind Farms", "unknown", 48) == ""
    sentence = convert.held_back_sentence("Wind Farms", 1200, 1000)
    assert sentence == "Wind Farms: the server has 1200 shapes in this region but sent only 1000, so 200 are missing from the layer."


def test_a_tie_goes_to_polygons_then_lines():
    assert convert.choose_tag({"Point": 3, "Polygon": 3}) == "Polygon"
    assert convert.choose_tag({"Point": 3, "Line": 3}) == "Line"
    assert convert.choose_tag({"Point": 4, "Line": 3}) == "Point"
    assert convert.choose_tag({}) is None
