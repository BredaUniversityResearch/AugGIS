"""Tests for dataprocess.py on made-up shapes in a 10 km box."""

import pytest
from shapely.geometry import LineString, Point, box

import dataprocess
import plan
from testkit import BOX
from measure import Shape
from refused import Refused


def farm(name: str, left: float, bottom: float, size: float, capacity, status: str) -> Shape:
    return Shape(box(left, bottom, left + size, bottom + size), name, {"name": name, "capacity": capacity, "STATUS": status})


def spot(x: float, y: float, name: str = "") -> Shape:
    return Shape(Point(x, y), name, {})


FARMS = [
    farm("North", 1000, 7000, 2000, 300, "Production"),
    farm("East", 7000, 4000, 1000, 50, "Planned"),
    farm("South", 1000, 1000, 1000, 1200, "Planned"),
]
NATURA = [Shape(box(0, 6000, 5000, 10_000), "Dunes", {"name": "Dunes"})]
WRECKS = [spot(1500, 7500, "A"), spot(2500, 8500, "B"), spot(1200, 1200, "C"), spot(9000, 9000, "D")]
CABLE = [Shape(LineString([(0, 7500), (10_000, 7500)]), "cable", {})]
PLATFORMS = [spot(1000, 1000, "P1"), spot(8000, 8000, "P2"), spot(5000, 1000, "P3")]
PORTS = [spot(1000, 4000, "Harbour"), spot(9000, 9000, "Dock")]


def run(op, a, params=None, b=None, distance=None):
    b_title = ""
    if b is not None:
        b_title = "B"
    else:
        b = []
    if params is None:
        params = {}
    return dataprocess.run(op, "A", a, b_title, b, params, distance, BOX)


def names(made: dict) -> list[str]:
    return [one.name for one in made["shapes"]]


def numbered_wrecks(count: int) -> list[Shape]:
    wrecks = []
    for number in range(count):
        wrecks.append(spot(number, number, "Wreck " + str(number).zfill(3)))
    return wrecks


@pytest.mark.parametrize("params, kept", [
    ({"field": "status", "compare": "=", "value": "planned"}, ["East", "South"]),
    ({"field": "capacity", "compare": ">", "value": 100}, ["North", "South"]),
])
def test_filter(params, kept):
    """Field names and text values ignore capitals."""
    assert names(run("filter", FARMS, params)) == kept


@pytest.mark.parametrize("job, args, hint", [
    (run, ("filter", FARMS, {"field": "power", "compare": ">", "value": 1}), "capacity"),
    (run, ("peaks", FARMS), ""),
    (dataprocess.answer_shape, ("A", FARMS, "Borssele"), ""),
    (dataprocess.answer_where, ("Farms", [Shape(box(0, 0, 10, 10), "Rentel", {})], "nowhere", BOX), "Rentel"),
    (dataprocess.answer_share, ("Lanes", [Shape(LineString([(0, 0), (5, 5)]), "Lane", {})], BOX), ""),
    (plan.checked_steps, ([{"op": "filter", "of": "farms"}], ["farms"]), ""),
], ids=["unknown field", "peaks of no heatmap", "unknown shape", "where unknown shape", "share of lines",
        "filter step without field"])
def test_refused(job, args, hint):
    """A refusal that can help names what the layer does have."""
    with pytest.raises(Refused) as refused:
        job(*args)
    assert hint in refused.value.message


def test_select_inside_and_outside_keep_shapes_whole():
    inside = run("select_inside", FARMS, b=NATURA)
    outside = run("select_outside", FARMS, b=NATURA)
    assert names(inside) == ["North"]
    assert inside["shapes"][0].geometry.area == 2000 * 2000
    assert names(outside) == ["East", "South"]


def test_overlay_keeps_both_names():
    made = run("overlay", FARMS, b=NATURA)
    assert names(made) == ["North / Dunes"]
    assert made["shapes"][0].properties["overlap km²"] == 4.0


@pytest.mark.parametrize("others, counts", [
    (WRECKS, {"North": 2, "South": 1, "East": 0}),
    (CABLE, {"North": 1, "South": 0, "East": 0}),
])
def test_count_in(others, counts):
    made = run("count_in", FARMS, b=others)
    found = {}
    for one in made["shapes"]:
        found[one.name] = one.properties["count"]
    assert found == counts
    assert made["planned"] is not None


def test_nearest_area_to_area():
    made = run("nearest", FARMS, b=NATURA)
    distances = {}
    for one in made["shapes"]:
        distances[one.name] = one.properties["distance m"]
    assert distances["North"] == 0
    assert distances["South"] == 4000


def test_nearest_points_to_points_draws_lines():
    made = run("nearest", PLATFORMS, b=PORTS)
    lines = {}
    for one in made["lines"]:
        lines[one.name] = one
    assert len(lines) == 3
    assert list(lines["P1"].geometry.coords) == [(1000, 1000), (1000, 4000)]
    assert list(lines["P2"].geometry.coords) == [(8000, 8000), (9000, 9000)]
    assert lines["P1"].properties["nearest"] == "Harbour"
    assert lines["P1"].properties["distance m"] == 3000
    assert "class" in lines["P1"].properties


def test_nearest_line_ends_on_area_edge():
    """A point already inside the area gets no line."""
    points = [spot(6000, 8000, "outside"), spot(2000, 8000, "inside")]
    made = run("nearest", points, b=NATURA)
    assert len(made["lines"]) == 1
    line = made["lines"][0]
    assert line.name == "outside"
    assert list(line.geometry.coords) == [(6000, 8000), (5000, 8000)]
    assert line.properties["distance m"] == 1000


