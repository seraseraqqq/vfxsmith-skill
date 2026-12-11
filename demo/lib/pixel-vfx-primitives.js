// Shared high-impact crisp pixel-particle VFX engine for high-speed combo & finisher assets.
// Zero Smooth 2D anti-aliasing, zero Bayer checkerboard fade: every slash, fireball, impact star,
// crack, spark, ember, and rock uses razor-crisp quantized pixel art + content-logic dissolution.

import {
  Rng, Particles, Bits, Lights, P, PF, B,
  fit, hex, mix, scale, rgb, WHITE, TAU,
  clamp, lerp, smooth, ease, rand,
  sparkle, flare, defineParts, partPainter, isDefaultTransform,
} from "../../runtime/index.js";

export {
  Rng, Particles, Bits, Lights, P, PF, B,
  fit, hex, mix, scale, rgb, WHITE, TAU,
  clamp, lerp, smooth, ease, rand,
  sparkle, flare, defineParts, partPainter, isDefaultTransform,
};

export const INK = hex("#181122");
export const SOOT = hex("#0f0b15");
export const SOOT2 = hex("#1b1524");
export const SMOKE_COOL = ["#968f9e", "#766f80", "#585263", "#3d3847", "#26222e"].map(hex);

// High-contrast 8-step pixel-art color ramps (dark ink rim -> saturated body -> incandescent highlight -> white)
export const COMBO_PALETTES = {
  IAI_SOLAR: ["#2a0b12", "#68161a", "#b4271c", "#eb521c", "#ff8d24", "#ffc83d", "#fff29c", "#ffffff"],
  CYCLONE_JADE: ["#092429", "#0e4d50", "#16827c", "#26bd9f", "#5ce8be", "#a4ffdc", "#dcfff0", "#ffffff"],
  PHANTOM_VIOLET: ["#180828", "#3e115e", "#7a1fa0", "#b63be0", "#df6bff", "#f4a8ff", "#fce0ff", "#ffffff"],
  DRAGON_BLAZE: ["#2a0c10", "#6c1816", "#ba3018", "#f06218", "#ff9d22", "#ffd242", "#fff5a8", "#ffffff"],
  TEMPEST_CYAN: ["#0a1c36", "#143d70", "#1d6cb3", "#35a4eb", "#70d4ff", "#b5ecff", "#e6faff", "#ffffff"],
  METEOR_GOLD: ["#2c100c", "#702412", "#bc4214", "#f07218", "#ffa628", "#ffd44c", "#fff4a8", "#ffffff"],
};

export const outCubic = ease.outCubic;
export const outQuart = ease.outQuart;
export const outExpo = ease.outExpo;
export const inCubic = ease.inCubic;
export const inQuad = ease.inQuad;
export const outBack = ease.outBack;

export function hash(n) {
  const s = Math.sin(n * 127.1 + 311.7) * 43758.5453123;
  return s - Math.floor(s);
}

/** Build a 9-step hot-first fire ramp (index 0 = white-hot .. index 8 = dark ember) from an 8-step dark->bright palette. */
export function makeFireRamp(C) {
  return [C[7], C[6], C[5], C[4], C[3], C[2], C[1], mix(C[1], C[0], 0.5), C[0]];
}

/** Stone shade bundle from one hex body color (for pixel grit, rocks, cracks, ground dust). */
export function makeStone(col = "#564c66") {
  const c = hex(col);
  return {
    light: mix(scale(c, 1.38), WHITE, 0.1),
    body: c,
    shade: scale(c, 0.64),
    dark: scale(c, 0.42),
    dust: mix(scale(c, 1.18), rgb(146, 138, 152), 0.34),
  };
}

/**
 * Three-beat trajectory & hit-stop freeze scheduler:
 *   Beat 1 (0 .. tFreeze): wind-up / build-up / multi-hit flurry
 *   Beat 2 (tFreeze .. tBurst): hit-stop freeze lock (holdT frozen at tFreeze)
 *   Beat 3 (tBurst .. duration): finisher detonation & pixel-particle aftermath
 */
export function evalThreeBeat(lt, tFreeze, tBurst, duration, flashDur = 0.095) {
  if (lt < 0 || lt >= duration) {
    return {
      active: false,
      inWindup: false,
      inFreeze: false,
      inBurst: false,
      uWindup: 0,
      uFreeze: 0,
      uBurst: 0,
      burstAge: 0,
      burstFlash: 0,
      holdT: 0,
    };
  }
  const inWindup = lt < tFreeze;
  const inFreeze = lt >= tFreeze && lt < tBurst;
  const inBurst = lt >= tBurst;
  const uWindup = inWindup ? clamp(lt / Math.max(0.001, tFreeze)) : 1;
  const uFreeze = inFreeze ? clamp((lt - tFreeze) / Math.max(0.001, tBurst - tFreeze)) : inBurst ? 1 : 0;
  const burstAge = inBurst ? lt - tBurst : 0;
  const uBurst = inBurst ? clamp(burstAge / Math.max(0.001, duration - tBurst)) : 0;
  const burstFlash = inBurst && burstAge < flashDur ? Math.pow(1 - burstAge / flashDur, 1.5) : 0;
  const holdT = inFreeze ? tFreeze : lt;
  return { active: true, inWindup, inFreeze, inBurst, uWindup, uFreeze, uBurst, burstAge, burstFlash, holdT };
}

/** Evaluate a single slash's head/tail arc progression (fast-in outExpo, crisp tail-chases-head wipe). */
export function evalSlashWindow(t, s) {
  const age = t - s.t0;
  const total = s.swingDur + s.clearDur;
  if (age < 0 || age >= total) return null;
  const uHead = outExpo(clamp(age / Math.max(0.001, s.swingDur)));
  const uTail = age > s.swingDur * 0.42
    ? smooth(s.swingDur * 0.42, total, age)
    : 0;
  if (uHead - uTail <= 0.025) return null;
  const lifeU = clamp(age / total);
  const flash = age < s.swingDur * 1.15 ? 1 - age / (s.swingDur * 1.15) : 0;
  return { age, uHead, uTail, lifeU, flash };
}

/**
 * Draw a razor-crisp pixel-art stepped-palette crescent slash (`a = 1`, zero Smooth 2D, zero Bayer dither).
 * Features a 1px dark silhouette trailing rim, 8-step quantized cooling ramp, pure-white razor leading edge,
 * tapered needle tips at both ends, and optional serrated trailing wind teeth.
 */
