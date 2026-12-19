---
name: kpop-tiktok-editor
description: >-
  Create 100% SFW, wholesome, high-energy vertical K-pop TikTok, Reels, and
  Shorts edits (pure 1.0x real-time, zero slow-mo) featuring whole groups,
  units, duos, or solo performers across MVs, Studio Choom, Relay Dances,
  music shows, festivals, and editorial concept stills. Use when the user asks
  for a wholesome, SFW, cute/hype, group-wide, or TikTok/Reels-style vertical
  K-pop edit (for adult sensual/alluring slow-mo or 16:9 anatomical-zoom edits,
  use `fancam-compilation-editor` instead).
---

# Wholesome Vertical K-Pop TikTok / Reels Editor

Orchestrate crisp, high-energy, **100% SFW** vertical K-pop edits (**`9:16` `1080x1920`** default for TikTok/Reels/Shorts, or **`3:4` `1080x1440`** for portrait feeds) at **strictly `1.0x` real-time (`59.94 fps`) — ZERO slow-mo!**

This skill reuses the shared media engines in sibling skills **`fancam-loop-curator`** (`probe_fancams.py`, `make_grid.py`, `render_clip.py`, optional `ai_track.py`) and **`fancam-compilation-editor`** (`analyze_beats.py`, `sync_choreo.py`, `make_photo_burst.py`, `make_split_clip.py`, `assemble_compilation.py`, plus optional `mix_audio_fx.py`, `gpu_compositor.py`, and `roto_fx.py`) with **zero code duplication**, while enforcing a completely separate, contamination-free **Wholesome / Whole-Group / Zero-Slow-Mo Editorial Doctrine** detailed in [tiktok_taste.md](./references/tiktok_taste.md).

---

## 1. Core Non-Negotiable Rules (Zero Taste Bleed)

1. **100% SFW & Wholesome Scope**: Celebrate charisma, stage presence, crisp synchronized choreography, radiant smiles, winks, funny/playful Relay Dance energy, cinematic MVs, and group chemistry. **Strictly ban** anatomical fetish zooms, headless body `FOCAL-PUSH` crops, and `16:9` `twin_zoom` body-part splits.
2. **Whole-Group Friendly**: Seamlessly support full groups (4–9+ members), subunits, duos, or solos — including clean full-group choreography formations, member-by-member verse rotations, and singing-member lip-sync cuts.
3. **Strict `1.0x` Real-Time Law (ZERO Slow-Mo)**:
   - **Never use `--speed 0.50`, `--speed 0.75`, or `"velocity_ramp"`!** Every clip plays at native **`1.0x` real-time** so choreography stays crisp, snappy, and locked to the beat.
   - Because slow-mo is disabled, ultra-sharp **`4K30` (`29.97fps`)** broadcast/Studio Choom/Relay Dance/FaceCam sources AND **`4K24` (`23.976fps`)** official MVs mix cleanly at `1.0x` alongside `4K60` fancams!
4. **Native Vertical Canvas**:
   - **`9:16` (`1080x1920 @ 59.94 fps`)** *(default for TikTok / Reels / Shorts)* — OR **`3:4` (`1080x1440 @ 59.94 fps`)** when the user prefers a wider portrait frame for group choreography or Discord embeds.
   - Enforce **`--strict-res`** (`upscale <= 1.15x`) on every rendered clip — never stretch distant wide stadium specks into soft pixels.
5. **High-Concentration Native Runtime (`35–50s` Sweet Spot OR Full Song)**:
   - **Short-form TikTok/Reels sweet spot (DEFAULT — Quality Over Quantity)**: **`35–50s`** of pure concentrated hype with zero redundant second-chorus repetition! Use exact beat-locked `8 ms` audio crossfades to splice seamlessly (e.g., Cold Open Hook → Pre-Chorus Countdown → Single Explosive Chorus → direct splice into Stomp Drum Break / Final Dance Break → Official Logo Outro).
   - Full-song showcases (`2:30–3:30`) are reserved for when the user explicitly requests a full-track group rotation.

---

## 2. Prerequisites & Portable Setup

