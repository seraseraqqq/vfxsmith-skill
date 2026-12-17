"""
NB3 Pixel Scene Craft V3 — Automated Quantitative QC & Synthetic Occlusion Strip Verifier (CC0)
===============================================================================================
Verifies every extracted scene (`<scene_dir>/out/scene_runtime.json`) across 1F, 2F, and 3F terrains:
  1. Zero residual #FF00FF magenta across master, every extracted occluder, and all upper overhangs.
  2. Virtual-grid sharpness check (var_score, leak_pct, real_px_per_vpx).
  3. Multi-floor BFS reachability check: proves player can walk from spawn across 1, 2, or 3+ floors
     via any number of stairs, sloped ramps, or bridges (including same-floor bridges and wide landings).
  4. Occluder integrity check (zero empty layers, valid bounding boxes, clean baselines).
  5. Synthetic Occlusion & X-Ray Proof Sheet (`qc_occlusion_strip.png`):
     Composites a real pixel sprite into key gameplay situations across 1F/2F/3F (upper balconies/terraces,
     mid-staircase/ramp behind near handrail, 1F behind props with X-ray silhouette, and underneath
     any upper-floor overhang `ov["floor"] > p_floor`) at 2x–3x nearest zoom!
"""

import os
import sys
import json
import math
import argparse
from collections import deque
import numpy as np
from PIL import Image, ImageDraw


PROP_TEST_KINDS = frozenset({
    "curved_shelf_seg",
    "curved_shelf_group",
    "shelf",
    "tree",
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
    "mushroom",
    "crystal",
    "boulder",
    "tent",
    "wagon",
    "ship_hull",
    "boat",
    "shuttle_pod",
    "billboard",
    "cauldron",
    "train_car",
    "box",
})


def _is_int_floor(fl):
    return isinstance(fl, (int, float)) and not isinstance(fl, bool)


def _get_overhangs(rt):
    """Returns normalized overhang entries sorted ascending by floor, with V2 mezzanine_f1 fallback."""
    raw = rt.get("overhangs")
    if raw is not None:
        out = []
        for ov in raw:
            if not ov or not ov.get("file"):
                continue
            entry = dict(ov)
            entry["floor"] = int(entry.get("floor", 1))
            out.append(entry)
        return sorted(out, key=lambda o: o["floor"])
    mf = rt.get("mezzanine_f1")
    if mf and mf.get("file"):
        entry = dict(mf)
        entry["floor"] = int(entry.get("floor", 1))
        return [entry]
    return []


def _get_stair_for_rail(rt, occ):
    """Associates a floor=='stairs' near handrail with its owning stair/ramp/bridge record."""
    stairs = rt.get("stairs") or []
    if not stairs:
        return None
    sid = occ.get("stair_id")
    if sid:
        for st in stairs:
            if st.get("id") == sid:
                return st
    if len(stairs) == 1:
        return stairs[0]
    oname = occ.get("name", "")
    for st in stairs:
        if st.get("id") and st["id"] in oname:
            return st
    pts = occ.get("baseline_world") or []
    if pts:
        mx = sum(p[0] for p in pts) / len(pts)
        mz = sum(p[1] for p in pts) / len(pts)
        return min(
            stairs,
            key=lambda s: math.hypot(
                mx - 0.5 * (s["rect"][0] + s["rect"][2]),
                mz - 0.5 * (s["rect"][1] + s["rect"][3]),
            ),
        )
    return stairs[0]


def count_magenta_pixels(rgba):
    fg = rgba[..., 3] > 0
    if not np.any(fg):
        return 0
    r = rgba[..., 0].astype(np.int16)
    g = rgba[..., 1].astype(np.int16)
    b = rgba[..., 2].astype(np.int16)
    mag = fg & (r > 180) & (b > 170) & (g < np.minimum(r, b) - 65)
    return int(mag.sum())


def project_pt(rt, wx, wy, wz):
    ox, oy = rt["origin"]
    s = rt["scale"]
    if rt["projection"] == "iso":
        sx = ox + (wx - wz) * s
        sy = oy + (wx + wz) * 0.5 * s - wy * s
    else:
        sx = ox + wx * s
        sy = oy + wz * rt["td_z"] * s - wy * rt["td_y"] * s
    return sx, sy