export function drawPixelSlash(p, cx, cy, rx, ry, rot, aStart, aEnd, maxW, C, opts = {}) {
  const span = aEnd - aStart;
  if (Math.abs(span) < 0.04 || maxW < 0.8 || rx < 2 || ry < 2) return;
  const dir = span >= 0 ? 1 : -1;
  const absSpan = Math.abs(span);
  const hot = opts.hot ?? 0;
  const coolAge = opts.coolAge ?? 0; // 0 = fresh blazing, 1 = cooled crimson/dark
  const serrate = opts.serrate ?? 0.22;
  const echo = opts.echo ?? false;
  const tipPow = opts.tipPow ?? 0.65;
  const headBias = opts.headBias ?? 1.7;
  const seed = opts.seed ?? 1;
  const n = C.length;

  const cs = Math.cos(rot), sn = Math.sin(rot);
  const pad = maxW + 3;
  // Tight bounding box around the actual arc segment [aStart, aEnd] (cuts shade work ~3x on short slashes!)
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  const steps = Math.max(4, Math.ceil(absSpan / 0.45));
  for (let i = 0; i <= steps; i++) {
    const a = aStart + (span * i) / steps;
    const lx = Math.cos(a) * rx, ly = Math.sin(a) * ry;
    const wx = cx + lx * cs - ly * sn;
    const wy = cy + lx * sn + ly * cs;
    if (wx < minX) minX = wx;
    if (wx > maxX) maxX = wx;
    if (wy < minY) minY = wy;
    if (wy > maxY) maxY = wy;
  }

  p.shade(minX - pad, minY - pad, maxX + pad, maxY + pad, (x, y, out) => {
    const dx = x - cx, dy = y - cy;
    const lx = dx * cs + dy * sn;
    const ly = -dx * sn + dy * cs;
    const nx = lx / rx, ny = ly / ry;
    const rNorm = Math.hypot(nx, ny);
    const invMinR = 1 / Math.max(1, Math.min(rx, ry));
    if (rNorm > 1 + 2.2 * invMinR || rNorm < Math.max(0.02, 1 - (maxW + 3) * invMinR)) return;

    const ang = Math.atan2(ny, nx);
    let u = (dir * (ang - aStart)) % TAU;
    if (u < 0) u += TAU;
    if (u > absSpan) return;
    const f = u / absSpan; // 0 = tail tip, 1 = leading razor head

    // Sharp needle-tapered silhouette profile (zero blunt ends!)
    const shaped = headBias > 0.1 ? Math.pow(f, headBias) : f;
    let w = maxW * Math.pow(Math.sin(Math.PI * shaped), tipPow);
    if (serrate > 0 && !echo) {
      const notch = Math.sin(f * 26 + seed * 3.1) * 0.55 + Math.sin(f * 47 - seed * 1.9) * 0.45;
      w *= 1 + serrate * notch * Math.sin(Math.PI * f);
    }
    if (w < 0.7) return;

    // Approximate radial thickness in local pixels along ellipse normal
    const gx = nx / rx, gy = ny / ry;
    const gLen = Math.hypot(gx, gy) || 1;
    const distIn = (1 - rNorm) / gLen; // 0 at outer razor rim, +w at trailing inner back

    if (distIn < -0.55 || distIn > w + 0.85) return;

    out.a = 1;
    if (echo) {
      // Crisp 2-tone ghost afterimage (dark rim + midtone core, solid opaque pixels!)
      const q = clamp(distIn / Math.max(0.8, w));
      out.c = q > 0.65 || distIn < 0 ? C[0] : q < 0.35 ? C[3] : C[1];
      return;
    }

    // 1px dark ink/deep-ember trailing rim so the crescent POPS off dark & busy backgrounds!
    if (distIn > w - 0.55) {
      out.c = C[0];
      return;
    }
    // Blazing pure-white leading razor lip
    if (distIn < 0.55) {
      out.c = hot > 0.18 || (f > 0.25 && coolAge < 0.65) ? WHITE : C[n - 2];
      out.l = C[n - 2];
      out.k = 0.32 * (1 - coolAge * 0.5);
      return;
    }

    const q = clamp(distIn / w); // 0 = outer leading edge, 1 = inner trailing edge
    // Stepped quantized pixel-art bands (white -> bright -> saturated mid -> deep -> dark rim)
    const bandVal = q * (n - 1) * 0.84 + coolAge * 2.6 - f * 0.95 - hot * 2.8 + 0.35;
    const idx = n - 1 - clamp(Math.round(bandVal), 0, n - 1);
    out.c = C[idx];
    if (idx >= n - 2) {
      out.l = C[Math.min(n - 1, idx)];
      out.k = 0.20 * (1 - coolAge * 0.5);
    }
  });
}

/**
 * Render a multi-slash afterimage pool (crisp pixel crescents + trailing echoes + pixel spark nodes).
 */
export function renderPixelSlashPool(p, slashes, t, C, opts = {}) {
  const echoStep = opts.echoStep ?? 0.032;
  const showEcho = opts.showEcho ?? true;

  for (let i = 0; i < slashes.length; i++) {
    const s = slashes[i];
    if (showEcho) {
      const ew = evalSlashWindow(t - echoStep, s);
      if (ew && ew.lifeU < 0.85) {
        const span = s.a1 - s.a0;
        const a0 = s.a0 + span * ew.uTail;
        const a1 = s.a0 + span * ew.uHead;
        drawPixelSlash(p, s.cx, s.cy, s.rx * 0.94, s.ry * 0.94, s.rot, a0, a1, s.maxW * 0.52 * (1 - ew.lifeU * 0.65), C, {
          echo: true,
          seed: i * 17 + 3,
        });
      }
    }

    const w = evalSlashWindow(t, s);
    if (!w) continue;
    const span = s.a1 - s.a0;
    const a0 = s.a0 + span * w.uTail;
    const a1 = s.a0 + span * w.uHead;
    const wNow = s.maxW * (1 - inCubic(w.lifeU) * 0.82);

    drawPixelSlash(p, s.cx, s.cy, s.rx, s.ry, s.rot, a0, a1, wNow, C, {
      hot: w.flash,
      coolAge: w.lifeU * 0.85,
      serrate: s.serrate ?? 0.24,
      headBias: s.headBias ?? 1.6,
      tipPow: s.tipPow ?? 0.65,
      seed: i * 29 + 11,
    });

    // Crisp leading-tip pixel glint + additive bloom
    const cs = Math.cos(s.rot), sn = Math.sin(s.rot);
    const lx = Math.cos(a1) * s.rx, ly = Math.sin(a1) * s.ry;
    const tx = s.cx + lx * cs - ly * sn;
    const ty = s.cy + lx * sn + ly * cs;
    if (w.flash > 0.25) {
      sparkle(p, tx, ty, 3 + 5 * w.flash, WHITE, C[5], 0.55 * w.flash);
    }
    p.glow(tx, ty, 12 + wNow * 0.8, C[5], 0.34 * (1 - w.lifeU));
  }
}

/**
 * Draw a razor-crisp pixel iai / dash slash line (`a = 1`, tapered needle ends, arched spine, dark rim + white core).
 */
export function drawPixelCutLine(p, x0, y0, x1, y1, uTail, uHead, maxW, arch, C, opts = {}) {
  if (uHead - uTail <= 0.02 || maxW < 0.7) return;
  const hot = opts.hot ?? 0;
  const coolAge = opts.coolAge ?? 0;
  const splitGap = opts.splitGap ?? 0;
  const dx = x1 - x0, dy = y1 - y0;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len, uy = dy / len;
  const nx = -uy, ny = ux;
  const pad = maxW + Math.abs(arch) + 3;
  const n = C.length;

  p.shade(
    Math.min(x0, x1) - pad,
    Math.min(y0, y1) - pad,
    Math.max(x0, x1) + pad,
    Math.max(y0, y1) + pad,
    (x, y, out) => {
      const rx = x - x0, ry = y - y0;
      const proj = (rx * ux + ry * uy) / len;
      if (proj < uTail || proj > uHead) return;
      const f = (proj - uTail) / (uHead - uTail);
      const bow = arch * 4 * proj * (1 - proj);
      const perp = Math.abs(rx * nx + ry * ny - bow);

      const hw = maxW * 0.5 * Math.pow(Math.sin(Math.PI * f), 0.55);
      if (hw < 0.45) return;

      // Content-logic shattering along the cut spine during dissipation
      if (splitGap > 0) {
        const segHash = Math.sin(proj * 37.3 + 1.4) * 0.5 + 0.5;
        if (segHash < splitGap * 1.15) return;
      }

      if (perp > hw + 0.85) return;
      out.a = 1;
      if (perp > hw - 0.35) {
        out.c = C[0]; // Crisp dark pixel outline rim
        return;
      }
      const q = perp / Math.max(0.5, hw);
      if (q < 0.36 + hot * 0.35 && coolAge < 0.7) {
        out.c = WHITE;
        out.l = C[n - 2];
        out.k = 0.34 * (1 - coolAge * 0.5);
      } else {
        const idx = n - 1 - clamp(Math.round(q * (n - 2) + coolAge * 2.5 - hot * 2), 0, n - 1);
        out.c = C[idx];
      }
    },
  );
}

