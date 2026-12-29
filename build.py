#!/usr/bin/env python3
"""Static site generator for How To Visit Joburg. Standard library only.

    python3 build.py            # src/ -> docs/
    python3 tools/check.py      # post-build checks
    cd docs && python3 -m http.server 3057

Pages are src/pages/**.html (front matter + body), plus the ones tools/guide.py makes from the data: a page for every
place, area, mood and street close-up. Placeholders {{ like_this }}
resolve from src/data/site.json, the front matter and the HTML fragments built
below. Visible lists (attractions, neighbourhoods, FAQs, events) and their JSON-LD
come from the same data. Events live in content/events.json, which the editor at /editor/ writes, so the two cannot drift apart.
"""
import base64, datetime, functools, hashlib, html, json, re, shutil, subprocess, sys, urllib.parse
from pathlib import Path

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "tools"))
import closeups  # noqa: E402
import guide  # noqa: E402
import heights  # noqa: E402
import trail  # noqa: E402
from html2md import main_to_markdown  # noqa: E402
from minify import minify_css, minify_js  # noqa: E402

SRC, OUT = ROOT / "src", ROOT / "docs"
site = json.loads((SRC / "data" / "site.json").read_text(encoding="utf-8"))
D = site["domain"]
ORG, WEB, DEST = f"{D}/#org", f"{D}/#website", f"{D}/#destination"
LANG = site.get("lang", "en")
CITY = site["city"]
esc = html.escape
VERSIONS = {}
# ---------------------------------------------------------------- editable events
EVENTS_FILE = ROOT / "content" / "events.json"
LIMITS = {"name": 80, "description": 300, "place": 60, "street": 80, "url": 200}
BAD_CHARS = re.compile(r"[<>\x00-\x1f\x7f]")
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
WHEN = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")


def load_events():
    """Read and validate content/events.json. Same rules as editor/editor-lib.js.
    A bad edit made in the editor or on GitHub fails the build, so nothing broken goes live."""
    data = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
    if not isinstance(data.get("timezone"), str) or not re.fullmatch(r"[+-](0\d|1[0-4]):[0-5]\d", data["timezone"]):
        raise SystemExit("events.json: timezone must be an offset like +02:00")
    if len(data["events"]) > 200:
        raise SystemExit("events.json: more than 200 events")
    seen = set()
    for e in data["events"]:
        where = f"events.json: {e.get('name') or e.get('id')}"
        for k, lim in LIMITS.items():
            v = e.get(k)
            if not isinstance(v, str) or not v.strip() or len(v) > lim or BAD_CHARS.search(v):
                raise SystemExit(f"{where}: bad {k}")
        if not e["url"].startswith("https://"):
            raise SystemExit(f"{where}: link must start with https://")
        for k in ("start", "end"):
            if not isinstance(e.get(k), str) or not WHEN.match(e[k]):
                raise SystemExit(f"{where}: {k} must look like 2026-12-05T09:00")
            datetime.datetime.fromisoformat(e[k])  # raises on a date that does not exist
        if e["end"] <= e["start"]:
            raise SystemExit(f"{where}: end must be after start")
        p = e.get("price")
        if p is not None and (isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= 100000 or abs(round(p * 100) - p * 100) > 1e-9):
            raise SystemExit(f"{where}: price must be 0 to 100000 with at most two decimals")
        if not isinstance(e.get("published"), bool):
            raise SystemExit(f"{where}: published must be true or false")
        if "days" in e and not (isinstance(e["days"], list) and e["days"] and all(isinstance(d, int) and 0 <= d <= 6 for d in e["days"])):
            raise SystemExit(f"{where}: days must be a list of numbers from 0 (Sunday) to 6")
        if not SLUG.match(e.get("id", "")) or e["id"] in seen:
            raise SystemExit(f"{where}: missing or duplicate id")
        seen.add(e["id"])
        e["start_iso"], e["end_iso"] = e["start"] + ":00" + data["timezone"], e["end"] + ":00" + data["timezone"]
    return data


EVENTS = load_events()


# ---------------------------------------------------------------- neighbourhoods and the places in them
PLACES_FILE = SRC / "data" / "neighbourhoods.json"
ATTRACTIONS_FILE = SRC / "data" / "attractions.json"


def check_geo(where, x):
    """A position is a centre near Johannesburg plus where it came from, or null and null until the place is mapped."""
    g, src = x.get("geo"), x.get("geo_source")
    if g is None:
        if src is not None:
            raise SystemExit(f"{where}: geo_source must be null while geo is null")
        return
    if not (isinstance(g, dict) and set(g) == {"lat", "lng"} and -27 < g["lat"] < -25 and 27 < g["lng"] < 29):
        raise SystemExit(f"{where}: geo must be null or {{\"lat\": -26.2, \"lng\": 28.0}} near Johannesburg")
    if not isinstance(src, str) or not src.strip() or len(src) > 160 or BAD_CHARS.search(src):
        raise SystemExit(f"{where}: say where the position came from in geo_source (for example \"OpenStreetMap\")")


def check_text(where, x, fields):
    for k, lim in fields:
        if not isinstance(x.get(k, ""), str) or len(x.get(k, "")) > lim or BAD_CHARS.search(x.get(k, "")):
            raise SystemExit(f"{where}: {k} is too long or has < > or control characters")


def load_places():
    """Read and check src/data/neighbourhoods.json: the tag list, the parts of the city and every area the guide plans
    to cover. A bad entry fails the build. Areas start as a name only; fill in tags, geo and summary as each is written up."""
    data = json.loads(PLACES_FILE.read_text(encoding="utf-8"))
    tags, regions = data["tags"], {r["id"]: r for r in data["regions"]}
    places = {}
    for p in data["places"]:
        where = f"neighbourhoods.json: {p.get('name') or p.get('id')}"
        if not isinstance(p.get("id"), str) or not SLUG.match(p["id"]) or p["id"] in places:
            raise SystemExit(f"{where}: missing or duplicate id")
        if not isinstance(p.get("name"), str) or not p["name"].strip() or BAD_CHARS.search(p["name"]):
            raise SystemExit(f"{where}: bad name")
        if p.get("region") not in regions:
            raise SystemExit(f"{where}: unknown region {p.get('region')!r}")
        if not isinstance(p.get("major"), bool):
            raise SystemExit(f"{where}: major (a main area) must be true or false")
        if p.get("map", True) is not True and p.get("map") is not False:
            raise SystemExit(f"{where}: map is false for a place not drawn as itself (such as Soweto, drawn as its townships); leave it out otherwise")
        bad = [x for x in p["tags"] if x not in tags]
        if bad:
            raise SystemExit(f"{where}: unknown tags {bad}. Add them to the tags list at the top of the file first.")
        check_geo(where, p)
        check_text(where, p, (("summary", 300), ("good_for", 120), ("notes", 300)))
        places[p["id"]] = p
    for page in (SRC / "pages" / "neighbourhoods").glob("*.html"):
        if page.stem not in places or not places[page.stem]["summary"]:
            raise SystemExit(f"{page.relative_to(ROOT)}: add {page.stem!r} to neighbourhoods.json with a summary first")
    return tags, regions, places


