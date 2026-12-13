#!/usr/bin/env python3
"""
Fast timestamped contact-sheet, micro-grid, and 16-frame Visual QA strip builder.

Uses ffmpeg for fast frame extraction and Pillow for high-contrast timestamp
burn-in (portable across ffmpeg builds without libfreetype/drawtext).

Modes:
  --mode coarse : Full-fancam scan (0.5 fps, 6x8 tiles, M:SS labels)
  --mode micro  : Dense candidate window (4.0 fps, 6x6 tiles, SSS.ss labels)
  --mode qa     : Exact 16-frame Visual QA strip (4x4 tiles, F01..F16 + timestamps)
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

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
    "micro": {"fps": 4.0, "cols": 6, "rows": 6, "tile_w": 320, "dense": True},
    "qa": {"fps": None, "cols": 4, "rows": 4, "tile_w": 320, "dense": True},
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
        "-show_entries", "stream=r_frame_rate,avg_frame_rate,nb_frames,duration",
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
    return duration, fps, nb_frames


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


def extract_qa_frames(video, tmp, n_frames, tile_w):
    """Extract exactly n_frames evenly spanning frame 0 through the final frame."""
    duration, fps, nb_frames = probe_video_timing(video)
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
        choices=["coarse", "micro", "qa"],
        default="coarse",
        help="Preset layout: coarse (0.5fps 6x8), micro (4fps 6x6), qa (16 evenly spaced frames 4x4)",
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
