"""Try a plan of layer-making operations from the command line, without the voice stack running.

    python try_plan.py farms=windfarmspoly natura=natura2000areas --step "near = buffer farms 500" --step "intersect near natura"
    python try_plan.py farms=windfarmspoly pipes=pipelines --step "near = buffer pipes 2000" --step "difference farms near" --zip made.zip

Each layer is "<name>=<catalogue name>" on EMODnet, or "<name>=geoserver:<catalogue name>" for
the team GeoServer (which needs the login in Voice/.env). A step is "[<as> =] <op> <of> [<with>]
[<metres>]". Loads the layer list straight from the map servers (a few seconds). --zip writes a
config zip holding only the new layer; --add-to-zip adds it to a test zip.
"""

import argparse
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app
import catalogue
import download
import layers as layers_tool
import plan
from refused import Refused


def is_number(word: str) -> bool:
    try:
        float(word)
    except ValueError:
        return False
    return True


def parse_step(text: str) -> dict:
    """ "near = buffer pipes 2000" -> {"as": "near", "op": "buffer", "of": "pipes", "distance": 2000.0}."""
    step = {}
    rest = text
    if "=" in text:
        name, rest = text.split("=", 1)
        step["as"] = name.strip()
    words = rest.split()
    if len(words) < 2:
        raise Refused(400, "The step " + repr(text) + " needs an operation and a layer.")
    step["op"] = words[0]
    step["of"] = words[1]
    for word in words[2:]:
        if is_number(word):
            step["distance"] = float(word)
        else:
            step["with"] = word
    return step


def find(by_name: dict, text: str) -> dict:
    """The catalogue layer "name" or "geoserver:name" stands for."""
    source = "emodnet"
    name = text
    if text.startswith("geoserver:"):
        source = "geoserver"
        name = text[len("geoserver:"):]
    if (source, name) not in by_name:
        raise Refused(404, "no layer called " + repr(name) + " from " + source + " in the layer list")
    return by_name[(source, name)]


async def run(args) -> dict:
    steps = []
    for text in args.step:
        steps.append(parse_step(text))
    found, _ = await catalogue.load_catalogue()
    by_name = app.layers_by_name(found)
    layers = {}
    for text in args.layers:
        if "=" not in text:
            raise Refused(400, "A layer is written <name>=<catalogue name>, not " + repr(text) + ".")
        key, catalogue_name = text.split("=", 1)
        layers[key.strip()] = find(by_name, catalogue_name.strip())
    region = download.DEFAULT_REGION
    if args.region:
        region = layers_tool.parse_region(args.region)
    answer = await plan.run_plan(layers, steps, region)
    answer["region"] = region
    return answer


def main() -> int:
    parser = argparse.ArgumentParser(description="Make one new layer with a short plan of operations.")
    parser.add_argument("layers", nargs="+")
    parser.add_argument("--step", action="append", required=True)
    parser.add_argument("--region")
    parser.add_argument("--zip")
    parser.add_argument("--add-to-zip")
    args = parser.parse_args()

    try:
        answer = asyncio.run(run(args))
    except Refused as refused:
        print("Refused (" + str(refused.status) + "): " + refused.message)
        return 1

    for number, done in enumerate(answer["steps"], start=1):
        print(str(number) + ". " + done["line"])
    print("layer: " + answer["layer"]["name"] + ", " + str(answer["objects"]) + " objects, "
          + str(answer["took_ms"]) + " ms")
    if args.zip:
        layers_tool.write_zip(args.zip, answer)
        print("wrote " + args.zip)
    if args.add_to_zip:
        count = layers_tool.add_to_zip(args.add_to_zip, answer)
        print("added to " + args.add_to_zip + ", which now holds " + str(count) + " layers")
    return 0


if __name__ == "__main__":
    sys.exit(main())
