// Skeletal animation & VFX action-binding algorithm.
// Bridges procedural pixel VFX (meta.beats / defineParts / chain) with the 3D-to-pixel IK skeleton (rig.js / act.js):
//   1. rigSockets(pose)            -> exact screen-space 3D sockets (feet, chest, handN, weaponGrip, weaponMid, weaponTip)
//   2. clampPoseReach(pose)        -> anatomical IK reach guard using shortfall(pose)
//   3. synthesizeActionForVfx(...) -> beat-synchronized wind-up / strike / hit-stop / follow-through / recovery keyframes
//   4. bindLinkedCombo(stages)     -> chains multiple atomic VFX + skeletal choreography + socket anchoring + element coupling
//   5. exportRigBinding(mod)       -> engine-ready JSON (Godot / Unity / custom 2D rig) with per-frame sockets & beats

import { clamp } from "./math.js";
import { STAND, skeleton, shortfall } from "./rig.js";
import { poseAt, actTiming, actSpan } from "./act.js";
import { READY } from "./poses.js";
import { chain } from "./chain.js";

// Weapon tip distances along the weapon local axis (matching runtime/rig.js WEAPONS geometry).
export const WEAPON_METRICS = {
  sword: { grip: 0, mid: 15.5, tip: 28.2 },
  greatsword: { grip: 0, mid: 18.5, tip: 34.2 },
  dagger: { grip: 0, mid: 7.5, tip: 12.6 },
  spear: { grip: 0, mid: 24, tip: 47 },
  hammer: { grip: 0, mid: 18, tip: 28 },
  scythe: { grip: 0, mid: 20, tip: 32 },
  claw: { grip: 0, mid: 6, tip: 9.5 },
  bow: { grip: 0, mid: 6, tip: 13 },
  pistol: { grip: 0, mid: 5, tip: 9.5 },
  launcher: { grip: 0, mid: 11, tip: 22.4 },
  handle: { grip: 0, mid: 3, tip: 6.4 },
};

// Default elemental palette + hit-skin presets shared across linked VFX and skeletal hit reactions.
export const ELEMENT_PRESETS = {
  fire: {
    label: "Dragon Blaze",
    palette: ["#2a0c10", "#6c1816", "#ba3018", "#f06218", "#ff9d22", "#ffd242", "#fff5a8", "#ffffff"],
    accent: ["#2a0b12", "#68161a", "#b4271c", "#eb521c", "#ff8d24", "#ffc83d", "#fff29c", "#ffffff"],
    scorch: ["#120c10", "#291818", "#5e1e12", "#c84414", "#ff9d2e"],
    skin: "char",
    ghost: "#ff8833",
  },
  ice: {
    label: "Tempest Cyan",
    palette: ["#0a1c36", "#143d70", "#1d6cb3", "#35a4eb", "#70d4ff", "#b5ecff", "#e6faff", "#ffffff"],
    accent: ["#0a1c36", "#143d70", "#1d6cb3", "#35a4eb", "#70d4ff", "#b5ecff", "#e6faff", "#ffffff"],
    scorch: ["#0d172a", "#1b3358", "#356ba3", "#7ecdf2", "#e0f9ff"],
    skin: "ice",
    ghost: "#70d4ff",
  },
  void: {
    label: "Phantom Violet",
    palette: ["#180828", "#3e115e", "#7a1fa0", "#b63be0", "#df6bff", "#f4a8ff", "#fce0ff", "#ffffff"],
    accent: ["#180828", "#3e115e", "#7a1fa0", "#b63be0", "#df6bff", "#f4a8ff", "#fce0ff", "#ffffff"],
    scorch: ["#0c0614", "#221036", "#4f1c7a", "#9c3ed9", "#f2a6ff"],
    skin: "shadow",
    ghost: "#df6bff",
  },
  jade: {
    label: "Cyclone Jade",
    palette: ["#092429", "#0e4d50", "#16827c", "#26bd9f", "#5ce8be", "#a4ffdc", "#dcfff0", "#ffffff"],
    accent: ["#092429", "#0e4d50", "#16827c", "#26bd9f", "#5ce8be", "#a4ffdc", "#dcfff0", "#ffffff"],
    scorch: ["#071c1e", "#0e4042", "#16756f", "#32c4a0", "#a4ffdc"],
    skin: "poison",
    ghost: "#5ce8be",
  },
};

