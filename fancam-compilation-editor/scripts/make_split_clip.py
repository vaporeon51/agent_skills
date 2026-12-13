#!/usr/bin/env python3
"""
Canvas-Native Opt-In Multi-Panel Pre-Renderer (Zero Deps Beyond ffmpeg/ffprobe).

Pre-renders a borderless (0px), <=2-stream split-panel accent segment into a normal
uniform WxH @ 60000/1001fps yuv420p bt709 setsar=1 silent H.264 MP4 ready to drop
straight into assemble_compilation.py's cut_list.json.

Supported canvas-native layouts:
  - stack2   (portrait W <= H): borderless horizontal 2-stack (1-stream zoom or 2-stream)
  - triptych (widescreen W > H): 3 equal columns (1-stream 1.0x+zoom flanks or 2-stream hflip bookend)
  - side2    (widescreen W > H): 1/3 accent (1 or comma-separated clips) + 2/3 uncut anchor

Examples:
  make_split_clip.py --layout stack2 --top face.mp4 --bottom-zoom 1.6 out_stack.mp4
  make_split_clip.py --layout stack2 --top face.mp4 --bottom body.mp4 --split-ratio 0.45 out_stack.mp4
  make_split_clip.py --layout triptych --center hero.mp4 --flank-zoom 1.7 out_tri.mp4
  make_split_clip.py --layout triptych --center pov.mp4 --flank curve.mp4 out_tri.mp4
  make_split_clip.py --layout side2 --anchor hero.mp4 --accent a1.mp4,a2.mp4 --accent-side left out_side.mp4
"""
import argparse
from fractions import Fraction
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True


def require_bin(name):
    if shutil.which(name) is None:
        sys.exit(f"Error: '{name}' not found in PATH.")


def even(x):
    return max(2, int(round(x)) & ~1)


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
    }


