"""One spoken sentence in a person's conversation with the language model.

The model decides what the sentence asks for. It works in steps, each one line of JSON:

    {"action": "search", "query": "bathymetry"}                 search the layer catalogue
    {"action": "measure", "op": "overlap", "a": "E4", "b": "E9"}   measure found layers, then go on
    {"action": "answer", "operations": [...], "layers": [...], "reply": "..."}   finished
    {"action": "download", "id": "E4", "operations": [...], "reply": "..."}   finished, download one layer
    {"action": "undo", "turn": 3, "reply": "..."}               finished, undo that turn's change
    {"action": "ask", "question": "...", "options": [...]}      finished, ask the user back
    {"action": "yes", "reply": "..."} / {"action": "no", ...}   finished, settle the waiting change

After a search or a measure the result is sent back to the model and it gives its next step. An
answer can change layers on the map ("operations"), list catalogue layers it found
("layers"), or both, and always says something back ("reply"). It may also carry "confirm",
"follows" (the earlier turn it builds on) and "understood" (how it read the request).

The turn is run as named steps (start, model, search, ..., end), each a function that reads the
turn's notepad (a dict) and returns the values it changed plus "next", the step to run next.
EDGES lists which step may follow which; run_steps runs them and stops a turn whose step names a
next step the table does not allow.

A change of CONFIRM_FROM_LAYERS layers or more, or one the model marks "confirm", is not applied:
it is kept as "waiting", and the next sentence is judged by the model as a yes, a no, or a new
request.

A download names one layer a search in this conversation found, and may also change layers
on the map ("hide bathymetry and download the wind farms"). The search service downloads it
for the caller's region, here on the helper, exactly as layers.py does. Only counts and one
line of text go back to the caller (download_result); the downloaded layer itself is thrown
away, so nothing is written, kept or sent to a headset.

The conversation is kept in one place: here, in memory, per conversation id, for the length of a
session (CONVERSATIONS). It holds the whole history (every sentence, every search result, every
step the model took, every download's result line) and what the helper checks against: the ids
the searches found and the catalogue version they belong to. The caller hands back only the id
with its next sentence: {"id": "..."}.

Every sentence starts a fresh BUas conversation and sends it the instructions and the whole
history, so the model always sees everything. BUas also stores what it is sent, which cannot be
switched off, but that copy is never used again. A helper restart forgets the history, which
costs a repeated request, never a change to the map.
"""

import asyncio
import json
import os
import time
import uuid

import httpx

import checks

VOICE_PROMPT_PATH = os.getenv("VOICE_PROMPT_PATH", "/app/voice-prompt.json")
SEARCH_URL = os.getenv("SEARCH_URL", "http://search:8090")
BUAS_URL = os.getenv("BUAS_URL", "https://ai-assistants.buas.nl/aioda-api/actions")
BUAS_USER_KEY = os.getenv("BUAS_USER_KEY", "")
BUAS_ASSISTANT_KEY = os.getenv("BUAS_ASSISTANT_KEY", "")

RESULTS_PER_SERVER = 10
MAX_SEARCHES_PER_TURN = 3
MAX_MEASURES_PER_TURN = 3
# Steps the model may take in one turn: 3 searches, a reminder or two, and the answer. Without a
# limit, a model that keeps asking for the same search would be asked again forever.
MAX_STEPS_PER_TURN = 6
# A change to this many layers or more is asked about first. A guess, not a measurement.
CONFIRM_FROM_LAYERS = 3

# Each conversation, keyed by its id, and forgotten when unused this long, so a helper that runs
# for weeks does not keep every session it ever served.
CONVERSATIONS: dict[str, dict] = {}
FORGET_AFTER_SECONDS = 12 * 60 * 60

ONLY_JSON = "Reply with only the one line of JSON."
NEXT_STEP = "\n\nReply with your next step as one line of JSON."
ALREADY_SEARCHED = "You already have the results for that search. Give your answer now, as one line of JSON."
NO_MORE_SEARCHES = "You have used all the searches for this turn. Give your answer now, as one line of JSON."
NOT_FOUND_YET = ("No search in this conversation found a layer with the id {id}. Download only an id from "
                 + "your search results, or search first.")
# Written into the history after a download, so the model knows how it went.
DOWNLOAD_DONE = ("Your download gave: {line}\nIf the user asks whether it downloaded, answer yes or no "
                 + "from that line, plainly.")
# A refusal's line starts with this, so the panel and the model both read the outcome first.
NOT_DOWNLOADED = "Not downloaded. "
# Written into the history after each change to the map, so the model can name it in an undo.
CHANGED = "Turn {turn} changed the map: {what}."
UNDONE = "Turn {turn}'s change was undone: {what}."
NOTHING_TO_UNDO = "There is no change to the map to undo."
NO_SUCH_CHANGE = "Turn {turn} made no change to the map that can still be undone."

# Confirm first: the reply, the history lines, and what the model is told on the next sentence.
CONFIRM_REPLY = "This will {change}. Say yes or no."
WAITING_KEPT = "Turn {turn} changed nothing yet and waits for a yes or no: {change}."
WAITING_QUESTION = "You asked to confirm: {change}. Is this a yes, a no, or a new request?"
WAITING_DROPPED = "The change that waited for a yes or no was dropped, nothing was changed: {change}."
NOTHING_WAITING = ("Nothing is waiting for a yes or no. Give the step for what the user said, as one line "
                   + "of JSON.")
CONFIRMED_REPLY = "Done: {change}."
CANCELLED_REPLY = "Cancelled, nothing was changed."
NOTHING_LEFT = "Nothing was changed: the layers of that change are no longer on the map."

# Measures: what the model is told, and the start of a refused measure's line.
MEASURED = "Your measure gave: {line}\nSay the result to the user in your answer, or measure again."
NOT_MEASURED = "Not measured. "
NOT_FOUND_TO_MEASURE = ("No search in this conversation found a layer with the id {id}. Measure only ids from "
                        + "your search results, or search first.")