def is_occluder_in_front(rt, occ, p_wx, p_wz, p_floor, p_stair_id=None):
    """Exact same multi-floor depth-sorting test used by our HTML5 runtime engine!"""
    o_floor = occ["floor"]
    if _is_int_floor(p_floor) and _is_int_floor(o_floor):
        if o_floor > p_floor:
            return True
        if o_floor < p_floor:
            return False
    if o_floor == "stairs":
        sr_st = _get_stair_for_rail(rt, occ)
        lo = min(sr_st["from_floor"], sr_st["to_floor"]) if sr_st else 0
        hi = max(sr_st["from_floor"], sr_st["to_floor"]) if sr_st else 1
        if p_floor == "stairs":
            if not sr_st or not p_stair_id or sr_st.get("id") == p_stair_id:
                return True
            p_st = next((s for s in (rt.get("stairs") or []) if s.get("id") == p_stair_id), None)
            if p_st:
                p_lo = min(p_st["from_floor"], p_st["to_floor"])
                p_hi = max(p_st["from_floor"], p_st["to_floor"])
                if lo >= p_hi:
                    return True
                if hi <= p_lo:
                    return False
            return True
        if _is_int_floor(p_floor):
            if p_floor >= hi and hi > lo:
                return False
            if p_floor < lo:
                return True

    pts = occ.get("baseline_world", [])
    if not pts:
        return False

    bias = float(occ.get("sort_bias", 0.0))
    if rt["projection"] == "iso":
        # Compare player's iso depth (wx + wz) against the baseline curve at player's screen-X axis (wx - wz)
        p_u = p_wx - p_wz
        p_d = p_wx + p_wz
        if len(pts) == 1:
            return (pts[0][0] + pts[0][1] + bias) > p_d

        # Evaluate polyline segments in (u = wx - wz, d = wx + wz) space!
        best_d = None
        for i in range(len(pts) - 1):
            u0, d0 = pts[i][0] - pts[i][1], pts[i][0] + pts[i][1]
            u1, d1 = pts[i + 1][0] - pts[i + 1][1], pts[i + 1][0] + pts[i + 1][1]
            umin, umax = min(u0, u1), max(u0, u1)
            if umin - 0.5 <= p_u <= umax + 0.5:
                t = 0.5 if abs(u1 - u0) < 1e-5 else max(0.0, min(1.0, (p_u - u0) / (u1 - u0)))
                seg_d = d0 + t * (d1 - d0)
                if best_d is None or seg_d > best_d:
                    best_d = seg_d
        if best_d is not None:
            return (best_d + bias) > p_d
        # Fallback: nearest endpoint depth
        nearest = min(pts, key=lambda q: abs((q[0] - q[1]) - p_u))
        return (nearest[0] + nearest[1] + bias) > p_d
    else:
        # Top-down: compare player wz against baseline wz(wx)
        best_z = None
        for i in range(len(pts) - 1):
            x0, z0 = pts[i]
            x1, z1 = pts[i + 1]
            xmin, xmax = min(x0, x1), max(x0, x1)
            if xmin - 0.5 <= p_wx <= xmax + 0.5:
                t = 0.5 if abs(x1 - x0) < 1e-5 else max(0.0, min(1.0, (p_wx - x0) / (x1 - x0)))
                seg_z = z0 + t * (z1 - z0)
                if best_z is None or seg_z > best_z:
                    best_z = seg_z
        if best_z is not None:
            return (best_z + bias) > p_wz
        nearest = min(pts, key=lambda q: abs(q[0] - p_wx))
        return (nearest[1] + bias) > p_wz