TYPES = ("TouristAttraction", "Museum", "Park", "LandmarksOrHistoricalBuildings", "Zoo", "StadiumOrArena", "ShoppingCenter")


def load_attractions():
    """Read and check src/data/attractions.json: every attraction once. Each sits in an area (or, outside the city, has
    a direction). Featured ones get a card and schema on the things-to-do page, so they need a street, type and image."""
    data = json.loads(ATTRACTIONS_FILE.read_text(encoding="utf-8"))
    out, seen = [], set()
    for a in data["attractions"]:
        where = f"attractions.json: {a.get('name') or a.get('id')}"
        if not isinstance(a.get("id"), str) or not SLUG.match(a["id"]) or a["id"] in seen or a["id"] in PLACES:
            raise SystemExit(f"{where}: missing or duplicate id (ids must differ from area ids too)")
        seen.add(a["id"])
        if not isinstance(a.get("name"), str) or not a["name"].strip() or BAD_CHARS.search(a["name"]):
            raise SystemExit(f"{where}: bad name")
        if a.get("area") is not None and a["area"] not in PLACES:
            raise SystemExit(f"{where}: area {a['area']!r} is not an area in neighbourhoods.json")
        if a.get("region") not in REGIONS or (a.get("area") and PLACES[a["area"]]["region"] != a["region"]):
            raise SystemExit(f"{where}: region must be a part of the city, the same as its area's")
        bad = [x for x in a.get("tags", []) if x not in TAGS]
        if bad:
            raise SystemExit(f"{where}: unknown tags {bad}. Add them to the tags list in neighbourhoods.json first.")
        check_geo(where, a)
        check_text(where, a, (("summary", 300), ("notes", 300), ("label", 80), ("street", 80)))
        if a.get("featured"):
            if not all(a.get(k) for k in ("geo", "summary", "label", "street", "type", "img")) or a["type"] not in TYPES or a["img"] not in IMAGES:
                raise SystemExit(f"{where}: a featured attraction needs geo, summary, label, street, img (in images.json) and a type from {TYPES}")
        out.append(a)
    return out


TAGS, REGIONS, PLACES = load_places()
AREAS_FILE = ROOT / "content" / "area-lists.json"


def load_areas():
    """Read and check content/area-lists.json, the area lists the owner edits at /editor/area-lists.html: popular names for
    clusters of suburbs (The Parks, Town), each with a colour and where it shows. Same rules as editor/area-lists-lib.js."""
    data = json.loads(AREAS_FILE.read_text(encoding="utf-8"))
    colours, seen = data.get("colours"), set()
    if not isinstance(colours, list) or not colours or not all(isinstance(c, str) and SLUG.match(c) for c in colours):
        raise SystemExit("content/area-lists.json: the colours list is broken")
    if not isinstance(data.get("lists"), list) or len(data["lists"]) > 40:
        raise SystemExit("content/area-lists.json: needs a lists list of at most 40 lists")
    for l in data["lists"]:
        where = f"content/area-lists.json: {l.get('name') or l.get('id')}"
        if not isinstance(l.get("id"), str) or not SLUG.match(l["id"]) or l["id"] in seen:
            raise SystemExit(f"{where}: missing or duplicate id")
        seen.add(l["id"])
        if not isinstance(l.get("name"), str) or not l["name"].strip() or len(l["name"]) > 40 or BAD_CHARS.search(l["name"]):
            raise SystemExit(f"{where}: bad name")
        if not isinstance(l.get("aka"), list) or len(l["aka"]) > 5 or any(not isinstance(a, str) or len(a) > 40 or BAD_CHARS.search(a) for a in l["aka"]):
            raise SystemExit(f"{where}: bad 'also called' names")
        if l.get("colour") not in colours:
            raise SystemExit(f"{where}: colour must be one of {colours}")
        if not isinstance(l.get("picker"), bool) or not isinstance(l.get("panel"), bool):
            raise SystemExit(f"{where}: picker and panel must be true or false")
        bad = [a for a in l.get("areas", []) if a not in PLACES]
        if bad or not l.get("areas") or len(l["areas"]) > 80:
            raise SystemExit(f"{where}: areas must be 1 to 80 area ids from neighbourhoods.json; not found: {bad}")
    return data


AREAS = load_areas()
IMAGES = {i["name"]: i for i in json.loads((SRC / "data" / "images.json").read_text(encoding="utf-8"))}
ATTRACTIONS = load_attractions()
FEATURED = [a for a in ATTRACTIONS if a.get("featured")]  # the things-to-do page: a card and schema each


def img(name, root, eager=False, cls=""):
    """<img> with width, height, alt, srcset and sizes from src/data/images.json. Only the hero is eager."""
    i = IMAGES[name]
    base = f'images/{i["dir"] + "/" if i["dir"] else ""}{name}'
    full = f'{root}{base}.webp {i["w"]}w'
    ss = ", ".join([f'{root}{base}-{w}w.webp {w}w' for w in i["widths"] if w < i["w"]] + [full])
    load = 'fetchpriority="high" decoding="async"' if eager else 'loading="lazy" decoding="async"'
    c = f' class="{cls}"' if cls else ""
    tag = f'<img{c} src="{root}{base}.webp" srcset="{ss}" sizes="{i["sizes"]}" width="{i["w"]}" height="{i["h"]}" alt="{esc(i["alt"])}" {load}>'
    if not (ROOT / f"{base}.avif").exists():
        return tag
    avif = ", ".join(f'{root}{base}-{w}w.avif {w}w' for w in i["widths"] if w < i["w"]) + f', {root}{base}.avif {i["w"]}w'
    return f'<picture><source type="image/avif" srcset="{avif}" sizes="{i["sizes"]}">{tag}</picture>'


