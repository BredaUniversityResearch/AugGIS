"""Turn downloaded shapes and their legend into one AugGIS vector layer entry.

The shapes come from a layer's WFS (fetch.get_shapes) as GeoJSON in EPSG:3035, the projection
an AugGIS config uses, so the coordinates are copied without converting them. The types and
their colours come from the legend, through colours.py. The entry is the vector layer shape
of config.json:

    {"name", "short", "tags": ["Polygon"], "types": [...],
     "data": [{"points": [[x, y], ...], "gaps": [[[x, y], ...]], "types": [0], "metadata": {...}}]}

An AugGIS object is one polygon, one line or one point, so a MultiPolygon of 2 polygons
becomes 2 objects. An AugGIS layer holds one geometry, so a layer that mixes them gets the
one most of its shapes have, and the answer names what was left out.

AugGIS cuts polygons and lines to the region itself, so they are kept whole. It does not cut
points, so a point outside the region is left out here.

Nothing here asks a server. A layer group's members are merged by group.py, which uses the
pieces here.
"""

import json

import colours
from refused import Refused

GEOMETRY_TAGS = {
    "Polygon": "Polygon",
    "MultiPolygon": "Polygon",
    "LineString": "Line",
    "MultiLineString": "Line",
    "Point": "Point",
    "MultiPoint": "Point",
}

# Asked in this order when two geometries have as many shapes or objects: the first one wins.
TAG_ORDER = ("Polygon", "Line", "Point")

GEOMETRY_WORDS = {"Polygon": "polygons", "Line": "lines", "Point": "points"}

# Put after a layer's title in its name, so a downloaded "Wind Farms" can sit next to a
# config layer with the same name and still be told apart.
NAME_SUFFIXES = {"emodnet": " (EMODnet)", "geoserver": " (team GeoServer)"}


def layer_name(title: str, source: str) -> str:
    """A downloaded layer's name: "Wind Farms (EMODnet)", "Wind Farms Implemented (team GeoServer)"."""
    return title + NAME_SUFFIXES[source]


def xy(position: list) -> list[float]:
    """A GeoJSON position as [x, y]. A position can carry a height as a 3rd number, which is dropped."""
    return [position[0], position[1]]


def xy_list(positions: list) -> list[list[float]]:
    """A list of GeoJSON positions as [[x, y], ...]."""
    points = []
    for position in positions:
        points.append(xy(position))
    return points


def polygon_part(rings: list) -> tuple[list, list]:
    """A GeoJSON polygon as (points, gaps): the first ring is the outline, every later ring a hole.

    A polygon with no rings gives no points, which build_entry skips.
    """
    if not rings:
        return [], []
    gaps = []
    for ring in rings[1:]:
        if ring:
            gaps.append(xy_list(ring))
    return xy_list(rings[0]), gaps


def point_part(position: list) -> tuple[list, list]:
    """A GeoJSON point as (points, gaps). A point with no position gives no points."""
    if len(position) < 2:
        return [], []
    return [xy(position)], []


def geometry_of(feature: dict) -> dict:
    """A shape's geometry, or {} for a shape that has none (GeoJSON allows "geometry": null)."""
    geometry = feature.get("geometry")
    if not isinstance(geometry, dict):
        return {}
    return geometry


def properties_of(feature: dict) -> dict:
    """A shape's attributes, or {} for a shape that has none."""
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        return {}
    return properties


def geometry_parts(geometry: dict) -> list[tuple[list, list]]:
    """Split a geometry into the parts AugGIS holds one per object, each as (points, gaps).

    An AugGIS object is one polygon, one line or one point, so a MultiPolygon of 2 polygons
    becomes 2 objects. A part with no coordinates comes back with no points.
    """
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if not coordinates:
        return []
    parts = []
    if kind == "Polygon":
        parts.append(polygon_part(coordinates))
    elif kind == "MultiPolygon":
        for rings in coordinates:
            parts.append(polygon_part(rings))
    elif kind == "LineString":
        parts.append((xy_list(coordinates), []))
    elif kind == "MultiLineString":
        for line in coordinates:
            parts.append((xy_list(line), []))
    elif kind == "Point":
        parts.append(point_part(coordinates))
    elif kind == "MultiPoint":
        for position in coordinates:
            parts.append(point_part(position))
    return parts


def inside(point: list[float], region: list[float]) -> bool:
    """Whether a point [x, y] lies in the region [minx, miny, maxx, maxy], edges included."""
    inside_x = region[0] <= point[0] <= region[2]
    inside_y = region[1] <= point[1] <= region[3]
    return inside_x and inside_y


def metadata(properties: dict) -> dict:
    """A shape's attributes as text, the way the Config Tool stores them. Empty ones are left out."""
    values = {}
    for key, value in properties.items():
        if value is None:
            continue
        if isinstance(value, (dict, list)):
            values[key] = json.dumps(value)
        else:
            values[key] = str(value)
    return values


def shape_counts(features: list[dict]) -> dict[str, int]:
    """How many shapes of each geometry tag a layer has: {"Polygon": 40, "Point": 2}."""
    counts: dict[str, int] = {}
    for feature in features:
        geometry = geometry_of(feature)
        tag = GEOMETRY_TAGS.get(geometry.get("type"))
        if tag is None:
            continue
        counts[tag] = counts.get(tag, 0) + 1
    return counts


