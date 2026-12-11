// Per-part editor controls and zero-allocation Painter transforms for hand-authored & adapted effects.
// Declares grouped `meta.options` + `meta.controls` (`Parts · N` in the Workspace inspector) and applies
// live Show/Hide, Start/Phase retiming, Move X/Y, Scale, Rotate, and per-part custom sliders.

import { clamp } from "./math.js";
import { resolveOptions } from "./fx.js";

const D2R = Math.PI / 180;
const IDENTITY = [1, 0, 0, 1, 0, 0];
const num = (v) => typeof v === "number" && Number.isFinite(v);
const round = (v, n = 3) => Math.round(v * 10 ** n) / 10 ** n;

export function isDefaultTransform(state) {
  if (!state) return true;
  const dx = num(state.x) ? state.x : 0;
  const dy = num(state.y) ? state.y : 0;
  const sc = num(state.scale) ? state.scale : 1;
  const deg = num(state.turn) ? state.turn : 0;
  return Math.abs(dx) < 1e-6 && Math.abs(dy) < 1e-6 && Math.abs(sc - 1) < 1e-6 && Math.abs(deg) < 1e-6;
}

function niceStep(span) {
  const s = Math.max(1e-6, Math.abs(span));
  const raw = s / 60, unit = 10 ** Math.floor(Math.log10(raw)), n = raw / unit;
  return round((n < 2 ? 1 : n < 5 ? 2 : 5) * unit, 5);
}

function cleanLabel(text, fallback = "Part") {
  const s = String(text ?? "")
    .replace(/[^\x20-\x7e]/g, " ")
    .replace(/[<>]/g, "")
    .replace(/\s+/g, " ")
    .trim()
    .slice(0, 24);
  return s || fallback;
}

function toCamelId(raw, index) {
  const words = String(raw ?? "")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/[^a-zA-Z0-9]+/g, " ")
    .trim()
    .split(/\s+/)
    .filter(Boolean);
  if (!words.length) return `p${index}`;
  const head = words[0].toLowerCase().replace(/^[^a-z]+/, "");
  const tail = words.slice(1).map((w) => w[0].toUpperCase() + w.slice(1).toLowerCase()).join("");
  const joined = ((head || "p") + tail).slice(0, 20);
  return /^[a-z]/.test(joined) ? joined : `p${joined}`.slice(0, 20);
}

function upperFirst(s) {
  const clean = String(s || "").replace(/[^a-zA-Z0-9]/g, "");
  return clean ? clean[0].toUpperCase() + clean.slice(1) : "Val";
}

function humanizeKey(key) {
  const spaced = String(key || "Value")
    .replace(/([A-Z])/g, " $1")
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  return cleanLabel(spaced ? spaced[0].toUpperCase() + spaced.slice(1).toLowerCase() : "Value", "Value");
}

function matrixPoint(m, x, y) {
  return { x: m[0] * x + m[2] * y + m[4], y: m[1] * x + m[3] * y + m[5] };
}

function inversePoint(m, x, y) {
  const d = m[0] * m[3] - m[1] * m[2] || 1e-12;
  const dx = x - m[4], dy = y - m[5];
  return { x: (m[3] * dx - m[2] * dy) / d, y: (m[0] * dy - m[1] * dx) / d };
}

/**
 * Return a lightweight Painter view that translates by (x, y), scales by `scale`,
 * and rotates by `turn` degrees around `pivot` ([px, py]) in local effect space.
 * Returns `p` unchanged when the transform is the identity.
 */