NEEDS_TWO_LAYERS = "The measure {op} needs two layers: give both \"a\" and \"b\"."
NO_MORE_MEASURES = "You have used all the measures for this turn. Give your answer now, as one line of JSON."
# A measure downloads the layers' shapes first, so it gets the same time as a download.
MEASURE_TIMEOUT = 330
MEASURE_DEADLINE = 75

# Put in front of the history, so the model reads it as what already happened.
HISTORY = ("The conversation so far, oldest first. Earlier search results are in it: answer from them, or "
           + "download one of them, without searching again, unless the user asks for something else.\n"
           + "{lines}\n\nThe new sentence:\n")
# Sent back when the model never gave a step it was allowed to, so the panel does not stay blank.
NO_STEP_REPLY = "Sorry, I could not work that out, so nothing was changed or downloaded. Please say it again."

# The search service allows a big layer up to 5 minutes, which layers.py uses through /download.
DOWNLOAD_TIMEOUT = 330
# A spoken download is stopped sooner, so its result line reaches the headset before the
# headset's own 120 s timeout. The biggest group measured took about 20 s.
DOWNLOAD_DEADLINE = 75

SERVER_WORDS = {"geoserver": "team GeoServer", "emodnet": "EMODnet"}


def load_voice_prompt() -> dict:
    """Read voice-prompt.json, on every request so an edit applies on a container restart."""
    with open(VOICE_PROMPT_PATH, encoding="utf-8") as fh:
        return json.load(fh)


async def start_conversation(client: httpx.AsyncClient) -> str:
    """Open a new BUas conversation and return its chat_key."""
    response = await client.post(
        f"{BUAS_URL}/init_assistant",
        json={"user_key": BUAS_USER_KEY, "assistant_key": BUAS_ASSISTANT_KEY},
    )
    response.raise_for_status()
    # Wrong keys still answer 200, with {"error": "User not found", "status": "Failed"}.
    body = response.json()
    if "chat_key" not in body:
        raise RuntimeError("the language model refused to start a conversation (" + str(body.get("error"))
                           + "). Check BUAS_USER_KEY and BUAS_ASSISTANT_KEY in Voice/.env.")
    return body["chat_key"]


async def ask(client: httpx.AsyncClient, chat_key: str, message: str) -> str:
    """Send one message in a BUas conversation and return the reply, which is plain text."""
    response = await client.post(
        f"{BUAS_URL}/ask_assistant",
        json={
            "user_key": BUAS_USER_KEY,
            "assistant_key": BUAS_ASSISTANT_KEY,
            "chat_key": chat_key,
            "message": message,
        },
    )
    response.raise_for_status()
    return response.text


async def ask_for_step(client: httpx.AsyncClient, chat_key: str, message: str, problems: list[str]) -> dict | None:
    """Send a message and read the model's step, asking once more if the reply is not one.

    Args:
        client: An open HTTP client.
        chat_key: The conversation.
        message: What to send.
        problems: Replies that were not a step are added here, for the caller to see.

    Returns:
        The step from checks.parse_step, or None if both replies were not a step.
    """
    reply = await ask(client, chat_key, message)
    step = checks.parse_step(reply)
    if step is not None:
        return step

    problems.append(reply[:300])
    reply = await ask(client, chat_key, ONLY_JSON)
    step = checks.parse_step(reply)
    if step is None:
        problems.append(reply[:300])
    return step


async def search_catalogue(client: httpx.AsyncClient, query: str, region: list[float] | None) -> dict:
    """Ask the search service for the layers closest to the model's search words.

    With a region, each result also says whether its layer's area overlaps the map ("on_map").
    """
    body = {"query": query, "per_server": RESULTS_PER_SERVER}
    if region is not None:
        body["region"] = region
    response = await client.post(f"{SEARCH_URL}/search", json=body)
    response.raise_for_status()
    return response.json()


def results_message(found: dict) -> str:
    """Write a search's results as the message the model gets back, one layer per line."""
    header = "Search results for " + json.dumps(found["query"]) + ":\n"
    if found["nothing_close"]:
        return header + "Nothing in the catalogue is close to that."

    lines = []
    for source in ("geoserver", "emodnet"):
        for layer in found["results"][source]:
            on_map = layer.get("on_map", "unknown")
            lines.append(layer["id"] + ": " + layer["spoken"] + " (" + layer["group"] + "), closeness "
                         + format(layer["meaning"], ".2f") + ", on the map's area: " + on_map)
    return header + "\n".join(lines)


def search_results(found: dict) -> dict:
    """A search's results as the headset lists them: every layer of both servers, not only the picks.

    Returns:
        {"geoserver": [{"id", "spoken", "group", "meaning", "on_map"}, ...], "emodnet": [...]},
        in the order the search gave them, closest first.
    """
    results: dict[str, list[dict]] = {"geoserver": [], "emodnet": []}
    for source in results:
        for layer in found["results"][source]:
            results[source].append({
                "id": layer["id"],
                "spoken": layer["spoken"],
                "group": layer["group"],
                "meaning": layer["meaning"],
                "on_map": layer.get("on_map", "unknown"),
            })
    return results


def closeness(layer: dict) -> float:
    """A picked layer's meaning score, for sorting the closest first."""
    return layer["meaning"]


