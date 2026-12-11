#!/usr/bin/env node
// Deterministic pixel VFX & skeletal choreography renderer (zero npm dependencies).
// Outputs:
//   --sheet       Transparent PNG sprite sheet + Aseprite-compatible JSON metadata
//   --separate    Separated Base Color PNG + Additive Emission PNG sheets
//   --contact     Visual-review contact sheet (2x crisp nearest-neighbor pixel grid)
//   --act         Render with the bound 3D-to-pixel IK skeletal character & target
//   --rig-json    Export engine-ready skeletal sockets, beats, and hit-stops (rig-binding.json)
//   --gif         Optional animated GIF (uses ffmpeg if installed)
//   --element X   Override element preset (fire | ice | lightning | void)
//   --out DIR     Output directory (default: dist/<slug>)
//
// Usage:
//   node tools/render.mjs demo/linked-combo.js --act --sheet --contact --rig-json
//   node tools/render.mjs demo/atoms/crescent-slash.js --sheet --separate --contact
//   node tools/render.mjs --all-demo

import { mkdirSync, writeFileSync, rmSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { resolve, basename, dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import {
  createFrame,
  clearFrame,
  createFx,
  composite,
  createAct,
  actBounds,
  actSpan,
  backdrop,
  exportRigBinding,
} from "../runtime/index.js";
import { encodePNG } from "./lib/png.mjs";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "..");

function parseArgs(argv) {
  const flags = {
    sheet: false,
    separate: false,
    contact: false,
    act: false,
    rigJson: false,
    gif: false,
    allDemo: false,
    scale: 2,
    element: null,
    out: null,
    files: [],
  };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--sheet") flags.sheet = true;
    else if (a === "--separate") flags.separate = true;
    else if (a === "--contact") flags.contact = true;
    else if (a === "--act") flags.act = true;
    else if (a === "--rig-json") flags.rigJson = true;
    else if (a === "--gif") flags.gif = true;
    else if (a === "--all-demo") flags.allDemo = true;
    else if (a === "--element" && argv[i + 1]) flags.element = argv[++i];
    else if (a === "--scale" && argv[i + 1]) flags.scale = Math.max(1, Number(argv[++i]) || 2);
    else if (a === "--out" && argv[i + 1]) flags.out = argv[++i];
    else if (!a.startsWith("--")) flags.files.push(a);
  }
  if (!flags.sheet && !flags.separate && !flags.contact && !flags.rigJson && !flags.gif) {
    flags.sheet = true;
    flags.contact = true;
  }
  return flags;
}

function unpackFrameRGBA(frame, mode = "composite", bg = null) {
  const { w, h } = frame;
  const rgba = new Uint8ClampedArray(w * h * 4);
  if (mode === "composite") {
    composite(frame, rgba, bg);
    return rgba;
  }
  const src = mode === "emission" ? frame.light : frame.color;
  for (let i = 0; i < src.length; i++) {
    const c = src[i];
    const r = c & 255;
    const g = (c >>> 8) & 255;
    const b = (c >>> 16) & 255;
    const a = mode === "emission" ? Math.max(r, g, b) > 0 ? 255 : 0 : c >>> 24;
    const j = i * 4;
    rgba[j] = r;
    rgba[j + 1] = g;
    rgba[j + 2] = b;
    rgba[j + 3] = a;
  }
  return rgba;
}

