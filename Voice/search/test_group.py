"""Tests for group.py, which merges the members of a layer group into one AugGIS layer.

    python -m pytest Voice/search

legend_group_powercables.json is the real legend of EMODnet's "Power Cables" group; the
shapes are the saved answers in test_data/. No server is asked. Downloading a group is
tested in test_emodnet.py and test_geoserver.py.
"""

import json
from pathlib import Path

import pytest

import colours
import group
from refused import Refused
from test_convert import assert_auggis_can_load

DATA = Path(__file__).parent / "test_data"
REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
SERVER = "https://ows.emodnet-humanactivities.eu/wms"
POWER_CABLES = {"source": "emodnet", "name": "powercables", "url": SERVER, "spoken": "Power Cables", "kind": "group"}


def saved(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def cable_members(*collections: dict) -> list[dict]:
    """The first members of the real Power Cables legend, each given one of these collections."""
    members = group.legend_members(POWER_CABLES, saved("legend_group_powercables.json")["Legend"])
    picked = []
    for member, collection in zip(members, collections):
        member["collection"] = collection
        picked.append(member)
    return picked


def test_legend_members_keeps_each_members_title_and_rules():
    members = group.legend_members(POWER_CABLES, saved("legend_group_powercables.json")["Legend"])
    assert [member["name"] for member in members] == ["pcablesnve", "pcablesrijks", "pcablesshom", "pcablesbshcontis"]
    assert members[1]["title"] == "Power Cables - NL Rijkswaterstaat"
    assert len(members[1]["rules"]) == 1


def test_legend_members_leaves_out_a_member_with_the_groups_own_name():
    legend = [{"layerName": "coastlines", "title": "Coastlines"}, {"layerName": "emodnet:coastlines_lines", "title": "Lines"}]
    coastlines = {"name": "coastlines"}
    assert [member["name"] for member in group.legend_members(coastlines, legend)] == ["emodnet:coastlines_lines"]


def test_member_layer_tries_the_name_without_its_workspace_on_the_same_server():
    shapes = {"name": "pcablesrijks", "url": SERVER, "kind": "shapes"}
    layers_by_server = {(SERVER, "pcablesrijks"): shapes}
    assert group.member_layer(POWER_CABLES, "emodnet:pcablesrijks", layers_by_server) is shapes
    elsewhere = dict(POWER_CABLES, url="https://ows.emodnet-bathymetry.eu/wms")
    assert group.member_layer(elsewhere, "pcablesrijks", layers_by_server) is None


def test_why_not_shapes_names_each_reason():
    assert group.why_not_shapes({"kind": "shapes"}) is None
    assert group.why_not_shapes(None) == "not in the layer list"
    assert group.why_not_shapes({"kind": "group"}) == "a group itself"
    assert group.why_not_shapes({"kind": "picture"}) == "only a picture"


def test_members_merge_into_one_layer_with_one_type_per_member():
    members = cable_members(saved("lines.json"), saved("lines.json"))
    result = group.build_group_entry("Power Cables", members, REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)

    assert entry["name"] == "Power Cables (EMODnet)"
    assert entry["tags"] == ["Line"]
    assert [type_entry["name"] for type_entry in entry["types"]] == ["Power Cables - NO NVE",
                                                                     "Power Cables - NL Rijkswaterstaat"]
    assert entry["types"][0]["lineColor"] == "#1E1E1EFF"
    assert entry["types"][1]["lineColor"] == "#666666FF"
    assert result["colours"] == group.COLOURS_PER_MEMBER
    assert result["objects"] == 4
    assert [report["objects"] for report in result["members"]] == [2, 2]


def test_every_object_is_typed_by_its_member_and_names_it_in_its_metadata():
    members = cable_members(saved("lines.json"), saved("lines.json"))
    entry = group.build_group_entry("Power Cables", members, REGION)["layer"]
    assert [vector_object["types"] for vector_object in entry["data"]] == [[0], [0], [1], [1]]
    first = entry["data"][0]["metadata"]
    assert first["member"] == "Power Cables - NO NVE"
    assert first["name"] == "Pipe 1"
    assert entry["data"][2]["metadata"]["member"] == "Power Cables - NL Rijkswaterstaat"


def test_a_member_with_nothing_in_the_region_gets_no_type():
    empty = {"type": "FeatureCollection", "features": []}
    members = cable_members(empty, saved("lines.json"))
    result = group.build_group_entry("Power Cables", members, REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert [type_entry["name"] for type_entry in entry["types"]] == ["Power Cables - NL Rijkswaterstaat"]
    assert result["members"][0]["objects"] == 0
    assert all(vector_object["types"] == [0] for vector_object in entry["data"])


def test_mixed_geometries_take_the_most_common_one_and_count_the_rest():
    members = cable_members(saved("polygons.json"), saved("points.json"))
    result = group.build_group_entry("Habitats", members, REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Polygon"]
    assert result["objects"] == 3
    assert result["members"][1]["other_geometry"] == 2
    assert result["members"][1]["objects"] == 0
    assert "the group also has 2 points" in result["geometry"]
    assert "left out, because an AugGIS layer holds one geometry: 2 points of Power Cables - NL Rijkswaterstaat"         in result["geometry"]
    assert result["left_out_geometry"] == [{"name": "pcablesrijks", "title": "Power Cables - NL Rijkswaterstaat",
                                            "geometry": "points", "objects": 2}]


def test_points_outside_the_region_are_not_named_as_another_geometry():
    outside = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {}, "geometry": {"type": "Point", "coordinates": [0.0, 0.0]}}]}
    members = cable_members(saved("polygons.json"), outside)
    result = group.build_group_entry("Habitats", members, REGION)
    assert result["left_out_geometry"] == []
    assert result["members"][1]["left_out"] == 1
    assert result["geometry"] == "polygons"