- **Required tools**: `yt-dlp`, `ffmpeg`, `ffprobe`, and `python3` with `Pillow`, `numpy`, and `scipy` (covers the core pipeline + pro SFX mastering via `mix_audio_fx.py`).
- **Optional Viral VFX / AI packages** *(100% opt-in)*: `pip install av moderngl` (real-time GPU shader VFX via `gpu_compositor.py`), `pip install opencv-python mediapipe` (sub-pixel eye-lock match-cuts via `ai_track.py`), `pip install opencv-python onnxruntime` (AI portrait rotoscoping via `roto_fx.py`, weights auto-cached in `~/.cache/fancam_models/`).
- **Shared sibling scripts** (no script duplication — point directly to sibling folders):
  ```bash
  PY="${PY:-python3 -B}"
  TIKTOK_SKILL="<path/to/kpop-tiktok-editor>"
  LOOP_SKILL="<path/to/fancam-loop-curator>"
  COMP_SKILL="<path/to/fancam-compilation-editor>"
  WORK="$(mktemp -d)"
  YTDLP_AUTH=() # default: --no-cookies; only pass --cookies if user explicitly provides signed-in cookies.txt
  ```
- **Polite YouTube Scouting**: Pre-filter candidates via `--flat-playlist`, probe `<= 15–20` URLs sequentially via `probe_fancams.py` (`--workers 1 --stagger 3.5 --timestamps "45,105" --no-cookies`), download winning sources sequentially with `--sleep-requests 2.5`, and generate 480p scan proxies locally via `ffmpeg`.

---

## 3. Concrete 5-Stage Production Pipeline

### Stage 1 — Song Map, Source Scouting & Millisecond Choreo Sync
1. **Clean Studio Audio & Beat Grid**: Download the official studio track (or trim a tight `30–60s` hook window cleanly at exact bar boundaries with `ffmpeg`), then map beats/bars/drops:
   ```bash
   $PY "$COMP_SKILL/scripts/analyze_beats.py" "$WORK/song_audio.m4a" --out "$WORK/song_beats.json"
   ```
2. **Prioritize High-Gloss SFW Sources**:
   - **Official 4K MVs & Performance Videos** (cinematic lighting, extreme charisma close-ups, group formations).
   - **Studio Choom 4K60 & Unfiltered Cams** (razor-sharp studio lighting + exact song audio for choreo sync).
   - **M2 Relay Dance (`릴레이댄스`) 4K** (playful, close-up vertical framing & member rotations!).
   - **Music Show FaceCams / Stage Cams & University Festivals** (bright lighting, live crowd energy).
   - **Optional Official Concept/Editorial Stills (`>= 1000px`, zero watermarks)** for `1-1-2` intro bursts or 1-beat ghost-notes.
3. **Optical Probe Gate (`probe_fancams.py`)**:
   - Because `1.0x` real-time accepts sharp `4K24` MVs and `4K30` Studio Choom/Relay/FaceCams alongside `4K60`, pass `--min-fps 23` when including MVs/FaceCams:
   ```bash
   $PY "$LOOP_SKILL/scripts/probe_fancams.py" --urls-file "$WORK/candidates.txt" \
     --out-dir "$WORK/probe" --workers 1 --stagger 3.5 --min-height 2160 --min-fps 23
   ```
   - Inspect `$WORK/probe/triage_sheet*.jpg` (`read_file`): reject soft/hazy/backlit/distant-speck cams BEFORE downloading full videos.
4. **Millisecond Song-to-Choreo Sync (`sync_choreo.py`)**:
   - Download winning same-song sources **with audio** (`bestvideo[height>=1900][ext=mp4]+bestaudio[ext=m4a]`), then run:
   ```bash
   $PY "$COMP_SKILL/scripts/sync_choreo.py" --studio "$WORK/song_audio.m4a" \
     --fancams cam1="$WORK/sources/cam1.mp4" cam2="$WORK/sources/cam2.mp4" \
     --out "$WORK/choreo_sync_map.json"
   ```
   - Every matched stage/MV/Studio Choom/Relay Dance (`resid_ms < 20ms`) can now **match-cut mid-choreo across outfits, eras, and group members** on the exact chorus & dance break!

