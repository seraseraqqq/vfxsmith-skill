"""
NB3 Pixel Scene Craft V3 — True-Terrain Procedural 3D Architectural & Organic Whitebox Engine (CC0)
====================================================================================================
Reads any declarative 3D JSON blueprint (`scene.json`) and generates:
  1. `whitebox/ref2_full.png`          : Full semantic 3D terrain & architectural whitebox (all layers + atmospheric bg)
  2. `whitebox/ref2_base_clean.png`    : Prop-FREE terrain/architectural shell (draggable components omitted for clean inpainting!)
  3. `whitebox/ref2_occ_pass_<k>.png`  : Graph-colored non-overlapping foreground & movable prop cards on #FF00FF
  4. `whitebox/masks/mezzanine_f<id>.png`: Floor 1 / Floor 2 overhang masks (fixed decks + fixed railings, sans draggable props)
  5. `whitebox/masks/walkable_f<id>.png`      : Full default walkable grid (with props)
  6. `whitebox/masks/walkable_base_f<id>.png` : Base walkable grid (WITHOUT draggable props -> live drag collision!)
  7. `whitebox/masks/debug_spatial.png`       : Visual QC map of 1F/2F/3F floors, stairs/ramps/bridges, baselines, spawn & anchors
  8. `whitebox/spatial/scene_spatial.json`    : Complete V2/V3 runtime & draggable pack metadata

Supports BOTH projections (`iso` 2:1 isometric & `topdown` 3/4 oblique), 1/2/3-tier terrains,
arbitrary concave/organic polygons with cliff side-walls & polygon cutouts, rich stepped pixel backgrounds
(`ocean`, `clouds`, `stars`, `lava_abyss`, `canyon_mist`, `swamp_fog`, `neon_abyss`, `steam_void`),
stairs/ramps/arched & suspension bridges, arbitrary polygon liquids, waterfalls, ground paths/tracks,
and 35+ architectural, organic, nautical, sci-fi & fantasy draggable 3D prop primitives.
"""

import os
import sys
import json
import math
import argparse
import numpy as np
from PIL import Image, ImageDraw

# ---------------------------------------------------------------------------
# Architectural & Theme Drafting Palette (Low-saturation semantic 3-tone clay)
# ---------------------------------------------------------------------------
MATERIALS = {
    # Normal / Cozy
    "floor_wood":      ((208, 194, 174), (176, 160, 140), (148, 132, 114)),
    "floor_stone":     ((204, 202, 194), (174, 172, 164), (148, 146, 138)),
    "floor_tile":      ((214, 206, 188), (182, 174, 156), (154, 146, 130)),
    "floor_mezz":      ((196, 176, 150), (162, 142, 118), (132, 114, 92)),
    "floor_rug":       ((186, 154, 144), (160, 128, 118), (136, 108, 98)),
    "floor_grass":     ((158, 186, 138), (132, 160, 114), (106, 132, 92)),
    "wall_cream":      ((226, 222, 212), (196, 192, 182), (164, 160, 150)),
    "wall_stone":      ((188, 188, 192), (156, 158, 164), (128, 130, 136)),
    "wall_timber":     ((174, 152, 130), (144, 122, 102), (116, 98, 80)),
    "window_glass":    ((210, 232, 240), (186, 216, 228), (164, 198, 214)),
    "window_frame":    ((134, 128, 122), (108, 102, 96),  (86, 82, 76)),
    "wood_stair":      ((194, 170, 144), (162, 138, 114), (132, 110, 88)),
    "wood_shelf":      ((182, 152, 124), (148, 120, 96),  (118, 94, 72)),
    "wood_dark":       ((148, 124, 102), (118, 96, 78),   (92, 74, 60)),
    "wood_furniture":  ((190, 164, 136), (158, 132, 106), (128, 104, 82)),
    "book_band":       ((164, 134, 124), (136, 112, 108), (112, 94, 94)),
    "rail_teal":       ((144, 184, 180), (112, 152, 148), (88, 124, 122)),
    "rail_wood":       ((176, 146, 116), (144, 116, 88),  (116, 92, 68)),
    "rail_iron":       ((126, 132, 142), (98, 104, 114),  (76, 80, 90)),
    "stone_pillar":    ((194, 192, 186), (164, 162, 156), (134, 132, 126)),
    "stone_hearth":    ((166, 160, 156), (138, 132, 128), (112, 106, 104)),
    "hearth_glow":     ((238, 196, 136), (222, 168, 104), (196, 138, 82)),
    "foliage_light":   ((156, 192, 142), (126, 162, 114), (98, 132, 88)),
    "foliage_mid":     ((134, 174, 124), (108, 146, 98),  (84, 118, 76)),
    "foliage_dark":    ((108, 148, 102), (86, 122, 82),   (66, 98, 64)),
    "tree_trunk":      ((144, 120, 98),  (118, 96, 76),   (94, 76, 58)),
    "planter":         ((186, 174, 158), (156, 144, 128), (128, 116, 102)),
    "cushion":         ((196, 166, 148), (168, 138, 120), (142, 114, 98)),
    "barrel":          ((164, 136, 108), (134, 108, 84),  (108, 84, 64)),
    # Ruins & Desert
    "wall_ruin":       ((176, 172, 162), (146, 142, 132), (118, 114, 106)),
    "moss_stone":      ((156, 168, 146), (128, 140, 118), (102, 114, 94)),
    "sand_floor":      ((222, 204, 166), (194, 174, 136), (164, 146, 110)),
    "sandstone":       ((212, 188, 148), (182, 158, 120), (152, 130, 96)),
    "water_shallow":   ((138, 190, 204), (116, 168, 184), (94, 144, 162)),
    "water_deep":      ((92, 142, 168),  (74, 120, 146),  (58, 98, 124)),
    "wood_plank_old":  ((162, 142, 122), (134, 116, 98),  (108, 92, 76)),
    # Dark / Gothic
    "wall_gothic":     ((126, 124, 138), (98, 96, 112),   (76, 74, 88)),
    "floor_obsidian":  ((114, 116, 128), (88, 90, 102),   (68, 70, 82)),
    "carpet_crimson":  ((168, 94, 98),   (138, 72, 76),   (112, 54, 58)),
    "bone_ivory":      ((216, 210, 194), (186, 180, 164), (156, 150, 136)),
    "iron_cage":       ((108, 112, 122), (84, 88, 98),    (64, 68, 76)),
    "swamp_water":     ((98, 134, 110),  (78, 112, 90),   (60, 90, 72)),
    "swamp_glow":      ((148, 212, 156), (120, 184, 128), (94, 154, 102)),
    # Sacred / Celestial
    "marble_white":    ((234, 232, 228), (206, 204, 200), (178, 176, 174)),
    "marble_gold":     ((226, 204, 148), (196, 172, 116), (166, 142, 88)),
    "sky_bridge":      ((198, 222, 238), (168, 196, 216), (140, 170, 194)),
    "crystal_cyan":    ((148, 216, 228), (116, 188, 204), (88, 158, 176)),
    "crystal_gold":    ((238, 212, 138), (212, 182, 106), (182, 150, 78)),
    "sacred_foliage":  ((174, 214, 164), (144, 186, 136), (116, 158, 110)),
    # Sci-Fi / Cyberpunk
    "metal_deck":      ((152, 162, 174), (124, 134, 146), (98, 108, 120)),
    "wall_scifi":      ((178, 186, 196), (148, 156, 168), (120, 128, 140)),
    "glass_cyber":     ((156, 212, 228), (126, 184, 202), (98, 154, 174)),
    "neon_cyan":       ((126, 224, 234), (94, 194, 206),  (68, 162, 176)),
    "neon_amber":      ((238, 184, 114), (212, 154, 86),  (182, 126, 64)),
    "console_dark":    ((118, 128, 144), (92, 102, 118),  (70, 78, 92)),
    "cryo_green":      ((142, 222, 178), (112, 192, 148), (86, 160, 120)),
    "concrete_wet":    ((136, 140, 150), (108, 112, 122), (84, 88, 98)),
    # Elemental / Signature
    "lava_glow":       ((240, 146, 86),  (214, 116, 62),  (182, 88, 44)),
    "basalt_dark":     ((112, 108, 114), (86, 82, 88),    (66, 62, 68)),
    "ice_floor":       ((202, 228, 240), (172, 204, 222), (142, 178, 200)),
    "ice_crystal":     ((176, 224, 242), (144, 196, 220), (114, 168, 196)),
    "brass_gear":      ((208, 178, 124), (178, 148, 96),  (148, 120, 74)),
    "mushroom_cap":    ((146, 196, 214), (116, 166, 186), (90, 138, 158)),
    "mushroom_stem":   ((212, 206, 196), (182, 176, 166), (154, 148, 138)),
    "void_bg":         ((32, 34, 42),    (32, 34, 42),    (32, 34, 42)),
    # V3 True-Terrain Outdoor, Organic, Nautical & Sci-Fi Palette
    "grass_lush":      ((138, 194, 114), (108, 162, 88),  (82, 130, 68)),
    "grass_dark":      ((102, 148, 92),  (78, 120, 72),   (58, 94, 54)),
    "dirt_trail":      ((186, 156, 120), (156, 128, 94),  (126, 102, 74)),
    "cliff_rock":      ((150, 146, 140), (120, 116, 112), (92, 88, 86)),
    "cliff_moss":      ((124, 146, 116), (96, 118, 90),   (72, 92, 68)),
    "water_ocean":     ((76, 138, 178),  (58, 114, 154),  (44, 92, 128)),
    "water_fall":      ((168, 224, 238), (130, 196, 216), (96, 164, 190)),
    "sand_dune":       ((232, 210, 164), (204, 180, 134), (174, 150, 108)),
    "snow_white":      ((238, 244, 250), (212, 224, 236), (182, 198, 216)),
    "snow_shadow":     ((186, 206, 226), (156, 178, 204), (128, 152, 180)),
    "sakura_pink":     ((238, 176, 196), (214, 144, 168), (184, 114, 140)),
    "sakura_light":    ((248, 208, 222), (228, 180, 198), (202, 150, 172)),
    "pine_dark":       ((78, 122, 94),   (58, 96, 74),    (42, 74, 56)),
    "pine_mid":        ((102, 148, 112), (78, 120, 88),   (58, 94, 68)),
    "bark_dead":       ((116, 102, 94),  (90, 78, 72),    (68, 58, 54)),
    "ship_wood":       ((166, 132, 98),  (136, 104, 74),  (108, 80, 56)),
    "sail_cream":      ((236, 228, 210), (208, 198, 178), (180, 170, 150)),
    "canvas_tent":     ((222, 204, 174), (192, 172, 142), (162, 142, 114)),
    "torii_red":       ((212, 86, 74),   (180, 64, 56),   (146, 48, 42)),
    "alien_purple":    ((156, 112, 184), (126, 86, 154),  (98, 64, 124)),
    "alien_glow":      ((148, 134, 244), (122, 110, 214), (96, 86, 182)),
    "rail_steel":      ((176, 186, 198), (144, 154, 168), (114, 124, 138)),
    "holo_cyan":       ((138, 234, 246), (102, 206, 224), (74, 174, 196)),
    "cloud_white":     ((244, 244, 248), (220, 224, 234), (192, 200, 214)),
    "gold_trim":       ((236, 202, 118), (208, 172, 88),  (176, 140, 66)),
    "copper_pipe":     ((204, 134, 96),  (174, 106, 72),  (142, 82, 54)),
    "blood_red":       ((164, 54, 62),   (132, 38, 46),   (100, 26, 34)),
    "spider_silk":     ((218, 222, 226), (188, 194, 200), (158, 166, 174)),
    "neon_magenta":    ((226, 114, 196), (194, 84, 166),  (158, 60, 134)),
}

OUTLINE_RGB = np.array([34, 32, 36], dtype=np.uint8)
MAGENTA_RGB = np.array([255, 0, 255], dtype=np.uint8)


def get_mat(name):
    return MATERIALS.get(name, MATERIALS["wood_furniture"])


# ---------------------------------------------------------------------------
# V3 Stepped Pixel-Art Atmospheric Background Renderer (drawn BEFORE 3D Z-buffer)
# ---------------------------------------------------------------------------
def _stepped_vgrad(h, w, stops, bands=10):
    """Crisp quantized horizontal pixel gradient bands (zero blurry dither)."""
    ys = np.arange(h, dtype=np.float32) / max(1.0, float(h - 1))
    q = np.floor(ys * bands) / max(1.0, float(bands - 1))
    q = np.clip(q, 0.0, 1.0)
    col = np.zeros((h, 3), dtype=np.float32)
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        m = (q >= t0) & (q <= t1 + 1e-5)
        if np.any(m):
            u = np.clip((q[m] - t0) / max(1e-5, t1 - t0), 0.0, 1.0)[:, None]
            col[m] = np.array(c0, dtype=np.float32) * (1.0 - u) + np.array(c1, dtype=np.float32) * u
    img = np.broadcast_to(np.clip(np.round(col), 0, 255).astype(np.uint8)[:, None, :], (h, w, 3)).copy()
    return img


