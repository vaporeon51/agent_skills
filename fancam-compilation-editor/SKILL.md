---
name: fancam-compilation-editor
description: >-
  Orchestrate multi-fancam beat-synced K-pop music compilations from multiple
  4K60 stage fancams (plus optional crisp editorial/POV/MV sources) and a clean
  studio audio track. Use when the user asks to build a compilation, edit, FMV,
  beat-synced montage, or multi-stage highlight reel across multiple outfits.
---

# Multi-Fancam Beat-Synced Compilation Editor

Orchestrate a crisp, zero-drift, sensual K-pop compilation across **6–8 visually distinct 4K60 sources** set to a clean studio master track.

This skill owns **multi-clip compilation orchestration** (uniform canvas locking, Pre-Edit Editorial Dial Blueprint, sharp source scouting, audio beat/phrasing analysis, parallel harvesting, benchmark critique, optional canvas-native split-panel accents, and zero-drift assembly + Frame-0 poster QA). For the full **8-principle adult-allure psychology, 6 Composable Taste Dimensions (with Dial UP/Down triggers), Multi-Panel Cognitive-Load Playbook, and Anti-Pattern Reject List**, read [editorial_taste.md](./references/editorial_taste.md). For single-clip gimbal tracking (`render_clip.py --auto-track`) and contact-sheet scanning (`make_grid.py`), invoke **`fancam-loop-curator`**.

---

## 1. Prerequisites & Portable Setup

- **Required tools**: `yt-dlp`, `ffmpeg`, `ffprobe`, and `python3` with `Pillow`, `numpy`, and `scipy` (`pip install Pillow numpy scipy`, or run via `uv run --with pillow --with numpy --with scipy python3`).
- **Companion skill**: `fancam-loop-curator` (`scripts/probe_fancams.py`, `scripts/make_grid.py`, and `scripts/render_clip.py`).
- **Shell variables** (portable across any machine):
  ```bash
  PY="${PY:-python3 -B}"
  COMP_SKILL="<path/to/fancam-compilation-editor>"
  LOOP_SKILL="<path/to/fancam-loop-curator>"
  WORK="$(mktemp -d)"
  # Optional user-supplied auth (only set with explicit user approval if YouTube prompts for sign-in):
  YTDLP_AUTH=() # e.g., YTDLP_AUTH=(--cookies "/path/to/cookies.txt")
  ```
- **YouTube Rate-Limit Prevention & Sanctioned Auth** *(critical when orchestrating 6–8 sources in parallel)*:
  - **Cache `yt-dlp -J` once per URL**: Write metadata to `$WORK/meta_<cam_id>.json` during Stage 1 scouting and read from disk thereafter — never re-query `-J` across harvesters.
  - **Throttle & stagger parallel harvesters**: Pass `--sleep-requests 1.5` on every `yt-dlp` call and stagger download launches instead of firing 40+ concurrent requests from one IP.
  - **Consolidate downloads on short fancams**: When harvesting `>=4–5` clips from a short (`<=4 min`) video, merge adjacent `--download-sections` windows or download the single 4K60 MP4 stream once per cam.
  - **Sanctioned sign-in fallback**: If YouTube returns `Sign in to confirm you're not a bot`, stop and report the block to the user — never bypass anti-bot gates or read browser cookies without explicit user approval. A user-exported Netscape `cookies.txt` passed via `--cookies /path/to/cookies.txt` is the most reliable cross-platform path (macOS sandboxed terminals often cannot read Chrome/Safari cookie stores directly).

---

## 2. 4-Stage Compilation Workflow

### Stage 0 — Eligibility & Upfront Canvas / Resolution Lock

1. **Non-Negotiable Eligibility Guardrails**:
   - **Strictly Adult Performers (18+ at Recording Date)**: Verify date of birth AND recording/performance date for **every** performer and **every** source — require **`performance_date >= birthday + 18 years + 1 month`**. Never include minor-era footage.
   - **Public Official & Editorial Sources Only (Non-Nude)**: Official concerts, summer/outdoor festivals, music shows, MVs, dance practices, editorial/commercial shoots, red carpets, and public artist livestreams. Strictly non-nude; discard any accidental wardrobe malfunction immediately.
