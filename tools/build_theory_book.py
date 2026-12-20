"""
Two-preset Theory Textbook Converter for 자격증 이론 뷰어 (format=1, ZIP_STORED).
- Strictly READ-ONLY on source folders; pure Pillow + NumPy (no OpenCV dependency).
- Preset 'phone-scan' (Stage 2 Pipeline):
  1. Contiguous spiral-ring peak detection & text-safe 2-page split (zero text clipping)
  2. Blank half-page skip (preserves exact TOC page alignment)
  3. Outer dark desk/cover border stripping (strictly boundary-anchored)
  4. Text-baseline multi-band Tikhonov nonlinear mesh rectification (PIL MESH, C0-continuous
     horizontal quads — flattens top/mid/bottom independently with zero line bulging,
     with automatic cover/graphic-page protection)
  5. MRC-inspired Foreground/Background layer separation (smooth illumination leveling,
     pure white paper with bleed-through suppression, denoised flat shaded boxes, crisp text)
  6. Uniform book-proportion canvas normalization (consistent height & font scale in 2-page view)
  7. Crisp WebP encoding (multiprocessing accelerated) + automatic QA sheet & defect audit JSON
- Preset 'clean': zero image filtering/alteration, preserves original scan appearance, crisp WebP.
"""
import argparse
import hashlib
import io
import json
import os
import re
import uuid
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

NAMESPACE_UUID = uuid.UUID("4a91d2c8-7e31-5b04-8f2a-1c9d3e5f7012")


def natkey(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def load_image_rgb(path: Path) -> np.ndarray:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im).convert("RGB")
        return np.array(im)


def _to_gray_u8(rgb: np.ndarray) -> np.ndarray:
    return (0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]).astype(np.uint8)


def find_spiral_gutter(rgb: np.ndarray) -> tuple[int, int]:
    """
    Contiguous spiral-ring detection starting from the dark spine center peak.
    Expands outward only while dark ring density stays continuous so it NEVER jumps
    across white inner margins into body text or cover graphics.
    """
    h, w = rgb.shape[:2]
    gray = _to_gray_u8(rgb)
    x0, x1 = int(w * 0.42), int(w * 0.58)
    strip = gray[int(h * 0.05) : int(h * 0.95), x0:x1]
    very_dark = (strip < 85).mean(axis=0)
    k = 11
    sm = np.convolve(very_dark, np.ones(k) / k, mode="same")

    peak_local = int(np.argmax(sm))
    if float(sm[peak_local]) < 0.20:
        return int(w * 0.48), int(w * 0.52)

    l_idx = peak_local
    while l_idx > 0 and sm[l_idx] >= 0.055:
        l_idx -= 1
    r_idx = peak_local
    while r_idx < len(sm) - 1 and sm[r_idx] >= 0.055:
        r_idx += 1

    gx0 = x0 + l_idx
    gx1 = x0 + r_idx
    col_dark = (gray[int(h * 0.05) : int(h * 0.95), :] < 110).mean(axis=0)
    for _ in range(10):
        if gx0 > int(w * 0.40) and col_dark[gx0] > 0.04:
            gx0 -= 1
        else:
            break
    for _ in range(10):
        if gx1 < int(w * 0.60) and col_dark[gx1] > 0.04:
            gx1 += 1
        else:
            break

    return max(int(w * 0.40), gx0 - 3), min(int(w * 0.60), gx1 + 3)


