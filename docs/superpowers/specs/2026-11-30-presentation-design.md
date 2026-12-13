# Presentation design: Industrial Robot Control System

Status: approved by the owner in conversation, 2026-11-30.

## Intent
A 15–20 minute talk to the PLC teacher and the class. Three speakers: Avaz Asgarov, Kazim Mammadli and Punhan
Gulubayli, of Baku Higher Oil School (BHOS), Process Automation Engineering. The deck is visual support while they
speak. A live demo follows the slides.

The message: the team built a complete industrial control system and mastered the PLC, the HMI and the AI.
Everything on screen serves that message.

## Goals
- Show, don't read:
  - one idea per slide;
  - real material: twin renders, filled HMI screenshots, real numbers, videos;
  - animation that explains: flows run, states light up, hotspots step through.
- A strong first impression: the title slide is a never-ending robot loop.
- Numbers sit where they belong (mAP on the vision slide, accuracy on the quality slide, tests on the PLC slide). No
  separate results slide.
- Tools appear in context as logo badges on the slides that use them. No separate tools slide.
- Several embedded videos; the live demo comes after the slides.

## Anti-goals (a slide that does any of these fails review)
- Filler words, marketing sentences, or text that repeats the title or subtitle. Prefer no subtitle at all; body text
  only if it adds a fact the visual cannot show.
- Code listings or code explanations; kinematics maths.
- Empty corners or unbalanced panels; cropped faces; tiny unreadable labels; a dark theme.
- Wrong or invented numbers. Every figure comes from `experiments/results/`, `docs/verification.md` or a fresh
  measurement.
- Names of the team on the title slide. Names go on the team slide only.

## Design system
Palette and type come from the chosen "Launch" preview (`presentation/src/_ref_launch.html`, shots in
`src/_ref/launch-*.png`). The layouts are new: the preview's layouts were rejected.

| Token | Value |
|---|---|
| Stage background | `#DEDCD4` |
| Slide background (putty) | `#ECEBE4` |
| Panel (paper) | `#FAF9F5` |
| Ink | `#0C0C0D` |
| Ink 2 | `#2B2B2D` |
| Muted | `#5F5E59` |
| Hairline | `rgba(12,12,13,.14)` |
| Accent (the only one) | lime `#D9FF5C` / `#C8F03A` |
| Status, used with meaning only | run `#1F9D57`, warning `#E3A008`, alarm `#D2263B` |
| Display font | Bricolage Grotesque 800, tight |
| Text font | Instrument Sans |
| Mono font | Geist Mono, caps, for labels, data and tags |
| Radii | 44 / 30 / 18 px |
| Easing | expo-out for entrances; snap with a small overshoot for moving parts |

Lime is never used as text on light backgrounds: only for fills, highlight swatches, active states and the moving
part.

Signature devices, from the "Control Room" preview, restyled in the Launch palette:
1. **PackML progress rail.** A thin bottom bar drawn as the PackML state chain (Stopped → Resetting → Idle → Starting →
   Execute → Completing → Complete). Each slide maps to a state:
   - title → Idle;
   - opening → Starting;
   - the main body → "Execute · <section>";
   - scenarios → Completing;
   - close → Complete.

   The active state is a lime pill that glides along the bar. The slide counter sits at the right end.
2. **Live PLC tag chips.** Small mono chips that read like CODESYS online values, e.g. `GVL_Bridge.eState = EXECUTE`
   with a status dot. They use real variable names from `plc/src`. Values can tick or flash.

Interaction (on every slide):
- arrow keys, space, click and swipe; `#n` and `#n.s` deep links;
- `?static` renders the final state (for screenshots);
- F fullscreen, B blank;
- **L toggles a laser spotlight** that follows the mouse;
- hover highlights on interactive items;
- click-steps (`data-step`) work forward AND backward;
- leaving a slide pauses its videos and resets its animations; entering replays them.

Sources: when a slide uses an outside fact or asset (dataset, model, logo licence), a small mono line sits at the
bottom left, e.g. "Parts: Google Scanned Objects (CC BY 4.0)".

Footer chrome: the PackML rail and the counter only. No repeated deck title.

## Structure (about 21 slides)