2. **Lock the Uniform Target Canvas BEFORE Harvesting**:
   - Lock **one uniform canvas** upfront so every clip is tracked and composed natively for the final frame — never mix mismatched aspect ratios and force awkward cropping or pillarboxing at assembly time.
   - **Recommended Canvas Presets**:
     | Canvas Preset | Dimensions | Best For |
     |---|---|---|
     | **`3:4` Portrait *(Recommended Default)*** | **`1080x1440`** | Rich cinematic width preserving wide hips, flared arms, and hair fans while filling portrait feeds cleanly (opt-in splits use `stack2` only). |
     | **`9:16` Tall Vertical** | **`1080x1920`** (or `720x1280`) | Full-bleed mobile Shorts / Reels / TikTok delivery (opt-in splits use `stack2` only). |
     | **`16:9` Widescreen** | **`1920x1080`** | Desktop / TV widescreen edits from close-up horizontal 4K cams (opt-in splits use `triptych` or `side2`). |
3. **Lock the Native Sharpness Floor (`--strict-res`)**:
   - Pass **`--strict-res`** (and optionally **`--min-crop-h <target_height>`**, e.g., `--min-crop-h 1440` for `1080x1440`) on every `render_clip.py` call so native pre-scale crop resolution meets or exceeds output pixels (`upscale <= 1.15x`). Zero soft upscaled clips should enter the timeline.

---

### Stage 1 — Wide-Probe → Hard-Gate Scouting & Audio Beat / Phrasing Mapping

#### A. Wide-Probe 15–20 Pre-Filtered Candidates → Hard-Gate to 6–8 Razor-Sharp Sources (`probe_fancams.py`)
Never download full 4K videos blindly. Pre-filter candidates via lightweight `--flat-playlist` searches first, then sequentially probe **15–20 candidate URLs** (or audit an existing cache via `--local`) with `fancam-loop-curator/scripts/probe_fancams.py`:
```bash
$PY "$LOOP_SKILL/scripts/probe_fancams.py" --urls-file "$WORK/candidates.txt" \
  --out-dir "$WORK/probe" --workers 1 --stagger 3.5
```
Inspect `$WORK/probe/triage_sheet.jpg` (`read_file` — check every `1:1 NATIVE 360px` zoom & verdict badge) BEFORE downloading full files:
- **Reject on sight**: Every `REJECT` (soft `FSNR < 20` / `FFT_D < 0.025`, backlit `DK% >= 65%`, `<2160p`/`<50fps`) AND any modest/cute/non-sensual outfits.
- **Prefer razor-sharp DSLR/mirrorless close-up fansite 4K60 (`PASS`: `FSNR >= 35, FFT_D >= 0.040`)** over hazy broadcast cams; pick **6–8 visually distinct outfits & lighting temperatures**.
- **Strict Optical Scale Lock**: Reserve tight **`BUST-CU` / `MACRO-POV` / `FOCAL-PUSH`** strictly for **`PASS` (`FSNR >= 35`)** sources. Restrict **`WARN`** (`FSNR 20–35` or hazy `P5 >= 38`) sources strictly to **`HERO-3Q` downscaled `>=1.6x`** — never push in close on a `WARN` cam!
- Confirm adult recording dates (`YYMMDD >= birthday + 18y1m`) and cache `yt-dlp -J` once per kept URL.

#### B. Download Clean Studio Master Audio & Map Beats / Phrasing
- Download **clean official studio audio** (avoid MVs with SFX/dialogue pauses or live crowd roar):
  ```bash
  yt-dlp -q --no-warnings --sleep-requests 1.5 "${YTDLP_AUTH[@]}" \
    -f "bestaudio[ext=m4a]/bestaudio" -o "$WORK/audio.%(ext)s" "<STUDIO_AUDIO_URL>"
  $PY "$COMP_SKILL/scripts/analyze_beats.py" "$WORK/audio.m4a" "$WORK/beats.json" --bpm-min 80 --bpm-max 180
  ```
- Inspect `$WORK/beats.json` for BPM, downbeat anchor, bar timestamps, RMS/bass energy curve, and musical sections. *(Non-metronomic clause: on vocal/ambient/rubato beds with weak percussion, use RMS/vocal phrasing + visual movement completion rather than a noisy fake beat grid.)*

