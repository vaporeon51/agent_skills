# High-Taste Multi-Fancam Compilation Editorial Rubric

*Abstract sensual taste framework for 18+ non-nude K-pop compilations — built on composable editorial dials, 30:1 pacing dynamic range, unfiltered adult-allure viewer psychology, song-choreo match-cutting, mixed-media editorial still weapons, chromatic chaptering, and razor-sharp 60fps sensory luxury.*

---

## 1. Unfiltered Adult-Allure Viewer Psychology (8 Core Principles)

What genuinely holds attention, compounds tension/arousal, and drives repeat views (beyond sanitized film-school templates):

1. **30:1 Pacing Dynamic Range Beats Uniform Cutting**: Uniform 2–4s metronome cutting numbs the nervous system. Magic happens in the violent contrast between **rapid-fire `300–500ms` impulses** (`1-1-2` editorial bursts, anchored 1-beat panel-swap drum fills) and **unbroken `6–12s` hypnotic holds** where hip sways, floor-arches, cleavage leans, and locked bedroom-eyes gaze physically compound.
2. **Anticipation, Withholding & Sudden Intimacy Drops ("Tease → Edge → Release")**: Arousal spikes hardest on sudden proximity and energy shock — dropping out of pounding high-BPM bounce into an unbroken slow-mo upward gaze trough, OR firing a **Mid-Drop Slow-Mo Gaze Trap** (holding `3–5s` of syrupy slow-mo eye-contact/lips right inside a pounding bass climax!) before snapping back into kinetic release.
3. **Scale Contrast = Proximity Shock**: Locking a 3-minute edit to one polite mid-thigh concert distance feels spectator-like. Oscillating between *inches-away POV gaze/lips* ("she is staring straight into you") and *sculptural body-curves / crisp 4K focal push-ins* creates a visceral intimacy-vs-voyeurism push-pull.
4. **Identity & Parasocial Reciprocity Multiply Physical Heat**: Pure faceless body-crops waste half of performer magnetism. Direct reciprocity (parted lips, slow eye-roll, chin-down upward stare, flushed breathing, over-the-shoulder lookback smirk) makes curve/outfit focus hit twice as hard — paired sequentially (`face-anchor → body-payoff`), in-frame (`3/4 face + curve`), or simultaneously in a still-eye-contact + moving-body hybrid split.
5. **Strict Adult Sexual-Heat Floor & Zero-Quota Cherry-Picking (Kill Cute/Boring Filler!)**: NEVER enforce per-cam clip quotas (a cam contributes **`0–5` clips** strictly on genuine sexual heat — zero padding!). Redefine **`heat_tier: 1`** as **Sultry / Seductive Tease** (bedroom gaze, parted lips, lip-bite, slow shoulder/collarbone caress, teasing body silhouette — 100% sexually charged!). **Explicitly BAN / 0-score** cute waving, polite smiling, stiff mic singing, aimless walking, dark unreadable backlit silhouettes, arm/mic-blocked faces, and mid-blink frames.
6. **Chromatic World Chapters + Private-vs-Public Texture**: Random clip-to-clip color shuffling feels YouTube-stitched. Group matching lighting/color palettes into deliberate **4–8 bar chromatic world chapters** (e.g., warm gold/studio → electric blue/crimson → deep magenta/violet → clean monochrome), and break "neon stage fatigue" with crisp high-res editorial/POV/practice-room texture where available.
7. **The 5-Act Erotic Arc (`Hook → Escalate → Edging Trough → Choreo/Chromatic Overload → Breathless Afterglow`)**: Open with an instant A-tier hook (never lukewarm Act 1!), escalate proximity and `heat_tier 1/2 → 3`, strip back to a hypnotic slow-mo **Edging Trough** during the bridge/breakdown, explode into **Choreo-Synced / Chromatic Overload**, and **drop ALL splits/FX on the final `4–6s`** into one pure, tight, slow-mo eye-contact / parted-lips **Breathless Afterglow** fade.
8. **Sensory Luxury & Kinetic Restraint Sustain the Trance**: Razor-sharp 60fps unwatermarked craft + cohesive YUV-native filmic gloss (`--grade glossy`) turns clips into a short film. Reject every mood-killing artifact (captions, watermarks, broadcast subtitles, 30→15fps stutter, muddy upscales, lazy multi-second static slideshows, 1-frame black gaps, 180° flips, seam-fused mirrored faces).

