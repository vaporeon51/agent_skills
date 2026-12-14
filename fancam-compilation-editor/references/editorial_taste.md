# High-Taste Multi-Fancam Compilation Editorial Rubric

*Abstract sensual taste framework for 18+ non-nude K-pop compilations — built on composable editorial dials, unfiltered adult-allure viewer psychology, canvas-native multi-panel geometry, and razor-sharp 60fps sensory luxury.*

---

## 1. Unfiltered Adult-Allure Viewer Psychology (8 Core Principles)

What genuinely holds attention, compounds tension/arousal, and drives repeat views (beyond sanitized film-school templates):

1. **Uninterrupted Motion Compounds Tension; Metronome Cutting Resets It**: Cutting away at `1.5s` right as a hip sway, floor-arch, cleavage lean, or bedroom-eyes gaze peaks breaks arousal. Letting peak motion breathe (`3.5–10s`) allows physical physics and visual fixation to compound.
2. **Anticipation, Withholding & Sudden Intimacy Drops ("Tease → Drop → Release")**: Arousal spikes hardest on **sudden proximity/energy contrast** — e.g., dropping out of bright high-BPM bounce straight into a quiet, dark, slow-mo high-angle cleavage lean + direct upward gaze during a breakdown, then snapping back into climax.
3. **Scale Contrast = Proximity Shock**: Locking an entire 3-minute compilation to one polite mid-thigh concert distance feels spectator-like. Oscillating between *inches-away POV gaze/lips* ("she is staring straight into you") and *sculptural body-curves / crisp 4K focal push-ins* creates a visceral intimacy-vs-voyeurism push-pull.
4. **Identity & Parasocial Reciprocity Multiply Physical Heat**: Pure faceless body-crops for 95% of runtime waste half of idol magnetism. Perceived direct reciprocity (parted lips, slow eye-roll, chin-down upward stare, flushed breathing, over-the-shoulder lookback smirk) makes subsequent curve/outfit focus hit twice as hard — paired sequentially (`face-anchor → body-payoff`), in-frame (`3/4 face + curve`), or simultaneously in an opt-in split panel.
5. **Strict Adult Sexual-Heat Floor & Zero-Quota Cherry-Picking (Kill Cute/Boring Filler!)**: NEVER enforce per-cam clip quotas (a cam contributes **`0–5` clips** strictly on genuine sexual heat — zero padding!). Redefine **`heat_tier: 1`** as **Sultry / Seductive Tease** (bedroom gaze, parted lips, lip-bite, slow shoulder/collarbone caress, teasing body silhouette — 100% sexually charged!). **Explicitly BAN / 0-score** cute waving, polite smiling, stiff mic singing, aimless walking, dark unreadable backlit silhouettes, arm/mic-blocked faces, and mid-blink frames. Every single frame on the timeline must earn its screen time.
6. **Private-vs-Public Texture Breaks "Neon Stage Fatigue"**: Mixing glossy stage fancams with non-stage intimacy (POV selfies, editorial/commercial close-ups, candid/practice-room/daylight shots) — or deliberately alternating lighting temperatures and backdrops on `100% Stage` builds — resets dopamine and makes returning to peak stage outfits feel electric.
7. **Escalation & Payoff Beat Flat Energy**: Open with an **instant A-tier hook** (never lukewarm Act 1!), then escalate proximity, styling, and focal-angle heat (`heat_tier 1/2 → 3`) across later acts rather than scattering peak outfits uniformly from `0:00`.
8. **Sensory Luxury Sustains the Trance**: Razor-sharp 60fps unwatermarked craft is a massive advantage — reject every mood-killing artifact (captions, watermarks, broadcast subtitles, neon vignettes, 30→15fps stutter, muddy upscales, 1-frame black gaps, static photo slideshows, 180° flips, seam-fused mirrored faces).

---

## 2. Six Composable Abstract Taste Dimensions (Zero Overfitting)