function rotateY3(v, yaw) {
  const c = Math.cos(-yaw);
  const s = Math.sin(-yaw);
  return [c * v[0] + s * v[2], v[1], -s * v[0] + c * v[2]];
}

/**
 * Compute exact screen-space 3D attachment sockets for a pose (in VFX local space: x right, y down, origin at (0,0)).
 * Includes all skeletal joints plus weaponGrip / weaponMid / weaponTip derived from rig.js weapon axis math.
 */
export function rigSockets(pose) {
  const q = { ...STAND, ...pose };
  const rx = q.x ?? 0;
  const ry = q.y ?? 0;
  const sk = skeleton(q);
  const offset = (pt) => [
    Math.round((pt[0] + rx) * 100) / 100,
    Math.round((pt[1] + ry) * 100) / 100,
    Math.round(pt[2] * 100) / 100,
  ];

  const joints = Object.fromEntries(Object.entries(sk.joints).map(([k, v]) => [k, offset(v)]));
  const feet = [Math.round(rx * 100) / 100, Math.round(ry * 100) / 100, 0];

  // Weapon axis in rig.js: [cos(sa)*wl, -sin(sa)*wl, sqrt(1-wl^2)*wz] in Y-up space, then turned by yaw.
  const sa = q.sa ?? 0;
  const wl = clamp(q.wl ?? 1, 0, 1);
  const wz = q.wz ?? 1;
  const axisYUp = [Math.cos(sa) * wl, -Math.sin(sa) * wl, Math.sqrt(Math.max(0, 1 - wl * wl)) * wz];
  const wholeYaw = (q.yaw ?? 0) + (q.face === -1 ? Math.PI : 0);
  const turnedYUp = wholeYaw ? rotateY3(axisYUp, wholeYaw) : axisYUp;
  // Convert Y-up axis to screen Y-down axis.
  const axisScreen = [turnedYUp[0], -turnedYUp[1], turnedYUp[2]];

  const wm = WEAPON_METRICS[q.weapon] || WEAPON_METRICS.sword;
  const handN = joints.handN;
  const alongWeapon = (dist) => [
    Math.round((handN[0] + axisScreen[0] * dist) * 100) / 100,
    Math.round((handN[1] + axisScreen[1] * dist) * 100) / 100,
    Math.round((handN[2] + axisScreen[2] * dist) * 100) / 100,
  ];

  return {
    feet,
    pelvis: joints.pelvis,
    chest: joints.chest,
    head: joints.head,
    crown: joints.crown,
    shoulderN: joints.shoulderN,
    elbowN: joints.elbowN,
    handN,
    handF: joints.handF,
    weaponGrip: alongWeapon(wm.grip),
    weaponMid: alongWeapon(wm.mid),
    weaponTip: alongWeapon(wm.tip),
    weaponAxis: axisScreen,
    joints,
    bones: sk.bones,
  };
}

/**
 * Anatomically guard any pose so IK arm targets never over-stretch beyond fixed bone lengths.
 * Pulls near/far hand targets gently toward the shoulder origin until shortfall(pose) <= maxShortfall.
 */
export function clampPoseReach(pose, maxShortfall = 1.5) {
  const out = { ...pose };
  if (shortfall(out) <= maxShortfall) return out;
  const shoulderY = -28 + (out.crouch ?? 0);
  const shoulderX = (out.lean ?? 0) * 0.4;
  for (let iter = 0; iter < 12; iter++) {
    if (shortfall(out) <= maxShortfall) break;
    if (typeof out.fx === "number" && typeof out.fy === "number") {
      out.fx = shoulderX + (out.fx - shoulderX) * 0.92;
      out.fy = shoulderY + (out.fy - shoulderY) * 0.92;
    }
    if (!out.two && typeof out.bx === "number" && typeof out.by === "number") {
      out.bx = shoulderX + (out.bx - shoulderX) * 0.92;
      out.by = shoulderY + (out.by - shoulderY) * 0.92;
    }
  }
  return out;
}

/**
 * Beat-driven procedural choreography templates for binding a VFX archetype to the 3D-to-pixel skeleton.
 * Each archetype returns normalized phase poses around `beat` (impact / activation time, in seconds).
 */
