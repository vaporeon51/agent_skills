#!/usr/bin/env python3
"""
Production K-pop 4K Fancam Clip Renderer.

Features:
- Auto-adapts to both 16:9 horizontal 4K (3840x2160) and 9:16 vertical 4K (2160x3840)
- Focal-zone aspect ratios: 9:16, 1:2, 2:3, 3:4, 4:5, 1:1 (or custom W:H / float)
- Automatic smooth gimbal subject tracking (--auto-track) seeded by 1+ anchor keyframes
- C1-smooth cubic smoothstep keyframe pan/tilt via native ffmpeg crop expression
- Native frame-preserving slow-mo (setpts + explicit -r) with optional minterpolate
- Crisp Lanczos downscale + CAS sharpening + silent faststart H.264 MP4 output
- Automatic in-memory Frame-0 (t=0.00s) luma guard + opt-in --poster-out JPEG export
- Automatic post-render optical sharpness QA (FSNR, FFT_D, MSR on 15%/50%/85% frames)
- Optional palette-optimized GIF (gifsicle) and animated WebP (gif2webp or libwebp)
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

ASPECTS = {
    "1:2": 0.5,
    "9:16": 9 / 16,
    "2:3": 2 / 3,
    "3:4": 3 / 4,
    "4:5": 4 / 5,
    "1:1": 1.0,
}

QUALITY_PRESETS = {
    "480p": {"height": 854, "square_cap": 854, "crf": 18, "maxrate": "6M", "bufsize": "12M"},
    "720p": {"height": 1280, "square_cap": 1080, "crf": 18, "maxrate": "10M", "bufsize": "20M"},
    "1080p": {"height": 1920, "square_cap": 1080, "crf": 19, "maxrate": "12M", "bufsize": "24M"},
}


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


def parse_aspect(aspect_str):
    if aspect_str in ASPECTS:
        return ASPECTS[aspect_str]
    if ":" in aspect_str:
        w, h = map(float, aspect_str.split(":", 1))
        if w <= 0 or h <= 0:
            raise ValueError(f"Invalid aspect ratio: {aspect_str}")
        return w / h
    val = float(aspect_str)
    if val <= 0:
        raise ValueError(f"Invalid aspect ratio: {aspect_str}")
    return val


def probe_video(path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,duration",
        "-show_entries", "format=duration,size,bit_rate",
        "-of", "json", path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    s = data["streams"][0]
    fmt = data.get("format", {})

    def parse_rate(rate_str):
        if not rate_str or rate_str == "0/0":
            return 0.0
        num, den = map(float, rate_str.split("/"))
        return num / den if den else 0.0

    fps = parse_rate(s.get("r_frame_rate")) or parse_rate(s.get("avg_frame_rate")) or 60.0
    dur = float(s.get("duration") or fmt.get("duration") or 0.0)
    size_bytes = int(fmt.get("size") or (os.path.getsize(path) if os.path.exists(path) else 0))
    bitrate = int(fmt.get("bit_rate") or 0)
    return int(s["width"]), int(s["height"]), fps, dur, size_bytes, bitrate


def even(x):
    return max(2, int(round(x)) & ~1)


def build_smoothstep_expr(kfs, key_idx, min_val, max_val):
    """Build piecewise C1-smooth cubic smoothstep expression in ffmpeg t (seconds).
    kfs: sorted list of (t_rel, x_px, y_px). key_idx: 1 for x, 2 for y.
    """
    def clamp(v):
        return max(min_val, min(max_val, v))

    if len(kfs) == 1:
        return f"{clamp(kfs[0][key_idx]):.1f}"

    expr = f"{clamp(kfs[-1][key_idx]):.1f}"
    for i in range(len(kfs) - 2, -1, -1):
        t0, v0 = kfs[i][0], clamp(kfs[i][key_idx])
        t1, v1 = kfs[i + 1][0], clamp(kfs[i + 1][key_idx])
        dt = max(1e-3, t1 - t0)
        if abs(v1 - v0) < 0.5:
            seg = f"{v0:.1f}"
        else:
            u = f"clip((t-{t0:.3f})/{dt:.3f},0,1)"
            seg = f"({v0:.1f}+({v1 - v0:.1f})*pow({u},2)*(3-2*{u}))"
        expr = f"if(lt(t,{t1:.3f}),{seg},{expr})"
    return expr


def build_piecewise_linear_expr(kfs, key_idx, min_val, max_val):
    """Build balanced-tree piecewise-linear ffmpeg expression in pre-slowmo t (seconds).
    Ideal for dense Gaussian-smoothed auto-track trajectories (zero smoothstep knot pulsation).
    """
    def clamp(v):
        return max(min_val, min(max_val, v))

    pts = [(t, clamp(row[key_idx])) for t, row in ((r[0], r) for r in kfs)]
    if not pts:
        return f"{clamp(0.0):.1f}"
    if len(pts) == 1:
        return f"{pts[0][1]:.1f}"

    # Check if trajectory is effectively constant
    vals = [v for _, v in pts]
    if max(vals) - min(vals) < 0.5:
        return f"{vals[0]:.1f}"

    segs = []
    for i in range(len(pts) - 1):
        t0, v0 = pts[i]
        t1, v1 = pts[i + 1]
        dt = max(1e-3, t1 - t0)
        if abs(v1 - v0) < 0.4:
            seg_expr = f"{v0:.1f}"
        else:
            slope = (v1 - v0) / dt
            seg_expr = f"({v0:.1f}+({slope:.2f})*clip(t-{t0:.3f},0,{dt:.3f}))"
        segs.append((t0, t1, seg_expr))
    # Final hold segment beyond last knot
    last_val = f"{pts[-1][1]:.1f}"

    def build_tree(lo, hi):
        if lo == hi:
            return segs[lo][2]
        mid = (lo + hi) // 2
        t_split = segs[mid][1]
        left = build_tree(lo, mid)
        right = build_tree(mid + 1, hi)
        return f"if(lt(t,{t_split:.3f}),{left},{right})"

    core = build_tree(0, len(segs) - 1)
    return f"if(lt(t,{pts[-1][0]:.3f}),{core},{last_val})"


def _require_numpy():
    try:
        import numpy as np
        return np
    except ImportError:
        sys.stderr.write(
            "Error: --auto-track requires 'numpy' (and 'Pillow' if using --track-debug).\n"
            "Install them in your active Python environment:\n"
            "  pip install Pillow numpy\n"
            "Or run with uv:\n"
            "  uv run --with pillow --with numpy python3 scripts/render_clip.py ...\n"
        )
        sys.exit(1)


def _extract_analysis_frames(video_path, start, duration, iw, ih, track_fps=10.0, analysis_w=480):
    """Extract lightweight RGB24 analysis stream via ffmpeg pipe (<0.5s)."""
    np = _require_numpy()
    aw = min(analysis_w, iw)
    aw = max(64, int(round(aw)) & ~1)
    ah = max(64, int(round(ih * (aw / float(iw)))) & ~1)

    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", f"{start:.3f}", "-t", f"{duration:.3f}",
        "-i", video_path,
        "-vf", f"setpts=PTS-STARTPTS,fps={track_fps:.3f}:start_time=0,scale={aw}:{ah}:flags=bilinear",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    raw = subprocess.check_output(cmd)
    frame_bytes = aw * ah * 3
    n_frames = len(raw) // frame_bytes
    if n_frames == 0:
        raise RuntimeError("Auto-track extracted 0 frames; check --start/--duration.")
    frames = np.frombuffer(raw[: n_frames * frame_bytes], dtype=np.uint8).reshape(n_frames, ah, aw, 3)
    times = np.arange(n_frames, dtype=np.float64) / float(track_fps)
    return frames, times, aw, ah


def _fft_correlate_valid(img, kernel):
    """2D cross-correlation (valid region) using pure NumPy rfft2."""
    np = _require_numpy()
    ih, iw = img.shape
    kh, kw = kernel.shape
    oh, ow = ih - kh + 1, iw - kw + 1
    fh = 1 << (ih - 1).bit_length()
    fw = 1 << (iw - 1).bit_length()
    # Cross-correlation = convolution with flipped kernel
    f_img = np.fft.rfft2(img, s=(fh, fw))
    f_ker = np.fft.rfft2(kernel[::-1, ::-1], s=(fh, fw))
    conv = np.fft.irfft2(f_img * f_ker, s=(fh, fw))
    return conv[kh - 1 : kh - 1 + oh, kw - 1 : kw - 1 + ow]


def _extract_patch(frame_f, cx, cy, pw, ph):
    """Extract float32 patch (ph, pw, 3) centered at (cx, cy) with edge padding (zero half-pixel bias)."""
    np = _require_numpy()
    ah, aw, _ = frame_f.shape
    x0 = int(round(cx)) - (pw // 2)
    y0 = int(round(cy)) - (ph // 2)
    xs = np.clip(np.arange(x0, x0 + pw), 0, aw - 1)
    ys = np.clip(np.arange(y0, y0 + ph), 0, ah - 1)
    return frame_f[np.ix_(ys, xs)].copy()


def _weighted_zncc_map(roi_f, tmpl_f, weights):
    """Compute 3-channel Gaussian-weighted ZNCC over valid offsets in roi_f."""
    np = _require_numpy()
    eps = 1e-5
    # Accumulate joint 3-channel covariance & variance weighted by Gaussian mask
    num = None
    den_p = None
    den_t = 0.0
    for c in range(3):
        t_c = tmpl_f[:, :, c]
        t_mean = float(np.sum(weights * t_c))
        t0 = t_c - t_mean
        wt = weights * t0
        den_t += float(np.sum(weights * t0 * t0))

        img_c = roi_f[:, :, c]
        c_num = _fft_correlate_valid(img_c, wt)
        p_mean = _fft_correlate_valid(img_c, weights)
        p_sq = _fft_correlate_valid(img_c * img_c, weights)
        p_var = np.maximum(0.0, p_sq - p_mean * p_mean)

        num = c_num if num is None else (num + c_num)
        den_p = p_var if den_p is None else (den_p + p_var)

    denom = np.sqrt(np.maximum(den_p, 0.0) * max(den_t, eps)) + eps
    return num / denom


def _foreground_torso_refine_x(frame_f, bg_rgb, cx, cy, cw_a, ch_a):
    """Subtle silhouette/contrast centerline refinement strictly inside the idol's own torso core."""
    np = _require_numpy()
    ah, aw, _ = frame_f.shape
    # Vertical torso band: upper chest through hips (avoids overhead hands & floor boots)
    y0 = max(0, int(round(cy - 0.30 * ch_a)))
    y1 = min(ah, int(round(cy + 0.28 * ch_a)))
    # Horizontal inner core band strictly centered on the matched subject
    half_w = max(8, int(round(0.28 * cw_a)))
    x0 = max(0, int(round(cx - half_w)))
    x1 = min(aw, int(round(cx + half_w)) + 1)
    if (y1 - y0) < 10 or (x1 - x0) < 8:
        return cx

    strip = frame_f[y0:y1, x0:x1, :]
    # Color distance from frame border background + horizontal edge energy
    diff = np.linalg.norm(strip - bg_rgb[None, None, :], axis=2)
    luma = 0.299 * strip[:, :, 0] + 0.587 * strip[:, :, 1] + 0.114 * strip[:, :, 2]
    gx = np.abs(np.diff(luma, axis=1, prepend=luma[:, :1]))
    salience = diff + 0.45 * gx

    # Column-wise salience profile weighted vertically toward chest/waist center
    ys = np.linspace(-1.0, 1.0, y1 - y0)
    vy = np.exp(-0.5 * (ys / 0.65) ** 2)[:, None]
    col_profile = np.sum(salience * vy, axis=0) / (np.sum(vy) + 1e-6)

    # Subtract local floor so flat background contributes ~0
    floor = float(np.percentile(col_profile, 20))
    fg = np.maximum(0.0, col_profile - floor)
    peak = float(np.max(fg))
    if peak < 12.0:
        return cx

    # Keep only strong connected torso core above 35% of peak around current cx
    xs = np.arange(x0, x1, dtype=np.float64)
    gauss_win = np.exp(-0.5 * ((xs - cx) / max(4.0, 0.22 * cw_a)) ** 2)
    mask = (fg >= 0.35 * peak).astype(np.float64)
    w = fg * mask * gauss_win
    w_sum = float(np.sum(w))
    if w_sum <= 1e-5:
        return cx

    fg_cx = float(np.sum(xs * w) / w_sum)
    # Conservative bounded pull so extended arms never yank the center off the torso
    max_pull = 0.035 * cw_a
    delta = max(-max_pull, min(max_pull, 0.25 * (fg_cx - cx)))
    return cx + delta


