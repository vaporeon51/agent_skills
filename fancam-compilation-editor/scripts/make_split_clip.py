#!/usr/bin/env python3
"""
Canvas-Native Opt-In Multi-Panel Pre-Renderer (Zero Heavy Deps).

Pre-renders a borderless (0px) split-panel accent segment into a normal
uniform WxH @ 60000/1001fps yuv420p bt709 setsar=1 silent H.264 MP4 ready to drop
straight into assemble_compilation.py's cut_list.json.

Supported canvas-native layouts:
  - stack2   (portrait W <= H): borderless horizontal 2-stack (1-stream zoom, 2-stream,
                                hybrid still+video, staggered reveal, or anchored panel-swap drum fill)
  - triptych (widescreen W > H): 3 equal columns (1-stream zoom flanks, 2-stream hflip bookend,
                                 independent --left/--right panels, or 3-beat staggered cascade)
  - side2    (widescreen W > H): 1/3 accent (1 or comma-separated clips/stills) + 2/3 uncut anchor

Examples:
  make_split_clip.py --layout stack2 --top face.mp4 --bottom-zoom 1.6 out_stack.mp4
  make_split_clip.py --layout stack2 --top portrait.jpg --bottom body.mp4 --stagger-beats 0.5 out_hybrid.mp4
  make_split_clip.py --layout stack2 --top anchor.mp4 --swap-panel bottom --swap-clips c1.mp4 c2.jpg c3.mp4 c4.jpg --swap-step 0.5 --swap-flash out_swap.mp4
  make_split_clip.py --layout triptych --center hero.mp4 --flank-zoom 1.7 --stagger-beats 0.5,1.0 out_tri.mp4
  make_split_clip.py --layout side2 --anchor hero.mp4 --accent a1.mp4,a2.mp4 --accent-side left out_side.mp4
"""
import sys

sys.dont_write_bytecode = True

import argparse
from fractions import Fraction
import json
import math
import os
import shutil
import subprocess
import tempfile

STILL_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}


def require_bin(name):
    if shutil.which(name) is None:
        sys.exit(f"Error: '{name}' not found in PATH.")


def even(x):
    return max(2, int(round(x)) & ~1)


def is_still_path(path):
    if not path:
        return False
    return os.path.splitext(str(path))[1].lower() in STILL_EXTS


def parse_fps(fps_str):
    s = str(fps_str).strip()
    if "/" in s:
        num, den = map(int, s.split("/", 1))
        if num <= 0 or den <= 0:
            raise ValueError(f"Invalid FPS fraction: {fps_str}")
        return Fraction(num, den)
    val = float(s)
    if val <= 0:
        raise ValueError(f"Invalid FPS: {fps_str}")
    if abs(val - 59.94) < 0.01:
        return Fraction(60000, 1001)
    if abs(val - 29.97) < 0.01:
        return Fraction(30000, 1001)
    return Fraction(val).limit_denominator(1001)


def parse_zoom_pair(val, default=(1.0, 1.04)):
    if val is None:
        return default
    s = str(val).strip()
    if ":" in s:
        a, b = s.split(":", 1)
        return (max(1.0, float(a)), max(1.0, float(b)))
    z = max(1.0, float(s))
    return (z, z)


def parse_stagger_beats(raw, layout):
    if raw is None or str(raw).strip() == "":
        return []
    parts = [p.strip() for p in str(raw).split(",") if p.strip()]
    vals = []
    for p in parts:
        v = float(p)
        if v <= 0:
            sys.exit(f"Error: --stagger-beats values must be > 0 (got {v}).")
        vals.append(v)
    if layout == "triptych":
        if len(vals) == 1:
            return [vals[0], vals[0]]
        if len(vals) == 2:
            if vals[1] < vals[0]:
                sys.exit("Error: --stagger-beats for triptych must be non-decreasing (t1,t2).")
            return vals
        sys.exit("Error: --stagger-beats for triptych accepts 1 or 2 values (e.g. '0.5,1.0').")
    if len(vals) != 1:
        sys.exit(f"Error: --stagger-beats for {layout} accepts a single float (e.g. '0.5').")
    return vals


def probe_video(path):
    if not os.path.exists(path):
        sys.exit(f"Error: clip not found: {path}")
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,r_frame_rate,avg_frame_rate,duration,pix_fmt,color_space",
        "-show_entries", "format=duration,size",
        "-of", "json", path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    streams = data.get("streams", [])
    if not streams:
        sys.exit(f"Error: no video stream in {path}")
    s = streams[0]
    fmt = data.get("format", {})
    dur = float(s.get("duration") or fmt.get("duration") or 0.0)
    return {
        "width": int(s["width"]),
        "height": int(s["height"]),
        "duration": dur,
        "pix_fmt": s.get("pix_fmt", ""),
        "color_space": s.get("color_space", ""),
        "size_bytes": int(fmt.get("size") or os.path.getsize(path)),
        "is_still": False,
    }


def probe_media(path):
    if not os.path.exists(path):
        sys.exit(f"Error: media file not found: {path}")
    if is_still_path(path):
        try:
            from PIL import Image
        except ImportError:
            sys.exit("Error: Pillow is required for still-image panels.")
        with Image.open(path) as im:
            w, h = im.size
        return {
            "width": int(w),
            "height": int(h),
            "duration": None,
            "pix_fmt": "rgb24",
            "color_space": "bt709",
            "size_bytes": os.path.getsize(path),
            "is_still": True,
        }
    return probe_video(path)


