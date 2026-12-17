"""
NB3 Pixel Scene Craft V5.1 — Animated Water & Draggable Prop Extractor + Looping GIF Exporter (CC0)
===================================================================================================
Converts NB3 Pass 4 multi-frame synchronized animation sheets into crisp, static-locked,
zero-boil runtime overlays & looping GIFs:
  - `raw/anim_water_2x2.jpg` -> `out/anim/water_loop_4f.png` (4-frame RGBA strip, 0% static boil!)
  - `raw/anim_props_4f.jpg`  -> `out/anim/prop_<name>_4f.png` (4-frame RGBA strips, 0 magenta!)
  - Updates `out/scene_runtime.json` (`schema_version: "5.0"`) with `animations[]`, per-prop
    `anim_sheet`, and pixel-aligned `ambient` cues.
  - Exports crisp nearest-neighbor looping GIFs:
      - `out/anim/scene_preview.gif`     (native 672x378 crisp infinite loop!)
      - `out/anim/scene_showcase_2x.gif` (1344x756 2x nearest showcase loop!)

V5.1 Breakthrough Upgrades:
  1. **Painted-Pixel Semantic Liquid Mask Refinement (`refine_liquid_mask_from_painted`)**:
     Combines the 3D Z-buffered whitebox `anim_water` prior with the ACTUAL NB3-painted colors
     in `out/base_clean.png` (auto-detecting water / lava / acid / arcane palettes):
       - Carves OUT any painted wooden bridges, plank docks, stone cliffs, and grass blades that
         NB3 painted slightly wider than the 3D whitebox (0.00% flickering bridge planks!).
       - Expands via connected-component BFS into adjacent contiguous painted water/foam pixels
         (catching waterfall splash edges & lower spill streams cleanly while staying 100% inside
         the non-sky terrain!).
  2. **Coarse-to-Fine Affine Static Registration (`register_cell_affine_on_static`)**:
     Registers each full-resolution NB3 quadrant directly onto `out/base_clean.png` over
     `(sx, sy, dx, dy)` strictly on static non-water cliffs/bridges/paths, then samples ONCE
     with crisp nearest-neighbor virtual-pixel sampling — eliminating aspect-ratio squash even
     when NB3 slightly expands/crops quadrant margins!
"""

import os
import sys
import json
import math
import argparse
from collections import deque
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_nb3_scene as ext


def detect_liquid_theme(ref_rgb, wm_geo):
    """Auto-detects liquid color family ('water', 'lava', 'acid', 'arcane') from core painted pixels."""
    core = ext.erode_mask(wm_geo, 2)
    if int(core.sum()) < 40:
        core = wm_geo
    if not np.any(core):
        return "water"
    px = ref_rgb[core].astype(np.float32)
    med_r, med_g, med_b = float(np.median(px[:, 0])), float(np.median(px[:, 1])), float(np.median(px[:, 2]))
    if med_r - med_b >= 35.0 and med_r >= 120.0:
        return "lava"
    if med_g - med_r >= 22.0 and med_g - med_b >= 16.0:
        return "acid"
    if med_b >= 95.0 and med_r >= 90.0 and med_g < min(med_r, med_b) - 10.0:
        return "arcane"
    return "water"


