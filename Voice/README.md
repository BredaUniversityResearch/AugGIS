# VoiceCLI

Give it layer names, speak, get layer commands back. No headset, no Unity, no AugGIS server.

Commands to copy-paste are in `commands.txt`.

## Run

```powershell
docker compose -f voice-stack.yml up -d
python voice.py --layers "Population,Bathymetry,Shipping lanes,Wind farms"
```

Press Enter, speak, Ctrl+C to quit. Or double-click `run-demo.cmd`.

Say "turn off bathymetry and show the shipping lanes" and it prints two operations.

## Shape

```
voice.py  ->  helper :8080  ->  whisper :9000  ->  llm :11434
mic, WAV      coordinates      transcript         operations
```

1) Records the mic with ffmpeg, 16 kHz mono
2) Posts the WAV and the layer names to the helper
3) Helper gets a transcript from Whisper
4) Helper sends the transcript to the LLM with the layer names as a JSON schema enum
5) Prints the transcript, the operations and the timings

## Options

| Flag | What |
| --- | --- |
| `--layers "A,B,C"` | Layer names. Required. |
| `--list-mics` | Lists microphones |
| `--mic "name"` | Which microphone. Defaults to the first real one. |
| `--seconds N` | Record a fixed N seconds instead of until Enter |
| `--wav file.wav` | Send a file instead of recording |
| `--once` | One command then exit |
| `--no-trim` | Whisper silence filter off |
| `--no-start` | Do not start the containers |
| `--helper URL` | Default `http://localhost:8080` |

## Layer names are an argument

The helper builds the JSON schema enum from the list the caller sends, and the model is
constrained to that enum, so it cannot name a layer that is not in the session. Session
layers come from whatever config was exported, so they are not known when the helper
starts.

Unity sends `LayerManager.AllLayers` to the same endpoint. This sends what was typed.

## Files

| File | What |
| --- | --- |
| `voice.py` | The client |
| `helper/app.py` | The service, `POST /command` and `GET /health` |
| `helper/prompt.json` | System prompt and examples. Bind-mounted, restart applies it in 3s. |
| `voice-stack.yml` | 3 containers, only the helper publishes a port |
| `commands.txt` | Every command, to copy-paste |

## Caught me out

1) Ollama unloads an idle model after 5 minutes, putting a 20 second wait on whoever speaks
next. Set `keep_alive` on the request and `OLLAMA_KEEP_ALIVE` on the container.

2) Whisper cannot report hearing nothing, it always produces plausible text. Given silence
and the layer names as expected vocabulary it returns the layer names, and the LLM turns
them on. The helper drops any transcript made only of layer-name words.

3) The GPU image is 31.8 GB, the CUDA runtime rather than the model.

4) Check the GPU from inside the container. A silent fall back to the processor looks like
nothing until you time it.

5) Stop ffmpeg by sending it `q`. A killed recording reads as zero length.

## Needs

ffmpeg on PATH, `requests`, Docker Desktop, NVIDIA GPU.

## Download a layer

The search container can also download one layer it found and hand it back as one layer
entry, in the shape AugGIS's `config.json` uses, from EMODnet and from the team GeoServer
(with its login, see *Team GeoServer*): shape layers, layer groups (merged into one layer)
and picture layers (a PNG of the region). Nothing
is sent to a headset: the answer goes back to whoever asked, and the container keeps nothing.
Searching works exactly as before; downloading is a separate, extra command.

```powershell
python layers.py search "wind farms"
python layers.py download "wind farms" --pick e1
python layers.py download --name windfarmspoly --zip test.zip
python layers.py download --name telecablesactual --zip cables.zip
python layers.py download --name vesseldensity_allavg --zip vessels.zip
python layers.py download --name windfarmspoly --as-picture --zip windfarms-picture.zip
python layers.py download "wind farms implemented" --pick g1 --zip geoserver-windfarms.zip
python layers.py download --source geoserver --name northsee:NS_Telecom_Cables_Emodnet_2026
```

`search` numbers the team GeoServer's results `g1, g2 ...` and EMODnet's `e1, e2 ...`, and
shows each one's kind. `--pick 3` means `e3`; without `--pick` it takes `e1`. `--name` is the
catalogue name, the last column of `search`, on EMODnet unless `--source geoserver`. `--region minx,miny,maxx,maxy` (EPSG:3035,
easting first) defaults to the Belgian coast box `3797132,3137432,3965925,3291676`.
`--out layer.json` writes the entry (and, for a picture, `layer.png` beside it), `--zip
test.zip` writes a config zip that holds only that layer. `--as-picture` asks for any layer
as the server draws it, a PNG, even when it has shapes. `--helper URL` defaults to `http://localhost:8080`. The script needs only Python.

The same request without the script, from PowerShell (5 or 7):

