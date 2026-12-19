# Wholesome Vertical K-Pop TikTok / Reels Taste Doctrine

This reference defines the creative, pacing, framing, and quality standards for **`kpop-tiktok-editor`** — strictly separated from adult sensual slow-mo compilation rules so wholesome vertical edits stay bright, energetic, shareable, and authentically K-pop.

---

## 1. Core Aesthetic Pillars (What Makes a Great SFW K-Pop Edit)

1. **Zero Slow-Mo — Pure `1.0x` Real-Time Kinetic Energy**: Real-time `60fps` (plus clean `1.0x` `30fps` Studio Choom / Relay Dance / FaceCams and `24fps` official MVs) preserves the true snap, bounce, and athletic precision of K-pop choreography. Never drag momentum down with `0.50x`/`0.75x` slow-mo or speed-ramps.
2. **Choreography & Outfit Match-Cutting (`sync_choreo.py`)**: The single most magical TikTok/Reels K-pop edit trick is locking 3–6 stages of the same song (Studio Choom, MV, M2 Relay Dance, Music Shows, Festivals) to `<15ms` and switching outfits/stages or group members *mid-move* right on the chorus beat so the dance flows seamlessly across worlds.
3. **Member-Part & Lyric Resonance**: When a specific member delivers a vocal line, rap verse, spoken ad-lib, or killing part, cut directly to *that member* delivering the line on stage or in the MV. Viewers who know the song get instant chills when visuals honor the arrangement.
4. **Charisma, Joy & Group Chemistry**: Prioritize infectious energy — radiant smiles, crisp hair flips, playful winks, confident lens locks, sharp synchronized dance-break hits, Relay Dance goofing-off charm, and iconic ending-fairy moments.
5. **High-Gloss Visual Polish (`--grade glossy`)**: Unify MVs, Studio Choom, Relay Dance, and live stages with clean contrast, vibrant color, and intentional lighting-world flow (e.g., bright pastel studio → warm sunset Relay Dance → vibrant concert/MV finale).

---

## 2. Shot-Scale Vocabulary (100% SFW & Face/Choreo-Anchored)

Never use headless anatomical fetish zooms (`FOCAL-PUSH`) or `16:9` `twin_zoom` body-part panels. Build visual variety across **5 clean scales**:

| Scale | Framing | Best Musical Moment |
|---|---|---|
| **`MACRO-POV`** | Tight face/eyes/smile/wink (`~10%` safe headroom, eyes at top `25–30%`) | Frame-0 hook, spoken ad-libs, vocal killing parts, ending-fairy outro |
| **`BUST-CU`** | Full head (`~10%` headroom) to waist/upper torso | Verses, lip-synced vocal lines, playful Relay Dance close-ups, MV beauty shots |
| **`HERO-3Q`** | Full head (`~10%` headroom) to upper/mid-thigh | Solo chorus dance moves, dynamic turns, choreo match-cuts |
| **`FULL-GROUP`** | Crisp 2–5+ member formation (never distant blurry stadium specks!) | Synchronized chorus drops, dance breaks, MV wide-choreo payoffs |
| **`EDITORIAL-STILL`** | High-res (`>=1000px`) official concept/magazine photo (zero watermarks) | `1-1-2` pre-beat intro bursts & 1-beat visual snare ghost-notes |

---

## 3. Pacing, Rhythm & Structural Templates (`1.0x` Real-Time)

### A. High-Concentration Short-Form TikTok / Reels Edit (`35–50s` Sweet Spot — DEFAULT)
Ideal for maximum hype density, zero second-chorus repetition, and instant replayability:
1. **0–5s (Scroll-Stopper / Whiplash Fakeout Hook):** Instant bright Frame-0 (`fade_in=0.0`) — either a crisp `1-1-2` concept burst OR a **Cute-to-Savage Fakeout** (`~1.5s` sweet smile/heart over dreamy chords → DJ `scratch` + glare snap → 3 rapid 6-frame glitch flashes on metallic `tick`s → `100–120 ms` dead-silence vacuum → nuclear 808 slam into quarter-note `0.45–0.50s` syllable-locked hammer cuts!).
2. **5–17s (Pre-Chorus Build & Underwater Countdown):** Smooth `500 Hz` underwater LPF `muffle` + `text-behind` AI rotoscope + 4-beat countdown (`5–4–3–2` with metallic `tick`s and dark tonal sub-synth swell) cutting into an **`85–100 ms` `silence` vacuum pocket** right before the drop.
3. **17–46s (Single Explosive Chorus → Seamless Splice → Drum Break & Final Dance Break):** Skip redundant Chorus 2 via an exact beat-locked `8 ms` audio crossfade directly into the Bridge/Stomp Drum Break/Final Dance Break! Cut heavy drops to a dynamic **`2-2-1-1-2` rhythm** (`2b – 2b – 1b – 1b – 2b SLAM`, NEVER uniform `2s` blocks!), weave in a 5–6 shot **AI Eye-Lock** rapid match-cut run, **1** synchronized `fg-overlay` or anchored 1-beat `stack2` member-roll, and stacked GPU drop impacts.
4. **Final 2–3s (Climax Hit → Official 4K Logo Dissolve Outro):** Land the final signature move/glare/pose right on the last beat boom, then smoothly dissolve (`0.25–0.35s`) into the **official clean 4K group/era logo card** (pulled from the MV/Performance Video, gentle `0.96→1.05x` zoom-in + velvety GPU Deep Glow) fading cleanly to black as the dark hall `reverb_hit` decays to silence.

