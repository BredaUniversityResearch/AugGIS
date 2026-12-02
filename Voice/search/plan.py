"""Make one new layer by running a short plan of operations, in the map's region.

A plan names its layers once and then lists steps. A step works on a named layer or on the
result of an earlier step ("as"), so one request can chain operations:

    layers = {"farms": windfarms, "cables": powercables, "natura": natura}
    steps = [{"op": "buffer", "of": "cables", "distance": 2000, "as": "near"},
             {"op": "difference", "of": "farms", "with": "near", "as": "free"},
             {"op": "intersect", "of": "free", "with": "natura"}]
    await run_plan(layers, steps, region)

Each layer is downloaded once, however many steps use it. geoprocess.py runs the operations that change
shapes and dataprocess.py the ones that work on their data (filter, count_in, classify, heatmap, ...).
A data step carries its settings beside "op": {"op": "filter", "of": "farms", "field": "status",
"compare": "=", "value": "Planned"}.
The answer has one sentence per step and the last step's result as an AugGIS layer entry.
Nothing is kept.

    -> {"kind": "shapes", "title": "...", "value": 41.2, "unit": "km²", "line": "<the last step's sentence>",
        "steps": [{"as": "near", "op": "buffer", "title": "...", "value": ..., "unit": "km²", "line": "..."}, ...],
        "details": [], "layer": <one config.json vector layer entry>, "objects": 3, "took_ms": 2100}
"""

import asyncio
import time

import dataprocess
import geoprocess
import measure
from refused import Refused

MAX_STEPS = 6
# The settings a data step may carry, passed on to dataprocess.run as they are.
PARAM_KEYS = ("field", "compare", "value", "method", "classes", "count", "order", "low", "high", "factor")


class Named:
    """A layer's shapes, or a step's result, under the name later steps use for it.

    short is the title for the layer menu, built from the layers' core names ("Wind Farms", not
    "Wind Farms (Polygons) (EMODnet)"); sources is how many of the plan's layers went into it.
    """

    def __init__(self, title: str, shapes: list, short: str = "", sources: int = 1):
        self.title = title
        self.shapes = shapes
        self.short = short
        if not short:
            self.short = geoprocess.core_title(title)
        self.sources = sources


# Ops that put two layers' shapes into one; once they hold 3 or more layers, the short name only counts them.
JOINING_OPS = ("merge", "combine", "union")


def short_title_of(step: dict, made_title: str, named: dict[str, Named]) -> str:
    """The step's title for the layer menu: its full title with each layer's title swapped for its short one.

    Every operation's title holds its layers' titles word for word ("500 m around <a>"), so swapping them gives
    "500 m around Military Areas". A merge, union or combine of 3 or more layers is "Merge of 3 layers".
    """
    first = named[step["of"]]
    second = None
    if step["with"] is not None:
        second = named[step["with"]]
    sources = sources_of(step, named)
    if step["op"] in JOINING_OPS and sources >= 3:
        return step["op"].capitalize() + " of " + str(sources) + " layers"

    short = made_title
    # The longer title first, so a title that holds the other one is swapped whole.
    swaps = [(first.title, first.short)]
    if second is not None:
        swaps.append((second.title, second.short))
        if len(second.title) > len(first.title):
            swaps.reverse()
    for title, its_short in swaps:
        if title:
            short = short.replace(title, its_short)
    return short


def sources_of(step: dict, named: dict[str, Named]) -> int:
    sources = named[step["of"]].sources
    if step["with"] is not None:
        sources += named[step["with"]].sources
    return sources


def text_of(step: dict, key: str) -> str:
    """A step's value for this key as trimmed text, or "" when it is missing or not text."""
    value = step.get(key)
    if isinstance(value, str):
        return value.strip()
    return ""


