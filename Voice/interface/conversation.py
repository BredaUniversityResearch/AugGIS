"""One spoken sentence in a person's conversation with the language model.

The model decides what the sentence asks for. It works in steps, each one line of JSON:

    {"action": "search", "query": "bathymetry"}                 search the layer catalogue
    {"action": "measure", "op": "overlap", "a": "E4", "b": "E9"}   measure found layers, then go on
    {"action": "plan", "layers": {...}, "steps": [...]}            make a new layer, then go on
    {"action": "answer", "operations": [...], "layers": [...], "reply": "..."}   finished
    {"action": "download", "id": "E4", "operations": [...], "reply": "..."}   finished, download one layer
    {"action": "undo", "turn": 3, "reply": "..."}               finished, undo that turn's change
    {"action": "ask", "question": "...", "options": [...]}      finished, ask the user back
    {"action": "yes", "reply": "..."} / {"action": "no", ...}   finished, settle the waiting change

After a search, a measure or a plan the result is sent back to the model and it gives its next step. An
answer can change layers on the map ("operations"), list catalogue layers it found
("layers"), or both, and always says something back ("reply"). It may also carry "confirm",
"follows" (the earlier turn it builds on) and "understood" (how it read the request).

A download fetches one found layer for the caller's region and puts a shape layer on the session host's map; the
caller gets counts and one line (download_result).

The helper keeps nothing between sentences, the way a language model API keeps nothing between
calls. The conversation's state (every sentence, every search result, every step the model took,
every download's result line, the map changes with how to undo them, a change waiting for a yes, and
what the helper checks against: the ids the searches found and their catalogue version) travels with
each sentence as "state" and comes back updated. Whoever owns the conversation keeps it: a headset
its private chat, the session host the group chat. A helper restart therefore loses nothing. Each sentence
opens a fresh BUas conversation with the whole history; the copy BUas keeps is never used again.

Two kinds of chat. The group chat is the session's shared one and the only one that may do anything
but ask: the map, downloads, undo, made layers. The private chat is one person's and only asks:
search, measure and answer. A private turn that asks for anything else ends with a fixed reply
written here, whatever the model says. map_reset writes into a group chat's state that someone put
the map back as the session started.
"""

import asyncio
import json
import os
import time

import httpx

import checks
import session_api
from on_map import TYPE_PROPERTY

VOICE_PROMPT_PATH = os.getenv("VOICE_PROMPT_PATH", "/app/voice-prompt.json")
# The instructions sit beside the prompt file.
INSTRUCTIONS_NAME = "voice-instructions.md"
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
# Caps the history in a turn's first message so, with the instructions, it stays under the BUas conversation size
# limit (about 64 KB).
MAX_HISTORY_BYTES = 24_000
HISTORY_CUT = "(Earlier turns are left out to keep this short; ask again for anything from them you need.)"
NOT_YOUR_QUESTION = "Only {asker} can say yes or no to that change, because they asked for it. It is still waiting."
# A change to this many layers or more is asked about first (hand-picked).
CONFIRM_FROM_LAYERS = 3


GROUP = "group"
PRIVATE = "private"
# What a private chat may not do, by the model's step, with the reason sent back to the model.
# The private chat only asks: search, measure and answer. A step that would do more ends the turn with a
# fixed reply written here, so the model cannot promise what the private chat cannot do.
PRIVATE_FORBIDDEN = ("download", "plan", "undo", "yes", "no")
PRIVATE_REPLIES = {
    "download": "The private chat only answers questions, so nothing was downloaded. Downloads are done in the group chat.",
    "plan": "The private chat only answers questions, so no layer was made. New layers are made in the group chat.",
    "undo": "The private chat only answers questions, so nothing was undone. Undo is done in the group chat.",
    "yes": "The private chat only answers questions, and has no change waiting for a yes.",
    "no": "The private chat only answers questions, and has no change waiting for a yes or no.",
}
MAP_RESET_LINE = "{who} reset the map to how the session started at {at}."
MAP_RESET_FOR_MODEL = "Changes to the map before this can no longer be undone."
PRIVATE_NO_MAP = "This is the private chat, so nothing on the map was changed: say it in the group chat to change it."
# Replaces the model's reply when every layer it asked to change is missing from the headset's layer list, so the
# panel never says a layer was turned on when nothing was sent.
NOT_ON_MAP_REPLY = ("Nothing was changed: that layer is not in the layer list yet. A layer that was just made or "
                    "downloaded appears there once the host has added it.")

NOT_A_STEP = "Your last reply could not be used: {reason}. Send it again, corrected, as only the one line of JSON."
NEXT_STEP = "\n\nReply with your next step as one line of JSON."
ALREADY_SEARCHED = "You already have the results for that search. Give your answer now, as one line of JSON."
NO_MORE_SEARCHES = "You have used all the searches for this turn. Give your answer now, as one line of JSON."
NOT_FOUND_YET = ("No search in this conversation found a layer with the id {id}. Download only an id from "
                 + "your search results, or search first.")
# Added to a picture download's line: pictures are not put on the map yet.
DOWNLOAD_COMING_SOON = "Putting downloaded pictures on the map is coming soon."
# Written into the history after a download, so the model knows how it went.
DOWNLOAD_DONE = ("Your download gave: {line}\nIf the user asks whether it downloaded, answer yes or no "
                 + "from that line, plainly.")
# A refusal's line starts with this, so the panel and the model both read the outcome first.
NOT_DOWNLOADED = "Not downloaded. "
# Written into the history after each change to the map, so the model can name it in an undo.
CHANGED = "Turn {turn} changed the map: {what}."
UNDONE = "Turn {turn}'s change was undone: {what}."
ADDED = "Turn {turn} put new layers on the map, hidden: {names}. Undo hides them again; they cannot be deleted yet."
CANNOT_DELETE = ("A layer cannot be deleted from the session yet, because the team database has no way to remove "
                 + "one, so it stays in the layer menu under Other.")