export function partPainter(p, state) {
  if (!state || !p) return p;
  const dx = num(state.x) ? state.x : 0;
  const dy = num(state.y) ? state.y : 0;
  const sc = num(state.scale) ? Math.max(0.05, state.scale) : 1;
  const deg = num(state.turn) ? state.turn : 0;
  const flipSign = state.flip === true ? -1 : 1;
  if (flipSign === 1 && Math.abs(dx) < 1e-9 && Math.abs(dy) < 1e-9 && Math.abs(sc - 1) < 1e-9 && Math.abs(deg) < 1e-9) return p;
  const px = Array.isArray(state.pivot) && num(state.pivot[0]) ? state.pivot[0] : 0;
  const py = Array.isArray(state.pivot) && num(state.pivot[1]) ? state.pivot[1] : 0;
  const rad = deg * D2R, c = Math.cos(rad), s = Math.sin(rad);
  const cs = c * sc, sn = s * sc;
  const m0 = cs * flipSign, m1 = sn * flipSign, m2 = -sn, m3 = cs;
  const m = [m0, m1, m2, m3, px + dx - (m0 * px + m2 * py), py + dy - (m1 * px + m3 * py)];
  if (m.every((v, i) => Math.abs(v - IDENTITY[i]) < 1e-12)) return p;
  const view = Object.create(p);
  const fx = (p.fx ?? 1) * flipSign, baseCs = p.cs ?? 1, baseSn = p.sn ?? 0;
  view.fx = fx;
  view.sc = (p.sc ?? 1) * sc;
  view.cs = baseCs * c - baseSn * (p.fx ?? 1) * s;
  view.sn = baseSn * c + baseCs * (p.fx ?? 1) * s;
  view.toX = (x, y) => { const q = matrixPoint(m, x, y); return p.toX(q.x, q.y); };
  view.toY = (x, y) => { const q = matrixPoint(m, x, y); return p.toY(q.x, q.y); };
  view.fromX = (sx, sy) => inversePoint(m, p.fromX(sx, sy), p.fromY(sx, sy)).x;
  view.fromY = (sx, sy) => inversePoint(m, p.fromX(sx, sy), p.fromY(sx, sy)).y;
  view.rect = function (x, y, w, h, c, a = 1) {
    this.shade(x, y, x + w, y + h, (u, v, o) => {
      if (u >= x && u < x + w && v >= y && v < y + h) { o.c = c; o.a = a; }
    });
  };
  view.glow = function (x, y, r, c, k) { return p.glow.call(this, x, y, r * sc, c, k); };
  view.glowLine = function (x, y, u, v, r, c, k) { return p.glowLine.call(this, x, y, u, v, r * sc, c, k); };
  if (typeof p.glowRing === "function") {
    view.glowRing = function (x, y, R, r, c, k) { return p.glowRing.call(this, x, y, R * sc, r * sc, c, k); };
  }
  if (Math.abs(sc - 1) > 1e-9) {
    const cell = function (x, y, c, a, mode) {
      x = Math.floor(x); y = Math.floor(y);
      this.each(x, y, x + 1, y + 1, (u, v, sx, sy) => {
        if (u >= x && u < x + 1 && v >= y && v < y + 1) this[mode](sx, sy, c, a);
      });
    };
    view.dot = function (x, y, c, a = 1) { cell.call(this, x, y, c, a, "put"); };
    view.px = function (x, y, c) { cell.call(this, x, y, c, 1, "put"); };
    view.blend = function (x, y, c, a) { cell.call(this, x, y, c, a, "blendPx"); };
    view.light = function (x, y, c, k = 1) { cell.call(this, x, y, c, k, "add"); };
    view.line = function (x, y, u, v, c, a = 1) { this.beam(x, y, u, v, 1, c, a); };
  }
  return view;
}

/**
 * Define independent editable parts (`Parts · N` in the Workspace inspector).
 */