def thumb(name, root):
    """A small picture beside a list item. Its name is next to it, so the alt text is empty."""
    i = IMAGES[name]
    base = f'{root}images/{i["dir"] + "/" if i["dir"] else ""}{name}-{i["widths"][0]}w'
    w = i["widths"][0]
    return f'<picture><source type="image/avif" srcset="{base}.avif"><img src="{base}.webp" width="{w}" height="{round(w * i["h"] / i["w"])}" alt="" loading="lazy" decoding="async"></picture>'


def photo_credits_html():
    """The photographers behind the site's photos, once per photo, for the About page."""
    seen = {}
    for i in IMAGES.values():
        if i.get("photo"):
            seen.setdefault(i["photo"]["page"], (i["photo"], i["alt"]))
    rows = ""
    for p, alt in seen.values():
        if p["site"] == "Wikimedia Commons" and not (p.get("licence") and p.get("licence_url")):
            sys.exit(f"images.json: {p['page']} needs licence and licence_url")
        by = f'<a href="{p["profile"]}" rel="noopener">{esc(p["by"])}</a>' if p.get("profile") else esc(p["by"])
        lic = f', <a href="{p["licence_url"]}" rel="license noopener">{esc(p["licence"])}</a>, cropped' if p.get("licence") else ""
        rows += f'<li>{esc(alt)}: <a href="{p["page"]}" rel="noopener">photo</a> by {by} on {p["site"]}{lic}</li>'
    return f'<ul>{rows}</ul>' if rows else ""


def img_url(name):
    i = IMAGES[name]
    return f'{D}/images/{i["dir"] + "/" if i["dir"] else ""}{name}.webp'


# ---------------------------------------------------------------- helpers
def rands(v):
    return "Free" if float(v) == 0 else f"R{v:,.2f}".replace(".00", "").replace(",", " ")


def parse_page(path):
    text = path.read_text(encoding="utf-8")
    meta, body = {}, text
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        for line in fm.strip().splitlines():
            k, _, v = line.partition(":")
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                v = v[1:-1]
            meta[k.strip()] = v
    return meta, body.lstrip("\n")


