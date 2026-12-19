---
name: fancam-compilation-editor
description: >-
  Orchestrate adult (18+1m), sensual/alluring multi-fancam beat-synced K-pop
  compilations (horizontal 16:9 twin_zoom/triptych or intimate 3:4 portrait)
  with slow-mo savoring holds, velocity ramps, anatomical curve/skin zooms, and
  choreo-synced drops from 4K60 stage fancams and editorial stills. Use for
  sensual/hot/lewd adult showcases; for 100% SFW, wholesome, zero-slow-mo, or
  whole-group vertical TikTok/Reels edits, use `kpop-tiktok-editor` instead.
---

# Multi-Fancam Beat-Synced Compilation Editor

Orchestrate a crisp, zero-drift, **adult (`18+1m`) sensual/alluring** K-pop compilation across **6–8 visually distinct 4K60 sources** (plus optional razor-sharp editorial stills) set to a clean studio master track — excelling at horizontal `16:9` (`608+1312` `twin_zoom`s & `608|704|608` triptychs) and intimate `3:4` showcases with slow-mo savoring holds and kinetic ramps. *(For 100% SFW, wholesome, whole-group, zero-slow-mo vertical TikTok/Reels edits, use the sibling skill **`kpop-tiktok-editor`** instead.)*

This skill owns **multi-clip compilation orchestration**: uniform canvas locking, Pre-Edit Editorial Dial Blueprint, sharp source scouting, audio beat/phrasing & millisecond choreo-sync mapping, parallel harvesting, mixed-media still bursts & canvas-native splits, and zero-drift kinetic assembly + visual QA. For the full **8-principle adult-allure psychology, 6 Composable Taste Dimensions, 5-Act Erotic Arc, 30:1 Pacing Dynamic Range, Kinetic Restraint Rule, and Anti-Pattern Reject List**, read [editorial_taste.md](./references/editorial_taste.md). For single-clip gimbal tracking (`render_clip.py --auto-track`) and contact-sheet scanning (`make_grid.py`), invoke **`fancam-loop-curator`**.

---

## 1. Prerequisites & Portable Setup

- **Required tools**: `yt-dlp`, `ffmpeg`, `ffprobe`, and `python3` with `Pillow`, `numpy`, and `scipy` (`pip install Pillow numpy scipy`, or `uv run --with pillow --with numpy --with scipy python3`).
- **Optional Pro VFX / AI packages** *(100% opt-in; core pipeline works without them)*:
  - **Pro Sound Design ([`scripts/mix_audio_fx.py`](./scripts/mix_audio_fx.py))**: Zero extra deps (`numpy` + `scipy` + `ffmpeg`).
  - **GPU Shader Compositor ([`scripts/gpu_compositor.py`](./scripts/gpu_compositor.py))**: `pip install av moderngl` (real-time headless OpenGL/Metal GLSL on Apple Silicon & desktop GPUs).
  - **AI Portrait Rotoscoping ([`scripts/roto_fx.py`](./scripts/roto_fx.py))**: `pip install opencv-python onnxruntime` (auto-caches `RobustVideoMatting` ONNX weights in `~/.cache/fancam_models/`).
- **Companion skill**: `fancam-loop-curator` (`scripts/probe_fancams.py`, `scripts/make_grid.py`, `scripts/render_clip.py`, optional `scripts/ai_track.py`).
- **Shell variables** (portable across any machine):
  ```bash
  PY="${PY:-python3 -B}"
  COMP_SKILL="<path/to/fancam-compilation-editor>"
  LOOP_SKILL="<path/to/fancam-loop-curator>"
  WORK="$(mktemp -d)"
  # Optional user-supplied auth (only with explicit user approval if YouTube prompts for sign-in):
  YTDLP_AUTH=() # e.g., YTDLP_AUTH=(--cookies "/path/to/cookies.txt")
  ```
- **YouTube Rate-Limit Prevention & Sanctioned Auth** *(critical when orchestrating 6–8 sources)*:
  - **Cache `yt-dlp -J` once per URL** to `$WORK/meta_<cam_id>.json`; never re-query `-J` across harvesters.
  - **Throttle & stagger parallel harvesters**: pass `--sleep-requests 1.5` on every `yt-dlp` call and consolidate adjacent `--download-sections` windows (or download one 4K60 stream per short `<=4 min` fancam).
  - **Sanctioned sign-in fallback**: if YouTube returns `Sign in to confirm you're not a bot`, stop and report the block — never bypass anti-bot gates or read browser cookies without explicit user approval. A user-exported Netscape `cookies.txt` passed via `--cookies` is the most reliable cross-platform path.

---

