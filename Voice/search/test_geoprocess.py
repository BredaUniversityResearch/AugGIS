"""Tests for geoprocess.py on made-up shapes in a 10 km box."""

import pytest

import geoprocess
from testkit import BOX, line, shapes, square
from refused import Refused


def run(op: str, a: list, b: list | None = None, distance: float | None = None) -> dict:
    if b is None:
        return geoprocess.run(op, "Farms", a, "", [], distance, BOX)
    return geoprocess.run(op, "Farms", a, "Sites", b, distance, BOX)


def farm(x: float, y: float, side: float, properties: dict) -> dict:
    feature = square(x, y, side)
    feature["properties"] = properties
    return feature


ROUTE = line([[0, 500], [3000, 500]], "Route")
LEFT = shapes(square(0, 0, 1000, "North"))
RIGHT = shapes(square(500, 0, 1000))


@pytest.mark.parametrize("start, distance, title", [
    (square(4000, 4000, 1000), 500, "500 m around Farms"),
    (square(0, 0, 1000), 1000, "1.0 km around Farms"),
], ids=["grows", "cut to region"])
def test_buffer(start, distance, title):
    """1 km² plus 4 strips plus 4 quarter circles, or the one quarter of a corner square that lies in the box."""
    result = run("buffer", shapes(start), distance=distance)
    assert 3.77 < result["value"] < 3.79
    assert result["title"] == title


@pytest.mark.parametrize("op, a, b, value, unit", [
    ("dissolve", shapes(square(0, 0, 1000), square(500, 0, 1000)), None, 1.5, "km²"),
    ("intersect", LEFT, RIGHT, 0.5, "km²"),
    ("intersect", shapes(ROUTE), shapes(square(1000, 0, 1000)), 1.0, "km"),
    ("union", LEFT, RIGHT, 1.5, "km²"),
    ("symmetric_difference", LEFT, RIGHT, 1.0, "km²"),
    ("difference", LEFT, RIGHT, 0.5, "km²"),
    ("clip", shapes(square(0, 0, 1000), square(5000, 5000, 1000)), RIGHT, 0.5, "km²"),
    ("hull", shapes(square(0, 0, 1000), square(2000, 0, 1000)), None, 3.0, "km²"),
    ("centroid", shapes(square(0, 0, 1000), square(3000, 0, 1000)), None, 2, "points"),
])
def test_measure_of_result(op, a, b, value, unit):
    result = run(op, a, b)
    assert result["value"] == value
    assert result["unit"] == unit


def test_dissolve_gives_one_shape():
    assert len(run("dissolve", shapes(square(0, 0, 1000), square(500, 0, 1000)))["shapes"]) == 1


@pytest.mark.parametrize("op, a, b, details", [
    ("clip", shapes(square(0, 0, 1000, "North"), square(5000, 5000, 1000, "Far")), RIGHT, ["North"]),
    ("difference", LEFT, RIGHT, ["North"]),
    ("merge", shapes(square(0, 0, 1000, "A")), shapes(square(3000, 0, 1000, "B")), ["A", "B"]),
])
def test_keeps_shape_names(op, a, b, details):
    result = run(op, a, b)
    assert result["details"] == details
    assert len(result["shapes"]) == len(details)


def test_clip_keeps_shape_data():
    farms = shapes(farm(0, 0, 1000, {"name": "North", "status": "Production"}))
    result = run("clip", farms, RIGHT)
    assert result["shapes"][0].properties["status"] == "Production"


@pytest.mark.parametrize("op, a, b, distance, hint", [
    ("intersect", LEFT, shapes(square(3000, 0, 1000)), None, "2.0 km"),
    ("intersect", LEFT, shapes(square(999, 0, 1000)), None, ""),
    ("difference", LEFT, shapes(square(0, 0, 2000)), None, "nothing is left"),
    ("union", shapes(ROUTE), LEFT, None, ""),
    ("combine", LEFT, shapes(ROUTE), None, ""),
    ("clip", LEFT, None, None, ""),
    ("buffer", LEFT, None, None, ""),
    ("buffer", LEFT, None, -5, ""),
    ("grow", LEFT, None, None, ""),
], ids=["no overlap", "sliver", "nothing left", "area op on lines", "combine areas with lines", "no second layer",
        "no distance", "negative distance", "unknown op"])
def test_refused(op, a, b, distance, hint):
    """An empty overlap says how far apart the layers are."""
    with pytest.raises(Refused) as refused:
        run(op, a, b, distance)
    assert hint in refused.value.message


