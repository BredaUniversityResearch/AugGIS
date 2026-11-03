"""Tests for picture.py, the pieces of a picture layer, and for the picture zip layers.py writes.

    python -m pytest Voice/search

The pictures are made here with Pillow, so no server is asked. Downloading a picture is
tested in test_emodnet.py and test_geoserver.py.
"""

import base64
import importlib.util
import io
import json
import zipfile
from pathlib import Path

from PIL import Image

import picture

REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]
REAL_CONFIG = (Path(__file__).parents[3] / "SessionWork" / "config" / "config-online.zip")


def png(image: Image.Image) -> bytes:
    data = io.BytesIO()
    image.save(data, format="PNG")
    return data.getvalue()


def test_the_picture_keeps_the_regions_shape_with_a_long_edge_of_1024():
    assert picture.picture_size(REGION) == (1024, 936)
    assert picture.picture_size([0, 0, 100, 200]) == (512, 1024)


def test_the_key_has_no_workspace_and_no_dots():
    assert picture.raster_key({"source": "emodnet", "name": "emodnet:mean_multicolour"}) == "emodnet_mean_multicolour"
    assert picture.raster_key({"source": "emodnet", "name": "routedensity_01"}) == "emodnet_routedensity_01"
    assert picture.raster_key({"source": "emodnet", "name": "a.b-c"}) == "emodnet_a_b_c"
    assert picture.raster_key({"source": "geoserver", "name": "northsee:NS_Bathymetry_Raster"}) == "geoserver_NS_Bathymetry_Raster"


def test_a_fully_see_through_picture_is_empty():
    assert picture.is_empty(png(Image.new("RGBA", (8, 8), (0, 0, 0, 0))))


def test_one_visible_pixel_is_not_empty():
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((3, 4), (200, 30, 30, 255))
    assert not picture.is_empty(png(image))


def test_a_picture_without_see_through_pixels_is_not_empty():
    assert not picture.is_empty(png(Image.new("RGB", (8, 8), (255, 255, 255))))
    palette = Image.new("P", (8, 8), 0)
    assert not picture.is_empty(png(palette))


def test_the_raster_entry_has_the_fields_the_config_tool_writes():
    entry = picture.raster_entry("Mean depth in multi colour", "emodnet_mean_multicolour", REGION)
    assert entry["name"] == "Mean depth in multi colour (EMODnet)"
    assert entry["short"] == entry["name"]
    assert entry["data"] == "Rastermaps/emodnet_mean_multicolour.png"
    assert entry["tags"] == ["Raster"]
    assert entry["coordinate0"] == [REGION[0], REGION[1]]
    assert entry["coordinate1"] == [REGION[2], REGION[3]]


def test_the_raster_entry_has_the_same_fields_as_a_real_config():
    if not REAL_CONFIG.exists():
        return
    with zipfile.ZipFile(REAL_CONFIG) as archive:
        config = json.loads(archive.read("config.json"))
    real = config["datamodel"]["raster_layers"][0]
    entry = picture.raster_entry("Sea depth", "emodnet_x", REGION)
    assert set(entry) == set(real)
    assert entry["scale"] == real["scale"]


