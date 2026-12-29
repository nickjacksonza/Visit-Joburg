# The base map

The map of Johannesburg is our own SVG, `joburg.svg`, drawn by `tools/make_map.py` from open data and the positions in
the data files. Nobody edits it by hand: change the tool or the data and redraw. The home page builds its map from this
file, plus `src/data/neighbourhoods.json`, `content/area-lists.json` and `src/data/map.json`.

## Files

| File | What it is |
|------|------------|
| `source/nominatim.json` | OpenStreetMap search answers, kept by `tools/fetch_map_sources.py` so the map can be redrawn without the network. The tool copies each found centre into the place's `geo` (with `geo_source`); the map tool uses this file only for area outlines. |
| `source/roads.json` | The ring road's motorway segments (N1 Western, N3 Eastern and N12 Southern Bypass), fetched with `tools/fetch_map_sources.py --roads`. |
| `source/ring_details.json` | The ring road's turnoffs (motorway junction points, with name and exit number) and bridges, from OpenStreetMap's main data API with `tools/fetch_map_sources.py --ring`. |
| `source/gautrain.json` | The Gautrain's stations and its two rail lines, from the owner's GeoJSON file. The lines run straight from station to station, so they show the order of stops, not the true track. The file's bus routes (schematic loops) are left out. |
| `source/streets-<id>.json` | Streets, buildings, parks and water for a street close-up, from OpenStreetMap with `tools/closeups.py`, in hundred-thousandths of a degree from the box's south-west corner. The boxes are in `src/data/map.json`. |
| `joburg.svg` | The map, drawn by `tools/make_map.py` from every area and attraction with a position (`geo` in `src/data/neighbourhoods.json` and `attractions.json`), with arrows to places outside the city. 1 km = 10 units. Do not edit by hand: redraw it. The site reads this file. |
| `audit.md` | Outlines found, places still without a position, the ring road turnoffs to check, and where each position came from. |

## How a shape links to the data

Every shape's `id` is the place's `id` in `neighbourhoods.json`, for example `fourways`. Names, tags, summaries and guides stay in the JSON, so the SVG never repeats them.

- Layer groups, bottom to top: `regions`, `hexes`, `areas` (outlines only), `main-roads`, `freeways`, `ring-road`, `ring-turnoffs`, `ring-bridges`, `city-boundary`, `hex-icons`, `attractions` (hidden points), `labels`, `outlying`, `credit`.
- `hexes` holds the highlight shapes: one shape per area, `hex-<place id>`, made of the hexagons (about 1.4 km across)
  whose centres fall in that area. Every area has at least one. The map page fills them when a toggle matches.
  Gaps between areas narrower than about 6 km (`FILL_KM` in `tools/make_map.py`), such as between Soweto and Diepkloof
  or round Kelvin and Woodmead, join the nearest area, so the hexagons cover the city without holes.
- `gautrain` holds the two Gautrain lines (`line-ns`, `line-ew`, orange over a dark casing), the stations (`station-<code>`; Sandton is drawn as the `sandton-station` attraction) and their names (`station-label-<code>`, shown when zoomed in). It sits under the ring road.
- `ring-road` is the map's main landmark: `ring-n1`, `ring-n3` and `ring-n12`, each over a dark casing, with route
  markers `marker-n1`, `marker-n3` and `marker-n12`. It stays above the area shading in every view.
- `ring-turnoffs` has one stop per interchange, `turnoff-<road>-<exit number>` (for example `turnoff-n1-100`), showing
  the exit number. The full name is in `data-name` in the SVG. Both directions of traffic are merged into one stop.
  `ring-bridges` marks the bridges on the ring road, `bridge-<road>-<n>`. `audit.md` lists every turnoff to check.
