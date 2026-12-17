"""
NB3 Pixel Scene Craft V7.2 — Cozy Micro-Motion Pixel Animator (Sweet-Spot Subtlety, Zero-Boil)
==============================================================================================
Calibrated to the exact Witchbrook / cozy indie pixel-game micro-motion sweet spot:
  - Calm, dreamy 3.2-second seamless loop (24 frames @ 7.5 FPS / 135ms)
  - ZERO pumping yellow light circles on floors; sunlight stays natural and steady
  - Clear, tasteful lotus fountain ripples + dainty 8px arching crystal droplets
  - Slender, delicate translucent herbal & tea steam wisps (24-28px, soft alpha ~0.50)
  - Barely-there 1px breeze breath on top foliage tips (planter & trunk 100% rock-solid)
  - Whisper-soft warm filament breath right at brass lamps (+-4%, never flashing)
  - Quiet drifting golden window dust motes + 1 tiny lazy butterfly near the lemon tree
  - StaticBoil == 0.000 on 100% of walls, bookshelves, wooden planks, and railings!
"""
import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image


FPS = 7.5
FRAME_MS = 135  # 24 * 135ms = 3.24s calm, cozy loop!


def draw_delicate_steam_wisp(rgba: np.ndarray, sx: float, sy: float, phase: float,
                             height: float = 26.0, amp: float = 2.6, count: int = 3,
                             rgb=(252, 248, 238), max_alpha: float = 0.52):
    """Draw a slender, tasteful, translucent 2x2 pixel-snapped rising S-curve steam wisp."""
    h, w = rgba.shape[:2]
    for k in range(count):
        ph = (phase + k / float(count)) % 1.0
        for seg in range(5):
            u = ph - seg * 0.045
            if u < 0.0 or u > 1.0:
                continue
            env = math.sin(u * math.pi)
            if env <= 0.06:
                continue
            py = int(round(sy - u * height)) & ~1
            sway = math.sin(u * math.pi * 2.1 + k * 2.0) * (amp * (0.4 + 0.75 * u))
            px = int(round(sx + sway)) & ~1
            a = max_alpha * env * (1.0 - seg * 0.16)
            for dy in (0, 1):
                for dx in (0, 1):
                    ny, nx = py + dy, px + dx
                    if 0 <= ny < h and 0 <= nx < w:
                        old = rgba[ny, nx].astype(np.float32)
                        old_a = old[3] / 255.0
                        out_a = a + old_a * (1.0 - a)
                        if out_a > 1e-4:
                            for c in range(3):
                                old[c] = (rgb[c] * a + old[c] * old_a * (1.0 - a)) / out_a
                            old[3] = min(255.0, out_a * 255.0)
                            rgba[ny, nx] = np.clip(old, 0, 255).astype(np.uint8)


def add_subtle_lamp_breath(rgba: np.ndarray, cx: float, cy: float, radius: float,
                           color=(255, 218, 138), strength: float = 0.08, bloom_alpha: float = 75.0):
    """Whisper-soft warm candle/filament breath tightly around a lamp shade (zero floor flashing!)."""
    h, w = rgba.shape[:2]
    x0 = max(0, int(cx - radius)); x1 = min(w, int(cx + radius) + 1)
    y0 = max(0, int(cy - radius)); y1 = min(h, int(cy + radius) + 1)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - cx, yy - cy) / max(1.0, radius)
    fall = np.clip(1.0 - d, 0.0, 1.0) ** 2.3 * strength
    sub = rgba[y0:y1, x0:x1].astype(np.float32)
    op_mask = sub[:, :, 3] > 20
    for c in range(3):
        sub[:, :, c] = np.where(op_mask, np.clip(sub[:, :, c] + color[c] * fall, 0, 255), float(color[c]))
    sub[:, :, 3] = np.where(op_mask, sub[:, :, 3], np.clip(sub[:, :, 3] + fall * bloom_alpha, 0, 255))
    rgba[y0:y1, x0:x1] = sub.astype(np.uint8)


