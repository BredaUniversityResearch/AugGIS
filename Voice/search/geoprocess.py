"""Make a new layer out of one or two layers' shapes: the operations themselves.

Works on shapes that are already downloaded (measure.shapes_in_region), in EPSG:3035, so every
distance is in metres. The shapes may reach past the region (grown); the result is cut to it.
Nothing is downloaded or kept here.

    op                    layers   distance   makes
    buffer                a        metres     a grown by the distance, as one shape
    dissolve              a                   a's shapes melted into one, overlaps counted once
    simplify              a        metres     a with fewer points, never moved further than the distance
    centroid              a                   one point inside each of a's shapes
    hull                  a                   the tightest outline with no dents around all of a
    clip                  a, b                a's shapes cut to b's areas, names kept
    intersect             a, b                the part that lies in both, as one shape
    difference            a, b                a's shapes without b's areas, names kept
    union                 a, b                the area either covers, as one shape
    symmetric_difference  a, b                the area only one of them covers, as one shape
    merge                 a, b                a's and b's shapes side by side in one layer
    combine               a, b                one object per feature in either, holding the data of both

    run("buffer", "Wind Farms (EMODnet)", farms, "", [], 500, region)
    -> {"title": "500 m around Wind Farms (EMODnet)", "shapes": [...], "value": 3794.51, "unit": "km²",
        "line": "A 500 m buffer around Wind Farms (EMODnet) covers 3,794.51 km² of the map's area, ...",
        "details": []}

entry_of turns the made shapes into one AugGIS vector layer entry, the same shape a download gives.
"""

import shapely
from shapely.geometry import box, mapping

import colours
import convert
import measure
from measure import Shape
from refused import Refused

OPS = ("buffer", "dissolve", "simplify", "centroid", "hull", "clip", "intersect", "difference", "union",
       "symmetric_difference", "merge", "combine")
NEEDS_B = ("clip", "intersect", "difference", "union", "symmetric_difference", "merge", "combine")
NEEDS_DISTANCE = ("buffer", "simplify")
# These cut b's areas out of a, or a to them, so b must have areas.
NEEDS_B_AREAS = ("clip", "difference")
# The furthest a buffer may reach. A guess: far wider than the default region, which is 169 km across.
MAX_DISTANCE_M = 200_000
# Pieces smaller than this, left where two layers' outlines nearly match, are not part of the result.
MIN_PIECE_M2 = measure.MIN_OVERLAP_KM2 * 1_000_000
# A made layer has no legend, so it gets one colour that no downloaded layer uses by default.
MADE_COLOUR = "#F58231"
NAME_SUFFIX = " (computed)"
# The longest short name, the one the team's layer menu shows on one row. Longer names ran over the next row.
MAX_SHORT_CHARS = 40
# Words a cut short name does not end on: "Peaks of Heatmap…", not "Peaks of Heatmap of…".
DANGLING_WORDS = ("of", "and", "the", "with", "around", "to", "in", "inside", "outside", "cut", "by", "a")
# The field a merged shape gets, naming the layer it came from; the merged layer is coloured by it.
FROM_KEY = "from"


def check(op: str, has_b: bool, distance: float | None) -> None:
    """Refuse an operation that is not on the menu, or that misses its second layer or its distance.

    Raises:
        Refused: 400, with what is missing.
    """
    if op not in OPS:
        raise Refused(400, "Unknown operation " + repr(op) + "; use one of " + ", ".join(OPS) + ".")
    if op in NEEDS_B and not has_b:
        raise Refused(400, "The operation " + op + " needs two layers.")
    if op not in NEEDS_DISTANCE:
        return
    if distance is None:
        raise Refused(400, "The operation " + op + " needs a distance in metres.")
    if distance <= 0 or distance > MAX_DISTANCE_M:
        raise Refused(400, "The distance for " + op + " must be more than 0 and at most "
                      + format(MAX_DISTANCE_M, ",") + " metres.")