function blitGrid(framesRgba, fw, fh, cols, scale = 1, gap = 0, bgRgba = [0, 0, 0, 0]) {
  const rows = Math.ceil(framesRgba.length / cols);
  const cw = fw * scale;
  const ch = fh * scale;
  const W = cols * cw + Math.max(0, cols - 1) * gap;
  const H = rows * ch + Math.max(0, rows - 1) * gap;
  const out = new Uint8ClampedArray(W * H * 4);
  if (bgRgba[3] > 0) {
    for (let i = 0; i < W * H; i++) {
      out[i * 4] = bgRgba[0];
      out[i * 4 + 1] = bgRgba[1];
      out[i * 4 + 2] = bgRgba[2];
      out[i * 4 + 3] = bgRgba[3];
    }
  }
  for (let idx = 0; idx < framesRgba.length; idx++) {
    const col = idx % cols;
    const row = (idx / cols) | 0;
    const ox = col * (cw + gap);
    const oy = row * (ch + gap);
    const src = framesRgba[idx];
    for (let y = 0; y < fh; y++) {
      for (let x = 0; x < fw; x++) {
        const si = (y * fw + x) * 4;
        const r = src[si], g = src[si + 1], b = src[si + 2], a = src[si + 3];
        if (a === 0 && bgRgba[3] === 0) continue;
        for (let sy = 0; sy < scale; sy++) {
          for (let sx = 0; sx < scale; sx++) {
            const di = ((oy + y * scale + sy) * W + (ox + x * scale + sx)) * 4;
            out[di] = r;
            out[di + 1] = g;
            out[di + 2] = b;
            out[di + 3] = a;
          }
        }
      }
    }
  }
  return { w: W, h: H, rgba: out, cols, rows };
}

function captureFrames(mod, { useAct, element }) {
  const meta = mod.meta;
  const fps = meta.fps ?? 30;
  const opts = { ...(element ? { element } : {}) };

  let w = meta.size[0];
  let h = meta.size[1];
  let ox = meta.origin[0];
  let oy = meta.origin[1];
  let frames = [];

  if (useAct && mod.act) {
    const b = actBounds(mod);
    const pad = 8;
    w = Math.max(meta.size[0], Math.ceil(b.x1 - b.x0) + pad * 2);
    h = Math.max(meta.size[1], Math.ceil(b.y1 - b.y0) + pad * 2);
    ox = Math.round(-b.x0 + pad);
    oy = Math.round(-b.y0 + pad);
    const span = actSpan(mod);
    const runner = createAct(mod, { x: ox, y: oy, ...opts });
    const maxSteps = Math.ceil((span.to - span.from + 0.6) * fps);
    for (let i = 0; i < maxSteps; i++) {
      const f = createFrame(w, h);
      const [sx, sy] = runner.shake;
      f.ox = -sx;
      f.oy = -sy;
      runner.draw(f);
      frames.push(f);
      runner.update(1 / fps);
      if (runner.done() && i > 6) break;
    }
  } else {
    const D = meta.duration ?? 0.6;
    const total = Math.max(1, Math.round(D * fps));
    const fx = createFx(mod, { x: ox, y: oy, ...opts });
    for (let i = 0; i < total; i++) {
      const f = createFrame(w, h);
      clearFrame(f);
      fx.draw(f, "back");
      fx.draw(f, "front");
      frames.push(f);
      fx.update(1 / fps);
    }
  }

  return { frames, w, h, ox, oy, fps };
}

function buildAsepriteJson(slug, w, h, count, cols, fps, ox, oy, meta) {
  const durMs = Math.round(1000 / fps);
  const frames = {};
  for (let i = 0; i < count; i++) {
    const col = i % cols;
    const row = (i / cols) | 0;
    frames[`${slug}_${String(i).padStart(3, "0")}.png`] = {
      frame: { x: col * w, y: row * h, w, h },
      rotated: false,
      trimmed: false,
      spriteSourceSize: { x: 0, y: 0, w, h },
      sourceSize: { w, h },
      duration: durMs,
    };
  }
  return {
    frames,
    meta: {
      app: "https://vfxsmith.com",
      format: "RGBA8888",
      size: { w: cols * w, h: Math.ceil(count / cols) * h },
      scale: "1",
      vfxsmith: {
        fps,
        loop: !!meta.loop,
        columns: cols,
        pivot: [ox, oy],
        beats: meta.beats || [],
      },
    },
  };
}

