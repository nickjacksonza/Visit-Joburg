# How To Visit Joburg

An independent visitor's guide to Johannesburg. A fast, accessible static site built from the [my-site](https://github.com/nickjacksonza/my-site) schema, SEO and speed template, with one live map of the city beside every page: pick a mood, a place, a day or a street, and the map shows it.

The aim is 100 in every Lighthouse category, clean Rich Results Test output, and pages that answer engines can read. Working rules for anyone editing the code, people or Claude, are in [`CLAUDE.md`](CLAUDE.md).

## Quick start

    python3 build.py                        # src/ -> docs/ (Python 3 standard library only)
    python3 tools/check.py                  # headings, images, links, JSON-LD, contrast, sitemap, map colours
    python3 tools/check_schema_vocab.py     # every schema.org type and property exists (needs network)
    node tools/test_editor.js               # the two editors' rules, and that saves don't reformat their files
    cd docs && python3 -m http.server 3070  # then open http://localhost:3070
    python3 tools/test_site.py              # browses the site like a visitor, on four screen sizes (needs playwright)

Run the build and the checks before every commit, and commit `docs/` with your changes. GitHub Pages serves `docs/` from `main`.

## How the site is put together

| Folder | What's in it |
|--------|--------------|
| `src/pages/` | One HTML file per page, with front matter (title, description, kind). `kind` picks the page's schema. |
| `src/partials/` | The head, header and footer shared by every page. |
| `src/data/` | Data the developer edits (see below). |
| `content/` | Data the owner edits in the browser, through the editors at `/editor/`. |
| `src/map/` | The base map: the SVG, its sources and the hexagon data. See [`src/map/README.md`](src/map/README.md). |
| `css/`, `js/` | Readable sources. The build minifies them and adds a content hash to each URL. |
| `editor/` | The owner's editors: events and area lists. |
| `tools/` | The page generator (`guide.py`), checks, tests, images and the one-off map tools. |
| `deploy/proxmox/` | Settings and update script for the copy on the home server. |
| `docs/` | The built site. Generated: never edit by hand. |

`build.py` reads everything, checks it, and writes `docs/`. A bad entry in any data file stops the build with a plain message, so the live site keeps its last good version.

## The data files

| File | Holds | Edited by |
|------|-------|-----------|
| `src/data/site.json` | Site settings: name, contact details, nav, city, FAQs, blog posts, analytics ids | Developer |
| `src/data/neighbourhoods.json` | The tag list, the 9 parts of the city and every area (196): position, summary, tags | Developer |
| `src/data/attractions.json` | Every attraction once (28). Featured ones get a card and schema on the things-to-do page | Developer |
| `src/data/moods.json` | The moods on the home page and the ready-made days | Developer |
| `src/data/regular-events.json` | Weekly and monthly events, and the date all listings were checked | Developer |
| `src/data/map.json` | Map settings: hexagon sizes, the view frames, the landmark and the credit | Developer |
| `src/data/images.json` | Each image, its sizes and alt text | Developer |
| `content/events.json` | Events | Owner, at `/editor/` |
| `content/area-lists.json` | Area lists: popular names for groups of suburbs (The Parks, Town) and themes (Nightlife), each with a colour | Owner, at `/editor/area-lists.html` |

Each file keeps one item per line, so a change shows as one line on GitHub. A place is named in one file only, and every other file refers to it by `id`.

**Positions.** Each area and attraction has one `geo` (its centre) and a `geo_source` saying where the position came from. Examples are "OpenStreetMap", "Wikipedia: Kliptown" or "Owner: the corner of Waterfall Avenue and Athole Avenue". `geo` stays `null` until a place has been looked up. Never guess a position.

## Pages made from the data

Every written-up place, every area, every mood and every street close-up gets its own page from the data files. Four areas (Braamfontein, Fourways, Sandton and The Parks) also have their own text in `src/pages/neighbourhoods/`. An area with nothing to say yet still has a page, which shows the closest places and stays out of search.

## The map

