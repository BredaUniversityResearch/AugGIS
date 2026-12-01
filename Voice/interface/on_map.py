"""A layer entry (DataConfig shape: points, gaps, types, metadata) as GeoJSON, in the same coordinates.

    to_geojson(entry)   -> {"type": "FeatureCollection", "features": [...]}

Used both ways with the session host's layer API (session_api.py): a downloaded layer goes up as GeoJSON,
and a layer on the table comes back as entry-shaped objects and is turned into GeoJSON to measure.
Each feature's "auggis_type" property is the name of its type, which an upload turns back into the layer's types
(typeProperty=auggis_type). It is not called "type", so a layer's own "type" attribute is kept.
"""

TYPE_PROPERTY = "auggis_type"


def ring(points: list) -> list:
    """A closed ring: GeoJSON wants the first point repeated at the end."""
    closed = list(points)
    if closed and closed[0] != closed[-1]:
        closed.append(closed[0])
    return closed


def geometry(tag: str, item: dict) -> dict:
    points = item["points"]
    if tag == "Point":
        return {"type": "Point", "coordinates": points[0]}
    if tag == "Line":
        return {"type": "LineString", "coordinates": points}
    rings = [ring(points)]
    for gap in item.get("gaps") or []:
        rings.append(ring(gap))
    return {"type": "Polygon", "coordinates": rings}


def type_name(entry: dict, item: dict) -> str:
    indexes = item.get("types") or [0]
    index = indexes[0]
    types = entry.get("types") or []
    if 0 <= index < len(types):
        return types[index]["name"]
    return entry["name"]


COLOUR_PROPERTY = "auggis_colour"
COLOUR_KEYS = {"Polygon": "polygonColor", "Line": "lineColor", "Point": "pointColor"}


def type_colour(entry: dict, item: dict, tag: str) -> str:
    """The colour of the item's type, as the layer entry gives it, or "" when it gives none; the host then picks one."""
    indexes = item.get("types") or [0]
    index = indexes[0]
    types = entry.get("types") or []
    if not 0 <= index < len(types):
        return ""
    colour = types[index].get(COLOUR_KEYS.get(tag, ""))
    if not isinstance(colour, str):
        colour = types[index].get("colour")
    if not isinstance(colour, str):
        return ""
    return colour


def to_geojson(entry: dict) -> dict:
    tag = entry["tags"][0]
    features = []
    for item in entry["data"]:
        if not item.get("points"):
            continue
        properties = {}
        metadata = item.get("metadata")
        if isinstance(metadata, dict):
            properties = dict(metadata)
        properties[TYPE_PROPERTY] = type_name(entry, item)
        colour = type_colour(entry, item, tag)
        if colour:
            properties[COLOUR_PROPERTY] = colour
        features.append({"type": "Feature", "geometry": geometry(tag, item), "properties": properties})
    return {"type": "FeatureCollection", "features": features}
