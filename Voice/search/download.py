"""The steps both sources share: fetch a layer, then convert it into an AugGIS layer entry.

EMODnet (emodnet.py) and the team GeoServer (geoserver.py) find out differently what a layer
is, but once they know, they download it the same way, each with its own HTTP client (the
GeoServer's carries the login):

    download_shapes   the shapes and the legend at the same time (fetch.py), then convert.py
    download_members  a group's members, a few at a time (fetch.py), then group.py
    fetch_picture     the picture of the region (fetch.py), then picture.py

    await download_shapes(client, layer, "Wind Farms (Polygons)", region, started)
    -> {"kind": "shapes", "layer": {...}, "title": "Wind Farms (Polygons)", "features": 48,
        "objects": 51, "skipped": 0, "colours": "legend", "geometry": "polygons",
        "matched": 48, "held_back": "", "timings_ms": {"shapes": 900, "legend": 300, ...}}

DEFAULT_REGION is the region a download gets when it is sent none.
"""

import asyncio
import base64
import time

import httpx

import convert
import fetch
import group
import picture
from refused import Refused

# The Belgian and southern Dutch coast, EPSG:3035, easting first: minx, miny, maxx, maxy.
DEFAULT_REGION = [3797132.0, 3137432.0, 3965925.0, 3291676.0]


async def download_shapes(client: httpx.AsyncClient, layer: dict, title: str, region: list[float],
                          started: float) -> dict:
    """Download a shape layer and its legend at the same time, and build its entry.

    Args:
        client: An open HTTP client; for the team GeoServer it carries the login.
        layer: Where the layer is: "source", "name" and "url" (its WMS, for the legend),
            "wfs_name" and "wfs_url" (for the shapes).
        title: The layer's spoken name.
        region: [minx, miny, maxx, maxy] in EPSG:3035.
        started: When the whole download started (time.perf_counter), for the total time.

    Returns:
        build_entry's answer plus "kind" ("shapes"), "title", "matched", "held_back" (a sentence
        when the server sent fewer shapes than it matched, else "") and "timings_ms".
    """
    (collection, shapes_ms), (legend, legend_ms) = await asyncio.gather(
        fetch.timed(fetch.get_shapes(client, layer, title, region)),
        fetch.timed(fetch.get_legend(client, layer)),
    )

    rules = None
    if legend:
        rules = legend[0].get("rules")

    converting = time.perf_counter()
    result = convert.build_entry(title, collection, rules, region, layer["source"])
    result["kind"] = "shapes"
    result["title"] = title
    # GeoServer can be set to send at most so many shapes; held_back says when it did.
    result["matched"] = collection.get("numberMatched")
    result["held_back"] = convert.held_back_sentence(title, result["matched"], result["features"])
    result["timings_ms"] = {
        "shapes": shapes_ms,
        "legend": legend_ms,
        "convert": round((time.perf_counter() - converting) * 1000),
        "total": round((time.perf_counter() - started) * 1000),
    }
    return result


async def download_members(client: httpx.AsyncClient, title: str, to_fetch: list[dict], skipped_members: list[dict],
                           region: list[float], source: str, started: float) -> dict:
    """Download the shapes of a group's members, a few at a time, and merge them into one entry.

    Args:
        client: An open HTTP client; for the team GeoServer it carries the login.
        title: The group's spoken name.
        to_fetch: [{"name", "title", "rules", "layer"}], where "layer" says where the
            member's shapes are ("source", "wfs_name", "wfs_url").
        skipped_members: The members already left out, [{"name", "title", "reason"}]. A
            member whose download fails is added to it.
        region: [minx, miny, maxx, maxy] in EPSG:3035.
        source: "emodnet" or "geoserver", which the name ends with.
        started: When the whole download started (time.perf_counter), for the total time.

    Returns:
        emodnet.download_group's answer.
    """
    limit = asyncio.Semaphore(fetch.AT_ONCE)
    jobs = []
    for member in to_fetch:
        jobs.append(fetch.fetch_member(client, limit, member, region))
    shapes_started = time.perf_counter()
    answers = await asyncio.gather(*jobs)
    shapes_ms = round((time.perf_counter() - shapes_started) * 1000)

    downloaded = []
    for member, answer in zip(to_fetch, answers):
        if isinstance(answer, Refused):
            skipped_members.append({"name": member["name"], "title": member["title"], "reason": answer.message})
            continue
        member["collection"] = answer
        downloaded.append(member)
    if not downloaded:
        raise Refused(502, "None of the " + str(len(to_fetch)) + " layers in " + title + " could be downloaded: "
                      + skipped_members[-1]["reason"])

    converting = time.perf_counter()
    result = group.build_group_entry(title, downloaded, region, source)
    result["kind"] = "group"
    result["title"] = title
    result["matched"] = None
    result["skipped_members"] = skipped_members
    result["timings_ms"] = {
        "shapes": shapes_ms,
        "convert": round((time.perf_counter() - converting) * 1000),
        "total": round((time.perf_counter() - started) * 1000),
    }
    return result


async def fetch_picture(client: httpx.AsyncClient, layer: dict, title: str, region: list[float],
                        started: float) -> dict:
    """Ask for a layer's picture of the region, check it is not empty, and build its answer.

    Args:
        client: An open HTTP client; for the team GeoServer it carries the login.
        layer: Where the layer is: "source", "name" and "url" (its WMS).
        title: The layer's spoken name.
        region: [minx, miny, maxx, maxy] in EPSG:3035.
        started: When the whole download started (time.perf_counter), for the total time.

    Returns:
        emodnet.download_picture's answer.
    """
    width, height = picture.picture_size(region)
    asked = time.perf_counter()
    png = await fetch.get_picture(client, layer, title, region, width, height)
    picture_ms = round((time.perf_counter() - asked) * 1000)

    checking = time.perf_counter()
    try:
        empty = picture.is_empty(png)
    except (OSError, ValueError):
        raise Refused(502, fetch.server_name(layer) + " sent a picture of " + title + " that cannot be read.")
    # A layer the server draws only closer in, such as EUSeaMap's EUNIS 2019 map (shapes in
    # this region, but a scale limit of 1:500 000), also comes back fully see-through.
    if empty:
        raise Refused(422, "Nothing from " + title + " lies in this region: its picture is empty. "
                      + "(A layer the server draws only when zoomed in further comes back empty too.)")

    key = picture.raster_key(layer)
    return {
        "kind": "picture",
        "layer": picture.raster_entry(title, key, region, layer["source"]),
        "title": title,
        "key": key,
        "width": width,
        "height": height,
        "bytes": len(png),
        "png_base64": base64.b64encode(png).decode("ascii"),
        "timings_ms": {
            "picture": picture_ms,
            "check": round((time.perf_counter() - checking) * 1000),
            "total": round((time.perf_counter() - started) * 1000),
        },
    }
