#!/usr/bin/env python3
"""
Exact Song-to-Fancam Choreography Synchronization (Zero Heavy Deps).

Aligns live stage fancams, multi-outfit performances, or concert medleys to a
studio master track with ~1-20 ms precision using:
  - 24-band Mel (120-4600 Hz) positive spectral flux (0.35s median baseline)
  - 12-band local-contrast log-mel envelope (0.80s high-pass, weight 0.40)
  - Chunked (16s window, 6s hop) local-z-norm multi-band FFT NCC + parabolic peak fit
  - Chorus-safe peak ratio (peak #1 vs 4th isolated peak >1.5s apart)
  - RANSAC linear drift fit (|drift| <= 1.5%, 45ms inlier band)

Mapping formula:
  fancam_time = offset_0 + (1.0 + drift_rate) * studio_time + acoustic_lead_ms / 1000.0

Examples:
  sync_choreo.py --studio song.mp3 --fancams camA=stage1.mp4 camB=stage2.mp4 --out sync_map.json
  sync_choreo.py --studio song.mp3 --fancam stage1.mp4 --fancam stage2.mp4 --acoustic-lead-ms -20 --out sync_map.json
"""
import sys

sys.dont_write_bytecode = True

import argparse
import json
import os
import shutil
import subprocess
import time
import numpy as np
from scipy import ndimage, signal


def require_bin(name):
    if shutil.which(name) is None:
        sys.exit(f"Error: '{name}' not found in PATH.")


def decode_pcm_mono(path, sr=11025, start_sec=None, dur_sec=None):
    """Decode any audio/video file to mono float64 PCM via ffmpeg."""
    if not os.path.exists(path):
        raise FileNotFoundError(f"Media file not found: {path}")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if start_sec is not None and start_sec > 0.0:
        cmd += ["-ss", f"{start_sec:.4f}"]
    cmd += ["-i", path]
    if dur_sec is not None and dur_sec > 0.0:
        cmd += ["-t", f"{dur_sec:.4f}"]
    cmd += ["-vn", "-ac", "1", "-ar", str(int(sr)), "-f", "f32le", "-"]
    raw = subprocess.check_output(cmd)
    if not raw:
        return np.zeros(0, dtype=np.float64)
    return np.frombuffer(raw, dtype=np.float32).astype(np.float64)


def make_mel_filterbank(sr, nfft, n_mels=24, fmin=120.0, fmax=4600.0):
    def hz_to_mel(hz):
        return 2595.0 * np.log10(1.0 + hz / 700.0)

    def mel_to_hz(mel):
        return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)

    mels = np.linspace(hz_to_mel(fmin), hz_to_mel(fmax), n_mels + 2)
    hzs = mel_to_hz(mels)
    bins = np.floor((nfft + 1) * hzs / sr).astype(int)
    n_bins = nfft // 2 + 1
    fb = np.zeros((n_mels, n_bins), dtype=np.float64)
    for m in range(n_mels):
        left, center, right = bins[m], bins[m + 1], bins[m + 2]
        if center == left:
            center = left + 1
        if right == center:
            right = center + 1
        for k in range(max(0, left), min(n_bins, center)):
            fb[m, k] = (k - left) / float(center - left)
        for k in range(max(0, center), min(n_bins, right)):
            fb[m, k] = (right - k) / float(right - center)
    return fb / np.maximum(fb.sum(axis=1, keepdims=True), 1e-9)


