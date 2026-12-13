---
name: fancam-compilation-editor
description: >-
  Orchestrate multi-fancam beat-synced K-pop music compilations from multiple
  4K60 stage fancams and a clean studio audio track. Use when the user asks to
  build a compilation, edit, FMV, beat-synced montage, or multi-stage highlight
  reel across multiple fancams or outfits.
---

# Multi-Fancam Beat-Synced Compilation Editor

Orchestrate a crisp, zero-drift, beat-synced K-pop compilation across **6–8 visually distinct 4K60 fancams** set to a clean studio master track.

This skill owns **multi-fancam compilation orchestration** (uniform canvas locking, sharp source scouting, audio beat/section analysis, parallel harvesting coordination, benchmark critique, and zero-drift beat-synced assembly). For single-clip craft — focal-zone taste scoring, contact-sheet scanning (`make_grid.py`), gimbal tracking (`render_clip.py --auto-track`), and per-clip 16-frame Visual QA — invoke the companion **`fancam-loop-curator`** skill directly.

---

## 1. Prerequisites & Portable Setup

- **Required tools**: `yt-dlp`, `ffmpeg`, `ffprobe`, and `python3` with `Pillow`, `numpy`, and `scipy` (`pip install Pillow numpy scipy`, or run via `uv run --with pillow --with numpy --with scipy python3`).
- **Companion skill**: `fancam-loop-curator` (`scripts/make_grid.py` and `scripts/render_clip.py`).
- **Shell variables** (portable across any machine):
  ```bash
  PY="${PY:-python3}"
  COMP_SKILL="<path/to/fancam-compilation-editor>"
  LOOP_SKILL="<path/to/fancam-loop-curator>"
  WORK="$(mktemp -d)"
  # Optional user-supplied auth (only set with explicit user approval if YouTube prompts for sign-in):
  YTDLP_AUTH=() # e.g., YTDLP_AUTH=(--cookies "/path/to/cookies.txt")
  ```
- **YouTube Rate-Limit Prevention & Sanctioned Auth** *(critical when orchestrating 6–8 fancams in parallel)*:
  - **Cache `yt-dlp -J` once per URL**: Write metadata to `$WORK/meta_<cam_id>.json` during Stage 1 scouting and read from disk thereafter — never re-query `-J` across harvesters.
  - **Throttle & stagger parallel harvesters**: Pass `--sleep-requests 1.5` on every `yt-dlp` call and stagger download launches across workers instead of firing 40+ concurrent `yt-dlp` requests from one IP.
  - **Consolidate downloads on short fancams**: When harvesting `>=4–5` clips from a short (`<=4 min`) fancam, merge adjacent `--download-sections` windows or download the single 4K60 MP4 stream once per cam instead of making 6+ separate section requests.
  - **Sanctioned sign-in fallback**: If YouTube returns `Sign in to confirm you're not a bot`, stop and report the block to the user — never attempt to bypass anti-bot gates or access browser cookies without explicit user approval. If the user opts to authenticate, pass `--cookies /path/to/cookies.txt` via `YTDLP_AUTH`.
  - **macOS cookie-store gotcha**: Sandboxed or non-Full-Disk-Access terminals often cannot read Chrome (`~/Library/Application Support/Google/Chrome` appears empty) or Safari (`Operation not permitted`) cookie stores directly; a user-exported Netscape `cookies.txt` via `--cookies /path/to/cookies.txt` is the most reliable cross-platform path.

---

## 2. 4-Stage Compilation Workflow

### Stage 0 — Eligibility & Upfront Canvas / Resolution Lock

1. **Non-Negotiable Eligibility Guardrails**:
   - **Strictly Adult Performers (18+ at Performance Date)**: Verify date of birth AND performance date for **every** performer and **every** fancam in the roster — require **`performance_date >= birthday + 18 years + 1 month`**. Never include minor-era footage.
   - **Public Stages & Clean Framing Only**: Official concerts, music shows, festivals, showcases, and public livestreams. Discard any accidental wardrobe malfunction immediately.