Instead of forcing one rigid template onto every song, deliberately set **6 orthogonal dials** before building `cut_list.json` based on track BPM/structure, source pool resolution, canvas aspect, and user intent:

| Dimension | Spectrum / Options | Dial UP When… | Dial DOWN When… | Hard Guardrails |
|---|---|---|---|---|
| **D1. Shot-Scale Contrast & Intimacy Ladder** | `MACRO-POV` (eyes/lips/collarbone) ↔ `BUST-CU` (cleavage/shoulders/waist) ↔ `HERO-3Q` (full-head-to-mid-thigh) ↔ `FOCAL-PUSH` (crisp 4K waist/hip push-in) | **`PASS` optical-4K (`FSNR >= 35, FFT_D >= 0.040`)** close-up fansite/editorial sources support `3–4` razor-sharp scales cleanly. | **`WARN` (`FSNR 20–35` or hazy)** sources — restrict strictly to **`HERO-3Q` downscaled `>=1.6x`**; NEVER push into `BUST-CU`/`MACRO-POV`/`FOCAL-PUSH` on a `WARN` cam! | Enforce `--strict-res`, optical `PASS` (`FSNR >= 35`) for tight crops, and the **No-Slice Anatomy Rule** (zero sliced eyes/nose/mouth/chin; headless `FOCAL-PUSH` cut strictly below shoulders with zero chin in top `15%`, paired with a face-anchor cut). |
| **D2. Temporal Dynamics (Savoring vs Urgency)** | `Urgency` (`0.5–1.8s` / 1-bar) ↔ `Groove` (`2–4s`) ↔ `Savoring Hold` (`3.5–10s` / 2–4+ bars) ↔ `Inverse-Drop` (fast build tease → uncut hold on drop) | **Urgency**: `>=135 BPM` percussive tracks, hype pre-chorus builds, final-chorus sprints, staccato dance hits.<br>**Savoring / Inverse-Drop**: `85–130 BPM` grooves, continuous physical arcs (floorwork, deep squats, 360° sways, cleavage leans, locked POV gaze). | Do not force `8s` holds on staccato `150 BPM` sprints; do not chop a peak hip-sway/arch at `1.5s` just to obey a beat timer. | **Non-metronomic audio clause**: on vocal/ambient/rubato beds where percussion is weak, cut to RMS/vocal phrasing + visual movement completion instead of a noisy fake beat grid. Slow-mo strictly from native 60fps (`0.70–0.75x` or exact `0.50x`) on *active physics only*. |
| **D3. Macro Arousal Arc & Outfit Strategy** | **Escalation**: Instant A-tier hook (`0:00`) → `heat_tier 1/2 → 3`<br>**Outfit Flow**: Rapid Interweaving vs **Outfit Mini-Clusters** (`2–3` cuts, `10–30s`)<br>**Contrast**: Breakdown Intimate Drop + Outro-Matched Ending | **Mini-Clusters (`cluster_continue: true`)**: one killer look genuinely yields `2–3` distinct angles/scales (`face-anchor → front groove → rear/side curve`) on slow/mid grooves.<br>**Hypnotic Release Finale (`4–10s`)**: slow/dissolving outros. | **Rapid Interweaving**: high-BPM choruses/finales, or cams with only `1–2` elite angles.<br>**Punchy Peak-Pose Ending**: snappy high-BPM pop endings. | Never make Act 1 lukewarm just to "back-load" — lock viewers in the first `10s`. Internal mini-cluster cuts (`<=3` consecutive same-`cam_id`) MUST change angle or `shot_scale` (never jump-cut the same angle or back-to-back exact same clip file). |
| **D4. Source & Texture Diversity** | `100% Stage` (alternating lighting/backdrop temperatures) ↔ `Hybrid Stage + 15–30% Non-Stage Intimacy` (POV/editorial/candid/rehearsal/daylight) | User wants broad muse/allure appeal AND crisp high-res non-stage sources exist. | User asked for a pure concert/stage FMV, OR non-stage sources are low-res/muddy. | **Sharpness parity**: never drop a blurry 360p candid beside razor-sharp 4K60 stage cams. Even at `100% Stage`, alternate sunlit outdoor, bright broadcast, and dark rim-lit arena palettes for texture relief. |
| **D5. Optional Multi-Panel Grammar (Strictly Opt-In)** | Default: `Full-Bleed Single-Frame`.<br>Opt-in canvas-native accents:<br>• **Portrait (`3:4`/`9:16`)**: `stack2` horizontal 2-stack<br>• **Widescreen (`16:9`)**: `triptych` or `side2` | Peak drops/bridges where simultaneous gaze + magnified curves (or uncut anchor + beat-synced accent) elevates sensory density. | Default for `85–100%` of runtime; NEVER cram 3 vertical slits into portrait `3:4`/`9:16`. | Enforce the Cognitive-Load Laws in §3 below (`<=2` streams, `0px` borderless, same idol/palette, face-margin law, `<=8–10s` per split). |
| **D6. Sensory Luxury, Transitions & Frame-0 Poster** | Pure hard cuts (`90%+` default); rare beat-locked slide tease; blurred-preview→snap-sharp *only* for multi-song (`5+ min`) act lulls; **instant Frame-0 money shot**. | Keep cuts crisp and uninterrupted so motion, framing, and lighting carry 100% of pull. | Never insert multi-second blurred pauses into a single 3-minute song FMV; never add text, vignettes, or gimmicks. | **Frame-0 Poster Lock**: Discord/HTML5 embeds freeze on `t=0.00s`. Default `fade_in = 0.0` (NEVER default to fade-in from black). Cut #0 `in_sec` MUST land on a bright, sharp, iconic money-shot poster frame (`poster_ok: true`). |