#### Stage 1.5 — Pre-Edit Editorial Dial Blueprint
Before harvesting or drafting `cut_list.json`, consult [editorial_taste.md](./references/editorial_taste.md) §2 and lock deliberate settings across the **6 Abstract Taste Dimensions** (preventing one-size-fits-all habits):
1. **D1 Shot-Scale Contrast**: `3–4` scales (`MACRO-POV`, `BUST-CU`, `HERO-3Q`, contextual `FOCAL-PUSH`) when close-up 4K60 supports `upscale <= 1.15x`; otherwise `2` crisp scales (`HERO-3Q` + `BUST-CU`).
2. **D2 Temporal Dynamics**: Savoring holds (`3.5–10s`) & Inverse-Drop on `85–130 BPM` grooves/continuous arcs vs `0.5–1.8s` 1-bar urgency on `>=135 BPM` hype sprints.
3. **D3 Macro Arc & Outfit Flow**: Instant A-tier opening hook (`0:00`) → back-loaded `heat_tier 1/2 → 3` escalation; choose **Outfit Mini-Clusters** (`2–3` distinct angles/scales) vs **All-Outfit Interweaving**, breakdown intimate drop, and outro-matched ending.
4. **D4 Source Texture**: `100% Stage` (with lighting/temperature contrast) vs `Hybrid Stage + 15–30% Non-Stage Intimacy` (sharpness parity mandatory).
5. **D5 Multi-Panel Splits (Opt-In)**: Full-bleed default (`85–100%` runtime), plus optional `<=8–10s` peak-drop/bridge canvas-native accents (`stack2` portrait; `triptych`/`side2` widescreen).
6. **D6 Luxury & Frame-0 Poster**: Pure hard cuts, zero clutter/watermarks/text, `fade_in = 0.0` default with iconic bright Frame 0.

---

### Stage 2 — Zero-Quota Peak-Only Parallel Clip Harvesting

Split the surviving sources across parallel harvesters (staggering `yt-dlp --sleep-requests 1.5` and reusing cached `$WORK/meta_<cam_id>.json`).

1. **Enforce Uniform Render Flags & Optical Sharpness Floor Upfront** via `render_clip.py`:
   ```bash
   $PY "$LOOP_SKILL/scripts/render_clip.py" "$WORK/slice_1.mp4" "$WORK/clips/cam1_01.mp4" \
     --start 2.10 --duration 4.20 --aspect 3:4 --out-height 1440 --crop-h 0.62 \
     --keyframes "0.0:0.50:0.44,2.1:0.53:0.44,4.2:0.49:0.44" \
     --auto-track --speed 1.0 --strict-res --min-crop-h 1440 --min-fsnr 20
   ```
2. **Zero-Quota Cherry-Picking, Strict Adult Heat Floor & No-Slice Anatomy Rule**:
   - **FORBID per-cam clip quotas** (never "4–5 clips per cam"): Each fancam contributes **`0–5` clips** based strictly on genuine sexual heat — NEVER pad with filler!
   - **Strict Sexual-Heat Floor**: Even `heat_tier: 1` MUST be a **Sultry / Seductive Tease** (bedroom gaze, parted lips, lip-bite, slow shoulder/collarbone caress, teasing body silhouette — 100% sexually charged). **BAN / 0-score** cute waving, polite smiling, stiff mic singing, walking, and dark unreadable backlit silhouettes!
   - **Strict No-Slice Anatomy Rule**: **NEVER slice through eyes, nose, mouth, or chin!** Keep full head + **`~10%` safe headroom** on `HERO-3Q`, `BUST-CU`, and `MACRO-POV` (raised hands may exit top; bottom edge of `HERO-3Q` at upper-to-mid thigh). For rare intentional headless waist/hip `FOCAL-PUSH` (`1.5–4s`, paired with a face-anchor cut), cut **strictly below the shoulders** (zero chin/mouth in top `15%` across all frames!) and ONLY from **`PASS` (`FSNR >= 35`)** optical-4K sources!
   - **Clean cadences only**: `1.00x` (`60fps`), `0.70x–0.75x` (`42–45fps`), or exact `0.50x` (`30fps` 2:1) from native 60fps on active physics (zero 30→15fps stutter, zero slow-mo on static poses, zero `0.55x–0.60x` pulldown). No loop-closure requirement.
