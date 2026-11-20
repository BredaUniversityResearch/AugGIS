"""Every layer on the team's GeoServer and on EMODnet, as one list.

Each layer is a dict:

    {"id": "G1", "source": "geoserver", "group": "North Sea",
     "name": "northsee:NS_Wind_Farms_Implemented",
     "title": "Generated Layer - NS_Wind_Farms_Implemented",
     "spoken": "Wind Farms Implemented"}

`name` is what a map server wants back when the layer is requested. `spoken` is what a
person would say, and is the text that gets matched: most GeoServer titles are just the
machine name, which nobody says out loud.

Every layer also has a `kind`, which says whether it can be downloaded as shapes:

    "shapes"   EMODnet serves its shapes too (WFS), as "wfs_name" at "wfs_url"
    "group"    a bundle of other layers, such as "Power Cables", which is 4 cable layers
    "picture"  EMODnet serves it only as a picture (WMS), with no shapes behind it
    "unknown"  not checked: the team GeoServer, or an EMODnet server whose shape list failed

Every layer also has a `box`, the area its server says it covers, as [west, south, east, north]
in degrees (WGS84), or None. `box_from` says where it came from: "layer" (the server's list),
"sea" (SEA_BOXES, for a GeoServer layer whose own box is a placeholder) or "".

No login is needed. The GeoServer list is its tile-cache list (WMTS), which is public and is
the only list that names all of its layers; its WMS, WFS and WCS lists show 6 of them.
"""

import asyncio
import hashlib
import json
import logging
import os
import re
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import httpx

CACHE = Path(os.getenv("CATALOGUE_CACHE", "/data/catalogue.json"))
# The longest one server may take to send its whole layer list at start, before its saved list is used.
SERVER_DEADLINE_S = 120

GEOSERVER_LIST = "https://geo.mspchallenge.info/geoserver/gwc/service/wmts?REQUEST=GetCapabilities"

# EMODnet is 7 map servers, one per theme, with no shared list.
EMODNET_SERVERS = {
    "Human activities": "https://ows.emodnet-humanactivities.eu/wms",
    "Bathymetry": "https://ows.emodnet-bathymetry.eu/wms",
    "Seabed habitats": "https://ows.emodnet-seabedhabitats.eu/geoserver/emodnet_view/wms",
    "Geology": "https://drive.emodnet-geology.eu/geoserver/wms",
    "Biology": "https://geo.vliz.be/geoserver/Emodnetbio/wms",
    # The direct address: the old one, geoserver.emodnet-physics.eu/geoserver/emodnet/wms,
    # redirects here but encodes the question a second time on the way, which breaks every
    # shape and legend request (400 "Requested bounding box contains wrong number of coordinates").
    "Physics": "https://prod-geoserver.emodnet-physics.eu/geoserver/EMODnet/wms",
    "Chemistry": "https://ows.emodnet-chemistry.eu/wms",
}

# GeoServer workspaces are sea regions, apart from GeoServer's own demo data.
REGIONS = {
    "northsee": "North Sea",
    "balticline": "Baltic Sea",
    "adriatic": "Adriatic Sea",
    "easternmed": "Eastern Mediterranean",
    "simcelt": "Celtic Sea",
    "mozambicanchannel": "Mozambique Channel",
    "caribbean": "Caribbean",
}

# The rough area of each MSP sea, in degrees: [west, south, east, north]. Used for a GeoServer
# layer whose own box is the placeholder 0 0 / -1 -1 (194 of the 494 on 2026-10-28). Drawn by
# hand around each sea, so they are approximate; the demo workspaces have none.
SEA_BOXES = {
    "northsee": [-4.5, 50.5, 12.0, 62.0],
    "balticline": [9.0, 53.0, 30.5, 66.0],
    "adriatic": [12.0, 39.5, 20.0, 46.0],
    "simcelt": [-12.0, 48.0, -2.5, 56.0],
}

# Short region codes the MSP data puts in front of a layer name: NS_Pipelines, BS_Cables.
MACHINE_PREFIX = re.compile(r"^(NS|BS|WBS|AS|CR|EA|EMS|ems|NL|DE|BE|DK|UK)_")

log = logging.getLogger("voice-search")


def local_name(element: ElementTree.Element) -> str:
    """An element's tag without its namespace: "{http://www.opengis.net/wms}Layer" gives "Layer"."""
    return element.tag.split("}")[-1]


