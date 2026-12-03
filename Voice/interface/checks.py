"""Check what the language model answered before any of it reaches the map.

The model is asked for one line of JSON in words. Nothing forces it to keep to that, or to
name only layers that exist, so every answer goes through here first:

    parse_step        is the reply one of the steps at all?
    valid_operations  show, hide, toggle and colour only, and only on layers (and types) that are on the map
    valid_picks       only layers that a search in this conversation really returned
    valid_download    the same for the one layer a download names, or a layer a measure names

parse_region checks the region the headset sends with its sentence.

These functions take and return plain values and call nothing, so they can be tested alone.
"""

import colorsys
import json
import math
import re
import unicodedata

LAYER_ACTIONS = ("show", "hide", "toggle")
COLOUR_ACTION = "colour"
MAX_PICKS = 10

# The colours a colour operation may name, as the code the headset writes into the layer's types. The first seven
# are the pen's palette (PenColorPalette on the headset), so "red" by voice is the pen's red.
COLOURS = {
    "red": "#FF0400",
    "green": "#3AFF00",
    "blue": "#1300FF",
    "black": "#0A0A0A",
    "magenta": "#FF00FA",
    "yellow": "#FFFE02",
    "white": "#FFFFFF",
    "orange": "#FF8000",
    "purple": "#8000FF",
    "cyan": "#00FFFF",
    "grey": "#808080",
}
# Other words people use for those colours.
COLOUR_WORDS = {"gray": "grey", "pink": "magenta", "violet": "purple", "turquoise": "cyan"}
# colour_name reads a code by its hue, not by the nearest code in COLOURS: the nearest code would call light teal
# #85E2EC white. The colour name of each slice of the colour wheel, by the degree it ends at; red wraps round past 345.
HUE_NAMES = ((15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "cyan"), (255, "blue"),
             (290, "purple"), (345, "magenta"))
# Below this brightness a colour reads as black, and below this saturation as grey, or white above WHITE_VALUE.
# Picked by eye on the pen palette and EMODnet legend colours.
BLACK_VALUE = 0.2
GREY_SATURATION = 0.2
WHITE_VALUE = 0.85
# A colour code: an undo puts back the exact colour a type had, which need not be one of the names.
HEX_COLOUR = re.compile(r"#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?")
# The fields a layer type keeps its colours in (LayerTypeColour on the headset). A type may have different colours
# in them, such as a fill and a darker outline, so an undo puts back each field.
COLOUR_FIELDS = ("polygonColor", "lineColor", "pointColor", "colour")

# The questions the search service's /measure answers, and the ones that need a second layer.
MEASURE_OPS = ("area", "length", "count", "overlap", "distance", "inside", "against", "compare", "fields", "stats",
               "pairs", "describe", "shape", "top", "count_in", "where", "share", "list")
TWO_LAYER_OPS = ("overlap", "distance", "inside", "compare", "pairs", "count_in")
# The most answers an ask step may offer the user.
MAX_CHOICES = 6
# The most steps a plan may have. The same number as plan.MAX_STEPS in the search service.
MAX_PLAN_STEPS = 6

# The Belgian and southern Dutch coast, EPSG:3035, easting first: the region used when the
# headset sends none. The same box as download.DEFAULT_REGION in the search service.
DEFAULT_REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]

# Words Whisper adds when it reads a list aloud.
FILLER_WORDS = ("and", "the", "a", "or")
# A recital is at least this many expected names in a row (hand-picked).
MIN_NAMES_IN_ECHO = 3