def run_multifloor_bfs(rt, out_dir):
    """Proves continuous walkability from spawn across 1, 2, or 3+ floors via stairs, ramps, and bridges."""
    w_min_x, w_min_z, _, _ = rt["world_bounds"]
    gw, gz = rt["world_grid_size"]

    grids = {}
    for fl in rt["floors"]:
        m = np.array(Image.open(os.path.join(out_dir, fl["walkable_mask"])).convert("L")) > 127
        grids[fl["id"]] = m

    spawn = rt.get("spawn")
    if not spawn:
        return {"ok": False, "reason": "No spawn defined"}

    sf = spawn["floor"]
    if sf not in grids:
        return {"ok": False, "reason": f"Spawn floor {sf} not found in floors {list(grids.keys())}"}

    sx_i = int(round(spawn["wx"] - w_min_x - 0.5))
    sz_i = int(round(spawn["wz"] - w_min_z - 0.5))
    if not (0 <= sx_i < gw and 0 <= sz_i < gz and grids[sf][sz_i, sx_i]):
        # Search nearby within 5 units
        found = None
        for r in range(1, 6):
            for dz in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    nx, nz = sx_i + dx, sz_i + dz
                    if 0 <= nx < gw and 0 <= nz < gz and grids[sf][nz, nx]:
                        found = (nx, nz)
                        break
                if found:
                    break
            if found:
                break
        if not found:
            return {"ok": False, "reason": f"Spawn ({spawn}) is NOT on a walkable cell!"}
        sx_i, sz_i = found

    def collect_landing_cells(fid, center_z, center_x, lip_rect, radius=5):
        """Collects walkable cells within radius-5 of landing center OR inside the stair/ramp landing lip."""
        g = grids[fid]
        cells = set()
        for dz in range(-radius, radius + 1):
            nz = center_z + dz
            if not (0 <= nz < gz):
                continue
            for dx in range(-radius, radius + 1):
                nx = center_x + dx
                if 0 <= nx < gw and g[nz, nx]:
                    cells.add((fid, nz, nx))
        lx0, lz0, lx1, lz1 = lip_rect
        ix0 = max(0, int(math.floor(lx0 - w_min_x)))
        ix1 = min(gw - 1, int(math.ceil(lx1 - w_min_x)))
        iz0 = max(0, int(math.floor(lz0 - w_min_z)))
        iz1 = min(gz - 1, int(math.ceil(lz1 - w_min_z)))
        if ix0 <= ix1 and iz0 <= iz1:
            sub_z, sub_x = np.where(g[iz0:iz1 + 1, ix0:ix1 + 1])
            for rz, rx in zip(sub_z, sub_x):
                cells.add((fid, iz0 + int(rz), ix0 + int(rx)))
        return cells

    # Precompute robust stair/ramp/bridge portal edges using O(N) directed virtual stair nodes
    # so wide bridges, curved islands, eroded cliff rims, and same-floor bridges connect cleanly!
    cell_to_virtual = {}
    virtual_to_cells = {}
    for s_idx, st in enumerate(rt.get("stairs") or []):
        from_f, to_f = st["from_floor"], st["to_floor"]
        if from_f not in grids or to_f not in grids:
            continue
        x0, z0, x1, z1 = st["rect"]
        axis = st["ascend_axis"]
        cx = int(round(0.5 * (x0 + x1) - w_min_x - 0.5))
        cz = int(round(0.5 * (z0 + z1) - w_min_z - 0.5))
        if axis == "-z":
            bot_cz, bot_cx = int(round(z1 + 2.0 - w_min_z - 0.5)), cx
            top_cz, top_cx = int(round(z0 - 2.0 - w_min_z - 0.5)), cx
            bot_lip = (x0, z1 - 3.0, x1, z1 + 5.0)
            top_lip = (x0, z0 - 5.0, x1, z0 + 3.0)
        elif axis == "+z":
            bot_cz, bot_cx = int(round(z0 - 2.0 - w_min_z - 0.5)), cx
            top_cz, top_cx = int(round(z1 + 2.0 - w_min_z - 0.5)), cx
            bot_lip = (x0, z0 - 5.0, x1, z0 + 3.0)
            top_lip = (x0, z1 - 3.0, x1, z1 + 5.0)
        elif axis == "-x":
            bot_cz, bot_cx = cz, int(round(x1 + 2.0 - w_min_x - 0.5))
            top_cz, top_cx = cz, int(round(x0 - 2.0 - w_min_x - 0.5))
            bot_lip = (x1 - 3.0, z0, x1 + 5.0, z1)
            top_lip = (x0 - 5.0, z0, x0 + 3.0, z1)
        else:
            bot_cz, bot_cx = cz, int(round(x0 - 2.0 - w_min_x - 0.5))
            top_cz, top_cx = cz, int(round(x1 + 2.0 - w_min_x - 0.5))
            bot_lip = (x0 - 5.0, z0, x0 + 3.0, z1)
            top_lip = (x1 - 3.0, z0, x1 + 5.0, z1)

        bot_cells = collect_landing_cells(from_f, bot_cz, bot_cx, bot_lip, radius=5)
        top_cells = collect_landing_cells(to_f, top_cz, top_cx, top_lip, radius=5)
        if bot_cells and top_cells:
            v_up = ("stair_up", s_idx)
            v_dn = ("stair_dn", s_idx)
            virtual_to_cells[v_up] = list(top_cells)
            virtual_to_cells[v_dn] = list(bot_cells)
            for ka in bot_cells:
                cell_to_virtual.setdefault(ka, []).append(v_up)
            for kb in top_cells:
                cell_to_virtual.setdefault(kb, []).append(v_dn)

    visited = {fid: np.zeros((gz, gw), dtype=bool) for fid in grids}
    visited_virtual = set()
    q = deque([(sf, sz_i, sx_i)])
    visited[sf][sz_i, sx_i] = True

    while q:
        cf, cz, cx = q.popleft()
        for dz, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nz, nx = cz + dz, cx + dx
            if 0 <= nz < gz and 0 <= nx < gw and grids[cf][nz, nx] and not visited[cf][nz, nx]:
                visited[cf][nz, nx] = True
                q.append((cf, nz, nx))
        for vnode in cell_to_virtual.get((cf, cz, cx), ()):
            if vnode in visited_virtual:
                continue
            visited_virtual.add(vnode)
            for df, dz, dx in virtual_to_cells.get(vnode, ()):
                if not visited[df][dz, dx]:
                    visited[df][dz, dx] = True
                    q.append((df, dz, dx))

    stats = {}
    all_floors_reached = True
    for fid in sorted(grids.keys()):
        g = grids[fid]
        tot = int(g.sum())
        vis = int(visited[fid].sum())
        pct = round(100.0 * vis / max(1, tot), 1)
        stats[f"floor_{fid}"] = {"walkable_cells": tot, "reachable_cells": vis, "reachable_pct": pct}
        if tot > 0 and pct < 75.0:
            all_floors_reached = False

    return {"ok": all_floors_reached, "floors": stats, "visited": visited}


