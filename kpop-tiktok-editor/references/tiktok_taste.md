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

### A. Short-Form TikTok / Reels Hook Edit (`25–55s` Sweet Spot)
Ideal for maximum replayability and zero filler:
1. **0–2s (Instant Scroll-Stopper):** Bright, razor-sharp Frame-0 (`fade_in=0.0`) face/smile/group-pose hook — zero fade-from-black.
2. **2–8s (Build / `1-1-2` Concept Burst or Verse Tease):** Crisp `1-1-2` pre-beat slide burst (`make_photo_burst.py`: `Still A → Still B → 2-beat 1.0x dance hit`) OR 2–3 member-synced verse cuts (`1.5–2.5s` each).
3. **8–35s (Chorus + Dance Break Choreo Match-Cut Payoff):** `flash + drop_kick` drop entry → seamless `sync_choreo.py` outfit & member match-cuts across Studio Choom, MV, Relay Dance, and live stages! Vary cut lengths dynamically (`1`, `1.5`, `2`, `3`, `4` beats — landing on snares & vocal hits, not just Beat 1!). Optionally include **1** clean `2–4s` `stack2` duo/member-roll split at peak energy.
4. **Final 3–5s (Bright Ending-Fairy / Group Outro):** Drop all splits/FX into one pure, radiant full-frame smile, wink, or iconic group ending pose with a crisp `1.0–1.4s` fade-out.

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
- **Sound Design (`mix_audio_fx.py`)**: Use **one** signature underwater LPF `muffle` (`~580 Hz`, `-2.5 dB`) over a `2–4s` pre-chorus build that snaps cleanly to `20 kHz` on the chorus drop + `sub_drop`, paired with auto-synced `whoosh` (whip/zoom transitions) and crisp DSLR `shutter` clicks (on `1-1-2` concept-still bursts).
- **GPU Shader Transitions & Glow (`gpu_compositor.py`)**: Apply subtle **Deep Glow** (`--glow 0.25–0.35`, `--grain 0.02–0.03`) globally for that glassy After-Effects finish, and tag `cut_list.json` drop/chapter boundaries with seamless Mirrored Motion Tile `zoom_in`/`zoom_out`, `whip_left`/`whip_right`, `spin_in`, damped `S_Shake` (`micro`/`drop`), and subtle radial `chroma` (`0.4–0.7`) on **15–25% of cuts max**.
- **Eye-Lock Match-Cuts (`ai_track.py --mode eye-lock`)**: Pin eyes dead-center (`0.50, 0.34`) across `3–6` rapid `1.0x` outfit or member cuts on a catchy chorus hook for instant scroll-stopping hypnosis.
- **AI Portrait Rotoscoping (`roto_fx.py`)**: Keep it iconic and restrained — **1–2 moments per edit max**: e.g., `--mode text-behind` (clean 1–2 word song/group/member title sliding behind the dancer's hair/shoulders on the hook) OR `--mode clone-popout` (luminous silhouette peel right on the main chorus drop). Always inspect `--panel-qa` to verify clean hair edges and crisp typography.

---

## 6. Quality & Anti-Pattern Reject List

Reject or re-cut immediately if ANY of the following appear:
- **Any slow-mo (`<1.0x`) or `velocity_ramp`**: Violates the real-time TikTok energy law.
- **Anatomical fetish zooms / headless torso crops / sexualized framing**: Belongs strictly outside this skill.
- **Distant blurry stadium wide cams or upscaled mush (`upscale > 1.15x`)**: Even on group shots, faces must be crisp and clearly readable (pass `--strict-res` and visually inspect `triage_sheet.jpg` & `qa-hq`).
- **Anatomy slicing**: Slicing eyes, forehead, mouth, or chin at the top border of a clip or inside a `stack2` panel.
- **Dark/blurred/faded-in Frame 0** (`fade_in` must stay `0.0`), unintended black frames (`blackdetect d=0.001`), watermarks/broadcast bugs, or >25% FX spam.
