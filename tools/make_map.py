#!/usr/bin/env python3
"""Draw the base map, src/map/joburg.svg, from open data and the positions in the data files.

    pip install shapely          # once; only this tool needs it, the site build does not
    python3 tools/fetch_map_sources.py
    python3 tools/make_map.py            # every area and attraction with a position

Reads the positions (geo) in src/data/neighbourhoods.json and src/data/attractions.json, and area outlines from
src/map/source/nominatim.json. Writes the map SVG and src/map/audit.md.
The map is true to geography (1 km = 10 SVG units). The site build reads it; edit this tool or the data, never the SVG:

- An area mapped as an outline in OpenStreetMap keeps that outline (data-shape="outline").
- An area mapped only as a point gets a rough cell: the ground nearer to it than to any other area's point,
  kept within 2.5 km of the point (data-shape="rough"). Redraw these by hand where it matters.
- An area or attraction with no position yet is left out and listed in audit.md.

Every shape's id is its id in neighbourhoods.json. Layers: regions, areas, hexes, ring-road, city-boundary, attractions,
labels, outlying, credit.

Ring road: the N1 Western, N3 Eastern and N12 Southern Bypass from src/map/source/roads.json, drawn thick on a dark
casing so it is the first thing a visitor sees, with a route marker on each. Its turnoffs (layer ring-turnoffs: a stop
and exit number at each interchange, full name in data-name) and bridges (layer ring-bridges) come from
src/map/source/ring_details.json. Both carriageways' points are merged into one per turnoff and per bridge.

Hexes: a grid of pointy-top hexagons (HEX_KM from centre to corner) laid over the areas. Each hexagon belongs to the
area its centre falls in, and every area keeps at least one. Each area's hexagons form one shape, id hex-<place id>.
The map page fills these when a toggle (a tag or visitor type) matches the area. Base outlines © OpenStreetMap contributors (ODbL).
"""
import colorsys, json, math, sys
from pathlib import Path
from shapely.geometry import MultiPoint, Point, mapping, shape
from shapely.geometry import LineString, MultiLineString
from shapely.ops import linemerge, substring, unary_union, voronoi_diagram

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "src" / "data" / "neighbourhoods.json").read_text(encoding="utf-8"))
SITE = json.loads((ROOT / "src" / "data" / "site.json").read_text(encoding="utf-8"))
SRC = json.loads((ROOT / "src" / "map" / "source" / "nominatim.json").read_text(encoding="utf-8"))
OUT, AUDIT = ROOT / "src" / "map" / "joburg.svg", ROOT / "src" / "map" / "audit.md"
UNIT = 10          # SVG units per km
CELL_KM = 2.5      # a rough cell reaches at most this far from its point
MAPCFG = json.loads((ROOT / "src" / "data" / "map.json").read_text(encoding="utf-8"))
HEX_KM = 0.8      # hexagon size, centre to corner; replaced below by the ring road's width (hex_levels in map.json)
MAX_KM2 = 250      # an outline bigger than this is not a suburb; treat the match as a point
PALETTE = {"far-north-midrand": "#f5c400", "north-west-randburg": "#18794e", "sandton-rosebank": "#175cd3",
           "central": "#b42318", "east": "#c4320a", "west": "#9e1c5c", "south": "#b54708", "soweto": "#6927da", "outlying": "#5f646d"}

# Every area and attraction with a position (geo) is drawn. geo is the one checked centre of each place; the search
# cache is used only for an area's OpenStreetMap outline, when the outline's point agrees with geo.
ATTR = json.loads((ROOT / "src" / "data" / "attractions.json").read_text(encoding="utf-8"))["attractions"]
places = [dict(p, kind="area") for p in DATA["places"]] + [dict(a, kind="attraction") for a in ATTR]
regions = {r["id"]: r for r in DATA["regions"]}
CBD = SITE["city"]
hits = {}
for p in places:
    if not p.get("geo") or p.get("map") is False:
        continue
    g, h = p["geo"], SRC.get(p["id"], {})
    shape_ok = p["kind"] == "area" and h.get("found") and math.hypot((h["lng"] - g["lng"]) * 100, (h["lat"] - g["lat"]) * 111) < 1.0
    hits[p["id"]] = {"lat": g["lat"], "lng": g["lng"], "geojson": h["geojson"] if shape_ok else {"type": "Point", "coordinates": [g["lng"], g["lat"]]}}
in_city = [p for p in places if p["region"] != "outlying" and p["id"] in hits]
lat0 = sum(hits[p["id"]]["lat"] for p in in_city) / len(in_city)
lng0 = sum(hits[p["id"]]["lng"] for p in in_city) / len(in_city)
KX, KY = 111.32 * math.cos(math.radians(lat0)), 110.57


def proj(lng, lat):
    """Equirectangular projection centred on the city, in km. Error over 60 km is well under 1%."""
    return ((lng - lng0) * KX, -(lat - lat0) * KY)


def proj_geom(g):
    def ring(cs):
        return [proj(x, y) for x, y in cs]
    gj = g if isinstance(g, dict) else mapping(g)
    t = gj["type"]
    if t == "Point":
        return Point(proj(*gj["coordinates"]))
    if t == "Polygon":
        return shape({"type": "Polygon", "coordinates": [ring(r) for r in gj["coordinates"]]})
    if t == "MultiPolygon":
        return shape({"type": "MultiPolygon", "coordinates": [[ring(r) for r in poly] for poly in gj["coordinates"]]})
    if t in ("LineString", "MultiLineString"):
        return shape({"type": t, "coordinates": ring(gj["coordinates"]) if t == "LineString" else [ring(l) for l in gj["coordinates"]]})
    return None


# ---------------------------------------------------------------- areas: outlines where mapped, rough cells elsewhere
areas = [p for p in in_city if p["kind"] == "area"]
pts, outlines, notes = {}, {}, {}
for p in areas:
    h = hits[p["id"]]
    pts[p["id"]] = Point(proj(h["lng"], h["lat"]))
    g = proj_geom(h["geojson"])
    if g is not None and g.geom_type in ("Polygon", "MultiPolygon"):
        if g.area <= MAX_KM2:
            outlines[p["id"]] = g.buffer(0)
        else:
            notes[p["id"]] = f"outline of {g.area:.0f} km² is too big for one area; drawn as a rough cell"

study = unary_union([pt.buffer(CELL_KM + 0.5) for pt in pts.values()] + list(outlines.values())).buffer(1).buffer(-1)
cells = voronoi_diagram(MultiPoint(list(pts.values())), envelope=study.envelope.buffer(5))
cell_of = {}
for c in cells.geoms:
    for pid, pt in pts.items():
        if c.contains(pt):
            cell_of[pid] = c
            break
taken = unary_union(list(outlines.values())) if outlines else None
shapes, kinds = {}, {}
for p in areas:
    pid = p["id"]
    if pid in outlines:
        shapes[pid], kinds[pid] = outlines[pid], "outline"
        continue
    g = cell_of[pid].intersection(pts[pid].buffer(CELL_KM)).intersection(study)
    if taken is not None:
        g = g.difference(taken)
    if g.is_empty:  # the point sits inside another area's outline: keep a small disc so it can still be found
        g = pts[pid].buffer(0.4)
    shapes[pid], kinds[pid] = g, "rough"