def draw_tiny_butterfly(rgba: np.ndarray, cx: float, cy: float, flap_phase: float,
                        wing_rgb=(252, 236, 178), edge_rgb=(176, 132, 74)):
    """Tiny, gentle 2x2-snapped sunlit conservatory butterfly."""
    h, w = rgba.shape[:2]
    bx = int(round(cx)) & ~1
    by = int(round(cy)) & ~1
    flap = math.sin(flap_phase * math.pi * 2.0)

    def put2(px, py, col, a=215):
        for dy in (0, 1):
            for dx in (0, 1):
                ny, nx = py + dy, px + dx
                if 0 <= ny < h and 0 <= nx < w:
                    rgba[ny, nx] = (col[0], col[1], col[2], a)

    put2(bx, by, (86, 62, 42), 205)
    if flap > 0.1:
        put2(bx - 2, by - 2, wing_rgb, 215)
        put2(bx + 2, by - 2, wing_rgb, 215)
        put2(bx - 4, by - 2, edge_rgb, 155)
        put2(bx + 4, by - 2, edge_rgb, 155)
    else:
        put2(bx, by - 2, wing_rgb, 210)
        put2(bx, by - 4, edge_rgb, 165)


def animate_lotus_fountain(prop_im: Image.Image, n_frames: int = 24):
    """Tasteful, crystal-clear lotus fountain: soft expanding aqua ripples + dainty 8px water arc."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 12
    nh = h + pad_top
    strip = Image.new("RGBA", (w * n_frames, nh), (0, 0, 0, 0))

    r = base[:, :, 0].astype(np.int32)
    g = base[:, :, 1].astype(np.int32)
    b = base[:, :, 2].astype(np.int32)
    a = base[:, :, 3]
    yy, xx = np.mgrid[:h, :w]
    cx, cy = w * 0.50, h * 0.49
    dist_iso = np.hypot((xx - cx), (yy - cy) * 1.92)
    is_water = (
        (a > 200)
        & (dist_iso > 9.0) & (dist_iso < 44.0)
        & (yy > 24) & (yy < 74)
        & (b >= r - 3) & (g >= r + 3)
        & ((g - r) < 43)
        & (r > 92) & (r < 218) & (b > 118)
    )

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = np.zeros((nh, w, 4), dtype=np.uint8)
        fr[pad_top:, :, :] = base

        # 1) Gentle, crisp concentric water ripples expanding outward from the central pedestal
        rp1 = (dist_iso - ph * 17.0) % 17.0
        rp2 = (dist_iso - ((ph + 0.5) % 1.0) * 17.0) % 17.0
        ring1 = is_water & (rp1 >= 0.0) & (rp1 < 1.8) & (dist_iso < 41.0)
        ring2 = is_water & (rp2 >= 0.0) & (rp2 < 1.5) & (dist_iso > 12.0) & (dist_iso < 42.0)

        sub = fr[pad_top:, :, :].astype(np.float32)
        sub[ring1, 0] = np.clip(sub[ring1, 0] + 36, 0, 255)
        sub[ring1, 1] = np.clip(sub[ring1, 1] + 45, 0, 255)
        sub[ring1, 2] = np.clip(sub[ring1, 2] + 48, 0, 255)
        sub[ring2, 0] = np.clip(sub[ring2, 0] + 22, 0, 255)
        sub[ring2, 1] = np.clip(sub[ring2, 1] + 28, 0, 255)
        sub[ring2, 2] = np.clip(sub[ring2, 2] + 30, 0, 255)
        fr[pad_top:, :, :] = sub.astype(np.uint8)

        # 2) Dainty, sparkling water arc at the fountain finial (subtle 7px arc!)
        jet_x = int(round(w * 0.50)) & ~1
        jet_y = (pad_top + 10) & ~1
        for k in range(6):
            u = (ph + k / 6.0) % 1.0
            side = -1 if (k % 2 == 0) else 1
            spread = 4.5 + (k % 3) * 2.2
            px = int(round(jet_x + side * u * spread)) & ~1
            py = int(round(jet_y - 2 - math.sin(u * math.pi) * (6.5 + (k % 2) * 1.5) + u * 6.5)) & ~1
            col = (244, 252, 255, 220) if u < 0.72 else (194, 236, 246, 168)
            for dy in (0, 1):
                for dx in (0, 1):
                    if 0 <= py + dy < nh and 0 <= px + dx < w:
                        fr[py + dy, px + dx] = col

        # 3) Delicate water droplets trickling over the upper bowl lip into the lotus basin
        for k, ox in enumerate((-10, -4, 4, 10)):
            u = (ph + k * 0.25) % 1.0
            px = (jet_x + ox) & ~1
            py = int(round(pad_top + 23 + u * 19.0)) & ~1
            a_drop = int(round(190 * math.sin(u * math.pi)))
            if a_drop > 25:
                for dy in (0, 1):
                    for dx in (0, 1):
                        if 0 <= py + dy < nh and 0 <= px + dx < w:
                            fr[py + dy, px + dx] = (232, 248, 252, a_drop)

        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"w": w, "h": nh, "frames": n_frames, "fps": FPS, "dx": 0, "dy": -pad_top}


def animate_gentle_leaf_breeze(prop_im: Image.Image, n_frames: int = 24, top_ratio: float = 0.42):
    """Whisper-soft 1px breeze rustle ONLY on upper crown leaves (trunk, pot & lower canopy 100% steady!)."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_x = 2
    nw = w + pad_x * 2
    strip = Image.new("RGBA", (nw * n_frames, h), (0, 0, 0, 0))
    split_y = int(round(h * top_ratio))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        # Brief gentle breeze gust only during ~35% of the 3.2s cycle, completely calm the rest of the time!
        gust = max(0.0, math.sin(ph * math.pi * 2.0)) ** 2.0
        sh = 1 if gust > 0.55 else 0

        fr = np.zeros((h, nw, 4), dtype=np.uint8)
        fr[split_y:, pad_x:pad_x + w, :] = base[split_y:, :, :]
        for y in range(split_y):
            # Smooth feather at top half of crown: at most 1px gentle lean during breeze peak!
            row_sh = sh if y < int(split_y * 0.72) else 0
            fr[y, pad_x + row_sh:pad_x + row_sh + w, :] = base[y, :, :]

        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": h, "frames": n_frames, "fps": FPS, "dx": -pad_x, "dy": 0}


