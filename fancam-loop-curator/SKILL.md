---
name: fancam-loop-curator
description: >-
  Turn 4K K-pop stage fancams, MVs, dance practices, editorial shoots, or public
  artist livestreams (YouTube/local 4K60 horizontal or vertical) into sensual,
  alluring, tightly cropped, smoothly tracked, slowed-down or 60fps looping
  MP4/GIF clip sets. Use when the user asks to clip, crop, slow-mo, curate, or
  make GIFs/loops from a K-pop fancam or performance video.
---

# K-Pop 4K Fancam GIF / MP4 Clipping Skill

Turn any 4K K-pop stage fancam into a curated set of **0–5 peak-only, razor-sharp, sexually charged, smoothly tracked looping silent MP4s** (plus optional GIF/WebP) — zero per-cam quotas and zero filler.

For the full 100-point scoring rubric, optical sharpness gates (`FSNR`/`FFT_D`/`MSR`), focal-zone framing specs, and within-set Winner-vs-Loser case studies, read [taste_rubric.md](./references/taste_rubric.md).

---

## 1. Non-Negotiable Guardrails (Check BEFORE Downloading)

1. **Strictly Adult Performers (18+ at Performance Date)**: Verify the idol's date of birth AND the performance/recording date — require **`performance_date >= birthday + 18 years + 1 month`** (not just current age). Never clip minor-era footage.
2. **Public Official & Editorial Sources Only (Non-Nude)**: Official concerts, summer/outdoor festivals, music shows, MVs, dance practices, editorial/commercial shoots, red carpets, and public artist livestreams. Strictly non-nude.
3. **Zero Accidental Wardrobe Malfunctions**: Standard dance safety shorts under mini-skirts/shorts are normal stagewear, but immediately discard any accidental strap break, nip-slip, exposed intimate area, or exploitative upskirt trap.

---

## 2. Core Taste Synthesis (Ensemble Consensus)