## 2. 4-Stage Compilation Workflow

### Stage 0 — Eligibility & Upfront Canvas / Resolution Lock

1. **Non-Negotiable Eligibility Guardrails**:
   - **Strictly Adult Performers (18+ at Recording Date)**: Verify DOB and performance date for **every** performer and source — require **`performance_date >= birthday + 18 years + 1 month`**. Never include minor-era footage.
   - **Public Official & Editorial Sources Only (Non-Nude)**: Concerts, festivals, music shows, MVs, dance practices, editorial/CF shoots, red carpets, and public livestreams. Discard any accidental wardrobe malfunction immediately.
2. **Lock Uniform Target Canvas & Native Sharpness Floor (`--strict-res`)**:
   | Canvas Preset | Dimensions | Opt-In Split Layouts | Best For |
   |---|---|---|---|
   | **`3:4` Portrait *(Default)*** | **`1080x1440`** | `stack2` ONLY | Cinematic width preserving hips, arms, and hair fans across portrait feeds. |
   | **`9:16` Tall Vertical** | **`1080x1920`** | `stack2` ONLY | Full-bleed mobile Shorts / Reels / TikTok delivery. |
   | **`16:9` Widescreen** | **`1920x1080`** | `twin_zoom`, `triptych`, or `side2` | Desktop / TV widescreen edits (`608+1312` dual-scale zoom, `608+704+608` triptychs, full-frame gaze resets). |
   Pass `--strict-res` (and `--min-crop-h <target_height>`) on every `render_clip.py` call so pre-scale crop resolution meets output pixels (`upscale <= 1.15x`).

---

### Stage 1 — Wide-Probe Scouting, Beat Mapping & Choreo Sync

#### A. Wide-Probe 15–20 Candidates → Hard-Gate to 6–8 Razor-Sharp Sources (`probe_fancams.py`)
Pre-filter via `--flat-playlist`, then sequentially probe candidates before full downloads:
```bash
$PY "$LOOP_SKILL/scripts/probe_fancams.py" --urls-file "$WORK/candidates.txt" \
  --out-dir "$WORK/probe" --workers 1 --stagger 3.5
```
Inspect `$WORK/probe/triage_sheet.jpg` (`1:1 NATIVE 360px` zoom & verdict badges):
- **Reject on sight**: Every `REJECT` (`FSNR < 20` / `FFT_D < 0.025`, backlit `DK% >= 65%`, `<2160p`/`<50fps`) AND modest/cute outfits.
- **Strict Optical Scale Lock**: Reserve tight **`BUST-CU` / `MACRO-POV` / `FOCAL-PUSH`** strictly for **`PASS` (`FSNR >= 35, FFT_D >= 0.040`)** DSLR/fansite 4K60 sources. Restrict **`WARN`** (`FSNR 20–35` or hazy `P5 >= 38`) strictly to **`HERO-3Q` downscaled `>=1.6x`**.
- Pick **6–8 distinct outfits & lighting temperatures** that can form deliberate **4–8 bar Chromatic World Chapters**, confirm adult dates, and cache `yt-dlp -J`.

#### B. Clean Studio Master Audio, Beats & Exact Choreo Sync (`analyze_beats.py` + `sync_choreo.py`)
```bash
yt-dlp -q --no-warnings --sleep-requests 1.5 "${YTDLP_AUTH[@]}" \
  -f "bestaudio[ext=m4a]/bestaudio" -o "$WORK/audio.%(ext)s" "<STUDIO_AUDIO_URL>"
$PY "$COMP_SKILL/scripts/analyze_beats.py" "$WORK/audio.m4a" "$WORK/beats.json" --bpm-min 80 --bpm-max 180

# Optional (recommended whenever live fancams perform the SAME song as the studio track!):
$PY "$COMP_SKILL/scripts/sync_choreo.py" --studio "$WORK/audio.m4a" \
  --fancams cam1="$WORK/raw/cam1.mp4" cam2="$WORK/raw/cam2.mp4" \
  --acoustic-lead-ms 0.0 --out "$WORK/sync_map.json"
```
`sync_choreo.py` locks live fancams to the studio track (`<20ms` accuracy under crowd/reverb/drift; arena PA tip: `--acoustic-lead-ms -20.0`) so choruses/dance-breaks match-cut seamlessly mid-move across outfits & performers (`"choreo_sync": true`). *(Non-metronomic clause: on rubato/vocal beds, cut to RMS/vocal phrasing + movement completion.)*