### Stage 2 — Pre-Edit Plan (Group Balance, Member-Part Alignment & Pacing)
Before cutting clips, write a quick blueprint:
- **Canvas & Runtime**: `9:16` (`1080x1920`) or `3:4` (`1080x1440`); short-form hook (`25–55s`) or full song.
- **Member Screen-Time & Killing-Part Sync**: For group edits, give every member clean showcase moments and **align each member's actual vocal/rap/killing-part lines** to clips of *that* member lip-syncing/performing!
- **Pacing Blueprint (`1.0x` Real-Time Only)**:
  - **Scroll-Stopping Hook / Optional Fakeout (`0–5s`)**: Instant bright Frame-0 (`fade_in=0.0`) — either a `1-1-2` concept burst OR a viral **Cute-to-Savage Whiplash Fakeout** (`~1.5s` sweet bright smile/heart over warm chords → DJ `scratch` + glare snap → 3 rapid 6-frame glitch flashes on metallic `tick`s → `100–120 ms` dead-silence vacuum → nuclear 808 drop into quarter-note `0.45–0.50s` syllable-locked hammer cuts!).
  - **Pre-Chorus & Countdown**: Underwater LPF `muffle` (`~500 Hz`) + dark **tonal `riser`** (zero noise swish) + `1-beat` countdown cuts with metallic `tick`s → **`85–100 ms` `silence` vacuum** right before the drop!
  - **Chorus & Dance Break**: Millisecond **choreo-synced outfit & member match-cuts** using dynamic **`2-2-1-1-2` heavy-beat rhythm** (`2b – 2b – 1b – 1b – 2b SLAM`, never uniform flat `2s` blocks!), accented with stacked GPU drop hits (`DOUBLE flash + zoom_in + DOUBLE S_Shake:heavy + chroma`) and a pixel-exact **AI Eye-Lock** rapid match-cut run (kept pure hard-cut!).
  - **Outro (`2–4s`)**: Iconic ending-fairy wink / climax hit dissolving smoothly into the **official 4K group/era logo end-card** (harvested cleanly from the MV/Performance Video with gentle `0.96→1.05x` zoom + velvety GPU Deep Glow) fading cleanly out with a dark hall `reverb_hit` decay.

### Stage 3 — Offline `1.0x` Clip & Choreo-Plate Extraction (`qa-hq`)
- Render all clips strictly at **`--speed 1.0`** with `--aspect 9:16 --out-height 1920` (or `3:4` / `1440`), `--auto-track --strict-res --min-fsnr 22 --crf 18 --maxrate 14M`:
  - **Choreo Plates**: Render continuous `1.0x` auto-tracked plates over Chorus 1 / Chorus 2 / Dance Break windows using exact `sync_choreo.py` offsets so Stage 4 can match-cut mid-move across stages & members!
  - **Solo / Killing-Part / Group Highlights**: Keep clean `~10%` headroom (`No-Slice Anatomy Rule`: never chop eyes, forehead, or chins!). For full-group formation shots in `9:16`/`3:4`, frame the center 2–4 performers cleanly or use clean tight MV/Studio Choom framing (never distant blurry specks).
- **Optional Eye-Lock Match-Cuts (`ai_track.py --mode eye-lock`)**: For hypnotic chorus outfit/member swaps where eyes stay pinned dead-center (`~2–4 px` precision), pass the **EXACT SAME `--target-eye 0.50,0.34` AND IDENTICAL `--eye-scale` (e.g., `0.215`, matching the tightest 16:9 crop floor) + `--lock-roll --border-mode cover`** across every clip in the run so interocular width stays within `±2%`! Keep eye-lock cuts **pure hard-cuts** (no GPU zoom/whip blur on those cuts).
- **Watermark-Free 4K FanCam Cropping**: Native vertical `2160x3840` broadcast fancams with top-right/bottom-left logos crop 100% clean at `--crop-h 0.78 --track-lock-y` (`cy≈0.48`, still `0.64x` downscale!); horizontal `3840x2160` FaceCams with a top-left pill crop clean at full height (`--crop-h 1.0`, `cx >= 0.30`).
- Visually inspect clips via `make_grid.py --mode qa-hq` (`read_file`) to confirm sharp 1:1 focus and clean headroom.