@pytest.mark.parametrize("op, params, column, shape, value", [
    ("normalize", {"field": "capacity", "method": "density"}, "capacity per km²", "North", 75.0),
    ("normalize", {"field": "capacity", "method": "density"}, "capacity per km²", "South", 1200.0),
    ("rescale", {"field": "capacity", "low": 0, "high": 100}, "capacity 0 to 100", "East", 0.0),
    ("rescale", {"field": "capacity", "low": 0, "high": 100}, "capacity 0 to 100", "South", 100.0),
    ("log", {"field": "capacity"}, "log of capacity", "East", pytest.approx(1.699, abs=0.001)),
])
def test_derived_field(op, params, column, shape, value):
    made = run(op, FARMS, params)
    values = {}
    for one in made["shapes"]:
        values[one.name] = one.properties[column]
    assert values[shape] == value


def test_classify():
    numbers = run("classify", FARMS, {"field": "capacity", "classes": 3})
    assert len(numbers["planned"]) == 3
    assert {one.properties["class"] for one in numbers["shapes"]} == {1, 3}

    text = run("classify", FARMS, {"field": "status"})
    assert [planned["title"] for planned in text["planned"]] == ["Planned", "Production"]


def test_heatmap_then_peaks():
    points = []
    for step in range(10):
        points.append(spot(2000 + step * 10, 2000))
    points.append(spot(8000, 8000))
    heat = run("heatmap", points, distance=1000)
    assert heat["unit"] == "per km²"
    peaks = run("peaks", heat["shapes"])
    assert len(peaks["shapes"]) == 1
    assert peaks["shapes"][0].geometry.distance(Point(2050, 2000)) < 1000


def test_top():
    assert names(run("top", FARMS, {"field": "capacity", "count": 2})) == ["South", "North"]
    made = dataprocess.answer_top("A", FARMS, {"field": "capacity", "count": 2})
    assert made["details"] == ["South", "North"]


def test_stats():
    numbers = dataprocess.answer_stats("A", FARMS, "capacity")
    assert numbers["unit"] == "mean"
    assert numbers["value"] == 516.7
    assert "1550 ÷ 3" in numbers["working"]

    text = dataprocess.answer_stats("A", FARMS, "status")
    assert text["details"][0] == "Planned"


SHARE_ZONE = [Shape(box(0, 0, 5_000, 2_000), "A", {})]
UNNAMED_MIX = [spot(1, 1, "beta"), spot(2, 2, "Alpha"), spot(3, 3, "beta"), spot(4, 4)]

ANSWERS = [
    (dataprocess.answer_pairs, ("A", FARMS, "B", NATURA), 1, ["North / Dunes"]),
    (dataprocess.answer_fields, ("A", FARMS), 3, ["capacity", "50 to 1200"]),
    (dataprocess.answer_shape, ("A", FARMS, "nor"), 4.0, ["North", "4.00 km²", "300"]),
    (dataprocess.answer_count_in, ("A", FARMS, "B", WRECKS), 3, ["North (2)"]),
    (dataprocess.answer_share, ("Zones", SHARE_ZONE, BOX), 10.0, ["10.0%", "100 km²"]),
    (dataprocess.answer_list, ("Wrecks", UNNAMED_MIX), 2, ["Alpha, beta", "1 more"]),
    (dataprocess.answer_list, ("Wrecks", numbered_wrecks(dataprocess.MAX_LISTED + 5)), dataprocess.MAX_LISTED + 5,
     ["5 more"]),
]


@pytest.mark.parametrize("job, args, value, words", ANSWERS,
                         ids=["pairs", "fields", "shape", "count in", "share", "list", "list past limit"])
def test_answer(job, args, value, words):
    made = job(*args)
    assert made["value"] == value
    for word in words:
        assert word in made["line"]


def test_where():
    borssele = Shape(box(3800000, 3140000, 3810000, 3150000), "Borssele", {})
    rentel = Shape(box(3900000, 3250000, 3905000, 3255000), "Rentel", {})
    coast = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
    found = dataprocess.answer_where("Wind Farms", [borssele, rentel], "borss", coast)
    assert found["details"] == ["Borssele"]
    assert "south-west" in found["line"]
    assert "51." in found["line"]

    whole = box(-1000, 4000, 2000, 6000)
    edge = Shape(whole.intersection(box(*BOX)), "Edge Farm", {}, whole)
    past = dataprocess.answer_where("Farms", [edge], "edge", BOX)
    assert "past the map's edge" in past["line"]
    assert "west" in past["line"]


def test_plan_with_data_steps():
    steps = plan.checked_steps([{"op": "filter", "of": "farms", "field": "STATUS", "compare": "=", "value": "Planned"}],
                               ["farms"])
    assert steps[0]["params"]["field"] == "STATUS"

    wrecks = {"wrecks": plan.Named("Wrecks", WRECKS)}
    steps = plan.checked_steps([{"op": "heatmap", "of": "wrecks", "distance": 2000, "as": "heat"},
                                {"op": "classify", "of": "heat", "field": "density per km²"}], ["wrecks"])
    assert len(plan.compute(steps, wrecks, BOX, BOX)["layer"]["types"]) >= 2

    named = {"platforms": plan.Named("Platforms (EMODnet)", PLATFORMS), "ports": plan.Named("Ports (EMODnet)", PORTS)}
    steps = plan.checked_steps([{"op": "nearest", "of": "platforms", "with": "ports"}], ["platforms", "ports"])
    lines_layer = plan.compute(steps, named, BOX, BOX)["more_layers"][-1]
    assert lines_layer["tags"] == ["Line"]
    assert lines_layer["short"] == "Platforms to Ports (lines) (computed)"
    assert len(lines_layer["types"]) >= 2
