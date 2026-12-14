#!/usr/bin/env python3
"""
Zero-Drift Multi-Fancam Beat-Synced Compilation Assembler.

Features:
- Validates cut list upfront: clip existence, in_sec + src_consumed <= clip duration,
  adjacent same-cam rejection (with opt-in <=3-cut "cluster_continue": true outfit
  mini-clusters and back-to-back exact same_file blocking)
- Opt-in Choreo-Sync (--choreo-sync-map + per-cut "choreo_sync": true), internal
  peak-to-beat alignment ("peak_moment_sec" + "align_peak_to"), single-pass 60fps
  cosine velocity ramps ("velocity_ramp"), micro-bounce beat-repeat echoes
  ("repeat_window": forward|pingpong), inline sub-pixel Pillow still cuts
  ("type": "still"), deliberate whitelisted blackout breaths ("type": "blackout"),
  kinetic impact punctuation ("transition": "flash"|"whip_v"|"whip_h",
  "pulse": "drop_kick"), and cohesive YUV-native filmic gloss (--grade none|glossy|glossy-vignette)
- Normalizes every segment to exact uniform WxH, CFR 59.94fps (60000/1001 default),
  yuv420p, setsar=1, bt709 with cumulative exact integer frame counts (zero beat drift!)
- Defaults fade_in=0.0 for instant Frame-0 poster lock (opt-in --fade-in for cinema
  playback) + outro video/audio fade-out
- Muxes 256k AAC stereo studio audio and encodes H.264 High +faststart master MP4
- Automatically runs ffprobe stats, in-memory Frame-0 luma guard (+ opt-in --poster-out),
  opt-in --cut-qa-out Cut-Boundary & Split QA sheets, and tightened blackdetect (d=0.015)

Usage:
  assemble_compilation.py <cut_list.json> <audio_file> <output.mp4> \
    [--width 1080 --height 1440 --fps 60000/1001 --crf 18 --maxrate 14M \
     --choreo-sync-map sync_map.json --grade none|glossy|glossy-vignette \
     --poster-out qa_frame0_poster.jpg --cut-qa-out qa_cuts.jpg]
"""
import argparse
from fractions import Fraction
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True

VALID_CUT_TYPES = {"video", "still", "blackout"}
VALID_TRANSITIONS = {None, "", "cut", "flash", "whip_v", "whip_h"}
VALID_PULSES = {None, "", "none", "drop_kick"}
VALID_GRADES = ("none", "glossy", "glossy-vignette")

FLASH_VF = (
    "eq=brightness='if(lt(t,0.067),0.22*pow(1-t/0.067,2),0)':"
    "gamma='if(lt(t,0.067),1+0.18*pow(1-t/0.067,2),1)':eval=frame"
)
# 8-frame (134ms @ 59.94fps) 1D directional motion-blur entry snaps + subtle highlight lift
# Mutually exclusive timeline-enabled gblur stages decay smoothly to 100% crisp at t >= 0.134s.
WHIP_V_VF = (
    "gblur=sigma=0:sigmaV=44:steps=2:enable='lt(t,0.034)',"
    "gblur=sigma=0:sigmaV=22:steps=2:enable='gte(t,0.034)*lt(t,0.068)',"
    "gblur=sigma=0:sigmaV=10:steps=2:enable='gte(t,0.068)*lt(t,0.101)',"
    "gblur=sigma=0:sigmaV=4:steps=1:enable='gte(t,0.101)*lt(t,0.134)',"
    "eq=brightness='if(lt(t,0.134),0.10*pow(1-t/0.134,2),0)':eval=frame"
)
WHIP_H_VF = (
    "gblur=sigma=44:sigmaV=0:steps=2:enable='lt(t,0.034)',"
    "gblur=sigma=22:sigmaV=0:steps=2:enable='gte(t,0.034)*lt(t,0.068)',"
    "gblur=sigma=10:sigmaV=0:steps=2:enable='gte(t,0.068)*lt(t,0.101)',"
    "gblur=sigma=4:sigmaV=0:steps=1:enable='gte(t,0.101)*lt(t,0.134)',"
    "eq=brightness='if(lt(t,0.134),0.10*pow(1-t/0.134,2),0)':eval=frame"
)
GRADE_FILTERS = {
    "none": None,
    "glossy": (
        "lutyuv=y='clip(val+6*sin(PI*(val-16)/219)-4*sin(2*PI*(val-16)/219),16,235)':"
        "u='clip(128+(val-128)*1.07-1.0,16,240)':"
        "v='clip(128+(val-128)*1.07+1.2,16,240)',"
        "unsharp=3:3:0.30:3:3:0.0"
    ),
    "glossy-vignette": (
        "lutyuv=y='clip(val+9*sin(PI*(val-16)/219)-4*sin(2*PI*(val-16)/219),16,235)':"
        "u='clip(128+(val-128)*1.07-1.0,16,240)':"
        "v='clip(128+(val-128)*1.07+1.2,16,240)',"
        "unsharp=3:3:0.30:3:3:0.0,"
        "vignette=angle=PI/9:eval=init"
    ),
}


def require_bin(name):
    if shutil.which(name) is None:
        sys.stderr.write(f"Error: '{name}' not found in PATH.\n")
        sys.exit(1)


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
    if abs(val - 23.976) < 0.01:
        return Fraction(24000, 1001)
    return Fraction(val).limit_denominator(1001)


def probe_media(path):
    cmd = [
        "ffprobe", "-v", "error",
        "-show_entries", "stream=codec_type,codec_name,width,height,r_frame_rate,avg_frame_rate,nb_frames,duration,bit_rate,sample_rate,channels",
        "-show_entries", "format=duration,size,bit_rate",
        "-of", "json", path,
    ]
    data = json.loads(subprocess.check_output(cmd))
    streams = data.get("streams", [])
    fmt = data.get("format", {})
    vstream = next((s for s in streams if s.get("codec_type") == "video"), None)
    astream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    def parse_rate(r):
        if not r or r == "0/0":
            return 0.0
        n, d = map(float, r.split("/"))
        return n / d if d else 0.0

    dur = float(
        (vstream.get("duration") if vstream else None)
        or fmt.get("duration")
        or (astream.get("duration") if astream else None)
        or 0.0
    )
    info = {
        "duration": dur,
        "size_bytes": int(fmt.get("size") or (os.path.getsize(path) if os.path.exists(path) else 0)),
        "bit_rate": int(fmt.get("bit_rate") or 0),
        "video": None,
        "audio": None,
    }
    if vstream:
        nb = vstream.get("nb_frames")
        info["video"] = {
            "codec": vstream.get("codec_name"),
            "width": int(vstream["width"]),
            "height": int(vstream["height"]),
            "fps": parse_rate(vstream.get("avg_frame_rate")) or parse_rate(vstream.get("r_frame_rate")),
            "nb_frames": int(nb) if (nb and str(nb).isdigit()) else 0,
            "bit_rate": int(vstream.get("bit_rate") or 0),
        }
    if astream:
        info["audio"] = {
            "codec": astream.get("codec_name"),
            "sample_rate": int(astream.get("sample_rate") or 0),
            "channels": int(astream.get("channels") or 0),
            "bit_rate": int(astream.get("bit_rate") or 0),
        }
    return info


def load_sync_map(sync_map_path):
    with open(sync_map_path, "r", encoding="utf-8") as f:
        raw = json.load(f)
    if not isinstance(raw, dict):
        raise ValueError("sync_map.json must be a JSON object mapping cam_id/filename to sync entries.")
    # Support flat {cam_id: {...}} or wrapped {"cams"|"fancams"|"entries": {...}}
    for wrapper_key in ("cams", "fancams", "entries"):
        if wrapper_key in raw and isinstance(raw[wrapper_key], dict):
            return raw[wrapper_key]
    return raw