# The JSON is taken from the first "{" to the last "}", which also copes with a reply the
# model wrapped in a code block or put a sentence in front of.
JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def read_json(text: str):
    """The JSON in text, or None.

    The BUas model sometimes doubles every brace, {{"action": ..., [{{...}}]}}, so a reply that
    starts with {{ is read again with each pair made one.
    strict=False lets a reply written as several lines keep a real line break inside its text,
    which strict JSON refuses. A backslash written just before a real line break is not an escape
    JSON knows, and valid JSON never holds one, so that pair is read as the escape backslash n.
    """
    text = text.replace("\\\n", "\\n")
    try:
        return json.loads(text, strict=False)
    except ValueError:
        pass
    # The model also sometimes adds a brace or a status line after a complete object ({...}}): the first
    # whole object is the step, and what follows it is dropped.
    first = first_object(text)
    if first is not None:
        return first
    if not text.startswith("{{"):
        return None
    single = text.replace("{{", "{").replace("}}", "}")
    try:
        return json.loads(single, strict=False)
    except ValueError:
        return None


def first_object(text: str):
    """The first complete JSON object at the start of text, ignoring anything after it; None when there is none."""
    decoder = json.JSONDecoder(strict=False)
    try:
        value, _ = decoder.raw_decode(text.lstrip())
    except ValueError:
        return None
    if not isinstance(value, dict):
        return None
    return value


def reply_text(step: dict) -> str:
    """The step's reply, with each line break the model wrote out as backslash n made a real one.

    The reply is a few lines, one per layer found. The BUas model often escapes the line break twice,
    so the panel would show a backslash and an n as text between the lines.
    """
    said = step.get("reply")
    if not isinstance(said, str):
        return ""
    return said.replace("\\n", "\n")


def whole_number(value) -> int | None:
    """value if it is a whole number, else None. JSON true and false are not numbers here."""
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    return value


def text_list(raw) -> list[str]:
    """The non-empty strings of a list the model wrote, trimmed; [] for anything that is not a list."""
    if not isinstance(raw, list):
        return []
    texts = []
    for item in raw:
        if isinstance(item, str) and item.strip():
            texts.append(item.strip())
    return texts


def answer_extras(step: dict) -> dict:
    """What an answer or a download may carry besides its own fields.

    Returns:
        {"confirm": True only when the model wrote true,
         "follows": the earlier turn it builds on, or None,
         "understood": how it understood the request, or ""}.
    """
    understood = step.get("understood")
    if not isinstance(understood, str):
        understood = ""
    return {"confirm": step.get("confirm") is True, "follows": whole_number(step.get("follows")),
            "understood": understood.strip()}


def choices_of(raw_options) -> list[str]:
    """An ask step's options: the texts, each once, at most MAX_CHOICES."""
    choices = []
    if not isinstance(raw_options, list):
        return choices
    for option in raw_options:
        if not isinstance(option, str):
            continue
        text = option.strip()
        if text and text not in choices:
            choices.append(text)
    return choices[:MAX_CHOICES]


def parse_step(reply: str) -> dict | None:
    """Read a step out of the model's reply, or None if it is not one.

    Returns:
        {"action": "search", "query": str},
        {"action": "answer", "operations": list, "layers": list, "reply": str,
         "confirm": bool, "follows": int or None, "understood": str} or
        {"action": "download", "id": str, "operations": list, "reply": str,
         "confirm": bool, "follows": int or None, "understood": str} or
        {"action": "undo", "turn": int or None, "reply": str} or
        {"action": "measure", "op": one of MEASURE_OPS, "a": str, "b": str or None, "field": str} or
        {"action": "plan", "layers": {name: id}, "steps": [dict, ...]} (the steps are checked by the
         search service) or
        {"action": "ask", "question": str, "options": [str, ...]} or
        {"action": "yes", "reply": str} or {"action": "no", "reply": str}.
        The lists, the ids and the turns are what the model wrote, not yet checked.
    """
    step, _ = read_step(reply)
    return step


