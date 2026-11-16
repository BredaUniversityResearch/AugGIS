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

OPS = ("area", "length", "count", "overlap", "inside", "distance", "against")
NEEDS_B = ("overlap", "inside", "distance")
# The attributes tried, in order, for a shape's name on the panel.
NAME_KEYS = ("name", "NAME", "Name", "site_name", "SITENAME", "SITE_NAME", "sitename", "title", "TITLE",
             "nom", "NOM", "naam")
# The most shape names listed in one answer.
MAX_NAMED = 5
# Slivers smaller than this, left where two layers' outlines nearly match, are not an overlap.
MIN_OVERLAP_KM2 = 0.01

SERVER_WORDS = {"emodnet": "EMODnet", "geoserver": "team GeoServer"}


class Shape:
    """One feature of a layer, cut to the region: its geometry and the name it has, if any."""

    def __init__(self, geometry, name: str):
        self.geometry = geometry
        self.name = name


def name_of(properties: dict | None) -> str:
    if not isinstance(properties, dict):
        return ""
    for key in NAME_KEYS:
        value = properties.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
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
        shapes.append(Shape(cut, name_of(feature.get("properties"))))
    return shapes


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
                + names_text(named(a_shapes), len(a_shapes)) + "."}

    if op == "area":
        areas = parts_of(a_shapes, 2)
        if areas is None:
            raise Refused(422, a_title + " has no areas, only lines or points, so it has no area to measure.")
        value = km2(areas.area)
        return {"value": value, "unit": "km²", "details": [],
                "line": a_title + " covers " + format(value, ",.2f") + " km² of the map's area, "
                + "counting overlapping shapes once."}

    if op == "length":
        lines = parts_of(a_shapes, 1)
        if lines is None:
            raise Refused(422, a_title + " has no lines, so it has no length to measure.")
        value = round(lines.length / 1000, 1)
        return {"value": value, "unit": "km", "details": [],
                "line": a_title + " runs " + format(value, ",.1f") + " km on the map's area."}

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
        share = round(100 * shared / km2(a_areas.area), 1)
        touching = []
        for one in a_shapes:
            if one.geometry.intersection(b_areas).area / 1_000_000 >= MIN_OVERLAP_KM2:
                touching.append(one)
        return {"value": shared, "unit": "km²", "details": named(touching),
                "line": format(shared, ",.2f") + " km² of " + a_title + " lies inside " + b_title + " ("
                + format(share, ".1f") + "% of its area on the map), in " + str(len(touching)) + " shapes"
                + names_text(named(touching), len(touching)) + "."}

    if op == "inside":
        b_all = whole(b_shapes)
        touching = []
        for one in a_shapes:
            if one.geometry.intersects(b_all):
                touching.append(one)
        return {"value": len(touching), "unit": "shapes", "details": named(touching),
                "line": str(len(touching)) + " of the " + str(len(a_shapes)) + " shapes of " + a_title
                + " on the map's area touch " + b_title + names_text(named(touching), len(touching)) + "."}

    if op == "distance":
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
        if nearest_m == 0:
            return {"value": 0, "unit": "m", "details": pair,
                    "line": a_title + " and " + b_title + " touch or overlap on the map's area" + pair_text(pair) + "."}
        value = round(nearest_m)
        return {"value": value, "unit": "m", "details": pair,
                "line": "The closest " + a_title + " comes to " + b_title + " is " + distance_words(value)
                + pair_text(pair) + "."}

    raise Refused(400, "Unknown question " + repr(op) + "; ask one of " + ", ".join(OPS) + ".")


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
            parts.append(title + ": " + str(len(touching)) + " shapes touch it" + names_text(named(touching), len(touching)))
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


def distance_words(metres: int) -> str:
    """"968 m" below a kilometre, "12.4 km" above."""
    if metres < 1000:
        return str(metres) + " m"
    return format(metres / 1000, ",.1f") + " km"


def title_of(layer: dict) -> str:
    return layer["spoken"] + " (" + SERVER_WORDS[layer["source"]] + ")"


async def collection_of(layer: dict, region: list[float]) -> dict:
    """Download one layer's shapes in the region as GeoJSON, from EMODnet or the team GeoServer.

    Raises:
        Refused: For a picture or a group (measure one of its members), a missing GeoServer
            login, or the server failing.
    """
    title = title_of(layer)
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


async def measure_layers(op: str, layer_a: dict, layer_b: dict | None, region: list[float],
                         others: list[dict] | None = None) -> dict:
    """Download the layers, measure, and answer: {"op", "value", "unit", "line", "details", "took_ms"}.

    "against" compares layer_a with each layer in others.

    Raises:
        Refused: For an unknown question, a missing second layer, or any reason above.
    """
    started = time.perf_counter()
    if op not in OPS:
        raise Refused(400, "Unknown question " + repr(op) + "; ask one of " + ", ".join(OPS) + ".")
    if op in NEEDS_B and layer_b is None:
        raise Refused(400, "The question " + op + " needs two layers.")
    if op == "against" and not others:
        raise Refused(400, "The question against needs the other layers to compare with.")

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