| # | Slide | Main visual | Rail state |
|---|---|---|---|
| 1 | Title: "Industrial Robot Control System", BHOS logo, one short line at most | Full-bleed seamless loop: the camera orbits the dressed cell; the robot waves hello, then picks and places | Idle |
| 2 | What we built | Full-run video (dressed render) with 3 large stat chips | Starting |
| 3 | The system at a glance | Hub: the PLC in the centre, the twin (MuJoCo, OPC UA), camera + YOLOE (Ultralytics/OpenVINO), THX-02 (Hugging Face) and the HMI around it, each with its logo; data flows light up on step | Starting |
| 4 | The journey of one part | Lane flow (twin / vision + AI / PLC), like Control Room slide 2, with animated SVG icons (the belt moves, the lens scans, the robot arm swings) and a part travelling with live chips | Execute · flow |
| 5 | The PLC | CODESYS soft-PLC, Structured Text, object-oriented FBs, one 4 ms motion task; 97/97 PLC tests in simulation | Execute · PLC |
| 6 | PackML | Interactive state machine: states light up on step; modes Production / Maintenance / Manual | Execute · PLC |
| 7 | SoftMotion | Pick close-up video: tracking the moving belt, vacuum grip, drop | Execute · PLC |
| 8 | Which bin? | Animated decision tree (vision valid? → quality → type) into the 6 bins | Execute · PLC |
| 9 | Safety and alarms | P1 / P2 / P3 with causes; E-stop, door, watchdog, following error; what the line does on each | Execute · PLC |
| 10 | HMI: Overview | Filled 1920×1080 screenshot with stepped hotspots | Execute · HMI |
| 11 | HMI: Robot | Same; jog and override, Manual mode | Execute · HMI |
| 12 | HMI: Alarms + AI advice | Same; an alarm state with advice shown | Execute · HMI |
| 13 | HMI: roles | 3 role icons (Operator, Maintenance, Engineer) with rights; PIN keypad crop | Execute · HMI |
| 14 | What the camera sees | YOLOE overlay; mAP@0.5 0.997, position error 2.0 mm (951 parts) | Execute · AI |
| 15 | Quality with THX-02 | ok / rework / scrap close-ups, the reference + crop pair; accuracy 0.42 → 0.92–0.95 | Execute · AI |
| 16 | AI advice on alarms | 12 of 13 alarm types match the rules; "AI advises, the PLC decides" | Execute · AI |
| 17 | The digital twin | Best angles, the gripper, sensors (PE1/PE2/camera), the 20 ms OPC UA bridge | Execute · twin |
| 18 | Scenarios | Split-screen video: HMI on one side, robot on the other; fault → advice → recovery. Faults: E-stop, door, bin full, lost bridge | Completing |
| 19 | Team | Three full, uncropped photos, names, one role line each | Complete |
| 20 | Live demo | Transition slide | Complete |
| 21 | Thank you | GitHub link + QR code | Complete |

## Videos (at least 6; more if they help)
1. Title loop: seamless 10–16 s; orbit, wave, pick and place (dressed render).
2. Full run: 30–40 s, a cinematic edit with zoom in and out.
3. SoftMotion close-up: tracking, grip, lift, drop.
4. Camera's eye: the cam_inspect view with YOLOE overlays, then the THX-02 verdict.
5. Fault scenario: split screen, HMI and robot side by side (E-stop → alarm → AI advice → Acknowledge / Clear /
   Reset / Start).
6. Defect sorting: a scrap part goes to the Scrap bin and a rework part to Rework.

Tools: HyperFrames, Remotion and GSAP skills; MuJoCo offline renders driven by recorded joint trajectories from real
soft-PLC runs (the motion is real), with cinematic camera paths; ffmpeg. MP4 H.264 plus a poster frame each, sized
for smooth playback.

## Assets
- **Dressed renders** (visual-only geoms: stands, floor, sky, sensors with beams, camera mast, visible gripper).
  Scripts in the recon folder (`render_beauty.py dress()`).
- **Gripper fix in the twin itself.** It is visual only and changes no collision or ray behaviour.
- **HMI:** real 1920×1080 captures from the live soft-PLC in good, filled states (warnings acknowledged, OEE high
  after a steady run). Separate captures for the alarm and advice state and for the System page. CODESYS
  "Demo mode" / "Login" corner masked.
- **Icons:** one custom inline-SVG set in a single style, animatable. Role icons may be generated 3D renders (ChatGPT
  through the built-in browser) if they beat the SVGs.
- **Logos:** CODESYS, Ultralytics, MuJoCo and Hugging Face (from the owner); OpenVINO, Python, OPC UA and GitHub
  (official sources); BHOS.
- **QR code** for https://github.com/AvazAsgarov/codesys-ai-industrial-robot-control.

## Build architecture
- `presentation/src/engine/`: the shell (stage scaling from frontend-slides `viewport-base.css`, navigation, steps,
  rail, laser, video control, `?static`, deep links), `tokens.css`, `components.css`.
- `presentation/src/slides/NN-name.html`: one file per slide, with optional `NN-name.css` / `NN-name.js` scoped
  under `[data-slide="NN"]`. Slide agents edit only their own files.
- `presentation/build.py` (standard library) concatenates them into `presentation/index.html`, with CSS and JS
  inlined and fonts stored locally (offline). Assets stay in `presentation/assets/`.
- Performance:
  - transforms and opacity only;
  - videos are lazy-loaded and paused off-slide;
  - no layout thrash;
  - 60 fps on the laptop.

## Review loop
Every slide goes through: build → render check (headless Chrome screenshots at #n and every step, forward and
backward) → visual QA (alignment, overflow, overlap, balance) → copy judge (necessity, repetition, word count, no
filler) → fix → repeat until clean. A final whole-deck review checks consistency, the rail mapping, transitions and
timing. Video review is separate, with its own judge loop.