### Shot-Scale Vocabulary, Optical Source Lock & No-Slice Anatomy Rule
Unlike standalone loops in `fancam-loop-curator` (which require tight `3–9s` loop closure and default strictly to face-anchored framing), compilation clips serve a continuous musical timeline under three hard physical rules:
- **No loop-closure requirement**: Clips do not need end-to-start loop symmetry — prioritize clean musical entry, uninterrupted physical peaks, and decisive phrasing exits.
- **Wide-Probe Optical Source Lock (`probe_fancams.py`)**: Pre-filter via `--flat-playlist`, then probe 15–20 candidate URLs sequentially (`--workers 1 --stagger 3.5`) before full downloads and inspect `triage_sheet.jpg` (`1:1 NATIVE 360px` zoom insets):
  - **`PASS` (`FSNR >= 35, FFT_D >= 0.040`, clean lighting)**: Approved for **ALL scales** (`MACRO-POV`, `BUST-CU`, `HERO-3Q`, `FOCAL-PUSH`). Prefer DSLR/mirrorless close-up fansite 4K60 over hazy broadcast cams.
  - **`WARN` (`FSNR 20–35` or hazy `P5 >= 38`)**: Strictly **`HERO-3Q` downscaled `>=1.6x` ONLY** — ban tight crops!
  - **`REJECT` (soft `FSNR < 20`/`FFT_D < 0.025`, backlit `DK% >= 65%`, `<2160p`/`<50fps`, or modest/cute outfits)**: Discard immediately on sight.
- **Strict No-Slice Anatomy Rule**: **NEVER slice through eyes, nose, mouth, or chin** on any frame!
  - **`MACRO-POV`** (`PASS` only): Extreme close-up on eyes, lips, and collarbone (eyes along top `25–30%`, full head intact), maximizing direct parasocial intimacy.
  - **`BUST-CU`** (`PASS` only): Full head + `~10%` safe headroom to waist/corset/ribcage for cleavage leans, off-shoulder bounce, hair-flips, and midriff curves.
  - **`HERO-3Q`** (`PASS` or `WARN >=1.6x` downscale): Full head + `~10%` safe headroom (raised hands may exit top) to upper-to-mid thigh, uniting face and hip/curve silhouette in one frame.
  - **`FOCAL-PUSH` (Compilation Contextual Weapon — `PASS` Optical-4K ONLY)**: Short `1.5–4s` razor-sharp waist/hip/curve push-in. Permitted headless **ONLY when cut strictly below the shoulders** (zero chin/mouth dipping into the top `15%` across the ENTIRE clip — verify via `make_grid.py --mode qa-hq`!), paired with a face-anchor cut immediately before/after (or inside a split panel), and strictly sourced from **`PASS` (`FSNR >= 35`)** cams.