def test_a_single_geometry_group_says_only_its_geometry():
    members = cable_members(saved("lines.json"), saved("lines.json"))
    result = group.build_group_entry("Power Cables", members, REGION)
    assert result["geometry"] == "lines"
    assert result["left_out_geometry"] == []


def test_a_line_layer_keeps_polygons_as_their_outlines():
    lines = saved("lines.json")
    lines["features"].append(lines["features"][0])
    members = cable_members(lines, saved("polygons.json"))
    # 4 lines against 3 polygons: the layer is lines.
    result = group.build_group_entry("Cables", members, REGION)
    entry = result["layer"]
    assert_auggis_can_load(entry)
    assert entry["tags"] == ["Line"]

    polygons = result["members"][1]
    assert polygons["outlines"] == 3
    # 3 outlines plus the outline of the 1 hole.
    assert polygons["objects"] == 4
    assert polygons["other_geometry"] == 0
    assert all(vector_object["gaps"] == [] for vector_object in entry["data"])
    assert "outlines" in result["geometry"]


def test_a_member_with_several_rules_keeps_its_first_rules_colour_and_the_answer_says_so():
    members = cable_members(saved("polygons.json"))
    members[0]["rules"] = saved("legend_simple.json")["Legend"][0]["rules"]
    result = group.build_group_entry("Wind Farms", members, REGION)
    entry = result["layer"]
    assert len(entry["types"]) == 1
    first_rule = colours.rule_colours(members[0]["rules"][0], colours.SPARE_COLOURS[0])
    assert entry["types"][0]["polygonColor"] == first_rule["polygon"]
    assert "1 member(s) have several legend rules" in result["colours"]


def test_a_member_whose_legend_draws_nothing_gets_a_spare_colour():
    members = cable_members(saved("lines.json"), saved("lines.json"))
    members[1]["rules"] = []
    entry = group.build_group_entry("Cables", members, REGION)["layer"]
    assert entry["types"][1]["lineColor"] == colours.SPARE_COLOURS[1] + "FF"


def test_a_group_with_nothing_in_the_region_is_refused_in_one_sentence():
    empty = {"type": "FeatureCollection", "features": []}
    with pytest.raises(Refused) as refused:
        group.build_group_entry("Power Cables", cable_members(empty, empty), REGION)
    assert refused.value.status == 422
    assert refused.value.message == "Nothing from Power Cables lies in this region (2 of its layers were asked)."


def test_members_with_the_same_legend_colour_get_a_spare_colour_each():
    members = cable_members(saved("lines.json"), saved("lines.json"), saved("lines.json"))
    same_rule = [{"symbolizers": [{"Line": {"stroke": "#0000FF"}}]}]
    for member in members:
        member["rules"] = same_rule
    result = group.build_group_entry("Cables", members, REGION, "geoserver")
    line_colours = [type_entry["lineColor"] for type_entry in result["layer"]["types"]]
    assert line_colours == ["#0000FFFF", colours.SPARE_COLOURS[0] + "FF", colours.SPARE_COLOURS[1] + "FF"]
    assert "2 member(s) had the same colour as an earlier member" in result["colours"]
    assert result["layer"]["name"] == "Cables (team GeoServer)"


def test_a_spare_colour_already_drawn_by_an_earlier_member_is_passed_over():
    members = cable_members(saved("lines.json"), saved("lines.json"))
    first_spare = [{"symbolizers": [{"Line": {"stroke": colours.SPARE_COLOURS[0]}}]}]
    for member in members:
        member["rules"] = first_spare
    result = group.build_group_entry("Cables", members, REGION)
    line_colours = [type_entry["lineColor"] for type_entry in result["layer"]["types"]]
    assert line_colours == [colours.SPARE_COLOURS[0] + "FF", colours.SPARE_COLOURS[1] + "FF"]
    assert "1 member(s) had the same colour as an earlier member" in result["colours"]


def test_a_member_whose_server_sent_fewer_shapes_than_it_matched_is_named():
    held = saved("lines.json")
    held["numberMatched"] = len(held["features"]) + 5
    result = group.build_group_entry("Cables", cable_members(saved("lines.json"), held), REGION)
    assert result["held_back"].startswith(result["members"][1]["title"] + ": the server has ")
    assert "so 5 are missing" in result["held_back"]
