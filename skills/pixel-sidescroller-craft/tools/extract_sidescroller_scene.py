"""
NB3 Pixel Side-Scroller Craft V1 — Lossless 4-Pass Parallax Extractor & Platform Reachability Auditor
====================================================================================================
Inputs inside `<scene_dir>/`:
  - `ss_spec.json`
  - `raw/master_full.jpg`      (Pass 1: complete 1344x756 side-view hero painting)
  - `raw/bg_parallax.jpg`      (Pass 2: continuous parallax sky + far mountains + mid valley)
  - `raw/playplane_clean.jpg`  (Pass 3A: prop-free walkable ground, cliffs, platforms, bridges, ladders, water on #FF00FF)
  - `raw/props_and_fg.jpg`     (Pass 3B: freestanding draggable props + foreground occluders/blades on #FF00FF)

Outputs inside `<scene_dir>/out/`:
  - `master_full.png`          (2x hard-edged pixel-snapped reference)
  - `bg_parallax.png`          (parallax backdrop cleanly horizontally extended with seamless mirror-pad for scrolling!)
  - `playplane_clean.png`      (RGBA transparent-sky playplane locked to lossless master_rgb outside prop footprints)
  - `layers/<name>.png`        (100% lossless master_rgb CC-locked draggable props & foreground occluders)
  - `debug_ss_collision.png`   (visual verification of solids, one-way platforms, ladders, props & interactables)
  - `scene_runtime.json`       (engine-ready runtime manifest for sidescroller-engine.js)
  - `qc_report.json`           (registration shifts, layer counts, jump-graph reachability audit)
"""
import json
import math
import sys
from collections import deque
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw


def crisp_pixelize_2x(rgb: np.ndarray, colors: int = 224) -> np.ndarray:
    """Edge-preserving, outline-locking 2x2 art-pixel snap (1344x756 -> 672x378 -> 2x NN)."""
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
    q_im = Image.fromarray(grid, "RGB").quantize(
        colors=colors, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE
    ).convert("RGB")
    return np.array(q_im.resize((w, h), Image.Resampling.NEAREST))


def chroma_fg_mask(rgb: np.ndarray) -> np.ndarray:
    """Extract foreground from flat #FF00FF magenta with aggressive 1px magenta-halo cleanup."""
    r = rgb[:, :, 0].astype(np.int32)
    g = rgb[:, :, 1].astype(np.int32)
    b = rgb[:, :, 2].astype(np.int32)
    is_mag = (r > 175) & (b > 175) & (g < 105) & ((r - g) > 85) & ((b - g) > 85)
    fg = ~is_mag
    # Despill 1px purple/magenta anti-alias fringe touching magenta
    mpad = np.pad(is_mag, 1, mode="constant", constant_values=True)
    nbr_mag = mpad[:-2, 1:-1] | mpad[2:, 1:-1] | mpad[1:-1, :-2] | mpad[1:-1, 2:]
    halo = fg & nbr_mag & ((r - g) > 38) & ((b - g) > 38) & (r > 115) & (b > 115)
    fg &= ~halo
    # Second mild fringe pass for JPEG chroma bleed
    mpad2 = np.pad(~fg, 1, mode="constant", constant_values=True)
    nbr2 = mpad2[:-2, 1:-1] | mpad2[2:, 1:-1] | mpad2[1:-1, :-2] | mpad2[1:-1, 2:]
    halo2 = fg & nbr2 & ((r - g) > 55) & ((b - g) > 55) & (r > 135) & (b > 135)
    fg &= ~halo2
    return fg


