# Modular Pixel VFX Authoring Spec

This specification is enforced automatically by `node tools/check.mjs` (`tools/lib/asset-rules.mjs`).

## 1. Visual Craft & Zero-Dither Standard

- **Zero Bayer checkerboard fade**: Never pass `alpha < 1` to `p.dot`, `p.circle`, `p.arc`, or `p.line` to fade out solid effects. `check.mjs` scans every frame for 3x3 diagonal Bayer checkerboard cells and fails any asset that exceeds the threshold.
- **Content-driven dissipation**:
  - Slashes / trails: tail chases head while blade width tapers to 0; sparks peel off tangentially.
  - Rings / sigils / shields: contract or expand while fracturing into discrete receding arc segments.
  - Explosions / fissures / flames: cool down the hex ramp (`C[5] -> C[3] -> C[1] -> C[0]`), retract inward, and shed ballistic or rising pixel particles.
- **Solid stepped bands**: For wide curved slashes, draw dense concentric tangent ribbons (~1 px radial spacing) instead of sparse radial spokes so the blade body reads as clean, solid hand-pixeled bands at 1x.
- **Separated Color & Emission**: Keep body shading hard-stepped on the `color` buffer and paint additive bloom exclusively with `p.glow` / `p.light` on the `light` buffer.

## 2. Decomposable File Contract

- **Top-level exported components**: Export >= 1 pure helper (`export function drawXxx(p, ..., C)`) with a single-line English comment directly above it. No leading `_`, no closure mutation.
- **Per-part independent editing (`defineParts`)**:
  - 2–10 parts with camelCase `id`, ASCII English `group` (`<= 24` chars), local `pivot: [px, py]`, and `start` (seconds).
  - Spread `...PARTS.options` and `...PARTS.controls` into `meta`.
  - Wrap every draw and glow call inside `PARTS.draw(p, o, "<id>", t, (vp, lt, q) => { ... })` using `vp`.
  - Setting every `*On` option to `0` must emit 0 color pixels and 0 light pixels.
- **Flat palettes & short-palette safety**:
  - Keep `meta.options.palette` (and any secondary palette) as top-level `"#rrggbb"` arrays.
  - Always resample via `fit(o.palette, n)` so 4-color palettes never index `undefined`.
- **Determinism & clean termination**:
  - Use `new Rng(o.seed ?? 1)` — never `Math.random()`.
  - One-shot effects (`loop: false`) must render 0 pixels at `t = meta.duration`.