export const ACTION_ARCHETYPES = {
  cast: ({ weapon = "sword", x = 0, step = 2 }) => ({
    windup: 0.18,
    follow: 0.24,
    recover: 0.16,
    poses: (t0, beat) => [
      [t0 - 0.16, { ...READY, weapon, x, crouch: 4, lean: -2, fx: -4, fy: -26, bx: 10, by: -24, sa: -1.45, ffx: 6, fbx: -8 }],
      [beat - 0.04, { ...READY, weapon, x: x + step * 0.5, crouch: 6, lean: -1, fx: 2, fy: -34, bx: 12, by: -27, sa: -1.55, wl: 0.92, ffx: 7, fbx: -9 }, "out"],
      [beat + 0.14, { ...READY, weapon, x: x + step, crouch: 5, lean: 2, fx: 6, fy: -32, bx: 13, by: -26, sa: -1.2, ffx: 8, fbx: -8 }],
      [beat + 0.26, { ...READY, weapon, x: x + step, crouch: 3, lean: 1, fx: 8, fy: -22, bx: 9, by: -22, sa: -0.6, ffx: 7, fbx: -7 }],
    ],
    hit: null,
    dust: (beat) => [{ t: beat, x: x + step, dir: -1, count: 5 }],
  }),

  slash_horiz: ({ weapon = "sword", x = 0, step = 12, hitSkin = "flash" }) => ({
    windup: 0.18,
    follow: 0.24,
    recover: 0.22,
    poses: (t0, beat) => [
      [t0 - 0.16, { ...READY, weapon, x, crouch: 4, lean: -4, fx: -11, fy: -31, bx: 8, by: -22, sa: -2.45, wl: 0.86, ffx: 6, fbx: -9 }],
      [beat - 0.03, { ...READY, weapon, x: x + step * 0.35, crouch: 5, lean: -2, fx: -9, fy: -33, bx: 10, by: -24, sa: -2.75, wl: 0.8, ffx: 8, fbx: -10 }, "in"],
      [beat + 0.01, { ...READY, weapon, x: x + step, crouch: 5, lean: 7, fx: 13, fy: -22, bx: -6, by: -19, sa: 0.22, wl: 1, ffx: 10, fbx: -11, ghost: true }, "out"],
      [beat + 0.15, { ...READY, weapon, x: x + step + 2, crouch: 4, lean: 5, fx: 12, fy: -17, bx: -4, by: -18, sa: 0.55, wl: 0.94, ffx: 10, fbx: -9 }],
    ],
    hit: (beat, targetX) => ({ t: beat + 0.01, stop: 0.048, shake: 0.11, amp: 2.2, push: 1.4, straw: 9, skin: hitSkin, at: targetX }),
    dust: (beat) => [{ t: beat, x: x + step * 0.4, dir: -1, count: 6 }],
  }),

  slash_up: ({ weapon = "sword", x = 0, step = 10, hitSkin = "flash" }) => ({
    windup: 0.16,
    follow: 0.24,
    recover: 0.2,
    poses: (t0, beat) => [
      [t0 - 0.14, { ...READY, weapon, x, crouch: 8, lean: 5, fx: -6, fy: -12, bx: 8, by: -17, sa: 2.35, wl: 0.85, ffx: 8, fbx: -10 }],
      [beat - 0.02, { ...READY, weapon, x: x + step * 0.5, crouch: 6, lean: 3, fx: 4, fy: -15, bx: 5, by: -20, sa: 1.2, wl: 0.95, ffx: 9, fbx: -10 }, "in"],
      [beat + 0.01, { ...READY, weapon, x: x + step, y: -3, crouch: 1, lean: -2, fx: 10, fy: -36, bx: -6, by: -21, sa: -1.18, wl: 1, toeF: true, ffx: 8, fbx: -8, ghost: true }, "out"],
      [beat + 0.16, { ...READY, weapon, x: x + step + 1, y: 0, crouch: 3, lean: 1, fx: 9, fy: -32, bx: -3, by: -21, sa: -0.95, ffx: 8, fbx: -8 }],
    ],
    hit: (beat, targetX) => ({ t: beat + 0.01, stop: 0.052, shake: 0.12, amp: 2.5, push: 1.6, straw: 10, skin: hitSkin, at: targetX }),
    dust: (beat) => [{ t: beat, x: x + step * 0.5, dir: -1, count: 6 }],
  }),

  cleave_heavy: ({ weapon = "sword", x = 0, step = 14, hitSkin = "char" }) => ({
    windup: 0.26,
    follow: 0.34,
    recover: 0.3,
    poses: (t0, beat) => [
      [t0 - 0.24, { ...READY, weapon, two: true, x, crouch: 6, lean: -3, fx: -5, fy: -34, sa: -2.25, wl: 0.9, ffx: 6, fbx: -10 }],
      [beat - 0.08, { ...READY, weapon, two: true, x: x + step * 0.45, y: -6, crouch: 2, lean: -5, fx: -2, fy: -38, sa: -1.95, wl: 0.95, toeF: true, toeB: true, ffx: 5, fbx: -8 }, "out"],
      [beat + 0.01, { ...READY, weapon, two: true, x: x + step, y: 0, crouch: 9, lean: 10, fx: 13, fy: -13, sa: 0.52, wl: 1, ffx: 12, fbx: -12, ghost: true }, "in"],
      [beat + 0.22, { ...READY, weapon, two: true, x: x + step + 2, y: 0, crouch: 8, lean: 8, fx: 12, fy: -14, sa: 0.58, ffx: 12, fbx: -11 }],
    ],
    hit: (beat, targetX) => ({ t: beat + 0.01, stop: 0.085, shake: 0.18, amp: 3.6, push: 2.8, straw: 16, skin: hitSkin, at: targetX }),
    dust: (beat) => [
      { t: beat, x: x + step + 10, dir: 1, count: 10 },
      { t: beat, x: x + step - 4, dir: -1, count: 7 },
    ],
  }),

  thrust: ({ weapon = "sword", x = 0, step = 15, hitSkin = "flash" }) => ({
    windup: 0.16,
    follow: 0.22,
    recover: 0.22,
    poses: (t0, beat) => [
      [t0 - 0.14, { ...READY, weapon, x, crouch: 6, lean: -3, fx: -8, fy: -21, bx: 9, by: -22, sa: -0.05, wl: 0.92, ffx: 6, fbx: -11 }],
      [beat + 0.01, { ...READY, weapon, x: x + step, crouch: 6, lean: 9, fx: 14, fy: -23, bx: -7, by: -20, sa: 0.02, wl: 1, ffx: 12, fbx: -12, ghost: true }, "out"],
      [beat + 0.16, { ...READY, weapon, x: x + step + 1, crouch: 5, lean: 6, fx: 12, fy: -22, bx: -4, by: -20, sa: 0.08, ffx: 11, fbx: -10 }],
    ],
    hit: (beat, targetX) => ({ t: beat + 0.01, stop: 0.055, shake: 0.12, amp: 2.4, push: 1.9, straw: 11, skin: hitSkin, at: targetX }),
    dust: (beat) => [{ t: beat, x: x + step * 0.3, dir: -1, count: 7 }],
  }),
};