---

## 2. Six Composable Abstract Taste Dimensions (Zero Overfitting)

Deliberately set **6 orthogonal dials** before drafting `cut_list.json` based on track BPM/structure, source pool resolution, canvas aspect, and user intent:

| Dimension | Spectrum / Options | Dial UP When… | Dial DOWN When… | Hard Guardrails |
|---|---|---|---|---|
| **D1. Shot-Scale Contrast & Intimacy Ladder** | `MACRO-POV` (eyes/lips/collarbone) ↔ `BUST-CU` (cleavage/shoulders/waist) ↔ `HERO-3Q` (full-head-to-mid-thigh) ↔ `FOCAL-PUSH` (crisp 4K waist/hip push-in) | **`PASS` optical-4K (`FSNR >= 35, FFT_D >= 0.040`)** close-up fansite/editorial sources support `3–4` razor-sharp scales cleanly. | **`WARN` (`FSNR 20–35` or hazy)** sources — restrict strictly to **`HERO-3Q` downscaled `>=1.6x`**; NEVER push into `BUST-CU`/`MACRO-POV`/`FOCAL-PUSH` on a `WARN` cam! | Enforce `--strict-res`, optical `PASS` (`FSNR >= 35`) for tight crops, and the **No-Slice Anatomy Rule** (zero sliced eyes/nose/mouth/chin; headless `FOCAL-PUSH` cut strictly below shoulders with zero chin in top `15%`, paired with a face-anchor cut). |
| **D2. Temporal Dynamics (30:1 Dynamic Range)** | `Staccato Impulse` (`300–500ms` / 1-beat bursts & drum fills) ↔ `Groove` (`1.5–4s`) ↔ `Hypnotic Hold` (`5–12s`, including 2-stage mid-chapter panel swaps) ↔ `Mid-Drop Slow-Mo Gaze Trap` (`3–5s`) | **Staccato**: intro hooks, pre-drop escalations, drum-fill swaps, `>=135 BPM` sprints.<br>**Hypnotic Hold / 2-Stage Phrase**: breakdowns (`6–12s`), continuous `5–8s` bounce/sway physics (escalating at Bar 3 via single-panel `--swap-hero-at` rather than chopping full-canvas), and `3–5s` syrupy eye-contact locks inside pounding bass climaxes! | Never cut uniformly at 2–4s all song; never chop a peak hip-sway/arch mid-apex just to obey a beat timer. | **Non-metronomic clause**: on vocal/ambient/rubato beds, cut to RMS/vocal phrasing + movement completion. Slow-mo strictly from native 60fps (`0.70–0.75x`, exact `0.50x`, or smooth cosine `velocity_ramp`) on *active physics only*. |
| **D3. 5-Act Arc, Choreo Match-Cuts & Outfit Flow** | **5-Act Arc**: `Hook → Escalate → Edging Trough → Overload → Breathless Afterglow`<br>**Match-Cut**: `sync_choreo.py` (`choreo_sync: true`) mid-move outfit swaps<br>**Flow**: Interweaving vs `<=3`-cut Outfit Mini-Clusters (`cluster_continue: true`) | **Choreo Sync**: background track matches live fancams — sync to the millisecond so choruses/dance-breaks match-cut seamlessly mid-move across outfits & members!<br>**Afterglow Outro**: drop ALL splits/FX on the final `4–6s` into one pure slow-mo gaze fade. | **Rapid Interweaving**: non-matching audio tracks or single-angle cams.<br>**Punchy Peak-Pose Ending**: abrupt high-BPM pop endings with zero outro tail. | Never make Act 1 lukewarm. Internal mini-cluster cuts (`<=3` consecutive same-`cam_id`) MUST shift angle or `shot_scale` (never back-to-back exact same clip file). |
| **D4. Chromatic Chapters, Mixed Media & Gloss** | **Color**: 4–8 bar **Chromatic World Chapters** + opt-in `--grade glossy`<br>**Media**: Pure Stage ↔ Hybrid Stage + Editorial Stills (`1-1-2` bursts, hybrid splits, 1-beat ghost-notes) | High-res editorial/magazine/CF photos exist AND match 4K sharpness; use `--grade glossy` (YUV-native S-curve + warm highlight pop) to unify disparate stage lighting into one luxury finish. | Blurry/low-res stills exist (skip stills rather than break sharpness parity!), or user requests raw untouched stage color (`--grade none`). | **Sharpness parity**: every still must be razor-sharp editorial/portrait quality (never blurry fancam freeze-frames). Never shuffle clashing stage color temperatures randomly cut-to-cut when chaptering is possible. |
| **D5. Canvas-Native Multi-Panel Grammar (Opt-In)** | Default: `Full-Bleed Single-Frame`.<br>Portrait (`3:4`/`9:16`): `stack2` ONLY.<br>Widescreen (`16:9`): `twin_zoom` (`608+1312`), `triptych` (`640\|640\|640` or `608\|704\|608`), or `side2`. | **Portrait**: hybrid still+video, staggered reveals, or 1-beat panel-swap drum fills.<br>**Widescreen (`16:9`)**: frame-locked `608+1312` `twin_zoom` (native `9:16` context + `1.215:1` hero zoom, alternating `--flip-sides`, mid-phrase `--swap-hero-at` at Bar 3) and `608+704+608` triptychs. | Never run splits wall-to-wall: strip to **Full-Frame `16:9` Gaze Resets every `20–30s`** (especially pre-drop), never cram 3 vertical slits into portrait, and ALWAYS drop all splits on the final `4–6s` Breathless Afterglow. | Enforce the Cognitive-Load Laws in §4 (`<=2` streams, `0px` borderless, compatible palette, face-margin law, `<=8–10s` per split, mandatory `--panel-qa` inspection). |
| **D6. Kinetic Punctuation, Restraint & Frame-0 Lock** | Hard cuts (`75–85%` backbone) + **surgical kinetic punctuation (`15–25%` max)**: cosine `velocity_ramp`, `transition: "flash" \| "whip_v" \| "whip_h"`, `pulse: "drop_kick"`, `repeat_window`, `0.35–0.50s` `blackout` breath, `133ms` pre-beat slide bursts. | Use **1 surgical accent** on major phrase/chapter entries, pre-drop breaths, or climax apexes (e.g., `whip_v`/`whip_h` 1D motion-blur snap on chapter shifts; `0.40s` blackout breath → `flash` + `drop_kick` into chorus; `velocity_ramp` + `align_peak_to: "center"` on an iconic hair-whip). | **NEVER spam FX on every cut!** Overusing velocity ramps, whip blurs, blooms, zoom-pumps, or echoes destroys contrast and looks cheap. | **Frame-0 Poster Lock**: Default `fade_in = 0.0` (Discord/HTML5 embeds freeze on `t=0.00s`). Cut #0 MUST be a bright, sharp, iconic money shot (`poster_ok: true`); `type: "blackout"` is **forbidden** on Cut #0. |

