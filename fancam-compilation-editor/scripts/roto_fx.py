#!/usr/bin/env python3
"""
AI Portrait Rotoscoping VFX Engine (RobustVideoMatting ONNX Runtime).

Features:
- Auto-caches RobustVideoMatting MobileNetV3 ONNX weights into ~/.cache/fancam_models/
  (never inside the skill repository).
- Supports CPUExecutionProvider and CoreMLExecutionProvider with automatic fallback
  and M1/Apple Silicon tuned defaults.
- Spill-free foreground extraction (blending RVM color-decontaminated foreground on
  semi-transparent hair/edge alpha with lossless native pixels in opaque core) +
  frame-0 recurrent state warmup.
- Preserves exact CFR frame rate, yuv420p bt709 color tags, faststart MP4, and audio.
- 3 viral rotoscoping VFX modes:
    1. text-behind   : Bold kinetic Pillow typography + glow cleanly BEHIND performer.
    2. clone-popout  : Beat-hit rotoscoped cutout echo peeling/scaling/fading off performer.
    3. fg-overlay    : Live AI-rotoscoped performer composited over any background/split.
"""

import sys

sys.dont_write_bytecode = True

import argparse
import json
import math
import os
import shutil
import subprocess
import time
import urllib.request


def _require_pkg(import_name, pip_name=None):
    try:
        return __import__(import_name)
    except ImportError:
        pkg = pip_name or import_name
        sys.stderr.write(
            f"Error: Missing required package '{import_name}'.\n"
            f"Install with: pip install {pkg}\n"
        )
        sys.exit(1)


cv2 = _require_pkg("cv2", "opencv-python")
np = _require_pkg("numpy", "numpy")
ort = _require_pkg("onnxruntime", "onnxruntime")
PIL_Image = _require_pkg("PIL.Image", "Pillow")
from PIL import Image, ImageDraw, ImageFilter, ImageFont


MODEL_CACHE_DIR = os.path.join(os.path.expanduser("~"), ".cache", "fancam_models")
RVM_FP32_NAME = "rvm_mobilenetv3_fp32.onnx"
RVM_FP16_NAME = "rvm_mobilenetv3_fp16.onnx"
RVM_FP32_URL = (
    "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/"
    "rvm_mobilenetv3_fp32.onnx"
)
RVM_FP16_URL = (
    "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/"
    "rvm_mobilenetv3_fp16.onnx"
)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Black.ttf",
    "/System/Library/Fonts/Supplemental/Futura.ttc",
    "/System/Library/Fonts/Avenir Next.ttc",
    "/System/Library/Fonts/HelveticaNeue.ttc",
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
]


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


def parse_fps_rational(fps_str):
    if "/" in str(fps_str):
        num, den = map(float, str(fps_str).split("/", 1))
        return num / den if den else 60.0
    return float(fps_str)


def parse_hex_color(hex_str):
    s = hex_str.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        raise ValueError(f"Invalid hex color: {hex_str}")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def probe_video(path):
    require_bin("ffprobe")
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=index,codec_type,width,height,r_frame_rate,avg_frame_rate,duration",
        "-show_entries",
        "format=duration",
        "-of",
        "json",
        path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    v_stream = None
    has_audio = False
    for s in data.get("streams", []):
        if s.get("codec_type") == "video" and v_stream is None:
            v_stream = s
        elif s.get("codec_type") == "audio":
            has_audio = True
    if v_stream is None:
        raise RuntimeError(f"No video stream found in {path}")
    fps_str = v_stream.get("r_frame_rate") or v_stream.get("avg_frame_rate") or "60/1"
    if fps_str == "0/0":
        fps_str = v_stream.get("avg_frame_rate") or "60/1"
    fps = parse_fps_rational(fps_str)
    dur = float(v_stream.get("duration") or data.get("format", {}).get("duration") or 0.0)
    return {
        "width": int(v_stream["width"]),
        "height": int(v_stream["height"]),
        "fps": fps,
        "fps_str": fps_str,
        "duration": dur,
        "has_audio": has_audio,
    }


def ensure_rvm_model(use_fp16=False, timeout=60):
    os.makedirs(MODEL_CACHE_DIR, exist_ok=True)
    name = RVM_FP16_NAME if use_fp16 else RVM_FP32_NAME
    url = RVM_FP16_URL if use_fp16 else RVM_FP32_URL
    dst = os.path.join(MODEL_CACHE_DIR, name)
    if os.path.isfile(dst) and os.path.getsize(dst) > 5_000_000:
        return dst
    tmp = dst + f".part.{os.getpid()}"
    sys.stderr.write(f"[roto_fx] Downloading {name} -> {dst} ...\n")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "fancam-roto-fx/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp, open(tmp, "wb") as f:
            shutil.copyfileobj(resp, f)
        if os.path.getsize(tmp) < 5_000_000:
            raise IOError("Downloaded ONNX file unexpectedly small")
        os.replace(tmp, dst)
        return dst
    except Exception as exc:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
        sys.stderr.write(f"Error: Failed to download {name} from {url}: {exc}\n")
        sys.exit(1)