NOTHING_TO_UNDO = "There is no change to the map to undo."
# What an undo of a colour change is called, on the panel and in the reply.
RECOLOUR_UNDONE = "Recolouring undone"
UNDONE_COLOUR_PART = RECOLOUR_UNDONE.lower() + " for "
# The types of the layers on the map and their colours, sent with each sentence for colour operations. A layer with
# more types than this lists only the first ones, so one huge legend does not crowd out the rest of the message.
MAX_TYPES_SHOWN = 25
TYPES_NOW = ("\n\nTypes of the layers on the map, with the colour each shows now and the colour name it is closest "
             + "to: {types}\n\n")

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
# How the helper worked a measure out. The panel shows it in full; the answer gets one short clause of it.
MEASURED_WORKING = ("Worked out as: {working}\nEnd your answer with one short clause saying how it was worked out, "
                    + "with the numbers it used (\"that is 19,177 MW over 37 farms\").")
# A layer on the table that came from a config is not online, so a measure of it uses the online layer a
# search found, which may hold other data; the answer has to say so.
MEASURED_ONLINE = ("This was measured on the online layer from {servers}, not on a layer on the table, which may "
                   + "hold different data. Say that in your answer, naming the server.")
# Says "the table's own data", not "the session host's database", which means nothing at the table.
MEASURED_TABLE = ("{names} was measured on its own data on the table. Say that in your answer in those plain words "
                  + "(\"measured on the table's own data\"), without naming a database or a host.")
NOT_MEASURED = "Not measured. "
NOT_FOUND_TO_MEASURE = ("No search in this conversation found a layer with the id {id}. Measure only ids from "
                        + "your search results, or search first.")
NEEDS_TWO_LAYERS = "The measure {op} needs two layers: give both \"a\" and \"b\"."
NO_MORE_MEASURES = "You have used all the measures for this turn. Give your answer now, as one line of JSON."
# A measure downloads first, so it gets a download's time; spoken, it stops at 35 s, so 3 in a turn beat the headset's 120 s.
MEASURE_TIMEOUT = 330
MEASURE_DEADLINE = 35

# Put in front of the history, so the model reads it as what already happened.
HISTORY = ("The conversation so far, oldest first. Earlier search results are in it: answer from them, or "
           + "download one of them, without searching again, unless the user asks for something else.\n"
           + "{lines}\n\nThe new sentence:\n")
# Sent back when the model never gave a step it was allowed to, so the panel does not stay blank.
NO_STEP_REPLY = "Sorry, I could not work that out, so nothing was changed or downloaded. Please say it again."
# The search service allows a big layer up to 5 minutes, which layers.py uses through /download.
DOWNLOAD_TIMEOUT = 330
# A spoken download is stopped sooner, so its result line reaches the headset before the
# headset's own 120 s timeout.
DOWNLOAD_DEADLINE = 75

SERVER_WORDS = {"geoserver": "team GeoServer", "emodnet": "EMODnet"}


def load_voice_prompt() -> dict:
    """Read voice-prompt.json, with voice-instructions.md as its "instructions", on every request so an
    edit applies on a container restart."""
    with open(VOICE_PROMPT_PATH, encoding="utf-8") as fh:
        prompt = json.load(fh)
    instructions_path = os.path.join(os.path.dirname(VOICE_PROMPT_PATH), INSTRUCTIONS_NAME)
    with open(instructions_path, encoding="utf-8") as fh:
        prompt["instructions"] = fh.read().strip() + "\n\n"
    return prompt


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
    step, reason = checks.read_step(reply)
    if step is not None:
        return step

    # The retry says what was wrong; a bare "reply with JSON" gets the same broken line back.
    problems.append(reason + " | " + reply[:300])
    reply = await ask(client, chat_key, NOT_A_STEP.replace("{reason}", reason))
    step, reason = checks.read_step(reply)
    if step is None:
        problems.append(reason + " | " + reply[:300])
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
            description = "no"
            if layer.get("has_description", False):
                description = "yes"
            lines.append(layer["id"] + ": " + layer["spoken"] + " (" + layer["group"] + "), closeness "
                         + format(layer["meaning"], ".2f") + ", on the map's area: " + on_map
                         + ", description: " + description)
    return header + "\n".join(lines)