```powershell
irm http://localhost:8080/download -Method Post -ContentType application/json -Body '{"source":"emodnet","name":"windfarmspoly"}'
```

It prints the answer's fields; `.layer` is the entry. `curl.exe` works too, but how its
quotes have to be written differs between PowerShell 5 and 7, and `irm` does not care.

The sections above *Download a layer* (`voice.py`, `helper/app.py`, `POST /command`,
`run-demo.cmd`) predate the `interface` service, which now answers the headset on `POST /voice`
and passes `/search` and `/download` on; the compose services are `whisper`, `llm`, `search`,
`interface` and `ollama`.

Write `--out` and `--zip` files outside `Voice/`, for example into
`personal development branch\SessionWork\`; the short names above land in `Voice/` as
untracked files that could be committed by mistake. `--out` must end in `.json` (a `.png`
name is refused, because the picture is written beside the JSON with that name).

Two more fields of a shape or group answer:

- `geometry`: the geometry the layer got. A single layer that mixes geometries gets the one
  most of its shapes have, the same rule as a group, and the sentence names what was left
  out: `polygons, the geometry most of the layer's shapes have; left out, because an AugGIS
  layer holds one geometry: 2 points`. The left-out shapes are also in `skipped`.
- `held_back`: `""`, or a sentence when the server matched more shapes in the region than it
  sent (`numberMatched` larger than the shapes received), which would mean shapes are
  missing; for a group, one sentence per member. `layers.py` prints it. No server does it
  today: each one allows 1,000,000 or more shapes per answer (WFS `CountDefault`, checked
  2026-10-27).

A region with NaN or infinity in it is refused with a 400, like a backwards one.

### Which layers download

Every layer in the search has a `kind`:

| Kind | What it is | Download |
| --- | --- | --- |
| `shapes` | EMODnet serves its shapes (WFS) as well as its picture | yes |
| `group` | a bundle of other layers, such as Power Cables, which is 4 cable layers | yes, merged into one layer with one type per member (see *Groups*) |
| `picture` | EMODnet serves only a picture (WMS), such as the vessel density maps | yes, as a PNG of the region (see *Pictures*) |
| `unknown` | every team GeoServer layer: what it is is asked when it is downloaded | yes, as whatever its DescribeLayer says (see *Team GeoServer*) |
| `unknown` | an EMODnet layer whose server's shape list did not answer at start | refused |

A layer's shape address is its picture address with the last part, `/wms`, swapped for `/wfs`.
That holds on all 6 EMODnet servers that answer. Physics has to be given its direct address,
`prod-geoserver.emodnet-physics.eu/geoserver/EMODnet/wms`: the older
`geoserver.emodnet-physics.eu/geoserver/emodnet/wms` redirects there, but encodes the question
a second time on the way, and every shape and legend request then fails with
`400 Requested bounding box contains wrong number of coordinates`. The shape name can carry a workspace that the
picture name leaves out (`windfarmspoly` is `emodnet:windfarmspoly`), so the names are matched
on the part after the `:`.

A group is recognised by its style: GeoServer calls a group's style `default-style-<name>`,
where a real layer has a style of its own.

### What the entry looks like

```json
{"name": "Wind Farms (Polygons) (EMODnet)", "short": "Wind Farms (Polygons) (EMODnet)",
 "tags": ["Polygon"],
 "types": [{"name": "Production", "value": 3, "polygonColor": "#E6B77433", "lineColor": "#B87500FF", "...": "..."}],
 "data": [{"points": [[3841230.5, 3203451.2], "..."], "gaps": [], "types": [3],
           "metadata": {"name": "Borssele Kavel V", "status": "Production", "...": "..."}}]}
```

- One object per polygon, per line and per point. A shape made of 2 polygons becomes 2
  objects, and a polygon's holes go in `gaps`.
- Polygons and lines are kept whole, because AugGIS cuts them to the table's region itself.
  AugGIS does not cut points, so points outside the region are left out.
- `tags` is only the geometry tag: `Polygon`, `Line` or `Point`. Other tags switch on extra
  drawing in AugGIS (`Polygon` + `Electricity` + `Production` puts wind turbine models on every
  shape, see `DisplayMethods_Default.json`), so none are added until someone decides which
  layer should get which.
- The shapes' attributes go under `metadata`, as text. That is the field AugGIS reads. Empty
  ones are left out.

### Colours

The colours come from the layer's legend, which EMODnet sends as JSON. Each rule of the legend
becomes a type, and each shape gets the first rule it matches. A shape that matches no rule
gets a grey type called `Other`.

- The polygon fill is the rule's fill with its opacity as a 4th byte: `#E6B774` at 0.2 is
  `#E6B77433`. AugGIS reads a colour with 8 digits as red, green, blue, see-through.
