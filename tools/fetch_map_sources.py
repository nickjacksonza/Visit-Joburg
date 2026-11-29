#!/usr/bin/env python3
"""Fetch the open data the draft map is drawn from, once, and keep it in the repo.

    python3 tools/fetch_map_sources.py            # only places not yet in the cache
    python3 tools/fetch_map_sources.py --refresh  # fetch every place again
    python3 tools/fetch_map_sources.py --retry    # look again for places not found, using addresses (see below)
    python3 tools/fetch_map_sources.py --roads    # the ring road (N1 Western, N3 Eastern and N12 Southern Bypass) to src/map/source/roads.json
    python3 tools/fetch_map_sources.py --corner "Waterfall Avenue" "Athole Avenue"   # where two streets meet, for a place's geo
    python3 tools/fetch_map_sources.py --main-roads   # other freeways and the main roads to src/map/source/main_roads.json
    python3 tools/fetch_map_sources.py --ring     # the ring road's turnoffs and bridges to src/map/source/ring_details.json (run --roads first)

Looks up every area and attraction without a position (geo) in src/data/neighbourhoods.json and attractions.json with
OpenStreetMap's Nominatim search, plus the City of Johannesburg boundary, and saves the answers to
src/map/source/nominatim.json. It then fills in geo for the places it found, with geo_source "OpenStreetMap", skipping
matches that are too far away or that land on another place's point. Nominatim allows at most one request a
second, so a full run takes about four minutes. tools/make_map.py then builds the draft SVG from this file
without the network.

The data is © OpenStreetMap contributors, under the Open Database License (ODbL). Keep the credit line on the map,
and keep this file open if it is published.
"""
import json, math, sys, time, urllib.error, urllib.parse, urllib.request
import placesio
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src" / "map" / "source" / "nominatim.json"
API = "https://nominatim.openstreetmap.org/search"
AGENT = "visit-joburg-map-draft/0.1 (static site build tool)"
# Greater Johannesburg, west, north, east, south. Places in the city are looked up inside this box only.
VIEWBOX = "27.75,-25.90,28.30,-26.40"
AREA_CLASSES = {("place", t) for t in ("suburb", "neighbourhood", "quarter", "town", "village", "hamlet", "city_block", "locality", "city")} | {("boundary", "administrative")}
EXTRA = {"_city": ("City of Johannesburg Metropolitan Municipality", None)}


def search(q, bounded=True, **extra):
    params = {"q": q, "format": "jsonv2", "polygon_geojson": 1, "polygon_threshold": 0.0002, "limit": 8, "countrycodes": "za"}
    if bounded:
        params.update({"viewbox": VIEWBOX, "bounded": 1})
    params.update(extra)  # a road can narrow the box
    req = urllib.request.Request(f"{API}?{urllib.parse.urlencode(params)}", headers={"User-Agent": AGENT})
    for wait in (30, 60, 120, None):  # Nominatim answers 429 or 629 when asked too often: back off and try again
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code not in (429, 629) or wait is None:
                raise
            time.sleep(wait)


def pick(results, kind):
    """For an area, prefer a suburb-like place with an outline, then any suburb-like place. For an attraction, the first hit."""
    if kind == "area":
        areas = [r for r in results if (r["category"], r["type"]) in AREA_CLASSES]
        with_shape = [r for r in areas if r["geojson"]["type"] in ("Polygon", "MultiPolygon")]
        return (with_shape or areas or [None])[0]
    return results[0] if results else None


ADDRESS_KEYS = ("suburb", "quarter", "neighbourhood", "city_district", "town", "village", "hamlet")


