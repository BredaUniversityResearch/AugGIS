"""Tests for changing the colour a layer's type shows: the check of a colour operation, its undo, what the model
is told about the types on the map, and measuring some types of a layer.

    python -m pytest Voice/interface
"""

import json

import pytest

import checks
import conversation
from chatkit import MAP_LAYERS, UNDO, Fake

TYPES = {"Wind Farms": ["Planned", "Built"], "Cables": ["Power"]}
TABLE = [
    {"id": 3, "name": "Wind Farms", "types": [{"name": "Planned", "colour": "#85E2EC33"},
                                               {"name": "Built", "colour": "#2B7DA0FF"}]},
    {"id": 4, "name": "Cables", "types": [{"name": "Power", "colour": "#000000"}]},
]
RED = checks.COLOURS["red"]


def colour(layers: list[str], colour_word, **extra) -> dict:
    operation = {"action": "colour", "layers": layers, "colour": colour_word}
    operation.update(extra)
    return operation


@pytest.mark.parametrize("raw, kept", [
    ([colour(["wind farms"], "Red", types=["planned"])],
     [{"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"], "colour": RED, "name": "red"}]),
    ([colour(["Wind Farms"], "red")],
     [{"action": "colour", "layers": ["Wind Farms"], "types": ["Planned", "Built"], "colour": RED, "name": "red"}]),
    ([colour(["Wind Farms", "Cables"], "red", types=[])],
     [{"action": "colour", "layers": ["Wind Farms"], "types": ["Planned", "Built"], "colour": RED, "name": "red"},
      {"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": RED, "name": "red"}]),
    ([colour(["Cables"], "pink")],
     [{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": checks.COLOURS["magenta"],
       "name": "magenta"}]),
    ([colour(["Cables"], "#000000", types=["Power"], name="Recolouring undone", undo=True)],
     [{"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": "#000000", "name": "Recolouring undone",
       "undo": True}]),
    ([{"action": "hide", "layers": ["Cables"]}, colour(["Cables"], "red")],
     [{"action": "hide", "layers": ["Cables"]},
      {"action": "colour", "layers": ["Cables"], "types": ["Power"], "colour": RED, "name": "red"}]),
    ([colour(["Cables"], "sunset")], []),
    ([colour(["Cables"], "red", types=["Telecom"])], []),
    ([colour(["Cables"], 3)], []),
])
def test_valid_colour_operations(raw, kept):
    assert checks.valid_operations(raw, MAP_LAYERS, TYPES) == kept


def test_a_colour_operation_needs_the_types_the_headset_sent():
    assert checks.valid_operations([colour(["Cables"], "red")], MAP_LAYERS) == []


@pytest.mark.parametrize("fields, kept", [
    ({"polygonColor": "#000000", "lineColor": None}, {"polygonColor": "#000000", "lineColor": None}),
    ({"texture": "#000000"}, None),
    ({"polygonColor": "red"}, None),
    ({}, None),
    ("#000000", None),
])
def test_valid_fields(fields, kept):
    assert checks.valid_fields(fields) == kept


def test_colour_reverse_puts_back_each_types_earlier_colour():
    operations = [colour(["Wind Farms"], RED, types=["Planned", "Built"], name="red")]
    reverse = conversation.colour_reverse(operations, TABLE)

    assert len(reverse) == 2
    assert reverse[0]["types"] == ["Planned"]
    assert reverse[0]["colour"] == "#85E2EC33"
    assert reverse[1]["types"] == ["Built"]
    assert reverse[1]["colour"] == "#2B7DA0FF"
    assert reverse[0]["undo"] is True


def test_colour_reverse_keeps_each_colour_field_through_the_check():
    fields = {"polygonColor": "#3FB950FF", "lineColor": "#000000", "pointColor": "#FFFFFF", "colour": None}
    table = [{"id": 1, "name": "Cables", "types": [{"name": "Power", "colour": "#3FB950FF", "fields": fields}]}]
    reverse = conversation.colour_reverse([colour(["Cables"], RED, types=["Power"], name="red")], table)

    assert reverse[0]["fields"] == fields
    assert checks.valid_operations(reverse, MAP_LAYERS, TYPES)[0]["fields"] == fields