async function renderOne(relPath, flags) {
  const abs = resolve(ROOT, relPath);
  const mod = await import(pathToFileURL(abs).href);
  const baseSlug = basename(abs, ".js");
  const slug = flags.element ? `${baseSlug}-${flags.element}` : baseSlug;
  const outDir = flags.out ? resolve(ROOT, flags.out) : resolve(ROOT, "dist", slug);
  mkdirSync(outDir, { recursive: true });

  const { frames, w, h, ox, oy, fps } = captureFrames(mod, { useAct: flags.act, element: flags.element });
  const cols = Math.min(8, Math.max(4, Math.ceil(Math.sqrt(frames.length))));

  if (flags.sheet) {
    const rgbas = frames.map((f) => unpackFrameRGBA(f, "composite", null));
    const grid = blitGrid(rgbas, w, h, cols, 1, 0, [0, 0, 0, 0]);
    writeFileSync(join(outDir, `${slug}-sheet.png`), encodePNG(grid.w, grid.h, grid.rgba));
    const json = buildAsepriteJson(slug, w, h, frames.length, cols, fps, ox, oy, mod.meta);
    writeFileSync(join(outDir, `${slug}-sheet.json`), JSON.stringify(json, null, 2));
  }

  if (flags.separate) {
    const colorRgbas = frames.map((f) => unpackFrameRGBA(f, "color"));
    const emitRgbas = frames.map((f) => unpackFrameRGBA(f, "emission"));
    const gColor = blitGrid(colorRgbas, w, h, cols, 1, 0, [0, 0, 0, 0]);
    const gEmit = blitGrid(emitRgbas, w, h, cols, 1, 0, [0, 0, 0, 255]);
    writeFileSync(join(outDir, `${slug}-color.png`), encodePNG(gColor.w, gColor.h, gColor.rgba));
    writeFileSync(join(outDir, `${slug}-emission.png`), encodePNG(gEmit.w, gEmit.h, gEmit.rgba));
  }

  if (flags.contact) {
    const maxSamples = Math.min(16, frames.length);
    const picked = [];
    const bg = backdrop(mod.meta.bg || "ground", w, h, oy);
    for (let k = 0; k < maxSamples; k++) {
      const idx = Math.min(frames.length - 1, Math.round((k * (frames.length - 1)) / Math.max(1, maxSamples - 1)));
      picked.push(unpackFrameRGBA(frames[idx], "composite", bg));
    }
    const cCols = Math.min(4, maxSamples);
    const grid = blitGrid(picked, w, h, cCols, flags.scale, 2, [14, 14, 18, 255]);
    writeFileSync(join(outDir, `${slug}-contact.png`), encodePNG(grid.w, grid.h, grid.rgba));
  }

  if (flags.rigJson && mod.act) {
    const binding = exportRigBinding(mod);
    writeFileSync(join(outDir, `${slug}-rig-binding.json`), JSON.stringify(binding, null, 2));
  }

  if (flags.gif) {
    const tmp = join(outDir, "_gif_frames");
    mkdirSync(tmp, { recursive: true });
    const bg = backdrop(mod.meta.bg || "ground", w, h, oy);
    for (let i = 0; i < frames.length; i++) {
      const rgba = unpackFrameRGBA(frames[i], "composite", bg);
      const scaled = blitGrid([rgba], w, h, 1, flags.scale, 0, [14, 14, 18, 255]);
      writeFileSync(join(tmp, `f_${String(i).padStart(4, "0")}.png`), encodePNG(scaled.w, scaled.h, scaled.rgba));
    }
    const gifPath = join(outDir, `${slug}.gif`);
    const ff = spawnSync(
      "ffmpeg",
      [
        "-y",
        "-framerate",
        String(fps),
        "-i",
        join(tmp, "f_%04d.png"),
        "-vf",
        "split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=none",
        gifPath,
      ],
      { stdio: "pipe" },
    );
    rmSync(tmp, { recursive: true, force: true });
    if (ff.status !== 0) {
      console.warn(`WARN  ffmpeg unavailable or failed for ${slug}.gif (PNG outputs still succeeded).`);
    }
  }

  console.log(`RENDERED  ${slug}  (${frames.length} frames, ${w}x${h}px @ ${fps}fps -> ${outDir})`);
}

async function main() {
  const flags = parseArgs(process.argv.slice(2));
  const files = flags.allDemo
    ? [
        "demo/dragon-dash-triple-cut.js",
        "demo/dragon-counter-plunge.js",
      ]
    : flags.files.length
      ? flags.files
      : ["demo/dragon-dash-triple-cut.js"];

  for (const f of files) {
    await renderOne(f, flags);
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