def distance_of(step: dict) -> float | None:
    value = step.get("distance")
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def checked_steps(steps: list, layer_names: list[str]) -> list[dict]:
    """The steps in one fixed shape, each checked against the menu and the names before it.

    Returns:
        [{"op", "of", "with": str or None, "distance": float or None, "as": str, "params": dict}, ...].
        A step without "as" is called "step 1", "step 2", ... "params" holds a data step's settings.

    Raises:
        Refused: 400 with which step is wrong and why.
    """
    if not isinstance(steps, list) or not steps:
        raise Refused(400, "A plan needs at least one step.")
    if len(steps) > MAX_STEPS:
        raise Refused(400, "A plan may have at most " + str(MAX_STEPS) + " steps, and this one has "
                      + str(len(steps)) + ".")

    known = list(layer_names)
    checked = []
    for number, step in enumerate(steps, start=1):
        where = "Step " + str(number)
        if not isinstance(step, dict):
            raise Refused(400, where + " is not a step.")
        op = text_of(step, "op").lower()
        first = text_of(step, "of")
        second = text_of(step, "with")
        distance = distance_of(step)
        params = {}
        for key in PARAM_KEYS:
            if key in step:
                params[key] = step[key]
        is_data_op = op in dataprocess.OPS
        try:
            if is_data_op:
                dataprocess.check(op, bool(second), params, distance)
            else:
                geoprocess.check(op, bool(second), distance)
        except Refused as refused:
            raise Refused(400, where + ": " + refused.message)

        if first not in known:
            raise Refused(400, where + " works on " + repr(first) + ", which is not a layer of this plan or an "
                          + "earlier step. Known: " + ", ".join(known) + ".")
        needs_b = op in geoprocess.NEEDS_B or op in dataprocess.NEEDS_B
        if not needs_b:
            second = ""
        if second and second not in known:
            raise Refused(400, where + " uses " + repr(second) + ", which is not a layer of this plan or an "
                          + "earlier step. Known: " + ", ".join(known) + ".")

        name = text_of(step, "as")
        if not name:
            name = "step " + str(number)
        if name in known:
            raise Refused(400, where + " is called " + repr(name) + ", and that name is already taken.")
        known.append(name)

        with_name = None
        if second:
            with_name = second
        checked.append({"op": op, "of": first, "with": with_name, "distance": distance, "as": name, "params": params})
    return checked


def reach_of(steps: list[dict]) -> float:
    """How far the plan's buffers and heatmaps can reach in all, in metres: a shape just outside the
    map still grows into it, or still adds to a heatmap square at its edge."""
    total = 0.0
    for step in steps:
        if step["op"] in ("buffer", "heatmap"):
            total += step["distance"]
    return total


def used_layers(steps: list[dict], layer_names: list[str]) -> list[str]:
    """The plan's layers that a step works on, in the order they are first used."""
    used = []
    for step in steps:
        for name in (step["of"], step["with"]):
            if name in layer_names and name not in used:
                used.append(name)
    return used


def run_step(step: dict, named: dict[str, Named], region: list[float]) -> dict:
    """One step's geoprocess.run result, cut to this region."""
    first = named[step["of"]]
    b_title = ""
    b_shapes = []
    if step["with"] is not None:
        second = named[step["with"]]
        b_title = second.title
        b_shapes = second.shapes
    if step["op"] in dataprocess.OPS:
        return dataprocess.run(step["op"], first.title, first.shapes, b_title, b_shapes, step["params"],
                               step["distance"], region)
    return geoprocess.run(step["op"], first.title, first.shapes, b_title, b_shapes, step["distance"], region)


def heatmap_under_peaks(steps: list[dict], results: dict[str, dict]) -> dict | None:
    """When the plan ends in peaks of a heatmap it made itself, that heatmap's result: the peaks alone would
    leave the heatmap the sentence asked for off the map."""
    last_step = steps[-1]
    if last_step["op"] != "peaks":
        return None
    for step in steps[:-1]:
        is_its_heatmap = step["as"] == last_step["of"] and step["op"] == "heatmap"
        if is_its_heatmap:
            return results[step["as"]]
    return None


