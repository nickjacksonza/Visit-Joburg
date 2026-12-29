"""The guide's pages and the data its map needs. build.py calls this; it runs on its own data only (standard library).

One map sits beside every page. A page tells the map what to raise through a small JSON note on <main data-map="...">:
areas (ids to raise), pins (place ids), sel (one place to point at), fit (ids to frame), events (pins for events),
gautrain, trail (true to draw the line), stay (an area shown with the Gautrain) and streets (a close-up id).
"""
import datetime, html, json, math, re

esc = html.escape
B = None  # build.py's module globals, set by setup()
DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]
STATIONS = {}
GEO = {}
MOODS = DAYPLANS = REGULAR = TOURS = SOURCES = None
COLOUR = {}
SHORT_STATION = {"O.R. Tambo International Airport": "O.R. Tambo Airport", "Park": "Park Station"}
FAR_STATIONS = ("hat", "pta", "cen")
ARRIVALS = ["sandown", "rosebank", "braamfontein", "melrose", "parkhurst", "melville", "maboneng", "fourways", "bryanston", "morningside", "illovo", "houghton", "orlando-west", "halfway-house"]
STAY_NAMES = {"sandown": "Sandton (centre)", "orlando-west": "Soweto (Orlando West)", "halfway-house": "Midrand"}
STAY_AT = {"sandown": "sandton-city", "rosebank": "the-zone-rosebank"}  # where visitors stay in these areas, rather than the suburb's middle


def fail(m):
    raise SystemExit(m)


# ---------------------------------------------------------------- set-up
def xy(g):
    p = B["MAP_PROJ"]
    return [round(((g["lng"] - p["lng0"]) * p["kx"] - p["ox"]) * 10, 1), round((-(g["lat"] - p["lat0"]) * p["ky"] - p["oy"]) * 10, 1)]


def km(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1]) / 10


def say(d):
    return f"{max(100, round(d * 10) * 100)} m" if d < .95 else f"{d:.1f}".replace(".0", "") + " km" if d < 10 else f"{round(d)} km"


def lum(c):
    f = lambda v: v / 255 / 12.92 if v / 255 <= .04 else ((v / 255 + .055) / 1.055) ** 2.4
    return .2126 * f(c[0]) + .7152 * f(c[1]) + .0722 * f(c[2])