def panel_vf(pw, ph, fps_str, zoom=1.0, cx=0.5, cy=0.5, pad_tail=True):
    """Build exact borderless fill-crop filter chain for a (pw, ph) panel.
    cx, cy are true normalized crop-center coordinates (0..1 of scaled panel source),
    clamped inside [0, iw-pw] x [0, ih-ph] — matching render_clip.py's coordinate system.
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


def render_panel_qa(video_path, qa_path, layout, layout_desc, duration, fps_float, split_ratio=None, top_cy=None, bottom_cy=None):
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

        for idx, (fp, ts, frac) in enumerate(frame_paths):
            col = idx % cols
            row = idx // cols
            x = pad + col * (tile_w + gap)
            y = banner_h + pad + row * (tile_h + gap)
            with Image.open(fp) as im:
                resized = im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
                sheet.paste(resized, (x, y))

            # Draw subtle panel seam & top-10% head-slice guides for each panel
            if layout == "stack2" and split_ratio is not None:
                seam_y = y + int(round(tile_h * split_ratio))
                draw.line([(x, seam_y), (x + tile_w, seam_y)], fill=(0, 225, 255), width=1)
                for p_top, p_h in [(y, seam_y - y), (seam_y, (y + tile_h) - seam_y)]:
                    hy = p_top + int(round(p_h * 0.10))
                    cur = x
                    while cur < x + tile_w:
                        draw.line([(cur, hy), (min(x + tile_w, cur + 7), hy)], fill=(255, 115, 95), width=1)
                        cur += 13

            lbl = f"F{idx + 1:02d} ({int(round(frac * 100))}%) {ts:.2f}s"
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


def main():
    ap = argparse.ArgumentParser(
        description="Pre-render a canvas-native borderless multi-panel split clip (stack2, triptych, side2)."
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

    # stack2 options (portrait W <= H)
    ap.add_argument("--top", default=None, help="[stack2] Primary top clip (also source for 1-stream bottom zoom)")
    ap.add_argument("--bottom", default=None, help="[stack2] Optional second clip for bottom panel")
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
        "--panel-qa",
        default=None,
        help="Optional path (.jpg) to render a 6-frame 3x2 Panel QA sheet verifying unclipped heads & clean framing in every panel",
    )

    # triptych options (widescreen W > H)
    ap.add_argument("--center", default=None, help="[triptych] Center column clip")
    ap.add_argument("--flank", default=None, help="[triptych] Optional second clip for mirrored left/right flanks")
    ap.add_argument("--center-in", type=float, default=0.0, help="[triptych] Start offset for --center (s)")
    ap.add_argument("--flank-in", type=float, default=0.0, help="[triptych] Start offset for --flank (s)")
    ap.add_argument("--flank-zoom", type=float, default=None, help="[triptych] Flank zoom (default: 1.7 for 1-stream, 1.0 for 2-stream)")
    ap.add_argument("--center-cy", type=float, default=0.45, help="[triptych] Center vertical crop bias 0..1 (default: 0.45)")
    ap.add_argument("--flank-cy", type=float, default=0.55, help="[triptych] Flank vertical crop bias 0..1 (default: 0.55)")

    # side2 options (widescreen W > H)
    ap.add_argument("--anchor", default=None, help="[side2] Continuous uncut 2/3 anchor clip")
    ap.add_argument("--accent", default=None, help="[side2] 1/3 accent clip or comma-separated list of clips")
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

    cmd_inputs = {"args": [], "count": 0}
    fg = []

    if args.layout == "stack2":
        if not args.top:
            sys.exit("Error: --layout stack2 requires --top <clip>.")
        if not (0.25 <= args.split_ratio <= 0.75):
            sys.exit("Error: --split-ratio must be between 0.25 and 0.75.")
        top_info = probe_video(args.top)
        target_dur = args.duration if args.duration is not None else max(0.1, top_info["duration"] - args.top_in)
        top_h = max(2, min(H - 2, even(H * args.split_ratio)))
        bot_h = H - top_h
        i_top = add_input(cmd_inputs, args.top, in_sec=args.top_in)

        if args.bottom:
            bot_info = probe_video(args.bottom)
            bzoom = args.bottom_zoom if args.bottom_zoom is not None else 1.0
            loop_bot = (args.bottom_in == 0.0) and (bot_info["duration"] < target_dur - 0.2)
            i_bot = add_input(cmd_inputs, args.bottom, in_sec=args.bottom_in, loop=loop_bot)
            fg.append(f"[{i_top}:v]{panel_vf(W, top_h, fps_str, 1.0, 0.5, args.top_cy)}[top]")
            fg.append(f"[{i_bot}:v]{panel_vf(W, bot_h, fps_str, bzoom, 0.5, args.bottom_cy)}[bot]")
        else:
            bzoom = args.bottom_zoom if args.bottom_zoom is not None else 1.5
            fg.append(f"[{i_top}:v]split=2[s_top][s_bot]")
            fg.append(f"[s_top]{panel_vf(W, top_h, fps_str, 1.0, 0.5, args.top_cy)}[top]")
            fg.append(f"[s_bot]{panel_vf(W, bot_h, fps_str, bzoom, 0.5, args.bottom_cy)}[bot]")
        fg.append("[top][bot]vstack=inputs=2,setsar=1,format=yuv420p[outv]")
        layout_desc = f"stack2 ({W}x{top_h} top + {W}x{bot_h} bottom, 0px border)"

    elif args.layout == "triptych":
        if not args.center:
            sys.exit("Error: --layout triptych requires --center <clip>.")
        center_info = probe_video(args.center)
        target_dur = args.duration if args.duration is not None else max(0.1, center_info["duration"] - args.center_in)
        flank_w = even(W / 3.0)
        center_w = W - 2 * flank_w
        i_ctr = add_input(cmd_inputs, args.center, in_sec=args.center_in)

        if args.flank:
            flank_info = probe_video(args.flank)
            fzoom = args.flank_zoom if args.flank_zoom is not None else 1.0
            loop_flk = (args.flank_in == 0.0) and (flank_info["duration"] < target_dur - 0.2)
            i_flk = add_input(cmd_inputs, args.flank, in_sec=args.flank_in, loop=loop_flk)
            fg.append(f"[{i_ctr}:v]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")
            fg.append(f"[{i_flk}:v]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)},split=2[fl_l][fl_raw]")
        else:
            fzoom = args.flank_zoom if args.flank_zoom is not None else 1.7
            fg.append(f"[{i_ctr}:v]split=2[s_mid][s_flk]")
            fg.append(f"[s_mid]{panel_vf(center_w, H, fps_str, 1.0, 0.5, args.center_cy)}[mid]")
            fg.append(f"[s_flk]{panel_vf(flank_w, H, fps_str, fzoom, 0.5, args.flank_cy)},split=2[fl_l][fl_raw]")
        fg.append("[fl_raw]hflip[fl_r]")
        fg.append("[fl_l][mid][fl_r]hstack=inputs=3,setsar=1,format=yuv420p[outv]")
        layout_desc = f"triptych ({flank_w}|{center_w}|{flank_w}x{H}, flank_zoom={fzoom:.2f}x, hflip bookend)"

    else:  # side2
        if not args.anchor or not args.accent:
            sys.exit("Error: --layout side2 requires both --anchor <clip> and --accent <clip[,clip2,...]>.")
        anchor_info = probe_video(args.anchor)
        target_dur = args.duration if args.duration is not None else max(0.1, anchor_info["duration"] - args.anchor_in)
        accent_paths = [p.strip() for p in args.accent.split(",") if p.strip()]
        if not accent_paths:
            sys.exit("Error: --accent must list at least one clip path.")
        accent_infos = [probe_video(p) for p in accent_paths]
        accent_w = even(W / 3.0)
        anchor_w = W - accent_w

        i_anc = add_input(cmd_inputs, args.anchor, in_sec=args.anchor_in)
        fg.append(f"[{i_anc}:v]{panel_vf(anchor_w, H, fps_str, 1.0, 0.5, args.anchor_cy)}[anc]")

        if len(accent_paths) == 1:
            loop_acc = accent_infos[0]["duration"] < (target_dur - 0.2)
            i_acc = add_input(cmd_inputs, accent_paths[0], loop=loop_acc)
            fg.append(f"[{i_acc}:v]{panel_vf(accent_w, H, fps_str, 1.0, 0.5, args.accent_cy)}[acc]")
        else:
            # Repeat accent sequence cleanly until cumulative duration covers anchor duration
            cycle_dur = sum(max(0.05, info["duration"]) for info in accent_infos)
            expanded = list(accent_paths)
            cum = cycle_dur
            while cum < target_dur + 0.1 and len(expanded) < 24:
                expanded.extend(accent_paths)
                cum += cycle_dur
            acc_labels = []
            for k, p in enumerate(expanded):
                idx = add_input(cmd_inputs, p)
                lbl = f"a{k}"
                fg.append(f"[{idx}:v]{panel_vf(accent_w, H, fps_str, 1.0, 0.5, args.accent_cy, pad_tail=False)}[{lbl}]")
                acc_labels.append(f"[{lbl}]")
            fg.append(
                f"{''.join(acc_labels)}concat=n={len(acc_labels)}:v=1:a=0,"
                f"tpad=stop_mode=clone:stop_duration=0.25,setpts=PTS-STARTPTS[acc]"
            )

        pair = "[acc][anc]" if args.accent_side == "left" else "[anc][acc]"
        fg.append(f"{pair}hstack=inputs=2,setsar=1,format=yuv420p[outv]")
        layout_desc = f"side2 ({accent_w}px {args.accent_side} accent [{len(accent_paths)} clip(s)] + {anchor_w}px anchor)"

    if target_dur <= 0:
        sys.exit("Error: computed duration must be > 0.")
    n_frames = max(1, int(round(target_dur * fps_float)))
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
        )


if __name__ == "__main__":
    main()
