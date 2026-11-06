"""Search the online layer list, and download one layer as an AugGIS layer entry.

    python layers.py search "wind farms"
    python layers.py download "wind farms" --pick e3
    python layers.py download --name windfarmspoly --zip test.zip
    python layers.py download --name powercables --zip cables.zip
    python layers.py download --name windfarmspoly --as-picture --zip windfarms-picture.zip
    python layers.py download "wind farms implemented" --pick g1 --zip geoserver-windfarms.zip
    python layers.py download --source geoserver --name northsee:NS_Pipelines

search prints the closest layers on each server, numbered g1, g2 ... for the team GeoServer
and e1, e2 ... for EMODnet. download runs the same search and downloads the one picked
(--pick 3 means e3), or the layer with that catalogue name (--name, on EMODnet unless
--source geoserver). A team GeoServer layer shows as "unknown" in the search; what it is
(shapes, a group or a picture) is asked when it is downloaded, and printed as "served as".

A shape layer comes back as one vector layer, a layer group as one vector layer with one
type per member, and a picture layer (or any layer with --as-picture) as one raster layer
and its PNG.

--out writes the layer entry as JSON, and for a picture the PNG beside it with the same name
(so --out must not end in .png).
--zip writes a config zip holding only that layer, which an AugGIS server can be started
with; a picture goes in its Rastermaps folder. Needs only Python itself and the voice stack
running (docker compose -f voice-stack.yml up -d).
--add-to-zip adds the layer to a test zip (starting it if missing), so one session shows several
layers side by side. Every layer in it must be for the same --region.
"""

import argparse
import base64
import json
import math
import sys
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

DEFAULT_HELPER = "http://localhost:8080"

# The Belgian and southern Dutch coast, EPSG:3035, easting first.
DEFAULT_REGION = "3797132,3137432,3965925,3291676"

PROJECTION = "+proj=laea +lat_0=52 +lon_0=10 +x_0=4321000 +y_0=3210000 +ellps=GRS80 +units=m +no_defs"

SERVERS = (("geoserver", "g", "Team GeoServer"), ("emodnet", "e", "EMODnet"))


class HelperError(Exception):
    """The helper answered with an error, or did not answer."""


def post(helper: str, path: str, body: dict) -> dict:
    """Send a JSON request to the helper and return its JSON answer.

    Raises:
        HelperError: With the helper's own "error" sentence when it refused.
    """
    request = urllib.request.Request(
        helper.rstrip("/") + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=360) as response:
            return json.loads(response.read())
    except urllib.error.HTTPError as error:
        text = error.read().decode("utf-8", "replace")
        try:
            message = json.loads(text)["error"]
        except (ValueError, KeyError, TypeError):
            message = text[:300]
        raise HelperError(str(error.code) + ": " + str(message))
    except urllib.error.URLError as error:
        raise HelperError("the helper at " + helper + " did not answer (" + str(error.reason)
                          + "). Is the voice stack running?")


def parse_region(text: str) -> list[float]:
    """"minx,miny,maxx,maxy" as 4 numbers."""
    parts = text.split(",")
    if len(parts) != 4:
        raise argparse.ArgumentTypeError("region must be minx,miny,maxx,maxy")
    numbers = []
    for part in parts:
        number = float(part)
        if not math.isfinite(number):
            raise argparse.ArgumentTypeError("region must be 4 finite numbers, not " + part)
        numbers.append(number)
    return numbers


def numbered(found: dict) -> dict[str, dict]:
    """The search results by the number printed for them: {"g1": ..., "e1": ..., "e2": ...}."""
    by_number = {}
    for source, letter, _ in SERVERS:
        for position, layer in enumerate(found["results"][source], start=1):
            by_number[letter + str(position)] = layer
    return by_number


def print_results(found: dict) -> None:
    """Print the search results per server, with the number to pick each by and its kind."""
    if found["nothing_close"]:
        print("Nothing in the layer list is close to " + repr(found["query"]) + ".")
        return

    for source, letter, heading in SERVERS:
        print(heading)
        layers = found["results"][source]
        if not layers:
            print("  (nothing)")
        for position, layer in enumerate(layers, start=1):
            number = letter + str(position)
            kind = layer.get("kind", "unknown")
            print("  {:<4} {:<9} {:<45} {:<20} {}".format(number, kind, layer["spoken"][:45], layer["group"][:20],
                                                         layer["name"]))
        print()
    print("Download one with: python layers.py download " + json.dumps(found["query"]) + " --pick e1")


def search(helper: str, query: str) -> dict:
    return post(helper, "/search", {"query": query, "per_server": 10})


def pick_layer(found: dict, pick: str) -> dict:
    """The search result a --pick names. A bare number is an EMODnet one: 3 means e3."""
    number = pick.strip().lower()
    if number.isdigit():
        number = "e" + number

    by_number = numbered(found)
    if number not in by_number:
        raise HelperError("there is no result " + pick + "; the search gave " + ", ".join(by_number))
    return by_number[number]


