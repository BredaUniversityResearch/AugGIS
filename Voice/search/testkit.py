"""Shared helpers for the search service's tests. No test here asks a real server.

    python -m pytest Voice/search

Shapes are in metres (EPSG:3035), so a 1,000 m square is 1 km².
"""

import io
import json
from pathlib import Path

from PIL import Image

import measure

DATA = Path(__file__).parent / "test_data"

BOX = [0.0, 0.0, 10_000.0, 10_000.0]
COAST = [3797132.0, 3137432.0, 3965925.0, 3291676.0]


def saved(name: str) -> dict:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def rules(name: str) -> list[dict]:
    """The rules of the first layer in a saved legend."""
    return saved(name)["Legend"][0]["rules"]


def png(image: Image.Image) -> bytes:
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def square(x: float, y: float, side: float, name: str = "") -> dict:
    ring = [[x, y], [x + side, y], [x + side, y + side], [x, y + side], [x, y]]
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def line(points: list[list[float]], name: str = "") -> dict:
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "LineString", "coordinates": points}}


def point(x: float, y: float, name: str = "") -> dict:
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Point", "coordinates": [x, y]}}


def shapes(*features, region: list[float] = BOX) -> list:
    return measure.shapes_in_region({"type": "FeatureCollection", "features": list(features)}, region)


def is_point(value) -> bool:
    if not isinstance(value, list) or len(value) != 2:
        return False
    return all(isinstance(number, (int, float)) for number in value)


def assert_auggis_can_load(entry: dict) -> None:
    """The rules a vector layer entry must keep for AugGIS to load and draw it.

    ALayer.Validate drops a layer without "short" or "tags". The display methods pick a
    layer by its geometry tag, so it needs exactly one of Polygon, Line, Point.
    ADisplayMethod reads types[object.types[0]] without checking the index. VectorObject
    reads "metadata", not "meta", and loops over "gaps" without checking for null.
    """
    assert entry["name"]
    assert entry["short"]
    geometry_tags = []
    for tag in entry["tags"]:
        if tag in ("Polygon", "Line", "Point"):
            geometry_tags.append(tag)
    assert len(geometry_tags) == 1
    assert entry["types"]
    assert entry["data"]

    for index, type_entry in enumerate(entry["types"]):
        assert type_entry["value"] == index
        for field in ("polygonColor", "lineColor", "pointColor"):
            colour = type_entry[field]
            assert colour.startswith("#")
            assert len(colour) == 9
            int(colour[1:], 16)

    for vector_object in entry["data"]:
        assert set(vector_object) == {"points", "gaps", "types", "metadata"}
        assert vector_object["points"]
        assert all(is_point(one) for one in vector_object["points"])
        assert isinstance(vector_object["gaps"], list)
        for gap in vector_object["gaps"]:
            assert all(is_point(one) for one in gap)
        assert 0 <= vector_object["types"][0] < len(entry["types"])
        assert isinstance(vector_object["metadata"], dict)
        if geometry_tags == ["Point"]:
            assert len(vector_object["points"]) == 1

    json.dumps(entry)
