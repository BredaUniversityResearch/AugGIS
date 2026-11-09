"""Turn a layer's legend into the types its shapes get: a name and the colours for each.

A layer's legend, from its WMS GetLegendGraphic (fetch.get_legend), lists the rules the map
server draws it with. One rule:

    {"title": "Production", "filter": "[status = 'Production']",
     "symbolizers": [{"Polygon": {"fill": "#E6B774", "fill-opacity": "0.2", "stroke": "#B87500"}}]}

Each rule becomes one of the layer's types, and each shape gets the first rule it matches.
Only two kinds of rule are read: one with no filter, and one with a single
[attribute = 'value'] filter. A layer with any other filter (AND, OR, <, >, IN, IS NULL)
gets one colour for everything, and the answer says so. The rule above becomes the type:

    {"name": "Production", "value": 1, "polygonColor": "#E6B77433", "lineColor": "#B87500FF", ...}

Three calls are all another file needs:

    planned, outcome = plan_types(title, rules, tag)    once per layer
    index = type_for(properties, planned)               once per shape
    types = type_entries(planned)                       once, after the last shape

Every colour also says where it came from ("the rule's fill", "a spare colour"), and
colour_sources(planned) lists that per type, so an answer can show why a shape has its colour.

Nothing here asks a server.
"""

import re

COLOURS_FROM_LEGEND = "legend"
COLOURS_COMPLEX = "single colour, complex rules not supported yet"
COLOURS_NO_LEGEND = "single colour, the legend did not load"
COLOURS_LEGEND_EMPTY = "single colour, the legend has no colours"

# The only filter read: [status = 'Approved'].
SIMPLE_FILTER = re.compile(r"^\[\s*(\w+)\s*=\s*'([^']*)'\s*\]$")
HEX_COLOUR = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Shapes that match none of the legend's rules.
OTHER_COLOUR = "#9E9E9E"
OTHER_NAME = "Other"

# Where a colour came from, when it is not one of the rule's own.
FROM_SPARE = "a spare colour"
FROM_NO_LEGEND = "grey, the legend gave no colours"
FROM_NO_RULE = "grey, no rule matched"

# Used for a rule that has no colour of its own, such as a point drawn with a picture icon.
SPARE_COLOURS = ["#E6194B", "#3CB44B", "#4363D8", "#F58231", "#911EB4", "#42D4F4", "#F032E6", "#BFEF45"]

# How see-through a fill made from a hatch pattern or an outline is: 0x4D is 30 % cover.
SEE_THROUGH = "4D"

# GeoServer's "generic" style picks a rule by geometry: 0 is a point, 1 a line, 2 a polygon.
GEOMETRY_FILTER = re.compile(r"^\[\s*dimension\(geometry\(\)\)\s*=\s*'(\d)'\s*\]$")
# It also has a rule for pictures, which a shape layer never reaches.
COVERAGE_FILTER = re.compile(r"^\[\s*isCoverage\(\)\s*=\s*'true'\s*\]$")
DIMENSIONS = {"Point": "0", "Line": "1", "Polygon": "2"}

SHAPE_KINDS = ("Polygon", "Line", "Point")


def hex_colour(colour, opacity) -> str | None:
    """A legend colour and its opacity as AugGIS's #RRGGBBAA: "#85E2EC" and "0.2" give "#85E2EC33".

    Returns:
        The colour, or None when it is not a #RRGGBB colour.
    """
    if not isinstance(colour, str) or not HEX_COLOUR.match(colour):
        return None

    alpha = 1.0
    try:
        alpha = float(opacity)
    except (TypeError, ValueError):
        pass
    alpha = min(max(alpha, 0.0), 1.0)
    return colour.upper() + format(round(alpha * 255), "02X")


def solid(colour: str | None) -> str | None:
    """A colour with nothing showing through it: "#85E2EC33" gives "#85E2ECFF". None stays None."""
    if colour is None:
        return None
    return colour[:7] + "FF"


