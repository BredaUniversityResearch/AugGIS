"""Make a new layer by working on a layer's data, or on where two layers' shapes meet: the operations.

geoprocess.py changes shapes (buffer, union, difference, ...). This file keeps the shapes and works on
what they hold and how they relate: picking some out, counting, joining, rescaling, colouring by value,
and density. Same rules: shapes are already downloaded (measure.shapes_in_region), in EPSG:3035, so
every distance is in metres, and the result is cut to the region. Nothing is downloaded or kept here.

    op              layers   needs                      makes
    filter          a        field, compare, value      a's shapes whose field passes the test
    select_inside   a, b                                a's shapes that touch b, whole
    select_outside  a, b                                a's shapes that do not touch b, whole
    overlay         a, b                                one piece per a and b shape that overlap, with the data of both
    count_in        a, b                                a's shapes, each with how many of b's shapes lie in it
    nearest         a, b                                a's shapes, each with the nearest of b's shapes and how far
    normalize       a        field, method              a new field: per km², share of the total, 0 to 1, or z-score
    rescale         a        field, low and high, or factor   a new field stretched to a range, or multiplied
    log             a        field                      a new field: the log10 of the field
    classify        a        field, classes, method     a "class" field, and one colour per class
    heatmap         a        distance (radius)          grid squares coloured by how many of a's shapes are near
    peaks           a                                   the densest spots of a heatmap, as points
    top             a        field, count, order        the shapes with the highest (or lowest) value

    run("count_in", "Wind Farms (EMODnet)", farms, "Wrecks (EMODnet)", wrecks, {}, None, region)
    -> {"title": "Wrecks (EMODnet) in each of Wind Farms (EMODnet)", "shapes": [...], "value": 14, "unit": "shapes",
        "line": "14 shapes of Wrecks (EMODnet) lie in 6 of the 31 shapes of Wind Farms (EMODnet); most in ...",
        "details": [...], "planned": None}

"planned" is the colour types for the new layer (colours.py), or None for one colour.
"""

import math
import time

import numpy
import shapely
from shapely.geometry import LineString, Point, box
from shapely.ops import nearest_points

import colours
import geoprocess
import area
import measure
from measure import Shape
from refused import Refused

OPS = ("filter", "select_inside", "select_outside", "overlay", "count_in", "nearest", "normalize", "rescale", "log",
       "classify", "heatmap", "peaks", "top")
NEEDS_B = ("select_inside", "select_outside", "overlay", "count_in", "nearest")
NEEDS_FIELD = ("filter", "normalize", "rescale", "log", "classify", "top")
NEEDS_DISTANCE = ("heatmap",)

COMPARES = ("=", "!=", ">", ">=", "<", "<=", "contains")
NUMBER_COMPARES = (">", ">=", "<", "<=")
NORMALIZE_METHODS = ("per_km2", "share", "minmax", "zscore")
CLASSIFY_METHODS = ("equal", "quantile")
ORDERS = ("highest", "lowest")

# The words a model may use for a method, to the method itself.
METHOD_WORDS = {"density": "per_km2", "per_area": "per_km2", "area": "per_km2", "percent": "share",
                "percentage": "share", "range": "minmax", "0-1": "minmax", "z": "zscore", "standard": "zscore",
                "equal_interval": "equal", "quantiles": "quantile"}

DEFAULT_CLASSES = 5
MAX_CLASSES = 9
DEFAULT_COUNT = 5
MAX_COUNT = 50
# The most squares a heatmap grid may have: the cells grow until it fits. A guess that keeps a
# heatmap of the default region under a second.
MAX_CELLS = 20_000
# A peak must be at least this share of the densest square, so a lone shape far away is not a peak.
PEAK_SHARE = 0.2
# Fields made here, which later steps and the colours read.
CLASS_KEY = "class"
DENSITY_KEY = "density per km²"
ROW_KEY = "row"
COLUMN_KEY = "column"
COUNT_KEY = "count"
NEAREST_KEY = "nearest"
DISTANCE_KEY = "distance m"
OVERLAP_KEY = "overlap km²"
# Light to dark, for classes of a number: the first n are spread over this list.
RAMP = ["#FFF5B8", "#FFE08A", "#FEC45C", "#FDA545", "#F7803A", "#E85A33", "#CC3A31", "#A3242E", "#721728"]
# The most fields listed when a field name is not found.
MAX_FIELDS_LISTED = 15


def text_param(params: dict, key: str) -> str:
    value = params.get(key)
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return str(value)
    return ""


def number_param(params: dict, key: str) -> float | None:
    value = params.get(key)
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        return number_of(value)
    return None


def method_of(params: dict, default: str) -> str:
    """The method the step asks for, with the model's other words for it read as the method."""
    method = text_param(params, "method").lower().replace(" ", "_")
    if not method:
        return default
    if method in METHOD_WORDS:
        return METHOD_WORDS[method]
    return method


def check(op: str, has_b: bool, params: dict, distance: float | None) -> None:
    """Refuse an operation that misses its second layer, its field, or a setting it needs.

    Raises:
        Refused: 400, with what is missing or wrong.
    """
    if op not in OPS:
        raise Refused(400, "Unknown operation " + repr(op) + ".")
    if op in NEEDS_B and not has_b:
        raise Refused(400, "The operation " + op + " needs two layers.")
    if op in NEEDS_FIELD and not text_param(params, "field"):
        raise Refused(400, "The operation " + op + " needs a \"field\": the attribute to work on. Ask for "
                      + "the layer's fields with the measure fields first.")
    if op in NEEDS_DISTANCE:
        if distance is None or distance <= 0 or distance > geoprocess.MAX_DISTANCE_M:
            raise Refused(400, "The operation " + op + " needs a \"distance\": the radius in metres, more than 0 "
                          + "and at most " + format(geoprocess.MAX_DISTANCE_M, ",") + ".")

    if op == "filter":
        compare = text_param(params, "compare")
        if compare not in COMPARES:
            raise Refused(400, "filter needs a \"compare\", one of " + " ".join(COMPARES) + ".")
        if not text_param(params, "value"):
            raise Refused(400, "filter needs a \"value\" to compare with.")
        if compare in NUMBER_COMPARES and number_param(params, "value") is None:
            raise Refused(400, "filter with " + compare + " needs a number as its value.")

    if op == "normalize" and method_of(params, "") not in NORMALIZE_METHODS:
        raise Refused(400, "normalize needs a \"method\", one of " + ", ".join(NORMALIZE_METHODS) + ".")

    if op == "rescale":
        has_range = number_param(params, "low") is not None and number_param(params, "high") is not None
        has_factor = number_param(params, "factor") is not None
        if not has_range and not has_factor:
            raise Refused(400, "rescale needs \"low\" and \"high\" (the new range) or a \"factor\" to multiply by.")
        if has_range and number_param(params, "low") >= number_param(params, "high"):
            raise Refused(400, "rescale needs a \"low\" smaller than its \"high\".")

    if op == "classify":
        if method_of(params, "equal") not in CLASSIFY_METHODS:
            raise Refused(400, "classify's \"method\" is one of " + ", ".join(CLASSIFY_METHODS) + ".")
        classes = number_param(params, "classes")
        if classes is not None and (classes < 2 or classes > MAX_CLASSES):
            raise Refused(400, "classify makes 2 to " + str(MAX_CLASSES) + " classes.")

    if op == "top":
        order = text_param(params, "order").lower()
        if order and order not in ORDERS:
            raise Refused(400, "top's \"order\" is highest or lowest.")
        count = number_param(params, "count")
        if count is not None and (count < 1 or count > MAX_COUNT):
            raise Refused(400, "top takes 1 to " + str(MAX_COUNT) + " shapes.")