/**
 * Draw a crisp 100% opaque (`a = 1`) 8-ray arcade pixel flare (zero Bayer dither!) with core diamond & bloom.
 */
export function drawPixelFlare(p, cx, cy, len, k, C) {
  if (len < 1.5 || k <= 0.04) return;
  const n = C.length;
  const L = len * clamp(k * 1.15);
  const diag = L * 0.52;
  const cOuter = C[Math.max(1, n - 4)];
  const cMid = C[Math.min(n - 1, n - 2)];
  // 4 cardinal razor needles
  for (let d = 1; d <= L; d++) {
    const col = d < L * 0.42 ? WHITE : d < L * 0.74 ? cMid : cOuter;
    p.px(cx + d, cy, col);
    p.px(cx - d, cy, col);
    p.px(cx, cy + d, col);
    p.px(cx, cy - d, col);
  }
  // 4 diagonal secondary rays
  for (let d = 1; d <= diag; d++) {
    const col = d < diag * 0.5 ? cMid : cOuter;
    p.px(cx + d, cy + d, col);
    p.px(cx - d, cy - d, col);
    p.px(cx + d, cy - d, col);
    p.px(cx - d, cy + d, col);
  }
  // Blazing white core cross/diamond
  const cr = Math.max(1, Math.min(3, Math.round(L * 0.14)));
  p.circle(cx, cy, cr, WHITE);
  p.glow(cx, cy, L * 1.1 + 5, cMid, 0.55 * k);
}

/**
 * Draw crisp anime/arcade impact speed-lines (`a = 1`, tapered 1px needles racing across impact direction).
 */
export function drawPixelSpeedLines(p, cx, cy, angle, count, spread, lenMin, lenMax, u, C, seed = 7) {
  if (u <= 0 || u >= 1) return;
  const ux = Math.cos(angle), uy = Math.sin(angle);
  const nx = -uy, ny = ux;
  const shrink = 1 - smooth(0.35, 1, u);
  const travel = outExpo(u) * 28;
  const n = C.length;
  for (let i = 0; i < count; i++) {
    const r0 = hash(seed + i * 17.3);
    const r1 = hash(seed + i * 31.1);
    const r2 = hash(seed + i * 53.7);
    const lat = (r0 - 0.5) * 2 * spread;
    const along = (r1 - 0.45) * 32 + travel * (0.65 + 0.55 * r2);
    const L = lerp(lenMin, lenMax, r2) * shrink;
    if (L < 2) continue;
    const sx = cx + nx * lat + ux * along;
    const sy = cy + ny * lat + uy * along;
    const ex = sx + ux * L;
    const ey = sy + uy * L;
    p.line(sx, sy, sx + ux * L * 0.35, sy + uy * L * 0.35, C[n - 4]);
    p.line(sx + ux * L * 0.35, sy + uy * L * 0.35, ex, ey, u < 0.35 ? WHITE : C[n - 2]);
  }
}

/**
 * Draw a fierce 3-pass crisp pixel-art arcade impact starburst (adapted from melee/heavy-cleave `star`).
 * Zero anti-aliased blur: pure hard pixels (dark rim -> saturated body -> incandescent white core).
 */
export function drawPixelImpactStar(p, cx, cy, spikes, sc, th, C, hot = 1) {
  if (sc <= 0.08 || th <= 0.08) return;
  const n = C.length;
  const rim = C[1];
  const body = C[Math.min(n - 2, 4)];
  const inner = C[Math.min(n - 1, 6)];
  const core = hot > 0.3 ? WHITE : inner;

  for (const pass of [0, 1, 2]) {
    for (const s of spikes) {
      const ca = Math.cos(s.a), sa = Math.sin(s.a), L = s.len * sc;
      if (L < 1.5) continue;
      for (let d = 0; d <= L; d += 0.55) {
        const hw0 = s.w * th * (1 - d / L) * Math.min(1, 0.55 + d / 2.5);
        const hw = pass === 0 ? hw0 + 0.85 : pass === 1 ? hw0 : hw0 * 0.44;
        if (pass === 2 && d > L * 0.58) break;
        const col = pass === 0 ? rim : pass === 1 ? (d < L * 0.4 ? inner : body) : core;
        for (let o = -hw; o <= hw; o += 0.55) {
          p.px(cx + ca * d - sa * o, cy + sa * d + ca * o, col);
        }
      }
    }
  }
  const r = 2.6 * sc * Math.sqrt(th);
  p.circle(cx, cy, r + 1.0, rim);
  p.circle(cx, cy, r + 0.3, inner);
  p.circle(cx, cy, Math.max(0.8, r * 0.72), core);
  p.glow(cx, cy, 14 * sc + 6, body, 0.65 * hot);
}

/** Generate deterministic impact star spike definitions. */
export function makeImpactSpikes(seed, count = 8, lenMin = 10, lenMax = 24, floorHalf = false) {
  const R = new Rng(seed);
  const out = [];
  for (let i = 0; i < count; i++) {
    const baseA = floorHalf
      ? -Math.PI + (i / Math.max(1, count - 1)) * Math.PI
      : (i / count) * TAU;
    const isCardinal = floorHalf ? (i === 0 || i === count - 1 || i === Math.floor(count / 2)) : (i % 2 === 0);
    out.push({
      a: baseA + R.range(-0.1, 0.1),
      len: (isCardinal ? lenMax : lenMin) * R.range(0.82, 1.15),
      w: (isCardinal ? 2.1 : 1.45) * R.range(0.88, 1.15),
    });
  }
  return out;
}

/**
 * Draw a crisp pixel-art hemispherical white-hot ground flash dome (adapted from explosions/_lib.js `dome`).
 */
export function drawPixelFlashDome(p, cx, cy, r, C, hotK) {
  if (r < 2 || hotK <= 0.05) return;
  const n = C.length;
  const e = 1.4 / r;
  p.shade(cx - r - 2, cy - r - 2, cx + r + 2, cy + 1, (px, py, out) => {
    const d = Math.hypot(px - cx, py - cy) / r;
    if (d > 1 + e) return;
    out.a = 1;
    out.c = d > 1 ? C[2] : d > 0.82 ? (hotK > 0.45 ? C[n - 2] : C[n - 3]) : d > 0.52 ? (hotK > 0.4 ? WHITE : C[n - 2]) : hotK > 0.18 ? WHITE : C[n - 2];
  });
  p.glow(cx, cy - r * 0.45, r * 1.9 + 8, C[n - 3], 0.72 * hotK);
  p.glow(cx, cy - r * 0.25, r * 1.1 + 4, WHITE, 0.55 * hotK);
}

