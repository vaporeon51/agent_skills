#!/usr/bin/env python3
"""
Zero-Drift Multi-Fancam Beat-Synced Compilation Assembler.

Features:
- Validates cut list upfront: clip existence, in_sec + dur_sec <= clip duration,
  and adjacent same-cam rejection (unless --allow-adjacent)
- Normalizes every segment to exact uniform WxH, CFR 59.94fps (60000/1001 default),
  yuv420p, setsar=1, bt709 with cumulative exact integer frame counts (zero beat drift!)
- Applies optional intro fade-in and outro video + audio fade-out
- Muxes 256k AAC stereo studio audio and encodes H.264 High +faststart master MP4
- Automatically runs ffprobe stats + ffmpeg blackdetect QA verification

Usage:
  assemble_compilation.py <cut_list.json> <audio_file> <output.mp4> \
    [--width 1080 --height 1440 --fps 60000/1001 --crf 18 --maxrate 14M]
"""
import argparse
from fractions import Fraction
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile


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
        clip_raw = item.get("clip") or item.get("path")
        if not clip_raw:
            raise ValueError(f"Cut #{i}: missing 'clip' (or 'path') field.")
        if os.path.isabs(clip_raw) or os.path.exists(clip_raw):
            clip_path = os.path.abspath(clip_raw)
        else:
            clip_path = os.path.abspath(os.path.join(base_dir, clip_raw))

        in_sec = float(item.get("in_sec", 0.0))
        if "dur_sec" in item and item["dur_sec"] is not None:
            dur_sec = float(item["dur_sec"])
        elif "out_sec" in item and item["out_sec"] is not None:
            dur_sec = float(item["out_sec"]) - in_sec
        else:
            raise ValueError(f"Cut #{i}: missing 'dur_sec' (or 'out_sec') field.")

        cam_id = item.get("cam_id")
        if cam_id is not None:
            cam_id = str(cam_id).strip() or None

        cuts.append({
            "index": i,
            "clip": clip_path,
            "clip_display": clip_raw,
            "cam_id": cam_id,
            "in_sec": in_sec,
            "dur_sec": dur_sec,
            "label": str(item.get("label") or f"cut_{i:02d}"),
        })
    return cuts, meta


def validate_cuts(cuts, allow_adjacent=False):
    errors = []
    warnings = []
    probe_cache = {}

    for c in cuts:
        idx = c["index"]
        path = c["clip"]
        if not os.path.exists(path):
            errors.append(f"Cut #{idx} ({c['label']}): clip not found: {path}")
            continue
        if path not in probe_cache:
            probe_cache[path] = probe_media(path)
        info = probe_cache[path]
        if info["video"] is None:
            errors.append(f"Cut #{idx} ({c['label']}): no video stream in {path}")
            continue
        clip_dur = info["duration"]
        c["clip_duration"] = clip_dur
        if c["in_sec"] < 0:
            errors.append(f"Cut #{idx} ({c['label']}): in_sec ({c['in_sec']:.3f}) < 0")
        if c["dur_sec"] <= 0:
            errors.append(f"Cut #{idx} ({c['label']}): dur_sec ({c['dur_sec']:.3f}) <= 0")
        if c["in_sec"] + c["dur_sec"] > clip_dur + 0.05:
            errors.append(
                f"Cut #{idx} ({c['label']}): in_sec + dur_sec = {c['in_sec'] + c['dur_sec']:.3f}s "
                f"exceeds clip duration {clip_dur:.3f}s ({os.path.basename(path)})"
            )

    # Check adjacent same-cam cuts
    for i in range(1, len(cuts)):
        prev = cuts[i - 1]
        cur = cuts[i]
        same_cam = (prev["cam_id"] is not None and cur["cam_id"] is not None and prev["cam_id"] == cur["cam_id"])
        same_file = (prev["clip"] == cur["clip"])
        if same_cam or same_file:
            cam_desc = cur["cam_id"] or os.path.basename(cur["clip"])
            msg = (
                f"Adjacent same-cam cut at #{i - 1} ({prev['label']}) -> #{i} ({cur['label']}): "
                f"both use '{cam_desc}'"
            )
            if allow_adjacent:
                warnings.append("WARNING: " + msg)
            else:
                errors.append(msg + " (pass --allow-adjacent to override)")

    for w in warnings:
        sys.stderr.write(w + "\n")
    if errors:
        sys.stderr.write("Cut-list validation FAILED:\n")
        for e in errors:
            sys.stderr.write(f"  - {e}\n")
        sys.exit(2)