/**
 * Bind a single authored VFX module to a skeletal action track automatically from its impact beat.
 * Returns a complete `act` object compatible with runtime/act.js (`createAct`, `actTiming`, `actBounds`).
 */
export function synthesizeActionForVfx(vfxMod, opts = {}) {
  const meta = vfxMod.meta || {};
  const actionType = opts.action || "slash_horiz";
  const builder = ACTION_ARCHETYPES[actionType] || ACTION_ARCHETYPES.slash_horiz;
  const weapon = opts.weapon || "sword";
  const x = opts.x ?? 0;
  const step = opts.step ?? 10;
  const beat = opts.beat ?? meta.beats?.[0] ?? Math.min(0.18, (meta.duration ?? 0.6) * 0.3);
  const targetX = opts.targetX ?? x + step + 46;
  const hitSkin = opts.hitSkin ?? ELEMENT_PRESETS[opts.element]?.skin ?? "flash";

  const tpl = builder({ weapon, x, step, hitSkin });
  const rawPoses = tpl.poses(0, beat);
  const recoveryT = Math.max((meta.duration ?? 0.6) + 0.1, beat + tpl.follow + tpl.recover);
  const restPose = { ...READY, weapon, x: x + step, fx: 10, fy: -18, bx: 7, by: -20, sa: 0.32 };

  const poses = [...rawPoses, [recoveryT, restPose]].map(([t, p, how]) =>
    how ? [t, clampPoseReach(p), how] : [t, clampPoseReach(p)],
  );

  const hits = tpl.hit ? [tpl.hit(beat, targetX)] : [];
  const dust = tpl.dust ? tpl.dust(beat) : [];

  return {
    target: { x: targetX },
    poses,
    hits,
    dust,
  };
}