/**
 * Draw a crisp 3D-perspective pixel floor shockwave band that thins and breaks into racing arc shards (zero Bayer dither!).
 */
export function drawPixelShockRing(p, cx, cy, r, sy, thick, uLife, C, seed = 1) {
  if (r < 2 || thick < 0.6 || uLife < 0 || uLife >= 1) return;
  const n = C.length;
  const thNow = thick * (1 - uLife * 0.75);
  if (thNow < 0.5) return;
  const breakT = smooth(0.32, 0.96, uLife);
  const segs = 12;

  const ry = Math.max(1.5, r * sy);
  p.shade(cx - r - 2, cy - ry - thNow - 2, cx + r + 2, cy + ry + thNow + 2, (x, y, out) => {
    const dx = x - cx, dy = (y - cy) / sy;
    const dist = Math.hypot(dx, dy);
    if (dist > r + 0.5 || dist < r - thNow - 0.5) return;
    const ang = Math.atan2(dy, dx);
    const segPhase = ((ang + TAU) % TAU) / TAU * segs;
    const segIdx = Math.floor(segPhase);
    const segFrac = segPhase - segIdx;
    const keepFrac = 1 - breakT * (0.65 + 0.45 * hash(seed + segIdx * 13));
    if (keepFrac <= 0.08 || Math.abs(segFrac - 0.5) > keepFrac * 0.5) return;

    const v = clamp((r - dist) / Math.max(0.6, thNow)); // 0 = outer leading lip, 1 = inner back
    out.a = 1;
    out.c = v < 0.28 && uLife < 0.45 ? WHITE : v < 0.55 ? C[n - 2] : v < 0.82 ? C[n - 4] : C[1];
  });
}

/** Generate jagged branching pixel floor cracks (adapted from melee/heavy-cleave `cracks`). */
export function makeFloorCracks(seed, x0, count, reach, depth = 7, bias = 0.2) {
  const R = new Rng(seed);
  const out = [];
  for (let i = 0; i < count; i++) {
    const side = R.chance(0.5 + bias * 0.5) ? 1 : -1;
    const L = reach * R.range(0.45, 1) * (i < 2 ? 1 : 0.74);
    const pts = [[x0 + side * R.range(0, 1.5), 0]];
    let x = pts[0][0], y = 0;
    while (Math.abs(x - x0) < L && y < depth) {
      x += side * R.range(2.0, 4.0);
      y = Math.min(depth, Math.max(0, y + R.range(-0.5, 1.8) * (Math.abs(x - x0) > 3 ? 1 : 0.35)));
      pts.push([Math.round(x), Math.round(y)]);
      if (R.chance(0.22) && pts.length > 3 && y < depth - 2) {
        const f = [[Math.round(x), Math.round(y)]];
        let fx = x, fy = y;
        for (let j = R.int(1, 3); j > 0; j--) {
          fx += side * R.range(1.2, 3.0);
          fy += R.range(0.8, 2.0);
          f.push([Math.round(fx), Math.round(Math.min(depth + 1, fy))]);
        }
        out.push({ pts: f, at: Math.abs(x - x0) / reach, fork: true });
      }
    }
    out.push({ pts, at: 0, fork: false });
  }
  return out;
}

/**
 * Draw glowing jagged pixel floor cracks that race outward, cool from white-hot through C to soot,
 * and close from the outer tips back inward (100% opaque crisp pixels, zero Bayer dither!).
 */
export function drawPixelFloorCracks(p, crackList, cx, age, maxAge, reach, C, st) {
  if (age < 0 || age >= maxAge) return;
  const u = age / maxAge;
  const heat = Math.pow(clamp(1 - u / 0.82), 1.3);
  const retract = smooth(0.62, 1.0, u);
  const n = C.length;

  // Glowing floor pit beneath the impact point (shrinks cleanly to 0 at end)
  const pitRx = Math.round(11 * Math.min(1, age * 18) * (1 - retract));
  if (pitRx >= 2) {
    for (let y = 0; y <= 2; y++) {
      for (let x = -pitRx; x <= pitRx; x++) {
        const d = Math.hypot((x + 0.5) / pitRx, (y + 0.5) / 3.2);
        if (d > 1) continue;
        const T = heat * (1.25 - d) - rand(x, y, 5) * 0.25;
        const col = T > 0.72 ? WHITE : T > 0.14 ? C[clamp(Math.round(T * (n - 1)), 1, n - 2)] : (d < 0.55 ? SOOT : st.dark);
        p.px(cx + x, y, col);
      }
    }
  }

  for (const c of crackList) {
    const open = outCubic(clamp((age - c.at * 0.08) / 0.11));
    const maxLen = reach * open * (1 - retract * 0.92) * (c.fork ? 0.35 : 1);
    if (maxLen < 1.5) continue;
    let walked = 0;
    for (let i = 1; i < c.pts.length && walked < maxLen; i++) {
      const [x0, y0] = c.pts[i - 1], [x1, y1] = c.pts[i];
      const segL = Math.hypot(x1 - x0, y1 - y0) || 1;
      const frac = Math.min(1, (maxLen - walked) / segL);
      const ex = x0 + (x1 - x0) * frac, ey = y0 + (y1 - y0) * frac;
      const h = heat * (1 - walked / (reach * 1.1)) - (c.fork ? 0.12 : 0);
      const col = h > 0.72 ? WHITE : h > 0.12 ? C[clamp(Math.round(h * (n - 1)), 1, n - 2)] : st.dark;
      if (ey > 0.5) p.line(x0 + 1, y0, ex + 1, ey, SOOT);
      p.line(x0, y0, ex, ey, col);
      if (h > 0.3 && (walked | 0) % 7 < 2) p.glow(ex, ey, 6, C[4], 0.24 * h);
      walked += segL;
    }
  }
  if (heat > 0.08) p.glow(cx, -1, 30 * (1 - retract * 0.6), C[4], 0.38 * heat);
}

/**
 * Draw a crisp pixel-art fireball puff (adapted from Sprite Fusion / explosions/_lib.js `fireBall`):
 * Dark crimson rim + lit body + rising flame tongue on top + pure-white/yellow heart!
 */
export function drawPixelFireBall(p, x, y, r, ageU, FR, seed = 0) {
  if (r < 0.7 || ageU >= 1) return;
  const n = FR.length;
  const heat = Math.min(0.999, Math.pow(ageU, 0.64) + (seed % 1) * 0.08);
  const idx = Math.min(n - 2, Math.floor(heat * (n - 1)));
  const c = FR[idx];
  const rNow = r * (0.58 + 0.42 * Math.min(1, ageU * 7)) * (1 - ageU * 0.56);
  if (rNow < 0.6) return;

  if (idx >= n - 2) {
    // Final cool cinder puff fades softly via true translucent p.disc (zero Bayer dither!)
    p.disc(x, y, rNow, c, Math.min(1, (1 - ageU) * 3.5) * 0.72);
    return;
  }

  // Crisp opaque layered pixel circles: dark outline rim -> bright body -> top flame lick -> hot core!
  p.circle(x, y, rNow, FR[Math.min(n - 1, idx + (idx <= 2 ? 3 : 2))]);
  p.circle(x - rNow * 0.15, y - rNow * 0.20, rNow * 0.78, c);
  if (rNow > 1.7) p.circle(x + Math.sin(seed * 9 + ageU * 14) * rNow * 0.16, y - rNow * 0.85, rNow * 0.44, c);
  if (idx <= 3 && rNow > 1.9) p.circle(x - rNow * 0.24, y - rNow * 0.30, rNow * 0.38, FR[Math.max(0, idx - 1)]);
  if (idx < 6) p.glow(x, y, rNow * 2.3 + 2, c, 0.20 * (1 - ageU));
}