export function defineParts(list = [], config = {}) {
  const options = {}, controls = {}, defs = new Map(), groups = [];
  const usedIds = new Set(), usedGroups = new Set();
  const loop = config.loop === true;
  const duration = num(config.duration) && config.duration > 0 ? config.duration : 1.5;
  const defaultMove = clamp(Math.round(num(config.moveRange) ? config.moveRange : 96), 16, 400);

  (Array.isArray(list) ? list : []).slice(0, 24).forEach((raw, idx) => {
    if (!raw || typeof raw !== "object") return;
    let id = toCamelId(raw.id || raw.key || raw.group || raw.label || raw.name, idx + 1);
    while (usedIds.has(id)) id = `${id.slice(0, 17)}${idx + 1}`;
    usedIds.add(id);

    let group = cleanLabel(raw.group || raw.label || raw.name || humanizeKey(id), `Part ${idx + 1}`);
    if (usedGroups.has(group)) group = cleanLabel(`${group.slice(0, 20)} ${idx + 1}`, `Part ${idx + 1}`);
    usedGroups.add(group);
    groups.push(group);

    const add = (suffix, val, ctrl) => {
      const key = `${id}${suffix}`.slice(0, 38);
      options[key] = val;
      controls[key] = { group, ...ctrl };
      return key;
    };

    const onDef = raw.on === 0 || raw.on === false ? 0 : 1;
    const onKey = add("On", onDef, { label: "Show", min: 0, max: 1, step: 1 });

    let startKey = null;
    const startDef = round(clamp(num(raw.start ?? raw.t) ? (raw.start ?? raw.t) : 0, 0, 9.5), 3);
    if (raw.time !== false && raw.start !== false && raw.phase !== false) {
      const maxStart = loop
        ? round(clamp(duration, 0.2, 9.8), 2)
        : round(clamp(Math.max(startDef + 0.2, num(raw.maxStart ?? config.maxStart) ? (raw.maxStart ?? config.maxStart) : duration * 0.85), 0.1, 9.8), 2);
      startKey = add("Start", Math.min(maxStart, startDef), { label: loop ? "Phase" : "Start", min: 0, max: maxStart, step: 0.01 });
    }

    let xKey = null, yKey = null;
    const xDef = num(raw.x) ? clamp(Math.round(raw.x), -400, 400) : 0;
    const yDef = num(raw.y) ? clamp(Math.round(raw.y), -400, 400) : 0;
    if (raw.move !== false) {
      const rx = clamp(Math.round(num(raw.moveRange) ? raw.moveRange : defaultMove), 16, 400);
      xKey = add("X", xDef, { label: "Move X", min: Math.min(xDef, -rx), max: Math.max(xDef, rx), step: 1 });
      yKey = add("Y", yDef, { label: "Move Y", min: Math.min(yDef, -rx), max: Math.max(yDef, rx), step: 1 });
    }

    let scaleKey = null;
    const scaleDef = typeof raw.scale === "number" && Number.isFinite(raw.scale) ? clamp(round(raw.scale, 2), 0.25, 2.5) : 1;
    if (raw.scale !== false) {
      scaleKey = add("Scale", scaleDef, { label: "Scale", min: 0.25, max: 2.5, step: 0.05 });
    }

    let turnKey = null;
    const turnDef = typeof raw.turn === "number" && Number.isFinite(raw.turn) ? clamp(Math.round(raw.turn), -180, 180) : 0;
    if (raw.turn !== false) {
      turnKey = add("Turn", turnDef, { label: "Rotate", min: -180, max: 180, step: 5 });
    }

    const customKnobs = [];
    const rawKnobs = raw.knobs || raw.params;
    if (rawKnobs && typeof rawKnobs === "object" && !Array.isArray(rawKnobs)) {
      for (const [kName, spec] of Object.entries(rawKnobs).slice(0, 5)) {
        const cleanK = String(kName).replace(/[^a-zA-Z0-9]/g, "");
        if (!cleanK) continue;
        let val, lo, hi, lbl, st;
        if (Array.isArray(spec) && spec.length >= 3) {
          [val, lo, hi, lbl, st] = spec;
        } else if (spec && typeof spec === "object") {
          val = spec.value ?? spec.default ?? spec.initial;
          lo = spec.min;
          hi = spec.max;
          lbl = spec.label;
          st = spec.step;
        }
        if (![val, lo, hi].every(num) || lo >= hi) continue;
        lo = clamp(lo, -2000, 2000);
        hi = clamp(hi, -2000, 2000);
        if (lo >= hi) continue;
        const clampedVal = clamp(val, lo, hi);
        const step = num(st) && st > 0 && st <= hi - lo
          ? st
          : [clampedVal, lo, hi].every(Number.isInteger) && hi - lo >= 4 ? 1 : niceStep(hi - lo);
        const optKey = add(upperFirst(cleanK), round(clampedVal, 4), {
          label: cleanLabel(lbl || humanizeKey(cleanK), humanizeKey(cleanK)),
          min: round(lo, 4),
          max: round(hi, 4),
          step,
        });
        customKnobs.push({ prop: cleanK, optKey, def: round(clampedVal, 4), min: round(lo, 4), max: round(hi, 4) });
      }
    }

    const pivot = Array.isArray(raw.pivot) && raw.pivot.length === 2 && raw.pivot.every(num)
      ? [raw.pivot[0], raw.pivot[1]]
      : [0, 0];

    const entry = {
      id, group, pivot, loop, duration,
      onKey, onDef,
      startKey, startDef,
      xKey, xDef, yKey, yDef,
      scaleKey, scaleDef,
      turnKey, turnDef,
      customKnobs,
    };
    defs.set(id, entry);
    defs.set(id.toLowerCase(), entry);
    if (raw.id) defs.set(String(raw.id), entry);
    defs.set(group, entry);
  });

  function read(o = {}, id, t = 0) {
    const d = defs.get(id) || defs.get(String(id ?? "").toLowerCase());
    if (!d) return { on: true, x: 0, y: 0, scale: 1, turn: 0, angle: 0, start: 0, dt: 0, t, lt: t, pivot: [0, 0], knobs: {} };
    const on = (num(o?.[d.onKey]) ? o[d.onKey] : d.onDef) !== 0;
    const x = d.xKey && num(o?.[d.xKey]) ? o[d.xKey] : d.xDef;
    const y = d.yKey && num(o?.[d.yKey]) ? o[d.yKey] : d.yDef;
    const scale = d.scaleKey && num(o?.[d.scaleKey]) ? Math.max(0.05, o[d.scaleKey]) : d.scaleDef;
    const turn = d.turnKey && num(o?.[d.turnKey]) ? o[d.turnKey] : d.turnDef;
    const start = d.startKey && num(o?.[d.startKey]) ? o[d.startKey] : d.startDef;
    const dt = start - d.startDef;
    const shiftedT = d.loop
      ? (((t - dt) % d.duration) + d.duration) % d.duration
      : t - dt;
    const lt = d.loop ? shiftedT : t - start;
    const state = {
      on, x, y, scale, turn, angle: turn * D2R,
      start, dt, t: shiftedT, lt,
      pivot: d.pivot,
    };
    const knobs = {};
    for (const k of d.customKnobs) {
      const val = num(o?.[k.optKey]) ? clamp(o[k.optKey], k.min, k.max) : k.def;
      state[k.prop] = val;
      knobs[k.prop] = val;
    }
    state.knobs = knobs;
    return state;
  }

  function painter(p, stateOrOpts, id) {
    const st = typeof id === "string" ? read(stateOrOpts, id, 0) : stateOrOpts;
    return partPainter(p, st);
  }

  function draw(p, o, id, tOrFn, maybeFn) {
    const hasTime = typeof tOrFn === "number";
    const t = hasTime ? tOrFn : 0;
    const fn = hasTime ? maybeFn : tOrFn;
    if (typeof fn !== "function") return;
    const st = read(o, id, t);
    if (!st.on) return;
    if (!loop && hasTime && st.lt < -1e-9) return;
    fn(partPainter(p, st), st.lt, st);
  }

  Object.defineProperty(controls, Symbol.iterator, {
    enumerable: false,
    *value() {
      for (const [key, def] of Object.entries(controls)) yield { key, ...def };
    },
  });

  function knob(o = {}, id, key, fallback = undefined) {
    const st = read(o, id, 0);
    return key in st.knobs ? st.knobs[key] : (key in st ? st[key] : fallback);
  }

  return { options, controls, groups, read, knob, painter, draw };
}