class RVMEngine:
    """RobustVideoMatting ONNX Runtime inference engine with recurrent state management."""

    def __init__(self, provider="auto", use_fp16=False, downsample_ratio="auto"):
        self.model_path = ensure_rvm_model(use_fp16=use_fp16)
        self.dtype = np.float16 if use_fp16 else np.float32
        self.dsr_setting = downsample_ratio
        self.sess = None
        self.active_provider = "CPUExecutionProvider"
        self._init_session(provider)
        self.reset()

    def _init_session(self, provider):
        avail = ort.get_available_providers()
        opts = ort.SessionOptions()
        opts.log_severity_level = 3
        opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        # On Apple Silicon, CPUExecutionProvider is benchmarked ~18-33% faster AND
        # numerically faithful for RVM's dynamic ConvGRU recurrent states compared to
        # CoreMLExecutionProvider subgraph partitioning. Explicit --provider coreml
        # attempts CoreML first with automatic CPU fallback on unsupported ops.
        if provider == "coreml" and "CoreMLExecutionProvider" in avail:
            order = ["CoreMLExecutionProvider", "CPUExecutionProvider"]
        elif provider == "cpu":
            order = ["CPUExecutionProvider"]
        else:
            # auto
            order = ["CPUExecutionProvider"]

        try:
            self.sess = ort.InferenceSession(self.model_path, sess_options=opts, providers=order)
            self.active_provider = self.sess.get_providers()[0]
        except Exception as exc:
            sys.stderr.write(
                f"[roto_fx] Warning: Provider {order} failed ({exc}); "
                "falling back to CPUExecutionProvider.\n"
            )
            self.sess = ort.InferenceSession(
                self.model_path, sess_options=opts, providers=["CPUExecutionProvider"]
            )
            self.active_provider = "CPUExecutionProvider"

    def reset(self):
        self.rec = [np.zeros([1, 1, 1, 1], dtype=self.dtype) for _ in range(4)]
        self.warmed = False

    def _resolve_dsr(self, h, w):
        if isinstance(self.dsr_setting, (int, float)):
            return float(self.dsr_setting)
        if str(self.dsr_setting).lower() != "auto":
            return float(self.dsr_setting)
        # Keep internal backbone around ~384px max side (0.25 at 1080p+, up to 0.50 at 720p)
        # while the Deep Guided Filter decoder runs at FULL native HxW for razor-sharp hair!
        return round(max(0.25, min(0.50, 384.0 / float(max(h, w)))), 3)

    def _run_once(self, src_nchw, dsr_arr):
        try:
            out = self.sess.run(
                None,
                {
                    "src": src_nchw,
                    "r1i": self.rec[0],
                    "r2i": self.rec[1],
                    "r3i": self.rec[2],
                    "r4i": self.rec[3],
                    "downsample_ratio": dsr_arr,
                },
            )
            return out
        except Exception as exc:
            if self.active_provider != "CPUExecutionProvider":
                sys.stderr.write(
                    f"[roto_fx] Warning: {self.active_provider} runtime error ({exc}); "
                    "re-initializing on CPUExecutionProvider.\n"
                )
                self._init_session("cpu")
                self.reset()
                return self.sess.run(
                    None,
                    {
                        "src": src_nchw,
                        "r1i": self.rec[0],
                        "r2i": self.rec[1],
                        "r3i": self.rec[2],
                        "r4i": self.rec[3],
                        "downsample_ratio": dsr_arr,
                    },
                )
            raise

    def infer(self, rgb_u8):
        """Run RVM on an HxWx3 uint8 RGB frame.

        Returns:
            fgr_clean (H, W, 3) float32 in [0, 1] (spill-free foreground)
            pha       (H, W)    float32 in [0, 1] (cleaned alpha matte)
        """
        h, w = rgb_u8.shape[:2]
        src_f32 = rgb_u8.astype(np.float32) * (1.0 / 255.0)
        src_nchw = np.transpose(src_f32, (2, 0, 1))[None].astype(self.dtype, copy=False)
        dsr = self._resolve_dsr(h, w)
        dsr_arr = np.array([dsr], dtype=np.float32)

        if not self.warmed:
            # 3-step recurrent state warmup on frame 0 eliminates cold-start matte weakness
            for _ in range(3):
                out = self._run_once(src_nchw, dsr_arr)
                self.rec = out[2:]
            self.warmed = True
        else:
            out = self._run_once(src_nchw, dsr_arr)
            self.rec = out[2:]

        fgr_pred = np.transpose(out[0][0].astype(np.float32), (1, 2, 0))
        pha = out[1][0, 0].astype(np.float32)

        # Clean micro-noise at matte extremes while keeping smooth hair falloff
        pha = np.where(pha < 0.02, 0.0, pha)
        pha = np.where(pha > 0.985, 1.0, pha)
        pha = np.clip(pha, 0.0, 1.0)

        # Spill-free foreground: lossless native pixels in opaque core (pha >= 0.92),
        # RVM color-decontaminated foreground in semi-transparent hair boundary.
        core_w = np.clip((pha - 0.72) / 0.20, 0.0, 1.0)[:, :, None]
        fgr_clean = np.clip(src_f32 * core_w + fgr_pred * (1.0 - core_w), 0.0, 1.0)
        return fgr_clean, pha


