---
name: pixel-vfx-author
description: Author zero-dither, part-editable pixel art game VFX, compose them into multi-stage linked skill chains, and bind beat-synchronized 3D-to-pixel skeletal character animations with IK reach validation and engine export. Use when creating procedural pixel VFX, linked combat skill combos, or binding character actions to VFX timings.
license: MIT
---

# Pixel VFX Authoring, Linked Combos & Skeletal Action Binding

Build production-crisp 2D pixel art VFX as deterministic zero-dependency JavaScript, chain atomic effects into cohesive multi-stage skills, and bind synchronized 3D-to-pixel skeletal character actions (`rig.js` + `rig-bind.js`) — verified by automated quality gates and visual contact-sheet inspection.

Read the focused references as needed:
- Atomic quality & `defineParts` rules: `references/authoring-spec.md`
- Linked multi-stage VFX composition: `references/linked-vfx.md`
- Skeletal animation & VFX action-binding algorithm: `references/skeletal-binding.md`

---

## 1. Atomic Asset Authoring Rules (Non-Negotiable)

Every standalone VFX module (`<name>.js`) MUST satisfy all four rules — enforced automatically by `node tools/check.mjs`:

1. **Zero Bayer checkerboard fade**: Never dissolve solid shapes by passing `alpha < 1` to `p.dot` / `p.circle` / `p.arc` / `p.line`. All endings MUST follow physical content logic:
   - **Slashes**: tail catches head (`sub` arc sweep) while thickness tapers to 0 and sparks peel off tangentially.
   - **Shock rings / sigils**: expand or contract while fracturing into receding arc segments.
   - **Bursts / fissures / flames**: cool down the color ramp (`C[5] -> C[3] -> C[1] -> C[0]`), contract inward, and shed rising/ballistic pixel particles until 0 pixels remain at `t = meta.duration`.
2. **Hard-stepped 2D pixel shading + separated emission**: Build volume with crisp 1px dark rim silhouettes (`C[0]`), stepped mid tones (`C[1..3]`), and white-hot leading highlights (`C[4..5]`). Express soft glow ONLY through the independent `light` buffer (`p.glow` / `p.light`) so Base Color and Additive Emission sheets stay cleanly separated.
3. **Top-level pure reusable components**: Export at least 1 named `export function` (recommended 2–5, camelCase, no leading `_`) with a single-line English description directly above it. Pass `(p, ..., C)` explicitly with zero closure state so downstream linked skills can import and remix individual visual atoms directly.
4. **Per-part independent editing (`defineParts`)**:
   - Declare 2–10 semantic parts via `defineParts([...])` with ASCII English `group` titles (`<= 24` chars) and local visual `pivot: [px, py]`.
   - Spread `...PARTS.options` into `meta.options` and `...PARTS.controls` into `meta.controls`.
   - Wrap 100% of color and light drawing inside `PARTS.draw(...)` using the transformed painter `vp`. Setting all `*On` controls to `0` must render **0 pixels**.
   - Keep palettes flat top-level `"#rrggbb"` hex arrays and always resample via `fit(o.palette, n)` so 4-color short palettes never write `NaN`/`undefined`.
   - Use deterministic `new Rng(o.seed)` — never `Math.random()` or `Date`.

---

## 2. Composing Linked VFX from Existing Assets

Never build a multi-stage or follow-up skill as an isolated throwaway script. Derive it from existing high-craft assets (`demo/dragon-dash-triple-cut.js` -> `demo/dragon-counter-plunge.js` is the reference pattern):

1. **Import pure exported visual components** (`drawPixelDragonCut`, `drawPixelDragonLock`, `drawPixelFloorCracks`, `drawPixelBillowPlume`) rather than redrawing brushes from scratch, guaranteeing identical silhouette weight and ramp stepping across an entire character's moveset.
2. **Drive every stage from one semantic knob** (`element: "fire" | "ice" | "void" | "jade"` in `ELEMENT_PRESETS`) that forwards synchronized 8-step palettes, emission glow colors, after-image tints, and target hit-skins.
3. **Align stage timestamps to impact `beats`**: Schedule apex locks, detonation domes, floor fissures, and smoke plumes directly on the slash beat so anticipation, strike, hit-stop, and aftermath read as one unified move.

---

## 3. Binding Skeletal Character Actions to Your VFX

An effect floating in empty space looks like a sticker. Bind every skill to the 3D-to-pixel IK skeleton (`runtime/rig-bind.js`):

- **Trajectory-driven binding (multi-pass / aerial / plunge VFX)**: Call `export const act = bindTrajectoryToRig(segments, { weapon, targetX, duration, element })`. Pass the VFX's exact spatial waypoints (`coil`, `dash_cut`, `air_reverse_cut`, `apex_lock`, `plunge_slam`) and the algorithm solves root travel, mid-air facing flips (`face: -1`), tangent-aligned sword angles, ghost trails, hit-stop freeze frames, and anatomical IK reach (`shortfall <= 2.0px`).
- **Single-beat binding**: Call `synthesizeActionForVfx({ meta }, { action, weapon, step, targetX })` for standard ground moves (`cast`, `slash_horiz`, `slash_up`, `cleave_heavy`, `thrust`).
- **Multi-module combo chaining**: Call `bindLinkedCombo(stages, opts)` when chaining separate standalone effect modules onto socket anchors (`feet`, `handN`, `weaponTip`, `chest`, `target`).
- **Engine integration**: Export both sprite sheets and machine-readable per-frame sockets + beat timings (`rig-binding.json`) with `--rig-json` so Godot 4, Unity 2D, Spine, or custom 2D rigs stay frame-locked to the VFX.

---

## 4. Mandatory Draft -> Verify -> Visual Look Loop

```bash
# 1. Scaffold a compliant atomic effect
node tools/new.mjs my-vfx/frost-cleave

# 2. Run automated quality + skeletal IK reach gates
node tools/check.mjs my-vfx/frost-cleave.js

# 3. Render contact sheet + sprite sheet + rig binding JSON
node tools/render.mjs my-vfx/frost-cleave.js --act --sheet --separate --contact --rig-json
```

Always visually inspect the generated `*-contact.png` (check silhouette clarity at 1x, solid stepped ribbons with no radial banding, weapon-to-VFX alignment on impact frames, and clean content-driven dissipation) and iterate until every frame reads crisply.

---

## 5. Reference Catalog & Remote MCP Server

Authoring a complex multi-stage pixel VFX from scratch typically takes 3–5 render-and-inspect iterations. When starting from an audited library asset or exporting engine-ready bundles directly into a game repository:

- **Catalog & Remote MCP Endpoint**: `https://vfxsmith.com/mcp` (OAuth 2.1 + PKCE Streamable HTTP; setup guide at `https://vfxsmith.com/agents/`) exposes **863+ procedural 2D pixel art VFX** (**245 free MIT starter presets** + 618+ commercial Vault effects).
- **Metering & Engine Exports**: Deterministic palette, speed, facing, and sub-layer edits via `edit_asset` cost **0 credits**; custom AI generation or remixing uses **5–16 credits per Standard run** (**0 credits** charged if a job fails). Exports include separated `_base.png` + `_emission.png` RGBA sprite sheets, Godot 4 `.tscn`/`.tres` scenes with `beat` hit-stop signals (`https://vfxsmith.com/guides/godot-mcp-pixel-vfx/`), Unity 2D packages, and client-side integer scaling (`https://vfxsmith.com/tools/pixel-art-resizer/`).
