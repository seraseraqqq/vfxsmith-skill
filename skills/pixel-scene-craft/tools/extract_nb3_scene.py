"""
NB3 Pixel Scene Craft V3 — Lossless Scene-Pack Extractor & Draggable Component Slicer (CC0)
===========================================================================================
Supports full V2/V3 Draggable Multi-Layer Scene Packs across 1-floor, 2-floor, and 3-floor terrains:
  1. `out/master_full.png`          : Unified lit master scene (native virtual pixel grid)
  2. `out/base_clean.png`           : Prop-FREE clean architectural/terrain shell (from NB3 `raw/base_clean.jpg`
                                      or fast local floor-patch inpaint fallback) so dragging any tree,
                                      bookshelf, table, crystal, or console leaves ZERO ghost copy behind!
  3. `out/layers/occ_*.png`         : Fixed architectural occluders (railings, stair handrails)
  4. `out/layers/prop_*.png`        : Independently mouse-draggable RGBA component layers (`draggable: true`)
  5. `out/layers/mezzanine_f<id>.png`: Clean upper-floor overhang slabs (sampled from `base_clean.png` for each
                                       floor `fid >= 1` in `overhang_masks` so upper props drag cleanly!)
  6. `out/walkable_base_f*.png`     : Prop-free architectural walkability for live dynamic drag collision!
  7. `out/scene_runtime.json`       : Self-contained V2/V3 runtime & downloadable Scene Pack manifest.

Also supports `--whitebox-preview` so newly designed 3D blueprints can be walked and dragged
interactively in the browser BEFORE spending NB3 painting calls!
"""

import os
import sys
import json
import shutil
import argparse
from collections import deque
import numpy as np
from PIL import Image

ORGANIC_EXPAND_KINDS = frozenset({
    "tree",
    "mushroom",
    "crystal",
    "pine_tree",
    "palm_tree",
    "dead_tree",
    "sakura_tree",
    "fountain",
    "stalagmite",
    "arch_gate",
    "tower_base",
    "holo_table",
    "tesla_coil",
})


def is_magenta_bg(rgb):
    r = rgb[..., 0].astype(np.int16)
    g = rgb[..., 1].astype(np.int16)
    b = rgb[..., 2].astype(np.int16)
    strong = (r > 155) & (b > 145) & (g < np.minimum(r, b) - 48)
    soft = (r > 135) & (b > 125) & (g < np.minimum(r, b) - 30) & (np.abs(r - b) < 75)
    return strong, soft


def find_best_grid_offset(arr, gw, gh):
    H, W = arr.shape[:2]
    sx, sy = W / float(gw), H / float(gh)
    best_score, best_off = 1e18, (0.0, 0.0)
    shifts = (-0.45, -0.35, -0.25, -0.15, -0.05, 0.05, 0.15, 0.25, 0.35, 0.45)
    for dy_frac in shifts:
        oy = dy_frac * sy
        ys1 = np.clip(np.round((np.arange(gh) + 0.36) * sy + oy).astype(int), 0, H - 1)
        ys2 = np.clip(np.round((np.arange(gh) + 0.64) * sy + oy).astype(int), 0, H - 1)
        for dx_frac in shifts:
            ox = dx_frac * sx
            xs1 = np.clip(np.round((np.arange(gw) + 0.36) * sx + ox).astype(int), 0, W - 1)
            xs2 = np.clip(np.round((np.arange(gw) + 0.64) * sx + ox).astype(int), 0, W - 1)
            a, b = arr[np.ix_(ys1, xs1)].astype(np.float32), arr[np.ix_(ys2, xs2)].astype(np.float32)
            c, d = arr[np.ix_(ys1, xs2)].astype(np.float32), arr[np.ix_(ys2, xs1)].astype(np.float32)
            score = float((np.abs(a - b) + np.abs(c - d)).mean())
            if score < best_score:
                best_score, best_off = score, (ox, oy)
    return best_off, best_score


def sample_virtual_grid(img_path, gw, gh):
    im = Image.open(img_path).convert("RGB")
    arr = np.array(im)
    H, W = arr.shape[:2]
    sx, sy = W / float(gw), H / float(gh)
    if H == gh and W == gw:
        return arr, {"raw_size": [W, H], "real_px_per_vpx": [1.0, 1.0], "var_score": 0.0, "leak_pct": 0.0}

    if sx < 2.6 or sy < 2.6:
        best_var, best_off = 1e18, (0, 0)
        step_x, step_y = max(1, int(round(sx))), max(1, int(round(sy)))
        for oy in range(step_y):
            ys0 = np.clip(np.floor(np.arange(gh) * sy + oy).astype(int), 0, H - 1)
            ys1 = np.clip(ys0 + 1, 0, H - 1)
            for ox in range(step_x):
                xs0 = np.clip(np.floor(np.arange(gw) * sx + ox).astype(int), 0, W - 1)
                xs1 = np.clip(xs0 + 1, 0, W - 1)
                p00, p01 = arr[np.ix_(ys0, xs0)].astype(np.float32), arr[np.ix_(ys0, xs1)].astype(np.float32)
                p10, p11 = arr[np.ix_(ys1, xs0)].astype(np.float32), arr[np.ix_(ys1, xs1)].astype(np.float32)
                var = float((np.abs(p00 - p11) + np.abs(p01 - p10)).mean())
                if var < best_var:
                    best_var, best_off = var, (ox, oy)
        ox, oy = best_off
        ys0 = np.clip(np.floor(np.arange(gh) * sy + oy).astype(int), 0, H - 1)
        ys1 = np.clip(ys0 + 1, 0, H - 1)
        xs0 = np.clip(np.floor(np.arange(gw) * sx + ox).astype(int), 0, W - 1)
        xs1 = np.clip(xs0 + 1, 0, W - 1)
        stack = np.stack([arr[np.ix_(ys0, xs0)], arr[np.ix_(ys0, xs1)], arr[np.ix_(ys1, xs0)], arr[np.ix_(ys1, xs1)]], axis=0)
        med = np.median(stack, axis=0)
        best_idx = np.argmin(np.abs(stack.astype(np.float32) - med[None]).sum(axis=-1), axis=0)
        gy_i, gx_i = np.indices((gh, gw))
        grid_rgb = stack[best_idx, gy_i, gx_i].astype(np.uint8)
        mad = np.abs(stack.astype(np.int16) - grid_rgb[None].astype(np.int16)).mean(axis=-1)
        strong_bg, _ = is_magenta_bg(grid_rgb)
        fg = ~strong_bg
        leak_pct = float((mad.mean(axis=0)[fg] > 18.0).mean() * 100.0) if np.any(fg) else 0.0
        var_score = best_var
    else:
        (ox, oy), var_score = find_best_grid_offset(arr, gw, gh)
        samples = []
        for fy in (0.36, 0.50, 0.64):
            ys = np.clip(np.round((np.arange(gh) + fy) * sy + oy).astype(int), 0, H - 1)
            for fx in (0.36, 0.50, 0.64):
                xs = np.clip(np.round((np.arange(gw) + fx) * sx + ox).astype(int), 0, W - 1)
                samples.append(arr[np.ix_(ys, xs)])
        stack = np.stack(samples, axis=0)
        grid_rgb = np.median(stack, axis=0).astype(np.uint8)
        mad = np.abs(stack.astype(np.int16) - grid_rgb[None].astype(np.int16)).mean(axis=-1)
        strong_bg, _ = is_magenta_bg(grid_rgb)
        fg = ~strong_bg
        leak_pct = float((mad.mean(axis=0)[fg] > 18.0).mean() * 100.0) if np.any(fg) else 0.0

    return grid_rgb, {
        "raw_size": [W, H],
        "real_px_per_vpx": [round(sx, 2), round(sy, 2)],
        "var_score": round(var_score, 2),
        "leak_pct": round(leak_pct, 2),
    }