### Focal-Zone Hierarchy (What Actually Drives Upvotes & Replays)
1. **Butt / Hips / Thighs / Back-View Curves (#1 Primary Hook — 39%)**: Arched side-profile glutes, tight denim/leather/booty shorts, pleated mini-skirt flares, bend-over sways, and 180° turns. **Viral Gold Standard — Simultaneous Face + Curve Density**: The highest-performing framing captures a **3/4 front-rear or rear-3/4 angle** where a direct lens-lock smile/over-the-shoulder lookback and arched lower-back/hip/glute silhouette coexist in one tight frame (shorts/skirt hemline anchored around **`65–82%` from top**). **Mandatory rule**: Pair rear views with active curve physics (sway/arch/skirt flare) OR a lookback / turnaround face reveal — faceless stage-walking flops.
2. **Face, Gaze & Micro-Expressions (#1 Force Multiplier — 78% Presence)**: Over-the-shoulder smirks, half-lidded "bedroom eyes", chin-down upward stares, parted lips, tongue-flicks/winks, and sudden shifts from coy/unaware into a radiant direct lens-lock smile. Multiplies every physical hook.
3. **Chest / Cleavage / Décolletage & Bounce**: Slightly elevated angles onto corsets/off-shoulder/halter tops, forward dips rising up, 60fps vertical/lateral bounce physics, arm-raises pulling bustiers taut, and hair-flip neckline reveals. Static cleavage with zero motion fails.
4. **Arms-Up / Underarms ("Pits") / Midriff / Waist**: Both-elbows-up hair-tying under clean light, V-arm choreo raises, hands-behind-head hourglass hip sways, and deep S-curve back-arches exposing bare waist/ribs/navel.
5. **Outfit Texture, Floorwork & Hair/Fabric Physics**: Glossy leather, velvet/sequin micro-minis, thigh-high boots, reclining arched floorwork, chiaroscuro rim-lighting, and **peak kinetic hang-time** (hair fanning horizontally mid-spin, flared skirts billowing, coats trailing).

### Frame-0 Poster Rule & 0.5-Second Scroll-Stopper Test
Discord, Telegram, and HTML5 embeds freeze on **Frame 0 (`t=0.00s`)** as the static preview thumbnail. While `0.25–0.45s` pre-roll does not need to spoil the climax peak, a clip **only passes** if **Frame 0 (`t=0.00s`)** and Frames `F01–F03` (`0.0–0.5s`) immediately deliver **ALL THREE**:
- **Bright, Crisp, Unobstructed Frame-0 Poster**: Frame 0 (`t=0.00s`) MUST be well-lit, razor-sharp, open-eyed/clean-silhouette, and completely clear of crossing forearms, hair blobs, mic packs, or backup dancers (never black, blurred, or mid-blink). `render_clip.py` checks Frame-0 luma automatically (warning if `mean_luma < 18 AND p95_luma < 50`) and supports `--poster-out "$WORK/qa_frame0_poster.jpg"` for Step 5 QA.
- **Motion In Flight OR Charged Eye Contact**: Action is already moving on Frame 1 (hair lifting, arch starting, stride mid-bounce) OR a locked-in sensual gaze promises an imminent beat.
- **Ruthless Subject Fill (`94–99%` Vertical Fill on Standing Clips)**: Zero wasted ceiling, shins, shoes, or landscape letterboxing.

### Strict Adult Sexual-Heat Floor & Zero-Quota Cherry-Picking
- **Zero Per-Cam Quotas**: NEVER force "4–5 clips per cam." A fancam contributes **`0–5` clips** based strictly on genuine adult sexual heat — if a source only yields 1 killer moment (or 0), stop there and never pad with filler.
- **Strict Sexual-Heat Floor**: Even the lowest usable tier (`heat_tier: 1`) MUST be a **Sultry / Seductive Tease** (bedroom gaze, parted lips, lip-bite, slow shoulder/collarbone caress, teasing arched silhouette — 100% sexually charged). **Explicitly BAN / 0-score** cute waving, polite smiling, stiff mic singing, aimless walking, and dark unreadable backlit silhouettes.

### Face-Anchored Shot Scales, Strict No-Slice Anatomy Rule & Headless Boundary
Standalone loops default strictly to **face-anchored scales** (`HERO-3Q`, `BUST-CU`, `MACRO-POV`) under the **No-Slice Anatomy Rule**:
- **NEVER slice through eyes, nose, mouth, or chin**: Keep full head + **`~10%` safe headroom** (crown cleanly below top edge so movement never clips forehead/eyes; **let raised hands and fingertips freely exit the top border** — never zoom out `20%` just to keep fingertips inside frame!).
- **`HERO-3Q` (Standing Default — Head-to-Mid-Thigh)**: Full head (`~10%` safe headroom) down to **upper-to-mid thigh** (at lowest, just above the knee — **never show shins, calves, or ankles** unless thigh-high boots or leg-kicks are explicitly the primary hook).
- **`BUST-CU` / `MACRO-POV` (Intimacy & Cleavage / Gaze Loops — `PASS` Optical-4K Only)**: `BUST-CU` frames full head + headroom to waist/corset; `MACRO-POV` frames eyes/lips/collarbone tightly with eyes along the **top `25–30%`** line. Reserve tight crops strictly for `PASS` (`FSNR >= 35`) sources.
- **Strict Headless Boundary**: Keep the narrow standalone rear-curve exception ONLY when active glute/thigh sway or skirt-flare fills **`>55%`** of frame (see `taste_rubric.md` §2A). **Ban disembodied/static headless torso or chest meat-crops standalone** — rare intentional headless waist/hip `FOCAL-PUSH` inserts belong strictly in `fancam-compilation-editor`, cut **strictly below the shoulders** (zero chin/mouth in top `15%` across all frames!) and ONLY from `PASS` (`FSNR >= 35`) sources.
- **Match aspect ratio to the focal zone** (`3:4` and `2:3` breathe noticeably better than skinny `9:16` for wide hips, flared arms, and S-curve framing):

| Shot Scale / Focal Zone | Target Aspect | Exact Crop Boundaries |
|---|---|---|
| **`HERO-3Q` (Standing 3/4, Back-view, Turns, S-curve)** | **`3:4`**, **`2:3`**, or **`9:16`** (`1:2` for pure rear curves) | Full head (`~10%` safe headroom; raised hands exit top) to **upper-to-mid thigh** (hemline at `~65–82%` Y). Show mid-calf ONLY when boots/leg-kicks are the explicit hook. |
| **`BUST-CU` / `MACRO-POV` (Gaze, Lips, Cleavage, Midriff)** | **`2:3`**, **`3:4`**, or **`4:5`** | Full head (`~10%` headroom; eyes at top `25–30%` for `MACRO-POV`, never slicing forehead/chin) to chest/waist or upper-thigh. **`PASS` (`FSNR >= 35`) sources ONLY.** |
| **Hair-tying pits / Both-arms-up / Floorwork** | **`1:1`** (or `4:5`) | Full head to mid-chest (arms-up) so **both raised elbows & clean underarms** sit inside frame without zooming out; tight crop around diagonal floorwork. |

### Timing, Duration Sweet Spots & Slow-Motion Taste Matrix
- **Beat-In (Pre-Roll)**: Start **`0.25–0.45s` BEFORE** the main impulse (coil, inhale, hair lift). Never open mid-blink or on `1.5s` of dead standing.
- **Beat-Out (Settlement)**: Hold **`0.35–0.60s` AFTER** the climax lands (let bounce settle, hair drop, smile register). **Never cut off a turn/reveal right on the peak.**
- **Duration Sweet Spots**:
  - **Snappy single-beat climax**: **`3.0–5.5s`** (typically `1.0x @ 60fps`).
  - **Hypnotic slow-mo / closed-arc combo** *(preferred default for dramatic turns)*: **`5.5–9.0s`** (from `3.5–5.5s` real-time source at `0.70x–0.75x` or `0.50x`, or `1.0x @ 60fps` for tight 3-act turnarounds around `6.5–8.0s`).
  - **Avoid `>9–10s` standalone bloat**: Do **NOT** inflate standalone loops to `10s+` (sustained `4–10s+` musical holds belong in `fancam-compilation-editor`). Split long chorus phrases into two tight `4.5–8.5s` peak loops instead of dumping uncut `14–20s` blocks.
- **Slow-Motion Taste Matrix** *(strictly from native 60fps source — ZERO Static Holds & ZERO 30→15fps Stutter!)*:
  - **Zero Static Holds & Zero 30→15fps Slow-Mo**: Never apply slow-mo to static/held poses (ending-fairy holds, lingering hands, walking away) AND **never slow-mo a 30fps source down to 15fps frame-duplicated stutter**. Reserve slow-mo strictly for **active physics from native 60fps** (spins, hair fans, skirt flares, body rolls, forward dips, bounce decay).
  - **`1.00x` real-time (`60fps`) WINS**: Rhythmic hip/chest bounce, 3/4 groove smiles, walk-toward-camera strides, playful winks, percussive hits, candid hair-tying.
  - **`0.70x–0.75x` clean gentle slow-mo (`42–45fps`) ELEVATES**: Continuous choreography phrases, turnarounds, and hair/skirt physics needing silkiness without killing groove or triggering uneven pulldown.
  - **`0.50x` exact 2:1 heavy slow-mo (`30fps`) ELEVATES**: Dramatic spins, crouch-to-rise reveals, intense skirt billows, wet hair tosses, and S-curve arches — clean exact 2:1 cadence on 60Hz displays and 60fps timelines.
  - **Avoid uneven `0.55x–0.60x` (`33–36fps`) pulldown** when `0.70x–0.75x` or exact `0.50x` works — awkward non-integer cadences cause visible frame-duplication judder on 60fps playback.
  - **Sluggishness floor**: **Never go `<0.40x`** — movement turns syrupy and exposes artifacts.

### Optical 4K Quality Gate & Source Resolution Floor (`probe_fancams.py`)
- **Bitrate does NOT measure optical sharpness**: Many high-bitrate broadcast/handheld "4K" cams are soft/hazy at 1:1, while crisp DSLR/mirrorless close-up fansite 4K60 cams hold razor-sharp pixel detail.
- **Wide-Probe → Hard-Gate BEFORE Downloading**: Run [`scripts/probe_fancams.py`](./scripts/probe_fancams.py) across candidate URLs (or `--local` cache files) to extract native-4K probe frames + `1:1 360px` zoom insets and score LED-wall-filtered optical metrics (`FSNR`, `FFT_D`, `MSR`, `P5`, `DCP10`, `DK%`, `SKN_Y`):
  - **`PASS` (`FSNR >= 35`, `FFT_D >= 0.040`, clean lighting)**: Approved for **ALL shots** including tight `BUST-CU`, `MACRO-POV`, and `FOCAL-PUSH`.
  - **`WARN` (`FSNR 20–35`, `FFT_D 0.025–0.040`, or hazy `P5 >= 38`)**: Strictly **`HERO-3Q` downscaled `>=1.6x` ONLY** — ban tight crops!
  - **`REJECT` (`<2160p`/`<50fps`, backlit `DK% >= 65%`, or soft `FSNR < 20` / `FFT_D < 0.025`)**: Discard immediately on sight from `triage_sheet.jpg` (also reject modest/cute outfits on sight).
- `scripts/render_clip.py` logs `Native crop: CWxCH -> Out: OWxOH` (enforce with `--strict-res` / `--min-crop-h`) AND runs automatic post-render `Optical QA: FSNR=... FFT_D=... MSR=...` (warns if soft; enforce with `--min-fsnr`).

### Top Anti-Patterns (Instant Rejection / Re-Crop)
- **Cute/boring/mood-neutral filler** (cute waving, polite smiling, stiff mic singing, aimless walking, mic/arm face occlusion `>25%`, dark backlit silhouettes) or zero-motion still-photo slideshows.
- **Anatomy slicing**: Slicing through eyes, nose, mouth, or chin at the top crop edge (or joint chops through knees/elbows/wrists).
- Uncropped `16:9` landscape, dark/blurred/mid-blink Frame 0 (`t=0.00s`), or loose full-body crops showing shins/calves/ankles or `>15%` dead ceiling.
- Tight crops (`BUST-CU`/`MACRO-POV`/`FOCAL-PUSH`) taken from `WARN`/`REJECT` soft sources or digital upscales (`upscale > 1.15x`).
- **30→15fps slow-mo stutter**, slow-mo on static holds, uneven `0.55x–0.60x` pulldown, foreground co-members/male dancers, watermarks/subtitles, or cutting before climax settles.

---

## 3. Prerequisites & Portable Setup

- **Required tools**: `yt-dlp`, `ffmpeg`, `ffprobe`, and `python3` with `Pillow`, `numpy`, and `scipy` (`pip install Pillow numpy scipy`, or `uv run --with pillow --with numpy --with scipy python3`).
- **Optional tools**: `gifsicle` / `gif2webp` (only for `--gif` / `--webp`); `opencv-python` + `mediapipe` (`pip install opencv-python mediapipe`) for optional AI face/pose tracking & eye-lock match-cuts via [`scripts/ai_track.py`](./scripts/ai_track.py) (model weights auto-cache to `~/.cache/fancam_models/`).
- **Portable across minimal `ffmpeg` builds** (no `drawtext`/`libwebp` required): [`scripts/probe_fancams.py`](./scripts/probe_fancams.py), [`scripts/make_grid.py`](./scripts/make_grid.py), and [`scripts/render_clip.py`](./scripts/render_clip.py) use `ffmpeg` + `Pillow`/`numpy`/`scipy`.
- **Shell variables**:
  ```bash
  PY="${PY:-python3 -B}"
  SKILL="<path/to/fancam-loop-curator>"
  WORK="$(mktemp -d)"
  # Optional user-supplied auth (only with explicit user approval if YouTube prompts for sign-in):
  YTDLP_AUTH=() # e.g., YTDLP_AUTH=(--cookies "/path/to/cookies.txt")
  ```
- **YouTube Rate-Limit Prevention & Sanctioned Auth**: Pre-filter candidates via lightweight `--flat-playlist` searches first so each anonymous batch probes **`<= 15–20` URLs** sequentially via `probe_fancams.py` (default `--workers 1 --stagger 3.5 --timestamps "45,105" --no-cookies` keeps daily anonymous runs well under IP risk thresholds), cache `yt-dlp -J` once per kept URL, always pass `--sleep-requests 2.5`, and merge adjacent `--download-sections` on short fancams. If YouTube returns `Sign in to confirm you're not a bot`, stop and ask the user whether to wait for IP cooldown or supply a signed-in Netscape `cookies.txt` (containing `LOGIN_INFO`) via `--cookies /path/to/cookies.txt` (macOS sandboxed terminals often cannot read browser cookie stores directly).

---

## 4. Concrete 6-Step Execution Pipeline

### Step 0 — Eligibility & Fast 4K Optical Probe Gate (`probe_fancams.py`)
1. Confirm performer adult status (`performance_date >= birthday + 18y1m`, often `YYMMDD` in K-pop titles) and public stage context. **Abort immediately if underage or uncertain.**
2. **Wide-Probe → Hard-Gate BEFORE downloading full videos**: Probe candidate URLs (or audit existing local files with `--local`) in seconds with zero full-video bloat:
```bash
$PY "$SKILL/scripts/probe_fancams.py" --urls-file "$WORK/candidates.txt" \
  --out-dir "$WORK/probe" --workers 1 --stagger 3.5
# Defaults to 2 polite YouTube frames (45s,105s) + 3.5-6.0s jitter (keep anonymous batches <=15-20 URLs).
# Or audit local cache files directly (auto 3 frames at 25%/50%/75%):
# $PY "$SKILL/scripts/probe_fancams.py" --local "$WORK"/sources/*.mp4 --out-dir "$WORK/probe"
```
Inspect `$WORK/probe/triage_sheet.jpg` (`read_file`): reject `REJECT` (soft/hazy/backlit) and modest/cute outfits on sight; keep `PASS` DSLR/mirrorless close-up 4K60 cams for all scales, and restrict `WARN` cams strictly to `HERO-3Q` downscaled `>=1.6x`.

### Step 1 — Fast 480p Proxy Download (`~2–3s`) & Coarse Contact Sheet
For shortlisted `PASS`/`WARN` sources only, grab a tiny 480p proxy and build a timestamped `0.5 fps` contact sheet:
```bash
yt-dlp -q --no-warnings --sleep-requests 1.5 "${YTDLP_AUTH[@]}" \
  -f "bestvideo[height<=854][width<=854][ext=mp4]/bestvideo[height<=854][width<=854]" \
  -o "$WORK/proxy_480p.mp4" "<YOUTUBE_4K_URL>"

$PY "$SKILL/scripts/make_grid.py" "$WORK/proxy_480p.mp4" "$WORK/coarse" --mode coarse
```
Inspect `$WORK/coarse*.jpg` with `read_file` to scan the entire performance.

### Step 2 — Peak-Only Triage (`>=75/100`, Zero Quotas) & Dense 4fps Micro-Grids
Score promising `3.5–9.0s` moments against the **100-Point Scoring Checklist** in [taste_rubric.md](./references/taste_rubric.md). Pick **`0–5` genuinely hot `>=75/100` moments** (zero quota — never pad with cute waving, polite smiles, or mic-singing filler). Render `4 fps` micro-grids with `--guides` (`0.1` ruler ticks):
```bash
$PY "$SKILL/scripts/make_grid.py" "$WORK/proxy_480p.mp4" "$WORK/micro_1" \
  --mode micro --start 136 --duration 9 --guides
```
Lock: (1) Beat-In / Beat-Out (`±0.25s`), (2) focal-zone aspect & `--crop-h` respecting the No-Slice Anatomy Rule (`~10%` safe headroom), and (3) anchor keyframe(s) `t_rel:cx:cy` for `--auto-track` (1 seed for solo; 2–3 sparse seeds on crowded stages).

### Step 3 — Fast Section-Only 4K60 MP4 Slice Download (`~5–7s`, `~30 MB`)
```bash
yt-dlp -q --no-warnings --sleep-requests 1.5 "${YTDLP_AUTH[@]}" \
  -f "bestvideo[protocol=m3u8_native][ext=mp4][fps>=50]/bestvideo[ext=mp4][fps>=50]/bestvideo[ext=mp4]" \
  --download-sections "*02:16-02:25" \
  -o "$WORK/slice_1.mp4" "<YOUTUBE_4K_URL>"
```
- Require `[ext=mp4]` (WebM fails range seeks); never pass `--force-keyframes-at-cuts`; consolidate ranges if pulling `>=4` clips from one short cam.

### Step 4 — Smooth Gimbal Tracking, Optical QA & Polish Render
Run [`scripts/render_clip.py`](./scripts/render_clip.py) with **`--auto-track`** (default for all moving subjects and `16:9` cams):
```bash
$PY "$SKILL/scripts/render_clip.py" "$WORK/slice_1.mp4" "$WORK/out/clip_01.mp4" \
  --start 2.40 --duration 4.10 --aspect 3:4 --crop-h 0.72 \
  --keyframes "0.0:0.49:0.46,2.0:0.54:0.46,4.1:0.48:0.46" \
  --auto-track --speed 0.75 --quality 720p --strict-res --min-fsnr 20 \
  --poster-out "$WORK/qa_frame0_poster.jpg"
```
- `--auto-track` uses bidirectional ZNCC + torso refinement + zero-phase Gaussian smoothing (`--track-smooth 0.30`; add `--track-lock-y` or `--track-debug` as needed).
- **Optional AI Keypoint Tracking & Eye-Lock ([`scripts/ai_track.py`](./scripts/ai_track.py))**: On fast choreography, crowded multi-member stages, or pixel-exact match-cut shots, run MediaPipe face+pose tracking with Hungarian multi-person lock (auto-falls back to OpenCV Haar if offline):
  ```bash
  # Generate ready-to-paste smoothed --keyframes anchors (targets: face|upper|torso|hips):
  $PY "$SKILL/scripts/ai_track.py" --mode anchors --in "$WORK/slice_1.mp4" \
    --start 2.40 --dur 4.10 --seed 0.50,0.40 --target upper --out-json "$WORK/track.json"

  # Or render a sub-pixel eye-locked clip (pins eyes dead-on 0.50,0.34 across cuts & motion):
  # For multi-shot eye-lock match-cut runs, use IDENTICAL --target-eye & --eye-scale (e.g. 0.215) + --lock-roll --border-mode cover across every clip!
  $PY "$SKILL/scripts/ai_track.py" --mode eye-lock --in "$WORK/slice_1.mp4" \
    --start 2.40 --dur 4.10 --seed 0.50,0.35 --target-eye 0.50,0.34 --eye-scale 0.215 \
    --lock-roll --border-mode cover --width 1080 --height 1920 \
    --out "$WORK/out/eyelock_01.mp4" --qa-out "$WORK/qa_eyelock.jpg"
  ```
- **Watermark-Free Vertical FanCam Cropping**: On native vertical `2160x3840` broadcast fancams with top-right & bottom-left channel logos, `--crop-h 0.78 --track-lock-y` (`cy≈0.48`) yields a razor-sharp `1684x2994 -> 1080x1920` downscale with 100% zero watermarks; on horizontal `3840x2160` FaceCams with a top-left corner pill, full-height `9:16` crops (`cx >= 0.30`) eliminate it with zero zoom loss.
- `render_clip.py` enforces `--strict-res` / `--min-crop-h`, checks Frame-0 luma automatically, and prints **`Optical QA: FSNR=... FFT_D=... MSR=...`** (warns if `FSNR < 20` or `FFT_D < 0.025`; exits non-zero if `--min-fsnr` is violated).
- Quality presets: `720p` (default, CRF 18, `maxrate 10M`), `1080p` (CRF 19, `maxrate 12M`), `480p` (compact). Clean slow-mo cadences only: `1.00x`, `0.70x–0.75x`, or exact `0.50x` (avoid `--minterpolate` except clean dark bokeh). Silent MP4 default; `--gif`/`--webp` only on request.

### Step 5 — Mandatory High-Res Visual QA Gate (`--mode qa-hq`)
**Never deliver a clip without inspecting its high-res QA sheet.** Run `--mode qa-hq` (6 crisp `480px` frames at `0/16/36/56/76/96%` + **1:1 native-pixel `360×360` subject zoom panel** + dashed `y=10%` top head-slice guide + `35%/50%/65%` centering ticks + `FSNR`/`FFT_D`/`MSR` banner; `--mode qa` remains available for 16-frame cadence checks):
```bash
$PY "$SKILL/scripts/make_grid.py" "$WORK/out/clip_01.mp4" "$WORK/qa_hq_01" --mode qa-hq
```
Inspect `$WORK/qa_frame0_poster.jpg` AND `$WORK/qa_hq_01.jpg` with `read_file` and verify every gate:
1. **1:1 Optical Sharpness (`1:1 NATIVE 360px` panel & banner)**: Razor-sharp skin/hair/outfit texture at 1:1 (zero digital mush, haze, or compression smear).
2. **No-Slice Anatomy & Centering (`y=10%` dashed guide & `35%/50%/65%` ticks)**: Zero sliced eyes, nose, mouth, or chin across all 6 frames; torso centered inside `35%–65%`; bottom edge at upper-to-mid thigh (no shins/calves unless boots are the hook).
3. **Frame-0 Poster & Sexual-Heat Gate**: Bright, sharp, unobstructed Frame 0; genuine adult sexual allure (zero cute/polite/stiff filler, zero foreground dancers, zero watermarks, clean climax settlement).
4. **If any defect appears**: Re-seed `--keyframes`, adjust `--crop-h`, trim `--start`/`--duration`, or drop the clip — then re-render and re-QA until spotless.

### Step 6 — Clean Up Temporary Files
Move verified final outputs to the requested folder, then delete temporary proxies, slices, probe frames, and scratch QA images:
```bash
rm -rf "$WORK/probe" "$WORK/proxy_480p.mp4" "$WORK"/slice_*.mp4 "$WORK"/coarse*.jpg "$WORK"/micro_*.jpg "$WORK"/qa_*.jpg
```
