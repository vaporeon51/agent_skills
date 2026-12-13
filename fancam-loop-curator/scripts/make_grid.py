#!/usr/bin/env python3
"""
Fast timestamped contact-sheet, micro-grid, and 16-frame Visual QA strip builder.

Uses ffmpeg for fast frame extraction and Pillow for high-contrast timestamp
burn-in (portable across ffmpeg builds without libfreetype/drawtext).

Modes:
  --mode coarse : Full-fancam scan (0.5 fps, 6x8 tiles, M:SS labels; alias: scan)
  --mode micro  : Dense candidate window (4.0 fps, 6x6 tiles, SSS.ss labels)
  --mode qa     : Exact 16-frame Visual QA strip (4x4 tiles, F01..F16 + timestamps)
  --mode qa-hq  : High-res 6-frame QA (0/16/36/56/76/96%, 3x2 @ 480px) + 1:1 360px
                  subject zoom panel + y=10% head-slice guide + optical metrics banner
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

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    sys.stderr.write(
        "Error: Pillow (PIL) is required to draw timestamped contact sheets.\n"
        "Install it in your active Python environment:\n"
        "  pip install Pillow\n"
        "Or run with uv:\n"
        "  uv run --with pillow python3 scripts/make_grid.py ...\n"
    )
    sys.exit(1)

MODE_PRESETS = {
    "coarse": {"fps": 0.5, "cols": 6, "rows": 8, "tile_w": 320, "dense": False},
    "scan": {"fps": 0.5, "cols": 6, "rows": 8, "tile_w": 320, "dense": False},
    "micro": {"fps": 4.0, "cols": 6, "rows": 6, "tile_w": 320, "dense": True},
    "qa": {"fps": None, "cols": 4, "rows": 4, "tile_w": 320, "dense": True},
    "qa-hq": {"fps": None, "cols": 3, "rows": 2, "tile_w": 480, "dense": True},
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


def probe_video_timing(path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,duration",
        "-show_entries", "format=duration",
        "-of", "json", path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    stream = data["streams"][0]
    dur = stream.get("duration") or data.get("format", {}).get("duration")
    duration = float(dur) if dur is not None else 0.0

    def parse_rate(rate_str):
        if not rate_str or rate_str == "0/0":
            return 0.0
        num, den = map(float, rate_str.split("/"))
        return num / den if den else 0.0

    fps = parse_rate(stream.get("avg_frame_rate")) or parse_rate(stream.get("r_frame_rate")) or 30.0
    nb_frames_raw = stream.get("nb_frames")
    nb_frames = int(nb_frames_raw) if (nb_frames_raw and str(nb_frames_raw).isdigit()) else 0
    width = int(stream.get("width") or 0)
    height = int(stream.get("height") or 0)
    return duration, fps, nb_frames, width, height


def fmt_ts(sec, dense=False):
    if dense:
        return f"{sec:06.2f}s"
    m, s = divmod(int(round(sec)), 60)
    return f"{m}:{s:02d} ({int(round(sec))}s)"


def draw_guides(draw, x, y, tw, th, ruler_font):
    """Draw 0.1-increment edge ticks (plus 0.05 half-ticks) and compact 1..9 labels on top & left borders."""
    major_tick = max(6, min(tw, th) // 24)
    minor_tick = max(3, major_tick // 2)

    # Subtle 0.05 half-ticks on all four borders
    for k in range(1, 20, 2):
        frac = k / 20.0
        px = x + int(round(tw * frac))
        py = y + int(round(th * frac))
        col = (180, 210, 230)
        draw.line([(px, y), (px, y + minor_tick)], fill=col, width=1)
        draw.line([(px, y + th - minor_tick), (px, y + th)], fill=col, width=1)
        draw.line([(x, py), (x + minor_tick, py)], fill=col, width=1)
        draw.line([(x + tw - minor_tick, py), (x + tw, py)], fill=col, width=1)

    # 0.1..0.9 major ticks + compact numeric labels (1..9) on top & left borders
    for k in range(1, 10):
        frac = k / 10.0
        px = x + int(round(tw * frac))
        py = y + int(round(th * frac))
        is_mid = (k == 5)
        color = (255, 95, 95) if is_mid else (110, 230, 255)
        tlen = major_tick + (3 if is_mid else 0)
        w = 2 if is_mid else 1

        # Top & bottom X ticks
        draw.line([(px, y), (px, y + tlen)], fill=color, width=w)
        draw.line([(px, y + th - tlen), (px, y + th)], fill=color, width=w)
        # Left & right Y ticks
        draw.line([(x, py), (x + tlen, py)], fill=color, width=w)
        draw.line([(x + tw - tlen, py), (x + tw, py)], fill=color, width=w)

        digit = str(k)
        bbox = draw.textbbox((0, 0), digit, font=ruler_font)
        dw, dh = bbox[2] - bbox[0], bbox[3] - bbox[1]

        # Top border numeric label (centered just below tick)
        tx = max(x + 1, min(x + tw - dw - 2, px - dw // 2))
        ty = y + tlen + 1
        draw.rectangle([tx - 1, ty - 1, tx + dw + 1, ty + dh + 1], fill=(0, 0, 0))
        draw.text((tx, ty - bbox[1]), digit, fill=color, font=ruler_font)

        # Left border numeric label (centered just right of tick)
        lx = x + tlen + 2
        ly = max(y + 1, min(y + th - dh - 2, py - dh // 2))
        draw.rectangle([lx - 1, ly - 1, lx + dw + 1, ly + dh + 1], fill=(0, 0, 0))
        draw.text((lx, ly - bbox[1]), digit, fill=color, font=ruler_font)


def draw_center_guides(draw, x, y, tw, th):
    """Draw non-intrusive 35% / 50% / 65% top & bottom centering ticks for Visual QA."""
    tick = max(7, min(tw, th) // 26)
    for frac, color, extra in [
        (0.35, (80, 235, 160), 0),
        (0.50, (255, 95, 95), 3),
        (0.65, (80, 235, 160), 0),
    ]:
        px = x + int(round(tw * frac))
        tlen = tick + extra
        # 1px dark halo for legibility on both bright and dark stage backdrops
        draw.line([(px - 1, y), (px - 1, y + tlen)], fill=(0, 0, 0), width=1)
        draw.line([(px + 1, y), (px + 1, y + tlen)], fill=(0, 0, 0), width=1)
        draw.line([(px, y), (px, y + tlen)], fill=color, width=1)
        draw.line([(px - 1, y + th - tlen), (px - 1, y + th)], fill=(0, 0, 0), width=1)
        draw.line([(px + 1, y + th - tlen), (px + 1, y + th)], fill=(0, 0, 0), width=1)
        draw.line([(px, y + th - tlen), (px, y + th)], fill=color, width=1)


def draw_head_slice_guide(draw, x, y, tw, th, font):
    """Draw a subtle dashed horizontal guide at y=10% (top head-slice inspection zone)."""
    py = y + int(round(th * 0.10))
    dash = 8
    gap = 6
    cur = x
    while cur < x + tw:
        x_end = min(x + tw, cur + dash)
        draw.line([(cur, py + 1), (x_end, py + 1)], fill=(0, 0, 0), width=1)
        draw.line([(cur, py), (x_end, py)], fill=(255, 115, 95), width=1)
        cur += dash + gap
    tag = "10%"
    tb = draw.textbbox((0, 0), tag, font=font)
    lw, lh = tb[2] - tb[0], tb[3] - tb[1]
    tx = x + tw - lw - 6
    ty = max(y + 2, py - lh - 3)
    draw.rectangle([tx - 2, ty - 1, tx + lw + 2, ty + lh + 2], fill=(0, 0, 0))
    draw.text((tx, ty), tag, fill=(255, 130, 110), font=font)


def _import_optical_helpers():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)
    try:
        import probe_fancams
        return probe_fancams
    except Exception as exc:
        sys.stderr.write(f"Warning: optical metrics unavailable ({exc}); rendering qa-hq without FSNR scores.\n")
        return None


def extract_qa_frames(video, tmp, n_frames, tile_w):
    """Extract exactly n_frames evenly spanning frame 0 through the final frame."""
    duration, fps, nb_frames, _, _ = probe_video_timing(video)
    total_frames = nb_frames if nb_frames > 0 else max(1, int(round(duration * fps)))
    if n_frames <= 1:
        indices = [0]
    elif total_frames <= n_frames:
        indices = list(range(total_frames))
    else:
        indices = [int(round(i * (total_frames - 1) / (n_frames - 1))) for i in range(n_frames)]
        # Deduplicate while preserving order
        seen = set()
        indices = [i for i in indices if not (i in seen or seen.add(i))]

    select_expr = "+".join(f"eq(n\\,{i})" for i in indices)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", video,
        "-vf", f"select='{select_expr}',scale={tile_w}:-2",
        "-fps_mode", "passthrough", "-q:v", "3",
        os.path.join(tmp, "f_%05d.jpg"),
    ]
    subprocess.run(cmd, check=True)
    files = sorted(f for f in os.listdir(tmp) if f.endswith(".jpg"))
    timestamps = [idx / fps if fps > 0 else 0.0 for idx in indices[: len(files)]]
    labels = [f"F{i + 1:02d} {ts:.2f}s" for i, ts in enumerate(timestamps)]
    return files, labels


def render_qa_hq(video, out_prefix, tmp, tile_w, draw_center=True):
    """Render high-res 6-frame (0/16/36/56/76/96%) QA sheet + 1:1 native 360x360 subject zoom + optical banner."""
    duration, fps, nb_frames, vw, vh = probe_video_timing(video)
    total_frames = nb_frames if nb_frames > 0 else max(1, int(round(duration * fps)))
    fracs = [0.00, 0.16, 0.36, 0.56, 0.76, 0.96]
    indices = []
    used_fracs = []
    for f in fracs:
        idx = int(round(f * max(0, total_frames - 1)))
        if idx not in indices:
            indices.append(idx)
            used_fracs.append(f)

    select_expr = "+".join(f"eq(n\\,{i})" for i in indices)
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", video,
        "-vf", f"select='{select_expr}'",
        "-fps_mode", "passthrough", "-q:v", "2",
        os.path.join(tmp, "hq_%05d.jpg"),
    ]
    subprocess.run(cmd, check=True)
    files = sorted(os.path.join(tmp, f) for f in os.listdir(tmp) if f.startswith("hq_") and f.endswith(".jpg"))
    if not files:
        sys.exit("Error: no frames extracted in --mode qa-hq.")

    timestamps = [idx / fps if fps > 0 else 0.0 for idx in indices[: len(files)]]
    labels = [
        f"F{i + 1:02d} ({int(round(used_fracs[i] * 100))}%) {timestamps[i]:.2f}s"
        for i in range(len(files))
    ]

    with Image.open(files[0]) as sample:
        nw, nh = sample.size
    vw = vw or nw
    vh = vh or nh
    tw = max(240, int(tile_w))
    th = max(160, int(round(nh * (tw / float(nw)))))
    scale = tw / float(nw)

    # Compute optical sharpness metrics on native frames
    pf = _import_optical_helpers()
    fmetrics = []
    agg = None
    verdict = "N/A"
    reasons = []
    if pf is not None:
        fmetrics = [pf.analyze_frame_optical(p) for p in files]
        agg = pf.aggregate_frame_metrics(fmetrics)
        verdict, reasons = pf.classify_optical_metrics(agg, vw, vh, fps, check_stream=False)

    # Pick sharpest mid/peak frame (prefer 36%/56%/76% = indices 2..4) for 1:1 native zoom
    mid_candidates = [i for i in range(len(files)) if 2 <= i <= 4] or list(range(len(files)))
    if fmetrics:
        peak_idx = max(mid_candidates, key=lambda i: (fmetrics[i]["fsnr"], fmetrics[i]["fft_d"]))
        peak_cx, peak_cy = fmetrics[peak_idx]["zoom_cx"], fmetrics[peak_idx]["zoom_cy"]
        f0_cx, f0_cy = fmetrics[0]["zoom_cx"], fmetrics[0]["zoom_cy"]
    else:
        peak_idx = mid_candidates[len(mid_candidates) // 2]
        peak_cx, peak_cy = nw // 2, int(nh * 0.35)
        f0_cx, f0_cy = nw // 2, int(nh * 0.35)

    zoom_sz = 360
    if pf is not None:
        peak_zoom, peak_box = pf.crop_native_1to1(files[peak_idx], peak_cx, peak_cy, box_size=zoom_sz)
        f0_zoom, _ = pf.crop_native_1to1(files[0], f0_cx, f0_cy, box_size=zoom_sz)
    else:
        with Image.open(files[peak_idx]) as im:
            rgb = im.convert("RGB")
            bw, bh = min(zoom_sz, nw), min(zoom_sz, nh)
            x0 = max(0, min(nw - bw, peak_cx - bw // 2))
            y0 = max(0, min(nh - bh, peak_cy - bh // 2))
            peak_zoom = rgb.crop((x0, y0, x0 + bw, y0 + bh))
            peak_box = (x0, y0, x0 + bw, y0 + bh)
        f0_zoom = None

    # Sheet layout: top banner + left 3x2 grid + right 1:1 zoom & metrics panel
    cols, rows = 3, 2
    gap = 8
    pad = 12
    banner_h = 52
    side_w = zoom_sz + 24
    grid_w = cols * tw + (cols - 1) * gap
    grid_h = rows * th + (rows - 1) * gap
    body_h = max(grid_h, zoom_sz + 220)
    sheet_w = pad + grid_w + pad + side_w + pad
    sheet_h = banner_h + pad + body_h + pad

    sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 16, 20))
    draw = ImageDraw.Draw(sheet)

    font_banner = load_font(18)
    font_lbl = load_font(max(14, tw // 26))
    font_small = load_font(12)
    font_card = load_font(14)

    # Top banner
    draw.rectangle([0, 0, sheet_w, banner_h], fill=(24, 28, 36))
    draw.line([(0, banner_h - 1), (sheet_w, banner_h - 1)], fill=(60, 68, 84), width=1)
    v_col = {
        "PASS": ((28, 152, 74), (255, 255, 255)),
        "WARN": ((214, 142, 18), (18, 18, 18)),
        "REJECT": ((198, 46, 46), (255, 255, 255)),
    }.get(verdict, ((80, 88, 104), (255, 255, 255)))
    badge_txt = f" {verdict} " if not reasons or verdict == "PASS" else f" {verdict}: {','.join(reasons)} "
    bb = draw.textbbox((0, 0), badge_txt, font=font_banner)
    bw_p = (bb[2] - bb[0]) + 12
    draw.rectangle([pad, 10, pad + bw_p, banner_h - 10], fill=v_col[0])
    draw.text((pad + 6, 15), badge_txt, fill=v_col[1], font=font_banner)

    clip_name = os.path.basename(video)
    if agg is not None:
        banner_info = (
            f"{clip_name}  |  {vw}x{vh} @ {fps:.2f}fps  |  {duration:.2f}s  |  "
            f"FSNR={agg['fsnr']:.1f}  FFT_D={agg['fft_d']:.3f}  MSR={agg['msr']:.2f}  "
            f"P5={agg['p5_roi']:.0f}  DK={int(round(agg['dk_f'] * 100))}%  SKN={agg['skn_y']:.0f}"
        )
    else:
        banner_info = f"{clip_name}  |  {vw}x{vh} @ {fps:.2f}fps  |  {duration:.2f}s"
    draw.text((pad + bw_p + 14, 15), banner_info, fill=(238, 242, 248), font=font_banner)

    # Left 3x2 grid
    gx0 = pad
    gy0 = banner_h + pad
    for idx, (fp, label) in enumerate(zip(files, labels)):
        col = idx % cols
        row = idx // cols
        x = gx0 + col * (tw + gap)
        y = gy0 + row * (th + gap)
        with Image.open(fp) as im:
            resized = im.convert("RGB").resize((tw, th), Image.Resampling.LANCZOS)
            sheet.paste(resized, (x, y))
        if draw_center:
            draw_center_guides(draw, x, y, tw, th)
        draw_head_slice_guide(draw, x, y, tw, th, font_small)
        if idx == peak_idx and peak_box is not None:
            zx0, zy0, zx1, zy1 = peak_box
            draw.rectangle(
                [x + zx0 * scale, y + zy0 * scale, x + zx1 * scale, y + zy1 * scale],
                outline=(0, 230, 255),
                width=2,
            )
        lbl_text = label
        if fmetrics:
            lbl_text = f"{label} | FSNR {fmetrics[idx]['fsnr']:.0f}"
        lb = draw.textbbox((0, 0), lbl_text, font=font_lbl)
        lw, lh = lb[2] - lb[0], lb[3] - lb[1]
        draw.rectangle([x + 4, y + 4, x + lw + 12, y + lh + 10], fill=(0, 0, 0))
        draw.text((x + 8, y + 6), lbl_text, fill=(255, 235, 65), font=font_lbl)

    # Right side panel: 1:1 native-pixel zoom(s) + optical metrics card
    sx = pad + grid_w + pad
    sy = gy0
    draw.rectangle([sx, sy, sx + side_w - 1, sy + body_h - 1], fill=(20, 23, 30), outline=(48, 55, 68), width=1)

    # Panel 1: Sharpest Mid/Peak 1:1 360x360 zoom
    zx = sx + 12
    zy = sy + 12
    draw.text((zx, zy), f"1:1 NATIVE 360px — MID/PEAK (F{peak_idx + 1:02d})", fill=(0, 230, 255), font=font_card)
    zy += 24
    sheet.paste(peak_zoom, (zx, zy))
    draw.rectangle([zx, zy, zx + zoom_sz - 1, zy + zoom_sz - 1], outline=(0, 230, 255), width=2)
    cur_y = zy + zoom_sz + 18

    # Panel 2: Frame-0 1:1 360x360 zoom if vertical space allows
    if f0_zoom is not None and (cur_y + 24 + zoom_sz + 180) <= (sy + body_h):
        draw.text((zx, cur_y), "1:1 NATIVE 360px — FRAME 0 POSTER (F01)", fill=(255, 225, 85), font=font_card)
        cur_y += 24
        sheet.paste(f0_zoom, (zx, cur_y))
        draw.rectangle([zx, cur_y, zx + zoom_sz - 1, cur_y + zoom_sz - 1], outline=(255, 225, 85), width=2)
        cur_y += zoom_sz + 18

    # Metrics & QA checklist card
    draw.line([(zx, cur_y), (zx + zoom_sz, cur_y)], fill=(55, 62, 76), width=1)
    cur_y += 12
    lines = [
        "OPTICAL & FRAMING QA SUMMARY",
        f"Stream : {vw}x{vh} @ {fps:.2f}fps ({duration:.2f}s)",
    ]
    if agg is not None:
        lines.extend([
            f"FSNR   : {agg['fsnr']:.1f}   (PASS>=35, REJ<20)",
            f"FFT_D  : {agg['fft_d']:.3f} (PASS>=0.040, REJ<0.025)",
            f"MSR    : {agg['msr']:.2f}  (REJ<1.16 if FSNR<25)",
            f"Haze   : P5={agg['p5_roi']:.0f}  DCP10={agg['dcp10']:.0f}  DR={agg['dr_roi']:.0f}",
            f"Light  : DK={int(round(agg['dk_f'] * 100))}%  FG50={agg['fg50']:.0f}  BG75={agg['bg75']:.0f}  SKN={agg['skn_y']:.0f}",
        ])
    lines.extend([
        "Guides : Dashed coral = y=10% head-slice zone",
        "         Green/Red ticks = 35%/50%/65% center",
    ])
    for li, line in enumerate(lines):
        col = (255, 235, 85) if li == 0 else (218, 224, 235)
        draw.text((zx, cur_y), line, fill=col, font=font_card if li == 0 else font_small)
        cur_y += 22 if li == 0 else 19

    out_path = f"{out_prefix}.jpg"
    sheet.save(out_path, quality=92)
    print(f"Wrote {out_path} ({sheet.size[0]}x{sheet.size[1]}, {len(files)} frames + 1:1 native 360px zoom)")
    if agg is not None:
        print(
            f"Optical QA ({verdict}): FSNR={agg['fsnr']:.1f} FFT_D={agg['fft_d']:.3f} "
            f"MSR={agg['msr']:.2f} P5={agg['p5_roi']:.0f} DK={agg['dk_f']:.2f} SKN_Y={agg['skn_y']:.0f}"
        )


def extract_fps_frames(video, tmp, fps, start, duration, tile_w, dense):
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", video]
    if duration is not None:
        cmd += ["-t", f"{duration:.3f}"]
    cmd += [
        "-vf", f"fps={fps},scale={tile_w}:-2",
        "-q:v", "3",
        os.path.join(tmp, "f_%05d.jpg"),
    ]
    subprocess.run(cmd, check=True)
    files = sorted(f for f in os.listdir(tmp) if f.endswith(".jpg"))
    labels = [fmt_ts(start + idx / fps, dense=dense) for idx in range(len(files))]
    return files, labels


def main():
    ap = argparse.ArgumentParser(
        description="Build timestamped contact sheets, micro-grids, or 16-frame Visual QA strips."
    )
    ap.add_argument("video", help="Path to source proxy, 4K slice, or rendered MP4 clip")
    ap.add_argument("out_prefix", help="Output path prefix (writes <prefix>.jpg or <prefix>_p1.jpg, ...)")
    ap.add_argument(
        "--mode",
        choices=["coarse", "scan", "micro", "qa", "qa-hq"],
        default="coarse",
        help="Preset layout: coarse/scan (0.5fps 6x8), micro (4fps 6x6), qa (16 frames 4x4), qa-hq (6 crisp frames 3x2 + 1:1 360px zoom + optical banner)",
    )
    ap.add_argument("--fps", type=float, default=None, help="Override extraction FPS (coarse/micro modes)")
    ap.add_argument("--start", type=float, default=0.0, help="Start offset in seconds (coarse/micro modes)")
    ap.add_argument("--duration", type=float, default=None, help="Window duration in seconds (coarse/micro modes)")
    ap.add_argument("--frames", type=int, default=16, help="Total frames for --mode qa (default: 16)")
    ap.add_argument("--cols", type=int, default=None, help="Override grid columns")
    ap.add_argument("--rows", type=int, default=None, help="Override grid rows per page")
    ap.add_argument("--tile-w", type=int, default=None, help="Override tile width in pixels (default: 320)")
    ap.add_argument("--dense", action="store_true", help="Force decimal seconds (SSS.ss) timestamps")
    ap.add_argument(
        "--guides",
        action="store_true",
        help="Draw 0.1-increment edge ticks (plus 0.05 half-ticks) and 1..9 coordinate ruler labels on top/left borders",
    )
    ap.add_argument(
        "--no-center-guides",
        action="store_true",
        help="Disable default 35%%/50%%/65%% horizontal centering ticks in --mode qa",
    )
    args = ap.parse_args()

    require_bin("ffmpeg")
    require_bin("ffprobe")
    if not os.path.exists(args.video):
        sys.exit(f"Error: input video not found: {args.video}")

    preset = MODE_PRESETS[args.mode]
    fps = args.fps if args.fps is not None else preset["fps"]
    cols = args.cols if args.cols is not None else preset["cols"]
    rows = args.rows if args.rows is not None else preset["rows"]
    tile_w = args.tile_w if args.tile_w is not None else preset["tile_w"]
    dense = args.dense or preset["dense"]

    out_dir = os.path.dirname(os.path.abspath(args.out_prefix))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    tmp = tempfile.mkdtemp(prefix="gif_grid_")
    try:
        if args.mode == "qa-hq":
            render_qa_hq(args.video, args.out_prefix, tmp, tile_w, draw_center=(not args.no_center_guides))
            return

        if args.mode == "qa":
            files, labels = extract_qa_frames(args.video, tmp, args.frames, tile_w)
        else:
            files, labels = extract_fps_frames(
                args.video, tmp, fps, args.start, args.duration, tile_w, dense
            )

        if not files:
            sys.exit("Error: no frames extracted (check --start / --duration / input video).")

        with Image.open(os.path.join(tmp, files[0])) as sample:
            tw, th = sample.size

        per_page = cols * rows
        pages = math.ceil(len(files) / per_page)
        font = load_font(max(13, tw // 18))
        ruler_font = load_font(max(9, tw // 32))

        for p in range(pages):
            chunk_files = files[p * per_page : (p + 1) * per_page]
            chunk_labels = labels[p * per_page : (p + 1) * per_page]
            r_cnt = math.ceil(len(chunk_files) / cols)
            sheet = Image.new("RGB", (cols * tw, r_cnt * th), (12, 12, 12))
            draw = ImageDraw.Draw(sheet)

            for idx, (fn, label) in enumerate(zip(chunk_files, chunk_labels)):
                with Image.open(os.path.join(tmp, fn)) as im:
                    x = (idx % cols) * tw
                    y = (idx // cols) * th
                    sheet.paste(im, (x, y))
                if args.guides:
                    draw_guides(draw, x, y, tw, th, ruler_font)
                elif args.mode == "qa" and not args.no_center_guides:
                    draw_center_guides(draw, x, y, tw, th)
                bbox = draw.textbbox((0, 0), label, font=font)
                lw, lh = bbox[2] - bbox[0], bbox[3] - bbox[1]
                # Offset timestamp slightly when full ruler is active so top/left 1..9 labels stay unobstructed
                tx_off = 18 if args.guides else 3
                ty_off = 20 if args.guides else 3
                draw.rectangle([x + tx_off, y + ty_off, x + tx_off + lw + 8, y + ty_off + lh + 6], fill=(0, 0, 0))
                draw.text((x + tx_off + 4, y + ty_off + 2), label, fill=(255, 235, 60), font=font)

            out_path = f"{args.out_prefix}_p{p + 1}.jpg" if pages > 1 else f"{args.out_prefix}.jpg"
            sheet.save(out_path, quality=88)
            print(f"Wrote {out_path} ({sheet.size[0]}x{sheet.size[1]}, {len(chunk_files)} frames)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