def render_background(width, height, bg_rgb=(32, 34, 42), bg_style=None):
    """Renders crisp stepped pixel backgrounds for V3 outdoor/void terrains; flat bg_rgb if bg_style is None."""
    w, h = int(width), int(height)
    flat = np.broadcast_to(np.array(bg_rgb, dtype=np.uint8), (h, w, 3)).copy()
    if not bg_style:
        return flat
    style = str(bg_style).strip().lower()
    rng = np.random.default_rng(1337)
    yy, xx = np.indices((h, w), dtype=np.float32)

    if style == "cutaway_clean":
        # Pure flat matte warm studio paper — ZERO fake sky/clouds!
        # Paired with `transparent_exterior: true` in extract_nb3_scene.py to export pure RGBA cutout!
        return np.broadcast_to(np.array(bg_rgb if bg_rgb != (32, 34, 42) else (242, 235, 220), dtype=np.uint8), (h, w, 3)).copy()

    if style == "ocean":
        img = _stepped_vgrad(h, w, [
            (0.0, (46, 94, 132)),
            (0.18, (30, 68, 102)),
            (0.55, (22, 54, 84)),
            (1.0, (16, 40, 66)),
        ], bands=9)
        # Subtle horizon shimmer strip
        hy = max(4, int(h * 0.08))
        img[hy:hy + 2, :] = (64, 114, 148)
        # Crisp stepped horizontal pixel wave highlights
        n_waves = max(90, (w * h) // 1600)
        for _ in range(n_waves):
            wy = int(rng.integers(hy + 4, h - 3))
            t = wy / float(h)
            wlen = int(rng.integers(5, int(12 + 12 * t)))
            wx = int(rng.integers(0, max(1, w - wlen)))
            c = (118, 174, 198) if rng.random() < 0.22 else (52, 100, 134)
            img[wy, wx:wx + wlen] = c
            if wlen > 11 and wy + 1 < h and rng.random() < 0.45:
                img[wy + 1, wx + 2:wx + wlen - 2] = (38, 80, 114)
        return img

    if style == "clouds":
        img = _stepped_vgrad(h, w, [
            (0.0, (68, 132, 202)),
            (0.45, (108, 170, 224)),
            (0.80, (158, 204, 234)),
            (1.0, (194, 222, 238)),
        ], bands=10)
        # Three parallax tiers of crisp pixelated white-gold cloud banks
        tiers = [
            # (base_y_frac, puff_count, rx_range, ry_range, lit_col, mid_col, shd_col)
            (0.24, 14, (22, 46), (8, 16), (242, 242, 246), (222, 230, 240), (192, 210, 228)),
            (0.68, 18, (28, 58), (12, 22), (248, 242, 228), (232, 232, 236), (190, 206, 224)),
            (0.88, 20, (34, 70), (14, 26), (250, 244, 226), (238, 236, 234), (200, 214, 230)),
        ]
        for y_frac, count, rx_r, ry_r, lit_c, mid_c, shd_c in tiers:
            bank_y = int(h * y_frac)
            mask = np.zeros((h, w), dtype=bool)
            lit = np.zeros((h, w), dtype=bool)
            for k in range(count):
                cx = float(w) * (k + rng.uniform(-0.35, 0.35)) / max(1, count - 1)
                cy = bank_y + float(rng.uniform(-14.0, 14.0))
                rx = float(rng.uniform(*rx_r))
                ry = float(rng.uniform(*ry_r))
                # Snap to 2px grid for crisp retro pixel scallops
                qx = np.floor(xx / 2.0) * 2.0
                qy = np.floor(yy / 2.0) * 2.0
                e = ((qx - cx) / rx) ** 2 + ((qy - cy) / ry) ** 2
                mask |= (e <= 1.0)
                lit |= (e <= 1.0) & (qy < cy - ry * 0.25)
            if y_frac > 0.75:
                mask |= (yy >= bank_y + 10)
            shd = mask & (yy > bank_y + 4) & (~lit)
            img[mask] = mid_c
            img[shd] = shd_c
            img[lit] = lit_c
        return img

    if style == "stars":
        img = _stepped_vgrad(h, w, [
            (0.0, (10, 12, 24)),
            (0.45, (16, 18, 36)),
            (0.75, (20, 20, 42)),
            (1.0, (12, 14, 28)),
        ], bands=8)
        # Faint diagonal stepped cosmic nebula band
        qx = np.floor(xx / 3.0) * 3.0
        qy = np.floor(yy / 3.0) * 3.0
        band_y = 0.62 * h - 0.32 * qx + 18.0 * np.sin(qx * 0.018) + 9.0 * np.cos(qx * 0.041)
        dist = np.abs(qy - band_y)
        img[dist < 44.0] = (24, 24, 52)
        img[dist < 24.0] = (32, 30, 64)
        img[(dist < 14.0) & ((np.sin(qx * 0.03 + qy * 0.02) > 0.1))] = (26, 42, 68)
        # Crisp 1x1 pixel stars + occasional 3px cross sparkles
        star_cols = [(228, 232, 246), (176, 214, 242), (236, 214, 166), (144, 154, 192)]
        n_stars = max(180, (w * h) // 1100)
        for _ in range(n_stars):
            sx = int(rng.integers(1, w - 1))
            sy = int(rng.integers(1, h - 1))
            sc = star_cols[int(rng.integers(0, len(star_cols)))]
            img[sy, sx] = sc
            if rng.random() < 0.08:
                dim = tuple(max(18, int(c * 0.55)) for c in sc)
                img[sy - 1, sx] = dim
                img[sy + 1, sx] = dim
                img[sy, sx - 1] = dim
                img[sy, sx + 1] = dim
        return img

    if style == "lava_abyss":
        img = _stepped_vgrad(h, w, [
            (0.0, (22, 16, 22)),
            (0.38, (36, 20, 22)),
            (0.72, (62, 26, 22)),
            (1.0, (94, 36, 22)),
        ], bands=9)
        # Distant dark basalt ridges
        ridge = 0.28 * h + 16.0 * np.sin(xx * 0.022) + 8.0 * np.cos(xx * 0.065)
        img[(yy >= np.floor(ridge / 2.0) * 2.0) & (yy < 0.52 * h)] = (30, 20, 24)
        # Glowing jagged magma fissures in lower volcanic abyss
        qx = np.floor(xx / 2.0) * 2.0
        qy = np.floor(yy / 2.0) * 2.0
        for f_off, freq, amp in ((0.64, 0.024, 14.0), (0.79, 0.031, 18.0), (0.91, 0.019, 11.0)):
            fy = f_off * h + amp * np.sin(qx * freq + f_off * 10.0) + 5.0 * np.cos(qx * freq * 2.7)
            d = np.abs(qy - fy)
            img[d < 5.5] = (148, 46, 24)
            img[d < 2.8] = (218, 108, 42)
            img[d < 1.2] = (246, 182, 88)
        # Rising ember pixels
        for _ in range(70):
            ex = int(rng.integers(0, w))
            ey = int(rng.integers(int(h * 0.15), h - 1))
            img[ey, ex] = (244, 166, 78) if rng.random() < 0.5 else (196, 82, 38)
        return img

    if style == "canyon_mist":
        img = _stepped_vgrad(h, w, [
            (0.0, (56, 64, 78)),
            (0.35, (82, 92, 106)),
            (0.70, (112, 122, 132)),
            (1.0, (68, 78, 90)),
        ], bands=10)
        # Distant stepped mesa/canyon silhouettes
        for y_base, amp, col in ((0.30, 24.0, (68, 76, 90)), (0.48, 18.0, (84, 94, 106))):
            qx = np.floor(xx / 6.0) * 6.0
            mesa = y_base * h + amp * np.round(np.sin(qx * 0.016 + y_base * 8.0) * 2.0) / 2.0
            img[yy >= mesa] = col
        # Layered horizontal drifting canyon mist bands
        for y_m, thick, col in ((0.56, 12, (124, 136, 146)), (0.72, 16, (138, 148, 158)), (0.86, 14, (116, 128, 138))):
            cy = int(h * y_m)
            wave = (np.floor(np.sin(xx * 0.02 + y_m * 15.0) * 3.0)).astype(np.int32)
            m = (yy >= cy + wave) & (yy < cy + thick + wave)
            img[m] = col
        return img

    if style == "swamp_fog":
        img = _stepped_vgrad(h, w, [
            (0.0, (24, 38, 36)),
            (0.35, (36, 54, 48)),
            (0.72, (52, 74, 62)),
            (1.0, (30, 46, 40)),
        ], bands=9)
        # Distant murky tree-line silhouette
        qx = np.floor(xx / 4.0) * 4.0
        treeline = 0.34 * h - 18.0 * np.abs(np.sin(qx * 0.038)) - 8.0 * np.sin(qx * 0.11)
        img[(yy >= treeline) & (yy < 0.56 * h)] = (32, 48, 42)
        # Drifting toxic green-slate mist strips
        for y_m, thick, col in ((0.52, 10, (64, 88, 72)), (0.68, 14, (78, 108, 86)), (0.84, 14, (60, 84, 68))):
            cy = int(h * y_m)
            wave = (np.floor(np.sin(xx * 0.025 + y_m * 12.0) * 4.0)).astype(np.int32)
            img[(yy >= cy + wave) & (yy < cy + thick + wave)] = col
        # Subtle glowing swamp spore specks
        for _ in range(55):
            sx = int(rng.integers(0, w))
            sy = int(rng.integers(int(h * 0.2), h - 2))
            img[sy, sx] = (138, 206, 142) if rng.random() < 0.45 else (96, 152, 108)
        return img

    if style == "neon_abyss":
        img = _stepped_vgrad(h, w, [
            (0.0, (14, 16, 30)),
            (0.45, (20, 22, 44)),
            (0.80, (26, 26, 54)),
            (1.0, (14, 16, 34)),
        ], bands=8)
        # Distant cyberpunk megastructures & vertical neon strips
        neon_cols = [(64, 162, 188), (168, 66, 138), (186, 126, 62)]
        x_cur = 0
        b_idx = 0
        while x_cur < w:
            bw = int(rng.integers(14, 38))
            bh = int(rng.integers(int(h * 0.35), int(h * 0.88)))
            bx1 = min(w, x_cur + bw)
            col = (26, 28, 52) if b_idx % 2 == 0 else (20, 24, 46)
            img[h - bh:h, x_cur:bx1] = col
            # Crisp vertical neon accent strip
            if rng.random() < 0.65 and bx1 - x_cur >= 8:
                nc = neon_cols[b_idx % len(neon_cols)]
                nx = x_cur + int(rng.integers(2, max(3, bx1 - x_cur - 2)))
                ny0 = h - bh + int(rng.integers(4, max(5, bh // 4)))
                ny1 = min(h - 4, ny0 + int(rng.integers(bh // 3, max(bh // 3 + 4, bh - 8))))
                img[ny0:ny1, nx:min(w, nx + 2)] = nc
            # Sparse horizontal pixel window rows
            for wy in range(h - bh + 6, h - 6, 6):
                if rng.random() < 0.45:
                    wx0 = x_cur + 3
                    wx1 = min(bx1 - 3, wx0 + int(rng.integers(3, max(4, (bx1 - x_cur) // 2))))
                    if wx1 > wx0:
                        img[wy, wx0:wx1:2] = (72, 92, 136)
            x_cur += bw + int(rng.integers(2, 10))
            b_idx += 1
        return img

    if style == "steam_void":
        img = _stepped_vgrad(h, w, [
            (0.0, (44, 34, 28)),
            (0.40, (68, 50, 36)),
            (0.75, (92, 68, 46)),
            (1.0, (58, 42, 30)),
        ], bands=9)
        # Faint distant silhouette clockwork gears
        qx = np.floor(xx / 2.0) * 2.0
        qy = np.floor(yy / 2.0) * 2.0
        for gx_f, gy_f, rad, teeth in ((0.14, 0.24, 52, 12), (0.86, 0.28, 64, 14), (0.12, 0.80, 44, 10), (0.88, 0.78, 56, 12)):
            gcx, gcy = gx_f * w, gy_f * h
            dx, dy = qx - gcx, qy - gcy
            dist = np.sqrt(dx * dx + dy * dy)
            ang = np.arctan2(dy, dx)
            tooth = (np.sin(ang * teeth) > 0.15) * 6.0
            rim = (dist <= rad + tooth) & (dist >= rad * 0.64)
            hub = dist <= rad * 0.26
            spokes = (dist < rad * 0.68) & (np.abs(np.sin(ang * 3.0)) < 0.18)
            img[rim | hub | spokes] = (82, 62, 44)
        # Layered warm amber-brass billowing steam puffs
        for sy_f, cnt, col in ((0.66, 14, (112, 86, 62)), (0.86, 16, (132, 106, 80))):
            for k in range(cnt):
                cx = float(w) * (k + rng.uniform(-0.3, 0.3)) / max(1, cnt - 1)
                cy = sy_f * h + float(rng.uniform(-14.0, 14.0))
                rx, ry = float(rng.uniform(22, 48)), float(rng.uniform(10, 20))
                img[((qx - cx) / rx) ** 2 + ((qy - cy) / ry) ** 2 <= 1.0] = col
        return img

    return flat


# ---------------------------------------------------------------------------
# V3 Arbitrary Simple Polygon Math (Ear-Clipping Triangulation + Ray-Casting)
# ---------------------------------------------------------------------------
def make_regular_poly(cx, cz, radius, sides=8, rot_deg=22.5):
    return [
        (cx + radius * math.cos(math.radians(rot_deg + 360.0 * i / sides)),
         cz + radius * math.sin(math.radians(rot_deg + 360.0 * i / sides)))
        for i in range(sides)
    ]


def resolve_poly_pts(poly):
    """Resolves {'pts': [...]}, regular {'cx','cz','r','sides','rot_deg'}, or raw [[x,z],...]."""
    if isinstance(poly, dict):
        if "pts" in poly:
            return [(float(p[0]), float(p[1])) for p in poly["pts"]]
        return make_regular_poly(
            float(poly["cx"]), float(poly["cz"]), float(poly["r"]),
            int(poly.get("sides", 8)), float(poly.get("rot_deg", 22.5))
        )
    return [(float(p[0]), float(p[1])) for p in poly]


def polygon_signed_area(pts):
    n = len(pts)
    if n < 3:
        return 0.0
    s = 0.0
    for i in range(n):
        x0, z0 = pts[i]
        x1, z1 = pts[(i + 1) % n]
        s += x0 * z1 - x1 * z0
    return 0.5 * s


def ensure_ccw(pts):
    """Cleans near-duplicate consecutive vertices and ensures positive signed area in XZ."""
    cleaned = []
    for p in pts:
        fp = (float(p[0]), float(p[1]))
        if not cleaned or math.hypot(fp[0] - cleaned[-1][0], fp[1] - cleaned[-1][1]) > 1e-5:
            cleaned.append(fp)
    if len(cleaned) >= 2 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-5:
        cleaned.pop()
    if len(cleaned) >= 3 and polygon_signed_area(cleaned) < 0.0:
        cleaned.reverse()
    return cleaned


def _point_in_tri_2d(p, a, b, c):
    px, pz = p
    ax, az = a
    bx, bz = b
    cx, cz = c
    c1 = (bx - ax) * (pz - az) - (bz - az) * (px - ax)
    c2 = (cx - bx) * (pz - bz) - (cz - bz) * (px - bx)
    c3 = (ax - cx) * (pz - cz) - (az - cz) * (px - cx)
    return (c1 >= -1e-6) and (c2 >= -1e-6) and (c3 >= -1e-6)


def ear_clip_triangulate(pts):
    """Triangulates ANY simple 2D polygon (convex OR concave: L/C/crescent/jagged islands!)."""
    verts = ensure_ccw(pts)
    n = len(verts)
    if n < 3:
        return []
    if n == 3:
        return [(verts[0], verts[1], verts[2])]

    tris = []
    idx = list(range(n))
    guard = 0
    max_iters = n * n * 2 + 16
    while len(idx) > 3 and guard < max_iters:
        guard += 1
        ear_found = False
        m = len(idx)
        for i in range(m):
            a = verts[idx[(i - 1) % m]]
            b = verts[idx[i]]
            c = verts[idx[(i + 1) % m]]
            cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if cross <= 1e-6:
                continue
            blocked = False
            for j in range(m):
                if j in ((i - 1) % m, i, (i + 1) % m):
                    continue
                if _point_in_tri_2d(verts[idx[j]], a, b, c):
                    blocked = True
                    break
            if not blocked:
                tris.append((a, b, c))
                idx.pop(i)
                ear_found = True
                break
        if not ear_found:
            # Relax collinear vertex or clip best remaining ear
            removed = False
            for i in range(m):
                a = verts[idx[(i - 1) % m]]
                b = verts[idx[i]]
                c = verts[idx[(i + 1) % m]]
                cross = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
                if abs(cross) <= 1e-5:
                    idx.pop(i)
                    removed = True
                    break
            if not removed:
                tris.append((verts[idx[0]], verts[idx[1]], verts[idx[2]]))
                idx.pop(1)
    if len(idx) == 3:
        tris.append((verts[idx[0]], verts[idx[1]], verts[idx[2]]))
    return tris


def points_in_poly_grid(gx, gz, pts):
    """Vectorized even-odd ray-casting for arbitrary convex OR concave simple polygons."""
    n = len(pts)
    inside = np.zeros(gx.shape, dtype=bool)
    if n < 3:
        return inside
    xs_p = [p[0] for p in pts]
    zs_p = [p[1] for p in pts]
    bb = (gx >= min(xs_p) - 1e-4) & (gx <= max(xs_p) + 1e-4) & (gz >= min(zs_p) - 1e-4) & (gz <= max(zs_p) + 1e-4)
    if not np.any(bb):
        return inside
    px, pz = gx[bb], gz[bb]
    c = np.zeros(px.shape, dtype=bool)
    j = n - 1
    for i in range(n):
        xi, zi = pts[i]
        xj, zj = pts[j]
        cond = ((zi > pz) != (zj > pz)) & (px < (xj - xi) * (pz - zi) / ((zj - zi) + 1e-12) + xi)
        c ^= cond
        j = i
    inside[bb] = c
    return inside


def point_in_poly(px, pz, pts):
    n = len(pts)
    if n < 3:
        return False
    c = False
    j = n - 1
    for i in range(n):
        xi, zi = pts[i]
        xj, zj = pts[j]
        if ((zi > pz) != (zj > pz)) and (px < (xj - xi) * (pz - zi) / ((zj - zi) + 1e-12) + xi):
            c = not c
        j = i
    return c


# ---------------------------------------------------------------------------
# Camera Projection
# ---------------------------------------------------------------------------
class CameraProjection:
    def __init__(self, kind, origin, scale=1.0):
        self.kind = kind  # "iso" | "topdown"
        self.ox = float(origin[0])
        self.oy = float(origin[1])
        self.s = float(scale)
        self.td_z = 0.60
        self.td_y = 0.80

    def project(self, wx, wy, wz):
        if self.kind == "iso":
            sx = self.ox + (wx - wz) * self.s
            sy = self.oy + (wx + wz) * 0.5 * self.s - wy * self.s
            depth = wx + wz + wy
            return sx, sy, depth
        sx = self.ox + wx * self.s
        sy = self.oy + wz * self.td_z * self.s - wy * self.td_y * self.s
        depth = wz * self.td_y + wy * self.td_z
        return sx, sy, depth

    def ground_sort_depth(self, wx, wz):
        return (wx + wz) if self.kind == "iso" else wz

    def view_xz(self):
        return (1.0, 1.0) if self.kind == "iso" else (0.0, 1.0)


# ---------------------------------------------------------------------------
# Vectorized 3D Z-Buffer Architectural & Terrain Rasterizer
# ---------------------------------------------------------------------------
class SceneZCanvas:
    def __init__(self, width, height, cam: CameraProjection, bg_rgb=(32, 34, 42), bg_style=None):
        self.w = int(width)
        self.h = int(height)
        self.cam = cam
        self.bg_rgb = np.array(bg_rgb, dtype=np.uint8)
        self.bg_style = bg_style
        self.bg_canvas = render_background(self.w, self.h, bg_rgb, bg_style)
        self.zbuf = np.full((self.h, self.w), -1e9, dtype=np.float32)
        self.objbuf = np.zeros((self.h, self.w), dtype=np.uint16)
        self.floorbuf = np.full((self.h, self.w), -1, dtype=np.int8)
        self.facebuf = np.zeros((self.h, self.w), dtype=np.uint8)
        self.cbuf = self.bg_canvas.copy()

    def draw_triangle(self, p0, p1, p2, rgb, obj_id, floor_id=0, face_id=1, z_bias=0.0, xz_mask_fn=None):
        x0, y0, z0 = self.cam.project(*p0)
        x1, y1, z1 = self.cam.project(*p1)
        x2, y2, z2 = self.cam.project(*p2)

        min_x = max(0, int(math.floor(min(x0, x1, x2))))
        max_x = min(self.w - 1, int(math.ceil(max(x0, x1, x2))))
        min_y = max(0, int(math.floor(min(y0, y1, y2))))
        max_y = min(self.h - 1, int(math.ceil(max(y0, y1, y2))))
        if min_x > max_x or min_y > max_y:
            return
        area = (x1 - x0) * (y2 - y0) - (y1 - y0) * (x2 - x0)
        if abs(area) < 1e-6:
            return

        xs = np.arange(min_x, max_x + 1, dtype=np.float32) + 0.5
        ys = np.arange(min_y, max_y + 1, dtype=np.float32) + 0.5
        px, py = np.meshgrid(xs, ys)

        w0 = ((x1 - px) * (y2 - py) - (y1 - py) * (x2 - px)) / area
        w1 = ((x2 - px) * (y0 - py) - (y2 - py) * (x0 - px)) / area
        w2 = 1.0 - w0 - w1

        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not np.any(inside):
            return

        if xz_mask_fn is not None:
            wx_in = w0[inside] * p0[0] + w1[inside] * p1[0] + w2[inside] * p2[0]
            wz_in = w0[inside] * p0[2] + w1[inside] * p1[2] + w2[inside] * p2[2]
            keep = xz_mask_fn(wx_in, wz_in)
            if not np.any(keep):
                return
            inside_idx = np.where(inside)
            inside = np.zeros_like(inside)
            inside[inside_idx[0][keep], inside_idx[1][keep]] = True

        z_val = w0 * z0 + w1 * z1 + w2 * z2 + z_bias
        sub_z = self.zbuf[min_y:max_y + 1, min_x:max_x + 1]
        upd = inside & (z_val >= sub_z - 1e-5)
        if np.any(upd):
            sub_z[upd] = z_val[upd]
            self.cbuf[min_y:max_y + 1, min_x:max_x + 1][upd] = rgb
            self.objbuf[min_y:max_y + 1, min_x:max_x + 1][upd] = obj_id
            self.floorbuf[min_y:max_y + 1, min_x:max_x + 1][upd] = floor_id
            self.facebuf[min_y:max_y + 1, min_x:max_x + 1][upd] = face_id

    def draw_quad(self, p0, p1, p2, p3, rgb, obj_id, floor_id=0, face_id=1, z_bias=0.0, xz_mask_fn=None):
        self.draw_triangle(p0, p1, p2, rgb, obj_id, floor_id, face_id, z_bias, xz_mask_fn=xz_mask_fn)
        self.draw_triangle(p0, p2, p3, rgb, obj_id, floor_id, face_id, z_bias, xz_mask_fn=xz_mask_fn)

    def draw_box(self, x0, y0, z0, x1, y1, z1, mat_name, obj_id, floor_id=0, z_bias=0.0, faces="all", side_material=None, xz_mask_fn=None):
        top_c, right_c, left_c = get_mat(mat_name)
        if side_material:
            _, right_c, left_c = get_mat(side_material)
        if faces == "all" or "top" in faces:
            self.draw_quad((x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1), top_c, obj_id, floor_id, 1, z_bias, xz_mask_fn=xz_mask_fn)
        if self.cam.kind == "iso":
            if faces == "all" or "right" in faces:
                self.draw_quad((x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1), right_c, obj_id, floor_id, 2, z_bias, xz_mask_fn=xz_mask_fn)
            if faces == "all" or "left" in faces:
                self.draw_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), left_c, obj_id, floor_id, 3, z_bias, xz_mask_fn=xz_mask_fn)
        else:
            if faces == "all" or "front" in faces or "left" in faces:
                self.draw_quad((x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1), right_c, obj_id, floor_id, 2, z_bias, xz_mask_fn=xz_mask_fn)

    def draw_prism_poly(self, poly_xz, y0, y1, mat_name, obj_id, floor_id=0, z_bias=0.0, side_material=None, xz_mask_fn=None, cull_back=True):
        """Extrudes ANY convex OR concave simple polygon [(x,z)...] from y0 to y1 with crisp cliff side-walls."""
        top_c, right_c, left_c = get_mat(mat_name)
        if side_material:
            _, right_c, left_c = get_mat(side_material)
        pts = ensure_ccw(poly_xz)
        n = len(pts)
        if n < 3:
            return
        for a, b, c in ear_clip_triangulate(pts):
            self.draw_triangle((a[0], y1, a[1]), (b[0], y1, b[1]), (c[0], y1, c[1]), top_c, obj_id, floor_id, 1, z_bias, xz_mask_fn=xz_mask_fn)
        if y1 - y0 <= 1e-4:
            return
        cam_x, cam_z = self.cam.view_xz()
        for i in range(n):
            a = pts[i]
            b = pts[(i + 1) % n]
            dx, dz = b[0] - a[0], b[1] - a[1]
            # For CCW in XZ, outward normal is (dz, -dx)
            onx, onz = dz, -dx
            if cull_back and (onx * cam_x + onz * cam_z <= 1e-5):
                continue
            if self.cam.kind == "iso":
                col = right_c if onx >= onz else left_c
                fid = 2 if onx >= onz else 3
            else:
                col = right_c if onx >= 0.25 * onz else left_c
                fid = 2 if col == right_c else 3
            self.draw_quad((a[0], y0, a[1]), (b[0], y0, b[1]), (b[0], y1, b[1]), (a[0], y1, a[1]), col, obj_id, floor_id, fid, z_bias, xz_mask_fn=xz_mask_fn)

    def draw_prism_quad_top(self, poly_xz, y0, y1, mat_name, obj_id, floor_id=0, z_bias=0.0):
        self.draw_prism_poly(poly_xz, y0, y1, mat_name, obj_id, floor_id, z_bias)

    def draw_tapered_poly(self, poly_bot, poly_top, y0, y1, mat_name, obj_id, floor_id=0, z_bias=0.0, side_material=None, draw_top=True):
        """Extrudes a matching N-gon ring from poly_bot@y0 to poly_top@y1 (flared ship hulls, faceted boulders, roofs)."""
        top_c, right_c, left_c = get_mat(mat_name)
        if side_material:
            _, right_c, left_c = get_mat(side_material)
        n = min(len(poly_bot), len(poly_top))
        if n < 3:
            return
        if polygon_signed_area(poly_bot) < 0.0:
            poly_bot = list(reversed(poly_bot))
            poly_top = list(reversed(poly_top))
        if draw_top:
            for a, b, c in ear_clip_triangulate(poly_top):
                self.draw_triangle((a[0], y1, a[1]), (b[0], y1, b[1]), (c[0], y1, c[1]), top_c, obj_id, floor_id, 1, z_bias)
        for i in range(n):
            ab, bb = poly_bot[i], poly_bot[(i + 1) % n]
            at, bt = poly_top[i], poly_top[(i + 1) % n]
            dx, dz = bb[0] - ab[0], bb[1] - ab[1]
            onx, onz = dz, -dx
            col = right_c if onx >= onz else left_c
            fid = 2 if onx >= onz else 3
            self.draw_quad((ab[0], y0, ab[1]), (bb[0], y0, bb[1]), (bt[0], y1, bt[1]), (at[0], y1, at[1]), col, obj_id, floor_id, fid, z_bias)

    def draw_limb(self, p0_3d, p1_3d, r0, r1, mat_name, obj_id, floor_id=0, steps=6, z_bias=0.0):
        """Sweeps a crisp 3D tapered prism along arbitrary 3D segment p0->p1 (branches, curved trunks, spars)."""
        top_c, right_c, left_c = get_mat(mat_name)
        x0, y0, z0 = p0_3d
        x1, y1, z1 = p1_3d
        vx, vy, vz = x1 - x0, y1 - y0, z1 - z0
        L = math.sqrt(vx * vx + vy * vy + vz * vz)
        if L < 1e-4:
            return
        tx, ty, tz = vx / L, vy / L, vz / L
        # Build orthonormal frame (u, w) perpendicular to t
        rx, ry, rz = (0.0, 1.0, 0.0) if abs(ty) < 0.85 else (1.0, 0.0, 0.0)
        ux, uy, uz = ty * rz - tz * ry, tz * rx - tx * rz, tx * ry - ty * rx
        ulen = math.sqrt(ux * ux + uy * uy + uz * uz) + 1e-8
        ux, uy, uz = ux / ulen, uy / ulen, uz / ulen
        wx, wy, wz = ty * uz - tz * uy, tz * ux - tx * uz, tx * uy - ty * ux
        ring0, ring1 = [], []
        for i in range(steps):
            ang = 2.0 * math.pi * i / steps
            ca, sa = math.cos(ang), math.sin(ang)
            nx, ny, nz = ca * ux + sa * wx, ca * uy + sa * wy, ca * uz + sa * wz
            ring0.append((x0 + r0 * nx, y0 + r0 * ny, z0 + r0 * nz))
            ring1.append((x1 + r1 * nx, y1 + r1 * ny, z1 + r1 * nz))
        for i in range(steps):
            a0, b0 = ring0[i], ring0[(i + 1) % steps]
            a1, b1 = ring1[i], ring1[(i + 1) % steps]
            ang_m = 2.0 * math.pi * (i + 0.5) / steps
            ca, sa = math.cos(ang_m), math.sin(ang_m)
            ny = ca * uy + sa * wy
            nx = ca * ux + sa * wx
            col = top_c if ny > 0.35 else (right_c if nx > -0.15 else left_c)
            fid = 1 if col == top_c else (2 if col == right_c else 3)
            self.draw_quad(a0, b0, b1, a1, col, obj_id, floor_id, fid, z_bias)
        if r1 > 0.25:
            for i in range(steps):
                self.draw_triangle(p1_3d, ring1[i], ring1[(i + 1) % steps], top_c, obj_id, floor_id, 1, z_bias)

    def draw_wheel(self, cx, cy, cz, radius, thickness, axis, mat_name, obj_id, floor_id=0, steps=8, z_bias=0.0):
        """Renders a crisp vertical wooden/iron wheel whose axle runs along `axis` ('x' or 'z')."""
        top_c, right_c, left_c = get_mat(mat_name)
        ht = thickness * 0.5
        pts_a, pts_b = [], []
        for i in range(steps):
            ang = 2.0 * math.pi * i / steps
            du, dv = radius * math.cos(ang), radius * math.sin(ang)
            if axis == "z":
                pts_a.append((cx + du, cy + dv, cz - ht))
                pts_b.append((cx + du, cy + dv, cz + ht))
            else:
                pts_a.append((cx - ht, cy + dv, cz + du))
                pts_b.append((cx + ht, cy + dv, cz + du))
        center_b = (cx, cy, cz + ht) if axis == "z" else (cx + ht, cy, cz)
        for i in range(steps):
            a0, a1 = pts_a[i], pts_a[(i + 1) % steps]
            b0, b1 = pts_b[i], pts_b[(i + 1) % steps]
            self.draw_triangle(center_b, b0, b1, right_c if axis == "x" else left_c, obj_id, floor_id, 2, z_bias)
            ang_m = 2.0 * math.pi * (i + 0.5) / steps
            col = top_c if math.sin(ang_m) > 0.3 else left_c
            self.draw_quad(a0, a1, b1, b0, col, obj_id, floor_id, 3, z_bias)

    def draw_ellipsoid(self, center, rx, ry, rz, mat_name, obj_id, floor_id=0, z_bias=0.0):
        top_c, mid_c, dark_c = get_mat(mat_name)
        cx, cy, cz = center
        sx0, sy0, d0 = self.cam.project(cx, cy, cz)
        rmax = (max(rx, ry, rz) * self.cam.s) * 1.45 + 2.0
        x0 = max(0, int(math.floor(sx0 - rmax)))
        x1 = min(self.w - 1, int(math.ceil(sx0 + rmax)))
        y0 = max(0, int(math.floor(sy0 - rmax)))
        y1 = min(self.h - 1, int(math.ceil(sy0 + rmax)))
        if x0 > x1 or y0 > y1:
            return

        if self.cam.kind == "iso":
            ux, uy, uz = 0.5 / self.cam.s, 0.0, -0.5 / self.cam.s
            vx, vy, vz = (1.0 / 3.0) / self.cam.s, (-2.0 / 3.0) / self.cam.s, (1.0 / 3.0) / self.cam.s
            ex, ey, ez = 1.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0
        else:
            ux, uy, uz = 1.0 / self.cam.s, 0.0, 0.0
            vx, vy, vz = 0.0, -self.cam.td_y / self.cam.s, self.cam.td_z / self.cam.s
            ex, ey, ez = 0.0, self.cam.td_z, self.cam.td_y

        xs = (np.arange(x0, x1 + 1, dtype=np.float32) + 0.5) - sx0
        ys = (np.arange(y0, y1 + 1, dtype=np.float32) + 0.5) - sy0
        dx_s, dy_s = np.meshgrid(xs, ys)
        ox = dx_s * ux + dy_s * vx
        oy = dx_s * uy + dy_s * vy
        oz = dx_s * uz + dy_s * vz

        irx2, iry2, irz2 = 1.0 / (rx * rx), 1.0 / (ry * ry), 1.0 / (rz * rz)
        A = ex * ex * irx2 + ey * ey * iry2 + ez * ez * irz2
        B = 2.0 * (ox * ex * irx2 + oy * ey * iry2 + oz * ez * irz2)
        C = ox * ox * irx2 + oy * oy * iry2 + oz * oz * irz2 - 1.0
        disc = B * B - 4.0 * A * C
        hit = disc >= 0.0
        if not np.any(hit):
            return

        t_hit = np.zeros_like(disc)
        t_hit[hit] = (-B[hit] + np.sqrt(disc[hit])) / (2.0 * A)
        z_hit = d0 + t_hit + z_bias
        sub_z = self.zbuf[y0:y1 + 1, x0:x1 + 1]
        upd = hit & (z_hit >= sub_z - 1e-5)
        if not np.any(upd):
            return

        hx = ox[upd] + t_hit[upd] * ex
        hy = oy[upd] + t_hit[upd] * ey
        hz = oz[upd] + t_hit[upd] * ez
        nx, ny, nz = hx * irx2, hy * iry2, hz * irz2
        nlen = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
        ndotl = (-0.25 * nx + 0.85 * ny + 0.30 * nz) / nlen
        cols = np.empty((nx.shape[0], 3), dtype=np.uint8)
        cols[:] = mid_c
        cols[ndotl > 0.45] = top_c
        cols[ndotl < 0.02] = dark_c

        sub_z[upd] = z_hit[upd]
        self.cbuf[y0:y1 + 1, x0:x1 + 1][upd] = cols
        self.objbuf[y0:y1 + 1, x0:x1 + 1][upd] = obj_id
        self.floorbuf[y0:y1 + 1, x0:x1 + 1][upd] = floor_id
        self.facebuf[y0:y1 + 1, x0:x1 + 1][upd] = 4

    def draw_cylinder(self, cx, y0, y1, cz, radius, mat_name, obj_id, floor_id=0, steps=12, z_bias=0.0):
        top_c, right_c, left_c = get_mat(mat_name)
        pts = [(cx + radius * math.cos(2 * math.pi * i / steps), cz + radius * math.sin(2 * math.pi * i / steps)) for i in range(steps)]
        for i in range(steps):
            a, b = pts[i], pts[(i + 1) % steps]
            self.draw_triangle((cx, y1, cz), (a[0], y1, a[1]), (b[0], y1, b[1]), top_c, obj_id, floor_id, 1, z_bias)
            ang_mid = 2.0 * math.pi * (i + 0.5) / steps
            col = right_c if math.cos(ang_mid) > -0.2 else left_c
            self.draw_quad((a[0], y0, a[1]), (b[0], y0, b[1]), (b[0], y1, b[1]), (a[0], y1, a[1]), col, obj_id, floor_id, 2 if col == right_c else 3, z_bias)

    def draw_cone_spire(self, cx, y0, y1, cz, r_bot, r_top, mat_name, obj_id, floor_id=0, steps=6, z_bias=0.0):
        top_c, right_c, left_c = get_mat(mat_name)
        pb = [(cx + r_bot * math.cos(2 * math.pi * i / steps), cz + r_bot * math.sin(2 * math.pi * i / steps)) for i in range(steps)]
        pt = [(cx + r_top * math.cos(2 * math.pi * i / steps), cz + r_top * math.sin(2 * math.pi * i / steps)) for i in range(steps)]
        for i in range(steps):
            a, b = pb[i], pb[(i + 1) % steps]
            at, bt = pt[i], pt[(i + 1) % steps]
            ang_mid = 2.0 * math.pi * (i + 0.5) / steps
            col = top_c if math.cos(ang_mid) > 0.35 else (right_c if math.cos(ang_mid) > -0.35 else left_c)
            self.draw_quad((a[0], y0, a[1]), (b[0], y0, b[1]), (bt[0], y1, bt[1]), (at[0], y1, at[1]), col, obj_id, floor_id, 2, z_bias)
            if r_top > 0.2:
                self.draw_triangle((cx, y1, cz), (at[0], y1, at[1]), (bt[0], y1, bt[1]), top_c, obj_id, floor_id, 1, z_bias)

    def add_crisp_outlines(self, bg_is_magenta=False):
        obj, z, face = self.objbuf, self.zbuf, self.facebuf
        out = self.cbuf.copy()
        obj_r, obj_l = np.roll(obj, -1, axis=1), np.roll(obj, 1, axis=1)
        obj_d, obj_u = np.roll(obj, -1, axis=0), np.roll(obj, 1, axis=0)
        z_r, z_l = np.roll(z, -1, axis=1), np.roll(z, 1, axis=1)
        z_d, z_u = np.roll(z, -1, axis=0), np.roll(z, 1, axis=0)
        face_r, face_d = np.roll(face, -1, axis=1), np.roll(face, -1, axis=0)

        valid = obj > 0
        sil = valid & ((obj_r == 0) | (obj_l == 0) | (obj_d == 0) | (obj_u == 0))
        diff_r = valid & (obj_r > 0) & (obj != obj_r) & (z > z_r + 1.5)
        diff_l = valid & (obj_l > 0) & (obj != obj_l) & (z > z_l + 1.5)
        diff_d = valid & (obj_d > 0) & (obj != obj_d) & (z > z_d + 1.5)
        diff_u = valid & (obj_u > 0) & (obj != obj_u) & (z > z_u + 1.5)
        crease = valid & (
            ((obj == obj_r) & (face != face_r) & (face > 0) & (face_r > 0)) |
            ((obj == obj_d) & (face != face_d) & (face > 0) & (face_d > 0))
        )
        out[crease] = np.clip(out[crease].astype(np.int16) - 34, 24, 255).astype(np.uint8)
        out[sil | diff_r | diff_l | diff_d | diff_u] = OUTLINE_RGB
        if bg_is_magenta:
            out[~valid] = MAGENTA_RGB
        else:
            out[~valid] = self.bg_canvas[~valid]
        return out


# ---------------------------------------------------------------------------
# Architectural, Terrain & Theme Primitive Renderers
# ---------------------------------------------------------------------------
def build_arc_segments(cx, cz, r_inner, r_outer, deg0, deg1, segments):
    quads = []
    for i in range(segments):
        a0 = math.radians(deg0 + (deg1 - deg0) * (i / segments))
        a1 = math.radians(deg0 + (deg1 - deg0) * ((i + 1) / segments))
        quads.append([
            (cx + r_inner * math.cos(a0), cz + r_inner * math.sin(a0)),
            (cx + r_outer * math.cos(a0), cz + r_outer * math.sin(a0)),
            (cx + r_outer * math.cos(a1), cz + r_outer * math.sin(a1)),
            (cx + r_inner * math.cos(a1), cz + r_inner * math.sin(a1)),
        ])
    return quads


def _in_rects_or_polys_vec(wx, wz, rects, polys):
    m = np.zeros(wx.shape, dtype=bool)
    for r in rects:
        m |= (wx >= r[0] - 1e-4) & (wx <= r[2] + 1e-4) & (wz >= r[1] - 1e-4) & (wz <= r[3] + 1e-4)
    for poly in polys:
        m |= points_in_poly_grid(wx, wz, poly)
    return m


def make_cutout_exclusion_fn(cut_rects, cut_polys):
    if not cut_rects and not cut_polys:
        return None
    def _mask(wx, wz):
        return ~_in_rects_or_polys_vec(wx, wz, cut_rects, cut_polys)
    return _mask


def render_floor_cutout_rims(canvas: SceneZCanvas, el):
    """Renders camera-facing inner cliff/rim walls inside floor cutouts & cutout_polys."""
    cut_rects = el.get("cutout_rects", [])
    cut_polys = el.get("cutout_polys", [])
    if not cut_rects and not cut_polys:
        return
    floor_rects = el.get("floor_rects", [])
    floor_polys = el.get("floor_polys", [])
    y0, y1 = el["y0"], el["y1"]
    oid = el["obj_id"]
    fid = el["floor"]
    _, side_r, side_l = get_mat(el.get("side_material") or el["material"])
    cam_x, cam_z = canvas.cam.view_xz()

    all_cuts = []
    for r in cut_rects:
        all_cuts.append([(float(r[0]), float(r[1])), (float(r[2]), float(r[1])), (float(r[2]), float(r[3])), (float(r[0]), float(r[3]))])
    for cp in cut_polys:
        all_cuts.append(ensure_ccw(cp))

    for ci, cpoly in enumerate(all_cuts):
        n = len(cpoly)
        if n < 3:
            continue
        other_cuts = [all_cuts[j] for j in range(len(all_cuts)) if j != ci]
        for i in range(n):
            a = cpoly[i]
            b = cpoly[(i + 1) % n]
            dx, dz = b[0] - a[0], b[1] - a[1]
            elen = math.hypot(dx, dz)
            if elen < 1e-4:
                continue
            # For CCW cutout poly in XZ, inward normal (pointing into hole) is (-dz, dx)
            unx, unz = -dz / elen, dx / elen
            if unx * cam_x + unz * cam_z <= 1e-4:
                continue
            if canvas.cam.kind == "iso":
                col = side_r if unx >= unz else side_l
                face_id = 2 if unx >= unz else 3
            else:
                col = side_r if unx >= -0.2 * unz else side_l
                face_id = 2 if col == side_r else 3

            def _rim_mask(wx, wz, _unx=unx, _unz=unz, _others=other_cuts):
                # Sample just outside the cutout edge into the solid floor rim
                sx = wx - _unx * 0.25
                sz = wz - _unz * 0.25
                keep = _in_rects_or_polys_vec(sx, sz, floor_rects, floor_polys)
                if _others and np.any(keep):
                    keep &= ~_in_rects_or_polys_vec(sx, sz, [], _others)
                return keep

            canvas.draw_quad(
                (a[0], y0, a[1]), (b[0], y0, b[1]), (b[0], y1, b[1]), (a[0], y1, a[1]),
                col, oid, fid, face_id, z_bias=-0.02, xz_mask_fn=_rim_mask
            )


def render_liquid(canvas: SceneZCanvas, el):
    """Renders rect, regular poly, or arbitrary concave pts liquids + optional ripples or subway rails."""
    liq = el["spec"]
    oid = el["obj_id"]
    mat = el["material"]
    ly = float(liq.get("y", -3.0))
    thick = float(liq.get("thickness", 4.0))
    if "poly" in el and el["poly"]:
        pts = el["poly"]
        canvas.draw_prism_poly(pts, ly - thick, ly, mat, oid, -1, cull_back=True)
        xs = [p[0] for p in pts]
        zs = [p[1] for p in pts]
        bx0, bz0, bx1, bz1 = min(xs), min(zs), max(xs), max(zs)
    else:
        bx0, bz0, bx1, bz1 = el["rect"]
        canvas.draw_box(bx0, ly - thick, bz0, bx1, ly, bz1, mat, oid, -1)
        pts = None

    style = str(liq.get("style", "")).lower()
    if style in ("rails", "tracks") or liq.get("tracks", False):
        # Recessed subway rail trench: sleepers + twin parallel steel rails
        along_x = (bx1 - bx0) >= (bz1 - bz0) if "axis" not in liq else (liq["axis"] == "x")
        if along_x:
            cz = 0.5 * (bz0 + bz1)
            gauge = min((bz1 - bz0) * 0.28, float(liq.get("gauge", 6.5)))
            step = max(5.0, float(liq.get("tie_step", 6.5)))
            u = bx0 + 2.0
            while u < bx1 - 2.0:
                canvas.draw_box(u - 0.9, ly, cz - gauge - 2.2, u + 0.9, ly + 0.7, cz + gauge + 2.2, "wood_dark", oid, -1, z_bias=0.15)
                u += step
            for off in (-gauge, gauge):
                canvas.draw_box(bx0, ly + 0.6, cz + off - 0.75, bx1, ly + 1.5, cz + off + 0.75, "rail_steel", oid, -1, z_bias=0.25)
        else:
            cx = 0.5 * (bx0 + bx1)
            gauge = min((bx1 - bx0) * 0.28, float(liq.get("gauge", 6.5)))
            step = max(5.0, float(liq.get("tie_step", 6.5)))
            u = bz0 + 2.0
            while u < bz1 - 2.0:
                canvas.draw_box(cx - gauge - 2.2, ly, u - 0.9, cx + gauge + 2.2, ly + 0.7, u + 0.9, "wood_dark", oid, -1, z_bias=0.15)
                u += step
            for off in (-gauge, gauge):
                canvas.draw_box(cx + off - 0.75, ly + 0.6, bz0, cx + off + 0.75, ly + 1.5, bz1, "rail_steel", oid, -1, z_bias=0.25)
    elif liq.get("ripples", False):
        # Crisp stepped pixel wave highlights across liquid surface
        hi_col = get_mat("water_fall" if "water" in mat else ("crystal_gold" if "lava" in mat else "swamp_glow"))[0]
        rng = np.random.default_rng(abs(hash(el["name"])) % 100000)
        n_rip = max(6, int((bx1 - bx0) * (bz1 - bz0) / 380.0))
        for _ in range(min(32, n_rip)):
            rx = float(rng.uniform(bx0 + 3.0, max(bx0 + 3.5, bx1 - 6.0)))
            rz = float(rng.uniform(bz0 + 2.0, max(bz0 + 2.5, bz1 - 2.0)))
            if pts is not None and not point_in_poly(rx + 2.0, rz, pts):
                continue
            rlen = float(rng.uniform(3.5, 8.5))
            canvas.draw_quad(
                (rx, ly + 0.15, rz), (rx + rlen, ly + 0.15, rz),
                (rx + rlen, ly + 0.15, rz + 1.0), (rx, ly + 0.15, rz + 1.0),
                hi_col, oid, -1, 1, z_bias=0.2
            )


def render_waterfall(canvas: SceneZCanvas, el):
    """Renders cascading vertical turquoise/white foam curtain + crest lip + splash pool band."""
    wf = el["spec"]
    oid = el["obj_id"]
    p0 = (float(wf["p0"][0]), float(wf["p0"][1]))
    p1 = (float(wf["p1"][0]), float(wf["p1"][1]))
    y_top = float(wf["y_top"])
    y_bot = float(wf["y_bot"])
    mat = wf.get("material", "water_fall")
    foam_mat = wf.get("foam_material", "cloud_white")
    top_c, mid_c, dark_c = get_mat(mat)
    foam_c = get_mat(foam_mat)[0]
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    wlen = math.hypot(dx, dz)
    if wlen < 0.5 or y_top <= y_bot:
        return
    # Extrude curtain slightly toward camera-facing normal
    nx, nz = dz / wlen, -dx / wlen
    cam_x, cam_z = canvas.cam.view_xz()
    if nx * cam_x + nz * cam_z < 0.0:
        nx, nz = -nx, -nz
    thick = float(wf.get("thickness", 1.8))
    b0 = (p0[0], p0[1])
    b1 = (p1[0], p1[1])
    f0 = (p0[0] + nx * thick, p0[1] + nz * thick)
    f1 = (p1[0] + nx * thick, p1[1] + nz * thick)

    # Top spilling water lip
    canvas.draw_quad((b0[0], y_top + 0.4, b0[1]), (b1[0], y_top + 0.4, b1[1]), (f1[0], y_top + 0.2, f1[1]), (f0[0], y_top + 0.2, f0[1]), top_c, oid, 0, 1, z_bias=0.25)
    # Main vertical cascading curtain
    canvas.draw_quad((f0[0], y_bot, f0[1]), (f1[0], y_bot, f1[1]), (f1[0], y_top + 0.2, f1[1]), (f0[0], y_top + 0.2, f0[1]), mid_c, oid, 0, 2, z_bias=0.28)
    # Side edges of curtain
    canvas.draw_quad((b0[0], y_bot, b0[1]), (f0[0], y_bot, f0[1]), (f0[0], y_top + 0.2, f0[1]), (b0[0], y_top + 0.4, b0[1]), dark_c, oid, 0, 3, z_bias=0.25)
    canvas.draw_quad((f1[0], y_bot, f1[1]), (b1[0], y_bot, b1[1]), (b1[0], y_top + 0.4, b1[1]), (f1[0], y_top + 0.2, f1[1]), dark_c, oid, 0, 3, z_bias=0.25)

    # Vertical cascading turquoise & bright white foam streaks
    n_stripes = max(3, int(round(wlen / 3.4)))
    for i in range(n_stripes):
        u0 = (i + 0.15) / float(n_stripes)
        u1 = (i + 0.55) / float(n_stripes)
        s0 = (f0[0] + dx * u0 + nx * 0.12, f0[1] + dz * u0 + nz * 0.12)
        s1 = (f0[0] + dx * u1 + nx * 0.12, f0[1] + dz * u1 + nz * 0.12)
        col = foam_c if (i % 2 == 0) else top_c
        h_drop = y_bot + (0.0 if i % 2 == 0 else (y_top - y_bot) * 0.14)
        canvas.draw_quad((s0[0], h_drop, s0[1]), (s1[0], h_drop, s1[1]), (s1[0], y_top + 0.1, s1[1]), (s0[0], y_top + 0.1, s0[1]), col, oid, 0, 2, z_bias=0.35)

    # Crest foam band
    crest_h = min(2.4, (y_top - y_bot) * 0.14)
    canvas.draw_quad((f0[0] + nx * 0.18, y_top - crest_h, f0[1] + nz * 0.18), (f1[0] + nx * 0.18, y_top - crest_h, f1[1] + nz * 0.18), (f1[0] + nx * 0.18, y_top + 0.35, f1[1] + nz * 0.18), (f0[0] + nx * 0.18, y_top + 0.35, f0[1] + nz * 0.18), foam_c, oid, 0, 1, z_bias=0.40)

    # Splash pool band & billowing foam puffs at bottom
    splash_r = float(wf.get("splash_radius", min(4.2, max(2.2, wlen * 0.16))))
    n_puffs = max(3, int(round(wlen / (splash_r * 1.4))))
    for i in range(n_puffs):
        u = (i + 0.5) / float(n_puffs)
        px = f0[0] + dx * u + nx * (splash_r * 0.45)
        pz = f0[1] + dz * u + nz * (splash_r * 0.45)
        pr = splash_r * (1.05 if i % 2 == 0 else 0.78)
        canvas.draw_ellipsoid((px, y_bot + pr * 0.38, pz), pr, pr * 0.55, pr, foam_mat if i % 2 == 0 else mat, oid, 0, z_bias=0.45)


def render_path(canvas: SceneZCanvas, el):
    """Renders non-colliding painted ground paths/tracks/rings/gear spokes on floor surface."""
    spec = el["spec"]
    oid = el["obj_id"]
    fid = el["floor"]
    fy = el["y"]
    mat = el["material"]
    style = str(spec.get("style", "flat")).lower()
    h = float(spec.get("height", 0.45))

    if style == "ring":
        cx, cz = float(spec["cx"]), float(spec["cz"])
        r_in, r_out = float(spec["r_inner"]), float(spec["r_outer"])
        segs = int(spec.get("segments", 20))
        deg0, deg1 = float(spec.get("deg0", 0.0)), float(spec.get("deg1", 360.0))
        for q in build_arc_segments(cx, cz, r_in, r_out, deg0, deg1, segs):
            canvas.draw_prism_poly(q, fy, fy + h, mat, oid, fid, z_bias=0.35, cull_back=False)
        return

    if style == "gear_spokes":
        cx, cz = float(spec["cx"]), float(spec["cz"])
        r_in, r_out = float(spec.get("r_inner", 6.0)), float(spec["r_outer"])
        spokes = int(spec.get("spokes", 6))
        sw = float(spec.get("spoke_width", 4.0)) * 0.5
        rot = float(spec.get("rot_deg", 0.0))
        canvas.draw_cylinder(cx, fy, fy + h + 0.4, cz, r_in, mat, oid, fid, steps=12, z_bias=0.38)
        for i in range(spokes):
            ang = math.radians(rot + 360.0 * i / spokes)
            ca, sa = math.cos(ang), math.sin(ang)
            nx, nz = -sa * sw, ca * sw
            p0 = (cx + ca * r_in * 0.7, cz + sa * r_in * 0.7)
            p1 = (cx + ca * r_out, cz + sa * r_out)
            q = [(p0[0] - nx, p0[1] - nz), (p0[0] + nx, p0[1] + nz), (p1[0] + nx, p1[1] + nz), (p1[0] - nx, p1[1] - nz)]
            canvas.draw_prism_poly(q, fy, fy + h, mat, oid, fid, z_bias=0.36, cull_back=False)
        return

    if "polyline" in spec:
        pts = [(float(p[0]), float(p[1])) for p in spec["polyline"]]
        half_w = float(spec.get("width", 8.0)) * 0.5
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            dx, dz = b[0] - a[0], b[1] - a[1]
            L = math.hypot(dx, dz)
            if L < 0.2:
                continue
            nx, nz = -dz / L * half_w, dx / L * half_w
            q = [(a[0] - nx, a[1] - nz), (a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz), (b[0] - nx, b[1] - nz)]
            canvas.draw_prism_poly(q, fy, fy + h, mat, oid, fid, z_bias=0.35, cull_back=False)
            if i > 0:
                canvas.draw_cylinder(a[0], fy, fy + h, a[1], half_w, mat, oid, fid, steps=8, z_bias=0.35)
        if style in ("rails", "tracks") and len(pts) >= 2:
            gauge = half_w * 0.58
            for i in range(len(pts) - 1):
                a, b = pts[i], pts[i + 1]
                dx, dz = b[0] - a[0], b[1] - a[1]
                L = math.hypot(dx, dz)
                if L < 0.5:
                    continue
                ux, uz = dx / L, dz / L
                nx, nz = -uz, ux
                for side in (-gauge, gauge):
                    r0 = (a[0] + nx * side, a[1] + nz * side)
                    r1 = (b[0] + nx * side, b[1] + nz * side)
                    q = [(r0[0] - nx * 0.7, r0[1] - nz * 0.7), (r0[0] + nx * 0.7, r0[1] + nz * 0.7),
                         (r1[0] + nx * 0.7, r1[1] + nz * 0.7), (r1[0] - nx * 0.7, r1[1] - nz * 0.7)]
                    canvas.draw_prism_poly(q, fy + h, fy + h + 0.8, "rail_steel", oid, fid, z_bias=0.45, cull_back=False)
        return

    if "poly" in el and el["poly"]:
        canvas.draw_prism_poly(el["poly"], fy, fy + h, mat, oid, fid, z_bias=0.35, cull_back=False)
        return

    if "rect" in spec:
        rx0, rz0, rx1, rz1 = spec["rect"]
        canvas.draw_box(rx0, fy, rz0, rx1, fy + h, rz1, mat, oid, fid, z_bias=0.35)
        if style in ("rails", "tracks"):
            along_x = (rx1 - rx0) >= (rz1 - rz0) if "axis" not in spec else (spec["axis"] == "x")
            if along_x:
                cz = 0.5 * (rz0 + rz1)
                g = min((rz1 - rz0) * 0.3, float(spec.get("gauge", 6.0)))
                u = rx0 + 2.0
                while u < rx1 - 2.0:
                    canvas.draw_box(u - 0.8, fy + h, cz - g - 1.8, u + 0.8, fy + h + 0.5, cz + g + 1.8, "wood_dark", oid, fid, z_bias=0.4)
                    u += 6.0
                for off in (-g, g):
                    canvas.draw_box(rx0, fy + h + 0.4, cz + off - 0.65, rx1, fy + h + 1.2, cz + off + 0.65, "rail_steel", oid, fid, z_bias=0.46)
            else:
                cx = 0.5 * (rx0 + rx1)
                g = min((rx1 - rx0) * 0.3, float(spec.get("gauge", 6.0)))
                u = rz0 + 2.0
                while u < rz1 - 2.0:
                    canvas.draw_box(cx - g - 1.8, fy + h, u - 0.8, cx + g + 1.8, fy + h + 0.5, u + 0.8, "wood_dark", oid, fid, z_bias=0.4)
                    u += 6.0
                for off in (-g, g):
                    canvas.draw_box(cx + off - 0.65, fy + h + 0.4, rz0, cx + off + 0.65, fy + h + 1.2, rz1, "rail_steel", oid, fid, z_bias=0.46)


def render_wall_with_windows(canvas: SceneZCanvas, wall, obj_id):
    x0, y0, z0, x1, y1, z1 = wall["box"]
    mat = wall.get("material", "wall_cream")
    floor_id = wall.get("floor", 0)
    along_x = (x1 - x0) >= (z1 - z0)

    # Ruined jagged wall segments (optional broken wall profile!)
    jagged = wall.get("broken_segments")
    if jagged:
        # list of [u0, u1, top_y] along wall axis
        for u0, u1, ty in jagged:
            if along_x:
                canvas.draw_box(u0, y0, z0, u1, ty, z1, mat, obj_id, floor_id)
            else:
                canvas.draw_box(x0, y0, u0, x1, ty, u1, mat, obj_id, floor_id)
    else:
        canvas.draw_box(x0, y0, z0, x1, y1, z1, mat, obj_id, floor_id)

    windows = wall.get("windows", [])
    if not windows:
        return
    frame_mat = wall.get("frame_material", "window_frame")
    glass_mat = wall.get("glass_material", "window_glass")
    for win in windows:
        u0, u1 = win["u0"], win["u1"]
        wy0, wy1 = win["y0"], win["y1"]
        is_arch = win.get("arch", False)
        cols, rows = win.get("mullions", [2, 3])
        if along_x:
            zf = z1 + 0.05
            canvas.draw_box(u0 - 1.5, wy0 - 1.5, z1 - 0.8, u1 + 1.5, wy1 + 1.5, zf, frame_mat, obj_id, floor_id, z_bias=0.3)
            arch_h = (u1 - u0) * 0.38 if is_arch else 0.0
            rect_top = wy1 - arch_h
            canvas.draw_box(u0, wy0, z1 - 0.4, u1, rect_top, zf + 0.1, glass_mat, obj_id, floor_id, z_bias=0.6)
            if is_arch:
                uc, ur = 0.5 * (u0 + u1), 0.5 * (u1 - u0)
                for k in range(6):
                    a0, a1 = math.pi * (k / 6.0), math.pi * ((k + 1) / 6.0)
                    canvas.draw_triangle((uc, rect_top, zf + 0.15), (uc - ur * math.cos(a0), rect_top + arch_h * math.sin(a0), zf + 0.15), (uc - ur * math.cos(a1), rect_top + arch_h * math.sin(a1), zf + 0.15), get_mat(glass_mat)[0], obj_id, floor_id, 2, 0.65)
            for c in range(1, cols):
                mu = u0 + (u1 - u0) * (c / cols)
                canvas.draw_box(mu - 0.7, wy0, z1 - 0.2, mu + 0.7, wy1 - (arch_h * 0.25 if is_arch else 0), zf + 0.25, frame_mat, obj_id, floor_id, z_bias=0.9)
            for r in range(1, rows):
                my = wy0 + (rect_top - wy0) * (r / rows)
                canvas.draw_box(u0, my - 0.7, z1 - 0.2, u1, my + 0.7, zf + 0.25, frame_mat, obj_id, floor_id, z_bias=0.9)
        else:
            xf = x1 + 0.05
            canvas.draw_box(x1 - 0.8, wy0 - 1.5, u0 - 1.5, xf, wy1 + 1.5, u1 + 1.5, frame_mat, obj_id, floor_id, z_bias=0.3)
            arch_h = (u1 - u0) * 0.38 if is_arch else 0.0
            rect_top = wy1 - arch_h
            canvas.draw_box(x1 - 0.4, wy0, u0, xf + 0.1, rect_top, u1, glass_mat, obj_id, floor_id, z_bias=0.6)
            if is_arch:
                uc, ur = 0.5 * (u0 + u1), 0.5 * (u1 - u0)
                for k in range(6):
                    a0, a1 = math.pi * (k / 6.0), math.pi * ((k + 1) / 6.0)
                    canvas.draw_triangle((xf + 0.15, rect_top, uc), (xf + 0.15, rect_top + arch_h * math.sin(a0), uc - ur * math.cos(a0)), (xf + 0.15, rect_top + arch_h * math.sin(a1), uc - ur * math.cos(a1)), get_mat(glass_mat)[1], obj_id, floor_id, 2, 0.65)
            for c in range(1, cols):
                mu = u0 + (u1 - u0) * (c / cols)
                canvas.draw_box(x1 - 0.2, wy0, mu - 0.7, xf + 0.25, wy1 - (arch_h * 0.25 if is_arch else 0), mu + 0.7, frame_mat, obj_id, floor_id, z_bias=0.9)
            for r in range(1, rows):
                my = wy0 + (rect_top - wy0) * (r / rows)
                canvas.draw_box(x1 - 0.2, my - 0.7, u0, xf + 0.25, my + 0.7, u1, frame_mat, obj_id, floor_id, z_bias=0.9)


def render_railing_segment(canvas: SceneZCanvas, p0, p1, y_base, height, thickness, mat_name, obj_id, floor_id=1, spindle_step=5.0, z_bias=0.0):
    dx, dz = p1[0] - p0[0], p1[1] - p0[1]
    length = math.hypot(dx, dz)
    if length < 0.5:
        return
    nx, nz = -dz / length * (thickness * 0.5), dx / length * (thickness * 0.5)
    q = [(p0[0] - nx, p0[1] - nz), (p0[0] + nx, p0[1] + nz), (p1[0] + nx, p1[1] + nz), (p1[0] - nx, p1[1] - nz)]
    canvas.draw_prism_poly(q, y_base, y_base + 2.2, mat_name, obj_id, floor_id, z_bias=z_bias)
    canvas.draw_prism_poly(q, y_base + height - 2.4, y_base + height, mat_name, obj_id, floor_id, z_bias=z_bias + 0.1)
    n_posts = max(2, int(round(length / spindle_step)) + 1)
    post_r = max(0.85, thickness * 0.45)
    for i in range(n_posts):
        u = i / float(n_posts - 1)
        px, pz = p0[0] + dx * u, p0[1] + dz * u
        pr = post_r * 1.25 if (i == 0 or i == n_posts - 1) else post_r * 0.85
        canvas.draw_box(px - pr, y_base + 1.8, pz - pr, px + pr, y_base + height - 1.8, pz + pr, mat_name, obj_id, floor_id, z_bias=z_bias + 0.05)


def render_sloped_handrail(canvas: SceneZCanvas, p0_3d, p1_3d, height, thickness, mat_name, obj_id, floor_id=0, spindle_step=5.5, z_bias=0.2, camber=0.0):
    x0, y0, z0 = p0_3d
    x1, y1, z1 = p1_3d
    dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
    horiz_len = math.hypot(dx, dz)
    if horiz_len < 0.5:
        return
    nx, nz = -dz / horiz_len * (thickness * 0.5), dx / horiz_len * (thickness * 0.5)
    top_c, right_c, left_c = get_mat(mat_name)
    segs = 8 if abs(camber) > 0.2 else 1
    for s in range(segs):
        u0, u1 = s / float(segs), (s + 1) / float(segs)
        sx0, sy0, sz0 = x0 + dx * u0, y0 + dy * u0 + camber * math.sin(math.pi * u0), z0 + dz * u0
        sx1, sy1, sz1 = x0 + dx * u1, y0 + dy * u1 + camber * math.sin(math.pi * u1), z0 + dz * u1
        for dy_off, bh in ((height - 2.6, 2.6), (0.0, 3.2)):
            a0, a1 = (sx0 - nx, sy0 + dy_off, sz0 - nz), (sx0 + nx, sy0 + dy_off, sz0 + nz)
            b1, b0 = (sx1 + nx, sy1 + dy_off, sz1 + nz), (sx1 - nx, sy1 + dy_off, sz1 - nz)
            a0t, a1t = (a0[0], a0[1] + bh, a0[2]), (a1[0], a1[1] + bh, a1[2])
            b1t, b0t = (b1[0], b1[1] + bh, b1[2]), (b0[0], b0[1] + bh, b0[2])
            canvas.draw_quad(a0t, a1t, b1t, b0t, top_c, obj_id, floor_id, 1, z_bias + 0.15)
            canvas.draw_quad(a1, b1, b1t, a1t, right_c, obj_id, floor_id, 2, z_bias + 0.15)
            canvas.draw_quad(a0, b0, b0t, a0t, left_c, obj_id, floor_id, 3, z_bias + 0.15)
            canvas.draw_quad(a0, a1, a1t, a0t, left_c, obj_id, floor_id, 3, z_bias + 0.15)
            canvas.draw_quad(b0, b1, b1t, b0t, right_c, obj_id, floor_id, 2, z_bias + 0.15)
    n_posts = max(3, int(round(horiz_len / spindle_step)) + 1)
    for i in range(n_posts):
        u = i / float(n_posts - 1)
        px, py, pz = x0 + dx * u, y0 + dy * u + camber * math.sin(math.pi * u), z0 + dz * u
        is_end = (i == 0 or i == n_posts - 1)
        pr = max(1.0, thickness * (0.72 if is_end else 0.45))
        canvas.draw_box(px - pr, py + 1.0, pz - pr, px + pr, py + height + (2.0 if is_end else 0.0), pz + pr, mat_name, obj_id, floor_id, z_bias=z_bias + 0.1)


def render_shelf_box(canvas: SceneZCanvas, x0, y0, z0, x1, y1, z1, mat_name, obj_id, floor_id=0, tiers=3, z_bias=0.0):
    canvas.draw_box(x0, y0, z0, x1, y1, z1, mat_name, obj_id, floor_id, z_bias=z_bias)
    h = y1 - y0
    if h < 10:
        return
    along_x = (x1 - x0) >= (z1 - z0)
    tier_h = (h - 4.0) / float(tiers)
    for t in range(tiers):
        by0 = y0 + 2.2 + t * tier_h
        by1 = by0 + tier_h * 0.65
        if along_x:
            canvas.draw_box(x0 + 1.6, by0, z1 - 0.8, x1 - 1.6, by1, z1 + 0.15, "book_band", obj_id, floor_id, z_bias=z_bias + 0.25)
        else:
            canvas.draw_box(x1 - 0.8, by0, z0 + 1.6, x1 + 0.15, by1, z1 - 1.6, "book_band", obj_id, floor_id, z_bias=z_bias + 0.25)


def render_curved_shelf_segment(canvas: SceneZCanvas, quad_xz, y0, y1, mat_name, obj_id, floor_id=0, tiers=3, z_bias=0.0):
    canvas.draw_prism_poly(quad_xz, y0, y1, mat_name, obj_id, floor_id, z_bias=z_bias)
    h = y1 - y0
    if h >= 10:
        b_col = get_mat("book_band")[1]
        a, b = quad_xz[1], quad_xz[2]
        tier_h = (h - 4.0) / float(tiers)
        for t in range(tiers):
            by0 = y0 + 2.2 + t * tier_h
            by1 = by0 + tier_h * 0.60
            canvas.draw_quad((a[0], by0, a[1]), (b[0], by0, b[1]), (b[0], by1, b[1]), (a[0], by1, a[1]), b_col, obj_id, floor_id, 2, z_bias + 0.25)


def render_tree(canvas: SceneZCanvas, prop, obj_id, floor_id):
    cx, cz = prop["pos"]
    y0 = prop.get("y", 0.0)
    trunk_h = prop.get("trunk_h", 24.0)
    trunk_r = prop.get("trunk_r", 3.5)
    planter_r = prop.get("planter_r", 9.0)
    planter_h = prop.get("planter_h", 5.5)
    fol_mats = prop.get("foliage_materials", ["foliage_light", "foliage_mid", "foliage_dark"])
    if planter_r > 0:
        canvas.draw_cylinder(cx, y0, y0 + planter_h, cz, planter_r, prop.get("planter_material", "planter"), obj_id, floor_id, steps=12)
        canvas.draw_cylinder(cx, y0 + planter_h - 0.5, y0 + planter_h + 0.5, cz, planter_r * 0.72, "wood_dark", obj_id, floor_id, steps=10, z_bias=0.1)
    ty0 = y0 + (planter_h * 0.6 if planter_r > 0 else 0.0)
    canvas.draw_cylinder(cx, ty0, ty0 + trunk_h * 0.55, cz, trunk_r, prop.get("trunk_material", "tree_trunk"), obj_id, floor_id, steps=10, z_bias=0.15)
    canvas.draw_cylinder(cx + 0.5, ty0 + trunk_h * 0.5, ty0 + trunk_h, cz - 0.4, trunk_r * 0.75, prop.get("trunk_material", "tree_trunk"), obj_id, floor_id, steps=10, z_bias=0.18)
    crown_y = ty0 + trunk_h
    crown_r = prop.get("crown_r", 15.5)
    lobes = prop.get("lobes", [
        (0.0,   0.35,  0.0,   0.78, 0.58, 0.78, fol_mats[0]),
        (-0.52, 0.05,  0.25,  0.62, 0.48, 0.62, fol_mats[1]),
        (0.55,  0.08, -0.22,  0.62, 0.50, 0.62, fol_mats[1]),
        (0.22,  0.02,  0.52,  0.58, 0.46, 0.58, fol_mats[1]),
        (-0.32, 0.12, -0.48,  0.58, 0.48, 0.58, fol_mats[0]),
        (0.0,  -0.22,  0.18,  0.70, 0.40, 0.68, fol_mats[2]),
    ])
    for lx, ly, lz, rx, ry, rz, mat in lobes:
        canvas.draw_ellipsoid((cx + lx * crown_r, crown_y + ly * crown_r, cz + lz * crown_r), rx * crown_r, ry * crown_r, rz * crown_r, mat, obj_id, floor_id, z_bias=0.25)


def _draw_faceted_rock(canvas, cx, y0, cz, r, h, mat, oid, fid, seed=1, z_bias=0.0):
    """Renders an irregular faceted multi-sided rock boulder (never a box!)."""
    steps = 7
    pb, pt = [], []
    for i in range(steps):
        ang = 2.0 * math.pi * i / steps + seed * 0.7
        jb = 0.80 + 0.30 * math.sin(i * 2.3 + seed)
        jt = 0.45 + 0.20 * math.cos(i * 1.9 + seed * 1.3)
        pb.append((cx + r * jb * math.cos(ang), cz + r * jb * math.sin(ang)))
        pt.append((cx - r * 0.10 + r * jt * math.cos(ang + 0.25), cz - r * 0.08 + r * jt * math.sin(ang + 0.25)))
    canvas.draw_tapered_poly(pb, pt, y0, y0 + h * 0.78, mat, oid, fid, z_bias=z_bias)
    # Peaked top ridge cap
    peak = (cx - r * 0.06, y0 + h, cz - r * 0.04)
    top_c, right_c, left_c = get_mat(mat)
    for i in range(steps):
        a, b = pt[i], pt[(i + 1) % steps]
        col = top_c if i < 3 else (right_c if i < 5 else left_c)
        canvas.draw_triangle((a[0], y0 + h * 0.78, a[1]), (b[0], y0 + h * 0.78, b[1]), peak, col, oid, fid, 1 if col == top_c else 2, z_bias + 0.05)


def render_special_prop(canvas: SceneZCanvas, el):
    """Renders V2 + V3 thematic draggable props (28 distinct non-box 3D silhouettes!)."""
    p = el["spec"]
    kind = el["kind"]
    oid = el["obj_id"]
    fid = el["floor"] if isinstance(el["floor"], int) else 0
    if "pos" in p:
        cx, cz = float(p["pos"][0]), float(p["pos"][1])
    elif "footprint" in p:
        fp = p["footprint"]
        cx, cz = 0.5 * (float(fp[0]) + float(fp[2])), 0.5 * (float(fp[1]) + float(fp[3]))
    else:
        cx, cz = float(el["anchor_world"][0]), float(el["anchor_world"][1])
    y0 = el["y0"]
    h = float(p.get("height", 20.0))
    r = float(p.get("radius", 6.5))
    mat = p.get("material", "stone_pillar")
    axis = str(p.get("axis", "x")).lower()

    def pt3(u, y, v):
        return (cx + u, y, cz + v) if axis == "x" else (cx + v, y, cz + u)

    def box_uv(u0, ya, v0, u1, yb, v1, m, zb=0.0):
        if axis == "x":
            canvas.draw_box(min(cx + u0, cx + u1), ya, min(cz + v0, cz + v1), max(cx + u0, cx + u1), yb, max(cz + v0, cz + v1), m, oid, fid, z_bias=zb)
        else:
            canvas.draw_box(min(cx + v0, cx + v1), ya, min(cz + u0, cz + u1), max(cx + v0, cx + v1), yb, max(cz + u0, cz + u1), m, oid, fid, z_bias=zb)

    def poly_uv(uv_list):
        return [(cx + u, cz + v) for u, v in uv_list] if axis == "x" else [(cx + v, cz + u) for u, v in uv_list]

    # --- V2 Props (100% preserved) ---
    if kind == "ruin_pillar":
        canvas.draw_box(cx - r, y0, cz - r, cx + r, y0 + 4.0, cz + r, mat, oid, fid)
        canvas.draw_cylinder(cx, y0 + 3.5, y0 + h * 0.78, cz, r * 0.78, mat, oid, fid, steps=8, z_bias=0.1)
        canvas.draw_box(cx - r * 0.55, y0 + h * 0.75, cz - r * 0.55, cx + r * 0.25, y0 + h, cz + r * 0.3, mat, oid, fid, z_bias=0.15)
    elif kind == "statue":
        canvas.draw_box(cx - r, y0, cz - r, cx + r, y0 + h * 0.34, cz + r, p.get("base_material", "stone_pillar"), oid, fid)
        canvas.draw_cylinder(cx, y0 + h * 0.34, y0 + h * 0.80, cz, r * 0.62, mat, oid, fid, steps=10, z_bias=0.1)
        canvas.draw_ellipsoid((cx, y0 + h * 0.88, cz), r * 0.45, h * 0.14, r * 0.45, mat, oid, fid, z_bias=0.15)
    elif kind == "crystal":
        canvas.draw_cylinder(cx, y0, y0 + 3.5, cz, r * 0.95, p.get("base_material", "basalt_dark"), oid, fid, steps=7)
        canvas.draw_cone_spire(cx, y0 + 2.5, y0 + h, cz, r * 0.55, 0.4, mat, oid, fid, steps=6, z_bias=0.15)
        canvas.draw_cone_spire(cx - r * 0.48, y0 + 2.0, y0 + h * 0.70, cz + r * 0.28, r * 0.38, 0.3, mat, oid, fid, steps=5, z_bias=0.18)
        canvas.draw_cone_spire(cx + r * 0.48, y0 + 2.0, y0 + h * 0.62, cz - r * 0.22, r * 0.35, 0.3, mat, oid, fid, steps=5, z_bias=0.18)
    elif kind == "mushroom":
        canvas.draw_cylinder(cx, y0, y0 + h * 0.68, cz, r * 0.35, p.get("stem_material", "mushroom_stem"), oid, fid, steps=10)
        canvas.draw_ellipsoid((cx, y0 + h * 0.72, cz), r * 1.15, h * 0.32, r * 1.15, mat, oid, fid, z_bias=0.2)
    elif kind == "brazier":
        canvas.draw_cylinder(cx, y0, y0 + h * 0.62, cz, r * 0.65, p.get("base_material", "rail_iron"), oid, fid, steps=8)
        canvas.draw_cylinder(cx, y0 + h * 0.58, y0 + h * 0.78, cz, r * 0.95, p.get("base_material", "rail_iron"), oid, fid, steps=10, z_bias=0.1)
        canvas.draw_ellipsoid((cx, y0 + h * 0.86, cz), r * 0.62, h * 0.22, r * 0.62, p.get("glow_material", "hearth_glow"), oid, fid, z_bias=0.2)
    elif kind == "cryo_tank":
        canvas.draw_cylinder(cx, y0, y0 + 4.5, cz, r, "console_dark", oid, fid, steps=12)
        canvas.draw_cylinder(cx, y0 + 4.5, y0 + h - 4.0, cz, r * 0.82, mat, oid, fid, steps=12, z_bias=0.1)
        canvas.draw_cylinder(cx, y0 + h - 4.0, y0 + h, cz, r, "console_dark", oid, fid, steps=12, z_bias=0.15)
    elif kind == "console":
        rx, rz = float(p.get("rx", r)), float(p.get("rz", r * 0.7))
        canvas.draw_box(cx - rx, y0, cz - rz, cx + rx, y0 + h * 0.62, cz + rz, p.get("base_material", "console_dark"), oid, fid)
        canvas.draw_box(cx - rx * 0.85, y0 + h * 0.62, cz - rz * 0.7, cx + rx * 0.85, y0 + h, cz + rz * 0.35, mat, oid, fid, z_bias=0.15)
    elif kind == "stall":
        rx, rz = float(p.get("rx", r * 1.4)), float(p.get("rz", r))
        canvas.draw_box(cx - rx, y0, cz - rz * 0.3, cx + rx, y0 + h * 0.42, cz + rz, p.get("base_material", "wood_furniture"), oid, fid)
        for px in (cx - rx + 1.2, cx + rx - 1.2):
            for pz in (cz - rz + 1.2, cz + rz - 1.2):
                canvas.draw_box(px - 1.0, y0, pz - 1.0, px + 1.0, y0 + h * 0.82, pz + 1.0, "wood_dark", oid, fid, z_bias=0.1)
        canvas.draw_box(cx - rx - 1.5, y0 + h * 0.80, cz - rz - 1.5, cx + rx + 1.5, y0 + h, cz + rz + 1.5, mat, oid, fid, z_bias=0.2)
    elif kind == "lamp":
        canvas.draw_cylinder(cx, y0, y0 + 3.0, cz, r * 0.65, "rail_iron", oid, fid, steps=8)
        canvas.draw_cylinder(cx, y0 + 2.5, y0 + h * 0.82, cz, max(1.1, r * 0.25), "rail_iron", oid, fid, steps=6, z_bias=0.1)
        canvas.draw_box(cx - r * 0.5, y0 + h * 0.80, cz - r * 0.5, cx + r * 0.5, y0 + h, cz + r * 0.5, p.get("glow_material", "neon_amber"), oid, fid, z_bias=0.18)

    # --- V3 New Iconic 3D Prop Primitives ---
    elif kind == "pine_tree":
        h = float(p.get("height", 32.0))
        r = float(p.get("radius", 9.5))
        pm = p.get("material", "pine_mid")
        dm = p.get("dark_material", "pine_dark")
        tm = p.get("trunk_material", "tree_trunk")
        snow = bool(p.get("snow", pm in ("snow_white", "snow_shadow")))
        canvas.draw_cylinder(cx, y0, y0 + h * 0.28, cz, max(1.6, r * 0.22), tm, oid, fid, steps=8)
        tiers = [
            (0.18, 0.50, 1.05, 0.28, dm),
            (0.38, 0.68, 0.85, 0.22, pm),
            (0.56, 0.84, 0.62, 0.14, dm if not snow else pm),
            (0.72, 1.00, 0.40, 0.04, pm),
        ]
        for ti, (f0, f1, rb, rt, tm_c) in enumerate(tiers):
            canvas.draw_cone_spire(cx, y0 + h * f0, y0 + h * f1, cz, r * rb, max(0.2, r * rt), tm_c, oid, fid, steps=8, z_bias=0.1 + ti * 0.04)
            if snow:
                canvas.draw_cone_spire(cx, y0 + h * (f0 + (f1 - f0) * 0.35), y0 + h * f1 + 0.6, cz, r * rb * 0.82, max(0.2, r * rt), "snow_white", oid, fid, steps=8, z_bias=0.13 + ti * 0.04)

    elif kind == "palm_tree":
        h = float(p.get("height", 34.0))
        r = float(p.get("radius", 11.0))
        fm = p.get("material", "grass_lush")
        fd = p.get("dark_material", "foliage_dark")
        tm = p.get("trunk_material", "wood_plank_old")
        lean = p.get("lean", [4.5, -2.0])
        lx, lz = float(lean[0]), float(lean[1])
        # Curved segmented trunk
        segs = 6
        prev = (cx, y0, cz)
        for s in range(1, segs + 1):
            u = s / float(segs)
            bend = u * u
            nxt = (cx + lx * bend, y0 + h * 0.84 * u, cz + lz * bend)
            r0 = max(1.3, r * 0.22 * (1.0 - 0.35 * (s - 1) / segs))
            r1 = max(1.1, r * 0.22 * (1.0 - 0.35 * s / segs))
            canvas.draw_limb(prev, nxt, r0, r1, tm, oid, fid, steps=7, z_bias=0.05 + s * 0.02)
            prev = nxt
        top_x, top_y, top_z = prev
        # Coconuts tucked under frond crown
        for ang_c in (0.4, 2.5, 4.6):
            canvas.draw_ellipsoid((top_x + 1.4 * math.cos(ang_c), top_y - 1.2, top_z + 1.4 * math.sin(ang_c)), 1.5, 1.4, 1.5, "wood_dark", oid, fid, z_bias=0.22)
        # 7 arching radiating palm fronds
        n_fronds = 7
        f_top = get_mat(fm)[0]
        f_mid = get_mat(fm)[1]
        f_dark = get_mat(fd)[1]
        for i in range(n_fronds):
            ang = 2.0 * math.pi * i / n_fronds + 0.35
            ca, sa = math.cos(ang), math.sin(ang)
            px_n, pz_n = -sa, ca
            p_root = (top_x, top_y + 0.5, top_z)
            p_arch = (top_x + ca * r * 0.58, top_y + h * 0.16, top_z + sa * r * 0.58)
            p_tip = (top_x + ca * r * 1.18, top_y - h * 0.06, top_z + sa * r * 1.18)
            w_mid = r * 0.24
            m_l = (p_arch[0] + px_n * w_mid, p_arch[1] - 0.5, p_arch[2] + pz_n * w_mid)
            m_r = (p_arch[0] - px_n * w_mid, p_arch[1] - 0.5, p_arch[2] - pz_n * w_mid)
            canvas.draw_triangle(p_root, m_l, p_arch, f_top, oid, fid, 1, 0.28)
            canvas.draw_triangle(p_root, p_arch, m_r, f_mid, oid, fid, 1, 0.28)
            canvas.draw_triangle(p_arch, m_l, p_tip, f_mid, oid, fid, 2, 0.28)
            canvas.draw_triangle(p_arch, p_tip, m_r, f_dark, oid, fid, 3, 0.28)

    elif kind == "dead_tree":
        h = float(p.get("height", 28.0))
        r = float(p.get("radius", 10.0))
        tm = p.get("material", "bark_dead")
        # Flared gnarled ground roots
        for ang_r in (0.3, 2.4, 4.4):
            canvas.draw_limb((cx + r * 0.42 * math.cos(ang_r), y0, cz + r * 0.42 * math.sin(ang_r)), (cx, y0 + h * 0.16, cz), 1.5, 2.3, tm, oid, fid, steps=5)
        # Twisted main trunk
        p_mid = (cx + r * 0.12, y0 + h * 0.44, cz - r * 0.08)
        canvas.draw_limb((cx, y0, cz), p_mid, max(2.2, r * 0.28), max(1.6, r * 0.20), tm, oid, fid, steps=7, z_bias=0.05)
        # 3 dramatic twisted Y-branches + crooked secondary twigs
        branches = [
            ((cx - r * 0.56, y0 + h * 0.74, cz + r * 0.30), (cx - r * 1.05, y0 + h * 0.94, cz + r * 0.52), (cx - r * 0.44, y0 + h * 1.02, cz - r * 0.04)),
            ((cx + r * 0.62, y0 + h * 0.70, cz - r * 0.28), (cx + r * 1.08, y0 + h * 0.90, cz - r * 0.48), (cx + r * 0.52, y0 + h * 1.00, cz + r * 0.18)),
            ((cx + r * 0.10, y0 + h * 0.74, cz + r * 0.52), (cx + r * 0.26, y0 + h * 0.95, cz + r * 0.96), (cx - r * 0.32, y0 + h * 0.92, cz + r * 0.68)),
        ]
        for b_fork, b_tip1, b_tip2 in branches:
            canvas.draw_limb(p_mid, b_fork, max(1.5, r * 0.17), max(1.0, r * 0.12), tm, oid, fid, steps=6, z_bias=0.1)
            canvas.draw_limb(b_fork, b_tip1, max(1.0, r * 0.11), 0.40, tm, oid, fid, steps=5, z_bias=0.14)
            canvas.draw_limb(b_fork, b_tip2, max(0.90, r * 0.10), 0.35, tm, oid, fid, steps=5, z_bias=0.14)
        silk = p.get("accent_material")
        if silk:
            canvas.draw_triangle(branches[0][0], branches[1][0], p_mid, get_mat(silk)[0], oid, fid, 1, 0.2)

    elif kind == "sakura_tree":
        t_spec = dict(p)
        t_spec["y"] = y0
        t_spec.setdefault("planter_r", 0.0)
        t_spec.setdefault("trunk_material", "bark_dead")
        t_spec.setdefault("foliage_materials", ["sakura_light", "sakura_pink", "sakura_pink"])
        t_spec.setdefault("trunk_h", float(p.get("height", 30.0)) * 0.62)
        t_spec.setdefault("crown_r", float(p.get("radius", 13.0)) * 1.15)
        render_tree(canvas, t_spec, oid, fid)

    elif kind == "boulder":
        h = float(p.get("height", 11.0))
        r = float(p.get("radius", 8.5))
        bm = p.get("material", "cliff_rock")
        _draw_faceted_rock(canvas, cx - r * 0.10, y0, cz - r * 0.08, r * 0.88, h, bm, oid, fid, seed=1, z_bias=0.0)
        _draw_faceted_rock(canvas, cx + r * 0.45, y0, cz + r * 0.32, r * 0.56, h * 0.62, bm, oid, fid, seed=4, z_bias=0.06)
        _draw_faceted_rock(canvas, cx - r * 0.46, y0, cz + r * 0.36, r * 0.48, h * 0.38, p.get("accent_material", bm), oid, fid, seed=7, z_bias=0.10)

    elif kind == "tent":
        h = float(p.get("height", 14.5))
        u_half = float(p.get("rx", 10.5)) if axis == "x" else float(p.get("rz", 10.5))
        v_half = float(p.get("rz", 8.5)) if axis == "x" else float(p.get("rx", 8.5))
        tm = p.get("material", "canvas_tent")
        trim = p.get("trim_material", "wood_dark")
        top_c, right_c, left_c = get_mat(tm)
        dark_in = get_mat("void_bg")[2]
        # A-frame ridge along U axis, doorway gable facing +U
        fl = pt3(u_half, y0, v_half)
        fr = pt3(u_half, y0, -v_half)
        bl = pt3(-u_half, y0, v_half)
        br = pt3(-u_half, y0, -v_half)
        ridge_f = pt3(u_half + 0.8, y0 + h, 0.0)
        ridge_b = pt3(-u_half - 0.8, y0 + h, 0.0)
        # Sloped canvas roof panels
        canvas.draw_quad(fl, bl, ridge_b, ridge_f, left_c, oid, fid, 3, 0.05)
        canvas.draw_quad(fr, br, ridge_b, ridge_f, top_c, oid, fid, 1, 0.05)
        # Front & back triangular gables
        canvas.draw_triangle(fl, fr, pt3(u_half, y0 + h, 0.0), right_c, oid, fid, 2, 0.08)
        canvas.draw_triangle(bl, br, pt3(-u_half, y0 + h, 0.0), left_c, oid, fid, 3, 0.02)
        # Dark recessed doorway opening on front gable (+U)
        dl = pt3(u_half + 0.15, y0, v_half * 0.42)
        dr = pt3(u_half + 0.15, y0, -v_half * 0.42)
        dt = pt3(u_half + 0.15, y0 + h * 0.68, 0.0)
        canvas.draw_triangle(dl, dr, dt, dark_in, oid, fid, 2, 0.15)
        # Wooden ridge pole & corner stakes
        canvas.draw_limb(pt3(-u_half - 1.5, y0 + h + 0.3, 0.0), pt3(u_half + 1.5, y0 + h + 0.3, 0.0), 0.75, 0.75, trim, oid, fid, steps=5, z_bias=0.2)
        for su in (-u_half, u_half):
            for sv in (-v_half, v_half):
                box_uv(su - 0.6, y0, sv - 0.6, su + 0.6, y0 + 2.2, sv + 0.6, trim, zb=0.18)

    elif kind == "arch_gate":
        h = float(p.get("height", 26.0))
        w_span = float(p.get("width", p.get("rx", 11.0) * 2.0))
        d_thick = float(p.get("depth", p.get("rz", 3.0) * 2.0))
        hw = w_span * 0.5
        hd = max(2.2, d_thick * 0.5)
        gm = p.get("material", "torii_red")
        style = str(p.get("style", "torii" if gm == "torii_red" else "arch")).lower()
        trim = p.get("trim_material", "basalt_dark" if style == "torii" else ("gold_trim" if style == "triumphal" else gm))
        pr = max(1.8, min(3.2, hd * 0.85))
        if style == "torii":
            # Twin dark stone plinths + vermilion cylindrical columns
            for sgn in (-1.0, 1.0):
                pu = sgn * (hw - pr)
                pcx, _, pcz = pt3(pu, y0, 0.0)
                canvas.draw_cylinder(pcx, y0, y0 + 4.0, pcz, pr * 1.25, trim, oid, fid, steps=8)
                canvas.draw_cylinder(pcx, y0 + 3.5, y0 + h * 0.90, pcz, pr, gm, oid, fid, steps=8, z_bias=0.05)
            # Lower tie beam (nuki) + central plaque
            box_uv(-hw - 3.0, y0 + h * 0.68, -pr * 0.65, hw + 3.0, y0 + h * 0.76, pr * 0.65, gm, zb=0.10)
            box_uv(-2.0, y0 + h * 0.74, -pr * 0.75, 2.0, y0 + h * 0.88, pr * 0.75, trim, zb=0.14)
            # Overhanging main lintel (kasagi) + dark swept wing cap
            box_uv(-hw - 4.5, y0 + h * 0.86, -hd, hw + 4.5, y0 + h * 0.94, hd, gm, zb=0.16)
            box_uv(-hw - 5.5, y0 + h * 0.93, -hd * 1.15, hw + 5.5, y0 + h, hd * 1.15, trim, zb=0.20)
            # Subtle upturned wing tips
            for sgn in (-1.0, 1.0):
                box_uv(sgn * (hw + 3.8), y0 + h * 0.96, -hd * 1.1, sgn * (hw + 6.0), y0 + h + 1.4, hd * 1.1, trim, zb=0.22)
        else:
            # Stone / Gothic / Triumphal / Ruin twin piers + curved arch voussoirs + lintel
            for sgn in (-1.0, 1.0):
                pu = sgn * (hw - pr)
                box_uv(pu - pr * 1.25, y0, -hd * 1.15, pu + pr * 1.25, y0 + 3.5, hd * 1.15, trim, zb=0.02)
                box_uv(pu - pr, y0 + 3.0, -hd, pu + pr, y0 + h * 0.70, hd, gm, zb=0.05)
                box_uv(pu - pr * 1.15, y0 + h * 0.68, -hd * 1.1, pu + pr * 1.15, y0 + h * 0.74, hd * 1.1, trim, zb=0.08)
            # Curved arch span
            arch_r = hw - pr * 1.4
            arch_base = y0 + h * 0.68
            arch_h = h * 0.22
            for k in range(5):
                a0, a1 = math.pi * (k / 5.0), math.pi * ((k + 1) / 5.0)
                u0, u1 = -arch_r * math.cos(a0), -arch_r * math.cos(a1)
                ya, yb = arch_base + arch_h * math.sin(a0), arch_base + arch_h * math.sin(a1)
                box_uv(u0, min(ya, yb) - 1.2, -hd * 0.9, u1, max(ya, yb) + 2.0, hd * 0.9, gm, zb=0.12)
            # Top entablature / broken lintel
            if style == "ruin":
                box_uv(-hw - 1.5, y0 + h * 0.85, -hd * 1.1, hw * 0.35, y0 + h, hd * 1.1, gm, zb=0.16)
                box_uv(hw * 0.2, y0 + h * 0.85, -hd * 1.0, hw + 1.0, y0 + h * 0.93, hd * 1.0, gm, zb=0.16)
            else:
                box_uv(-hw - 2.0, y0 + h * 0.85, -hd * 1.15, hw + 2.0, y0 + h, hd * 1.15, trim, zb=0.16)

    elif kind == "fountain":
        h = float(p.get("height", 16.5))
        r = float(p.get("radius", 11.5))
        fm = p.get("material", "marble_white")
        wm = p.get("water_material", "water_fall")
        canvas.draw_cylinder(cx, y0, y0 + 4.8, cz, r, fm, oid, fid, steps=12)
        canvas.draw_cylinder(cx, y0 + 3.6, y0 + 4.4, cz, r * 0.80, wm, oid, fid, steps=12, z_bias=0.12)
        canvas.draw_cone_spire(cx, y0 + 3.8, y0 + h * 0.62, cz, r * 0.32, r * 0.18, fm, oid, fid, steps=8, z_bias=0.16)
        canvas.draw_cylinder(cx, y0 + h * 0.56, y0 + h * 0.68, cz, r * 0.44, fm, oid, fid, steps=10, z_bias=0.20)
        canvas.draw_cylinder(cx, y0 + h * 0.64, y0 + h * 0.70, cz, r * 0.34, wm, oid, fid, steps=10, z_bias=0.24)
        # Sparkling central water jet & foam plume
        canvas.draw_cone_spire(cx, y0 + h * 0.66, y0 + h, cz, r * 0.14, r * 0.24, wm, oid, fid, steps=8, z_bias=0.28)
        canvas.draw_ellipsoid((cx, y0 + h * 0.96, cz), r * 0.28, h * 0.10, r * 0.28, "cloud_white", oid, fid, z_bias=0.32)

    elif kind == "tower_base":
        h = float(p.get("height", 38.0))
        r = float(p.get("radius", 11.5))
        tm = p.get("material", "wall_stone")
        rm = p.get("roof_material", "rail_iron")
        style = str(p.get("style", "conical")).lower()
        # Flared foundation plinth + tapered stone tower shaft
        canvas.draw_cylinder(cx, y0, y0 + 4.8, cz, r * 1.12, tm, oid, fid, steps=10)
        shaft_top = y0 + h * (0.76 if style == "ruined" else 0.66)
        canvas.draw_cone_spire(cx, y0 + 4.2, shaft_top, cz, r, r * 0.82, tm, oid, fid, steps=10, z_bias=0.06)
        # Arched dark doorway & slit window
        canvas.draw_box(cx - 2.4, y0 + 4.0, cz + r * 0.70, cx + 2.4, y0 + 11.5, cz + r * 1.02, "void_bg", oid, fid, z_bias=0.14)
        canvas.draw_box(cx - 1.1, y0 + h * 0.44, cz + r * 0.66, cx + 1.1, y0 + h * 0.56, cz + r * 0.96, "window_glass" if style != "ruined" else "void_bg", oid, fid, z_bias=0.16)
        if style == "ruined":
            # Jagged uneven broken masonry crenellations
            for k, dh in ((0, 0.24), (2, 0.15), (4, 0.20), (7, 0.10)):
                ang = 2.0 * math.pi * k / 8.0
                bx, bz = cx + r * 0.68 * math.cos(ang), cz + r * 0.68 * math.sin(ang)
                canvas.draw_box(bx - 2.6, shaft_top - 1.0, bz - 2.6, bx + 2.6, shaft_top + h * dh, bz + 2.6, tm, oid, fid, z_bias=0.18)
        elif style == "lighthouse":
            canvas.draw_cylinder(cx, shaft_top - 1.0, shaft_top + 2.4, cz, r * 0.96, rm, oid, fid, steps=10, z_bias=0.16)
            canvas.draw_cylinder(cx, shaft_top + 2.2, y0 + h * 0.88, cz, r * 0.64, p.get("glow_material", "neon_amber"), oid, fid, steps=10, z_bias=0.20)
            canvas.draw_cone_spire(cx, y0 + h * 0.86, y0 + h, cz, r * 0.78, 0.3, rm, oid, fid, steps=10, z_bias=0.24)
        else:
            canvas.draw_cylinder(cx, shaft_top - 1.2, shaft_top + 2.2, cz, r * 0.94, tm, oid, fid, steps=10, z_bias=0.16)
            canvas.draw_cone_spire(cx, shaft_top + 1.8, y0 + h, cz, r * 1.02, 0.3, rm, oid, fid, steps=10, z_bias=0.20)
            if style == "windmill":
                hub = (cx, shaft_top - 4.0, cz + r * 0.96)
                canvas.draw_cylinder(hub[0], hub[1] - 1.5, hub[1] + 1.5, hub[2], 2.0, "wood_dark", oid, fid, steps=6, z_bias=0.25)
                blade_l = r * 1.45
                for ang_b in (0.4, 0.4 + math.pi * 0.5, 0.4 + math.pi, 0.4 + math.pi * 1.5):
                    tip = (hub[0] + blade_l * math.cos(ang_b), hub[1] + blade_l * math.sin(ang_b), hub[2] + 0.6)
                    canvas.draw_limb(hub, tip, 1.3, 1.8, "sail_cream", oid, fid, steps=4, z_bias=0.28)

    elif kind == "gravestone":
        h = float(p.get("height", 12.5))
        r = float(p.get("radius", 7.0))
        gm = p.get("material", "wall_gothic")
        am = p.get("accent_material", "moss_stone")
        # Low mossy earth mound
        canvas.draw_ellipsoid((cx, y0 + 1.0, cz), r * 0.95, 1.8, r * 0.78, am, oid, fid, z_bias=0.0)
        # Main arched/beveled tall headstone
        canvas.draw_box(cx - 3.2, y0 + 0.8, cz - 1.6, cx + 3.2, y0 + 2.6, cz + 1.6, gm, oid, fid, z_bias=0.05)
        canvas.draw_box(cx - 2.6, y0 + 2.4, cz - 1.1, cx + 2.6, y0 + h * 0.78, cz + 1.1, gm, oid, fid, z_bias=0.08)
        canvas.draw_tapered_poly(
            [(cx - 2.6, cz - 1.1), (cx + 2.6, cz - 1.1), (cx + 2.6, cz + 1.1), (cx - 2.6, cz + 1.1)],
            [(cx - 1.4, cz - 0.9), (cx + 1.4, cz - 0.9), (cx + 1.4, cz + 0.9), (cx - 1.4, cz + 0.9)],
            y0 + h * 0.78, y0 + h, gm, oid, fid, z_bias=0.10
        )
        # Leaning crooked secondary headstone (left-front)
        canvas.draw_limb((cx - r * 0.56, y0 + 0.8, cz + r * 0.30), (cx - r * 0.72, y0 + h * 0.66, cz + r * 0.35), 1.8, 1.4, gm, oid, fid, steps=4, z_bias=0.14)
        # Weathered stone cross stele (right-back)
        xc, zc = cx + r * 0.54, cz - r * 0.28
        canvas.draw_box(xc - 0.9, y0 + 0.8, zc - 0.9, xc + 0.9, y0 + h * 0.82, zc + 0.9, gm, oid, fid, z_bias=0.12)
        canvas.draw_box(xc - 2.6, y0 + h * 0.52, zc - 0.8, xc + 2.6, y0 + h * 0.66, zc + 0.8, gm, oid, fid, z_bias=0.15)

    elif kind == "wagon":
        h = float(p.get("height", 14.5))
        u_half = float(p.get("rx", 11.0)) if axis == "x" else float(p.get("rz", 11.0))
        v_half = float(p.get("rz", 6.5)) if axis == "x" else float(p.get("rx", 6.5))
        wm = p.get("wood_material", "wood_furniture")
        cm = p.get("material", "canvas_tent")
        covered = bool(p.get("covered", True))
        wr = min(3.8, h * 0.26)
        w_axle = "z" if axis == "x" else "x"
        for su in (-u_half * 0.62, u_half * 0.62):
            for sv in (-v_half - 0.5, v_half + 0.5):
                wx, wy, wz = pt3(su, y0 + wr, sv)
                canvas.draw_wheel(wx, wy, wz, wr, 1.5, w_axle, "wood_dark", oid, fid, steps=8, z_bias=0.05)
        # Wooden cart bed & pulling shafts
        box_uv(-u_half, y0 + wr * 0.85, -v_half, u_half, y0 + wr * 1.95, v_half, wm, zb=0.10)
        for sv in (-v_half * 0.45, v_half * 0.45):
            canvas.draw_limb(pt3(u_half, y0 + wr * 1.1, sv), pt3(u_half + 5.0, y0 + wr * 0.65, sv), 0.7, 0.55, "wood_dark", oid, fid, steps=4, z_bias=0.12)
        if covered:
            # Arched hoop-canvas wagon canopy
            bed_top = y0 + wr * 1.9
            arch_h = max(4.5, h - wr * 1.9)
            segs = 5
            top_c, right_c, left_c = get_mat(cm)
            for s in range(segs):
                a0, a1 = math.pi * (s / float(segs)), math.pi * ((s + 1) / float(segs))
                v0, y_a = -v_half * math.cos(a0), bed_top + arch_h * math.sin(a0)
                v1, y_b = -v_half * math.cos(a1), bed_top + arch_h * math.sin(a1)
                col = top_c if 1 <= s <= 3 else (right_c if s == 0 else left_c)
                canvas.draw_quad(pt3(-u_half, y_a, v0), pt3(u_half, y_a, v0), pt3(u_half, y_b, v1), pt3(-u_half, y_b, v1), col, oid, fid, 1 if col == top_c else 2, 0.16)
            # Dark interior gable at front
            canvas.draw_triangle(pt3(u_half + 0.08, bed_top, -v_half * 0.85), pt3(u_half + 0.08, bed_top, v_half * 0.85), pt3(u_half + 0.08, bed_top + arch_h * 0.92, 0.0), get_mat("void_bg")[2], oid, fid, 2, 0.18)
        else:
            # Open cargo crates & barrels
            box_uv(-u_half * 0.78, y0 + wr * 1.9, -v_half * 0.75, 0.0, y0 + h * 0.85, v_half * 0.75, "wood_shelf", zb=0.16)
            bx, _, bz = pt3(u_half * 0.42, y0, 0.0)
            canvas.draw_cylinder(bx, y0 + wr * 1.9, y0 + h * 0.90, bz, v_half * 0.60, "barrel", oid, fid, steps=8, z_bias=0.18)

    elif kind in ("ship_hull", "boat"):
        is_ship = (kind == "ship_hull")
        h = float(p.get("height", 30.0 if is_ship else 10.0))
        u_half = float(p.get("rx", 18.0 if is_ship else 11.0)) if axis == "x" else float(p.get("rz", 18.0 if is_ship else 11.0))
        v_half = float(p.get("rz", 7.5 if is_ship else 5.0)) if axis == "x" else float(p.get("rx", 7.5 if is_ship else 5.0))
        sm = p.get("material", "ship_wood")
        sail_m = p.get("sail_material", "sail_cream")
        has_mast = bool(p.get("mast", is_ship))
        hull_h = min(h * 0.34, 8.5) if is_ship else min(h * 0.65, 5.2)
        # 7-point pointed-prow hull (stern at -u_half, pointed bow at +u_half)
        bot_uv = [
            (-u_half * 0.82, -v_half * 0.52), (u_half * 0.32, -v_half * 0.62), (u_half * 0.82, 0.0),
            (u_half * 0.32, v_half * 0.62), (-u_half * 0.82, v_half * 0.52),
        ]
        top_uv = [
            (-u_half, -v_half * 0.78), (u_half * 0.42, -v_half), (u_half * 1.08, 0.0),
            (u_half * 0.42, v_half), (-u_half, v_half * 0.78),
        ]
        canvas.draw_tapered_poly(poly_uv(bot_uv), poly_uv(top_uv), y0, y0 + hull_h, sm, oid, fid, z_bias=0.05)
        # Recessed inner wooden deck
        deck_uv = [(u * 0.84, v * 0.78) for u, v in top_uv]
        canvas.draw_prism_poly(poly_uv(deck_uv), y0 + hull_h - 1.2, y0 + hull_h + 0.3, "floor_wood", oid, fid, z_bias=0.10)
        if is_ship:
            # Elevated stern quarterdeck + angled bowsprit spar
            box_uv(-u_half * 0.96, y0 + hull_h, -v_half * 0.74, -u_half * 0.38, y0 + hull_h + 3.4, v_half * 0.74, sm, zb=0.14)
            canvas.draw_limb(pt3(u_half * 0.85, y0 + hull_h, 0.0), pt3(u_half * 1.48, y0 + hull_h + 4.5, 0.0), 1.1, 0.45, "wood_dark", oid, fid, steps=5, z_bias=0.16)
        else:
            # Rowboat cross-benches
            for bu in (-u_half * 0.32, u_half * 0.18):
                box_uv(bu - 1.1, y0 + hull_h - 0.6, -v_half * 0.78, bu + 1.1, y0 + hull_h + 0.6, v_half * 0.78, "wood_furniture", zb=0.14)
        if has_mast:
            mx, _, mz = pt3(u_half * 0.05, y0, 0.0)
            canvas.draw_cylinder(mx, y0 + hull_h, y0 + h, mz, 1.35, "wood_dark", oid, fid, steps=7, z_bias=0.18)
            yard_y = y0 + h * 0.86
            sail_bot = y0 + hull_h + (h - hull_h) * 0.24
            sw = v_half * 1.15
            canvas.draw_limb(pt3(u_half * 0.05, yard_y, -sw), pt3(u_half * 0.05, yard_y, sw), 0.85, 0.85, "wood_dark", oid, fid, steps=5, z_bias=0.22)
            # Billowing curved pixel sail (3 vertical curve segments bulging toward +U)
            s_top, s_mid, s_dark = get_mat(sail_m)
            for k in range(3):
                t0, t1 = k / 3.0, (k + 1) / 3.0
                ya = sail_bot + (yard_y - sail_bot) * t0
                yb = sail_bot + (yard_y - sail_bot) * t1
                ba = u_half * 0.08 + math.sin(math.pi * t0) * 3.6
                bb = u_half * 0.08 + math.sin(math.pi * t1) * 3.6
                col = s_top if k == 2 else (s_mid if k == 1 else s_dark)
                canvas.draw_quad(pt3(ba, ya, -sw), pt3(ba, ya, sw), pt3(bb, yb, sw), pt3(bb, yb, -sw), col, oid, fid, 1 if k == 2 else 2, 0.25)

    elif kind == "shuttle_pod":
        h = float(p.get("height", 13.5))
        u_half = float(p.get("rx", 13.0)) if axis == "x" else float(p.get("rz", 13.0))
        v_half = float(p.get("rz", 9.5)) if axis == "x" else float(p.get("rx", 9.5))
        hm = p.get("material", "wall_scifi")
        cm = p.get("canopy_material", "glass_cyber")
        gm = p.get("glow_material", "neon_cyan")
        # 3 landing struts
        for su, sv in ((u_half * 0.45, 0.0), (-u_half * 0.45, -v_half * 0.55), (-u_half * 0.45, v_half * 0.55)):
            box_uv(su - 1.2, y0, sv - 1.2, su + 1.2, y0 + 2.8, sv + 1.2, "console_dark", zb=0.02)
        # Sleek angled wedge fuselage + delta wings
        wing_uv = [
            (-u_half * 0.85, -v_half), (-u_half * 0.15, -v_half * 0.85), (u_half, -v_half * 0.16),
            (u_half, v_half * 0.16), (-u_half * 0.15, v_half * 0.85), (-u_half * 0.85, v_half),
        ]
        canvas.draw_prism_poly(poly_uv(wing_uv), y0 + 2.4, y0 + 5.2, "metal_deck", oid, fid, z_bias=0.06)
        hull_bot = [
            (-u_half * 0.82, -v_half * 0.52), (u_half * 0.88, -v_half * 0.22),
            (u_half * 0.88, v_half * 0.22), (-u_half * 0.82, v_half * 0.52),
        ]
        hull_top = [
            (-u_half * 0.72, -v_half * 0.34), (u_half * 0.38, -v_half * 0.16),
            (u_half * 0.38, v_half * 0.16), (-u_half * 0.72, v_half * 0.34),
        ]
        canvas.draw_tapered_poly(poly_uv(hull_bot), poly_uv(hull_top), y0 + 4.4, y0 + h * 0.82, hm, oid, fid, z_bias=0.10)
        # Sloped cyan cockpit canopy
        can_bot = [(u_half * 0.05, -v_half * 0.28), (u_half * 0.65, -v_half * 0.15), (u_half * 0.65, v_half * 0.15), (u_half * 0.05, v_half * 0.28)]
        can_top = [(u_half * 0.02, -v_half * 0.18), (u_half * 0.34, -v_half * 0.10), (u_half * 0.34, v_half * 0.10), (u_half * 0.02, v_half * 0.18)]
        canvas.draw_tapered_poly(poly_uv(can_bot), poly_uv(can_top), y0 + h * 0.58, y0 + h * 0.90, cm, oid, fid, z_bias=0.16)
        # Twin aft thruster pods + glowing nozzles + canted tail fins
        for sv in (-v_half * 0.38, v_half * 0.38):
            box_uv(-u_half * 0.98, y0 + 3.2, sv - 1.8, -u_half * 0.52, y0 + 7.0, sv + 1.8, "console_dark", zb=0.14)
            box_uv(-u_half * 1.04, y0 + 4.0, sv - 1.2, -u_half * 0.94, y0 + 6.2, sv + 1.2, gm, zb=0.18)
            box_uv(-u_half * 0.82, y0 + 6.5, sv - 0.6, -u_half * 0.42, y0 + h, sv + 0.6, hm, zb=0.18)

    elif kind == "holo_table":
        h = float(p.get("height", 18.0))
        r = float(p.get("radius", 9.0))
        bm = p.get("material", "console_dark")
        hm = p.get("holo_material", "holo_cyan")
        canvas.draw_cylinder(cx, y0, y0 + 3.0, cz, r * 0.78, bm, oid, fid, steps=8)
        canvas.draw_cylinder(cx, y0 + 2.8, y0 + 6.8, cz, r * 0.52, "rail_iron", oid, fid, steps=8, z_bias=0.05)
        canvas.draw_cylinder(cx, y0 + 6.5, y0 + 9.2, cz, r, bm, oid, fid, steps=8, z_bias=0.10)
        canvas.draw_cylinder(cx, y0 + 8.8, y0 + 9.6, cz, r * 0.76, hm, oid, fid, steps=8, z_bias=0.15)
        # Floating hologram sphere + orbital ring suspended cleanly above emitter table
        hy = y0 + max(14.8, h * 0.82)
        hr = min(r * 0.38, max(2.4, (h - 9.5) * 0.36))
        canvas.draw_ellipsoid((cx, hy, cz), hr, hr, hr, hm, oid, fid, z_bias=0.22)
        ring_r = hr * 1.85
        for q in build_arc_segments(cx, cz, ring_r * 0.84, ring_r, 0, 360, 14):
            canvas.draw_prism_poly(q, hy - 0.4, hy + 0.4, "neon_cyan", oid, fid, z_bias=0.26, cull_back=False)

    elif kind == "billboard":
        h = float(p.get("height", 26.0))
        w_span = float(p.get("width", p.get("rx", 9.0) * 2.0))
        d_thick = float(p.get("depth", p.get("rz", 2.0) * 2.0))
        hw = w_span * 0.5
        hd = max(1.5, d_thick * 0.5)
        nm = p.get("material", "neon_cyan")
        fm = p.get("frame_material", "rail_iron")
        am = p.get("accent_material", "neon_magenta")
        # Twin structural steel legs + diagonal cross-bracing
        for sgn in (-1.0, 1.0):
            lu = sgn * (hw * 0.62)
            box_uv(lu - 1.5, y0, -hd * 1.1, lu + 1.5, y0 + 2.5, hd * 1.1, "concrete_wet", zb=0.02)
            box_uv(lu - 1.0, y0 + 2.0, -hd * 0.7, lu + 1.0, y0 + h * 0.48, hd * 0.7, fm, zb=0.05)
        canvas.draw_limb(pt3(-hw * 0.60, y0 + 3.0, 0.0), pt3(hw * 0.60, y0 + h * 0.44, 0.0), 0.65, 0.65, fm, oid, fid, steps=4, z_bias=0.08)
        canvas.draw_limb(pt3(hw * 0.60, y0 + 3.0, 0.0), pt3(-hw * 0.60, y0 + h * 0.44, 0.0), 0.65, 0.65, fm, oid, fid, steps=4, z_bias=0.08)
        # Main sign frame + glowing neon display panel + accent banner
        box_uv(-hw, y0 + h * 0.44, -hd, hw, y0 + h, hd, "console_dark", zb=0.12)
        box_uv(-hw + 1.4, y0 + h * 0.50, hd - 0.4, hw - 1.4, y0 + h - 1.4, hd + 0.35, nm, zb=0.18)
        box_uv(-hw + 2.4, y0 + h * 0.62, hd, hw - 2.4, y0 + h * 0.76, hd + 0.65, am, zb=0.22)
        # Top spotlight visor bar
        box_uv(-hw - 0.8, y0 + h - 0.8, -hd, hw + 0.8, y0 + h + 0.8, hd + 2.2, fm, zb=0.20)

    elif kind == "cauldron":
        h = float(p.get("height", 11.5))
        r = float(p.get("radius", 6.5))
        cm = p.get("material", "basalt_dark")
        bm = p.get("brew_material", "swamp_glow")
        flm = p.get("flame_material", "hearth_glow")
        # Hearth stones + fire embers underneath
        for k in range(6):
            ang = 2.0 * math.pi * k / 6.0
            canvas.draw_ellipsoid((cx + r * 0.78 * math.cos(ang), y0 + 1.1, cz + r * 0.78 * math.sin(ang)), 1.6, 1.2, 1.6, "cliff_rock", oid, fid, z_bias=0.02)
        canvas.draw_ellipsoid((cx, y0 + 1.8, cz), r * 0.58, 2.0, r * 0.58, flm, oid, fid, z_bias=0.06)
        # Rounded cast-iron pot belly + flared rim + bubbling glowing potion
        canvas.draw_ellipsoid((cx, y0 + h * 0.52, cz), r * 0.94, h * 0.36, r * 0.94, cm, oid, fid, z_bias=0.12)
        canvas.draw_cylinder(cx, y0 + h * 0.72, y0 + h * 0.86, cz, r * 0.84, cm, oid, fid, steps=12, z_bias=0.16)
        canvas.draw_cylinder(cx, y0 + h * 0.80, y0 + h * 0.89, cz, r * 0.70, bm, oid, fid, steps=12, z_bias=0.20)
        for bx, by, bz, br in ((0.0, 0.96, 0.0, 0.22), (0.30, 0.92, 0.22, 0.16), (-0.28, 1.02, -0.15, 0.14)):
            canvas.draw_ellipsoid((cx + r * bx, y0 + h * by, cz + r * bz), r * br, r * br, r * br, bm, oid, fid, z_bias=0.25)

    elif kind == "stalagmite":
        h = float(p.get("height", 24.0))
        r = float(p.get("radius", 7.5))
        sm = p.get("material", "cliff_rock")
        am = p.get("accent_material", sm)
        # Rugged multi-stage tapered rock/ice/alien cave formation
        canvas.draw_cone_spire(cx, y0, y0 + h * 0.45, cz, r * 1.05, r * 0.55, sm, oid, fid, steps=7, z_bias=0.02)
        canvas.draw_cone_spire(cx - r * 0.06, y0 + h * 0.40, y0 + h, cz - r * 0.04, r * 0.58, 0.35, am, oid, fid, steps=6, z_bias=0.08)
        canvas.draw_cone_spire(cx - r * 0.56, y0, y0 + h * 0.66, cz + r * 0.30, r * 0.52, 0.3, sm, oid, fid, steps=6, z_bias=0.12)
        canvas.draw_cone_spire(cx + r * 0.54, y0, y0 + h * 0.50, cz - r * 0.25, r * 0.46, 0.25, am, oid, fid, steps=5, z_bias=0.14)

    elif kind == "tesla_coil":
        h = float(p.get("height", 26.0))
        r = float(p.get("radius", 7.0))
        cm = p.get("material", "copper_pipe")
        bm = p.get("base_material", "console_dark")
        gm = p.get("glow_material", "holo_cyan")
        canvas.draw_cylinder(cx, y0, y0 + 5.0, cz, r, bm, oid, fid, steps=8)
        canvas.draw_cylinder(cx, y0 + 4.5, y0 + h * 0.74, cz, r * 0.32, "rail_iron", oid, fid, steps=8, z_bias=0.06)
        # 4 stacked copper induction rings
        for k in range(4):
            ry = y0 + 6.5 + k * ((h * 0.72 - 8.0) / 3.5)
            rr = r * (0.76 - k * 0.08)
            canvas.draw_cylinder(cx, ry, ry + 1.8, cz, rr, cm, oid, fid, steps=10, z_bias=0.12 + k * 0.02)
        # Terminal toroid collar + glowing electric orb + crackling arc spikes
        orb_y = y0 + h * 0.86
        canvas.draw_cylinder(cx, orb_y - 2.2, orb_y - 0.6, cz, r * 0.62, "brass_gear", oid, fid, steps=10, z_bias=0.20)
        canvas.draw_ellipsoid((cx, orb_y + 0.8, cz), r * 0.46, r * 0.46, r * 0.46, gm, oid, fid, z_bias=0.25)
        for ang_a in (0.4, 2.5, 4.6):
            mid_pt = (cx + r * 0.72 * math.cos(ang_a), orb_y + 2.6, cz + r * 0.72 * math.sin(ang_a))
            tip_pt = (cx + r * 1.25 * math.cos(ang_a + 0.22), orb_y + 4.4, cz + r * 1.25 * math.sin(ang_a + 0.22))
            canvas.draw_limb((cx, orb_y + 0.8, cz), mid_pt, 0.75, 0.55, gm, oid, fid, steps=4, z_bias=0.28)
            canvas.draw_limb(mid_pt, tip_pt, 0.55, 0.20, "cloud_white", oid, fid, steps=4, z_bias=0.30)

    elif kind == "train_car":
        h = float(p.get("height", 18.5))
        u_half = float(p.get("rx", 24.0)) if axis == "x" else float(p.get("rz", 24.0))
        v_half = float(p.get("rz", 8.5)) if axis == "x" else float(p.get("rx", 8.5))
        tm = p.get("material", "rail_steel")
        sm = p.get("stripe_material", "torii_red")
        wm = p.get("window_material", "neon_amber")
        # Undercarriage wheel bogies
        for bu in (-u_half * 0.58, u_half * 0.58):
            box_uv(bu - 4.2, y0, -v_half * 0.78, bu + 4.2, y0 + 3.2, v_half * 0.78, "console_dark", zb=0.02)
        # Main sleek car body + bold livery stripe
        box_uv(-u_half, y0 + 2.8, -v_half, u_half, y0 + h * 0.80, v_half, tm, zb=0.06)
        box_uv(-u_half - 0.15, y0 + h * 0.34, -v_half - 0.15, u_half + 0.15, y0 + h * 0.46, v_half + 0.15, sm, zb=0.10)
        # Beveled curved subway roof crown + HVAC vent units
        roof_bot = [(-u_half, -v_half), (u_half, -v_half), (u_half, v_half), (-u_half, v_half)]
        roof_top = [(-u_half * 0.96, -v_half * 0.72), (u_half * 0.96, -v_half * 0.72), (u_half * 0.96, v_half * 0.72), (-u_half * 0.96, v_half * 0.72)]
        canvas.draw_tapered_poly(poly_uv(roof_bot), poly_uv(roof_top), y0 + h * 0.80, y0 + h, tm, oid, fid, z_bias=0.12)
        for vu in (-u_half * 0.45, u_half * 0.45):
            box_uv(vu - 3.6, y0 + h - 0.2, -v_half * 0.42, vu + 3.6, y0 + h + 1.4, v_half * 0.42, "console_dark", zb=0.15)
        # Row of glowing passenger windows on camera-facing side (+V) + headlights on front nose (+U)
        n_win = max(3, int(round(u_half * 2.0 / 9.5)))
        span = (u_half * 2.0 - 5.0) / float(n_win)
        for i in range(n_win):
            wu0 = -u_half + 2.5 + i * span + 0.9
            wu1 = wu0 + span - 1.8
            box_uv(wu0, y0 + h * 0.50, v_half - 0.4, wu1, y0 + h * 0.72, v_half + 0.22, wm, zb=0.18)
        # Front cab windshield + twin glowing headlights
        box_uv(u_half - 0.4, y0 + h * 0.50, -v_half * 0.65, u_half + 0.22, y0 + h * 0.74, v_half * 0.65, wm, zb=0.18)
        for sv in (-v_half * 0.48, v_half * 0.48):
            box_uv(u_half - 0.2, y0 + h * 0.26, sv - 1.0, u_half + 0.35, y0 + h * 0.36, sv + 1.0, "crystal_gold", zb=0.20)

    elif kind == "cafe_table_set":
        # Real-world round pedestal bistro/study table + 3-4 tucked wooden chairs + table props!
        tr = float(p.get("table_r", 6.2))
        th = float(p.get("table_h", 8.2))
        tm = p.get("material", "wood_furniture")
        cm = p.get("chair_material", "wood_dark")
        # Pedestal base + post + round tabletop
        canvas.draw_cylinder(cx, y0, y0 + 1.2, cz, tr * 0.46, cm, oid, fid, steps=10, z_bias=0.02)
        canvas.draw_cylinder(cx, y0 + 1.0, y0 + th - 1.2, cz, tr * 0.16, cm, oid, fid, steps=8, z_bias=0.04)
        canvas.draw_cylinder(cx, y0 + th - 1.3, y0 + th, cz, tr, tm, oid, fid, steps=14, z_bias=0.08)
        # Subtle cup / open book / small lamp silhouette on tabletop
        if p.get("has_lamp", False):
            canvas.draw_cylinder(cx, y0 + th, y0 + th + 2.6, cz, 0.9, "brass_gear", oid, fid, steps=6, z_bias=0.14)
            canvas.draw_cylinder(cx, y0 + th + 2.4, y0 + th + 4.4, cz, 1.8, "hearth_glow", oid, fid, steps=8, z_bias=0.16)
        else:
            canvas.draw_box(cx - 2.2, y0 + th, cz - 1.4, cx + 0.8, y0 + th + 0.8, cz + 1.2, "wall_cream", oid, fid, z_bias=0.13)
            canvas.draw_cylinder(cx + 2.2, y0 + th, y0 + th + 1.5, cz - 1.0, 0.9, "wall_cream", oid, fid, steps=6, z_bias=0.14)
        # 3 or 4 wooden bistro chairs arranged around perimeter
        chair_degs = p.get("chair_degs", [35, 145, 225, 315])
        cdist = tr + 3.4
        for deg in chair_degs:
            ang = math.radians(deg)
            chx = cx + cdist * math.cos(ang)
            chz = cz + cdist * math.sin(ang)
            # Seat + legs
            canvas.draw_box(chx - 2.3, y0 + 4.4, chz - 2.3, chx + 2.3, y0 + 5.4, chz + 2.3, tm, oid, fid, z_bias=0.06)
            for lx in (-1.8, 1.8):
                for lz in (-1.8, 1.8):
                    canvas.draw_box(chx + lx - 0.45, y0, chz + lz - 0.45, chx + lx + 0.45, y0 + 4.6, chz + lz + 0.45, cm, oid, fid, z_bias=0.03)
            # Backrest on outer rim facing table center
            bx = chx + 1.9 * math.cos(ang)
            bz = chz + 1.9 * math.sin(ang)
            canvas.draw_box(bx - 1.8, y0 + 5.2, bz - 1.8, bx + 1.8, y0 + 10.6, bz + 1.8, tm, oid, fid, z_bias=0.09)

    elif kind == "long_study_table":
        # Real-world communal oak study/reading table with rounded ends, 6 chairs, 3 lamps & books!
        u_half = float(p.get("rx", 18.0)) if axis == "x" else float(p.get("rz", 18.0))
        v_half = float(p.get("rz", 6.5)) if axis == "x" else float(p.get("rx", 6.5))
        th = float(p.get("table_h", 8.6))
        tm = p.get("material", "wood_furniture")
        cm = p.get("chair_material", "wood_dark")
        # Support trestle legs
        for lu in (-u_half * 0.65, u_half * 0.65):
            box_uv(lu - 1.4, y0, -v_half * 0.72, lu + 1.4, y0 + th - 1.2, v_half * 0.72, cm, zb=0.03)
        # Pill-shaped tabletop (center rect + rounded end caps)
        box_uv(-u_half + v_half * 0.55, y0 + th - 1.5, -v_half, u_half - v_half * 0.55, y0 + th, v_half, tm, zb=0.07)
        for eu in (-u_half + v_half * 0.55, u_half - v_half * 0.55):
            ex, ez = (cx + eu, cz) if axis == "x" else (cx, cz + eu)
            canvas.draw_cylinder(ex, y0 + th - 1.5, y0 + th, ez, v_half, tm, oid, fid, steps=12, z_bias=0.07)
        # 3 warm brass reading lamps + laptop/book stacks along centerline
        for lu in (-u_half * 0.52, 0.0, u_half * 0.52):
            lx, lz = (cx + lu, cz) if axis == "x" else (cx, cz + lu)
            canvas.draw_cylinder(lx, y0 + th, y0 + th + 2.4, lz, 0.85, "brass_gear", oid, fid, steps=6, z_bias=0.14)
            canvas.draw_cylinder(lx, y0 + th + 2.2, y0 + th + 4.3, lz, 1.8, "hearth_glow", oid, fid, steps=8, z_bias=0.16)
        box_uv(-3.2, y0 + th, -2.5, 2.5, y0 + th + 1.0, 2.5, "rail_steel", zb=0.12)
        box_uv(u_half * 0.25, y0 + th, -2.2, u_half * 0.25 + 4.2, y0 + th + 1.6, 1.8, "book_band", zb=0.12)
        # 6 chairs (3 per long side)
        n_side = int(p.get("chairs_per_side", 3))
        for side in (-1, 1):
            for k in range(n_side):
                fu = -u_half * 0.62 + (u_half * 1.24) * (k / max(1.0, float(n_side - 1)))
                fv = side * (v_half + 3.2)
                box_uv(fu - 2.2, y0 + 4.4, fv - 2.0, fu + 2.2, y0 + 5.4, fv + 2.0, tm, zb=0.05)
                box_uv(fu - 1.8, y0, fv - 1.6, fu + 1.8, y0 + 4.5, fv + 1.6, cm, zb=0.02)
                # Backrest away from table
                bv0, bv1 = (fv + 1.0, fv + 2.4) if side > 0 else (fv - 2.4, fv - 1.0)
                box_uv(fu - 2.2, y0 + 5.2, bv0, fu + 2.2, y0 + 10.6, bv1, tm, zb=0.08)

    elif kind == "planter_bench":
        # Real-world circular stone atrium planter + wrap-around curved wood bench + central hero tree!
        r_bench = float(p.get("bench_r", 15.5))
        r_planter = float(p.get("planter_r", 10.2))
        tree_h = float(p.get("height", 44.0))
        canopy_r = float(p.get("canopy_r", 17.5))
        # Outer curved wooden wrap-around bench ring
        canvas.draw_cylinder(cx, y0, y0 + 4.6, cz, r_bench, "wood_furniture", oid, fid, steps=18, z_bias=0.02)
        canvas.draw_cylinder(cx, y0 + 4.2, y0 + 5.6, cz, r_bench + 0.5, "wood_stair", oid, fid, steps=18, z_bias=0.05)
        # Inner raised circular stone planter wall + lush mossy garden soil bed
        canvas.draw_cylinder(cx, y0 + 4.5, y0 + 9.2, cz, r_planter, "planter", oid, fid, steps=16, z_bias=0.08)
        canvas.draw_cylinder(cx, y0 + 8.6, y0 + 9.8, cz, r_planter * 0.84, "grass_lush", oid, fid, steps=14, z_bias=0.11)
        # Organic branching trunk & lush sunlit 3-tier courtyard tree canopy
        canvas.draw_limb((cx, y0 + 9.2, cz), (cx, y0 + tree_h * 0.56, cz), 2.8, 1.5, "tree_trunk", oid, fid, steps=10, z_bias=0.14)
        for bx, bz, bh_f in ((-3.5, 1.8, 0.62), (3.4, -2.0, 0.64), (0.8, 3.6, 0.58)):
            canvas.draw_limb((cx, y0 + tree_h * 0.42, cz), (cx + bx, y0 + tree_h * bh_f, cz + bz), 1.4, 0.8, "tree_trunk", oid, fid, steps=6, z_bias=0.16)
        cy_can = y0 + tree_h * 0.72
        for ox, oy_o, oz, cr, mat_c in (
            (0.0, 0.0, 0.0, canopy_r * 0.82, "foliage_mid"),
            (-canopy_r * 0.42, -2.5, canopy_r * 0.22, canopy_r * 0.58, "foliage_dark"),
            (canopy_r * 0.42, -1.5, -canopy_r * 0.22, canopy_r * 0.60, "foliage_mid"),
            (0.0, canopy_r * 0.32, -canopy_r * 0.18, canopy_r * 0.62, "foliage_light"),
            (-canopy_r * 0.25, canopy_r * 0.20, -canopy_r * 0.35, canopy_r * 0.48, "foliage_light"),
            (canopy_r * 0.22, -3.2, canopy_r * 0.38, canopy_r * 0.50, "foliage_dark"),
        ):
            canvas.draw_ellipsoid((cx + ox, cy_can + oy_o, cz + oz), cr, cr * 0.66, cr, mat_c, oid, fid, z_bias=0.20)

    elif kind == "espresso_counter":
        # Real-world curved café espresso bar / reception counter with brass espresso machine & pastry case!
        u_half = float(p.get("rx", 18.0)) if axis == "x" else float(p.get("rz", 18.0))
        v_half = float(p.get("rz", 5.8)) if axis == "x" else float(p.get("rx", 5.8))
        ch = float(p.get("height", 11.5))
        front_m = p.get("material", "rail_teal")
        top_m = p.get("top_material", "wood_furniture")
        # Curved counter base + rounded ends
        box_uv(-u_half + v_half * 0.6, y0, -v_half, u_half - v_half * 0.6, y0 + ch - 1.4, v_half, front_m, zb=0.04)
        for eu in (-u_half + v_half * 0.6, u_half - v_half * 0.6):
            ex, ez = (cx + eu, cz) if axis == "x" else (cx, cz + eu)
            canvas.draw_cylinder(ex, y0, y0 + ch - 1.4, ez, v_half, front_m, oid, fid, steps=12, z_bias=0.04)
        # Overhanging warm oak countertop
        box_uv(-u_half + v_half * 0.6, y0 + ch - 1.5, -v_half - 0.7, u_half - v_half * 0.6, y0 + ch, v_half + 0.7, top_m, zb=0.09)
        for eu in (-u_half + v_half * 0.6, u_half - v_half * 0.6):
            ex, ez = (cx + eu, cz) if axis == "x" else (cx, cz + eu)
            canvas.draw_cylinder(ex, y0 + ch - 1.5, y0 + ch, ez, v_half + 0.7, top_m, oid, fid, steps=12, z_bias=0.09)
        # Brass espresso machine + glass pastry display case + cups on top!
        box_uv(-u_half * 0.56, y0 + ch, -v_half * 0.55, -u_half * 0.08, y0 + ch + 6.4, v_half * 0.45, "brass_gear", zb=0.14)
        box_uv(-u_half * 0.48, y0 + ch + 4.8, -v_half * 0.3, -u_half * 0.16, y0 + ch + 7.2, v_half * 0.2, "hearth_glow", zb=0.17)
        # Glass pastry vitrine on the other half
        box_uv(u_half * 0.06, y0 + ch, -v_half * 0.55, u_half * 0.56, y0 + ch + 5.6, v_half * 0.55, "window_glass", zb=0.14)
        box_uv(u_half * 0.12, y0 + ch + 1.0, -v_half * 0.35, u_half * 0.50, y0 + ch + 2.4, v_half * 0.35, "cushion", zb=0.16)
        # Small potted herb on far end
        ex_p, ez_p = (cx + u_half * 0.76, cz) if axis == "x" else (cx, cz + u_half * 0.76)
        canvas.draw_cylinder(ex_p, y0 + ch, y0 + ch + 2.2, ez_p, 1.4, "cushion", oid, fid, steps=6, z_bias=0.15)
        canvas.draw_ellipsoid((ex_p, y0 + ch + 3.2, ez_p), 2.0, 1.8, 2.0, "foliage_mid", oid, fid, z_bias=0.17)

    elif kind == "rolling_cart":
        # Compact 2-tier wheeled wooden pastry/book trolley!
        u_half = float(p.get("rx", 5.8)) if axis == "x" else float(p.get("rz", 5.8))
        v_half = float(p.get("rz", 3.4)) if axis == "x" else float(p.get("rx", 3.4))
        ch = float(p.get("height", 11.5))
        tm = p.get("material", "wood_furniture")
        # 4 corner upright posts + handles
        for su in (-u_half + 0.6, u_half - 0.6):
            for sv in (-v_half + 0.6, v_half - 0.6):
                box_uv(su - 0.5, y0 + 1.2, sv - 0.5, su + 0.5, y0 + ch, sv + 0.5, "rail_iron", zb=0.05)
        # Lower & upper trays + books/pastries
        box_uv(-u_half, y0 + 2.4, -v_half, u_half, y0 + 3.4, v_half, tm, zb=0.08)
        box_uv(-u_half + 0.8, y0 + 3.4, -v_half + 0.6, u_half - 0.8, y0 + 6.4, v_half - 0.6, "book_band", zb=0.10)
        box_uv(-u_half, y0 + 7.4, -v_half, u_half, y0 + 8.4, v_half, tm, zb=0.09)
        box_uv(-u_half + 0.8, y0 + 8.4, -v_half + 0.6, u_half - 0.8, y0 + 11.0, v_half - 0.6, "book_band", zb=0.12)

    elif kind == "slatted_screen":
        # Curved vertical wooden-slat privacy booth screen (tucked under 2F balcony!)
        sc_cx, sc_cz = float(p["center"][0]), float(p["center"][1])
        r = float(p.get("radius", 16.0))
        deg0, deg1 = float(p.get("deg0", 15.0)), float(p.get("deg1", 105.0))
        sh = float(p.get("height", 36.0))
        n_slats = int(p.get("slats", 11))
        sm = p.get("material", "wood_dark")
        # Curved top & bottom rails
        pts = [(sc_cx + r * math.cos(math.radians(deg0 + (deg1 - deg0) * (k / float(n_slats)))),
                sc_cz + r * math.sin(math.radians(deg0 + (deg1 - deg0) * (k / float(n_slats)))))
               for k in range(n_slats + 1)]
        for k in range(n_slats):
            a, b = pts[k], pts[k + 1]
            dx, dz = b[0] - a[0], b[1] - a[1]
            L = max(0.2, math.hypot(dx, dz))
            nx, nz = -dz / L * 0.8, dx / L * 0.8
            q = [(a[0] - nx, a[1] - nz), (a[0] + nx, a[1] + nz), (b[0] + nx, b[1] + nz), (b[0] - nx, b[1] - nz)]
            canvas.draw_prism_poly(q, y0, y0 + 2.2, sm, oid, fid, z_bias=0.06)
            canvas.draw_prism_poly(q, y0 + sh - 2.2, y0 + sh, sm, oid, fid, z_bias=0.08)
        for px, pz in pts:
            canvas.draw_box(px - 0.7, y0 + 1.8, pz - 0.7, px + 0.7, y0 + sh - 1.8, pz + 0.7, sm, oid, fid, z_bias=0.07)

    elif kind == "bleacher_steps":
        # Wide stepped wooden amphitheater reading/lounge seating tiers with colorful cushions!
        u_half = float(p.get("rx", 24.0)) if axis == "x" else float(p.get("rz", 24.0))
        v_half = float(p.get("rz", 16.0)) if axis == "x" else float(p.get("rx", 16.0))
        bh = float(p.get("height", 28.0))
        tiers = int(p.get("tiers", 4))
        bm = p.get("material", "wood_stair")
        cush_mats = ("torii_red", "rail_teal", "gold_trim", "cushion")
        asc_dir = float(p.get("ascend_sign", -1.0))  # -1 ascends toward -v (back wall)
        step_v = (v_half * 2.0) / float(tiers)
        for i in range(tiers):
            th_i = bh * ((i + 1) / float(tiers))
            if asc_dir < 0:
                v0_i = v_half - (i + 1) * step_v
                v1_i = v_half - i * step_v
            else:
                v0_i = -v_half + i * step_v
                v1_i = -v_half + (i + 1) * step_v
            box_uv(-u_half, y0, v0_i, u_half, y0 + th_i, v1_i, bm, zb=0.04)
            # 2 colorful tufted floor cushions per tier!
            for k, u_frac in enumerate((-0.48, 0.34)):
                cu = u_half * u_frac + (3.2 if (i % 2 == 1) else -2.0)
                cm_i = cush_mats[(i * 2 + k) % len(cush_mats)]
                box_uv(cu - 4.2, y0 + th_i, 0.5 * (v0_i + v1_i) - 2.4, cu + 4.2, y0 + th_i + 1.8, 0.5 * (v0_i + v1_i) + 2.4, cm_i, zb=0.10)

    elif kind == "hearth_fireplace":
        # V6.2 Grand carved stone fireplace / brick oven with firebox, glowing fire, mantel, candles & chimney!
        u_half = float(p.get("rx", 13.0)) if axis == "x" else float(p.get("rz", 13.0))
        v_half = float(p.get("rz", 6.2)) if axis == "x" else float(p.get("rx", 6.2))
        hh = float(p.get("height", 44.0))
        sm = p.get("material", "stone_cliff")
        mm = p.get("mantel_material", "wood_dark")
        # Raised stone hearth apron & twin stone jamb columns
        box_uv(-u_half - 1.6, y0, -v_half, u_half + 1.6, y0 + 2.4, v_half + 2.6, "floor_stone", zb=0.03)
        box_uv(-u_half, y0 + 2.0, -v_half, -u_half * 0.48, y0 + 18.0, v_half, sm, zb=0.06)
        box_uv(u_half * 0.48, y0 + 2.0, -v_half, u_half, y0 + 18.0, v_half, sm, zb=0.06)
        box_uv(-u_half, y0 + 2.0, -v_half, u_half, y0 + 18.0, -v_half * 0.25, "wood_dark", zb=0.05)
        # Glowing firebox embers & stacked burning logs + hanging kettle
        box_uv(-u_half * 0.46, y0 + 2.4, -v_half * 0.25, u_half * 0.46, y0 + 6.2, v_half * 0.62, "lava_bright", zb=0.09)
        box_uv(-u_half * 0.34, y0 + 5.6, -v_half * 0.10, u_half * 0.34, y0 + 11.4, v_half * 0.42, "hearth_glow", zb=0.11)
        if p.get("has_kettle", True):
            canvas.draw_ellipsoid((cx, y0 + 11.8, cz), 3.0, 2.5, 3.0, "rail_iron", oid, fid, z_bias=0.14)
        # Heavy carved timber mantel beam + brass candlesticks & jars
        box_uv(-u_half - 1.4, y0 + 17.5, -v_half - 0.6, u_half + 1.4, y0 + 20.6, v_half + 1.2, mm, zb=0.10)
        for cu in (-u_half * 0.68, u_half * 0.68):
            lx, lz = (cx + cu, cz) if axis == "x" else (cx, cz + cu)
            canvas.draw_cylinder(lx, y0 + 20.6, y0 + 23.6, lz, 0.9, "brass_gear", oid, fid, steps=6, z_bias=0.14)
            canvas.draw_cylinder(lx, y0 + 23.4, y0 + 25.0, lz, 1.1, "hearth_glow", oid, fid, steps=6, z_bias=0.15)
        # Tapered stone chimney breast rising cleanly to ceiling
        box_uv(-u_half * 0.78, y0 + 20.4, -v_half, u_half * 0.78, y0 + hh * 0.72, v_half * 0.70, sm, zb=0.07)
        box_uv(-u_half * 0.56, y0 + hh * 0.70, -v_half, u_half * 0.56, y0 + hh, v_half * 0.48, sm, zb=0.07)

    elif kind == "tavern_bar_counter":
        # V6.2 Bustling oak taproom bar counter with brass taps, wooden kegs, glowing lantern, mugs & 4 barstools!
        u_half = float(p.get("rx", 22.0)) if axis == "x" else float(p.get("rz", 22.0))
        v_half = float(p.get("rz", 5.8)) if axis == "x" else float(p.get("rx", 5.8))
        ch = float(p.get("height", 11.8))
        bm = p.get("material", "wood_dark")
        tm = p.get("top_material", "wood_furniture")
        # Paneled oak counter body & brass footrail + overhanging thick timber top
        box_uv(-u_half, y0, -v_half, u_half, y0 + ch - 1.5, v_half, bm, zb=0.05)
        box_uv(-u_half - 0.8, y0 + ch - 1.6, -v_half - 0.9, u_half + 0.8, y0 + ch, v_half + 0.9, tm, zb=0.09)
        # Stacked oak ale barrel on one end + brass beer tap tower + warm glowing bar lantern + foamy tankards
        k_u = -u_half * 0.72
        kx, kz = (cx + k_u, cz) if axis == "x" else (cx, cz + k_u)
        canvas.draw_cylinder(kx, y0 + ch, y0 + ch + 6.2, kz, 3.2, "wood_furniture", oid, fid, steps=10, z_bias=0.13)
        box_uv(-u_half * 0.16, y0 + ch, -v_half * 0.35, u_half * 0.16, y0 + ch + 6.0, v_half * 0.35, "brass_gear", zb=0.14)
        l_u = u_half * 0.68
        lx, lz = (cx + l_u, cz) if axis == "x" else (cx, cz + l_u)
        canvas.draw_cylinder(lx, y0 + ch, y0 + ch + 4.8, lz, 1.6, "hearth_glow", oid, fid, steps=8, z_bias=0.15)
        for mu in (-u_half * 0.35, u_half * 0.34, u_half * 0.46):
            mx, mz = (cx + mu, cz) if axis == "x" else (cx, cz + mu)
            canvas.draw_cylinder(mx, y0 + ch, y0 + ch + 2.2, mz, 1.0, "gold_trim", oid, fid, steps=6, z_bias=0.14)
        # Row of 4 round wooden barstools tucked neatly on camera-facing (+V) side
        stool_side = float(p.get("stool_side", 1.0))
        for k in range(4):
            su = -u_half * 0.68 + (u_half * 1.36) * (k / 3.0)
            sv = stool_side * (v_half + 3.6)
            sx, sz = (cx + su, cz + sv) if axis == "x" else (cx + sv, cz + su)
            canvas.draw_cylinder(sx, y0, y0 + 6.4, sz, 1.2, bm, oid, fid, steps=6, z_bias=0.04)
            canvas.draw_cylinder(sx, y0 + 6.2, y0 + 7.4, sz, 2.4, tm, oid, fid, steps=8, z_bias=0.08)

    elif kind == "banquet_booth_set":
        # V6.2 Real-world medieval tavern/guild oak table + flanking timber benches + glowing candle & tankards!
        u_half = float(p.get("rx", 13.5)) if axis == "x" else float(p.get("rz", 13.5))
        v_half = float(p.get("rz", 5.8)) if axis == "x" else float(p.get("rx", 5.8))
        th = float(p.get("table_h", 8.6))
        tm = p.get("material", "wood_furniture")
        dm = p.get("bench_material", "wood_dark")
        for lu in (-u_half * 0.68, u_half * 0.68):
            box_uv(lu - 1.2, y0, -v_half * 0.72, lu + 1.2, y0 + th - 1.2, v_half * 0.72, dm, zb=0.03)
        box_uv(-u_half, y0 + th - 1.4, -v_half, u_half, y0 + th, v_half, tm, zb=0.08)
        # Tabletop centerpiece: glowing candle, open map/scroll & mugs
        canvas.draw_cylinder(cx, y0 + th, y0 + th + 3.4, cz, 0.9, "hearth_glow", oid, fid, steps=6, z_bias=0.14)
        box_uv(-u_half * 0.56, y0 + th, -2.2, -u_half * 0.16, y0 + th + 0.6, 2.2, "wall_cream", zb=0.12)
        box_uv(u_half * 0.28, y0 + th, -1.8, u_half * 0.58, y0 + th + 1.2, 1.8, "cushion", zb=0.12)
        # 2 flanking long oak benches on both sides
        for side in (-1, 1):
            bv = side * (v_half + 3.4)
            box_uv(-u_half * 0.88, y0 + 4.4, bv - 2.0, u_half * 0.88, y0 + 5.6, bv + 2.0, tm, zb=0.06)
            for lu in (-u_half * 0.62, u_half * 0.62):
                box_uv(lu - 1.0, y0, bv - 1.4, lu + 1.0, y0 + 4.5, bv + 1.4, dm, zb=0.03)

    elif kind == "quest_board":
        # V6.2 Tall adventurer guild bounty notice board with parchment posters & warm lantern!
        u_half = float(p.get("rx", 9.5)) if axis == "x" else float(p.get("rz", 9.5))
        v_half = float(p.get("rz", 2.2)) if axis == "x" else float(p.get("rx", 2.2))
        qh = float(p.get("height", 23.0))
        for su in (-u_half + 1.0, u_half - 1.0):
            box_uv(su - 1.1, y0, -v_half, su + 1.1, y0 + qh, v_half, "wood_dark", zb=0.05)
        box_uv(-u_half, y0 + 7.0, -v_half * 0.7, u_half, y0 + qh - 2.4, v_half * 0.7, "wood_furniture", zb=0.07)
        box_uv(-u_half - 1.2, y0 + qh - 2.6, -v_half * 1.4, u_half + 1.2, y0 + qh + 1.2, v_half * 1.4, "wood_dark", zb=0.10)
        # Pinned parchment bounty flyers
        for pu, py_o in ((-u_half * 0.52, 14.0), (0.0, 12.5), (u_half * 0.48, 14.5), (-u_half * 0.24, 9.2)):
            box_uv(pu - 2.1, y0 + py_o, -v_half * 0.9, pu + 2.1, y0 + py_o + 3.6, v_half * 0.9, "wall_cream", zb=0.12)
        # Hanging lantern on top corner
        lx, lz = (cx + u_half + 1.2, cz) if axis == "x" else (cx, cz + u_half + 1.2)
        canvas.draw_cylinder(lx, y0 + qh - 5.2, y0 + qh - 1.4, lz, 1.5, "hearth_glow", oid, fid, steps=8, z_bias=0.15)

    elif kind == "alchemy_workbench":
        # V6.2 Crowded apothecary/alchemy timber bench with tiered bottle rack, glowing potion flasks & alembic!
        u_half = float(p.get("rx", 16.0)) if axis == "x" else float(p.get("rz", 16.0))
        v_half = float(p.get("rz", 5.8)) if axis == "x" else float(p.get("rx", 5.8))
        ch = float(p.get("height", 10.6))
        box_uv(-u_half, y0, -v_half, u_half, y0 + ch - 1.2, v_half, "wood_dark", zb=0.04)
        box_uv(-u_half - 0.6, y0 + ch - 1.4, -v_half - 0.6, u_half + 0.6, y0 + ch, v_half + 0.6, "wood_furniture", zb=0.08)
        # Back upright reagent shelf filled with glowing emerald/cyan/amber flasks!
        box_uv(-u_half * 0.92, y0 + ch, -v_half, u_half * 0.92, y0 + ch + 11.5, -v_half * 0.42, "wood_shelf", zb=0.09)
        for k, (fu, col_m) in enumerate(((-u_half * 0.65, "crystal_cyan"), (-u_half * 0.25, "crystal_purple"), (u_half * 0.18, "crystal_gold"), (u_half * 0.60, "crystal_cyan"))):
            fx, fz = (cx + fu, cz - v_half * 0.2) if axis == "x" else (cx - v_half * 0.2, cz + fu)
            canvas.draw_cylinder(fx, y0 + ch + 3.2, y0 + ch + 6.4, fz, 1.4, col_m, oid, fid, steps=8, z_bias=0.14)
        # Hero copper distillation alembic + glowing bubbling emerald cauldron flask on main deck!
        ax, az = (cx - u_half * 0.35, cz + 0.8) if axis == "x" else (cx + 0.8, cz - u_half * 0.35)
        canvas.draw_cylinder(ax, y0 + ch, y0 + ch + 2.4, az, 2.6, "brass_gear", oid, fid, steps=8, z_bias=0.13)
        canvas.draw_ellipsoid((ax, y0 + ch + 4.4, az), 3.0, 3.0, 3.0, "crystal_cyan", oid, fid, z_bias=0.16)
        # Open glowing grimoire on right half
        box_uv(u_half * 0.14, y0 + ch, -1.8, u_half * 0.64, y0 + ch + 1.4, 2.4, "wall_cream", zb=0.13)

    elif kind == "ramen_izakaya_stall":
        # V6.2 Detailed Japanese / Cyberpunk night ramen yatai stall with pitched roof, noren curtains, lanterns, steaming pot & stools!
        u_half = float(p.get("rx", 19.0)) if axis == "x" else float(p.get("rz", 19.0))
        v_half = float(p.get("rz", 8.5)) if axis == "x" else float(p.get("rx", 8.5))
        sh = float(p.get("height", 26.0))
        rm = p.get("roof_material", "torii_red")
        # Back timber kitchen shell + front serving counter
        box_uv(-u_half, y0, -v_half, u_half, y0 + sh * 0.74, -v_half * 0.20, "wood_dark", zb=0.05)
        box_uv(-u_half, y0, -v_half * 0.15, u_half, y0 + 9.2, v_half * 0.55, "wood_furniture", zb=0.07)
        # Steaming steel broth cauldron & bowls on counter
        bx, bz = (cx - u_half * 0.38, cz) if axis == "x" else (cx, cz - u_half * 0.38)
        canvas.draw_cylinder(bx, y0 + 9.0, y0 + 13.6, bz, 3.6, "rail_steel", oid, fid, steps=10, z_bias=0.13)
        canvas.draw_cylinder(bx, y0 + 13.2, y0 + 14.0, bz, 3.0, "hearth_glow", oid, fid, steps=8, z_bias=0.15)
        # 4 corner posts + overhanging pitched eaves roof + noren hanging cloth banners
        for su in (-u_half + 1.0, u_half - 1.0):
            box_uv(su - 1.0, y0, v_half * 0.45 - 1.0, su + 1.0, y0 + sh * 0.78, v_half * 0.45 + 1.0, "wood_dark", zb=0.08)
        box_uv(-u_half - 2.2, y0 + sh * 0.74, -v_half - 1.2, u_half + 2.2, y0 + sh, v_half + 1.8, rm, zb=0.11)
        # Hanging red noren banner flaps + twin glowing paper lanterns!
        for k in range(4):
            nu0 = -u_half * 0.80 + k * (u_half * 0.42)
            box_uv(nu0, y0 + sh * 0.54, v_half * 0.48, nu0 + u_half * 0.34, y0 + sh * 0.74, v_half * 0.62, rm, zb=0.13)
        for lu in (-u_half - 0.6, u_half + 0.6):
            lx, lz = (cx + lu, cz + v_half * 0.55) if axis == "x" else (cx + v_half * 0.55, cz + lu)
            canvas.draw_ellipsoid((lx, y0 + sh * 0.60, lz), 2.1, 3.0, 2.1, "hearth_glow", oid, fid, z_bias=0.16)
        # 3 counter stools on front (+V) side
        for k in range(3):
            su = -u_half * 0.56 + k * (u_half * 0.56)
            sx, sz = (cx + su, cz + v_half + 2.2) if axis == "x" else (cx + v_half + 2.2, cz + su)
            canvas.draw_cylinder(sx, y0, y0 + 5.8, sz, 2.2, "wood_furniture", oid, fid, steps=8, z_bias=0.06)

    elif kind == "tea_pavilion_table":
        # V6.2 Low cedar Japanese tatami tea table with zabuton cushions, steaming teapot & miniature bonsai!
        u_half = float(p.get("rx", 9.5)) if axis == "x" else float(p.get("rz", 9.5))
        v_half = float(p.get("rz", 6.2)) if axis == "x" else float(p.get("rx", 6.2))
        th = float(p.get("table_h", 4.6))
        box_uv(-u_half, y0 + th - 1.2, -v_half, u_half, y0 + th, v_half, "wood_furniture", zb=0.08)
        for su in (-u_half + 1.4, u_half - 1.4):
            for sv in (-v_half + 1.2, v_half - 1.2):
                box_uv(su - 0.7, y0, sv - 0.7, su + 0.7, y0 + th - 1.0, sv + 0.7, "wood_dark", zb=0.04)
        # Steaming ceramic teapot + teacups + tiny potted bonsai
        canvas.draw_ellipsoid((cx - 1.8, y0 + th + 1.5, cz), 1.9, 1.5, 1.9, "rail_iron", oid, fid, z_bias=0.13)
        canvas.draw_cylinder(cx + 2.4, y0 + th, y0 + th + 1.3, cz + 0.8, 1.0, "wall_cream", oid, fid, steps=6, z_bias=0.13)
        # 2 colorful silk zabuton floor cushions
        for side in (-1, 1):
            zv = side * (v_half + 3.8)
            box_uv(-3.6, y0, zv - 2.6, 3.6, y0 + 1.6, zv + 2.6, "torii_red" if side > 0 else "rail_teal", zb=0.05)


def normalize_stair_axis(st):
    axis = st.get("ascend_axis")
    if axis in ("-z", "+z", "-x", "+x"):
        return axis
    if axis == "x":
        return "+x"
    if axis == "z":
        return "+z"
    x0, z0, x1, z1 = st["rect"]
    return "+x" if (x1 - x0) >= (z1 - z0) else "+z"


def stair_bridge_camber(st):
    if st.get("kind", "stairs") != "bridge":
        return 0.0
    style = str(st.get("style", "plank")).lower()
    if style in ("suspension", "chain", "rope"):
        return -abs(float(st.get("sag", 3.2)))
    if style in ("arch", "stone", "viaduct", "wood"):
        return float(st.get("arch_h", 4.8))
    return float(st.get("arch_h", 2.0))


def stair_rail_endpoints(st, floor_heights, side="near"):
    x0, z0, x1, z1 = st["rect"]
    y_lo, y_hi = floor_heights[st["from_floor"]], floor_heights[st["to_floor"]]
    axis = normalize_stair_axis(st)
    inset = 0.8
    if axis == "-z":
        rx = (x1 - inset) if side == "near" else (x0 + inset)
        return (rx, y_lo, z1), (rx, y_hi, z0)
    elif axis == "+z":
        rx = (x1 - inset) if side == "near" else (x0 + inset)
        return (rx, y_lo, z0), (rx, y_hi, z1)
    elif axis == "-x":
        rz = (z1 - inset) if side == "near" else (z0 + inset)
        return (x1, y_lo, rz), (x0, y_hi, rz)
    rz = (z1 - inset) if side == "near" else (z0 + inset)
    return (x0, y_lo, rz), (x1, y_hi, rz)


def _stair_sample_edge(x0, z0, x1, z1, axis, u):
    """Returns endpoints (a_xz, b_xz) across the width of a stair/ramp/bridge at fraction u in [0,1]."""
    if axis == "-z":
        z = z1 - (z1 - z0) * u
        return (x0, z), (x1, z)
    elif axis == "+z":
        z = z0 + (z1 - z0) * u
        return (x0, z), (x1, z)
    elif axis == "-x":
        x = x1 - (x1 - x0) * u
        return (x, z0), (x, z1)
    x = x0 + (x1 - x0) * u
    return (x, z0), (x, z1)


def render_stairs_body(canvas: SceneZCanvas, st, floor_heights, obj_id):
    x0, z0, x1, z1 = st["rect"]
    y_lo, y_hi = floor_heights[st["from_floor"]], floor_heights[st["to_floor"]]
    axis = normalize_stair_axis(st)
    kind = str(st.get("kind", "stairs")).lower()
    mat = st.get("material", "wood_stair")
    side_mat = st.get("side_material", mat)
    fid = int(st.get("from_floor", 0))
    top_c, right_c, left_c = get_mat(mat)
    _, s_right, s_left = get_mat(side_mat)

    if kind == "ramp":
        # Smooth sloped stone/earth/grass/plank ramp
        a0, b0 = _stair_sample_edge(x0, z0, x1, z1, axis, 0.0)
        a1, b1 = _stair_sample_edge(x0, z0, x1, z1, axis, 1.0)
        thick = float(st.get("thickness", 4.5))
        open_under = bool(st.get("open_under", False))
        yb0 = y_lo - thick if open_under else min(y_lo, y_hi) - float(st.get("base_depth", 3.0))
        yb1 = y_hi - thick if open_under else yb0
        # Sloped top deck
        canvas.draw_quad((a0[0], y_lo, a0[1]), (b0[0], y_lo, b0[1]), (b1[0], y_hi, b1[1]), (a1[0], y_hi, a1[1]), top_c, obj_id, fid, 1)
        # Side cliff/wedge faces
        canvas.draw_quad((a0[0], yb0, a0[1]), (a1[0], yb1, a1[1]), (a1[0], y_hi, a1[1]), (a0[0], y_lo, a0[1]), s_left, obj_id, fid, 3)
        canvas.draw_quad((b0[0], yb0, b0[1]), (b1[0], yb1, b1[1]), (b1[0], y_hi, b1[1]), (b0[0], y_lo, b0[1]), s_right, obj_id, fid, 2)
        # End caps
        canvas.draw_quad((a0[0], yb0, a0[1]), (b0[0], yb0, b0[1]), (b0[0], y_lo, b0[1]), (a0[0], y_lo, a0[1]), s_left, obj_id, fid, 3)
        canvas.draw_quad((a1[0], yb1, a1[1]), (b1[0], yb1, b1[1]), (b1[0], y_hi, b1[1]), (a1[0], y_hi, a1[1]), s_right, obj_id, fid, 2)
        # Optional stone/wood ribs along ramp
        if st.get("ribs", False):
            n_ribs = int(st.get("steps", 8))
            for i in range(1, n_ribs):
                u = i / float(n_ribs)
                ra, rb = _stair_sample_edge(x0, z0, x1, z1, axis, u)
                ry = y_lo + (y_hi - y_lo) * u
                canvas.draw_limb((ra[0], ry + 0.3, ra[1]), (rb[0], ry + 0.3, rb[1]), 0.5, 0.5, side_mat, obj_id, fid, steps=4, z_bias=0.12)

    elif kind == "bridge":
        style = str(st.get("style", "plank")).lower()
        segs = int(st.get("segments", 10))
        camber = stair_bridge_camber(st)
        thick = float(st.get("thickness", 3.6 if style in ("arch", "stone", "viaduct") else 2.6))
        pier_depth = float(st.get("pier_depth", 20.0))
        is_susp = style in ("suspension", "chain", "rope")
        is_stone_arch = style in ("arch", "stone", "viaduct")

        for i in range(segs):
            u0, u1 = i / float(segs), (i + 1) / float(segs)
            if is_susp:
                # Subtle gaps between suspension timber/iron planks
                u1_p = u0 + (u1 - u0) * 0.84
            else:
                u1_p = u1
            a0, b0 = _stair_sample_edge(x0, z0, x1, z1, axis, u0)
            a1, b1 = _stair_sample_edge(x0, z0, x1, z1, axis, u1_p)
            ya = y_lo + (y_hi - y_lo) * u0 + camber * math.sin(math.pi * u0)
            yb = y_lo + (y_hi - y_lo) * u1_p + camber * math.sin(math.pi * u1_p)
            # Deck top
            canvas.draw_quad((a0[0], ya, a0[1]), (b0[0], ya, b0[1]), (b1[0], yb, b1[1]), (a1[0], yb, a1[1]), top_c, obj_id, fid, 1)
            # Deck sides (with arched masonry spandrels for stone/viaduct bridges!)
            if is_stone_arch:
                y_base_min = min(y_lo, y_hi) - pier_depth
                arch_cut_a = y_base_min + (ya - thick - y_base_min) * (math.sin(math.pi * u0) ** 0.72)
                arch_cut_b = y_base_min + (yb - thick - y_base_min) * (math.sin(math.pi * u1_p) ** 0.72)
            else:
                arch_cut_a = ya - thick
                arch_cut_b = yb - thick
            canvas.draw_quad((a0[0], arch_cut_a, a0[1]), (a1[0], arch_cut_b, a1[1]), (a1[0], yb, a1[1]), (a0[0], ya, a0[1]), s_left, obj_id, fid, 3)
            canvas.draw_quad((b0[0], arch_cut_a, b0[1]), (b1[0], arch_cut_b, b1[1]), (b1[0], yb, b1[1]), (b0[0], ya, b0[1]), s_right, obj_id, fid, 2)

        if is_susp:
            # 4 end pylon posts + sagging suspension cables & vertical ropes on far side (and near if no separate near_rail)
            post_h = float(st.get("post_height", 16.0))
            cable_mat = st.get("cable_material", "rail_iron" if style == "chain" else "wood_dark")
            sides_to_draw = ["far"] if st.get("near_rail") else ["far", "near"]
            for sname in sides_to_draw:
                p0_3d, p1_3d = stair_rail_endpoints(st, floor_heights, side=sname)
                for px, py, pz in (p0_3d, p1_3d):
                    canvas.draw_box(px - 1.4, py - 2.0, pz - 1.4, px + 1.4, py + post_h, pz + 1.4, cable_mat, obj_id, fid, z_bias=0.14)
                c_segs = 8
                for k in range(c_segs):
                    t0, t1 = k / float(c_segs), (k + 1) / float(c_segs)
                    sag_top = abs(camber) * 1.45 + 3.0
                    c0 = (p0_3d[0] + (p1_3d[0] - p0_3d[0]) * t0, p0_3d[1] + (p1_3d[1] - p0_3d[1]) * t0 + post_h - 1.5 - sag_top * math.sin(math.pi * t0), p0_3d[2] + (p1_3d[2] - p0_3d[2]) * t0)
                    c1 = (p0_3d[0] + (p1_3d[0] - p0_3d[0]) * t1, p0_3d[1] + (p1_3d[1] - p0_3d[1]) * t1 + post_h - 1.5 - sag_top * math.sin(math.pi * t1), p0_3d[2] + (p1_3d[2] - p0_3d[2]) * t1)
                    canvas.draw_limb(c0, c1, 0.75, 0.75, cable_mat, obj_id, fid, steps=4, z_bias=0.18)
                    if k > 0:
                        deck_y = p0_3d[1] + (p1_3d[1] - p0_3d[1]) * t0 + camber * math.sin(math.pi * t0)
                        canvas.draw_limb((c0[0], deck_y, c0[2]), c0, 0.45, 0.45, cable_mat, obj_id, fid, steps=4, z_bias=0.16)
        elif st.get("pilings", False):
            # Optional timber support pilings under plank bridge
            for u in (0.15, 0.5, 0.85):
                pa, pb = _stair_sample_edge(x0, z0, x1, z1, axis, u)
                yd = y_lo + (y_hi - y_lo) * u + camber * math.sin(math.pi * u)
                for px, pz in (pa, pb):
                    canvas.draw_cylinder(px, min(y_lo, y_hi) - pier_depth, yd - 1.0, pz, 1.5, "wood_dark", obj_id, fid, steps=6, z_bias=-0.05)

    else:
        # Classic stepped stairs (100% V2 backward compatible)
        steps = int(st.get("steps", 10))
        for i in range(steps):
            u0, u1 = i / float(steps), (i + 1) / float(steps)
            step_top = y_lo + (y_hi - y_lo) * u1
            step_bot = max(y_lo, step_top - 6.5) if st.get("open_under", False) else y_lo
            if axis == "-z":
                canvas.draw_box(x0, step_bot, z1 - (z1 - z0) * u1, x1, step_top, z1 - (z1 - z0) * u0, mat, obj_id, fid)
            elif axis == "+z":
                canvas.draw_box(x0, step_bot, z0 + (z1 - z0) * u0, x1, step_top, z0 + (z1 - z0) * u1, mat, obj_id, fid)
            elif axis == "-x":
                canvas.draw_box(x1 - (x1 - x0) * u1, step_bot, z0, x1 - (x1 - x0) * u0, step_top, z1, mat, obj_id, fid)
            else:
                canvas.draw_box(x0 + (x1 - x0) * u0, step_bot, z0, x0 + (x1 - x0) * u1, step_top, z1, mat, obj_id, fid)

    far_rail = st.get("far_rail")
    if far_rail:
        rail_h = far_rail.get("height", 13.0) if isinstance(far_rail, dict) else 13.0
        rail_mat = far_rail.get("material", "rail_wood") if isinstance(far_rail, dict) else "rail_wood"
        p0_3d, p1_3d = stair_rail_endpoints(st, floor_heights, side="far")
        render_sloped_handrail(canvas, p0_3d, p1_3d, rail_h, 2.2, rail_mat, obj_id, fid, z_bias=0.15, camber=stair_bridge_camber(st))


# ---------------------------------------------------------------------------
# Scene Compiler V3 (Multi-tier terrains, cutouts, waterfalls, paths & 35+ props!)
# ---------------------------------------------------------------------------
def compile_scene_elements(bp):
    floor_heights = {f["id"]: float(f["y"]) for f in bp["floors"]}
    floor_overhang = {f["id"]: (f["id"] > 0 and bool(f.get("overhang_occluder", True))) for f in bp["floors"]}
    elements = []
    next_id = 1

    def add_el(el):
        nonlocal next_id
        el["obj_id"] = next_id
        next_id += 1
        elements.append(el)
        return el

    # 0) Optional recessed liquid planes (rects, regular polys, or arbitrary concave pts + rails/ripples)
    for idx, liq in enumerate(bp.get("liquids", [])):
        el_liq = {
            "name": liq.get("id", f"liquid_{idx}"),
            "kind": "liquid",
            "floor": -1,
            "spec": liq,
            "material": liq.get("material", "water_deep"),
            "occluder": False,
            "draggable": False,
            "is_mezzanine": False,
            "blocks": False,
        }
        if "pts" in liq or "cx" in liq or "poly" in liq:
            el_liq["poly"] = resolve_poly_pts(liq["poly"] if "poly" in liq else liq)
        else:
            el_liq["rect"] = liq["rect"]
        add_el(el_liq)

    # 1) Floors (all slabs, polys & cutout inner rim walls of the same floor share ONE obj_id!)
    for f in bp["floors"]:
        fid = f["id"]
        fy = float(f["y"])
        thick = float(f.get("thickness", 4.5))
        mat = f.get("material", "floor_wood" if fid == 0 else "floor_mezz")
        side_mat = f.get("side_material", None)
        shared_floor_oid = next_id
        next_id += 1
        is_mezz = floor_overhang[fid]
        floor_rects = f.get("rects", [])
        floor_polys = [resolve_poly_pts(poly) for poly in f.get("polys", [])]
        cut_rects = f.get("cutouts", [])
        cut_polys = [resolve_poly_pts(cp) for cp in f.get("cutout_polys", [])]
        cut_mask_fn = make_cutout_exclusion_fn(cut_rects, cut_polys)

        for idx, r in enumerate(floor_rects):
            elements.append({
                "obj_id": shared_floor_oid,
                "name": f"floor_{fid}_slab_{idx}",
                "kind": "floor_slab",
                "floor": fid,
                "box": [r[0], fy - thick, r[1], r[2], fy, r[3]],
                "material": mat,
                "side_material": side_mat,
                "cutout_mask_fn": cut_mask_fn,
                "occluder": False,
                "draggable": False,
                "is_mezzanine": is_mezz,
                "blocks": False,
            })
        for idx, pts in enumerate(floor_polys):
            elements.append({
                "obj_id": shared_floor_oid,
                "name": f"floor_{fid}_poly_{idx}",
                "kind": "floor_poly",
                "floor": fid,
                "poly": pts,
                "y0": fy - thick,
                "y1": fy,
                "material": mat,
                "side_material": side_mat,
                "cutout_mask_fn": cut_mask_fn,
                "occluder": False,
                "draggable": False,
                "is_mezzanine": is_mezz,
                "blocks": False,
            })
        if cut_rects or cut_polys:
            elements.append({
                "obj_id": shared_floor_oid,
                "name": f"floor_{fid}_cutout_rims",
                "kind": "floor_cutout_rims",
                "floor": fid,
                "y0": fy - thick,
                "y1": fy,
                "material": mat,
                "side_material": side_mat,
                "floor_rects": floor_rects,
                "floor_polys": floor_polys,
                "cutout_rects": cut_rects,
                "cutout_polys": cut_polys,
                "occluder": False,
                "draggable": False,
                "is_mezzanine": is_mezz,
                "blocks": False,
            })
        for idx, rug in enumerate(f.get("rugs", [])):
            if "pts" in rug or "cx" in rug or "poly" in rug:
                add_el({
                    "name": f"floor_{fid}_rug_{idx}",
                    "kind": "path",
                    "floor": fid,
                    "y": fy,
                    "spec": rug,
                    "poly": resolve_poly_pts(rug["poly"] if "poly" in rug else rug),
                    "material": rug.get("material", "floor_rug"),
                    "occluder": False,
                    "draggable": False,
                    "is_mezzanine": is_mezz,
                    "blocks": False,
                })
            else:
                rx0, rz0, rx1, rz1 = rug["rect"]
                add_el({
                    "name": f"floor_{fid}_rug_{idx}",
                    "kind": "rug",
                    "floor": fid,
                    "box": [rx0, fy, rz0, rx1, fy + 0.5, rz1],
                    "material": rug.get("material", "floor_rug"),
                    "occluder": False,
                    "draggable": False,
                    "is_mezzanine": is_mezz,
                    "blocks": False,
                })
        for idx, pth in enumerate(f.get("paths", [])):
            el_p = {
                "name": pth.get("id", f"floor_{fid}_path_{idx}"),
                "kind": "path",
                "floor": fid,
                "y": fy,
                "spec": pth,
                "material": pth.get("material", "dirt_trail"),
                "occluder": False,
                "draggable": False,
                "is_mezzanine": is_mezz,
                "blocks": False,
            }
            if "pts" in pth or "poly" in pth or ("cx" in pth and pth.get("style", "flat") == "flat"):
                el_p["poly"] = resolve_poly_pts(pth["poly"] if "poly" in pth else pth)
            add_el(el_p)

    # 1b) Top-level ground paths / tracks / astrolabe rings / gear spokes
    for idx, pth in enumerate(bp.get("paths", [])):
        fid = int(pth.get("floor", 0))
        fy = floor_heights.get(fid, 0.0)
        el_p = {
            "name": pth.get("id", f"path_{idx}"),
            "kind": "path",
            "floor": fid,
            "y": float(pth.get("y", fy)),
            "spec": pth,
            "material": pth.get("material", "dirt_trail"),
            "occluder": False,
            "draggable": False,
            "is_mezzanine": floor_overhang.get(fid, False),
            "blocks": False,
        }
        if "pts" in pth or "poly" in pth or ("cx" in pth and pth.get("style", "flat") == "flat"):
            el_p["poly"] = resolve_poly_pts(pth["poly"] if "poly" in pth else pth)
        add_el(el_p)

    # 1c) Waterfalls (cascading cliff foam curtains + splash pools)
    for idx, wf in enumerate(bp.get("waterfalls", [])):
        add_el({
            "name": wf.get("id", f"waterfall_{idx}"),
            "kind": "waterfall",
            "floor": int(wf.get("floor", 0)),
            "spec": wf,
            "occluder": False,
            "draggable": False,
            "is_mezzanine": False,
            "blocks": False,
        })

    # 2) Walls
    for w in bp.get("walls", []):
        add_el({
            "name": w["id"],
            "kind": "wall",
            "floor": w.get("floor", 0),
            "wall": w,
            "occluder": bool(w.get("occluder", False)),
            "draggable": False,
            "is_mezzanine": False,
            "blocks": False,
        })

    # 3) Stairs, Ramps & Bridges
    for st in bp.get("stairs", []):
        add_el({
            "name": st["id"],
            "kind": "stairs_body",
            "floor": int(st.get("from_floor", 0)),
            "stairs": st,
            "occluder": False,
            "draggable": False,
            "is_mezzanine": False,
            "blocks": False,
        })
        near_rail = st.get("near_rail")
        if near_rail:
            nr = near_rail if isinstance(near_rail, dict) else {"id": f"{st['id']}_near_rail"}
            p0_3d, p1_3d = stair_rail_endpoints(st, floor_heights, side="near")
            same_floor = (st["from_floor"] == st["to_floor"])
            add_el({
                "name": nr.get("id", f"{st['id']}_near_rail"),
                "kind": "stair_near_rail",
                "floor": int(st["from_floor"]) if same_floor else "stairs",
                "from_floor": int(st["from_floor"]),
                "to_floor": int(st["to_floor"]),
                "p0_3d": p0_3d,
                "p1_3d": p1_3d,
                "camber": stair_bridge_camber(st),
                "height": float(nr.get("height", 13.5)),
                "thickness": float(nr.get("thickness", 2.2)),
                "material": nr.get("material", "rail_teal"),
                "occluder": True,
                "draggable": False,
                "xray": bool(nr.get("xray", False)),
                "is_mezzanine": False,
                "blocks": False,
                "baseline_world": [[p0_3d[0], p0_3d[2]], [p1_3d[0], p1_3d[2]]],
                "baseline_y": floor_heights[st["from_floor"]] if same_floor else 0.0,
            })

    # 4) Props (fixed railings/support pillars vs movable draggable components!)
    SPECIAL_KINDS = (
        "ruin_pillar", "statue", "crystal", "mushroom", "brazier", "cryo_tank", "console", "stall", "lamp",
        "pine_tree", "palm_tree", "dead_tree", "sakura_tree", "boulder", "tent", "arch_gate",
        "fountain", "tower_base", "gravestone", "wagon", "ship_hull", "boat", "shuttle_pod",
        "holo_table", "billboard", "cauldron", "stalagmite", "tesla_coil", "train_car",
        "cafe_table_set", "long_study_table", "planter_bench", "espresso_counter",
        "rolling_cart", "slatted_screen", "bleacher_steps",
        "hearth_fireplace", "tavern_bar_counter", "banquet_booth_set", "quest_board",
        "alchemy_workbench", "ramen_izakaya_stall", "tea_pavilion_table",
    )
    RECT_PROP_DEFAULTS = {
        "tent": (10.5, 8.5),
        "arch_gate": (11.0, 3.0),
        "wagon": (11.0, 6.5),
        "ship_hull": (18.0, 7.5),
        "boat": (11.0, 5.0),
        "shuttle_pod": (13.0, 9.5),
        "billboard": (9.0, 2.0),
        "train_car": (24.0, 8.5),
        "long_study_table": (18.0, 9.5),
        "espresso_counter": (18.0, 6.2),
        "rolling_cart": (6.0, 3.6),
        "bleacher_steps": (24.0, 16.0),
        "hearth_fireplace": (13.5, 6.8),
        "tavern_bar_counter": (22.0, 8.5),
        "banquet_booth_set": (13.5, 9.5),
        "quest_board": (9.8, 2.8),
        "alchemy_workbench": (16.0, 6.4),
        "ramen_izakaya_stall": (19.0, 10.5),
        "tea_pavilion_table": (9.8, 9.2),
    }
    CIRCLE_COLLIDER_FACTOR = {
        "pine_tree": 0.46,
        "palm_tree": 0.34,
        "dead_tree": 0.44,
        "sakura_tree": 0.46,
        "boulder": 0.88,
        "fountain": 1.0,
        "tower_base": 1.05,
        "gravestone": 0.78,
        "holo_table": 0.96,
        "cauldron": 0.90,
        "stalagmite": 0.85,
        "tesla_coil": 0.90,
        "cafe_table_set": 0.96,
        "planter_bench": 0.98,
        "slatted_screen": 0.95,
    }
    DEFAULT_PROP_RADIUS = {
        "pine_tree": 9.5,
        "palm_tree": 11.0,
        "dead_tree": 10.0,
        "sakura_tree": 13.0,
        "boulder": 8.5,
        "fountain": 11.5,
        "tower_base": 11.5,
        "gravestone": 7.0,
        "holo_table": 9.0,
        "cauldron": 6.5,
        "stalagmite": 7.5,
        "tesla_coil": 7.0,
        "cafe_table_set": 10.5,
        "planter_bench": 15.5,
        "slatted_screen": 16.0,
    }

    for prop in bp.get("props", []):
        kind = prop["kind"]
        fid = int(prop.get("floor", 0))
        fy = floor_heights[fid]
        is_occ = bool(prop.get("occluder", True))
        xray = bool(prop.get("xray", True))
        # By default, standalone props are draggable; structural railings & load-bearing pillars are fixed!
        default_drag = kind not in ("railing", "curved_rail", "pillar")
        draggable = bool(prop.get("draggable", default_drag)) and is_occ
        # Only NON-draggable overhanging-floor fixtures get baked into mezzanine_f{fid}
        is_mezz = floor_overhang.get(fid, False) and (not draggable)

        if kind in ("box", "shelf", "pillar"):
            x0, z0, x1, z1 = prop["footprint"]
            h = float(prop["height"])
            y_off = float(prop.get("y_offset", 0.0))
            cx, cz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
            baseline = [[x0, z1], [x1, z1], [x1, z0]] if bp["projection"] == "iso" else [[x0, z1], [x1, z1]]
            add_el({
                "name": prop["id"],
                "label": prop.get("label", prop["id"]),
                "kind": kind,
                "floor": fid,
                "box": [x0, fy + y_off, z0, x1, fy + y_off + h, z1],
                "material": prop.get("material", "wood_shelf" if kind == "shelf" else "wood_furniture"),
                "tiers": int(prop.get("tiers", 3)),
                "occluder": is_occ,
                "draggable": draggable,
                "xray": xray,
                "is_mezzanine": is_mezz,
                "blocks": bool(prop.get("blocks", True)),
                "anchor_world": [cx, cz],
                "collider": {"type": "rect", "rect": [x0, z0, x1, z1], "floor": fid},
                "collider_rel": {"type": "rect", "rect": [x0 - cx, z0 - cz, x1 - cx, z1 - cz]},
                "baseline_world": baseline,
                "baseline_rel": [[p[0] - cx, p[1] - cz] for p in baseline],
                "baseline_y": fy,
                "sort_bias": float(prop.get("sort_bias", 0.0)),
            })

        elif kind == "curved_shelf":
            cx, cz = prop["center"]
            r_in, r_out = float(prop["r_inner"]), float(prop["r_outer"])
            deg0, deg1 = float(prop["deg0"]), float(prop["deg1"])
            segs = int(prop.get("segments", 4))
            h = float(prop["height"])
            quads = build_arc_segments(cx, cz, r_in, r_out, deg0, deg1, segs)
            for si, q in enumerate(quads):
                d_in = sum((p[0] + p[1]) if bp["projection"] == "iso" else p[1] for p in (q[0], q[3]))
                d_out = sum((p[0] + p[1]) if bp["projection"] == "iso" else p[1] for p in (q[1], q[2]))
                base_edge = [q[1], q[2]] if d_out >= d_in else [q[0], q[3]]
                qcx = sum(p[0] for p in q) / 4.0
                qcz = sum(p[1] for p in q) / 4.0
                add_el({
                    "name": f"{prop['id']}_s{si}",
                    "label": prop.get("label", prop["id"]),
                    "group_drag_id": prop["id"],
                    "kind": "curved_shelf_seg",
                    "floor": fid,
                    "quad": q,
                    "y0": fy, "y1": fy + h,
                    "material": prop.get("material", "wood_shelf"),
                    "tiers": int(prop.get("tiers", 3)),
                    "occluder": is_occ,
                    "draggable": draggable,
                    "xray": xray,
                    "is_mezzanine": is_mezz,
                    "blocks": bool(prop.get("blocks", True)),
                    "anchor_world": [qcx, qcz],
                    "collider": {"type": "quad", "quad": q, "floor": fid},
                    "collider_rel": {"type": "quad", "quad": [[p[0] - qcx, p[1] - qcz] for p in q]},
                    "baseline_world": base_edge,
                    "baseline_rel": [[p[0] - qcx, p[1] - qcz] for p in base_edge],
                    "baseline_y": fy,
                    "sort_bias": float(prop.get("sort_bias", 0.0)),
                })

        elif kind == "railing":
            p0, p1 = prop["p0"], prop["p1"]
            add_el({
                "name": prop["id"],
                "kind": "railing",
                "floor": fid,
                "p0": p0, "p1": p1,
                "y_base": fy,
                "height": float(prop.get("height", 13.0)),
                "thickness": float(prop.get("thickness", 2.0)),
                "spindle_step": float(prop.get("spindle_step", 5.0)),
                "material": prop.get("material", "rail_teal"),
                "occluder": is_occ,
                "draggable": False,
                "xray": bool(prop.get("xray", False)),
                "is_mezzanine": floor_overhang.get(fid, False),
                "blocks": bool(prop.get("blocks", True)),
                "collider": {"type": "segment", "p0": p0, "p1": p1, "radius": max(1.5, float(prop.get("thickness", 2.0)) * 0.7), "floor": fid},
                "baseline_world": [p0, p1],
                "baseline_y": fy,
                "sort_bias": float(prop.get("sort_bias", 1.5)),
            })

        elif kind == "curved_rail":
            cx, cz = prop["center"]
            r = float(prop["radius"])
            deg0, deg1 = float(prop["deg0"]), float(prop["deg1"])
            segs = int(prop.get("segments", 5))
            thick = float(prop.get("thickness", 2.0))
            for si in range(segs):
                a0 = math.radians(deg0 + (deg1 - deg0) * (si / segs))
                a1 = math.radians(deg0 + (deg1 - deg0) * ((si + 1) / segs))
                p0 = [cx + r * math.cos(a0), cz + r * math.sin(a0)]
                p1 = [cx + r * math.cos(a1), cz + r * math.sin(a1)]
                add_el({
                    "name": f"{prop['id']}_s{si}",
                    "kind": "railing",
                    "floor": fid,
                    "p0": p0, "p1": p1,
                    "y_base": fy,
                    "height": float(prop.get("height", 13.0)),
                    "thickness": thick,
                    "spindle_step": float(prop.get("spindle_step", 4.8)),
                    "material": prop.get("material", "rail_teal"),
                    "occluder": is_occ,
                    "draggable": False,
                    "xray": bool(prop.get("xray", False)),
                    "is_mezzanine": floor_overhang.get(fid, False),
                    "blocks": bool(prop.get("blocks", True)),
                    "collider": {"type": "segment", "p0": p0, "p1": p1, "radius": max(1.5, thick * 0.7), "floor": fid},
                    "baseline_world": [p0, p1],
                    "baseline_y": fy,
                    "sort_bias": float(prop.get("sort_bias", 1.5)),
                })

        elif kind == "tree":
            cx, cz = prop["pos"]
            col_r = float(prop.get("collider_r", prop.get("planter_r", 8.5)))
            prop_copy = dict(prop)
            prop_copy["y"] = fy
            base_pts = [[cx - col_r * 0.6, cz + col_r * 0.6], [cx + col_r * 0.6, cz - col_r * 0.6]] if bp["projection"] == "iso" else [[cx - col_r, cz + col_r * 0.2], [cx + col_r, cz + col_r * 0.2]]
            add_el({
                "name": prop["id"],
                "label": prop.get("label", prop["id"]),
                "kind": "tree",
                "floor": fid,
                "tree": prop_copy,
                "occluder": is_occ,
                "draggable": draggable,
                "xray": xray,
                "is_mezzanine": is_mezz,
                "blocks": bool(prop.get("blocks", True)),
                "anchor_world": [cx, cz],
                "collider": {"type": "circle", "cx": cx, "cz": cz, "r": col_r, "floor": fid},
                "collider_rel": {"type": "circle", "r": col_r},
                "baseline_world": base_pts,
                "baseline_rel": [[p[0] - cx, p[1] - cz] for p in base_pts],
                "baseline_y": fy,
                "sort_bias": float(prop.get("sort_bias", 0.0)),
            })

        elif kind == "slatted_screen":
            sc_cx, sc_cz = float(prop["center"][0]), float(prop["center"][1])
            r = float(prop.get("radius", 16.0))
            deg0, deg1 = float(prop.get("deg0", 15.0)), float(prop.get("deg1", 105.0))
            pts = [[sc_cx + r * math.cos(math.radians(deg0 + (deg1 - deg0) * (k / 5.0))),
                    sc_cz + r * math.sin(math.radians(deg0 + (deg1 - deg0) * (k / 5.0)))]
                   for k in range(6)]
            # Curved thin screen collider along arc (hollow inside so players can walk into the cozy booth!)
            add_el({
                "name": prop["id"],
                "label": prop.get("label", prop["id"]),
                "kind": "slatted_screen",
                "floor": fid,
                "y0": fy + float(prop.get("y_offset", 0.0)),
                "spec": prop,
                "occluder": is_occ,
                "draggable": False,
                "xray": True,
                "is_mezzanine": False,
                "blocks": bool(prop.get("blocks", True)),
                "anchor_world": [sc_cx, sc_cz],
                "collider": {"type": "segment", "p0": pts[0], "p1": pts[-1], "radius": 1.8, "floor": fid},
                "baseline_world": pts,
                "baseline_y": fy,
                "sort_bias": float(prop.get("sort_bias", 1.5)),
            })

        elif kind in SPECIAL_KINDS:
            if "pos" in prop:
                cx, cz = float(prop["pos"][0]), float(prop["pos"][1])
            elif "center" in prop:
                cx, cz = float(prop["center"][0]), float(prop["center"][1])
            else:
                fp = prop["footprint"]
                cx, cz = 0.5 * (float(fp[0]) + float(fp[2])), 0.5 * (float(fp[1]) + float(fp[3]))
            y_off = float(prop.get("y_offset", 0.0))

            if kind in RECT_PROP_DEFAULTS and "collider_r" not in prop:
                p_axis = str(prop.get("axis", "x")).lower()
                du, dv = RECT_PROP_DEFAULTS[kind]
                if kind in ("arch_gate", "billboard"):
                    w_half = float(prop.get("width", prop.get("rx", du) * 2.0)) * 0.5
                    d_half = float(prop.get("depth", prop.get("rz", dv) * 2.0)) * 0.5
                    hx, hz = (w_half, d_half) if p_axis == "x" else (d_half, w_half)
                else:
                    hx = float(prop.get("rx", du if p_axis == "x" else dv))
                    hz = float(prop.get("rz", dv if p_axis == "x" else du))
                x0, z0, x1, z1 = cx - hx, cz - hz, cx + hx, cz + hz
                collider = {"type": "rect", "rect": [x0, z0, x1, z1], "floor": fid}
                collider_rel = {"type": "rect", "rect": [-hx, -hz, hx, hz]}
                base_pts = [[x0, z1], [x1, z1], [x1, z0]] if bp["projection"] == "iso" else [[x0, z1], [x1, z1]]
            else:
                base_r = float(prop.get("radius", DEFAULT_PROP_RADIUS.get(kind, 6.5)))
                col_r = float(prop.get("collider_r", base_r * CIRCLE_COLLIDER_FACTOR.get(kind, 1.0)))
                collider = {"type": "circle", "cx": cx, "cz": cz, "r": col_r, "floor": fid}
                collider_rel = {"type": "circle", "r": col_r}
                base_pts = [[cx - col_r * 0.6, cz + col_r * 0.6], [cx + col_r * 0.6, cz - col_r * 0.6]] if bp["projection"] == "iso" else [[cx - col_r, cz + col_r * 0.3], [cx + col_r, cz + col_r * 0.3]]

            add_el({
                "name": prop["id"],
                "label": prop.get("label", prop["id"]),
                "kind": kind,
                "floor": fid,
                "y0": fy + y_off,
                "spec": prop,
                "occluder": is_occ,
                "draggable": draggable,
                "xray": xray,
                "is_mezzanine": is_mezz,
                "blocks": bool(prop.get("blocks", True)),
                "anchor_world": [cx, cz],
                "collider": collider,
                "collider_rel": collider_rel,
                "baseline_world": base_pts,
                "baseline_rel": [[p[0] - cx, p[1] - cz] for p in base_pts],
                "baseline_y": fy,
                "sort_bias": float(prop.get("sort_bias", 0.0)),
            })

    return elements, floor_heights


def render_element(canvas: SceneZCanvas, el, floor_heights):
    kind = el["kind"]
    oid = el["obj_id"]
    fid = el["floor"] if isinstance(el["floor"], int) else 0
    if kind in ("floor_slab", "box", "pillar"):
        x0, y0, z0, x1, y1, z1 = el["box"]
        canvas.draw_box(x0, y0, z0, x1, y1, z1, el["material"], oid, fid, side_material=el.get("side_material"), xz_mask_fn=el.get("cutout_mask_fn"))
    elif kind == "floor_poly":
        canvas.draw_prism_poly(el["poly"], el["y0"], el["y1"], el["material"], oid, fid, side_material=el.get("side_material"), xz_mask_fn=el.get("cutout_mask_fn"))
    elif kind == "floor_cutout_rims":
        render_floor_cutout_rims(canvas, el)
    elif kind == "liquid":
        render_liquid(canvas, el)
    elif kind == "waterfall":
        render_waterfall(canvas, el)
    elif kind == "path":
        render_path(canvas, el)
    elif kind == "rug":
        x0, y0, z0, x1, y1, z1 = el["box"]
        canvas.draw_box(x0, y0, z0, x1, y1, z1, el["material"], oid, fid, z_bias=0.35)
    elif kind == "shelf":
        x0, y0, z0, x1, y1, z1 = el["box"]
        render_shelf_box(canvas, x0, y0, z0, x1, y1, z1, el["material"], oid, fid, tiers=el.get("tiers", 3))
    elif kind == "curved_shelf_seg":
        render_curved_shelf_segment(canvas, el["quad"], el["y0"], el["y1"], el["material"], oid, fid, tiers=el.get("tiers", 3))
    elif kind == "railing":
        render_railing_segment(canvas, el["p0"], el["p1"], el["y_base"], el["height"], el["thickness"], el["material"], oid, fid, spindle_step=el.get("spindle_step", 5.0))
    elif kind == "stair_near_rail":
        render_sloped_handrail(canvas, el["p0_3d"], el["p1_3d"], el["height"], el["thickness"], el["material"], oid, fid, camber=el.get("camber", 0.0))
    elif kind == "tree":
        render_tree(canvas, el["tree"], oid, fid)
    elif kind == "wall":
        render_wall_with_windows(canvas, el["wall"], oid)
    elif kind == "stairs_body":
        render_stairs_body(canvas, el["stairs"], floor_heights, oid)
    else:
        render_special_prop(canvas, el)


# ---------------------------------------------------------------------------
# Walkable & Collision Grids (Supports Arbitrary Concave Polygons, Cutouts & Bridges!)
# ---------------------------------------------------------------------------
def point_in_convex_poly(px, pz, poly):
    return point_in_poly(px, pz, poly)


def dist_point_to_segment(px, pz, p0, p1):
    vx, vz = p1[0] - p0[0], p1[1] - p0[1]
    wx, wz = px - p0[0], pz - p0[1]
    l2 = vx * vx + vz * vz
    if l2 < 1e-8:
        return math.hypot(wx, wz)
    t = max(0.0, min(1.0, (wx * vx + wz * vz) / l2))
    return math.hypot(px - (p0[0] + t * vx), pz - (p0[1] + t * vz))


def build_walkable_grids(bp, elements, floor_heights, include_draggable=True):
    all_x, all_z = [], []
    for f in bp["floors"]:
        for r in f.get("rects", []):
            all_x.extend([r[0], r[2]])
            all_z.extend([r[1], r[3]])
        for p in f.get("polys", []):
            pts = resolve_poly_pts(p)
            all_x.extend(pt[0] for pt in pts)
            all_z.extend(pt[1] for pt in pts)
    for st in bp.get("stairs", []):
        r = st["rect"]
        all_x.extend([r[0], r[2]])
        all_z.extend([r[1], r[3]])
    w_min_x, w_max_x = int(math.floor(min(all_x))), int(math.ceil(max(all_x)))
    w_min_z, w_max_z = int(math.floor(min(all_z))), int(math.ceil(max(all_z)))
    gw, gz = w_max_x - w_min_x + 1, w_max_z - w_min_z + 1

    player_r = float(bp.get("player_radius", 4.0))
    margin_px = max(1, int(round(float(bp.get("wall_margin", 3.0)))))
    xs = np.arange(w_min_x, w_max_x + 1, dtype=np.float32) + 0.5
    zs = np.arange(w_min_z, w_max_z + 1, dtype=np.float32) + 0.5
    gx, gz_grid = np.meshgrid(xs, zs)

    floor_grids = {}
    for f in bp["floors"]:
        fid = f["id"]
        raw_floor = np.zeros((gz, gw), dtype=bool)
        for r in f.get("rects", []):
            raw_floor |= (gx >= r[0]) & (gx <= r[2]) & (gz_grid >= r[1]) & (gz_grid <= r[3])
        for p in f.get("polys", []):
            pts = resolve_poly_pts(p)
            raw_floor |= points_in_poly_grid(gx, gz_grid, pts)
        for cut in f.get("cutouts", []):
            raw_floor &= ~((gx >= cut[0]) & (gx <= cut[2]) & (gz_grid >= cut[1]) & (gz_grid <= cut[3]))
        for cpoly in f.get("cutout_polys", []):
            raw_floor &= ~points_in_poly_grid(gx, gz_grid, resolve_poly_pts(cpoly))
        # Optional blocking liquids resting directly on this floor
        for liq in bp.get("liquids", []):
            if not liq.get("blocks", False):
                continue
            if int(liq.get("floor", 0)) != fid:
                continue
            if "pts" in liq or "cx" in liq or "poly" in liq:
                raw_floor &= ~points_in_poly_grid(gx, gz_grid, resolve_poly_pts(liq["poly"] if "poly" in liq else liq))
            elif "rect" in liq:
                lr = liq["rect"]
                raw_floor &= ~((gx >= lr[0]) & (gx <= lr[2]) & (gz_grid >= lr[1]) & (gz_grid <= lr[3]))

        walk = raw_floor.copy()
        for _ in range(margin_px):
            eroded = np.zeros_like(walk)
            eroded[1:-1, 1:-1] = walk[1:-1, 1:-1] & walk[:-2, 1:-1] & walk[2:, 1:-1] & walk[1:-1, :-2] & walk[1:-1, 2:]
            walk = eroded

        # Same-floor bridges open a continuous walkable deck across water/chasm gaps!
        for st in bp.get("stairs", []):
            sx0, sz0, sx1, sz1 = st["rect"]
            same_floor = (st["from_floor"] == st["to_floor"])
            if same_floor and fid == st["from_floor"]:
                axis = normalize_stair_axis(st)
                if axis in ("-z", "+z"):
                    m_side = min(2.0, max(0.5, (sx1 - sx0) * 0.18))
                    walk |= (gx >= sx0 + m_side) & (gx <= sx1 - m_side) & (gz_grid >= sz0 - 4.5) & (gz_grid <= sz1 + 4.5)
                else:
                    m_side = min(2.0, max(0.5, (sz1 - sz0) * 0.18))
                    walk |= (gx >= sx0 - 4.5) & (gx <= sx1 + 4.5) & (gz_grid >= sz0 + m_side) & (gz_grid <= sz1 - m_side)
            elif not same_floor:
                default_open = (str(st.get("kind", "stairs")).lower() == "bridge")
                if fid == st["from_floor"] and not st.get("open_under", default_open):
                    walk &= ~((gx >= sx0 - 1.5) & (gx <= sx1 + 1.5) & (gz_grid >= sz0 - 1.5) & (gz_grid <= sz1 + 1.5))

        for el in elements:
            if not el.get("blocks") or "collider" not in el:
                continue
            if not include_draggable and el.get("draggable"):
                continue
            col = el["collider"]
            if col["floor"] != fid:
                continue
            ctype = col["type"]
            if ctype == "rect":
                rx0, rz0, rx1, rz1 = col["rect"]
                walk &= ~((gx >= rx0 - player_r) & (gx <= rx1 + player_r) & (gz_grid >= rz0 - player_r) & (gz_grid <= rz1 + player_r))
            elif ctype == "circle":
                walk &= ~(((gx - col["cx"]) ** 2 + (gz_grid - col["cz"]) ** 2) <= (col["r"] + player_r) ** 2)
            elif ctype == "quad":
                q = col["quad"]
                qxs, qzs = [pt[0] for pt in q], [pt[1] for pt in q]
                sub = (gx >= min(qxs) - player_r) & (gx <= max(qxs) + player_r) & (gz_grid >= min(qzs) - player_r) & (gz_grid <= max(qzs) + player_r)
                ys_i, xs_i = np.where(sub)
                for yi, xi in zip(ys_i, xs_i):
                    px, pz = float(gx[yi, xi]), float(gz_grid[yi, xi])
                    if point_in_convex_poly(px, pz, q) or any(dist_point_to_segment(px, pz, q[e], q[(e + 1) % 4]) <= player_r for e in range(4)):
                        walk[yi, xi] = False
            elif ctype == "segment":
                p0, p1, rad = col["p0"], col["p1"], col["radius"] + player_r * 0.65
                sub = (gx >= min(p0[0], p1[0]) - rad) & (gx <= max(p0[0], p1[0]) + rad) & (gz_grid >= min(p0[1], p1[1]) - rad) & (gz_grid <= max(p0[1], p1[1]) + rad)
                ys_i, xs_i = np.where(sub)
                for yi, xi in zip(ys_i, xs_i):
                    if dist_point_to_segment(float(gx[yi, xi]), float(gz_grid[yi, xi]), p0, p1) <= rad:
                        walk[yi, xi] = False

        # Re-open stair/ramp/bridge entry & exit aprons cleanly on their respective floors
        for st in bp.get("stairs", []):
            if st["from_floor"] == st["to_floor"]:
                continue
            sx0, sz0, sx1, sz1 = st["rect"]
            axis = normalize_stair_axis(st)
            m = min(2.0, max(0.5, (min(sx1 - sx0, sz1 - sz0)) * 0.2))
            if fid == st["from_floor"]:
                if axis == "-z":
                    walk |= (gx >= sx0 + m) & (gx <= sx1 - m) & (gz_grid >= sz1 - 1.0) & (gz_grid <= sz1 + 6.5)
                elif axis == "+z":
                    walk |= (gx >= sx0 + m) & (gx <= sx1 - m) & (gz_grid >= sz0 - 6.5) & (gz_grid <= sz0 + 1.0)
                elif axis == "-x":
                    walk |= (gx >= sx1 - 1.0) & (gx <= sx1 + 6.5) & (gz_grid >= sz0 + m) & (gz_grid <= sz1 - m)
                elif axis == "+x":
                    walk |= (gx >= sx0 - 6.5) & (gx <= sx0 + 1.0) & (gz_grid >= sz0 + m) & (gz_grid <= sz1 - m)
            if fid == st["to_floor"]:
                if axis == "-z":
                    walk |= (gx >= sx0 + m) & (gx <= sx1 - m) & (gz_grid >= sz0 - 6.5) & (gz_grid <= sz0 + 1.5)
                elif axis == "+z":
                    walk |= (gx >= sx0 + m) & (gx <= sx1 - m) & (gz_grid >= sz1 - 1.5) & (gz_grid <= sz1 + 6.5)
                elif axis == "-x":
                    walk |= (gx >= sx0 - 6.5) & (gx <= sx0 + 1.5) & (gz_grid >= sz0 + m) & (gz_grid <= sz1 - m)
                elif axis == "+x":
                    walk |= (gx >= sx1 - 1.5) & (gx <= sx1 + 6.5) & (gz_grid >= sz0 + m) & (gz_grid <= sz1 - m)
        floor_grids[fid] = walk

    stair_meta = [{
        "id": st["id"],
        "kind": str(st.get("kind", "stairs")).lower(),
        "from_floor": st["from_floor"],
        "to_floor": st["to_floor"],
        "y_from": floor_heights[st["from_floor"]],
        "y_to": floor_heights[st["to_floor"]],
        "rect": list(st["rect"]),
        "ascend_axis": normalize_stair_axis(st),
        "side_margin": float(st.get("side_margin", 3.0)),
    } for st in bp.get("stairs", []) if st["from_floor"] != st["to_floor"]]

    return {"bounds": [w_min_x, w_min_z, w_max_x, w_max_z], "size": [gw, gz], "floor_grids": floor_grids, "stairs": stair_meta}


# ---------------------------------------------------------------------------
# Graph Coloring Packer for Non-Overlapping Occluder Magenta Passes
# ---------------------------------------------------------------------------
def pack_occluder_passes(occluders, cam, gw, gh, floor_heights):
    def group_key(el):
        name = el["name"]
        if "_s" in name and name.rsplit("_s", 1)[1].isdigit():
            return name.rsplit("_s", 1)[0]
        if el["kind"] == "railing":
            return f"railing_group_f{el['floor']}"
        return name

    occ_masks, occ_bboxes = {}, {}
    for el in occluders:
        c = SceneZCanvas(gw, gh, cam, bg_rgb=(255, 0, 255))
        render_element(c, el, floor_heights)
        m = c.objbuf > 0
        ys, xs = np.where(m)
        occ_masks[el["obj_id"]] = m
        occ_bboxes[el["obj_id"]] = None if len(ys) == 0 else (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))

    groups = {}
    for el in occluders:
        if occ_bboxes[el["obj_id"]] is None:
            continue
        groups.setdefault(group_key(el), []).append(el)

    g_masks, g_bboxes = {}, {}
    for gk, els in groups.items():
        m = np.zeros((gh, gw), dtype=bool)
        for el in els:
            m |= occ_masks[el["obj_id"]]
        ys, xs = np.where(m)
        g_masks[gk] = m
        g_bboxes[gk] = (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))

    pad = 2
    gkeys = list(groups.keys())
    adj = {k: set() for k in gkeys}
    for i_idx in range(len(gkeys)):
        a = gkeys[i_idx]
        ax0, ay0, ax1, ay1 = g_bboxes[a]
        for j_idx in range(i_idx + 1, len(gkeys)):
            b = gkeys[j_idx]
            bx0, by0, bx1, by1 = g_bboxes[b]
            if ax0 - pad <= bx1 and ax1 + pad >= bx0 and ay0 - pad <= by1 and ay1 + pad >= by0:
                ix0, iy0 = max(0, min(ax0, bx0) - pad), max(0, min(ay0, by0) - pad)
                ix1, iy1 = min(gw - 1, max(ax1, bx1) + pad), min(gh - 1, max(ay1, by1) + pad)
                ma = g_masks[a][iy0:iy1 + 1, ix0:ix1 + 1]
                mb = g_masks[b][iy0:iy1 + 1, ix0:ix1 + 1]
                ma_d = ma | np.roll(ma, 1, 0) | np.roll(ma, -1, 0) | np.roll(ma, 1, 1) | np.roll(ma, -1, 1)
                if np.any(ma_d & mb):
                    adj[a].add(b)
                    adj[b].add(a)

    color = {}
    for node in sorted(gkeys, key=lambda n: len(adj[n]), reverse=True):
        used = {color[nb] for nb in adj[node] if nb in color}
        c_idx = 0
        while c_idx in used:
            c_idx += 1
        color[node] = c_idx

    n_passes = (max(color.values()) + 1) if color else 0
    passes = [[] for _ in range(n_passes)]
    for gk, els in groups.items():
        passes[color[gk]].extend(els)
    return passes, occ_bboxes


def upscale_nearest_16x9(native_rgb, target_w=1920):
    gh, gw = native_rgb.shape[:2]
    scale = 2 if gw >= 540 else max(2, int(round(target_w / float(gw))))
    return Image.fromarray(native_rgb, "RGB").resize((gw * scale, gh * scale), Image.NEAREST)


def build_debug_overlay(native_rgb, walk_data, cam, floor_heights, elements, spawn):
    gh, gw = native_rgb.shape[:2]
    scale = 2 if gw >= 540 else 3
    img = Image.fromarray(native_rgb, "RGB").resize((gw * scale, gh * scale), Image.NEAREST).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w_min_x, w_min_z, _, _ = walk_data["bounds"]
    floor_colors = {0: (40, 220, 120, 105), 1: (60, 195, 255, 125), 2: (255, 165, 60, 125)}
    for fid, wgrid in walk_data["floor_grids"].items():
        fy = floor_heights[fid]
        col = floor_colors.get(fid, (255, 220, 60, 105))
        gz_h, gw_w = wgrid.shape
        step = 4 if gw_w > 180 else 3
        for zi in range(0, gz_h, step):
            for xi in range(0, gw_w, step):
                if not wgrid[zi, xi]:
                    continue
                sx, sy, _ = cam.project(w_min_x + xi + 0.5, fy, w_min_z + zi + 0.5)
                px, py = int(round(sx * scale)), int(round(sy * scale))
                draw.rectangle([px - 1, py - 1, px + 1, py + 1], fill=col)

    for el in elements:
        if not el.get("occluder") or "baseline_world" not in el:
            continue
        by = el.get("baseline_y", 0.0)
        pts = [tuple(v * scale for v in cam.project(*p3)[:2]) for p3 in (el["p0_3d"], el["p1_3d"])] if el["kind"] == "stair_near_rail" else [tuple(v * scale for v in cam.project(p2[0], by, p2[1])[:2]) for p2 in el["baseline_world"]]
        if len(pts) >= 2:
            col = (255, 195, 50, 235) if el.get("draggable") else (255, 60, 180, 220)
            draw.line(pts, fill=col, width=2)

    if spawn:
        sx, sy, _ = cam.project(spawn["wx"], floor_heights[spawn["floor"]], spawn["wz"])
        px, py = sx * scale, sy * scale
        draw.ellipse([px - 6, py - 6, px + 6, py + 6], fill=(255, 60, 60, 230), outline=(255, 255, 255, 255), width=2)
    return Image.alpha_composite(img, overlay).convert("RGB")


# ---------------------------------------------------------------------------
# Main V3 True-Terrain Whitebox Pipeline
# ---------------------------------------------------------------------------
def build_scene_whitebox(blueprint_path, out_root=None, quiet=False):
    with open(blueprint_path, "r", encoding="utf-8") as f:
        bp = json.load(f)

    scene_dir = out_root or os.path.dirname(os.path.abspath(blueprint_path))
    wb_dir = os.path.join(scene_dir, "whitebox")
    masks_dir = os.path.join(wb_dir, "masks")
    spatial_dir = os.path.join(wb_dir, "spatial")
    os.makedirs(masks_dir, exist_ok=True)
    os.makedirs(spatial_dir, exist_ok=True)

    gw, gh = int(bp["grid"][0]), int(bp["grid"][1])
    cam = CameraProjection(bp["projection"], bp["origin"], bp.get("scale", 1.0))
    elements, floor_heights = compile_scene_elements(bp)
    bg_rgb = tuple(bp.get("bg_rgb", [26, 28, 36]))
    bg_style = bp.get("bg_style", None)

    # 1) Full architectural/terrain whitebox (ALL elements + atmospheric bg_style)
    full_canvas = SceneZCanvas(gw, gh, cam, bg_rgb=bg_rgb, bg_style=bg_style)
    for el in elements:
        render_element(full_canvas, el, floor_heights)
    full_rgb = full_canvas.add_crisp_outlines(bg_is_magenta=False)
    Image.fromarray(full_rgb, "RGB").save(os.path.join(wb_dir, "ref2_full_native.png"))
    upscale_nearest_16x9(full_rgb).save(os.path.join(wb_dir, "ref2_full.png"))
    Image.fromarray(full_canvas.objbuf).save(os.path.join(masks_dir, "obj_id_full.png"))

    # 2) Clean Prop-Free Architectural/Terrain Base (ALL draggable props omitted -> enables live dragging!)
    clean_canvas = SceneZCanvas(gw, gh, cam, bg_rgb=bg_rgb, bg_style=bg_style)
    for el in elements:
        if not el.get("draggable"):
            render_element(clean_canvas, el, floor_heights)
    clean_rgb = clean_canvas.add_crisp_outlines(bg_is_magenta=False)
    Image.fromarray(clean_rgb, "RGB").save(os.path.join(wb_dir, "ref2_base_clean_native.png"))
    upscale_nearest_16x9(clean_rgb).save(os.path.join(wb_dir, "ref2_base_clean.png"))
    Image.fromarray(clean_canvas.objbuf).save(os.path.join(masks_dir, "obj_id_base_clean.png"))

    # 2b) V5 Pixel-Exact Animated Water / Waterfall / Liquid Masks (100% Z-occluded behind bridges & cliffs!)
    liquid_els = [el for el in elements if el["kind"] == "liquid" and str(el.get("spec", {}).get("style", "")).lower() != "rails"]
    waterfall_els = [el for el in elements if el["kind"] == "waterfall"]
    liquid_ids = [el["obj_id"] for el in liquid_els]
    waterfall_ids = [el["obj_id"] for el in waterfall_els]
    anim_liquid_mask = np.isin(clean_canvas.objbuf, liquid_ids) if liquid_ids else np.zeros((gh, gw), dtype=bool)
    anim_waterfall_mask = np.isin(clean_canvas.objbuf, waterfall_ids) if waterfall_ids else np.zeros((gh, gw), dtype=bool)
    # Also include ocean background pixels when bg_style == "ocean"
    if bg_style == "ocean":
        anim_liquid_mask |= (clean_canvas.objbuf == 0)
    anim_water_mask = anim_liquid_mask | anim_waterfall_mask

    anim_zones = {
        "has_water": bool(np.any(anim_water_mask)),
        "water_px": int(anim_water_mask.sum()),
        "water_bbox": None,
        "water_mask": None,
        "waterfall_mask": None,
        "liquid_mask": None,
        "waterfalls": [],
        "liquids": [],
        "bg_style": bg_style,
        "anim_props": [],
    }
    if anim_zones["has_water"]:
        Image.fromarray(anim_water_mask.astype(np.uint8) * 255, "L").save(os.path.join(masks_dir, "anim_water.png"))
        Image.fromarray(anim_waterfall_mask.astype(np.uint8) * 255, "L").save(os.path.join(masks_dir, "anim_waterfall.png"))
        Image.fromarray(anim_liquid_mask.astype(np.uint8) * 255, "L").save(os.path.join(masks_dir, "anim_liquid.png"))
        wys, wxs = np.where(anim_water_mask)
        anim_zones["water_bbox"] = [int(wxs.min()), int(wys.min()), int(wxs.max()), int(wys.max())]
        anim_zones["water_mask"] = "anim_water.png"
        anim_zones["waterfall_mask"] = "anim_waterfall.png"
        anim_zones["liquid_mask"] = "anim_liquid.png"
        for wf_el in waterfall_els:
            ys_w, xs_w = np.where(clean_canvas.objbuf == wf_el["obj_id"])
            if len(ys_w):
                anim_zones["waterfalls"].append({
                    "id": wf_el["name"],
                    "obj_id": wf_el["obj_id"],
                    "bbox": [int(xs_w.min()), int(ys_w.min()), int(xs_w.max()), int(ys_w.max())],
                })
        for lq_el in liquid_els:
            ys_l, xs_l = np.where(clean_canvas.objbuf == lq_el["obj_id"])
            if len(ys_l):
                anim_zones["liquids"].append({
                    "id": lq_el["name"],
                    "obj_id": lq_el["obj_id"],
                    "material": lq_el.get("spec", {}).get("material", "water_shallow"),
                    "bbox": [int(xs_l.min()), int(ys_l.min()), int(xs_l.max()), int(ys_l.max())],
                })
    ANIM_PROP_TYPE = {
        "cauldron": "fire_brew",
        "espresso_counter": "fire_brew",
        "hearth_fireplace": "hearth_fire",
        "tavern_bar_counter": "lantern_flicker",
        "banquet_booth_set": "lantern_flicker",
        "quest_board": "lantern_flicker",
        "alchemy_workbench": "alchemy_brew",
        "ramen_izakaya_stall": "ramen_steam",
        "tea_pavilion_table": "tea_steam",
        "brazier": "fire_glow",
        "lamp": "lantern_flicker",
        "fountain": "water_fountain",
        "tesla_coil": "electric_arc",
        "holo_table": "hologram_pulse",
        "billboard": "neon_flicker",
        "sakura_tree": "foliage_sway",
        "planter_bench": "foliage_sway",
        "tree": "foliage_sway",
        "palm_tree": "foliage_sway",
        "pine_tree": "foliage_sway",
    }
    for el in elements:
        if el.get("occluder") and el.get("kind") in ANIM_PROP_TYPE:
            anim_zones["anim_props"].append({
                "name": el["name"],
                "label": el.get("label", el["name"]),
                "kind": el["kind"],
                "floor": el["floor"],
                "draggable": bool(el.get("draggable", False)),
                "anim_type": ANIM_PROP_TYPE[el["kind"]],
            })

    # 3) Multi-Floor Overhang Masks (Floor 1 & Floor 2: fixed decks + fixed railings, sans draggable props)
    overhang_masks = []
    mezz_bbox_f1 = None
    for f in bp["floors"]:
        fid = f["id"]
        if fid <= 0 or not f.get("overhang_occluder", True):
            continue
        f_mezz_els = [el for el in elements if el.get("is_mezzanine") and el.get("floor") == fid]
        if not f_mezz_els:
            continue
        mc = SceneZCanvas(gw, gh, cam, bg_rgb=(255, 0, 255))
        for el in f_mezz_els:
            render_element(mc, el, floor_heights)
        ys, xs = np.where(mc.objbuf > 0)
        if len(ys):
            mask_name = f"mezzanine_f{fid}.png"
            Image.fromarray((mc.objbuf > 0).astype(np.uint8) * 255, "L").save(os.path.join(masks_dir, mask_name))
            bb = [int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max())]
            overhang_masks.append({"floor": fid, "mask": mask_name, "bbox": bb})
            if fid == 1:
                mezz_bbox_f1 = bb
    mezz_bbox = mezz_bbox_f1 if mezz_bbox_f1 is not None else (overhang_masks[0]["bbox"] if overhang_masks else None)

    # 4) Graph-colored non-overlapping foreground & movable prop cards on #FF00FF
    occluders = [el for el in elements if el.get("occluder")]
    passes, occ_bboxes = pack_occluder_passes(occluders, cam, gw, gh, floor_heights)
    pass_meta = []
    for pi, p_els in enumerate(passes):
        pc = SceneZCanvas(gw, gh, cam, bg_rgb=(255, 0, 255))
        for el in p_els:
            render_element(pc, el, floor_heights)
        p_rgb = pc.add_crisp_outlines(bg_is_magenta=True)
        native_name = f"ref2_occ_pass_{pi}_native.png"
        card_name = f"ref2_occ_pass_{pi}.png"
        id_name = f"occ_pass_{pi}_id.png"
        Image.fromarray(p_rgb, "RGB").save(os.path.join(wb_dir, native_name))
        upscale_nearest_16x9(p_rgb).save(os.path.join(wb_dir, card_name))
        Image.fromarray(pc.objbuf).save(os.path.join(masks_dir, id_name))
        pass_meta.append({
            "pass_index": pi,
            "card": card_name,
            "native": native_name,
            "id_mask": id_name,
            "obj_ids": [el["obj_id"] for el in p_els],
            "names": [el["name"] for el in p_els],
        })

    # 5) Both Full & Base-Clean Walkable grids (Base grid lets viewer stamp dragged prop colliders LIVE!)
    walk_full = build_walkable_grids(bp, elements, floor_heights, include_draggable=True)
    walk_base = build_walkable_grids(bp, elements, floor_heights, include_draggable=False)
    for fid, wgrid in walk_full["floor_grids"].items():
        Image.fromarray((wgrid.astype(np.uint8) * 255), "L").save(os.path.join(masks_dir, f"walkable_f{fid}.png"))
    for fid, wgrid in walk_base["floor_grids"].items():
        Image.fromarray((wgrid.astype(np.uint8) * 255), "L").save(os.path.join(masks_dir, f"walkable_base_f{fid}.png"))

    debug_img = build_debug_overlay(full_rgb, walk_full, cam, floor_heights, elements, bp.get("spawn"))
    debug_img.save(os.path.join(masks_dir, "debug_spatial.png"))

    # 6) Export complete V2/V3 spatial & draggable component metadata
    occ_records = []
    for el in occluders:
        oid = el["obj_id"]
        bb = occ_bboxes.get(oid)
        if bb is None:
            continue
        p_idx = next((p["pass_index"] for p in pass_meta if oid in p["obj_ids"]), 0)
        base_screen = []
        if el["kind"] == "stair_near_rail":
            for p3 in (el["p0_3d"], el["p1_3d"]):
                sx, sy, _ = cam.project(*p3)
                base_screen.append([round(sx, 2), round(sy, 2)])
        else:
            by = el.get("baseline_y", 0.0)
            for p2 in el.get("baseline_world", []):
                sx, sy, _ = cam.project(p2[0], by, p2[1])
                base_screen.append([round(sx, 2), round(sy, 2)])
        b_depths = [cam.ground_sort_depth(p[0], p[1]) for p in el.get("baseline_world", [])]
        anchor_world = el.get("anchor_world")
        anchor_screen = None
        if anchor_world:
            asx, asy, _ = cam.project(anchor_world[0], el.get("baseline_y", 0.0), anchor_world[1])
            anchor_screen = [round(asx, 2), round(asy, 2)]
        occ_records.append({
            "obj_id": oid,
            "name": el["name"],
            "label": el.get("label", el["name"]),
            "group_drag_id": el.get("group_drag_id"),
            "kind": el["kind"],
            "floor": el["floor"],
            "pass_index": p_idx,
            "draggable": bool(el.get("draggable", False)),
            "xray": bool(el.get("xray", True)),
            "is_mezzanine": bool(el.get("is_mezzanine", False)),
            "bbox": list(bb),
            "anchor_world": anchor_world,
            "anchor_screen": anchor_screen,
            "collider_rel": el.get("collider_rel"),
            "baseline_world": el.get("baseline_world", []),
            "baseline_rel": el.get("baseline_rel"),
            "baseline_screen": base_screen,
            "sort_depth_avg": round(float(np.mean(b_depths)), 2) if b_depths else 0.0,
            "sort_bias": float(el.get("sort_bias", 0.0)),
        })

    spatial_json = {
        "schema_version": "3.0",
        "id": bp["id"],
        "title": bp.get("title", bp["id"]),
        "zh_title": bp.get("zh_title", bp.get("title", bp["id"])),
        "theme": bp.get("theme", "normal"),
        "theme_label": bp.get("theme_label", "Normal"),
        "shape": bp.get("shape", "rect"),
        "bg_style": bg_style,
        "art_brief": bp.get("art_brief", {}),
        "projection": bp["projection"],
        "grid": [gw, gh],
        "mode": bp.get("mode", "single"),
        "origin": bp["origin"],
        "scale": bp.get("scale", 1.0),
        "td_z": cam.td_z,
        "td_y": cam.td_y,
        "character_archetype": bp.get("character_archetype", "studio_64"),
        "character_scale": float(bp.get("character_scale", 1.0)),
        "default_zoom": float(bp.get("default_zoom", 0.0)),
        "transparent_exterior": bool(bp.get("transparent_exterior", bg_style == "cutaway_clean")),
        "backdrop_color": bp.get("backdrop_color", "#f2ebdc" if bg_style == "cutaway_clean" else "#12141a"),
        "player_radius": float(bp.get("player_radius", 4.0)),
        "interactables": bp.get("interactables", []),
        "lights": bp.get("lights", []),
        "ambient_weather": bp.get("ambient_weather", None),
        "floors": [
            {
                "id": f["id"],
                "name": f.get("name", f"Floor {f['id']}"),
                "y": float(f["y"]),
                "walkable_mask": f"walkable_f{f['id']}.png",
                "walkable_base_mask": f"walkable_base_f{f['id']}.png",
            }
            for f in bp["floors"]
        ],
        "world_bounds": walk_full["bounds"],
        "world_grid_size": walk_full["size"],
        "stairs": walk_full["stairs"],
        "spawn": bp.get("spawn"),
        "has_mezzanine_overhang": bool(mezz_bbox is not None),
        "mezzanine_bbox": mezz_bbox,
        "overhang_masks": overhang_masks,
        "anim_zones": anim_zones,
        "occluder_passes": pass_meta,
        "occluders": occ_records,
        "draggable_count": sum(1 for o in occ_records if o["draggable"]),
    }

    with open(os.path.join(spatial_dir, "scene_spatial.json"), "w", encoding="utf-8") as f:
        json.dump(spatial_json, f, indent=2, ensure_ascii=False)

    if not quiet:
        print(f"[build_scene_whitebox V3] '{bp['id']}' ({bp['projection']}, {bp.get('shape','rect')}, {len(bp['floors'])}F, bg={bg_style or 'flat'}, {gw}x{gh}) -> {len(occ_records)} layers ({spatial_json['draggable_count']} draggable) in {len(pass_meta)} pass(es)")
    return spatial_json


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build V3 3D true-terrain procedural whitebox, clean base & draggable spatial buffers")
    parser.add_argument("blueprint", help="Path to scene.json blueprint")
    parser.add_argument("--out", default=None)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    build_scene_whitebox(args.blueprint, args.out, quiet=args.quiet)
