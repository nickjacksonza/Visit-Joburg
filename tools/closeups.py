#!/usr/bin/env python3
"""Street close-ups: the real streets, buildings, parks and water of a few areas, shown when a visitor zooms right in.

    python3 tools/closeups.py town       # fetch one close-up from OpenStreetMap (needs the network)
    python3 tools/closeups.py            # fetch every close-up listed in src/data/map.json

The boxes (west, south, east, north) are in "closeups" in src/data/map.json. Fetching writes
src/map/source/streets-<id>.json. It keeps longitude and latitude, so a close-up still lines up after make_map.py moves
the map's grid. build.py calls web() to turn that file into docs/map/streets-<id>.json, in metres on the map's grid,
with one SVG path per layer. Standard library only. Data © OpenStreetMap contributors (ODbL).
"""
import json, math, sys, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
AGENT = "visit-joburg-map/0.1 (static site build tool)"
TILE = 0.0125    # degrees: small enough to stay under the API's limit of 50,000 points a request
STREETS = {"motorway": "s1", "trunk": "s1", "motorway_link": "s2", "trunk_link": "s2", "primary": "s2", "secondary": "s2",
           "primary_link": "s3", "secondary_link": "s3", "tertiary": "s3", "tertiary_link": "s4", "residential": "s4",
           "unclassified": "s4", "living_street": "s4", "pedestrian": "s4", "service": "s5"}
LAYERS = ("park", "water", "building", "s5", "s4", "s3", "s2", "s1")   # bottom to top
PARKS = {("leisure", v) for v in ("park", "garden", "nature_reserve", "golf_course", "pitch")} | {("landuse", v) for v in ("recreation_ground", "grass", "cemetery")}
NAME_PX = 11     # street names print at this size on screen (css/styles.css, .sn)
TIERS = (("n1", 20, ("s1", "s2", "s3")), ("n2", 45, ("s4",)), ("n3", 90, ("s4", "s5")))  # class, screen pixels per 100 m, streets it adds


def path_of(cid):
    return ROOT / "src" / "map" / "source" / f"streets-{cid}.json"


def simplify(pts, tol):
    """Douglas-Peucker, on points in metres."""
    if len(pts) < 3:
        return pts
    (ax, ay), (bx, by) = pts[0], pts[-1]
    dx, dy, n = bx - ax, by - ay, math.hypot(bx - ax, by - ay)
    far, at = 0, 0
    for i in range(1, len(pts) - 1):
        px, py = pts[i]
        d = abs(dy * (px - ax) - dx * (py - ay)) / n if n else math.hypot(px - ax, py - ay)
        if d > far:
            far, at = d, i
    if far <= tol:
        return [pts[0], pts[-1]]
    return simplify(pts[:at + 1], tol)[:-1] + simplify(pts[at:], tol)


def layer_of(tags):
    if tags.get("building", "no") != "no":
        return "building"
    if tags.get("natural") == "water" or tags.get("waterway") == "riverbank":
        return "water"
    if any(tags.get(k) == v for k, v in PARKS):
        return "park"
    if tags.get("highway") == "service" and tags.get("service") in ("parking_aisle", "driveway", "drive-through"):
        return None
    return STREETS.get(tags.get("highway")) if tags.get("tunnel") != "yes" else None


def fetch(spec):
    w, s, e, n = spec["bbox"]
    nodes, ways, rels = {}, {}, {}
    cols, rows = math.ceil((e - w) / TILE - 1e-9), math.ceil((n - s) / TILE - 1e-9)
    for i in range(cols):
        for j in range(rows):
            box = (w + i * TILE, s + j * TILE, min(e, w + (i + 1) * TILE), min(n, s + (j + 1) * TILE))
            url = "https://api.openstreetmap.org/api/0.6/map.json?bbox=" + ",".join(f"{v:.5f}" for v in box)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=180) as r:
                for x in json.load(r)["elements"]:
                    if x["type"] == "node":
                        nodes[x["id"]] = (x["lon"], x["lat"])
                    else:
                        (ways if x["type"] == "way" else rels)[x["id"]] = x
            print(f"  {spec['id']}: square {i * rows + j + 1} of {cols * rows}", flush=True)
            time.sleep(1.5)
    items = [(layer_of(x.get("tags", {})), x.get("tags", {}).get("name", ""), x["nodes"]) for x in ways.values()]
    for r in rels.values():  # buildings and parks with holes: keep the outer edges
        layer = layer_of(r.get("tags", {}))
        if layer in ("building", "park", "water"):
            items += [(layer, "", ways[m["ref"]]["nodes"]) for m in r["members"] if m["type"] == "way" and m.get("role") == "outer" and m["ref"] in ways]
    mx, my = 111320 * math.cos(math.radians((s + n) / 2)), 110570
    out = {k: [] for k in LAYERS}
    for layer, name, ids in items:
        pts = [((nodes[i][0] - w) * mx, (nodes[i][1] - s) * my) for i in ids if i in nodes]
        area = layer in ("park", "water", "building")
        if not layer or len(pts) < (4 if area else 2) or (area and ids[0] != ids[-1] and layer != "park"):
            continue
        if max(p[0] for p in pts) < 0 or min(p[0] for p in pts) > (e - w) * mx or max(p[1] for p in pts) < 0 or min(p[1] for p in pts) > (n - s) * my:
            continue
        half = len(pts) // 2  # a closed shape is cut in two so its ends are not one point
        pts = simplify(pts[:half + 1], 1.2)[:-1] + simplify(pts[half:], 1.2) if area else simplify(pts, 1.5)
        # whole hundred-thousandths of a degree (about 1 m) from the box's south-west corner
        out[layer].append([name if not area else "", [round(v) for x, y in pts for v in (x / mx * 1e5, y / my * 1e5)]])
    for rows_ in out.values():
        rows_.sort(key=lambda r: (r[0], r[1]))
    body = ",\n".join(f'  {json.dumps(k)}: [\n' + ",\n".join("    " + json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in v) + "\n  ]" for k, v in out.items())
    path_of(spec["id"]).write_text('{\n  "bbox": ' + json.dumps(spec["bbox"]) + ",\n" + body + "\n}\n", encoding="utf-8")
    print(f"wrote {path_of(spec['id']).relative_to(ROOT)}: " + ", ".join(f"{len(v)} {k}" for k, v in out.items()))


