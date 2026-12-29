#!/usr/bin/env python3
"""The Braamfontein Spruit Trail for the home-page map.

    python3 tools/trail.py       # needs the network; the site build does not

Fetches the paths, parks and dams along the Braamfontein Spruit from OpenStreetMap, joins the stretches mapped as the
trail into one line between the points in LEGS (staying on the named trail and other paths where it can, on quiet
streets where it can't), and writes src/map/source/trail.json: the lines and the parks they pass, in longitude and
latitude. build.py calls web() to draw them on the map's grid, so they stay lined up after make_map.py runs.

The order of places follows what Jozi Trails says about its network (https://jozitrails.co.za/map/). The line itself
comes from OpenStreetMap: never trace it from their map or anyone else's.
"""
import heapq, json, math, re, sys, time, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import closeups  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "map" / "source" / "trail.json"
AGENT = "visit-joburg-map/0.1 (static site build tool)"
KX, KY = 99.95, 110.77   # km in a degree of longitude and latitude at Johannesburg
TILE = 0.012
# Points on the way (latitude, longitude). A loop leaves the main line and comes back to it.
LEGS = [
    ("main", "Albert's Farm to the N1 past Rivonia", [(-26.1607, 27.9700), (-26.1464, 28.0032), (-26.1301, 28.0159), (-26.0828, 28.0269), (-26.0466, 28.0490), (-26.0324, 28.0595)]),
    ("emmarentia", "Emmarentia loop", [(-26.1464, 28.0032), (-26.1600, 28.0045), (-26.1597, 27.9975), (-26.1490, 28.0000), (-26.1464, 28.0032)]),
    ("delta", "Delta Park loop", [(-26.1301, 28.0159), (-26.1302, 28.0027), (-26.1235, 28.0075), (-26.1215, 28.0165)]),
]
LABELS = {"Albert's Farm": ("Albert's Farm", "end"), "Delta Park": ("Delta Park", "end"), "Johannesburg Botanical Gardens": ("Botanical Garden", "start")}
COST = {"path": 1.3, "cycleway": 1.2, "track": 1.4, "footway": 1.6, "bridleway": 1.6, "pedestrian": 2, "living_street": 3,
        "residential": 3, "service": 3.5, "unclassified": 3.5, "tertiary": 4, "secondary": 6, "primary": 8}
NAMED = re.compile(r"Braa\w+ ?spruit", re.I)   # the name is spelt several ways in OpenStreetMap


def km(a, b):
    return math.hypot((a[0] - b[0]) * KX, (a[1] - b[1]) * KY)


def fetch():
    tiles = set()
    for _, _, pts in LEGS:
        for (a, b), (c, d) in zip(pts, pts[1:]):
            for i in range(21):
                la, lo = a + (c - a) * i / 20, b + (d - b) * i / 20
                tiles |= {(math.floor((la + y) / TILE), math.floor((lo + x) / TILE)) for x in (-.007, 0, .007) for y in (-.005, 0, .005)}

    def get(t):
        url = "https://api.openstreetmap.org/api/0.6/map.json?bbox=" + ",".join(f"{v:.5f}" for v in (t[1] * TILE, t[0] * TILE, (t[1] + 1) * TILE, (t[0] + 1) * TILE))
        for tries in range(4):
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
                    return json.load(r)["elements"]
            except OSError:
                time.sleep(3 * (tries + 1))
        raise SystemExit(f"could not fetch {url}")

    print(f"  fetching {len(tiles)} squares", flush=True)
    nodes, ways, rels = {}, {}, {}
    with ThreadPoolExecutor(2) as pool:
        for els in pool.map(get, sorted(tiles)):
            for x in els:
                if x["type"] == "node":
                    nodes[x["id"]] = (x["lon"], x["lat"])
                else:
                    (ways if x["type"] == "way" else rels)[x["id"]] = x

    graph = defaultdict(dict)
    for w in ways.values():
        t = w.get("tags", {})
        kind = t.get("highway")
        if kind not in COST or t.get("bicycle") == "no" or t.get("access") in ("private", "no") or t.get("service") in ("driveway", "parking_aisle"):
            continue
        named = bool(NAMED.search(t.get("name", ""))) or t.get("route") == "mtb"
        for a, b in zip(w["nodes"], w["nodes"][1:]):
            if a in nodes and b in nodes:
                d = km(nodes[a], nodes[b])
                graph[a][b] = graph[b][a] = (d * (1 if named else COST[kind]), d, "trail" if named else "path" if COST[kind] <= 2 else "street")
    start = min(graph, key=lambda n: km(nodes[n], LEGS[0][2][0][::-1]))
    joined, todo = {start}, [start]
    while todo:
        for v in graph[todo.pop()]:
            if v not in joined:
                joined.add(v)
                todo.append(v)

    used = set()

    def route(a, b):
        cost, back, queue = {a: 0}, {}, [(0, a)]
        while queue:
            d, u = heapq.heappop(queue)
            if u == b:
                break
            if d > cost[u]:
                continue
            for v, (c, _, _) in graph[u].items():
                c = d + c * (5 if frozenset((u, v)) in used else 1)   # a loop should not go back the way it came
                if c < cost.get(v, math.inf):
                    cost[v], back[v] = c, u
                    heapq.heappush(queue, (c, v))
        out = [b]
        while out[-1] != a:
            out.append(back[out[-1]])
        return out[::-1]

    lines, seen = [], defaultdict(float)
    for id_, name, pts in LEGS:
        stops = [min(joined, key=lambda n: km(nodes[n], p[::-1])) for p in pts]
        ids = [stops[0]]
        for a, b in zip(stops, stops[1:]):
            leg = route(a, b)
            ids += leg[1:]
            for u, v in zip(leg, leg[1:]):
                if frozenset((u, v)) not in used:
                    seen[graph[u][v][2]] += graph[u][v][1]
                used.add(frozenset((u, v)))
        lines.append({"id": id_, "name": name, "ids": ids})
    on = [nodes[n] for l in lines for n in l["ids"]]

    def ring(ids):
        return [nodes[n] for n in ids if n in nodes]

    parks = []
    shapes = [(w.get("tags", {}), ring(w["nodes"])) for w in ways.values() if w["nodes"][0] == w["nodes"][-1]]
    for r in rels.values():
        if r.get("tags", {}).get("leisure") in ("park", "nature_reserve"):
            shapes += [(r["tags"], ring(ids)) for ids in join([ways[m["ref"]]["nodes"] for m in r["members"] if m["type"] == "way" and m.get("role") == "outer" and m["ref"] in ways])]
    for t, g in shapes:
        green = t.get("leisure") in ("park", "nature_reserve", "garden", "dog_park") or t.get("landuse") in ("recreation_ground", "village_green")
        if len(g) < 4 or not green:
            continue
        near = any(abs(p[0] - q[0]) < .0006 and abs(p[1] - q[1]) < .0006 for p in g for q in on) or any(inside(q, g) for q in on[::5])
        if near:
            parks.append({"name": t.get("name", ""), "ha": round(area(g) * 100, 1), "pts": pack(g, 4)})
    parks.sort(key=lambda p: (-p["ha"], p["name"]))
    total = sum(seen.values())
    doc = {"km": round(total, 1), "lines": [{"id": l["id"], "name": l["name"], "pts": pack([nodes[n] for n in l["ids"]], 3)} for l in lines], "parks": parks}
    SOURCE.write_text('{\n  "km": %s,\n' % doc["km"] + ",\n".join(f'  "{k}": [\n' + ",\n".join("    " + json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in doc[k]) + "\n  ]" for k in ("lines", "parks")) + "\n}\n", encoding="utf-8")
    print(f"wrote {SOURCE.relative_to(ROOT)}: {total:.1f} km (" + ", ".join(f"{v:.1f} km {k}" for k, v in seen.items()) + f"), {len(parks)} parks: " + ", ".join(f'{p["name"] or "?"} {p["ha"]}' for p in parks[:14]))


