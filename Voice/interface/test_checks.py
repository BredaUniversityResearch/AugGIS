"""Tests for checks.py, the gate between the language model's reply and the map.

    python -m pytest Voice/interface
"""

import pytest

import checks
from chatkit import BELGIAN_BOX, MAP_LAYERS

HIDE_BATHYMETRY = [{"action": "hide", "layers": ["Bathymetry"]}]
EXPECTED_WORDS = ["Population", "Bathymetry", "Shipping lanes", "Wind farms", "bathymetry", "wind farms", "cables",
                  "pipelines", "shipping lanes", "Natura 2000"]


@pytest.mark.parametrize("reply, fields", [
    ('{"action": "search", "query": " wind farms "}', {"action": "search", "query": "wind farms"}),
    ('{{"action": "search", "query": "wind farms"}}', {"query": "wind farms"}),
    ('Here:\n```json\n{"action": "answer", "operations": [], "layers": ["G1"], "reply": "Found one."}\n```',
     {"layers": ["G1"], "reply": "Found one.", "confirm": False, "follows": None, "understood": ""}),
    ('{"action": "answer", "operations": "hide all", "layers": null, "reply": 5}',
     {"operations": [], "layers": [], "reply": ""}),
    ('{{"action": "answer", "operations": [{{"action": "hide", "layers": ["Bathymetry"]}}], "layers": [], '
     '"reply": "Hidden."}}', {"operations": HIDE_BATHYMETRY, "reply": "Hidden."}),
    ('{"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "layers": [], '
     '"reply": "Done.", "extra": {"a": {"b": 1}}}', {"operations": HIDE_BATHYMETRY}),
    ('{"action": "answer", "operations": [], "layers": [], "reply": "Two:\\n• A\\n• B"}', {"reply": "Two:\n• A\n• B"}),
    ('{"action": "answer", "operations": [], "layers": [], "reply": "Two:\n• A"}', {"reply": "Two:\n• A"}),
    ('{"action": "answer", "operations": [], "layers": [], "reply": "Two:\\\n• A\\\n• B"}', {"reply": "Two:\n• A\n• B"}),
    ('{"action": "answer", "operations": [], "layers": [], "reply": "", "confirm": true, "follows": 3, '
     '"understood": " hide the cables too "}', {"confirm": True, "follows": 3, "understood": "hide the cables too"}),
    ('{"action": "answer", "operations": [], "reply": "", "confirm": "yes", "follows": true}',
     {"confirm": False, "follows": None}),
    ('{"action": "download", "id": " E4 ", "reply": "Downloading."}',
     {"action": "download", "id": "E4", "operations": [], "reply": "Downloading."}),
    ('{"action": "download", "id": "G1"}', {"id": "G1", "reply": ""}),
    ('{"action": "download", "id": "E4", "operations": [{"action": "hide", "layers": ["Bathymetry"]}]}',
     {"operations": HIDE_BATHYMETRY}),
    ('{"action": "ask", "question": "Which cables?", "options": ["Power", " Telecom ", "Power", 4, ""]}',
     {"question": "Which cables?", "options": ["Power", "Telecom"]}),
    ('{"action": "yes", "reply": "Done."}', {"action": "yes", "reply": "Done."}),
    ('{"action": "no"}', {"action": "no", "reply": ""}),
    ('{"action": "undo", "turn": 3, "reply": "ok"}', {"action": "undo", "turn": 3}),
    ('{"action": "undo", "reply": "ok"}', {"turn": None}),
    ('{"action": "undo", "turn": "3", "reply": "ok"}', {"turn": None}),
    ('{"action": "undo", "turn": 3, "reply": "Undone."}{"status": "Failed", "error": "1406"}', {"action": "undo"}),
    ('{"action": "measure", "op": "Overlap", "a": " E4 ", "b": "E9"}', {"op": "overlap", "a": "E4", "b": "E9"}),
    ('{"action": "measure", "op": "stats", "a": "E4", "field": " capacity "}', {"field": "capacity"}),
    ('{"action": "measure", "op": "count", "a": "E4"}', {"b": None}),
    ('{"action": "measure", "op": "describe", "a": "E4"}', {"op": "describe", "b": None}),
    ('{"action": "measure", "op": "compare", "a": "G3", "b": "E4"}', {"op": "compare"}),
    ('{"action": "measure", "op": "area", "a": "Wind Farms", "types": ["Planned", 3, " "]}',
     {"types": ["Planned"], "types_b": []}),
    ('{"action": "measure", "op": "area", "a": "Wind Farms", "b": null}}', {"action": "measure"}),
    ('{"action": "plan", "layers": {" farms ": " E4 "}, "steps": [{"op": "buffer", "of": "farms", "distance": 2000}]}',
     {"layers": {"farms": "E4"}}),
])
def test_parse_step_reads(reply, fields):
    step = checks.parse_step(reply)
    for name, value in fields.items():
        assert step[name] == value