def grown(region: list[float], metres: float) -> list[float]:
    """The region made wider by a distance on every side.

    A buffer reaches into the map from shapes that lie just outside it, so the layers of an
    operation with a distance are downloaded for this wider box, and the result is cut to the region.
    """
    return [region[0] - metres, region[1] - metres, region[2] + metres, region[3] + metres]


def only_dimension(geometry, dimension: int):
    """The parts of a geometry that are areas (2), lines (1) or points (0), as one geometry, or None."""
    parts = []
    for part in shapely.get_parts(geometry):
        if shapely.get_dimensions(part) == dimension:
            parts.append(part)
    if not parts:
        return None
    return shapely.union_all(parts)


def without_small_pieces(geometry):
    """The geometry without its areas under MIN_PIECE_M2, or None when nothing is left."""
    parts = []
    for part in shapely.get_parts(geometry):
        is_area = shapely.get_dimensions(part) == 2
        if is_area and part.area < MIN_PIECE_M2:
            continue
        parts.append(part)
    if not parts:
        return None
    return shapely.union_all(parts)


def cut_to_region(shapes: list[Shape], region: list[float]) -> list[Shape]:
    """The shapes cut to the region; the ones with nothing left are dropped."""
    region_box = box(region[0], region[1], region[2], region[3])
    kept = []
    for one in shapes:
        cut = one.geometry.intersection(region_box)
        if not cut.is_empty:
            kept.append(Shape(cut, one.name, one.properties))
    return kept


def each_cut(a_shapes: list[Shape], b_areas, keep_inside: bool) -> list[Shape]:
    """Each of a's shapes cut to b's areas (keep_inside) or with b's areas taken out; names kept."""
    made = []
    for one in a_shapes:
        if keep_inside:
            piece = one.geometry.intersection(b_areas)
        else:
            piece = one.geometry.difference(b_areas)
        if not piece.is_empty:
            made.append(Shape(piece, one.name, one.properties))
    return made


def one_shape(geometry) -> list[Shape]:
    """A made geometry as a list of one unnamed shape, or an empty list when there is nothing."""
    if geometry is None or geometry.is_empty:
        return []
    return [Shape(geometry, "")]