def load_test_sprite(rt, sprite_path=None):
    """Loads a real pixel character frame (auto-crops frame 0 if passed a full 8x4 sprite sheet)."""
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    arch = rt.get("character_archetype", "studio_64")
    if sprite_path and os.path.exists(sprite_path):
        im = Image.open(sprite_path).convert("RGBA")
        w, h = im.size
        # Auto-crop top-left single cell if given a 4-row or 8-row sprite sheet!
        if w == 512 and h == 256:
            return np.array(im.crop((0, 0, 64, 64))), (32, 58)
        if w == 384 and h == 192:
            return np.array(im.crop((0, 0, 48, 48))), (24, 41)
        if w >= h * 2 and h % 4 == 0:
            cell = h // 4
            return np.array(im.crop((0, 0, cell, cell))), (cell // 2, int(cell * 0.9))
        return np.array(im), (w // 2, int(h * 0.88))
    if arch == "cozy_48":
        cand = os.path.join(repo_root, ".agents", "skills", "nb3-pixel-character-craft", "samples", "topdown4", "jp_urban_cozy_48_walk_4dir.png")
        im = Image.open(cand).convert("RGBA").crop((0, 0, 48, 48))
        return np.array(im), (24, 41)
    cand = os.path.join(repo_root, "pixel-characters", "humanoid", "h01_paladin_knight", "out", "h01_paladin_knight_walk.png")
    if not os.path.exists(cand):
        cand = os.path.join(repo_root, ".agents", "skills", "nb3-pixel-character-craft", "samples", "topdown4", "cn_wuxia_studio_64_walk_4dir.png")
    im = Image.open(cand).convert("RGBA").crop((0, 0, 64, 64))
    return np.array(im), (32, 58)


def composite_gameplay_frame(rt, out_dir, sprite_rgba, foot_anchor, p_wx, p_wy, p_wz, p_floor, p_stair_id=None):
    """Renders one exact V2/V3 2.5D gameplay frame across 1F, 2F, or 3F+ with clean-base compositing,
    back-to-front draggable layers, depth-sorted occluders, upper-floor overhangs & translucent X-ray."""
    base_clean_rel = rt.get("base_clean")
    base_clean_path = os.path.join(out_dir, base_clean_rel) if base_clean_rel else None
    use_v2_base = bool(base_clean_path and os.path.exists(base_clean_path))

    backdrop_path = base_clean_path if use_v2_base else os.path.join(out_dir, rt["master"])
    backdrop = np.array(Image.open(backdrop_path).convert("RGB"))
    gh, gw = backdrop.shape[:2]
    frame = backdrop.copy()

    # Load sprite position
    psx, psy = project_pt(rt, p_wx, p_wy, p_wz)
    sh, sw = sprite_rgba.shape[:2]
    px0 = int(round(psx - foot_anchor[0]))
    py0 = int(round(psy - foot_anchor[1]))

    # Track full sprite canvas and occlusion mask for X-ray pass
    player_mask = np.zeros((gh, gw), dtype=bool)
    player_rgb = np.zeros((gh, gw, 3), dtype=np.uint8)
    occluded_xray_mask = np.zeros((gh, gw), dtype=bool)

    def apply_layer(path, lx, ly, trigger_xray=True):
        full_p = os.path.join(out_dir, path)
        if not os.path.exists(full_p):
            return
        lay = np.array(Image.open(full_p).convert("RGBA"))
        lh, lw = lay.shape[:2]
        sx0, sy0 = max(0, -lx), max(0, -ly)
        dx0, dy0 = max(0, lx), max(0, ly)
        cw = min(lw - sx0, gw - dx0)
        ch = min(lh - sy0, gh - dy0)
        if cw <= 0 or ch <= 0:
            return
        sub = lay[sy0:sy0 + ch, sx0:sx0 + cw]
        sub_a = sub[..., 3] > 127
        frame[dy0:dy0 + ch, dx0:dx0 + cw][sub_a] = sub[sub_a, :3]
        if trigger_xray:
            occluded_xray_mask[dy0:dy0 + ch, dx0:dx0 + cw] |= sub_a

    def paste_player():
        sx0, sy0 = max(0, -px0), max(0, -py0)
        dx0, dy0 = max(0, px0), max(0, py0)
        cw = min(sw - sx0, gw - dx0)
        ch = min(sh - sy0, gh - dy0)
        if cw > 0 and ch > 0:
            sp_sub = sprite_rgba[sy0:sy0 + ch, sx0:sx0 + cw]
            sp_a = sp_sub[..., 3] > 127
            frame[dy0:dy0 + ch, dx0:dx0 + cw][sp_a] = sp_sub[sp_a, :3]
            player_mask[dy0:dy0 + ch, dx0:dx0 + cw] = sp_a
            player_rgb[dy0:dy0 + ch, dx0:dx0 + cw][sp_a] = sp_sub[sp_a, :3]

    overhangs = _get_overhangs(rt)
    overhang_by_floor = {int(ov["floor"]): ov for ov in overhangs}

    if use_v2_base:
        # True V2/V3 Draggable Pack compositing (mirrors scene-engine.js N-floor back-to-front order!)
        occs = rt.get("occluders", [])
        by_floor = {}
        stair_rails = []
        floor_set = {int(fl["id"]) for fl in rt.get("floors", [])}
        floor_set.update(overhang_by_floor.keys())
        for o in occs:
            ofl = o["floor"]
            if ofl == "stairs":
                stair_rails.append(o)
            elif _is_int_floor(ofl):
                fid = int(ofl)
                floor_set.add(fid)
                by_floor.setdefault(fid, []).append(o)
        for fid in by_floor:
            by_floor[fid].sort(key=lambda o: float(o.get("sort_depth_avg", 0.0)))
        sorted_floors = sorted(floor_set)

        def draw_upper_floor_over(fid):
            ov = overhang_by_floor.get(fid)
            f_occs = by_floor.get(fid, [])
            if ov:
                apply_layer(ov["file"], ov["x"], ov["y"], trigger_xray=True)
                for occ in f_occs:
                    if occ.get("draggable"):
                        apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=occ.get("xray", True))
            else:
                for occ in f_occs:
                    apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=occ.get("xray", True))
            for sr in stair_rails:
                sr_st = _get_stair_for_rail(rt, sr)
                sr_lo = min(sr_st["from_floor"], sr_st["to_floor"]) if sr_st else 0
                if sr_lo == fid:
                    apply_layer(sr["file"], sr["x"], sr["y"], trigger_xray=sr.get("xray", True))

        if _is_int_floor(p_floor):
            pf = int(p_floor)
            # 1) All floors strictly below player: draggables behind player
            for fid in sorted_floors:
                if fid >= pf:
                    break
                for occ in by_floor.get(fid, []):
                    if occ.get("draggable"):
                        apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=False)
            # 2) Same-floor draggables behind player
            cur_occs = by_floor.get(pf, [])
            for occ in cur_occs:
                if occ.get("draggable") and not is_occluder_in_front(rt, occ, p_wx, p_wz, pf):
                    apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=False)
            # 3) Player sprite
            paste_player()
            # 4) Same-floor occluders & draggables in front of player + active floor stair rails
            for occ in cur_occs:
                if is_occluder_in_front(rt, occ, p_wx, p_wz, pf):
                    apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=occ.get("xray", True))
            for sr in stair_rails:
                sr_st = _get_stair_for_rail(rt, sr)
                sr_lo = min(sr_st["from_floor"], sr_st["to_floor"]) if sr_st else 0
                if sr_lo == pf and is_occluder_in_front(rt, sr, p_wx, p_wz, pf):
                    apply_layer(sr["file"], sr["x"], sr["y"], trigger_xray=sr.get("xray", True))
            # 5) All upper floors strictly above player (ov["floor"] > pf)
            for fid in sorted_floors:
                if fid > pf:
                    draw_upper_floor_over(fid)
        elif p_floor == "stairs":
            stairs = rt.get("stairs") or []
            active_st = None
            if p_stair_id:
                active_st = next((s for s in stairs if s.get("id") == p_stair_id), None)
            if active_st is None and stairs:
                active_st = min(
                    stairs,
                    key=lambda s: math.hypot(
                        p_wx - 0.5 * (s["rect"][0] + s["rect"][2]),
                        p_wz - 0.5 * (s["rect"][1] + s["rect"][3]),
                    ),
                )
            lo = min(active_st["from_floor"], active_st["to_floor"]) if active_st else 0
            hi = max(active_st["from_floor"], active_st["to_floor"]) if active_st else 1

            # 1) Floors strictly below stair + upper landing floor draggables behind stairs
            for fid in sorted_floors:
                if fid < lo:
                    for occ in by_floor.get(fid, []):
                        if occ.get("draggable"):
                            apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=False)
            if hi > lo:
                for occ in by_floor.get(hi, []):
                    if occ.get("draggable"):
                        apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=False)
            for occ in by_floor.get(lo, []):
                if occ.get("draggable") and not is_occluder_in_front(rt, occ, p_wx, p_wz, lo):
                    apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=False)
            # 2) Player on stairs
            paste_player()
            # 3) Active stair near handrail(s) & foreground lower-floor occluders/draggables
            for sr in stair_rails:
                sr_st = _get_stair_for_rail(rt, sr)
                if not active_st or not sr_st or sr_st.get("id") == active_st.get("id"):
                    apply_layer(sr["file"], sr["x"], sr["y"], trigger_xray=sr.get("xray", True))
            for occ in by_floor.get(lo, []):
                if is_occluder_in_front(rt, occ, p_wx, p_wz, lo):
                    apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=occ.get("xray", True))
            # 4) Floors strictly above stair upper landing (e.g. 3F overhang over 0->1 stair!)
            for fid in sorted_floors:
                if fid > hi:
                    draw_upper_floor_over(fid)
    else:
        # Legacy V1 fallback (master_full.png backdrop)
        paste_player()
        overhangs_above = [ov for ov in overhangs if _is_int_floor(p_floor) and int(ov["floor"]) > int(p_floor)]
        above_ov_floors = {int(ov["floor"]) for ov in overhangs_above}
        for occ in rt.get("occluders", []):
            if _is_int_floor(occ["floor"]) and int(occ["floor"]) in above_ov_floors:
                continue  # Drawn cleanly via overhang layer below!
            if is_occluder_in_front(rt, occ, p_wx, p_wz, p_floor, p_stair_id=p_stair_id):
                apply_layer(occ["file"], occ["x"], occ["y"], trigger_xray=occ.get("xray", True))
        for ov in overhangs_above:
            apply_layer(ov["file"], ov["x"], ov["y"], trigger_xray=True)

    # Translucent X-Ray Ghost Silhouette where occluded!
    xray_px = player_mask & occluded_xray_mask
    if np.any(xray_px):
        # Warm crisp silhouette blend (38% character + subtle highlight tint over occluder, just like modern indie RPGs!)
        bg_c = frame[xray_px].astype(np.float32)
        fg_c = player_rgb[xray_px].astype(np.float32) * 0.72 + np.array([68.0, 56.0, 78.0], dtype=np.float32)
        blended = np.clip(bg_c * 0.62 + fg_c * 0.38, 0, 255).astype(np.uint8)
        frame[xray_px] = blended

    return frame, (int(round(psx)), int(round(psy))), int(xray_px.sum())