def join(pieces):
    """Closed outlines from an edge mapped in several pieces."""
    pieces, out = [list(p) for p in pieces], []
    while pieces:
        g = pieces.pop()
        while g[0] != g[-1]:
            n = next((p for p in pieces if g[-1] in (p[0], p[-1])), None)
            if n is None:
                break
            pieces.remove(n)
            g += (n if n[0] == g[-1] else n[::-1])[1:]
        if g[0] == g[-1]:
            out.append(g)
    return out


def area(g):
    return abs(sum((a[0] * b[1] - b[0] * a[1]) for a, b in zip(g, g[1:] + g[:1]))) / 2 * KX * KY


def inside(p, g):
    hit = False
    for (x1, y1), (x2, y2) in zip(g, g[1:] + g[:1]):
        if (y1 > p[1]) != (y2 > p[1]) and p[0] < (x2 - x1) * (p[1] - y1) / (y2 - y1) + x1:
            hit = not hit
    return hit


def pack(g, metres):
    """Fewer points (within a few metres of the true line), to five decimals (about 1 m)."""
    flat = [(x * KX * 1000, y * KY * 1000) for x, y in g]
    half = len(flat) // 2   # cut in two, so a closed shape keeps its far side
    slim = closeups.simplify(flat[:half + 1], metres)[:-1] + closeups.simplify(flat[half:], metres)
    return [[round(x / KX / 1000, 5), round(y / KY / 1000, 5)] for x, y in slim]


def web(p):
    """For the site: SVG paths on the map's grid (p is the projection), and a label point for each large named park."""
    doc = json.loads(SOURCE.read_text(encoding="utf-8"))

    def at(q):
        return ((q[0] - p["lng0"]) * p["kx"] - p["ox"]) * 10, (-(q[1] - p["lat0"]) * p["ky"] - p["oy"]) * 10

    def d(pts):
        return "M" + "L".join(f"{x:.2f} {y:.2f}" for x, y in map(at, pts))

    names = []   # beside the park, clear of the line: x, y, name, which side of the point the text sits
    for k in doc["parks"]:
        if k["name"] in LABELS:
            xy = [at(q) for q in k["pts"]]
            left, right = min(x for x, _ in xy), max(x for x, _ in xy)
            top, foot = min(y for _, y in xy), max(y for _, y in xy)
            text, side = LABELS[k["name"]]
            names.append((left if side == "end" else right, (top + foot) / 2 if side == "end" else foot, text, side))
    return {"km": doc["km"], "line": "".join(d(l["pts"]) for l in doc["lines"]), "parks": "".join(d(k["pts"]) + "Z" for k in doc["parks"]), "names": names}


if __name__ == "__main__":
    fetch()
