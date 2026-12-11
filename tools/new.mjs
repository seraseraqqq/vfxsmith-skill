#!/usr/bin/env node
// Scaffold a new compliant zero-dither, defineParts, top-level-exported pixel VFX + skeletal action binding.
//
// Usage:
//   node tools/new.mjs my-effects/frost-wave
//   node tools/new.mjs my-effects/aura-ring --loop

import { mkdirSync, writeFileSync, existsSync } from "node:fs";
import { resolve, dirname, basename } from "node:path";
import { fileURLToPath } from "node:url";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const isLoop = args.includes("--loop");
const target = args.find((a) => !a.startsWith("--"));

if (!target) {
  console.error("Usage: node tools/new.mjs <path/slug> [--loop]");
  process.exit(1);
}

const rel = target.endsWith(".js") ? target : `${target}.js`;
const abs = resolve(ROOT, rel);
if (existsSync(abs)) {
  console.error(`File already exists: ${abs}`);
  process.exit(1);
}

const slug = basename(rel, ".js");
const title = slug
  .split(/[-_]+/)
  .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
  .join(" ");

const depth = rel.replace(/\\/g, "/").split("/").length - 1;
const runtimeRel = `${"../".repeat(depth || 1)}runtime/index.js`;

const template = `// ${title} — modular pixel VFX scaffold (zero Bayer dither, defineParts, exported components, skeletal action binding).

import {
  defineParts,
  fit,
  clamp,
  easeOut,
  easeIn,
  Rng,
  TAU,
  synthesizeActionForVfx,
} from "${runtimeRel}";

const PARTS = defineParts(
  [
    { id: "core", group: "Core Burst", pivot: [0, -18], start: 0 },
    { id: "sparks", group: "Trail Sparks", pivot: [0, -18], start: 0.04 },
  ],
  { loop: ${isLoop ? "true" : "false"}, duration: ${isLoop ? "1.0" : "0.52"} },
);

export const meta = {
  name: "${title}",
  desc: "Modular pixel VFX with zero checkerboard fade, independent Parts editing, and skeletal action binding.",
  tags: ["custom", "elemental", "${isLoop ? "loop" : "one-shot"}"],
  size: [128, 96],
  origin: [64, 78],
  duration: ${isLoop ? "1.0" : "0.52"},
  beats: [0.12],
  loop: ${isLoop ? "true" : "false"},
  fps: 30,
  bg: "ground",
  actor: 2,
  options: {
    seed: 1,
    palette: ["#10182a", "#1f4278", "#3a86d6", "#74cdf7", "#cbf5ff", "#ffffff"],
    ...PARTS.options,
  },
  controls: {
    palette: { label: "Palette" },
    ...PARTS.controls,
  },
};

// Stepped pixel core ring that contracts cleanly to zero thickness without Bayer alpha dithering.
export function drawCoreRing(p, x, y, maxR, u, C) {
  if (u <= 0 || u >= 1) return;
  const open = easeOut(clamp(u / 0.3, 0, 1));
  const close = u > 0.65 ? 1 - easeIn((u - 0.65) / 0.35) : 1;
  const r = maxR * open;
  if (close <= 0.05 || r < 1) return;
  const segs = 28;
  for (let i = 0; i < segs; i++) {
    if (u > 0.72 && (i % 2 === 0)) continue;
    const a = (i / segs) * TAU;
    const px = x + Math.cos(a) * r;
    const py = y + Math.sin(a) * r;
    p.dot(px, py + 1, 1.2 * close, C[0]);
    p.dot(px, py, 1.2 * close, u < 0.35 ? C[5] : C[3]);
  }
  p.glow(x, y, r * 0.9, C[3], 0.36 * close);
}

// Deterministic cooling sparks radiating from the core.
export function drawCoreSparks(p, x, y, u, seed, C) {
  if (u <= 0 || u >= 1) return;
  const R = new Rng(seed + 19);
  for (let i = 0; i < 16; i++) {
    const ang = (i / 16) * TAU + R.range(-0.2, 0.2);
    const t0 = R.range(0, 0.25);
    const life = R.range(0.35, 0.72);
    const lu = (u - t0) / life;
    if (lu <= 0 || lu >= 1) continue;
    const d = easeOut(lu) * R.range(12, 32);
    const px = x + Math.cos(ang) * d;
    const py = y + Math.sin(ang) * d + lu * lu * 8;
    const ci = lu < 0.25 ? 5 : lu < 0.6 ? 3 : 1;
    p.dot(px, py, lu < 0.35 ? 1.2 : 0.75, C[ci]);
  }
}

export function draw(p, t, o) {
  const C = fit(o.palette, 6);
  const D = meta.duration;
  PARTS.draw(p, o, "core", t, (vp, lt) => {
    const u = meta.loop ? (lt % D) / D : lt / (D * 0.85);
    drawCoreRing(vp, 0, -18, 22, u, C);
  });
  PARTS.draw(p, o, "sparks", t, (vp, lt) => {
    const u = meta.loop ? (lt % D) / D : lt / (D * 0.96);
    drawCoreSparks(vp, 0, -18, u, o.seed ?? 1, C);
  });
}

export const act = synthesizeActionForVfx({ meta }, { action: "slash_horiz", weapon: "sword", step: 10 });
`;

mkdirSync(dirname(abs), { recursive: true });
writeFileSync(abs, template);
console.log(`Created ${rel}`);
console.log(`Next:\n  node tools/check.mjs ${rel}\n  node tools/render.mjs ${rel} --act --sheet --contact`);