const isColorList = (v) => Array.isArray(v) && v.length > 0 && v.every((c) => typeof c === "number" || /^#[0-9a-f]{3,8}$/i.test(c));

/**
 * Mount an imported preset library effect module
 * as a deterministic, retimable, transformable building block inside a custom or hybrid JS effect.
 * Works seamlessly inside `PARTS.draw(p, o, id, t, (vp, lt) => layer.draw(vp, lt, o))` for both
 * `export function draw(p, t, o)` and `export function create(o)` effects.
 *
 * `preset` supports:
 * - placement: `x`, `y`, `scale`, `turn` (deg), `flip` (boolean), `pivot` ([px, py])
 * - timing: `duration` (clip window s), `syncPeriod` (master loop period s — locks any loop asset to an integer harmonic of the outer loop with zero seam), `phase` (0..1 cycle offset), `fade` (smooth tail fade s), `speed` (rate multiplier),
 *   `ease` ((u: 0..1) => 0..1 time curve), `loop` (boolean)
 * - colors: `paletteKey` (option key on outer `o`, defaults to `"palette"`), `colorMap` ({ innerKey: outerKey })
 * - any preset option or sub-layer toggle/start from `mod.meta.options` (e.g. `shockOn: 1, beamOn: 0, shockStart: 0`)
 */
export function mountFx(mod, preset = {}) {
  if (!mod || typeof mod !== "object") throw new Error("mountFx requires an imported effect module.");
  const meta = mod.meta ?? {};
  const nativeDur = num(meta.duration) && meta.duration > 0 ? meta.duration : 1;
  const syncPeriod = num(preset.syncPeriod) && preset.syncPeriod > 0 ? preset.syncPeriod : null;
  const phaseOffset = num(preset.phase) ? (((preset.phase % 1) + 1) % 1) : 0;
  const isLoop = syncPeriod !== null ? true : (typeof preset.loop === "boolean" ? preset.loop : Boolean(meta.loop));
  const clipDur = syncPeriod !== null ? syncPeriod : (num(preset.duration) && preset.duration > 0 ? preset.duration : nativeDur);
  const fadeDur = !isLoop && num(preset.fade) && preset.fade > 0 ? Math.min(preset.fade, clipDur * 0.9) : 0;
  const harmonicCycles = syncPeriod !== null && nativeDur > 0 ? Math.max(1, Math.round(syncPeriod / nativeDur)) : 1;
  const speed = num(preset.speed) && preset.speed > 0 ? preset.speed : 1;
  const easeFn = typeof preset.ease === "function" ? preset.ease : null;
  const paletteKey = typeof preset.paletteKey === "string" && preset.paletteKey ? preset.paletteKey : "palette";
  const colorMap = preset.colorMap && typeof preset.colorMap === "object" ? preset.colorMap : null;
  const {
    x = 0, y = 0, scale = 1, turn = 0, flip = false, pivot = [0, 0],
    duration: _d, syncPeriod: _sp, phase: _ph, fade: _f, speed: _s, ease: _e, loop: _l, paletteKey: _pk, colorMap: _cm,
    ...moduleOverrides
  } = preset;
  const baseX = num(x) ? x : 0;
  const baseY = num(y) ? y : 0;
  const localTransform = { x: baseX, y: baseY, scale, turn, flip, pivot };

  let simImpl = null;
  let simElapsed = 0;
  let simSig = "";
  let resolvedCache = null;

  function buildOptions(outerOpts = {}) {
    const raw = { ...moduleOverrides };
    if (num(outerOpts?.seed) && raw.seed === undefined) raw.seed = outerOpts.seed;
    const mainRamp = isColorList(outerOpts?.[paletteKey]) ? outerOpts[paletteKey]
      : isColorList(outerOpts?.palette) ? outerOpts.palette : null;
    for (const [k, def] of Object.entries(meta.options ?? {})) {
      if (!isColorList(def)) continue;
      if (isColorList(moduleOverrides[k])) continue;
      const mappedKey = colorMap?.[k] || (k === "palette" ? paletteKey : k);
      if (isColorList(outerOpts?.[mappedKey])) raw[k] = outerOpts[mappedKey];
      else if (k === "palette" && mainRamp) raw[k] = mainRamp;
      else if (mainRamp && !colorMap?.[k]) raw[k] = mainRamp;
    }
    return resolveOptions(meta, raw);
  }

  function optionSignature(outerOpts = {}) {
    const seedVal = outerOpts?.seed ?? moduleOverrides.seed ?? 1;
    const ramp = outerOpts?.[paletteKey] ?? outerOpts?.palette;
    const rampKey = Array.isArray(ramp) ? ramp.join(",") : "";
    return `${seedVal}|${rampKey}`;
  }

  function mapTime(lt) {
    if (!isLoop && (lt < -1e-9 || lt >= clipDur - 1e-9)) return null;
    if (syncPeriod !== null && syncPeriod > 0) {
      const u = (((lt / syncPeriod) + phaseOffset) % 1 + 1) % 1;
      const cu = easeFn ? clamp(easeFn(u), 0, 1) : ((u * harmonicCycles * speed) % 1);
      return cu * nativeDur;
    }
    let tLocal = isLoop ? ((((lt + phaseOffset * clipDur) % clipDur) + clipDur) % clipDur) : Math.max(0, lt);
    if (easeFn) {
      const u = clamp(tLocal / clipDur, 0, 1);
      tLocal = clamp(easeFn(u), 0, 1) * nativeDur;
    } else {
      tLocal = tLocal * speed;
      if (isLoop && nativeDur > 0) tLocal = tLocal % nativeDur;
    }
    return tLocal;
  }

  function prepare(lt, outerOpts = {}) {
    const mt = mapTime(lt);
    if (mt === null) return null;
    const sig = optionSignature(outerOpts);
    if (!resolvedCache || sig !== simSig) {
      resolvedCache = buildOptions(outerOpts);
    }
    if (mod.create) {
      if (!simImpl || sig !== simSig || mt < simElapsed - 1e-6) {
        simSig = sig;
        simImpl = mod.create(resolvedCache);
        simElapsed = 0;
        // Pre-warm one full native cycle on looping simulations so steady-state particles exist at t = 0 without seam pop-in.
        if (isLoop && nativeDur > 0 && typeof simImpl.update === "function") {
          const warmSteps = Math.min(240, Math.max(12, Math.ceil(nativeDur * 60)));
          const warmDt = nativeDur / warmSteps;
          for (let i = 0; i < warmSteps; i++) simImpl.update(warmDt, resolvedCache);
        }
      }
      const dt = mt - simElapsed;
      if (dt > 1e-9 && typeof simImpl.update === "function") {
        const steps = Math.min(480, Math.max(1, Math.ceil(dt * 120 - 1e-9)));
        const stepDt = dt / steps;
        for (let i = 0; i < steps; i++) simImpl.update(stepDt, resolvedCache);
      }
      simElapsed = mt;
    } else {
      simSig = sig;
    }
    const fadeMul = !isLoop && fadeDur > 0 && lt > clipDur - fadeDur
      ? clamp((clipDur - lt) / fadeDur, 0, 1)
      : 1;
    return { mt, opts: resolvedCache, impl: mod.create ? simImpl : mod, fadeMul };
  }

  function withPainter(vp, fadeMul, frameTransform, fn) {
    const activeTransform = frameTransform && typeof frameTransform === "object"
      ? {
          x: num(frameTransform.x) ? baseX + frameTransform.x : localTransform.x,
          y: num(frameTransform.y) ? baseY + frameTransform.y : localTransform.y,
          scale: num(frameTransform.scale) ? frameTransform.scale : localTransform.scale,
          turn: num(frameTransform.turn) ? frameTransform.turn : localTransform.turn,
          flip: typeof frameTransform.flip === "boolean" ? frameTransform.flip : localTransform.flip,
          pivot: Array.isArray(frameTransform.pivot) ? frameTransform.pivot : localTransform.pivot,
        }
      : localTransform;
    const tp = partPainter(vp, activeTransform);
    if (fadeMul >= 0.999) {
      fn(tp);
      return;
    }
    const prevFade = tp.fade ?? 1;
    tp.fade = prevFade * fadeMul;
    try { fn(tp); } finally { tp.fade = prevFade; }
  }

  return {
    meta,
    get x() { return localTransform.x; },
    set x(v) { if (num(v)) localTransform.x = v; },
    get y() { return localTransform.y; },
    set y(v) { if (num(v)) localTransform.y = v; },
    get scale() { return localTransform.scale; },
    set scale(v) { if (num(v)) localTransform.scale = v; },
    get turn() { return localTransform.turn; },
    set turn(v) { if (num(v)) localTransform.turn = v; },
    get flip() { return localTransform.flip; },
    set flip(v) { localTransform.flip = Boolean(v); },
    get pivot() { return localTransform.pivot; },
    set pivot(v) { if (Array.isArray(v) && v.length === 2) localTransform.pivot = v; },
    drawBack(vp, lt, outerOpts = {}, frameTransform = null) {
      const state = prepare(lt, outerOpts);
      if (!state || typeof state.impl?.drawBack !== "function") return;
      withPainter(vp, state.fadeMul, frameTransform, (tp) => state.impl.drawBack(tp, state.mt, state.opts));
    },
    draw(vp, lt, outerOpts = {}, frameTransform = null) {
      const state = prepare(lt, outerOpts);
      if (!state || typeof state.impl?.draw !== "function") return;
      withPainter(vp, state.fadeMul, frameTransform, (tp) => state.impl.draw(tp, state.mt, state.opts));
    },
    render(vp, lt, outerOpts = {}, frameTransform = null) {
      const state = prepare(lt, outerOpts);
      if (!state) return;
      withPainter(vp, state.fadeMul, frameTransform, (tp) => {
        state.impl?.drawBack?.(tp, state.mt, state.opts);
        state.impl?.draw?.(tp, state.mt, state.opts);
      });
    },
  };
}