def areas_of_both(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> tuple:
    """a's and b's areas, each as one geometry.

    Raises:
        Refused: 422 when either layer has only lines or points.
    """
    a_areas = measure.parts_of(a_shapes, 2)
    b_areas = measure.parts_of(b_shapes, 2)
    if a_areas is None or b_areas is None:
        raise Refused(422, "The operation " + op + " needs areas on both sides, and " + a_title + " or "
                      + b_title + " has only lines or points.")
    return a_areas, b_areas


def made_shapes(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape],
                distance: float | None) -> list[Shape]:
    """Run the operation and give the new shapes, not yet cut to the region.

    Raises:
        Refused: 422 when the layers have the wrong kind of shapes for the operation.
    """
    if op == "buffer":
        return one_shape(measure.whole(a_shapes).buffer(distance))

    if op == "dissolve":
        made = []
        for dimension in (2, 1, 0):
            made = made + one_shape(measure.parts_of(a_shapes, dimension))
        return made

    if op == "simplify":
        made = []
        for one in a_shapes:
            made.append(Shape(one.geometry.simplify(distance, preserve_topology=True), one.name, one.properties))
        return made

    if op == "centroid":
        made = []
        for one in a_shapes:
            made.append(Shape(one.geometry.point_on_surface(), one.name, one.properties))
        return made

    if op == "hull":
        return one_shape(measure.whole(a_shapes).convex_hull)

    if op == "merge":
        made = []
        for title, shapes in ((a_title, a_shapes), (b_title, b_shapes)):
            for one in shapes:
                properties = dict(one.properties)
                properties[FROM_KEY] = title
                made.append(Shape(one.geometry, one.name, properties))
        return made

    if op == "combine":
        measure.same_kind("combine", a_title, a_shapes, b_title, b_shapes)
        made = []
        for a_group, b_group in measure.match_groups(a_shapes, b_shapes):
            made.append(combined_shape(a_title, a_group, b_title, b_group))
        return made

    if op in NEEDS_B_AREAS:
        b_areas = measure.parts_of(b_shapes, 2)
        if b_areas is None:
            raise Refused(422, "The operation " + op + " cuts with areas, and " + b_title
                          + " has only lines or points. Buffer it first to give it an area.")
        return each_cut(a_shapes, b_areas, op == "clip")

    if op == "intersect":
        a_areas = measure.parts_of(a_shapes, 2)
        a_lines = measure.parts_of(a_shapes, 1)
        b_areas = measure.parts_of(b_shapes, 2)
        if a_areas is None and a_lines is not None and b_areas is not None:
            return one_shape(only_dimension(a_lines.intersection(b_areas), 1))
        a_areas, b_areas = areas_of_both(op, a_title, a_shapes, b_title, b_shapes)
        shared = only_dimension(a_areas.intersection(b_areas), 2)
        if shared is None:
            return []
        return one_shape(without_small_pieces(shared))

    if op == "union":
        a_areas, b_areas = areas_of_both(op, a_title, a_shapes, b_title, b_shapes)
        return one_shape(a_areas.union(b_areas))

    if op == "symmetric_difference":
        a_areas, b_areas = areas_of_both(op, a_title, a_shapes, b_title, b_shapes)
        return one_shape(without_small_pieces(a_areas.symmetric_difference(b_areas)))

    raise Refused(400, "Unknown operation " + repr(op) + "; use one of " + ", ".join(OPS) + ".")


def add_value(properties: dict, key: str, value, source: str) -> None:
    """Put one attribute into a combined feature's data, keeping what is there.

    A key that is new is added as it is. The same value again is skipped. A different value for a key
    already there goes under "<key> (<source>)", and further different values are added to it after "; ".
    """
    if value is None:
        return
    if key not in properties:
        properties[key] = value
        return
    if str(properties[key]) == str(value):
        return
    other_key = key + " (" + source + ")"
    if other_key not in properties:
        properties[other_key] = value
        return
    if str(value) not in str(properties[other_key]).split("; "):
        properties[other_key] = str(properties[other_key]) + "; " + str(value)


def combined_geometry(members: list[Shape]):
    """The geometry of one combined feature.

    Areas: the outline either source draws, so a part one source left out is filled in. Lines: the longest
    drawing, plus the stretches of the others that lie further than MATCH_DISTANCE_M from what is kept, so
    two drawings of one pipeline a few metres apart stay one line and a stretch only one source has is kept.
    Points: the first one.
    """
    dimension = measure.kind_of(members)
    if dimension == 2:
        geometries = []
        for one in members:
            geometries.append(one.geometry)
        return shapely.union_all(geometries)
    if dimension == 1:
        drawings = []
        for one in members:
            drawings.append(one.geometry)
        drawings.sort(key=line_length, reverse=True)
        kept = drawings[0]
        for drawing in drawings[1:]:
            extra = only_dimension(drawing.difference(kept.buffer(measure.MATCH_DISTANCE_M)), 1)
            if extra is not None:
                kept = kept.union(extra)
        return kept
    return members[0].geometry


def line_length(geometry) -> float:
    return geometry.length


def combined_shape(a_title: str, a_group: list[Shape], b_title: str, b_group: list[Shape]) -> Shape:
    """One feature from both sources: its geometry (combined_geometry), the first name found, and the data of
    every shape in it, with "found in" saying which source had it ("both", or the layer's title).
    """
    name = ""
    for one in a_group + b_group:
        if not name and one.name:
            name = one.name
    properties = {}
    for one in a_group:
        for key, value in one.properties.items():
            add_value(properties, key, value, a_title)
    for one in b_group:
        for key, value in one.properties.items():
            add_value(properties, key, value, b_title)
    found_in = "both"
    if not b_group:
        found_in = a_title
    if not a_group:
        found_in = b_title
    properties["found in"] = found_in
    return Shape(combined_geometry(a_group + b_group), name, properties)


