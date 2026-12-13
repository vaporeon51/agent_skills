#!/usr/bin/env python3
"""
Portable Musical Beat, Downbeat & Energy Section Analyzer for K-Pop Compilations.

Decodes any audio file via ffmpeg into mono PCM and uses NumPy + SciPy
(zero librosa dependency) to compute:
  - Exact BPM via baseline-subtracted spectral-flux onset autocorrelation
  - Beat-0 phase alignment and Bar-1 downbeat anchor (using low-band bass + onset energy)
  - Bar-by-bar RMS energy, low-band bass energy, onset density, and energy tiers
  - Contiguous musical section map (INTRO/OUTRO, LOW, GROOVE-MID, HIGH-DROP)

Usage:
  analyze_beats.py <audio_file> <out_beats.json> [--bpm-min 80] [--bpm-max 180]
"""
import argparse
import json
import math
import os
import shutil
import subprocess
import sys


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


def require_deps():
    try:
        import numpy as np
        from scipy import ndimage, signal
        return np, signal, ndimage
    except ImportError:
        sys.stderr.write(
            "Error: analyze_beats.py requires 'numpy' and 'scipy'.\n"
            "Install them in your active Python environment:\n"
            "  pip install numpy scipy\n"
            "Or run with uv:\n"
            "  uv run --with numpy --with scipy python3 scripts/analyze_beats.py ...\n"
        )
        sys.exit(1)


def decode_audio_pcm(audio_path, sr=22050):
    """Decode audio file to mono float32 PCM samples via ffmpeg."""
    np, _, _ = require_deps()
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", audio_path,
        "-vn", "-ac", "1", "-ar", str(sr),
        "-f", "f32le", "-",
    ]
    raw = subprocess.check_output(cmd)
    if not raw:
        raise RuntimeError(f"Decoded 0 audio bytes from: {audio_path}")
    samples = np.frombuffer(raw, dtype=np.float32).astype(np.float64)
    return samples


def compute_onset_envelope(samples, sr, nperseg=1024, hop=256):
    """Compute positive log-spectral-flux onset strength envelope."""
    np, signal, ndimage = require_deps()
    freqs, times, zxx = signal.stft(
        samples,
        fs=sr,
        window="hann",
        nperseg=nperseg,
        noverlap=nperseg - hop,
        boundary="zeros",
        padded=True,
    )
    mag = np.abs(zxx)
    log_mag = np.log1p(10.0 * mag)

    # Focus on musical percussive band (40 Hz .. 6000 Hz)
    band = (freqs >= 40.0) & (freqs <= min(6000.0, sr * 0.48))
    if not np.any(band):
        band = np.ones_like(freqs, dtype=bool)
    spec = log_mag[band, :]

    # Positive spectral flux across frames (prepend zeros so t=0 transients register)
    diff = np.diff(spec, axis=1, prepend=np.zeros((spec.shape[0], 1), dtype=spec.dtype))
    flux = np.mean(np.maximum(0.0, diff), axis=0)

    env_fps = sr / float(hop)
    med_win = max(3, int(round(0.25 * env_fps)) | 1)
    baseline = ndimage.median_filter(flux, size=med_win)
    onset = np.maximum(0.0, flux - baseline)

    peak = float(np.percentile(onset, 99.5)) if len(onset) else 1.0
    if peak > 1e-9:
        onset = onset / peak
    return onset, times, env_fps