def animate_center_balcony_terrariums(prop_im: Image.Image, n_frames: int = 24):
    """Subtle sunlit glass specular glints on the 3 terrariums + 1 single quiet drifting jasmine petal."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = base.copy()

        # Soft alternating glass specular twinkle on the 3 hanging terrariums
        for gx, gy, goff in ((100, 128, 0.0), (168, 118, 0.35), (192, 128, 0.70)):
            glint = 0.5 + 0.5 * math.sin((ph + goff) * math.pi * 2.0)
            if glint > 0.60:
                a = int(round(185 * ((glint - 0.60) / 0.40)))
                for dy in (0, 1):
                    for dx in (0, 1):
                        if 0 <= gy + dy < h and 0 <= gx + dx < w:
                            fr[gy + dy, gx + dx] = (255, 253, 232, a)

        # Just 1 single quiet white jasmine petal slowly floating down per cycle!
        u = ph
        px = int(round(92 + math.sin(u * math.pi * 2.0) * 6.0)) & ~1
        py = int(round(68 + u * 78.0)) & ~1
        a = int(round(190 * math.sin(u * math.pi)))
        if a > 25:
            for dy in (0, 1):
                for dx in (0, 1):
                    if 0 <= py + dy < h and 0 <= px + dx < w:
                        fr[py + dy, px + dx] = (255, 252, 240, a)

        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"w": w, "h": h, "frames": n_frames, "fps": FPS, "dx": 0, "dy": 0}


def animate_apothecary_bar(prop_im: Image.Image, n_frames: int = 24):
    """Cozy herbal apothecary bar: slender curling steam wisps + tiny alembic flask bubbles."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 26
    nh = h + pad_top
    strip = Image.new("RGBA", (w * n_frames, nh), (0, 0, 0, 0))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = np.zeros((nh, w, 4), dtype=np.uint8)
        fr[pad_top:, :, :] = base

        pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
        add_subtle_lamp_breath(fr, 69, pad_top + 60, 14, color=(255, 218, 134), strength=0.06 + 0.05 * pulse)

        # 2 dainty rising golden bubbles inside alembic glass flask
        for k in range(2):
            u = (ph + k * 0.5) % 1.0
            bx = int(round(68 + math.sin(u * math.pi * 2 + k) * 2.0)) & ~1
            by = int(round(pad_top + 65 - u * 11.0)) & ~1
            a = int(185 * math.sin(u * math.pi))
            if a > 25:
                for dy in (0, 1):
                    for dx in (0, 1):
                        if 0 <= by + dy < nh and 0 <= bx + dx < w:
                            fr[by + dy, bx + dx] = (255, 246, 206, a)

        # Delicate slender rising herbal vapor wisps
        draw_delicate_steam_wisp(fr, 68, pad_top + 42, ph, height=28.0, amp=2.8, count=3, max_alpha=0.54)
        draw_delicate_steam_wisp(fr, 38, pad_top + 16, (ph + 0.4) % 1.0, height=20.0, amp=2.0, count=2, max_alpha=0.42)

        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"w": w, "h": nh, "frames": n_frames, "fps": FPS, "dx": 0, "dy": -pad_top}


