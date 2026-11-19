"""Tests for dataprocess.py on made-up shapes in a 10 km box, so no server is asked.

    python -m pytest Voice/search/test_dataprocess.py
"""

import pytest
from shapely.geometry import LineString, Point, box

import dataprocess
import plan
from measure import Shape
from refused import Refused

REGION = [0.0, 0.0, 10_000.0, 10_000.0]


def farm(name: str, left: float, bottom: float, size: float, capacity, status: str) -> Shape:
    return Shape(box(left, bottom, left + size, bottom + size), name, {"name": name, "capacity": capacity, "STATUS": status})


FARMS = [
    farm("North", 1000, 7000, 2000, 300, "Production"),
    farm("East", 7000, 4000, 1000, 50, "Planned"),
    farm("South", 1000, 1000, 1000, 1200, "Planned"),
]
NATURA = [Shape(box(0, 6000, 5000, 10_000), "Dunes", {"name": "Dunes"})]
WRECKS = [Shape(Point(1500, 7500), "A", {}), Shape(Point(2500, 8500), "B", {}), Shape(Point(1200, 1200), "C", {}),
          Shape(Point(9000, 9000), "D", {})]


def run(op, a, params=None, b=None, distance=None):
    b_title = ""
    if b is not None:
        b_title = "B"
    else:
        b = []
    if params is None:
        params = {}
    return dataprocess.run(op, "A", a, b_title, b, params, distance, REGION)


def test_filter_text_ignores_capitals():
    made = run("filter", FARMS, {"field": "status", "compare": "=", "value": "planned"})
    assert [one.name for one in made["shapes"]] == ["East", "South"]


def test_filter_number():
    made = run("filter", FARMS, {"field": "capacity", "compare": ">", "value": 100})
    assert [one.name for one in made["shapes"]] == ["North", "South"]


def test_filter_unknown_field_lists_fields():
    with pytest.raises(Refused) as caught:
        run("filter", FARMS, {"field": "power", "compare": ">", "value": 1})
    assert "capacity" in caught.value.message


def test_select_inside_and_outside_keep_shapes_whole():
    inside = run("select_inside", FARMS, b=NATURA)
    outside = run("select_outside", FARMS, b=NATURA)
    assert [one.name for one in inside["shapes"]] == ["North"]
    assert inside["shapes"][0].geometry.area == 2000 * 2000
    assert [one.name for one in outside["shapes"]] == ["East", "South"]


def test_overlay_keeps_both_names():
    made = run("overlay", FARMS, b=NATURA)
    assert len(made["shapes"]) == 1
    piece = made["shapes"][0]
    assert piece.name == "North / Dunes"
    assert piece.properties["overlap km²"] == 4.0


def test_count_in():
    made = run("count_in", FARMS, b=WRECKS)
    counts = {one.name: one.properties["count"] for one in made["shapes"]}
    assert counts == {"North": 2, "South": 1, "East": 0}
    assert made["planned"] is not None


def test_nearest():
    made = run("nearest", FARMS, b=NATURA)
    distances = {one.name: one.properties["distance m"] for one in made["shapes"]}
    assert distances["North"] == 0
    assert distances["South"] == 4000


def test_normalize_per_km2():
    made = run("normalize", FARMS, {"field": "capacity", "method": "density"})
    values = {one.name: one.properties["capacity per km²"] for one in made["shapes"]}
    assert values["North"] == 75.0
    assert values["South"] == 1200.0


def test_rescale_to_range():
    made = run("rescale", FARMS, {"field": "capacity", "low": 0, "high": 100})
    values = {one.name: one.properties["capacity 0 to 100"] for one in made["shapes"]}
    assert values["East"] == 0.0
    assert values["South"] == 100.0


def test_log():
    made = run("log", FARMS, {"field": "capacity"})
    values = {one.name: one.properties["log of capacity"] for one in made["shapes"]}
    assert values["East"] == pytest.approx(1.699, abs=0.001)