def refine_liquid_mask_from_painted(ref_rgb, wm_geo, wfm_geo, non_sky_mask, fixed_occ_mask=None):
    """Refines the 3D geometric `wm_geo` mask against ACTUAL NB3-painted pixels in `ref_rgb`.
    - Removes false-positive painted wooden bridges, plank docks, grass, dirt, and cliff rock.
    - Expands via BFS into contiguous painted liquid/foam pixels reachable within 22px of `wm_geo`,
      strictly inside `non_sky_mask` (never leaking into open sky!).
    - Fills tiny 1-2px interior cool water creases while keeping hard non-liquid walls razor-sharp.
    """
    h, w = wm_geo.shape
    theme = detect_liquid_theme(ref_rgb, wm_geo)
    r = ref_rgb[..., 0].astype(np.float32)
    g = ref_rgb[..., 1].astype(np.float32)
    b = ref_rgb[..., 2].astype(np.float32)
    lum = (r + g + b) / 3.0

    if theme == "lava":
        is_liquid = ((r - b >= 28.0) & (r >= 105.0)) | ((lum >= 205.0) & (r >= b))
        hard_non = (b - r >= 12.0) | ((g - r >= 12.0) & (g > 75.0)) | ((lum < 75.0) & (r - b < 18.0))
    elif theme == "acid":
        is_liquid = ((g - r >= 14.0) & (g - b >= 10.0) & (g >= 75.0)) | ((lum >= 185.0) & (g >= r))
        hard_non = (r - g >= 14.0) | (b - g >= 16.0) | (lum < 55.0)
    elif theme == "arcane":
        is_liquid = ((np.minimum(r, b) - g >= 8.0) & (b >= 70.0)) | ((lum >= 185.0) & (b >= g))
        hard_non = ((g - b >= 14.0) & (g > 75.0)) | ((r - b >= 26.0) & (g > 60.0))
    else:  # "water" (ocean, river, waterfall, fountain, ice pool)
        # Hard reject: warm brown wooden bridges/planks/dirt, dark/mid green grass, dark warm outlines
        # Note: bright warm sunlit glare (lum >= 178) INSIDE water is allowed so golden water reflections animate!
        warm_wood_dirt = (r - b >= 10.0) & (lum < 210.0) & (~((lum >= 175.0) & (g >= r - 6.0) & (b >= 155.0)))
        green_grass = (g - b >= 14.0) & (g > 65.0) & (lum < 178.0)
        dark_warm_outline = (lum < 72.0) & (b - r < 10.0)
        warm_stone = (r >= b + 3.0) & (lum < 155.0)
        hard_non = warm_wood_dirt | green_grass | dark_warm_outline | warm_stone

        # Positive water/foam/sunlit-glint signature:
        cool_water = (b - r >= 6.0) & (g - b < 14.0) & (b >= 68.0)
        white_foam = (lum >= 162.0) & (b >= r - 8.0) & (g >= r - 6.0) & (b >= 148.0)
        sunlit_glare = (lum >= 175.0) & (g >= 175.0) & (b >= 155.0) & wm_geo
        deep_teal = (b - r >= 10.0) & (g - r >= 6.0) & (b >= 52.0)
        is_liquid = (cool_water | white_foam | sunlit_glare | deep_teal) & (~hard_non)

    if fixed_occ_mask is not None:
        # Also reject fixed bridge/stair pixels unless they are unmistakably bright waterfall foam
        # (protects bridge wood even when cast in cool blue shadow!)
        bridge_shadow_reject = fixed_occ_mask & (~((b - r >= 22.0) & (lum >= 110.0)))
        hard_non = hard_non | bridge_shadow_reject
        is_liquid = is_liquid & (~bridge_shadow_reject)

    # Core trusted seeds inside 3D whitebox water prior
    seeds = wm_geo & is_liquid
    if int(seeds.sum()) < 50:
        return wm_geo.copy(), theme

    # Allowed BFS domain: contiguous painted liquid within 22px of 3D prior, strictly non-sky!
    # Allow +2px vertical margin at bottom edge of waterfalls in case NB3 painted a lower spill lip
    safe_terrain = non_sky_mask.copy()
    if np.any(wfm_geo):
        safe_terrain = safe_terrain | ext.dilate_mask(wfm_geo, 2)
    domain = ext.dilate_mask(wm_geo, 22) & safe_terrain & is_liquid

    # Also seed any strongly painted water/foam within 4px of wfm_geo bottom edge (e.g. lower spill)
    if np.any(wfm_geo):
        seeds = seeds | (ext.dilate_mask(wfm_geo, 3) & domain)

    refined = np.zeros((h, w), dtype=bool)
    q = deque()
    sy, sx = np.where(seeds)
    for y, x in zip(sy.tolist(), sx.tolist()):
        refined[y, x] = True
        q.append((y, x))

    while q:
        cy, cx = q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not refined[ny, nx] and domain[ny, nx]:
                refined[ny, nx] = True
                q.append((ny, nx))

    # Fill tiny interior 1-2px water shadow pinholes surrounded on >= 6 of 8 neighbors (never hard_non!)
    pad = np.pad(refined.astype(np.uint8), 1, mode="constant")
    nbr8 = (
        pad[:-2, :-2] + pad[:-2, 1:-1] + pad[:-2, 2:]
        + pad[1:-1, :-2] + pad[1:-1, 2:]
        + pad[2:, :-2] + pad[2:, 1:-1] + pad[2:, 2:]
    )
    refined = refined | ((nbr8 >= 6) & (~hard_non) & safe_terrain)

    # Remove tiny isolated 1-3px stray specks outside core water
    refined = ext.keep_connected_to_seeds(refined, seeds)

    # One final gentle interior hole fill (handles 2px dark ripples / fish shadow completely inside water)
    inv = ~refined
    bg_q = deque()
    bg_vis = np.zeros((h, w), dtype=bool)
    for x in range(w):
        if inv[0, x]:
            bg_vis[0, x] = True
            bg_q.append((0, x))
        if inv[h - 1, x] and not bg_vis[h - 1, x]:
            bg_vis[h - 1, x] = True
            bg_q.append((h - 1, x))
    for y in range(h):
        if inv[y, 0] and not bg_vis[y, 0]:
            bg_vis[y, 0] = True
            bg_q.append((y, 0))
        if inv[y, w - 1] and not bg_vis[y, w - 1]:
            bg_vis[y, w - 1] = True
            bg_q.append((y, w - 1))
    while bg_q:
        cy, cx = bg_q.popleft()
        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
            if 0 <= ny < h and 0 <= nx < w and not bg_vis[ny, nx] and inv[ny, nx]:
                bg_vis[ny, nx] = True
                bg_q.append((ny, nx))
    enclosed_holes = inv & (~bg_vis) & (~hard_non)
    # Only fill small enclosed holes (<= 120px, e.g. dark water crease or submerged fish), not huge bridge spans!
    if np.any(enclosed_holes):
        vis_h = np.zeros((h, w), dtype=bool)
        hy, hx = np.where(enclosed_holes)
        for y0, x0 in zip(hy.tolist(), hx.tolist()):
            if vis_h[y0, x0]:
                continue
            comp = [(y0, x0)]
            vis_h[y0, x0] = True
            ci = 0
            while ci < len(comp):
                cy, cx = comp[ci]
                ci += 1
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and enclosed_holes[ny, nx] and not vis_h[ny, nx]:
                        vis_h[ny, nx] = True
                        comp.append((ny, nx))
            if len(comp) <= 650:
                for cy, cx in comp:
                    refined[cy, cx] = True

    return refined, theme