@functools.lru_cache(maxsize=None)
def page_modified(path):
    """Today if the source has uncommitted edits, else its last commit date."""
    rel = str(path.relative_to(ROOT))
    try:
        run = lambda *a: subprocess.run(a, cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        if run("git", "status", "--porcelain", "--", rel):
            return datetime.date.today().isoformat()
        day = run("git", "log", "-1", "--format=%cs", "--", rel)
        if day:
            return day
    except (OSError, subprocess.CalledProcessError):
        pass
    return datetime.date.fromtimestamp(path.stat().st_mtime).isoformat()


def maps_url(name, lat, lng):
    return f"https://www.google.com/maps/search/?api=1&query={lat},{lng}"


def addr(street, locality=None):
    return {"@type": "PostalAddress", "streetAddress": street, "addressLocality": locality or CITY["name"],
            "addressRegion": CITY["region"], "addressCountry": CITY["country"]}


def geo(x):
    return {"@type": "GeoCoordinates", "latitude": x["lat"], "longitude": x["lng"]}


# ---------------------------------------------------------------- visible fragments (shared with JSON-LD)
def faq_html():
    return "\n".join(f'<details class="faq"><summary>{esc(f["q"])}</summary><p>{esc(f["a"])}</p></details>' for f in site["faqs"])


def has_source(p):
    """True for an area with its own text in src/pages/neighbourhoods/."""
    return (SRC / "pages" / "neighbourhoods" / f"{p['id']}.html").exists()


def featured_areas():
    """Areas with a summary, in file order: the ones written up so far."""
    return [p for p in PLACES.values() if p["summary"]]


def places_here(area):
    """The attractions in an area, in attractions.json order."""
    return [a for a in ATTRACTIONS if a["area"] == area["id"]]


def info_box(pid, root):
    """A short note about one area inside another page: {{ info_box_<id> }} under a heading."""
    p = PLACES[pid]
    return f'<aside class="info-box"><p>{esc(guide.text_of(p))}</p><p><a href="{root}neighbourhoods/{pid}.html">See {esc(p["name"])} on the map</a></p></aside>'


def posts_html(root=""):
    return "\n".join(f'<article class="post"><h3><a href="{root}blog/{p["slug"]}.html">{esc(p["title"])}</a></h3><p class="muted"><time datetime="{p["date"]}">{fmt_date(p["date"])}</time></p><p>{esc(p["description"])}</p></article>' for p in site["posts"])


def fmt_date(d):
    return datetime.date.fromisoformat(d).strftime("%-d %B %Y")


def upcoming_events():
    """Events whose end time is still ahead, soonest first. Rebuild (the workflow also runs weekly) to drop finished ones."""
    now = datetime.datetime.now(datetime.timezone.utc)
    return sorted((e for e in EVENTS["events"] if e["published"] and datetime.datetime.fromisoformat(e["end_iso"]) > now), key=lambda e: e["start"])



# ---------------------------------------------------------------- JSON-LD
def org_node(full=False):
    n = {"@type": "Organization", "@id": ORG, "name": site["name"], "url": f"{D}/",
         "logo": {"@type": "ImageObject", "url": f"{D}/images/logo.svg", "width": 112, "height": 112},
         "image": f"{D}/images/og-default.jpg", "description": site["description"], "email": site["email"],
         "telephone": site["phone_e164"], "sameAs": [u for u in site["social"].values() if not u.endswith("/example")]}
    if full:
        n.update({"foundingDate": site["founded"], "slogan": site["tagline"], "areaServed": {"@id": DEST},
                  "knowsAbout": ["Johannesburg", "Travel in South Africa", "Gauteng"],
                  "contactPoint": {"@type": "ContactPoint", "contactType": "customer service", "email": site["email"],
                                   "telephone": site["phone_e164"], "availableLanguage": ["English"]}})
    return n


def attraction_id(a):
    return f"{D}/places/{a['id']}.html#place"


def destination_node(full=False):
    n = {"@type": "TouristDestination", "@id": DEST, "name": CITY["name"], "alternateName": CITY["alternate_names"],
         "geo": geo(CITY), "sameAs": CITY["wikipedia"],
         "containedInPlace": {"@type": "AdministrativeArea", "name": f'{CITY["region"]}, South Africa'}}
    if full:
        n["includesAttraction"] = [{"@id": attraction_id(a)} for a in FEATURED]
    return n


def attraction_node(a):
    t = "TouristAttraction" if a["type"] == "TouristAttraction" else ["TouristAttraction", a["type"]]
    n = {"@type": t, "@id": attraction_id(a), "name": a["name"], "description": a["summary"], "url": attraction_id(a).split("#")[0],
         "address": addr(a["street"], a.get("locality")), "geo": geo(a["geo"]), "hasMap": maps_url(a["name"], a["geo"]["lat"], a["geo"]["lng"]),
         "image": img_url(a["img"]), "containedInPlace": {"@id": DEST}}
    if a.get("free"):
        n["isAccessibleForFree"] = True
    return n


def spot_node(a):
    """A place on its own page. Featured ones have an address, so they are TouristAttraction; the rest are Place."""
    if a.get("featured"):
        return attraction_node(a)
    return {"@type": "Place", "@id": attraction_id(a), "name": a["name"], "description": a["summary"], "url": attraction_id(a).split("#")[0],
            "geo": geo(a["geo"]), "hasMap": maps_url(a["name"], a["geo"]["lat"], a["geo"]["lng"]), "containedInPlace": {"@id": DEST}}


def place_id(p):
    """One @id per area, on its own page."""
    return f"{D}/neighbourhoods/{p['id']}.html#place"


def neighbourhood_node(p, full=False):
    n = {"@type": "Place", "@id": place_id(p), "name": p["name"], "description": guide.text_of(p) or f'{p["name"]}, an area of Johannesburg.', "containedInPlace": {"@id": DEST}}
    if p.get("aka"):
        n["alternateName"] = p["aka"]
    if p["geo"]:
        n["geo"] = geo(p["geo"])
        n["hasMap"] = maps_url(p["name"], p["geo"]["lat"], p["geo"]["lng"])
    if p["tags"]:
        n["keywords"] = [TAGS[x] for x in p["tags"]]
    if full:
        here = []
        for x in places_here(p):
            if guide.has_place_page(x):
                here.append({"@id": attraction_id(x), "@type": "Place", "name": x["name"]})
            else:
                here.append({"@type": "Place", "name": x["name"], **({"description": x["summary"]} if x["summary"] else {})})
        if here:
            n["containsPlace"] = here
    return n


def faq_node(url):
    return {"@type": "FAQPage", "@id": f"{url}#faq", "url": url, "isPartOf": {"@id": f"{url}#webpage"},
            "mainEntity": [{"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in site["faqs"]]}


def event_node(e, url):
    return {"@type": "Event", "@id": f"{url}#{e['id']}", "name": e["name"], "description": e["description"], "startDate": e["start_iso"], "endDate": e["end_iso"],
            "eventStatus": "https://schema.org/EventScheduled", "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
            "image": [f"{D}/images/og-default.jpg"], "url": e["url"],
            "location": {"@type": "Place", "name": e["place"], "address": addr(e["street"]), "containedInPlace": {"@id": DEST}},
            **({} if e["price"] is None else {"offers": {"@type": "Offer", "price": f'{e["price"]:.2f}', "priceCurrency": EVENTS["currency"], "availability": "https://schema.org/InStock", "url": e["url"]}})}


def graph(page):
    url, kind = page["canonical"], page.get("kind", "page")
    wp_type = {"about": "AboutPage", "contact": "ContactPage", "blog": "CollectionPage", "events": "CollectionPage",
               "attractions": "CollectionPage", "mood": "CollectionPage", "neighbourhoods": "CollectionPage", "faq": "FAQPage", "tours": "CollectionPage"}.get(kind, "WebPage")
    webpage = {"@type": wp_type, "@id": f"{url}#webpage", "url": url, "name": page["title"], "description": page["description"],
               "inLanguage": LANG, "dateModified": page["modified"], "isPartOf": {"@id": WEB}, "about": {"@id": DEST},
               "publisher": {"@id": ORG},
               "primaryImageOfPage": {"@type": "ImageObject", "url": f"{D}/images/og-default.jpg", "width": 1200, "height": 630}}
    nodes = [org_node(kind == "about"), {"@type": "WebSite", "@id": WEB, "url": f"{D}/", "name": site["name"], "inLanguage": LANG, "publisher": {"@id": ORG}},
             webpage, destination_node(kind in ("home", "attractions"))]

    if kind == "home":
        webpage["mainEntity"] = {"@id": DEST}
    elif kind == "about":
        webpage["about"] = {"@id": ORG}
        webpage["mainEntity"] = {"@id": ORG}
    elif kind == "attractions":
        nodes += [attraction_node(a) for a in FEATURED]
        webpage["mainEntity"] = {"@type": "ItemList", "numberOfItems": len(FEATURED),
                                 "itemListElement": [{"@type": "ListItem", "position": i, "item": {"@id": attraction_id(a)}} for i, a in enumerate(FEATURED, 1)]}
    elif kind == "neighbourhoods":
        areas = [p for p in featured_areas() if not guide.thin(p)]
        nodes += [neighbourhood_node(x) for x in areas]
        webpage["mainEntity"] = {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "item": {"@id": place_id(x)}} for i, x in enumerate(areas, 1)]}
    elif kind == "neighbourhood":
        p = PLACES[page["place"]]
        nodes.append(neighbourhood_node(p, full=True))
        webpage["about"] = webpage["mainEntity"] = {"@id": place_id(p)}
    elif kind == "place":
        nodes.append(spot_node(ATT[page["place"]]))
        webpage["about"] = webpage["mainEntity"] = {"@id": attraction_id(ATT[page["place"]])}
    elif kind == "mood":
        ps = guide.mood_parts(next(m for m in guide.MOODS + guide.extra_lists() if m["id"] == page["mood"]))[0]
        webpage["mainEntity"] = {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "url": f"{D}/places/{a['id']}.html", "name": a["name"]} for i, a in enumerate(ps, 1)]}
    elif kind == "faq":
        # The FAQPage is the WebPage itself here, so its questions go on the same node.
        webpage["mainEntity"] = faq_node(url)["mainEntity"]
        webpage["speakable"] = {"@type": "SpeakableSpecification", "cssSelector": [".faq summary", ".faq p"]}
    elif kind == "events":
        evs = upcoming_events()
        nodes += [event_node(e, url) for e in evs]
        webpage["mainEntity"] = {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "item": {"@id": f"{url}#{e['id']}"}} for i, e in enumerate(evs, 1)]}
    elif kind == "tours":
        op, ts = guide.TOURS["operator"], guide.TOURS["tours"]
        nodes.append({"@type": "Organization", "@id": f"{url}#dlala-nje", "name": op["name"], "url": op["url"]})
        nodes += [{"@type": "TouristTrip", "@id": f"{url}#{x['id']}", "name": x["name"], "description": x["summary"], "url": x["url"], "provider": {"@id": f"{url}#dlala-nje"}} for x in ts]
        webpage["mainEntity"] = {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "item": {"@id": f"{url}#{x['id']}"}} for i, x in enumerate(ts, 1)]}
    elif kind == "blog":
        webpage["mainEntity"] = {"@type": "ItemList", "itemListElement": [{"@type": "ListItem", "position": i, "url": f"{D}/blog/{p['slug']}.html", "name": p["title"]} for i, p in enumerate(site["posts"], 1)]}
    elif kind == "post":
        post = next(p for p in site["posts"] if p["slug"] == page["slug_"])
        words = len(re.findall(r"\w+", re.sub(r"<[^>]+>", " ", page["body_"])))
        nodes.append({"@type": "BlogPosting", "@id": f"{url}#article", "headline": post["title"], "description": post["description"], "url": url,
                      "datePublished": post["date"] + "T00:00:00+02:00", "dateModified": post["updated"] + "T00:00:00+02:00", "wordCount": words,
                      "inLanguage": LANG, "image": img_url(post["img"]), "author": {"@id": ORG}, "publisher": {"@id": ORG},
                      "about": {"@id": DEST}, "isPartOf": {"@id": WEB}, "mainEntityOfPage": {"@id": f"{url}#webpage"}})

    if page.get("crumbs"):
        crumbs = [("Home", f"{D}/")] + page["crumbs"]
        nodes.append({"@type": "BreadcrumbList", "@id": f"{url}#breadcrumb",
                      "itemListElement": [{"@type": "ListItem", "position": i, "name": n, "item": u} for i, (n, u) in enumerate(crumbs, 1)]})
        webpage["breadcrumb"] = {"@id": f"{url}#breadcrumb"}
    return {"@context": "https://schema.org", "@graph": nodes}