def search_results(found: dict) -> dict:
    """A search's results as the headset lists them: every layer of both servers, not only the picks.

    Returns:
        {"geoserver": [{"id", "spoken", "group", "meaning", "on_map", "has_description"}, ...], "emodnet": [...]},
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
                "has_description": layer.get("has_description", False),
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
    start = described + " downloads: "

    if body["kind"] == "picture":
        line = start + "a picture of " + str(body["width"]) + "×" + str(body["height"]) + ". " + DOWNLOAD_COMING_SOON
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


async def download_found(layer_id: str, version: str, region: list[float] | None, region_problem: str = "",
                         session: dict | None = None) -> dict:
    """Download a found layer, put a shape layer on the session host's map, and return its download_result.

    Every way it can go wrong, the search service down included, comes back as a result with
    "ok" false, so the caller always gets a line to show.

    Args:
        layer_id: The id, which a search in this conversation returned.
        version: The catalogue version that search was in.
        region: [minx, miny, maxx, maxy] in EPSG:3035, or None when the caller's was unreadable.
        region_problem: What was wrong with the caller's region, when region is None.
        session: The session host and its table (session_api.parse_session); a downloaded shape layer is
            uploaded to that host, so it shows on every headset.
    """
    if session is None:
        session = session_api.empty_session()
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
        result = download_result(layer, response.status_code, answer, took_ms)
    except (KeyError, TypeError) as exc:
        message = ("The download of " + layer["spoken"] + " came back without its counts ("
                   + type(exc).__name__ + " " + str(exc) + ").")
        return download_result(layer, 0, {"error": message}, took_ms)

    is_shapes = result["ok"] and result["kind"] != "picture"
    if is_shapes:
        uploaded = await session_api.upload_download(session, answer["layer"])
        result["line"] = result["line"] + " " + uploaded["line"]
        added = [uploaded["name"]]
        # A layer that mixed geometries came split, one entry per geometry; each goes on the map as its own layer.
        for extra in answer.get("more_layers") or []:
            extra_uploaded = await session_api.upload_download(session, extra)
            result["line"] = result["line"] + " " + extra["name"] + ": " + extra_uploaded["line"]
            added.append(extra_uploaded["name"])
        result["added"] = names_given(added)
    return result


def names_given(names: list[str]) -> list[str]:
    kept = []
    for name in names:
        if name:
            kept.append(name)
    return kept


def added_change(notes: dict, names: list[str]) -> dict:
    """The values that record layers put on the map this turn as a change undo can take back.

    The team database cannot delete a layer, so undoing an added layer hides it instead."""
    change = {"turn": notes["turn"], "did": [{"action": "add", "layers": names}],
              "undo": [{"action": "hide", "layers": names}], "speaker": notes["speaker"], "added": names}
    line = ADDED.replace("{turn}", str(notes["turn"])).replace("{names}", ", ".join(names))
    return {"changes": notes["changes"] + [change], "history": notes["history"] + [ours(line)]}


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
              "working": "", "took_ms": took_ms}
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
    working = body.get("working")
    if not isinstance(working, str):
        working = ""
    result["ok"] = True
    result["value"] = body.get("value")
    result["unit"] = unit
    result["line"] = line
    result["details"] = details
    result["working"] = working
    return result


def lower_names(names: list[str]) -> list[str]:
    lowered = []
    for name in names:
        lowered.append(name.strip().lower())
    return lowered


async def measure_refs(op: str, refs: list[dict], titles: list[str], others: list[str], region: list[float] | None,
                       region_problem: str = "", field: str = "", settings: dict | None = None) -> dict:
    """Measure one or two layers on the search service, each named by its map name ({"map_name"}) or by its
    source and name (a layer a search found), and keep its measure_result. "against" compares the first with
    the other layers on the map, by their map names.

    Every way it can go wrong, the search service down included, comes back as a result with "ok" false, so
    the model and the caller always get a line.
    """
    if region is None:
        message = "Nothing was measured, because the map's region the headset sent is unreadable: " + region_problem
        return measure_result(op, titles, 400, {"error": message}, 0)

    second = None
    if len(refs) > 1:
        second = refs[1]
    other_names = []
    for name in others:
        other_names.append({"map_name": name})
    body = {"op": op, "a": refs[0], "b": second, "others": other_names, "region": region, "field": field}
    # "name" for shape; "order" and "count" for top.
    if settings is not None:
        body.update(settings)
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=MEASURE_TIMEOUT) as client:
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
    return {"history": [], "found": [], "scores": {}, "version": "", "turn": 0, "changes": [], "waiting": None}


def operations_text(operations: list[dict]) -> str:
    """Operations as words for the history: "hide Bathymetry, Shipping Lanes; colour Wind Farms (Planned) red"."""
    parts = []
    # An undone recolouring comes back as one operation per type, each with its own old colour; said once per layer
    # with all its types, or a six-type layer's undo read as six near-identical clauses.
    undone_types = {}
    for operation in operations:
        layers = ", ".join(operation["layers"])
        is_undone_colour = operation["action"] == checks.COLOUR_ACTION and operation.get("undo")
        if is_undone_colour:
            if layers not in undone_types:
                undone_types[layers] = []
                parts.append({"undone": layers})
            undone_types[layers].extend(operation["types"])
            continue
        part = operation["action"] + " " + layers
        if operation["action"] == checks.COLOUR_ACTION:
            part = part + " (" + ", ".join(operation["types"]) + ") " + operation["name"]
        parts.append({"text": part})

    words = []
    for part in parts:
        if "undone" in part:
            layers = part["undone"]
            words.append(UNDONE_COLOUR_PART + layers + " (" + ", ".join(undone_types[layers]) + ")")
        else:
            words.append(part["text"])
    return "; ".join(words)


def table_types(table: list[dict]) -> dict:
    """Each table layer's type names, {"Wind Farms": ["Planned", "Built"]}, for checking a colour operation.
    The scene layers' types are left out, since they cannot be recoloured."""
    types = {}
    for entry in table:
        if entry.get("scene"):
            continue
        names = []
        for layer_type in entry.get("types", []):
            names.append(layer_type["name"])
        types[entry["name"]] = names
    return types


def types_section(table: list[dict]) -> str:
    """The types of the layers on the map with the colour each shows now, for the model to name in a colour
    operation. Empty when the headset sent none."""
    described = {}
    for entry in table:
        types = entry.get("types", [])
        colours = {}
        for layer_type in types[:MAX_TYPES_SHOWN]:
            shown = layer_type["colour"]
            name = checks.colour_name(shown)
            if name:
                shown = shown + " (" + name + ")"
            colours[layer_type["name"]] = shown
        left_out = len(types) - MAX_TYPES_SHOWN
        if left_out > 0:
            colours["..."] = "and " + str(left_out) + " more types"
        if colours:
            described[entry["name"]] = colours
    if not described:
        return ""
    return TYPES_NOW.replace("{types}", json.dumps(described))


def colour_reverse(operations: list[dict], table: list[dict]) -> list[dict]:
    """The colour operations that put every type a colour operation changed back as it was before, as the headset
    sent it: each colour field exactly when the headset sent them, else the one colour it showed. A type with
    neither is left as it is, since there is nothing to put back. Types of a layer that go back to the same
    colours share one operation."""
    before = {}
    for operation in operations:
        if operation["action"] != checks.COLOUR_ACTION:
            continue
        layer = operation["layers"][0]
        for type_name in operation["types"]:
            key = (layer, type_name)
            if key not in before:
                before[key] = type_before(table, layer, type_name)

    reverse = []
    for (layer, type_name), earlier in before.items():
        if earlier is None or not earlier["colour"]:
            continue
        undo = {"action": checks.COLOUR_ACTION, "layers": [layer], "types": [type_name], "colour": earlier["colour"],
                "name": RECOLOUR_UNDONE, "undo": True}
        if "fields" in earlier:
            undo["fields"] = earlier["fields"]

        joined = False
        for operation in reverse:
            same_layer = operation["layers"] == [layer]
            same_colours = operation["colour"] == undo["colour"] and operation.get("fields") == undo.get("fields")
            if same_layer and same_colours:
                operation["types"].append(type_name)
                joined = True
        if not joined:
            reverse.append(undo)
    return reverse


