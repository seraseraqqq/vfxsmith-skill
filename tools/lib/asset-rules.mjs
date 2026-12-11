// Shared static & runtime validation rules for VfxSmith modular assets.
// Enforces docs/ASSET-AUTHORING-SPEC.md:
//   1. Quality & Style: high-quality pixel 2D game-style VFX, zero Bayer checkerboard fade (must dissolve via particles or physical/content behavior).
//   2. Format & Decomposability: top-level documented `export function` components, `defineParts` per-part
//      independent editing, flat "#rrggbb" palettes, 4-color short-palette safety, zero-pixel all-off,
//      auto-grow on Move X / Scale, and phase-shifted seamless loops.

export const LIFECYCLE_EXPORTS = new Set(["create", "draw", "drawBack", "actorAlpha"]);

const HEX_COLOR_RE = /^#[0-9a-f]{3,8}$/i;
const ASCII_GROUP_RE = /^[\x20-\x7e]{1,24}$/;

/**
 * Inspect source text for top-level reusable `export function` components and their comments.
 * Returns `{ exportedFns, errors }`.
 */
export function auditExportedComponents(src) {
  const errors = [];
  const exportedFns = [];
  const fnRe = /^export\s+function\s+([A-Za-z0-9_$]+)\s*\(/gm;

  for (const m of src.matchAll(fnRe)) {
    const fnName = m[1];
    if (LIFECYCLE_EXPORTS.has(fnName)) continue;
    exportedFns.push(fnName);

    if (fnName.startsWith("_")) {
      errors.push(`exported component ${fnName} must not start with "_"`);
    }

    const idx = m.index ?? src.indexOf(m[0]);
    const before = src.slice(Math.max(0, idx - 260), idx);
    const hasLineComment = /\/\/[^\n]+\r?\n[ \t]*$/.test(before);
    const hasBlockComment = /\*\/[ \t]*\r?\n[ \t]*$/.test(before) || /\*\/[ \t]*$/.test(before);
    if (!hasLineComment && !hasBlockComment) {
      errors.push(`exported component ${fnName} is missing a descriptive comment directly above it`);
    }
  }

  if (exportedFns.length < 1) {
    errors.push(
      "must export at least 1 top-level reusable component function (`export function ...`) for downstream decomposition & reassembly",
    );
  }

  return { exportedFns, errors };
}

/**
 * Audit static format contract on source text + imported module (`meta`, `controls`, `options`).
 * Returns `{ groups, exportedFns, errors }`.
 */
export function auditStaticFormat(src, mod) {
  const errors = [];
  const meta = mod?.meta || {};
  const controls = meta.controls || {};
  const options = meta.options || {};

  if (!/\bdefineParts\s*\(/.test(src)) {
    errors.push("missing defineParts(...) for per-part independent editing");
  }
  if ("part" in controls) {
    errors.push("legacy controls.part dropdown is forbidden; use defineParts(...) instead");
  }
  if (/\bMath\.random\s*\(/.test(src)) {
    errors.push("uses Math.random(); use seeded Rng / deterministic hash instead");
  }

  // Grouped Parts validation
  const groups = new Map();
  for (const [k, spec] of Object.entries(controls)) {
    if (spec && typeof spec === "object" && spec.group) {
      if (!groups.has(spec.group)) groups.set(spec.group, []);
      groups.get(spec.group).push({ key: k, ...spec });
    }
  }

  if (groups.size < 2) {
    errors.push(`expected >= 2 Parts groups in meta.controls, got ${groups.size}`);
  }
  if (groups.size > 16) {
    errors.push(`too many Parts groups (${groups.size}); keep <= 16 (recommended 2..10)`);
  }
  for (const groupName of groups.keys()) {
    if (!ASCII_GROUP_RE.test(groupName)) {
      errors.push(`Part group "${groupName}" must be ASCII English and <= 24 characters`);
    }
  }

  // Palette & options structure validation
  if (options.colors && typeof options.colors === "object" && !Array.isArray(options.colors)) {
    errors.push("palettes must be flat top-level meta.options keys, not nested under options.colors");
  }
  for (const [key, val] of Object.entries(options)) {
    if (!Array.isArray(val) || val.length === 0) continue;
    const looksLikePalette =
      key === "palette" ||
      val.some((v) => typeof v === "string" && HEX_COLOR_RE.test(v)) ||
      (val.length >= 3 && val.every((v) => typeof v === "number" && Number.isInteger(v) && v >= 0 && v <= 0xffffffff));
    if (looksLikePalette) {
      const hasNonHex = val.some((v) => typeof v !== "string" || !HEX_COLOR_RE.test(v));
      if (hasNonHex) {
        errors.push(`meta.options.${key} must be an array of "#rrggbb" hex strings (no numeric 0x... colors)`);
      }
    }
  }

  // Exported sub-component helpers
  const comp = auditExportedComponents(src);
  errors.push(...comp.errors);

  return { groups, exportedFns: comp.exportedFns, errors };
}

/**
 * Count 3x3 diagonal checkerboard dither cells in a rendered frame's `color` buffer.
 * A classic 50% Bayer ordered dither pattern lights (x,y) and its 4 diagonal neighbors
 * while leaving all 4 cardinal neighbors transparent (alpha === 0).
 */
export function countCheckerboardCells(frame) {
  const { w, h, color } = frame;
  let cells = 0;
  for (let y = 1; y < h - 1; y++) {
    const row = y * w;
    for (let x = 1; x < w - 1; x++) {
      const i = row + x;
      if ((color[i] >>> 24) > 0) {
        if (
          (color[i - w] >>> 24) === 0 &&
          (color[i + w] >>> 24) === 0 &&
          (color[i - 1] >>> 24) === 0 &&
          (color[i + 1] >>> 24) === 0 &&
          (color[i - w - 1] >>> 24) > 0 &&
          (color[i - w + 1] >>> 24) > 0 &&
          (color[i + w - 1] >>> 24) > 0 &&
          (color[i + w + 1] >>> 24) > 0
        ) {
          cells++;
        }
      }
    }
  }
  return cells;
}

/**
 * Sample an effect across its lifecycle and return the maximum checkerboard cell count
 * and the time of the worst frame.
 */
export function detectCheckerboardFade(mod, core, { maxAllowed = 4 } = {}) {
  const { createFrame, clearFrame, createFx } = core;
  const meta = mod.meta || {};
  const [w, h] = meta.size || [128, 128];
  const [ox, oy] = meta.origin || [w >> 1, h >> 1];
  const fps = meta.fps || 30;
  const duration = meta.duration || 1;
  const totalFrames = Math.max(4, Math.round(duration * fps));
  const frame = createFrame(w, h, -ox, -oy);
  const fx = createFx(mod, { x: 0, y: 0, seed: meta.options?.seed ?? 1 });

  let maxCells = 0;
  let worstFrame = 0;
  for (let f = 0; f < totalFrames; f++) {
    if (f) fx.update(1 / fps);
    clearFrame(frame);
    fx.draw(frame);
    const cells = countCheckerboardCells(frame);
    if (cells > maxCells) {
      maxCells = cells;
      worstFrame = f;
    }
  }

  return {
    maxCells,
    worstFrame,
    worstTime: Number((worstFrame / fps).toFixed(3)),
    passed: maxCells <= maxAllowed,
  };
}

/**
 * Verify that passing a 4-color short palette leaves zero undefined/NaN pixel writes,
 * covering BOTH stateless (`draw`) and stateful (`create`) effects.
 */
export function checkShortPaletteSafety(mod, core) {
  const { createFrame, clearFrame, createFx, Painter } = core;
  const meta = mod.meta || {};
  const [w, h] = meta.size || [128, 128];
  const [ox, oy] = meta.origin || [w >> 1, h >> 1];
  const fps = meta.fps || 30;
  const duration = meta.duration || 1;
  const frame = createFrame(w, h);
  const shortPalette = ["#141024", "#5a3c8c", "#c8a0f0", "#ffffff"];

  let holes = 0;
  const origPut = Painter.prototype.put;
  const origBlendPx = Painter.prototype.blendPx;
  Painter.prototype.put = function (sx, sy, c, a) {
    if (c !== 0 && (typeof c !== "number" || c !== c)) holes++;
    return origPut.call(this, sx, sy, c, a);
  };
  Painter.prototype.blendPx = function (sx, sy, c, a) {
    if (c !== 0 && (typeof c !== "number" || c !== c)) holes++;
    return origBlendPx.call(this, sx, sy, c, a);
  };

  try {
    const fx = createFx(mod, {
      x: ox,
      y: oy,
      seed: meta.options?.seed ?? 1,
      palette: shortPalette,
    });
    const steps = 10;
    const dt = (duration * (meta.loop ? 0.99 : 1)) / steps;
    for (let i = 0; i <= steps; i++) {
      if (i) fx.update(dt);
      clearFrame(frame);
      fx.draw(frame);
    }
  } finally {
    Painter.prototype.put = origPut;
    Painter.prototype.blendPx = origBlendPx;
  }

  return { holes, passed: holes === 0 };
}
