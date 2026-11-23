"""Check what the language model answered before any of it reaches the map.

The model is asked for one line of JSON in words. Nothing forces it to keep to that, or to
name only layers that exist, so every answer goes through here first:

    parse_step        is the reply one of the steps at all?
    valid_operations  show, hide and toggle only, and only on layers that are on the map
    valid_picks       only layers that a search in this conversation really returned
    valid_download    the same for the one layer a download names, or a layer a measure names

parse_region checks the region the headset sends with its sentence.

These functions take and return plain values and call nothing, so they can be tested alone.
"""

import json
import math
import re

LAYER_ACTIONS = ("show", "hide", "toggle")
MAX_PICKS = 10

# The questions the search service's /measure answers, and the ones that need a second layer.
MEASURE_OPS = ("area", "length", "count", "overlap", "distance", "inside", "against", "compare", "fields", "stats",
               "pairs", "describe", "shape", "top", "count_in")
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
    if not text.startswith("{{"):
        return None
    single = text.replace("{{", "{").replace("}}", "}")
    try:
        return json.loads(single, strict=False)
    except ValueError:
        return None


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


def valid_operations(raw_operations: list, map_layers: list[str]) -> list[dict]:
    """Keep the operations that name a real action and at least one layer on the map.

    A name is matched without regard to capitals or spaces around it, and returned in the
    map's own spelling, so a model that writes "bathymetry" for "Bathymetry" still hides the
    right layer. The action is matched without regard to capitals too.

    Args:
        raw_operations: The "operations" list as the model wrote it.
        map_layers: The names of the layers in the caller's session.

    Returns:
        [{"action": "hide", "layers": ["Bathymetry"]}, ...], possibly empty.
    """
    spelling = {}
    for name in map_layers:
        spelling[name.lower()] = name

    operations = []
    for raw in raw_operations:
        if not isinstance(raw, dict):
            continue
        action = raw.get("action")
        if not isinstance(action, str) or action.lower() not in LAYER_ACTIONS:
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

        if layers:
            operations.append({"action": action.lower(), "layers": layers})
    return operations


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
