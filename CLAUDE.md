# Run8 Track Mapper Project

## Project Summary
Tools for visualizing Run8 Train Simulator track networks on geographical maps. Parses binary track database (.r8) and terrain tile (.tr4) files to extract track sections with coordinates, then overlays them on interactive HTML maps using real-world lat/lon coordinates.

## Core Components

### Multi-Region Web Application (Primary)
**Status:** Working well - recommended for new visualizations

A web-based visualization system that supports multiple regions with dynamic loading.

**Key Files:**
- `output_generator.py` - Main entry point, generates manifest.json and per-region JSON files
- `html_generator.py` - Generates index.html with Leaflet.js map
- `region_extractor.py` - Extracts track, signal, industry, AI location, and tile data
- `config_parser.py` - Parses multi-region INI configuration files

**Usage:**
```bash
python output_generator.py <config.ini>
```

**Output modes** — the **manual-alignment viewer is the only viewer**. (The former
`--minimal` geographic and `--tile-based` flat viewers were removed 2026-08-30: both
were subsets of the align viewer, which reproduces the undistorted contiguous grid when
its Base Map is set to None. The align viewer's tile-coordinate *extraction* stays — it
is what the viewer is built on.)

| Flag | Viewer |
|------|--------|
| *(none)* | **Manual-alignment viewer (default).** The contiguous tile-based track drawn over a real OSM / Satellite map (with an OpenRailwayMap overlay), draggable by eye to align a chosen area. Includes all overlays, search, the local-symbol filter, Area Label display, and Area Label authoring. |
| `--production` | **Deprecated no-op** (#56). The authoring UI is always built but inert; editing is gated at serve time by an edit password (`serve.py` / `host_map.py` `RUN8_EDIT_PASSWORD`) — no password = read-only. See **Password-gated remote editing (#56)**. |
| `--align` | Explicitly selects the default viewer; now a no-op kept for backward compatibility. |

> **Why manual alignment is the default:** the Run8 route is a *topological* model — section lengths are compressed/stretched and a few tiles carry genuine route-designer defects — so no automatic transform georeferences the whole network. The default viewer instead renders the internally-consistent (contiguous) tile grid on a real map and lets you slide it into place per area of interest. See `openrailways_goals.txt` for background.

#### World saves: plotting trains & rail vehicles
A Run8 world save (`.xml`, e.g. `small_world.xml`) can be plotted on the track:

```bash
python output_generator.py <config.ini> --world <world_save.xml>
```

`--world FILE` overrides an optional `[visualization] world_save = FILE` in the config
(resolved relative to the config dir). Each train lives under
`//trainList/TrainLoader/unitLoaderList/RailVehicleStateClass`; every vehicle reports two
*trucks* (paired child order = A, B) with `currentTrackSectionIndex`, `startNodeIndex`,
`distanceTravelledInMeters`, `currentRoutePrefix`, plus `unitNumber` / `destinationTag` /
`unitType`. Parsing is in **`world_parser.py`** (tolerant: missing values → 0/false/0.0).

**Placement** (`region_extractor.extract_trains` / `_SectionPlacer`): a truck is placed by
walking `distanceTravelledInMeters` **metres** along that section's already-extracted
`SectionData.paths` polyline, oriented by `startNodeIndex` (0 → from `polyline[0]`, else from
the far end) and clamped to the section length. Because both the Run8 distance and the
tile-world coords are in metres, no fraction/denominator is needed. Each **car is drawn as a
body polyline spanning its two trucks** (so it follows curves); a vehicle's ordering key is the
yard-direction-most (minimum) truck distance — geometry only (the YARDS logical-yard-track
`SEQ` layer in `world-import-rail-vehicle-ordering.md` is intentionally **not** reproduced, as
it needs the `.ind` survey this tool does not consume).

**Within-consist de-overlap** (`[trains] deoverlap`, default **on**; `extract_trains(...,
deoverlap=True)`). Raw per-truck placement draws cars that overlap or streak when a truck lands
on a broken section or the two trucks straddle a curve. Because a coupled consist is a *rigid*
string, `_layout_consist` instead lays each consist's cars **end to end along its section
chain**: cars in world-save (front→back) order — trusted as the physical coupling order — each
at its **full coupled footprint** (`RV_LENGTH`) so footprints abut like a real train and the laid
length matches the true track span (near-zero drift), with each body drawn **inset by one coupler
per end** so the couplers reappear as the visible inter-car gap. Each body is a **straight chord**
between its two end points on the chain (a rail car is rigid, so it must not bend), which keeps a
car spanning a switch/curve a straight rectangle instead of wrapping onto the diverging leg;
consecutive cars still abut because their chord endpoints share a chain point. The consist's
occupied sections are chained into one continuous polyline via endpoint adjacency
(`_build_consist_polyline`; for placement, `_concat_section_polyline` uses the straight chord
between a **switch** section's canonical endpoints — its detailed path bows ~1 m toward the
diverging lead, which would tilt a through-route car onto the diverging leg — and snaps a
non-switch detailed path's endpoints to its node positions so seams meet cleanly; the *map* still
draws every path), split into contiguous **runs** at any
degenerate/missing/non-adjacent joint (`_split_runs`) so a single bad section can't stretch the
whole train; each run is anchored at the **median** of its cars' true positions (midpoint anchor).
Cars on an unusable section fall back to per-truck placement
(`_fallback_body`). This still trusts XML order *within* one consist only — no cross-cut / logical
yard-track ordering (that needs the `.ind` survey; see `rv_cross_section_ordering_plan.md`).

> **Depends on an honest *placement* polyline.** A section's `paths` may hold the same span
> multiple times (coarse forward + coarse mirror + detailed) and/or distinct switch legs. The
> **map draws all of them** (so turnouts render every leg), but *placement* needs one
> non-repeating route. `_concat_section_polyline` (used only by `_SectionPlacer`, never the map)
> now takes the **most-detailed path as the base and stitches on only paths that *continue* it
> end-to-start**, skipping duplicates, reverses (same endpoints) and branches (a switch's other
> leg). Previously it concatenated *every* path into an out-and-back / zigzag polyline of up to
> ~5× the real length (a *degenerate* start==end polyline when the mirror halves cancel — section
> 2283), which mis-placed trucks and injected a spurious ~1.3–1.5× "stretch" that made the rigid
> layout drift. Fixing this at the placement layer (not by dropping paths, which would erase
> turnout legs from the map) is what lets the footprint-abutting layout stay on the true track.

**Cross-region cars.** Run8 section indices are **per-region and collide** (Barstow's 446 ≠
Needles' 446), and `currentTrackSectionIndex` is paired with `currentRoutePrefix`. So the placer
is keyed by **`(route_prefix, section_index)`** and each truck is resolved by its *own*
`truck.route_prefix` — a car whose two trucks are in different regions (e.g. straddling the
Barstow/Needles seam) draws correctly across the boundary (all regions share one tile-world
coordinate space). Placement therefore runs **once over all regions**: `build_section_placer`
builds the combined placer from every region's `(prefix, sections)`, and `extract_trains(trains,
placer, rv_lengths)` returns `{route_prefix: [TrainData]}` — each car assigned to the region of
its **truck-A** prefix (so a train spanning regions is split into per-region `TrainData`; the
car bodies span the seam, but a train's spine is still drawn per region). `output_generator`
extracts all regions first, then places trains and attaches `RegionData.trains`; `extract_region`
no longer places trains. Emitted to the region JSON as `trains` (`train_to_dict` /
`rail_vehicle_to_dict`).

**True vehicle length** (optional): with `[visualization] railvehicle_db = db_railvehicles.db`
(a SQLite DB — `loco_data` / `car_data` tables keyed by `R8_FILENAME`, column `RV_LENGTH` in feet),
the body is grown from the truck-to-truck span toward the real vehicle length. `RV_LENGTH` is the
*coupled footprint* (over pulling faces) — drawing it whole makes coupled cars **abut with no
visible gap**, so we draw the car body slightly shorter: `body = RV_LENGTH - coupler_gap_m`, i.e.
inset by half of a **fixed** `[trains] coupler_gap_m` (default **1 m**) at each end, so adjacent
coupled cars keep a small realistic gap. (The DB's `COUPLER_OFFSET` column is **not** used — per
the DB's designer it is the truck-to-truck distance between coupled RVs, not a coupler length;
using it made bodies ~23% short. See the `coupler-offset-too-large` memory.) `RV_LENGTH` still
drives the placement slots and the reported length total, so `coupler_gap_m` only changes the
visible gap. Loaded by **`rv_length_db.load_rv_lengths()`** and passed to
`extract_trains(..., rv_lengths=..., coupler_gap_m=...)`. Only meaningful in the metre-based
(tile/align) coord mode; without the DB the body stays the truck-to-truck span.

**Viewer:** a **Trains** overlay (each car a body polyline; length is the true car length when
`railvehicle_db` is set, otherwise the truck-to-truck span) with per-vehicle popups (train id / unit / type / destination) and
a monospace tooltip (`Train : <id>` / `RV num : <unit>` / `RV tag : <destination>` /
`RV typ : <car_type>`, then a divider and whole-consist totals: `Cars` / `Length` (ft) /
`Trail` = trailing tons (cars only) / `Total` = total consist weight incl. locomotives),
and the popup shows the DB car type plus the same consist totals. The totals describe the
**entire** world-save train, so hovering any car (or a region-straddling train's far half)
reports the full length/tonnage; they need `railvehicle_db` for length + tare weight and the
save's per-vehicle `loadWeightUSTons` for lading (gross = tare + load). Body colours are
config-driven. A
**locomotive** is coloured by its **owning railroad** from `[loco_company_colors]` (keyed by the loco
DB's `INITIAL` reporting mark, e.g. `BNSF`, `ATSF`, `SP`, `UP`, `CSXT`, `R8W`; keys case-insensitive),
falling back to `[colors] train_loco` when a mark has no entry (or the loco isn't in the DB). Every
other car is coloured by **car type** from `[car_type_colors]` (keyed by the DB's
`INDUSTRY_CONFIG_CAR_TYPE`, e.g. `Tank_Car`, `Covered_Hopper`, `Box_Car`; keys case-insensitive), falling
back to `[colors] train` when a type has no entry. Both maps are parsed to
`VisualizationConfig.car_type_colors` / `loco_company_colors`, emitted as `manifest.car_type_colors` /
`manifest.loco_company_colors`, and applied by `rvBodyColor` in `renderTrains`
(`isLoco ? locoCompanyColor(v.company) || trainLoco : carTypeColor(v.car_type) || train`). `car_type`
and `company` per vehicle come from `rv_length_db` (`RvInfo.car_type` — locos are `Locomotive`;
`RvInfo.company` — loco `INITIAL`, cars `""`) via `extract_trains`, emitted on each RV in the region JSON.
A **locomotive is drawn as one arrow polygon** (a body rectangle with a pointed nose at its
front end; `locoArrowLatLngs` / `_locoArrow` in `generate_javascript`) instead of a car's plain
body line, so the powered unit and its facing read at a glance. The nose points at the loco's
front (`v.front0`, viewer-flippable via `LOCO_FACING_FLIP`). The polygon is built in pixel space
so its width matches the car bodies (`rvBodyWeightPx`) and is rebuilt on zoom by
`updateTrainWidths`, while its length stays geographic. This replaced the earlier pill body +
white facing triangle. (The zoomed-out collapsed-train view keeps its own lead-loco arrow.)
Cars stay blunt body lines; all vehicles share one line weight.
Each **train** (cars sharing a `train_id`) also gets a **thin connecting spine** through its cars, so a
consist reads as one unit (`drawTrainOutline` in `generate_javascript`: cars are chained by
nearest-neighbour so the spine follows the train even across sections / mis-ordered XML; the spine runs
end tip -> each car centre -> other end tip; colour `[colors] train_outline`, default black).
Line widths come from an optional `[trains]` section, injected as `window.TRAIN_STYLE`
(`{{car, spine, carM}}`) and read by `renderTrains` / `drawTrainOutline`:
- `spine_width` (default 1.5) — connecting-line width in **px** (zoom-invariant).
- `car_width` (default 7) — RV body **min** width in px (the floor at low zoom).
- `car_width_m` (default 3.5) — real RV width in **metres**; the body widens with zoom to this
  (`rvBodyWeightPx()` = `car_width_m / metres-per-pixel`, floored at `car_width`, capped 64 px,
  re-applied on `zoomend` via `updateTrainWidths`). Because it scales with zoom like the map and
  the raster rail do, the RV stays wider than the (fixed-5px vector, zoom-scaling raster) track at
  every zoom. `car_width_m = 0` reverts to a plain fixed `car_width` px. Config-side floats strip
  inline `;`/`#` comments (default ConfigParser keeps them, which would break `float()`).
At close zoom each RV also shows its **destination tag centered on the car** (`trainDestLabelIcon`
divIcons in a per-region `layers.trainLabels` group; `updateTrainLabelVisibility()` adds/removes the
group on `zoomend` and when the Trains overlay toggles — labels show only when Trains is on and the
scale bar reads `[trains] label_scale_m` metres or tighter, default 30). The threshold is compared
against `_scaleBarMeters()`, which mirrors Leaflet `L.control.scale`'s 1/2/3/5x10^n rounding (so it
matches the on-screen bar exactly — note the **3** step: `< 0.5` m/px lands on the 30 m bar, not 20).
A **Train / Rail
Vehicle** search type matches **trainID**, **destinationTag**, or **unitNumber** (a hit
enables the overlay and pans to the vehicle). Wired in the shared base
(`generate_javascript`: `renderTrains`, overlay entry, search) which the align viewer reuses,
plus `transformData` in `ALIGN_JS`.