- The line colour is the rule's line, or its polygon outline. Where a rule draws 2 lines
  (EMODnet draws pipelines as a black casing with a coloured line on top), the top one is kept.
- A point drawn with an icon has no colour in the legend, so each such rule gets one of 8 spare
  colours. A point drawn as a circle keeps the circle's colour.
- Line width is 1 and the fill pattern is plain, as the Config Tool writes them.

Only 2 kinds of rule are read: a rule with no filter, and a rule with one
`[attribute = 'value']`. Of EMODnet Human Activities' 160 shape layers, that covers 148. The
other 12 use rules such as `[mw_fshn > '0' AND mw_fshn <= '1']` and get one colour for
everything, taken from their first rule. The answer's `colours` says which happened: `legend`,
or `single colour, complex rules not supported yet`.

### Groups

A layer group is a bundle of layers that the map server draws as one picture: Power Cables
is 4 cable layers, one per country's data. The group's legend lists its members, and every
member with shapes is downloaded and merged into **one** vector layer:

- `name` and `short` are the group's name plus ` (EMODnet)`: `Power Cables (EMODnet)`.
- One type per member, named after the member the way the layer list says it
  (`Telecommunication Cables - FR SHOM`), coloured with the first rule of that member's legend.
  The type name is what the headset's layer probe shows for an object, so it says which
  member an object came from. MSP does the same: its group layers set
  `layer_property_as_type` to `original_layer_name`, one type per member
  (`GameListCreationMessageHandler.php:508`).
- Every object's `metadata` gets a `member` field with that same name.
- A member with several legend rules is drawn in its first rule's colour, so there stays one
  type per member; the answer's `colours` says how many members that happened to.
- A member whose colour an earlier member already has gets the next spare colour (red, green,
  blue, ...) that no earlier member draws in, so 2 members never look like one; the answer's
  `colours` says how many. Colours are compared by red, green and blue only, so the same
  colour at another see-through level counts as the same.
- A member that cannot be downloaded as shapes (only a picture, a group itself, not in the
  layer list) is listed in `skipped_members` with the reason. A group where no member has
  shapes is refused, and the refusal says it can still be downloaded with `--as-picture`.
- `members` says what each member gave: shapes downloaded, objects in the entry, and what was
  left out.

**Mixed geometry.** An AugGIS vector layer has one geometry tag (`Polygon`, `Line` or
`Point`), which picks how it is drawn. Of the 87 EMODnet groups with shapes, 31 mix
geometries, all on Geology and Seabed habitats, mostly polygons with points (counted
2026-10-26 from each member's `DescribeFeatureType`); the 2 Human Activities groups are lines
only. A mixed group gets the geometry most of its objects have. When that is lines, polygons
are kept as their outlines. Everything else of another geometry is left out, and **never
silently**: the answer's `geometry` sentence and its `left_out_geometry` list name every member
that lost objects and how many:

```
geometry   polygons, the geometry most of the group's objects have; the group also has 26 points;
           left out, because an AugGIS layer holds one geometry: 26 points of Aggregates (points)
```

The other way, one layer per geometry the way the Config Tool splits a GeoJSON file into
`_point`, `_line` and `_polygon` layers (`SettingsDataCreator.cs:60-80`), would make one
spoken request give 2 or 3 layers; not done unless Chris wants it.

Tried 2026-10-27 on the Belgian box:

| Group | Members | Gave | Geometry |
| --- | --- | --- | --- |
| `powercables` | 4 | 67 objects, all from NL Rijkswaterstaat (24 shapes) | lines |
| `telecablesactual` | 7 | 122 objects: NL Rijkswaterstaat 100, FR SHOM 19, FR SIGCables 3 | lines |
| `cp_wp7_marine_aggregates` | 2 | 119 polygons; 26 points of "Aggregates (points)" named as left out | polygons |
| `ospar_2025_group` | 2 | 27628 polygons in 18 s; 12 points named as left out | polygons |
| `bgs:cp_wp8_submerged_landforms` | 16 | 19 polygons from 3 members | polygons |

### Pictures

A `picture` layer, or any layer asked with `--as-picture` (`"as_picture": true`), comes back
as one raster layer and its PNG. The PNG is one WMS GetMap of exactly the region:

- WMS **1.1.1**, `srs=EPSG:3035`, `bbox` easting first. WMS 1.3.0 reads that box northing
  first for this projection and silently sends a picture of the wrong place.
- The long edge is 1024 pixels and the other follows the region's shape (1024 x 936 for the
  Belgian box).
- `transparent=true`, so where there is no data the PNG is see-through.

The entry is the Config Tool's raster shape, the same fields its terrestris basemap gets
(`ConfigDataCreator.cs`, `Basemap_Generated`):