def open_ffmpeg_reader(path, w, h, start=0.0, dur=0.0, fps_str=None, loop=False):
    require_bin("ffmpeg")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if loop:
        cmd += ["-stream_loop", "-1"]
    if start > 0:
        cmd += ["-ss", f"{start:.6f}"]
    cmd += ["-i", path]
    if dur > 0:
        cmd += ["-t", f"{dur:.6f}"]
    vf_parts = []
    if fps_str:
        vf_parts.append(f"fps={fps_str}")
    vf_parts.append(f"scale={w}:{h}:flags=lanczos")
    cmd += ["-vf", ",".join(vf_parts), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def read_rgb_frame(proc, w, h):
    nbytes = w * h * 3
    buf = proc.stdout.read(nbytes)
    if len(buf) < nbytes:
        return None
    return np.frombuffer(buf, dtype=np.uint8).reshape((h, w, 3))


def open_ffmpeg_writer(
    out_path, w, h, fps_str, crf=18, audio_src=None, start=0.0, dur=0.0, copy_audio=False
):
    require_bin("ffmpeg")
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        f"{w}x{h}",
        "-r",
        fps_str,
        "-i",
        "-",
    ]
    if audio_src is not None:
        if start > 0:
            cmd += ["-ss", f"{start:.6f}"]
        if dur > 0:
            cmd += ["-t", f"{dur:.6f}"]
        cmd += ["-i", audio_src]

    cmd += ["-map", "0:v:0"]
    if audio_src is not None:
        cmd += ["-map", "1:a:0?"]
        if copy_audio and start == 0.0 and dur == 0.0:
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        cmd += ["-shortest"]
    else:
        cmd += ["-an"]

    cmd += [
        "-vf",
        "setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        str(crf),
        "-pix_fmt",
        "yuv420p",
        "-profile:v",
        "high",
        "-level",
        "4.2",
        "-colorspace",
        "bt709",
        "-color_primaries",
        "bt709",
        "-color_trc",
        "bt709",
        "-movflags",
        "+faststart",
        out_path,
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)


def resolve_font(font_path, font_size):
    candidates = ([font_path] if font_path else []) + FONT_CANDIDATES
    for fp in candidates:
        if fp and os.path.isfile(fp):
            try:
                # For TTC collections like Avenir Next / Futura, pick a bold face if available
                if fp.endswith(".ttc"):
                    for idx in (7, 5, 2, 1, 0):
                        try:
                            f = ImageFont.truetype(fp, size=font_size, index=idx)
                            name = " ".join(f.getname()).lower()
                            if any(k in name for k in ("heavy", "black", "bold", "condensed")):
                                return f
                        except Exception:
                            continue
                return ImageFont.truetype(fp, size=font_size)
            except Exception:
                continue
    sys.stderr.write("[roto_fx] Warning: No system display font found; using Pillow default font.\n")
    return ImageFont.load_default()


def render_text_layer_rgba(
    w,
    h,
    text,
    font_path,
    font_size,
    text_color_rgb,
    text_x,
    text_y,
    glow=False,
    glow_color_rgb=None,
    glow_radius=24,
    stroke_width=0,
    stroke_color_rgb=(0, 0, 0),
    shadow=True,
    letter_spacing=8,
):
    """Pre-render crisp anti-aliased RGBA typography layer at canvas resolution."""
    font = resolve_font(font_path, int(font_size))
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    lines = text.replace("\\n", "\n").split("\n")
    ls = int(letter_spacing)

    def _measure_line(ln):
        if not ln:
            return 0, int(font_size), 0, 0
        if ls == 0:
            b = draw.textbbox((0, 0), ln, font=font, stroke_width=stroke_width)
            return b[2] - b[0], b[3] - b[1], b[0], b[1]
        total_w = 0
        min_y, max_y = 10**9, -(10**9)
        for ci, ch in enumerate(ln):
            cb = draw.textbbox((0, 0), ch, font=font, stroke_width=stroke_width)
            adv = draw.textlength(ch, font=font)
            total_w += adv + (ls if ci < len(ln) - 1 else 0)
            min_y = min(min_y, cb[1])
            max_y = max(max_y, cb[3])
        return int(round(total_w)), max(1, max_y - min_y), 0, min_y

    line_metrics = [_measure_line(ln) for ln in lines]
    spacing = int(round(font_size * 0.14))
    total_h = sum(m[1] for m in line_metrics) + spacing * max(0, len(lines) - 1)

    cx = int(round(text_x * w))
    cy = int(round(text_y * h))
    cur_y = cy - total_h // 2

    def _draw_lines(target_draw, color_rgba, dx=0, dy=0, sw=0, sc=None):
        y_pos = cur_y + dy
        for ln, (lw, lh, bx0, by0) in zip(lines, line_metrics):
            x_pos = cx - lw // 2 - bx0 + dx
            y_draw = y_pos - by0
            if ls == 0 or not ln:
                target_draw.text(
                    (x_pos, y_draw),
                    ln,
                    font=font,
                    fill=color_rgba,
                    stroke_width=sw,
                    stroke_fill=sc,
                )
            else:
                cur_x = float(x_pos)
                for ch in ln:
                    target_draw.text(
                        (cur_x, y_draw),
                        ch,
                        font=font,
                        fill=color_rgba,
                        stroke_width=sw,
                        stroke_fill=sc,
                    )
                    cur_x += target_draw.textlength(ch, font=font) + ls
            y_pos += lh + spacing

    if glow:
        g_rgb = glow_color_rgb or text_color_rgb
        glow_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        g_draw = ImageDraw.Draw(glow_img)
        _draw_lines(g_draw, (g_rgb[0], g_rgb[1], g_rgb[2], 215))
        glow_soft = glow_img.filter(ImageFilter.GaussianBlur(radius=float(glow_radius)))
        glow_tight = glow_img.filter(ImageFilter.GaussianBlur(radius=float(glow_radius) * 0.35))
        canvas = Image.alpha_composite(canvas, glow_soft)
        canvas = Image.alpha_composite(canvas, glow_tight)

    if shadow:
        sh_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sh_draw = ImageDraw.Draw(sh_img)
        off = max(4, int(round(font_size * 0.025)))
        _draw_lines(sh_draw, (0, 0, 0, 125), dx=off, dy=off)
        sh_img = sh_img.filter(ImageFilter.GaussianBlur(radius=max(6.0, font_size * 0.04)))
        canvas = Image.alpha_composite(canvas, sh_img)

    fg_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    fg_draw = ImageDraw.Draw(fg_img)
    sc_rgba = (stroke_color_rgb[0], stroke_color_rgb[1], stroke_color_rgb[2], 255) if stroke_width > 0 else None
    _draw_lines(
        fg_draw,
        (text_color_rgb[0], text_color_rgb[1], text_color_rgb[2], 255),
        sw=stroke_width,
        sc=sc_rgba,
    )
    canvas = Image.alpha_composite(canvas, fg_img)

    arr = np.asarray(canvas, dtype=np.float32) * (1.0 / 255.0)
    return arr[:, :, :3], arr[:, :, 3]