def _track_one_way(frames_f, bg_rgbs, start_idx, end_idx, init_x, init_y, cw_a, ch_a,
                   guide_x=None, guide_y=None, has_multi_guide=False, lock_y=False):
    """Track subject from start_idx to end_idx (inclusive) via adaptive Gaussian-weighted ZNCC."""
    np = _require_numpy()
    n, ah, aw, _ = frames_f.shape
    step = 1 if end_idx >= start_idx else -1

    # Torso/upper-body patch size proportional to crop box
    pw = max(16, min(aw // 3, int(round(cw_a * 0.46))))
    ph = max(24, min(ah // 2, int(round(ch_a * 0.54))))
    if pw % 2 == 0:
        pw += 1
    if ph % 2 == 0:
        ph += 1

    # 2D Gaussian spatial window focuses correlation on torso core, ignoring moving backdrop & hands
    yy = np.linspace(-1.0, 1.0, ph)[:, None]
    xx = np.linspace(-1.0, 1.0, pw)[None, :]
    weights = np.exp(-0.5 * ((xx / 0.52) ** 2 + (yy / 0.58) ** 2)).astype(np.float64)
    weights /= float(np.sum(weights))

    # Velocity-gated local search window (in analysis pixels per ~0.1s step)
    rx = max(14, min(aw // 4, int(round(cw_a * 0.34))))
    ry = 0 if lock_y else max(6, min(ah // 6, int(round(ch_a * 0.12))))

    xs = np.zeros(n, dtype=np.float64)
    ys = np.zeros(n, dtype=np.float64)
    confs = np.zeros(n, dtype=np.float64)

    cx, cy = float(init_x), float(init_y)
    xs[start_idx], ys[start_idx], confs[start_idx] = cx, cy, 1.0
    vx, vy = 0.0, 0.0

    tmpl_anchor = _extract_patch(frames_f[start_idx], cx, cy, pw, ph)
    tmpl_adapt = tmpl_anchor.copy()

    cur = start_idx
    while cur != end_idx:
        nxt = cur + step
        pred_x = float(np.clip(cx + 0.60 * vx, pw / 2.0, aw - 1 - pw / 2.0))
        if lock_y:
            pred_y = float(guide_y[nxt]) if guide_y is not None else cy
        else:
            pred_y = float(np.clip(cy + 0.40 * vy, ph / 2.0, ah - 1 - ph / 2.0))

        # Local ROI bounds for valid correlation
        x0 = max(0, int(round(pred_x - rx - pw / 2.0)))
        x1 = min(aw, int(round(pred_x + rx + pw / 2.0)) + 1)
        y0 = max(0, int(round(pred_y - ry - ph / 2.0)))
        y1 = min(ah, int(round(pred_y + ry + ph / 2.0)) + 1)

        if (x1 - x0) < pw or (y1 - y0) < ph:
            xs[nxt], ys[nxt], confs[nxt] = pred_x, pred_y, 0.2
            cx, cy = pred_x, pred_y
            cur = nxt
            continue

        roi = frames_f[nxt, y0:y1, x0:x1, :]
        score_adapt = _weighted_zncc_map(roi, tmpl_adapt, weights)
        score_anchor = _weighted_zncc_map(roi, tmpl_anchor, weights)
        # Blend adaptive template (handles 180-deg spins) with small anchor memory (prevents drift)
        score = 0.85 * score_adapt + 0.15 * score_anchor

        sh, sw = score.shape
        cand_x = x0 + (pw - 1) / 2.0 + np.arange(sw, dtype=np.float64)[None, :]
        cand_y = y0 + (ph - 1) / 2.0 + np.arange(sh, dtype=np.float64)[:, None]

        # Gentle spatial continuity prior around velocity prediction
        dist_pen = 0.08 * (((cand_x - pred_x) / max(1.0, float(rx))) ** 2)
        if not lock_y and ry > 0:
            dist_pen = dist_pen + 0.10 * (((cand_y - pred_y) / max(1.0, float(ry))) ** 2)

        # When 2+ guide keyframes are provided, enforce a soft corridor so crossing co-members never hijack lock
        if has_multi_guide and guide_x is not None:
            corridor_x = max(12.0, 0.28 * cw_a)
            dist_pen = dist_pen + 0.16 * (((cand_x - guide_x[nxt]) / corridor_x) ** 2)
            if not lock_y and guide_y is not None:
                corridor_y = max(8.0, 0.16 * ch_a)
                dist_pen = dist_pen + 0.18 * (((cand_y - guide_y[nxt]) / corridor_y) ** 2)

        total = score - dist_pen
        flat_idx = int(np.argmax(total))
        py_i, px_i = divmod(flat_idx, sw)
        peak_ncc = float(score[py_i, px_i])

        # Sub-pixel parabolic refinement around peak
        dx_sub = 0.0
        if 0 < px_i < sw - 1:
            l_v, m_v, r_v = total[py_i, px_i - 1], total[py_i, px_i], total[py_i, px_i + 1]
            denom = l_v - 2.0 * m_v + r_v
            if abs(denom) > 1e-6:
                dx_sub = float(np.clip(0.5 * (l_v - r_v) / denom, -0.5, 0.5))
        dy_sub = 0.0
        if not lock_y and 0 < py_i < sh - 1:
            u_v, m_v, d_v = total[py_i - 1, px_i], total[py_i, px_i], total[py_i + 1, px_i]
            denom = u_v - 2.0 * m_v + d_v
            if abs(denom) > 1e-6:
                dy_sub = float(np.clip(0.5 * (u_v - d_v) / denom, -0.5, 0.5))

        new_x = float(x0 + (pw - 1) / 2.0 + px_i + dx_sub)
        new_y = float(pred_y) if lock_y else float(y0 + (ph - 1) / 2.0 + py_i + dy_sub)

        # If NCC collapses (extreme strobe/blackout frame), fall back gently toward prediction/guide
        if peak_ncc < 0.25:
            fallback_x = float(guide_x[nxt]) if (has_multi_guide and guide_x is not None) else pred_x
            fallback_y = float(guide_y[nxt]) if (has_multi_guide and guide_y is not None) else pred_y
            new_x = 0.55 * fallback_x + 0.45 * new_x
            if not lock_y:
                new_y = 0.65 * fallback_y + 0.35 * new_y

        # Subtle foreground torso-centerline refinement (keeps lock on torso, not outstretched hands)
        new_x = _foreground_torso_refine_x(frames_f[nxt], bg_rgbs[nxt], new_x, new_y, cw_a, ch_a)

        # Update damped velocity & adaptive template
        vx = 0.50 * vx + 0.50 * (new_x - cx)
        vy = 0.0 if lock_y else (0.50 * vy + 0.50 * (new_y - cy))
        cx, cy = new_x, new_y
        xs[nxt], ys[nxt], confs[nxt] = cx, cy, max(0.05, peak_ncc)

        alpha = 0.24 if peak_ncc >= 0.45 else (0.12 if peak_ncc >= 0.30 else 0.04)
        new_patch = _extract_patch(frames_f[nxt], cx, cy, pw, ph)
        tmpl_adapt = (1.0 - alpha) * tmpl_adapt + alpha * new_patch
        cur = nxt

    return xs, ys, confs


def _gaussian_smooth_zero_phase(arr, sigma_frames):
    """Bidirectional zero-phase Gaussian smoothing with point-reflection padding (zero endpoint lag)."""
    np = _require_numpy()
    n = len(arr)
    if n <= 2 or sigma_frames <= 0.05:
        return arr.copy()
    radius = max(1, int(math.ceil(3.0 * sigma_frames)))
    radius = min(radius, n - 1)
    k = np.arange(-radius, radius + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (k / sigma_frames) ** 2)
    kernel /= float(np.sum(kernel))

    # Anti-symmetric point reflection preserves linear velocity at t=0 and t=end
    left = 2.0 * arr[0] - arr[radius:0:-1]
    right = 2.0 * arr[-1] - arr[-2 : -radius - 2 : -1]
    padded = np.concatenate([left, arr, right])
    return np.convolve(padded, kernel, mode="valid")


def _write_track_debug(debug_path, frames, times, sm_x, sm_y, raw_kfs, aw, ah, cw_a, ch_a):
    """Write a diagnostic 4x4 strip showing tracked crop boxes and anchor guides."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        sys.stderr.write("Warning: Pillow not installed; skipping --track-debug output.\n")
        return

    n = len(frames)
    n_tiles = min(16, n)
    if n_tiles <= 1:
        idxs = [0]
    else:
        idxs = [int(round(i * (n - 1) / (n_tiles - 1))) for i in range(n_tiles)]

    cols = 4
    rows = math.ceil(len(idxs) / cols)
    sheet = Image.new("RGB", (cols * aw, rows * ah), (12, 12, 12))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    # Pre-interpolate user guide anchors onto sampled timestamps for visual comparison
    kf_t = [k[0] for k in raw_kfs]
    kf_x = [k[1] * aw for k in raw_kfs]
    kf_y = [k[2] * ah for k in raw_kfs]

    for tile_i, f_idx in enumerate(idxs):
        im = Image.fromarray(frames[f_idx])
        ox = (tile_i % cols) * aw
        oy = (tile_i // cols) * ah
        sheet.paste(im, (ox, oy))

        cx = float(sm_x[f_idx])
        cy = float(sm_y[f_idx])
        bx0 = max(0.0, min(aw - cw_a, cx - cw_a / 2.0))
        by0 = max(0.0, min(ah - ch_a, cy - ch_a / 2.0))
        bx1 = bx0 + cw_a
        by1 = by0 + ch_a

        # Tracked crop box (bright cyan) + centerlines (35%/50%/65%)
        draw.rectangle([ox + bx0, oy + by0, ox + bx1, oy + by1], outline=(0, 235, 255), width=2)
        mid_x = ox + bx0 + cw_a * 0.5
        draw.line([(mid_x, oy + by0), (mid_x, oy + by1)], fill=(255, 95, 95), width=1)
        for frac in (0.35, 0.65):
            gx_l = ox + bx0 + cw_a * frac
            draw.line([(gx_l, oy + by0), (gx_l, oy + by0 + 10)], fill=(80, 235, 160), width=1)
            draw.line([(gx_l, oy + by1 - 10), (gx_l, oy + by1)], fill=(80, 235, 160), width=1)

        # Tracked center dot (red)
        r = 4
        draw.ellipse([ox + cx - r, oy + cy - r, ox + cx + r, oy + cy + r], fill=(255, 70, 70), outline=(255, 255, 255))

        # User anchor reference (yellow ring)
        t_cur = float(times[f_idx])
        ux = float(kf_x[0]) if len(kf_t) == 1 else float(
            __import__("numpy").interp(t_cur, kf_t, kf_x)
        )
        uy = float(kf_y[0]) if len(kf_t) == 1 else float(
            __import__("numpy").interp(t_cur, kf_t, kf_y)
        )
        draw.ellipse([ox + ux - 5, oy + uy - 5, ox + ux + 5, oy + uy + 5], outline=(255, 235, 60), width=2)

        label = f"t={t_cur:.2f}s cx={cx / aw:.3f} cy={cy / ah:.3f}"
        draw.rectangle([ox + 3, oy + 3, ox + 178, oy + 19], fill=(0, 0, 0))
        draw.text((ox + 6, oy + 5), label, fill=(255, 235, 60), font=font)

    out_dir = os.path.dirname(os.path.abspath(debug_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    sheet.save(debug_path, quality=88)
    print(f"Wrote track debug strip: {debug_path}")


def run_auto_track(video_path, start, duration, iw, ih, cw, ch, raw_kfs,
                   smooth_x_sec=0.30, smooth_y_sec=None, lock_y=False,
                   track_fps=10.0, knot_step_sec=0.15, debug_path=None):
    """Run anchor-seeded bidirectional gimbal tracker and return dense normalized (t, cx, cy) knots."""
    np = _require_numpy()
    frames, times, aw, ah = _extract_analysis_frames(
        video_path, start, duration, iw, ih, track_fps=track_fps, analysis_w=480
    )
    n = len(frames)
    frames_f = frames.astype(np.float32)

    # Estimate per-frame outer-border background color (for foreground torso-core refinement)
    border_top = frames_f[:, : max(4, ah // 12), :, :].reshape(n, -1, 3)
    border_l = frames_f[:, :, : max(4, aw // 16), :].reshape(n, -1, 3)
    border_r = frames_f[:, :, -max(4, aw // 16) :, :].reshape(n, -1, 3)
    bg_rgbs = np.median(np.concatenate([border_top, border_l, border_r], axis=1), axis=1)

    cw_a = cw * (aw / float(iw))
    ch_a = ch * (ah / float(ih))

    # Map user anchor keyframes onto sampled frame indices
    anchors = []
    for t_kf, cx_n, cy_n in raw_kfs:
        idx = int(np.clip(round(t_kf * track_fps), 0, n - 1))
        anchors.append((idx, float(cx_n * aw), float(cy_n * ah)))
    # Deduplicate same frame index (keep latest specified)
    dedup = {}
    for idx, ax, ay in anchors:
        dedup[idx] = (ax, ay)
    anchors = sorted((idx, xy[0], xy[1]) for idx, xy in dedup.items())

    has_multi = len(anchors) >= 2
    kf_idxs = np.array([a[0] for a in anchors], dtype=np.float64)
    kf_ax = np.array([a[1] for a in anchors], dtype=np.float64)
    kf_ay = np.array([a[2] for a in anchors], dtype=np.float64)
    all_idxs = np.arange(n, dtype=np.float64)
    guide_x = np.interp(all_idxs, kf_idxs, kf_ax)
    guide_y = np.interp(all_idxs, kf_idxs, kf_ay)

    raw_x = np.zeros(n, dtype=np.float64)
    raw_y = np.zeros(n, dtype=np.float64)

    if len(anchors) == 1:
        a_idx, ax, ay = anchors[0]
        if a_idx < n - 1:
            fx, fy, _ = _track_one_way(
                frames_f, bg_rgbs, a_idx, n - 1, ax, ay, cw_a, ch_a,
                guide_x=guide_x, guide_y=guide_y, has_multi_guide=False, lock_y=lock_y,
            )
            raw_x[a_idx:] = fx[a_idx:]
            raw_y[a_idx:] = fy[a_idx:]
        else:
            raw_x[a_idx], raw_y[a_idx] = ax, ay
        if a_idx > 0:
            bx, by, _ = _track_one_way(
                frames_f, bg_rgbs, a_idx, 0, ax, ay, cw_a, ch_a,
                guide_x=guide_x, guide_y=guide_y, has_multi_guide=False, lock_y=lock_y,
            )
            raw_x[:a_idx] = bx[:a_idx]
            raw_y[:a_idx] = by[:a_idx]
    else:
        # Track before first anchor (backward) and after last anchor (forward)
        first_i, first_x, first_y = anchors[0]
        if first_i > 0:
            bx, by, _ = _track_one_way(
                frames_f, bg_rgbs, first_i, 0, first_x, first_y, cw_a, ch_a,
                guide_x=guide_x, guide_y=guide_y, has_multi_guide=True, lock_y=lock_y,
            )
            raw_x[: first_i + 1] = bx[: first_i + 1]
            raw_y[: first_i + 1] = by[: first_i + 1]

        last_i, last_x, last_y = anchors[-1]
        if last_i < n - 1:
            fx, fy, _ = _track_one_way(
                frames_f, bg_rgbs, last_i, n - 1, last_x, last_y, cw_a, ch_a,
                guide_x=guide_x, guide_y=guide_y, has_multi_guide=True, lock_y=lock_y,
            )
            raw_x[last_i:] = fx[last_i:]
            raw_y[last_i:] = fy[last_i:]

        # Bidirectional tracking between every consecutive anchor pair -> confidence-blended bridge
        for seg_i in range(len(anchors) - 1):
            i0, x0, y0 = anchors[seg_i]
            i1, x1, y1 = anchors[seg_i + 1]
            fx, fy, fc = _track_one_way(
                frames_f, bg_rgbs, i0, i1, x0, y0, cw_a, ch_a,
                guide_x=guide_x, guide_y=guide_y, has_multi_guide=True, lock_y=lock_y,
            )
            bx, by, bc = _track_one_way(
                frames_f, bg_rgbs, i1, i0, x1, y1, cw_a, ch_a,
                guide_x=guide_x, guide_y=guide_y, has_multi_guide=True, lock_y=lock_y,
            )
            span = max(1, i1 - i0)
            for k in range(i0, i1 + 1):
                u = (k - i0) / float(span)
                # Smooth distance weights modulated by directional match confidence
                wf = (1.0 - u) * (0.5 + 0.5 * fc[k])
                wb = u * (0.5 + 0.5 * bc[k])
                denom = wf + wb + 1e-9
                raw_x[k] = (wf * fx[k] + wb * bx[k]) / denom
                raw_y[k] = (wf * fy[k] + wb * by[k]) / denom

    # Zero-phase Gaussian gimbal smoothing
    sy_sec = smooth_y_sec if smooth_y_sec is not None else max(0.45, smooth_x_sec * 1.5)
    sm_x = _gaussian_smooth_zero_phase(raw_x, smooth_x_sec * track_fps)
    sm_y = guide_y.copy() if lock_y else _gaussian_smooth_zero_phase(raw_y, sy_sec * track_fps)

    # Clamp smoothed centers so crop box stays strictly inside frame bounds
    sm_x = np.clip(sm_x, cw_a / 2.0, aw - cw_a / 2.0)
    sm_y = np.clip(sm_y, ch_a / 2.0, ah - ch_a / 2.0)

    if debug_path:
        _write_track_debug(debug_path, frames, times, sm_x, sm_y, raw_kfs, aw, ah, cw_a, ch_a)

    # Resample smoothed trajectory onto clean knot grid (~0.15s spacing) spanning [0, duration]
    n_knots = max(2, int(round(duration / max(0.08, knot_step_sec))) + 1)
    knot_times = np.linspace(0.0, duration, n_knots)
    knot_cx = np.interp(knot_times, times, sm_x / float(aw))
    knot_cy = np.interp(knot_times, times, sm_y / float(ah))

    print(
        f"Auto-track ({n} frames @ {track_fps:.0f}fps, {len(anchors)} anchor(s), "
        f"smooth={smooth_x_sec:.2f}s/{sy_sec:.2f}s, lock_y={lock_y}): "
        f"cx=[{float(np.min(knot_cx)):.3f}..{float(np.max(knot_cx)):.3f}], "
        f"cy=[{float(np.min(knot_cy)):.3f}..{float(np.max(knot_cy)):.3f}] ({n_knots} knots)"
    )
    return [(float(t), float(cx), float(cy)) for t, cx, cy in zip(knot_times, knot_cx, knot_cy)]


def parse_keyframes(kf_str):
    """Parse 't_rel:cx_norm:cy_norm,...' into sorted list of (t, cx, cy)."""
    out = []
    for part in kf_str.split(","):
        part = part.strip()
        if not part:
            continue
        fields = part.split(":")
        if len(fields) != 3:
            raise ValueError(f"Invalid keyframe '{part}': expected 't_rel:cx:cy'")
        t, cx, cy = map(float, fields)
        out.append((t, cx, cy))
    if not out:
        raise ValueError("At least one keyframe is required.")
    out.sort(key=lambda item: item[0])
    return out


def export_gif(mp4_path, gif_path, gif_fps, gif_width, optimize=True, quiet=False):
    vf = (
        f"fps={gif_fps},scale={gif_width}:-2:flags=lanczos,"
        "split[s0][s1];"
        "[s0]palettegen=max_colors=256:stats_mode=diff[p];"
        "[s1][p]paletteuse=dither=sierra2_4a"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", mp4_path, "-vf", vf, gif_path,
    ]
    subprocess.run(cmd, check=True)
    if optimize and shutil.which("gifsicle"):
        tmp_opt = gif_path + ".opt.gif"
        subprocess.run(
            ["gifsicle", "-O3", "--lossy=35", gif_path, "-o", tmp_opt],
            check=True,
        )
        os.replace(tmp_opt, gif_path)
    if not quiet:
        mb = os.path.getsize(gif_path) / (1024 * 1024)
        print(f"Wrote GIF: {gif_path} ({mb:.2f} MB)")


def export_webp(mp4_path, webp_path, gif_fps, gif_width, webp_quality=78):
    """Export animated WebP via gif2webp (with ffmpeg libwebp fallback)."""
    if shutil.which("gif2webp"):
        with tempfile.TemporaryDirectory(prefix="gif2webp_") as tmp:
            tmp_gif = os.path.join(tmp, "src.gif")
            export_gif(mp4_path, tmp_gif, gif_fps, gif_width, optimize=False, quiet=True)
            res = subprocess.run(
                ["gif2webp", "-q", str(webp_quality), "-m", "4", tmp_gif, "-o", webp_path],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            if res.returncode != 0:
                if res.stderr:
                    sys.stderr.write(res.stderr)
                raise subprocess.CalledProcessError(res.returncode, res.args)
    else:
        # Fallback if ffmpeg was compiled with libwebp on another platform
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", mp4_path,
            "-vf", f"fps={gif_fps},scale={gif_width}:-2:flags=lanczos",
            "-c:v", "libwebp", "-lossless", "0", "-q:v", str(webp_quality),
            "-loop", "0", "-an", webp_path,
        ]
        subprocess.run(cmd, check=True)
    mb = os.path.getsize(webp_path) / (1024 * 1024)
    print(f"Wrote WebP: {webp_path} ({mb:.2f} MB)")


def inspect_frame0_luma(video_path):
    """Compute Frame-0 (t=0.00s) mean and p95 luma via zero-dep 1-frame gray ffmpeg pipe."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", video_path,
        "-frames:v", "1",
        "-vf", "scale='min(640,iw)':-2:flags=bilinear",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    raw = subprocess.check_output(cmd)
    n = len(raw)
    if n == 0:
        return 0.0, 0.0
    counts = [raw.count(v) for v in range(256)]
    mean_luma = sum(v * c for v, c in enumerate(counts)) / float(n)
    p95_target = int(math.ceil(0.95 * n))
    acc = 0
    p95_luma = 0.0
    for v, c in enumerate(counts):
        acc += c
        if acc >= p95_target:
            p95_luma = float(v)
            break
    return mean_luma, p95_luma


def extract_frame0_poster(video_path, poster_path):
    """Extract exact Frame 0 (t=0.00s) as a high-quality JPEG poster for Visual QA."""
    out_dir = os.path.dirname(os.path.abspath(poster_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", video_path,
        "-frames:v", "1",
        "-q:v", "2",
        poster_path,
    ]
    subprocess.run(cmd, check=True)


def evaluate_rendered_optical_qa(video_path, duration):
    """Compute median optical sharpness (FSNR, FFT_D, MSR) on 15%/50%/85% frames of rendered clip."""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    try:
        import probe_fancams
    except Exception as exc:
        sys.stderr.write(f"Warning: Optical QA skipped (probe_fancams/scipy unavailable: {exc}).\n")
        return None

    dur = max(0.0, float(duration))
    fracs = (0.15, 0.50, 0.85)
    ts_list = [max(0.0, min(max(0.0, dur - 0.05), dur * f)) for f in fracs]

    tmp = tempfile.mkdtemp(prefix="render_optqa_")
    try:
        frame_metrics = []
        for idx, ts in enumerate(ts_list):
            out_jpg = os.path.join(tmp, f"opt_{idx}.jpg")
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.3f}", "-i", video_path,
                "-frames:v", "1", "-q:v", "2", out_jpg,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode == 0 and os.path.exists(out_jpg) and os.path.getsize(out_jpg) > 0:
                frame_metrics.append(probe_fancams.analyze_frame_optical(out_jpg))
        if not frame_metrics:
            return None
        agg = probe_fancams.aggregate_frame_metrics(frame_metrics)
        return agg["fsnr"], agg["fft_d"], agg["msr"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(
        description="Render a smoothly tracked, polished, looping vertical/portrait MP4 clip from a 4K fancam slice."
    )
    ap.add_argument("input", help="Path to 4K video or section-downloaded slice")
    ap.add_argument("output", help="Path to output .mp4 file")
    ap.add_argument("--start", type=float, required=True, help="Start offset inside input file (seconds)")
    ap.add_argument("--duration", type=float, required=True, help="Source segment duration to clip (seconds)")
    ap.add_argument(
        "--aspect",
        default="9:16",
        help="Target aspect ratio: 9:16, 1:2, 2:3, 3:4, 4:5, 1:1, or custom W:H (default: 9:16)",
    )
    ap.add_argument(
        "--crop-h",
        type=float,
        default=0.88,
        help="Crop height as fraction of source height, 0.25-1.0 (default: 0.88)",
    )
    ap.add_argument(
        "--keyframes",
        default="0:0.5:0.5",
        help="Comma-separated normalized center keyframes 't_rel:cx:cy,...' (also acts as anchor seeds for --auto-track)",
    )
    ap.add_argument(
        "--auto-track",
        action="store_true",
        help="Automatically track the subject smoothly using --keyframes as anchor seed(s) (requires numpy)",
    )
    ap.add_argument(
        "--track-smooth",
        type=float,
        default=0.30,
        help="Zero-phase Gaussian smoothing sigma in seconds for --auto-track X pan (default: 0.30; Y uses 1.5x)",
    )
    ap.add_argument(
        "--track-lock-y",
        action="store_true",
        help="Lock vertical Y to guide keyframes during --auto-track (auto-track horizontal X only)",
    )
    ap.add_argument(
        "--track-debug",
        default=None,
        help="Optional path (.jpg) to write a 16-frame diagnostic strip showing tracked crop boxes",
    )
    ap.add_argument(
        "--quality",
        choices=["480p", "720p", "1080p"],
        default="720p",
        help="Output quality preset: 720p (default, CRF 18 max 10M), 1080p (CRF 19 max 12M), 480p (Imgur compact)",
    )
    ap.add_argument("--out-height", type=int, default=None, help="Explicit output height in px (overrides --quality)")
    ap.add_argument(
        "--min-crop-h",
        type=int,
        default=None,
        help="Hard minimum native pre-scale crop height in px (exits with code 2 if crop height is smaller)",
    )
    ap.add_argument(
        "--strict-res",
        action="store_true",
        help="Fail with exit code 2 if digital upscale factor exceeds 1.15x (prevents soft upscaled crops)",
    )
    ap.add_argument(
        "--min-fsnr",
        type=float,
        default=0.0,
        help="Optional post-render optical sharpness floor (exits non-zero if rendered clip FSNR < threshold; default: 0.0 = warn only)",
    )
    ap.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="Playback speed: 1.0 (60fps), 0.75/0.70 (45/42fps), or 0.5 (30fps exact 2:1) (default: 1.0)",
    )
    ap.add_argument(
        "--minterpolate",
        action="store_true",
        help="Optical-flow interpolate slow-mo to 60fps (10x slower; only use on clean dark bokeh backdrops)",
    )
    ap.add_argument("--crf", type=int, default=None, help="Override x264 CRF (default from --quality)")
    ap.add_argument("--maxrate", default=None, help="Override x264 -maxrate (e.g. '10M', default from --quality)")
    ap.add_argument("--bufsize", default=None, help="Override x264 -bufsize (e.g. '20M', default from --quality)")
    ap.add_argument("--sharpen", type=float, default=0.25, help="CAS sharpening strength, 0 to disable (default: 0.25)")
    ap.add_argument("--gif", action="store_true", help="Also export palette-optimized GIF alongside MP4")
    ap.add_argument("--webp", action="store_true", help="Also export animated WebP via gif2webp alongside MP4")
    ap.add_argument("--gif-fps", type=int, default=20, help="FPS for optional GIF/WebP export (default: 20)")
    ap.add_argument("--gif-width", type=int, default=360, help="Width in px for optional GIF/WebP export (default: 360)")
    ap.add_argument(
        "--poster-out",
        default=None,
        help="Optional path (.jpg) to export exact Frame 0 (t=0.00s) poster thumbnail for Visual QA",
    )
    ap.add_argument("--dry-run", action="store_true", help="Print computed crop box and ffmpeg command without running")
    args = ap.parse_args()

    require_bin("ffmpeg")
    require_bin("ffprobe")
    if not os.path.exists(args.input):
        sys.exit(f"Error: input file not found: {args.input}")
    if args.duration <= 0:
        sys.exit("Error: --duration must be > 0.")
    if args.speed <= 0:
        sys.exit("Error: --speed must be > 0.")
    if args.speed < 0.40:
        sys.stderr.write("Warning: --speed < 0.40 drops below the sluggishness floor and may look syrupy.\n")
    if not (0.20 <= args.crop_h <= 1.0):
        sys.exit("Error: --crop-h must be between 0.20 and 1.0.")

    iw, ih, src_fps, _, _, _ = probe_video(args.input)
    ar = parse_aspect(args.aspect)

    # Compute source crop box supporting both 16:9 horizontal 4K and 9:16 vertical 4K
    ch = even(ih * args.crop_h)
    cw = even(ch * ar)
    if cw > iw:
        cw = even(iw)
        ch = even(cw / ar)
    if ch > ih:
        ch = even(ih)
        cw = even(ch * ar)

    # Resolve quality preset + explicit overrides
    q = QUALITY_PRESETS[args.quality]
    if args.out_height is not None:
        oh = even(args.out_height)
    else:
        oh = even(q["square_cap"] if ar >= 0.90 else q["height"])
    ow = even(oh * ar)
    crf = args.crf if args.crf is not None else q["crf"]
    maxrate = args.maxrate if args.maxrate is not None else q["maxrate"]
    bufsize = args.bufsize if args.bufsize is not None else q["bufsize"]

    # Native pre-scale crop resolution check (detect soft digital upscaling early)
    upscale_factor = max(ow / float(cw), oh / float(ch))
    print(
        f"Native crop: {cw}x{ch} -> Out: {ow}x{oh} "
        f"(upscale={upscale_factor:.2f}x, scale={1.0 / upscale_factor:.2f}x)"
    )
    if upscale_factor > 1.10:
        sys.stderr.write(
            f"WARNING: Digital upscale ({upscale_factor:.2f}x) — source crop {cw}x{ch} is smaller "
            f"than output {ow}x{oh}; pick a closer 4K source or lower --out-height to avoid soft/low-res output.\n"
        )
    if args.min_crop_h is not None and ch < args.min_crop_h:
        sys.stderr.write(
            f"ERROR: Native crop height {ch}px is below --min-crop-h {args.min_crop_h}px "
            f"(crop={cw}x{ch}, out={ow}x{oh}, upscale={upscale_factor:.2f}x). "
            f"Pick a closer 4K source or widen --crop-h.\n"
        )
        sys.exit(2)
    if args.strict_res and upscale_factor > 1.15:
        sys.stderr.write(
            f"ERROR: --strict-res rejected digital upscale ({upscale_factor:.2f}x > 1.15x) — "
            f"source crop {cw}x{ch} is smaller than output {ow}x{oh}. "
            f"Pick a closer 4K source or lower --out-height.\n"
        )
        sys.exit(2)

    # Convert normalized center keyframes (cx, cy) -> top-left crop (x, y) in source pixels
    raw_kfs = parse_keyframes(args.keyframes)
    if args.auto_track:
        tracked_kfs = run_auto_track(
            args.input,
            args.start,
            args.duration,
            iw,
            ih,
            cw,
            ch,
            raw_kfs,
            smooth_x_sec=max(0.0, args.track_smooth),
            lock_y=args.track_lock_y,
            debug_path=args.track_debug,
        )
        px_kfs = [(t, cx * iw - cw / 2.0, cy * ih - ch / 2.0) for t, cx, cy in tracked_kfs]
        x_expr = build_piecewise_linear_expr(px_kfs, 1, 0, iw - cw)
        y_expr = build_piecewise_linear_expr(px_kfs, 2, 0, ih - ch)
    else:
        px_kfs = [(t, cx * iw - cw / 2.0, cy * ih - ch / 2.0) for t, cx, cy in raw_kfs]
        x_expr = build_smoothstep_expr(px_kfs, 1, 0, iw - cw)
        y_expr = build_smoothstep_expr(px_kfs, 2, 0, ih - ch)

    # Filtergraph: crop -> Lanczos scale -> subtle CAS sharpen -> slow-mo (after scale!)
    filters = [
        "setpts=PTS-STARTPTS",
        f"crop=w={cw}:h={ch}:x='{x_expr}':y='{y_expr}':exact=1",
        f"scale={ow}:{oh}:flags=lanczos",
    ]
    if args.sharpen > 0:
        filters.append(f"cas=strength={args.sharpen:.2f}")

    is_slowmo = abs(args.speed - 1.0) > 1e-3
    if is_slowmo:
        filters.append(f"setpts=PTS/{args.speed:.4f}")
        if args.minterpolate:
            filters.append("minterpolate=fps=60:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1")

    vf = ",".join(filters)
    out_dir = os.path.dirname(os.path.abspath(args.output))
    if out_dir and not args.dry_run:
        os.makedirs(out_dir, exist_ok=True)

    # Explicit -r prevents ffmpeg from duplicating frames during native slow-mo
    if is_slowmo and not args.minterpolate:
        out_fps = round(src_fps * args.speed, 3)
    elif args.minterpolate:
        out_fps = 60.0
    else:
        out_fps = round(src_fps, 3)

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-ss", f"{args.start:.3f}", "-t", f"{args.duration:.3f}",
        "-i", args.input,
        "-vf", vf,
        "-an",
        "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
        "-maxrate", maxrate, "-bufsize", bufsize,
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
        "-movflags", "+faststart",
        "-r", f"{out_fps:.3f}",
        args.output,
    ]

    print(
        f"Source: {iw}x{ih} @ {src_fps:.2f}fps -> Crop: {cw}x{ch} ({args.aspect}) "
        f"-> Out: {ow}x{oh} @ {out_fps:.2f}fps (speed={args.speed}x, minterp={args.minterpolate})"
    )
    if args.dry_run:
        print("CMD:", " ".join(cmd))
        return

    subprocess.run(cmd, check=True)
    rw, rh, rfps, rdur, rbytes, rbr = probe_video(args.output)
    rmb = rbytes / (1024 * 1024)
    rmbps = (rbr / 1e6) if rbr else (rbytes * 8 / max(rdur, 0.01) / 1e6)
    print(f"Wrote MP4: {args.output} ({rw}x{rh}, {rfps:.2f}fps, {rdur:.2f}s, {rmb:.2f} MB, {rmbps:.2f} Mbps)")
    if rmbps < 1.5:
        print("Warning: bitrate < 1.5 Mbps; consider lower --crf or higher --out-height.")
    if rmb > 20.0:
        print("Warning: file exceeds 20 MB (Imgur/Discord cap); consider --quality 720p or lower --maxrate.")

    # Automatic in-memory Frame-0 (t=0.00s) luma guard (catches black/muddy Discord preview thumbnails)
    mean_luma, p95_luma = inspect_frame0_luma(args.output)
    print(f"Frame-0 luma: mean={mean_luma:.1f}, p95={p95_luma:.1f}")
    if mean_luma < 18.0 and p95_luma < 50.0:
        sys.stderr.write(
            f"WARNING: Frame 0 (t=0.00s) is dark/black (mean_luma={mean_luma:.1f} < 18, "
            f"p95_luma={p95_luma:.1f} < 50) — Discord/HTML5 embeds freeze on Frame 0; "
            f"adjust --start to a bright, sharp, unobstructed poster frame.\n"
        )
    if args.poster_out:
        extract_frame0_poster(args.output, args.poster_out)
        print(f"Wrote Frame-0 poster: {args.poster_out}")

    # Post-render optical sharpness QA (15%, 50%, 85% frames)
    opt_res = evaluate_rendered_optical_qa(args.output, rdur)
    if opt_res is not None:
        fsnr, fft_d, msr = opt_res
        print(f"Optical QA: FSNR={fsnr:.1f} FFT_D={fft_d:.3f} MSR={msr:.2f}")
        if fsnr < 20.0 or fft_d < 0.025:
            sys.stderr.write(
                f"WARNING: Soft/pixelated render (FSNR={fsnr:.1f}, FFT_D={fft_d:.3f}, MSR={msr:.2f}) — "
                f"pick a sharper 4K source (PASS FSNR>=35) or reduce crop magnification.\n"
            )
        if args.min_fsnr > 0.0 and fsnr < args.min_fsnr:
            sys.stderr.write(
                f"ERROR: Rendered clip FSNR={fsnr:.1f} is below --min-fsnr {args.min_fsnr:.1f}.\n"
            )
            sys.exit(3)
    elif args.min_fsnr > 0.0:
        sys.stderr.write("ERROR: --min-fsnr was requested, but optical QA could not run (install numpy, scipy, Pillow).\n")
        sys.exit(3)

    base = os.path.splitext(args.output)[0]
    if args.gif:
        export_gif(args.output, base + ".gif", args.gif_fps, min(args.gif_width, ow))
    if args.webp:
        export_webp(args.output, base + ".webp", args.gif_fps, min(args.gif_width, ow))


if __name__ == "__main__":
    main()