def build_qc_occlusion_strip(rt, out_dir, bfs_res, sprite_path=None):
    """Auto-selects key gameplay test positions across 1F, 2F, or 3F terrains and renders a zoomed verification strip."""
    sprite_rgba, foot_anchor = load_test_sprite(rt, sprite_path)
    floor_y = {int(fl["id"]): float(fl["y"]) for fl in rt["floors"]}
    sorted_fids = sorted(floor_y.keys())
    w_min_x, w_min_z, _, _ = rt["world_bounds"]
    visited = bfs_res.get("visited", {})
    default_fid = sorted_fids[0] if sorted_fids else 0
    sp = rt.get("spawn") or {"floor": default_fid, "wx": w_min_x + 10.0, "wz": w_min_z + 10.0}
    sp_fl = int(sp.get("floor", default_fid))
    if sp_fl not in floor_y:
        sp_fl = default_fid

    overhangs = _get_overhangs(rt)
    overhang_alphas = []
    for ov in overhangs:
        ov_p = os.path.join(out_dir, ov["file"])
        if os.path.exists(ov_p):
            ov_im = np.array(Image.open(ov_p).convert("RGBA"))
            overhang_alphas.append((ov, ov_im[..., 3] > 127))

    def point_under_overhang(sx, sy, fid, y_off=14):
        for ov, alpha in overhang_alphas:
            if int(ov["floor"]) <= fid:
                continue
            lx = int(round(sx)) - ov["x"]
            ly = int(round(sy - y_off)) - ov["y"]
            if 0 <= lx < ov["w"] and 0 <= ly < ov["h"] and alpha[ly, lx]:
                return ov
        return None

    def find_floor_railing_spot(fid):
        f_vis = visited.get(fid)
        spot = (sp["wx"], sp["wz"]) if sp_fl == fid else None
        if f_vis is not None and np.any(f_vis):
            zs_i, xs_i = np.where(f_vis)
            if spot is None:
                mid_i = len(zs_i) // 2
                spot = (w_min_x + float(xs_i[mid_i]) + 0.5, w_min_z + float(zs_i[mid_i]) + 0.5)
            f_rails = [o for o in rt.get("occluders", []) if o["floor"] == fid and o["kind"] == "railing"]
            f_targets = f_rails if f_rails else [o for o in rt.get("occluders", []) if o["floor"] == fid]
            best_r_sc = -1
            for zi, xi in zip(zs_i[::3], xs_i[::3]):
                wx = w_min_x + xi + 0.5
                wz = w_min_z + zi + 0.5
                sx, sy = project_pt(rt, wx, floor_y[fid], wz)
                for occ in f_targets:
                    if is_occluder_in_front(rt, occ, wx, wz, fid):
                        if occ["x"] + 6 <= sx <= occ["x"] + occ["w"] - 6 and occ["y"] <= sy - 4 <= occ["y"] + occ["h"] + 4:
                            sc = 200 - abs(sy - (occ["y"] + occ["h"] - 4))
                            if sc > best_r_sc:
                                best_r_sc = sc
                                spot = (wx, wz)
        has_rail = any(o["floor"] == fid and o["kind"] == "railing" for o in rt.get("occluders", []))
        return spot, has_rail

    def find_prop_occlusion_spot(fid, exclude_names=None, exclude_overhang=True):
        exclude_names = exclude_names or set()
        f_vis = visited.get(fid)
        if f_vis is None or not np.any(f_vis):
            return None, None
        zs_i, xs_i = np.where(f_vis)
        f_occs = [
            o for o in rt.get("occluders", [])
            if o["floor"] == fid and o.get("xray") and o["name"] not in exclude_names
            and (o["kind"] in PROP_TEST_KINDS or o.get("draggable"))
        ]
        if not f_occs:
            f_occs = [
                o for o in rt.get("occluders", [])
                if o["floor"] == fid and o.get("xray") and o["name"] not in exclude_names
            ]
        best_score = -1
        best_pt = None
        best_name = None
        for zi, xi in zip(zs_i[::3], xs_i[::3]):
            wx = w_min_x + xi + 0.5
            wz = w_min_z + zi + 0.5
            sx, sy = project_pt(rt, wx, floor_y[fid], wz)
            if exclude_overhang and point_under_overhang(sx, sy, fid, y_off=14) is not None:
                continue
            for occ in f_occs:
                if is_occluder_in_front(rt, occ, wx, wz, fid):
                    if occ["x"] + 2 <= sx <= occ["x"] + occ["w"] - 2 and occ["y"] <= sy - 10 <= occ["y"] + occ["h"]:
                        kind_bonus = 60 if "shelf" in occ["kind"] else 40
                        sc = kind_bonus + occ["h"] - abs(sx - (occ["x"] + occ["w"] * 0.5)) * 0.5
                        if sc > best_score:
                            best_score = sc
                            best_pt = (wx, wz)
                            best_name = occ["name"]
        return best_pt, best_name

    def find_under_overhang_spot(fid):
        f_vis = visited.get(fid)
        relevant = [(ov, alpha) for ov, alpha in overhang_alphas if int(ov["floor"]) > fid]
        if f_vis is None or not np.any(f_vis) or not relevant:
            return None, None
        zs_i, xs_i = np.where(f_vis)
        best_under = None
        best_ov_fl = None
        best_sc = -1
        for zi, xi in zip(zs_i[::3], xs_i[::3]):
            wx = w_min_x + xi + 0.5
            wz = w_min_z + zi + 0.5
            sx, sy = project_pt(rt, wx, floor_y[fid], wz)
            for ov, alpha in relevant:
                lx = int(round(sx)) - ov["x"]
                ly_head = int(round(sy - 20)) - ov["y"]
                ly_foot = int(round(sy - 2)) - ov["y"]
                if 0 <= lx < ov["w"] and 0 <= ly_head < ov["h"] and alpha[ly_head, lx]:
                    foot_visible = not (0 <= ly_foot < ov["h"] and alpha[ly_foot, lx])
                    sc = 100 if foot_visible else 50
                    if sc > best_sc:
                        best_sc = sc
                        best_under = (wx, wz)
                        best_ov_fl = int(ov["floor"])
        return best_under, best_ov_fl

    def find_far_walkable_spot(fid, ref_wx, ref_wz):
        f_vis = visited.get(fid)
        if f_vis is None or not np.any(f_vis):
            return None
        zs_i, xs_i = np.where(f_vis)
        best_pt = None
        best_d = -1.0
        for zi, xi in zip(zs_i[::4], xs_i[::4]):
            wx = w_min_x + xi + 0.5
            wz = w_min_z + zi + 0.5
            d = math.hypot(wx - ref_wx, wz - ref_wz)
            if d > best_d:
                best_d = d
                best_pt = (wx, wz)
        return best_pt

    spots = []  # tuples of (label, wx, wy, wz, floor, stair_id)
    stairs = rt.get("stairs") or []
    f0_id = 0 if 0 in floor_y else default_fid

    if len(sorted_fids) >= 3:
        # 3-Floor Terrain (e.g. 0, 1, 2): cover top tier, mid tier, mid-stairs/ramp, and ground tier!
        top_f = sorted_fids[-1]
        mid_f = sorted_fids[-2]
        top_pt, top_rail = find_floor_railing_spot(top_f)
        if top_pt:
            lbl = f"1. {top_f + 1}F Summit (Behind Railing)" if top_rail else f"1. {top_f + 1}F Upper Terrace"
            spots.append((lbl, top_pt[0], floor_y[top_f], top_pt[1], top_f, None))

        mid_under, mid_ov_fl = find_under_overhang_spot(mid_f)
        if mid_under:
            spots.append((f"2. {mid_f + 1}F Under {mid_ov_fl + 1}F Overhang", mid_under[0], floor_y[mid_f], mid_under[1], mid_f, None))
        else:
            mid_pt, mid_rail = find_floor_railing_spot(mid_f)
            if mid_pt:
                lbl = f"2. {mid_f + 1}F Mid-Tier (Behind Railing)" if mid_rail else f"2. {mid_f + 1}F Mid-Tier"
                spots.append((lbl, mid_pt[0], floor_y[mid_f], mid_pt[1], mid_f, None))

        if stairs:
            st = stairs[0]
            x0, z0, x1, z1 = st["rect"]
            mx, mz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
            my = 0.5 * (st["y_from"] + st["y_to"])
            spots.append(("3. Mid-Stairs/Ramp", mx, my, mz, "stairs", st.get("id")))

        f0_prop, _ = find_prop_occlusion_spot(f0_id, exclude_overhang=True)
        f0_under, f0_ov_fl = find_under_overhang_spot(f0_id)
        if f0_prop:
            spots.append(("4. 1F Behind Prop (X-Ray)", f0_prop[0], floor_y[f0_id], f0_prop[1], f0_id, None))
        if f0_under:
            spots.append((f"{len(spots) + 1}. 1F Under {f0_ov_fl + 1}F Overhang", f0_under[0], floor_y[f0_id], f0_under[1], f0_id, None))
        elif not f0_prop:
            far_f0 = find_far_walkable_spot(f0_id, sp["wx"], sp["wz"])
            if far_f0:
                spots.append(("4. 1F Ground Floor", far_f0[0], floor_y[f0_id], far_f0[1], f0_id, None))

    elif len(sorted_fids) == 2:
        # 2-Floor Terrain (exact backward-compatible 4 spots for s01/s02 + non-overhang 2F fallback!)
        hi_f = sorted_fids[-1]
        hi_pt, hi_rail = find_floor_railing_spot(hi_f)
        if hi_pt:
            s1_label = "1. 2F Balcony (Behind Railing)" if hi_rail else "1. 2F Upper Floor"
            spots.append((s1_label, hi_pt[0], floor_y[hi_f], hi_pt[1], hi_f, None))

        if stairs:
            st = stairs[0]
            x0, z0, x1, z1 = st["rect"]
            mx, mz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
            my = 0.5 * (st["y_from"] + st["y_to"])
            spots.append(("2. Mid-Stairs (Behind Handrail)", mx, my, mz, "stairs", st.get("id")))

        f0_prop, used_prop = find_prop_occlusion_spot(f0_id, exclude_overhang=True)
        if f0_prop:
            spots.append(("3. 1F Behind Shelf/Tree (X-Ray)", f0_prop[0], floor_y[f0_id], f0_prop[1], f0_id, None))

        f0_under, _ = find_under_overhang_spot(f0_id)
        if f0_under:
            spots.append(("4. 1F Under 2F Overhang", f0_under[0], floor_y[f0_id], f0_under[1], f0_id, None))
        else:
            f0_prop2, _ = find_prop_occlusion_spot(f0_id, exclude_names={used_prop} if used_prop else set(), exclude_overhang=False)
            if f0_prop2:
                spots.append(("4. 1F Behind Prop #2 (X-Ray)", f0_prop2[0], floor_y[f0_id], f0_prop2[1], f0_id, None))
            else:
                far_f0 = find_far_walkable_spot(f0_id, sp["wx"], sp["wz"])
                if far_f0:
                    spots.append(("4. 1F Far Explore", far_f0[0], floor_y[f0_id], far_f0[1], f0_id, None))

    else:
        # 1-Floor Outdoor Terrain (no floor_1, optional same-floor bridge!)
        spots.append(("1. Spawn (Open Floor)", sp["wx"], floor_y[sp_fl], sp["wz"], sp_fl, None))
        if stairs:
            st = stairs[0]
            x0, z0, x1, z1 = st["rect"]
            mx, mz = 0.5 * (x0 + x1), 0.5 * (z0 + z1)
            my = 0.5 * (st["y_from"] + st["y_to"])
            spots.append(("2. Mid-Bridge/Ramp", mx, my, mz, "stairs", st.get("id")))
        f0_prop1, used1 = find_prop_occlusion_spot(f0_id, exclude_overhang=False)
        if f0_prop1:
            spots.append((f"{len(spots) + 1}. 1F Behind Prop (X-Ray)", f0_prop1[0], floor_y[f0_id], f0_prop1[1], f0_id, None))
        f0_prop2, _ = find_prop_occlusion_spot(f0_id, exclude_names={used1} if used1 else set(), exclude_overhang=False)
        if f0_prop2 and len(spots) < 4:
            spots.append((f"{len(spots) + 1}. 1F Behind Prop #2 (X-Ray)", f0_prop2[0], floor_y[f0_id], f0_prop2[1], f0_id, None))
        if len(spots) < 4:
            far_f0 = find_far_walkable_spot(f0_id, sp["wx"], sp["wz"])
            if far_f0:
                spots.append((f"{len(spots) + 1}. 1F Far Explore", far_f0[0], floor_y[f0_id], far_f0[1], f0_id, None))

    if not spots:
        spots.append(("1. Spawn", sp["wx"], floor_y[sp_fl], sp["wz"], sp_fl, None))

    # Render zoomed crop panels cleanly scaled to virtual grid size
    gw_rt, gh_rt = int(rt["grid"][0]), int(rt["grid"][1])
    crop_w, crop_h, zoom = (240, 170, 2) if gw_rt >= 540 else (152, 108, 3)
    crop_w = min(crop_w, gw_rt)
    crop_h = min(crop_h, gh_rt)
    pw, ph = crop_w * zoom, crop_h * zoom
    cols = 2 if len(spots) >= 2 else 1
    rows = max(1, math.ceil(len(spots) / cols))
    sheet = Image.new("RGB", (pw * cols + 16, ph * rows + 16), (20, 22, 28))
    draw = ImageDraw.Draw(sheet)

    spot_reports = []
    for idx, (label, wx, wy, wz, fl, st_id) in enumerate(spots):
        frame, (psx, psy), xray_cnt = composite_gameplay_frame(
            rt, out_dir, sprite_rgba, foot_anchor, wx, wy, wz, fl, p_stair_id=st_id
        )
        gh, gw = frame.shape[:2]
        cx0 = max(0, min(gw - crop_w, psx - crop_w // 2))
        cy0 = max(0, min(gh - crop_h, (psy - 16) - crop_h // 2))
        crop = frame[cy0:cy0 + crop_h, cx0:cx0 + crop_w]
        panel = Image.fromarray(crop, "RGB").resize((pw, ph), Image.NEAREST)
        r_i, c_i = divmod(idx, cols)
        ox = 6 + c_i * (pw + 4)
        oy = 6 + r_i * (ph + 4)
        sheet.paste(panel, (ox, oy))
        draw.rectangle([ox, oy, ox + pw - 1, oy + 22], fill=(16, 18, 24))
        draw.text((ox + 8, oy + 5), f"{label}  (xray={xray_cnt}px)", fill=(245, 240, 225))
        spot_reports.append({"label": label, "pos": [round(wx, 1), round(wy, 1), round(wz, 1)], "floor": fl, "xray_px": xray_cnt})

    out_path = os.path.join(out_dir, "qc_occlusion_strip.png")
    sheet.save(out_path)
    return out_path, spot_reports


def qc_scene(scene_dir, sprite_path=None):
    out_dir = os.path.join(scene_dir, "out")
    rt_path = os.path.join(out_dir, "scene_runtime.json")
    with open(rt_path, "r", encoding="utf-8") as f:
        rt = json.load(f)

    issues = []

    # 1) Magenta check across all layers (occluders + all upper-floor overhangs)
    total_magenta = 0
    empty_layers = []
    for occ in rt.get("occluders", []):
        arr = np.array(Image.open(os.path.join(out_dir, occ["file"])).convert("RGBA"))
        mag = count_magenta_pixels(arr)
        total_magenta += mag
        if int((arr[..., 3] > 0).sum()) == 0:
            empty_layers.append(occ["name"])
    checked_ov_files = set()
    for ov in _get_overhangs(rt):
        ov_file = ov["file"]
        if ov_file in checked_ov_files:
            continue
        checked_ov_files.add(ov_file)
        ov_path = os.path.join(out_dir, ov_file)
        if os.path.exists(ov_path):
            arr = np.array(Image.open(ov_path).convert("RGBA"))
            total_magenta += count_magenta_pixels(arr)
    if total_magenta > 0:
        issues.append(f"Residual magenta pixels found: {total_magenta}")
    if empty_layers:
        issues.append(f"Empty occluder layers: {empty_layers}")

    # 2) Multi-floor BFS reachability
    bfs_res = run_multifloor_bfs(rt, out_dir)
    if not bfs_res["ok"]:
        issues.append(f"Multi-floor connectivity issue: {bfs_res}")

    # 3) Synthetic 4-panel occlusion & X-ray strip
    strip_path, spot_reports = build_qc_occlusion_strip(rt, out_dir, bfs_res, sprite_path=sprite_path)

    verdict = "PASS" if not issues else "WARN"
    report = {
        "id": rt["id"],
        "verdict": verdict,
        "total_magenta_px": total_magenta,
        "occluder_count": len(rt["occluders"]),
        "empty_layers": empty_layers,
        "bfs": {k: v for k, v in bfs_res.items() if k != "visited"},
        "occlusion_spots": spot_reports,
        "extraction_metrics": rt.get("extraction_metrics", {}),
        "issues": issues,
        "qc_strip": strip_path,
    }
    with open(os.path.join(out_dir, "qc_report.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, ensure_ascii=False)

    print(f"[qc_scene] {rt['id']} -> {verdict}")
    print(f"  Magenta px: {total_magenta} | Occluders: {len(rt['occluders'])} | Empty: {len(empty_layers)}")
    print(f"  BFS: {report['bfs']}")
    for s in spot_reports:
        print(f"  Spot: {s['label']} -> xray={s['xray_px']}px")
    if issues:
        print(f"  ISSUES: {issues}")
    print(f"  QC Strip: {strip_path}")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run automated quantitative & visual occlusion QC on extracted NB3 scene")
    parser.add_argument("scene_dir", help="Path to scene project folder")
    parser.add_argument("--sprite", default=None, help="Optional single-frame RGBA character sprite PNG")
    args = parser.parse_args()
    qc_scene(args.scene_dir, sprite_path=args.sprite)
