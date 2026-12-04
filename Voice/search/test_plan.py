"""Tests for plan.py, which runs a chain of geoprocessing steps."""

import pytest

import geoprocess
import plan
from testkit import BOX, shapes, square
from refused import Refused


def named(title: str, *features, region: list[float] = BOX) -> plan.Named:
    return plan.Named(title, shapes(*features, region=region))


def test_step_uses_earlier_result():
    steps = plan.checked_steps([{"op": "buffer", "of": "cables", "distance": 500, "as": "near"},
                                {"op": "difference", "of": "farms", "with": "near"}], ["farms", "cables"])
    layers = {"farms": named("Farms", square(0, 0, 2000, "North")),
              "cables": named("Cables", square(2300, 0, 100))}
    result = plan.compute(steps, layers, BOX, BOX)
    assert [step["as"] for step in result["steps"]] == ["near", "step 2"]
    # The farm is 4 km²; the cable's 500 m buffer takes a strip of about 0.08 km² off its side.
    assert 3.9 < result["value"] < 3.95
    assert result["layer"]["name"] == "Farms outside 500 m around Cables (computed)"


def test_buffer_reaches_in_from_outside_region():
    wide = [-1000.0, -1000.0, 11_000.0, 11_000.0]
    steps = plan.checked_steps([{"op": "buffer", "of": "cables", "distance": 1000, "as": "near"},
                                {"op": "intersect", "of": "farms", "with": "near"}], ["farms", "cables"])
    layers = {"farms": named("Farms", square(0, 0, 1000), region=wide),
              "cables": named("Cables", square(-500, 0, 400), region=wide)}
    result = plan.compute(steps, layers, BOX, wide)
    assert result["value"] > 0.5


def test_failing_step_is_named():
    steps = plan.checked_steps([{"op": "dissolve", "of": "farms", "as": "one"},
                                {"op": "intersect", "of": "one", "with": "sites"}], ["farms", "sites"])
    layers = {"farms": named("Farms", square(0, 0, 1000)),
              "sites": named("Sites", square(5000, 5000, 1000))}
    with pytest.raises(Refused) as refused:
        plan.compute(steps, layers, BOX, BOX)
    assert "Step 2" in refused.value.message
    assert "intersect" in refused.value.message
    assert "closest" in refused.value.message


@pytest.mark.parametrize("steps", [
    [{"op": "dissolve", "of": "nowhere"}],
    [{"op": "dissolve", "of": "farms", "as": "farms"}],
    [{"op": "dissolve", "of": "farms"}] * (plan.MAX_STEPS + 1),
    [],
    [{"op": "buffer", "of": "farms"}],
    [{"op": "clip", "of": "farms"}],
    [{"op": "clip", "of": "farms", "with": "later"}, {"op": "dissolve", "of": "farms", "as": "later"}],
], ids=["unknown name", "taken name", "too many", "no steps", "no distance", "no second layer", "later result"])
def test_checked_steps_refuses(steps):
    with pytest.raises(Refused):
        plan.checked_steps(steps, ["farms"])


def test_used_layers_and_reach():
    steps = plan.checked_steps([{"op": "buffer", "of": "a", "distance": 500, "as": "x"},
                                {"op": "buffer", "of": "x", "distance": 250}], ["a", "unused"])
    assert plan.used_layers(steps, ["a", "unused"]) == ["a"]
    assert plan.reach_of(steps) == 750


def test_short_name_uses_core_names():
    steps = plan.checked_steps([{"op": "buffer", "of": "areas", "distance": 500}], ["areas"])
    layers = {"areas": named("Military Areas (Polygons) (EMODnet)", square(0, 0, 2000))}
    result = plan.compute(steps, layers, BOX, BOX)
    assert result["layer"]["name"] == "500 m around Military Areas (Polygons) (EMODnet) (computed)"
    assert result["layer"]["short"] == "500 m around Military Areas (computed)"


def test_short_name_fits_the_menu():
    steps = plan.checked_steps([{"op": "buffer", "of": "lanes", "distance": 2000, "as": "near"},
                                {"op": "hull", "of": "farms", "as": "outline"},
                                {"op": "merge", "of": "wrecks", "with": "near", "as": "two"},
                                {"op": "merge", "of": "two", "with": "outline"}], ["wrecks", "lanes", "farms"])
    layers = {"wrecks": named("Worldwide wreck locations (UK Hydrographic Office) (EMODnet)", square(0, 0, 500)),
              "lanes": named("National shipping lanes (team GeoServer)", square(3000, 0, 500)),
              "farms": named("Wind Farms (Polygons) (EMODnet)", square(6000, 0, 500))}
    result = plan.compute(steps, layers, BOX, BOX)
    assert result["layer"]["short"] == "Merge of 3 layers (computed)"
    assert len(result["layer"]["name"]) > 100

    cut = geoprocess.short_name("Peaks of Heatmap of Worldwide wreck locations")
    assert len(cut) <= geoprocess.MAX_SHORT_CHARS
    assert cut == "Peaks of Heatmap… (computed)"