---

## 3. Multi-Panel Cognitive-Load & Canvas-Native Playbook

Multi-panel splits are a **strictly opt-in high-impact spice** for peak drops or bridges — default to clean full-bleed single-frame cuts for the vast majority of runtime.

### The 6 Cognitive-Load Laws
1. **Max 2 Independent Visual Streams**: Never run 3+ unrelated videos simultaneously; the eye fragments and tension drops. (`triptych` uses 1 stream at two scales, or 2 streams where left/right flanks mirror one secondary stream.)
2. **0px Borderless Joins**: Zero white/black divider lines, drop shadows, or picture-frame padding.
3. **Same Performer + Matching Palette/Lighting**: Split panels must share the same performer and compatible color temperature/exposure so the frame reads as one unified luxury composition.
4. **Face-Margin Law**: When mirroring flanks (`hflip`), keep clear cheek/head margin from the seam — never seam-fuse two mirrored half-faces into uncanny symmetry.
5. **Zero 180° Flips & Zero Habituation**: Never flip clips upside down, and cap individual split-panel segments at **`<= 8–10s`** so the visual punch stays rare and electric.
6. **Strict Canvas-Native Aspect Binding**:
   - **Portrait (`3:4` `1080x1440`, `9:16` `1080x1920`) → `stack2` ONLY**: Borderless horizontal 2-stack (e.g., `45%` top face/gaze + `55%` bottom focal curve/choreo, either 1-stream magnified bottom or 2-stream face+body). **Never cram 3 vertical slits into portrait.**
   - **Widescreen (`16:9` `1920x1080`) → `triptych` or `side2`**:
     - `triptych`: 3 equal `640px` columns — either 1-stream (`1.0x` center + `1.6–1.8x` frame-locked `hflip` focal flanks) or 2-stream (center `MACRO-POV` gaze + `hflip` mirrored body flanks).
     - `side2`: Asymmetric `1/3` (`640px`) beat-synced accent column + `2/3` (`1280px`) continuous uncut anchor column (`--accent-side left|right`).

### Pre-Rendering & Visually Verifying Split Accents (`scripts/make_split_clip.py --panel-qa`)
Pre-render any opt-in split segment into a uniform `WxH @ 60000/1001fps` `yuv420p` `bt709` `setsar=1` MP4 and **always pass `--panel-qa <path.jpg>`** to visually verify BOTH panels have unclipped heads and clean framing BEFORE adding it to `cut_list.json`. For portrait `stack2`, `--top-cy` and `--bottom-cy` default to head-safe **`0.28`** (use `cy ~ 0.20–0.32` on tight `BUST-CU` clips or feed wider `HERO-3Q` sources so eyes/forehead never get sliced; pass `--bottom-cy 0.65` only for an intentional headless lower-body 1-stream zoom):

