#!/usr/bin/env python3
"""
Pro Sound Design & Audio Filter Engine for Beat-Synced Music Video Edits.

Zero external SFX sample files and zero extra dependencies beyond stdlib,
numpy, scipy, and ffmpeg/ffprobe.

Features:
- Music Track Filter Automation:
  * muffle    : Smooth 4th-order Butterworth swept LPF ("underwater muffle")
                with subtle loudness dip and instant 5ms de-click snap-open on
                the drop frame.
  * tape_stop : Smooth cubic-interpolated playback pitch deceleration
                (1.0x -> 0.12x) with click-free resume.
  * silence   : Click-free tapered literal 0.0 dead-silence vacuum pocket
                (e.g. 80-120ms pre-drop; optionally mutes bleeding SFX too).
  * bass_boost: Smoothly crossfaded warm low-shelf bass boost (<=95Hz) +
                optional vocal presence (~3.5kHz) over heavy drop windows.
- 7 Procedurally Synthesized, Phone-Speaker-Audible SFX Layers (peaked dead-on t):
  * riser     : Clean warm dark in-key tonal sub-synth pitch-rise + filtered
                hall swell (style="tonal", default, zero white-noise hiss) or
                classic swept bandpass noise (style="noise").
  * sub_drop  : Exponential 808 pitch-sweep sine (105Hz -> 34Hz) + tanh harmonic
                warmth for phone speakers + tight 8ms punch transient.
  * reverb_hit: Impact transient + shimmering stereo atmospheric wash tail.
  * shutter   : Realistic dual-transient mechanical camera shutter click
                (primary curtain snap + 38ms mirror-slap + woody body).
  * scratch   : Crisp DJ vinyl record scratch + pitch-crash digital glitch rip
                for scroll-stopping fakeout intros.
  * tick      : Crisp metallic countdown tick (style="countdown") or industrial
                metallic blade-cock transient (style="blade").
  * whoosh    : Dual-layered swept bandpass pink noise + crisp mid-high metallic
                swish + warm air body (available explicitly or via --include-whoosh).
- Auto-Cue Extraction (--manifest cut_list.json --auto-sfx):
  * Swish-free by default: does NOT spam whoosh on whip/zoom/spin cuts unless
    --include-whoosh is explicitly passed.
  * type == "still" -> shutter
  * pulse == "drop_kick" or major-drop flash -> sub_drop (+ optional 1.4s tonal
    riser leading into the first major drop)
  * Minimum per-type spacing prevents cluttered mixes; --sfx-gain trims all SFX.
- Clean Broadcast Mastering:
  * float32 mixing, soft-knee lookahead peak limiter capped strictly at -1.0 dBFS
    (0 digital clipping), summary table, and 48kHz stereo encoding (.m4a/.mp3/.wav).

Usage:
  mix_audio_fx.py --audio song.m4a --out audio_fx.m4a \
    [--manifest cut_list.json --auto-sfx [--include-whoosh]] \
    [--fx-json audio_fx.json] [--sfx-gain 0.0] [--dump-cues rendered_cues.json]
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys

sys.dont_write_bytecode = True

import numpy as np
from scipy import interpolate, ndimage, signal

SAMPLE_RATE = 48000
CHANNELS = 2
LIMITER_CEILING_DB = -1.0
LIMITER_CEILING_LIN = 10.0 ** (LIMITER_CEILING_DB / 20.0)

FILTER_TYPES = {"muffle", "tape_stop", "silence", "bass_boost"}
SFX_TYPES = {"whoosh", "shutter", "sub_drop", "riser", "reverb_hit", "scratch", "tick"}
ALL_CUE_TYPES = FILTER_TYPES | SFX_TYPES

# Default minimum spacing (seconds) between auto-generated SFX of the same type
DEFAULT_AUTO_MIN_GAP = {
    "whoosh": 0.28,
    "shutter": 0.14,
    "sub_drop": 1.60,
    "riser": 4.00,
    "reverb_hit": 1.50,
    "scratch": 1.00,
    "tick": 0.12,
}

# Drop keywords used when identifying major drops on "flash" transitions
DROP_KEYWORDS = ("drop", "chorus", "hook", "climax", "impact", "boom", "beat_drop")


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


def db_to_lin(db):
    return float(10.0 ** (float(db) / 20.0))


def lin_to_db(val, floor_db=-120.0):
    v = float(val)
    if v <= 0.0:
        return floor_db
    return max(floor_db, 20.0 * math.log10(v))


def make_rng(tag, seed_override=None):
    if seed_override is not None:
        seed = int(seed_override) & 0xFFFFFFFF
    else:
        digest = hashlib.blake2b(tag.encode("utf-8"), digest_size=8).digest()
        seed = int.from_bytes(digest, "little") & 0xFFFFFFFF
    return np.random.default_rng(seed)


def decode_audio(path, start_sec=None, duration_sec=None):
    """Decode any audio/video file to stereo 48kHz float32 numpy array (N, 2)."""
    require_bin("ffmpeg")
    if not os.path.exists(path):
        raise FileNotFoundError(f"Input audio not found: {path}")

    cmd = ["ffmpeg", "-v", "error"]
    if start_sec is not None and start_sec > 0.0:
        cmd += ["-ss", f"{float(start_sec):.6f}"]
    cmd += ["-i", path]
    if duration_sec is not None and duration_sec > 0.0:
        cmd += ["-t", f"{float(duration_sec):.6f}"]
    cmd += [
        "-vn",
        "-f", "f32le",
        "-acodec", "pcm_f32le",
        "-ar", str(SAMPLE_RATE),
        "-ac", str(CHANNELS),
        "pipe:1",
    ]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg decode failed ({proc.returncode}): {err}")

    raw = proc.stdout
    usable = len(raw) - (len(raw) % (4 * CHANNELS))
    if usable <= 0:
        raise RuntimeError(f"Decoded 0 audio samples from: {path}")
    arr = np.frombuffer(raw[:usable], dtype="<f4").reshape(-1, CHANNELS).copy()
    return arr


def encode_audio(audio, out_path, bitrate="256k"):
    """Encode stereo 48kHz float32 array (N, 2) via ffmpeg based on output extension."""
    require_bin("ffmpeg")
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir and not os.path.exists(out_dir):
        os.makedirs(out_dir, exist_ok=True)

    ext = os.path.splitext(out_path)[1].lower()
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-f", "f32le",
        "-acodec", "pcm_f32le",
        "-ar", str(SAMPLE_RATE),
        "-ac", str(CHANNELS),
        "-i", "pipe:0",
        "-ar", str(SAMPLE_RATE),
        "-ac", str(CHANNELS),
    ]
    if ext in (".m4a", ".mp4", ".mov"):
        cmd += ["-c:a", "aac", "-b:a", bitrate, "-movflags", "+faststart"]
    elif ext == ".aac":
        cmd += ["-c:a", "aac", "-b:a", bitrate]
    elif ext == ".mp3":
        cmd += ["-c:a", "libmp3lame", "-b:a", bitrate]
    elif ext == ".wav":
        cmd += ["-c:a", "pcm_s24le"]
    elif ext == ".flac":
        cmd += ["-c:a", "flac"]
    else:
        cmd += ["-c:a", "aac", "-b:a", bitrate]
    cmd.append(out_path)

    pcm = np.ascontiguousarray(audio, dtype="<f4").tobytes()
    proc = subprocess.run(cmd, input=pcm, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"ffmpeg encode failed ({proc.returncode}): {err}")


# ---------------------------------------------------------------------------
# Noise & Filtering Primitives
# ---------------------------------------------------------------------------

def generate_pink_noise_stereo(n_samples, rng, width=0.55):
    """Generate stereo pink noise (1/sqrt(f) power spectral slope) with controllable width."""
    n_fft = 1 << (max(16, n_samples - 1)).bit_length()
    freqs = np.fft.rfftfreq(n_fft, d=1.0 / SAMPLE_RATE)
    # 1/sqrt(f) amplitude shaping with clean roll-off above 20Hz
    scale = np.zeros_like(freqs)
    nz = freqs > 0.0
    scale[nz] = 1.0 / np.sqrt(np.maximum(freqs[nz], 25.0))
    scale[0] = 0.0

    def _one_channel():
        w = rng.standard_normal(n_fft)
        spec = np.fft.rfft(w) * scale
        y = np.fft.irfft(spec, n=n_fft)[:n_samples]
        peak = float(np.max(np.abs(y)))
        if peak > 1e-12:
            y = y / peak
        return y

    mid = _one_channel()
    side = _one_channel()
    left = mid + width * side
    right = mid - width * side
    stereo = np.stack([left, right], axis=1)
    peak = float(np.max(np.abs(stereo)))
    if peak > 1e-12:
        stereo /= peak
    return stereo


def generate_white_noise_stereo(n_samples, rng, width=0.5):
    """Generate stereo white noise with controllable stereo width."""
    mid = rng.standard_normal(n_samples)
    side = rng.standard_normal(n_samples)
    stereo = np.stack([mid + width * side, mid - width * side], axis=1)
    peak = float(np.max(np.abs(stereo)))
    if peak > 1e-12:
        stereo /= peak
    return stereo


def biquad_bandpass_sos(fc_hz, q, sr=SAMPLE_RATE):
    """Constant-skirt/0dB-peak RBJ biquad bandpass filter as a single SOS row."""
    nyq = 0.5 * sr
    fc = float(np.clip(fc_hz, 30.0, nyq * 0.94))
    q = max(0.35, float(q))
    w0 = 2.0 * math.pi * fc / sr
    alpha = math.sin(w0) / (2.0 * q)
    cos_w0 = math.cos(w0)

    b0 = alpha
    b1 = 0.0
    b2 = -alpha
    a0 = 1.0 + alpha
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha

    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_low_shelf_sos(fc_hz, gain_db, slope=0.90, sr=SAMPLE_RATE):
    """RBJ Audio EQ Cookbook low-shelf biquad filter as a single SOS row."""
    nyq = 0.5 * sr
    fc = float(np.clip(fc_hz, 25.0, nyq * 0.90))
    slope = float(np.clip(slope, 0.20, 1.00))
    amp = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * fc / sr
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    radicand = max(1e-6, (amp + 1.0 / amp) * (1.0 / slope - 1.0) + 2.0)
    alpha = (sin_w0 / 2.0) * math.sqrt(radicand)
    sq_a = 2.0 * math.sqrt(amp) * alpha

    b0 = amp * ((amp + 1.0) - (amp - 1.0) * cos_w0 + sq_a)
    b1 = 2.0 * amp * ((amp - 1.0) - (amp + 1.0) * cos_w0)
    b2 = amp * ((amp + 1.0) - (amp - 1.0) * cos_w0 - sq_a)
    a0 = (amp + 1.0) + (amp - 1.0) * cos_w0 + sq_a
    a1 = -2.0 * ((amp - 1.0) + (amp + 1.0) * cos_w0)
    a2 = (amp + 1.0) + (amp - 1.0) * cos_w0 - sq_a
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def rbj_peaking_eq_sos(fc_hz, gain_db, q=1.15, sr=SAMPLE_RATE):
    """RBJ Audio EQ Cookbook peaking EQ biquad filter as a single SOS row."""
    nyq = 0.5 * sr
    fc = float(np.clip(fc_hz, 40.0, nyq * 0.92))
    q = max(0.25, float(q))
    amp = 10.0 ** (float(gain_db) / 40.0)
    w0 = 2.0 * math.pi * fc / sr
    cos_w0 = math.cos(w0)
    sin_w0 = math.sin(w0)
    alpha = sin_w0 / (2.0 * q)

    b0 = 1.0 + alpha * amp
    b1 = -2.0 * cos_w0
    b2 = 1.0 - alpha * amp
    a0 = 1.0 + alpha / amp
    a1 = -2.0 * cos_w0
    a2 = 1.0 - alpha / amp
    return np.array([[b0 / a0, b1 / a0, b2 / a0, 1.0, a1 / a0, a2 / a0]], dtype=np.float64)


def swept_bandpass_ola(stereo, fc_curve, q_curve, hop=128):
    """Click-free 50%-overlap Hann OLA time-varying bandpass filter on stereo audio."""
    n = stereo.shape[0]
    win_len = hop * 2
    preroll = min(512, max(128, hop * 2))
    # Pad input with zeros on both sides for exact boundary alignment
    padded = np.pad(stereo.astype(np.float64), ((preroll + hop, win_len), (0, 0)), mode="constant")
    out = np.zeros((n + win_len, 2), dtype=np.float64)
    w_sum = np.zeros(n + win_len, dtype=np.float64)
    hann = np.hanning(win_len).astype(np.float64)

    pos = 0
    while pos < n:
        center = min(n - 1, pos + hop)
        fc = float(fc_curve[center])
        q = float(q_curve[center]) if np.ndim(q_curve) > 0 else float(q_curve)
        sos = biquad_bandpass_sos(fc, q)
        # Include preroll so IIR reaches steady state before Hann window begins
        p_start = pos + hop
        seg = padded[p_start : p_start + preroll + win_len]
        filt = signal.sosfilt(sos, seg, axis=0)[preroll:]
        out[pos : pos + win_len] += filt * hann[:, None]
        w_sum[pos : pos + win_len] += hann
        pos += hop

    # Trim and normalize by Hann overlap weight
    out = out[:n]
    w_sum = np.maximum(w_sum[:n], 1e-6)
    return out / w_sum[:, None]


def swept_butter_lpf_ola(stereo_seg, fc_curve, order=4, hop=256):
    """Click-free 50%-overlap Hann OLA time-varying 4th-order Butterworth LPF."""
    n = stereo_seg.shape[0]
    win_len = hop * 2
    preroll = 512
    nyq = 0.5 * SAMPLE_RATE

    padded = np.pad(stereo_seg.astype(np.float64), ((preroll, win_len), (0, 0)), mode="edge")
    out = np.zeros((n + win_len, 2), dtype=np.float64)
    w_sum = np.zeros(n + win_len, dtype=np.float64)
    hann = np.hanning(win_len).astype(np.float64)

    pos = 0
    while pos < n:
        center = min(n - 1, pos + hop)
        fc = float(np.clip(fc_curve[center], 60.0, nyq * 0.96))
        if fc >= nyq * 0.94:
            filt = padded[pos + preroll : pos + preroll + win_len]
        else:
            sos = signal.butter(order, fc / nyq, btype="low", output="sos")
            seg = padded[pos : pos + preroll + win_len]
            filt = signal.sosfilt(sos, seg, axis=0)[preroll:]
        out[pos : pos + win_len] += filt * hann[:, None]
        w_sum[pos : pos + win_len] += hann
        pos += hop

    out = out[:n]
    w_sum = np.maximum(w_sum[:n], 1e-6)
    return out / w_sum[:, None]


# ---------------------------------------------------------------------------
# 1. Music Track Filter Automation
# ---------------------------------------------------------------------------

def apply_muffle_cue(music, cue):
    """
    Underwater 4th-order Butterworth LPF automation:
    - Smoothly sweeps 20kHz -> cutoff_hz over sweep_in seconds
    - Holds muffled warmth + dip_db during [start + sweep_in, end]
    - Snaps INSTANTLY back to full-spectrum 20kHz dead-on `end` with a 5ms de-click ramp
    """
    n_total = music.shape[0]
    dur_total = n_total / SAMPLE_RATE

    start = max(0.0, float(cue.get("start", 0.0)))
    end = min(dur_total, float(cue.get("end", start)))
    if end - start < 0.02:
        return music

    cutoff_hz = float(np.clip(cue.get("cutoff_hz", 580.0), 80.0, 18000.0))
    dip_db = float(cue.get("dip_db", -2.5))
    sweep_in = float(cue.get("sweep_in", 0.4))
    sweep_in = float(np.clip(sweep_in, 0.015, max(0.015, (end - start) * 0.9)))
    snap_ms = float(np.clip(cue.get("snap_ms", 5.0), 1.5, 25.0))
    order = int(cue.get("order", 4))

    i_start = int(round(start * SAMPLE_RATE))
    i_end = int(round(end * SAMPLE_RATE))
    i_sweep_end = min(i_end, i_start + int(round(sweep_in * SAMPLE_RATE)))
    snap_len = max(8, int(round((snap_ms / 1000.0) * SAMPLE_RATE)))
    i_snap_end = min(n_total, i_end + snap_len)

    # Extra context before i_start so Butterworth filters are already settled
    ctx = min(i_start, 2048)
    work_end = i_snap_end
    if work_end <= i_start:
        return music

    seg_len = work_end - i_start
    wet = np.empty((seg_len, 2), dtype=np.float64)

    # Part A: Swept LPF during [i_start, i_sweep_end] (+ small tail for crossfade into hold)
    xfade_hold = min(512, max(64, (i_end - i_sweep_end) // 2)) if i_end > i_sweep_end else 0
    sweep_len = (i_sweep_end - i_start) + xfade_hold
    if sweep_len > 0:
        u = np.linspace(0.0, 1.0, max(1, i_sweep_end - i_start), dtype=np.float64)
        # Smoothstep easing in log-frequency space: 20kHz -> cutoff_hz
        ease = u * u * (3.0 - 2.0 * u)
        fc_start = 20000.0
        fc_sweep = fc_start * ((cutoff_hz / fc_start) ** ease)
        if xfade_hold > 0:
            fc_sweep = np.concatenate([fc_sweep, np.full(xfade_hold, cutoff_hz, dtype=np.float64)])
        # Feed with pre-context so block 0 has real audio before i_start
        src_sweep = music[i_start - ctx : i_start + sweep_len].astype(np.float64)
        fc_full = np.concatenate([np.full(ctx, fc_start, dtype=np.float64), fc_sweep])
        filt_sweep = swept_butter_lpf_ola(src_sweep, fc_full, order=order, hop=256)[ctx:]
        wet[:sweep_len] = filt_sweep

    # Part B: Continuous steady 4th-order Butterworth hold through i_snap_end
    nyq = 0.5 * SAMPLE_RATE
    sos_hold = signal.butter(order, cutoff_hz / nyq, btype="low", output="sos")
    hold_src_start = max(0, i_sweep_end - 2048)
    hold_src = music[hold_src_start:work_end].astype(np.float64)
    hold_filt_full = signal.sosfilt(sos_hold, hold_src, axis=0)
    hold_offset = i_sweep_end - hold_src_start
    hold_filt = hold_filt_full[hold_offset:]

    if i_sweep_end < work_end:
        tail_start = i_sweep_end - i_start
        if xfade_hold > 0 and tail_start + xfade_hold <= seg_len:
            t_xf = np.linspace(0.0, 1.0, xfade_hold, dtype=np.float64)
            w_hold = 0.5 - 0.5 * np.cos(math.pi * t_xf)
            wet[tail_start : tail_start + xfade_hold] = (
                wet[tail_start : tail_start + xfade_hold] * (1.0 - w_hold[:, None])
                + hold_filt[:xfade_hold] * w_hold[:, None]
            )
            wet[tail_start + xfade_hold :] = hold_filt[xfade_hold:]
        else:
            wet[tail_start:] = hold_filt

    # Build wet/dry mix envelope and dip gain envelope
    mix_env = np.ones(seg_len, dtype=np.float64)
    gain_db_env = np.full(seg_len, dip_db, dtype=np.float64)

    # Soft 15ms entry blend at i_start (transparent -> swept wet)
    entry_len = min(int(round(0.015 * SAMPLE_RATE)), max(1, i_sweep_end - i_start))
    if entry_len > 1:
        t_in = np.linspace(0.0, 1.0, entry_len, dtype=np.float64)
        mix_env[:entry_len] = 0.5 - 0.5 * np.cos(math.pi * t_in)

    # Smooth loudness dip over sweep_in
    n_sw = i_sweep_end - i_start
    if n_sw > 1:
        t_sw = np.linspace(0.0, 1.0, n_sw, dtype=np.float64)
        ease_sw = t_sw * t_sw * (3.0 - 2.0 * t_sw)
        gain_db_env[:n_sw] = dip_db * ease_sw

    # Instant crisp snap-open dead-on `end` with 5ms de-click raised-cosine ramp
    snap_rel_start = i_end - i_start
    snap_actual = seg_len - snap_rel_start
    if snap_actual > 0:
        t_snap = np.linspace(0.0, 1.0, snap_actual, dtype=np.float64)
        snap_down = 0.5 + 0.5 * np.cos(math.pi * t_snap)  # 1 -> 0
        mix_env[snap_rel_start:] = snap_down
        gain_db_env[snap_rel_start:] = dip_db * snap_down

    gain_lin = np.power(10.0, gain_db_env / 20.0)
    dry_seg = music[i_start:work_end].astype(np.float64)
    blended = (dry_seg * (1.0 - mix_env[:, None]) + wet * mix_env[:, None]) * gain_lin[:, None]

    out = music.copy()
    out[i_start:work_end] = blended.astype(np.float32)
    return out


def apply_tape_stop_cue(music, cue):
    """
    Smooth cubic-interpolated tape-stop pitch dive (1.0x -> end_rate) over `dur`,
    followed by a click-free resume at `start + dur`.
    """
    n_total = music.shape[0]
    dur_total = n_total / SAMPLE_RATE

    start = max(0.0, float(cue.get("start", 0.0)))
    dur = float(cue.get("dur", 0.45))
    end_rate = float(np.clip(cue.get("end_rate", 0.12), 0.02, 0.85))
    curve = float(np.clip(cue.get("curve", 1.0), 0.5, 2.5))
    fade_out_ms = float(np.clip(cue.get("fade_out_ms", 14.0), 2.0, 60.0))
    resume_ms = float(np.clip(cue.get("resume_ms", 8.0), 2.0, 40.0))

    if start >= dur_total - 0.02 or dur < 0.04:
        return music

    i_start = int(round(start * SAMPLE_RATE))
    i_end = min(n_total, int(round((start + dur) * SAMPLE_RATE)))
    n_seg = i_end - i_start
    if n_seg < 32:
        return music

    # Instantaneous playback speed decelerating 1.0 -> end_rate
    u = np.linspace(0.0, 1.0, n_seg, dtype=np.float64)
    rates = 1.0 - (1.0 - end_rate) * np.power(u, curve)
    # Integrate playback position starting at exact offset 0.0 (continuous at i_start!)
    read_pos = np.empty(n_seg, dtype=np.float64)
    read_pos[0] = 0.0
    if n_seg > 1:
        read_pos[1:] = np.cumsum(0.5 * (rates[:-1] + rates[1:]))

    max_need = int(math.ceil(read_pos[-1])) + 4
    src_lo = max(0, i_start - 2)
    src_hi = min(n_total, i_start + max_need)
    src = music[src_lo:src_hi].astype(np.float64)
    x_src = np.arange(src_lo - i_start, src_hi - i_start, dtype=np.float64)
    if len(x_src) < 4:
        return music

    cs = interpolate.CubicSpline(x_src, src, axis=0, extrapolate=True)
    warped = cs(read_pos)

    # Gentle micro-fade at the very tail of the stop so there's zero DC step
    fo_len = min(n_seg // 3, max(8, int(round((fade_out_ms / 1000.0) * SAMPLE_RATE))))
    if fo_len > 1:
        t_fo = np.linspace(0.0, 1.0, fo_len, dtype=np.float64)
        warped[-fo_len:] *= (0.5 + 0.5 * np.cos(math.pi * t_fo))[:, None]

    out = music.copy()
    out[i_start:i_end] = warped.astype(np.float32)

    # Clean micro-fade-in on resume right at i_end
    res_len = min(n_total - i_end, max(8, int(round((resume_ms / 1000.0) * SAMPLE_RATE))))
    if res_len > 1:
        t_res = np.linspace(0.0, 1.0, res_len, dtype=np.float64)
        ramp = (0.5 - 0.5 * np.cos(math.pi * t_res)).astype(np.float32)
        out[i_end : i_end + res_len] *= ramp[:, None]

    return out


def apply_silence_cue(audio, cue):
    """
    Carve a click-free tapered literal 0.0 dead-silence vacuum pocket over
    [start, end). Supports `fade_ms` (default 3.0ms) as well as optional
    `fade_out_ms` / `fade_in_ms` overrides. Preserves input array dtype.
    """
    n_total = audio.shape[0]
    dur_total = n_total / SAMPLE_RATE

    start = max(0.0, float(cue.get("start", 0.0)))
    end = min(dur_total, float(cue.get("end", start)))
    if end <= start:
        return audio

    fade_ms = float(np.clip(cue.get("fade_ms", 3.0), 0.0, 50.0))
    fade_out_ms = float(np.clip(cue.get("fade_out_ms", fade_ms), 0.0, 50.0))
    fade_in_ms = float(np.clip(cue.get("fade_in_ms", fade_ms), 0.0, 50.0))

    i0 = max(0, min(n_total, int(round(start * SAMPLE_RATE))))
    i1 = max(0, min(n_total, int(round(end * SAMPLE_RATE))))
    if i1 <= i0:
        return audio

    fo = min(i0, int(round((fade_out_ms / 1000.0) * SAMPLE_RATE)))
    fi = min(n_total - i1, int(round((fade_in_ms / 1000.0) * SAMPLE_RATE)))

    out = audio.copy()
    if fo > 1:
        u = np.linspace(0.0, 1.0, fo, dtype=np.float64)
        ramp_out = (0.5 + 0.5 * np.cos(math.pi * u)).astype(out.dtype)
        out[i0 - fo : i0] *= ramp_out[:, None]
    out[i0:i1] = 0.0
    if fi > 1:
        u = np.linspace(0.0, 1.0, fi, dtype=np.float64)
        ramp_in = (0.5 - 0.5 * np.cos(math.pi * u)).astype(out.dtype)
        out[i1 : i1 + fi] *= ramp_in[:, None]
    return out


def apply_bass_boost_cue(music, cue):
    """
    Smoothly apply a warm RBJ low-shelf bass boost (<= freq_hz) plus optional
    crisp vocal presence (~3.5kHz) over [start, end], crossfaded over `fade_ms`
    at both edges for zero-click drop/drum-break emphasis.
    """
    n_total = music.shape[0]
    dur_total = n_total / SAMPLE_RATE

    start = max(0.0, float(cue.get("start", 0.0)))
    end = min(dur_total, float(cue.get("end", start)))
    if end - start < 0.01:
        return music

    gain_db = float(np.clip(cue.get("gain_db", 3.0), -12.0, 12.0))
    freq_hz = float(np.clip(cue.get("freq_hz", 95.0), 35.0, 400.0))
    presence_db = float(np.clip(cue.get("presence_db", 0.8), -9.0, 9.0))
    presence_hz = float(np.clip(cue.get("presence_hz", 3500.0), 800.0, 12000.0))
    fade_ms = float(np.clip(cue.get("fade_ms", 35.0), 2.0, 500.0))

    if abs(gain_db) < 1e-4 and abs(presence_db) < 1e-4:
        return music

    i_start = max(0, min(n_total, int(round(start * SAMPLE_RATE))))
    i_end = max(0, min(n_total, int(round(end * SAMPLE_RATE))))
    seg_len = i_end - i_start
    if seg_len < 16:
        return music

    nyq = 0.5 * SAMPLE_RATE
    sos_list = [signal.butter(2, 28.0 / nyq, btype="high", output="sos")]
    if abs(gain_db) >= 1e-4:
        sos_list.append(rbj_low_shelf_sos(freq_hz, gain_db, slope=0.90))
    if abs(presence_db) >= 1e-4:
        sos_list.append(rbj_peaking_eq_sos(presence_hz, presence_db, q=1.15))
    sos_all = np.vstack(sos_list)

    # Pre-roll context so biquad filters settle cleanly before i_start
    ctx = min(i_start, 4096)
    src = music[i_start - ctx : i_end].astype(np.float64)
    wet = signal.sosfilt(sos_all, src, axis=0)[ctx:]
    dry = src[ctx:]

    w = np.ones(seg_len, dtype=np.float64)
    fade_n = int(round((fade_ms / 1000.0) * SAMPLE_RATE))
    fade_in_n = min(fade_n, seg_len // 2)
    fade_out_n = min(fade_n, seg_len - fade_in_n)
    if fade_in_n > 1:
        u_in = np.linspace(0.0, 1.0, fade_in_n, dtype=np.float64)
        w[:fade_in_n] = 0.5 - 0.5 * np.cos(math.pi * u_in)
    if fade_out_n > 1:
        u_out = np.linspace(0.0, 1.0, fade_out_n, dtype=np.float64)
        w[-fade_out_n:] = 0.5 + 0.5 * np.cos(math.pi * u_out)

    blended = dry * (1.0 - w[:, None]) + wet * w[:, None]
    out = music.copy()
    out[i_start:i_end] = blended.astype(np.float32)
    return out


# ---------------------------------------------------------------------------
# 2. Procedurally Synthesized Phone-Speaker-Audible SFX Layers
# ---------------------------------------------------------------------------

def _normalize_peak(buf):
    peak = float(np.max(np.abs(buf)))
    if peak > 1e-12:
        return buf / peak
    return buf


def _tame_noise_crest(buf, drive=2.2, pct=98.5):
    """Gently tame stray Gaussian spikes so procedural SFX match commercial sample-pack loudness."""
    ref = float(np.percentile(np.abs(buf), pct))
    if ref <= 1e-12:
        return buf
    return np.tanh(drive * (buf / ref)) / math.tanh(drive)


def synth_whoosh(cue, rng):
    """
    Dual-layered airy swept bandpass pink noise (300Hz -> 3800Hz -> 600Hz)
    + crisp mid-high metallic swish (1800-4500Hz) + warm low-mid push.
    Peaked DEAD-ON `t`. Returns (stereo_float64, peak_offset_samples).
    """
    dur = float(np.clip(cue.get("dur", 0.32), 0.10, 1.50))
    n = max(64, int(round(dur * SAMPLE_RATE)))
    peak_idx = int(round(0.52 * n))
    peak_idx = max(16, min(n - 16, peak_idx))

    # Normalized timeline relative to peak: u_rise in [0, 1], u_fall in [0, 1]
    u_rise = np.linspace(0.0, 1.0, peak_idx, dtype=np.float64)
    u_fall = np.linspace(0.0, 1.0, n - peak_idx, dtype=np.float64)

    # Layer 1: Swept bandpass pink noise (300Hz -> 3800Hz -> 600Hz)
    fc_rise_1 = 300.0 * ((3800.0 / 300.0) ** (u_rise ** 1.35))
    fc_fall_1 = 3800.0 * ((600.0 / 3800.0) ** (u_fall ** 0.85))
    fc1 = np.concatenate([fc_rise_1, fc_fall_1])
    q1 = np.concatenate([
        1.5 + 1.2 * (u_rise ** 1.2),
        2.7 - 1.0 * u_fall,
    ])
    pink = generate_pink_noise_stereo(n, rng, width=0.62)
    layer1 = _tame_noise_crest(swept_bandpass_ola(pink, fc1, q1, hop=128), drive=2.4)

    # Layer 2: Crisp mid-high metallic swish (1800Hz -> 4500Hz -> 2000Hz)
    fc_rise_2 = 1800.0 * ((4500.0 / 1800.0) ** (u_rise ** 1.2))
    fc_fall_2 = 4500.0 * ((2000.0 / 4500.0) ** (u_fall ** 0.9))
    fc2 = np.concatenate([fc_rise_2, fc_fall_2])
    q2 = np.full(n, 2.8, dtype=np.float64)
    bright = generate_white_noise_stereo(n, rng, width=0.72)
    layer2 = swept_bandpass_ola(bright, fc2, q2, hop=128)
    # Subtle short metallic comb coloration (delay ~0.85ms) for whip-blade snap
    comb_d = int(round(0.00085 * SAMPLE_RATE))
    if n > comb_d:
        layer2[comb_d:] = layer2[comb_d:] + 0.40 * layer2[:-comb_d]
    layer2 = _tame_noise_crest(layer2, drive=2.5)

    # Layer 3: Warm low-mid air push (180-580Hz)
    sos_body = signal.butter(
        2, [180.0 / (0.5 * SAMPLE_RATE), 580.0 / (0.5 * SAMPLE_RATE)], btype="band", output="sos"
    )
    layer3 = _tame_noise_crest(signal.sosfilt(sos_body, pink, axis=0), drive=2.0)

    # Amplitude envelopes peaking strictly dead-on peak_idx
    env_main = np.concatenate([
        np.sin(0.5 * math.pi * u_rise) ** 1.45,
        np.cos(0.5 * math.pi * u_fall) ** 1.65,
    ])
    env_swish = np.concatenate([
        np.sin(0.5 * math.pi * u_rise) ** 2.1,
        np.cos(0.5 * math.pi * u_fall) ** 2.0,
    ])

    # Subtle L->R stereo sweep motion across the whip for kinetic width
    u_all = np.linspace(-1.0, 1.0, n, dtype=np.float64)
    pan_l = 0.88 - 0.16 * u_all
    pan_r = 0.88 + 0.16 * u_all
    pan = np.stack([pan_l, pan_r], axis=1)

    mix = (
        1.00 * layer1 * env_main[:, None]
        + 0.78 * layer2 * env_swish[:, None]
        + 0.38 * layer3 * env_main[:, None]
    ) * pan

    # Clean HPF at 100Hz so whoosh never muddies bass
    sos_hp = signal.butter(2, 100.0 / (0.5 * SAMPLE_RATE), btype="high", output="sos")
    mix = signal.sosfilt(sos_hp, mix, axis=0)
    mix = _tame_noise_crest(mix, drive=1.9, pct=99.0)

    # De-click edges
    edge = min(48, n // 8)
    if edge > 1:
        ramp = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, edge))
        mix[:edge] *= ramp[:, None]
        mix[-edge:] *= ramp[::-1, None]

    return _normalize_peak(mix), peak_idx


def synth_shutter(cue, rng):
    """
    Realistic crisp dual-transient mechanical camera shutter click:
    - Primary curtain release dead-on `t` (1.2k-6.5kHz filtered impulse + woody body)
    - Secondary mirror-slap at `t + 38ms`
    Returns (stereo_float64, peak_offset_samples).
    """
    mirror_ms = float(np.clip(cue.get("mirror_ms", 38.0), 18.0, 80.0))
    total_dur = max(0.115, (mirror_ms / 1000.0) + 0.068)
    n = int(round(total_dur * SAMPLE_RATE))
    pre_samples = int(round(0.0004 * SAMPLE_RATE))  # 0.4ms micro pre-attack -> peak dead-on t
    out = np.zeros((n, 2), dtype=np.float64)

    nyq = 0.5 * SAMPLE_RATE

    def _mechanical_click(length_s, bp_lo, bp_hi, body_hz, metal_hz1, metal_hz2, decay_ms):
        m = int(round(length_s * SAMPLE_RATE))
        t = np.arange(m, dtype=np.float64) / SAMPLE_RATE
        # Micro 0.35ms attack so no harsh Nyquist step, peak right at 0.4ms
        atk = np.minimum(1.0, t / 0.00035)
        env_click = atk * np.exp(-t / (decay_ms / 1000.0))
        env_snap = atk * np.exp(-t / 0.0042)
        env_body = atk * np.exp(-t / 0.016)

        noise = generate_white_noise_stereo(m, rng, width=0.22)
        sos_bp = signal.butter(3, [bp_lo / nyq, bp_hi / nyq], btype="band", output="sos")
        click_noise = _tame_noise_crest(signal.sosfilt(sos_bp, noise, axis=0), drive=2.8) * env_click[:, None]

        # Crisp metallic spring micro-ping + damped woody housing resonance
        metal = (
            0.55 * np.sin(2.0 * math.pi * metal_hz1 * t + 0.3)
            + 0.45 * np.sin(2.0 * math.pi * metal_hz2 * t + 1.1)
        ) * env_snap
        body = (
            0.70 * np.sin(2.0 * math.pi * body_hz * t)
            + 0.30 * np.sin(2.0 * math.pi * (body_hz * 1.92) * t + 0.6)
        ) * env_body

        # Tiny L/R micro-timbre offset for natural acoustic width
        stereo = (
            1.05 * click_noise
            + 0.50 * np.stack([metal, metal * 0.94], axis=1)
            + 0.48 * np.stack([body * 0.96, body], axis=1)
        )
        # Mild transient saturation for unmistakable DSLR snap on phone speakers
        return _normalize_peak(np.tanh(2.4 * _normalize_peak(stereo)))

    # Primary shutter curtain click (dead-on t)
    click1 = _mechanical_click(
        length_s=0.048,
        bp_lo=1200.0,
        bp_hi=6500.0,
        body_hz=460.0,
        metal_hz1=2950.0,
        metal_hz2=5250.0,
        decay_ms=11.0,
    )
    i1 = 0
    end1 = min(n, i1 + click1.shape[0])
    out[i1:end1] += click1[: end1 - i1]

    # Secondary mirror-slap click at t + 38ms
    click2 = _mechanical_click(
        length_s=0.058,
        bp_lo=1050.0,
        bp_hi=5600.0,
        body_hz=360.0,
        metal_hz1=2300.0,
        metal_hz2=4450.0,
        decay_ms=14.5,
    )
    i2 = int(round((mirror_ms / 1000.0) * SAMPLE_RATE))
    end2 = min(n, i2 + click2.shape[0])
    if end2 > i2:
        out[i2:end2] += 0.78 * click2[: end2 - i2]

    # Clean tail fade
    tail = min(256, n // 5)
    if tail > 1:
        fade = 0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, tail))
        out[-tail:] *= fade[:, None]

    # High-pass above 140Hz so shutter stays snappy and clean
    sos_hp = signal.butter(2, 140.0 / nyq, btype="high", output="sos")
    out = signal.sosfilt(sos_hp, out, axis=0)
    return _normalize_peak(out), pre_samples


def synth_sub_drop(cue, rng):
    """
    Exponential pitch-sweep 808 sub drop (105Hz -> 34Hz) + tanh harmonic warmth
    for phone-speaker audibility + tight 8ms punch transient peaking DEAD-ON `t`.
    Returns (stereo_float64, peak_offset_samples).
    """
    dur = float(np.clip(cue.get("dur", 0.85), 0.20, 3.00))
    f_start = float(np.clip(cue.get("start_hz", 105.0), 65.0, 220.0))
    f_end = float(np.clip(cue.get("end_hz", 34.0), 24.0, 60.0))

    pre_atk = int(round(0.002 * SAMPLE_RATE))  # 2ms smooth rise -> peak hits dead-on t
    n_body = max(256, int(round(dur * SAMPLE_RATE)))
    n = pre_atk + n_body
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = np.clip((t - pre_atk / SAMPLE_RATE) / dur, 0.0, 1.0)

    # Fast 12ms kick-pitch snap (185Hz -> f_start) + smooth exponential dive (f_start -> f_end)
    f_drop = f_end + (f_start - f_end) * np.exp(-3.6 * u)
    f_kick_bump = 80.0 * np.exp(-t / 0.009)
    f_inst = f_drop + f_kick_bump

    phase = 2.0 * math.pi * np.cumsum(f_inst) / SAMPLE_RATE
    raw_sub = np.sin(phase)

    # Warm tanh harmonic saturation (tapers gently over tail) + controlled 2nd/3rd harmonics
    # Ensures unmistakable punch on phone speakers (100-350Hz range!)
    drive = 2.55 - 0.80 * u
    warm_sub = np.tanh(drive * raw_sub) / np.tanh(drive)
    harm2 = 0.28 * np.sin(2.0 * phase) * np.exp(-2.4 * u)
    harm3 = 0.14 * np.sin(3.0 * phase) * np.exp(-3.8 * u)
    sub_mono = warm_sub + harm2 + harm3

    # Sub amplitude envelope: 2ms rise to peak at t, full punch, smooth tail decay
    env_sub = np.ones(n, dtype=np.float64)
    if pre_atk > 1:
        env_sub[:pre_atk] = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, pre_atk))
    env_tail = np.exp(-2.15 * (u ** 1.25)) * np.cos(0.5 * math.pi * (u ** 3.2))
    env_sub[pre_atk:] = env_tail[pre_atk:]
    sub_mono *= env_sub

    # Tight 8ms impact punch transient dead-on `t` (phone-audible chest/click hit)
    t_rel = np.maximum(0.0, t - pre_atk / SAMPLE_RATE)
    env_punch = np.exp(-t_rel / 0.008)
    env_punch[:pre_atk] = env_sub[:pre_atk]
    punch_tone = np.sin(2.0 * math.pi * (260.0 * np.exp(-t_rel / 0.011) + 100.0) * t_rel) * env_punch

    # Crisp filtered attack snap (900-3600Hz, 5.5ms decay) for drop frame definition
    nyq = 0.5 * SAMPLE_RATE
    snap_noise = generate_white_noise_stereo(n, rng, width=0.25)
    sos_snap = signal.butter(2, [900.0 / nyq, 3600.0 / nyq], btype="band", output="sos")
    snap_filt = _tame_noise_crest(signal.sosfilt(sos_snap, snap_noise, axis=0), drive=2.6)
    env_snap = np.exp(-t_rel / 0.0055)
    env_snap[:pre_atk] = env_sub[:pre_atk]
    snap_layer = snap_filt * env_snap[:, None]

    # Combine: pure mono sub core + subtle stereo width only on upper transient
    stereo = (
        0.92 * np.stack([sub_mono, sub_mono], axis=1)
        + 0.42 * np.stack([punch_tone, punch_tone], axis=1)
        + 0.30 * snap_layer
    )
    stereo = np.tanh(1.55 * _normalize_peak(stereo))

    # Remove DC / subsonic waste below 25Hz so limiter headroom stays super clean
    sos_hp = signal.butter(2, 25.0 / nyq, btype="high", output="sos")
    stereo = signal.sosfilt(sos_hp, stereo, axis=0)

    # De-click end
    tail = min(512, n // 8)
    if tail > 1:
        fade = 0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, tail))
        stereo[-tail:] *= fade[:, None]

    return _normalize_peak(stereo), pre_atk


def _synth_riser_noise(cue, rng):
    """
    Classic ascending resonant filter-swept noise (250Hz -> 5500Hz) + subtle
    rising octave synth shimmer, terminating abruptly `cut_gap_ms` before `end`.
    """
    dur = float(np.clip(cue.get("dur", 1.80), 0.30, 6.00))
    gap_ms = float(np.clip(cue.get("cut_gap_ms", 10.0), 4.0, 40.0))

    n_total = max(256, int(round(dur * SAMPLE_RATE)))
    gap_samples = int(round((gap_ms / 1000.0) * SAMPLE_RATE))
    n_active = max(128, n_total - gap_samples)

    u = np.linspace(0.0, 1.0, n_active, dtype=np.float64)

    # Layer 1: Resonant filter-swept noise (250Hz -> 5500Hz, rising Q)
    pink = generate_pink_noise_stereo(n_active, rng, width=0.65)
    white = generate_white_noise_stereo(n_active, rng, width=0.72)
    noise_src = 0.60 * pink + 0.40 * white
    fc_noise = 250.0 * ((5500.0 / 250.0) ** (u ** 1.15))
    q_noise = 1.6 + 2.9 * (u ** 1.55)
    noise_swept = _tame_noise_crest(swept_bandpass_ola(noise_src, fc_noise, q_noise, hop=192), drive=2.6)

    # Layer 2: Subtle rising octave synth shimmer (band-limited detuned harmonics)
    # 220Hz -> 440Hz + octave 440Hz -> 880Hz with gentle L/R chorus detune
    base_f = 220.0 * (2.0 ** u)
    ph_l = 2.0 * math.pi * np.cumsum(base_f * 0.9965) / SAMPLE_RATE
    ph_r = 2.0 * math.pi * np.cumsum(base_f * 1.0035) / SAMPLE_RATE

    def _shimmer_voice(ph):
        return (
            0.55 * np.sin(ph)
            + 0.45 * np.sin(2.0 * ph)
            + 0.28 * np.sin(3.0 * ph)
            + 0.18 * np.sin(4.0 * ph)
            + 0.10 * np.sin(6.0 * ph)
        )

    shimmer = np.stack([_shimmer_voice(ph_l), _shimmer_voice(ph_r)], axis=1)
    nyq = 0.5 * SAMPLE_RATE
    sos_sh = signal.butter(2, [300.0 / nyq, 7500.0 / nyq], btype="band", output="sos")
    shimmer = _tame_noise_crest(signal.sosfilt(sos_sh, shimmer, axis=0), drive=1.6)

    # Exponential anticipation amplitude build + crisp 8ms de-click cutoff before gap
    env_noise = (u ** 1.60) * (0.18 + 0.82 * np.sin(0.5 * math.pi * u))
    env_shimmer = (u ** 2.00) * (0.12 + 0.88 * np.sin(0.5 * math.pi * u))

    mix = 1.00 * noise_swept * env_noise[:, None] + 0.40 * shimmer * env_shimmer[:, None]

    # Soft fade-in at start (40ms) and tight crisp 8ms cutoff right before the 10ms silence gap
    fi = min(n_active // 4, int(round(0.040 * SAMPLE_RATE)))
    if fi > 1:
        mix[:fi] *= (0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, fi)))[:, None]
    fo = min(n_active // 6, max(16, int(round(0.008 * SAMPLE_RATE))))
    if fo > 1:
        mix[-fo:] *= (0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, fo)))[:, None]

    # Clean HPF at 180Hz so riser doesn't muddy low-end during build-up
    sos_hp = signal.butter(2, 180.0 / nyq, btype="high", output="sos")
    mix = _normalize_peak(_tame_noise_crest(signal.sosfilt(sos_hp, mix, axis=0), drive=1.9, pct=99.0))

    # Pad the 10ms dead-air silence gap at the end so offset == n_total aligns exactly to `end`
    full = np.zeros((n_total, 2), dtype=np.float64)
    full[:n_active] = mix
    return full, n_total


def _synth_riser_tonal(cue, rng):
    """
    Clean, warm, dark, in-key tonal sub-synth pitch-rise + filtered hall swell
    with ZERO white-noise swipe/hiss. Terminates cleanly `cut_gap_ms` before `end`.
    """
    dur = float(np.clip(cue.get("dur", 1.80), 0.30, 6.00))
    gap_ms = float(np.clip(cue.get("cut_gap_ms", 10.0), 4.0, 40.0))
    root_hz = float(np.clip(cue.get("root_hz", 65.41), 30.0, 260.0))

    n_total = max(256, int(round(dur * SAMPLE_RATE)))
    gap_samples = int(round((gap_ms / 1000.0) * SAMPLE_RATE))
    n_active = max(128, n_total - gap_samples)

    u = np.linspace(0.0, 1.0, n_active, dtype=np.float64)
    nyq = 0.5 * SAMPLE_RATE

    # 1. Warm analog sub-synth pitch-rise: smooth 1-octave glide with stereo detune
    f_sub = root_hz * (2.0 ** (u ** 1.15))
    ph_l = 2.0 * math.pi * np.cumsum(f_sub * 0.9968) / SAMPLE_RATE
    ph_r = 2.0 * math.pi * np.cumsum(f_sub * 1.0032) / SAMPLE_RATE

    def _analog_sub_voice(ph):
        raw = (
            0.78 * np.sin(ph)
            + 0.36 * np.sin(2.0 * ph + 0.25)
            + 0.18 * np.sin(3.0 * ph + 0.80)
            + 0.08 * np.sin(4.0 * ph + 1.40)
        )
        return np.tanh(1.85 * raw) / math.tanh(1.85)

    sub_rise = np.stack([_analog_sub_voice(ph_l), _analog_sub_voice(ph_r)], axis=1)

    # 2. Dark tonal fifth + minor-3rd cinematic tension swell through warm swept LPF
    f_fifth = (root_hz * 1.4983) * (2.0 ** (u ** 1.25))
    f_min3 = (root_hz * 2.3784) * (1.5 ** (u ** 1.35))
    ph_5l = 2.0 * math.pi * np.cumsum(f_fifth * 0.995) / SAMPLE_RATE
    ph_5r = 2.0 * math.pi * np.cumsum(f_fifth * 1.005) / SAMPLE_RATE
    ph_3l = 2.0 * math.pi * np.cumsum(f_min3 * 0.994) / SAMPLE_RATE
    ph_3r = 2.0 * math.pi * np.cumsum(f_min3 * 1.006) / SAMPLE_RATE

    pad_l = 0.60 * np.sin(ph_5l) + 0.28 * np.sin(2.0 * ph_5l) + 0.42 * np.sin(ph_3l)
    pad_r = 0.60 * np.sin(ph_5r) + 0.28 * np.sin(2.0 * ph_5r) + 0.42 * np.sin(ph_3r)
    pad_raw = np.tanh(1.5 * np.stack([pad_l, pad_r], axis=1))

    fc_open = 360.0 * ((1650.0 / 360.0) ** (u ** 1.3))
    pad_warm = swept_butter_lpf_ola(pad_raw, fc_open, order=2, hop=256)

    # 3. Filtered multi-tap concert-hall reverb swell fed purely from tonal synth (zero noise)
    tonal_core = 0.72 * sub_rise + 0.58 * pad_warm
    rev_wet = np.zeros_like(tonal_core)
    hall_taps = (
        (31.0, 0.36, True),
        (59.0, 0.32, False),
        (97.0, 0.28, True),
        (149.0, 0.24, False),
        (211.0, 0.20, True),
        (283.0, 0.16, False),
        (367.0, 0.12, True),
    )
    for d_ms, g, swap in hall_taps:
        d = int(round((d_ms / 1000.0) * SAMPLE_RATE))
        if d < n_active:
            src = tonal_core[:-d, ::-1] if swap else tonal_core[:-d]
            rev_wet[d:] += g * src
    sos_rev_lp = signal.butter(2, 1350.0 / nyq, btype="low", output="sos")
    sos_rev_hp = signal.butter(2, 110.0 / nyq, btype="high", output="sos")
    rev_wet = signal.sosfilt(sos_rev_hp, signal.sosfilt(sos_rev_lp, rev_wet, axis=0), axis=0)

    # Smooth exponential anticipation swell
    env_sub = (0.14 + 0.86 * (u ** 1.65)) * np.sin(0.5 * math.pi * np.minimum(1.0, u / 0.15))
    env_rev = (u ** 2.15) * (0.20 + 0.80 * np.sin(0.5 * math.pi * u))

    mix = (
        0.78 * sub_rise * env_sub[:, None]
        + 0.52 * pad_warm * env_rev[:, None]
        + 0.62 * rev_wet * env_rev[:, None]
    )

    # Clean HPF 50Hz + warm LPF 2200Hz so it stays dark, warm, and 100% hiss-free
    sos_hp = signal.butter(2, 50.0 / nyq, btype="high", output="sos")
    sos_lp = signal.butter(2, 2200.0 / nyq, btype="low", output="sos")
    mix = signal.sosfilt(sos_lp, signal.sosfilt(sos_hp, mix, axis=0), axis=0)

    # Soft 60ms fade-in & crisp 7ms cutoff before silence gap
    fi = min(n_active // 4, int(round(0.060 * SAMPLE_RATE)))
    if fi > 1:
        mix[:fi] *= (0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, fi)))[:, None]
    fo = min(n_active // 6, max(16, int(round(0.007 * SAMPLE_RATE))))
    if fo > 1:
        mix[-fo:] *= (0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, fo)))[:, None]

    mix = _normalize_peak(np.tanh(1.5 * _normalize_peak(mix)))

    full = np.zeros((n_total, 2), dtype=np.float64)
    full[:n_active] = mix
    return full, n_total


def synth_riser(cue, rng):
    """
    Riser synthesizer supporting:
    - style="tonal" (default): Clean, warm, dark, in-key tonal sub-synth pitch-rise
      + filtered hall swell (zero white-noise swipe/hiss; optional `root_hz=65.41`).
    - style="noise": Classic ascending resonant bandpass noise + octave shimmer.
    Returns (stereo_float64, end_offset_samples) aligned so audio cuts cleanly
    `cut_gap_ms` before `end`.
    """
    style = str(cue.get("style", "tonal")).strip().lower()
    if style == "noise":
        return _synth_riser_noise(cue, rng)
    return _synth_riser_tonal(cue, rng)


def synth_reverb_hit(cue, rng):
    """
    Brief cinematic atmospheric pivot hit + shimmering stereo reverb wash tail.
    Peaked DEAD-ON `t`. Returns (stereo_float64, peak_offset_samples).
    """
    dur = float(np.clip(cue.get("dur", 1.20), 0.35, 3.50))
    pre_atk = int(round(0.003 * SAMPLE_RATE))  # 3ms smooth rise -> peak dead-on t
    n_body = max(256, int(round(dur * SAMPLE_RATE)))
    n = pre_atk + n_body
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    u = np.clip((t - pre_atk / SAMPLE_RATE) / dur, 0.0, 1.0)
    t_rel = np.maximum(0.0, t - pre_atk / SAMPLE_RATE)

    nyq = 0.5 * SAMPLE_RATE

    # Layer 1: Warm impact core (dead-on t)
    env_core = np.exp(-t_rel / 0.14)
    env_core[:pre_atk] = 0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, pre_atk))
    f_core = 82.0 + 130.0 * np.exp(-t_rel / 0.025)
    ph_core = 2.0 * math.pi * np.cumsum(f_core) / SAMPLE_RATE
    core_mono = np.tanh(1.8 * np.sin(ph_core)) * env_core

    # Layer 2: Wide stereo atmospheric reverb wash with darkening LPF tail (6200Hz -> 1200Hz)
    wash_noise = generate_pink_noise_stereo(n, rng, width=0.92)
    fc_wash = 6200.0 * ((1200.0 / 6200.0) ** (u ** 0.75))
    wash_filt = swept_butter_lpf_ola(wash_noise, fc_wash, order=2, hop=256)
    sos_hp_w = signal.butter(2, 320.0 / nyq, btype="high", output="sos")
    wash_filt = _tame_noise_crest(signal.sosfilt(sos_hp_w, wash_filt, axis=0), drive=2.4)

    # Multi-tap early reflection bloom envelope
    env_wash = np.exp(-3.1 * (u ** 0.92)) * (1.0 - 0.65 * np.exp(-t_rel / 0.022))
    env_wash[:pre_atk] = env_core[:pre_atk]

    # Layer 3: Subtle airy harmonic shimmer bell modes (5th/octave airy glow)
    shim_l = (
        0.50 * np.sin(2.0 * math.pi * 880.0 * t_rel + 0.2)
        + 0.35 * np.sin(2.0 * math.pi * 1318.5 * t_rel + 1.4)
        + 0.25 * np.sin(2.0 * math.pi * 1760.0 * t_rel + 2.3)
    )
    shim_r = (
        0.50 * np.sin(2.0 * math.pi * 883.2 * t_rel + 0.9)
        + 0.35 * np.sin(2.0 * math.pi * 1323.0 * t_rel + 0.1)
        + 0.25 * np.sin(2.0 * math.pi * 1754.0 * t_rel + 1.8)
    )
    env_shim = np.exp(-3.9 * (u ** 0.95))
    env_shim[:pre_atk] = env_core[:pre_atk]
    shimmer = np.stack([shim_l, shim_r], axis=1) * env_shim[:, None]

    mix = (
        0.72 * np.stack([core_mono, core_mono], axis=1)
        + 0.92 * wash_filt * env_wash[:, None]
        + 0.26 * shimmer
    )

    sos_hp = signal.butter(2, 55.0 / nyq, btype="high", output="sos")
    mix = _tame_noise_crest(signal.sosfilt(sos_hp, mix, axis=0), drive=1.8, pct=99.0)

    # Smooth tail fade-out
    tail = min(1024, n // 5)
    if tail > 1:
        fade = 0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, tail))
        mix[-tail:] *= fade[:, None]

    return _normalize_peak(mix), pre_atk


def synth_scratch(cue, rng):
    """
    Crisp DJ vinyl record scratch + pitch-crash digital glitch rip for
    scroll-stopping fakeout intros. Peaked DEAD-ON `t`.
    Returns (stereo_float64, peak_offset_samples).
    """
    dur = float(np.clip(cue.get("dur", 0.38), 0.12, 1.50))
    n = max(128, int(round(dur * SAMPLE_RATE)))
    pre_atk = int(round(0.001 * SAMPLE_RATE))
    n_scr = max(64, int(round(0.46 * n)))
    n_crash = max(64, n - n_scr)
    n = n_scr + n_crash
    nyq = 0.5 * SAMPLE_RATE

    # Synthesize a harmonically rich virtual vinyl groove to scrub across
    n_src = max(int(round(0.80 * SAMPLE_RATE)), n * 2)
    t_src = np.arange(n_src, dtype=np.float64) / SAMPLE_RATE
    groove_l = (
        0.42 * np.sin(2.0 * math.pi * 261.63 * t_src)
        + 0.34 * np.sin(2.0 * math.pi * 329.63 * t_src + 0.4)
        + 0.28 * np.sin(2.0 * math.pi * 392.00 * t_src + 1.1)
        + 0.24 * np.sin(2.0 * math.pi * 523.25 * t_src + 0.7)
        + 0.18 * np.sin(2.0 * math.pi * 659.25 * t_src + 1.8)
        + 0.14 * np.sin(2.0 * math.pi * 880.00 * t_src + 2.3)
    )
    groove_r = (
        0.42 * np.sin(2.0 * math.pi * 262.40 * t_src + 0.2)
        + 0.34 * np.sin(2.0 * math.pi * 328.90 * t_src + 0.9)
        + 0.28 * np.sin(2.0 * math.pi * 393.10 * t_src + 1.5)
        + 0.24 * np.sin(2.0 * math.pi * 522.10 * t_src + 0.3)
        + 0.18 * np.sin(2.0 * math.pi * 661.00 * t_src + 2.1)
        + 0.14 * np.sin(2.0 * math.pi * 878.20 * t_src + 1.2)
    )
    surface = 0.12 * generate_pink_noise_stereo(n_src, rng, width=0.50)
    groove = np.tanh(1.6 * (np.stack([groove_l, groove_r], axis=1) + surface))
    x_src = np.arange(n_src, dtype=np.float64)
    cs_groove = interpolate.CubicSpline(x_src, groove, axis=0)

    # Part 1: Violent DJ vinyl back-and-forth scrub + shock rip transient
    u_s = np.linspace(0.0, 1.0, n_scr, dtype=np.float64)
    vel = (
        3.2 * np.exp(-((u_s - 0.14) / 0.11) ** 2)
        - 3.8 * np.exp(-((u_s - 0.46) / 0.13) ** 2)
        + 2.7 * np.exp(-((u_s - 0.78) / 0.12) ** 2)
        - 1.2 * np.exp(-((u_s - 0.96) / 0.06) ** 2)
    )
    read_pos = np.clip((0.40 * n_src) + np.cumsum(vel), 16.0, float(n_src - 16))
    scrubbed = cs_groove(read_pos)

    f_vinyl = 360.0 + 680.0 * np.abs(vel)
    ph_v = 2.0 * math.pi * np.cumsum(f_vinyl) / SAMPLE_RATE
    vel_gate = np.minimum(1.0, np.abs(vel))
    vinyl_tone = (
        0.52 * np.sin(ph_v)
        + 0.40 * np.sin(2.0 * ph_v + 0.9 * np.sin(3.0 * ph_v))
        + 0.28 * np.sin(3.0 * ph_v)
    ) * vel_gate

    sos_scr_bp = signal.butter(2, [850.0 / nyq, 4800.0 / nyq], btype="band", output="sos")
    sos_scr_hp = signal.butter(2, 220.0 / nyq, btype="high", output="sos")
    vinyl_noise = _tame_noise_crest(
        signal.sosfilt(sos_scr_bp, generate_white_noise_stereo(n_scr, rng, width=0.45), axis=0),
        drive=2.4,
    )
    scratch_part = (
        0.95 * scrubbed
        + 0.62 * np.stack([vinyl_tone, vinyl_tone * 0.92], axis=1)
        + 0.36 * vinyl_noise * np.minimum(1.0, np.abs(vel) / 1.3)[:, None]
    )
    scratch_part = signal.sosfilt(sos_scr_hp, scratch_part, axis=0)
    scratch_part = 0.72 * np.tanh(2.8 * scratch_part)

    # Needle-rip shock transient dead-on start
    t_shk = np.arange(n_scr, dtype=np.float64) / SAMPLE_RATE
    shk_env = np.minimum(1.0, t_shk / 0.0005) * np.exp(-t_shk / 0.022)
    shk_metal = (
        np.sin(2.0 * math.pi * 2340.0 * t_shk + 1.5 * np.sin(2.0 * math.pi * 890.0 * t_shk))
        + 0.65 * np.sin(2.0 * math.pi * 4180.0 * t_shk)
    ) * shk_env
    sos_shk = signal.butter(2, [1500.0 / nyq, 10000.0 / nyq], btype="band", output="sos")
    shk_noise = _tame_noise_crest(
        signal.sosfilt(sos_shk, generate_white_noise_stereo(n_scr, rng, width=0.60), axis=0),
        drive=2.8,
    ) * (np.minimum(1.0, t_shk / 0.0004) * np.exp(-t_shk / 0.015))[:, None]
    scratch_part += 0.42 * np.stack([shk_metal, shk_metal], axis=1) + 0.48 * shk_noise
    scratch_part = 0.78 * np.tanh(scratch_part / 0.78)

    # Part 2: Pitch-crash dive + bitcrushed digital glitch stutter rip
    u_c = np.linspace(0.0, 1.0, n_crash, dtype=np.float64)
    rates_c = 1.15 * np.exp(-3.4 * u_c) + 0.04
    pos_c = np.clip((0.45 * n_src) + np.cumsum(rates_c), 16.0, float(n_src - 16))
    crashed = cs_groove(pos_c)

    f_dive = 38.0 + 390.0 * np.exp(-4.2 * u_c)
    ph_dive = 2.0 * math.pi * np.cumsum(f_dive) / SAMPLE_RATE
    dive_tone = (
        np.tanh(2.8 * (0.70 * np.sin(ph_dive) + 0.35 * np.sin(2.0 * ph_dive)))
        * np.exp(-1.1 * u_c)
    )

    glitch = crashed.copy()
    slice_len = max(32, int(round(0.014 * SAMPLE_RATE)))
    for k in range(0, n_crash - slice_len, slice_len):
        idx_k = k // slice_len
        if idx_k % 2 == 1:
            seg = glitch[max(0, k - slice_len) : k]
            if len(seg) == slice_len:
                decim = seg[::6]
                crushed = np.repeat(decim, 6, axis=0)[:slice_len]
                crushed = np.round(crushed * 7.0) / 7.0
                if idx_k % 4 == 3:
                    crushed = crushed[:, ::-1]
                glitch[k : k + slice_len] = 1.15 * crushed

    t_c = np.arange(n_crash, dtype=np.float64) / SAMPLE_RATE
    ring = np.sign(np.sin(2.0 * math.pi * (190.0 + 950.0 * (1.0 - u_c)) * t_c))
    crash_part = (
        0.85 * glitch * (0.65 + 0.35 * ring[:, None])
        + 0.58 * np.stack([dive_tone, dive_tone], axis=1)
    )
    crash_part = 0.72 * np.tanh(2.0 * crash_part)

    # Clean 2ms crossfade between vinyl scratch & pitch-crash glitch
    xf = min(int(round(0.002 * SAMPLE_RATE)), n_scr // 4, n_crash // 4)
    if xf > 1:
        ramp_in = (0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, xf)))[:, None]
        ramp_out = 1.0 - ramp_in
        scratch_part[-xf:] *= ramp_out
        crash_part[:xf] *= ramp_in

    out = np.concatenate([scratch_part, crash_part], axis=0)
    sos_hp = signal.butter(2, 45.0 / nyq, btype="high", output="sos")
    out = signal.sosfilt(sos_hp, out, axis=0)

    if pre_atk > 1 and pre_atk < out.shape[0]:
        out[:pre_atk] *= (0.5 - 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, pre_atk)))[:, None]
    fo = min(out.shape[0] // 5, max(32, int(round(0.008 * SAMPLE_RATE))))
    if fo > 1:
        out[-fo:] *= (0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, fo)))[:, None]

    return _normalize_peak(out), pre_atk


def _synth_tick_countdown(cue, rng, pitch_hz):
    """Crisp metallic sonar countdown tick cutting cleanly over muffled build-ups."""
    freq = float(np.clip(pitch_hz, 250.0, 9000.0))
    dur = float(np.clip(cue.get("dur", 0.14), 0.04, 0.60))
    n = max(64, int(round(dur * SAMPLE_RATE)))
    pre_atk = int(round(0.0004 * SAMPLE_RATE))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    nyq = 0.5 * SAMPLE_RATE

    atk = np.minimum(1.0, t / 0.00035)
    env_ping = atk * np.exp(-t / 0.032)
    env_click = atk * np.exp(-t / 0.0045)

    p3_l = min(nyq * 0.90, freq * 3.17)
    p3_r = min(nyq * 0.90, freq * 3.15)
    p2_l = min(nyq * 0.90, freq * 2.003)
    p2_r = min(nyq * 0.90, freq * 1.997)

    ping_l = (
        0.65 * np.sin(2.0 * math.pi * freq * t)
        + 0.35 * np.sin(2.0 * math.pi * p2_l * t + 0.4)
        + 0.22 * np.sin(2.0 * math.pi * p3_l * t + 1.1) * np.exp(-t / 0.014)
    ) * env_ping
    ping_r = (
        0.65 * np.sin(2.0 * math.pi * min(nyq * 0.90, freq * 1.005) * t + 0.2)
        + 0.35 * np.sin(2.0 * math.pi * p2_r * t + 0.9)
        + 0.22 * np.sin(2.0 * math.pi * p3_r * t + 0.3) * np.exp(-t / 0.014)
    ) * env_ping

    wn = generate_white_noise_stereo(n, rng, width=0.25)
    sos_bp = signal.butter(3, [2200.0 / nyq, 9000.0 / nyq], btype="band", output="sos")
    click = _tame_noise_crest(signal.sosfilt(sos_bp, wn, axis=0), drive=2.6) * env_click[:, None]

    mix = 0.85 * np.stack([ping_l, ping_r], axis=1) + 0.72 * click
    mix = np.tanh(1.9 * _normalize_peak(mix))

    tail = min(256, n // 5)
    if tail > 1:
        mix[-tail:] *= (0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, tail)))[:, None]
    return _normalize_peak(mix), pre_atk


def _synth_tick_blade(cue, rng, pitch_hz):
    """Industrial metallic blade-cock / bolt-rack transient peaked dead-on `t`."""
    dur = float(np.clip(cue.get("dur", 0.095), 0.05, 0.45))
    pitch_scale = float(np.clip(cue.get("pitch_scale", pitch_hz / 1850.0), 0.35, 2.40))
    n = max(128, int(round(dur * SAMPLE_RATE)))
    pre_n = min(n // 3, int(round(0.011 * SAMPLE_RATE)))
    t = (np.arange(n, dtype=np.float64) - pre_n) / SAMPLE_RATE
    nyq = 0.5 * SAMPLE_RATE

    out = np.zeros((n, 2), dtype=np.float64)

    # Pre-attack metallic slide scrape leading directly into the bolt slam
    if pre_n > 16:
        u_pre = np.linspace(0.0, 1.0, pre_n, dtype=np.float64)
        wn_pre = generate_white_noise_stereo(pre_n, rng, width=0.55)
        fc_lo = min(nyq * 0.75, 2100.0 * pitch_scale)
        fc_hi = min(nyq * 0.90, 6800.0 * pitch_scale)
        fc_pre = fc_lo * ((max(fc_lo + 100.0, fc_hi) / fc_lo) ** u_pre)
        scrape = _tame_noise_crest(swept_bandpass_ola(wn_pre, fc_pre, 4.2, hop=64), drive=2.6)
        env_pre = (u_pre ** 1.6) * np.sin(0.5 * math.pi * u_pre)
        out[:pre_n] += 0.42 * scrape * env_pre[:, None]

    t_pos = np.maximum(0.0, t)
    active = (t >= 0.0).astype(np.float64)
    atk = np.minimum(1.0, t_pos / 0.00035) * active

    f1 = min(nyq * 0.85, 1980.0 * pitch_scale)
    f2 = min(nyq * 0.85, 3190.0 * pitch_scale)
    f3 = min(nyq * 0.85, 4870.0 * pitch_scale)
    f4 = min(nyq * 0.88, 7150.0 * pitch_scale)
    fm_mod = 0.55 * np.sin(2.0 * math.pi * min(nyq * 0.80, 1420.0 * pitch_scale) * t_pos) * np.exp(-t_pos / 0.006)
    steel_l = (
        0.48 * np.sin(2.0 * math.pi * f1 * t_pos + fm_mod) * np.exp(-t_pos / 0.024)
        + 0.40 * np.sin(2.0 * math.pi * f2 * t_pos + 0.7 * fm_mod) * np.exp(-t_pos / 0.017)
        + 0.32 * np.sin(2.0 * math.pi * f3 * t_pos + 0.5) * np.exp(-t_pos / 0.011)
        + 0.22 * np.sin(2.0 * math.pi * f4 * t_pos + 1.3) * np.exp(-t_pos / 0.007)
    ) * atk
    steel_r = (
        0.48 * np.sin(2.0 * math.pi * min(nyq * 0.88, f1 * 1.012) * t_pos + fm_mod) * np.exp(-t_pos / 0.024)
        + 0.40 * np.sin(2.0 * math.pi * (f2 * 0.991) * t_pos + 0.7 * fm_mod) * np.exp(-t_pos / 0.017)
        + 0.32 * np.sin(2.0 * math.pi * min(nyq * 0.88, f3 * 1.008) * t_pos + 1.1) * np.exp(-t_pos / 0.011)
        + 0.22 * np.sin(2.0 * math.pi * (f4 * 0.994) * t_pos + 0.2) * np.exp(-t_pos / 0.007)
    ) * atk

    wn = generate_white_noise_stereo(n, rng, width=0.35)
    sos_bp = signal.butter(3, [1400.0 / nyq, 11000.0 / nyq], btype="band", output="sos")
    burst = _tame_noise_crest(signal.sosfilt(sos_bp, wn, axis=0), drive=2.8)
    env_burst = atk * np.exp(-t_pos / 0.0085)

    f_thud = 68.0 + 150.0 * np.exp(-t_pos / 0.008)
    ph_thud = 2.0 * math.pi * np.cumsum(f_thud * active) / SAMPLE_RATE
    thud = np.tanh(2.4 * np.sin(ph_thud)) * atk * np.exp(-t_pos / 0.024)

    # Secondary latch click at +25ms
    t_b2 = t - 0.025
    act2 = (t_b2 >= 0.0).astype(np.float64)
    tp2 = np.maximum(0.0, t_b2)
    atk2 = np.minimum(1.0, tp2 / 0.0004) * act2
    bolt2_tone = (
        0.55 * np.sin(2.0 * math.pi * min(nyq * 0.85, 2550.0 * pitch_scale) * tp2)
        + 0.45 * np.sin(2.0 * math.pi * min(nyq * 0.88, 4120.0 * pitch_scale) * tp2 + 0.9)
    ) * atk2 * np.exp(-tp2 / 0.010)
    bolt2_noise = burst * (atk2 * np.exp(-tp2 / 0.006))[:, None]

    mix = (
        0.95 * np.stack([steel_l, steel_r], axis=1)
        + 0.90 * burst * env_burst[:, None]
        + 0.78 * np.stack([thud, thud], axis=1)
        + 0.52 * np.stack([bolt2_tone, bolt2_tone * 0.94], axis=1)
        + 0.48 * bolt2_noise
    )
    out += mix
    out = np.tanh(2.1 * _normalize_peak(out))

    sos_hp = signal.butter(2, 55.0 / nyq, btype="high", output="sos")
    out = signal.sosfilt(sos_hp, out, axis=0)
    tail = min(256, n // 6)
    if tail > 1:
        out[-tail:] *= (0.5 + 0.5 * np.cos(math.pi * np.linspace(0.0, 1.0, tail)))[:, None]
    return _normalize_peak(out), pre_n


def synth_tick(cue, rng):
    """
    Crisp metallic transient SFX peaked dead-on `t`:
    - style="countdown" (default): metallic sonar countdown ping (`pitch_hz=1850.0`).
    - style="blade": industrial metallic blade-cock / bolt-rack transient.
    Returns (stereo_float64, peak_offset_samples).
    """
    style = str(cue.get("style", "countdown")).strip().lower()
    pitch_hz = float(cue.get("pitch_hz", cue.get("freq_hz", 1850.0)))
    if style == "blade":
        return _synth_tick_blade(cue, rng, pitch_hz)
    return _synth_tick_countdown(cue, rng, pitch_hz)


SFX_SYNTH_MAP = {
    "whoosh": (synth_whoosh, -9.0),
    "shutter": (synth_shutter, -7.5),
    "sub_drop": (synth_sub_drop, -6.0),
    "riser": (synth_riser, -10.5),
    "reverb_hit": (synth_reverb_hit, -11.0),
    "scratch": (synth_scratch, -6.5),
    "tick": (synth_tick, -8.5),
}


def render_sfx_bus(n_samples, sfx_cues, global_sfx_gain_db=0.0):
    """Synthesize and mix all SFX cues onto a stereo float64 bus with exact sample alignment."""
    bus = np.zeros((n_samples, 2), dtype=np.float64)
    rendered_stats = []

    for idx, cue in enumerate(sfx_cues):
        ctype = cue["type"]
        synth_fn, default_gain = SFX_SYNTH_MAP[ctype]
        gain_db = float(cue.get("gain_db", default_gain)) + float(global_sfx_gain_db)
        gain_lin = db_to_lin(gain_db)

        anchor_t = float(cue["end"] if ctype == "riser" else cue["t"])
        tag = f"{ctype}:{idx}:{anchor_t:.4f}:{cue.get('dur', '')}:{cue.get('style', '')}"
        rng = make_rng(tag, seed_override=cue.get("seed"))

        buf, anchor_offset = synth_fn(cue, rng)
        buf = buf * gain_lin

        anchor_sample = int(round(anchor_t * SAMPLE_RATE))
        dst_start = anchor_sample - anchor_offset
        dst_end = dst_start + buf.shape[0]

        # Clip safely to output buffer bounds
        src_start = max(0, -dst_start)
        src_end = buf.shape[0] - max(0, dst_end - n_samples)
        clamped_dst_start = max(0, dst_start)
        clamped_dst_end = min(n_samples, dst_end)

        if clamped_dst_end > clamped_dst_start and src_end > src_start:
            bus[clamped_dst_start:clamped_dst_end] += buf[src_start:src_end]
            peak_db = lin_to_db(np.max(np.abs(buf[src_start:src_end])))
        else:
            peak_db = -120.0

        rendered_stats.append({
            "cue": cue,
            "applied_gain_db": gain_db,
            "peak_db": peak_db,
        })

    return bus.astype(np.float32), rendered_stats


# ---------------------------------------------------------------------------
# 3. Manifest & Cue Loading + Auto-SFX Extraction
# ---------------------------------------------------------------------------

def _normalize_cue(item, idx, default_source="explicit"):
    """Validate and normalize a single FX/SFX cue dict."""
    if not isinstance(item, dict):
        raise ValueError(f"Cue #{idx} must be a JSON object.")
    c = dict(item)
    ctype = str(c.get("type", "")).strip().lower()
    if ctype not in ALL_CUE_TYPES:
        raise ValueError(
            f"Cue #{idx}: unsupported type '{ctype}' "
            f"(expected one of {sorted(ALL_CUE_TYPES)})."
        )
    c["type"] = ctype
    # Normalize anchor keys & optional style fields
    if ctype == "riser":
        if "end" not in c and "t" in c:
            c["end"] = c["t"]
        if "end" not in c:
            raise ValueError(f"Cue #{idx} (riser): missing 'end' (or 't') timestamp.")
        style = str(c.get("style", "tonal")).strip().lower()
        if style not in ("tonal", "noise"):
            raise ValueError(
                f"Cue #{idx} (riser): unsupported style '{style}' (expected 'tonal' or 'noise')."
            )
        c["style"] = style
    elif ctype in ("whoosh", "shutter", "sub_drop", "reverb_hit", "scratch", "tick"):
        if "t" not in c:
            raise ValueError(f"Cue #{idx} ({ctype}): missing 't' timestamp.")
        if ctype == "tick":
            style = str(c.get("style", "countdown")).strip().lower()
            if style not in ("countdown", "blade"):
                raise ValueError(
                    f"Cue #{idx} (tick): unsupported style '{style}' (expected 'countdown' or 'blade')."
                )
            c["style"] = style
    elif ctype in ("muffle", "silence", "bass_boost"):
        if "start" not in c or "end" not in c:
            raise ValueError(f"Cue #{idx} ({ctype}): requires 'start' and 'end'.")
    elif ctype == "tape_stop":
        if "start" not in c:
            raise ValueError(f"Cue #{idx} (tape_stop): missing 'start'.")
    c.setdefault("_source", default_source)
    return c


def load_fx_json(path):
    """Load explicit cues from a JSON list or an object with 'cues' / 'audio_fx'."""
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    if isinstance(raw, list):
        cues = raw
    elif isinstance(raw, dict):
        if isinstance(raw.get("cues"), list):
            cues = raw["cues"]
        elif isinstance(raw.get("audio_fx"), list):
            cues = raw["audio_fx"]
        else:
            raise ValueError("fx JSON must be a list of cues or contain a 'cues'/'audio_fx' list.")
    else:
        raise ValueError("Invalid fx JSON structure.")

    return [_normalize_cue(item, i, default_source="explicit") for i, item in enumerate(cues)]


def _is_whoosh_transition(tr):
    if not tr:
        return False
    return tr.startswith("whip_") or tr.startswith("zoom_") or tr == "spin_in" or tr.startswith("spin_")


def _is_major_drop_cut(cut, t_start, last_drop_t):
    """Identify major drops cleanly: explicit drop_kick, drop flag, or drop-context flash."""
    pulse = str(cut.get("pulse") or "").strip().lower()
    if pulse == "drop_kick":
        return True
    if cut.get("is_drop") or cut.get("drop"):
        return True

    tr = str(cut.get("transition") or "").strip().lower()
    if tr != "flash":
        return False

    # Check semantic metadata (section/label/note) for major drop cues
    meta_text = " ".join(
        str(cut.get(k) or "") for k in ("label", "section", "note", "tag")
    ).lower()
    if any(kw in meta_text for kw in DROP_KEYWORDS):
        return True

    # Otherwise treat isolated flash cuts spaced well apart (>= 4.0s) after t >= 1.0s as major drops
    if t_start >= 1.0 and (t_start - last_drop_t) >= 4.0:
        return True
    return False


def extract_auto_cues_from_manifest(
    manifest_path,
    include_riser=True,
    include_whoosh=False,
    min_gap_scale=1.0,
    audio_offset=0.0,
):
    """
    Parse cut_list.json and generate tasteful, non-cluttered, swish-free SFX cues:
    - type == "still" -> shutter peaked dead-on cut t_start
    - pulse == "drop_kick" or major-drop flash -> sub_drop peaked dead-on cut t_start
      (+ optional 1.4s tonal riser leading into the first major drop!)
    - whip_* / zoom_* / spin_* -> whoosh ONLY when include_whoosh=True (default False)
    Also extracts any explicit 'audio_fx' cues embedded in the manifest object.
    """
    with open(manifest_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    embedded_fx = []
    if isinstance(raw, list):
        cuts_raw = raw
    elif isinstance(raw, dict) and isinstance(raw.get("cuts"), list):
        cuts_raw = raw["cuts"]
        if isinstance(raw.get("audio_fx"), list):
            for idx, item in enumerate(raw["audio_fx"]):
                embedded_fx.append(_normalize_cue(item, idx, default_source="manifest"))
    else:
        raise ValueError("Manifest must be a JSON array of cuts or an object with a 'cuts' array.")

    auto_cues = []
    cum_t = 0.0
    last_t_by_type = {k: -999.0 for k in DEFAULT_AUTO_MIN_GAP}
    last_drop_t = -999.0
    first_drop_riser_added = False

    for item in cuts_raw:
        # Resolve cut timeline start time
        if item.get("t_start") is not None:
            t_start = float(item["t_start"])
        elif item.get("cut_start_sec") is not None:
            t_start = float(item["cut_start_sec"])
        elif item.get("start_sec") is not None:
            t_start = float(item["start_sec"])
        else:
            t_start = cum_t

        # Advance cumulative timeline clock
        if item.get("dur_sec") is not None:
            dur = float(item["dur_sec"])
        elif item.get("dur") is not None:
            dur = float(item["dur"])
        elif item.get("t_end") is not None:
            dur = max(0.0, float(item["t_end"]) - t_start)
        elif item.get("out_sec") is not None:
            dur = max(0.0, float(item["out_sec"]) - float(item.get("in_sec", 0.0)))
        else:
            dur = 0.0
        cum_t = t_start + dur

        t_audio = t_start + float(audio_offset)
        if t_audio < 0.0:
            continue

        cut_type = str(item.get("type") or "video").strip().lower()
        tr = str(item.get("transition") or "").strip().lower()

        # 1. Still -> camera shutter click
        if cut_type == "still":
            gap = DEFAULT_AUTO_MIN_GAP["shutter"] * min_gap_scale
            if (t_audio - last_t_by_type["shutter"]) >= gap:
                auto_cues.append({
                    "type": "shutter",
                    "t": round(t_audio, 4),
                    "gain_db": -7.5,
                    "_source": "auto:still",
                })
                last_t_by_type["shutter"] = t_audio

        # 2. Whip / Zoom / Spin transition -> whoosh (opt-in via --include-whoosh; skip t=0)
        if include_whoosh and t_audio > 0.05 and _is_whoosh_transition(tr):
            gap = DEFAULT_AUTO_MIN_GAP["whoosh"] * min_gap_scale
            if (t_audio - last_t_by_type["whoosh"]) >= gap:
                auto_cues.append({
                    "type": "whoosh",
                    "t": round(t_audio, 4),
                    "dur": 0.30,
                    "gain_db": -9.0,
                    "_source": f"auto:{tr}",
                })
                last_t_by_type["whoosh"] = t_audio

        # 3. Major drop -> sub_drop (+ optional 1.4s tonal riser into first major drop)
        if t_audio > 0.05 and _is_major_drop_cut(item, t_audio, last_drop_t):
            gap = DEFAULT_AUTO_MIN_GAP["sub_drop"] * min_gap_scale
            if (t_audio - last_t_by_type["sub_drop"]) >= gap:
                if include_riser and not first_drop_riser_added and t_audio >= 1.50:
                    auto_cues.append({
                        "type": "riser",
                        "end": round(t_audio, 4),
                        "dur": 1.40,
                        "style": "tonal",
                        "gain_db": -10.5,
                        "_source": "auto:first_drop_riser",
                    })
                    last_t_by_type["riser"] = t_audio
                    first_drop_riser_added = True

                auto_cues.append({
                    "type": "sub_drop",
                    "t": round(t_audio, 4),
                    "dur": 0.85,
                    "gain_db": -6.0,
                    "_source": "auto:drop",
                })
                last_t_by_type["sub_drop"] = t_audio
                last_drop_t = t_audio

    return auto_cues, embedded_fx


def merge_cues(explicit_cues, auto_cues):
    """Merge explicit and auto cues, suppressing auto cues that collide with explicit ones."""
    merged = list(explicit_cues)
    for ac in auto_cues:
        ac_type = ac["type"]
        ac_t = float(ac.get("end", ac.get("t", ac.get("start", 0.0))))
        collides = False
        for ec in explicit_cues:
            if ec["type"] != ac_type:
                continue
            ec_t = float(ec.get("end", ec.get("t", ec.get("start", 0.0))))
            if abs(ec_t - ac_t) < 0.15:
                collides = True
                break
        if not collides:
            merged.append(ac)

    def _sort_key(c):
        return float(c.get("start", c.get("t", c.get("end", 0.0))))

    merged.sort(key=_sort_key)
    return merged


# ---------------------------------------------------------------------------
# 4. Broadcast-Clean Lookahead Soft-Knee Limiter (Capped at -1.0 dBFS)
# ---------------------------------------------------------------------------

def apply_soft_lookahead_limiter(audio, ceiling_db=LIMITER_CEILING_DB, knee_db=1.5, lookahead_ms=5.0, release_ms=85.0):
    """
    Transparent stereo-linked lookahead soft-knee peak limiter strictly capped at
    `ceiling_db` (-1.0 dBFS) with zero digital clipping.
    Returns (limited_float32, max_gain_reduction_db).
    """
    x = audio.astype(np.float64, copy=False)
    n = x.shape[0]
    if n == 0:
        return audio.copy(), 0.0

    ceiling = db_to_lin(ceiling_db)
    thresh_db = ceiling_db - max(0.2, float(knee_db))
    thresh = db_to_lin(thresh_db)

    # Linked stereo peak detector
    peak = np.max(np.abs(x), axis=1)

    # 1. Centered lookahead maximum window (~5ms) catches transients early
    la_samples = max(3, int(round((lookahead_ms / 1000.0) * SAMPLE_RATE)))
    if la_samples % 2 == 0:
        la_samples += 1
    env_la = ndimage.maximum_filter1d(peak, size=la_samples, mode="nearest")

    # 2. Musical smooth release envelope computed efficiently on 2ms blocks
    block = max(16, int(round(0.002 * SAMPLE_RATE)))  # 96 samples @ 48kHz
    n_blocks = (n + block - 1) // block
    pad_n = n_blocks * block - n
    if pad_n > 0:
        blk_peaks = np.pad(env_la, (0, pad_n), mode="edge").reshape(n_blocks, block).max(axis=1)
    else:
        blk_peaks = env_la.reshape(n_blocks, block).max(axis=1)

    rel_coeff = math.exp(-(block / SAMPLE_RATE) / max(0.010, release_ms / 1000.0))
    blk_env = np.empty(n_blocks, dtype=np.float64)
    cur = 0.0
    for i in range(n_blocks):
        v = float(blk_peaks[i])
        if v > cur:
            cur = v
        else:
            cur = max(v, cur * rel_coeff)
        blk_env[i] = cur

    # Interpolate block release envelope smoothly back to sample rate
    x_blk = (np.arange(n_blocks, dtype=np.float64) + 0.5) * block
    env_rel = np.interp(np.arange(n, dtype=np.float64), x_blk, blk_env)
    env = np.maximum(env_la, env_rel)

    # Smooth micro-attack (~1.5ms) so gain changes are completely click-free
    smooth_len = max(5, int(round(0.0015 * SAMPLE_RATE)))
    if smooth_len % 2 == 0:
        smooth_len += 1
    kernel = np.hanning(smooth_len + 2)[1:-1]
    kernel /= np.sum(kernel)
    env_smooth = np.convolve(np.pad(env, smooth_len // 2, mode="edge"), kernel, mode="valid")
    # Ensure envelope never drops below instantaneous lookahead peak
    env_final = np.maximum(env_la, env_smooth)

    # 3. Soft-knee gain computer in dB domain
    env_db = 20.0 * np.log10(np.maximum(env_final, 1e-12))
    gain_db = np.zeros(n, dtype=np.float64)

    # Inside soft knee: [thresh_db, ceiling_db + knee_db]
    knee_hi = ceiling_db + knee_db
    in_knee = (env_db > thresh_db) & (env_db < knee_hi)
    above = env_db >= knee_hi

    if np.any(in_knee):
        d = env_db[in_knee] - thresh_db
        # Quadratic transition smoothly curving slope 1:1 -> inf:1 at knee_hi
        gain_db[in_knee] = -(d * d) / (4.0 * knee_db)
    if np.any(above):
        gain_db[above] = ceiling_db - env_db[above]

    gain_lin = np.power(10.0, gain_db / 20.0)
    out = x * gain_lin[:, None]

    # 4. Ultra-clean final ceiling safety guard (strictly <= ceiling, zero hard-clip!)
    # Smoothly compresses only any micro-overshoot above 0.992 * ceiling into ceiling.
    soft_margin = 0.008 * ceiling
    safe_thresh = ceiling - soft_margin
    abs_out = np.abs(out)
    over = abs_out > safe_thresh
    if np.any(over):
        excess = abs_out[over] - safe_thresh
        compressed = safe_thresh + soft_margin * np.tanh(excess / soft_margin)
        out[over] = np.sign(out[over]) * compressed

    # Absolute numerical guard against float32 rounding above ceiling
    out32 = np.clip(out, -ceiling, ceiling).astype(np.float32)
    max_gr_db = float(-np.min(gain_db)) if gain_db.size else 0.0
    return out32, max_gr_db


# ---------------------------------------------------------------------------
# Summary Table & CLI
# ---------------------------------------------------------------------------

def _format_cue_params(cue):
    ctype = cue["type"]
    if ctype == "muffle":
        return (
            f"cutoff={cue.get('cutoff_hz', 580)}Hz "
            f"dip={cue.get('dip_db', -2.5)}dB "
            f"sweep={cue.get('sweep_in', 0.4)}s"
        )
    if ctype == "tape_stop":
        return f"dur={cue.get('dur', 0.45)}s end_rate={cue.get('end_rate', 0.12)}x"
    if ctype == "silence":
        return (
            f"fade={float(cue.get('fade_ms', 3.0)):.1f}ms "
            f"mute_sfx={bool(cue.get('mute_sfx', True))}"
        )
    if ctype == "bass_boost":
        return (
            f"gain={float(cue.get('gain_db', 3.0)):+.1f}dB "
            f"<={float(cue.get('freq_hz', 95.0)):.0f}Hz "
            f"pres={float(cue.get('presence_db', 0.8)):+.1f}dB "
            f"fade={float(cue.get('fade_ms', 35.0)):.0f}ms"
        )
    if ctype == "whoosh":
        return f"dur={cue.get('dur', 0.32)}s gain={float(cue.get('gain_db', -9.0)):+.1f}dB"
    if ctype == "shutter":
        return f"mirror={float(cue.get('mirror_ms', 38.0)):.0f}ms gain={float(cue.get('gain_db', -7.5)):+.1f}dB"
    if ctype == "sub_drop":
        return f"dur={cue.get('dur', 0.85)}s gain={float(cue.get('gain_db', -6.0)):+.1f}dB"
    if ctype == "riser":
        style = str(cue.get("style", "tonal")).lower()
        root_str = f" root={float(cue.get('root_hz', 65.41)):.1f}Hz" if style == "tonal" else ""
        return f"style={style} dur={cue.get('dur', 1.80)}s{root_str} gain={float(cue.get('gain_db', -10.5)):+.1f}dB"
    if ctype == "reverb_hit":
        return f"dur={cue.get('dur', 1.20)}s gain={float(cue.get('gain_db', -11.0)):+.1f}dB"
    if ctype == "scratch":
        return f"dur={float(cue.get('dur', 0.38)):.2f}s gain={float(cue.get('gain_db', -6.5)):+.1f}dB"
    if ctype == "tick":
        style = str(cue.get("style", "countdown")).lower()
        pitch = float(cue.get("pitch_hz", cue.get("freq_hz", 1850.0)))
        return f"style={style} pitch={pitch:.0f}Hz gain={float(cue.get('gain_db', -8.5)):+.1f}dB"
    return ""


def _format_cue_time(cue):
    ctype = cue["type"]
    if ctype in ("muffle", "silence", "bass_boost"):
        return f"{float(cue['start']):6.2f}s -> {float(cue['end']):6.2f}s"
    if ctype == "tape_stop":
        s = float(cue["start"])
        d = float(cue.get("dur", 0.45))
        return f"{s:6.2f}s -> {s + d:6.2f}s"
    if ctype == "riser":
        e = float(cue["end"])
        d = float(cue.get("dur", 1.80))
        return f"{max(0.0, e - d):6.2f}s -> {e:6.2f}s"
    return f"  t={float(cue['t']):6.2f}s       "


def print_summary(
    audio_path,
    out_path,
    duration_sec,
    cues,
    in_peak_db,
    in_rms_db,
    sfx_peak_db,
    pre_lim_peak_db,
    out_peak_db,
    out_rms_db,
    max_gr_db,
    clipped_samples,
    global_sfx_gain_db,
):
    sep = "-" * 86
    print(sep)
    print(f"mix_audio_fx | {os.path.basename(audio_path)} -> {os.path.basename(out_path)}")
    print(
        f"Format: {SAMPLE_RATE}Hz stereo | Duration: {duration_sec:.2f}s | "
        f"Cues: {len(cues)} | Global SFX trim: {global_sfx_gain_db:+.1f} dB"
    )
    print(sep)
    if cues:
        print(f"{'#':>3}  {'TYPE':<11} {'TIMING':<19} {'SOURCE':<18} {'PARAMS'}")
        print(sep)
        for idx, c in enumerate(cues, 1):
            src = str(c.get("_source", "explicit"))[:18]
            print(
                f"{idx:>3}  {c['type']:<11} {_format_cue_time(c):<19} "
                f"{src:<18} {_format_cue_params(c)}"
            )
    else:
        print("  (No FX cues applied - clean mastered pass-through)")
    print(sep)
    out_size_kb = (os.path.getsize(out_path) / 1024.0) if os.path.exists(out_path) else 0.0
    print(
        f"Levels:  In Peak {in_peak_db:+.2f} dBFS (RMS {in_rms_db:+.2f} dBFS) | "
        f"SFX Bus Peak {sfx_peak_db:+.2f} dBFS"
    )
    print(
        f"Master:  Pre-Lim {pre_lim_peak_db:+.2f} dBFS | Max GR {max_gr_db:.2f} dB | "
        f"Out Peak {out_peak_db:+.2f} dBFS (RMS {out_rms_db:+.2f} dBFS) | "
        f"Clipped: {clipped_samples} | Size: {out_size_kb:.1f} KB"
    )
    print(sep)


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Pro Sound Design & Audio Filter Engine (zero external SFX samples)."
    )
    p.add_argument("--audio", required=True, help="Input studio track (.m4a, .mp4, .wav, .mp3, etc.).")
    p.add_argument("--out", required=True, help="Output audio path (.m4a, .mp3, .wav, .flac).")
    p.add_argument("--fx-json", default=None, help="JSON file containing explicit audio FX / SFX cues.")
    p.add_argument("--manifest", default=None, help="Optional compilation cut_list.json manifest.")
    p.add_argument(
        "--auto-sfx",
        action="store_true",
        help="Auto-extract swish-free SFX cues (shutter/sub_drop/tonal riser) from --manifest.",
    )
    p.add_argument(
        "--include-whoosh",
        action="store_true",
        help="Also emit auto-extracted whoosh SFX on whip/zoom/spin cuts with --auto-sfx (off by default).",
    )
    p.add_argument(
        "--no-auto-riser",
        action="store_true",
        help="Disable the automatic 1.4s tonal riser leading into the first major drop.",
    )
    p.add_argument(
        "--min-gap-scale",
        type=float,
        default=1.0,
        help="Multiplier for auto-SFX minimum spacing (default: 1.0; >1.0 = sparser).",
    )
    p.add_argument(
        "--audio-offset",
        type=float,
        default=0.0,
        help="Seconds offset added to manifest timestamps when mapping onto audio (default: 0.0).",
    )
    p.add_argument(
        "--sfx-gain",
        type=float,
        default=0.0,
        help="Global gain trim in dB for all synthesized SFX layers (default: 0.0).",
    )
    p.add_argument(
        "--ceiling-db",
        type=float,
        default=LIMITER_CEILING_DB,
        help=f"Master peak limiter ceiling in dBFS (default: {LIMITER_CEILING_DB}).",
    )
    p.add_argument(
        "--bitrate",
        default="256k",
        help="Output compressed audio bitrate (default: 256k).",
    )
    p.add_argument("--start", type=float, default=None, help="Optional input slice start in seconds.")
    p.add_argument("--duration", type=float, default=None, help="Optional input slice duration in seconds.")
    p.add_argument(
        "--dump-cues",
        default=None,
        help="Optional path to save the final merged cue list JSON for inspection/editing.",
    )
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)

    # 1. Decode input music to stereo 48kHz float32
    music = decode_audio(args.audio, start_sec=args.start, duration_sec=args.duration)
    n_samples = music.shape[0]
    duration_sec = n_samples / SAMPLE_RATE

    in_peak_db = lin_to_db(np.max(np.abs(music)))
    in_rms_db = lin_to_db(np.sqrt(np.mean(music.astype(np.float64) ** 2)))

    # 2. Gather explicit & auto-extracted cues
    explicit_cues = []
    auto_cues = []

    if args.fx_json:
        explicit_cues.extend(load_fx_json(args.fx_json))

    if args.manifest:
        extracted_auto, embedded_fx = extract_auto_cues_from_manifest(
            args.manifest,
            include_riser=(not args.no_auto_riser),
            include_whoosh=bool(args.include_whoosh),
            min_gap_scale=max(0.2, float(args.min_gap_scale)),
            audio_offset=float(args.audio_offset),
        )
        if embedded_fx:
            explicit_cues.extend(embedded_fx)
        if args.auto_sfx:
            auto_cues.extend(extracted_auto)

    all_cues = merge_cues(explicit_cues, auto_cues)

    if args.dump_cues:
        clean_dump = [
            {k: v for k, v in c.items() if not k.startswith("_")}
            for c in all_cues
        ]
        with open(args.dump_cues, "w", encoding="utf-8") as f:
            json.dump({"cues": clean_dump}, f, indent=2)

    # 3. Apply Music Filter Automation (tape_stop -> muffle -> bass_boost -> silence)
    processed_music = music.copy()
    tape_cues = [c for c in all_cues if c["type"] == "tape_stop"]
    muffle_cues = [c for c in all_cues if c["type"] == "muffle"]
    bass_boost_cues = [c for c in all_cues if c["type"] == "bass_boost"]
    silence_cues = [c for c in all_cues if c["type"] == "silence"]
    sfx_cues = [c for c in all_cues if c["type"] in SFX_TYPES]

    for c in tape_cues:
        processed_music = apply_tape_stop_cue(processed_music, c)
    for c in muffle_cues:
        processed_music = apply_muffle_cue(processed_music, c)
    for c in bass_boost_cues:
        processed_music = apply_bass_boost_cue(processed_music, c)
    for c in silence_cues:
        processed_music = apply_silence_cue(processed_music, c)

    # 4. Synthesize & Mix SFX Bus (and optionally carve silence vacuums on bleeding SFX)
    sfx_bus, _ = render_sfx_bus(n_samples, sfx_cues, global_sfx_gain_db=args.sfx_gain)
    for c in silence_cues:
        if bool(c.get("mute_sfx", True)):
            sfx_bus = apply_silence_cue(sfx_bus, c)
    sfx_peak_db = lin_to_db(np.max(np.abs(sfx_bus))) if sfx_cues else -120.0

    mixed = processed_music + sfx_bus
    pre_lim_peak_db = lin_to_db(np.max(np.abs(mixed)))

    # 5. Broadcast-Clean Lookahead Soft-Knee Limiter (capped at -1.0 dBFS)
    ceiling_db = min(-0.1, float(args.ceiling_db))
    mastered, max_gr_db = apply_soft_lookahead_limiter(mixed, ceiling_db=ceiling_db)

    out_peak_lin = float(np.max(np.abs(mastered)))
    out_peak_db = lin_to_db(out_peak_lin)
    out_rms_db = lin_to_db(np.sqrt(np.mean(mastered.astype(np.float64) ** 2)))
    clipped_samples = int(np.sum(np.abs(mastered) >= 0.9999))

    # 6. Encode final broadcast stereo 48kHz audio
    encode_audio(mastered, args.out, bitrate=args.bitrate)

    # 7. Print clean summary table
    print_summary(
        audio_path=args.audio,
        out_path=args.out,
        duration_sec=duration_sec,
        cues=all_cues,
        in_peak_db=in_peak_db,
        in_rms_db=in_rms_db,
        sfx_peak_db=sfx_peak_db,
        pre_lim_peak_db=pre_lim_peak_db,
        out_peak_db=out_peak_db,
        out_rms_db=out_rms_db,
        max_gr_db=max_gr_db,
        clipped_samples=clipped_samples,
        global_sfx_gain_db=args.sfx_gain,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
