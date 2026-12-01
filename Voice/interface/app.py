"""AugGIS interface.

The one door for the headset: takes a spoken sentence and answers with what to do on the map
and what was found in the online layer catalogue.

    POST /voice   multipart/form-data
        audio         the WAV file, 16 kHz mono PCM (or `text`, the sentence typed)
        layers        JSON array of the names of the layers on the map
        conversation  the "state" of the previous answer, as JSON, or {} to start
        shown         optional, JSON array of the names of the layers that are on right now,
                      so an undo puts back the real earlier state
        trim          optional, "false" turns the silence filter off
        region        optional, "minx,miny,maxx,maxy" in EPSG:3035, the session's region, for a
                      download. Left out, the Belgian coast box 3797132,3137432,3965925,3291676

    200 -> {
      "transcript": "hide bathymetry and find wind farms",
      "operations": [{"action": "hide", "layers": ["Bathymetry"]}],
      "picks": {"geoserver": [{"id": "G129", "spoken": "Wind Farms", "group": "Baltic Sea",
                               "name": "balticline:BS_Wind_Farms", "meaning": 0.835}, ...],
                "emodnet": [...]},
      "reply": "I hid Bathymetry and found wind farm layers for the Baltic Sea ...",
      "kind": "done",
      "turn": 4,
      "choices": [],
      "understood": "",
      "follows": null,
      "downloads": [],
      "measures": [],
      "searches": [{"query": "wind farms", "nothing_close": false}],
      "state": {"history": [...], "found": [...], "turn": 4, ...},
      "problems": [],
      "timings_ms": {"stt": 650, "llm": 5400, "download": 0, "measure": 0, "total": 6100}
    }

    "kind" says what the turn was: "done", "follow-up" (builds on turn "follows", read as
    "understood"), "confirm" (nothing changed, the change waits for a yes or no), "confirmed",
    "cancelled", "clarify" (a question back, with "choices"), "undone", "measured" or "failed".
    A measure ("how much of the wind farms lies in Natura 2000") changes nothing on the map:
        "measures": [{"ok": true, "op": "overlap", "a": "Wind Farms (Polygons)", "b": "Natura 2000",
                      "value": 55.62, "unit": "km²", "line": "55.62 km² of ...", "details": [...],
                      "took_ms": 1200}]

    A sentence such as "download the first one" downloads one layer a search found, here on
    the helper, and throws it away. "downloads" then holds its result, counts and one line:
        [{"ok": true, "source": "emodnet", "name": "windfarmspoly", "title": "Wind Farms (Polygons)",
          "kind": "shapes", "features": 48, "objects": 51,
          "line": "Wind Farms (Polygons) (Human Activities, EMODnet) downloads: 48 shapes, 51 objects. Putting downloaded layers on the map is coming soon.",
          "took_ms": 900}]
    and "reply" is that line. A refusal is "ok": false with its sentence as the line. The
    download's time is in timings_ms "download", not in "llm".

    mode ("group" or "private") and speaker are optional form fields: the group chat is shared by
    the session and may change the map, the private chat may only ask (conversation.py).

    POST /map-reset {"state", "speaker"}  write into a group chat's state that someone put the map back
                                          as the session started -> {"response", "state"}

    The helper keeps no conversation: "conversation" is the "state" the previous answer gave (or {}),
    and every answer gives the new "state" to keep. A headset keeps its private chat's; the session
    host keeps the group chat's and shares it with the other headsets.

    GET /health   whether speech-to-text, the embedding model and the search answer

    POST /search, POST /download   passed on unchanged to the search service, so a caller
                                   that is not the headset can use them on this address

Whisper, the embedding model and the search service are only reachable from inside the
compose network. The language model is the BUas AI Assistants API, over the internet.
"""

import json
import logging
import os
import time

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response

import checks
import conversation
import session_api

WHISPER_URL = os.getenv("WHISPER_URL", "http://whisper:9000")
LLM_URL = os.getenv("LLM_URL", "http://llm:11434")