def extract_features(samples, sr=11025, nperseg=512, hop=128, n_mels=24):
    """
    Extract 36-channel float32 feature matrix at 86.13 Hz (11.61ms/frame):
      - 24-band Mel (120-4600 Hz) positive spectral flux with 0.35s median baseline removed
      - 12-band local-contrast log-mel with 0.80s moving mean removed (weight 0.40)
    """
    if samples.size < nperseg:
        return np.zeros((n_mels + n_mels // 2, 0), dtype=np.float32), sr / float(hop)

    _, _, zxx = signal.stft(
        samples,
        fs=sr,
        window="hann",
        nperseg=nperseg,
        noverlap=nperseg - hop,
        boundary="zeros",
        padded=True,
    )
    mag = np.abs(zxx)
    fb = make_mel_filterbank(sr, nperseg, n_mels=n_mels, fmin=120.0, fmax=min(4600.0, sr * 0.45))
    mel_mag = fb @ mag
    ref = float(np.percentile(mel_mag, 95)) if mel_mag.size else 1.0
    log_mel = np.log1p(30.0 * (mel_mag / max(ref, 1e-9)))
    env_fps = sr / float(hop)

    # Channel group 1: positive spectral flux (reverb- & phone-EQ-immune transient lock)
    diff = np.diff(log_mel, axis=1, prepend=log_mel[:, :1])
    flux = np.maximum(0.0, diff)
    med_w = max(5, int(round(0.35 * env_fps)) | 1)
    flux = np.maximum(0.0, flux - ndimage.median_filter(flux, size=(1, med_w)))

    # Channel group 2: local-contrast log-mel (12 pooled bands, 0.80s high-pass)
    mel12 = 0.5 * (log_mel[0::2, :] + log_mel[1::2, :])
    win_c = max(7, int(round(0.80 * env_fps)) | 1)
    mel12_hp = mel12 - ndimage.uniform_filter1d(mel12, size=win_c, axis=1, mode="nearest")

    def normalize_bands(mat, clip_lo=-2.5, clip_hi=4.0):
        mu = np.mean(mat, axis=1, keepdims=True)
        sd = np.std(mat, axis=1, keepdims=True)
        z = np.clip((mat - mu) / np.maximum(sd, 1e-6), clip_lo, clip_hi)
        return z - np.mean(z, axis=1, keepdims=True)

    f1 = normalize_bands(flux, -1.5, 4.0)
    f2 = normalize_bands(mel12_hp, -2.5, 2.5) * 0.40
    feat = np.vstack([f1, f2]).astype(np.float32)
    return feat, env_fps


def multiband_ncc(feat_studio, feat_chunk, env_fps, min_overlap_sec=6.0, smooth_sigma_ms=0.0):
    """
    Exact overlap-energy-normalized multi-band cross-correlation.
    Lag k means chunk[0] aligns with studio[-k], i.e. chunk_time = studio_time + k / env_fps.
    """
    _, ns = feat_studio.shape
    _, nc = feat_chunk.shape
    length = ns + nc - 1
    nfft = 1 << (length - 1).bit_length()

    fs_fft = np.fft.rfft(feat_studio, n=nfft, axis=1)
    fc_fft = np.fft.rfft(feat_chunk, n=nfft, axis=1)
    r_circ = np.fft.irfft(np.sum(fc_fft * np.conj(fs_fft), axis=0), n=nfft)

    lags = np.arange(-(ns - 1), nc, dtype=np.int64)
    r_lin = np.concatenate([r_circ[nfft - (ns - 1) :], r_circ[:nc]])

    ov_start = np.maximum(0, -lags)
    ov_end = np.minimum(ns, nc - lags)
    overlap = np.maximum(0, ov_end - ov_start).astype(np.float64)

    min_ov = max(16, int(round(min(min_overlap_sec, 0.80 * min(ns, nc) / env_fps) * env_fps)))
    valid = overlap >= min_ov

    es = np.concatenate([[0.0], np.cumsum(np.sum(feat_studio.astype(np.float64) ** 2, axis=0))])
    ec = np.concatenate([[0.0], np.cumsum(np.sum(feat_chunk.astype(np.float64) ** 2, axis=0))])
    s0 = np.clip(ov_start, 0, ns)
    s1 = np.clip(ov_end, 0, ns)
    c0 = np.clip(ov_start + lags, 0, nc)
    c1 = np.clip(ov_end + lags, 0, nc)
    e_s = np.maximum(es[s1] - es[s0], 1e-9)
    e_c = np.maximum(ec[c1] - ec[c0], 1e-9)

    score = np.zeros_like(r_lin, dtype=np.float64)
    score[valid] = r_lin[valid] / np.sqrt(e_s[valid] * e_c[valid])

    if smooth_sigma_ms > 0.0:
        sig = (smooth_sigma_ms / 1000.0) * env_fps
        score_sm = ndimage.gaussian_filter1d(score, sigma=sig)
        score_sm[~valid] = 0.0
        return lags, score_sm, score, valid
    return lags, score, score, valid


def analyze_peak(lags, score_search, score_sharp, valid, env_fps, mask_sec=0.35):
    """Find best NCC peak with parabolic sub-frame refinement and chorus-safe peak ratio."""
    v_idx = np.where(valid)[0]
    if len(v_idx) < 16:
        return None
    best_idx = int(v_idx[int(np.argmax(score_search[v_idx]))])

    # Snap within +/-3 frames on unsmoothed sharp score for sub-frame precision
    lo_s = max(0, best_idx - 3)
    hi_s = min(len(score_sharp), best_idx + 4)
    sharp_idx = lo_s + int(np.argmax(score_sharp[lo_s:hi_s]))
    if not valid[sharp_idx]:
        sharp_idx = best_idx

    peak_val = float(score_search[best_idx])
    delta = 0.0
    if 1 <= sharp_idx < len(score_sharp) - 1 and valid[sharp_idx - 1] and valid[sharp_idx + 1]:
        y0, y1, y2 = score_sharp[sharp_idx - 1], score_sharp[sharp_idx], score_sharp[sharp_idx + 1]
        denom = y0 - 2.0 * y1 + y2
        if abs(denom) > 1e-12:
            delta = float(np.clip(0.5 * (y0 - y2) / denom, -0.5, 0.5))

    offset_sec = (float(lags[sharp_idx]) + delta) / env_fps

    mask_f = max(3, int(round(mask_sec * env_fps)))
    bg_mask = valid.copy()
    bg_mask[max(0, best_idx - mask_f) : min(len(score_search), best_idx + mask_f + 1)] = False
    bg = score_search[bg_mask]
    if len(bg) < 16:
        return None

    med = float(np.median(bg))
    mad = float(np.median(np.abs(bg - med)))
    sigma = max(1.4826 * mad, float(np.std(bg)) * 0.5, 1e-9)
    z_score = (peak_val - med) / sigma
    second_peak = float(np.max(bg))

    # Chorus-safe ratio: compare peak #1 against 4th isolated peak (>1.5s apart)
    bg_copy = score_search.copy()
    bg_copy[~valid] = -1e9
    excl = max(mask_f, int(round(1.5 * env_fps)))
    iso_peaks = []
    for _ in range(4):
        idx_k = int(np.argmax(bg_copy))
        val_k = float(bg_copy[idx_k])
        if val_k < -1e8:
            break
        iso_peaks.append((idx_k, val_k))
        bg_copy[max(0, idx_k - excl) : min(len(bg_copy), idx_k + excl + 1)] = -1e9
    floor_peak = iso_peaks[-1][1] if len(iso_peaks) >= 4 else second_peak
    chorus_safe_ratio = (peak_val - med) / max(floor_peak - med, 1e-9)

    return {
        "offset_sec": offset_sec,
        "ncc": float(score_sharp[sharp_idx]),
        "z_score": z_score,
        "chorus_safe_ratio": chorus_safe_ratio,
    }


def merge_ranges(ranges, gap_sec=2.0):
    clean = sorted((float(a), float(b)) for a, b in ranges if b > a + 0.05)
    if not clean:
        return []
    merged = [list(clean[0])]
    for a, b in clean[1:]:
        if a <= merged[-1][1] + gap_sec:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    return [[round(a, 3), round(b, 3)] for a, b in merged]


def sync_features(feat_studio, env_fps, studio_dur, fancam_pcm, sr=11025, chunk_sec=16.0, hop_sec=6.0):
    """Match a fancam PCM array against pre-extracted studio features."""
    t0 = time.perf_counter()
    ff, _ = extract_features(fancam_pcm, sr=sr)
    _, ns = feat_studio.shape
    _, nf = ff.shape
    if ns < 32 or nf < 32:
        return {
            "matched": False,
            "offset_0": 0.0,
            "drift_rate": 0.0,
            "z_score": 0.0,
            "chorus_safe_ratio": 0.0,
            "inliers": 0,
            "total_chunks": 0,
            "resid_ms": 0.0,
            "studio_ranges": [],
            "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
        }

    fancam_dur = nf / env_fps

    # Short clips (<= 23.2s for 16s chunk): direct full-clip exact NCC
    if fancam_dur <= chunk_sec * 1.45:
        lags, _, sc_sh, val = multiband_ncc(
            feat_studio,
            ff,
            env_fps,
            min_overlap_sec=min(8.0, fancam_dur * 0.75),
            smooth_sigma_ms=0.0,
        )
        pk = analyze_peak(lags, sc_sh, sc_sh, val, env_fps)
        elapsed = (time.perf_counter() - t0) * 1000.0
        if pk is None:
            return {
                "matched": False,
                "offset_0": 0.0,
                "drift_rate": 0.0,
                "z_score": 0.0,
                "chorus_safe_ratio": 0.0,
                "inliers": 0,
                "total_chunks": 1,
                "resid_ms": 0.0,
                "studio_ranges": [],
                "elapsed_ms": elapsed,
            }
        matched = bool(
            (pk["z_score"] >= 8.5 and pk["chorus_safe_ratio"] >= 1.20)
            or (pk["z_score"] >= 9.5)
        )
        ranges = []
        if matched:
            s0 = max(0.0, -pk["offset_sec"])
            s1 = min(studio_dur, fancam_dur - pk["offset_sec"])
            if s1 > s0 + 0.05:
                ranges = [[round(s0, 3), round(s1, 3)]]
        return {
            "matched": matched,
            "offset_0": round(pk["offset_sec"], 6),
            "drift_rate": 0.0,
            "z_score": round(pk["z_score"], 3),
            "chorus_safe_ratio": round(pk["chorus_safe_ratio"], 3),
            "inliers": 1 if matched else 0,
            "total_chunks": 1,
            "resid_ms": 0.0,
            "studio_ranges": ranges,
            "elapsed_ms": elapsed,
        }

    # Chunked search across fancam (16s window, 6s hop)
    win_f = int(round(chunk_sec * env_fps))
    step_f = max(1, int(round(hop_sec * env_fps)))
    length = ns + win_f - 1
    nfft = 1 << (length - 1).bit_length()
    fs_conj = np.conj(np.fft.rfft(feat_studio, n=nfft, axis=1))
    es = np.concatenate([[0.0], np.cumsum(np.sum(feat_studio.astype(np.float64) ** 2, axis=0))])
    lags = np.arange(-(ns - 1), win_f, dtype=np.int64)
    ov_start = np.maximum(0, -lags)
    ov_end = np.minimum(ns, win_f - lags)
    overlap = np.maximum(0, ov_end - ov_start).astype(np.float64)
    min_ov = int(round(0.85 * win_f))
    valid = overlap >= min_ov
    s0_idx = np.clip(ov_start, 0, ns)
    s1_idx = np.clip(ov_end, 0, ns)
    e_s = np.maximum(es[s1_idx] - es[s0_idx], 1e-9)
    c0_idx = np.clip(ov_start + lags, 0, win_f)
    c1_idx = np.clip(ov_end + lags, 0, win_f)

    starts = list(range(0, max(1, nf - win_f + 1), step_f))
    if nf > win_f and starts[-1] < nf - win_f:
        starts.append(nf - win_f)

    candidates = []
    max_z = 0.0
    max_ratio = 0.0
    for f0 in starts:
        chunk = ff[:, f0 : f0 + win_f].copy()
        c_mu = np.mean(chunk, axis=1, keepdims=True)
        c_sd = np.maximum(np.std(chunk, axis=1, keepdims=True), 1e-6)
        chunk = (chunk - c_mu) / c_sd

        fc_fft = np.fft.rfft(chunk, n=nfft, axis=1)
        r_circ = np.fft.irfft(np.sum(fc_fft * fs_conj, axis=0), n=nfft)
        r_lin = np.concatenate([r_circ[nfft - (ns - 1) :], r_circ[:win_f]])
        ec = np.concatenate([[0.0], np.cumsum(np.sum(chunk.astype(np.float64) ** 2, axis=0))])
        e_c = np.maximum(ec[c1_idx] - ec[c0_idx], 1e-9)

        score = np.zeros_like(r_lin, dtype=np.float64)
        score[valid] = r_lin[valid] / np.sqrt(e_s[valid] * e_c[valid])
        score_sm = ndimage.gaussian_filter1d(score, sigma=1.0)
        score_sm[~valid] = 0.0

        pk = analyze_peak(lags, score_sm, score, valid, env_fps, mask_sec=0.30)
        if pk is None:
            continue
        max_z = max(max_z, pk["z_score"])
        max_ratio = max(max_ratio, pk["chorus_safe_ratio"])
        if pk["z_score"] >= 5.2 and pk["chorus_safe_ratio"] >= 1.18:
            f_start_s = f0 / env_fps
            f_end_s = (f0 + win_f) / env_fps
            global_off = f_start_s + pk["offset_sec"]
            t_fancam_mid = 0.5 * (f_start_s + f_end_s)
            t_studio_mid = t_fancam_mid - global_off
            candidates.append(
                (t_studio_mid, global_off, pk["z_score"], pk["chorus_safe_ratio"], f_start_s, f_end_s)
            )

    if not candidates:
        return {
            "matched": False,
            "offset_0": 0.0,
            "drift_rate": 0.0,
            "z_score": round(max_z, 3),
            "chorus_safe_ratio": round(max_ratio, 3),
            "inliers": 0,
            "total_chunks": len(starts),
            "resid_ms": 0.0,
            "studio_ranges": [],
            "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
        }

    # RANSAC linear drift consensus over (t_studio_mid -> global_off), |drift| <= 1.5%, 45ms band
    t_arr = np.array([c[0] for c in candidates], dtype=np.float64)
    o_arr = np.array([c[1] for c in candidates], dtype=np.float64)
    z_arr = np.array([c[2] for c in candidates], dtype=np.float64)
    r_arr = np.array([c[3] for c in candidates], dtype=np.float64)

    tol = 0.045
    best_inliers = np.zeros(len(candidates), dtype=bool)
    best_model = (float(o_arr[int(np.argmax(z_arr))]), 0.0)

    hypotheses = [(float(o_arr[i]), 0.0) for i in range(len(candidates))]
    for i in range(len(candidates)):
        for j in range(i + 1, len(candidates)):
            dt = t_arr[j] - t_arr[i]
            if abs(dt) >= 8.0:
                slope = (o_arr[j] - o_arr[i]) / dt
                if abs(slope) <= 0.015:
                    intercept = o_arr[i] - slope * t_arr[i]
                    hypotheses.append((float(intercept), float(slope)))

    best_wscore = -1.0
    for b0, m0 in hypotheses:
        resid = np.abs(o_arr - (b0 + m0 * t_arr))
        inl = resid <= tol
        wscore = float(np.sum(z_arr[inl]))
        if wscore > best_wscore:
            best_wscore = wscore
            best_inliers = inl
            best_model = (b0, m0)

    n_inliers = int(np.sum(best_inliers))
    if n_inliers >= 2:
        ti, oi, wi = t_arr[best_inliers], o_arr[best_inliers], z_arr[best_inliers]
        if (np.max(ti) - np.min(ti)) >= 12.0:
            p = np.polyfit(ti, oi, 1, w=wi)
            slope, intercept = float(p[0]), float(p[1])
            if abs(slope) > 0.015:
                slope, intercept = 0.0, float(np.average(oi, weights=wi))
        else:
            slope, intercept = 0.0, float(np.average(oi, weights=wi))
        resid_ms = float(np.sqrt(np.mean((oi - (intercept + slope * ti)) ** 2)) * 1000.0)
    else:
        intercept, slope = best_model
        resid_ms = 0.0

    inlier_z_sum = float(np.sum(z_arr[best_inliers])) if n_inliers > 0 else 0.0
    inlier_max_z = float(np.max(z_arr[best_inliers])) if n_inliers > 0 else 0.0
    inlier_max_ratio = float(np.max(r_arr[best_inliers])) if n_inliers > 0 else max_ratio

    matched = bool(
        (n_inliers >= 2 and inlier_z_sum >= 13.0 and inlier_max_z >= 6.8)
        or (n_inliers == 1 and inlier_max_z >= 11.0 and inlier_max_ratio >= 1.55)
    )

    studio_ranges = []
    if matched:
        denom = 1.0 + slope
        raw_ranges = []
        for idx, is_inl in enumerate(best_inliers):
            if not is_inl:
                continue
            f_start_s, f_end_s = candidates[idx][4], candidates[idx][5]
            st0 = max(0.0, (f_start_s - intercept) / denom)
            st1 = min(studio_dur, (f_end_s - intercept) / denom)
            if st1 > st0 + 0.05:
                raw_ranges.append((st0, st1))
        studio_ranges = merge_ranges(raw_ranges, gap_sec=2.0)

    return {
        "matched": matched,
        "offset_0": round(intercept, 6),
        "drift_rate": round(slope, 8),
        "z_score": round(max_z, 3),
        "chorus_safe_ratio": round(inlier_max_ratio, 3),
        "inliers": n_inliers,
        "total_chunks": len(starts),
        "resid_ms": round(resid_ms, 3),
        "studio_ranges": studio_ranges,
        "elapsed_ms": (time.perf_counter() - t0) * 1000.0,
    }


def sync_pair(studio_pcm, fancam_pcm, sr=11025, chunk_sec=16.0, hop_sec=6.0):
    """Convenience wrapper to match two mono PCM arrays directly."""
    feat_studio, env_fps = extract_features(studio_pcm, sr=sr)
    studio_dur = len(studio_pcm) / float(sr)
    return sync_features(feat_studio, env_fps, studio_dur, fancam_pcm, sr=sr, chunk_sec=chunk_sec, hop_sec=hop_sec)


def map_studio_to_fancam(entry, studio_time, acoustic_lead_ms=None, audio_offset=0.0):
    """
    Map a studio (or compilation) timestamp to the exact corresponding fancam timestamp.

    Formula:
      fancam_time = offset_0 + (1.0 + drift_rate) * (studio_time + audio_offset) + lead_ms / 1000.0
    """
    lead_ms = entry.get("acoustic_lead_ms", 0.0) if acoustic_lead_ms is None else float(acoustic_lead_ms)
    t_s = float(studio_time) + float(audio_offset)
    return float(entry["offset_0"]) + (1.0 + float(entry.get("drift_rate", 0.0))) * t_s + (lead_ms / 1000.0)


def parse_fancam_spec(raw_spec, used_ids):
    """Parse either 'cam_id=path' or 'path' into a unique (cam_id, path) tuple."""
    if "=" in raw_spec and not os.path.exists(raw_spec):
        cid, path = raw_spec.split("=", 1)
        cid = cid.strip()
        path = path.strip()
    else:
        path = raw_spec.strip()
        cid = os.path.splitext(os.path.basename(path))[0]

    if not cid:
        cid = "cam"
    base_cid = cid
    suffix = 2
    while cid in used_ids:
        cid = f"{base_cid}_{suffix}"
        suffix += 1
    used_ids.add(cid)
    return cid, path


def main():
    ap = argparse.ArgumentParser(
        description="Synchronize live fancams to a studio master track using multi-band Mel flux NCC + RANSAC drift fit."
    )
    ap.add_argument("--studio", required=True, help="Studio master audio or video file")
    ap.add_argument(
        "--fancams",
        nargs="+",
        default=[],
        help="One or more fancam paths (supports 'cam_id=path' or plain 'path')",
    )
    ap.add_argument(
        "--fancam",
        action="append",
        default=[],
        help="Repeatable fancam path (supports 'cam_id=path' or plain 'path')",
    )
    ap.add_argument("--out", required=True, help="Output sync_map.json path")
    ap.add_argument(
        "--acoustic-lead-ms",
        type=float,
        default=0.0,
        help="Acoustic PA-to-mic lead adjustment in ms stored per entry (default: 0.0; arena tip: -20.0)",
    )
    ap.add_argument(
        "--audio-offset",
        type=float,
        default=0.0,
        help="Compilation audio start offset in seconds into studio track (default: 0.0)",
    )
    ap.add_argument("--chunk-sec", type=float, default=16.0, help="Chunk window length in seconds (default: 16.0)")
    ap.add_argument("--hop-sec", type=float, default=6.0, help="Chunk hop step in seconds (default: 6.0)")
    ap.add_argument("--sr", type=int, default=11025, help="Analysis sample rate in Hz (default: 11025)")
    args = ap.parse_args()

    require_bin("ffmpeg")

    raw_fancams = list(args.fancams) + list(args.fancam)
    if not raw_fancams:
        sys.exit("Error: provide at least one fancam via --fancams or --fancam.")

    used_ids = set()
    targets = [parse_fancam_spec(spec, used_ids) for spec in raw_fancams]

    t_start = time.perf_counter()
    studio_pcm = decode_pcm_mono(args.studio, sr=args.sr)
    if studio_pcm.size < 512:
        sys.exit(f"Error: studio track has no usable audio: {args.studio}")
    studio_dur = len(studio_pcm) / float(args.sr)
    feat_studio, env_fps = extract_features(studio_pcm, sr=args.sr)

    sync_map = {}
    matched_count = 0
    for cam_id, fpath in targets:
        try:
            fancam_pcm = decode_pcm_mono(fpath, sr=args.sr)
            res = sync_features(
                feat_studio,
                env_fps,
                studio_dur,
                fancam_pcm,
                sr=args.sr,
                chunk_sec=args.chunk_sec,
                hop_sec=args.hop_sec,
            )
        except Exception as exc:
            sys.stderr.write(f"Warning: failed to decode/sync '{cam_id}' ({fpath}): {exc}\n")
            res = {
                "matched": False,
                "offset_0": 0.0,
                "drift_rate": 0.0,
                "z_score": 0.0,
                "chorus_safe_ratio": 0.0,
                "inliers": 0,
                "total_chunks": 0,
                "resid_ms": 0.0,
                "studio_ranges": [],
                "elapsed_ms": 0.0,
            }

        # Apply optional --audio-offset shift so offset_0 directly maps compilation time t=0 -> fancam time
        offset_0 = float(res["offset_0"])
        drift_rate = float(res["drift_rate"])
        studio_ranges = res["studio_ranges"]
        if res["matched"] and args.audio_offset != 0.0:
            offset_0 = round(offset_0 + (1.0 + drift_rate) * args.audio_offset, 6)
            shifted = []
            for a, b in studio_ranges:
                sa = max(0.0, a - args.audio_offset)
                sb = b - args.audio_offset
                if sb > sa + 0.05:
                    shifted.append([round(sa, 3), round(sb, 3)])
            studio_ranges = shifted

        entry = {
            "path": os.path.abspath(fpath),
            "matched": bool(res["matched"]),
            "offset_0": offset_0,
            "drift_rate": drift_rate,
            "z_score": float(res["z_score"]),
            "chorus_safe_ratio": float(res["chorus_safe_ratio"]),
            "inliers": int(res["inliers"]),
            "total_chunks": int(res["total_chunks"]),
            "resid_ms": float(res["resid_ms"]),
            "studio_ranges": studio_ranges,
            "acoustic_lead_ms": float(args.acoustic_lead_ms),
        }
        sync_map[cam_id] = entry
        if entry["matched"]:
            matched_count += 1
        status = "MATCH" if entry["matched"] else "NO_MATCH"
        print(
            f"[{status:8s}] {cam_id:20s}  offset_0={entry['offset_0']:+8.3f}s  "
            f"drift={entry['drift_rate']*100:+6.3f}%  z={entry['z_score']:5.1f}  "
            f"ratio={entry['chorus_safe_ratio']:4.2f}  inliers={entry['inliers']}/{entry['total_chunks']}  "
            f"resid={entry['resid_ms']:4.1f}ms  ranges={entry['studio_ranges']}"
        )

    out_dir = os.path.dirname(os.path.abspath(args.out))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump(sync_map, fh, indent=2)
        fh.write("\n")

    total_ms = (time.perf_counter() - t_start) * 1000.0
    print(f"Wrote sync map: {args.out} ({matched_count}/{len(targets)} matched in {total_ms:.0f}ms)")


if __name__ == "__main__":
    main()
