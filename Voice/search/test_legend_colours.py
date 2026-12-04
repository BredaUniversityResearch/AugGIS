"""Tests for colours.py, which turns a layer's legend rules into its types and their colours.

The legends are the saved ones in test_data/.
"""

import pytest

import colours
from testkit import rules


@pytest.mark.parametrize("colour, opacity, expected", [
    ("#85e2ec", "0.2", "#85E2EC33"),
    ("#009BB8", "1.0", "#009BB8FF"),
    ("#009BB8", None, "#009BB8FF"),
    ("red", "1", None),
    ("#FFF", "1", None),
    (None, "1", None),
])
def test_hex_colour(colour, opacity, expected):
    assert colours.hex_colour(colour, opacity) == expected


def test_simple_condition():
    assert colours.simple_condition({"filter": "[status = 'Approved']"}) == ("status", "Approved")
    assert colours.simple_condition({}) is None
    with pytest.raises(ValueError):
        colours.simple_condition({"filter": "[mw_fshn > '0' AND mw_fshn <= '1']"})


@pytest.mark.parametrize("tag, title", [
    ("Line", "Blue Line"),
    ("Polygon", "Grey Polygon"),
    ("Point", "Red Square Point"),
])
def test_generic_style_has_one_rule_per_geometry(tag, title):
    kept = colours.rules_for_geometry(rules("geoserver_legend_telecom_group.json"), tag)
    assert [rule["title"] for rule in kept] == [title]


def test_rules_for_geometry_leaves_other_filters_alone():
    simple = rules("legend_simple.json")
    assert colours.rules_for_geometry(simple, "Polygon") == simple
    assert colours.rules_for_geometry(None, "Line") is None


# Per saved legend: the layer's types and the colour each shows in for the geometry.
LEGEND_CASES = [
    ("legend_simple.json", "Polygon", colours.COLOURS_FROM_LEGEND, [
        ("Approved", "#85E2EC33"),
        ("Production", "#E6B77433"),
    ]),
    ("legend_no_filter.json", "Polygon", colours.COLOURS_FROM_LEGEND, [
        ("Layer title", "#C8A27A80"),
    ]),
    ("legend_complex.json", "Polygon", colours.COLOURS_COMPLEX, [
        ("Layer title", "#C8F760FF"),
    ]),
    ("legend_points_lines.json", "Line", colours.COLOURS_FROM_LEGEND, [
        ("Active", "#007800FF"),
        ("Operational", "#3CB44BFF"),
        ("Removed", "#4363D8FF"),
    ]),
    ("legend_points_lines.json", "Point", colours.COLOURS_FROM_LEGEND, [
        ("Active", "#E6194BFF"),
        ("Operational", "#3CB44BFF"),
        ("Removed", "#8284B8CC"),
    ]),
    ("geoserver_legend_telecom_group.json", "Line", colours.COLOURS_FROM_LEGEND, [
        ("Layer title", "#0000FFFF"),
    ]),
    (None, "Polygon", colours.COLOURS_NO_LEGEND, [
        ("Layer title", colours.OTHER_COLOUR + colours.SEE_THROUGH),
    ]),
]


@pytest.mark.parametrize("name, tag, outcome, expected", LEGEND_CASES)
def test_saved_legend_types(name, tag, outcome, expected):
    legend = None
    if name is not None:
        legend = rules(name)
    planned, how = colours.plan_types("Layer title", legend, tag)
    assert how == outcome

    field = tag.lower()
    got = []
    for planned_type in planned:
        shown = planned_type["colours"]
        got.append((planned_type["title"], shown[field]))
    assert got == expected


def test_shape_matching_no_rule_is_other():
    planned, _ = colours.plan_types("Layer title", rules("legend_simple.json"), "Polygon")
    assert colours.type_for({"status": "Production"}, planned) == 1
    assert colours.type_for({"status": "Planned"}, planned) == 2
    assert colours.type_for({}, planned) == 2
    assert [entry["name"] for entry in colours.type_entries(planned)] == ["Approved", "Production", "Other"]