def remove_magenta_and_defringe(grid_rgb):
    gh, gw = grid_rgb.shape[:2]
    strong, soft = is_magenta_bg(grid_rgb)
    bg = np.zeros((gh, gw), dtype=bool)
    q = deque()
    for x in range(gw):
        for y in (0, gh - 1):
            if strong[y, x] or soft[y, x]:
                bg[y, x] = True
                q.append((y, x))
    for y in range(gh):
        for x in (0, gw - 1):
            if not bg[y, x] and (strong[y, x] or soft[y, x]):
                bg[y, x] = True
                q.append((y, x))
    while q:
        cy, cx = q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < gh and 0 <= nx < gw and not bg[ny, nx] and (strong[ny, nx] or soft[ny, nx]):
                bg[ny, nx] = True
                q.append((ny, nx))
    bg |= strong
    inner_q = deque(zip(*np.where(bg)))
    while inner_q:
        cy, cx = inner_q.popleft()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < gh and 0 <= nx < gw and not bg[ny, nx] and soft[ny, nx]:
                bg[ny, nx] = True
                inner_q.append((ny, nx))
    bg_dil = np.roll(bg, 1, 0) | np.roll(bg, -1, 0) | np.roll(bg, 1, 1) | np.roll(bg, -1, 1)
    edge = (~bg) & bg_dil
    r, g, b = grid_rgb[..., 0].astype(np.int16), grid_rgb[..., 1].astype(np.int16), grid_rgb[..., 2].astype(np.int16)
    bg |= edge & (r > 100) & (b > 90) & (g < np.minimum(r, b) - 20) & (np.abs(r - b) < 80)
    fg = ~bg
    nb = np.roll(fg, 1, 0).astype(int) + np.roll(fg, -1, 0).astype(int) + np.roll(fg, 1, 1).astype(int) + np.roll(fg, -1, 1).astype(int)
    return fg & (nb >= 1)


def shift_image(arr, dx, dy, fill_val=0):
    out = np.full_like(arr, fill_val)
    h, w = arr.shape[:2]
    sx0, sx1 = max(0, -dx), min(w, w - dx)
    sy0, sy1 = max(0, -dy), min(h, h - dy)
    dx0, dy0 = max(0, dx), max(0, dy)
    if sx1 > sx0 and sy1 > sy0:
        out[dy0:dy0 + (sy1 - sy0), dx0:dx0 + (sx1 - sx0)] = arr[sy0:sy1, sx0:sx1]
    return out


def grad_mag(rgb):
    gray = rgb.astype(np.float32).mean(axis=-1)
    return np.abs(np.diff(gray, axis=1, prepend=gray[:, :1])) + np.abs(np.diff(gray, axis=0, prepend=gray[:1, :]))


def register_rgb_to_whitebox(nb3_rgb, wb_rgb, max_shift=4):
    g_nb, g_wb = grad_mag(nb3_rgb), grad_mag(wb_rgb)
    g_nb = (g_nb - g_nb.mean()) / (g_nb.std() + 1e-6)
    g_wb = (g_wb - g_wb.mean()) / (g_wb.std() + 1e-6)
    best_sc, best_d = -1e18, (0, 0)
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            sc = float((shift_image(g_nb, dx, dy, 0.0) * g_wb).mean())
            if sc > best_sc:
                best_sc, best_d = sc, (dx, dy)
    dx, dy = best_d
    if dx != 0 or dy != 0:
        shifted = shift_image(nb3_rgb, dx, dy, 0)
        if dx > 0:
            shifted[:, :dx] = shifted[:, dx:dx + 1]
        elif dx < 0:
            shifted[:, dx:] = shifted[:, dx - 1:dx]
        if dy > 0:
            shifted[:dy, :] = shifted[dy:dy + 1, :]
        elif dy < 0:
            shifted[dy:, :] = shifted[dy - 1:dy, :]
        return shifted, best_d
    return nb3_rgb, (0, 0)