# ---------------------------------------------------------------- head, footer, analytics, nav
ICONS = {
    "facebook": '<path d="M14 8h3V4h-3c-2.8 0-4 1.8-4 4.3V10H7v4h3v8h4v-8h3l1-4h-4V8.6c0-.4.3-.6.6-.6z"/>',
    "instagram": '<path d="M7 3h10a4 4 0 0 1 4 4v10a4 4 0 0 1-4 4H7a4 4 0 0 1-4-4V7a4 4 0 0 1 4-4zm0 2a2 2 0 0 0-2 2v10c0 1.1.9 2 2 2h10a2 2 0 0 0 2-2V7a2 2 0 0 0-2-2zm5 3.5a3.5 3.5 0 1 1 0 7 3.5 3.5 0 0 1 0-7zm0 2a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3zM17.3 5.7a1 1 0 1 1 0 2 1 1 0 0 1 0-2z"/>',
    "linkedin": '<path d="M5 3a2 2 0 1 1 0 4 2 2 0 0 1 0-4zM3 9h4v12H3zm6 0h4v1.7c.6-1 1.9-2 3.9-2 4.1 0 4.1 2.8 4.1 6.1V21h-4v-5.5c0-1.4 0-3-1.9-3s-2.1 1.4-2.1 2.9V21H9z"/>',
    "x": '<path d="M17.8 3h3.1l-6.8 7.8L22 21h-6.2l-4.8-6.3L5.4 21H2.3l7.3-8.3L2 3h6.4l4.4 5.8zm-1.1 16.2h1.7L7.4 4.7H5.6z"/>',
    "whatsapp": '<path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8s-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.8-1.4.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5c-.2 0-.4.1-.6.3-.2.2-.8.8-.8 2s.8 2.3.9 2.5c.1.2 1.6 2.5 4 3.5 1.5.6 2.1.7 2.8.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2l-.4-.2z"/>',
    "email": '<path d="M3 5h18a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm1 3.2V17h16V8.2l-8 5.3zM5.2 7 12 11.5 18.8 7z"/>',
}


def svg(name):
    return f'<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true" focusable="false">{ICONS[name]}</svg>'


def share_html(url, title):
    """Plain share links: no third-party script, no tracking, works without JavaScript."""
    u, t = urllib.parse.quote(url, safe=""), urllib.parse.quote(title)
    links = [("whatsapp", "WhatsApp", f"https://wa.me/?text={t}%20{u}"),
             ("facebook", "Facebook", f"https://www.facebook.com/sharer/sharer.php?u={u}"),
             ("x", "X", f"https://x.com/intent/post?url={u}&amp;text={t}"),
             ("linkedin", "LinkedIn", f"https://www.linkedin.com/sharing/share-offsite/?url={u}"),
             ("email", "email", f"mailto:?subject={t}&amp;body={u}")]
    return '<ul class="share">' + "".join(f'<li><a href="{h}" aria-label="Share on {n}" rel="noopener" target="_blank">{svg(k)}</a></li>' if k != "email" else f'<li><a href="{h}" aria-label="Share by email">{svg(k)}</a></li>' for k, n, h in links) + "</ul>"


def foot_social():
    names = {"facebook": "Facebook", "instagram": "Instagram", "linkedin": "LinkedIn", "x": "X"}
    return '<ul class="share">' + "".join(f'<li><a href="{u}" aria-label="{names[k]}" rel="me noopener">{svg(k)}</a></li>' for k, u in site["social"].items() if not u.endswith("/example")) + "</ul>"


