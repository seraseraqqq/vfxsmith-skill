// Dragon Dash Triple Cut (Pixel-Particle Edition): 3-pass zig-zag swept-wing pixel dragon-spear
// dash slashes with jagged lightning-flame helices, apex fang-star freeze lock, and crushing plunge
// triggering Z-path pixel fireballs, cel-shaded 3D smoke, glowing floor cracks, sparks, and rocks.

import { bindTrajectoryToRig, ELEMENT_PRESETS } from "../runtime/index.js";
import {
  COMBO_PALETTES, SMOKE_COOL, WHITE, TAU, clamp, lerp, smooth,
  fit, defineParts, sparkle,
  outCubic, outQuart, outExpo, inCubic,
  evalThreeBeat, makeFireRamp, makeStone, makeImpactSpikes, makeFloorCracks,
  drawPixelSlash, drawPixelCutLine, drawPixelFlare, drawPixelSpeedLines,
  drawPixelImpactStar, drawPixelFlashDome, drawPixelShockRing, drawPixelFloorCracks,
  drawPixelBillowPlume, drawPixelSmokeSkirt,
  createPixelParticlePool,
} from "./lib/pixel-vfx-primitives.js";

const DURATION = 1.625; // Exact 39 frames @ 24fps
const T_PASS1 = 0.10;
const T_PASS2 = 0.36;
const T_FREEZE = 0.62;
const T_BURST = 0.72;

const PARTS = defineParts(
  [
    { id: "pass1", group: "Dragon Dash Pass 1", start: 0.0, pivot: [32, -20] },
    { id: "pass2", group: "Dragon Dash Pass 2", start: 0.0, pivot: [36, -46] },
    { id: "pass3", group: "Finisher Plunge Cut", start: 0.0, pivot: [34, -30] },
    { id: "fire", group: "Dragon Fire & Smoke", start: 0.0, pivot: [56, -22] },
    { id: "sparks", group: "Cracks & Sparks", start: 0.0, pivot: [72, -4] },
  ],
  { duration: DURATION, loop: false },
);

export const meta = {
  name: "Dragon dash triple cut",
  desc: "Raging Dragon triple-dash pixel-particle finisher: two swept-wing zig-zag dragon cuts, apex star lock, and plunge cut igniting Z-path fireballs, cracks, and 3D smoke.",
  tags: ["combat", "dragon", "dash", "triple-cut", "combo", "finisher", "fire", "pixel"],
  size: [160, 120],
  origin: [40, 96],
  fps: 24,
  duration: DURATION,
  beats: [T_PASS1 + 0.04, T_PASS2 + 0.04, T_FREEZE, T_BURST + 0.035],
  loop: false,
  bg: "ground",
  actor: 2,
  options: {
    palette: COMBO_PALETTES.DRAGON_BLAZE,
    element: "fire",
    helixScale: 1.0,
    seed: 1,
    ...PARTS.options,
  },
  controls: {
    element: { type: "select", label: "Element Preset", choices: Object.keys(ELEMENT_PRESETS) },
    helixScale: { type: "range", label: "Dragon wake width", min: 0.78, max: 1.22, step: 0.05 },
    palette: { label: "Dragon blaze ramp" },
    ...PARTS.controls,
  },
};

const P1 = [-16, -12, 76, -32, -8.0];
const P2 = [76, -34, -4, -60, 8.0];
const P3 = [-4, -60, 72, -2, -7.0];