### Shot-Scale Vocabulary, Optical Source Lock & No-Slice Anatomy Rule
- **Wide-Probe Optical Source Lock (`probe_fancams.py`)**: Pre-filter via `--flat-playlist`, then sequentially probe 15–20 candidates (`--workers 1 --stagger 3.5`) and inspect `triage_sheet.jpg` (`1:1 NATIVE 360px` insets):
  - **`PASS` (`FSNR >= 35, FFT_D >= 0.040`, clean lighting)**: Approved for **ALL scales** (`MACRO-POV`, `BUST-CU`, `HERO-3Q`, `FOCAL-PUSH`). Prefer DSLR/mirrorless close-up fansite 4K60 over hazy broadcast cams.
  - **`WARN` (`FSNR 20–35` or hazy `P5 >= 38`)**: Strictly **`HERO-3Q` downscaled `>=1.6x` ONLY** — ban tight crops!
  - **`REJECT` (`FSNR < 20`/`FFT_D < 0.025`, backlit `DK% >= 65%`, `<2160p`/`<50fps`, or modest/cute outfits)**: Discard on sight.
- **Strict No-Slice Anatomy Rule**: **NEVER slice through eyes, nose, mouth, or chin** on any frame!
  - **`MACRO-POV`** (`PASS` only): Extreme close-up on eyes, lips, and collarbone (eyes along top `25–30%`, full head intact) for maximum parasocial proximity.
  - **`BUST-CU`** (`PASS` only): Full head + `~10%` safe headroom to waist/corset/ribcage for cleavage leans, off-shoulder bounce, hair-flips, and midriff curves.
  - **`HERO-3Q`** (`PASS` or `WARN >=1.6x`): Full head + `~10%` safe headroom (raised hands may exit top) to upper-to-mid thigh.
  - **`FOCAL-PUSH`** (`PASS` Optical-4K ONLY): Short `1.5–4s` razor-sharp waist/hip/curve push-in. Permitted headless **ONLY when cut strictly below the shoulders** (zero chin/mouth in top `15%` across all frames — verify via `make_grid.py --mode qa-hq`!), paired with a face-anchor cut immediately before/after or inside a split panel.

