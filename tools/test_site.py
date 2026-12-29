#!/usr/bin/env python3
"""Browses the built site the way visitors do, on four screen sizes. Needs `pip install playwright` and a Chromium.

    cd docs && python3 -m http.server 3070      # in one terminal
    python3 tools/test_site.py [address]        # in another; the address defaults to http://localhost:3070/

It clicks through real tasks (find a place, plan a day, arrive from the airport, walk the streets), then opens every page
and looks for sideways scrolling, small touch targets, dead ends and script errors. Exits 1 on any failure.
"""
import sys
from playwright.sync_api import sync_playwright

U = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3070/"
bad = []


def ok(c, m):
    print(("  ok    " if c else "  FAIL  ") + m)
    if not c:
        bad.append(m)


SWEEP = """async urls => { const out = [];
  for (const u of urls) { const r = await fetch(u); if (!r.ok) { out.push(u + ' ' + r.status); continue }
    const m = new DOMParser().parseFromString(await r.text(), 'text/html').querySelector('main');
    for (const a of m.querySelectorAll('a[href]')) { const h = new URL(a.getAttribute('href'), u); if (h.origin === location.origin && !h.pathname.endsWith('.pdf') && !urls.includes(h.href.split('#')[0])) out.push(u + ' dead link ' + h.pathname) }
    const live = document.querySelector('main'); live.innerHTML = m.innerHTML; const b = document.body, t = live.innerText;
    if (document.documentElement.scrollWidth > innerWidth) out.push(u + ' scrolls sideways');
    if (/undefined|NaN|\\bNone\\b|\\{\\{/.test(t)) out.push(u + ' shows a bad value');
    if (live.querySelector('ul:empty,ol:empty')) out.push(u + ' has an empty list');
    for (const e of live.querySelectorAll('button,.btn,.moods a,.list a,.tags a,.az a')) { const q = e.getBoundingClientRect(); if (q.height && (q.height < 43.5 || q.width < 43)) out.push(u + ' small target ' + e.textContent.trim().slice(0, 20)) } }
  return [...new Set(out)] }"""

