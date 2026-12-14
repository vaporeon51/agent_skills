# High-Taste K-Pop Fancam Clipping Rubric & Case Studies

*Ensemble synthesis of 3 independent empirical studies across 180+ adult-only K-pop clips (`N=135` quantitative cohort study, `n=18` focal-zone audit, `n=27` within-set Winner-vs-Loser paired autopsy, and a 10-clip single-fancam reference set).*

---

## 1. Empirical Technical Baseline (Winners vs Flops)

| Metric | Elite / Top-Upvoted | Top-Reacted | Low-Scoring / Downvoted | Actionable Takeaway |
|---|---:|---:|---:|---|
| **Portrait Orientation** | **95%** (`0%` landscape) | **98%** (`0%` landscape) | 84–85% (`10%` landscape) | Portrait/square is mandatory; never leave uncropped 16:9. |
| **Duration Median (IQR)** | **5.35s** (4.3–7.4s) | **5.71s** (5.1–7.3s) | 6.29–6.89s (bloated or `<3s`) | Tight loops beat rambling cuts; `3.5–5.5s` snappy or `5.5–9.0s` slow-mo/arc. |
| **60fps (`>=56fps`)** | **70–72%** | **53–61%** | 38% (15–18% `<=25fps`) | High FPS preserves bounce, hair-whip, and skirt physics. |
| **Median Bitrate** | **2.06–2.21 Mbps** *(at 480p)* | **2.13 Mbps** *(at 480p)* | **1.13–1.66 Mbps** | `<1.5 Mbps` creates macroblock mud; target `5–10 Mbps` at 720p. |
| **Silent Loop (`-an`)** | **98%** | **100%** | 95% | Silent H.264 MP4 (`yuv420p`, `+faststart`) is the universal format. |

> **Crucial finding from paired Winner vs Loser autopsies**: In paired same-set winners vs 0-up flops (`18 up` vs `0 up` and `15 up` vs `0 up`), resolution and 60fps were **identical**. 100% of the gap came from **focal hook, unobstructed framing, eye contact, and loop pacing**.

---

## 1B. Empirical Optical-Quality Gate & Wide-Probe Scouting (`probe_fancams.py`)

Source bitrate does **not** measure optical sharpness (soft/hazy broadcast or handheld 4K streams at `17–20 Mbps` smear into mush at 1:1, while crisp DSLR/mirrorless fansite 4K60 streams at `6–18 Mbps` hold razor-sharp hair/skin detail). Raw Laplacian/Sobel metrics also get fooled by periodic dot-matrix LED stage walls.

`scripts/probe_fancams.py` computes LED-wall-filtered `256×256` subject-tile optical metrics (median of native-4K probe frames — 2 frames `45s,105s` by default for polite YouTube probing, 3 frames `25%/50%/75%` for `--local` — inside center ROI `x=[0.25..0.75], y=[0.15..0.80]`, preferring YCbCr skin tiles, p75 across tiles) and outputs sorted `triage_sheet.jpg` sheets with `1:1 NATIVE 360px` zoom insets:

| Verdict | Exact Empirical Gate | Permitted Shot Scales |
|---|---|---|
| **`PASS`** *(Green)* | `>=2160p @ >=50fps`, `FSNR >= 35.0`, `FFT_D >= 0.040`, clean lighting & contrast | **ALL shots**: `HERO-3Q`, `BUST-CU`, `MACRO-POV`, and compilation `FOCAL-PUSH`. |
| **`WARN`** *(Amber)* | Passes resolution/FPS & reject floor, but `FSNR < 35.0` OR `FFT_D < 0.040` OR hazy (`P5 >= 38` AND (`DCP10 >= 18` OR `DR < 155`)) | **`HERO-3Q` downscaled `>=1.6x` ONLY.** Ban tight `BUST-CU` / `MACRO-POV` / `FOCAL-PUSH`! |
| **`REJECT`** *(Red)* | `<2160p` or `<50fps` OR backlit/crushed (`DK% >= 0.65` AND (`SKN_Y < 60` OR (`FG50 < 30` AND `BG75 > 1.5*FG50`))) OR soft/noisy (`FSNR < 20.0` OR `FFT_D < 0.025` OR (`MSR < 1.16` AND `FSNR < 25.0`)) | **Discard immediately** before downloading full videos. Also discard modest/cute outfits on sight from `triage_sheet.jpg`. |