def faint(colour: str | None) -> str | None:
    """A colour as a 30 % fill: "#B87500FF" gives "#B875004D". None stays None."""
    if colour is None:
        return None
    return colour[:7] + SEE_THROUGH


def one_colour(colour: str, source: str) -> dict:
    """One colour as the three a type needs: a faint fill, a solid line and a solid point.

    Args:
        colour: The colour as #RRGGBB.
        source: Where it came from, one of the FROM_ texts.
    """
    return {
        "polygon": faint(colour),
        "line": solid(colour),
        "point": solid(colour),
        "from": {"polygon": source, "line": source, "point": source},
    }


def first_given(*candidates):
    """The first candidate that is not None."""
    for candidate in candidates:
        if candidate is not None:
            return candidate
    return None


def first_listed(candidates: list[tuple[str, str | None]]) -> tuple[str, str]:
    """The first colour in a list of (where it comes from, colour) that is not None.

    Returns:
        The colour and where it comes from. The last candidate must always have a colour.
    """
    for source, colour in candidates:
        if colour is not None:
            return colour, source
    raise ValueError("no candidate has a colour")


def drawn(rule: dict, kind: str) -> list[dict]:
    """What a rule draws of one kind, in legend order: for "Polygon", each {"Polygon": {...}}'s inside."""
    found = []
    for symbolizer in rule.get("symbolizers", []):
        if kind in symbolizer:
            found.append(symbolizer[kind])
    return found


def fill_colour(rule: dict) -> str | None:
    """The first plain fill among a rule's polygons."""
    for polygon in drawn(rule, "Polygon"):
        colour = hex_colour(polygon.get("fill"), polygon.get("fill-opacity"))
        if colour is not None:
            return colour
    return None


def hatch_colour(polygon: dict) -> str | None:
    """The colour of a polygon filled with a hatch pattern instead of a colour, made see-through."""
    pattern = polygon.get("graphic-fill")
    if not isinstance(pattern, dict):
        return None

    for mark in pattern.get("graphics", []):
        colour = first_given(hex_colour(mark.get("stroke"), 1), hex_colour(mark.get("fill"), 1))
        if colour is not None:
            return faint(colour)
    return None


def first_hatch_colour(rule: dict) -> str | None:
    """The first hatch colour among a rule's polygons."""
    for polygon in drawn(rule, "Polygon"):
        colour = hatch_colour(polygon)
        if colour is not None:
            return colour
    return None


def stroke_colour(rule: dict) -> str | None:
    """The colour of the line a rule draws on top: its last outline or line.

    Where a rule draws two lines, such as a black casing under a coloured pipeline, the last
    one is on top.
    """
    stroke = None
    for symbolizer in rule.get("symbolizers", []):
        for kind in ("Polygon", "Line"):
            if kind not in symbolizer:
                continue
            drawing = symbolizer[kind]
            colour = hex_colour(drawing.get("stroke"), drawing.get("stroke-opacity"))
            if colour is not None:
                stroke = colour
    return stroke


def mark_colour(point: dict) -> str | None:
    """The fill of a point drawn as a shape (a circle, a square). None for a point drawn with an icon."""
    for mark in point.get("graphics", []):
        colour = hex_colour(mark.get("fill"), mark.get("fill-opacity"))
        if colour is not None:
            return colour
    return None


def point_colour(rule: dict) -> str | None:
    """The first mark colour among a rule's points."""
    for point in drawn(rule, "Point"):
        colour = mark_colour(point)
        if colour is not None:
            return colour
    return None


def draws_shapes(rule: dict) -> bool:
    """Whether a rule draws a polygon, a line or a point. A rule of only text labels does not."""
    for kind in SHAPE_KINDS:
        if drawn(rule, kind):
            return True
    return False


