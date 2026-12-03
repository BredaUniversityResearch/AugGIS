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

import json
import math
import re
import unicodedata

LAYER_ACTIONS = ("show", "hide", "toggle")
COLOUR_ACTION = "colour"
MAX_PICKS = 10

# The colours a colour operation may name, as the code the headset writes into the layer's types. The first seven
# are the pen's palette (PenColorPalette on the drawing branch), so "red" by voice is the pen's red.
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
# A recital is at least this many expected names in a row. A judgement, not a measurement.
MIN_NAMES_IN_ECHO = 3

# The JSON is taken from the first "{" to the last "}", which also copes with a reply the
# model wrapped in a code block or put a sentence in front of.
JSON_OBJECT = re.compile(r"\{.*\}", re.DOTALL)


def read_json(text: str):
    """The JSON in text, or None.

    The BUas model sometimes doubles every brace, {{"action": ..., [{{...}}]}}, as if it were
    filling in a template, so a reply that starts with {{ is read again with each pair made one.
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
    match = JSON_OBJECT.search(reply)
    if match is None:
        return None
    step = read_json(match.group(0))
    if not isinstance(step, dict):
        return None

    if step.get("action") == "search":
        query = step.get("query")
        if not isinstance(query, str) or not query.strip():
            return None
        return {"action": "search", "query": query.strip()}

    if step.get("action") == "answer":
        operations = step.get("operations")
        if not isinstance(operations, list):
            operations = []
        layers = step.get("layers")
        if not isinstance(layers, list):
            layers = []
        answer = {"action": "answer", "operations": operations, "layers": layers, "reply": reply_text(step)}
        answer.update(answer_extras(step))
        return answer

    if step.get("action") == "download":
        layer_id = step.get("id")
        if not isinstance(layer_id, str) or not layer_id.strip():
            return None
        # A sentence such as "hide bathymetry and download the wind farms" also changes the map.
        operations = step.get("operations")
        if not isinstance(operations, list):
            operations = []
        download = {"action": "download", "id": layer_id.strip(), "operations": operations, "reply": reply_text(step)}
        download.update(answer_extras(step))
        return download

    if step.get("action") == "undo":
        # No turn means the latest change.
        return {"action": "undo", "turn": whole_number(step.get("turn")), "reply": reply_text(step)}

    if step.get("action") == "measure":
        op = step.get("op")
        if not isinstance(op, str) or op.strip().lower() not in MEASURE_OPS:
            return None
        first = step.get("a")
        if not isinstance(first, str) or not first.strip():
            return None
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
        return {"action": "measure", "op": op.strip().lower(), "a": first.strip(), "b": second, "field": field.strip(),
                "name": name.strip(), "order": order.strip().lower(), "count": whole_number(step.get("count"))}

    if step.get("action") == "plan":
        raw_layers = step.get("layers")
        if not isinstance(raw_layers, dict):
            return None
        layers = {}
        for name, layer_id in raw_layers.items():
            if isinstance(name, str) and name.strip() and isinstance(layer_id, str) and layer_id.strip():
                layers[name.strip()] = layer_id.strip()
        steps = step.get("steps")
        if not layers or not isinstance(steps, list) or not steps or len(steps) > MAX_PLAN_STEPS:
            return None
        for one in steps:
            if not isinstance(one, dict):
                return None
        return {"action": "plan", "layers": layers, "steps": steps}

    if step.get("action") == "ask":
        question = step.get("question")
        if not isinstance(question, str) or not question.strip():
            return None
        return {"action": "ask", "question": question.strip().replace("\\n", "\n"),
                "options": choices_of(step.get("options"))}

    if step.get("action") in ("yes", "no"):
        return {"action": step["action"], "reply": reply_text(step)}

    return None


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
    the most plausible text is that list. Measured on the headset: a 0.16 s clip at peak
    0.001 came back as the layer list.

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


# Whisper's prompt. A long one (the whole map's names, made layers included, ~1,500 characters) put Whisper into
# repetition loops on the headset: "Undo that" 60 times, one sentence said 4 times over. So the prompt is a short
# list of the words Whisper gets wrong: the map's layers by their core name, then the fixed vocabulary.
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


# Characters kept in a transcript: Latin letters and common punctuation. Whisper looping sometimes drifts into
# another script halfway through a word ("Toge했어"), which the panel's font draws as boxes.
EXTRA_KEPT = "’‘“”–—°²³€£"
# A phrase said this many times or more, not back to back, means Whisper looped and rewrote the sentence each
# time ("Dissolve the military areas ..., Dissolve the military areas ..."). A judgement from the headset logs.
MIN_LOOPS = 3
LOOP_KEY_WORDS = 3


def is_kept_character(character: str) -> bool:
    if character.isascii():
        return character.isprintable()
    if character in EXTRA_KEPT:
        return True
    return character.isalpha() and unicodedata.name(character, "").startswith("LATIN")


def plain_words(words: list[str]) -> list[str]:
    """The words lower-cased and without punctuation, for comparing."""
    plain = []
    for word in words:
        plain.append(re.sub(r"[^\w]", "", word.lower()))
    return plain


def without_word_runs(words: list[str]) -> list[str]:
    """The words with one word said 3 or more times in a row kept once; a word said twice stays."""
    plain = plain_words(words)
    kept = []
    start = 0
    while start < len(words):
        end = start
        while end + 1 < len(words) and plain[end + 1] == plain[start]:
            end += 1
        run_length = end - start + 1
        if run_length >= 3:
            kept.append(words[end])
        else:
            kept.extend(words[start:end + 1])
        start = end + 1
    return kept


def without_repeats(words: list[str]) -> list[str]:
    """The words with any run of 2 or more words said again straight after itself kept once:
    "undo that undo that undo that" -> "undo that". A single word is collapsed only when it comes 3 or more
    times in a row, because "no, no" is speech."""
    words = without_word_runs(words)
    changed = True
    while changed:
        changed = False
        plain = plain_words(words)
        for size in range(len(words) // 2, 1, -1):
            for start in range(0, len(words) - 2 * size + 1):
                first = plain[start:start + size]
                second = plain[start + size:start + 2 * size]
                if first != second:
                    continue
                words = words[:start + size] + words[start + 2 * size:]
                changed = True
                break
            if changed:
                break
    return words


def last_loop(words: list[str]) -> list[str]:
    """When a 3-word phrase starts MIN_LOOPS or more times, only the last time, up to the end of its sentence:
    Whisper's last go at a looped sentence is the one it finished."""
    plain = plain_words(words)
    starts = {}
    for index in range(len(words) - LOOP_KEY_WORDS + 1):
        key = " ".join(plain[index:index + LOOP_KEY_WORDS])
        if key not in starts:
            starts[key] = []
        starts[key].append(index)
    last_start = None
    for found in starts.values():
        if len(found) >= MIN_LOOPS:
            if last_start is None or found[0] < last_start[0]:
                last_start = found
    if last_start is None:
        return words
    kept = []
    for word in words[last_start[-1]:]:
        kept.append(word)
        if word.endswith((".", "?", "!")):
            break
    return kept


def clean_transcript(text: str) -> str:
    """Whisper's text made fit to act on: characters the panel cannot draw dropped, a phrase repeated back to back
    kept once, a looped sentence cut to its last go, and the spaces tidied."""
    kept = []
    for character in text:
        if is_kept_character(character):
            kept.append(character)
    words = "".join(kept).split()
    words = without_repeats(words)
    words = last_loop(words)
    cleaned = " ".join(words).strip()
    # A repeat that ended mid-sentence can leave the punctuation of the copy that was dropped: "that,".
    cleaned = re.sub(r"[,;:\s]+$", "", cleaned)
    return cleaned