def lookup_sync_entry(sync_map, cut):
    if not sync_map:
        return None, None
    keys = []
    if cut.get("cam_id"):
        keys.append(cut["cam_id"])
    if cut.get("clip"):
        keys.append(cut["clip"])
        keys.append(os.path.basename(cut["clip"]))
        keys.append(os.path.splitext(os.path.basename(cut["clip"]))[0])
    if cut.get("clip_display"):
        keys.append(cut["clip_display"])
        keys.append(os.path.basename(cut["clip_display"]))
    for k in keys:
        if k in sync_map and isinstance(sync_map[k], dict):
            return k, sync_map[k]
    # Fallback: match entry["path"] by absolute path or basename
    clip_abs = os.path.abspath(cut["clip"]) if cut.get("clip") else None
    clip_base = os.path.basename(clip_abs) if clip_abs else None
    for k, entry in sync_map.items():
        if not isinstance(entry, dict):
            continue
        ep = entry.get("path")
        if ep and clip_abs and (os.path.abspath(ep) == clip_abs or os.path.basename(ep) == clip_base):
            return k, entry
    return None, None


def _get_timing_meta(meta):
    """Extract beat_dur_sec and bar_dur_sec from top-level or nested manifest meta."""
    nested = meta.get("meta") if isinstance(meta.get("meta"), dict) else {}

    def _pick(key):
        if key in nested and nested[key] is not None:
            return float(nested[key])
        if key in meta and meta[key] is not None:
            return float(meta[key])
        return None

    beat_dur = _pick("beat_dur_sec")
    bar_dur = _pick("bar_dur_sec")
    bpm = _pick("bpm")
    if beat_dur is None and bpm and bpm > 0:
        beat_dur = 60.0 / bpm
    if bar_dur is None and beat_dur is not None:
        bar_dur = 4.0 * beat_dur
    if beat_dur is None and bar_dur is not None:
        beat_dur = bar_dur / 4.0
    return beat_dur, bar_dur


def resolve_align_peak_to(spec, target_dur, meta):
    """Resolve align_peak_to (float seconds or symbolic 'beat+1', '0.5*bar', 'center')."""
    if isinstance(spec, (int, float)):
        return float(spec), False
    s = str(spec).strip().lower()
    if s in ("center", "mid", "middle"):
        return 0.5 * target_dur, True

    # Try plain numeric string
    try:
        return float(s), False
    except ValueError:
        pass

    beat_dur, bar_dur = _get_timing_meta(meta)

    m = re.match(r"^(beat|bar)(?:\s*\+\s*([\d.]+))?$", s)
    if m:
        unit, mult_s = m.group(1), m.group(2)
        mult = float(mult_s) if mult_s is not None else 1.0
        base = beat_dur if unit == "beat" else bar_dur
        if base is None or base <= 0:
            raise ValueError(
                f"align_peak_to='{spec}' requires manifest meta.beat_dur_sec (or meta.bar_dur_sec / meta.bpm)"
            )
        return mult * base, False

    m = re.match(r"^([\d.]+)\s*\*\s*(beat|bar)$", s)
    if m:
        mult, unit = float(m.group(1)), m.group(2)
        base = beat_dur if unit == "beat" else bar_dur
        if base is None or base <= 0:
            raise ValueError(
                f"align_peak_to='{spec}' requires manifest meta.beat_dur_sec (or meta.bar_dur_sec / meta.bpm)"
            )
        return mult * base, False

    m = re.match(r"^(beat|bar)\s*\*\s*([\d.]+)$", s)
    if m:
        unit, mult = m.group(1), float(m.group(2))
        base = beat_dur if unit == "beat" else bar_dur
        if base is None or base <= 0:
            raise ValueError(
                f"align_peak_to='{spec}' requires manifest meta.beat_dur_sec (or meta.bar_dur_sec / meta.bpm)"
            )
        return mult * base, False

    raise ValueError(
        f"Unsupported align_peak_to='{spec}' (expected float seconds or 'center', 'beat+N', 'N*bar')"
    )


def cosine_ramp_params(v_edge, v_mid, target_dur):
    """
    Analytical single-pass cosine slowness ramp:
      s(x) = dy/dx = a - b*cos(2*pi*x/X)
      y(x) = a*x - (b*X/(2*pi))*sin(2*pi*x/X),  y(X) = a*X = target_dur
    Returns (a, b, X_src, coeff_sin).
    """
    s_edge = 1.0 / float(v_edge)
    s_mid = 1.0 / float(v_mid)
    a = 0.5 * (s_edge + s_mid)
    b = 0.5 * (s_mid - s_edge)
    x_src = float(target_dur) / a
    coeff_sin = (b * x_src) / (2.0 * math.pi)
    return a, b, x_src, coeff_sin