def read_step(reply: str) -> tuple[dict | None, str]:
    """parse_step, also saying why a reply is not a step.

    Returns:
        (the step, "") as parse_step gives it, or (None, the reason) in words the model can act on when it is
        asked again.
    """
    match = JSON_OBJECT.search(reply)
    if match is None:
        return None, "it held no JSON object"
    text = match.group(0)
    step = read_json(text)
    if step is None:
        return None, json_error(text)
    if not isinstance(step, dict):
        return None, "it is not one JSON object"
    action = step.get("action")
    fields = ", ".join(sorted(step.keys()))

    if action == "search":
        query = step.get("query")
        if not isinstance(query, str) or not query.strip():
            return None, "a search needs \"query\", the words to search for; it had the fields " + fields
        return {"action": "search", "query": query.strip()}, ""

    if action == "answer":
        operations = step.get("operations")
        if not isinstance(operations, list):
            operations = []
        layers = step.get("layers")
        if not isinstance(layers, list):
            layers = []
        answer = {"action": "answer", "operations": operations, "layers": layers, "reply": reply_text(step)}
        answer.update(answer_extras(step))
        return answer, ""

    if action == "download":
        layer_id = step.get("id")
        if not isinstance(layer_id, str) or not layer_id.strip():
            return None, "a download needs \"id\", a layer id from the search results; it had the fields " + fields
        # A sentence such as "hide bathymetry and download the wind farms" also changes the map.
        operations = step.get("operations")
        if not isinstance(operations, list):
            operations = []
        download = {"action": "download", "id": layer_id.strip(), "operations": operations, "reply": reply_text(step)}
        download.update(answer_extras(step))
        return download, ""

    if action == "undo":
        # No turn means the latest change.
        return {"action": "undo", "turn": whole_number(step.get("turn")), "reply": reply_text(step)}, ""

    if action == "measure":
        op = step.get("op")
        if not isinstance(op, str) or op.strip().lower() not in MEASURE_OPS:
            return None, ("a measure needs \"op\", one of " + ", ".join(MEASURE_OPS) + "; it had the fields " + fields)
        first = step.get("a")
        if not isinstance(first, str) or not first.strip():
            return None, ("a measure needs the layer in \"a\", with a second layer in \"b\" when it compares two; "
                          + "it had the fields " + fields)
        second = step.get("b")
        if isinstance(second, str) and second.strip():
            second = second.strip()
        else:
            second = None
        field = step.get("field")
        if not isinstance(field, str):
            field = ""
        name = step.get("name")
        if not isinstance(name, str):
            name = ""
        order = step.get("order")
        if not isinstance(order, str):
            order = ""
        measure = {"action": "measure", "op": op.strip().lower(), "a": first.strip(), "b": second,
                   "field": field.strip(), "name": name.strip(), "order": order.strip().lower(),
                   "count": whole_number(step.get("count")), "types": text_list(step.get("types")),
                   "types_b": text_list(step.get("types_b"))}
        return measure, ""

    if action == "plan":
        plan_needs = ("a plan needs \"layers\" (each name with its id) and 1 to " + str(MAX_PLAN_STEPS)
                      + " \"steps\", each an object; it had the fields " + fields)
        raw_layers = step.get("layers")
        if not isinstance(raw_layers, dict):
            return None, plan_needs
        layers = {}
        for name, layer_id in raw_layers.items():
            if isinstance(name, str) and name.strip() and isinstance(layer_id, str) and layer_id.strip():
                layers[name.strip()] = layer_id.strip()
        steps = step.get("steps")
        if not layers or not isinstance(steps, list) or not steps or len(steps) > MAX_PLAN_STEPS:
            return None, plan_needs
        for one in steps:
            if not isinstance(one, dict):
                return None, plan_needs
        return {"action": "plan", "layers": layers, "steps": steps}, ""

    if action == "ask":
        question = step.get("question")
        if not isinstance(question, str) or not question.strip():
            return None, "an ask needs \"question\"; it had the fields " + fields
        return {"action": "ask", "question": question.strip().replace("\\n", "\n"),
                "options": choices_of(step.get("options"))}, ""

    if action in ("yes", "no"):
        return {"action": action, "reply": reply_text(step)}, ""

    return None, ("\"action\" must be one of search, answer, download, undo, measure, plan, ask, yes, no; it was "
                  + json.dumps(action))