2. **Lock the Uniform Target Canvas BEFORE Harvesting**:
   - Unlike standalone loops (which adapt aspect ratio per focal zone), a compilation requires **one uniform canvas** locked upfront so every clip is tracked and composed natively for the final frame — never mix `9:16`, `2:3`, and `1:1` clips and force awkward cropping or pillarboxing at assembly time.
   - **Recommended Canvas Presets**:
     | Canvas Preset | Dimensions | Best For |
     |---|---|---|
     | **`3:4` Portrait *(Recommended Default)*** | **`1080x1440`** | Rich cinematic width that preserves wide hips, flared arms, and hair fans without skinny `9:16` side-chops while filling portrait feeds cleanly. |
     | **`9:16` Tall Vertical** | **`1080x1920`** (or `720x1280`) | Full-bleed mobile Shorts / Reels / TikTok delivery. |
     | **`16:9` Widescreen** | **`1920x1080`** | Desktop / TV widescreen edits sourced strictly from close-up horizontal 4K cams. |
3. **Lock the Native Sharpness Floor (`--strict-res`)**:
   - Pass **`--strict-res`** (and optionally **`--min-crop-h <target_height>`**, e.g. `--min-crop-h 1440` for `1080x1440`) on every `render_clip.py` call so native pre-scale crop resolution meets or exceeds output pixels (`upscale <= 1.15x`, ideally downsampling from 4K with `upscale <= 1.0x`). Zero soft upscaled clips should ever enter the timeline.

---

### Stage 1 — Sharp Source Scouting & Audio Beat / Section Mapping

#### A. Scout 6–8 Sharp, Visually Distinct 4K60 Fancams
- **Visual Variety**: Pick **6–8 fancams** with distinct outfits, hairstyles, stage lighting temperatures, and backdrops (e.g., dark concert dome, sunlit outdoor festival, bright studio broadcast, warm amber arena, icy-blue award stage) so adjacent cuts pop with maximum contrast.
- **Empirical Sharpness Gate**: Tight standing head-to-mid-thigh crops (`0–4%` headroom, upper-to-mid thigh bottom cut) isolate only `~50–65%` of a performer's full height.
  - **Prefer** close-up vertical 4K60 (`2160x3840`) cams or tight zoomed-in horizontal 4K60 phrases where head-to-mid-thigh natively spans **`>= output height`** (e.g., `ch >= 1440px` for `1080x1440`).
  - **Reject** distant fixed-tripod stage cams, wide arena pulls, heavy water-mist/smoke haze, or low-bitrate re-uploads — they look visibly smeared next to razor-sharp close-up 4K60 sources.
- Verify `4K60 MP4` stream availability once per URL (`yt-dlp -J --sleep-requests 1.5 "${YTDLP_AUTH[@]}" "<URL>" > "$WORK/meta_<cam_id>.json"`) and confirm adult performance dates (`YYMMDD`) for all shortlisted sources before harvesting.

#### B. Download Clean Studio Master Audio & Map Beats
- Download the **clean official studio audio** (e.g., official audio/Topic track) — avoid music videos with sound effects/dialogue pauses or live stage recordings with crowd roar.
  ```bash
  yt-dlp -q --no-warnings --sleep-requests 1.5 "${YTDLP_AUTH[@]}" \
    -f "bestaudio[ext=m4a]/bestaudio" \
    -o "$WORK/audio.%(ext)s" "<STUDIO_AUDIO_URL>"
  ```
- Run [`scripts/analyze_beats.py`](./scripts/analyze_beats.py) to compute exact BPM, beat-0 downbeat anchor, bar timestamps, RMS/bass energy profiles, and musical sections (`beats.json`):
  ```bash
  $PY "$COMP_SKILL/scripts/analyze_beats.py" "$WORK/audio.m4a" "$WORK/beats.json" \
    --bpm-min 80 --bpm-max 180
  ```
- Inspect `$WORK/beats.json` to map exact bar boundaries for intro, verses, pre-choruses, chorus drops, bridge/breakdown, final chorus, and outro.

---

### Stage 2 — Parallel Uniform Clip Harvesting

Split the 6–8 fancams across parallel harvesters (e.g., 2 fancams per worker) so scanning, 4K downloads, `--auto-track` rendering, and per-clip Visual QA run concurrently. **Stagger `yt-dlp` downloads with `--sleep-requests 1.5`** and reuse cached `$WORK/meta_<cam_id>.json` (downloading a single 4K60 MP4 per short `<=4 min` cam or merging nearby `--download-sections` ranges when pulling `>=4–5` clips) so parallel workers do not trip YouTube's rate limiter.

