"""
NB3 Pixel Scene Craft V7.2 — Outdoor Pure-Ground Water Flow + Organic Tree & Grass Animator
============================================================================================
Engineered specifically for full-bleed 1344x756 outdoor RPG maps with:
  1. TRUE DIRECTIONAL WATER FLOW (`flow_rivers`):
     - Multi-layered broken pixel shimmer dashes & depth wavelets advecting smoothly downstream
       along each river/canal's exact (vx, vy) direction vector (2x2 pixel-snapped, seamless 24f loop!)
     - Gentle shoreline/boulder foam curl where water meets banks, rocks, or piers
  2. SEAMLESS CASCADING WATERFALLS (`waterfalls`):
     - Continuous downward vertical scrolling foam curtains + rising fine mist + plunge-pool splash rings
  3. RADIAL / OASIS WATER RIPPLES (`water_pools`):
     - Expanding concentric ripples around spouts/falls + gentle drifting water sparkles
  4. ORGANIC TRAVELING-WAVE TREE CANOPY MICRO-MOTION (`tree_sway_props`):
     - 100% locked trunks/roots/shadows (ZERO cardboard-cutout whole-tree sliding!)
     - Subtle phase-staggered 2D traveling breeze wave (+-1px to +-2px snapped) across upper & outer
       leaf clusters + quiet dappled sunlit leaf glint!
  5. MEADOW GRASS, REEDS, BAMBOO & WILDFLOWER MICRO-SWAY (`grass_zones`):
     - Hue-protected grass/reed polygons on `base_clean.png` (stone roads, wooden bridges & dirt
       remain 100.00% StaticBoil == 0.000!) with lazy traveling wind waves gently tipping grass blades!
  6. COZY ATMOSPHERE (`fg_regions`):
     - Fireplaces/campfires, hot-spring/ramen steam, tight subtle lantern warmth (+-4%), CRT scanlines,
       sparse slow seasonal leaves/petals/snowflakes/fireflies!

Loop rhythm: 24 frames @ 8 FPS (3.0s calm, seamless natural outdoor loop; all strips <= 10,000px wide).
"""
import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

FPS = 8.0
FRAME_MS = 125  # 24 * 125ms = 3.00s silky outdoor rhythm


def _blend_px2(rgba: np.ndarray, px: float, py: float, rgb, alpha: float):
    h, w = rgba.shape[:2]
    ix = int(round(px)) & ~1
    iy = int(round(py)) & ~1
    if alpha <= 0.02:
        return
    for dy in (0, 1):
        for dx in (0, 1):
            ny, nx = iy + dy, ix + dx
            if 0 <= ny < h and 0 <= nx < w:
                old = rgba[ny, nx].astype(np.float32)
                oa = old[3] / 255.0
                na = alpha + oa * (1.0 - alpha)
                if na > 1e-4:
                    for c in range(3):
                        old[c] = (rgb[c] * alpha + old[c] * oa * (1.0 - alpha)) / na
                    old[3] = min(255.0, na * 255.0)
                    rgba[ny, nx] = np.clip(old, 0, 255).astype(np.uint8)


def _draw_steam_wisp(rgba: np.ndarray, sx: float, sy: float, phase: float,
                     height: float = 28.0, amp: float = 3.0, count: int = 3,
                     rgb=(250, 252, 252), max_alpha: float = 0.46):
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
            _blend_px2(rgba, px, py, rgb, max_alpha * env * (1.0 - seg * 0.16))


def _add_tight_lamp(rgba: np.ndarray, cx: float, cy: float, radius: float,
                    color=(255, 216, 132), strength: float = 0.07, bloom_alpha: float = 68.0):
    h, w = rgba.shape[:2]
    x0 = max(0, int(cx - radius)); x1 = min(w, int(cx + radius) + 1)
    y0 = max(0, int(cy - radius)); y1 = min(h, int(cy + radius) + 1)
    if x1 <= x0 or y1 <= y0:
        return
    yy, xx = np.mgrid[y0:y1, x0:x1]
    d = np.hypot(xx - cx, yy - cy) / max(1.0, radius)
    fall = np.clip(1.0 - d, 0.0, 1.0) ** 2.3 * strength
    sub = rgba[y0:y1, x0:x1].astype(np.float32)
    op = sub[:, :, 3] > 20
    for c in range(3):
        sub[:, :, c] = np.where(op, np.clip(sub[:, :, c] + color[c] * fall, 0, 255), float(color[c]))
    sub[:, :, 3] = np.where(op, sub[:, :, 3], np.clip(sub[:, :, 3] + fall * bloom_alpha, 0, 255))
    rgba[y0:y1, x0:x1] = sub.astype(np.uint8)