def estimate_bpm(onset, env_fps, bpm_min=80.0, bpm_max=180.0):
    """Estimate exact BPM via FFT autocorrelation + harmonic comb + parabolic refinement."""
    np, _, _ = require_deps()
    n = len(onset)
    if n < 16:
        raise RuntimeError("Audio is too short for BPM estimation.")

    nfft = 1 << (2 * n - 1).bit_length()
    spec = np.fft.rfft(onset, n=nfft)
    ac = np.fft.irfft(spec * np.conj(spec), n=nfft)[:n]
    # Unbiased normalization by frame overlap count
    ac = ac / np.maximum(1.0, np.arange(n, 0, -1, dtype=np.float64))

    lag_min = max(2, int(math.floor(60.0 * env_fps / bpm_max)))
    lag_max = min(n // 2 - 1, int(math.ceil(60.0 * env_fps / bpm_min)))
    if lag_max <= lag_min:
        raise RuntimeError("Audio is too short for the requested BPM range.")

    best_lag = lag_min
    best_score = -1e18
    comb_scores = np.full(lag_max + 2, -1e18, dtype=np.float64)

    for lag in range(lag_min, lag_max + 1):
        bpm_cand = 60.0 * env_fps / float(lag)
        # Gentle perceptual tempo prior centered at 120 BPM breaks exact octave ties cleanly
        oct_dist = math.log2(max(1e-3, bpm_cand) / 120.0)
        prior = 0.85 + 0.15 * math.exp(-0.5 * (oct_dist / 0.55) ** 2)

        # Harmonic comb reinforces true beat periodicity across 1x, 2x, 3x, 4x lags
        val = ac[lag]
        if 2 * lag < n:
            val += 0.50 * ac[2 * lag]
        if 3 * lag < n:
            val += 0.25 * ac[3 * lag]
        if 4 * lag < n:
            val += 0.20 * ac[4 * lag]

        score = val * prior
        comb_scores[lag] = score
        if score > best_score:
            best_score = score
            best_lag = lag

    # Parabolic sub-frame refinement on raw autocorrelation around best_lag
    refined_lag = float(best_lag)
    if 1 <= best_lag < n - 1:
        y0, y1, y2 = ac[best_lag - 1], ac[best_lag], ac[best_lag + 1]
        denom = y0 - 2.0 * y1 + y2
        if abs(denom) > 1e-12:
            delta = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
            refined_lag = best_lag + delta

    # If 4x bar lag is a clear local peak, refine period to 4x higher fractional accuracy
    lag4 = int(round(4.0 * refined_lag))
    if 2 <= lag4 < n - 2:
        local_slice = ac[lag4 - 2 : lag4 + 3]
        rel_idx = int(np.argmax(local_slice))
        p4 = lag4 - 2 + rel_idx
        if 1 <= p4 < n - 1 and ac[p4] > 0.35 * ac[best_lag]:
            y0, y1, y2 = ac[p4 - 1], ac[p4], ac[p4 + 1]
            denom = y0 - 2.0 * y1 + y2
            delta4 = 0.0
            if abs(denom) > 1e-12:
                delta4 = max(-0.5, min(0.5, 0.5 * (y0 - y2) / denom))
            cand_lag = (p4 + delta4) / 4.0
            if abs(cand_lag - refined_lag) <= 0.6:
                refined_lag = cand_lag

    beat_dur_sec = refined_lag / float(env_fps)
    bpm = 60.0 / beat_dur_sec
    return bpm, beat_dur_sec


def compute_lowband_envelope(samples, sr, times, cutoff_hz=180.0):
    """Compute low-band (<180 Hz) bass RMS envelope aligned to STFT timestamps."""
    np, signal, _ = require_deps()
    nyq = sr * 0.5
    wn = min(0.95, max(0.002, cutoff_hz / nyq))
    sos = signal.butter(4, wn, btype="low", output="sos")
    bass = signal.sosfiltfilt(sos, samples)
    bass_sq = bass * bass

    # Frame-aligned RMS using cumulative sum over ±30ms window
    win_half = max(1, int(round(0.030 * sr)))
    csum = np.concatenate([[0.0], np.cumsum(bass_sq)])
    centers = np.clip(np.round(times * sr).astype(np.int64), 0, len(samples))
    lo = np.clip(centers - win_half, 0, len(samples))
    hi = np.clip(centers + win_half, 0, len(samples))
    denom = np.maximum(1, hi - lo)
    bass_rms = np.sqrt(np.maximum(0.0, (csum[hi] - csum[lo]) / denom))
    return bass, bass_rms


def align_beats_and_downbeat(onset, bass_rms, times, duration_sec, beat_dur_sec, beats_per_bar=4):
    """Find beat-0 phase offset and bar-1 downbeat phase."""
    np, _, _ = require_deps()

    # Smooth onset slightly (~15ms) so slight micro-timing doesn't miss grid evaluation
    if len(times) > 1:
        dt = float(times[1] - times[0])
    else:
        dt = 0.01
    sigma_frames = max(0.5, 0.015 / max(dt, 1e-4))
    radius = max(1, int(math.ceil(2.5 * sigma_frames)))
    k = np.arange(-radius, radius + 1, dtype=np.float64)
    kern = np.exp(-0.5 * (k / sigma_frames) ** 2)
    kern /= float(np.sum(kern))
    onset_sm = np.convolve(onset, kern, mode="same")

    # Search 240 candidate phases across [0, beat_dur_sec)
    n_phases = 240
    phases = np.linspace(0.0, beat_dur_sec, n_phases, endpoint=False)
    best_phi = 0.0
    best_val = -1.0
    for phi in phases:
        grid = np.arange(phi, duration_sec, beat_dur_sec)
        if len(grid) == 0:
            continue
        vals = np.interp(grid, times, onset_sm)
        score = float(np.sum(vals))
        if score > best_val:
            best_val = score
            best_phi = float(phi)

    beats = np.arange(best_phi, duration_sec - 1e-4, beat_dur_sec)
    if len(beats) == 0:
        beats = np.array([0.0], dtype=np.float64)

    # Identify which beat mod beats_per_bar carries the strongest Bar-1 downbeat impulse
    bass_peak = float(np.percentile(bass_rms, 99.0)) if len(bass_rms) else 1.0
    bass_norm = bass_rms / max(bass_peak, 1e-9)
    # Positive bass rise (kick hit)
    bass_flux = np.maximum(0.0, np.diff(bass_norm, prepend=bass_norm[:1]))
    beat_onsets = np.interp(beats, times, onset_sm)
    beat_bass = np.interp(beats, times, bass_norm) + 1.5 * np.interp(beats, times, bass_flux)

    best_mod = 0
    best_bar_score = -1.0
    for mod in range(min(beats_per_bar, len(beats))):
        idxs = np.arange(mod, len(beats), beats_per_bar)
        score = float(np.mean(beat_onsets[idxs] + 0.65 * beat_bass[idxs]))
        if score > best_bar_score:
            best_bar_score = score
            best_mod = mod

    bar0_sec = float(beats[best_mod])
    return best_phi, bar0_sec, best_mod, beats


def profile_bars_and_sections(samples, bass_samples, sr, onset, times, duration_sec, bar0_sec, bar_dur_sec):
    """Compute bar-by-bar RMS, low-band bass energy, energy tiers, and contiguous sections."""
    np, _, _ = require_deps()
    bars = []
    t = bar0_sec
    idx = 0
    while t < duration_sec - 0.10:
        t_end = min(duration_sec, t + bar_dur_sec)
        s0 = max(0, int(round(t * sr)))
        s1 = min(len(samples), int(round(t_end * sr)))
        if s1 <= s0:
            break
        seg = samples[s0:s1]
        bseg = bass_samples[s0:s1]
        rms = float(np.sqrt(np.mean(seg * seg)))
        bass_rms = float(np.sqrt(np.mean(bseg * bseg)))
        rms_db = 20.0 * math.log10(max(rms, 1e-7))

        t_mask = (times >= t) & (times < t_end)
        onset_mean = float(np.mean(onset[t_mask])) if np.any(t_mask) else 0.0

        bars.append({
            "bar_index": idx,
            "start_sec": round(t, 4),
            "end_sec": round(t_end, 4),
            "dur_sec": round(t_end - t, 4),
            "rms": rms,
            "rms_db": round(rms_db, 2),
            "bass_rms": bass_rms,
            "onset_density": round(onset_mean, 4),
        })
        idx += 1
        t += bar_dur_sec

    if not bars:
        return [], []

    rms_arr = np.array([b["rms"] for b in bars], dtype=np.float64)
    bass_arr = np.array([b["bass_rms"] for b in bars], dtype=np.float64)
    rms_ref = float(np.percentile(rms_arr, 95)) or 1.0
    bass_ref = float(np.percentile(bass_arr, 95)) or 1.0

    energies = []
    for b in bars:
        rn = min(1.0, b["rms"] / max(rms_ref, 1e-9))
        bn = min(1.0, b["bass_rms"] / max(bass_ref, 1e-9))
        e = 0.65 * rn + 0.35 * bn
        b["rms_norm"] = round(rn, 4)
        b["bass_norm"] = round(bn, 4)
        b["energy_score"] = round(e, 4)
        b["rms"] = round(b["rms"], 6)
        b["bass_rms"] = round(b["bass_rms"], 6)
        energies.append(e)

    e_arr = np.array(energies, dtype=np.float64)
    high_thresh = max(0.68, float(np.percentile(e_arr, 65)))
    mid_thresh = max(0.32, float(np.percentile(e_arr, 25)))
    n_bars = len(bars)

    for i, b in enumerate(bars):
        e = b["energy_score"]
        is_edge = (i < 2) or (i >= n_bars - 2)
        if is_edge and e < mid_thresh * 1.15:
            tier = "INTRO/OUTRO"
        elif e >= high_thresh:
            tier = "HIGH-DROP"
        elif e >= mid_thresh:
            tier = "GROOVE-MID"
        else:
            tier = "LOW"
        b["energy_tier"] = tier

    # Build contiguous section summary
    sections = []
    cur = None
    for b in bars:
        if cur is None or cur["tier"] != b["energy_tier"]:
            if cur is not None:
                cur["avg_energy"] = round(cur["_sum_e"] / cur["bar_count"], 4)
                del cur["_sum_e"]
                sections.append(cur)
            cur = {
                "section_index": len(sections),
                "tier": b["energy_tier"],
                "start_bar": b["bar_index"],
                "end_bar": b["bar_index"],
                "bar_count": 1,
                "start_sec": b["start_sec"],
                "end_sec": b["end_sec"],
                "dur_sec": b["dur_sec"],
                "_sum_e": b["energy_score"],
            }
        else:
            cur["end_bar"] = b["bar_index"]
            cur["bar_count"] += 1
            cur["end_sec"] = b["end_sec"]
            cur["dur_sec"] = round(cur["end_sec"] - cur["start_sec"], 4)
            cur["_sum_e"] += b["energy_score"]
    if cur is not None:
        cur["avg_energy"] = round(cur["_sum_e"] / cur["bar_count"], 4)
        del cur["_sum_e"]
        sections.append(cur)

    return bars, sections


def main():
    ap = argparse.ArgumentParser(
        description="Analyze audio BPM, downbeat grid, and bar-by-bar RMS/bass energy sections."
    )
    ap.add_argument("audio_file", help="Path to studio audio file (m4a, mp3, wav, flac, mp4, etc.)")
    ap.add_argument("out_beats_json", help="Output path for beats & section JSON")
    ap.add_argument("--bpm-min", type=float, default=80.0, help="Minimum candidate BPM (default: 80)")
    ap.add_argument("--bpm-max", type=float, default=180.0, help="Maximum candidate BPM (default: 180)")
    ap.add_argument("--beats-per-bar", type=int, default=4, help="Beats per musical bar (default: 4)")
    ap.add_argument("--sr", type=int, default=22050, help="Analysis sample rate in Hz (default: 22050)")
    ap.add_argument("--hop", type=int, default=256, help="STFT hop size in samples (default: 256)")
    args = ap.parse_args()

    require_bin("ffmpeg")
    require_deps()

    if not os.path.exists(args.audio_file):
        sys.exit(f"Error: audio file not found: {args.audio_file}")
    if args.bpm_min <= 0 or args.bpm_max <= args.bpm_min:
        sys.exit("Error: require 0 < --bpm-min < --bpm-max.")
    if args.beats_per_bar < 1:
        sys.exit("Error: --beats-per-bar must be >= 1.")

    samples = decode_audio_pcm(args.audio_file, sr=args.sr)
    duration_sec = len(samples) / float(args.sr)
    onset, times, env_fps = compute_onset_envelope(samples, sr=args.sr, nperseg=1024, hop=args.hop)
    bpm, beat_dur_sec = estimate_bpm(onset, env_fps, bpm_min=args.bpm_min, bpm_max=args.bpm_max)
    bass_samples, bass_rms = compute_lowband_envelope(samples, args.sr, times, cutoff_hz=180.0)
    beat0_sec, bar0_sec, downbeat_mod, beats = align_beats_and_downbeat(
        onset, bass_rms, times, duration_sec, beat_dur_sec, beats_per_bar=args.beats_per_bar
    )
    bar_dur_sec = beat_dur_sec * args.beats_per_bar
    bars, sections = profile_bars_and_sections(
        samples, bass_samples, args.sr, onset, times, duration_sec, bar0_sec, bar_dur_sec
    )

    result = {
        "audio_file": os.path.basename(args.audio_file),
        "duration_sec": round(duration_sec, 4),
        "sample_rate": args.sr,
        "bpm": round(bpm, 3),
        "beat_dur_sec": round(beat_dur_sec, 5),
        "bar_dur_sec": round(bar_dur_sec, 5),
        "beats_per_bar": args.beats_per_bar,
        "beat0_sec": round(beat0_sec, 4),
        "bar0_sec": round(bar0_sec, 4),
        "downbeat_offset_beats": int(downbeat_mod),
        "beat_count": int(len(beats)),
        "bar_count": int(len(bars)),
        "beats": [round(float(b), 4) for b in beats],
        "bars": bars,
        "sections": sections,
    }

    out_dir = os.path.dirname(os.path.abspath(args.out_beats_json))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out_beats_json, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    print(
        f"Analyzed {os.path.basename(args.audio_file)}: dur={duration_sec:.2f}s | "
        f"BPM={bpm:.2f} (beat={beat_dur_sec:.4f}s, bar={bar_dur_sec:.4f}s) | "
        f"beat0={beat0_sec:.3f}s, bar0={bar0_sec:.3f}s | {len(bars)} bars, {len(sections)} sections"
    )
    for sec in sections:
        print(
            f"  Sec {sec['section_index']:02d} [{sec['tier']:11s}] "
            f"bars {sec['start_bar']:02d}-{sec['end_bar']:02d} ({sec['bar_count']:2d} bars) | "
            f"{sec['start_sec']:6.2f}s -> {sec['end_sec']:6.2f}s (avg_energy={sec['avg_energy']:.2f})"
        )
    print(f"Wrote beats map: {args.out_beats_json}")


if __name__ == "__main__":
    main()
