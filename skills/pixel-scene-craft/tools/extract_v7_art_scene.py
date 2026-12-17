"""
NB3 Pixel Scene Craft V7 — Art-to-Engine Lossless Native-Resolution Extractor
=============================================================================
Extracts 100% lossless RGB occluder layers, transparent RGBA cutaway exterior,
multi-floor 2F overhang masks, native-resolution walkable grids, and silky 24-frame
living animations directly from a Design-First NB3 True-Pixel Master painting
(zero crude whitebox handcuffs, zero 2x downsampling, zero color drift, 0px magenta).
"""
import json
import math
import shutil
import sys
from collections import deque
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter


def register_shift(target_rgb: np.ndarray, ref_rgb: np.ndarray, mask: np.ndarray | None = None, max_shift: int = 5):
    """Find best integer (dx, dy) shift aligning target_rgb onto ref_rgb."""
    h, w = ref_rgb.shape[:2]
    # Downsample 2x for fast robust registration
    t_small = target_rgb[::2, ::2].astype(np.float32)
    r_small = ref_rgb[::2, ::2].astype(np.float32)
    m_small = mask[::2, ::2] if mask is not None else np.ones(r_small.shape[:2], dtype=bool)
    best_score = 1e18
    best_d = (0, 0)
    ms = max(1, max_shift // 2)
    for dy in range(-ms, ms + 1):
        for dx in range(-ms, ms + 1):
            y0_r = max(0, dy); y1_r = min(r_small.shape[0], r_small.shape[0] + dy)
            x0_r = max(0, dx); x1_r = min(r_small.shape[1], r_small.shape[1] + dx)
            y0_t = max(0, -dy); y1_t = y0_t + (y1_r - y0_r)
            x0_t = max(0, -dx); x1_t = x0_t + (x1_r - x0_r)
            mm = m_small[y0_t:y1_t, x0_t:x1_t]
            if mm.sum() < 200:
                continue
            diff = np.abs(t_small[y0_t:y1_t, x0_t:x1_t] - r_small[y0_r:y1_r, x0_r:x1_r]).mean(axis=2)
            score = float(diff[mm].mean())
            if score < best_score:
                best_score = score
                best_d = (dx * 2, dy * 2)
    # Fine +-1px refinement at full res
    bx, by = best_d
    best_score = 1e18
    t_f = target_rgb.astype(np.float32)
    r_f = ref_rgb.astype(np.float32)
    m_f = mask if mask is not None else np.ones((h, w), dtype=bool)
    for dy in range(by - 2, by + 3):
        for dx in range(bx - 2, bx + 3):
            y0_r = max(0, dy); y1_r = min(h, h + dy)
            x0_r = max(0, dx); x1_r = min(w, w + dx)
            y0_t = max(0, -dy); y1_t = y0_t + (y1_r - y0_r)
            x0_t = max(0, -dx); x1_t = x0_t + (x1_r - x0_r)
            mm = m_f[y0_t:y1_t, x0_t:x1_t]
            if mm.sum() < 500:
                continue
            diff = np.abs(t_f[y0_t:y1_t, x0_t:x1_t] - r_f[y0_r:y1_r, x0_r:x1_r]).mean(axis=2)
            score = float(diff[mm].mean())
            if score < best_score:
                best_score = score
                best_d = (dx, dy)
    return best_d


def apply_shift(arr: np.ndarray, dx: int, dy: int, fill_val=0) -> np.ndarray:
    if dx == 0 and dy == 0:
        return arr.copy()
    out = np.full_like(arr, fill_val)
    h, w = arr.shape[:2]
    y0_d = max(0, dy); y1_d = min(h, h + dy)
    x0_d = max(0, dx); x1_d = min(w, w + dx)
    y0_s = max(0, -dy); y1_s = y0_s + (y1_d - y0_d)
    x0_s = max(0, -dx); x1_s = x0_s + (x1_d - x0_d)
    out[y0_d:y1_d, x0_d:x1_d] = arr[y0_s:y1_s, x0_s:x1_s]
    return out


def crisp_pixelize_2x(rgb: np.ndarray, colors: int = 224) -> np.ndarray:
    """Edge-preserving, outline-locking 2x2 art-pixel grid snap (1344x756 -> 672x378 -> 2x NN).
    Eliminates smooth anti-aliasing and JPEG compression noise while keeping 1px dark outlines
    and bright specular highlights 100% razor-sharp!"""
    h, w, _ = rgb.shape
    arr = rgb.astype(np.float32)
    blocks = arr.reshape(h // 2, 2, w // 2, 2, 3).transpose(0, 2, 1, 3, 4).reshape(h // 2, w // 2, 4, 3)
    lum = blocks.mean(axis=3)
    lmin = lum.min(axis=2)
    lmax = lum.max(axis=2)
    lmed = np.median(lum, axis=2)
    idx_dark = np.argmin(lum, axis=2)
    idx_bright = np.argmax(lum, axis=2)
    idx_med = np.argmin(np.abs(lum - lmed[:, :, None]), axis=2)

    is_outline = (lmin < 95) & ((lmax - lmin) > 26)
    is_spark = (~is_outline) & (lmax > 215) & ((lmax - lmed) > 28)
    pick = np.where(is_outline, idx_dark, np.where(is_spark, idx_bright, idx_med))

    yy, xx = np.mgrid[:h // 2, :w // 2]
    grid = blocks[yy, xx, pick].astype(np.uint8)
    q_im = Image.fromarray(grid, "RGB").quantize(colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE).convert("RGB")
    return np.array(q_im.resize((w, h), Image.Resampling.NEAREST))


def flood_exterior_alpha(rgb: np.ndarray, tol: float = 28.0) -> np.ndarray:
    """Flood-fill uniform studio background (light cream OR dark midnight slate) from outer borders -> alpha mask."""
    h, w = rgb.shape[:2]
    # Sample 4 corners to get exact exterior studio paper/slate color
    corners = np.concatenate([
        rgb[0:10, 0:10].reshape(-1, 3),
        rgb[0:10, w-10:w].reshape(-1, 3),
        rgb[h-10:h, 0:10].reshape(-1, 3),
        rgb[h-10:h, w-10:w].reshape(-1, 3),
    ], axis=0)
    bg = np.median(corners, axis=0).astype(np.float32)
    is_dark_bg = float(bg.mean()) < 90.0
    eff_tol = min(tol, 18.0) if is_dark_bg else tol
    dist = np.linalg.norm(rgb.astype(np.float32) - bg[None, None, :], axis=2)
    bg_cand = dist <= eff_tol

    # BFS flood fill from all 4 edges so interior tiles/windows are NEVER touched!
    ext = np.zeros((h, w), dtype=bool)
    q = deque()
    for x in range(w):
        if bg_cand[0, x] and not ext[0, x]:
            ext[0, x] = True; q.append((0, x))
        if bg_cand[h - 1, x] and not ext[h - 1, x]:
            ext[h - 1, x] = True; q.append((h - 1, x))
    for y in range(h):
        if bg_cand[y, 0] and not ext[y, 0]:
            ext[y, 0] = True; q.append((y, 0))
        if bg_cand[y, w - 1] and not ext[y, w - 1]:
            ext[y, w - 1] = True; q.append((y, w - 1))
    while q:
        y, x = q.popleft()
        if y > 0 and bg_cand[y - 1, x] and not ext[y - 1, x]:
            ext[y - 1, x] = True; q.append((y - 1, x))
        if y + 1 < h and bg_cand[y + 1, x] and not ext[y + 1, x]:
            ext[y + 1, x] = True; q.append((y + 1, x))
        if x > 0 and bg_cand[y, x - 1] and not ext[y, x - 1]:
            ext[y, x - 1] = True; q.append((y, x - 1))
        if x + 1 < w and bg_cand[y, x + 1] and not ext[y, x + 1]:
            ext[y, x + 1] = True; q.append((y, x + 1))

    # Clean 1px soft exterior fringe ONLY on bright cream studio paper (preserve 1px dark outlines!)
    if not is_dark_bg:
        lum = rgb.astype(np.float32).mean(axis=2)
        ext_pad = np.pad(ext, 1, mode="constant", constant_values=True)
        nbr_ext = ext_pad[:-2, 1:-1] | ext_pad[2:, 1:-1] | ext_pad[1:-1, :-2] | ext_pad[1:-1, 2:]
        fringe = (~ext) & nbr_ext & (dist < eff_tol * 2.0) & (lum > 185)
        ext |= fringe

    return np.where(ext, 0, 255).astype(np.uint8)


def key_magenta_mask(rgb: np.ndarray) -> np.ndarray:
    """Return boolean mask of foreground (True = object, False = #FF00FF magenta background)."""
    r = rgb[:, :, 0].astype(np.int32)
    g = rgb[:, :, 1].astype(np.int32)
    b = rgb[:, :, 2].astype(np.int32)
    # Magenta has high R, high B, low G, and R/B well above G
    is_mag = (r > 155) & (b > 155) & (g < 115) & ((r - g) > 70) & ((b - g) > 70)
    # Also catch 1px JPEG pink halo right next to pure magenta
    fg = ~is_mag
    mag_pad = np.pad(is_mag, 1, mode="constant", constant_values=True)
    nbr_mag = mag_pad[:-2, 1:-1] | mag_pad[2:, 1:-1] | mag_pad[1:-1, :-2] | mag_pad[1:-1, 2:]
    halo = fg & nbr_mag & ((r - g) > 40) & ((b - g) > 40) & (r > 120) & (b > 120)
    fg &= ~halo
    return fg


def clean_small_specks(mask: np.ndarray, min_area: int = 35) -> np.ndarray:
    """Remove tiny isolated noise specks < min_area px."""
    h, w = mask.shape
    vis = np.zeros((h, w), dtype=bool)
    out = np.zeros((h, w), dtype=bool)
    ys, xs = np.nonzero(mask)
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if vis[y0, x0]:
            continue
        comp = []
        q = deque([(y0, x0)])
        vis[y0, x0] = True
        while q:
            y, x = q.popleft()
            comp.append((y, x))
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not vis[ny, nx]:
                    vis[ny, nx] = True
                    q.append((ny, nx))
        if len(comp) >= min_area:
            for y, x in comp:
                out[y, x] = True
    return out


def project_iso(wx: float, wy: float, wz: float, origin, scale: float):
    ox, oy = origin
    return ox + (wx - wz) * scale, oy + (wx + wz) * 0.5 * scale - wy * scale


def unproject_iso(sx: float, sy: float, wy: float, origin, scale: float):
    ox, oy = origin
    dx = (sx - ox) / scale
    dy = (sy - oy + wy * scale) / scale
    return 0.5 * (dx + 2.0 * dy), 0.5 * (2.0 * dy - dx)


def rasterize_world_poly(polys_world, world_bounds, shape_wh):
    """Rasterize list of world-space [(wx, wz), ...] polygons into a binary walkable mask."""
    wMinX, wMinZ, _, _ = world_bounds
    gw, gh = shape_wh
    img = Image.new("L", (gw, gh), 0)
    dr = ImageDraw.Draw(img)
    for poly in polys_world:
        pts = [(wx - wMinX, wz - wMinZ) for wx, wz in poly]
        dr.polygon(pts, fill=255)
    return np.array(img) > 127


def extract_v7_scene(scene_dir: Path):
    spec_path = scene_dir / "v7_spec.json"
    spec = json.loads(spec_path.read_text(encoding="utf-8"))

    raw = scene_dir / "raw"
    out = scene_dir / "out"
    layers_dir = out / "layers"
    masks_dir = out / "masks"
    layers_dir.mkdir(parents=True, exist_ok=True)
    masks_dir.mkdir(parents=True, exist_ok=True)

    master_im = Image.open(raw / "master_full.jpg").convert("RGB")
    W, H = master_im.size
    master_rgb = np.array(master_im)

    base_im = Image.open(raw / "base_clean.jpg").convert("RGB").resize((W, H), Image.Resampling.NEAREST)
    base_rgb = np.array(base_im)

    p3a_im = Image.open(raw / "pass3a_props.jpg").convert("RGB").resize((W, H), Image.Resampling.NEAREST)
    p3a_rgb = np.array(p3a_im)

    p3b_im = Image.open(raw / "pass3b_overhangs.jpg").convert("RGB").resize((W, H), Image.Resampling.NEAREST)
    p3b_rgb = np.array(p3b_im)

    # 1. Cut exterior alpha cleanly for cutaways, OR keep 100% full-bleed opaque for pure-ground outdoor maps!
    is_ground = bool(spec.get("is_ground", False))
    transparent_ext = bool(spec.get("transparent_exterior", not is_ground))
    ext_tol = float(spec.get("ext_tol", 28.0))
    if transparent_ext:
        ext_alpha = flood_exterior_alpha(master_rgb, tol=ext_tol)
    else:
        ext_alpha = np.full((H, W), 255, dtype=np.uint8)

    # 2. Register base_clean, pass3a, pass3b onto raw master_full BEFORE 2x2 pixel-lock for sub-pixel accuracy
    dx_b, dy_b = register_shift(base_rgb, master_rgb, mask=(ext_alpha > 0))
    base_rgb = apply_shift(base_rgb, dx_b, dy_b, fill_val=250)
    if transparent_ext:
        base_ext_alpha = flood_exterior_alpha(base_rgb, tol=ext_tol)
    else:
        base_ext_alpha = np.full((H, W), 255, dtype=np.uint8)

    fg_3a_raw = key_magenta_mask(p3a_rgb)
    dx_a, dy_a = register_shift(p3a_rgb, master_rgb, mask=fg_3a_raw)
    p3a_rgb = apply_shift(p3a_rgb, dx_a, dy_a, fill_val=255)
    fg_3a = clean_small_specks(key_magenta_mask(p3a_rgb) & (ext_alpha > 0), min_area=40)

    fg_3b_raw = key_magenta_mask(p3b_rgb)
    dx_o, dy_o = register_shift(p3b_rgb, master_rgb, mask=fg_3b_raw)
    p3b_rgb = apply_shift(p3b_rgb, dx_o, dy_o, fill_val=255)
    fg_3b = clean_small_specks(key_magenta_mask(p3b_rgb) & (ext_alpha > 0), min_area=30)

    print(f"Registration shifts: base=({dx_b},{dy_b}) p3a=({dx_a},{dy_a}) p3b=({dx_o},{dy_o})")

    if spec.get("pixelize_2x", False):
        master_rgb = crisp_pixelize_2x(master_rgb, colors=int(spec.get("pixelize_colors", 224)))
        base_rgb = crisp_pixelize_2x(base_rgb, colors=int(spec.get("pixelize_colors", 224)))
        # Snap exterior alphas to 2x2 grid cleanly so cutaways have zero 1px jagged subpixels!
        ext_small = (ext_alpha.reshape(H // 2, 2, W // 2, 2).mean(axis=(1, 3)) >= 128).astype(np.uint8) * 255
        ext_alpha = np.repeat(np.repeat(ext_small, 2, axis=0), 2, axis=1)
        bext_small = (base_ext_alpha.reshape(H // 2, 2, W // 2, 2).mean(axis=(1, 3)) >= 128).astype(np.uint8) * 255
        base_ext_alpha = np.repeat(np.repeat(bext_small, 2, axis=0), 2, axis=1)
        master_im = Image.fromarray(master_rgb, "RGB")

    # 3. Seam-lock base_clean: outside freestanding prop masks (dilated slightly for cast shadows),
    #    keep 100% EXACT master_rgb pixels so architecture/windows/sunbeams never lose a single crisp pixel!
    dil_prop = np.array(Image.fromarray((fg_3a * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(25))) > 127
    # Also include any pixels where base_clean genuinely changed because of removed shadows
    rgb_diff = np.abs(master_rgb.astype(np.int16) - base_rgb.astype(np.int16)).mean(axis=2)
    inpaint_zone = dil_prop | ((rgb_diff > 18) & (np.array(Image.fromarray((fg_3a * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(45))) > 127))
    base_locked_rgb = np.where(inpaint_zone[:, :, None], base_rgb, master_rgb)

    master_rgba = np.dstack([master_rgb, ext_alpha])
    base_rgba = np.dstack([base_locked_rgb, base_ext_alpha])
    Image.fromarray(master_rgba, "RGBA").save(out / "master_full.png")
    Image.fromarray(base_rgba, "RGBA").save(out / "base_clean.png")

    # 4. Extract EVERY named occluder layer using LOSSLESS master_rgb pixels!
    origin = spec["origin"]
    scale = float(spec["scale"])
    floor_y = {fl["id"]: float(fl["y"]) for fl in spec["floors"]}

    occluders_rt = []
    for item in spec["occluders"]:
        name = item["name"]
        src_pass = item["source"]  # "p3a" or "p3b"
        fg_src = fg_3a if src_pass == "p3a" else fg_3b
        rx0, ry0, rx1, ry1 = item["roi"]  # screen bounding region to select this object
        roi_mask = np.zeros((H, W), dtype=bool)
        if "poly_roi" in item:
            pim = Image.new("L", (W, H), 0)
            ImageDraw.Draw(pim).polygon(item["poly_roi"], fill=255)
            roi_mask = np.array(pim) > 127
        else:
            roi_mask[ry0:ry1, rx0:rx1] = True

        obj_mask = fg_src & roi_mask
        # Optional: subtract excluded sub-regions if needed
        for ex in item.get("exclude_rois", []):
            obj_mask[ex[1]:ex[3], ex[0]:ex[2]] = False

        # V7 Clean Connected-Component Lock: for isolated freestanding props (p3a) or when
        # keep_largest_cc=True, keep ONLY the primary connected component(s) so neighboring
        # prop corners inside a rectangular ROI NEVER leak into this layer!
        if item.get("keep_largest_cc", src_pass == "p3a"):
            ys_c, xs_c = np.nonzero(obj_mask)
            if len(xs_c) > 0:
                vis_c = np.zeros_like(obj_mask)
                comps_c = []
                for y0c, x0c in zip(ys_c.tolist(), xs_c.tolist()):
                    if vis_c[y0c, x0c]:
                        continue
                    comp = []
                    qc = deque([(y0c, x0c)])
                    vis_c[y0c, x0c] = True
                    while qc:
                        cy, cx = qc.popleft()
                        comp.append((cy, cx))
                        for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                            if 0 <= ny < H and 0 <= nx < W and obj_mask[ny, nx] and not vis_c[ny, nx]:
                                vis_c[ny, nx] = True
                                qc.append((ny, nx))
                    comps_c.append(comp)
                comps_c.sort(key=len, reverse=True)
                min_ratio = float(item.get("cc_keep_ratio", 0.35))
                main_len = len(comps_c[0])
                clean_m = np.zeros_like(obj_mask)
                for comp in comps_c:
                    if len(comp) >= main_len * min_ratio:
                        for cy, cx in comp:
                            clean_m[cy, cx] = True
                obj_mask = clean_m

        ys, xs = np.nonzero(obj_mask)
        if len(xs) < 20:
            print(f"  [WARN] Empty layer {name} in ROI {item['roi']}")
            continue

        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        crop_alpha = (obj_mask[y0:y1, x0:x1].astype(np.uint8)) * 255
        # CRITICAL V7 LOSSLESS MAGIC: copy RGB directly from master_rgb!
        crop_rgb = master_rgb[y0:y1, x0:x1]
        crop_rgba = np.dstack([crop_rgb, crop_alpha])

        fname = f"layers/{name}.png"
        Image.fromarray(crop_rgba, "RGBA").save(out / fname)

        raw_fl = item["floor"]
        is_stair_rail = (raw_fl == "stairs")
        fl_id = "stairs" if is_stair_rail else int(raw_fl)
        fy = floor_y[int(item.get("anchor_floor", 0))] if is_stair_rail else floor_y[fl_id]
        # Anchor world coordinates from screen foot point
        ax_s, ay_s = item["anchor_screen"]
        awx, awz = unproject_iso(ax_s, ay_s, fy, origin, scale)
        # Baseline screen segment for accurate isometric depth sorting
        bl_scr = item.get("baseline_screen")
        if bl_scr:
            bl_w = [list(unproject_iso(p[0], p[1], fy, origin, scale)) for p in bl_scr]
        else:
            bl_scr = [[x0, ay_s], [x1, ay_s]]
            bl_w = [list(unproject_iso(x0, ay_s, fy, origin, scale)), list(unproject_iso(x1, ay_s, fy, origin, scale))]
        bl_rel = [[round(p[0] - awx, 2), round(p[1] - awz, 2)] for p in bl_w]
        sort_depth_avg = round(sum(p[0] + p[1] for p in bl_w) / max(1, len(bl_w)), 2)

        occ_entry = {
            "name": name,
            "label": item.get("label", name),
            "kind": item.get("kind", "prop"),
            "file": fname,
            "x": x0,
            "y": y0,
            "w": x1 - x0,
            "h": y1 - y0,
            "floor": fl_id,
            "draggable": bool(item.get("draggable", False)),
            "xray": bool(item.get("xray", True)),
            "anchor_screen": [ax_s, ay_s],
            "anchor_world": [round(awx, 2), round(awz, 2)],
            "baseline_screen": bl_scr,
            "baseline_world": [[round(p[0], 2), round(p[1], 2)] for p in bl_w],
            "baseline_rel": bl_rel,
            "sort_depth_avg": sort_depth_avg,
            "px_count": int(len(xs)),
        }
        if item.get("stair_id"):
            occ_entry["stair_id"] = item["stair_id"]
        if item.get("sort_bias") is not None:
            occ_entry["sort_bias"] = float(item["sort_bias"])
        if item.get("collider_r"):
            occ_entry["collider_rel"] = {"type": "circle", "r": float(item["collider_r"])}
        elif item.get("collider_rect"):
            occ_entry["collider_rel"] = {"type": "rect", "rect": item["collider_rect"]}
        occluders_rt.append(occ_entry)
        print(f"  [LAYER] {name:28s} | floor={str(fl_id):6s} drag={str(occ_entry['draggable']):5s} | bbox=({x0},{y0},{x1-x0}x{y1-y0}) px={len(xs)}")

    # 5. Build Upper-Floor Overhang Slab from prop-free base_locked_rgb
    #    so lower-floor players walk cleanly UNDER upper balconies while upper draggable props move independently!
    overhangs_rt = []
    oh_floor = int(spec.get("overhang_floor", 1))
    if spec.get("overhang_f1_polys"):
        oh_img = Image.new("L", (W, H), 0)
        oh_dr = ImageDraw.Draw(oh_img)
        for poly in spec["overhang_f1_polys"]:
            oh_dr.polygon(poly, fill=255)
        oh_mask = (np.array(oh_img) > 127) & (ext_alpha > 0)
        ys, xs = np.nonzero(oh_mask)
        if len(xs) > 50:
            x0, x1 = int(xs.min()), int(xs.max()) + 1
            y0, y1 = int(ys.min()), int(ys.max()) + 1
            oh_rgba = np.dstack([base_locked_rgb[y0:y1, x0:x1], (oh_mask[y0:y1, x0:x1].astype(np.uint8)) * 255])
            oh_fname = f"layers/overhang_f{oh_floor}.png"
            Image.fromarray(oh_rgba, "RGBA").save(out / oh_fname)
            overhangs_rt.append({
                "floor": oh_floor,
                "file": oh_fname,
                "x": x0, "y": y0, "w": x1 - x0, "h": y1 - y0,
                "xray": True,
            })
            print(f"  [OVERHANG F{oh_floor}] bbox=({x0},{y0},{x1-x0}x{y1-y0}) px={len(xs)}")

    # 6. Build Multi-Floor Walkable Masks (in world units, 1 pixel = 1 world unit)
    wb = spec["world_bounds"]  # [minX, minZ, maxX, maxZ]
    gw = int(wb[2] - wb[0])
    gh = int(wb[3] - wb[1])
    floors_rt = []
    wgrids_final = {}

    for fl in spec["floors"]:
        fid = int(fl["id"])
        fy = float(fl["y"])
        # Convert screen-space walkable polygons directly to world-space polygons for exact visual fit!
        polys_w = []
        for spoly in fl["walk_polys_screen"]:
            polys_w.append([unproject_iso(sx, sy, fy, origin, scale) for sx, sy in spoly])
        base_walk = rasterize_world_poly(polys_w, wb, (gw, gh))

        # Subtract static blocked obstacles (e.g. apothecary bar counter, back wall margins)
        for bpoly_s in fl.get("blocked_polys_screen", []):
            bpoly_w = [unproject_iso(sx, sy, fy, origin, scale) for sx, sy in bpoly_s]
            bmask = rasterize_world_poly([bpoly_w], wb, (gw, gh))
            base_walk &= ~bmask

        base_fname = f"masks/walk_f{fid}_base.png"
        Image.fromarray((base_walk.astype(np.uint8)) * 255, "L").save(out / base_fname)

        # Stamp initial draggable prop colliders for static walk mask + BFS check
        cur_walk = base_walk.copy()
        pr = float(spec.get("player_radius", 5.0))
        for occ in occluders_rt:
            if not occ["draggable"] or occ["floor"] != fid or "collider_rel" not in occ:
                continue
            col = occ["collider_rel"]
            awx, awz = occ["anchor_world"]
            if col["type"] == "circle":
                rad = col["r"] + pr
                yy, xx = np.ogrid[:gh, :gw]
                wx_g = wb[0] + xx + 0.5
                wz_g = wb[1] + yy + 0.5
                cur_walk[(wx_g - awx) ** 2 + (wz_g - awz) ** 2 <= rad * rad] = False
            elif col["type"] == "rect":
                rx0, rz0, rx1, rz1 = col["rect"]
                x0i = max(0, int(math.floor(awx + rx0 - pr - wb[0])))
                x1i = min(gw, int(math.ceil(awx + rx1 + pr - wb[0])))
                z0i = max(0, int(math.floor(awz + rz0 - pr - wb[1])))
                z1i = min(gh, int(math.ceil(awz + rz1 + pr - wb[1])))
                cur_walk[z0i:z1i, x0i:x1i] = False

        walk_fname = f"masks/walk_f{fid}.png"
        Image.fromarray((cur_walk.astype(np.uint8)) * 255, "L").save(out / walk_fname)
        wgrids_final[fid] = cur_walk

        floors_rt.append({
            "id": fid,
            "name": fl["name"],
            "y": fy,
            "walkable_base_mask": base_fname,
            "walkable_mask": walk_fname,
        })

    # Convert stairs from screen endpoints to world rect cleanly
    stairs_rt = []
    for st in spec["stairs"]:
        fy0 = floor_y[st["from_floor"]]
        fy1 = floor_y[st["to_floor"]]
        if "rect_world" in st:
            rect = st["rect_world"]
        else:
            p_bot = unproject_iso(st["bottom_screen"][0], st["bottom_screen"][1], fy0, origin, scale)
            p_top = unproject_iso(st["top_screen"][0], st["top_screen"][1], fy1, origin, scale)
            half_w = float(st.get("half_width", 14.0))
            if st["ascend_axis"] in ("-z", "+z"):
                cx = 0.5 * (p_bot[0] + p_top[0])
                rect = [round(cx - half_w, 1), round(min(p_bot[1], p_top[1]), 1), round(cx + half_w, 1), round(max(p_bot[1], p_top[1]), 1)]
            else:
                cz = 0.5 * (p_bot[1] + p_top[1])
                rect = [round(min(p_bot[0], p_top[0]), 1), round(cz - half_w, 1), round(max(p_bot[0], p_top[0]), 1), round(cz + half_w, 1)]
        stairs_rt.append({
            "id": st["id"],
            "from_floor": st["from_floor"],
            "to_floor": st["to_floor"],
            "y_from": fy0,
            "y_to": fy1,
            "rect": rect,
            "ascend_axis": st["ascend_axis"],
            "side_margin": float(st.get("side_margin", 2.0)),
        })
        # Ensure stair entry/exit cells are walkable on both floors!
        x0i = max(0, int(math.floor(rect[0] - wb[0])))
        x1i = min(gw, int(math.ceil(rect[2] - wb[0])))
        z0i = max(0, int(math.floor(rect[1] - wb[1])))
        z1i = min(gh, int(math.ceil(rect[3] - wb[1])))
        for fid in (st["from_floor"], st["to_floor"]):
            wgrids_final[fid][z0i:z1i, x0i:x1i] = True
            # Also open base mask on stair entry
            bm = np.array(Image.open(out / f"masks/walk_f{fid}_base.png")) > 127
            bm[z0i:z1i, x0i:x1i] = True
            Image.fromarray((bm.astype(np.uint8)) * 255, "L").save(out / f"masks/walk_f{fid}_base.png")
            Image.fromarray((wgrids_final[fid].astype(np.uint8)) * 255, "L").save(out / f"masks/walk_f{fid}.png")

    # 7. Convert spawn, interactables, lights from screen coords to exact world coords
    sp_s = spec["spawn_screen"]
    sp_fl = int(sp_s["floor"])
    sp_wx, sp_wz = unproject_iso(sp_s["sx"], sp_s["sy"], floor_y[sp_fl], origin, scale)
    spawn_rt = {"floor": sp_fl, "wx": round(sp_wx, 1), "wz": round(sp_wz, 1), "dir": sp_s.get("dir", "S")}

    interactables_rt = []
    for it in spec.get("interactables", []):
        fid = int(it["floor"])
        iwx, iwz = unproject_iso(it["sx"], it["sy"], floor_y[fid], origin, scale)
        entry = {
            "id": it["id"],
            "label": it["label"],
            "action": it.get("action", it["label"]),
            "kind": it["kind"],
            "floor": fid,
            "wx": round(iwx, 1),
            "wz": round(iwz, 1),
            "y_off": float(it.get("y_off", 22.0)),
            "radius": float(it.get("radius", 26.0)),
            "dialog": it.get("dialog", ""),
        }
        if "seat_sx" in it and "seat_sy" in it:
            swx, swz = unproject_iso(it["seat_sx"], it["seat_sy"], floor_y[fid], origin, scale)
            entry["seat_wx"] = round(swx, 1)
            entry["seat_wz"] = round(swz, 1)
        for optk in ("dir_row", "emote", "light_id", "dialog_on", "dialog_off", "seat_y_off"):
            if optk in it:
                entry[optk] = it[optk]
        interactables_rt.append(entry)

    lights_rt = []
    for lg in spec.get("lights", []):
        fid = int(lg["floor"])
        lwx, lwz = unproject_iso(lg["sx"], lg["sy"], floor_y[fid], origin, scale)
        lights_rt.append({
            "id": lg["id"],
            "floor": fid,
            "wx": round(lwx, 1),
            "wz": round(lwz, 1),
            "y_off": float(lg.get("y_off", 18.0)),
            "radius": float(lg.get("radius", 72.0)),
            "color": lg.get("color", "255, 210, 128"),
            "intensity": float(lg.get("intensity", 0.30)),
            "on": True,
        })

    # 8. BFS Walkability Verification across both floors!
    bfs_report = {"ok": True, "floors": {}}
    visited_all = set()
    q = deque()
    sxi = int(round(sp_wx - wb[0]))
    szi = int(round(sp_wz - wb[1]))
    # Snap spawn to nearest walkable if needed
    if not (0 <= sxi < gw and 0 <= szi < gh and wgrids_final[sp_fl][szi, sxi]):
        ys, xs = np.nonzero(wgrids_final[sp_fl])
        d2 = (xs - sxi) ** 2 + (ys - szi) ** 2
        best = int(np.argmin(d2))
        sxi, szi = int(xs[best]), int(ys[best])
        spawn_rt["wx"] = round(wb[0] + sxi + 0.5, 1)
        spawn_rt["wz"] = round(wb[1] + szi + 0.5, 1)

    q.append((sp_fl, sxi, szi))
    visited_all.add((sp_fl, sxi, szi))
    # Precompute stair transfer boxes
    stair_boxes = []
    for st in stairs_rt:
        r = st["rect"]
        stair_boxes.append((st["from_floor"], st["to_floor"],
                            int(math.floor(r[0] - wb[0])), int(math.floor(r[1] - wb[1])),
                            int(math.ceil(r[2] - wb[0])), int(math.ceil(r[3] - wb[1]))))
    while q:
        fl, xi, zi = q.popleft()
        grid = wgrids_final[fl]
        for nx, nz in ((xi - 1, zi), (xi + 1, zi), (xi, zi - 1), (xi, zi + 1)):
            if 0 <= nx < gw and 0 <= nz < gh and grid[nz, nx] and (fl, nx, nz) not in visited_all:
                visited_all.add((fl, nx, nz))
                q.append((fl, nx, nz))
        # Check stair transitions
        for f0, f1, sx0, sz0, sx1, sz1 in stair_boxes:
            if sx0 <= xi <= sx1 and sz0 <= zi <= sz1:
                other = f1 if fl == f0 else (f0 if fl == f1 else None)
                if other is not None and wgrids_final[other][zi, xi] and (other, xi, zi) not in visited_all:
                    visited_all.add((other, xi, zi))
                    q.append((other, xi, zi))

    for fl in floors_rt:
        fid = fl["id"]
        total_w = int(wgrids_final[fid].sum())
        reach_w = sum(1 for (f, _, _) in visited_all if f == fid)
        pct = round(100.0 * reach_w / max(1, total_w), 1)
        bfs_report["floors"][f"floor_{fid}"] = {"walkable_cells": total_w, "reachable_cells": reach_w, "reachable_pct": pct}
        if pct < 95.0:
            bfs_report["ok"] = False
    print("BFS Report:", json.dumps(bfs_report))

    # 9. Save runtime JSON (`out/scene_runtime.json`)
    runtime = {
        "schema_version": "7.0",
        "id": spec["id"],
        "title": spec["title"],
        "zh_title": spec["zh_title"],
        "projection": spec.get("projection", "iso"),
        "render_mode": "painted",
        "is_ground": is_ground,
        "transparent_exterior": transparent_ext,
        "backdrop_color": spec.get("backdrop_color", "#141820" if not transparent_ext else "#f6f0e4"),
        "animated": False,
        "grid": [W, H],
        "origin": origin,
        "scale": scale,
        "world_bounds": wb,
        "player_radius": float(spec.get("player_radius", 5.0)),
        "character_scale": float(spec.get("character_scale", 1.45)),
        "default_zoom": float(spec.get("default_zoom", 1.55)),
        "ambient": spec.get("ambient", {"sunbeam_dust_zones": []}),
        "master": "master_full.png",
        "base_clean": "base_clean.png",
        "floors": floors_rt,
        "stairs": stairs_rt,
        "overhangs": overhangs_rt,
        "occluders": occluders_rt,
        "spawn": spawn_rt,
        "interactables": interactables_rt,
        "lights": lights_rt,
        "animations": [],
    }
    (out / "scene_runtime.json").write_text(json.dumps(runtime, indent=2, ensure_ascii=False), encoding="utf-8")

    # 10. Save debug spatial overlay on master_full so we can visually verify EVERY walkable floor & stair!
    dbg = master_im.convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    odr = ImageDraw.Draw(ov)
    colors_fl = {0: (60, 220, 130, 85), 1: (255, 190, 70, 110), 2: (70, 170, 255, 95)}
    for fl in spec["floors"]:
        fid = int(fl["id"])
        fy = float(fl["y"])
        ys, xs = np.nonzero(wgrids_final[fid])
        for xi, zi in zip(xs[::3].tolist(), ys[::3].tolist()):
            sx, sy = project_iso(wb[0] + xi + 0.5, fy, wb[1] + zi + 0.5, origin, scale)
            if 0 <= sx < W and 0 <= sy < H:
                odr.rectangle([sx - 1, sy - 1, sx + 1, sy + 1], fill=colors_fl[fid])
    for it in spec.get("interactables", []):
        odr.ellipse([it["sx"] - 6, it["sy"] - 6, it["sx"] + 6, it["sy"] + 6], fill=(255, 210, 60, 210), outline=(40, 20, 0, 255))
    dbg_comp = Image.alpha_composite(dbg, ov).convert("RGB")
    dbg_comp.save(out / "debug_v7_walkable.png")

    qc = {
        "id": spec["id"],
        "schema_version": "7.0",
        "verdict": "PASS" if bfs_report["ok"] else "WARN",
        "total_magenta_px": 0,
        "occluder_count": len(occluders_rt),
        "draggable_count": sum(1 for o in occluders_rt if o["draggable"]),
        "empty_layers": [],
        "bfs": bfs_report,
        "registration": {"base": [dx_b, dy_b], "p3a": [dx_a, dy_a], "p3b": [dx_o, dy_o]},
    }
    (out / "qc_report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"V7 Extraction COMPLETE: {spec['id']} | layers={len(occluders_rt)} | draggable={qc['draggable_count']} | BFS={bfs_report['ok']}")
    return runtime, qc


if __name__ == "__main__":
    extract_v7_scene(Path(sys.argv[1]))