def json_error(text: str) -> str:
    """Where text stops being JSON, for a reply read_json could not repair."""
    try:
        json.loads(text.replace("\\\n", "\\n"), strict=False)
    except ValueError as exc:
        position = getattr(exc, "pos", 0)
        around = text[max(0, position - 40):position + 20]
        message = getattr(exc, "msg", str(exc))
        return "it is not valid JSON (" + message + " near: " + around + ")"
    return "it is not valid JSON"


def valid_operations(raw_operations: list, map_layers: list[str], layer_types: dict | None = None) -> list[dict]:
    """Keep the operations that name a real action and at least one layer on the map.

    A name is matched without regard to capitals or spaces around it, and returned in the
    map's own spelling, so a model that writes "bathymetry" for "Bathymetry" still hides the
    right layer. The action is matched without regard to capitals too.

    Args:
        raw_operations: The "operations" list as the model wrote it.
        map_layers: The names of the layers in the caller's session.
        layer_types: Each layer's type names, {"Wind Farms": ["Planned", "Built"]}, as the headset sent them.
            A colour operation needs them; without them it is dropped.

    Returns:
        [{"action": "hide", "layers": ["Bathymetry"]}, ...], possibly empty. A colour operation comes out as one
        per layer: {"action": "colour", "layers": ["Wind Farms"], "types": ["Planned"], "colour": "#FF0400",
        "name": "red"}.
    """
    spelling = {}
    for name in map_layers:
        spelling[name.lower()] = name

    operations = []
    for raw in raw_operations:
        if not isinstance(raw, dict):
            continue
        action = raw.get("action")
        if not isinstance(action, str):
            continue
        action = action.lower()
        if action not in LAYER_ACTIONS and action != COLOUR_ACTION:
            continue
        raw_layers = raw.get("layers")
        if not isinstance(raw_layers, list):
            continue

        layers = []
        for name in raw_layers:
            if not isinstance(name, str):
                continue
            on_map = spelling.get(name.strip().lower())
            if on_map is not None and on_map not in layers:
                layers.append(on_map)

        if not layers:
            continue
        if action == COLOUR_ACTION:
            operations.extend(valid_colourings(raw, layers, layer_types))
        else:
            operations.append({"action": action, "layers": layers})
    return operations


def colour_value(raw) -> tuple[str, str] | None:
    """The colour a colour operation names, as (code, name): ("#FF0400", "red") for a listed name or another word
    for one, the code twice for a "#RRGGBB" or "#RRGGBBAA" code, or None for anything else."""
    if not isinstance(raw, str):
        return None
    word = raw.strip().lower()
    if word in COLOUR_WORDS:
        word = COLOUR_WORDS[word]
    if word in COLOURS:
        return COLOURS[word], word
    code = raw.strip().upper()
    if HEX_COLOUR.fullmatch(code):
        return code, code
    return None


def colour_name(code: str) -> str:
    """The colour word for a "#RRGGBB" or "#RRGGBBAA" code, read from its hue (HUE_NAMES), so "the blue ones" can be
    matched to a type the headset sent as "#1F78B4CC". Empty for anything that is not a code."""
    if not isinstance(code, str) or not HEX_COLOUR.fullmatch(code.strip()):
        return ""
    digits = code.strip()[1:7]
    red = int(digits[0:2], 16) / 255
    green = int(digits[2:4], 16) / 255
    blue = int(digits[4:6], 16) / 255
    hue, saturation, value = colorsys.rgb_to_hsv(red, green, blue)
    if value < BLACK_VALUE:
        return "black"
    if saturation < GREY_SATURATION:
        if value > WHITE_VALUE:
            return "white"
        return "grey"
    degrees = hue * 360
    for upper, name in HUE_NAMES:
        if degrees < upper:
            return name
    return "red"


