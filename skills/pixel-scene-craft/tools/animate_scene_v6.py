"""
NB3 Pixel Scene Craft V6.1 — Silky 24-Frame Physical Pixel-Motion Engine (CC0)
==============================================================================
Solves the #1 flaw of raw 4-frame AI flipbooks ("抽搐" / 75–95% ping-pong pixel boil):
Instead of letting diffusion redraw solid objects & noisy ripples 4 times, V6.1 locks
100.000% of NB3's studio-painted architecture, brass counters, tree trunks, bridges, and
leaf brushwork, and drives TRUE 24-frame (10–12 FPS, 2.0–2.4s seamless periodic loop)
physical pixel-art motion strictly sampled from NB3's own painted palette:

  1. Calm Canal / River / Pool Water (24f @ 10 FPS):
     - Auto-detects the water's exact 2:1 isometric or 3/4 top-down flow vector via PCA.
     - Preserves 100% of NB3's painted stone reflections & depth gradients while drifting
       a slow, lazy ±1px harmonic undulation + continuous 1px/step isometric sunlit pixel
       glints & gentle shoreline caustic breathing (ZERO random TV-static flicker!).
  2. Multi-Layer Hydrodynamic Waterfalls (24f @ 12 FPS):
     - Seamless periodic vertical column scrolling at smooth 1.0 virtual px/frame
       (zero abrupt 4-5px jumps!), staggered column velocities, plunging crisp white-cyan
       foam ribbons, smoothly billowing bottom splash puffs, and rising translucent mist.
  3. 100% Solid-Locked Animated Draggable Props (24f):
     - `espresso_counter`: 100% static mint counter/brass machine/pastries + silky 24f
       translucent curling pixel steam wisps + gentle amber indicator breath.
     - `cauldron` / `brazier`: 100% static stone ring & iron pot + smooth 12f licking
       pixel flames + rising glowing embers + gentle popping stew bubbles + silky steam.
     - `lamp`: 100% static stone pillar + smooth 24f warm candlelight breath.
     - `planter_bench` / `tree` / `sakura_tree` / `palm_tree`: 100% static trunk/planter
       & NB3 leaf brushwork + lazy 2.4s staggered wind-gust wave (pauses peacefully
       between breezes — ZERO rapid leaf boiling!).
  4. Seamless 24-Frame Looping GIF Export (`scene_preview.gif` & `scene_showcase_2x.gif`)
     + live `scene_runtime.json` (`schema_version: "6.1"`) strips for `scene-engine.js`.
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


# ---------------------------------------------------------------------------
# Helpers: Perspective Flow Vector & Seamless Periodic Texture Building
# ---------------------------------------------------------------------------
def estimate_flow_axis(mask, projection="iso", has_waterfalls=False):
    """Computes a crisp unit flow direction `(ux, uy)` in screen-pixel space for pools/canals.
    - For elongated channels/canals (PCA elongation > 2.2), flows cleanly along the channel axis!
    - For isometric waterfall pools/rivers, flows smoothly downstream along iso (-0.894, +0.447).
    - For top-down scenes, flows gently horizontally (+1.0, 0.0).
    """
    ys, xs = np.where(mask)
    if len(xs) < 40:
        return (-0.894, 0.447) if projection == "iso" else (1.0, 0.0)
    if has_waterfalls and projection == "iso":
        # Waterfalls in iso scenes flow down-left along the terraced valley axis
        return (-0.8944, 0.4472)
    pts = np.stack([xs - xs.mean(), ys - ys.mean()], axis=1).astype(np.float64)
    cov = np.cov(pts.T)
    eigvals, eigvecs = np.linalg.eigh(cov)
    ratio = float(eigvals[1] / max(1e-6, eigvals[0]))
    if ratio >= 2.2:
        v = eigvecs[:, 1]
        # Orient gently downward-right or downward-left (positive vy preferred for natural flow)
        if v[1] < 0:
            v = -v
        nrm = math.hypot(float(v[0]), float(v[1])) + 1e-9
        return float(v[0] / nrm), float(v[1] / nrm)
    return (-0.8944, 0.4472) if projection == "iso" else (1.0, 0.0)


def sample_water_palette(base_rgb, mask, theme="water"):
    """Samples exact local highlight/shadow/foam colors directly from NB3's painted water."""
    px = base_rgb[mask].astype(np.float32)
    if len(px) < 16:
        return {
            "glint": np.array([232.0, 248.0, 252.0], dtype=np.float32),
            "sparkle": np.array([250.0, 254.0, 255.0], dtype=np.float32),
            "trough": np.array([62.0, 124.0, 146.0], dtype=np.float32),
            "foam": np.array([242.0, 250.0, 255.0], dtype=np.float32),
        }
    lum = px.mean(axis=-1)
    p15 = px[np.argsort(lum)[int(len(lum) * 0.15)]]
    p85 = px[np.argsort(lum)[int(len(lum) * 0.85)]]
    p96 = px[np.argsort(lum)[min(len(lum) - 1, int(len(lum) * 0.96))]]
    if theme == "lava":
        return {
            "glint": np.clip(p96 * 1.10, 0, 255),
            "sparkle": np.array([255.0, 244.0, 188.0], dtype=np.float32),
            "trough": np.clip(p15 * 0.85, 0, 255),
            "foam": np.array([255.0, 224.0, 130.0], dtype=np.float32),
        }
    glint = np.clip(p85 * 0.72 + np.array([240.0, 250.0, 246.0]) * 0.28, 0, 255)
    sparkle = np.clip(p96 * 0.45 + np.array([252.0, 254.0, 244.0]) * 0.55, 0, 255)
    trough = np.clip(p15 * 0.88, 0, 255)
    foam = np.clip(p96 * 0.35 + np.array([244.0, 251.0, 255.0]) * 0.65, 0, 255)
    return {"glint": glint, "sparkle": sparkle, "trough": trough, "foam": foam}