def rule_colours(rule: dict, spare: str) -> dict | None:
    """The polygon, line and point colour of one legend rule.

    Each of the three takes the first colour in its own list that the rule gives.

    Args:
        rule: One rule from the legend.
        spare: The colour used where the rule gives none.

    Returns:
        {"polygon", "line", "point"} as #RRGGBBAA and "from", which says for each of the
        three where it came from. None for a rule that draws nothing but text labels.
    """
    if not draws_shapes(rule):
        return None

    fill = fill_colour(rule)
    stroke = stroke_colour(rule)
    polygon, polygon_from = first_listed([
        ("the rule's fill", fill),
        ("the rule's stripe colour, made faint", first_hatch_colour(rule)),
        ("the rule's outline, made faint", faint(stroke)),
        (FROM_SPARE, faint(spare)),
    ])
    line, line_from = first_listed([
        ("the rule's outline or line", stroke),
        ("the rule's fill, made solid", solid(fill)),
        (FROM_SPARE, solid(spare)),
    ])
    point, point_from = first_listed([
        ("the rule's point mark", point_colour(rule)),
        (FROM_SPARE, solid(spare)),
    ])
    return {
        "polygon": polygon,
        "line": line,
        "point": point,
        "from": {"polygon": polygon_from, "line": line_from, "point": point_from},
    }


def rules_for_geometry(rules: list[dict] | None, tag: str) -> list[dict] | None:
    """A layer's legend rules without the ones that choose another geometry.

    GeoServer's "generic" style has a rule for pictures ([isCoverage() = 'true']), one for
    polygons ([dimension(geometry()) = '2']), one for lines ('1') and one for points (no
    filter, which GeoServer reaches only when no other rule matched). For a line layer only
    the line rule is kept, with its filter taken off. A legend with no such rules comes back
    unchanged.
    """
    if rules is None:
        return None

    kept = []
    for rule in rules:
        text = rule.get("filter")
        if not text:
            kept.append(rule)
            continue
        text = text.strip()
        if COVERAGE_FILTER.match(text):
            continue
        geometry = GEOMETRY_FILTER.match(text)
        if geometry is None:
            kept.append(rule)
            continue
        if geometry.group(1) != DIMENSIONS[tag]:
            continue
        without_filter = dict(rule)
        without_filter.pop("filter")
        return [without_filter]
    return kept


def simple_condition(rule: dict) -> tuple[str, str] | None:
    """A rule's filter as (attribute, value): "[status = 'Approved']" gives ("status", "Approved").

    Returns:
        None for a rule with no filter.

    Raises:
        ValueError: For any other filter, which is not read yet.
    """
    text = rule.get("filter")
    if not text:
        return None
    match = SIMPLE_FILTER.match(text.strip())
    if match is None:
        raise ValueError(text)
    return match.group(1), match.group(2)


def can_read(rule: dict) -> bool:
    """Whether a rule's filter is one this file reads: none, or [attribute = 'value']."""
    try:
        simple_condition(rule)
    except ValueError:
        return False
    return True


def rules_that_draw(rules: list[dict]) -> list[tuple[dict, dict]]:
    """Each rule that draws shapes with its colours, as [(rule, colours)]. Text-only rules are left out.

    A rule's spare colour is picked by its place among the rules kept, so a text-only rule
    does not use one up.
    """
    kept = []
    for rule in rules:
        spare = SPARE_COLOURS[len(kept) % len(SPARE_COLOURS)]
        colours = rule_colours(rule, spare)
        if colours is not None:
            kept.append((rule, colours))
    return kept


def rules_reached(drawing: list[tuple[dict, dict]]) -> list[tuple[dict, dict]]:
    """The rules up to and including the first with no filter. That one matches every shape, so the rest never apply."""
    reached = []
    for rule, colours in drawing:
        reached.append((rule, colours))
        if not rule.get("filter"):
            break
    return reached