# Spellings of "off" accepted for the trim field. Callers write booleans differently and
# a form field is always text, so a service that accepts only one spelling treats the
# rest as "on" without saying so.
FALSE_WORDS = ("0", "false", "off", "no")

# A download can take minutes for a big layer; the search service allows 5 for EMODnet.
PASS_ON_TIMEOUT = 330

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("interface")

app = FastAPI(title="AugGIS interface")


async def transcribe(wav: bytes, filename: str, expected: list[str], vad: bool) -> str:
    """Send audio to Whisper and return what was said.

    Args:
        wav: The WAV file contents.
        filename: Name to send with the upload.
        expected: Words fed in as initial_prompt, so they are expected vocabulary. Without
            them "Bathymetry" comes back as "bath symmetry". Kept short (checks.whisper_words):
            a long prompt makes Whisper repeat itself.
        vad: Whether to run Whisper's silence filter.

    Returns:
        The transcript, stripped. Empty if Whisper heard nothing.

    Raises:
        httpx.HTTPError: If Whisper is unreachable or returns an error.
    """
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(
            f"{WHISPER_URL}/asr",
            params={
                "encode": "true",
                "task": "transcribe",
                "language": "en",  # a short noisy clip is where auto-detect guesses wrong
                "output": "json",
                "initial_prompt": ", ".join(expected),
                "vad_filter": "true" if vad else "false",
            },
            files={"audio_file": (filename, wav, "audio/wav")},
        )
    r.raise_for_status()
    return (r.json().get("text") or "").strip()


@app.get("/health")
async def health():
    """Report whether each service this one depends on actually answers.

    Returns:
        A dict naming each service and its state, plus "ready" when all answer. Each is
        named separately so a caller can say which one is missing.
    """
    out = {"interface": "ok"}
    async with httpx.AsyncClient(timeout=5) as client:
        for name, url in (("whisper", f"{WHISPER_URL}/docs"), ("llm", f"{LLM_URL}/api/tags")):
            try:
                r = await client.get(url)
                out[name] = "ok" if r.status_code < 400 else f"http {r.status_code}"
            except Exception as exc:
                # The kind of error is the useful part: "connection refused" means nothing
                # is listening, "timed out" means something is listening but stuck.
                out[name] = f"unreachable ({type(exc).__name__})"

        # The search service is only ready once it has fetched and prepared the layer list.
        # Its answer also names each map server and how many layers it gave, for the panel's sources.
        try:
            r = await client.get(f"{conversation.SEARCH_URL}/health")
            search_health = r.json()
            search_ready = r.status_code < 400 and search_health.get("ready") is True
            out["search"] = "ok" if search_ready else "preparing the layer list"
            out["sources"] = search_health.get("servers", {})
            out["catalogue_layers"] = search_health.get("layers", 0)
            out["catalogue_version"] = search_health.get("version", "")
            out["geoserver_login"] = search_health.get("geoserver_login", False)
        except Exception as exc:
            out["search"] = f"unreachable ({type(exc).__name__})"

    out["ready"] = out.get("whisper") == "ok" and out.get("llm") == "ok" and out.get("search") == "ok"
    return out