def type_before(table: list[dict], layer: str, type_name: str) -> dict | None:
    """A type of a table layer as the headset sent it with the sentence ({"name", "colour", maybe "fields"}), or
    None if it did not send it."""
    for entry in table:
        if entry["name"] != layer:
            continue
        for layer_type in entry.get("types", []):
            if layer_type["name"] == type_name:
                return layer_type
    return None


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
        # A colour operation does not show or hide anything; colour_reverse takes it back.
        if operation["action"] not in checks.LAYER_ACTIONS:
            continue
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


def take_change(changes: list[dict], turn_number: int | None, speaker: str) -> dict | None:
    """Remove and return the change to undo: that turn's, or with no turn named the speaker's own latest
    change, or the latest change of anyone when the speaker made none."""
    if not changes:
        return None
    if turn_number is not None:
        for index, change in enumerate(changes):
            if change["turn"] == turn_number:
                return changes.pop(index)
        return None
    for index in range(len(changes) - 1, -1, -1):
        if changes[index].get("speaker") == speaker:
            return changes.pop(index)
    return changes.pop()


def history_lines(history: list[dict]) -> str:
    """The history as the model reads it: one entry per message, "AugGIS:" for the helper's messages, "You:" for
    the model's.

    Only the newest entries that fit in MAX_HISTORY_BYTES are written, with a line saying earlier ones were left
    out: the BUas service keeps each conversation in one database field and refuses a message that outgrows it
    ("Data too long for column 'messages'").
    """
    lines = []
    size = 0
    left_out = False
    for entry in reversed(history):
        line = "AugGIS: " + entry["text"]
        if entry["who"] == "model":
            line = "You: " + entry["text"]
        size += len(line.encode("utf-8")) + 1
        if size > MAX_HISTORY_BYTES:
            left_out = True
            break
        lines.append(line)
    lines.reverse()
    if left_out:
        lines.insert(0, HISTORY_CUT)
    return "\n".join(lines)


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
    undo = reverse_of(operations, notes["shown"]) + colour_reverse(operations, notes["session"]["table"])
    change = {"turn": notes["turn"], "did": operations, "undo": undo, "speaker": notes["speaker"]}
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
    turn_message = turn_message.replace("{speaker}", notes["speaker"])
    turn_message = prompt["chat_" + notes["mode"]] + "\n" + turn_message
    if notes["asked"] is not None:
        change = waiting_description(notes["asked"])
        turn_message = turn_message + "\n" + WAITING_QUESTION.replace("{change}", change)

    first = prompt["instructions"]
    if notes["history"]:
        first = first + HISTORY.replace("{lines}", history_lines(notes["history"]))
    # Sent with this sentence only, not kept in the history: the colours change, and the list can be long.
    first = first + types_section(notes["session"]["table"])

    chat_key = await start_conversation(notes["client"])
    return {"chat_key": chat_key, "message": first + turn_message,
            "history": notes["history"] + [ours(turn_message)], "next": "model"}