async def picked_layers(client: httpx.AsyncClient, ids: list[str], scores: dict, version: str) -> dict:
    """Look the picked ids up in the catalogue and sort them by the server they are on.

    Args:
        client: An open HTTP client.
        ids: The picked ids.
        scores: The meaning score of every layer found in this conversation, by id.
        version: The catalogue version the ids were found in.

    Returns:
        {"geoserver": [{"id", "spoken", "group", "name", "meaning"}, ...], "emodnet": [...]},
        closest first. Both lists are empty when the catalogue has changed since, because the
        ids then mean other layers.
    """
    picks: dict[str, list[dict]] = {"geoserver": [], "emodnet": []}
    if not ids:
        return picks

    response = await client.post(f"{SEARCH_URL}/layers", json={"ids": ids})
    response.raise_for_status()
    looked_up = response.json()
    if looked_up["version"] != version:
        return picks

    for layer in looked_up["layers"]:
        picks[layer["source"]].append({
            "id": layer["id"],
            "spoken": layer["spoken"],
            "group": layer["group"],
            "name": layer["name"],
            "meaning": scores[layer["id"]],
        })
    for source in picks:
        picks[source].sort(key=closeness, reverse=True)
    return picks


def where_from(layer: dict) -> str:
    """The sea or theme and the server of a catalogue layer, "North Sea, team GeoServer".

    Several layers share a title ("Wind Farms" is on 4 seas), so a line names both.
    """
    parts = []
    group = layer.get("group")
    if isinstance(group, str) and group:
        parts.append(group)
    server = SERVER_WORDS.get(layer.get("source"), "")
    if server:
        parts.append(server)
    return ", ".join(parts)


def source_of(layer_id: str) -> str:
    """The server an id is on, from its first letter: G is the team GeoServer, E is EMODnet."""
    if layer_id.upper().startswith("G"):
        return "geoserver"
    if layer_id.upper().startswith("E"):
        return "emodnet"
    return ""


def merged_members(members: list) -> int:
    """How many of a group's members gave objects in the region, and so were merged."""
    count = 0
    for member in members:
        if not isinstance(member, dict):
            continue
        objects = member.get("objects")
        if isinstance(objects, int) and objects > 0:
            count += 1
    return count


def download_result(layer: dict, status: int, body: dict, took_ms: int) -> dict:
    """The result of one download as it goes back to the caller: counts and one line of text.

    This is the only place the result and its line are made. Nothing of the downloaded layer
    itself (the entry, the PNG, the shapes, the colours) is copied into it.

    Args:
        layer: The catalogue entry that was downloaded: "source", "name", "spoken" and "group".
        status: The status the search service's /download answered with, 0 if it did not answer.
        body: Its JSON answer: the downloaded layer, or {"error": the refusal sentence}.
        took_ms: How long the download took.

    Returns:
        {"ok", "source", "name", "title", "kind", "features", "objects", "line", "took_ms"}.
        A refusal has "ok" false, "kind" "" and its sentence as "line".

    Raises:
        KeyError: If a 200 answer lacks a field the line needs.
    """
    result = {
        "ok": False,
        "source": layer["source"],
        "name": layer["name"],
        "title": layer["spoken"],
        "kind": "",
        "features": 0,
        "objects": 0,
        "line": "",
        "took_ms": took_ms,
    }
    where = where_from(layer)

    if status != 200:
        error = body.get("error")
        if not isinstance(error, str) or not error:
            error = "The download of " + layer["spoken"] + " failed (HTTP " + str(status) + ")."
        if where:
            error = error + " (" + where + ")"
        result["line"] = NOT_DOWNLOADED + error
        return result

    title = body["title"]
    described = title
    if where:
        described = title + " (" + where + ")"
    start = "Downloaded " + described + " on the helper: "

    if body["kind"] == "picture":
        line = start + "picture " + str(body["width"]) + "×" + str(body["height"]) + "."
    elif body["kind"] == "group":
        line = start + str(merged_members(body["members"])) + " layers merged, " + str(body["objects"]) + " objects."
    else:
        line = start + str(body["features"]) + " shapes, " + str(body["objects"]) + " objects."

    result["ok"] = True
    result["kind"] = body["kind"]
    result["title"] = title
    if body["kind"] != "picture":
        result["features"] = body["features"]
        result["objects"] = body["objects"]
    result["line"] = line
    return result


