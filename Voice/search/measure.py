"""Answer a question about one or two online layers, in the map's region, in one sentence.

Informative only: nothing is drawn or changed, and nothing is kept. The shapes are downloaded
fresh (WFS, EPSG:3035, so every number is in metres), cut to the region, and measured with
Shapely 2.

    op         layers   answers
    area       a        how much area a's shapes cover, overlaps counted once (km²)
    length     a        how long a's lines are (km)
    count      a        how many of a's shapes lie in the region
    overlap    a, b     how much of a's area lies inside b's (km² and share of a)
    inside     a, b     which of a's shapes touch b's
    distance   a, b     how close a and b come, and which two shapes (m)
    compare    a, b     two sources of the same subject, shape by shape: what is in both, what only in each

fields, stats and pairs, which answer about a layer's data, are in dataprocess.py.

    await measure_layers("overlap", windfarms, natura, region, by_name)
    -> {"op": "overlap", "value": 55.62, "unit": "km²",
        "line": "55.62 km² of Wind Farms (Polygons) (EMODnet) lies inside Natura 2000 (EMODnet): ...",
        "details": ["Princess Elisabeth Zone", ...], ...}
"""

import time

import httpx
import shapely
from shapely.geometry import box, shape

import fetch
import geoserver
from refused import Refused

OPS = ("area", "length", "count", "overlap", "inside", "distance", "against", "compare")
NEEDS_B = ("overlap", "inside", "distance", "compare")
# The attributes tried, in order, for a shape's name on the panel.
NAME_KEYS = ("name", "NAME", "Name", "site_name", "SITENAME", "SITE_NAME", "sitename", "title", "TITLE",
             "nom", "NOM", "naam")
# The most shape names listed in one answer.
MAX_NAMED = 5
# Slivers smaller than this, left where two layers' outlines nearly match, are not an overlap.
MIN_OVERLAP_KM2 = 0.01
# Two sources' shapes are the same feature when at least this share of one lies in the other.
MATCH_SHARE = 0.5
# Lines and points this close to the other source's shapes count as lying in them.
MATCH_DISTANCE_M = 100
KIND_WORDS = {2: "areas", 1: "lines", 0: "points"}

SERVER_WORDS = {"emodnet": "EMODnet", "geoserver": "team GeoServer"}


class Shape:
    """One feature of a layer, cut to the region: its geometry, the name it has, if any, and its attributes."""

    def __init__(self, geometry, name: str, properties: dict | None = None, full=None):
        self.geometry = geometry
        self.name = name
        # The shape as the server sent it, before the cut; the same as geometry when it lies wholly inside.
        self.full = geometry
        if full is not None:
            self.full = full
        self.properties = {}
        if properties is not None:
            self.properties = properties


# What data puts in a name field when a shape has no name; these count as no name, so answers never list "n/a".
NO_NAME_WORDS = ("n/a", "na", "none", "null", "unknown", "-", "?")


def name_of(properties: dict | None) -> str:
    if not isinstance(properties, dict):
        return ""
    for key in NAME_KEYS:
        value = properties.get(key)
        if not isinstance(value, str):
            continue
        name = value.strip()
        if name and name.lower() not in NO_NAME_WORDS:
            return name
    return ""


def shapes_in_region(collection: dict, region: list[float]) -> list[Shape]:
    """The features of a GeoJSON collection, made valid and cut to the region; empty ones dropped."""
    region_box = box(region[0], region[1], region[2], region[3])
    shapes = []
    features = collection.get("features")
    if not isinstance(features, list):
        return shapes
    for feature in features:
        if not isinstance(feature, dict) or not feature.get("geometry"):
            continue
        try:
            geometry = shapely.make_valid(shape(feature["geometry"]))
        except (ValueError, TypeError, AttributeError, shapely.errors.GEOSException):
            continue
        cut = geometry.intersection(region_box)
        if cut.is_empty:
            continue
        properties = feature.get("properties")
        if not isinstance(properties, dict):
            properties = {}
        shapes.append(Shape(cut, name_of(properties), properties, geometry))
    return shapes


