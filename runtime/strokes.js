// Tapered strokes along a path: blade cuts, slash trails, zigzag lightning, brush strokes, water ribbons.
// Points are [x, y] in effect-local pixels. Corners stay sharp (mitred), so a ">" path reads as ">", not a curve.
// Uses only Painter.shade, so it renders the same in every pixelfx renderer.

const val = (v, ...args) => (typeof v === "function" ? v(...args) : v);

function clean(pts) {
  const out = [];
  for (const q of pts || []) {
    if (!q || !Number.isFinite(q[0]) || !Number.isFinite(q[1])) continue;
    const last = out[out.length - 1];
    if (!last || Math.hypot(q[0] - last[0], q[1] - last[1]) > 1e-6) out.push([q[0], q[1]]);
  }
  return out;
}

function lengths(pts) {
  const L = [0];
  for (let i = 1; i < pts.length; i++) L.push(L[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
  return L;
}

/** Smooth curve through control points (Catmull-Rom), `steps` points per span. Use plain points for sharp corners. */
export function curve(pts, steps = 8) {
  const P = clean(pts);
  if (P.length < 3) return P;
  const out = [];
  for (let i = 0; i < P.length - 1; i++) {
    const p0 = P[Math.max(0, i - 1)], p1 = P[i], p2 = P[i + 1], p3 = P[Math.min(P.length - 1, i + 2)];
    for (let s = 0; s < steps; s++) {
      const t = s / steps, t2 = t * t, t3 = t2 * t;
      const f = (a, b, c, d) => 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t2 + (3 * b - a - 3 * c + d) * t3);
      out.push([f(p0[0], p1[0], p2[0], p3[0]), f(p0[1], p1[1], p2[1], p3[1])]);
    }
  }
  out.push(P[P.length - 1]);
  return out;
}

/** Points along a circular arc around (cx, cy) from angle a0 to a1 (radians; y grows downward). */
export function arcPath(cx, cy, r, a0, a1, n = 24) {
  const out = [];
  for (let i = 0; i <= n; i++) { const a = a0 + ((a1 - a0) * i) / n; out.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r]); }
  return out;
}

/** The part of a path between fractions t0 and t1 of its length: a cut drawing itself in, a trail following it. */
export function sub(pts, t0, t1) {
  const P = clean(pts);
  if (P.length < 2) return P;
  const L = lengths(P), T = L[L.length - 1];
  const a = Math.max(0, Math.min(1, t0)) * T, b = Math.max(0, Math.min(1, t1)) * T;
  if (b - a <= 1e-6) return [];
  const at = (d) => {
    let i = 1;
    while (i < P.length - 1 && L[i] < d) i++;
    const s = (d - L[i - 1]) / (L[i] - L[i - 1] || 1);
    return [P[i - 1][0] + (P[i][0] - P[i - 1][0]) * s, P[i - 1][1] + (P[i][1] - P[i - 1][1]) * s];
  };
  const out = [at(a)];
  for (let i = 1; i < P.length - 1; i++) if (L[i] > a && L[i] < b) out.push(P[i]);
  out.push(at(b));
  return out;
}

/** Width profile for stroke(): w in the middle, growing over the first `head` and thinning over the last `tail` of the length. */
export function taper(w, head = 0.2, tail = 0.5, min = 0) {
  return (u) => {
    const k = Math.min(head > 0 ? u / head : 1, tail > 0 ? (1 - u) / tail : 1, 1);
    return min + (w - min) * Math.max(0, k);
  };
}

/**
 * Fill a stroke along pts. w is a width in pixels or a function of u (0 at the first point, 1 at the last), e.g.
 * taper(10). c and a may be functions of (u, v: 0 on the center line, 1 at the edge). Draw an outline by stroking
 * the same path wider in a dark color first, and a bright core by stroking it again narrower.
 */
