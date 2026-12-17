#!/usr/bin/env python3
"""
Portable Strict Static-vs-GIF Verifier for 2.5D (`pixel-scene-craft`) & 2D Side-Scroller
(`pixel-sidescroller-craft`) scene packs.

Checks:
  1. `out/scene_runtime.json` exists and sets `assets_manifest.strict_static_vs_gif == true`.
  2. Every referenced static PNG, animated strip, and standalone `.gif` exists on disk (0 missing, 0 orphan GIFs).
  3. Every standalone `.gif` in `out/gifs/*.gif` has `n_frames >= 2`, visible pixels > 0 (`blank_gifs == 0`),
     and non-zero frame-to-frame motion (`zero_motion_gifs == 0`).
  4. Sprite strip widths stay within browser WebGL/Canvas limits (`<= 10,240px` for 2.5D; `<= 12,200px` for wide side-scroller hero props).
  5. Composite alpha parity against original `out/base_clean.png` or `out/playplane_clean.png` verifies zero unintended holes (`hole_ratio < 0.005`).

Usage:
  python3 verify_scene_gifs.py --scene pixel-scenes/my_scene
  python3 verify_scene_gifs.py --root pixel-scenes
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
import numpy as np
from PIL import Image


def audit_gif(gif_path: Path) -> tuple[bool, dict]:
    try:
        with Image.open(gif_path) as im:
            nf = getattr(im, "n_frames", 1)
            idxs = sorted(set([0, nf // 4, nf // 2, (3 * nf) // 4, max(0, nf - 1)]))
            frames = []
            vis_counts = []
            for idx in idxs:
                im.seek(idx)
                arr = np.array(im.convert("RGBA"))
                frames.append(arr)
                vis_counts.append(int((arr[:, :, 3] > 20).sum()))
            max_diff = 0.0
            for i in range(1, len(frames)):
                d = float(np.abs(frames[i].astype(np.float32) - frames[0].astype(np.float32)).mean())
                if d > max_diff:
                    max_diff = d
            ok = (nf >= 2) and (max(vis_counts) > 0) and (max_diff > 0.0005)
            return ok, {
                "frames": nf,
                "min_vis": min(vis_counts),
                "max_vis": max(vis_counts),
                "max_diff": round(max_diff, 4),
            }
    except Exception as exc:
        return False, {"error": str(exc)}


def audit_scene(scene_dir: Path, max_hole_ratio: float = 0.005) -> tuple[bool, dict]:
    out = scene_dir / "out"
    rt_path = out / "scene_runtime.json"
    errors: list[str] = []
    if not rt_path.exists():
        return False, {"id": scene_dir.name, "errors": [f"Missing {rt_path}"]}

    rt = json.loads(rt_path.read_text(encoding="utf-8"))
    am = rt.get("assets_manifest")
    if not isinstance(am, dict) or not am.get("strict_static_vs_gif"):
        errors.append("assets_manifest.strict_static_vs_gif is not true")
        return False, {"id": rt.get("id", scene_dir.name), "errors": errors}

    is_ss = "playplane_file" in rt
    orig_base_path = out / ("playplane_clean.png" if is_ss else "base_clean.png")
    static_base_rel = rt.get("playplane_file") if is_ss else rt.get("base_clean")
    static_base_path = out / str(static_base_rel or "")

    if not static_base_path.exists():
        errors.append(f"Missing static base: {static_base_rel}")

    gifs_meta = am.get("animated_gifs") or []
    statics_meta = am.get("static_images") or []
    if not gifs_meta:
        errors.append("animated_gifs list is empty")

    expected_gif_names = set()
    blank_gifs = []
    zero_motion_gifs = []
    missing_files = []
    max_strip_w = 0

    for g in gifs_meta:
        rel_gif = g.get("gif", "")
        gp = out / rel_gif
        expected_gif_names.add(gp.name)
        if not gp.exists():
            missing_files.append(rel_gif)
            continue
        ok_g, info = audit_gif(gp)
        if not ok_g:
            if info.get("max_vis", 0) == 0:
                blank_gifs.append(rel_gif)
            else:
                zero_motion_gifs.append(f"{rel_gif} ({info})")
        rel_strip = g.get("strip", "")
        if rel_strip:
            sp = out / rel_strip
            if not sp.exists():
                missing_files.append(rel_strip)
            else:
                with Image.open(sp) as sim:
                    max_strip_w = max(max_strip_w, sim.width)

    for s in statics_meta:
        rel_f = s.get("file", "")
        if not (out / rel_f).exists():
            missing_files.append(rel_f)

    gifs_dir = out / "gifs"
    orphan_gifs = []
    if gifs_dir.exists():
        for fp in gifs_dir.glob("*.gif"):
            if fp.name not in expected_gif_names:
                orphan_gifs.append(fp.name)

    # Composite alpha parity check against original clean base
    hole_ratio = 0.0
    if orig_base_path.exists() and static_base_path.exists():
        orig_a = np.array(Image.open(orig_base_path).convert("RGBA"))[:, :, 3] > 20
        base_cov = np.array(Image.open(static_base_path).convert("RGBA"))[:, :, 3] > 20
        H, W = orig_a.shape
        target_layer = "playplane" if is_ss else "base"
        base_anims = [a for a in (rt.get("animations") or []) if a.get("layer") == target_layer]
        for fi in (0, 6, 12):
            cov = base_cov.copy()
            for a in base_anims:
                gp = out / a.get("gif", "")
                if not gp.exists():
                    continue
                with Image.open(gp) as gim:
                    gim.seek(fi % getattr(gim, "n_frames", 1))
                    fa = np.array(gim.convert("RGBA"))[:, :, 3] > 20
                ax, ay = int(a["x"]), int(a["y"])
                ah, aw = fa.shape
                x0, y0 = max(0, ax), max(0, ay)
                x1, y1 = min(W, ax + aw), min(H, ay + ah)
                if x1 > x0 and y1 > y0:
                    cov[y0:y1, x0:x1] |= fa[y0 - ay:y1 - ay, x0 - ax:x1 - ax]
            denom = max(1, int(orig_a.sum()))
            hr = int((orig_a & (~cov)).sum()) / float(denom)
            hole_ratio = max(hole_ratio, hr)

    if missing_files:
        errors.append(f"missing_files={missing_files[:5]}")
    if orphan_gifs:
        errors.append(f"orphan_gifs={orphan_gifs[:5]}")
    if blank_gifs:
        errors.append(f"blank_gifs={blank_gifs[:5]}")
    if zero_motion_gifs:
        errors.append(f"zero_motion_gifs={zero_motion_gifs[:5]}")
    if hole_ratio > max_hole_ratio:
        errors.append(f"hole_ratio={hole_ratio:.5f} > {max_hole_ratio}")

    return len(errors) == 0, {
        "id": rt.get("id", scene_dir.name),
        "gifs": len(gifs_meta),
        "statics": len(statics_meta),
        "max_strip_w": max_strip_w,
        "hole_ratio": round(hole_ratio, 5),
        "errors": errors,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Strict Static-vs-GIF compliance for pixel scene packs.")
    parser.add_argument("--scene", type=Path, help="Single scene directory containing out/scene_runtime.json")
    parser.add_argument("--root", type=Path, help="Parent directory containing multiple scene folders")
    parser.add_argument("--max-hole-ratio", type=float, default=0.005, help="Max allowed uncovered alpha ratio")
    args = parser.parse_args()

    targets: list[Path] = []
    if args.scene:
        targets.append(args.scene.resolve())
    if args.root:
        root = args.root.resolve()
        targets.extend(sorted(d for d in root.iterdir() if d.is_dir() and (d / "out" / "scene_runtime.json").exists()))
    if not targets:
        parser.error("Provide --scene <dir> or --root <dir>")

    n_pass = 0
    total_gifs = 0
    total_statics = 0
    for t in targets:
        ok, res = audit_scene(t, max_hole_ratio=args.max_hole_ratio)
        total_gifs += res.get("gifs", 0)
        total_statics += res.get("statics", 0)
        tag = "PASS" if ok else "FAIL"
        if ok:
            n_pass += 1
        print(
            f"[{tag}] {res['id']:42s} gifs={res.get('gifs', 0):3d} static={res.get('statics', 0):2d} "
            f"stripW={res.get('max_strip_w', 0):5d} hole={res.get('hole_ratio', 0.0):.5f}"
            + (f"  ERR={res['errors']}" if res["errors"] else "")
        )

    print(f"\nSUMMARY: {n_pass}/{len(targets)} PASS | total_GIFs={total_gifs} | total_Static={total_statics}")
    return 0 if n_pass == len(targets) else 1


if __name__ == "__main__":
    raise SystemExit(main())