# Close the gaps: any strip of ground narrower than about 2 * FILL_KM between areas (such as between Soweto and
# Diepkloof, or round Kelvin and Douglasdale) joins the area whose point is nearest, so the hexagons cover the city
# without holes. The outer edge stays where it was.
FILL_KM = 3.0
footprint = unary_union(list(shapes.values())).buffer(FILL_KM).buffer(-FILL_KM)
for p in areas:
    pid = p["id"]
    if kinds[pid] == "rough":
        g = shapes[pid].union(cell_of[pid].intersection(footprint))
        if taken is not None:
            g = g.difference(taken)
        shapes[pid] = g.buffer(0)

# ---------------------------------------------------------------- hexagon grid for highlighting
# The ring road sets the scale: the whole-city view frames it, and hexes_across_ring hexagons span its width.
_roads_file = ROOT / "src" / "map" / "source" / "roads.json"
RING_BOX = None
if _roads_file.exists():
    _ring = unary_union([proj_geom(s) for r in json.loads(_roads_file.read_text(encoding="utf-8")).values() for s in r["segments"]])
    RING_BOX = _ring.bounds
    HEX_KM = (RING_BOX[2] - RING_BOX[0]) / 20 / math.sqrt(3)



def hexagon(cx, cy, r=HEX_KM):
    return [(cx + r * math.cos(math.radians(30 + 60 * k)), cy + r * math.sin(math.radians(30 + 60 * k))) for k in range(6)]


def build_level(hex_km):
    """Lay a grid of pointy-top hexagons (hex_km from centre to corner) over the areas. Each hexagon belongs to the area its
    centre falls in (outlines first, as they are real boundaries, then rough cells), and every area keeps at least one."""
    from shapely.prepared import prep
    pshape = {p["id"]: prep(shapes[p["id"]]) for p in areas}
    order = [p for p in areas if kinds[p["id"]] == "outline"] + [p for p in areas if kinds[p["id"]] != "outline"]
    level = {p["id"]: [] for p in areas}
    w, h = math.sqrt(3) * hex_km, 1.5 * hex_km
    x0, y0, x1, y1 = unary_union(list(shapes.values())).bounds
    cells, row, y = [], 0, y0 - h
    while y <= y1 + h:
        x = x0 - w + (w / 2 if row % 2 else 0)
        while x <= x1 + w:
            cells.append((x, y))
            x += w
        y += h
        row += 1
    owner = {}
    for c in cells:
        pt = Point(c)
        for p in order:
            if pshape[p["id"]].contains(pt):
                owner[c] = p["id"]
                level[p["id"]].append(c)
                break
    fp = prep(footprint)
    for c in cells:  # a gap the Voronoi cells left (next to an outline): the nearest area takes the hexagon
        if c not in owner and fp.contains(Point(c)):
            pid = min(areas, key=lambda p: shapes[p["id"]].distance(Point(c)))["id"]
            owner[c] = pid
            level[pid].append(c)
    for p in areas:  # a small area with no hexagon takes the nearest one from a neighbour that has more than one
        pid = p["id"]
        if level[pid]:
            continue
        rp = shapes[pid].representative_point()
        for c in sorted(cells, key=lambda c: (c[0] - rp.x) ** 2 + (c[1] - rp.y) ** 2):
            donor = owner.get(c)
            if donor is None or len(level[donor]) > 1:
                if donor:
                    level[donor].remove(c)
                owner[c] = pid
                level[pid].append(c)
                break
    return level


LEVELS = {l["level"]: l for l in MAPCFG.get("hex_levels", [])}
_ring_w = (RING_BOX[2] - RING_BOX[0]) if RING_BOX else None
if _ring_w and "city" in LEVELS:
    HEX_KM = _ring_w / LEVELS["city"]["hexes_across_ring"] / math.sqrt(3)
hex_of = build_level(HEX_KM)
HEX_KM_REGION = _ring_w / LEVELS["region"]["hexes_across_ring"] / math.sqrt(3) if _ring_w and "region" in LEVELS else None
hex_region = build_level(HEX_KM_REGION) if HEX_KM_REGION else {}

# ---------------------------------------------------------------- SVG
allg = unary_union(list(shapes.values()) + [study])
minx, miny, maxx, maxy = allg.bounds
PAD = 6  # km of margin, room for the edge markers
ox, oy = minx - PAD, miny - PAD
W, H = (maxx - minx + 2 * PAD) * UNIT, (maxy - miny + 2 * PAD) * UNIT


def xy(x, y):
    return f"{(x - ox) * UNIT:.0f},{(y - oy) * UNIT:.0f}"


def path_d(g):
    g = g.simplify(0.05, preserve_topology=True)  # 50 m: plenty for the map, and keeps the file small
    polys = [g] if g.geom_type == "Polygon" else list(getattr(g, "geoms", []))
    out = []
    for poly in polys:
        if poly.geom_type != "Polygon" or poly.is_empty:
            continue
        for ring in [poly.exterior, *poly.interiors]:
            cs = list(ring.coords)[:-1]
            out.append("M" + " L".join(xy(*c) for c in cs) + "Z")
    return " ".join(out)


# ---------------------------------------------------------------- colour: a colour wheel on a forest
FOREST, FOREST_DARK, PAPER, INK = "#1c4a2e", "#10291a", "#faf8f4", "#1a1c20"
_cbx, _cby = proj(CBD["lng"], CBD["lat"])


def wheel(x, y):
    """A hexagon's colour from its place around the city centre: the compass direction sets the hue (north red, then
    orange, yellow, green, blue, indigo and violet going clockwise), and the distance sets how rich it is, from soft grey
    at the centre to full colour about 14 km out. Every hexagon gets its own colour, so the wheel blends smoothly."""
    dx, dy = x - _cbx, y - _cby
    bearing = (math.degrees(math.atan2(dx, -dy)) + 360) % 360
    k = min(1.0, math.hypot(dx, dy) / 14)
    # Yellow, green and turquoise look far brighter than red or violet at the same strength, so they are toned down.
    t = max(0.0, min(1.0, (bearing - 30) / 30, (215 - bearing) / 35)) * k
    r, g, b = colorsys.hls_to_rgb(bearing / 360, 0.80 - 0.22 * k - 0.07 * t, 0.08 + 0.72 * k - 0.27 * t)
    return "#" + "".join(f"{round(v * 255):02x}" for v in (r, g, b))


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace('"', "&quot;")


svg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}">',
       f'<rect id="background" width="{W:.0f}" height="{H:.0f}" fill="{FOREST}"/>']

svg.append('<g id="regions">')
for rid, r in regions.items():
    members = [shapes[p["id"]] for p in areas if p["region"] == rid]
    if members:
        g = unary_union(members).buffer(0.15).buffer(-0.15)
        svg.append(f'<path id="region-{rid}" data-name="{esc(r["name"])}" d="{path_d(g)}" fill="none" stroke="{PAPER}" stroke-opacity="0.35" stroke-width="2"/>')