def child_text(element: ElementTree.Element, name: str) -> str | None:
    """The text of an element's direct child with this tag name, or None if it has none."""
    for child in element:
        if local_name(child) == name:
            return (child.text or "").strip()
    return None


async def fetch(client: httpx.AsyncClient, url: str, marker: str = "<Layer",
                attempts: int = 3) -> ElementTree.Element | None:
    """Download a capabilities document and parse it, asking again if it has no layers.

    Two of the EMODnet servers sometimes answer with an empty list and are fine on the next
    try, so an answer without layers is treated like a failed one.

    Args:
        client: An open HTTP client.
        url: The GetCapabilities address.
        marker: Text that a list with layers in it contains. A picture (WMS) list has
            "<Layer", a shape (WFS) list has "FeatureType>".
        attempts: How many times to ask.

    Returns:
        The document's root element, or None if every attempt failed.
    """
    for _ in range(attempts):
        try:
            response = await client.get(url, headers={"User-Agent": "auggis-voice"})
            if response.status_code == 200 and marker in response.text:
                return ElementTree.fromstring(response.content)
            log.warning("%s: answered %d without a layer list", url, response.status_code)
        except (httpx.HTTPError, ElementTree.ParseError) as exc:
            log.warning("%s: %s", url, exc)
        await asyncio.sleep(1)
    return None


def speakable(name: str, title: str) -> str:
    """Turn a layer's title into what a person would say for it.

    141 of the 164 North Sea titles are "Generated Layer - NS_Wind_Farms_Implemented" or the
    bare machine name. Those become "Wind Farms Implemented". A title that is already
    written for people is kept as it is.

    Args:
        name: The layer's machine name, with or without its workspace.
        title: The title the server gives.
    """
    text = title.strip()
    if text.startswith("Generated Layer - "):
        text = text[len("Generated Layer - "):]
    if not text:
        text = name.split(":")[-1]

    has_spaces = " " in text
    has_underscores = "_" in text
    is_the_name = text == name.split(":")[-1]
    if has_spaces:
        return text
    if not has_underscores and not is_the_name:
        return text

    # A few titles carry the workspace too: "easternmed:EMS_Aquaculture_emodnet".
    text = text.split(":")[-1]
    text = MACHINE_PREFIX.sub("", text)
    text = text.replace("_", " ")
    # windFarms and WindFarms both become two words.
    text = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def real_box(west: float, south: float, east: float, north: float) -> list[float] | None:
    """The box as [west, south, east, north], or None for a placeholder whose corners are the wrong way round."""
    if west >= east or south >= north:
        return None
    return [west, south, east, north]


def wmts_box(element: ElementTree.Element) -> list[float] | None:
    """A tile-cache layer's area: its WGS84BoundingBox, whose corners are "longitude latitude"."""
    for child in element:
        if local_name(child) != "WGS84BoundingBox":
            continue
        lower = child_text(child, "LowerCorner")
        upper = child_text(child, "UpperCorner")
        if not lower or not upper:
            return None
        west, south = lower.split()
        east, north = upper.split()
        return real_box(float(west), float(south), float(east), float(north))
    return None


def description_of(element: ElementTree.Element) -> str:
    """A layer's written description (its Abstract) on one line, or "" when the server gives none."""
    text = child_text(element, "Abstract")
    if text is None:
        return ""
    return re.sub(r"\s+", " ", text).strip()


def wms_box(element: ElementTree.Element) -> list[float] | None:
    """A WMS 1.3.0 layer's area: its EX_GeographicBoundingBox, four separate numbers in degrees."""
    for child in element:
        if local_name(child) != "EX_GeographicBoundingBox":
            continue
        west = child_text(child, "westBoundLongitude")
        east = child_text(child, "eastBoundLongitude")
        south = child_text(child, "southBoundLatitude")
        north = child_text(child, "northBoundLatitude")
        if west is None or east is None or south is None or north is None:
            return None
        return real_box(float(west), float(south), float(east), float(north))
    return None