def run_blackdetect(video_path, total_dur, fade_in, fade_out):
    """Run ffmpeg blackdetect and classify intervals as expected fades vs unintended gaps."""
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "info",
        "-i", video_path,
        "-vf", "blackdetect=d=0.05:pix_th=0.10",
        "-an", "-f", "null", "-",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if res.returncode != 0:
        sys.stderr.write(res.stderr)
        raise subprocess.CalledProcessError(res.returncode, cmd)

    pattern = re.compile(
        r"black_start:(?P<start>[\d.]+)\s+black_end:(?P<end>[\d.]+)\s+black_duration:(?P<dur>[\d.]+)"
    )
    all_hits = []
    unintended = []
    for m in pattern.finditer(res.stderr):
        st = float(m.group("start"))
        en = float(m.group("end"))
        du = float(m.group("dur"))
        hit = {"start": st, "end": en, "duration": du}
        all_hits.append(hit)
        is_intro = (fade_in > 0) and (st <= 0.08) and (en <= fade_in + 0.20)
        is_outro = (fade_out > 0) and (st >= max(0.0, total_dur - fade_out - 0.20))
        if not (is_intro or is_outro):
            unintended.append(hit)
    return all_hits, unintended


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
    ap.add_argument("--fade-in", type=float, default=None, help="Intro video fade-in seconds (default: 0.35 or JSON)")
    ap.add_argument("--fade-out", type=float, default=None, help="Outro video+audio fade-out seconds (default: 1.20 or JSON)")
    ap.add_argument("--allow-adjacent", action="store_true", help="Allow consecutive cuts from the same cam_id")
    ap.add_argument("--strict-qa", action="store_true", help="Exit non-zero if blackdetect finds unintended black frames")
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
    validate_cuts(cuts, allow_adjacent=args.allow_adjacent)

    audio_offset = float(
        args.audio_offset if args.audio_offset is not None else meta.get("audio_offset", 0.0)
    )
    fade_in = float(
        args.fade_in if args.fade_in is not None else meta.get("fade_in", 0.35)
    )
    fade_out = float(
        args.fade_out if args.fade_out is not None else meta.get("fade_out", 1.20)
    )

    # Compute exact cumulative integer frame schedule (eliminates beat drift across 40-80+ cuts)
    cum_sec = 0.0
    cum_frames = 0
    for c in cuts:
        target_end_sec = cum_sec + c["dur_sec"]
        target_end_frame = int(round(target_end_sec * fps_float))
        n_frames = max(1, target_end_frame - cum_frames)
        c["start_frame"] = cum_frames
        c["n_frames"] = n_frames
        c["actual_dur_sec"] = n_frames / fps_float
        cum_frames += n_frames
        cum_sec = target_end_sec

    total_frames = cum_frames
    total_dur = total_frames / fps_float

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
        print(
            f"Assembling {len(cuts)} cuts -> {args.width}x{args.height} @ {fps_float:.3f}fps "
            f"({total_frames} frames, {total_dur:.3f}s, fade_in={fade_in:.2f}s, fade_out={fade_out:.2f}s)"
        )

        concat_lines = []
        seg_vf = (
            f"setpts=PTS-STARTPTS,"
            f"tpad=stop_mode=clone:stop_duration=0.25,"
            f"fps={fps_str}:round=near,"
            f"scale={args.width}:{args.height}:force_original_aspect_ratio=increase:flags=lanczos,"
            f"crop={args.width}:{args.height},"
            f"setsar=1,format=yuv420p,"
            f"setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709"
        )

        for c in cuts:
            seg_path = os.path.join(tmp_dir, f"seg_{c['index']:04d}.mp4")
            seg_cmd = [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-ss", f"{c['in_sec']:.4f}",
                "-i", c["clip"],
                "-vf", seg_vf,
                "-frames:v", str(c["n_frames"]),
                "-an",
                "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
                "-pix_fmt", "yuv420p",
                "-r", fps_str,
                "-video_track_timescale", "60000",
                seg_path,
            ]
            subprocess.run(seg_cmd, check=True)
            # Escape single quotes for ffmpeg concat demuxer
            escaped = seg_path.replace("'", "'\\''")
            concat_lines.append(f"file '{escaped}'")

        concat_list_path = os.path.join(tmp_dir, "concat.txt")
        with open(concat_list_path, "w", encoding="utf-8") as f:
            f.write("\n".join(concat_lines) + "\n")

        # Master video filters (intro fade-in & outro fade-out)
        master_vfilters = ["setpts=PTS-STARTPTS"]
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

        # Automatic blackdetect QA check
        all_black, unintended = run_blackdetect(args.output, out_info["duration"], fade_in, fade_out)
        if not unintended:
            print(
                f"Blackdetect QA: PASS (0 unintended black intervals; "
                f"{len(all_black)} expected fade interval(s))"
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
            if args.strict_qa:
                sys.exit(3)
    finally:
        if args.keep_temp:
            print(f"Kept temporary directory: {tmp_dir}")
        else:
            shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