def solve_cosine_ramp_x(y_target_peak, a, b, x_src, steps=20):
    """Invert strictly monotonic y(x) = a*x - (b*X/(2*pi))*sin(2*pi*x/X) via bisection."""
    if y_target_peak <= 0.0:
        return 0.0
    total_y = a * x_src
    if y_target_peak >= total_y:
        return x_src
    if abs(y_target_peak - 0.5 * total_y) < 1e-9:
        return 0.5 * x_src
    coeff = (b * x_src) / (2.0 * math.pi)
    two_pi_over_x = (2.0 * math.pi) / x_src
    lo, hi = 0.0, x_src
    for _ in range(max(12, steps)):
        mid = 0.5 * (lo + hi)
        ym = a * mid - coeff * math.sin(two_pi_over_x * mid)
        if ym < y_target_peak:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def load_cut_list(cut_list_path):
    with open(cut_list_path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    meta = {}
    if isinstance(raw, list):
        cuts_raw = raw
    elif isinstance(raw, dict) and isinstance(raw.get("cuts"), list):
        cuts_raw = raw["cuts"]
        meta = {k: v for k, v in raw.items() if k != "cuts"}
    else:
        raise ValueError("cut_list.json must be a JSON array of cuts or an object with a 'cuts' array.")

    if not cuts_raw:
        raise ValueError("cut_list.json contains 0 cuts.")

    base_dir = os.path.dirname(os.path.abspath(cut_list_path))
    cuts = []
    for i, item in enumerate(cuts_raw):
        cut_type = str(item.get("type") or "video").strip().lower()
        if cut_type not in VALID_CUT_TYPES:
            raise ValueError(f"Cut #{i}: unsupported type='{cut_type}' (expected video|still|blackout).")

        clip_raw = item.get("clip") or item.get("path")
        if cut_type == "blackout":
            clip_path = None
            clip_display = "blackout"
        else:
            if not clip_raw:
                raise ValueError(f"Cut #{i}: missing 'clip' (or 'path') field.")
            if os.path.isabs(clip_raw) or os.path.exists(clip_raw):
                clip_path = os.path.abspath(clip_raw)
            else:
                clip_path = os.path.abspath(os.path.join(base_dir, clip_raw))
            clip_display = clip_raw

        in_sec_explicit = ("in_sec" in item and item["in_sec"] is not None)
        in_sec = float(item["in_sec"]) if in_sec_explicit else 0.0
        if "dur_sec" in item and item["dur_sec"] is not None:
            dur_sec = float(item["dur_sec"])
        elif "dur" in item and item["dur"] is not None:
            dur_sec = float(item["dur"])
        elif "out_sec" in item and item["out_sec"] is not None:
            dur_sec = float(item["out_sec"]) - in_sec
        else:
            raise ValueError(f"Cut #{i}: missing 'dur_sec' (or 'out_sec') field.")

        cam_id = item.get("cam_id")
        if cam_id is not None:
            cam_id = str(cam_id).strip() or None

        shot_scale = item.get("shot_scale")
        if shot_scale is not None:
            shot_scale = str(shot_scale).strip() or None

        transition = item.get("transition")
        if transition is not None:
            transition = str(transition).strip().lower() or None

        pulse = item.get("pulse")
        if pulse is not None:
            pulse = str(pulse).strip().lower() or None

        zoom_raw = item.get("zoom")
        zoom = None
        if zoom_raw is not None:
            if isinstance(zoom_raw, (int, float)):
                zoom = [float(zoom_raw), float(zoom_raw)]
            elif isinstance(zoom_raw, (list, tuple)) and len(zoom_raw) == 2:
                zoom = [float(zoom_raw[0]), float(zoom_raw[1])]
            else:
                raise ValueError(f"Cut #{i}: 'zoom' must be a 2-element [start, end] array.")

        speed = float(item.get("speed", 1.0)) if item.get("speed") is not None else 1.0

        acoustic_lead_ms = item.get("acoustic_lead_ms")
        if acoustic_lead_ms is not None:
            acoustic_lead_ms = float(acoustic_lead_ms)

        peak_moment_sec = item.get("peak_moment_sec")
        if peak_moment_sec is not None:
            peak_moment_sec = float(peak_moment_sec)

        cuts.append({
            "index": i,
            "type": cut_type,
            "clip": clip_path,
            "clip_display": clip_display,
            "cam_id": cam_id,
            "shot_scale": shot_scale,
            "cluster_continue": bool(item.get("cluster_continue", False)),
            "in_sec": in_sec,
            "in_sec_explicit": in_sec_explicit,
            "dur_sec": dur_sec,
            "speed": speed,
            "choreo_sync": bool(item.get("choreo_sync", False)),
            "acoustic_lead_ms": acoustic_lead_ms,
            "peak_moment_sec": peak_moment_sec,
            "align_peak_to": item.get("align_peak_to"),
            "velocity_ramp": item.get("velocity_ramp"),
            "repeat_window": item.get("repeat_window"),
            "zoom": zoom,
            "cx": float(item.get("cx", 0.5)),
            "cy": float(item.get("cy", 0.5)),
            "transition": transition,
            "pulse": pulse,
            "label": str(item.get("label") or f"cut_{i:02d}"),
        })
    return cuts, meta


def compute_frame_schedule(cuts, fps_float):
    """Compute exact cumulative integer frame schedule (eliminates beat drift across 40-80+ cuts)."""
    cum_sec = 0.0
    cum_frames = 0
    for c in cuts:
        dur = max(0.0, c["dur_sec"])
        target_end_sec = cum_sec + dur
        target_end_frame = int(round(target_end_sec * fps_float))
        n_frames = max(1, target_end_frame - cum_frames)
        c["start_frame"] = cum_frames
        c["n_frames"] = n_frames
        c["cut_start_sec"] = cum_frames / fps_float
        c["actual_dur_sec"] = n_frames / fps_float
        cum_frames += n_frames
        cum_sec = target_end_sec
    return cum_frames, cum_frames / fps_float


def validate_cuts(
    cuts,
    allow_adjacent=False,
    meta=None,
    fps_float=60000.0 / 1001.0,
    audio_offset=0.0,
    sync_map=None,
):
    meta = meta or {}
    errors = []
    warnings = []
    probe_cache = {}

    for c in cuts:
        idx = c["index"]
        label = c["label"]
        ctype = c["type"]

        if c["dur_sec"] <= 0:
            errors.append(f"Cut #{idx} ({label}): dur_sec ({c['dur_sec']:.3f}) <= 0")
            continue

        target_dur = c.get("actual_dur_sec", c["dur_sec"])
        n_frames = c.get("n_frames", max(1, int(round(target_dur * fps_float))))

        if c["transition"] not in VALID_TRANSITIONS:
            errors.append(
                f"Cut #{idx} ({label}): unsupported transition='{c['transition']}' (expected cut|flash|whip_v|whip_h)"
            )
        if c["pulse"] not in VALID_PULSES:
            errors.append(
                f"Cut #{idx} ({label}): unsupported pulse='{c['pulse']}' (expected none|drop_kick)"
            )

        # Blackout cut validation
        if ctype == "blackout":
            if idx == 0:
                errors.append(
                    f"Cut #0 ({label}): type='blackout' is forbidden on Cut #0 "
                    f"(Frame-0 poster lock requires a bright opening frame)"
                )
            c["src_consumed_sec"] = 0.0
            continue

        # Still cut validation
        if ctype == "still":
            path = c["clip"]
            if not path or not os.path.exists(path):
                errors.append(f"Cut #{idx} ({label}): still image not found: {path}")
                continue
            try:
                from PIL import Image
                with Image.open(path) as im:
                    im.verify()
            except ImportError:
                errors.append(f"Cut #{idx} ({label}): Pillow is required for type='still' cuts")
                continue
            except Exception as exc:
                errors.append(f"Cut #{idx} ({label}): invalid still image '{path}': {exc}")
                continue
            z = c["zoom"] or [1.0, 1.0]
            if z[0] < 1.0 or z[1] < 1.0:
                errors.append(f"Cut #{idx} ({label}): still zoom values must be >= 1.0 (got {z})")
            c["zoom"] = z
            c["src_consumed_sec"] = 0.0
            continue

        # Video cut validation
        path = c["clip"]
        if not path or not os.path.exists(path):
            errors.append(f"Cut #{idx} ({label}): clip not found: {path}")
            continue
        if path not in probe_cache:
            probe_cache[path] = probe_media(path)
        info = probe_cache[path]
        if info["video"] is None:
            errors.append(f"Cut #{idx} ({label}): no video stream in {path}")
            continue
        clip_dur = info["duration"]
        c["clip_duration"] = clip_dur

        if c["speed"] <= 0:
            errors.append(f"Cut #{idx} ({label}): speed ({c['speed']}) must be > 0")
            continue

        vr = c.get("velocity_ramp")
        rw = c.get("repeat_window")
        if vr and rw:
            errors.append(f"Cut #{idx} ({label}): cannot combine 'velocity_ramp' and 'repeat_window' on the same cut")
            continue

        # Validate velocity_ramp params
        ramp_params = None
        if vr is not None:
            if not isinstance(vr, dict) or "v_edge" not in vr or "v_mid" not in vr:
                errors.append(f"Cut #{idx} ({label}): velocity_ramp must be {{\"v_edge\": float, \"v_mid\": float}}")
                continue
            v_edge = float(vr["v_edge"])
            v_mid = float(vr["v_mid"])
            if v_edge <= 0 or v_mid <= 0:
                errors.append(f"Cut #{idx} ({label}): velocity_ramp v_edge/v_mid must be > 0")
                continue
            ramp_params = cosine_ramp_params(v_edge, v_mid, target_dur)
            c["_ramp_params"] = ramp_params

        # Validate repeat_window params
        rw_params = None
        if rw is not None:
            if not isinstance(rw, dict):
                errors.append(f"Cut #{idx} ({label}): repeat_window must be a JSON object")
                continue
            rep_dur_raw = rw.get("dur", rw.get("dur_sec"))
            if rep_dur_raw is None or float(rep_dur_raw) <= 0:
                errors.append(f"Cut #{idx} ({label}): repeat_window requires positive 'dur'")
                continue
            rep_dur = float(rep_dur_raw)
            rep_count = int(rw.get("count", 2))
            rep_mode = str(rw.get("mode", "forward")).strip().lower()
            if rep_count < 1:
                errors.append(f"Cut #{idx} ({label}): repeat_window 'count' must be >= 1")
                continue
            if rep_mode not in ("forward", "pingpong"):
                errors.append(f"Cut #{idx} ({label}): repeat_window mode must be 'forward' or 'pingpong'")
                continue
            rep_frames = int(round(rep_dur * fps_float))
            if rep_mode == "pingpong" and rep_frames < 3:
                errors.append(
                    f"Cut #{idx} ({label}): repeat_window dur={rep_dur:.3f}s is too short for pingpong "
                    f"(need >= 3 frames = {3.0 / fps_float:.3f}s)"
                )
                continue
            rep_frames = max(1, rep_frames)
            if rep_mode == "forward":
                bounce_frames = rep_count * rep_frames
                n_fwd = rep_count
            else:
                n_fwd = max(2, rep_count)
                bounce_frames = n_fwd * rep_frames + (n_fwd - 1) * (rep_frames - 2)
            rel_frames = max(0, n_frames - bounce_frames)
            rw_params = {
                "dur": rep_dur,
                "count": rep_count,
                "mode": rep_mode,
                "rep_frames": rep_frames,
                "n_fwd": n_fwd,
                "bounce_frames": bounce_frames,
                "rel_frames": rel_frames,
            }
            c["_rw_params"] = rw_params

        # Compute source duration consumed by this cut
        if ramp_params is not None:
            src_consumed = ramp_params[2]  # X_src
        elif rw_params is not None:
            src_consumed = (rw_params["rep_frames"] + rw_params["rel_frames"]) / fps_float
        else:
            src_consumed = target_dur * c["speed"]
        c["src_consumed_sec"] = src_consumed

        has_align = (c.get("peak_moment_sec") is not None and c.get("align_peak_to") is not None)
        if c["choreo_sync"] and has_align:
            errors.append(
                f"Cut #{idx} ({label}): cannot combine 'choreo_sync': true with 'peak_moment_sec'+'align_peak_to'"
            )
            continue

        # 1. Choreo-Sync in_sec calculation
        if c["choreo_sync"]:
            if not sync_map:
                errors.append(
                    f"Cut #{idx} ({label}): 'choreo_sync': true requires --choreo-sync-map <sync_map.json>"
                )
                continue
            key_used, entry = lookup_sync_entry(sync_map, c)
            if entry is None:
                errors.append(
                    f"Cut #{idx} ({label}): choreo_sync entry not found in sync_map for "
                    f"cam_id='{c['cam_id']}' / clip='{os.path.basename(path)}'"
                )
                continue
            if not entry.get("matched", False):
                errors.append(
                    f"Cut #{idx} ({label}): choreo_sync entry '{key_used}' has matched=false"
                )
                continue
            offset_0 = entry.get("offset_0")
            if offset_0 is None:
                offset_0 = entry.get("offset_0_sec")
            if offset_0 is None:
                errors.append(
                    f"Cut #{idx} ({label}): choreo_sync entry '{key_used}' missing 'offset_0'"
                )
                continue
            drift_rate = float(entry.get("drift_rate", 0.0))
            lead_ms = (
                c["acoustic_lead_ms"]
                if c["acoustic_lead_ms"] is not None
                else float(entry.get("acoustic_lead_ms", 0.0))
            )
            studio_t = c.get("cut_start_sec", 0.0) + audio_offset
            c["in_sec"] = float(offset_0) + (1.0 + drift_rate) * studio_t + (lead_ms / 1000.0)
            c["_sync_key"] = key_used

        # 2. Internal Peak-to-Beat alignment in_sec calculation
        elif has_align:
            try:
                align_sec, is_center = resolve_align_peak_to(c["align_peak_to"], target_dur, meta)
            except ValueError as exc:
                errors.append(f"Cut #{idx} ({label}): {exc}")
                continue
            if align_sec < 0.0 or align_sec > target_dur + 1e-6:
                errors.append(
                    f"Cut #{idx} ({label}): align_peak_to resolved to {align_sec:.3f}s, "
                    f"outside cut duration [0, {target_dur:.3f}s]"
                )
                continue
            if ramp_params is not None:
                a, b, x_src, _ = ramp_params
                x_peak = (0.5 * x_src) if is_center else solve_cosine_ramp_x(align_sec, a, b, x_src)
            else:
                x_peak = align_sec * c["speed"]
            c["in_sec"] = c["peak_moment_sec"] - x_peak
            if c["in_sec"] < 0.0:
                missing_ms = (-c["in_sec"]) * 1000.0
                errors.append(
                    f"Cut #{idx} ({label}): peak_moment_sec={c['peak_moment_sec']:.3f}s aligned to "
                    f"{align_sec:.3f}s yields in_sec={c['in_sec']:.3f}s < 0 "
                    f"(missing {missing_ms:.1f}ms of source lead-in)"
                )
                continue
            if c["in_sec"] + src_consumed > clip_dur + 0.05:
                missing_ms = (c["in_sec"] + src_consumed - clip_dur) * 1000.0
                errors.append(
                    f"Cut #{idx} ({label}): peak-aligned in_sec ({c['in_sec']:.3f}s) + "
                    f"src_consumed ({src_consumed:.3f}s) = {c['in_sec'] + src_consumed:.3f}s exceeds "
                    f"clip duration {clip_dur:.3f}s (missing {missing_ms:.1f}ms of source tail; "
                    f"{os.path.basename(path)})"
                )
                continue

        # Standard bounds checks
        if c["in_sec"] < 0:
            missing_ms = (-c["in_sec"]) * 1000.0
            errors.append(
                f"Cut #{idx} ({label}): in_sec ({c['in_sec']:.3f}s) < 0 "
                f"(short by {missing_ms:.1f}ms)"
            )
        if c["in_sec"] + src_consumed > clip_dur + 0.05:
            missing_ms = (c["in_sec"] + src_consumed - clip_dur) * 1000.0
            errors.append(
                f"Cut #{idx} ({label}): in_sec + src_consumed = {c['in_sec'] + src_consumed:.3f}s "
                f"exceeds clip duration {clip_dur:.3f}s (short by {missing_ms:.1f}ms; "
                f"{os.path.basename(path)})"
            )

    # Check adjacent same-file / same-cam cuts (supporting <=3-cut outfit mini-clusters via cluster_continue)
    cluster_len = 1
    for i in range(1, len(cuts)):
        prev = cuts[i - 1]
        cur = cuts[i]
        if prev["type"] == "blackout" or cur["type"] == "blackout":
            cluster_len = 1
            continue

        same_file = (prev["clip"] is not None and prev["clip"] == cur["clip"])
        same_cam = (
            prev["cam_id"] is not None
            and cur["cam_id"] is not None
            and prev["cam_id"] == cur["cam_id"]
        )

        if same_file:
            cluster_len = (cluster_len + 1) if same_cam else 1
            msg = (
                f"Back-to-back exact same clip file at #{i - 1} ({prev['label']}) -> #{i} ({cur['label']}): "
                f"both use '{os.path.basename(cur['clip'])}'"
            )
            if allow_adjacent:
                warnings.append("WARNING: " + msg)
            else:
                errors.append(msg + " (even with cluster_continue; pass --allow-adjacent to override)")
        elif same_cam:
            cluster_len += 1
            cam_desc = cur["cam_id"]
            if allow_adjacent:
                warnings.append(
                    f"WARNING: Adjacent same-cam cut at #{i - 1} ({prev['label']}) -> #{i} ({cur['label']}): "
                    f"both use '{cam_desc}'"
                )
            elif cur["cluster_continue"]:
                if cluster_len > 3:
                    errors.append(
                        f"Outfit mini-cluster at #{i} ({cur['label']}) exceeds max 3 consecutive cuts "
                        f"for cam_id '{cam_desc}' (pass --allow-adjacent to override)"
                    )
                if (
                    prev["shot_scale"]
                    and cur["shot_scale"]
                    and prev["shot_scale"].upper() == cur["shot_scale"].upper()
                ):
                    warnings.append(
                        f"WARNING: Outfit mini-cluster cut #{i} ({cur['label']}) repeats identical "
                        f"shot_scale '{cur['shot_scale']}' from #{i - 1} ({prev['label']}); "
                        f"shift shot_scale or angle inside clusters."
                    )
            else:
                errors.append(
                    f"Adjacent same-cam cut at #{i - 1} ({prev['label']}) -> #{i} ({cur['label']}): "
                    f"both use '{cam_desc}' (set \"cluster_continue\": true for an intentional <=3-cut "
                    f"outfit mini-cluster, or pass --allow-adjacent to override)"
                )
        else:
            cluster_len = 1

    for w in warnings:
        sys.stderr.write(w + "\n")
    if errors:
        sys.stderr.write("Cut-list validation FAILED:\n")
        for e in errors:
            sys.stderr.write(f"  - {e}\n")
        sys.exit(2)


def _merge_intervals(intervals, gap_tol=0.06):
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda x: x[0])
    merged = [list(ordered[0])]
    for st, en in ordered[1:]:
        if st <= merged[-1][1] + gap_tol:
            merged[-1][1] = max(merged[-1][1], en)
        else:
            merged.append([st, en])
    return [(a, b) for a, b in merged]