def test_simplify_drops_points_on_a_straight_edge():
    ring = [[0, 0], [500, 1], [1000, 0], [1000, 1000], [0, 1000], [0, 0]]
    bumpy = {"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
    result = run("simplify", shapes(bumpy), distance=10)
    assert "5 points" in result["line"]


def test_entry_is_one_computed_layer_in_one_colour():
    result = run("intersect", LEFT, RIGHT)
    built = geoprocess.entry_of(result["title"], result["shapes"], BOX)
    layer = built["layer"]
    assert layer["name"] == "Farms inside Sites (computed)"
    assert layer["tags"] == ["Polygon"]
    assert len(layer["types"]) == 1
    assert built["objects"] == 1
    assert layer["data"][0]["types"] == [0]


def test_combine_matches_shapes():
    first = shapes(square(0, 0, 1000, "Alpha"), square(3000, 0, 1000, "Beta"))
    second = shapes(square(50, 0, 1000, "Alpha 2"), square(6000, 0, 1000, "Gamma"))
    result = run("combine", first, second)
    assert result["details"] == ["Alpha", "Beta", "Gamma"]
    assert result["title"] == "Farms combined with Sites"
    found_in = [one.properties["found in"] for one in result["shapes"]]
    assert found_in.count("both") == 1
    assert len(found_in) == 3


def test_combine_merges_data():
    """Missing data is filled from either source; a different value is kept under the other source's name."""
    first = shapes(farm(0, 0, 1000, {"Name": "Mermaid", "Capacity_i": "224-305", "status": "authorised"}))
    second = shapes(farm(50, 0, 1000, {"name": "Mermaid", "power_mw": 369.6, "status": "Production", "notes": None}))
    result = run("combine", first, second)
    made = result["shapes"][0].properties
    assert made["Capacity_i"] == "224-305"
    assert made["power_mw"] == 369.6
    assert made["status"] == "authorised"
    assert made["status (Sites)"] == "Production"
    assert "notes" not in made
    assert "name (Sites)" not in made
    assert made["found in"] == "both"

    metadata = geoprocess.entry_of(result["title"], result["shapes"], BOX)["layer"]["data"][0]["metadata"]
    assert metadata["power_mw"] == "369.6"
    assert metadata["found in"] == "both"


def test_combine_joins_farm_and_its_parcels():
    whole = shapes(farm(0, 0, 2000, {"name": "Borssele"}))
    parcels = shapes(farm(0, 0, 1000, {"name": "Kavel I"}), farm(1000, 0, 1000, {"name": "Kavel II"}),
                     farm(0, 1400, 1000, {"name": "Kavel III"}))
    result = run("combine", whole, parcels)
    assert len(result["shapes"]) == 1
    made = result["shapes"][0]
    assert made.properties["name"] == "Borssele"
    assert made.properties["name (Sites)"] == "Kavel I; Kavel II; Kavel III"
    assert made.geometry.area == 4_400_000


@pytest.mark.parametrize("second, km", [
    (line([[0, 540], [4000, 540]], "Long"), 4.0),
    (line([[1000, 540], [5000, 540]], "Longer"), 4.9),
], ids=["same pipeline", "stretch only in one"])
def test_combine_lines(second, km):
    result = run("combine", shapes(line([[0, 500], [3000, 500]], "Short")), shapes(second))
    assert len(result["shapes"]) == 1
    assert result["value"] == km


def test_combine_same_in_either_order():
    first = shapes(square(0, 0, 1000), square(3000, 0, 1000))
    second = shapes(square(200, 0, 1000), square(6000, 0, 1000))
    one_way = run("combine", first, second)
    other_way = run("combine", second, first)
    assert one_way["value"] == other_way["value"]
    assert len(one_way["shapes"]) == len(other_way["shapes"])


def test_colour_by_source():
    farms = shapes(square(1_000, 1_000, 1_000, "Farm"))
    zones = shapes(square(5_000, 5_000, 1_000, "Zone"))
    merged = geoprocess.run("merge", "Wind Farms", farms, "Natura", zones, None, BOX)
    assert [one.properties["from"] for one in merged["shapes"]] == ["Wind Farms", "Natura"]
    assert [planned["title"] for planned in merged["planned"]] == ["Wind Farms", "Natura"]
    built = geoprocess.entry_of(merged["title"], merged["shapes"], BOX, merged["planned"])
    assert [item["types"][0] for item in built["layer"]["data"]] == [0, 1]
    layer_types = built["layer"]["types"]
    assert layer_types[0]["polygonColor"] != layer_types[1]["polygonColor"]

    a = shapes(square(1_000, 1_000, 1_000, "Same"), square(7_000, 7_000, 500, "Only A"))
    b = shapes(square(1_000, 1_000, 1_000, "Same"))
    combined = geoprocess.run("combine", "EMODnet farms", a, "Team farms", b, None, BOX)
    assert [planned["title"] for planned in combined["planned"]] == ["both", "EMODnet farms", "Team farms"]


def test_merge_of_areas_and_lines_gives_two_layers():
    farms = shapes(square(1_000, 1_000, 1_000, "Farm"))
    cables = shapes(line([[0, 5_000], [9_000, 5_000]], "Cable"))
    result = geoprocess.run("merge", "Wind Farms", farms, "Cables", cables, None, BOX)
    built = geoprocess.entry_of(result["title"], result["shapes"], BOX, result["planned"])
    assert built["layer"]["name"] == "Wind Farms with Cables (computed)"
    assert len(built["more_layers"]) == 1
    extra = built["more_layers"][0]
    assert extra["name"].startswith("Wind Farms with Cables (")
    assert extra["tags"] != built["layer"]["tags"]
    assert {built["layer"]["tags"][0], extra["tags"][0]} == {"Polygon", "Line"}
