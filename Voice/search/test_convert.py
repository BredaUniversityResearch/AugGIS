"""Tests for convert.py, which turns downloaded shapes and a legend into an AugGIS layer entry.

The shapes and legends are the saved ones in test_data/.
"""

import pytest

import colours
import convert
from testkit import COAST, assert_auggis_can_load, rules, saved
from refused import Refused


def build(title: str, shapes_file: str, legend_file: str | None = "legend_simple.json", source: str = "emodnet") -> dict:
    legend = None
    if legend_file is not None:
        legend = rules(legend_file)
    return convert.build_entry(title, saved(shapes_file), legend, COAST, source)


def point_at(x: float, y: float) -> dict:
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [x, y]}, "properties": {}}


def test_multipolygon_parts_and_holes():
    """A MultiPolygon of 2 becomes 2 objects; the second ring of a polygon is its gap."""
    result = build("Wind Farms (Polygons)", "polygons.json")
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Polygon"]
    assert entry["name"] == "Wind Farms (Polygons) (EMODnet)"
    assert result["features"] == 2
    assert result["objects"] == 3
    assert result["more_layers"] == []
    assert result["geometry"] == "polygons"

    first_part, second_part, _ = entry["data"]
    assert len(first_part["gaps"]) == 1
    assert first_part["gaps"][0][0] == [3802000, 3142000]
    assert second_part["gaps"] == []
    assert second_part["points"][0] == [3820000, 3160000]
    assert first_part["metadata"] == {"name": "Borssele Kavel V", "status": "Production", "n_turbines": "2"}


def test_legend_rules_become_types():
    result = build("Wind Farms (Polygons)", "polygons.json")
    entry = result["layer"]
    assert result["colours"] == colours.COLOURS_FROM_LEGEND
    assert [type_entry["name"] for type_entry in entry["types"]] == ["Approved", "Production", "Other"]
    assert entry["types"][1]["polygonColor"] == "#E6B77433"
    assert entry["types"][1]["lineColor"] == "#B87500FF"
    assert [vector_object["types"] for vector_object in entry["data"]] == [[1], [1], [2]]


@pytest.mark.parametrize("title, shapes_file, legend_file, source, outcome, field, colour, layer_name", [
    ("Aggregates", "polygons.json", "legend_no_filter.json", "emodnet", colours.COLOURS_FROM_LEGEND,
     "polygonColor", "#C8A27A80", "Aggregates (EMODnet)"),
    ("Fishing", "polygons.json", "legend_complex.json", "emodnet", colours.COLOURS_COMPLEX,
     "polygonColor", "#C8F760FF", "Fishing (EMODnet)"),
    ("Cables", "lines.json", "geoserver_legend_telecom_group.json", "geoserver", colours.COLOURS_FROM_LEGEND,
     "lineColor", "#0000FFFF", "Cables (team GeoServer)"),
    ("Wind Farms", "polygons.json", None, "emodnet", colours.COLOURS_NO_LEGEND,
     "polygonColor", colours.OTHER_COLOUR + colours.SEE_THROUGH, "Wind Farms (EMODnet)"),
], ids=["no filter: later rules never reached", "complex rules", "generic style", "no legend"])
def test_one_type_layers(title, shapes_file, legend_file, source, outcome, field, colour, layer_name):
    result = build(title, shapes_file, legend_file, source)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["name"] == layer_name
    assert result["colours"] == outcome
    assert len(entry["types"]) == 1
    assert entry["types"][0]["name"] == title
    assert entry["types"][0][field] == colour
    assert all(vector_object["types"] == [0] for vector_object in entry["data"])


def test_points():
    """Points outside the region are left out; a point's colour comes from its mark, or a spare one for an icon."""
    result = build("Platforms", "points.json", "legend_points_lines.json")
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Point"]
    assert result["objects"] == 2
    assert result["skipped"] == 1
    assert entry["data"][0]["points"] == [[3850000, 3200000]]
    assert entry["types"][2]["pointColor"] == "#8284B8CC"
    assert entry["types"][1]["pointColor"] == colours.SPARE_COLOURS[1] + "FF"
    assert [vector_object["types"] for vector_object in entry["data"]] == [[1], [2]]