svg.append("</g>")

svg.append('<g id="hexes">')
for p in areas:  # one group per area, one hexagon each, coloured by the wheel; the forest shows through the gaps
    hx = "".join(f'<path d="M{" L".join(f"{(x - ox) * UNIT:.2f},{(y - oy) * UNIT:.2f}" for x, y in hexagon(cx, cy, HEX_KM * 0.94))}Z" fill="{wheel(cx, cy)}"/>'
                 for cx, cy in hex_of[p["id"]])
    svg.append(f'<g id="hex-{p["id"]}" data-place="{p["id"]}">{hx}</g>')
svg.append("</g>")
svg.append('<g id="areas">')
for p in areas:
    pid = p["id"]
    c = PALETTE[p["region"]]
    svg.append(f'<path id="{pid}" data-name="{esc(p["name"])}" data-region="{p["region"]}" data-shape="{kinds[pid]}"'
               f'{" data-major=\"true\"" if p["major"] else ""} d="{path_d(shapes[pid])}" fill="none" '
               f'stroke="{INK}" stroke-opacity="0.55" stroke-width="{1.2 if kinds[pid] == "outline" else 0.8}"'
               f'{" stroke-dasharray=\"3 2\"" if kinds[pid] == "rough" else ""}/>')
svg.append("</g>")




# Roads run in straight lines from hexagon corner to hexagon corner, on the 420 m grid, so they look like part of the
# hexagon map. A road moves a few hundred metres at most (printed at the end); street close-ups show the true streets.
RCORNER = HEX_KM_REGION or HEX_KM
_gx, _gy = (lambda b: (b[0] - math.sqrt(3) * RCORNER, b[1] - 1.5 * RCORNER))(unary_union(list(shapes.values())).bounds)
_net, _moved = [], []   # lines drawn so far, biggest roads first; how far each road moved


def corner(x, y):
    """The nearest corner of a 420 m hexagon (the same grid as build_level)."""
    w, best = math.sqrt(3) * RCORNER, None
    row = round((y - _gy) / (1.5 * RCORNER))
    for r in (row - 1, row, row + 1):
        x0 = _gx + (w / 2 if r % 2 else 0)
        col = round((x - x0) / w)
        for c in (col - 1, col, col + 1):
            for q in hexagon(x0 + c * w, _gy + r * 1.5 * RCORNER, RCORNER):
                d = math.hypot(q[0] - x, q[1] - y)
                if best is None or d < best[0] - 1e-9:
                    best = (d, (round(q[0], 3), round(q[1], 3)))
    return best[1]


def shortest(graph, starts):
    """Distance from the nearest start to every point that can be reached, and the step before each."""
    import heapq
    dist, prev, heap = {n: 0 for n in starts}, {}, [(0, n) for n in starts]
    while heap:
        d, n = heapq.heappop(heap)
        if d > dist[n]:
            continue
        for m, e in graph[n].items():
            if d + e < dist.get(m, 1e9):
                dist[m], prev[m] = d + e, n
                heapq.heappush(heap, (d + e, m))
    return dist, prev


def walk(prev, n):
    out = [n]
    while out[-1] in prev:
        out.append(prev[out[-1]])
    return out


def hex_road(pieces, merge_with=(), straight=1.5):
    """One road as a few lines between hexagon corners. The road's pieces become steps between corners, gaps under 1.2 km
    where OpenStreetMap changes the road's name or type are closed, and two carriageways become one line. Branches
    shorter than about 700 m are left out. Stretches beside a line in merge_with are left out too, so close parallel
    streets share a line. straight is how far, in hexagon sides, a corner may lie off a line and still be skipped: higher
    gives longer straights."""
    graph = {}
    def link(a, b):
        if a != b:
            graph.setdefault(a, {})[b] = graph.setdefault(b, {})[a] = math.dist(a, b)
    for g in pieces:
        seq = [corner(*g.interpolate(t).coords[0]) for t in [k * RCORNER / 4 for k in range(int(g.length / (RCORNER / 4)) + 1)] + [g.length]]
        graph.setdefault(seq[0], {})
        for a, b in zip(seq, seq[1:]):
            link(a, b)
    nodes, group = sorted(graph), {}
    def find(n):
        while group.get(n, n) != n:
            n = group[n]
        return n
    for a in nodes:
        for b in graph[a]:
            group[find(a)] = find(b)
    for d, a, b in sorted((math.dist(a, b), a, b) for k, a in enumerate(nodes) for b in nodes[k + 1:] if abs(a[0] - b[0]) < 1.2 and abs(a[1] - b[1]) < 1.2):
        if d <= 1.2 and find(a) != find(b):
            group[find(a)] = find(b)
            link(a, b)
    comps = {}
    for n in nodes:
        comps.setdefault(find(n), []).append(n)
    paths = []
    for comp in comps.values():
        far = max(sorted(comp), key=shortest(graph, [comp[0]])[0].get)
        dist, prev = shortest(graph, [far])
        tip = max(sorted(comp), key=dist.get)
        if dist[tip] < 0.7 and len(comps) > 1:
            continue
        found = [walk(prev, tip)]
        while len(found) < 8:  # branches, such as a road that forks
            on = sorted({n for p in found for n in p})
            lines = unary_union([LineString(p) for p in found if len(p) > 1]) if dist[tip] else Point(tip)
            away = [n for n in sorted(comp) if lines.distance(Point(n)) > 3 * RCORNER]
            if not away:
                break
            d2, p2 = shortest(graph, on)
            found.append(walk(p2, max(away, key=d2.get)))
        paths += [p for p in found if len(p) > 1]
    if merge_with:
        near = unary_union(list(merge_with))
        kept = []
        for p in paths:
            run = []
            for n in p + [None]:
                if n is not None and near.distance(Point(n)) > 1.3 * RCORNER:
                    run.append(n)
                elif run:
                    kept.append(run)
                    run = []
        paths = [p for p in kept if len(p) > 1 and LineString(p).length > 0.7]
    return [list(LineString(p).simplify(straight * RCORNER).coords) for p in paths]


def join_ends(paths):
    """End a road on the road it meets: carry a loose end up to 800 m on, or cut a stub that sticks out past the crossing."""
    for p in paths:
        for tip in (0, -1):
            line = LineString(p)
            hits = [line.project(q) for l in _net for q in getattr(line.intersection(l), "geoms", [line.intersection(l)]) if q.geom_type == "Point" and not q.is_empty]
            stub = [t for t in hits if 0.001 < (t if tip == 0 else line.length - t) < 0.6]
            if stub:
                at = max(stub) if tip == 0 else min(stub)
                p[:] = list(substring(line, at, line.length).coords if tip == 0 else substring(line, 0, at).coords)
        for tip in (0, -1):
            line, end = LineString(p), Point(p[tip])
            near = min((l for l in _net if l.distance(end) < 0.8), key=lambda l: l.distance(end), default=None)
            if near is None or near.distance(line) < 1e-6:
                continue
            q = near.interpolate(near.project(end)).coords[0]
            p.insert(0, q) if tip == 0 else p.append(q)
    return paths


