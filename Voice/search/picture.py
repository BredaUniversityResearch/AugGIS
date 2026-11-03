"""The pieces of a picture layer: its size, its key, the empty check and its raster entry.

Some layers come only as pictures (WMS), such as EMODnet's route and vessel densities and
the bathymetry: the server draws them, and there are no shapes behind them. A shape layer or
a group can be asked as a picture too (as_picture), which keeps the server's own colours
where the shape download can only give one colour per rule or per member.

The picture is one WMS GetMap of exactly the region (fetch.get_picture), LONG_EDGE pixels on
its longer side. The entry is the raster layer shape of config.json:

    {"name", "short", "data": "Rastermaps/<key>.png", "tags": ["Raster"], "mapping": [],
     "types": [], "scale": {...}, "coordinate0": [minx, miny], "coordinate1": [maxx, maxy]}

AugGIS finds the picture by its file name up to the first dot, so the key has no dots, and
shows the PNG's own colours on a flat quad over the region (the "Raster Quad" display).

Nothing here asks a server: download.fetch_picture asks for the picture and uses these.
"""

import io
import re

from PIL import Image

import convert

# The long edge of the picture in pixels. The short edge follows the region's shape.
LONG_EDGE = 1024

NOT_A_LETTER = re.compile(r"[^A-Za-z0-9_]")

# What a picture's key starts with, so two sources with the same layer name do not clash.
KEY_PREFIXES = {"emodnet": "emodnet_", "geoserver": "geoserver_"}


def picture_size(region: list[float]) -> tuple[int, int]:
    """The picture's width and height: LONG_EDGE on the region's longer side, the other in proportion."""
    width = region[2] - region[0]
    height = region[3] - region[1]
    if width >= height:
        return LONG_EDGE, max(1, round(LONG_EDGE * height / width))
    return max(1, round(LONG_EDGE * width / height)), LONG_EDGE


def raster_key(layer: dict) -> str:
    """The picture's name in the zip, without ".png": "emodnet_mean_multicolour", "geoserver_NS_Bathymetry_Raster".

    AugGIS keys a picture by its file name up to the first dot, and two pictures with the
    same key stop the config loading, so the key keeps only letters, digits and underscores.
    """
    bare_name = layer["name"].split(":")[-1]
    return KEY_PREFIXES[layer["source"]] + NOT_A_LETTER.sub("_", bare_name)


def is_empty(png: bytes) -> bool:
    """Whether every pixel of a picture is fully see-through, which is how WMS draws "nothing here"."""
    with Image.open(io.BytesIO(png)) as image:
        alpha = image.convert("RGBA").getchannel("A")
        highest = alpha.getextrema()[1]
    return highest == 0


def raster_entry(title: str, key: str, region: list[float], source: str = "emodnet") -> dict:
    """The raster layer entry for a picture, with the fields and defaults the Config Tool writes."""
    name = convert.layer_name(title, source)
    return {
        "name": name,
        "short": name,
        "data": "Rastermaps/" + key + ".png",
        "tags": ["Raster"],
        "mapping": [],
        "types": [],
        "scale": {"min_value": 0, "max_value": 0, "interpolation": 0, "groups": []},
        "coordinate0": [region[0], region[1]],
        "coordinate1": [region[2], region[3]],
    }
