"""
NB3 Pixel Side-Scroller Craft V2.1 — Strict Static-vs-GIF Modular Animator
==========================================================================
Enforces the strict production standard:
  - EVERY moving object (trees, cherry blossom canopy, sky-airship w/ spinning propellers & fluttering
    flags, spinning giant waterwheel, counter-rotating lighthouse clockwork gears, sweeping lighthouse
    beacon, waterfalls, flowing rivers/lagoons, pools, grass/vines, hanging lanterns, drifting sky
    clouds, fire, particles) is exported BOTH as:
      1) A complete, self-contained, transparent-background looping GIF: `out/gifs/<id>.gif`
      2) A matching 24-frame horizontal sprite strip for 60FPS engine rendering: `out/anim/<id>_24f.png`
  - ONLY 100% completely immovable objects (rock cliffs, buildings, bridge masonry, wooden decks/pilings,
    tree trunks, crates/barrels/static rails, static distant mountains) remain in `out/static/` PNGs!
    All extracted playplane water, waterfalls, cherry blossoms, grass, gears & swinging lanterns are
    cleanly punched out (alpha=0) from `out/static/playplane_static.png` so ZERO moving objects live
    inside static images!
"""
import json
import math
import shutil
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

FPS = 8.0
FRAME_MS = 125  # 24 * 125ms = 3.0s seamless outdoor loop