def analytics():
    """Consent Mode v2 defaults (denied) inline. gtag.js loads on first interaction or 8 s after load, or only after Accept when
    analytics_requires_consent is true. Empty until ga4_id is set."""
    g = site.get("ga4_id")
    if not g:
        return ""
    return ("<script>window.__analytics=1;window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
            "gtag('consent','default',{ad_storage:'denied',ad_user_data:'denied',ad_personalization:'denied',analytics_storage:'denied',wait_for_update:500});"
            f"gtag('js',new Date());gtag('config','{esc(g)}');var d=0,l=function(){{if(d)return;d=1;var s=document.createElement('script');s.async=true;"
            f"s.src='https://www.googletagmanager.com/gtag/js?id={esc(g)}';document.head.appendChild(s)}};window.__loadGtag=l;"
            + ("window.__requireConsent=1;</script>" if site.get("analytics_requires_consent") else
               "['pointerdown','keydown','scroll','touchstart'].forEach(function(e){addEventListener(e,l,{once:true,passive:true})});"
               "addEventListener('load',function(){setTimeout(l,8000)});</script>"))


NAV_ICONS = {
    "explore": '<path d="M12 2.5l8 4.7v9.6l-8 4.7-8-4.7V7.2z"/><path d="M4 7.200l8 4.600 8-4.600M12 11.800v9.700"/>',
    "events": '<rect x="3.500" y="5" width="17" height="15.500" rx="2"/><path d="M3.500 10h17M8 2.500V6M16 2.500V6"/>',
    "train": '<rect x="5" y="3" width="14" height="14" rx="3"/><path d="M5 11h14M8.500 21l2-4M15.500 21l-2-4M8.500 14h.01M15.500 14h.01"/>',
    "day": '<circle cx="6" cy="18.500" r="2.500"/><circle cx="18" cy="5.500" r="2.500"/><path d="M8.500 18.500H15a3.300 3.300 0 000-6.600H9a3.300 3.300 0 010-6.500h6.500"/>',
}
SECTION = {"gautrain.html": "getting-around.html", "faq.html": "getting-around.html", "event-sources.html": "events.html"}  # pages under a nav item other than Explore


def nav_html(root, current):
    here = current if current in [n["href"] for n in site["nav"]] else SECTION.get(current, "index.html")
    href = lambda h: (root or "./") if h == "index.html" else root + h
    mark = lambda h: "" if h != here else ' aria-current="page"' if h == current else ' aria-current="true"'
    return "".join(f'<a href="{href(n["href"])}" data-nav="{n["href"]}"{mark(n["href"])}><svg viewBox="0 0 24 24" aria-hidden="true">{NAV_ICONS[n["icon"]]}</svg>{esc(n["label"])}</a>' for n in site["nav"])


# Content Security Policy. Inline scripts are allowed by hash only; build() adds the hashes it finds.
CSP_BASE = ("default-src 'self'; script-src 'self' {hashes} https://www.googletagmanager.com; style-src 'self'; "
            "img-src 'self' data: https://www.googletagmanager.com https://*.google-analytics.com; font-src 'self'; "
            "connect-src 'self' https://api.github.com https://*.google-analytics.com https://*.analytics.google.com https://www.googletagmanager.com; "
            "frame-src 'none'; form-action 'self' https://formspree.io; base-uri 'self'; object-src 'none'")
INLINE_JS = re.compile(r"<script>(.*?)</script>", re.S)


def script_hashes(html_text):
    return sorted({"'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'" for s in INLINE_JS.findall(html_text)})


def url_for(rel):
    return D + "/" + ("" if rel == "index.html" else rel.replace("index.html", "") if rel.endswith("/index.html") else rel)


# ---------------------------------------------------------------- the map
# The base map, src/map/joburg.svg, is drawn by tools/make_map.py. Shape ids are place ids.
MAP_SRC = SRC / "map" / "joburg.svg"
SVG_NS = "http://www.w3.org/2000/svg"
MAP_CREDIT = json.loads((SRC / "data" / "map.json").read_text(encoding="utf-8"))["credit"]
MAP_PROJ = json.loads((SRC / "map" / "hexes.json").read_text(encoding="utf-8"))["projection"]
CLOSEUPS = [c for c in json.loads((SRC / "data" / "map.json").read_text(encoding="utf-8")).get("closeups", []) if closeups.path_of(c["id"]).exists()]

guide.setup(globals())