def _draw_fire(rgba: np.ndarray, fx: float, fy: float, fw: float, fh: float, phase: float, embers: int = 3):
    cols = ((255, 168, 52), (255, 224, 118), (255, 118, 38))
    for k, ox in enumerate((-fw * 0.28, 0.0, fw * 0.28)):
        sway = math.sin((phase + k * 0.33) * math.pi * 2.0) * 2.0
        cur_h = fh * (0.68 + 0.32 * math.sin((phase * 2.0 + k * 0.4) * math.pi * 2.0))
        steps = max(2, int(cur_h // 2))
        for s in range(steps):
            u = s / float(max(1, steps))
            _blend_px2(rgba, fx + ox + sway * u, fy - s * 2, cols[k % 3] if u > 0.35 else cols[1], 0.70 * (1.0 - 0.35 * u))
    for k in range(embers):
        u = (phase + k / float(max(1, embers))) % 1.0
        _blend_px2(rgba, fx + (k - 1) * fw * 0.32 + math.sin(u * math.pi * 2.2 + k) * 3.0,
                   fy - fh * 0.5 - u * (fh * 1.5 + 8.0), (255, 214, 108), 0.72 * math.sin(u * math.pi))


def _water_mask_from_poly(base_arr: np.ndarray, poly, hue_filter: str = "aqua"):
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = max(0, int(min(xs)) - 2) & ~1
    y0 = max(0, int(min(ys)) - 2) & ~1
    x1 = min(base_arr.shape[1], int(max(xs)) + 4) & ~1
    y1 = min(base_arr.shape[0], int(max(ys)) + 4) & ~1
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = base_arr[y0:y1, x0:x1]
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    pm = (np.array(pim) > 127) & (sub[:, :, 3] > 180)
    if hue_filter == "aqua":
        # Protects warm wood bridges, stone rocks, lily pads (high g-b), red leaves, boats!
        is_w = pm & (b >= r - 2) & (g >= r - 4) & (b > 78) & ((g - b) < 34) & ((r + g + b) < 715)
    elif hue_filter == "snow_aqua":
        # Strict high-chroma emerald/teal hot-spring water: 100% rejects white/blue-grey snow & dark snow rocks!
        is_w = pm & ((g - r) >= 16) & ((b - r) >= 16) & (r < 170) & (g > 85) & ((g - b) < 28)
    elif hue_filter == "snow_cascade":
        # Strictly inside tight waterfall polygon on snowy scenes: teal water OR crisp bright falling cyan-white foam, rejects dark brown/grey rock
        is_w = pm & ((((g - r) >= 14) & ((b - r) >= 14)) | ((b > 175) & (g > 175) & ((b - r) >= 6)))
    elif hue_filter == "dark_water":
        # Moonlit marsh creek: strict cool blue-teal water chroma, rejects grey stone, mud & dark moss banks!
        is_w = pm & ((g - r) >= 8) & ((b - r) >= 10) & (r < 140) & (g > 58) & (b > 65) & ((g - b) < 18)
    elif hue_filter == "neon_canal":
        # Dark cyberpunk canal water + vibrant cyan/magenta reflections, rejects neutral grey concrete & railings!
        sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        is_w = pm & (sat >= 16) & ((b >= r) | ((r > 130) & (b > 110))) & ((r + g + b) < 520)
    else:
        is_w = pm
    return x0, y0, w, h, sub, is_w


def build_flowing_river_strip(base_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """True directional flowing river/canal/brook animation with multi-layer advected pixel streaks!"""
    x0, y0, w, h, sub, is_w = _water_mask_from_poly(base_arr, cfg["poly"], cfg.get("hue_filter", "aqua"))
    # Flow direction unit vector (downstream!) in screen pixels
    fx, fy = float(cfg.get("flow_vec", [-0.894, 0.447])[0]), float(cfg.get("flow_vec", [-0.894, 0.447])[1])
    flen = math.hypot(fx, fy) or 1.0
    ux, uy = fx / flen, fy / flen
    px_n, py_n = -uy, ux  # perpendicular across stream width

    # Compute coordinates at 2x2 pixel-art grid so every water streak snaps cleanly to 2x2 pixels!
    gh, gw = h // 2, w // 2
    is_w2 = is_w[0::2, 0::2]
    sub2 = sub[0::2, 0::2]
    yy, xx = np.mgrid[:gh, :gw]
    # Use GLOBAL art-pixel coordinates so chunked river strips share seamless phase across boundaries!
    gx = xx + (x0 // 2)
    gy = yy + (y0 // 2)
    # Along-stream coordinate `s` & across-stream coordinate `t` (in global art pixels!)
    s_coord = gx * ux + gy * uy
    t_coord = gx * px_n + gy * py_n

    # Detect shoreline edge pixels inside water (water pixels adjacent to non-water bank/rocks/piers!)
    pad = np.pad(is_w2, 1, mode="constant", constant_values=False)
    shore = is_w2 & (~(pad[:-2, 1:-1] & pad[2:, 1:-1] & pad[1:-1, :-2] & pad[1:-1, 2:]))

    # Periodic stream cycle length in art-pixels (travels `speed_art_px` over 24 frames -> exact seamless wrap!)
    cycle = float(cfg.get("cycle", 24.0))
    boost = cfg.get("boost_rgb", [36, 48, 52])
    dark_trough = cfg.get("trough_rgb", [14, 10, 4])

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        # Advect `s_adv` DOWNSTREAM cleanly by `ph * cycle`
        s_adv = s_coord - ph * cycle
        # Organic broken pixel-art flow ribbons (NOT straight parallel ruler stripes!):
        # Quantize cross-stream lanes `lane` and vary phase per lane smoothly so streaks stagger like real current!
        lane_wave = np.sin(t_coord * 0.42 + np.sin(s_adv * 0.14) * 1.6)
        # Primary bright current streaks: crisp broken 5-10 art-pixel dashes traveling downstream
        dash_main = np.sin((s_adv / cycle) * math.pi * 2.0 + np.floor(t_coord * 0.35) * 1.9)
        streak1 = is_w2 & (dash_main > 0.74) & (np.abs(np.sin(t_coord * 0.55 + np.sin(s_coord * 0.08) * 1.2)) > 0.82)
        # Secondary finer sunlit/moonlit sparkle dashes moving slightly offset
        s_adv2 = s_coord - ((ph + 0.5) % 1.0) * cycle
        dash_sec = np.sin((s_adv2 / cycle) * math.pi * 2.0 + np.floor(t_coord * 0.50 + 2.3) * 2.4)
        streak2 = is_w2 & (~streak1) & (dash_sec > 0.80) & (np.abs(np.cos(t_coord * 0.68 - np.sin(s_coord * 0.09))) > 0.85)
        # Gentle dark current troughs just beside primary ripples for rich water body depth
        trough = is_w2 & (~streak1) & (~streak2) & (lane_wave < -0.78) & (np.sin((s_adv / cycle) * math.pi * 2.0 + 1.2) > 0.45)
        # Gentle shoreline white-water foam curl around banks & river boulders!
        shore_foam = shore & (np.sin((s_adv / cycle) * math.pi * 2.0 + t_coord * 0.6) > 0.52)

        fr2 = np.zeros((gh, gw, 4), dtype=np.uint8)
        if trough.any():
            fr2[trough, 0] = np.clip(sub2[trough, 0].astype(np.int32) - dark_trough[0], 0, 255).astype(np.uint8)
            fr2[trough, 1] = np.clip(sub2[trough, 1].astype(np.int32) - dark_trough[1], 0, 255).astype(np.uint8)
            fr2[trough, 2] = np.clip(sub2[trough, 2].astype(np.int32) - dark_trough[2], 0, 255).astype(np.uint8)
            fr2[trough, 3] = 155
        if streak2.any():
            fr2[streak2, 0] = np.clip(sub2[streak2, 0].astype(np.int32) + int(boost[0] * 0.65), 0, 255).astype(np.uint8)
            fr2[streak2, 1] = np.clip(sub2[streak2, 1].astype(np.int32) + int(boost[1] * 0.65), 0, 255).astype(np.uint8)
            fr2[streak2, 2] = np.clip(sub2[streak2, 2].astype(np.int32) + int(boost[2] * 0.65), 0, 255).astype(np.uint8)
            fr2[streak2, 3] = 185
        if streak1.any():
            fr2[streak1, 0] = np.clip(sub2[streak1, 0].astype(np.int32) + boost[0], 0, 255).astype(np.uint8)
            fr2[streak1, 1] = np.clip(sub2[streak1, 1].astype(np.int32) + boost[1], 0, 255).astype(np.uint8)
            fr2[streak1, 2] = np.clip(sub2[streak1, 2].astype(np.int32) + boost[2], 0, 255).astype(np.uint8)
            fr2[streak1, 3] = 220
        if shore_foam.any():
            fr2[shore_foam, 0] = np.clip(sub2[shore_foam, 0].astype(np.int32) + int(boost[0] * 1.15), 0, 255).astype(np.uint8)
            fr2[shore_foam, 1] = np.clip(sub2[shore_foam, 1].astype(np.int32) + int(boost[1] * 1.15), 0, 255).astype(np.uint8)
            fr2[shore_foam, 2] = np.clip(sub2[shore_foam, 2].astype(np.int32) + int(boost[2] * 1.15), 0, 255).astype(np.uint8)
            fr2[shore_foam, 3] = 205

        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"id": cfg["id"], "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS}


def build_waterfall_strip(base_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Seamless downward scrolling waterfall curtain + bubbling plunge splash & mist puffs!"""
    x0, y0, w, h, sub, is_w = _water_mask_from_poly(base_arr, cfg["poly"], cfg.get("hue_filter", "aqua"))
    gh, gw = h // 2, w // 2
    is_w2 = is_w[0::2, 0::2]
    sub2 = sub[0::2, 0::2]
    yy, xx = np.mgrid[:gh, :gw]
    cycle = float(cfg.get("cycle", 16.0))
    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))

    # Find bottom splash line inside waterfall mask
    ys_w, xs_w = np.nonzero(is_w2)
    bot_y = int(ys_w.max()) if len(ys_w) else gh - 4
    mid_x = float(xs_w.mean()) if len(xs_w) else gw * 0.5
    span_x = float(xs_w.max() - xs_w.min()) if len(xs_w) else gw * 0.6

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        # Continuous downward scrolling vertical white-aqua water columns!
        y_adv = yy - ph * cycle
        col_phase = np.sin(xx * 0.95) * 3.0 + np.cos(xx * 0.45) * 2.0
        ribbon = is_w2 & (np.sin(((y_adv + col_phase) / cycle) * math.pi * 2.0) > 0.52)
        foam_bright = is_w2 & (np.sin(((y_adv * 1.0 + col_phase * 1.4) / cycle) * math.pi * 2.0) > 0.80)

        fr2 = np.zeros((gh, gw, 4), dtype=np.uint8)
        if ribbon.any():
            fr2[ribbon, 0] = np.clip(sub2[ribbon, 0].astype(np.int32) + 32, 0, 255).astype(np.uint8)
            fr2[ribbon, 1] = np.clip(sub2[ribbon, 1].astype(np.int32) + 44, 0, 255).astype(np.uint8)
            fr2[ribbon, 2] = np.clip(sub2[ribbon, 2].astype(np.int32) + 48, 0, 255).astype(np.uint8)
            fr2[ribbon, 3] = 205
        if foam_bright.any():
            fr2[foam_bright, :3] = [238, 252, 255]
            fr2[foam_bright, 3] = 225

        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)
        # Plunge-pool rising fine white splash mist puffs right at waterfall foot!
        for k in range(5):
            u = (ph + k / 5.0) % 1.0
            mx = (mid_x + ((k - 2) * span_x * 0.18) + math.sin(u * math.pi * 2 + k) * 3.0) * 2.0
            my = (bot_y - u * 10.0) * 2.0
            _blend_px2(fr, mx, my, (242, 253, 255), 0.58 * math.sin(u * math.pi))
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"id": cfg["id"], "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS}


def build_grass_wind_strip(base_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Subtle, serene traveling wind wave gently tipping grass tufts, reeds, ferns & wildflowers!
    Stone roads, dirt paths, wood planks, and masonry stay 100.00% untouched (StaticBoil == 0.0)."""
    poly = cfg["poly"]
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = max(0, int(min(xs)) - 2) & ~1
    y0 = max(0, int(min(ys)) - 2) & ~1
    x1 = min(base_arr.shape[1], int(max(xs)) + 4) & ~1
    y1 = min(base_arr.shape[0], int(max(ys)) + 4) & ~1
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = base_arr[y0:y1, x0:x1]
    gh, gw = h // 2, w // 2
    sub2 = sub[0::2, 0::2]
    pm2 = (np.array(pim)[0::2, 0::2] > 127) & (sub2[:, :, 3] > 180)
    r = sub2[:, :, 0].astype(np.int32)
    g = sub2[:, :, 1].astype(np.int32)
    b = sub2[:, :, 2].astype(np.int32)

    gtype = cfg.get("grass_filter", "green")
    if gtype == "green":
        # Natural foliage/grass/reed greens & olive hues (excludes grey stone, brown wood, blue water!)
        is_g = pm2 & (g >= r + 4) & (g >= b + 8) & (g > 52) & (g < 225)
    elif gtype == "autumn_reed":
        # Golden pampas / autumn grass & reeds
        is_g = pm2 & (((g >= b + 12) & (r > 70)) | ((r > 125) & (g > 85) & (b < 90)))
    elif gtype == "night_grass":
        # Moonlit dark teal-emerald marsh reeds & grass
        is_g = pm2 & (g >= r + 4) & (g > 38) & (g < 155) & ((b - g) < 16)
    elif gtype == "bamboo":
        # Tall sunlit bamboo foliage & stalks
        is_g = pm2 & (g >= b + 14) & (g > 60) & (g < 225)
    else:
        is_g = pm2

    # Identify crisp blade-tip edge pixels (upper-contrast texture pixels inside grass) so ONLY
    # natural tufted grass tips rustle as the wind wave passes — NEVER flat solid turf blobs!
    lum = (r + g + b) / 3.0
    lpad = np.pad(lum, 1, mode="edge")
    grad = np.abs(lum - lpad[:-2, 1:-1]) + np.abs(lum - lpad[1:-1, :-2])
    # Select tuft tips that stand out slightly from surrounding grass
    is_tuft = is_g & (grad > float(cfg.get("tuft_grad", 16.0)))
    yy, xx = np.mgrid[:gh, :gw]
    # Global art-pixel coordinates so chunked meadow strips share one seamless continuous wind wave!
    gx = xx + (x0 // 2)
    gy = yy + (y0 // 2)
    wave_coord = gx * 0.72 + gy * 0.45

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        # Smooth traveling wind gust envelope (brief gentle nod as gust passes each tuft!)
        gust = np.sin((wave_coord / 42.0 - ph) * math.pi * 2.0)
        bend = is_tuft & (gust > 0.62)
        fr2 = np.zeros((gh, gw, 4), dtype=np.uint8)
        # Shift only the bent grass-tuft blade tips by +1 art-pixel in wind direction & catch subtle sun glint!
        ys_b, xs_b = np.nonzero(bend)
        if len(xs_b):
            nx = np.clip(xs_b + 1, 0, gw - 1)
            # Slightly brighten the bent grass blade tip to mimic sunlight glancing off bending grass!
            fr2[ys_b, nx, 0] = np.clip(sub2[ys_b, xs_b, 0].astype(np.int32) + 14, 0, 255).astype(np.uint8)
            fr2[ys_b, nx, 1] = np.clip(sub2[ys_b, xs_b, 1].astype(np.int32) + 18, 0, 255).astype(np.uint8)
            fr2[ys_b, nx, 2] = np.clip(sub2[ys_b, xs_b, 2].astype(np.int32) + 8, 0, 255).astype(np.uint8)
            fr2[ys_b, nx, 3] = 225
            # Soft shade at previous tip cell so blade visually leans without leaving harsh holes
            fr2[ys_b, xs_b, 0] = np.clip(sub2[ys_b, xs_b, 0].astype(np.int32) - 10, 0, 255).astype(np.uint8)
            fr2[ys_b, xs_b, 1] = np.clip(sub2[ys_b, xs_b, 1].astype(np.int32) - 8, 0, 255).astype(np.uint8)
            fr2[ys_b, xs_b, 2] = np.clip(sub2[ys_b, xs_b, 2].astype(np.int32) - 6, 0, 255).astype(np.uint8)
            fr2[ys_b, xs_b, 3] = 165

        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"id": cfg["id"], "layer": "base", "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS}


def animate_organic_tree_prop(prop_im: Image.Image, n_frames: int = 24,
                              canopy_ratio: float = 0.62, amp_art_px: float = 1.15):
    """Organic traveling-wave micro-motion on tree canopies & bushes!
    - Trunk & roots below `canopy_ratio` stay 100.00% rock-solid (0px movement!)
    - Upper & outer foliage clusters ripple subtly with a traveling phase-staggered 1 art-pixel (2px)
      breeze wave so branches rustle independently rather than sliding like a rigid cardboard cutout!"""
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    # Pad odd width/height by 1 transparent pixel so 2x2 art-pixel grid matches exact shape!
    if h % 2 == 1:
        base = np.pad(base, ((0, 1), (0, 0), (0, 0)), mode="constant", constant_values=0)
        h += 1
    if w % 2 == 1:
        base = np.pad(base, ((0, 0), (0, 1), (0, 0)), mode="constant", constant_values=0)
        w += 1
    # Work at 2x2 art-pixel resolution for razor-sharp pixel-aligned sway!
    base2 = base[0::2, 0::2]
    gh, gw = base2.shape[:2]
    pad2 = 2  # 2 art-px = 4 screen-px padding on each side
    ngw = gw + pad2 * 2
    nw, nh = ngw * 2, gh * 2
    strip = Image.new("RGBA", (nw * n_frames, nh), (0, 0, 0, 0))
    split_gy = int(round(gh * canopy_ratio))
    cx2 = gw * 0.5

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr2 = np.zeros((gh, ngw, 4), dtype=np.uint8)
        # Lock lower trunk, roots, planter, base rock 100% solid!
        fr2[split_gy:, pad2:pad2 + gw, :] = base2[split_gy:, :, :]

        # Traveling organic breeze wave across upper canopy bands (staggered by Y and X!)
        for gy in range(split_gy):
            # Taper smoothly to 0 as we approach the solid trunk!
            h_factor = ((split_gy - gy) / float(max(1, split_gy))) ** 0.80
            # Left/mid/right foliage sub-clusters have subtle phase lag so canopy ripples organically!
            for gx in range(gw):
                px_val = base2[gy, gx]
                if px_val[3] < 20:
                    continue
                # Gentle intermittent wind pulse (calm half the cycle, soft lean during breeze pass!)
                wave = math.sin(ph * math.pi * 2.0 - gx * 0.09 - gy * 0.07)
                # Edge leaves lean slightly more than inner trunk-anchored branches
                dist_edge = min(1.0, abs(gx - cx2) / max(4.0, gw * 0.35))
                raw_sh = max(0.0, wave) * amp_art_px * h_factor * (0.55 + 0.45 * dist_edge)
                sh = 1 if raw_sh > 0.56 else 0
                dst_x = pad2 + gx + sh
                if 0 <= dst_x < ngw:
                    fr2[gy, dst_x] = px_val

        # Fill any rare 1-art-px internal shear hairline inside foliage cleanly from original pixel
        alpha_orig = np.zeros((gh, ngw), dtype=bool)
        alpha_orig[:, pad2:pad2 + gw] = base2[:, :, 3] > 20
        alpha_new = fr2[:, :, 3] > 20
        # Tiny 1-pixel interior gap: orig opaque, left & right new opaque -> restore orig pixel!
        if ngw > 2:
            gap = (~alpha_new) & alpha_orig
            gap[:, 1:-1] &= alpha_new[:, :-2] & alpha_new[:, 2:]
            gap[:, 0] = False; gap[:, -1] = False
            ys_g, xs_g = np.nonzero(gap)
            if len(xs_g):
                fr2[ys_g, xs_g] = base2[ys_g, xs_g - pad2]

        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": n_frames, "fps": FPS, "dx": -pad2 * 2, "dy": 0}


def build_outdoor_fg_strip(cfg: dict, n_frames: int = 24):
    """Compact `layer: 'fg'` outdoor atmosphere: campfires, onsen/stall steam, tight lanterns, falling petals/leaves/snow & fireflies."""
    x0, y0, x1, y1 = cfg["box"]
    w, h = x1 - x0, y1 - y0
    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    rng = np.random.default_rng(abs(hash(cfg["id"])) % (2**31))

    particles = []
    for pz in cfg.get("particle_zones", []):
        px0, py0, px1, py1 = pz["box"]
        cnt = int(pz.get("count", 6))
        kind = pz.get("kind", "petal")  # petal | leaf | snow | firefly | mote
        col = tuple(pz.get("rgb", [255, 224, 232]))
        for _ in range(cnt):
            particles.append((
                float(rng.uniform(px0 - x0, px1 - x0)),
                float(rng.uniform(py0 - y0, py1 - y0)),
                float(rng.uniform(0, 1)),
                kind, col
            ))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        arr = np.zeros((h, w, 4), dtype=np.uint8)

        for lg in cfg.get("lamps", []):
            pulse = 0.5 + 0.5 * math.sin((ph + float(lg.get("phase_off", 0.0))) * math.pi * 2.0)
            _add_tight_lamp(arr, lg["sx"] - x0, lg["sy"] - y0, float(lg.get("radius", 22)),
                            color=tuple(lg.get("rgb", [255, 214, 128])),
                            strength=float(lg.get("base", 0.06)) + float(lg.get("amp", 0.05)) * pulse)

        for fz in cfg.get("fires", []):
            _draw_fire(arr, fz["sx"] - x0, fz["sy"] - y0, float(fz.get("w", 16)), float(fz.get("h", 12)),
                       (ph + float(fz.get("phase_off", 0.0))) % 1.0, embers=int(fz.get("embers", 3)))

        for st in cfg.get("steams", []):
            _draw_steam_wisp(arr, st["sx"] - x0, st["sy"] - y0, (ph + float(st.get("phase_off", 0.0))) % 1.0,
                             height=float(st.get("height", 26)), amp=float(st.get("amp", 2.8)),
                             count=int(st.get("count", 3)), rgb=tuple(st.get("rgb", [252, 250, 244])),
                             max_alpha=float(st.get("alpha", 0.46)))

        for px0, py0, poff, kind, col in particles:
            u = (ph + poff) % 1.0
            if kind in ("petal", "leaf"):
                px = px0 + u * 28.0 + math.sin(u * math.pi * 2.2 + poff * 6.0) * 8.0
                py = py0 + u * 44.0
                a = 0.78 * math.sin(u * math.pi)
            elif kind == "snow":
                px = px0 - u * 18.0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 5.0
                py = py0 + u * 52.0
                a = 0.76 * math.sin(u * math.pi)
            elif kind == "firefly":
                px = px0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 10.0
                py = py0 + math.cos(u * math.pi * 2.0 + poff * 4.0) * 6.0
                a = 0.82 * (math.sin(u * math.pi) ** 1.6)
            elif kind == "rain":
                px = px0 - u * 18.0
                py = py0 + u * 64.0
                a = 0.62 * math.sin(u * math.pi)
                _blend_px2(arr, px + 2, py - 6, col, a * 0.55)
            elif kind == "fountain":
                # Arcing water droplets rising from spout and landing in basin
                ang = (poff - 0.5) * 1.4
                px = px0 + math.sin(ang) * u * 26.0
                py = py0 - math.sin(u * math.pi) * 20.0 + u * 14.0
                a = 0.78 * math.sin(u * math.pi)
            else:
                px = px0 + u * 16.0
                py = py0 + u * 10.0
                a = 0.48 * math.sin(u * math.pi)
            _blend_px2(arr, px, py, col, a)

        strip.paste(Image.fromarray(arr, "RGBA"), (fi * w, 0))
    return strip, {"id": cfg["id"], "layer": "fg", "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS}


def run_outdoor_v7_anim(scene_dir: Path, n_frames: int = 24):
    spec = json.loads((scene_dir / "v7_spec.json").read_text(encoding="utf-8"))
    acfg = spec.get("v7_outdoor_anim", {})
    out = scene_dir / "out"
    anim_dir = out / "anim"
    anim_dir.mkdir(parents=True, exist_ok=True)
    rt_path = out / "scene_runtime.json"
    rt = json.loads(rt_path.read_text(encoding="utf-8"))

    base_im = Image.open(out / "base_clean.png").convert("RGBA")
    base_arr = np.array(base_im)
    W, H = base_im.size

    # 1. Organic traveling-wave tree & bush micro-motion on draggable props!
    tree_cfg = {t["name"]: t for t in acfg.get("tree_sway_props", [])}
    animated_props = {}
    for occ in rt["occluders"]:
        if occ["name"] in tree_cfg:
            tc = tree_cfg[occ["name"]]
            im = Image.open(out / occ["file"]).convert("RGBA")
            st, meta = animate_organic_tree_prop(
                im, n_frames=n_frames,
                canopy_ratio=float(tc.get("canopy_ratio", 0.62)),
                amp_art_px=float(tc.get("amp_art_px", 1.15)),
            )
            rel = f"anim/{occ['name']}_{n_frames}f.png"
            st.save(out / rel)
            occ["anim_sheet"] = {"file": rel, **meta}
            animated_props[occ["name"]] = (st, meta, occ["x"], occ["y"])
            print(f"  [TREE  ] {occ['name']:24s} -> {rel} ({st.width}x{st.height})")

    # 2. Directional flowing rivers, cascades, meadow grass wind & fg atmosphere!
    scene_anims = []
    anim_loaded = []
    for rc in acfg.get("flow_rivers", []):
        st, meta = build_flowing_river_strip(base_arr, rc, n_frames=n_frames)
        rel = f"anim/{rc['id']}_{n_frames}f.png"
        st.save(out / rel)
        meta["file"] = rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [RIVER ] {rc['id']:24s} -> {rel} ({st.width}x{st.height})")

    for wf in acfg.get("waterfalls", []):
        st, meta = build_waterfall_strip(base_arr, wf, n_frames=n_frames)
        rel = f"anim/{wf['id']}_{n_frames}f.png"
        st.save(out / rel)
        meta["file"] = rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [FALLS ] {wf['id']:24s} -> {rel} ({st.width}x{st.height})")

    for gz in acfg.get("grass_zones", []):
        st, meta = build_grass_wind_strip(base_arr, gz, n_frames=n_frames)
        rel = f"anim/{gz['id']}_{n_frames}f.png"
        st.save(out / rel)
        meta["file"] = rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GRASS ] {gz['id']:24s} -> {rel} ({st.width}x{st.height})")

    for fc in acfg.get("fg_regions", []):
        st, meta = build_outdoor_fg_strip(fc, n_frames=n_frames)
        rel = f"anim/{fc['id']}_{n_frames}f.png"
        st.save(out / rel)
        meta["file"] = rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [FG    ] {fc['id']:24s} -> {rel} ({st.width}x{st.height})")

    rt["animated"] = True
    rt["animations"] = scene_anims
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["showcase_gif"] = "anim/scene_closeup_showcase.gif"
    rt_path.write_text(json.dumps(rt, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3. Export silky 24-frame full-bleed preview GIF (672x378) + intimate 1:1 closeup GIF (640x360)!
    static_props = []
    for occ in rt["occluders"]:
        if occ["draggable"] and occ["name"] not in animated_props:
            static_props.append((occ["x"], occ["y"], Image.open(out / occ["file"]).convert("RGBA")))
    fixed_fg_props = []
    for occ in rt["occluders"]:
        if (not occ["draggable"]) and occ["name"] not in animated_props:
            fixed_fg_props.append((occ["x"], occ["y"], Image.open(out / occ["file"]).convert("RGBA")))

    crop_box = tuple(acfg.get("closeup_box", [260, 140, 1060, 590]))
    full_frames = []
    close_frames = []
    diffs = []
    prev_arr = None

    for fi in range(n_frames):
        fr = base_im.copy()
        for m, st in anim_loaded:
            if m["layer"] == "base":
                tile = st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"]))
                fr.alpha_composite(tile, (m["x"], m["y"]))
        for sx, sy, pim in static_props:
            fr.alpha_composite(pim, (sx, sy))
        for name, (st, meta, ox, oy) in animated_props.items():
            tile = st.crop((fi * meta["w"], 0, (fi + 1) * meta["w"], meta["h"]))
            fr.alpha_composite(tile, (ox + meta["dx"], oy + meta["dy"]))
        for sx, sy, pim in fixed_fg_props:
            fr.alpha_composite(pim, (sx, sy))
        for m, st in anim_loaded:
            if m["layer"] == "fg":
                tile = st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"]))
                fr.alpha_composite(tile, (m["x"], m["y"]))

        rgb = fr.convert("RGB")
        arr = np.array(rgb)
        if prev_arr is not None:
            diffs.append(float(np.abs(arr.astype(np.float32) - prev_arr.astype(np.float32)).mean()))
        prev_arr = arr
        full_frames.append(rgb.resize((672, 378), Image.Resampling.NEAREST))
        close_frames.append(rgb.crop(crop_box).resize((640, 360), Image.Resampling.NEAREST))

    pref = full_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    fq = [f.quantize(palette=pref, dither=Image.Dither.NONE) for f in full_frames]
    fq[0].save(anim_dir / "scene_preview.gif", save_all=True, append_images=fq[1:], duration=FRAME_MS, loop=0, optimize=True)

    cref = close_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    cq = [f.quantize(palette=cref, dither=Image.Dither.NONE) for f in close_frames]
    cq[0].save(anim_dir / "scene_closeup_showcase.gif", save_all=True, append_images=cq[1:], duration=FRAME_MS, loop=0, optimize=True)

    print(f"V7.2 Outdoor Anim COMPLETE: {spec['id']} | 24f @ {FPS}fps | meanFrameDiff={float(np.mean(diffs)):.3f}")


if __name__ == "__main__":
    run_outdoor_v7_anim(Path(sys.argv[1]))