def plan_with(steps: str) -> str:
    return '{"action": "plan", "layers": {"a": "E4"}, "steps": [' + steps + ']}'


@pytest.mark.parametrize("reply", [
    "I have hidden the bathymetry layer for you.",
    '{"action": "delete", "layers": ["Bathymetry"]}',
    '{"action": "search", "query": ""}',
    '{"action": "download", "id": "", "reply": "Done."}',
    '{"action": "download", "id": 4, "reply": "Done."}',
    '{"action": "download", "reply": "Done."}',
    '{"action": "ask", "question": " ", "options": ["a"]}',
    '{"action": "measure", "op": "buffer", "a": "E4"}',
    '{"action": "measure", "op": "area"}',
    '{"action": "plan", "layers": {}, "steps": [{"op": "dissolve", "of": "a"}]}',
    plan_with(""),
    plan_with('"dissolve"'),
    plan_with(", ".join(['{"op": "dissolve", "of": "a"}'] * (checks.MAX_PLAN_STEPS + 1))),
])
def test_parse_step_refuses(reply):
    assert checks.parse_step(reply) is None


@pytest.mark.parametrize("reply, reason", [
    ('{"action": "answer", "operations": [{"action": "hide", "layers": ["Ports"]}, "reply": "Off."}}',
     "it is not valid JSON"),
    ('{"action": "answer", "operations": [], "layers": [], "reply": "Say \'how big?\\ "confirm": false}',
     "it is not valid JSON"),
    # The parser's message holds a ":" of its own, and reaches the model whole.
    ('{"action" "answer", "reply": "Hi."}', "it is not valid JSON (Expecting ':' delimiter near: "),
    ('{"action": "measure", "op": "count_in", "of": "Natura 2000", "with": "Wind farms"}', "of, op, with"),
    ('{"action": "measure", "op": "bogus", "a": "Ports"}}', 'a measure needs "op"'),
    ('{"action": "dance"}', '"action" must be one of'),
    ("sure thing", "it held no JSON object"),
])
def test_read_step_names_the_reason(reply, reason):
    step, said = checks.read_step(reply)
    assert step is None
    assert reason in said


def test_read_step_of_a_good_step_has_no_reason():
    step, reason = checks.read_step('{"action": "measure", "op": "count", "a": "Ports"}')
    assert step["op"] == "count"
    assert reason == ""


@pytest.mark.parametrize("asked, kept", [
    ("E4", "E4"),
    ("e4", "E4"),
    (" g1 ", "G1"),
    ("E999", None),
])
def test_valid_download(asked, kept):
    assert checks.valid_download(asked, ["G1", "E4"]) == kept
    assert checks.valid_download(asked, []) is None


