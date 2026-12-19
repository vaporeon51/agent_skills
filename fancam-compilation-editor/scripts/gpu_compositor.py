#!/usr/bin/env python3
"""
Apple Silicon / OpenGL 4.1 GPU Shader VFX Compositor (PyAV + ModernGL GLSL).

High-throughput, zero-disk-bloat GPU post-FX compositor supporting both
Single-Clip Mode and Full-Timeline JSON Mode in a single decode -> GPU -> encode pass.

Shader Architecture:
  Pass 1 — Virtual Camera + Seamless Mirrored Motion Tile + 16-sample Radial/Directional
           Motion Blur + Sapphire-style Multi-Harmonic Damped Shake + Radial Chroma
           Aberration (S_DistortChroma) + Quadratic Optical Flash Bloom
  Pass 2 — True 2-Level Separable Gaussian Deep Glow / Optical Halation Pyramid
           (soft-knee specular highlight extraction -> 1/2-res H+V -> 1/4-res H+V ->
           warm-neutral Screen/Additive composite) + Optional Subtle Filmic Grain

Usage:
  # Single-Clip Mode:
  gpu_compositor.py --in clip.mp4 --out fx.mp4 \\
    --transition zoom_in --shake drop --chroma 0.55 --glow 0.30 --grain 0.04

  # Full-Timeline Mode (accepts cut_list.json OR explicit events JSON):
  gpu_compositor.py --in compiled.mp4 --timeline fx_timeline.json --out final_gpu.mp4 \\
    --glow 0.28 --grain 0.03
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
import time

# Graceful dependency check (strictly no cv2 import to avoid macOS libavdevice conflicts)
_MISSING_DEPS = []
try:
    import numpy as np
except ImportError:
    np = None
    _MISSING_DEPS.append("numpy")
try:
    import av
except ImportError:
    av = None
    _MISSING_DEPS.append("av")
try:
    import moderngl
except ImportError:
    moderngl = None
    _MISSING_DEPS.append("moderngl")


VALID_TRANSITIONS = (
    "none",
    "cut",
    "zoom_in",
    "zoom_out",
    "whip_left",
    "whip_right",
    "whip_up",
    "whip_down",
    "whip_h",
    "whip_v",
    "spin_in",
    "flash",
)

VALID_SHAKES = ("none", "micro", "drop", "heavy")

# Shake preset table: (uv_amplitude, rotation_degrees)
SHAKE_PRESETS = {
    "none": (0.0, 0.0),
    "micro": (0.0085, 0.85),
    "drop": (0.0165, 1.45),
    "heavy": (0.0250, 2.20),
}


# =============================================================================
# GLSL 330 / 410 Core Shaders (Apple Metal GL 4.1 Compatible)
# =============================================================================

QUAD_VERTEX_SHADER = """
#version 330 core
in vec2 in_pos;
in vec2 in_uv;
out vec2 v_uv;

void main() {
    gl_Position = vec4(in_pos, 0.0, 1.0);
    v_uv = in_uv;
}
"""

# Pass 1: Virtual Camera + Mirrored Motion Tile + 16-sample Radial/Directional Blur
#         + Sapphire-style Damped Shake + Radial Chromatic Aberration + Optical Flash
PASS1_FRAGMENT_SHADER = """
#version 330 core
uniform sampler2D u_tex;
uniform float u_aspect;
uniform float u_scale;
uniform vec2 u_offset;
uniform float u_rot;
uniform float u_radial_blur;
uniform vec2 u_dir_blur;
uniform float u_chroma;
uniform float u_flash;

in vec2 v_uv;
out vec4 fragColor;

// Clean seamless mirror reflection outside [0, 1] (zero black edges)
vec2 mirrorTile(vec2 uv) {
    vec2 t = mod(uv, 2.0);
    return mix(t, 2.0 - t, step(1.0, t));
}

// Aspect-corrected camera transform: zoom -> rotate -> translate -> mirrorTile
vec2 transformUV(vec2 uv, float scale, vec2 offset, float rot) {
    vec2 p = (uv - 0.5) / max(scale, 0.05);
    if (abs(rot) > 1e-5) {
        p.x *= u_aspect;
        float c = cos(rot);
        float s = sin(rot);
        p = mat2(c, -s, s, c) * p;
        p.x /= u_aspect;
    }
    return mirrorTile(p + 0.5 + offset);
}

// Sample RGB with optional 16-sample radial zoom blur and/or directional whip blur
vec3 sampleBlurred(vec2 base_uv) {
    bool has_radial = abs(u_radial_blur) > 1e-4;
    bool has_dir = dot(u_dir_blur, u_dir_blur) > 1e-8;

    if (!has_radial && !has_dir) {
        return texture(u_tex, transformUV(base_uv, u_scale, u_offset, u_rot)).rgb;
    }

    vec3 acc = vec3(0.0);
    float w_sum = 0.0;
    vec2 from_center = base_uv - 0.5;

    // 16 weighted taps with interleaved gradient noise dithering (zero comb-banding)
    const int SAMPLES = 16;
    float ign = fract(52.9829189 * fract(dot(gl_FragCoord.xy, vec2(0.06711056, 0.00583715))));
    float jitter = (ign - 0.5) / float(SAMPLES);
    for (int i = 0; i < SAMPLES; ++i) {
        float t = ((float(i) + 0.5) / float(SAMPLES)) - 0.5 + jitter; // [-0.5, +0.5]
        // Smooth bell falloff favors crisp core while preserving long silky motion streaks
        float w = 1.0 - 0.50 * abs(t * 2.0);
        vec2 sample_uv = base_uv;
        if (has_radial) {
            sample_uv -= from_center * (u_radial_blur * (t + 0.5));
        }
        if (has_dir) {
            sample_uv += u_dir_blur * t;
        }
        acc += texture(u_tex, transformUV(sample_uv, u_scale, u_offset, u_rot)).rgb * w;
        w_sum += w;
    }
    return acc / max(w_sum, 1e-5);
}