def number_of(value) -> float | None:
    """A value as a number, or None. Text such as "120" or "120.5" counts; "n/a" and true do not."""
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        if math.isfinite(value):
            return float(value)
        return None
    if isinstance(value, str):
        try:
            number = float(value.strip())
        except ValueError:
            return None
        if math.isfinite(number):
            return number
    return None


def field_names(shapes: list[Shape]) -> list[str]:
    """Every attribute name the shapes have, in the order first met."""
    names = []
    for one in shapes:
        for key in one.properties:
            if key not in names:
                names.append(key)
    return names


def field_key(title: str, shapes: list[Shape], field: str) -> str:
    """The attribute's name as the shapes spell it, matched without capitals, spaces or underscores.

    Raises:
        Refused: 422 naming the fields the layer has.
    """
    wanted = squashed(field)
    names = field_names(shapes)
    for name in names:
        if squashed(name) == wanted:
            return name
    listed = ", ".join(names[:MAX_FIELDS_LISTED])
    if len(names) > MAX_FIELDS_LISTED:
        listed = listed + " and " + str(len(names) - MAX_FIELDS_LISTED) + " more"
    if not names:
        listed = "none"
    raise Refused(422, title + " has no field " + repr(field) + ". Its fields: " + listed + ".")


def squashed(text: str) -> str:
    return text.lower().replace(" ", "").replace("_", "")


def numbers_of(shapes: list[Shape], key: str) -> list[float]:
    """The field's values that are numbers, in the shapes' order, skipping the ones that are not."""
    numbers = []
    for one in shapes:
        number = number_of(one.properties.get(key))
        if number is not None:
            numbers.append(number)
    return numbers


def needs_numbers(title: str, key: str, numbers: list[float]) -> None:
    if not numbers:
        raise Refused(422, "The field " + key + " of " + title + " holds no numbers.")


def with_value(one: Shape, key: str, value) -> Shape:
    """A copy of the shape with one more attribute, so the layer it came from is not changed."""
    properties = dict(one.properties)
    properties[key] = value
    return Shape(one.geometry, one.name, properties)


def rounded(value: float) -> float:
    """A value rounded for reading: 4 significant figures, never more than 4 decimals."""
    if value == 0:
        return 0.0
    digits = 3 - int(math.floor(math.log10(abs(value))))
    digits = max(0, min(4, digits))
    return round(value, digits)


def number_words(value: float) -> str:
    """A number for reading: "2016" and "1540" as they are, "12,780" with a comma from 10,000 up."""
    separator = ""
    if abs(value) >= 10_000:
        separator = ","
    if value == int(value) and abs(value) < 1e15:
        return format(int(value), separator)
    return format(rounded(value), separator)


def shapes_words(count: int) -> str:
    return measure.shapes_words(count)


def passes(value, compare: str, wanted: str) -> bool:
    """Whether one attribute value passes the filter's test. Text is compared without capitals."""
    if value is None:
        return False
    number = number_of(value)
    wanted_number = number_of(wanted)
    if compare in NUMBER_COMPARES:
        if number is None:
            return False
        if compare == ">":
            return number > wanted_number
        if compare == ">=":
            return number >= wanted_number
        if compare == "<":
            return number < wanted_number
        return number <= wanted_number
    if compare == "contains":
        return wanted.lower() in str(value).lower()
    both_numbers = number is not None and wanted_number is not None
    if both_numbers:
        is_same = number == wanted_number
    else:
        is_same = str(value).strip().lower() == wanted.lower()
    if compare == "=":
        return is_same
    return not is_same


def run_filter(title: str, shapes: list[Shape], params: dict) -> dict:
    key = field_key(title, shapes, text_param(params, "field"))
    compare = text_param(params, "compare")
    wanted = text_param(params, "value")
    kept = []
    for one in shapes:
        if passes(one.properties.get(key), compare, wanted):
            kept.append(one)
    test = key + " " + compare + " " + wanted
    line = (str(len(kept)) + " of the " + str(len(shapes)) + " shapes of " + title + " have " + test
            + measure.names_text(measure.named(kept), len(kept)) + ".")
    return made(title + " where " + test, kept, len(kept), "shapes", line)


def touching(a_shapes: list[Shape], b_shapes: list[Shape]) -> list[bool]:
    """For each of a's shapes, whether it touches any of b's."""
    geometries = []
    for one in b_shapes:
        geometries.append(one.geometry)
    tree = shapely.STRtree(geometries)
    flags = []
    for one in a_shapes:
        hits = tree.query(one.geometry, predicate="intersects")
        flags.append(len(hits) > 0)
    return flags


