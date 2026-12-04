"""Tests for group.py, which merges the members of a layer group into one AugGIS layer.

legend_group_powercables.json is the real legend of EMODnet's "Power Cables" group.
"""

import pytest

import colours
import group
from testkit import COAST, assert_auggis_can_load, rules, saved
from refused import Refused

SERVER = "https://ows.emodnet-humanactivities.eu/wms"
POWER_CABLES = {"source": "emodnet", "name": "powercables", "url": SERVER, "spoken": "Power Cables", "kind": "group"}
EMPTY = {"type": "FeatureCollection", "features": []}


def cable_members(*collections: dict) -> list[dict]:
    """The first members of the real Power Cables legend, each given one of these collections."""
    members = group.legend_members(POWER_CABLES, saved("legend_group_powercables.json")["Legend"])
    picked = []
    for member, collection in zip(members, collections):
        member["collection"] = collection
        picked.append(member)
    return picked


def type_names(entry: dict) -> list[str]:
    return [type_entry["name"] for type_entry in entry["types"]]


def test_members_from_legend():
    """A legend entry with the group's own name is not a member."""
    members = group.legend_members(POWER_CABLES, saved("legend_group_powercables.json")["Legend"])
    assert [member["name"] for member in members] == ["pcablesnve", "pcablesrijks", "pcablesshom", "pcablesbshcontis"]
    assert members[1]["title"] == "Power Cables - NL Rijkswaterstaat"
    assert len(members[1]["rules"]) == 1

    legend = [{"layerName": "coastlines", "title": "Coastlines"}, {"layerName": "emodnet:coastlines_lines", "title": "Lines"}]
    assert [member["name"] for member in group.legend_members({"name": "coastlines"}, legend)] == ["emodnet:coastlines_lines"]


def test_member_layer_drops_workspace_on_same_server_only():
    shapes = {"name": "pcablesrijks", "url": SERVER, "kind": "shapes"}
    layers_by_server = {(SERVER, "pcablesrijks"): shapes}
    assert group.member_layer(POWER_CABLES, "emodnet:pcablesrijks", layers_by_server) is shapes
    elsewhere = dict(POWER_CABLES, url="https://ows.emodnet-bathymetry.eu/wms")
    assert group.member_layer(elsewhere, "pcablesrijks", layers_by_server) is None


@pytest.mark.parametrize("layer, reason", [
    ({"kind": "shapes"}, None),
    (None, "not in the layer list"),
    ({"kind": "group"}, "a group itself"),
    ({"kind": "picture"}, "only a picture"),
])
def test_why_not_shapes(layer, reason):
    assert group.why_not_shapes(layer) == reason


def test_members_merge_into_one_layer():
    result = group.build_group_entry("Power Cables", cable_members(saved("lines.json"), saved("lines.json")), COAST)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["name"] == "Power Cables (EMODnet)"
    assert entry["tags"] == ["Line"]
    assert type_names(entry) == ["Power Cables - NO NVE", "Power Cables - NL Rijkswaterstaat"]
    assert entry["types"][0]["lineColor"] == "#1E1E1EFF"
    assert entry["types"][1]["lineColor"] == "#666666FF"
    assert result["colours"] == group.COLOURS_PER_MEMBER
    assert result["objects"] == 4
    assert [report["objects"] for report in result["members"]] == [2, 2]
    assert result["geometry"] == "lines"
    assert result["left_out_geometry"] == []

    assert [vector_object["types"] for vector_object in entry["data"]] == [[0], [0], [1], [1]]
    assert entry["data"][0]["metadata"]["member"] == "Power Cables - NO NVE"
    assert entry["data"][0]["metadata"]["name"] == "Pipe 1"
    assert entry["data"][2]["metadata"]["member"] == "Power Cables - NL Rijkswaterstaat"


def test_member_with_nothing_in_region_gets_no_type():
    result = group.build_group_entry("Power Cables", cable_members(EMPTY, saved("lines.json")), COAST)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert type_names(entry) == ["Power Cables - NL Rijkswaterstaat"]
    assert result["members"][0]["objects"] == 0
    assert all(vector_object["types"] == [0] for vector_object in entry["data"])


def test_mixed_geometries():
    """The most common geometry wins and the rest is named; points outside the region are not counted as another geometry."""
    result = group.build_group_entry("Habitats", cable_members(saved("polygons.json"), saved("points.json")), COAST)
    assert_auggis_can_load(result["layer"])
    assert result["layer"]["tags"] == ["Polygon"]
    assert result["objects"] == 3
    assert result["members"][1]["other_geometry"] == 2
    assert result["members"][1]["objects"] == 0
    assert "2 points" in result["geometry"]
    assert result["left_out_geometry"] == [{"name": "pcablesrijks", "title": "Power Cables - NL Rijkswaterstaat",
                                            "geometry": "points", "objects": 2}]

    outside = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [0.0, 0.0]}}]}
    result = group.build_group_entry("Habitats", cable_members(saved("polygons.json"), outside), COAST)
    assert result["left_out_geometry"] == []
    assert result["members"][1]["left_out"] == 1
    assert result["geometry"] == "polygons"


def test_line_layer_keeps_polygons_as_outlines():
    lines = saved("lines.json")
    lines["features"].append(lines["features"][0])
    result = group.build_group_entry("Cables", cable_members(lines, saved("polygons.json")), COAST)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Line"]
    polygons = result["members"][1]
    assert polygons["outlines"] == 3
    # 3 outlines plus the outline of the 1 hole.
    assert polygons["objects"] == 4
    assert polygons["other_geometry"] == 0
    assert all(vector_object["gaps"] == [] for vector_object in entry["data"])


def test_member_missing_legend_uses_spare_colour():
    members = cable_members(saved("lines.json"), saved("lines.json"))
    members[1]["rules"] = []
    result = group.build_group_entry("Cables", members, COAST)
    assert [type_entry["lineColor"] for type_entry in result["layer"]["types"]] == [
        "#1E1E1EFF", colours.SPARE_COLOURS[1] + "FF",
    ]


def test_member_with_several_rules_keeps_first_colour():
    members = cable_members(saved("polygons.json"))
    members[0]["rules"] = rules("legend_simple.json")
    result = group.build_group_entry("Wind Farms", members, COAST)
    entry = result["layer"]
    assert len(entry["types"]) == 1
    first_rule = colours.rule_colours(members[0]["rules"][0], colours.SPARE_COLOURS[0])
    assert entry["types"][0]["polygonColor"] == first_rule["polygon"]
    assert "several legend rules" in result["colours"]


def test_nothing_in_region_is_refused():
    with pytest.raises(Refused) as refused:
        group.build_group_entry("Power Cables", cable_members(EMPTY, EMPTY), COAST)
    assert refused.value.status == 422
    assert "Power Cables" in refused.value.message
    assert "2 of its layers" in refused.value.message


def test_member_held_back_by_server_is_named():
    held = saved("lines.json")
    held["numberMatched"] = len(held["features"]) + 5
    result = group.build_group_entry("Cables", cable_members(saved("lines.json"), held), COAST)
    assert result["members"][1]["title"] in result["held_back"]
    assert "5 are missing" in result["held_back"]