def register_mask_to_ref(fg_mask, ref_mask, max_shift=4):
    best_iou, best_d = -1.0, (0, 0)
    for dy in range(-max_shift, max_shift + 1):
        for dx in range(-max_shift, max_shift + 1):
            sh = shift_image(fg_mask, dx, dy, False)
            iou = float(np.logical_and(sh, ref_mask).sum()) / float(np.logical_or(sh, ref_mask).sum() + 1e-6)
            if iou > best_iou:
                best_iou, best_d = iou, (dx, dy)
    return best_d, best_iou


def dilate_mask(mask, radius):
    out = mask.copy()
    for _ in range(radius):
        p = np.pad(out, 1, mode="constant", constant_values=False)
        out = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    return out


def erode_mask(mask, radius):
    out = mask.copy()
    for _ in range(radius):
        p = np.pad(out, 1, mode="constant", constant_values=False)
        out = p[1:-1, 1:-1] & p[:-2, 1:-1] & p[2:, 1:-1] & p[1:-1, :-2] & p[1:-1, 2:]
    return out


def voronoi_assign_obj_ids(id_map, max_dist=10):
    gh, gw = id_map.shape
    assigned = id_map.copy()
    dist = np.full((gh, gw), 999, dtype=np.int16)
    q = deque()
    ys, xs = np.where(id_map > 0)
    dist[ys, xs] = 0
    for y, x in zip(ys, xs):
        q.append((int(y), int(x)))
    while q:
        cy, cx = q.popleft()
        cd = dist[cy, cx]
        if cd >= max_dist:
            continue
        oid, nd = assigned[cy, cx], cd + 1
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            ny, nx = cy + dy, cx + dx
            if 0 <= ny < gh and 0 <= nx < gw and dist[ny, nx] > nd:
                dist[ny, nx] = nd
                assigned[ny, nx] = oid
                q.append((ny, nx))
    return assigned, dist


def keep_connected_to_seeds(fg_mask, seed_mask):
    gh, gw = fg_mask.shape
    keep = np.zeros((gh, gw), dtype=bool)
    q = deque()
    ys, xs = np.where(fg_mask & seed_mask)
    for y, x in zip(ys, xs):
        keep[y, x] = True
        q.append((int(y), int(x)))
    while q:
        cy, cx = q.popleft()
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy == 0 and dx == 0:
                    continue
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < gh and 0 <= nx < gw and fg_mask[ny, nx] and not keep[ny, nx]:
                    keep[ny, nx] = True
                    q.append((ny, nx))
    return keep


def _integral2d(arr):
    return np.pad(arr, ((1, 0), (1, 0)), mode="constant", constant_values=0).cumsum(axis=0).cumsum(axis=1)


def _box_sum(ii, ph, pw):
    return ii[ph:, pw:] - ii[:-ph, pw:] - ii[ph:, :-pw] + ii[:-ph, :-pw]


def _connected_components(mask):
    gh, gw = mask.shape
    vis = np.zeros((gh, gw), dtype=bool)
    comps = []
    ys, xs = np.where(mask)
    for y0, x0 in zip(ys, xs):
        y0, x0 = int(y0), int(x0)
        if vis[y0, x0]:
            continue
        q = deque([(y0, x0)])
        vis[y0, x0] = True
        pts_y, pts_x = [], []
        while q:
            cy, cx = q.popleft()
            pts_y.append(cy)
            pts_x.append(cx)
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < gh and 0 <= nx < gw and mask[ny, nx] and not vis[ny, nx]:
                    vis[ny, nx] = True
                    q.append((ny, nx))
        comps.append((np.array(pts_y, dtype=np.int32), np.array(pts_x, dtype=np.int32)))
    return comps