/**
 * Bind a multi-stage linked VFX sequence to a continuous skeletal character choreography.
 *
 * Each stage entry:
 * {
 *   id: "stage1",
 *   fx: module,
 *   t: 0.0,                     // stage start time in combo timeline (seconds)
 *   beatOffset: 0.14,           // local impact/peak beat inside stage.fx
 *   action: "cast" | "slash_horiz" | "slash_up" | "cleave_heavy" | "thrust" | null,
 *   step: 10,                   // forward footwork step during this stage
 *   anchor: "feet" | "handN" | "weaponTip" | "target" | "origin",
 *   offset: [dx, dy],           // optional pixel nudge from socket anchor
 *   until: Infinity,            // optional stage cut-off time
 *   opts: (comboOpts, elem) => ({ ... }),
 * }
 *
 * Returns `{ act, create, bindingSpec }` where `act` drives runtime/act.js and `create` drives chain().
 */
export function bindLinkedCombo(stages, config = {}) {
  const weapon = config.weapon || "sword";
  const defaultElement = config.element || "fire";
  const targetX = config.targetX ?? 92;
  const recoveryPad = config.recoveryPad ?? 0.42;

  const poses = [];
  const hits = [];
  const dust = [];
  const stageBindings = [];

  let cursorX = config.startX ?? 0;
  let lastActionEnd = 0;

  for (const st of stages) {
    const startT = st.t ?? 0;
    const fxMeta = st.fx?.meta || {};
    const localBeat = st.beatOffset ?? fxMeta.beats?.[0] ?? 0.12;
    const globalBeat = startT + localBeat;
    const step = st.step ?? 0;
    const actionName = st.action ?? null;

    if (actionName && ACTION_ARCHETYPES[actionName]) {
      const skin = st.hitSkin ?? ELEMENT_PRESETS[defaultElement]?.skin ?? "flash";
      const tpl = ACTION_ARCHETYPES[actionName]({ weapon, x: cursorX, step, hitSkin: skin });
      const stagePoses = tpl.poses(startT, globalBeat);

      for (const key of stagePoses) {
        const [kt, kp, how] = key;
        const clamped = clampPoseReach(kp);
        // Keep strictly non-decreasing timestamps when chaining tight combos.
        const prevT = poses.length ? poses[poses.length - 1][0] : -Infinity;
        if (kt <= prevT + 0.015) continue;
        poses.push(how ? [kt, clamped, how] : [kt, clamped]);
      }

      if (tpl.hit && st.hit !== false) {
        hits.push(tpl.hit(globalBeat, targetX));
      }
      if (tpl.dust) {
        dust.push(...tpl.dust(globalBeat));
      }

      cursorX += step;
      lastActionEnd = Math.max(lastActionEnd, globalBeat + tpl.follow);
    }

    stageBindings.push({
      id: st.id || fxMeta.name || "stage",
      startT,
      globalBeat,
      action: actionName,
      anchor: st.anchor || "feet",
      offset: st.offset || [0, 0],
      actorXAtStart: cursorX - step,
      actorXAtBeat: cursorX,
      stage: st,
    });
  }

  // Final settle pose back to combat READY.
  const endT = Math.max(
    lastActionEnd + recoveryPad,
    ...stages.map((s) => (s.t ?? 0) + (s.fx?.meta?.duration ?? 0.5)),
  );
  poses.push([
    endT,
    clampPoseReach({
      ...READY,
      weapon,
      x: cursorX - 2,
      fx: 10,
      fy: -18,
      bx: 8,
      by: -20,
      sa: 0.34,
    }),
  ]);

  // Resolve exact pixel-space anchor coordinates for each VFX cue by sampling the bound skeleton at its beat!
  const resolvedAnchors = stageBindings.map((sb) => {
    const sampleT = sb.anchor === "feet" || sb.anchor === "origin" ? sb.startT : sb.globalBeat;
    const sampledPose = poseAt(poses, sampleT);
    const sockets = rigSockets(sampledPose);
    const [ox, oy] = sb.offset;

    let ax = 0;
    let ay = 0;
    if (sb.anchor === "feet") {
      ax = sockets.feet[0] + ox;
      ay = sockets.feet[1] + oy;
    } else if (sb.anchor === "handN") {
      ax = sockets.handN[0] + ox;
      ay = sockets.handN[1] + oy;
    } else if (sb.anchor === "weaponTip") {
      ax = sockets.weaponTip[0] + ox;
      ay = sockets.weaponTip[1] + oy;
    } else if (sb.anchor === "chest") {
      ax = sockets.chest[0] + ox;
      ay = sockets.chest[1] + oy;
    } else if (sb.anchor === "target") {
      ax = targetX + ox;
      ay = oy;
    } else {
      ax = ox;
      ay = oy;
    }

    return {
      ...sb,
      resolvedX: Math.round(ax),
      resolvedY: Math.round(ay),
      sampledSockets: sockets,
    };
  });

  const act = {
    target: { x: targetX },
    poses,
    hits,
    dust,
  };

  // Factory compatible with pixelfx create(o) — dynamically forwards element palette & options to every linked atom!
  const create = (o = {}) => {
    const elemKey = o.element && ELEMENT_PRESETS[o.element] ? o.element : defaultElement;
    const elem = ELEMENT_PRESETS[elemKey];

    // Also update hit skins dynamically so switching fire -> ice -> lightning -> void tints the target!
    for (const h of act.hits) {
      if (h) h.skin = elem.skin;
    }

    const cues = resolvedAnchors.map((ra) => {
      const st = ra.stage;
      const stageOpts = typeof st.opts === "function" ? st.opts(o, elem, elemKey) : st.opts || {};
      return {
        fx: st.fx,
        t: ra.startT,
        until: st.until ?? Infinity,
        x: ra.resolvedX,
        y: ra.resolvedY,
        flip: !!st.flip,
        palette: elem.palette,
        ...stageOpts,
      };
    });

    return chain(cues)(o);
  };

  return {
    act,
    create,
    duration: endT,
    bindingSpec: {
      weapon,
      targetX,
      stages: resolvedAnchors.map((ra) => ({
        id: ra.id,
        t: ra.startT,
        beat: ra.globalBeat,
        action: ra.action,
        anchor: ra.anchor,
        resolvedAnchor: [ra.resolvedX, ra.resolvedY],
      })),
    },
  };
}