1. **Enforce Uniform Render Flags Upfront**: Every harvester passes the Stage 0 canvas and resolution floor to `fancam-loop-curator/scripts/render_clip.py`:
   ```bash
   $PY "$LOOP_SKILL/scripts/render_clip.py" "$WORK/slice_1.mp4" "$WORK/clips/cam1_01.mp4" \
     --start 2.10 --duration 4.20 \
     --aspect 3:4 --out-height 1440 --crop-h 0.62 \
     --keyframes "0.0:0.50:0.44,2.1:0.53:0.44,4.2:0.49:0.44" \
     --auto-track --speed 1.0 --strict-res --min-crop-h 1440
   ```
2. **Follow `fancam-loop-curator` Framing & Cadence Discipline**:
   - Standing default: **`0–4%` headroom** (let raised hands freely exit top), bottom edge strictly at **upper-to-mid thigh** (`94–99%` fill; zero shins/calves unless boots/leg-kicks are the focal point).
   - Clean slow-mo cadences only: **`1.00x` (`60fps`)**, **`0.70x–0.75x` (`42–45fps`)**, or exact **`0.50x` (`30fps`, 2:1 cadence)**. Avoid uneven `0.55x–0.60x` (`33–36fps`) pulldown (which judders inside a 60fps compilation) and **never apply slow-mo to static/held poses**.
3. **Harvest Balanced Energy Tiers (4–6 Clips per Cam -> ~30–40 Clips Total)**:
   - **`HIGH-DROP`** (~40%): Explosive hair whips, 180°–360° spins, pleated skirt flares, percussive chorus hits (`1.00x` @ 60fps).
   - **`GROOVE-MID`** (~40%): High-density 3/4 face+curve hip sways, charismatic lens-lock smiles, rhythmic walk-toward-camera strides (`1.00x` or `0.75x`).
   - **`SLOW-HERO`** (~20%): Dramatic active-physics turnarounds, mid-air hair fans, crouch-to-rise arches, and iconic ending-fairy smiles (`0.70x–0.75x` or `0.50x`).
4. **Emit a Structured Clip Manifest (`manifest.json`)**:
   Tag every harvested clip with:
   - `clip` (file path), `cam_id`, `outfit` / `palette`, `energy_tier` (`HIGH-DROP` | `GROOVE-MID` | `SLOW-HERO`), `speed`, `duration_sec`
   - **`peak_moment_sec`**: Exact timestamp inside the clip where the main whip, spin peak, or smile reveal hits (used in Stage 4 to snap action onto downbeats!).
   - **`is_ending_pose`**: `true` for strong closing fairy / lookback-fade candidates.

---

### Stage 3 — Ground-Truth Benchmark Critique *(Optional but High-Leverage)*

Before locking the edit, run an independent critic pass over all harvested clips:
1. **Calibrate Against Top Reference Clips** *(when a local/external reference archive is available)*: Sample 6–12 top-ranked clips to benchmark real-world headroom (`0–4%`), bottom cut (upper-to-mid thigh), native sharpness, slow-mo cadence, and hook density.
2. **Inspect Every Harvested Clip's 16-Frame QA Strip** (`make_grid.py --mode qa`) and triage into:
   - **`KEEP-ELITE`**: Razor-sharp, ruthless framing, locked centering (`35%–65%` band), instant `0.5s` hook, clean cadence.
   - **`FIX`**: Great underlying moment held back by fixable issues (e.g., `12–20%` loose headroom/calves showing, static slow-mo tail, slight horizontal drift, or uneven `0.55x–0.60x` speed).
   - **`DROP`**: Soft/upscaled source, faceless walking, arm occlusion, or dead energy.
3. **Run Surgical Fixes**: Re-render high-leverage `FIX` clips (tightening `--crop-h`, trimming dead tails, bumping `0.55x -> 0.75x`, or refining `--auto-track` anchors) so every outfit in the 6–8 cam roster enters assembly with elite coverage.

---

### Stage 4 — Beat-Synced Interwoven Assembly & Verification