def animate_alchemy_desk(prop_im: Image.Image, n_frames: int = 24):
    """Cozy 2F alchemy desk: slender teacup steam wisp + whisper-soft warm lamp breath."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 24
    nh = h + pad_top
    strip = Image.new("RGBA", (w * n_frames, nh), (0, 0, 0, 0))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = np.zeros((nh, w, 4), dtype=np.uint8)
        fr[pad_top:, :, :] = base

        pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
        add_subtle_lamp_breath(fr, 114, pad_top + 25, 24, color=(255, 224, 142), strength=0.06 + 0.05 * pulse)
        draw_delicate_steam_wisp(fr, 87, pad_top + 36, ph, height=26.0, amp=2.5, count=3, max_alpha=0.52)

        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"w": w, "h": nh, "frames": n_frames, "fps": FPS, "dx": 0, "dy": -pad_top}


def animate_tea_nook(prop_im: Image.Image, n_frames: int = 24):
    """Shadowed tea nook: delicate curling steam wisp rising from the cast-iron teapot."""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_top = 24
    nh = h + pad_top
    strip = Image.new("RGBA", (w * n_frames, nh), (0, 0, 0, 0))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = np.zeros((nh, w, 4), dtype=np.uint8)
        fr[pad_top:, :, :] = base

        draw_delicate_steam_wisp(fr, 81, pad_top + 42, ph, height=26.0, amp=2.4, count=3, max_alpha=0.52)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"w": w, "h": nh, "frames": n_frames, "fps": FPS, "dx": 0, "dy": -pad_top}


def build_fg_living_strips(anim_dir: Path, n_frames: int = 24):
    """Subtle, poetic localized foreground strips: quiet window dust motes, whisper lamp warmth & 1 lazy butterfly."""
    strips_meta = []

    # 1. Left 2F Arched Window: ONLY quiet slow sunlit dust motes (ZERO flashing yellow glow blobs!)
    lx0, ly0, lw, lh = 230, 155, 300, 245
    st1 = Image.new("RGBA", (lw * n_frames, lh), (0, 0, 0, 0))
    rng1 = np.random.default_rng(7011)
    motes1 = [(float(rng1.uniform(22, lw - 32)), float(rng1.uniform(20, lh - 34)), float(rng1.uniform(0, 1))) for _ in range(9)]
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        arr = np.zeros((lh, lw, 4), dtype=np.uint8)
        for mx, my, moff in motes1:
            u = (ph + moff) % 1.0
            px = int(round(mx + u * 16.0)) & ~1
            py = int(round(my + u * 10.0)) & ~1
            a = int(round(135 * math.sin(u * math.pi)))
            if a > 20:
                for dy in (0, 1):
                    for dx in (0, 1):
                        if 0 <= py + dy < lh and 0 <= px + dx < lw:
                            arr[py + dy, px + dx] = (255, 250, 218, a)
        st1.paste(Image.fromarray(arr, "RGBA"), (fi * lw, 0))
    st1.save(anim_dir / "fg_left_sunbeams_24f.png")
    strips_meta.append({"id": "fg_left_sunbeams", "layer": "fg", "file": "anim/fg_left_sunbeams_24f.png",
                        "x": lx0, "y": ly0, "w": lw, "h": lh, "frames": n_frames, "fps": FPS})

    # 2. Center Atrium: 7 quiet golden dust motes + 1 single tiny, slow butterfly hovering lazily near lemon tree!
    cx0, cy0, cw, ch = 520, 260, 295, 295
    st2 = Image.new("RGBA", (cw * n_frames, ch), (0, 0, 0, 0))
    rng2 = np.random.default_rng(7022)
    motes2 = [(float(rng2.uniform(24, cw - 30)), float(rng2.uniform(22, ch - 30)), float(rng2.uniform(0, 1))) for _ in range(8)]
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        arr = np.zeros((ch, cw, 4), dtype=np.uint8)
        for mx, my, moff in motes2:
            u = (ph + moff) % 1.0
            px = int(round(mx + u * 14.0)) & ~1
            py = int(round(my + u * 9.0)) & ~1
            a = int(round(130 * math.sin(u * math.pi)))
            if a > 20:
                for dy in (0, 1):
                    for dx in (0, 1):
                        if 0 <= py + dy < ch and 0 <= px + dx < cw:
                            arr[py + dy, px + dx] = (255, 250, 218, a)
        # 1 gentle, slow conservatory butterfly drifting over a small calm 26px loop beside the fruiting lemon tree
        ang = ph * math.pi * 2.0
        bfx = 114.0 + math.cos(ang) * 26.0
        bfy = 148.0 + math.sin(ang * 2.0) * 12.0
        draw_tiny_butterfly(arr, bfx, bfy, ph * 3.0)
        st2.paste(Image.fromarray(arr, "RGBA"), (fi * cw, 0))
    st2.save(anim_dir / "fg_center_atrium_24f.png")
    strips_meta.append({"id": "fg_center_atrium", "layer": "fg", "file": "anim/fg_center_atrium_24f.png",
                        "x": cx0, "y": cy0, "w": cw, "h": ch, "frames": n_frames, "fps": FPS})

    # 3. Right Wing: whisper-soft brass lantern warmth + 6 quiet window dust motes
    rx0, ry0, rw, rh = 845, 140, 275, 425
    st3 = Image.new("RGBA", (rw * n_frames, rh), (0, 0, 0, 0))
    rng3 = np.random.default_rng(7033)
    motes3 = [(float(rng3.uniform(22, rw - 28)), float(rng3.uniform(20, 210)), float(rng3.uniform(0, 1))) for _ in range(6)]
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        arr = np.zeros((rh, rw, 4), dtype=np.uint8)
        pulse1 = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
        pulse2 = 0.5 + 0.5 * math.sin((ph + 0.5) * math.pi * 2.0)
        # Tight, subtle cozy warm breath right on the brass shades (zero pulsing walls!)
        add_subtle_lamp_breath(arr, 886 - rx0, 178 - ry0, 24, color=(255, 218, 134), strength=0.07 + 0.05 * pulse1, bloom_alpha=70)
        add_subtle_lamp_breath(arr, 1018 - rx0, 238 - ry0, 24, color=(255, 218, 134), strength=0.07 + 0.05 * pulse2, bloom_alpha=70)
        add_subtle_lamp_breath(arr, 1036 - rx0, 480 - ry0, 32, color=(255, 206, 118), strength=0.09 + 0.06 * pulse1, bloom_alpha=80)

        for mx, my, moff in motes3:
            u = (ph + moff) % 1.0
            px = int(round(mx + u * 14.0)) & ~1
            py = int(round(my + u * 9.0)) & ~1
            a = int(round(125 * math.sin(u * math.pi)))
            if a > 20:
                for dy in (0, 1):
                    for dx in (0, 1):
                        if 0 <= py + dy < rh and 0 <= px + dx < rw:
                            arr[py + dy, px + dx] = (255, 248, 214, a)
        st3.paste(Image.fromarray(arr, "RGBA"), (fi * rw, 0))
    st3.save(anim_dir / "fg_right_lanterns_24f.png")
    strips_meta.append({"id": "fg_right_lanterns", "layer": "fg", "file": "anim/fg_right_lanterns_24f.png",
                        "x": rx0, "y": ry0, "w": rw, "h": rh, "frames": n_frames, "fps": FPS})

    return strips_meta, [st1, st2, st3]


def build_v7_animations(scene_dir: Path, n_frames: int = 24):
    out = scene_dir / "out"
    anim_dir = out / "anim"
    anim_dir.mkdir(parents=True, exist_ok=True)
    rt_path = out / "scene_runtime.json"
    rt = json.loads(rt_path.read_text(encoding="utf-8"))

    animators = {
        "lotus_fountain": lambda im, n: animate_lotus_fountain(im, n),
        "lemon_tree_planter": lambda im, n: animate_gentle_leaf_breeze(im, n, top_ratio=0.40),
        "left_2f_plant": lambda im, n: animate_gentle_leaf_breeze(im, n, top_ratio=0.45),
        "stair_foot_plant": lambda im, n: animate_gentle_leaf_breeze(im, n, top_ratio=0.45),
        "balcony_rail_2f_center": lambda im, n: animate_center_balcony_terrariums(im, n),
        "apothecary_tea_bar": lambda im, n: animate_apothecary_bar(im, n),
        "alchemy_desk_2f": lambda im, n: animate_alchemy_desk(im, n),
        "tea_nook_set": lambda im, n: animate_tea_nook(im, n),
    }

    animated_strips = {}
    for occ in rt["occluders"]:
        name = occ["name"]
        if name in animators:
            prop_im = Image.open(out / occ["file"]).convert("RGBA")
            strip, meta = animators[name](prop_im, n_frames)
            rel_file = f"anim/{name}_{n_frames}f.png"
            strip.save(out / rel_file)
            occ["anim_sheet"] = {"file": rel_file, **meta}
            animated_strips[name] = (strip, meta, occ["x"], occ["y"])
            print(f"  [ANIM PROP] {name:24s} -> {rel_file} ({strip.width}x{strip.height}, {n_frames}f @ {meta['fps']}fps)")

    fg_meta, fg_imgs = build_fg_living_strips(anim_dir, n_frames=n_frames)
    for m in fg_meta:
        print(f"  [ANIM FG  ] {m['id']:24s} -> {m['file']} ({m['w']*m['frames']}x{m['h']}, {n_frames}f @ {m['fps']}fps)")

    rt["animated"] = True
    rt["animations"] = fg_meta
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["showcase_gif"] = "anim/scene_closeup_showcase.gif"
    rt_path.write_text(json.dumps(rt, indent=2, ensure_ascii=False), encoding="utf-8")

    base_rgba = Image.open(out / "base_clean.png").convert("RGBA")
    W, H = base_rgba.size
    paper_bg = Image.new("RGBA", (W, H), (246, 240, 228, 255))
    static_canvas = Image.alpha_composite(paper_bg, base_rgba)
    for occ in rt["occluders"]:
        if occ["name"] in animated_strips:
            continue
        if occ["draggable"]:
            static_canvas.alpha_composite(Image.open(out / occ["file"]).convert("RGBA"), (occ["x"], occ["y"]))

    draw_order = [
        "balcony_rail_2f_center",
        "left_2f_plant",
        "alchemy_desk_2f",
        "lemon_tree_planter",
        "lotus_fountain",
        "apothecary_tea_bar",
        "stair_foot_plant",
        "tea_nook_set",
    ]

    full_frames = []
    closeup_frames = []
    crop_box = (240, 165, 1088, 642)
    diff_accum = []
    prev_arr = None

    for fi in range(n_frames):
        fr = static_canvas.copy()
        for name in draw_order:
            if name not in animated_strips:
                continue
            strip, meta, ox, oy = animated_strips[name]
            tile = strip.crop((fi * meta["w"], 0, (fi + 1) * meta["w"], meta["h"]))
            fr.alpha_composite(tile, (ox + meta["dx"], oy + meta["dy"]))

        for m, fg_st in zip(fg_meta, fg_imgs):
            tile = fg_st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"]))
            fr.alpha_composite(tile, (m["x"], m["y"]))

        arr = np.array(fr.convert("RGB"))
        if prev_arr is not None:
            diff_accum.append(float(np.abs(arr.astype(np.float32) - prev_arr.astype(np.float32)).mean()))
        prev_arr = arr.copy()

        rgb_im = Image.fromarray(arr, "RGB")
        full_frames.append(rgb_im.resize((672, 378), Image.Resampling.NEAREST))
        closeup_frames.append(rgb_im.crop(crop_box).resize((640, 360), Image.Resampling.NEAREST))

    p_full_ref = full_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    full_q = [f.quantize(palette=p_full_ref, dither=Image.Dither.NONE) for f in full_frames]
    full_q[0].save(anim_dir / "scene_preview.gif", save_all=True, append_images=full_q[1:], duration=FRAME_MS, loop=0, optimize=True)

    p_close_ref = closeup_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    close_q = [f.quantize(palette=p_close_ref, dither=Image.Dither.NONE) for f in closeup_frames]
    close_q[0].save(anim_dir / "scene_closeup_showcase.gif", save_all=True, append_images=close_q[1:], duration=FRAME_MS, loop=0, optimize=True)

    mean_diff = float(np.mean(diff_accum)) if diff_accum else 0.0
    print(f"V7.2 Cozy Micro-Motion COMPLETE: {n_frames}f @ {FPS}fps (3.24s loop) | meanFrameDiff={mean_diff:.3f}")


if __name__ == "__main__":
    build_v7_animations(Path(sys.argv[1]))