def test_classify_numbers_gives_one_type_per_class():
    made = run("classify", FARMS, {"field": "capacity", "classes": 3})
    assert len(made["planned"]) == 3
    assert {one.properties["class"] for one in made["shapes"]} == {1, 3}


def test_classify_text_gives_one_type_per_value():
    made = run("classify", FARMS, {"field": "status"})
    titles = [planned["title"] for planned in made["planned"]]
    assert titles == ["Planned", "Production"]


def test_heatmap_then_peaks():
    points = []
    for step in range(10):
        points.append(Shape(Point(2000 + step * 10, 2000), "", {}))
    points.append(Shape(Point(8000, 8000), "", {}))
    heat = run("heatmap", points, distance=1000)
    assert heat["unit"] == "per km²"
    peaks = run("peaks", heat["shapes"])
    assert len(peaks["shapes"]) == 1
    assert peaks["shapes"][0].geometry.distance(Point(2050, 2000)) < 1000


def test_peaks_refuses_a_layer_that_is_not_a_heatmap():
    with pytest.raises(Refused):
        run("peaks", FARMS)


def test_top():
    made = run("top", FARMS, {"field": "capacity", "count": 2})
    assert [one.name for one in made["shapes"]] == ["South", "North"]


def test_answer_stats_numbers_and_text():
    numbers = dataprocess.answer_stats("A", FARMS, "capacity")
    assert numbers["unit"] == "mean"
    text = dataprocess.answer_stats("A", FARMS, "status")
    assert text["details"][0] == "Planned"


def test_answer_pairs():
    made = dataprocess.answer_pairs("A", FARMS, "B", NATURA)
    assert made["value"] == 1
    assert "North / Dunes" in made["line"]


def test_answer_fields():
    made = dataprocess.answer_fields("A", FARMS)
    assert "capacity (numbers 50 to 1200)" in made["line"]


def test_plan_checks_data_steps():
    steps = plan.checked_steps([{"op": "filter", "of": "farms", "field": "STATUS", "compare": "=", "value": "Planned"}],
                               ["farms"])
    assert steps[0]["params"]["field"] == "STATUS"
    with pytest.raises(Refused):
        plan.checked_steps([{"op": "filter", "of": "farms"}], ["farms"])


def test_plan_compute_heatmap_then_peaks_builds_a_coloured_entry():
    named = {"wrecks": plan.Named("Wrecks", WRECKS)}
    steps = plan.checked_steps([{"op": "heatmap", "of": "wrecks", "distance": 2000, "as": "heat"},
                                {"op": "classify", "of": "heat", "field": "density per km²"}], ["wrecks"])
    result = plan.compute(steps, named, REGION, REGION)
    assert len(result["layer"]["types"]) >= 2


def test_line_shapes_count_in():
    lines = [Shape(LineString([(0, 7500), (10_000, 7500)]), "cable", {})]
    made = run("count_in", FARMS, b=lines)
    counts = {one.name: one.properties["count"] for one in made["shapes"]}
    assert counts["North"] == 1

def test_answer_stats_shows_its_working():
    numbers = dataprocess.answer_stats("A", FARMS, "capacity")
    assert "mean = total ÷ n = 1550 ÷ 3 = 516.7" in numbers["working"]


def test_answer_shape_picks_one_shape_by_part_of_its_name():
    made = dataprocess.answer_shape("A", FARMS, "nor")
    assert made["value"] == 4.0
    assert made["line"].startswith("North (A): 4.00 km²")
    assert "capacity 300" in made["line"]


def test_answer_shape_refuses_a_name_it_does_not_have():
    with pytest.raises(Refused):
        dataprocess.answer_shape("A", FARMS, "Borssele")


def test_answer_top_names_the_highest():
    made = dataprocess.answer_top("A", FARMS, {"field": "capacity", "count": 2})
    assert made["details"] == ["South", "North"]
    assert "kept the first 2" in made["working"]


def test_answer_count_in_counts_each_shape():
    made = dataprocess.answer_count_in("A", FARMS, "B", WRECKS)
    assert made["value"] == 3
    assert made["line"].startswith("3 shapes of B lie in 2 of the 3 shapes of A; most in North (2)")