def detect_and_strip_edge_spiral(rgb: np.ndarray) -> tuple[np.ndarray, str, int]:
    """
    Detect periodic spiral rings + punch holes along the LEFT or RIGHT edge of a single portrait page,
    and cleanly crop off ONLY the spiral side without touching opposite-edge tabs (e.g. DAY index tabs)
    or body text.
    """
    h, w = rgb.shape[:2]
    gray = _to_gray_u8(rgb)
    y0, y1 = int(h * 0.04), int(h * 0.96)
    band_g = gray[y0:y1, :]
    bh = band_g.shape[0]
    n_seg = 20
    seg_h = max(8, bh // n_seg)

    def analyze_edge(sub: np.ndarray, from_right: bool) -> tuple[float, int]:
        if from_right:
            sub = sub[:, ::-1]
        sw = sub.shape[1]
        v_diff = np.abs(np.diff(sub.astype(np.int16), axis=0, prepend=sub[:1, :].astype(np.int16)))
        is_hole_or_ring = (sub < 105) | (v_diff > 32)

        seg_hits = np.zeros((n_seg, sw), dtype=np.float32)
        hole_hits = np.zeros((n_seg, sw), dtype=np.float32)
        for s in range(n_seg):
            sy0 = s * seg_h
            sy1 = min(bh, (s + 1) * seg_h)
            seg_hits[s] = (is_hole_or_ring[sy0:sy1, :].mean(axis=0) > 0.08).astype(np.float32)
            hole_hits[s] = ((sub[sy0:sy1, :] < 95).mean(axis=0) > 0.05).astype(np.float32)
        seg_cov = seg_hits.mean(axis=0)
        hole_cov = hole_hits.mean(axis=0)

        dark_col = (sub < 130).astype(np.float32)
        step_y = max(1, bh // 240)
        ds = dark_col[::step_y, :]
        transitions = (np.abs(np.diff(ds, axis=0)) > 0.5).sum(axis=0)

        spiral_mask = (seg_cov >= 0.55) & (transitions >= 16)
        peak_lim = max(12, int(w * 0.105))
        score = float((seg_cov[:peak_lim] * np.minimum(transitions[:peak_lim], 50) * (hole_cov[:peak_lim] + 0.2)).max())

        if not spiral_mask[:peak_lim].any():
            return score, 0

        hole_zone = (hole_cov >= 0.35) & (transitions >= 12)
        combined = hole_zone | spiral_mask
        # Punch holes always sit inside the outer 10.5% of width; body text/checkboxes start beyond ~11.5%
        idxs = np.where(combined[: int(w * 0.105)])[0]
        if len(idxs) == 0:
            return score, 0

        # Bridge the white paper gap (~3-4.5% of width) between the outer wire and the inner punch holes
        max_gap = max(24, int(w * 0.055))
        inner_col = int(idxs[0])
        for c in idxs[1:]:
            if int(c) - inner_col <= max_gap:
                inner_col = int(c)
            else:
                break

        cut = inner_col + 6
        for _ in range(16):
            if cut < sw - 1 and (hole_cov[cut] > 0.16 or seg_cov[cut] > 0.28):
                cut += 1
            else:
                break
        return score, min(cut + 6, int(w * 0.112))

    sw = int(w * 0.13)
    l_score, l_cut = analyze_edge(band_g[:, :sw], from_right=False)
    r_score, r_cut = analyze_edge(band_g[:, w - sw :], from_right=True)

    if l_score >= 8.0 and l_score > r_score * 1.4 and l_cut >= int(w * 0.03):
        return rgb[:, l_cut:], "L", l_cut
    if r_score >= 8.0 and r_score > l_score * 1.4 and r_cut >= int(w * 0.03):
        return rgb[:, : w - r_cut], "R", r_cut
    return rgb, "none", 0


def is_full_color_or_cover(rgb: np.ndarray) -> bool:
    """Detect full-bleed colored divider/cover pages (e.g. yellow DAY dividers, blue Unit covers)."""
    h, w = rgb.shape[:2]
    mid = rgb[int(h * 0.08) : int(h * 0.92), int(w * 0.08) : int(w * 0.92)].astype(np.float32)
    chroma = float((mid.max(axis=2) - mid.min(axis=2)).mean())
    lum = float(mid.mean())
    return chroma > 24.0 or lum < 185.0


def enhance_color_page_gentle(rgb: np.ndarray) -> np.ndarray:
    """Color-faithful subtle clarity polish for full-bleed colored covers & dividers."""
    arr = rgb.astype(np.float32)
    blur = np.array(Image.fromarray(rgb).filter(ImageFilter.GaussianBlur(radius=0.9)), dtype=np.float32)
    return np.clip(arr + 0.12 * (arr - blur), 0.0, 255.0).astype(np.uint8)


def is_blank_page(rgb: np.ndarray) -> bool:
    h, w = rgb.shape[:2]
    gray = _to_gray_u8(rgb)
    inner = gray[int(h * 0.08) : int(h * 0.92), int(w * 0.08) : int(w * 0.92)]
    return float((inner < 180).mean()) < 0.0022


def strip_outer_dark_borders(rgb: np.ndarray, side: str) -> np.ndarray:
    """
    Remove dark desk/cover strips ONLY when anchored near the outer image boundary.
    Preserves printed interior header/footer rules safely.
    """
    h, w = rgb.shape[:2]
    gray = _to_gray_u8(rgb)
    sat = rgb.max(axis=2).astype(np.int16) - rgb.min(axis=2).astype(np.int16)

    def find_cut(line_dark: np.ndarray, line_sat: np.ndarray, max_cut: int, anchor_limit: int) -> int:
        # Must have dark/desk pixels starting very close to the boundary (within anchor_limit)
        if not ((line_dark[:anchor_limit] > 0.14).any() or (line_sat[:anchor_limit] > 0.22).any()):
            return 0
        band = (line_dark[:max_cut] > 0.16) | (line_sat[:max_cut] > 0.24)
        if not band.any():
            return 0
        # Walk contiguously from first dark index (allowing tiny 3px gaps inside a desk/shadow band)
        first_d = int(np.where(band)[0][0])
        if first_d > anchor_limit:
            return 0
        last_d = first_d
        gap_run = 0
        for idx in range(first_d + 1, max_cut):
            if band[idx] or line_dark[idx] > 0.10 or line_sat[idx] > 0.18:
                last_d = idx
                gap_run = 0
            else:
                gap_run += 1
                if gap_run >= 5:
                    break
        after_s = min(len(line_dark) - 1, last_d + 2)
        after_e = min(len(line_dark), last_d + 16)
        if after_e > after_s and line_dark[after_s:after_e].mean() < 0.06:
            return last_d + 4
        return last_d + 2

    mid_x0, mid_x1 = int(w * 0.06), int(w * 0.94)
    mid_y0, mid_y1 = int(h * 0.06), int(h * 0.94)

    row_dark = (gray[:, mid_x0:mid_x1] < 165).mean(axis=1)
    row_sat = (sat[:, mid_x0:mid_x1] > 28).mean(axis=1)
    col_dark = (gray[mid_y0:mid_y1, :] < 165).mean(axis=0)
    col_sat = (sat[mid_y0:mid_y1, :] > 28).mean(axis=0)

    top_cut = find_cut(row_dark, row_sat, int(h * 0.055), max(12, int(h * 0.015)))
    bot_cut = find_cut(row_dark[::-1], row_sat[::-1], int(h * 0.055), max(12, int(h * 0.015)))
    left_cut = find_cut(col_dark, col_sat, int(w * 0.045) if side != "R" else int(w * 0.020), max(10, int(w * 0.014)))
    right_cut = find_cut(col_dark[::-1], col_sat[::-1], int(w * 0.045) if side != "L" else int(w * 0.020), max(10, int(w * 0.014)))

    y0, y1 = top_cut, h - bot_cut
    x0, x1 = left_cut, w - right_cut
    if y1 - y0 < h * 0.72 or x1 - x0 < w * 0.72:
        return rgb
    return rgb[y0:y1, x0:x1]


def _measure_band_angle(ink_band: np.ndarray, a_min: float = -3.0, a_max: float = 3.0) -> tuple[float, float]:
    """Zero-bias horizontal line angle estimation using constant +0.5px subpixel affine shift."""
    bh, bw = ink_band.shape
    if (ink_band > 22.0).mean() < 0.0035:
        return 0.0, 0.0
    im = Image.fromarray(np.clip(ink_band, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=1.1))
    cx, cy = bw / 2.0, bh / 2.0
    m0, m1 = int(bw * 0.04), int(bw * 0.96)

    coarse = np.arange(a_min, a_max + 0.001, 0.15)
    scores = []
    for a in coarse:
        rad = np.deg2rad(float(a))
        c, s = float(np.cos(rad)), float(np.sin(rad))
        affine = (c, -s, cx - c * cx + s * cy + 0.5, s, c, cy - s * cx - c * cy + 0.5)
        rot = np.array(
            im.transform((bw, bh), Image.Transform.AFFINE, affine, resample=Image.Resampling.BILINEAR, fillcolor=0),
            dtype=np.float32,
        )
        scores.append(float(np.var(rot[:, m0:m1].sum(axis=1))))
    scores_arr = np.array(scores)
    bi = int(np.argmax(scores_arr))
    best_a = float(coarse[bi])
    med = float(np.median(scores_arr))
    conf = float(scores_arr[bi] / max(1e-6, med))

    fine = np.arange(best_a - 0.16, best_a + 0.161, 0.03)
    f_scores = []
    for a in fine:
        rad = np.deg2rad(float(a))
        c, s = float(np.cos(rad)), float(np.sin(rad))
        affine = (c, -s, cx - c * cx + s * cy + 0.5, s, c, cy - s * cx - c * cy + 0.5)
        rot = np.array(
            im.transform((bw, bh), Image.Transform.AFFINE, affine, resample=Image.Resampling.BILINEAR, fillcolor=0),
            dtype=np.float32,
        )
        f_scores.append(float(np.var(rot[:, m0:m1].sum(axis=1))))
    best_a = float(fine[int(np.argmax(f_scores))])
    return round(best_a, 3), round(conf, 3)


def _solve_smooth_angle_curve(ys: list[float], angs: list[float], ws: list[float], n_knots: int = 11) -> np.ndarray:
    """Solve Tikhonov-regularized smooth angle curve theta(y) across n_knots in [0, 1]."""
    H = np.zeros((n_knots, n_knots), dtype=np.float64)
    g = np.zeros(n_knots, dtype=np.float64)

    for y, a, w in zip(ys, angs, ws):
        pos = np.clip(y * (n_knots - 1), 0.0, n_knots - 1.00001)
        i0 = int(np.floor(pos))
        i1 = min(n_knots - 1, i0 + 1)
        t = pos - i0
        b = np.zeros(n_knots, dtype=np.float64)
        b[i0] = 1.0 - t
        b[i1] += t
        H += w * np.outer(b, b)
        g += w * a * b

    # 1st derivative smoothness
    lam1 = 0.06
    for i in range(n_knots - 1):
        d = np.zeros(n_knots)
        d[i] = -1.0
        d[i + 1] = 1.0
        H += lam1 * np.outer(d, d)

    # 2nd derivative smoothness (prevents kinks/wobbles)
    lam2 = 0.65
    for i in range(1, n_knots - 1):
        d = np.zeros(n_knots)
        d[i - 1] = 1.0
        d[i] = -2.0
        d[i + 1] = 1.0
        H += lam2 * np.outer(d, d)

    # Gentle zero-angle damping
    H += 0.015 * np.eye(n_knots)
    theta_knots = np.linalg.solve(H, g)
    return np.clip(theta_knots, -2.6, 2.6)


def rectify_nonlinear_mesh(rgb: np.ndarray, is_cover: bool = False) -> tuple[np.ndarray, dict]:
    """
    Stage 2: Text-baseline multi-band nonlinear piecewise mesh rectification.
    Flattens top, middle, and bottom independently via 10 C0-continuous horizontal quad strips
    while keeping every horizontal text line straight (zero bulging).
    Automatically protects cover pages and illustration-heavy pages.
    """
    if is_cover:
        return rgb, {"applied": False, "reason": "cover_protected", "max_deg": 0.0, "knots": []}

    h, w = rgb.shape[:2]
    gray = Image.fromarray(rgb).convert("L")
    crop = gray.crop((int(w * 0.03), 0, int(w * 0.97), h))
    tw = 360
    th = max(120, int(crop.size[1] * tw / max(1, crop.size[0])))
    small_pil = crop.resize((tw, th), Image.Resampling.BILINEAR)
    small = np.array(small_pil, dtype=np.float32)

    # Guard against cover / heavy illustration pages
    dark_frac = float((small < 130).mean())
    if dark_frac > 0.145:
        return rgb, {"applied": False, "reason": f"graphic_page(dark={dark_frac:.2f})", "max_deg": 0.0, "knots": []}

    # Local-contrast stroke map: highlights text & rules, ignores shaded gray boxes
    loc_bg = np.array(
        small_pil.filter(ImageFilter.MaxFilter(size=11)).filter(ImageFilter.GaussianBlur(radius=4)),
        dtype=np.float32,
    )
    ink_loc = np.clip(loc_bg - small, 0.0, 255.0)
    gy = np.abs(np.diff(ink_loc, axis=0, prepend=ink_loc[:1, :]))
    ink = np.clip(0.55 * ink_loc + 0.75 * gy, 0.0, 255.0)
    ink = np.where(ink > 18.0, ink, 0.0)

    band_ranges = [
        (0.02, 0.19),
        (0.14, 0.34),
        (0.30, 0.50),
        (0.46, 0.66),
        (0.62, 0.82),
        (0.76, 0.96),
    ]
    ys, angs, ws = [], [], []
    for y0f, y1f in band_ranges:
        b = ink[int(th * y0f) : int(th * y1f), :]
        a, conf = _measure_band_angle(b)
        if conf >= 1.07:
            ys.append(0.5 * (y0f + y1f))
            angs.append(a)
            ws.append(float(np.clip((conf - 1.0) * 1.4, 0.10, 0.65)))

    if len(ys) < 3 or sum(ws) < 0.45:
        return rgb, {"applied": False, "reason": f"low_text_conf(n={len(ys)})", "max_deg": 0.0, "knots": []}

    # Reject isolated single-band diagram outlier (> 1.25 deg away from local neighbor median)
    if len(ys) >= 4:
        keep_y, keep_a, keep_w = [], [], []
        for i in range(len(ys)):
            nbrs = [angs[j] for j in range(len(ys)) if j != i and abs(ys[j] - ys[i]) <= 0.36]
            if nbrs and abs(angs[i] - float(np.median(nbrs))) > 1.25:
                continue
            keep_y.append(ys[i])
            keep_a.append(angs[i])
            keep_w.append(ws[i])
        if len(keep_y) >= 3:
            ys, angs, ws = keep_y, keep_a, keep_w

    n_knots = 11
    theta_knots = _solve_smooth_angle_curve(ys, angs, ws, n_knots=n_knots)
    max_deg = float(np.max(np.abs(theta_knots)))
    max_step = float(np.max(np.abs(np.diff(theta_knots))))
    span = float(np.max(theta_knots) - np.min(theta_knots))

    if max_deg < 0.22:
        return rgb, {"applied": False, "reason": "already_flat", "max_deg": round(max_deg, 2), "knots": [round(float(t), 2) for t in theta_knots]}

    # Guard against wild non-physical distortion on unusual graphic/table-only pages
    if max_step > 0.55 or span > 2.4:
        return rgb, {"applied": False, "reason": f"guard_rejected(step={max_step:.2f},span={span:.2f})", "max_deg": round(max_deg, 2), "knots": [round(float(t), 2) for t in theta_knots]}

    dys = 0.5 * w * np.tan(np.deg2rad(theta_knots))
    pad_y = int(np.max(np.abs(dys))) + 10
    pil = Image.fromarray(rgb)
    padded = ImageOps.expand(pil, border=(0, pad_y, 0, pad_y), fill=(255, 255, 255))
    ph = h + 2 * pad_y

    ky = np.linspace(0, ph, n_knots)
    mesh = []
    for i in range(n_knots - 1):
        y0_dst = int(round(ky[i]))
        y1_dst = int(round(ky[i + 1]))
        if y1_dst <= y0_dst:
            continue
        dy0 = float(dys[i])
        dy1 = float(dys[i + 1])
        src_quad = (
            0.0, y0_dst - dy0,
            0.0, y1_dst - dy1,
            float(w), y1_dst + dy1,
            float(w), y0_dst + dy0,
        )
        mesh.append(((0, y0_dst, w, y1_dst), src_quad))

    warped = padded.transform((w, ph), Image.Transform.MESH, mesh, resample=Image.Resampling.BICUBIC, fillcolor=(255, 255, 255))
    trim = pad_y // 2
    out = np.array(warped)[trim : ph - trim, :]
    return out, {
        "applied": True,
        "reason": "ok",
        "max_deg": round(max_deg, 2),
        "knots": [round(float(t), 2) for t in theta_knots],
    }


def enhance_fg_bg_separated(rgb: np.ndarray) -> np.ndarray:
    """
    Stage 2: MRC-inspired Foreground/Background layer separation.
    - Levels camera illumination smoothly (removes spiral shadow gradient)
    - Suppresses paper gray cast & faint bleed-through cleanly to pure white
    - Smooths mottled noise inside shaded gray/colored boxes without erasing tints
    - Sharpens and deepens foreground text & thin formulas while protecting white reverse text
    """
    arr = rgb.astype(np.float32)
    h, w = arr.shape[:2]

    sw, sh = max(24, w // 12), max(24, h // 12)
    pil_small = Image.fromarray(rgb).resize((sw, sh), Image.Resampling.BILINEAR)
    bg_small = pil_small.filter(ImageFilter.MaxFilter(size=15)).filter(ImageFilter.GaussianBlur(radius=10))
    bg = np.array(bg_small.resize((w, h), Image.Resampling.BILINEAR), dtype=np.float32)
    bg_safe = np.maximum(bg, 185.0)
    norm = np.clip((arr / bg_safe) * 255.0, 0.0, 255.0)
    base = 0.72 * norm + 0.28 * arr

    lum = 0.299 * base[:, :, 0] + 0.587 * base[:, :, 1] + 0.114 * base[:, :, 2]
    chroma = base.max(axis=2) - base.min(axis=2)

    q_w, q_h = max(32, w // 4), max(32, h // 4)
    lum_u8 = np.clip(lum, 0, 255).astype(np.uint8)
    lum_q = Image.fromarray(lum_u8).resize((q_w, q_h), Image.Resampling.BILINEAR)
    loc_hi = np.array(
        lum_q.filter(ImageFilter.MaxFilter(size=7)).filter(ImageFilter.GaussianBlur(radius=3)).resize((w, h), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )
    loc_lo = np.array(
        lum_q.filter(ImageFilter.MinFilter(size=7)).filter(ImageFilter.GaussianBlur(radius=3)).resize((w, h), Image.Resampling.BILINEAR),
        dtype=np.float32,
    )

    dark_drop = np.clip(loc_hi - lum, 0.0, 255.0)
    bright_rise = np.clip(lum - loc_lo, 0.0, 255.0) * (loc_lo < 115.0)

    fg_dark = np.clip((dark_drop - 18.0) / 28.0, 0.0, 1.0)
    fg_dark = np.maximum(fg_dark, np.clip((145.0 - lum) / 55.0, 0.0, 1.0))
    fg_rev = np.clip((bright_rise - 22.0) / 30.0, 0.0, 1.0)
    m_fg = np.clip(np.maximum(fg_dark, fg_rev), 0.0, 1.0)

    base_u8 = np.clip(base, 0, 255).astype(np.uint8)
    bg_smooth = np.array(Image.fromarray(base_u8).filter(ImageFilter.GaussianBlur(radius=1.3)), dtype=np.float32)
    paper_w = np.clip((lum - 226.0) / 14.0, 0.0, 1.0) * np.clip((20.0 - chroma) / 12.0, 0.0, 1.0)
    bg_layer = bg_smooth * (1.0 - paper_w[:, :, None]) + 255.0 * paper_w[:, :, None]
    m_color = np.clip((chroma - 16.0) / 24.0, 0.0, 1.0)[:, :, None]
    bg_layer = bg_layer * (1.0 - 0.55 * m_color) + base * (0.55 * m_color)

    blur_fine = np.array(Image.fromarray(base_u8).filter(ImageFilter.GaussianBlur(radius=0.8)), dtype=np.float32)
    fg_sharp = np.clip(base + 0.18 * (base - blur_fine), 0.0, 255.0)
    ink_deepen = np.clip((175.0 - lum) / 175.0, 0.0, 1.0)[:, :, None] * (1.0 - fg_rev[:, :, None])
    fg_layer = np.clip(fg_sharp * (1.0 - 0.16 * ink_deepen), 0.0, 255.0)
    fg_layer = np.clip(fg_layer + 20.0 * fg_rev[:, :, None], 0.0, 255.0)

    out = m_fg[:, :, None] * fg_layer + (1.0 - m_fg[:, :, None]) * bg_layer
    return np.clip(out, 0, 255).astype(np.uint8)


def place_on_uniform_canvas(rgb: np.ndarray, target_w: int = 1450, aspect: float = 1.435, pad: int = 22) -> np.ndarray:
    """
    Place cleaned page onto a consistent book-proportion canvas (target_w x target_h)
    without distorting aspect ratio or over-zooming sparse pages.
    """
    target_h = int(round(target_w * aspect))
    pil = Image.fromarray(rgb)
    w, h = pil.size
    avail_w = target_w - 2 * pad
    avail_h = target_h - 2 * pad
    scale = min(avail_w / float(w), avail_h / float(h))
    nw = max(1, int(round(w * scale)))
    nh = max(1, int(round(h * scale)))
    resized = pil.resize((nw, nh), Image.Resampling.LANCZOS)

    canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
    ox = (target_w - nw) // 2
    oy = (target_h - nh) // 2
    canvas.paste(resized, (ox, oy))
    return np.array(canvas)


def encode_webp(rgb: np.ndarray, max_width: int, quality: int) -> tuple[bytes, int, int]:
    pil = Image.fromarray(rgb)
    w, h = pil.size
    if w > max_width:
        nh = max(1, int(round(h * (max_width / float(w)))))
        pil = pil.resize((max_width, nh), Image.Resampling.LANCZOS)
        w, h = max_width, nh
    buf = io.BytesIO()
    pil.save(buf, format="WEBP", quality=quality, method=4)
    return buf.getvalue(), w, h


def _check_page_anomalies(proc_rgb: np.ndarray, pad: int = 22) -> dict:
    """Quick post-process QA check for edge-touching ink or remaining dark desk borders."""
    gray = _to_gray_u8(proc_rgb)
    h, w = gray.shape
    # Check outer band right inside the canvas padding
    b = pad
    top_dark = float((gray[b : b + 16, b + 20 : w - b - 20] < 95).mean())
    bot_dark = float((gray[h - b - 16 : h - b, b + 20 : w - b - 20] < 95).mean())
    left_dark = float((gray[b + 20 : h - b - 20, b : b + 16] < 95).mean())
    right_dark = float((gray[b + 20 : h - b - 20, w - b - 16 : w - b] < 95).mean())
    # Check very edge (first 4px inside pad) for possible clipped text
    l_edge = float((gray[b + 30 : h - b - 30, b : b + 4] < 150).mean())
    r_edge = float((gray[b + 30 : h - b - 30, w - b - 4 : w - b] < 150).mean())
    return {
        "dark_border": round(max(top_dark, bot_dark, left_dark, right_dark), 3),
        "lr_edge_ink": round(max(l_edge, r_edge), 3),
    }


def _process_one_file(args):
    fi, fp_str, preset, max_width, quality, want_qa = args
    fp = Path(fp_str)
    rgb = load_image_rgb(fp)
    h, w = rgb.shape[:2]

    if preset == "phone-scan" and w > h * 1.15:
        lx1, rx0 = find_spiral_gutter(rgb)
        halves = [("L", rgb[:, :lx1]), ("R", rgb[:, rx0:])]
    else:
        halves = [("S", rgb)]

    results = []
    for side, half in halves:
        if preset == "phone-scan" and len(halves) > 1 and is_blank_page(half):
            continue
        mesh_info = {"applied": False, "reason": "clean", "max_deg": 0.0, "knots": []}
        if preset == "phone-scan":
            sp_side = side
            work_img = half
            if len(halves) == 1:
                work_img, edge_sp, _ = detect_and_strip_edge_spiral(work_img)
                if edge_sp != "none":
                    sp_side = edge_sp
            clean_b = strip_outer_dark_borders(work_img, sp_side)
            full_color = is_full_color_or_cover(clean_b)
            rect, mesh_info = rectify_nonlinear_mesh(clean_b, is_cover=(fi == 0 or full_color))
            enh = enhance_color_page_gentle(rect) if full_color else enhance_fg_bg_separated(rect)
            proc = place_on_uniform_canvas(enh, target_w=max_width)
            anom = _check_page_anomalies(proc)
        else:
            proc = half
            anom = {"dark_border": 0.0, "lr_edge_ink": 0.0}

        webp_bytes, pw, ph = encode_webp(proc, max_width=max_width, quality=quality)
        qa_pair = None
        if want_qa:
            r_pil = Image.fromarray(half)
            p_pil = Image.fromarray(proc)
            r_pil.thumbnail((580, 460), Image.Resampling.LANCZOS)
            p_pil.thumbnail((580, 460), Image.Resampling.LANCZOS)
            knots = mesh_info.get("knots") or []
            k_txt = f"mesh T={knots[0]:+.2f}/M={knots[len(knots)//2]:+.2f}/B={knots[-1]:+.2f}" if mesh_info.get("applied") and knots else f"mesh={mesh_info.get('reason')}"
            qa_pair = (f"{fp.name} {side} ({k_txt})", r_pil, p_pil)
        results.append((fp.name, side, pw, ph, webp_bytes, mesh_info, anom, qa_pair))
    return fi, results


def convert_book(
    src_dir: Path,
    out_zip: Path,
    title: str,
    certificate: str,
    preset: str,
    toc: list,
    max_width: int = 1450,
    quality: int = 84,
    qa_sheet_path: Path | None = None,
    workers: int | None = None,
    audit_json_path: Path | None = None,
):
    files = sorted(
        [f for f in src_dir.iterdir() if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png")],
        key=lambda x: natkey(x.name),
    )
    assert files, f"이미지 파일이 없습니다: {src_dir}"

    sample_file_idxs = {0, min(20, len(files) - 1), len(files) // 3, len(files) // 2, (2 * len(files)) // 3}
    tasks = [(fi, str(fp), preset, max_width, quality, fi in sample_file_idxs) for fi, fp in enumerate(files)]

    n_workers = workers or max(1, min(8, (os.cpu_count() or 4) - 1))
    ordered = [None] * len(files)
    done = 0
    with ProcessPoolExecutor(max_workers=n_workers) as pool:
        for fi, res in pool.map(_process_one_file, tasks, chunksize=2):
            ordered[fi] = res
            done += 1
            if done % 25 == 0 or done == len(files):
                print(f"  [{title}] {done}/{len(files)} files processed (workers={n_workers})", flush=True)

    book_id = str(uuid.uuid5(NAMESPACE_UUID, f"theory|{certificate}|{title}|v1"))
    pages_meta = []
    page_blobs = []
    hashes = {}
    qa_samples = []
    mesh_applied_cnt = 0
    max_mesh_deg = 0.0
    flagged_pages = []
    skipped_reasons = {}

    for res in ordered:
        for fname, side, pw, ph, webp_bytes, mesh_info, anom, qa_pair in res:
            idx1 = len(pages_meta) + 1
            rel_name = f"pages/p{idx1:04d}.webp"
            hashes[rel_name] = hashlib.sha256(webp_bytes).hexdigest()
            pages_meta.append({
                "index": idx1,
                "file": rel_name,
                "w": pw,
                "h": ph,
                "sourceFile": fname,
                "sourceSide": side,
            })
            page_blobs.append((rel_name, webp_bytes))

            if mesh_info.get("applied"):
                mesh_applied_cnt += 1
                max_mesh_deg = max(max_mesh_deg, float(mesh_info.get("max_deg", 0.0)))
            else:
                r = str(mesh_info.get("reason", "unknown"))
                skipped_reasons[r] = skipped_reasons.get(r, 0) + 1

            flags = []
            if anom["dark_border"] > 0.14:
                flags.append(f"dark_border={anom['dark_border']}")
            if anom["lr_edge_ink"] > 0.04:
                flags.append(f"lr_edge_ink={anom['lr_edge_ink']}")
            if float(mesh_info.get("max_deg", 0.0)) >= 2.2:
                flags.append(f"large_mesh={mesh_info['max_deg']}")
            if flags:
                flagged_pages.append({
                    "page": idx1,
                    "sourceFile": fname,
                    "side": side,
                    "flags": flags,
                    "mesh": mesh_info,
                })

            if qa_pair is not None and len(qa_samples) < 8:
                qa_samples.append((f"p{idx1:04d} {qa_pair[0]}", qa_pair[1], qa_pair[2]))

    clean_toc = [
        {"level": int(it.get("level", 1)), "title": str(it["title"]), "page": max(1, min(len(pages_meta), int(it["page"])))}
        for it in toc
    ]

    book_obj = {
        "format": 1,
        "id": book_id,
        "version": 1,
        "title": title,
        "certificate": certificate,
        "preset": preset,
        "pageCount": len(pages_meta),
        "toc": clean_toc,
        "pages": pages_meta,
        "hashes": hashes,
    }
    book_bytes = json.dumps(book_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    book_sha = hashlib.sha256(book_bytes).hexdigest()

    out_zip.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_STORED) as zf:
        zf.writestr("book.json", book_bytes)
        zf.writestr("book.sha256", book_sha.encode("utf-8"))
        for rel_name, data in page_blobs:
            zf.writestr(rel_name, data)

    mb = out_zip.stat().st_size / (1024 ** 2)
    print(
        f"  PACKAGED: {out_zip.name} | {len(pages_meta)} pages | {mb:.2f} MB | "
        f"mesh_applied={mesh_applied_cnt}/{len(pages_meta)} (max {max_mesh_deg:.2f} deg) | flagged={len(flagged_pages)}",
        flush=True,
    )

    if audit_json_path:
        audit_json_path.parent.mkdir(parents=True, exist_ok=True)
        audit_data = {
            "title": title,
            "zip": out_zip.name,
            "pageCount": len(pages_meta),
            "sizeMB": round(mb, 2),
            "meshApplied": mesh_applied_cnt,
            "maxMeshDeg": round(max_mesh_deg, 2),
            "skippedReasons": skipped_reasons,
            "flaggedCount": len(flagged_pages),
            "flaggedPages": flagged_pages,
        }
        audit_json_path.write_text(json.dumps(audit_data, ensure_ascii=False, indent=2), encoding="utf-8")

    if qa_sheet_path and qa_samples:
        row_h = 490
        w_out = 1220
        sheet = Image.new("RGB", (w_out, row_h * len(qa_samples) + 20), (236, 240, 238))
        draw = ImageDraw.Draw(sheet)
        for ri, (lbl, r_pil, p_pil) in enumerate(qa_samples):
            y0 = 10 + ri * row_h
            draw.rectangle([5, y0, w_out - 5, y0 + row_h - 6], outline=(180, 188, 184), fill=(255, 255, 255))
            draw.text((12, y0 + 5), f"{lbl}   [Left: Raw | Right: Stage2 Mesh + FG/BG + Uniform]", fill=(20, 83, 60))
            sheet.paste(r_pil, (14, y0 + 26))
            sheet.paste(p_pil, (614, y0 + 26))
        qa_sheet_path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(qa_sheet_path, quality=90)


def update_zip_toc_only(zip_path: Path, toc: list):
    """Fast in-place TOC metadata update without re-encoding clean pages."""
    with zipfile.ZipFile(zip_path, "r") as zin:
        book_obj = json.loads(zin.read("book.json").decode("utf-8"))
        n_pages = len(book_obj["pages"])
        book_obj["toc"] = [
            {"level": int(it.get("level", 1)), "title": str(it["title"]), "page": max(1, min(n_pages, int(it["page"])))}
            for it in toc
        ]
        book_bytes = json.dumps(book_obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        book_sha = hashlib.sha256(book_bytes).hexdigest()
        tmp = zip_path.with_suffix(".tmp.zip")
        with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_STORED) as zout:
            zout.writestr("book.json", book_bytes)
            zout.writestr("book.sha256", book_sha.encode("utf-8"))
            for info in zin.infolist():
                if info.filename in ("book.json", "book.sha256"):
                    continue
                zout.writestr(info.filename, zin.read(info.filename))
    tmp.replace(zip_path)
    print(f"  UPDATED TOC ONLY: {zip_path.name} ({len(book_obj['toc'])} TOC items)", flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--cert", required=True)
    ap.add_argument("--preset", choices=["phone-scan", "clean"], required=True)
    ap.add_argument("--toc-json", type=Path)
    ap.add_argument("--max-width", type=int, default=1450)
    ap.add_argument("--quality", type=int, default=84)
    ap.add_argument("--qa-sheet", type=Path)
    ap.add_argument("--audit-json", type=Path)
    args = ap.parse_args()
    toc = json.loads(args.toc_json.read_text(encoding="utf-8")) if args.toc_json and args.toc_json.exists() else []
    convert_book(
        args.src,
        args.out,
        args.title,
        args.cert,
        args.preset,
        toc,
        args.max_width,
        args.quality,
        args.qa_sheet,
        audit_json_path=args.audit_json,
    )


if __name__ == "__main__":
    main()