### B. Full-Song Group Showcase (`2:00–3:30`)
- Rotate fairly across **all group members** (matching each member's actual lines during verses/bridges, and weaving everyone together via choreo-synced match-cuts and crisp `FULL-GROUP` dance breaks during choruses).
- Group lighting palettes into cohesive **4–8 bar chromatic chapters** (bright daylight/studio → vivid neon/concert → cinematic MV climax) instead of shuffling random lighting every 2 seconds.
- Keep kinetic punctuation (`whip_v`, `whip_h`, `flash`, `drop_kick`, `1-1-2` still bursts, `stack2` splits) strictly to **`~15–25%` of cuts** so crisp `1.0x` hard cuts remain the clean backbone.

---

## 4. Multi-Panel & Transition Guidelines (SFW Vertical)

- **Canvas-Native Splits Only**: On `9:16` (`1080x1920`) or `3:4` (`1080x1440`), use **`stack2` ONLY** (borderless top/bottom, head-safe `--top-cy 0.28 --bottom-cy 0.28`, always verified with `--panel-qa`). Never cram 3 narrow vertical strips into portrait.
- **No Bobble-Head Stacking**: Both panels in `stack2` must read as two distinct, head-safe compositions (e.g., two different members dancing in sync, or an anchored member-roll drum fill cycling through all group members on consecutive beats).
- **Zero Mid-Video Black Screens on Upbeat Pop**: Only use `type: "blackout"` if the audio track itself has a genuine silent dropout; on continuous upbeat tracks, use a `1`-beat `MACRO-POV` anticipation cut slamming into `flash + drop_kick` or `whip_v`/`whip_h`.

---

## 5. Viral Polish: Sound Design, GPU VFX, Eye-Lock & AI Roto (Opt-In)

When elevating a `1.0x` edit from "clean" to "viral TikTok showcase," deploy the 4 pro engines surgically so they amplify the music rather than cluttering the frame:
- **Sound Design (`mix_audio_fx.py`)**: Create massive perceived drop punch (`+8–10 dB` muffle-to-drop leap) by pairing an underwater LPF `muffle` (`~500 Hz`, `-3.5 dB`) + warm dark **tonal `riser`** (`style: "tonal"`, zero harsh white-noise hiss!) + an **`80–120 ms` dead-silence `silence` vacuum** right before nuclear drops, snapping into a dynamic **`bass_boost`** (`+3 dB <=95 Hz`) + punchy `sub_drop`. **Skip synthetic swipe/swish `whoosh` spam** (it can sound plasticky on crisp pop masters) — stick to vinyl `scratch`, metallic `tick`/blade-cocks, tucked DSLR `shutter` clicks (Eye-Lock & `stack2` beats), heavy 808 `sub_drop`s, and dark hall `reverb_hit`s.
- **GPU Shader Transitions & Stacked Drop Impacts (`gpu_compositor.py`)**: Apply velvety **Deep Glow** (`--glow 0.28–0.34`, `--grain 0.02–0.025`) globally. On nuclear bass drops and drum stomps, **stack overlapping events at the exact same timestamp `t`** (`DOUBLE HDR flash` + `zoom_in` + `DOUBLE S_Shake:heavy` + `chroma: 0.95–1.0`) so heavy beats physically slam the screen — while leaving Eye-Lock runs and clean verses crisp and unblurred.
- **Eye-Lock Match-Cuts (`ai_track.py --mode eye-lock`)**: Pin every member's eyes to the **exact same `--target-eye 0.50,0.34` AND identical `--eye-scale`** (matched to the tightest 16:9 crop floor, e.g., `0.215`, with `--lock-roll --border-mode cover`) across `4–6` rapid `1.0x` cuts so interocular width stays within `±2%`. Always render Eye-Lock cuts as **pure hard-cuts** (zero zoom/whip blur) so the pupil lock hits like hypnosis.
- **AI Portrait Rotoscoping (`roto_fx.py`)**: Keep every roto moment intentional and crisp — e.g., `--mode text-behind` (clean 1–2 word title/lyric sliding behind the dancer's raised arms/hair on dark/backlit walls), `--mode clone-popout` (luminous silhouette peel right on the main chorus drop), or `--mode fg-overlay` (floating a synced solo member in 3D depth over a `stack2` split). Always inspect `--panel-qa` to verify text margins, readability, and clean hair edges.

---

## 6. Quality & Anti-Pattern Reject List

Reject or re-cut immediately if ANY of the following appear:
- **Any slow-mo (`<1.0x`) or `velocity_ramp`**: Violates the real-time TikTok energy law.
- **Anatomical fetish zooms / headless torso crops / sexualized framing**: Belongs strictly outside this skill.
- **Distant blurry stadium wide cams or upscaled mush (`upscale > 1.15x`)**: Even on group shots, faces must be crisp and clearly readable (pass `--strict-res` and visually inspect `triage_sheet.jpg` & `qa-hq`).
- **Anatomy slicing**: Slicing eyes, forehead, mouth, or chin at the top border of a clip or inside a `stack2` panel.
- **Dark/blurred/faded-in Frame 0** (`fade_in` must stay `0.0`), unintended black frames (`blackdetect d=0.001`), watermarks/broadcast bugs, or >25% FX spam.