async def geoserver_layers(client: httpx.AsyncClient) -> list[dict]:
    """List every layer the team's GeoServer names in its tile-cache list, without ids.

    A layer whose own box is a placeholder gets its sea's rough box from SEA_BOXES, and
    "box_from" says which it is: "layer", "sea", or "" when there is no box at all.
    """
    root = await fetch(client, GEOSERVER_LIST)
    if root is None:
        return []

    layers = []
    for element in root.iter():
        if local_name(element) != "Layer":
            continue
        name = child_text(element, "Identifier")
        if not name:
            continue
        title = child_text(element, "Title") or ""
        workspace = name.split(":")[0]
        abstract = description_of(element)
        box = wmts_box(element)
        box_from = "layer"
        if box is None:
            box = SEA_BOXES.get(workspace)
            box_from = "sea"
        if box is None:
            box_from = ""
        layers.append({
            "source": "geoserver",
            "group": REGIONS.get(workspace, "GeoServer demo (" + workspace + ")"),
            "name": name,
            "title": title,
            "spoken": speakable(name, title),
            "kind": "unknown",
            "box": box,
            "box_from": box_from,
            "abstract": abstract,
        })
    return layers


def wfs_address(wms_url: str) -> str:
    """An EMODnet server's shape (WFS) address: its picture address with /wms swapped for /wfs.

    Checked on the 6 EMODnet servers that answer: each serves WFS at that path. For Physics
    that needs the direct address in EMODNET_SERVERS, not the one that redirects.
    """
    return wms_url[:-len("/wms")] + "/wfs"


async def shape_layer_names(client: httpx.AsyncClient, wms_url: str) -> list[str] | None:
    """The names of the layers an EMODnet server also serves as shapes, or None if it did not say.

    A shape name can carry a workspace that the picture name leaves out: the picture layer
    "windfarmspoly" is the shape layer "emodnet:windfarmspoly".
    """
    url = wfs_address(wms_url) + "?service=WFS&version=2.0.0&request=GetCapabilities"
    root = await fetch(client, url, marker="FeatureType>")
    if root is None:
        return None

    names = []
    for element in root.iter():
        if local_name(element) != "FeatureType":
            continue
        name = child_text(element, "Name")
        if name:
            names.append(name)
    if not names:
        return None
    return names


def names_without_workspace(names: list[str]) -> dict[str, list[str]]:
    """Group names by the part after the workspace: {"windfarmspoly": ["emodnet:windfarmspoly"]}."""
    grouped: dict[str, list[str]] = {}
    for name in names:
        bare_name = name.split(":")[-1]
        if bare_name not in grouped:
            grouped[bare_name] = []
        grouped[bare_name].append(name)
    return grouped


def shape_twin(name: str, shape_names: list[str], by_bare_name: dict[str, list[str]]) -> str | None:
    """The shape layer holding the same data as a picture layer, or None if there is none.

    Names are compared without their workspace only when that leaves exactly one candidate,
    so two workspaces that use the same layer name are not mixed up.
    """
    if name in shape_names:
        return name
    candidates = by_bare_name.get(name.split(":")[-1], [])
    if len(candidates) == 1:
        return candidates[0]
    return None


def is_layer_group(element: ElementTree.Element, name: str) -> bool:
    """Whether a picture layer is a bundle of other layers rather than data of its own.

    GeoServer gives a layer group the style "default-style-<name>", where a real layer has a
    style of its own: "powercables" has "default-style-powercables" and is 4 cable layers.
    A few groups also list their members as named layers inside them.
    """
    bare_name = name.split(":")[-1]
    for child in element:
        if local_name(child) == "Layer" and child_text(child, "Name"):
            return True
        if local_name(child) != "Style":
            continue
        style = child_text(child, "Name")
        if style == "default-style-" + name or style == "default-style-" + bare_name:
            return True
    return False


async def emodnet_server_layers(client: httpx.AsyncClient, theme: str, url: str) -> list[dict]:
    """List the layers of one EMODnet map server, without ids.

    A WMS list nests layers inside folder layers. Only a layer with a name can be requested,
    so the folders, which have a title and no name, are left out.

    The server's shape (WFS) list is asked at the same time and gives each layer its kind.
    If that list does not answer, every layer of the server is "unknown".
    """
    root, shape_names = await asyncio.gather(
        fetch(client, url + "?service=WMS&version=1.3.0&request=GetCapabilities"),
        shape_layer_names(client, url),
    )
    if root is None:
        return []

    by_bare_name = {}
    if shape_names is not None:
        by_bare_name = names_without_workspace(shape_names)

    layers = []
    for element in root.iter():
        if local_name(element) != "Layer":
            continue
        name = child_text(element, "Name")
        if not name:
            continue
        title = re.sub(r"\s+", " ", child_text(element, "Title") or "")
        abstract = description_of(element)
        box = wms_box(element)
        box_from = "layer"
        if box is None:
            box_from = ""
        layer = {
            "source": "emodnet",
            "group": theme,
            "name": name,
            "url": url,
            "title": title,
            "spoken": speakable(name, title),
            "kind": "unknown",
            "box": box,
            "box_from": box_from,
            "abstract": abstract,
        }

        if shape_names is not None:
            twin = shape_twin(name, shape_names, by_bare_name)
            if twin is not None:
                layer["kind"] = "shapes"
                layer["wfs_url"] = wfs_address(url)
                layer["wfs_name"] = twin
            elif is_layer_group(element, name):
                layer["kind"] = "group"
            else:
                layer["kind"] = "picture"
        layers.append(layer)
    return layers


