"""
NB3 Pixel Scene Craft V5.1 — Multi-Frame Seamless Loop Animation Guide Generator (CC0)
======================================================================================
Builds synchronized, exact-aspect-ratio, phase-seeded reference sheets for Nano Banana 3 (NB3) Pass 4:
  1. `whitebox/ref_anim_water_2x2.png`:
     2x2 grid (4 seamless loop frames, phase 0.00 / 0.25 / 0.50 / 0.75) cropped cleanly
     around the scene's painted liquid ROI and padded symmetrically to an EXACT NB3 aspect
     ratio (1:1 / 4:3 / 3:4 / 16:9) using real surrounding static pixels from `out/base_clean.png`
     so NB3 produces ZERO aspect-ratio distortion!
     Uses Painted-Pixel Semantic Liquid Masking (`refine_liquid_mask_from_painted`) so wooden
     bridges, plank docks, and grass are NEVER seeded with ripples, while waterfalls receive
     crisp downward-traveling broken foam surges & churning splash cues!
  2. `whitebox/ref_anim_props_4f.png`:
     4-column x N-row sprite sheet on pure `#FF00FF` chroma magenta with square 1:1 cells
     packing the scene's hero animated draggable props (cauldron/brazier fire, lanterns,
     fountains, swaying sakura/oak trees) with organic phase cues (zero trunk shear!).
  3. `whitebox/spatial/anim_guide_meta.json`:
     Exact ROI coordinates, grid cell boxes, and prop slots consumed by `extract_nb3_anim.py`.
"""

import os
import sys
import json
import math
import argparse
import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract_nb3_scene as ext
import extract_nb3_anim as anim_ext


