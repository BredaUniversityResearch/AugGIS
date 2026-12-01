"""The helper's side of the session host's layer API (the team database's web server, port 50124).

While the helper and the session share a network, the helper calls the host directly:

    await upload_layer(session, entry)          a downloaded layer -> POST /layers, added for every headset
    await table_geojson(session, "Wind Farms")  a layer on the table -> GET /layers/{id}, as GeoJSON
    await export_table(session)                 every layer on the table -> files in EXPORT_DIR

"session" is what the headset sends with each sentence: {"host": "192.168.1.20", "table": [{"id": 3,
"name": "Wind Farms", "types": [{"name": "Planned", "colour": "#FF0400"}, ...]}, ...]}. When the helper runs in Docker on the host itself, the host's own address
may not answer from inside the container, so host.docker.internal is tried next.

A helper that runs remotely, behind a venue's router, cannot reach the host; then the host would have to
pull from the helper instead. Nothing in the session waits on these calls.
"""

import ipaddress
import json
import os
import re
import time

import httpx

import checks
import on_map

HOST_PORT = int(os.getenv("SESSION_HOST_PORT", "50124"))
DOCKER_HOST = os.getenv("SESSION_HOST_FALLBACK", "host.docker.internal")
EXPORT_DIR = os.getenv("EXPORT_DIR", "/exports")
# A host that is not there fails within the connect limit, so the next address is tried quickly; a big upload
# still gets the full time.
TIMEOUT = httpx.Timeout(30, connect=3)
DOWNLOADED_TAG = "Downloaded"
GEOMETRY_TAGS = ("Polygon", "Line", "Point")


# Layers added after the headset's list was sent are found by asking the host for the ids after the list's last one;
# the host numbers layers in order, so the first id it does not have ends the search. This caps a runaway search.
MAX_NEW_LAYERS = 100


class HostUnreachable(Exception):
    """The session host's layer API did not answer on any address tried."""


def empty_session() -> dict:
    return {"host": "", "table": []}


def parse_session(host: str, table: str) -> dict:
    """The session as the headset sent it; a missing or unreadable table is an empty one."""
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
        if isinstance(layer_id, int) and isinstance(name, str) and name.strip():
            session["table"].append({"id": layer_id, "name": name.strip(), "types": parse_types(entry.get("types"))})
    return session


def parse_types(raw) -> list[dict]:
    """A table layer's types as the headset sent them, [{"name": "Planned", "colour": "#FF0400", "fields": {...}}, ...];
    the colour is "" when the type has none, and "fields" (every colour field, for an exact undo) is left out when
    it is missing or unreadable. Anything else unreadable is left out."""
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
    """Whether host is an address a session host can have: a private, link-local or loopback IP. Anything else
    (a public address, a name) is ignored, so a request cannot make the helper call out to any server it names."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_private or address.is_loopback or address.is_link_local


def addresses(host: str) -> list[str]:
    """The base URLs to try, in order: the address the headset gave, then the Docker host."""
    bases = []
    if host:
        bases.append(f"http://{host}:{HOST_PORT}")
    fallback = f"http://{DOCKER_HOST}:{HOST_PORT}"
    if fallback not in bases:
        bases.append(fallback)
    return bases


async def host_request(session: dict, method: str, path: str, **kwargs) -> httpx.Response:
    """One request to the host's layer API, on the first address that answers.

    Raises:
        HostUnreachable: When no address answered at all. An answer with an error status is returned.
    """
    problems = []
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        for base in addresses(session["host"]):
            try:
                return await client.request(method, base + path, **kwargs)
            except httpx.HTTPError as exc:
                problems.append(base + " (" + type(exc).__name__ + ")")
    raise HostUnreachable("the session host's layer API did not answer at " + ", ".join(problems))


def table_id(session: dict, name: str) -> int | None:
    wanted = name.strip().lower()
    for entry in session["table"]:
        if entry["name"].lower() == wanted:
            return entry["id"]
    return None


async def layer_names(session: dict) -> set[str]:
    """The lower-case names of every layer the host holds: the headset's list, plus the layers added since,
    read from the host itself. A host that does not answer leaves just the headset's list."""
    names = set()
    last_id = -1
    for entry in session["table"]:
        names.add(entry["name"].lower())
        if entry["id"] > last_id:
            last_id = entry["id"]
    for layer_id in range(last_id + 1, last_id + 1 + MAX_NEW_LAYERS):
        try:
            manifest = await manifest_of(session, layer_id)
        except (HostUnreachable, ValueError):
            break
        # The headset knows a layer by its short name, so both are taken.
        for key in ("name", "short"):
            name = manifest.get(key) or ""
            if name.strip():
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
    """The name the layer menu shows and the headset sends back: the short name, or the full name without one."""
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
    """The shapes of a layer on the table as GeoJSON in EPSG:3035, or None when the table has no such vector
    layer or the host did not answer (the caller then falls back to the online layer)."""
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
        {"line": the sentence for the reply, "name": the layer's short name, the one the headset sends back, when
        the host stored it, else ""}.
        Never raises: every way it can fail is a sentence, because the download or the plan itself worked.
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
        line = ("It could not be put on the map: the session host answered " + str(response.status_code)
                + " " + response.text.strip()[:200] + ".")
        return {"line": line, "name": ""}
    line ="It is on the map for everyone, hidden at first: turn it on in the layer menu under Other."
    return {"line": line, "name": short_of(entry)}