def run_blackdetect(video_path, total_dur, fade_in, fade_out, whitelisted_black=None):
    """Run ffmpeg blackdetect (d=0.015 catches 1-frame 59.94fps gaps) and classify expected fades/blackouts vs unintended gaps."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "info",
        "-i", video_path,
        "-vf", "blackdetect=d=0.015:pix_th=0.10",
        "-an", "-f", "null", "-",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stderr)
        raise subprocess.CalledProcessError(res.returncode, cmd)

    # Combine expected fade intervals and intentional blackout intervals into unified whitelist
    expected_intervals = list(whitelisted_black or [])
    if fade_in > 0:
        expected_intervals.append((0.0, fade_in + 0.20))
    if fade_out > 0:
        expected_intervals.append((max(0.0, total_dur - fade_out - 0.20), total_dur + 0.20))
    merged_expected = _merge_intervals(expected_intervals, gap_tol=0.08)

    pattern = re.compile(
        r"black_start:(?P<start>[\d.]+)\s+black_end:(?P<end>[\d.]+)\s+black_duration:(?P<dur>[\d.]+)"
    )
    all_hits = []
    unintended = []
    tol = 0.08
    for m in pattern.finditer(res.stderr):
        st = float(m.group("start"))
        en = float(m.group("end"))
        du = float(m.group("dur"))
        hit = {"start": st, "end": en, "duration": du}
        all_hits.append(hit)
        covered = any((st >= b_st - tol and en <= b_en + tol) for b_st, b_en in merged_expected)
        if not covered:
            unintended.append(hit)
    return all_hits, unintended


def inspect_frame0_luma(video_path):
    """Compute Frame-0 (t=0.00s) mean and p95 luma via zero-dep 1-frame gray ffmpeg pipe."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-i", video_path,
        "-frames:v", "1",
        "-vf", "scale='min(640,iw)':-2:flags=bilinear",
        "-f", "rawvideo", "-pix_fmt", "gray", "-",
    ]
    raw = subprocess.check_output(cmd)
    n = len(raw)
    if n == 0:
        return 0.0, 0.0
    counts = [raw.count(v) for v in range(256)]
    mean_luma = sum(v * c for v, c in enumerate(counts)) / float(n)
    p95_target = int(math.ceil(0.95 * n))
    acc = 0
    p95_luma = 0.0
    for v, c in enumerate(counts):
        acc += c
        if acc >= p95_target:
            p95_luma = float(v)
            break
    return mean_luma, p95_luma


