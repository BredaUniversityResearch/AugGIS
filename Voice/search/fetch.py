"""Every request the helper makes to a map server, and nothing that converts the answers.

Both sources go through here: EMODnet (emodnet.py) and the team GeoServer (geoserver.py, which
passes in a client that carries its login). Each function asks one thing and hands back what
the server sent, or raises Refused with a sentence for the panel:

    get_shapes   WFS GetFeature         the shapes in a region, as GeoJSON in EPSG:3035
    get_legend   WMS GetLegendGraphic   the layer's drawing rules, or None when they did not load
    get_picture  WMS GetMap             a see-through PNG of exactly the region

    await get_shapes(client, layer, "Wind Farms", region)
    -> {"type": "FeatureCollection", "numberMatched": 48, "features": [...]}

    or Refused(504, "EMODnet did not send Wind Farms in time; try again in a minute.")

Turning those answers into an AugGIS layer is done by colours.py, convert.py, group.py and
picture.py, which ask no server.
"""

import asyncio
import html
import re
import time

import httpx

from refused import Refused

# A whole layer can be many megabytes, so the read is allowed to take minutes.
TIMEOUT = httpx.Timeout(300, connect=20)

# How many members are downloaded at once. Some groups have 27 members on one server.
AT_ONCE = 4

JAVA_EXCEPTION_NAME = re.compile(r"^[\w.]+Exception: ")
EXCEPTION_TEXT = re.compile(r"<(?:\w+:)?ExceptionText>(.*?)</(?:\w+:)?ExceptionText>", re.DOTALL)
# The way WMS 1.1.1 wraps its reason: <ServiceException code="LayerNotDefined">...</ServiceException>.
# The space or ">" after the tag name keeps the outer <ServiceExceptionReport> from matching.
SERVICE_EXCEPTION = re.compile(r"<ServiceException(?:\s[^>]*)?>(.*?)</ServiceException>", re.DOTALL)

# How each source is named at the start of a sentence on the panel.
SERVER_NAMES = {"emodnet": "EMODnet", "geoserver": "The team GeoServer"}

LOGIN_REFUSED = ("The team GeoServer refused the helper's login (401). Check GEOSERVER_USER and "
                 + "GEOSERVER_PASSWORD in Voice/.env, then recreate the search container.")


def server_name(layer: dict) -> str:
    """The server a layer comes from, as the start of a sentence: "EMODnet" or "The team GeoServer"."""
    return SERVER_NAMES[layer["source"]]


def server_reason(body: str) -> str:
    """The reason in a GeoServer error, as ": <reason>.", or "." when it gave none.

    GeoServer wraps its reason in XML (<ows:ExceptionText>...</ows:ExceptionText>); only the
    reason is kept, so the answer reads as a sentence on the panel.
    """
    found = EXCEPTION_TEXT.search(body)
    if found is None:
        found = SERVICE_EXCEPTION.search(body)
    if found is None:
        return "."
    # The reason is XML text, so "&amp;" in it is "&".
    reason = html.unescape(" ".join(found.group(1).split()))
    reason = JAVA_EXCEPTION_NAME.sub("", reason)
    return ": " + reason[:200] + "."