def valid_colourings(raw: dict, layers: list[str], layer_types: dict | None) -> list[dict]:
    """One checked colour operation per layer, for the layer's types that the operation names.

    No types named means every type of the layer. A type is matched like a layer name, and one the layer does not
    have is left out; a layer left with no type is dropped. An operation given as a code may carry the "name" to
    say it by, and an undo keeps its "undo" mark so the panel can say "Recolouring undone".
    """
    colour = colour_value(raw.get("colour"))
    if colour is None:
        return []
    code, name = colour
    given_name = raw.get("name")
    is_code = name == code
    if is_code and isinstance(given_name, str) and given_name.strip():
        name = given_name.strip()

    raw_types = raw.get("types")
    if not isinstance(raw_types, list):
        raw_types = []

    fields = valid_fields(raw.get("fields"))

    operations = []
    for layer in layers:
        known = []
        if layer_types is not None:
            known = layer_types.get(layer, [])
        types = matched_types(raw_types, known)
        if not types:
            continue
        operation = {"action": COLOUR_ACTION, "layers": [layer], "types": types, "colour": code, "name": name}
        if fields is not None:
            operation["fields"] = fields
        if raw.get("undo") is True:
            operation["undo"] = True
        operations.append(operation)
    return operations


def valid_fields(raw) -> dict | None:
    """A type's colour fields as an undo carries them, {"polygonColor": "#85E2EC33", "lineColor": None}: only the
    known fields, each a colour code or None (the type did not have it). None when raw is not such a dict."""
    if not isinstance(raw, dict) or not raw:
        return None
    fields = {}
    for field, value in raw.items():
        if field not in COLOUR_FIELDS:
            return None
        is_code = isinstance(value, str) and HEX_COLOUR.fullmatch(value) is not None
        if value is not None and not is_code:
            return None
        fields[field] = value
    return fields


def matched_types(raw_types: list, known: list[str]) -> list[str]:
    """The layer's types that raw_types names, in the layer's own spelling, or all of them when it names none."""
    if not raw_types:
        return list(known)
    spelling = {}
    for name in known:
        spelling[name.strip().lower()] = name
    types = []
    for raw in raw_types:
        if not isinstance(raw, str):
            continue
        found = spelling.get(raw.strip().lower())
        if found is not None and found not in types:
            types.append(found)
    return types


def valid_picks(raw_ids: list, found_ids: list[str]) -> list[str]:
    """Keep the picked ids that a search in this conversation returned, each once.

    Args:
        raw_ids: The "layers" list as the model wrote it.
        found_ids: Every id any search in the conversation has returned.

    Returns:
        Up to MAX_PICKS ids, in the model's order.
    """
    picks = []
    for layer_id in raw_ids:
        if layer_id in found_ids and layer_id not in picks:
            picks.append(layer_id)
    return picks[:MAX_PICKS]


def valid_download(raw_id: str, found_ids: list[str]) -> str | None:
    """The id a download step names, if a search in this conversation returned it.

    Matched without regard to capitals, because the model may write "e4" for "E4".

    Returns:
        The id as the search wrote it, or None.
    """
    for layer_id in found_ids:
        if layer_id.lower() == raw_id.strip().lower():
            return layer_id
    return None


def parse_region(text: str) -> tuple[list[float] | None, str]:
    """Read the "minx,miny,maxx,maxy" region the headset sends, in EPSG:3035.

    Args:
        text: The form field as sent. Empty means DEFAULT_REGION.

    Returns:
        (the 4 numbers, "") or (None, a sentence saying what is wrong with it).
    """
    if not text.strip():
        return list(DEFAULT_REGION), ""

    parts = text.split(",")
    if len(parts) != 4:
        return None, "region must be 4 numbers, minx,miny,maxx,maxy in EPSG:3035, not " + repr(text)

    region = []
    for part in parts:
        try:
            number = float(part)
        except ValueError:
            return None, "region must be 4 numbers, minx,miny,maxx,maxy in EPSG:3035, not " + repr(text)
        if not math.isfinite(number):
            return None, "region must be 4 finite numbers, not NaN or infinity: " + repr(text)
        region.append(number)

    if region[0] >= region[2] or region[1] >= region[3]:
        return None, "region must be minx,miny,maxx,maxy, with each min smaller than its max: " + repr(text)
    return region, ""