- Roads, freeways and the ring road run in straight lines between corners of the 420 m hexagons (`hex_road` in `tools/make_map.py`).
- `main-roads` holds the main roads (`road-<key>`, white over a dark casing, name along the road as `road-label-<key>`)
  and, thinner and underneath, the inner-city and Soweto streets: Commissioner, Main, Kerk and Smit Streets, Albertina
  Sisulu Road and Vilakazi Street. Their names crowd at city scale, so they are for the Central and Soweto views.
- `outlying` holds an arrow on the map's edge for each place outside it. Places whose arrows would land close together share one arrow and one short label, nearest first (`outlying-<first id>`, each name a `tspan` with its place id). Labels on the left and right edges run along the edge.
- Names: `region-labels` (whole-city view), `labels` (area names, classes `l1` to `l3` by zoom level, decided in `tools/make_map.py` so names do not overlap) and the arterial names (`rl`, hidden until zoomed). The main roads draw every piece OpenStreetMap has; `python3 tools/fetch_map_sources.py --fill-roads` searches each road tile by tile to find pieces the first fetch missed.
- Region shapes are named `region-<region id>`, labels `label-<place id>`.
- `data-shape="outline"` means the shape came from an OpenStreetMap outline. `data-shape="rough"` means it is a rough
  cell around a single point: the ground nearer that point than any other, at most 2.5 km out. Rough shapes are the
  map's weakest part; improve them in `tools/make_map.py` (see below).
- The look: a forest-green base (`#1c4a2e`) with the hexagons as a colour wheel on top. Each hexagon's hue is its compass
  direction from the city centre (north red, then clockwise through orange, yellow, green, blue, indigo and violet), and
  its richness grows with distance, from soft grey at the centre to full colour about 14 km out (`wheel()` in
  `tools/make_map.py`). The ring road is white on dark green so it stands out from every colour.
- Hexagons come in levels (`hex_levels` in `src/data/map.json`), smaller as you zoom in: the city level has 20 across
  the ring road (about 1 km each, about 960 in all), the region level has 50 across (about 420 m each, about 5,900, in
  `hexes-region.svg`, groups `hex-region-<place id>`) for views such as Sandton and Rosebank, and the detail level has
  200 across (about 100 m each). The detail
  level would be about 96,000 hexagons over the whole map, too heavy for a page, so it is drawn only in
  detail views (`tools/make_detail.py`) and loads only for the part of the map on screen.
- `views` holds a dashed frame per view in `src/data/map.json`, as a guide; the site strips it. The city view frames the
  ring road, and the `hex_levels` in `map.json` set each hexagon size from the ring road's width.
- `hexes.json` keeps every hexagon's centre and colour, and the map's projection, for the other tools and the map page.
- Prototypes: `exploded-sandton-rosebank.svg` (`tools/make_hex_view.py`) lifts a view out of the city as columns of
  hexagons, and `detail-sandton.svg` (`tools/make_detail.py`) shows street-level detail of a dense area.

## Improving the map

There is no hand-drawing step. Everything is repeatable from the data:

1. To add or move a place, set its `geo` and `geo_source` in `src/data/neighbourhoods.json` or `attractions.json`
   (`python3 tools/fetch_map_sources.py` fills in what OpenStreetMap knows; `--corner "<street>" "<street>"` finds
   where two streets meet, for a corner the owner gives).
2. To change how the map is drawn (labels, icons, roads, hexagons), edit `tools/make_map.py`.
3. Run `python3 tools/make_map.py`, then `python3 build.py` and `python3 tools/check.py`. Commit `src/map/` and `docs/`.
4. To give an area a better shape than a rough cell, add its outline to the data (an OpenStreetMap outline is used
   automatically when one exists and agrees with `geo`), rather than editing the SVG.

## Credit

The outlines and points are © OpenStreetMap contributors, under the Open Database License. Keep the credit line
on the map. Public map services (Google Maps, OpenStreetMap, Wikipedia) may be used to look up an address or a place's
position, with the source recorded in `geo_source`. Shapes, artwork and tiles from someone else's map are never traced or
copied.