def past_edge(shapes: list[Shape]) -> list[Shape]:
    """The shapes the map's edge cut: their whole shape is bigger than the part on the map."""
    cut_ones = []
    for one in shapes:
        if not one.full.equals(one.geometry):
            cut_ones.append(one)
    return cut_ones


def full_parts(shapes: list[Shape], dimension: int):
    """Like parts_of, but on the whole shapes as the server sent them, not cut to the map."""
    whole_shapes = []
    for one in shapes:
        whole_shapes.append(Shape(one.full, one.name, one.properties))
    return parts_of(whole_shapes, dimension)


def edge_clause(shapes: list[Shape], dimension: int) -> tuple[str, str]:
    """For an area or length answer: what the shapes the edge cut measure whole, as a clause and a working line.

    Both are "" when the edge cut nothing.
    """
    cut_ones = past_edge(shapes)
    if not cut_ones:
        return "", ""
    merged = full_parts(shapes, dimension)
    if merged is None:
        return "", ""
    if dimension == 2:
        value = format(km2(merged.area), ",.2f") + " km²"
    else:
        value = format(round(merged.length / 1000, 1), ",.1f") + " km"
    verb = " reach"
    if len(cut_ones) == 1:
        verb = " reaches"
    clause = (" " + shapes_words(len(cut_ones)) + names_text(named(cut_ones), len(cut_ones))
              + verb + " past the map's edge; measured whole, it is " + value + ".")
    working = "\nwhole = the same, on the shapes as the server sent them, not cut to the map's area = " + value
    return clause, working


def parts_of(shapes: list[Shape], dimension: int):
    """All parts of this dimension (2 areas, 1 lines, 0 points) merged into one geometry, or None."""
    parts = []
    for one in shapes:
        for part in shapely.get_parts(one.geometry):
            if shapely.get_dimensions(part) == dimension:
                parts.append(part)
    if not parts:
        return None
    return shapely.union_all(parts)


def whole(shapes: list[Shape]):
    """Every shape merged into one geometry."""
    geometries = []
    for one in shapes:
        geometries.append(one.geometry)
    return shapely.union_all(geometries)


def named(shapes: list[Shape]) -> list[str]:
    """The distinct names of these shapes, in order, at most MAX_NAMED."""
    names = []
    for one in shapes:
        if one.name and one.name not in names:
            names.append(one.name)
    return names[:MAX_NAMED]


def names_text(names: list[str], total: int) -> str:
    """ ": A, B and 3 more", or "" when none are named."""
    if not names:
        return ""
    text = ": " + ", ".join(names)
    if total > len(names):
        text = text + " and " + str(total - len(names)) + " more"
    return text


def km2(value_m2: float) -> float:
    return round(value_m2 / 1_000_000, 2)


