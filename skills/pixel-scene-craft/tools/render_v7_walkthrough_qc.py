"""
NB3 Pixel Scene Craft V7 — Exact Engine-Parity Walkthrough QC & Drag-Proof Renderer
====================================================================================
Reproduces scene-engine.js's exact multi-floor depth sorting, overhang rendering,
warm translucent natural X-ray silhouette, animated prop strips, and warm lights to produce:
  1. `out/qc_v7_walkthrough_6shots.png` — 6 Cayden-style zoomed gameplay close-ups
  2. `out/qc_v7_drag_proof.png`         — Before/After live drag-and-drop proof
  3. `out/anim/scene_walkthrough_demo.gif` — Live character multi-floor walkthrough GIF!
"""
import json
import math
import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont


def project_iso(wx, wy, wz, origin, scale):
    ox, oy = origin
    return ox + (wx - wz) * scale, oy + (wx + wz) * 0.5 * scale - wy * scale


def unproject_iso(sx, sy, wy, origin, scale):
    ox, oy = origin
    dx = (sx - ox) / scale
    dy = (sy - oy + wy * scale) / scale
    return 0.5 * (dx + 2.0 * dy), 0.5 * (2.0 * dy - dx)


def is_layer_in_front(lay, p_wx, p_wz, p_floor):
    o_floor = lay["floor"]
    if isinstance(p_floor, int) and isinstance(o_floor, int):
        if o_floor > p_floor:
            return True
        if o_floor < p_floor:
            return False
    if o_floor == "stairs":
        if p_floor == "stairs":
            return True
        if isinstance(p_floor, int):
            if p_floor >= 2:
                return False
    pts = lay.get("baseline_world", [])
    if not pts:
        return False
    bias = float(lay.get("sort_bias", 0.0))
    p_u = p_wx - p_wz
    p_d = p_wx + p_wz
    if len(pts) == 1:
        return pts[0][0] + pts[0][1] + bias > p_d
    best_d = None
    for i in range(len(pts) - 1):
        u0 = pts[i][0] - pts[i][1]; d0 = pts[i][0] + pts[i][1]
        u1 = pts[i + 1][0] - pts[i + 1][1]; d1 = pts[i + 1][0] + pts[i + 1][1]
        if min(u0, u1) - 0.5 <= p_u <= max(u0, u1) + 0.5:
            t = 0.5 if abs(u1 - u0) < 1e-5 else max(0.0, min(1.0, (p_u - u0) / (u1 - u0)))
            sd = d0 + t * (d1 - d0)
            if best_d is None or sd > best_d:
                best_d = sd
    if best_d is not None:
        return best_d + bias > p_d
    near = min(pts, key=lambda q: abs((q[0] - q[1]) - p_u))
    return near[0] + near[1] + bias > p_d