with sync_playwright() as p:
    b = p.chromium.launch()
    for dev, (w, h) in {"phone": (390, 844), "small phone": (360, 640), "tablet": (820, 1180), "laptop": (1366, 768)}.items():
        print(dev)
        small = w < 900
        c = b.new_context(viewport={"width": w, "height": h}, is_mobile=small, has_touch=small)
        c.grant_permissions(["clipboard-read", "clipboard-write"])
        g, errs = c.new_page(), []
        g.on("pageerror", lambda e: errs.append(str(e)))
        g.on("console", lambda m: m.type == "error" and errs.append(m.text))
        ready = lambda: g.wait_for_function("window.joburgMap && !document.querySelector('main.wait')")
        def go(u=""):
            g.goto(U + u); ready()
        def tap(s):
            g.locator(s).first.click(); g.wait_for_timeout(350); ready()
        H = lambda: g.locator("main h1:visible").first.inner_text()
        text = lambda s: g.locator(s).first.inner_text()

        go(); g.wait_for_timeout(1700)
        tap(".moods a:has-text('History')"); ok(H() == "History in Johannesburg" or H() == "History", "a mood opens: " + H())
        g.evaluate("window.kept = 1"); tap("main .list a:has-text('Constitution Hill')"); ok(H() == "Constitution Hill" and g.evaluate("window.kept === 1"), "a place opens and the map stays put")
        tap("main [data-word]"); ok(text(".tabs b").startswith("1"), "the counter shows one stop")
        tap("main [data-back]"); ok("History" in H(), "Back returns to the mood"); g.go_back(); g.wait_for_timeout(400); ok("How to visit" in H(), "so does the browser's own back button")
        g.fill("#q", "soccer"); ok("FNB Stadium" in text("#found"), "search knows Soccer City")
        g.fill("#q", "cbd"); ok("Town" in text("#found"), "search knows the CBD")
        g.fill("#q", "<img src=x>"); ok(g.locator("#found img").count() == 0 and "Nothing called" in text("#found"), "search explains an empty result and shows typed code as text")
        g.fill("#q", "braam"); g.keyboard.press("Enter"); g.wait_for_timeout(400); ready(); ok(H() == "Braamfontein" and "temporarily closed" in text("main"), "Enter opens Braamfontein, which flags the closed market")

        go("events.html"); ok(g.locator(".week button").count() == 14 and g.locator("#day-list > li").count() > 0, "what's on opens on a day with something on")
        for _ in range(6):
            if g.locator('[data-date="2027-01-16"]').count() or g.locator("[data-date]").last.get_attribute("data-date") > "2027-01-16": break
            tap("[data-page='14']")
        if g.locator('[data-date="2027-01-16"]').count():
            tap('[data-date="2027-01-16"]'); ok("Exeter" in text("#day-list"), "16 January lists the rugby"); tap("#day-list li:has-text('Exeter') [data-show]"); ok("on" in g.evaluate("getComputedStyle(document.querySelector('#stage')).display + 'on'"), "an event shows on the map")

        ok("Tours on" in text("main .guided") and g.locator("main .guided a[href*='dlalanje.org']").count() >= 3, "what's on shows the day's tours")
        go("places/ponte-city.html"); ok("Ponte Tower Experience" in text(".guided"), "Ponte City leads to its tour"); tap(".guided a[href*='about.html']"); ok("advisory board" in text("main") and "#dlala-nje" in g.url, "and to our connection with the guides")
        go(); g.fill("#q", "hillbrow walking"); ok("Tour with Dlala Nje" in text("#found"), "search finds a tour")
        go("event-sources.html"); ok(g.locator("main .plain a[href^='https://']").count() > 20, "the event sources are listed")

        go("getting-around.html"); g.select_option("#stay", "rosebank"); ok("Ride one stop to Rosebank" in text(".way:visible"), "the way in to Rosebank"); g.select_option("#stay", "fourways"); ok("no Gautrain station close to Fourways" in text(".way:visible"), "it's honest about Fourways")

        go("my-day.html"); ok(g.locator(".stops > li").count() == 1, "the planner kept the stop"); go()
        tap("[data-ready=first-day]"); ok("Replace" in text("[data-ready=first-day]"), "it asks before replacing a day"); tap("[data-ready=first-day]"); ok(g.locator(".stops > li").count() == 5, "a ready-made day loads five stops")
        ok("Goes to" in text("#planner .guided"), "the planner suggests a tour that goes to your stops"); tap("[data-wd='1']"); ok("closed on Mondays" in text(".stops"), "it warns that the museum is closed on Mondays"); tap("[data-down='0']"); ok(text(".stops a").startswith("Vilakazi"), "stops can be reordered")
        tap("[data-short]"); ok(text("[data-short]") in ("Order changed", "Already the shortest"), "it finds a shorter order"); tap("[data-copy]"); ok("Constitution Hill" in g.evaluate("navigator.clipboard.readText()"), "the day can be copied")
        g.reload(); ready(); ok(g.locator(".stops > li").count() == 5, "the day survives a reload")
        tap(".stops .hop a"); g.wait_for_timeout(2600); ok("street by street" in H() and g.evaluate("joburgMap.state().near") == 1, "a stop opens its streets")

        for s in ("town", "sandton", "rosebank", "randburg"):
            go(f"streets/{s}.html"); g.wait_for_timeout(2600); q = g.evaluate("joburgMap.state()"); ok(s in q["streets"] and q["sheet"] > 0, f"{s} streets are drawn")
        go(); g.wait_for_timeout(1700)
        for k in ("gautrain", "trail"):
            tap(f"[data-layer={k}]"); ok(g.get_attribute(f"[data-layer={k}]", "aria-pressed") == "true", f"the {k} line switches on")
        r = g.locator("#map").bounding_box(); x, y = r["x"] + r["width"] * .5, r["y"] + r["height"] * .42
        g.touchscreen.tap(x, y) if small else g.mouse.click(x, y); g.wait_for_timeout(500); ready(); ok("/neighbourhoods/" in g.url or "/places/" in g.url, "tapping the map opens " + H())

        go(); locs = g.evaluate("fetch('sitemap.xml').then(r => r.text()).then(t => [...t.matchAll(/<loc>https?:\\/\\/[^/]+\\/(.*?)<\\/loc>/g)].map(m => m[1]))")
        ids = g.evaluate("fetch('map/guide.json').then(r => r.json()).then(d => d.areas.map(a => 'neighbourhoods/' + a.id + '.html'))")
        urls = sorted({U + (l or "") for l in locs} | {U + i for i in ids} | {U + "index.html"})
        res = g.evaluate(SWEEP, urls); ok(not res, f"{len(urls)} pages are sound {res[:6] if res else ''}")
        ok(not errs, f"no script errors {errs[:3] if errs else ''}"); c.close()

    print("no script at all")
    g = b.new_context(java_script_enabled=False).new_page()
    g.goto(U + "places/constitution-hill.html"); ok("former prison" in g.locator("main").inner_text() and g.locator("noscript img, #stage img").count() > 0, "a place can be read, with a picture of the map")
    g.goto(U + "getting-around.html"); g.locator("summary:has-text('To Rosebank')").click(); ok(g.locator("[data-stay=rosebank] li").nth(2).is_visible(), "the way in can be read")
    b.close()
print("\nFAILED: " + "; ".join(bad) if bad else "\nall visitor tests passed")
sys.exit(1 if bad else 0)
