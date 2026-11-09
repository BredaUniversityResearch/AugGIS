"""Tests for colours.py, which turns a layer's legend rules into its types and their colours.

    python -m pytest Voice/search

They read the saved legends in test_data/ and ask no server.
"""

import json
from pathlib import Path

import pytest

import colours

DATA = Path(__file__).parent / "test_data"


def saved(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def rules(name: str) -> list[dict]:
    return saved(name)["Legend"][0]["rules"]


def test_hex_colour_puts_the_opacity_in_the_4th_byte():
    assert colours.hex_colour("#85e2ec", "0.2") == "#85E2EC33"
    assert colours.hex_colour("#009BB8", "1.0") == "#009BB8FF"
    assert colours.hex_colour("#009BB8", None) == "#009BB8FF"


def test_hex_colour_refuses_what_is_not_rrggbb():
    assert colours.hex_colour("red", "1") is None
    assert colours.hex_colour("#FFF", "1") is None
    assert colours.hex_colour(None, "1") is None


def test_simple_condition_reads_one_attribute_equals_one_value():
    assert colours.simple_condition({"filter": "[status = 'Approved']"}) == ("status", "Approved")
    assert colours.simple_condition({}) is None


def test_simple_condition_refuses_and_or_and_comparisons():
    with pytest.raises(ValueError):
        colours.simple_condition({"filter": "[mw_fshn > '0' AND mw_fshn <= '1']"})


def test_the_generic_style_gives_each_geometry_its_own_rule():
    generic = saved("geoserver_legend_telecom_group.json")["Legend"][0]["rules"]
    line_rules = colours.rules_for_geometry(generic, "Line")
    assert [rule["title"] for rule in line_rules] == ["Blue Line"]
    assert "filter" not in line_rules[0]
    polygon_rules = colours.rules_for_geometry(generic, "Polygon")
    assert [rule["title"] for rule in polygon_rules] == ["Grey Polygon"]
    point_rules = colours.rules_for_geometry(generic, "Point")
    assert [rule["title"] for rule in point_rules] == ["Red Square Point"]


def test_rules_for_geometry_leaves_other_filters_alone():
    simple = rules("legend_simple.json")
    assert colours.rules_for_geometry(simple, "Polygon") == simple
    assert colours.rules_for_geometry(None, "Line") is None


# One saved legend per row: what the layer's types are called, the colour each shows in for
# the layer's geometry, and where that colour came from.
LEGEND_CASES = [
    ("legend_simple.json", "Polygon", colours.COLOURS_FROM_LEGEND, [
        ("Approved", "#85E2EC33", "the rule's fill"),
        ("Production", "#E6B77433", "the rule's fill"),
    ]),
    ("legend_no_filter.json", "Polygon", colours.COLOURS_FROM_LEGEND, [
        ("Layer title", "#C8A27A80", "the rule's fill"),
    ]),
    ("legend_complex.json", "Polygon", colours.COLOURS_COMPLEX, [
        ("Layer title", "#C8F760FF", "the rule's fill"),
    ]),
    ("legend_points_lines.json", "Line", colours.COLOURS_FROM_LEGEND, [
        ("Active", "#007800FF", "the rule's outline or line"),
        ("Operational", "#3CB44BFF", colours.FROM_SPARE),
        ("Removed", "#4363D8FF", colours.FROM_SPARE),
    ]),
    ("legend_points_lines.json", "Point", colours.COLOURS_FROM_LEGEND, [
        ("Active", "#E6194BFF", colours.FROM_SPARE),
        ("Operational", "#3CB44BFF", colours.FROM_SPARE),
        ("Removed", "#8284B8CC", "the rule's point mark"),
    ]),
    ("geoserver_legend_telecom_group.json", "Line", colours.COLOURS_FROM_LEGEND, [
        ("Layer title", "#0000FFFF", "the rule's outline or line"),
    ]),
]


@pytest.mark.parametrize("name, tag, outcome, expected", LEGEND_CASES)
def test_a_saved_legend_becomes_these_types(name, tag, outcome, expected):
    planned, how = colours.plan_types("Layer title", rules(name), tag)
    assert how == outcome

    field = tag.lower()
    got = []
    for planned_type in planned:
        shown = planned_type["colours"]
        got.append((planned_type["title"], shown[field], shown["from"][field]))
    assert got == expected


def test_a_legend_that_did_not_load_gives_one_grey_type():
    planned, how = colours.plan_types("Layer title", None, "Polygon")
    assert how == colours.COLOURS_NO_LEGEND
    assert len(planned) == 1
    assert planned[0]["colours"]["polygon"] == colours.OTHER_COLOUR + colours.SEE_THROUGH
    assert planned[0]["colours"]["from"]["polygon"] == colours.FROM_NO_LEGEND


def test_a_shape_that_matches_no_rule_gets_other_and_so_does_the_next_one():
    planned, how = colours.plan_types("Layer title", rules("legend_simple.json"), "Polygon")
    assert colours.type_for({"status": "Production"}, planned) == 1
    assert colours.type_for({"status": "Planned"}, planned) == 2
    assert colours.type_for({}, planned) == 2
    assert [entry["name"] for entry in colours.type_entries(planned)] == ["Approved", "Production", "Other"]
    assert colours.colour_sources(planned)[2]["polygon"] == colours.FROM_NO_RULE