def synthesize_clean_floor_fallback(master_rgb, drag_union_mask, wb_clean_rgb=None):
    """Material-guided 2D pixel-art tile-patch inpaint fallback when NB3 `raw/base_clean.jpg` is not yet rendered.
    Uses `ref2_base_clean_native.png` to distinguish exact background vs floor/rug/wall/bevel materials, erodes
    away from prop holes and material borders, and selects donor patches by homogeneity + median-RGB color purity
    (strongly penalizing foreign potted plants, drop shadows, and contrasting rug borders) with a light proximity
    tie-breaker — eliminating repeated ferns, rug-border grids, streaks & ghost silhouettes!"""
    gh, gw = drag_union_mask.shape
    hole = dilate_mask(drag_union_mask, 2)
    out = master_rgb.copy()
    if not np.any(hole):
        return out
    known = ~hole

    # 1) Exact background preservation using clean whitebox background mask
    if wb_clean_rgb is not None:
        bg_wb = wb_clean_rgb[0, 0].astype(np.int16)
        bg_master = master_rgb[0, 0]
        is_bg_clean = np.abs(wb_clean_rgb.astype(np.int16) - bg_wb).max(axis=-1) <= 10
        bg_hole = hole & is_bg_clean
        out[bg_hole] = bg_master
        work_hole = hole & (~is_bg_clean)
        valid_known = known & (~is_bg_clean)
    else:
        work_hole = hole.copy()
        valid_known = known.copy()

    if not np.any(work_hole):
        return out

    # 2) Material-guided 2D periodic patch cloning with median-RGB purity & homogeneity scoring
    filled = np.zeros((gh, gw), dtype=bool)
    if wb_clean_rgb is not None:
        # Fine //8 quantization separates close architectural shades (e.g. 2F wood planks vs 1F stone bevel)
        qwb = (wb_clean_rgb // 8).astype(np.int32)
        mat_id = qwb[..., 0] * 1024 + qwb[..., 1] * 32 + qwb[..., 2]
        hole_mats = np.unique(mat_id[work_hole])

        diag = float(max(gh, gw))
        master_f = master_rgb.astype(np.float32)
        ii_r = _integral2d(master_f[..., 0].astype(np.float64))
        ii_g = _integral2d(master_f[..., 1].astype(np.float64))
        ii_b = _integral2d(master_f[..., 2].astype(np.float64))
        lum = master_f.mean(axis=-1).astype(np.float64)
        ii_l = _integral2d(lum)
        ii_l2 = _integral2d(lum * lum)

        for mid in hole_mats:
            h_m = work_hole & (mat_id == mid)
            if not np.any(h_m):
                continue
            cand_known = valid_known & (mat_id == mid)
            if int(cand_known.sum()) < 120:
                ref_col = np.median(wb_clean_rgb[h_m], axis=0).astype(np.int16)
                cand_known = valid_known & (np.abs(wb_clean_rgb.astype(np.int16) - ref_col).max(axis=-1) <= 18)
            if int(cand_known.sum()) < 24:
                continue

            # Erode away from prop holes and different-material boundaries (drop shadows, rug trims, walls)
            cand_e3 = erode_mask(cand_known, 3)
            cand_e2 = erode_mask(cand_known, 2)
            cand_e1 = erode_mask(cand_known, 1)
            stat_mask = (
                cand_e3 if int(cand_e3.sum()) >= 128
                else (cand_e2 if int(cand_e2.sum()) >= 64
                      else (cand_e1 if int(cand_e1.sum()) >= 24 else cand_known))
            )

            # Material median RGB & robust adaptive outlier thresholds
            med_rgb = np.median(master_rgb[stat_mask], axis=0).astype(np.float32)
            diff_rgb = np.abs(master_f - med_rgb[None, None, :])
            pix_dev = diff_rgb.mean(axis=-1)
            pix_max = diff_rgb.max(axis=-1)

            mad_global = float(np.median(pix_dev[stat_mask]))
            out_th = max(20.0, min(38.0, mad_global * 2.1 + 10.0))
            ext_th = max(34.0, out_th * 1.45)

            is_out = ((pix_dev > out_th) | (pix_max > out_th * 1.45)).astype(np.float64)
            is_ext = ((pix_dev > ext_th) | (pix_max > ext_th * 1.45)).astype(np.float64)

            ii_dev = _integral2d(pix_dev.astype(np.float64))
            ii_out = _integral2d(is_out)
            ii_ext = _integral2d(is_ext)

            # Precompute eroded-mask integral images across safe interior erosion tiers
            raw_tiers = (
                (3, cand_e3, ((32, 16), (24, 16), (24, 12), (16, 16))),
                (2, cand_e2, ((32, 16), (24, 12), (16, 16), (12, 12))),
                (1, cand_e1, ((16, 16), (12, 12), (8, 8), (8, 4), (4, 4))),
            )
            tier_ii = [
                (er, _integral2d(cm.astype(np.int32)), sizes)
                for er, cm, sizes in raw_tiers
                if int(cm.sum()) >= 16
            ]
            if not tier_ii:
                continue

            # Group connected hole components so separate rooms/rugs adapt to local lighting cleanly
            comps = _connected_components(h_m)
            work_comps = [c for c in comps if len(c[0]) >= 40]
            small_comps = [c for c in comps if len(c[0]) < 40]
            if small_comps:
                work_comps.append((
                    np.concatenate([c[0] for c in small_comps]),
                    np.concatenate([c[1] for c in small_comps]),
                ))

            ring_src = cand_e2 if int(cand_e2.sum()) >= 64 else cand_known
            for hy, hx in work_comps:
                cy_h, cx_h = float(hy.mean()), float(hx.mean())
                c_mask = np.zeros((gh, gw), dtype=bool)
                c_mask[hy, hx] = True
                ring_out = dilate_mask(c_mask, 14) & (~dilate_mask(c_mask, 3)) & ring_src
                ring_clean = ring_out & (pix_dev <= out_th * 1.2)
                if int(ring_clean.sum()) >= 40:
                    local_rgb = np.median(master_rgb[ring_clean], axis=0).astype(np.float32)
                    target_rgb = 0.45 * med_rgb + 0.55 * local_rgb
                else:
                    target_rgb = med_rgb

                best_patch = None
                best_out_f = 1.0
                best_ext_f = 1.0
                best_overall = 1e18

                for er, ii_m, sizes in tier_ii:
                    found_clean_in_tier = False
                    for pw, ph in sizes:
                        if gh < ph or gw < pw:
                            continue
                        area = float(pw * ph)
                        sums = _box_sum(ii_m, ph, pw)
                        py_s, px_s = np.where(sums == pw * ph)
                        if len(py_s) == 0:
                            continue

                        p_mad = _box_sum(ii_dev, ph, pw)[py_s, px_s] / area
                        p_out = _box_sum(ii_out, ph, pw)[py_s, px_s] / area
                        p_ext = _box_sum(ii_ext, ph, pw)[py_s, px_s] / area
                        p_mr = _box_sum(ii_r, ph, pw)[py_s, px_s] / area
                        p_mg = _box_sum(ii_g, ph, pw)[py_s, px_s] / area
                        p_mb = _box_sum(ii_b, ph, pw)[py_s, px_s] / area
                        p_tone = (
                            np.abs(p_mr - target_rgb[0])
                            + np.abs(p_mg - target_rgb[1])
                            + np.abs(p_mb - target_rgb[2])
                        ) / 3.0
                        p_ml = _box_sum(ii_l, ph, pw)[py_s, px_s] / area
                        p_ml2 = _box_sum(ii_l2, ph, pw)[py_s, px_s] / area
                        p_std = np.sqrt(np.maximum(0.0, p_ml2 - p_ml * p_ml))
                        p_dist = np.sqrt((py_s + ph * 0.5 - cy_h) ** 2 + (px_s + pw * 0.5 - cx_h) ** 2) / diag

                        if pw >= 32 and ph >= 16:
                            size_pen = 0.0
                        elif pw * ph >= 288:
                            size_pen = 2.5
                        elif pw * ph >= 256:
                            size_pen = 6.5
                        else:
                            size_pen = 10.5

                        # Score by homogeneity + median-RGB purity + outlier penalty, with light proximity tie-breaker
                        coarse = (
                            0.70 * p_mad
                            + 0.65 * p_std
                            + 0.75 * p_tone
                            + 120.0 * p_out
                            + 600.0 * p_ext
                            + 3.0 * p_dist
                            + size_pen
                        )
                        topk = np.argsort(coarse)[:24]
                        for idx in topk:
                            py0, px0 = int(py_s[idx]), int(px_s[idx])
                            patch = master_rgb[py0:py0 + ph, px0:px0 + pw]
                            p_dev = pix_dev[py0:py0 + ph, px0:px0 + pw]
                            p98 = float(np.percentile(p_dev, 98))
                            pmax = float(p_dev.max())
                            wrap_v = float(np.abs(patch[0].astype(np.float32) - patch[-1].astype(np.float32)).mean())
                            wrap_h = float(np.abs(patch[:, 0].astype(np.float32) - patch[:, -1].astype(np.float32)).mean())
                            sc = (
                                float(coarse[idx])
                                + 0.40 * max(0.0, p98 - out_th)
                                + 0.35 * max(0.0, pmax - ext_th)
                                + 0.25 * (wrap_v + wrap_h)
                            )
                            if sc < best_overall:
                                best_overall = sc
                                best_patch = patch
                                best_out_f = float(p_out[idx])
                                best_ext_f = float(p_ext[idx])
                        if best_patch is not None and best_out_f < 0.04 and best_ext_f == 0.0 and pw * ph >= 288:
                            found_clean_in_tier = True
                            break
                    if found_clean_in_tier or (best_patch is not None and er <= 2):
                        break

                if best_patch is not None:
                    ph, pw = best_patch.shape[:2]
                    out[hy, hx] = best_patch[hy % ph, hx % pw]
                    filled[hy, hx] = True

    # 3) Fallback BFS for any remaining tiny 1-2px outline/trim slivers without an interior patch
    rem = work_hole & (~filled)
    if np.any(rem):
        src_pool = (~rem) & (valid_known | filled)
        dist = np.full((gh, gw), 9999, dtype=np.int32)
        src_y = np.zeros((gh, gw), dtype=np.int32)
        src_x = np.zeros((gh, gw), dtype=np.int32)
        q = deque()
        ring = src_pool & dilate_mask(rem, 1)
        ys, xs = np.where(ring)
        for y, x in zip(ys, xs):
            dist[y, x] = 0
            src_y[y, x] = y
            src_x[y, x] = x
            q.append((int(y), int(x)))
        while q:
            cy, cx = q.popleft()
            nd = dist[cy, cx] + 1
            sy, sx = src_y[cy, cx], src_x[cy, cx]
            for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                ny, nx = cy + dy, cx + dx
                if 0 <= ny < gh and 0 <= nx < gw and rem[ny, nx] and dist[ny, nx] > nd:
                    dist[ny, nx] = nd
                    src_y[ny, nx] = sy
                    src_x[ny, nx] = sx
                    q.append((ny, nx))
        ry, rx = np.where(rem & (dist < 9999))
        out[ry, rx] = out[src_y[ry, rx], src_x[ry, rx]]
    return out


# ---------------------------------------------------------------------------
# Main V2 Extraction Pipeline
# ---------------------------------------------------------------------------
def extract_scene(scene_dir, color_lock_thresh=78.0, whitebox_preview=False, quiet=False):
    wb_dir = os.path.join(scene_dir, "whitebox")
    raw_dir = os.path.join(scene_dir, "raw")
    out_dir = os.path.join(scene_dir, "out")
    layers_dir = os.path.join(out_dir, "layers")
    os.makedirs(layers_dir, exist_ok=True)

    spatial_path = os.path.join(wb_dir, "spatial", "scene_spatial.json")
    with open(spatial_path, "r", encoding="utf-8") as f:
        spatial = json.load(f)

    gw, gh = int(spatial["grid"][0]), int(spatial["grid"][1])
    hi_res = gw >= 540
    wb_full_rgb = np.array(Image.open(os.path.join(wb_dir, "ref2_full_native.png")).convert("RGB"))
    wb_clean_path = os.path.join(wb_dir, "ref2_base_clean_native.png")
    wb_clean_rgb = np.array(Image.open(wb_clean_path).convert("RGB")) if os.path.exists(wb_clean_path) else wb_full_rgb

    # 1) Master scene (painted NB3 or whitebox preview)
    metrics = {}
    master_raw = None
    for name in ("master_full.jpg", "master_full.png"):
        p = os.path.join(raw_dir, name)
        if os.path.exists(p):
            master_raw = p
            break

    is_painted = bool(master_raw and not whitebox_preview)
    if is_painted:
        master_rgb, m_stat = sample_virtual_grid(master_raw, gw, gh)
        master_rgb, shift_d = register_rgb_to_whitebox(master_rgb, wb_full_rgb, max_shift=4 if hi_res else 2)
        m_stat["reg_shift"] = list(shift_d)
        metrics["master"] = m_stat
    else:
        master_rgb = wb_full_rgb.copy()
        metrics["master"] = {"mode": "whitebox_preview"}

    Image.fromarray(master_rgb, "RGB").save(os.path.join(out_dir, "master_full.png"))

    # 2) Extract all occluder & draggable component passes
    occ_records = spatial.get("occluders", [])
    occ_by_id = {int(o["obj_id"]): o for o in occ_records}
    extracted_layers = []
    f_fixed_union = {}
    drag_union = np.zeros((gh, gw), dtype=bool)
    pass_metrics = []

    for pinfo in spatial.get("occluder_passes", []):
        pi = pinfo["pass_index"]
        id_map = np.array(Image.open(os.path.join(wb_dir, "masks", pinfo["id_mask"])))
        wb_mask = id_map > 0

        raw_pass_path = None
        if is_painted:
            for ext in (".jpg", ".png"):
                cand = os.path.join(raw_dir, f"occ_pass_{pi}{ext}")
                if os.path.exists(cand):
                    raw_pass_path = cand
                    break

        has_organic = any(
            occ_by_id[oid]["kind"] in ORGANIC_EXPAND_KINDS
            for oid in pinfo["obj_ids"]
            if oid in occ_by_id
        )
        max_expand = (14 if hi_res else 8) if has_organic else (8 if hi_res else 5)
        vor_ids, vor_dist = voronoi_assign_obj_ids(id_map, max_dist=max_expand)

        if raw_pass_path:
            occ_rgb, p_stat = sample_virtual_grid(raw_pass_path, gw, gh)
            fg_raw = remove_magenta_and_defringe(occ_rgb)
            shift_d, iou = register_mask_to_ref(fg_raw, wb_mask, max_shift=4 if hi_res else 2)
            if shift_d != (0, 0):
                fg_raw = shift_image(fg_raw, shift_d[0], shift_d[1], False)
                occ_rgb = shift_image(occ_rgb, shift_d[0], shift_d[1], 0)
            fg_gated = keep_connected_to_seeds(fg_raw & (vor_ids > 0), dilate_mask(wb_mask, 3 if hi_res else 2))
            for oid in pinfo["obj_ids"]:
                if oid not in occ_by_id:
                    continue
                lim = (14 if hi_res else 8) if occ_by_id[oid]["kind"] in ORGANIC_EXPAND_KINDS else (7 if hi_res else 4)
                fg_gated[(vor_ids == oid) & (vor_dist > lim)] = False
            rgb_diff = np.abs(occ_rgb.astype(np.float32) - master_rgb.astype(np.float32)).mean(axis=-1)
            master_lum = master_rgb.astype(np.float32).mean(axis=-1)
            bad_bleed = (fg_gated & (~wb_mask)) & (rgb_diff > color_lock_thresh) & (master_lum > 95.0)
            fg_final = fg_gated & (~bad_bleed)

            non_rail_core = np.zeros((gh, gw), dtype=bool)
            for oid in pinfo["obj_ids"]:
                if oid in occ_by_id and occ_by_id[oid]["kind"] not in ("railing", "stair_near_rail"):
                    non_rail_core |= (id_map == oid)
            deep_core = non_rail_core & np.roll(non_rail_core, 1, 0) & np.roll(non_rail_core, -1, 0) & np.roll(non_rail_core, 1, 1) & np.roll(non_rail_core, -1, 1)
            fg_final |= deep_core
            layer_rgb = master_rgb.copy()
            p_stat.update({"mode": "hybrid_nb3_pass2", "reg_shift": list(shift_d), "wb_iou": round(iou, 3), "trimmed_bleed_px": int(bad_bleed.sum())})
            pass_metrics.append(p_stat)
        else:
            master_lum = master_rgb.astype(np.float32).mean(axis=-1)
            fg_final = wb_mask | (dilate_mask(wb_mask, 1) & (master_lum < 85.0)) if is_painted else wb_mask
            layer_rgb = master_rgb.copy()
            pass_metrics.append({"pass_index": pi, "mode": "whitebox_preview" if not is_painted else "whitebox_fallback"})

        for oid in pinfo["obj_ids"]:
            if oid not in occ_by_id:
                continue
            orec = occ_by_id[oid]
            omask = fg_final & (vor_ids == oid)
            if orec.get("draggable"):
                drag_union |= omask
            else:
                ofl = orec.get("floor")
                if isinstance(ofl, (int, float)) and not isinstance(ofl, bool) and int(ofl) >= 1:
                    fid = int(ofl)
                    if fid not in f_fixed_union:
                        f_fixed_union[fid] = np.zeros((gh, gw), dtype=bool)
                    f_fixed_union[fid] |= omask
            ys, xs = np.where(omask)
            if len(ys) == 0:
                continue
            x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
            crop_rgba = np.zeros((y1 - y0 + 1, x1 - x0 + 1, 4), dtype=np.uint8)
            sub_m = omask[y0:y1 + 1, x0:x1 + 1]
            crop_rgba[sub_m, :3] = layer_rgb[y0:y1 + 1, x0:x1 + 1][sub_m]
            crop_rgba[sub_m, 3] = 255

            prefix = "prop" if orec["draggable"] else "occ"
            fname = f"{prefix}_{orec['name']}.png"
            Image.fromarray(crop_rgba, "RGBA").save(os.path.join(layers_dir, fname))
            extracted_layers.append({
                "obj_id": oid,
                "name": orec["name"],
                "label": orec.get("label", orec["name"]),
                "group_drag_id": orec.get("group_drag_id"),
                "kind": orec["kind"],
                "floor": orec["floor"],
                "draggable": bool(orec.get("draggable", False)),
                "xray": orec["xray"],
                "file": f"layers/{fname}",
                "x": x0, "y": y0,
                "w": x1 - x0 + 1, "h": y1 - y0 + 1,
                "pixel_count": int(sub_m.sum()),
                "anchor_world": orec.get("anchor_world"),
                "anchor_screen": orec.get("anchor_screen"),
                "collider_rel": orec.get("collider_rel"),
                "baseline_world": orec["baseline_world"],
                "baseline_rel": orec.get("baseline_rel"),
                "baseline_screen": orec["baseline_screen"],
                "sort_depth_avg": orec["sort_depth_avg"],
                "sort_bias": orec["sort_bias"],
            })

    metrics["occluder_passes"] = pass_metrics

    # 3) Extract V2 Clean Prop-Free Architectural Backdrop (`out/base_clean.png`)!
    base_clean_raw = None
    if is_painted:
        for name in ("base_clean.jpg", "base_clean.png"):
            p = os.path.join(raw_dir, name)
            if os.path.exists(p):
                base_clean_raw = p
                break

    if not is_painted:
        base_clean_rgb = wb_clean_rgb.copy()
        metrics["base_clean"] = {"mode": "whitebox_preview"}
    elif base_clean_raw:
        bc_rgb, bc_stat = sample_virtual_grid(base_clean_raw, gw, gh)
        bc_rgb, shift_d = register_rgb_to_whitebox(bc_rgb, wb_clean_rgb, max_shift=4 if hi_res else 2)
        # Shadow-aware seam-lock: keep exact master_rgb everywhere outside removed props,
        # while dropping in NB3's clean floor inside both the prop core AND any cast-shadow /
        # stray-clutter delta within a 24px halo around removed draggable props (protecting fixed occluders)!
        all_fixed = np.zeros((gh, gw), dtype=bool)
        for fm in f_fixed_union.values():
            all_fixed |= fm
        core_hole = dilate_mask(drag_union, 4 if hi_res else 2)
        shadow_halo = dilate_mask(drag_union, 32 if hi_res else 18) & (~all_fixed)
        bc_diff = np.abs(bc_rgb.astype(np.float32) - master_rgb.astype(np.float32)).mean(axis=-1)
        shadow_hole = shadow_halo & (bc_diff > 7.5)
        hole = core_hole | (dilate_mask(shadow_hole, 2) & shadow_halo)
        base_clean_rgb = master_rgb.copy()
        base_clean_rgb[hole] = bc_rgb[hole]
        bc_stat.update({"mode": "nb3_inpaint_seamlocked", "reg_shift": list(shift_d), "inpaint_px": int(hole.sum())})
        metrics["base_clean"] = bc_stat
    else:
        # Seamless material-guided 2D tile-patch fallback so dragging already works cleanly on existing scenes!
        base_clean_rgb = synthesize_clean_floor_fallback(master_rgb, drag_union, wb_clean_rgb=wb_clean_rgb)
        metrics["base_clean"] = {"mode": "local_tile_patch_fallback", "inpaint_px": int(drag_union.sum())}

    Image.fromarray(base_clean_rgb, "RGB").save(os.path.join(out_dir, "base_clean.png"))

    # 3b) V6.0 Background-Free Transparent Exterior Cutout (`transparent_exterior: true`)!
    #     Strips matte studio paper exterior to TRUE RGBA alpha=0 while keeping 100% of
    #     cutaway walls, dark 1px architectural rim outlines & overhanging eaves intact!
    if spatial.get("transparent_exterior"):
        from collections import deque
        def _cutout_exterior_rgba(src_rgb, obj_id_arr):
            h, w = src_rgb.shape[:2]
            solid = (obj_id_arr > 0) if obj_id_arr is not None else np.ones((h, w), dtype=bool)
            ext_pool = ~dilate_mask(solid, 5)
            # Sample median matte studio paper color from outer border exterior pixels
            border_m = np.zeros((h, w), dtype=bool)
            border_m[:6, :] = True
            border_m[-6:, :] = True
            border_m[:, :6] = True
            border_m[:, -6:] = True
            sample_m = border_m & ext_pool
            if int(sample_m.sum()) < 20:
                sample_m = ext_pool
            if int(sample_m.sum()) < 20:
                rgba = np.zeros((h, w, 4), dtype=np.uint8)
                rgba[..., :3] = src_rgb
                rgba[..., 3] = 255
                return rgba
            bg_med = np.median(src_rgb[sample_m].astype(np.float32), axis=0)
            diff = np.max(np.abs(src_rgb.astype(np.float32) - bg_med[None, None, :]), axis=-1)
            # Exterior flood-fill strictly outside `solid` through paper-colored pixels
            can_clear = (~solid) & (diff <= 30.0)
            vis = np.zeros((h, w), dtype=bool)
            q = deque()
            seeds = border_m & can_clear
            sy, sx = np.where(seeds)
            for yy, xx in zip(sy.tolist(), sx.tolist()):
                vis[yy, xx] = True
                q.append((yy, xx))
            while q:
                cy, cx = q.popleft()
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < h and 0 <= nx < w and not vis[ny, nx] and can_clear[ny, nx]:
                        vis[ny, nx] = True
                        q.append((ny, nx))
            # Soft 1px paper fringe trim strictly outside solid where pixel is still bright paper-tinted
            lum = src_rgb.astype(np.float32).mean(axis=-1)
            fringe = dilate_mask(vis, 1) & (~vis) & (~solid) & (diff <= 48.0) & (lum >= 185.0)
            vis = vis | fringe
            rgba = np.zeros((h, w, 4), dtype=np.uint8)
            rgba[..., :3] = src_rgb
            rgba[~vis, 3] = 255
            return rgba

        obj_full_p = os.path.join(wb_dir, "masks", "obj_id_full.png")
        obj_clean_p = os.path.join(wb_dir, "masks", "obj_id_base_clean.png")
        obj_full_arr = np.array(Image.open(obj_full_p)) if os.path.exists(obj_full_p) else None
        obj_clean_arr = np.array(Image.open(obj_clean_p)) if os.path.exists(obj_clean_p) else obj_full_arr
        Image.fromarray(_cutout_exterior_rgba(master_rgb, obj_full_arr), "RGBA").save(os.path.join(out_dir, "master_full.png"))
        Image.fromarray(_cutout_exterior_rgba(base_clean_rgb, obj_clean_arr), "RGBA").save(os.path.join(out_dir, "base_clean.png"))
        metrics["transparent_exterior"] = True

    # 4) Upper-Floor Overhang layers (`overhang_masks` for fid >= 1, fallback to `mezzanine_f1.png` on V2!)
    #    Sampled from base_clean_rgb so upper-floor draggable props NEVER leave ghost copies behind!
    raw_overhang_specs = spatial.get("overhang_masks")
    if raw_overhang_specs is None:
        raw_overhang_specs = [{"floor": 1, "mask": "mezzanine_f1.png"}]

    overhang_specs = []
    seen_ov_floors = set()
    for spec in sorted(
        [s for s in raw_overhang_specs if isinstance(s, dict) and int(s.get("floor", 0)) >= 1],
        key=lambda s: int(s["floor"]),
    ):
        fid = int(spec["floor"])
        if fid in seen_ov_floors:
            continue
        seen_ov_floors.add(fid)
        overhang_specs.append((fid, spec.get("mask") or spec.get("file") or f"mezzanine_f{fid}.png"))

    overhangs = []
    mezz_layer = None
    obj_id_full_path = os.path.join(wb_dir, "masks", "obj_id_full.png")
    obj_id_full = np.array(Image.open(obj_id_full_path)) if os.path.exists(obj_id_full_path) else None
    has_hybrid_pass = any(pm.get("mode") == "hybrid_nb3_pass2" for pm in pass_metrics)
    bc_lum = base_clean_rgb.astype(np.float32).mean(axis=-1)

    for fid, mask_name in overhang_specs:
        mezz_mask_path = os.path.join(wb_dir, "masks", mask_name)
        if not os.path.exists(mezz_mask_path):
            continue
        wb_mezz = np.array(Image.open(mezz_mask_path).convert("L")) > 127
        fixed_union = f_fixed_union.get(fid, np.zeros((gh, gw), dtype=bool))
        mezz_final = (
            (wb_mezz | (dilate_mask(wb_mezz, 1) & (bc_lum < 92.0)) | fixed_union)
            if is_painted
            else (wb_mezz | fixed_union)
        )
        f_rail_ids = {
            int(o["obj_id"])
            for o in occ_records
            if o.get("floor") == fid and o.get("kind") == "railing"
        }
        if f_rail_ids and has_hybrid_pass and obj_id_full is not None:
            rail_wb_only = np.isin(obj_id_full, list(f_rail_ids))
            mezz_final = (mezz_final & (~rail_wb_only)) | fixed_union
        ys, xs = np.where(mezz_final)
        if len(ys):
            x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
            m_rgba = np.zeros((y1 - y0 + 1, x1 - x0 + 1, 4), dtype=np.uint8)
            sub_m = mezz_final[y0:y1 + 1, x0:x1 + 1]
            m_rgba[sub_m, :3] = base_clean_rgb[y0:y1 + 1, x0:x1 + 1][sub_m]
            m_rgba[sub_m, 3] = 255
            out_fname = f"mezzanine_f{fid}.png"
            Image.fromarray(m_rgba, "RGBA").save(os.path.join(layers_dir, out_fname))
            ov_entry = {
                "floor": fid,
                "file": f"layers/{out_fname}",
                "x": x0,
                "y": y0,
                "w": x1 - x0 + 1,
                "h": y1 - y0 + 1,
                "pixel_count": int(sub_m.sum()),
            }
            overhangs.append(ov_entry)
            if fid == 1:
                mezz_layer = {
                    "file": ov_entry["file"],
                    "x": x0,
                    "y": y0,
                    "w": x1 - x0 + 1,
                    "h": y1 - y0 + 1,
                    "pixel_count": int(sub_m.sum()),
                }

    # 5) Copy BOTH full and prop-free base walkable masks into out/
    for fl in spatial["floors"]:
        for key in ("walkable_mask", "walkable_base_mask"):
            mname = fl.get(key)
            if not mname:
                continue
            src_w = os.path.join(wb_dir, "masks", mname)
            if os.path.exists(src_w):
                shutil.copy2(src_w, os.path.join(out_dir, mname))

    # 6) Export self-contained V2/V3 Scene-Pack runtime manifest
    runtime = {
        "schema_version": spatial.get("schema_version", "2.0"),
        "id": spatial["id"],
        "title": spatial["title"],
        "zh_title": spatial.get("zh_title", spatial["title"]),
        "theme": spatial.get("theme", "normal"),
        "theme_label": spatial.get("theme_label", "Normal"),
        "shape": spatial.get("shape", "rect"),
        "render_status": "painted" if is_painted else "whitebox_preview",
        "projection": spatial["projection"],
        "grid": spatial["grid"],
        "origin": spatial["origin"],
        "scale": spatial["scale"],
        "td_z": spatial["td_z"],
        "td_y": spatial["td_y"],
        "character_archetype": spatial["character_archetype"],
        "character_scale": float(spatial.get("character_scale", 1.0)),
        "default_zoom": float(spatial.get("default_zoom", 0.0)),
        "transparent_exterior": bool(spatial.get("transparent_exterior", False)),
        "backdrop_color": spatial.get("backdrop_color", "#12141a"),
        "player_radius": spatial["player_radius"],
        "interactables": spatial.get("interactables", []),
        "lights": spatial.get("lights", []),
        "master": "master_full.png",
        "base_clean": "base_clean.png",
        "mezzanine_f1": mezz_layer,
        "overhangs": overhangs,
        "floors": spatial["floors"],
        "world_bounds": spatial["world_bounds"],
        "world_grid_size": spatial["world_grid_size"],
        "stairs": spatial.get("stairs", []),
        "spawn": spatial["spawn"],
        "occluders": extracted_layers,
        "draggable_count": sum(1 for o in extracted_layers if o["draggable"]),
        "extraction_metrics": metrics,
    }
    with open(os.path.join(out_dir, "scene_runtime.json"), "w", encoding="utf-8") as f:
        json.dump(runtime, f, indent=2, ensure_ascii=False)

    if not quiet:
        print(f"[extract_nb3_scene V3] '{spatial['id']}' ({runtime['render_status']}, {len(spatial['floors'])}F) -> {len(extracted_layers)} layers ({runtime['draggable_count']} draggable, {len(overhangs)} overhangs), base_clean={metrics['base_clean']['mode']}")
    return runtime


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Extract V2 crisp scene pack with base_clean & draggable component layers")
    parser.add_argument("scene_dir", help="Path to scene project folder")
    parser.add_argument("--color-thresh", type=float, default=78.0)
    parser.add_argument("--whitebox-preview", action="store_true", help="Build playable whitebox pack when NB3 renders are not present yet")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    extract_scene(args.scene_dir, color_lock_thresh=args.color_thresh, whitebox_preview=args.whitebox_preview, quiet=args.quiet)