class V7SceneRenderer:
    def __init__(self, scene_dir: Path, char_sheet: Path):
        self.out = scene_dir / "out"
        self.rt = json.loads((self.out / "scene_runtime.json").read_text(encoding="utf-8"))
        self.W, self.H = self.rt["grid"]
        self.origin = self.rt["origin"]
        self.scale = float(self.rt["scale"])
        self.c_scale = float(self.rt.get("character_scale", 1.45))
        self.floor_y = {fl["id"]: float(fl["y"]) for fl in self.rt["floors"]}
        self.paper = Image.new("RGBA", (self.W, self.H), (246, 240, 228, 255))
        self.base_clean = Image.alpha_composite(self.paper, Image.open(self.out / self.rt["base_clean"]).convert("RGBA"))
        self.char_sheet = Image.open(char_sheet).convert("RGBA")
        self.layer_imgs = {}
        self.anim_imgs = {}
        for occ in self.rt["occluders"]:
            self.layer_imgs[occ["name"]] = Image.open(self.out / occ["file"]).convert("RGBA")
            if occ.get("anim_sheet"):
                self.anim_imgs[occ["name"]] = Image.open(self.out / occ["anim_sheet"]["file"]).convert("RGBA")
        self.overhangs = {}
        for ov in self.rt.get("overhangs", []):
            self.overhangs[ov["floor"]] = (ov, Image.open(self.out / ov["file"]).convert("RGBA"))
        self.fg_anims = []
        for an in self.rt.get("animations", []):
            if an.get("layer") == "fg" and an.get("file"):
                self.fg_anims.append((an, Image.open(self.out / an["file"]).convert("RGBA")))

    def _get_layer_tile(self, occ, fi: int):
        ash = occ.get("anim_sheet")
        if ash and occ["name"] in self.anim_imgs:
            f = fi % ash["frames"]
            im = self.anim_imgs[occ["name"]].crop((f * ash["w"], 0, (f + 1) * ash["w"], ash["h"]))
            return im, occ["x"] + ash.get("dx", 0), occ["y"] + ash.get("dy", 0)
        return self.layer_imgs[occ["name"]], occ["x"], occ["y"]

    def render_frame(self, p_floor, sx: float, sy: float, dir_row: int = 0, walk_col: int = 0,
                     fi: int = 0, stair_id: str | None = None, custom_offsets=None) -> Image.Image:
        """Render full 1344x756 scene with exact engine depth-sort + overhang + warm natural X-ray."""
        custom_offsets = custom_offsets or {}
        if isinstance(p_floor, int):
            p_wy = self.floor_y[p_floor]
        else:
            p_wy = self.floor_y[1] if stair_id == "stair_upper" else self.floor_y[0]
        p_wx, p_wz = unproject_iso(sx, sy, p_wy, self.origin, self.scale)

        # Build isolated player buffer
        cell = 64
        sprite = self.char_sheet.crop((walk_col * cell, dir_row * cell, (walk_col + 1) * cell, (dir_row + 1) * cell))
        dw, dh = int(round(cell * self.c_scale)), int(round(cell * self.c_scale))
        sprite_s = sprite.resize((dw, dh), Image.Resampling.NEAREST)
        dfx, dfy = int(round(32 * self.c_scale)), int(round(58 * self.c_scale))
        psx, psy = int(round(sx)), int(round(sy))

        player_buf = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
        player_buf.paste(sprite_s, (psx - dfx, psy - dfy), sprite_s)

        canvas = self.base_clean.copy()
        occ_mask = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))

        def draw_layer(occ, add_xray: bool):
            im, lx, ly = self._get_layer_tile(occ, fi)
            ox, oy = custom_offsets.get(occ["name"], (0, 0))
            lx += ox; ly += oy
            canvas.alpha_composite(im, (lx, ly))
            if add_xray and occ.get("xray", True):
                occ_mask.alpha_composite(im, (lx, ly))

        def draw_player():
            # Soft contact shadow
            sh = Image.new("RGBA", (self.W, self.H), (0, 0, 0, 0))
            sdr = ImageDraw.Draw(sh)
            rx = max(5, int(round(9 * self.c_scale)))
            ry = max(3, int(round(4.2 * self.c_scale)))
            sdr.ellipse([psx - rx, psy - ry, psx + rx, psy + ry], fill=(24, 18, 16, 82))
            canvas.alpha_composite(sh)
            canvas.alpha_composite(player_buf)

        # Group occluders by floor
        by_floor = {}
        stair_rails = []
        for occ in self.rt["occluders"]:
            if occ["floor"] == "stairs":
                stair_rails.append(occ)
            else:
                by_floor.setdefault(occ["floor"], []).append(occ)
        for arr in by_floor.values():
            arr.sort(key=lambda o: o.get("sort_depth_avg", 0))
        sorted_floors = sorted(set(list(by_floor.keys()) + list(self.overhangs.keys())))

        def draw_upper_over(fid):
            if fid in self.overhangs:
                ov, ovim = self.overhangs[fid]
                canvas.alpha_composite(ovim, (ov["x"], ov["y"]))
                occ_mask.alpha_composite(ovim, (ov["x"], ov["y"]))
                for l in by_floor.get(fid, []):
                    if l.get("draggable"):
                        draw_layer(l, True)
            else:
                for l in by_floor.get(fid, []):
                    draw_layer(l, True)

        if isinstance(p_floor, int):
            for fid in sorted_floors:
                if fid >= p_floor:
                    break
                for l in by_floor.get(fid, []):
                    if l.get("draggable") or l.get("anim_sheet"):
                        draw_layer(l, False)
            cur = by_floor.get(p_floor, [])
            for l in cur:
                if not is_layer_in_front(l, p_wx, p_wz, p_floor):
                    if l.get("draggable") or l.get("anim_sheet"):
                        draw_layer(l, False)
            draw_player()
            for l in cur:
                if is_layer_in_front(l, p_wx, p_wz, p_floor):
                    draw_layer(l, True)
            for sr in stair_rails:
                if p_floor == 0 and is_layer_in_front(sr, p_wx, p_wz, 0):
                    draw_layer(sr, True)
            for fid in sorted_floors:
                if fid > p_floor:
                    draw_upper_over(fid)
        else:
            # On stairs
            for fid in (0, 2):
                for l in by_floor.get(fid, []):
                    if l.get("draggable") and (fid == 2 or not is_layer_in_front(l, p_wx, p_wz, 0)):
                        draw_layer(l, False)
            draw_player()
            for sr in stair_rails:
                if not stair_id or sr.get("stair_id") == stair_id:
                    draw_layer(sr, True)
            for l in by_floor.get(0, []):
                if is_layer_in_front(l, p_wx, p_wz, 0):
                    draw_layer(l, True)

        # Warm natural translucent X-ray silhouette where player is occluded!
        p_arr = np.array(player_buf)
        o_arr = np.array(occ_mask)
        overlap = (p_arr[:, :, 3] > 60) & (o_arr[:, :, 3] > 60)
        if overlap.any():
            c_arr = np.array(canvas).astype(np.float32)
            # Subtle warm-tinted 38% silhouette blend (Cayden / Witchbrook aesthetic!)
            prgb = p_arr[:, :, :3].astype(np.float32) * 0.86 + np.array([255.0, 240.0, 208.0]) * 0.14
            alpha = 0.38
            c_arr[overlap, :3] = c_arr[overlap, :3] * (1.0 - alpha) + prgb[overlap] * alpha
            canvas = Image.fromarray(np.clip(c_arr, 0, 255).astype(np.uint8), "RGBA")

        # Composite localized V7.1 foreground living strips (breathing sunbeams, motes, lanterns, butterflies!)
        for an, ast in self.fg_anims:
            f = fi % an["frames"]
            tile = ast.crop((f * an["w"], 0, (f + 1) * an["w"], an["h"]))
            canvas.alpha_composite(tile, (an["x"], an["y"]))

        return canvas.convert("RGB")


