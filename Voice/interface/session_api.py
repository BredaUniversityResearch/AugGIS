"""The helper's side of the session host's layer API (the team database's web server, port 50124).

While the helper and the session share a network, the helper calls the host directly:

    await upload_layer(session, entry)          a downloaded layer -> POST /layers, added for every headset
    await table_geojson(session, "Wind Farms")  a layer on the table -> GET /layers/{id}, as GeoJSON
    await layer_names(session)                  all layer names on the host -> GET /layers

"session" is what the host sends with each sentence: {"host": "192.168.1.20", "table": [{"id": 3,
"name": "Wind Farms", "shown": true, "types": [{"name": "Planned", "colour": "#FF0400"}, ...]}, ...]}.
When the helper runs in Docker on the host itself, host.docker.internal is tried if the given IP refuses connection.
"""

import ipaddress
import json
import os

import httpx

import checks
import on_map

HOST_PORT = int(os.getenv("SESSION_HOST_PORT", "50124"))
DOCKER_HOST = os.getenv("SESSION_HOST_FALLBACK", "host.docker.internal")
TIMEOUT = httpx.Timeout(30, connect=3)
DOWNLOADED_TAG = "Downloaded"
GEOMETRY_TAGS = ("Polygon", "Line", "Point")


class HostUnreachable(Exception):
    """The session host's layer API did not answer on any address tried."""


def empty_session() -> dict:
    return {"host": "", "table": []}


def parse_session(host: str, table: str) -> dict:
    """The session as the host sent it; a missing or unreadable table is an empty one."""
    session = empty_session()
    if is_session_address(host.strip()):
        session["host"] = host.strip()
    entries = []
    if table.strip():
        try:
            entries = json.loads(table)
        except ValueError:
            entries = []
    if not isinstance(entries, list):
        entries = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        layer_id = entry.get("id")
        name = entry.get("name")
        if not isinstance(layer_id, int) or isinstance(layer_id, bool):
            continue
        if not isinstance(name, str) or not name.strip():
            continue
        parsed = {"id": layer_id, "name": name.strip(), "types": parse_types(entry.get("types"))}
        if isinstance(entry.get("shown"), bool):
            parsed["shown"] = entry["shown"]
        if layer_id < 0 or entry.get("scene") is True:
            parsed["scene"] = True
        session["table"].append(parsed)
    return session


def parse_types(raw) -> list[dict]:
    """A table layer's types, [{"name": "Planned", "colour": "#FF0400", "fields": {...}}, ...]."""
    types = []
    if not isinstance(raw, list):
        return types
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        colour = entry.get("colour")
        if not isinstance(colour, str):
            colour = ""
        parsed = {"name": name.strip(), "colour": colour.strip()}
        fields = checks.valid_fields(entry.get("fields"))
        if fields is not None:
            parsed["fields"] = fields
        types.append(parsed)
    return types


def is_session_address(host: str) -> bool:
    """Whether host is a private, link-local or loopback IP."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def addresses(host: str) -> list[str]:
    """The base URLs to try, in order: the given host address, then the Docker host."""
    bases = []
    if host:
        bases.append(f"http://{host}:{HOST_PORT}")
    fallback = f"http://{DOCKER_HOST}:{HOST_PORT}"
    if fallback not in bases:
        bases.append(fallback)
    return bases


async def host_request(session: dict, method: str, path: str, **kwargs) -> httpx.Response:
    """One request to the host's layer API.

    Non-GET writes only try the fallback address on a ConnectError (nothing was sent), never on a
    timeout or read error where the host may already have stored the layer.
    """
    is_read = method.upper() == "GET"
    problems = []
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        for base in addresses(session["host"]):
            try:
                return await client.request(method, base + path, **kwargs)
            except httpx.ConnectError as exc:
                problems.append(base + " (" + type(exc).__name__ + ")")
            except httpx.HTTPError as exc:
                problems.append(base + " (" + type(exc).__name__ + ")")
                if not is_read:
                    break
    raise HostUnreachable("the session host's layer API did not answer at " + ", ".join(problems))


def table_id(session: dict, name: str) -> int | None:
    wanted = name.strip().lower()
    for entry in session["table"]:
        if entry["name"].lower() == wanted:
            return entry["id"]
    return None


async def layer_names(session: dict) -> set[str]:
    """The lower-case names of every layer the host holds: the table list plus GET /layers."""
    names = set()
    for entry in session["table"]:
        names.add(entry["name"].lower())

    try:
        response = await host_request(session, "GET", "/layers")
    except HostUnreachable:
        return names
    if response.status_code != 200:
        return names

    try:
        entries = response.json()
    except ValueError:
        return names
    if not isinstance(entries, list):
        return names
    for item in entries:
        if not isinstance(item, dict):
            continue
        for key in ("name", "short"):
            name = item.get(key) or ""
            if isinstance(name, str) and name.strip():
                names.add(name.strip().lower())
    return names


def free_name(names: set[str], name: str) -> str:
    """The name, or "<name> (2)", "(3)" and so on when the host already has a layer by that name."""
    if name.strip().lower() not in names:
        return name
    number = 2
    while (name + " (" + str(number) + ")").strip().lower() in names:
        number += 1
    return name + " (" + str(number) + ")"


def short_of(entry: dict) -> str:
    """The name the layer menu shows: the short name, or the full name without one."""
    short = entry.get("short") or ""
    if short.strip():
        return short
    return entry["name"]


def renamed(entry: dict, name: str, short: str) -> dict:
    copy = dict(entry)
    copy["name"] = name
    copy["short"] = short
    return copy


def manifest_geometry_tag(manifest: dict) -> str:
    tags = manifest.get("tags") or []
    for tag in GEOMETRY_TAGS:
        if tag in tags:
            return tag
    return ""


def manifest_to_geojson(manifest: dict) -> dict | None:
    """A vector layer's manifest (GET /layers/{id}) as a GeoJSON collection; None for a raster."""
    if manifest.get("kind") != "Vector":
        return None
    tag = manifest_geometry_tag(manifest)
    if not tag:
        tag = "Polygon"
    data = manifest.get("data") or {}
    entry = {"name": manifest.get("name") or "", "tags": [tag], "types": manifest.get("types") or [],
             "data": data.get("objects") or []}
    return on_map.to_geojson(entry)