/**
 * Trajectory-Driven Skeletal Choreography Binder.
 * Automatically binds a 3D-to-pixel IK character to a multi-pass / aerial / plunge VFX's exact spatial path.
 *
 * Each waypoint segment:
 * {
 *   kind: "coil" | "dash_cut" | "air_reverse_cut" | "apex_lock" | "plunge_slam",
 *   t: 0.10,                 // beat / arrival start time (seconds)
 *   dur: 0.10,               // travel duration (seconds)
 *   from: [x0, y0],          // VFX trajectory start (local space, y negative up)
 *   to: [x1, y1],            // VFX trajectory end
 *   hit: { stop, shake, amp, push, straw } | false,
 * }
 *
 * Solves root travel (x, y), automatic facing flip (`face: -1` on reverse airborne passes),
 * tangent-aligned weapon angles (`sa`), after-image ghosts, hit-stop freeze frames, and anatomical IK reach.
 */
export function bindTrajectoryToRig(segments, config = {}) {
  const weapon = config.weapon || "sword";
  const targetX = config.targetX ?? 88;
  const duration = config.duration ?? 1.625;
  const hitSkin = config.hitSkin ?? ELEMENT_PRESETS[config.element || "fire"]?.skin ?? "char";

  const poses = [];
  const hits = [];
  const dust = [];
  const pushPose = (t, pose, how) => {
    const clamped = clampPoseReach(pose);
    const prevT = poses.length ? poses[poses.length - 1][0] : -Infinity;
    const safeT = t <= prevT + 0.01 ? prevT + 0.012 : t;
    poses.push(how ? [safeT, clamped, how] : [safeT, clamped]);
  };

  let lastX = 0;

  for (const seg of segments) {
    const t0 = seg.t ?? 0;
    const dur = seg.dur ?? 0.1;
    const [x0, y0] = seg.from || [0, 0];
    const [x1, y1] = seg.to || [x0, y0];
    const dx = x1 - x0;
    const dy = y1 - y0;
    const face = seg.face ?? (dx < -4 ? -1 : 1);
    const localDx = dx * face;
    const tangentAng = clamp(Math.atan2(dy, Math.max(8, Math.abs(localDx))), -1.35, 1.15);

    if (seg.kind === "coil") {
      // Ground crouch anticipation before ignition.
      pushPose(t0 - 0.14, { ...READY, weapon, x: x0, y: 0, crouch: 4, lean: -2, fx: -6, fy: -24, bx: 9, by: -20, sa: -2.2, ffx: 6, fbx: -9 });
      pushPose(t0, { ...READY, weapon, x: x0, y: 0, crouch: 9, lean: 7, fx: -10, fy: -18, bx: 10, by: -17, sa: -2.65, wl: 0.88, ffx: 9, fbx: -11 }, "in");
      dust.push({ t: t0 + 0.02, x: x0 - 4, dir: -1, count: 6 });
      lastX = x0;
    } else if (seg.kind === "dash_cut") {
      // High-speed forward dash cut with ghost trail & blade aligned along trajectory tangent.
      const midX = (x0 + x1) * 0.5;
      const midY = Math.min(0, (y0 + y1) * 0.5 + 14);
      const endY = Math.min(0, y1 + 16);
      pushPose(t0 + dur * 0.45, {
        ...READY, weapon, face, x: midX, y: midY, crouch: 6, lean: 10,
        fx: 13, fy: -22, bx: -7, by: -18, sa: tangentAng, wl: 1,
        toeF: true, ffx: 10, fbx: -12, ghost: true,
      }, "out");
      pushPose(t0 + dur, {
        ...READY, weapon, face, x: x1 - 8 * face, y: endY, crouch: 5, lean: 7,
        fx: 12, fy: -19, bx: -5, by: -18, sa: tangentAng + 0.25, wl: 0.95,
        ffx: 9, fbx: -10, ghost: true,
      });
      if (seg.hit !== false) {
        hits.push({
          t: t0 + dur * 0.5, stop: 0.04, shake: 0.09, amp: 2.0, push: 1.3, straw: 8, skin: hitSkin, at: targetX,
          ...(typeof seg.hit === "object" ? seg.hit : {}),
        });
      }
      dust.push({ t: t0 + 0.01, x: x0, dir: -face, count: 7 });
      lastX = x1 - 8 * face;
    } else if (seg.kind === "air_reverse_cut") {
      // Reverse airborne Z-dash flipping `face = -1` mid-air across the upper arc.
      const startY = Math.min(-4, y0 + 18);
      const midX = (x0 + x1) * 0.5;
      const midY = Math.min(-10, (y0 + y1) * 0.5 + 18);
      const endY = Math.min(-16, y1 + 20);
      pushPose(t0 - 0.04, {
        ...READY, weapon, face: -1, x: x0 - 4, y: startY, crouch: 4, lean: -3,
        fx: -8, fy: -28, bx: 8, by: -20, sa: -2.2, toeF: true, toeB: true, ffx: 5, fbx: -8,
      });
      pushPose(t0 + dur * 0.55, {
        ...READY, weapon, face: -1, x: midX, y: midY, crouch: 5, lean: 9,
        fx: 13, fy: -25, bx: -6, by: -19, sa: tangentAng, wl: 1,
        toeF: true, toeB: true, ffx: 8, fbx: -10, ghost: true,
      }, "out");
      pushPose(t0 + dur, {
        ...READY, weapon, face: -1, x: x1, y: endY, crouch: 4, lean: 4,
        fx: 11, fy: -28, bx: -4, by: -20, sa: tangentAng - 0.2, toeF: true, ffx: 6, fbx: -8,
      });
      if (seg.hit !== false) {
        hits.push({
          t: t0 + dur * 0.45, stop: 0.042, shake: 0.1, amp: 2.2, push: -1.1, straw: 9, skin: hitSkin, at: targetX,
          ...(typeof seg.hit === "object" ? seg.hit : {}),
        });
      }
      lastX = x1;
    } else if (seg.kind === "apex_lock") {
      // Mid-air Apex Star Freeze: flip forward, two-handed blade raised straight into the apex flash star.
      const lockY = Math.min(-18, y0 + 24);
      pushPose(t0, {
        ...READY, weapon, two: true, face: 1, x: x0 - 4, y: lockY, crouch: 2, lean: -5,
        fx: -1, fy: -36, sa: -1.78, wl: 0.96, toeF: true, toeB: true, ffx: 5, fbx: -8,
      }, "out");
      pushPose(t0 + dur, {
        ...READY, weapon, two: true, face: 1, x: x0 - 4, y: lockY - 2, crouch: 1, lean: -6,
        fx: 0, fy: -37, sa: -1.65, wl: 0.96, toeF: true, toeB: true, ffx: 4, fbx: -7,
      }, "snap");
      lastX = x0 - 4;
    } else if (seg.kind === "plunge_slam") {
      // Supersonic diagonal dive slam driving blade straight into the impact crater at (x1, 0).
      const slamX = x1 - 18;
      const midX = (x0 + slamX) * 0.5;
      const midY = Math.min(-8, (y0 + 22) * 0.5);
      pushPose(t0 + dur * 0.42, {
        ...READY, weapon, two: true, face: 1, x: midX, y: midY, crouch: 4, lean: 10,
        fx: 11, fy: -26, sa: 0.72, wl: 1, toeF: true, toeB: true, ffx: 8, fbx: -10, ghost: true,
      }, "in");
      pushPose(t0 + dur, {
        ...READY, weapon, two: true, face: 1, x: slamX, y: 0, crouch: 10, lean: 11,
        fx: 13, fy: -12, sa: 0.48, wl: 1, ffx: 12, fbx: -12, ghost: true,
      }, "in");
      // Hold dramatic kneeling slam pose through the 3D smoke detonation before rising.
      pushPose(t0 + dur + 0.34, {
        ...READY, weapon, two: true, face: 1, x: slamX + 1, y: 0, crouch: 9, lean: 9,
        fx: 12, fy: -13, sa: 0.52, wl: 1, ffx: 12, fbx: -11,
      });
      if (seg.hit !== false) {
        hits.push({
          t: t0 + dur, stop: 0.088, shake: 0.2, amp: 4.0, push: 3.0, straw: 18, skin: hitSkin, at: targetX,
          ...(typeof seg.hit === "object" ? seg.hit : {}),
        });
      }
      dust.push(
        { t: t0 + dur, x: x1 + 6, dir: 1, count: 12 },
        { t: t0 + dur, x: slamX - 4, dir: -1, count: 9 },
      );
      lastX = slamX;
    }
  }

  // Smooth recovery back to combat READY as smoke & embers dissipate.
  const endT = Math.max(duration, (poses.length ? poses[poses.length - 1][0] : 0) + 0.28);
  pushPose(endT, {
    ...READY, weapon, face: 1, x: lastX - 4, y: 0, crouch: 3, lean: 1,
    fx: 10, fy: -18, bx: 7, by: -20, sa: 0.32, ffx: 7, fbx: -7,
  });

  return {
    target: { x: targetX },
    poses,
    hits,
    dust,
  };
}

