# 3D-to-Pixel Skeletal Animation & VFX Action-Binding Algorithm

`runtime/rig.js`, `runtime/act.js`, and `runtime/rig-bind.js` form a zero-dependency skeletal animation system inspired by Dead Cells' 3D-to-pixel sprite pipeline and Hollow Crown's stepped 12 fps combat feel.

## 1. How the 3D-to-Pixel Skeleton Works (`runtime/rig.js`)

1. **Analytical 2-Bone IK**: A pose only specifies high-level intent (`lean`, `crouch`, `yaw`, near/far hand targets `fx, fy, bx, by`, foot targets `ffx, ffy, fbx, fby`, and weapon angle `sa`). Fixed bone lengths (`upper=7.6, fore=7.4, thigh=8.6, shin=8.3`) are solved analytically with pole-vector optimization so elbows align naturally with weapon handles.
2. **Depth-Buffered Pixel Rasterization**: Every limb and weapon plots into a single 3D Z-buffer with directional shading quantized into flat cel tones, inter-part seams, and a crisp 1px outer ink outline.
3. **12 fps Stepped Poses + Smooth Root Motion (`runtime/act.js`)**: Limb poses step at 12 fps so each frame reads as a deliberate hand-drawn keyframe, while root `(x, y)` foot travel interpolates smoothly and pauses cleanly during hit-stop freeze frames.

## 2. Socket Extraction (`rigSockets(pose)`)

`rigSockets(pose)` transforms the solved 3D skeleton and weapon axis into VFX local pixel coordinates (`x` right, `y` down, feet at `(0, 0)`):

- Body sockets: `feet`, `pelvis`, `chest`, `head`, `crown`, `shoulderN`, `elbowN`, `handN`, `handF`
- Weapon sockets: `weaponGrip`, `weaponMid`, `weaponTip` (derived from `WEAPON_METRICS` and full `yaw`/`sa`/`wl` rotation)

## 3. Anatomical Reach Guard (`clampPoseReach(pose)`)

When binding procedural or AI-generated poses to VFX, hand targets can accidentally exceed fixed arm length (`15px`). `clampPoseReach(pose, maxShortfall = 1.5)` measures `shortfall(pose)` and pulls over-extended hand targets back toward the shoulder ray until IK reach is anatomically valid. `tools/check.mjs` verifies `maxIKShortfall <= 2.0px` across the entire animation span.

## 4. Beat-Driven & Trajectory-Driven Choreography (`synthesizeActionForVfx`, `bindTrajectoryToRig`, `bindLinkedCombo`)

- **`bindTrajectoryToRig(segments, config)`** (see `demo/dragon-dash-triple-cut.js`): Takes multi-pass spatial waypoints (`coil`, `dash_cut`, `air_reverse_cut`, `apex_lock`, `plunge_slam`) directly from a VFX's geometry (`from: [x0, y0]`, `to: [x1, y1]`) and automatically solves root travel `(x, y)`, reverse mid-air facing flips (`face: -1`), tangent-aligned weapon angles (`sa`), ghost trails, hit-stop freeze frames, camera shake, and floor landing recovery.
- **`synthesizeActionForVfx(vfxMod, opts)`**: Given a single VFX module's `beat` and combat archetype (`cast`, `slash_horiz`, `slash_up`, `cleave_heavy`, `thrust`), automatically builds anticipation, active strike, hit-stop, and recovery keyframes.
- **`bindLinkedCombo(stages, config)`**: Chains separate standalone VFX modules while sampling `rigSockets(poseAt(poses, beat))` to anchor each stage to `feet`, `handN`, `weaponTip`, `chest`, or `target` automatically.

## 5. Engine-Ready JSON Export (`exportRigBinding`)

Running `node tools/render.mjs demo/dragon-dash-triple-cut.js --act --rig-json` emits `rig-binding.json` (`schema: "vfxsmith.rig-binding.v1"`) containing:
- `timing`: wind-up, recovery, hits (`t`, `freeze`, `shake`, `amp`, `push`, `skin`), and raw pose keys
- `stages`: resolved pixel anchor for every linked VFX stage
- `frames`: per-frame `t`, root `[x, y]`, and exact `[x, y, z]` coordinates of `feet`, `chest`, `head`, `handN`, `handF`, `weaponGrip`, and `weaponTip`
