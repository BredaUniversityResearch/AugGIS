"""Merge the downloaded members of a layer group into one AugGIS vector layer entry.

A layer group is a bundle of other layers that the map server draws as one picture: "Power
Cables" is 4 cable layers, one per country's data. The group's legend lists its members:

    {"layerName": "pcablesrijks", "title": "Power Cables - NL Rijkswaterstaat",
     "rules": [{"symbolizers": [{"Line": {"stroke": "#666666"}}]}]}

Every member with shapes (WFS) is downloaded by download.download_members, and all of them go
into one entry named after the group. Each member becomes one type with the colour of its
first legend rule, so the layer's legend reads "NL Rijkswaterstaat, FR SHOM ..." rather than
every member's own rules, and every object's metadata gets a "member" field with its
member's title.

Every member is named the way the layer list says it (its "spoken" name), which is what the
headset's layer probe shows for an object, the way MSP names a type after its member layer.

An AugGIS vector layer is one geometry, so a group that mixes them gives one: the geometry
most of the group's objects have. When that is lines, polygons are kept as their outlines,
which are lines; anything else of another geometry is left out, and the answer names each
member it came from and how many objects it lost. Many EMODnet groups, on Geology and Seabed
habitats, mix geometries, mostly polygons with points.

Two members whose legends give the same colour would look like one, so a member whose colour
an earlier member already has gets the next spare colour instead (red, green, blue, ...).
That is the normal case on the team GeoServer when every member of a group is drawn with
GeoServer's generic style.

Nothing here asks a server. An EMODnet group's members are found from its legend by
emodnet.py, a team GeoServer group's from its DescribeLayer by geoserver.py.
"""

import convert
from colours import SPARE_COLOURS, one_colour, rule_colours, rules_for_geometry, type_entry
from refused import Refused

# Shared with a single layer that mixes geometries (convert.build_entry).
TAG_ORDER = convert.TAG_ORDER
WORDS = convert.GEOMETRY_WORDS

# Which of a member's colours shows for each geometry of the layer.
COLOUR_FIELDS = {"Polygon": "polygon", "Line": "line", "Point": "point"}

COLOURS_PER_MEMBER = "one colour per member layer, from its legend"

# The server can still draw any group as one picture.
AS_PICTURE_HINT = "It can still be downloaded as a picture (as_picture), which the server draws whole."


def member_layer(group: dict, member_name: str, layers_by_server: dict) -> dict | None:
    """The catalogue entry of one layer a group's legend names, or None if the list does not have it.

    The member must be on the group's own server. Its name is tried as the legend writes it,
    then without its workspace: the legend's "emodnet:pcablesrijks" is the list's "pcablesrijks".
    """
    key = (group["url"], member_name)
    if key in layers_by_server:
        return layers_by_server[key]
    bare_key = (group["url"], member_name.split(":")[-1])
    return layers_by_server.get(bare_key)


def legend_members(group: dict, legend: list[dict]) -> list[dict]:
    """The members a group's legend lists, as [{"name", "title", "rules"}].

    Coastlines lists a layer with the group's own name among its members, which is left out.
    """
    own_name = group["name"].split(":")[-1]
    members = []
    for entry in legend:
        name = str(entry.get("layerName"))
        if name.split(":")[-1] == own_name:
            continue
        title = entry.get("title")
        if not title:
            title = name
        rules = entry.get("rules")
        if not isinstance(rules, list):
            rules = []
        members.append({"name": name, "title": str(title), "rules": rules})
    return members


def why_not_shapes(found: dict | None) -> str | None:
    """Why a member cannot be downloaded as shapes, or None when it can."""
    if found is None:
        return "not in the layer list"
    kind = found.get("kind", "unknown")
    if kind == "shapes":
        return None
    if kind == "group":
        return "a group itself"
    if kind == "picture":
        return "only a picture"
    return "not listed with shapes by its server"


def member_colours(rules: list[dict], position: int) -> tuple[dict, int]:
    """The colours of one member, from the first of its legend rules that draws something.

    Args:
        rules: The member's legend rules.
        position: The member's place in the group, which picks its spare colour.

    Returns:
        {"polygon", "line", "point"} as #RRGGBBAA, and how many of its rules draw something.
    """
    spare = SPARE_COLOURS[position % len(SPARE_COLOURS)]
    first = None
    drawing = 0
    for rule in rules:
        colours = rule_colours(rule, spare)
        if colours is None:
            continue
        drawing += 1
        if first is None:
            first = colours
    if first is None:
        first = spare_colours(position)
    return first, drawing


def spare_colours(position: int) -> dict:
    """One of the spare colours, picked by a count, as {"polygon", "line", "point"}."""
    return one_colour(SPARE_COLOURS[position % len(SPARE_COLOURS)])


def outlines(points: list, gaps: list) -> list[tuple[list, list]]:
    """A polygon as lines: its outline, and the outline of each of its holes."""
    lines = [(points, [])]
    for gap in gaps:
        lines.append((gap, []))
    return lines


