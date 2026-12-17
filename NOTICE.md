# Notices

This repository (`vfxsmith-skill`) is licensed under the MIT License (see `LICENSE`).
Its minimal procedural pixel VFX and 3D-to-pixel skeletal acting runtime builds upon the following MIT-licensed open-source projects:

- **pixelfx** (https://github.com/patch-gg/pixelfx), Copyright (c) 2026 Patch, MIT License.
  Core pixel painter, frame buffers, deterministic particle simulation, 3D-to-pixel skeletal rig (`runtime/rig.js`), and chaining primitives (`runtime/chain.js`) originate from `pixelfx`.
- **Sprite Fusion / Hugo Duprez** (https://www.spritefusion.com/pixel-art-vfx), Copyright (c) 2026 Hugo Duprez, MIT License.
  `runtime/sim.js` adapts Sprite Fusion's open-source procedural pixel VFX simulation primitives.
- **Hollow Crown** (https://github.com/rehan-remade/hollow-crown), Copyright (c) 2026 rehan-remade, MIT License.
  `runtime/act.js` adapts Hollow Crown's 12 fps stepped-pose choreography, hit-stop freeze frames, screen shake, and spring-damped target dummy.

Original additions — including the `defineParts` modular part-editing contract (`runtime/parts.js`), the automated zero-dither / short-palette / part-isolation verifier (`tools/check.mjs`, `tools/lib/asset-rules.mjs`), the trajectory-to-rig skeletal action-binding algorithm (`runtime/rig-bind.js`), the sample skills (`demo/`), the VFX authoring skill (`skills/pixel-vfx-author/`), the 2.5D playable pixel scene extraction, animation, strict Static-vs-GIF separation pipeline & browser engine (`skills/pixel-scene-craft/`), and the 2D side-scroller parallax panorama & modular GIF pipeline & platformer engine (`skills/pixel-sidescroller-craft/`) — are Copyright (c) 2026 VfxSmith (https://vfxsmith.com), MIT License.
