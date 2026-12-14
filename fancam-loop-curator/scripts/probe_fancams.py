#!/usr/bin/env python3
"""
Fast 4K Fancam Visual-Probe & Optical-Quality Gate.

Probes remote YouTube URLs/IDs via single-call `yt-dlp --download-sections`
(direct native-4K JPEG extraction with zero full-video downloads) OR scores
local video files directly (`--local`), then computes empirically validated
LED-wall-filtered subject-tile optical metrics and renders a high-resolution
triage contact sheet with 1:1 native-pixel 360x360 subject zoom insets.

Dependencies: Python stdlib + numpy, scipy, Pillow, ffmpeg/ffprobe, yt-dlp.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True

try:
    import numpy as np
except ImportError:
    sys.stderr.write("Error: numpy is required. Install with: pip install numpy scipy Pillow\n")
    sys.exit(1)

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.stderr.write("Error: Pillow (PIL) is required. Install with: pip install numpy scipy Pillow\n")
    sys.exit(1)

try:
    from scipy.ndimage import gaussian_filter, minimum_filter, sobel
except ImportError:
    sys.stderr.write("Error: scipy is required. Install with: pip install numpy scipy Pillow\n")
    sys.exit(1)


VERDICT_ORDER = {"PASS": 0, "WARN": 1, "REJECT": 2}

BADGE_COLORS = {
    "PASS": ((28, 152, 74), (255, 255, 255)),
    "WARN": ((214, 142, 18), (18, 18, 18)),
    "REJECT": ((198, 46, 46), (255, 255, 255)),
}


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


def load_font(size):
    for p in [
        "/System/Library/Fonts/Menlo.ttc",
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/SFNSMono.ttf",
        "/Library/Fonts/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def sanitize_id(raw):
    cleaned = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(raw)).strip("_")
    return cleaned[:48] or "video"


def extract_video_id_from_url(url_or_id):
    s = url_or_id.strip()
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s, f"https://www.youtube.com/watch?v={s}"
    m = re.search(r"(?:v=|/shorts/|/live/|youtu\.be/)([A-Za-z0-9_-]{11})", s)
    if m:
        return m.group(1), s
    return sanitize_id(os.path.basename(s)), s


def analyze_frame_optical(img_path):
    """
    Compute LED-wall-filtered 256x256 subject-tile optical sharpness, haze, and
    backlight metrics on a single native-resolution frame.

    Returns a dict with:
      fsnr, fft_d, msr, enr, t1_p95, led_spk,
      p5_roi, dr_roi, dcp10, dcp25,
      fg50, bg75, bl_r, dk_f, skn_y, skn_f, skn_bg,
      width, height, zoom_cx, zoom_cy
    """
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        arr = np.asarray(rgb, dtype=np.float32)

    H, W, _ = arr.shape
    Y = 0.2126 * arr[:, :, 0] + 0.7152 * arr[:, :, 1] + 0.0722 * arr[:, :, 2]

    # Center subject ROI: middle 50% X, 15%..80% Y
    y0, y1 = int(0.15 * H), int(0.80 * H)
    x0, x1 = int(0.25 * W), int(0.75 * W)
    roi_rgb = arr[y0:y1, x0:x1]
    roi_Y = Y[y0:y1, x0:x1]

    # YCbCr skin detector inside center ROI
    R, G, B = roi_rgb[:, :, 0], roi_rgb[:, :, 1], roi_rgb[:, :, 2]
    Cb = 128.0 - 0.168736 * R - 0.331264 * G + 0.5 * B
    Cr = 128.0 + 0.5 * R - 0.418688 * G - 0.081312 * B
    skin = (roi_Y > 30) & (Cb >= 77) & (Cb <= 127) & (Cr >= 133) & (Cr <= 173)
    skin_frac = float(skin.mean())
    if skin_frac > 0.005:
        skin_luma_p50 = float(np.percentile(roi_Y[skin], 50))
    else:
        skin_luma_p50 = float(np.percentile(roi_Y, 50))

    # Score 256x256 subject tiles (stride 192; gracefully adapt only if ROI < 256px)
    rH, rW = roi_Y.shape
    if min(rH, rW) >= 256:
        tile_sz = 256
        stride = 192
    else:
        tile_sz = max(64, (min(rH, rW) // 32) * 32)
        stride = max(32, int(round(tile_sz * 0.75)))

    win = np.outer(np.hanning(tile_sz), np.hanning(tile_sz))
    fy = np.fft.fftshift(np.fft.fftfreq(tile_sz))
    fx = np.fft.fftshift(np.fft.fftfreq(tile_sz))
    FX, FY = np.meshgrid(fx, fy)
    Rf = np.hypot(FX, FY)
    m_coarse = (Rf >= 0.02) & (Rf < 0.08)
    m_detail = (Rf >= 0.08) & (Rf < 0.25)
    m_nyq = (Rf >= 0.30) & (Rf <= 0.50)

    tiles = []
    for ty in range(0, max(1, rH - tile_sz + 1), stride):
        for tx in range(0, max(1, rW - tile_sz + 1), stride):
            tp = roi_Y[ty : ty + tile_sz, tx : tx + tile_sz]
            if tp.shape != (tile_sz, tile_sz):
                continue
            tp_skin = float(skin[ty : ty + tile_sz, tx : tx + tile_sz].mean())
            tp_std = float(tp.std())
            if tp_std < 8.0:
                continue  # skip flat empty backdrop
            F = np.fft.fftshift(np.abs(np.fft.fft2((tp - tp.mean()) * win)) ** 2)
            ec = float(F[m_coarse].sum()) + 1e-9
            ed = float(F[m_detail].sum()) + 1e-9
            en = float(F[m_nyq].sum()) + 1e-9
            hi_band = F[Rf >= 0.12]
            led_spikiness = float(np.max(hi_band) / (np.mean(hi_band) + 1e-9))

            g1 = gaussian_filter(tp, sigma=1.0)
            g3 = gaussian_filter(tp, sigma=3.0)
            m1 = np.hypot(sobel(g1, axis=1) / 8.0, sobel(g1, axis=0) / 8.0)
            m3 = np.hypot(sobel(g3, axis=1) / 8.0, sobel(g3, axis=0) / 8.0)
            t1_p95 = float(np.percentile(m1, 95))
            t3_p95 = float(np.percentile(m3, 95))
            msr = t1_p95 / (t3_p95 + 0.5)

            res = np.abs(tp - g1)
            n_flat = float(np.median(res[m1 <= np.percentile(m1, 40)])) * 1.4826
            enr = t1_p95 / (n_flat + 0.25)

            tiles.append({
                "skin": tp_skin,
                "std": tp_std,
                "fft_d": ed / ec,
                "fsnr": ed / en,
                "led_spike": led_spikiness,
                "t1_p95": t1_p95,
                "msr": msr,
                "enr": enr,
                "luma_p50": float(np.percentile(tp, 50)),
                "cx": x0 + tx + tile_sz // 2,
                "cy": y0 + ty + tile_sz // 2,
            })

    if tiles:
        non_led = [t for t in tiles if t["led_spike"] < 400.0] or tiles
        skin_tiles = [t for t in non_led if t["skin"] >= 0.03]
        cand = skin_tiles if len(skin_tiles) >= 2 else sorted(non_led, key=lambda x: x["std"], reverse=True)[:5]
        fft_d = float(np.percentile([t["fft_d"] for t in cand], 75))
        fsnr = float(np.percentile([t["fsnr"] for t in cand], 75))
        msr = float(np.percentile([t["msr"] for t in cand], 75))
        enr = float(np.percentile([t["enr"] for t in cand], 75))
        t1_p95 = float(np.percentile([t["t1_p95"] for t in cand], 75))
        max_led_spike = float(max(t["led_spike"] for t in tiles))
        # Pick best subject zoom center: favor high-skin + upper-half subject detail
        best_tile = max(
            cand,
            key=lambda t: (
                (1.0 + 4.0 * min(t["skin"], 0.40))
                * (1.15 if t["cy"] < int(0.55 * H) else 1.0)
                * math.sqrt(max(t["fsnr"], 1.0) * max(t["t1_p95"], 1.0))
            ),
        )
        zoom_cx, zoom_cy = int(best_tile["cx"]), int(best_tile["cy"])
    else:
        fft_d = fsnr = msr = enr = t1_p95 = max_led_spike = 0.0
        zoom_cx, zoom_cy = W // 2, int(H * 0.38)

    # Haze & Black Floor
    p5_roi = float(np.percentile(roi_Y, 5))
    p95_roi = float(np.percentile(roi_Y, 95))
    dr_roi = p95_roi - p5_roi

    # Dark Channel Prior (p10 of min(R,G,B) in 7x7 blocks on 4x downsampled ROI)
    ds_step = 4 if min(rH, rW) >= 256 else 2
    roi_ds = roi_rgb[::ds_step, ::ds_step]
    dcp = minimum_filter(np.min(roi_ds, axis=2), size=7)
    dcp_p10 = float(np.percentile(dcp, 10))
    dcp_p25 = float(np.percentile(dcp, 25))

    # Backlit / crushed silhouette detector
    border = np.zeros((H, W), dtype=bool)
    border[:, : max(1, int(0.20 * W))] = True
    border[:, min(W - 1, int(0.80 * W)) :] = True
    border[: max(1, int(0.15 * H)), :] = True
    bg_p75 = float(np.percentile(Y[border], 75))
    bg_p90 = float(np.percentile(Y[border], 90))
    fg_p50 = float(np.percentile(roi_Y, 50))
    fg_dark_frac = float((roi_Y < 45).mean())
    bl_ratio = fg_p50 / (bg_p75 + 1.0)
    skin_to_bg = skin_luma_p50 / (bg_p90 + 1.0)

    return {
        "fft_d": round(fft_d, 4),
        "fsnr": round(fsnr, 1),
        "msr": round(msr, 2),
        "enr": round(enr, 1),
        "t1_p95": round(t1_p95, 1),
        "led_spk": round(max_led_spike, 0),
        "p5_roi": round(p5_roi, 1),
        "dr_roi": round(dr_roi, 1),
        "dcp10": round(dcp_p10, 1),
        "dcp25": round(dcp_p25, 1),
        "fg50": round(fg_p50, 1),
        "bg75": round(bg_p75, 1),
        "bl_r": round(bl_ratio, 2),
        "dk_f": round(fg_dark_frac, 2),
        "skn_y": round(skin_luma_p50, 1),
        "skn_f": round(skin_frac, 3),
        "skn_bg": round(skin_to_bg, 2),
        "width": W,
        "height": H,
        "zoom_cx": zoom_cx,
        "zoom_cy": zoom_cy,
    }


def aggregate_frame_metrics(frame_metrics):
    """Aggregate per-frame metrics using median across frames (ignoring pitch-black stage blackouts if lit frames exist)."""
    if not frame_metrics:
        return {
            "fft_d": 0.0, "fsnr": 0.0, "msr": 0.0, "enr": 0.0, "t1_p95": 0.0,
            "led_spk": 0.0, "p5_roi": 0.0, "dr_roi": 0.0, "dcp10": 0.0, "dcp25": 0.0,
            "fg50": 0.0, "bg75": 0.0, "bl_r": 0.0, "dk_f": 1.0, "skn_y": 0.0,
            "skn_f": 0.0, "skn_bg": 0.0,
        }
    lit_frames = [m for m in frame_metrics if not (m.get("fg50", 0.0) < 6.0 and m.get("bg75", 0.0) < 10.0 and m.get("fsnr", 0.0) < 1.0)]
    pool = lit_frames if lit_frames else frame_metrics
    keys = [
        "fft_d", "fsnr", "msr", "enr", "t1_p95", "led_spk",
        "p5_roi", "dr_roi", "dcp10", "dcp25",
        "fg50", "bg75", "bl_r", "dk_f", "skn_y", "skn_f", "skn_bg",
    ]
    agg = {k: round(float(np.median([m[k] for m in pool])), 4) for k in keys}
    agg["fsnr"] = round(agg["fsnr"], 1)
    agg["msr"] = round(agg["msr"], 2)
    agg["p5_roi"] = round(agg["p5_roi"], 1)
    agg["dcp10"] = round(agg["dcp10"], 1)
    agg["dr_roi"] = round(agg["dr_roi"], 1)
    agg["fg50"] = round(agg["fg50"], 1)
    agg["bg75"] = round(agg["bg75"], 1)
    agg["dk_f"] = round(agg["dk_f"], 2)
    agg["skn_y"] = round(agg["skn_y"], 1)
    return agg


def classify_optical_metrics(agg, width=0, height=0, fps=0.0, min_height=2160, min_fps=50.0, check_stream=True):
    """
    Classify candidate into PASS / WARN / REJECT using empirically validated thresholds:
      - REJECT: resolution < min_height OR fps < min_fps OR backlit/crushed OR soft/noisy
      - WARN (HERO-3Q downscaled >=1.6x ONLY): soft at 1:1 OR hazy/washed-out
      - PASS (ALL shots incl. BUST-CU / MACRO-POV / FOCAL-PUSH): passes all above
    """
    reject_reasons = []
    warn_reasons = []

    if check_stream:
        short_edge = min(width, height) if (width > 0 and height > 0) else max(width, height)
        long_edge = max(width, height)
        # Allow DCI / cinema-cropped 4K DSLR cams (e.g. 3840x2026) when long_edge >= 3840 & short_edge >= 1900
        is_dci_4k = (min_height >= 2160 and long_edge >= 3840 and short_edge >= 1900)
        if min_height > 0 and short_edge > 0 and short_edge < min_height and not is_dci_4k:
            reject_reasons.append(f"RES<{min_height}p")
        if min_fps > 0 and fps > 0 and fps < min_fps:
            reject_reasons.append(f"FPS<{int(min_fps)}")

    dk_f = agg.get("dk_f", 0.0)
    skn_y = agg.get("skn_y", 0.0)
    fg50 = agg.get("fg50", 0.0)
    bg75 = agg.get("bg75", 0.0)
    fsnr = agg.get("fsnr", 0.0)
    fft_d = agg.get("fft_d", 0.0)
    msr = agg.get("msr", 0.0)
    p5 = agg.get("p5_roi", 0.0)
    dcp10 = agg.get("dcp10", 0.0)
    dr = agg.get("dr_roi", 0.0)

    is_backlit = (dk_f >= 0.65) and (skn_y < 60.0 or (fg50 < 30.0 and bg75 > 1.5 * fg50))
    if is_backlit:
        reject_reasons.append("BACKLIT")

    is_soft_reject = (fsnr < 20.0) or (fft_d < 0.025) or (msr < 1.16 and fsnr < 25.0)
    if is_soft_reject:
        if fsnr < 20.0:
            reject_reasons.append("SOFT-FSNR")
        elif fft_d < 0.025:
            reject_reasons.append("SOFT-FFT")
        else:
            reject_reasons.append("SOFT-MSR")

    if reject_reasons:
        return "REJECT", reject_reasons

    is_warn_soft = (fsnr < 35.0) or (fft_d < 0.040)
    if is_warn_soft:
        warn_reasons.append("1:1-SOFT")

    is_hazy = (p5 >= 38.0) and (dcp10 >= 18.0 or dr < 155.0)
    if is_hazy:
        warn_reasons.append("HAZY")

    if warn_reasons:
        return "WARN", warn_reasons

    return "PASS", ["ALL-SHOTS"]


def crop_native_1to1(img_path, cx, cy, box_size=360):
    """Crop an exact 1:1 native-pixel box (no resizing) centered near (cx, cy)."""
    with Image.open(img_path) as im:
        rgb = im.convert("RGB")
        W, H = rgb.size
        bw = min(box_size, W)
        bh = min(box_size, H)
        x0 = max(0, min(W - bw, int(round(cx - bw / 2.0))))
        y0 = max(0, min(H - bh, int(round(cy - bh / 2.0))))
        crop = rgb.crop((x0, y0, x0 + bw, y0 + bh))
        if bw < box_size or bh < box_size:
            canvas = Image.new("RGB", (box_size, box_size), (16, 18, 22))
            canvas.paste(crop, ((box_size - bw) // 2, (box_size - bh) // 2))
            return canvas, (x0, y0, x0 + bw, y0 + bh)
        return crop, (x0, y0, x0 + bw, y0 + bh)


def probe_local_video_meta(path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,duration,codec_name,bit_rate",
        "-show_entries", "format=duration,bit_rate",
        "-of", "json", path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    streams = data.get("streams", [])
    if not streams:
        raise RuntimeError(f"No video stream in {path}")
    s = streams[0]
    fmt = data.get("format", {})

    def parse_rate(r):
        if not r or r == "0/0":
            return 0.0
        n, d = map(float, r.split("/"))
        return n / d if d else 0.0

    fps = parse_rate(s.get("avg_frame_rate")) or parse_rate(s.get("r_frame_rate")) or 0.0
    dur = float(s.get("duration") or fmt.get("duration") or 0.0)
    br = float(s.get("bit_rate") or fmt.get("bit_rate") or 0.0) / 1000.0
    return {
        "width": int(s.get("width") or 0),
        "height": int(s.get("height") or 0),
        "fps": round(fps, 2),
        "duration": round(dur, 2),
        "tbr": round(br, 1),
        "vcodec": s.get("codec_name") or "",
        "ext": os.path.splitext(path)[1].lstrip(".").lower(),
    }


def probe_one_local(item, frames_dir, explicit_timestamps, min_height, min_fps):
    path = item["path"]
    label = item["label"]
    safe_id = sanitize_id(item["id"])
    t_start = time.time()

    if not os.path.exists(path):
        return {
            "id": item["id"], "label": label, "source": path, "mode": "local",
            "title": os.path.basename(path), "width": 0, "height": 0, "fps": 0.0,
            "duration": 0.0, "tbr": 0.0, "vcodec": "", "ext": "",
            "frames": [], "frame_labels": [], "frame_metrics": [],
            "metrics": aggregate_frame_metrics([]),
            "verdict": "REJECT", "reasons": ["FILE-NOT-FOUND"],
            "elapsed_sec": round(time.time() - t_start, 2),
        }

    meta = probe_local_video_meta(path)
    dur = meta["duration"]

    if explicit_timestamps:
        ts_list = [t for t in explicit_timestamps if dur <= 0 or t < dur - 0.15]
        if not ts_list:
            ts_list = [max(0.1, dur * p) for p in (0.25, 0.50, 0.75)]
        ts_tags = [f"t={t:.0f}s" for t in ts_list]
    else:
        if dur > 1.0:
            ts_list = [dur * 0.25, dur * 0.50, dur * 0.75]
            ts_tags = [f"25% ({ts_list[0]:.0f}s)", f"50% ({ts_list[1]:.0f}s)", f"75% ({ts_list[2]:.0f}s)"]
        else:
            ts_list = [0.0]
            ts_tags = ["0.0s"]

    frame_paths = []
    frame_labels = []
    for idx, (ts, tag) in enumerate(zip(ts_list, ts_tags), start=1):
        out_jpg = os.path.join(frames_dir, f"{safe_id}_{idx:02d}.jpg")
        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-ss", f"{ts:.3f}", "-i", path,
            "-frames:v", "1", "-q:v", "2", out_jpg,
        ]
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if res.returncode == 0 and os.path.exists(out_jpg) and os.path.getsize(out_jpg) > 0:
            frame_paths.append(out_jpg)
            frame_labels.append(tag)

    frame_metrics = [analyze_frame_optical(p) for p in frame_paths]
    agg = aggregate_frame_metrics(frame_metrics)
    if frame_paths:
        verdict, reasons = classify_optical_metrics(
            agg, meta["width"], meta["height"], meta["fps"], min_height, min_fps, check_stream=True
        )
    else:
        verdict, reasons = "REJECT", ["EXTRACT-FAIL"]

    return {
        "id": item["id"],
        "label": label,
        "source": path,
        "mode": "local",
        "title": os.path.basename(path),
        **meta,
        "frames": frame_paths,
        "frame_labels": frame_labels,
        "frame_metrics": frame_metrics,
        "metrics": agg,
        "verdict": verdict,
        "reasons": reasons,
        "elapsed_sec": round(time.time() - t_start, 2),
    }


def _run_ytdlp_probe(url, safe_id, frames_dir, timestamps, min_height, cookies, timeout_sec=75):
    dci_min = 1900 if min_height >= 2160 else min_height
    fmt = (
        f"bestvideo[height>={dci_min}][protocol!*=m3u8][ext=mp4]/"
        f"bestvideo[height>={dci_min}][protocol!*=m3u8]/"
        f"bestvideo[height>={dci_min}][ext=mp4]/"
        f"bestvideo[height>={dci_min}]/bestvideo"
    )
    cmd = [
        "yt-dlp",
        *(["--cookies", cookies] if cookies else ["--no-cookies"]),
        "--no-warnings",
        "--sleep-requests", "1.5",
        "-f", fmt,
        "--print", "before_dl:%(id)s|%(width)s|%(height)s|%(fps)s|%(duration)s|%(tbr)s|%(vcodec)s|%(ext)s|%(title)s",
        "--downloader-args", "ffmpeg_o:-frames:v 1 -c:v mjpeg -q:v 2 -f image2",
    ]
    for ts in timestamps:
        t0 = max(0, int(round(ts)))
        cmd.extend(["--download-sections", f"*{t0}-{t0 + 1}"])
    out_tpl = os.path.join(frames_dir, f"{safe_id}_%(autonumber)s.jpg")
    cmd.extend(["-o", out_tpl, url])

    try:
        res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout_sec)
        rc, stdout, stderr = res.returncode, res.stdout, res.stderr
    except subprocess.TimeoutExpired as exc:
        rc = 124
        stdout = (exc.stdout or "") if isinstance(exc.stdout, str) else ""
        stderr = f"TIMEOUT after {timeout_sec}s"

    meta = {
        "yt_id": "", "width": 0, "height": 0, "fps": 0.0,
        "duration": 0.0, "tbr": 0.0, "vcodec": "", "ext": "", "title": "",
    }
    for line in stdout.splitlines():
        parts = line.strip().split("|", 8)
        if len(parts) == 9:
            def _f(v):
                try:
                    return float(v)
                except Exception:
                    return 0.0

            def _i(v):
                try:
                    return int(float(v))
                except Exception:
                    return 0

            meta = {
                "yt_id": parts[0],
                "width": _i(parts[1]),
                "height": _i(parts[2]),
                "fps": round(_f(parts[3]), 2),
                "duration": round(_f(parts[4]), 2),
                "tbr": round(_f(parts[5]), 1),
                "vcodec": parts[6],
                "ext": parts[7],
                "title": parts[8],
            }
            break

    prefix = f"{safe_id}_"
    frame_paths = sorted(
        os.path.join(frames_dir, fn)
        for fn in os.listdir(frames_dir)
        if fn.startswith(prefix) and fn.endswith(".jpg") and os.path.getsize(os.path.join(frames_dir, fn)) > 0
    )
    return meta, frame_paths, rc, stderr.strip()


def probe_one_youtube(item, idx, frames_dir, timestamps, min_height, min_fps, cookies, stagger):
    if stagger > 0 and idx > 0:
        time.sleep(random.uniform(stagger, stagger * 1.7))

    t_start = time.time()
    vid_id, url = extract_video_id_from_url(item["url"])
    label = item.get("label") or vid_id
    safe_id = sanitize_id(f"{idx:02d}_{vid_id}")

    meta, frame_paths, rc, err = _run_ytdlp_probe(url, safe_id, frames_dir, timestamps, min_height, cookies)
    used_ts = list(timestamps)

    # Graceful fallback for short videos where requested timestamps exceeded duration
    if not frame_paths and meta["duration"] > 2.0:
        dur = meta["duration"]
        retry_ts = sorted({max(1, int(dur * p)) for p in (0.25, 0.50, 0.75) if int(dur * p) < dur - 0.5})
        if retry_ts and retry_ts != [int(round(t)) for t in timestamps]:
            meta2, frame_paths, rc, err = _run_ytdlp_probe(url, safe_id, frames_dir, retry_ts, min_height, cookies)
            if meta2["width"] > 0:
                meta = meta2
            used_ts = retry_ts

    frame_labels = [
        f"t={used_ts[i]:.0f}s" if i < len(used_ts) else f"F{i + 1}"
        for i in range(len(frame_paths))
    ]
    frame_metrics = [analyze_frame_optical(p) for p in frame_paths]
    agg = aggregate_frame_metrics(frame_metrics)

    # Backfill dimensions from extracted JPEG if yt-dlp omitted them
    if frame_metrics and (meta["width"] == 0 or meta["height"] == 0):
        meta["width"] = frame_metrics[0]["width"]
        meta["height"] = frame_metrics[0]["height"]

    if frame_paths:
        verdict, reasons = classify_optical_metrics(
            agg, meta["width"], meta["height"], meta["fps"], min_height, min_fps, check_stream=True
        )
    else:
        reason = "BOT-GATE" if "Sign in to confirm" in err else "PROBE-FAIL"
        verdict, reasons = "REJECT", [reason]

    return {
        "id": meta["yt_id"] or vid_id,
        "label": label,
        "source": url,
        "mode": "youtube",
        "title": meta["title"] or label,
        "width": meta["width"],
        "height": meta["height"],
        "fps": meta["fps"],
        "duration": meta["duration"],
        "tbr": meta["tbr"],
        "vcodec": meta["vcodec"],
        "ext": meta["ext"],
        "frames": frame_paths,
        "frame_labels": frame_labels,
        "frame_metrics": frame_metrics,
        "metrics": agg,
        "verdict": verdict,
        "reasons": reasons,
        "error": err[:240] if (not frame_paths and err) else "",
        "elapsed_sec": round(time.time() - t_start, 2),
    }


def load_url_inputs(positional, urls_file):
    items = []
    for raw in positional:
        raw = raw.strip()
        if not raw:
            continue
        if "|" in raw and not raw.startswith("http"):
            lbl, url = raw.split("|", 1)
            items.append({"label": lbl.strip(), "url": url.strip()})
        else:
            items.append({"label": "", "url": raw})

    if urls_file:
        if not os.path.exists(urls_file):
            sys.exit(f"Error: --urls-file not found: {urls_file}")
        with open(urls_file, "r", encoding="utf-8") as f:
            text = f.read().strip()
        if urls_file.lower().endswith(".json") or text.startswith("[") or text.startswith("{"):
            data = json.loads(text)
            if isinstance(data, dict):
                data = data.get("urls") or data.get("videos") or data.get("items") or []
            for entry in data:
                if isinstance(entry, str):
                    items.append({"label": "", "url": entry.strip()})
                elif isinstance(entry, dict):
                    url = str(entry.get("url") or entry.get("id") or "").strip()
                    lbl = str(entry.get("label") or entry.get("cam_id") or entry.get("name") or entry.get("id") or "").strip()
                    if url:
                        items.append({"label": lbl, "url": url})
        else:
            for line in text.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if "|" in line:
                    lbl, url = line.split("|", 1)
                    items.append({"label": lbl.strip(), "url": url.strip()})
                else:
                    items.append({"label": "", "url": line})
    return items


def render_triage_sheets(results, triage_out, min_height, min_fps):
    """Render sorted dark-theme visual triage sheets with 1:1 360x360 subject zoom insets."""
    sorted_res = sorted(
        results,
        key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), -float(r["metrics"].get("fsnr", 0.0))),
    )

    n_total = len(sorted_res)
    n_pass = sum(1 for r in sorted_res if r["verdict"] == "PASS")
    n_warn = sum(1 for r in sorted_res if r["verdict"] == "WARN")
    n_rej = sum(1 for r in sorted_res if r["verdict"] == "REJECT")

    per_page = 10 if n_total > 12 else max(1, n_total)
    pages = math.ceil(n_total / per_page) if n_total else 1

    # Row geometry (dynamically 2 or 3 full-frame slots so 2-frame YouTube probes have zero empty gap)
    n_slots = max(2, min(3, max((len(r.get("frames", [])) for r in sorted_res), default=2)))
    pad = 12
    slot_w = 540 if n_slots == 2 else 420
    slot_h = 360
    zoom_sz = 360
    hdr_h = 38
    row_h = hdr_h + slot_h + pad
    banner_h = 46
    sheet_w = pad + n_slots * (slot_w + pad) + zoom_sz + pad  # 1476px (2 slots) or 1692px (3 slots)

    font_banner = load_font(15)
    font_badge = load_font(15)
    font_meta = load_font(14)
    font_tag = load_font(13)

    base, ext = os.path.splitext(triage_out)
    ext = ext or ".jpg"
    out_dir = os.path.dirname(os.path.abspath(triage_out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    written = []
    for p in range(pages):
        chunk = sorted_res[p * per_page : (p + 1) * per_page]
        sheet_h = banner_h + pad + len(chunk) * row_h + pad
        sheet = Image.new("RGB", (sheet_w, sheet_h), (15, 17, 22))
        draw = ImageDraw.Draw(sheet)

        # Top summary banner
        draw.rectangle([0, 0, sheet_w, banner_h], fill=(24, 28, 36))
        draw.line([(0, banner_h - 1), (sheet_w, banner_h - 1)], fill=(55, 62, 76), width=1)
        pg_note = f"  [Page {p + 1}/{pages}]" if pages > 1 else ""
        banner_txt = (
            f"4K OPTICAL TRIAGE{pg_note}  |  {n_total} candidates: "
            f"{n_pass} PASS (all shots)  /  {n_warn} WARN (HERO-3Q >=1.6x only)  /  {n_rej} REJECT  |  "
            f"Gate: >={min_height}p @{int(min_fps)}fps, PASS FSNR>=35 & FFT_D>=0.040"
        )
        draw.text((pad, 13), banner_txt, fill=(238, 242, 248), font=font_banner)

        for r_idx, r in enumerate(chunk):
            ry = banner_h + pad + r_idx * row_h
            draw.rectangle([pad, ry, sheet_w - pad, ry + hdr_h + slot_h], fill=(22, 25, 32), outline=(44, 50, 62), width=1)

            # Badge pill
            verdict = r["verdict"]
            bg_col, fg_col = BADGE_COLORS.get(verdict, ((100, 100, 100), (255, 255, 255)))
            reason_str = ",".join(r["reasons"])
            if verdict == "PASS":
                badge_txt = " PASS "
            elif verdict == "WARN":
                badge_txt = f" WARN 3Q-ONLY ({reason_str}) "
            else:
                badge_txt = f" REJECT ({reason_str}) "

            bb = draw.textbbox((0, 0), badge_txt, font=font_badge)
            bw = (bb[2] - bb[0]) + 10
            bx0, by0 = pad + 8, ry + 6
            draw.rectangle([bx0, by0, bx0 + bw, ry + hdr_h - 6], fill=bg_col)
            draw.text((bx0 + 5, by0 + 4), badge_txt, fill=fg_col, font=font_badge)

            # Row metadata string
            m = r["metrics"]
            title_clean = (r.get("title") or "").replace("\n", " ")
            if len(title_clean) > 46:
                title_clean = title_clean[:45] + "..."
            fps_disp = f"{r['fps']:.0f}" if r.get("fps") else "?"
            res_disp = f"{r['width']}x{r['height']}@{fps_disp}" if r.get("width") else "no-stream"
            meta_txt = (
                f"{r['label']}  |  {res_disp}  |  "
                f"FSNR={m['fsnr']:.1f}  FFT_D={m['fft_d']:.3f}  MSR={m['msr']:.2f}  "
                f"P5={m['p5_roi']:.0f}  DCP={m['dcp10']:.0f}  DK={int(round(m['dk_f'] * 100))}%  "
                f"SKN={m['skn_y']:.0f}  |  {title_clean}"
            )
            draw.text((bx0 + bw + 12, ry + 11), meta_txt, fill=(226, 232, 240), font=font_meta)

            # Choose sharpest frame for 1:1 native-pixel subject zoom
            frames = r.get("frames", [])
            fmetrics = r.get("frame_metrics", [])
            flabels = r.get("frame_labels", [])
            sharp_idx = 0
            if fmetrics:
                sharp_idx = max(range(len(fmetrics)), key=lambda i: (fmetrics[i]["fsnr"], fmetrics[i]["fft_d"]))

            # Compute 1:1 crop coords up front so we can also highlight the box on the sharpest probe tile
            zoom_crop = None
            zoom_box_px = None
            if frames and sharp_idx < len(frames):
                fm_best = fmetrics[sharp_idx]
                zoom_crop, zoom_box_px = crop_native_1to1(
                    frames[sharp_idx], fm_best["zoom_cx"], fm_best["zoom_cy"], box_size=zoom_sz
                )

            img_y = ry + hdr_h
            # Render full-frame probes (2 or 3 slots)
            for s_i in range(n_slots):
                sx = pad + s_i * (slot_w + pad)
                draw.rectangle([sx, img_y, sx + slot_w, img_y + slot_h], fill=(12, 14, 18))
                if s_i < len(frames) and os.path.exists(frames[s_i]):
                    with Image.open(frames[s_i]) as fim:
                        fim_rgb = fim.convert("RGB")
                        fw, fh = fim_rgb.size
                        scale = min(slot_w / float(fw), slot_h / float(fh))
                        nw = max(1, int(round(fw * scale)))
                        nh = max(1, int(round(fh * scale)))
                        resized = fim_rgb.resize((nw, nh), Image.Resampling.LANCZOS)
                        ox = sx + (slot_w - nw) // 2
                        oy = img_y + (slot_h - nh) // 2
                        sheet.paste(resized, (ox, oy))
                        # Draw subtle cyan box on sharpest frame showing exact 1:1 crop origin
                        if s_i == sharp_idx and zoom_box_px is not None:
                            zx0, zy0, zx1, zy1 = zoom_box_px
                            draw.rectangle(
                                [ox + zx0 * scale, oy + zy0 * scale, ox + zx1 * scale, oy + zy1 * scale],
                                outline=(0, 225, 255),
                                width=2,
                            )
                    tag = flabels[s_i] if s_i < len(flabels) else f"F{s_i + 1}"
                    if s_i < len(fmetrics):
                        tag = f"{tag} | FSNR {fmetrics[s_i]['fsnr']:.0f}"
                    tb = draw.textbbox((0, 0), tag, font=font_tag)
                    tw_t, th_t = tb[2] - tb[0], tb[3] - tb[1]
                    draw.rectangle([sx + 4, img_y + 4, sx + 12 + tw_t, img_y + 10 + th_t], fill=(0, 0, 0))
                    draw.text((sx + 8, img_y + 6), tag, fill=(255, 235, 70), font=font_tag)
                else:
                    draw.text((sx + 150, img_y + 170), "(no frame)", fill=(95, 102, 118), font=font_meta)

            # Rightmost panel: 1:1 NATIVE-PIXEL 360x360 subject zoom
            zx = pad + n_slots * (slot_w + pad)
            if zoom_crop is not None:
                sheet.paste(zoom_crop, (zx, img_y))
                draw.rectangle([zx, img_y, zx + zoom_sz - 1, img_y + zoom_sz - 1], outline=(0, 225, 255), width=2)
                ztag = f"1:1 NATIVE 360px (F{sharp_idx + 1})"
                zb = draw.textbbox((0, 0), ztag, font=font_tag)
                draw.rectangle([zx + 4, img_y + 4, zx + 12 + (zb[2] - zb[0]), img_y + 10 + (zb[3] - zb[1])], fill=(0, 0, 0))
                draw.text((zx + 8, img_y + 6), ztag, fill=(0, 235, 255), font=font_tag)
            else:
                draw.rectangle([zx, img_y, zx + zoom_sz - 1, img_y + zoom_sz - 1], fill=(12, 14, 18), outline=(70, 75, 88), width=1)
                draw.text((zx + 115, img_y + 170), "(no 1:1 zoom)", fill=(110, 115, 130), font=font_meta)

        out_path = f"{base}_p{p + 1}{ext}" if pages > 1 else triage_out
        sheet.save(out_path, quality=92)
        written.append(out_path)
        print(f"Wrote triage sheet: {out_path} ({sheet.size[0]}x{sheet.size[1]}, {len(chunk)} row(s))")
    return written


def main():
    ap = argparse.ArgumentParser(
        description="Fast 4K fancam visual-probe & optical-quality gate (YouTube section-JPEG or --local MP4s)."
    )
    ap.add_argument("urls", nargs="*", help="YouTube URLs or 11-char video IDs (optionally 'label|url')")
    ap.add_argument("--urls-file", default=None, help="Text file (url or label|url per line) or JSON list of {id, url, label}")
    ap.add_argument("--local", nargs="+", default=None, help="Score local MP4/video files directly with the same optical gate")
    ap.add_argument("--out-dir", default="./probe_out", help="Output directory for probe frames & JSON (default: ./probe_out)")
    ap.add_argument(
        "--timestamps",
        default=None,
        help="Comma-separated probe timestamps in seconds (default: '45,105' for YouTube to stay polite; auto 25%%/50%%/75%% for --local)",
    )
    ap.add_argument("--workers", type=int, default=1, help="Parallel probe workers (default: 1 sequential for anonymous daily safety; use <=2 with cookies)")
    ap.add_argument("--stagger", type=float, default=3.5, help="Base polite jitter seconds between YouTube probes, randomized 1.0x-1.7x (default: 3.5)")
    ap.add_argument("--no-cookies", action="store_true", default=True, help="Pass --no-cookies to yt-dlp (default: True)")
    ap.add_argument("--cookies", default=None, help="Optional path to user-exported Netscape cookies.txt (overrides --no-cookies)")
    ap.add_argument("--min-height", type=int, default=2160, help="Minimum short-edge resolution in px for PASS/WARN (default: 2160)")
    ap.add_argument("--min-fps", type=float, default=50.0, help="Minimum FPS for PASS/WARN (default: 50)")
    ap.add_argument("--triage-out", default=None, help="Output path for triage contact sheet (default: <out-dir>/triage_sheet.jpg)")
    args = ap.parse_args()

    require_bin("ffmpeg")
    require_bin("ffprobe")

    explicit_ts = None
    if args.timestamps is not None:
        explicit_ts = [float(x.strip()) for x in args.timestamps.split(",") if x.strip()]
        if not explicit_ts:
            sys.exit("Error: --timestamps must contain at least one number.")

    yt_items = load_url_inputs(args.urls, args.urls_file)
    local_paths = args.local or []
    if not yt_items and not local_paths:
        ap.error("Provide positional URLs/IDs, --urls-file <file>, or --local <video1.mp4> ...")
    if yt_items:
        require_bin("yt-dlp")

    out_dir = os.path.abspath(args.out_dir)
    frames_dir = os.path.join(out_dir, "frames")
    os.makedirs(frames_dir, exist_ok=True)
    triage_out = args.triage_out or os.path.join(out_dir, "triage_sheet.jpg")

    yt_ts = explicit_ts if explicit_ts is not None else [45.0, 105.0]
    workers = max(1, args.workers)
    results = []

    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = []
        for idx, p in enumerate(local_paths):
            stem = os.path.splitext(os.path.basename(p))[0]
            item = {"id": f"loc_{idx:02d}_{stem}", "label": stem, "path": os.path.abspath(p)}
            futs.append(ex.submit(probe_one_local, item, frames_dir, explicit_ts, args.min_height, args.min_fps))
        for idx, item in enumerate(yt_items):
            futs.append(
                ex.submit(
                    probe_one_youtube, item, idx, frames_dir, yt_ts,
                    args.min_height, args.min_fps, args.cookies, args.stagger,
                )
            )
        for fut in as_completed(futs):
            results.append(fut.result())

    results.sort(key=lambda r: (VERDICT_ORDER.get(r["verdict"], 9), -float(r["metrics"].get("fsnr", 0.0))))

    # Console summary table
    hdr = f"{'VERDICT':<8} {'LABEL':<24} {'RES':<14} {'FSNR':>6} {'FFT_D':>6} {'MSR':>5} {'P5':>4} {'DCP':>4} {'DR':>4} {'DK%':>4} {'SKN':>4}  REASONS"
    print(hdr)
    print("-" * len(hdr))
    for r in results:
        m = r["metrics"]
        res_s = f"{r['width']}x{r['height']}@{r['fps']:.0f}" if r["width"] else "ERR"
        lbl = (r["label"][:23] + "~") if len(r["label"]) > 24 else r["label"]
        print(
            f"{r['verdict']:<8} {lbl:<24} {res_s:<14} "
            f"{m['fsnr']:>6.1f} {m['fft_d']:>6.3f} {m['msr']:>5.2f} "
            f"{m['p5_roi']:>4.0f} {m['dcp10']:>4.0f} {m['dr_roi']:>4.0f} "
            f"{int(round(m['dk_f'] * 100)):>3d}% {m['skn_y']:>4.0f}  {','.join(r['reasons'])}"
        )

    sheets = render_triage_sheets(results, triage_out, args.min_height, args.min_fps)
    json_path = os.path.join(out_dir, "probe_results.json")
    payload = {
        "gate": {"min_height": args.min_height, "min_fps": args.min_fps},
        "elapsed_sec": round(time.time() - t0, 2),
        "triage_sheets": sheets,
        "summary": {
            "total": len(results),
            "pass": sum(1 for r in results if r["verdict"] == "PASS"),
            "warn": sum(1 for r in results if r["verdict"] == "WARN"),
            "reject": sum(1 for r in results if r["verdict"] == "REJECT"),
        },
        "results": results,
    }
    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"Wrote JSON: {json_path} ({len(results)} candidate(s), {time.time() - t0:.1f}s)")


if __name__ == "__main__":
    main()