def warp_layer(rgb_f32, alpha_f32, cx, cy, dx, dy, scale):
    h, w = alpha_f32.shape[:2]
    m = np.array(
        [
            [scale, 0.0, (1.0 - scale) * cx + dx],
            [0.0, scale, (1.0 - scale) * cy + dy],
        ],
        dtype=np.float64,
    )
    w_rgb = cv2.warpAffine(
        rgb_f32,
        m,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=(0.0, 0.0, 0.0),
    )
    w_a = cv2.warpAffine(
        alpha_f32,
        m,
        (w, h),
        flags=cv2.INTER_LINEAR,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0.0,
    )
    return w_rgb, np.clip(w_a, 0.0, 1.0)


def save_panel_qa(frames_info, out_path, title="", matte_preview=None):
    """Save a crisp 3x2 labeled visual QA contact sheet JPEG."""
    if not frames_info:
        return
    cols = min(3, len(frames_info))
    rows = int(math.ceil(len(frames_info) / float(cols)))
    tile_w = 360
    sh, sw = frames_info[0]["rgb"].shape[:2]
    tile_h = int(round(tile_w * sh / float(sw)))
    pad = 8
    header_h = 34 if title else 0

    canvas = np.full(
        (header_h + rows * (tile_h + pad) + pad, cols * (tile_w + pad) + pad, 3),
        18,
        dtype=np.uint8,
    )
    if title:
        cv2.putText(
            canvas,
            title,
            (12, 23),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.54,
            (235, 240, 245),
            1,
            cv2.LINE_AA,
        )

    for idx, item in enumerate(frames_info):
        r = idx // cols
        c = idx % cols
        bgr = cv2.cvtColor(item["rgb"], cv2.COLOR_RGB2BGR)
        tile = cv2.resize(bgr, (tile_w, tile_h), interpolation=cv2.INTER_AREA)

        # Put compact alpha matte inset on bottom-right of first tile so edge quality is visible
        if idx == 0 and matte_preview is not None:
            mw = tile_w // 3
            mh = int(round(mw * sh / float(sw)))
            m_u8 = np.clip(matte_preview * 255.0, 0, 255).astype(np.uint8)
            m_bgr = cv2.cvtColor(
                cv2.resize(m_u8, (mw, mh), interpolation=cv2.INTER_AREA),
                cv2.COLOR_GRAY2BGR,
            )
            cv2.rectangle(m_bgr, (0, 0), (mw - 1, mh - 1), (0, 255, 255), 1)
            cv2.putText(
                m_bgr, "alpha", (4, 13), cv2.FONT_HERSHEY_SIMPLEX, 0.38, (0, 255, 255), 1, cv2.LINE_AA
            )
            tile[tile_h - mh - 4 : tile_h - 4, tile_w - mw - 4 : tile_w - 4] = m_bgr

        label = item.get("label", "")
        if label:
            cv2.rectangle(tile, (0, 0), (tile_w, 24), (0, 0, 0), -1)
            cv2.putText(
                tile,
                label,
                (6, 17),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.44,
                (255, 255, 255),
                1,
                cv2.LINE_AA,
            )

        y0 = header_h + pad + r * (tile_h + pad)
        x0 = pad + c * (tile_w + pad)
        canvas[y0 : y0 + tile_h, x0 : x0 + tile_w] = tile

    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    cv2.imwrite(out_path, canvas, [int(cv2.IMWRITE_JPEG_QUALITY), 92])