def names(lines):
    """Where each street name goes. Three sets, for closer and closer views; a name is placed only where it fits along
    its street and clears the names already there. Returns [x, y, angle, class, name] in metres on the map's grid."""
    placed, grid = [], {}
    for cls, px, layers in TIERS:
        m = 100 / px  # metres per screen pixel at this set's first zoom
        rows = []
        for layer in layers:
            for name, pts in lines[layer]:
                if name:
                    rows.append((layer, -sum(math.dist(a, b) for a, b in zip(pts, pts[1:])), name, pts))
        for layer, neg, name, pts in sorted(rows, key=lambda r: (r[0], r[1], r[2])):
            length, wide = -neg, len(name) * NAME_PX * 0.56 * m
            if length < wide * 1.05:
                continue
            def at(t):
                for a, b in zip(pts, pts[1:]):
                    d = math.dist(a, b)
                    if t <= d and d:
                        return a[0] + (b[0] - a[0]) * t / d, a[1] + (b[1] - a[1]) * t / d
                    t -= d
                return pts[-1]
            a, b = at((length - wide) / 2), at((length + wide) / 2)
            if math.dist(a, b) < wide * 0.96:  # the street bends too much here for a straight name
                continue
            if b[0] < a[0]:
                a, b = b, a
            x, y, r = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2, NAME_PX * 0.75 * m
            spots = [(a[0] + (b[0] - a[0]) * i / 8, a[1] + (b[1] - a[1]) * i / 8) for i in range(9)]
            cell = lambda p: (int(p[0] // 400), int(p[1] // 400))
            near = {q for p in spots for i in (-1, 0, 1) for j in (-1, 0, 1) for q in grid.get((cell(p)[0] + i, cell(p)[1] + j), ())}
            if any(math.dist(p, q[:2]) < r + q[2] * m for p in spots for q in near):
                continue
            if any(q[4] == name and math.dist((x, y), q[:2]) < 420 * m for q in placed):
                continue
            placed.append((x, y, math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])), cls, name))
            for p in spots:
                grid.setdefault(cell(p), []).append((p[0], p[1], NAME_PX * 0.75))
    return [[round(x), round(y), round(a, 1), c, n] for x, y, a, c, n in placed]


def web(spec, proj):
    """A close-up for the site: its box in map units, one path per layer in metres, and the street names."""
    src = json.loads(path_of(spec["id"]).read_text(encoding="utf-8"))
    w, s, e, n = src["bbox"]
    X = lambda lng: ((lng - proj["lng0"]) * proj["kx"] - proj["ox"]) * 1000
    Y = lambda lat: (-(lat - proj["lat0"]) * proj["ky"] - proj["oy"]) * 1000
    lines, paths = {}, {}
    for layer in LAYERS:
        lines[layer] = [(name, [(X(w + c[i] / 1e5), Y(s + c[i + 1] / 1e5)) for i in range(0, len(c), 2)]) for name, c in src[layer]]
        d = []
        for _, pts in lines[layer]:
            q = [(round(x), round(y)) for x, y in pts]
            q = [p for i, p in enumerate(q) if i == 0 or p != q[i - 1]]
            if len(q) < 2:
                continue
            closed = layer in ("park", "water", "building")
            if closed and q[0] == q[-1]:
                q.pop()
            d.append(f"M{q[0][0]} {q[0][1]}l" + " ".join(f"{b[0] - a[0]} {b[1] - a[1]}" for a, b in zip(q, q[1:])) + ("z" if closed else ""))
        paths[layer] = "".join(d).replace(" -", "-")
    return {"box": box(spec, proj), "layers": [[k, paths[k]] for k in LAYERS if paths[k]], "names": names(lines)}


def box(spec, proj):
    """x, y, width and height in map units (10 per km)."""
    w, s, e, n = spec["bbox"]
    x = lambda lng: ((lng - proj["lng0"]) * proj["kx"] - proj["ox"]) * 10
    y = lambda lat: (-(lat - proj["lat0"]) * proj["ky"] - proj["oy"]) * 10
    return [round(v, 2) for v in (x(w), y(n), x(e) - x(w), y(s) - y(n))]



def centre(spec, proj):
    """Where the view opens, in map units: "centre" (longitude, latitude) in map.json, or the middle of the box."""
    x, y, w, h = box(spec, proj)
    if "centre" not in spec:
        return [round(x + w / 2, 2), round(y + h / 2, 2)]
    lng, lat = spec["centre"]
    return box({"bbox": (lng, lat, lng, lat)}, proj)[:2]


if __name__ == "__main__":
    specs = json.loads((ROOT / "src" / "data" / "map.json").read_text(encoding="utf-8"))["closeups"]
    want = sys.argv[1:]
    if set(want) - {c["id"] for c in specs}:
        raise SystemExit(f"no such close-up; map.json has {[c['id'] for c in specs]}")
    for c in specs:
        if not want or c["id"] in want:
            fetch(c)
