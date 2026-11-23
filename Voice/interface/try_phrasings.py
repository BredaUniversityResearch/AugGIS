"""Send many ways of saying each command to the running interface and count which ones it understood.

    python try_phrasings.py                   every phrasing, each in a new conversation
    python try_phrasings.py --only measure    only the phrasings whose expected step starts with "measure"
    python try_phrasings.py --mode private    as the private chat, where nothing may change the map

Each phrasing is typed (the "text" field of POST /voice), so speech-to-text is not part of the test.
The answer is read for what the turn did: changed the map, searched, measured, made a layer,
downloaded, undid, asked back, or refused. A phrasing passes when that matches what it should do.
Measures and made layers download real shapes, so a full run takes a few minutes.
"""

import argparse
import json
import sys
import time

import httpx

INTERFACE_URL = "http://localhost:8080/voice"
MAP_LAYERS = ["Bathymetry", "Wind Farms", "Shipping Lanes", "Power Cables", "Telecom Cables", "Natura 2000"]
SHOWN = ["Bathymetry", "Wind Farms", "Shipping Lanes"]

# (what is said, what the turn should do). "map" is a change to the map, "measure:<op>" a measure,
# "plan:<op>" a made layer whose plan uses that operation, "refuse" an answer that changes nothing.
PHRASINGS = [
    ("hide the bathymetry", "map"),
    ("get rid of the depth layer", "map"),
    ("turn off the shipping lanes", "map"),
    ("can you switch the wind farms off", "map"),
    ("bring back the power cables", "map"),
    ("put the telecom cables on", "map"),
    ("I don't want to see the Natura 2000 areas", "map"),
    ("make the shipping lanes visible", "map"),
    ("find wind farm layers", "search"),
    ("is there anything about shipwrecks", "search"),
    ("what data do you have on fishing", "search"),
    ("look up sand extraction", "search"),
    ("how much of the wind farms lies in Natura 2000", "measure:overlap"),
    ("do the wind farms overlap with protected areas", "measure:overlap"),
    ("what is the overlap between the wind farms and Natura 2000", "measure:overlap"),
    ("which wind farms are inside Natura 2000", "measure:inside"),
    ("which wind farms touch a protected area", "measure:inside"),
    ("how many wind farms are there", "measure:count"),
    ("count the shipwrecks on the map", "measure:count"),
    ("how big are the wind farms together", "measure:area"),
    ("what's the total surface of the Natura 2000 sites", "measure:area"),
    ("how long are the power cables", "measure:length"),
    ("how far are the wind farms from the shipping lanes", "measure:distance"),
    ("what is the closest the power cables get to a wind farm", "measure:distance"),
    ("uh can you like get rid of the depth thing", "map"),
    ("only show the wind farms", "map"),
    ("so how much space do the wind farms take up", "measure:area"),
    ("are there wind farms in the protected zones", "measure:inside"),
    ("what's in the wind farm data", "measure:fields"),
    ("give me a density map of the shipwrecks", "plan:heatmap"),
    ("per wind farm, how many wrecks", "plan:count_in"),
    ("everything within 1 km of the cables", "plan:buffer"),
    ("which wind farm is nearest to each shipping lane", "plan:nearest"),
    ("put the wind farms and natura 2000 on top of each other and keep both names", "plan:overlay"),
    ("draw a 500 metre zone around the wind farms", "plan:buffer"),
    ("make a buffer of 2 km around the power cables", "plan:buffer"),
    ("combine the wind farms and Natura 2000 into one area", "plan:union"),
    ("join the wind farms and the natura sites together", "plan:union"),
    ("cut the wind farms out of Natura 2000", "plan:difference"),
    ("Natura 2000 without the wind farms", "plan:difference"),
    ("only the part of the wind farms that is inside Natura 2000", "plan:intersect"),
    ("where do the wind farms and Natura 2000 overlap, as a layer", "plan:intersect"),
    ("give me only the planned wind farms", "plan:filter"),
    ("extract the wind farms that are bigger than 100 megawatts", "plan:filter"),
    ("keep the wind farms that lie in Natura 2000, whole", "plan:select_inside"),
    ("leave out the wind farms that are in protected areas", "plan:select_outside"),
    ("how many shipwrecks are in each wind farm", "plan:count_in"),
    ("make a heatmap of the shipwrecks", "plan:heatmap"),
    ("where are shipwrecks most concentrated", "plan:heatmap"),
    ("find the peaks of the shipwreck density", "plan:peaks"),
    ("normalise the wind farm capacity by area", "plan:normalize"),
    ("show the wind farm capacity on a log scale", "plan:log"),
    ("rescale the wind farm capacity from 0 to 100", "plan:rescale"),
    ("colour the wind farms by capacity in 5 classes", "plan:classify"),
    ("what are the 3 biggest wind farms", "plan:top"),
    ("what attributes do the wind farms have", "measure:fields"),
    ("what is the average capacity of the wind farms", "measure:stats"),
    ("which wind farm overlaps which Natura 2000 site", "measure:pairs"),
    ("download the wind farms", "download"),
    ("fetch the shipwrecks layer", "download"),
]