An **Area Label** search type (`performSearch`/`goToResult` in the shared base) matches an
area label's **text** or **id** against `MapApp.areaMarkers` (align-viewer only). A hit makes
the Area Labels overlay + the label's category visible, pans to the marker, and briefly
flashes it (`flashAreaMarker`, a CSS `filter` glow - never `transform`, which Leaflet owns for
positioning/rotation). Guarded with `typeof` checks so the base build degrades gracefully.

##### Switch positions (world save `<switches>`)
The save's `<switches>` section has one `SavedSwitchState` per switch (`RoutePrefix`,
`SwitchIndex`, `IsThrownReverse`, `IsUnlockedCTCSwitch`). A **Switch positions** overlay (on by
default) dims the leg each switch is **not** lined for, so the set route reads at a glance.
- **Index mapping:** `SwitchIndex` is the section's position among the region's switch sections
  (any `is_switch_node`) in **TrackDatabase.r8 file order** - not ordered by `section.index`
  (that ordering agrees only at chance level). Verified against trucks sitting on switches in
  three saves (99%+ agreement). Counts match the save exactly in all 11 SoCal regions.
- **Legs:** a switch section's 4 nodes pair up as (0,1) and (2,3), one leg each; the pair holding
  the `is_reverse_path` node is the reverse leg. Which node carries the switch / reverse flag
  varies, and `next_section[k]` is not reliably node k's neighbour (often only 3 entries), so the
  pairing is the rule. On a switch a truck's `startNodeIndex` is 0-3 and `// 2` is its leg.
- **Data:** `extract_sections` sets `SectionData.switch_index` and `path_legs` (parallel to
  `paths`, 0 normal / 1 reverse), emitted as `switch_index` / `legs`.
  `world_parser.parse_switch_states` -> `{prefix: [reversed SwitchIndex]}` (every region in the
  save gets an entry; missing = unknown). Baked into region JSON as `switches_reverse`; live via
  `serve.py` `/api/trains` -> `switches: {regionId: [...]}`.