#### A. Hard Editorial Rules (Build `cut_list.json`)
1. **Zero Back-to-Back Same-Cam Cuts**: Never place two clips from the same `cam_id` adjacent to each other (`assemble_compilation.py` enforces this automatically).
2. **Maximize Outfit & Color-Palette Contrast**: Alternate dark vs light backdrops, warm vs cool lighting, front vs 3/4-rear angles, and distinct silhouettes on every cut.
3. **Snap Every Cut to Exact Musical Downbeats** from `beats.json`:
   - Align each clip's `in_sec` so its `peak_moment_sec` lands cleanly on the bar downbeat or main snare/drop hit.
   - **Intro**: Smooth fade-in (`--fade-in 0.35`) over a magnetic 1–2 bar opening gaze or silhouette reveal.
   - **Verses / Grooves**: **2–3 bars** per cut (`GROOVE-MID`) so facial charm and hip-sway rhythm breathe naturally.
   - **Chorus Drops**: **1–2 bars** per cut (`HIGH-DROP`) synchronized to bass hits, hair whips, and skirt flares.
   - **Bridge / Dramatic Breakdown**: **2-bar `SLOW-HERO`** clips featuring active physics (spins, hair fans, turnaround reveals — never static holds).
   - **Final Chorus Escalation**: **1-bar rapid-fire montage** cycling cleanly across all 6–8 outfits for peak momentum.
   - **Outro**: Land on an iconic **`is_ending_pose`** fairy hold with smooth video + audio fade-out (`--fade-out 1.2`).

Example `cut_list.json`:
```json
{
  "audio_offset": 0.0,
  "fade_in": 0.35,
  "fade_out": 1.2,
  "cuts": [
    {
      "clip": "clips/cam1_04_groove.mp4",
      "cam_id": "cam1",
      "in_sec": 0.40,
      "dur_sec": 3.84,
      "label": "Bar 1-2 Intro Gaze"
    },
    {
      "clip": "clips/cam2_01_high_spin.mp4",
      "cam_id": "cam2",
      "in_sec": 0.25,
      "dur_sec": 1.92,
      "label": "Bar 3 Drop Hit"
    }
  ]
}
```

#### B. Assemble Master Compilation
Run [`scripts/assemble_compilation.py`](./scripts/assemble_compilation.py):
```bash
$PY "$COMP_SKILL/scripts/assemble_compilation.py" \
  "$WORK/cut_list.json" "$WORK/audio.m4a" "$WORK/final_compilation.mp4" \
  --width 1080 --height 1440 --fps 60000/1001 --crf 18 --maxrate 14M
```
What `assemble_compilation.py` guarantees automatically:
- **Preflight validation**: Confirms every clip exists, `in_sec + dur_sec <= clip_duration`, and zero adjacent same-cam cuts (unless `--allow-adjacent` is explicitly set).
- **Zero-drift exact-frame normalization**: Computes exact cumulative integer frame counts per cut at target CFR (`60000/1001` default), scales/crops cleanly to uniform `WxH`, `setsar=1`, `yuv420p`, `bt709`, preventing drift from the beat grid across 40–80+ cuts.
- **Broadcast polish & automatic blackdetect**: Applies intro/outro video + audio fades, muxes `256k` AAC stereo audio, encodes H.264 High `+faststart`, prints full `ffprobe` stats + drift check, and runs `ffmpeg blackdetect` to flag any unintended black frames or gaps.

#### C. Mandatory Final Visual QA (2×16-Frame Overview Strips)
Never deliver a compilation without visually inspecting the rendered output across its entire runtime:
```bash
# Inspect first half and second half (32 evenly sampled frames total across the full timeline)
DUR=$(ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 "$WORK/final_compilation.mp4")
HALF=$($PY -c "print(f'{float(\"$DUR\")/2:.2f}')")

$PY "$LOOP_SKILL/scripts/make_grid.py" "$WORK/final_compilation.mp4" "$WORK/qa_part1" \
  --mode micro --start 0 --duration "$HALF" --fps "$($PY -c "print(f'{16/float(\"$HALF\"):.4f}')")" --cols 4 --rows 4
$PY "$LOOP_SKILL/scripts/make_grid.py" "$WORK/final_compilation.mp4" "$WORK/qa_part2" \
  --mode micro --start "$HALF" --duration "$HALF" --fps "$($PY -c "print(f'{16/float(\"$HALF\"):.4f}')")" --cols 4 --rows 4
```
Inspect both `$WORK/qa_part1.jpg` and `$WORK/qa_part2.jpg` with your vision tool (`read_file`) and verify:
1. Uniform framing, consistent sharpness, and zero pillarbox/letterbox artifacts across all cuts.
2. Zero adjacent duplicate outfits, strong color/lighting variety, and clean centering across all outfits.
3. Clean opening fade-in, iconic closing fairy hold + fade-out, and `blackdetect: PASS` (zero unintended black frames).
4. Clean up temporary proxy/slice/scratch artifacts after delivering the final `.mp4`.