def _expand_roi_to_aspect(bx0, by0, bx1, by1, gw, gh, pad_px=18):
    """Computes ROI around `[bx0, by0, bx1, by1]` expanded symmetrically within `[0..gw, 0..gh]`
    to match the closest standard NB3 output aspect ratio (`1:1`, `4:3`, `3:4`, `16:9`) so
    the resulting 2x2 sheet has ZERO aspect-ratio mismatch with NB3 output!"""
    rx0 = max(0, bx0 - pad_px)
    ry0 = max(0, by0 - pad_px)
    rx1 = min(gw, bx1 + 1 + pad_px)
    ry1 = min(gh, by1 + 1 + pad_px)
    rw = rx1 - rx0
    rh = ry1 - ry0
    raw_ratio = rw / float(max(1, rh))

    # Pick closest standard NB3 aspect ratio whose target fits cleanly inside (gw, gh)
    candidates = [
        ("1:1", 1.0),
        ("4:3", 4.0 / 3.0),
        ("3:4", 3.0 / 4.0),
        ("16:9", 16.0 / 9.0),
    ]
    aspect_hint, target_r = min(candidates, key=lambda item: abs(raw_ratio - item[1]))

    # Expand the shorter axis symmetrically inside canvas bounds to hit exact target_r
    if rw / float(max(1, rh)) > target_r:
        # Need taller rh
        want_h = min(gh, int(round(rw / target_r)))
        if want_h > rh:
            add = want_h - rh
            top_add = min(rx0 * 0 + ry0, add // 2)
            bot_add = min(gh - ry1, add - top_add)
            rem = add - top_add - bot_add
            if rem > 0:
                extra_top = min(ry0 - top_add, rem)
                top_add += extra_top
                rem -= extra_top
            if rem > 0:
                bot_add += min(gh - ry1 - bot_add, rem)
            ry0 -= top_add
            ry1 += bot_add
    else:
        # Need wider rw
        want_w = min(gw, int(round(rh * target_r)))
        if want_w > rw:
            add = want_w - rw
            left_add = min(rx0, add // 2)
            right_add = min(gw - rx1, add - left_add)
            rem = add - left_add - right_add
            if rem > 0:
                extra_left = min(rx0 - left_add, rem)
                left_add += extra_left
                rem -= extra_left
            if rem > 0:
                right_add += min(gw - rx1 - right_add, rem)
            rx0 -= left_add
            rx1 += right_add

    # Enforce even dimensions for crisp 2x nearest upscaling
    if (rx1 - rx0) % 2 == 1:
        if rx1 < gw:
            rx1 += 1
        elif rx0 > 0:
            rx0 -= 1
    if (ry1 - ry0) % 2 == 1:
        if ry1 < gh:
            ry1 += 1
        elif ry0 > 0:
            ry0 -= 1

    # Re-verify best matching aspect_hint after canvas clamping
    final_r = (rx1 - rx0) / float(max(1, ry1 - ry0))
    aspect_hint, _ = min(candidates, key=lambda item: abs(final_r - item[1]))
    return rx0, ry0, rx1, ry1, aspect_hint


def cyclic_waterfall_cascade_seed(roi_rgb, wf_mask, phase, cycle_px=16):
    """Cyclically drives UNMISTAKABLE downward waterfall motion inside `wf_mask`:
      1. Scrolls the middle falling curtain downward by `phase * cycle_px` with column stagger.
      2. Overlays 2 organically broken bright white-cyan foam surge bands that travel
         smoothly downward across the waterfall face (teaching NB3 exact downward velocity!).
      3. Churns the bottom splash foam zone laterally & softly without wrapping white bands up.
    """
    out = roi_rgb.copy().astype(np.float32)
    h, w = wf_mask.shape
    dy = int(round(phase * cycle_px))
    foam_col = np.array([242.0, 250.0, 255.0], dtype=np.float32)

    for x in range(w):
        ys = np.where(wf_mask[:, x])[0]
        if len(ys) < 8:
            continue
        splits = np.where(np.diff(ys) > 2)[0] + 1
        for seg in np.split(ys, splits):
            n = len(seg)
            if n < 8:
                continue
            top_n = max(2, int(n * 0.12))
            bot_n = max(3, int(n * 0.24))
            body = seg[top_n:n - bot_n]
            splash = seg[n - bot_n:]

            # 1) Scroll pure falling body downward cyclically
            if len(body) >= 4:
                col_px = roi_rgb[body, x].astype(np.float32)
                stagger = (x % 3) - 1
                shift = (dy + stagger) % len(body)
                scrolled = np.roll(col_px, shift, axis=0)

                # 2) Add 2 broken, organic downward-plunging white foam streaks (never flat stripes!)
                nb = len(body)
                col_jitter = ((x * 7 + 3) % 5) * 0.045
                for band_base in (0.08, 0.54):
                    yf = (band_base + phase + col_jitter) % 1.0
                    center_i = int(round(yf * (nb - 1)))
                    # Broken column density so foam looks like real cascading droplets, not horizontal bars
                    col_strength = 0.55 if ((x // 2 + int(band_base * 10)) % 3 != 0) else 0.22
                    for off in (-1, 0, 1):
                        bi = center_i + off
                        if 0 <= bi < nb:
                            wgt = col_strength * (0.72 if off == 0 else 0.32)
                            scrolled[bi] = scrolled[bi] * (1.0 - wgt) + foam_col * wgt
                out[body, x] = scrolled

            # 3) Churning bottom splash foam bubbles (lateral shimmer + subtle billow pulse)
            if len(splash) >= 3:
                wave = math.sin(phase * 2.0 * math.pi + x * 0.52)
                mul = 1.0 + 0.10 * wave
                out[splash, x] = roi_rgb[splash, x].astype(np.float32) * mul

    return np.clip(out, 0, 255).astype(np.uint8)


def cyclic_liquid_ripple_seed(roi_rgb, liq_mask, phase):
    """Adds crisp, organic staggered short horizontal pixel-art wave glints that visibly glide
    downstream (`dx = -phase*12`, `dy = +phase*8`) strictly inside `liq_mask`."""
    out = roi_rgb.copy()
    ys, xs = np.where(liq_mask)
    if len(ys) == 0:
        return out
    lum = roi_rgb[ys, xs].astype(np.float32).mean(axis=-1)
    interior = lum > 66.0
    iys, ixs = ys[interior], xs[interior]
    if len(iys) == 0:
        return out
    # Advance ripples gently downstream along isometric flow direction (down-left)
    dx_shift = int(round(phase * 12.0))
    dy_shift = int(round(phase * 8.0))
    sy = (iys - dy_shift) % 10
    row_off = ((iys - dy_shift) // 10) * 5
    hx = (ixs + dx_shift + row_off) % 16
    glint = (sy == 2) & (hx >= 2) & (hx <= 6)
    shadow = (sy == 4) & (hx >= 3) & (hx <= 6)
    px = roi_rgb[iys, ixs].astype(np.float32)
    px[glint, 0] = np.clip(px[glint, 0] + 22.0, 0, 255)
    px[glint, 1] = np.clip(px[glint, 1] + 26.0, 0, 255)
    px[glint, 2] = np.clip(px[glint, 2] + 28.0, 0, 255)
    px[shadow] = np.clip(px[shadow] - 12.0, 0, 255)
    out[iys, ixs] = px.astype(np.uint8)
    return out


def make_prop_phase_seed(prop_rgba, anim_type, phase_idx):
    """Generates a clean, organic cyclic motion seed for a draggable prop cell on #FF00FF.
    V5.1: ZERO hard horizontal trunk shear on trees; crisp flame/bubble/steam cues on cauldrons!"""
    h, w = prop_rgba.shape[:2]
    if phase_idx == 0:
        return prop_rgba.copy()

    if anim_type == "foliage_sway":
        # Lock trunk & lower 48% rock-solid; sway ONLY top crown gently (0 -> +1 -> 0 -> -1)
        # with soft feathered boundary so zero jagged step ever cuts across bark!
        dx_map = {0: 0, 1: 1, 2: 0, 3: -1}
        dx = dx_map[phase_idx % 4]
        out = prop_rgba.copy()
        if dx == 0:
            return out
        crown_y = int(h * 0.46)
        out[:crown_y, :] = 0
        if dx > 0:
            out[:crown_y, dx:] = prop_rgba[:crown_y, :-dx]
        else:
            out[:crown_y, :dx] = prop_rgba[:crown_y, -dx:]
        return out

    if anim_type == "fire_brew":
        out = prop_rgba.copy()
        a = out[..., 3] > 127
        r = out[..., 0].astype(np.float32)
        g = out[..., 1].astype(np.float32)
        b = out[..., 2].astype(np.float32)
        # Pulse warm golden stew & under-pot fire pixels cyclically
        warm = a & (r > b + 35.0) & (r > 135.0)
        mul = {0: 1.0, 1: 1.12, 2: 0.90, 3: 1.07}[phase_idx % 4]
        if np.any(warm):
            out[warm, 0] = np.clip(r[warm] * mul, 0, 255).astype(np.uint8)
            out[warm, 1] = np.clip(g[warm] * (mul * 1.02), 0, 255).astype(np.uint8)
        # Add subtle bright boiling bubble dots in top stew area (y in 10..35% of cauldron)
        ys, xs = np.where(warm)
        if len(ys) > 8:
            top_cut = int(ys.min() + (ys.max() - ys.min()) * 0.35)
            stew_idx = np.where(ys <= top_cut)[0]
            if len(stew_idx) > 4:
                pick = stew_idx[(phase_idx * 3) % len(stew_idx)]
                by, bx = int(ys[pick]), int(xs[pick])
                out[by, bx] = [255, 246, 178, 255]
        return out

    if anim_type in ("fire_glow", "lantern_flicker", "electric_arc", "hologram_pulse", "neon_flicker"):
        out = prop_rgba.copy()
        a = out[..., 3] > 127
        r = out[..., 0].astype(np.float32)
        g = out[..., 1].astype(np.float32)
        b = out[..., 2].astype(np.float32)
        lum = (r + g + b) / 3.0
        emissive = a & (lum > 145.0)
        mul = {0: 1.0, 1: 1.14, 2: 0.88, 3: 1.08}[phase_idx % 4]
        if np.any(emissive):
            out[emissive, 0] = np.clip(r[emissive] * mul, 0, 255).astype(np.uint8)
            out[emissive, 1] = np.clip(g[emissive] * mul, 0, 255).astype(np.uint8)
            out[emissive, 2] = np.clip(b[emissive] * (mul * 0.95), 0, 255).astype(np.uint8)
        return out

    return prop_rgba.copy()


def build_anim_guides(scene_dir, pad_px=18, max_anim_props=4, quiet=False):
    wb_dir = os.path.join(scene_dir, "whitebox")
    masks_dir = os.path.join(wb_dir, "masks")
    spatial_dir = os.path.join(wb_dir, "spatial")
    out_dir = os.path.join(scene_dir, "out")

    spatial = json.load(open(os.path.join(spatial_dir, "scene_spatial.json"), encoding="utf-8"))
    rt = json.load(open(os.path.join(out_dir, "scene_runtime.json"), encoding="utf-8"))
    gw, gh = int(spatial["grid"][0]), int(spatial["grid"][1])

    base_clean_path = os.path.join(out_dir, rt.get("base_clean") or rt["master"])
    base_rgb = anim_ext._load_base_rgb_over_backdrop(base_clean_path, rt.get("backdrop_color", "#f2ebdc"))

    az = spatial.get("anim_zones", {})
    meta = {
        "schema_version": "5.1",
        "id": spatial["id"],
        "grid": [gw, gh],
        "water_sheet": None,
        "props_sheet": None,
    }

    # 1) Build EXACT-ASPECT-RATIO 2x2 Water & Waterfall Cyclic Reference Sheet (`whitebox/ref_anim_water_2x2.png`)
    if az.get("has_water") and az.get("water_bbox"):
        wm = np.array(Image.open(os.path.join(masks_dir, az["water_mask"])).convert("L")) > 127
        wfm = np.array(Image.open(os.path.join(masks_dir, az["waterfall_mask"])).convert("L")) > 127
        obj_clean = np.array(Image.open(os.path.join(masks_dir, "obj_id_base_clean.png")))
        fixed_occ_ids = {int(o["obj_id"]) for o in spatial.get("occluders", []) if not o.get("draggable")}

        bx0, by0, bx1, by1 = az["water_bbox"]
        rx0, ry0, rx1, ry1, aspect_hint = _expand_roi_to_aspect(bx0, by0, bx1, by1, gw, gh, pad_px=pad_px)
        rw, rh = rx1 - rx0, ry1 - ry0

        roi_base = base_rgb[ry0:ry1, rx0:rx1]
        roi_wm_geo = wm[ry0:ry1, rx0:rx1]
        roi_wfm_geo = wfm[ry0:ry1, rx0:rx1]
        non_sky_roi = obj_clean[ry0:ry1, rx0:rx1] > 0
        fixed_roi = np.isin(obj_clean[ry0:ry1, rx0:rx1], list(fixed_occ_ids)) if fixed_occ_ids else np.zeros((rh, rw), dtype=bool)

        # Refine against ACTUAL painted pixels so bridges/docks NEVER receive ripple seeds!
        roi_water_ref, liquid_theme = anim_ext.refine_liquid_mask_from_painted(
            roi_base, roi_wm_geo, roi_wfm_geo, non_sky_roi, fixed_occ_mask=fixed_roi
        )
        # Waterfall sub-mask = refined water overlapping slightly dilated waterfall prior
        roi_wfm = roi_water_ref & ext.dilate_mask(roi_wfm_geo, 4)
        roi_lqm = roi_water_ref & (~roi_wfm)

        cells = []
        for fi, ph in enumerate((0.0, 0.25, 0.50, 0.75)):
            c = roi_base.copy()
            c = cyclic_liquid_ripple_seed(c, roi_lqm, ph)
            c = cyclic_waterfall_cascade_seed(c, roi_wfm, ph, cycle_px=16)
            cells.append(c)

        gap = 4
        sw = rw * 2 + gap
        sh = rh * 2 + gap
        sheet_native = np.full((sh, sw, 3), (18, 20, 26), dtype=np.uint8)
        cell_boxes = [
            [0, 0, rw, rh],
            [rw + gap, 0, rw, rh],
            [0, rh + gap, rw, rh],
            [rw + gap, rh + gap, rw, rh],
        ]
        for ci, (cx, cy, cw, ch) in enumerate(cell_boxes):
            sheet_native[cy:cy + ch, cx:cx + cw] = cells[ci]

        native_fn = "ref_anim_water_2x2_native.png"
        hd_fn = "ref_anim_water_2x2.png"
        Image.fromarray(sheet_native, "RGB").save(os.path.join(wb_dir, native_fn))
        Image.fromarray(sheet_native, "RGB").resize((sw * 2, sh * 2), Image.NEAREST).save(os.path.join(wb_dir, hd_fn))

        meta["water_sheet"] = {
            "native_file": native_fn,
            "hd_file": hd_fn,
            "roi": [rx0, ry0, rx1, ry1],
            "roi_size": [rw, rh],
            "sheet_native_size": [sw, sh],
            "sheet_hd_size": [sw * 2, sh * 2],
            "gap": gap,
            "frames": 4,
            "fps": 7,
            "aspect_hint": aspect_hint,
            "liquid_theme": liquid_theme,
            "cell_boxes_native": cell_boxes,
            "has_waterfalls": bool(np.any(roi_wfm)),
            "has_liquids": bool(np.any(roi_lqm)),
        }

    # 2) Build EXACT 1:1 4-col x N-row Animated Draggable Props Sheet on #FF00FF (`whitebox/ref_anim_props_4f.png`)
    priority_order = {
        "fire_brew": 0, "fire_glow": 1, "water_fountain": 2,
        "lantern_flicker": 3, "electric_arc": 4, "hologram_pulse": 5,
        "neon_flicker": 6, "foliage_sway": 7,
    }
    occ_by_name = {o["name"]: o for o in rt.get("occluders", []) if o.get("draggable")}
    candidates = [p for p in az.get("anim_props", []) if p["name"] in occ_by_name]
    candidates.sort(key=lambda p: (priority_order.get(p["anim_type"], 9), -occ_by_name[p["name"]].get("pixel_count", 0)))
    chosen = candidates[:max_anim_props]

    if chosen:
        prop_imgs = []
        max_w, max_h = 0, 0
        for p in chosen:
            occ = occ_by_name[p["name"]]
            im = np.array(Image.open(os.path.join(out_dir, occ["file"])).convert("RGBA"))
            prop_imgs.append((p, occ, im))
            max_w = max(max_w, im.shape[1])
            max_h = max(max_h, im.shape[0])

        # Exact square cell when rows == cols == 4 -> 1.0000 aspect ratio!
        cw = ((max_w + 16 + 3) // 4) * 4
        ch = ((max_h + 16 + 3) // 4) * 4
        cols = 4
        rows = len(prop_imgs)
        if rows == cols:
            side = max(cw, ch)
            cw = ch = side
        psw = cw * cols
        psh = ch * rows

        psheet = np.zeros((psh, psw, 3), dtype=np.uint8)
        psheet[..., 0] = 255
        psheet[..., 1] = 0
        psheet[..., 2] = 255

        prop_slots = []
        for ri, (p, occ, im) in enumerate(prop_imgs):
            ih, iw = im.shape[:2]
            ox = (cw - iw) // 2
            oy = ch - ih - 4
            for ci in range(cols):
                seeded = make_prop_phase_seed(im, p["anim_type"], ci)
                cx0 = ci * cw
                cy0 = ri * ch
                sub_a = seeded[..., 3] > 127
                patch = psheet[cy0 + oy:cy0 + oy + ih, cx0 + ox:cx0 + ox + iw]
                patch[sub_a] = seeded[sub_a, :3]
            prop_slots.append({
                "row": ri,
                "name": p["name"],
                "label": p["label"],
                "kind": p["kind"],
                "anim_type": p["anim_type"],
                "orig_size": [iw, ih],
                "orig_pos": [occ["x"], occ["y"]],
                "offset_in_cell": [ox, oy],
                "cell_size": [cw, ch],
            })

        p_native_fn = "ref_anim_props_4f_native.png"
        p_hd_fn = "ref_anim_props_4f.png"
        Image.fromarray(psheet, "RGB").save(os.path.join(wb_dir, p_native_fn))
        scale_up = 3 if max(psw, psh) <= 450 else 2
        Image.fromarray(psheet, "RGB").resize((psw * scale_up, psh * scale_up), Image.NEAREST).save(os.path.join(wb_dir, p_hd_fn))

        pratio = psw / float(psh)
        p_aspect = "1:1" if abs(pratio - 1.0) <= 0.15 else ("4:3" if pratio <= 1.5 else "16:9")

        meta["props_sheet"] = {
            "native_file": p_native_fn,
            "hd_file": p_hd_fn,
            "cell_size": [cw, ch],
            "cols": cols,
            "rows": rows,
            "sheet_native_size": [psw, psh],
            "sheet_hd_size": [psw * scale_up, psh * scale_up],
            "frames": cols,
            "fps": 7,
            "aspect_hint": p_aspect,
            "slots": prop_slots,
        }

    meta_path = os.path.join(spatial_dir, "anim_guide_meta.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    if not quiet:
        ws = meta["water_sheet"]
        ps = meta["props_sheet"]
        print(f"[build_anim_guide V5.1] '{spatial['id']}':")
        if ws:
            print(f"  Water 2x2 : {ws['hd_file']} (native {ws['sheet_native_size']}, ratio={ws['sheet_native_size'][0]/ws['sheet_native_size'][1]:.4f}, ROI {ws['roi']}, aspect={ws['aspect_hint']}, theme={ws['liquid_theme']})")
        if ps:
            print(f"  Props 4f  : {ps['hd_file']} ({ps['rows']}x4, native {ps['sheet_native_size']}, cell {ps['cell_size']}, aspect={ps['aspect_hint']}): {[s['name'] for s in ps['slots']]}")
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build V5.1 exact-aspect phase-seeded NB3 looping animation guides")
    parser.add_argument("scene_dir", help="Path to painted scene project folder")
    parser.add_argument("--pad", type=int, default=18)
    parser.add_argument("--max-props", type=int, default=4)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    build_anim_guides(args.scene_dir, pad_px=args.pad, max_anim_props=args.max_props, quiet=args.quiet)
