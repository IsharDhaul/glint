/* The sky. One canvas the size of the window, kept over the visible part of the page.
   Back to front: nebula clouds, three depths of stars, shooting stars, dust, constellations.
   Dust is the pointer: it streams to whichever exhibit you are reading, and a constellation
   draws itself round that exhibit. Scroll, the pointer and time all move it.
   Reduced motion gets one settled frame; no script at all leaves the CSS star field. */
componentDidMount() { this.skyTries = 0; this.skyBoot = () => this.startSky(); requestAnimationFrame(this.skyBoot); }
componentWillUnmount() { this.skyDead = true; if (this.skyRaf) cancelAnimationFrame(this.skyRaf); if (this.skyOff) this.skyOff(); }
startSky() {
  if (this.skyDead) return;
  const host = document.querySelector('[data-sky]');
  const cv = host && host.querySelector('canvas[data-sky-canvas]');
  if (!cv) { if (++this.skyTries < 120) requestAnimationFrame(this.skyBoot); return; }
  const ctx = cv.getContext('2d');
  if (!ctx) return;
  const still = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const TAU = 6.2832;
  let seed = 20261208;
  const rnd = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  const gauss = () => (rnd() + rnd() + rnd() + rnd() - 2) / 2;
  const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
  const ease = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 3);
  const hash = (x, y, s) => { let n = (Math.imul(x, 374761393) + Math.imul(y, 668265263) + Math.imul(s, 982451653)) | 0; n = Math.imul(n ^ (n >>> 13), 1274126177); return ((n ^ (n >>> 16)) >>> 0) / 4294967296; };
  const vnoise = (x, y, s) => {
    const xi = Math.floor(x), yi = Math.floor(y), xf = x - xi, yf = y - yi, u = xf * xf * (3 - 2 * xf), v = yf * yf * (3 - 2 * yf);
    const a = hash(xi, yi, s), b = hash(xi + 1, yi, s), c = hash(xi, yi + 1, s), d = hash(xi + 1, yi + 1, s);
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v;
  };
  const fbm = (x, y, s) => { let f = 0, amp = 0.5; for (let o = 0; o < 4; o++) { f += amp * vnoise(x, y, s + o * 17); x *= 2.03; y *= 2.03; amp *= 0.5; } return f / 0.9375; };

  /* A bright star: soft glow, hard core, four diffraction spikes. */
  const makeStar = (rgb) => {
    const n = 128, c = document.createElement('canvas'); c.width = c.height = n; const g = c.getContext('2d'), h = n / 2;
    let gr = g.createRadialGradient(h, h, 0, h, h, h); gr.addColorStop(0, 'rgba(255,255,255,1)'); gr.addColorStop(0.035, 'rgba(' + rgb + ',.95)'); gr.addColorStop(0.09, 'rgba(' + rgb + ',.2)'); gr.addColorStop(0.3, 'rgba(' + rgb + ',.03)'); gr.addColorStop(1, 'rgba(' + rgb + ',0)');
    g.fillStyle = gr; g.fillRect(0, 0, n, n);
    for (let a = 0; a < 2; a++) {
      gr = a ? g.createLinearGradient(h, 0, h, n) : g.createLinearGradient(0, h, n, h);
      gr.addColorStop(0, 'rgba(' + rgb + ',0)'); gr.addColorStop(0.5, 'rgba(' + rgb + ',.9)'); gr.addColorStop(1, 'rgba(' + rgb + ',0)');
      g.fillStyle = gr; if (a) g.fillRect(h - 0.5, 0, 1, n); else g.fillRect(0, h - 0.5, n, 1);
    }
    return c;
  };
  const TINT = ['244,241,255', '214,206,255', '196,181,253', '167,139,250', '240,171,252', '191,219,254'];
  const sprites = [makeStar(TINT[0]), makeStar(TINT[2]), makeStar(TINT[4]), makeStar(TINT[5])];

  let W = 0, H = 0, pageH = 0, scale = 1, dpr = 1, stars = [], bright = [], dust = [], nebs = [], nebEls = [], shots = [], trail = [];
  let lastTop = 0, flow = 0, t0 = performance.now(), nextShot = 9, active = null, activeAt = 0, prev = null, prevAt = -9, comet = null, tour = 0, tourAt = 0;
  const ptr = { x: -9999, y: -9999, cx: -9999, cy: -9999, on: false }; let lx = 0, ly = 0;
  const onMove = (e) => { ptr.cx = e.clientX; ptr.cy = e.clientY; ptr.on = true; };
  const onLeave = () => { ptr.on = false; ptr.x = ptr.y = -9999; };
  window.addEventListener('pointermove', onMove, { passive: true }); document.addEventListener('pointerleave', onLeave);
  this.skyOff = () => { window.removeEventListener('pointermove', onMove); document.removeEventListener('pointerleave', onLeave); };

  const build = () => {
    const r = host.getBoundingClientRect();
    W = Math.max(1, host.offsetWidth); pageH = Math.max(1, host.offsetHeight); scale = clamp(r.width / W, 0.05, 8);
    H = Math.min(pageH, Math.max(320, (window.innerHeight || pageH) / scale));
    dpr = clamp(Math.min(2, window.devicePixelRatio || 1) * Math.min(1, scale * 1.25), 0.3, 2);
    if (W * H * dpr * dpr > 4.6e6) dpr = Math.sqrt(4.6e6 / (W * H));
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); cv.style.width = W + 'px'; cv.style.height = H + 'px';
    seed = 20261208; nebs = []; stars = []; bright = []; dust = [];
    nebEls = host.querySelectorAll('[data-neb]');
    for (let i = 0; i < nebEls.length; i++) { const e = nebEls[i]; nebs.push({ x: e.offsetLeft + e.offsetWidth / 2, y: e.offsetTop + e.offsetHeight / 2, size: Math.min(e.offsetWidth, e.offsetHeight) }); }
    if (!nebs.length) nebs.push({ x: W / 2, y: 400, size: 900 });
    const nStars = Math.min(5200, Math.round(W * pageH / 1900));
    for (let i = 0; i < nStars; i++) {
      let x, y;
      if (rnd() < 0.3) { const nb = nebs[(rnd() * nebs.length) | 0]; x = nb.x + gauss() * nb.size * 0.42; y = nb.y + gauss() * nb.size * 0.42; }
      else { x = rnd() * W; y = (rnd() * 1.5 - 0.25) * pageH; }
      const m = Math.pow(rnd(), 4.2), layer = rnd();
      const s = { x: x, y: y, r: 0.6 + m * 1.9, a: 0.45 + m * 0.55, d: layer < 0.5 ? 0.72 + rnd() * 0.08 : layer < 0.85 ? 0.84 + rnd() * 0.08 : 0.96 + rnd() * 0.04, p: rnd() * TAU, s: 0.5 + rnd() * 2.2, c: TINT[(rnd() * 6) | 0], sp: (rnd() * 4) | 0 };
      if (m > 0.62) bright.push(s); else stars.push(s);
    }
    const nDust = Math.min(1100, Math.round(W * H / 1500));
    for (let i = 0; i < nDust; i++) {
      const x = rnd() * W, y = rnd() * H;
      dust.push({ x: x, y: y, vx: 0, vy: 0, u: rnd(), k: rnd(), m: 3 + Math.pow(rnd(), 1.7) * 40, r: 0.7 + rnd() * 1.3, a: 0.2 + rnd() * 0.45, c: TINT[1 + ((rnd() * 5) | 0)], w: rnd() * TAU, sw: rnd() > 0.5 ? 1 : -1, par: 0.45 + rnd() * 0.5, st: 0.012 + rnd() * 0.02, g: 0 });
    }
  };
  const edge = (b, u, m) => {
    const w = b.w + 2 * m, h = b.h + 2 * m, per = 2 * (w + h); let d = ((u % 1) + 1) % 1 * per; const x0 = b.x - m, y0 = b.y - m;
    if (d < w) return [x0 + d, y0]; d -= w; if (d < h) return [x0 + w, y0 + d]; d -= h; if (d < w) return [x0 + w - d, y0 + h]; d -= w; return [x0, y0 + h - d];
  };
  const nodesOf = (b) => {
    const h = (j) => hash(j, b.id, 5), c = (j) => 8 + 16 * h(j), m = (j) => 12 + 26 * h(j), f = (j) => 0.22 + 0.56 * h(j + 20);
    return [[b.x - c(0), b.y - c(1)], [b.x + b.w * f(0), b.y - m(2)], [b.x + b.w + c(3), b.y - c(4)], [b.x + b.w + m(5), b.y + b.h * f(1)],
      [b.x + b.w + c(6), b.y + b.h + c(7)], [b.x + b.w * f(2), b.y + b.h + m(8)], [b.x - c(9), b.y + b.h + c(10)], [b.x - m(11), b.y + b.h * f(3)]];
  };
  const drawCon = (b, born, fade, t) => {
    if (!b || fade <= 0.01) return;
    const n = nodesOf(b), P = ease((t - born) / 3.2) * (n.length + 1), order = [0, 1, 2, 3, 4, 5, 6, 7, 0];
    ctx.lineWidth = 1; ctx.strokeStyle = 'rgba(196,181,253,' + (0.3 * fade).toFixed(3) + ')'; ctx.beginPath();
    for (let j = 0; j < order.length - 1; j++) {
      const p = clamp(P - j, 0, 1); if (p <= 0) break; const a = n[order[j]], z = n[order[j + 1]];
      ctx.moveTo(a[0], a[1]); ctx.lineTo(a[0] + (z[0] - a[0]) * p, a[1] + (z[1] - a[1]) * p);
    }
    ctx.stroke();
    for (let j = 0; j < n.length; j++) {
      const p = clamp(P - j + 0.3, 0, 1); if (p <= 0) continue;
      const tw = 0.75 + 0.25 * Math.sin(t * 2.2 + j * 1.7), sz = (20 + 16 * hash(j, b.id, 3)) * p * tw;
      ctx.globalAlpha = fade * p; ctx.drawImage(sprites[j % 4], n[j][0] - sz / 2, n[j][1] - sz / 2, sz, sz); ctx.globalAlpha = 1;
    }
  };

  const frame = (now, sim) => {
    if (this.skyDead) return;
    const r = host.getBoundingClientRect();
    if (Math.abs(host.offsetWidth - W) > 2 || Math.abs(host.offsetHeight - pageH) > 2 || Math.abs(r.width / W - scale) > 0.02 * scale) build();
    const top = clamp(-r.top / scale, 0, pageH - H), whole = H >= pageH - 2, t = (now - t0) / 1000;
    cv.style.transform = 'translateY(' + top + 'px)';
    const dv = clamp(top - lastTop, -90, 90) * 0.5; lastTop = top; flow += (dv - flow) * 0.18;
    if (ptr.on) { ptr.x = (ptr.cx - r.left) / scale; ptr.y = (ptr.cy - r.top) / scale - top; }
    lx += ((ptr.on ? (ptr.x - W / 2) / W : 0) - lx) * 0.035; ly += ((ptr.on ? (ptr.y - H / 2) / H : 0) - ly) * 0.035;
    const px = -lx, py = -ly, mid = top + H / 2;
    const intro = 1, fadeIn = still ? 1 : ease(t / 2.4), icx = W / 2, icy = Math.min(H * 0.42, 430);

    /* Exhibits on screen, in page order, and how far each has come in. */
    const els = host.querySelectorAll('[data-star-focus]'), boxes = [], rail = [];
    let best = null, hover = null;
    for (let i = 0; i < els.length; i++) {
      const e = els[i], b = e.getBoundingClientRect(), x = (b.left - r.left) / scale, y = (b.top - r.top) / scale - top, w = b.width / scale, h = b.height / scale;
      rail.push(y + top + h / 2);
      const vis = whole || still ? 1 : Math.max(clamp((H * 0.99 - y) / (H * 0.3), 0, 1), clamp(1 - (pageH - top - H) / 240, 0, 1));
      if (e._in === undefined || Math.abs(e._in - vis) > 0.004) { e._in = vis; e.style.setProperty('--in', vis.toFixed(3)); if (e._rv === undefined) e._rv = e.closest('[data-rv]'); if (e._rv) e._rv.style.setProperty('--in', vis.toFixed(3)); }
      const seen = b.bottom > 0 && b.top < window.innerHeight && b.right > 0 && b.left < window.innerWidth;
      if (!seen || y > H + 40 || y + h < -40) { if (e._mx) { e._mx = 0; e.style.removeProperty('--mx'); } continue; }
      const box = { x: x, y: y, w: w, h: h, id: i, el: e, pull: 1 - Math.abs(y + h / 2 - H * 0.46) / (H * 0.7) };
      boxes.push(box);
      if (ptr.on && ptr.x > x && ptr.x < x + w && ptr.y > y && ptr.y < y + h) { hover = box; e._mx = 1; e.style.setProperty('--mx', (ptr.x - x).toFixed(0) + 'px'); e.style.setProperty('--my', (ptr.y - y).toFixed(0) + 'px'); }
      else if (e._mx) { e._mx = 0; e.style.removeProperty('--mx'); }
      if (!best || box.pull > best.pull) best = box;
    }
    let want = hover || best;
    if (!hover && whole && boxes.length) { if (t - tourAt > 4.4) { tourAt = t; tour++; } want = boxes[tour % boxes.length]; }
    if (want && want.pull < 0.05 && !hover && !whole) want = null;
    if ((want ? want.id : -1) !== (active ? active.id : -1)) {
      if (false) comet = { from: [active.x + active.w / 2, active.y + active.h / 2], to: nodesOf(want)[0], at: t, sw: want.x > active.x ? 1 : -1 };
      prev = active; prevAt = t; active = want; activeAt = t; trail = [];
    } else if (want) active = want;
    if (prev) { for (let i = 0; i < boxes.length; i++) if (boxes[i].id === prev.id) prev = boxes[i]; }
    if (sim) { stepDust(t, dv, whole); return; }

    ctx.setTransform(dpr, 0, 0, dpr, 0, 0); ctx.clearRect(0, 0, W, H);
    /* The photographs behind: each drifts slower than the page, leans away from the pointer, and breathes. */
    for (let i = 0; i < nebEls.length; i++) {
      const e = nebEls[i], d = parseFloat(e.getAttribute('data-neb')) || 0.6, cy = e.offsetTop + e.offsetHeight / 2;
      const off = whole || still ? 0 : (e.hasAttribute('data-neb-top') ? top : mid - cy) * (1 - d);
      const sc = 1 + 0.09 * (1 - intro) + (still ? 0 : 0.012 * Math.sin(t * 0.25 + i * 2.1));
      e.style.transform = 'translate3d(' + (-px * 120 * (1 - d)).toFixed(1) + 'px,' + (off - py * 90 * (1 - d)).toFixed(1) + 'px,0) scale(' + sc.toFixed(4) + ')';
    }
    /* Stars. On load they fly out from the headline and settle. */
    const place = (s) => {
      let x = s.x - px * 240 * (1.02 - s.d), y = H / 2 + (s.y - mid) * s.d - py * 170 * (1.02 - s.d);
      if (intro < 1) { x = icx + (x - icx) * (0.25 + 0.75 * intro); y = icy + (y - icy) * (0.25 + 0.75 * intro); }
      return [x, y];
    };
    for (let i = 0; i < stars.length; i++) {
      const s = stars[i], q = place(s); if (q[1] < -3 || q[1] > H + 3) continue;
      const tw = still ? 1 : 0.82 + 0.18 * Math.sin(t * s.s * 0.35 + s.p);
      ctx.fillStyle = 'rgba(' + s.c + ',' + (s.a * tw * fadeIn).toFixed(3) + ')';
      if (intro < 0.97) { const k = (1 - intro) * 0.5; ctx.fillRect(q[0], q[1], s.r + Math.abs(q[0] - icx) * k * 0.12, s.r + Math.abs(q[1] - icy) * k * 0.12); }
      else { const sz = Math.max(1, Math.round(s.r * dpr * 0.8)) / dpr; ctx.fillRect(Math.round(q[0] * dpr) / dpr, Math.round(q[1] * dpr) / dpr, sz, sz); }
    }
    ctx.globalCompositeOperation = 'lighter';
    for (let i = 0; i < bright.length; i++) {
      const s = bright[i], q = place(s); if (q[1] < -40 || q[1] > H + 40) continue;
      const tw = still ? 1 : (0.78 + 0.22 * Math.sin(t * s.s * 0.3 + s.p)) * fadeIn, sz = (s.r * 17 + 10) * (0.8 + 0.2 * tw);
      ctx.globalAlpha = s.a * tw; ctx.drawImage(sprites[s.sp], q[0] - sz / 2, q[1] - sz / 2, sz, sz);
    }
    ctx.globalAlpha = 1;
    /* Shooting stars. */
    if (!still && t > nextShot) { nextShot = t + 14 + rnd() * 12; const a = 0.35 + rnd() * 0.5, sp = 420 + rnd() * 260, left = rnd() > 0.5; shots.push({ x: left ? rnd() * W * 0.5 : W * 0.5 + rnd() * W * 0.5, y: rnd() * H * 0.45, vx: Math.cos(a) * sp * (left ? 1 : -1), vy: Math.sin(a) * sp, at: t, life: 1.4 + rnd() * 0.6, len: 180 + rnd() * 160 }); }
    for (let i = shots.length - 1; i >= 0; i--) {
      const s = shots[i], k = (t - s.at) / s.life; if (k >= 1) { shots.splice(i, 1); continue; }
      const x = s.x + s.vx * (t - s.at), y = s.y + s.vy * (t - s.at), sp = Math.hypot(s.vx, s.vy), tx = x - s.vx / sp * s.len, ty = y - s.vy / sp * s.len, al = Math.sin(k * Math.PI);
      const g = ctx.createLinearGradient(x, y, tx, ty); g.addColorStop(0, 'rgba(244,241,255,' + (0.95 * al).toFixed(3) + ')'); g.addColorStop(0.3, 'rgba(196,181,253,' + (0.45 * al).toFixed(3) + ')'); g.addColorStop(1, 'rgba(167,139,250,0)');
      ctx.strokeStyle = g; ctx.lineWidth = 1.6; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(tx, ty); ctx.stroke();
      ctx.globalAlpha = al; ctx.drawImage(sprites[0], x - 13, y - 13, 26, 26); ctx.globalAlpha = 1;
    }
    /* Constellations: the one being read draws in; the one just left fades. */
    drawCon(prev, prevAt - 2, 1 - clamp((t - prevAt) / 0.55, 0, 1), t);
    drawCon(active, activeAt + 0.25, clamp((t - activeAt) / 0.4, 0, 1), t);
    if (comet) {
      const k = (t - comet.at) / 0.85;
      if (k >= 1) comet = null; else {
        const e = k * k * (3 - 2 * k), a = comet.from, z = comet.to, mx = (a[0] + z[0]) / 2 + (z[1] - a[1]) * 0.28 * comet.sw, my = (a[1] + z[1]) / 2 - (z[0] - a[0]) * 0.28 * comet.sw;
        const x = (1 - e) * (1 - e) * a[0] + 2 * (1 - e) * e * mx + e * e * z[0], y = (1 - e) * (1 - e) * a[1] + 2 * (1 - e) * e * my + e * e * z[1];
        trail.push([x, y]); if (trail.length > 22) trail.shift();
        for (let i = 1; i < trail.length; i++) { ctx.strokeStyle = 'rgba(240,171,252,' + (0.7 * i / trail.length).toFixed(3) + ')'; ctx.lineWidth = 2.4 * i / trail.length; ctx.beginPath(); ctx.moveTo(trail[i - 1][0], trail[i - 1][1]); ctx.lineTo(trail[i][0], trail[i][1]); ctx.stroke(); }
        ctx.drawImage(sprites[2], x - 22, y - 22, 44, 44);
      }
    }
    stepDust(t, dv, whole, true);
    /* Where you are on the page: one star per exhibit, the current one lit. */
    if (!whole && rail.length > 1) {
      const x = W - 26, y0 = H * 0.5 - rail.length * 11, prog = clamp((mid - rail[0]) / Math.max(1, rail[rail.length - 1] - rail[0]), 0, 1) * (rail.length - 1);
      ctx.strokeStyle = 'rgba(214,206,255,.18)'; ctx.lineWidth = 1; ctx.beginPath(); ctx.moveTo(x, y0); ctx.lineTo(x, y0 + (rail.length - 1) * 22); ctx.stroke();
      ctx.strokeStyle = 'rgba(196,181,253,.8)'; ctx.beginPath(); ctx.moveTo(x, y0); ctx.lineTo(x, y0 + prog * 22); ctx.stroke();
      for (let i = 0; i < rail.length; i++) { const on = Math.abs(prog - i) < 0.5, sz = on ? 26 : i < prog ? 12 : 8; ctx.globalAlpha = on ? 1 : i < prog ? 0.9 : 0.45; ctx.drawImage(sprites[on ? 0 : 1], x - sz / 2, y0 + i * 22 - sz / 2, sz, sz); }
      ctx.globalAlpha = 1;
    }
    ctx.globalCompositeOperation = 'source-over';
    if (!still) this.skyRaf = requestAnimationFrame(frame);
  };

  /* Dust. Most of it streams to the edge of the active exhibit and circles it; the rest drifts on a
     slow current. It trails behind the page when you scroll and curls away from the pointer. */
  const stepDust = (t, dv, whole, draw) => {
    const b = active, gather = b ? 0.34 : 0;
    for (let i = 0; i < dust.length; i++) {
      const p = dust[i];
      if (b && p.k < gather) {
        const e = edge(b, p.u + t * 0.014 * p.sw, p.m), dx = e[0] + Math.sin(t * 0.7 + p.w) * 6 - p.x, dy = e[1] + Math.cos(t * 0.6 + p.w) * 6 - p.y, dist = Math.hypot(dx, dy) + 0.001;
        p.vx += dx * p.st * 0.22; p.vy += dy * p.st * 0.22;
        
        p.vx *= 0.9; p.vy *= 0.9; p.g += (1 - p.g) * 0.05;
      } else {
        const a = vnoise(p.x * 0.004, p.y * 0.004 + t * 0.03, 9) * TAU * 2;
        p.vx += Math.cos(a) * 0.012; p.vy += Math.sin(a) * 0.012; p.vx *= 0.97; p.vy *= 0.97; p.g += (0 - p.g) * 0.05;
      }
      if (ptr.on) { const dx = p.x - ptr.x, dy = p.y - ptr.y, d2 = dx * dx + dy * dy; if (d2 < 102400 && d2 > 1600) { const d = Math.sqrt(d2), f = (1 - d / 320) * 0.05; p.vx -= dx / d * f; p.vy -= dy / d * f; } }
      const sp2 = p.vx * p.vx + p.vy * p.vy; if (sp2 > 36) { const k = 6 / Math.sqrt(sp2); p.vx *= k; p.vy *= k; }
      p.x += p.vx; p.y += p.vy - dv * p.par;
      if (!(b && p.k < gather)) {
        if (p.x < -30 || p.x > W + 30) p.x = ((p.x + 30) % (W + 60) + W + 60) % (W + 60) - 30;
        if (p.y < -30 || p.y > H + 30) p.y = ((p.y + 30) % (H + 60) + H + 60) % (H + 60) - 30;
      }
      if (!draw) continue;
      const vy = p.vy - flow * p.par, sp = Math.abs(p.vx) + Math.abs(vy), al = Math.min(0.95, p.a * (1 + p.g * 0.8));
      if (sp > 99) {
        const k = Math.min(2.4, 30 / sp);
        ctx.strokeStyle = 'rgba(' + p.c + ',' + (al * 0.8).toFixed(3) + ')'; ctx.lineWidth = p.r;
        ctx.beginPath(); ctx.moveTo(p.x - p.vx * k, p.y - vy * k); ctx.lineTo(p.x, p.y); ctx.stroke();
      } else { ctx.fillStyle = 'rgba(' + p.c + ',' + al.toFixed(3) + ')'; ctx.fillRect(p.x, p.y, p.r, p.r); }
    }
  };

  build();
  if (still) { for (let i = 0; i < 260; i++) frame(t0 + 3000 + i * 16, true); frame(t0 + 8000); }
  else this.skyRaf = requestAnimationFrame(frame);
}
