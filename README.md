<p align="center">
  <img src="media/hero-quad-elements.gif" width="840" alt="Dragon Dash Triple Cut rendered in four 8-step elemental palettes with a trajectory-bound 3D-to-pixel IK skeletal fighter.">
</p>

# vfxsmith-skill

**Procedural pixel art VFX without checkerboard dither, linked multi-stage skill derivation, and automatic 3D-to-pixel IK skeletal action binding — zero npm dependencies.**

Ships with a reusable coding-agent skill ([`skills/pixel-vfx-author/`](skills/pixel-vfx-author/SKILL.md)) for **Claude Code, Codex, and Cursor**, an automated quality gate, a live browser inspector, and engine-ready sprite sheet + skeletal socket exports.

---

## What problem this solves

Procedural pixel VFX written by scripts or coding agents usually break down in real 2D games for three reasons:
1. **Bayer checkerboard fade-outs** — lowering alpha on solid shapes leaves ugly 4×4 dither holes instead of physical dissipation (sparks peeling off, blade tail chasing head, cracks cooling and retracting).
2. **Monolithic one-off files** — effects can't be toggled per layer (`Parts`) or decomposed into reusable visual building blocks for a character's full moveset.
3. **Floating sticker feel** — without synchronized anticipation, weapon angles, mid-air facing flips, hit-stop, and socket coordinates, effects feel pasted on top of characters.

| Component | What it does | Entry |
| :--- | :--- | :--- |
| **Zero-Dither Modular VFX** | `defineParts` per-part live editing, top-level pure `export function` visual components, flat hex palettes, and automated Bayer-dither + 4-color short-palette verification. | [`runtime/parts.js`](runtime/parts.js)<br>[`tools/check.mjs`](tools/check.mjs) |
| **3-Pass Flagship Example** | `Dragon Dash Triple Cut` — 3-pass Z-dash finisher with apex fang-star freeze, cel-shaded 3D volumetric pixel smoke, glowing floor cracks, 5 independent parts, and 4 elemental palettes. | [`demo/dragon-dash-triple-cut.js`](demo/dragon-dash-triple-cut.js)<br>[`demo/lib/pixel-vfx-primitives.js`](demo/lib/pixel-vfx-primitives.js) |
| **Linked Skill Derivation** | `Dragon Counter Plunge` — imports `drawPixelDragonCut` & `drawPixelDragonLock` directly from the first asset to compose a linked counter-attack sharing identical pixel grammar. | [`demo/dragon-counter-plunge.js`](demo/dragon-counter-plunge.js) |
| **Skeletal Action Binding** | Dead-Cells-style 3D-to-pixel 2-bone IK rig (`rig.js`), trajectory-to-rig choreography (`bindTrajectoryToRig`), socket extraction (`feet`, `handN`, `weaponTip`), IK reach guard (`shortfall <= 2px`), and `rig-binding.json`. | [`runtime/rig.js`](runtime/rig.js)<br>[`runtime/rig-bind.js`](runtime/rig-bind.js) |

---

## Quickstart (Node 18+, Zero Dependencies)

```bash
git clone https://github.com/seraseraqqq/vfxsmith-skill.git
cd vfxsmith-skill

# 1. Interactive browser preview (4 palettes, Parts toggles, Color/Emission layers, live Skeleton & Sockets overlay)
npm run preview

# 2. Automated quality gate (zero Bayer dither, 4-color safety, all-off zero px, IK reach <= 2px)
npm run check

# 3. Export transparent PNG Sprite Sheet + Aseprite JSON + Contact Sheet + rig-binding.json
npm run render
```

---

## Binding a Skeletal Fighter to a VFX Trajectory

Pass a multi-pass effect's spatial waypoints to `bindTrajectoryToRig()`. The solver derives root travel `(x, y)`, reverse mid-air flips (`face: -1`), tangent-aligned sword angles (`sa`), ghost trails, hit-stop freeze frames, and anatomical IK clamping automatically:

```js
import { bindTrajectoryToRig } from "../runtime/index.js";

export const act = bindTrajectoryToRig(
  [
    { kind: "coil",            t: 0.06,            from: [-14, 0],   to: [-14, 0]   },
    { kind: "dash_cut",        t: 0.10, dur: 0.14, from: [-16, -12], to: [76, -32]  },
    { kind: "air_reverse_cut", t: 0.36, dur: 0.16, from: [76, -34],  to: [-4, -60]  },
    { kind: "apex_lock",       t: 0.62, dur: 0.10, from: [-4, -60],  to: [-4, -60]  },
    { kind: "plunge_slam",     t: 0.72, dur: 0.06, from: [-4, -60],  to: [72, -2]   },
  ],
  { weapon: "sword", targetX: 88, duration: 1.625, element: "fire" },
);
```

<p align="center">
  <img src="media/dragon-dash-triple-cut-fire-contact.png" width="840" alt="16-frame contact sheet of Dragon Dash Triple Cut bound to the 3D-to-pixel IK skeleton.">
</p>

### Deriving Linked Skills from Exported Components

Because every authored effect exports pure top-level drawing functions (`drawPixelDragonCut`, `drawPixelDragonLock`), follow-up skills in a character's moveset can reuse the exact same blade language and pixel smoke primitives in ~100 lines ([`demo/dragon-counter-plunge.js`](demo/dragon-counter-plunge.js)):

<p align="center">
  <img src="media/dragon-counter-plunge-ice-contact.png" width="840" alt="16-frame contact sheet of Dragon Counter Plunge derived from Dragon Dash Triple Cut's exported components.">
</p>

Running `--rig-json` writes [`rig-binding.json`](media/dragon-dash-triple-cut-fire-rig-binding.json) (`schema: "vfxsmith.rig-binding.v1"`) with per-frame `feet`, `chest`, `head`, `handN`, `weaponGrip`, and `weaponTip` 3D coordinates plus hit-stop and camera-shake timings for Godot 4, Unity 2D, Spine, or custom 2D engines.

---

## Using the Coding-Agent Skill

Copy [`skills/pixel-vfx-author/`](skills/pixel-vfx-author/) into your project's `.agents/skills/` or `.claude/skills/` directory, then scaffold and verify new effects locally:

```bash
node tools/new.mjs my-effects/frost-nova
node tools/check.mjs my-effects/frost-nova.js
node tools/render.mjs my-effects/frost-nova.js --act --sheet --separate --contact --rig-json
```

See the focused reference docs inside the skill:
- [`authoring-spec.md`](skills/pixel-vfx-author/references/authoring-spec.md) — zero-dither rules, `defineParts` contract, short-palette safety
- [`linked-vfx.md`](skills/pixel-vfx-author/references/linked-vfx.md) — component reuse & multi-stage skill composition
- [`skeletal-binding.md`](skills/pixel-vfx-author/references/skeletal-binding.md) — 3D-to-pixel IK solver, sockets, reach clamping, and JSON export

---

## Notes & Provenance

- This authoring contract, `defineParts` runtime, and the `Dragon Dash Triple Cut` sample were extracted from the production pipeline behind [vfxsmith.com](https://vfxsmith.com) and released under MIT so anyone can author and verify modular pixel VFX locally. If you want more reference effects built on the same `defineParts` format (or browser tuning / Godot & Unity export without spending multi-round agent tokens from scratch), the full catalog lives there and is also accessible to coding agents via MCP (`https://vfxsmith.com/mcp`).
- Built on MIT-licensed foundations from [**pixelfx**](https://github.com/patch-gg/pixelfx) (Patch), [**Sprite Fusion Pixel Art VFX**](https://www.spritefusion.com/pixel-art-vfx) (Hugo Duprez), and [**Hollow Crown**](https://github.com/rehan-remade/hollow-crown) (rehan-remade). See [`LICENSE`](LICENSE) and [`NOTICE.md`](NOTICE.md).