/**
 * Sample a skeletal-bound VFX module across its entire act timeline and export engine-ready JSON.
 * Game engines (Godot 4, Unity 2D, Spine, custom 2D) can consume per-frame sockets, beats, and hit-stops directly.
 */
export function exportRigBinding(mod, opts = {}) {
  const timing = actTiming(mod);
  if (!timing) return null;
  const span = actSpan(mod);
  const fps = opts.fps ?? mod.meta?.fps ?? 30;
  const posesTrack = mod.act?.poses || [[0, STAND]];
  const frames = [];
  const totalFrames = Math.max(1, Math.ceil((span.to - span.from) * fps));

  let maxShortfall = 0;
  for (let i = 0; i <= totalFrames; i++) {
    const t = span.from + i / fps;
    const pose = poseAt(posesTrack, t);
    const sf = shortfall(pose);
    if (sf > maxShortfall) maxShortfall = sf;
    const sk = rigSockets(pose);
    frames.push({
      frame: i,
      t: Math.round(t * 1000) / 1000,
      root: [Math.round((pose.x ?? 0) * 100) / 100, Math.round((pose.y ?? 0) * 100) / 100],
      sockets: {
        feet: sk.feet,
        chest: sk.chest,
        head: sk.head,
        handN: sk.handN,
        handF: sk.handF,
        weaponGrip: sk.weaponGrip,
        weaponTip: sk.weaponTip,
      },
    });
  }

  return {
    schema: "vfxsmith.rig-binding.v1",
    name: mod.meta?.name || "Unnamed Skill",
    fps,
    span: { from: Math.round(span.from * 1000) / 1000, to: Math.round(span.to * 1000) / 1000 },
    maxIkShortfallPx: Math.round(maxShortfall * 1000) / 1000,
    timing,
    stages: mod.bindingSpec?.stages || null,
    frames,
  };
}