def is_list_echo(transcript: str, expected: list[str]) -> bool:
    """Detect Whisper reciting its list of expected names instead of transcribing speech.

    Whisper cannot report hearing nothing. Given near-silence and a list of names to expect,
    the most plausible text is that list.

    A recital follows the list: the same names, in the same order, and nothing else. So a
    transcript is an echo when it is three or more of the expected names in a row, in the
    order Whisper was given them. A person who names layers picks their own, in their own
    order, which is why "bathymetry and wind farms" is speech even when both are expected.

    Args:
        transcript: The text Whisper returned.
        expected: The names Whisper was told to expect, in the order it was given them.
    """
    spoken = []
    for word in re.findall(r"[a-z0-9]+", transcript.lower()):
        if word not in FILLER_WORDS:
            spoken.append(word)
    if not spoken:
        return False

    names = []
    for name in expected:
        names.append(re.findall(r"[a-z0-9]+", name.lower()))

    for start in range(len(names)):
        recited = []
        for count in range(1, len(names) - start + 1):
            recited = recited + names[start + count - 1]
            if len(recited) > len(spoken):
                break
            if count >= MIN_NAMES_IN_ECHO and recited == spoken:
                return True
    return False


# Whisper's prompt: kept short, because a long prompt makes Whisper loop. Lists the map's layers by core name, then
# the fixed vocabulary.
MAX_PROMPT_CHARS = 300
# A trailing "(EMODnet)", "(Polygons)", "(computed)" or "(2)" says where a layer came from, not what is said.
TRAILING_BRACKETS = re.compile(r"\s*\([^()]*\)\s*$")


def core_name(name: str) -> str:
    """A layer name without its trailing brackets: "Wind Farms (Polygons) (EMODnet)" -> "Wind Farms"."""
    core = name.strip()
    while True:
        shorter = TRAILING_BRACKETS.sub("", core)
        if shorter == core or not shorter:
            return core
        core = shorter


def whisper_words(map_layers: list[str], vocabulary: list[str]) -> list[str]:
    """The words handed to Whisper as its prompt: each once, made layers left out, at most MAX_PROMPT_CHARS.

    A made layer's name is a sentence about other layers ("500 m around Military Areas (computed)"); its words are
    already in the list through the layers it was made from.
    """
    words = []
    seen = set()
    length = 0
    for name in map_layers + vocabulary:
        if name.strip().endswith("(computed)"):
            continue
        core = core_name(name)
        if not core or core.lower() in seen:
            continue
        added_length = len(core) + 2
        if length + added_length > MAX_PROMPT_CHARS:
            continue
        seen.add(core.lower())
        words.append(core)
        length += added_length
    return words


# Characters kept in a transcript: ASCII printable, common punctuation, and Latin letters.
EXTRA_KEPT = "’‘“”–—°²³€£"


def is_kept_character(character: str) -> bool:
    if character.isascii():
        return character.isprintable()
    if character in EXTRA_KEPT:
        return True
    return character.isalpha() and unicodedata.name(character, "").startswith("LATIN")


def clean_transcript(text: str) -> str:
    """Whisper's text made fit to act on: whitespace turned into single spaces and unrenderable glyphs dropped."""
    spaced = " ".join(text.split())
    kept = []
    for character in spaced:
        if is_kept_character(character):
            kept.append(character)
    return " ".join("".join(kept).split())