---

## 3. IT-Factor Craft Weapons: Choreo Sync, Mixed-Media Stills & Kinetic Punctuation

### A. Song-Choreo Sync & Multi-Outfit Match-Cutting (`sync_choreo.py`)
Whenever the background studio track has live fancams of the same song, run `scripts/sync_choreo.py` first to generate `sync_map.json` (multi-band Mel spectral flux + chunked RANSAC drift fit, `<20ms` accuracy even under live crowd/reverb/medleys). Pass `--choreo-sync-map sync_map.json` to `assemble_compilation.py` and set `"choreo_sync": true` on chorus and dance-break cuts: the assembler computes exact `in_sec = offset_0 + (1 + drift_rate) * (cut_start + audio_offset) + lead_ms/1000` so switching outfits or performers mid-move lands seamlessly on the exact choreography frame!

### B. Mixed-Media Editorial Still Weapons (`make_photo_burst.py` & Inline `"type": "still"`)
Razor-sharp editorial/magazine/CF photos (never blurry fancam freeze-frames!) elevate motion by creating tactile stillness-vs-movement contrast across **4 proven deployments**:
1. **`1-1-2` Pre-Beat Slide Burst (`make_photo_burst.py --spec`)**: Beat 1 Editorial Still A (`~400–500ms`) → Beat 2 Editorial Still B (horizontal slide) → Beats 3–4 Moving Video (vertical slide into kinetic hair-flip/hip-pop). Slides **begin `~133ms` BEFORE the beat** and **slam dead-on the audio transient** (`CLICK → CLICK → WHOOSH/BREATHE`).
2. **Still Eye-Contact + Moving Body Hybrid Split (`make_split_clip.py`)**: Pair a frozen, unblinking editorial eye-contact portrait with a moving performance/choreo clip so motionless eyes lock gaze while motion drives tension. **Avoid the "Bobble-Head" Stacking Trap**: in vertical `stack2`, do NOT stack a tight face-only close-up directly above a headless waist/skirt torso of the same performer in matching lighting — the eye fuses them into an uncanny oversized-head puppet! Keep both panels reading as two distinct deliberate compositions (e.g., pair contrasting outfits/lighting/performers, keep head/upper-body context in the moving panel, or use side flanks on 16:9).
3. **Anchored 1-Beat Panel-Swap Drum Fill (`make_split_clip.py --swap-panel`)**: Hold one anchor panel in unbroken groove (or frozen gaze portrait) while the target panel machine-gun swaps through escalating crops/stills every 1 beat (`~0.45–0.50s`) with optional 3-frame entry bloom.
4. **1-Beat Full-Screen Still Ghost-Note (`"type": "still"` in `cut_list.json`)**: Drop a single 1-beat (`~0.40–0.50s`) razor-sharp reclining/gaze portrait with sub-pixel float-box zoom (`"zoom": [1.00, 1.08]`) and optional `"transition": "flash"` mid-climax to reset the eye like a visual snare hit.

