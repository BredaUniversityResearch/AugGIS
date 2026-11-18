"""Tests for plan.py, on shapes made here, so no server is asked.

    python -m pytest Voice/search
"""

import pytest

import measure
import plan
from refused import Refused

REGION = [0.0, 0.0, 10_000.0, 10_000.0]


def square(x: float, y: float, side: float, name: str = "") -> dict:
    ring = [[x, y], [x + side, y], [x + side, y + side], [x, y + side], [x, y]]
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def named(title: str, region: list[float], *features) -> plan.Named:
    collection = {"type": "FeatureCollection", "features": list(features)}
    return plan.Named(title, measure.shapes_in_region(collection, region))


def test_a_step_can_work_on_an_earlier_steps_result():
    steps = plan.checked_steps([{"op": "buffer", "of": "cables", "distance": 500, "as": "near"},
                                {"op": "difference", "of": "farms", "with": "near"}], ["farms", "cables"])
    layers = {"farms": named("Farms", REGION, square(0, 0, 2000, "North")),
              "cables": named("Cables", REGION, square(2300, 0, 100))}
    result = plan.compute(steps, layers, REGION, REGION)
    assert len(result["steps"]) == 2
    assert result["steps"][0]["as"] == "near"
    assert result["steps"][1]["as"] == "step 2"
    # The farm is 4 km²; the cable's 500 m buffer takes a strip of about 0.08 km² off its side.
    assert 3.9 < result["value"] < 3.95
    assert result["layer"]["name"] == "Farms outside 500 m around Cables (computed)"


def test_a_buffer_reaches_in_from_a_shape_just_outside_the_region():
    wide = [-1000.0, -1000.0, 11_000.0, 11_000.0]
    steps = plan.checked_steps([{"op": "buffer", "of": "cables", "distance": 1000, "as": "near"},
                                {"op": "intersect", "of": "farms", "with": "near"}], ["farms", "cables"])
    layers = {"farms": named("Farms", wide, square(0, 0, 1000)),
              "cables": named("Cables", wide, square(-500, 0, 400))}
    result = plan.compute(steps, layers, REGION, wide)
    assert result["value"] > 0.5


def test_a_failing_step_is_named_in_the_refusal():
    steps = plan.checked_steps([{"op": "dissolve", "of": "farms", "as": "one"},
                                {"op": "intersect", "of": "one", "with": "sites"}], ["farms", "sites"])
    layers = {"farms": named("Farms", REGION, square(0, 0, 1000)),
              "sites": named("Sites", REGION, square(5000, 5000, 1000))}
    with pytest.raises(Refused) as refused:
        plan.compute(steps, layers, REGION, REGION)
    assert refused.value.message.startswith("Step 2 (intersect):")
    assert "closest they come" in refused.value.message


def test_a_plan_is_refused_for_an_unknown_name_a_taken_name_or_too_many_steps():
    with pytest.raises(Refused) as refused:
        plan.checked_steps([{"op": "dissolve", "of": "nowhere"}], ["farms"])
    assert "Step 1" in refused.value.message
    with pytest.raises(Refused):
        plan.checked_steps([{"op": "dissolve", "of": "farms", "as": "farms"}], ["farms"])
    with pytest.raises(Refused):
        plan.checked_steps([{"op": "dissolve", "of": "farms"}] * (plan.MAX_STEPS + 1), ["farms"])
    with pytest.raises(Refused):
        plan.checked_steps([], ["farms"])
    with pytest.raises(Refused):
        plan.checked_steps([{"op": "buffer", "of": "farms"}], ["farms"])
    with pytest.raises(Refused):
        plan.checked_steps([{"op": "clip", "of": "farms"}], ["farms"])


def test_a_step_may_not_use_a_result_made_after_it():
    with pytest.raises(Refused):
        plan.checked_steps([{"op": "clip", "of": "farms", "with": "later"},
                            {"op": "dissolve", "of": "farms", "as": "later"}], ["farms"])


def test_only_the_layers_a_step_uses_are_downloaded_and_the_reach_is_the_sum_of_the_buffers():
    steps = plan.checked_steps([{"op": "buffer", "of": "a", "distance": 500, "as": "x"},
                                {"op": "buffer", "of": "x", "distance": 250}], ["a", "unused"])
    assert plan.used_layers(steps, ["a", "unused"]) == ["a"]
    assert plan.reach_of(steps) == 750
