// vfxsmith-skill minimal zero-dependency pixel VFX + 3D-to-pixel skeletal acting runtime.

import { ease } from "./math.js";
export * from "./math.js";
export const easeOut = ease.outQuad;
export const easeIn = ease.inQuad;
export * from "./color.js";
export * from "./particles.js";
export * from "./shapes.js";
export {
  Particles,
  Bits,
  Lights,
  Blazes,
  P,
  PF,
  B,
  GRAVITY,
  FIRE_RAMP,
  SMOKE_RAMP,
  sparkle,
  flare,
  band,
  crystal,
} from "./sim.js";
export { Painter } from "./painter.js";
export { FONTS, textWidth } from "./font.js";
export { createFrame, clearFrame, createFx, composite, painterFor, resolveOptions } from "./fx.js";
export { stockActor, drawActor, actorAlphaOf, HERO, HERO2, HERO_PAL, DUMMY_PAL } from "./actor.js";
export { backdrop, BACKDROPS } from "./scene.js";
export {
  createAct,
  actBounds,
  actSpan,
  actTiming,
  poseAt,
  lerpPose,
  Target,
  STAND,
  SKINS,
  posed,
} from "./act.js";
export { skeleton, posedParts, shortfall, WEAPONS } from "./rig.js";
export { READY } from "./poses.js";
export { chain, shiftKeys, shiftHits } from "./chain.js";
export { defineParts, partPainter, isDefaultTransform, mountFx } from "./parts.js";
export {
  WEAPON_METRICS,
  ELEMENT_PRESETS,
  rigSockets,
  clampPoseReach,
  ACTION_ARCHETYPES,
  synthesizeActionForVfx,
  bindLinkedCombo,
  bindTrajectoryToRig,
  exportRigBinding,
} from "./rig-bind.js";