def road_line(pieces, merge_with=(), straight=1.5):
    """The road's lines on the grid, remembered so later roads can join them. Returns the SVG path and the lines."""
    paths = join_ends(hex_road(pieces, merge_with, straight))
    lines = [LineString(p) for p in paths]
    _net.extend(lines)
    if lines:
        whole = unary_union(lines)
        _moved.extend(whole.distance(g.interpolate(0.5, normalized=True)) for g in pieces)
    return " ".join("M" + " L".join(f"{(x - ox) * UNIT:.2f},{(y - oy) * UNIT:.2f}" for x, y in p) for p in paths), lines


def true_longest(r):
    """The longest unbroken stretch of the true road, for placing its sign."""
    m = linemerge(unary_union(road_pieces(r)))
    return max(m.geoms if hasattr(m, "geoms") else [m], key=lambda s: s.length)


def longest_straight(lines):
    return max((LineString(s) for l in lines for s in zip(l.coords, l.coords[1:])), key=lambda s: s.length)


_frame = shape({"type": "Polygon", "coordinates": [[(ox, oy), (ox + W / UNIT, oy), (ox + W / UNIT, oy + H / UNIT), (ox, oy + H / UNIT), (ox, oy)]]})


def road_pieces(r):
    out = []
    for seg in r["segments"]:
        g = proj_geom(seg)
        if g is not None:
            g = g.intersection(_frame)
            out += [q for q in (g.geoms if hasattr(g, "geoms") else [g]) if q.geom_type == "LineString" and q.length > 0.02]
    return out


# The ring road is placed first, so every other road joins it, but it is drawn further down, on top of them.
_roads = ROOT / "src" / "map" / "source" / "roads.json"
RING_LINES = {}
if _roads.exists():
    ROADS = json.loads(_roads.read_text(encoding="utf-8"))
    for key, r in ROADS.items():
        RING_LINES[key] = road_line(road_pieces(r))