# The step that handles each kind of step the model gives.
ROUTES = {
    "search": "search",
    "download": "download",
    "measure": "measure",
    "plan": "plan",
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
    is_forbidden = notes["mode"] == PRIVATE and step["action"] in PRIVATE_FORBIDDEN
    if is_forbidden:
        values["problems"] = problems + ["the model tried to " + step["action"] + " in the private chat"]
        values["next"] = "refuse_private"
        return values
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
    """Ask the user to confirm a download before fetching and adding it to the map."""
    step = notes["step"]
    layer_id = checks.valid_download(step["id"], notes["found"])
    if layer_id is None:
        if out_of_steps(notes):
            return give_up(notes, "the model kept asking to download layers no search found, and never answered")
        values = back_to_model(notes, NOT_FOUND_YET.replace("{id}", step["id"]) + NEXT_STEP)
        problem = "the model asked to download " + step["id"] + ", which no search in this conversation found"
        values["problems"] = notes["problems"] + [problem]
        return values

    operations = checks.valid_operations(step["operations"], notes["map_layers"], table_types(notes["session"]["table"]))
    change = "download " + layer_id
    if operations:
        change = change + " and " + operations_text(operations)
    reply = CONFIRM_REPLY.replace("{change}", change)
    line = WAITING_KEPT.replace("{turn}", str(notes["turn"])).replace("{change}", change)
    waiting = {"turn": notes["turn"], "download": layer_id, "operations": operations, "speaker": notes["speaker"]}
    return {"waiting": waiting, "operations": [], "kind": "confirm", "reply": reply,
            "history": notes["history"] + [ours(line)], "next": "end"}


FREE_MEASURES = ("fields", "describe")


def counted_measures(notes: dict) -> int:
    """The measures and plans this turn that count toward MAX_MEASURES_PER_TURN. A fields look-up or a
    description does not: both only tell the model about a layer (a description downloads nothing at all), and
    must not use up the budget the real measure needs."""
    count = 0
    for done in notes["measures"]:
        if done["op"] not in FREE_MEASURES:
            count += 1
    return count


async def measure(notes: dict) -> dict:
    """Measure found layers, write the result into the history, and give it back to the model to word."""
    step = notes["step"]
    if out_of_steps(notes):
        return give_up(notes, "the model kept measuring and never answered")
    if counted_measures(notes) >= MAX_MEASURES_PER_TURN:
        return back_to_model(notes, NO_MORE_MEASURES)

    named = [step["a"]]
    if step["op"] in checks.TWO_LAYER_OPS:
        if step["b"] is None:
            return back_to_model(notes, NEEDS_TWO_LAYERS.replace("{op}", step["op"]) + NEXT_STEP)
        named.append(step["b"])

    # A layer on the map is named by its map name, a found one by its source and name; one request holds both.
    found = await layer_refs(named, notes)
    if found["unknown"]:
        values = back_to_model(notes, NOT_FOUND_TO_MEASURE.replace("{id}", found["unknown"]) + NEXT_STEP)
        problem = "the model asked to measure " + found["unknown"] + ", which is not on the map and no search found"
        values["problems"] = notes["problems"] + [problem]
        return values
    types_problem = pick_types(found, step, notes["session"]["table"])
    if types_problem:
        return back_to_model(notes, types_problem + NEXT_STEP)
    all_map = measurable_layers(notes)
    layer_ids = []
    map_names = []
    for raw_id in named:
        layer_id = checks.valid_download(raw_id, notes["found"])
        is_on_map = raw_id.strip().lower() in lower_names(all_map)
        if is_on_map:
            map_names.append(raw_id)
        elif layer_id is not None:
            layer_ids.append(layer_id)

    others = []
    if step["op"] == "against":
        for name in all_map:
            if name.lower() not in lower_names(map_names):
                others.append(name)

    if found["error"]:
        result = measure_result(step["op"], found["titles"], 0, {"error": found["error"]}, 0)
    else:
        settings = {"name": step.get("name", ""), "order": step.get("order", ""), "count": step.get("count")}
        result = await measure_refs(step["op"], found["refs"], found["titles"], others, notes["region"],
                                    notes["region_problem"], step["field"], settings)
    message = MEASURED.replace("{line}", result["line"])
    if result["working"]:
        message = message + "\n" + MEASURED_WORKING.replace("{working}", result["working"])
    if layer_ids and result["ok"]:
        servers = []
        for layer_id in layer_ids:
            server = SERVER_WORDS.get(source_of(layer_id), "an online server")
            if server not in servers:
                servers.append(server)
        message = message + "\n" + MEASURED_ONLINE.replace("{servers}", " and ".join(servers))
    table_names = []
    for ref in found["refs"]:
        if "geojson" in ref:
            table_names.append(ref["map_name"])
    if table_names and result["ok"]:
        message = message + "\n" + MEASURED_TABLE.replace("{names}", " and ".join(table_names))
    values = back_to_model(notes, message + NEXT_STEP)
    values["measures"] = notes["measures"] + [result]
    return values


# Made layers: the start of a refused one's line, and what the model is told.
REFUSED_MAKE = ("Your {what} gave: {line}\nNo layer was made. Say why to the user in your answer, or give another "
                + "step.")
NOT_MADE = "Not made. "
NOT_FOUND_TO_MAKE = ("No layer on the map is called {id}, and no search in this conversation found a layer with "
                     + "that id. Use names of layers on the map or ids from your search results, or search first.")


# A measure of some types of a layer ("the blue area of Wind Farms"): what the model is told when it cannot be done.
TYPES_NOT_ON_TABLE = ("Only a layer on the table, measured on its own shapes, can be measured by type, and {layer} "
                      + "was not. Measure the whole layer instead, or say this to the user.")
TYPES_NOT_FOUND = "{layer} has no type called {asked}. Its types are: {known}."


def pick_types(found: dict, step: dict, table: list[dict]) -> str:
    """Keep only the shapes of the types a measure names, "types" for a and "types_b" for b, and name the layer
    after them ("Wind Farms (Planned)") so the answer says which part was measured. Changes found in place.
    Returns what to tell the model when a layer cannot be measured by type, else ""."""
    asked_per_layer = [step.get("types", []), step.get("types_b", [])]
    known = table_types(table)
    for index, ref in enumerate(found["refs"][:2]):
        asked = asked_per_layer[index]
        if not asked:
            continue
        title = found["titles"][index]
        if "geojson" not in ref:
            return TYPES_NOT_ON_TABLE.replace("{layer}", title)
        layer_types = known.get(ref["map_name"], [])
        if not layer_types:
            # The headset sends the scene layers (Placed tools, Drawing) without types; their shapes carry them.
            layer_types = types_in(ref["geojson"])
        types = checks.matched_types(asked, layer_types)
        if not types:
            problem = TYPES_NOT_FOUND.replace("{layer}", title).replace("{asked}", ", ".join(asked))
            return problem.replace("{known}", ", ".join(layer_types))
        picked = only_types(ref, types)
        found["refs"][index] = picked
        found["titles"][index] = picked["map_name"]
    return ""


def types_in(collection: dict) -> list[str]:
    """The type names a layer's shapes carry, each once, in the order they first appear."""
    names = []
    for feature in collection.get("features", []):
        properties = feature.get("properties") or {}
        name = properties.get(TYPE_PROPERTY)
        if isinstance(name, str) and name and name not in names:
            names.append(name)
    return names


def only_types(ref: dict, types: list[str]) -> dict:
    """A table layer's ref with only the shapes of these types, renamed after them."""
    kept = []
    for feature in ref["geojson"].get("features", []):
        properties = feature.get("properties") or {}
        if properties.get(TYPE_PROPERTY) in types:
            kept.append(feature)
    name = ref["map_name"] + " (" + ", ".join(types) + ")"
    return {"map_name": name, "geojson": {"type": "FeatureCollection", "features": kept}}


async def map_ref(map_name: str, session: dict) -> dict:
    """A layer on the map, for the search service: with its own shapes from the session host when the host
    gives them, so the measure is of the data on the table; otherwise by name only (the online layer)."""
    collection = await session_api.table_geojson(session, map_name)
    if collection is None:
        return {"map_name": map_name}
    return {"map_name": map_name, "geojson": collection}


def measurable_layers(notes: dict) -> list[str]:
    """Every layer on the map that can be measured or used in a plan, including scene layers from table."""
    names = list(notes["map_layers"])
    seen = set(lower_names(names))
    for entry in notes["session"].get("table", []):
        name = entry.get("name", "")
        if name and name.lower() not in seen:
            names.append(name)
            seen.add(name.lower())
    return names


async def layer_refs(raw_ids: list[str], notes: dict) -> dict:
    """How to name each layer to the search service: by its name on the map, or by source and name.

    Returns:
        {"refs": [{"map_name": str} or {"source": str, "name": str}, ...], "titles": [str, ...],
         "unknown": the first id that is neither on the map nor found by a search, or "",
         "error": why the found ids could not be looked up, or ""}.
    """
    on_map = {}
    for name in measurable_layers(notes):
        on_map[name.lower()] = name

    refs = []
    titles = []
    layer_ids = []
    for raw_id in raw_ids:
        map_name = on_map.get(raw_id.strip().lower())
        if map_name is not None:
            refs.append(await map_ref(map_name, notes["session"]))
            titles.append(map_name)
            continue
        layer_id = checks.valid_download(raw_id, notes["found"])
        if layer_id is None:
            return {"refs": [], "titles": [], "unknown": raw_id, "error": ""}
        refs.append({"id": layer_id})
        titles.append(layer_id)
        layer_ids.append(layer_id)

    result = {"refs": refs, "titles": titles, "unknown": "", "error": ""}
    if not layer_ids:
        return result

    async with httpx.AsyncClient(timeout=MEASURE_TIMEOUT) as client:
        try:
            response = await client.post(f"{SEARCH_URL}/layers", json={"ids": layer_ids})
            response.raise_for_status()
            looked_up = response.json()
            looked_up_version = looked_up["version"]
            looked_up_layers = looked_up["layers"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            result["error"] = ("The search service could not look up " + " and ".join(layer_ids) + " ("
                               + type(exc).__name__ + ").")
            return result

    if looked_up_version != notes["version"]:
        result["error"] = "The layer list has changed since that search, so the ids mean other layers now. Search again."
        return result
    by_id = {}
    for layer in looked_up_layers:
        by_id[layer["id"]] = layer
    for index, ref in enumerate(refs):
        if "id" not in ref:
            continue
        if ref["id"] not in by_id:
            result["error"] = "The layer list has no layer " + ref["id"] + ". Search again."
            return result
        layer = by_id[ref["id"]]
        refs[index] = {"source": layer["source"], "name": layer["name"]}
        titles[index] = layer["spoken"]
    return result


def not_made(op: str, titles: list[str], message: str) -> dict:
    """A measure_result for a layer that was not made, with its reason as the line."""
    result = measure_result(op, titles, 0, {"error": message}, 0)
    result["line"] = NOT_MADE + message
    return result


async def make_on_search(path: str, body: dict, op: str, titles: list[str]) -> tuple[dict, list[dict]]:
    """Ask the search service to make a layer, and give its answer in a measure_result's shape.

    A made layer reaches the panel as a measure does: one sentence, a value and its unit. The layer entry
    itself never goes into the result; it is returned beside it, for putting on the map.

    Returns:
        (the measure_result, the made layer entries: one, or one per geometry when the result mixed them;
         empty when nothing was made).
    """
    started = time.perf_counter()
    async with httpx.AsyncClient(timeout=MEASURE_TIMEOUT) as client:
        try:
            response = await asyncio.wait_for(client.post(f"{SEARCH_URL}{path}", json=body), MEASURE_DEADLINE)
        except TimeoutError:
            return not_made(op, titles, "Making the layer took longer than " + str(MEASURE_DEADLINE)
                            + " seconds, so the helper stopped it."), []
        except httpx.HTTPError as exc:
            return not_made(op, titles, "The layer was not made: the search service did not answer ("
                            + type(exc).__name__ + ")."), []
    took_ms = round((time.perf_counter() - started) * 1000)

    try:
        answer = response.json()
    except ValueError:
        answer = {}
    if not isinstance(answer, dict):
        answer = {}
    steps = answer.get("steps")
    if response.status_code == 200 and isinstance(steps, list):
        lines = []
        for done in steps:
            if isinstance(done, dict) and isinstance(done.get("line"), str):
                lines.append(done["line"])
        if lines:
            answer["line"] = " ".join(lines)
    result = measure_result(op, titles, response.status_code, answer, took_ms)
    if not result["ok"]:
        result["line"] = result["line"].replace(NOT_MEASURED, NOT_MADE, 1)
        return result, []
    made = []
    if isinstance(answer.get("layer"), dict):
        made.append(answer["layer"])
    for extra in answer.get("more_layers") or []:
        if isinstance(extra, dict):
            made.append(extra)
    return result, made


MADE_FOR_MODEL = ("Your plan made a new layer: {line}\nTell the user in your answer what was made, and whether it "
                  + "is on the map, as that line says.")


async def plan(notes: dict) -> dict:
    """Make a new layer from a plan of operations on the search service, and put it on the session host's map.

    The plan's layers are named the way a measure names them: a layer on the table goes with its own shapes
    (map_ref), a found one by its source and name."""
    step = notes["step"]
    if out_of_steps(notes):
        return give_up(notes, "the model kept making layers and never answered")
    if counted_measures(notes) >= MAX_MEASURES_PER_TURN:
        return back_to_model(notes, NO_MORE_MEASURES)

    names = list(step["layers"].keys())
    added = []
    raw_ids = []
    for name in names:
        raw_ids.append(step["layers"][name])
    found = await layer_refs(raw_ids, notes)
    if found["unknown"]:
        values = back_to_model(notes, NOT_FOUND_TO_MAKE.replace("{id}", found["unknown"]) + NEXT_STEP)
        problem = "the model planned with " + found["unknown"] + ", which is not on the map and no search found"
        values["problems"] = notes["problems"] + [problem]
        return values

    if found["error"]:
        result = not_made("plan", raw_ids, found["error"])
    elif notes["region"] is None:
        result = not_made("plan", found["titles"], "The map's region the headset sent is unreadable: "
                          + notes["region_problem"])
    else:
        plan_layers = {}
        for index, name in enumerate(names):
            plan_layers[name] = found["refs"][index]
        body = {"layers": plan_layers, "steps": step["steps"], "region": notes["region"]}
        result, made = await make_on_search("/plan", body, "plan", found["titles"])
        for index, entry in enumerate(made):
            uploaded = await session_api.upload_made(notes["session"], entry)
            on_map_line = uploaded["line"]
            if index > 0:
                on_map_line = session_api.short_of(entry) + ": " + on_map_line
            result["line"] = result["line"] + " " + on_map_line
            if uploaded["name"]:
                added.append(uploaded["name"])
    plan_ops = []
    for one in step["steps"]:
        plan_ops.append(str(one.get("op", "")))
    result["plan_ops"] = plan_ops

    if result["ok"]:
        message = MADE_FOR_MODEL.replace("{line}", result["line"])
    else:
        message = REFUSED_MAKE.replace("{what}", "plan").replace("{line}", result["line"])
    values = back_to_model(notes, message + NEXT_STEP)
    values["measures"] = notes["measures"] + [result]
    if added:
        recorded_add = added_change(notes, added)
        values["changes"] = recorded_add["changes"]
        values["history"] = values["history"] + recorded_add["history"][-1:]
    return values


def measure_lines(measures: list[dict]) -> str:
    lines = []
    for done in measures:
        lines.append(done["line"])
    return "\n".join(lines)


async def check(notes: dict) -> dict:
    """Check an answer's or a download's changes to the map, and decide whether to ask first."""
    step = notes["step"]
    operations = checks.valid_operations(step["operations"], notes["map_layers"], table_types(notes["session"]["table"]))
    problems = notes["problems"]
    all_dropped = bool(step["operations"]) and not operations
    if all_dropped:
        problems = problems + ["the model asked to change layers that are not on the map"]
    refused_in_private = notes["mode"] == PRIVATE and bool(operations)
    if refused_in_private:
        problems = problems + ["the model asked to change the map in the private chat"]
        operations = []

    pick_ids = []
    if step["action"] == "answer":
        pick_ids = checks.valid_picks(step["layers"], notes["found"])

    reply = step["reply"]
    if notes["downloads"]:
        reply = notes["downloads"][-1]["line"]
    elif not reply and notes["measures"]:
        reply = measure_lines(notes["measures"])
    if all_dropped and not notes["downloads"]:
        reply = NOT_ON_MAP_REPLY
    if refused_in_private:
        reply = PRIVATE_NO_MAP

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
    # A measure from the same turn keeps its result line in front of the yes-or-no question.
    # The measure's own line, not the model's reply, which may already claim the waiting change was made.
    if notes["measures"]:
        reply = measure_lines(notes["measures"]) + "\n" + reply
    line = WAITING_KEPT.replace("{turn}", str(notes["turn"])).replace("{change}", change)
    waiting = {"turn": notes["turn"], "operations": notes["operations"], "speaker": notes["speaker"]}
    return {"waiting": waiting, "operations": [],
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


def asked_by_someone_else(notes: dict) -> dict | None:
    """The answer to a yes or no from someone other than who asked, or None when the speaker asked."""
    asker = notes["asked"].get("speaker", "")
    if not asker or asker == notes["speaker"]:
        return None
    reply = NOT_YOUR_QUESTION.replace("{asker}", asker)
    return {"operations": [], "kind": "failed", "reply": reply, "waiting": notes["asked"], "asked": None,
            "next": "end"}


def waiting_description(asked: dict) -> str:
    parts = []
    if asked.get("download"):
        parts.append("download " + asked["download"])
    if asked.get("operations"):
        parts.append(operations_text(asked["operations"]))
    return " and ".join(parts)


async def apply_waiting(notes: dict) -> dict:
    """A yes: run the waiting download and/or map change, and record it for undo."""
    asked = notes["asked"]
    if asked is None:
        return nothing_waiting(notes)
    refused = asked_by_someone_else(notes)
    if refused is not None:
        return refused

    operations = checks.valid_operations(asked.get("operations", []), notes["map_layers"],
                                         table_types(notes["session"]["table"]))
    values = {"asked": None, "operations": operations, "kind": "confirmed", "next": "end"}

    download_id = asked.get("download")
    if download_id:
        result = await download_found(download_id, notes["version"], notes["region"], notes["region_problem"],
                                      notes["session"])
        added = result.pop("added", [])
        values["downloads"] = notes["downloads"] + [result]
        line = DOWNLOAD_DONE.replace("{line}", result["line"])
        if added:
            recorded_add = added_change(notes, added)
            values["changes"] = recorded_add["changes"]
            line = recorded_add["history"][-1]["text"] + "\n" + line
        values["history"] = notes["history"] + [ours(line)]
        if operations:
            rec_notes = dict(notes)
            rec_notes.update(values)
            values.update(recorded(rec_notes, operations))
        values["reply"] = result["line"]
        return values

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
    refused = asked_by_someone_else(notes)
    if refused is not None:
        return refused

    reply = notes["step"]["reply"]
    if not reply:
        reply = CANCELLED_REPLY
    line = WAITING_DROPPED.replace("{change}", waiting_description(asked))
    return {"asked": None, "kind": "cancelled", "reply": reply, "history": notes["history"] + [ours(line)],
            "next": "end"}


async def ask_back(notes: dict) -> dict:
    step = notes["step"]
    return {"kind": "clarify", "reply": step["question"], "choices": step["options"], "next": "end"}


async def undo(notes: dict) -> dict:
    step = notes["step"]
    changes = list(notes["changes"])
    undone = take_change(changes, step["turn"], notes["speaker"])
    # "undo that" after a question or an earlier undo: the model may name a turn that has no change left. Undo means
    # the last change, as in any editor, so the speaker's latest change is taken back instead; the reply names its turn.
    if undone is None and step["turn"] is not None:
        undone = take_change(changes, None, notes["speaker"])
    # Still nothing after the fall back means no change is left at all, whichever turn the model named.
    if undone is None:
        return {"kind": "done", "reply": NOTHING_TO_UNDO, "next": "end"}

    # Only layers still on the map can be put back.
    operations = checks.valid_operations(undone["undo"], notes["map_layers"], table_types(notes["session"]["table"]))
    whose = undone.get("speaker", "")
    if whose == notes["speaker"]:
        whose = "your"
    elif whose:
        whose = whose + "'s"
    else:
        whose = "the latest"
    reply = "Undid " + whose + " change from turn " + str(undone["turn"]) + ": " + operations_text(operations) + "."
    if undone.get("added"):
        reply = (whose[0].upper() + whose[1:] + " layer from turn " + str(undone["turn"]) + " is hidden: "
                 + ", ".join(undone["added"]) + ". " + CANNOT_DELETE)
    line = UNDONE.replace("{turn}", str(undone["turn"])).replace("{what}", operations_text(operations))
    return {"changes": changes, "operations": operations, "kind": "undone", "reply": reply,
            "history": notes["history"] + [ours(line)], "next": "end"}


async def refuse_private(notes: dict) -> dict:
    """End a private turn whose step would do more than ask, with the fixed reply for that step."""
    reply = PRIVATE_REPLIES[notes["step"]["action"]]
    return {"operations": [], "kind": "done", "reply": reply, "history": notes["history"] + [ours(reply)],
            "next": "end"}


async def failed(notes: dict) -> dict:
    values = failed_values(notes)
    values["next"] = "end"
    return values


async def run_steps(notes: dict) -> dict:
    """Run the turn's steps from start until one returns "end"."""
    handlers = {
        "start": start,
        "model": model,
        "search": search,
        "download": download,
        "measure": measure,
        "plan": plan,
        "check": check,
        "confirm": confirm,
        "apply": apply,
        "apply_waiting": apply_waiting,
        "drop_waiting": drop_waiting,
        "ask_back": ask_back,
        "undo": undo,
        "refuse_private": refuse_private,
        "failed": failed,
    }
    current = "start"
    while current != "end":
        values = await handlers[current](notes)
        current = values.pop("next")
        notes = dict(notes)
        notes.update(values)
    return notes




def state_from(raw) -> dict:
    """The conversation state a caller sent back, with every field present and of the right kind.

    A missing or broken field starts empty, so a caller that sends {} starts a new conversation and a
    state from an older helper still loads. Nothing in it is trusted for more than that: every id the
    model names is still checked against the found ids, and every map change against the map's layers.
    """
    state = new_state()
    if not isinstance(raw, dict):
        return state
    for key in ("history", "found", "changes"):
        if isinstance(raw.get(key), list):
            state[key] = raw[key]
    if isinstance(raw.get("scores"), dict):
        state["scores"] = raw["scores"]
    if isinstance(raw.get("version"), str):
        state["version"] = raw["version"]
    if isinstance(raw.get("turn"), int) and not isinstance(raw.get("turn"), bool):
        state["turn"] = raw["turn"]
    if isinstance(raw.get("waiting"), dict):
        state["waiting"] = raw["waiting"]
    return state


def map_reset(raw_state, speaker: str) -> dict:
    """Write into a group chat's state that someone put the map back as the session started.

    The headset that pressed Reset layers changes the map itself; this tells the model, whose earlier
    changes can no longer be undone, so they are dropped, and so is a change waiting for a yes.

    Returns:
        {"response": a turn of kind "map_reset" to show, "state": the new state to keep}.
    """
    state = state_from(raw_state)
    number = state["turn"] + 1
    who = speaker
    if not who:
        who = "Someone"
    line = MAP_RESET_LINE.replace("{who}", who).replace("{at}", time.strftime("%H:%M"))
    response = {"operations": [], "picks": {"geoserver": [], "emodnet": []}, "reply": line, "kind": "map_reset",
                "turn": number, "choices": [], "understood": "", "follows": None, "downloads": [], "measures": [],
                "searches": [], "mode": GROUP, "speaker": who, "problems": [], "transcript": ""}
    state["history"] = state["history"] + [ours(line + " " + MAP_RESET_FOR_MODEL)]
    state["turn"] = number
    state["changes"] = []
    state["waiting"] = None
    return {"response": response, "state": state}


async def turn(sentence: str, map_layers: list[str], raw_state, region: list[float] | None = None,
               region_problem: str = "", shown: list[str] | None = None, mode: str = GROUP,
               speaker: str = "", session: dict | None = None) -> dict:
    """Continue a conversation with one new sentence. The helper keeps nothing: the caller sends the state
    its last answer gave, and keeps the new one this answer gives.

    Args:
        sentence: What the person just said.
        map_layers: The names of the layers in the person's session, which may be shown or hidden.
        raw_state: The "state" of the previous answer, or {} to start a new conversation. The headset
            keeps a private chat's; the session host keeps the group chat's.
        region: The session's [minx, miny, maxx, maxy] in EPSG:3035, for a download or a measure.
            None means checks.DEFAULT_REGION, unless region_problem says why it is missing.
        region_problem: What was wrong with the caller's region. Only a download or a measure is
            refused for it; showing, hiding and searching still work.
        shown: The names of the layers that are on right now, so a change can be undone to the
            real earlier state. None when the caller did not send them.
        mode: GROUP or PRIVATE: whether this sentence may do more than ask.
        speaker: Who said it, such as "Headset 2", shown to the others in the group chat.
        session: The session host and the layers on its table (session_api.parse_session), for putting
            downloads on the map and measuring the table's own layers. None: neither is possible.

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
         "state": the conversation's new state, to send back with the next sentence,
         "mode", "speaker": as given,
         "problems": what went wrong on the way, such as a reply that was not a step. It can
             have entries although the turn worked, when a second try succeeded}

    Raises:
        httpx.HTTPError: If the language model or the search service did not answer. A
            download or a measure that fails is a result with "ok" false instead.
        RuntimeError: If the language model refused the keys.
    """
    if region is None and not region_problem:
        region = list(checks.DEFAULT_REGION)
    if session is None:
        session = session_api.empty_session()
    if mode != PRIVATE:
        mode = GROUP
    state = state_from(raw_state)
    said_by = speaker
    if not said_by:
        said_by = "Someone"

    async with httpx.AsyncClient(timeout=180) as client:
        notes = {
            "prompt": load_voice_prompt(),
            "client": client,
            "sentence": sentence,
            "speaker": said_by,
            "mode": mode,
            "map_layers": map_layers,
            "region": region,
            "region_problem": region_problem,
            "shown": shown,
            "session": session,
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
        "state": kept,
        "mode": mode,
        "speaker": said_by,
        "problems": notes["problems"],
    }
