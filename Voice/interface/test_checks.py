"""Tests for checks.py, the gate between the language model's answer and the map.

    python -m pytest Voice/interface

checks.py imports nothing outside Python itself, so these run on any machine without the
containers.
"""

import checks
import conversation

MAP_LAYERS = ["Population", "Bathymetry", "Shipping lanes", "Wind farms"]

# What an answer or a download carries when the model wrote no confirm, follows or understood.
NO_EXTRAS = {"confirm": False, "follows": None, "understood": ""}

# What Whisper is told to expect in the running service: the map's names, then these.
VOCABULARY = ["bathymetry", "wind farms", "cables", "pipelines", "shipping lanes", "Natura 2000"]
EXPECTED = MAP_LAYERS + VOCABULARY


def test_parse_step_reads_a_search():
    step = checks.parse_step('{"action": "search", "query": " wind farms "}')
    assert step == {"action": "search", "query": "wind farms"}


def test_parse_step_reads_an_answer_wrapped_in_a_code_block():
    reply = 'Here you go:\n```json\n{"action": "answer", "operations": [], "layers": ["G1"], "reply": "Found one."}\n```'
    step = checks.parse_step(reply)
    assert step == {"action": "answer", "operations": [], "layers": ["G1"], "reply": "Found one.", **NO_EXTRAS}


def test_parse_step_refuses_prose():
    assert checks.parse_step("I have hidden the bathymetry layer for you.") is None


def test_parse_step_refuses_an_unknown_action():
    assert checks.parse_step('{"action": "delete", "layers": ["Bathymetry"]}') is None


def test_parse_step_refuses_a_search_without_words():
    assert checks.parse_step('{"action": "search", "query": ""}') is None


def test_parse_step_replaces_fields_of_the_wrong_type():
    step = checks.parse_step('{"action": "answer", "operations": "hide all", "layers": null, "reply": 5}')
    assert step == {"action": "answer", "operations": [], "layers": [], "reply": "", **NO_EXTRAS}


def test_parse_step_reads_doubled_braces():
    # As the BUas model wrote it on 2026-10-28, every brace doubled.
    reply = ('{{"action": "answer", "operations": [{{"action": "hide", "layers": ["Bathymetry"]}}], "layers": [], '
             + '"reply": "Bathymetry is now hidden."}}')
    step = checks.parse_step(reply)
    assert step == {"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], "layers": [],
                    "reply": "Bathymetry is now hidden.", **NO_EXTRAS}


def test_parse_step_reads_doubled_outer_braces_only():
    step = checks.parse_step('{{"action": "search", "query": "wind farms"}}')
    assert step == {"action": "search", "query": "wind farms"}


def test_parse_step_reads_a_backslash_before_a_real_line_break():
    # As the BUas model wrote it on 2026-11-17, a backslash before each line break of a list.
    reply = '{"action": "answer", "operations": [], "layers": [], "reply": "14 shapes:\\\n• Mermaid\\\n• Norther"}'
    step = checks.parse_step(reply)
    assert step["reply"] == "14 shapes:\n• Mermaid\n• Norther"


