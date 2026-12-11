// Linked VFX Derivative: Dragon Counter Plunge.
// Demonstrates how to take ONE high-craft asset's exported pure components (`drawPixelDragonCut`, `drawPixelDragonLock`
// from `dragon-dash-triple-cut.js`) + shared pixel primitives (`drawPixelFloorCracks`, `drawPixelShockRing`, `drawPixelBillowPlume`)
// and compose a brand-new linked counter-attack skill bound automatically to a 3D-to-pixel skeletal fighter.

import { bindTrajectoryToRig, ELEMENT_PRESETS } from "../runtime/index.js";
import { drawPixelDragonCut, drawPixelDragonLock } from "./dragon-dash-triple-cut.js";
import {
  COMBO_PALETTES,
  SMOKE_COOL,
  clamp,
  lerp,
  smooth,
  fit,
  defineParts,
  outCubic,
  outQuart,
  outExpo,
  makeFireRamp,
  makeStone,
  makeImpactSpikes,
  makeFloorCracks,
  drawPixelImpactStar,
  drawPixelFlashDome,
  drawPixelShockRing,
  drawPixelFloorCracks,
  drawPixelBillowPlume,
  createPixelParticlePool,
} from "./lib/pixel-vfx-primitives.js";

const DURATION = 1.25;
const T_COUNTER = 0.08;
const T_APEX = 0.34;
const T_SLAM = 0.44;

const PARTS = defineParts(
  [
    { id: "counter", group: "Counter Fang Launch", start: 0.0, pivot: [22, -28] },
    { id: "plunge", group: "Dragon Drop Cut", start: 0.0, pivot: [44, -26] },
    { id: "crater", group: "Crater & Smoke", start: 0.0, pivot: [72, -8] },
  ],
  { duration: DURATION, loop: false },
);

const LAUNCH = [-8, -6, 36, -56, -7.5];
const DROP = [36, -56, 74, -2, -6.5];

export const meta = {
  name: "Dragon counter plunge",
  desc: "Linked 2-stage counter finisher composed directly from dragon-dash-triple-cut's exported components + trajectory-bound IK skeleton.",
  tags: ["linked", "combat", "dragon", "counter", "plunge", "skeletal", "one-shot"],
  size: [160, 120],
  origin: [40, 96],
  fps: 24,
  duration: DURATION,
  beats: [T_COUNTER + 0.05, T_APEX, T_SLAM + 0.04],
  loop: false,
  bg: "ground",
  actor: 2,
  options: {
    palette: COMBO_PALETTES.TEMPEST_CYAN,
    element: "ice",
    seed: 5,
    ...PARTS.options,
  },
  controls: {
    element: { type: "select", label: "Element Preset", choices: Object.keys(ELEMENT_PRESETS) },
    palette: { label: "Counter ramp" },
    ...PARTS.controls,
  },
};

// Reuse dragon-dash-triple-cut's pure exported cut + flare on a new launch-and-drop timing curve.
export function drawCounterPass(p, coords, age, lifeDur, C) {
  if (age < 0 || age >= lifeDur) return;
  const uLife = age / lifeDur;
  const uHead = outExpo(Math.min(1, (age + 0.015) / 0.07));
  const uTail = age > 0.065 ? smooth(0.065, lifeDur, age) * 0.78 : 0;
  const splitGap = smooth(0.45, 0.98, uLife) * 0.72;
  const wNow = age < 0.08 ? lerp(7.8, 5.0, age / 0.08) : lerp(5.0, 0.8, smooth(0.25, 1.0, uLife));
  const flashK = age < 0.09 ? 1 - (age / 0.09) * 0.7 : 0;
  drawPixelDragonCut(p, coords[0], coords[1], coords[2], coords[3], coords[4], uTail, uHead, wNow, age * 28, flashK, splitGap, C);
}

