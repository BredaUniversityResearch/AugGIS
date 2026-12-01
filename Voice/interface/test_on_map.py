import on_map

POLYGONS = {
    "name": "Wind Farms (EMODnet)",
    "short": "Wind Farms (EMODnet)",
    "tags": ["Polygon"],
    "types": [{"name": "Production"}, {"name": "Planned"}],
    "data": [
        {"points": [[0, 0], [10, 0], [10, 10]], "gaps": [[[2, 2], [3, 2], [3, 3]]], "types": [1],
         "metadata": {"NAME": "Borssele"}},
        {"points": [[20, 20], [30, 20], [30, 30], [20, 20]], "gaps": [], "types": [0], "metadata": {}},
    ],
}


def test_polygons_become_closed_rings_with_holes():
    collection = on_map.to_geojson(POLYGONS)
    first = collection["features"][0]["geometry"]
    assert first["type"] == "Polygon"
    assert first["coordinates"][0] == [[0, 0], [10, 0], [10, 10], [0, 0]]
    assert first["coordinates"][1] == [[2, 2], [3, 2], [3, 3], [2, 2]]
    second = collection["features"][1]["geometry"]
    assert second["coordinates"][0] == [[20, 20], [30, 20], [30, 30], [20, 20]]


def test_type_name_and_metadata_go_into_properties():
    collection = on_map.to_geojson(POLYGONS)
    assert collection["features"][0]["properties"] == {"NAME": "Borssele", "auggis_type": "Planned"}
    assert collection["features"][1]["properties"] == {"auggis_type": "Production"}


def test_lines_and_points():
    lines = {"name": "Cables", "tags": ["Line"], "types": [], "data": [{"points": [[0, 0], [5, 5]], "types": [0]}]}
    points = {"name": "Wrecks", "tags": ["Point"], "types": [], "data": [{"points": [[7, 8]], "types": [0]}]}
    assert on_map.to_geojson(lines)["features"][0]["geometry"] == {"type": "LineString", "coordinates": [[0, 0], [5, 5]]}
    point = on_map.to_geojson(points)["features"][0]
    assert point["geometry"] == {"type": "Point", "coordinates": [7, 8]}
    assert point["properties"]["auggis_type"] == "Wrecks"


def test_objects_without_points_and_text_metadata_are_handled():
    entry = {"name": "Odd", "tags": ["Polygon"], "types": [],
             "data": [{"points": [], "types": [0]}, {"points": [[0, 0], [1, 0], [1, 1]], "metadata": "not a dict"}]}
    collection = on_map.to_geojson(entry)
    assert len(collection["features"]) == 1
    assert collection["features"][0]["properties"] == {"auggis_type": "Odd"}
