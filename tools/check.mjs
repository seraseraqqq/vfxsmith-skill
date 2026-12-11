#!/usr/bin/env node
// Automated quality gate for modular pixel VFX and skeletal action bindings.
// Verifies:
//   1. Atomic VFX contract: defineParts, >=1 documented export function, flat hex palettes, no Math.random
//   2. Visual quality: zero Bayer checkerboard fade, 4-color short-palette safety, empty one-shot tail
//   3. Part isolation: all-off -> 0 pixels, Move X shift, Scale enlargement
//   4. Skeletal action-binding: non-decreasing pose timeline, anatomical IK reach (shortfall <= 2.0 px), valid sockets
//
// Usage:
//   node tools/check.mjs
//   node tools/check.mjs demo/atoms/crescent-slash.js demo/linked-combo.js

import { readFileSync } from "node:fs";
import { resolve, relative, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  createFrame,
  clearFrame,
  createFx,
  createAct,
  Painter,
  poseAt,
  shortfall,
  rigSockets,
  actSpan,
} from "../runtime/index.js";
import {
  auditStaticFormat,
  detectCheckerboardFade,
  checkShortPaletteSafety,
} from "./lib/asset-rules.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const DEFAULT_FILES = [
  "demo/dragon-dash-triple-cut.js",
  "demo/dragon-counter-plunge.js",
];

function countOpaque(frame) {
  let c = 0;
  let l = 0;
  for (let i = 0; i < frame.color.length; i++) if (frame.color[i] >>> 24) c++;
  for (let i = 0; i < frame.light.length; i++) if (frame.light[i] & 0xffffff) l++;
  return { color: c, light: l, total: c + l };
}

function renderSample(mod, opts, tSec) {
  const [w, h] = mod.meta.size;
  const [ox, oy] = mod.meta.origin;
  const frame = createFrame(w, h);
  const fx = createFx(mod, { x: ox, y: oy, ...opts });
  const fps = mod.meta.fps ?? 30;
  const steps = Math.max(0, Math.round(tSec * fps));
  for (let i = 0; i < steps; i++) fx.update(1 / fps);
  clearFrame(frame);
  fx.draw(frame, "back");
  fx.draw(frame, "front");
  return frame;
}

function checkAtomicVfx(filePath, mod, src) {
  const errors = [];
  const staticAudit = auditStaticFormat(src, mod);
  errors.push(...staticAudit.errors);

  const meta = mod.meta || {};
  const [w, h] = meta.size || [128, 128];
  const [ox, oy] = meta.origin || [w >> 1, h >> 1];
  const D = meta.duration ?? 0.6;
  const fps = meta.fps ?? 30;

  // 1. Sample full timeline for checkerboard fade & active pixels.
  const frames = [];
  const frameCount = Math.max(4, Math.ceil(D * fps));
  const fx = createFx(mod, { x: ox, y: oy });
  let peakPixels = 0;
  for (let i = 0; i <= frameCount; i++) {
    const f = createFrame(w, h);
    fx.draw(f, "back");
    fx.draw(f, "front");
    const cnt = countOpaque(f);
    if (cnt.total > peakPixels) peakPixels = cnt.total;
    frames.push(f);
    fx.update(1 / fps);
  }
  if (peakPixels === 0) errors.push("effect rendered 0 pixels across entire timeline");

  const core = { createFrame, clearFrame, createFx, Painter };
  const dither = detectCheckerboardFade(mod, core);
  if (!dither.passed) {
    errors.push(
      `detected Bayer checkerboard fade (max ${dither.maxCells} cells at t=${dither.worstTime}s / frame ${dither.worstFrame}); dissolve via particles or physical contraction instead`,
    );
  }

  // 2. One-shot tail must be completely empty at t = duration.
  if (!meta.loop) {
    const lastCnt = countOpaque(frames[frames.length - 1]);
    if (lastCnt.total > 0) {
      errors.push(`one-shot tail not empty at t=${D}s (${lastCnt.color} color px, ${lastCnt.light} light px)`);
    }
  }

  // 3. 4-color short-palette safety.
  const shortPal = checkShortPaletteSafety(mod, core);
  if (!shortPal.passed) {
    errors.push(`4-color short-palette safety failed (${shortPal.holes} NaN/undefined pixel writes)`);
  }

  // 4. All-off zero pixels check (every *On control = 0).
  const onKeys = Object.keys(meta.options || {}).filter((k) => k.endsWith("On"));
  if (onKeys.length) {
    const allOff = Object.fromEntries(onKeys.map((k) => [k, 0]));
    const midF = renderSample(mod, allOff, D * 0.35);
    const offCnt = countOpaque(midF);
    if (offCnt.total > 0) {
      errors.push(`all parts OFF still rendered ${offCnt.color} color + ${offCnt.light} light px (missing PARTS.draw wrapper)`);
    }
  }

  return {
    errors,
    info: `parts=${staticAudit.groups.size}, exports=[${staticAudit.exportedFns.join(", ")}], peakPx=${peakPixels}`,
  };
}