def extract_frame0_poster(video_path, poster_path):
    """Extract exact Frame 0 (t=0.00s) as a high-quality JPEG poster for Visual QA."""
    out_dir = os.path.dirname(os.path.abspath(poster_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", video_path,
        "-frames:v", "1",
        "-q:v", "2",
        poster_path,
    ]
    subprocess.run(cmd, check=True)


def _load_pil_font(size):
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


def _cut_kind(c):
    if c.get("type") == "blackout":
        return "BLACKOUT"
    if c.get("type") == "still":
        return "STILL"
    blob = " ".join(
        str(c.get(k) or "") for k in ("clip_display", "cam_id", "shot_scale", "label")
    ).lower()
    if any(tok in blob for tok in ("split", "stack2", "twin_zoom", "twin-zoom", "triptych", "side2")):
        return "SPLIT"
    if "focal" in str(c.get("shot_scale") or "").lower() or "focal-push" in blob:
        return "FOCAL"
    return "STD"


def render_cut_qa_sheets(video_path, cuts, fps_float, total_dur, cut_qa_out):
    """
    Render paginated Cut-Boundary & Split QA contact sheets (<=12 cut-pairs/page).
    Shows first frame (+0.05s) + mid frame (50%) of every key/sampled cut directly
    from the rendered master compilation MP4.
    """
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        sys.stderr.write("Warning: Pillow not installed; skipping --cut-qa-out contact sheet.\n")
        return []

    n_cuts = len(cuts)
    if n_cuts == 0:
        return []

    if n_cuts <= 36:
        selected = list(cuts)
    else:
        mandatory_idx = {0, n_cuts - 1}
        for c in cuts:
            if _cut_kind(c) in ("SPLIT", "FOCAL", "STILL", "BLACKOUT"):
                mandatory_idx.add(c["index"])
        target_n = max(len(mandatory_idx), 36)
        step = (n_cuts - 1) / float(max(1, target_n - 1))
        for k in range(target_n):
            mandatory_idx.add(int(round(k * step)))
        selected = [cuts[i] for i in sorted(mandatory_idx)]

    tmp = tempfile.mkdtemp(prefix="cut_qa_")
    try:
        extracted = []
        for c in selected:
            t_start = c["start_frame"] / fps_float
            dur = max(0.02, c["actual_dur_sec"])
            t_first = min(max(0.0, total_dur - 0.03), t_start + min(0.05, dur * 0.25))
            t_mid = min(max(0.0, total_dur - 0.03), t_start + dur * 0.50)

            p_first = os.path.join(tmp, f"c{c['index']:04d}_in.jpg")
            p_mid = os.path.join(tmp, f"c{c['index']:04d}_mid.jpg")
            for ts, out_p in ((t_first, p_first), (t_mid, p_mid)):
                cmd = [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-ss", f"{ts:.4f}", "-i", video_path,
                    "-frames:v", "1", "-q:v", "2", out_p,
                ]
                subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            if os.path.exists(p_first) and os.path.exists(p_mid):
                extracted.append((c, t_start, p_first, p_mid))

        if not extracted:
            sys.stderr.write("Warning: --cut-qa-out extracted 0 cut frames.\n")
            return []

        with Image.open(extracted[0][2]) as sample:
            sw, sh = sample.size
        tile_w = 290 if sh >= sw else 360
        tile_h = max(140, int(round(sh * (tile_w / float(sw)))))

        pairs_per_row = 2
        per_page = 12
        pages = math.ceil(len(extracted) / per_page)
        pad = 12
        inner_gap = 6
        pair_gap = 14
        hdr_h = 30
        banner_h = 46
        pair_w = 2 * tile_w + inner_gap
        pair_h = hdr_h + tile_h

        font_banner = _load_pil_font(14)
        font_hdr = _load_pil_font(13)
        font_tag = _load_pil_font(12)

        base, ext = os.path.splitext(cut_qa_out)
        ext = ext or ".jpg"
        out_dir = os.path.dirname(os.path.abspath(cut_qa_out))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)

        written = []
        for p in range(pages):
            chunk = extracted[p * per_page : (p + 1) * per_page]
            n_rows = math.ceil(len(chunk) / pairs_per_row)
            sheet_w = pad * 2 + pairs_per_row * pair_w + (pairs_per_row - 1) * pair_gap
            sheet_h = banner_h + pad * 2 + n_rows * pair_h + max(0, n_rows - 1) * pad
            sheet = Image.new("RGB", (sheet_w, sheet_h), (14, 16, 20))
            draw = ImageDraw.Draw(sheet)

            draw.rectangle([0, 0, sheet_w, banner_h], fill=(24, 28, 36))
            draw.line([(0, banner_h - 1), (sheet_w, banner_h - 1)], fill=(60, 68, 84), width=1)
            pg_note = f" [Page {p + 1}/{pages}]" if pages > 1 else ""
            banner_txt = (
                f"CUT-BOUNDARY & SPLIT QA{pg_note}  |  {os.path.basename(video_path)}  |  "
                f"Showing {len(extracted)}/{n_cuts} cuts (IN +0.05s | MID 50%)  |  Dashed line = y=10% head-slice zone"
            )
            draw.text((pad, 14), banner_txt, fill=(238, 242, 248), font=font_banner)

            for idx, (c, t_start, p_first, p_mid) in enumerate(chunk):
                col = idx % pairs_per_row
                row = idx // pairs_per_row
                px = pad + col * (pair_w + pair_gap)
                py = banner_h + pad + row * (pair_h + pad)

                kind = _cut_kind(c)
                if c["index"] == 0:
                    h_bg, h_fg = (26, 118, 64), (255, 255, 255)
                elif kind == "SPLIT":
                    h_bg, h_fg = (196, 128, 18), (16, 16, 16)
                elif kind == "FOCAL":
                    h_bg, h_fg = (24, 124, 158), (255, 255, 255)
                elif kind == "STILL":
                    h_bg, h_fg = (118, 54, 156), (255, 255, 255)
                elif kind == "BLACKOUT":
                    h_bg, h_fg = (18, 20, 26), (210, 215, 224)
                else:
                    h_bg, h_fg = (36, 42, 54), (232, 236, 244)

                draw.rectangle([px, py, px + pair_w - 1, py + hdr_h - 1], fill=h_bg)
                if c["type"] == "blackout":
                    hdr_txt = (
                        f"#{c['index']:02d} | t={t_start:.2f}s | BLACKOUT | "
                        f"dur={c['actual_dur_sec']:.2f}s | {c['label'][:20]}"
                    )
                elif c["type"] == "still":
                    cam_s = c["cam_id"] or os.path.splitext(os.path.basename(c["clip"]))[0][:14]
                    z = c.get("zoom") or [1.0, 1.0]
                    tr = c.get("transition")
                    tr_s = f"[{tr.upper().replace('_', '-')}] " if tr in ("flash", "whip_v", "whip_h") else ""
                    hdr_txt = (
                        f"#{c['index']:02d} | t={t_start:.2f}s | {cam_s} | {tr_s}STILL | "
                        f"dur={c['actual_dur_sec']:.2f}s z={z[0]:.2f}->{z[1]:.2f}"
                    )
                else:
                    cam_s = c["cam_id"] or os.path.splitext(os.path.basename(c["clip"]))[0][:14]
                    scale_s = c["shot_scale"] or kind
                    tags = []
                    tr = c.get("transition")
                    if tr in ("flash", "whip_v", "whip_h"):
                        tags.append(tr.upper().replace("_", "-"))
                    if c.get("pulse") == "drop_kick":
                        tags.append("KICK")
                    if c.get("velocity_ramp"):
                        tags.append("RAMP")
                    if c.get("repeat_window"):
                        tags.append("REP")
                    if c.get("choreo_sync"):
                        tags.append("SYNC")
                    tag_s = ("[" + "+".join(tags) + "] ") if tags else ""
                    out_sec = c["in_sec"] + c.get("src_consumed_sec", c["actual_dur_sec"])
                    hdr_txt = (
                        f"#{c['index']:02d} | t={t_start:.2f}s | {cam_s} | {tag_s}{scale_s} | "
                        f"in={c['in_sec']:.2f}..{out_sec:.2f}s"
                    )
                draw.text((px + 6, py + 7), hdr_txt, fill=h_fg, font=font_hdr)

                for sub_i, (fp, tag) in enumerate(((p_first, "IN +0.05s"), (p_mid, "MID 50%"))):
                    fx = px + sub_i * (tile_w + inner_gap)
                    fy = py + hdr_h
                    with Image.open(fp) as im:
                        resized = im.convert("RGB").resize((tile_w, tile_h), Image.Resampling.LANCZOS)
                        sheet.paste(resized, (fx, fy))
                    hy = fy + int(round(tile_h * 0.10))
                    cur = fx
                    while cur < fx + tile_w:
                        draw.line([(cur, hy), (min(fx + tile_w, cur + 6), hy)], fill=(255, 115, 95), width=1)
                        cur += 12
                    tb = draw.textbbox((0, 0), tag, font=font_tag)
                    tw_t, th_t = tb[2] - tb[0], tb[3] - tb[1]
                    draw.rectangle([fx + 3, fy + tile_h - th_t - 9, fx + tw_t + 11, fy + tile_h - 3], fill=(0, 0, 0))
                    draw.text((fx + 7, fy + tile_h - th_t - 7), tag, fill=(255, 235, 65), font=font_tag)

            out_path = f"{base}_p{p + 1}{ext}" if pages > 1 else cut_qa_out
            sheet.save(out_path, quality=90)
            written.append(out_path)
            print(f"Wrote Cut-QA sheet: {out_path} ({sheet.size[0]}x{sheet.size[1]}, {len(chunk)} cut-pair(s))")
        return written
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _fx_filters_for_cut(c, width, height):
    """Build opt-in kinetic punctuation filters (flash bloom, 1D whip blurs, bass zoom-pump) starting at segment t=0."""
    filters = []
    tr = c.get("transition")
    if tr == "flash":
        filters.append(FLASH_VF)
    elif tr == "whip_v":
        filters.append(WHIP_V_VF)
    elif tr == "whip_h":
        filters.append(WHIP_H_VF)
    if c.get("pulse") == "drop_kick":
        filters.append(
            f"scale=w='max({width},trunc(iw*(1+0.045*pow(max(0,1-t/0.18),2))/4)*4)':"
            f"h='max({height},trunc(ih*(1+0.045*pow(max(0,1-t/0.18),2))/4)*4)':"
            f"eval=frame:flags=bicubic,"
            f"crop={width}:{height}:'(iw-{width})/2':'(ih-{height})/2'"
        )
    return filters