async def manifest_of(session: dict, layer_id: int) -> dict:
    """Raises: HostUnreachable, or ValueError when the host has no such layer or answered badly."""
    response = await host_request(session, "GET", f"/layers/{layer_id}")
    if response.status_code != 200:
        raise ValueError("the session host has no layer " + str(layer_id) + " (HTTP " + str(response.status_code) + ")")
    return response.json()


async def table_geojson(session: dict, name: str) -> dict | None:
    """The shapes of a layer on the table as GeoJSON in EPSG:3035, or None when unavailable."""
    layer_id = table_id(session, name)
    if layer_id is None:
        return None
    try:
        manifest = await manifest_of(session, layer_id)
    except (HostUnreachable, ValueError):
        return None
    return manifest_to_geojson(manifest)


async def upload_layer(session: dict, entry: dict) -> dict:
    """Put a vector layer on the map for every headset.

    Returns:
        {"line": the sentence for the reply, "name": the layer's short name when stored, else ""}.
    """
    collection = on_map.to_geojson(entry)
    params = {"name": entry["name"], "short": short_of(entry), "tags": DOWNLOADED_TAG,
              "crs": "dataset", "typeProperty": on_map.TYPE_PROPERTY}
    body = json.dumps(collection).encode("utf-8")
    try:
        response = await host_request(session, "POST", "/layers", params=params, content=body,
                                      headers={"Content-Type": "application/geo+json"})
    except HostUnreachable as exc:
        return {"line": "It could not be put on the map: " + str(exc) + ".", "name": ""}
    if response.status_code != 200:
        reason = response.text.strip()[:200].rstrip(".")
        line = ("It could not be put on the map: the session host answered " + str(response.status_code)
                + " " + reason + ".")
        return {"line": line, "name": ""}
    line = "It is on the map for everyone, hidden at first: turn it on in the layer menu under Other."
    return {"line": line, "name": short_of(entry)}


ALREADY_ON_MAP = "It is already on the map as {name}, so it was not added again."


async def upload_download(session: dict, entry: dict) -> dict:
    """Put a downloaded layer on the map, unless the table already has it."""
    names = await layer_names(session)
    if entry["name"].strip().lower() in names:
        return {"line": ALREADY_ON_MAP.replace("{name}", entry["name"]), "name": ""}
    return await upload_layer(session, entry)


async def upload_made(session: dict, entry: dict) -> dict:
    """Put a made layer on the map, appending (2), (3), ... if the name is taken."""
    names = await layer_names(session)
    short = short_of(entry)
    free_short = free_name(names, short)
    name = entry["name"]
    if free_short != short:
        name = name + free_short[len(short):]
    name = free_name(names, name)
    uploaded = await upload_layer(session, renamed(entry, name, free_short))
    if free_short != short:
        uploaded["line"] = ("Named " + free_short + ", because the table already has one by that name. "
                            + uploaded["line"])
    return uploaded