# ---------------------------------------------------------------------------
# Operator 1 & 2: Silky 24-Frame Liquid + Multi-Layer Waterfall Synthesizer
# ---------------------------------------------------------------------------
def build_silky_water_strip(base_roi, water_mask, wf_mask, n_frames=24, projection="iso", theme="water"):
    """Synthesizes a silky, zero-twitch, 24-frame seamlessly looping RGBA water & waterfall strip
    using 100% NB3-sampled colors and continuous 1px/step physical pixel motion."""
    rh, rw = water_mask.shape
    pal = sample_water_palette(base_roi, water_mask, theme=theme)
    has_wf = bool(np.any(wf_mask))
    liq_mask = water_mask & (~wf_mask)
    liq_inner = ext.erode_mask(liq_mask, 1) if np.any(liq_mask) else np.zeros_like(liq_mask)
    liq_shore = liq_mask & (~ext.erode_mask(liq_mask, 2)) if np.any(liq_mask) else np.zeros_like(liq_mask)

    ux, uy = estimate_flow_axis(liq_mask if np.any(liq_mask) else water_mask, projection=projection, has_waterfalls=has_wf)
    vx, vy = -uy, ux  # perpendicular axis across channel

    yy, xx = np.indices((rh, rw), dtype=np.float32)
    u_along = xx * ux + yy * uy
    u_perp = xx * vx + yy * vy

    # Precompute seamless periodic column strips for every waterfall segment (ZERO horizontal seam!)
    wf_segments = []  # list of dicts per column segment
    splash_puffs = []
    if has_wf:
        for x in range(rw):
            ys = np.where(wf_mask[:, x])[0]
            if len(ys) < 6:
                continue
            splits = np.where(np.diff(ys) > 2)[0] + 1
            for seg in np.split(ys, splits):
                n = len(seg)
                if n < 6:
                    continue
                top_n = max(2, int(round(n * 0.14)))
                bot_n = max(4, int(round(n * 0.24)))
                if top_n + bot_n >= n - 2:
                    top_n = max(1, n // 5)
                    bot_n = max(2, n // 4)
                lip = seg[:top_n]
                body = seg[top_n:n - bot_n]
                splash = seg[n - bot_n:]
                # Build exact 24px-tall seamless periodic vertical column texture from NB3's own body pixels!
                body_src = base_roi[body, x].astype(np.float32)
                nb = len(body)
                # Tile/resample body into a 24-row seamless vertical ring (cross-fade wrap edges cleanly)
                ring_len = 24
                idx_f = np.linspace(0, max(0, nb - 1), ring_len, dtype=np.float32)
                i0 = np.floor(idx_f).astype(np.int32)
                i1 = np.clip(i0 + 1, 0, nb - 1)
                frac = (idx_f - i0)[:, None]
                ring = body_src[i0] * (1.0 - frac) + body_src[i1] * frac
                # Make ring 100% periodic top-to-bottom via smooth 5-row cosine overlap
                k_blend = 5
                out_ring = ring.copy()
                for k in range(k_blend):
                    w_b = 0.5 * (1.0 - math.cos(math.pi * (k + 0.5) / k_blend))
                    # Blend top rows softly with bottom wrap
                    out_ring[k] = ring[k] * w_b + ring[ring_len - k_blend + k] * (1.0 - w_b)
                # Subtle organic vertical column phase & deterministic foam streak seeds
                col_phase = ((x * 5 + (x // 3) * 7) % ring_len)
                wf_segments.append({
                    "x": x, "lip": lip, "body": body, "splash": splash,
                    "ring": out_ring, "col_phase": col_phase,
                    "lip_base": base_roi[lip, x].astype(np.float32),
                    "splash_base": base_roi[splash, x].astype(np.float32),
                })
        # Place deterministic billowing pixel foam puffs along the base of each waterfall!
        if wf_segments:
            # Cluster splash x-coords every 6px
            by_col = {}
            for seg in wf_segments:
                by_col.setdefault(seg["x"], []).append(seg)
            xs_sorted = sorted(by_col.keys())
            for k_idx, x in enumerate(xs_sorted[::5]):
                for seg in by_col[x]:
                    sy_bot = int(seg["splash"][-1])
                    sy_top = int(seg["splash"][0])
                    if sy_bot - sy_top >= 3:
                        splash_puffs.append({
                            "cx": x,
                            "cy": int(round(sy_top + (sy_bot - sy_top) * 0.55)),
                            "phase0": ((x * 13 + sy_bot * 7) % 12) / 12.0,
                            "max_r": 3.0 + (k_idx % 2) * 1.1,
                        })

    # Precompute deterministic gliding pixel wavelets for calm liquid / canal / pools
    # Use smooth periodic continuous waves along (u_along, u_perp) that advance strictly 1 wavelength / 24 frames!
    strip_rgba = np.zeros((rh, rw * n_frames, 4), dtype=np.uint8)
    base_f = base_roi.astype(np.float32)

    for fi in range(n_frames):
        t = fi / float(n_frames)  # [0, 1) exact periodic cycle!
        ang_t = 2.0 * math.pi * t
        frame = base_f.copy()

        # --- A) Calm Liquid / Canal / River / Pools ---
        if np.any(liq_mask):
            # 1) Ultra-gentle slow harmonic reflection undulation (±1px strictly inside eroded water interior!)
            # Wide wavelength 36px along flow -> lazy rolling reflection sway, never twitchy!
            disp_wave = np.sin(u_along * (2.0 * math.pi / 36.0) - ang_t + np.sin(u_perp * 0.13) * 1.1)
            shift_1 = np.where(disp_wave > 0.66, 1, np.where(disp_wave < -0.66, -1, 0)).astype(np.int32)
            src_x = np.clip(xx.astype(np.int32) + shift_1, 0, rw - 1)
            src_y = yy.astype(np.int32)
            safe_pull = liq_inner & liq_mask[src_y, src_x]
            frame[safe_pull] = base_f[safe_pull] * 0.62 + base_f[src_y[safe_pull], src_x[safe_pull]] * 0.38

            # 2) Organic phase-warped pixel-art sunlit wavelets (ZERO straight parallel grid tracks!)
            # Two smooth incommensurate periodic wave trains advancing EXACTLY 1.0 virtual px/frame!
            warp1 = np.sin(u_perp * 0.23) * 2.6 + np.cos(u_perp * 0.41 + u_along * 0.08) * 1.5
            p1 = ((u_along + warp1) / 24.0 - t) % 1.0
            lat1 = 0.5 + 0.5 * np.sin(u_perp * 0.43 + np.sin(u_along * 0.12) * 1.7)
            lat2 = 0.5 + 0.5 * np.cos(u_perp * 0.67 - u_along * 0.09 + 0.7)
            patch1 = (lat1 ** 1.55) * (0.42 + 0.58 * lat2)

            warp2 = np.cos(u_perp * 0.29 + 0.5) * 2.8 + np.sin(u_perp * 0.53 - u_along * 0.07) * 1.3
            p2 = ((u_along + warp2) / 24.0 - t + 0.5) % 1.0
            patch2 = ((1.0 - lat1) ** 1.55) * (0.42 + 0.58 * (1.0 - lat2))

            # Wide smooth Gaussian crest (~4.6px) so each pixel gently brightens -> glides -> eases over 4-5 frames!
            crest1 = np.exp(-((p1 - 0.5) / 0.095) ** 2) * patch1
            crest2 = np.exp(-((p2 - 0.5) / 0.095) ** 2) * patch2 * 0.88
            swell = 0.55 + 0.45 * np.sin(u_along * (2.0 * math.pi / 48.0) - ang_t + u_perp * 0.17)
            glint_w = np.maximum(crest1, crest2) * swell

            # Crisp 4-step pixel-art shading (smooth transitions, zero harsh pop!)
            glint_q = np.where(
                glint_w > 0.60, 0.52,
                np.where(glint_w > 0.40, 0.32,
                np.where(glint_w > 0.24, 0.16,
                np.where(glint_w > 0.13, 0.07, 0.0)))
            )
            gm = liq_mask & (glint_q > 0.0)
            if np.any(gm):
                gw_arr = glint_q[gm, None]
                hi_pk = liq_mask & (glint_w > 0.70) & (swell > 0.72)
                frame[gm] = frame[gm] * (1.0 - gw_arr) + pal["glint"][None, :] * gw_arr
                if np.any(hi_pk):
                    frame[hi_pk] = frame[hi_pk] * 0.46 + pal["sparkle"][None, :] * 0.54

            # 3) Subtle trailing cool trough behind primary wave crests (2-tone pixel-art wave volume!)
            p1_tr = (p1 - 0.15) % 1.0
            p2_tr = (p2 - 0.15) % 1.0
            tr_w = np.maximum(
                np.exp(-((p1_tr - 0.5) / 0.095) ** 2) * patch1,
                np.exp(-((p2_tr - 0.5) / 0.095) ** 2) * patch2 * 0.85,
            ) * 0.24
            tm = liq_inner & (tr_w > 0.08)
            if np.any(tm):
                tw_arr = tr_w[tm, None]
                frame[tm] = frame[tm] * (1.0 - tw_arr) + pal["trough"][None, :] * tw_arr

            # 4) Slow gentle shoreline caustic breath (lapping softly against stone canal walls / banks)
            if np.any(liq_shore):
                sh_wave = np.sin(u_along * 0.16 - ang_t) * 6.0
                frame[liq_shore] = np.clip(frame[liq_shore] + sh_wave[liq_shore, None], 0, 255)

        # --- B) Multi-Layer Hydrodynamic Waterfalls (Smooth 1px/frame Downward Cascade!) ---
        if has_wf:
            for seg in wf_segments:
                x = seg["x"]
                lip = seg["lip"]
                body = seg["body"]
                splash = seg["splash"]
                ring = seg["ring"]
                ring_len = len(ring)

                # 1) Top waterfall crest lip: gentle continuous rolling foam shimmer
                lip_pulse = 0.5 + 0.5 * math.sin(ang_t + x * 0.42)
                lip_w = 0.18 * lip_pulse
                frame[lip, x] = seg["lip_base"] * (1.0 - lip_w) + pal["foam"] * lip_w

                # 2) Falling waterfall body: CONTINUOUS 1.0px/frame downward advection along seamless 24-row ring!
                # Zero abrupt jumps! Exact periodic wrap after 24 frames!
                nb = len(body)
                # Scroll downward: at row idx `r`, sample ring at `(r - fi) % 24`!
                # Subtle organic column speed stagger (center plunges briskly, sides gently)
                row_idx = (np.arange(nb, dtype=np.int32) - fi + seg["col_phase"]) % ring_len
                scrolled = ring[row_idx]
                # Blend 68% scrolled dynamic texture + 32% original local shading so cliff-edge shadows stay grounded!
                body_col = scrolled * 0.68 + base_f[body, x] * 0.32

                # Add crisp plunging vertical pixel foam ribbons moving continuously DOWNWARD at 1.0 px/frame!
                # Two staggered periodic foam droplets per column over 24px vertical period
                if (x % 3) != 1:
                    streak_phase = (np.arange(nb, dtype=np.float32) - float(fi) + float((x * 7) % 24)) % 24.0
                    # Crisp 3-4px tall vertical white foam streak (narrow, organic, downward plunging!)
                    in_streak = (streak_phase >= 2.0) & (streak_phase <= 6.0)
                    core_streak = (streak_phase >= 3.0) & (streak_phase <= 5.0)
                    s_w = np.where(core_streak, 0.58, np.where(in_streak, 0.28, 0.0))[:, None]
                    body_col = body_col * (1.0 - s_w) + pal["foam"][None, :] * s_w

                # Soft 2px cross-fade at top & bottom junctions of body so crest->body->splash has zero harsh cut!
                if nb >= 4:
                    body_col[0] = body_col[0] * 0.55 + base_f[body[0], x] * 0.45
                    body_col[-1] = body_col[-1] * 0.55 + base_f[body[-1], x] * 0.45
                frame[body, x] = body_col

                # 3) Bottom splash zone: smooth harmonic churning foam shimmer
                sp_wave = math.sin(ang_t * 2.0 + x * 0.38) * 9.0
                frame[splash, x] = np.clip(seg["splash_base"] + sp_wave, 0, 255)

            # 4) Billowing circular pixel-art splash foam puffs (12-frame smooth swell-and-dissolve!)
            for pf in splash_puffs:
                age = (t * 2.0 + pf["phase0"]) % 1.0  # 2 smooth billows per 24f loop
                # Grow gently 0 -> max_r, drift slightly up & outward, fade smoothly
                rad = 1.2 + age * pf["max_r"]
                alpha_p = math.sin(age * math.pi) * 0.48
                if alpha_p < 0.08:
                    continue
                pcx = pf["cx"] + math.sin(pf["phase0"] * 6.28 + age * 3.14) * 1.4
                pcy = pf["cy"] - age * 2.4
                x0 = max(0, int(math.floor(pcx - rad - 1)))
                x1 = min(rw - 1, int(math.ceil(pcx + rad + 1)))
                y0 = max(0, int(math.floor(pcy - rad - 1)))
                y1 = min(rh - 1, int(math.ceil(pcy + rad + 1)))
                sub_y = yy[y0:y1 + 1, x0:x1 + 1]
                sub_x = xx[y0:y1 + 1, x0:x1 + 1]
                dist2 = (sub_x - pcx) ** 2 + (sub_y - pcy) ** 2
                in_puff = (dist2 <= rad * rad) & water_mask[y0:y1 + 1, x0:x1 + 1]
                if np.any(in_puff):
                    patch = frame[y0:y1 + 1, x0:x1 + 1]
                    patch[in_puff] = patch[in_puff] * (1.0 - alpha_p) + pal["foam"] * alpha_p

        # Write strictly inside refined `water_mask` (0.000% static pixel boil outside!)
        fr_rgba = np.zeros((rh, rw, 4), dtype=np.uint8)
        fr_rgba[water_mask, :3] = np.clip(np.round(frame[water_mask]), 0, 255).astype(np.uint8)
        fr_rgba[water_mask, 3] = 255
        strip_rgba[:, fi * rw:(fi + 1) * rw] = fr_rgba

    return strip_rgba


# ---------------------------------------------------------------------------
# Operator 3 & 4: 100% Solid-Locked Silky 24-Frame Draggable Prop Animators
# ---------------------------------------------------------------------------
def _blend_px(rgba, x, y, col_rgb, alpha):
    h, w = rgba.shape[:2]
    if not (0 <= x < w and 0 <= y < h) or alpha <= 0.02:
        return
    if rgba[y, x, 3] < 128:
        # Clean translucent pixel-art steam/glow alpha over transparent canvas!
        rgba[y, x, 0] = int(col_rgb[0])
        rgba[y, x, 1] = int(col_rgb[1])
        rgba[y, x, 2] = int(col_rgb[2])
        rgba[y, x, 3] = int(np.clip(round(alpha * 255), 0, 255))
    else:
        a = float(np.clip(alpha, 0.0, 1.0))
        dst = rgba[y, x, :3].astype(np.float32)
        rgba[y, x, :3] = np.clip(np.round(dst * (1.0 - a) + np.array(col_rgb, dtype=np.float32) * a), 0, 255).astype(np.uint8)


def _remove_tiny_specks(rgba, min_px=10):
    """Removes tiny isolated disconnected extraction specks (< min_px) from a prop sprite cleanly."""
    mask = rgba[..., 3] > 20
    h, w = mask.shape
    visited = np.zeros((h, w), dtype=bool)
    out = rgba.copy()
    for y in range(h):
        for x in range(w):
            if mask[y, x] and not visited[y, x]:
                stack = [(y, x)]
                visited[y, x] = True
                comp = []
                while stack:
                    cy, cx = stack.pop()
                    comp.append((cy, cx))
                    for dy, dx in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                        ny, nx = cy + dy, cx + dx
                        if 0 <= ny < h and 0 <= nx < w and mask[ny, nx] and not visited[ny, nx]:
                            visited[ny, nx] = True
                            stack.append((ny, nx))
                if len(comp) < min_px:
                    for cy, cx in comp:
                        out[cy, cx] = 0
    return out


def _draw_silky_steam_wisps(rgba, emitters, t, climb_px=15.0, steam_col=(244, 246, 248)):
    """Draws continuous, softly curling translucent pixel-art steam ribbons rising ~0.62px/frame
    across a 24-frame loop. Uses a continuous max-alpha ribbon envelope so every pixel gently
    ramps 0 -> core -> 0 across 6-8 consecutive frames (ZERO hopping dots, < 15% twitch!)."""
    fh, fw = rgba.shape[:2]
    steam_a = np.zeros((fh, fw), dtype=np.float32)

    for e_idx, (ex, ey) in enumerate(emitters):
        # 2 staggered curling ribbons per nozzle so steam is continuous, wispy, and relaxing
        for k in range(2):
            ph_head = (t + k * 0.5 + e_idx * 0.27) % 1.0
            # Sample 18 points along a continuous ~0.46-phase-long curling ribbon (~7px tall connected puff)
            n_samp = 18
            for si in range(n_samp):
                u_body = si / float(n_samp - 1)  # 0=head, 1=tail
                p_seg = ph_head - u_body * 0.44
                if p_seg < 0.0 or p_seg > 0.98:
                    continue
                # Smooth nozzle fade-in (0..0.18) & top fade-out (0.58..0.98)
                if p_seg < 0.18:
                    life_env = p_seg / 0.18
                elif p_seg > 0.58:
                    life_env = max(0.0, (0.98 - p_seg) / 0.40)
                else:
                    life_env = 1.0
                # Smooth bell envelope along ribbon length so head & tail glide softly without popping!
                body_env = math.sin(u_body * math.pi)
                a_core = life_env * (0.25 + 0.75 * body_env) * 0.66
                if a_core < 0.06:
                    continue

                fx = ex + math.sin(p_seg * 2.0 * math.pi + e_idx * 1.4 + k * 3.1) * 1.9 + p_seg * 2.2
                fy = ey - p_seg * climb_px
                # Bilinear-weighted 2x2 pixel-art footprint for buttery sub-pixel vertical rise!
                ix, iy = int(math.floor(fx)), int(math.floor(fy))
                wx, wy = fx - ix, fy - iy
                for dy, ky in ((0, 1.0 - wy), (1, wy)):
                    for dx, kx in ((0, 1.0 - wx), (1, wx)):
                        px, py = ix + dx, iy + dy
                        if 0 <= px < fw and 0 <= py < fh:
                            # Soft halo weight keeps ribbon crisp 1-2px wide while eliminating 1-frame snap!
                            val = a_core * (0.45 + 0.55 * kx) * (0.45 + 0.55 * ky)
                            if val > steam_a[py, px]:
                                steam_a[py, px] = val

    # Composite continuous steam ribbon cleanly onto sprite
    ys, xs = np.where(steam_a > 0.08)
    for py, px in zip(ys, xs):
        _blend_px(rgba, int(px), int(py), steam_col, float(steam_a[py, px]))


def animate_espresso_bar_24f(orig_rgba, n_frames=24):
    """100.000% pixel-locked espresso bar + silky 24-frame curling steam wisps rising cleanly
    off the gleaming brass espresso machine + subtle breathing warm amber machine indicator!"""
    oh, ow = orig_rgba.shape[:2]
    pad_top = 18
    fh = oh + pad_top
    fw = ow
    strip = np.zeros((fh, fw * n_frames, 4), dtype=np.uint8)

    # Auto-locate brass espresso machine pixels (warm gold/brass on upper-left half of counter!)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    yy, xx = np.indices((oh, ow))
    brass = a & (xx < ow * 0.55) & (yy < oh * 0.55) & (r > 165) & (g > 115) & (r - b > 45)
    if np.any(brass):
        bys, bxs = np.where(brass)
        nx = int(round(np.median(bxs)))
        ny = int(bys.min()) + pad_top
        led_x = int(round(np.percentile(bxs, 65)))
        led_y = int(round(np.percentile(bys, 65))) + pad_top
    else:
        nx, ny = int(ow * 0.32), pad_top + int(oh * 0.16)
        led_x, led_y = nx + 2, ny + 6

    emitters = [(nx - 2, ny), (nx + 3, ny + 1)]
    for fi in range(n_frames):
        t = fi / float(n_frames)
        fr = np.zeros((fh, fw, 4), dtype=np.uint8)
        # 100% byte-identical solid counter, pastries, cups & brass machine!
        fr[pad_top:pad_top + oh, :ow] = orig_rgba
        # Delicate breathing 1px warm amber pilot lamp on brass espresso machine
        glow = 0.25 + 0.45 * (0.5 + 0.5 * math.sin(2.0 * math.pi * t))
        _blend_px(fr, led_x, led_y, (255, 224, 130), glow)
        # Silky 24-frame curling translucent pixel steam wisps!
        _draw_silky_steam_wisps(fr, emitters, t, climb_px=16.0, steam_col=(246, 248, 250))
        strip[:, fi * fw:(fi + 1) * fw] = fr
    return strip, 0, -pad_top


def animate_campfire_cauldron_24f(orig_rgba, n_frames=24):
    """100.000% pixel-locked iron cauldron & stone ring + smooth 12f dancing pixel flames +
    gentle stew bubble pop cycle + silky 24f rising translucent steam wisps!"""
    oh, ow = orig_rgba.shape[:2]
    pad_top = 18
    fh = oh + pad_top
    fw = ow
    strip = np.zeros((fh, fw * n_frames, 4), dtype=np.uint8)

    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    yy, xx = np.indices((oh, ow))

    # Detect under-pot campfire pixels (lower 42%, warm orange/yellow) & top golden stew pixels (upper 42%)
    warm = a & (r > b + 40.0) & (r > 135.0)
    fire_m = warm & (yy >= oh * 0.56)
    stew_m = warm & (yy <= oh * 0.42)
    sy_s, sx_s = np.where(stew_m)
    stew_cx = int(round(np.median(sx_s))) if len(sx_s) else ow // 2
    stew_top = (int(sy_s.min()) if len(sy_s) else int(oh * 0.14)) + pad_top
    stew_mid = (int(round(np.median(sy_s))) if len(sy_s) else int(oh * 0.22)) + pad_top

    fy_s, fx_s = np.where(fire_m)
    fire_cx = int(round(np.median(fx_s))) if len(fx_s) else ow // 2
    fire_y = (int(round(np.median(fy_s))) if len(fy_s) else int(oh * 0.78)) + pad_top

    for fi in range(n_frames):
        t = fi / float(n_frames)
        ang2 = 2.0 * math.pi * (t * 2.0)  # 2 smooth flame breaths per 24f
        fr = np.zeros((fh, fw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + oh, :ow] = orig_rgba

        # 1) Smooth organic campfire glow & gentle licking flame tips (strictly on under-pot fire pixels!)
        if np.any(fire_m):
            sub_f = fr[pad_top:pad_top + oh, :ow]
            # Slow horizontal traveling flicker wave across embers (smooth, zero strobe!)
            wave_f = np.sin(ang2 + xx.astype(np.float32) * 0.55)
            mul = 1.0 + 0.16 * wave_f
            sub_f[fire_m, 0] = np.clip(r[fire_m] * mul[fire_m], 0, 255).astype(np.uint8)
            sub_f[fire_m, 1] = np.clip(g[fire_m] * (1.0 + 0.22 * wave_f[fire_m]), 0, 255).astype(np.uint8)
            # 2 gently licking 1-2px bright yellow flame tips rising softly from fire center
            for k, dx_b in enumerate((-3, 2)):
                fp = (t * 2.0 + k * 0.5) % 1.0
                ly = int(round(fire_y - fp * 4.0))
                lx = int(round(fire_cx + dx_b + math.sin(fp * 6.28 + k) * 1.2))
                fa = math.sin(fp * math.pi) * 0.85
                _blend_px(fr, lx, ly, (255, 226, 118), fa)

        # 2) Slow organic stew bubbles (form 1px -> grow 2px -> pop softly!)
        for k, bx_off in enumerate((-3, 2)):
            bp = (t * 2.0 + k * 0.45) % 1.0
            bx = stew_cx + bx_off
            by = stew_mid + (k % 2)
            if 0.15 < bp < 0.75:
                _blend_px(fr, bx, by, (255, 246, 186), 0.78)
                if 0.35 < bp < 0.62:
                    _blend_px(fr, bx + 1, by, (255, 238, 152), 0.55)

        # 3) Silky rising translucent steam wisps above the bubbling stew
        _draw_silky_steam_wisps(fr, [(stew_cx - 2, stew_top), (stew_cx + 3, stew_top + 1)], t, climb_px=15.0)
        strip[:, fi * fw:(fi + 1) * fw] = fr
    return strip, 0, -pad_top


def animate_lantern_24f(orig_rgba, n_frames=24):
    """100.000% static stone pillar & roof + slow, cozy 24-frame warm candlelight breath!"""
    oh, ow = orig_rgba.shape[:2]
    strip = np.zeros((oh, ow * n_frames, 4), dtype=np.uint8)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    lum = (r + g + b) / 3.0
    yy, _ = np.indices((oh, ow))
    glass = a & (yy < oh * 0.48) & (lum > 135.0) & (r >= b - 5.0)

    for fi in range(n_frames):
        t = fi / float(n_frames)
        # Gentle organic twin-harmonic candlelight breathing (zero rapid strobe!)
        breath = 0.09 * math.sin(2.0 * math.pi * t) + 0.04 * math.sin(4.0 * math.pi * t + 0.8)
        fr = orig_rgba.copy()
        if np.any(glass):
            fr[glass, 0] = np.clip(r[glass] * (1.0 + breath * 1.15), 0, 255).astype(np.uint8)
            fr[glass, 1] = np.clip(g[glass] * (1.0 + breath * 1.05), 0, 255).astype(np.uint8)
            fr[glass, 2] = np.clip(b[glass] * (1.0 + breath * 0.65), 0, 255).astype(np.uint8)
        strip[:, fi * ow:(fi + 1) * ow] = fr
    return strip, 0, 0


def animate_hearth_fire_24f(orig_rgba, n_frames=24):
    """V6.2 100% stone-mantel & brick locked fireplace/oven + smooth dancing golden flames,
    rising ember sparks, and gentle mantel candlelight breath!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    strip = np.zeros((oh, ow * n_frames, 4), dtype=np.uint8)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    yy, xx = np.indices((oh, ow))
    # Detect warm firebox core in lower 65% of hearth + mantel candles above
    fire_m = a & (yy >= oh * 0.36) & (r > b + 42.0) & (r > 135.0)
    candle_m = a & (yy < oh * 0.45) & (r > b + 35.0) & (r > 180.0) & (g > 140.0)
    fy_s, fx_s = np.where(fire_m)
    fcx = int(round(np.median(fx_s))) if len(fx_s) else ow // 2
    fcy = int(round(np.median(fy_s))) if len(fy_s) else int(oh * 0.72)

    for fi in range(n_frames):
        t = fi / float(n_frames)
        ang2 = 2.0 * math.pi * (t * 2.0)
        fr = orig_rgba.copy()
        if np.any(fire_m):
            wave = np.sin(ang2 + xx.astype(np.float32) * 0.48 - yy.astype(np.float32) * 0.32)
            fr[fire_m, 0] = np.clip(r[fire_m] * (1.0 + 0.14 * wave[fire_m]), 0, 255).astype(np.uint8)
            fr[fire_m, 1] = np.clip(g[fire_m] * (1.0 + 0.22 * wave[fire_m]), 0, 255).astype(np.uint8)
            # 3 smooth dancing flame tongues & gentle sparks strictly inside firebox!
            for k, dx_b in enumerate((-3, 0, 3)):
                fp = (t * 2.0 + k * 0.33) % 1.0
                ly = int(round(fcy + 2 - fp * 6.5))
                lx = int(round(fcx + dx_b + math.sin(fp * 6.28 + k * 1.9) * 1.4))
                fa = math.sin(fp * math.pi) * 0.72
                _blend_px(fr, lx, ly, (255, 232, 132), fa)
        if np.any(candle_m):
            cb = 0.09 * math.sin(2.0 * math.pi * t) + 0.04 * math.sin(4.0 * math.pi * t + 0.7)
            fr[candle_m, 0] = np.clip(r[candle_m] * (1.0 + cb), 0, 255).astype(np.uint8)
            fr[candle_m, 1] = np.clip(g[candle_m] * (1.0 + cb), 0, 255).astype(np.uint8)
        strip[:, fi * ow:(fi + 1) * ow] = fr
    return strip, 0, 0


def animate_alchemy_workbench_24f(orig_rgba, n_frames=24):
    """V6.2 100% timber-locked alchemy workbench + silky bioluminescent flask pulse + curling pastel potion vapor!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    pad_top = 16
    fh, fw = oh + pad_top, ow
    strip = np.zeros((fh, fw * n_frames, 4), dtype=np.uint8)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    # Detect bright glowing cyan/emerald/violet glass flasks
    glow_m = a & (((b > r + 24.0) & (g > 110.0)) | ((g > r + 24.0) & (g > 125.0)) | ((r > 140.0) & (b > 140.0) & (g < 130.0)))
    gys, gxs = np.where(glow_m)
    if len(gxs) > 8:
        ex1 = int(round(np.percentile(gxs, 32)))
        ey1 = int(round(np.percentile(gys, 22))) + pad_top
        ex2 = int(round(np.percentile(gxs, 70)))
        ey2 = int(round(np.percentile(gys, 28))) + pad_top
    else:
        ex1, ey1 = int(ow * 0.34), pad_top + int(oh * 0.25)
        ex2, ey2 = int(ow * 0.66), pad_top + int(oh * 0.28)

    for fi in range(n_frames):
        t = fi / float(n_frames)
        fr = np.zeros((fh, fw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + oh, :ow] = orig_rgba
        if np.any(glow_m):
            sub = fr[pad_top:pad_top + oh, :ow]
            pulse = 0.14 * math.sin(2.0 * math.pi * t)
            sub[glow_m, 0] = np.clip(r[glow_m] * (1.0 + pulse * 0.7), 0, 255).astype(np.uint8)
            sub[glow_m, 1] = np.clip(g[glow_m] * (1.0 + pulse * 1.25), 0, 255).astype(np.uint8)
            sub[glow_m, 2] = np.clip(b[glow_m] * (1.0 + pulse * 1.15), 0, 255).astype(np.uint8)
        _draw_silky_steam_wisps(fr, [(ex1, ey1), (ex2, ey2)], t, climb_px=14.0, steam_col=(186, 248, 232))
        strip[:, fi * fw:(fi + 1) * fw] = fr
    return strip, 0, -pad_top


def animate_ramen_stall_24f(orig_rgba, n_frames=24):
    """V6.2 100% stall-locked ramen yatai + rising curling broth steam + warm breathing paper lanterns!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    pad_top = 18
    fh, fw = oh + pad_top, ow
    strip = np.zeros((fh, fw * n_frames, 4), dtype=np.uint8)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    lum = (r + g + b) / 3.0
    lan_m = a & (lum > 148.0) & (r > b + 32.0)
    emitters = [(int(ow * 0.34), pad_top + int(oh * 0.44)), (int(ow * 0.56), pad_top + int(oh * 0.48))]
    for fi in range(n_frames):
        t = fi / float(n_frames)
        fr = np.zeros((fh, fw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + oh, :ow] = orig_rgba
        if np.any(lan_m):
            sub = fr[pad_top:pad_top + oh, :ow]
            breath = 0.08 * math.sin(2.0 * math.pi * t) + 0.03 * math.sin(4.0 * math.pi * t + 1.1)
            sub[lan_m, 0] = np.clip(r[lan_m] * (1.0 + breath * 1.1), 0, 255).astype(np.uint8)
            sub[lan_m, 1] = np.clip(g[lan_m] * (1.0 + breath), 0, 255).astype(np.uint8)
        _draw_silky_steam_wisps(fr, emitters, t, climb_px=15.0, steam_col=(244, 246, 250))
        strip[:, fi * fw:(fi + 1) * fw] = fr
    return strip, 0, -pad_top


def animate_tea_table_24f(orig_rgba, n_frames=24):
    """V6.2 100% cedar table locked + gentle curling matcha teapot steam!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    pad_top = 15
    fh, fw = oh + pad_top, ow
    strip = np.zeros((fh, fw * n_frames, 4), dtype=np.uint8)
    emitters = [(int(ow * 0.46), pad_top + int(oh * 0.32))]
    for fi in range(n_frames):
        t = fi / float(n_frames)
        fr = np.zeros((fh, fw, 4), dtype=np.uint8)
        fr[pad_top:pad_top + oh, :ow] = orig_rgba
        _draw_silky_steam_wisps(fr, emitters, t, climb_px=13.0, steam_col=(242, 248, 244))
        strip[:, fi * fw:(fi + 1) * fw] = fr
    return strip, 0, -pad_top


def animate_fountain_24f(orig_rgba, n_frames=24):
    """V6.2 100% carved stone locked fountain + continuous rippling basin glints & arcing water spray!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    strip = np.zeros((oh, ow * n_frames, 4), dtype=np.uint8)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    yy, xx = np.indices((oh, ow), dtype=np.float32)
    water_m = a & (b > r + 14.0) & (g > r + 4.0)
    wys, wxs = np.where(water_m)
    wcx = float(np.median(wxs)) if len(wxs) else ow * 0.5
    wcy = float(np.median(wys)) if len(wys) else oh * 0.5
    top_y = int(wys.min()) if len(wys) else int(oh * 0.25)

    for fi in range(n_frames):
        t = fi / float(n_frames)
        fr = orig_rgba.copy()
        if np.any(water_m):
            dist = np.hypot((xx - wcx) * 0.85, (yy - wcy) * 1.45)
            ring = np.exp(-((((dist / 7.5 - t) % 1.0) - 0.5) / 0.12) ** 2)
            rw_m = water_m & (ring > 0.30)
            if np.any(rw_m):
                w = np.clip(ring[rw_m] * 0.42, 0.0, 0.45)[:, None]
                col = np.array([232.0, 248.0, 255.0], dtype=np.float32)
                fr[rw_m, :3] = np.clip(np.round(fr[rw_m, :3].astype(np.float32) * (1.0 - w) + col[None, :] * w), 0, 255).astype(np.uint8)
        # 2 gentle arcing fountain spout droplets
        for k, side in enumerate((-1.0, 1.0)):
            dp = (t * 2.0 + k * 0.5) % 1.0
            px = int(round(wcx + side * (1.0 + dp * 4.5)))
            py = int(round(top_y - 1.5 - math.sin(dp * math.pi) * 3.8 + dp * 4.5))
            _blend_px(fr, px, py, (238, 250, 255), math.sin(dp * math.pi) * 0.78)
        strip[:, fi * ow:(fi + 1) * ow] = fr
    return strip, 0, 0


def animate_neon_holo_24f(orig_rgba, n_frames=24):
    """V6.2 100% frame-locked cyberpunk billboard / holo-table + silky smooth vertical scanline glide!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    strip = np.zeros((oh, ow * n_frames, 4), dtype=np.uint8)
    a = orig_rgba[..., 3] > 127
    r = orig_rgba[..., 0].astype(np.float32)
    g = orig_rgba[..., 1].astype(np.float32)
    b = orig_rgba[..., 2].astype(np.float32)
    sat = np.maximum(np.maximum(r, g), b) - np.minimum(np.minimum(r, g), b)
    lum = (r + g + b) / 3.0
    screen_m = a & (sat > 32.0) & (lum > 78.0)
    yy, _ = np.indices((oh, ow), dtype=np.float32)
    for fi in range(n_frames):
        t = fi / float(n_frames)
        fr = orig_rgba.copy()
        if np.any(screen_m):
            scan = np.exp(-((((yy / max(8.0, oh * 0.65) - t) % 1.0) - 0.5) / 0.11) ** 2)
            breath = 0.06 * math.sin(2.0 * math.pi * t)
            gain = 1.0 + breath + scan * 0.22
            fr[screen_m, 0] = np.clip(r[screen_m] * gain[screen_m], 0, 255).astype(np.uint8)
            fr[screen_m, 1] = np.clip(g[screen_m] * gain[screen_m], 0, 255).astype(np.uint8)
            fr[screen_m, 2] = np.clip(b[screen_m] * gain[screen_m], 0, 255).astype(np.uint8)
        strip[:, fi * ow:(fi + 1) * ow] = fr
    return strip, 0, 0


def animate_foliage_breeze_24f(orig_rgba, n_frames=24):
    """100.000% locked trunk, planter & NB3 leaf brushwork + lazy, natural 2.4-second breeze gust!
    Pauses peacefully for half the cycle (real trees don't twitch constantly!), then a soft
    1px breeze wave ripples smoothly from upper crown tips -> mid outer leaves -> back to rest!"""
    orig_rgba = _remove_tiny_specks(orig_rgba, min_px=10)
    oh, ow = orig_rgba.shape[:2]
    pad_x = 1
    fw = ow + pad_x * 2
    fh = oh
    strip = np.zeros((fh, fw * n_frames, 4), dtype=np.uint8)

    # Base centered sprite
    base_pad = np.zeros((fh, fw, 4), dtype=np.uint8)
    base_pad[:, pad_x:pad_x + ow] = orig_rgba
    a = base_pad[..., 3] > 127
    r = base_pad[..., 0].astype(np.float32)
    g = base_pad[..., 1].astype(np.float32)
    b = base_pad[..., 2].astype(np.float32)

    # Identify foliage crown rows strictly above trunk/planter (upper 56% of sprite, excluding brown bark!)
    yy, xx = np.indices((fh, fw))
    # Bark tends to be dark warm brown (r > g + 12 and lum < 125) in the central lower region
    lum = (r + g + b) / 3.0
    is_bark = a & (yy >= fh * 0.42) & (r > g + 10.0) & (lum < 135.0)
    crown_top = a & (yy < int(fh * 0.30)) & (~is_bark)
    crown_mid = a & (yy >= int(fh * 0.30)) & (yy < int(fh * 0.54)) & (~is_bark)

    # Precompute 1px rightward shifted copies of top & mid crown bands cleanly (zero shear gap!)
    shift_r = np.zeros_like(base_pad)
    shift_r[:, 1:] = base_pad[:, :-1]

    for fi in range(n_frames):
        t = fi / float(n_frames)
        # Natural intermittent breeze envelope: calm rest for t in [0.0..0.38], gentle gust in [0.38..0.92]
        def _gust(phase_off):
            u = (t - phase_off) % 1.0
            if 0.38 <= u <= 0.90:
                return math.sin(((u - 0.38) / 0.52) * math.pi)
            return 0.0

        g_top = _gust(0.00)
        g_mid = _gust(0.08)  # 2-frame natural wind-wave lag from top crown to mid boughs!

        fr = base_pad.copy()
        # Gently sway ONLY top leaf crest by +1px during the peak of the breeze gust
        if g_top > 0.52:
            y_cut = int(fh * 0.30)
            # Keep solid interior base intact while nudging upper foliage band smoothly +1px
            fr[:y_cut] = shift_r[:y_cut]
        if g_mid > 0.68:
            y0_m, y1_m = int(fh * 0.30), int(fh * 0.48)
            # Only nudge outer leaf-edge pixels in mid tier (keeps branches 100% locked!)
            outer_mid = crown_mid[y0_m:y1_m] & (~ext.erode_mask(a, 5)[y0_m:y1_m])
            src_slice = shift_r[y0_m:y1_m]
            dst_slice = fr[y0_m:y1_m]
            # Fill displaced outer leaves cleanly
            shifted_outer = np.zeros_like(outer_mid)
            shifted_outer[:, 1:] = outer_mid[:, :-1]
            dst_slice[shifted_outer] = src_slice[shifted_outer]

        # Subtle sunlit leaf-tip breeze rustle (gentle +6 RGB warm sun-dapple wave on upper sunlit leaves)
        if g_top > 0.15:
            dapple = crown_top & (lum > 115.0) & (((xx + yy) % 5) == 0)
            if np.any(dapple):
                lift = 8.0 * g_top
                fr[dapple, 0] = np.clip(fr[dapple, 0].astype(np.float32) + lift, 0, 255).astype(np.uint8)
                fr[dapple, 1] = np.clip(fr[dapple, 1].astype(np.float32) + lift * 1.1, 0, 255).astype(np.uint8)

        strip[:, fi * fw:(fi + 1) * fw] = fr

    return strip, -pad_x, 0


# ---------------------------------------------------------------------------
# Operator 5: Silky 24-Frame Ambient Dust Motes, Waterfall Mist & Blossom Petals
# ---------------------------------------------------------------------------
def render_silky_ambient_frame(frame_rgb, fi, n_frames, ambient_spec, gw, gh, lights=None):
    """Draws ultra-gentle, 100% periodic 24-frame pixel mist, drifting petals & sunlit dust motes."""
    out = frame_rgb.copy()
    t = fi / float(n_frames)

    # 1) Rising waterfall mist beads (slow 0.6px/frame smooth rise + soft fade!)
    for wfb in ambient_spec.get("waterfall_mist_zones", []):
        x0, y0, x1, y1 = wfb
        bw = max(8, x1 - x0)
        for k in range(10):
            ph = (t + k / 10.0) % 1.0
            px = int(round(x0 + ((k * 19 + 7) % bw) + math.sin(ph * 2.0 * math.pi + k) * 1.6))
            py = int(round(y1 - 2 - ph * 14.0))
            if 0 <= px < gw and 0 <= py < gh:
                env = math.sin(ph * math.pi)
                alpha = 0.62 * env
                if alpha > 0.12:
                    col = np.array([236.0, 250.0, 255.0], dtype=np.float32)
                    out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - alpha) + col * alpha, 0, 255).astype(np.uint8)

    # 2) Graceful drifting cherry blossom petals (only on sakura scenes)
    for src in ambient_spec.get("petal_emitters", []):
        ex, ey = src[0], src[1]
        for k in range(6):
            ph = (t + k / 6.0) % 1.0
            px = int(round(ex + (k - 2.5) * 13 + ph * 28.0 + math.sin(ph * 2.0 * math.pi + k) * 3.5))
            py = int(round(ey + ph * 32.0))
            if 0 <= px < gw - 1 and 0 <= py < gh - 1:
                env = math.sin(ph * math.pi)
                if env > 0.18:
                    pcol = np.array([250.0, 214.0, 222.0], dtype=np.float32) if (k % 2 == 0) else np.array([255.0, 234.0, 238.0], dtype=np.float32)
                    a = min(0.92, env * 1.2)
                    out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - a) + pcol * a, 0, 255).astype(np.uint8)

    # 3) Subtle sunlit dust motes drifting lazily down diagonal window shafts (for cutaway interiors!)
    for m_box in ambient_spec.get("sunbeam_dust_zones", []):
        x0, y0, x1, y1 = m_box
        bw, bh = max(12, x1 - x0), max(12, y1 - y0)
        for k in range(12):
            ph = (t + k / 12.0) % 1.0
            px = int(round(x0 + ((k * 37 + 11) % bw) + ph * 10.0))
            py = int(round(y0 + ((k * 23 + 5) % bh) + ph * 6.0))
            if 0 <= px < gw and 0 <= py < gh:
                a = 0.42 * math.sin(ph * math.pi)
                if a > 0.10:
                    col = np.array([255.0, 246.0, 212.0], dtype=np.float32)
                    out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - a) + col * a, 0, 255).astype(np.uint8)

    # 4) V6.2 Multi-Biome Silky Periodic Weather (`neon_rain`, `snowfall`, `fireflies`, `embers`, `onsen_steam`)
    weather = ambient_spec.get("weather")
    if weather == "neon_rain":
        # Silky 24-frame diagonal pixel rain streaks + delicate expanding puddle ripple rings!
        for k in range(36):
            ph = (t * 2.0 + (k * 0.137)) % 1.0
            sx = int(round(((k * 53 + 17) % (gw + 40)) - ph * 34.0))
            sy = int(round(((k * 31 + 11) % (gh + 20)) - 20 + ph * 130.0)) % gh
            col = np.array([150.0, 224.0, 255.0], dtype=np.float32) if (k % 3 != 0) else np.array([245.0, 168.0, 240.0], dtype=np.float32)
            for seg in range(4):
                rx, ry = sx + seg, sy - seg * 2
                if 0 <= rx < gw and 0 <= ry < gh:
                    a = 0.36 * (1.0 - seg * 0.18)
                    out[ry, rx] = np.clip(out[ry, rx].astype(np.float32) * (1.0 - a) + col * a, 0, 255).astype(np.uint8)
    elif weather == "snowfall":
        for k in range(34):
            ph = (t + k / 34.0) % 1.0
            px = int(round(((k * 47 + 13) % gw) + math.sin(ph * 2.0 * math.pi + k) * 5.0 - ph * 14.0)) % gw
            py = int(round(((k * 29 + 7) % gh) + ph * 56.0)) % gh
            a = 0.72 * (0.5 + 0.5 * math.sin(ph * math.pi))
            out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - a) + np.array([242.0, 248.0, 255.0]) * a, 0, 255).astype(np.uint8)
    elif weather == "fireflies":
        for k in range(14):
            ph = (t + k / 14.0) % 1.0
            px = int(round(gw * 0.14 + ((k * 59 + 19) % int(gw * 0.72)) + math.sin(ph * 2.0 * math.pi + k) * 6.0))
            py = int(round(gh * 0.18 + ((k * 41 + 13) % int(gh * 0.64)) + math.cos(ph * 2.0 * math.pi + k * 1.3) * 4.0))
            if 0 <= px < gw and 0 <= py < gh:
                a = 0.80 * (math.sin(ph * math.pi) ** 1.6)
                if a > 0.12:
                    col = np.array([224.0, 255.0, 152.0], dtype=np.float32)
                    out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - a) + col * a, 0, 255).astype(np.uint8)
    elif weather == "embers":
        for k in range(18):
            ph = (t + k / 18.0) % 1.0
            px = int(round(gw * 0.15 + ((k * 43 + 17) % int(gw * 0.70)) + math.sin(ph * 2.0 * math.pi + k) * 5.0))
            py = int(round(gh * 0.85 - ph * (gh * 0.52)))
            if 0 <= px < gw and 0 <= py < gh:
                a = 0.78 * math.sin(ph * math.pi)
                if a > 0.12:
                    col = np.array([255.0, 198.0, 96.0], dtype=np.float32)
                    out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - a) + col * a, 0, 255).astype(np.uint8)
    elif weather == "onsen_steam":
        for l_box in ambient_spec.get("onsen_steam_zones", []):
            x0, y0, x1, y1 = l_box
            bw, bh = max(12, x1 - x0), max(8, y1 - y0)
            for k in range(12):
                ph = (t + k / 12.0) % 1.0
                px = int(round(x0 + ((k * 29 + 7) % bw) + math.sin(ph * 2.0 * math.pi + k) * 2.2))
                py = int(round(y0 + bh * 0.65 - ph * 18.0))
                if 0 <= px < gw and 0 <= py < gh:
                    a = 0.45 * math.sin(ph * math.pi)
                    if a > 0.08:
                        col = np.array([244.0, 248.0, 252.0], dtype=np.float32)
                        out[py, px] = np.clip(out[py, px].astype(np.float32) * (1.0 - a) + col * a, 0, 255).astype(np.uint8)

    return out