ALREADY_ON_MAP = "It is already on the map as {name}, so it was not added again."


async def upload_download(session: dict, entry: dict) -> dict:
    """Put a downloaded layer on the map, unless the table already has it: downloading the same layer twice
    must not give two copies. Returns what upload_layer returns."""
    names = await layer_names(session)
    if entry["name"].strip().lower() in names:
        return {"line": ALREADY_ON_MAP.replace("{name}", entry["name"]), "name": ""}
    return await upload_layer(session, entry)


async def upload_made(session: dict, entry: dict) -> dict:
    """Put a made layer on the map. Making it again (say, another heatmap radius) is a new layer, so a taken
    name gets " (2)" instead of being refused, on its full and its short name alike. Returns what upload_layer
    returns."""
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


def safe_file_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9 _().-]+", "_", name).strip()
    if not cleaned:
        return "layer"
    return cleaned[:80]


async def export_table(session: dict) -> dict:
    """Write every layer on the table into a new folder under EXPORT_DIR: per layer its manifest, its shapes as
    GeoJSON (vector) or its picture (raster), and an index. Layers the host cannot give are listed as skipped.

    Returns:
        {"folder": the folder as the helper's machine sees it, "layers": written count, "skipped": [names],
         "line": one sentence for the panel}.

    Raises:
        HostUnreachable: When the host does not answer at all.
    """
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = os.path.join(EXPORT_DIR, "export-" + stamp)
    os.makedirs(folder, exist_ok=True)
    written = []
    skipped = []
    for entry in session["table"]:
        try:
            manifest = await manifest_of(session, entry["id"])
        except ValueError:
            skipped.append(entry["name"])
            continue
        base = os.path.join(folder, str(entry["id"]) + " " + safe_file_name(entry["name"]))
        with open(base + ".manifest.json", "w", encoding="utf-8") as file:
            json.dump(manifest, file)
        collection = manifest_to_geojson(manifest)
        files = [os.path.basename(base) + ".manifest.json"]
        if collection is not None:
            with open(base + ".geojson", "w", encoding="utf-8") as file:
                json.dump(collection, file)
            files.append(os.path.basename(base) + ".geojson")
        for asset in manifest.get("assets") or []:
            key = safe_file_name(str(asset.get("key", "")))
            response = await host_request(session, "GET", f"/layers/{entry['id']}/assets/{key}")
            if response.status_code == 200:
                with open(base + "." + key + ".png", "wb") as file:
                    file.write(response.content)
                files.append(os.path.basename(base) + "." + key + ".png")
        written.append({"id": entry["id"], "name": entry["name"], "kind": manifest.get("kind"), "files": files})

    with open(os.path.join(folder, "index.json"), "w", encoding="utf-8") as file:
        json.dump({"exported": stamp, "layers": written, "skipped": skipped}, file, indent=2)

    shown_folder = "Voice/exports/export-" + stamp
    line = "Exported " + str(len(written)) + " layers to " + shown_folder + " on the helper's machine."
    if skipped:
        line = line + " Skipped, because the host could not give them: " + ", ".join(skipped) + "."
    return {"folder": shown_folder, "layers": len(written), "skipped": skipped, "line": line}
