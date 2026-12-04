# Merge Notes: Voice into `DrawingToolUpdate`

Summary of what this branch adds on top of `DrawingToolUpdate` and every change touching Kevin's or Jens's files.

## What This Branch Adds

- **Voice UI & Netcode routing** (`Assets/MSP/Scripts/Voice/`, `Prefabs/Menus/VoiceMenu.prefab`, `SessionScene.unity`):
  - `VoiceGroupChannel` (`NetworkBehaviour` on `SessionScene`): routes all voice turns, health checks, map-reset notices, and chat clears from every headset through the session host via `[Rpc]`.
  - Host serializes group turns in a queue (prevents concurrent race/double-upload), keeps per-client private state, applies map commands once, and broadcasts finished turns.
  - Joined headsets need no voice service IP or port `8080` access. If the voice service is off, AugGIS works normally and the panel reports it unreachable.
- **Voice Docker stack** (`Voice/`): `interface` (`:8080`, BUas LLM + conversation state) and `search` (`:8090`, EMODnet + GeoServer search/download/measure/plan) alongside Whisper and Ollama embeddings. See `Voice/SETUP.md`.
- **Per-type recolouring** (`WorldManager`): host-authoritative colour updates persisted to SQLite and broadcast to all headsets.

## How Voice Uses the Layer API

```
Headset (VoiceClient)
  --[Rpc]--> Host (VoiceGroupChannel)
               --POST :8080/voice--> interface (audio, table[{id,name,shown,types,scene}], state, session_host)
                                       |-- GET  :50124/layers        -> GpkgLayerStore.ListLayerNames() (dedupe check)
                                       |-- GET  :50124/layers/{id}   -> Sqlite / Drawing / Placeable providers (measures)
                                       |-- POST :50124/layers        -> LayerUploadReceiver -> GpkgLayerStore
                                                                        -> GisHttpServer.StoredUploads
                                                                        -> WorldManager.Update -> AddLayerToSession
               <--reply + operations--
               applies visibility (LayerManager) / colour (WorldManager) once on host
  <--[Rpc]-- broadcasts VoiceLoggedTurn to all headsets
```

- **Uploads**: tagged `Downloaded` (filed under Other in `LayerMenu`, hidden by default). Mixed-geometry layers are split to one geometry kind per upload. Rasters are not uploaded yet.
- **Scene layers**: host includes negative-ID scene layers (`-1` Drawing, `-2` Placed tools, `-3` Drawing areas) and their type names (`WorldManager.GetSceneLayerTypes`) directly in `table`.
- **Main-thread safety**: `WorldManager` wraps scene providers in `MainThreadLayerProvider` so `GisHttpServer` thread-pool requests safely read Unity transforms/components on the main thread (5s timeout).

## Per-Type Colour Changes (`WorldManager`)

- `ChangeTypeColours`, `SetTypeColourFields` (exact undo), and `ResetTypeColours` run as server RPCs.
- Host writes to SQLite first (`GpkgLayerStore.ChangeTypeColoursAsync`, sharing the upload write lock) so late-joining clients get updated colours.
- Broadcasts via `TypeColourFieldsChangedRPC` (batched 20 types/message) and redraws via `ImportedConfigRoot.RedisplayLayer`. Pending changes for still-loading layers apply on `m_onLayerImported`.
- Can be moved into its own `NetworkBehaviour` beside `LayerManager` post-merge if preferred.

## Changes in Team Files

### Kevin's files
- `DrawingLayerPayloadProvider`: split into `-1` `Drawing` (`Line`, >=2 pts) and `-3` `Drawing areas` (`Polygon`, >=3 pts) instead of a single `Mixed` layer, matching single-geometry API expectations. **Check anything expecting all drawings under `-1` or `Mixed`.**
- `PlaceableLayerPayloadProvider`: fixed `new JArray(WorldToConfigPoint(...))` copy-constructor bug so points serialize as `[[x, y]]` instead of `[x, y]`; extracted `PLACEABLE_LAYER_NAME`.
- `Assets/MSP/Models/`: 6 `.obj.meta` files (`ring_01`, `push_pin`, `signet_ring_01`, `conical_arrow`, `dashed_torus`, `PrefaPrototype1Circle`) have no `.obj` files in the repo; kept untouched from `DrawingToolUpdate`.

### Jens's files
- `GisHttpDataSource` and `ClientLayerLoader`: **unchanged** from `DrawingToolUpdate`.
- `GisHttpServer`: added `GET /layers` (`HandleLayerList`) and `StoredUploads` queue drained by `WorldManager.Update`.
- `GpkgLayerStore` (`GpkgVectorLayerWriter.cs`): added `ListLayerNames()` (5s busy timeout) and colour write methods sharing the upload write lock.
- `GeoJsonLayerConverter`: supports per-feature `auggis_colour` -> `polygonColor`/`lineColor`/`pointColor` (via `LayerTypeColour`).
- `LayerManifestReader`: parses `JRaw` metadata when manifests are read locally on the host.
- `SqliteRuntimeBootstrap`: failed init no longer sets initialised flag so retries work.

### Other shared files
- `ImportedConfigRoot`: added `RedisplayLayer(layer)` / `m_onLayerRedisplayed`, and wrapped `StartNextRuntimeLayerAdd` / `OnRuntimeLayerLoaded` in `try/catch` so a bad runtime layer always invokes `onComplete` and never stalls the add queue.
- `ALayer` / `VectorLayer`: added `ClearDisplayMethods()`.
- `LayerManager`: restores visibility, height, and scale after a redraw.
- `SessionManager`: logs previously swallowed exception in catch block.
- `ToggleGameObjectsBasedOnSessionState`: compares against `m_targetSessionState.Type`.
- `LayerMenuEntry_PRFB.prefab`: `Ellipsis` overflow on long layer names.
- `SessionScene.unity`: added `VoiceMenu` and `VoiceGroupChannel` (with `NetworkObject`).

## Known Follow-Up
- Complex polygons from `simplify` / `symmetric difference` can still trigger `Poly2Mesh` triangulation `StackOverflowException` on the host; helper should sanitize polygons before upload.
