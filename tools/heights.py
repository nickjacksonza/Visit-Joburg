#!/usr/bin/env python3
"""Ground heights for the "Hills and ridges" view of the home-page map.

    pip install rasterio numpy     # once; only fetching needs them, the site build does not
    python3 tools/heights.py       # needs the network

Reads the Copernicus GLO-30 height survey (one reading about every 30 m) for the box the hexagons cover, and writes
src/map/source/heights.json: a grid of heights in metres in longitude and latitude. build.py calls web() to turn that into docs/map/heights.json, one height per 420 m hexagon,
so the view still lines up after make_map.py runs. The survey measures the surface, treetops and roofs included, so the
grid takes the middle reading of each 200 m square, which leaves out single tall buildings.
"""
import json, math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "src" / "map" / "source" / "heights.json"
STEP = 0.002   # degrees, about 200 m
URL = "/vsicurl/https://copernicus-dem-30m.s3.amazonaws.com/{0}/{0}.tif"


def lnglat(u, v, p):
    """A point on the map's grid (10 units per km) as longitude and latitude."""
    return (u / 10 + p["ox"]) / p["kx"] + p["lng0"], -(v / 10 + p["oy"]) / p["ky"] + p["lat0"]


def fetch():
    import numpy as np, rasterio
    from rasterio.windows import from_bounds
    hx = json.loads((ROOT / "src" / "map" / "hexes.json").read_text(encoding="utf-8"))
    pts = [lnglat(x, y, hx["projection"]) for cs in hx["levels"]["region"]["areas"].values() for x, y in cs]
    west, north = min(p[0] for p in pts) - 0.01, max(p[1] for p in pts) + 0.01
    cols, rows = math.ceil((max(p[0] for p in pts) + 0.01 - west) / STEP), math.ceil((north - min(p[1] for p in pts) + 0.01) / STEP)
    tiles = {}

    def read(lng, lat, half):
        """Every reading within half a degree-width of a point."""
        key = (math.floor(lng), math.floor(lat))
        if key not in tiles:
            name = f"Copernicus_DSM_COG_10_S{-key[1]:02d}_00_E{key[0]:03d}_00_DEM"
            with rasterio.open(URL.format(name)) as d:
                box = (max(west - 0.01, key[0]), max(north - (rows + 5) * STEP, key[1]), min(west + (cols + 5) * STEP, key[0] + 1), min(north + 0.01, key[1] + 1))
                w = from_bounds(*box, d.transform).round_offsets().round_lengths()
                tiles[key] = (d.read(1, window=w), d.window_transform(w))
            print(f"  read {name}", flush=True)
        a, t = tiles[key]
        c0, r0 = ~t * (lng - half, lat + half)
        c1, r1 = ~t * (lng + half, lat - half)
        return a[max(0, int(r0)):max(1, math.ceil(r1)), max(0, int(c0)):max(1, math.ceil(c1))]

    grid = [[round(float(np.median(read(west + (i + 0.5) * STEP, north - (j + 0.5) * STEP, STEP / 2)))) for i in range(cols)] for j in range(rows)]
    SOURCE.write_text('{\n  "west": %.5f, "north": %.5f, "step": %s,\n  "rows": [\n' % (west, north, STEP)
                      + ",\n".join("    " + json.dumps(r, separators=(",", ":")) for r in grid) + "\n  ]\n}\n", encoding="utf-8")
    print(f"wrote {SOURCE.relative_to(ROOT)}: {cols} by {rows}, {min(map(min, grid))} to {max(map(max, grid))} m")


def web(hx, hills):
    """For the site: a height for every 420 m hexagon, in the order of docs/map/region.json, and the named hills in map units."""
    src = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows, p = src["rows"], hx["projection"]

    def at(u, v):  # between the four nearest squares
        lng, lat = lnglat(u, v, p)
        x, y = (lng - src["west"]) / src["step"] - 0.5, (src["north"] - lat) / src["step"] - 0.5
        i, j = min(max(int(x), 0), len(rows[0]) - 2), min(max(int(y), 0), len(rows) - 2)
        a, b = min(max(x - i, 0), 1), min(max(y - j, 0), 1)
        return round((rows[j][i] * (1 - a) + rows[j][i + 1] * a) * (1 - b) + (rows[j + 1][i] * (1 - a) + rows[j + 1][i + 1] * a) * b)

    areas = {k: [at(x, y) for x, y in cs] for k, cs in hx["levels"]["region"]["areas"].items()}
    out = []
    for h in hills:  # the label goes on the highest square within "reach" km (0.5 if not given) of the looked-up position
        near = [(m, src["west"] + (i + 0.5) * src["step"], src["north"] - (j + 0.5) * src["step"]) for j, r in enumerate(rows) for i, m in enumerate(r)]
        m, lng, lat = max(n for n in near if math.hypot((n[1] - h["lng"]) * p["kx"], (n[2] - h["lat"]) * p["ky"]) <= h.get("reach", 0.5))
        out.append([round(((lng - p["lng0"]) * p["kx"] - p["ox"]) * 10, 1), round((-(lat - p["lat0"]) * p["ky"] - p["oy"]) * 10, 1), h["name"], round(m, -1)])
    return {"areas": areas, "hills": out}


if __name__ == "__main__":
    fetch()