/**
 * Draw a crisp pixel-art 3D billowing smoke & fused thermal fire plume!
 * Uses TRUE multi-pass silhouette fusion (Pass 1: unified dark outer silhouette -> Pass 2: fused shadow body
 * -> Pass 3: fused midtone -> Pass 4: top-sky-lit cel highlight -> Pass 5: fused bottom fire-bounce & licking
 * thermal fire core) so overlapping smoke & fire lobes fuse into ONE sculptural, hand-pixeled blast cloud
 * with ZERO separated "bubble-wrap" circles or "orange eyeball" dots!
 */
export function drawPixelBillowPlume(p, age, maxAge, FR, SM, opts = {}) {
  if (age < 0 || age >= maxAge) return;
  const cx = opts.x ?? 0;
  const cy = opts.y ?? -8;
  const rise = opts.rise ?? 30;
  const tau = opts.tau ?? 0.30;
  const n = opts.n ?? 18;
  const ring0 = opts.ring0 ?? 3;
  const ring1 = opts.ring1 ?? 14;
  const tube0 = opts.tube0 ?? 5;
  const tube1 = opts.tube1 ?? 11;
  const size0 = opts.size0 ?? 5.0;
  const size1 = opts.size1 ?? 8.4;
  const seed = opts.seed ?? 17;
  const coolRate = opts.cool ?? 1.85;

  const u = age / maxAge;
  const g = 1 - Math.exp(-age / 0.20);
  const py = cy - rise * (1 - Math.exp(-age / tau)) - 5 * age;
  const ring = lerp(ring0, ring1, g);
  const tube = lerp(tube0, tube1, g);
  const roll = age * 2.4;

  // Thermal core cools decisively before the smoke peaks (zero lingering orange balls on grey smoke!)
  const fireHeat = clamp(1.18 - u * coolRate * 1.35);
  const underHeat = clamp(1.05 - u * coolRate * 0.92);

  const solidLobes = [];
  const wispLobes = [];
  for (let i = 0; i < n; i++) {
    const r0 = hash(seed + i * 19.3);
    const r1 = hash(seed + i * 31.7);
    const r2 = hash(seed + i * 47.1);
    const r3 = hash(seed + i * 61.9);
    const fadeEnd = maxAge * (0.76 + r2 * 0.24);
    const fadeStart = fadeEnd * 0.52;
    const fade = 1 - smooth(fadeStart, fadeEnd, age);
    if (fade <= 0.04) continue;

    const th = TAU * ((i * 0.618034 + (r0 - 0.5) * 0.14) % 1) - roll;
    const ph = (TAU * (i + (r1 - 0.5) * 0.45)) / n;
    const rt = tube * (0.58 + 0.54 * r0);
    const rho = ring + rt * Math.cos(th);
    const up = Math.sin(th);
    const X = rho * Math.cos(ph);
    const Z = rho * Math.sin(ph);
    const span = ring + tube || 1;
    const loose = Math.pow(smooth(0.46, 1.0, u), 1.35) * (opts.spread ?? 10);
    const lx = cx + X + (r0 - 0.5) * 2 * loose;
    const ly = py - rt * up * 0.72 + Z * 0.18 + (r1 - 0.75) * loose;
    const rad = lerp(size0, size1, r2) * (0.56 + 0.44 * g) * (0.48 + 0.52 * fade);
    const lobe = { x: lx, y: ly, z: Z / span, r: rad, up, fade, r3 };
    if (fade >= 0.54) solidLobes.push(lobe);
    else wispLobes.push(lobe);
  }

  // 1. Soft translucent breaking-up wisps (`p.disc` = zero Bayer dither!) behind solid cloud
  for (const e of wispLobes) {
    const a = clamp(e.fade / 0.54) * 0.56;
    p.disc(e.x, e.y, e.r * 1.05, SM[3], a * 0.65);
    p.disc(e.x - e.r * 0.16, e.y - e.r * 0.20, e.r * 0.72, SM[2], a * 0.78);
    p.disc(e.x - e.r * 0.24, e.y - e.r * 0.30, e.r * 0.42, SM[1], a * 0.52);
  }

  if (solidLobes.length > 0) {
    // Sort back-to-front only for depth-tinted smoke passes
    solidLobes.sort((a, b) => a.z - b.z);

    // PASS 1: Unified dark outer silhouette rim across ALL lobes (fuses entire cloud contour!)
    for (const e of solidLobes) {
      p.circle(e.x, e.y, e.r + 1.0, SM[4]);
    }
    // PASS 2: Unified deep shadow mass (erases internal seams between overlapping lobes!)
    for (const e of solidLobes) {
      p.circle(e.x, e.y, e.r, SM[3]);
    }
    // PASS 3: Unified shadow-midtone body (lifted up-left toward sky light)
    for (const e of solidLobes) {
      p.circle(e.x - e.r * 0.07, e.y - e.r * 0.13, e.r * 0.89, e.z < -0.30 ? SM[3] : SM[2]);
    }
    // PASS 4: Unified lit cloud body (fuses across adjacent upper puffs instead of isolated marble circles!)
    for (const e of solidLobes) {
      if (e.z < -0.35 || e.up < -0.45) continue;
      p.circle(e.x - e.r * 0.12, e.y - e.r * 0.22, e.r * 0.78, SM[1]);
    }
    // PASS 5: Cohesive sunlit cloud crown highlight ONLY on the uppermost sky-facing puffs
    for (const e of solidLobes) {
      if (e.z < -0.10 || e.up < 0.05 || e.r < 3.4) continue;
      p.circle(e.x - e.r * 0.18, e.y - e.r * 0.30, e.r * 0.50, SM[0]);
    }
    // PASS 6: Warm fire-bounce light along the bottom underside of smoke lobes while blast is hot!
    if (underHeat > 0.12) {
      const bounceCol = underHeat > 0.62 ? FR[4] : underHeat > 0.34 ? FR[5] : FR[6];
      for (const e of solidLobes) {
        if (e.up > 0.30 || e.r < 2.6) continue;
        p.circle(e.x + e.r * 0.05, e.y + e.r * 0.36, e.r * 0.46 * Math.min(1, underHeat * 1.2), bounceCol);
      }
    }
  }

  // PASS 7: Unified 4-pass fused thermal flame heart (deep crimson -> vibrant orange -> gold -> white core)
  // Concentrated in the lower-central blast cavity with licking upward tongues 鈥?NEVER isolated eyeballs!
  if (fireHeat > 0.08) {
    const fCount = Math.max(6, Math.round(n * 0.48));
    const fLobes = [];
    for (let i = 0; i < fCount; i++) {
      const r0 = hash(seed + 200 + i * 23.1);
      const r1 = hash(seed + 200 + i * 41.7);
      const r2 = hash(seed + 200 + i * 67.3);
      const ang = (i / fCount) * TAU + roll * 0.8 + r0;
      const dist = (ring * 0.48 + tube * 0.24) * (0.25 + 0.75 * r1) * (0.45 + 0.55 * fireHeat);
      const fx = cx + Math.cos(ang) * dist * 1.12;
      const fy = lerp(cy - 3, py + 3, 0.55) + Math.sin(ang) * dist * 0.52 - r2 * 6 * fireHeat;
      const fr = lerp(size0 * 0.82, size1 * 0.96, r2) * Math.pow(fireHeat, 0.68);
      if (fr >= 1.3) fLobes.push({ x: fx, y: fy, r: fr, r0 });
    }
    if (fLobes.length > 0) {
      // Unified deep red-orange thermal mantle
      for (const f of fLobes) {
        p.circle(f.x, f.y, f.r + 0.9, FR[5]);
        // Upward jagged flame tongue lick
        if (f.r > 2.2) p.circle(f.x + Math.sin(seed + f.r0 * 14 + age * 18) * 1.4, f.y - f.r * 0.72, f.r * 0.52, FR[5]);
      }
      // Unified vibrant orange body
      for (const f of fLobes) {
        p.circle(f.x, f.y - f.r * 0.08, f.r * 0.82, FR[3]);
        if (f.r > 2.4) p.circle(f.x + Math.sin(seed + f.r0 * 14 + age * 18) * 1.2, f.y - f.r * 0.65, f.r * 0.36, FR[3]);
      }
      // Unified bright yellow-gold hot center
      if (fireHeat > 0.34) {
        const yk = clamp((fireHeat - 0.34) / 0.66);
        for (const f of fLobes) {
          p.circle(f.x, f.y - f.r * 0.14, f.r * (0.38 + 0.26 * yk), FR[2]);
        }
      }
      // Blinding pure white-yellow flash heart during early detonation
      if (fireHeat > 0.62) {
        const wk = clamp((fireHeat - 0.62) / 0.38);
        for (const f of fLobes) {
          p.circle(f.x, f.y - f.r * 0.12, f.r * 0.42 * wk, FR[0]);
        }
      }
    }
  }

  if (underHeat > 0.06) {
    p.glow(cx, lerp(cy - 2, py, 0.45), (ring + tube) * 1.65 + 10, FR[3], 0.36 * underHeat);
  }
}