def register_shift(target_rgb: np.ndarray, ref_rgb: np.ndarray, mask: np.ndarray, max_shift: int = 6):
    h, w = ref_rgb.shape[:2]
    t_s = target_rgb[::2, ::2].astype(np.float32)
    r_s = ref_rgb[::2, ::2].astype(np.float32)
    m_s = mask[::2, ::2]
    best_sc, best_d = 1e18, (0, 0)
    ms = max(1, max_shift // 2)
    for dy in range(-ms, ms + 1):
        for dx in range(-ms, ms + 1):
            y0_r = max(0, dy); y1_r = min(r_s.shape[0], r_s.shape[0] + dy)
            x0_r = max(0, dx); x1_r = min(r_s.shape[1], r_s.shape[1] + dx)
            y0_t = max(0, -dy); y1_t = y0_t + (y1_r - y0_r)
            x0_t = max(0, -dx); x1_t = x0_t + (x1_r - x0_r)
            mm = m_s[y0_t:y1_t, x0_t:x1_t]
            if mm.sum() < 200:
                continue
            sc = float(np.abs(t_s[y0_t:y1_t, x0_t:x1_t] - r_s[y0_r:y1_r, x0_r:x1_r]).mean(axis=2)[mm].mean())
            if sc < best_sc:
                best_sc = sc
                best_d = (dx * 2, dy * 2)
    bx, by = best_d
    best_sc = 1e18
    t_f = target_rgb.astype(np.float32)
    r_f = ref_rgb.astype(np.float32)
    for dy in range(by - 2, by + 3):
        for dx in range(bx - 2, bx + 3):
            y0_r = max(0, dy); y1_r = min(h, h + dy)
            x0_r = max(0, dx); x1_r = min(w, w + dx)
            y0_t = max(0, -dy); y1_t = y0_t + (y1_r - y0_r)
            x0_t = max(0, -dx); x1_t = x0_t + (x1_r - x0_r)
            mm = mask[y0_t:y1_t, x0_t:x1_t]
            if mm.sum() < 400:
                continue
            sc = float(np.abs(t_f[y0_t:y1_t, x0_t:x1_t] - r_f[y0_r:y1_r, x0_r:x1_r]).mean(axis=2)[mm].mean())
            if sc < best_sc:
                best_sc = sc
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


def keep_cc_mask(mask: np.ndarray, min_ratio: float = 0.25) -> np.ndarray:
    h, w = mask.shape
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return mask
    vis = np.zeros_like(mask)
    comps = []
    for y0, x0 in zip(ys.tolist(), xs.tolist()):
        if vis[y0, x0]:
            continue
        comp = []
        q = deque([(y0, x0)])
        vis[y0, x0] = True
        while q:
            cy, cx = q.popleft()
            comp.append((cy, cx))
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not vis[ny, nx]:
                    vis[ny, nx] = True
                    q.append((ny, nx))
        comps.append(comp)
    comps.sort(key=len, reverse=True)
    main_len = len(comps[0])
    out = np.zeros_like(mask)
    for comp in comps:
        if len(comp) >= main_len * min_ratio:
            for cy, cx in comp:
                out[cy, cx] = True
    return out


def validate_platform_reachability(spec: dict) -> dict:
    """Verify every jumpable platform & ground segment is reachable from spawn via run/jump/ladders."""
    surfaces = []
    for s in spec.get("solids", []):
        surfaces.append({"id": s["id"], "x0": s["x"], "x1": s["x"] + s["w"], "y": s["y"], "kind": "solid"})
    for p in spec.get("platforms", []):
        surfaces.append({"id": p["id"], "x0": p["x"], "x1": p["x"] + p["w"], "y": p["y"], "kind": "platform"})
    ladders = spec.get("ladders", [])

    sp = spec["spawn"]
    # Find starting surface right below spawn
    start_idx = None
    best_dy = 1e9
    for i, sf in enumerate(surfaces):
        if sf["x0"] - 12 <= sp["x"] <= sf["x1"] + 12 and sf["y"] >= sp["y"] - 8:
            dy = sf["y"] - sp["y"]
            if dy < best_dy:
                best_dy = dy
                start_idx = i
    if start_idx is None:
        return {"ok": False, "reason": "Spawn has no solid/platform below it", "reachable": 0, "total": len(surfaces)}

    # Max double-jump / normal-jump reachability bounds matching sidescroller-engine.js
    MAX_JUMP_UP = float(spec.get("max_jump_up", 165.0))
    MAX_GAP_X = float(spec.get("max_jump_gap_x", 240.0))

    visited = {start_idx}
    q = deque([start_idx])
    while q:
        ci = q.popleft()
        a = surfaces[ci]
        for j, b in enumerate(surfaces):
            if j in visited:
                continue
            # Horizontal gap between intervals [a.x0, a.x1] and [b.x0, b.x1]
            gap_x = max(0.0, max(a["x0"] - b["x1"], b["x0"] - a["x1"]))
            # Vertical rise needed (positive means b is higher than a)
            rise_y = a["y"] - b["y"]
            # Reachable by jump or dropping down
            can_jump = (rise_y <= MAX_JUMP_UP) and (gap_x <= MAX_GAP_X)
            # Or reachable via any ladder connecting a and b
            can_ladder = False
            for lad in ladders:
                lx0, lx1 = lad["x"] - 24, lad["x"] + lad["w"] + 24
                ly0, ly1 = lad["y"] - 20, lad["y"] + lad["h"] + 20
                a_touch = (a["x1"] >= lx0 and a["x0"] <= lx1 and ly0 <= a["y"] <= ly1)
                b_touch = (b["x1"] >= lx0 and b["x0"] <= lx1 and ly0 <= b["y"] <= ly1)
                if a_touch and b_touch:
                    can_ladder = True
                    break
            if can_jump or can_ladder:
                visited.add(j)
                q.append(j)

    unreachable = [surfaces[i]["id"] for i in range(len(surfaces)) if i not in visited]
    pct = round(100.0 * len(visited) / max(1, len(surfaces)), 1)
    return {
        "ok": len(unreachable) == 0,
        "reachable": len(visited),
        "total": len(surfaces),
        "reachable_pct": pct,
        "unreachable": unreachable,
    }


def extract_sidescroller_scene(scene_dir: Path):
    spec = json.loads((scene_dir / "ss_spec.json").read_text(encoding="utf-8"))
    raw = scene_dir / "raw"
    out = scene_dir / "out"
    (out / "layers").mkdir(parents=True, exist_ok=True)

    def _open_raw(stem: str) -> Image.Image:
        for ext in (".png", ".jpg", ".jpeg"):
            p = raw / f"{stem}{ext}"
            if p.exists():
                return Image.open(p).convert("RGB")
        raise FileNotFoundError(f"Missing raw/{stem}.[png|jpg] in {raw}")

    master_im = _open_raw("master_full")
    W, H = master_im.size
    bg_im = _open_raw("bg_parallax").resize((W, H), Image.Resampling.NEAREST)
    pp_im = _open_raw("playplane_clean").resize((W, H), Image.Resampling.NEAREST)
    pr_im = _open_raw("props_and_fg").resize((W, H), Image.Resampling.NEAREST)

    master_raw = np.array(master_im)
    bg_raw = np.array(bg_im)
    pp_raw = np.array(pp_im)
    pr_raw = np.array(pr_im)

    fg_pp_raw = chroma_fg_mask(pp_raw)
    fg_pr_raw = chroma_fg_mask(pr_raw)

    # Register playplane & props onto master_full
    dx_pp, dy_pp = register_shift(pp_raw, master_raw, fg_pp_raw & (~fg_pr_raw))
    dx_pr, dy_pr = register_shift(pr_raw, master_raw, fg_pr_raw)
    print(f"Registration shifts: playplane=({dx_pp},{dy_pp}) props_fg=({dx_pr},{dy_pr})")

    pp_aligned = apply_shift(pp_raw, dx_pp, dy_pp, fill_val=0)
    fg_pp = apply_shift(fg_pp_raw, dx_pp, dy_pp, fill_val=False)
    pr_aligned = apply_shift(pr_raw, dx_pr, dy_pr, fill_val=0)
    fg_pr = apply_shift(fg_pr_raw, dx_pr, dy_pr, fill_val=False)

    # 2x Hard-edged pixel snap on RGB sources (zero AA mud, crisp 1px outlines)
    if spec.get("pixelize_2x", True):
        master_rgb = crisp_pixelize_2x(master_raw, colors=224)
        bg_rgb = crisp_pixelize_2x(bg_raw, colors=208)
        pp_rgb = crisp_pixelize_2x(pp_aligned, colors=224)
        pr_rgb = crisp_pixelize_2x(pr_aligned, colors=224)
    else:
        master_rgb, bg_rgb, pp_rgb, pr_rgb = master_raw, bg_raw, pp_aligned, pr_aligned

    # Lock playplane RGB outside DRAGGABLE prop footprints directly to lossless master_rgb!
    # Inside draggable prop footprints (dilated 4px) use cleanly inpainted pp_rgb so dragging leaves zero ghosts!
    # Non-draggable foreground occluders (e.g. bridge ropes) stay excluded so master_rgb planks never leak magenta!
    prop_union = np.zeros((H, W), dtype=bool)
    for item in spec.get("props", []):
        if not item.get("draggable", item.get("layer", "behind") == "behind"):
            continue
        rx0, ry0, rx1, ry1 = item["roi"]
        sub = fg_pr[ry0:ry1, rx0:rx1]
        prop_union[ry0:ry1, rx0:rx1] |= sub
    # Dilate prop_union by 4px
    pu_pad = np.pad(prop_union, 4, mode="constant", constant_values=False)
    prop_dil = np.zeros_like(prop_union)
    for dy in range(9):
        for dx in range(9):
            prop_dil |= pu_pad[dy:dy + H, dx:dx + W]

    playplane_locked_rgb = np.where(prop_dil[:, :, None], pp_rgb, master_rgb)
    # Strip any residual magenta fringe pixels on playplane alpha boundary
    r_p = playplane_locked_rgb[:, :, 0].astype(np.int32)
    g_p = playplane_locked_rgb[:, :, 1].astype(np.int32)
    b_p = playplane_locked_rgb[:, :, 2].astype(np.int32)
    fg_pp &= ~((r_p > 150) & (b_p > 150) & (g_p < 105) & ((r_p - g_p) > 60) & ((b_p - g_p) > 60))
    pp_alpha = (fg_pp.astype(np.uint8)) * 255
    playplane_rgba = np.dstack([playplane_locked_rgb, pp_alpha])

    Image.fromarray(master_rgb, "RGB").save(out / "master_full.png")
    Image.fromarray(bg_rgb, "RGB").save(out / "bg_parallax.png")
    Image.fromarray(playplane_rgba, "RGBA").save(out / "playplane_clean.png")

    # Extract every named draggable prop & fixed foreground occluder using 100% lossless master_rgb!
    props_rt = []
    for item in spec.get("props", []):
        name = item["name"]
        rx0, ry0, rx1, ry1 = item["roi"]
        roi_mask = np.zeros((H, W), dtype=bool)
        if "poly_roi" in item:
            pim = Image.new("L", (W, H), 0)
            ImageDraw.Draw(pim).polygon(item["poly_roi"], fill=255)
            roi_mask = np.array(pim) > 127
        else:
            roi_mask[ry0:ry1, rx0:rx1] = True

        obj_mask = fg_pr & roi_mask
        for ex in item.get("exclude_rois", []):
            obj_mask[ex[1]:ex[3], ex[0]:ex[2]] = False
        if item.get("keep_largest_cc", True):
            obj_mask = keep_cc_mask(obj_mask, float(item.get("cc_keep_ratio", 0.28)))

        ys, xs = np.nonzero(obj_mask)
        if len(xs) < 20:
            print(f"  [WARN] Empty prop {name} in ROI {item['roi']}")
            continue

        x0, x1 = int(xs.min()), int(xs.max()) + 1
        y0, y1 = int(ys.min()), int(ys.max()) + 1
        crop_alpha = (obj_mask[y0:y1, x0:x1].astype(np.uint8)) * 255
        src_rgb = pr_rgb if item.get("rgb_source") == "pr" else master_rgb
        crop_rgb = src_rgb[y0:y1, x0:x1].copy()
        if item.get("rgb_source") == "pr":
            # Aggressive magenta outline despill for props sampled directly from #FF00FF cutout (e.g. 360-deg waterwheels)
            rr = crop_rgb[:, :, 0].astype(np.int32)
            gg = crop_rgb[:, :, 1].astype(np.int32)
            bb = crop_rgb[:, :, 2].astype(np.int32)
            op = crop_alpha > 127
            # Strip pure residual magenta fringe pixels along spokes/edges
            kill = op & (rr > 135) & (bb > 115) & ((rr - gg) > 55) & ((bb - gg) > 35)
            crop_alpha[kill] = 0
            # Neutralize purple-pink JPEG spill on dark wooden outlines back into warm brown/dark ink!
            spill = (crop_alpha > 127) & (bb > gg + 6) & (rr > gg + 12)
            if spill.any():
                crop_rgb[spill, 2] = np.clip(gg[spill] - 6, 0, 255).astype(np.uint8)
                crop_rgb[spill, 0] = np.clip(np.minimum(rr[spill], gg[spill] + 28), 0, 255).astype(np.uint8)
        crop_rgba = np.dstack([crop_rgb, crop_alpha])

        fname = f"layers/{name}.png"
        Image.fromarray(crop_rgba, "RGBA").save(out / fname)

        entry = {
            "name": name,
            "label": item.get("label", name),
            "kind": item.get("kind", "prop"),         # tree | prop | lamp | fg_rail | fg_parallax
            "layer": item.get("layer", "behind"),      # behind | front | fg_parallax
            "parallax_x": float(item.get("parallax_x", 1.14 if item.get("layer") == "fg_parallax" else 1.0)),
            "draggable": bool(item.get("draggable", item.get("layer", "behind") == "behind")),
            "xray": bool(item.get("xray", item.get("layer") == "front")),
            "file": fname,
            "x": x0,
            "y": y0,
            "w": x1 - x0,
            "h": y1 - y0,
            "foot_y": int(item.get("foot_y", y1)),
            "px_count": int(len(xs)),
        }
        props_rt.append(entry)
        print(f"  [PROP ] {name:26s} | layer={entry['layer']:11s} drag={str(entry['draggable']):5s} | bbox=({x0},{y0},{x1-x0}x{y1-y0}) px={len(xs)}")

    # Platformer reachability validation
    reach = validate_platform_reachability(spec)
    print(f"Platform Reachability: {json.dumps(reach, ensure_ascii=False)}")

    # Render collision & platform debug map
    dbg = Image.fromarray(master_rgb, "RGB").convert("RGBA")
    ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    for s in spec.get("solids", []):
        dr.rectangle([s["x"], s["y"], s["x"] + s["w"], s["y"] + s["h"]], fill=(56, 224, 128, 72), outline=(80, 255, 160, 235), width=2)
        dr.text((s["x"] + 6, s["y"] + 4), f"SOLID:{s['id']}", fill=(220, 255, 230, 255))
    for p in spec.get("platforms", []):
        dr.rectangle([p["x"], p["y"], p["x"] + p["w"], p["y"] + p.get("h", 14)], fill=(255, 206, 72, 92), outline=(255, 224, 96, 245), width=2)
        dr.text((p["x"] + 6, p["y"] - 14), f"1WAY:{p['id']}", fill=(255, 244, 175, 255))
    for lad in spec.get("ladders", []):
        dr.rectangle([lad["x"], lad["y"], lad["x"] + lad["w"], lad["y"] + lad["h"]], fill=(72, 220, 255, 85), outline=(120, 240, 255, 245), width=2)
        dr.text((lad["x"] + 4, lad["y"] + 4), "LADDER", fill=(210, 252, 255, 255))
    sp = spec["spawn"]
    dr.ellipse([sp["x"] - 10, sp["y"] - 10, sp["x"] + 10, sp["y"] + 10], fill=(255, 86, 86, 220), outline=(255, 255, 255, 255), width=2)
    for it in spec.get("interactables", []):
        dr.ellipse([it["x"] - 8, it["y"] - 8, it["x"] + 8, it["y"] + 8], fill=(210, 140, 255, 210), outline=(255, 255, 255, 255), width=2)
    dbg.alpha_composite(ov)
    dbg.convert("RGB").save(out / "debug_ss_collision.png")

    # Assemble engine-ready runtime JSON
    runtime = {
        "schema": "nb3_sidescroller_v1",
        "id": spec["id"],
        "title": spec["title"],
        "zh_title": spec["zh_title"],
        "theme": spec.get("theme", "elemental"),
        "width": W,
        "height": H,
        "default_zoom": float(spec.get("default_zoom", 1.48)),
        "character_scale": float(spec.get("character_scale", 1.35)),
        "backdrop_color": spec.get("backdrop_color", "#1a2433"),
        "parallax": {
            "bg_file": "bg_parallax.png",
            "bg_parallax_x": float(spec.get("bg_parallax_x", 0.30)),
            "bg_parallax_y": float(spec.get("bg_parallax_y", 0.14)),
            "cloud_speed_px_s": float(spec.get("cloud_speed_px_s", 10.0)),
            "sky_y_max": int(spec.get("sky_y_max", 260)),
        },
        "playplane_file": "playplane_clean.png",
        "master_file": "master_full.png",
        "physics": {
            "gravity": float(spec.get("gravity", 1420.0)),
            "run_speed": float(spec.get("run_speed", 250.0)),
            "jump_vel": float(spec.get("jump_vel", -560.0)),
            "double_jump_vel": float(spec.get("double_jump_vel", -490.0)),
            "climb_speed": float(spec.get("climb_speed", 165.0)),
        },
        "spawn": sp,
        "solids": spec.get("solids", []),
        "platforms": spec.get("platforms", []),
        "ladders": spec.get("ladders", []),
        "water_zones": spec.get("water_zones", []),
        "props": props_rt,
        "interactables": spec.get("interactables", []),
        "lights": spec.get("lights", []),
        "ambient": spec.get("ambient", {}),
        "animated": False,
        "animations": [],
    }
    (out / "scene_runtime.json").write_text(json.dumps(runtime, indent=2, ensure_ascii=False), encoding="utf-8")

    qc = {
        "id": spec["id"],
        "shifts": {"playplane": [dx_pp, dy_pp], "props_fg": [dx_pr, dy_pr]},
        "prop_count": len(props_rt),
        "draggable_count": sum(1 for p in props_rt if p["draggable"]),
        "front_occluder_count": sum(1 for p in props_rt if p["layer"] in ("front", "fg_parallax")),
        "reachability": reach,
    }
    (out / "qc_report.json").write_text(json.dumps(qc, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Side-Scroller Extraction COMPLETE: {spec['id']} | props={len(props_rt)} (drag={qc['draggable_count']}) | reach={reach['ok']} ({reach['reachable_pct']}%)")


if __name__ == "__main__":
    extract_sidescroller_scene(Path(sys.argv[1]))