// Draw a crisp pixel-art dragon-claw dash slash: unified blazing curved crescent + aligned spine cut + helix flame coils + swept V-fang head.
export function drawPixelDragonCut(p, x0, y0, x1, y1, arch, uTail, uHead, width, phase, flashK, splitGap, C) {
  if (uHead - uTail <= 0.02 || width < 0.7) return;
  const dx = x1 - x0, dy = y1 - y0;
  const len = Math.hypot(dx, dy) || 1;
  const ux = dx / len, uy = dy / len;
  const nx = -uy, ny = ux;
  const ang = Math.atan2(dy, dx);
  const n = C.length;

  // Unified razor dragon crescent curving along the EXACT SAME bow direction as `arch` (zero hollow almond loop!)
  if (splitGap < 0.52) {
    const wakeK = 1 - splitGap / 0.52;
    const ry = Math.max(9, Math.abs(arch) * 1.35);
    const signA = arch >= 0 ? 1 : -1;
    // Place ellipse center opposite the bow so the arc apex passes right through (mid + nx * arch)!
    const mx = (x0 + x1) * 0.5;
    const my = (y0 + y1) * 0.5;
    // In local ellipse space (rot = ang): x = cos(a)*rx, y = sin(a)*ry => world offset = ux*x + nx*y!
    // When arch > 0, we want +nx (y > 0 => sin(a) > 0 => a from PI to 0). When arch < 0, we want -nx (sin(a) < 0 => a from -PI to 0).
    const aStart = signA > 0 ? Math.PI : -Math.PI;
    const aEnd = 0;
    const a0 = lerp(aStart, aEnd, uTail);
    const a1 = lerp(aStart, aEnd, uHead);
    drawPixelSlash(p, mx, my, len * 0.5, ry, ang, a0, a1, width * 2.05 * wakeK, C, {
      hot: flashK,
      coolAge: splitGap * 0.85,
      serrate: 0.30,
      headBias: 1.5,
      tipPow: 0.62,
      seed: Math.round(Math.abs(x0 + y1)) + 7,
    });
  }

  // Jagged pixel double-helix flame-lightning coils weaving tight along the SAME curved spine
  if (splitGap < 0.38) {
    const SEGS = 16;
    const hK = 1 - splitGap * 2.5;
    for (let strand = 0; strand < 2; strand++) {
      const sOff = strand * Math.PI;
      let prevX = 0, prevY = 0;
      for (let i = 0; i <= SEGS; i++) {
        const q = i / SEGS;
        const u = lerp(uTail, uHead, q);
        const bow = arch * 1.35 * Math.sin(Math.PI * u);
        const env = Math.sin(Math.PI * q) * (0.45 + 0.75 * q);
        const wave = Math.sin(u * 14 - phase + sOff) * width * 1.15 * env * hK;
        const px = x0 + dx * u + nx * (bow + wave);
        const py = y0 + dy * u + ny * (bow + wave);
        if (i > 0) {
          const zFront = Math.cos(u * 14 - phase + sOff) > 0;
          const col = zFront ? (flashK > 0.35 ? WHITE : C[n - 2]) : C[3];
          p.line(prevX, prevY, px, py, col);
          if (zFront && env > 0.45) p.line(prevX, prevY + 1, px, py + 1, C[4]);
        }
        prevX = px;
        prevY = py;
      }
    }
  }

  // Blazing razor core spine riding right on top of the crescent arc (aligned curve = pure solid dragon slash!)
  drawPixelCutLine(p, x0, y0, x1, y1, uTail, uHead, width * 0.92, arch * 1.22, C, {
    hot: flashK,
    coolAge: splitGap * 0.9,
    splitGap,
  });

  // Aerodynamic swept-back V-fang pixel dragon head + supersonic flame speed-lines while dashing!
  if (splitGap <= 0.05 && flashK > 0.25) {
    const bowH = arch * 1.25 * Math.sin(Math.PI * uHead);
    const hx = x0 + dx * uHead + nx * bowH;
    const hy = y0 + dy * uHead + ny * bowH;
    const wLen = 20 * (0.55 + 0.45 * flashK);
    const wSpread = 9.0 * (0.6 + 0.4 * flashK);
    drawPixelCutLine(p, hx - ux * wLen + nx * wSpread, hy - uy * wLen + ny * wSpread, hx + ux * 2, hy + uy * 2, 0, 1, 3.8 * flashK, 0, C, { hot: flashK });
    drawPixelCutLine(p, hx - ux * wLen - nx * wSpread, hy - uy * wLen - ny * wSpread, hx + ux * 2, hy + uy * 2, 0, 1, 3.8 * flashK, 0, C, { hot: flashK });
    drawPixelSpeedLines(p, hx - ux * 28, hy - uy * 28, ang, 5, 11, 8, 16, 1 - flashK, C, Math.round(Math.abs(x1)) + 3);
    sparkle(p, hx, hy, 5 + 5 * flashK, WHITE, C[5], 0.78 * flashK);
  }
}

// Draw ground coil ignition glint or Beat-2 high-altitude apex dragon-star hit-stop lock.
export function drawPixelDragonLock(p, cx, cy, uPhase, isGround, C) {
  if (uPhase <= 0 || uPhase >= 1) return;
  if (isGround) {
    drawPixelSlash(p, cx + 4, -2, 22 * (1 - uPhase * 0.30), 5.8, 0, -0.4, 2.7, 5.6, C, { hot: uPhase, seed: 5 });
    drawPixelCutLine(p, cx - 8, cy + 4, cx + 30 * uPhase, cy - 8 * uPhase, 0, 1, 3.6, 0, C, { hot: uPhase });
    drawPixelFlare(p, cx, cy, 8 + 10 * uPhase, uPhase, C);
  } else {
    drawPixelCutLine(p, cx - 26, cy - 16, cx + 30, cy + 20, 0, 1, 4.6, 0, C, { hot: 1.0 });
    drawPixelCutLine(p, cx - 22, cy + 18, cx + 26, cy - 16, 0, 1, 4.0, 0, C, { hot: 1.0 });
    drawPixelFlare(p, cx, cy, 26, 1.0, C);
    sparkle(p, cx, cy, 11, WHITE, C[5], 0.88);
    p.glow(cx, cy, 32, WHITE, 0.78);
  }
}