```json
{"name": "Vessel Density Annual Averages - All types (EMODnet)", "short": "...",
 "data": "Rastermaps/emodnet_vesseldensity_allavg.png", "tags": ["Raster"],
 "mapping": [], "types": [], "scale": {"min_value": 0, "max_value": 0, "interpolation": 0, "groups": []},
 "coordinate0": [3797132.0, 3137432.0], "coordinate1": [3965925.0, 3291676.0]}
```

- AugGIS finds a picture by its file name up to the **first dot**, both when it unpacks the
  zip (`ZipUtil.cs`) and when the layer looks it up from `data` (`RasterLayer.cs`), and two
  pictures with the same key stop the import. So the key is `emodnet_` plus the layer name with
  everything but letters, digits and `_` made `_`: `emodnet:mean_multicolour` gives
  `emodnet_mean_multicolour`.
- `tags: ["Raster"]` sends it to the *Raster Quad* display, which shows the PNG's own colours
  on a flat quad between `coordinate0` and `coordinate1`, the region's corners.
- The answer carries the PNG itself as base64 text in `png_base64` (with `key`, `width`,
  `height`, `bytes`). One answer then holds the whole layer, so the helper keeps no file
  between calls (it will run on a university server, with nothing per session), and the
  team's database stores a raster as PNG bytes anyway. Base64 makes it a third bigger: the
  multicolour depth map is 1.3 MB as PNG and 1.8 MB as text.
- A picture that is see-through everywhere is refused with `Nothing from <title> lies in this
  region: its picture is empty.` A layer the server draws only closer in looks the same:
  `eusm2025_eunis2019_full` has 18068 shapes in the Belgian box but a scale limit of
  1:500 000, so its picture is empty here; the refusal says so.
- `--as-picture` on a shape layer or a group gives the server's own styling (all of a complex
  legend, icons, hatches) where the shape download gives one colour per rule or per member.
  What is lost: the layer probe has no objects to show, only the picture.

Tried 2026-10-27 on the Belgian box: `vesseldensity_allavg` (49 KB), `emodnet:mean_multicolour`
(1.3 MB, 2.4 s), `windfarmspoly --as-picture` (82 KB) and `powercables --as-picture` (50 KB);
`windfarmspoly --as-picture` over the Alps and `eusm2025_eunis2019_full --as-picture` were
refused as empty.

**See-through pixels will almost certainly show as solid colour.** The *Raster Quad* display
(`DMRasterQuad.cs`) copies `Assets/Plugins/POV_Unity/Materials/RasterQuadMat.mat`, sets only
its `_BaseMap` to the PNG and changes nothing else. That material is URP's own *Unlit* shader
set up opaque: `RenderType: Opaque`, `_Surface: 0`, `_AlphaClip: 0`, `_SrcBlend 1` /
`_DstBlend 0`. An opaque unlit material draws every pixel and ignores the PNG's alpha, so a
"no data" pixel shows the colour stored under its alpha. In the downloads of 2026-10-27, 93 %
of `windfarmspoly --as-picture` is see-through pixels stored as white, and 30 % of
`vesseldensity_allavg` is see-through pixels stored as black: the first would cover the
whole table in a white rectangle with the wind farms on it. Read from the material, not yet
seen on a Quest. Nothing on the helper's side can make an opaque quad see-through, so the
choice is Chris's:

1. Turn on `_AlphaClip` (pixels under a threshold are not drawn) or make the surface
   Transparent on `RasterQuadMat`. That is a team file, and it changes every raster layer,
   including the Config Tool's own.
2. Live with opaque pictures: fine for layers that cover the whole region (the depth map),
   wrong for layers that are mostly "no data" (any shape layer asked `--as-picture`).

### Team GeoServer

The team GeoServer (`geo.mspchallenge.info`) needs a login for its data: without one it
answers "no such layer" for almost every layer. The helper uses the read-only account MSP
itself uses, from 2 lines in `Voice/.env` (git-ignored; `.env.example` has the names):

```
GEOSERVER_USER='...'
GEOSERVER_PASSWORD='...'
```

`voice-stack.yml` hands them to the search container only, and the login is sent as HTTP
basic authentication, only to `geo.mspchallenge.info` itself (the addresses inside a
DescribeLayer answer are not used, so it cannot be sent anywhere else). After changing `.env`,
recreate the container: `docker compose -f voice-stack.yml up -d search`. `/health` on the
search container says `"geoserver_login": true` when both are set.

**What a layer is, asked at download time.** The layer list names all 494 of the GeoServer's
layers from its tile-cache list, which does not say what each is, so they show as `unknown`
in the search (asking all 494 when the service starts would be 494 more requests). The one
layer picked is asked with one WMS `DescribeLayer`, the way MSP's `GeoServerCommunicator`
does it, and its answer decides what is downloaded:

| DescribeLayer says | Downloaded as | Example |
| --- | --- | --- |
| one layer, `owsType` `WFS` | shapes: WFS 2.0.0 GetFeature, `srsName=EPSG:3035`, `bbox` easting first (the same request as EMODnet's) | `northsee:NS_Pipelines` |
| one layer, `WCS` | a picture: WMS 1.1.1 GetMap PNG of the region | `northsee:NS_Bathymetry_Raster` |
| one layer, no `owsType` | a picture; it is a layer the GeoServer passes on from another server | `northsee:fishingbeamtrawls` (EMODnet's) |
| several layers | a group, merged into one layer the same way as an EMODnet group | `northsee:NS_Telecom_Cables_Emodnet_2026`, 4 members |

The answer's `served_as` says which (`WFS`, `WCS`, `WMS`, `group of 4`). The names end in
` (team GeoServer)`, and a picture's key starts with `geoserver_`
(`geoserver_NS_Bathymetry_Raster`).

North Sea, 2026-10-27: of 164 layers, 119 answer DescribeLayer with the login: 75 `WFS` (one
of them the telecom group), 27 `WCS` and 17 with no `owsType` (one of them the
`NS_Cable_Corridors_MarisNEEC` group, whose 2 members are both passed on, so it downloads only
as a picture, and that picture fails while its source answers 404). The whole server has 4
groups, 2 of them in the North Sea. The other 45 North Sea layers say "no such layer" even
with the login: deleted layers whose tile-cache entry is left, or layers the read-only account
may not read.

**Colours.** The legend is asked as for EMODnet. The GeoServer does not draw with MSP's
colours (MSP keeps its colours in its own config files, `North_Sea_basic_1.json`). Of the 164
North Sea layers, 111 gave a legend (counted 2026-10-28): 69 use GeoServer's default style, one
rule with no filter (grey polygons with a black outline, blue lines, red squares), 6 its
*generic* style, 30 raster styles and 6 styles of their own. The generic style's rules pick
a colour by geometry (`[dimension(geometry()) = '1']` is a line); those rules are read as
"the rule for this layer's geometry", so a line layer gets the blue line and not one colour
for complex rules. Every member of a group then has the same blue, so each member after the
first gets the next spare colour (red, green, ...), and the answer's `colours` says how many.

**Refusals**, each one sentence on the panel:

| Case | Answer |
| --- | --- |
| no login in `.env` | 503 `The team GeoServer login is not set on the helper, so its layers cannot be downloaded. Put GEOSERVER_USER and GEOSERVER_PASSWORD in Voice/.env and recreate the search container.` (nothing is asked) |
| wrong login | 502 `The team GeoServer refused the helper's login (401). Check GEOSERVER_USER and GEOSERVER_PASSWORD in Voice/.env, then recreate the search container.` |
| DescribeLayer says no such layer | 404 `The team GeoServer says it has no layer northsee:NS_Pipelines_DT (Pipelines DT). Either the helper's read-only login may not read it, or it was deleted and only its entry in the tile-cache list is left.` |
| nothing in the region | 422 `Nothing from Wind Farms Implemented lies in this region.` (an empty picture says so too) |
| a group with no shape members | 422, naming each member and why, and pointing to `as_picture` |
| a passed-on layer whose source is down | 502 with the GeoServer's own reason: `NS_Cable_Corridors_MarisNEEC --as-picture` gives `... Server returned HTTP error code 404 for URL https://geo-service.maris.nl/...` |

Tried 2026-10-27 on the Belgian box:

| Layer | Picked | Result |
| --- | --- | --- |
| `northsee:NS_Wind_Farms_Implemented` | `"wind farms implemented" --pick g1` | WFS, 14 polygons, 394 ms |
| `northsee:NS_Pipelines` | `"pipelines" --pick g1` | WFS, 49 lines, 295 ms |
| `northsee:NS_Telecom_Cables_Emodnet_2026` | `"telecom cables" --pick g3` | group of 4: NL Rijkswaterstaat 100 objects (blue), FR SIGCables 3 (red), DE and UK 0; 713 ms |
| `northsee:NS_Bathymetry_Raster` | `"bathymetry" --pick g4` | WCS, 1024 x 936 PNG, 70 KB, 1.9 s |
| `northsee:fishingbeamtrawls` | `--source geoserver --name` | passed on (WMS), PNG 303 KB |
| `northsee:NS_Wind_Farms_Implemented --as-picture` | `--source geoserver --name` | PNG 45 KB |

The 4 zips (wind farms, pipelines, telecom group, bathymetry) each reached
`Config import completed!` on the `server-1005-rebased` build with no `CONFIG WARNING` and no
exception after `Loaded config`; the bathymetry log has
`Loaded image geoserver_NS_Bathymetry_Raster.png, texture format: ARGB32`.

The North Sea rasters are MSP *value maps*: grey from 0 (black, no data) to 255, which MSP
turns into colours with its own config. As a picture they come out as they are, a dark grey
image with land black and opaque (MSP asks for them with `transparent=FALSE` too).

### See it on the table

A config zip is a plain zip file with `config.json` at its root and a `Rastermaps` folder
beside it for pictures. That is all an AugGIS server needs to start. The Config Tool is one way
to make one; `layers.py --zip` is another, and its zip holds only the one layer.

1) Make the zip:

```powershell
cd "C:\Users\schre\Documents\GitHub\Internship\personal development branch\AugGIS-personal\Voice"
python layers.py download --name windfarmspoly --zip "C:\Users\schre\Documents\GitHub\Internship\personal development branch\SessionWork\windfarms-test.zip"
```

2) Start the server with it. The quotes around `configUrl=...` matter: the path has spaces, and
without the quotes the server gets only the part before the first space and loads nothing. The
Config Tool's `launch_server` passes the path without quotes (`ServerLauncher.cs:26`), so do
not use it for a path with spaces.