def type_counts(entry: dict) -> list[list]:
    """How many objects of the entry have each type, in the order of the types."""
    counts = []
    for type_entry in entry["types"]:
        counts.append([type_entry["name"], 0])
    for vector_object in entry["data"]:
        counts[vector_object["types"][0]][1] += 1
    return counts


def print_summary(answer: dict) -> None:
    """Print what was downloaded: for shapes and groups the objects and their types, for a picture its size."""
    entry = answer["layer"]
    print("Downloaded " + answer["title"] + " (" + answer["source"] + ", " + answer["name"] + ") as " + answer["kind"])
    print("  region     " + ",".join(format(value, ".0f") for value in answer["region"]))
    print("  entry      name " + repr(entry["name"]) + ", tags " + str(entry["tags"]))
    if "served_as" in answer:
        print("  served as  " + answer["served_as"] + " (the team GeoServer's DescribeLayer)")
    timings = answer["timings_ms"]
    describe = ""
    if "describe" in timings:
        describe = "describe {} ms, ".format(timings["describe"])
    if answer["kind"] == "picture":
        print("  picture    {} x {} pixels, {} bytes, {}".format(answer["width"], answer["height"], answer["bytes"],
                                                              entry["data"]))
        print("  took       {} ms ({}picture {} ms)".format(timings["total"], describe, timings["picture"]))
        return

    print("  shapes     " + str(answer["features"]) + " downloaded, " + str(answer["objects"])
          + " objects in the entry, " + str(answer["skipped"]) + " skipped")
    print("  colours    " + answer["colours"])
    for name, count in type_counts(entry):
        print("             {:<45} {}".format(name, count))
    print_colour_sources(answer, entry)
    print("  geometry   " + answer["geometry"])
    if answer.get("held_back"):
        print("  held back  " + answer["held_back"])
    if answer["kind"] == "group":
        print_group(answer)
    took = "  took       {} ms ({}shapes {} ms".format(timings["total"], describe, timings["shapes"])
    if "legend" in timings:
        took = took + ", legend {} ms".format(timings["legend"])
    print(took + ", convert {} ms)".format(timings["convert"]))


def print_colour_sources(answer: dict, entry: dict) -> None:
    """Print where each type's colour came from, for the geometry the layer has."""
    field = entry["tags"][0].lower()
    for note in answer.get("colour_sources", []):
        if field in note:
            print("             {:<45} from {}".format(note["type"], note[field]))


def print_group(answer: dict) -> None:
    """Print what each member of a group gave, and the members left out."""
    print("  members    " + str(len(answer["members"])) + " downloaded")
    for member in answer["members"]:
        line = "             {:<45} {} shapes, {} objects".format(member["title"][:45], member["features"],
                                                                 member["objects"])
        if member["outlines"]:
            line = line + ", " + str(member["outlines"]) + " polygons as outlines"
        if member["other_geometry"]:
            line = line + ", " + str(member["other_geometry"]) + " of another geometry left out"
        print(line)
    if answer["skipped_members"]:
        print("  skipped    " + str(len(answer["skipped_members"])) + " member(s)")
    for member in answer["skipped_members"]:
        print("             " + member["title"] + " (" + member["name"] + "): " + member["reason"])


class ZipRefused(Exception):
    """The layer cannot be added to that zip."""


def empty_config(region: list[float]) -> dict:
    """A config with no layers yet, for the region. AugGIS reads the corners as the region of the table."""
    return {
        "metadata": {},
        "datamodel": {
            "region": "test",
            "projection": PROJECTION,
            "coordinate0": [region[0], region[1]],
            "coordinate1": [region[2], region[3]],
            "raster_layers": [],
            "vector_layers": [],
        },
    }


def add_layer(config: dict, pictures: dict[str, bytes], answer: dict) -> None:
    """Put the downloaded layer into the config, and a picture's PNG into pictures under its zip path."""
    datamodel = config["datamodel"]
    if answer["kind"] == "picture":
        datamodel["raster_layers"].append(answer["layer"])
        pictures[answer["layer"]["data"]] = base64.b64decode(answer["png_base64"])
    else:
        datamodel["vector_layers"].append(answer["layer"])


def save_zip(path: str, config: dict, pictures: dict[str, bytes]) -> None:
    """Write config.json at the zip's root, beside a Rastermaps folder holding the pictures."""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("config.json", json.dumps(config))
        archive.writestr("Rastermaps/", "")
        for picture_path, picture_bytes in pictures.items():
            archive.writestr(picture_path, picture_bytes)


def write_zip(path: str, answer: dict) -> None:
    """Write a config zip that holds only this layer, in the layout the Config Tool writes."""
    config = empty_config(answer["region"])
    pictures = {}
    add_layer(config, pictures, answer)
    save_zip(path, config, pictures)