def run_text_behind(args, rvm):
    if not args.input:
        sys.stderr.write("Error: --in is required for --mode text-behind.\n")
        sys.exit(1)
    info = probe_video(args.input)
    w, h = info["width"], info["height"]
    fps_str, fps = info["fps_str"], info["fps"]
    dur = args.dur if args.dur > 0 else max(0.0, info["duration"] - args.start)
    n_expected = max(1, int(round(dur * fps)))

    text_rgb_col = parse_hex_color(args.text_color)
    glow_rgb_col = parse_hex_color(args.glow_color) if args.glow_color else text_rgb_col
    stroke_rgb_col = parse_hex_color(args.stroke_color)

    base_text_rgb, base_text_a = render_text_layer_rgba(
        w=w,
        h=h,
        text=args.text,
        font_path=args.font,
        font_size=args.font_size,
        text_color_rgb=text_rgb_col,
        text_x=args.text_x,
        text_y=args.text_y,
        glow=args.glow,
        glow_color_rgb=glow_rgb_col,
        glow_radius=args.glow_radius,
        stroke_width=args.stroke_width,
        stroke_color_rgb=stroke_rgb_col,
        shadow=(not args.no_shadow),
        letter_spacing=args.letter_spacing,
    )
    anchor_x = args.text_x * w
    anchor_y = args.text_y * h

    proc_in = open_ffmpeg_reader(args.input, w, h, start=args.start, dur=dur, fps_str=fps_str)
    audio_src = args.input if (info["has_audio"] and not args.no_audio) else None
    proc_out = open_ffmpeg_writer(
        args.out,
        w,
        h,
        fps_str,
        crf=args.crf,
        audio_src=audio_src,
        start=args.start,
        dur=dur,
        copy_audio=True,
    )

    qa_pick = set(np.linspace(0, max(0, n_expected - 1), min(6, n_expected)).astype(int).tolist())
    qa_frames = []
    matte_preview = None

    t0 = time.perf_counter()
    rvm_sec = 0.0
    fidx = 0
    while True:
        rgb = read_rgb_frame(proc_in, w, h)
        if rgb is None:
            break
        t_cur = fidx / fps

        tr0 = time.perf_counter()
        fgr, pha = rvm.infer(rgb)
        rvm_sec += time.perf_counter() - tr0

        if args.slide_in:
            u = min(1.0, max(0.0, t_cur / max(0.05, args.anim_dur)))
            ease = 1.0 - (1.0 - u) ** 3
            dy = (1.0 - ease) * (0.14 * h)
            sc = 0.86 + 0.14 * ease
            # Subtle micro float after settle so typography feels alive
            if u >= 1.0:
                dy += math.sin((t_cur - args.anim_dur) * 2.4) * (0.004 * h)
            t_rgb, t_a = warp_layer(base_text_rgb, base_text_a, anchor_x, anchor_y, 0.0, dy, sc)
            t_a = t_a * min(1.0, u * 1.4)
        else:
            t_rgb, t_a = base_text_rgb, base_text_a

        bg_f32 = rgb.astype(np.float32) * (1.0 / 255.0)
        ta3 = t_a[:, :, None]
        mid = bg_f32 * (1.0 - ta3) + t_rgb * ta3
        p3 = pha[:, :, None]
        comp = mid * (1.0 - p3) + fgr * p3
        out_u8 = np.clip(comp * 255.0 + 0.5, 0, 255).astype(np.uint8)

        proc_out.stdin.write(out_u8.tobytes())
        if args.panel_qa and fidx in qa_pick:
            qa_frames.append({"rgb": out_u8.copy(), "label": f"t={t_cur:.2f}s text-behind"})
            if matte_preview is None:
                matte_preview = pha.copy()
        fidx += 1

    proc_in.wait()
    proc_out.stdin.close()
    err = proc_out.stderr.read()
    ret = proc_out.wait()
    if ret != 0:
        sys.stderr.write(f"Error: ffmpeg encode failed:\n{err.decode('utf-8', 'replace')}\n")
        sys.exit(ret)

    total_sec = time.perf_counter() - t0
    rvm_fps = fidx / max(rvm_sec, 1e-6)
    e2e_fps = fidx / max(total_sec, 1e-6)
    if args.panel_qa and qa_frames:
        save_panel_qa(
            qa_frames,
            args.panel_qa,
            title=f"RotoFX text-behind '{args.text}' ({w}x{h}, {rvm.active_provider}, RVM {rvm_fps:.1f}fps)",
            matte_preview=matte_preview,
        )
    print(
        f"[roto_fx] text-behind done: {args.out} ({fidx} frames @ {fps_str}fps, "
        f"{w}x{h}, provider={rvm.active_provider}, RVM={rvm_fps:.2f} fps, E2E={e2e_fps:.2f} fps, {total_sec:.2f}s)"
    )