def by_address(name, bounded):
    """Many suburbs are not mapped as places, only named in the addresses of things inside them. Take the middle point
    (median) of up to 20 such addresses as a rough centre, and mark it as approximate."""
    res = search(f"{name}, Johannesburg" if bounded else name, bounded, addressdetails=1, limit=20)
    pts = [(float(r["lat"]), float(r["lon"])) for r in res
           if any((r.get("address") or {}).get(k, "").lower() == name.lower() for k in ADDRESS_KEYS)]
    if not pts:
        return None
    lats, lngs = sorted(p[0] for p in pts), sorted(p[1] for p in pts)
    lat, lng = lats[len(lats) // 2], lngs[len(lngs) // 2]
    return {"found": True, "approx": True, "name": name, "display_name": f"median of {len(pts)} addresses in {name}", "osm": None,
            "class": "address", "type": "median", "lat": lat, "lng": lng, "geojson": {"type": "Point", "coordinates": [lng, lat]}}


def keep(r, q):
    if not r:
        return {"query": q, "found": False}
    return {"query": q, "found": True, "name": r.get("name"), "display_name": r["display_name"], "osm": f'{r["osm_type"]}/{r["osm_id"]}',
            "class": r["category"], "type": r["type"], "lat": float(r["lat"]), "lng": float(r["lon"]), "geojson": r["geojson"]}


RING = {"n1": ("N1", "Western Bypass"), "n3": ("N3", "Eastern Bypass"), "n12": ("N12", "Southern Bypass")}
# Other roads drawn on the map: (id, label on the map, name in OpenStreetMap, kind). Freeways are drawn thicker than main roads.
OTHER_ROADS = [
    ("ben-schoeman", "N1", "Ben Schoeman Highway", "freeway"),
    ("m1", "M1", "M1", "freeway"),
    ("m2", "M2", "M2", "freeway"),
    ("r21", "R21", "R21", "freeway"),
    ("winnie-mandela", "Winnie Mandela Dr", "Winnie Mandela Drive", "main"),
    ("jan-smuts", "Jan Smuts Ave", "Jan Smuts Avenue", "main"),
    ("bram-fischer", "Bram Fischer Dr", "Bram Fischer Drive", "main"),
    ("louis-botha", "Louis Botha Ave", "Louis Botha Avenue", "main"),
    ("ontdekkers", "Ontdekkers Rd", "Ontdekkers Road", "main"),
    ("malibongwe", "Malibongwe Dr", "Malibongwe Drive", "main"),
    ("rivonia", "Rivonia Rd", "Rivonia Road", "main"),
    ("beyers-naude", "Beyers Naudé Dr", "Beyers Naudé Drive", "main"),
    ("oxford", "Oxford Rd", "Oxford Road", "main"),
    ("empire", "Empire Rd", "Empire Road", "main"),
    ("main-reef", "Main Reef Rd", "Main Reef Road", "main"),
    ("witkoppen", "Witkoppen Rd", "Witkoppen Road", "main"),
    ("katherine", "Katherine St", "Katherine Street", "main"),
    ("hendrik-potgieter", "Hendrik Potgieter Rd", "Hendrik Potgieter Road", "main"),
    ("marlboro", "Marlboro Dr", "Marlboro Drive", "main"),
    ("linksfield", "Linksfield Rd", "Linksfield Road", "main"),
    ("chris-hani", "Chris Hani Rd", "Chris Hani Road", "main"),
    ("joe-slovo", "Joe Slovo Dr", "Joe Slovo Drive", "main"),
    # Streets: thinner, for the Central and Soweto views. A common name is searched only inside its own box
    # (west, south, east, north), so a Main Street elsewhere is not picked up.
    ("commissioner", "Commissioner St", "Commissioner Street", "street", "27.95,-26.23,28.12,-26.18"),
    ("main-street", "Main St", "Main Street", "street", "28.02,-26.215,28.07,-26.195"),
    ("kerk", "Kerk St", "Kerk Street", "street", "28.02,-26.215,28.07,-26.19"),
    ("albertina-sisulu", "Albertina Sisulu Rd", "Albertina Sisulu Road", "street", "27.95,-26.23,28.12,-26.18"),
    ("smit", "Smit St", "Smit Street", "street", "28.01,-26.20,28.07,-26.18"),
    ("vilakazi", "Vilakazi St", "Vilakazi Street", "street", "27.88,-26.25,27.93,-26.225"),
]
MAIN_TYPES = {"motorway", "trunk", "primary", "secondary", "tertiary", "motorway_link", "trunk_link", "primary_link"}


def fetch_named(name, types, max_pages=25, box=None):
    """Every road segment with this exact name (or ref), paging past Nominatim's 50-result limit. A short name such as
    R21 also matches many unrelated places, so paging stops after max_pages."""
    seen, lines, ids = [], [], []
    for _ in range(max_pages):
        extra = {"exclude_place_ids": ",".join(seen)} if seen else {}
        if box:
            extra["viewbox"] = box
        res = search(name, True, limit=50, extratags=1, **extra)
        new = [r for r in res if str(r["place_id"]) not in seen]
        if not new:
            break
        for r in new:
            seen.append(str(r["place_id"]))
            ref = ((r.get("extratags") or {}).get("ref") or "").split(";")
            if r["category"] == "highway" and r["type"] in types and r["geojson"]["type"] in ("LineString", "MultiLineString") and (r.get("name") == name or name in ref):
                lines.append(r["geojson"])
                if r["osm_type"] == "way":
                    ids.append(r["osm_id"])
        time.sleep(2)
    return lines, ids


def fetch_other_roads():
    """Saves after each road and skips roads already in the file, so a stopped run picks up where it left off."""
    path = OUT.parent / "main_roads.json"
    out = json.loads(path.read_text(encoding="utf-8")) if path.exists() and "--refresh" not in sys.argv else {}
    for key, label, name, kind, *box in OTHER_ROADS:
        if key in out:
            continue
        types = {"motorway", "trunk"} if kind == "freeway" else MAIN_TYPES | ({"residential", "unclassified", "living_street", "pedestrian"} if kind == "street" else set())
        lines, ids = fetch_named(name, types, box=box[0] if box else None)
        out[key] = {"label": label, "name": name, "kind": kind, "ways": ids, "segments": lines}
        path.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"  {label} ({name}): {len(lines)} segments", flush=True)
    print(f"wrote {path.relative_to(ROOT)}")