def add_to_zip(path: str, answer: dict) -> int:
    """Add this layer to a test zip written by --zip or --add-to-zip, or start one. Returns its layer count.

    Raises:
        ZipRefused: When the zip is for another region, or already holds a layer of this name.
    """
    if not Path(path).exists():
        write_zip(path, answer)
        return 1

    pictures = {}
    with zipfile.ZipFile(path) as archive:
        config = json.loads(archive.read("config.json"))
        for name in archive.namelist():
            is_picture = name.startswith("Rastermaps/") and not name.endswith("/")
            if is_picture:
                pictures[name] = archive.read(name)

    datamodel = config["datamodel"]
    region = answer["region"]
    zip_region = datamodel["coordinate0"] + datamodel["coordinate1"]
    if zip_region != list(region):
        raise ZipRefused(path + " is for the region " + ",".join(format(value, ".0f") for value in zip_region)
                         + ", not this one")

    layer_name = answer["layer"]["name"]
    for existing in datamodel["raster_layers"] + datamodel["vector_layers"]:
        if existing["name"] == layer_name:
            raise ZipRefused(path + " already holds " + repr(layer_name))

    add_layer(config, pictures, answer)
    save_zip(path, config, pictures)
    return len(datamodel["raster_layers"]) + len(datamodel["vector_layers"])


def write_out(path: str, answer: dict) -> None:
    """Write the layer entry as JSON, and for a picture its PNG beside it: cables.json, cables.png."""
    with open(path, "w", encoding="utf-8") as file:
        json.dump(answer["layer"], file, indent=1)
    print("Wrote the entry to " + path)
    if answer["kind"] == "picture":
        png_path = Path(path).with_suffix(".png")
        png_path.write_bytes(base64.b64decode(answer["png_base64"]))
        print("Wrote the picture to " + str(png_path))


def main() -> int:
    parser = argparse.ArgumentParser(description="Search the online layer list, and download one layer.")
    parser.add_argument("--helper", default=DEFAULT_HELPER, help="the voice interface, default " + DEFAULT_HELPER)
    commands = parser.add_subparsers(dest="command", required=True)

    search_command = commands.add_parser("search", help="list the closest layers on each server")
    search_command.add_argument("query", help='a few search words, such as "wind farms"')

    download_command = commands.add_parser("download", help="download one layer as an AugGIS layer entry")
    download_command.add_argument("query", nargs="?", help="search words, then --pick one of the results")
    download_command.add_argument("--pick", default="e1", help="which result: e3 (or 3), g2. Default e1")
    download_command.add_argument("--name", help="a catalogue name instead of a search, such as windfarmspoly")
    download_command.add_argument("--source", choices=("emodnet", "geoserver"), default="emodnet",
                                  help="where --name is: emodnet (default) or geoserver, the team GeoServer")
    download_command.add_argument("--region", type=parse_region, default=parse_region(DEFAULT_REGION),
                                  help="minx,miny,maxx,maxy in EPSG:3035, default the Belgian coast")
    download_command.add_argument("--out", help="write the layer entry to this JSON file")
    download_command.add_argument("--zip", help="write a config zip holding only this layer")
    download_command.add_argument("--add-to-zip", help="add this layer to a test zip, or start one if it is missing")
    download_command.add_argument("--as-picture", action="store_true",
                                  help="download the layer as the server draws it (a PNG), even when it has shapes")

    args = parser.parse_args()
    if args.command == "download" and args.out and args.out.lower().endswith(".png"):
        parser.error("--out is the JSON file; for a picture the PNG is written beside it with the same name. "
                     + "Give a name ending in .json")

    try:
        if args.command == "search":
            print_results(search(args.helper, args.query))
            return 0

        if args.name:
            source = args.source
            name = args.name
        elif args.query:
            found = search(args.helper, args.query)
            if found["nothing_close"]:
                print("Nothing in the layer list is close to " + repr(args.query) + ".")
                return 1
            layer = pick_layer(found, args.pick)
            print("Picked " + args.pick + ": " + layer["spoken"] + " (" + layer["source"] + ", " + layer["name"] + ")")
            source = layer["source"]
            name = layer["name"]
        else:
            parser.error("download needs search words or --name")

        body = {"source": source, "name": name, "region": args.region, "as_picture": args.as_picture}
        answer = post(args.helper, "/download", body)
    except HelperError as error:
        print("Refused: " + str(error), file=sys.stderr)
        return 1

    print_summary(answer)
    if args.out:
        write_out(args.out, answer)
    if args.zip:
        write_zip(args.zip, answer)
        print("Wrote a one-layer config zip to " + args.zip)
    if args.add_to_zip:
        try:
            count = add_to_zip(args.add_to_zip, answer)
        except ZipRefused as error:
            print("Not added: " + str(error), file=sys.stderr)
            return 1
        print("Added it to " + args.add_to_zip + ", which now holds " + str(count) + " layer(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
