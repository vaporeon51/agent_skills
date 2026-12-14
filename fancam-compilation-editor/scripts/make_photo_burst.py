#!/usr/bin/env python3
"""
Zero-Jitter Still-Image & Staccato Pre-Beat Burst Pre-Renderer.

Uses Pillow true floating-point sub-pixel `box` resampling piped directly into
ffmpeg (`rgb24 -> yuv420p bt709 CFR 60000/1001`) so smooth 1.00->1.08 zoom/pan
has zero integer-pixel snapping jitter and zero unintended black frames.

Modes:
  1. Single Still Mode (--still <img.jpg|png> OR --from-video <vid.mp4> --at-sec <sec>)
  2. Staccato / 1-1-2 Burst Mode (--spec <burst.json>) with pre-beat anticipation
     slides/whips that begin transition_ms BEFORE the beat and SLAM dead-on beat!

Examples:
  make_photo_burst.py --still portrait.jpg --dur 1.0 --zoom 1.00:1.08 --flash -o still.mp4
  make_photo_burst.py --from-video clip.mp4 --at-sec 42.5 --dur 0.5 --zoom 1.00:1.06 --flash -o freeze.mp4
  make_photo_burst.py --spec burst_112.json --panel-qa qa.jpg -o burst.mp4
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
import numpy as np
from PIL import Image, ImageDraw, ImageFont

STILL_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
VALID_TRANSITIONS = {
    "cut",
    "slide_left",
    "slide_right",
    "slide_up",
    "slide_down",
    "whip_left",
    "whip_right",
    "whip_up",
    "whip_down",
}


def require_bin(name):
    if shutil.which(name) is None:
        sys.exit(f"Error: '{name}' not found in PATH.")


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


def parse_zoom(val, default=(1.0, 1.08)):
    if val is None:
        return default
    if isinstance(val, (int, float)):
        z = max(1.0, float(val))
        return (z, z)
    if isinstance(val, (list, tuple)) and len(val) == 2:
        return (max(1.0, float(val[0])), max(1.0, float(val[1])))
    s = str(val).strip()
    if ":" in s:
        a, b = s.split(":", 1)
        return (max(1.0, float(a)), max(1.0, float(b)))
    z = max(1.0, float(s))
    return (z, z)


def parse_pan(val, default=((0.0, 0.0), (0.0, 0.0))):
    if val is None:
        return default
    if isinstance(val, (list, tuple)) and len(val) == 2:
        p0, p1 = val
        return ((float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1])))
    s = str(val).strip()
    if ":" in s:
        a, b = s.split(":", 1)
        x0, y0 = map(float, a.split(",", 1))
        x1, y1 = map(float, b.split(",", 1))
        return ((x0, y0), (x1, y1))
    x0, y0 = map(float, s.split(",", 1))
    return ((x0, y0), (x0, y0))


def get_resampling(name):
    key = str(name).lower().strip()
    if key == "bilinear":
        return Image.Resampling.BILINEAR
    if key == "lanczos":
        return Image.Resampling.LANCZOS
    return Image.Resampling.BICUBIC


def extract_frame_from_video(video_path, at_sec, tmp_dir, tag="frame"):
    if not os.path.exists(video_path):
        sys.exit(f"Error: source video not found: {video_path}")
    out_png = os.path.join(tmp_dir, f"{tag}.png")
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{max(0.0, float(at_sec)):.4f}",
        "-i", video_path,
        "-frames:v", "1",
        out_png,
    ]
    subprocess.run(cmd, check=True)
    if not os.path.exists(out_png) or os.path.getsize(out_png) == 0:
        sys.exit(f"Error: failed to extract frame at {at_sec}s from {video_path}")
    return out_png


def make_flash_luts(n_flash=3, peak_bright=0.22, peak_gamma=0.16):
    """Precompute airy studio shutter-bloom uint8 LUTs (never clips into harsh strobe)."""
    x = np.arange(256, dtype=np.float64) / 255.0
    luts = []
    for df in range(n_flash):
        w = 1.0 - (df / float(n_flash))
        gamma = 1.0 + peak_gamma * w
        bright = peak_bright * w
        y = np.power(x, 1.0 / gamma) + bright
        luts.append(np.clip(np.round(y * 255.0), 0, 255).astype(np.uint8))
    return luts


def render_still_frame(im, w, h, p, zoom_pair, pan_pair, cx=0.5, cy=0.5, resampling=Image.Resampling.BICUBIC):
    """Render one sub-pixel float-box cropped/zoomed RGB numpy frame (H, W, 3) uint8."""
    iw, ih = im.size
    target_ar = w / float(h)
    src_ar = iw / float(ih)
    if src_ar > target_ar:
        base_h = float(ih)
        base_w = base_h * target_ar
    else:
        base_w = float(iw)
        base_h = base_w / target_ar

    p_clamped = max(0.0, min(1.0, float(p)))
    ease = 1.0 - (1.0 - p_clamped) ** 3  # cubic ease-out

    z0, z1 = zoom_pair
    z = max(1.0, z0 + (z1 - z0) * ease)
    bw = base_w / z
    bh = base_h / z

    (px0, py0), (px1, py1) = pan_pair
    dx = (px0 + (px1 - px0) * ease) * base_w
    dy = (py0 + (py1 - py0) * ease) * base_h

    center_x = iw * float(cx) + dx
    center_y = ih * float(cy) + dy

    # Clamp sub-pixel float box cleanly inside [0, iw] x [0, ih] so zero black borders appear
    half_w = bw * 0.5
    half_h = bh * 0.5
    center_x = max(half_w, min(iw - half_w, center_x))
    center_y = max(half_h, min(ih - half_h, center_y))

    box = (center_x - half_w, center_y - half_h, center_x + half_w, center_y + half_h)
    frame_im = im.resize((w, h), resampling, box=box)
    return np.asarray(frame_im, dtype=np.uint8)


def decode_video_frames(video_path, w, h, fps_str, in_sec, n_frames, preroll_frames=0, cx=0.5, cy=0.5):
    """
    Decode exact RGB24 frames for a short burst video item.
    Pre-rolls `preroll_frames` before `in_sec` so frame `in_sec` lands dead-on beat!
    """
    if not os.path.exists(video_path):
        sys.exit(f"Error: video clip not found: {video_path}")
    fps_f = float(parse_fps(fps_str))
    preroll_sec = preroll_frames / fps_f
    actual_in = max(0.0, float(in_sec) - preroll_sec)
    hold_head = max(0, int(round((preroll_sec - (float(in_sec) - actual_in)) * fps_f)))
    decode_n = max(1, (n_frames + preroll_frames) - hold_head)

    vf = (
        f"setpts=PTS-STARTPTS,"
        f"tpad=stop_mode=clone:stop_duration=0.5,"
        f"fps={fps_str}:round=near,"
        f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={w}:{h}:'clip(iw*{cx:.4f}-{w}/2,0,iw-{w})':'clip(ih*{cy:.4f}-{h}/2,0,ih-{h})',"
        f"setsar=1"
    )
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", f"{actual_in:.4f}",
        "-i", video_path,
        "-vf", vf,
        "-frames:v", str(decode_n),
        "-an",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
    ]
    raw = subprocess.check_output(cmd)
    frame_bytes = w * h * 3
    got = len(raw) // frame_bytes
    if got <= 0:
        sys.exit(f"Error: decoded 0 frames from video item: {video_path}")
    arr = np.frombuffer(raw[: got * frame_bytes], dtype=np.uint8).reshape(got, h, w, 3)

    frames = []
    if hold_head > 0:
        for _ in range(hold_head):
            frames.append(arr[0])
    for i in range(got):
        frames.append(arr[i])
    total_need = n_frames + preroll_frames
    while len(frames) < total_need:
        frames.append(frames[-1])
    return frames[:total_need]


def directional_blur(arr, axis, radius):
    """Fast continuous edge-clamped 1D directional motion blur via cumsum box filter (zero ghosting)."""
    r = int(radius)
    if r <= 1:
        return arr
    k = 2 * r + 1
    if axis == 1:
        padded = np.pad(arr, ((0, 0), (r, r), (0, 0)), mode="edge").astype(np.uint32)
        cs = np.empty((padded.shape[0], padded.shape[1] + 1, 3), dtype=np.uint32)
        cs[:, 0, :] = 0
        np.cumsum(padded, axis=1, out=cs[:, 1:, :])
        out = (cs[:, k:, :] - cs[:, :-k, :]) // k
    else:
        padded = np.pad(arr, ((r, r), (0, 0), (0, 0)), mode="edge").astype(np.uint32)
        cs = np.empty((padded.shape[0] + 1, padded.shape[1], 3), dtype=np.uint32)
        cs[0, :, :] = 0
        np.cumsum(padded, axis=0, out=cs[1:, :, :])
        out = (cs[k:, :, :] - cs[:-k, :, :]) // k
    return out.astype(np.uint8)


def composite_transition(prev_fr, next_fr, kind, u):
    """
    Composite outgoing `prev_fr` and incoming `next_fr` with zero black gap.
    u in (0, 1) increases toward 1.0 as we approach the exact beat frame.
    """
    h, w, _ = prev_fr.shape
    is_whip = kind.startswith("whip_")
    direction = kind.split("_", 1)[1]

    if is_whip:
        u_w = u ** 1.35
        ease = 0.5 - 0.5 * math.cos(math.pi * u_w)
        # Velocity peak near center/late whip for authentic directional streak
        vel = math.sin(math.pi * u_w)
    else:
        ease = u * u * (3.0 - 2.0 * u)
        vel = 0.0

    out = np.empty_like(prev_fr)
    if direction == "left":
        shift = max(1, min(w - 1, int(round(w * ease))))
        out[:, : w - shift, :] = prev_fr[:, shift:, :]
        out[:, w - shift :, :] = next_fr[:, :shift, :]
        if is_whip:
            out = directional_blur(out, axis=1, radius=max(2, int(round(w * 0.032 * vel))))
    elif direction == "right":
        shift = max(1, min(w - 1, int(round(w * ease))))
        out[:, :shift, :] = next_fr[:, w - shift :, :]
        out[:, shift:, :] = prev_fr[:, : w - shift, :]
        if is_whip:
            out = directional_blur(out, axis=1, radius=max(2, int(round(w * 0.032 * vel))))
    elif direction == "up":
        shift = max(1, min(h - 1, int(round(h * ease))))
        out[: h - shift, :, :] = prev_fr[shift:, :, :]
        out[h - shift :, :, :] = next_fr[:shift, :, :]
        if is_whip:
            out = directional_blur(out, axis=0, radius=max(2, int(round(h * 0.032 * vel))))
    elif direction == "down":
        shift = max(1, min(h - 1, int(round(h * ease))))
        out[:shift, :, :] = next_fr[h - shift :, :, :]
        out[shift:, :, :] = prev_fr[: h - shift, :, :]
        if is_whip:
            out = directional_blur(out, axis=0, radius=max(2, int(round(h * 0.032 * vel))))
    else:
        return next_fr
    return out


def probe_video(path):
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,nb_frames,duration,pix_fmt,color_space",
        "-show_entries", "format=duration,size",
        "-of", "json", path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    s = data["streams"][0]
    fmt = data.get("format", {})
    return {
        "width": int(s["width"]),
        "height": int(s["height"]),
        "nb_frames": int(s.get("nb_frames") or 0),
        "duration": float(s.get("duration") or fmt.get("duration") or 0.0),
        "pix_fmt": s.get("pix_fmt", ""),
        "color_space": s.get("color_space", ""),
        "size_bytes": int(fmt.get("size") or os.path.getsize(path)),
    }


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


def render_burst_qa(video_path, qa_path, title_desc, total_frames, fps_float, sample_specs):
    """Render a crisp 3x2 (or 3x3) QA contact sheet at key beat/transition frames."""
    tmp = tempfile.mkdtemp(prefix="burst_qa_")
    try:
        tiles = []
        for idx, (frame_idx, tag) in enumerate(sample_specs):
            fi = max(0, min(total_frames - 1, int(frame_idx)))
            ts = fi / fps_float
            out_jpg = os.path.join(tmp, f"q_{idx:02d}.jpg")
            cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{ts:.4f}", "-i", video_path,
                "-frames:v", "1", "-q:v", "2", out_jpg,
            ]
            res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if res.returncode == 0 and os.path.exists(out_jpg) and os.path.getsize(out_jpg) > 0:
                tiles.append((out_jpg, fi, ts, tag))
        if not tiles:
            sys.stderr.write("Warning: --panel-qa extracted 0 frames.\n")
            return

        with Image.open(tiles[0][0]) as sample:
            sw, sh = sample.size
        tile_w = 460 if sh >= sw else 560
        tile_h = max(160, int(round(sh * (tile_w / float(sw)))))

        cols = 3
        rows = max(1, math.ceil(len(tiles) / float(cols)))
        pad = 10
        gap = 8
        banner_h = 46
        sheet_w = pad * 2 + cols * tile_w + (cols - 1) * gap
        sheet_h = banner_h + pad * 2 + rows * tile_h + (rows - 1) * gap

        sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 16, 20))
        draw = ImageDraw.Draw(sheet)
        font_b = load_font(14)
        font_l = load_font(13)

        draw.rectangle([0, 0, sheet_w, banner_h], fill=(24, 28, 36))
        draw.line([(0, banner_h - 1), (sheet_w, banner_h - 1)], fill=(60, 68, 84), width=1)
        dur = total_frames / fps_float
        banner = f"PHOTO BURST QA  |  {os.path.basename(video_path)}  |  {title_desc}  |  {total_frames}f ({dur:.2f}s @{fps_float:.2f}fps)"
        draw.text((pad, 14), banner, fill=(238, 242, 248), font=font_b)

        for idx, (fp, fi, ts, tag) in enumerate(tiles):
            col = idx % cols
            row = idx // cols
            x = pad + col * (tile_w + gap)
            y = banner_h + pad + row * (tile_h + gap)
            with Image.open(fp) as im:
                sheet.paste(im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS), (x, y))
            lbl = f"f{fi:03d} ({ts:.2f}s) {tag}"
            lb = draw.textbbox((0, 0), lbl, font=font_l)
            draw.rectangle([x + 4, y + 4, x + 12 + (lb[2] - lb[0]), y + 10 + (lb[3] - lb[1])], fill=(0, 0, 0))
            draw.text((x + 8, y + 6), lbl, fill=(255, 235, 65), font=font_l)

        out_dir = os.path.dirname(os.path.abspath(qa_path))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        sheet.save(qa_path, quality=92)
        print(f"Wrote Burst QA sheet: {qa_path} ({sheet.size[0]}x{sheet.size[1]}, {len(tiles)} frames)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def open_ffmpeg_encoder(out_path, w, h, fps_str, total_frames, crf=18, maxrate="14M", bufsize="28M"):
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", fps_str, "-i", "-",
        "-vf", "setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-frames:v", str(total_frames),
        "-an",
        "-c:v", "libx264", "-preset", "slow", "-crf", str(crf),
        "-maxrate", maxrate, "-bufsize", bufsize,
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-r", fps_str,
        "-video_track_timescale", "60000",
        "-movflags", "+faststart",
        out_path,
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE)


def run_single_still(args, out_path, w, h, fps_str, fps_float, resampling, tmp_dir):
    if args.from_video:
        still_path = extract_frame_from_video(args.from_video, args.at_sec, tmp_dir, tag="still_peak")
    else:
        still_path = args.still
        if not os.path.exists(still_path):
            sys.exit(f"Error: still image not found: {still_path}")

    dur = float(args.dur)
    if dur <= 0:
        sys.exit("Error: --dur must be > 0.")
    n_frames = max(1, int(round(dur * fps_float)))
    zoom_pair = parse_zoom(args.zoom, default=(1.0, 1.08))
    pan_pair = parse_pan(args.pan, default=((0.0, 0.0), (0.0, 0.0)))
    flash_luts = make_flash_luts(3) if args.flash else []

    im = Image.open(still_path).convert("RGB")
    proc = open_ffmpeg_encoder(out_path, w, h, fps_str, n_frames, args.crf, args.maxrate, args.bufsize)
    try:
        for fi in range(n_frames):
            p = fi / float(max(1, n_frames - 1))
            arr = render_still_frame(im, w, h, p, zoom_pair, pan_pair, cx=args.cx, cy=args.cy, resampling=resampling)
            if flash_luts and fi < len(flash_luts):
                arr = flash_luts[fi][arr]
            proc.stdin.write(arr.tobytes())
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            sys.exit(f"Error: ffmpeg exited with code {ret}")
    finally:
        im.close()

    desc = f"single still zoom={zoom_pair[0]:.2f}->{zoom_pair[1]:.2f}" + (" +flash" if args.flash else "")
    sample_specs = [
        (0, "start" + ("+flash" if args.flash else "")),
        (min(2, n_frames - 1), "early"),
        (int(round(0.25 * (n_frames - 1))), "25%"),
        (int(round(0.50 * (n_frames - 1))), "50%"),
        (int(round(0.75 * (n_frames - 1))), "75%"),
        (max(0, n_frames - 1), "end"),
    ]
    return n_frames, desc, sample_specs


def load_burst_spec(spec_path):
    if not os.path.exists(spec_path):
        sys.exit(f"Error: spec file not found: {spec_path}")
    with open(spec_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    items = data.get("items") if isinstance(data, dict) else data
    if not isinstance(items, list) or not items:
        sys.exit("Error: burst spec must be a non-empty JSON list (or {\"items\": [...]}).")
    return items


def run_burst_spec(args, out_path, w, h, fps_str, fps_float, resampling, tmp_dir):
    raw_items = load_burst_spec(args.spec)
    spec_dir = os.path.dirname(os.path.abspath(args.spec))
    flash_luts = make_flash_luts(3)

    # Resolve cumulative frame boundaries so every item lands dead-on its exact beat!
    cum_t = 0.0
    boundaries = [0]
    items = []
    for idx, raw in enumerate(raw_items):
        dur = float(raw.get("dur", 0.0))
        if dur <= 0:
            sys.exit(f"Error: burst item #{idx} must have dur > 0.")
        cum_t += dur
        b_next = int(round(cum_t * fps_float))
        if b_next <= boundaries[-1]:
            b_next = boundaries[-1] + 1
        boundaries.append(b_next)

        path = raw.get("path")
        from_video = raw.get("from_video")
        if path and not os.path.isabs(path) and not os.path.exists(path):
            cand = os.path.join(spec_dir, path)
            if os.path.exists(cand):
                path = cand
        if from_video and not os.path.isabs(from_video) and not os.path.exists(from_video):
            cand = os.path.join(spec_dir, from_video)
            if os.path.exists(cand):
                from_video = cand

        itype = str(raw.get("type", "")).lower().strip()
        if not itype:
            if from_video:
                itype = "still"
            elif path and os.path.splitext(path)[1].lower() in STILL_EXTS:
                itype = "still"
            else:
                itype = "video"
        if itype not in ("still", "video"):
            sys.exit(f"Error: burst item #{idx} invalid type '{itype}' (expected 'still' or 'video').")

        trans_in = str(raw.get("transition_in", "cut")).lower().strip()
        if trans_in not in VALID_TRANSITIONS:
            sys.exit(f"Error: burst item #{idx} invalid transition_in '{trans_in}'.")
        trans_ms = float(raw.get("transition_ms", 133.0))

        items.append({
            "idx": idx,
            "type": itype,
            "path": path,
            "from_video": from_video,
            "at_sec": float(raw.get("at_sec", raw.get("in_sec", 0.0))),
            "in_sec": float(raw.get("in_sec", 0.0)),
            "dur": dur,
            "zoom": parse_zoom(raw.get("zoom"), default=(1.0, 1.06) if itype == "still" else (1.0, 1.0)),
            "pan": parse_pan(raw.get("pan"), default=((0.0, 0.0), (0.0, 0.0))),
            "cx": float(raw.get("cx", 0.5)),
            "cy": float(raw.get("cy", 0.5)),
            "flash": bool(raw.get("flash", False)),
            "transition_in": trans_in if idx > 0 else "cut",
            "transition_ms": trans_ms,
            "start_f": boundaries[idx],
            "end_f": boundaries[idx + 1],
            "n_frames": boundaries[idx + 1] - boundaries[idx],
        })

    total_frames = boundaries[-1]

    # Compute exact pre-beat transition frame counts K_i (starts K_i frames BEFORE beat B_i, slams dead-on B_i)
    for idx, it in enumerate(items):
        if idx == 0 or it["transition_in"] == "cut" or it["transition_ms"] <= 0:
            it["k_pre"] = 0
        else:
            prev_n = items[idx - 1]["n_frames"]
            k = int(round((it["transition_ms"] / 1000.0) * fps_float))
            it["k_pre"] = max(1, min(k, max(1, prev_n - 1))) if prev_n >= 2 else 0

    # Prepare media handles (PIL images for stills; pre-decoded frame buffers for video items)
    opened_images = []
    for it in items:
        if it["type"] == "still":
            if it["from_video"]:
                still_p = extract_frame_from_video(it["from_video"], it["at_sec"], tmp_dir, tag=f"item_{it['idx']}")
            else:
                still_p = it["path"]
                if not still_p or not os.path.exists(still_p):
                    sys.exit(f"Error: burst item #{it['idx']} still path not found: {still_p}")
            im = Image.open(still_p).convert("RGB")
            opened_images.append(im)
            it["im"] = im
        else:
            if not it["path"] or not os.path.exists(it["path"]):
                sys.exit(f"Error: burst item #{it['idx']} video path not found: {it['path']}")
            it["vid_frames"] = decode_video_frames(
                it["path"],
                w,
                h,
                fps_str,
                in_sec=it["in_sec"],
                n_frames=it["n_frames"],
                preroll_frames=it["k_pre"],
                cx=it["cx"],
                cy=it["cy"],
            )

    def get_item_frame(it, rel_f):
        """Return RGB uint8 frame for item `it` at frame offset `rel_f` relative to its beat start (may be negative during pre-beat anticipation)."""
        if it["type"] == "still":
            p = max(0.0, rel_f) / float(max(1, it["n_frames"] - 1))
            return render_still_frame(
                it["im"], w, h, p, it["zoom"], it["pan"], cx=it["cx"], cy=it["cy"], resampling=resampling
            )
        idx_v = rel_f + it["k_pre"]
        idx_v = max(0, min(len(it["vid_frames"]) - 1, idx_v))
        return it["vid_frames"][idx_v]

    proc = open_ffmpeg_encoder(out_path, w, h, fps_str, total_frames, args.crf, args.maxrate, args.bufsize)
    try:
        cur_idx = 0
        for f in range(total_frames):
            while cur_idx + 1 < len(items) and f >= items[cur_idx + 1]["start_f"]:
                cur_idx += 1
            cur_it = items[cur_idx]
            nxt_it = items[cur_idx + 1] if (cur_idx + 1) < len(items) else None

            if nxt_it is not None and nxt_it["k_pre"] > 0 and f >= (nxt_it["start_f"] - nxt_it["k_pre"]):
                # Pre-beat anticipation window: transition starts k_pre frames BEFORE nxt_it's beat and slams ON beat!
                j = f - (nxt_it["start_f"] - nxt_it["k_pre"])
                u = (j + 1) / float(nxt_it["k_pre"] + 1)
                prev_fr = get_item_frame(cur_it, f - cur_it["start_f"])
                next_fr = get_item_frame(nxt_it, f - nxt_it["start_f"])
                arr = composite_transition(prev_fr, next_fr, nxt_it["transition_in"], u)
            else:
                rel = f - cur_it["start_f"]
                arr = get_item_frame(cur_it, rel)
                if cur_it["flash"] and 0 <= rel < len(flash_luts):
                    arr = flash_luts[rel][arr]

            proc.stdin.write(arr.tobytes())

        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            sys.exit(f"Error: ffmpeg exited with code {ret}")
    finally:
        for im in opened_images:
            im.close()

    # Build informative QA sample frames capturing both pre-beat motion and dead-on-beat landings
    qa_samples = []
    for it in items:
        if it["k_pre"] > 0:
            mid_tr = it["start_f"] - max(1, it["k_pre"] // 2)
            qa_samples.append((mid_tr, f"pre->{it['idx']} {it['transition_in']}"))
        qa_samples.append((it["start_f"], f"beat#{it['idx']} {it['type']}" + ("+fl" if it["flash"] else "")))
    if len(qa_samples) < 6:
        qa_samples.append((max(0, total_frames - 2), "tail"))
    # Keep at most 9 crisp tiles (3x3), deduplicating close frames while preserving order
    seen = set()
    uniq_samples = []
    for fi, tag in qa_samples:
        if fi not in seen:
            seen.add(fi)
            uniq_samples.append((fi, tag))
    uniq_samples = uniq_samples[:9]

    desc = f"burst {len(items)} items ({'+'.join(it['type'][0].upper() for it in items)})"
    return total_frames, desc, uniq_samples


def main():
    ap = argparse.ArgumentParser(
        description="Render jitter-free sub-pixel still zooms or staccato pre-beat bursts (1-1-2) to uniform CFR MP4."
    )
    ap.add_argument("--still", default=None, help="[Single mode] Input still image (.jpg/.png/.webp)")
    ap.add_argument("--from-video", default=None, help="[Single mode] Extract peak frame from video instead of --still")
    ap.add_argument("--at-sec", type=float, default=0.0, help="[Single mode] Timestamp in seconds for --from-video (default: 0.0)")
    ap.add_argument("--dur", type=float, default=1.0, help="[Single mode] Duration in seconds (default: 1.0)")
    ap.add_argument("--zoom", default="1.00:1.08", help="[Single mode] Cubic ease-out zoom z0:z1 (default: 1.00:1.08)")
    ap.add_argument("--pan", default="0,0:0,0", help="[Single mode] Normalized pan dx0,dy0:dx1,dy1 (default: 0,0:0,0)")
    ap.add_argument("--cx", type=float, default=0.5, help="[Single mode] Normalized horizontal anchor 0..1 (default: 0.5)")
    ap.add_argument("--cy", type=float, default=0.5, help="[Single mode] Normalized vertical anchor 0..1 (default: 0.5)")
    ap.add_argument("--flash", action="store_true", help="[Single mode] Add 3-frame airy shutter bloom on entry")

    ap.add_argument("--spec", default=None, help="[Burst mode] JSON spec list of still/video items with pre-beat transitions")

    ap.add_argument("--width", type=int, default=1080, help="Output width (default: 1080)")
    ap.add_argument("--height", type=int, default=1440, help="Output height (default: 1440)")
    ap.add_argument("--fps", default="60000/1001", help="Exact CFR (default: 60000/1001)")
    ap.add_argument("--resample", choices=["bicubic", "bilinear", "lanczos"], default="bicubic", help="Pillow resampling filter (default: bicubic)")
    ap.add_argument("--crf", type=int, default=18, help="x264 CRF (default: 18)")
    ap.add_argument("--maxrate", default="14M", help="x264 maxrate (default: 14M)")
    ap.add_argument("--bufsize", default="28M", help="x264 bufsize (default: 28M)")
    ap.add_argument("--panel-qa", default=None, help="Optional path (.jpg) to render a QA contact sheet")
    ap.add_argument("-o", "--out", default=None, help="Output .mp4 path")
    ap.add_argument("output", nargs="?", default=None, help="Optional positional output .mp4 path")
    args = ap.parse_args()

    out_path = args.out or args.output
    if not out_path:
        sys.exit("Error: specify output path with -o <out.mp4> (or positional argument).")

    if args.width <= 0 or args.height <= 0 or (args.width % 2 != 0) or (args.height % 2 != 0):
        sys.exit("Error: --width and --height must be positive even integers.")

    is_burst = bool(args.spec)
    is_single = bool(args.still or args.from_video)
    if is_burst and is_single:
        sys.exit("Error: use either --spec (burst mode) OR --still/--from-video (single mode), not both.")
    if not is_burst and not is_single:
        sys.exit("Error: specify --spec <burst.json> OR --still <img.jpg> OR --from-video <vid.mp4> --at-sec <sec>.")

    require_bin("ffmpeg")
    require_bin("ffprobe")

    fps_frac = parse_fps(args.fps)
    fps_str = f"{fps_frac.numerator}/{fps_frac.denominator}"
    fps_float = float(fps_frac)
    resampling = get_resampling(args.resample)

    tmp_dir = tempfile.mkdtemp(prefix="photo_burst_")
    try:
        if is_burst:
            n_frames, desc, qa_samples = run_burst_spec(
                args, out_path, args.width, args.height, fps_str, fps_float, resampling, tmp_dir
            )
        else:
            n_frames, desc, qa_samples = run_single_still(
                args, out_path, args.width, args.height, fps_str, fps_float, resampling, tmp_dir
            )
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    info = probe_video(out_path)
    mb = info["size_bytes"] / (1024 * 1024)
    print(
        f"Wrote Burst MP4: {out_path} ({desc} | {info['width']}x{info['height']}, "
        f"{info['nb_frames'] or n_frames}f, {info['pix_fmt']}, {info['color_space'] or 'bt709'}, "
        f"dur={info['duration']:.3f}s, {mb:.2f} MB)"
    )

    if args.panel_qa:
        render_burst_qa(out_path, args.panel_qa, desc, n_frames, fps_float, qa_samples)


if __name__ == "__main__":
    main()
