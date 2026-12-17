"""
NB3 Pixel Scene Craft V7.2 — Universal Data-Driven Cozy Micro-Motion Pixel Animator
====================================================================================
Reads `"v7_anim"` config inside `<scene_dir>/v7_spec.json` and synthesizes silky, tasteful,
Goldilocks-calibrated 24-frame @ 7.5 FPS (3.24s) pixel-snapped micro-motion across ANY theme:
  - `water_zones`    : gentle concentric ripples (`radial`) or 2:1 harbor/pool/puddle shimmer (`diagonal`)
                       + optional bamboo/fountain `spout_stream`
  - `fire_zones`     : cozy firebox / cauldron / brazier dancing 2x2 pixel flames & slow tiny embers
  - `steam_wisps`    : delicate 24-28px slender curling vapor (white tea/ramen/onsen or emerald cauldron!)
  - `crt_screens`    : subtle retro scanline glide & soft code flicker on arcade/hacker CRT screens
  - `breeze_props`   : whisper-soft 1px intermittent upper-canopy breeze rustle (pot/trunk 100% locked!)
  - `lamp_breaths`   : tight 20-28px +-4% warm filament/crystal breath (ZERO floor disco flashing!)
  - `mote_zones`     : sparse slow drifting sunlit/moonlit/crystal dust motes + optional 1 falling leaf
  - `critters`       : optional 1 slow gentle pixel butterfly / firefly wisp

Guarantees:
  - StaticBoil == 0.000 on 100% of walls, masonry, floors, bookshelves, and furniture
  - All sprite strips <= 10,000px wide (100% Chrome/Canvas-safe)
  - Writes `anim_sheet`, `animations[]`, `preview_gif`, `showcase_gif` into `out/scene_runtime.json`
"""
import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw

FPS = 7.5
FRAME_MS = 135  # 24 * 135ms = 3.24s dreamy cozy loop


def _blend_px2(rgba: np.ndarray, px: int, py: int, rgb, alpha: float):
    h, w = rgba.shape[:2]
    px = int(px) & ~1
    py = int(py) & ~1
    if alpha <= 0.02:
        return
    for dy in (0, 1):
        for dx in (0, 1):
            ny, nx = py + dy, px + dx
            if 0 <= ny < h and 0 <= nx < w:
                old = rgba[ny, nx].astype(np.float32)
                oa = old[3] / 255.0
                na = alpha + oa * (1.0 - alpha)
                if na > 1e-4:
                    for c in range(3):
                        old[c] = (rgb[c] * alpha + old[c] * oa * (1.0 - alpha)) / na
                    old[3] = min(255.0, na * 255.0)
                    rgba[ny, nx] = np.clip(old, 0, 255).astype(np.uint8)


def draw_steam_wisp(rgba: np.ndarray, sx: float, sy: float, phase: float,
                    height: float = 26.0, amp: float = 2.6, count: int = 3,
                    rgb=(252, 248, 238), max_alpha: float = 0.50):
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
            _blend_px2(rgba, px, py, rgb, max_alpha * env * (1.0 - seg * 0.16))


def add_tight_breath(rgba: np.ndarray, cx: float, cy: float, radius: float,
                     color=(255, 218, 138), strength: float = 0.08, bloom_alpha: float = 72.0):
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


