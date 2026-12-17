#!/usr/bin/env python3
"""
Deterministic sync tool for `pixel-scenes/manifest.json` (V7.3 Strict Static-vs-GIF Separation).

Scans every scene entry in `pixel-scenes/manifest.json`, reads each scene's
`out/scene_runtime.json` (`assets_manifest`), updates per-scene counts
(`strict_static_vs_gif`, `animated_gif_count`, `static_image_count`, `punched_moving_px`,
`animated`, `preview_gif`, `static_base`), and updates top-level manifest summary fields
without losing any existing scene titles, themes, highlights, ordering, or metadata.

Usage:
    python tools/sync-pixel-scenes-manifest.py [--dry-run] [--strict] [--verbose]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


REPO_ROOT = Path.cwd()
DEFAULT_MANIFEST = REPO_ROOT / "pixel-scenes" / "manifest.json"


def resolve_runtime_path(scene: dict, repo_root: Path) -> Path:
    runtime_ref = str(scene.get("runtime") or "").strip()
    if runtime_ref:
        rel = runtime_ref.lstrip("/\\")
        cand = repo_root / rel
        if cand.exists():
            return cand
    sid = str(scene.get("id") or "").strip()
    return repo_root / "pixel-scenes" / sid / "out" / "scene_runtime.json"


def sync_manifest(manifest_path: Path, repo_root: Path, dry_run: bool = False, strict: bool = False, verbose: bool = False) -> int:
    if not manifest_path.exists():
        print(f"[ERROR] Manifest not found: {manifest_path}", file=sys.stderr)
        return 2

    raw_text = manifest_path.read_text(encoding="utf-8")
    manifest = json.loads(raw_text)
    scenes = manifest.get("scenes")
    if not isinstance(scenes, list):
        print("[ERROR] Invalid manifest: missing 'scenes' list.", file=sys.stderr)
        return 2

    missing_runtime: list[str] = []
    missing_strict: list[str] = []
    zero_gif_scenes: list[str] = []

    strict_count = 0
    total_gifs = 0
    total_statics = 0
    total_punched = 0
    updated_scenes = 0

    for sc in scenes:
        sid = str(sc.get("id") or "unknown")
        rt_path = resolve_runtime_path(sc, repo_root)
        if not rt_path.exists():
            missing_runtime.append(sid)
            if verbose:
                print(f"  [MISS] {sid}: runtime not found ({rt_path})")
            continue

        rt = json.loads(rt_path.read_text(encoding="utf-8"))
        am = rt.get("assets_manifest")

        if isinstance(am, dict):
            is_strict = bool(am.get("strict_static_vs_gif", False))
            gifs_list = am.get("animated_gifs") if isinstance(am.get("animated_gifs"), list) else []
            statics_list = am.get("static_images") if isinstance(am.get("static_images"), list) else []
            gif_cnt = int(am.get("animated_gif_count", len(gifs_list)))
            static_cnt = int(am.get("static_image_count", len(statics_list)))
            punched_px = am.get("punched_moving_px")

            sc["strict_static_vs_gif"] = is_strict
            sc["animated_gif_count"] = gif_cnt
            sc["static_image_count"] = static_cnt
            if isinstance(punched_px, (int, float)):
                sc["punched_moving_px"] = int(punched_px)
                total_punched += int(punched_px)

            if is_strict:
                strict_count += 1
            else:
                missing_strict.append(sid)

            if gif_cnt <= 0:
                zero_gif_scenes.append(sid)

            total_gifs += gif_cnt
            total_statics += static_cnt
            updated_scenes += 1

            if verbose:
                status_tag = "OK" if is_strict else "PARTIAL"
                print(f"  [{status_tag:7s}] {sid:42s} | {gif_cnt:2d} GIF | {static_cnt:2d} PNG | punched={punched_px or 0}")
        else:
            missing_strict.append(sid)
            if verbose:
                print(f"  [LEGACY ] {sid:42s} | no assets_manifest yet")

        if rt.get("animated") is True or sc.get("animated_gif_count", 0) > 0:
            sc["animated"] = True

        rt_preview = rt.get("preview_gif")
        if isinstance(rt_preview, str) and rt_preview.strip():
            sc["preview_gif"] = f"/pixel-scenes/{sid}/out/{rt_preview.lstrip('/')}"

        rt_base = rt.get("base_clean")
        if isinstance(rt_base, str) and rt_base.startswith("static/"):
            sc["static_base"] = f"/pixel-scenes/{sid}/out/{rt_base.lstrip('/')}"

    total_scenes = len(scenes)
    painted_count = sum(1 for s in scenes if s.get("render_status") == "painted")
    animated_count = sum(1 for s in scenes if s.get("animated") is True)
    ground_count = sum(1 for s in scenes if s.get("is_ground") is True)
    all_strict = total_scenes > 0 and strict_count == total_scenes

    # Rebuild top-level dict with clean deterministic key order while preserving any extra keys
    new_manifest: dict = {}
    new_manifest["version"] = "7.3.0" if strict_count > 0 else manifest.get("version", "7.2.1")
    new_manifest["skill"] = "nb3-pixel-scene-craft@7.3" if strict_count > 0 else manifest.get("skill", "nb3-pixel-scene-craft@7.2")
    new_manifest["total_scenes"] = total_scenes
    new_manifest["painted_count"] = painted_count
    new_manifest["animated_count"] = animated_count
    new_manifest["ground_count"] = ground_count
    new_manifest["strict_static_vs_gif"] = all_strict
    new_manifest["strict_static_vs_gif_count"] = strict_count
    new_manifest["total_animated_gifs"] = total_gifs
    new_manifest["total_static_images"] = total_statics
    new_manifest["total_punched_moving_px"] = total_punched

    for k, v in manifest.items():
        if k not in new_manifest and k not in ("themes", "scenes"):
            new_manifest[k] = v

    if "themes" in manifest:
        new_manifest["themes"] = manifest["themes"]
    new_manifest["scenes"] = scenes

    mode_label = "DRY-RUN" if dry_run else "WRITE"
    print(f"[{mode_label}] pixel-scenes manifest sync summary:")
    print(f"  Manifest path              : {manifest_path}")
    print(f"  Version / Skill            : {new_manifest['version']} / {new_manifest['skill']}")
    print(f"  Total scenes               : {total_scenes} (painted={painted_count}, animated={animated_count}, ground={ground_count})")
    print(f"  strict_static_vs_gif scenes: {strict_count} / {total_scenes} (all_strict={all_strict})")
    print(f"  Total standalone GIFs      : {total_gifs}")
    print(f"  Total pure static PNGs     : {total_statics}")
    print(f"  Total punched moving px    : {total_punched:,}")
    if missing_runtime:
        print(f"  Missing runtimes ({len(missing_runtime)}): {', '.join(missing_runtime[:10])}")
    if missing_strict:
        print(f"  Not strict yet ({len(missing_strict)}): {', '.join(missing_strict[:10])}{' ...' if len(missing_strict) > 10 else ''}")
    if zero_gif_scenes:
        print(f"  Zero-GIF scenes ({len(zero_gif_scenes)}): {', '.join(zero_gif_scenes[:10])}")

    if not dry_run:
        out_text = json.dumps(new_manifest, ensure_ascii=False, indent=2) + "\n"
        manifest_path.write_text(out_text, encoding="utf-8")
        print(f"[OK] Updated {manifest_path} ({len(out_text):,} bytes).")

    if strict and (missing_runtime or missing_strict or zero_gif_scenes):
        print("[FAIL] --strict check failed: not all scenes pass strict_static_vs_gif with >=1 GIF.", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Sync pixel-scenes/manifest.json from per-scene assets_manifest.")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST, help="Path to pixel-scenes/manifest.json")
    parser.add_argument("--repo-root", type=Path, default=None, help="Optional workspace root (defaults to manifest parent's parent)")
    parser.add_argument("--dry-run", action="store_true", help="Report counts without writing manifest.json")
    parser.add_argument("--strict", action="store_true", help="Exit non-zero unless 100%% of scenes are strict_static_vs_gif with >=1 GIF")
    parser.add_argument("--verbose", action="store_true", help="Print per-scene counts")
    args = parser.parse_args()
    manifest_resolved = args.manifest.resolve()
    repo_root = args.repo_root.resolve() if args.repo_root else manifest_resolved.parent.parent
    return sync_manifest(manifest_resolved, repo_root, dry_run=args.dry_run, strict=args.strict, verbose=args.verbose)


if __name__ == "__main__":
    raise SystemExit(main())