/**
 * Draw a silhouette-fused ground smoke skirt from an array of `{ x, y, r }` lobes
 * (multi-pass dark silhouette -> shadow -> midtone -> subtle top rim -> warm bottom bounce, zero marble seams!).
 */
export function drawPixelSmokeSkirt(p, lobes, FR, SM, underHeat, fade) {
  if (!lobes.length || fade <= 0.04) return;
  if (fade < 0.52) {
    const a = clamp(fade / 0.52) * 0.54;
    for (const e of lobes) {
      p.disc(e.x, e.y, e.r * 1.04, SM[3], a * 0.65);
      p.disc(e.x - e.r * 0.12, e.y - e.r * 0.16, e.r * 0.72, SM[2], a * 0.74);
    }
    return;
  }
  for (const e of lobes) p.circle(e.x, e.y, e.r + 1.0, SM[4]);
  for (const e of lobes) p.circle(e.x, e.y, e.r, SM[3]);
  for (const e of lobes) p.circle(e.x - e.r * 0.06, e.y - e.r * 0.14, e.r * 0.86, SM[2]);
  // Ground skirt sits under the rising blast crown, so keep lit top soft (SM[1] only, no shiny white dots!)
  for (const e of lobes) p.circle(e.x - e.r * 0.10, e.y - e.r * 0.24, e.r * 0.60, SM[1]);
  if (underHeat > 0.14) {
    const bounceCol = underHeat > 0.58 ? FR[4] : underHeat > 0.32 ? FR[5] : FR[6];
    for (const e of lobes) {
      p.circle(e.x, e.y + e.r * 0.34, e.r * 0.44 * Math.min(1, underHeat * 1.15), bounceCol);
    }
  }
}

/**
 * Per-part isolated deterministic pixel-particle simulation pool!
 * Guarantees:
 *   - 100% isolated state per defineParts part (zero cross-part interference when toggling/moving parts)
 *   - 100% crisp opaque pixel sparks, streaks, motes, embers, fireballs, grit, tumbling outlined rocks (`a = 1`, zero Bayer dither!)
 *   - Translucent ground dust & trailing smoke puffs via `p.disc` (zero Bayer dither!)
 *   - Conditional bounds pruning ONLY when `isDefaultTransform(st)` is true (supports Move X = +80 auto-grow!)
 */