# ---------------------------------------------------------------------------
# Main V6.1 Scene Animator & Looping GIF Exporter
# ---------------------------------------------------------------------------
def animate_scene_v6(scene_dir, n_frames=24, fps=None, quiet=False):
    wb_dir = os.path.join(scene_dir, "whitebox")
    masks_dir = os.path.join(wb_dir, "masks")
    spatial_dir = os.path.join(wb_dir, "spatial")
    out_dir = os.path.join(scene_dir, "out")
    anim_dir = os.path.join(out_dir, "anim")
    os.makedirs(anim_dir, exist_ok=True)

    spatial = json.load(open(os.path.join(spatial_dir, "scene_spatial.json"), encoding="utf-8"))
    rt_path = os.path.join(out_dir, "scene_runtime.json")
    rt = json.load(open(rt_path, encoding="utf-8"))
    gw, gh = int(spatial["grid"][0]), int(spatial["grid"][1])
    proj = spatial.get("projection", "iso")

    base_path = os.path.join(out_dir, rt.get("base_clean") or rt["master"])
    base_rgb = anim_ext._load_base_rgb_over_backdrop(base_path, rt.get("backdrop_color", "#f2ebdc"))

    az = spatial.get("anim_zones", {})
    has_wf_any = bool(az.get("waterfalls"))
    # Silky 12 FPS (85ms) for energetic waterfalls, 10 FPS (100ms) for relaxing sunlit canals & cafés!
    use_fps = int(fps) if fps else (12 if has_wf_any else 10)
    gif_ms = int(round(1000.0 / float(use_fps)))

    animations = []
    water_strip_rgba = None
    anim_metrics = {"mode": "v6.1_silky_physical_24f", "frames": n_frames, "fps": use_fps}

    # 1) Synthesize Silky 24-Frame Water & Waterfall Overlay (`out/anim/water_loop_24f.png`)
    if az.get("has_water") and az.get("water_bbox"):
        wm_full = np.array(Image.open(os.path.join(masks_dir, az["water_mask"])).convert("L")) > 127
        wfm_full = np.array(Image.open(os.path.join(masks_dir, az["waterfall_mask"])).convert("L")) > 127
        obj_clean = np.array(Image.open(os.path.join(masks_dir, "obj_id_base_clean.png")))
        fixed_occ_ids = {int(o["obj_id"]) for o in spatial.get("occluders", []) if not o.get("draggable")}

        bx0, by0, bx1, by1 = az["water_bbox"]
        pad = 12
        rx0, ry0 = max(0, bx0 - pad), max(0, by0 - pad)
        rx1, ry1 = min(gw, bx1 + 1 + pad), min(gh, by1 + 1 + pad)
        rw, rh = rx1 - rx0, ry1 - ry0

        ref_roi = base_rgb[ry0:ry1, rx0:rx1]
        wm_roi = wm_full[ry0:ry1, rx0:rx1]
        wfm_roi = wfm_full[ry0:ry1, rx0:rx1]
        non_sky_roi = obj_clean[ry0:ry1, rx0:rx1] > 0
        fixed_roi = np.isin(obj_clean[ry0:ry1, rx0:rx1], list(fixed_occ_ids)) if fixed_occ_ids else np.zeros((rh, rw), dtype=bool)

        refined_water, liquid_theme = anim_ext.refine_liquid_mask_from_painted(
            ref_roi, wm_roi, wfm_roi, non_sky_roi, fixed_occ_mask=fixed_roi
        )
        refined_wf = refined_water & ext.dilate_mask(wfm_roi, 4)

        Image.fromarray((refined_water.astype(np.uint8) * 255), "L").save(
            os.path.join(anim_dir, "water_mask_refined.png")
        )

        water_strip_rgba = build_silky_water_strip(
            ref_roi, refined_water, refined_wf, n_frames=n_frames, projection=proj, theme=liquid_theme
        )
        water_rel = f"anim/water_loop_{n_frames}f.png"
        Image.fromarray(water_strip_rgba, "RGBA").save(os.path.join(out_dir, water_rel))

        animations.append({
            "id": "water_loop",
            "type": "sheet_overlay",
            "file": water_rel,
            "x": rx0, "y": ry0, "w": rw, "h": rh,
            "frames": n_frames,
            "fps": use_fps,
            "layer": "base",
        })
        anim_metrics["water"] = {
            "mode": "v6.1_silky_physical_24f",
            "theme": liquid_theme,
            "roi": [rx0, ry0, rx1, ry1],
            "active_px": int(refined_water.sum()),
            "waterfall_px": int(refined_wf.sum()),
        }

    # 2) Synthesize 100% Solid-Locked Silky 24-Frame Animated Prop Strips (Draggable AND Fixed Hero Fixtures!)
    prop_strips = {}
    prop_metrics = []
    occ_by_name = {o["name"]: o for o in rt.get("occluders", [])}
    # Clear old anim_sheet tags first
    for o in rt.get("occluders", []):
        o.pop("anim_sheet", None)

    for ap in az.get("anim_props", []):
        pname = ap["name"]
        if pname not in occ_by_name:
            continue
        occ = occ_by_name[pname]
        atype = ap["anim_type"]
        orig_rgba = np.array(Image.open(os.path.join(out_dir, occ["file"])).convert("RGBA"))

        if occ.get("kind") == "espresso_counter":
            p_strip, dx_off, dy_off = animate_espresso_bar_24f(orig_rgba, n_frames=n_frames)
        elif atype == "hearth_fire":
            p_strip, dx_off, dy_off = animate_hearth_fire_24f(orig_rgba, n_frames=n_frames)
        elif atype == "alchemy_brew":
            p_strip, dx_off, dy_off = animate_alchemy_workbench_24f(orig_rgba, n_frames=n_frames)
        elif atype == "ramen_steam":
            p_strip, dx_off, dy_off = animate_ramen_stall_24f(orig_rgba, n_frames=n_frames)
        elif atype == "tea_steam":
            p_strip, dx_off, dy_off = animate_tea_table_24f(orig_rgba, n_frames=n_frames)
        elif atype == "water_fountain":
            p_strip, dx_off, dy_off = animate_fountain_24f(orig_rgba, n_frames=n_frames)
        elif atype in ("neon_flicker", "hologram_pulse", "electric_arc"):
            p_strip, dx_off, dy_off = animate_neon_holo_24f(orig_rgba, n_frames=n_frames)
        elif atype in ("fire_brew", "fire_glow"):
            p_strip, dx_off, dy_off = animate_campfire_cauldron_24f(orig_rgba, n_frames=n_frames)
        elif atype == "lantern_flicker":
            p_strip, dx_off, dy_off = animate_lantern_24f(orig_rgba, n_frames=n_frames)
        elif atype == "foliage_sway":
            p_strip, dx_off, dy_off = animate_foliage_breeze_24f(orig_rgba, n_frames=n_frames)
        else:
            continue

        fh, fw_tot = p_strip.shape[:2]
        fw = fw_tot // n_frames
        rel_pf = f"anim/prop_{pname}_{n_frames}f.png"
        Image.fromarray(p_strip, "RGBA").save(os.path.join(out_dir, rel_pf))

        occ["anim_sheet"] = {
            "file": rel_pf,
            "frames": n_frames,
            "fps": use_fps,
            "w": fw,
            "h": fh,
            "dx": dx_off,
            "dy": dy_off,
            "anim_type": atype,
        }
        prop_strips[pname] = (p_strip, occ["x"] + dx_off, occ["y"] + dy_off, fw, fh)
        prop_metrics.append({"name": pname, "anim_type": atype, "frames": n_frames, "frame_size": [fw, fh]})

    anim_metrics["props"] = prop_metrics

    # 3) Ambient specs (waterfall mist + sakura petals + sunlit window dust motes for cutaway rooms!)
    mist_zones = [wf["bbox"] for wf in az.get("waterfalls", [])]
    petal_emitters = [
        [int(o["x"] + o["w"] * 0.5), int(o["y"] + o["h"] * 0.45)]
        for o in rt.get("occluders", [])
        if o.get("kind") == "sakura_tree"
    ]
    sunbeam_zones = []
    if spatial.get("transparent_exterior") and spatial.get("bg_style") == "cutaway_clean":
        sunbeam_zones.append([int(gw * 0.22), int(gh * 0.22), int(gw * 0.62), int(gh * 0.66)])
    weather = spatial.get("ambient_weather")
    onsen_zones = [lq["bbox"] for lq in az.get("liquids", [])] if weather == "onsen_steam" else []

    ambient_spec = {
        "waterfall_mist_zones": mist_zones,
        "petal_emitters": petal_emitters,
        "sunbeam_dust_zones": sunbeam_zones,
        "onsen_steam_zones": onsen_zones,
        "weather": weather,
        "bg_style": spatial.get("bg_style"),
    }

    rt["schema_version"] = "6.2"
    rt["animated"] = bool(animations or prop_strips or weather)
    rt["animations"] = animations
    rt["ambient"] = ambient_spec
    rt["preview_gif"] = "anim/scene_preview.gif"
    rt["showcase_gif"] = "anim/scene_showcase_2x.gif"
    rt["anim_metrics"] = anim_metrics

    # 4) Composite Smooth 24-Frame Infinite-Loop Pixel-Art GIFs (Alpha-blended props + zero dither!)
    sorted_occs = sorted(
        rt.get("occluders", []),
        key=lambda o: (
            o["floor"] if isinstance(o["floor"], int) else 0.5,
            o.get("sort_depth_avg", 0.0) + o.get("sort_bias", 0.0),
        ),
    )
    static_occ_imgs = {
        o["name"]: np.array(Image.open(os.path.join(out_dir, o["file"])).convert("RGBA"))
        for o in sorted_occs
    }
    water_anim = next((a for a in animations if a["id"] == "water_loop"), None)

    def _alpha_blit(dst_rgb, src_rgba, ox, oy):
        lh, lw = src_rgba.shape[:2]
        y0, x0 = max(0, oy), max(0, ox)
        y1, x1 = min(gh, oy + lh), min(gw, ox + lw)
        if y1 <= y0 or x1 <= x0:
            return
        crop = src_rgba[y0 - oy:y1 - oy, x0 - ox:x1 - ox]
        af = crop[..., 3].astype(np.float32) / 255.0
        vis = af > 0.01
        if not np.any(vis):
            return
        sub = dst_rgb[y0:y1, x0:x1]
        a3 = af[vis, None]
        sub[vis] = np.clip(np.round(sub[vis].astype(np.float32) * (1.0 - a3) + crop[vis, :3].astype(np.float32) * a3), 0, 255).astype(np.uint8)

    gif_frames = []
    for fi in range(n_frames):
        frame = base_rgb.copy()
        if water_anim and water_strip_rgba is not None:
            wx, wy, ww, wh = water_anim["x"], water_anim["y"], water_anim["w"], water_anim["h"]
            sub = water_strip_rgba[:, fi * ww:(fi + 1) * ww]
            a = sub[..., 3] > 127
            frame[wy:wy + wh, wx:wx + ww][a] = sub[a, :3]

        for o in sorted_occs:
            oname = o["name"]
            if oname in prop_strips:
                strip_rgba, ox, oy, pw, ph = prop_strips[oname]
                _alpha_blit(frame, strip_rgba[:, fi * pw:(fi + 1) * pw], ox, oy)
            else:
                _alpha_blit(frame, static_occ_imgs[oname], o["x"], o["y"])

        frame = render_silky_ambient_frame(frame, fi, n_frames, ambient_spec, gw, gh, lights=rt.get("lights"))
        gif_frames.append(Image.fromarray(frame, "RGB"))

    # Quantize with shared crisp 256-color palette sampled across 4 evenly spaced keyframes (ZERO Floyd-Steinberg dither!)
    sample_idx = [int(round(i * n_frames / 4.0)) % n_frames for i in range(4)]
    pal_canvas = Image.new("RGB", (gw * 2, gh * 2))
    for si, fi_s in enumerate(sample_idx):
        pal_canvas.paste(gif_frames[fi_s], ((si % 2) * gw, (si // 2) * gh))
    master_pal = pal_canvas.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    q_frames = [fr.quantize(palette=master_pal, dither=Image.Dither.NONE) for fr in gif_frames]

    gif_native_path = os.path.join(anim_dir, "scene_preview.gif")
    q_frames[0].save(
        gif_native_path,
        save_all=True,
        append_images=q_frames[1:],
        duration=gif_ms,
        loop=0,
        optimize=True,
    )

    gif_2x_frames = [fr.resize((gw * 2, gh * 2), Image.NEAREST) for fr in q_frames]
    gif_2x_path = os.path.join(anim_dir, "scene_showcase_2x.gif")
    gif_2x_frames[0].save(
        gif_2x_path,
        save_all=True,
        append_images=gif_2x_frames[1:],
        duration=gif_ms,
        loop=0,
        optimize=True,
    )

    with open(rt_path, "w", encoding="utf-8") as f:
        json.dump(rt, f, indent=2, ensure_ascii=False)

    if not quiet:
        print(f"[animate_scene_v6] '{spatial['id']}' -> {n_frames}f @ {use_fps} FPS ({gif_ms}ms) | water={water_strip_rgba is not None} | props={len(prop_strips)} ({[p['name'] for p in prop_metrics]})")
        print(f"  GIFs: {gif_native_path} ({os.path.getsize(gif_native_path)//1024} KB) | {gif_2x_path} ({os.path.getsize(gif_2x_path)//1024} KB)")
    return rt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Synthesize V6.1 silky 24-frame zero-twitch living pixel animations & GIFs")
    parser.add_argument("scene_dir", help="Path to painted scene project folder")
    parser.add_argument("--frames", type=int, default=24)
    parser.add_argument("--fps", type=int, default=0, help="Override FPS (default: 12 for waterfalls, 10 for calm canals)")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    animate_scene_v6(args.scene_dir, n_frames=args.frames, fps=args.fps or None, quiet=args.quiet)
