"""Download one EMODnet layer for a region, as an AugGIS layer entry.

EMODnet needs no login, and its layer list already says what each layer is ("kind"), so
download_layer picks the way to download it from that:

    "picture", or as_picture   a PNG of the region and its raster entry (download_picture)
    "group"                    every member with shapes, merged into one entry (download_group)
    "shapes"                   the shapes and the legend, one vector entry (download_shape_layer)

    await download_layer(windfarmspoly, region, False, by_server)
    -> {"kind": "shapes", "layer": {...}, "title": "Wind Farms (Polygons)", "objects": 51, ...}

A group's members are found from its legend (one entry per member) and looked up in the
layer list on the group's own server. The downloading itself is shared with the team
GeoServer, in download.py; a team GeoServer layer is refused here, because it needs the
login and goes through geoserver.py.

Nothing is kept: every call asks EMODnet again.
"""

import time

import httpx

import download
import fetch
from group import AS_PICTURE_HINT, legend_members, member_layer, skipped_list, why_not_shapes
from refused import Refused


def refuse_geoserver(layer: dict, title: str) -> None:
    """Refuse a team GeoServer layer here: it needs the login, so it goes through geoserver.download_layer."""
    if layer["source"] != "emodnet":
        raise Refused(422, title + " is on the team GeoServer, which geoserver.download_layer downloads.")


async def download_shape_layer(layer: dict, region: list[float]) -> dict:
    """Download one catalogue layer for a region and turn it into an AugGIS vector layer entry.

    Nothing is kept: every call asks EMODnet again.

    Args:
        layer: The layer's catalogue entry.
        region: [minx, miny, maxx, maxy] in EPSG:3035.

    Returns:
        build_entry's answer plus "kind" ("shapes"), "title", "matched" and "timings_ms".

    Raises:
        Refused: For a layer that is not shapes, a region with nothing in it, or EMODnet failing.
            A group goes to download_group and a picture to download_picture instead.
    """
    started = time.perf_counter()
    title = layer["spoken"]

    refuse_geoserver(layer, title)
    kind = layer.get("kind", "unknown")
    if kind == "unknown":
        raise Refused(422, title + ": its server did not list its shapes when the layer list was loaded, "
                      + "so it cannot be downloaded until the search service restarts.")
    if kind != "shapes":
        raise Refused(422, title + " is a " + kind + ", not a shape layer.")

    async with httpx.AsyncClient(timeout=fetch.TIMEOUT, follow_redirects=True) as client:
        return await download.download_shapes(client, layer, title, region, started)


async def download_group(group: dict, region: list[float], layers_by_server: dict) -> dict:
    """Download every member of a layer group that has shapes, and merge them into one entry.

    Nothing is kept: every call asks EMODnet again.

    Args:
        group: The group's catalogue entry.
        region: [minx, miny, maxx, maxy] in EPSG:3035.
        layers_by_server: The catalogue keyed by (server address, layer name), to look the
            members up in.

    Returns:
        build_group_entry's answer plus "kind" ("group"), "title", "matched", "skipped_members"
        ([{"name", "title", "reason"}]) and "timings_ms".

    Raises:
        Refused: When the legend does not list the members, none of them has shapes, every
            download failed, or nothing lies in the region.
    """
    started = time.perf_counter()
    title = group["spoken"]
    refuse_geoserver(group, title)

    async with httpx.AsyncClient(timeout=fetch.TIMEOUT, follow_redirects=True) as client:
        legend = await fetch.get_legend(client, group)
        if legend is None:
            raise Refused(502, "EMODnet did not send the list of layers in " + title + "; try again in a minute. "
                          + AS_PICTURE_HINT)
        members = legend_members(group, legend)
        if not members:
            raise Refused(422, title + " is a group, but its legend lists no layers in it. " + AS_PICTURE_HINT)

        to_fetch = []
        skipped_members = []
        for member in members:
            found = member_layer(group, member["name"], layers_by_server)
            reason = why_not_shapes(found)
            if reason is None:
                member["layer"] = found
                member["title"] = found["spoken"]
                to_fetch.append(member)
            else:
                skipped_members.append({"name": member["name"], "title": member["title"], "reason": reason})
        if not to_fetch:
            raise Refused(422, "None of the " + str(len(members)) + " layers in " + title
                          + " can be downloaded as shapes: " + skipped_list(skipped_members) + ". "
                          + AS_PICTURE_HINT)

        return await download.download_members(client, title, to_fetch, skipped_members, region, "emodnet", started)


async def download_picture(layer: dict, region: list[float]) -> dict:
    """Download one catalogue layer for a region as a PNG, with its AugGIS raster layer entry.

    The PNG goes back inside the JSON answer as base64 text, so one answer holds the whole
    layer and the helper keeps nothing between calls.

    Args:
        layer: The layer's catalogue entry, of any kind.
        region: [minx, miny, maxx, maxy] in EPSG:3035.

    Returns:
        {"kind": "picture", "layer": the raster entry, "title", "key", "width", "height",
         "bytes", "png_base64", "timings_ms"}

    Raises:
        Refused: For a team GeoServer layer, a picture with nothing on it, or EMODnet failing.
    """
    started = time.perf_counter()
    title = layer["spoken"]
    refuse_geoserver(layer, title)

    async with httpx.AsyncClient(timeout=fetch.TIMEOUT, follow_redirects=True) as client:
        return await download.fetch_picture(client, layer, title, region, started)


async def download_layer(layer: dict, region: list[float], as_picture: bool, by_server: dict) -> dict:
    """Download one EMODnet layer for a region, as the kind of AugGIS layer entry it is.

    Args:
        layer: The layer's catalogue entry.
        region: [minx, miny, maxx, maxy] in EPSG:3035.
        as_picture: Download it as EMODnet draws it (a PNG), even when it has shapes.
        by_server: The catalogue keyed by (server address, layer name), to look a group's
            members up in.

    Returns:
        download_picture's, download_group's or download_shape_layer's answer.
    """
    if as_picture or layer["kind"] == "picture":
        return await download_picture(layer, region)
    if layer["kind"] == "group":
        return await download_group(layer, region, by_server)
    return await download_shape_layer(layer, region)