def nearest_lines_layer(step: dict, result: dict, named: dict[str, Named], region: list[float]) -> dict | None:
    """When the plan ends in nearest, the layer of lines from each shape to its nearest one: the joined shapes
    sit exactly on the old ones, so without the lines nothing new shows on the table."""
    if step["op"] != "nearest":
        return None
    lines = result.get("lines")
    if not lines:
        return None
    first = named[step["of"]]
    second = named[step["with"]]
    title = first.title + " to the nearest of " + second.title
    short = first.short + " to nearest " + second.short
    # The menu row has room for about 19 characters before " (lines) (computed)"; drop "nearest" before the target's name.
    room = geoprocess.MAX_SHORT_CHARS - len(" (lines)" + geoprocess.NAME_SUFFIX)
    if len(short) > room:
        short = first.short + " to " + second.short
    try:
        built = geoprocess.entry_of(title, lines, region, result.get("planned"), short)
    except Refused:
        return None
    layer = built["layer"]
    layer["name"] = title + " (lines)" + geoprocess.NAME_SUFFIX
    layer["short"] = geoprocess.short_name(short, "lines")
    return layer


def compute(steps: list[dict], named: dict[str, Named], region: list[float], wide_region: list[float]) -> dict:
    """Run the steps on downloaded shapes and build the last one's layer entry. Called off the request thread.

    A step's result is kept for the wide region, so a later buffer still reaches in from just
    outside the map; its sentence and size are for the region itself.

    Raises:
        Refused: 422 naming the step that could not be run, with geoprocess's reason.
    """
    done = []
    last = None
    results = {}
    shorts = {}
    for number, step in enumerate(steps, start=1):
        try:
            last = run_step(step, named, region)
            results[step["as"]] = last
            passed_on = last
            if wide_region != region:
                passed_on = run_step(step, named, wide_region)
        except Refused as refused:
            raise Refused(refused.status, "Step " + str(number) + " (" + step["op"] + "): " + refused.message)
        short = short_title_of(step, passed_on["title"], named)
        shorts[step["as"]] = short
        named[step["as"]] = Named(passed_on["title"], passed_on["shapes"], short, sources_of(step, named))
        done.append({"as": step["as"], "op": step["op"], "title": last["title"], "value": last["value"],
                     "unit": last["unit"], "line": last["line"]})

    last_short = shorts[steps[-1]["as"]]
    built = geoprocess.entry_of(last["title"], last["shapes"], region, last.get("planned"), last_short)
    heatmap = heatmap_under_peaks(steps, results)
    if heatmap is not None:
        heatmap_short = shorts[steps[-1]["of"]]
        heatmap_built = geoprocess.entry_of(heatmap["title"], heatmap["shapes"], region, heatmap.get("planned"),
                                            heatmap_short)
        built["more_layers"].insert(0, heatmap_built["layer"])
        built["more_layers"].extend(heatmap_built["more_layers"])
    lines_layer = nearest_lines_layer(steps[-1], last, named, region)
    if lines_layer is not None:
        built["more_layers"].append(lines_layer)
    return {"kind": "shapes", "title": last["title"], "value": last["value"], "unit": last["unit"],
            "line": last["line"], "details": last["details"], "steps": done,
            "layer": built["layer"], "more_layers": built["more_layers"], "objects": built["objects"]}


async def run_plan(layers: dict[str, dict], steps: list, region: list[float]) -> dict:
    """Download the plan's layers once each, run its steps, and answer with the last step's layer.

    Args:
        layers: The catalogue entry of each layer, under the name the steps use for it.
        steps: The steps as the caller wrote them; checked here.
        region: [minx, miny, maxx, maxy] in EPSG:3035.

    Raises:
        Refused: 400 for a plan that is wrong (checked_steps), or any reason a measure or an
            operation can be refused for.
    """
    started = time.perf_counter()
    layer_names = list(layers.keys())
    checked = checked_steps(steps, layer_names)
    wide_region = geoprocess.grown(region, reach_of(checked))

    named = {}
    for name in used_layers(checked, layer_names):
        layer = layers[name]
        collection = await measure.collection_of(layer, wide_region)
        named[name] = Named(measure.title_of(layer), measure.shapes_in_region(collection, wide_region))

    # Melting big layers takes about a second a step, which would hold up every other request.
    result = await asyncio.to_thread(compute, checked, named, region, wide_region)
    result["took_ms"] = round((time.perf_counter() - started) * 1000)
    return result