async def get_shapes(client: httpx.AsyncClient, layer: dict, title: str, region: list[float]) -> dict:
    """Ask a layer's WFS for every shape that touches the region, as GeoJSON in EPSG:3035.

    The region's projection is written "EPSG:3035", which GeoServer reads easting first.
    The "urn:ogc:def:crs:EPSG::3035" spelling would swap the two numbers of every point.
    The same request works on EMODnet and on the team GeoServer (checked 2026-10-27).

    Raises:
        Refused: 504 when the server is too slow, 502 when it cannot be reached, refuses the
            login or sends no GeoJSON.
    """
    bbox = ",".join(format(value, ".2f") for value in region) + ",EPSG:3035"
    params = {
        "service": "WFS",
        "version": "2.0.0",
        "request": "GetFeature",
        "typeNames": layer["wfs_name"],
        "outputFormat": "application/json",
        "srsName": "EPSG:3035",
        "bbox": bbox,
    }
    server = server_name(layer)
    try:
        response = await client.get(layer["wfs_url"], params=params, headers={"User-Agent": "auggis-voice"})
    except httpx.TimeoutException:
        raise Refused(504, server + " did not send " + title + " in time; try again in a minute.")
    except httpx.HTTPError as exc:
        raise Refused(502, server + " could not be reached for " + title + " (" + type(exc).__name__ + ").")

    if response.status_code == 401:
        raise Refused(502, LOGIN_REFUSED)
    if response.status_code != 200:
        raise Refused(502, server + " answered " + str(response.status_code) + " for " + title
                      + server_reason(response.text))
    try:
        collection = response.json()
    except ValueError:
        raise Refused(502, server + " sent something other than shapes for " + title + server_reason(response.text))
    if not isinstance(collection, dict):
        raise Refused(502, server + " sent something other than shapes for " + title + ".")
    return collection


async def get_legend(client: httpx.AsyncClient, layer: dict) -> list[dict] | None:
    """A layer's legend from its WMS, as [{"layerName", "title", "rules"}], one entry per layer.

    A layer group's legend has one entry per layer in the group.

    Returns:
        The entries, or None if the legend did not load. The shapes are still usable without it.
    """
    params = {
        "service": "WMS",
        "version": "1.3.0",
        "request": "GetLegendGraphic",
        "format": "application/json",
        "layer": layer["name"],
    }
    try:
        response = await client.get(layer["url"], params=params, headers={"User-Agent": "auggis-voice"})
        if response.status_code != 200:
            return None
        legend = response.json().get("Legend")
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    if not isinstance(legend, list):
        return None
    return legend


async def get_picture(client: httpx.AsyncClient, layer: dict, title: str, region: list[float],
                      width: int, height: int) -> bytes:
    """Ask a layer's WMS to draw it over exactly the region, as a see-through PNG.

    Raises:
        Refused: 504 when the server is too slow, 502 when it cannot be reached, refuses the
            login or sends no PNG.
    """
    params = {
        "service": "WMS",
        "version": "1.1.1",
        "request": "GetMap",
        "layers": layer["name"],
        "styles": "",
        "srs": "EPSG:3035",
        "bbox": ",".join(format(value, ".2f") for value in region),
        "width": str(width),
        "height": str(height),
        "format": "image/png",
        "transparent": "true",
    }
    server = server_name(layer)
    try:
        response = await client.get(layer["url"], params=params, headers={"User-Agent": "auggis-voice"})
    except httpx.TimeoutException:
        raise Refused(504, server + " did not send the picture of " + title + " in time; try again in a minute.")
    except httpx.HTTPError as exc:
        raise Refused(502, server + " could not be reached for " + title + " (" + type(exc).__name__ + ").")

    content_type = response.headers.get("content-type", "")
    if response.status_code == 401:
        raise Refused(502, LOGIN_REFUSED)
    if response.status_code != 200:
        raise Refused(502, server + " answered " + str(response.status_code) + " for the picture of " + title
                      + server_reason(response.text))
    if not content_type.startswith("image/png"):
        raise Refused(502, server + " sent something other than a picture for " + title
                      + server_reason(response.text))
    return response.content


async def timed(job) -> tuple:
    """Wait for a job and say how long it took, in milliseconds."""
    started = time.perf_counter()
    result = await job
    return result, round((time.perf_counter() - started) * 1000)


async def fetch_member(client: httpx.AsyncClient, limit: asyncio.Semaphore, member: dict,
                       region: list[float]) -> dict | Refused:
    """Download one member's shapes, or hand back the Refused that says why it failed."""
    async with limit:
        try:
            return await get_shapes(client, member["layer"], member["title"], region)
        except Refused as refused:
            return refused