def found_in(made: list[Shape], source: str) -> list[Shape]:
    """The combined shapes whose "found in" is this value."""
    shapes = []
    for one in made:
        if one.properties.get("found in") == source:
            shapes.append(one)
    return shapes


def made_title(op: str, a_title: str, b_title: str, distance: float | None) -> str:
    """What the new layer is called, without the " (computed)" its entry's name ends with."""
    if op == "buffer":
        return measure.distance_words(round(distance)) + " around " + a_title
    if op == "dissolve":
        return a_title + " as one shape"
    if op == "simplify":
        return a_title + " simplified"
    if op == "centroid":
        return "Centre points of " + a_title
    if op == "hull":
        return "Outline around " + a_title
    if op == "clip":
        return a_title + " cut to " + b_title
    if op == "intersect":
        return a_title + " inside " + b_title
    if op == "difference":
        return a_title + " outside " + b_title
    if op == "union":
        return a_title + " and " + b_title + " together"
    if op == "symmetric_difference":
        return "In only one of " + a_title + " and " + b_title
    if op == "combine":
        return a_title + " combined with " + b_title
    return a_title + " with " + b_title


def size_of(shapes: list[Shape]) -> tuple[float, str]:
    """How big the shapes are, by what they hold: km² for areas, else km for lines, else a count."""
    areas = measure.parts_of(shapes, 2)
    if areas is not None:
        return measure.km2(areas.area), "km²"
    lines = measure.parts_of(shapes, 1)
    if lines is not None:
        return round(lines.length / 1000, 1), "km"
    return len(shapes), "points"


def size_words(value: float, unit: str) -> str:
    if unit == "km²":
        return format(value, ",.2f") + " km²"
    if unit == "km":
        return format(value, ",.1f") + " km"
    return str(value) + " points"


def point_count(shapes: list[Shape]) -> int:
    count = 0
    for one in shapes:
        count += shapely.get_num_coordinates(one.geometry)
    return count


def made_line(op: str, a_title: str, a_shapes: list[Shape], b_title: str, made: list[Shape],
              distance: float | None) -> str:
    """One sentence for the panel about the new layer, with its size on the map's area.

    a_shapes are a's shapes on the map's area, which the sentence compares the new layer with.
    """
    value, unit = size_of(made)
    size = size_words(value, unit)

    if op == "buffer":
        line = "A " + measure.distance_words(round(distance)) + " buffer around " + a_title + " covers " + size
        line = line + " of the map's area"
        a_value, a_unit = size_of(a_shapes)
        if a_unit == "km²" and unit == "km²":
            line = line + ", " + format(value - a_value, ",.2f") + " km² more than the layer itself"
        return line + "."

    if op == "dissolve":
        return (str(len(a_shapes)) + " shapes of " + a_title + " melted into " + str(len(made)) + ": " + size
                + " on the map's area, counting overlapping shapes once.")

    if op == "simplify":
        before = point_count(a_shapes)
        after = point_count(made)
        saved = 0.0
        if before > 0:
            saved = round(100 * (before - after) / before, 1)
        return (a_title + " simplified to within " + measure.distance_words(round(distance)) + ": "
                + format(after, ",") + " points, " + format(saved, ".1f") + "% fewer than " + format(before, ",") + ".")

    if op == "centroid":
        return str(len(made)) + " centre points, one inside each shape of " + a_title + " on the map's area."

    if op == "hull":
        return "The outline around all of " + a_title + " on the map's area covers " + size + "."

    names = measure.named(made)
    listed = measure.names_text(names, len(made))

    if op == "clip":
        return (str(len(made)) + " of the " + str(len(a_shapes)) + " shapes of " + a_title + " reach into "
                + b_title + "; cut to it they are " + size + listed + ".")

    if op == "difference":
        shape_word = " shapes"
        if len(made) == 1:
            shape_word = " shape"
        return (a_title + " outside " + b_title + " is " + size + " on the map's area, in " + str(len(made))
                + shape_word + listed + ".")

    if op == "intersect":
        return size + " of " + a_title + " lies inside " + b_title + " on the map's area, counted once."

    if op == "union":
        return a_title + " and " + b_title + " together cover " + size + " of the map's area, counted once."

    if op == "symmetric_difference":
        return size + " of the map's area is covered by only one of " + a_title + " and " + b_title + "."

    if op == "combine":
        both = found_in(made, "both")
        only_a = found_in(made, a_title)
        only_b = found_in(made, b_title)
        feature_word = " features, "
        if len(made) == 1:
            feature_word = " feature, "
        line = (a_title + " combined with " + b_title + ": " + str(len(made)) + feature_word + size
                + " on the map's area. " + str(len(both)) + " in both, now one object each with the data of both.")
        if only_a:
            listed = measure.names_text(measure.named(only_a), len(only_a))
            line = line + " " + str(len(only_a)) + " only in the first" + listed + "."
        if only_b:
            listed = measure.names_text(measure.named(only_b), len(only_b))
            line = line + " " + str(len(only_b)) + " only in the second" + listed + "."
        return line

    return (a_title + " with " + b_title + ": " + str(len(made)) + " shapes in one layer, "
            + str(len(a_shapes)) + " from the first.")