def answer(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    """Measure the shapes and say it in one sentence. a_title and b_title name each layer with its server.

    Raises:
        Refused: 422 when the layers have nothing to measure for this question (no areas for an
            area question, nothing of a layer in the region).
    """
    if not a_shapes:
        raise Refused(422, "Nothing of " + a_title + " lies on the map's area.")
    if op in NEEDS_B and not b_shapes:
        raise Refused(422, "Nothing of " + b_title + " lies on the map's area.")

    if op == "count":
        return {"value": len(a_shapes), "unit": "shapes", "details": named(a_shapes),
                "line": str(len(a_shapes)) + " shapes of " + a_title + " lie on the map's area"
                + names_text(named(a_shapes), len(a_shapes)) + ".",
                "working": "n = shapes of " + a_title + " with any part on the map's area = " + str(len(a_shapes))}

    if op == "area":
        areas = parts_of(a_shapes, 2)
        if areas is None:
            raise Refused(422, a_title + " has no areas, only lines or points, so it has no area to measure.")
        value = km2(areas.area)
        clause, edge_working = edge_clause(a_shapes, 2)
        return {"value": value, "unit": "km²", "details": [],
                "line": a_title + " covers " + format(value, ",.2f") + " km² of the map's area, "
                + "counting overlapping shapes once." + clause,
                "working": "A = area of all " + str(len(a_shapes)) + " shapes melted into one, cut to the map's area"
                + " (overlaps counted once) = " + format(value, ",.2f") + " km²" + edge_working}

    if op == "length":
        lines = parts_of(a_shapes, 1)
        if lines is None:
            raise Refused(422, a_title + " has no lines, so it has no length to measure.")
        value = round(lines.length / 1000, 1)
        clause, edge_working = edge_clause(a_shapes, 1)
        return {"value": value, "unit": "km", "details": [],
                "line": a_title + " runs " + format(value, ",.1f") + " km on the map's area." + clause,
                "working": "L = length of all lines melted into one, cut to the map's area = " + format(value, ",.1f") + " km"
                + edge_working}

    if op == "overlap":
        a_areas = parts_of(a_shapes, 2)
        b_areas = parts_of(b_shapes, 2)
        a_lines = parts_of(a_shapes, 1)
        if a_areas is None and a_lines is not None and b_areas is not None:
            return lines_inside(a_title, a_shapes, a_lines, b_title, b_areas)
        if a_areas is None or b_areas is None:
            raise Refused(422, "An overlap needs areas on both sides, and " + a_title + " or " + b_title
                          + " has only lines or points. Ask which of its shapes lie inside instead.")
        shared = km2(a_areas.intersection(b_areas).area)
        if shared < MIN_OVERLAP_KM2:
            return {"value": 0.0, "unit": "km²", "details": [],
                    "line": "None of " + a_title + " lies inside " + b_title + " on the map's area."}
        a_km2 = km2(a_areas.area)
        share = round(100 * shared / a_km2, 1)
        touching = []
        for one in a_shapes:
            if one.geometry.intersection(b_areas).area / 1_000_000 >= MIN_OVERLAP_KM2:
                touching.append(one)
        working = ("S = area where " + a_title + " and " + b_title + " both lie = " + format(shared, ",.2f") + " km²\n"
                   + "A = area of " + a_title + " on the map = " + format(a_km2, ",.2f") + " km²\n"
                   + "share = S ÷ A × 100 = " + format(shared, ",.2f") + " ÷ " + format(a_km2, ",.2f") + " × 100 = "
                   + format(share, ".1f") + "%")
        return {"value": shared, "unit": "km²", "details": named(touching),
                "line": format(shared, ",.2f") + " km² of " + a_title + " lies inside " + b_title + " ("
                + format(share, ".1f") + "% of its area on the map), in " + shapes_words(len(touching))
                + names_text(named(touching), len(touching)) + ".",
                "working": working}

    if op == "inside":
        b_all = whole(b_shapes)
        touching = []
        for one in a_shapes:
            if one.geometry.intersects(b_all):
                touching.append(one)
        return {"value": len(touching), "unit": "shapes", "details": named(touching),
                "line": str(len(touching)) + " of the " + str(len(a_shapes)) + " shapes of " + a_title
                + " on the map's area touch " + b_title + names_text(named(touching), len(touching)) + ".",
                "working": "n = shapes of " + a_title + " on the map = " + str(len(a_shapes)) + "\n"
                + "t = those that touch or overlap any shape of " + b_title + " (a shared border counts) = "
                + str(len(touching))}

    if op == "distance":
        if a_title == b_title:
            return distance_within(a_title, a_shapes)
        b_all = whole(b_shapes)
        nearest_a = a_shapes[0]
        nearest_m = nearest_a.geometry.distance(b_all)
        for one in a_shapes[1:]:
            metres = one.geometry.distance(b_all)
            if metres < nearest_m:
                nearest_a = one
                nearest_m = metres
        nearest_b = b_shapes[0]
        for one in b_shapes[1:]:
            if one.geometry.distance(nearest_a.geometry) < nearest_b.geometry.distance(nearest_a.geometry):
                nearest_b = one
        pair = names_of_pair(nearest_a, nearest_b)
        working = ("d = the shortest straight gap between any shape of " + a_title + " and any shape of " + b_title
                   + ", edge to edge = " + format(round(nearest_m), ",") + " m")
        if nearest_m == 0:
            return {"value": 0, "unit": "m", "details": pair,
                    "line": a_title + " and " + b_title + " touch or overlap on the map's area" + pair_text(pair) + ".",
                    "working": working}
        value = round(nearest_m)
        return {"value": value, "unit": "m", "details": pair,
                "line": "The closest " + a_title + " comes to " + b_title + " is " + distance_words(value)
                + pair_text(pair) + ".", "working": working}

    if op == "compare":
        return answer_compare(a_title, a_shapes, b_title, b_shapes)

    raise Refused(400, "Unknown question " + repr(op) + "; ask one of " + ", ".join(OPS) + ".")


def kind_of(shapes: list[Shape]) -> int:
    """2 when any shape is an area, else 1 for lines, else 0 for points."""
    highest = 0
    for one in shapes:
        dimension = shapely.get_dimensions(one.geometry)
        if dimension > highest:
            highest = dimension
    return highest


def same_kind(what: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> None:
    """Refuse to compare or combine a layer of areas with one of lines or points.

    Raises:
        Refused: 422, naming what each layer holds.
    """
    a_kind = kind_of(a_shapes)
    b_kind = kind_of(b_shapes)
    if a_kind != b_kind:
        raise Refused(422, a_title + " holds " + KIND_WORDS[a_kind] + " and " + b_title + " holds "
                      + KIND_WORDS[b_kind] + ", so they are not two versions of the same layer to " + what + ".")


def same_feature(one: Shape, other: Shape) -> bool:
    """Whether two shapes from different sources are the same feature.

    The smaller of the two must lie at least MATCH_SHARE inside the larger (areas), run that share within
    MATCH_DISTANCE_M of it (lines), or be within MATCH_DISTANCE_M of it (points). So a farm drawn whole in one
    source and as 3 parcels in the other matches each parcel.
    """
    dimension = shapely.get_dimensions(one.geometry)
    if dimension == 0:
        return one.geometry.distance(other.geometry) <= MATCH_DISTANCE_M
    smaller = one.geometry
    larger = other.geometry
    if dimension == 1:
        if other.geometry.length < one.geometry.length:
            smaller = other.geometry
            larger = one.geometry
        if smaller.length == 0:
            return False
        share = smaller.intersection(larger.buffer(MATCH_DISTANCE_M)).length / smaller.length
        return share >= MATCH_SHARE
    if other.geometry.area < one.geometry.area:
        smaller = other.geometry
        larger = one.geometry
    if smaller.area == 0:
        return False
    share = smaller.intersection(larger).area / smaller.area
    return share >= MATCH_SHARE


def match_pairs(a_shapes: list[Shape], b_shapes: list[Shape]) -> list[tuple[int, int]]:
    """Every (a index, b index) pair of shapes that are the same feature, in a's order."""
    geometries = []
    for one in b_shapes:
        geometries.append(one.geometry)
    tree = shapely.STRtree(geometries)
    pairs = []
    for a_index, one in enumerate(a_shapes):
        for b_index in tree.query(one.geometry.buffer(MATCH_DISTANCE_M)):
            if same_feature(one, b_shapes[b_index]):
                pairs.append((a_index, int(b_index)))
    return pairs


def split_by_match(a_shapes: list[Shape], b_shapes: list[Shape]) -> tuple[list, list, list, list]:
    """a's shapes that are also in b, a's only in a, b's also in a, and b's only in b, each in its own order."""
    a_matched = set()
    b_matched = set()
    for a_index, b_index in match_pairs(a_shapes, b_shapes):
        a_matched.add(a_index)
        b_matched.add(b_index)
    a_both = []
    a_only = []
    for index, one in enumerate(a_shapes):
        if index in a_matched:
            a_both.append(one)
        else:
            a_only.append(one)
    b_both = []
    b_only = []
    for index, one in enumerate(b_shapes):
        if index in b_matched:
            b_both.append(one)
        else:
            b_only.append(one)
    return a_both, a_only, b_both, b_only


def root_of(parent: dict, node: tuple) -> tuple:
    """The node that stands for node's whole group, following parent links."""
    while parent[node] != node:
        node = parent[node]
    return node


def match_groups(a_shapes: list[Shape], b_shapes: list[Shape]) -> list[tuple[list[Shape], list[Shape]]]:
    """Both sources' shapes sorted into features: one (a's shapes, b's shapes) pair per feature.

    Shapes that match join one group, also through each other: a farm in a, its 3 parcels in b. A shape that
    matches nothing is a group of its own, with the other side empty. Groups come in a's order, then b's.
    """
    parent = {}
    for index in range(len(a_shapes)):
        parent[("a", index)] = ("a", index)
    for index in range(len(b_shapes)):
        parent[("b", index)] = ("b", index)
    for a_index, b_index in match_pairs(a_shapes, b_shapes):
        parent[root_of(parent, ("b", b_index))] = root_of(parent, ("a", a_index))

    groups = {}
    for index, one in enumerate(a_shapes):
        root = root_of(parent, ("a", index))
        if root not in groups:
            groups[root] = ([], [])
        groups[root][0].append(one)
    for index, one in enumerate(b_shapes):
        root = root_of(parent, ("b", index))
        if root not in groups:
            groups[root] = ([], [])
        groups[root][1].append(one)
    return list(groups.values())


def shapes_words(count: int) -> str:
    """"1 shape", "3 shapes"."""
    if count == 1:
        return "1 shape"
    return str(count) + " shapes"


def answer_compare(a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    """Compare two sources of the same subject shape by shape: how many of each are in the other, which are
    only in one, and how big each is.

    Raises:
        Refused: 422 when one holds areas and the other lines or points.
    """
    same_kind("compare", a_title, a_shapes, b_title, b_shapes)
    a_both, a_only, b_both, b_only = split_by_match(a_shapes, b_shapes)

    line = (a_title + " has " + shapes_words(len(a_shapes)) + " on the map's area and " + b_title + " has "
            + str(len(b_shapes)) + ": " + str(len(a_both)) + " of the first and " + str(len(b_both))
            + " of the second match a shape in the other.")
    if a_only:
        listed = names_text(named(a_only), len(a_only))
        line = line + " Only in " + a_title + ": " + shapes_words(len(a_only)) + listed + "."
    if b_only:
        listed = names_text(named(b_only), len(b_only))
        line = line + " Only in " + b_title + ": " + shapes_words(len(b_only)) + listed + "."

    kind = kind_of(a_shapes)
    if kind == 2:
        a_areas = parts_of(a_shapes, 2)
        b_areas = parts_of(b_shapes, 2)
        shared = km2(a_areas.intersection(b_areas).area)
        line = (line + " Areas: " + format(km2(a_areas.area), ",.2f") + " km² and " + format(km2(b_areas.area), ",.2f")
                + " km², " + format(shared, ",.2f") + " km² in both.")
    if kind == 1:
        a_km = round(parts_of(a_shapes, 1).length / 1000, 1)
        b_km = round(parts_of(b_shapes, 1).length / 1000, 1)
        line = line + " Lengths: " + format(a_km, ",.1f") + " km and " + format(b_km, ",.1f") + " km."

    details = named(a_only) + named(b_only)
    return {"value": len(a_both), "unit": "shapes", "details": details, "line": line}


def lines_inside(a_title: str, a_shapes: list[Shape], a_lines, b_title: str, b_areas) -> dict:
    """How much of a line layer runs inside an area layer: km, share of its length, and which lines."""
    inside_km = round(a_lines.intersection(b_areas).length / 1000, 1)
    if inside_km == 0:
        return {"value": 0.0, "unit": "km", "details": [],
                "line": "None of " + a_title + " runs inside " + b_title + " on the map's area."}
    share = round(100 * inside_km / round(a_lines.length / 1000, 1), 1)
    crossing = []
    for one in a_shapes:
        if one.geometry.intersection(b_areas).length > 0:
            crossing.append(one)
    return {"value": inside_km, "unit": "km", "details": named(crossing),
            "line": format(inside_km, ",.1f") + " km of " + a_title + " runs inside " + b_title + " ("
            + format(share, ".1f") + "% of its length on the map), in " + str(len(crossing)) + " lines"
            + names_text(named(crossing), len(crossing)) + "."}


def answer_against(a_title: str, a_shapes: list[Shape], others: list[tuple[str, list[Shape]]]) -> dict:
    """Compare one layer with each of several: shared area where both have areas, else the shapes
    that touch, else how close they come. One sentence for all of them.

    Raises:
        Refused: 422 when nothing of the first layer lies on the map's area.
    """
    if not a_shapes:
        raise Refused(422, "Nothing of " + a_title + " lies on the map's area.")
    a_areas = parts_of(a_shapes, 2)
    parts = []
    touched = []
    for title, shapes in others:
        if not shapes:
            parts.append(title + ": nothing of it on the map")
            continue
        b_all = whole(shapes)
        b_areas = parts_of(shapes, 2)
        if a_areas is not None and b_areas is not None:
            shared = km2(a_areas.intersection(b_areas).area)
            if shared >= MIN_OVERLAP_KM2:
                parts.append(title + ": " + format(shared, ",.2f") + " km² shared")
                touched.append(title)
                continue
        a_lines = parts_of(a_shapes, 1)
        if a_areas is None and a_lines is not None and b_areas is not None:
            inside_km = round(a_lines.intersection(b_areas).length / 1000, 1)
            if inside_km > 0:
                parts.append(title + ": " + format(inside_km, ",.1f") + " km runs inside it")
                touched.append(title)
                continue
        touching = []
        for one in a_shapes:
            if one.geometry.intersects(b_all):
                touching.append(one)
        if touching:
            parts.append(title + ": touched by " + shapes_words(len(touching)) + names_text(named(touching), len(touching)))
            touched.append(title)
            continue
        parts.append(title + ": no contact, closest " + distance_words(round(whole(a_shapes).distance(b_all))))
    return {"value": len(touched), "unit": "layers", "details": touched,
            "line": a_title + " against the other layers. " + "; ".join(parts) + "."}


def names_of_pair(a: Shape, b: Shape) -> list[str]:
    pair = []
    if a.name:
        pair.append(a.name)
    if b.name:
        pair.append(b.name)
    return pair


def pair_text(pair: list[str]) -> str:
    if len(pair) == 2:
        return ", between " + pair[0] + " and " + pair[1]
    if len(pair) == 1:
        return ", at " + pair[0]
    return ""


def distance_within(title: str, shapes: list[Shape]) -> dict:
    """How far apart the shapes of one layer are: the average gap over every pair, and the closest pair.

    Raises:
        Refused: 422 when the layer has only one shape on the map's area, so there is no pair.
    """
    if len(shapes) < 2:
        raise Refused(422, "Only 1 shape of " + title + " lies on the map's area, so there is no distance between its shapes.")
    total_m = 0.0
    pairs = 0
    closest_m = None
    closest = (shapes[0], shapes[1])
    for first_index in range(len(shapes)):
        for second_index in range(first_index + 1, len(shapes)):
            first = shapes[first_index]
            second = shapes[second_index]
            metres = first.geometry.distance(second.geometry)
            total_m = total_m + metres
            pairs = pairs + 1
            if closest_m is None or metres < closest_m:
                closest_m = metres
                closest = (first, second)
    average = round(total_m / pairs)
    nearest = round(closest_m)
    pair = names_of_pair(closest[0], closest[1])
    working = ("p = pairs of shapes of " + title + " on the map = " + str(pairs) + "\n"
               + "average = sum of the straight gaps of every pair, edge to edge, ÷ p = "
               + format(round(total_m), ",") + " ÷ " + str(pairs) + " = " + format(average, ",") + " m\n"
               + "closest = the smallest of those gaps = " + format(nearest, ",") + " m")
    line = ("The " + str(len(shapes)) + " shapes of " + title + " are on average " + distance_words(average)
            + " apart, edge to edge; the closest two are " + distance_words(nearest) + " apart" + pair_text(pair) + ".")
    return {"value": average, "unit": "m", "details": pair, "line": line, "working": working}


def distance_words(metres: int) -> str:
    """"968 m" below a kilometre, "12.4 km" above."""
    if metres < 1000:
        return str(metres) + " m"
    return format(metres / 1000, ",.1f") + " km"


# The longest description an answer carries; a longer one is cut at the last sentence end before it.
MAX_DESCRIPTION_CHARS = 1500


def describe(layer: dict) -> dict:
    """What the layer's own server writes about it (its abstract). Nothing is downloaded."""
    title = title_of(layer)
    text = layer.get("abstract", "")
    if not text:
        line = title + " has no description on its server."
    else:
        line = title + ", as its server describes it: " + shortened(text)
    return {"op": "describe", "value": None, "unit": "", "details": [], "line": line, "took_ms": 0}


def shortened(text: str) -> str:
    """The text, or its start up to the last full sentence within MAX_DESCRIPTION_CHARS."""
    if len(text) <= MAX_DESCRIPTION_CHARS:
        return text
    start = text[:MAX_DESCRIPTION_CHARS]
    end = start.rfind(". ")
    if end < 0:
        return start + " …"
    return start[:end + 1] + " …"


def title_of(layer: dict) -> str:
    # A table layer's name already is its map name; the answer says separately that the table's data was used.
    # A made layer's name ends in " (computed)"; left in, a layer made from it would say "(computed)" twice.
    if layer["source"] == "table":
        return layer["spoken"].replace(" (computed)", "")
    return layer["spoken"] + " (" + SERVER_WORDS[layer["source"]] + ")"


async def collection_of(layer: dict, region: list[float]) -> dict:
    """Download one layer's shapes in the region as GeoJSON, from EMODnet or the team GeoServer.

    Raises:
        Refused: For a picture or a group (measure one of its members), a missing GeoServer
            login, or the server failing.
    """
    title = title_of(layer)
    if layer["source"] == "table":
        return layer["geojson"]
    if layer["source"] == "emodnet":
        kind = layer.get("kind", "unknown")
        if kind != "shapes":
            raise Refused(422, title + " is a " + kind + ", not one layer of shapes, so it cannot be measured.")
        async with httpx.AsyncClient(timeout=fetch.TIMEOUT, follow_redirects=True) as client:
            return await fetch.get_shapes(client, layer, title, region)

    auth = geoserver.login()
    if auth is None:
        raise Refused(503, geoserver.NO_LOGIN)
    async with geoserver.make_client(auth) as client:
        descriptions = await geoserver.describe(client, layer, title)
        kind = geoserver.kind_of(descriptions)
        if kind != "shapes":
            raise Refused(422, title + " is a " + kind + ", not one layer of shapes, so it cannot be measured.")
        type_name = geoserver.type_name_of(descriptions[0], layer["name"])
        return await fetch.get_shapes(client, geoserver.shape_layer(layer["name"], type_name), title, region)


def left_out_words(not_online: list[str]) -> str:
    """ "Not compared, because they are not online layers: A, B." """
    return "Not compared, because they are not online layers: " + ", ".join(not_online) + "."


async def measure_layers(op: str, layer_a: dict, layer_b: dict | None, region: list[float],
                         others: list[dict] | None = None, not_online: list[str] | None = None) -> dict:
    """Download the layers, measure, and answer: {"op", "value", "unit", "line", "details", "took_ms"}.

    "against" compares layer_a with each layer in others; not_online names the map's layers that are not
    online layers, which the answer lists as left out.

    Raises:
        Refused: For an unknown question, a missing second layer, or any reason above.
    """
    started = time.perf_counter()
    if not_online is None:
        not_online = []
    if op not in OPS:
        raise Refused(400, "Unknown question " + repr(op) + "; ask one of " + ", ".join(OPS) + ".")
    if op in NEEDS_B and layer_b is None:
        raise Refused(400, "The question " + op + " needs two layers.")
    if op == "against" and not others:
        message = "The question against needs other online layers on the map to compare with."
        if not_online:
            message = message + " " + left_out_words(not_online)
        raise Refused(422, message)

    a_shapes = shapes_in_region(await collection_of(layer_a, region), region)
    if op == "against":
        compared = []
        for other in others:
            try:
                other_shapes = shapes_in_region(await collection_of(other, region), region)
            except Refused:
                other_shapes = []
            compared.append((title_of(other), other_shapes))
        result = answer_against(title_of(layer_a), a_shapes, compared)
        if not_online:
            result["line"] = result["line"] + " " + left_out_words(not_online)
        result["op"] = op
        result["took_ms"] = round((time.perf_counter() - started) * 1000)
        return result
    b_title = ""
    b_shapes = []
    if op in NEEDS_B:
        b_title = title_of(layer_b)
        b_shapes = shapes_in_region(await collection_of(layer_b, region), region)

    result = answer(op, title_of(layer_a), a_shapes, b_title, b_shapes)
    result["op"] = op
    result["took_ms"] = round((time.perf_counter() - started) * 1000)
    return result