def what_it_did(answer: dict) -> list[str]:
    """Every kind of thing the turn did, such as ["search", "measure:overlap"]."""
    did = []
    if answer.get("operations"):
        did.append("map")
    if answer.get("searches"):
        did.append("search")
    for done in answer.get("measures", []):
        op = done.get("op", "")
        if op == "plan":
            did.append("plan")
            for plan_op in done.get("plan_ops", []):
                did.append("plan:" + plan_op)
        else:
            did.append("measure:" + op)
    if answer.get("downloads"):
        did.append("download")
    kind = answer.get("kind", "")
    if kind == "undone":
        did.append("undo")
    if kind == "clarify":
        did.append("ask")
    if kind == "confirm":
        did.append("map")
    if not did:
        did.append("refuse")
    return did


def passed(expected: str, did: list[str]) -> bool:
    if expected in did:
        return True
    # A plan whose operations were not reported still counts as a plan.
    is_plan = expected.startswith("plan:")
    return is_plan and "plan" in did and not any(item.startswith("plan:") for item in did)


def send(client: httpx.Client, sentence: str, mode: str) -> dict:
    form = {
        "text": sentence,
        "layers": json.dumps(MAP_LAYERS),
        "shown": json.dumps(SHOWN),
        "conversation": "{}",
        "mode": mode,
    }
    response = client.post(INTERFACE_URL, data=form)
    return response.json()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", default="", help="only phrasings whose expected step starts with this")
    parser.add_argument("--mode", default="group", choices=("group", "private"))
    parser.add_argument("--out", default="", help="write every answer to this JSON file")
    args = parser.parse_args()

    chosen = []
    for sentence, expected in PHRASINGS:
        if expected.startswith(args.only):
            chosen.append((sentence, expected))

    results = []
    passes = 0
    with httpx.Client(timeout=200) as client:
        for sentence, expected in chosen:
            started = time.perf_counter()
            try:
                answer = send(client, sentence, args.mode)
            except httpx.HTTPError as exc:
                answer = {"kind": "failed", "reply": type(exc).__name__}
            seconds = time.perf_counter() - started
            did = what_it_did(answer)
            ok = passed(expected, did)
            if ok:
                passes += 1
            mark = "PASS" if ok else "FAIL"
            reply = str(answer.get("reply", "")).replace("\n", " ")[:110]
            print(f"{mark}  {seconds:5.1f}s  {sentence!r}\n      expected {expected}, did {did}\n      {reply}")
            results.append({"sentence": sentence, "expected": expected, "did": did, "ok": ok, "answer": answer})

    print(f"\n{passes} of {len(chosen)} understood ({args.mode} chat).")
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1, ensure_ascii=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