- **Viewer:** each switch path gets `_leg` / `_switchIndex`; all track opacity goes through
  `trackLineOpacity` (`_trackOpacityFor`) so the Track Opacity slider and the dimming compose
  (`SWITCH_UNLINED_OPACITY` = 0.2 of the track opacity). `MapApp.switchReverse` (regionId -> Set)
  is seeded from the baked data and replaced by each live poll; `refreshSwitchLegs` re-applies.
  No known state for a region = both legs drawn. Only the switch section's own leg is dimmed
  (~20-40 m), so it reads when zoomed in; the track beyond the switch is unchanged.
- **#109 (stand-type flag colours) is deferred:** `switch_stand_type` is 0-4 on switch sections
  (all CTC switches are 0); Run8's executable names New Century red/green and yellow/green and
  Star SP-yellow / SP-red / red/green targets, but which number is which must be confirmed in the
  sim before colouring by it.

##### Live world-save watching (`serve.py --world`)
```bash
python serve.py <config.ini> --world <world_save.xml> [--no-authoring]
```
`serve.py` watches the world save's mtime and re-places vehicles when it changes,
reconstructing section polylines from the already-generated region JSON (no track-DB
reload). New endpoint `GET /api/trains` → `{version, trains:{regionId:[...]}}` (`version`
is the file mtime; results are cached until it changes). The align viewer probes
`/api/ping` (now also reports `world`) and, when a watched save is present, **polls
`/api/trains` every 5 s by default** and re-renders the Trains layer, so editing/re-saving the world
in Run8 moves the vehicles on the map with no reload. Static output (served without
`serve.py`) still shows the trains baked into the region JSON, just without live refresh.
The interval is configurable with `RUN8_TRAIN_POLL_MS` / `--train-poll-ms` (1000-60000 ms).
Polling is completion-driven with a per-tab in-flight guard, and the server shares one
placed, serialized, gzip-compressed response across all viewers for each interval.
Committing a manual alignment (`rerenderAlign`) rebuilds every region from the raw cache, which only
has the *baked* trains, so after the reload the poll is re-run (`pollTrainsOnce`, with the version guard
reset) to restore the live positions - otherwise live-only trains would vanish on align.

**Output Structure:**
```
output/<name>/
├── index.html          # Interactive map viewer (see Output modes above)
├── manifest.json       # Region metadata, area labels, alignment seed + tile params
└── data/
    └── <region_id>.json  # Per-region track, signal, industry, AI, and tile data
```

#### Multi-Region Configuration File
```ini
[visualization]
name = Southern California
tile_corrections = tile_corrections.csv
# Region directory: the industry database (Config.ind) and TerrainTiles are derived from it.
region_dir = C:\Run8Studios\...\Regions\SouthernCA
# Optional: base directory that holds the per-region route (DLC) folders. When set, a
# [region.*] directory given as a bare folder name is resolved against it. If omitted it
# is derived from region_dir (its V3Routes ancestor; standard layout is
# .../V3Routes/Regions/<Region>), so bare route-folder names work with no extra config.
# routes_dir = C:\Run8Studios\...\V3Routes
# Optional: explicit path to the industry database (Config.ind), resolved relative to this
# config's dir. Overrides the derived region_dir/Config.ind (terrain tiles still use region_dir).
# industry_file = Config_socal.ind
# Optional: initial map center as lat,lon
initial_center = 34.9,-118.0
# Optional: initial opacity slider values (percent 0-100 or 0-1 fraction; defaults map 20, track 80)
initial_map_opacity = 20
initial_track_opacity = 80

[region.mojave]
display_name = Mojave Subdivision
route_prefix = 100
# directory may be a bare route-folder name (resolved under routes_dir / the derived
# V3Routes base) or a full path (back-compat). Both forms are accepted.
directory = BNSF_MojaveSub
enabled_by_default = true
# Optional: per-region track color (overrides global default)
track_color = #0066cc

[region.barstow]
display_name = Barstow Subdivision
route_prefix = 200
directory = BNSF_BarstowSub
enabled_by_default = false
track_color = #2266ff

[colors]
# All colors are optional - defaults shown
track = #0066cc
track_selected = #ff0000
switch = #800080          # hand-throw switches/turnouts
switch_ctc = #c000c0      # CTC (dispatcher-controlled) switches
industry_track = #00aa00
signal_absolute = #FF6B35
signal_intermediate = #FFD700
signal_border_single = #000000
signal_border_stacked = #87CEEB
train = #8B0000            # rail-vehicle (car) body from a world save
train_loco = #B22222      # locomotive body
train_outline = #000000   # thin spine joining a train's cars

[output]
output_dir = ./output/socal/
```

#### Other optional config sections
Beyond the sections above (and the `[trains]` line widths / `[signals]` / `[grade]` /
`[label_types]` / `[color_presets]` / `[car_type_colors]` / `[loco_company_colors]` sections
documented in their own feature sections), a few smaller ones exist. All keys are optional;
defaults shown.

**`[track]`** — track line width, scaled with zoom (`VisualizationConfig.track_*`, injected as
`window.TRACK_STYLE`):
- `width` (5) — full line width in **px** at/above `full_zoom`.
- `min_width` (1.5) — floor width in px when zoomed far out.
- `full_zoom` (14) — zoom at/above which the line is full width; below it the width halves per
  zoom level down to `min_width`. `0` = fixed `width` (no zoom scaling).

**`[tile_grid]`** (formerly `[tile_based_plot]`, still accepted as an alias) — the tile →
world-metre coordinate frame the align viewer draws and aligns on. It is **not** leftover from
the removed tile-based *viewer*; it's the coordinate system the align viewer is built on
(`TileBasedConfig`, emitted as `manifest.tile_params`):
- `home_tile` (`tile_x,tile_z`, default `0,0`) — the reference tile taken as the world origin;
  every track/label/tile position is measured as an offset from it.
- `tile_width` / `tile_height` (842.3 / 1023.2) — tile size in **metres**, used to convert Run8
  tile-local coordinates into the contiguous world grid.

**`[trains]`** — in addition to the line-width keys above, the zoomed-out level-of-detail knobs
(all read into `window.TRAIN_STYLE`; `moving_hysteresis` is used by `serve.py` live watching only):
- `label_size` (14) — destination-tag text size in px.
- `coupler_gap_m` (1) — fixed gap (m) drawn between coupled cars.
- `deoverlap` (true) — lay each consist's cars end-to-end so coupled cars don't overlap
  (`false` = raw per-truck placement).