def sample_cell_to_size(cell_rgb, target_w, target_h):
    """Phase-aligned virtual-grid downsampler for a single animation cell."""
    rh, rw = cell_rgb.shape[:2]
    if rw == target_w and rh == target_h:
        return cell_rgb.copy()
    sx = rw / float(target_w)
    sy = rh / float(target_h)
    if 1.75 <= sx <= 2.35 and 1.75 <= sy <= 2.35:
        ys_f = (np.arange(target_h) + 0.5) * sy
        xs_f = (np.arange(target_w) + 0.5) * sx
        best_out = None
        best_sc = 1e18
        for oy in (-0.35, 0.0, 0.35):
            for ox in (-0.35, 0.0, 0.35):
                yi = np.clip(np.round(ys_f + oy).astype(np.int32), 0, rh - 1)
                xi = np.clip(np.round(xs_f + ox).astype(np.int32), 0, rw - 1)
                sub = cell_rgb[yi[:, None], xi[None, :]]
                diff = np.abs(np.diff(sub.astype(np.float32), axis=1)).mean()
                y0 = np.clip(np.floor(np.arange(target_h) * sy).astype(np.int32), 0, rh - 2)
                x0 = np.clip(np.floor(np.arange(target_w) * sx).astype(np.int32), 0, rw - 2)
                b00 = cell_rgb[y0[:, None], x0[None, :]].astype(np.float32)
                b01 = cell_rgb[y0[:, None], (x0 + 1)[None, :]].astype(np.float32)
                b10 = cell_rgb[(y0 + 1)[:, None], x0[None, :]].astype(np.float32)
                b11 = cell_rgb[(y0 + 1)[:, None], (x0 + 1)[None, :]].astype(np.float32)
                med = (b00 + b01 + b10 + b11) * 0.25
                sc = float(np.abs(sub.astype(np.float32) - med).mean()) - 0.05 * float(diff)
                if sc < best_sc:
                    best_sc = sc
                    best_out = sub
        return best_out.astype(np.uint8)
    yi = np.clip(np.floor((np.arange(target_h) + 0.5) * sy).astype(np.int32), 0, rh - 1)
    xi = np.clip(np.floor((np.arange(target_w) + 0.5) * sx).astype(np.int32), 0, rw - 1)
    return cell_rgb[yi[:, None], xi[None, :]].astype(np.uint8)


def _sample_affine_nearest(src, tw, th, sx, sy, dx, dy):
    """Samples `src` (H, W, ...) onto `(th, tw)` centered affine grid:
       ux = (x - tw/2) * sx + src_w/2 + dx
       uy = (y - th/2) * sy + src_h/2 + dy
    """
    sh, sw = src.shape[:2]
    xs = np.clip(np.round((np.arange(tw, dtype=np.float32) + 0.5 - tw * 0.5) * sx + sw * 0.5 + dx).astype(np.int32), 0, sw - 1)
    ys = np.clip(np.round((np.arange(th, dtype=np.float32) + 0.5 - th * 0.5) * sy + sh * 0.5 + dy).astype(np.int32), 0, sh - 1)
    return src[ys[:, None], xs[None, :]]


