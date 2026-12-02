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


def test_the_short_name_uses_core_names_and_the_full_name_keeps_everything():
    steps = plan.checked_steps([{"op": "buffer", "of": "areas", "distance": 500}], ["areas"])
    layers = {"areas": named("Military Areas (Polygons) (EMODnet)", REGION, square(0, 0, 2000))}
    result = plan.compute(steps, layers, REGION, REGION)
    assert result["layer"]["name"] == "500 m around Military Areas (Polygons) (EMODnet) (computed)"
    assert result["layer"]["short"] == "500 m around Military Areas (computed)"


def test_a_long_chain_gets_a_short_name_that_fits_the_menu():
    steps = plan.checked_steps([{"op": "buffer", "of": "lanes", "distance": 2000, "as": "near"},
                                {"op": "hull", "of": "farms", "as": "outline"},
                                {"op": "merge", "of": "wrecks", "with": "near", "as": "two"},
                                {"op": "merge", "of": "two", "with": "outline"}], ["wrecks", "lanes", "farms"])
    layers = {"wrecks": named("Worldwide wreck locations (UK Hydrographic Office) (EMODnet)", REGION,
                              square(0, 0, 500)),
              "lanes": named("National shipping lanes (team GeoServer)", REGION, square(3000, 0, 500)),
              "farms": named("Wind Farms (Polygons) (EMODnet)", REGION, square(6000, 0, 500))}
    result = plan.compute(steps, layers, REGION, REGION)
    assert result["layer"]["short"] == "Merge of 3 layers (computed)"
    assert len(result["layer"]["name"]) > 100


def test_a_short_name_too_long_for_the_menu_is_cut_at_a_word():
    import geoprocess
    short = geoprocess.short_name("Peaks of Heatmap of Worldwide wreck locations")
    assert len(short) <= geoprocess.MAX_SHORT_CHARS
    assert short == "Peaks of Heatmap… (computed)"
    assert short.count("(computed)") == 1