def render_blackout_segment(c, seg_path, width, height, fps_str):
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps_str}",
        "-vf", "setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709",
        "-frames:v", str(c["n_frames"]),
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        "-r", fps_str,
        "-video_track_timescale", "60000",
        seg_path,
    ]
    subprocess.run(cmd, check=True)


def render_still_segment(c, seg_path, width, height, fps_str):
    """Sub-pixel Pillow float-box cubic ease-out zoom piped rawvideo to ffmpeg (zero zoompan jitter)."""
    from PIL import Image

    n_frames = c["n_frames"]
    z0, z1 = c.get("zoom") or [1.0, 1.0]
    cx_norm = min(1.0, max(0.0, c.get("cx", 0.5)))
    cy_norm = min(1.0, max(0.0, c.get("cy", 0.5)))

    im = Image.open(c["clip"]).convert("RGB")
    iw, ih = im.size
    target_ar = width / float(height)
    src_ar = iw / float(ih)
    if src_ar > target_ar:
        base_h = float(ih)
        base_w = base_h * target_ar
    else:
        base_w = float(iw)
        base_h = base_w / target_ar
    cx_px = iw * cx_norm
    cy_px = ih * cy_norm

    vfilters = _fx_filters_for_cut(c, width, height)
    vfilters.append("setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{height}", "-r", fps_str, "-i", "-",
        "-vf", ",".join(vfilters),
        "-frames:v", str(n_frames),
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        "-r", fps_str,
        "-video_track_timescale", "60000",
        seg_path,
    ]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        static_bytes = None
        is_static = abs(z1 - z0) < 1e-6
        for fi in range(n_frames):
            if is_static and static_bytes is not None:
                proc.stdin.write(static_bytes)
                continue
            p = (fi / float(max(1, n_frames - 1))) if n_frames > 1 else 0.0
            ease = 1.0 - (1.0 - p) ** 3  # cubic ease-out
            z = z0 + (z1 - z0) * ease
            bw = base_w / z
            bh = base_h / z
            x0 = max(0.0, min(iw - bw, cx_px - bw * 0.5))
            y0 = max(0.0, min(ih - bh, cy_px - bh * 0.5))
            box = (x0, y0, x0 + bw, y0 + bh)
            frame = im.resize((width, height), Image.Resampling.BICUBIC, box=box)
            raw_bytes = frame.tobytes()
            if is_static:
                static_bytes = raw_bytes
            proc.stdin.write(raw_bytes)
        proc.stdin.close()
        ret = proc.wait()
        if ret != 0:
            raise subprocess.CalledProcessError(ret, cmd)
    except Exception:
        if proc.stdin and not proc.stdin.closed:
            proc.stdin.close()
        proc.kill()
        proc.wait()
        raise