```powershell
$Server = "C:\Users\schre\Documents\GitHub\Internship\personal development branch\Builds\server-1005-rebased\AugGISServer.exe"
$Zip = "C:\Users\schre\Documents\GitHub\Internship\personal development branch\SessionWork\windfarms-test.zip"
$Log = "C:\Users\schre\Documents\GitHub\Internship\personal development branch\Builds\windfarms-test.log"
Start-Process -FilePath $Server -ArgumentList "-batchmode", "-nographics", "-logFile", "`"$Log`"", "`"configUrl=$Zip`"" -WindowStyle Hidden
```

Nothing opens on screen, and the prompt comes back at once while the server keeps running.
The `` `" `` pairs put real quote marks around the log path and around `configUrl=<zip path>`,
so each reaches the server as one piece. Started with `& $Server ... configUrl="$Zip"` instead,
the server also works, but it holds the terminal until it is stopped (a server build in
batch mode is a console program).

Check it is listening (one line with 50123 means yes):

```powershell
Get-NetUDPEndpoint -LocalPort 50123
```

3) Check the log, after about 20 seconds:

```powershell
Select-String -Path $Log -Pattern "Launch argument set", "Loaded config", "Loading layer", "Config import completed", "Exception", "CONFIG WARNING", "Shape data is incorrect"
```

Wanted, in this order: `Launch argument set: <the zip path>`, `Loaded config config.json`,
for a picture `Loaded image <key>.png, texture format: ARGB32`,
`Config import progress: Loading layer (1/1, Wind Farms (Polygons) (EMODnet))` and
`Config import completed!`. A `CONFIG WARNING` or an `Exception` after `Loaded config` means
the entry is wrong. (A few `Exception` lines about OpenXR near the top are normal for a server
with no headset attached.) Tried 2026-10-26 with this server build and the wind farms, pipelines
and offshore installations zips: all 3 reached `Config import completed!` with no warning.
Tried 2026-10-27 with the `telecablesactual` group zip and the `vesseldensity_allavg` picture
zip: both reached `Config import completed!` with no `CONFIG WARNING` and no exception after
`Loaded config`, and listened on UDP 50123.

`Shape data is incorrect skipping shape mesh generation` is not the entry being wrong: AugGIS
writes it each time it cannot cut a polygon into triangles (`DMAreaColour.cs`), usually one too
small to draw, and leaves that polygon off the table. The import still completes. Seen 620
times with the UK reefs layer (Seabed habitats), whose 711 polygons are often tiny (half are
under 625 m², a 25 m square); the wind farms, pipelines and offshore installations zips write
it 0 times.

4) Find the laptop's address, the IPv4 of the wifi adapter (iotroam on campus):

```powershell
ipconfig | Select-String "IPv4"
```

5) On the Quest: the same wifi as the laptop. Open AugGIS, Join Session, IP, and type
`<that address>:50123`. On the laptop the wifi must be a Private network
(`Get-NetConnectionProfile`), and the first start of a server exe asks to let it through the
firewall: allow it on Private networks.

6) What you see: only the wind farms, as see-through coloured areas with outlines, on an
otherwise empty table of the Belgian coast. There is no sea floor or other layer, because the
zip holds only this one.

7) Stop the server:

```powershell
Stop-Process -Name AugGISServer
```

### Files