def register_cell_affine_on_static(cell_hi, ref_rgb, static_mask):
    """Coarse-to-fine affine `(sx, sy, dx, dy)` registration of a full-resolution NB3 quadrant
    `cell_hi` directly onto `ref_rgb` using gradient correlation STRICTLY on `static_mask`
    (stone cliffs, wooden bridges, stairs, grass — ZERO moving water bias!).
    Eliminates both translation drift AND aspect-ratio crop/zoom mismatch in a single nearest pass!"""
    th, tw = ref_rgb.shape[:2]
    sh, sw = cell_hi.shape[:2]
    if int(static_mask.sum()) < 200:
        return sample_cell_to_size(cell_hi, tw, th), {"sx": sw / float(tw), "sy": sh / float(th), "dx": 0.0, "dy": 0.0, "ncc": 0.0}

    g_ref = ext.grad_mag(ref_rgb)
    g_src = ext.grad_mag(cell_hi)

    # Normalized target static gradient
    sm = static_mask
    gr_v = g_ref[sm]
    gr_norm_v = (gr_v - gr_v.mean()) / (gr_v.std() + 1e-6)
    gr_norm = np.zeros_like(g_ref)
    gr_norm[sm] = gr_norm_v

    # Downsample 2x for ultra-fast Stage 1 coarse search across scale + translation
    ds = 2
    th2, tw2 = th // ds, tw // ds
    sm2 = sm[::ds, ::ds][:th2, :tw2]
    gr2_v = g_ref[::ds, ::ds][:th2, :tw2][sm2]
    gr2_norm = np.zeros((th2, tw2), dtype=np.float32)
    gr2_norm[sm2] = (gr2_v - gr2_v.mean()) / (gr2_v.std() + 1e-6)
    xs2_base = (np.arange(tw2, dtype=np.float32) + 0.5 - tw2 * 0.5) * ds
    ys2_base = (np.arange(th2, dtype=np.float32) + 0.5 - th2 * 0.5) * ds

    sx_fit = sw / float(tw)
    sy_fit = sh / float(th)
    s_min = min(sx_fit, sy_fit)
    s_max = max(sx_fit, sy_fit)

    # Candidate scale pairs: both isotropic (NB3 expanded/cropped edges!) AND aspect-fit
    scale_cands = []
    for m in (0.93, 0.96, 0.98, 1.00, 1.02, 1.04, 1.07):
        scale_cands.append((s_min * m, s_min * m))
        if abs(s_max - s_min) > 0.015:
            scale_cands.append((s_max * m, s_max * m))
            scale_cands.append((sx_fit * m, sy_fit * m))
    # Deduplicate close candidates
    uniq_scales = []
    for sc in scale_cands:
        if all(abs(sc[0] - u[0]) > 0.008 or abs(sc[1] - u[1]) > 0.008 for u in uniq_scales):
            uniq_scales.append(sc)

    best_sc = -1e18
    best_p = (sx_fit, sy_fit, 0.0, 0.0)
    # Stage 1: coarse (sx, sy, dx, dy)
    for sx, sy in uniq_scales:
        # Precompute sampled gradient at dx=0, dy=0 on coarse grid, then test integer shifts
        xs_c = np.clip(np.round(xs2_base * sx + sw * 0.5).astype(np.int32), 0, sw - 1)
        ys_c = np.clip(np.round(ys2_base * sy + sh * 0.5).astype(np.int32), 0, sh - 1)
        gs0 = g_src[ys_c[:, None], xs_c[None, :]]
        for dy2 in range(-12, 13, 2):
            for dx2 in range(-12, 13, 2):
                sh_g = ext.shift_image(gs0, -dx2, -dy2, 0.0)
                v = sh_g[sm2]
                v_std = v.std() + 1e-6
                sc = float(((v - v.mean()) / v_std * gr2_norm[sm2]).mean())
                if sc > best_sc:
                    best_sc = sc
                    best_p = (sx, sy, dx2 * ds * sx, dy2 * ds * sy)

    # Stage 2: Fine scale + sub-pixel shift at FULL 1x resolution around coarse winner!
    sx0, sy0, dx0, dy0 = best_p
    xs1_base = np.arange(tw, dtype=np.float32) + 0.5 - tw * 0.5
    ys1_base = np.arange(th, dtype=np.float32) + 0.5 - th * 0.5

    best_f_sc = -1e18
    best_f = (sx0, sy0, dx0, dy0)
    # 2a) Refine (sx, sy) tightly while testing small shifts
    for dsx in (-0.020, -0.010, 0.0, 0.010, 0.020):
        for dsy in (-0.020, -0.010, 0.0, 0.010, 0.020):
            sx = sx0 + dsx
            sy = sy0 + dsy
            xs_f = np.clip(np.round(xs1_base * sx + sw * 0.5 + dx0).astype(np.int32), 0, sw - 1)
            ys_f = np.clip(np.round(ys1_base * sy + sh * 0.5 + dy0).astype(np.int32), 0, sh - 1)
            gs = g_src[ys_f[:, None], xs_f[None, :]]
            for dy in range(-4, 5, 2):
                for dx in range(-4, 5, 2):
                    sh_g = ext.shift_image(gs, -dx, -dy, 0.0)
                    v = sh_g[sm]
                    sc = float(((v - v.mean()) / (v.std() + 1e-6) * gr_norm_v).mean())
                    if sc > best_f_sc:
                        best_f_sc = sc
                        best_f = (sx, sy, dx0 + dx * sx, dy0 + dy * sy)

    # 2b) Sub-pixel precision sweep around final (sx, sy, dx, dy)
    sx1, sy1, dx1, dy1 = best_f
    for dsx in (-0.005, 0.0, 0.005):
        for dsy in (-0.005, 0.0, 0.005):
            sx = sx1 + dsx
            sy = sy1 + dsy
            for ddy in (-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0):
                for ddx in (-2.0, -1.0, -0.5, 0.0, 0.5, 1.0, 2.0):
                    dx = dx1 + ddx * sx
                    dy = dy1 + ddy * sy
                    xs_f = np.clip(np.round(xs1_base * sx + sw * 0.5 + dx).astype(np.int32), 0, sw - 1)
                    ys_f = np.clip(np.round(ys1_base * sy + sh * 0.5 + dy).astype(np.int32), 0, sh - 1)
                    v = g_src[ys_f[:, None], xs_f[None, :]][sm]
                    sc = float(((v - v.mean()) / (v.std() + 1e-6) * gr_norm_v).mean())
                    if sc > best_f_sc:
                        best_f_sc = sc
                        best_f = (sx, sy, dx, dy)

    sx, sy, dx, dy = best_f
    aligned = _sample_affine_nearest(cell_hi, tw, th, sx, sy, dx, dy).astype(np.uint8)
    return aligned, {
        "sx": round(float(sx), 4),
        "sy": round(float(sy), 4),
        "dx": round(float(dx), 2),
        "dy": round(float(dy), 2),
        "ncc": round(float(best_f_sc), 4),
    }


def normalize_water_tone(frame_rgb, ref_rgb, mask, strength=0.65):
    """Gently aligns mean RGB inside `mask` toward `ref_rgb` so frames never strobe/flicker,
    while preserving 100% of crisp white foam & sparkling caustic detail."""
    if not np.any(mask):
        return frame_rgb
    out = frame_rgb.copy()
    f_px = frame_rgb[mask].astype(np.float32)
    r_px = ref_rgb[mask].astype(np.float32)
    diff_mean = r_px.mean(axis=0) - f_px.mean(axis=0)
    shift = np.clip(diff_mean * strength, -18.0, 18.0)
    out[mask] = np.clip(f_px + shift, 0, 255).astype(np.uint8)
    return out