def test_multilinestring_one_object_per_line():
    result = build("Pipelines", "lines.json", "legend_points_lines.json")
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Line"]
    assert result["objects"] == 2
    assert entry["types"][0]["lineColor"] == "#007800FF"
    assert entry["data"][0]["gaps"] == []


@pytest.mark.parametrize("at", [2, 0], ids=["point last", "point first"])
def test_other_geometry_becomes_own_layer(at):
    """The geometry most objects have is the layer, wherever the odd one sits."""
    collection = saved("polygons.json")
    odd_point = saved("points.json")["features"][1]
    collection["features"].insert(at, odd_point)
    result = convert.build_entry("Wind Farms", collection, rules("legend_simple.json"), COAST)
    assert_auggis_can_load(result["layer"])
    assert result["layer"]["tags"] == ["Polygon"]
    assert result["skipped"] == 0
    extra = result["more_layers"][0]
    assert_auggis_can_load(extra)
    assert len(result["more_layers"]) == 1
    assert extra["tags"] == ["Point"]
    assert extra["name"] == result["layer"]["name"] + " (points)"
    assert len(extra["data"]) == 1
    assert result["objects"] == len(result["layer"]["data"]) + 1
    assert "1 points" in result["geometry"]


def test_points_outside_do_not_refuse_polygon_inside():
    collection = {"type": "FeatureCollection", "features": [saved("polygons.json")["features"][0]]}
    for _ in range(3):
        collection["features"].append(point_at(4500000, 3200000))
    result = convert.build_entry("Platforms", collection, None, COAST)
    assert_auggis_can_load(result["layer"])
    assert result["layer"]["tags"] == ["Polygon"]
    assert result["more_layers"] == []
    assert result["skipped"] == 3


def only_points_outside() -> dict:
    collection = saved("points.json")
    del collection["features"][1]
    collection["features"][0]["geometry"]["coordinates"] = [[4500000, 3200000]]
    return collection


@pytest.mark.parametrize("collection", [
    {"type": "FeatureCollection", "features": []},
    only_points_outside(),
], ids=["no shapes", "only points outside"])
def test_nothing_in_region_is_refused(collection):
    with pytest.raises(Refused) as refused:
        convert.build_entry("Wind Farms", collection, None, COAST)
    assert refused.value.status == 422
    assert "Wind Farms" in refused.value.message


def test_empty_shapes_are_skipped():
    collection = saved("polygons.json")
    for geometry in [{"type": "Polygon", "coordinates": []}, {"type": "MultiPolygon", "coordinates": [[]]}, None]:
        collection["features"].append({"type": "Feature", "geometry": geometry, "properties": None})
    result = convert.build_entry("Wind Farms", collection, rules("legend_simple.json"), COAST)
    assert_auggis_can_load(result["layer"])
    assert result["skipped"] == 3

    collection = saved("points.json")
    for geometry in [{"type": "Point", "coordinates": []}, {"type": "MultiPoint", "coordinates": [[]]}]:
        collection["features"].append({"type": "Feature", "geometry": geometry, "properties": {}})
    assert_auggis_can_load(convert.build_entry("Platforms", collection, None, COAST)["layer"])


def test_metadata_writes_nested_values_as_json():
    values = convert.metadata({"links": ["a", "b"], "owner": {"name": "BSH"}, "active": True})
    assert values == {"links": '["a", "b"]', "owner": '{"name": "BSH"}', "active": "True"}


@pytest.mark.parametrize("matched", [48, None, "unknown"])
def test_nothing_held_back(matched):
    assert convert.held_back_sentence("Wind Farms", matched, 48) == ""


def test_held_back_counts_missing_shapes():
    sentence = convert.held_back_sentence("Wind Farms", 1200, 1000)
    assert "1200" in sentence
    assert "1000" in sentence
    assert "200 are missing" in sentence


@pytest.mark.parametrize("counts, tag", [
    ({"Point": 3, "Polygon": 3}, "Polygon"),
    ({"Point": 3, "Line": 3}, "Line"),
    ({"Point": 4, "Line": 3}, "Point"),
    ({}, None),
])
def test_choose_tag(counts, tag):
    """A tie goes to polygons, then lines."""
    assert convert.choose_tag(counts) == tag