### Stage 4 — Optional Mixed-Media, AI Roto & Sound Design (`1.0x` Real-Time Only)
- **`1-1-2` Concept-Still + Video Burst (`make_photo_burst.py --spec`)**: 2 crisp official concept stills (`~0.4–0.5s` each) sliding/whipping `133ms` pre-beat into `1.0x` moving stage/MV choreography.
- **Clean Duo/Group `stack2` Split (`make_split_clip.py --layout stack2 --top-cy 0.28 --bottom-cy 0.28 --panel-qa`)**: Opt-in peak accent (e.g., two members dancing in sync, or an anchored 1-beat member-roll drum fill via `--swap-panel bottom`). Keep BOTH panels clearly head-safe and face-anchored (no bobble-head stacking!).
- **AI Portrait Rotoscoping (`roto_fx.py`, always verify `--panel-qa`)**:
  ```bash
  # Bold glowing title/lyric text sliding BEHIND the performer's hair & shoulders:
  $PY "$COMP_SKILL/scripts/roto_fx.py" --mode text-behind --in "$WORK/clips/hook.mp4" \
    --text "SONG TITLE" --font-size 240 --text-y 0.38 --slide-in --glow \
    --panel-qa "$WORK/qa_roto_text.jpg" --out "$WORK/clips/hook_textbehind.mp4"
  # Also supports --mode clone-popout (luminous chorus-drop silhouette peel) and --mode fg-overlay (float over stack2)
  ```
- **Pro Sound Design (`mix_audio_fx.py`, run BEFORE Stage 5 assembly)**: Build massive drop contrast (`+8–10 dB` muffle-to-drop leap!) using underwater LPF `muffle` (`~500 Hz`) + warm dark **tonal `riser`** (`style: "tonal"`) + **`80–120 ms` `silence` vacuum pockets** right before nuclear drops + dynamic **`bass_boost`** (`+3 dB <=95 Hz`) + punchy `sub_drop`s, tucked `shutter`s, `scratch` / `tick` fakeout cues, and dark hall `reverb_hit`s — **avoiding plasticky `whoosh` swipe swishes** (`--auto-sfx` omits them by default):
  ```bash
  $PY "$COMP_SKILL/scripts/mix_audio_fx.py" --audio "$WORK/song_audio.m4a" \
    --manifest "$WORK/cut_list.json" --auto-sfx --fx-json "$WORK/audio_fx.json" \
    --out "$WORK/song_audio_fx.m4a"
  ```

### Stage 5 — Zero-Drift Assembly, Optional GPU VFX & Full Visual QA
```bash
$PY "$COMP_SKILL/scripts/assemble_compilation.py" \
  --manifest "$WORK/cut_list.json" \
  --audio "$WORK/song_audio_fx.m4a" \
  --output "$WORK/final_tiktok_9x16.mp4" \
  --width 1080 --height 1920 --fps 60000/1001 \
  --crf 18 --maxrate 14M --bufsize 28M \
  --grade glossy --fade-in 0.0 --fade-out 1.2 \
  --strict-qa \
  --poster-out "$WORK/qa_frame0_poster.jpg" \
  --cut-qa-out "$WORK/qa_cuts.jpg"

# Optional real-time GPU Shader VFX pass (Mirrored Motion Tile zoom/whip/spin + S_Shake + Deep Glow + grain):
$PY "$COMP_SKILL/scripts/gpu_compositor.py" --in "$WORK/final_tiktok_9x16.mp4" \
  --timeline "$WORK/cut_list.json" --glow 0.30 --grain 0.025 \
  --out "$WORK/final_tiktok_9x16_vfx.mp4"
```
**Mandatory Final Verification (`read_file`):**
1. **Frame-0 Poster (`qa_frame0_poster.jpg`)**: Bright, sharp, high-charisma smile/gaze/pose, unobstructed, `fade_in=0.0`.
2. **Zero Mid-Video Black Frames**: Confirm single-frame `blackdetect=d=0.001` reports zero unintended black frames (`type: "blackout"` omitted unless the song has a genuine silent audio dropout).
3. **Cut-Boundary & Timeline QA (`qa_cuts*.jpg` + `make_grid.py --mode qa`)**: Verify zero sliced heads, zero blurry/distant specks, crisp `1.0x` motion, clean group/member balance, and `0.0 ms` beat drift.