```bash
# Portrait 3:4 horizontal 2-stack (2-stream head-safe cy=0.28 + mandatory 6-frame Panel QA)
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout stack2 \
  --top "$WORK/clips/cam1_01.mp4" --bottom "$WORK/clips/cam2_01.mp4" \
  --split-ratio 0.50 --top-cy 0.28 --bottom-cy 0.28 \
  --width 1080 --height 1440 --panel-qa "$WORK/qa_split_stack.jpg" \
  "$WORK/clips/split_duo_stack.mp4"

# Widescreen 16:9 triptych (2-stream center POV gaze + hflip mirrored curve flanks)
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout triptych \
  --center "$WORK/clips/cam3_pov.mp4" --flank "$WORK/clips/cam3_curve.mp4" \
  --width 1920 --height 1080 --panel-qa "$WORK/qa_split_tri.jpg" \
  "$WORK/clips/split_cam3_tri.mp4"

# Widescreen 16:9 side2 (1/3 multi-clip beat accents + 2/3 uncut continuous anchor)
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout side2 \
  --anchor "$WORK/clips/cam4_hero.mp4" \
  --accent "$WORK/clips/cam4_acc1.mp4,$WORK/clips/cam4_acc2.mp4" \
  --accent-side left --width 1920 --height 1080 --panel-qa "$WORK/qa_split_side2.jpg" \
  "$WORK/clips/split_cam4_side2.mp4"
```

---

## 4. Transition Discipline & Anti-Pattern Reject List

### Transition Discipline
- **Pure Hard Cuts (`90%+` default)**: Zero-drift exact-frame hard cuts on musical phrasing preserve razor-sharp 60fps motion without mushy crossfades.
- **Rare Act Breathers**: Blurred-preview → snap-sharp pauses are restricted strictly to **multi-song / long-form (`5+ min`) act breaks with real audio lulls** — never drop a multi-second blurred pause into a single 3-minute song FMV.
- **Intro & Outro**: Default **`fade_in = 0.0`** (instant Frame-0 money-shot poster lock; `--fade-in` strictly opt-in for cinema/dark-room playback). Match the outro to the song: unbroken `4–10s` hypnotic release hold + smooth fade-out on slow/dissolving outros vs sharp peak-pose/lookback hold + crisp fade-out on high-BPM pop endings.

### Zero-Tolerance Anti-Pattern Reject List
Reject or re-cut immediately if ANY of the following appear:
- **Dark, black, faded-in, blurred, mid-blink, or arm-blocked Frame 0 (`t=0.00s`)**: Ruins the static Discord/HTML5 preview thumbnail (`assemble_compilation.py` flags `mean_luma < 18 AND p95_luma < 50` automatically and fails under `--strict-qa`).
- **Visual Clutter & Cheesy Overlays**: WordArt/neon captions, strobe command cards, artificial neon vignettes, creator watermarks, broadcast channel bugs, or burned-in subtitles.
- **Motion & Cadence Defects**: **30→15fps frame-duplicated slow-mo stutter**, slow-mo on static/held poses, uneven `0.55x–0.60x` pulldown inside a 60fps timeline, or **zero-motion still-photo slideshows**.
- **Technical & Optical Defects**: Soft/hazy `WARN`/`REJECT` sources pushed into tight `BUST-CU`/`MACRO-POV`/`FOCAL-PUSH` crops, muddy digital upscales (`upscale > 1.15x`), rendered clips failing `Optical QA` (`FSNR < 20` or `FFT_D < 0.025`), low-res candids mixed next to 4K60 stage cams, or **1-frame black timeline gaps** (`blackdetect d=0.015`).
- **Editorial, Sexual-Heat & Anatomy-Slicing Defects**: **Cute/boring/non-sensual filler** (cute waving, polite smiling, stiff mic singing, aimless walking, backlit unreadable silhouettes, quota-padded filler), **anatomy slicing** (slicing eyes, nose, mouth, or chin at top crop edge or inside a `stack2` panel; chin dipping into a headless `FOCAL-PUSH`), metronome-chopping peak physical motion mid-climax, lukewarm Act 1 openings, unmotivated same-angle jump cuts, 3-column slits crammed into portrait canvases, 180° flips, or seam-fused mirrored faces.
- **High-Res Visual QA Mandate**: Never ship clips or edits without inspecting `make_grid.py --mode qa-hq` (single clips), `make_split_clip.py --panel-qa` (splits), and `assemble_compilation.py --poster-out` + `--cut-qa-out` (final compilation).