3. **Emit a Rich Clip Manifest (`manifest.json`)** (peak-only pool, **`0–5` per source**):
   Tag every harvested clip with:
   - `clip` (path), `cam_id`, `source_verdict` (`PASS` | `WARN`), `outfit` / `palette`, `energy_tier` (`HIGH-DROP` | `GROOVE-MID` | `SLOW-HERO`), `speed`, `duration_sec`
   - **`shot_scale`**: `MACRO-POV` | `BUST-CU` | `HERO-3Q` | `FOCAL-PUSH` *(only `HERO-3Q` allowed on `WARN` sources!)*
   - **`source_type`**: `STAGE` | `EDITORIAL` | `CANDID-POV`
   - **`heat_tier`**: `1` (**Sultry / Seductive Tease** — bedroom gaze, parted lips, lip-bite, collarbone caress, teasing silhouette; 100% sexually charged!) | `2` (strong curve/gaze heat) | `3` (peak silhouette/intimacy/angle saved for later acts)
   - **`poster_ok`**: `true` ONLY if opening frames are bright, razor-sharp, unobstructed, open-eyed, and iconic enough to anchor Frame 0 (`t=0.00s`)
   - **`peak_moment_sec`** & **`is_ending_pose`** (`bool`).

---

### Stage 3 — Mandatory High-Res Visual QA Gate (`make_grid.py --mode qa-hq`)

Inspect **every** harvested clip via **`make_grid.py --mode qa-hq`** (6 crisp `480px` frames + `1:1 NATIVE 360px` zoom + `y=10%` top head-slice guide + `FSNR`/`FFT_D`/`MSR` banner) and triage into **`KEEP-ELITE`**, **`FIX`** (sliced chin/eyes, loose headroom/calves, horizontal drift, static slow-mo tail), or **`DROP`** (soft 1:1 mush, cute/boring/polite filler, backlit darkness, arm/mic occlusion, watermarks). Re-render `FIX` clips and re-QA before assembly.

---

### Stage 4 — High-Taste Assembly, Optional Split Accents & Mandatory Visual QA

#### A. Editorial Grammar (Build `cut_list.json`)
1. **Frame-0 Poster Lock (CRITICAL)**: Cut #0 MUST have **`poster_ok: true`**, **`fade_in: 0.0` default**, and its exact `in_sec` (`t=0.00s` of master MP4) MUST land on an unmistakable, bright, sharp money-shot poster frame (Discord/HTML5 embeds freeze on Frame 0!). Save back-turned delayed reveals for Cut #1+. Only pass `--fade-in` if the user explicitly opts in for cinema playback.
2. **Savoring-First Phrasing + Non-Metronomic Clause**: Align entries/peaks to musical phrasing from `beats.json`, letting continuous sensual motion breathe (`3.5–10s` savoring holds / inverse-drop) on `85–130 BPM` grooves while dialing up `0.5–1.8s` (1-bar) urgency on `>=135 BPM` builds/sprints. Never cut mid-climax just to serve a metronome.
3. **Outfit Mini-Clusters vs Interweaving**: Default to zero adjacent same-`cam_id` cuts for high-energy interweaving. When one killer outfit genuinely yields distinct angles/scales on slow/mid grooves, set **`"cluster_continue": true`** on up to **3 consecutive cuts** from that `cam_id` — every internal cut MUST shift angle or `shot_scale` (e.g., `MACRO-POV` → `HERO-3Q` → `FOCAL-PUSH`; back-to-back exact same clip file is always blocked).
4. **Back-Loaded Heat Escalation + Breakdown Drop + Outro-Matched Ending**: Open strong (instant A-tier Act 1 hook, never lukewarm!), escalate `heat_tier 1/2 → 3` into Acts 2–3, drop into a quiet intimate close-up/slow-mo valley on the musical breakdown, and match the ending to the track (`4–10s` hypnotic release hold on slow outros vs sharp peak-pose hold on high-BPM pop endings) with smooth video + audio fade-out (`--fade-out 1.2`).
5. **Opt-In Multi-Panel Accents (`scripts/make_split_clip.py --panel-qa`)**: Pre-render rare (`<=8–10s`), `0px` borderless, `<=2`-stream split accents into uniform `WxH @ 59.94fps` MP4s (`stack2` portrait defaults to head-safe `--top-cy 0.28 --bottom-cy 0.28`; use `cy ~ 0.20–0.32` or wide `HERO-3Q` clips so eyes/forehead never clip; `triptych`/`side2` widescreen). **Mandatory**: always pass **`--panel-qa "$WORK/qa_split.jpg"`** and inspect via `read_file` BEFORE referencing the split in `cut_list.json`.