def run_select(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    keep_inside = op == "select_inside"
    kept = []
    for one, touches in zip(a_shapes, touching(a_shapes, b_shapes)):
        if touches == keep_inside:
            kept.append(one)
    word = "outside"
    verb = "do not touch"
    if keep_inside:
        word = "in"
        verb = "touch"
    line = (str(len(kept)) + " of the " + str(len(a_shapes)) + " shapes of " + a_title + " " + verb + " " + b_title
            + ", kept whole" + measure.names_text(measure.named(kept), len(kept)) + ".")
    return made(a_title + " " + word + " " + b_title, kept, len(kept), "shapes", line)


def merged_properties(a_shape: Shape, a_title: str, b_shape: Shape, b_title: str) -> dict:
    """The data of both shapes in one, a's first, b's clashing keys named after b's layer."""
    properties = {}
    for key, value in a_shape.properties.items():
        geoprocess.add_value(properties, key, value, a_title)
    for key, value in b_shape.properties.items():
        geoprocess.add_value(properties, key, value, b_title)
    return properties


def pair_name(a_shape: Shape, b_shape: Shape) -> str:
    if a_shape.name and b_shape.name:
        return a_shape.name + " / " + b_shape.name
    if a_shape.name:
        return a_shape.name
    return b_shape.name


def overlapping_pairs(a_shapes: list[Shape], b_shapes: list[Shape]) -> list[tuple[Shape, Shape, object]]:
    """Every (a shape, b shape, the piece they share) where they share an area or a stretch of line."""
    geometries = []
    for one in b_shapes:
        geometries.append(one.geometry)
    tree = shapely.STRtree(geometries)
    pairs = []
    for a_shape in a_shapes:
        for b_index in tree.query(a_shape.geometry, predicate="intersects"):
            b_shape = b_shapes[int(b_index)]
            piece = a_shape.geometry.intersection(b_shape.geometry)
            if is_real_piece(piece):
                pairs.append((a_shape, b_shape, piece))
    return pairs


def is_real_piece(piece) -> bool:
    """A shared piece counts when it has an area of at least geoprocess.MIN_PIECE_M2, or a length."""
    if piece.is_empty:
        return False
    if piece.area > 0:
        return piece.area >= geoprocess.MIN_PIECE_M2
    return piece.length > 0


def run_overlay(a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    pairs = overlapping_pairs(a_shapes, b_shapes)
    pieces = []
    total_m2 = 0.0
    for a_shape, b_shape, piece in pairs:
        properties = merged_properties(a_shape, a_title, b_shape, b_title)
        properties[OVERLAP_KEY] = measure.km2(piece.area)
        total_m2 += piece.area
        pieces.append(Shape(piece, pair_name(a_shape, b_shape), properties))
    pieces.sort(key=overlap_of, reverse=True)
    value = measure.km2(total_m2)
    line = (str(len(pieces)) + " overlaps between " + a_title + " and " + b_title + ", " + format(value, ",.2f")
            + " km² in all, each holding the data of both" + biggest_pieces(pieces) + ".")
    return made(a_title + " overlaid with " + b_title, pieces, value, "km²", line)


def overlap_of(one: Shape) -> float:
    return one.properties.get(OVERLAP_KEY, 0.0)


def biggest_pieces(pieces: list[Shape]) -> str:
    """ "; biggest: A / B 12.3 km², C / D 4.5 km²", or "" when none are named."""
    parts = []
    for one in pieces[:3]:
        if one.name:
            parts.append(one.name + " " + format(overlap_of(one), ",.2f") + " km²")
    if not parts:
        return ""
    return "; biggest: " + ", ".join(parts)


def count_each(a_shapes: list[Shape], b_shapes: list[Shape]) -> tuple[list[Shape], int, int]:
    """Each shape of a with how many shapes of b touch it, most first; the total, and how many of a hold any."""
    geometries = []
    for one in b_shapes:
        geometries.append(one.geometry)
    tree = shapely.STRtree(geometries)
    counted = []
    total = 0
    holding = 0
    for one in a_shapes:
        count = len(tree.query(one.geometry, predicate="intersects"))
        total += count
        if count > 0:
            holding += 1
        counted.append(with_value(one, COUNT_KEY, count))
    counted.sort(key=count_of, reverse=True)
    return counted, total, holding


def run_count_in(a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    counted, total, holding = count_each(a_shapes, b_shapes)
    most = most_counted(counted)
    line = (str(total) + " shapes of " + b_title + " lie in " + str(holding) + " of the " + str(len(a_shapes))
            + " shapes of " + a_title + most + ". Each shape now has a field \"" + COUNT_KEY + "\".")
    result = made(b_title + " in each of " + a_title, counted, total, "shapes", line)
    result["planned"] = graded_types(counted, COUNT_KEY, DEFAULT_CLASSES, "equal")
    return result


def count_of(one: Shape) -> float:
    return one.properties.get(COUNT_KEY, 0)


def most_counted(counted: list[Shape]) -> str:
    parts = []
    for one in counted[:3]:
        if one.name and count_of(one) > 0:
            parts.append(one.name + " (" + str(count_of(one)) + ")")
    if not parts:
        return ""
    return "; most in " + ", ".join(parts)


def run_nearest(a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    """a's shapes with the nearest of b's shapes and how far, plus "lines": one line per shape of a, from it
    to the nearest point of its nearest shape of b, with the same data, so the joins show on the table."""
    geometries = []
    for one in b_shapes:
        geometries.append(one.geometry)
    tree = shapely.STRtree(geometries)
    pairs = []
    for one in a_shapes:
        b_index = int(tree.nearest(one.geometry))
        nearest = b_shapes[b_index]
        metres = round(one.geometry.distance(nearest.geometry))
        properties = dict(one.properties)
        properties[NEAREST_KEY] = nearest.name
        properties[DISTANCE_KEY] = metres
        joined_shape = Shape(one.geometry, one.name, properties)
        pairs.append((joined_shape, line_between(one.geometry, nearest.geometry)))
    pairs.sort(key=pair_distance)
    joined = []
    for joined_shape, _ in pairs:
        joined.append(joined_shape)
    closest = joined[0]
    furthest = joined[-1]
    planned = graded_types(joined, DISTANCE_KEY, DEFAULT_CLASSES, "quantile")
    # After graded_types, so each line carries its shape's class and gets its colour.
    lines = []
    for joined_shape, between in pairs:
        if between is not None:
            lines.append(Shape(between, joined_shape.name, dict(joined_shape.properties)))
    line = (a_title + ": each of its " + str(len(joined)) + " shapes now has the nearest shape of " + b_title
            + " and how far it is. Closest " + measure.distance_words(distance_of(closest)) + described(closest)
            + ", furthest " + measure.distance_words(distance_of(furthest)) + described(furthest) + "."
            + lines_words(len(lines)))
    result = made(a_title + " with the nearest of " + b_title, joined, distance_of(closest), "m", line)
    result["planned"] = planned
    result["lines"] = lines
    return result


def line_between(geometry, target) -> LineString | None:
    """The shortest line from a shape to a target shape, or None when they touch."""
    start, end = nearest_points(geometry, target)
    if start.equals(end):
        return None
    return LineString([start, end])


def pair_distance(pair: tuple) -> int:
    return distance_of(pair[0])


def lines_words(count: int) -> str:
    if count == 0:
        return ""
    if count == 1:
        return " A line joins it to its nearest, as its own layer."
    return " " + str(count) + " lines join each to its nearest, as their own layer."


def distance_of(one: Shape) -> int:
    return one.properties.get(DISTANCE_KEY, 0)


def described(one: Shape) -> str:
    """ " (A to B)" for a nearest-joined shape, or "" without names."""
    nearest = one.properties.get(NEAREST_KEY)
    if one.name and nearest:
        return " (" + one.name + " to " + str(nearest) + ")"
    return ""


def area_km2(one: Shape) -> float:
    return one.geometry.area / 1_000_000


def run_normalize(title: str, shapes: list[Shape], params: dict) -> dict:
    key = field_key(title, shapes, text_param(params, "field"))
    method = method_of(params, "")
    numbers = numbers_of(shapes, key)
    needs_numbers(title, key, numbers)
    total = sum(numbers)
    low = min(numbers)
    high = max(numbers)
    mean = total / len(numbers)
    spread = math.sqrt(sum((number - mean) ** 2 for number in numbers) / len(numbers))

    if method == "per_km2" and measure.parts_of(shapes, 2) is None:
        raise Refused(422, title + " has no areas, so " + key + " cannot be divided by area.")
    if method == "share" and total == 0:
        raise Refused(422, "The field " + key + " of " + title + " adds up to 0, so it has no shares.")

    new_key = key + NORMALIZE_SUFFIXES[method]
    normalized = []
    for one in shapes:
        number = number_of(one.properties.get(key))
        value = None
        if number is not None:
            value = normalized_value(method, number, one, total, low, high, mean, spread)
        normalized.append(with_value(one, new_key, value))

    line = (key + " of " + title + " " + NORMALIZE_WORDS[method] + ", as the new field \"" + new_key + "\": "
            + spread_words(numbers_of(normalized, new_key)) + ".")
    result = made(title + ", " + new_key, normalized, len(numbers_of(normalized, new_key)), "shapes", line)
    result["planned"] = graded_types(normalized, new_key, DEFAULT_CLASSES, "quantile")
    return result


NORMALIZE_SUFFIXES = {"per_km2": " per km²", "share": " % of total", "minmax": " 0 to 1", "zscore": " z-score"}
NORMALIZE_WORDS = {"per_km2": "divided by each shape's area", "share": "as a share of the total",
                   "minmax": "stretched to 0 to 1", "zscore": "as standard deviations from the mean"}


def normalized_value(method: str, number: float, one: Shape, total: float, low: float, high: float, mean: float,
                     spread: float) -> float | None:
    if method == "per_km2":
        area = area_km2(one)
        if area == 0:
            return None
        return rounded(number / area)
    if method == "share":
        return rounded(100 * number / total)
    if method == "minmax":
        if high == low:
            return 0.0
        return rounded((number - low) / (high - low))
    if spread == 0:
        return 0.0
    return rounded((number - mean) / spread)


def spread_words(numbers: list[float]) -> str:
    """ "from 0.12 to 45.6, middle value 3.4" for a field's numbers."""
    if not numbers:
        return "no numbers"
    ordered = sorted(numbers)
    middle = ordered[len(ordered) // 2]
    return ("from " + number_words(ordered[0]) + " to " + number_words(ordered[-1]) + ", middle value "
            + number_words(middle))


def run_rescale(title: str, shapes: list[Shape], params: dict) -> dict:
    key = field_key(title, shapes, text_param(params, "field"))
    numbers = numbers_of(shapes, key)
    needs_numbers(title, key, numbers)
    factor = number_param(params, "factor")
    new_low = number_param(params, "low")
    new_high = number_param(params, "high")
    low = min(numbers)
    high = max(numbers)

    use_range = new_low is not None and new_high is not None
    if use_range:
        new_key = key + " " + number_words(new_low) + " to " + number_words(new_high)
        how = "stretched from " + number_words(low) + "–" + number_words(high) + " to " + number_words(new_low) + "–" \
            + number_words(new_high)
    else:
        new_key = key + " × " + number_words(factor)
        how = "multiplied by " + number_words(factor)

    rescaled = []
    for one in shapes:
        number = number_of(one.properties.get(key))
        value = None
        if number is not None and use_range:
            value = rescaled_value(number, low, high, new_low, new_high)
        if number is not None and not use_range:
            value = rounded(number * factor)
        rescaled.append(with_value(one, new_key, value))

    line = key + " of " + title + " " + how + ", as the new field \"" + new_key + "\"."
    result = made(title + ", " + new_key, rescaled, len(numbers), "shapes", line)
    result["planned"] = graded_types(rescaled, new_key, DEFAULT_CLASSES, "equal")
    return result


def rescaled_value(number: float, low: float, high: float, new_low: float, new_high: float) -> float:
    if high == low:
        return new_low
    share = (number - low) / (high - low)
    return rounded(new_low + share * (new_high - new_low))


def run_log(title: str, shapes: list[Shape], params: dict) -> dict:
    key = field_key(title, shapes, text_param(params, "field"))
    numbers = numbers_of(shapes, key)
    needs_numbers(title, key, numbers)
    if min(numbers) < 0:
        raise Refused(422, "The field " + key + " of " + title + " has values below 0, which have no logarithm.")

    # log10(0) has no value, so a field with zeros is shifted by 1 first, and the sentence says so.
    shift = 0.0
    if min(numbers) == 0:
        shift = 1.0
    new_key = "log of " + key
    logged = []
    for one in shapes:
        number = number_of(one.properties.get(key))
        value = None
        if number is not None:
            value = rounded(math.log10(number + shift))
        logged.append(with_value(one, new_key, value))

    line = (key + " of " + title + " as a log10 scale in the new field \"" + new_key + "\": "
            + spread_words(numbers) + " became " + spread_words(numbers_of(logged, new_key)) + ".")
    if shift:
        line = line + " It has zeros, so 1 was added before taking the log."
    result = made(title + ", " + new_key, logged, len(numbers), "shapes", line)
    result["planned"] = graded_types(logged, new_key, DEFAULT_CLASSES, "equal")
    return result


def class_breaks(numbers: list[float], classes: int, method: str) -> list[float]:
    """The upper bound of each class, lowest first; the last is the highest value."""
    ordered = sorted(numbers)
    low = ordered[0]
    high = ordered[-1]
    breaks = []
    for number in range(1, classes + 1):
        if method == "quantile":
            index = math.ceil(number * len(ordered) / classes) - 1
            breaks.append(ordered[max(0, index)])
        else:
            breaks.append(low + (high - low) * number / classes)
    breaks[-1] = high
    return breaks


def class_of(number: float, breaks: list[float]) -> int:
    """1 for the lowest class; the first class whose upper bound the number does not pass."""
    for index, upper in enumerate(breaks):
        if number <= upper:
            return index + 1
    return len(breaks)


def ramp_colours(classes: int) -> list[str]:
    """classes colours spread evenly over RAMP, light to dark."""
    picked = []
    for index in range(classes):
        position = 0
        if classes > 1:
            position = round(index * (len(RAMP) - 1) / (classes - 1))
        picked.append(RAMP[position])
    return picked


def graded_types(shapes: list[Shape], key: str, classes: int, method: str) -> list[dict] | None:
    """Colour types for a number field, one per class, light to dark, and a "class" field on each shape.

    Changes the shapes' properties in place: each gets CLASS_KEY. Shapes with no number get the grey
    "Other" type that colours.type_for adds. Returns None when the field holds no numbers.
    """
    numbers = numbers_of(shapes, key)
    if not numbers:
        return None
    distinct = len(set(numbers))
    classes = max(1, min(classes, distinct))
    breaks = class_breaks(numbers, classes, method)
    for one in shapes:
        number = number_of(one.properties.get(key))
        if number is not None:
            one.properties[CLASS_KEY] = class_of(number, breaks)

    planned = []
    lower = min(numbers)
    for index, colour in enumerate(ramp_colours(classes)):
        upper = breaks[index]
        title = key + " " + number_words(lower) + " to " + number_words(upper)
        planned.append({"title": title, "condition": (CLASS_KEY, str(index + 1)),
                        "colours": colours.one_colour(colour, "class " + str(index + 1) + " of " + str(classes))})
        lower = upper
    return planned


def text_types(shapes: list[Shape], key: str) -> list[dict]:
    """Colour types for a text field: one spare colour per value, the most common first, the rest grey."""
    counts = {}
    for one in shapes:
        value = one.properties.get(key)
        if value is None:
            continue
        counts[str(value)] = counts.get(str(value), 0) + 1
    ordered = sorted(counts, key=counts.get, reverse=True)
    planned = []
    for index, value in enumerate(ordered[:len(colours.SPARE_COLOURS)]):
        colour = colours.SPARE_COLOURS[index]
        planned.append({"title": value, "condition": (key, value), "colours": colours.one_colour(colour, colours.FROM_SPARE)})
    return planned


def run_classify(title: str, shapes: list[Shape], params: dict) -> dict:
    key = field_key(title, shapes, text_param(params, "field"))
    method = method_of(params, "equal")
    classes = DEFAULT_CLASSES
    asked = number_param(params, "classes")
    if asked is not None:
        classes = int(asked)

    copied = []
    for one in shapes:
        copied.append(Shape(one.geometry, one.name, dict(one.properties)))

    numbers = numbers_of(copied, key)
    if numbers:
        planned = graded_types(copied, key, classes, method)
        names = []
        for planned_type in planned:
            names.append(planned_type["title"].replace(key + " ", "", 1))
        line = (title + " coloured by " + key + " in " + str(len(planned)) + " " + method + " classes, light to dark: "
                + "; ".join(names) + ".")
        result = made(title + " by " + key, copied, len(planned), "classes", line)
        result["planned"] = planned
        return result

    planned = text_types(copied, key)
    if not planned:
        raise Refused(422, "The field " + key + " of " + title + " is empty.")
    names = []
    for planned_type in planned:
        names.append(planned_type["title"])
    line = title + " coloured by " + key + ", one colour per value: " + ", ".join(names) + "."
    result = made(title + " by " + key, copied, len(planned), "classes", line)
    result["planned"] = planned
    return result


def point_of(one: Shape) -> tuple[float, float]:
    """Where a shape counts for a heatmap: itself for a point, else a point inside it."""
    point = one.geometry
    if shapely.get_dimensions(point) != 0 or point.geom_type != "Point":
        point = point.point_on_surface()
    return point.x, point.y


def grid_cell(region: list[float], radius: float) -> float:
    """The side of a heatmap square: half the radius, grown until the region holds at most MAX_CELLS."""
    cell = radius / 2
    width = region[2] - region[0]
    height = region[3] - region[1]
    while (width / cell) * (height / cell) > MAX_CELLS:
        cell = cell * 1.25
    return cell


def run_heatmap(title: str, shapes: list[Shape], radius: float, region: list[float]) -> dict:
    """A quartic kernel density on a square grid: each shape spreads a weight of 1 over a disc of the radius.

    The density of a square is that weight per km² at its centre, so a lone shape gives about
    3 / (π r²) at its own square, and the densest square is where most shapes lie close together.
    """
    cell = grid_cell(region, radius)
    columns = math.ceil((region[2] - region[0]) / cell)
    rows = math.ceil((region[3] - region[1]) / cell)
    density = numpy.zeros((rows, columns))
    centres_x = region[0] + (numpy.arange(columns) + 0.5) * cell
    centres_y = region[1] + (numpy.arange(rows) + 0.5) * cell
    reach = math.ceil(radius / cell)
    scale = 3 / (math.pi * radius * radius) * 1_000_000

    for one in shapes:
        x, y = point_of(one)
        column = int((x - region[0]) // cell)
        row = int((y - region[1]) // cell)
        first_row = max(0, row - reach)
        last_row = min(rows, row + reach + 1)
        first_column = max(0, column - reach)
        last_column = min(columns, column + reach + 1)
        if first_row >= last_row or first_column >= last_column:
            continue
        dx = centres_x[first_column:last_column] - x
        dy = centres_y[first_row:last_row] - y
        squared = (dy[:, None] ** 2 + dx[None, :] ** 2) / (radius * radius)
        weight = numpy.where(squared < 1, (1 - squared) ** 2, 0.0)
        density[first_row:last_row, first_column:last_column] += weight * scale

    squares = []
    for row in range(rows):
        for column in range(columns):
            value = float(density[row, column])
            if value <= 0:
                continue
            left = region[0] + column * cell
            bottom = region[1] + row * cell
            properties = {DENSITY_KEY: rounded(value), ROW_KEY: row, COLUMN_KEY: column}
            squares.append(Shape(box(left, bottom, left + cell, bottom + cell), "", properties))
    if not squares:
        raise Refused(422, "Nothing of " + title + " lies near enough the map's area for a heatmap.")

    highest = float(density.max())
    line = (title + " as a heatmap with a " + measure.distance_words(round(radius)) + " radius: " + str(len(squares))
            + " squares of " + measure.distance_words(round(cell)) + ", densest " + number_words(rounded(highest))
            + " shapes per km²" + densest_place(density, centres_x, centres_y, shapes) + ".")
    result = made("Heatmap of " + title, squares, rounded(highest), "per km²", line)
    result["planned"] = graded_types(squares, DENSITY_KEY, DEFAULT_CLASSES, "equal")
    return result


def densest_place(density, centres_x, centres_y, shapes: list[Shape]) -> str:
    """ ", around <the name of the shape nearest the densest square>", or "" when it has no name."""
    row, column = numpy.unravel_index(int(density.argmax()), density.shape)
    centre = Point(float(centres_x[column]), float(centres_y[row]))
    nearest = None
    nearest_m = 0.0
    for one in shapes:
        metres = one.geometry.distance(centre)
        if nearest is None or metres < nearest_m:
            nearest = one
            nearest_m = metres
    if nearest is None or not nearest.name:
        return ""
    return ", around " + nearest.name


def run_peaks(title: str, shapes: list[Shape], params: dict) -> dict:
    """The squares of a heatmap that are denser than all 8 around them, as points, densest first."""
    has_grid = bool(shapes) and DENSITY_KEY in shapes[0].properties and ROW_KEY in shapes[0].properties
    if not has_grid:
        raise Refused(422, "peaks works on a heatmap: make a heatmap of " + title + " first, in the same plan. "
                      + "For the highest values of a field, use top.")
    count = DEFAULT_COUNT
    asked = number_param(params, "count")
    if asked is not None:
        count = int(asked)

    by_place = {}
    highest = 0.0
    for one in shapes:
        read_grid_numbers(one)
        place = (one.properties[ROW_KEY], one.properties[COLUMN_KEY])
        by_place[place] = one
        highest = max(highest, one.properties[DENSITY_KEY])

    peaks = []
    for (row, column), one in by_place.items():
        value = one.properties[DENSITY_KEY]
        if value < PEAK_SHARE * highest:
            continue
        if is_highest_around(row, column, value, by_place):
            centre = one.geometry.centroid
            properties = {DENSITY_KEY: value, "rank": 0}
            peaks.append(Shape(centre, "", properties))
    peaks.sort(key=density_of, reverse=True)
    peaks = peaks[:count]
    for rank, one in enumerate(peaks, start=1):
        one.properties["rank"] = rank
        one.name = "Peak " + str(rank)

    values = []
    for one in peaks:
        values.append(number_words(density_of(one)))
    line = (str(len(peaks)) + " peaks in " + title + ", where it is denser than all around: " + ", ".join(values)
            + " per km².")
    return made("Peaks of " + title, peaks, len(peaks), "points", line)


def read_grid_numbers(one: Shape) -> None:
    """A heatmap read back from the table has its density, row and column as text; make them numbers again."""
    one.properties[DENSITY_KEY] = float(one.properties[DENSITY_KEY])
    one.properties[ROW_KEY] = int(float(one.properties[ROW_KEY]))
    one.properties[COLUMN_KEY] = int(float(one.properties[COLUMN_KEY]))


def density_of(one: Shape) -> float:
    return one.properties.get(DENSITY_KEY, 0.0)


def is_highest_around(row: int, column: int, value: float, by_place: dict) -> bool:
    """Whether no square around it is denser. A tie goes to the square met first (lower row, then column)."""
    for row_step in (-1, 0, 1):
        for column_step in (-1, 0, 1):
            if row_step == 0 and column_step == 0:
                continue
            other = by_place.get((row + row_step, column + column_step))
            if other is None:
                continue
            other_value = other.properties[DENSITY_KEY]
            if other_value > value:
                return False
            met_first = (row + row_step, column + column_step) < (row, column)
            if other_value == value and met_first:
                return False
    return True


def run_top(title: str, shapes: list[Shape], params: dict) -> dict:
    kept, key, order = top_shapes(title, shapes, params)
    line = "The " + str(len(kept)) + " shapes of " + title + " with the " + order + " " + key + ": " + top_text(kept, key) + "."
    return made(str(len(kept)) + " " + order + " " + key + " of " + title, kept, len(kept), "shapes", line)


def top_shapes(title: str, shapes: list[Shape], params: dict) -> tuple[list[Shape], str, str]:
    """The "count" shapes with the highest or lowest "field", that field's real name, and the order."""
    key = field_key(title, shapes, text_param(params, "field"))
    order = text_param(params, "order").lower()
    if not order:
        order = "highest"
    count = DEFAULT_COUNT
    asked = number_param(params, "count")
    if asked is not None:
        count = int(asked)

    with_numbers = []
    for one in shapes:
        if number_of(one.properties.get(key)) is not None:
            with_numbers.append(one)
    if not with_numbers:
        raise Refused(422, "The field " + key + " of " + title + " holds no numbers.")

    def value_of(one: Shape) -> float:
        return number_of(one.properties.get(key))

    with_numbers.sort(key=value_of, reverse=order == "highest")
    return with_numbers[:count], key, order


def top_text(kept: list[Shape], key: str) -> str:
    """ "Borssele 1 752, Rentel 309" for the shapes top kept."""
    parts = []
    for one in kept:
        name = one.name
        if not name:
            name = "unnamed"
        parts.append(name + " " + number_words(number_of(one.properties.get(key))))
    return ", ".join(parts)


MEASURE_OPS = ("fields", "stats", "pairs", "shape", "top", "count_in", "where", "share", "list")
# How many names "list" reads out at most; the rest are counted.
MAX_LISTED = 40
MEASURE_NEEDS_B = ("pairs", "count_in")
# The most attributes a shape answer lists.
MAX_SHAPE_FIELDS = 6
MAX_FIELDS = 25
MAX_EXAMPLES = 3
MAX_VALUES = 8
MAX_PAIRS = 8


def field_summary(shapes: list[Shape], key: str) -> str:
    """ "capacity (numbers 2 to 1,218)" or "status (Planned, Production, ...)" for one attribute."""
    numbers = numbers_of(shapes, key)
    if numbers and len(numbers) * 2 >= len(shapes):
        return key + " (numbers " + number_words(min(numbers)) + " to " + number_words(max(numbers)) + ")"
    examples = []
    for one in shapes:
        value = one.properties.get(key)
        if value is None or str(value).strip() == "":
            continue
        text = str(value)[:30]
        if text not in examples:
            examples.append(text)
        if len(examples) >= MAX_EXAMPLES:
            break
    if not examples:
        return key + " (empty)"
    return key + " (" + ", ".join(examples) + ")"


def answer_fields(title: str, shapes: list[Shape]) -> dict:
    names = field_names(shapes)
    if not names:
        return {"value": 0, "unit": "fields", "details": [], "line": title + " has no attributes, only shapes."}
    parts = []
    for key in names[:MAX_FIELDS]:
        parts.append(field_summary(shapes, key))
    line = title + " has " + str(len(names)) + " fields: " + "; ".join(parts)
    if len(names) > MAX_FIELDS:
        line = line + " and " + str(len(names) - MAX_FIELDS) + " more"
    return {"value": len(names), "unit": "fields", "details": names[:MAX_FIELDS], "line": line + "."}


def answer_stats(title: str, shapes: list[Shape], field: str) -> dict:
    if not field.strip():
        raise Refused(400, "The measure stats needs a \"field\". Ask for the layer's fields first.")
    key = field_key(title, shapes, field)
    numbers = numbers_of(shapes, key)
    if numbers:
        ordered = sorted(numbers)
        total = sum(numbers)
        mean = total / len(numbers)
        middle = ordered[len(ordered) // 2]
        line = (key + " of " + title + " over " + str(len(numbers)) + " shapes: lowest " + number_words(ordered[0])
                + ", middle " + number_words(middle) + ", mean " + number_words(rounded(mean)) + ", highest "
                + number_words(ordered[-1]) + ", total " + number_words(rounded(total)) + ".")
        working = ("n = shapes with a number in " + key + " = " + str(len(numbers)) + "\n"
                   + "total = all " + str(len(numbers)) + " values added up = " + number_words(rounded(total)) + "\n"
                   + "mean = total ÷ n = " + number_words(rounded(total)) + " ÷ " + str(len(numbers)) + " = "
                   + number_words(rounded(mean)) + "\n"
                   + "middle = the value halfway down the sorted list = " + number_words(middle))
        return {"value": rounded(mean), "unit": "mean", "details": [], "line": line, "working": working}

    counts = {}
    for one in shapes:
        value = one.properties.get(key)
        if value is None or str(value).strip() == "":
            continue
        counts[str(value)] = counts.get(str(value), 0) + 1
    if not counts:
        raise Refused(422, "The field " + key + " of " + title + " is empty.")
    ordered = sorted(counts, key=counts.get, reverse=True)
    parts = []
    for value in ordered[:MAX_VALUES]:
        parts.append(value + " " + str(counts[value]))
    line = key + " of " + title + ", " + str(len(counts)) + " different values: " + ", ".join(parts)
    if len(ordered) > MAX_VALUES:
        line = line + " and " + str(len(ordered) - MAX_VALUES) + " more"
    working = ("each value of " + key + " counted over the " + str(sum(counts.values())) + " shapes that have one; "
               + "shapes with it empty are left out")
    return {"value": len(counts), "unit": "values", "details": ordered[:MAX_VALUES], "line": line + ".",
            "working": working}


def answer_pairs(a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    pairs = overlapping_pairs(a_shapes, b_shapes)
    if not pairs:
        return {"value": 0, "unit": "pairs", "details": [],
                "line": "No shape of " + a_title + " overlaps a shape of " + b_title + " on the map's area."}

    def size_of(pair: tuple) -> float:
        return pair[2].area

    pairs.sort(key=size_of, reverse=True)
    parts = []
    details = []
    for a_shape, b_shape, piece in pairs[:MAX_PAIRS]:
        name = pair_name(a_shape, b_shape)
        if not name:
            name = "unnamed"
        if piece.area > 0:
            parts.append(name + " " + format(measure.km2(piece.area), ",.2f") + " km²")
        else:
            parts.append(name + " " + format(piece.length / 1000, ",.1f") + " km")
        details.append(name)
    line = (str(len(pairs)) + " overlapping pairs of " + a_title + " and " + b_title + ", biggest first: "
            + "; ".join(parts))
    if len(pairs) > MAX_PAIRS:
        line = line + " and " + str(len(pairs) - MAX_PAIRS) + " more"
    working = ("pair = one shape of " + a_title + " and one shape of " + b_title + " that share some area or line\n"
               + "size = area of the piece they share (km of line where only lines meet); " + str(len(pairs))
               + " pairs found, the biggest " + str(min(len(pairs), MAX_PAIRS)) + " named")
    return {"value": len(pairs), "unit": "pairs", "details": details, "line": line + ".", "working": working}


def answer_shape(title: str, shapes: list[Shape], wanted: str) -> dict:
    """One shape picked by its name: its size on the map and its first attributes."""
    matches = shapes_named(title, shapes, wanted, "shape")
    one = matches[0]
    if one.geometry.area > 0:
        value = measure.km2(one.geometry.area)
        unit = "km²"
        size = format(value, ",.2f") + " km² on the map's area"
    else:
        value = round(one.geometry.length / 1000, 1)
        unit = "km"
        size = format(value, ",.1f") + " km on the map's area"
    parts = []
    for key in list(one.properties)[:MAX_SHAPE_FIELDS]:
        parts.append(key + " " + str(one.properties[key])[:30])
    line = one.name + " (" + title + "): " + size
    if parts:
        line = line + "; " + ", ".join(parts)
    if len(matches) > 1:
        line = line + ". " + str(len(matches) - 1) + " more shapes have " + repr(wanted) + " in their name"
    working = ("size = " + one.name + "'s outline, cut to the map's area, measured = " + size
               + "\n(a shape cut at the map's edge counts only the part on the map; its attributes are for the whole shape)")
    return {"value": value, "unit": unit, "details": [one.name], "line": line + ".", "working": working}


def shapes_named(title: str, shapes: list[Shape], wanted: str, op: str) -> list[Shape]:
    """The shapes whose name holds wanted (any case), for shape and where.

    Raises:
        Refused: 400 without a name, 422 when no shape on the map's area has it, naming some that do exist.
    """
    if not wanted.strip():
        raise Refused(400, "The measure " + op + " needs a \"name\": which shape of " + title + ".")
    matches = []
    for one in shapes:
        if one.name and wanted.strip().lower() in one.name.lower():
            matches.append(one)
    if not matches:
        names = measure.named(shapes)
        raise Refused(422, "No shape of " + title + " on the map's area is called " + repr(wanted) + "."
                      + measure.names_text(names, len(shapes)).replace(": ", " Some of its shapes: ", 1))
    return matches


def side_of_map(x: float, y: float, region: list[float]) -> str:
    """Where a point lies on the map, in thirds: "the north-west", "the middle", "the south"."""
    width = region[2] - region[0]
    height = region[3] - region[1]
    across = ""
    if x < region[0] + width / 3:
        across = "west"
    elif x > region[2] - width / 3:
        across = "east"
    up = ""
    if y < region[1] + height / 3:
        up = "south"
    elif y > region[3] - height / 3:
        up = "north"
    if not up and not across:
        return "the middle"
    if up and across:
        return "the " + up + "-" + across
    return "the " + up + across


def answer_where(title: str, shapes: list[Shape], wanted: str, region: list[float]) -> dict:
    """Where one named shape is: which part of the map, and its centre in degrees."""
    matches = shapes_named(title, shapes, wanted, "where")
    one = matches[0]
    centre = one.full.representative_point()
    longitude, latitude = area.TO_DEGREES.transform(centre.x, centre.y)
    position = (area.degrees_words(latitude, "N", "S") + ", " + area.degrees_words(longitude, "E", "W"))
    line = one.name + " (" + title + ") lies in " + side_of_map(centre.x, centre.y, region) + " of the map, at " + position
    if not one.full.equals(one.geometry):
        line = line + "; it reaches past the map's edge"
    if len(matches) > 1:
        line = line + ". " + str(len(matches) - 1) + " more shapes have " + repr(wanted) + " in their name"
    working = ("centre = a point inside " + one.name + "'s whole outline, turned from EPSG:3035 into degrees = "
               + position + "\npart of the map = which third across and up the map that point is in")
    return {"value": None, "unit": "", "details": [one.name], "line": line + ".", "working": working}


def answer_share(title: str, shapes: list[Shape], region: list[float]) -> dict:
    """How much of the map's area a layer's areas cover, in percent."""
    areas = measure.parts_of(shapes, 2)
    if areas is None:
        raise Refused(422, title + " has no areas, only lines or points, so it covers no share of the map.")
    map_km2 = measure.km2((region[2] - region[0]) * (region[3] - region[1]))
    layer_km2 = measure.km2(areas.area)
    share = round(100 * layer_km2 / map_km2, 1)
    line = (title + " covers " + format(share, ".1f") + "% of the map's area: " + format(layer_km2, ",.2f")
            + " of " + format(map_km2, ",.0f") + " km², counting overlapping shapes once.")
    working = ("A = area of all shapes melted into one, cut to the map's area = " + format(layer_km2, ",.2f") + " km²\n"
               + "M = the map's area = " + format(map_km2, ",.0f") + " km²\nshare = A ÷ M × 100 = "
               + format(share, ".1f") + "%")
    return {"value": share, "unit": "%", "details": [], "line": line, "working": working}


def answer_list(title: str, shapes: list[Shape]) -> dict:
    """The names of a layer's shapes on the map, A to Z, each once, at most MAX_LISTED, with the unnamed counted."""
    names = []
    unnamed = 0
    for one in shapes:
        if not one.name:
            unnamed += 1
            continue
        if one.name not in names:
            names.append(one.name)
    names.sort(key=str.lower)
    if not names:
        raise Refused(422, "None of the " + str(len(shapes)) + " shapes of " + title + " on the map's area has a name.")
    shown = names[:MAX_LISTED]
    line = title + " has " + str(len(names)) + " named shapes on the map's area: " + ", ".join(shown)
    if len(names) > MAX_LISTED:
        line = line + " and " + str(len(names) - MAX_LISTED) + " more"
    if unnamed:
        line = line + "; " + str(unnamed) + " more have no name"
    working = "names = the distinct names of the shapes with any part on the map's area, A to Z"
    return {"value": len(names), "unit": "names", "details": shown[:measure.MAX_NAMED], "line": line + ".",
            "working": working}


def answer_top(title: str, shapes: list[Shape], params: dict) -> dict:
    kept, key, order = top_shapes(title, shapes, params)
    line = "The " + str(len(kept)) + " shapes of " + title + " with the " + order + " " + key + ": " + top_text(kept, key) + "."
    working = ("sorted the shapes that have a number in " + key + " from " + order + " down, and kept the first "
               + str(len(kept)))
    return {"value": len(kept), "unit": "shapes", "details": measure.named(kept), "line": line, "working": working}


def answer_count_in(a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape]) -> dict:
    counted, total, holding = count_each(a_shapes, b_shapes)
    line = (str(total) + " shapes of " + b_title + " lie in " + str(holding) + " of the " + str(len(a_shapes))
            + " shapes of " + a_title + most_counted(counted) + ".")
    working = ("for each shape of " + a_title + ": count the shapes of " + b_title + " that touch it\n"
               + "total = all counts added up = " + str(total) + " (a shape of " + b_title
               + " in two overlapping shapes is counted in both)")
    return {"value": total, "unit": "shapes", "details": measure.named(counted), "line": line, "working": working}


async def measure_layers(op: str, layer_a: dict, layer_b: dict | None, region: list[float], field: str,
                         params: dict | None = None) -> dict:
    """Download the layers and answer fields, stats, pairs, shape, top or count_in:
    {"op", "value", "unit", "line", "details", "working", "took_ms"}. params holds "name" for shape and "field",
    "order", "count" for top.

    Raises:
        Refused: For a missing second layer or field, a picture or group, or any reason above.
    """
    started = time.perf_counter()
    if op in MEASURE_NEEDS_B and layer_b is None:
        raise Refused(400, "The question " + op + " needs two layers.")
    a_title = measure.title_of(layer_a)
    a_shapes = measure.shapes_in_region(await measure.collection_of(layer_a, region), region)
    if not a_shapes:
        raise Refused(422, "Nothing of " + a_title + " lies on the map's area.")

    if params is None:
        params = {}
    if op == "fields":
        result = answer_fields(a_title, a_shapes)
    elif op == "stats":
        result = answer_stats(a_title, a_shapes, field)
    elif op == "shape":
        result = answer_shape(a_title, a_shapes, text_param(params, "name"))
    elif op == "top":
        top_params = dict(params)
        top_params["field"] = field
        result = answer_top(a_title, a_shapes, top_params)
    elif op == "where":
        result = answer_where(a_title, a_shapes, text_param(params, "name"), region)
    elif op == "share":
        result = answer_share(a_title, a_shapes, region)
    elif op == "list":
        result = answer_list(a_title, a_shapes)
    else:
        b_title = measure.title_of(layer_b)
        b_shapes = measure.shapes_in_region(await measure.collection_of(layer_b, region), region)
        if not b_shapes:
            raise Refused(422, "Nothing of " + b_title + " lies on the map's area.")
        if op == "count_in":
            result = answer_count_in(a_title, a_shapes, b_title, b_shapes)
        else:
            result = answer_pairs(a_title, a_shapes, b_title, b_shapes)
    result["op"] = op
    result["took_ms"] = round((time.perf_counter() - started) * 1000)
    return result


def made(title: str, shapes: list[Shape], value, unit: str, line: str) -> dict:
    return {"title": title, "shapes": shapes, "value": value, "unit": unit, "line": line,
            "details": measure.named(shapes), "planned": None}


def run(op: str, a_title: str, a_shapes: list[Shape], b_title: str, b_shapes: list[Shape], params: dict,
        distance: float | None, region: list[float]) -> dict:
    """Run one operation: {"title", "shapes", "value", "unit", "line", "details", "planned"}.

    Raises:
        Refused: 400 for a step that misses a setting, 422 when a layer has nothing on the map's area,
            lacks the field, or the result is empty.
    """
    check(op, bool(b_title), params, distance)
    if not a_shapes:
        raise Refused(422, "Nothing of " + a_title + " lies on the map's area.")
    if op in NEEDS_B and not b_shapes:
        raise Refused(422, "Nothing of " + b_title + " lies on the map's area.")

    if op == "filter":
        result = run_filter(a_title, a_shapes, params)
    elif op in ("select_inside", "select_outside"):
        result = run_select(op, a_title, a_shapes, b_title, b_shapes)
    elif op == "overlay":
        result = run_overlay(a_title, a_shapes, b_title, b_shapes)
    elif op == "count_in":
        result = run_count_in(a_title, a_shapes, b_title, b_shapes)
    elif op == "nearest":
        result = run_nearest(a_title, a_shapes, b_title, b_shapes)
    elif op == "normalize":
        result = run_normalize(a_title, a_shapes, params)
    elif op == "rescale":
        result = run_rescale(a_title, a_shapes, params)
    elif op == "log":
        result = run_log(a_title, a_shapes, params)
    elif op == "classify":
        result = run_classify(a_title, a_shapes, params)
    elif op == "heatmap":
        result = run_heatmap(a_title, a_shapes, distance, region)
    elif op == "peaks":
        result = run_peaks(a_title, a_shapes, params)
    else:
        result = run_top(a_title, a_shapes, params)

    result["shapes"] = geoprocess.cut_to_region(result["shapes"], region)
    if not result["shapes"]:
        raise Refused(422, "The operation " + op + " on " + a_title + " left nothing on the map's area. "
                      + result["line"])
    return result