def render_still_panel_mp4(img_path, out_mp4, pw, ph, n_frames, fps_str, cx=0.5, cy=0.5, zoom_pair=(1.0, 1.04)):
    """
    Pre-render a still image into a jitter-free sub-pixel Pillow float-box MP4
    at exact panel dimensions (pw, ph) with cubic ease-out zoom.
    """
    try:
        from PIL import Image
    except ImportError:
        sys.exit("Error: Pillow is required for still-image panels.")

    im = Image.open(img_path).convert("RGB")
    iw, ih = im.size
    target_ar = pw / float(ph)
    src_ar = iw / float(ih)
    if src_ar > target_ar:
        base_h = float(ih)
        base_w = base_h * target_ar
    else:
        base_w = float(iw)
        base_h = base_w / target_ar

    z0, z1 = zoom_pair
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{pw}x{ph}", "-r", fps_str, "-i", "-",
        "-vf", "setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-frames:v", str(n_frames),
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-r", fps_str,
        "-video_track_timescale", "60000",
        out_mp4,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for fi in range(n_frames):
            p = fi / float(max(1, n_frames - 1))
            ease = 1.0 - (1.0 - p) ** 3
            z = max(1.0, z0 + (z1 - z0) * ease)
            bw = base_w / z
            bh = base_h / z
            half_w = bw * 0.5
            half_h = bh * 0.5
            center_x = max(half_w, min(iw - half_w, iw * float(cx)))
            center_y = max(half_h, min(ih - half_h, ih * float(cy)))
            box = (center_x - half_w, center_y - half_h, center_x + half_w, center_y + half_h)
            frame_im = im.resize((pw, ph), Image.Resampling.BICUBIC, box=box)
            proc.stdin.write(frame_im.tobytes())
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            sys.exit(f"Error: ffmpeg failed rendering still panel {img_path} (code {ret})")
    finally:
        im.close()
    return out_mp4


def panel_vf(pw, ph, fps_str, zoom=1.0, cx=0.5, cy=0.5, pad_tail=True):
    """Build exact borderless fill-crop filter chain for a (pw, ph) panel.
    cx, cy are true normalized crop-center coordinates (0..1 of scaled panel source),
    clamped inside [0, iw-pw] x [0, ih-ph].
    """
    z = max(1.0, float(zoom))
    sw = even(pw * z)
    sh = even(ph * z)
    parts = ["setpts=PTS-STARTPTS"]
    if pad_tail:
        parts.append("tpad=stop_mode=clone:stop_duration=0.25")
    parts.extend([
        f"fps={fps_str}:round=near",
        f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={pw}:{ph}:'clip(iw*{cx:.4f}-{pw}/2,0,iw-{pw})':'clip(ih*{cy:.4f}-{ph}/2,0,ih-{ph})'",
        "setsar=1",
        "format=yuv420p",
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
    ])
    return ",".join(parts)


def pre_rendered_panel_vf(fps_str, pad_tail=True):
    """Filter chain for an already-sized sub-pixel still intermediate MP4."""
    parts = ["setpts=PTS-STARTPTS"]
    if pad_tail:
        parts.append("tpad=stop_mode=clone:stop_duration=0.25")
    parts.extend([
        f"fps={fps_str}:round=near",
        "setsar=1",
        "format=yuv420p",
        "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
    ])
    return ",".join(parts)


def entry_bloom_expr(start_sec, decay_sec=0.067, peak=0.22):
    """4-frame airy entry exposure bloom filter triggered at start_sec."""
    return (
        f"eq=brightness='if(between(t,{start_sec:.4f},{start_sec + decay_sec:.4f}),"
        f"{peak:.3f}*(1-(t-{start_sec:.4f})/{decay_sec:.4f}),0)':eval=frame"
    )


def load_font(size):
    from PIL import ImageFont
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