void main() {
    vec3 col;
    if (u_chroma > 1e-4) {
        vec2 d = v_uv - 0.5;
        vec2 da = vec2(d.x * u_aspect, d.y);
        float r2 = dot(da, da);
        // Edge-weighted radial optical dispersion (zero at optical center)
        vec2 shift = d * (u_chroma * 0.022 * (0.30 + 1.40 * r2));
        float r = sampleBlurred(v_uv + shift).r;
        float g = sampleBlurred(v_uv).g;
        float b = sampleBlurred(v_uv - shift).b;
        col = vec3(r, g, b);
    } else {
        col = sampleBlurred(v_uv);
    }

    // Smooth quadratic optical exposure bloom (preserves highlight color without greying)
    if (u_flash > 1e-4) {
        vec3 lifted = col * (1.0 + u_flash * 1.15) + vec3(u_flash * 0.16);
        // Gentle shoulder roll-off into specular bloom
        col = lifted / (1.0 + max(vec3(0.0), lifted - 0.92) * 0.45);
        col = clamp(col, 0.0, 1.4);
    }

    fragColor = vec4(col, 1.0);
}
"""

# Pass 2A: Soft-Knee Specular Highlight Extraction (1/2 res)
BRIGHT_PASS_FRAGMENT_SHADER = """
#version 330 core
uniform sampler2D u_tex;
uniform float u_threshold;
uniform float u_knee;

in vec2 v_uv;
out vec4 fragColor;

void main() {
    vec3 col = texture(u_tex, v_uv).rgb;
    float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
    // Smooth soft-knee specular mask: strictly 0 in shadows (< threshold - knee),
    // organic luminous energy on highlights/skin sheen/jewelry/lightsticks (> threshold)
    float mask = smoothstep(u_threshold - u_knee, u_threshold + u_knee, luma);
    float spec_boost = 0.85 + 1.15 * max(0.0, luma - u_threshold);
    vec3 bright = col * (mask * spec_boost);
    fragColor = vec4(bright, 1.0);
}
"""

# Pass 2B: Separable 13-tap Gaussian Blur (used at 1/2 res and 1/4 res H & V)
BLUR_FRAGMENT_SHADER = """
#version 330 core
uniform sampler2D u_tex;
uniform vec2 u_texel_dir;

in vec2 v_uv;
out vec4 fragColor;

void main() {
    // 13-tap wide Gaussian kernel (7 symmetric offsets with bilinear-friendly spread)
    const float weights[7] = float[](
        0.159155,
        0.145996,
        0.112645,
        0.073103,
        0.039894,
        0.018316,
        0.007076
    );
    const float offsets[7] = float[](
        0.0, 1.35, 3.15, 5.10, 7.10, 9.15, 11.25
    );

    vec3 sum = texture(u_tex, v_uv).rgb * weights[0];
    float w_total = weights[0];
    for (int i = 1; i < 7; ++i) {
        vec2 step_uv = u_texel_dir * offsets[i];
        sum += texture(u_tex, clamp(v_uv + step_uv, 0.001, 0.999)).rgb * weights[i];
        sum += texture(u_tex, clamp(v_uv - step_uv, 0.001, 0.999)).rgb * weights[i];
        w_total += 2.0 * weights[i];
    }
    fragColor = vec4(sum / w_total, 1.0);
}
"""

# Pass 2C: Deep Glow Multi-Scale Composite + Optional Subtle Animated Filmic Grain
COMPOSITE_FRAGMENT_SHADER = """
#version 330 core
uniform sampler2D u_base;
uniform sampler2D u_glow1;
uniform sampler2D u_glow2;
uniform float u_glow;
uniform float u_grain;
uniform float u_time_seed;
uniform vec2 u_resolution;

in vec2 v_uv;
out vec4 fragColor;

float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
}