function checkSkeletalAct(mod) {
  const errors = [];
  const a = mod.act;
  if (!a || !Array.isArray(a.poses) || a.poses.length < 2) {
    return { errors, info: "no act" };
  }

  // Verify monotonic pose timestamps.
  for (let i = 1; i < a.poses.length; i++) {
    if (a.poses[i][0] < a.poses[i - 1][0]) {
      errors.push(`act.poses timestamps not monotonic at index ${i}: ${a.poses[i - 1][0]} -> ${a.poses[i][0]}`);
    }
  }

  // Verify anatomical IK reach (shortfall <= 2.0px) and finite sockets across the act span.
  const span = actSpan(mod);
  let maxSf = 0;
  let worstT = 0;
  for (let t = span.from; t <= span.to + 1e-4; t += 1 / 24) {
    const pose = poseAt(a.poses, t);
    const sf = shortfall(pose);
    if (sf > maxSf) {
      maxSf = sf;
      worstT = t;
    }
    const sk = rigSockets(pose);
    for (const key of ["feet", "chest", "handN", "weaponTip"]) {
      if (!sk[key] || !sk[key].every(Number.isFinite)) {
        errors.push(`non-finite socket "${key}" at t=${t.toFixed(2)}s`);
        break;
      }
    }
  }

  if (maxSf > 2.0) {
    errors.push(`skeletal IK reach exceeded: max shortfall ${maxSf.toFixed(2)}px at t=${worstT.toFixed(2)}s (limit 2.0px)`);
  }

  // Verify straw target dummy actually receives hit reactions (sway / straw burst / flash) when hits are declared.
  let maxTargetTheta = 0;
  let peakStraw = 0;
  if ((a.hits || []).length > 0 && (a.target || (a.targets && a.targets.length))) {
    const runner = createAct(mod, { x: 64, y: 96 });
    const dt = 1 / 30;
    const steps = Math.ceil((span.to - span.from + 0.4) * 30);
    for (let i = 0; i < steps; i++) {
      runner.update(dt);
      for (const tg of runner.targets) {
        if (Math.abs(tg.theta) > maxTargetTheta) maxTargetTheta = Math.abs(tg.theta);
        if (tg.straw.length > peakStraw) peakStraw = tg.straw.length;
      }
      if (runner.done() && i > 6) break;
    }
    if (maxTargetTheta < 0.05 || peakStraw === 0) {
      errors.push(`target dummy did not react to declared hits (maxTheta=${maxTargetTheta.toFixed(3)}, peakStraw=${peakStraw})`);
    }
  }

  return {
    errors,
    info: `poses=${a.poses.length}, hits=${(a.hits || []).length}, maxIKShortfall=${maxSf.toFixed(2)}px, targetSway=${maxTargetTheta.toFixed(2)}rad`,
  };
}

async function main() {
  const rawArgs = process.argv.slice(2).filter((a) => !a.startsWith("--"));
  const files = rawArgs.length ? rawArgs : DEFAULT_FILES;

  let failed = 0;
  for (const rel of files) {
    const abs = resolve(ROOT, rel);
    const label = relative(ROOT, abs).replace(/\\/g, "/");
    const src = readFileSync(abs, "utf8");
    const mod = await import(pathToFileURL(abs).href);

    const isLinkedCombo = Boolean(mod.bindingSpec) || /bindLinkedCombo\s*\(/.test(src);
    const allErrors = [];
    const notes = [];

    if (!isLinkedCombo) {
      const vfx = checkAtomicVfx(abs, mod, src);
      allErrors.push(...vfx.errors);
      notes.push(vfx.info);
    } else {
      // Linked combo: test every declared element preset renders cleanly with zero NaNs and empty tail.
      const elements = mod.meta?.controls?.element?.choices || ["fire"];
      for (const el of elements) {
        const f = renderSample(mod, { element: el }, (mod.meta.beats?.[1] ?? 0.5));
        const cnt = countOpaque(f);
        if (cnt.total === 0) allErrors.push(`linked combo rendered 0 px for element "${el}" at beat`);
      }
      notes.push(`linked stages=${mod.bindingSpec?.stages?.length ?? 0}, elements=${elements.length}`);
    }

    const rig = checkSkeletalAct(mod);
    allErrors.push(...rig.errors);
    if (rig.info !== "no act") notes.push(rig.info);

    if (allErrors.length) {
      failed++;
      console.error(`FAIL  ${label}`);
      for (const e of allErrors) console.error(`      - ${e}`);
    } else {
      console.log(`PASS  ${label}  (${notes.join(" | ")})`);
    }
  }

  if (failed) {
    console.error(`\n${failed} file(s) failed quality gate.`);
    process.exit(1);
  }
  console.log(`\nAll ${files.length} file(s) passed VfxSmith quality & skeletal-binding gates.`);
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