def build_walkthrough_qc(scene_dir: Path, char_sheet: Path):
    r = V7SceneRenderer(scene_dir, char_sheet)
    out = scene_dir / "out"

    # 1. Six Intimate Cayden-Style Gameplay Occlusion Close-Ups (each cropped 420x236 -> crisp NN!)
    shots = [
        ("1. 1F 前庭古籍书架遮挡 + 暖透视剪影", 0, 574, 640, 0, 1, None, (370, 480, 790, 716)),
        ("2. 1F 睡莲喷泉 + 挂果柠檬树 + 红铜蒸馏吧台", 0, 560, 558, 1, 2, None, (235, 378, 695, 637)),
        ("3. 1F 钻入二楼悬挑下方 · 格栅茶角暖灯遮挡", 0, 998, 514, 0, 3, None, (775, 336, 1175, 561)),
        ("4. 攀爬双段旋转橡木梯 · 外侧木栏杆精准遮挡", "stairs", 864, 382, 2, 4, "stair_upper", (670, 224, 1070, 449)),
        ("5. 2F 中庭镂空铸铁栏杆 + 悬垂玻璃花球穿透", 2, 668, 258, 0, 2, None, (466, 106, 878, 338)),
        ("6. 2F 玻璃拱窗斜阳金光 · 炼金书桌与热茶蒸汽", 2, 372, 324, 1, 0, None, (195, 165, 615, 401)),
    ]

    tw, th = 640, 386
    grid_im = Image.new("RGB", (tw * 2 + 24, th * 3 + 32), (24, 22, 20))
    gdr = ImageDraw.Draw(grid_im)
    try:
        font = ImageFont.truetype("C:/Windows/Fonts/msyhbd.ttc", 16)
    except Exception:
        font = ImageFont.load_default()

    for idx, (label, fl, sx, sy, drow, wcol, stid, box) in enumerate(shots):
        full = r.render_frame(fl, sx, sy, dir_row=drow, walk_col=wcol, fi=idx * 4, stair_id=stid)
        crop = full.crop(box)
        # Keep crisp nearest-neighbor scaling!
        sc = min((tw - 12) / crop.width, (th - 34) / crop.height)
        nw, nh = int(crop.width * sc), int(crop.height * sc)
        rcrop = crop.resize((nw, nh), Image.Resampling.NEAREST)
        row, col = idx // 2, idx % 2
        px0 = 8 + col * (tw + 8)
        py0 = 8 + row * (th + 8)
        gdr.rectangle([px0, py0, px0 + tw, py0 + th], fill=(34, 31, 28), outline=(92, 78, 56), width=2)
        grid_im.paste(rcrop, (px0 + (tw - nw) // 2, py0 + 28 + (th - 32 - nh) // 2))
        gdr.text((px0 + 10, py0 + 5), label, fill=(252, 232, 182), font=font)

    grid_im.save(out / "qc_v7_walkthrough_6shots.png")
    print("Saved", out / "qc_v7_walkthrough_6shots.png")

    # 2. Live Drag-and-Drop Proof (Before vs After moving 4 major props to prove zero ghosts!)
    before = r.render_frame(0, 672, 586, dir_row=0, walk_col=0, fi=0)
    offsets = {
        "lotus_fountain": (-92, 38),
        "lemon_tree_planter": (198, 128),
        "alchemy_desk_2f": (-62, -32),
        "curved_bench": (62, 58),
    }
    after = r.render_frame(0, 672, 586, dir_row=0, walk_col=0, fi=6, custom_offsets=offsets)
    dw_p, dh_p = 672, 378
    dp = Image.new("RGB", (dw_p * 2 + 24, dh_p + 44), (24, 22, 20))
    ddr = ImageDraw.Draw(dp)
    dp.paste(before.resize((dw_p, dh_p), Image.Resampling.NEAREST), (8, 36))
    dp.paste(after.resize((dw_p, dh_p), Image.Resampling.NEAREST), (dw_p + 16, 36))
    ddr.text((14, 10), "拖拽前：原始布局（八角喷泉 / 柠檬树 / 弧形长椅 / 二楼炼金桌）", fill=(252, 232, 182), font=font)
    ddr.text((dw_p + 22, 10), "拖拽后：4 件大型道具自由移位 — 露出完整马赛克地砖与斜阳木地板（零重影！）", fill=(156, 236, 188), font=font)
    dp.save(out / "qc_v7_drag_proof.png")
    print("Saved", out / "qc_v7_drag_proof.png")

    # 3. Live Playable Multi-Floor Walkthrough GIF (48 frames @ 10 FPS — Cayden-style follow camera!)
    # Waypoints: (floor, sx, sy, dir_row, stair_id)
    waypoints = [
        # Start behind front-left bookshelf (proves bookshelf occlusion!) -> walk out past fountain
        (0, 560, 636, 1, None),
        (0, 650, 595, 1, None),
        (0, 760, 560, 1, None),
        (0, 845, 550, 2, None),
        # Climb lower curved oak stairs behind stair_rail_lower
        ("stairs", 872, 488, 2, "stair_lower"),
        ("stairs", 894, 422, 2, "stair_lower"),
        # Turn onto upper curved stairs behind stair_rail_upper
        ("stairs", 868, 355, 3, "stair_upper"),
        ("stairs", 842, 286, 3, "stair_upper"),
        # Walk along 2F center grimoire balcony BEHIND wrought-iron spindles & hanging terrariums!
        (2, 745, 272, 3, None),
        (2, 668, 246, 3, None),
        (2, 575, 282, 3, None),
        # Arrive in 2F sunlit alchemy gallery beside desk in diagonal golden sunbeams!
        (2, 455, 342, 3, None),
        (2, 378, 336, 0, None),
    ]
    # Subdivide smoothly into 48 frames with smooth follow camera!
    seq = []
    segs = len(waypoints) - 1
    total_f = 48
    for fi in range(total_f):
        t = (fi / float(total_f - 1)) * segs
        si = min(segs - 1, int(t))
        u = t - si
        f0, x0, y0, d0, st0 = waypoints[si]
        f1, x1, y1, d1, st1 = waypoints[si + 1]
        sx = x0 + (x1 - x0) * u
        sy = y0 + (y1 - y0) * u
        fl = f0 if u < 0.5 else f1
        stid = st0 if fl == "stairs" else (st1 if f1 == "stairs" else None)
        if fl == "stairs" and not stid:
            stid = st0 or st1
        seq.append((fl, sx, sy, d0, fi % 8, stid))

    # Smooth follow camera framing a crisp 672x378 (exact 16:9 native 1:1 crop!) around our witch!
    vw, vh = 672, 378
    cam_x, cam_y = seq[0][1], seq[0][2] - 28
    walk_frames = []
    for fi, (fl, sx, sy, drow, wcol, stid) in enumerate(seq):
        full = r.render_frame(fl, sx, sy, dir_row=drow, walk_col=wcol, fi=fi % 24, stair_id=stid)
        cam_x += (sx - cam_x) * 0.25
        cam_y += ((sy - 28) - cam_y) * 0.25
        cx0 = int(round(max(120, min(r.W - 120 - vw, cam_x - vw * 0.5))))
        cy0 = int(round(max(40, min(r.H - 20 - vh, cam_y - vh * 0.5))))
        walk_frames.append(full.crop((cx0, cy0, cx0 + vw, cy0 + vh)).resize((560, 315), Image.Resampling.NEAREST))

    pref = walk_frames[0].quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    wq = [f.quantize(palette=pref, dither=Image.Dither.NONE) for f in walk_frames]
    demo_gif = out / "anim/scene_walkthrough_demo.gif"
    wq[0].save(demo_gif, save_all=True, append_images=wq[1:], duration=110, loop=0, optimize=True)
    print(f"Saved {demo_gif} ({demo_gif.stat().st_size // 1024} KB, {len(wq)} frames)")


if __name__ == "__main__":
    build_walkthrough_qc(Path(sys.argv[1]), Path(sys.argv[2]))
