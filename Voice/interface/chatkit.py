"""Shared fakes and samples for the interface's tests; the fixtures are in conftest.py. No test here asks a real server: Fake answers for the BUas
language model, the search service and the session host's layer API.

    python -m pytest Voice/interface
"""

import asyncio
import copy
import json
from pathlib import Path

import httpx

import session_api

HERE = Path(__file__).parent
REAL_CLIENT = httpx.AsyncClient

MAP_LAYERS = ["Bathymetry", "Wind Farms", "Shipping Lanes", "Cables"]
BELGIAN_BOX = [3797132.0, 3137432.0, 3965925.0, 3291676.0]

WIND_FARMS = {"id": "E4", "source": "emodnet", "group": "Human Activities", "name": "windfarmspoly",
              "spoken": "Wind Farms (Polygons)", "kind": "shapes"}
CABLES = {"id": "G7", "source": "geoserver", "group": "North Sea", "name": "northsee:NS_Telecom_Cables_Emodnet_2026",
          "spoken": "NS Telecom Cables Emodnet 2026", "kind": "unknown"}

SHAPES_ANSWER = {
    "kind": "shapes", "source": "emodnet", "name": "windfarmspoly", "region": BELGIAN_BOX,
    "title": "Wind Farms (Polygons)", "features": 48, "objects": 51, "skipped": 0, "matched": 48,
    "held_back": "", "geometry": "polygons", "colours": "legend",
    "layer": {"name": "Wind Farms (Polygons)", "short": "Wind Farms (Polygons)", "tags": ["Polygon"],
              "types": [{"name": "Production"}], "data": [{"points": [[1, 2], [3, 4]], "types": [0]}]},
    "timings_ms": {"total": 910},
}
OVERLAP_ANSWER = {
    "op": "overlap", "value": 55.62, "unit": "km²",
    "line": "55.62 km² of Wind Farms (Polygons) lies inside NS Telecom Cables Emodnet 2026.",
    "details": ["Princess Elisabeth Zone"], "took_ms": 1200,
}
PLAN_ANSWER = {
    "kind": "shapes", "title": "Peaks", "value": 3, "unit": "peaks", "line": "3 peaks of the heatmap.",
    "details": [], "steps": [{"line": "A heatmap of Bathymetry."}, {"line": "3 peaks of the heatmap."}],
    "layer": {"name": "Peaks of Heatmap of Bathymetry (computed)", "short": "Peaks (computed)", "tags": ["Point"],
              "types": [{"name": "Peak"}], "data": [{"points": [[1, 2]], "types": [0]}]},
    "objects": 3, "took_ms": 900,
}

ANSWER = {"action": "answer", "operations": [], "layers": [], "reply": "Done."}
DOWNLOAD_E4 = {"action": "download", "id": "E4", "reply": ""}
UNDO = {"action": "undo", "reply": ""}
YES = {"action": "yes", "reply": ""}


def hide(layers: list[str], **extra) -> dict:
    """A model answer that hides these layers."""
    step = {"action": "answer", "operations": [{"action": "hide", "layers": layers}], "layers": [], "reply": "Hidden."}
    step.update(extra)
    return step


class Fake:
    """Answers from a script of model replies (a dict is sent as JSON, a string as it is), and records every
    request the turn made."""

    def __init__(self, replies: list, version: str = "v1", lookup_status: int = 200, download_status: int = 200,
                 download_answer: dict | None = None, download_fails: bool = False, download_delay: float = 0,
                 measure_status: int = 200, measure_answer: dict | None = None, plan_status: int = 200,
                 plan_answer: dict | None = None, host_status: int = 200):
        self.replies = list(replies)
        self.version = version
        self.lookup_status = lookup_status
        self.download_status = download_status
        self.download_answer = SHAPES_ANSWER
        if download_answer is not None:
            self.download_answer = download_answer
        self.download_fails = download_fails
        self.download_delay = download_delay
        self.measure_status = measure_status
        self.measure_answer = OVERLAP_ANSWER
        if measure_answer is not None:
            self.measure_answer = measure_answer
        self.plan_status = plan_status
        self.plan_answer = PLAN_ANSWER
        if plan_answer is not None:
            self.plan_answer = plan_answer
        self.host_status = host_status
        self.host_layers: dict[int, dict] = {}
        self.messages: list[str] = []
        self.searches: list[str] = []
        self.downloads: list[dict] = []
        self.measures: list[dict] = []
        self.plans: list[dict] = []
        self.uploads: list[dict] = []

    def host(self, request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            self.uploads.append({"params": dict(request.url.params), "host": request.url.host,
                                 "body": json.loads(request.content)})
            if self.host_status != 200:
                return httpx.Response(self.host_status, text="Layer upload refused")
            return httpx.Response(200, json={"stored": True, "layerId": 12})
        if request.url.path == "/layers":
            entries = [{"id": k, "name": v.get("name", ""), "short": v.get("short", "")}
                       for k, v in self.host_layers.items()]
            return httpx.Response(200, json=entries)
        layer_id = int(request.url.path.rsplit("/", 1)[-1])
        if layer_id not in self.host_layers:
            return httpx.Response(404, text="Layer not found")
        return httpx.Response(200, json=self.host_layers[layer_id])

    def model(self, request: httpx.Request) -> httpx.Response:
        self.messages.append(json.loads(request.content)["message"])
        reply = self.replies.pop(0)
        if isinstance(reply, str):
            return httpx.Response(200, text=reply)
        return httpx.Response(200, text=json.dumps(reply))

    def search(self, body: dict) -> httpx.Response:
        self.searches.append(body["query"])
        results = {"geoserver": [dict(CABLES, meaning=0.7)], "emodnet": [dict(WIND_FARMS, meaning=0.9)]}
        return httpx.Response(200, json={"query": body["query"], "version": self.version, "nothing_close": False,
                                         "results": results})

    def lookup(self, body: dict) -> httpx.Response:
        if self.lookup_status != 200:
            return httpx.Response(self.lookup_status, json={"error": "the layer list is not ready yet"})
        found = []
        for layer in (WIND_FARMS, CABLES):
            if layer["id"] in body["ids"]:
                found.append(layer)
        return httpx.Response(200, json={"version": self.version, "layers": found})

    async def answer(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.port == session_api.HOST_PORT:
            return self.host(request)
        if path.endswith("/init_assistant"):
            return httpx.Response(200, json={"chat_key": "k"})
        if path.endswith("/ask_assistant"):
            return self.model(request)
        body = json.loads(request.content)
        if path == "/search":
            return self.search(body)
        if path == "/layers":
            return self.lookup(body)
        if path == "/download":
            self.downloads.append(body)
            await asyncio.sleep(self.download_delay)
            if self.download_fails:
                raise httpx.ReadTimeout("too slow", request=request)
            return httpx.Response(self.download_status, json=self.download_answer)
        if path == "/measure":
            self.measures.append(body)
            return httpx.Response(self.measure_status, json=self.measure_answer)
        if path == "/plan":
            self.plans.append(body)
            if self.plan_status != 200:
                return httpx.Response(self.plan_status, json={"error": "Bathymetry has no points."})
            return httpx.Response(200, json=copy.deepcopy(self.plan_answer))
        return httpx.Response(404, json={"error": "no such path " + path})