def fill_roads():
    """Roads fetched by name alone come back with gaps: Nominatim lists only the best matches for a search, so a long road
    loses its middle. Search each road again in small tiles (about 2.7 km) along the pieces already saved and a tile beyond
    each end, keep any way not already saved, and repeat until a pass finds nothing new. Saves after each road. Run it with
    --fill-roads; --fill-roads=key,key limits it to some roads."""
    from shapely.geometry import shape, Point
    from shapely.strtree import STRtree
    path = OUT.parent / "main_roads.json"
    out = json.loads(path.read_text(encoding="utf-8"))
    only = next((a.split("=", 1)[1].split(",") for a in sys.argv if a.startswith("--fill-roads=")), None)
    T = 0.025  # tile size in degrees
    for key, label, name, kind, *box in OTHER_ROADS:
        if key not in out or (only and key not in only):
            continue
        types = {"motorway", "trunk"} if kind == "freeway" else MAIN_TYPES | ({"residential", "unclassified", "living_street", "pedestrian"} if kind == "street" else set())
        have, done, total = set(out[key].get("ways", [])), set(), 0
        for _pass in range(4):
            geoms = [shape(g) for g in out[key]["segments"]]
            if not geoms:
                break
            tree = STRtree(geoms)
            x0, y0 = min(g.bounds[0] for g in geoms), min(g.bounds[1] for g in geoms)
            x1, y1 = max(g.bounds[2] for g in geoms), max(g.bounds[3] for g in geoms)
            tiles = []
            for i in range(int((x0 - 0.04) / T) - 1, int((x1 + 0.04) / T) + 2):
                for j in range(int((y0 - 0.04) / T) - 1, int((y1 + 0.04) / T) + 2):
                    if (i, j) in done:
                        continue
                    c = Point((i + 0.5) * T, (j + 0.5) * T)
                    if len(tree.query(c.buffer(0.03))) and any(g.distance(c) < 0.03 for g in (geoms[k] for k in tree.query(c.buffer(0.03)))):
                        tiles.append((i, j))
            added = 0
            for i, j in tiles:
                done.add((i, j))
                vb = f"{i * T:.4f},{(j + 1) * T:.4f},{(i + 1) * T:.4f},{j * T:.4f}"
                seen = []
                for _ in range(3):
                    extra = {"exclude_place_ids": ",".join(seen)} if seen else {}
                    res = search(name, True, limit=50, extratags=1, viewbox=vb, **extra)
                    new = [r for r in res if str(r["place_id"]) not in seen]
                    for r in new:
                        seen.append(str(r["place_id"]))
                        ref = ((r.get("extratags") or {}).get("ref") or "").split(";")
                        if (r["category"] == "highway" and r["type"] in types and r["geojson"]["type"] in ("LineString", "MultiLineString")
                                and (r.get("name") == name or name in ref) and (r["osm_type"] != "way" or r["osm_id"] not in have)):
                            out[key]["segments"].append(r["geojson"])
                            if r["osm_type"] == "way":
                                have.add(r["osm_id"])
                                out[key]["ways"].append(r["osm_id"])
                            added += 1
                    time.sleep(1.2)
                    if len(res) < 50 or not new:
                        break
            total += added
            if not added:
                break
        path.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
        print(f"  {label} ({name}): +{total} segments", flush=True)
    print(f"wrote {path.relative_to(ROOT)}")