def member_objects(collection: dict, region: list[float]) -> tuple[dict[str, list], int]:
    """A member's shapes as objects per geometry: {"Polygon": [(points, gaps, properties)], ...}.

    Returns:
        The objects per geometry tag, and how many shapes or parts were left out because they
        have no coordinates, an unknown geometry, or are points outside the region.
    """
    by_tag: dict[str, list] = {}
    left_out = 0
    for feature in convert.features_of(collection):
        geometry = convert.geometry_of(feature)
        tag = convert.GEOMETRY_TAGS.get(geometry.get("type"))
        if tag is None:
            left_out += 1
            continue
        parts, unusable = convert.usable_parts(geometry, region)
        left_out += unusable
        if tag not in by_tag:
            by_tag[tag] = []
        properties = convert.properties_of(feature)
        for points, gaps in parts:
            by_tag[tag].append((points, gaps, properties))
    return by_tag, left_out


def build_group_entry(title: str, members: list[dict], region: list[float], source: str = "emodnet") -> dict:
    """Merge the downloaded members of a group into one AugGIS vector layer entry."""
    collected = []
    counts: dict[str, int] = {}
    for member in members:
        by_tag, left_out = member_objects(member["collection"], region)
        collected.append((member, by_tag, left_out))
        for tag, objects in by_tag.items():
            counts[tag] = counts.get(tag, 0) + len(objects)

    tag = convert.choose_tag(counts)
    if tag is None:
        raise Refused(422, "Nothing from " + title + " lies in this region (" + str(len(members))
                      + " of its layers were asked).")

    types = []
    data = []
    reports = []
    left_out_geometry = []
    several_rules = 0
    held_back = []
    total_features = 0
    total_skipped = 0
    for position, (member, by_tag, left_out) in enumerate(collected):
        kept = list(by_tag.get(tag, []))
        converted = 0
        if tag == "Line":
            for points, gaps, properties in by_tag.get("Polygon", []):
                converted += 1
                for line_points, no_gaps in outlines(points, gaps):
                    kept.append((line_points, no_gaps, properties))

        other_geometry = 0
        for other_tag, objects in by_tag.items():
            if not objects:
                continue
            if not fits(other_tag, tag):
                other_geometry += len(objects)
                left_out_geometry.append({"name": member["name"], "title": member["title"],
                                          "geometry": WORDS[other_tag], "objects": len(objects)})

        features = len(convert.features_of(member["collection"]))
        matched = member["collection"].get("numberMatched")
        total_features += features
        total_skipped += left_out + other_geometry
        reports.append({
            "name": member["name"],
            "title": member["title"],
            "features": features,
            "objects": len(kept),
            "outlines": converted,
            "other_geometry": other_geometry,
            "left_out": left_out,
            "matched": matched,
        })
        member_held_back = convert.held_back_sentence(member["title"], matched, features)
        if member_held_back:
            held_back.append(member_held_back)
        if not kept:
            continue

        rules = rules_for_geometry(member["rules"], tag)
        colours, drawing_rules = member_colours(rules, position)
        if drawing_rules > 1:
            several_rules += 1
        index = len(types)
        types.append(type_entry(index, member["title"], colours))
        for points, gaps, properties in kept:
            values = convert.metadata(properties)
            values["member"] = member["title"]
            data.append({"points": points, "gaps": gaps, "types": [index], "metadata": values})

    geometry = geometry_sentence(tag, counts, reports, left_out_geometry)
    colours_text = COLOURS_PER_MEMBER
    if several_rules:
        colours_text = (colours_text + "; " + str(several_rules) + " member(s) have several legend rules "
                        + "and are drawn in their first rule's colour, to keep one type per member")

    name = convert.layer_name(title, source)
    layer = {"name": name, "short": name, "tags": [tag], "types": types, "data": data}
    return {"layer": layer, "features": total_features, "objects": len(data), "skipped": total_skipped,
            "colours": colours_text, "geometry": geometry, "members": reports,
            "left_out_geometry": left_out_geometry, "held_back": " ".join(held_back)}


def fits(object_tag: str, layer_tag: str) -> bool:
    """Whether objects of one geometry can go into a layer of another. Polygons fit a line layer as outlines."""
    if object_tag == layer_tag:
        return True
    return object_tag == "Polygon" and layer_tag == "Line"


def geometry_sentence(tag: str, counts: dict[str, int], reports: list[dict], left_out_geometry: list[dict]) -> str:
    """Say which geometry the merged layer has, and what became of the objects of other ones.

    Every member that lost objects is named, so nothing is left out without the answer saying so:
    "polygons, the geometry most of the group's objects have; the group also has 12 points;
    left out, because an AugGIS layer holds one geometry: 12 points of Coral reefs - points".
    """
    sentence = WORDS[tag]
    others = []
    for other_tag in TAG_ORDER:
        if other_tag == tag or counts.get(other_tag, 0) == 0:
            continue
        others.append(str(counts[other_tag]) + " " + WORDS[other_tag])
    if not others:
        return sentence

    converted = 0
    for report in reports:
        converted += report["outlines"]
    sentence = sentence + ", the geometry most of the group's objects have; the group also has " + ", ".join(others)
    if converted:
        sentence = sentence + "; its " + str(converted) + " polygons are kept as their outlines"
    if left_out_geometry:
        named = []
        for member in left_out_geometry:
            named.append(str(member["objects"]) + " " + member["geometry"] + " of " + member["title"])
        sentence = sentence + "; left out, because an AugGIS layer holds one geometry: " + ", ".join(named)
    return sentence


def skipped_list(skipped_members: list[dict]) -> str:
    """The skipped members as one line: "Peat (bgs:peat) is only a picture, ..."."""
    lines = []
    for member in skipped_members:
        lines.append(member["title"] + " (" + member["name"] + ") is " + member["reason"])
    return ", ".join(lines)
