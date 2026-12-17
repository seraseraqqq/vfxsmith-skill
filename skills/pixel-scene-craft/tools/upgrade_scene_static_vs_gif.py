"""
NB3 Pixel Scene Craft — Universal Strict Static-vs-GIF Separation Upgrader (V3)
===============================================================================
Upgrades ANY 2.5D scene inside `pixel-scenes/<scene_id>` (covering all 3 tiers:
  - Tier 1: V7 1344x756 scenes (pitch=2, v7_outdoor_anim / v7_anim / bespoke)
  - Tier 2: V6 672x378 scenes with existing base animations (pitch=1)
  - Tier 3: V1-V5 672x378 scenes with 0 existing base animations (pitch=1)
) to the Strict Static-vs-GIF Separation Standard:

  1. 100% Idempotent: ALWAYS reads original `out/base_clean.png` and original
     `out/layers/*.png` (NEVER re-reads `out/static/base_static.png`).
  2. EVERY moving occluder exports BOTH:
       - `out/gifs/<name>.gif` (24f @ 8 FPS, 125ms, disposal=2, 255-color median-cut
         palette + index 255 transparency, zero dither, zero blank frames, zero collapse)
       - `out/anim/<name>_24f.png` (matching 24-frame horizontal sprite strip)
     Purely static inanimate occluders are copied to `out/static/layers/<name>.png`
     with `asset_type = "static_png"` and no `anim_sheet`.
  3. EVERY base-layer moving feature (water, waterfall, lava, grass/foliage/reeds/sakura)
     exports COMPLETE, SELF-CONTAINED opaque-subject transparent-BG looping GIFs + strips
     (chunked <= 380px wide so every browser strip <= 10,000px) AND punches 100% of its
     moving pixels (`alpha = 0`) cleanly out of `out/static/base_static.png`.
  4. Foreground (`layer: "fg"`) lights, fires, steam, rain, snow, petals, fireflies, dust
     motes export as standalone transparent GIFs (`alpha_thresh=10` + crisp pixel lamp
     filament core & twinkle cross so zero blank or static GIFs).
  5. Writes `out/static/base_static.png`, updates `out/scene_runtime.json` with
     `base_clean: "static/base_static.png"`, `assets_manifest`, and re-composites
     `out/anim/scene_preview.gif` strictly from Static + GIF layers.
  6. Runs a built-in strict self-audit checking EVERY GIF (`n_frames >= 2`,
     `min_visible_px > 0`, `max_diff > 0`, strip width <= 10240) and 100.00% composite
     alpha parity against original `out/base_clean.png` (ZERO unintended holes!).

CLI Usage:
  python upgrade_scene_static_vs_gif.py --scene v7_08_sunlit_canal_market_square
  python upgrade_scene_static_vs_gif.py --scenes v7_08_sunlit_canal_market_square,s51_sunlit_botanical_canal_cafe,s06_terraced_windmills_hillside
  python upgrade_scene_static_vs_gif.py --all --workers 4
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import shutil
import sys
import traceback
import zlib
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

N_FRAMES = 24
FPS = 8.0
FRAME_MS = 125  # 24 * 125ms = 3.00s seamless loop
MAX_STRIP_FRAME_W = 384  # 384 * 24 = 9216 <= 10,000px browser-safe
SYNTH_TAG = "upgrade_static_vs_gif_v3"


# =============================================================================
# 1. Core Pixel-Art Primitives, Morphology & Transparent GIF Encoder
# =============================================================================

def _stable_seed(key: str) -> int:
    return zlib.crc32(key.encode("utf-8")) & 0x7FFFFFFF


def _parse_color_rgb(val: Any, default=(255, 214, 128)) -> tuple[int, int, int]:
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        return (int(val[0]), int(val[1]), int(val[2]))
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("#"):
            hx = s.lstrip("#")
            if len(hx) == 6:
                return (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16))
            if len(hx) == 3:
                return (int(hx[0] * 2, 16), int(hx[1] * 2, 16), int(hx[2] * 2, 16))
        if "," in s:
            parts = [p.strip() for p in s.split(",")]
            if len(parts) >= 3:
                try:
                    return (int(float(parts[0])), int(float(parts[1])), int(float(parts[2])))
                except ValueError:
                    pass
    return default


def _project_world(rt: dict, wx: float, wy: float, wz: float) -> tuple[float, float]:
    ox, oy = rt.get("origin", [0.0, 0.0])
    s = float(rt.get("scale", 1.0))
    if rt.get("projection", "iso") == "iso":
        return (ox + (wx - wz) * s, oy + (wx + wz) * 0.5 * s - wy * s)
    td_z = float(rt.get("td_z", 0.6))
    td_y = float(rt.get("td_y", 0.8))
    return (ox + wx * s, oy + wz * td_z * s - wy * td_y * s)


def _snap_down(v: int, pitch: int) -> int:
    return (v // pitch) * pitch


def _snap_up(v: int, pitch: int) -> int:
    return ((v + pitch - 1) // pitch) * pitch


def _erode_mask(mask: np.ndarray, iters: int = 1) -> np.ndarray:
    m = mask.astype(bool)
    for _ in range(iters):
        p = np.pad(m, 1, mode="constant", constant_values=False)
        m = p[1:-1, 1:-1] & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return m


def _dilate_mask(mask: np.ndarray, iters: int = 1) -> np.ndarray:
    m = mask.astype(bool)
    for _ in range(iters):
        p = np.pad(m, 1, mode="constant", constant_values=False)
        m = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    return m


def _connected_components(mask: np.ndarray, min_area: int = 1) -> list[dict]:
    """Fast pure-NumPy/Python 4-connected components returning list of dicts(mask_coords, area, bbox)."""
    h, w = mask.shape
    ys_all, xs_all = np.nonzero(mask)
    if len(ys_all) == 0:
        return []
    visited = np.zeros((h, w), dtype=np.uint8)
    m_u8 = mask.astype(np.uint8)
    comps = []
    for idx in range(len(ys_all)):
        sy = int(ys_all[idx])
        sx = int(xs_all[idx])
        if visited[sy, sx]:
            continue
        visited[sy, sx] = 1
        q = deque([(sy, sx)])
        pts_y = []
        pts_x = []
        min_x = max_x = sx
        min_y = max_y = sy
        while q:
            cy, cx = q.popleft()
            pts_y.append(cy)
            pts_x.append(cx)
            if cx < min_x: min_x = cx
            if cx > max_x: max_x = cx
            if cy < min_y: min_y = cy
            if cy > max_y: max_y = cy
            if cy > 0 and m_u8[cy - 1, cx] and not visited[cy - 1, cx]:
                visited[cy - 1, cx] = 1; q.append((cy - 1, cx))
            if cy + 1 < h and m_u8[cy + 1, cx] and not visited[cy + 1, cx]:
                visited[cy + 1, cx] = 1; q.append((cy + 1, cx))
            if cx > 0 and m_u8[cy, cx - 1] and not visited[cy, cx - 1]:
                visited[cy, cx - 1] = 1; q.append((cy, cx - 1))
            if cx + 1 < w and m_u8[cy, cx + 1] and not visited[cy, cx + 1]:
                visited[cy, cx + 1] = 1; q.append((cy, cx + 1))
        area = len(pts_y)
        if area >= min_area:
            comps.append({
                "ys": np.array(pts_y, dtype=np.int32),
                "xs": np.array(pts_x, dtype=np.int32),
                "area": area,
                "bbox": (min_x, min_y, max_x + 1, max_y + 1),
            })
    comps.sort(key=lambda c: c["area"], reverse=True)
    return comps


def _blend_px(rgba: np.ndarray, px: float, py: float, rgb, alpha: float, pitch: int = 1):
    """Pitch-snapped pixel-art alpha-over blend (`pitch=2` -> 2x2 block, `pitch=1` -> 1x1 pixel)."""
    if alpha <= 0.02:
        return
    h, w = rgba.shape[:2]
    if pitch == 2:
        ix = int(round(px)) & ~1
        iy = int(round(py)) & ~1
        rng = (0, 1)
    else:
        ix = int(round(px))
        iy = int(round(py))
        rng = (0,)
    a = min(1.0, max(0.0, float(alpha)))
    for dy in rng:
        ny = iy + dy
        if ny < 0 or ny >= h:
            continue
        for dx in rng:
            nx = ix + dx
            if nx < 0 or nx >= w:
                continue
            old = rgba[ny, nx].astype(np.float32)
            oa = old[3] / 255.0
            na = a + oa * (1.0 - a)
            if na > 1e-4:
                old[0] = (rgb[0] * a + old[0] * oa * (1.0 - a)) / na
                old[1] = (rgb[1] * a + old[1] * oa * (1.0 - a)) / na
                old[2] = (rgb[2] * a + old[2] * oa * (1.0 - a)) / na
                old[3] = min(255.0, na * 255.0)
                rgba[ny, nx] = np.clip(old, 0, 255).astype(np.uint8)


def _draw_steam_wisp(rgba: np.ndarray, sx: float, sy: float, phase: float,
                     height: float = 24.0, amp: float = 2.6, count: int = 3,
                     rgb=(250, 252, 252), max_alpha: float = 0.56, pitch: int = 1):
    for k in range(count):
        ph = (phase + k / float(count)) % 1.0
        for seg in range(5):
            u = ph - seg * 0.045
            if u < 0.0 or u > 1.0:
                continue
            env = math.sin(u * math.pi)
            if env <= 0.06:
                continue
            py = sy - u * height
            px = sx + math.sin(u * math.pi * 2.1 + k * 2.0) * (amp * (0.4 + 0.75 * u))
            _blend_px(rgba, px, py, rgb, max_alpha * env * (1.0 - seg * 0.15), pitch=pitch)


def _add_tight_lamp(rgba: np.ndarray, cx: float, cy: float, radius: float,
                    color=(255, 216, 132), strength: float = 0.08, bloom_alpha: float = 72.0,
                    pitch: int = 1, pulse: float = 0.5, add_core: bool = True):
    """Tight subtle lamp glow + crisp breathing pixel filament core & twinkle cross so standalone GIFs always animate!"""
    h, w = rgba.shape[:2]
    x0 = max(0, int(cx - radius)); x1 = min(w, int(cx + radius) + 1)
    y0 = max(0, int(cy - radius)); y1 = min(h, int(cy + radius) + 1)
    if x1 > x0 and y1 > y0:
        yy, xx = np.mgrid[y0:y1, x0:x1]
        d = np.hypot(xx - cx, yy - cy) / max(1.0, radius)
        fall = np.clip(1.0 - d, 0.0, 1.0) ** 2.3 * strength
        sub = rgba[y0:y1, x0:x1].astype(np.float32)
        op = sub[:, :, 3] > 20
        for c in range(3):
            sub[:, :, c] = np.where(op, np.clip(sub[:, :, c] + color[c] * fall, 0, 255), float(color[c]))
        sub[:, :, 3] = np.where(op, sub[:, :, 3], np.clip(sub[:, :, 3] + fall * bloom_alpha, 0, 255))
        rgba[y0:y1, x0:x1] = sub.astype(np.uint8)
    if add_core:
        # Delicate jewel-like pixel-art lantern halo + crisp breathing filament core & twinkle cross
        # (subtle on live scene composite, yet clearly visible & animated in standalone transparent GIFs!)
        ring_r = max(2.0 * pitch, min(4.0 * pitch, radius * 0.20))
        x0r = max(0, int(cx - ring_r)); x1r = min(w, int(cx + ring_r) + 1)
        y0r = max(0, int(cy - ring_r)); y1r = min(h, int(cy + ring_r) + 1)
        if x1r > x0r and y1r > y0r:
            ryy, rxx = np.mgrid[y0r:y1r, x0r:x1r]
            rd = np.hypot(rxx - cx, ryy - cy) / max(1.0, ring_r)
            in_r = rd <= 1.0
            if in_r.any():
                halo_a = np.clip(np.maximum(0.0, 1.0 - rd) ** 1.8 * (0.10 + 0.14 * pulse), 0.0, 0.26)
                sub_r = rgba[y0r:y1r, x0r:x1r].astype(np.float32)
                oa = sub_r[:, :, 3] / 255.0
                a_add = np.where(in_r, halo_a, 0.0)
                na = a_add + oa * (1.0 - a_add)
                safe_na = np.maximum(na, 1e-4)
                for c in range(3):
                    sub_r[:, :, c] = np.where(
                        in_r & (a_add > 0.03),
                        (color[c] * a_add + sub_r[:, :, c] * oa * (1.0 - a_add)) / safe_na,
                        sub_r[:, :, c],
                    )
                sub_r[:, :, 3] = np.where(in_r & (a_add > 0.03), np.clip(na * 255.0, 0, 255), sub_r[:, :, 3])
                rgba[y0r:y1r, x0r:x1r] = sub_r.astype(np.uint8)

        core_rgb = (
            int(min(255, color[0] * (0.85 + 0.15 * pulse) + 40 * pulse)),
            int(min(255, color[1] * (0.82 + 0.18 * pulse) + 52 * pulse)),
            int(min(255, color[2] * (0.74 + 0.26 * pulse) + 60 * pulse)),
        )
        _blend_px(rgba, cx, cy, core_rgb, 0.42 + 0.36 * pulse, pitch=pitch)
        if pulse > 0.46:
            arm_a = 0.22 + 0.30 * (pulse - 0.46) / 0.54
            for ox, oy in ((-pitch, 0), (pitch, 0), (0, -pitch), (0, pitch)):
                _blend_px(rgba, cx + ox, cy + oy, color, arm_a, pitch=pitch)


def _draw_fire(rgba: np.ndarray, fx: float, fy: float, fw: float, fh: float,
               phase: float, embers: int = 3, pitch: int = 1,
               cols=((255, 168, 52), (255, 224, 118), (255, 118, 38))):
    step_px = float(pitch)
    for k, ox in enumerate((-fw * 0.28, 0.0, fw * 0.28)):
        sway = math.sin((phase + k * 0.33) * math.pi * 2.0) * (1.2 * pitch)
        cur_h = fh * (0.68 + 0.32 * math.sin((phase * 2.0 + k * 0.4) * math.pi * 2.0))
        steps = max(2, int(cur_h // step_px))
        for s in range(steps):
            u = s / float(max(1, steps))
            _blend_px(rgba, fx + ox + sway * u, fy - s * step_px,
                      cols[k % len(cols)] if u > 0.35 else cols[1],
                      0.78 * (1.0 - 0.32 * u), pitch=pitch)
    for k in range(embers):
        u = (phase + k / float(max(1, embers))) % 1.0
        _blend_px(rgba, fx + (k - 1) * fw * 0.32 + math.sin(u * math.pi * 2.2 + k) * (1.8 * pitch),
                  fy - fh * 0.5 - u * (fh * 1.5 + 4.0 * pitch), (255, 218, 112),
                  0.80 * math.sin(u * math.pi), pitch=pitch)


def strip_to_frames(strip: Image.Image, w: int, h: int, n_frames: int) -> list[Image.Image]:
    if n_frames == N_FRAMES:
        return [strip.crop((fi * w, 0, (fi + 1) * w, h)) for fi in range(N_FRAMES)]
    return [strip.crop((int(fi * n_frames / N_FRAMES) * w, 0,
                        (int(fi * n_frames / N_FRAMES) + 1) * w, h)) for fi in range(N_FRAMES)]


def save_transparent_gif(frames_rgba: list[Image.Image], out_path: Path,
                         duration_ms: int = FRAME_MS, alpha_thresh: int = 96) -> dict:
    """Export crisp pixel-art transparent-background looping GIF (disposal=2, 255 colors + index 255 = alpha=0, zero dither).
    Automatically adapts alpha_thresh downward if any frame would become blank at the initial threshold."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not frames_rgba:
        return {"n_frames": 0, "min_vis": 0, "max_diff": 0, "used_thresh": alpha_thresh}

    arrs = [np.array(fr.convert("RGBA")) for fr in frames_rgba]
    # Adaptive threshold guard: ensure ZERO blank frames
    used_thresh = alpha_thresh
    for cand in [alpha_thresh, min(alpha_thresh, 42), 18, 8, 2, 1]:
        if all(int((a[:, :, 3] >= cand).sum()) > 0 for a in arrs):
            used_thresh = cand
            break

    # Build shared 255-color median-cut palette across sampled keyframes
    n = len(arrs)
    sample_idx = sorted(set([0, n // 4, n // 2, (3 * n) // 4, n - 1]))
    opaque_chunks = []
    for idx in sample_idx:
        arr = arrs[idx]
        m = arr[:, :, 3] >= used_thresh
        if m.any():
            opaque_chunks.append(arr[m, :3])
    if not opaque_chunks:
        for arr in arrs:
            m = arr[:, :, 3] > 0
            if m.any():
                opaque_chunks.append(arr[m, :3])
                used_thresh = 1
                break

    if opaque_chunks:
        all_px = np.concatenate(opaque_chunks, axis=0)
        if len(all_px) > 40000:
            step = max(1, len(all_px) // 40000)
            all_px = all_px[::step]
        side = max(1, int(math.ceil(math.sqrt(len(all_px)))))
        pad_n = side * side - len(all_px)
        if pad_n > 0:
            all_px = np.concatenate([all_px, np.repeat(all_px[:1], pad_n, axis=0)], axis=0)
        pal_src = Image.fromarray(all_px.reshape(side, side, 3), "RGB").quantize(
            colors=255, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
        )
        raw_pal = pal_src.getpalette()[: 255 * 3]
        if len(raw_pal) < 255 * 3:
            raw_pal = raw_pal + [0] * (255 * 3 - len(raw_pal))
    else:
        raw_pal = [0] * (255 * 3)

    full_pal = raw_pal + [255, 0, 255]
    pal_img = Image.new("P", (1, 1))
    pal_img.putpalette(full_pal)

    p_frames = []
    q_arrays = []
    min_vis = 10 ** 9
    for rgba in arrs:
        alpha = rgba[:, :, 3]
        q_rgb = Image.fromarray(rgba[:, :, :3], "RGB").quantize(palette=pal_img, dither=Image.Dither.NONE)
        q_arr = np.array(q_rgb, dtype=np.uint8)
        q_arr[q_arr == 255] = 0
        q_arr[alpha < used_thresh] = 255
        vis = int((q_arr != 255).sum())
        if vis < min_vis:
            min_vis = vis
        q_arrays.append(q_arr)
        pf = Image.fromarray(q_arr, "P")
        pf.putpalette(full_pal)
        p_frames.append(pf)

    max_diff = 0
    q0 = q_arrays[0]
    for qk in q_arrays[1:]:
        diff_cnt = int((qk != q0).sum())
        if diff_cnt > max_diff:
            max_diff = diff_cnt

    p_frames[0].save(
        out_path,
        save_all=True,
        append_images=p_frames[1:],
        duration=duration_ms,
        loop=0,
        transparency=255,
        disposal=2,
        optimize=False,
    )
    return {"n_frames": len(p_frames), "min_vis": min_vis, "max_diff": max_diff, "used_thresh": used_thresh}


def _check_strip_motion(frames_rgba: list[Image.Image], alpha_thresh: int = 42) -> tuple[int, int]:
    """Quick pre-check on RGBA frames returning (min_vis_px, max_pixel_rgb_diff)."""
    arrs = [np.array(fr.convert("RGBA")) for fr in frames_rgba]
    min_vis = min(int((a[:, :, 3] >= alpha_thresh).sum()) for a in arrs)
    f0 = arrs[0].astype(np.int16)
    max_d = 0
    for ak in arrs[1:]:
        d = int(np.abs(ak.astype(np.int16) - f0).max())
        if d > max_d:
            max_d = d
    return min_vis, max_d


# =============================================================================
# 2. Occluder Classifier & Pitch-Aware Prop Animators
# =============================================================================

_STATIC_NAME_BLOCKLIST = (
    "broken_carriage_wheel", "propeller_parts_trolley", "beached_", "sunken_",
    "shipwreck", "dead_tree", "camp_stump", "camp_firewood", "sandstone_obelisk",
    "ruined_watchtower", "ruined_lighthouse", "noticeboard", "quest_bounty_board",
    "signpost", "wooden_fence", "ema_rack", "guardian_head", "rune_monolith",
    "angel_statue", "tombstone", "celtic_cross", "gravestone", "recycling_bins",
    "delivery_boxes", "parked_red_bike", "red_bench", "cargo_sled", "caravan_wagon",
    "wayside_shrine", "apothecary_trolley", "bridge_front", "torii_gate",
    "parked_subway_car", "abandoned_freight", "cast_iron_lathe",
)

_STATIC_KINDS = {
    "railing", "stair_near_rail", "architecture", "arch_gate", "boulder",
    "box", "crate", "barrel", "bookshelf", "curved_shelf_seg", "shelf",
    "cabinet", "rack", "slatted_screen", "statue", "gravestone", "stalagmite",
    "ruin", "ruin_pillar", "pillar", "dead_tree", "wagon", "train_car",
    "rolling_cart", "trolley", "bench", "chair", "table", "cafe_table_set",
    "long_study_table", "desk", "board", "lectern", "organ", "telescope",
    "instrument", "workbench", "ship_hull",
}


def classify_occluder(occ: dict) -> tuple[str, str]:
    """Classify an occluder into (anim_class, zh_category).
    anim_class in: 'windmill' | 'orrery' | 'rotate_wheel' | 'flora' | 'mushroom' |
                   'fountain' | 'bobbing' | 'cloth_flutter' | 'fire' | 'steam' |
                   'lamp' | 'neon_holo' | 'static'
    """
    name = occ.get("name", "").lower()
    label = occ.get("label", "").lower()
    kind = occ.get("kind", "").lower()

    # 0. Explicit lit candelabra on tables/chairs (before _STATIC_KINDS so candelabra_table_2f & velvet_armchair_set animate their flames!)
    if "candelabra" in name or "烛台" in label:
        return "lamp", "烛台/暖灯"

    # 1. Explicit static kind & name blocklist FIRST (prevents scenic labels like "风车山岩" on boulders!)
    if kind in _STATIC_KINDS:
        return "static", "纯静态道具/结构"
    for bad in _STATIC_NAME_BLOCKLIST:
        if bad in name:
            return "static", "纯静态道具/结构"
    if any(w in label for w in ("搁浅", "残破", "废弃", "枯木", "枯枝", "枯萎", "干柴", "树桩")):
        if kind != "tent" and not any(ok in name for ok in ("windmill", "brazier", "cauldron", "tent")):
            return "static", "纯静态道具/结构"

    # 2. Windmill towers (keep tower 100% locked, rotate 4 blades!)
    if "windmill" in name or "风车" in label:
        return "windmill", "旋转风车"

    # 3. Celestial orrery / rotating machinery
    if kind == "orrery" or "orrery" in name or "星象仪" in label:
        return "orrery", "旋转天体仪"
    if any(k in name for k in ("waterwheel", "turbine", "fan", "gear", "propeller", "rotor")):
        if not any(b in name for b in ("trolley", "parts", "broken", "cart", "wagon")):
            return "rotate_wheel", "旋转机械"

    # 4. Fire props (before tent/stall so explorer_camp with campfire gets fire!)
    if kind in ("brazier", "cauldron", "hearth_fireplace") or any(
        k in name for k in ("campfire", "brazier", "torch", "hearth", "furnace", "oven", "cauldron", "firepit", "explorer_camp")
    ) or any(k in label for k in ("篝火", "火盆", "壁炉", "窑炉", "炖锅")):
        return "fire", "火焰/篝火"

    # 5. Steam / hot drink / cooking / boiler props
    if kind in ("espresso_counter", "ramen_izakaya_stall", "tea_pavilion_table", "alchemy_workbench") or any(
        k in name for k in ("espresso", "coffee_bar", "ramen", "onsen", "kettle", "chimney", "boiler", "tea_bar",
                            "tea_counter", "tea_table", "boulangerie", "chowder", "steam_boiler", "pressure_tank",
                            "apothecary_bench")
    ) or any(k in label for k in ("拉面", "蒸汽", "锅炉", "咖啡吧", "茶席", "药剂蒸馏")):
        return "steam", "蒸汽/饮品"

    # 6. Water structures (fountains, chozuya, wells, cascades)
    if kind == "fountain" or any(
        k in name for k in ("fountain", "waterfall", "chozuya", "water_basin", "purification_basin", "stone_well", "bamboo_spout")
    ) or any(k in label for k in ("喷泉", "手水舍", "水井", "涌泉")):
        return "fountain", "喷泉/水景"

    # 7. Lamps, lanterns, neon signs, holograms, consoles, arcades, glowing crystals, clock core, tesla coils
    if kind in ("lamp", "lantern") or any(k in name for k in ("lamp", "lantern", "candle", "beacon")) or any(
        k in label for k in ("路灯", "灯笼", "提灯", "煤气灯", "雪灯", "行灯", "暖灯")
    ):
        if "table" not in name and "chair" not in name and "armchair" not in name:
            return "lamp", "灯光/灯笼"

    if kind in ("billboard", "holo_table", "arcade", "console", "cryo_tank", "tesla_coil", "altar", "crystal", "sign") or any(
        k in name for k in ("neon", "holo", "crt", "arcade", "vending", "kiosk", "bus_shelter", "crystal", "reliquary",
                            "sun_orb", "clock_pendulum", "warp_core", "radar", "terminal", "server", "tesla", "portal",
                            "bio_dome", "screen")
    ) or any(k in label for k in ("全息", "霓虹", "街机", "贩卖机", "售货机", "终端", "控制台", "电弧", "圣晶", "圣球", "培养舱", "核心舱")):
        if kind != "boulder" and "statue" not in name:
            return "neon_holo", "霓虹/全息/光晶"

    # 8. Floating / Waterborne / Hovering objects
    if kind in ("airship", "boat", "shuttle_pod") or any(
        k in name for k in ("rowboat", "dinghy", "barge", "skiff", "gondola", "airship", "dirigible",
                            "hover", "drone", "balloon", "shuttle", "dropship", "floating")
    ):
        return "bobbing", "舟船/浮空体"

    # 9. Mushrooms / Bioluminescent spores
    if kind == "mushroom" or any(k in name for k in ("mushroom", "shroom", "spore")):
        return "mushroom", "发光菇/菌株"

    # 10. Living Flora / Trees / Bushes / Flowers / Planters
    if kind in ("tree", "pine_tree", "palm_tree", "sakura_tree", "plant", "planter_bench") or any(
        k in name for k in ("tree", "bush", "foliage", "sakura", "palm", "pine", "bamboo", "ivy", "hedge",
                            "flower_barrel", "flower_planter", "wheat", "reed", "vine", "plant", "maple",
                            "willow", "fern", "canopy", "shrub", "cypress", "oak", "banyan", "bonsai")
    ):
        if kind not in _STATIC_KINDS:
            return "flora", "树木/植被"

    # 11. Cloth / Awnings / Tents / Market Stalls / Flags / Banners
    if kind in ("tent", "stall") or any(
        k in name for k in ("flag", "banner", "pennant", "sail", "curtain", "awning", "pavilion",
                            "tent", "stall", "tea_lounge", "bazaar")
    ):
        if kind not in _STATIC_KINDS:
            return "cloth_flutter", "帷幔/棚布"

    # 12. Special indoor cozy counters/booths/props containing subtle live elements
    if kind == "counter" and ("bar" in name or "taproom" in name):
        return "lamp", "吧台暖光"
    if kind == "prop" and "right_sidewalk_props" in name:
        return "neon_holo", "霓虹/贩卖机"

    return "static", "纯静态道具/结构"


def animate_organic_flora_24f(prop_im: Image.Image, pitch: int = 1,
                              canopy_ratio: float = 0.60, amp_art_px: float = 1.15) -> tuple[Image.Image, dict]:
    """Locked-trunk traveling-wave canopy sway respecting native art-pixel pitch (2 for V7, 1 for V1-V6)."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    if pitch == 2:
        if h % 2 == 1:
            base = np.pad(base, ((0, 1), (0, 0), (0, 0)), mode="constant", constant_values=0); h += 1
        if w % 2 == 1:
            base = np.pad(base, ((0, 0), (0, 1), (0, 0)), mode="constant", constant_values=0); w += 1
        grid = base[0::2, 0::2]
    else:
        grid = base

    gh, gw = grid.shape[:2]
    pad_g = 2
    ngw = gw + pad_g * 2
    nw, nh = ngw * pitch, gh * pitch
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    split_gy = max(2, int(round(gh * canopy_ratio)))
    cx_g = gw * 0.5
    yy, xx = np.mgrid[:split_gy, :gw]
    h_factor = ((split_gy - yy) / float(max(1, split_gy))) ** 0.80
    dist_edge = np.minimum(1.0, np.abs(xx - cx_g) / max(4.0, gw * 0.35))
    scale_map = amp_art_px * h_factor * (0.55 + 0.45 * dist_edge)
    op_top = grid[:split_gy, :, 3] > 20

    # Ensure even small bushes/flower barrels have guaranteed >= 1 art-pixel sway at peak
    if float(scale_map[op_top].max()) < 0.72 if op_top.any() else True:
        scale_map = scale_map * 1.45

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        fr_g = np.zeros((gh, ngw, 4), dtype=np.uint8)
        fr_g[split_gy:, pad_g:pad_g + gw, :] = grid[split_gy:, :, :]

        wave = np.sin(ph * math.pi * 2.0 - xx * 0.11 - yy * 0.08)
        raw_sh = np.maximum(0.0, wave) * scale_map
        sh = np.where(raw_sh > 0.52, 1, 0)

        # Write unshifted then shifted cleanly
        ys_0, xs_0 = np.nonzero(op_top & (sh == 0))
        if len(xs_0):
            fr_g[ys_0, pad_g + xs_0] = grid[ys_0, xs_0]
        ys_1, xs_1 = np.nonzero(op_top & (sh == 1))
        if len(xs_1):
            dst_x = np.clip(pad_g + xs_1 + 1, 0, ngw - 1)
            fr_g[ys_1, dst_x] = grid[ys_1, xs_1]

        # Close rare 1-art-px internal shear hairline
        alpha_orig = np.zeros((gh, ngw), dtype=bool)
        alpha_orig[:, pad_g:pad_g + gw] = grid[:, :, 3] > 20
        alpha_new = fr_g[:, :, 3] > 20
        if ngw > 2:
            gap = (~alpha_new) & alpha_orig
            gap[:, 1:-1] &= alpha_new[:, :-2] & alpha_new[:, 2:]
            gap[:, 0] = False; gap[:, -1] = False
            ys_g, xs_g = np.nonzero(gap)
            if len(xs_g):
                fr_g[ys_g, xs_g] = grid[ys_g, xs_g - pad_g]

        fr = np.repeat(np.repeat(fr_g, pitch, axis=0), pitch, axis=1) if pitch > 1 else fr_g
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": -pad_g * pitch, "dy": 0, "anim_type": "foliage_sway"}


def animate_mushroom_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """Bioluminescent mushroom/spore cap glow pulse + subtle rising spore motes!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 8 * pitch
    nw, nh = w, h + pad_top
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy, xx = np.mgrid[:h, :w]
    cap_m = a & (yy < h * 0.62) & ((sat > 24) | ((r + g + b) > 320))
    if not cap_m.any():
        cap_m = a & (yy < h * 0.55)
    cys, cxs = np.nonzero(cap_m)
    col = (
        int(np.clip(np.median(r[cap_m]) + 45, 100, 255)) if cap_m.any() else 140,
        int(np.clip(np.median(g[cap_m]) + 55, 140, 255)) if cap_m.any() else 250,
        int(np.clip(np.median(b[cap_m]) + 45, 140, 255)) if cap_m.any() else 220,
    )
    cx = float(np.median(cxs)) if len(cxs) else w * 0.5
    top_y = float(cys.min()) + pad_top if len(cys) else pad_top + h * 0.25

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + h, :w] = base
        sub = fr[pad_top:pad_top + h, :w]
        gain = 0.90 + 0.24 * pulse
        sub[cap_m, 0] = np.clip(r[cap_m] * gain, 0, 255).astype(np.uint8)
        sub[cap_m, 1] = np.clip(g[cap_m] * gain, 0, 255).astype(np.uint8)
        sub[cap_m, 2] = np.clip(b[cap_m] * gain, 0, 255).astype(np.uint8)
        # Rising glowing spores
        for k in range(4):
            u = (ph + k * 0.25) % 1.0
            sx = cx + (k - 1.5) * (w * 0.16) + math.sin(u * math.pi * 2.0 + k) * (2.5 * pitch)
            sy = top_y + 4 * pitch - u * (10.0 * pitch)
            _blend_px(fr, sx, sy, col, 0.85 * math.sin(u * math.pi), pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": -pad_top, "anim_type": "spore_glow"}


def animate_windmill_tower_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """100% stone-tower & terracotta-roof locked windmill + silky 360° pixel-snapped rotating 4-blade canvas sails!
    Auto-detects the hub (hx, hy), sail radius R, and wood/canvas palette, cleanly inpaints the static
    sails off the front tower wall/roof, and renders continuous 90°-per-loop 4-fold symmetric rotation."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    lum = (r + g + b) / 3.0

    # 1. Estimate tower horizontal core from red terracotta roof & stone base
    red_roof = a & (r > 115) & ((r - b) > 45) & ((r - g) > 18) & (np.arange(h)[:, None] < h * 0.56)
    ry, rx = np.nonzero(red_roof)
    tower_cx = float(np.median(rx)) if len(rx) > 20 else w * 0.55
    roof_top = int(ry.min()) if len(ry) > 20 else int(h * 0.05)
    roof_bot = int(ry.max()) if len(ry) > 20 else int(h * 0.48)
    roof_w = float(rx.max() - rx.min()) if len(rx) > 20 else w * 0.62

    # 2. Identify sail-colored pixels (cream canvas OR dark wooden spar) for hub template scoring
    is_canvas = a & (r > 170) & (g > 145) & (b > 95) & ((r - b) > 20) & ((r - b) < 105)
    is_wood = a & (r > b + 12) & (lum >= 35) & (lum <= 130) & (~red_roof)
    # Pixels outside the circular tower core silhouette are almost purely protruding windmill sails!
    yy, xx = np.mgrid[:h, :w]
    tower_half_w = roof_w * 0.44
    outside_core = a & ((xx < tower_cx - tower_half_w) | (xx > tower_cx + tower_half_w)) & (yy < h * 0.85)
    sail_hint = (is_canvas | is_wood).astype(np.float32) + outside_core.astype(np.float32) * 3.0

    # Grid search hub (hx, hy) and initial angle theta0 in [0, 90)
    R = min(w, h) * 0.41
    # Search hub across left-to-center of tower front face (covers both left-angled & centered windmills!)
    hx_cands = np.linspace(w * 0.22, min(w * 0.56, tower_cx + 4), 13)
    hy_cands = np.linspace(h * 0.38, h * 0.56, 8)
    th_cands = np.linspace(0.0, math.pi * 0.5, 16, endpoint=False)
    radii_samp = np.linspace(R * 0.16, R * 0.96, 14)

    best_score = -1.0
    best_hx, best_hy, best_th = w * 0.40, h * 0.48, 0.25
    for hx in hx_cands:
        for hy in hy_cands:
            for th0 in th_cands:
                sc = 0.0
                for k in range(4):
                    ang = th0 + k * (math.pi * 0.5)
                    ca, sa = math.cos(ang), math.sin(ang)
                    pxs = np.round(hx + radii_samp * ca).astype(np.int32)
                    pys = np.round(hy + radii_samp * sa).astype(np.int32)
                    ok = (pxs >= 0) & (pxs < w) & (pys >= 0) & (pys < h)
                    if ok.any():
                        sc += float(sail_hint[pys[ok], pxs[ok]].sum())
                # Prefer hub sitting solidly on opaque tower body near dark wooden hub center
                ihx, ihy = int(round(hx)), int(round(hy))
                if 0 <= ihx < w and 0 <= ihy < h and a[ihy, ihx]:
                    sc += 8.0
                    if is_wood[ihy, ihx]:
                        sc += 6.0
                if sc > best_score:
                    best_score = sc
                    best_hx, best_hy, best_th = float(hx), float(hy), float(th0)

    # Measure true outer blade radius R along the 4 detected arms
    arm_lens = []
    for k in range(4):
        ang = best_th + k * (math.pi * 0.5)
        ca, sa = math.cos(ang), math.sin(ang)
        last_hit = R * 0.65
        for rr in range(4, int(max(w, h) * 0.62)):
            px = int(round(best_hx + rr * ca))
            py = int(round(best_hy + rr * sa))
            if 0 <= px < w and 0 <= py < h and a[py, px]:
                last_hit = float(rr)
            elif rr > 10:
                break
        arm_lens.append(last_hit)
    blade_R = float(np.clip(np.percentile(arm_lens, 75), min(w, h) * 0.32, min(w, h) * 0.45))

    # 3. Build clean conical-roof + cylindrical-tower envelope so ZERO holes ever punch through the tower!
    # Measure clean lower tower base center & radius (y in 68%..88% has no protruding horizontal sails)
    base_band = a & (yy >= int(h * 0.68)) & (yy <= int(h * 0.88))
    if base_band.any():
        b_xs_lo = [int(np.nonzero(base_band[y])[0].min()) for y in range(int(h * 0.68), int(h * 0.88)) if base_band[y].any()]
        b_xs_hi = [int(np.nonzero(base_band[y])[0].max()) for y in range(int(h * 0.68), int(h * 0.88)) if base_band[y].any()]
        # Right edge of cylinder is always clean; left edge may have lower blade tip -> use roof center + right radius
        tower_r = float(np.clip(np.median(b_xs_hi) - tower_cx, w * 0.24, w * 0.42))
    else:
        tower_r = roof_w * 0.48
    roof_r = max(tower_r + 2.0, roof_w * 0.50)

    # Geometric tower envelope (cone for roof, slightly flared cylinder for stone wall)
    tower_env = np.zeros((h, w), dtype=bool)
    for y in range(roof_top, h):
        if y <= roof_bot:
            u = (y - roof_top) / float(max(1, roof_bot - roof_top))
            hw = 3.0 + (roof_r - 3.0) * (u ** 0.72)
        else:
            u_w = (y - roof_bot) / float(max(1, h - roof_bot))
            hw = tower_r * (0.92 + 0.14 * u_w)
        x0_e = max(0, int(round(tower_cx - hw)))
        x1_e = min(w, int(round(tower_cx + hw)) + 1)
        tower_env[y, x0_e:x1_e] = True

    # Build symmetric 4-blade sail mask (covers canvas on EITHER side of spar so ZERO ghost stub remains!)
    sail_mask = np.zeros((h, w), dtype=bool)
    blade_w = max(5.5, blade_R * 0.25)
    for k in range(4):
        ang = best_th + k * (math.pi * 0.5)
        ca, sa = math.cos(ang), math.sin(ang)
        dx = xx - best_hx
        dy = yy - best_hy
        along = dx * ca + dy * sa
        perp = -dx * sa + dy * ca
        arm_m = (along >= -2.0) & (along <= blade_R + 5.0) & (np.abs(perp) <= blade_w + 3.5)
        sail_mask |= arm_m
    sail_mask |= (((xx - best_hx) ** 2 + (yy - best_hy) ** 2) <= (5.5 ** 2))

    # Sample authentic wood & cream canvas colors from the actual sail pixels!
    s_canvas = sail_mask & is_canvas
    s_wood = sail_mask & is_wood
    if s_canvas.any():
        c_px = base[s_canvas, :3].astype(np.float32)
        c_lum = c_px.mean(axis=-1)
        canvas_hi = np.clip(c_px[np.argsort(c_lum)[int(len(c_lum) * 0.80)]], 0, 255).astype(np.uint8)
        canvas_mid = np.clip(c_px[np.argsort(c_lum)[int(len(c_lum) * 0.45)]], 0, 255).astype(np.uint8)
        canvas_sh = np.clip(canvas_mid.astype(np.float32) * 0.84, 0, 255).astype(np.uint8)
    else:
        canvas_hi = np.array([238, 222, 182], dtype=np.uint8)
        canvas_mid = np.array([218, 198, 152], dtype=np.uint8)
        canvas_sh = np.array([182, 160, 118], dtype=np.uint8)
    if s_wood.any():
        w_px = base[s_wood, :3].astype(np.float32)
        w_lum = w_px.mean(axis=-1)
        wood_mid = np.clip(w_px[np.argsort(w_lum)[int(len(w_lum) * 0.55)]], 0, 255).astype(np.uint8)
        wood_dark = np.clip(w_px[np.argsort(w_lum)[int(len(w_lum) * 0.18)]], 0, 255).astype(np.uint8)
    else:
        wood_mid = np.array([124, 78, 44], dtype=np.uint8)
        wood_dark = np.array([72, 44, 24], dtype=np.uint8)

    # Separate protruding sail pixels (outside tower_env -> alpha=0!) vs overlapping sail pixels (inside tower_env -> inpaint!)
    is_green_ivy = a & (g > r + 8) & (g > b + 12)
    door_window_ivy = a & ((yy > h * 0.72) | is_green_ivy)
    protruding = a & (~tower_env) & (~is_green_ivy) & (yy < int(h * 0.88))
    # Inside tower_env, ONLY erase pixels inside sail_mask that look like canvas/wood/dark-outline (keep clean red roof & clean wall!)
    sail_like = is_canvas | is_wood | (a & (lum < 78))
    inpaint_mask = a & tower_env & sail_mask & sail_like & (~door_window_ivy)
    # Dilate inpaint_mask by 1px strictly inside sail_mask to catch anti-aliased spar edges
    inpaint_mask = (_dilate_mask(inpaint_mask, 1) & a & tower_env & sail_mask & (~red_roof) & (~door_window_ivy)) | inpaint_mask

    tower_bg = base.copy()
    tower_bg[protruding] = (0, 0, 0, 0)

    # Clean donor pools inside tower_env: red terracotta roof vs sunlit/shaded plaster wall
    clean_mask = a & tower_env & (~inpaint_mask) & (~protruding)
    roof_cut_y = int(round(roof_bot - 2))
    clean_roof_ys, clean_roof_xs = np.nonzero(clean_mask & red_roof)
    clean_wall_ys, clean_wall_xs = np.nonzero(clean_mask & (~red_roof) & (yy >= roof_cut_y) & (lum > 92) & (~is_green_ivy))
    clean_any_ys, clean_any_xs = np.nonzero(clean_mask)

    for y, x in zip(*np.nonzero(inpaint_mask)):
        if y < roof_cut_y and len(clean_roof_xs):
            d2 = (clean_roof_xs - x) ** 2 + (clean_roof_ys - y) ** 2 * 1.4
            bi = int(np.argmin(d2))
            tower_bg[y, x] = base[clean_roof_ys[bi], clean_roof_xs[bi]]
        elif y >= roof_cut_y and len(clean_wall_xs):
            d2 = (clean_wall_xs - x) ** 2 * 1.6 + (clean_wall_ys - y) ** 2
            bi = int(np.argmin(d2))
            tower_bg[y, x] = base[clean_wall_ys[bi], clean_wall_xs[bi]]
        elif len(clean_any_xs):
            d2 = (clean_any_xs - x) ** 2 + (clean_any_ys - y) ** 2
            bi = int(np.argmin(d2))
            tower_bg[y, x] = base[clean_any_ys[bi], clean_any_xs[bi]]

    # 4. Pad slightly so spinning 4-blade wheel NEVER clips at edges
    pad = max(6, int(math.ceil(blade_R + 4 - min(best_hx, best_hy, w - best_hx, h - best_hy))))
    pad = min(pad, 24 * pitch)
    pad = _snap_up(max(4 * pitch, pad), pitch)
    nw = _snap_up(w + pad * 2, pitch)
    nh = _snap_up(h + pad * 2, pitch)
    nhx, nhy = best_hx + pad, best_hy + pad

    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    yy_p, xx_p = np.mgrid[:nh, :nw]
    # Work at native art-pixel resolution for crisp pixel-art sails
    gh, gw = nh // pitch, nw // pitch
    yy_g, xx_g = np.mgrid[:gh, :gw]
    ghx, ghy = nhx / float(pitch), nhy / float(pitch)
    gR = blade_R / float(pitch)
    gbw = max(3.5, blade_w / float(pitch))

    base_padded = np.zeros((nh, nw, 4), dtype=np.uint8)
    base_padded[pad:pad + h, pad:pad + w] = tower_bg

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        # Rotate clockwise smoothly by exact 90° per 24f loop (4-fold symmetry -> continuous 360°!)
        ang0 = best_th + ph * (math.pi * 0.5)
        fr = base_padded.copy()

        # Paint subtle soft cast shadow on tower wall behind blades
        sail_g = np.zeros((gh, gw, 4), dtype=np.uint8)
        shad_g = np.zeros((gh, gw), dtype=bool)
        for k in range(4):
            ang = ang0 + k * (math.pi * 0.5)
            ca, sa = math.cos(ang), math.sin(ang)
            dx = xx_g - ghx
            dy = yy_g - ghy
            along = dx * ca + dy * sa
            perp = -dx * sa + dy * ca

            # Soft offset shadow on wall
            s_along = (dx - 1.5) * ca + (dy - 1.5) * sa
            s_perp = -(dx - 1.5) * sa + (dy - 1.5) * ca
            shad_g |= (s_along >= 2.0) & (s_along <= gR) & (s_perp >= -1.0) & (s_perp <= gbw)

            # Cream canvas sail panel (starts at 22% radius out to 96% radius)
            in_canvas = (along >= gR * 0.20) & (along <= gR * 0.96) & (perp >= 0.8) & (perp <= gbw)
            if in_canvas.any():
                # 3-segment wooden cross-rib lattice across canvas
                rib = (np.abs(((along - gR * 0.20) / max(3.0, gR * 0.24)) % 1.0 - 0.5) > 0.43)
                outer_edge = (perp >= gbw - 1.0) | (along >= gR * 0.92)
                # Subtle directional shading by blade angle (top-left lit!)
                lit = (sa < 0.2)
                c_fill = canvas_hi if lit else canvas_mid
                sail_g[in_canvas, :3] = c_fill
                sail_g[in_canvas, 3] = 255
                sail_g[in_canvas & (perp > gbw * 0.65), :3] = canvas_mid if lit else canvas_sh
                sail_g[in_canvas & rib, :3] = wood_mid
                sail_g[in_canvas & outer_edge, :3] = wood_dark

            # Primary dark wooden spar spine + dark pixel outline
            in_spar = (along >= 0.0) & (along <= gR) & (np.abs(perp) <= 1.25)
            spar_edge = (along >= 0.0) & (along <= gR + 0.8) & (np.abs(perp) <= 2.0) & (~in_spar) & (~in_canvas)
            sail_g[spar_edge, :3] = wood_dark
            sail_g[spar_edge, 3] = 255
            sail_g[in_spar, :3] = wood_mid
            sail_g[in_spar, 3] = 255
            sail_g[in_spar & (perp < -0.2), :3] = wood_dark

        # Central hub cap
        dist_hub = np.hypot(xx_g - ghx, yy_g - ghy)
        sail_g[dist_hub <= 3.1, :3] = wood_dark
        sail_g[dist_hub <= 3.1, 3] = 255
        sail_g[dist_hub <= 2.1, :3] = wood_mid
        sail_g[dist_hub <= 1.0, :3] = canvas_hi

        # Composite shadow softly onto tower pixels, then crisp pixel sails on top
        shad_full = np.repeat(np.repeat(shad_g, pitch, axis=0), pitch, axis=1)[:nh, :nw]
        sh_hit = shad_full & (fr[:, :, 3] > 127)
        if sh_hit.any():
            fr[sh_hit, :3] = np.clip(fr[sh_hit, :3].astype(np.float32) * 0.84, 0, 255).astype(np.uint8)

        sail_full = np.repeat(np.repeat(sail_g, pitch, axis=0), pitch, axis=1)[:nh, :nw]
        sm = sail_full[:, :, 3] > 127
        fr[sm] = sail_full[sm]
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))

    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": -pad, "dy": -pad, "anim_type": "windmill_spin"}


def animate_orrery_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """Locks brass pedestal (bottom 26%) and orbits celestial planet beads + warm brass glints on upper sphere!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad = 4 * pitch
    nw, nh = _snap_up(w + pad * 2, pitch), _snap_up(h + pad * 2, pitch)
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    lum = (r + g + b) / 3.0
    yy, xx = np.mgrid[:h, :w]
    sphere_m = a & (yy < h * 0.72) & (lum > 105)
    cx, cy = pad + w * 0.50, pad + h * 0.36
    rx_orb, ry_orb = w * 0.42, h * 0.22

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad:pad + h, pad:pad + w] = base
        sub = fr[pad:pad + h, pad:pad + w]
        if sphere_m.any():
            glint = 0.5 + 0.5 * np.sin((xx / max(8.0, w * 0.4) - ph) * math.pi * 2.0)
            gm = sphere_m & (glint > 0.72)
            sub[gm, 0] = np.clip(r[gm] + 32, 0, 255).astype(np.uint8)
            sub[gm, 1] = np.clip(g[gm] + 28, 0, 255).astype(np.uint8)
            sub[gm, 2] = np.clip(b[gm] + 18, 0, 255).astype(np.uint8)
        # Orbiting brass & cyan celestial planet pips around the upper armillary rings
        for k, (r_scale, pcol, phase_off) in enumerate(((0.95, (255, 224, 146), 0.0), (0.68, (158, 224, 245), 0.42))):
            ang = (ph + phase_off) * math.pi * 2.0
            ox = cx + math.cos(ang) * rx_orb * r_scale
            oy = cy + math.sin(ang) * ry_orb * r_scale
            _blend_px(fr, ox, oy, pcol, 0.95, pitch=pitch)
            _blend_px(fr, ox + pitch, oy, (255, 252, 230), 0.65, pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": -pad, "dy": -pad, "anim_type": "orrery_orbit"}


def animate_rotating_wheel_24f(prop_im: Image.Image, pitch: int = 1, deg_per_loop: float = 90.0) -> tuple[Image.Image, dict]:
    """Smooth 2D pixel-snapped rotation for freestanding wheels/gears/fans/turbines."""
    base = prop_im.convert("RGBA")
    w, h = base.size
    pad = 6 * pitch
    nw, nh = _snap_up(w + pad * 2, pitch), _snap_up(h + pad * 2, pitch)
    padded = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    padded.paste(base, (pad, pad))
    work = padded.resize((nw // pitch, nh // pitch), Image.Resampling.NEAREST) if pitch > 1 else padded
    cx, cy = work.width * 0.5, work.height * 0.5
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    for fi in range(N_FRAMES):
        ang = -(fi / float(N_FRAMES)) * deg_per_loop
        rot = work.rotate(ang, resample=Image.Resampling.NEAREST, center=(cx, cy))
        fr = rot.resize((nw, nh), Image.Resampling.NEAREST) if pitch > 1 else rot
        strip.paste(fr, (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": -pad, "dy": -pad, "anim_type": "rotate_wheel"}


def animate_bobbing_24f(prop_im: Image.Image, pitch: int = 1, amp_art_px: int = 1,
                        add_glow: bool = False) -> tuple[Image.Image, dict]:
    """Gentle harmonic vertical bob for floating boats/barges/airships/hover-vehicles (+ optional thruster/lantern glow)."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    amp = max(1, amp_art_px) * pitch
    pad_y = amp + 2 * pitch
    nw, nh = w, h + pad_y * 2
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    lum = (base[:, :, 0].astype(np.float32) + base[:, :, 1].astype(np.float32) + base[:, :, 2].astype(np.float32)) / 3.0
    bright = a & (lum > 185)
    gy, gx = np.nonzero(bright)
    glow_pt = (float(np.median(gx)), float(np.median(gy))) if (add_glow and len(gx) > 4) else None

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        dy = int(round(math.sin(ph * math.pi * 2.0) * amp_art_px)) * pitch
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad_y + dy:pad_y + dy + h, :w] = base
        if glow_pt:
            pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
            _add_tight_lamp(fr, glow_pt[0], glow_pt[1] + pad_y + dy, 8.0 * pitch,
                            color=(255, 224, 148), strength=0.10 + 0.08 * pulse, pitch=pitch, pulse=pulse)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": -pad_y, "anim_type": "bobbing"}


def animate_cloth_flutter_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """Locks stall counter/posts/base (bottom 54%) 100% solid while adding a crisp traveling cloth wave across upper fabric awning/tent!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    if pitch == 2:
        if h % 2 == 1:
            base = np.pad(base, ((0, 1), (0, 0), (0, 0)), mode="constant", constant_values=0); h += 1
        if w % 2 == 1:
            base = np.pad(base, ((0, 0), (0, 1), (0, 0)), mode="constant", constant_values=0); w += 1
        grid = base[0::2, 0::2]
    else:
        grid = base

    gh, gw = grid.shape[:2]
    pad_g = 1
    ngh = gh + pad_g * 2
    nw, nh = gw * pitch, ngh * pitch
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    split_gy = max(4, int(round(gh * 0.46)))
    op_top = grid[:split_gy, :, 3] > 20
    yy, xx = np.mgrid[:split_gy, :gw]
    # Stronger flutter along upper awning fringe & canvas edge, 0 at wooden frame bottom
    v_weight = ((split_gy - yy) / float(max(1, split_gy))) ** 0.7

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        fr_g = np.zeros((ngh, gw, 4), dtype=np.uint8)
        fr_g[pad_g + split_gy:pad_g + gh, :] = grid[split_gy:, :]

        wave = np.sin((xx / max(8.0, gw * 0.36) - ph) * math.pi * 2.0)
        dy_g = np.where((wave * v_weight) > 0.56, -1, 0)
        # Write pixels cleanly
        ys0, xs0 = np.nonzero(op_top & (dy_g == 0))
        if len(xs0):
            fr_g[pad_g + ys0, xs0] = grid[ys0, xs0]
        ys1, xs1 = np.nonzero(op_top & (dy_g == -1))
        if len(xs1):
            px_vals = grid[ys1, xs1].copy()
            px_vals[:, :3] = np.clip(px_vals[:, :3].astype(np.int32) + 12, 0, 255).astype(np.uint8)
            fr_g[pad_g + ys1 - 1, xs1] = px_vals
            # Fill underside pixel slightly shaded so zero hairline gap appears inside fabric!
            fr_g[pad_g + ys1, xs1, :3] = np.clip(grid[ys1, xs1, :3].astype(np.int32) - 10, 0, 255).astype(np.uint8)
            fr_g[pad_g + ys1, xs1, 3] = 255

        fr = np.repeat(np.repeat(fr_g, pitch, axis=0), pitch, axis=1) if pitch > 1 else fr_g
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": -pad_g * pitch, "anim_type": "cloth_flutter"}


def animate_fountain_prop_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """Locks carved stone fountain/basin 100% solid + concentric sparkling water ripples + arcing pixel spray droplets!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 8 * pitch
    nw, nh = w, h + pad_top
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    water_m = a & (b > r + 10.0) & (g > r + 2.0) & (b > 75.0)
    wys, wxs = np.nonzero(water_m)
    wcx = float(np.median(wxs)) if len(wxs) > 6 else w * 0.5
    wcy = float(np.median(wys)) if len(wys) > 6 else h * 0.52
    top_y = (float(wys.min()) if len(wys) > 6 else h * 0.24) + pad_top
    spread = max(5.0 * pitch, (float(wxs.max() - wxs.min()) * 0.22) if len(wxs) > 12 else w * 0.16)

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + h, :w] = base
        sub = fr[pad_top:pad_top + h, :w]
        if water_m.any():
            dist = np.hypot((xx - wcx) * 0.85, (yy - wcy) * 1.45)
            period = 8.0 * pitch
            ring = np.exp(-((((dist / period - ph) % 1.0) - 0.5) / 0.13) ** 2)
            rw_m = water_m & (ring > 0.28)
            if rw_m.any():
                wt = np.clip(ring[rw_m] * 0.50, 0.0, 0.55)[:, None]
                col = np.array([234.0, 250.0, 255.0], dtype=np.float32)
                sub[rw_m, :3] = np.clip(sub[rw_m, :3].astype(np.float32) * (1.0 - wt) + col * wt, 0, 255).astype(np.uint8)
        # 4 staggered crisp arcing pixel spray droplets from top finial down into basin
        for k in range(4):
            side = -1.0 if (k % 2 == 0) else 1.0
            dp = (ph * 2.0 + k * 0.25) % 1.0
            px = wcx + side * (pitch + dp * spread)
            py = top_y - math.sin(dp * math.pi) * (5.5 * pitch) + dp * (7.0 * pitch)
            _blend_px(fr, px, py, (238, 252, 255), math.sin(dp * math.pi) * 0.88, pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": -pad_top, "anim_type": "water_fountain"}


def animate_fire_prop_24f(prop_im: Image.Image, pitch: int = 1, with_steam: bool = False) -> tuple[Image.Image, dict]:
    """Locks iron/stone brazier/campfire/cauldron/hearth + flickering pixel flames & rising glowing embers!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 12 * pitch
    nw, nh = w, h + pad_top
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    warm = a & (r > b + 36.0) & (r > 135.0)
    # Also detect eerie green/purple magical flames (e.g. swamp_brazier)
    magic_green = a & (g > r + 28.0) & (g > 140.0) & (b > 70.0)
    if warm.sum() >= 6:
        fire_m = warm
        flame_cols = ((255, 168, 52), (255, 228, 122), (255, 112, 34))
    elif magic_green.sum() >= 6:
        fire_m = magic_green
        flame_cols = ((92, 245, 152), (205, 255, 198), (48, 195, 120))
    else:
        fire_m = np.zeros_like(a)
        flame_cols = ((255, 168, 52), (255, 228, 122), (255, 112, 34))

    fys, fxs = np.nonzero(fire_m)
    fcx = float(np.median(fxs)) if len(fxs) else w * 0.5
    fcy = (float(np.median(fys)) if len(fys) else h * 0.34) + pad_top
    fw = max(6.0 * pitch, min(w * 0.45, (float(fxs.max() - fxs.min()) * 0.65) if len(fxs) > 6 else 8.0 * pitch))
    fh = max(6.0 * pitch, 8.0 * pitch)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + h, :w] = base
        sub = fr[pad_top:pad_top + h, :w]
        if fire_m.any():
            wave = np.sin(ph * math.pi * 4.0 + xx * 0.45 / pitch - yy * 0.28 / pitch)
            sub[fire_m, 0] = np.clip(r[fire_m] * (1.0 + 0.16 * wave[fire_m]), 0, 255).astype(np.uint8)
            sub[fire_m, 1] = np.clip(g[fire_m] * (1.0 + 0.22 * wave[fire_m]), 0, 255).astype(np.uint8)
        _draw_fire(fr, fcx, fcy, fw, fh, ph, embers=3, pitch=pitch, cols=flame_cols)
        if with_steam:
            _draw_steam_wisp(fr, fcx, fcy - fh * 0.7, ph, height=12.0 * pitch, amp=2.0 * pitch, count=2, pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": -pad_top, "anim_type": "fire_flame"}


def animate_steam_prop_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """Locks counter/stall/boiler/kettle 100% solid + delicate rising S-curve pixel steam wisps + subtle pilot/lantern breath!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 14 * pitch
    nw, nh = w, h + pad_top
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    ys, xs = np.nonzero(a)
    cx = float(np.median(xs)) if len(xs) else w * 0.5
    top_y = (float(np.percentile(ys, 15)) if len(ys) else h * 0.25) + pad_top
    emitters = [(cx - w * 0.14, top_y), (cx + w * 0.12, top_y + 2 * pitch)]

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + h, :w] = base
        for idx, (ex, ey) in enumerate(emitters):
            _draw_steam_wisp(fr, ex, ey, (ph + idx * 0.37) % 1.0,
                             height=13.0 * pitch, amp=2.2 * pitch, count=3,
                             rgb=(248, 250, 252), max_alpha=0.58, pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": -pad_top, "anim_type": "steam_wisp"}


def animate_lamp_prop_24f(prop_im: Image.Image, pitch: int = 1, prefer_warm_candle: bool = False) -> tuple[Image.Image, dict]:
    """Locks lamp post/lantern frame 100% solid + handles BOTH warm & cool/neon lamps + crisp filament core & twinkle cross!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad = 2 * pitch
    nw, nh = _snap_up(w + pad * 2, pitch), _snap_up(h + pad * 2, pitch)
    strip = Image.new("RGBA", (nw * N_FRAMES, nh), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    lum = (r + g + b) / 3.0
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    yy, xx = np.mgrid[:h, :w]

    if prefer_warm_candle:
        # Target bright warm orange/gold candle flame tips on candelabra tables & side tables!
        glass = a & (yy < h * 0.65) & (r > 175.0) & (g > 120.0) & ((r - b) > 32.0) & (lum > 145.0)
        if glass.sum() < 3:
            glass = a & (yy < h * 0.65) & (r > 160.0) & ((r - b) > 25.0) & (lum > 125.0)
    else:
        # Detect ANY glowing bulb/glass (warm gold, orange, white, cyan, blue, green, magenta!) in upper 58%
        glass = a & (yy < h * 0.58) & ((lum > 142.0) | ((sat > 42.0) & (lum > 95.0)))
    if glass.sum() < 4:
        # Fallback: brightest top-half pixels of the lamp sprite
        top_a = a & (yy < h * 0.55)
        if top_a.any():
            thresh = float(np.percentile(lum[top_a], 82))
            glass = top_a & (lum >= thresh)
    gys, gxs = np.nonzero(glass)
    lx = (float(np.median(gxs)) if len(gxs) else w * 0.5) + pad
    ly = (float(np.median(gys)) if len(gys) else h * 0.25) + pad
    if len(gxs):
        col = (
            int(np.clip(np.median(r[glass]) * 1.05 + 20, 120, 255)),
            int(np.clip(np.median(g[glass]) * 1.05 + 20, 120, 255)),
            int(np.clip(np.median(b[glass]) * 1.05 + 20, 100, 255)),
        )
    else:
        col = (255, 220, 136)

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
        breath = 0.14 * math.sin(ph * math.pi * 2.0) + 0.05 * math.sin(ph * math.pi * 4.0 + 0.8)
        fr = np.zeros((nh, nw, 4), dtype=np.uint8)
        fr[pad:pad + h, pad:pad + w] = base
        sub = fr[pad:pad + h, pad:pad + w]
        if glass.any():
            sub[glass, 0] = np.clip(r[glass] * (1.0 + breath) + 18 * pulse, 0, 255).astype(np.uint8)
            sub[glass, 1] = np.clip(g[glass] * (1.0 + breath) + 16 * pulse, 0, 255).astype(np.uint8)
            sub[glass, 2] = np.clip(b[glass] * (1.0 + breath * 0.8) + 12 * pulse, 0, 255).astype(np.uint8)
        _add_tight_lamp(fr, lx, ly, max(5.0 * pitch, min(w, h) * 0.30),
                        color=col, strength=0.07 + 0.08 * pulse, bloom_alpha=72.0,
                        pitch=pitch, pulse=pulse, add_core=True)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": N_FRAMES, "fps": FPS, "dx": -pad, "dy": -pad, "anim_type": "lantern_flicker"}


def animate_neon_holo_prop_24f(prop_im: Image.Image, pitch: int = 1) -> tuple[Image.Image, dict]:
    """Locks frame/chassis 100% solid + smooth CRT/hologram scanline glide + breathing glow + pixel sparkle!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    strip = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))
    a = base[:, :, 3] > 127
    r = base[:, :, 0].astype(np.float32)
    g = base[:, :, 1].astype(np.float32)
    b = base[:, :, 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    lum = (r + g + b) / 3.0
    screen_m = a & (sat > 28.0) & (lum > 76.0)
    if screen_m.sum() < 8:
        screen_m = a & (lum > float(np.percentile(lum[a], 78)) if a.any() else 160.0)
    yy, xx = np.mgrid[:h, :w].astype(np.float32)
    sys_m, sxs_m = np.nonzero(screen_m)
    scx = float(np.median(sxs_m)) if len(sxs_m) else w * 0.5
    scy = float(np.median(sys_m)) if len(sys_m) else h * 0.35
    glow_col = (
        int(np.clip(np.median(r[screen_m]) + 40, 120, 255)) if len(sxs_m) else 140,
        int(np.clip(np.median(g[screen_m]) + 40, 120, 255)) if len(sxs_m) else 235,
        int(np.clip(np.median(b[screen_m]) + 40, 120, 255)) if len(sxs_m) else 255,
    )

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
        fr = base.copy()
        if screen_m.any():
            scan = np.exp(-((((yy / max(8.0, h * 0.60) - ph) % 1.0) - 0.5) / 0.11) ** 2)
            gain = 0.94 + 0.14 * pulse + scan * 0.28
            fr[screen_m, 0] = np.clip(r[screen_m] * gain[screen_m], 0, 255).astype(np.uint8)
            fr[screen_m, 1] = np.clip(g[screen_m] * gain[screen_m], 0, 255).astype(np.uint8)
            fr[screen_m, 2] = np.clip(b[screen_m] * gain[screen_m], 0, 255).astype(np.uint8)
        # Subtle blinking status LED / crystal twinkle star so motion survives 255-color GIF quantization 100%
        if pulse > 0.45:
            _blend_px(fr, scx, scy, (255, 255, 255), 0.55 + 0.35 * pulse, pitch=pitch)
            for ox, oy in ((-pitch, 0), (pitch, 0), (0, -pitch), (0, pitch)):
                _blend_px(fr, scx + ox, scy + oy, glow_col, 0.35 * pulse, pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"w": w, "h": h, "frames": N_FRAMES, "fps": FPS, "dx": 0, "dy": 0, "anim_type": "neon_holo"}


def synthesize_occluder_anim(prop_im: Image.Image, anim_class: str, pitch: int,
                             occ: dict) -> tuple[Image.Image, dict]:
    name = occ.get("name", "").lower()
    if anim_class == "windmill":
        return animate_windmill_tower_24f(prop_im, pitch=pitch)
    if anim_class == "orrery":
        return animate_orrery_24f(prop_im, pitch=pitch)
    if anim_class == "rotate_wheel":
        return animate_rotating_wheel_24f(prop_im, pitch=pitch)
    if anim_class == "flora":
        # Flower barrels / planters lock bottom 58% (wood/pot) and gently sway upper 42% blossoms!
        cr = 0.44 if any(k in name for k in ("barrel", "planter", "pot")) else 0.62
        return animate_organic_flora_24f(prop_im, pitch=pitch, canopy_ratio=cr, amp_art_px=1.15)
    if anim_class == "mushroom":
        return animate_mushroom_24f(prop_im, pitch=pitch)
    if anim_class == "fountain":
        return animate_fountain_prop_24f(prop_im, pitch=pitch)
    if anim_class == "bobbing":
        has_glow = any(k in name for k in ("barge", "hover", "drone", "shuttle", "dropship", "airship"))
        return animate_bobbing_24f(prop_im, pitch=pitch, amp_art_px=1, add_glow=has_glow)
    if anim_class == "cloth_flutter":
        return animate_cloth_flutter_24f(prop_im, pitch=pitch)
    if anim_class == "fire":
        return animate_fire_prop_24f(prop_im, pitch=pitch, with_steam=("cauldron" in name))
    if anim_class == "steam":
        return animate_steam_prop_24f(prop_im, pitch=pitch)
    if anim_class == "lamp":
        is_candelabra = ("candelabra" in name) or ("烛台" in occ.get("label", ""))
        return animate_lamp_prop_24f(prop_im, pitch=pitch, prefer_warm_candle=is_candelabra)
    return animate_neon_holo_prop_24f(prop_im, pitch=pitch)


# =============================================================================
# 3. Complete Self-Contained Base-Layer Synthesizers (Water / Waterfall / Lava / Grass / FG)
# =============================================================================

def _water_mask_from_poly(src_arr: np.ndarray, poly, hue_filter: str = "aqua", pitch: int = 2):
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = _snap_down(max(0, int(min(xs)) - 2), pitch)
    y0 = _snap_down(max(0, int(min(ys)) - 2), pitch)
    x1 = _snap_up(min(src_arr.shape[1], int(max(xs)) + 2), pitch)
    y1 = _snap_up(min(src_arr.shape[0], int(max(ys)) + 2), pitch)
    x1 = min(src_arr.shape[1], x1); y1 = min(src_arr.shape[0], y1)
    w = max(pitch, _snap_down(x1 - x0, pitch))
    h = max(pitch, _snap_down(y1 - y0, pitch))
    x1, y1 = x0 + w, y0 + h

    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = src_arr[y0:y1, x0:x1]
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    pm = (np.array(pim) > 127) & (sub[:, :, 3] > 180)
    if hue_filter == "aqua":
        is_w = pm & (b >= r - 2) & (g >= r - 4) & (b > 78) & ((g - b) < 34) & ((r + g + b) < 715)
    elif hue_filter == "snow_aqua":
        is_w = pm & ((g - r) >= 16) & ((b - r) >= 16) & (r < 170) & (g > 85) & ((g - b) < 28)
    elif hue_filter == "snow_cascade":
        is_w = pm & ((((g - r) >= 14) & ((b - r) >= 14)) | ((b > 175) & (g > 175) & ((b - r) >= 6)))
    elif hue_filter == "dark_water":
        is_w = pm & ((g - r) >= 8) & ((b - r) >= 10) & (r < 140) & (g > 58) & (b > 65) & ((g - b) < 18)
    elif hue_filter == "neon_canal":
        sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        is_w = pm & (sat >= 16) & ((b >= r) | ((r > 130) & (b > 110))) & ((r + g + b) < 520)
    elif hue_filter == "puddle":
        is_w = pm & (np.maximum(b, r) > 70)
    else:
        is_w = pm
    return x0, y0, w, h, sub, is_w, pm


def build_complete_flowing_water_strip(
    src_arr: np.ndarray, x0: int, y0: int, w: int, h: int, is_w_full: np.ndarray,
    flow_vec=(1.0, 0.0), cycle: float = 24.0, boost=(36, 48, 52), dark_trough=(14, 10, 4),
    pitch: int = 2, item_id: str = "water", label: str = "水流/水面", pm_full: np.ndarray | None = None
) -> tuple[Image.Image, dict, np.ndarray]:
    """Builds COMPLETE self-contained opaque-water 24f strip (so base_static has ZERO water left!)."""
    sub = src_arr[y0:y0 + h, x0:x0 + w]
    is_wg = is_w_full[0::pitch, 0::pitch]
    sub_g = sub[0::pitch, 0::pitch]
    gh, gw = is_wg.shape[:2]

    fx, fy = float(flow_vec[0]), float(flow_vec[1])
    flen = math.hypot(fx, fy) or 1.0
    ux, uy = fx / flen, fy / flen
    px_n, py_n = -uy, ux

    yy, xx = np.mgrid[:gh, :gw]
    gx = xx + (x0 // pitch)
    gy = yy + (y0 // pitch)
    s_coord = gx * ux + gy * uy
    t_coord = gx * px_n + gy * py_n

    if pm_full is not None:
        obs_g = pm_full[0::pitch, 0::pitch] & (~is_wg)
        opad = np.pad(obs_g, 1, mode="constant", constant_values=False)
        shore = is_wg & (opad[:-2, 1:-1] | opad[2:, 1:-1] | opad[1:-1, :-2] | opad[1:-1, 2:])
    else:
        pad = np.pad(is_wg, 1, mode="constant", constant_values=False)
        shore = is_wg & (~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:]))

    strip = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))
    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        s_adv = s_coord - ph * cycle
        lane_wave = np.sin(t_coord * 0.42 + np.sin(s_adv * 0.14) * 1.6)
        dash_main = np.sin((s_adv / cycle) * math.pi * 2.0 + np.floor(t_coord * 0.35) * 1.9)
        streak1 = is_wg & (dash_main > 0.72) & (np.abs(np.sin(t_coord * 0.55 + np.sin(s_coord * 0.08) * 1.2)) > 0.80)
        s_adv2 = s_coord - ((ph + 0.5) % 1.0) * cycle
        dash_sec = np.sin((s_adv2 / cycle) * math.pi * 2.0 + np.floor(t_coord * 0.50 + 2.3) * 2.4)
        streak2 = is_wg & (~streak1) & (dash_sec > 0.78) & (np.abs(np.cos(t_coord * 0.68 - np.sin(s_coord * 0.09))) > 0.83)
        trough = is_wg & (~streak1) & (~streak2) & (lane_wave < -0.76) & (np.sin((s_adv / cycle) * math.pi * 2.0 + 1.2) > 0.42)
        shore_foam = shore & (np.sin((s_adv / cycle) * math.pi * 2.0 + t_coord * 0.6) > 0.50)

        # Complete self-contained opaque water pixels!
        fr_g = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr_g[is_wg] = sub_g[is_wg]
        fr_g[is_wg, 3] = 255
        if trough.any():
            for c in range(3):
                fr_g[trough, c] = np.clip(sub_g[trough, c].astype(np.int32) - dark_trough[c], 0, 255).astype(np.uint8)
        if streak2.any():
            for c in range(3):
                fr_g[streak2, c] = np.clip(sub_g[streak2, c].astype(np.int32) + int(boost[c] * 0.65), 0, 255).astype(np.uint8)
        if streak1.any():
            for c in range(3):
                fr_g[streak1, c] = np.clip(sub_g[streak1, c].astype(np.int32) + boost[c], 0, 255).astype(np.uint8)
        if shore_foam.any():
            for c in range(3):
                fr_g[shore_foam, c] = np.clip(sub_g[shore_foam, c].astype(np.int32) + int(boost[c] * 1.15), 0, 255).astype(np.uint8)

        fr = np.repeat(np.repeat(fr_g, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else fr_g
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    cut_mask = np.repeat(np.repeat(is_wg, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else is_wg
    meta = {
        "id": item_id, "label": label, "category": "水流/水面",
        "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": N_FRAMES, "fps": FPS,
    }
    return strip, meta, cut_mask


def build_complete_waterfall_strip(src_arr: np.ndarray, cfg: dict, pitch: int = 2) -> tuple[Image.Image, dict, np.ndarray]:
    """Complete opaque cascading waterfall curtain + rising plunge mist on transparent BG."""
    x0, y0, w, h, sub, is_w, _ = _water_mask_from_poly(src_arr, cfg["poly"], cfg.get("hue_filter", "aqua"), pitch=pitch)
    is_wg = is_w[0::pitch, 0::pitch]
    sub_g = sub[0::pitch, 0::pitch]
    gh, gw = is_wg.shape[:2]
    yy, xx = np.mgrid[:gh, :gw]
    cycle = float(cfg.get("cycle", 16.0))
    strip = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))

    ys_w, xs_w = np.nonzero(is_wg)
    bot_y = int(ys_w.max()) if len(ys_w) else gh - 4
    mid_x = float(xs_w.mean()) if len(xs_w) else gw * 0.5
    span_x = float(xs_w.max() - xs_w.min()) if len(xs_w) else gw * 0.6

    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        y_adv = yy - ph * cycle
        col_phase = np.sin(xx * 0.95) * 3.0 + np.cos(xx * 0.45) * 2.0
        ribbon = is_wg & (np.sin(((y_adv + col_phase) / cycle) * math.pi * 2.0) > 0.52)
        foam_bright = is_wg & (np.sin(((y_adv + col_phase * 1.4) / cycle) * math.pi * 2.0) > 0.80)

        fr_g = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr_g[is_wg] = sub_g[is_wg]
        fr_g[is_wg, 3] = 255
        if ribbon.any():
            fr_g[ribbon, 0] = np.clip(sub_g[ribbon, 0].astype(np.int32) + 32, 0, 255).astype(np.uint8)
            fr_g[ribbon, 1] = np.clip(sub_g[ribbon, 1].astype(np.int32) + 44, 0, 255).astype(np.uint8)
            fr_g[ribbon, 2] = np.clip(sub_g[ribbon, 2].astype(np.int32) + 48, 0, 255).astype(np.uint8)
        if foam_bright.any():
            fr_g[foam_bright, :3] = [238, 252, 255]

        fr = np.repeat(np.repeat(fr_g, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else fr_g
        for k in range(5):
            u = (ph + k / 5.0) % 1.0
            mx = (mid_x + ((k - 2) * span_x * 0.18) + math.sin(u * math.pi * 2 + k) * 3.0) * pitch
            my = (bot_y - u * 10.0) * pitch
            _blend_px(fr, mx, my, (242, 253, 255), 0.65 * math.sin(u * math.pi), pitch=pitch)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    cut_mask = np.repeat(np.repeat(is_wg, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else is_wg
    meta = {
        "id": cfg["id"], "label": cfg.get("label", cfg["id"]), "category": "瀑布",
        "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": N_FRAMES, "fps": FPS,
    }
    return strip, meta, cut_mask


def build_complete_water_zone_strip(src_arr: np.ndarray, cfg: dict, pitch: int = 2) -> list[tuple[Image.Image, dict, np.ndarray]]:
    """Upgrades v7_anim `water_zones` (radial pool / diagonal harbor / neon puddles) into COMPLETE opaque water GIF(s),
    automatically chunked <= MAX_STRIP_FRAME_W px wide so every browser strip <= 10,000px!"""
    x0, y0, w, h, sub, is_w, _ = _water_mask_from_poly(src_arr, cfg["poly"], cfg.get("hue_filter", "aqua"), pitch=pitch)
    if not is_w.any():
        return []

    # Snap mask strictly to native pitch so cut_mask & strip match 100%
    is_wg = is_w[0::pitch, 0::pitch]
    is_w_snap = np.repeat(np.repeat(is_wg, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else is_wg

    yy, xx = np.mgrid[:h, :w]
    mode = cfg.get("mode", "diagonal")
    if mode == "radial":
        rcx = float(cfg["center"][0]) - x0
        rcy = float(cfg["center"][1]) - y0
        dist_m = np.hypot(xx - rcx, (yy - rcy) * 1.92)
    else:
        angle = float(cfg.get("angle_deg", 26.5)) * math.pi / 180.0
        dist_m = xx * math.sin(angle) + yy * math.cos(angle) * 1.7 + np.sin(xx * 0.08) * 2.2

    wave_period = float(cfg.get("period", 20.0))
    boost = cfg.get("boost_rgb", [36, 46, 52])
    spout = cfg.get("spout")

    # Determine horizontal chunks if w > MAX_STRIP_FRAME_W
    n_chunks = max(1, int(math.ceil(w / float(MAX_STRIP_FRAME_W))))
    chunk_w = _snap_up(int(math.ceil(w / float(n_chunks))), pitch)
    results = []
    for ci in range(n_chunks):
        cx0 = ci * chunk_w
        cx1 = min(w, (ci + 1) * chunk_w)
        if cx1 <= cx0:
            continue
        cw = cx1 - cx0
        sub_m = is_w_snap[:, cx0:cx1]
        if not sub_m.any():
            continue
        sub_c = sub[:, cx0:cx1]
        dist_c = dist_m[:, cx0:cx1]
        strip = Image.new("RGBA", (cw * N_FRAMES, h), (0, 0, 0, 0))
        for fi in range(N_FRAMES):
            ph = fi / float(N_FRAMES)
            fr = np.zeros((h, cw, 4), dtype=np.uint8)
            fr[sub_m] = sub_c[sub_m]
            fr[sub_m, 3] = 255
            rp1 = (dist_c - ph * wave_period) % wave_period
            rp2 = (dist_c - ((ph + 0.5) % 1.0) * wave_period) % wave_period
            ring1 = sub_m & (rp1 >= 0.0) & (rp1 < 2.1)
            ring2 = sub_m & (~ring1) & (rp2 >= 0.0) & (rp2 < 1.6)
            if mode == "radial":
                max_r = float(cfg.get("max_r", 64.0))
                ring1 &= (dist_c > 4.0) & (dist_c < max_r)
                ring2 &= (dist_c > 9.0) & (dist_c < max_r)
            for mask_r, scale_b in ((ring2, 0.65), (ring1, 1.0)):
                if mask_r.any():
                    for c in range(3):
                        fr[mask_r, c] = np.clip(sub_c[mask_r, c].astype(np.int32) + int(boost[c] * scale_b), 0, 255).astype(np.uint8)
            if spout:
                sx0_l, sy0_l = spout["x0"] - (x0 + cx0), spout["y0"] - y0
                sx1_l, sy1_l = spout["x1"] - (x0 + cx0), spout["y1"] - y0
                if -12 <= sx0_l <= cw + 12 or -12 <= sx1_l <= cw + 12:
                    for k in range(5):
                        u = (ph + k / 5.0) % 1.0
                        _blend_px(fr, sx0_l + (sx1_l - sx0_l) * u, sy0_l + (sy1_l - sy0_l) * u, (242, 252, 255), 0.88, pitch=pitch)
                    sr = 2.0 + ((ph * 3.0) % 1.0) * 6.0
                    for ang in range(0, 360, 60):
                        _blend_px(fr, sx1_l + math.cos(math.radians(ang)) * sr,
                                  sy1_l + math.sin(math.radians(ang)) * sr * 0.5,
                                  (238, 252, 255), 0.68 * (1.0 - (sr - 2.0) / 7.0), pitch=pitch)
            strip.paste(Image.fromarray(fr, "RGBA"), (fi * cw, 0))
        cid = cfg["id"] if n_chunks == 1 else f"{cfg['id']}_p{ci}"
        meta = {
            "id": cid, "label": cfg.get("label", cid), "category": "水流/水面",
            "layer": "base", "x": x0 + cx0, "y": y0, "w": cw, "h": h, "frames": N_FRAMES, "fps": FPS,
        }
        results.append((strip, meta, sub_m))
    return results


def build_complete_lava_strip(
    src_arr: np.ndarray, x0: int, y0: int, w: int, h: int, is_lava_full: np.ndarray,
    pitch: int = 1, item_id: str = "auto_lava", label: str = "熔岩流"
) -> tuple[Image.Image, dict, np.ndarray]:
    """Complete opaque molten lava/magma flow strip with glowing yellow-gold veins & cooling crust ripples."""
    sub = src_arr[y0:y0 + h, x0:x0 + w]
    is_lg = is_lava_full[0::pitch, 0::pitch]
    sub_g = sub[0::pitch, 0::pitch]
    gh, gw = is_lg.shape[:2]
    yy, xx = np.mgrid[:gh, :gw]
    gx = xx + (x0 // pitch)
    gy = yy + (y0 // pitch)
    s_coord = gx * 0.75 + gy * 0.65
    t_coord = -gx * 0.65 + gy * 0.75
    cycle = 28.0

    strip = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))
    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        s_adv = s_coord - ph * cycle
        vein = np.sin((s_adv / cycle) * math.pi * 2.0 + np.sin(t_coord * 0.25) * 1.8)
        bright_vein = is_lg & (vein > 0.66)
        hot_core = is_lg & (vein > 0.86)
        cool_crust = is_lg & (vein < -0.72)

        fr_g = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr_g[is_lg] = sub_g[is_lg]
        fr_g[is_lg, 3] = 255
        if cool_crust.any():
            fr_g[cool_crust, 0] = np.clip(sub_g[cool_crust, 0].astype(np.int32) - 24, 0, 255).astype(np.uint8)
            fr_g[cool_crust, 1] = np.clip(sub_g[cool_crust, 1].astype(np.int32) - 20, 0, 255).astype(np.uint8)
            fr_g[cool_crust, 2] = np.clip(sub_g[cool_crust, 2].astype(np.int32) - 10, 0, 255).astype(np.uint8)
        if bright_vein.any():
            fr_g[bright_vein, 0] = np.clip(sub_g[bright_vein, 0].astype(np.int32) + 38, 0, 255).astype(np.uint8)
            fr_g[bright_vein, 1] = np.clip(sub_g[bright_vein, 1].astype(np.int32) + 46, 0, 255).astype(np.uint8)
            fr_g[bright_vein, 2] = np.clip(sub_g[bright_vein, 2].astype(np.int32) + 18, 0, 255).astype(np.uint8)
        if hot_core.any():
            fr_g[hot_core, :3] = [255, 242, 168]

        fr = np.repeat(np.repeat(fr_g, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else fr_g
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    cut_mask = np.repeat(np.repeat(is_lg, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else is_lg
    meta = {
        "id": item_id, "label": label, "category": "熔岩/岩浆",
        "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": N_FRAMES, "fps": FPS,
    }
    return strip, meta, cut_mask


def build_complete_grass_strip(
    src_arr: np.ndarray, x0: int, y0: int, w: int, h: int, is_g_full: np.ndarray,
    tuft_grad: float = 15.0, pitch: int = 2, item_id: str = "grass", label: str = "草丛/植被",
    category: str = "草丛/植被"
) -> tuple[Image.Image, dict, np.ndarray]:
    """Complete opaque swaying grass/foliage/reeds/wheat strip (100% self-contained, zero holes!)."""
    sub = src_arr[y0:y0 + h, x0:x0 + w]
    is_gg = is_g_full[0::pitch, 0::pitch]
    sub_g = sub[0::pitch, 0::pitch]
    gh, gw = is_gg.shape[:2]

    r = sub_g[:, :, 0].astype(np.float32)
    g = sub_g[:, :, 1].astype(np.float32)
    b = sub_g[:, :, 2].astype(np.float32)
    lum = (r + g + b) / 3.0
    lpad = np.pad(lum, 1, mode="edge")
    grad = np.abs(lum - lpad[:-2, 1:-1]) + np.abs(lum - lpad[1:-1, :-2])
    is_tuft = is_gg & (grad > tuft_grad)
    if is_tuft.sum() < max(12, int(is_gg.sum() * 0.04)) and is_gg.any():
        # Adaptive fallback on very smooth grass patches so wind wave is always clearly visible
        t_adapt = float(np.percentile(grad[is_gg], 78))
        is_tuft = is_gg & (grad >= max(4.0, t_adapt))

    yy, xx = np.mgrid[:gh, :gw]
    gx = xx + (x0 // pitch)
    gy = yy + (y0 // pitch)
    wave_coord = gx * 0.72 + gy * 0.42
    wave_len = 42.0 if pitch == 2 else 34.0

    strip = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))
    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        gust = np.sin((wave_coord / wave_len - ph) * math.pi * 2.0)
        bend = is_tuft & (gust > 0.56)

        # Complete self-contained opaque grass pixels!
        fr_g = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr_g[is_gg] = sub_g[is_gg]
        fr_g[is_gg, 3] = 255

        ys_b, xs_b = np.nonzero(bend)
        if len(xs_b):
            nx = np.clip(xs_b + 1, 0, gw - 1)
            fr_g[ys_b, nx, 0] = np.clip(sub_g[ys_b, xs_b, 0].astype(np.int32) + 16, 0, 255).astype(np.uint8)
            fr_g[ys_b, nx, 1] = np.clip(sub_g[ys_b, xs_b, 1].astype(np.int32) + 20, 0, 255).astype(np.uint8)
            fr_g[ys_b, nx, 2] = np.clip(sub_g[ys_b, xs_b, 2].astype(np.int32) + 10, 0, 255).astype(np.uint8)
            fr_g[ys_b, nx, 3] = 255
            fr_g[ys_b, xs_b, 0] = np.clip(sub_g[ys_b, xs_b, 0].astype(np.int32) - 10, 0, 255).astype(np.uint8)
            fr_g[ys_b, xs_b, 1] = np.clip(sub_g[ys_b, xs_b, 1].astype(np.int32) - 8, 0, 255).astype(np.uint8)
            fr_g[ys_b, xs_b, 2] = np.clip(sub_g[ys_b, xs_b, 2].astype(np.int32) - 6, 0, 255).astype(np.uint8)

        fr = np.repeat(np.repeat(fr_g, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else fr_g
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    cut_mask = np.repeat(np.repeat(is_gg, pitch, axis=0), pitch, axis=1)[:h, :w] if pitch > 1 else is_gg
    meta = {
        "id": item_id, "label": label, "category": category,
        "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": N_FRAMES, "fps": FPS,
    }
    return strip, meta, cut_mask


def build_complete_grass_from_poly(src_arr: np.ndarray, cfg: dict, existing_cut: np.ndarray,
                                   pitch: int = 2) -> tuple[Image.Image, dict, np.ndarray] | None:
    poly = cfg["poly"]
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = _snap_down(max(0, int(min(xs)) - 2), pitch)
    y0 = _snap_down(max(0, int(min(ys)) - 2), pitch)
    x1 = _snap_up(min(src_arr.shape[1], int(max(xs)) + 2), pitch)
    y1 = _snap_up(min(src_arr.shape[0], int(max(ys)) + 2), pitch)
    x1 = min(src_arr.shape[1], x1); y1 = min(src_arr.shape[0], y1)
    w = max(pitch, _snap_down(x1 - x0, pitch))
    h = max(pitch, _snap_down(y1 - y0, pitch))
    x1, y1 = x0 + w, y0 + h

    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = src_arr[y0:y1, x0:x1]
    pm = (np.array(pim) > 127) & (sub[:, :, 3] > 180) & (~existing_cut[y0:y1, x0:x1])
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    gtype = cfg.get("grass_filter", "green")
    if gtype == "green":
        is_g = pm & (g >= r + 4) & (g >= b + 8) & (g > 52) & (g < 225)
    elif gtype == "autumn_reed":
        is_g = pm & (((g >= b + 12) & (r > 70)) | ((r > 125) & (g > 85) & (b < 90)))
    elif gtype == "night_grass":
        # Strict emerald-teal marsh grass/reeds: cleanly rejects moonlit grey-teal stone bridges & cobble masonry!
        is_g = pm & (g >= r + 15) & (g > 42) & (g < 145) & ((b - g) < 12)
        is_g = _dilate_mask(_erode_mask(is_g, 1), 1) & is_g
    elif gtype == "bamboo":
        is_g = pm & (g >= b + 14) & (g > 60) & (g < 225)
    elif gtype == "sakura":
        is_g = pm & (((r > 105) & (b > 72) & ((r - g) >= 5)) | ((r > 190) & (g > 145) & (b > 130)))
    else:
        is_g = pm

    if int(is_g.sum()) < 24:
        return None
    cat = "樱花树冠" if gtype == "sakura" else "草丛/植被"
    return build_complete_grass_strip(
        src_arr, x0, y0, w, h, is_g,
        tuft_grad=float(cfg.get("tuft_grad", 16.0)), pitch=pitch,
        item_id=cfg["id"], label=cfg.get("label", cfg["id"]), category=cat,
    )


def build_fg_region_strip_upgraded(cfg: dict, pitch: int = 2) -> list[tuple[Image.Image, dict]]:
    """Upgraded `layer: 'fg'` builder supporting BOTH v7_anim & v7_outdoor_anim schemas,
    with crisp breathing pixel lamp filament core + twinkle cross (ZERO blank/static lamp GIFs!)
    and automatic horizontal chunking if width > MAX_STRIP_FRAME_W!"""
    bx0, by0, bx1, by1 = cfg["box"]
    w, h = bx1 - bx0, by1 - by0
    rng = np.random.default_rng(_stable_seed(cfg["id"]))

    particles = []
    for pz in cfg.get("particle_zones", []):
        px0, py0, px1, py1 = pz["box"]
        cnt = int(pz.get("count", 6))
        kind = pz.get("kind", "petal")
        col = tuple(pz.get("rgb", [255, 224, 232]))
        for _ in range(cnt):
            particles.append((float(rng.uniform(px0 - bx0, px1 - bx0)),
                              float(rng.uniform(py0 - by0, py1 - by0)),
                              float(rng.uniform(0, 1)), kind, col))
    motes = []
    for mz in cfg.get("mote_zones", []):
        mx0, my0, mx1, my1 = mz["box"]
        cnt = int(mz.get("count", 8))
        col = tuple(mz.get("rgb", [255, 248, 214]))
        for _ in range(cnt):
            motes.append((float(rng.uniform(mx0 - bx0, mx1 - bx0)),
                          float(rng.uniform(my0 - by0, my1 - by0)),
                          float(rng.uniform(0, 1)), col))

    # Render full region frames first, then tight-crop or chunk if w > MAX_STRIP_FRAME_W
    frames_arr = []
    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        arr = np.zeros((h, w, 4), dtype=np.uint8)

        for lg in cfg.get("lamps", []):
            pulse = 0.5 + 0.5 * math.sin((ph + float(lg.get("phase_off", 0.0))) * math.pi * 2.0)
            col = tuple(lg.get("rgb", [255, 214, 128]))
            _add_tight_lamp(arr, lg["sx"] - bx0, lg["sy"] - by0, float(lg.get("radius", 22)),
                            color=col, strength=float(lg.get("base", 0.06)) + float(lg.get("amp", 0.05)) * pulse,
                            bloom_alpha=float(lg.get("bloom_alpha", 72.0)),
                            pitch=pitch, pulse=pulse, add_core=True)

        for fz in cfg.get("fires", []):
            _draw_fire(arr, fz["sx"] - bx0, fz["sy"] - by0, float(fz.get("w", 16)), float(fz.get("h", 12)),
                       (ph + float(fz.get("phase_off", 0.0))) % 1.0, embers=int(fz.get("embers", 3)), pitch=pitch)

        for st in cfg.get("steams", []):
            _draw_steam_wisp(arr, st["sx"] - bx0, st["sy"] - by0, (ph + float(st.get("phase_off", 0.0))) % 1.0,
                             height=float(st.get("height", 26)), amp=float(st.get("amp", 2.8)),
                             count=int(st.get("count", 3)), rgb=tuple(st.get("rgb", [252, 250, 244])),
                             max_alpha=float(st.get("alpha", 0.50)), pitch=pitch)

        for crt in cfg.get("crts", []):
            cx0, cy0, cx1, cy1 = crt["box"]
            cx0 -= bx0; cy0 -= by0; cx1 -= bx0; cy1 -= by0
            col = tuple(crt.get("rgb", [120, 245, 255]))
            sy = int(round(cy0 + ((ph + float(crt.get("phase_off", 0.0))) % 1.0) * max(2, cy1 - cy0)))
            for px in range(max(0, cx0), min(w, cx1), pitch):
                _blend_px(arr, px, sy, col, 0.42, pitch=pitch)
            if (fi // 6 + int(crt.get("phase_off", 0) * 10)) % 2 == 0:
                _blend_px(arr, cx0 + pitch, cy0 + pitch, (255, 255, 255), 0.60, pitch=pitch)

        for lf in cfg.get("falling_leaves", []):
            u = (ph + float(lf.get("phase_off", 0.0))) % 1.0
            px = (lf["sx"] - bx0) + math.sin(u * math.pi * 2.2) * float(lf.get("sway", 10.0)) + u * float(lf.get("dx", 12.0))
            py = (lf["sy"] - by0) + u * float(lf.get("dy", 58.0))
            _blend_px(arr, px, py, tuple(lf.get("rgb", [228, 78, 52])), 0.85 * math.sin(u * math.pi), pitch=pitch)

        for mx, my, moff, mcol in motes:
            u = (ph + moff) % 1.0
            _blend_px(arr, mx + u * 14.0, my + u * 9.0, mcol, 0.58 * math.sin(u * math.pi), pitch=pitch)

        for px0, py0, poff, kind, col in particles:
            u = (ph + poff) % 1.0
            if kind in ("petal", "leaf"):
                px = px0 + u * 28.0 + math.sin(u * math.pi * 2.2 + poff * 6.0) * 8.0
                py = py0 + u * 44.0
                a = 0.82 * math.sin(u * math.pi)
            elif kind == "snow":
                px = px0 - u * 18.0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 5.0
                py = py0 + u * 52.0
                a = 0.80 * math.sin(u * math.pi)
            elif kind == "firefly":
                px = px0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 10.0
                py = py0 + math.cos(u * math.pi * 2.0 + poff * 4.0) * 6.0
                a = 0.88 * (math.sin(u * math.pi) ** 1.4)
            elif kind == "rain":
                px = px0 - u * 18.0
                py = py0 + u * 64.0
                a = 0.68 * math.sin(u * math.pi)
                _blend_px(arr, px + pitch, py - 3 * pitch, col, a * 0.58, pitch=pitch)
            elif kind == "fountain":
                ang = (poff - 0.5) * 1.4
                px = px0 + math.sin(ang) * u * 26.0
                py = py0 - math.sin(u * math.pi) * 20.0 + u * 14.0
                a = 0.82 * math.sin(u * math.pi)
            else:
                px = px0 + u * 16.0; py = py0 + u * 10.0; a = 0.55 * math.sin(u * math.pi)
            _blend_px(arr, px, py, col, a, pitch=pitch)

        frames_arr.append(arr)

    # Chunk horizontally if width > MAX_STRIP_FRAME_W
    n_chunks = max(1, int(math.ceil(w / float(MAX_STRIP_FRAME_W))))
    chunk_w = _snap_up(int(math.ceil(w / float(n_chunks))), pitch)
    out_list = []
    for ci in range(n_chunks):
        cx0 = ci * chunk_w
        cx1 = min(w, (ci + 1) * chunk_w)
        cw = cx1 - cx0
        if cw <= 0:
            continue
        # Skip empty chunk
        if not any((fr[:, cx0:cx1, 3] >= 10).any() for fr in frames_arr):
            continue
        strip = Image.new("RGBA", (cw * N_FRAMES, h), (0, 0, 0, 0))
        for fi, fr in enumerate(frames_arr):
            strip.paste(Image.fromarray(fr[:, cx0:cx1], "RGBA"), (fi * cw, 0))
        cid = cfg["id"] if n_chunks == 1 else f"{cfg['id']}_p{ci}"
        meta = {
            "id": cid, "label": cfg.get("label", cid), "category": "光晕/火焰/粒子",
            "layer": "fg", "x": bx0 + cx0, "y": by0, "w": cw, "h": h, "frames": N_FRAMES, "fps": FPS,
        }
        out_list.append((strip, meta))
    return out_list


# =============================================================================
# 4. Universal Auto-Detectors (Sky-Safe Water, Lava, Grass, Lights, Weather)
# =============================================================================

def _detect_sky_mask(base_arr: np.ndarray, rt: dict) -> np.ndarray:
    """Detects top-edge sky/clouds pixels so sky is NEVER misclassified as water or grass."""
    h, w = base_arr.shape[:2]
    sky = np.zeros((h, w), dtype=bool)
    if rt.get("transparent_exterior"):
        return sky
    amb = rt.get("ambient") or {}
    bg_style = str(amb.get("bg_style", "")).lower()

    r = base_arr[:, :, 0].astype(np.int32)
    g = base_arr[:, :, 1].astype(np.int32)
    b = base_arr[:, :, 2].astype(np.int32)
    a = base_arr[:, :, 3] > 180

    # Check if top border looks like sky/clouds (blue/cyan/sunset/void sky along y=0..4)
    top_band = base_arr[:4, :, :]
    tr, tg, tb = top_band[:, :, 0].astype(np.int32), top_band[:, :, 1].astype(np.int32), top_band[:, :, 2].astype(np.int32)
    top_blue_frac = float(((tb >= tr + 8) & (tb > 85)).mean())
    top_dark_frac = float(((tr + tg + tb) < 120).mean())
    has_sky_top = (bg_style in ("clouds", "sky", "night", "stars", "sunset", "twilight", "void", "space")) or (
        (not rt.get("is_ground", False)) and (top_blue_frac > 0.35 or top_dark_frac > 0.45)
    )
    if not has_sky_top:
        return sky

    # Flood-fill sky-like pixels (blue sky OR bright cloud puffs) starting from y=0 in upper 52%
    sky_cand = a & (np.arange(h)[:, None] < int(h * 0.55)) & (
        ((b >= r + 4) & (b > 75)) | ((r > 185) & (g > 175) & (b > 160)) | ((r + g + b) < 110)
    )
    q = deque()
    for x in range(w):
        if sky_cand[0, x]:
            sky[0, x] = True
            q.append((0, x))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < h and 0 <= nx < w and sky_cand[ny, nx] and not sky[ny, nx]:
                sky[ny, nx] = True
                q.append((ny, nx))
    return _dilate_mask(sky, 2)


def _estimate_flow_vec(mask: np.ndarray, projection: str = "iso") -> tuple[float, float]:
    ys, xs = np.nonzero(mask)
    if len(xs) < 40:
        return (-0.8944, 0.4472) if projection == "iso" else (1.0, 0.0)
    pts = np.stack([xs - xs.mean(), ys - ys.mean()], axis=1).astype(np.float64)
    cov = np.cov(pts.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    ratio = float(eigvals[1] / max(1e-6, eigvals[0]))
    if ratio >= 2.0:
        v = eigvecs[:, 1]
        if v[1] < 0:
            v = -v
        nrm = math.hypot(float(v[0]), float(v[1])) + 1e-9
        return (float(v[0] / nrm), float(v[1] / nrm))
    return (-0.8944, 0.4472) if projection == "iso" else (1.0, 0.0)


def _chunk_mask_boxes(mask: np.ndarray, pitch: int = 1, max_w: int = 360) -> list[tuple[int, int, int, int]]:
    """Returns tight pitch-aligned (x0, y0, w, h) chunks covering mask with each chunk w <= max_w."""
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return []
    H, W = mask.shape
    x0 = _snap_down(int(xs.min()), pitch)
    y0 = _snap_down(int(ys.min()), pitch)
    x1 = min(W, _snap_up(int(xs.max()) + 1, pitch))
    y1 = min(H, _snap_up(int(ys.max()) + 1, pitch))
    tw = x1 - x0
    n_chunks = max(1, int(math.ceil(tw / float(max_w))))
    cw_nom = _snap_up(int(math.ceil(tw / float(n_chunks))), pitch)
    boxes = []
    for ci in range(n_chunks):
        cx0 = x0 + ci * cw_nom
        cx1 = min(x1, x0 + (ci + 1) * cw_nom)
        if cx1 <= cx0:
            continue
        sub = mask[y0:y1, cx0:cx1]
        sys_s, sxs_s = np.nonzero(sub)
        if len(sys_s) == 0:
            continue
        ly0 = y0 + _snap_down(int(sys_s.min()), pitch)
        ly1 = min(H, y0 + _snap_up(int(sys_s.max()) + 1, pitch))
        lx0 = cx0 + _snap_down(int(sxs_s.min()), pitch)
        lx1 = min(W, cx0 + _snap_up(int(sxs_s.max()) + 1, pitch))
        bw = _snap_down(lx1 - lx0, pitch)
        bh = _snap_down(ly1 - ly0, pitch)
        if bw >= pitch and bh >= pitch:
            boxes.append((lx0, ly0, bw, bh))
    return boxes


def auto_detect_base_animations(
    base_arr: np.ndarray, rt: dict, existing_cut: np.ndarray,
    has_existing_water: bool, has_existing_grass: bool, pitch: int
) -> list[tuple[Image.Image, dict, np.ndarray]]:
    """Auto-detects missing base water, lava, and outdoor grass/foliage regions safely with ZERO sky false positives."""
    H, W = base_arr.shape[:2]
    sid = f"{rt.get('id', '')} {rt.get('title', '')} {rt.get('zh_title', '')}".lower()
    sky_mask = _detect_sky_mask(base_arr, rt)
    a = (base_arr[:, :, 3] > 200) & (~existing_cut) & (~sky_mask)
    r = base_arr[:, :, 0].astype(np.int32)
    g = base_arr[:, :, 1].astype(np.int32)
    b = base_arr[:, :, 2].astype(np.int32)

    results = []
    local_cut = existing_cut.copy()

    # 1. Auto Water Detection (only if scene doesn't already have base water & isn't purely dry indoor/sci-fi)
    dry_keywords = ("tavern", "library", "bakery", "apothecary", "subway", "command_deck", "orbital",
                    "clockwork", "colosseum", "graveyard", "spider_web", "cathedral_nave", "observatory",
                    "railway", "sandstorm", "colony_landing", "helipad", "windmill", "stonehenge")
    water_keywords = ("water", "canal", "river", "stream", "creek", "lake", "pond", "pool", "harbor",
                      "beach", "oasis", "waterfall", "swamp", "marsh", "bog", "glacier", "spring",
                      "onsen", "cloister", "seaside", "coastal", "rainy")
    allow_auto_water = (not has_existing_water) and (
        any(k in sid for k in water_keywords) or (not any(k in sid for k in dry_keywords) and not rt.get("transparent_exterior"))
    )
    if allow_auto_water:
        is_w = a & (b >= r + 16) & (g >= r + 6) & (b > 85) & ((g - b) < 28) & ((r + g + b) < 680)
        is_w = _dilate_mask(_erode_mask(is_w, 1), 1) & a
        min_area = 480 if pitch == 2 else 140
        comps = _connected_components(is_w, min_area=min_area)
        # Keep top 3 water bodies
        w_idx = 0
        for comp in comps[:3]:
            cmask = np.zeros((H, W), dtype=bool)
            cmask[comp["ys"], comp["xs"]] = True
            cmask &= (~local_cut)
            # Snap to pitch
            cm_g = cmask[0::pitch, 0::pitch]
            cm_snap = np.repeat(np.repeat(cm_g, pitch, axis=0), pitch, axis=1)[:H, :W] if pitch > 1 else cm_g
            cm_snap &= (base_arr[:, :, 3] > 180)
            if int(cm_snap.sum()) < min_area:
                continue
            fvec = _estimate_flow_vec(cm_snap, rt.get("projection", "iso"))
            for bx, by, bw, bh in _chunk_mask_boxes(cm_snap, pitch=pitch, max_w=360):
                sub_m = cm_snap[by:by + bh, bx:bx + bw]
                if int(sub_m.sum()) < 60:
                    continue
                st, meta, cm = build_complete_flowing_water_strip(
                    base_arr, bx, by, bw, bh, sub_m, flow_vec=fvec,
                    pitch=pitch, item_id=f"auto_water_{w_idx}", label=f"自动水面流光 #{w_idx + 1}",
                )
                meta["auto_generated"] = True
                local_cut[by:by + bh, bx:bx + bw] |= cm
                results.append((st, meta, cm))
                w_idx += 1

    # 2. Auto Lava / Magma Detection
    lava_keywords = ("lava", "volcan", "abyss", "inferno", "magma", "caldera", "obsidian")
    if (not has_existing_water) and any(k in sid for k in lava_keywords):
        avail = (base_arr[:, :, 3] > 200) & (~local_cut) & (~sky_mask)
        is_lava = avail & (r > 182) & ((r - b) > 85) & (g > 55) & (g < r - 10)
        is_lava = _dilate_mask(_erode_mask(is_lava, 1), 1) & avail
        min_area = 360 if pitch == 2 else 120
        comps = _connected_components(is_lava, min_area=min_area)
        l_idx = 0
        for comp in comps[:3]:
            cmask = np.zeros((H, W), dtype=bool)
            cmask[comp["ys"], comp["xs"]] = True
            cm_g = cmask[0::pitch, 0::pitch]
            cm_snap = np.repeat(np.repeat(cm_g, pitch, axis=0), pitch, axis=1)[:H, :W] if pitch > 1 else cm_g
            cm_snap &= (base_arr[:, :, 3] > 180) & (~local_cut)
            if int(cm_snap.sum()) < min_area:
                continue
            for bx, by, bw, bh in _chunk_mask_boxes(cm_snap, pitch=pitch, max_w=360):
                sub_m = cm_snap[by:by + bh, bx:bx + bw]
                if int(sub_m.sum()) < 60:
                    continue
                st, meta, cm = build_complete_lava_strip(
                    base_arr, bx, by, bw, bh, sub_m, pitch=pitch,
                    item_id=f"auto_lava_{l_idx}", label=f"熔岩流涌 #{l_idx + 1}",
                )
                meta["auto_generated"] = True
                local_cut[by:by + bh, bx:bx + bw] |= cm
                results.append((st, meta, cm))
                l_idx += 1

    # 3. Auto Outdoor Grass / Foliage / Wheat / Autumn Meadow Detection
    nature_keywords = (
        "grass", "meadow", "hillside", "windmill", "forest", "valley", "clearing", "farm", "wheat",
        "garden", "cloister", "courtyard", "shrine", "pass", "ruin", "swamp", "marsh", "bog",
        "oasis", "bamboo", "sakura", "autumn", "maple", "creek", "canal", "trail", "village",
        "stonehenge", "island", "lake", "hill", "mountain", "canyon", "viaduct", "colosseum",
        "graveyard", "catacomb", "temple", "worldtree", "archipelago", "lighthouse", "beach",
        "harbor", "park", "plaza", "crossroads", "research_plaza",
        "overgrown", "railway", "rail", "yard", "jungle", "grove", "glade", "cliff", "camp",
    )
    # All transparent_exterior architectural cutaway dioramas (v7_01..07, s51..55, tavern, library)
    # contain indoor tatami/rugs/window-views, NEVER open outdoor meadows -> skip auto_grass!
    indoor_cutaway = bool(rt.get("transparent_exterior"))
    allow_auto_grass = (not has_existing_grass) and (not indoor_cutaway) and any(k in sid for k in nature_keywords)
    if allow_auto_grass:
        avail = (base_arr[:, :, 3] > 200) & (~local_cut) & (~sky_mask)
        if any(k in sid for k in ("autumn", "maple")):
            is_g = avail & (((g >= b + 18) & (g >= r - 10) & (g > 58) & (g < 222)) |
                            ((r > 158) & (g > 72) & (g < 145) & (b < 68)))
            cat = "秋叶/草丛"
        elif any(k in sid for k in ("wheat", "farm")):
            is_g = avail & (((g >= r - 4) & (g >= b + 24) & (g > 58) & (g < 222)) |
                            ((r > 170) & (g > 136) & (b < 88) & ((r - b) > 68)))
            cat = "麦浪/草丛"
        else:
            # Captures BOTH lush emerald shadow grass AND sunlit golden-green meadow grass
            # while cleanly excluding beige cobblestones (r > g + 10, g - b < 36) & warm dirt (r > g + 22)!
            is_g = avail & (
                ((g >= r + 4) & (g >= b + 16) & (g > 54) & (g < 225) & (r < 200)) |
                ((g >= r - 6) & (g >= b + 34) & (g > 75) & (g < 218) & (r < 205))
            )
            cat = "草丛/植被"
        # Clean isolated 1px speckles cleanly while keeping full meadow connectivity
        is_g = _dilate_mask(_erode_mask(is_g, 1), 1) & is_g
        min_area = 480 if pitch == 2 else 140
        comps = _connected_components(is_g, min_area=min_area)
        # Merge all valid meadow/foliage components into one unified mask before clean non-overlapping chunking!
        merged_g = np.zeros((H, W), dtype=bool)
        for comp in comps[:12]:
            merged_g[comp["ys"], comp["xs"]] = True
        if pitch > 1:
            mg_g = merged_g[0::pitch, 0::pitch]
            merged_g = np.repeat(np.repeat(mg_g, pitch, axis=0), pitch, axis=1)[:H, :W]
        merged_g &= (base_arr[:, :, 3] > 180) & (~local_cut)
        if int(merged_g.sum()) >= min_area:
            g_idx = 0
            for bx, by, bw, bh in _chunk_mask_boxes(merged_g, pitch=pitch, max_w=340):
                sub_m = merged_g[by:by + bh, bx:bx + bw]
                if int(sub_m.sum()) < 80:
                    continue
                st, meta, cm = build_complete_grass_strip(
                    base_arr, bx, by, bw, bh, sub_m,
                    tuft_grad=14.0, pitch=pitch,
                    item_id=f"auto_grass_{g_idx}", label=f"微风草坪 #{g_idx + 1}", category=cat,
                )
                meta["auto_generated"] = True
                local_cut[by:by + bh, bx:bx + bw] |= cm
                results.append((st, meta, cm))
                g_idx += 1

    return results


def auto_build_fg_lights_and_ambient(
    rt: dict, W: int, H: int, pitch: int, has_existing_fg: bool
) -> list[tuple[Image.Image, dict]]:
    """Synthesizes crisp `layer: 'fg'` GIFs for rt['lights'] and rt['ambient'] / biome atmosphere
    whenever a scene doesn't already have bespoke fg strips covering them."""
    if has_existing_fg:
        return []

    out_list = []
    floor_h = {fl["id"]: float(fl.get("y", 0.0)) for fl in (rt.get("floors") or [])}
    lights = rt.get("lights") or []

    # 1. Project rt["lights"] into screen coordinates & cluster spatially (<= 360px wide per GIF!)
    proj_lights = []
    for idx, lg in enumerate(lights):
        fy = floor_h.get(lg.get("floor", 0), 0.0)
        y_off = float(lg["y_off"]) if "y_off" in lg else float(lg.get("wy", 12.0))
        sx, sy = _project_world(rt, float(lg.get("wx", 0.0)), fy + y_off, float(lg.get("wz", 0.0)))
        if 8 <= sx < W - 8 and 8 <= sy < H - 8:
            col = _parse_color_rgb(lg.get("color"), default=(255, 214, 128))
            rad = min(26.0 * pitch, max(10.0 * pitch, float(lg.get("radius", 24.0)) * 0.55))
            proj_lights.append({"sx": sx, "sy": sy, "radius": rad, "rgb": col, "phase_off": (idx * 0.29) % 1.0})

    if proj_lights:
        # Sort by sx and pack into groups with x-span <= 300px
        proj_lights.sort(key=lambda d: d["sx"])
        groups = []
        cur = [proj_lights[0]]
        for lg in proj_lights[1:]:
            if (lg["sx"] - cur[0]["sx"]) <= 280:
                cur.append(lg)
            else:
                groups.append(cur)
                cur = [lg]
        groups.append(cur)

        for gi, grp in enumerate(groups):
            pad = int(max(10 * pitch, min(20 * pitch, max(g["radius"] for g in grp) * 0.55)))
            x0 = _snap_down(max(0, int(min(g["sx"] for g in grp)) - pad), pitch)
            y0 = _snap_down(max(0, int(min(g["sy"] for g in grp)) - pad), pitch)
            x1 = min(W, _snap_up(int(max(g["sx"] for g in grp)) + pad, pitch))
            y1 = min(H, _snap_up(int(max(g["sy"] for g in grp)) + pad, pitch))
            if (x1 - x0) > MAX_STRIP_FRAME_W:
                x1 = x0 + MAX_STRIP_FRAME_W
            bw, bh = max(8 * pitch, x1 - x0), max(8 * pitch, y1 - y0)
            strip = Image.new("RGBA", (bw * N_FRAMES, bh), (0, 0, 0, 0))
            for fi in range(N_FRAMES):
                ph = fi / float(N_FRAMES)
                arr = np.zeros((bh, bw, 4), dtype=np.uint8)
                for g in grp:
                    pulse = 0.5 + 0.5 * math.sin((ph + g["phase_off"]) * math.pi * 2.0)
                    _add_tight_lamp(
                        arr, g["sx"] - x0, g["sy"] - y0, g["radius"],
                        color=g["rgb"], strength=0.07 + 0.06 * pulse, bloom_alpha=72.0,
                        pitch=pitch, pulse=pulse, add_core=True,
                    )
                strip.paste(Image.fromarray(arr, "RGBA"), (fi * bw, 0))
            cid = "auto_lights_glow" if len(groups) == 1 else f"auto_lights_glow_{gi}"
            meta = {
                "id": cid, "label": "场景光源脉动" if len(groups) == 1 else f"场景光源脉动 #{gi + 1}",
                "category": "光源/灯火", "layer": "fg",
                "x": x0, "y": y0, "w": bw, "h": bh, "frames": N_FRAMES, "fps": FPS,
                "auto_generated": True,
            }
            out_list.append((strip, meta))

    # 2. Scene Ambient Weather / Seasonal Particles GIF (1 compact centered 360px region!)
    amb = rt.get("ambient") or {}
    weather = str(amb.get("weather") or "").lower()
    sid = f"{rt.get('id', '')} {rt.get('title', '')}".lower()

    if weather == "neon_rain" or "rain" in sid or "cyber" in sid:
        pkind, pcol, plabel = "rain", (152, 226, 255), "霓虹细雨"
    elif weather == "snowfall" or "snow" in sid or "glacier" in sid or "winter" in sid:
        pkind, pcol, plabel = "snow", (242, 248, 255), "飘落雪花"
    elif amb.get("petal_emitters") or "sakura" in sid:
        pkind, pcol, plabel = "petal", (255, 208, 224), "樱花飘瓣"
    elif "autumn" in sid or "maple" in sid:
        pkind, pcol, plabel = "leaf", (236, 98, 52), "飘落红叶"
    elif weather == "embers" or any(k in sid for k in ("lava", "volcan", "abyss", "tavern", "hearth", "vampire", "graveyard", "colosseum", "ruin", "sandstorm")):
        pkind, pcol, plabel = "ember", (255, 198, 96), "微光火星"
    elif weather == "fireflies" or any(k in sid for k in ("forest", "swamp", "marsh", "bog", "cavern", "spider", "mushroom", "underdark", "alien", "moonlit", "starlight")):
        pkind, pcol, plabel = "firefly", (222, 255, 148), "林间萤火"
    elif weather == "onsen_steam" or "onsen" in sid:
        pkind, pcol, plabel = "steam", (244, 248, 252), "温泉雾气"
    else:
        pkind, pcol, plabel = "mote", (255, 244, 202), "日光微尘"

    aw = min(360 if pitch == 1 else 380, int(W * 0.58))
    ah = min(240 if pitch == 1 else 380, int(H * 0.64))
    aw, ah = _snap_down(aw, pitch), _snap_down(ah, pitch)
    ax0 = _snap_down((W - aw) // 2, pitch)
    ay0 = _snap_down(int((H - ah) * 0.45), pitch)
    rng = np.random.default_rng(_stable_seed(rt.get("id", "scene")))
    n_pts = 16 if pkind in ("rain", "snow") else 12
    pts = [(float(rng.uniform(12, aw - 12)), float(rng.uniform(12, ah - 12)), float(rng.uniform(0, 1))) for _ in range(n_pts)]

    strip = Image.new("RGBA", (aw * N_FRAMES, ah), (0, 0, 0, 0))
    for fi in range(N_FRAMES):
        ph = fi / float(N_FRAMES)
        arr = np.zeros((ah, aw, 4), dtype=np.uint8)
        for px0, py0, poff in pts:
            u = (ph + poff) % 1.0
            env = math.sin(u * math.pi)
            if pkind == "rain":
                px = (px0 - u * 22.0 * pitch) % aw
                py = (py0 + u * 64.0 * pitch) % ah
                a = 0.72 * (0.35 + 0.65 * env)
                _blend_px(arr, px, py, pcol, a, pitch=pitch)
                _blend_px(arr, px + pitch, py - 2 * pitch, pcol, a * 0.55, pitch=pitch)
            elif pkind == "snow":
                px = (px0 - u * 14.0 * pitch + math.sin(u * math.pi * 2.0 + poff * 6.0) * 4.0 * pitch) % aw
                py = (py0 + u * 44.0 * pitch) % ah
                _blend_px(arr, px, py, pcol, 0.82 * (0.3 + 0.7 * env), pitch=pitch)
            elif pkind in ("petal", "leaf"):
                px = (px0 + u * 24.0 * pitch + math.sin(u * math.pi * 2.2 + poff * 6.0) * 6.0 * pitch) % aw
                py = (py0 + u * 36.0 * pitch) % ah
                _blend_px(arr, px, py, pcol, 0.85 * env, pitch=pitch)
            elif pkind == "ember":
                px = px0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 6.0 * pitch
                py = (py0 - u * 42.0 * pitch) % ah
                _blend_px(arr, px, py, pcol, 0.86 * env, pitch=pitch)
            elif pkind == "firefly":
                px = px0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 8.0 * pitch
                py = py0 + math.cos(u * math.pi * 2.0 + poff * 4.0) * 5.0 * pitch
                _blend_px(arr, px, py, pcol, 0.90 * (env ** 1.3), pitch=pitch)
            elif pkind == "steam":
                _draw_steam_wisp(arr, px0, py0, u, height=16.0 * pitch, amp=2.2 * pitch, count=1, rgb=pcol, max_alpha=0.52, pitch=pitch)
            else:
                px = (px0 + u * 18.0 * pitch) % aw
                py = (py0 + u * 10.0 * pitch) % ah
                _blend_px(arr, px, py, pcol, 0.68 * env, pitch=pitch)
        strip.paste(Image.fromarray(arr, "RGBA"), (fi * aw, 0))

    meta = {
        "id": "auto_ambient_fx", "label": plabel, "category": "氛围/天气粒子",
        "layer": "fg", "x": ax0, "y": ay0, "w": aw, "h": ah, "frames": N_FRAMES, "fps": FPS,
        "auto_generated": True,
    }
    out_list.append((strip, meta))
    return out_list


# =============================================================================
# 5. Built-in Self-Audit & Scene Upgrade Pipeline
# =============================================================================

def audit_scene(scene_dir: Path, rt: dict, orig_base_arr: np.ndarray,
                cleaned_mag_mask: np.ndarray) -> dict:
    """Strictly verifies EVERY exported GIF (n_frames>=2, visible_px>0 on ALL frames, max_diff>0,
    strip width <= 10240) AND 100.00% composite alpha parity against original `out/base_clean.png`."""
    out = scene_dir / "out"
    manifest = rt.get("assets_manifest") or {}
    gifs = manifest.get("animated_gifs") or []
    errors = []

    gif_stats = []
    for g in gifs:
        gp = out / g["gif"]
        sp = out / g["strip"]
        if not gp.exists():
            errors.append(f"MISSING GIF: {g['gif']}")
            continue
        if not sp.exists():
            errors.append(f"MISSING STRIP: {g['strip']}")
            continue
        with Image.open(sp) as sim:
            sw, sh = sim.size
            if sw > 10240:
                errors.append(f"STRIP TOO WIDE ({sw}px > 10240): {g['strip']}")
        with Image.open(gp) as gim:
            nf = getattr(gim, "n_frames", 1)
            if nf < 2:
                errors.append(f"GIF FRAMES < 2 ({nf}): {g['gif']}")
                continue
            min_vis = 10 ** 9
            max_diff = 0
            f0_arr = None
            for fi in range(nf):
                gim.seek(fi)
                rgba = np.array(gim.convert("RGBA"))
                vis = int((rgba[:, :, 3] > 0).sum())
                if vis < min_vis:
                    min_vis = vis
                if fi == 0:
                    f0_arr = rgba.astype(np.int16)
                else:
                    d = int(np.abs(rgba.astype(np.int16) - f0_arr).max())
                    if d > max_diff:
                        max_diff = d
            if min_vis <= 0:
                errors.append(f"BLANK FRAME (min_vis=0): {g['gif']}")
            if max_diff <= 0:
                errors.append(f"ZERO MOTION (max_diff=0): {g['gif']}")
            gif_stats.append((g["id"], nf, min_vis, max_diff))

    # Alpha parity check across keyframes [0, 6, 12, 18, 23] against original base_clean.png!
    base_static_arr = np.array(Image.open(out / "static" / "base_static.png").convert("RGBA"))
    orig_op = (orig_base_arr[:, :, 3] > 127) & (~cleaned_mag_mask)
    base_anims = [a for a in (rt.get("animations") or []) if (a.get("layer") or "base") == "base"]
    loaded_base_strips = []
    for a in base_anims:
        loaded_base_strips.append((a, np.array(Image.open(out / a["file"]).convert("RGBA"))))

    max_holes = 0
    for fi in (0, 6, 12, 18, 23):
        comp_op = base_static_arr[:, :, 3] > 127
        for a, sarr in loaded_base_strips:
            w, h = a["w"], a["h"]
            ax, ay = a["x"], a["y"]
            nf_s = a.get("frames", N_FRAMES)
            fidx = fi % nf_s
            tile_op = sarr[:, fidx * w:(fidx + 1) * w, 3] > 127
            y1 = min(comp_op.shape[0], ay + h)
            x1 = min(comp_op.shape[1], ax + w)
            comp_op[ay:y1, ax:x1] |= tile_op[:y1 - ay, :x1 - ax]
        holes = int((orig_op & (~comp_op)).sum())
        if holes > max_holes:
            max_holes = holes
    if max_holes > 0:
        errors.append(f"ALPHA PARITY HOLES: {max_holes} pixels missing vs original base_clean.png")

    # Preview GIF check
    prev_p = out / rt.get("preview_gif", "anim/scene_preview.gif")
    if not prev_p.exists():
        errors.append("MISSING scene_preview.gif")
    else:
        with Image.open(prev_p) as pim:
            if getattr(pim, "n_frames", 1) < 2:
                errors.append("scene_preview.gif has < 2 frames")

    return {
        "ok": len(errors) == 0,
        "errors": errors,
        "gif_count": len(gifs),
        "static_count": len(manifest.get("static_images") or []),
        "punched_px": int(manifest.get("punched_moving_px", 0)),
        "alpha_parity_holes": max_holes,
        "gif_stats": gif_stats,
    }


def _recomposite_preview_gif(
    out: Path, rt: dict, base_static_im: Image.Image,
    scene_anims_loaded: list[tuple[dict, Image.Image]],
    occ_anim_loaded: dict[str, tuple[Image.Image, dict]],
    W: int, H: int
) -> float:
    """Re-composites `out/anim/scene_preview.gif` (24f @ 8 FPS) STRICTLY from `static/base_static.png` +
    `animations[]` + `occluders[]` (and `overhangs[]`)!"""
    bg_rgb = _parse_color_rgb(rt.get("backdrop_color"), default=(242, 235, 220) if rt.get("transparent_exterior") else (18, 20, 26))
    backdrop = Image.new("RGBA", (W, H), (*bg_rgb, 255))

    # Load static occluder PNGs & overhangs
    overhangs_by_floor: dict[int, list[tuple[dict, Image.Image]]] = {}
    raw_ov = rt.get("overhangs") if isinstance(rt.get("overhangs"), list) else (
        [{"floor": 1, **rt["mezzanine_f1"]}] if rt.get("mezzanine_f1") else []
    )
    for ov in raw_ov:
        if ov and ov.get("file") and (out / ov["file"]).exists():
            fid = int(ov.get("floor", 1))
            overhangs_by_floor.setdefault(fid, []).append((ov, Image.open(out / ov["file"]).convert("RGBA")))

    occs_by_floor: dict[int, list[tuple[dict, Image.Image | None]]] = {}
    for occ in rt.get("occluders", []):
        fl = occ.get("floor", 0)
        fid = int(fl) if isinstance(fl, (int, float)) else 0
        static_im = None
        if occ["name"] not in occ_anim_loaded:
            sf = occ.get("static_file") or occ.get("file")
            if sf and (out / sf).exists():
                static_im = Image.open(out / sf).convert("RGBA")
        occs_by_floor.setdefault(fid, []).append((occ, static_im))

    for fid in occs_by_floor:
        occs_by_floor[fid].sort(key=lambda pair: float(pair[0].get("sort_depth_avg") or 0.0))

    all_floors = sorted(set(occs_by_floor.keys()) | set(overhangs_by_floor.keys()))
    prev_w, prev_h = (672, 378) if W > 672 else (W, H)
    full_frames = []
    diffs = []
    prev_arr = None

    for fi in range(N_FRAMES):
        fr = Image.alpha_composite(backdrop, base_static_im)
        # 1. Base-layer animations
        for meta, st in scene_anims_loaded:
            if (meta.get("layer") or "base") == "base":
                fidx = fi % meta["frames"]
                fr.alpha_composite(st.crop((fidx * meta["w"], 0, (fidx + 1) * meta["w"], meta["h"])), (meta["x"], meta["y"]))
        # 2. Floors ascending: overhangs then sorted occluders
        for fid in all_floors:
            for ov, ov_im in overhangs_by_floor.get(fid, []):
                fr.alpha_composite(ov_im, (int(ov["x"]), int(ov["y"])))
            for occ, st_im in occs_by_floor.get(fid, []):
                if occ["name"] in occ_anim_loaded:
                    st, ameta = occ_anim_loaded[occ["name"]]
                    fidx = fi % ameta["frames"]
                    tile = st.crop((fidx * ameta["w"], 0, (fidx + 1) * ameta["w"], ameta["h"]))
                    dx = int(occ["x"]) + int(ameta.get("dx", 0))
                    dy = int(occ["y"]) + int(ameta.get("dy", 0))
                    # Safe clip paste if padded sprite slightly touches edge
                    if dx >= 0 and dy >= 0 and dx + tile.width <= W and dy + tile.height <= H:
                        fr.alpha_composite(tile, (dx, dy))
                    else:
                        sx0 = max(0, -dx); sy0 = max(0, -dy)
                        sx1 = min(tile.width, W - dx); sy1 = min(tile.height, H - dy)
                        if sx1 > sx0 and sy1 > sy0:
                            fr.alpha_composite(tile.crop((sx0, sy0, sx1, sy1)), (max(0, dx), max(0, dy)))
                elif st_im is not None:
                    fr.alpha_composite(st_im, (int(occ["x"]), int(occ["y"])))
        # 3. Foreground animations
        for meta, st in scene_anims_loaded:
            if meta.get("layer") == "fg":
                fidx = fi % meta["frames"]
                fr.alpha_composite(st.crop((fidx * meta["w"], 0, (fidx + 1) * meta["w"], meta["h"])), (meta["x"], meta["y"]))

        rgb = fr.convert("RGB")
        arr = np.array(rgb)
        if prev_arr is not None:
            diffs.append(float(np.abs(arr.astype(np.float32) - prev_arr.astype(np.float32)).mean()))
        prev_arr = arr
        if (prev_w, prev_h) != (W, H):
            rgb = rgb.resize((prev_w, prev_h), Image.Resampling.NEAREST)
        full_frames.append(rgb)

    pref = full_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    fq = [f.quantize(palette=pref, dither=Image.Dither.NONE) for f in full_frames]
    fq[0].save(out / "anim" / "scene_preview.gif", save_all=True, append_images=fq[1:], duration=FRAME_MS, loop=0, optimize=True)
    return float(np.mean(diffs)) if diffs else 0.0


def upgrade_scene(scene_dir: Path, verbose: bool = True) -> dict:
    """Upgrades a single 2.5D scene to the Strict Static-vs-GIF Separation Standard."""
    out = scene_dir / "out"
    rt_path = out / "scene_runtime.json"
    if not rt_path.exists():
        raise FileNotFoundError(f"Missing scene_runtime.json: {rt_path}")
    orig_base_path = out / "base_clean.png"
    if not orig_base_path.exists():
        raise FileNotFoundError(f"Missing original out/base_clean.png: {orig_base_path}")

    anim_dir = out / "anim"
    gifs_dir = out / "gifs"
    static_dir = out / "static"
    static_layers_dir = static_dir / "layers"
    for d in (anim_dir, gifs_dir, static_dir, static_layers_dir):
        d.mkdir(parents=True, exist_ok=True)

    rt = json.loads(rt_path.read_text(encoding="utf-8"))
    # ALWAYS read original `out/base_clean.png` (100% idempotent!)
    base_im = Image.open(orig_base_path).convert("RGBA")
    base_arr = np.array(base_im)
    W, H = base_im.size
    pitch = 2 if W >= 1000 else 1

    # Check if V7 spec exists
    v7_spec = None
    v7_spec_path = scene_dir / "v7_spec.json"
    if v7_spec_path.exists():
        try:
            v7_spec = json.loads(v7_spec_path.read_text(encoding="utf-8"))
        except Exception:
            v7_spec = None

    gif_catalog: list[dict] = []
    static_catalog: list[dict] = []
    seen_gif_ids: set[str] = set()

    def _register_gif(item_id: str, label: str, category: str, strip_im: Image.Image,
                      w: int, h: int, rel_strip: str, extra: dict | None = None,
                      alpha_thresh: int = 96, n_frames_src: int = N_FRAMES) -> tuple[str, dict]:
        # Deduplicate ID cleanly if needed
        uid = item_id
        if uid in seen_gif_ids:
            k = 2
            while f"{uid}_{k}" in seen_gif_ids:
                k += 1
            uid = f"{uid}_{k}"
        seen_gif_ids.add(uid)
        gif_rel = f"gifs/{uid}.gif"
        frames = strip_to_frames(strip_im, w, h, n_frames_src)
        ginfo = save_transparent_gif(frames, out / gif_rel, duration_ms=FRAME_MS, alpha_thresh=alpha_thresh)
        entry = {
            "id": uid,
            "label": label,
            "category": category,
            "gif": gif_rel,
            "strip": rel_strip,
            "w": w,
            "h": h,
            "frames": N_FRAMES,
            "fps": FPS,
        }
        if extra:
            entry.update(extra)
        gif_catalog.append(entry)
        return gif_rel, ginfo

    # -------------------------------------------------------------------------
    # STEP 1: Occluders -> Animated GIF+Strip vs Pure Static PNG
    # -------------------------------------------------------------------------
    occ_anim_loaded: dict[str, tuple[Image.Image, dict]] = {}
    for occ in rt.get("occluders", []):
        name = occ["name"]
        label = occ.get("label") or name
        orig_layer_path = out / occ["file"]
        if not orig_layer_path.exists():
            continue
        prop_im = Image.open(orig_layer_path).convert("RGBA")
        anim_class, zh_cat = classify_occluder(occ)

        # Check if occluder already has a pre-existing (non-self-synthesized) anim_sheet
        existing_ash = occ.get("anim_sheet")
        reused_existing = False
        if existing_ash and existing_ash.get("synthesized_by") != SYNTH_TAG:
            ex_file = existing_ash.get("file", "")
            ex_path = out / ex_file
            if ex_file and ex_path.exists():
                ex_strip = Image.open(ex_path).convert("RGBA")
                ew = int(existing_ash["w"])
                eh = int(existing_ash["h"])
                enf = int(existing_ash.get("frames", N_FRAMES))
                if ew <= MAX_STRIP_FRAME_W + 40 and enf >= 2 and ex_strip.width >= ew * enf:
                    ex_frames = strip_to_frames(ex_strip, ew, eh, enf)
                    min_vis, max_d = _check_strip_motion(ex_frames, alpha_thresh=42)
                    if min_vis > 0 and max_d >= 10:
                        # Normalize to 24 frames if needed
                        if enf != N_FRAMES:
                            norm_strip = Image.new("RGBA", (ew * N_FRAMES, eh), (0, 0, 0, 0))
                            for fi, fr in enumerate(ex_frames):
                                norm_strip.paste(fr, (fi * ew, 0))
                            rel_strip = f"anim/{name}_{N_FRAMES}f.png"
                            norm_strip.save(out / rel_strip)
                            ex_strip = norm_strip
                        else:
                            rel_strip = ex_file
                        use_cat = zh_cat if anim_class != "static" else "动态道具"
                        gif_rel, ginfo = _register_gif(
                            name, label, use_cat, ex_strip, ew, eh, rel_strip,
                            extra={"draggable": bool(occ.get("draggable", False)), "kind": occ.get("kind", "")},
                            alpha_thresh=42, n_frames_src=N_FRAMES,
                        )
                        if ginfo["min_vis"] > 0 and ginfo["max_diff"] > 0:
                            new_ash = {
                                "file": rel_strip,
                                "gif": gif_rel,
                                "w": ew,
                                "h": eh,
                                "frames": N_FRAMES,
                                "fps": FPS,
                                "dx": int(existing_ash.get("dx", 0)),
                                "dy": int(existing_ash.get("dy", 0)),
                            }
                            if "anim_type" in existing_ash:
                                new_ash["anim_type"] = existing_ash["anim_type"]
                            occ["anim_sheet"] = new_ash
                            occ["asset_type"] = "animated_gif"
                            occ.pop("static_file", None)
                            occ_anim_loaded[name] = (ex_strip, new_ash)
                            reused_existing = True
                        else:
                            # Palette quantization collapsed motion -> pop & fall through to crisp synthesizer!
                            gif_catalog.pop()
                            seen_gif_ids.discard(name)

        if reused_existing:
            continue

        if anim_class != "static":
            st, meta = synthesize_occluder_anim(prop_im, anim_class, pitch=pitch, occ=occ)
            rel_strip = f"anim/{name}_{N_FRAMES}f.png"
            st.save(out / rel_strip)
            ath = 28 if anim_class in ("steam", "lamp", "fire", "fountain", "mushroom") else 64
            gif_rel, ginfo = _register_gif(
                name, label, zh_cat, st, meta["w"], meta["h"], rel_strip,
                extra={"draggable": bool(occ.get("draggable", False)), "kind": occ.get("kind", "")},
                alpha_thresh=ath,
            )
            # Final motion guarantee fallback if quantization somehow flattened subtle pixels
            if ginfo["max_diff"] == 0:
                st, meta = animate_lamp_prop_24f(prop_im, pitch=pitch)
                st.save(out / rel_strip)
                gif_catalog.pop(); seen_gif_ids.discard(name)
                gif_rel, ginfo = _register_gif(
                    name, label, zh_cat, st, meta["w"], meta["h"], rel_strip,
                    extra={"draggable": bool(occ.get("draggable", False)), "kind": occ.get("kind", "")},
                    alpha_thresh=20,
                )
            occ["anim_sheet"] = {
                "file": rel_strip,
                "gif": gif_rel,
                **meta,
                "synthesized_by": SYNTH_TAG,
            }
            occ["asset_type"] = "animated_gif"
            occ.pop("static_file", None)
            occ_anim_loaded[name] = (st, occ["anim_sheet"])
        else:
            st_rel = f"static/layers/{name}.png"
            shutil.copy2(orig_layer_path, out / st_rel)
            occ["static_file"] = st_rel
            occ["asset_type"] = "static_png"
            occ.pop("anim_sheet", None)
            static_catalog.append({
                "id": name, "label": label, "category": "纯静态道具/结构",
                "file": st_rel, "w": int(occ.get("w", prop_im.width)), "h": int(occ.get("h", prop_im.height)),
            })

    # -------------------------------------------------------------------------
    # STEP 2: Base-Layer & Foreground Scene Animations (Complete Opaque + Punch-Out!)
    # -------------------------------------------------------------------------
    base_cut_union = np.zeros((H, W), dtype=bool)
    scene_anims: list[dict] = []
    scene_anims_loaded: list[tuple[dict, Image.Image]] = []
    has_water_anim = False
    has_grass_anim = False
    has_fg_anim = False

    def _commit_anim(strip: Image.Image, meta: dict, cut_mask: np.ndarray | None = None,
                     alpha_thresh: int = 96, rel_override: str | None = None):
        rel = rel_override or f"anim/{meta['id']}_{N_FRAMES}f.png"
        if rel_override is None or not (out / rel).exists():
            strip.save(out / rel)
        gif_rel, ginfo = _register_gif(
            meta["id"], meta.get("label", meta["id"]), meta.get("category", "场景动画"),
            strip, meta["w"], meta["h"], rel,
            extra={"layer": meta.get("layer", "base"), "x": meta["x"], "y": meta["y"]},
            alpha_thresh=alpha_thresh, n_frames_src=meta.get("frames", N_FRAMES),
        )
        if ginfo["min_vis"] == 0 or ginfo["max_diff"] == 0:
            # Do not commit broken empty/static animation
            gif_catalog.pop()
            seen_gif_ids.discard(meta["id"])
            return False
        meta["file"] = rel
        meta["gif"] = gif_rel
        meta["frames"] = N_FRAMES
        meta["fps"] = FPS
        if cut_mask is not None:
            y0, x0, h, w = meta["y"], meta["x"], meta["h"], meta["w"]
            base_cut_union[y0:y0 + h, x0:x0 + w] |= cut_mask[:h, :w]
        scene_anims.append(meta)
        scene_anims_loaded.append((meta, strip))
        return True

    # Case 2A: V7 Outdoor spec (`v7_08` .. `v7_15`)
    if v7_spec and v7_spec.get("v7_outdoor_anim"):
        acfg = v7_spec["v7_outdoor_anim"]
        for rc in acfg.get("flow_rivers", []):
            x0, y0, w, h, _, is_w, pm = _water_mask_from_poly(base_arr, rc["poly"], rc.get("hue_filter", "aqua"), pitch=pitch)
            if int(is_w.sum()) < 16:
                continue
            # Chunk if > MAX_STRIP_FRAME_W
            if w > MAX_STRIP_FRAME_W:
                is_wg = is_w[0::pitch, 0::pitch]
                is_ws = np.repeat(np.repeat(is_wg, pitch, axis=0), pitch, axis=1)[:h, :w]
                n_c = int(math.ceil(w / float(MAX_STRIP_FRAME_W)))
                cw_nom = _snap_up(int(math.ceil(w / float(n_c))), pitch)
                for ci in range(n_c):
                    cx0, cx1 = ci * cw_nom, min(w, (ci + 1) * cw_nom)
                    cw = _snap_down(cx1 - cx0, pitch)
                    if cw < pitch or not is_ws[:, cx0:cx0 + cw].any():
                        continue
                    cid = f"{rc['id']}_p{ci}"
                    st, meta, cm = build_complete_flowing_water_strip(
                        base_arr, x0 + cx0, y0, cw, h, is_ws[:, cx0:cx0 + cw],
                        flow_vec=rc.get("flow_vec", [-0.894, 0.447]),
                        cycle=float(rc.get("cycle", 24.0)),
                        boost=tuple(rc.get("boost_rgb", [36, 48, 52])),
                        dark_trough=tuple(rc.get("trough_rgb", [14, 10, 4])),
                        pitch=pitch, item_id=cid, label=rc.get("label", cid),
                        pm_full=pm[:, cx0:cx0 + cw],
                    )
                    if _commit_anim(st, meta, cm, alpha_thresh=96):
                        has_water_anim = True
            else:
                st, meta, cm = build_complete_flowing_water_strip(
                    base_arr, x0, y0, w, h, is_w,
                    flow_vec=rc.get("flow_vec", [-0.894, 0.447]),
                    cycle=float(rc.get("cycle", 24.0)),
                    boost=tuple(rc.get("boost_rgb", [36, 48, 52])),
                    dark_trough=tuple(rc.get("trough_rgb", [14, 10, 4])),
                    pitch=pitch, item_id=rc["id"], label=rc.get("label", rc["id"]),
                    pm_full=pm,
                )
                if _commit_anim(st, meta, cm, alpha_thresh=96):
                    has_water_anim = True

        for wf in acfg.get("waterfalls", []):
            st, meta, cm = build_complete_waterfall_strip(base_arr, wf, pitch=pitch)
            if _commit_anim(st, meta, cm, alpha_thresh=64):
                has_water_anim = True

        for gz in acfg.get("grass_zones", []):
            res = build_complete_grass_from_poly(base_arr, gz, base_cut_union, pitch=pitch)
            if res is None:
                continue
            st, meta, cm = res
            if meta["w"] > MAX_STRIP_FRAME_W:
                # Split wide grass strips cleanly <= MAX_STRIP_FRAME_W
                n_c = int(math.ceil(meta["w"] / float(MAX_STRIP_FRAME_W)))
                cw_nom = _snap_up(int(math.ceil(meta["w"] / float(n_c))), pitch)
                for ci in range(n_c):
                    cx0 = ci * cw_nom
                    cw = _snap_down(min(meta["w"], cx0 + cw_nom) - cx0, pitch)
                    if cw < pitch or not cm[:, cx0:cx0 + cw].any():
                        continue
                    cid = f"{meta['id']}_p{ci}"
                    sub_st = Image.new("RGBA", (cw * N_FRAMES, meta["h"]), (0, 0, 0, 0))
                    for fi in range(N_FRAMES):
                        sub_st.paste(st.crop((fi * meta["w"] + cx0, 0, fi * meta["w"] + cx0 + cw, meta["h"])), (fi * cw, 0))
                    sub_meta = {**meta, "id": cid, "x": meta["x"] + cx0, "w": cw}
                    if _commit_anim(sub_st, sub_meta, cm[:, cx0:cx0 + cw], alpha_thresh=96):
                        has_grass_anim = True
            else:
                if _commit_anim(st, meta, cm, alpha_thresh=96):
                    has_grass_anim = True

        for fc in acfg.get("fg_regions", []):
            for st, meta in build_fg_region_strip_upgraded(fc, pitch=pitch):
                if _commit_anim(st, meta, None, alpha_thresh=10):
                    has_fg_anim = True

    # Case 2B: V7 Interior/Cutaway spec (`v7_02` .. `v7_07`)
    elif v7_spec and v7_spec.get("v7_anim"):
        acfg = v7_spec["v7_anim"]
        for wc in acfg.get("water_zones", []):
            for st, meta, cm in build_complete_water_zone_strip(base_arr, wc, pitch=pitch):
                if _commit_anim(st, meta, cm, alpha_thresh=96):
                    has_water_anim = True
        for fc in acfg.get("fg_regions", []):
            for st, meta in build_fg_region_strip_upgraded(fc, pitch=pitch):
                if _commit_anim(st, meta, None, alpha_thresh=10):
                    has_fg_anim = True

    # Case 2C: V6 / V7_01 / V1-V5 scenes without v7_anim/v7_outdoor_anim
    else:
        # Preserve original non-auto animations (e.g. V6 `water_loop`, v7_01 `fg_*`).
        # For idempotency on V6 chunked water_loop, always read original `anim/water_loop_24f.png` if present!
        orig_anims = [a for a in (rt.get("animations") or []) if not a.get("auto_generated")]
        # Collapse any previously chunked water_loop_p* back to original `anim/water_loop_24f.png` if it exists
        if any(a.get("id", "").startswith("water_loop_p") for a in orig_anims) and (out / "anim" / "water_loop_24f.png").exists():
            # Reconstruct single water_loop entry from existing chunks' union bbox or saved source metadata
            wl_chunks = [a for a in orig_anims if a.get("id", "").startswith("water_loop_p")]
            orig_anims = [a for a in orig_anims if not a.get("id", "").startswith("water_loop_p")]
            wl_im = Image.open(out / "anim" / "water_loop_24f.png")
            wl_w = wl_im.width // N_FRAMES
            wl_h = wl_im.height
            wl_x = min(a["x"] for a in wl_chunks)
            wl_y = min(a["y"] for a in wl_chunks)
            orig_anims.insert(0, {
                "id": "water_loop", "layer": "base", "file": "anim/water_loop_24f.png",
                "x": wl_x, "y": wl_y, "w": wl_w, "h": wl_h, "frames": N_FRAMES, "fps": FPS,
            })

        for a in orig_anims:
            fp = out / a["file"]
            if not fp.exists():
                continue
            st = Image.open(fp).convert("RGBA")
            w, h, nf = int(a["w"]), int(a["h"]), int(a.get("frames", N_FRAMES))
            ax, ay = int(a["x"]), int(a["y"])
            layer = a.get("layer", "base")
            frames = strip_to_frames(st, w, h, nf)

            if layer == "base":
                # Verify whether strip already contains COMPLETE opaque subject pixels (like V6 water_loop!)
                arrs = [np.array(fr) for fr in frames]
                inter_op = arrs[0][:, :, 3] > 200
                for ak in arrs[1:]:
                    inter_op &= (ak[:, :, 3] > 200)
                if int(inter_op.sum()) >= 32:
                    # Complete opaque base strip! Chunk cleanly if w > MAX_STRIP_FRAME_W
                    if w > MAX_STRIP_FRAME_W:
                        n_c = int(math.ceil(w / float(MAX_STRIP_FRAME_W)))
                        cw_nom = _snap_up(int(math.ceil(w / float(n_c))), pitch)
                        for ci in range(n_c):
                            cx0 = ci * cw_nom
                            cw = _snap_down(min(w, cx0 + cw_nom) - cx0, pitch)
                            if cw < pitch or not inter_op[:, cx0:cx0 + cw].any():
                                continue
                            cid = f"{a['id']}_p{ci}"
                            sub_st = Image.new("RGBA", (cw * N_FRAMES, h), (0, 0, 0, 0))
                            for fi, fr in enumerate(frames):
                                sub_st.paste(fr.crop((cx0, 0, cx0 + cw, h)), (fi * cw, 0))
                            sub_meta = {
                                "id": cid, "label": a.get("label", f"动态水面 #{ci + 1}"),
                                "category": a.get("category", "水流/水面"), "layer": "base",
                                "x": ax + cx0, "y": ay, "w": cw, "h": h, "frames": N_FRAMES, "fps": FPS,
                            }
                            if _commit_anim(sub_st, sub_meta, inter_op[:, cx0:cx0 + cw], alpha_thresh=96):
                                has_water_anim = True
                    else:
                        norm_st = st
                        if nf != N_FRAMES:
                            norm_st = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))
                            for fi, fr in enumerate(frames):
                                norm_st.paste(fr, (fi * w, 0))
                        meta = {
                            "id": a["id"], "label": a.get("label", "动态水面"),
                            "category": a.get("category", "水流/水面"), "layer": "base",
                            "x": ax, "y": ay, "w": w, "h": h, "frames": N_FRAMES, "fps": FPS,
                        }
                        if _commit_anim(norm_st, meta, inter_op, alpha_thresh=96, rel_override=a["file"] if nf == N_FRAMES else None):
                            has_water_anim = True
            else:
                # Foreground overlay strip (`v7_01` fg_left_sunbeams, etc.)
                norm_st = st
                if nf != N_FRAMES:
                    norm_st = Image.new("RGBA", (w * N_FRAMES, h), (0, 0, 0, 0))
                    for fi, fr in enumerate(frames):
                        norm_st.paste(fr, (fi * w, 0))
                meta = {
                    "id": a["id"], "label": a.get("label", a["id"]),
                    "category": a.get("category", "光晕/火焰/粒子"), "layer": "fg",
                    "x": ax, "y": ay, "w": w, "h": h, "frames": N_FRAMES, "fps": FPS,
                }
                if _commit_anim(norm_st, meta, None, alpha_thresh=10, rel_override=a["file"] if nf == N_FRAMES else None):
                    has_fg_anim = True

    # Case 2D: Universal Auto-Detection for missing base water / lava / outdoor grass + fg lights & ambient!
    auto_base = auto_detect_base_animations(
        base_arr, rt, base_cut_union,
        has_existing_water=has_water_anim, has_existing_grass=has_grass_anim, pitch=pitch,
    )
    for st, meta, cm in auto_base:
        _commit_anim(st, meta, cm, alpha_thresh=96)

    auto_fg = auto_build_fg_lights_and_ambient(rt, W, H, pitch=pitch, has_existing_fg=has_fg_anim)
    for st, meta in auto_fg:
        _commit_anim(st, meta, None, alpha_thresh=10)

    # -------------------------------------------------------------------------
    # STEP 3: Pure Static `base_static.png` (Punch Moving Pixels + Clean Chroma Spill)
    # -------------------------------------------------------------------------
    base_static_arr = base_arr.copy()
    base_static_arr[base_cut_union, 3] = 0

    # Clean ONLY pure chroma-key magenta spill (#ff00ff edge artifacts adjacent to transparency)
    rr_s = base_static_arr[:, :, 0].astype(np.int32)
    gg_s = base_static_arr[:, :, 1].astype(np.int32)
    bb_s = base_static_arr[:, :, 2].astype(np.int32)
    op_s = base_static_arr[:, :, 3] > 20
    near_trans = _dilate_mask(~op_s, 1)
    stray_mag = op_s & near_trans & (rr_s > 210) & (bb_s > 210) & (gg_s < 45)
    base_static_arr[stray_mag, 3] = 0

    base_static_im = Image.fromarray(base_static_arr, "RGBA")
    base_static_im.save(static_dir / "base_static.png")

    # Register static overhangs (if any) & base_static at top of static_catalog
    raw_ov = rt.get("overhangs") if isinstance(rt.get("overhangs"), list) else (
        [{"floor": 1, **rt["mezzanine_f1"]}] if rt.get("mezzanine_f1") else []
    )
    for ov in raw_ov:
        if ov and ov.get("file") and (out / ov["file"]).exists():
            ov_stem = Path(ov["file"]).stem
            ov_st_rel = f"static/layers/{ov_stem}.png"
            shutil.copy2(out / ov["file"], out / ov_st_rel)
            static_catalog.insert(0, {
                "id": ov_stem, "label": f"纯静态 {int(ov.get('floor', 1)) + 1}F 夹层结构",
                "category": "纯静态建筑夹层", "file": ov_st_rel,
                "w": int(ov.get("w", 0)), "h": int(ov.get("h", 0)),
            })

    static_catalog.insert(0, {
        "id": "base_static",
        "label": "纯静态地形建筑底图（已剔除全部动态水面/熔岩/草坪）",
        "category": "纯静态地形建筑",
        "file": "static/base_static.png",
        "w": W,
        "h": H,
    })

    # -------------------------------------------------------------------------
    # STEP 4: Update `out/scene_runtime.json` & Re-Composite `scene_preview.gif`
    # -------------------------------------------------------------------------
    rt["base_clean"] = "static/base_static.png"
    rt["animated"] = True
    rt["animations"] = scene_anims
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["assets_manifest"] = {
        "strict_static_vs_gif": True,
        "animated_gif_count": len(gif_catalog),
        "static_image_count": len(static_catalog),
        "punched_moving_px": int(base_cut_union.sum()),
        "animated_gifs": gif_catalog,
        "static_images": static_catalog,
    }
    rt_path.write_text(json.dumps(rt, indent=2, ensure_ascii=False), encoding="utf-8")

    # Purge any stale orphan .gif files inside out/gifs/ that are not in the current manifest
    expected_gifs = {Path(g["gif"]).name for g in gif_catalog}
    for old_gif in gifs_dir.glob("*.gif"):
        if old_gif.name not in expected_gifs:
            old_gif.unlink(missing_ok=True)

    mean_diff = _recomposite_preview_gif(out, rt, base_static_im, scene_anims_loaded, occ_anim_loaded, W, H)

    # -------------------------------------------------------------------------
    # STEP 5: Built-In Self-Audit
    # -------------------------------------------------------------------------
    audit = audit_scene(scene_dir, rt, base_arr, stray_mag)
    audit["scene_id"] = rt.get("id", scene_dir.name)
    audit["grid"] = [W, H]
    audit["preview_mean_diff"] = round(mean_diff, 3)

    if verbose:
        status = "PASS" if audit["ok"] else "FAIL"
        print(
            f"[{status}] {audit['scene_id']:40s} | {W}x{H} | "
            f"GIFs={audit['gif_count']:2d} | Static={audit['static_count']:2d} | "
            f"punched_px={audit['punched_px']:7d} | holes={audit['alpha_parity_holes']} | "
            f"prevDiff={mean_diff:.3f}"
        )
        for err in audit["errors"]:
            print(f"   !! AUDIT ERROR: {err}")

    return audit


def _resolve_scene_path(spec: str, default_root: Path) -> Path:
    p = Path(spec)
    if p.exists() and (p / "out" / "scene_runtime.json").exists():
        return p
    cand = default_root / spec
    if cand.exists() and (cand / "out" / "scene_runtime.json").exists():
        return cand
    raise FileNotFoundError(f"Scene not found: {spec} (checked {p} and {cand})")


def _worker_run(scene_path_str: str) -> dict:
    try:
        return upgrade_scene(Path(scene_path_str), verbose=True)
    except Exception as e:
        return {
            "scene_id": Path(scene_path_str).name,
            "ok": False,
            "errors": [f"EXCEPTION: {e}\n{traceback.format_exc()}"],
            "gif_count": 0,
            "static_count": 0,
            "punched_px": 0,
            "alpha_parity_holes": -1,
        }


def main():
    default_root = Path.cwd() / "pixel-scenes"
    parser = argparse.ArgumentParser(description="Upgrade 2.5D pixel scenes to Strict Static-vs-GIF Separation.")
    parser.add_argument("--scene", type=str, help="Single scene path or ID")
    parser.add_argument("--scenes", type=str, help="Comma-separated list of scene paths or IDs")
    parser.add_argument("--all", action="store_true", help="Upgrade all scenes inside --root")
    parser.add_argument("--root", type=str, default=str(default_root), help="Root pixel-scenes directory")
    parser.add_argument("--workers", type=int, default=1, help="Parallel worker processes (for --scenes / --all)")
    args = parser.parse_args()

    root = Path(args.root)
    targets: list[Path] = []
    if args.scene:
        targets.append(_resolve_scene_path(args.scene, root))
    if args.scenes:
        for tok in args.scenes.split(","):
            tok = tok.strip()
            if tok:
                targets.append(_resolve_scene_path(tok, root))
    if args.all:
        targets = sorted([d for d in root.iterdir() if d.is_dir() and (d / "out" / "scene_runtime.json").exists()])

    if not targets:
        parser.error("Provide --scene <id|path>, --scenes <id1,id2,...>, or --all")

    results: list[dict] = []
    if args.workers > 1 and len(targets) > 1:
        with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as ex:
            futs = [ex.submit(_worker_run, str(t)) for t in targets]
            for f in concurrent.futures.as_completed(futs):
                results.append(f.result())
    else:
        for t in targets:
            results.append(_worker_run(str(t)))

    n_ok = sum(1 for r in results if r["ok"])
    n_fail = len(results) - n_ok
    tot_gifs = sum(r.get("gif_count", 0) for r in results)
    tot_static = sum(r.get("static_count", 0) for r in results)
    tot_punched = sum(r.get("punched_px", 0) for r in results)
    print(
        f"\nSUMMARY: {n_ok}/{len(results)} PASS ({n_fail} FAIL) | "
        f"total_GIFs={tot_gifs} | total_Static={tot_static} | total_punched_px={tot_punched}"
    )
    if n_fail > 0:
        for r in results:
            if not r["ok"]:
                print(f"FAILED {r['scene_id']}: {r['errors']}")
        sys.exit(1)


if __name__ == "__main__":
    main()