def number(geoserver: list[dict], emodnet: list[dict]) -> list[dict]:
    """Give the layers their ids, G0, G1 ... for GeoServer and E0, E1 ... for EMODnet."""
    for index, layer in enumerate(geoserver):
        layer["id"] = "G" + str(index)
    for index, layer in enumerate(emodnet):
        layer["id"] = "E" + str(index)
    return geoserver + emodnet


def saved_layers(source: str, group: str | None) -> list[dict]:
    """The layers of one server from the list saved last time, or none if nothing is saved.

    Args:
        source: "geoserver" or "emodnet".
        group: The EMODnet theme, which is one server. None takes every group.
    """
    if not CACHE.exists():
        return []

    layers = []
    for layer in json.loads(CACHE.read_text(encoding="utf-8")):
        if layer["source"] != source:
            continue
        if group is not None and layer["group"] != group:
            continue
        # A list saved before layers had a kind, or an area.
        if "kind" not in layer:
            layer["kind"] = "unknown"
        if "box" not in layer:
            layer["box"] = None
            layer["box_from"] = ""
        # A list saved before a server's address changed still holds the old address.
        if source == "emodnet" and layer["group"] in EMODNET_SERVERS:
            layer["url"] = EMODNET_SERVERS[layer["group"]]
            if "wfs_url" in layer:
                layer["wfs_url"] = wfs_address(layer["url"])
        layers.append(layer)
    return layers


async def within_deadline(job, server: str) -> list[dict]:
    """The server's layers, or [] when it takes longer than SERVER_DEADLINE_S in all.

    httpx's timeout is per read, so a server that sends its list a trickle at a time never times out;
    this deadline covers the whole answer, so one slow server cannot hold up the start.
    """
    try:
        return await asyncio.wait_for(job, SERVER_DEADLINE_S)
    except TimeoutError:
        log.warning("%s took longer than %d s; using its saved list", server, SERVER_DEADLINE_S)
        return []


async def load_catalogue() -> tuple[list[dict], dict]:
    """Ask all 8 servers for their layers at once, and save the result.

    A server that does not answer keeps the layers it had in the list saved last time, so
    one server being down at start does not drop its layers from the search.

    Returns:
        The layers with their ids, and how each server's layers were got: a count, or
        "12 (did not answer, from the saved list)" when the saved ones were used.
    """
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        jobs = [within_deadline(geoserver_layers(client), "GeoServer")]
        for theme, url in EMODNET_SERVERS.items():
            jobs.append(within_deadline(emodnet_server_layers(client, theme, url), "EMODnet " + theme))
        answers = await asyncio.gather(*jobs)

    counts = {}

    geoserver = answers[0]
    counts["GeoServer"] = str(len(geoserver))
    if not geoserver:
        geoserver = saved_layers("geoserver", None)
        counts["GeoServer"] = str(len(geoserver)) + " (did not answer, from the saved list)"

    emodnet = []
    for theme, server_layers in zip(EMODNET_SERVERS, answers[1:]):
        counts["EMODnet " + theme] = str(len(server_layers))
        if not server_layers:
            server_layers = saved_layers("emodnet", theme)
            counts["EMODnet " + theme] = str(len(server_layers)) + " (did not answer, from the saved list)"
        emodnet.extend(server_layers)

    layers = number(geoserver, emodnet)
    if layers:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps(layers, indent=1), encoding="utf-8")
    return layers, counts


def version_of(layers: list[dict]) -> str:
    """A short fingerprint of the list.

    The ids are positions in the list, so they only mean the same layers while the list is
    the same. A caller that kept ids compares this to know whether they still hold.
    """
    names = []
    for layer in layers:
        names.append(layer["id"] + "=" + layer["source"] + ":" + layer["name"])
    return hashlib.sha1("\n".join(names).encode("utf-8")).hexdigest()[:12]