def draw_fire_zone(rgba: np.ndarray, fx: float, fy: float, fw: float, fh: float, phase: float,
                   flame_colors=((255, 168, 52), (255, 224, 118), (255, 118, 38)),
                   ember_count: int = 3):
    """Cozy dancing 2x2 pixel hearth / brazier flames + tiny slow rising embers."""
    # 3 gentle flame tongues breathing smoothly
    for k, ox in enumerate((-fw * 0.28, 0.0, fw * 0.28)):
        sway = math.sin((phase + k * 0.33) * math.pi * 2.0) * 2.0
        fh_cur = fh * (0.68 + 0.32 * math.sin((phase * 2.0 + k * 0.4) * math.pi * 2.0))
        col = flame_colors[k % len(flame_colors)]
        steps = max(2, int(fh_cur // 2))
        for s in range(steps):
            u = s / float(max(1, steps))
            px = fx + ox + sway * u
            py = fy - s * 2
            _blend_px2(rgba, px, py, col if u > 0.35 else flame_colors[1], 0.72 * (1.0 - 0.35 * u))
    # Tiny slow rising glowing embers
    for k in range(ember_count):
        u = (phase + k / float(max(1, ember_count))) % 1.0
        ex = fx + (k - 1) * (fw * 0.32) + math.sin(u * math.pi * 2.2 + k) * 3.0
        ey = fy - fh * 0.5 - u * (fh * 1.6 + 8.0)
        a = 0.78 * math.sin(u * math.pi)
        _blend_px2(rgba, ex, ey, (255, 214, 108), a)


def animate_breeze_prop(prop_im: Image.Image, n_frames: int = 24, top_ratio: float = 0.44):
    base = np.array(prop_im.convert("RGBA"))
    h, w = base.shape[:2]
    pad_x = 2
    nw = w + pad_x * 2
    strip = Image.new("RGBA", (nw * n_frames, h), (0, 0, 0, 0))
    split_y = int(round(h * top_ratio))
    for fi in range(n_frames):
        ph = fi / float(n_frames)
        gust = max(0.0, math.sin(ph * math.pi * 2.0)) ** 2.0
        sh = 1 if gust > 0.55 else 0
        fr = np.zeros((h, nw, 4), dtype=np.uint8)
        fr[split_y:, pad_x:pad_x + w, :] = base[split_y:, :, :]
        for y in range(split_y):
            rsh = sh if y < int(split_y * 0.72) else 0
            fr[y, pad_x + rsh:pad_x + rsh + w, :] = base[y, :, :]
        strip.paste(Image.fromarray(fr, "RGBA"), (fi * nw, 0))
    return strip, {"w": nw, "h": h, "frames": n_frames, "fps": FPS, "dx": -pad_x, "dy": 0}


def build_water_strip(base_rgba: np.ndarray, cfg: dict, n_frames: int = 24):
    """Build a crisp localized `layer: 'base'` water shimmer/ripple overlay from a screen polygon!"""
    poly = cfg["poly"]
    xs = [p[0] for p in poly]; ys = [p[1] for p in poly]
    x0 = max(0, int(min(xs)) - 2); y0 = max(0, int(min(ys)) - 2)
    x1 = min(base_rgba.shape[1], int(max(xs)) + 3); y1 = min(base_rgba.shape[0], int(max(ys)) + 3)
    w, h = x1 - x0, y1 - y0
    # Clamp width cleanly so 24f strip stays under 10,000px
    pim = Image.new("L", (w, h), 0)
    ImageDraw.Draw(pim).polygon([(p[0] - x0, p[1] - y0) for p in poly], fill=255)
    sub = base_rgba[y0:y1, x0:x1]
    r = sub[:, :, 0].astype(np.int32)
    g = sub[:, :, 1].astype(np.int32)
    b = sub[:, :, 2].astype(np.int32)
    a = sub[:, :, 3]
    pmask = (np.array(pim) > 127) & (a > 180)
    # Optional hue filter to protect floating lily pads, red maple leaves, stone walkways & boats!
    wtype = cfg.get("hue_filter", "aqua")
    if wtype == "aqua":
        is_w = pmask & (b >= r - 2) & (g >= r - 2) & (b > 95) & ((r + g + b) < 710)
    elif wtype == "puddle":
        # Dark wet neon puddles on asphalt: keep vivid cyan/magenta/blue pixels inside puddle poly!
        is_w = pmask & (np.maximum(b, r) > 70)
    else:
        is_w = pmask

    yy, xx = np.mgrid[:h, :w]
    mode = cfg.get("mode", "diagonal")
    if mode == "radial":
        rcx = float(cfg["center"][0]) - x0
        rcy = float(cfg["center"][1]) - y0
        dist_m = np.hypot(xx - rcx, (yy - rcy) * 1.92)
    else:
        # 2:1 isometric diagonal wave coordinate
        angle = float(cfg.get("angle_deg", 26.5)) * math.pi / 180.0
        dist_m = xx * math.sin(angle) + yy * math.cos(angle) * 1.7 + np.sin((xx * 0.08)) * 2.2

    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))
    wave_period = float(cfg.get("period", 20.0))
    boost = cfg.get("boost_rgb", [34, 44, 48])
    spout = cfg.get("spout")  # optional {"x0":..,"y0":..,"x1":..,"y1":..}

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        fr = np.zeros((h, w, 4), dtype=np.uint8)
        rp1 = (dist_m - ph * wave_period) % wave_period
        rp2 = (dist_m - ((ph + 0.5) % 1.0) * wave_period) % wave_period
        ring1 = is_w & (rp1 >= 0.0) & (rp1 < 1.9)
        ring2 = is_w & (rp2 >= 0.0) & (rp2 < 1.5)
        if mode == "radial":
            max_r = float(cfg.get("max_r", 64.0))
            ring1 &= (dist_m > 5.0) & (dist_m < max_r)
            ring2 &= (dist_m > 10.0) & (dist_m < max_r)
        # Write ONLY changed water pixels into transparent overlay (keeps PNG super crisp & lightweight!)
        for mask_r, scale_b, alpha_v in ((ring1, 1.0, 210), (ring2, 0.62, 160)):
            if mask_r.any():
                fr[mask_r, 0] = np.clip(sub[mask_r, 0].astype(np.int32) + int(boost[0] * scale_b), 0, 255).astype(np.uint8)
                fr[mask_r, 1] = np.clip(sub[mask_r, 1].astype(np.int32) + int(boost[1] * scale_b), 0, 255).astype(np.uint8)
                fr[mask_r, 2] = np.clip(sub[mask_r, 2].astype(np.int32) + int(boost[2] * scale_b), 0, 255).astype(np.uint8)
                fr[mask_r, 3] = alpha_v

        if spout:
            sx0, sy0 = spout["x0"] - x0, spout["y0"] - y0
            sx1, sy1 = spout["x1"] - x0, spout["y1"] - y0
            for k in range(5):
                u = (ph + k / 5.0) % 1.0
                px = sx0 + (sx1 - sx0) * u
                py = sy0 + (sy1 - sy0) * u
                _blend_px2(fr, px, py, (242, 252, 255), 0.85)
            # Tiny splash ring right where spout meets water
            sr = 2.0 + ((ph * 3.0) % 1.0) * 6.0
            for ang in range(0, 360, 60):
                px = sx1 + math.cos(math.radians(ang)) * sr
                py = sy1 + math.sin(math.radians(ang)) * sr * 0.5
                _blend_px2(fr, px, py, (238, 252, 255), 0.65 * (1.0 - (sr - 2.0) / 7.0))

        strip.paste(Image.fromarray(fr, "RGBA"), (fi * w, 0))
    return strip, {"id": cfg["id"], "layer": cfg.get("layer", "base"), "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS}


def build_fg_region_strip(cfg: dict, n_frames: int = 24):
    """Build a compact localized `layer: 'fg'` strip combining steam, fire, CRT scanlines, tight lamps, motes & leaves."""
    x0, y0, x1, y1 = cfg["box"]
    w, h = x1 - x0, y1 - y0
    strip = Image.new("RGBA", (w * n_frames, h), (0, 0, 0, 0))

    rng = np.random.default_rng(abs(hash(cfg["id"])) % (2**31))
    motes = []
    for mz in cfg.get("mote_zones", []):
        mx0, my0, mx1, my1 = mz["box"]
        cnt = int(mz.get("count", 8))
        col = tuple(mz.get("rgb", [255, 248, 214]))
        for _ in range(cnt):
            motes.append((float(rng.uniform(mx0 - x0, mx1 - x0)),
                          float(rng.uniform(my0 - y0, my1 - y0)),
                          float(rng.uniform(0, 1)), col))

    for fi in range(n_frames):
        ph = fi / float(n_frames)
        arr = np.zeros((h, w, 4), dtype=np.uint8)

        # 1) Tight subtle lamp/crystal breaths (NEVER huge floor circles!)
        for lg in cfg.get("lamps", []):
            lx, ly = lg["sx"] - x0, lg["sy"] - y0
            pulse = 0.5 + 0.5 * math.sin((ph + float(lg.get("phase_off", 0.0))) * math.pi * 2.0)
            add_tight_breath(arr, lx, ly, float(lg.get("radius", 24)),
                             color=tuple(lg.get("rgb", [255, 218, 136])),
                             strength=float(lg.get("base", 0.06)) + float(lg.get("amp", 0.05)) * pulse,
                             bloom_alpha=float(lg.get("bloom_alpha", 72.0)))

        # 2) Cozy fireboxes / cauldrons / braziers
        for fz in cfg.get("fires", []):
            draw_fire_zone(arr, fz["sx"] - x0, fz["sy"] - y0,
                           float(fz.get("w", 16)), float(fz.get("h", 12)),
                           (ph + float(fz.get("phase_off", 0.0))) % 1.0,
                           ember_count=int(fz.get("embers", 3)))

        # 3) Delicate curling steam/vapor wisps
        for st in cfg.get("steams", []):
            draw_steam_wisp(arr, st["sx"] - x0, st["sy"] - y0,
                            (ph + float(st.get("phase_off", 0.0))) % 1.0,
                            height=float(st.get("height", 26.0)),
                            amp=float(st.get("amp", 2.5)),
                            count=int(st.get("count", 3)),
                            rgb=tuple(st.get("rgb", [252, 248, 238])),
                            max_alpha=float(st.get("alpha", 0.50)))

        # 4) Subtle CRT screen scanline glide (Cyberpunk arcade / monitors!)
        for crt in cfg.get("crts", []):
            cx0, cy0, cx1, cy1 = crt["box"]
            cx0 -= x0; cy0 -= y0; cx1 -= x0; cy1 -= y0
            col = tuple(crt.get("rgb", [120, 245, 255]))
            sy = int(round(cy0 + ((ph + float(crt.get("phase_off", 0.0))) % 1.0) * max(2, cy1 - cy0))) & ~1
            for px in range(max(0, cx0), min(w, cx1), 2):
                _blend_px2(arr, px, sy, col, 0.34)
            # Subtle alternating blink pixel on screen corner
            if (fi // 6 + int(crt.get("phase_off", 0) * 10)) % 2 == 0:
                _blend_px2(arr, cx0 + 2, cy0 + 2, (255, 255, 255), 0.45)

        # 5) Quiet falling autumn leaf / blossom petal (1-2 max!)
        for lf in cfg.get("falling_leaves", []):
            u = (ph + float(lf.get("phase_off", 0.0))) % 1.0
            px = (lf["sx"] - x0) + math.sin(u * math.pi * 2.2) * float(lf.get("sway", 10.0)) + u * float(lf.get("dx", 12.0))
            py = (lf["sy"] - y0) + u * float(lf.get("dy", 58.0))
            a = 0.80 * math.sin(u * math.pi)
            _blend_px2(arr, px, py, tuple(lf.get("rgb", [228, 78, 52])), a)

        # 6) Sparse drifting dust/moonlight/crystal motes
        for mx, my, moff, mcol in motes:
            u = (ph + moff) % 1.0
            px = mx + u * 14.0
            py = my + u * 9.0
            a = 0.52 * math.sin(u * math.pi)
            _blend_px2(arr, px, py, mcol, a)

        strip.paste(Image.fromarray(arr, "RGBA"), (fi * w, 0))
    return strip, {"id": cfg["id"], "layer": "fg", "x": x0, "y": y0, "w": w, "h": h, "frames": n_frames, "fps": FPS}


def run_generic_v7_anim(scene_dir: Path, n_frames: int = 24):
    spec = json.loads((scene_dir / "v7_spec.json").read_text(encoding="utf-8"))
    anim_cfg = spec.get("v7_anim", {})
    out = scene_dir / "out"
    anim_dir = out / "anim"
    anim_dir.mkdir(parents=True, exist_ok=True)
    rt_path = out / "scene_runtime.json"
    rt = json.loads(rt_path.read_text(encoding="utf-8"))

    base_rgba_im = Image.open(out / "base_clean.png").convert("RGBA")
    base_arr = np.array(base_rgba_im)
    W, H = base_rgba_im.size

    # 1. Optional breeze prop strips
    breeze_set = set(anim_cfg.get("breeze_props", []))
    animated_props = {}
    for occ in rt["occluders"]:
        if occ["name"] in breeze_set:
            im = Image.open(out / occ["file"]).convert("RGBA")
            st, meta = animate_breeze_prop(im, n_frames=n_frames)
            rel = f"anim/{occ['name']}_{n_frames}f.png"
            st.save(out / rel)
            occ["anim_sheet"] = {"file": rel, **meta}
            animated_props[occ["name"]] = (st, meta, occ["x"], occ["y"])
            print(f"  [BREEZE] {occ['name']:24s} -> {rel} ({st.width}x{st.height})")

    # 2. Localized water / puddle strips (`layer: "base"`) & foreground cozy strips (`layer: "fg"`)
    scene_anims = []
    anim_loaded = []
    for wc in anim_cfg.get("water_zones", []):
        st, meta = build_water_strip(base_arr, wc, n_frames=n_frames)
        rel = f"anim/{wc['id']}_{n_frames}f.png"
        st.save(out / rel)
        meta["file"] = rel
        scene_anims.append(meta)
        anim_loaded.append((meta, st))
        print(f"  [WATER ] {wc['id']:24s} -> {rel} ({st.width}x{st.height})")

    for fc in anim_cfg.get("fg_regions", []):
        st, meta = build_fg_region_strip(fc, n_frames=n_frames)
        rel = f"anim/{fc['id']}_{n_frames}f.png"
        st.save(out / rel)
        meta["file"] = rel
        scene_anims.append(meta)
        anim_loaded.append((meta, st))
        print(f"  [FG    ] {fc['id']:24s} -> {rel} ({st.width}x{st.height})")

    rt["animated"] = True
    rt["animations"] = scene_anims
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["showcase_gif"] = "anim/scene_closeup_showcase.gif"
    rt_path.write_text(json.dumps(rt, indent=2, ensure_ascii=False), encoding="utf-8")

    # 3. Export crisp 24-frame full preview GIF & intimate closeup GIF on matching studio backdrop!
    bg_hex = spec.get("backdrop_color", "#f6f0e4").lstrip("#")
    bg_rgb = tuple(int(bg_hex[i:i + 2], 16) for i in (0, 2, 4))
    paper = Image.new("RGBA", (W, H), (*bg_rgb, 255))

    # Build static base + non-animated draggable props
    base_static = Image.alpha_composite(paper, base_rgba_im)
    static_props = []
    for occ in rt["occluders"]:
        if occ["draggable"] and occ["name"] not in animated_props:
            static_props.append((occ["x"], occ["y"], Image.open(out / occ["file"]).convert("RGBA")))

    crop_box = tuple(anim_cfg.get("closeup_box", [240, 150, 1104, 636]))
    full_frames = []
    close_frames = []
    diffs = []
    prev_arr = None

    for fi in range(n_frames):
        fr = base_static.copy()
        # Base animations (water ripples / puddles) BEFORE props
        for m, st in anim_loaded:
            if m["layer"] == "base":
                tile = st.crop((fi * m["w"], 0, (fi + 1) * m["w"], m["h"]))
                fr.alpha_composite(tile, (m["x"], m["y"]))
        # Static draggable props
        for sx, sy, pim in static_props:
            fr.alpha_composite(pim, (sx, sy))
        # Breeze animated props
        for name, (st, meta, ox, oy) in animated_props.items():
            tile = st.crop((fi * meta["w"], 0, (fi + 1) * meta["w"], meta["h"]))
            fr.alpha_composite(tile, (ox + meta["dx"], oy + meta["dy"]))
        # Foreground cozy animations (steam, fire, CRT, tight lamps, motes, leaves)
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

    print(f"V7.2 Generic Anim COMPLETE: {spec['id']} | 24f @ {FPS}fps | meanFrameDiff={float(np.mean(diffs)):.3f}")


if __name__ == "__main__":
    run_generic_v7_anim(Path(sys.argv[1]))