export function create(o = {}) {
  const seed = o.seed ?? 5;
  const elem = o.element && ELEMENT_PRESETS[o.element] ? ELEMENT_PRESETS[o.element] : null;
  if (elem && act?.hits) for (const h of act.hits) h.skin = elem.skin;
  const bounds = [-32, -88, 112, 18];
  const stStone = makeStone("#4e566e");
  const cracks = makeFloorCracks(seed + 13, 74, 5, 38, 7, -0.3);
  const spikes = makeImpactSpikes(seed + 41, 8, 12, 24, true);
  const pool = createPixelParticlePool({ seed: seed + 71, floorY: 0, bounds });
  let t = 0;
  let burstDone = false;

  return {
    update(dt) {
      t += dt;
      const rem = Math.max(0.04, DURATION - t - 0.04);
      const stCrater = PARTS.read(o, "crater", t);
      if (!burstDone && stCrater.lt >= T_SLAM + 0.04) {
        burstDone = true;
        if (stCrater.on) {
          pool.emitSparks(34, 74, -2, -Math.PI + 0.2, -0.2, 110, 260, 0.24, 0.62, rem);
          pool.emitEmbers(20, 68, -14, 24, 14, -45, 45, -95, -28, 0.36, 0.72, rem);
          pool.emitRocks(7, 74, -2, -95, 48, -200, -95, 0.44, 0.74, 1.3, 2.2, 0.42, rem);
        }
      }
      pool.update(dt, stCrater);
    },
    draw(p) {
      if (t >= DURATION - 0.025) return;
      const elem = o.element && ELEMENT_PRESETS[o.element] ? ELEMENT_PRESETS[o.element] : null;
      if (elem && act?.hits) for (const h of act.hits) h.skin = elem.skin;
      const elemPal = elem && o.palette === COMBO_PALETTES.TEMPEST_CYAN
        ? elem.palette
        : o.palette;
      const C = fit(elemPal, 8);
      const FR = makeFireRamp(C);

      PARTS.draw(p, o, "crater", t, (vp, lt) => {
        const age = lt - (T_SLAM + 0.04);
        if (age >= 0 && age < 0.72) {
          drawPixelFloorCracks(vp, cracks, 74, age, 0.7, 38, C, stStone);
          if (age < 0.3) drawPixelShockRing(vp, 74, 0, 5 + 30 * outQuart(age / 0.3), 0.24, 3.4, age / 0.3, C, seed + 9);
          if (age < 0.08) drawPixelFlashDome(vp, 74, 0, 22 * (0.75 + 0.25 * (age / 0.08)), C, 1 - age / 0.08);
          drawPixelBillowPlume(vp, age, 0.72, FR, SMOKE_COOL, {
            x: 72, y: -8, rise: 22, tau: 0.24, n: 12,
            ring0: 3.0, ring1: 10.5, tube0: 4.5, tube1: 9.0,
            size0: 4.2, size1: 7.4, cool: 1.9, spread: 8.0, seed: seed + 19,
          });
          if (age < 0.11) drawPixelImpactStar(vp, 74, -2, spikes, 0.85 + 0.3 * (age / 0.11), 1 - (age / 0.11) * 0.7, C, 1 - age / 0.11);
        }
        pool.draw(vp, C, stStone, "front");
      });

      PARTS.draw(p, o, "counter", t, (vp, lt) => {
        if (lt >= 0 && lt < T_COUNTER + 0.03) drawPixelDragonLock(vp, -8, -6, clamp(lt / (T_COUNTER + 0.03)), true, C);
        drawCounterPass(vp, LAUNCH, lt - T_COUNTER, 0.32, C);
      });

      PARTS.draw(p, o, "plunge", t, (vp, lt) => {
        if (lt >= T_APEX && lt < T_SLAM) drawPixelDragonLock(vp, 36, -56, (lt - T_APEX) / (T_SLAM - T_APEX), false, C);
        drawCounterPass(vp, DROP, lt - T_SLAM, 0.3, C);
      });
    },
  };
}

export const act = bindTrajectoryToRig(
  [
    { kind: "coil", t: 0.04, from: [-8, 0], to: [-8, 0] },
    { kind: "dash_cut", t: T_COUNTER, dur: 0.16, from: [LAUNCH[0], LAUNCH[1]], to: [LAUNCH[2], LAUNCH[3]] },
    { kind: "apex_lock", t: T_APEX, dur: T_SLAM - T_APEX, from: [36, -56], to: [36, -56] },
    { kind: "plunge_slam", t: T_SLAM, dur: 0.06, from: [DROP[0], DROP[1]], to: [DROP[2], DROP[3]] },
  ],
  { weapon: "sword", targetX: 88, duration: DURATION, element: "ice" },
);