def render_repeat_segment(c, seg_path, width, height, fps_str):
    """Micro-bounce beat-repeat echo (forward loop or zero-freeze pingpong boomerang + release)."""
    rw = c["_rw_params"]
    rep_frames = rw["rep_frames"]
    rel_frames = rw["rel_frames"]
    mode = rw["mode"]
    n_fwd = rw["n_fwd"]

    pre_norm = (
        f"[0:v]setpts=PTS-STARTPTS,"
        f"tpad=stop_mode=clone:stop_duration=0.25,"
        f"fps={fps_str}:round=near,"
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos,"
        f"crop={width}:{height}"
    )

    post_filters = ["setpts=PTS-STARTPTS"] + _fx_filters_for_cut(c, width, height) + [
        "setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709"
    ]
    post_chain = ",".join(post_filters)

    if mode == "forward":
        loop_cnt = max(0, rw["count"] - 1)
        if rel_frames > 0:
            fg = (
                f"{pre_norm},split=2[sr][sl];"
                f"[sr]trim=start_frame=0:end_frame={rep_frames},setpts=PTS-STARTPTS,"
                f"loop=loop={loop_cnt}:size={rep_frames}:start=0,setpts=PTS-STARTPTS[rep];"
                f"[sl]trim=start_frame={rep_frames}:end_frame={rep_frames + rel_frames},setpts=PTS-STARTPTS[rel];"
                f"[rep][rel]concat=n=2:v=1:a=0,{post_chain}[outv]"
            )
        else:
            fg = (
                f"{pre_norm},"
                f"trim=start_frame=0:end_frame={rep_frames},setpts=PTS-STARTPTS,"
                f"loop=loop={loop_cnt}:size={rep_frames}:start=0,{post_chain}[outv]"
            )
    else:
        # Ping-pong: fwd(0..F-1) -> rev(F-2..1) -> fwd(0..F-1) ... -> release(F..F+R)
        # Zero turnaround freeze because reverse uses trim=start_frame=1:end_frame=F-1!
        legs = []
        for k in range(n_fwd):
            legs.append(("fwd", 0, rep_frames))
            if k < n_fwd - 1:
                legs.append(("rev", 1, rep_frames - 1))
        if rel_frames > 0:
            legs.append(("rel", rep_frames, rep_frames + rel_frames))

        n_legs = len(legs)
        split_labels = "".join(f"[s{i}]" for i in range(n_legs))
        parts = [f"{pre_norm},split={n_legs}{split_labels}"]
        cat_labels = []
        for i, (kind, sf, ef) in enumerate(legs):
            if kind == "rev":
                parts.append(f"[s{i}]trim=start_frame={sf}:end_frame={ef},reverse,setpts=PTS-STARTPTS[p{i}]")
            else:
                parts.append(f"[s{i}]trim=start_frame={sf}:end_frame={ef},setpts=PTS-STARTPTS[p{i}]")
            cat_labels.append(f"[p{i}]")
        parts.append(f"{''.join(cat_labels)}concat=n={n_legs}:v=1:a=0,{post_chain}[outv]")
        fg = ";".join(parts)

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{c['in_sec']:.4f}",
        "-i", c["clip"],
        "-filter_complex", fg,
        "-map", "[outv]",
        "-frames:v", str(c["n_frames"]),
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        "-r", fps_str,
        "-video_track_timescale", "60000",
        seg_path,
    ]
    subprocess.run(cmd, check=True)