### C. Kinetic Punctuation Restraint Rule (`~15–25%` of Cuts Max!)
Treat kinetic effects as **surgical exclamation points**, NEVER wallpaper:
- **Smooth 60fps Cosine Velocity Ramps (`"velocity_ramp": {"v_edge": 1.6, "v_mid": 0.45}`)**: Pair with `"peak_moment_sec"` + `"align_peak_to": "center"` (or `"beat+1"`, `"0.5*bar"`) to whip rapidly into a hair-flip/body-arch, dilate into syrupy slow-mo right across the apex, and snap cleanly out — zero speed-step seam, `0.00ms` drift. Reserve for `3–6` signature hero moments per 3-minute edit.
- **Deliberate Micro-Blackout Breath (`"type": "blackout"`, `0.35–0.50s` = 1 beat)**: Use `1–2` times max **only when the audio itself drops to near-silence / hard drum-vocal dropout** right before a major drop (on continuous upbeat tracks without a true audio pause, dead black reads like a playback glitch — use a crisp 1-beat `MACRO-POV` visual anticipation hold instead!). Automatically whitelisted in `blackdetect` QA; **strictly forbidden on Cut #0**.
- **Drop Exposure Bloom (`"transition": "flash"`), 1D Whip Motion-Blur Snaps (`"whip_v"` / `"whip_h"`), & Bass Zoom-Pump (`"pulse": "drop_kick"`)**: Airy 4-frame quadratic shutter bloom (`flash`), tactile 8-frame (`133ms`) axis-locked 1D vertical/horizontal motion-blur entry snaps (`whip_v`/`whip_h` — zero cross-dissolve mud, zero black frames, ideal as a restrained chapter-shift alternative to `flash`), and subtle `1.045 → 1.00` (`0.18s`) kick pump reserved strictly for major downbeat drops and chapter pivots.
- **Micro-Bounce Beat-Repeat Echo (`"repeat_window": {"dur": 0.45, "count": 2, "mode": "forward"|"pingpong"}`)**: Repeat a juicy hip-pop or wink `2–3x` on-beat (`pingpong` mirrors cleanly with zero turnaround freeze) before releasing into the rest of the move — use `1–2` times per edit max!

---

## 4. Multi-Panel Cognitive-Load & Canvas-Native Playbook

Multi-panel splits are an **opt-in high-impact spice** for peak drops, bridges, or widescreen dual-scale chapters — keep full-bleed single-frame cuts as the backbone (`80–100%` on portrait; `55–75%` on widescreen with mandatory **Full-Frame `16:9` Gaze Resets every `20–30s`** so splits never run wall-to-wall), and drop ALL splits for the final `4–6s` Breathless Afterglow.

### The 6 Cognitive-Load Laws
1. **Max 2 Independent Visual Streams**: Never run 3+ unrelated videos simultaneously (`twin_zoom` uses 1 frame-locked 4K source at two scales; `triptych` uses 1 stream at two scales or 2 streams with mirrored flanks).
2. **0px Borderless Joins**: Zero white/black divider lines, drop shadows, or picture-frame padding.
3. **Compatible Performer / Palette / Lighting**: Split panels must share cohesive color temperature and exposure so the frame reads as one unified luxury composition.
4. **Face-Margin & Distinct-Composition Law**: When mirroring flanks (`hflip`), keep clear cheek/head margin from the seam (never seam-fuse two mirrored half-faces), and in vertical `stack2`, avoid stacking a close-up head directly onto a headless torso of the same performer so panels never accidentally fuse into a "bobble-head" silhouette.
5. **Zero 180° Flips, Side-Flipping & Zero Habituation**: Never flip clips upside down, cap individual split-panel segments at **`<= 8–10s`**, alternate `twin_zoom` sides (`--flip-sides`) across chapters, and insert **Full-Frame `16:9` Gaze Resets** every `20–30s` (especially 2 beats before drops) to refresh visual bandwidth.
6. **Strict Canvas-Native Aspect Binding**:
   - **Portrait (`3:4` `1080x1440`, `9:16` `1080x1920`) → `stack2` ONLY**: Borderless horizontal 2-stack (`40–50%` top gaze/still + `50–60%` bottom curve/choreo). **Never cram 3 vertical slits into portrait.**
   - **Widescreen (`16:9` `1920x1080`) → `twin_zoom`, `triptych`, or `side2`**:
     - **`twin_zoom` (`608+1312` Synchronized Dual-Scale Twin-Panel)**: Pairs a native `9:16` (`608x1080`) full-body/face context crop frame-for-frame with a huge `1312x1080` (`1.215:1`, 68%-canvas) tight anatomical hero zoom of the **exact same 4K60 clip** (zero upscale via `--strict-res`, zero dead horizontal void, zero bobble-head). Alternate `608+1312` and `1312+608` (`--flip-sides`) across chapters, and deploy **2-Stage Mid-Chapter Single-Panel Swaps (`--swap-hero-at`)** to let **`5.5–8.0s`** bounce/sway physics breathe unbroken (`>= 2.8–4.0s` per anatomical view so the viewer can actually *savor* each zoom — never rush swaps every `1.8s`!).
     - **Skin / Curve Payoff Law (No Clothing-Only Zooms & No Distant-Cam Over-Zooms)**: Tight anatomical hero zooms (`twin_zoom` / `FOCAL-PUSH`) ONLY make sense when the zoomed crop reveals **exposed skin or unmistakable sculptural curve payoff** (bare tummy/midriff/navel, plunging cleavage/décolletage, or razor-sharp rear/side-3/4 arched glutes & micro-shorts curve). **NEVER zoom tightly into fully covered opaque clothing/closed black corsets** ("fabric zoom") — keep face + neckline + thigh/boot context (`HERO-3Q`/`BUST-CU`) on covered outfits! And always pass `--strict-res` (`hero_crop_h >= 940` for `1080p`) so distant medium full-group cams never get upscaled into blur.
     - **`triptych` (`640|640|640` or `--triptych-widths 608,704,608`)**: 3 columns for peak climaxes — `608+704+608` gives exact native `9:16` side flanks framing a wider `704px` center column with zero crop waste.
     - **`side2`**: Asymmetric `1/3` rapid-accent column + `2/3` unbroken groove anchor.