@app.post("/voice")
async def voice(
    layers: str = Form("[]"),
    conversation_state: str = Form("{}", alias="conversation"),
    audio: UploadFile | None = File(None),
    text: str = Form(""),
    trim: str = Form("true"),
    region: str = Form(""),
    shown: str = Form(""),
    mode: str = Form("group"),
    speaker: str = Form(""),
    session_host: str = Form(""),
    table: str = Form("[]"),
):
    """Take one spoken sentence and answer with what to do on the map and what was found.

    The language model decides whether the sentence asks to show or hide layers that are on
    the map, to search the online catalogue, or both.

    Args:
        layers: JSON array of the names of the layers in the caller's session.
        conversation_state: The "state" of the previous answer, as JSON, or {} to start a conversation.
        audio: The WAV file, 16 kHz mono PCM. Leave out to send text instead.
        text: The sentence as text, used when there is no audio.
        trim: "false", "0", "off" or "no" turns Whisper's silence filter off.
        region: "minx,miny,maxx,maxy" in EPSG:3035, the region a download is for. Empty
            means the Belgian coast box. An unreadable one refuses only a download, as a
            result with "ok" false; the rest of the sentence still works.
        shown: JSON array of the names of the layers that are on right now, so a change can be
            undone to the real earlier state. Empty means not sent.
        mode: "group" (the session's shared chat, which may change the map) or "private" (questions only).
        speaker: Who is speaking, such as "Headset 2", shown to the others in the group chat.
        session_host: The session host's IP; the helper puts downloaded layers on its map and reads the table's
            layers from its layer API (port 50124). Empty: only host.docker.internal is tried.
        table: JSON array [{"id": 3, "name": "Wind Farms"}, ...] of the layers on the table with their ids
            in the host's database, so a measure can use their own data.

    Returns:
        The transcript, the operations to apply to the map, the catalogue layers found per
        server, the reply to show, the result of a download, the conversation to send back
        next time, and timings.
        400 if layers, conversation or both audio and text are wrong, 503 if speech-to-text,
        the language model or the search did not answer. A 503 after speech-to-text still
        carries the transcript. A download that fails is never an error of /voice.
    """
    started = time.perf_counter()

    try:
        map_layers = json.loads(layers)
    except ValueError:
        map_layers = None
    if not isinstance(map_layers, list) or not all(isinstance(x, str) for x in map_layers):
        return JSONResponse({"error": "layers must be a JSON array of strings"}, status_code=400)

    shown_layers = None
    if shown.strip():
        try:
            shown_layers = json.loads(shown)
        except ValueError:
            shown_layers = None
        if not isinstance(shown_layers, list) or not all(isinstance(x, str) for x in shown_layers):
            return JSONResponse({"error": "shown must be a JSON array of strings"}, status_code=400)

    try:
        state = json.loads(conversation_state)
    except ValueError:
        state = None
    if not isinstance(state, dict):
        return JSONResponse({"error": "conversation must be a JSON object"}, status_code=400)

    # Only a download uses the region, so an unreadable one refuses only a download, as its result.
    download_region, region_problem = checks.parse_region(region)
    if region_problem:
        log.warning("unreadable region: %s", region_problem)

    transcript = text.strip()
    stt_ms = 0
    if audio is None and not transcript:
        return JSONResponse({"error": "send audio or text"}, status_code=400)

    if audio is not None:
        expected = checks.whisper_words(map_layers, conversation.load_voice_prompt()["whisper_vocabulary"])
        vad = str(trim).strip().lower() not in FALSE_WORDS
        stage = time.perf_counter()
        try:
            heard = await transcribe(await audio.read(), audio.filename or "a.wav", expected, vad)
        except Exception as exc:
            log.exception("whisper failed")
            return JSONResponse({"error": f"speech-to-text unavailable: {exc}"}, status_code=503)
        stt_ms = round((time.perf_counter() - stage) * 1000)

        transcript = checks.clean_transcript(heard)
        if transcript != heard:
            log.info("transcript cleaned: %r -> %r", heard, transcript)
        if checks.is_list_echo(transcript, expected):
            log.info("list echo suppressed: %r", transcript)
            transcript = ""

    if not transcript:
        return {
            "transcript": "",
            "operations": [],
            "picks": {"geoserver": [], "emodnet": []},
            "reply": "",
            "kind": "done",
            "turn": 0,
            "choices": [],
            "understood": "",
            "follows": None,
            "downloads": [],
            "measures": [],
            "searches": [],
            "state": state,
            "mode": mode,
            "speaker": speaker,
            "problems": [],
            "timings_ms": {"stt": stt_ms, "llm": 0, "download": 0, "measure": 0,
                           "total": round((time.perf_counter() - started) * 1000)},
        }

    stage = time.perf_counter()
    try:
        result = await conversation.turn(transcript, map_layers, state, download_region, region_problem,
                                         shown_layers, mode.strip().lower(), speaker.strip(),
                                         session_api.parse_session(session_host, table))
    except Exception as exc:
        log.exception("conversation failed")
        return JSONResponse({"error": f"language model or search unavailable: {exc}", "transcript": transcript},
                            status_code=503)
    turn_ms = round((time.perf_counter() - stage) * 1000)

    # The turn's time holds the downloads' and measures' too, which are not the model's.
    download_ms = 0
    for done in result["downloads"]:
        download_ms += done["took_ms"]
    measure_ms = 0
    for done in result.get("measures", []):
        measure_ms += done["took_ms"]

    result["transcript"] = transcript
    result["timings_ms"] = {
        "stt": stt_ms,
        "llm": turn_ms - download_ms - measure_ms,
        "download": download_ms,
        "measure": measure_ms,
        "total": round((time.perf_counter() - started) * 1000),
    }
    queries = []
    for done in result["searches"]:
        queries.append(done["query"])
    log.info("voice %r -> %s, searched %s, picked %d + %d (%dms)", transcript, result["operations"], queries,
             len(result["picks"]["geoserver"]), len(result["picks"]["emodnet"]), result["timings_ms"]["total"])
    for done in result["downloads"]:
        log.info("voice download %s:%s -> %s", done["source"], done["name"], done["line"])
    for done in result.get("measures", []):
        log.info("voice measure %s %s %s -> %s", done["op"], done["a"], done["b"], done["line"])
    for problem in result.get("problems", []):
        log.warning("voice problem: %s", problem)
    log.info("voice reply %r (%s)", result["reply"], result.get("kind", ""))
    return result