def save_transparent_gif(frames_rgba: list[Image.Image], out_path: Path, duration_ms: int = FRAME_MS, alpha_thresh: int = 96):
    """Export crisp pixel-art transparent-background looping GIF (disposal=2, 255 colors + index 255 = alpha=0, zero dither)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if not frames_rgba:
        return
    # Build shared 255-color palette from visible pixels sampled across keyframes
    sample_idx = sorted(set([0, len(frames_rgba) // 3, (2 * len(frames_rgba)) // 3, len(frames_rgba) - 1]))
    opaque_chunks = []
    for idx in sample_idx:
        arr = np.array(frames_rgba[idx].convert("RGBA"))
        m = arr[:, :, 3] >= alpha_thresh
        if m.any():
            opaque_chunks.append(arr[m, :3])
    if opaque_chunks:
        all_px = np.concatenate(opaque_chunks, axis=0)
        # Subsample to at most 40,000 pixels for fast exact median-cut palette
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

    # Reserve index 255 for transparent background (bright unused chroma key rgb in palette slot 255)
    full_pal = raw_pal + [255, 0, 255]
    pal_img = Image.new("P", (1, 1))
    pal_img.putpalette(full_pal)

    p_frames = []
    for fr in frames_rgba:
        rgba = np.array(fr.convert("RGBA"))
        alpha = rgba[:, :, 3]
        # Quantize RGB using the 255-color palette (index 0..254)
        q_rgb = Image.fromarray(rgba[:, :, :3], "RGB").quantize(palette=pal_img, dither=Image.Dither.NONE)
        q_arr = np.array(q_rgb, dtype=np.uint8)
        # Ensure visible pixels never collide with reserved transparent index 255
        q_arr[q_arr == 255] = 0
        # Map transparent pixels strictly to index 255
        q_arr[alpha < alpha_thresh] = 255
        pf = Image.fromarray(q_arr, "P")
        pf.putpalette(full_pal)
        p_frames.append(pf)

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


def strip_to_frames(strip: Image.Image, w: int, h: int, n_frames: int) -> list[Image.Image]:
    return [strip.crop((fi * w, 0, (fi + 1) * w, h)) for fi in range(n_frames)]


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


def _water_mask_from_poly(src_arr: np.ndarray, poly, hue_filter: str = "aqua"):
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = max(0, int(min(xs)) - 2) & ~1
    y0 = max(0, int(min(ys)) - 2) & ~1
    x1 = min(src_arr.shape[1], int(max(xs)) + 4) & ~1
    y1 = min(src_arr.shape[0], int(max(ys)) + 4) & ~1
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = src_arr[y0:y1, x0:x1]
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    pm = (np.array(pim) > 127) & (sub[:, :, 3] > 180)
    if hue_filter == "aqua":
        is_w = pm & (b >= r - 2) & (g >= r - 4) & (b > 78) & ((g - b) < 34) & ((r + g + b) < 720)
    elif hue_filter == "lagoon_twilight":
        # Captures BOTH cool turquoise water AND golden-sunset reflections inside the lagoon (excludes dark stone pilings!)
        is_w = pm & (((b >= r - 8) & (g >= r - 8) & (b > 72)) | ((r > 155) & (g > 130) & (b > 95)))
    elif hue_filter == "sunset_falls":
        # Distant sunset-lit waterfalls (pale cool aqua/cream streaks against warm peach sky)
        is_w = pm & (b > 144) & ((r - g) < 36) & ((r - b) < 88) & (g > 155)
    elif hue_filter == "snow_aqua":
        is_w = pm & ((g - r) >= 16) & ((b - r) >= 16) & (r < 170) & (g > 85) & ((g - b) < 28)
    elif hue_filter == "dark_water":
        is_w = pm & ((g - r) >= 8) & ((b - r) >= 10) & (r < 140) & (g > 58) & (b > 65) & ((g - b) < 18)
    elif hue_filter == "neon_canal":
        sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
        is_w = pm & (sat >= 16) & ((b >= r) | ((r > 130) & (b > 110))) & ((r + g + b) < 520)
    else:
        is_w = pm
    return x0, y0, w, h, sub, is_w, pm


def build_flowing_river_strip(src_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Exports COMPLETE self-contained opaque-water animated frames (so static playplane has ZERO water left!)."""
    x0, y0, w, h, sub, is_w, pm = _water_mask_from_poly(src_arr, cfg["poly"], cfg.get("hue_filter", "aqua"))
    fx, fy = float(cfg.get("flow_vec", [1.0, 0.0])[0]), float(cfg.get("flow_vec", [1.0, 0.0])[1])
    flen = math.hypot(fx, fy) or 1.0
    ux, uy = fx / flen, fy / flen
    px_n, py_n = -uy, ux

    is_w2 = is_w[0::2, 0::2]
    pm2 = pm[0::2, 0::2]
    sub2 = sub[0::2, 0::2]
    gh, gw = is_w2.shape[:2]
    yy, xx = np.mgrid[:gh, :gw]
    gx = xx + (x0 // 2)
    gy = yy + (y0 // 2)
    s_coord = gx * ux + gy * uy
    t_coord = gx * px_n + gy * py_n

    obs2 = pm2 & (~is_w2)
    opad = np.pad(obs2, 1, mode="constant", constant_values=False)
    shore = is_w2 & (opad[:-2, 1:-1] | opad[2:, 1:-1] | opad[1:-1, :-2] | opad[1:-1, 2:])
    cycle = float(cfg.get("cycle", 24.0))
    boost = cfg.get("boost_rgb", [38, 52, 56])
    dark_trough = cfg.get("trough_rgb", [14, 10, 4])

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        s_adv = s_coord - ph * cycle
        lane_wave = np.sin(t_coord * 0.42 + np.sin(s_adv * 0.14) * 1.6)
        dash_main = np.sin((s_adv / cycle) * math.pi * 2.0 + np.floor(t_coord * 0.35) * 1.9)
        streak1 = is_w2 & (dash_main > 0.74) & (np.abs(np.sin(t_coord * 0.55 + np.sin(s_coord * 0.08) * 1.2)) > 0.82)
        s_adv2 = s_coord - ((ph + 0.5) % 1.0) * cycle
        dash_sec = np.sin((s_adv2 / cycle) * math.pi * 2.0 + np.floor(t_coord * 0.50 + 2.3) * 2.4)
        streak2 = is_w2 & (~streak1) & (dash_sec > 0.80) & (np.abs(np.cos(t_coord * 0.68 - np.sin(s_coord * 0.09))) > 0.85)
        trough = is_w2 & (~streak1) & (~streak2) & (lane_wave < -0.78) & (np.sin((s_adv / cycle) * math.pi * 2.0 + 1.2) > 0.45)
        shore_foam = shore & (np.sin((s_adv / cycle) * math.pi * 2.0 + t_coord * 0.6) > 0.52)

        # Start with COMPLETE OPAQUE WATER PIXELS so this GIF is 100% self-contained!
        fr2 = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr2[is_w2] = sub2[is_w2]
        fr2[is_w2, 3] = 255
        if trough.any():
            for c in range(3):
                fr2[trough, c] = np.clip(sub2[trough, c].astype(np.int32) - dark_trough[c], 0, 255).astype(np.uint8)
        if streak2.any():
            for c in range(3):
                fr2[streak2, c] = np.clip(sub2[streak2, c].astype(np.int32) + int(boost[c] * 0.65), 0, 255).astype(np.uint8)
        if streak1.any():
            for c in range(3):
                fr2[streak1, c] = np.clip(sub2[streak1, c].astype(np.int32) + boost[c], 0, 255).astype(np.uint8)
        if shore_foam.any():
            for c in range(3):
                fr2[shore_foam, c] = np.clip(sub2[shore_foam, c].astype(np.int32) + int(boost[c] * 1.15), 0, 255).astype(np.uint8)

        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)[:h, :w]
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    # Full-res exact mask of extracted water pixels to punch out from static playplane
    cut_mask = np.repeat(np.repeat(is_w2, 2, axis=0), 2, axis=1)[:h, :w]
    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "水流/湖面",
        "layer": cfg.get("target_layer", "playplane"),
        "parallax_x": float(cfg.get("parallax_x", 1.0)),
        "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }, cut_mask


def build_waterfall_strip(src_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Exports COMPLETE self-contained cascading waterfall curtain + plunge mist on transparent BG."""
    x0, y0, w, h, sub, is_w, _ = _water_mask_from_poly(src_arr, cfg["poly"], cfg.get("hue_filter", "aqua"))
    is_w2 = is_w[0::2, 0::2]
    sub2 = sub[0::2, 0::2]
    gh, gw = is_w2.shape[:2]
    yy, xx = np.mgrid[:gh, :gw]
    cycle = float(cfg.get("cycle", 16.0))
    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))

    ys_w, xs_w = np.nonzero(is_w2)
    bot_y = int(ys_w.max()) if len(ys_w) else gh - 4
    mid_x = float(xs_w.mean()) if len(xs_w) else gw * 0.5
    span_x = float(xs_w.max() - xs_w.min()) if len(xs_w) else gw * 0.6

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        y_adv = yy - ph * cycle
        col_phase = np.sin(xx * 0.95) * 3.0 + np.cos(xx * 0.45) * 2.0
        ribbon = is_w2 & (np.sin(((y_adv + col_phase) / cycle) * math.pi * 2.0) > 0.52)
        foam_bright = is_w2 & (np.sin(((y_adv + col_phase * 1.4) / cycle) * math.pi * 2.0) > 0.80)

        # Complete self-contained waterfall body!
        fr2 = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr2[is_w2] = sub2[is_w2]
        fr2[is_w2, 3] = 255
        if ribbon.any():
            fr2[ribbon, 0] = np.clip(sub2[ribbon, 0].astype(np.int32) + 32, 0, 255).astype(np.uint8)
            fr2[ribbon, 1] = np.clip(sub2[ribbon, 1].astype(np.int32) + 44, 0, 255).astype(np.uint8)
            fr2[ribbon, 2] = np.clip(sub2[ribbon, 2].astype(np.int32) + 48, 0, 255).astype(np.uint8)
        if foam_bright.any():
            fr2[foam_bright, :3] = [238, 252, 255]

        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)[:h, :w]
        for k in range(5):
            u = (ph + k / 5.0) % 1.0
            mx = (mid_x + ((k - 2) * span_x * 0.18) + math.sin(u * math.pi * 2 + k) * 3.0) * 2.0
            my = (bot_y - u * 10.0) * 2.0
            _blend_px2(fr, mx, my, (242, 253, 255), 0.62 * math.sin(u * math.pi))
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    cut_mask = np.repeat(np.repeat(is_w2, 2, axis=0), 2, axis=1)[:h, :w]
    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "瀑布",
        "layer": cfg.get("target_layer", "playplane"),
        "parallax_x": float(cfg.get("parallax_x", 1.0)),
        "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }, cut_mask


def build_grass_wind_strip(src_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Exports COMPLETE self-contained swaying grass / cherry-blossom canopy / hanging vines on transparent BG."""
    poly = cfg["poly"]
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = max(0, int(min(xs)) - 2) & ~1
    y0 = max(0, int(min(ys)) - 2) & ~1
    x1 = min(src_arr.shape[1], int(max(xs)) + 4) & ~1
    y1 = min(src_arr.shape[0], int(max(ys)) + 4) & ~1
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = src_arr[y0:y1, x0:x1]
    sub2 = sub[0::2, 0::2]
    gh, gw = sub2.shape[:2]
    pm2 = (np.array(pim)[0::2, 0::2] > 127) & (sub2[:, :, 3] > 180)
    r = sub2[:, :, 0].astype(np.int32)
    g = sub2[:, :, 1].astype(np.int32)
    b = sub2[:, :, 2].astype(np.int32)

    gtype = cfg.get("grass_filter", "green")
    if gtype == "green":
        is_g = pm2 & (g >= r + 4) & (g >= b + 8) & (g > 52) & (g < 225)
    elif gtype == "autumn_reed":
        is_g = pm2 & (((g >= b + 12) & (r > 70)) | ((r > 125) & (g > 85) & (b < 90)))
    elif gtype == "night_grass":
        is_g = pm2 & (g >= r + 4) & (g > 38) & (g < 155) & ((b - g) < 16)
    elif gtype == "sakura":
        # Extracts full pink/rose/magenta/cream cherry blossom canopy while preserving warm brown bark & wooden roofs!
        is_g = pm2 & (((r > 105) & (b > 72) & ((r - g) >= 5) & ((b - g) >= -22)) | ((r > 190) & (g > 145) & (b > 130)))
    else:
        is_g = pm2

    lum = (r + g + b) / 3.0
    lpad = np.pad(lum, 1, mode="edge")
    grad = np.abs(lum - lpad[:-2, 1:-1]) + np.abs(lum - lpad[1:-1, :-2])
    is_tuft = is_g & (grad > float(cfg.get("tuft_grad", 15.0)))
    yy, xx = np.mgrid[:gh, :gw]
    gx = xx + (x0 // 2)
    gy = yy + (y0 // 2)
    wave_coord = gx * 0.78 + gy * 0.30

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        gust = np.sin((wave_coord / 42.0 - ph) * math.pi * 2.0)
        bend = is_tuft & (gust > 0.58)
        # Complete self-contained grass / blossom foliage pixels!
        fr2 = np.zeros((gh, gw, 4), dtype=np.uint8)
        fr2[is_g] = sub2[is_g]
        fr2[is_g, 3] = 255
        ys_b, xs_b = np.nonzero(bend)
        if len(xs_b):
            nx = np.clip(xs_b + 1, 0, gw - 1)
            fr2[ys_b, nx, 0] = np.clip(sub2[ys_b, xs_b, 0].astype(np.int32) + 14, 0, 255).astype(np.uint8)
            fr2[ys_b, nx, 1] = np.clip(sub2[ys_b, xs_b, 1].astype(np.int32) + 18, 0, 255).astype(np.uint8)
            fr2[ys_b, nx, 2] = np.clip(sub2[ys_b, xs_b, 2].astype(np.int32) + 8, 0, 255).astype(np.uint8)
            fr2[ys_b, nx, 3] = 255
            fr2[ys_b, xs_b, 0] = np.clip(sub2[ys_b, xs_b, 0].astype(np.int32) - 10, 0, 255).astype(np.uint8)
            fr2[ys_b, xs_b, 1] = np.clip(sub2[ys_b, xs_b, 1].astype(np.int32) - 8, 0, 255).astype(np.uint8)
            fr2[ys_b, xs_b, 2] = np.clip(sub2[ys_b, xs_b, 2].astype(np.int32) - 6, 0, 255).astype(np.uint8)
        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)[:h, :w]
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))

    cut_mask = np.repeat(np.repeat(is_g, 2, axis=0), 2, axis=1)[:h, :w]
    cat = "樱花树冠" if gtype == "sakura" else "草丛/藤蔓"
    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": cat,
        "layer": cfg.get("target_layer", "playplane"),
        "parallax_x": float(cfg.get("parallax_x", 1.0)),
        "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }, cut_mask


def build_clockwork_gears_strip(src_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Extracts interlocking circular brass gears directly from architecture & counter-rotates them cleanly!"""
    gears = cfg["gears"]
    x0 = max(0, min(int(g["cx"] - g["r"] - 4) for g in gears)) & ~1
    y0 = max(0, min(int(g["cy"] - g["r"] - 4) for g in gears)) & ~1
    x1 = min(src_arr.shape[1], max(int(g["cx"] + g["r"] + 6) for g in gears)) & ~1
    y1 = min(src_arr.shape[0], max(int(g["cy"] + g["r"] + 6) for g in gears)) & ~1
    w, h = max(2, x1 - x0), max(2, y1 - y0)

    cut_mask = np.zeros((h, w), dtype=bool)
    gear_patches = []
    for g in gears:
        lcx, lcy, r = float(g["cx"] - x0), float(g["cy"] - y0), float(g["r"])
        yy, xx = np.mgrid[:h, :w]
        cm = ((xx - lcx) ** 2 + (yy - lcy) ** 2) <= (r * r)
        cut_mask |= cm
        patch = np.zeros((h, w, 4), dtype=np.uint8)
        patch[cm] = src_arr[y0:y1, x0:x1][cm]
        patch[cm, 3] = 255
        # Work at 2x art-pixel grid for razor-sharp pixel rotation!
        p_im = Image.fromarray(patch, "RGBA")
        half = p_im.resize((w // 2, h // 2), Image.Resampling.NEAREST)
        gear_patches.append((half, lcx * 0.5, lcy * 0.5, float(g.get("deg_per_loop", 60.0)), int(g.get("direction", 1))))

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for half, hcx, hcy, deg, ddir in gear_patches:
            ang = -ddir * ph * deg
            rot = half.rotate(ang, resample=Image.Resampling.NEAREST, center=(hcx, hcy))
            fr.alpha_composite(rot.resize((w, h), Image.Resampling.NEAREST), (0, 0))
        strip.paste(fr, (fi * w, 0))

    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "机械齿轮",
        "layer": "playplane",
        "parallax_x": 1.0,
        "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }, cut_mask


def build_hanging_lanterns_strip(src_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Extracts hanging paper lanterns & animates gentle wind pendulum swing + warm breathing glow!"""
    items = cfg["lanterns"]
    x0 = max(0, min(int(it["box"][0]) - 6 for it in items)) & ~1
    y0 = max(0, min(int(it["box"][1]) - 6 for it in items)) & ~1
    x1 = min(src_arr.shape[1], max(int(it["box"][2]) + 6 for it in items)) & ~1
    y1 = min(src_arr.shape[0], max(int(it["box"][3]) + 6 for it in items)) & ~1
    w, h = max(2, x1 - x0), max(2, y1 - y0)

    cut_mask = np.zeros((h, w), dtype=bool)
    fill_patches = []
    extracted = []
    for idx, it in enumerate(items):
        bx0, by0, bx1, by1 = it["box"]
        lx0, ly0, lx1, ly1 = bx0 - x0, by0 - y0, bx1 - x0, by1 - y0
        sub = src_arr[by0:by1, bx0:bx1].copy()
        # Keep opaque lantern body pixels (warm red/orange/gold + dark outline)
        r = sub[:, :, 0].astype(np.int32)
        g = sub[:, :, 1].astype(np.int32)
        b = sub[:, :, 2].astype(np.int32)
        is_lan = (sub[:, :, 3] > 127) & ((r > 110) & ((r - b) > 18))
        # Close tiny dark outline pixels bordering the lantern
        lpad = np.pad(is_lan, 1, mode="constant", constant_values=False)
        is_lan = is_lan | ((sub[:, :, 3] > 127) & (lpad[:-2, 1:-1] | lpad[2:, 1:-1] | lpad[1:-1, :-2] | lpad[1:-1, 2:]))
        if it.get("bg_fill_rgb"):
            fill_patches.append((bx0, by0, bx1, by1, is_lan, tuple(it["bg_fill_rgb"])))
        else:
            cut_mask[ly0:ly1, lx0:lx1] |= is_lan
        patch = np.zeros_like(sub)
        patch[is_lan] = sub[is_lan]
        patch[is_lan, 3] = 255
        extracted.append((Image.fromarray(patch, "RGBA"), lx0, ly0, float(it.get("phase_off", idx * 0.27)), tuple(it.get("rgb", [255, 138, 78]))))

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        for pim, lx0, ly0, poff, col in extracted:
            # Gentle 2px pendulum wind sway!
            sway_x = int(round(math.sin((ph + poff) * math.pi * 2.0) * 1.15)) * 2
            fr.alpha_composite(pim, (lx0 + sway_x, ly0))
        arr = np.array(fr)
        for pim, lx0, ly0, poff, col in extracted:
            sway_x = int(round(math.sin((ph + poff) * math.pi * 2.0) * 1.15)) * 2
            pulse = 0.5 + 0.5 * math.sin((ph + poff) * math.pi * 2.0)
            _add_tight_lamp(arr, lx0 + sway_x + pim.width * 0.5, ly0 + pim.height * 0.5, 18.0,
                            color=col, strength=0.07 + 0.05 * pulse, bloom_alpha=72.0)
        strip.paste(Image.fromarray(arr, "RGBA"), (fi * w, 0))

    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "摇曳灯笼",
        "layer": "playplane",
        "parallax_x": 1.0,
        "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }, cut_mask, fill_patches


def build_drifting_clouds_strip(bg_arr: np.ndarray, cfg: dict, n_frames: int = 24):
    """Extracts sunlit high clouds from bg_parallax & drifts them gently horizontally (seamless transparent GIF!)."""
    x0, y0, x1, y1 = cfg["box"]
    w, h = (x1 - x0) & ~1, (y1 - y0) & ~1
    sub = bg_arr[y0:y0 + h, x0:x0 + w]
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    # Warm sunlit cloud puffs (high red/amber relative to cool blue twilight sky)
    is_cl = (r > 145) & ((r - b) > 12) & (g > 110)
    cl_rgba = np.zeros((h, w, 4), dtype=np.uint8)
    cl_rgba[is_cl] = sub[is_cl]
    cl_rgba[is_cl, 3] = 255
    # Snap cloud mask to 2x2 art pixels
    cl2 = cl_rgba[0::2, 0::2]
    gh, gw = cl2.shape[:2]

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    amp_art = int(cfg.get("drift_art_px", 5))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        dx_art = int(round(math.sin(ph * math.pi * 2.0) * amp_art))
        fr2 = np.zeros_like(cl2)
        if dx_art >= 0:
            fr2[:, dx_art:] = cl2[:, :gw - dx_art]
        else:
            fr2[:, :gw + dx_art] = cl2[:, -dx_art:]
        fr = np.repeat(np.repeat(fr2, 2, axis=0), 2, axis=1)[:h, :w]
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    cloud_mask = np.repeat(np.repeat(cl2[:, :, 3] > 20, 2, axis=0), 2, axis=1)[:h, :w]
    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "飘动云层",
        "layer": "bg",
        "parallax_x": float(cfg.get("parallax_x", 0.28)),
        "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }, cloud_mask


def animate_organic_tree_prop(prop_im: Image.Image, n_frames: int = 24,
                              canopy_ratio: float = 0.62, amp_art_px: float = 1.15):
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    if h % 2 == 1:
        base = np.pad(base, ((0, 1), (0, 0), (0, 0)), mode="constant", constant_values=0); h += 1
    if w % 2 == 1:
        base = np.pad(base, ((0, 0), (0, 1), (0, 0)), mode="constant", constant_values=0); w += 1
    base2 = base[0::2, 0::2]
    gh, gw = base2.shape[:2]
    pad2 = 2
    ngw = gw + pad2 * 2
    nw, nh = ngw * 2, gh * 2
    strip = Image.new("RGBA", (nw * n_frames, nh), (0, 0, 0, 0))
    split_gy = int(round(gh * canopy_ratio))
    cx2 = gw * 0.5

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr2 = np.zeros((gh, ngw, 4), dtype=np.uint8)
        fr2[split_gy:, pad2:pad2 + gw, :] = base2[split_gy:, :, :]
        for gy in range(split_gy):
            h_factor = ((split_gy - gy) / float(max(1, split_gy))) ** 0.80
            for gx in range(gw):
                px_val = base2[gy, gx]
                if px_val[3] < 20:
                    continue
                wave = math.sin(ph * math.pi * 2.0 - gx * 0.09 - gy * 0.07)
                dist_edge = min(1.0, abs(gx - cx2) / max(4.0, gw * 0.35))
                raw_sh = max(0.0, wave) * amp_art_px * h_factor * (0.55 + 0.45 * dist_edge)
                sh = 1 if raw_sh > 0.56 else 0
                dst_x = pad2 + gx + sh
                if 0 <= dst_x < ngw:
                    fr2[gy, dst_x] = px_val
        alpha_orig = np.zeros((gh, ngw), dtype=bool)
        alpha_orig[:, pad2:pad2 + gw] = base2[:, :, 3] > 20
        alpha_new = fr2[:, :, 3] > 20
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


def animate_rotating_wheel_prop(prop_im: Image.Image, n_frames: int = 24,
                                cx: float | None = None, cy: float | None = None,
                                deg_per_loop: float = 45.0, direction: int = 1,
                                splash_box=None):
    base = prop_im.convert("RGBA")
    w, h = base.size
    pad = 8
    nw, nh = (w + pad * 2) & ~1, (h + pad * 2) & ~1
    rcx = (w * 0.5 if cx is None else cx) + pad
    rcy = (h * 0.5 if cy is None else cy) + pad
    padded = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
    padded.paste(base, (pad, pad))
    half = padded.resize((nw // 2, nh // 2), Image.Resampling.NEAREST)
    hcx, hcy = rcx * 0.5, rcy * 0.5
    strip = Image.new("RGBA", (nw * n_frames, nh), (0, 0, 0, 0))
    rng = np.random.default_rng(42)
    drops = [(float(rng.uniform(-0.4, 0.4)), float(rng.uniform(0, 1)), float(rng.uniform(0.6, 1.3))) for _ in range(14)]

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        ang = -direction * ph * deg_per_loop
        rot_half = half.rotate(ang, resample=Image.Resampling.NEAREST, center=(hcx, hcy))
        fr_im = rot_half.resize((nw, nh), Image.Resampling.NEAREST)
        arr = np.array(fr_im)
        if splash_box:
            sx0, sy0, sx1, sy1 = splash_box
            smx = 0.5 * (sx0 + sx1) + pad
            smy = 0.5 * (sy0 + sy1) + pad
            sw = max(8.0, (sx1 - sx0) * 0.5)
            sh = max(8.0, (sy1 - sy0) * 0.5)
            for ox_r, poff, spd in drops:
                u = (ph * spd + poff) % 1.0
                px = smx + ox_r * sw * 2.0 + direction * u * 18.0
                py = smy - math.sin(u * math.pi) * sh * 0.9 + u * sh * 0.8
                _blend_px2(arr, px, py, (230, 252, 255), 0.78 * math.sin(u * math.pi))
        strip.paste(Image.fromarray(arr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": n_frames, "fps": FPS, "dx": -pad, "dy": -pad}


def animate_bobbing_prop(prop_im: Image.Image, n_frames: int = 24,
                         amp_px: float = 4.0, glow_pts=None, propellers=None, flags=None):
    """Harmonic floating + SPINNING PROPELLERS + FLUTTERING RED FLAGS + GLOWING PORTHOLES!"""
    base_arr = np.array(prop_im.convert("RGBA"))
    h, w = base_arr.shape[:2]
    pad_y = int(math.ceil(amp_px)) + 6
    nw, nh = w, h + pad_y * 2
    strip = Image.new("RGBA", (nw * n_frames, nh), (0, 0, 0, 0))

    # Pre-extract flag patches & propeller patches
    flag_data = []
    for fl in (flags or []):
        fx0, fy0, fx1, fy1 = fl["box"]
        anchor_side = fl.get("anchor", "right")
        sub = base_arr[fy0:fy1, fx0:fx1].copy()
        flag_data.append((fx0, fy0, fx1, fy1, anchor_side, sub, float(fl.get("phase_off", 0.0))))

    prop_data = []
    for prp in (propellers or []):
        px0, py0, px1, py1 = prp["box"]
        sub = base_arr[py0:py1, px0:px1].copy()
        bg_mode = prp.get("bg_mode", "transparent")
        hull_bg = None
        blade_sub = sub
        if bg_mode == "hull_copy_left":
            # Keep solid wooden hull behind mounted side propeller by tiling clean wood strip to its left!
            src_col = max(0, px0 - 6)
            hull_strip = base_arr[py0:py1, src_col:src_col + 4]
            hull_bg = np.tile(hull_strip, (1, (px1 - px0) // 4 + 2, 1))[:, :px1 - px0]
            # Extract bright metallic/cream brass blades + dark rim inside propeller box
            lum = sub[:, :, 0].astype(np.int32) + sub[:, :, 1].astype(np.int32) + sub[:, :, 2].astype(np.int32)
            hull_lum = hull_bg[:, :, 0].astype(np.int32) + hull_bg[:, :, 1].astype(np.int32) + hull_bg[:, :, 2].astype(np.int32)
            is_blade = (sub[:, :, 3] > 20) & ((lum > hull_lum + 45) | (sub[:, :, 0] > 145))
            bpad = np.pad(is_blade, 1, mode="constant", constant_values=False)
            is_blade = is_blade | ((sub[:, :, 3] > 20) & (bpad[:-2, 1:-1] | bpad[2:, 1:-1] | bpad[1:-1, :-2] | bpad[1:-1, 2:]))
            blade_sub = np.zeros_like(sub)
            blade_sub[is_blade] = sub[is_blade]
        prop_data.append((px0, py0, px1, py1, float(prp.get("cy", 0.5 * (py0 + py1)) - py0), blade_sub, float(prp.get("cycles", 4.0)), bg_mode, hull_bg))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        dy = int(round(math.sin(ph * math.pi * 2.0) * amp_px / 2.0)) * 2
        cur = base_arr.copy()

        # 1. Fluttering flags: traveling sine wave rippling outward from flagpole anchor!
        for fx0, fy0, fx1, fy1, anchor_side, sub, poff in flag_data:
            fh, fw = sub.shape[:2]
            cur[fy0:fy1, fx0:fx1, :] = 0
            # Pad slightly vertically inside cur
            for lx in range(fw):
                u = (fw - 1 - lx) / float(max(1, fw - 1)) if anchor_side == "right" else lx / float(max(1, fw - 1))
                # Ripple amplitude grows cleanly from 0 at mast to +-2px at free tail!
                rip = int(round(math.sin((ph * 2.0 + poff - u * 1.1) * math.pi * 2.0) * 1.6 * (u ** 0.85))) * 2
                for ly in range(fh):
                    if sub[ly, lx, 3] > 20:
                        ny = fy0 + ly + rip
                        if 0 <= ny < h:
                            cur[ny, fx0 + lx] = sub[ly, lx]

        # 2. Spinning brass propellers: vertical foreshortening + bright metallic gleam cycle!
        for px0, py0, px1, py1, lcy, sub, cycles, bg_mode, hull_bg in prop_data:
            ph_h, pw = sub.shape[:2]
            if bg_mode == "hull_copy_left" and hull_bg is not None:
                cur[py0:py1, px0:px1] = hull_bg
            else:
                cur[py0:py1, px0:px1, :] = 0
            # Cosine scale simulates blade spinning edge-on -> full-vertical -> inverted!
            spin = math.cos((ph * cycles) * math.pi * 2.0)
            scale_y = 0.22 + 0.78 * abs(spin)
            gleam = int(round(32 * (1.0 - abs(spin))))
            for ly in range(ph_h):
                src_y = int(round(lcy + (ly - lcy) / max(0.22, scale_y)))
                if 0 <= src_y < ph_h:
                    row_px = sub[src_y].copy()
                    op = row_px[:, 3] > 20
                    if op.any():
                        if gleam > 0:
                            row_px[op, 0] = np.clip(row_px[op, 0].astype(np.int32) + gleam, 0, 255).astype(np.uint8)
                            row_px[op, 1] = np.clip(row_px[op, 1].astype(np.int32) + int(gleam * 0.9), 0, 255).astype(np.uint8)
                            row_px[op, 2] = np.clip(row_px[op, 2].astype(np.int32) + int(gleam * 0.5), 0, 255).astype(np.uint8)
                        cur[py0 + ly, px0:px1] = np.where(op[:, None], row_px, cur[py0 + ly, px0:px1])

        fr = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
        fr.paste(Image.fromarray(cur, "RGBA"), (0, pad_y + dy))
        if glow_pts:
            arr = np.array(fr)
            pulse = 0.5 + 0.5 * math.sin(ph * math.pi * 2.0)
            for gp in glow_pts:
                _add_tight_lamp(
                    arr, gp["x"], gp["y"] + pad_y + dy, float(gp.get("radius", 18)),
                    color=tuple(gp.get("rgb", [255, 214, 128])),
                    strength=float(gp.get("base", 0.07)) + float(gp.get("amp", 0.05)) * pulse,
                )
            fr = Image.fromarray(arr, "RGBA")
        strip.paste(fr, (fi * nw, 0))
    return strip, {"w": nw, "h": nh, "frames": n_frames, "fps": FPS, "dx": 0, "dy": -pad_y}


def build_beacon_strip(cfg: dict, n_frames: int = 24):
    x0, y0, x1, y1 = cfg["box"]
    w, h = x1 - x0, y1 - y0
    ox, oy = float(cfg["origin"][0] - x0), float(cfg["origin"][1] - y0)
    col = tuple(cfg.get("rgb", [255, 224, 136]))
    max_a = float(cfg.get("max_alpha", 0.30))
    ang_base = float(cfg.get("angle_deg", -172.0))
    ang_swing = float(cfg.get("swing_deg", 12.0))
    beam_len = float(cfg.get("length", 310.0))
    half_spread = math.radians(float(cfg.get("spread_deg", 11.5)))

    yy, xx = np.mgrid[:h, :w]
    dx, dy = xx - ox, yy - oy
    dist = np.hypot(dx, dy)
    ang_map = np.arctan2(dy, dx)

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        cur_ang = math.radians(ang_base + math.sin(ph * math.pi * 2.0) * ang_swing)
        diff = np.abs(np.arctan2(np.sin(ang_map - cur_ang), np.cos(ang_map - cur_ang)))
        rad_f = np.clip(1.0 - dist / beam_len, 0.0, 1.0) ** 1.3
        ang_f = np.clip(1.0 - diff / half_spread, 0.0, 1.0) ** 1.6
        pulse = 0.80 + 0.20 * math.sin(ph * math.pi * 2.0)
        alpha = np.clip(rad_f * ang_f * max_a * pulse * 255.0, 0, 255).astype(np.uint8)
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        arr[:, :, 0] = col[0]; arr[:, :, 1] = col[1]; arr[:, :, 2] = col[2]; arr[:, :, 3] = alpha
        arr2 = np.repeat(np.repeat(arr[0::2, 0::2], 2, axis=0), 2, axis=1)[:h, :w]
        strip.paste(Image.fromarray(arr2, "RGBA"), (fi * w, 0))
    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "灯塔光束",
        "layer": "fg", "parallax_x": 1.0, "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }


def build_fg_strip(cfg: dict, n_frames: int = 24):
    x0, y0, x1, y1 = cfg["box"]
    w, h = x1 - x0, y1 - y0
    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    rng = np.random.default_rng(abs(hash(cfg["id"])) % (2**31))

    particles = []
    for pz in cfg.get("particle_zones", []):
        px0, py0, px1, py1 = pz["box"]
        cnt = int(pz.get("count", 6))
        kind = pz.get("kind", "firefly")
        col = tuple(pz.get("rgb", [235, 255, 175]))
        for _ in range(cnt):
            particles.append((float(rng.uniform(px0 - x0, px1 - x0)), float(rng.uniform(py0 - y0, py1 - y0)), float(rng.uniform(0, 1)), kind, col))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        for lg in cfg.get("lamps", []):
            pulse = 0.5 + 0.5 * math.sin((ph + float(lg.get("phase_off", 0.0))) * math.pi * 2.0)
            col = tuple(lg.get("rgb", [255, 214, 128]))
            lx, ly = lg["sx"] - x0, lg["sy"] - y0
            _add_tight_lamp(arr, lx, ly, float(lg.get("radius", 22)),
                            color=col,
                            strength=float(lg.get("base", 0.06)) + float(lg.get("amp", 0.05)) * pulse)
            # Crisp breathing pixel filament core + warm twinkle cross on high pulse so standalone lamp GIFs animate across all 24 frames!
            core_rgb = (
                int(224 + 31 * pulse),
                int(176 + 72 * pulse),
                int(96 + 116 * pulse),
            )
            _blend_px2(arr, lx, ly, core_rgb, 0.42 + 0.36 * pulse)
            if pulse > 0.52:
                arm_a = 0.28 + 0.24 * (pulse - 0.52) / 0.48
                for ox, oy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                    _blend_px2(arr, lx + ox, ly + oy, col, arm_a)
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
            elif kind == "rain":
                px = px0 - u * 18.0
                py = py0 + u * 64.0
                a = 0.62 * math.sin(u * math.pi)
                _blend_px2(arr, px + 2, py - 6, col, a * 0.55)
            elif kind == "firefly":
                px = px0 + math.sin(u * math.pi * 2.0 + poff * 6.0) * 10.0
                py = py0 + math.cos(u * math.pi * 2.0 + poff * 4.0) * 6.0
                a = 0.82 * (math.sin(u * math.pi) ** 1.6)
            else:
                px = px0 + u * 16.0; py = py0 + u * 10.0; a = 0.48 * math.sin(u * math.pi)
            _blend_px2(arr, px, py, col, a)
        strip.paste(Image.fromarray(arr, "RGBA"), (fi * w, 0))
    return strip, {
        "id": cfg["id"],
        "label": cfg.get("label", cfg["id"]),
        "category": "光晕/火焰/粒子",
        "layer": "fg", "parallax_x": 1.0, "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS,
    }


def run_sidescroller_anim(scene_dir: Path, n_frames: int = 24):
    spec = json.loads((scene_dir / "ss_spec.json").read_text(encoding="utf-8"))
    acfg = spec.get("ss_anim", {})
    out = scene_dir / "out"
    anim_dir = out / "anim"
    gifs_dir = out / "gifs"
    static_dir = out / "static"
    static_layers_dir = static_dir / "layers"
    for d in (anim_dir, gifs_dir, static_dir, static_layers_dir):
        d.mkdir(parents=True, exist_ok=True)

    rt_path = out / "scene_runtime.json"
    rt = json.loads(rt_path.read_text(encoding="utf-8"))

    bg_im = Image.open(out / "bg_parallax.png").convert("RGBA")
    pp_im = Image.open(out / "playplane_clean.png").convert("RGBA")
    bg_arr = np.array(bg_im)
    pp_arr = np.array(pp_im)
    W, H = pp_im.size

    # Track exact union of all moving pixels extracted out of playplane_clean & bg_parallax so static PNGs have ZERO moving elements!
    pp_cut_union = np.zeros((H, W), dtype=bool)
    pp_gear_recess = np.zeros((H, W), dtype=bool)
    pp_lantern_fills = []
    bg_static_arr = bg_arr.copy()
    gif_catalog = []
    static_catalog = []

    def _register_gif(item_id, label, category, strip_im, w, h, rel_strip, extra=None, alpha_thresh: int = 96):
        gif_rel = f"gifs/{item_id}.gif"
        save_transparent_gif(strip_to_frames(strip_im, w, h, n_frames), out / gif_rel, alpha_thresh=alpha_thresh)
        entry = {
            "id": item_id,
            "label": label,
            "category": category,
            "gif": gif_rel,
            "strip": rel_strip,
            "w": w,
            "h": h,
            "frames": n_frames,
            "fps": FPS,
        }
        if extra:
            entry.update(extra)
        gif_catalog.append(entry)
        return gif_rel

    # 1. Animated Props -> EVERY moving prop exports its own standalone transparent looping GIF!
    tree_cfg = {t["name"]: t for t in acfg.get("tree_sway_props", [])}
    wheel_cfg = {w["name"]: w for w in acfg.get("rotating_wheels", [])}
    bob_cfg = {b["name"]: b for b in acfg.get("bobbing_props", [])}
    animated_props = {}

    for pr in rt["props"]:
        im = Image.open(out / pr["file"]).convert("RGBA")
        if pr["name"] in tree_cfg:
            tc = tree_cfg[pr["name"]]
            st, meta = animate_organic_tree_prop(im, n_frames=n_frames, canopy_ratio=float(tc.get("canopy_ratio", 0.62)), amp_art_px=float(tc.get("amp_art_px", 1.15)))
            rel = f"anim/{pr['name']}_{n_frames}f.png"; st.save(out / rel)
            gif_rel = _register_gif(pr["name"], pr["label"], "树木", st, meta["w"], meta["h"], rel, {"draggable": pr["draggable"]})
            pr["anim_sheet"] = {"file": rel, "gif": gif_rel, **meta}
            pr["asset_type"] = "animated_gif"
            animated_props[pr["name"]] = (st, meta, pr)
            print(f"  [GIF:TREE ] {pr['name']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")
        elif pr["name"] in wheel_cfg:
            wc = wheel_cfg[pr["name"]]
            st, meta = animate_rotating_wheel_prop(im, n_frames=n_frames, cx=wc.get("cx"), cy=wc.get("cy"), deg_per_loop=float(wc.get("deg_per_loop", 45.0)), direction=int(wc.get("direction", 1)), splash_box=wc.get("splash_box"))
            rel = f"anim/{pr['name']}_{n_frames}f.png"; st.save(out / rel)
            gif_rel = _register_gif(pr["name"], pr["label"], "水车/风车", st, meta["w"], meta["h"], rel, {"draggable": pr["draggable"]})
            pr["anim_sheet"] = {"file": rel, "gif": gif_rel, **meta}
            pr["asset_type"] = "animated_gif"
            animated_props[pr["name"]] = (st, meta, pr)
            print(f"  [GIF:WHEEL] {pr['name']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")
        elif pr["name"] in bob_cfg:
            bc = bob_cfg[pr["name"]]
            st, meta = animate_bobbing_prop(im, n_frames=n_frames, amp_px=float(bc.get("amp_px", 4.0)), glow_pts=bc.get("glow_pts"), propellers=bc.get("propellers"), flags=bc.get("flags"))
            rel = f"anim/{pr['name']}_{n_frames}f.png"; st.save(out / rel)
            gif_rel = _register_gif(pr["name"], pr["label"], "飞船/浮空体", st, meta["w"], meta["h"], rel, {"draggable": pr["draggable"]})
            pr["anim_sheet"] = {"file": rel, "gif": gif_rel, **meta}
            pr["asset_type"] = "animated_gif"
            animated_props[pr["name"]] = (st, meta, pr)
            print(f"  [GIF:SHIP ] {pr['name']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")
        else:
            # Strictly static inanimate prop (stone rail, wooden crates, crane frame, barrels, signposts)
            st_rel = f"static/layers/{pr['name']}.png"
            shutil.copy2(out / pr["file"], out / st_rel)
            pr["static_file"] = st_rel
            pr["asset_type"] = "static_png"
            static_catalog.append({"id": pr["name"], "label": pr["label"], "category": "纯静态道具/结构", "file": st_rel, "w": pr["w"], "h": pr["h"]})

    # 2. Scene Environmental & Mechanical Animations -> ALL exported as standalone transparent GIFs + punched out of static playplane!
    scene_anims = []
    anim_loaded = []

    for dc in acfg.get("drifting_clouds", []):
        st, meta, cl_mask = build_drifting_clouds_strip(bg_arr, dc, n_frames=n_frames)
        # Cleanly inpaint sky gradient behind extracted clouds in bg_static_arr (ZERO ghost cloud, ZERO bar!)
        x0, y0, w, h = meta["x"], meta["y"], meta["w"], meta["h"]
        cpad = np.pad(cl_mask, 2, mode="constant", constant_values=False)
        cl_dil = cl_mask | cpad[:-4, 2:-2] | cpad[4:, 2:-2] | cpad[2:-2, :-4] | cpad[2:-2, 4:]
        for ly in range(h):
            row_m = cl_dil[ly]
            if not row_m.any():
                continue
            gy = y0 + ly
            # Sample clean non-cloud sky pixels on the exact same scanline across the full sky width
            row_full = bg_arr[gy, :, :3]
            rr = row_full[:, 0].astype(np.int32)
            gg = row_full[:, 1].astype(np.int32)
            bb = row_full[:, 2].astype(np.int32)
            is_sky = ~((rr > 145) & ((rr - bb) > 12) & (gg > 110))
            if is_sky.any():
                sky_rgb = np.median(row_full[is_sky], axis=0).astype(np.uint8)
            else:
                sky_rgb = np.median(row_full, axis=0).astype(np.uint8)
            bg_static_arr[gy, x0:x0 + w][row_m, :3] = sky_rgb
            bg_static_arr[gy, x0:x0 + w][row_m, 3] = 255
        rel = f"anim/{dc['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(dc["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:CLOUD] {dc['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for rc in acfg.get("flow_rivers", []):
        src = bg_arr if rc.get("target_layer") == "bg" else pp_arr
        st, meta, cmask = build_flowing_river_strip(src, rc, n_frames=n_frames)
        if meta["layer"] == "playplane":
            pp_cut_union[meta["y"]:meta["y"] + meta["h"], meta["x"]:meta["x"] + meta["w"]] |= cmask
        rel = f"anim/{rc['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(rc["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:WATER] {rc['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for wf in acfg.get("waterfalls", []):
        src = bg_arr if wf.get("target_layer") == "bg" else pp_arr
        st, meta, cmask = build_waterfall_strip(src, wf, n_frames=n_frames)
        if meta["layer"] == "playplane":
            pp_cut_union[meta["y"]:meta["y"] + meta["h"], meta["x"]:meta["x"] + meta["w"]] |= cmask
        elif meta["layer"] == "bg":
            # Replace distant bg waterfall pixels in bg_static_arr with adjacent cliff/haze color so bg_static has ZERO static water!
            x0, y0, w, h = meta["x"], meta["y"], meta["w"], meta["h"]
            for ly in range(h):
                rm = cmask[ly]
                if not rm.any():
                    continue
                gy = y0 + ly
                xs_idx = np.nonzero(rm)[0]
                lx = max(0, x0 + int(xs_idx[0]) - 4)
                rx = min(W - 1, x0 + int(xs_idx[-1]) + 4)
                c_fill = ((bg_arr[gy, lx, :3].astype(np.int32) + bg_arr[gy, rx, :3].astype(np.int32)) // 2).astype(np.uint8)
                bg_static_arr[gy, x0:x0 + w][rm, :3] = c_fill
        rel = f"anim/{wf['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(wf["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:FALLS] {wf['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for gz in acfg.get("grass_zones", []):
        src = bg_arr if gz.get("target_layer") == "bg" else pp_arr
        st, meta, cmask = build_grass_wind_strip(src, gz, n_frames=n_frames)
        if meta["layer"] == "playplane":
            pp_cut_union[meta["y"]:meta["y"] + meta["h"], meta["x"]:meta["x"] + meta["w"]] |= cmask
        rel = f"anim/{gz['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(gz["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:GRASS] {gz['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for cg in acfg.get("clockwork_gears", []):
        st, meta, cmask = build_clockwork_gears_strip(pp_arr, cg, n_frames=n_frames)
        # Paint stone gear housing recess on playplane_static (ZERO static gear left + ZERO sky gap behind teeth!)
        pp_gear_recess[meta["y"]:meta["y"] + meta["h"], meta["x"]:meta["x"] + meta["w"]] |= cmask
        rel = f"anim/{cg['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(cg["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:GEARS] {cg['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for hl in acfg.get("hanging_lanterns", []):
        st, meta, cmask, fills = build_hanging_lanterns_strip(pp_arr, hl, n_frames=n_frames)
        pp_cut_union[meta["y"]:meta["y"] + meta["h"], meta["x"]:meta["x"] + meta["w"]] |= cmask
        pp_lantern_fills.extend(fills)
        rel = f"anim/{hl['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(hl["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel, alpha_thresh=42)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:LANTR] {hl['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for fc in acfg.get("fg_regions", []):
        st, meta = build_fg_strip(fc, n_frames=n_frames)
        rel = f"anim/{fc['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(fc["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel, alpha_thresh=10)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:FG   ] {fc['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    for bc in acfg.get("beacon_beams", []):
        st, meta = build_beacon_strip(bc, n_frames=n_frames)
        rel = f"anim/{bc['id']}_{n_frames}f.png"; st.save(out / rel)
        gif_rel = _register_gif(bc["id"], meta["label"], meta["category"], st, meta["w"], meta["h"], rel, alpha_thresh=26)
        meta["file"] = rel; meta["gif"] = gif_rel
        scene_anims.append(meta); anim_loaded.append((meta, st))
        print(f"  [GIF:BEACN] {bc['id']:26s} -> {gif_rel} ({meta['w']}x{meta['h']})")

    # 3. Build PURE STATIC playplane_static.png & bg_static.png (ZERO moving water/falls/sakura/grass/gears/lanterns/clouds!)
    pp_static_arr = pp_arr.copy()
    pp_static_arr[pp_cut_union, 3] = 0
    # Purge any stray chroma-key magenta edge remnants in non-crystal zones (e.g. near cut props)
    rr_s = pp_static_arr[:, :, 0].astype(np.int32)
    gg_s = pp_static_arr[:, :, 1].astype(np.int32)
    bb_s = pp_static_arr[:, :, 2].astype(np.int32)
    stray_mag = (pp_static_arr[:, :, 3] > 20) & (rr_s > 115) & (bb_s > 95) & ((rr_s - gg_s) > 32) & ((bb_s - gg_s) > 22)
    if W > 1400:
        # Preserve purple crystals in underground grotto (x < 620, y > 580) & sakura canopy area (x < 820, y < 340)
        stray_mag[580:, :620] = False
        stray_mag[:340, :820] = False
    pp_static_arr[stray_mag, 3] = 0
    if pp_gear_recess.any():
        pp_static_arr[pp_gear_recess] = [74, 72, 66, 255]
    for bx0, by0, bx1, by1, lmask, fill_rgb in pp_lantern_fills:
        sub_st = pp_static_arr[by0:by1, bx0:bx1]
        sub_st[lmask, 0] = fill_rgb[0]
        sub_st[lmask, 1] = fill_rgb[1]
        sub_st[lmask, 2] = fill_rgb[2]
        sub_st[lmask, 3] = 255
    pp_static_im = Image.fromarray(pp_static_arr, "RGBA")
    pp_static_im.save(static_dir / "playplane_static.png")
    bg_static_im = Image.fromarray(bg_static_arr, "RGBA")
    bg_static_im.convert("RGB").save(static_dir / "bg_static.png")

    static_catalog.insert(0, {"id": "playplane_static", "label": "纯静态主建筑/悬崖/石桥/木台（已剔除全部水/树/草/齿轮/灯笼）", "category": "纯静态地形建筑", "file": "static/playplane_static.png", "w": W, "h": H})
    static_catalog.insert(0, {"id": "bg_static", "label": "纯静态远山与暮色天际底图", "category": "纯静态远景", "file": "static/bg_static.png", "w": W, "h": H})

    # Point runtime playplane directly to static/playplane_static.png so engine renders strictly Static + Animated GIF layers!
    rt["schema"] = "nb3_sidescroller_v2_gif_modular"
    rt["playplane_file"] = "static/playplane_static.png"
    rt["parallax"]["bg_file"] = "static/bg_static.png"
    rt["animated"] = True
    rt["animations"] = scene_anims
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["parallax_gif"] = "anim/scene_parallax_scroll.gif"
    rt["assets_manifest"] = {
        "strict_static_vs_gif": True,
        "animated_gif_count": len(gif_catalog),
        "static_image_count": len(static_catalog),
        "animated_gifs": gif_catalog,
        "static_images": static_catalog,
    }
    rt_path.write_text(json.dumps(rt, indent=2, ensure_ascii=False), encoding="utf-8")

    # 4. Composite & export full preview GIF + super-wide parallax scroll GIF strictly from Static + Animated layers!
    loaded_props = [(pr, Image.open(out / pr["file"]).convert("RGBA")) for pr in rt["props"]]
    full_frames = []
    diffs = []
    prev_arr = None
    for fi in range(n_frames):
        fr = bg_static_im.copy()
        for m, st in anim_loaded:
            if m["layer"] == "bg":
                fr.alpha_composite(st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"])), (m["x"], m["y"]))
        fr.alpha_composite(pp_static_im, (0, 0))
        for m, st in anim_loaded:
            if m["layer"] == "playplane":
                fr.alpha_composite(st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"])), (m["x"], m["y"]))
        for layer_name in ("behind", "front", "fg_parallax"):
            for pr, pim in loaded_props:
                if pr["layer"] != layer_name:
                    continue
                if pr["name"] in animated_props:
                    st, meta, _ = animated_props[pr["name"]]
                    fr.alpha_composite(st.crop((fi * meta["w"], 0, (fi + 1) * meta["w"], meta["h"])), (pr["x"] + meta["dx"], pr["y"] + meta["dy"]))
                else:
                    fr.alpha_composite(pim, (pr["x"], pr["y"]))
        for m, st in anim_loaded:
            if m["layer"] == "fg":
                fr.alpha_composite(st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"])), (m["x"], m["y"]))
        rgb = fr.convert("RGB")
        arr = np.array(rgb)
        if prev_arr is not None:
            diffs.append(float(np.abs(arr.astype(np.float32) - prev_arr.astype(np.float32)).mean()))
        prev_arr = arr
        prev_h = 378
        prev_w = max(672, int(round(W * (prev_h / float(H)))))
        full_frames.append(rgb.resize((prev_w, prev_h), Image.Resampling.NEAREST))

    pref = full_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    fq = [f.quantize(palette=pref, dither=Image.Dither.NONE) for f in full_frames]
    fq[0].save(anim_dir / "scene_preview.gif", save_all=True, append_images=fq[1:], duration=FRAME_MS, loop=0, optimize=True)

    # Parallax Scroll Showcase GIF
    vw, vh = (1024, 576) if W >= 1800 else (928, 522)
    cam_max_x = max(1, W - vw)
    cam_y = min(H - vh, max(0, int((H - vh) * 0.56)))
    bg_px = float(rt["parallax"]["bg_parallax_x"])
    scroll_frames = []
    n_scroll = 72 if W >= 1800 else 48
    for si in range(n_scroll):
        fi = si % n_frames
        t = 0.5 - 0.5 * math.cos(si / float(n_scroll) * math.pi * 2.0)
        cam_x = int(round(t * cam_max_x))
        bg_cx = int(round((cam_x - cam_max_x * 0.5) * bg_px + (W - vw) * 0.5))
        bg_cx = max(0, min(W - vw, bg_cx))

        bg_fr = bg_static_im.copy()
        for m, st in anim_loaded:
            if m["layer"] == "bg":
                bg_fr.alpha_composite(st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"])), (m["x"], m["y"]))
        view = bg_fr.crop((bg_cx, cam_y, bg_cx + vw, cam_y + vh))

        pp_fr = pp_static_im.copy()
        for m, st in anim_loaded:
            if m["layer"] == "playplane":
                pp_fr.alpha_composite(st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"])), (m["x"], m["y"]))
        for layer_name in ("behind", "front"):
            for pr, pim in loaded_props:
                if pr["layer"] != layer_name:
                    continue
                if pr["name"] in animated_props:
                    st, meta, _ = animated_props[pr["name"]]
                    pp_fr.alpha_composite(st.crop((fi * meta["w"], 0, (fi + 1) * meta["w"], meta["h"])), (pr["x"] + meta["dx"], pr["y"] + meta["dy"]))
                else:
                    pp_fr.alpha_composite(pim, (pr["x"], pr["y"]))
        for m, st in anim_loaded:
            if m["layer"] == "fg":
                pp_fr.alpha_composite(st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"])), (m["x"], m["y"]))
        view.alpha_composite(pp_fr.crop((cam_x, cam_y, cam_x + vw, cam_y + vh)), (0, 0))

        for pr, pim in loaded_props:
            if pr["layer"] != "fg_parallax":
                continue
            fpx = float(pr.get("parallax_x", 1.14))
            draw_x = int(round(pr["x"] - (cam_x - cam_max_x * 0.5) * fpx - cam_max_x * 0.5))
            draw_y = pr["y"] - cam_y
            tile = pim
            if pr["name"] in animated_props:
                st, meta, _ = animated_props[pr["name"]]
                tile = st.crop((fi * meta["w"], 0, (fi + 1) * meta["w"], meta["h"]))
                draw_x += meta["dx"]; draw_y += meta["dy"]
            if draw_x + tile.width > 0 and draw_x < vw and draw_y + tile.height > 0 and draw_y < vh:
                tmp = Image.new("RGBA", (vw, vh), (0, 0, 0, 0))
                sx0 = max(0, -draw_x); sy0 = max(0, -draw_y)
                sx1 = min(tile.width, vw - draw_x); sy1 = min(tile.height, vh - draw_y)
                if sx1 > sx0 and sy1 > sy0:
                    tmp.paste(tile.crop((sx0, sy0, sx1, sy1)), (max(0, draw_x), max(0, draw_y)))
                    view.alpha_composite(tmp, (0, 0))
        scroll_frames.append(view.convert("RGB").resize((640, 360), Image.Resampling.NEAREST))

    sref = scroll_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    sq = [f.quantize(palette=sref, dither=Image.Dither.NONE) for f in scroll_frames]
    sq[0].save(anim_dir / "scene_parallax_scroll.gif", save_all=True, append_images=sq[1:], duration=95, loop=0, optimize=True)

    print(
        f"V2.1 Strict Static-vs-GIF COMPLETE: {spec['id']} | "
        f"standalone_GIFs={len(gif_catalog)} | pure_static_PNGs={len(static_catalog)} | "
        f"punched_moving_px={int(pp_cut_union.sum())} | meanFrameDiff={float(np.mean(diffs)):.3f}"
    )


if __name__ == "__main__":
    run_sidescroller_anim(Path(sys.argv[1]))
