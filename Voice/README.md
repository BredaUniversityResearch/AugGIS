# AugGIS Voice Service

Voice assistant backend for AugGIS. Turns spoken headset commands into map visibility/colour operations, online catalogue searches (team GeoServer + EMODnet), spatial measurements, layer downloads, and derived vector layers.

## Architecture

- **Unity host (`VoiceGroupChannel`)**: Only the session host talks to the voice service over HTTP (`:8080`). Joined headsets send audio and chat actions to the host via Netcode `[Rpc]`s; the host serializes group turns in a queue and broadcasts results to all clients.
- **`interface` (FastAPI, port `8080`)**: Public entry point. Calls Whisper for speech-to-text, the BUas AI Assistants API for step planning, `search` for GIS work, and the Unity host's `GisHttpServer` (`:50124`) for table data and layer uploads.
- **`search` (FastAPI, internal `:8090`)**: Indexes the EMODnet + GeoServer layer catalogues via embeddings, downloads layers (WFS/WMS/WCS), runs Shapely measurements, and executes multi-step geoprocessing/data plans.
- **`whisper` (internal `:9000`)**: `faster_whisper` (`large-v3-turbo`) on GPU.
- **`llm` (Ollama, internal `:11434`)**: Runs `nomic-embed-text` for catalogue semantic search only (not used for chat completions).

## Endpoints (`interface`, `:8080`)

- `POST /voice` — Multipart form: `audio` (16 kHz mono WAV) or `text`, `table` (JSON array of session layers with `id`, `name`, `shown`, `types`, `scene`), `conversation` (previous state JSON), `mode` (`group` | `private`), `speaker`, `region` (`minx,miny,maxx,maxy` in EPSG:3035), `session_host`.
- `POST /map-reset` — JSON `{"state", "speaker"}`; records a map reset in group conversation state.
- `GET /health` — Service readiness (`interface`, `whisper`, `llm`, `search`) and loaded catalogue counts.
- `POST /search`, `POST /download` — Pass-through to `search` for CLI use (`layers.py`).

## Host Layer API Usage (`:50124`)

- `GET /layers` — Lists `{id, name, short}` from SQLite to deduplicate uploaded layer names.
- `GET /layers/{id}` — Fetches vector shapes of table layers (including drawings and placed tools) for measuring and plans.
- `POST /layers` — Uploads downloaded or computed GeoJSON layers to SQLite (`crs=dataset`, `typeProperty=auggis_type`).

## Key Files

- `voice-stack.yml` — Docker Compose stack.
- `interface/app.py` — HTTP endpoints and Whisper transcription.
- `interface/conversation.py` — Multi-step turn loop, confirmation, undo, group vs private rules.
- `interface/checks.py` — LLM JSON step parsing, colour/region validation, transcript cleanup.
- `interface/session_api.py` — Client for the Unity host's `GisHttpServer`.
- `interface/voice-instructions.md` — System prompt (bind-mounted; restart `auggis-interface` to apply edits without rebuilding).
- `search/app.py`, `catalogue.py`, `matching.py`, `download.py`, `measure.py`, `plan.py`, `geoprocess.py`, `dataprocess.py` — Catalogue, downloads, measurements, and layer generation.

## Running Tests

- Interface tests: `pytest Voice/interface`
- Search tests (requires `shapely` and `pyproj`): `pytest Voice/search`

See [SETUP.md](SETUP.md) for installation and first-run steps.