- `lod_scale_m` (300) — at/above this scale-bar reading (m), long trains collapse to a single line.
- `lod_min_cars` (3) — while collapsed, **loose cuts** (no locomotive) with this many vehicles or
  fewer are hidden to de-clutter. A train with a locomotive (incl. a lone light engine, drawn as a
  short line + facing arrow) and a highlighted player train are always drawn (#111).
- `lod_color` (`#5f6368`) — colour of a collapsed (zoomed-out) train line.
- `moving_hysteresis` (2) — keep a train flagged "moving" this many stationary save-cycles after
  its last real movement, so brief holds don't drop it from **Show only moving**. `0` = strict
  per-cycle. It does **not** apply to the player highlight (below).

**Player-train highlight (#112).** The world save has no crew/speed field, and `TrainWasAI` is
false for ~95% of trains (every parked cut and tied-down consist), so it can only rule AI trains
*out*. The **Highlight player trains** filter (`_isPlayerTrain` in `generate_javascript`) is
therefore `was_ai === false && has_loco && moved`: `moved` = the train moved in the **latest**
save interval (strict, no hold — the highlight drops at the first save after the train stops),
and `has_loco` = the *whole* world-save train contains a locomotive (so a cut of cars a player
just set out isn't highlighted, and a region-straddling train's loco-less half still is). Both
are set per train by `serve.py` `trains_payload` next to the held `moving` flag; they're
live-only, so static output never highlights. Accepted cost of no hold: a player train stopped
for a full save interval loses the highlight until it moves again.

**Per-region `[region.*] terrain_tile_dir`** — optional override of that region's terrain-tile
(`.tr4`) directory; when omitted the tiles come from `[visualization] region_dir`'s `TerrainTiles`.

#### Area/Place Labels
Optional `[area.*]` sections add always-on text labels (yards, towns, junctions,
control points) at a tile + Run8 local coordinate. They may live inline in the config
or in external file(s) referenced by `[visualization] areas_file = a.ini, b.ini`
(comma-separated, resolved relative to the config dir); inline and external labels are
merged and duplicate ids are rejected. Same syntax either way:
```ini
[area.barstow_yard]
label = Barstow Yard
tile = 209,-10           ; tile_x,tile_z
local = 421.5,-500.2     ; Run8 local_x,local_z within that tile
color = bnsf             ; optional; a [color_presets] name or hex; defaults to the type's color, then [colors] area_label
font_size = 16           ; optional (size at <=50 m scale; default 22)
box = true               ; optional, background box behind the text (default: no box)
rotation = -30           ; optional, rotate text in degrees clockwise (align to track/yard)
type = yard              ; optional category: a [label_types] id (undefined -> white)
end_tile = 210,-10       ; optional (#95) end-point tile for a repeated label
end_local = 130.0,-505.2 ; optional (#95) end-point local; with repeat>1 the label is
repeat = 6               ; drawn as N copies evenly along (tile,local)->(end_tile,end_local)
```
Labels scale with the map: full `font_size` at the 50 m scale-bar level, shrinking to
a small floor by ~15 km (tunable in `updateAreaLabelSizes` in html_generator.py).
Labels are emitted into `manifest.json` (`areas`) and rendered as a toggleable
"Area Labels" overlay in the manual-alignment viewer.

**Repeated labels (`repeat` + `end_tile`/`end_local`, #95).** For a long yard track it
helps to repeat the same name a few times along the track. A single `[area.*]` entity gains
an **end point** (`end_tile`/`end_local`) and a **repeat** count; the viewer draws `repeat`
copies distributed **evenly, anchored on both ends** (t = i/(N-1)) from the start point
`(tile, local)` to the end point, all sharing the line's bearing (rotation is baked as the
screen bearing at author/edit time, kept upright). `repeat <= 1`, or a missing end point, is
an ordinary single label at `(tile, local)` — unchanged from before. It's ONE entity, so
moving/editing/deleting acts on the whole set (no config clutter). Parsed in
`config_parser` (`AreaLabel.end_tile`/`end_local`/`repeat`), emitted by
`output_generator.area_to_dict` / `area_store._area_to_dict` and written by
`area_store.format_area_block` only when it's a real repeat. The viewer renders the copies
in `addAreaMarker` (`isRepeatArea` / `areaCopyWorlds`); each copy is clickable-to-edit but
**not** individually draggable (the single-label drag + wheel-rotate is unchanged).

The label editor is a **docked side panel** (`#area-editor-panel`, `ensureAreaEditorPanel` /
`openAreaEditor` / `closeAreaEditor`), not a popup over the label, so the label and its line
stay visible while editing; it opens on the left, eases the label into the clear area beside
it (`_panLabelIntoView`) when the panel would cover it, and closes via its **×** button, **Esc**,
selecting another label, or Save. A **Copies** field turns a label into a repeat, and while it
is >1 a draggable **start→end line** is shown (`attachAreaLineEditor`: green start + red end
handles + dashed line) so the alignment line is visible and adjustable. The copies **re-render
live** as the handles are dragged or Copies changes — a client-side preview (`applyPreview` via
`replaceAreaMarker`, no server write, throttled by `schedulePreview`); Save persists, and
dismissing without saving restores the saved render. When turning a saved *single* label into a
repeat, the synthesized default end (`defaultEnd`) is offset **along the label's saved rotation**
so the orientation carries over. `serve.py` accepts the `repeat`/`end_*` fields (POST/PUT via
`_clean_common_fields`). Note: `_AREA_KEY_RE` in `area_store` must list
`end_tile|end_local|repeat` so block splicing covers them (else update/delete leave duplicate
keys behind).

**Categories (`type`) — config-defined.** Categories come from the config's
`[label_types]` section (`id = Display Name, #color[, max_scale_m[, min_scale_m]]`, ordered),
parsed into `VisualizationConfig.label_types` (a list of `LabelType`) and emitted to
`manifest.label_types` (`[{id,name,color,max_scale_m,min_scale_m}]`). A label's `type` is a category id; a type
**not** present in `[label_types]` (or a missing type) renders in `UNDEFINED_TYPE_COLOR`
(white) and groups under the viewer's `AREA_UNDEFINED` (`__other__`) bucket. There is no
hardcoded category list — `AREA_TYPES`/`AREA_TYPE_LABELS` were removed; the viewer builds
everything from `manifest.label_types` (`labelTypes`/`labelTypeColor`/`areaTypeOf` in
`ALIGN_JS`).

**Per-type zoom gates (`max_scale_m` #58, `min_scale_m` #106).** The optional trailing
number(s) on a `[label_types]` entry are **zoom gates in scale-bar metres**, in the form
`Display Name, #color[, max_scale_m[, min_scale_m]]`:
- **`max_scale_m`** (#58) — labels render only when the scale bar is **≤ `max_scale_m`**
  (i.e. zoomed in that far); `0`/absent = no upper gate. Lets a dense category — e.g.
  individual yard-track labels (`track = Track, #6fbf4a, 20`) — appear only when zoomed in.
- **`min_scale_m`** (#106) — the **inverse**: labels render only when the scale bar is
  **> `min_scale_m`** (strictly; i.e. zoomed out past it); `0`/absent = no lower gate.
  Setting a type's `min_scale_m` equal to another type's `max_scale_m` makes them **hand
  off with no overlap** — the shipped SoCal config uses `yard = Yard, #ffd11a, 0, 20`
  against `track = …, 20`, so **≤20 m shows the per-track labels and hides Yard labels,
  >20 m shows Yard labels** (#106; the second idea there — varying the repeat count by
  zoom — was intentionally left out as redundant with this gate).

The parse peels up to two trailing fields and only when each parses as a number, so a
`Display Name, #color` with no gate (and even a display name containing commas) is
unchanged; a single trailing number is still `max_scale_m` (back-compat). In the viewer
each type's per-category layer group is added to the master overlay only when **(its Filter
checkbox is on) AND (both zoom gates pass)** — `areaTypeMaxScaleM` / `areaTypeMinScaleM` /
`zoomOkForAreaType` / `applyAreaTypeLayer` / `updateAreaTypeZoomVisibility` in `ALIGN_JS`,
re-evaluated on `zoomend` from `updateAreaLabelSizes` (against the same `_scaleBarMeters()`
the train tags use). The Filter popover marks a gated type `(zoom-in)` (max) or
`(zoom-out)` (min), and an **Area Label search** hit on a max-gated label zooms in enough
to clear its gate (`zoomToRevealAreaType`) before flashing it, so it is never left invisible. The gate is per **type** (config), not per label — authoring a
label needs no new field. In the **align viewer** the "Area Labels" overlay is a master checkbox with a
**Filter** button beside it; the button opens a popover (`toggleAreaFilterPopover`) of
per-category checkboxes (colour-swatched, with All / None), **plus an auto "Other" row**
shown only when some loaded label is undefined (`hasUndefinedLabels`). The add/edit popup (and the
no-backend INI popup) `Type` selector lists the defined categories + an "Other" (undefined)
option. New labels default to **`cp`** if defined, else the first category (`newLabelType`).
Type validation was dropped everywhere (any string is accepted).

**Config-owned color palette (no colors baked into code).** Both palettes come from the
config, not from hardcoded defaults:
- *Per-category colors* — defined inline in `[label_types]` (the `#color` after each
  display name); emitted via `manifest.label_types`. An undefined category → white.
- *Named presets* — the `[color_presets]` section (`name = hex`). `DEFAULT_COLOR_PRESETS`
  is now **empty** (no built-in `bnsf`/`up`; the shipped configs define them), exposed as
  `VisualizationConfig.color_presets` and emitted to `manifest.color_presets`. A label
  `color` may be a preset **name** or raw hex. **The name is stored, not the hex** — kept raw in
the INI / `AreaLabel.color` / REST payload and **resolved to hex at render time** by the
viewer (`resolveColor` in `ALIGN_JS`), so recoloring a preset updates every label that uses it. In the
align editor the Color control is a dropdown — **Default** (the category color), the
named presets, or **Custom** (a native RGB `<input type="color">`) — with a live swatch;
Default stores no color, a preset stores its name, Custom stores hex. `config_parser.resolve_color()`
is the Python-side resolver (used for tests / any server-side rendering).

Authoring (capturing new labels), in the manual-alignment viewer:
- Toggle the **"Add Label"** button (hidden entirely under `--production`), then
  **click** to place. (Aligning is no longer a mode — it is **Alt + drag**, #100 —
  so the two are independent; Alt+drag still aligns even while Add Label is on.)
- Shortcut (#95): in edit mode, **Ctrl+Shift+click** the map (or a track) drops a new
  label there without toggling Add Label — it starts the same two-click capture. Handled
  before the Shift/Ctrl section select/info branches; a pending capture finalizes on the
  next click even when it lands on a track. During placement `doubleClickZoom` is
  suspended so a quick, close second click isn't swallowed as a zoom.

Then **click a second point along a track** to set the text angle (or press **Esc**
to leave it horizontal). Positions are converted to world meters via
`convert_run8_to_tile_coords()` (region_extractor.py); the capture tool inverts that
transform (the align viewer additionally inverts its manual-alignment transform to
recover world coords), and the angle is the screen bearing of the two clicks folded
to [-90, 90] so text stays upright.

##### Live authoring server (`serve.py`) — recommended for the align viewer
Instead of hosting the output with `python -m http.server` (a static file server
that can only hand out files), run the bundled **`serve.py`**, a stdlib-only server
(no Flask/extra dependency) that serves the same output **and** accepts label edits:

```bash
python serve.py <config.ini> [--port 8000] [--host 127.0.0.1] [--areas-file FILE] [--edit-password PW] [--no-authoring]
```
Editing is off unless an edit password is set (`--edit-password` / `RUN8_EDIT_PASSWORD`) —
see **Password-gated remote editing (#56)** below.

With it running, the manual-alignment viewer's authoring popups gain a **Save**
button (new labels) and, on **click of any existing label**, an **edit popup**
(text / color / font / rotation / box) with a **Delete** button — full add/edit/delete
with no copy-paste and no regenerate. Existing labels can also be repositioned/rotated
directly on the map: **drag** a label to move it, and **hold the mouse button on** a
label while **scrolling the wheel** to rotate it (hold **Shift** for 1&deg; fine steps).
Rotation only occurs while the button is held (the wheel is captured so the map does not
zoom), and both gestures persist their change. Each change is written straight into the
**writable areas file** (the first entry of `[visualization] areas_file`, or
`--areas-file`), and the served `manifest.json` is kept in sync so a fresh reload
matches. The INI file stays the source of truth, so a later `output_generator.py`
run reproduces everything.

- **Detection is automatic:** the viewer probes `GET /api/ping`; if there's no
  backend (opened as a static file, or served by plain `http.server`) it silently
  falls back to the old **Generate INI → copy/paste** popup for new labels, and
  existing labels are non-interactive. When a backend *is* present, whether editing
  is offered depends on `edit_mode` (see the #56 section below), not on a build flag.
- **File safety:** writes are atomic (temp + replace) and back up the previous
  contents to `<areas_file>.bak` before each change; only the exact `[area.<id>]`
  block a mutation targets is rewritten, so comments/order elsewhere are preserved.
  Editing/deleting is only allowed for labels that live in the writable areas file
  (labels defined inline in the config or in another areas file return a clear error).
- **Code:** `serve.py` (HTTP + REST API: `GET/POST /api/areas`, `PUT/DELETE
  /api/areas/<id>`, `GET /api/ping`), `area_store.py` (formats/splices `[area.*]`
  blocks with atomic write + backup), and `config_parser.collect_areas()` /
  `parse_areas_file()` / `resolve_areas_files()` (merge/read the label set). Viewer
  wiring lives in `ALIGN_JS` in `html_generator.py` (`detectBackend`, `apiArea`,
  `openAreaEditor`, `addAreaMarker`/`replaceAreaMarker`/`removeAreaMarker`).

Without the server, the flow is still: popup **Generate INI** → paste the `[area.*]`
block into the areas file → re-run `output_generator.py`.

##### Password-gated remote editing (#56)
Editing is gated by a **shared password** so a self-hosted, internet-exposed map can be
public read-only while trusted staff edit labels. **The presence of an edit password is the
switch** — there is no `--production` any more (it is a deprecated no-op); with no password
the whole map is read-only, and the authoring UI is always compiled into the HTML but inert.

- **Enabling.** `serve.py` / `host_map.py` read `RUN8_EDIT_PASSWORD` (preferred, keeps the
  secret out of argv) or `--edit-password`; `authoring = bool(edit_password)` (a
  `--no-authoring` flag still forces read-only). Reuses the existing bearer-token pattern that
  already gates `POST /api/world` (`--upload-token`).
- **Unlock — challenge-response, the raw password never crosses the wire.** `GET /api/unlock`
  → a one-time nonce; `POST /api/unlock {nonce, HMAC(password,nonce)}` → a short-lived
  in-memory session token (`hmac.compare_digest`, sliding TTL). Per-IP brute-force lockout on
  failed attempts. The viewer computes the HMAC with a **bundled pure-JS HMAC-SHA256** because
  `crypto.subtle` needs a secure context, which plain-HTTP non-localhost hosts lack.
- **Enforcement.** The session token (`Authorization: Bearer`) is required on
  `POST/PUT/DELETE /api/areas`, checked server-side. `GET /api/ping` reports `edit_mode`
  (`disabled` | `locked`) and an `areas_version` (bumped on every write).
- **Viewer flow.** Starts locked; typing the word **`edit`** (a *hidden* reveal — no visible
  button, obscurity not security) opens an inline password popup; a successful unlock stores
  the token, reveals the **Add Label** + **Leave editing** buttons, turns the Area Labels
  overlay on, and makes markers editable. A 401 re-locks. A new label defaults to the
  last-used type (`MapApp.lastLabelType`). Code in `ALIGN_JS`: `doUnlock` / `hmacSha256Hex`
  (+ `_sha256`) / `relockEditing` / the `edit`-hotword `keydown` listener; `apiArea` attaches
  the Bearer token.
- **Multi-editor live refresh.** The viewer polls `/api/ping` every ~5 s and, when
  `areas_version` changes (skipped mid-placement), refetches `/api/areas` and rebuilds the
  labels — so all viewers, even read-only ones, see others' add/edit/delete within seconds.
  `area_store` writes are already serialized under one lock and block-scoped, so concurrent
  edits to *different* labels are safe; there is **no** per-label conflict guard (same-label =
  last-write-wins, `.bak`-recoverable, judged rare enough).
- **Input hardening (`area_store`).** The write path is internet-reachable, so
  `format_area_block` validates the `[area.<id>]` id charset, caps label/field lengths, and
  rejects newlines in free-text values so a crafted label can't inject a section/key (serve.py
  also slugifies a client-supplied id).
- **Self-host bundle.** `host_map.py` (`Run8MapHost.exe`) honours the same
  `RUN8_EDIT_PASSWORD`; with none it stays read-only, and it warns at startup when editing is
  enabled on a public (`0.0.0.0`) bind over plain HTTP.
- **Bundle is local-only by default (#108).** `packaging/Start Map.bat` passes
  `--host %HOST%` from `settings.bat`; the shipped template sets `HOST=127.0.0.1`, so a
  single-player owner just views their route at `http://localhost:8000/` (no LAN exposure, no
  firewall prompt) and sharing is the opt-in (`HOST=0.0.0.0`; tunnel users stay on
  `127.0.0.1`). An **older `settings.bat` with no `HOST` line falls back to `0.0.0.0`** in
  `Start Map.bat`, so an already-public map isn't taken offline by an update. `WORLD_SAVE` is
  optional there (blank = no `--world`, track map only). `host_map.py`'s own `--host` default
  is unchanged (`0.0.0.0`); on a loopback bind its banner prints a `Sharing : off` line.
- **Updates rebuild the map once.** The viewer page, region JSON and manifest are all generated,
  so an updated bundle serving an existing output would keep the old build. `host_map.py`
  stamps `output/<name>/.bundle_version` (`BUILD_STAMP_NAME`, a sidecar rather than a manifest
  field because `serve.py` rewrites `manifest.json` on label edits) after a successful
  generation, and regenerates fully on startup when the stamp differs from `__version__` or is
  missing. Labels survive (the areas file is the source of truth); `--no-generate` still skips.
- **Exposure.** The password is never sent (challenge-response), but the session **token**
  travels in cleartext over plain HTTP, so an unlocked edit session can be hijacked — hence the
  operator docs steer editing hosts to a **TLS tunnel** — **Tailscale Funnel** (primary), or **Caddy** for domain owners —
  in `packaging/README-operator.txt`; `serve.py` / `host_map.py` print a startup warning on a
  non-localhost plain-HTTP bind. Deploying an edit password to the droplet (already behind
  Caddy) is a **Path B** change: set `RUN8_EDIT_PASSWORD` in `run8map.env` and restart.

#### Signals (dispatcher-style glyphs)
Signals render as a **circle + T** glyph (a head with a mast and ONE crossbar at the tip,
the crossbar pointing the way the signal faces — same direction the old triangle tip
pointed, `rotation + 180°`; crossbar half-width is `0.25 x size_m`). Fill colour = type
(`absolute`/`intermediate`) unless live head data is present (see **Live signal head
aspects**); a **stacked** signal draws one circle per head in a spaced column along the
mast (first stack member at the base) with the crossbar pushed out past the last head.
Every head circle is the same size (`0.65 x` the old single-head radius). Everything is a canvas
vector (`preferCanvas`) built in metres, so there is no DOM per signal and no perf hit at
scale. Code: `renderSignals` / `signalGlyphGeom` in `ALIGN_JS`.

- **Drawn at the true position (Run8 is ground truth).** The `.r8` `SignalHead.position` is
  the real mast location, already offset ~3.5 m to the **correct side** of the governed
  track (97% of signals sit >2 m off centreline; the side — including same-facing pairs on
  *opposite* sides — is in the data). The glyph is drawn at that true point, so there is no
  artificial offset, side-guessing, overlap-flip, or manual placement. Zoomed out, signals
  merge onto the line, which is expected. Config: `[signals] size_m` (glyph length, 7.5 m).
- **Outline colour is theme-aware.** The mast/head outline is `[colors] signal_border_single`
  (black) on the light map but a light grey (`#e8e8e8`) in night mode, since black
  disappears there (`signalOutlineColor`). Canvas colours are baked at draw time, so
  `applyTheme` calls `rerenderSignals` when the theme flips.
- **Stacked dedupe.** `extract_signals` emits a stacked signal as ONE record listing every
  member id in `stacked_ids` PLUS a solo record per member; the viewer draws **one
  representative per stack** and drops the members' solo records (each member id still maps
  to the rep's marker so search by any member id works — the index entry stores the member's
  own `head_id`, which is what the Signal search matches; matching the rep's id made the 2nd/3rd
  head of a stack unfindable). Without this a stacked signal is also drawn as a phantom lone signal.
- **Type filter.** A **Filter** button beside the Signals overlay row opens an
  **Absolute / Intermediate** popover (`addSignalFilterButton` / `toggleSignalFilterPopover`
  / `setSignalTypeVisible`, re-renders via `rerenderSignals`), mirroring the Area Labels
  filter (and the Trains "Filter" button). Intermediates are the usual clutter; hiding them
  gives a dispatcher-style view. Initial state: `[signals] show_intermediate` (default true),
  emitted as `manifest.signal_show_intermediate`.

##### Live signal head aspects (#132, telemetry bridge)
With `serve.py --telemetry-url http://127.0.0.1:40872` (also `RUN8_TELEMETRY_URL`, optional
`--telemetry-token-file`) the server takes live state from the **Run8 telemetry bridge**
(source in the separate `run8_linux` repo: a producer DLL inside Run8 -> launcher -> bridge
HTTP on 127.0.0.1:40872 `/healthz`, `/v1/snapshot`, `/v1/changes`). `telemetry_client.py` reads
schema 1-4; trains/switches/sim time come with schema 1-2, schema 3 adds signal-list aspects
(`signal_states`, non-Stop only), **schema 4 adds `signalHeads`** (`head_states`:
`{route_prefix: {head_index: raw state}}` for EVERY head incl. intermediates and 2nd heads).
Needs producer 0.4.0.0 (Run8 must be started via the launcher to load it).
- **Head index** = the `.r8` `SignalHead.signal_index` (same id the map shows/searches);
  stacks are `stacked_ids`. A stand is just a mount holding 1+ heads, **each head has its own
  state**; which route a head serves is encoded in which head changes (e.g. stand 129 on route
  100: head 405 = straight, 406 = diverging).
- **State -> colour** (observed in-sim; `SIGNAL_HEAD_STATES`): 2 red, 3 restricted (flashing red: red + rays), 4 lunar (grey), 6 yellow,
  7 flashing yellow (yellow + 6 short rays), 8 green (flashing heads get 6 short rays). Unlisted values (0, seen on 4 heads, is still unidentified)
  and heads with no live data keep the type colour. The underlying type is a 33-value enum.
- **Plumbing:** `serve.py trains_payload` adds `signal_heads {regionId: {head: state}}` to
  `/api/trains`; head-only changes bump the model sequence so the payload refreshes. The viewer
  (`applyLiveTrains`) stores `MapApp.signalHeadStates` and calls `rerenderSignals` only when the
  data (or the loaded regions) changed. The popup lists each head's state. Static output has no
  live data.
- **Zoomed out:** at scale-bar >= 50 m (`SIGNAL_STYLE.collapseScaleM`, no config key yet;
  `signalsCollapsed`) a stack collapses to ONE fixed-pixel dot (4 px, 1 px outline - metre-sized
  circles are ~1 px there and the outline would hide the colour) in its **most permissive** head's
  colour (green > flashing yellow > yellow > lunar > restricted > red, `mostPermissiveState`). Re-rendered on
  `zoomend` when the state flips. An attempt to enlarge the glyph between 20 m and the
  threshold looked worse and was removed.
- **Tool:** `watch_signal_heads.py <route> [--value N] [--once]` polls the bridge and prints
  head/aspect changes (used to map the state numbers); needs only the stdlib.
- **Open:** Barstow (150) lists fewer absolute signals in the save (112) than the `.r8` has
  absolute stands (140) - unexplained, not relied on.

#### Grade heat map (track coloring by grade, #57)
An optional **Grade** display mode recolors every track section by its grade magnitude
(a heat map: flat = grey, steep = red), with a legend. It is a track-*colouring* mode
(not a data overlay), so it takes precedence over the industry-green colouring while on and
restores normal/industry colours when off; a future railroad-owner colouring would be the
same kind of mutually-exclusive mode.

- **Data is precomputed, never live.** `grade.compute_section_grades(sections, ...)` runs once
  in `output_generator` (per region, after extraction) and sets `SectionData.grade_pct`,
  emitted on each section in the region JSON. Grade = `(elevation_end_m - elevation_start_m) /
  length_m * 100`; the elevations come from the track-DB node `position.y` (real altitude in
  metres, already extracted per section). Validated against ground truth: BNSF Cajon reproduces
  the known 2.2% ruling grade (p90) and the old-South-track ~3.0%.
- **Hybrid smoothing.** For all but the shortest sections the exact per-section grade is used
  (windowing changes the median section by ~0.01%). Only sections shorter than
  `[grade] smooth_below_m` (default 20 m) — yard/switch stubs where the 1 cm elevation rounding
  turns into a spurious 4–5% reading — are replaced with a **windowed** grade measured over
  ~`window_m` (default 80 m) of connected track, following the straightest continuation through
  switches (so it stays on the through route, not a diverging leg). This cleans the switch-area
  speckle without over-smoothing real grades. Code: `grade.py` (`_Chain` endpoint-adjacency graph
  + `compute_section_grades`).
- **Magnitude only (no up/down).** The stored A→B node ordering is arbitrary (~50/50 asc/desc)
  and only weakly correlated with any compass axis, so a signed up/down ramp can't be made
  consistently meaningful on a static, bidirectional map without milepost-direction data. If
  directionality is ever wanted, the clean encoding is small **downhill chevrons** (local negative
  gradient — always unambiguous), layered on top — deliberately deferred, not in v1.
- **Config** (`[grade]`, all optional): `max_pct` (ramp saturates at this |grade|, default 3.0),
  `smooth_below_m` (default 20), `window_m` (default 80), `ramp` (comma-separated low→high hex,
  default grey→yellow→red), `show_by_default` (start with the mode on). Parsed to
  `VisualizationConfig.grade` (`GradeConfig`); the display bits (`max_pct`, `ramp`,
  `show_by_default`) are emitted as `manifest.grade`. Viewer: `gradeColor` / `sectionRestColor`
  / `refreshAllTrackColors` / `updateGradeLegend` in `ALIGN_JS`, toggled via the `grade` overlay
  id in `toggleOverlay`.

#### Interactive Map Features
- **Base Map Selection**: OpenStreetMap, Satellite (Esri), or None, plus a toggleable **OpenRailwayMap** overlay
- **Region Toggle**: Enable/disable regions dynamically (data loaded on demand); in the align viewer, enabling a region fits the map to it
- **Overlay Controls**: Toggle Signals, Industries, AI Locations, Tile Boundaries, Area Labels, and the Grade colour mode
- **Search Function**: Search by track section, signal, industry tag, AI location, area label, or train/rail vehicle
- **Ctrl+Click Selection**: Select multiple track sections to calculate total length
- **Mouse Position**: Lat/lon display in lower right corner
- **Right-click → Google Maps** *(align viewer)*: right-click any point to open Google Maps at that lat/lon (with the current zoom) in a new tab, for cross-checking against real-world imagery/streetview. The coordinate is the map position under the cursor, so in the align viewer it is only as accurate as the current manual alignment.
- **Opacity Sliders**: Independent **Map Opacity** (base map + ORM) and **Track Opacity**
- **Label Size slider** *(align viewer)*: a global multiplier (50–300%, default 100%) under
  Track Opacity that scales every Area Label's font in the **live view only** — it does not
  change the authored `font_size`, just how big the labels render (`MapApp.areaFontScale`,
  applied in `updateAreaLabelSizes`; each label's scaled base still collapses toward the small
  zoomed-out floor)
- **Align (Alt + drag)** *(align viewer only, #100)*: hold **Alt** and drag the track to slide it onto the real map; releasing commits the new alignment (a plain drag still pans). This replaced the old modal "Align mode" toggle button. A one-time hint explaining the gesture appears the first time the user selects a base map other than "None" (`installAlignHint`, gated by a `run8_align_hint` localStorage flag). Implemented in `ALIGN_JS` via `armAlign` + Alt keydown/keyup listeners that disable/restore Leaflet map panning while Alt is held.
- **Add Label** *(align viewer only, hidden under `--production`)*: click to author a new area label and generate its `[area.*]` INI block

#### Session persistence (#98)
The viewer remembers its UI state across reloads in **`localStorage`, keyed per map**
(`run8_state:<slug of manifest.name>`, so two maps at one origin don't clobber each
other). Saved: map **view** (center + zoom), **base map** + OpenRailwayMap overlay,
every **overlay** toggle, which **regions** are enabled (a disabled region isn't even
fetched on the next load), the **Map / Track / Text-Size sliders**, the **train Options**,
the **signal abs/int filter**, the **Area Labels** master + per-category filters, and —
align viewer — the **manual alignment** (Alt+drag) so a hand-aligned map comes back
aligned. Dark mode stays in its own `run8_theme` key (unchanged). First load with nothing
saved uses the config defaults exactly as before.

Implementation (`generate_javascript`): a debounced `saveState()`/`scheduleSave()` writes
one JSON blob (with a schema `v`); it's wired to document-level `change`/`input` (which
catches every panel and popover control) plus map `moveend`/`zoomend`, and an explicit
call on the align commit (a re-render, not a map move). `restoreSession()` **replaces the
`loadDefaultRegions()` call** in `loadManifest`: it applies base map / overlays / sliders /
alignment **before** loading the saved-enabled region set, then re-applies the post-load
bits (train options, signal filter, area labels) and finally `setView`s the saved view, so
nothing fights it. A `MapApp._restoring` guard suppresses autosave and `fitToRegion` during
restore; autosave listeners are wired only once restore finishes. All reads/writes are
`try/catch`-wrapped (a private window / blocked storage just falls back to defaults), and
every align-only call is `typeof`-guarded so the base build is unaffected. In the align
viewer `alignInit()` still runs before `restoreSession()` (so the transform exists to be
overridden).

#### Visual Elements
- **Track Sections**: Configurable color, switches shown in different color
- **Industry Tracks**: Change color when industry overlay is enabled
- **Signals**: Directional triangles showing facing direction
  - Fill color: Orange (absolute) or Gold (intermediate)
  - Border color: Black (single head) or Light blue (stacked/multiple heads)
- **Tile Boundaries**: Black (normal) or Red (corrected) rectangles


| Section | Key | Required | Description |
|---------|-----|----------|-------------|
| `[database]` | `track_database` | Yes | Track database file path |
| `[database]` | `start_section` | Yes | Starting track section (must be a turnout) |
| `[database]` | `depth` | Yes | Number of switch levels to traverse (≥1) |
| `[optional_layers]` | `signal_db` | No | Signal database file (.r8) |
| `[optional_layers]` | `industry_db` | No | Industry database file (.ind) |
| `[optional_layers]` | `ai_locations` | No | AI spawn locations file (.r8) |
| `[filtering]` | `route_prefix` | Conditional | Required if `industry_db` or `ai_locations` used |
| `[output]` | `output_pattern` | No | Output filename pattern with placeholders |

#### Interactive Map Features
- **Layer Controls**: Toggle visibility of Tile Boundaries, Industries, AI Locations, Signals
- **Search Function**: Click magnifying glass (upper-left) to search by:
  - Track section number
  - Signal head number
  - Industry tag (case-insensitive)
- **Ctrl+Click Selection**: Select multiple track sections to calculate total length
- **Background Opacity**: Slider to adjust base map transparency
- **Legends**: Context-sensitive legends appear when relevant layers are enabled
  - Signal legend: Shows Absolute vs Intermediate signal types
  - Tile legend: Shows Normal vs Re-aligned tile boundaries

### run8industryEditor (industry configuration editor)
A separate browser tool for editing Run8 `*.ind` files: pick track segments on the map and
assign them to industries.
```bash
python run8industryEditor.py <config.ini> [--industry-file FILE] [--port 8010] [--no-browser]
```
- **Packaging:** `.\build_industry_editor.ps1 [-Version x.y.z]` builds
  `dist/Run8IndustryEditor-<version>.zip` (PyInstaller, `run8industryeditor.spec`). The recipient
  files are in `packaging/industry-editor/` (quick guide, SoCal / Southeast configs with default
  Run8 paths and no local ones); update those configs when route lists change.
- **Files:** `run8industryEditor.py` (stdlib server + track extraction), `industry_editor.html`
  (UI, uses the vendored Leaflet), `ind_file.py` (format), `test_ind_file.py`.
- Uses the Mapper's config (regions, `route_prefix`, `[tile_grid]`) and `extract_sections` in
  tile-world metres on a blank `CRS.Simple` map. No base maps, switch positions or trains.
- Optional **Signals** overlay (off by default, Absolute/Intermediate filter): the Mapper's
  circle+T glyph without live aspects, using `[signals]` and the `[colors] signal_*` settings.
  The segment tooltip appears after 1.5 s (`TOOLTIP_DELAY_MS`).
- Optional **Mileposts** overlay (off by default): `extract_mileposts` over each region's
  `MilepostDatabase.r8` (`/api/mileposts`), drawn in view at zoom >= `MILEPOST_MIN_ZOOM`.
  Only the editor shows mileposts; the Mapper still does not.
- Touching segments get different shades (`assign_shades`, endpoint adjacency).
- Optional **segment hash marks** (`findJoints` / `drawHashMarks`): a tick where two
  `next`-linked sections meet, drawn only in view and at zoom >= `HASH_MIN_ZOOM`.
- **Ctrl+click auto-fill** (`fillSelect` / `trackPath`): selects from the last clicked segment to
  the Ctrl+clicked one along the track DB's `next_section` links (sent as `next`), stopping
  before the first switch section. Within one region only.
- **`ind_file.py` is lossless** (`dumps(loads(b)) == b` on every stock and DLC file) and reads
  version-1 producer records (no filter list; the stock SouthernCA `Config.ind`). Do **not** use
  `r8lib`'s industry classes for writing: they re-split space-delimited tags on load and cannot
  read version-1 records.
- New track entries get reserved=1. **`direction` is a node index in the section** (inferred from
  the shipped files plus in-sim observation of A-Line switches 2618 / 2698): on a switch, 0-1 =
  the leg of nodes 0-1 and 2-3 = the leg of nodes 2-3 (`direction >> 1`); the pair holding
  `is_reverse_path` is the diverging leg, and it can be either pair. The low bit is which way
  along the track the entry points (effect in the sim unknown). Plain track uses only 0/1 (the
  Add row's dropdown, default 0). Leg far ends are not fixed node numbers.
- **Switch routes:** a switch is only selected by clicking it and choosing Straight / Diverging in
  the popup (`chooseRoute`); box select and Ctrl+click fill skip switches. The server sends `legs`
  per switch (`switch_legs`), the page keeps the choice in `state.legs`, and `switchDirection`
  takes the low bit from neighbouring segments already in the industry.
  The editor lists a switch once per industry: choosing the other route for one already there
  changes that entry's direction at once (`sameWay` keeps it pointing the same way). The one
  exception is **Both** (two entries), enabled only where the industry plus the selection has
  track on all three sides (`bothAllowed`). Existing double listings are left as they are.
- **Verify integrity** (`verify_industries`, `POST /api/verify`): per industry, a switch with its
  track beyond the points side AND beyond a leg must be listed on that leg (both legs = both
  entries). Looks through up to `MAX_SWITCH_RUN` back-to-back switches; plain track outside the
  industry ends the search. Track directly butting up to a switch (a listed switch counts, on its
  listed route) also needs it listed: on that leg if it meets one leg, on either route if it meets
  the points side or both legs without it. Issues where the track merely stops at an unlisted
  switch carry `ends` - very common in shipped files, so the page sorts them last and can hide
  them. Sides come from node positions (`switch_sides`), not node numbers. Results list + red
  circles, re-run after edits; Save offers to verify unchecked changes.
  New industries get one blank producer rule per car type, matching existing files.
- Saves are atomic, keep `<file>.bak` (previous) and `<file>.orig` (first-ever), and ask before
  overwriting a file that changed on disk. The server binds to 127.0.0.1 only and requires a
  per-run token on every API call, since it reads and writes local files.

### util/explore_trackdb.py
**Status:** Working - core library
- Parses Run8 .r8 track database files
- Defines data structures: TrackNode, TrackSection, TrackDatabase
- Interactive shell for exploring track data
- Used as import by other scripts

### tile_corrections.csv
CSV database of tile coordinate corrections with columns: tile_x, tile_z, lat_offset, lon_offset

## Tech Stack
- **Python 3** (executable scripts use env python/python3)
- **folium** - Interactive map generation (Leaflet.js wrapper)
- **Standard library:**
  - `struct` - Binary data parsing
  - `zlib` - TR4 tile decompression (raw DEFLATE)
  - `csv` - Correction database I/O
  - `configparser` - INI configuration file parsing (visualize_switch_network.py)
  - `argparse` - CLI parsing (manage_tile_corrections.py, explore_trackdb.py)
  - `cmd` - Interactive shell (explore_trackdb)
  - `typing` - Type hints
  - `collections` - deque, Counter
  - `pathlib` - Cross-platform path handling

## File Formats

### .r8 Track Database Files
Binary format containing:
- Track sections with nodes
- Node data: tile indices (X, Z), positions, tangents, curve data
- Section connectivity (next_section indices)
- Switch positions and types

Located in various run8 region specific directories

### .tr4 Terrain Tile Files
Compressed binary (DEFLATE) containing:
- Tile textures and graphical assets
- Geographic boundaries (lat/lon) - extracted via "sentinel" pattern search
- Located at: `C:\Run8Studios\Run8 Train Simulator V3\Content\V3Routes\Regions\SouthernCA\TerrainTiles`

## Coordinate Systems

### Tile Coordinate System
- Integer grid: X, Z (e.g., -5, 44)
- Each tile has a .tr4 file named by coordinates

### Track Coordinates
- Positions relative to tile origin
- Must be transformed using tile boundaries to get lat/lon (if desired)
- 0,0 (X, Z) is defined as the lower left (SW) corner of a tile
- X values count up when moving East in units of meters
- Z values count down when moving North in units of meters
- Best guess tile dimensions are:
-- tile_width = 842.3
-- tile_height = 1023.2

## Code Style & Conventions

### Naming
- Snake_case for functions, variables
- PascalCase for classes (TrackNode, TrackSection, TrackDatabase)
- SCREAMING_SNAKE_CASE for constants
- Private module functions may use leading underscore

### Binary Parsing
- Use `struct.unpack()` with format strings
- Define sizes with `struct.calcsize()`
- Standard pattern:
  ```python
  fmt = '<i ii fff ...'  # little-endian format
  size = struct.calcsize(fmt)
  unpacked = struct.unpack(fmt, data[offset:offset+size])
  ```

### File Paths
- Use raw strings for Windows paths: `r'C:\...'`
- TILE_DIR constant points to terrain tiles

### Sentinel Pattern Searching
- TR4 files use "sentinels" (magic numbers) to mark data structures
- Sentinel-3 precedes tile boundary data at offset +40
- Search pattern: iterate through bytes, check for sentinel value

## Known Issues & TODOs

### Future Enhancements
- Allow plotting based only on tiles - no geographic constraints
- Decode more TR4 format details (textures, assets)

## Typical Workflows

TBD

## External Dependencies
- Run8 Train Simulator V3 installation required for tile files
- Default tile path: `C:\Run8Studios\Run8 Train Simulator V3\Content\V3Routes\Regions\SouthernCA\TerrainTiles`

## Data Enumerations

### AI Spawn Point Types
Used in AI special locations files (.r8):
| Value | Type Name |
|-------|-----------|
| 0 | Spawn Point |
| 1 | Crew Change |
| 2 | Crew Change & Hold |
| 3 | Passenger |
| 4 | Passenger Crew Change |
| 5 | Passenger Crew Change & Hold |
| 6 | Relinquish |
| 7 | Passenger Relinquish |