# Other freeways and main roads, under the ring road so the ring stays the most prominent line.
_main = ROOT / "src" / "map" / "source" / "main_roads.json"
if _main.exists():
    MR = json.loads(_main.read_text(encoding="utf-8"))
    drawn, streets = [], []
    for key, r in sorted(MR.items(), key=lambda kv: ("freeway", "main", "street").index(kv[1]["kind"])):
        d, lines = road_line(road_pieces(r), *((streets, 1) if r["kind"] == "street" else ()))
        if not lines:
            continue
        if r["kind"] == "street":
            streets += lines
        if r["kind"] == "freeway":  # its sign: the middle of the true road, moved on to the line
            at = unary_union(lines)
            m = at.interpolate(at.project(true_longest(r).interpolate(0.5, normalized=True))) if at.geom_type == "LineString" else at.centroid
            drawn.append((key, r, d, LineString([m, m])))
        else:
            drawn.append((key, r, d, longest_straight(lines)))
    svg.append('<g id="main-roads">')
    for key, r, d, _ in drawn:  # inner-city and Soweto streets: thinner, under the main roads
        if r["kind"] == "street":
            svg.append(f'<path id="road-{key}-casing" d="{d}" fill="none" stroke="{FOREST_DARK}" stroke-opacity="0.55" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d, _ in drawn:
        if r["kind"] == "street":
            svg.append(f'<path id="road-{key}" data-name="{esc(r["name"])}" d="{d}" fill="none" stroke="{PAPER}" stroke-opacity="0.85" stroke-width="1.1" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d, _ in drawn:
        if r["kind"] == "main":
            svg.append(f'<path id="road-{key}-casing" d="{d}" fill="none" stroke="{FOREST_DARK}" stroke-opacity="0.55" stroke-width="3.8" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d, _ in drawn:
        if r["kind"] == "main":
            svg.append(f'<path id="road-{key}" data-name="{esc(r["name"])}" d="{d}" fill="none" stroke="{PAPER}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d, longest in drawn:  # name along the road, at the middle of its longest stretch
        if r["kind"] != "main":  # arterials are named; the inner-city streets are not
            continue
        fs = 8
        a, b = longest.interpolate(0.47, normalized=True), longest.interpolate(0.53, normalized=True)
        ang = math.degrees(math.atan2(b.y - a.y, b.x - a.x))
        if ang > 90 or ang < -90:
            ang -= 180 if ang > 0 else -180
        m = longest.interpolate(0.5, normalized=True)
        mx, my = (m.x - ox) * UNIT, (m.y - oy) * UNIT
        svg.append(f'<text id="road-label-{key}" class="rl" display="none" x="{mx:.1f}" y="{my:.1f}" dy=".35em" transform="rotate({ang:.0f} {mx:.1f} {my:.1f})" font-family="Inter, Arial, sans-serif" font-size="{fs}" '
                   f'font-weight="700" text-anchor="middle" fill="{PAPER}" stroke="{FOREST_DARK}" stroke-width="{fs * 0.31:.1f}" paint-order="stroke">{esc(r["label"])}</text>')
    svg.append("</g>")
    svg.append('<g id="freeways">')
    for key, r, d, _ in drawn:
        if r["kind"] == "freeway":
            svg.append(f'<path id="road-{key}-casing" d="{d}" fill="none" stroke="{FOREST_DARK}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d, _ in drawn:
        if r["kind"] == "freeway":
            svg.append(f'<path id="road-{key}" data-name="{esc(r["name"])}" d="{d}" fill="none" stroke="#d9d6cf" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d, longest in drawn:
        if r["kind"] != "freeway":
            continue
        m = longest.interpolate(0.5, normalized=True)
        mx, my = (m.x - ox) * UNIT, (m.y - oy) * UNIT
        w = 10 + 7 * len(r["label"])
        svg.append(f'<g id="marker-{key}"><rect x="{mx - w / 2:.0f}" y="{my - 9:.0f}" width="{w}" height="18" rx="4" fill="#175cd3" stroke="#faf8f4" stroke-width="1.5"/>'
                   f'<text x="{mx:.0f}" y="{my + 4:.0f}" font-family="Inter, Arial, sans-serif" font-size="11" font-weight="700" text-anchor="middle" fill="#faf8f4">{esc(r["label"])}</text></g>')
    svg.append("</g>")

# The Gautrain: its two rail lines and the stations inside the map, from src/map/source/gautrain.json. The lines run
# straight from station to station, so they show the order of stops, not the true track. Under the ring road, which
# stays the most prominent line. Sandton Station is also an attraction, so it gets an attraction icon on top.
_gt = ROOT / "src" / "map" / "source" / "gautrain.json"
if _gt.exists():
    GT = json.loads(_gt.read_text(encoding="utf-8"))
    _gframe = shape({"type": "Polygon", "coordinates": [[(ox, oy), (ox + W / UNIT, oy), (ox + W / UNIT, oy + H / UNIT), (ox, oy + H / UNIT), (ox, oy)]]})
    GOLD = "#f08c1a"
    glines = []
    for ln in GT["lines"]:
        cut = LineString([proj(x, y) for x, y in ln["coordinates"]]).intersection(_gframe)
        segs = list(cut.geoms) if hasattr(cut, "geoms") else [cut]
        d = " ".join("M" + " L".join(f"{(x - ox) * UNIT:.0f},{(y - oy) * UNIT:.0f}" for x, y in sg.coords) for sg in segs if sg.geom_type == "LineString" and sg.length > 0.05)
        if d:
            glines.append((ln, d))
    gstations = []
    for st in GT["stations"]:
        x, y = proj(st["lng"], st["lat"])
        if minx - PAD < x < maxx + PAD and miny - PAD < y < maxy + PAD and _gframe.contains(Point(x, y)):
            gstations.append((st, (x - ox) * UNIT, (y - oy) * UNIT))
    svg.append('<g id="gautrain">')
    for ln, d in glines:
        svg.append(f'<path id="{ln["id"].lower()}-casing" d="{d}" fill="none" stroke="{FOREST_DARK}" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>')
    for ln, d in glines:
        svg.append(f'<path id="{ln["id"].lower()}" data-name="{esc(ln["name"])}" d="{d}" fill="none" stroke="{GOLD}" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/>')
    svg.append('<g id="gautrain-stations">')
    for st, sx, sy in gstations:
        svg.append(f'<g id="station-{st["id"][4:].lower()}" data-name="{esc(st["name"])}"><circle cx="{sx:.1f}" cy="{sy:.1f}" r="5" fill="{PAPER}" stroke="{GOLD}" stroke-width="3"/></g>')
    svg.append("</g>")
    svg.append('<g id="gautrain-labels">')
    for st, sx, sy in gstations:
        name = st["name"].replace(" International Airport Station", " Airport")
        svg.append(f'<g transform="translate({sx:.1f} {sy:.1f})"><text id="station-label-{st["id"][4:].lower()}" x="9" y="3" font-family="Inter, Arial, sans-serif" font-size="8" font-weight="700" fill="{INK}" stroke="{PAPER}" stroke-width="2.5" paint-order="stroke">{esc(name)}</text></g>')
    svg.append("</g>")
    svg.append("</g>")

if _roads.exists():
    lines_d, markers = [], []
    for key, r in ROADS.items():
        d, lines = RING_LINES[key]
        lines_d.append((key, r, d))
        longest = true_longest(r)
        _rd = ROOT / "src" / "map" / "source" / "ring_details.json"
        stops = [Point(proj(j["lng"], j["lat"])) for j in json.loads(_rd.read_text(encoding="utf-8"))["junctions"]] if _rd.exists() else []
        cands = [longest.interpolate(f / 20, normalized=True) for f in range(3, 18)]
        m = max(cands, key=lambda pt: min((pt.distance(s) for s in stops), default=0))  # the stretch furthest from any turnoff
        bx, by = proj(CBD["lng"], CBD["lat"])
        ux, uy = m.x - bx, m.y - by
        n = math.hypot(ux, uy) or 1
        m = Point(m.x + ux / n * 2.4, m.y + uy / n * 2.4)  # just outside the ring, beyond the exit numbers
        markers.append((key, r, (m.x - ox) * UNIT, (m.y - oy) * UNIT))
    svg.append('<g id="ring-road">')
    for key, r, d in lines_d:  # dark casing under each road, then the road on top
        svg.append(f'<path id="ring-{key}-casing" d="{d}" fill="none" stroke="{FOREST_DARK}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, d in lines_d:
        svg.append(f'<path id="ring-{key}" data-name="{r["number"]} {esc(r["name"])}" d="{d}" fill="none" stroke="{PAPER}" stroke-width="7" stroke-linecap="round" stroke-linejoin="round"/>')
    for key, r, x, y in markers:
        w = 12 + 8 * len(r["number"])
        svg.append(f'<g id="marker-{key}"><rect x="{x - w / 2:.0f}" y="{y - 11:.0f}" width="{w}" height="22" rx="5" fill="#175cd3" stroke="#faf8f4" stroke-width="2"/>'
                   f'<text x="{x:.0f}" y="{y + 5:.0f}" font-family="Inter, Arial, sans-serif" font-size="13" font-weight="700" text-anchor="middle" fill="#faf8f4">{r["number"]}</text></g>')
    svg.append("</g>")

_ring = ROOT / "src" / "map" / "source" / "ring_details.json"
turnoffs, bridges = [], []
_ring_line = unary_union([l for _, ls in RING_LINES.values() for l in ls]) if RING_LINES else None


def on_ring(x, y):  # the ring road runs on hexagon corners, so its turnoffs and bridges move onto that line
    q = _ring_line.interpolate(_ring_line.project(Point(x, y))) if _ring_line is not None else Point(x, y)
    return q.x, q.y


if _ring.exists():
    RD = json.loads(_ring.read_text(encoding="utf-8"))
    dist = lambda a, b: math.hypot((a["lng"] - b["lng"]) * KX, (a["lat"] - b["lat"]) * KY)
    for j in RD["junctions"]:  # one turnoff per interchange: same exit number or name nearby, or within 600 m
        refs = set(j["ref"].replace(";", ",").split(",")) - {""}
        for c in turnoffs:
            if dist(j, c[0]) < 0.6 or (dist(j, c[0]) < 2.5 and ((refs & c[1]) or (j["name"] and j["name"] in c[2]))):
                c[0].setdefault("_pts", [c[0]]).append(j); c[1].update(refs)
                if j["name"]: c[2].add(j["name"])
                break
        else:
            turnoffs.append([j, set(refs), {j["name"]} if j["name"] else set()])
    for b in RD["bridges"]:
        if not any(dist(b, c) < 0.35 for c in bridges):
            bridges.append(b)
    def exit_label(c):
        refs = sorted(c[1], key=lambda r: (len(r), r))
        names = sorted(c[2], key=lambda n: (n in ("Johannesburg", "Roodepoort", "Sandton", "Edenvale"), len(n)))  # a road name beats a destination
        return refs, names
    svg.append('<g id="ring-turnoffs">')
    ring_cx, ring_cy = proj(CBD["lng"], CBD["lat"])
    used = set()
    for c in turnoffs:
        pts = c[0].get("_pts", [c[0]])
        lat = sum(q["lat"] for q in pts) / len(pts); lng = sum(q["lng"] for q in pts) / len(pts)
        x, y = on_ring(*proj(lng, lat))
        refs, names = exit_label(c)
        slug = lambda s: "-".join("".join(ch if ch.isalnum() else " " for ch in s.lower()).split())
        tid = f'turnoff-{c[0]["road"]}-{refs[0].lower() if refs else (slug(names[0]) if names else "unnamed")}'
        if tid in used:  # same exit number twice (one interchange, two roads): add the road's name
            tid += "-" + (slug(names[0]) if names else str(len(used)))
        used.add(tid)
        full = (f"Exit {', '.join(refs)}" if refs else "Turnoff") + (f": {names[0]}" if names else "")
        ux, uy = x - ring_cx, y - ring_cy
        n = math.hypot(ux, uy) or 1
        lx, ly = x + ux / n * 1.1, y + uy / n * 1.1  # the exit number sits just outside the ring
        sx, sy = (x - ox) * UNIT, (y - oy) * UNIT
        svg.append(f'<g id="{tid}" data-name="{esc(full)}" transform="translate({sx:.1f} {sy:.1f})"><g><circle r="4" fill="#faf8f4" stroke="#1a1c20" stroke-width="2"/>'
                   + (f'<text x="{(lx - x) * UNIT:.1f}" y="{(ly - y) * UNIT + 3:.1f}" font-family="Inter, Arial, sans-serif" font-size="8" font-weight="700" text-anchor="middle" fill="{PAPER}" stroke="{FOREST_DARK}" stroke-width="2.5" paint-order="stroke" display="none">{esc(refs[0])}</text>' if refs else "")
                   + "</g></g>")
    svg.append("</g>")
    svg.append('<g id="ring-bridges">')
    for i, b in enumerate(bridges, 1):
        x, y = on_ring(*proj(b["lng"], b["lat"]))
        sx, sy = (x - ox) * UNIT, (y - oy) * UNIT
        svg.append(f'<path id="bridge-{b["road"]}-{i}" d="M{sx:.0f},{sy - 3:.0f} L{sx + 3:.0f},{sy:.0f} L{sx:.0f},{sy + 3:.0f} L{sx - 3:.0f},{sy:.0f}Z" fill="#1a1c20"/>')
    svg.append("</g>")

city = SRC.get("_city", {})
if city.get("found"):
    g = proj_geom(city["geojson"])
    if g is not None and g.geom_type in ("Polygon", "MultiPolygon"):
        svg.append(f'<g id="city-boundary"><path id="city-of-johannesburg" d="{path_d(g)}" fill="none" stroke="{PAPER}" stroke-width="2" stroke-dasharray="10 5" stroke-opacity="0.4"/></g>')

# Attraction icons, printed inside the hexagon that holds each attraction (layer hex-icons, city-level hexagons). A
# hexagon with several attractions shows the icon that comes first in ICON_ORDER. js/map.js does the same for the
# 420 m hexagons and puts the icon on top of a raised column. The hidden layer attractions keeps each attraction's
# point, with its icon (i-<name>) and rank (p-<n>) as classes, for js/map.js. Icons are our own line drawings on a
# 24 by 24 grid.
ICONS = {
    "hotels": '<path d="M3 18V7M3 13h18v5M21 13a3 3 0 0 0-3-3h-7v3"/><circle cx="7" cy="10.5" r="1.6"/>',
    "transport": '<rect x="6" y="3" width="12" height="14" rx="3"/><path d="M6 11h12M9 21l2-4M15 21l-2-4"/><circle cx="9.5" cy="14" r=".7"/><circle cx="14.5" cy="14" r=".7"/>',
    "museums": '<path d="M3 8l9-5 9 5z"/><path d="M5 11v7M10 11v7M14 11v7M19 11v7M3 21h18"/>',
    "history": '<path d="M12 2l3 5v11H9V7z"/><path d="M6 21h12"/>',
    "sport": '<ellipse cx="12" cy="12" rx="9" ry="6"/><ellipse cx="12" cy="12" rx="4" ry="2.2"/>',
    "shopping": '<path d="M6 8h12l1 13H5z"/><path d="M9 8V7a3 3 0 0 1 6 0v1"/>',
    "entertainment": '<path d="M12 3l2.7 5.6 6.1.9-4.4 4.3 1 6.1L12 17l-5.4 2.9 1-6.1L3.2 9.5l6.1-.9z"/>',
    "science": '<path d="M9 3h6M10 3v6l-5 9a2 2 0 0 0 2 3h10a2 2 0 0 0 2-3l-5-9V3"/>',
    "arts": '<rect x="4" y="5" width="16" height="14" rx="1"/><circle cx="9" cy="10" r="1.5"/><path d="M4 17l5-4 4 3 3-2 4 3"/>',
    "markets": '<path d="M4 9h16l-1-5H5z"/><path d="M5 9v11h14V9"/>',
    "nightlife": '<path d="M6 4h12l-6 8z"/><path d="M12 12v8M8 20h8"/>',
    "food": '<path d="M8 3v8M5 3v5a3 3 0 0 0 6 0V3M8 11v10M17 3c-2 2-2 6 0 8v10"/>',
    "outdoors": '<path d="M12 21v-6"/><path d="M12 3l6 8h-3l4 6H5l4-6H6z"/>',
    "family": '<circle cx="9" cy="7" r="2.5"/><circle cx="17" cy="9" r="2"/><path d="M4 20v-3a5 5 0 0 1 10 0v3M15 20v-2a3.5 3.5 0 0 1 6 0v2"/>',
    "architecture": '<path d="M5 21V8l7-5 7 5v13"/><path d="M9 21v-6h6v6"/>',
    "day-trips": '<path d="M12 21s7-6 7-11a7 7 0 0 0-14 0c0 5 7 11 7 11z"/><circle cx="12" cy="10" r="2.5"/>',
}
ICON_ORDER = ["transport", "hotels", "museums", "history", "sport", "shopping", "entertainment", "science", "arts", "markets", "nightlife", "food", "outdoors", "family", "architecture", "day-trips"]




def icon_of(tags):
    return next((t for t in ICON_ORDER if t in tags), "day-trips")


svg.append("<defs>" + "".join(f'<symbol id="icon-{k}" viewBox="0 0 24 24">{v}</symbol>' for k, v in ICONS.items()) + "</defs>")
marks = []
for p in places:
    if p["kind"] != "attraction" or p["region"] == "outlying" or p["id"] not in hits:
        continue
    x, y = proj(hits[p["id"]]["lng"], hits[p["id"]]["lat"])
    if not (minx - PAD < x < maxx + PAD and miny - PAD < y < maxy + PAD):
        continue
    marks.append((p, x, y, icon_of(p["tags"])))


def hex_icon(cx, cy, r, icon, extra=""):
    """An icon printed in a hexagon of radius r (SVG units): a pale disc with the line drawing on it."""
    g = r * 0.95
    return (f'<g class="hex-icon"{extra}><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * 0.62:.2f}" fill="{PAPER}" fill-opacity="0.92"/>'
            f'<use href="#icon-{icon}" x="{cx - g / 2:.2f}" y="{cy - g / 2:.2f}" width="{g:.2f}" height="{g:.2f}" fill="none" stroke="{INK}" '
            f'stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></g>')


centres = [c for cs in hex_of.values() for c in cs]
by_cell = {}
for p, x, y, icon in marks:  # the hexagon whose centre is nearest holds the point; a point in a gap takes the next one
    c = min(centres, key=lambda c: (c[0] - x) ** 2 + (c[1] - y) ** 2)
    if math.hypot(c[0] - x, c[1] - y) <= 2 * HEX_KM:
        by_cell.setdefault(c, []).append(icon)
svg.append('<g id="hex-icons">')
for (cx, cy), icons_here in by_cell.items():
    best = min(icons_here, key=ICON_ORDER.index)
    svg.append(hex_icon((cx - ox) * UNIT, (cy - oy) * UNIT, HEX_KM * UNIT, best))
svg.append("</g>")
svg.append('<g id="attractions" display="none">')
for p, x, y, icon in marks:
    svg.append(f'<circle id="{p["id"]}" data-name="{esc(p["name"])}" class="i-{icon} p-{ICON_ORDER.index(icon)}" cx="{(x - ox) * UNIT:.1f}" cy="{(y - oy) * UNIT:.1f}" r="1"/>')
svg.append("</g>")

# Names. Region names show at whole-city view. Area names appear as you zoom in, most important first: each area gets the
# first zoom level (l1 to l3, tested at LABEL_Z of the map in view) where its name clears the names already shown, and
# keeps it from there on. Areas that never fit (l4) are named under the pointer only. js/map.js sets z1 to z3 on the map.
LABEL_Z = (0.5, 0.25, 0.12)
LABEL_SIZE = 0.8  # names print at this share of their font size (the same number in css/styles.css, #labels text)
here_n = {}
for a_ in ATTR:
    here_n[a_.get("area")] = here_n.get(a_.get("area"), 0) + 1
svg.append('<g id="region-labels">')
for rid, r in regions.items():
    members = [shapes[p["id"]] for p in areas if p["region"] == rid]
    if members and rid != "outlying":
        c = unary_union(members).representative_point()
        svg.append(f'<text id="region-label-{rid}" x="{(c.x - ox) * UNIT:.0f}" y="{(c.y - oy) * UNIT:.0f}" font-family="Inter, Arial, sans-serif" '
                   f'font-size="12" text-anchor="middle" fill="{PAPER}" stroke="{FOREST_DARK}" stroke-width="3.5" paint-order="stroke">{esc(r.get("short", r["name"]))}</text>')
svg.append("</g>")


def label_box(p, c, z):
    f = 12 if p["major"] else 9
    k = f * LABEL_SIZE * z / UNIT * 1.15  # the letter height in km at this zoom, with a little room round the name
    w, h = 0.56 * len(p["name"]) * k, 1.2 * k
    return (c.x - w / 2, c.y - h / 2, c.x + w / 2, c.y + h / 2)


def clash(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


ranked = sorted(areas, key=lambda p: -(100 * p["major"] + 20 * bool(p["summary"]) + 5 * len(p["tags"]) + 10 * here_n.get(p["id"], 0)))
level, centre = {}, {p["id"]: shapes[p["id"]].representative_point() for p in areas}
for p in ranked:
    level[p["id"]] = 4
    for k in (1, 2, 3):
        if all(not clash(label_box(p, centre[p["id"]], LABEL_Z[max(k, level[q["id"]]) - 1]), label_box(q, centre[q["id"]], LABEL_Z[max(k, level[q["id"]]) - 1]))
               for q in ranked if q["id"] in level and q is not p and level[q["id"]] <= 3):
            level[p["id"]] = k
            break
svg.append('<g id="labels" display="none">')
for p in areas:
    if level[p["id"]] > 3:
        continue
    c = centre[p["id"]]
    svg.append(f'<text id="label-{p["id"]}" class="l{level[p["id"]]}{" major" if p["major"] else ""}" x="{(c.x - ox) * UNIT:.1f}" y="{(c.y - oy) * UNIT:.1f}" '
               f'font-family="Inter, Arial, sans-serif" font-size="{12 if p["major"] else 9}" text-anchor="middle" fill="{INK}" stroke="{PAPER}" stroke-width="2.5" '
               f'paint-order="stroke" stroke-opacity="0.85">{esc(p["name"])}</text>')
svg.append("</g>")

# View frames: a dashed box per view in map.json, for checking what each view shows. The city view frames the ring road.
svg.append('<g id="views">')
for v in MAPCFG["views"]:
    if v["fit"] == "ring-road" and RING_BOX:
        b = RING_BOX
    elif v["fit"] == "all":
        b = unary_union(list(shapes.values())).bounds
    else:
        got = [shapes[a] for a in v["fit"] if a in shapes]
        if not got:
            continue
        b = unary_union(got).bounds
    m = 1.0  # km of margin
    x0, y0, x1, y1 = (b[0] - m - ox) * UNIT, (b[1] - m - oy) * UNIT, (b[2] + m - ox) * UNIT, (b[3] + m - oy) * UNIT
    svg.append(f'<g id="view-{v["id"]}"><rect x="{x0:.0f}" y="{y0:.0f}" width="{x1 - x0:.0f}" height="{y1 - y0:.0f}" fill="none" stroke="{PAPER}" stroke-width="1.5" stroke-dasharray="8 4"/>'
               f'<text x="{x0 + 4:.0f}" y="{y0 - 5:.0f}" font-family="Inter, Arial, sans-serif" font-size="11" font-weight="700" fill="{PAPER}">View: {esc(v["name"])}</text></g>')
svg.append("</g>")

# Places outside the map: an arrow on the edge pointing their way, with the distance from the city centre. Places whose
# arrows would land close together (such as the East Rand towns) share one arrow and one short label, nearest first.
# On the left and right edges the label runs up the edge, so it stays off the hexagons.
svg.append('<g id="outlying">')
cx, cy = (minx + maxx) / 2, (miny + maxy) / 2
bx, by = proj(CBD["lng"], CBD["lat"])
pts = []
for p in places:
    if p["region"] != "outlying" or p["id"] not in hits:
        continue
    x, y = proj(hits[p["id"]]["lng"], hits[p["id"]]["lat"])
    dx, dy = x - cx, y - cy
    kx = (maxx - cx + PAD * 0.6) / abs(dx) if dx else 1e9
    ky = (maxy - cy + PAD * 0.6) / abs(dy) if dy else 1e9
    k = min(kx, ky)
    ex, ey = cx + dx * k, cy + dy * k
    pts.append({"p": p, "sx": (ex - ox) * UNIT, "sy": (ey - oy) * UNIT, "ang": math.degrees(math.atan2(dy, dx)),
                "km": math.hypot(x - bx, y - by), "side": kx <= ky, "right": dx > 0})
groups = []
for q in sorted(pts, key=lambda q: q["km"]):
    g = next((g for g in groups if g[0]["side"] == q["side"] and math.hypot(g[0]["sx"] - q["sx"], g[0]["sy"] - q["sy"]) < 90), None)
    (g.append(q) if g else groups.append([q]))
placed = []
for g in groups:
    sx = sum(q["sx"] for q in g) / len(g)
    sy = sum(q["sy"] for q in g) / len(g)
    ang = math.degrees(math.atan2(sum(math.sin(math.radians(q["ang"])) for q in g), sum(math.cos(math.radians(q["ang"])) for q in g)))
    parts = [f'<tspan id="{q["p"]["id"]}">{esc(q["p"]["name"])} {q["km"]:.0f} km</tspan>' for q in g]
    label = " · ".join(parts) if len(g) > 1 else f'<tspan id="{g[0]["p"]["id"]}">{esc(g[0]["p"]["name"])}, {g[0]["km"]:.0f} km from the centre</tspan>'
    size = 10 if len(g) > 1 else 12
    arrow = f'<path d="M-10,-7 L10,0 L-10,7 Z" transform="translate({sx:.0f},{sy:.0f}) rotate({ang:.0f})" fill="{PAPER}"/>'
    gid = "outlying-" + g[0]["p"]["id"]
    if g[0]["side"]:  # left or right edge: the label runs up (right) or down (left) the edge, centred on the arrow
        tx = W - 6 if g[0]["right"] else 6
        rot = -90 if g[0]["right"] else 90
        ty = min(max(sy, 80), H - 80)
        svg.append(f'<g id="{gid}">{arrow}<text transform="translate({tx:.0f},{ty:.0f}) rotate({rot})" font-family="Inter, Arial, sans-serif" font-size="{size}" '
                   f'text-anchor="middle" fill="{PAPER}">{label}</text></g>')
        continue
    down = sy < H / 2  # top edge: label below the arrow; bottom edge: above
    ty = sy + 22 if down else sy - 14
    while any(abs(ty - py) < 14 and abs(sx - px) < 220 for px, py in placed):
        ty += 14 if down else -14
    placed.append((sx, ty))
    anchor = "end" if sx > W - 150 else "start" if sx < 150 else "middle"
    svg.append(f'<g id="{gid}">{arrow}<text x="{sx:.0f}" y="{ty:.0f}" font-family="Inter, Arial, sans-serif" font-size="{size}" text-anchor="{anchor}" fill="{PAPER}">{label}</text></g>')
svg.append("</g>")
svg.append(f'<g id="credit"><text x="{W - 12:.0f}" y="{H - 12:.0f}" font-family="Inter, Arial, sans-serif" font-size="12" text-anchor="end" fill="{PAPER}" fill-opacity="0.75">Base outlines © OpenStreetMap contributors</text></g>')
svg.append("</svg>")
OUT.write_text("\n".join(svg) + "\n", encoding="utf-8")
# The hexagons as data, for tools/make_hex_view.py and, later, the map page: centres in SVG units.
if hex_region:  # the region level as its own file, so the map page can load it only when a visitor zooms in
    reg = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W:.0f} {H:.0f}" width="{W:.0f}" height="{H:.0f}">', '<g id="hexes-region">']
    for p in areas:
        hx = "".join(f'<path d="M{" L".join(f"{(x - ox) * UNIT:.1f},{(y - oy) * UNIT:.1f}" for x, y in hexagon(cx, cy, HEX_KM_REGION * 0.92))}Z" fill="{wheel(cx, cy)}"/>'
                     for cx, cy in hex_region[p["id"]])
        reg.append(f'<g id="hex-region-{p["id"]}" data-place="{p["id"]}">{hx}</g>')
    reg += ["</g>", "</svg>"]
    (ROOT / "src" / "map" / "hexes-region.svg").write_text("\n".join(reg) + "\n", encoding="utf-8")
(ROOT / "src" / "map" / "hexes.json").write_text(json.dumps({
    "hex_radius": round(HEX_KM * UNIT, 2), "unit_per_km": UNIT, "width": round(W), "height": round(H),
    "projection": {"lat0": lat0, "lng0": lng0, "kx": KX, "ky": KY, "ox": ox, "oy": oy},
    "areas": {pid: [[round((x - ox) * UNIT, 1), round((y - oy) * UNIT, 1)] for x, y in cs] for pid, cs in hex_of.items()},
    "colours": {pid: [wheel(x, y) for x, y in cs] for pid, cs in hex_of.items()},
    "levels": {"region": {"hex_radius": round(HEX_KM_REGION * UNIT, 2),
                          "areas": {pid: [[round((x - ox) * UNIT, 2), round((y - oy) * UNIT, 2)] for x, y in cs] for pid, cs in hex_region.items()},
                          "colours": {pid: [wheel(x, y) for x, y in cs] for pid, cs in hex_region.items()}}} if hex_region else {},
}, separators=(",", ":")) + "\n", encoding="utf-8")

# ---------------------------------------------------------------- audit
missing = [p for p in places if p["id"] not in hits]
lines = ["# Map audit", "", "Every area and attraction with a position (geo) is drawn.", "", f"Drawn by tools/make_map.py from the positions in neighbourhoods.json and attractions.json, with outlines from src/map/source/nominatim.json. 1 km = {UNIT} SVG units. The draft is {W / UNIT:.0f} by {H / UNIT:.0f} km.", "",
         f"- Areas with an OpenStreetMap outline: {sum(v == 'outline' for v in kinds.values())}",
         f"- Areas drawn as rough cells from a point: {sum(v == 'rough' for v in kinds.values())}",
         f"- Places not found: {len(missing)}",
         f"- Hexagons, city level: {sum(len(v) for v in hex_of.values())}, {HEX_KM * math.sqrt(3):.1f} km across; fewest in one area: {min(len(v) for v in hex_of.values())}",
         (f"- Hexagons, region level (hexes-region.svg): {sum(len(v) for v in hex_region.values())}, {HEX_KM_REGION * math.sqrt(3) * 1000:.0f} m across; fewest in one area: {min(len(v) for v in hex_region.values())}" if hex_region else ""), ""]
if missing:
    lines += ["## Not placed yet", "", "These have no position (geo). Run tools/fetch_map_sources.py, or look one up (an owner's street corner with --corner, Google Maps, Wikipedia) and record where it came from in geo_source.", ""]
    lines += [f"- {p['name']} ({p['kind']}, {regions[p['region']]['name']})" for p in missing] + [""]
if turnoffs:
    lines += ["## Ring road turnoffs", "", "Names as OpenStreetMap has them. Check these, and fill in any that are missing or only name a destination.", ""]
    for c in sorted(turnoffs, key=lambda c: (c[0]["road"], min((int("".join(ch for ch in r if ch.isdigit()) or 0) for r in c[1]), default=0))):
        refs, names = exit_label(c)
        lines.append(f"- {c[0]['road'].upper()}: " + (f"exit {', '.join(refs)}" if refs else "no exit number") + (f", {' / '.join(names)}" if names else ", no name"))
    lines += ["", f"Bridges on the ring road: {len(bridges)}.", ""]
if notes:
    lines += ["## Notes", ""] + [f"- {PLACES_NAME}: {n}" for PLACES_NAME, n in ((next(p['name'] for p in places if p['id'] == k), v) for k, v in notes.items())] + [""]
lines += ["## Where each position came from", "", "From geo_source. Check any that look wrong.", ""]
lines += [f"- {p['name']}: {p['geo_source']}" for p in places if p["id"] in hits]
AUDIT.write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"wrote {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB), {AUDIT.relative_to(ROOT)}")
print(f"outlines {sum(v == 'outline' for v in kinds.values())}, rough {sum(v == 'rough' for v in kinds.values())}, missing {len(missing)}")
if _moved:
    _moved.sort()
    print(f"roads moved to hexagon corners: half by under {_moved[len(_moved) // 2] * 1000:.0f} m, 95% by under {_moved[int(len(_moved) * 0.95)] * 1000:.0f} m")
