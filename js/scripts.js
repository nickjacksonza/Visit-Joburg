// Cookie consent (Consent Mode v2). Runs only when the head set window.__analytics, that is, when ga4_id is set in site.json.
(function () {
  if (!window.__analytics) return;
  var KEY = 'consent-v1';
  var saved = null;
  try { saved = localStorage.getItem(KEY); } catch (e) {}
  function apply(v) {
    gtag('consent', 'update', { analytics_storage: v });
    if (v === 'granted' && window.__loadGtag) window.__loadGtag();
    try { localStorage.setItem(KEY, v); } catch (e) {}
  }
  if (saved) return apply(saved);
  var b = document.createElement('div');
  b.className = 'pr-consent';
  b.setAttribute('role', 'region');
  b.setAttribute('aria-label', 'Cookie consent');
  b.innerHTML = '<p>Analytics cookies stay off unless you accept. If you decline, at most anonymous, cookieless counts are sent.</p><button class="btn" id="c-y">Accept</button><button class="btn" id="c-n">Decline</button>';
  document.body.appendChild(b);
  b.querySelector('#c-y').onclick = function () { apply('granted'); b.remove(); };
  b.querySelector('#c-n').onclick = function () { apply('denied'); b.remove(); };
})();

/* The guide on top of the pages. Every page works without this file; it adds the live map, page changes without a reload
   (so the map stays put), search, the day planner, what's on by day and the airport picker. */