def choose_tag(counts: dict[str, int]) -> str | None:
    """The geometry most shapes or objects have, or None when there are none at all."""
    chosen = None
    for tag in TAG_ORDER:
        count = counts.get(tag, 0)
        if count == 0:
            continue
        if chosen is None or count > counts[chosen]:
            chosen = tag
    return chosen


def layer_geometry_sentence(tag: str, counts: dict[str, int]) -> str:
    """Say which geometry a layer got, and name the shapes of other geometries that were left out.

    "polygons" for a layer of one geometry; for a mixed one "polygons, the geometry most of the
    layer's shapes have; left out, because an AugGIS layer holds one geometry: 3 points".
    """
    sentence = GEOMETRY_WORDS[tag]
    others = []
    for other_tag in TAG_ORDER:
        if other_tag == tag or counts.get(other_tag, 0) == 0:
            continue
        others.append(str(counts[other_tag]) + " " + GEOMETRY_WORDS[other_tag])
    if not others:
        return sentence
    return (sentence + ", the geometry most of the layer's shapes have; left out, because an AugGIS layer "
            + "holds one geometry: " + ", ".join(others))


def held_back_sentence(title: str, matched, sent: int) -> str:
    """A sentence when the server has more shapes in the region than it sent, or "" when it sent them all.

    A WFS answer says how many shapes matched ("numberMatched"). A server set to send at most
    so many shapes per answer sends fewer, and the rest would be missing from the layer.
    "unknown" or a missing number says nothing, so it gives "".
    """
    if isinstance(matched, bool) or not isinstance(matched, int):
        return ""
    if matched <= sent:
        return ""
    return (title + ": the server has " + str(matched) + " shapes in this region but sent only " + str(sent)
            + ", so " + str(matched - sent) + " are missing from the layer.")


def features_of(collection: dict) -> list:
    """The shapes of a GeoJSON FeatureCollection, or [] when it holds none."""
    features = collection.get("features")
    if not isinstance(features, list):
        return []
    return features


def usable_parts(geometry: dict, region: list[float]) -> tuple[list[tuple[list, list]], int]:
    """The parts of a geometry that become AugGIS objects, and how many were left out.

    A part is left out when it has no coordinates, or when it is a point outside the region.
    A geometry with no parts at all counts as 1 left out.
    """
    parts = geometry_parts(geometry)
    if not parts:
        return [], 1

    is_point = GEOMETRY_TAGS.get(geometry.get("type")) == "Point"
    kept = []
    left_out = 0
    for points, gaps in parts:
        if not points:
            left_out += 1
            continue
        if is_point and not inside(points[0], region):
            left_out += 1
            continue
        kept.append((points, gaps))
    return kept, left_out


def build_entry(title: str, collection: dict, rules: list[dict] | None, region: list[float],
                source: str = "emodnet", planned: list[dict] | None = None) -> dict:
    """Turn downloaded shapes and their legend into one AugGIS vector layer entry.

    Args:
        title: What the layer is called, used for its name.
        collection: The GeoJSON FeatureCollection from the WFS, in EPSG:3035.
        rules: The legend's rules, or None when the legend did not load.
        region: [minx, miny, maxx, maxy] in EPSG:3035.
        source: "emodnet" or "geoserver", which the name ends with.
        planned: Types already worked out (a computed layer's classes), used instead of the legend's.

    Returns:
        {"layer": the entry, "features": shapes downloaded, "objects": objects in the entry,
         "skipped": shapes of another geometry than the layer's, or points outside the region,
         "colours": one of the COLOURS_ texts,
         "colour_sources": per type, where its polygon, line and point colour came from,
         "geometry": which geometry the layer has, naming the shapes of other geometries left out}

        A layer that mixes geometries gets the one most of its shapes have, as a group does.

    Raises:
        Refused: When nothing of the layer lies in the region.
    """
    features = features_of(collection)
    counts = shape_counts(features)
    tag = choose_tag(counts)
    if tag is None:
        raise Refused(422, "Nothing from " + title + " lies in this region.")

    if planned is None:
        planned, outcome = colours.plan_types(title, rules, tag)
    else:
        planned = list(planned)
        outcome = "types given"

    data = []
    skipped = 0
    for feature in features:
        geometry = geometry_of(feature)
        if GEOMETRY_TAGS.get(geometry.get("type")) != tag:
            skipped += 1
            continue
        parts, left_out = usable_parts(geometry, region)
        skipped += left_out
        if not parts:
            continue

        properties = properties_of(feature)
        index = colours.type_for(properties, planned)

        for points, gaps in parts:
            data.append({"points": points, "gaps": gaps, "types": [index], "metadata": metadata(properties)})

    if not data:
        raise Refused(422, "Nothing from " + title + " lies in this region.")

    name = layer_name(title, source)
    layer = {"name": name, "short": name, "tags": [tag], "types": colours.type_entries(planned), "data": data}
    geometry = layer_geometry_sentence(tag, counts)
    return {"layer": layer, "features": len(features), "objects": len(data), "skipped": skipped, "colours": outcome,
            "colour_sources": colours.colour_sources(planned), "geometry": geometry}