async def download_found(layer_id: str, version: str, region: list[float] | None, region_problem: str = "") -> dict:
    """Download a layer a search found, here on the helper, and keep only its download_result.

    Every way it can go wrong, the search service down included, comes back as a result with
    "ok" false, so the caller always gets a line to show.

    Args:
        layer_id: The id, which a search in this conversation returned.
        version: The catalogue version that search was in.
        region: [minx, miny, maxx, maxy] in EPSG:3035, or None when the caller's was unreadable.
        region_problem: What was wrong with the caller's region, when region is None.
    """
    nobody = {"source": source_of(layer_id), "name": "", "spoken": layer_id, "group": ""}

    async with httpx.AsyncClient(timeout=DOWNLOAD_TIMEOUT) as client:
        try:
            response = await client.post(f"{SEARCH_URL}/layers", json={"ids": [layer_id]})
            response.raise_for_status()
            looked_up = response.json()
            looked_up_version = looked_up["version"]
            looked_up_layers = looked_up["layers"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            message = ("The download of " + layer_id + " did not start: the search service could not look it up ("
                       + type(exc).__name__ + ").")
            return download_result(nobody, 0, {"error": message}, 0)

        if looked_up_version != version:
            # The ids now mean other layers, so downloading this one would fetch the wrong layer.
            message = "The layer list has changed since that search, so " + layer_id + " is another layer now. Search again."
            return download_result(nobody, 409, {"error": message}, 0)
        if not looked_up_layers:
            message = "The layer list has no layer " + layer_id + ". Search again."
            return download_result(nobody, 404, {"error": message}, 0)
        layer = looked_up_layers[0]

        if region is None:
            message = "Nothing was downloaded, because the map's region the headset sent is unreadable: " + region_problem
            return download_result(layer, 400, {"error": message}, 0)

        body = {"source": layer["source"], "name": layer["name"], "region": region}
        started = time.perf_counter()
        try:
            response = await asyncio.wait_for(client.post(f"{SEARCH_URL}/download", json=body), DOWNLOAD_DEADLINE)
        except TimeoutError:
            took_ms = round((time.perf_counter() - started) * 1000)
            message = ("The download of " + layer["spoken"] + " took longer than " + str(DOWNLOAD_DEADLINE)
                       + " seconds, so the helper stopped it.")
            return download_result(layer, 0, {"error": message}, took_ms)
        except httpx.HTTPError as exc:
            took_ms = round((time.perf_counter() - started) * 1000)
            message = ("The download of " + layer["spoken"] + " did not finish: the search service did not answer ("
                       + type(exc).__name__ + ").")
            return download_result(layer, 0, {"error": message}, took_ms)
        took_ms = round((time.perf_counter() - started) * 1000)

    try:
        answer = response.json()
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    try:
        return download_result(layer, response.status_code, answer, took_ms)
    except (KeyError, TypeError) as exc:
        message = ("The download of " + layer["spoken"] + " came back without its counts ("
                   + type(exc).__name__ + " " + str(exc) + ").")
        return download_result(layer, 0, {"error": message}, took_ms)


def measure_result(op: str, titles: list[str], status: int, body: dict, took_ms: int) -> dict:
    """The result of one measure as it goes back to the caller and into the history.

    Args:
        op: The question asked, one of checks.MEASURE_OPS.
        titles: The spoken titles of the layers measured, a first, then b if there is one.
        status: The status the search service's /measure answered with, 0 if it did not answer.
        body: Its JSON answer: {"line", "value", "unit", "details", ...}, or {"error": sentence}.
        took_ms: How long the measure took.

    Returns:
        {"ok", "op", "a", "b", "value", "unit", "line", "details", "took_ms"}. A refusal has "ok"
        false, "value" None and its sentence as "line".
    """
    result = {"ok": False, "op": op, "a": "", "b": "", "value": None, "unit": "", "line": "", "details": [],
              "took_ms": took_ms}
    if titles:
        result["a"] = titles[0]
    if len(titles) > 1:
        result["b"] = titles[1]

    if status != 200:
        error = body.get("error")
        if not isinstance(error, str) or not error:
            error = "The measure " + op + " failed (HTTP " + str(status) + ")."
        result["line"] = NOT_MEASURED + error
        return result

    line = body.get("line")
    if not isinstance(line, str) or not line:
        result["line"] = NOT_MEASURED + "The measure " + op + " came back without its sentence."
        return result

    details = body.get("details")
    if not isinstance(details, list):
        details = []
    unit = body.get("unit")
    if not isinstance(unit, str):
        unit = ""
    result["ok"] = True
    result["value"] = body.get("value")
    result["unit"] = unit
    result["line"] = line
    result["details"] = details
    return result


async def measure_on_map(op: str, map_names: list[str], others: list[str], region: list[float] | None,
                         region_problem: str = "") -> dict:
    """Measure layers that are on the map, by their names there; "against" compares the first with others.

    Works for layers the helper downloaded, whose map names are their spoken titles and server.
    Every failure comes back as a result with "ok" false, as in measure_found.
    """
    if region is None:
        message = "Nothing was measured, because the map's region the headset sent is unreadable: " + region_problem
        return measure_result(op, map_names, 400, {"error": message}, 0)

    second = None
    if len(map_names) > 1:
        second = {"map_name": map_names[1]}
    other_names = []
    for name in others:
        other_names.append({"map_name": name})
    body = {"op": op, "a": {"map_name": map_names[0]}, "b": second, "others": other_names, "region": region}
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=MEASURE_TIMEOUT) as client:
        try:
            response = await asyncio.wait_for(client.post(f"{SEARCH_URL}/measure", json=body), MEASURE_DEADLINE)
        except TimeoutError:
            took_ms = round((time.perf_counter() - started) * 1000)
            message = "The measure took longer than " + str(MEASURE_DEADLINE) + " seconds, so the helper stopped it."
            return measure_result(op, map_names, 0, {"error": message}, took_ms)
        except httpx.HTTPError as exc:
            took_ms = round((time.perf_counter() - started) * 1000)
            message = "The measure did not finish: the search service did not answer (" + type(exc).__name__ + ")."
            return measure_result(op, map_names, 0, {"error": message}, took_ms)
    took_ms = round((time.perf_counter() - started) * 1000)
    try:
        answer = response.json()
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    return measure_result(op, map_names, response.status_code, answer, took_ms)