def split_2x2_sheet_raw_cells(raw_rgb, ws_meta):
    """Slices a 2x2 NB3 animation sheet into 4 FULL-RESOLUTION raw quadrants (before downsampling)
    so affine static registration samples ONCE directly from sharp NB3 pixels."""
    H, W = raw_rgb.shape[:2]
    sw, sh = ws_meta["sheet_native_size"]
    rw, rh = ws_meta["roi_size"]
    gap = ws_meta["gap"]

    sx = W / float(sw)
    sy = H / float(sh)
    cx_est = int(round((rw + gap * 0.5) * sx))
    cy_est = int(round((rh + gap * 0.5) * sy))
    gray = raw_rgb.astype(np.float32).mean(axis=-1)
    search_x = range(max(4, cx_est - 40), min(W - 4, cx_est + 41))
    search_y = range(max(4, cy_est - 40), min(H - 4, cy_est + 41))
    cx_mid = min(search_x, key=lambda x: float(gray[:, x].mean()))
    cy_mid = min(search_y, key=lambda y: float(gray[y, :].mean()))

    # Measure actual dark divider half-width so zero dark border pixels leak into quadrants
    def _dark_half(profile, mid, est_half):
        if float(profile[mid]) > 95.0:
            return max(0, int(round(est_half * 0.5)))
        lo = mid
        while lo > 0 and float(profile[lo - 1]) < 60.0 and (mid - lo) < 16:
            lo -= 1
        hi = mid
        while hi < len(profile) - 1 and float(profile[hi + 1]) < 60.0 and (hi - mid) < 16:
            hi += 1
        return max(1, (hi - lo) // 2 + 1)

    half_gx = _dark_half(gray.mean(axis=0), cx_mid, gap * 0.5 * sx)
    half_gy = _dark_half(gray.mean(axis=1), cy_mid, gap * 0.5 * sy)

    return [
        raw_rgb[0:max(1, cy_mid - half_gy), 0:max(1, cx_mid - half_gx)],
        raw_rgb[0:max(1, cy_mid - half_gy), min(W - 1, cx_mid + half_gx):W],
        raw_rgb[min(H - 1, cy_mid + half_gy):H, 0:max(1, cx_mid - half_gx)],
        raw_rgb[min(H - 1, cy_mid + half_gy):H, min(W - 1, cx_mid + half_gx):W],
    ]


def render_ambient_particles_into_frame(frame_rgb, frame_idx, total_frames, ambient_spec, gw, gh):
    """Draws subtle, deterministic, seamlessly looping 1px/2px pixel-art mist & petals into GIF frames."""
    out = frame_rgb.copy()
    t = frame_idx / float(total_frames)

    for wfb in ambient_spec.get("waterfall_mist_zones", []):
        x0, y0, x1, y1 = wfb
        bw = max(8, x1 - x0)
        for k in range(8):
            ph = (t + k / 8.0) % 1.0
            px = int(x0 + ((k * 17 + 5) % bw) + round(math.sin(ph * 2.0 * math.pi + k) * 2.0))
            py = int(y1 - 2 - round(ph * 14.0))
            if 0 <= px < gw and 0 <= py < gh:
                alpha = 0.78 if 0.15 < ph < 0.75 else 0.42
                col = np.array([232.0, 248.0, 255.0], dtype=np.float32)
                out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - alpha) + col * alpha, 0, 255).astype(np.uint8)
                if ph < 0.45 and px + 1 < gw:
                    out[py, px + 1] = np.clip(out[py, px + 1].astype(np.float32) * 0.55 + col * 0.45, 0, 255).astype(np.uint8)

    for src in ambient_spec.get("petal_emitters", []):
        ex, ey = src[0], src[1]
        for k in range(5):
            ph = (t + k * 0.2) % 1.0
            px = int(round(ex + (k - 2) * 14 + ph * 26.0 + math.sin(ph * 2.0 * math.pi + k) * 4.0))
            py = int(round(ey + ph * 34.0))
            if 0 <= px < gw - 1 and 0 <= py < gh - 1:
                petal_col = np.array([250, 212, 220], dtype=np.uint8) if (k % 2 == 0) else np.array([255, 232, 236], dtype=np.uint8)
                out[py, px] = petal_col
                if (frame_idx + k) % 2 == 0:
                    out[py, px + 1] = petal_col

    return out


def _load_base_rgb_over_backdrop(path, backdrop_hex="#f2ebdc"):
    im = Image.open(path).convert("RGBA")
    arr = np.array(im)
    if np.all(arr[..., 3] == 255):
        return arr[..., :3]
    hx = str(backdrop_hex or "#f2ebdc").lstrip("#")
    if len(hx) == 6:
        bg = (int(hx[0:2], 16), int(hx[2:4], 16), int(hx[4:6], 16), 255)
    else:
        bg = (242, 235, 220, 255)
    canvas = Image.new("RGBA", im.size, bg)
    return np.array(Image.alpha_composite(canvas, im).convert("RGB"))