def fetch_roads():
    """Every motorway segment named after each bypass, paging past Nominatim's 50-result limit."""
    out = {}
    for key, (number, name) in RING.items():
        seen, lines, ids = [], [], []
        while True:
            extra = {"exclude_place_ids": ",".join(seen)} if seen else {}
            res = search(name, True, limit=50, **extra)
            new = [r for r in res if str(r["place_id"]) not in seen]
            if not new:
                break
            for r in new:
                seen.append(str(r["place_id"]))
                if r["category"] == "highway" and r["geojson"]["type"] in ("LineString", "MultiLineString") and r.get("name") == name:
                    lines.append(r["geojson"])
                    if r["osm_type"] == "way":
                        ids.append(r["osm_id"])
            time.sleep(1.1)
        out[key] = {"number": number, "name": name, "ways": ids, "segments": lines}
        print(f"  {number} {name}: {len(lines)} segments")
    path = OUT.parent / "roads.json"
    path.write_text(json.dumps(out, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}")


OSM_API = "https://api.openstreetmap.org/api/0.6"


def osm_get(kind, ids):
    """Fetch OSM elements in batches from the main API (ways or nodes), politely, one request a second."""
    out = []
    step = 100 if kind == "ways" else 250
    for i in range(0, len(ids), step):
        url = f"{OSM_API}/{kind}.json?{kind}={','.join(map(str, ids[i:i + step]))}"
        req = urllib.request.Request(url, headers={"User-Agent": AGENT})
        with urllib.request.urlopen(req, timeout=90) as r:
            out += json.load(r)["elements"]
        time.sleep(1.0)
    return out


def fetch_ring():
    """Turnoffs (motorway junction points, with the road's name and exit number) and bridges on the ring road."""
    roads = json.loads((OUT.parent / "roads.json").read_text(encoding="utf-8"))
    way_road = {w: k for k, r in roads.items() for w in r["ways"]}
    ways = osm_get("ways", sorted(way_road))
    node_ids = sorted({n for w in ways for n in w.get("nodes", [])})
    print(f"  {len(ways)} ways, {len(node_ids)} points")
    nodes = {n["id"]: n for n in osm_get("nodes", node_ids)}
    road_of_node = {}
    for w in ways:
        for n in w.get("nodes", []):
            road_of_node.setdefault(n, way_road[w["id"]])
    junctions = [{"road": road_of_node[n["id"]], "name": n["tags"].get("name") or n["tags"].get("exit_to") or "", "ref": n["tags"].get("ref", ""),
                  "lat": n["lat"], "lng": n["lon"], "osm": f'node/{n["id"]}'}
                 for n in nodes.values() if n.get("tags", {}).get("highway") == "motorway_junction"]
    bridges = []
    for w in ways:
        tags = w.get("tags", {})
        if tags.get("bridge") in (None, "no"):
            continue
        pts = [nodes[n] for n in w.get("nodes", []) if n in nodes]
        if not pts:
            continue
        mid = pts[len(pts) // 2]
        bridges.append({"road": way_road[w["id"]], "name": tags.get("bridge:name") or tags.get("name", ""), "kind": tags.get("bridge"),
                        "lat": mid["lat"], "lng": mid["lon"], "osm": f'way/{w["id"]}'})
    path = OUT.parent / "ring_details.json"
    path.write_text(json.dumps({"junctions": junctions, "bridges": bridges}, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)}: {len(junctions)} junction points, {len(bridges)} bridge segments")


def corner(a, b):
    """Where two streets meet, from OpenStreetMap: prints the corner to put in neighbourhoods.json as a place's geo.
    For a suburb the search can't place, the owner names a corner near its middle."""
    from shapely.geometry import shape
    from shapely.ops import unary_union, nearest_points
    lines = []
    for name in (a, b):
        res = [r for r in search(name, True, limit=40) if r["category"] == "highway" and r["geojson"]["type"] in ("LineString", "MultiLineString")]
        if not res:
            raise SystemExit(f"no street called {name} inside the city")
        lines.append(unary_union([shape(r["geojson"]) for r in res]))
        time.sleep(1.1)
    p, q = nearest_points(*lines)
    gap = p.distance(q) * 101000  # degrees to metres, near enough at this latitude
    if gap > 80:
        raise SystemExit(f"{a} and {b} come no closer than {gap:.0f} m: check the names")
    print(json.dumps({"lat": round((p.y + q.y) / 2, 4), "lng": round((p.x + q.x) / 2, 4)}), f"(the streets meet within {gap:.0f} m)")


def main():
    if "--corner" in sys.argv:
        i = sys.argv.index("--corner")
        return corner(sys.argv[i + 1], sys.argv[i + 2])
    if any(a.startswith("--fill-roads") for a in sys.argv):
        return fill_roads()
    if "--roads" in sys.argv:
        return fetch_roads()
    if "--main-roads" in sys.argv:
        return fetch_other_roads()
    if "--ring" in sys.argv:
        return fetch_ring()
    pdata, adata = placesio.load()
    cache = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() and "--refresh" not in sys.argv else {}
    jobs = [(pid, q, None) for pid, (q, _) in EXTRA.items()]
    places = [dict(p, kind="area") for p in pdata["places"]] + [dict(x, kind="attraction") for x in adata["attractions"]]
    for p in places:
        if p.get("geo") or p.get("map") is False:  # already placed, or not drawn as itself
            continue
        outside = p["region"] == "outlying"
        q = p["name"] if outside or p["kind"] == "attraction" else f'{p["name"]}, Johannesburg'
        jobs.append((p["id"], q, p))
    retry = "--retry" in sys.argv
    todo = [j for j in jobs if j[0] not in cache or (retry and not cache[j[0]].get("found"))]
    print(f"{len(todo)} to fetch, {len(jobs) - len(todo)} cached")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    for n, (pid, q, p) in enumerate(todo, 1):
        kind = p["kind"] if p else "area"
        bounded = not (p and p["region"] == "outlying") and pid != "_city"
        try:
            res = search(q, bounded)
            if not pick(res, kind) and p and p["kind"] == "area":  # some suburbs sit just outside the city's name
                time.sleep(1.1)
                q = f'{p["name"]}, Gauteng'
                res = search(q, bounded)
            cache[pid] = keep(pick(res, kind), q)
            if retry and not cache[pid]["found"] and p:
                time.sleep(1.1)
                cache[pid] = by_address(p["name"], bounded) or cache[pid]
        except Exception as e:  # keep going; a failed place is fetched again on the next run
            print(f"  {pid}: {e}")
        if n % 20 == 0:
            OUT.write_text(json.dumps(cache, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"  {n}/{len(todo)}")
        time.sleep(1.1)
    OUT.write_text(json.dumps(cache, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    found = [k for k, v in cache.items() if v.get("found")]
    print(f"approximate (from addresses): {sum(1 for v in cache.values() if v.get('approx'))}")
    shaped = [k for k in found if cache[k]["geojson"]["type"] in ("Polygon", "MultiPolygon")]
    print(f"done: {len(found)} found, {len(shaped)} with an outline, {len(cache) - len(found)} not found")
    apply(pdata, adata, cache)


def apply(pdata, adata, cache):
    """Fill in geo for places without one, from the search answers, and record the source. A match too far from the
    city centre (40 km, or 80 km for places outside the city) is the same name somewhere else, and a match on the very
    point of a place already placed is the search mistaking one name for another: both are skipped."""
    site = json.loads((ROOT / "src" / "data" / "site.json").read_text(encoding="utf-8"))
    cbd = site["city"]
    every = pdata["places"] + adata["attractions"]
    taken = {(round(p["geo"]["lat"], 4), round(p["geo"]["lng"], 4)) for p in every if p.get("geo")}
    added, skipped = [], []
    for p in every:
        h = cache.get(p["id"], {})
        if p.get("geo") or p.get("map") is False or not h.get("found"):
            continue
        far = math.hypot((h["lng"] - cbd["lng"]) * 100, (h["lat"] - cbd["lat"]) * 111) > (80 if p["region"] == "outlying" else 40)
        k = (round(h["lat"], 4), round(h["lng"], 4))
        if far or k in taken or h.get("approx"):
            skipped.append(p["name"])
            continue
        p["geo"], p["geo_source"] = {"lat": k[0], "lng": k[1]}, "OpenStreetMap"
        taken.add(k)
        added.append(p["name"])
    placesio.save(pdata, adata)
    print(f"placed {len(added)}: {', '.join(added) or 'none'}")
    if skipped:
        print(f"not placed (too far, or on another place's point, or only approximate): {', '.join(skipped)}")


if __name__ == "__main__":
    main()