def run_clone_popout(args, rvm):
    if not args.input:
        sys.stderr.write("Error: --in is required for --mode clone-popout.\n")
        sys.exit(1)
    info = probe_video(args.input)
    w, h = info["width"], info["height"]
    fps_str, fps = info["fps_str"], info["fps"]
    dur = args.dur if args.dur > 0 else max(0.0, info["duration"] - args.start)
    n_expected = max(1, int(round(dur * fps)))

    pop_times = sorted(float(x.strip()) for x in str(args.pop_at).split(",") if x.strip())
    pop_dur = max(0.05, float(args.pop_dur))

    proc_in = open_ffmpeg_reader(args.input, w, h, start=args.start, dur=dur, fps_str=fps_str)
    audio_src = args.input if (info["has_audio"] and not args.no_audio) else None
    proc_out = open_ffmpeg_writer(
        args.out,
        w,
        h,
        fps_str,
        crf=args.crf,
        audio_src=audio_src,
        start=args.start,
        dur=dur,
        copy_audio=True,
    )

    # Pick QA frames focused around the first pop-out event so peel-off is clearly visible
    p0 = pop_times[0]
    qa_ts = [
        max(0.0, p0 - 0.12),
        p0 + 0.04,
        p0 + pop_dur * 0.28,
        p0 + pop_dur * 0.55,
        p0 + pop_dur * 0.80,
        min(max(0.0, dur - 0.05), p0 + pop_dur + 0.15),
    ]
    qa_pick = sorted({min(n_expected - 1, max(0, int(round(t * fps)))) for t in qa_ts})
    qa_pick_set = set(qa_pick)
    qa_frames = []
    matte_preview = None

    active_clones = []
    next_pop_idx = 0

    t0 = time.perf_counter()
    rvm_sec = 0.0
    fidx = 0
    while True:
        rgb = read_rgb_frame(proc_in, w, h)
        if rgb is None:
            break
        t_cur = fidx / fps

        tr0 = time.perf_counter()
        fgr, pha = rvm.infer(rgb)
        rvm_sec += time.perf_counter() - tr0

        # Trigger new clone snapshot(s) when passing pop_at timestamp(s)
        while next_pop_idx < len(pop_times) and t_cur >= pop_times[next_pop_idx] - (0.5 / fps):
            # Compute cutout centroid so scaling expands evenly around the performer
            ys, xs = np.nonzero(pha > 0.45)
            if len(xs) > 10:
                cx = float(np.mean(xs))
                cy = float(np.mean(ys))
            else:
                cx, cy = 0.5 * w, 0.5 * h

            # Subtle luminous white/cool rim aura on the peeling clone cutout
            clone_rgb = np.clip(fgr * 1.08 + 0.04, 0.0, 1.0)
            clone_glow_a = None
            if not args.no_clone_glow:
                blur_a = cv2.GaussianBlur(pha, (0, 0), sigmaX=14, sigmaY=14)
                clone_glow_a = np.clip((blur_a - pha * 0.85) * 1.35, 0.0, 0.85)

            active_clones.append(
                {
                    "t0": t_cur,
                    "fgr": clone_rgb.copy(),
                    "pha": pha.copy(),
                    "glow_a": clone_glow_a,
                    "cx": cx,
                    "cy": cy,
                }
            )
            next_pop_idx += 1

        bg_f32 = rgb.astype(np.float32) * (1.0 / 255.0)
        comp = bg_f32.copy()

        # Render all active clones
        still_active = []
        for cl in active_clones:
            dt = t_cur - cl["t0"]
            if dt > pop_dur:
                continue
            still_active.append(cl)
            u = min(1.0, max(0.0, dt / pop_dur))
            ease = 1.0 - (1.0 - u) ** 3
            dx = args.shift_x * w * ease
            dy = args.shift_y * h * ease
            sc = 1.0 + (args.scale_end - 1.0) * ease
            cur_a = args.alpha_start * ((1.0 - u) ** 1.45)

            w_rgb, w_a = warp_layer(cl["fgr"], cl["pha"], cl["cx"], cl["cy"], dx, dy, sc)
            if cl["glow_a"] is not None:
                _, w_ga = warp_layer(cl["fgr"], cl["glow_a"], cl["cx"], cl["cy"], dx, dy, sc)
                ga3 = (w_ga * cur_a * 0.65)[:, :, None]
                comp = comp * (1.0 - ga3) + np.ones_like(comp) * ga3

            ca3 = (w_a * cur_a)[:, :, None]
            comp = comp * (1.0 - ca3) + w_rgb * ca3
        active_clones = still_active

        # In 'behind' layer mode, composite live performer cleanly back on top so the
        # clone peels out FROM BEHIND the live moving idol!
        if args.layer == "behind":
            p3 = pha[:, :, None]
            comp = comp * (1.0 - p3) + fgr * p3

        out_u8 = np.clip(comp * 255.0 + 0.5, 0, 255).astype(np.uint8)
        proc_out.stdin.write(out_u8.tobytes())
        if args.panel_qa and fidx in qa_pick_set:
            qa_frames.append({"rgb": out_u8.copy(), "label": f"t={t_cur:.2f}s clone-popout"})
            if matte_preview is None and t_cur >= p0:
                matte_preview = pha.copy()
        fidx += 1

    proc_in.wait()
    proc_out.stdin.close()
    err = proc_out.stderr.read()
    ret = proc_out.wait()
    if ret != 0:
        sys.stderr.write(f"Error: ffmpeg encode failed:\n{err.decode('utf-8', 'replace')}\n")
        sys.exit(ret)

    total_sec = time.perf_counter() - t0
    rvm_fps = fidx / max(rvm_sec, 1e-6)
    e2e_fps = fidx / max(total_sec, 1e-6)
    if args.panel_qa and qa_frames:
        save_panel_qa(
            qa_frames,
            args.panel_qa,
            title=f"RotoFX clone-popout (pop={args.pop_at}s, shift={args.shift_x}, RVM {rvm_fps:.1f}fps)",
            matte_preview=matte_preview,
        )
    print(
        f"[roto_fx] clone-popout done: {args.out} ({fidx} frames @ {fps_str}fps, "
        f"{w}x{h}, provider={rvm.active_provider}, RVM={rvm_fps:.2f} fps, E2E={e2e_fps:.2f} fps, {total_sec:.2f}s)"
    )


