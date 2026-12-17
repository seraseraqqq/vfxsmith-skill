"""
NB3 Pixel Side-Scroller Craft V2 — Seamless Multi-Panel Panorama Stitcher (2304x756+)
=====================================================================================
Stitches West + East 1344x756 panels (with `overlap=384px` exact registration!) across ALL 4 raw passes:
  - west_master + east_master -> raw/master_full.png (2304x756)
  - west_bg_parallax + east_bg_parallax -> raw/bg_parallax.png (2304x756)
  - west_playplane_clean + east_playplane_clean -> raw/playplane_clean.png (2304x756, crisp hard cut on #FF00FF!)
  - west_props_fg + east_props_fg -> raw/props_and_fg.png (2304x756, crisp hard cut on #FF00FF!)
"""
import sys
from pathlib import Path
import numpy as np
from PIL import Image


def find_overlap_shift(wa: np.ndarray, ea: np.ndarray, ov: int = 384, max_s: int = 5):
    H, W = wa.shape[:2]
    wf = wa.astype(np.float32)
    ef = ea.astype(np.float32)
    best_sc, best_d = 1e18, (0, 0)
    for dy in range(-max_s, max_s + 1):
        for dx in range(-max_s, max_s + 1):
            y0 = max(0, dy); y1 = min(H, H + dy)
            x0 = max(0, dx); x1 = min(ov, ov + dx)
            sc = float(np.abs(wf[y0:y1, W - ov + x0:W - ov + x1] - ef[y0 - dy:y1 - dy, x0 - dx:x1 - dx]).mean())
            if sc < best_sc:
                best_sc = sc
                best_d = (dx, dy)
    return best_d, best_sc


def shift_rgb(arr: np.ndarray, dx: int, dy: int, fill=(255, 0, 255)) -> np.ndarray:
    if dx == 0 and dy == 0:
        return arr.copy()
    H, W = arr.shape[:2]
    out = np.zeros_like(arr)
    out[:, :] = fill
    y0d = max(0, dy); y1d = min(H, H + dy)
    x0d = max(0, dx); x1d = min(W, W + dx)
    out[y0d:y1d, x0d:x1d] = arr[y0d - dy:y1d - dy, x0d - dx:x1d - dx]
    return out


def stitch_pair(w_arr: np.ndarray, e_arr: np.ndarray, ov: int = 384, shift=(0, 0), feather: int = 24, fill=(0, 0, 0)):
    H, W = w_arr.shape[:2]
    PW = W + (W - ov)
    es = shift_rgb(e_arr, shift[0], shift[1], fill=fill)
    out = np.zeros((H, PW, 3), dtype=np.uint8)
    out[:, :W] = w_arr
    out[:, W:] = es[:, ov:]
    if feather > 0:
        # Feather inside the last `feather` pixels of overlap [W-feather .. W]
        a = np.linspace(0.0, 1.0, feather, dtype=np.float32)[None, :, None]
        out[:, W - feather:W] = np.clip(
            out[:, W - feather:W].astype(np.float32) * (1.0 - a) + es[:, ov - feather:ov].astype(np.float32) * a,
            0, 255
        ).astype(np.uint8)
    return out


def stitch_scene(scene_dir: Path, ov: int = 384):
    raw = scene_dir / "raw"
    wm = np.array(Image.open(raw / "west_master.jpg").convert("RGB"))
    em = np.array(Image.open(raw / "east_master.jpg").convert("RGB"))
    shift_m, sc_m = find_overlap_shift(wm, em, ov=ov)
    print(f"[STITCH] master:    shift={shift_m} meanDiff={sc_m:.2f}")
    Image.fromarray(stitch_pair(wm, em, ov=ov, shift=shift_m, feather=24), "RGB").save(raw / "master_full.png")

    wbg = np.array(Image.open(raw / "west_bg_parallax.jpg").convert("RGB"))
    ebg = np.array(Image.open(raw / "east_bg_parallax.jpg").convert("RGB"))
    shift_bg, sc_bg = find_overlap_shift(wbg, ebg, ov=ov)
    print(f"[STITCH] bg_para:   shift={shift_bg} meanDiff={sc_bg:.2f}")
    Image.fromarray(stitch_pair(wbg, ebg, ov=ov, shift=shift_bg, feather=32), "RGB").save(raw / "bg_parallax.png")

    # Crisp 0-feather hard join on magenta chroma-key passes (never create purple semi-blend along join!)
    wpp = np.array(Image.open(raw / "west_playplane_clean.jpg").convert("RGB"))
    epp = np.array(Image.open(raw / "east_playplane_clean.jpg").convert("RGB"))
    Image.fromarray(stitch_pair(wpp, epp, ov=ov, shift=shift_m, feather=0, fill=(255, 0, 255)), "RGB").save(raw / "playplane_clean.png")

    wpr = np.array(Image.open(raw / "west_props_fg.jpg").convert("RGB"))
    epr = np.array(Image.open(raw / "east_props_fg.jpg").convert("RGB"))
    Image.fromarray(stitch_pair(wpr, epr, ov=ov, shift=shift_m, feather=0, fill=(255, 0, 255)), "RGB").save(raw / "props_and_fg.png")
    print(f"[STITCH] Saved 4 stitched {wm.shape[1] + wm.shape[1] - ov}x{wm.shape[0]} PNG passes in {raw}!")


if __name__ == "__main__":
    stitch_scene(Path(sys.argv[1]))