### Pre-Rendering & Visually Verifying Split Accents (`scripts/make_split_clip.py --panel-qa`)
Pre-render any opt-in split into a uniform `WxH @ 60000/1001fps` `yuv420p` `bt709` `setsar=1` MP4 and **always pass `--panel-qa <path.jpg>`** to visually inspect ALL panels (including pre/post `--swap-hero-at` on `twin_zoom`) BEFORE adding to `cut_list.json`. Portrait `stack2` defaults to head-safe `--top-cy 0.28 --bottom-cy 0.28`:

```bash
# Portrait 3:4 hybrid still-top + moving-bottom stack2 with progressive 1-beat stagger reveal
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout stack2 \
  --top "$WORK/stills/editorial_gaze.jpg" --bottom "$WORK/clips/cam2_01.mp4" \
  --split-ratio 0.45 --top-cy 0.28 --bottom-cy 0.28 --stagger-beats 0.50 \
  --width 1080 --height 1440 --panel-qa "$WORK/qa_split_hybrid.jpg" \
  "$WORK/clips/split_hybrid_stack.mp4"

# Portrait 3:4 anchored 1-beat panel-swap drum fill (top anchored, bottom swaps every 0.45s)
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout stack2 \
  --top "$WORK/clips/cam1_anchor.mp4" --swap-panel bottom \
  --swap-clips "$WORK/clips/c2.mp4" "$WORK/stills/s1.jpg" "$WORK/clips/c3.mp4" \
  --swap-step 0.45 --width 1080 --height 1440 --panel-qa "$WORK/qa_split_swap.jpg" \
  "$WORK/clips/split_drumfill.mp4"

# Widescreen 16:9 608+1312 frame-locked twin_zoom with Bar-3 single-panel hero swap & side flip
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout twin_zoom \
  --source "$WORK/raw/cam1_4k60.mp4" --start 24.5 --dur 6.0 --speed 0.75 --flip-sides \
  --ctx-cx 0.50 --ctx-cy 0.45 --hero-cx 0.50 --hero-cy 0.56 --hero-crop-h 1080 \
  --swap-hero-at 3.0 --hero2-cy 0.38 --swap-flash \
  --width 1920 --height 1080 --panel-qa "$WORK/qa_twin_zoom.jpg" \
  "$WORK/clips/split_twin_zoom.mp4"

# Widescreen 16:9 608+704+608 native 9:16 flank triptych with 3-beat progressive cascade
$PY "$COMP_SKILL/scripts/make_split_clip.py" --layout triptych \
  --center "$WORK/clips/cam3_pov.mp4" --flank "$WORK/clips/cam3_curve.mp4" \
  --triptych-widths 608,704,608 --stagger-beats "0.5,1.0" \
  --width 1920 --height 1080 --panel-qa "$WORK/qa_split_tri.jpg" \
  "$WORK/clips/split_cam3_tri.mp4"
```

---

## 5. Transition Discipline & Anti-Pattern Reject List

