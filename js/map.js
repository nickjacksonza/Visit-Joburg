/* The city as hexagon columns, and four parts of it as real streets, drawn on one canvas.
   JoburgMap(canvas, D, C, load) gets the guide's names (guide.json), the map (city.json) and a loader for the big files:
   the 420 m hexagons (region.json, on the first zoom) and the streets (streets-<id>.json, when someone goes there).
   The rest of the site talks to it through show(), layer(), zoom() and reset(), and listens to onArea, onPlace and onSay. */
function JoburgMap(canvas, D, C, load) {
  const ctx = canvas.getContext('2d');
  const TILT = 0.64, still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const DIM = [27, 66, 45], CITY = [Math.min(...C.big.map(h => h[0])) + 24, Math.min(...C.big.map(h => h[1])) + 4, Math.max(...C.big.map(h => h[0])) - 14, Math.max(...C.big.map(h => h[1])) - 8];
  let W = 0, Ht = 0, dpr = 1, dirty = true, last = 0, intro = still ? 1 : 0;
  let cam = { x: 300, y: 300, z: 1 }, goal = null, view = { areas: null, pins: [], route: null }, hover = -1;
  const lift = D.areas.map(() => 0), glow = D.areas.map(() => 1);
  const rgb = h => [0, 2, 4].map(i => parseInt(h.slice(i, i + 2), 16));
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  const css = c => `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})`;
  const prep = (list, r) => ({ r, h: list.map(([x, y, a, e, c]) => ({ x, y, a, e: Math.max(0, (e - 1420) / 380), c: rgb(c), d: Math.hypot(x - 312, y - 372) })).sort((p, q) => p.y - q.y || p.x - q.x) });
  const big = prep(C.big, 6.05);
  let fine = null, asked = false;
  const wantFine = () => { if (!asked) { asked = true; load('region').then(f => { fine = prep(f, 2.42); sheet.z = 0; dirty = true }, () => { asked = false }) } };
  const pick2 = z => { if (z <= 3.4) return big; wantFine(); return fine || big };
  const ground = (x, y) => { let b = 1e9, e = 0; for (const h of big.h) { const d = (h.x - x) ** 2 + (h.y - y) ** 2; if (d < b) { b = d; e = h.e } } return b < 160 ? e : 0 };
  const dense = line => { const o = []; line.forEach((p, i) => { if (i) { const q = line[i - 1], n = Math.ceil(Math.hypot(p[0] - q[0], p[1] - q[1]) / 5); for (let k = 1; k < n; k++) { const x = q[0] + (p[0] - q[0]) * k / n, y = q[1] + (p[1] - q[1]) * k / n; o.push([x, y, ground(x, y)]) } } o.push([p[0], p[1], ground(p[0], p[1])]) }); return o };
  const ring = Object.values(C.ring).flat().map(dense), fast = C.fast.map(dense), main = C.main.map(dense), gau = C.gautrain.map(dense), trail = C.trail.map(dense), parks = new Path2D(C.parks);
  const layers = { gautrain: false, trail: false };
  const under = (x, y) => { let b = 60, a = -1; for (const h of big.h) { const d = (h.x - x) ** 2 + (h.y - y) ** 2; if (d < b) { b = d; a = h.a } } return a };
  D.places.forEach(p => { p.e = ground(...p.p); p.on = under(...p.p) }); // on: the area whose hexagon really holds this place
  D.areas.forEach(a => { if (a.p) a.e = ground(...a.p) });
  Object.values(C.stations).forEach(s => { s.e = ground(...s.p) });

  /* ---- streets ---- */
  // near: 0 on the hexagon map, 1 among the streets. The ground flattens on the way so that streets, line and pins agree.
  const near = () => Math.max(0, Math.min(1, (cam.z - 11) / 7));
  const close = C.closeups.map(c => ({ ...c, state: 0 }));
  const inBox = (c, x, y, pad = 0) => x > c.box[0] - pad && x < c.box[0] + c.box[2] + pad && y > c.box[1] - pad && y < c.box[1] + c.box[3] + pad;
  const seen = c => { const w = W / 2 / cam.z, h = Ht / 2 / cam.z / TILT; return cam.x + w > c.box[0] && cam.x - w < c.box[0] + c.box[2] && cam.y + h > c.box[1] && cam.y - h < c.box[1] + c.box[3] };
  function fetchStreets(c) {
    if (c.state) return; c.state = 1;
    load('streets-' + c.id).then(d => { c.paths = d.layers.map(l => [l[0], new Path2D(l[1])]); c.names = d.names.map(n => ({ x: n[0] / 100, y: n[1] / 100, a: n[2] * Math.PI / 180, l: +n[3][1], t: n[4] })); c.state = 2; sheet.z = 0; dirty = true },
      () => { c.state = 0; api.onSay('The streets did not load. Check your connection and try again.') });
  }
  // Streets are painted once onto a sheet wider than the view, then moved with it. A new sheet is painted when the map rests.
  const sheet = { c: document.createElement('canvas'), t: document.createElement('canvas'), z: 0, x: 0, y: 0, a: 0 };
  const WIDE = { s1: [26, 4], s2: [17, 2.6], s3: [12, 1.9], s4: [8, 1.1], s5: [3.500, .6] };
  function paintSheet() {
    const k = 1.35, w = Math.round(W * k * dpr), h = Math.round(Ht * k * dpr), z = cam.z, ox = cam.x - W * k / 2 / z, oy = cam.y - Ht * k / 2 / z / TILT, m = z * .01 * dpr;
    Object.assign(sheet, { z, x: cam.x, y: cam.y, k });
    for (const s of [sheet.c, sheet.t]) { s.width = w; s.height = h }
    const g = sheet.c.getContext('2d'), t = sheet.t.getContext('2d'), set = fine || big, X = x => (x - ox) * z * dpr, Y = y => (y - oy) * z * TILT * dpr;
    const tiles = (q, f) => { const r = set.r * 1.06, cx = r * Math.cos(Math.PI / 6) * z * dpr, ry = r * TILT * z * dpr; for (const e of set.h) { const x = X(e.x), y = Y(e.y); if (x < -cx || x > w + cx || y < -ry || y > h + ry) continue; q.fillStyle = css(f(e.c)); q.beginPath(); q.moveTo(x, y - ry); q.lineTo(x + cx, y - ry / 2); q.lineTo(x + cx, y + ry / 2); q.lineTo(x, y + ry); q.lineTo(x - cx, y + ry / 2); q.lineTo(x - cx, y - ry / 2); q.fill() } };
    const grid = (q, up = 0) => q.setTransform(m, 0, 0, m * TILT, -ox * z * dpr, -oy * z * TILT * dpr - up * dpr);
    for (const c of close) {
      if (c.state !== 2 || !seen(c)) continue;
      g.setTransform(1, 0, 0, 1, 0, 0); g.save(); g.beginPath(); g.rect(X(c.box[0]), Y(c.box[1]), c.box[2] * z * dpr, c.box[3] * z * TILT * dpr); g.clip();
      g.fillStyle = '#153d2a'; g.fillRect(0, 0, w, h); tiles(g, e => mix([21, 58, 40], e, .13)); g.lineJoin = g.lineCap = 'round';
      const P = Object.fromEntries(c.paths);
      grid(g); if (P.park) { g.fillStyle = '#2f7a48'; g.fill(P.park) } if (P.water) { g.fillStyle = '#5db3e6'; g.fill(P.water) }
      for (const s of ['s5', 's4', 's3', 's2', 's1']) if (P[s]) {
        const lw = Math.max(WIDE[s][0], WIDE[s][1] / (z * .01));
        if (s < 's3') { g.strokeStyle = '#0c2b1c'; g.lineWidth = lw + 2.400 / (z * .01); g.stroke(P[s]) }
        g.strokeStyle = s === 's5' ? 'rgba(255,255,255,.3)' : s === 's4' ? 'rgba(255,255,255,.62)' : '#fff'; g.lineWidth = lw; g.stroke(P[s]);
      }
      if (P.building) {
        const up = Math.min(7, z * .09); // one height for all: OpenStreetMap doesn't know most of them
        grid(g); g.fillStyle = '#08201a'; g.fill(P.building); grid(g, up / 2); g.fillStyle = '#0d2c20'; g.fill(P.building);
        t.setTransform(1, 0, 0, 1, 0, 0); t.globalCompositeOperation = 'source-over'; t.clearRect(0, 0, w, h); tiles(t, e => mix(e, [255, 255, 255], .34));
        t.globalCompositeOperation = 'destination-in'; grid(t, up); t.fill(P.building); g.setTransform(1, 0, 0, 1, 0, 0); g.drawImage(sheet.t, 0, 0);
      }
      g.restore();
    }
  }
  const covered = () => { const q = cam.z / sheet.z, sw = W * sheet.k / 2 * q, sh = Ht * sheet.k / 2 * q; return Math.abs((sheet.x - cam.x) * cam.z) + W / 2 <= sw + 1 && Math.abs((sheet.y - cam.y) * cam.z * TILT) + Ht / 2 <= sh + 1 };
  function drawSheet(a) {
    if (!sheet.z) return; const q = cam.z / sheet.z, w = W * sheet.k * q, h = Ht * sheet.k * q;
    ctx.globalAlpha = a; ctx.drawImage(sheet.c, (sheet.x - cam.x) * cam.z + W / 2 - w / 2, (sheet.y - cam.y) * cam.z * TILT + Ht / 2 - h / 2, w, h); ctx.globalAlpha = 1;
  }
  function streetNames() {
    const least = cam.z > 62 ? 3 : cam.z > 34 ? 2 : 1;
    for (let l = 1; l <= least; l++) for (const c of close) if (c.state === 2 && seen(c)) for (const n of c.names) {
      if (n.l !== l) continue; const x = sx(n.x), y = sy(n.y, 0); if (x < 30 || x > W - 30 || y < 12 || y > Ht - 12) continue;
      const a = Math.atan2(Math.sin(n.a) * TILT, Math.cos(n.a)), s = l === 1 ? 13 : 12; ctx.font = '600 ' + s + 'px system-ui, sans-serif';
      const w = ctx.measureText(n.t).width, bw = Math.abs(Math.cos(a)) * w / 2 + 8, bh = Math.abs(Math.sin(a)) * w / 2 + 9, b = [x - bw, y - bh, x + bw, y + bh];
      if (boxes.some(q => b[0] < q[2] && b[2] > q[0] && b[1] < q[3] && b[3] > q[1])) continue; boxes.push(b);
      ctx.save(); ctx.translate(x, y); ctx.rotate(a); ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round'; ctx.lineWidth = 4; ctx.strokeStyle = 'rgba(8,32,21,.92)'; ctx.strokeText(n.t, 0, 0); ctx.fillStyle = '#fff'; ctx.fillText(n.t, 0, 0); ctx.restore();
    }
  }

  let flat = 0; // 1 on the Green Route's page, where the parks need level ground
  const rise = () => 11 * Math.min(1, 2.2 / cam.z) * (1 - near()) * (1 - flat);
  const tower = () => (Ht < 480 ? 26 : 38) / cam.z * (1 - near());
  const sx = x => (x - cam.x) * cam.z + W / 2;
  const sy = (y, h) => ((y - cam.y) * TILT - h) * cam.z + Ht / 2;
  // the site's name, buttons and caption cover the edges of the map: top and bottom, in pixels
  const edge = () => W < 700 ? [52, 88] : [W < 780 ? 112 : 66, 62];
  const fitZ = b => Math.min((W - 48) / (b[2] - b[0]), (Ht - edge()[0] - edge()[1] - 14) / ((b[3] - b[1]) * TILT));
  const down = z => (edge()[1] - edge()[0]) / 2 / z / TILT;

  function fit(b, now, max = 5.5) {
    const g = { x: (b[0] + b[2]) / 2, y: (b[1] + b[3]) / 2, z: Math.min(max, fitZ(b)) }; g.y += down(g.z);
    if (now || still) { cam = g; goal = null } else goal = { from: { ...cam }, to: g, t: 0 };
    dirty = true;
  }
  function bounds(pts, pad = 26) {
    const xs = pts.map(p => p[0]), ys = pts.map(p => p[1]);
    return [Math.min(...xs) - pad, Math.min(...ys) - pad, Math.max(...xs) + pad, Math.max(...ys) + pad];
  }
  function show(v) {
    view = Object.assign({ areas: null, pins: [], route: null }, v); still ? flat = v.trail ? 1 : 0 : 0;
    const c = v.streets && close.find(q => q.id === v.streets);
    if (c) { // open among the streets: the whole close-up if it can be read, else its middle
      fetchStreets(c); wantFine(); const p = v.focus || c.centre, g = { x: p[0], y: p[1], z: Math.max(v.focus ? 44 : W < 700 ? 24 : 27, W / c.box[2], Ht / c.box[3] / TILT) }; g.y += down(g.z);
      const hold = (v, from, size, half) => half * 2 >= size ? from + size / 2 : Math.max(from + half, Math.min(from + size - half, v)); // keep the edge of the drawn streets out of view
      g.x = hold(g.x, c.box[0], c.box[2], W / 2 / g.z); g.y = hold(g.y, c.box[1], c.box[3], Ht / 2 / g.z / TILT);
      if (still) { cam = g; goal = null } else goal = { from: { ...cam }, to: g, t: 0, ms: 1500 }; dirty = true; return;
    }
    const pts = [...(v.fitPts || [])];
    if (pts.length) fit(bounds(pts, v.pad || 30)); else if (v.fit !== false) fit(CITY);
    dirty = true;
  }
  const wide = () => cam.z < fitZ(CITY) * 1.55;
  function resize() {
    const r = canvas.getBoundingClientRect(); if (!r.width) return;
    const first = !W; dpr = Math.min(2, devicePixelRatio || 1); W = r.width; Ht = r.height;
    canvas.width = W * dpr; canvas.height = Ht * dpr;
    if (first) fit(CITY, true); dirty = true;
  }

  function hexes(set, up) {
    const R = rise(), r = set.r * (0.95 + .06 * near()), cx = r * Math.cos(Math.PI / 6) * cam.z, ry = r * TILT * cam.z, tall = tower();
    for (const h of set.h) {
      const L = lift[h.a]; if ((L > .01) !== up) continue;
      const X = sx(h.x); if (X < -40 || X > W + 40) continue;
      const k = Math.max(0, Math.min(1, intro * 2.1 - h.d / 330)), pop = k < 1 ? 1 - (1 - k) ** 3 : 1; if (!pop) continue;
      const top = (h.e * R) * pop + L * tall, Y = sy(h.y, top), base = sy(h.y, -1.2); if (Y > Ht + 60 || base < -60) continue;
      let c = mix(DIM, h.c, .13 + .87 * glow[h.a] * pop);
      if (h.a === hover) c = mix(c, [255, 255, 255], .28);
      const b2 = base + ry, w = css(mix(c, [6, 26, 17], .52)), w2 = css(mix(c, [6, 26, 17], .34));
      ctx.fillStyle = w; ctx.beginPath(); ctx.moveTo(X - cx, Y + ry / 2); ctx.lineTo(X, Y + ry); ctx.lineTo(X, b2); ctx.lineTo(X - cx, b2 - ry / 2); ctx.fill();
      ctx.fillStyle = w2; ctx.beginPath(); ctx.moveTo(X + cx, Y + ry / 2); ctx.lineTo(X, Y + ry); ctx.lineTo(X, b2); ctx.lineTo(X + cx, b2 - ry / 2); ctx.fill();
      ctx.fillStyle = css(c); ctx.beginPath(); ctx.moveTo(X, Y - ry); ctx.lineTo(X + cx, Y - ry / 2); ctx.lineTo(X + cx, Y + ry / 2); ctx.lineTo(X, Y + ry); ctx.lineTo(X - cx, Y + ry / 2); ctx.lineTo(X - cx, Y - ry / 2); ctx.fill();
    }
  }
  function path(lines, color, w, casing) {
    const R = rise(); ctx.lineJoin = ctx.lineCap = 'round'; ctx.beginPath();
    for (const l of lines) l.forEach((p, i) => ctx[i ? 'lineTo' : 'moveTo'](sx(p[0]), sy(p[1], p[2] * R)));
    if (casing) { ctx.strokeStyle = casing; ctx.lineWidth = w + 2.500; ctx.stroke() }
    ctx.strokeStyle = color; ctx.lineWidth = w; ctx.stroke();
  }
  const top = (p, e, a) => sy(p[1], e * rise() + (a >= 0 ? lift[a] * tower() : 0));
  const areaAt = {}; D.areas.forEach((a, i) => { areaAt[a.id] = i });
  const stand = p => p.on ?? areaAt[p.a] ?? -1;

  const foot = i => Math.max(...big.h.filter(h => h.a === i).map(h => h.y)) + 6;
  let hits = [], boxes = [];
  function label(t, x, y, o = {}) {
    const s = o.size || 13; ctx.font = `${o.w || 600} ${s}px ${o.font || 'system-ui, sans-serif'}`;
    const w = ctx.measureText(t).width, al = o.align || 'center', x0 = al === 'center' ? x - w / 2 : al === 'right' ? x - w : x, b = [x0 - 5, y - s / 2 - 3, x0 + w + 5, y + s / 2 + 3];
    if (!o.force && (b[0] < 2 || b[2] > W - 2 || boxes.some(q => b[0] < q[2] && b[2] > q[0] && b[1] < q[3] && b[3] > q[1]))) return false;
    boxes.push(b); ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.lineJoin = 'round';
    ctx.lineWidth = o.halo || 4; ctx.strokeStyle = 'rgba(8,32,21,.86)'; ctx.strokeText(t, x0, y); ctx.fillStyle = o.color || '#fff'; ctx.fillText(t, x0, y); return true;
  }

  function draw() {
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, Ht); hits = []; boxes = W < 700 ? [[0, 0, 250, 58], [0, Ht - 84, W, Ht]] : [[W - 70, 0, W, 120], [0, 0, W, W < 780 ? 116 : 64]];
    const s = near(), G = layers.gautrain, T = layers.trail, set = pick2(cam.z), on = Math.max(0, Math.min(1, intro * 2 - 1));
    hexes(set, false);
    if (flat > .02) { ctx.save(); ctx.transform(cam.z, 0, 0, cam.z * TILT, sx(0), sy(0, 0)); ctx.globalAlpha = flat * .8; ctx.fillStyle = '#7ad36a'; ctx.fill(parks); ctx.restore() }
    ctx.globalAlpha = on;
    if (cam.z > 2.2) path(main, 'rgba(255,255,255,.55)', 1.2);
    path(fast, 'rgba(255,255,255,.8)', cam.z > 2.2 ? 2.4 : 1.4, 'rgba(8,32,21,.6)');
    path(ring, '#fff', cam.z > 2.2 ? 4.5 : 3, 'rgba(8,32,21,.8)');
    if (s) drawSheet(Math.min(s * 1.6, 1) * sheet.a);
    ctx.globalAlpha = on;
    if (T) path(trail, '#b4ff6a', s ? 5 : 3.5, 'rgba(8,32,21,.9)');
    if (G) { if (s > .4) ctx.setLineDash([14, 10]); path(gau, '#ffc21a', s > .4 ? 4 : 5, s > .4 ? 0 : 'rgba(8,32,21,.95)'); ctx.setLineDash([]) }
    ctx.globalAlpha = 1;
    hexes(set, true);
    ctx.globalAlpha = on;
    if (view.route && view.route.length > 1) {
      ctx.setLineDash([2, 9]); ctx.lineCap = 'round'; ctx.lineWidth = 5; ctx.strokeStyle = '#fff'; ctx.beginPath();
      view.route.forEach((p, i) => { const x = sx(p.p[0]), y = top(p.p, p.e || 0, stand(p)); if (!i) ctx.moveTo(x, y); else { const q = view.route[i - 1], x0 = sx(q.p[0]), y0 = top(q.p, q.e || 0, stand(q)); ctx.quadraticCurveTo((x + x0) / 2, Math.min(y, y0) - Math.min(70, Math.hypot(x - x0, y - y0) * .22), x, y) } });
      ctx.stroke(); ctx.setLineDash([]);
    }
    if (G) for (const [k, s] of Object.entries(C.stations)) {
      const x = sx(s.p[0]), y = sy(s.p[1], s.e * rise()); if (x < 0 || x > W || y < 0) continue;
      ctx.beginPath(); ctx.arc(x, y, 6, 0, 7); ctx.fillStyle = '#fff'; ctx.fill(); ctx.lineWidth = 3; ctx.strokeStyle = '#0c2b1c'; ctx.stroke();
      boxes.push([x - 7, y - 7, x + 7, y + 7]);
      if (k !== 'rho') label(near() > .5 && !s.n.includes('Station') ? s.n + ' station' : s.n, x + (k === 'ort' ? 6 : 14), y + (k === 'ort' ? 20 : 0), { align: k === 'ort' ? 'right' : 'left', size: 14 });
    }
    const pins = view.pins.map(p => ({ p, x: sx(p.p[0]), y: top(p.p, p.e || 0, stand(p)) })).filter(q => q.x > -20 && q.x < W + 20 && q.y > -20 && q.y < Ht + 20);
    for (let i = 1; i < pins.length; i++) if (pins[i].p.num) for (let j = 0; j < i; j++) if (pins[j].p.num && Math.hypot(pins[i].x - pins[j].x, pins[i].y - pins[j].y) < 27) { pins[i].x = pins[j].x + 28; j = -1 }
    pins.sort((a, b) => a.y - b.y);
    for (const q of pins) {
      const n = q.p.num, big = n || q.p.sel, r = big ? 13 : 6.5, y = big ? q.y - 22 : q.y;
      if (big) { ctx.beginPath(); ctx.moveTo(q.x - 7, y + 8); ctx.lineTo(q.x, q.y); ctx.lineTo(q.x + 7, y + 8); ctx.fillStyle = '#ffc21a'; ctx.fill() }
      ctx.beginPath(); ctx.arc(q.x, y, r, 0, 7); ctx.fillStyle = big ? '#ffc21a' : '#fff'; ctx.fill(); ctx.lineWidth = 2.5; ctx.strokeStyle = '#0c2b1c'; ctx.stroke();
      if (n) { ctx.font = '700 14px system-ui, sans-serif'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillStyle = '#0c2b1c'; ctx.fillText(n, q.x, y + .5) }
      hits.push({ x: q.x, y, p: q.p }); boxes.push([q.x - r - 1, y - r - 1, q.x + r + 1, y + r + 1]);
    }
    for (const q of [...pins].sort((a, b) => (b.p.sel ? 2 : b.p.num ? 1 : 0) - (a.p.sel ? 2 : a.p.num ? 1 : 0))) {
      const y = q.p.num || q.p.sel ? q.y - 22 : q.y, o = q.p.num || q.p.sel ? 20 : 15;
      label(q.p.n, q.x + o, y, { align: 'left', size: 13 }) || label(q.p.n, q.x - o, y, { align: 'right', size: 13 });
    }
    if (flat > .5) for (const [x, y, n, side] of C.parkNames) label(n, sx(x) + (side === 'end' ? -6 : 6), sy(y, 0), { align: side === 'end' ? 'right' : 'left', size: 13 });
    if (s > .5) streetNames();
    if (wide() && !G) for (const [n, l] of Object.entries(C.ring)) {
      const s = l[0], p = s[Math.floor(s.length / 2)], x = sx(p[0]), y = sy(p[1], 3); ctx.font = '700 11px system-ui, sans-serif'; const w = ctx.measureText(n).width + 10;
      if (boxes.some(b => x - w / 2 < b[2] && x + w / 2 > b[0] && y - 9 < b[3] && y + 9 > b[1])) continue;
      ctx.fillStyle = '#fff'; ctx.beginPath(); ctx.roundRect(x - w / 2, y - 9, w, 18, 4); ctx.fill(); ctx.fillStyle = '#0c2b1c'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle'; ctx.fillText(n, x, y + .5); boxes.push([x - w / 2, y - 9, x + w / 2, y + 9]);
    }
    const display = '"Cal Sans", system-ui, sans-serif';
    D.areas.forEach((a, i) => { if (a.p && lift[i] > .4 && view.areas && view.name !== null) { const one = view.areas.length === 1, x = sx(a.p[0]), y = one ? sy(foot(i), 0) + 26 : top(a.p, a.e, i); if (x > 0 && x < W && y > 0 && y < Ht) label(view.name || a.n, x, y, { size: one ? 22 : 14, w: 400, font: display, force: one && !G }) } });
    if (wide() && !view.areas && !G && !view.route && flat < .5) for (const [n, x, y] of [['Far North', 344, 140], ['Sandton', 338, 268], ['North West', 246, 262], ['Soweto', 172, 432], ['Town', 322, 384], ['South', 300, 478], ['Airport', 500, 300]]) label(n, sx(x), sy(y, 8), { size: W < 500 ? 15 : 19, w: 400, font: display });
    if (!wide() && flat < .5 && (!view.areas || view.areas.length < 3 || cam.z > 3.2)) { D.areas.forEach(a => { if (a.p && a.m) place(a) }); if (cam.z > 4 && !view.route) D.areas.forEach(a => { if (a.p && !a.m) place(a) }) }
    function place(a) { if (lift[areaAt[a.id]] > .4 && view.areas && (view.areas.length > 1 || view.name !== undefined || !view.gautrain)) return; const x = sx(a.p[0]), y = sy(a.p[1], a.e * rise()); if (x > 0 && x < W && y > 0 && y < Ht) label(a.n, x, y, { size: s > .5 ? 17 : 12, w: s > .5 ? 400 : 500, font: s > .5 ? display : '', color: s > .5 ? '#ffe9a8' : 'rgba(255,255,255,.86)', halo: s > .5 ? 5 : 3 }) }
    ctx.globalAlpha = 1;
  }

  let was = {}, rest = 0;
  function tick(t) {
    const dt = Math.min(50, t - last); last = t;
    if (intro < 1) { intro = Math.min(1, intro + dt / 1500); dirty = true }
    if (goal) { goal.t = Math.min(1, goal.t + dt / (goal.ms || 750)); const e = goal.t < .5 ? 4 * goal.t ** 3 : 1 - (2 - 2 * goal.t) ** 3 / 2; for (const k of ['x', 'y']) cam[k] = goal.from[k] + (goal.to[k] - goal.from[k]) * e; cam.z = goal.from.z * (goal.to.z / goal.from.z) ** e; if (goal.t === 1) goal = null; dirty = true }
    const s = near(), fl = view.trail ? 1 : 0;
    if (flat !== fl) { flat += (fl - flat) * (still ? 1 : 1 - Math.exp(-dt / 160)); if (Math.abs(flat - fl) < .01) flat = fl; dirty = true }
    if (cam.x !== was.x || cam.y !== was.y || cam.z !== was.z) { was = { ...cam }; rest = 0 } else rest += dt;
    if (cam.z > 8 && !goal) for (const c of close) if (seen(c)) fetchStreets(c);
    if (s > 0 && !goal && close.some(c => c.state === 2 && seen(c)) && (rest > 110 || !sheet.z) && (sheet.z !== cam.z || !covered())) { const fresh = !sheet.z; paintSheet(); if (fresh) sheet.a = still ? 1 : 0; dirty = true }
    if (s > 0 && sheet.z && sheet.a < 1) { sheet.a = Math.min(1, sheet.a + dt / 350); dirty = true }
    if (!s && sheet.z) { sheet.z = 0; sheet.a = 0 }
    const set = view.areas, k = still ? 1 : 1 - Math.exp(-dt / 130);
    for (let i = 0; i < lift.length; i++) {
      const up = set ? +set.includes(D.areas[i].id) : 0, g = set || view.gautrain || view.route || view.trail || s > .1 ? up : 1;
      if (Math.abs(lift[i] - up) > .004) { lift[i] += (up - lift[i]) * k; dirty = true } else lift[i] = up;
      if (Math.abs(glow[i] - g) > .004) { glow[i] += (g - glow[i]) * k; dirty = true } else glow[i] = g;
    }
    if (dirty && W) { dirty = false; draw() }
    requestAnimationFrame(tick);
  }

  function pick(x, y) {
    let best = null, d = 24; for (const h of hits) { const q = Math.hypot(h.x - x, h.y - y); if (q < d) { d = q; best = h.p } }
    if (best) return { place: best };
    const set = pick2(cam.z), R = rise(), tall = tower();
    for (let i = set.h.length - 1; i >= 0; i--) { const h = set.h[i], X = sx(h.x), Y = sy(h.y, h.e * R + lift[h.a] * tall); if (Math.hypot(X - x, (Y - y) / TILT) < set.r * cam.z) return { area: h.a } }
    return null;
  }
  function zoom(f, x = W / 2, y = Ht / 2) {
    goal = null; const wx0 = cam.x + (x - W / 2) / cam.z, wy0 = cam.y + (y - Ht / 2) / cam.z / TILT, z = Math.max(fitZ(CITY) * .7, Math.min(close.some(c => inBox(c, wx0, wy0, 2)) ? 110 : 14, cam.z * f)), wx = (x - W / 2) / cam.z, wy = (y - Ht / 2) / cam.z / TILT;
    cam.x += wx - wx * cam.z / z; cam.y += wy - wy * cam.z / z; cam.z = z; dirty = true;
  }
  const clamp = () => { cam.x = Math.max(-80, Math.min(560, cam.x)); cam.y = Math.max(-40, Math.min(600, cam.y)) };
  const P = new Map(); let moved = 0, gap = 0, multi = false;
  const at = e => { const r = canvas.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top] };
  canvas.addEventListener('pointerdown', e => { canvas.setPointerCapture(e.pointerId); P.set(e.pointerId, at(e)); if (P.size === 1) { moved = 0; multi = false } else { multi = true; gap = 0 } });
  canvas.addEventListener('pointermove', e => {
    const q = at(e), o = P.get(e.pointerId);
    if (!o) { const h = pick(...q), n = h && h.area !== undefined ? h.area : -1; canvas.style.cursor = h ? 'pointer' : 'grab'; if (n !== hover) { hover = n; dirty = true } return }
    P.set(e.pointerId, q);
    if (P.size === 2) { const [a, b] = [...P.values()], g = Math.hypot(a[0] - b[0], a[1] - b[1]); if (gap) zoom(g / gap, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2); gap = g; return }
    moved += Math.hypot(q[0] - o[0], q[1] - o[1]); if (moved > 6) { goal = null; cam.x -= (q[0] - o[0]) / cam.z; cam.y -= (q[1] - o[1]) / cam.z / TILT; clamp(); dirty = true }
  });
  canvas.addEventListener('pointerup', e => { const had = P.delete(e.pointerId); if (had && moved <= 6 && !multi) { const h = pick(...at(e)); if (h && h.place) api.onPlace(h.place); else if (h && near() < .5) api.onArea(D.areas[h.area]); else if (h) api.onSay('This is ' + D.areas[h.area].n + '.') } });
  canvas.addEventListener('pointercancel', e => P.delete(e.pointerId));
  canvas.addEventListener('pointerleave', () => { if (hover >= 0) { hover = -1; dirty = true } });
  canvas.addEventListener('wheel', e => { e.preventDefault(); zoom(Math.exp(-e.deltaY * .0016), ...at(e)) }, { passive: false });
  canvas.addEventListener('keydown', e => { const s = 50 / cam.z, k = { ArrowLeft: [-s, 0], ArrowRight: [s, 0], ArrowUp: [0, -s], ArrowDown: [0, s] }[e.key]; if (k) { goal = null; cam.x += k[0]; cam.y += k[1]; clamp(); dirty = true; e.preventDefault() } else if (e.key === '+' || e.key === '=') zoom(1.35); else if (e.key === '-') zoom(1 / 1.35) });
  const sizer = new ResizeObserver(resize); sizer.observe(canvas); resize();
  document.fonts && document.fonts.ready.then(() => { dirty = true });
  requestAnimationFrame(t => { last = t; tick(t) });
  const api = { show, zoom, reset: () => fit(CITY), layer(k, on) { layers[k] = on; dirty = true }, onArea() { }, onPlace() { }, onSay() { }, state: () => ({ z: cam.z, near: near(), sheet: sheet.z, rest, streets: close.filter(c => c.state === 2).map(c => c.id) }), where: p => [sx(p.p[0]), top(p.p, p.e || 0, stand(p))] };
  return api;
}
