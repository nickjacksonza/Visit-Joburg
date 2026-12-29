// Home-page map. Without script the map is a plain picture. With script, picking a suburb (from the list or by tapping
// the map) swaps the picture for the same SVG inline, zooms to the suburb, swaps the 1 km hexagons for the 420 m ones
// and lifts the suburb's hexagons out of the map as columns. "Whole city" zooms back out. The SVG is fetched only when
// someone first uses the picker or taps the map; the 420 m data (map/region.json) only on the first zoom. A few areas
// have a street close-up (map/streets-<id>.json): real streets and buildings, fetched when someone zooms right in there.
(function () {
  var sel = document.getElementById('map-area'), fig = document.getElementById('map'), info = document.getElementById('map-info'),
    out = document.getElementById('map-out');
  if (!sel || !fig || !info || !window.fetch || !window.DOMParser) return;
  var NS = 'http://www.w3.org/2000/svg', kk = 0.7, SLICES = 8, svg = null, loading = null, region = null, full = null, view = null, anim = 0, city = null, goal = null, base = '',
    still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;

  function load() {
    if (loading) return loading;
    var img = fig.querySelector('img');
    base = img.getAttribute('src').replace(/[^/]*$/, '');
    var map = fetch(img.getAttribute('src')).then(function (r) { return r.text(); }).then(function (t) {
      var doc = new DOMParser().parseFromString(t, 'image/svg+xml');
      svg = document.importNode(doc.documentElement, true);
      svg.removeAttribute('width');
      svg.removeAttribute('height');
      svg.setAttribute('class', 'map-svg');
      svg.setAttribute('aria-label', img.getAttribute('alt'));
      svg.setAttribute('preserveAspectRatio', 'xMidYMid meet');
      var fine = document.createElementNS(NS, 'g');
      fine.id = 'fine';
      var hexes = svg.getElementById('hexes');
      hexes.parentNode.insertBefore(fine, hexes.nextSibling);
      fig.replaceChild(svg, img);
      city = union([svg.getElementById('hexes'), svg.getElementById('ring-road')].filter(Boolean));
      full = fit(city, 1.06);
      setScale();
      setView(full);
      window.addEventListener('resize', function () {
        full = fit(city, 1.06);
        setScale();
        cancelAnimationFrame(anim);
        var r = svg.getBoundingClientRect(), h = view[2] * r.height / (r.width || 1);
        setView(goal ? fit(goal, 1) : svg.classList.contains('zoomed') ? [view[0], view[1] + (view[3] - h) / 2, view[2], h] : full);  // a view zoomed by hand keeps its place
        if (!svg.querySelector('.lift')) streetCheck();
      });
      manualZoom();
      svg.addEventListener('click', onTap);
      svg.addEventListener('pointermove', onHover);
      svg.addEventListener('pointerleave', function () { if (hover) hover.setAttribute('class', 'hover-label'); hoverId = null; });
    });
    var reg = fetch(base + 'region.json').then(function (r) { return r.json(); }).then(function (d) { region = d; }, function () {});
    loading = Promise.all([map, reg]);
    return loading;
  }

  // ---- view and zoom
  var px0 = 1;  // the map's width on screen, in pixels
  function setScale() {  // symbols and names print at a steady size on screen: larger units on a small map (a phone), smaller on a big one
    px0 = svg.getBoundingClientRect().width || 1;
    kk = Math.min(1.7, Math.max(0.7, 0.85 / (px0 / full[2])));
    svg.style.setProperty('--k', kk.toFixed(2));
  }

  function setView(v) {
    view = v;
    svg.setAttribute('viewBox', v.map(function (n) { return n.toFixed(2); }).join(' '));
    svg.style.setProperty('--z', (v[2] / full[2]).toFixed(4));
    svg.style.setProperty('--u', (v[2] / px0).toFixed(4));  // map units in one screen pixel: street names and close-up icons keep their size
    var close = px0 / v[2];  // screen pixels per 100 m: 4 is the first view of the 420 m hexagons, NEAR is street level
    svg.style.setProperty('--deep', Math.max(0, Math.min(1, Math.log(close / 4) / Math.log(NEAR / 4))).toFixed(3));
    svg.classList.toggle('zoomed', v[2] < full[2] * 0.95);
    [0.55, 0.28, 0.14].forEach(function (t, i) { svg.classList.toggle('z' + (i + 1), v[2] < full[2] * t * Math.min(1, 0.7 / kk)); });  // names appear level by level, later when they print larger
    placeHills();
  }

  function zoomTo(v, done) {
    cancelAnimationFrame(anim);
    if (still) { setView(v); if (done) done(); return; }
    var from = view.slice(), t0 = performance.now(), T = 700;
    (function step(now) {
      var t = Math.min(1, (now - t0) / T), e = t < .5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
      setView(from.map(function (a, i) { return a + (v[i] - a) * e; }));
      if (t < 1) anim = requestAnimationFrame(step); else if (done) done();
    })(t0);
  }

  // The space the map can use: the whole figure, less the panel when it floats over the map's left side.
  function avail() {
    var r = svg.getBoundingClientRect(), panel = document.querySelector('.map-side'), left = 0;
    if (panel && getComputedStyle(panel).position === 'absolute') left = Math.max(0, panel.getBoundingClientRect().right - r.left + 16);
    return { w: r.width, h: r.height, left: left };
  }

  function fit(b, pad) {  // a viewBox that shows box b (padded) in the free space and fills the figure
    var a = avail(), bw = b.width * pad, bh = b.height * pad;
    var s = Math.min((a.w - a.left) / bw, a.h / bh), vw = a.w / s, vh = a.h / s;
    var cx = b.x + b.width / 2, cy = b.y + b.height / 2;
    return [cx - (a.left + (a.w - a.left) / 2) / s, cy - vh / 2, vw, vh];
  }

  function frame(box) {  // the view for a picked area: room round it, and room above for the raised columns
    var w = Math.max(box.width * 2.2, 60), h = Math.max(box.height * 2.2, 60);
    goal = { x: box.x + box.width / 2 - w / 2, y: box.y + box.height / 2 - h * 0.56, width: w, height: h };
    return fit(goal, 1);
  }

  // ---- zooming by hand: + and - buttons, Ctrl or Cmd with the wheel (a trackpad pinch sends the same), two fingers on touch
  // (one finger still scrolls the page), mouse drag and the keyboard
  var ptrs = {}, drag = null, pinch = null, moved = false, hintTimer = 0, hint = null;

  function toMap(cx, cy) {  // a point on screen, as a point on the map
    var r = svg.getBoundingClientRect();
    return [view[0] + (cx - r.left) / r.width * view[2], view[1] + (cy - r.top) / r.height * view[3]];
  }

  function zoomTarget(f, sx, sy) {  // the view after zooming by f about the map point (sx, sy)
    var least = closeups.some(function (c) { return overlaps(c, view); }) ? Math.min(full[2] * 0.09, px0 / 140) : full[2] * 0.09;  // closer where there are streets to see
    var nw = Math.max(least, Math.min(full[2], view[2] / f)), k = nw / view[2];
    if (nw >= full[2] * 0.999) return full.slice();
    var nx = sx - (sx - view[0]) * k, ny = sy - (sy - view[1]) * k, nh = view[3] * k, m = full[2] * 0.25;
    nx = Math.max(city.x - m - nw / 2, Math.min(city.x + city.width + m - nw / 2, nx));
    ny = Math.max(city.y - m - nh / 2, Math.min(city.y + city.height + m - nh / 2, ny));
    return [nx, ny, nw, nh];
  }

  function settle() {  // after a zoom by hand: the 420 m hexagons when close, the 1 km ones when far
    goal = null;
    out.hidden = false;
    if (view[2] < full[2] * 0.4) showFine(view);
    else if (!svg.querySelector('.lift')) svg.classList.remove('fine');
    streetCheck();
  }

  function nudge(f, cx, cy, smooth) {
    var p = cx == null ? [view[0] + view[2] / 2, view[1] + view[3] / 2] : toMap(cx, cy), v = zoomTarget(f, p[0], p[1]);
    if (smooth) zoomTo(v, settle); else { cancelAnimationFrame(anim); setView(v); settle(); }
  }

  function pan(dx, dy) {  // dx, dy in screen pixels
    var r = svg.getBoundingClientRect(), v = view.slice(), m = full[2] * 0.25;
    v[0] = Math.max(city.x - m - v[2] / 2, Math.min(city.x + city.width + m - v[2] / 2, v[0] - dx / r.width * v[2]));
    v[1] = Math.max(city.y - m - v[3] / 2, Math.min(city.y + city.height + m - v[3] / 2, v[1] - dy / r.height * v[3]));
    cancelAnimationFrame(anim);
    setView(v);
    settle();
  }

  function tell(text) {  // a short hint over the map
    if (!hint) { hint = document.createElement('div'); hint.className = 'map-hint'; hint.setAttribute('role', 'status'); fig.appendChild(hint); }
    hint.textContent = text; hint.hidden = false;
    clearTimeout(hintTimer);
    hintTimer = setTimeout(function () { hint.hidden = true; }, 1800);
  }

  function dist(a, b) { return Math.hypot(a.x - b.x, a.y - b.y); }

  function manualZoom() {
    svg.setAttribute('tabindex', '0');
    svg.addEventListener('wheel', function (e) {
      if (!(e.ctrlKey || e.metaKey)) { tell('Hold Ctrl (Cmd on a Mac) and scroll to zoom the map'); return; }
      e.preventDefault();
      nudge(Math.exp(Math.max(-0.5, Math.min(0.5, -e.deltaY * (e.deltaMode === 1 ? 0.05 : 0.01)))), e.clientX, e.clientY, false);
    }, { passive: false });
    svg.addEventListener('pointerdown', function (e) {
      ptrs[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(ptrs);
      moved = false;
      if (ids.length === 2) { pinch = { d: dist(ptrs[ids[0]], ptrs[ids[1]]), x: (ptrs[ids[0]].x + ptrs[ids[1]].x) / 2, y: (ptrs[ids[0]].y + ptrs[ids[1]].y) / 2 }; drag = null; }
      else if (e.pointerType === 'mouse' && e.button === 0) drag = { x: e.clientX, y: e.clientY };
    });
    window.addEventListener('pointermove', function (e) {
      if (!ptrs[e.pointerId]) return;
      ptrs[e.pointerId] = { x: e.clientX, y: e.clientY };
      var ids = Object.keys(ptrs);
      if (pinch && ids.length === 2) {
        var d = dist(ptrs[ids[0]], ptrs[ids[1]]), x = (ptrs[ids[0]].x + ptrs[ids[1]].x) / 2, y = (ptrs[ids[0]].y + ptrs[ids[1]].y) / 2;
        nudge(d / pinch.d, x, y, false);
        pan(x - pinch.x, y - pinch.y);
        pinch = { d: d, x: x, y: y };
        moved = true;
      } else if (drag && ids.length === 1 && (moved || Math.hypot(e.clientX - drag.x, e.clientY - drag.y) > 5)) {
        moved = true;
        pan(e.clientX - drag.x, e.clientY - drag.y);
        drag = { x: e.clientX, y: e.clientY };
      }
    });
    function lift_(e) { delete ptrs[e.pointerId]; if (Object.keys(ptrs).length < 2) pinch = null; if (!Object.keys(ptrs).length) drag = null; }
    window.addEventListener('pointerup', lift_);
    window.addEventListener('pointercancel', lift_);
    svg.addEventListener('keydown', function (e) {
      var k = e.key, step = 0.15, r = svg.getBoundingClientRect();
      if (k === '+' || k === '=') nudge(1.6, null, null, true);
      else if (k === '-' || k === '_') nudge(1 / 1.6, null, null, true);
      else if (k === 'ArrowLeft') pan(r.width * step, 0);
      else if (k === 'ArrowRight') pan(-r.width * step, 0);
      else if (k === 'ArrowUp') pan(0, r.height * step);
      else if (k === 'ArrowDown') pan(0, -r.height * step);
      else return;
      e.preventDefault();
    });
  }

  var zoomBox = fig.querySelector('.map-zoom');
  if (zoomBox) {
    zoomBox.hidden = false;
    document.getElementById('map-zoom-in').addEventListener('click', function () { load().then(function () { nudge(1.6, null, null, true); }); });
    document.getElementById('map-zoom-out').addEventListener('click', function () { load().then(function () { nudge(1 / 1.6, null, null, true); }); });
  }

  // ---- street close-ups: real streets and buildings in a few areas. A close-up shows once 1 km takes 200 pixels or more
  // on screen. Its drawing is in metres (1 map unit is 100 m), with one path per layer.
  var NEAR = 20, closeups = [].map.call(sel.querySelectorAll('option[data-box]'), function (o) {
    return { id: o.value.slice(8), opt: o, box: o.getAttribute('data-box').split(' ').map(Number), g: null, wait: null };
  });

  function overlaps(c, v) { var b = c.box; return b[0] < v[0] + v[2] && b[0] + b[2] > v[0] && b[1] < v[1] + v[3] && b[1] + b[3] > v[1]; }

  function put(tag, attrs, parent) {
    var n = document.createElementNS(NS, tag);
    Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (parent) parent.appendChild(n);
    return n;
  }

  // A close-up fades out over its last 300 m, and the city's simplified roads fade in there. Each edge is a strip that
  // goes from black (hidden) at the edge to clear inside.
  var FADE = 3;
  function fadeEdges(b, parent) {
    [['l', 0, 0, 1, 0], ['r', 1, 0, 0, 0], ['t', 0, 0, 0, 1], ['b', 0, 1, 0, 0]].forEach(function (s) {
      var id = 'fade-' + s[0], side = s[0] === 'l' || s[0] === 'r';
      if (!svg.getElementById(id)) {
        var g = put('linearGradient', { id: id, 'class': 'fade', x1: s[1], y1: s[2], x2: s[3], y2: s[4] }, svg);
        put('stop', { offset: 0 }, g);
        put('stop', { offset: 1, 'stop-opacity': 0 }, g);
      }
      put('rect', { x: s[0] === 'r' ? b[0] + b[2] - FADE : b[0], y: s[0] === 'b' ? b[1] + b[3] - FADE : b[1], width: side ? FADE : b[2], height: side ? b[3] : FADE, fill: 'url(#' + id + ')' }, parent);
    });
  }

  function fetchStreets(c) {
    return c.wait || (c.wait = fetch(base + 'streets-' + c.id + '.json').then(function (r) { if (!r.ok) throw r; return r.json(); }).then(function (d) {
      var b = c.box, rect = { x: b[0], y: b[1], width: b[2], height: b[3] }, clip = 'clip-' + c.id;
      put('rect', rect, put('clipPath', { id: clip }, svg));
      var g = put('g', { 'class': 'streets', id: 'streets-' + c.id, 'clip-path': 'url(#' + clip + ')' }), m = put('g', { transform: 'scale(.01)' }, g);
      d.layers.forEach(function (l) {
        if (l[0] === 's1') put('path', { 'class': 'st-s1 edge', d: l[1] }, m);  // freeways get a dark edge, like the ring road
        put('path', { 'class': 'st-' + l[0], d: l[1] }, m);
      });
      points().forEach(function (pt) {  // attractions at their real spot, no longer in the middle of a hexagon
        if (pt.x < b[0] || pt.x > b[0] + b[2] || pt.y < b[1] || pt.y > b[1] + b[3]) return;
        put('g', { transform: 'translate(' + pt.x + ' ' + pt.y + ')' }, g).appendChild(iconEl(0, 0, 20, pt.icon));
      });
      d.names.forEach(function (n) {
        put('text', { 'class': 'sn ' + n[3] }, put('g', { transform: 'translate(' + n[0] / 100 + ' ' + n[1] / 100 + ') rotate(' + n[2] + ')' }, g)).textContent = n[4];
      });
      // the city's simplified roads would run beside the real ones, so they stop at the close-up's edge
      var mask = svg.getElementById('off-streets');
      if (!mask) {
        mask = put('mask', { id: 'off-streets', maskUnits: 'userSpaceOnUse', x: -1000, y: -1000, width: 3000, height: 3000 }, svg);
        put('rect', { 'class': 'mask-on', x: -1000, y: -1000, width: 3000, height: 3000 }, mask);
      }
      var fade = put('mask', { id: 'edge-' + c.id, maskUnits: 'userSpaceOnUse', x: b[0], y: b[1], width: b[2], height: b[3] }, svg);
      put('rect', rect, fade).setAttribute('class', 'mask-on');
      fadeEdges(b, fade);
      // the same fade cuts the close-up's shape out of the city's roads, so close-ups that overlap run together
      var hole = put('rect', rect, mask);
      hole.setAttribute('class', 'mask-off');
      hole.setAttribute('mask', 'url(#edge-' + c.id + ')');
      svg.getElementById('areas').parentNode.insertBefore(g, svg.getElementById('areas'));
      c.g = g;
    }).catch(function (e) { c.wait = null; throw e; }));
  }

  function streetCheck() {  // after a zoom or a move: show the close-ups in view when near enough, and hide them when not
    var here = view[2] * NEAR < px0 && !svg.classList.contains('heights') ? closeups.filter(function (c) { return overlaps(c, view); }) : [];
    var ready = here.filter(function (c) { return c.g; });
    ready.forEach(function (c) {  // the fade is only drawn while an edge is in view: it is slow to paint
      var b = c.box, v = view, inside = v[0] > b[0] + FADE && v[1] > b[1] + FADE && v[0] + v[2] < b[0] + b[2] - FADE && v[1] + v[3] < b[1] + b[3] - FADE;
      if (inside) c.g.removeAttribute('mask'); else c.g.setAttribute('mask', 'url(#edge-' + c.id + ')');
    });
    here.forEach(function (c) {
      if (!c.g && !c.wait) fetchStreets(c).then(streetCheck, function () { tell('The streets did not load. Check your connection and zoom again.'); });
    });
    if (ready.length && !svg.classList.contains('near')) clear();  // raised columns would hide the streets
    svg.classList.toggle('near', ready.length > 0);
    [[45, 's2'], [90, 's3']].forEach(function (t) { svg.classList.toggle(t[1], ready.length > 0 && view[2] * t[0] < px0); });
    return ready.length;
  }

  function streetsOff() { ['near', 's2', 's3'].forEach(function (n) { svg.classList.remove(n); }); }

  function pickStreets(c, at) {  // go to a close-up: as much as fits around its centre, or around the suburb at this map point
    pressed(null);
    clear();
    out.hidden = false;
    info.textContent = '';
    var h = document.createElement('h3'), p = document.createElement('p'), b = c.box, a = avail(), most = NEAR * 1.1;
    h.textContent = c.opt.getAttribute('data-name') + ' streets';
    p.textContent = 'Streets and buildings around ' + c.opt.getAttribute('data-around') + ', from OpenStreetMap. Some buildings are not mapped yet. Zoom in for more street names.';
    info.appendChild(h);
    info.appendChild(p);
    if (at) most *= 2;
    var w = Math.min(b[2], (a.w - a.left) / most), hh = Math.min(b[3], a.h / most);
    at = at || c.opt.getAttribute('data-centre').split(' ').map(Number);
    var x = at[0], y = at[1];
    goal = { x: x - w / 2, y: y - hh / 2, width: w, height: hh };
    var target = fit(goal, 1), got = fetchStreets(c);
    zoomTo(target, function () { showFine(target); got.then(streetCheck, function () { tell('The streets did not load. Check your connection and try again.'); }); });
  }

  function streetButton(id) {  // in the notes of a suburb that a close-up covers
    var g = svg.getElementById('hex-' + id), b = g && g.getBBox(), x = b && b.x + b.width / 2, y = b && b.y + b.height / 2;
    var c = b && closeups.filter(function (c) { var q = c.box; return x > q[0] && x < q[0] + q[2] && y > q[1] && y < q[1] + q[3]; })[0];
    if (!c) return;
    var t = document.createElement('button');
    t.type = 'button';
    t.className = 'btn btn-ghost';
    t.textContent = 'See its streets';
    t.addEventListener('click', function () { sel.value = 'streets:' + c.id; pickStreets(c, [x, y]); svg.focus(); });  // the map may be off screen on a phone: focus brings it into view
    info.appendChild(t);
  }

  // ---- the 420 m hexagons
  function hexD(x, y, r) {
    var d = '';
    for (var k = 0; k < 6; k++) {
      var t = Math.PI / 180 * (30 + 60 * k);
      d += (k ? 'L' : 'M') + (x + r * Math.cos(t)).toFixed(2) + ',' + (y + r * Math.sin(t)).toFixed(2);
    }
    return d + 'Z';
  }

  function fineGroup(id) {
    var g = svg.getElementById('fine-' + id);
    if (g || !region || !region.areas[id]) return g;
    g = document.createElementNS(NS, 'g');
    g.id = 'fine-' + id;
    region.areas[id].forEach(function (c) {
      var p = document.createElementNS(NS, 'path');
      p.setAttribute('d', hexD(c[0], c[1], region.r));
      p.setAttribute('fill', '#' + c[2]);
      p.setAttribute('stroke', '#' + c[2]);  // no width until a street close-up, where it narrows the gaps between hexagons
      g.appendChild(p);
    });
    svg.getElementById('fine').appendChild(g);
    return g;
  }

  function showFine(v) {  // draw the 420 m hexagons of every area that reaches into the view
    if (!region) return false;
    Object.keys(region.areas).forEach(function (id) {
      var b = region.box || (region.box = {}), cs = region.areas[id];
      if (!b[id]) {
        var xs = cs.map(function (c) { return c[0]; }), ys = cs.map(function (c) { return c[1]; });
        b[id] = [Math.min.apply(0, xs), Math.min.apply(0, ys), Math.max.apply(0, xs), Math.max.apply(0, ys)];
      }
      var q = b[id];
      if (q[2] >= v[0] && q[0] <= v[0] + v[2] && q[3] >= v[1] && q[1] <= v[1] + v[3]) fineGroup(id);
    });
    fineIcons();
    svg.classList.add('fine');
    return true;
  }

  // ---- attraction icons: printed in the hexagon that holds each attraction, and on top of a raised column
  function points() {  // every attraction on the map: its point, icon and rank (lower ranks win when a hexagon has several)
    return [].map.call(svg.querySelectorAll('#attractions circle'), function (c) {
      var cls = c.getAttribute('class') || '', i = cls.match(/\bi-([\w-]+)/), p = cls.match(/\bp-(\d+)/);
      return { x: +c.getAttribute('cx'), y: +c.getAttribute('cy'), icon: i ? i[1] : 'day-trips', rank: p ? +p[1] : 99 };
    });
  }

  function iconEl(x, y, r, icon) {  // the same drawing tools/make_map.py prints in the city hexagons
    var g = document.createElementNS(NS, 'g'), c = document.createElementNS(NS, 'circle'), u = document.createElementNS(NS, 'use'), s = r * 0.95;
    g.setAttribute('class', 'hex-icon');
    c.setAttribute('cx', x); c.setAttribute('cy', y); c.setAttribute('r', (r * 0.62).toFixed(2));
    u.setAttribute('href', '#icon-' + icon);
    u.setAttribute('x', (x - s / 2).toFixed(2)); u.setAttribute('y', (y - s / 2).toFixed(2));
    u.setAttribute('width', s.toFixed(2)); u.setAttribute('height', s.toFixed(2));
    u.setAttribute('fill', 'none'); u.setAttribute('stroke-width', '2.4');
    u.setAttribute('stroke-linecap', 'round'); u.setAttribute('stroke-linejoin', 'round');
    g.appendChild(c); g.appendChild(u);
    return g;
  }

  function fineIcons() {  // once: an icon in each 420 m hexagon that holds an attraction
    if (svg.getElementById('fine-icons') || !region) return;
    var layer = document.createElementNS(NS, 'g'), R = region.r / 0.95, cells = [], best = {};
    layer.id = 'fine-icons';
    Object.keys(region.areas).forEach(function (id) { region.areas[id].forEach(function (c) { cells.push(c); }); });
    points().forEach(function (pt) {
      var near = null, d = Infinity;
      cells.forEach(function (c) { var e = Math.hypot(c[0] - pt.x, c[1] - pt.y); if (e < d) { d = e; near = c; } });
      if (!near || d > 2 * R) return;  // a point in a gap takes the next hexagon; one far from any is left out
      var k = near[0] + ',' + near[1];
      if (!best[k] || pt.rank < best[k].rank) best[k] = { x: near[0], y: near[1], icon: pt.icon, rank: pt.rank };
    });
    Object.keys(best).forEach(function (k) { layer.appendChild(iconEl(best[k].x, best[k].y, R, best[k].icon)); });
    var city = svg.getElementById('hex-icons');
    if (city) city.parentNode.insertBefore(layer, city); else svg.appendChild(layer);
  }

  function iconAt(x, y, r) {  // the printed icon in the hexagon centred near (x, y), at the level now on show
    var layer = svg.getElementById(svg.classList.contains('fine') ? 'fine-icons' : 'hex-icons');
    if (!layer) return null;
    var gs = layer.querySelectorAll('.hex-icon');
    for (var i = 0; i < gs.length; i++) {
      var c = gs[i].querySelector('circle');
      if (Math.hypot(+c.getAttribute('cx') - x, +c.getAttribute('cy') - y) < r * 0.5) return gs[i];
    }
    return null;
  }

  // ---- picking and lifting
  function clear() {
    streetsOff();
    svg.classList.remove('heights', 'trail-on');
    var old = svg.querySelector('.lift');
    if (old) old.parentNode.removeChild(old);
    [].forEach.call(svg.querySelectorAll('.picked'), function (n) { n.classList.remove('picked'); });
    [].forEach.call(svg.querySelectorAll('.lifted'), function (n) { n.classList.remove('lifted'); });
    svg.classList.remove('picking');
  }

  function centreY(d) {
    var n = d.match(/-?\d+(\.\d+)?/g).map(Number), y = 0;
    for (var i = 1; i < n.length; i += 2) y += n[i];
    return y / (n.length / 2);
  }

  function lift(groups, name, share, colour, gradient) {  // groups: the hexagon groups to raise; name: the label over them; colour: an area list's
    var cells = [];
    groups.forEach(function (grp) {
      [].forEach.call(grp.tagName === 'path' ? [grp] : grp.querySelectorAll('path'), function (p) {
        var d = p.getAttribute('d');
        cells.push({ d: d, y: centreY(d) });
      });
    });
    cells.sort(function (a, b) { return a.y - b.y; });
    var top = cells.length ? cells[0].y : 0, span = cells.length > 1 ? cells[cells.length - 1].y - top : 1;
    var n = cells.length > 300 ? 4 : SLICES, height = view[3] * share;
    var g = document.createElementNS(NS, 'g');
    g.setAttribute('class', 'lift' + (colour ? ' hl-' + colour : '') + (gradient ? ' gradient' : ''));
    g.style.setProperty('--step', (height / n).toFixed(2) + 'px');
    cells.forEach(function (c) {
      for (var k = 1; k <= n; k++) {
        var s = document.createElementNS(NS, 'path');
        s.setAttribute('d', c.d);
        s.setAttribute('class', 'slice k' + k + (k === n ? ' top' : ''));
        if (gradient) s.style.setProperty('--t', ((c.y - top) / span).toFixed(3));  // 0 in the north (gold) to 1 in the south (purple)
        g.appendChild(s);
      }
    });
    cells.forEach(function (c) {  // an attraction's icon rides on top of its column
      var n2 = c.d.match(/-?\d+(\.\d+)?/g).map(Number), cx = 0, cy = 0, k2 = n2.length / 2;
      for (var i = 0; i < n2.length; i += 2) { cx += n2[i]; cy += n2[i + 1]; }
      cx /= k2; cy /= k2;
      var flat = iconAt(cx, cy, Math.hypot(n2[0] - cx, n2[1] - cy));
      if (!flat) return;
      var top = flat.cloneNode(true);
      top.setAttribute('class', 'tower-icon k' + n);
      flat.classList.add('lifted');
      g.appendChild(top);
    });
    var x0 = Infinity, x1 = -Infinity, y0 = Infinity;
    groups.forEach(function (grp) {
      var b = grp.getBBox();
      x0 = Math.min(x0, b.x); x1 = Math.max(x1, b.x + b.width); y0 = Math.min(y0, b.y);
    });
    var l = document.createElementNS(NS, 'text');
    l.setAttribute('class', 'lift-label');
    l.setAttribute('x', (x0 + x1) / 2);
    l.setAttribute('y', y0 - height - 8 * view[2] / full[2]);
    l.setAttribute('text-anchor', 'middle');
    l.setAttribute('font-size', '13');
    l.setAttribute('font-weight', '700');
    l.setAttribute('font-family', 'Inter, Arial, sans-serif');
    l.setAttribute('stroke-width', '3');
    l.setAttribute('paint-order', 'stroke');
    l.textContent = name;
    g.appendChild(l);
    svg.appendChild(g);
    requestAnimationFrame(function () { requestAnimationFrame(function () { g.classList.add('up'); }); });
  }

  function pickRegion(rid) {  // a whole part of the city: stay at whole-city view and raise every suburb in it
    clear();
    pressed(null);
    svg.classList.remove('fine');
    var opts = [].slice.call(sel.querySelectorAll('option[data-region="' + rid + '"]'));
    var groups = opts.map(function (o) { return svg.getElementById('hex-' + o.value); }).filter(Boolean);
    if (!groups.length) return;
    out.hidden = false;
    svg.classList.add('picking');
    groups.forEach(function (g) { g.classList.add('picked'); });
    var name = sel.options[sel.selectedIndex].getAttribute('data-name');
    info.textContent = '';
    var h = document.createElement('h3'), p = document.createElement('p');
    h.textContent = name;
    p.textContent = groups.length + ' suburbs on the map: ' + opts.map(function (o) { return o.textContent; }).join(', ') + '. Pick one to zoom in.';
    info.appendChild(h);
    info.appendChild(p);
    goal = null;
    zoomTo(full.slice(), function () { lift(groups, name, 0.035); });
  }

  function pickTrail() {  // the Braamfontein Spruit Trail: zoom to fit it, and light up the parks it passes through
    clear();
    pressed('trail');
    var line = svg.querySelector('#trail .trail-line'), opt = sel.querySelector('option[value="trail"]');
    if (!line || !opt) return;
    out.hidden = false;
    svg.classList.add('picking', 'trail-on');
    info.textContent = '';
    var add = function (tag, text, to) { var n = document.createElement(tag); n.textContent = text; (to || info).appendChild(n); return n; };
    add('h3', opt.getAttribute('data-name'));
    add('p', "A green corridor along the Braamfontein Spruit (a spruit is a stream), from Albert's Farm past Emmarentia Dam, Delta Park and Rivonia to just north of the N1. People cycle, run and walk it.");
    add('p', 'Jozi Trails looks after the trail and puts it at about 37 km. The line here is about ' + opt.getAttribute('data-km') + ' km of paths from OpenStreetMap, with short links on streets. It is a guide to where the trail runs, so check the route and its condition with Jozi Trails before you ride.');
    var a = add('a', 'See the Jozi Trails maps', add('p', ''));
    a.href = 'https://jozitrails.co.za/map/';
    a.rel = 'noopener';
    var b = line.getBBox();
    goal = { x: b.x - b.width * 0.35, y: b.y - b.height * 0.08, width: b.width * 1.7, height: b.height * 1.2 };  // room for the names at the sides
    var target = fit(goal, 1);
    zoomTo(target, function () { showFine(target); });
  }

  function pickGroup(opt) {  // an area list such as The Parks (an option or a panel button): zoom to fit and raise its suburbs
    clear();
    var ids = opt.getAttribute('data-areas').split(' ');
    pressed(opt.getAttribute('value') || opt.getAttribute('data-list'));
    var city = ids.map(function (i) { return svg.getElementById('hex-' + i); }).filter(Boolean);
    if (!city.length) return;
    out.hidden = false;
    svg.classList.add('picking');
    city.forEach(function (g) { g.classList.add('picked'); });
    var names = ids.map(function (i) { var o = sel.querySelector('option[value="' + i + '"]'); return o ? o.textContent : i; });
    info.textContent = '';
    var h = document.createElement('h3'), p = document.createElement('p');
    h.textContent = opt.getAttribute('data-name');
    p.textContent = (opt.getAttribute('data-aka') ? 'Also called ' + opt.getAttribute('data-aka') + '. ' : '') +
      'Takes in ' + names.join(', ') + '. Pick one to read about it.';
    info.appendChild(h);
    info.appendChild(p);
    var target = frame(union(city));
    zoomTo(target, function () {
      var fine = showFine(target) ? ids.map(fineGroup).filter(Boolean) : [];
      fine.forEach(function (g) { g.classList.add('picked'); });
      lift(fine.length ? fine : city, opt.getAttribute('data-name'), 0.06, opt.getAttribute('data-colour'));
    });
  }

  function stationHexes() {  // the 1 km hexagons that hold a Gautrain station, each with its station's name
    var found = [], seen = {}, paths = [].slice.call(svg.querySelectorAll('#hexes path'));
    [].forEach.call(svg.querySelectorAll('#gautrain-stations > g'), function (n) {
      var b = n.getBBox(), pt = new DOMPoint(b.x + b.width / 2, b.y + b.height / 2), id = n.id.replace(/^station-/, ''),
        t = svg.getElementById('station-label-' + id);
      var hit = null, near = null, best = Infinity;
      for (var i = 0; i < paths.length && !hit; i++) {
        if (paths[i].isPointInFill && paths[i].isPointInFill(pt)) hit = paths[i];
        else {  // a station can sit in the thin gap between two hexagons: take the nearest one, within a hexagon's reach
          var q = paths[i].getBBox(), dist = Math.hypot(q.x + q.width / 2 - pt.x, q.y + q.height / 2 - pt.y);
          if (dist < best && dist <= q.width * 0.75) { best = dist; near = paths[i]; }
        }
      }
      hit = hit || near;
      if (!hit) return;
      var key = hit.getAttribute('d'), nm = t ? t.textContent.replace(/ Station$/, '') : n.id;
      if (seen[key]) seen[key].names.push(nm);  // two stations can share a hexagon, such as Rhodesfield and the airport
      else { seen[key] = { path: hit, names: [nm] }; found.push(seen[key]); }
    });
    return found;
  }

  function pickGautrain() {  // stay at whole-city view and raise the hexagon under each station, gold in the north to purple in the south
    clear();
    pressed('gautrain');
    var hexes = stationHexes(), opt = sel.querySelector('option[value="gautrain"]');
    if (!hexes.length) return;
    out.hidden = false;
    svg.classList.add('picking');
    svg.classList.remove('fine');
    hexes.forEach(function (h) { h.path.classList.add('picked'); });
    info.textContent = '';
    var h = document.createElement('h3'), p = document.createElement('p');
    h.textContent = 'Gautrain stations';
    var names = [].concat.apply([], hexes.map(function (x) { return x.names; }));
    p.textContent = names.length + ' stations on the map: ' + names.join(', ') + '. Stations further out are off the edge of the map.';
    info.appendChild(h);
    info.appendChild(p);
    if (opt && opt.getAttribute('data-href')) {
      var a = document.createElement('a'), q = document.createElement('p');
      a.href = opt.getAttribute('data-href');
      a.textContent = 'Read the Gautrain guide';
      q.appendChild(a);
      info.appendChild(q);
    }
    goal = null;
    zoomTo(full.slice(), function () { lift(hexes.map(function (x) { return x.path; }), 'Gautrain stations', 0.07, null, true); });
  }

  // ---- hills and ridges: every 420 m hexagon stands at its real height, drawn HIGH units tall from the lowest to the
  // highest. One row of hexagons never hides itself, so each row is a few paths (a side and a top for each colour step),
  // drawn from north to south.
  var HIGH = 42, STEPS = 10, land = null, hills = [];
  function metres(m) { return String(m).replace(/(\d)(\d{3})$/, '$1,$2') + ' m'; }

  function drawHeights(d) {
    var cells = [], rows = {}, lo = Infinity, hi = -Infinity, r = region.r / 0.95, w = r * Math.sqrt(3) / 2;
    Object.keys(region.areas).forEach(function (id) {
      region.areas[id].forEach(function (c, i) {
        var m = d.areas[id][i];
        cells.push([c[0], c[1], m]);
        lo = Math.min(lo, m); hi = Math.max(hi, m);
      });
    });
    var up = function (m) { return (m - lo) / (hi - lo) * HIGH; }, f = function (n) { return n.toFixed(1); };
    cells.forEach(function (c) {
      var k = Math.round(c[1] / (r * 1.5)), s = Math.min(STEPS - 1, Math.floor((c[2] - lo) / (hi - lo) * STEPS)), x = c[0], y = c[1], t = y - up(c[2]);
      var row = rows[k] || (rows[k] = {}), p = row[s] || (row[s] = ['', '']);
      p[0] += 'M' + f(x - w) + ' ' + f(t + r / 2) + 'L' + f(x) + ' ' + f(t + r) + 'L' + f(x + w) + ' ' + f(t + r / 2) + 'V' + f(y + r / 2) + 'L' + f(x) + ' ' + f(y + r) + 'L' + f(x - w) + ' ' + f(y + r / 2) + 'Z';
      p[1] += 'M' + f(x) + ' ' + f(t - r) + 'L' + f(x + w) + ' ' + f(t - r / 2) + 'V' + f(t + r / 2) + 'L' + f(x) + ' ' + f(t + r) + 'L' + f(x - w) + ' ' + f(t + r / 2) + 'V' + f(t - r / 2) + 'Z';
    });
    var g = put('g', { id: 'heights' });
    Object.keys(rows).map(Number).sort(function (a, b) { return a - b; }).forEach(function (k) {
      [0, 1].forEach(function (part) {
        Object.keys(rows[k]).forEach(function (s) { put('path', { 'class': (part ? 'ht' : 'hs') + ' h' + s, d: rows[k][s][part] }, g); });
      });
    });
    function lifted(x, y) {  // the height under a point: the nearest hexagon's
      var best = Infinity, m = lo;
      cells.forEach(function (c) { var e = (c[0] - x) * (c[0] - x) + (c[1] - y) * (c[1] - y); if (e < best) { best = e; m = c[2]; } });
      return y - up(m);
    }
    ['n1', 'n3', 'n12'].forEach(function (n) {  // the ring road, laid over the ground, to show where you are
      var road = svg.getElementById('ring-' + n), dd = '';
      if (!road) return;
      for (var i = 0, len = road.getTotalLength(), q; i <= Math.ceil(len / 3); i++) {
        q = road.getPointAtLength(Math.min(len, i * 3));
        dd += (i ? 'L' : 'M') + f(q.x) + ' ' + f(lifted(q.x, q.y));
      }
      put('path', { 'class': 'hroad edge', d: dd }, g);
      put('path', { 'class': 'hroad', d: dd }, g);
    });
    d.hills.forEach(function (h) {
      var o = put('g', { transform: 'translate(' + h[0] + ' ' + f(lifted(h[0], h[1])) + ')' }, g), n = put('g', { 'class': 'hill' }, o);
      var stalk = put('path', {}, n), name = put('text', {}, n), high = put('text', { 'class': 'metres' }, n);
      name.textContent = h[2];
      high.textContent = 'about ' + metres(h[3]);
      hills.push({ x: h[0], y: lifted(h[0], h[1]), g: o, stalk: stalk, name: name, high: high, w: 0 });
    });
    svg.appendChild(g);
    return { lo: lo, hi: hi };
  }

  // Hill names, the first in map.json first: each takes the shortest stalk that keeps it clear of the names already placed,
  // or waits until someone zooms in.
  function placeHills() {
    if (!hills.length || !svg.classList.contains('heights')) return;
    var s = view[2] / full[2] * kk / 0.7, used = [];
    hills.forEach(function (h) {
      h.w = h.w || Math.max(h.name.getComputedTextLength(), h.high.getComputedTextLength()) / 2 + 4;
      var x = h.x / s, y = h.y / s, up = [16, 44, 72].filter(function (t) {
        var mine = [[x - h.w, y - t - 26, x + h.w, y - t + 1], [x - 2, y - t, x + 2, y]];
        return !used.some(function (u) { return mine.some(function (m) { return m[0] < u[2] && m[2] > u[0] && m[1] < u[3] && m[3] > u[1]; }); });
      })[0];
      h.g.setAttribute('visibility', up ? 'visible' : 'hidden');
      if (!up) return;
      used.push([x - h.w, y - up - 26, x + h.w, y - up + 1], [x - 2, y - up, x + 2, y]);
      h.stalk.setAttribute('d', 'M0 0V' + -up);
      h.name.setAttribute('y', -up - 12);
      h.high.setAttribute('y', -up - 1);
    });
  }

  function pickHeights() {
    clear();
    pressed('heights');
    if (!region) { tell('The heights did not load. Check your connection and try again.'); return; }
    out.hidden = false;
    info.textContent = '';
    var h = document.createElement('h3'), p = document.createElement('p');
    h.textContent = 'Hills and ridges';
    info.appendChild(h);
    info.appendChild(p);
    goal = null;
    zoomTo(full.slice());
    land = land || fetch(base + 'heights.json').then(function (r) { if (!r.ok) throw r; return r.json(); }).then(drawHeights);
    land.then(function (l) {
      if (!p.isConnected) return;  // something else was picked meanwhile
      var tall = Math.round(HIGH / ((l.hi - l.lo) / 100)), near10 = function (m) { return metres(Math.round(m / 10) * 10); };
      p.textContent = 'Each hexagon stands at its real height above sea level, drawn about ' + tall + ' times taller than life so you can see it. ' +
        'The gold-coloured high ground across the middle is the Witwatersrand, where gold was found in 1886. The white line is the ring road.';
      var key = document.createElement('div'), note = document.createElement('p');
      key.className = 'height-key';
      [near10(l.lo), near10(l.hi)].forEach(function (t) { var s = document.createElement('span'); s.textContent = t; key.appendChild(s); });
      note.className = 'height-note';
      note.textContent = 'Heights include trees and buildings. Source: Copernicus DEM GLO-30 © DLR e.V. and Airbus, provided under COPERNICUS by the European Union and ESA.';
      info.appendChild(key);
      info.appendChild(note);
      svg.classList.add('heights');
      placeHills();
      reveal();  // the note is long, and pushes the map down on a phone
    }, function () { land = null; tell('The heights did not load. Check your connection and try again.'); });
  }

  function union(groups) {
    var x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    groups.forEach(function (g) {
      var b = g.getBBox();
      x0 = Math.min(x0, b.x); y0 = Math.min(y0, b.y); x1 = Math.max(x1, b.x + b.width); y1 = Math.max(y1, b.y + b.height);
    });
    return { x: x0, y: y0, width: x1 - x0, height: y1 - y0 };
  }

  // ---- names: the map file holds them (region names, then area names by level); any area's name shows under the pointer
  var hover = null, hoverId = null;
  function onHover(e) {
    var g = e.target.closest && e.target.closest('[id^="hex-"], [id^="fine-"]');
    var id = g ? g.id.replace(/^(hex|fine)-/, '') : null, o = id && sel.querySelector('option[value="' + id + '"]');
    if (!o) { if (hover) hover.setAttribute('class', 'hover-label'); hoverId = null; return; }
    if (id === hoverId) return;
    hoverId = id;
    if (!hover) { hover = document.createElementNS(NS, 'text'); svg.appendChild(hover); }
    var b = g.getBBox();
    hover.setAttribute('x', b.x + b.width / 2);
    hover.setAttribute('y', b.y + b.height / 2);
    hover.textContent = o.textContent;
    hover.setAttribute('class', 'hover-label on');
    svg.appendChild(hover);
  }

  function pick(id) {
    if (id && id.indexOf('streets:') === 0) return pickStreets(closeups.filter(function (c) { return 'streets:' + c.id === id; })[0]);
    if (id === 'gautrain') return pickGautrain();
    if (id === 'heights') return pickHeights();
    if (id === 'trail') return pickTrail();
    if (id && id.indexOf('all:') === 0) return pickRegion(id.slice(4));
    if (id && id.indexOf('group:') === 0) return pickGroup(sel.options[sel.selectedIndex]);
    pressed(null);
    clear();
    var city = id && svg.getElementById('hex-' + id);
    if (!city) { info.textContent = ''; whole(); return; }
    out.hidden = false;
    svg.classList.add('picking');
    city.classList.add('picked');
    var outline = svg.getElementById(id);
    if (outline) outline.classList.add('picked');
    show(sel.options[sel.selectedIndex]);
    streetButton(id);
    var target = frame(city.getBBox());
    zoomTo(target, function () {
      var grp = showFine(target) && fineGroup(id);
      if (grp) grp.classList.add('picked');
      lift([grp || city], sel.options[sel.selectedIndex].textContent, 0.06);
    });
  }

  function whole() {
    pressed(null);
    if (!svg) return;
    clear();
    svg.classList.remove('fine');
    out.hidden = true;
    goal = null;
    zoomTo(full.slice());
  }

  function show(opt) {
    info.textContent = '';
    if (!opt || !opt.value) return;
    var h = document.createElement('h3'), p = document.createElement('p');
    h.textContent = opt.textContent;
    p.textContent = opt.getAttribute('data-summary') || 'We have not written up this area yet.';
    info.appendChild(h);
    info.appendChild(p);
    if (opt.getAttribute('data-href')) {
      var a = document.createElement('a'), q = document.createElement('p');
      a.href = opt.getAttribute('data-href');
      a.textContent = 'Read the ' + opt.textContent + ' guide';
      q.appendChild(a);
      info.appendChild(q);
    }
  }

  function onTap(e) {
    if (moved) { moved = false; return; }  // the end of a drag is not a tap
    var g = e.target.closest('[id^="hex-"], [id^="fine-"]');
    var id = g ? g.id.replace(/^(hex|fine)-/, '') : null;
    if (!id) {
      var a = e.target.closest('#areas > *');
      id = a ? a.id : null;
    }
    if (!id || !sel.querySelector('option[value="' + id + '"]')) return;
    sel.value = id;
    if (svg.classList.contains('near')) {  // among the streets, a tap names the suburb and stays put
      pressed(null);
      show(sel.options[sel.selectedIndex]);
      return;
    }
    pick(id);
  }

  // ---- the panels: each can fold away under its heading; the Area lists panel picks a list
  var lists = [].slice.call(document.querySelectorAll('.map-list'));
  function pressed(key) { lists.forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-list') === key)); }); }
  lists.forEach(function (b) {
    b.addEventListener('click', function () {
      var o = sel.querySelector('option[value="' + b.getAttribute('data-list') + '"]');
      sel.value = o ? o.value : '';
      load().then(function () { var k = b.getAttribute('data-list'); if (k === 'gautrain') pickGautrain(); else if (k === 'heights') pickHeights(); else if (k === 'trail') pickTrail(); else pickGroup(b); reveal(); });
    });
  });
  pressed(null);
  [].forEach.call(document.querySelectorAll('.map-panel'), function (panel) {
    var h = panel.querySelector('h2, h3'), body = panel.querySelector('.map-panel-body');
    if (!h || !body) return;
    var b = document.createElement('button');
    b.type = 'button';
    b.setAttribute('aria-expanded', 'true');
    b.setAttribute('aria-controls', body.id);
    b.textContent = h.textContent;
    h.textContent = '';
    h.appendChild(b);
    b.addEventListener('click', function () {
      var open = b.getAttribute('aria-expanded') !== 'true';
      b.setAttribute('aria-expanded', String(open));
      body.hidden = !open;
    });
  });
  if (!lists.length) { var lp = document.querySelector('.map-panel-lists'); if (lp) lp.hidden = true; }

  // On a phone the lists come after the map; on a wide screen they float over it with the picker.
  var wide = window.matchMedia('(min-width:60em)'), listPanel = document.querySelector('.map-panel-lists'), side = document.querySelector('.map-side');
  function place() { if (listPanel && side) (wide.matches ? side : side.parentNode).appendChild(listPanel); }
  place();
  if (wide.addEventListener) wide.addEventListener('change', place);

  function reveal() {  // on a phone, bring the map into view after a choice
    if (!wide.matches) fig.scrollIntoView({ block: 'end', behavior: still ? 'auto' : 'smooth' });
  }

  sel.addEventListener('focus', load);
  sel.addEventListener('change', function () { load().then(function () { pick(sel.value); if (sel.value) reveal(); }); });
  out.addEventListener('click', function () { sel.value = ''; info.textContent = ''; whole(); sel.focus(); });
  fig.addEventListener('click', function () { if (!svg) load(); });
})();