#### Stage 1.5 — Pre-Edit Editorial Dial Blueprint
Lock all **6 Abstract Taste Dimensions** from [editorial_taste.md](./references/editorial_taste.md) §2 before harvesting:
1. **D1 Shot-Scale Contrast**: `3–4` crisp scales (`MACRO-POV`, `BUST-CU`, `HERO-3Q`, contextual `FOCAL-PUSH`) on `PASS` 4K sources.
2. **D2 30:1 Pacing Dynamic Range**: Contrast `300–500ms` impulses (`1-1-2` bursts, 1-beat drum-fill swaps) against unbroken `6–12s` hypnotic holds + a **`3–5s` Mid-Drop Slow-Mo Gaze Trap** inside pounding bass climaxes.
3. **D3 5-Act Erotic Arc & Choreo Sync**: `Hook (0:00) → Escalate (heat 1/2→3) → Edging Trough → Choreo/Chromatic Overload → Breathless Afterglow` (drop ALL splits/FX on the final `4–6s` into one pure tight slow-mo eye-contact fade). Use `choreo_sync: true` for mid-move match cuts and `<=3`-cut `cluster_continue: true` outfit mini-clusters where angles shift cleanly.
4. **D4 Chromatic Chapters, Stills & Gloss**: Group lighting/palettes into **4–8 bar Chromatic World Chapters**, deploy razor-sharp editorial stills (zero blurry freeze-frames), and opt into `--grade glossy` for cohesive finish.
5. **D5 Canvas-Native Multi-Panel Accents (Opt-In)**: Full-bleed default (`80–100%` portrait; `16:9` also supports `608+1312` frame-locked `twin_zoom` with `--flip-sides` & Bar-3 `--swap-hero-at` swaps, `608+704+608` `triptych`, and mandatory **Full-Frame `16:9` Gaze Resets every `20–30s`**).
6. **D6 Kinetic Restraint & Frame-0 Lock**: Hard cuts (`75–85%`) + surgical kinetic FX (`~15–25%` max — `flash`, `whip_v`/`whip_h` 1D blur snaps, `drop_kick`, `velocity_ramp`, `repeat_window` — NEVER spam!). Default `fade_in = 0.0` with bright `poster_ok: true` Frame 0 (`blackout` forbidden on Cut #0).

---

### Stage 2 — Zero-Quota Peak-Only Parallel Clip Harvesting

Split surviving sources across parallel harvesters (stagger `--sleep-requests 1.5`, reuse `$WORK/meta_<cam_id>.json`):
```bash
$PY "$LOOP_SKILL/scripts/render_clip.py" "$WORK/slice_1.mp4" "$WORK/clips/cam1_01.mp4" \
  --start 2.10 --duration 4.20 --aspect 3:4 --out-height 1440 --crop-h 0.62 \
  --keyframes "0.0:0.50:0.44,2.1:0.53:0.44,4.2:0.49:0.44" \
  --auto-track --speed 1.0 --strict-res --min-crop-h 1440 --min-fsnr 20
```
- **Zero-Quota Cherry-Picking & Heat Floor**: Each source contributes **`0–5` clips** strictly on sexual heat (zero filler!). Even `heat_tier: 1` MUST be a **Sultry / Seductive Tease** (bedroom gaze, parted lips, lip-bite, collarbone caress, teasing silhouette). **BAN** cute waving, polite smiling, stiff mic singing, walking, and backlit darkness.
- **No-Slice Anatomy Rule**: NEVER slice eyes, nose, mouth, or chin (`~10%` safe headroom on `HERO-3Q`/`BUST-CU`/`MACRO-POV`). Headless `FOCAL-PUSH` (`1.5–4s`, `PASS` only) must cut strictly below shoulders (zero chin in top `15%`) and pair with a face-anchor cut.
- **Clean Cadences**: Native 60fps `1.00x`, `0.70–0.75x`, exact `0.50x`, or assembly-time cosine `velocity_ramp` on active physics only.
- **Manifest Tags (`manifest.json`)**: `clip`, `cam_id`, `source_verdict` (`PASS`|`WARN`), `outfit`/`palette`, `energy_tier` (`HIGH-DROP`|`GROOVE-MID`|`SLOW-HERO`), `speed`, `duration_sec`, `shot_scale`, `source_type` (`STAGE`|`EDITORIAL`|`CANDID-POV`), `heat_tier` (`1`–`3`), `poster_ok`, `peak_moment_sec`, `is_ending_pose`.

---

### Stage 3 — Mandatory High-Res Visual QA Gate (`make_grid.py --mode qa-hq`)

Inspect **every** harvested clip via **`make_grid.py --mode qa-hq`** (`480px` frames + `1:1 NATIVE 360px` zoom + `y=10%` guide + `FSNR`/`FFT_D`/`MSR` banner) and triage into **`KEEP-ELITE`**, **`FIX`**, or **`DROP`**. Re-render and re-QA any `FIX` clips before assembly.

---

### Stage 4 — Mixed-Media Accents, Kinetic Assembly & Mandatory Visual QA

#### A. Pre-Render Optional Mixed-Media Bursts & Canvas-Native Splits (Always `--panel-qa`!)
```bash
# 1. Single zero-jitter editorial still OR 1-1-2 pre-beat slide burst (133ms anticipation landing on beat!)
$PY "$COMP_SKILL/scripts/make_photo_burst.py" --still "$WORK/stills/ed1.jpg" \
  --dur 0.45 --zoom 1.00:1.08 --flash --width 1080 --height 1440 -o "$WORK/clips/still_hit.mp4"
$PY "$COMP_SKILL/scripts/make_photo_burst.py" --spec "$WORK/burst_112.json" \
  --width 1080 --height 1440 --panel-qa "$WORK/qa_burst.jpg" -o "$WORK/clips/burst_112.mp4"

# 2. Hybrid still-eye-contact + moving-body stack2 with progressive 1-beat stagger reveal
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout stack2 \
  --top "$WORK/stills/ed_gaze.jpg" --bottom "$WORK/clips/cam2_01.mp4" \
  --split-ratio 0.45 --top-cy 0.28 --bottom-cy 0.28 --stagger-beats 0.50 \
  --width 1080 --height 1440 --panel-qa "$WORK/qa_split_hybrid.jpg" "$WORK/clips/split_hybrid.mp4"

# 3. Anchored 1-beat panel-swap drum fill (top holds unbroken; bottom swaps clips/stills every 0.45s)
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout stack2 \
  --top "$WORK/clips/cam1_anchor.mp4" --swap-panel bottom \
  --swap-clips "$WORK/clips/c2.mp4" "$WORK/stills/s1.jpg" "$WORK/clips/c3.mp4" \
  --swap-step 0.45 --width 1080 --height 1440 --panel-qa "$WORK/qa_split_swap.jpg" "$WORK/clips/split_swap.mp4"

# 4. Widescreen 16:9 frame-locked 608+1312 twin_zoom (Bar-3 hero swap + side flip; or triptych --triptych-widths 608,704,608)
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout twin_zoom \
  --source "$WORK/raw/cam1_4k60.mp4" --start 18.0 --dur 6.0 --speed 0.75 --flip-sides \
  --ctx-cx 0.50 --ctx-cy 0.45 --hero-cx 0.50 --hero-cy 0.55 --hero-crop-h 1080 \
  --swap-hero-at 3.0 --hero2-cy 0.38 --swap-flash \
  --width 1920 --height 1080 --panel-qa "$WORK/qa_twin_zoom.jpg" "$WORK/clips/split_twin.mp4"
```
Inspect every `--panel-qa` contact sheet via `read_file` BEFORE referencing it in `cut_list.json`.

#### B. Build `cut_list.json` & Assemble Master MP4 (`assemble_compilation.py`)
All new fields are **100% opt-in** (legacy manifests run identically). Respect the **15–25% Kinetic Restraint Rule**:
```json
{
  "audio_offset": 0.0, "fade_in": 0.0, "fade_out": 1.2,
  "meta": { "beat_dur_sec": 0.4509, "bar_dur_sec": 1.8036 },
  "cuts": [
    { "clip": "clips/cam1_poster.mp4", "cam_id": "cam1", "shot_scale": "MACRO-POV",
      "in_sec": 0.30, "dur_sec": 1.80, "label": "Frame-0 Bright Poster Hook" },
    { "type": "still", "clip": "stills/ed_gaze.jpg", "cam_id": "ed1",
      "dur_sec": 0.45, "zoom": [1.00, 1.08], "transition": "flash", "label": "1-Beat Still Ghost-Note" },
    { "clip": "clips/cam2_whip.mp4", "cam_id": "cam2", "shot_scale": "BUST-CU",
      "dur_sec": 1.80, "peak_moment_sec": 1.25, "align_peak_to": "center",
      "velocity_ramp": { "v_edge": 1.6, "v_mid": 0.45 }, "label": "Cosine Ramp Apex" },
    { "type": "blackout", "dur_sec": 0.45, "label": "Pre-Drop 1-Beat Blackout Breath" },
    { "clip": "clips/cam3_hip.mp4", "cam_id": "cam3", "shot_scale": "HERO-3Q",
      "in_sec": 0.40, "dur_sec": 1.80, "transition": "flash", "pulse": "drop_kick",
      "repeat_window": { "dur": 0.45, "count": 2, "mode": "pingpong" }, "label": "Drop Echo Slam" },
    { "clip": "raw/cam4_live.mp4", "cam_id": "cam4", "shot_scale": "HERO-3Q",
      "choreo_sync": true, "transition": "whip_v", "dur_sec": 3.61, "label": "Choreo-Synced Chapter Whip-V" }
  ]
}
```
Run [`scripts/assemble_compilation.py`](./scripts/assemble_compilation.py):
```bash
$PY "$COMP_SKILL/scripts/assemble_compilation.py" \
  "$WORK/cut_list.json" "$WORK/audio.m4a" "$WORK/final_compilation.mp4" \
  --width 1080 --height 1440 --fps 60000/1001 --crf 18 --maxrate 14M \
  --choreo-sync-map "$WORK/sync_map.json" --grade glossy \
  --poster-out "$WORK/qa_frame0_poster.jpg" --cut-qa-out "$WORK/qa_cuts.jpg" --strict-qa
```
What `assemble_compilation.py` guarantees automatically:
- **Preflight validation**: Checks clip/still existence, `in_sec + src_consumed <= clip_duration` (with exact missing lead-in/tail ms for `align_peak_to`), choreo-sync match & bounds, bans `blackout` on Cut #0, enforces adjacent same-`cam_id` / `<=3`-cut `cluster_continue` / exact same-file guards.
- **Zero-drift 60fps normalization & opt-in kinetic engine**: Cumulative integer frame schedule at `60000/1001` CFR, analytical cosine `velocity_ramp`, forward/zero-freeze `pingpong` `repeat_window`, sub-pixel Pillow float-box `still` zoom, whitelisted `blackout` breaths, `flash` bloom & `whip_v`/`whip_h` 1D directional blur snaps, `drop_kick` even-cropped zoom-pump, and fast YUV-native `--grade none|glossy|glossy-vignette`.
- **Automatic QA**: Frame-0 luma guard + `--poster-out`, paginated `--cut-qa-out` sheets (`IN +0.05s` & `MID 50%` with `y=10%` guides), and `blackdetect=d=0.015` (whitelisting intentional `blackout` cuts while hard-failing unintended black gaps under `--strict-qa`).

#### C. Optional Pro Sound Design, GPU Shader VFX & AI Rotoscoping (100% Opt-In)
Elevate key drops and silky stage gloss without breaking the **15–25% Kinetic Restraint Rule**:
```bash
# 1. Pro Sound Design (run BEFORE assemble_compilation.py to produce upgraded master audio):
# Swish-free --auto-sfx (shutter/sub_drop/tonal riser; pass --include-whoosh only if desired) + custom LPF muffle/silence/bass_boost/scratch/tick/tape_stop cues
$PY "$COMP_SKILL/scripts/mix_audio_fx.py" --audio "$WORK/audio.m4a" \
  --manifest "$WORK/cut_list.json" --auto-sfx --fx-json "$WORK/audio_fx.json" \
  --out "$WORK/audio_fx.m4a"

# 2. GPU Shader VFX Post-Pass (run AFTER assemble_compilation.py — Metal/OpenGL real-time):
# Mirrored Motion Tile zoom/whip/spin + damped S_Shake + radial chroma + 2-level Deep Glow + subtle grain
$PY "$COMP_SKILL/scripts/gpu_compositor.py" --in "$WORK/final_compilation.mp4" \
  --timeline "$WORK/cut_list.json" --glow 0.28 --grain 0.025 \
  --out "$WORK/final_compilation_vfx.mp4"

# 3. AI Portrait Rotoscoping (run on a single hero clip BEFORE assembly — always inspect --panel-qa!):
# Modes: fg-overlay (float crisp subject over split-screen seam), clone-popout (luminous drop silhouette), text-behind
$PY "$COMP_SKILL/scripts/roto_fx.py" --mode fg-overlay \
  --in "$WORK/clips/cam1_hero.mp4" --bg "$WORK/clips/split_twin.mp4" \
  --scale 0.88 --dy 0.06 --edge-shadow --panel-qa "$WORK/qa_roto.jpg" \
  --out "$WORK/clips/roto_hero.mp4"
```

#### D. Mandatory Final Visual QA
Never deliver without inspecting **`$WORK/qa_frame0_poster.jpg`** AND **`$WORK/qa_cuts*.jpg`** (plus any `--panel-qa` sheets from `roto_fx.py`) via `read_file`: verify bright iconic Frame 0, zero sliced faces at `y=10%`, clean split/still/roto framing, cohesive chromatic chapters, pure full-screen Breathless Afterglow outro, and `Blackdetect QA: PASS`. Clean up temp files after delivery.