def nothing_made(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> str:
    """Why an operation gave no shapes. An empty overlap says how close the two layers come instead."""
    if op in ("clip", "intersect") and a_shapes and b_shapes:
        metres = round(measure.whole(a_shapes).distance(measure.whole(b_shapes)))
        if metres > 0:
            return (a_title + " and " + b_title + " do not overlap on the map's area: the closest they come is "
                    + measure.distance_words(metres) + ". Nothing was made.")
        return a_title + " and " + b_title + " only touch on the map's area, so there is no overlap to make."
    if op == "difference":
        return "All of " + a_title + " lies inside " + b_title + " on the map's area, so nothing is left."
    return "The operation " + op + " on " + a_title + " gave no shapes on the map's area."


def run(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape],
        distance: float | None, region: list[float]) -> dict:
    """Run one operation: {"title", "shapes", "value", "unit", "line", "details"}.

    Raises:
        Refused: 400 for an operation off the menu or missing a layer or distance, 422 when a layer
            has nothing on the map's area, has the wrong kind of shapes, or the result is empty.
    """
    check(op, bool(b_title), distance)
    if not a_shapes:
        raise Refused(422, "Nothing of " + a_title + " lies on the map's area.")
    if op in NEEDS_B and not b_shapes:
        raise Refused(422, "Nothing of " + b_title + " lies on the map's area.")

    made = cut_to_region(made_shapes(op, a_title, a_shapes, b_title, b_shapes, distance), region)
    if not made:
        raise Refused(422, nothing_made(op, a_title, a_shapes, b_title, b_shapes))

    value, unit = size_of(made)
    a_on_map = cut_to_region(a_shapes, region)
    result = {"title": made_title(op, a_title, b_title, distance), "shapes": made, "value": value, "unit": unit,
              "line": made_line(op, a_title, a_on_map, b_title, made, distance), "details": measure.named(made)}
    if op == "merge":
        result["planned"] = source_types(FROM_KEY, [a_title, b_title])
    if op == "combine":
        result["planned"] = source_types("found in", ["both", a_title, b_title])
    return result