| File | What |
| --- | --- |
| `layers.py` | The command line: `search` and `download` |
| `search/emodnet.py` | EMODnet downloads: picks shapes, group or picture from the layer's `kind` |
| `search/geoserver.py` | Team GeoServer downloads: the login, DescribeLayer, then shapes, group or picture |
| `search/download.py` | The steps both sources share: fetch the shapes, a group's members or the picture, then convert |
| `search/fetch.py` | Every request to a map server (shapes, legend, picture), and nothing that converts |
| `search/colours.py` | Turns a layer's legend rules into its types and their colours |
| `search/convert.py` | Turns the shapes and their types into one AugGIS vector layer entry |
| `search/group.py` | Merges the members of a layer group into one entry |
| `search/picture.py` | The picture's size, key, empty check and raster entry |
| `search/refused.py` | `Refused`, the error every step raises with a status and a sentence |
| `search/catalogue.py` | Gives every layer its `kind` from each EMODnet server's shape list |
| `search/app.py` | `POST /download` |
| `interface/app.py` | Passes `POST /search` and `POST /download` on, so `:8080` serves them |
| `search/test_colours.py`, `search/test_convert.py`, `search/test_fetch.py`, `search/test_download.py`, `search/test_group.py`, `search/test_picture.py`, `search/test_emodnet.py`, `search/test_geoserver.py`, `search/test_catalogue.py`, `search/test_data/` | Offline tests: `python -m pytest search`. The `geoserver_*` answers were saved from the team GeoServer and hold no login |

### Later

- **Rules with AND, OR, `<`, `>`, IN or IS NULL.** 12 of the 160 Human Activities shape
  layers use them, checked 2026-10-26:
  - 8 fishing layers are number bands, 8 to 10 rules each:
    `[mw_fshn > '0' AND mw_fshn <= '1']` ... `[mw_fshn > '500']`.
  - 3 sea-use zoning layers use OR and IS NULL:
    `[seausefct = 'Priority' OR seausefct = 'Reserved' OR seausefct IS NULL]`.
  - 1 (`intconventions`) uses a list: `[name IN ('OSPAR Maritime Area; Region I', ...)]`.

  Why not now: reading these needs a small reader for GeoServer's filter language (brackets,
  AND before OR, IN lists, IS NULL) instead of one pattern, and the bands compare a number in
  the data (`79.88985833`) with a number written as text in the filter (`'0'`): compared as
  text, `'79.9' > '500'` comes out true and the shape lands in the top band. A wrong reading
  paints shapes in the wrong band and nothing on the table shows it is wrong, where one colour
  is plainly one colour. Worth doing when a fishing layer is actually wanted on the table.
- See-through pixels of a picture: `RasterQuadMat` is opaque, so they will almost certainly
  show as solid white or black. Alpha clip on that team material, or live with it (see
  *Pictures*); Chris to pick.
- Team GeoServer polygons come out fully opaque (`#AAAAAAFF`), because GeoServer's default
  style has no fill opacity. Faithful to the server, but they hide what is under them; a
  see-through cap (as `SEE_THROUGH` does for hatches) is an option.
- Meaning tags for downloaded layers (`Electricity`, `Production` ...). Today only the
  geometry tag is written, so every downloaded layer falls under the *Other* category.
- MSP's own colours for team GeoServer layers. The GeoServer draws them all in its default
  grey, blue and red; MSP's `North_Sea_basic_1.json` has the real colours and speakable names
  for 46 North Sea layers.

## Download from the headset