def render_video_segment(c, seg_path, width, height, fps_str):
    """Render standard video cut or single-pass analytical cosine velocity ramp with optional FX."""
    vfilters = ["setpts=PTS-STARTPTS"]

    ramp_params = c.get("_ramp_params")
    if ramp_params is not None:
        a, _, x_src, coeff_sin = ramp_params
        sign = "-" if coeff_sin >= 0 else "+"
        setpts_expr = f"({a:.6f}*T{sign}{abs(coeff_sin):.6f}*sin(2*PI*T/{x_src:.6f}))/TB"
        vfilters.append(f"setpts='{setpts_expr}'")
    elif abs(c.get("speed", 1.0) - 1.0) > 1e-6:
        vfilters.append(f"setpts=(PTS-STARTPTS)/{c['speed']:.6f}")

    vfilters.extend([
        "tpad=stop_mode=clone:stop_duration=0.25",
        f"fps={fps_str}:round=near",
        f"scale={width}:{height}:force_original_aspect_ratio=increase:flags=lanczos",
        f"crop={width}:{height}",
    ])
    vfilters.extend(_fx_filters_for_cut(c, width, height))
    vfilters.append("setsar=1,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709")

    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-ss", f"{c['in_sec']:.4f}",
        "-i", c["clip"],
        "-vf", ",".join(vfilters),
        "-frames:v", str(c["n_frames"]),
        "-an",
        "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
        "-pix_fmt", "yuv420p",
        "-r", fps_str,
        "-video_track_timescale", "60000",
        seg_path,
    ]
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser(
        description="Assemble a zero-drift beat-synced multi-fancam compilation MP4 with audio & QA."
    )
    ap.add_argument("cut_list", help="Path to cut_list.json")
    ap.add_argument("audio_file", help="Path to studio master audio file")
    ap.add_argument("output", help="Path to output compilation .mp4")
    ap.add_argument("--width", type=int, default=1080, help="Uniform output width in px (default: 1080)")
    ap.add_argument("--height", type=int, default=1440, help="Uniform output height in px (default: 1440)")
    ap.add_argument("--fps", default="60000/1001", help="Exact target CFR frame rate (default: 60000/1001)")
    ap.add_argument("--crf", type=int, default=18, help="Master x264 CRF (default: 18)")
    ap.add_argument("--maxrate", default="14M", help="Master x264 -maxrate (default: 14M)")
    ap.add_argument("--bufsize", default="28M", help="Master x264 -bufsize (default: 28M)")
    ap.add_argument("--audio-bitrate", default="256k", help="AAC stereo bitrate (default: 256k)")
    ap.add_argument("--audio-offset", type=float, default=None, help="Audio start offset in seconds (default: 0.0 or JSON)")
    ap.add_argument("--choreo-sync-map", default=None, help="Optional sync_map.json from sync_choreo.py for per-cut choreo_sync: true")
    ap.add_argument("--grade", choices=VALID_GRADES, default=None, help="Optional YUV-native cohesive filmic gloss (default: none)")
    ap.add_argument("--fade-in", type=float, default=None, help="Intro video fade-in seconds (default: 0.0 or JSON; keep 0.0 for Discord/HTML5 Frame-0 poster lock)")
    ap.add_argument("--fade-out", type=float, default=None, help="Outro video+audio fade-out seconds (default: 1.20 or JSON)")
    ap.add_argument("--poster-out", default=None, help="Optional path (.jpg) to export exact Frame 0 (t=0.00s) poster thumbnail for Visual QA")
    ap.add_argument("--cut-qa-out", default=None, help="Optional path (.jpg) to render paginated Cut-Boundary & Split QA contact sheet(s) (IN +0.05s & MID 50%% frames)")
    ap.add_argument("--allow-adjacent", action="store_true", help="Allow consecutive cuts from the same cam_id or same file")
    ap.add_argument("--strict-qa", action="store_true", help="Exit non-zero if blackdetect finds unintended black frames or Frame-0 luma guard fails")
    ap.add_argument("--keep-temp", action="store_true", help="Keep normalized temporary segment files for debugging")
    args = ap.parse_args()

    require_bin("ffmpeg")
    require_bin("ffprobe")

    if not os.path.exists(args.cut_list):
        sys.exit(f"Error: cut list not found: {args.cut_list}")
    if not os.path.exists(args.audio_file):
        sys.exit(f"Error: audio file not found: {args.audio_file}")
    if args.width <= 0 or args.height <= 0 or (args.width % 2 != 0) or (args.height % 2 != 0):
        sys.exit("Error: --width and --height must be positive even integers.")

    fps_frac = parse_fps(args.fps)
    fps_str = f"{fps_frac.numerator}/{fps_frac.denominator}"
    fps_float = float(fps_frac)

    cuts, meta = load_cut_list(args.cut_list)

    audio_offset = float(
        args.audio_offset if args.audio_offset is not None else meta.get("audio_offset", 0.0)
    )
    fade_in = float(
        args.fade_in if args.fade_in is not None else meta.get("fade_in", 0.0)
    )
    fade_out = float(
        args.fade_out if args.fade_out is not None else meta.get("fade_out", 1.20)
    )
    grade = args.grade if args.grade is not None else str(meta.get("grade", "none")).strip().lower()
    if grade not in GRADE_FILTERS:
        sys.exit(f"Error: invalid grade '{grade}' (expected one of {', '.join(VALID_GRADES)}).")

    sync_map = None
    sync_map_path = args.choreo_sync_map or meta.get("choreo_sync_map")
    if sync_map_path:
        if not os.path.isabs(sync_map_path) and not os.path.exists(sync_map_path):
            sync_map_path = os.path.join(os.path.dirname(os.path.abspath(args.cut_list)), sync_map_path)
        if not os.path.exists(sync_map_path):
            sys.exit(f"Error: choreo sync map not found: {sync_map_path}")
        sync_map = load_sync_map(sync_map_path)

    # Compute exact cumulative integer frame schedule first so choreo_sync & align_peak_to have exact timestamps
    total_frames, total_dur = compute_frame_schedule(cuts, fps_float)

    validate_cuts(
        cuts,
        allow_adjacent=args.allow_adjacent,
        meta=meta,
        fps_float=fps_float,
        audio_offset=audio_offset,
        sync_map=sync_map,
    )

    whitelisted_black = [
        (c["start_frame"] / fps_float, (c["start_frame"] + c["n_frames"]) / fps_float)
        for c in cuts
        if c["type"] == "blackout"
    ]

    audio_info = probe_media(args.audio_file)
    if audio_info["duration"] > 0 and (audio_info["duration"] - audio_offset) < (total_dur - 0.10):
        sys.stderr.write(
            f"WARNING: Available audio ({audio_info['duration'] - audio_offset:.2f}s) is shorter "
            f"than compiled video timeline ({total_dur:.2f}s).\n"
        )

    out_dir = os.path.dirname(os.path.abspath(args.output))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    tmp_dir = tempfile.mkdtemp(prefix="comp_asm_")
    try:
        grade_note = f", grade={grade}" if grade != "none" else ""
        print(
            f"Assembling {len(cuts)} cuts -> {args.width}x{args.height} @ {fps_float:.3f}fps "
            f"({total_frames} frames, {total_dur:.3f}s, fade_in={fade_in:.2f}s, fade_out={fade_out:.2f}s{grade_note})"
        )

        concat_lines = []
        for c in cuts:
            seg_path = os.path.join(tmp_dir, f"seg_{c['index']:04d}.mp4")
            if c["type"] == "blackout":
                render_blackout_segment(c, seg_path, args.width, args.height, fps_str)
            elif c["type"] == "still":
                render_still_segment(c, seg_path, args.width, args.height, fps_str)
            elif c.get("_rw_params") is not None:
                render_repeat_segment(c, seg_path, args.width, args.height, fps_str)
            else:
                render_video_segment(c, seg_path, args.width, args.height, fps_str)
            escaped = seg_path.replace("'", "'\\''")
            concat_lines.append(f"file '{escaped}'")

        concat_list_path = os.path.join(tmp_dir, "concat.txt")
        with open(concat_list_path, "w", encoding="utf-8") as f:
            f.write("\n".join(concat_lines) + "\n")

        # Master video filters (opt-in cohesive YUV-native gloss + intro fade-in & outro fade-out)
        master_vfilters = ["setpts=PTS-STARTPTS"]
        if GRADE_FILTERS[grade]:
            master_vfilters.append(GRADE_FILTERS[grade])
        if fade_in > 0:
            master_vfilters.append(f"fade=t=in:st=0:d={min(fade_in, total_dur):.3f}")
        if fade_out > 0:
            fo_d = min(fade_out, total_dur)
            fo_st = max(0.0, total_dur - fo_d)
            master_vfilters.append(f"fade=t=out:st={fo_st:.3f}:d={fo_d:.3f}")
        master_vfilters.append("setsar=1,format=yuv420p")

        # Master audio filters
        master_afilters = [f"asetpts=PTS-STARTPTS,atrim=0:{total_dur:.4f}"]
        if fade_out > 0:
            fo_d = min(fade_out, total_dur)
            fo_st = max(0.0, total_dur - fo_d)
            master_afilters.append(f"afade=t=out:st={fo_st:.3f}:d={fo_d:.3f}")

        master_cmd = [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
            "-f", "concat", "-safe", "0", "-i", concat_list_path,
            "-ss", f"{audio_offset:.4f}", "-t", f"{total_dur + 0.50:.4f}", "-i", args.audio_file,
            "-map", "0:v:0", "-map", "1:a:0",
            "-vf", ",".join(master_vfilters),
            "-af", ",".join(master_afilters),
            "-frames:v", str(total_frames),
            "-c:v", "libx264", "-preset", "slow", "-crf", str(args.crf),
            "-maxrate", args.maxrate, "-bufsize", args.bufsize,
            "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-r", fps_str,
            "-c:a", "aac", "-b:a", args.audio_bitrate, "-ac", "2", "-ar", "48000",
            "-movflags", "+faststart",
            args.output,
        ]
        subprocess.run(master_cmd, check=True)

        # Post-render ffprobe verification
        out_info = probe_media(args.output)
        v = out_info["video"]
        a = out_info["audio"]
        mb = out_info["size_bytes"] / (1024 * 1024)
        mbps = (out_info["bit_rate"] / 1e6) if out_info["bit_rate"] else (
            out_info["size_bytes"] * 8 / max(out_info["duration"], 0.01) / 1e6
        )
        drift_ms = (out_info["duration"] - total_dur) * 1000.0
        print(
            f"Wrote Master MP4: {args.output}\n"
            f"  Video: {v['width']}x{v['height']} @ {v['fps']:.3f}fps ({v['nb_frames']} frames) | "
            f"dur={out_info['duration']:.3f}s (target={total_dur:.3f}s, drift={drift_ms:+.1f}ms)\n"
            f"  Audio: {a['codec'] if a else 'none'} {a['sample_rate'] if a else 0}Hz "
            f"{a['channels'] if a else 0}ch | Size: {mb:.2f} MB ({mbps:.2f} Mbps)"
        )

        # Automatic in-memory Frame-0 (t=0.00s) luma guard + opt-in --poster-out
        qa_failed = False
        mean_luma, p95_luma = inspect_frame0_luma(args.output)
        if mean_luma < 18.0 and p95_luma < 50.0:
            if fade_in > 0:
                print(
                    f"Frame-0 Luma QA: mean={mean_luma:.1f}, p95={p95_luma:.1f} "
                    f"(dark Frame 0 expected due to explicit fade_in={fade_in:.2f}s)"
                )
            else:
                sys.stderr.write(
                    f"Frame-0 Luma QA: WARNING — Frame 0 (t=0.00s) is dark/black "
                    f"(mean_luma={mean_luma:.1f} < 18, p95_luma={p95_luma:.1f} < 50). "
                    f"Discord/HTML5 embeds freeze on Frame 0; set Cut #0 in_sec to a bright poster frame!\n"
                )
                qa_failed = True
        else:
            print(f"Frame-0 Luma QA: PASS (mean={mean_luma:.1f}, p95={p95_luma:.1f})")

        if args.poster_out:
            extract_frame0_poster(args.output, args.poster_out)
            print(f"Wrote Frame-0 poster: {args.poster_out}")

        if args.cut_qa_out:
            render_cut_qa_sheets(args.output, cuts, fps_float, out_info["duration"], args.cut_qa_out)

        # Automatic blackdetect QA check (d=0.015 catches 1-frame 59.94fps gaps)
        all_black, unintended = run_blackdetect(
            args.output, out_info["duration"], fade_in, fade_out, whitelisted_black=whitelisted_black
        )
        if not unintended:
            print(
                f"Blackdetect QA: PASS (0 unintended black intervals; "
                f"{len(whitelisted_black)} intentional blackout(s), {len(all_black)} total expected interval(s))"
            )
        else:
            sys.stderr.write(
                f"Blackdetect QA: WARNING — {len(unintended)} unintended black interval(s) detected:\n"
            )
            for h in unintended:
                sys.stderr.write(
                    f"  - black_start={h['start']:.3f}s black_end={h['end']:.3f}s "
                    f"black_duration={h['duration']:.3f}s\n"
                )
            qa_failed = True

        if qa_failed and args.strict_qa:
            sys.exit(3)
    finally:
        if args.keep_temp:
            print(f"Kept temporary directory: {tmp_dir}")
        else:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