export function stroke(p, pts, w, c, a = 1) {
  if (!p || typeof p.shade !== "function") {
    throw new TypeError("stroke(p, pts, w, c, a) expects Painter p (or vp) as its first argument, followed by pts.");
  }
  const P = clean(pts);
  if (P.length < 2) return;
  const L = lengths(P), T = L[L.length - 1];
  if (T <= 0) return;
  const half = (u) => Math.max(0, val(w, u)) / 2;
  let maxH = 0;
  for (let i = 0; i <= 32; i++) maxH = Math.max(maxH, half(i / 32));
  if (maxH <= 0) return;
  const segs = [];
  for (let i = 1; i < P.length; i++) {
    const [ax, ay] = P[i - 1], [bx, by] = P[i], dx = bx - ax, dy = by - ay;
    segs.push({ ax, ay, dx, dy, l2: dx * dx + dy * dy, u0: L[i - 1] / T, u1: L[i] / T,
      x0: Math.min(ax, bx) - maxH, x1: Math.max(ax, bx) + maxH, y0: Math.min(ay, by) - maxH, y1: Math.max(ay, by) + maxH });
  }
  // Mitred outer corners: the convex quad joint, side of segment 1, miter tip, side of segment 2.
  const tips = [];
  for (let i = 1; i < P.length - 1; i++) {
    const s1 = segs[i - 1], s2 = segs[i], l1 = Math.sqrt(s1.l2), l2 = Math.sqrt(s2.l2);
    const d1 = [s1.dx / l1, s1.dy / l1], d2 = [s2.dx / l2, s2.dy / l2];
    const cross = d1[0] * d2[1] - d1[1] * d2[0];
    if (Math.abs(cross) < 0.05) continue;
    const side = cross > 0 ? -1 : 1, n1 = [-d1[1] * side, d1[0] * side], n2 = [-d2[1] * side, d2[0] * side];
    const mx = n1[0] + n2[0], my = n1[1] + n2[1], ml = Math.hypot(mx, my);
    if (ml < 1e-3) continue;
    const u = L[i] / T, h = half(u);
    if (h <= 0) continue;
    const cosHalf = ml / 2, reach = Math.min(h / cosHalf, h * 6);
    const [jx, jy] = P[i];
    tips.push({ jx, jy, h, u, reach, q: [[jx, jy], [jx + n1[0] * h, jy + n1[1] * h], [jx + (mx / ml) * reach, jy + (my / ml) * reach], [jx + n2[0] * h, jy + n2[1] * h]] });
  }
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const s of segs) { x0 = Math.min(x0, s.x0); y0 = Math.min(y0, s.y0); x1 = Math.max(x1, s.x1); y1 = Math.max(y1, s.y1); }
  for (const t of tips) for (const [qx, qy] of t.q) { x0 = Math.min(x0, qx); y0 = Math.min(y0, qy); x1 = Math.max(x1, qx); y1 = Math.max(y1, qy); }
  const inQuad = (q, x, y) => {
    let sign = 0;
    for (let i = 0; i < 4; i++) {
      const [ax, ay] = q[i], [bx, by] = q[(i + 1) % 4], z = (bx - ax) * (y - ay) - (by - ay) * (x - ax);
      if (Math.abs(z) < 1e-9) continue;
      if (!sign) sign = Math.sign(z); else if (Math.sign(z) !== sign) return false;
    }
    return true;
  };
  p.shade(x0, y0, x1, y1, (x, y, o) => {
    let best = Infinity, bu = 0;
    for (const s of segs) {
      if (x < s.x0 || x > s.x1 || y < s.y0 || y > s.y1) continue;
      const t = Math.max(0, Math.min(1, ((x - s.ax) * s.dx + (y - s.ay) * s.dy) / s.l2));
      const px = s.ax + s.dx * t - x, py = s.ay + s.dy * t - y, d2 = px * px + py * py;
      if (d2 < best) { best = d2; bu = s.u0 + (s.u1 - s.u0) * t; }
    }
    let u = bu, v;
    const h = half(bu), d = Math.sqrt(best);
    if (h > 0 && d <= h) v = d / h;
    else {
      const tip = tips.find((t) => inQuad(t.q, x, y));
      if (!tip) return;
      u = tip.u; v = Math.min(1, Math.hypot(x - tip.jx, y - tip.jy) / tip.h);
    }
    o.c = val(c, u, v);
    o.a = val(a, u, v);
  });
}