(function () {
  'use strict';
  var $ = function (s, r) { return (r || document).querySelector(s); }, all = function (s, r) { return [].slice.call((r || document).querySelectorAll(s)); };
  var main = $('#main'), stage = $('#stage');
  if (!stage || !window.JoburgMap || !window.fetch) return;
  var base = new URL(stage.dataset.root || './', location.href).href, v = '?v=' + stage.dataset.v;
  all('.tabs a, .layers a, .brand, .foot a').forEach(function (a) { a.setAttribute('href', a.href); }); // these outlive the page they came with
  var json = function (f) { return fetch(base + 'map/' + f + '.json' + v).then(function (r) { if (!r.ok) throw r; return r.json(); }); };
  var D, map, place = {}, area = {}, station, layers = { gautrain: false, trail: false }, say = $('#say'), phone = matchMedia('(max-width:899px)');
  var esc = function (s) { return String(s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); };
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  function tell(t) { var l = $('#live'); l.textContent = ''; setTimeout(function () { l.textContent = t; }, 60); }
  function caption(t) { say.hidden = !t; say.textContent = t || ''; }
  function store(k, x) { try { if (x === undefined) return JSON.parse(localStorage.getItem(k)); localStorage.setItem(k, JSON.stringify(x)); } catch (e) { return null; } }

  /* ---- dates, on Joburg time ---- */
  var today = new Intl.DateTimeFormat('en-CA', { timeZone: 'Africa/Johannesburg' }).format(new Date());
  function noon(s) { return new Date(s + 'T12:00:00Z'); }
  function plus(s, n) { return new Date(+noon(s) + n * 864e5).toISOString().slice(0, 10); }
  function fmt(s, o) { o.timeZone = 'UTC'; return new Intl.DateTimeFormat('en-GB', o).format(noon(s)); }
  function long(s) { return fmt(s, { weekday: 'long', day: 'numeric', month: 'long' }); }
  function runs(e, s) {
    var d = noon(s), w = d.getUTCDay(); if (e.back && s < e.back) return false;
    if (e.weekly) return e.weekly.indexOf(w) >= 0;
    if (e.monthly) return w === e.monthly[0] && Math.ceil(d.getUTCDate() / 7) === e.monthly[1] && (e.skip_months || []).indexOf(d.getUTCMonth() + 1) < 0;
    return s >= e.from && s <= e.to && (!e.days || e.days.indexOf(w) >= 0);
  }
  function km(a, b) { return Math.hypot(a[0] - b[0], a[1] - b[1]) / 10; }
  function dist(d) { return d < 0.95 ? Math.max(100, Math.round(d * 10) * 100) + ' m' : d < 10 ? d.toFixed(1).replace('.0', '') + ' km' : Math.round(d) + ' km'; }

  /* ---- tours with a local guide: ours to recommend, and the page says why ---- */
  function guides(wd, stops) {
    var hits = function (t) { return (stops || []).filter(function (s) { return t.places.indexOf(s.id) >= 0; }); };
    var l = D.tours.filter(function (t) { return t.days.indexOf(wd) >= 0; }).map(function (t) { return { t: t, h: hits(t) }; }).sort(function (a, b) { return b.h.length - a.h.length; }).slice(0, 3);
    if (!l.length) return '';
    return '<section class="guided"><h2>Tours on ' + DAYS[wd] + 's</h2><ul class="list">' + l.map(function (x) {
      return '<li><a rel="noopener" href="' + esc(x.t.u) + '"><span class="t"><b>' + esc(x.t.n) + '</b><span>' + (x.h.length ? 'Goes to ' + x.h.map(function (s) { return esc(s.n); }).join(', ') + '. ' : '') + esc(x.t.l.charAt(0).toUpperCase() + x.t.l.slice(1)) + '</span></span></a></li>';
    }).join('') + '</ul><p class="small">Tours by Dlala Nje, our first choice. Book on their site. <a href="' + base + 'about.html#dlala-nje">How we’re connected</a>. <a href="' + base + 'tours.html">See all their tours</a>.</p></section>';
  }

  /* ---- my day: kept in this browser only ---- */
  var day = { stops: [], start: 'san', wd: noon(today).getUTCDay() };
  function save() {
    store('joburg-day-1', day); var t = $('.tabs [data-nav="my-day.html"]'), c = $('b', t);
    if (!c) { c = document.createElement('b'); t.appendChild(c); } c.hidden = !day.stops.length; c.innerHTML = day.stops.length + '<span class="visually-hidden"> stops</span>';
    marks();
  }
  function marks() {
    all('main [data-add]').forEach(function (b) {
      var p = place[b.dataset.add], on = day.stops.indexOf(b.dataset.add) >= 0; if (!p || b.dataset.drop !== undefined) return;
      b.classList.toggle('in', on);
      if (b.dataset.word !== undefined) b.textContent = on ? '✓ In my day' : 'Add to my day';
      else { b.textContent = on ? '✓' : '+'; b.setAttribute('aria-label', (on ? 'Remove ' : 'Add ') + p.n + (on ? ' from' : ' to') + ' my day'); }
    });
  }
  function shut(p) {
    if (p.notice && p.notice.until >= today) return p.notice.text;
    return p.closed && p.closed.indexOf(day.wd) >= 0 ? 'Listed as closed on ' + DAYS[day.wd] + 's. Pick another day or check with them.' : '';
  }
  function stopName(k) { return station[k].n + (/Station|Airport/.test(station[k].n) ? '' : ' station'); }
  function planner() {
    var box = $('#planner'); if (!box) return false;
    var s = day.stops.map(function (i) { return place[i]; }), home = station[day.start], first = $('#planner-start');
    first.hidden = !!s.length; box.hidden = !s.length;
    if (!s.length) { box.innerHTML = ''; map.show({}); caption('Press + beside a place to start your day.'); return true; }
    var from = function (i) { return i ? s[i - 1] : home; }, sum = s.reduce(function (t, p, i) { return t + km(from(i).p, p.p); }, 0), n = s.length + (s.length === 1 ? ' stop' : ' stops');
    var rows = s.map(function (p, i) {
      var w = shut(p), c = closeup(p), name = esc(p.n);
      return '<li><div class="n">' + (i + 1) + '</div>' + (p.page ? '<a href="' + base + 'places/' + p.id + '.html">' + name + '</a>' : '<b>' + name + '</b>') +
        '<div class="move"><button type="button" data-up="' + i + '"' + (i ? '' : ' disabled') + ' aria-label="Move ' + name + ' earlier">↑</button><button type="button" data-down="' + i + '"' + (i < s.length - 1 ? '' : ' disabled') + ' aria-label="Move ' + name + ' later">↓</button><button type="button" data-add="' + p.id + '" data-drop aria-label="Remove ' + name + '">×</button></div>' +
        (w ? '<p class="warn">' + esc(w) + '</p>' : '') + '<p class="hop">' + dist(km(from(i).p, p.p)) + ' from ' + esc(i ? s[i - 1].n : stopName(day.start)) + (c ? '. <a href="' + base + 'streets/' + c.id + '.html#' + p.id + '">See its streets</a>' : '') + '</p></li>';
    }).join('');
    var opts = ['san', 'ros', 'prk', 'mid', 'ort'].map(function (k) { return '<option value="' + k + '"' + (k === day.start ? ' selected' : '') + '>' + esc(stopName(k)) + '</option>'; }).join('');
    var week = [1, 2, 3, 4, 5, 6, 0].map(function (d) { return '<button type="button" data-wd="' + d + '" aria-pressed="' + (d === day.wd) + '">' + DAYS[d].slice(0, 3) + '<span class="visually-hidden">' + DAYS[d].slice(3) + '</span></button>'; }).join('');
    var g = function (p) { return p.g.join(','); }, mid = s.slice(0, -1).map(g).join('%7C');
    var regular = D.events.filter(function (e) { return e.weekly && e.weekly.indexOf(day.wd) >= 0; });
    box.innerHTML = '<h1>My day in Johannesburg</h1><p class="lead">' + n + ', about ' + dist(sum) + ' in straight lines. Roads are longer.</p>' +
      '<label for="start">Start from</label><select id="start">' + opts + '</select><p class="which" id="wd-l">Which day?</p><div class="tags wd" role="group" aria-labelledby="wd-l">' + week + '</div><ol class="stops">' + rows + '</ol>' +
      (s.length > 4 ? '<p class="note">That’s a full day. Museums here take two hours or more, so think about dropping one.</p>' : '') +
      '<div class="row"><a class="btn" rel="noopener" href="https://www.google.com/maps/dir/?api=1&amp;origin=' + g(home) + '&amp;destination=' + g(s[s.length - 1]) + (mid ? '&amp;waypoints=' + mid : '') + '">Open route in Google Maps</a>' +
      (s.length > 2 ? '<button type="button" class="btn two" data-short>Find a shorter order</button>' : '') + '<button type="button" class="btn two" data-copy>Copy my day</button></div>' +
      guides(day.wd, s) + (regular.length ? '<h2>Also on every ' + DAYS[day.wd] + '</h2><ul class="plain">' + regular.map(function (e) { return '<li><a href="' + base + 'events.html#' + e.id + '">' + esc(e.n) + '</a></li>'; }).join('') + '</ul>' : '') +
      '<p><button type="button" class="link" data-clear>Clear my day</button></p><p class="small">Your day is saved in this browser only.</p>';
    var h = Object.assign({ base: 1, sel: 1 }, { n: stopName(day.start), p: home.p, e: home.e });
    map.show({ areas: uniq(s.map(block).filter(Boolean)), name: null, pins: [h].concat(s.map(function (p, i) { return Object.assign({}, p, { num: i + 1 }); })), route: [h].concat(s), fitPts: [home.p].concat(s.map(function (p) { return p.p; })), pad: 30 });
    caption(n + ', about ' + dist(sum) + ' in straight lines.'); return true;
  }
  function shorter() {
    var before = day.stops.join(), best = null, least = 1e9, at = station[day.start].p;
    (function walk(left, path, p, d) {
      if (d >= least) return; if (!left.length) { least = d; best = path; return; }
      if (path.length + left.length > 8) { left = left.slice().sort(function (a, b) { return km(p, place[a].p) - km(p, place[b].p); }); return walk(left.slice(1), path.concat(left[0]), place[left[0]].p, d + km(p, place[left[0]].p)); }
      left.forEach(function (id, i) { walk(left.slice(0, i).concat(left.slice(i + 1)), path.concat(id), place[id].p, d + km(p, place[id].p)); });
    })(day.stops, [], at, 0);
    day.stops = best; save(); planner(); var b = $('[data-short]'); b.textContent = best.join() === before ? 'Already the shortest' : 'Order changed'; b.focus({ preventScroll: true }); tell(b.textContent);
  }

  /* ---- what the map shows for a page ---- */
  function uniq(l) { return l.filter(function (x, i) { return l.indexOf(x) === i; }); }
  function block(p) { return p.on >= 0 ? D.areas[p.on].id : null; } // the suburb block a pin stands on
  function closeup(p) { return map.C.closeups.filter(function (c) { var b = c.box; return p.p[0] > b[0] && p.p[0] < b[0] + b[2] && p.p[1] > b[1] && p.p[1] < b[1] + b[3]; })[0]; }
  function pos(i) { var x = place[i] || area[i]; return x && x.p; }
  function showNote(m) {
    var pins = (m.pins || []).map(function (i) { return place[i]; }).filter(Boolean), v = { areas: m.areas && m.areas.length ? m.areas : null, pins: pins, gautrain: m.gautrain, trail: m.trail }, cap = '';
    var pts = (m.fit || m.areas || []).map(pos).filter(Boolean);
    if (m.sel) { var p = place[m.sel]; v.areas = block(p) ? [block(p)] : null; v.name = null; v.pins = pins.concat(Object.assign({}, p, { sel: 1 })); }
    if (m.events) { v.name = null; v.pins = m.events.filter(function (e) { return pos(e[2]); }).map(function (e) { var p = place[e[2]] || area[e[2]]; return { id: e[0], n: e[1], p: p.p, e: p.e, a: area[e[2]] ? e[2] : p.a, on: p.on, ev: 1, sel: m.events.length === 1 }; }); if (m.events.length === 1) v.areas = [block(place[m.events[0][2]] || {}) || (area[m.events[0][2]] ? m.events[0][2] : null)].filter(Boolean); pts = v.pins.map(function (p) { return p.p; }); }
    if (m.stay) { var st = map.C.stations; v.areas = [m.stay]; v.name = { sandown: 'Sandton', 'halfway-house': 'Midrand' }[m.stay]; pts = [area[m.stay].p, st.ort.p, st.prk.p, st.mar.p]; cap = 'The gold line is the Gautrain. It joins the stations in order and is not the exact track.'; }
    else if (m.gautrain && !m.streets) { pts = ['ort', 'prk', 'mid', 'san'].map(function (k) { return map.C.stations[k].p; }); cap = 'The gold line joins the stations in order and is not the exact track.'; }
    if (m.trail) { if (!m.areas) { pts = map.C.trail.reduce(function (a, l) { return a.concat(l); }, []); v.fitPts = pts; v.pad = 8; } cap = 'The light green line is the Green Route, the Braamfontein Spruit Trail.'; if (m.areas) v.trail = false; }
    if (m.streets) {
      v.streets = m.streets; var f = place[location.hash.slice(1)]; if (f) { v.focus = f.p; v.pins = pins.filter(function (p) { return p !== f; }).concat(Object.assign({}, f, { sel: 1 })); }
      cap = 'Real streets and buildings from OpenStreetMap. Some buildings are missing.';
    }
    v.fitPts = pts; v.pad = v.pad || (m.events ? 60 : m.sel ? 34 : 28);
    map.show(v); page = { gautrain: !!m.gautrain, trail: !!m.trail }; lines(); caption(cap || (v.areas && v.areas.length > 1 ? v.areas.length + ' areas raised' + (v.pins.length ? ', ' + v.pins.length + (v.pins.length === 1 ? ' place marked.' : ' places marked.') : '.') : ''));
  }
  var page = {}, shown = {}; // the lines a page asks for, and the ones on the map now
  function lines() { ['gautrain', 'trail'].forEach(function (k) { shown[k] = layers[k] || !!page[k]; map.layer(k, shown[k]); $('[data-layer=' + k + ']').setAttribute('aria-pressed', shown[k]); }); }
  function note() { try { return JSON.parse(main.dataset.map || '{}'); } catch (e) { return {}; } }

  /* ---- what's on by day ---- */
  var pick = null, from = today;
  function onDay(e) { return runs(e, pick); }
  function days(focus) {
    var box = $('#days'); if (!box) return false; var two = [], i;
    for (i = 0; i < 14; i++) two.push(plus(from, i));
    if (!pick) pick = two.filter(function (s) { return D.events.some(function (e) { return runs(e, s); }); })[0] || today;
    var list = D.events.filter(onDay).sort(function (a, b) { return (a.weekly || a.monthly ? 1 : 0) - (b.weekly || b.monthly ? 1 : 0); });
    var cells = two.map(function (s) { var n = D.events.filter(function (e) { return runs(e, s); }).length;
      return '<button type="button" data-date="' + s + '" aria-pressed="' + (s === pick) + '">' + (s === today ? 'Today' : fmt(s, { weekday: 'short' })) + ' <b>' + (+s.slice(8)) + '</b><span class="visually-hidden"> ' + fmt(s, { month: 'long' }) + ', ' + n + ' listed</span><i class="' + (n ? '' : 'no') + '"></i></button>'; }).join('');
    box.innerHTML = '<div class="week" role="group" aria-label="Pick a day">' + cells + '</div><div class="row">' + (from > today ? '<button type="button" class="btn two" data-page="-14">Earlier</button>' : '') + '<button type="button" class="btn two" data-page="14">Next two weeks</button></div><h2 id="on-day">' + long(pick) + '</h2><ul class="ev" id="day-list"></ul>' + guides(noon(pick).getUTCDay());
    var ul = $('#day-list');
    list.forEach(function (e) { var li = $('main > ul.ev [data-ev="' + e.id + '"]'); if (li) { li = li.cloneNode(true); li.removeAttribute('id'); ul.appendChild(li); } });
    if (!ul.children.length) ul.outerHTML = '<p id="day-list">We have nothing listed for this day. Museums and parks are your best bet. <a href="' + base + 'things-to-do/parks-and-views.html">See parks and views</a>.</p>';
    showNote({ events: list.filter(function (e) { return pos(e.at); }).map(function (e) { return [e.id, e.n, e.at]; }), areas: [] });
    if (!list.length) map.show({});
    caption(long(pick) + ': ' + (list.length ? list.length + ' listed.' : 'nothing listed.'));
    if (focus) { var f = $(focus); if (f) f.focus({ preventScroll: true }); tell(long(pick) + ', ' + list.length + ' listed'); } return true;
  }

  /* ---- the way in from the airport ---- */
  function stay(id) {
    var box = $('#stay-box'), ways = all('.way'); if (!box || !ways.length) return;
    id = id || store('joburg-stay') || 'sandown'; if (!ways.some(function (w) { return w.dataset.stay === id; })) id = 'sandown';
    if (!box.innerHTML) box.innerHTML = '<label for="stay">Where are you staying?</label><select id="stay">' + ways.map(function (w) { return '<option value="' + w.dataset.stay + '">' + esc($('summary', w).textContent.replace('To ', '')) + '</option>'; }).join('') + '</select>';
    $('#stay').value = id; ways.forEach(function (w) { w.hidden = w.dataset.stay !== id; w.open = true; }); showNote({ stay: id, gautrain: true });
  }

  /* ---- search ---- */
  var index = [];
  function plain(s) { return s.normalize('NFD').replace(/[\u0300-\u036f’'.]/g, '').toLowerCase(); }
  function buildIndex() {
    D.places.forEach(function (p) { if (p.page) index.push({ h: 'places/' + p.id + '.html', n: p.n, s: p.w, k: [p.n].concat(p.aka || []).map(plain), t: p.t.join(' '), w: 0 }); });
    D.areas.forEach(function (a) { index.push({ h: 'neighbourhoods/' + a.id + '.html', n: a.n, s: 'Area', k: [a.n].concat(a.aka || []).map(plain), t: a.t.join(' '), w: 1 }); });
    D.pages.forEach(function (p) { index.push({ h: p[1], n: p[0], s: p[2], k: [p[0]].concat(p[3].split('|')).filter(Boolean).map(plain), t: plain(p[3]), w: 1 }); });
    D.events.forEach(function (e) { index.push({ h: 'events.html#' + e.id, n: e.n, s: 'What’s on', k: [plain(e.n)], t: '', w: 2 }); });
  }
  function search(q) {
    var f = $('#found'), t = plain(q.trim()); if (t.length < 2) { f.innerHTML = ''; return; }
    var r = index.map(function (i) { var s = Math.min.apply(null, i.k.map(function (k) { return k === t || k === 'the ' + t ? 0 : k.indexOf(t) === 0 ? 1 : k.indexOf(' ' + t) >= 0 ? 2 : k.indexOf(t) >= 0 ? 3 : 9; })); if (s === 9 && t.length > 3 && i.t.indexOf(t) >= 0) s = 5; return { i: i, s: s }; })
      .filter(function (x) { return x.s < 9; }).sort(function (a, b) { return a.s - b.s || a.i.w - b.i.w; }).slice(0, 7);
    f.innerHTML = '<div class="found">' + (r.length ? '<ul>' + r.map(function (x) { return '<li><a href="' + base + x.i.h + '">' + esc(x.i.n) + '<span>' + esc(x.i.s) + '</span></a></li>'; }).join('') + '</ul>' : '<p>Nothing called “' + esc(q.trim()) + '”. Try a suburb, a museum or “food”.</p>') + '</div>';
    tell(r.length + (r.length === 1 ? ' result' : ' results'));
  }

  /* ---- changing pages while the map stays ---- */
  var cache = {}, turn = 0, depth = (history.state && history.state.depth) || 0, here = location.href.split('#')[0];
  history.scrollRestoration = 'manual';
  function grab(u) { return cache[u] || (cache[u] = fetch(u).then(function (r) { if (!r.ok || !/html/.test(r.headers.get('content-type') || '')) throw r; return r.text(); }).catch(function (e) { delete cache[u]; throw e; })); }
  function inside(a) { return a && a.href && a.origin === location.origin && a.href.indexOf(base) === 0 && !a.target && !a.hasAttribute('download') && /(\/|\.html)$/.test(a.pathname) && a.href.indexOf(base + 'editor') !== 0; }
  function go(url, push, y) {
    var n = ++turn, u = url.split('#')[0]; main.classList.add('wait');
    if (push) history.replaceState({ depth: depth, y: scrollY }, '');
    return grab(u).then(function (t) {
      if (n !== turn) return; var d = new DOMParser().parseFromString(t, 'text/html'), m = $('#main', d); if (!m) throw 0;
      if (push) { depth++; history.pushState({ depth: depth }, '', url); }
      here = u; document.title = d.title; main.innerHTML = m.innerHTML; main.dataset.map = m.dataset.map || '{}'; main.classList.remove('wait');
      ['canonical', 'alternate'].forEach(function (r) { var a = $('link[rel=' + r + ']'), b = $('link[rel=' + r + ']', d); if (a && b) a.setAttribute('href', r === 'canonical' ? b.getAttribute('href') : new URL(b.getAttribute('href'), u).href); });
      all('.tabs a').forEach(function (a) { var b = $('.tabs [data-nav="' + a.dataset.nav + '"]', d), c = b && b.getAttribute('aria-current'); if (c) a.setAttribute('aria-current', c); else a.removeAttribute('aria-current'); });
      enter(y); var h = $('h1:not([hidden])', main); if (h && !location.hash) { h.tabIndex = -1; h.focus({ preventScroll: true }); }
    }).catch(function (e) { if (n === turn) { main.classList.remove('wait'); location.href = url; } });
  }
  function enter(y) {
    all('[data-end]', main).forEach(function (e) { if (e.dataset.end < today) e.remove(); });
    all('.layers a').forEach(function (a) { if (a.href.split('#')[0] === here) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current'); });
    var b = $('main [data-back]'); if (b && depth > 0) b.textContent = '‹ Back';
    page = {}; lines();
    if (!planner() && !days()) { if ($('#stay-box')) stay(); else showNote(note()); }
    marks();
    if (!$('main [data-map-note]') && here.replace(/index\.html$/, '') === base) caption('Tap any part of the city to read about it. Column height is real height above sea level, exaggerated.');
    var t = location.hash.length > 1 && document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (y !== undefined) scrollTo(0, y); else if (t && main.contains(t)) t.scrollIntoView(); else scrollTo(0, 0);
  }

  document.addEventListener('click', function (ev) {
    var b = ev.target.closest('button,a'); if (!b || !map) return; var d = b.dataset, i, j;
    if (b.tagName === 'A') {
      if (ev.defaultPrevented || ev.button || ev.metaKey || ev.ctrlKey || ev.shiftKey || ev.altKey) return;
      if (d.back !== undefined && depth > 0) { ev.preventDefault(); history.back(); return; }
      if (!inside(b)) return;
      if (b.href.split('#')[0] === here) { if (b.hash) { if ($('#planner,#days') || !note().streets) return; setTimeout(function () { showNote(note()); }); return; } ev.preventDefault(); scrollTo(0, 0); enter(); return; }
      ev.preventDefault(); go(b.href, true); return;
    }
    if (d.add) {
      i = day.stops.indexOf(d.add); if (i < 0) day.stops.push(d.add); else day.stops.splice(i, 1); save();
      tell(place[d.add].n + (i < 0 ? ' added to my day' : ' removed from my day')); if ($('#planner')) { planner(); var h = $('#planner h1, #planner-start h1'); }
    } else if (d.ready) {
      var r = D.days.filter(function (x) { return x.id === d.ready; })[0];
      if (day.stops.length && !d.sure) { d.sure = 1; b.textContent = 'Replace the day you have? Press again'; return; }
      day = { stops: r.stops.slice(), start: r.start, wd: r.weekday }; save(); tell(r.name + ' is now my day'); if ($('#planner')) { planner(); scrollTo(0, 0); } else go(base + 'my-day.html', true);
    } else if (d.wd !== undefined) { day.wd = +d.wd; save(); planner(); $('[data-wd="' + d.wd + '"]').focus({ preventScroll: true }); }
    else if (d.up !== undefined || d.down !== undefined) {
      i = +(d.up !== undefined ? d.up : d.down); j = d.up !== undefined ? i - 1 : i + 1; var x = day.stops[i]; day.stops[i] = day.stops[j]; day.stops[j] = x; save(); planner(); tell(place[x].n + ' is now stop ' + (j + 1));
      var f = $('[data-' + (d.up !== undefined ? 'up' : 'down') + '="' + j + '"]:not(:disabled)') || $('[data-up="' + j + '"]:not(:disabled),[data-down="' + j + '"]:not(:disabled)'); if (f) f.focus({ preventScroll: true });
    } else if (d.short !== undefined) shorter();
    else if (d.clear !== undefined) { if (!d.sure) { d.sure = 1; b.textContent = 'Press again to clear every stop'; return; } day.stops = []; save(); planner(); scrollTo(0, 0); tell('My day is empty'); }
    else if (d.copy !== undefined) {
      var t = 'My day in Joburg (' + DAYS[day.wd] + ')\nStart: ' + stopName(day.start) + '\n' + day.stops.map(function (k, n) { return (n + 1) + '. ' + place[k].n + ', ' + place[k].w + '\n   https://www.google.com/maps/search/?api=1&query=' + place[k].g.join(','); }).join('\n');
      var done = function (ok) { b.textContent = ok ? 'Copied' : 'Select and copy the text below'; tell(b.textContent); if (!ok && !$('#copy-text')) { var a = document.createElement('textarea'); a.id = 'copy-text'; a.rows = 8; a.readOnly = true; a.setAttribute('aria-label', 'My day as text'); a.value = t; b.parentNode.after(a); a.select(); } };
      if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { done(true); }, function () { done(false); }); else done(false); // plain http has no clipboard
    } else if (d.date) { pick = d.date; days('[data-date="' + d.date + '"]'); }
    else if (d.page) { from = plus(from, +d.page); pick = from; days('[data-page="14"]'); }
    else if (d.show) { showNote(JSON.parse(d.show)); if (phone.matches) scrollTo({ top: 0, behavior: 'smooth' }); }
    else if (d.layer) { var on = !shown[d.layer]; layers[d.layer] = on; if (!on) page[d.layer] = false; lines(); caption(!on ? '' : d.layer === 'gautrain' ? 'The gold line is the Gautrain. It joins the stations in order and is not the exact track.' : 'The light green line is the Green Route, the Braamfontein Spruit Trail.'); }
  });
  document.addEventListener('change', function (e) { if (e.target.id === 'start') { day.start = e.target.value; save(); planner(); $('#start').focus({ preventScroll: true }); } if (e.target.id === 'stay') { store('joburg-stay', e.target.value); stay(e.target.value); } });
  document.addEventListener('input', function (e) { if (e.target.id === 'q') search(e.target.value); });
  document.addEventListener('keydown', function (e) { if (e.target.id !== 'q') return; if (e.key === 'Enter') { var a = $('#found a'); if (a) go(a.href, true); } if (e.key === 'Escape') { e.target.value = ''; $('#found').innerHTML = ''; } });
  document.addEventListener('pointerdown', function (e) { var a = e.target.closest('a'); if (inside(a) && a.href.split('#')[0] !== here) grab(a.href.split('#')[0]).catch(function () { }); });
  addEventListener('popstate', function (e) { var s = e.state || {}; depth = s.depth || 0; if (location.href.split('#')[0] === here) { if (note().streets) showNote(note()); return; } go(location.href, false, s.y || 0); });
  var tm = $('.to-map'); tm.addEventListener('click', function () { scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); });
  addEventListener('scroll', function () { tm.classList.toggle('on', phone.matches && scrollY > innerHeight * .4); }, { passive: true });

  Promise.all([json('guide'), json('city')]).then(function (r) {
    D = r[0]; station = r[1].stations; D.places.forEach(function (p) { place[p.id] = p; }); D.areas.forEach(function (a) { area[a.id] = a; });
    map = window.JoburgMap($('#map'), D, r[1], json); map.C = r[1];
    map.onArea = function (a) { go(base + 'neighbourhoods/' + a.id + '.html', true); };
    map.onPlace = function (p) { if (p.base) return; if (p.ev) go(base + 'events.html#' + p.id, true); else if (p.page) go(base + 'places/' + p.id + '.html', true); };
    map.onSay = caption;
    $('#zoom-in').onclick = function () { map.zoom(1.6); }; $('#zoom-out').onclick = function () { map.zoom(1 / 1.6); }; $('#whole').onclick = function () { map.reset(); };
    var s = store('joburg-day-1'); if (s && Array.isArray(s.stops)) day = { stops: s.stops.filter(function (i) { return place[i]; }), start: station[s.start] ? s.start : 'san', wd: s.wd >= 0 && s.wd < 7 ? s.wd : day.wd };
    buildIndex(); save(); enter(history.state && history.state.y); window.joburgMap = map;
  }).catch(function (e) { caption('The map did not load. Check your connection, then reload the page.'); if (window.console) console.error(e); });
})();