def run_fg_overlay(args, rvm):
    if not args.fg or not args.bg:
        sys.stderr.write("Error: --fg and --bg are required for --mode fg-overlay.\n")
        sys.exit(1)

    fg_info = probe_video(args.fg)
    fg_w, fg_h = fg_info["width"], fg_info["height"]
    dur = args.dur if args.dur > 0 else max(0.0, fg_info["duration"] - args.start)

    bg_is_image = os.path.splitext(args.bg)[1].lower() in IMAGE_EXTS
    if bg_is_image:
        bg_bgr = cv2.imread(args.bg)
        if bg_bgr is None:
            sys.stderr.write(f"Error: Could not read background image: {args.bg}\n")
            sys.exit(1)
        bg_static_rgb = cv2.cvtColor(bg_bgr, cv2.COLOR_BGR2RGB)
        bg_h, bg_w = bg_static_rgb.shape[:2]
        bg_w &= ~1
        bg_h &= ~1
        bg_static_rgb = bg_static_rgb[:bg_h, :bg_w]
        fps_str, fps = fg_info["fps_str"], fg_info["fps"]
        bg_has_audio = False
        proc_bg = None
    else:
        bg_info = probe_video(args.bg)
        bg_w, bg_h = bg_info["width"], bg_info["height"]
        fps_str, fps = bg_info["fps_str"], bg_info["fps"]
        bg_has_audio = bg_info["has_audio"]
        bg_static_rgb = None
        proc_bg = open_ffmpeg_reader(
            args.bg,
            bg_w,
            bg_h,
            start=args.bg_start,
            dur=0.0,
            fps_str=fps_str,
            loop=True,
        )

    n_expected = max(1, int(round(dur * fps)))
    proc_fg = open_ffmpeg_reader(args.fg, fg_w, fg_h, start=args.start, dur=dur, fps_str=fps_str)

    audio_src = None
    audio_start = 0.0
    if not args.no_audio:
        if bg_has_audio:
            audio_src = args.bg
            audio_start = args.bg_start
        elif fg_info["has_audio"]:
            audio_src = args.fg
            audio_start = args.start

    proc_out = open_ffmpeg_writer(
        args.out,
        bg_w,
        bg_h,
        fps_str,
        crf=args.crf,
        audio_src=audio_src,
        start=audio_start,
        dur=dur,
        copy_audio=False,
    )

    # Precompute affine matrix mapping fg frame onto bg canvas with --scale, --dx, --dy
    fit_scale = min(bg_w / float(fg_w), bg_h / float(fg_h)) * float(args.scale)
    tx = bg_w * (0.5 + args.dx) - fit_scale * (fg_w * 0.5)
    ty = bg_h * (0.5 + args.dy) - fit_scale * (fg_h * 0.5)
    m_fg = np.array([[fit_scale, 0.0, tx], [0.0, fit_scale, ty]], dtype=np.float64)

    qa_pick = set(np.linspace(0, max(0, n_expected - 1), min(6, n_expected)).astype(int).tolist())
    qa_frames = []
    matte_preview = None

    t0 = time.perf_counter()
    rvm_sec = 0.0
    fidx = 0
    while True:
        fg_rgb = read_rgb_frame(proc_fg, fg_w, fg_h)
        if fg_rgb is None:
            break
        if bg_is_image:
            bg_rgb = bg_static_rgb
        else:
            bg_rgb = read_rgb_frame(proc_bg, bg_w, bg_h)
            if bg_rgb is None:
                break

        t_cur = fidx / fps
        tr0 = time.perf_counter()
        fgr, pha = rvm.infer(fg_rgb)
        rvm_sec += time.perf_counter() - tr0

        w_fgr = cv2.warpAffine(
            fgr,
            m_fg,
            (bg_w, bg_h),
            flags=cv2.INTER_LANCZOS4,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=(0.0, 0.0, 0.0),
        )
        w_pha = cv2.warpAffine(
            pha,
            m_fg,
            (bg_w, bg_h),
            flags=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT,
            borderValue=0.0,
        )
        w_fgr = np.clip(w_fgr, 0.0, 1.0)
        w_pha = np.clip(w_pha, 0.0, 1.0)

        bg_f32 = bg_rgb.astype(np.float32) * (1.0 / 255.0)
        if args.edge_shadow:
            sh_a = cv2.GaussianBlur(w_pha, (0, 0), sigmaX=16, sigmaY=16) * 0.45
            bg_f32 = bg_f32 * (1.0 - sh_a[:, :, None])

        p3 = w_pha[:, :, None]
        comp = bg_f32 * (1.0 - p3) + w_fgr * p3
        out_u8 = np.clip(comp * 255.0 + 0.5, 0, 255).astype(np.uint8)

        proc_out.stdin.write(out_u8.tobytes())
        if args.panel_qa and fidx in qa_pick:
            qa_frames.append({"rgb": out_u8.copy(), "label": f"t={t_cur:.2f}s fg-overlay"})
            if matte_preview is None:
                matte_preview = w_pha.copy()
        fidx += 1

    proc_fg.wait()
    if proc_bg is not None:
        proc_bg.terminate()
        try:
            proc_bg.wait(timeout=3)
        except Exception:
            proc_bg.kill()
    proc_out.stdin.close()
    err = proc_out.stderr.read()
    ret = proc_out.wait()
    if ret != 0:
        sys.stderr.write(f"Error: ffmpeg encode failed:\n{err.decode('utf-8', 'replace')}\n")
        sys.exit(ret)

    total_sec = time.perf_counter() - t0
    rvm_fps = fidx / max(rvm_sec, 1e-6)
    e2e_fps = fidx / max(total_sec, 1e-6)
    if args.panel_qa and qa_frames:
        save_panel_qa(
            qa_frames,
            args.panel_qa,
            title=f"RotoFX fg-overlay (scale={args.scale}, dx={args.dx}, dy={args.dy}, RVM {rvm_fps:.1f}fps)",
            matte_preview=matte_preview,
        )
    print(
        f"[roto_fx] fg-overlay done: {args.out} ({fidx} frames @ {fps_str}fps, "
        f"{bg_w}x{bg_h}, provider={rvm.active_provider}, RVM={rvm_fps:.2f} fps, E2E={e2e_fps:.2f} fps, {total_sec:.2f}s)"
    )