### Transition Discipline
- **Hard Cuts Backbone (`75–85%`) + Surgical Punctuation (`15–25%` max)**: Crisp exact-frame hard cuts preserve 60fps tactile immediacy; deploy pre-beat slide bursts (`133ms` anticipation), 1D directional motion-blur snaps (`whip_v`/`whip_h`), 4-frame airy drop blooms (`flash`), subtle `drop_kick` zoom-pumps, cosine velocity ramps, beat-repeats, and `0.35–0.50s` blackout breaths only on deliberate musical exclamation points.
- **Optional Pro VFX, Sound Design & AI Roto Restraint**:
  - **Deep Glow (`gpu_compositor.py --glow 0.22–0.32 --grain 0.02–0.03`)**: Velvety highlight halation on skin highlights, jewelry, and stage backlighting makes 4K60 fancams feel cinematic without graying out deep blacks. Reserve GPU `zoom_in`/`zoom_out`, `S_Shake` (`micro`/`drop`), and radial `chroma` (`0.35–0.65`) strictly for major chorus/drop punctuation — never stack heavy shake + chroma on every cut.
  - **Audio Immersion (`mix_audio_fx.py`)**: One smooth **underwater LPF `muffle`** (`~500–600 Hz`, `-2.5` to `-3.5 dB`) over a `2–4s` pre-drop buildup + a warm dark **tonal `riser`** (`style: "tonal"`, zero harsh white-noise hiss) + an **`80–120 ms` dead-silence vacuum (`silence` cue)** snapping instantaneously into a `+3 dB` **`bass_boost`** + crisp `sub_drop` on the chorus drop creates electric sensory release. Avoid spamming synthetic `whoosh` swipe swishes (`--auto-sfx` omits them by default; prefer dark hall `reverb_hit`s and crisp tucked `shutter`s).
  - **AI Rotoscoping (`roto_fx.py`)**: On adult sensual compilations, prefer `--mode fg-overlay` (cleanly floating a tight gaze/curve hero over a `twin_zoom` or `stack2` seam) or a single subtle `--mode clone-popout` on the main climax; avoid noisy text-walls (`text-behind` belongs sparingly on clean title openers or in `kpop-tiktok-editor`).
- **Intro & Afterglow Outro**: Default **`fade_in = 0.0`** (instant Frame-0 money-shot poster lock; `--fade-in` strictly opt-in for dark-room playback). End with a **Breathless Afterglow** (`4–6s` pure full-screen tight eye-contact/parted-lips hold, zero splits/FX, smooth video+audio fade-out) or a crisp peak-pose hold on abrupt high-BPM pop endings.

### Zero-Tolerance Anti-Pattern Reject List
Reject or re-cut immediately if ANY of the following appear:
- **Dark, black, faded-in, blurred, mid-blink, or arm-blocked Frame 0 (`t=0.00s`)**: Ruins the static Discord/HTML5 preview thumbnail (`assemble_compilation.py` bans `type: "blackout"` on Cut #0 and flags `mean_luma < 18 AND p95_luma < 50` under `--strict-qa`).
- **Visual Clutter, Cheesy Overlays & FX Spam**: WordArt/neon text walls, giant marquee memes, artificial neon vignettes, creator watermarks, broadcast channel bugs, burned-in subtitles, or spamming velocity ramps/flashes/zoom-pumps on >25% of cuts.
- **Motion & Cadence Defects**: **30→15fps frame-duplicated slow-mo stutter**, slow-mo on static/held poses, uneven `0.55x–0.60x` pulldown, jittery `zoompan` still zooms, or **lazy multi-second static photo slideshows** / blurry fancam freeze-frames.
- **Technical & Optical Defects**: Soft/hazy `WARN`/`REJECT` sources pushed into tight `BUST-CU`/`MACRO-POV`/`FOCAL-PUSH` crops, muddy upscales (`upscale > 1.15x`), rendered clips failing Optical QA (`FSNR < 20` or `FFT_D < 0.025`), low-res candids/stills mixed next to 4K60 stage cams, or **unintended 1-frame black timeline gaps** (`blackdetect d=0.015`).
- **Editorial, Sexual-Heat & Anatomy-Slicing Defects**: **Cute/boring/non-sensual filler** (waving, polite smiling, stiff mic singing, aimless walking, backlit silhouettes, quota-padded filler), **anatomy slicing** (slicing eyes, nose, mouth, or chin at top crop edge or inside a `stack2` panel; chin dipping into a headless `FOCAL-PUSH`), uniform 2–4s metronome cutting with zero pacing contrast, random color-temperature shuffling, 3-column slits crammed into portrait canvases, 180° flips, or seam-fused mirrored faces.
- **High-Res Visual QA Mandate**: Never ship clips or edits without inspecting `make_grid.py --mode qa-hq` (single clips), `make_split_clip.py --panel-qa` / `make_photo_burst.py --panel-qa` (splits & bursts), and `assemble_compilation.py --poster-out` + `--cut-qa-out` (final compilation).
