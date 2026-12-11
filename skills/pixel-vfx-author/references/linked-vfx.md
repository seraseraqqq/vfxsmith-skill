# Composing Linked Multi-Stage VFX from Atomic Assets

Single standalone effects rarely feel cohesive in a real action game. Real combat moves share a single visual grammar across anticipation, strike, hit confirm, and lingering aftermath.

## Architecture: Atomic Library -> Linked Skill Chain

```text
atoms/cast-sigil.js      ─┐
atoms/crescent-slash.js  ─┼─► bindLinkedCombo(stages) ─► 1-knob elemental skill + bound IK skeleton
atoms/impact-burst.js    ─┤
atoms/ground-scorch.js   ─┘
```

### 1. Parameterized Atomic Modes
Design core strike atoms so one file covers a whole family of arcs. In `demo/atoms/crescent-slash.js`, `options.mode` (`"horiz" | "up" | "cleave"`) changes ellipse radii, sweep angles, and blade width while preserving identical ramp stepping, hot core, and spark physics across all three hits of a sword combo.

### 2. One-Knob Elemental Coupling
Define a single `ELEMENT_PRESETS` table (`runtime/rig-bind.js`) containing:
- `palette`: primary 6-step dark-to-white-hot ramp (sigil, slash body, finisher burst)
- `accent`: secondary 5-step high-contrast ramp (hit sparks, quick confirms)
- `scorch`: grounded 5-step crust-to-ember ramp (floor cracks, debris)
- `skin`: target hit-reaction tint (`char`, `ice`, `shock`, `shadow`)
- `ghost`: after-image trail tint

Passing `{ element: "ice" }` to `demo/linked-combo.js` switches every stage, emission glow, after-image, and target reaction simultaneously.

### 3. Beat Synchronization
Each stage declares its start time `t` and local `beatOffset` (peak/impact moment). Child confirm effects (`impact-burst`, `ground-scorch`) schedule at `parent.t + parent.beatOffset`, guaranteeing frame-exact hit confirms and screen shake.

### 4. Dual Export Flexibility
Because every stage remains a valid standalone module:
- Export `demo/linked-combo.js --act` to inspect full combat timing or use as a complete pre-baked cutscene/preview.
- Export each atom independently (`cast-sigil`, `crescent-slash`, `impact-burst`, `ground-scorch`) to spawn on separate gameplay nodes (caster feet, weapon swing, enemy hurtbox, ground decal layer) driven by the exported `rig-binding.json` timestamps.
