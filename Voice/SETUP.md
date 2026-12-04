# Voice Service Setup

## Prerequisites

- Docker Desktop with NVIDIA GPU support (for `whisper` and `llm`).
- BUas AI Assistants keys (`BUAS_USER_KEY`, `BUAS_ASSISTANT_KEY`) from `https://ai-assistants.buas.nl/`.
- Team GeoServer read-only credentials (`GEOSERVER_USER`, `GEOSERVER_PASSWORD`) if downloading from `geo.mspchallenge.info`.

## 1. Configure `.env`

From `Voice/`:

```bash
cp .env.example .env
```

Fill in:
- `BUAS_USER_KEY` — Profile key from the BUas AI Assistants portal.
- `BUAS_ASSISTANT_KEY` — Assistant key from your assistant's link.
- `GEOSERVER_USER` / `GEOSERVER_PASSWORD` — Optional; wrap the password in single quotes if it contains `$`.

## 2. Start the Stack

From `Voice/`:

```bash
docker compose -f voice-stack.yml up -d --build
```

First run pulls `nomic-embed-text` into the `auggis-ollama` volume if not already present:

```bash
docker exec -it voice-llm-1 ollama pull nomic-embed-text
```

Wait until `/health` reports `"ready": true`:

```bash
curl http://localhost:8080/health
```

## 3. Connect Unity

- **Host on the same PC as Docker**: No configuration needed; `VoiceGroupChannel` defaults to `127.0.0.1:8080`.
- **Host on another machine (e.g. standalone Quest host)**: Enter the Docker PC's LAN IP in the main menu voice helper address field. Ensure Windows Firewall allows TCP `8080`.
- **Joined headsets**: No voice configuration or port `8080` access needed; all requests route through the session host over Netcode.

## Common Operations

- Apply prompt edits (`interface/voice-instructions.md` or `voice-prompt.json`): `docker restart auggis-interface`
- Rebuild after Python edits: `docker compose -f voice-stack.yml up -d --build interface search`
- Check logs: `docker logs -f auggis-interface` / `docker logs -f auggis-search`
