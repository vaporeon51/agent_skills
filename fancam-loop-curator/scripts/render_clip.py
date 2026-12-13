#!/usr/bin/env python3
"""
Production K-pop 4K Fancam Clip Renderer.

Features:
- Auto-adapts to both 16:9 horizontal 4K (3840x2160) and 9:16 vertical 4K (2160x3840)
- Focal-zone aspect ratios: 9:16, 1:2, 2:3, 3:4, 4:5, 1:1 (or custom W:H / float)
- C1-smooth cubic smoothstep keyframe pan/tilt via native ffmpeg crop expression
- Native frame-preserving slow-mo (setpts + explicit -r) with optional minterpolate
- Crisp Lanczos downscale + CAS sharpening + silent faststart H.264 MP4 output
- Optional palette-optimized GIF (gifsicle) and animated WebP (gif2webp on macOS)
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile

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
    """Export animated WebP via gif2webp (works on macOS Homebrew ffmpeg without libwebp)."""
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
        help="Comma-separated normalized center keyframes 't_rel:cx:cy,...' (default: '0:0.5:0.5')",
    )
    ap.add_argument(
        "--quality",
        choices=["480p", "720p", "1080p"],
        default="720p",
        help="Output quality preset: 720p (default, CRF 18 max 10M), 1080p (CRF 19 max 12M), 480p (Imgur compact)",
    )
    ap.add_argument("--out-height", type=int, default=None, help="Explicit output height in px (overrides --quality)")
    ap.add_argument("--speed", type=float, default=1.0, help="Playback speed: 1.0, 0.75, 0.6, 0.5 (default: 1.0)")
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

    # Convert normalized center keyframes (cx, cy) -> top-left crop (x, y) in source pixels
    raw_kfs = parse_keyframes(args.keyframes)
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

    base = os.path.splitext(args.output)[0]
    if args.gif:
        export_gif(args.output, base + ".gif", args.gif_fps, min(args.gif_width, ow))
    if args.webp:
        export_webp(args.output, base + ".webp", args.gif_fps, min(args.gif_width, ow))


if __name__ == "__main__":
    main()