def load_layers_script():
    """layers.py, the command line one folder up, loaded as a module."""
    path = Path(__file__).parents[1] / "layers.py"
    spec = importlib.util.spec_from_file_location("layers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def picture_answer() -> dict:
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((1, 1), (10, 20, 30, 255))
    key = picture.raster_key({"source": "emodnet", "name": "emodnet:mean_multicolour"})
    return {
        "kind": "picture",
        "region": REGION,
        "layer": picture.raster_entry("Mean depth", key, REGION),
        "png_base64": base64.b64encode(png(image)).decode("ascii"),
    }


def test_a_picture_zip_holds_the_png_where_its_entry_says_and_auggis_finds_it_by_key(tmp_path):
    layers = load_layers_script()
    answer = picture_answer()
    path = tmp_path / "picture.zip"
    layers.write_zip(str(path), answer)

    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        config = json.loads(archive.read("config.json"))
        stored = archive.read(answer["layer"]["data"])
    assert answer["layer"]["data"] in names
    assert config["datamodel"]["raster_layers"] == [answer["layer"]]
    assert config["datamodel"]["vector_layers"] == []
    assert stored == base64.b64decode(answer["png_base64"])

    # ZipUtil keys a picture by its file name up to the first dot, and RasterLayer looks it
    # up the same way from "data", so both must give the same key.
    file_name = answer["layer"]["data"].split("/")[-1]
    assert file_name.split(".")[0] == picture.raster_key({"source": "emodnet", "name": "emodnet:mean_multicolour"})
    assert file_name.count(".") == 1


def test_a_shape_zip_has_no_raster_layers(tmp_path):
    layers = load_layers_script()
    entry = {"name": "x", "short": "x", "tags": ["Line"], "types": [], "data": []}
    path = tmp_path / "shapes.zip"
    layers.write_zip(str(path), {"kind": "group", "region": REGION, "layer": entry})
    with zipfile.ZipFile(path) as archive:
        config = json.loads(archive.read("config.json"))
    assert config["datamodel"]["vector_layers"] == [entry]
    assert config["datamodel"]["raster_layers"] == []


def test_add_to_zip_starts_a_zip_then_adds_shapes_and_a_picture_to_it(tmp_path):
    layers = load_layers_script()
    lines = {"name": "Cables", "short": "Cables", "tags": ["Line"], "types": [], "data": []}
    path = tmp_path / "colours.zip"

    assert layers.add_to_zip(str(path), {"kind": "shapes", "region": REGION, "layer": lines}) == 1
    answer = picture_answer()
    assert layers.add_to_zip(str(path), answer) == 2

    with zipfile.ZipFile(path) as archive:
        config = json.loads(archive.read("config.json"))
        stored = archive.read(answer["layer"]["data"])
    assert config["datamodel"]["vector_layers"] == [lines]
    assert config["datamodel"]["raster_layers"] == [answer["layer"]]
    assert stored == base64.b64decode(answer["png_base64"])


def test_add_to_zip_keeps_earlier_pictures(tmp_path):
    layers = load_layers_script()
    path = tmp_path / "colours.zip"
    first = picture_answer()
    layers.add_to_zip(str(path), first)
    lines = {"name": "Cables", "short": "Cables", "tags": ["Line"], "types": [], "data": []}
    layers.add_to_zip(str(path), {"kind": "shapes", "region": REGION, "layer": lines})
    with zipfile.ZipFile(path) as archive:
        assert archive.read(first["layer"]["data"]) == base64.b64decode(first["png_base64"])


def test_add_to_zip_refuses_another_region_and_a_second_layer_of_the_same_name(tmp_path):
    layers = load_layers_script()
    path = tmp_path / "colours.zip"
    lines = {"name": "Cables", "short": "Cables", "tags": ["Line"], "types": [], "data": []}
    layers.add_to_zip(str(path), {"kind": "shapes", "region": REGION, "layer": lines})

    other_region = [0.0, 0.0, 100.0, 100.0]
    try:
        layers.add_to_zip(str(path), {"kind": "shapes", "region": other_region, "layer": dict(lines, name="Other")})
        assert False, "another region was accepted"
    except layers.ZipRefused as error:
        assert "region" in str(error)

    try:
        layers.add_to_zip(str(path), {"kind": "shapes", "region": REGION, "layer": lines})
        assert False, "a second layer of the same name was accepted"
    except layers.ZipRefused as error:
        assert "already holds" in str(error)


def test_out_writes_the_entry_and_the_png_beside_it(tmp_path):
    layers = load_layers_script()
    answer = picture_answer()
    out = tmp_path / "depth.json"
    layers.write_out(str(out), answer)
    assert json.loads(out.read_text(encoding="utf-8")) == answer["layer"]
    assert (tmp_path / "depth.png").read_bytes() == base64.b64decode(answer["png_base64"])