export function create(o = {}) {
  const seed = o.seed ?? 1;
  const elem = o.element && ELEMENT_PRESETS[o.element] ? ELEMENT_PRESETS[o.element] : null;
  if (elem && act?.hits) for (const h of act.hits) h.skin = elem.skin;
  const helixK = clamp(o.helixScale ?? 1.0, 0.78, 1.22);
  const bounds = [-32, -88, 112, 18];
  const stStone = makeStone("#544963");

  const poolP1 = createPixelParticlePool({ seed: seed + 13, floorY: 0, bounds });
  const poolP2 = createPixelParticlePool({ seed: seed + 31, floorY: 0, bounds });
  const poolP3 = createPixelParticlePool({ seed: seed + 59, floorY: 0, bounds });
  const poolFire = createPixelParticlePool({ seed: seed + 83, floorY: 0, bounds });
  const poolSparks = createPixelParticlePool({ seed: seed + 107, floorY: 0, bounds });

  const impactSpikes = makeImpactSpikes(seed + 17, 9, 13, 27, true);
  const floorCracks = makeFloorCracks(seed + 41, 72, 5, 42, 7, -0.3);

  let p1Fired = false;
  let p2Fired = false;
  let p3Fired = false;
  let detFired = false;
  let lockAcc = 0;
  let t = 0;

  return {
    update(dt) {
      t += dt;
      const rem = Math.max(0.04, DURATION - t - 0.04);

      const st1 = PARTS.read(o, "pass1", t);
      const st2 = PARTS.read(o, "pass2", t);
      const st3 = PARTS.read(o, "pass3", t);
      const stFire = PARTS.read(o, "fire", t);
      const stSparks = PARTS.read(o, "sparks", t);

      if (!p1Fired && st1.lt >= T_PASS1 + 0.025) {
        p1Fired = true;
        if (st1.on) {
          poolP1.emitSparks(16, 40, -22, -0.65, 0.25, 110, 225, 0.18, 0.38, rem);
          poolP1.emitMotes(10, 62, -26, -0.5, 0.15, 95, 185, 0.16, 0.32, 1.1, rem);
          poolP1.emitEmbers(8, 36, -20, 26, 8, -15, 45, -55, -12, 0.32, 0.62, rem);
          poolP1.emitGlow(48, -22, 28, WHITE, 0.65, 0.15, rem);
        }
      }

      if (!p2Fired && st2.lt >= T_PASS2 + 0.025) {
        p2Fired = true;
        if (st2.on) {
          poolP2.emitSparks(16, 36, -46, Math.PI - 0.5, Math.PI + 0.3, 110, 225, 0.18, 0.38, rem);
          poolP2.emitMotes(10, 12, -54, Math.PI - 0.4, Math.PI + 0.25, 95, 185, 0.16, 0.32, 1.1, rem);
          poolP2.emitEmbers(8, 36, -46, 26, 8, -45, 15, -55, -12, 0.32, 0.62, rem);
          poolP2.emitGlow(38, -46, 28, WHITE, 0.65, 0.15, rem);
        }
      }

      if (st3.on && st3.lt >= T_FREEZE && st3.lt < T_BURST) {
        for (lockAcc += dt * 60; lockAcc >= 1; lockAcc--) {
          poolP3.emitStreaks(1, -8, -60, 14, 30, 0.06, 0.10, true, Math.max(0.04, T_BURST - st3.lt + 0.03));
        }
      }

      if (!p3Fired && st3.lt >= T_BURST) {
        p3Fired = true;
        if (st3.on) {
          poolP3.emitMotes(16, 42, -26, 0.2, 0.9, 120, 240, 0.16, 0.32, 1.2, rem);
          poolP3.emitGlow(52, -18, 30, WHITE, 0.80, 0.16, rem);
        }
      }

      if (!detFired && stFire.lt >= T_BURST + 0.035) {
        detFired = true;
        if (stFire.on) {
          // Fast-burning Z-path flame licks (burn out cleanly into wisps before smoke settles 鈥?zero floating orange dots!)
          poolFire.emitFireBalls(8, 72, -6, 10, 5, -55, 55, -110, -32, 0.18, 0.34, 3.0, 5.2, true, rem);
          poolFire.emitFireBalls(5, 46, -24, 8, 5, -40, 40, -90, -24, 0.16, 0.30, 2.5, 4.4, true, rem);
          poolFire.emitFireBalls(4, 20, -44, 6, 4, -35, 35, -80, -20, 0.15, 0.28, 2.2, 3.8, true, rem);
          poolFire.emitDust(11, 72, -2, -115, 70, -20, -3, 0.46, 0.85, 4.4, 8.2, rem);
          poolFire.emitEmbers(28, 58, -18, 30, 18, -55, 55, -112, -32, 0.46, 0.86, rem);
          const glowCol = (o.element && ELEMENT_PRESETS[o.element]?.ghost) || "#ff9d22";
          poolFire.emitGlow(72, -10, 54, glowCol, 0.74, 0.46, rem);
        }
        if (stSparks.on) {
          poolSparks.emitSparks(46, 72, -2, -Math.PI + 0.16, -0.22, 125, 295, 0.26, 0.70, rem);
          poolSparks.emitGrit(34, 72, -1, -Math.PI * 0.88, -0.22, 75, 215, 0.48, 0.82, rem);
          poolSparks.emitRocks(9, 72, -2, -110, 52, -225, -110, 0.52, 0.84, 1.4, 2.4, 0.45, rem);
          poolSparks.emitGlow(72, -4, 36, WHITE, 0.92, 0.14, rem);
        }
      }

      poolP1.update(dt, st1);
      poolP2.update(dt, st2);
      poolP3.update(dt, st3);
      poolFire.update(dt, stFire);
      poolSparks.update(dt, stSparks);
    },

    draw(p) {
      if (t >= DURATION - 0.025) return;
      const elem = o.element && ELEMENT_PRESETS[o.element] ? ELEMENT_PRESETS[o.element] : null;
      if (elem && act?.hits) for (const h of act.hits) h.skin = elem.skin;
      const elemPal = elem && o.palette === COMBO_PALETTES.DRAGON_BLAZE
        ? elem.palette
        : o.palette;
      const C = fit(elemPal, 8);
      const FR = makeFireRamp(C);

      const renderScarPass = (vp, lt, tStart, lifeDur, coords, pool) => {
        const beat = evalThreeBeat(lt, T_FREEZE, T_BURST, DURATION - 0.03, 0.10);
        const age = lt - tStart;
        if (age >= 0 && age < lifeDur) {
          const uLife = age / lifeDur;
          const uHead = outExpo(Math.min(1, (age + 0.015) / 0.072));
          const uTail = age > 0.07 ? smooth(0.07, lifeDur, age) * 0.72 : 0;
          const splitGap = smooth(0.45, 0.98, uLife) * 0.72;
          const wNow = (age < 0.09 ? lerp(8.2, 5.2, age / 0.09) : lerp(5.2, 0.8, smooth(0.25, 1.0, uLife))) * helixK;
          const flashK = age < 0.095 ? 1 - (age / 0.095) * 0.7 : beat.inFreeze ? 0.35 : 0;
          drawPixelDragonCut(
            vp,
            coords[0],
            coords[1],
            coords[2],
            coords[3],
            coords[4],
            uTail,
            uHead,
            wNow,
            beat.holdT * 28,
            flashK,
            splitGap,
            C,
          );
        }
        pool.draw(vp, C, stStone);
      };

      // 1. Back layer: glowing floor cracks, shockwave ring & dust
      PARTS.draw(p, o, "sparks", t, (vp, lt) => {
        const beat = evalThreeBeat(lt, T_FREEZE, T_BURST, DURATION - 0.03, 0.10);
        if (beat.inBurst && beat.burstAge >= 0.035) {
          const age = beat.burstAge - 0.035;
          drawPixelFloorCracks(vp, floorCracks, 72, age, 0.82, 42, C, stStone);
          if (age < 0.36) {
            const u = age / 0.36;
            drawPixelShockRing(vp, 72, 0, 6 + 34 * outQuart(u), 0.24, 3.8, u, C, seed + 19);
          }
        }
        poolSparks.draw(vp, C, stStone, "back");
      });

      // 2. Z-Path Pixel Fireballs & Silhouette-Fused 3D Billowing Smoke
      PARTS.draw(p, o, "fire", t, (vp, lt) => {
        const beat = evalThreeBeat(lt, T_FREEZE, T_BURST, DURATION - 0.03, 0.10);
        poolFire.draw(vp, C, stStone, "back");
        if (beat.inBurst && beat.burstAge >= 0.035) {
          const fAge = beat.burstAge - 0.035;
          if (fAge < 0.09) {
            drawPixelFlashDome(vp, 72, 0, 26 * (0.72 + 0.28 * (fAge / 0.09)), C, 1 - fAge / 0.09);
          }
          if (fAge < 0.82) {
            const su = fAge / 0.82;
            const sFade = Math.min(1, fAge * 13) * Math.pow(1 - smooth(0.48, 1.0, su), 1.35);
            const sGlow = clamp(1 - su * 2.0) * 0.80;
            const skirtDef = [
              [52, -3, 6.2],
              [63, -4, 7.8],
              [74, -4, 8.4],
              [84, -3, 6.4],
            ];
            const skirtLobes = skirtDef.map(([sx, sy, sr]) => ({
              x: sx + (sx - 68) * 0.26 * outCubic(su),
              y: sy - 4.0 * outCubic(su),
              r: sr * (0.68 + 0.46 * outCubic(su)) * (0.58 + 0.42 * sFade),
            }));
            drawPixelSmokeSkirt(vp, skirtLobes, FR, SMOKE_COOL, sGlow, sFade);
          }
          drawPixelBillowPlume(vp, fAge, 0.84, FR, SMOKE_COOL, {
            x: 70,
            y: -10,
            rise: 26,
            tau: 0.28,
            n: 16,
            ring0: 3.5,
            ring1: 12.5,
            tube0: 5.0,
            tube1: 10.8,
            size0: 4.8,
            size1: 8.6,
            cool: 1.85,
            spread: 9.0,
            seed: seed + 37,
          });
        }
        poolFire.draw(vp, C, stStone, "front");
      });

      // 3. Pass 1 & Pass 2 Swept-Wing Dragon Dash Crescents (each whips across & shatters cleanly as the next ignites!)
      PARTS.draw(p, o, "pass1", t, (vp, lt) => {
        if (lt >= 0 && lt < T_PASS1 + 0.03) {
          drawPixelDragonLock(vp, -14, -12, clamp(lt / (T_PASS1 + 0.03)), true, C);
        }
        renderScarPass(vp, lt, T_PASS1, 0.34, P1, poolP1);
      });

      PARTS.draw(p, o, "pass2", t, (vp, lt) => {
        renderScarPass(vp, lt, T_PASS2, 0.34, P2, poolP2);
      });

      // 4. Apex Dragon-Star Hit-Stop Lock & Pass 3 Crushing Plunge Cut
      PARTS.draw(p, o, "pass3", t, (vp, lt) => {
        if (lt >= T_FREEZE && lt < T_BURST) {
          drawPixelDragonLock(vp, -4, -60, (lt - T_FREEZE) / (T_BURST - T_FREEZE), false, C);
        }
        renderScarPass(vp, lt, T_BURST, 0.32, P3, poolP3);
      });

      // 5. Foreground Impact Star, Bouncing Sparks, Grit & Tumbling Molten Rocks
      PARTS.draw(p, o, "sparks", t, (vp, lt) => {
        const beat = evalThreeBeat(lt, T_FREEZE, T_BURST, DURATION - 0.03, 0.10);
        if (beat.inBurst && beat.burstAge >= 0.035 && beat.burstAge < 0.145) {
          const u = (beat.burstAge - 0.035) / 0.11;
          drawPixelImpactStar(vp, 72, -2, impactSpikes, 0.85 + 0.35 * u, 1 - u * 0.72, C, 1 - u);
        }
        poolSparks.draw(vp, C, stStone, "front");
      });
    },
  };
}

// Automatically bind a 3D-to-pixel IK skeletal fighter directly onto the 3-pass Z-dash waypoints (P1 -> P2 -> Apex Lock -> P3 Plunge).
export const act = bindTrajectoryToRig(
  [
    { kind: "coil", t: 0.06, from: [-14, 0], to: [-14, 0] },
    { kind: "dash_cut", t: T_PASS1, dur: 0.14, from: [P1[0], P1[1]], to: [P1[2], P1[3]] },
    { kind: "air_reverse_cut", t: T_PASS2, dur: 0.16, from: [P2[0], P2[1]], to: [P2[2], P2[3]] },
    { kind: "apex_lock", t: T_FREEZE, dur: T_BURST - T_FREEZE, from: [-4, -60], to: [-4, -60] },
    { kind: "plunge_slam", t: T_BURST, dur: 0.06, from: [P3[0], P3[1]], to: [P3[2], P3[3]] },
  ],
  { weapon: "sword", targetX: 88, duration: DURATION, element: "fire" },
);