async def measure_found(op: str, layer_ids: list[str], version: str, region: list[float] | None,
                        region_problem: str = "") -> dict:
    """Measure one or two layers a search found, on the search service, and keep its measure_result.

    Every way it can go wrong, the search service down included, comes back as a result with "ok"
    false, so the model and the caller always get a line.

    Args:
        op: One of checks.MEASURE_OPS.
        layer_ids: The ids, a first, then b for a question about two layers. A search in this
            conversation returned each.
        version: The catalogue version that search was in.
        region: [minx, miny, maxx, maxy] in EPSG:3035, or None when the caller's was unreadable.
        region_problem: What was wrong with the caller's region, when region is None.
    """
    async with httpx.AsyncClient(timeout=MEASURE_TIMEOUT) as client:
        try:
            response = await client.post(f"{SEARCH_URL}/layers", json={"ids": layer_ids})
            response.raise_for_status()
            looked_up = response.json()
            looked_up_version = looked_up["version"]
            looked_up_layers = looked_up["layers"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            message = ("The search service could not look up " + " and ".join(layer_ids) + " ("
                       + type(exc).__name__ + ").")
            return measure_result(op, layer_ids, 0, {"error": message}, 0)

        if looked_up_version != version:
            message = "The layer list has changed since that search, so the ids mean other layers now. Search again."
            return measure_result(op, layer_ids, 409, {"error": message}, 0)

        by_id = {}
        for layer in looked_up_layers:
            by_id[layer["id"]] = layer
        layers = []
        for layer_id in layer_ids:
            if layer_id not in by_id:
                message = "The layer list has no layer " + layer_id + ". Search again."
                return measure_result(op, layer_ids, 404, {"error": message}, 0)
            layers.append(by_id[layer_id])

        titles = []
        for layer in layers:
            titles.append(layer["spoken"])

        if region is None:
            message = "Nothing was measured, because the map's region the headset sent is unreadable: " + region_problem
            return measure_result(op, titles, 400, {"error": message}, 0)

        second = None
        if len(layers) > 1:
            second = {"source": layers[1]["source"], "name": layers[1]["name"]}
        body = {"op": op, "a": {"source": layers[0]["source"], "name": layers[0]["name"]}, "b": second,
                "region": region}
        started = time.perf_counter()
        try:
            response = await asyncio.wait_for(client.post(f"{SEARCH_URL}/measure", json=body), MEASURE_DEADLINE)
        except TimeoutError:
            took_ms = round((time.perf_counter() - started) * 1000)
            message = "The measure took longer than " + str(MEASURE_DEADLINE) + " seconds, so the helper stopped it."
            return measure_result(op, titles, 0, {"error": message}, took_ms)
        except httpx.HTTPError as exc:
            took_ms = round((time.perf_counter() - started) * 1000)
            message = "The measure did not finish: the search service did not answer (" + type(exc).__name__ + ")."
            return measure_result(op, titles, 0, {"error": message}, took_ms)
        took_ms = round((time.perf_counter() - started) * 1000)

    try:
        answer = response.json()
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    return measure_result(op, titles, response.status_code, answer, took_ms)


def new_state() -> dict:
    return {"history": [], "found": [], "scores": {}, "version": "", "turn": 0, "changes": [], "waiting": None,
            "used_at": 0.0}


def operations_text(operations: list[dict]) -> str:
    """Operations as words for the history: "hide Bathymetry, Shipping Lanes; show Wind Farms"."""
    parts = []
    for operation in operations:
        parts.append(operation["action"] + " " + ", ".join(operation["layers"]))
    return "; ".join(parts)


def layers_changed(operations: list[dict]) -> int:
    """How many different layers the operations touch."""
    names = []
    for operation in operations:
        for layer in operation["layers"]:
            if layer not in names:
                names.append(layer)
    return len(names)


def reverse_of(operations: list[dict], shown: list[str] | None) -> list[dict]:
    """The operations that put the map back as it was before these, layer by layer.

    Args:
        operations: The checked operations, in the order they are applied.
        shown: The names of the layers that were on before them, as the headset sent them.
            None when the headset did not send them: then hide is undone by show and the
            other way round, which is wrong only for a layer that was already in that state.

    Returns:
        [{"action": "show", "layers": [...]}, {"action": "hide", "layers": [...]}], with only
        the layers whose state really changed, and without the empty ones.
    """
    # Each layer's state before the first operation that touched it.
    was_on = {}
    now_on = set()
    if shown is not None:
        now_on = set(shown)
    for operation in operations:
        for layer in operation["layers"]:
            if layer not in was_on:
                if shown is None:
                    was_on[layer] = operation["action"] != "show"
                else:
                    was_on[layer] = layer in now_on
            if operation["action"] == "show":
                now_on.add(layer)
            elif operation["action"] == "hide":
                now_on.discard(layer)
            elif layer in now_on:
                now_on.discard(layer)
            else:
                now_on.add(layer)

    show_again = []
    hide_again = []
    for layer, before in was_on.items():
        after = layer in now_on
        if shown is None:
            after = not before
        if before and not after:
            show_again.append(layer)
        if after and not before:
            hide_again.append(layer)

    reverse = []
    if show_again:
        reverse.append({"action": "show", "layers": show_again})
    if hide_again:
        reverse.append({"action": "hide", "layers": hide_again})
    return reverse


def take_change(changes: list[dict], turn_number: int | None) -> dict | None:
    """Remove and return the change to undo: that turn's, or the latest one when no turn is named."""
    if not changes:
        return None
    if turn_number is None:
        return changes.pop()
    for index, change in enumerate(changes):
        if change["turn"] == turn_number:
            return changes.pop(index)
    return None


def history_lines(history: list[dict]) -> str:
    """The history as the model reads it: one entry per message, "AugGIS:" for ours, "You:" for its."""
    lines = []
    for entry in history:
        if entry["who"] == "model":
            lines.append("You: " + entry["text"])
        else:
            lines.append("AugGIS: " + entry["text"])
    return "\n".join(lines)


def forget_old_conversations() -> None:
    now = time.time()
    old_keys = []
    for conversation_id, state in CONVERSATIONS.items():
        if now - state["used_at"] > FORGET_AFTER_SECONDS:
            old_keys.append(conversation_id)
    for conversation_id in old_keys:
        del CONVERSATIONS[conversation_id]


def state_of(conversation_id: str) -> dict:
    """The kept conversation, or an empty one for a new id or after a restart."""
    forget_old_conversations()
    if conversation_id in CONVERSATIONS:
        return CONVERSATIONS[conversation_id]
    return new_state()


def ours(text: str) -> dict:
    """A history entry for a message AugGIS sent the model."""
    return {"who": "auggis", "text": text}


def earlier_turn(follows: int | None, turn_number: int) -> int | None:
    """The turn an answer says it builds on, if that is a turn before this one."""
    if follows is None:
        return None
    if follows < 1 or follows >= turn_number:
        return None
    return follows


def back_to_model(notes: dict, message: str) -> dict:
    """The values that send the model another message and ask for its next step."""
    return {"message": message, "history": notes["history"] + [ours(message)], "next": "model"}


def out_of_steps(notes: dict) -> bool:
    return notes["steps_taken"] >= MAX_STEPS_PER_TURN


def give_up(notes: dict, problem: str) -> dict:
    return {"problems": notes["problems"] + [problem], "next": "failed"}


def recorded(notes: dict, operations: list[dict]) -> dict:
    """The values that record a change to the map, with its reverse, for undo."""
    change = {"turn": notes["turn"], "did": operations, "undo": reverse_of(operations, notes["shown"])}
    line = CHANGED.replace("{turn}", str(notes["turn"])).replace("{what}", operations_text(operations))
    return {"changes": notes["changes"] + [change], "history": notes["history"] + [ours(line)]}


def failed_values(notes: dict) -> dict:
    """What a turn that failed ends with: nothing changed, and a change asked about still waits."""
    return {"operations": [], "kind": "failed", "reply": NO_STEP_REPLY, "waiting": notes["asked"], "asked": None}


async def start(notes: dict) -> dict:
    """Open a fresh model conversation and write the sentence, with the whole history in front of it."""
    prompt = notes["prompt"]
    turn_message = prompt["turn"].replace("{turn}", str(notes["turn"]))
    turn_message = turn_message.replace("{layers}", json.dumps(notes["map_layers"]))
    turn_message = turn_message.replace("{sentence}", notes["sentence"])
    if notes["asked"] is not None:
        change = operations_text(notes["asked"]["operations"])
        turn_message = turn_message + "\n" + WAITING_QUESTION.replace("{change}", change)

    first = prompt["instructions"]
    if notes["history"]:
        first = first + HISTORY.replace("{lines}", history_lines(notes["history"]))

    chat_key = await start_conversation(notes["client"])
    return {"chat_key": chat_key, "message": first + turn_message,
            "history": notes["history"] + [ours(turn_message)], "next": "model"}


# The step that handles each kind of step the model gives.
ROUTES = {
    "search": "search",
    "download": "download",
    "measure": "measure",
    "answer": "check",
    "undo": "undo",
    "ask": "ask_back",
    "yes": "apply_waiting",
    "no": "drop_waiting",
}


async def model(notes: dict) -> dict:
    """Send the message and read the model's step, asking once more if the reply is not one."""
    problems = list(notes["problems"])
    step = await ask_for_step(notes["client"], notes["chat_key"], notes["message"], problems)
    values = {"problems": problems, "steps_taken": notes["steps_taken"] + 1, "step": step}
    if step is None:
        values["next"] = "failed"
        return values
    values["history"] = notes["history"] + [{"who": "model", "text": json.dumps(step)}]
    values["next"] = ROUTES[step["action"]]
    return values


async def search(notes: dict) -> dict:
    query = notes["step"]["query"]
    if out_of_steps(notes):
        return give_up(notes, "the model kept searching and never answered")
    for done in notes["searches"]:
        if done["query"] == query:
            return back_to_model(notes, ALREADY_SEARCHED)
    if len(notes["searches"]) >= MAX_SEARCHES_PER_TURN:
        return back_to_model(notes, NO_MORE_SEARCHES)

    found = await search_catalogue(notes["client"], query, notes["region"])
    found_ids = list(notes["found"])
    scores = dict(notes["scores"])
    version = notes["version"]
    if found["version"] != version:
        # The catalogue changed since the earlier searches, so their ids no longer hold.
        found_ids = []
        scores = {}
        version = found["version"]
    for source in ("geoserver", "emodnet"):
        for layer in found["results"][source]:
            if layer["id"] not in found_ids:
                found_ids.append(layer["id"])
            # A layer found again keeps the score of the latest search.
            scores[layer["id"]] = layer["meaning"]
    done = {"query": found["query"], "nothing_close": found["nothing_close"], "results": search_results(found)}

    values = back_to_model(notes, results_message(found) + NEXT_STEP)
    values["found"] = found_ids
    values["scores"] = scores
    values["version"] = version
    values["searches"] = notes["searches"] + [done]
    return values


async def download(notes: dict) -> dict:
    step = notes["step"]
    layer_id = checks.valid_download(step["id"], notes["found"])
    if layer_id is None:
        if out_of_steps(notes):
            return give_up(notes, "the model kept asking to download layers no search found, and never answered")
        values = back_to_model(notes, NOT_FOUND_YET.replace("{id}", step["id"]) + NEXT_STEP)
        problem = "the model asked to download " + step["id"] + ", which no search in this conversation found"
        values["problems"] = notes["problems"] + [problem]
        return values

    result = await download_found(layer_id, notes["version"], notes["region"], notes["region_problem"])
    line = DOWNLOAD_DONE.replace("{line}", result["line"])
    # The download step may also change the map, which check looks at next.
    return {"downloads": notes["downloads"] + [result], "history": notes["history"] + [ours(line)],
            "next": "check"}


async def measure(notes: dict) -> dict:
    """Measure found layers, write the result into the history, and give it back to the model to word."""
    step = notes["step"]
    if out_of_steps(notes):
        return give_up(notes, "the model kept measuring and never answered")
    if len(notes["measures"]) >= MAX_MEASURES_PER_TURN:
        return back_to_model(notes, NO_MORE_MEASURES)

    named = [step["a"]]
    if step["op"] in checks.TWO_LAYER_OPS:
        if step["b"] is None:
            return back_to_model(notes, NEEDS_TWO_LAYERS.replace("{op}", step["op"]) + NEXT_STEP)
        named.append(step["b"])

    # A layer on the map is measured by its own name, so the answer is about what is on the table.
    on_map = {}
    for name in notes["map_layers"]:
        on_map[name.lower()] = name

    map_names = []
    layer_ids = []
    for raw_id in named:
        map_name = on_map.get(raw_id.strip().lower())
        if map_name is not None:
            map_names.append(map_name)
            continue
        layer_id = checks.valid_download(raw_id, notes["found"])
        if layer_id is None:
            values = back_to_model(notes, NOT_FOUND_TO_MEASURE.replace("{id}", raw_id) + NEXT_STEP)
            problem = "the model asked to measure " + raw_id + ", which is not on the map and no search found"
            values["problems"] = notes["problems"] + [problem]
            return values
        layer_ids.append(layer_id)

    others = []
    if step["op"] == "against":
        for name in notes["map_layers"]:
            if name not in map_names:
                others.append(name)

    if map_names and not layer_ids:
        result = await measure_on_map(step["op"], map_names, others, notes["region"], notes["region_problem"])
    else:
        result = await measure_found(step["op"], layer_ids, notes["version"], notes["region"], notes["region_problem"])
    values = back_to_model(notes, MEASURED.replace("{line}", result["line"]) + NEXT_STEP)
    values["measures"] = notes["measures"] + [result]
    return values


def measure_lines(measures: list[dict]) -> str:
    lines = []
    for done in measures:
        lines.append(done["line"])
    return "\n".join(lines)


async def check(notes: dict) -> dict:
    """Check an answer's or a download's changes to the map, and decide whether to ask first."""
    step = notes["step"]
    operations = checks.valid_operations(step["operations"], notes["map_layers"])
    problems = notes["problems"]
    if step["operations"] and not operations:
        # The reply may still say a layer was changed, so the caller is told it was not.
        problems = problems + ["the model asked to change layers that are not on the map"]

    pick_ids = []
    if step["action"] == "answer":
        pick_ids = checks.valid_picks(step["layers"], notes["found"])

    reply = step["reply"]
    if notes["downloads"]:
        reply = notes["downloads"][-1]["line"]
    elif not reply and notes["measures"]:
        reply = measure_lines(notes["measures"])

    values = {"operations": operations, "pick_ids": pick_ids, "problems": problems, "reply": reply,
              "follows": earlier_turn(step["follows"], notes["turn"]), "understood": step["understood"]}

    many_layers = layers_changed(operations) >= CONFIRM_FROM_LAYERS
    ask_first = many_layers or step["confirm"]
    if operations and ask_first:
        values["next"] = "confirm"
    else:
        values["next"] = "apply"
    return values


async def confirm(notes: dict) -> dict:
    """Keep the change as waiting, change nothing, and ask yes or no."""
    change = operations_text(notes["operations"])
    reply = CONFIRM_REPLY.replace("{change}", change)
    if notes["downloads"]:
        reply = notes["downloads"][-1]["line"] + "\n" + reply
    line = WAITING_KEPT.replace("{turn}", str(notes["turn"])).replace("{change}", change)
    return {"waiting": {"turn": notes["turn"], "operations": notes["operations"]}, "operations": [],
            "kind": "confirm", "reply": reply, "history": notes["history"] + [ours(line)], "next": "end"}


async def apply(notes: dict) -> dict:
    """Send the checked change and record it for undo."""
    values = {"kind": "done", "next": "end"}
    if notes["measures"]:
        values["kind"] = "measured"
    elif notes["follows"] is not None:
        values["kind"] = "follow-up"
    if notes["operations"]:
        values.update(recorded(notes, notes["operations"]))
    return values


def nothing_waiting(notes: dict) -> dict:
    """A yes or a no with nothing asked about: the model is asked for the right step."""
    if out_of_steps(notes):
        return give_up(notes, "the model answered yes or no with nothing waiting, and never answered")
    return back_to_model(notes, NOTHING_WAITING)


async def apply_waiting(notes: dict) -> dict:
    """A yes: check the waiting change again, send it, and record it for undo."""
    asked = notes["asked"]
    if asked is None:
        return nothing_waiting(notes)

    # A layer that left the map since the question is skipped.
    operations = checks.valid_operations(asked["operations"], notes["map_layers"])
    values = {"asked": None, "operations": operations, "kind": "confirmed", "next": "end"}
    if not operations:
        values["reply"] = NOTHING_LEFT
        return values

    values.update(recorded(notes, operations))
    reply = notes["step"]["reply"]
    if not reply:
        reply = CONFIRMED_REPLY.replace("{change}", operations_text(operations))
    values["reply"] = reply
    return values


async def drop_waiting(notes: dict) -> dict:
    """A no: forget the waiting change."""
    asked = notes["asked"]
    if asked is None:
        return nothing_waiting(notes)

    reply = notes["step"]["reply"]
    if not reply:
        reply = CANCELLED_REPLY
    line = WAITING_DROPPED.replace("{change}", operations_text(asked["operations"]))
    return {"asked": None, "kind": "cancelled", "reply": reply, "history": notes["history"] + [ours(line)],
            "next": "end"}


async def ask_back(notes: dict) -> dict:
    step = notes["step"]
    return {"kind": "clarify", "reply": step["question"], "choices": step["options"], "next": "end"}


async def undo(notes: dict) -> dict:
    step = notes["step"]
    changes = list(notes["changes"])
    undone = take_change(changes, step["turn"])
    if undone is None and step["turn"] is None:
        return {"kind": "done", "reply": NOTHING_TO_UNDO, "next": "end"}
    if undone is None:
        return {"kind": "done", "reply": NO_SUCH_CHANGE.replace("{turn}", str(step["turn"])), "next": "end"}

    # Only layers still on the map can be put back.
    operations = checks.valid_operations(undone["undo"], notes["map_layers"])
    reply = step["reply"]
    if not reply:
        reply = "Undone: " + operations_text(operations) + "."
    line = UNDONE.replace("{turn}", str(undone["turn"])).replace("{what}", operations_text(operations))
    return {"changes": changes, "operations": operations, "kind": "undone", "reply": reply,
            "history": notes["history"] + [ours(line)], "next": "end"}


async def failed(notes: dict) -> dict:
    values = failed_values(notes)
    values["next"] = "end"
    return values


STEPS = {
    "start": start,
    "model": model,
    "search": search,
    "download": download,
    "measure": measure,
    "check": check,
    "confirm": confirm,
    "apply": apply,
    "apply_waiting": apply_waiting,
    "drop_waiting": drop_waiting,
    "ask_back": ask_back,
    "undo": undo,
    "failed": failed,
}

# Which step may follow which. "end" is not a step: the runner stops there.
EDGES = {
    "start": ("model",),
    "model": ("search", "download", "measure", "check", "undo", "ask_back", "apply_waiting", "drop_waiting",
              "failed"),
    "search": ("model", "failed"),
    "download": ("check", "model", "failed"),
    "measure": ("model", "failed"),
    "check": ("confirm", "apply"),
    "confirm": ("end",),
    "apply": ("end",),
    "apply_waiting": ("end", "model", "failed"),
    "drop_waiting": ("end", "model", "failed"),
    "ask_back": ("end",),
    "undo": ("end",),
    "failed": ("end",),
}


async def run_steps(notes: dict) -> dict:
    """Run the turn's steps from "start" until one names "end", and return the notepad they filled.

    Each step reads the notepad and returns the values it changed, with "next". A next step that
    EDGES does not allow ends the turn as failed, and the values of the step that named it are
    thrown away.
    """
    current = "start"
    while current != "end":
        values = await STEPS[current](notes)
        following = values.pop("next")
        notes = dict(notes)
        if following not in EDGES[current]:
            problem = "the step " + current + " named " + following + " next, which the step table does not allow"
            notes["problems"] = notes["problems"] + [problem]
            notes.update(failed_values(notes))
            return notes
        notes.update(values)
        current = following
    return notes


async def turn(sentence: str, map_layers: list[str], ticket: dict, region: list[float] | None = None,
               region_problem: str = "", shown: list[str] | None = None) -> dict:
    """Continue a person's conversation with one new sentence.

    Args:
        sentence: What the person just said.
        map_layers: The names of the layers in the person's session, which may be shown or hidden.
        ticket: The "conversation" from the previous answer ({"id": ...}), or {} to start a new one.
        region: The session's [minx, miny, maxx, maxy] in EPSG:3035, for a download or a measure.
            None means checks.DEFAULT_REGION, unless region_problem says why it is missing.
        region_problem: What was wrong with the caller's region. Only a download or a measure is
            refused for it; showing, hiding and searching still work.
        shown: The names of the layers that are on right now, so a change can be undone to the
            real earlier state. None when the caller did not send them.

    Returns:
        {"operations": [{"action": "hide", "layers": [...]}, ...] to apply to the map,
         "picks": {"geoserver": [...], "emodnet": [...]} catalogue layers found for the person,
         "reply": what the model says back, or for a download its result line,
         "kind": "done", "confirm", "confirmed", "cancelled", "clarify", "follow-up", "undone",
             "measured" or "failed",
         "turn": this sentence's turn number,
         "choices": the options of a question asked back, else [],
         "understood": how the model understood a follow-up, else "",
         "follows": the earlier turn a follow-up builds on, else None,
         "downloads": [download_result, ...], 0 or 1 of them,
         "measures": [measure_result, ...], up to MAX_MEASURES_PER_TURN,
         "searches": [{"query", "nothing_close", "results"}, ...] run during this turn, each with
             every layer it found per server (search_results),
         "conversation": the ticket to send back with the next sentence,
         "problems": what went wrong on the way, such as a reply that was not a step. It can
             have entries although the turn worked, when a second try succeeded}

    Raises:
        httpx.HTTPError: If the language model or the search service did not answer. A
            download or a measure that fails is a result with "ok" false instead.
        RuntimeError: If the language model refused the keys.
    """
    if region is None and not region_problem:
        region = list(checks.DEFAULT_REGION)

    conversation_id = ticket.get("id")
    if not isinstance(conversation_id, str) or not conversation_id:
        conversation_id = uuid.uuid4().hex
    state = state_of(conversation_id)

    async with httpx.AsyncClient(timeout=180) as client:
        notes = {
            "prompt": load_voice_prompt(),
            "client": client,
            "sentence": sentence,
            "map_layers": map_layers,
            "region": region,
            "region_problem": region_problem,
            "shown": shown,
            "history": list(state["history"]),
            "found": list(state["found"]),
            "scores": dict(state["scores"]),
            "version": state["version"],
            "changes": list(state["changes"]),
            "turn": state["turn"] + 1,
            # The change that waited for this sentence's yes or no; a new waiting change goes in "waiting".
            "asked": state["waiting"],
            "waiting": None,
            "chat_key": "",
            "message": "",
            "step": None,
            "steps_taken": 0,
            "searches": [],
            "downloads": [],
            "measures": [],
            "problems": [],
            "operations": [],
            "pick_ids": [],
            "reply": NO_STEP_REPLY,
            "kind": "failed",
            "choices": [],
            "understood": "",
            "follows": None,
        }
        notes = await run_steps(notes)
        picks = await picked_layers(client, notes["pick_ids"], notes["scores"], notes["version"])

    history = notes["history"]
    if notes["asked"] is not None:
        # The sentence was a new request, so the change that waited for a yes or no is dropped.
        line = WAITING_DROPPED.replace("{change}", operations_text(notes["asked"]["operations"]))
        history = history + [ours(line)]

    kept = new_state()
    kept["history"] = history
    kept["found"] = notes["found"]
    kept["scores"] = notes["scores"]
    kept["version"] = notes["version"]
    kept["turn"] = notes["turn"]
    kept["changes"] = notes["changes"]
    kept["waiting"] = notes["waiting"]
    kept["used_at"] = time.time()
    CONVERSATIONS[conversation_id] = kept

    return {
        "operations": notes["operations"],
        "picks": picks,
        "reply": notes["reply"],
        "kind": notes["kind"],
        "turn": notes["turn"],
        "choices": notes["choices"],
        "understood": notes["understood"],
        "follows": notes["follows"],
        "downloads": notes["downloads"],
        "measures": notes["measures"],
        "searches": notes["searches"],
        "conversation": {"id": conversation_id},
        "problems": notes["problems"],
    }