def render_panel_qa(
    video_path,
    qa_path,
    layout,
    layout_desc,
    duration,
    fps_float,
    split_ratio=None,
    top_cy=None,
    bottom_cy=None,
    stagger_vals=None,
):
    """Extract 6 evenly spaced frames across the rendered split clip into a crisp 3x2 QA sheet."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        sys.stderr.write("Warning: Pillow not installed; skipping --panel-qa contact sheet.\n")
        return

    fracs = [0.00, 0.20, 0.40, 0.60, 0.80, 0.96]
    dur = max(0.05, float(duration))
    ts_list = [max(0.0, min(max(0.0, dur - 0.04), dur * f)) for f in fracs]

    tmp = tempfile.mkdtemp(prefix="split_qa_")
    try:
        frame_paths = []
        for idx, ts in enumerate(ts_list):
            out_jpg = os.path.join(tmp, f"p_{idx:02d}.jpg")
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.3f}", "-i", video_path,
                "-frames:v", "1", "-q:v", "2", out_jpg,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode == 0 and os.path.exists(out_jpg) and os.path.getsize(out_jpg) > 0:
                frame_paths.append((out_jpg, ts, fracs[idx]))

        if not frame_paths:
            sys.stderr.write("Warning: --panel-qa extracted 0 frames.\n")
            return

        with Image.open(frame_paths[0][0]) as sample:
            sw, sh = sample.size
        tile_w = 480 if sh >= sw else 560
        tile_h = max(160, int(round(sh * (tile_w / float(sw)))))

        cols, rows = 3, 2
        pad = 10
        gap = 8
        banner_h = 46
        sheet_w = pad * 2 + cols * tile_w + (cols - 1) * gap
        sheet_h = banner_h + pad * 2 + rows * tile_h + (rows - 1) * gap

        sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 16, 20))
        draw = ImageDraw.Draw(sheet)
        font_banner = load_font(14)
        font_lbl = load_font(14)

        draw.rectangle([0, 0, sheet_w, banner_h], fill=(24, 28, 36))
        draw.line([(0, banner_h - 1), (sheet_w, banner_h - 1)], fill=(60, 68, 84), width=1)
        cy_note = ""
        if layout == "stack2":
            cy_note = f"  |  top_cy={top_cy:.2f}  bottom_cy={bottom_cy:.2f}"
        banner_txt = (
            f"SPLIT PANEL QA  |  {os.path.basename(video_path)}  |  {layout_desc}{cy_note}  |  "
            f"dur={dur:.2f}s @{fps_float:.2f}fps"
        )
        draw.text((pad, 14), banner_txt, fill=(238, 242, 248), font=font_banner)

        first_stagger = stagger_vals[0] if stagger_vals else None
        for idx, (fp, ts, frac) in enumerate(frame_paths):
            col = idx % cols
            row = idx // cols
            x = pad + col * (tile_w + gap)
            y = banner_h + pad + row * (tile_h + gap)
            with Image.open(fp) as im:
                resized = im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
                sheet.paste(resized, (x, y))

            is_full_pre_stagger = (first_stagger is not None) and (ts < first_stagger - 0.01)

            # Draw subtle panel seam & top-10% head-slice guides when split is active
            if layout == "stack2" and split_ratio is not None and not is_full_pre_stagger:
                seam_y = y + int(round(tile_h * split_ratio))
                draw.line([(x, seam_y), (x + tile_w, seam_y)], fill=(0, 225, 255), width=1)
                for p_top, p_h in [(y, seam_y - y), (seam_y, (y + tile_h) - seam_y)]:
                    hy = p_top + int(round(p_h * 0.10))
                    cur = x
                    while cur < x + tile_w:
                        draw.line([(cur, hy), (min(x + tile_w, cur + 7), hy)], fill=(255, 115, 95), width=1)
                        cur += 13

            stage_tag = " [FULL]" if is_full_pre_stagger else (" [SPLIT]" if first_stagger is not None else "")
            lbl = f"F{idx + 1:02d} ({int(round(frac * 100))}%) {ts:.2f}s{stage_tag}"
            lb = draw.textbbox((0, 0), lbl, font=font_lbl)
            draw.rectangle([x + 4, y + 4, x + 12 + (lb[2] - lb[0]), y + 10 + (lb[3] - lb[1])], fill=(0, 0, 0))
            draw.text((x + 8, y + 6), lbl, fill=(255, 235, 65), font=font_lbl)

        out_dir = os.path.dirname(os.path.abspath(qa_path))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        sheet.save(qa_path, quality=92)
        print(f"Wrote Panel QA sheet: {qa_path} ({sheet.size[0]}x{sheet.size[1]}, {len(frame_paths)} frames)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def add_input(cmd_inputs, path, in_sec=0.0, loop=False):
    idx = cmd_inputs["count"]
    if loop:
        cmd_inputs["args"].extend(["-stream_loop", "-1"])
    if in_sec > 0:
        cmd_inputs["args"].extend(["-ss", f"{in_sec:.4f}"])
    cmd_inputs["args"].extend(["-i", path])
    cmd_inputs["count"] += 1
    return idx


def expand_clip_list(raw_list):
    out = []
    for item in raw_list or []:
        for part in str(item).split(","):
            p = part.strip()
            if p:
                out.append(p)
    return out


def compute_slice_frames(total_frames, step_sec, fps_float):
    """Partition total_frames into exact cumulative beat-aligned slice frame counts."""
    if step_sec <= 0:
        sys.exit("Error: --swap-step must be > 0.")
    slices = []
    k = 1
    prev_b = 0
    while prev_b < total_frames:
        nxt_b = min(total_frames, int(round(k * step_sec * fps_float)))
        if nxt_b <= prev_b:
            nxt_b = min(total_frames, prev_b + 1)
        slices.append(nxt_b - prev_b)
        prev_b = nxt_b
        k += 1
    return slices


def main():
    ap = argparse.ArgumentParser(
        description="Pre-render a canvas-native borderless multi-panel split clip (stack2, triptych, side2) with still-panel, staggered reveal, and anchored panel-swap support."
    )
    ap.add_argument("--layout", required=True, choices=["stack2", "triptych", "side2"], help="Canvas-native split layout")
    ap.add_argument("output", help="Output uniform .mp4 path")
    ap.add_argument("--width", type=int, default=None, help="Output width (default: 1080 stack2, 1920 triptych/side2)")
    ap.add_argument("--height", type=int, default=None, help="Output height (default: 1440 stack2, 1080 triptych/side2)")
    ap.add_argument("--fps", default="60000/1001", help="Target exact CFR (default: 60000/1001)")
    ap.add_argument("--duration", type=float, default=None, help="Output duration in seconds (default: primary clip duration)")
    ap.add_argument("--crf", type=int, default=18, help="x264 CRF (default: 18)")
    ap.add_argument("--maxrate", default="14M", help="x264 maxrate (default: 14M)")
    ap.add_argument("--bufsize", default="28M", help="x264 bufsize (default: 28M)")

    # Shared new capabilities
    ap.add_argument(
        "--still-zoom",
        default="1.00:1.04",
        help="Cubic ease-out sub-pixel zoom z0:z1 for still-image panels (default: 1.00:1.04; use 1.0 for locked freeze)",
    )
    ap.add_argument(
        "--stagger-beats",
        default=None,
        help="Progressive split reveal timestamp(s) in sec (stack2/side2: '0.5'; triptych: '0.5,1.0'); plays full-frame before reveal (zero black frames!)",
    )

    # stack2 options (portrait W <= H)
    ap.add_argument("--top", default=None, help="[stack2] Primary top clip or still image (also source for 1-stream bottom zoom)")
    ap.add_argument("--bottom", default=None, help="[stack2] Optional second clip or still image for bottom panel")
    ap.add_argument("--top-in", type=float, default=0.0, help="[stack2] Start offset for --top (s)")
    ap.add_argument("--bottom-in", type=float, default=0.0, help="[stack2] Start offset for --bottom (s)")
    ap.add_argument("--split-ratio", type=float, default=0.45, help="[stack2] Top panel height fraction 0.25-0.75 (default: 0.45)")
    ap.add_argument("--bottom-zoom", type=float, default=None, help="[stack2] Bottom panel zoom (default: 1.5 for 1-stream, 1.0 for 2-stream)")
    ap.add_argument(
        "--top-cy",
        type=float,
        default=0.28,
        help="[stack2] Top panel normalized vertical crop center 0..1 (head-safe default: 0.28; tight BUST-CU portrait clips need cy ~ 0.20-0.32 or wide HERO-3Q sources so eyes/forehead never clip)",
    )
    ap.add_argument(
        "--bottom-cy",
        type=float,
        default=0.28,
        help="[stack2] Bottom panel normalized vertical crop center 0..1 (head-safe default: 0.28; tight BUST-CU portrait clips need cy ~ 0.20-0.32 or wide HERO-3Q sources so eyes/forehead never clip; pass e.g. 0.65 only for intentional headless lower-body 1-stream zoom)",
    )
    ap.add_argument(
        "--swap-panel",
        choices=["top", "bottom"],
        default=None,
        help="[stack2] Anchored drum-fill panel to rapid-swap while holding the other panel unbroken",
    )
    ap.add_argument(
        "--swap-clips",
        nargs="+",
        default=None,
        help="[stack2] Video/still clip list cycled inside --swap-panel every --swap-step seconds",
    )
    ap.add_argument(
        "--swap-in",
        nargs="+",
        type=float,
        default=None,
        help="[stack2] Optional start offsets (s) matching --swap-clips",
    )
    ap.add_argument(
        "--swap-step",
        type=float,
        default=0.50,
        help="[stack2] Duration in seconds of each panel-swap step (default: 0.50)",
    )
    ap.add_argument(
        "--swap-flash",
        action="store_true",
        help="[stack2] Add subtle 3-frame airy entry bloom on each panel swap",
    )
    ap.add_argument(
        "--panel-qa",
        default=None,
        help="Optional path (.jpg) to render a 6-frame 3x2 Panel QA sheet verifying unclipped heads & clean framing in every panel",
    )

    # triptych options (widescreen W > H)
    ap.add_argument("--center", default=None, help="[triptych] Center column clip or still image")
    ap.add_argument("--flank", default=None, help="[triptych] Optional second clip/still for mirrored left/right flanks")
    ap.add_argument("--left", default=None, help="[triptych] Optional independent left column clip or still image")
    ap.add_argument("--right", default=None, help="[triptych] Optional independent right column clip or still image")
    ap.add_argument("--center-in", type=float, default=0.0, help="[triptych] Start offset for --center (s)")
    ap.add_argument("--flank-in", type=float, default=0.0, help="[triptych] Start offset for --flank (s)")
    ap.add_argument("--left-in", type=float, default=0.0, help="[triptych] Start offset for --left (s)")
    ap.add_argument("--right-in", type=float, default=0.0, help="[triptych] Start offset for --right (s)")
    ap.add_argument("--flank-zoom", type=float, default=None, help="[triptych] Flank zoom (default: 1.7 for 1-stream, 1.0 for 2-stream)")
    ap.add_argument("--center-cy", type=float, default=0.45, help="[triptych] Center vertical crop bias 0..1 (default: 0.45)")
    ap.add_argument("--flank-cy", type=float, default=0.55, help="[triptych] Flank vertical crop bias 0..1 (default: 0.55)")

    # side2 options (widescreen W > H)
    ap.add_argument("--anchor", default=None, help="[side2] Continuous uncut 2/3 anchor clip or still image")
    ap.add_argument("--accent", default=None, help="[side2] 1/3 accent clip/still or comma-separated list")
    ap.add_argument("--anchor-in", type=float, default=0.0, help="[side2] Start offset for --anchor (s)")
    ap.add_argument("--accent-side", choices=["left", "right"], default="left", help="[side2] Side for 1/3 accent column (default: left)")
    ap.add_argument("--anchor-cy", type=float, default=0.45, help="[side2] Anchor vertical crop bias 0..1 (default: 0.45)")
    ap.add_argument("--accent-cy", type=float, default=0.45, help="[side2] Accent vertical crop bias 0..1 (default: 0.45)")
    args = ap.parse_args()

    require_bin("ffmpeg")
    require_bin("ffprobe")

    W = args.width if args.width is not None else (1080 if args.layout == "stack2" else 1920)
    H = args.height if args.height is not None else (1440 if args.layout == "stack2" else 1080)
    if W <= 0 or H <= 0 or (W % 2 != 0) or (H % 2 != 0):
        sys.exit("Error: --width and --height must be positive even integers.")

    if args.layout == "stack2" and W > H:
        sys.exit(
            f"Error: layout 'stack2' requires a portrait/square canvas (W <= H, got {W}x{H}); "
            f"use 'triptych' or 'side2' for widescreen."
        )
    if args.layout in ("triptych", "side2") and W <= H:
        sys.exit(
            f"Error: layout '{args.layout}' requires a widescreen canvas (W > H, got {W}x{H}); "
            f"never cram side-by-side slits into portrait — use 'stack2' instead."
        )

    fps_frac = parse_fps(args.fps)
    fps_str = f"{fps_frac.numerator}/{fps_frac.denominator}"
    fps_float = float(fps_frac)
    still_zoom = parse_zoom_pair(args.still_zoom, default=(1.0, 1.04))
    stagger_vals = parse_stagger_beats(args.stagger_beats, args.layout)

    cmd_inputs = {"args": [], "count": 0}
    fg = []
    tmp_dir = tempfile.mkdtemp(prefix="split_still_")
    tmp_counter = [0]

    def make_still_input(img_path, pw, ph, n_f, cy, zoom_mult=1.0):
        tmp_counter[0] += 1
        mp4_p = os.path.join(tmp_dir, f"still_{tmp_counter[0]:03d}.mp4")
        z_pair = (still_zoom[0] * zoom_mult, still_zoom[1] * zoom_mult)
        render_still_panel_mp4(img_path, mp4_p, pw, ph, n_f, fps_str, cx=0.5, cy=cy, zoom_pair=z_pair)
        return add_input(cmd_inputs, mp4_p, in_sec=0.0, loop=False)

    try:
        if args.layout == "stack2":
            if not (0.25 <= args.split_ratio <= 0.75):
                sys.exit("Error: --split-ratio must be between 0.25 and 0.75.")

            top_h = max(2, min(H - 2, even(H * args.split_ratio)))
            bot_h = H - top_h
            swap_clips = expand_clip_list(args.swap_clips) if args.swap_panel else []

            if args.swap_panel:
                if not swap_clips:
                    sys.exit("Error: --swap-panel requires --swap-clips <c1> [<c2> ...].")
                anchor_side = "top" if args.swap_panel == "bottom" else "bottom"
                anchor_path = args.top if anchor_side == "top" else args.bottom
                anchor_in = args.top_in if anchor_side == "top" else args.bottom_in
                anchor_cy = args.top_cy if anchor_side == "top" else args.bottom_cy
                anchor_h = top_h if anchor_side == "top" else bot_h
                swap_h = bot_h if args.swap_panel == "bottom" else top_h
                swap_cy = args.bottom_cy if args.swap_panel == "bottom" else args.top_cy
                swap_zoom = args.bottom_zoom if (args.swap_panel == "bottom" and args.bottom_zoom is not None) else 1.0
                if not anchor_path:
                    sys.exit(f"Error: --swap-panel {args.swap_panel} requires --{anchor_side} as the continuous anchor.")

                anc_info = probe_media(anchor_path)
                swap_infos = [probe_media(p) for p in swap_clips]
                if args.duration is not None:
                    target_dur = args.duration
                else:
                    target_dur = len(swap_clips) * args.swap_step
                if target_dur <= 0:
                    sys.exit("Error: computed duration must be > 0.")
                n_frames = max(1, int(round(target_dur * fps_float)))

                # Build anchor stream (+ optional full-frame base if --stagger-beats is set)
                if anc_info["is_still"]:
                    i_anc = make_still_input(anchor_path, W, anchor_h, n_frames, anchor_cy)
                    fg.append(f"[{i_anc}:v]{pre_rendered_panel_vf(fps_str)}[anc_p]")
                    if stagger_vals:
                        i_base = make_still_input(anchor_path, W, H, n_frames, anchor_cy)
                        fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
                else:
                    loop_anc = (anchor_in == 0.0) and (anc_info["duration"] < target_dur - 0.2)
                    i_anc = add_input(cmd_inputs, anchor_path, in_sec=anchor_in, loop=loop_anc)
                    if stagger_vals:
                        fg.append(f"[{i_anc}:v]split=2[s_full][s_anc]")
                        fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, anchor_cy)}[base]")
                        fg.append(f"[s_anc]{panel_vf(W, anchor_h, fps_str, 1.0, 0.5, anchor_cy)}[anc_p]")
                    else:
                        fg.append(f"[{i_anc}:v]{panel_vf(W, anchor_h, fps_str, 1.0, 0.5, anchor_cy)}[anc_p]")

                # Build machine-gun swap panel stream
                slice_counts = compute_slice_frames(n_frames, args.swap_step, fps_float)
                swap_ins = list(args.swap_in) if args.swap_in else [0.0] * len(swap_clips)
                if len(swap_ins) < len(swap_clips):
                    swap_ins.extend([0.0] * (len(swap_clips) - len(swap_ins)))

                sw_labels = []
                for k, f_k in enumerate(slice_counts):
                    c_idx = k % len(swap_clips)
                    c_path = swap_clips[c_idx]
                    c_info = swap_infos[c_idx]
                    c_in = swap_ins[c_idx]
                    lbl = f"sw{k}"
                    bloom = ",eq=brightness='if(lt(n,3),0.22*(1-n/3),0)':eval=frame" if (args.swap_flash and k >= 1) else ""
                    if c_info["is_still"]:
                        i_sw = make_still_input(c_path, W, swap_h, f_k, swap_cy, zoom_mult=swap_zoom)
                        fg.append(
                            f"[{i_sw}:v]{pre_rendered_panel_vf(fps_str, pad_tail=False)},"
                            f"trim=start_frame=0:end_frame={f_k},setpts=PTS-STARTPTS{bloom}[{lbl}]"
                        )
                    else:
                        slice_dur = f_k / fps_float
                        loop_sw = (c_in == 0.0) and (c_info["duration"] < slice_dur + 0.15)
                        i_sw = add_input(cmd_inputs, c_path, in_sec=c_in, loop=loop_sw)
                        fg.append(
                            f"[{i_sw}:v]{panel_vf(W, swap_h, fps_str, swap_zoom, 0.5, swap_cy, pad_tail=True)},"
                            f"trim=start_frame=0:end_frame={f_k},setpts=PTS-STARTPTS{bloom}[{lbl}]"
                        )
                    sw_labels.append(f"[{lbl}]")

                if len(sw_labels) == 1:
                    fg.append(f"{sw_labels[0]}setpts=PTS-STARTPTS[swap_raw]")
                else:
                    fg.append(
                        f"{''.join(sw_labels)}concat=n={len(sw_labels)}:v=1:a=0,"
                        f"tpad=stop_mode=clone:stop_duration=0.25,setpts=PTS-STARTPTS[swap_raw]"
                    )

                if stagger_vals:
                    s_t = stagger_vals[0]
                    fg.append(f"[swap_raw]{entry_bloom_expr(s_t)}[swap_p]")
                    top_lbl = "[anc_p]" if anchor_side == "top" else "[swap_p]"
                    bot_lbl = "[swap_p]" if args.swap_panel == "bottom" else "[anc_p]"
                    fg.append(f"[base]{top_lbl}overlay=0:0:enable='gte(t,{s_t:.4f})'[m1]")
                    fg.append(
                        f"[m1]{bot_lbl}overlay=0:{top_h}:enable='gte(t,{s_t:.4f})',"
                        f"setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[outv]"
                    )
                else:
                    top_lbl = "[anc_p]" if anchor_side == "top" else "[swap_raw]"
                    bot_lbl = "[swap_raw]" if args.swap_panel == "bottom" else "[anc_p]"
                    fg.append(f"{top_lbl}{bot_lbl}vstack=inputs=2,setsar=1,format=yuv420p[outv]")

                st_note = f", stagger@{stagger_vals[0]:.2f}s" if stagger_vals else ""
                fl_note = "+flash" if args.swap_flash else ""
                layout_desc = (
                    f"stack2 swap-{args.swap_panel} ({len(swap_clips)} clips @{args.swap_step:.2f}s{fl_note}{st_note})"
                )

            else:
                if not args.top:
                    sys.exit("Error: --layout stack2 requires --top <clip_or_still>.")
                top_info = probe_media(args.top)
                bot_info = probe_media(args.bottom) if args.bottom else None

                if args.duration is not None:
                    target_dur = args.duration
                elif not top_info["is_still"]:
                    target_dur = max(0.1, top_info["duration"] - args.top_in)
                elif bot_info and not bot_info["is_still"]:
                    target_dur = max(0.1, bot_info["duration"] - args.bottom_in)
                else:
                    target_dur = 2.0
                if target_dur <= 0:
                    sys.exit("Error: computed duration must be > 0.")
                n_frames = max(1, int(round(target_dur * fps_float)))

                if args.bottom:
                    bzoom = args.bottom_zoom if args.bottom_zoom is not None else 1.0
                    # Top panel (+ full-frame base if staggered)
                    if top_info["is_still"]:
                        i_top = make_still_input(args.top, W, top_h, n_frames, args.top_cy)
                        fg.append(f"[{i_top}:v]{pre_rendered_panel_vf(fps_str)}[top]")
                        if stagger_vals:
                            i_base = make_still_input(args.top, W, H, n_frames, args.top_cy)
                            fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
                    else:
                        loop_top = (args.top_in == 0.0) and (top_info["duration"] < target_dur - 0.2)
                        i_top = add_input(cmd_inputs, args.top, in_sec=args.top_in, loop=loop_top)
                        if stagger_vals:
                            fg.append(f"[{i_top}:v]split=2[s_full][s_top]")
                            fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, args.top_cy)}[base]")
                            fg.append(f"[s_top]{panel_vf(W, top_h, fps_str, 1.0, 0.5, args.top_cy)}[top]")
                        else:
                            fg.append(f"[{i_top}:v]{panel_vf(W, top_h, fps_str, 1.0, 0.5, args.top_cy)}[top]")

                    # Bottom panel
                    if bot_info["is_still"]:
                        i_bot = make_still_input(args.bottom, W, bot_h, n_frames, args.bottom_cy, zoom_mult=bzoom)
                        fg.append(f"[{i_bot}:v]{pre_rendered_panel_vf(fps_str)}[bot_raw]")
                    else:
                        loop_bot = (args.bottom_in == 0.0) and (bot_info["duration"] < target_dur - 0.2)
                        i_bot = add_input(cmd_inputs, args.bottom, in_sec=args.bottom_in, loop=loop_bot)
                        fg.append(f"[{i_bot}:v]{panel_vf(W, bot_h, fps_str, bzoom, 0.5, args.bottom_cy)}[bot_raw]")
                else:
                    bzoom = args.bottom_zoom if args.bottom_zoom is not None else 1.5
                    if top_info["is_still"]:
                        i_top = make_still_input(args.top, W, top_h, n_frames, args.top_cy)
                        i_bot = make_still_input(args.top, W, bot_h, n_frames, args.bottom_cy, zoom_mult=bzoom)
                        fg.append(f"[{i_top}:v]{pre_rendered_panel_vf(fps_str)}[top]")
                        fg.append(f"[{i_bot}:v]{pre_rendered_panel_vf(fps_str)}[bot_raw]")
                        if stagger_vals:
                            i_base = make_still_input(args.top, W, H, n_frames, args.top_cy)
                            fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
                    else:
                        loop_top = (args.top_in == 0.0) and (top_info["duration"] < target_dur - 0.2)
                        i_top = add_input(cmd_inputs, args.top, in_sec=args.top_in, loop=loop_top)
                        if stagger_vals:
                            fg.append(f"[{i_top}:v]split=3[s_full][s_top][s_bot]")
                            fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, args.top_cy)}[base]")
                            fg.append(f"[s_top]{panel_vf(W, top_h, fps_str, 1.0, 0.5, args.top_cy)}[top]")
                            fg.append(f"[s_bot]{panel_vf(W, bot_h, fps_str, bzoom, 0.5, args.bottom_cy)}[bot_raw]")
                        else:
                            fg.append(f"[{i_top}:v]split=2[s_top][s_bot]")
                            fg.append(f"[s_top]{panel_vf(W, top_h, fps_str, 1.0, 0.5, args.top_cy)}[top]")
                            fg.append(f"[s_bot]{panel_vf(W, bot_h, fps_str, bzoom, 0.5, args.bottom_cy)}[bot_raw]")

                if stagger_vals:
                    s_t = stagger_vals[0]
                    fg.append(f"[bot_raw]{entry_bloom_expr(s_t)}[bot]")
                    fg.append(f"[base][top]overlay=0:0:enable='gte(t,{s_t:.4f})'[m1]")
                    fg.append(
                        f"[m1][bot]overlay=0:{top_h}:enable='gte(t,{s_t:.4f})',"
                        f"setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[outv]"
                    )
                else:
                    fg.append("[top][bot_raw]vstack=inputs=2,setsar=1,format=yuv420p[outv]")

                hybrid_tag = ""
                if top_info["is_still"] or (bot_info and bot_info["is_still"]):
                    t_kind = "still" if top_info["is_still"] else "vid"
                    b_kind = "still" if (bot_info and bot_info["is_still"]) else "vid"
                    hybrid_tag = f", {t_kind}+{b_kind}"
                st_tag = f", stagger@{stagger_vals[0]:.2f}s" if stagger_vals else ""
                layout_desc = f"stack2 ({W}x{top_h} top + {W}x{bot_h} bottom, 0px border{hybrid_tag}{st_tag})"

        elif args.layout == "triptych":
            if not args.center:
                sys.exit("Error: --layout triptych requires --center <clip_or_still>.")
            center_info = probe_media(args.center)
            left_info = probe_media(args.left) if args.left else None
            right_info = probe_media(args.right) if args.right else None
            flank_info = probe_media(args.flank) if args.flank else None

            if args.duration is not None:
                target_dur = args.duration
            elif not center_info["is_still"]:
                target_dur = max(0.1, center_info["duration"] - args.center_in)
            elif flank_info and not flank_info["is_still"]:
                target_dur = max(0.1, flank_info["duration"] - args.flank_in)
            elif left_info and not left_info["is_still"]:
                target_dur = max(0.1, left_info["duration"] - args.left_in)
            else:
                target_dur = 2.0
            if target_dur <= 0:
                sys.exit("Error: computed duration must be > 0.")
            n_frames = max(1, int(round(target_dur * fps_float)))

            flank_w = even(W / 3.0)
            center_w = W - 2 * flank_w

            has_lr = bool(args.left or args.right)
            if has_lr and not (args.left and args.right):
                sys.exit("Error: provide both --left and --right for independent triptych flanks (or use --flank).")

            if has_lr:
                fzoom = args.flank_zoom if args.flank_zoom is not None else 1.0
                # Center (+ full-frame base if staggered)
                if center_info["is_still"]:
                    i_ctr = make_still_input(args.center, center_w, H, n_frames, args.center_cy)
                    fg.append(f"[{i_ctr}:v]{pre_rendered_panel_vf(fps_str)}[mid]")
                    if stagger_vals:
                        i_base = make_still_input(args.center, W, H, n_frames, args.center_cy)
                        fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
                else:
                    loop_c = (args.center_in == 0.0) and (center_info["duration"] < target_dur - 0.2)
                    i_ctr = add_input(cmd_inputs, args.center, in_sec=args.center_in, loop=loop_c)
                    if stagger_vals:
                        fg.append(f"[{i_ctr}:v]split=2[s_full][s_mid]")
                        fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, args.center_cy)}[base]")
                        fg.append(f"[s_mid]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")
                    else:
                        fg.append(f"[{i_ctr}:v]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")

                # Left flank
                if left_info["is_still"]:
                    i_l = make_still_input(args.left, flank_w, H, n_frames, args.flank_cy, zoom_mult=fzoom)
                    fg.append(f"[{i_l}:v]{pre_rendered_panel_vf(fps_str)}[fl_l_raw]")
                else:
                    loop_l = (args.left_in == 0.0) and (left_info["duration"] < target_dur - 0.2)
                    i_l = add_input(cmd_inputs, args.left, in_sec=args.left_in, loop=loop_l)
                    fg.append(f"[{i_l}:v]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)}[fl_l_raw]")

                # Right flank
                if right_info["is_still"]:
                    i_r = make_still_input(args.right, flank_w, H, n_frames, args.flank_cy, zoom_mult=fzoom)
                    fg.append(f"[{i_r}:v]{pre_rendered_panel_vf(fps_str)}[fl_r_raw]")
                else:
                    loop_r = (args.right_in == 0.0) and (right_info["duration"] < target_dur - 0.2)
                    i_r = add_input(cmd_inputs, args.right, in_sec=args.right_in, loop=loop_r)
                    fg.append(f"[{i_r}:v]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)}[fl_r_raw]")

            elif args.flank:
                fzoom = args.flank_zoom if args.flank_zoom is not None else 1.0
                if center_info["is_still"]:
                    i_ctr = make_still_input(args.center, center_w, H, n_frames, args.center_cy)
                    fg.append(f"[{i_ctr}:v]{pre_rendered_panel_vf(fps_str)}[mid]")
                    if stagger_vals:
                        i_base = make_still_input(args.center, W, H, n_frames, args.center_cy)
                        fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
                else:
                    loop_c = (args.center_in == 0.0) and (center_info["duration"] < target_dur - 0.2)
                    i_ctr = add_input(cmd_inputs, args.center, in_sec=args.center_in, loop=loop_c)
                    if stagger_vals:
                        fg.append(f"[{i_ctr}:v]split=2[s_full][s_mid]")
                        fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, args.center_cy)}[base]")
                        fg.append(f"[s_mid]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")
                    else:
                        fg.append(f"[{i_ctr}:v]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")

                if flank_info["is_still"]:
                    i_flk = make_still_input(args.flank, flank_w, H, n_frames, args.flank_cy, zoom_mult=fzoom)
                    fg.append(f"[{i_flk}:v]{pre_rendered_panel_vf(fps_str)},split=2[fl_l_raw][fl_r_src]")
                else:
                    loop_flk = (args.flank_in == 0.0) and (flank_info["duration"] < target_dur - 0.2)
                    i_flk = add_input(cmd_inputs, args.flank, in_sec=args.flank_in, loop=loop_flk)
                    fg.append(f"[{i_flk}:v]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)},split=2[fl_l_raw][fl_r_src]")
                fg.append("[fl_r_src]hflip[fl_r_raw]")

            else:
                fzoom = args.flank_zoom if args.flank_zoom is not None else 1.7
                if center_info["is_still"]:
                    i_ctr = make_still_input(args.center, center_w, H, n_frames, args.center_cy)
                    i_flk = make_still_input(args.center, flank_w, H, n_frames, args.flank_cy, zoom_mult=fzoom)
                    fg.append(f"[{i_ctr}:v]{pre_rendered_panel_vf(fps_str)}[mid]")
                    fg.append(f"[{i_flk}:v]{pre_rendered_panel_vf(fps_str)},split=2[fl_l_raw][fl_r_src]")
                    if stagger_vals:
                        i_base = make_still_input(args.center, W, H, n_frames, args.center_cy)
                        fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
                else:
                    loop_c = (args.center_in == 0.0) and (center_info["duration"] < target_dur - 0.2)
                    i_ctr = add_input(cmd_inputs, args.center, in_sec=args.center_in, loop=loop_c)
                    if stagger_vals:
                        fg.append(f"[{i_ctr}:v]split=3[s_full][s_mid][s_flk]")
                        fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, args.center_cy)}[base]")
                        fg.append(f"[s_mid]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")
                        fg.append(f"[s_flk]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)},split=2[fl_l_raw][fl_r_src]")
                    else:
                        fg.append(f"[{i_ctr}:v]split=2[s_mid][s_flk]")
                        fg.append(f"[s_mid]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")
                        fg.append(f"[s_flk]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)},split=2[fl_l_raw][fl_r_src]")
                fg.append("[fl_r_src]hflip[fl_r_raw]")

            if stagger_vals:
                t1, t2 = stagger_vals[0], stagger_vals[1]
                fg.append(f"[fl_l_raw]{entry_bloom_expr(t1)}[fl_l]")
                fg.append(f"[fl_r_raw]{entry_bloom_expr(t2)}[fl_r]")
                fg.append(f"[base][fl_l]overlay=0:0:enable='gte(t,{t1:.4f})'[m1]")
                fg.append(f"[m1][mid]overlay={flank_w}:0:enable='gte(t,{t1:.4f})'[m2]")
                fg.append(
                    f"[m2][fl_r]overlay={flank_w + center_w}:0:enable='gte(t,{t2:.4f})',"
                    f"setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[outv]"
                )
            else:
                fg.append("[fl_l_raw][mid][fl_r_raw]hstack=inputs=3,setsar=1,format=yuv420p[outv]")

            st_tag = f", stagger@{stagger_vals[0]:.2f}/{stagger_vals[1]:.2f}s" if stagger_vals else ""
            mode_tag = "L+C+R" if has_lr else f"flank_zoom={fzoom:.2f}x, hflip bookend"
            layout_desc = f"triptych ({flank_w}|{center_w}|{flank_w}x{H}, {mode_tag}{st_tag})"

        else:  # side2
            if not args.anchor or not args.accent:
                sys.exit("Error: --layout side2 requires both --anchor <clip_or_still> and --accent <clip[,clip2,...]>.")
            anchor_info = probe_media(args.anchor)
            accent_paths = [p.strip() for p in args.accent.split(",") if p.strip()]
            if not accent_paths:
                sys.exit("Error: --accent must list at least one clip or still path.")
            accent_infos = [probe_media(p) for p in accent_paths]

            if args.duration is not None:
                target_dur = args.duration
            elif not anchor_info["is_still"]:
                target_dur = max(0.1, anchor_info["duration"] - args.anchor_in)
            else:
                vid_durs = [info["duration"] for info in accent_infos if not info["is_still"]]
                target_dur = sum(vid_durs) if vid_durs else 2.0
            if target_dur <= 0:
                sys.exit("Error: computed duration must be > 0.")
            n_frames = max(1, int(round(target_dur * fps_float)))

            accent_w = even(W / 3.0)
            anchor_w = W - accent_w

            if anchor_info["is_still"]:
                i_anc = make_still_input(args.anchor, anchor_w, H, n_frames, args.anchor_cy)
                fg.append(f"[{i_anc}:v]{pre_rendered_panel_vf(fps_str)}[anc]")
                if stagger_vals:
                    i_base = make_still_input(args.anchor, W, H, n_frames, args.anchor_cy)
                    fg.append(f"[{i_base}:v]{pre_rendered_panel_vf(fps_str)}[base]")
            else:
                loop_anc = (args.anchor_in == 0.0) and (anchor_info["duration"] < target_dur - 0.2)
                i_anc = add_input(cmd_inputs, args.anchor, in_sec=args.anchor_in, loop=loop_anc)
                if stagger_vals:
                    fg.append(f"[{i_anc}:v]split=2[s_full][s_anc]")
                    fg.append(f"[s_full]{panel_vf(W, H, fps_str, 1.0, 0.5, args.anchor_cy)}[base]")
                    fg.append(f"[s_anc]{panel_vf(anchor_w, H, fps_str, 1.0, 0.5, args.anchor_cy)}[anc]")
                else:
                    fg.append(f"[{i_anc}:v]{panel_vf(anchor_w, H, fps_str, 1.0, 0.5, args.anchor_cy)}[anc]")

            if len(accent_paths) == 1:
                if accent_infos[0]["is_still"]:
                    i_acc = make_still_input(accent_paths[0], accent_w, H, n_frames, args.accent_cy)
                    fg.append(f"[{i_acc}:v]{pre_rendered_panel_vf(fps_str)}[acc_raw]")
                else:
                    loop_acc = accent_infos[0]["duration"] < (target_dur - 0.2)
                    i_acc = add_input(cmd_inputs, accent_paths[0], loop=loop_acc)
                    fg.append(f"[{i_acc}:v]{panel_vf(accent_w, H, fps_str, 1.0, 0.5, args.accent_cy)}[acc_raw]")
            else:
                default_still_dur = max(0.5, target_dur / float(len(accent_paths)))
                cycle_dur = sum(
                    default_still_dur if info["is_still"] else max(0.05, info["duration"])
                    for info in accent_infos
                )
                expanded = list(zip(accent_paths, accent_infos))
                cum = cycle_dur
                while cum < target_dur + 0.1 and len(expanded) < 24:
                    expanded.extend(zip(accent_paths, accent_infos))
                    cum += cycle_dur
                acc_labels = []
                for k, (p, info) in enumerate(expanded):
                    lbl = f"a{k}"
                    if info["is_still"]:
                        nf_k = max(1, int(round(default_still_dur * fps_float)))
                        idx = make_still_input(p, accent_w, H, nf_k, args.accent_cy)
                        fg.append(f"[{idx}:v]{pre_rendered_panel_vf(fps_str, pad_tail=False)}[{lbl}]")
                    else:
                        idx = add_input(cmd_inputs, p)
                        fg.append(f"[{idx}:v]{panel_vf(accent_w, H, fps_str, 1.0, 0.5, args.accent_cy, pad_tail=False)}[{lbl}]")
                    acc_labels.append(f"[{lbl}]")
                fg.append(
                    f"{''.join(acc_labels)}concat=n={len(acc_labels)}:v=1:a=0,"
                    f"tpad=stop_mode=clone:stop_duration=0.25,setpts=PTS-STARTPTS[acc_raw]"
                )

            if stagger_vals:
                s_t = stagger_vals[0]
                fg.append(f"[acc_raw]{entry_bloom_expr(s_t)}[acc]")
                if args.accent_side == "left":
                    fg.append(f"[base][acc]overlay=0:0:enable='gte(t,{s_t:.4f})'[m1]")
                    fg.append(
                        f"[m1][anc]overlay={accent_w}:0:enable='gte(t,{s_t:.4f})',"
                        f"setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[outv]"
                    )
                else:
                    fg.append(f"[base][anc]overlay=0:0:enable='gte(t,{s_t:.4f})'[m1]")
                    fg.append(
                        f"[m1][acc]overlay={anchor_w}:0:enable='gte(t,{s_t:.4f})',"
                        f"setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709[outv]"
                    )
            else:
                pair = "[acc_raw][anc]" if args.accent_side == "left" else "[anc][acc_raw]"
                fg.append(f"{pair}hstack=inputs=2,setsar=1,format=yuv420p[outv]")

            st_tag = f", stagger@{stagger_vals[0]:.2f}s" if stagger_vals else ""
            layout_desc = f"side2 ({accent_w}px {args.accent_side} accent [{len(accent_paths)} item(s)] + {anchor_w}px anchor{st_tag})"

        actual_dur = n_frames / fps_float
        out_dir = os.path.dirname(os.path.abspath(args.output))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

        cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
            *cmd_inputs["args"],
            "-filter_complex", ";".join(fg),
            "-map", "[outv]",
            "-an",
            "-frames:v", str(n_frames),
            "-c:v", "libx264", "-preset", "slow", "-crf", str(args.crf),
            "-maxrate", args.maxrate, "-bufsize", args.bufsize,
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-r", fps_str,
            "-video_track_timescale", "60000",
            "-movflags", "+faststart",
            args.output,
        ]
        print(f"Rendering {layout_desc} -> {W}x{H} @ {fps_float:.3f}fps ({n_frames} frames, {actual_dur:.3f}s)")
        subprocess.run(cmd, check=True)
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    out_info = probe_video(args.output)
    mb = out_info["size_bytes"] / (1024 * 1024)
    print(
        f"Wrote Split MP4: {args.output} "
        f"({out_info['width']}x{out_info['height']}, {out_info['pix_fmt']}, {out_info['color_space'] or 'bt709'}, "
        f"dur={out_info['duration']:.3f}s, {mb:.2f} MB)"
    )
    if args.panel_qa:
        render_panel_qa(
            args.output,
            args.panel_qa,
            args.layout,
            layout_desc,
            out_info["duration"],
            fps_float,
            split_ratio=args.split_ratio if args.layout == "stack2" else None,
            top_cy=args.top_cy,
            bottom_cy=args.bottom_cy,
            stagger_vals=stagger_vals,
        )


if __name__ == "__main__":
    main()