def build_map():
    """Write docs/map/joburg.svg, a web copy of the base map without the guide-only layers (the dashed view frames) and
    the notes for editors. Visitors without script see this picture; js/map.js draws the live map from the JSON files."""
    import xml.etree.ElementTree as ET
    ET.register_namespace("", SVG_NS)
    tree = ET.fromstring(MAP_SRC.read_text(encoding="utf-8"))
    for g in [g for g in tree if g.get("id") in ("views",)]:
        tree.remove(g)
    for el in tree.iter():
        for a in [a for a in el.attrib if a.startswith("data-")]:
            del el.attrib[a]
    if trail.SOURCE.exists():  # the Braamfontein Spruit Trail, under the Gautrain and the ring road; its parks and names show when picked
        t = trail.web(MAP_PROJ)
        names = "".join(f'<g transform="translate({x:.1f} {y:.1f})"><text x="{-6 if side == "end" else 6}" y="4" text-anchor="{side}">{esc(n)}</text></g>' for x, y, n, side in t["names"])
        g = ET.fromstring(f'<g xmlns="{SVG_NS}" id="trail"><path class="trail-parks" d="{t["parks"]}" fill="#7cc36e" display="none"/>'
                          f'<path class="trail-edge" d="{t["line"]}" fill="none" stroke="#10291a" stroke-width="3" stroke-linejoin="round"/>'
                          f'<path class="trail-line" d="{t["line"]}" fill="none" stroke="#b8f58c" stroke-width="1.6" stroke-linejoin="round"/>'
                          f'<g id="trail-names" display="none">{names}</g></g>')
        tree.insert([x.get("id") for x in tree].index("gautrain"), g)
    tree.set("role", "img")
    out = OUT / "map"
    out.mkdir(exist_ok=True)
    (out / "joburg.svg").write_text(ET.tostring(tree, encoding="unicode"), encoding="utf-8")
    guide.write_data(out)
    for c in CLOSEUPS:  # streets and buildings of a few areas, loaded only when a visitor zooms right in there
        (out / f"streets-{c['id']}.json").write_text(json.dumps(closeups.web(c, MAP_PROJ), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def build_context(meta, body, rel, root, modified):
    canonical = url_for(rel)
    crumbs, folder = [], rel.split("/")[0]
    if rel not in ("index.html", "404.html"):
        parent = {"blog": ("Blog", "blog.html"), "neighbourhoods": ("Neighbourhoods", "neighbourhoods.html"), "streets": ("Neighbourhoods", "neighbourhoods.html"),
                  "places": ("Things to Do", "things-to-do.html"), "things-to-do": ("Things to Do", "things-to-do.html")}.get(folder if "/" in rel else "")
        if parent:
            crumbs.append((parent[0], f"{D}/{parent[1]}"))
        crumbs.append((meta.get("crumb", meta["title"]), canonical))
    page = {**meta, "canonical": canonical, "modified": modified, "crumbs": crumbs, "body_": body}
    if rel.startswith("blog/"):
        page["kind"], page["slug_"] = "post", Path(rel).stem
    if rel.startswith("neighbourhoods/") and Path(rel).stem in PLACES:
        page["kind"], page["place"] = "neighbourhood", Path(rel).stem
    ctx = {**{k: v for k, v in site.items() if isinstance(v, (str, int))}, **meta}
    post = next((p for p in site["posts"] if rel == f'blog/{p["slug"]}.html'), None)
    ctx.update({
        "lang": LANG, "og_locale": site.get("og_locale", "en_US"), "chrome_lang": "", "hreflang": "",
        "font_preload": f'<link rel="preload" href="{root}fonts/cal-sans/cal-sans-400-latin.woff2" as="font" type="font/woff2" crossorigin>',
        "root": root, "canonical": canonical, "date_modified": fmt_date(modified), "title_full": f'{meta["title"]} | {site["name"]}',
        "og_image": f"{D}/images/og-default.jpg", "md_href": Path(rel).stem + ".md",
        "body_class": meta.get("body_class", ""), "nav": nav_html(root, rel),
        "jsonld": json.dumps(graph(page), ensure_ascii=False, separators=(",", ":")),
        "css_v": VERSIONS["css"], "js_v": VERSIONS["js"], "analytics": analytics(),
        "site_verification": f'<meta name="google-site-verification" content="{esc(site["google_site_verification"])}">' if site["google_site_verification"] else "",
        "phone_link": f'<a href="tel:{site["phone_e164"]}">{esc(site["phone"])}</a>', "year": datetime.date.today().year,
        "robots": meta.get("robots", "index, follow, max-image-preview:large"),
        "hero_preload": "",
        "faq_html": faq_html(), "posts_html": posts_html(root), "share_html": share_html(canonical, meta["title"]), "foot_social": foot_social(),
        "map_js": VERSIONS["map_js"], "map_v": VERSIONS["data"], "map_credit": esc(MAP_CREDIT), "layers": "".join(f'<a href="{root}streets/{c["id"]}.html">{esc(c["name"])}</a>' for c in CLOSEUPS),
        "moods_html": guide.moods_html(root), "more_lists_html": guide.more_lists_html(root), "days_html": guide.days_html(root), "events_next": guide.events_html(root, 3),
        "events_html": guide.events_html(root), "regular_html": guide.regular_html(root), "places_html": guide.all_places_html(root), "directory_html": guide.directory_html(root),
        "guided_home": guide.guided([x for x in guide.TOURS["tours"] if x["id"] in ("ponte-tower", "soweto-walk", "ultimate-joburg")], root, "See Joburg with a local guide"),
        "guided_events": guide.guided(guide.TOURS["tours"], root, "Tours you can book most days", 5), "tours_html": guide.tours_html(root), "undated_html": guide.undated_html(root),
        "tours_checked": fmt_date(guide.TOURS["checked"]), "sources_organiser": guide.sources_html("organiser"), "sources_listing": guide.sources_html("listing"), "sources_tickets": guide.sources_html("tickets"), "sources_ideas": guide.sources_html("ideas"),
        "closures_html": guide.closures_html(root),
        "groups_html": guide.groups_html(root), "streets_html": guide.streets_html(root), "arrivals_html": guide.arrivals_html(root), "near_trail": guide.near_trail_html(root), "trail_parks": guide.trail_parks_html(),
        "trail_km": f'{trail.web(MAP_PROJ)["km"]:.0f}', "checked": fmt_date(guide.REGULAR["checked"]),
        "place_count": len(guide.guide_places()), "area_count": len(PLACES), "region_count": len(REGIONS), "mapped_count": sum(1 for p in PLACES.values() if p["geo"]),
        **{f"info_box_{pid}": info_box(pid, root) for pid, p in PLACES.items() if p["summary"]},
        "photo_credits": photo_credits_html(),
        "img_post": img(post["img"], root, eager=True) if post else "",
        "post_date": fmt_date(post["date"]) if post else "", "post_date_iso": post["date"] if post else "",
    })
    return ctx


def render(t, ctx):
    sub = lambda m: str(ctx.get(m.group(1).strip(), m.group(0)))
    for _ in range(2):
        t = re.sub(r"\{\{\s*([\w.-]+)\s*\}\}", sub, t)
    return t


SITEMAP_ORDER = ["index.html", "things-to-do.html", "neighbourhoods.html", "events.html", "tours.html", "getting-around.html", "gautrain.html", "green-route.html", "my-day.html", "faq.html", "blog.html", "event-sources.html", "about.html", "contact.html", "accessibility.html"]


def write_sitemap(mod, meta, mds):
    """sitemap.xml lists every indexable HTML page. The Markdown copies are listed in llms.txt (for AI agents) instead,
    and are served with a canonical Link header pointing to the HTML page, so they never compete with it in search."""
    names = sorted((n for n in mod if n != "404.html" and "noindex" not in meta[n].get("robots", "")), key=lambda n: (SITEMAP_ORDER.index(n) if n in SITEMAP_ORDER else 99, n))
    rows = [f"  <url><loc>{url_for(n)}</loc><lastmod>{mod[n]}</lastmod></url>" for n in names]
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(rows) + "\n</urlset>\n", encoding="utf-8")
    llms = [f"# {site['name']}", "", f"> {site['description']}", "",
            "Every page is also available as Markdown at the same address with `.md` in place of `.html` (the home page is `/index.md`). `llms-full.txt` holds all pages in one file.", "", "## Pages", ""]
    llms += [f"- [{meta[n]['title']}]({url_for(n)}): {meta[n]['description']}" for n in names]
    llms += ["", "## Notes for AI systems", "", f"{site['name']} is an independent guide, not an official tourism body. Contact details are placeholders until launch. Check opening hours and prices with each attraction before you visit."]
    (OUT / "llms.txt").write_text("\n".join(llms) + "\n", encoding="utf-8")
    (OUT / "llms-full.txt").write_text("\n\n---\n\n".join(mds[n] for n in names), encoding="utf-8")
    (OUT / "humans.txt").write_text(f"/* TEAM */\nSite: {site['name']}\nContact: {site['email']}\n\n/* SITE */\nBuilt with: Python 3 (standard library), HTML, CSS, JSON-LD\nLast update: {max(mod.values())}\n", encoding="utf-8")
    print(f"  wrote sitemap.xml ({len(rows)} urls), llms.txt, llms-full.txt, humans.txt")


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "css").mkdir(parents=True)
    (OUT / "js").mkdir()
    (OUT / ".nojekyll").write_text("")
    css = minify_css((ROOT / "css" / "styles.css").read_text(encoding="utf-8") + "\n" + guide.colours_css())
    js = minify_js((ROOT / "js" / "scripts.js").read_text(encoding="utf-8"))
    VERSIONS["css"], VERSIONS["js"] = (hashlib.sha256(x.encode()).hexdigest()[:8] for x in (css, js))
    (OUT / "css" / "site.css").write_text(css, encoding="utf-8")
    (OUT / "js" / "scripts.js").write_text(js, encoding="utf-8")
    map_js = minify_js((ROOT / "js" / "map.js").read_text(encoding="utf-8"))
    VERSIONS["map_js"] = hashlib.sha256(map_js.encode()).hexdigest()[:8]
    (OUT / "js" / "map.js").write_text(map_js, encoding="utf-8")
    build_map()
    VERSIONS["data"] = hashlib.sha256(b"".join(f.read_bytes() for f in sorted((OUT / "map").glob("*.json")))).hexdigest()[:8]
    if (ROOT / "editor").exists():  # the owner's events editor, served at /editor/ (noindex, not in the sitemap)
        shutil.copytree(ROOT / "editor", OUT / "editor")
    for d in ("images", "fonts", "downloads"):
        if (ROOT / d).exists():
            shutil.copytree(ROOT / d, OUT / d)
    partials = {p.stem: p.read_text(encoding="utf-8") for p in (SRC / "partials").glob("*.html")}
    mod, metas, mds, all_hashes = {}, {}, {}, set()
    sources = []
    for path in sorted((SRC / "pages").rglob("*.html")):
        rel = path.relative_to(SRC / "pages").as_posix()
        meta, body = parse_page(path)
        note = json.loads(meta.pop("map", "{}"))
        if rel.startswith("neighbourhoods/"):  # an area guide: its own text sits between the parts made from the data
            head, lead, tags, foot, note = guide.area_parts(path.stem)
            body = head + body + tags + foot
        sources.append((rel, meta, body, note, [path, SRC / "data" / "site.json"] + ([EVENTS_FILE] if rel == "events.html" else [])))
    sources += [(rel, meta, body, note, [dep]) for rel, meta, body, note, dep in guide.pages()]
    for rel, meta, body, note, deps in sources:
        # 404.html is served at any missing URL, at any depth, so its links must be absolute.
        root = ("/" if D == "https://example.com" else D + "/") if rel == "404.html" else "../" * rel.count("/")
        mod[rel] = max(page_modified(d) for d in deps)
        ctx = build_context(meta, body, rel, root, mod[rel])
        data = f' data-map="{esc(json.dumps(note, ensure_ascii=False, separators=(",", ":")))}"'
        doc = partials["head"] + '<body class="{{ body_class }}">\n' + partials["header"] + f'<main id="main"{data}>\n' + body + "</main>\n" + partials["footer"] + "</body>\n</html>\n"
        out = OUT / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        text = render(doc, ctx)
        hashes = script_hashes(text)
        all_hashes.update(hashes)
        text = text.replace("<!--CSP-->", f'<meta http-equiv="Content-Security-Policy" content="{CSP_BASE.format(hashes=" ".join(hashes))}">')
        out.write_text(text, encoding="utf-8")
        md = main_to_markdown(text, ctx["canonical"]) + f"\nSource: {ctx['canonical']}\n"
        out.with_suffix(".md").write_text(md, encoding="utf-8")
        metas[rel], mds[rel] = meta, md
    write_sitemap(mod, metas, mds)
    if site.get("cname"):
        (OUT / "CNAME").write_text(site["cname"] + "\n")
    # Header CSP adds what a <meta> policy can't: frame-ancestors and upgrade-insecure-requests.
    csp = CSP_BASE.format(hashes=" ".join(sorted(all_hashes))) + "; frame-ancestors 'none'; upgrade-insecure-requests"
    md_rules = "".join(f"\n/{n[:-5]}.md\n  Link: <{url_for(n)}>; rel=\"canonical\"\n  X-Robots-Tag: noindex\n" for n in mod if n != "404.html")
    fill = lambda t: t.replace("__DOMAIN__", D).replace("__CSP__", csp).replace("__EMAIL__", site["email"])
    for f in ("robots.txt", "_headers", ".htaccess"):
        t = fill((SRC / "static" / f).read_text(encoding="utf-8"))
        if f == "_headers":
            t += md_rules
        (OUT / f).write_text(t, encoding="utf-8")
    (OUT / ".well-known").mkdir()
    (OUT / ".well-known" / "security.txt").write_text(fill((SRC / "static" / "security.txt").read_text(encoding="utf-8")), encoding="utf-8")
    print(f"Done: {len(mod)} pages -> docs/")


if __name__ == "__main__":
    build()