def type_name(rule: dict, layer_title: str, is_first: bool) -> str:
    """What a rule's type is called: its title, else its name, else the layer's title.

    A first rule with no filter is the whole layer, and its title is often just the machine
    name ("pcablesrijks"), so it takes the layer's title instead.
    """
    if is_first and not rule.get("filter"):
        return layer_title
    return first_given(rule.get("title") or None, rule.get("name") or None, layer_title)


def whole_layer(title: str, colours: dict) -> list[dict]:
    """One planned type that every shape gets."""
    return [{"title": title, "condition": None, "colours": colours}]


def plan_types(title: str, rules: list[dict] | None, tag: str) -> tuple[list[dict], str]:
    """Turn a layer's legend rules into the types its shapes will get.

    Args:
        title: The layer's name, used for a single-colour type.
        rules: The legend's rules, or None when the legend did not load.
        tag: The layer's geometry: "Polygon", "Line" or "Point".

    Returns:
        The planned types, [{"title", "condition": (attribute, value) or None, "colours"}],
        and which of the COLOURS_ texts describes how they were made.
    """
    if rules is None:
        return whole_layer(title, one_colour(OTHER_COLOUR, FROM_NO_LEGEND)), COLOURS_NO_LEGEND

    drawing = rules_that_draw(rules_for_geometry(rules, tag))
    if not drawing:
        return whole_layer(title, one_colour(OTHER_COLOUR, FROM_NO_LEGEND)), COLOURS_LEGEND_EMPTY

    reached = rules_reached(drawing)
    for rule, colours in reached:
        if not can_read(rule):
            first_colours = drawing[0][1]
            return whole_layer(title, first_colours), COLOURS_COMPLEX

    planned = []
    for rule, colours in reached:
        is_first = not planned
        planned.append({
            "title": type_name(rule, title, is_first),
            "condition": simple_condition(rule),
            "colours": colours,
        })
    return planned, COLOURS_FROM_LEGEND


def type_for(properties: dict, planned: list[dict]) -> int:
    """The number of the type a shape gets: the first planned type its attributes match.

    A shape that matches none gets a grey type named "Other", which is added to the planned
    types the first time it is needed. It has no condition, so every later shape that
    matches nothing lands on it too.
    """
    for index, planned_type in enumerate(planned):
        condition = planned_type["condition"]
        if condition is None:
            return index
        attribute, value = condition
        if attribute in properties and str(properties[attribute]) == value:
            return index

    other = one_colour(OTHER_COLOUR, FROM_NO_RULE)
    planned.append({"title": OTHER_NAME, "condition": None, "colours": other})
    return len(planned) - 1


def type_entry(index: int, title: str, colours: dict) -> dict:
    """One entry of a layer's "types", with the fields and defaults the Config Tool writes."""
    return {
        "name": title,
        "value": index,
        "polygonColor": colours["polygon"],
        "polygonPatternName": "0",
        "lineColor": colours["line"],
        "lineWidth": 1.0,
        "lineIcon": "",
        "linePatternType": "Solid",
        "pointColor": colours["point"],
        "pointSize": 1.0,
        "pointSpriteName": "None",
        "description": title,
    }


def type_entries(planned: list[dict]) -> list[dict]:
    """The layer's "types" list, one entry per planned type, numbered in order."""
    entries = []
    for index, planned_type in enumerate(planned):
        entries.append(type_entry(index, planned_type["title"], planned_type["colours"]))
    return entries


def source_note(title: str, colours: dict) -> dict:
    """Where one type's three colours came from: {"type", "polygon", "line", "point"}."""
    sources = colours["from"]
    return {"type": title, "polygon": sources["polygon"], "line": sources["line"], "point": sources["point"]}


def colour_sources(planned: list[dict]) -> list[dict]:
    """Where each planned type's colours came from, in the order of the layer's "types"."""
    notes = []
    for planned_type in planned:
        notes.append(source_note(planned_type["title"], planned_type["colours"]))
    return notes
