"""Tests for picture.py, the pieces of a picture layer, and for the zips Voice/layers.py writes.

The pictures are made here with Pillow. Downloading a picture is tested in test_download.py
and test_geoserver.py.
"""

import base64
import importlib.util
import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image

import picture
from testkit import COAST, png

# The raster entry fields of a config.json written by the Config Tool.
CONFIG_TOOL_FIELDS = {"name", "short", "data", "tags", "mapping", "types", "scale", "coordinate0", "coordinate1"}
CONFIG_TOOL_SCALE = {"min_value": 0, "max_value": 0, "interpolation": 0, "groups": []}
CABLES = {"name": "Cables", "short": "Cables", "tags": ["Line"], "types": [], "data": []}


def load_layers_script():
    """layers.py, the command line one folder up, loaded as a module."""
    path = Path(__file__).parents[1] / "layers.py"
    spec = importlib.util.spec_from_file_location("layers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def dot_picture() -> Image.Image:
    image = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    image.putpixel((3, 4), (200, 30, 30, 255))
    return image


def picture_answer() -> dict:
    key = picture.raster_key({"source": "emodnet", "name": "emodnet:mean_multicolour"})
    return {
        "kind": "picture",
        "region": COAST,
        "layer": picture.raster_entry("Mean depth", key, COAST),
        "png_base64": base64.b64encode(png(dot_picture())).decode("ascii"),
    }


def shapes_answer(entry: dict, region: list[float] = COAST) -> dict:
    return {"kind": "shapes", "region": region, "layer": entry}


def read_zip(path: Path, stored_name: str | None = None) -> tuple[dict, bytes | None]:
    with zipfile.ZipFile(path) as archive:
        config = json.loads(archive.read("config.json"))
        stored = None
        if stored_name is not None:
            stored = archive.read(stored_name)
    return config["datamodel"], stored


@pytest.mark.parametrize("region, size", [
    (COAST, (1024, 936)),
    ([0, 0, 100, 200], (512, 1024)),
])
def test_picture_size_keeps_region_shape(region, size):
    assert picture.picture_size(region) == size


@pytest.mark.parametrize("layer, key", [
    ({"source": "emodnet", "name": "emodnet:mean_multicolour"}, "emodnet_mean_multicolour"),
    ({"source": "emodnet", "name": "routedensity_01"}, "emodnet_routedensity_01"),
    ({"source": "emodnet", "name": "a.b-c"}, "emodnet_a_b_c"),
    ({"source": "geoserver", "name": "northsee:NS_Bathymetry_Raster"}, "geoserver_NS_Bathymetry_Raster"),
])
def test_raster_key(layer, key):
    """No workspace and no dots: AugGIS keys a picture by its file name up to the first dot."""
    assert picture.raster_key(layer) == key


@pytest.mark.parametrize("image, empty", [
    (Image.new("RGBA", (8, 8), (0, 0, 0, 0)), True),
    (dot_picture(), False),
    (Image.new("RGB", (8, 8), (255, 255, 255)), False),
    (Image.new("P", (8, 8), 0), False),
], ids=["see-through", "one visible pixel", "no alpha", "palette"])
def test_is_empty(image, empty):
    assert picture.is_empty(png(image)) == empty


def test_raster_entry_has_config_tool_fields():
    entry = picture.raster_entry("Mean depth in multi colour", "emodnet_mean_multicolour", COAST)
    assert set(entry) == CONFIG_TOOL_FIELDS
    assert entry["scale"] == CONFIG_TOOL_SCALE
    assert entry["name"] == "Mean depth in multi colour (EMODnet)"
    assert entry["short"] == entry["name"]
    assert entry["data"] == "Rastermaps/emodnet_mean_multicolour.png"
    assert entry["tags"] == ["Raster"]
    assert entry["coordinate0"] == [COAST[0], COAST[1]]
    assert entry["coordinate1"] == [COAST[2], COAST[3]]


def test_write_zip(tmp_path):
    layers = load_layers_script()
    answer = picture_answer()
    layers.write_zip(str(tmp_path / "picture.zip"), answer)
    datamodel, stored = read_zip(tmp_path / "picture.zip", answer["layer"]["data"])
    assert datamodel["raster_layers"] == [answer["layer"]]
    assert datamodel["vector_layers"] == []
    assert stored == base64.b64decode(answer["png_base64"])

    group_answer = {"kind": "group", "region": COAST, "layer": CABLES}
    layers.write_zip(str(tmp_path / "shapes.zip"), group_answer)
    datamodel, _ = read_zip(tmp_path / "shapes.zip")
    assert datamodel["vector_layers"] == [CABLES]
    assert datamodel["raster_layers"] == []


def test_add_to_zip_keeps_what_is_there(tmp_path):
    layers = load_layers_script()
    path = str(tmp_path / "colours.zip")
    answer = picture_answer()
    more_cables = dict(CABLES, name="More cables", short="More cables")

    assert layers.add_to_zip(path, shapes_answer(CABLES)) == 1
    assert layers.add_to_zip(path, answer) == 2
    assert layers.add_to_zip(path, shapes_answer(more_cables)) == 3

    datamodel, stored = read_zip(tmp_path / "colours.zip", answer["layer"]["data"])
    assert datamodel["vector_layers"] == [CABLES, more_cables]
    assert datamodel["raster_layers"] == [answer["layer"]]
    assert stored == base64.b64decode(answer["png_base64"])


@pytest.mark.parametrize("second, word", [
    (shapes_answer(dict(CABLES, name="Other"), [0.0, 0.0, 100.0, 100.0]), "region"),
    (shapes_answer(CABLES), "already holds"),
], ids=["other region", "same name"])
def test_add_to_zip_refused(tmp_path, second, word):
    layers = load_layers_script()
    path = str(tmp_path / "colours.zip")
    layers.add_to_zip(path, shapes_answer(CABLES))
    with pytest.raises(layers.ZipRefused) as refused:
        layers.add_to_zip(path, second)
    assert word in str(refused.value)


def test_out_writes_entry_and_png_beside_it(tmp_path):
    layers = load_layers_script()
    answer = picture_answer()
    out = tmp_path / "depth.json"
    layers.write_out(str(out), answer)
    assert json.loads(out.read_text(encoding="utf-8")) == answer["layer"]
    assert (tmp_path / "depth.png").read_bytes() == base64.b64decode(answer["png_base64"])