def source_types(key: str, values: list[str]) -> list[dict]:
    """One colour type per source, so a merged or combined layer shows on the table which shape came from where."""
    planned = []
    for index, value in enumerate(values):
        colour = colours.SPARE_COLOURS[index % len(colours.SPARE_COLOURS)]
        planned.append({"title": value, "condition": (key, value),
                        "colours": colours.one_colour(colour, colours.FROM_SPARE)})
    return planned


def data_of(one: Shape) -> dict:
    """A made shape's attributes for its AugGIS object: the ones it kept, and its name when none of them is one."""
    data = dict(one.properties)
    has_name = False
    for key in data:
        if key.lower() == "name":
            has_name = True
    if one.name and not has_name:
        data["name"] = one.name
    return data


def collection_of(shapes: list[Shape]) -> dict:
    """The shapes as a GeoJSON FeatureCollection, one feature for each area, line or point."""
    features = []
    for one in shapes:
        for part in shapely.get_parts(one.geometry):
            if part.is_empty:
                continue
            features.append({"type": "Feature", "properties": data_of(one), "geometry": mapping(part)})
    return {"type": "FeatureCollection", "features": features}


def core_title(title: str) -> str:
    """A layer's title without its trailing brackets: "Wind Farms (Polygons) (EMODnet)" -> "Wind Farms"."""
    core = title.strip()
    while core.endswith(")") and "(" in core:
        shorter = core[:core.rindex("(")].strip()
        if not shorter:
            return core
        core = shorter
    return core


def short_name(short_title: str, geometry_word: str = "") -> str:
    """The name the layer menu shows: the short title, cut at a word with "…" so that with its geometry word and
    " (computed)" it fits in MAX_SHORT_CHARS. The menu row is one line; the full name has the rest."""
    ending = NAME_SUFFIX
    if geometry_word:
        ending = " (" + geometry_word + ")" + NAME_SUFFIX
    room = MAX_SHORT_CHARS - len(ending)
    title = short_title.strip()
    if len(title) <= room:
        return title + ending
    words = title[:room].split(" ")
    if len(words) > 1:
        # The last word is cut off, or would leave no room for the "…".
        words = words[:-1]
    while len(words) > 1 and words[-1].lower() in DANGLING_WORDS:
        words = words[:-1]
    return " ".join(words).rstrip(" ,:") + "…" + ending


def entry_of(title: str, shapes: list[Shape], region: list[float], planned: list[dict] | None = None,
             short_title: str = "") -> dict:
    """The made shapes as one AugGIS vector layer entry, named "<title> (computed)"; its short name, the one the
    layer menu shows, is short_name(short_title), or of the title when no short title is given.

    planned gives one colour per class or value (dataprocess.py); without it the layer has one colour.

    Returns:
        What convert.build_entry returns: {"layer", "features", "objects", "skipped", "geometry", ...}.

    Raises:
        Refused: When no shape of the layer's geometry lies in the region.
    """
    if planned is not None:
        built = convert.build_entry(title, collection_of(shapes), None, region, planned=planned)
        built["colours"] = "one colour per class, the layer was computed"
    else:
        built = convert.build_entry(title, collection_of(shapes), None, region)
        one_type = colours.whole_layer(title, colours.one_colour(MADE_COLOUR, colours.FROM_SPARE))
        built["layer"]["types"] = colours.type_entries(one_type)
        for extra in built["more_layers"]:
            extra["types"] = colours.type_entries(one_type)
        built["colours"] = "one colour, the layer was computed"
        built["colour_sources"] = colours.colour_sources(one_type)
    if not short_title:
        short_title = title
    built["layer"]["name"] = title + NAME_SUFFIX
    built["layer"]["short"] = short_name(short_title)
    # A result that mixes geometries (a merge of areas and lines) comes split: "<title> (lines) (computed)".
    for extra in built["more_layers"]:
        geometry_word = convert.GEOMETRY_WORDS[extra["tags"][0]]
        extra["name"] = title + " (" + geometry_word + ")" + NAME_SUFFIX
        extra["short"] = short_name(short_title, geometry_word)
    return built