@app.post("/map-reset")
async def map_reset(request: Request):
    """Write into a group chat's state that someone put the map back as the session started.

    {"state": the group chat's state, "speaker": "Headset 2"} -> {"response": the turn to show, "state": the new one}.
    """
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return JSONResponse({"error": "send {\"state\": the group chat's state, \"speaker\": who}"}, status_code=400)
    speaker = body.get("speaker")
    if not isinstance(speaker, str):
        speaker = ""
    done = conversation.map_reset(body.get("state"), speaker.strip())
    log.info("map reset by %s noted in a group chat at turn %d", done["response"]["speaker"], done["response"]["turn"])
    return done


async def pass_on(path: str, request: Request) -> Response:
    """Send a request's JSON body to the search service and hand back its answer as it came.

    Returns:
        The search service's status and body, or 503 if it could not be reached.
    """
    body = await request.body()
    try:
        async with httpx.AsyncClient(timeout=PASS_ON_TIMEOUT) as client:
            answer = await client.post(f"{conversation.SEARCH_URL}{path}", content=body,
                                       headers={"Content-Type": "application/json"})
    except httpx.HTTPError as exc:
        log.warning("search service unreachable for %s: %s", path, exc)
        return JSONResponse({"error": f"search service unreachable ({type(exc).__name__})"}, status_code=503)
    return Response(content=answer.content, status_code=answer.status_code, media_type="application/json")


@app.post("/search")
async def search(request: Request):
    """The search service's POST /search, on this address."""
    return await pass_on("/search", request)


@app.post("/download")
async def download(request: Request):
    """The search service's POST /download, on this address."""
    return await pass_on("/download", request)


@app.post("/export")
async def export(session_host: str = Form(""), table: str = Form("[]")):
    """Write every layer on the table, read from the session host's layer API, into Voice/exports/.

    Takes the same session_host and table as /voice. Answers {"folder", "layers", "skipped", "line"}, or 502
    with {"error", "line"} when the host does not answer.
    """
    session = session_api.parse_session(session_host, table)
    if not session["table"]:
        line = "Nothing to export: the headset sent no layers on the table."
        return JSONResponse({"error": line, "line": line}, status_code=400)
    try:
        result = await session_api.export_table(session)
    except session_api.HostUnreachable as exc:
        line = "Nothing exported: " + str(exc) + "."
        return JSONResponse({"error": line, "line": line}, status_code=502)
    log.info("export: %s", result["line"])
    return result
