"""Fixtures for the interface's tests. The fakes and samples they use are in chatkit.py."""

import asyncio

import httpx
import pytest

import conversation
from chatkit import HERE, MAP_LAYERS, REAL_CLIENT, Fake


@pytest.fixture
def say(monkeypatch):
    """Runs one sentence through conversation.turn against a Fake. The helper keeps nothing, so a test carries
    result["state"] to the next sentence itself."""

    def run(fake: Fake, sentence: str, state: dict | None = None, layers: list[str] | None = None,
            shown: list[str] | None = None, mode: str = "group", speaker: str = "", session: dict | None = None,
            region: list[float] | None = None, region_problem: str = "") -> dict:
        def fake_client(**kwargs):
            return REAL_CLIENT(transport=httpx.MockTransport(fake.answer), **kwargs)

        monkeypatch.setattr(conversation.httpx, "AsyncClient", fake_client)
        monkeypatch.setattr(conversation, "VOICE_PROMPT_PATH", str(HERE / "voice-prompt.json"))
        if state is None:
            state = {}
        if layers is None:
            layers = MAP_LAYERS
        return asyncio.run(conversation.turn(sentence, layers, state, region, region_problem, shown, mode, speaker,
                                             session))

    return run


@pytest.fixture
def found() -> dict:
    """A conversation that searched for wind farms and found E4 and G7."""
    state = conversation.new_state()
    state["history"] = [
        {"who": "auggis", "text": "The user said: find wind farms"},
        {"who": "model", "text": '{"action": "search", "query": "wind farms"}'},
        {"who": "auggis", "text": 'Search results for "wind farms":\nE4: Wind Farms (Polygons) (Human Activities), '
                                  + "closeness 0.90, on the map's area: yes"},
    ]
    state["found"] = ["E4", "G7"]
    state["scores"] = {"E4": 0.9, "G7": 0.7}
    state["version"] = "v1"
    return state