def setup(b):
    global B, MOODS, DAYPLANS, REGULAR, TOURS, SOURCES
    B = b
    src = B["SRC"]
    GEO.update(json.loads((src / "map" / "hexes.json").read_text(encoding="utf-8")))
    for s in json.loads((src / "map" / "source" / "gautrain.json").read_text(encoding="utf-8"))["stations"]:
        n = s["name"].replace(" Station", "")
        STATIONS[s["id"][4:].lower()] = {"n": SHORT_STATION.get(n, n), "p": xy(s), "g": [s["lat"], s["lng"]]}
    data = json.loads((src / "data" / "moods.json").read_text(encoding="utf-8"))
    MOODS, DAYPLANS = data["moods"], data["days"]
    lists = {l["id"]: l for l in B["AREAS"]["lists"]}
    att = {a["id"]: a for a in B["ATTRACTIONS"]}
    B["ATT"], B["LISTS"] = att, lists
    for a in att.values():
        w = f"attractions.json: {a['name']}"
        if "closed" in a and not (isinstance(a["closed"], list) and all(isinstance(d, int) and 0 <= d <= 6 for d in a["closed"]) and a.get("closed_source", "").startswith("https://")):
            fail(f"{w}: closed is a list of weekdays (0 is Sunday) and needs closed_source, a link to where it was checked")
        if "notice" in a and not (a["notice"].get("text") and re.fullmatch(r"\d{4}-\d\d-\d\d", a["notice"].get("until", ""))):
            fail(f"{w}: a notice needs text and until (a date)")
    for m in MOODS:
        w = f"moods.json: {m.get('id')}"
        if m.get("list") and m["list"] not in lists:
            fail(f"{w}: no area list called {m['list']}")
        if any(p not in att for p in m.get("places", [])) or any(t not in B["TAGS"] for t in m.get("tags", [])):
            fail(f"{w}: unknown place or tag")
    for d in DAYPLANS:
        if any(p not in att for p in d["stops"]) or d["start"] not in STATIONS or d["img"] not in B["IMAGES"]:
            fail(f"moods.json: {d['id']}: unknown stop, station or image")
    r = json.loads((src / "data" / "regular-events.json").read_text(encoding="utf-8"))
    REGULAR = r
    for e in r["events"] + B["EVENTS"]["events"]:
        if e.get("at") and not at(e["at"]):
            fail(f"{e['name']}: {e['at']!r} is not a place or area with a position")
        if e["url"][:8] != "https://":
            fail(f"{e['name']}: link must start with https://")
    TOURS = json.loads((src / "data" / "tours.json").read_text(encoding="utf-8"))
    SOURCES = json.loads((src / "data" / "event-sources.json").read_text(encoding="utf-8"))["sources"]
    check_tours()
    check_sources()
    for pid, cs in GEO["colours"].items():
        COLOUR[pid] = cs[len(cs) // 2]


def check_tours():
    seen, moods = set(), {m["id"] for m in MOODS}
    for x in TOURS["tours"] + TOURS["undated"]:
        w = f"tours.json: {x.get('name') or x.get('id')}"
        if not x.get("id") or x["id"] in seen or not x.get("name") or not x.get("summary") or not x.get("url", "").startswith(TOURS["operator"]["url"]):
            fail(f"{w}: needs its own id, a name, a summary and a link to the operator's site")
        seen.add(x["id"])
        if any(p not in B["ATT"] for p in x.get("places", [])) or any(a not in B["PLACES"] and a not in B["LISTS"] for a in x.get("areas", [])) or any(m not in moods for m in x.get("moods", [])):
            fail(f"{w}: unknown place, area or mood")
        if x.get("days") is not None and not all(isinstance(d, int) and 0 <= d <= 6 for d in x["days"]):
            fail(f"{w}: days is a list of weekdays (0 is Sunday), or null when they are not known")


def host(u):
    return u.split("/")[2].removeprefix("www.")


def check_sources():
    ids = [s["id"] for s in SOURCES]
    for s in SOURCES:
        if s["kind"] not in ("organiser", "listing", "tickets", "ideas") or not s["url"].startswith("https://") or not s["covers"] or ids.count(s["id"]) > 1:
            fail(f"event-sources.json: {s['id']}: needs its own id, an https link, covers, and a kind (organiser, listing, tickets or ideas)")
    known = {host(s["url"]) for s in SOURCES}
    for e in REGULAR["events"] + B["EVENTS"]["events"]:  # a note only, so the owner's editor can still publish a new event
        if host(e["url"]) not in known:
            print(f"  note: {e['name']} links to {host(e['url'])}, which is not in event-sources.json")


def at(i):
    """A place's or an area's position on the map, by id."""
    x = B["ATT"].get(i) or B["PLACES"].get(i)
    return xy(x["geo"]) if x and x.get("geo") else None


def drawn(i):
    return i in GEO["areas"]


def members(i):
    """The suburbs that rise for an area. Soweto, Sandton and The Parks are names for groups of suburbs."""
    if drawn(i):
        return [i]
    if i == "soweto":
        return [p for p, x in B["PLACES"].items() if x["region"] == "soweto" and drawn(p)]
    return [a for a in B["LISTS"][i]["areas"] if drawn(a)] if i in B["LISTS"] else []


def tone(i):
    m = members(i)
    return COLOUR[m[len(m) // 2]] if m else "#8fb49d"


def colours_css():
    """One class per area with its colour on the map, and a header colour that its text reads on at 4.6 to 1 or better."""
    out = []
    for i in list(B["PLACES"]) + [l for l in B["LISTS"] if l not in B["PLACES"]]:
        h = tone(i)
        c = [int(h[k:k + 2], 16) for k in (1, 3, 5)]
        dark = (lum(c) + .05) / .0703 >= 4.7
        while not dark and 1.05 / (lum(c) + .05) < 4.6:
            c = [v * .97 for v in c]
        out.append(f".c-{i}{{--c:{h};--h:#{''.join(f'{round(v):02x}' for v in c)};--on:{'#0c2b1c' if dark else '#ffffff'}}}")
    return "\n".join(out)


# ---------------------------------------------------------------- facts about places
def nearest_station(p):
    k = min((k for k in STATIONS if k not in FAR_STATIONS), key=lambda k: km(p, STATIONS[k]["p"]))
    return k, STATIONS[k], km(p, STATIONS[k]["p"])


def guide_places():
    """Attractions with a write-up and a position: each has its own page."""
    return [a for a in B["ATTRACTIONS"] if a["summary"] and a["geo"]]


def has_place_page(a):
    return bool(a["summary"] and a["geo"])


def closest(p, n, skip=(), within=999):
    rows = sorted(((km(p, xy(a["geo"])), a) for a in guide_places() if a["id"] not in skip), key=lambda r: r[0])
    return [r for r in rows if r[0] < within][:n]


def where(a):
    return B["PLACES"][a["area"]]["name"] if a["area"] else a.get("label") or "Outside the city"


def closeup_at(p):
    for c in B["CLOSEUPS"]:
        x, y, w, h = B["closeups"].box(c, B["MAP_PROJ"])
        if x < p[0] < x + w and y < p[1] < y + h:
            return c


def text_of(p):
    """An area's summary without the note to editors about sights."""
    return re.sub(r"[^.]*We list no [^.]*sights here yet[^.]*\.\s?", "", p["summary"] or "").strip()


def thin(p):
    """An area with nothing of its own to say yet. Its page helps visitors on the map but stays out of search."""
    return not text_of(p) or (text_of(p) != (p["summary"] or "").strip() and not B["places_here"](p))


# ---------------------------------------------------------------- pieces of a page
def hexa(i, cls=""):
    return f'<i class="hex c-{i}{" " + cls if cls else ""}"></i>'


def add_btn(a):
    return f'<button type="button" class="add js" data-add="{a["id"]}" aria-label="Add {esc(a["name"])} to my day">+</button>'


def place_li(a, root, sub=None):
    thumb = B["thumb"](a["img"], root) if a.get("img") else hexa(a["area"]) if a["area"] else '<i class="hex"></i>'
    return f'<li><a href="{root}places/{a["id"]}.html">{thumb}<span class="t"><b>{esc(a["name"])}</b><span>{esc(sub or where(a))}</span></span></a>{add_btn(a)}</li>'


def places_ul(rows, root):
    return f'<ul class="list">{"".join(rows)}</ul>' if rows else ""


def area_li(i, root):
    p = B["PLACES"][i]
    sub = text_of(p) or (("Known for " + ", ".join(B["TAGS"][t].lower() for t in p["tags"])) if p["tags"] else "Mostly homes and local shops")
    return f'<li><a href="{root}neighbourhoods/{i}.html">{hexa(i)}<span class="t"><b>{esc(p["name"])}</b><span>{esc(sub)}</span></span></a></li>'


def price_text(e):
    return "Price not listed" if e["price"] is None else "Free" if e["price"] == 0 else "From " + B["rands"](e["price"])


def day_name(d, year=False):
    return d.strftime("%A %-d %B" + (" %Y" if year else ""))


def event_when(e):
    s, t = datetime.datetime.fromisoformat(e["start"]), datetime.datetime.fromisoformat(e["end"])
    clock = "" if s.strftime("%H:%M") == "00:00" else f", {s:%H:%M}" + (f" to {t:%H:%M}" if s.date() == t.date() else "")
    if s.date() == t.date():
        return day_name(s, True) + clock
    return f'{s.strftime("%-d %B" if s.year == t.year else "%-d %B %Y")} to {t.strftime("%-d %B %Y")}' + (f", from {s:%H:%M}" if clock else "")


def map_btn(e, root):
    if not e.get("at"):
        return ""
    note = {"events": [[e["id"], e["name"], e["at"]]], "areas": members(e["at"]), "pins": []}
    return f'<button type="button" class="link js" data-show="{esc(json.dumps(note, ensure_ascii=False))}">Show on the map<span class="visually-hidden">: {esc(e["name"])}</span></button>'


def event_link(e):
    return f'<a href="{esc(e["url"])}" rel="noopener">Check before you go<span class="visually-hidden">: {esc(e["name"])}</span></a>'


def event_li(e, root):
    a = B["ATT"].get(e.get("at"))
    spot = f'<a href="{root}places/{a["id"]}.html">{esc(e["street"])}</a>' if a and has_place_page(a) else esc(e["street"])
    return (f'<li id="{e["id"]}" data-ev="{e["id"]}" data-end="{e["end"][:10]}"><h3>{esc(e["name"])}</h3><p class="when"><time datetime="{e["start_iso"]}">{event_when(e)}</time></p>'
            f'<p class="soft">{spot}, {esc(e["place"])}. {price_text(e)}</p><p>{esc(e["description"])}</p><div class="row">{map_btn(e, root)}{event_link(e)}</div></li>')


def regular_when(e):
    if e.get("weekly"):
        return "Every " + " and ".join(DAYS[d] for d in e["weekly"])
    return f'{["First", "Second", "Third", "Fourth"][e["monthly"][1] - 1]} {DAYS[e["monthly"][0]]} of the month'


def regular_li(e, root):
    pause = f'<p class="when" data-end="{e["back"]}">On a break until {day_name(datetime.date.fromisoformat(e["back"]))}</p>' if e.get("back", "") >= datetime.date.today().isoformat() else ""
    return (f'<li id="{e["id"]}" data-ev="{e["id"]}"><h3>{esc(e["name"])}</h3><p class="when">{regular_when(e)}, {esc(e["time"][0].lower() + e["time"][1:])}</p>'
            f'{pause}<p class="soft">{esc(e["where"])}. {esc(e["cost"])}</p><p>{esc(e["description"])}</p><div class="row">{map_btn(e, root)}{event_link(e)}</div></li>')


def on_here(ids, root):
    """Dated events and regular ones at any of these places or areas."""
    here = set(ids) | {a["id"] for a in B["ATTRACTIONS"] if a["area"] in ids}
    rows = [event_li(e, root) for e in B["upcoming_events"]() if e.get("at") in here] + [regular_li(e, root) for e in REGULAR["events"] if e.get("at") in here]
    return f'<h2>What’s on here</h2><ul class="ev">{"".join(rows)}</ul>' if rows else ""


def tour_days(t):
    d = t.get("days")
    if not d:
        return "Ask which days it runs"
    if len(d) == 7:
        return "Every day"
    if sorted(d) == [1, 2, 3, 4, 5, 6]:
        return "Monday to Saturday"
    n = [DAYS[x] for x in sorted(d, key=lambda x: (x + 6) % 7)]
    return ", ".join(n[:-1]) + " and " + n[-1] if len(n) > 1 else n[0]


def tour_facts(t):
    return tour_days(t) + (f', {t["length"]}' if t["length"] else "") + f'. Starts at {t["start"]}.'


def tours_for(places=(), areas=(), mood=None):
    """The operator's tours that go to any of these places or areas, or suit a mood. The order in tours.json is kept."""
    ps, ars = set(places), set(areas)
    return [t for t in TOURS["tours"] if ps & set(t["places"]) or ars & set(t["areas"]) or mood in t["moods"]]


def guided(ts, root, title="Go with a local guide", n=3, lead=""):
    """Our recommended tours, with links to book. The link to our connection with the operator always goes with them."""
    if not ts:
        return ""
    rows = "".join(f'<li><a href="{esc(t["url"])}" rel="noopener"><span class="t"><b>{esc(t["name"])}</b><span>{esc(tour_facts(t))}</span></span></a></li>' for t in ts[:n])
    return (f'<section class="guided"><h2>{esc(title)}</h2>{lead}<ul class="list">{rows}</ul><p class="small">Tours by Dlala Nje, our first choice. Book on their site. '
            f'<a href="{root}about.html#dlala-nje">How we’re connected</a>. <a href="{root}tours.html">See all their tours</a>.</p></section>')


def tour_li(t, root):
    where_ = [B["ATT"][p] for p in t["places"]]
    links = ", ".join(f'<a href="{root}places/{a["id"]}.html">{esc(a["name"])}</a>' for a in where_)
    return (f'<li id="{t["id"]}"><h3>{esc(t["name"])}</h3><p class="when">{esc(tour_facts(t))}</p><p>{esc(t["summary"])}</p>' + (f'<p class="soft">In this guide: {links}.</p>' if links else "")
            + f'<div class="row"><a class="btn" href="{esc(t["url"])}" rel="noopener">Times and booking<span class="visually-hidden">: {esc(t["name"])}</span></a></div></li>')


def tours_html(root):
    return f'<ul class="ev">{"".join(tour_li(t, root) for t in TOURS["tours"])}</ul>'


def undated_html(root):
    """The operator's events with no date yet. They are never given one here, and they stay out of the schema."""
    rows = "".join(f'<li id="{t["id"]}"><h3>{esc(t["name"])}</h3><p class="when">Date to be announced</p><p>{esc(t["summary"])}</p><div class="row"><a href="{esc(t["url"])}" rel="noopener">Ask for the next date<span class="visually-hidden">: {esc(t["name"])}</span></a></div></li>' for t in TOURS["undated"])
    return f'<ul class="ev">{rows}</ul>'


def undated_here(i):
    ts = [t for t in TOURS["undated"] if i in t["places"]]
    return ('<ul class="plain">' + "".join(f'<li><a href="{esc(t["url"])}" rel="noopener">{esc(t["name"])}</a>. {esc(t["summary"])} Date to be announced.</li>' for t in ts) + "</ul>") if ts else ""


def sources_html(kind):
    rows = "".join(f'<li id="{s["id"]}"><a href="{esc(s["url"])}" rel="noopener">{esc(s["name"])}</a>. {esc(s["covers"])}.</li>' for s in SOURCES if s["kind"] == kind)
    return f'<ul class="plain">{rows}</ul>'


def closures_html(root):
    """Every closing day we have checked, with the page it came from."""
    today = datetime.date.today().isoformat()
    rows = ""
    for a in B["ATTRACTIONS"]:
        if a.get("closed_source"):
            days = "Closed on " + " and ".join(DAYS[d] + "s" for d in a["closed"]) + ". " if a.get("closed") else ""
            now = f'<span data-end="{a["notice"]["until"]}">{esc(a["notice"]["text"])} </span>' if a.get("notice") and a["notice"]["until"] >= today else ""
            rows += f'<li><a href="{root}places/{a["id"]}.html">{esc(a["name"])}</a>. {days}{now}<a href="{esc(a["closed_source"])}" rel="noopener">Where we checked<span class="visually-hidden">: {esc(a["name"])}</span></a></li>'
    return f'<ul class="plain">{rows}</ul>'


def back(href, label):
    return f'<a class="back" href="{href}" data-back>‹ {esc(label)}</a>'


def directions(g):
    return f'https://www.google.com/maps/dir/?api=1&amp;destination={g["lat"]},{g["lng"]}'


def clip(s, n=165):
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(". ", 1)[0]
    return cut + "." if len(cut) >= 60 else s[:n - 3].rsplit(" ", 1)[0].rstrip(",;") + "..."


def describe(name, text, tail):
    d = clip(text)
    return d if len(d) >= 70 else clip(f"{name}: {d} {tail}")


# ---------------------------------------------------------------- pages
def place_page(a):
    root, p = "../", xy(a["geo"])
    k, st, d = nearest_station(p)
    near = closest(p, 4, {a["id"]})
    c = closeup_at(p)
    note = ""
    today = datetime.date.today().isoformat()
    if a.get("notice") and a["notice"]["until"] >= today:
        note = f'<p class="note" data-end="{a["notice"]["until"]}">{esc(a["notice"]["text"])} <a href="{a["closed_source"]}" rel="noopener">Where we checked</a></p>'
    elif a.get("closed"):
        note = f'<p class="note">Listed as closed on {" and ".join(DAYS[x] + "s" for x in sorted(a["closed"], key=lambda x: (x + 6) % 7))}. <a href="{a["closed_source"]}" rel="noopener">Where we checked</a></p>'
    rail = (f'{esc(st["n"])} is nearest, {say(d)} away in a straight line.' + ("" if d < 1 else " Take a ride from there.")) if d < 15 else "No station nearby. Go by car or on a tour."
    body = (f'<figure class="photo">{B["img"](a["img"], root, eager=True)}</figure>' if a.get("img") else "") + back(root + "things-to-do.html", "All places")
    body += f'<h1>{esc(a["name"])}</h1><p>' + (f'<a href="{root}neighbourhoods/{a["area"]}.html">{esc(where(a))}</a>' if a["area"] else esc(where(a))) + "</p>" + note
    body += f'<p>{esc(a["summary"])}</p><div class="row"><button type="button" class="btn js" data-add="{a["id"]}" data-word>Add to my day</button><a class="btn two" href="{directions(a["geo"])}" rel="noopener">Directions</a>'
    body += (f'<a class="btn two" href="{root}streets/{c["id"]}.html#{a["id"]}">See its streets</a>' if c else "") + "</div>"
    rows = [("Address", esc(a["street"]))] if a.get("street") else []
    rows += [("Gautrain", rail), ("Hours", "Hours and prices change, so check with the place before you go.")]
    body += '<dl class="facts">' + "".join(f"<div><dt>{x}</dt><dd>{y}</dd></div>" for x, y in rows) + "</dl>"
    ud = undated_here(a["id"])
    body += guided(tours_for([a["id"]]), root, "Go with a local guide") + on_here([a["id"]], root)
    body += (f"<h2>With Dlala Nje, on special days</h2>{ud}" if ud else "") + "<h2>Closest to it</h2>" + places_ul([place_li(q, root, say(x) + " away") for x, q in near], root)
    m = {"sel": a["id"], "pins": [q["id"] for x, q in near if x < 6], "fit": [a["id"]] + [q["id"] for x, q in near[:3] if x < 4]} if a["area"] else {"sel": a["id"], "fit": [a["id"], "hillbrow"]}
    return {"title": a["name"], "crumb": a["name"], "kind": "place", "place": a["id"],
            "description": describe(a["name"], a["summary"], "Where it is on the map, how to get there and what is close by.")}, body, m


def area_header(name, i, sub, root):
    return f'<div class="flood c-{i}">{back(root + "neighbourhoods.html", "All areas")}<h1>{esc(name)}</h1><p>{esc(sub)}</p></div>'


def area_parts(i, root="../"):
    """The top and the foot of an area's page. A page in src/pages/neighbourhoods/ puts its own text between them."""
    p = B["PLACES"][i]
    up = members(i)
    here = [a for a in guide_places() if a["area"] in up]
    pos = at(i) or (at(up[len(up) // 2]) if up else None)
    region = B["REGIONS"][p["region"]]
    sub = ("South-west of the city centre" if region["name"] == p["name"] else region["name"]) + (f'. Also called {", ".join(p["aka"])}' if p.get("aka") else "")
    head = area_header(p["name"], i, sub, root)
    lead = text_of(p)
    near = closest(pos, 4) if pos and not here else []
    if not lead:
        lead = f'We haven’t written about {p["name"]} yet.' + (" Here is what’s closest." if near else "")
    moods = [m for m in MOODS if set(m.get("tags", [])) & set(p["tags"])]
    tags = f'<ul class="tags">{"".join(f"""<li><a href="{root}things-to-do/{m["id"]}.html">{esc(m["name"])}</a></li>""" for m in moods)}</ul>' if moods else ""
    tags += guided(tours_for(areas=[i]), root)
    if here:
        tags += f'<h2>In {esc(p["name"])}</h2>' + places_ul([place_li(a, root, clip(a["summary"], 110) if a["area"] == i else where(a)) for a in here], root)
    if near:
        tags += "<h2>Closest places to visit</h2>" + places_ul([place_li(a, root, f"{say(d)} away, in {where(a)}" if a["area"] else say(d) + " away") for d, a in near], root)
    foot = on_here([i] + up, root)
    if pos:
        k, st, d = nearest_station(pos)
        foot += f'<h2>Nearest Gautrain</h2><p>' + (f'{esc(st["n"])}, {say(d)} from the middle of {esc(p["name"])} in a straight line.' if d < 15 else "No station nearby. You’ll need a car or a ride.") + "</p>"
        c = closeup_at(pos)
        if c:
            foot += f'<p><a class="btn two" href="{root}streets/{c["id"]}.html">See the streets of {esc(c["name"])}</a></p>'
    if len(up) > 1:
        foot += f'<h2>Suburbs in {esc(p["name"])}</h2><ul class="tags">' + "".join(f'<li><a href="{root}neighbourhoods/{a}.html">{esc(B["PLACES"][a]["name"])}</a></li>' for a in up) + "</ul>"
    groups = [l for l in B["AREAS"]["lists"] if l["picker"] and i in l["areas"] and l["id"] != i]
    if groups:
        foot += "<p>Locals also count it as part of " + " and ".join(f'<a href="{root}neighbourhoods/{l["id"]}.html">{esc(l["name"])}</a>' for l in groups) + ".</p>"
    m = {"areas": up, "pins": [a["id"] for a in here] or [a["id"] for _, a in near[:3]], "fit": up + [a["id"] for a in here]} if up else {}
    return head, lead, tags, foot, m


def area_page(i):
    p = B["PLACES"][i]
    head, lead, tags, foot, m = area_parts(i)
    meta = {"title": f'{p["name"]}, Johannesburg', "crumb": p["name"], "kind": "neighbourhood", "place": i,
            "description": describe(p["name"], text_of(p) or f'{p["name"]} is an area of Johannesburg.', "See it on the map, with the closest places to visit and the nearest Gautrain station.")}
    if thin(p):
        meta["robots"] = "noindex, follow"
    return meta, head + f"<p>{esc(lead)}</p>" + tags + foot, m


def group_page(l):
    """An area list the owner shows in the picker that isn't an area itself, such as Town or Randburg."""
    root, up = "../", [a for a in l["areas"] if drawn(a)]
    here = [a for a in guide_places() if a["area"] in l["areas"]]
    aka = f'Also called {" and ".join(l["aka"])}' if l["aka"] else "A name locals use for a group of suburbs"
    names = [B["PLACES"][a]["name"] for a in l["areas"]]
    lead = f'{l["name"]} takes in {", ".join(names[:-1])} and {names[-1]}.'
    body = area_header(l["name"], l["id"], aka, root) + f"<p>{esc(lead)}</p>"
    c = next((c for c in B["CLOSEUPS"] if c["id"] == l["id"]), None)
    if c:
        body += f'<p><a class="btn" href="{root}streets/{c["id"]}.html">See the streets of {esc(c["name"])}</a></p>'
    body += guided(tours_for(areas=[l["id"]]), root)
    body += (f'<h2>In {esc(l["name"])}</h2>' + places_ul([place_li(a, root) for a in here], root) if here else "") + "<h2>Its suburbs</h2>" + places_ul([area_li(a, root) for a in l["areas"]], root) + on_here(up, root)
    return {"title": f'{l["name"]}, Johannesburg', "crumb": l["name"], "kind": "page", "description": clip(f'{lead} See them on the map, with the places to visit in each.')}, body, {"areas": up, "pins": [a["id"] for a in here], "fit": up}


def mood_parts(m):
    if m.get("places"):
        ps = [B["ATT"][p] for p in m["places"]]
    else:
        ps = sorted((a for a in guide_places() if set(a["tags"]) & set(m.get("tags", []))), key=lambda a: not a.get("featured"))
    ps = [a for a in ps if has_place_page(a)]
    ars = B["LISTS"][m["list"]]["areas"] if m.get("list") else list(dict.fromkeys(a["area"] for a in ps if a["area"]))
    return ps, [a for a in ars if drawn(a)]


def extra_lists():
    """Lists the owner marks for the panel that no mood uses: each still gets a page, so a new list shows up by itself."""
    used = {m.get("list") for m in MOODS}
    return [{"id": l["id"], "name": l["name"], "list": l["id"], "places": [a["id"] for a in guide_places() if a["area"] in l["areas"] and a.get("featured")], "text": f'{l["name"]} in Johannesburg, by suburb.'}
            for l in B["AREAS"]["lists"] if l["panel"] and not l["picker"] and l["id"] not in used]


def mood_page(m):
    root = "../"
    ps, ars = mood_parts(m)
    inside, out = [a for a in ps if a["area"]], [a for a in ps if not a["area"]]
    body = back(root + "index.html", "All moods") + f'<h1>{esc(m["name"])}</h1><p class="lead">{esc(m["text"])}</p>'
    if m.get("trail"):
        body += f'<p><a class="btn two" href="{root}green-route.html">Read about the Green Route</a></p>'
    body += guided(tours_for(mood=m["id"]), root)
    if inside:
        body += "<h2>Places</h2>" + places_ul([place_li(a, root) for a in inside], root)
    if out:
        body += "<h2>Out of town</h2>" + places_ul([place_li(a, root) for a in out], root)
    body += "<h2>Areas that rise on the map</h2>" + places_ul([area_li(a, root) for a in ars], root)
    return ({"title": f'{m["name"]} in Johannesburg' if "Joburg" not in m["name"] else m["name"], "crumb": m["name"], "kind": "mood", "mood": m["id"],
             "description": describe(m["name"], m["text"], "Places and areas in Johannesburg, shown on the map.")},
            body, {"areas": ars, "pins": [a["id"] for a in inside], "fit": ars, "trail": bool(m.get("trail"))})


def street_page(c):
    root = "../"
    x, y, w, h = B["closeups"].box(c, B["MAP_PROJ"])
    inside = lambda p: p and x < p[0] < x + w and y < p[1] < y + h
    here = [a for a in guide_places() if inside(xy(a["geo"]))]
    ars = sorted((i for i in B["PLACES"] if drawn(i) and inside(at(i))), key=lambda i: B["PLACES"][i]["name"])
    st = [s for s in STATIONS.values() if inside(s["p"])]
    name = c["name"]
    body = back(root + "neighbourhoods.html", "All areas") + f"<h1>{esc(name)}, street by street</h1>"
    body += f'<p class="lead">Real streets, buildings and parks. Move the map with a finger or the mouse, and zoom in to read the smaller street names.</p>'
    body += '<ul class="tags">' + "".join(f'<li><a href="{root}streets/{o["id"]}.html"{" aria-current=page" if o is c else ""}>{esc(o["name"])}</a></li>' for o in B["CLOSEUPS"]) + "</ul>"
    body += guided(tours_for(areas=[c["id"]]), root)
    if here:
        body += "<h2>Places on these streets</h2>" + places_ul([place_li(a, root) for a in here], root)
    if st:
        body += f'<h2>Gautrain</h2><p>{" and ".join(s["n"] + ("" if "Station" in s["n"] else " station") for s in st)} {"are" if len(st) > 1 else "is"} on this map. <a href="{root}gautrain.html">Read the Gautrain guide</a>.</p>'
    else:
        k, s, d = nearest_station([x + w / 2, y + h / 2])
        body += f'<h2>Gautrain</h2><p>There is no station here. {esc(s["n"])} is nearest, {say(d)} from the middle in a straight line. <a href="{root}gautrain.html">Read the Gautrain guide</a>.</p>'
    body += "<h2>Suburbs here</h2>" + '<ul class="tags">' + "".join(f'<li><a href="{root}neighbourhoods/{i}.html">{esc(B["PLACES"][i]["name"])}</a></li>' for i in ars) + "</ul>"
    body += '<p class="small">Streets and buildings are from OpenStreetMap, which volunteers draw. Some buildings are missing. All buildings are shown at one height.</p>'
    names = ", ".join(B["PLACES"][i]["name"] for i in ars[:5])
    return {"title": f"{name} Street Map", "crumb": f"{name} streets", "kind": "page", "description": clip(f"A street map of {name} in Johannesburg, with its buildings, parks and places to visit. It covers {names} and more.")}, body, {"streets": c["id"], "pins": [a["id"] for a in here], "gautrain": bool(st)}


def pages():
    """Every page the data makes by itself: (path, front matter, body, map note, the file it depends on)."""
    data = B["SRC"] / "data"
    out = [(f'places/{a["id"]}.html', *place_page(a), data / "attractions.json") for a in guide_places()]
    out += [(f"neighbourhoods/{i}.html", *area_page(i), data / "neighbourhoods.json") for i, p in B["PLACES"].items() if not B["has_source"](p)]
    out += [(f'neighbourhoods/{l["id"]}.html', *group_page(l), B["AREAS_FILE"]) for l in B["AREAS"]["lists"] if l["picker"] and l["id"] not in B["PLACES"]]
    out += [(f'things-to-do/{m["id"]}.html', *mood_page(m), data / "moods.json") for m in MOODS + extra_lists()]
    out += [(f'streets/{c["id"]}.html', *street_page(c), data / "map.json") for c in B["CLOSEUPS"]]
    return out


# ---------------------------------------------------------------- fragments for pages in src/pages
def trio(ids):
    c = list(dict.fromkeys(ids))
    return f'<span class="trio" aria-hidden="true">{"".join(hexa(c[i]) for i in (0, len(c) // 2, len(c) - 1))}</span>'


def moods_html(root):
    return '<ul class="moods">' + "".join(f'<li><a href="{root}things-to-do/{m["id"]}.html">{trio(mood_parts(m)[1])}{esc(m["name"])}</a></li>' for m in MOODS) + "</ul>"


def more_lists_html(root):
    x = extra_lists()
    return '<ul class="tags">' + "".join(f'<li><a href="{root}things-to-do/{m["id"]}.html">{esc(m["name"])}</a></li>' for m in x) + "</ul>" if x else ""


def days_html(root):
    rows = ""
    for d in DAYPLANS:
        stops = ", ".join(f'<a href="{root}places/{s}.html">{esc(B["ATT"][s]["name"])}</a>' for s in d["stops"])
        rows += (f'<li>{B["thumb"](d["img"], root)}<div><h3>{esc(d["name"])}</h3><p>{esc(d["text"])}</p><p class="small">{stops}</p>'
                 f'<button type="button" class="link js" data-ready="{d["id"]}">Use this day<span class="visually-hidden">: {esc(d["name"])}</span></button></div></li>')
    return f'<ul class="days">{rows}</ul>'


def events_html(root, n=None):
    evs = B["upcoming_events"]()
    evs = evs[:n] if n else evs
    return f'<ul class="ev">{"".join(event_li(e, root) for e in evs)}</ul>' if evs else "<p>No dated events are listed right now. The regular ones run all year.</p>"


def regular_html(root):
    return f'<ul class="ev">{"".join(regular_li(e, root) for e in REGULAR["events"])}</ul>'


def all_places_html(root):
    out = ""
    for m in MOODS:
        if m.get("tags"):
            ps = mood_parts(m)[0]
            out += f'<h2 id="{m["id"]}">{esc(m["name"])}</h2>' + places_ul([place_li(a, root) for a in ps], root)
    rest = {a["id"] for a in guide_places()} - {a["id"] for m in MOODS if m.get("tags") for a in mood_parts(m)[0]}
    if rest:
        out += "<h2>More places</h2>" + places_ul([place_li(a, root) for a in guide_places() if a["id"] in rest], root)
    return out


def directory_html(root):
    """Every area, grouped by part of the city. Colours match the map."""
    out = []
    for r in B["REGIONS"].values():
        l = sorted((p for p in B["PLACES"].values() if p["region"] == r["id"]), key=lambda p: p["name"])
        if l:
            lead = next((p["id"] for p in l if p["major"] and drawn(p["id"])), next((p["id"] for p in l if drawn(p["id"])), l[0]["id"]))
            links = "".join(f'<li><a href="{root}neighbourhoods/{p["id"]}.html">{"<strong>" if p["major"] else ""}{esc(p["name"])}{"</strong>" if p["major"] else ""}</a></li>' for p in l)
            out.append(f'<details class="fold"><summary>{hexa(lead)}{esc(r["name"])} ({len(l)})</summary><ul class="az">{links}</ul></details>')
    return "".join(out)


def groups_html(root):
    return places_ul([f'<li><a href="{root}neighbourhoods/{l["id"]}.html">{hexa(l["id"])}<span class="t"><b>{esc(l["name"])}</b><span>{len(l["areas"])} suburbs{". Also called " + esc(" and ".join(l["aka"])) if l["aka"] else ""}</span></span></a></li>'
                      for l in B["AREAS"]["lists"] if l["picker"]], root)


def streets_html(root):
    return '<ul class="tags">' + "".join(f'<li><a href="{root}streets/{c["id"]}.html">{esc(c["name"])}</a></li>' for c in B["CLOSEUPS"]) + "</ul>"


def arrivals_html(root):
    """The way in from the airport to each area visitors stay in. js/scripts.js turns the list into a picker."""
    air = STATIONS["ort"]["p"]
    change = {"ros": "Change at Sandton|Ride one stop to Rosebank.", "prk": "Change at Sandton|Ride two stops to Park Station.", "mid": "Change at Marlboro|Ride one stop north to Midrand."}
    out = ""
    for i in ARRIVALS:
        p = at(STAY_AT.get(i, i))
        name = STAY_NAMES.get(i, B["PLACES"][i]["name"])
        k, st, d = nearest_station(p)
        if k not in ("ort", "rho") and d < 9:
            steps = [("Follow the signs to the Gautrain", "The station is in the Central Terminal Building at O.R. Tambo. Pay at the gate with a Gautrain card or a contactless bank card."),
                     ("Take the train to Marlboro", "It is on the way to Sandton.") if k == "mid" else ("Take the train to Sandton", "About 15 minutes.")]
            if k in change:
                steps.append(tuple(change[k].split("|")))
            steps.append(("Walk, or take a short ride" if d < .9 else "Take a ride for the last stretch",
                          f'About {say(d)} from {st["n"]}{"" if "Station" in st["n"] else " station"} in a straight line. With luggage or after dark, ride.'))
        else:
            steps = [("Take a ride from the terminal", f"There is no Gautrain station close to {name}. Book Uber or Bolt in the app, or arrange a transfer with your hotel."),
                     ("Allow for traffic", f"It is {say(km(air, p))} in a straight line and further by road. Rush hour makes it much slower.")]
        li = "".join(f"<li><b>{esc(a)}</b> {esc(b)}</li>" for a, b in steps)
        out += f'<details class="fold way" data-stay="{i}"><summary>To {esc(name)}</summary><ol class="steps">{li}</ol></details>'
    return f'<div id="ways">{out}</div>'


def near_trail_html(root):
    """Places within 700 m of the Green Route, from its real line."""
    pts = [xy({"lng": q[0], "lat": q[1]}) for l in json.loads(B["trail"].SOURCE.read_text(encoding="utf-8"))["lines"] for q in l["pts"]]
    rows = sorted(((min(km(xy(a["geo"]), q) for q in pts), a) for a in guide_places() if a["area"]), key=lambda r: r[0])
    return places_ul([place_li(a, root, f"{say(d)} from the route, in {where(a)}") for d, a in rows if d < .7], root)


def trail_parks_html():
    names = []
    for k in json.loads(B["trail"].SOURCE.read_text(encoding="utf-8"))["parks"]:
        if k["name"] and k["name"] not in names:
            names.append(k["name"])
    return '<ul class="plain">' + "".join(f"<li>{esc(n)}</li>" for n in names) + "</ul>"


# ---------------------------------------------------------------- data for the map
def write_data(out):
    """docs/map/guide.json (names, positions, events, search), city.json (the 1 km hexagons and the lines) and
    region.json (the 420 m hexagons, loaded on the first zoom). Heights come from the Copernicus survey."""
    import xml.etree.ElementTree as ET
    hx, places = GEO, B["PLACES"]
    ids = list(places)
    n = {i: k for k, i in enumerate(ids)}
    hts = B["heights"].web(hx, [])["areas"]
    reg = hx["levels"]["region"]
    fine = [[x, y, n[i], h, c[1:]] for i, cs in reg["areas"].items() for (x, y), h, c in zip(cs, hts[i], reg["colours"][i])]
    big = []
    for i, cs in hx["areas"].items():
        for (x, y), c in zip(cs, hx["colours"][i]):
            near = [f[3] for f in fine if abs(f[0] - x) < 6 and abs(f[1] - y) < 6] or [min(fine, key=lambda f: (f[0] - x) ** 2 + (f[1] - y) ** 2)[3]]
            big.append([x, y, n[i], round(sum(near) / len(near)), c[1:]])
    tree = ET.fromstring(B["MAP_SRC"].read_text(encoding="utf-8"))
    paths = {e.get("id"): e.get("d") for e in tree.iter() if e.get("id") and e.get("d")}

    def line(i):
        return [[[float(a), float(b)] for a, b in re.findall(r"(-?[\d.]+)[ ,](-?[\d.]+)", s)] for s in paths[i].split("M") if s.strip()]

    roads = [i for i in paths if i.startswith("road-") and not i.endswith("casing")]
    fast = [i for i in roads if i in ("road-m1", "road-m2", "road-ben-schoeman")]
    many = lambda l: [s for i in l for s in line(i) if len(s) > 1]
    t = B["trail"].web(B["MAP_PROJ"])
    gau = json.loads((B["SRC"] / "map" / "source" / "gautrain.json").read_text(encoding="utf-8"))["lines"]
    dump = lambda f, o: (out / f).write_text(json.dumps(o, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    dump("region.json", fine)
    dump("city.json", {"big": big, "ring": {k: line(f"ring-{k.lower()}") for k in ("N1", "N3", "N12")}, "fast": many(fast), "main": many([i for i in roads if i not in fast]),
                       "gautrain": [[xy({"lng": a, "lat": b}) for a, b in l["coordinates"]] for l in gau],
                       "trail": [[[round(float(a), 1), round(float(b), 1)] for a, b in re.findall(r"(-?[\d.]+) (-?[\d.]+)", s)] for s in t["line"].split("M") if s],
                       "parks": re.sub(r"(\.\d)\d", r"\1", t["parks"]), "parkNames": [[round(x, 1), round(y, 1), nm, side] for x, y, nm, side in t["names"]],
                       "stations": STATIONS,
                       "closeups": [{"id": c["id"], "n": c["name"], "box": B["closeups"].box(c, B["MAP_PROJ"]), "centre": B["closeups"].centre(c, B["MAP_PROJ"])} for c in B["CLOSEUPS"]]})
    ars = []
    for p in places.values():
        a = {"id": p["id"], "n": p["name"], "t": p["tags"]}
        if p.get("aka"):
            a["aka"] = p["aka"]
        if p["major"]:
            a["m"] = 1
        if drawn(p["id"]):
            a["p"] = at(p["id"])
        ars.append(a)
    pls = []
    for a in B["ATTRACTIONS"]:
        if a["geo"]:
            x = {"id": a["id"], "n": a["name"], "a": a["area"], "p": xy(a["geo"]), "g": [a["geo"]["lat"], a["geo"]["lng"]], "w": where(a), "t": a["tags"]}
            for k, v in (("aka", a.get("aka")), ("closed", a.get("closed")), ("notice", a.get("notice"))):
                if v:
                    x[k] = v
            if has_place_page(a):
                x["page"] = 1
            pls.append(x)
    evs = [{"id": e["id"], "n": e["name"], "from": e["start"][:10], "to": e["end"][:10], **({"days": e["days"]} if e.get("days") else {}), **({"at": e["at"]} if e.get("at") else {})} for e in B["upcoming_events"]()]
    evs += [{"id": e["id"], "n": e["name"], **{k: e[k] for k in ("weekly", "monthly", "skip_months", "back", "at") if e.get(k)}} for e in REGULAR["events"]]
    trs = [{"id": t["id"], "n": t["name"], "u": t["url"], "l": t["length"], "days": t["days"] or [], "places": t["places"]} for t in TOURS["tours"]]
    dump("guide.json", {"areas": ars, "places": pls, "events": evs, "tours": trs, "days": [{k: d[k] for k in ("id", "name", "stops", "start", "weekday")} for d in DAYPLANS],
                        "pages": [[m["name"], f'things-to-do/{m["id"]}.html', "Mood", " ".join(m.get("tags", []))] for m in MOODS + extra_lists()]
                        + [[l["name"], f'neighbourhoods/{l["id"]}.html', "Area", "|".join(l["aka"])] for l in B["AREAS"]["lists"] if l["picker"] and l["id"] not in places]
                        + [[c["name"] + " streets", f'streets/{c["id"]}.html', "Street map", ""] for c in B["CLOSEUPS"]]
                        + [["Tours with a local guide", "tours.html", "Tours", "dlala nje guided walking tour"], ["Event sources", "event-sources.html", "Help", "dates listings"]]
                        + [[t["name"], f'tours.html#{t["id"]}', "Tour with Dlala Nje", "guided walking tour"] for t in TOURS["tours"] + TOURS["undated"]]
                        + [["Gautrain guide", "gautrain.html", "Transport", "train airport station"], ["The Green Route", "green-route.html", "Trail", "braamfontein spruit cycling walking running trail"],
                           ["Common questions", "faq.html", "Help", "safe money cash days weather"]]})