Example `cut_list.json`:
```json
{
  "audio_offset": 0.0,
  "fade_in": 0.0,
  "fade_out": 1.2,
  "cuts": [
    {
      "clip": "clips/cam1_01_poster_gaze.mp4",
      "cam_id": "cam1",
      "shot_scale": "MACRO-POV",
      "in_sec": 0.30,
      "dur_sec": 3.84,
      "label": "Bar 1-2 Frame-0 Iconic Hook"
    },
    {
      "clip": "clips/cam1_04_rear_curve.mp4",
      "cam_id": "cam1",
      "shot_scale": "HERO-3Q",
      "cluster_continue": true,
      "in_sec": 0.45,
      "dur_sec": 3.84,
      "label": "Bar 3-4 Outfit Cluster Curve Payoff"
    },
    {
      "clip": "clips/cam2_02_drop_whip.mp4",
      "cam_id": "cam2",
      "shot_scale": "BUST-CU",
      "in_sec": 0.20,
      "dur_sec": 1.92,
      "label": "Bar 5 Drop Contrast"
    }
  ]
}
```

#### B. Assemble Master Compilation
Run [`scripts/assemble_compilation.py`](./scripts/assemble_compilation.py) with **`--poster-out`** AND **`--cut-qa-out`**:
```bash
$PY "$COMP_SKILL/scripts/assemble_compilation.py" \
  "$WORK/cut_list.json" "$WORK/audio.m4a" "$WORK/final_compilation.mp4" \
  --width 1080 --height 1440 --fps 60000/1001 --crf 18 --maxrate 14M \
  --poster-out "$WORK/qa_frame0_poster.jpg" --cut-qa-out "$WORK/qa_cuts.jpg" --strict-qa
```
What `assemble_compilation.py` guarantees automatically:
- **Preflight validation**: Confirms clip existence, `in_sec + dur_sec <= clip_duration`, blocks accidental adjacent same-`cam_id` (allowing opt-in `<=3`-cut `"cluster_continue": true` mini-clusters), and blocks back-to-back exact same clip files unless `--allow-adjacent`.
- **Zero-drift exact-frame normalization**: Cumulative integer frame counts at `60000/1001` CFR, uniform `WxH`, `setsar=1`, `yuv420p`, `bt709`, default `fade_in=0.0`, `256k` AAC stereo audio, H.264 High `+faststart`.
- **Automatic Frame-0 Luma Guard, Cut-Boundary QA & Tightened Blackdetect**: Checks Frame-0 `(mean_luma, p95_luma)`, exports `--poster-out` JPEG, writes paginated **`--cut-qa-out`** Cut-Boundary & Split QA sheets (`IN +0.05s` & `MID 50%` frames of every split, `FOCAL-PUSH`, Cut #0, last cut, and sampled cuts with `y=10%` guides), and runs `blackdetect=d=0.015`.

#### C. Mandatory Final Visual QA (Frame-0 Poster + Cut-Boundary & Split QA Sheets)
Never deliver a compilation without visually inspecting **`$WORK/qa_frame0_poster.jpg`** AND **`$WORK/qa_cuts*.jpg`** with `read_file`:
1. **Frame-0 Poster (`qa_frame0_poster.jpg`)**: Bright, razor-sharp, open-eyed, unobstructed iconic money shot (passed Frame-0 luma guard; zero black/faded opening).
2. **Cut-Boundary & Split QA (`qa_cuts*.jpg`)**: Inspect every `IN +0.05s` and `MID 50%` pair — confirm zero sliced eyes/nose/mouth/chin at `y=10%`, zero clipped split heads, zero awkward entry trims, uniform 4K sharpness, zero cute/boring filler, clean outro hold + fade-out, and `Blackdetect QA: PASS`.
3. Clean up temporary probe/proxy/slice/scratch files after delivering the final `.mp4`.