def test_parse_step_still_reads_nested_objects_that_end_in_two_braces():
    step = checks.parse_step('{"action": "answer", "operations": [{"action": "hide", "layers": ["Bathymetry"]}], '
                             + '"layers": [], "reply": "Done.", "extra": {"a": {"b": 1}}}')
    assert step["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]


def test_parse_step_reads_a_download():
    step = checks.parse_step('{"action": "download", "id": " E4 ", "reply": "Downloading the wind farms."}')
    assert step == {"action": "download", "id": "E4", "operations": [], "reply": "Downloading the wind farms.",
                    **NO_EXTRAS}


def test_parse_step_reads_a_download_that_also_changes_the_map():
    step = checks.parse_step('{"action": "download", "id": "E4", "operations": [{"action": "hide", '
                             + '"layers": ["Bathymetry"]}], "reply": ""}')
    assert step["operations"] == [{"action": "hide", "layers": ["Bathymetry"]}]


def test_parse_step_refuses_a_download_without_an_id():
    assert checks.parse_step('{"action": "download", "id": "", "reply": "Done."}') is None
    assert checks.parse_step('{"action": "download", "id": 4, "reply": "Done."}') is None
    assert checks.parse_step('{"action": "download", "reply": "Done."}') is None


def test_parse_step_gives_a_download_without_a_reply_an_empty_one():
    assert checks.parse_step('{"action": "download", "id": "G1"}') == {"action": "download", "id": "G1",
                                                                       "operations": [], "reply": "", **NO_EXTRAS}


def test_download_keeps_only_an_id_a_search_returned():
    assert checks.valid_download("E4", ["G1", "E4"]) == "E4"
    assert checks.valid_download("E999", ["G1", "E4"]) is None
    assert checks.valid_download("E4", []) is None


def test_download_id_is_matched_without_capitals_and_comes_back_as_found():
    assert checks.valid_download("e4", ["G1", "E4"]) == "E4"
    assert checks.valid_download(" g1 ", ["G1", "E4"]) == "G1"


def test_region_left_out_is_the_belgian_box():
    assert checks.parse_region("") == ([3797132.0, 3137432.0, 3965925.0, 3291676.0], "")
    assert checks.parse_region("  ") == ([3797132.0, 3137432.0, 3965925.0, 3291676.0], "")


def test_region_is_read_as_4_numbers():
    assert checks.parse_region("3797132,3137432.5, 3965925 ,3291676") == ([3797132.0, 3137432.5, 3965925.0, 3291676.0], "")


def test_region_that_is_not_4_numbers_is_refused_in_a_sentence():
    for text in ("1,2,3", "1,2,3,4,5", "a,b,c,d", "3797132;3137432;3965925;3291676"):
        region, problem = checks.parse_region(text)
        assert region is None
        assert "4 numbers" in problem


def test_region_with_nan_or_infinity_is_refused():
    for text in ("nan,1,2,3", "0,1,inf,3", "0,1,2,1e400"):
        region, problem = checks.parse_region(text)
        assert region is None
        assert "finite" in problem


def test_region_with_a_min_not_below_its_max_is_refused():
    for text in ("3965925,3137432,3797132,3291676", "0,5,10,5"):
        region, problem = checks.parse_region(text)
        assert region is None
        assert "min smaller than its max" in problem


def test_operations_keep_the_maps_own_spelling():
    raw = [{"action": "hide", "layers": ["bathymetry", "SHIPPING LANES"]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == [{"action": "hide", "layers": ["Bathymetry", "Shipping lanes"]}]


def test_operations_drop_a_layer_that_is_not_on_the_map():
    raw = [{"action": "show", "layers": ["Seagrass", "Population"]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == [{"action": "show", "layers": ["Population"]}]


def test_operations_drop_an_operation_left_with_no_layers():
    raw = [{"action": "show", "layers": ["Seagrass"]}, {"action": "hide", "layers": ["Wind farms"]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == [{"action": "hide", "layers": ["Wind farms"]}]


def test_operations_drop_an_action_that_is_not_show_hide_or_toggle():
    raw = [{"action": "delete", "layers": ["Population"]}, {"action": "none", "layers": ["Population"]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == []


def test_operations_accept_toggle_and_capitals_in_the_action():
    raw = [{"action": "Toggle", "layers": [" Wind farms "]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == [{"action": "toggle", "layers": ["Wind farms"]}]


def test_operations_collapse_a_layer_named_twice():
    raw = [{"action": "hide", "layers": ["Wind farms", "Wind farms"]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == [{"action": "hide", "layers": ["Wind farms"]}]


def test_operations_survive_entries_of_the_wrong_shape():
    raw = ["hide everything", {"action": "hide"}, {"action": "hide", "layers": [3, None, "Population"]}]
    assert checks.valid_operations(raw, MAP_LAYERS) == [{"action": "hide", "layers": ["Population"]}]


def test_picks_keep_only_ids_a_search_returned():
    assert checks.valid_picks(["G1", "G999", "E4"], ["G1", "G2", "E4"]) == ["G1", "E4"]


def test_picks_keep_each_id_once():
    assert checks.valid_picks(["G1", "G1", "G2"], ["G1", "G2"]) == ["G1", "G2"]


def test_picks_keep_at_most_ten():
    found = ["G" + str(number) for number in range(20)]
    assert checks.valid_picks(found, found) == found[:10]


def test_echo_is_the_expected_names_recited_in_order():
    assert checks.is_list_echo("Population, Bathymetry, Shipping lanes and Wind farms.", EXPECTED)


def test_echo_can_start_partway_through_the_list():
    assert checks.is_list_echo("Bathymetry, shipping lanes, wind farms", EXPECTED)


def test_one_name_said_alone_is_speech():
    assert not checks.is_list_echo("Bathymetry", EXPECTED)


def test_two_names_said_alone_are_speech():
    assert not checks.is_list_echo("Bathymetry and wind farms", EXPECTED)


def test_three_names_in_the_speakers_own_order_are_speech():
    assert not checks.is_list_echo("Wind farms, population and bathymetry", EXPECTED)


def test_three_names_that_are_not_neighbours_in_the_list_are_speech():
    assert not checks.is_list_echo("Cables, pipelines and Natura 2000", EXPECTED)


def test_a_sentence_with_a_verb_is_speech():
    assert not checks.is_list_echo("Hide population, bathymetry and shipping lanes", EXPECTED)


def test_an_empty_transcript_is_not_an_echo():
    assert not checks.is_list_echo("", EXPECTED)


def test_a_reply_with_written_out_line_breaks_gets_real_ones():
    reply = '{"action": "answer", "operations": [], "layers": [], "reply": "Found two.\\n• A\\n• B"}'
    step = checks.parse_step(reply)
    assert step["reply"] == "Found two.\n• A\n• B"


def test_a_reply_with_a_real_line_break_inside_its_text_is_still_read():
    reply = '{"action": "answer", "operations": [], "layers": [], "reply": "Found two.\n• A"}'
    step = checks.parse_step(reply)
    assert step["reply"] == "Found two.\n• A"


def test_parse_step_reads_confirm_follows_and_understood():
    step = checks.parse_step('{"action": "answer", "operations": [], "layers": [], "reply": "Hid them.", '
                             + '"confirm": true, "follows": 3, "understood": " hide the cables too "}')
    assert step["confirm"] is True
    assert step["follows"] == 3
    assert step["understood"] == "hide the cables too"


def test_parse_step_takes_only_true_as_confirm_and_only_a_number_as_follows():
    step = checks.parse_step('{"action": "answer", "operations": [], "reply": "", "confirm": "yes", "follows": true}')
    assert step["confirm"] is False
    assert step["follows"] is None


def test_parse_step_reads_an_ask_with_its_options():
    step = checks.parse_step('{"action": "ask", "question": "Which cables?", '
                             + '"options": ["Power Cables", " Telecom Cables ", "Power Cables", 4, ""]}')
    assert step == {"action": "ask", "question": "Which cables?", "options": ["Power Cables", "Telecom Cables"]}


def test_parse_step_refuses_an_ask_without_a_question():
    assert checks.parse_step('{"action": "ask", "question": " ", "options": ["a"]}') is None


def test_parse_step_reads_yes_and_no():
    assert checks.parse_step('{"action": "yes", "reply": "Done."}') == {"action": "yes", "reply": "Done."}
    assert checks.parse_step('{"action": "no"}') == {"action": "no", "reply": ""}


def test_parse_step_reads_a_measure_of_one_or_two_layers():
    assert checks.parse_step('{"action": "measure", "op": "Overlap", "a": " E4 ", "b": "E9"}') == {
        "action": "measure", "op": "overlap", "a": "E4", "b": "E9", "field": "", "name": "", "order": "",
        "count": None}
    assert checks.parse_step('{"action": "measure", "op": "stats", "a": "E4", "field": " capacity "}')["field"] == "capacity"
    assert checks.parse_step('{"action": "measure", "op": "count", "a": "E4"}')["b"] is None
    assert checks.parse_step('{"action": "measure", "op": "compare", "a": "G3", "b": "E4"}')["op"] == "compare"


def test_parse_step_refuses_a_measure_with_an_unknown_op_or_no_layer():
    assert checks.parse_step('{"action": "measure", "op": "buffer", "a": "E4"}') is None
    assert checks.parse_step('{"action": "measure", "op": "area"}') is None


def test_parse_step_reads_a_plan_with_its_layers_and_steps():
    reply = ('{"action": "plan", "layers": {" farms ": " E4 ", "pipes": "E7"}, "steps": [{"op": "buffer", '
             '"of": "pipes", "distance": 2000, "as": "near"}, {"op": "difference", "of": "farms", "with": "near"}]}')
    step = checks.parse_step(reply)
    assert step["action"] == "plan"
    assert step["layers"] == {"farms": "E4", "pipes": "E7"}
    assert len(step["steps"]) == 2


def test_parse_step_refuses_a_plan_without_layers_or_steps_or_with_too_many():
    assert checks.parse_step('{"action": "plan", "layers": {}, "steps": [{"op": "dissolve", "of": "a"}]}') is None
    assert checks.parse_step('{"action": "plan", "layers": {"a": "E4"}, "steps": []}') is None
    assert checks.parse_step('{"action": "plan", "layers": {"a": "E4"}, "steps": ["dissolve"]}') is None
    many = ", ".join(['{"op": "dissolve", "of": "a"}'] * (checks.MAX_PLAN_STEPS + 1))
    assert checks.parse_step('{"action": "plan", "layers": {"a": "E4"}, "steps": [' + many + ']}') is None

def test_describe_is_a_one_layer_question():
    assert "describe" in checks.MEASURE_OPS
    assert "describe" not in checks.TWO_LAYER_OPS


def test_search_results_say_which_layers_have_a_description():
    found = {"query": "wind farms", "nothing_close": False,
             "results": {"geoserver": [{"id": "G162", "spoken": "Wind Farms", "group": "North Sea", "meaning": 0.82,
                                        "on_map": "yes", "has_description": False}],
                         "emodnet": [{"id": "E204", "spoken": "Wind Farms (Polygons)", "group": "Human activities",
                                      "meaning": 0.77, "on_map": "yes", "has_description": True}]}}
    message = conversation.results_message(found)
    assert "G162: Wind Farms (North Sea), closeness 0.82, on the map's area: yes, description: no" in message
    assert "E204: Wind Farms (Polygons) (Human activities), closeness 0.77, on the map's area: yes, description: yes" in message
    assert conversation.search_results(found)["emodnet"][0]["has_description"] is True


def test_a_description_does_not_use_up_the_measure_budget():
    notes = {"measures": [{"op": "describe"}, {"op": "fields"}, {"op": "area"}]}
    assert conversation.counted_measures(notes) == 1


def test_a_step_with_a_trailing_brace_is_still_read():
    step = checks.parse_step('{"action": "measure", "op": "area", "a": "Wind Farms", "b": null}}')
    assert step is not None
    assert step["action"] == "measure"


def test_a_step_with_a_status_line_after_it_is_still_read():
    reply = '{"action": "undo", "turn": 3, "reply": "Undone."}{"status": "Failed", "error": "1406"}'
    step = checks.parse_step(reply)
    assert step["action"] == "undo"


def test_a_phrase_whisper_repeats_is_kept_once():
    assert checks.clean_transcript("Undo that " * 60) == "Undo that"
    assert checks.clean_transcript("Undo that. Undo that. Undo that.") == "Undo that."
    assert checks.clean_transcript("What options do I have? What options do I have? What options do I have?") == (
        "What options do I have?")
    assert checks.clean_transcript("normalize the mean depth normalize the mean depth") == "normalize the mean depth"


def test_short_commands_come_through_unchanged():
    for said in ("undo that", "Yes.", "No.", "No, no.", "Hide bathymetry.", "Show the wind farms and the cables."):
        assert checks.clean_transcript(said) == said


def test_a_word_said_three_times_in_a_row_is_kept_once():
    assert checks.clean_transcript("yes yes yes") == "yes"


def test_a_looped_sentence_keeps_its_last_go_and_drops_characters_the_panel_cannot_draw():
    heard = ("Dissolve the military Areas allow in this Video. Dissolve the military Areas Toge했어 Togeth姿, "
             "Dissolve the military Areas Hover? Dissolve the Military Areas Together. territory Areas?.")
    assert checks.clean_transcript(heard) == "Dissolve the Military Areas Together."


def test_a_sentence_that_names_a_phrase_twice_is_left_alone():
    said = "Show the wind farms, then hide the wind farms."
    assert checks.clean_transcript(said) == said


def test_whisper_words_are_short_core_names_without_made_layers():
    layers = ["Wind Farms (Polygons) (EMODnet)", "Natura 2000 (EMODnet)",
              "500 m around Military Areas (Polygons) (EMODnet) (computed)", "Wind Farms (team GeoServer)"]
    words = checks.whisper_words(layers, ["bathymetry", "wind farms", "Natura 2000"])
    assert words == ["Wind Farms", "Natura 2000", "bathymetry"]


def test_whisper_words_stop_at_the_prompt_limit():
    layers = []
    for number in range(100):
        layers.append("Layer number " + str(number) + " (EMODnet)")
    words = checks.whisper_words(layers, ["bathymetry"])
    assert len(", ".join(words)) <= checks.MAX_PROMPT_CHARS