- **Columns:** each hexagon stands at its real height above sea level, exaggerated. Its colour comes from its direction and distance from the centre, and the same colour marks that area's page.
- **Moods, places and days:** what a page is about rises, and the rest of the city dims.
- **Streets:** Town, Sandton Central, Rosebank and Randburg have real streets, buildings and parks. Use the buttons on the map, zoom in by hand, or press "See its streets" on a place.
- **Gautrain and Green Route:** switch either line on over any view. Each has a guide page.
- **My day:** collects stops, orders them, draws the route and warns about closing days. It is kept in the visitor's browser only.
- **Without script:** every page still reads in full, with a picture of the map.

The map's base file is our own SVG, true to geography (1 km = 10 units), which `tools/make_map.py` draws from OpenStreetMap data and the positions in the data files. The map tools need the network and `pip install shapely`; the site build never runs them.

    python3 tools/fetch_map_sources.py      # look up places without a position, and fill in geo
    python3 tools/fetch_map_sources.py --corner "Waterfall Avenue" "Athole Avenue"   # where two streets meet
    python3 tools/closeups.py               # fetch the street close-ups listed in src/data/map.json
    python3 tools/trail.py                  # fetch the Green Route
    python3 tools/heights.py                # fetch the heights
    python3 tools/make_map.py               # redraw the map, hexagons and audit (src/map/audit.md)

## The editors

Both editors live under `/editor/`, use one password, and save by committing their JSON file to `main`. The "Rebuild docs" workflow then rebuilds and publishes the site in one to three minutes. GitHub Pages can't password-protect a page, so the password unlocks an encrypted GitHub token kept in `editor/sealed.json`.

- **Events** (`/editor/`): add, change, hide or remove events.
- **Area lists** (`/editor/area-lists.html`): name a list, give it other names, pick its colour and its suburbs, and choose whether it shows in the picker, the Area lists panel, or neither.

To turn the editors on:

1. Create a fine-grained GitHub token for this repository only, with Contents: Read and write, and Actions: Read-only.
2. Open `/editor/#setup` on the live site, paste the token and choose a password of 16 or more characters.
3. The page saves only the encrypted token. After the rebuild, the password opens both editors.

## Pages

| Page | Schema |
|------|--------|
| Home | WebPage, TouristDestination (Johannesburg), Organization, WebSite |
| Things to do, and one page per mood | CollectionPage, ItemList |
| Places | TouristAttraction (with Museum, Park and others) or Place |
| Neighbourhoods and areas | CollectionPage, Place |
| Streets, Gautrain, Green Route, Getting around, My day | WebPage |
| What's on | CollectionPage, Event (finished events drop off at build time) |
| Questions | FAQPage with speakable |
| Travel notes and posts | CollectionPage, BlogPosting |
| About, Contact, Accessibility, 404 | AboutPage, ContactPage, WebPage |

Every page has breadcrumbs and a `.md` twin. Every page open to search is in `sitemap.xml`, `llms.txt` and `llms-full.txt`.

## Before launch

- Set `domain` (and `cname` if needed) in `site.json`, plus the real email, phone, social links and Formspree ID.
- Set up the editors, and recheck the event listings.
- Confirm the About page's statements on who writes the guide and how listings are chosen.
- Follow the launch checklist in the template's `speed-seo.html`.

## Deploy

- **GitHub Pages:** Settings, Pages, deploy from `main`, folder `/docs`. `.github/workflows/rebuild-docs.yml` rebuilds `docs/` after edits made on GitHub, and weekly so past events drop off. Merging to `main` is a live deploy.
- **Home server (pve2):** a small container serves `docs/` and pulls `main` every 15 minutes. See `deploy/proxmox/`.
- **Shared hosting:** upload everything inside `docs/`. `.htaccess` adds caching, compression and security headers. `_headers` does the same on Cloudflare Pages or Netlify.

Fonts: Cal Sans is under the SIL Open Font License (`fonts/cal-sans/OFL.txt`). Map data © OpenStreetMap contributors, under the Open Database License.