@pytest.mark.parametrize("text, region, problem", [
    ("", BELGIAN_BOX, ""),
    ("  ", BELGIAN_BOX, ""),
    ("3797132,3137432.5, 3965925 ,3291676", [3797132.0, 3137432.5, 3965925.0, 3291676.0], ""),
    ("1,2,3", None, "4 numbers"),
    ("1,2,3,4,5", None, "4 numbers"),
    ("a,b,c,d", None, "4 numbers"),
    ("3797132;3137432;3965925;3291676", None, "4 numbers"),
    ("nan,1,2,3", None, "finite"),
    ("0,1,inf,3", None, "finite"),
    ("0,1,2,1e400", None, "finite"),
    ("3965925,3137432,3797132,3291676", None, "min smaller than its max"),
    ("0,5,10,5", None, "min smaller than its max"),
])
def test_parse_region(text, region, problem):
    read, said = checks.parse_region(text)
    assert read == region
    assert problem in said
    if region is not None:
        assert said == ""


@pytest.mark.parametrize("raw, kept", [
    ([{"action": "hide", "layers": ["bathymetry", "SHIPPING LANES"]}],
     [{"action": "hide", "layers": ["Bathymetry", "Shipping Lanes"]}]),
    ([{"action": "show", "layers": ["Seagrass", "Cables"]}], [{"action": "show", "layers": ["Cables"]}]),
    ([{"action": "show", "layers": ["Seagrass"]}, {"action": "hide", "layers": ["Cables"]}],
     [{"action": "hide", "layers": ["Cables"]}]),
    ([{"action": "delete", "layers": ["Cables"]}, {"action": "none", "layers": ["Cables"]}], []),
    ([{"action": "Toggle", "layers": [" Wind Farms "]}], [{"action": "toggle", "layers": ["Wind Farms"]}]),
    ([{"action": "hide", "layers": ["Cables", "Cables"]}], [{"action": "hide", "layers": ["Cables"]}]),
    (["hide everything", {"action": "hide"}, {"action": "hide", "layers": [3, None, "Cables"]}],
     [{"action": "hide", "layers": ["Cables"]}]),
])
def test_valid_operations(raw, kept):
    assert checks.valid_operations(raw, MAP_LAYERS) == kept


@pytest.mark.parametrize("picks, found, kept", [
    (["G1", "G999", "E4"], ["G1", "G2", "E4"], ["G1", "E4"]),
    (["G1", "G1", "G2"], ["G1", "G2"], ["G1", "G2"]),
    ([f"G{number}" for number in range(20)], [f"G{number}" for number in range(20)],
     [f"G{number}" for number in range(10)]),
])
def test_valid_picks(picks, found, kept):
    assert checks.valid_picks(picks, found) == kept


@pytest.mark.parametrize("heard, echo", [
    ("Population, Bathymetry, Shipping lanes and Wind farms.", True),
    ("Bathymetry, shipping lanes, wind farms", True),
    ("Bathymetry", False),
    ("Bathymetry and wind farms", False),
    ("Wind farms, population and bathymetry", False),
    ("Cables, pipelines and Natura 2000", False),
    ("Hide population, bathymetry and shipping lanes", False),
    ("", False),
])
def test_is_list_echo(heard, echo):
    assert checks.is_list_echo(heard, EXPECTED_WORDS) is echo


@pytest.mark.parametrize("heard, kept", [
    ("show wind\nfarms", "show wind farms"),
    ("  hide\t bathymetry  ", "hide bathymetry"),
    ("Dissolve Toge했어 Togeth姿 together.", "Dissolve Toge Togeth together."),
    ("undo that", "undo that"),
    ("No, no.", "No, no."),
    ("Show the wind farms and the cables.", "Show the wind farms and the cables."),
])
def test_clean_transcript(heard, kept):
    assert checks.clean_transcript(heard) == kept


def test_whisper_words():
    layers = ["Wind Farms (Polygons) (EMODnet)", "Natura 2000 (EMODnet)",
              "500 m around Military Areas (Polygons) (EMODnet) (computed)", "Wind Farms (team GeoServer)"]
    assert checks.whisper_words(layers, ["bathymetry", "wind farms", "Natura 2000"]) == [
        "Wind Farms", "Natura 2000", "bathymetry"]

    many = []
    for number in range(100):
        many.append("Layer number " + str(number) + " (EMODnet)")
    assert len(", ".join(checks.whisper_words(many, ["bathymetry"]))) <= checks.MAX_PROMPT_CHARS