- **Prefer DSLR/mirrorless close-up fansite 4K60** (`PASS`) over hazy broadcast cams.
- **Wide-Probe → Hard-Gate**: Pre-filter candidates via `--flat-playlist` first, then probe **15–20 candidate URLs** sequentially (`--workers 1 --stagger 3.5`, default 2 frames `45,105`, ~4 min, daily anonymous-safe), and download only surviving `PASS` (and selectively `WARN` for wide `HERO-3Q`) sources.
- **Reject Distant Multi-Member Wide Cams on Sight**: Even when a full-group stadium/arena wide cam scores high overall `FSNR` (from sharp LED walls or rhinestone speculars), if individual performers occupy `< 40–45%` of frame height their faces and skin are soft distant specks — reject on `triage_sheet.jpg` and never mix distant group cams with close-up solo DSLR fancams or deep-zoom into them.

---

## 2. The 5 Focal-Zone Playbooks (4K Scan Cues, Framing & Speed)

Empirical distribution across independent top-ranked clips:

| Focal Zone | Primary Hook | Secondary Hook | Total Presence |
|---|---:|---:|---:|
| **1. Butt / Hips / Thighs / Back-View Curves** | **39%** (#1) | 17% | 56% |
| **2. Face / Gaze / Micro-Expressions** | **22%** | **56%** (#1 multiplier) | **78%** |
| **3. Full-Body Curve / Outfit Texture / Floorwork** | **17%** | 44% *(outfit boost)* | 61% |
| **4. Chest / Cleavage / Décolletage & Bounce** | **11%** *(100% in holiday corset set)* | 22% | 33% |
| **5. Arms-Up / Underarms ("Pits") / Midriff / Waist** | **11%** | 39% | 50% |

### Playbook A — Butt / Hips / Thighs / Back-View Curves (#1 Primary Hook — `HERO-3Q`)
- **4K Scan Cues**: Walking away across stage in tight denim/leather/hot-pants; 180° turn-around into rear hip sway or bent-over/arched stance; pleated mini-skirt flare on a dip or pivot; **3/4 front-rear or rear-3/4 hip-pop bounce** where direct lens-lock smile/lookback and arched lower-back/glute silhouette coexist in one tight frame; hair-whip spin into arched hip-pop + **over-the-shoulder lookback smirk**; tight shorts with clean glute-hem contrast or wet festival skin.
- **Aspect Ratio & Crop Box**: **`3:4` (`0.75`)**, **`2:3` (`0.67`)**, or **`9:16` (`0.56`)** (or ultra-narrow **`1:2` (`0.48–0.50`)** for pure rear curves). Wider `3:4` / `2:3` often breathes better than skinny `9:16` for wide hips, flared arms, and mid-thigh S-curve framing without pinching elbows or hair fans.
  - *Simultaneous face + curve density (`HERO-3Q`, top-performing standing default)*: Full head with **`~10%` safe headroom** (zero forehead/eye slicing; raised hands freely exit top border — never zoom out `20%` just to keep fingertips inside frame!) down to **upper-to-mid thigh** (at lowest, just above the knee — **never show shins, calves, or ankles**). Face sharp in top third, shorts/skirt hemline anchored around **`65–82%` from top**.
  - *No-Slice Anatomy Rule & Headless Boundary*: **NEVER slice through eyes, nose, mouth, or chin** on any frame! Keep the narrow standalone rear-curve exception ONLY when active glute/thigh sway or skirt-flare fills **`>55%`** of frame (cropped cleanly below shoulders or keeping full head). **Disembodied/static headless torso or chest meat-crops are banned standalone** — rare contextual headless waist/hip `FOCAL-PUSH` inserts belong strictly inside `fancam-compilation-editor`, cut **strictly below the shoulders** (zero chin/mouth anywhere in top `15%` across all frames!) and ONLY from `PASS` (`FSNR >= 35`) sources.
- **Speed**: **`1.00x` (`60fps`)** for high-energy rhythmic hip-pop bounce + direct smile (`3.0–5.5s`); **`0.70x–0.75x` (`42–45fps`)** or exact **`0.50x` (`30fps` 2:1 cadence)** for dramatic spins, skirt flares, and flying hair (`5.5–9.0s`). Never slow-mo static poses or 30fps sources.

### Playbook B — Face, Gaze & Micro-Expressions (#1 Force Multiplier — `MACRO-POV` / `BUST-CU`)
- **4K Scan Cues**: Direct lens lock-on; downward-chin upward-eye smirk; heavy-lidded parted-lip / "bedroom eyes" tilt + hand tracing face/neck/collarbone; over-the-shoulder lookback mid-turn; ending-fairy heavy breathing + wink + lip-bite/tongue-flick; coy head-tilt melting into radiant open smile.
- **Aspect Ratio & Crop Box**: Tight **`MACRO-POV`** (eyes/lips/collarbone) or **`BUST-CU`** (`2:3`–`3:4` / `0.67–0.75`, or `9:16` when bare midriff/collarbone/outfit adds value). Top: tight on crown (grazing hair top); Bottom: collarbone/mid-chest/corset line or hipbone. Place eyes along the **top `25–30%`** line.
- **Speed**: **`0.50x` (exact 2:1) or `0.70x–0.75x`** slow-mo for active hair-off-face reveals and deliberate chin-to-profile turns; **`1.00x` (`60fps`)** for playful winks, smiles, and snappy `3.0–5.0s` gaze micro-loops (over-slowing a smile or held pose turns it vacant/frozen).

### Playbook C — Chest / Cleavage / Décolletage & Bounce (`BUST-CU`)
- **4K Scan Cues**: Slightly elevated front fancams looking down onto off-shoulder/strapless/sweetheart corsets, halters, or summer water-festival tops; forward bends or head-dips rising back up; vertical bounce/jump choreo or arm-raises pulling bustier straps taut; hair-flip/spin reveals whipping hair clear of the neckline; slow 180° walk-past (`front cleavage -> side bust profile -> bare back`).
- **Aspect Ratio & Crop Box**: Face-anchored **`BUST-CU`** at **`2:3` to `3:4` (`0.67–0.75`)** — wider than 9:16 so shoulders, cleavage depth, and flung hair aren't pinched. Top: tight on crown (keep the face in frame — never export a disembodied static headless chest crop standalone!); Bottom: waist/ribcage (bust/gown focus) or upper-thigh (short corset dress / lean-forward). Use **`9:16`** only when mini-skirt flare + thighs are an equal co-hook (as in the holiday velvet-corset reference set).
- **Speed**: **`0.50x` (exact 2:1) or `0.70x–0.75x`** slow-mo for forward dips, hair-flip reveals, and bounce-decay hang-time; **`1.00x` @ 60fps** for nonstop rhythmic bounce grooves (`3.5–7s`).

### Playbook D — Arms-Up / Underarms ("Pits") / Shoulders / Midriff / Waist
- **4K Scan Cues**:
  - *Pits & arms-up*: Hair-tying with both elbows raised behind head in sleeveless/tank/halter tops under clean overhead lighting; V-arm choreo raises; hands-behind-head hourglass hip sway; high single-arm hair sweeps.
  - *Midriff & waist*: Low-rise jeans/shorts + asymmetric or high-cut crop top during deep back-arch, hair-flip, or side hip-pop exposing ribs, waist cinch, and navel.
- **Aspect Ratio & Crop Box**:
  - *Both-arms-up / hair-tying pits*: **`1:1` square (`1.00`)** or **`4:5` (`0.80`)**, crown to mid-chest — the wider frame keeps **both raised elbows and clean underarms** fully inside the box without zooming out.
  - *Midriff / waist S-curve*: **`2:3` (`0.67`)**, crown to upper-thigh, placing exposed stomach/waistline at `50–65%` vertical height.
- **Speed**: **`1.00x` @ 60fps** for candid livestream/stage hair-tying (natural tactile motion); **`0.50x` or `0.70x–0.75x`** slow-mo for active choreo back-arch / hair-flip midriff reveals.

### Playbook E — Full-Body Curve, Outfit Texture & Floorwork
- **4K Scan Cues**: High-contrast tactile styling (glossy leather, sequin/velvet micro-mini on dark stage, waist-cutout bodysuit + thigh-high boots, thigh garter straps, wet water-festival fabric); reclining/kneeling floorwork with arched back and leg-lifts; 360° profile strut (`rear -> knee-lift side -> front`); wide-stance bent-forward body-roll; dramatic chiaroscuro rim-lighting or warm lens flares.
- **Aspect Ratio & Crop Box**:
  - *Standing silhouette / thigh-high boots*: **`3:4`**, **`2:3`**, or **`9:16`**, crown (`0–4%` headroom) to upper-to-mid thigh by default; extend down to mid-calf **only** when thigh-high boots or leg-kicks are explicitly the primary focal point (still trim shoes/stage floor clutter).
  - *Reclining / diagonal floorwork*: **`1:1` (`1.00`)** (or tight vertical `9:16` if shot close) — never leave 40% empty ceiling above a floor pose.
- **Speed**: **`0.50x` or `0.70x–0.75x`** slow-mo for active struts, S-curve arches, and floor rolls; **`1.00x` @ 60fps** for energetic bodysuit hip-sways and walk-toward-camera strides.

---

## 3. The 7 Proven High-Taste Moment Archetypes

When scanning a coarse contact sheet, actively hunt for these 7 repeating patterns:
1. **Delayed Back-to-Front Reveal** *(highest replayability)*: 70–85% anticipation facing away or 3/4 profile (hip sway, walk, hand-through-hair) -> 15–30% spin/glance payoff into camera (e.g., holiday velvet-corset 7.8s turnaround, black bodysuit turnaround combo, over-the-shoulder lookback spins).
2. **Hair & Fabric Physics Suspension**: Hair whipping into a mid-air fan, flared velvet/pleated skirt billowing on a turn, open coat/ribbon trailing in slow-mo — cut around **peak kinetic hang-time**.
3. **Sculptural Body-Line & S-Curve Geometry**: Controlled profile S-curve wave, arched back/collarbone line, hands-behind-head hourglass sway, crouched rise, or hands-on-thighs hip roll.
4. **Micro-Expression & Gaze-Shift Contrast**: Emotional polarity inside one clip — coy/half-lidded/off-camera shifting into direct lens-lock smirk or beaming smile.
5. **Poised Stillness & Candid Unawareness**: Only works when ultra-crisp & glamorous — unhurried breath, lowered lashes, sculptural chin-to-profile turn exposing neck/collarbone, or candid hair-tying.
6. **Chiaroscuro Lighting & Specular Drama**: Dark/monochrome/bokeh backdrops with rim-lit leather/velvet, cyan/magenta backlight, or warm stage flares creating strong figure-ground pop.
7. **Infectious Kinetic Groove (Real-Time 60fps)**: Rhythmic chest/shoulder bounce or walk-toward-camera stride with unbroken charismatic eye contact.

---

## 4. The 100-Point Candidate Scoring Checklist

Score every candidate `3.5–9.0s` window before downloading 4K slices.
**Export cutoff: `>= 75 / 100` — ZERO PER-CAM QUOTAS.** A fancam contributes **`0–5` peak-only clips** purely on genuine adult sexual heat (if a cam only has 1 killer peak, take 1; if 0, drop it — NEVER pad to hit a quota!).

> **Strict Adult Sexual-Heat Floor**: Even the lowest usable tier (`heat_tier: 1`) MUST be a **Sultry / Seductive Tease** (bedroom gaze, parted lips, lip-bite, slow shoulder/collarbone caress, teasing body silhouette — 100% sexually charged). **Explicitly BAN / 0-score**: cute waving, polite smiling, stiff mic singing, aimless walking, and dark unreadable backlit silhouettes.

### A. Primary Physical / Sensual Hook (`0–40 pts`, plus `+5` combo bonus if 2+ hooks chain cleanly, capped at 40)
- **Butt / Hips / Thighs / Back-View (`0–40`)**: Skintight shorts, bodycon, or flaring pleated mini-skirt + arched lower back / bend-over / hip-pop / side-profile glute curve / high thigh lift.
  - *Mandatory Back-View Rule*: Must include either active curve physics (sway/arch/skirt flare) OR an over-the-shoulder glance-back / turnaround reveal. Pure faceless stage-walking = **max 8/40**.
- **Chest / Cleavage / Bounce (`0–40`)**: Deep neckline/corset/bikini/sheer or fitted top + visible 60fps vertical/lateral bounce physics OR elevated-angle lean/dip cleavage pop OR arms-up/strap-tug framing.
  - *Static Penalty*: Subtract **-15** if completely static with zero bounce, lean, or torso twist.
- **Underarms ("Pits") / Arms-Up / Midriff / Waist (`0–40`)**: Sleeveless/crop/halter/off-shoulder with both arms raised overhead or hands-behind-head exposing smooth underarms, lifted bust, and unobstructed hourglass waist/abs/hip line.
- **Face / Gaze / Micro-Expression / POV (`0–40`)**: Direct lens lock, parted lips, sultry smirk, wink, tongue-flick, slow eye-roll, or POV lean-in with an **unmistakable expression transition**. Blank talking/chewing or sunglasses hiding eyes = **0/40**.
- **Legs / Walk-Toward-Camera Stride (`0–35`)**: Rhythmic forward stride in mini-skirt/shorts/boots with simultaneous bounce + thigh crossover + trailing coat/jacket + direct eye contact.

### B. Kinetic & Loop-Craft Score (`0–25 pts`)
- **`+8`**: Passes the **Frame-0 Poster Rule & 0.5-Second Scroll-Stopper Test** (exact Frame 0 `t=0.00s` is bright/well-lit, sharp, open-eyed/clean-silhouette, unobstructed; Frames `F01–F03` show motion in flight OR charged eye contact + ruthless `94–99%` standing fill).
- **`+7`**: Tight standalone duration matched to archetype (`3.0–5.5s` snappy single-beat OR `5.5–9.0s` slow-mo / closed-arc combo — never inflated to `10s+`) with **zero dead transitional frames**.
- **`+5`**: Addictive loop seam (pose-match turnaround, periodic phase match, or clean `0.35–0.60s` post-climax settlement hold).
- **`+5`**: Optimal speed/FPS cadence (60fps `1.00x` realtime for bounce/stride/smiles; clean `0.70x–0.75x` or exact `0.50x` 2:1 native slow-mo strictly from 60fps on active physics — never static holds, never 30→15fps stutter).

### C. Framing, Outfit & Visual Polish (`0–20 pts`)
- **`+7`**: Focal-zone-adapted portrait/square crop (`3:4`/`2:3`/`9:16`/`1:2`, `4:5`, or `1:1`) obeying the **No-Slice Anatomy Rule** (full head + `~10%` safe headroom verified against `qa-hq`'s `y=10%` dashed guide — zero sliced eyes/nose/mouth/chin; raised hands freely exiting top; bottom cut at upper-to-mid thigh; zero joint chops); **dynamic gimbal centering** keeping the torso centerline inside the middle **`35%–65%` horizontal band** across all frames.
- **`+5`**: Outfit texture/skin contrast & clean stage lighting (clear subject-to-backdrop separation; no haze washout or backlit dark shadow burying face/skin).
- **`+5`**: **Tight dominant solo focus** (zero foreground co-member/male dancer splitting attention; remember **tightness beats empty stage** — never zoom out 20% chasing empty margins at the expense of subject scale or sharpness).
- **`+3`**: **True optical 4K sharpness (`PASS: FSNR >= 35, FFT_D >= 0.040`)** for tight crops (or `>=1.6x` downscaled `HERO-3Q` on `WARN` sources), verified on `make_grid.py --mode qa-hq`'s `1:1 NATIVE 360px` panel & `render_clip.py` `Optical QA`.

### D. Connection & Physics Multiplier (`0–15 pts`)
- **`+10`**: Direct camera eye contact, over-the-shoulder lookback, or intentional flirty performance energy.
- **`+5`**: Secondary motion physics — hair-whip fan, pleated/velvet skirt flare, coat/ribbon billow amplifying the primary beat.

### E. Hard Penalty Deductions (Subtract Immediately)
- **`-30`**: **Cute/boring/non-sensual filler** (cute waving, polite smiling, stiff mic singing, aimless walking, dark unreadable backlit silhouettes), zero-motion still-photo slideshows, slow-mo on a static pose, OR **30→15fps frame-duplicated slow-mo stutter**.
- **`-25`**: **Anatomy slicing** (slicing through eyes, nose, mouth, or chin at the top border), uncropped creator watermarks, broadcast channel bugs, burned-in subtitles, or promotional text.
- **`-25`**: Dark/black/blurred/mid-blink Frame 0 (`t=0.00s`), OR face/focal-zone occlusion (forearms, elbows, mic, or hair blob blocking for `>25%` of frames).
- **`-25`**: Disembodied/static headless torso or chest meat-crop standalone (outside the narrow `>55%` active rear-curve exception), OR tight `BUST-CU`/`MACRO-POV` cropped from a soft `WARN`/`REJECT` source (`FSNR < 35`).
- **`-20`**: Male backup dancer or cropped co-member intruding in foreground / splitting focus.
- **`-20`**: **Off-center / static-crop edge-hugging** — torso pushed outside the `35%–65%` horizontal center band with `>30%` empty stage opposite (automatic Visual QA fail; fix with `--auto-track`).
- **`-15`**: **Loose standing crop or soft digital upscale** — excessive `>10%` headroom, unnecessary shins/calves/ankles showing on non-boot hooks, or `upscale > 1.15x` from a distant tripod source.
- **`-15`**: Abrupt cut *before* peak payoff settles, OR bloated `>9–10s` standalone duration padded with filler steps.

---

## 5. Slow-Motion Taste Matrix & Loop-Seam Mechanics

> **Empirical Slow-Mo Rules**: (1) **Zero static holds in slow-mo** — reserve slow-mo strictly for active physics (spins, hair fans, skirt flares, body rolls, forward dips, bounce decay). (2) **Zero 30→15fps frame-duplicated stutter** — slow-mo ONLY from native 60fps sources (never slow-mo a 30fps video to 15fps!). (3) **Clean cadences beat uneven pulldown** — prefer **`1.00x` (60fps)**, **`0.70x–0.75x` (42–45fps)**, or exact **`0.50x` (30fps, clean 2:1 cadence)** over uneven `0.55x–0.60x` (`33–36fps`) pulldown, which judders noticeably inside 60fps playback/compilations.

| Speed (from 4K60) | Native Output FPS | When It WINS | When It FAILS |
|---|---:|---|---|
| **`1.00x` Real-Time** | **60 fps** | Rhythmic hip/chest bounce, 3/4 face+curve grooves, walk-toward-camera strides, playful winks/smiles, percussive hits, candid hair-tying. | Ultra-brief 0.5s hair-whips or turns that flash by too fast to savor. |
| **`0.70x–0.75x` Clean Gentle Slow-Mo** | **42–45 fps** | **Preferred gentle slow-mo**: Continuous multi-beat choreography phrases, turnarounds, and hair/skirt sweeps wanting silkiness without killing groove or causing heavy pulldown judder. | Rapid comedic/playful facial expressions or already-held poses. |
| **`0.50x` Exact 2:1 Heavy Slow-Mo** | **30 fps** | **Preferred dramatic slow-mo (clean 2:1 cadence on 60Hz/60fps)**: Dramatic spins, crouch-to-rise reveals, intense forward-dip bounce decay, flared skirt billows, wet hair tosses, S-curve arches. | Low-motion or static held poses (freezes into a slideshow). |
| **`0.55x–0.60x` Uneven Pulldown** *(avoid)* | `33–36 fps` | Only tolerable as a standalone silent loop when `0.50x` feels too heavy and `0.70x` feels too fast. | Inside 60fps timelines/compilations (uneven frame-duplication judder) or on slow/static holds. |
| **`<0.40x` (FORBIDDEN)** | `<24 fps` | **Never use** — crosses the sluggishness floor; feels syrupy/choppy and exposes optical-flow artifacts if interpolated. | Always. |

### Exact Cut-Timing & The 3 Most Addictive Loop Seams
- **Beat-In (Pre-Roll) & Frame-0 Poster Compatibility**: Start **`0.25–0.45s` BEFORE** the main impulse (inhale, coil, hair starting to lift, shoulder leading the turn). Frame 0 (`t=0.00s`) does not need to spoil the climax peak, **but Frame 0 itself MUST be bright/well-lit, sharp, open-eyed/clean-silhouette, and unobstructed** (never black, blurred, mid-blink, arm-blocked, or `1.5s` of dead standing) because Discord/HTML5 embeds freeze on Frame 0.
- **Beat-Out (Post-Roll Settlement)**: Hold **`0.35–0.60s` AFTER** the climax lands (let chest rebound finish, hair settle, skirt drop, or smile register). Never cut right on the peak frame.
- **3 Gold-Standard Loop Seams**:
  1. **Closed-Arc Pose Match**: Start and end in nearly identical orientation (`front smile -> turn back -> whip back to front smile`, or `standing -> bend -> rise`) so the reset feels seamless.
  2. **Periodic Phase Cut**: Cut on matching stride/sway phase (`left-right` hip sway or bounce trough) for an endless hypnotic trance.
  3. **Payoff-Hold Snapback**: For POV/expression/reveal clips, hold `0.4–0.6s` on the climax smirk/smile so the brain gets an afterimage right before snapping back to setup.

---

## 6. Within-Set Winner vs Loser Autopsies (Empirical Proof)

### Case Study 1: Holiday Velvet-Corset Set (10-Clip Single-Fancam Reference Set)
All 10 clips came from the same slightly-elevated 4K60 vertical/cropped holiday velvet-corset stage fancam (`480x854`, 60fps, silent, `1.9–4.4 Mbps`). Why the set hit — and why the **7.8s closed-arc winner beat its 14–20s bloated siblings**:
- **Why the whole fancam works**: Slightly elevated camera angle + off-shoulder white-fur-trimmed velvet push-up corset turns every bounce, lean, and arm raise into simultaneous cleavage depth, waist cinch, and flared mini-skirt physics.
- **`#1 WINNER — 7.8s Closed-Arc Turnaround` (`7.78s`, 5 up — beat its 14s sibling!)**: Half the length of the 14s chorus dump, **100% solo isolation** against a clean purple/blue gradient, tight crown-to-mid-thigh crop (`~3%` headroom), and a **textbook 3-act closed-arc reveal**: front smile/cleavage -> 180° pivot into 3/4 back hip-sway holding the flared skirt -> whip back to front with long dark hair suspended horizontally + radiant smile + cleavage bounce, looping cleanly back to Frame 1.
- **`Bloated 14s Chorus Sibling` (`14.07s`, 3 up, 227 reacts)**: Triple-hook chorus phrase (wide raised arms lifting bust + tilted-head half-lidded smiles + rhythmic skirt flare + warm lens flare), **but** 2x longer than optimal and backup dancer legs sit behind her right shoulder. *Better cut*: extract the tight `5.5s` peak (`4.10s` source at `0.75x`) with `--auto-track` to crop out the backup dancer completely.
- **`10s Jump-Bounce Sibling` (`10.20s`, 3 up)**: Explosive double-arm V-raise jump/bounce opening, slightly diluted by length and mic crossing chest near the end.
- **`18s Co-Member-Crowded Sibling` (`17.95s`, 3 up)**: Overlong + a co-member cropped awkwardly beside her for 75% of frames.
- **`SET LOSERS — Crowded 12s Siblings` (`11.77s`, 0 up & `12.47s`, 0 up)**: Identical performer, outfit, and technical specs, killed by **other members/dancers crowding 30–40% of the frame**, cluttering silhouette and splitting attention.

### Case Study 2: Exact Same-Set Winner vs 0-Up Loser Pairs (6 Stage Archetypes)
1. **Black Bodysuit Turnaround Combo vs Arm-Occluded Flop — `18 up` vs `0 up` (identical `474x854 @ 59.94fps`)**:
   - **WIN (`5.91s`)**: Clean 3-act combo — side-profile arch -> full rear tight booty shorts -> turnaround arms-straight-up bust/midriff/face reveal.
   - **LOSE (`5.14s`)**: Crossing forearms/fists block face & chest (`F1–F8`), then blurry head-down hair blob (`F10–F13`), ending mid-recovery.
2. **Pleated Mini-Skirt Bend-Over + Lookback vs Faceless Mic-Adjust Walk — `15 up` vs `0 up` (identical `480x854 @ 60fps`)**:
   - **WIN (`8.47s`)**: Double bend-over pleated mini-skirt flare revealing glute curve + playful over-the-shoulder smile in between.
   - **LOSE (`3.97s`)**: 100% faceless back-turned walk fiddling with mic pack in front of dark scaffolding — zero arch, zero flare, zero glance.
3. **Open-Robe Walk-Toward-Camera Stride vs Static Low-Bitrate Lean — `10 up` vs `0 up`**:
   - **WIN (`3.88s`, `476x854`)**: Hypnotic walk-toward-camera bounce/stride in open robe + sports bra/shorts + locked direct eye contact.
   - **LOSE (`5.88s`, `356x640`, `279 kbps`)**: Good leaning cleavage wasted by near-zero motion (glorified JPEG), looking down (zero eye contact), and mushy low bitrate.
4. **Summer Water-Festival Bikini Stage vs Dancer-Crowded Letterbox — `7 up` vs `0 up`**:
   - **WIN (`4.20s`, `554x854 @ 59.94fps`, `5.7 Mbps`)**: Ultra-crisp tight waist-up portrait, nonstop 60fps bounce + wet hair toss + arm-behind-head + direct gaze.
   - **LOSE (`8.76s`, `854x396` 2.16:1 landscape)**: Extreme letterbox strip + two giant male dancers' heads/hands dominating the foreground + no eye contact until 6s in.
5. **Hands-Behind-Head Hourglass Sway vs Arm-Blocked Early Cut — `6 up` vs `0 up` (identical `474x854 @ 59.94fps`)**:
   - **WIN (`8.93s`)**: Dramatic hair-whip rise into 5 full seconds of unobstructed hands-behind-head hourglass hip sway + beaming smile.
   - **LOSE (`5.79s`)**: Arms blocking face/chest (`F1–F6`) + burned-in YouTube title + **cut right as she finally hits the arched hip-pop climax (`F15–F16`)**.
6. **Overhead Motorcycle Pose vs Frozen BTS Shot — `6 up` vs `0 up`**:
   - **WIN (`8.30s`)**: Novel overhead motorcycle straddle showing arched back/hips + deliberate slow head-turn into upward bedroom-eyes stare.
   - **LOSE (`3.83s`)**: Curled-up closed posture hiding torso + frozen behind-the-scenes pose with a yellow cable drifting across the left edge.

### Case Study 3: Downvoted Clips on Top-Tier Performers (What Gets Rejected Even for Viral Stars)
- **Static Cosmetic Ad Graphic (0 up / 1 down)**: Zero-motion promotional product graphic ("glorified JPEG" + burned-in ad text).
- **Casual Off-Camera Clip (0 up / 1 down)**: Zipped tracksuit, awkward chewing, looking off-camera.
- **Subtitled Low-FPS Sunglass Clip (1 up / 1 down)**: Giant burned-in subtitles + sunglasses hiding eyes + choppy 21fps.
- **Landscape / Flat Studio / Face Occlusion Flops**: Uncropped 16:9, severed elbows/floating edge hands, forearm hiding face for 85% of clip, mid-blink open + shouting mouth, `<1.0 Mbps` bitrate mud.