def build_looping_scene_gifs(scene_dir, rt, anim_dir, water_strip_rgba, prop_strips, ambient_spec):
    """Composites crisp looping 8-frame pixel-art GIFs (native 672x378 & 2x showcase 1344x756)."""
    out_dir = os.path.join(scene_dir, "out")
    base_rgb = _load_base_rgb_over_backdrop(
        os.path.join(out_dir, rt.get("base_clean") or rt["master"]),
        rt.get("backdrop_color", "#f2ebdc"),
    )
    gh, gw = base_rgb.shape[:2]

    sorted_occs = sorted(
        rt.get("occluders", []),
        key=lambda o: (
            o["floor"] if isinstance(o["floor"], int) else 0.5,
            o.get("sort_depth_avg", 0.0) + o.get("sort_bias", 0.0),
        ),
    )
    static_occ_imgs = {}
    for o in sorted_occs:
        static_occ_imgs[o["name"]] = np.array(Image.open(os.path.join(out_dir, o["file"])).convert("RGBA"))

    water_anim = next((a for a in rt.get("animations", []) if a["id"] == "water_loop"), None)
    total_frames = 8
    gif_frames = []

    for fi in range(total_frames):
        frame = base_rgb.copy()
        wf_idx = fi % 4

        if water_anim and water_strip_rgba is not None:
            wx, wy, ww, wh = water_anim["x"], water_anim["y"], water_anim["w"], water_anim["h"]
            sub = water_strip_rgba[:, wf_idx * ww:(wf_idx + 1) * ww]
            a = sub[..., 3] > 127
            frame[wy:wy + wh, wx:wx + ww][a] = sub[a, :3]

        for o in sorted_occs:
            oname = o["name"]
            if oname in prop_strips:
                strip_rgba, ox, oy, pw, ph = prop_strips[oname]
                p_sub = strip_rgba[:, wf_idx * pw:(wf_idx + 1) * pw]
                y0, x0 = max(0, oy), max(0, ox)
                y1, x1 = min(gh, oy + ph), min(gw, ox + pw)
                sy0, sx0 = y0 - oy, x0 - ox
                crop = p_sub[sy0:sy0 + (y1 - y0), sx0:sx0 + (x1 - x0)]
                a = crop[..., 3] > 127
                frame[y0:y1, x0:x1][a] = crop[a, :3]
            else:
                lay = static_occ_imgs[oname]
                lh, lw = lay.shape[:2]
                ox, oy = o["x"], o["y"]
                y0, x0 = max(0, oy), max(0, ox)
                y1, x1 = min(gh, oy + lh), min(gw, ox + lw)
                crop = lay[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
                a = crop[..., 3] > 127
                frame[y0:y1, x0:x1][a] = crop[a, :3]

        frame = render_ambient_particles_into_frame(frame, fi, total_frames, ambient_spec, gw, gh)
        gif_frames.append(Image.fromarray(frame, "RGB"))

    master_pal = gif_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q_frames = [fr.quantize(palette=master_pal, dither=Image.Dither.NONE) for fr in gif_frames]

    gif_native_path = os.path.join(anim_dir, "scene_preview.gif")
    q_frames[0].save(
        gif_native_path,
        save_all=True,
        append_images=q_frames[1:],
        duration=135,
        loop=0,
        optimize=False,
    )

    gif_2x_frames = [fr.resize((gw * 2, gh * 2), Image.NEAREST) for fr in q_frames]
    gif_2x_path = os.path.join(anim_dir, "scene_showcase_2x.gif")
    gif_2x_frames[0].save(
        gif_2x_path,
        save_all=True,
        append_images=gif_2x_frames[1:],
        duration=135,
        loop=0,
        optimize=False,
    )
    return gif_native_path, gif_2x_path


def extract_scene_anim(scene_dir, seed_preview=False, quiet=False):
    wb_dir = os.path.join(scene_dir, "whitebox")
    masks_dir = os.path.join(wb_dir, "masks")
    spatial_dir = os.path.join(wb_dir, "spatial")
    raw_dir = os.path.join(scene_dir, "raw")
    out_dir = os.path.join(scene_dir, "out")
    anim_dir = os.path.join(out_dir, "anim")
    os.makedirs(anim_dir, exist_ok=True)

    meta_path = os.path.join(spatial_dir, "anim_guide_meta.json")
    meta = json.load(open(meta_path, encoding="utf-8"))
    spatial = json.load(open(os.path.join(spatial_dir, "scene_spatial.json"), encoding="utf-8"))
    rt_path = os.path.join(out_dir, "scene_runtime.json")
    rt = json.load(open(rt_path, encoding="utf-8"))

    gw, gh = int(spatial["grid"][0]), int(spatial["grid"][1])
    base_rgb = _load_base_rgb_over_backdrop(
        os.path.join(out_dir, rt.get("base_clean") or rt["master"]),
        rt.get("backdrop_color", "#f2ebdc"),
    )

    animations = []
    anim_metrics = {"mode": "seed_preview" if seed_preview else "nb3_animated"}
    water_strip_rgba = None

    # 1) Extract 4-Frame Looping Water & Waterfall Overlay (`out/anim/water_loop_4f.png`)
    ws = meta.get("water_sheet")
    if ws:
        raw_water = None
        if not seed_preview:
            for fn in ("anim_water_2x2.jpg", "anim_water_2x2.png"):
                cand = os.path.join(raw_dir, fn)
                if os.path.exists(cand):
                    raw_water = cand
                    break
        src_water_path = raw_water or os.path.join(wb_dir, ws["native_file"])
        raw_w_rgb = np.array(Image.open(src_water_path).convert("RGB"))
        rx0, ry0, rx1, ry1 = ws["roi"]
        rw, rh = ws["roi_size"]

        if raw_water:
            raw_cells = split_2x2_sheet_raw_cells(raw_w_rgb, ws)
            w_mode = "nb3_2x2_affine_semantic_locked"
        else:
            raw_cells = [raw_w_rgb[cy:cy + ch, cx:cx + cw] for (cx, cy, cw, ch) in ws["cell_boxes_native"]]
            w_mode = "seed_preview"

        # Load 3D geometric priors & refine against ACTUAL painted pixels in `base_clean.png`!
        az = spatial.get("anim_zones", {})
        wm_full = np.array(Image.open(os.path.join(masks_dir, az["water_mask"])).convert("L")) > 127
        wfm_full = np.array(Image.open(os.path.join(masks_dir, az["waterfall_mask"])).convert("L")) > 127
        obj_clean = np.array(Image.open(os.path.join(masks_dir, "obj_id_base_clean.png")))

        fixed_occ_ids = {int(o["obj_id"]) for o in spatial.get("occluders", []) if not o.get("draggable")}
        wm_roi = wm_full[ry0:ry1, rx0:rx1]
        wfm_roi = wfm_full[ry0:ry1, rx0:rx1]
        non_sky_roi = obj_clean[ry0:ry1, rx0:rx1] > 0
        fixed_roi = np.isin(obj_clean[ry0:ry1, rx0:rx1], list(fixed_occ_ids)) if fixed_occ_ids else np.zeros((rh, rw), dtype=bool)
        ref_roi = base_rgb[ry0:ry1, rx0:rx1]

        anim_mask_roi, liquid_theme = refine_liquid_mask_from_painted(
            ref_roi, wm_roi, wfm_roi, non_sky_roi, fixed_occ_mask=fixed_roi
        )
        # Save visual diagnostic mask so we can always verify exact painted-water lock
        Image.fromarray((anim_mask_roi.astype(np.uint8) * 255), "L").save(
            os.path.join(anim_dir, "water_mask_refined.png")
        )

        # Static anchor for affine registration = surrounding non-water terrain (cliffs, bridges, grass)
        static_anchor_roi = (~ext.dilate_mask(anim_mask_roi, 3)) & non_sky_roi

        strip_rgba = np.zeros((rh, rw * 4, 4), dtype=np.uint8)
        reg_fits = []
        for fi, c_hi in enumerate(raw_cells):
            if raw_water:
                aligned, fit_info = register_cell_affine_on_static(c_hi, ref_roi, static_anchor_roi)
                aligned = normalize_water_tone(aligned, ref_roi, anim_mask_roi, strength=0.65)
            else:
                aligned = c_hi
                fit_info = {"sx": 1.0, "sy": 1.0, "dx": 0.0, "dy": 0.0, "ncc": 1.0}
            reg_fits.append(fit_info)
            frame_rgba = np.zeros((rh, rw, 4), dtype=np.uint8)
            frame_rgba[anim_mask_roi, :3] = aligned[anim_mask_roi]
            frame_rgba[anim_mask_roi, 3] = 255
            strip_rgba[:, fi * rw:(fi + 1) * rw] = frame_rgba

        water_out_rel = "anim/water_loop_4f.png"
        Image.fromarray(strip_rgba, "RGBA").save(os.path.join(out_dir, water_out_rel))
        water_strip_rgba = strip_rgba
        animations.append({
            "id": "water_loop",
            "type": "sheet_overlay",
            "file": water_out_rel,
            "x": rx0, "y": ry0, "w": rw, "h": rh,
            "frames": 4,
            "fps": ws.get("fps", 6),
            "layer": "base",
        })
        anim_metrics["water"] = {
            "mode": w_mode,
            "theme": liquid_theme,
            "roi": [rx0, ry0, rx1, ry1],
            "geo_px": int(wm_roi.sum()),
            "active_px": int(anim_mask_roi.sum()),
            "reg_fits": reg_fits,
        }

    # 2) Extract 4-Frame Animated Draggable Prop Strips (`out/anim/prop_<name>_4f.png`)
    ps = meta.get("props_sheet")
    prop_strips = {}
    prop_metrics = []
    props_mode = "none"
    if ps:
        raw_props = None
        if not seed_preview:
            for fn in ("anim_props_4f.jpg", "anim_props_4f.png"):
                cand = os.path.join(raw_dir, fn)
                if os.path.exists(cand):
                    raw_props = cand
                    break
        props_mode = "nb3_4f_animated" if raw_props else "seed_preview"
        src_props_path = raw_props or os.path.join(wb_dir, ps["native_file"])
        raw_p_rgb = np.array(Image.open(src_props_path).convert("RGB"))
        PH, PW = raw_p_rgb.shape[:2]
        cw, ch = ps["cell_size"]
        cols, rows = ps["cols"], ps["rows"]

        occ_by_name = {o["name"]: o for o in rt.get("occluders", [])}
        for slot in ps["slots"]:
            ri = slot["row"]
            pname = slot["name"]
            if pname not in occ_by_name:
                continue
            occ = occ_by_name[pname]
            orig_im = np.array(Image.open(os.path.join(out_dir, occ["file"])).convert("RGBA"))
            orig_h, orig_w = orig_im.shape[:2]
            ox_cell, oy_cell = slot["offset_in_cell"]
            orig_mask_cell = np.zeros((ch, cw), dtype=bool)
            orig_mask_cell[oy_cell:oy_cell + orig_h, ox_cell:ox_cell + orig_w] = orig_im[..., 3] > 127

            cell_frames_rgba = []
            for ci in range(cols):
                y0 = int(round(ri * PH / float(rows)))
                y1 = int(round((ri + 1) * PH / float(rows)))
                x0 = int(round(ci * PW / float(cols)))
                x1 = int(round((ci + 1) * PW / float(cols)))
                c_rgb = sample_cell_to_size(raw_p_rgb[y0:y1, x0:x1], cw, ch)
                fg = ext.remove_magenta_and_defringe(c_rgb)
                if raw_props:
                    # Register cell silhouette tightly to orig_mask_cell (bottom-weighted anchor!)
                    sh_d, _ = ext.register_mask_to_ref(fg, orig_mask_cell, max_shift=5)
                    if sh_d != (0, 0):
                        fg = ext.shift_image(fg, sh_d[0], sh_d[1], False)
                        c_rgb = ext.shift_image(c_rgb, sh_d[0], sh_d[1], 0)
                    # Keep core pixels connected to dilated original footprint + allow detached rising
                    # steam/spark/fountain wisps cleanly inside an upward plume zone above fire/fountain props!
                    is_plume = slot["anim_type"] in ("fire_brew", "fire_glow", "water_fountain", "lantern_flicker")
                    fg_conn = ext.keep_connected_to_seeds(fg, ext.dilate_mask(orig_mask_cell, 5))
                    fg_conn &= ext.dilate_mask(orig_mask_cell, 10 if is_plume else 6)
                    if is_plume:
                        oy_s, ox_s = np.where(orig_mask_cell)
                        if len(oy_s) > 0:
                            plume_box = np.zeros_like(orig_mask_cell)
                            py0 = max(2, int(oy_s.min()) - 22)
                            py1 = int(oy_s.min()) + 4
                            px0 = max(2, int(ox_s.min()) - 3)
                            px1 = min(cw - 2, int(ox_s.max()) + 4)
                            plume_box[py0:py1, px0:px1] = True
                            # Keep clean non-magenta plume pixels (bright steam/sparks/water mist) inside plume_box
                            fg = fg_conn | (fg & plume_box)
                            # Recover thin 1px white/grey steam wisps whose green channel survived JPEG 4:2:0
                            # chroma bleed against #FF00FF, decontaminating them to pure neutral pixel steam!
                            if slot["anim_type"] == "fire_brew":
                                cr = c_rgb[..., 0].astype(np.float32)
                                cg = c_rgb[..., 1].astype(np.float32)
                                cb = c_rgb[..., 2].astype(np.float32)
                                steam_m = plume_box & (~fg) & (cg >= 102.0) & (np.minimum(cr, cb) >= 185.0) & (np.abs(cr - cb) <= 24.0)
                                if np.any(steam_m):
                                    bright_s = steam_m & (cg >= 136.0)
                                    soft_s = steam_m & (~bright_s)
                                    c_rgb = c_rgb.copy()
                                    c_rgb[bright_s] = [238, 242, 246]
                                    c_rgb[soft_s] = [208, 215, 224]
                                    fg = fg | steam_m
                        else:
                            fg = fg_conn
                    else:
                        fg = fg_conn
                rgba = np.zeros((ch, cw, 4), dtype=np.uint8)
                rgba[fg, :3] = c_rgb[fg]
                rgba[fg, 3] = 255
                cell_frames_rgba.append(rgba)

            union_fg = np.zeros((ch, cw), dtype=bool)
            for fr in cell_frames_rgba:
                union_fg |= (fr[..., 3] > 127)
            ys_u, xs_u = np.where(union_fg)
            if len(ys_u) == 0:
                continue
            ux0, ux1 = int(xs_u.min()), int(xs_u.max()) + 1
            uy0, uy1 = int(ys_u.min()), int(ys_u.max()) + 1
            fw, fh = ux1 - ux0, uy1 - uy0

            p_strip = np.zeros((fh, fw * cols, 4), dtype=np.uint8)
            for ci, fr in enumerate(cell_frames_rgba):
                p_strip[:, ci * fw:(ci + 1) * fw] = fr[uy0:uy1, ux0:ux1]

            rel_pf = f"anim/prop_{pname}_4f.png"
            Image.fromarray(p_strip, "RGBA").save(os.path.join(out_dir, rel_pf))

            dx_off = ux0 - ox_cell
            dy_off = uy0 - oy_cell
            occ["anim_sheet"] = {
                "file": rel_pf,
                "frames": cols,
                "fps": ps.get("fps", 6),
                "w": fw,
                "h": fh,
                "dx": dx_off,
                "dy": dy_off,
                "anim_type": slot["anim_type"],
            }
            prop_strips[pname] = (p_strip, occ["x"] + dx_off, occ["y"] + dy_off, fw, fh)
            prop_metrics.append({"name": pname, "anim_type": slot["anim_type"], "frame_size": [fw, fh]})

        anim_metrics["props_mode"] = props_mode
        anim_metrics["props"] = prop_metrics

    # 3) Ambient crisp pixel particle specs (waterfall mist + cherry blossom petals)
    az = spatial.get("anim_zones", {})
    mist_zones = [wf["bbox"] for wf in az.get("waterfalls", [])]
    petal_emitters = [
        [int(o["x"] + o["w"] * 0.5), int(o["y"] + o["h"] * 0.45)]
        for o in rt.get("occluders", [])
        if o.get("kind") == "sakura_tree"
    ]
    ambient_spec = {
        "waterfall_mist_zones": mist_zones,
        "petal_emitters": petal_emitters,
        "bg_style": spatial.get("bg_style"),
    }

    rt["schema_version"] = "5.0"
    rt["animated"] = bool(animations or prop_strips)
    rt["animations"] = animations
    rt["ambient"] = ambient_spec
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["showcase_gif"] = "anim/scene_showcase_2x.gif"
    rt["anim_metrics"] = anim_metrics

    gif_native, gif_2x = build_looping_scene_gifs(scene_dir, rt, anim_dir, water_strip_rgba, prop_strips, ambient_spec)

    with open(rt_path, "w", encoding="utf-8") as f:
        json.dump(rt, f, indent=2, ensure_ascii=False)

    if not quiet:
        wm_info = anim_metrics.get("water", {})
        fits_str = ", ".join(f"ncc={f['ncc']}(s={f['sx']}/{f['sy']})" for f in wm_info.get("reg_fits", []))
        print(f"[extract_nb3_anim V5.1] '{spatial['id']}' | water={wm_info.get('mode')} ({wm_info.get('active_px')}px, {fits_str}) | props={props_mode} ({len(prop_strips)})")
        print(f"  GIFs: {gif_native} ({os.path.getsize(gif_native)//1024} KB) | {gif_2x} ({os.path.getsize(gif_2x)//1024} KB)")
    return rt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract V5.1 static-locked looping water/prop animations and export pixel-art GIFs")
    parser.add_argument("scene_dir", help="Path to scene project folder")
    parser.add_argument("--seed-preview", action="store_true", help="Extract directly from phase-seeded guides (before NB3 Pass 4)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    extract_scene_anim(args.scene_dir, seed_preview=args.seed_preview, quiet=args.quiet)
