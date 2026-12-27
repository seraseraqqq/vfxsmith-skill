<p align="center">
  <img src="media/hero-quad-elements.gif" width="840" alt="Dragon Dash Triple Cut rendered in four 8-step elemental palettes with a trajectory-bound 3D-to-pixel IK skeletal fighter.">
</p>

# vfxsmith-skill

**Production-crisp coding-agent skills and zero-dependency runtimes for 2D pixel art games: procedural zero-dither VFX + IK skeletal action binding, playable 2.5D isometric/top-down pixel scenes, and 2D side-scroller parallax panoramas with Strict Static-vs-GIF separation.**

> **Want ready-to-use assets instead of authoring from scratch?**
> - **Playable 2.5D Pixel Scene Packs** → [**vfxsmith.com/scenes/**](https://vfxsmith.com/scenes/) — Pre-layered multi-floor cutaways & outdoor worlds with standalone transparent GIFs, static cutouts, draggable props & walkmasks (includes a free starter scene + one-time Vault passes, no subscription).
> - **Connect VfxSmith MCP (Claude Code · Codex · Cursor)** → [**vfxsmith.com/agents/**](https://vfxsmith.com/agents/) (`https://vfxsmith.com/mcp`) — Search **863+ pixel VFX** (245 free MIT + 618+ Vault), recolor & toggle sub-layers at 0 credits, and export ready-to-instance **Godot 4** (`.tscn`/`.tres`/`.gd`) & **Unity 2D** packs in seconds.
> - **Free Browser Sprite Tools** → [**vfxsmith.com/tools/**](https://vfxsmith.com/tools/) — Zero-upload resizer, GIF-to-sprite-sheet, animator & emission mask utilities.

Ships with three reusable coding-agent skills for **Claude Code, Codex, Antigravity, and Cursor**:

| Skill | What it builds | Runtime & Tools |
| :--- | :--- | :--- |
| **[`skills/pixel-vfx-author/`](skills/pixel-vfx-author/SKILL.md)** | Zero-dither procedural pixel VFX, linked multi-stage combos, and beat-synchronized 3D-to-pixel IK skeletal action binding (`rig-binding.json`). | Zero-dep Node 18+ (`runtime/`, `tools/`) |
| **[`skills/pixel-scene-craft/`](skills/pixel-scene-craft/SKILL.md)** | Playable multi-floor **2.5D Isometric & 3/4 Top-Down** pixel scenes (`1344×756` Design-First V7 & `672×378` parametric cutaways), mouse-draggable props, BFS pathfinding, and **V7.3 Strict Static-vs-GIF separation**. | Python 3.10+ (`pillow`, `numpy`) + zero-dep `viewer/scene-engine.js` |
| **[`skills/pixel-sidescroller-craft/`](skills/pixel-sidescroller-craft/SKILL.md)** | Playable **2D Side-Scroller Parallax** & `2304×756` 3:1 super-wide seamless panoramas, 6-layer depth parallax, 100%-reachable platformer physics, spinning waterwheels/gears/airships, and **V2.1 Strict Static-vs-GIF separation**. | Python 3.10+ (`pillow`, `numpy`) + zero-dep `viewer/sidescroller-engine.js` |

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

## Using the Coding-Agent Skills

Copy any skill folder from [`skills/`](skills/) into your project's `.agents/skills/` or `.claude/skills/` directory:

### 1. Procedural Pixel VFX (`skills/pixel-vfx-author/`)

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

### 2. Playable 2.5D Pixel Scenes — V7.3 Strict Static-vs-GIF (`skills/pixel-scene-craft/`)

Turns multi-pass pixel art into playable 2:1 isometric or 3/4 top-down RPG worlds with **strict separation between animated GIF assets and pure static PNGs**:
- **Every moving element** (water, waterfalls, molten lava, trees, meadow grass, spinning windmills/orreries, bobbing boats, flickering hearths/candelabras, curling steam, lanterns, weather particles) exports as its own **standalone transparent 24-frame looping `.gif`** (`out/gifs/*.gif`) + matching browser-safe sprite strip (`out/anim/*_24f.png`, `<= 10,240px` wide).
- **Only 100% immovable terrain & props** remain in `out/static/base_static.png` and `out/static/layers/*.png` — every animated base pixel is cleanly punched out (`alpha = 0`) with verified zero-hole composite parity (`hole_ratio == 0.00000`).
- Ships with zero-dependency Canvas2D engine [`viewer/scene-engine.js`](skills/pixel-scene-craft/viewer/scene-engine.js) (multi-floor stairs, BFS pathfinding, warm translucent X-ray occlusion, sit/brew/toggle-lights RPG interactions, and live mouse drag-and-drop editing).

<p align="center">
  <img src="media/scene-25d-v7-preview.gif" width="540" alt="2.5D V7 Sunlit Sakura Canal Market Square animated preview">
  <img src="media/scene-25d-windmill.gif" width="170" alt="Standalone transparent spinning pixel windmill GIF">
</p>

<p align="center">
  <img src="media/scene-25d-v7-static-vs-gif.png" width="840" alt="2.5D V7 Strict Static-vs-GIF Separation visual verification across four diverse scenes">
</p>

```bash
pip install -r skills/pixel-scene-craft/requirements.txt

# Extract lossless master-RGB layers & BFS walkmasks (V7 1344x756 native)
python3 skills/pixel-scene-craft/tools/extract_v7_art_scene.py pixel-scenes/my_scene

# Synthesize zero-twitch 24f physical motion (cutaway OR full-bleed outdoor)
python3 skills/pixel-scene-craft/tools/animate_v7_outdoor.py pixel-scenes/my_scene

# Enforce V7.3 Strict Static-vs-GIF separation (out/gifs/*.gif + out/static/*)
python3 skills/pixel-scene-craft/tools/upgrade_scene_static_vs_gif.py --scene pixel-scenes/my_scene

# Verify zero blank GIFs, zero static GIFs, and 0-hole composite alpha parity
python3 skills/pixel-scene-craft/tools/verify_scene_gifs.py --scene pixel-scenes/my_scene
```

---

### 3. Playable 2D Side-Scroller Parallax & Super-Wide Panoramas — V2.1 (`skills/pixel-sidescroller-craft/`)

Builds strictly orthographic `pitch = 0°` side-scroller platformer worlds (`1344×756` single-panel or `2304×756` 3:1 seamless multi-panel panoramas stitched with `384px` overlap) with **6-depth-layer parallax**, **100%-reachable one-way platforms & ladders**, and **hero mechanical & environmental standalone transparent GIFs** (360° spinning waterwheels, floating sky-airships with spinning propellers & fluttering flags, counter-rotating lighthouse clockwork gears, swinging lanterns, drifting clouds, cascades, and lagoons):

<p align="center">
  <img src="media/scene-sidescroller-preview.gif" width="600" alt="2304x756 2D Side-Scroller Grand World-Tree Watermill and Sky-Airship Harbor">
  <img src="media/scene-sidescroller-waterwheel.gif" width="180" alt="Standalone transparent 360-degree spinning giant waterwheel GIF">
</p>

<p align="center">
  <img src="media/scene-sidescroller-static-vs-gif.png" width="840" alt="2D Side-Scroller V2.1 Pure Static Cutout vs 31 Standalone Transparent GIFs Composite">
</p>

```bash
pip install -r skills/pixel-sidescroller-craft/requirements.txt

# Optional: stitch 2304x756 super-wide West + East panels with 384px overlap
python3 skills/pixel-sidescroller-craft/tools/stitch_sidescroller_panorama.py stitch west.jpg east.jpg raw/master_full.jpg

# Extract 2x hard-edged parallax layers, draggable props, foreground occluders & reachability QC
python3 skills/pixel-sidescroller-craft/tools/extract_sidescroller_scene.py pixel-sidescroller/my_level

# Export all moving elements as standalone transparent GIFs + pure static PNGs + 72f parallax scroll GIF
python3 skills/pixel-sidescroller-craft/tools/animate_sidescroller_scene.py pixel-sidescroller/my_level

# Verify zero blank/static GIFs and composite parity
python3 skills/pixel-scene-craft/tools/verify_scene_gifs.py --scene pixel-sidescroller/my_level
```

---

## Remote MCP Server & Free Browser Sprite Tools

Want your coding agent to search **863+ procedural 2D pixel art VFX** (**245 free MIT starter presets** + 618+ commercial Vault packs), recolor palettes or toggle sub-layers via `edit_asset` at **0 credit cost**, generate or remix custom effects (**5–16 credits per Standard run**; **0 credits** charged if a job fails), and export **separated `_base.png` + `_emission.png` RGBA sprite sheets**, **Godot 4** (`.tscn`, `.tres`, `vfxsmith_effect.gd` with `signal beat` hit-stop timing), or **Unity 2D** (`VfxSmithEffect.cs` with `OnBeat`) packages straight into your project?

- **Playable 2.5D Pixel Scene Packs**: [vfxsmith.com/scenes/](https://vfxsmith.com/scenes/) — Drop-in multi-floor & outdoor 2.5D pixel scenes with pre-separated transparent GIFs, static layers, draggable props & BFS walkmasks (free starter scene + one-time Vault passes)
- **MCP Server & Agent Setup**: [vfxsmith.com/agents/](https://vfxsmith.com/agents/) (`https://vfxsmith.com/mcp` · remote Streamable HTTP with OAuth 2.1 + PKCE)
- **Godot 4 + MCP Integration Guide**: [Godot MCP for Pixel Art VFX & AnimatedSprite2D](https://vfxsmith.com/guides/godot-mcp-pixel-vfx/) · [2D Combat VFX Vibe Coding Stack](https://vfxsmith.com/vibe-coding/)
- **Glama MCP Inspector & Schema Score**: [glama.ai/mcp/connectors/com.vfxsmith/vfxsmith](https://glama.ai/mcp/connectors/com.vfxsmith/vfxsmith) — browse live tool schemas and test the endpoint online
- **Free Client-Side Sprite Sheet Utilities**: [Nearest-Neighbor Pixel Art Resizer](https://vfxsmith.com/tools/pixel-art-resizer/) · [GIF to Sprite Sheet](https://vfxsmith.com/tools/gif-to-sprite-sheet/) · [Sprite Sheet Animator & Loop Seam Tester](https://vfxsmith.com/tools/sprite-sheet-previewer/) · [Pixel Emission & Bloom Mask Generator](https://vfxsmith.com/tools/pixel-emission-map-generator/)
- **Engine & Pipeline Guides**: [Godot 4 Pixel VFX Import Guide](https://vfxsmith.com/guides/godot-pixel-vfx/) · [Unity 2D URP Emission Guide](https://vfxsmith.com/guides/unity-2d-pixel-vfx/) · [VfxSmith vs. PixelLab vs. Sprite Fusion Comparison](https://vfxsmith.com/guides/vfxsmith-vs-pixellab/)

---

## Notes & Provenance

- This authoring contract, `defineParts` runtime, and the `Dragon Dash Triple Cut` sample were extracted from the production pipeline behind [vfxsmith.com](https://vfxsmith.com) and released under MIT so anyone can author and verify modular pixel VFX locally. If you want more reference effects built on the same `defineParts` format (or browser tuning / Godot & Unity export without spending multi-round agent tokens from scratch), the full catalog lives there and is also accessible to coding agents via MCP (`https://vfxsmith.com/mcp`).
- Built on MIT-licensed foundations from [**pixelfx**](https://github.com/patch-gg/pixelfx) (Patch), [**Sprite Fusion Pixel Art VFX**](https://www.spritefusion.com/pixel-art-vfx) (Hugo Duprez), and [**Hollow Crown**](https://github.com/rehan-remade/hollow-crown) (rehan-remade). See [`LICENSE`](LICENSE) and [`NOTICE.md`](NOTICE.md).