export function createPixelParticlePool({ seed = 1, floorY = 0, bounds = [-50, -100, 120, 20] } = {}) {
  const rng = new Rng(seed);
  const list = [];
  const rocks = [];
  const lights = [];
  let simT = 0;

  return {
    rng,
    list,
    rocks,
    lights,

    emitSparks(n, x, y, aMin, aMax, spMin, spMax, lifeMin, lifeMax, rem = 1.2) {
      for (let i = 0; i < n; i++) {
        const a = rng.range(aMin, aMax);
        const sp = rng.range(spMin, spMax);
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        list.push({
          k: "spark",
          x: x + rng.range(-3, 3),
          y: y + rng.range(-3, 3),
          vx: Math.cos(a) * sp,
          vy: Math.sin(a) * sp,
          life,
          max: life,
          seed: rng.next() * 100,
        });
      }
    },

    emitStreaks(n, cx, cy, rMin, rMax, lifeMin, lifeMax, inward = true, rem = 0.5) {
      for (let i = 0; i < n; i++) {
        const a = rng.range(0, TAU);
        const d = rng.range(rMin, rMax);
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        const v = (d * 2.6) / Math.max(0.05, Math.exp(2.6 * life) - 1);
        const sx = inward ? cx + Math.cos(a) * d : cx + Math.cos(a) * 2;
        const sy = inward ? cy + Math.sin(a) * d : cy + Math.sin(a) * 2;
        const dir = inward ? -1 : 1;
        list.push({
          k: "streak",
          x: sx,
          y: sy,
          vx: Math.cos(a) * v * dir,
          vy: Math.sin(a) * v * dir,
          life,
          max: life,
          seed: rng.next() * 100,
        });
      }
    },

    emitMotes(n, x, y, aMin, aMax, spMin, spMax, lifeMin, lifeMax, size = 1.0, rem = 0.8) {
      for (let i = 0; i < n; i++) {
        const a = rng.range(aMin, aMax);
        const sp = rng.range(spMin, spMax);
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        list.push({
          k: "mote",
          x: x + rng.range(-2, 2),
          y: y + rng.range(-2, 2),
          vx: Math.cos(a) * sp,
          vy: Math.sin(a) * sp,
          life,
          max: life,
          size: size * rng.range(0.75, 1.3),
          seed: rng.next() * 100,
        });
      }
    },

    emitEmbers(n, x, y, rx, ry, vxMin, vxMax, vyMin, vyMax, lifeMin, lifeMax, rem = 1.2) {
      for (let i = 0; i < n; i++) {
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        list.push({
          k: "ember",
          x: x + rng.range(-rx, rx),
          y: y + rng.range(-ry, ry),
          vx: rng.range(vxMin, vxMax),
          vy: rng.range(vyMin, vyMax),
          life,
          max: life,
          size: rng.chance(0.35) ? 2 : 1,
          seed: rng.next() * 100,
        });
      }
    },

    emitFireBalls(n, x, y, rx, ry, vxMin, vxMax, vyMin, vyMax, lifeMin, lifeMax, rMin, rMax, smokes = true, rem = 1.0) {
      for (let i = 0; i < n; i++) {
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        list.push({
          k: "fire",
          x: x + rng.range(-rx, rx),
          y: y + rng.range(-ry, ry),
          vx: rng.range(vxMin, vxMax),
          vy: rng.range(vyMin, vyMax),
          life,
          max: life,
          size: rng.range(rMin, rMax),
          smokes,
          rem: Math.max(0.05, rem - life),
          seed: rng.next() * 100,
        });
      }
    },

    emitDust(n, x, y, vxMin, vxMax, vyMin, vyMax, lifeMin, lifeMax, rMin, rMax, rem = 1.0) {
      for (let i = 0; i < n; i++) {
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        list.push({
          k: "dust",
          x: x + rng.range(-3, 3),
          y: y + rng.range(-2, 1),
          vx: rng.range(vxMin, vxMax),
          vy: rng.range(vyMin, vyMax),
          life,
          max: life,
          size: rng.range(rMin, rMax),
          seed: rng.next() * 100,
        });
      }
    },

    emitGrit(n, x, y, aMin, aMax, spMin, spMax, lifeMin, lifeMax, rem = 1.2) {
      for (let i = 0; i < n; i++) {
        const a = rng.range(aMin, aMax);
        const sp = rng.range(spMin, spMax);
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        list.push({
          k: "grit",
          x: x + rng.range(-4, 4),
          y: y + rng.range(-2, 0),
          vx: Math.cos(a) * sp,
          vy: Math.sin(a) * sp,
          life,
          max: life,
          size: rng.chance(0.35) ? 2 : 1,
          shade: rng.int(0, 2),
          seed: rng.next() * 100,
        });
      }
    },

    emitRocks(n, x, y, vxMin, vxMax, vyMin, vyMax, lifeMin, lifeMax, sMin = 1.3, sMax = 2.4, hotChance = 0.35, rem = 1.2) {
      for (let i = 0; i < n; i++) {
        const life = Math.min(rem, rng.range(lifeMin, lifeMax));
        if (life <= 0.02) continue;
        rocks.push({
          x: x + rng.range(-5, 5),
          y: y + rng.range(-3, -1),
          vx: rng.range(vxMin, vxMax),
          vy: rng.range(vyMin, vyMax),
          a: rng.range(0, TAU),
          va: rng.range(-15, 15),
          s: rng.range(sMin, sMax),
          heat: rng.chance(hotChance) ? rng.range(0.55, 1.0) : 0,
          life,
          max: life,
          rest: false,
          dusted: false,
        });
      }
    },

    emitGlow(x, y, r, col, k, life, rem = 0.8) {
      const L = Math.min(rem, life);
      if (L <= 0.02) return;
      lights.push({ x, y, r, col: hex(col), k, life: L, max: L });
    },

    update(dt, stPart) {
      simT += dt;
      const prune = stPart ? isDefaultTransform(stPart) : true;
      const [bx0, by0, bx1, by1] = bounds;

      for (let i = list.length - 1; i >= 0; i--) {
        const q = list[i];
        if ((q.life -= dt) <= 0) {
          if (q.k === "fire" && q.smokes && q.rem > 0.14) {
            const sLife = Math.min(q.rem, rng.range(0.36, 0.68));
            list.push({
              k: "dust",
              x: q.x,
              y: q.y,
              vx: q.vx * 0.45,
              vy: q.vy * 0.45 - 12,
              life: sLife,
              max: sLife,
              size: q.size * 0.85,
              seed: q.seed,
            });
          }
          list.splice(i, 1);
          continue;
        }
        switch (q.k) {
          case "spark": {
            q.vy += 430 * dt;
            q.vx -= q.vx * 2.1 * dt;
            q.vy -= q.vy * 2.1 * dt;
            q.x += q.vx * dt;
            const ny = q.y + q.vy * dt;
            if (q.vy > 0 && q.y <= floorY && ny >= floorY) {
              q.y = floorY - 0.25;
              q.vy = -q.vy * 0.46;
              q.vx *= 0.72;
            } else {
              q.y = ny;
            }
            break;
          }
          case "streak": {
            q.vx += q.vx * 2.6 * dt;
            q.vy += q.vy * 2.6 * dt;
            q.x += q.vx * dt;
            q.y += q.vy * dt;
            break;
          }
          case "mote": {
            q.vx -= q.vx * 1.1 * dt;
            q.vy -= q.vy * 1.1 * dt;
            q.x += q.vx * dt;
            q.y += q.vy * dt;
            break;
          }
          case "ember": {
            q.vy += (-36 + Math.sin(simT * 4.5 + q.seed) * 24) * dt;
            q.vx += Math.cos(simT * 3.1 + q.seed) * 48 * dt;
            q.vx -= q.vx * 1.7 * dt;
            q.vy -= q.vy * 1.7 * dt;
            q.x += q.vx * dt;
            q.y += q.vy * dt;
            break;
          }
          case "fire": {
            q.vy -= 92 * dt;
            q.vx += Math.sin(simT * 16 + q.seed) * 28 * dt;
            q.vx -= q.vx * 4.6 * dt;
            q.vy -= q.vy * 3.0 * dt;
            q.x += q.vx * dt;
            q.y += q.vy * dt;
            break;
          }
          case "dust": {
            q.vy -= 18 * dt;
            q.vx += Math.sin(simT * 1.8 + q.seed) * 8 * dt;
            q.vx -= q.vx * 2.4 * dt;
            q.vy -= q.vy * 1.8 * dt;
            q.x += q.vx * dt;
            q.y += q.vy * dt;
            break;
          }
          case "grit": {
            q.vy += 880 * dt;
            q.vx -= q.vx * 0.7 * dt;
            q.x += q.vx * dt;
            const ny = q.y + q.vy * dt;
            if (q.vy > 0 && q.y <= floorY && ny >= floorY) {
              q.y = floorY - 0.25;
              if (q.vy > 110 && rng.chance(0.45)) {
                q.vy = -q.vy * 0.28;
                q.vx = q.vx * 0.55 + rng.range(-14, 14);
              } else {
                q.vx = 0;
                q.vy = 0;
                q.life = Math.min(q.life, 0.28);
              }
            } else {
              q.y = ny;
            }
            break;
          }
        }
        if (prune) {
          const pad = q.k === "dust" || q.k === "fire" ? q.size * 1.6 + 3 : 3;
          if (q.x < bx0 + pad || q.x > bx1 - pad || q.y < by0 + pad || q.y > by1 - pad) {
            list.splice(i, 1);
          }
        }
      }

      for (let i = rocks.length - 1; i >= 0; i--) {
        const b = rocks[i];
        if ((b.life -= dt) <= 0) {
          rocks.splice(i, 1);
          continue;
        }
        if (b.heat > 0) b.heat = Math.max(0, b.heat - dt * 0.9);
        if (!b.rest) {
          b.vy += 880 * dt;
          b.vx -= b.vx * 0.38 * dt;
          b.x += b.vx * dt;
          b.y += b.vy * dt;
          b.a += b.va * dt;
          if (b.vy > 0 && b.y >= floorY) {
            b.y = floorY - 0.1;
            if (b.vy > 80) {
              b.vy = -b.vy * 0.34;
              b.vx *= 0.68;
              b.va *= 0.6;
            } else {
              b.rest = true;
              b.vx = 0;
              b.vy = 0;
            }
            if (!b.dusted) {
              b.dusted = true;
              const dl = Math.min(b.life, 0.28);
              if (dl > 0.05) {
                list.push({
                  k: "dust",
                  x: b.x,
                  y: floorY - 1,
                  vx: rng.range(-24, 24),
                  vy: -rng.range(6, 18),
                  life: dl,
                  max: dl,
                  size: 2.2 + b.s * 0.6,
                  seed: b.a * 13,
                });
              }
            }
          }
        }
        if (prune && (b.x < bx0 + 5 || b.x > bx1 - 5 || b.y < by0 + 5 || b.y > by1 - 4)) {
          rocks.splice(i, 1);
        }
      }

      for (let i = lights.length - 1; i >= 0; i--) {
        if ((lights[i].life -= dt) <= 0) lights.splice(i, 1);
      }
    },

    draw(p, C, st = null, layer = "all") {
      const n = C.length;
      const FR = makeFireRamp(C);
      const stone = st ?? makeStone("#544b66");

      // Back layer: translucent ground dust & smoke puffs (`p.disc` = zero Bayer checkerboard!)
      if (layer === "all" || layer === "back") {
        for (const q of list) {
          if (q.k !== "dust") continue;
          const k = clamp(q.life / q.max);
          const age = 1 - k;
          const r = q.size * (0.68 + 0.55 * outCubic(age));
          const a = Math.min(1, age * 10) * Math.min(1, k * 2.2) * 0.62;
          const c = mix(stone.dust, SMOKE_COOL[Math.min(4, Math.floor(age * 4.5))], age * 0.7);
          p.disc(q.x, q.y, r, c, a * 0.52);
          p.disc(q.x + r * 0.08, q.y + r * 0.08, r * 0.72, scale(c, 0.85), a * 0.66);
          if (age < 0.45) p.disc(q.x - r * 0.22, q.y - r * 0.28, r * 0.46, mix(c, WHITE, 0.14), a * 0.42 * (1 - age * 2.2));
        }
      }

      if (layer === "back") return;

      // Front layer: crisp opaque pixel fireballs, rocks, sparks, streaks, motes, grit & flickering embers!
      for (const q of list) {
        if (q.k === "dust") continue;
        const k = clamp(q.life / q.max);
        const age = 1 - k;
        const sp = Math.hypot(q.vx, q.vy) || 1;
        const ux = q.vx / sp, uy = q.vy / sp;

        if (q.k === "fire") {
          drawPixelFireBall(p, q.x, q.y, q.size, age, FR, q.seed);
        } else if (q.k === "spark") {
          const head = k > 0.62 ? WHITE : k > 0.34 ? C[n - 2] : C[n - 4];
          const tail = k > 0.5 ? C[n - 3] : C[2];
          const len = Math.min(10, 1.2 + sp * 0.025) * (0.35 + 0.65 * k);
          p.line(q.x - ux * len, q.y - uy * len, q.x - ux * len * 0.42, q.y - uy * len * 0.42, tail);
          p.line(q.x - ux * len * 0.42, q.y - uy * len * 0.42, q.x, q.y, head);
          p.glow(q.x, q.y, 3.5, head, 0.42 * k);
        } else if (q.k === "streak") {
          const len = clamp(sp * 0.032, 2, 8.5) * (0.4 + 0.6 * k);
          p.line(q.x - ux * len, q.y - uy * len, q.x - ux * len * 0.35, q.y - uy * len * 0.35, C[n - 4]);
          p.line(q.x - ux * len * 0.35, q.y - uy * len * 0.35, q.x, q.y, k > 0.4 ? WHITE : C[n - 2]);
          p.glow(q.x, q.y, 4, C[n - 2], 0.38 * k);
        } else if (q.k === "mote") {
          // Crisp razor blade-shavings (shrink in length to 0, zero Bayer dither!)
          const len = Math.min(13, 1.2 + sp * 0.024) * q.size * (0.25 + 0.75 * k);
          const col = k > 0.55 ? WHITE : k > 0.28 ? C[n - 2] : C[n - 4];
          p.line(q.x - ux * len, q.y - uy * len, q.x - ux * len * 0.35, q.y - uy * len * 0.35, C[2]);
          p.line(q.x - ux * len * 0.35, q.y - uy * len * 0.35, q.x, q.y, col);
          p.glow(q.x, q.y, 3 + q.size, col, 0.36 * k);
        } else if (q.k === "ember") {
          if (k < 0.28 && Math.sin(simT * 38 + q.seed) < 0) continue;
          const col = k > 0.62 ? WHITE : k > 0.34 ? C[n - 2] : C[n - 4];
          p.px(q.x, q.y, col);
          if (q.size >= 2 && k > 0.3) p.px(q.x, q.y + 1, C[2]);
          p.glow(q.x, q.y, 3.5 + q.size, col, 0.38 * k);
        } else if (q.k === "grit") {
          const col = q.shade === 0 ? stone.light : q.shade === 1 ? stone.body : stone.shade;
          p.px(q.x, q.y, col);
          if (q.size >= 2 && k > 0.25) {
            p.px(q.x + 1, q.y, stone.body);
            p.px(q.x, q.y + 1, stone.shade);
          }
        }
      }

      // Tumbling 3-tone outlined pixel rocks (shrinks cleanly at end of life, zero Bayer dither!)
      for (const b of rocks) {
        const k = clamp(b.life / b.max);
        const shrink = k < 0.3 ? k / 0.3 : 1;
        const r = (0.7 + b.s * 0.72) * shrink;
        if (r < 0.55) continue;
        const lx = Math.cos(b.a) * r * 0.45, ly = Math.sin(b.a) * r * 0.45;
        p.shade(b.x - r - 1, b.y - r - 1, b.x + r + 1, b.y + r + 1, (x, y, out) => {
          const dx = x - b.x, dy = y - b.y, d = Math.hypot(dx * 1.15, dy);
          if (d > r + 0.85) return;
          out.a = 1;
          if (d > r) {
            out.c = INK;
            return;
          }
          const lit = dx * lx + dy * ly;
          if (b.heat > 0.12) {
            const g = b.heat * (1.05 - d / (r + 0.5)) + (lit > 0.2 ? b.heat * 0.4 : 0);
            if (g > 0.52) {
              out.c = FR[g > 0.9 ? 1 : g > 0.7 ? 2 : 3];
              return;
            }
          }
          out.c = lit < -0.35 ? stone.light : lit > 0.55 ? stone.shade : stone.body;
        });
        if (b.heat > 0.12) p.glow(b.x, b.y, r * 2 + 3, FR[3], 0.34 * b.heat);
      }

      // Additive lights
      for (const l of lights) {
        const k = clamp(l.life / l.max);
        p.glow(l.x, l.y, l.r * (0.55 + 0.45 * k), l.col, l.k * k * k);
      }
    },
  };
}