Say it on the headset: *"download the wind farms"*, or search first (*"search for wind
farms"*) and then *"download the first one"*. The language model answers with a download
step that names one layer a search in this conversation found; an id no search found is sent
back to it, to search first. There is no Download button. One sentence may also change the
map: *"hide bathymetry and download the wind farms"* hides Bathymetry and downloads.

The helper downloads that layer exactly as `python layers.py download` does, for the region
the headset sends (the `region` field of `POST /voice`, `minx,miny,maxx,maxy` in EPSG:3035;
left out, the Belgian coast box), counts it, and throws it away. Only one result comes back,
in `downloads`, and its `line` is the reply shown on the panel:

```
Wind Farms (North Sea, team GeoServer) downloads: 14 shapes, 14 objects. Putting downloaded layers on the map is coming soon.
Telecom Cables 2026 (North Sea, team GeoServer) downloads: 2 layers merged, 103 objects. Putting downloaded layers on the map is coming soon.
Bathymetry Raster (North Sea, team GeoServer) downloads: a picture of 1024×936. Putting downloaded layers on the map is coming soon.
Nothing from Wind Farms (Polygons) lies in this region.
```

The sea or theme and the server are in brackets because several layers share a title (4 seas
have a "Wind Farms"). "Layers merged" counts the members of a group that had objects in the
region: Telecom Cables 2026 has 4, of which 2 do here.

```json
"downloads": [{"ok": true, "source": "emodnet", "name": "windfarmspoly", "title": "Wind Farms (Polygons)",
               "kind": "shapes", "features": 48, "objects": 51,
               "line": "Wind Farms (Polygons) (Human activities, EMODnet) downloads: 48 shapes, 51 objects. Putting downloaded layers on the map is coming soon.",
               "took_ms": 230}]
```

A refusal is `"ok": false` with a sentence as the line, never an error of `/voice`: nothing in
the region, no such layer, no GeoServer login, a server error, the search service not
answering, a download over 75 seconds (stopped so the line reaches the headset before its own
120 s timeout; `layers.py` still has 5 minutes), or an unreadable `region` field. An unreadable
region refuses only the download; showing, hiding and searching in the same sentence still work.

The download's time is `timings_ms.download`, not part of `llm`. The helper writes the line into
the conversation's history, so the model can answer *"did that work?"*.

The downloaded layer itself is not kept: no file is written and nothing is cached. What the helper
does keep, in memory, per conversation id, for the length of a session, is the conversation's whole
history and the ids its searches found. Every sentence sends that history to the model; the headset
sends back only `{"id": ...}`.
Nothing goes to the headset or onto the map: no layer entry, no PNG, no shapes, only the
counts and the line. `POST /download` (the full entry, for `layers.py`) is unchanged.

| File | What |
| --- | --- |
| `interface/conversation.py` | `download_result` makes the result and its line, the only place it is made; `download_found` asks the search service and drops the layer |
| `interface/checks.py` | `parse_step` reads the download step, `valid_download` keeps only found ids, `parse_region` reads the field |
| `interface/voice-prompt.json` | Teaches the model the download step |
| `interface/test_voice_download.py`, `interface/test_checks.py` | Offline tests: `python -m pytest interface` |

## Group chat, private chat, Reset layers, Clear chat, and working on a layer's data

**The helper keeps no conversation**, the way a language model API keeps nothing between calls. Each
sentence carries the conversation's state (the form field `conversation`: history, found ids, undo
changes, a change waiting for a yes) and the answer gives the new `state`. Whoever owns the
conversation keeps it:

- **Private chat**: the headset keeps its state (`VoiceClient`). Questions only: search, measure and
  answer. A step that would do more ends with a fixed reply in `conversation.py`, whatever the model says.
- **Group chat**: the session host keeps its state and its turns (`VoiceGroupChannel`, a plain component
  in SessionScene). Before a group sentence the headset fetches the state from the host; after the answer
  it hands back the new state with the turn, and the host passes the turn to every headset, a late joiner
  included. If two people speak at once the host keeps the first and the second is sent again, as text,
  on top of it. The chat lasts as long as the session. The messages are Netcode named messages in 1 KB
  chunks, as `NetworkDataMessenger` sends a config. **The server exe must be built with this code**; with
  an older server the headset still answers, but says the turn was not shared.

| Call | What |
| --- | --- |
| `POST /voice` + `conversation` (the state), `mode` (`group`/`private`), `speaker` | One sentence; the answer holds the new `state` |
| `POST /map-reset {"state", "speaker"}` | Writes "Anna reset the map ..." into a group chat's state and drops its undo history; returns `{"response", "state"}` |

Two buttons on the headset, each pressed twice. **Reset layers** (group tab only) switches every layer on
or off as the session started (starting layers on, the rest off, `VoiceLayerCommands.ResetToSessionStart`)
for everyone and leaves the chat; where layers sit on the table is not reset (that is the team's stack
code). **Clear chat** empties the open chat and leaves the map; the group chat is cleared on the host for
everyone, and each panel shows "Cleared by ... at ..." at the top, in the host's clock.

Speaker names are the names typed in the main menu, or "Headset 2" by join order when none was typed.
Undo takes back the speaker's own latest change, and says whose it took back when the speaker had none.

**Data operations** (`search/dataprocess.py`), as plan steps that make a layer: `filter`, `select_inside`,
`select_outside`, `overlay`, `count_in`, `nearest`, `normalize`, `rescale`, `log`, `classify`, `heatmap`,
`peaks`, `top`; and as measures that only answer: `fields`, `stats`, `pairs`, and `describe` (the layer's written description from its server, its WMS/WMTS `Abstract`; nothing is downloaded, and search results carry `has_description`). Making a layer by voice is
coming soon: the plan is read and its layers looked up, but nothing is made (`try_plan.py` runs them, and writes the layer into a test zip with `--zip`). A classified, counted or heatmap layer gets one colour per class.

**The prompt** is `interface/voice-instructions.md` (the instructions, plain Markdown) plus
`interface/voice-prompt.json` (the turn line, the two chat lines, Whisper's words). Both are mounted,
so `docker restart auggis-interface` applies an edit. `interface/try_phrasings.py` sends about 60
ways of saying things to the running helper and counts which were understood.