def test_colouring_and_its_undo(say):
    session = {"host": "", "table": TABLE}
    fake = Fake([{"action": "answer", "operations": [colour(["Wind Farms"], "red", types=["Planned"])], "layers": [],
                  "reply": "Done."}])
    first = say(fake, "make the planned wind farms red", shown=MAP_LAYERS, speaker="Anna", session=session)

    assert '"Cables": {"Power": "#000000 (black)"}' in fake.messages[0]
    assert first["operations"][0]["colour"] == RED

    after = json.loads(json.dumps(TABLE))
    after[0]["types"][0]["colour"] = RED
    second = say(Fake([UNDO]), "undo that", first["state"], shown=MAP_LAYERS, speaker="Anna",
                 session={"host": "", "table": after})
    assert second["operations"][0]["types"] == ["Planned"]
    assert second["operations"][0]["colour"] == "#85E2EC33"
    assert second["operations"][0]["undo"] is True


def test_an_undone_recolouring_is_said_once_per_layer():
    operations = []
    for type_name in ("Planned", "Built", "Test Site"):
        operations.append(colour(["Wind Farms"], "#85E2EC33", types=[type_name], name=conversation.RECOLOUR_UNDONE,
                                 undo=True))
    operations.append({"action": "show", "layers": ["Cables"]})
    text = conversation.operations_text(operations)
    assert text.count("Wind Farms") == 1
    assert "Planned, Built, Test Site" in text


def test_types_section():
    types = [{"name": "Planned", "colour": "#1F78B4CC"}, {"name": "Unknown", "colour": ""}]
    for number in range(conversation.MAX_TYPES_SHOWN + 3):
        types.append({"name": "Type " + str(number), "colour": "#000000"})
    section = conversation.types_section([{"id": 1, "name": "Wind Farms", "types": types}])

    assert '"Planned": "#1F78B4CC (blue)"' in section
    assert '"Unknown": ""' in section
    assert "and 5 more types" in section


@pytest.mark.parametrize("code, name", [
    ("#85E2EC", "cyan"),
    ("#85E2EC33", "cyan"),
    ("#1F78B4", "blue"),
    ("#FFF5B8", "yellow"),
    ("#721728", "red"),
    ("#C0C0C0", "grey"),
    ("", ""),
    ("blue", ""),
])
def test_colour_name(code, name):
    assert checks.colour_name(code) == name


def test_every_listed_colour_is_named_as_itself():
    for name, code in checks.COLOURS.items():
        assert checks.colour_name(code) == name


def farms(*type_names: str) -> dict:
    features = []
    for type_name in type_names:
        features.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [1, 2]},
                         "properties": {"auggis_type": type_name}})
    return {"type": "FeatureCollection", "features": features}


FARMS_TABLE = [{"id": 1, "name": "Wind Farms", "types": [{"name": "Planned"}, {"name": "Built"}]},
               {"id": -2, "name": "Placed tools", "types": []}]


@pytest.mark.parametrize("name, collection, types, problem, left", [
    ("Wind Farms", farms("Planned", "Built", "Planned"), ["planned"], "", 2),
    ("Wind Farms", farms("Planned", "Built", "Planned"), [], "", 3),
    ("Wind Farms", farms("Planned", "Built"), ["Blue"], "Wind Farms has no type called Blue", 2),
    ("Placed tools", farms("MapPawn(Clone)", "LayerProbe(Clone)", "MapPawn(Clone)"), ["mappawn(clone)"], "", 2),
    ("Placed tools", farms("MapPawn(Clone)", "LayerProbe(Clone)"), ["Pawn"], "MapPawn(Clone), LayerProbe(Clone)", 2),
])
def test_pick_types(name, collection, types, problem, left):
    found = {"refs": [{"map_name": name, "geojson": collection}], "titles": [name]}
    said = conversation.pick_types(found, {"types": types, "types_b": []}, FARMS_TABLE)

    assert problem in said
    if problem == "":
        assert said == ""
    assert len(found["refs"][0]["geojson"]["features"]) == left


def test_pick_types_names_the_types_in_the_title():
    found = {"refs": [{"map_name": "Wind Farms", "geojson": farms("Planned", "Built")}], "titles": ["Wind Farms"]}
    conversation.pick_types(found, {"types": ["Planned"], "types_b": []}, FARMS_TABLE)
    assert found["titles"] == ["Wind Farms (Planned)"]
    assert found["refs"][0]["map_name"] == "Wind Farms (Planned)"


def test_an_online_layer_cannot_be_measured_by_type():
    found = {"refs": [{"id": "E4"}], "titles": ["E4"]}
    said = conversation.pick_types(found, {"types": ["Planned"], "types_b": []}, FARMS_TABLE)
    assert "can be measured by type" in said