def build_parser():
    ap = argparse.ArgumentParser(
        description="AI Portrait Rotoscoping VFX Engine powered by RobustVideoMatting ONNX."
    )
    ap.add_argument(
        "--mode",
        choices=["text-behind", "clone-popout", "fg-overlay"],
        required=True,
        help="Rotoscoping VFX mode.",
    )
    ap.add_argument("--in", dest="input", default=None, help="Input video path (text-behind, clone-popout).")
    ap.add_argument("--fg", default=None, help="[fg-overlay] Foreground performer video path.")
    ap.add_argument("--bg", default=None, help="[fg-overlay] Background video or image path.")
    ap.add_argument("--start", type=float, default=0.0, help="Start offset in seconds for input/fg (default: 0.0).")
    ap.add_argument("--bg-start", type=float, default=0.0, help="[fg-overlay] Start offset in seconds for bg (default: 0.0).")
    ap.add_argument("--dur", type=float, default=0.0, help="Duration in seconds (0 = full clip; default: 0.0).")
    ap.add_argument("--out", required=True, help="Output MP4 path.")
    ap.add_argument("--panel-qa", default=None, help="Optional 3x2 visual QA contact sheet JPEG path.")

    # RVM engine options
    ap.add_argument(
        "--provider",
        choices=["auto", "cpu", "coreml"],
        default="auto",
        help="ONNX Runtime execution provider (default: auto).",
    )
    ap.add_argument("--fp16", action="store_true", help="Use FP16 RVM weights (~7.5MB) instead of FP32 (~15MB).")
    ap.add_argument(
        "--downsample-ratio",
        default="auto",
        help="RVM backbone downsample_ratio (e.g. 0.25, 0.35, or 'auto'; default: auto).",
    )
    ap.add_argument("--crf", type=int, default=18, help="Output H.264 CRF quality (default: 18).")
    ap.add_argument("--no-audio", action="store_true", help="Output silent MP4.")

    # text-behind options
    ap.add_argument("--text", default="LIVE", help="[text-behind] Typography text (supports '\\n'; default: 'LIVE').")
    ap.add_argument("--font", default=None, help="[text-behind] Optional path to .ttf/.otf/.ttc font file.")
    ap.add_argument("--font-size", type=int, default=260, help="[text-behind] Font size in px (default: 260).")
    ap.add_argument("--text-color", default="#FFFFFF", help="[text-behind] Text fill hex color (default: #FFFFFF).")
    ap.add_argument("--text-x", type=float, default=0.50, help="[text-behind] Normalized text center X (default: 0.50).")
    ap.add_argument("--text-y", type=float, default=0.38, help="[text-behind] Normalized text center Y (default: 0.38).")
    ap.add_argument("--slide-in", action="store_true", help="[text-behind] Enable smooth cubic ease-out slide/scale entrance.")
    ap.add_argument("--anim-dur", type=float, default=0.45, help="[text-behind] Slide-in animation duration in sec (default: 0.45).")
    ap.add_argument("--glow", action="store_true", help="[text-behind] Add soft outer glow behind typography.")
    ap.add_argument("--glow-color", default=None, help="[text-behind] Optional glow hex color (defaults to --text-color).")
    ap.add_argument("--glow-radius", type=float, default=24.0, help="[text-behind] Glow blur radius in px (default: 24.0).")
    ap.add_argument("--stroke-width", type=int, default=0, help="[text-behind] Optional outline stroke width in px (default: 0).")
    ap.add_argument("--stroke-color", default="#000000", help="[text-behind] Outline stroke hex color (default: #000000).")
    ap.add_argument("--no-shadow", action="store_true", help="[text-behind] Disable subtle drop shadow behind text.")
    ap.add_argument("--letter-spacing", type=int, default=8, help="[text-behind] Extra horizontal tracking between characters in px (default: 8).")

    # clone-popout options
    ap.add_argument("--pop-at", default="0.5", help="[clone-popout] Pop timestamp(s) in sec, comma-separated (default: 0.5).")
    ap.add_argument("--pop-dur", type=float, default=0.8, help="[clone-popout] Clone peel/fade duration in sec (default: 0.8).")
    ap.add_argument("--shift-x", type=float, default=0.16, help="[clone-popout] Normalized horizontal peel shift (default: 0.16).")
    ap.add_argument("--shift-y", type=float, default=0.0, help="[clone-popout] Normalized vertical peel shift (default: 0.0).")
    ap.add_argument("--scale-end", type=float, default=1.12, help="[clone-popout] Final clone scale factor (default: 1.12).")
    ap.add_argument("--alpha-start", type=float, default=0.78, help="[clone-popout] Starting clone opacity 0-1 (default: 0.78).")
    ap.add_argument(
        "--layer",
        choices=["behind", "front"],
        default="behind",
        help="[clone-popout] Composite clone behind or in front of live performer (default: behind).",
    )
    ap.add_argument("--no-clone-glow", action="store_true", help="[clone-popout] Disable luminous clone rim glow.")

    # fg-overlay options
    ap.add_argument("--scale", type=float, default=0.85, help="[fg-overlay] Cutout scale relative to bg canvas (default: 0.85).")
    ap.add_argument("--dx", type=float, default=0.0, help="[fg-overlay] Normalized horizontal offset from center (default: 0.0).")
    ap.add_argument("--dy", type=float, default=0.08, help="[fg-overlay] Normalized vertical offset from center (default: 0.08).")
    ap.add_argument("--edge-shadow", action="store_true", help="[fg-overlay] Add subtle depth shadow behind cutout.")
    return ap


def main():
    ap = build_parser()
    args = ap.parse_args()
    rvm = RVMEngine(
        provider=args.provider,
        use_fp16=args.fp16,
        downsample_ratio=args.downsample_ratio,
    )
    if args.mode == "text-behind":
        run_text_behind(args, rvm)
    elif args.mode == "clone-popout":
        run_clone_popout(args, rvm)
    else:
        run_fg_overlay(args, rvm)


if __name__ == "__main__":
    main()