void main() {
    vec3 base = texture(u_base, v_uv).rgb;
    vec3 col = clamp(base, 0.0, 1.0);

    if (u_glow > 1e-4) {
        vec3 g1 = texture(u_glow1, v_uv).rgb;
        vec3 g2 = texture(u_glow2, v_uv).rgb;
        // Inverse-square-style 2-level halation pyramid with warm-neutral highlight tint
        vec3 glow_col = (0.45 * g1 + 0.55 * g2) * vec3(1.03, 1.00, 0.96);
        vec3 glow_screen = clamp(glow_col * (u_glow * 0.95), 0.0, 0.85);

        // Organic Screen blend preserves deep blacks & prevents harsh neon clipping
        vec3 screened = 1.0 - (1.0 - col) * (1.0 - glow_screen);
        // Subtle 15% specular additive kiss for lively eyes/jewelry catchlights
        vec3 additive = min(col + glow_col * (u_glow * 0.22), vec3(1.0));
        col = mix(screened, additive, 0.15);
    }

    if (u_grain > 1e-4) {
        vec2 px = floor(v_uv * u_resolution);
        // Triangular-distribution animated film grain (organic 35mm feel, zero static grid)
        float n1 = hash12(px + vec2(u_time_seed * 17.31, u_time_seed * 41.17));
        float n2 = hash12(px + vec2(u_time_seed * 29.73 + 113.0, u_time_seed * 13.59 + 71.0));
        float grain = (n1 - n2); // [-1, 1], zero-mean triangular PDF
        float luma = dot(col, vec3(0.2126, 0.7152, 0.0722));
        // Concentrate grain gently in midtones so shadows and bright highlights stay clean
        float mask = 0.30 + 0.70 * (4.0 * luma * (1.0 - luma));
        col = clamp(col + vec3(grain * u_grain * 0.14 * mask), 0.0, 1.0);
    }

    fragColor = vec4(col, 1.0);
}
"""


# =============================================================================
# Easing, Timeline Parsing & Per-Frame Parameter Evaluation
# =============================================================================

def cubic_bezier_ease(t, x1=0.14, y1=0.94, x2=0.22, y2=1.0):
    """Evaluate a 1D cubic Bezier easing curve y(x=t) via Newton-Raphson."""
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0

    # Solve B_x(u) = t for u in [0, 1]
    u = t
    for _ in range(5):
        inv = 1.0 - u
        bx = 3.0 * inv * inv * u * x1 + 3.0 * inv * u * u * x2 + u * u * u
        dx = 3.0 * inv * inv * x1 + 6.0 * inv * u * (x2 - x1) + 3.0 * u * u * (1.0 - x2)
        if abs(dx) < 1e-6:
            break
        u = max(0.0, min(1.0, u - (bx - t) / dx))

    inv = 1.0 - u
    return 3.0 * inv * inv * u * y1 + 3.0 * inv * u * u * y2 + u * u * u


def normalize_transition(name):
    """Normalize transition names (including cut_list.json legacy aliases)."""
    if not name:
        return "none"
    s = str(name).strip().lower()
    if s in ("", "cut", "none", "null"):
        return "none"
    if s == "whip_h":
        return "whip_left"
    if s == "whip_v":
        return "whip_up"
    if s not in VALID_TRANSITIONS:
        raise ValueError(
            f"Unknown transition '{name}'. Valid options: {', '.join(VALID_TRANSITIONS)}"
        )
    return s


def normalize_shake(name):
    """Normalize shake preset names."""
    if not name:
        return "none"
    s = str(name).strip().lower()
    if s in ("", "none", "null"):
        return "none"
    if s not in VALID_SHAKES:
        raise ValueError(
            f"Unknown shake preset '{name}'. Valid options: {', '.join(VALID_SHAKES)}"
        )
    return s


def load_timeline_events(
    timeline_path,
    default_trans_dur=0.22,
    default_shake_dur=0.32,
):
    """
    Parse EITHER:
      1) Explicit events JSON: [{"t": 0.5, "transition": "zoom_in", ...}, ...]
         or {"events": [...]}
      2) Compilation cut_list.json: {"cuts": [{"dur_sec": 1.8, "transition": ..., "shake": ..., "chroma": ...}, ...]}
    Returns a sorted list of normalized event dicts.
    """
    with open(timeline_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    raw_events = []
    if isinstance(data, list):
        raw_events = data
    elif isinstance(data, dict):
        if "events" in data and isinstance(data["events"], list):
            raw_events = data["events"]
        elif "cuts" in data and isinstance(data["cuts"], list):
            t_acc = 0.0
            for idx, cut in enumerate(data["cuts"]):
                dur = float(cut.get("dur_sec", 0.0) or 0.0)
                trans = normalize_transition(
                    cut.get("gpu_transition") or cut.get("transition") or "none"
                )
                shake_raw = cut.get("shake")
                if not shake_raw and cut.get("pulse") == "drop_kick":
                    shake_raw = "drop"
                shake = normalize_shake(shake_raw)
                chroma = float(cut.get("chroma", 0.0) or 0.0)

                if trans != "none" or shake != "none" or chroma > 0.0:
                    raw_events.append({
                        "t": t_acc,
                        "transition": trans,
                        "trans_dur": float(cut.get("trans_dur", default_trans_dur)),
                        "shake": shake,
                        "shake_dur": float(cut.get("shake_dur", default_shake_dur)),
                        "chroma": chroma,
                        "chroma_dur": float(
                            cut.get("chroma_dur", cut.get("trans_dur", default_trans_dur))
                        ),
                        "spin_dir": cut.get("spin_dir", 1 if (idx % 2 == 0) else -1),
                    })
                t_acc += dur
        else:
            raise ValueError(
                f"Timeline JSON '{timeline_path}' must be a list of events or a dict containing 'events' or 'cuts'."
            )
    else:
        raise ValueError(f"Unsupported JSON root type in '{timeline_path}'.")

    events = []
    for idx, ev in enumerate(raw_events):
        if not isinstance(ev, dict):
            continue
        t_val = ev.get("t", ev.get("t_start", ev.get("time", 0.0)))
        trans = normalize_transition(ev.get("transition", "none"))
        shake = normalize_shake(ev.get("shake", "none"))
        chroma = max(0.0, min(1.0, float(ev.get("chroma", 0.0) or 0.0)))
        trans_dur = max(0.01, float(ev.get("trans_dur", default_trans_dur)))
        shake_dur = max(0.01, float(ev.get("shake_dur", default_shake_dur)))
        chroma_dur = max(0.01, float(ev.get("chroma_dur", trans_dur)))
        spin_dir = 1.0 if float(ev.get("spin_dir", 1 if (idx % 2 == 0) else -1)) >= 0 else -1.0

        if trans == "none" and shake == "none" and chroma <= 0.0:
            continue

        events.append({
            "t": float(t_val),
            "transition": trans,
            "trans_dur": trans_dur,
            "shake": shake,
            "shake_dur": shake_dur,
            "chroma": chroma,
            "chroma_dur": chroma_dur,
            "spin_dir": spin_dir,
            "seed": idx,
        })

    events.sort(key=lambda e: e["t"])
    return events


def evaluate_frame_fx(t, events, base_chroma=0.0):
    """
    Evaluate combined Pass 1 shader uniforms at frame timestamp t (seconds).
    Cleanly blends overlapping events without pops.
    """
    scale = 1.0
    offset_x = 0.0
    offset_y = 0.0
    rot = 0.0
    radial_blur = 0.0
    dir_blur_x = 0.0
    dir_blur_y = 0.0
    chroma = max(0.0, min(1.0, base_chroma))
    flash = 0.0

    for ev in events:
        dt = t - ev["t"]
        if dt < 0.0:
            # Events are sorted by t; no later event can be active
            break

        max_window = max(ev["trans_dur"], ev["shake_dur"], ev["chroma_dur"])
        if dt > max_window:
            continue

        # 1) Entry Transition (Bezier Graph Editor Ease-Out)
        trans = ev["transition"]
        tdur = ev["trans_dur"]
        if trans != "none" and dt < tdur:
            p = dt / tdur
            rem = 1.0 - cubic_bezier_ease(p, 0.14, 0.94, 0.22, 1.0)
            # Blur velocity envelope peaks right at cut impact and clears sharply
            blur_env = (1.0 - p) ** 2.2

            if trans == "zoom_in":
                scale *= 1.0 + 0.42 * rem
                radial_blur += 0.105 * blur_env
            elif trans == "zoom_out":
                scale *= 1.0 - 0.28 * rem
                radial_blur += 0.105 * blur_env
            elif trans == "whip_left":
                offset_x -= 0.45 * rem
                dir_blur_x -= 0.085 * blur_env
            elif trans == "whip_right":
                offset_x += 0.45 * rem
                dir_blur_x += 0.085 * blur_env
            elif trans == "whip_up":
                offset_y -= 0.45 * rem
                dir_blur_y -= 0.085 * blur_env
            elif trans == "whip_down":
                offset_y += 0.45 * rem
                dir_blur_y += 0.085 * blur_env
            elif trans == "spin_in":
                rot += math.radians(10.0) * ev["spin_dir"] * rem
                scale *= 1.0 + 0.18 * rem
                radial_blur += 0.075 * blur_env
            elif trans == "flash":
                flash += 0.35 * ((1.0 - p) ** 2)

        # 2) Sapphire-style Multi-Harmonic Damped Camera Shake
        shake = ev["shake"]
        sdur = ev["shake_dur"]
        if shake != "none" and dt < sdur:
            amp_xy, amp_rot_deg = SHAKE_PRESETS[shake]
            sp = dt / sdur
            # Exponential damping multiplied by smooth end-taper to exact 0.0
            env = math.exp(-4.6 * sp) * (1.0 - sp * sp)
            seed = float(ev["seed"]) * 1.6180339
            two_pi = 2.0 * math.pi

            sx = env * amp_xy * (
                0.62 * math.sin(two_pi * 14.5 * dt + seed)
                + 0.38 * math.sin(two_pi * 27.3 * dt + 1.7 + seed * 1.3)
            )
            sy = env * amp_xy * (
                0.60 * math.cos(two_pi * 16.8 * dt + 0.6 + seed * 0.8)
                + 0.40 * math.sin(two_pi * 31.1 * dt + 2.4 + seed * 1.7)
            )
            srot = env * math.radians(amp_rot_deg) * (
                0.65 * math.sin(two_pi * 12.2 * dt + 0.9 + seed * 1.1)
                + 0.35 * math.cos(two_pi * 23.7 * dt + 1.9 + seed * 0.5)
            )
            offset_x += sx
            offset_y += sy
            rot += srot

        # 3) Radial Chromatic Aberration (S_DistortChroma)
        ev_chroma = ev["chroma"]
        cdur = ev["chroma_dur"]
        if ev_chroma > 0.0 and dt < cdur:
            cp = dt / cdur
            c_env = (1.0 - cp) ** 2.0
            chroma = max(chroma, ev_chroma * c_env)

    return {
        "scale": scale,
        "offset": (offset_x, offset_y),
        "rot": rot,
        "radial_blur": radial_blur,
        "dir_blur": (dir_blur_x, dir_blur_y),
        "chroma": min(1.0, chroma),
        "flash": min(0.85, flash),
    }


# =============================================================================
# Persistent GPU Compositor Engine (ModernGL Standalone Context)
# =============================================================================

class GPUCompositor:
    """Persistent GPU shader pipeline with pre-allocated reusable textures & FBOs."""

    def __init__(self, width, height, glow=0.0, grain=0.0, glow_threshold=0.65):
        self.width = int(width)
        self.height = int(height)
        self.aspect = float(self.width) / float(max(self.height, 1))
        self.glow = float(glow)
        self.grain = float(grain)
        self.glow_threshold = float(glow_threshold)

        # Create headless OpenGL 4.1 / 3.3 standalone context (native Metal on macOS)
        self.ctx = moderngl.create_context(standalone=True)
        self.renderer_name = self.ctx.info.get("GL_RENDERER", "Unknown GPU")
        self.gl_version = self.ctx.info.get("GL_VERSION", "Unknown GL")

        # Fullscreen quad: NDC (-1..1) mapped 1:1 to UV (0..1)
        # Because PyAV rgb24 row 0 is TOP -> GL v=0, and fbo.read() reads GL row 0 first,
        # zero vertical flip is required on upload or readback!
        quad_data = np.array(
            [
                -1.0, -1.0, 0.0, 0.0,
                 1.0, -1.0, 1.0, 0.0,
                -1.0,  1.0, 0.0, 1.0,
                 1.0,  1.0, 1.0, 1.0,
            ],
            dtype="f4",
        )
        self.vbo = self.ctx.buffer(quad_data.tobytes())

        # Compile shader programs
        self.prog_pass1 = self.ctx.program(
            vertex_shader=QUAD_VERTEX_SHADER,
            fragment_shader=PASS1_FRAGMENT_SHADER,
        )
        self.prog_bright = self.ctx.program(
            vertex_shader=QUAD_VERTEX_SHADER,
            fragment_shader=BRIGHT_PASS_FRAGMENT_SHADER,
        )
        self.prog_blur = self.ctx.program(
            vertex_shader=QUAD_VERTEX_SHADER,
            fragment_shader=BLUR_FRAGMENT_SHADER,
        )
        self.prog_comp = self.ctx.program(
            vertex_shader=QUAD_VERTEX_SHADER,
            fragment_shader=COMPOSITE_FRAGMENT_SHADER,
        )

        self.vao_pass1 = self.ctx.simple_vertex_array(
            self.prog_pass1, self.vbo, "in_pos", "in_uv"
        )
        self.vao_bright = self.ctx.simple_vertex_array(
            self.prog_bright, self.vbo, "in_pos", "in_uv"
        )
        self.vao_blur = self.ctx.simple_vertex_array(
            self.prog_blur, self.vbo, "in_pos", "in_uv"
        )
        self.vao_comp = self.ctx.simple_vertex_array(
            self.prog_comp, self.vbo, "in_pos", "in_uv"
        )

        # Reusable input RGB texture (alignment=1 supports ANY even resolution cleanly)
        self.tex_in = self.ctx.texture((self.width, self.height), 3, dtype="f1")
        self.tex_in.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.tex_in.repeat_x = False
        self.tex_in.repeat_y = False

        # Reusable final output RGBA8 FBO (read back as rgb24)
        self.tex_final = self.ctx.texture((self.width, self.height), 4, dtype="f1")
        self.tex_final.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.fbo_final = self.ctx.framebuffer(color_attachments=[self.tex_final])

        # Determine whether Pass 2 is active
        self.use_glow = self.glow > 1e-4
        self.use_pass2 = self.use_glow or (self.grain > 1e-4)

        # Reusable Pass 1 -> Pass 2 intermediate FBO & 2-level Deep Glow pyramid
        self.tex_pass1 = None
        self.fbo_pass1 = None
        self.half_w = max(2, self.width // 2)
        self.half_h = max(2, self.height // 2)
        self.quarter_w = max(2, self.width // 4)
        self.quarter_h = max(2, self.height // 4)

        self.tex_half_a = self.fbo_half_a = None
        self.tex_half_b = self.fbo_half_b = None
        self.tex_qtr_a = self.fbo_qtr_a = None
        self.tex_qtr_b = self.fbo_qtr_b = None

        if self.use_pass2:
            # Half-float RGBA16F preserves HDR flash/specular peaks cleanly for Deep Glow
            p1_dtype = "f2" if self.use_glow else "f1"
            self.tex_pass1 = self.ctx.texture(
                (self.width, self.height), 4, dtype=p1_dtype
            )
            self.tex_pass1.filter = (moderngl.LINEAR, moderngl.LINEAR)
            self.tex_pass1.repeat_x = False
            self.tex_pass1.repeat_y = False
            self.fbo_pass1 = self.ctx.framebuffer(color_attachments=[self.tex_pass1])

        if self.use_glow:
            self.tex_half_a, self.fbo_half_a = self._make_fbo(
                self.half_w, self.half_h, dtype="f2"
            )
            self.tex_half_b, self.fbo_half_b = self._make_fbo(
                self.half_w, self.half_h, dtype="f2"
            )
            self.tex_qtr_a, self.fbo_qtr_a = self._make_fbo(
                self.quarter_w, self.quarter_h, dtype="f2"
            )
            self.tex_qtr_b, self.fbo_qtr_b = self._make_fbo(
                self.quarter_w, self.quarter_h, dtype="f2"
            )

        # Static shader uniforms
        self.prog_pass1["u_tex"].value = 0
        self.prog_pass1["u_aspect"].value = self.aspect

        self.prog_bright["u_tex"].value = 0
        self.prog_bright["u_threshold"].value = self.glow_threshold
        self.prog_bright["u_knee"].value = 0.20

        self.prog_blur["u_tex"].value = 0

        self.prog_comp["u_base"].value = 0
        self.prog_comp["u_glow1"].value = 1
        self.prog_comp["u_glow2"].value = 2
        self.prog_comp["u_glow"].value = self.glow
        self.prog_comp["u_grain"].value = self.grain
        self.prog_comp["u_resolution"].value = (float(self.width), float(self.height))

        # Pre-allocated readback buffer (eliminates per-frame 6MB allocations)
        self.out_buf = bytearray(self.width * self.height * 3)

    def _make_fbo(self, w, h, dtype="f2"):
        tex = self.ctx.texture((w, h), 4, dtype=dtype)
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = False
        tex.repeat_y = False
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        return tex, fbo

    def process_frame(self, rgb_ndarray, fx, frame_idx):
        """
        Upload rgb24 ndarray -> execute Pass 1 (+ Pass 2 Deep Glow / Grain) ->
        read back rgb24 into reusable self.out_buf.
        """
        if not rgb_ndarray.flags["C_CONTIGUOUS"]:
            rgb_ndarray = np.ascontiguousarray(rgb_ndarray)

        # Upload RGB24 frame to persistent GPU texture
        self.tex_in.write(rgb_ndarray, alignment=1)

        # Set Pass 1 uniforms
        self.prog_pass1["u_scale"].value = float(fx["scale"])
        self.prog_pass1["u_offset"].value = (
            float(fx["offset"][0]),
            float(fx["offset"][1]),
        )
        self.prog_pass1["u_rot"].value = float(fx["rot"])
        self.prog_pass1["u_radial_blur"].value = float(fx["radial_blur"])
        self.prog_pass1["u_dir_blur"].value = (
            float(fx["dir_blur"][0]),
            float(fx["dir_blur"][1]),
        )
        self.prog_pass1["u_chroma"].value = float(fx["chroma"])
        self.prog_pass1["u_flash"].value = float(fx["flash"])

        # Execute Pass 1
        target_p1 = self.fbo_pass1 if self.use_pass2 else self.fbo_final
        target_p1.use()
        self.ctx.viewport = (0, 0, self.width, self.height)
        self.tex_in.use(location=0)
        self.vao_pass1.render(moderngl.TRIANGLE_STRIP)

        # Execute Pass 2 (Deep Glow Pyramid + Filmic Grain Composite)
        if self.use_pass2:
            if self.use_glow:
                # 2A: Highlight extraction at 1/2 res -> fbo_half_a
                self.fbo_half_a.use()
                self.ctx.viewport = (0, 0, self.half_w, self.half_h)
                self.tex_pass1.use(location=0)
                self.vao_bright.render(moderngl.TRIANGLE_STRIP)

                # 2B: Level 1 (1/2 res) Separable Gaussian Blur H -> V
                self.fbo_half_b.use()
                self.prog_blur["u_texel_dir"].value = (1.0 / self.half_w, 0.0)
                self.tex_half_a.use(location=0)
                self.vao_blur.render(moderngl.TRIANGLE_STRIP)

                self.fbo_half_a.use()
                self.prog_blur["u_texel_dir"].value = (0.0, 1.0 / self.half_h)
                self.tex_half_b.use(location=0)
                self.vao_blur.render(moderngl.TRIANGLE_STRIP)

                # 2C: Level 2 (1/4 res) Separable Gaussian Blur H -> V
                self.fbo_qtr_b.use()
                self.ctx.viewport = (0, 0, self.quarter_w, self.quarter_h)
                self.prog_blur["u_texel_dir"].value = (1.0 / self.quarter_w, 0.0)
                self.tex_half_a.use(location=0)
                self.vao_blur.render(moderngl.TRIANGLE_STRIP)

                self.fbo_qtr_a.use()
                self.prog_blur["u_texel_dir"].value = (0.0, 1.0 / self.quarter_h)
                self.tex_qtr_b.use(location=0)
                self.vao_blur.render(moderngl.TRIANGLE_STRIP)

            # 2D: Final Composite + Grain -> fbo_final
            self.fbo_final.use()
            self.ctx.viewport = (0, 0, self.width, self.height)
            self.prog_comp["u_time_seed"].value = float((frame_idx % 997) + 1)
            self.tex_pass1.use(location=0)
            if self.use_glow:
                self.tex_half_a.use(location=1)
                self.tex_qtr_a.use(location=2)
            else:
                self.tex_pass1.use(location=1)
                self.tex_pass1.use(location=2)
            self.vao_comp.render(moderngl.TRIANGLE_STRIP)

        # Zero-allocation readback to reusable rgb24 bytearray
        self.fbo_final.read_into(self.out_buf, components=3, alignment=1)
        return self.out_buf

    def release(self):
        objs = [
            self.vao_pass1, self.vao_bright, self.vao_blur, self.vao_comp,
            self.prog_pass1, self.prog_bright, self.prog_blur, self.prog_comp,
            self.vbo, self.tex_in,
            self.fbo_final, self.tex_final,
            self.fbo_pass1, self.tex_pass1,
            self.fbo_half_a, self.tex_half_a,
            self.fbo_half_b, self.tex_half_b,
            self.fbo_qtr_a, self.tex_qtr_a,
            self.fbo_qtr_b, self.tex_qtr_b,
            self.ctx,
        ]
        for obj in objs:
            if obj is not None:
                try:
                    obj.release()
                except Exception:
                    pass


# =============================================================================
# Fast Media I/O Helpers (PyAV Decode -> GPU -> ffmpeg Encode)
# =============================================================================

def find_binary(name):
    """Locate ffmpeg/ffprobe cleanly via PATH or standard Homebrew prefix."""
    found = shutil.which(name)
    if found:
        return found
    hb = os.path.join("/opt/homebrew/bin", name)
    if os.path.isfile(hb) and os.access(hb, os.X_OK):
        return hb
    return None


def resolve_exact_fps(vstream, input_path):
    """Determine exact rational CFR framerate (e.g. 60000/1001)."""
    for attr in ("average_rate", "guessed_rate", "base_rate"):
        rate = getattr(vstream, attr, None)
        if rate is not None and rate > 0:
            frac = Fraction(rate)
            # Sanity clamp against container timebase (e.g. 90000)
            if 1.0 <= float(frac) <= 240.0:
                return frac

    ffprobe = find_binary("ffprobe")
    if ffprobe:
        try:
            out = subprocess.check_output(
                [
                    ffprobe, "-v", "error",
                    "-select_streams", "v:0",
                    "-show_entries", "stream=avg_frame_rate,r_frame_rate",
                    "-of", "json", input_path,
                ],
                text=True,
            )
            info = json.loads(out)["streams"][0]
            for key in ("avg_frame_rate", "r_frame_rate"):
                r = info.get(key)
                if r and r != "0/0" and "/" in r:
                    n, d = map(int, r.split("/", 1))
                    if n > 0 and d > 0 and 1.0 <= n / d <= 240.0:
                        return Fraction(n, d)
        except Exception:
            pass

    return Fraction(60000, 1001)


def run_compositor(args):
    if _MISSING_DEPS:
        sys.stderr.write(
            f"Error: Missing required Python package(s): {', '.join(_MISSING_DEPS)}\n"
            f"Install with: pip install av moderngl numpy\n"
        )
        return 1

    input_path = os.path.abspath(args.input_path)
    output_path = os.path.abspath(args.output_path)
    if not os.path.isfile(input_path):
        sys.stderr.write(f"Error: Input file not found: {input_path}\n")
        return 1

    ffmpeg_bin = args.ffmpeg or find_binary("ffmpeg")
    if not ffmpeg_bin:
        sys.stderr.write("Error: 'ffmpeg' not found in PATH.\n")
        return 1

    # Build FX event list (Full-Timeline Mode vs Single-Clip Mode)
    base_chroma = max(0.0, min(1.0, float(args.base_chroma)))
    if args.timeline:
        if not os.path.isfile(args.timeline):
            sys.stderr.write(f"Error: Timeline JSON not found: {args.timeline}\n")
            return 1
        events = load_timeline_events(
            args.timeline,
            default_trans_dur=args.trans_dur,
            default_shake_dur=args.shake_dur,
        )
        mode_label = f"Full-Timeline ({len(events)} FX events)"
    else:
        trans = normalize_transition(args.transition)
        shake = normalize_shake(args.shake)
        chroma = max(0.0, min(1.0, float(args.chroma)))
        events = []
        if args.chroma_persist and chroma > 0.0:
            base_chroma = max(base_chroma, chroma)
            ev_chroma = 0.0
        else:
            ev_chroma = chroma
        if trans != "none" or shake != "none" or ev_chroma > 0.0:
            events.append({
                "t": max(0.0, float(args.trigger_at)),
                "transition": trans,
                "trans_dur": max(0.01, float(args.trans_dur)),
                "shake": shake,
                "shake_dur": max(0.01, float(args.shake_dur)),
                "chroma": ev_chroma,
                "chroma_dur": max(0.01, float(args.chroma_dur or args.trans_dur)),
                "spin_dir": 1.0,
                "seed": 0,
            })
        mode_label = (
            f"Single-Clip (transition={trans}, shake={shake}, chroma={chroma:.2f})"
        )

    out_dir = os.path.dirname(output_path)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    container = av.open(input_path)
    if not container.streams.video:
        container.close()
        sys.stderr.write(f"Error: No video stream found in {input_path}\n")
        return 1

    vstream = container.streams.video[0]
    cctx = getattr(vstream, "codec_context", None)
    if cctx is not None:
        cctx.thread_type = "AUTO"
        width = int(cctx.width)
        height = int(cctx.height)
    else:
        vstream.thread_type = "AUTO"
        width = int(vstream.width)
        height = int(vstream.height)
    fps_frac = resolve_exact_fps(vstream, input_path)
    fps_float = float(fps_frac)
    total_frames = int(vstream.frames or 0)

    compositor = GPUCompositor(
        width=width,
        height=height,
        glow=max(0.0, float(args.glow)),
        grain=max(0.0, min(0.3, float(args.grain))),
        glow_threshold=float(args.glow_threshold),
    )

    if not args.quiet:
        print(
            f"[gpu_compositor] GPU: {compositor.renderer_name} ({compositor.gl_version})\n"
            f"[gpu_compositor] Input: {width}x{height} @ {fps_frac.numerator}/{fps_frac.denominator} "
            f"({fps_float:.3f} fps) | Mode: {mode_label}\n"
            f"[gpu_compositor] Pass 2: glow={args.glow:.2f} (thresh={args.glow_threshold:.2f}), "
            f"grain={args.grain:.3f}, base_chroma={base_chroma:.2f}"
        )

    ffmpeg_cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-f", "rawvideo",
        "-pix_fmt", "rgb24",
        "-s", f"{width}x{height}",
        "-r", f"{fps_frac.numerator}/{fps_frac.denominator}",
        "-i", "pipe:0",
        "-i", input_path,
        "-map", "0:v:0",
        "-map", "1:a?",
        "-c:a", "copy",
        "-c:v", "libx264",
        "-crf", str(args.crf),
        "-preset", str(args.preset),
        "-pix_fmt", "yuv420p",
        "-colorspace", "bt709",
        "-color_primaries", "bt709",
        "-color_trc", "bt709",
        "-movflags", "+faststart",
        output_path,
    ]

    proc = subprocess.Popen(
        ffmpeg_cmd,
        stdin=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    frame_idx = 0
    t_start = time.perf_counter()
    gpu_time_acc = 0.0
    stderr_text = ""

    try:
        for frame in container.decode(vstream):
            rgb = frame.to_ndarray(format="rgb24")
            t_sec = frame_idx / fps_float
            fx = evaluate_frame_fx(t_sec, events, base_chroma=base_chroma)

            tg0 = time.perf_counter()
            out_bytes = compositor.process_frame(rgb, fx, frame_idx)
            gpu_time_acc += time.perf_counter() - tg0

            try:
                proc.stdin.write(out_bytes)
            except BrokenPipeError:
                break

            frame_idx += 1
            if not args.quiet and frame_idx % 120 == 0:
                elapsed = time.perf_counter() - t_start
                pct = f" ({100.0 * frame_idx / total_frames:.1f}%)" if total_frames > 0 else ""
                print(
                    f"[gpu_compositor] Processed {frame_idx} frames{pct} | "
                    f"pipeline: {frame_idx / max(elapsed, 1e-6):.1f} fps",
                    flush=True,
                )
    finally:
        container.close()
        compositor.release()
        if proc.stdin:
            try:
                proc.stdin.close()
            except Exception:
                pass
        stderr_bytes = proc.stderr.read() if proc.stderr else b""
        if proc.stderr:
            try:
                proc.stderr.close()
            except Exception:
                pass
        rc = proc.wait()
        stderr_text = stderr_bytes.decode("utf-8", errors="replace").strip()

    if rc != 0:
        sys.stderr.write(f"Error: ffmpeg exited with status {rc}:\n{stderr_text}\n")
        return rc

    elapsed_total = time.perf_counter() - t_start
    pipe_fps = frame_idx / max(elapsed_total, 1e-6)
    gpu_fps = frame_idx / max(gpu_time_acc, 1e-6)

    if not args.quiet:
        print(
            f"[gpu_compositor] Done: {frame_idx} frames -> {output_path}\n"
            f"[gpu_compositor] Throughput: {pipe_fps:.1f} fps end-to-end "
            f"({elapsed_total:.2f}s total) | GPU shader+readback: {gpu_fps:.1f} fps "
            f"({gpu_time_acc:.2f}s)"
        )
    return 0


def build_arg_parser():
    p = argparse.ArgumentParser(
        description="Apple Silicon / OpenGL 4.1 GPU Shader VFX Compositor (PyAV + ModernGL GLSL).",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    p.add_argument("--in", dest="input_path", required=True, help="Input video file path.")
    p.add_argument("--out", dest="output_path", required=True, help="Output MP4 file path.")
    p.add_argument(
        "--timeline",
        default=None,
        help="Full-Timeline Mode JSON (cut_list.json with 'cuts' OR explicit 'events' list).",
    )

    # Single-Clip Mode FX controls
    p.add_argument(
        "--transition",
        default="none",
        choices=VALID_TRANSITIONS,
        help="Single-Clip entry transition preset.",
    )
    p.add_argument(
        "--trans-dur",
        type=float,
        default=0.22,
        help="Default entry transition duration in seconds.",
    )
    p.add_argument(
        "--shake",
        default="none",
        choices=VALID_SHAKES,
        help="Single-Clip Sapphire-style damped camera shake preset.",
    )
    p.add_argument(
        "--shake-dur",
        type=float,
        default=0.32,
        help="Default damped shake duration in seconds.",
    )
    p.add_argument(
        "--chroma",
        type=float,
        default=0.0,
        help="Single-Clip radial chromatic aberration intensity (0.0..1.0).",
    )
    p.add_argument(
        "--chroma-dur",
        type=float,
        default=None,
        help="Single-Clip chroma decay duration in seconds (defaults to --trans-dur).",
    )
    p.add_argument(
        "--chroma-persist",
        action="store_true",
        help="Apply --chroma persistently across the entire clip instead of decaying on entry.",
    )
    p.add_argument(
        "--base-chroma",
        type=float,
        default=0.0,
        help="Persistent subtle edge chromatic aberration applied across all frames (0.0..1.0).",
    )
    p.add_argument(
        "--trigger-at",
        type=float,
        default=0.0,
        help="Single-Clip FX trigger timestamp in seconds.",
    )

    # Global Pass 2 Deep Glow & Filmic Grain controls
    p.add_argument(
        "--glow",
        type=float,
        default=0.0,
        help="Multi-pass Deep Glow / optical halation intensity (0.0..1.0; recommended 0.20..0.35).",
    )
    p.add_argument(
        "--glow-threshold",
        type=float,
        default=0.65,
        help="Deep Glow specular highlight luminance threshold (soft-knee ramp).",
    )
    p.add_argument(
        "--grain",
        type=float,
        default=0.0,
        help="Subtle animated filmic grain intensity (0.0..0.3; recommended 0.02..0.05).",
    )

    # Encoding & runtime options
    p.add_argument("--crf", type=int, default=18, help="H.264 CRF quality.")
    p.add_argument("--preset", default="fast", help="libx264 encoder preset.")
    p.add_argument("--ffmpeg", default=None, help="Optional explicit path to ffmpeg binary.")
    p.add_argument("--quiet", action="store_true", help="Suppress progress output.")
    return p


def main(argv=None):
    parser = build_arg_parser()
    args = parser.parse_args(argv)
    return run_compositor(args)


if __name__ == "__main__":
    sys.exit(main())
