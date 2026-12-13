# Upgrade plan (creative director review, 2026-11-30)

The bar is slide 11 "Roles and rights" (formerly 13): 3D clay figures, a real HMI crop that logs in step by
step, a live chip, nothing that is not needed. Every slide must reach that level in its own style.

Slide order changed: 10 HMI overview, **11 roles** (was 13), **12 robot** (was 11), **13 alarms** (was 12).
The files are already renamed and renumbered.

## Deck rules (every upgrade agent follows them)
- One idea per slide; the hero visual first; cut text the visual already says.
- At most ONE ink (dark) element per slide. Media-left/panel-right is overused: vary the layout.
- Each alarm slide has one angle: 09 = what the PLC does; 13 = what the operator does; 16 = how good the
  advice is; 18 = the proof (recorded faults).
- A fact lives on ONE slide: 2.5 s decision deadline → 08 only; THX-02 ~175 ms → 15 only; "Stop and Abort for
  everyone" → 11 only; the run stat "78 sorted in 20 min, 0 wrong" → 02 only (18 gives that space to its video).
- Bins are drawn one way: the engine's `.bin-glyph` (from slide 08's lettered bin), once the engine has it.
- Hero numbers count up on entry with the engine helper (`data-count-to`, roll style for whole numbers).
- Titles: keep the current title text unless the plan says otherwise; the final consistency pass sets the
  period and lime-highlight rule for the whole deck.
- Click-steps: keep only steps the speaker needs (about 43 for the whole deck).
- Engine helpers (being added; check presentation/AUTHORING.md for what exists, and degrade gracefully if a
  helper is not there yet): E1 count-up/roll (`data-count-to`, `data-count-style="roll"`, `Deck.count`),
  E2 `Deck.confetti`, E3 `Deck.videoClock` (+ timing JSON inlined as `data-timing`), E4 `Deck.travel` (motion
  path), E5 chapter moment on the rail, E6 `.tilt` (3D images follow the pointer ≤ 4°) and `.ken` (slow
  push-in on stills/posters), E7 `.bin-glyph`.

## Tier A: rebuild
**09 Safety: show where each alarm comes from.** Hero: assets/renders/hero/hero_front_wide.png at x96–1240.
Pins on the real equipment (robot: axis error, following error, joint feedback stale; belt: conveyor axis
error, part queue full, part passed unpicked; gripper: vacuum faults; bins: bin full; camera: no vision result,
low confidence). Badges on the frame edge for alarms with no equipment in view: E-stop, door, bridge
(heartbeat 500 ms: confirm the exact trip rule with the orchestrator before writing it), AI decision late.
Right column: three large clickable keys P1 Abort, P2 Stop, P3 Keeps running (data-goto-step). Step k shows
only P_k's pins (chip dot shapes: diamond alarm, triangle warning) with short labels; the eState chip rolls to
ABORTED / STOPPED / EXECUTE (SUSPENDED for bin full); for P1 crossfade to a grey copy of the render. Cut the
16 tiles and the Stop/Abort line. "ISA-18.2 style · modelled, not certified" becomes the sources line.

**16 AI advice: advice against a 3 s deadline.** Hero: assets/ai/ai.png (≈420 px) inside an SVG countdown
ring. Step 1 E-stop: a pulse from the alarm card into the chip, the ring sweeps ≈5 % (≈140 ms), the lime advice
card pops. Step 2 THX-02 offline: the chip greys, the ring runs the full 3 s, the rule card answers with a RULE
tag. Bottom: 13 dots (12 run-green, 1 amber ring) with 12 counting up; hovering a dot shows that alarm type and
its advice (replaces the table). Cut the 8-bar box, the table, the eMode and ePickStep chips.

**12 Robot (was 11): jog works only when it is allowed.** Left: a crop of the robot page (jog panel, mode bar,
lamps). Right: a 2D side-view SVG arm in deck style (ink links, lime joints) driven by the crop's J1±…J6±
buttons. Step 1 Production: J2+ only flashes "Jog locked", the arm shakes 4 px. Step 2 Manual + Maintenance:
J2+ moves the arm and the joint bar updates. Step 3 override 0.3: the same jog is visibly slower, the
following-error needle turns amber above 2°. Buttons stay clickable live. Cut the side list (keep only the
xJogPermitted chip) and "Commanded, not measured".

**13 Alarms (was 12): a storyboard, not a tour.** Three crops of the Alarms page in a row (≈560 px each, joined
by arrows): the alarm list, the advice card, the handling buttons. Step 1: the E-stop row lights red. Step 2:
the advice card with its source (THX-02 or RULE). Step 3: Acknowledge with a small operator.png, then Clear
with a small maintenance.png; the eState chip goes ABORTED → CLEARING → STOPPED. Cut the device frame, the list
and the P1/P2/P3 pills.

**05 PLC: one 4 ms heartbeat, many tests.** Left: assets/ai/plc.png (≈560 px, .tilt) above the test-dot grid,
which fills as the number rolls (the test count comes from the orchestrator: 99+ once the full run is recorded;
until then keep the current text). Right: the 6 layers, at most 4 chips per row, Equipment row with sprite
icons, a lime I_Equipment bracket on step 1. Step 2: the task strip gets a playhead sweeping 0→100 ms in 2 s
(labelled "slowed"), MainTask ticks flash as it crosses them, CommTask fires at 50 ms, VISU at 100 ms. The spec
header becomes one mono line; the 20 / 50 cards become mono counts in the layer header.

**04 Journey: one part, one path.** Cut the Soft-PLC timing bars, the bins column (six .bin-glyph at the end of
the twin lane instead) and the "box 0.97" score in the camera crop. The travelling part is a real cutout
(assets/renders/parts/cutouts: box ok, jar rework, can scrap) and the camera node shows the matching
cam_*_roi crop. Only the current node's chip is open, ≥ 18 px. The case pills are clickable and the slide loops
by itself (0 click-steps). In ?static the part sits at "Bin choice".

**19 Team: confetti and one photo treatment.** The same 4:5 frame for all three, one grade (grayscale + putty
tint) with colour returning on hover; names 56 px; cards rise staggered; Deck.confetti from the "team." swatch
at ≈0.5 s, once per entry. Names only, no role lines (owner).

**20 Live demo: not a repeat of 01.** data-chrome="float", the title loop full-bleed with .ken, robot centred, a
LIVE chip with a pulsing red dot. One step: the video dims to putty and the rail pill glides to COMPLETE.

## Tier B: upgrade
**08 Which bin?: the presenter picks the part.** The left card becomes a 3×3 grid of cutouts (box, jar, can ×
ok, rework, scrap) plus a "no vision" chip and an "AI late" toggle. On click the part lifts and rides the wires
through the three nodes (each pulses and prints its answer), eTargetBin rolls, the part drops into its bin, the
count +1. Keep the 5 scripted cases; step 6 plays assets/video/defect-sorting.mp4 in a frame that slides over
the tree. The 2.5 s banner becomes a countdown ring on the Quality? node that empties only in the "AI late"
case. Show the xVisionValid chip only in the quarantine case.

**07 SoftMotion: make the belt readable.** Plan view taller, ~90 px belt, lighter slats, lime chevrons (it
already moves with the video clock). Cutouts ride the belt; bins are .bin-glyph. A thin scrubber under the
video with 8 ticks at the data_at times of assets/video/softmotion.timing.json; clicking a list step seeks the
video there and pauses; a second click resumes. Re-sync times with `python -I tools/sync_timing.py`.

**10 Overview: keep the zoom, drop the list.** Frame grows to x96–1500 (≈1404×790) with pinned callouts in
slide 17's label style. Steps 5 → 3: line mimic; counts and OEE; mode and commands. Optional operator.png at
x1520–1824 standing at the screen. Cut "Amber from 27 parts." and "Tap a station…".

**02 Built.** The run stat becomes "78 sorted in a 20-minute run, 0 wrong" (docs/verification.md) with a
78-dot (or 28→78) row filling as the number rolls; 3×3 tiles pop in one by one, hovering a tile shows that
part's bin letter. Cut the EXECUTE chip on the video.

**01 Title.** Keep the current framing (the robot loop was just re-rendered on the warm floor); add .ken to the
poster; keep the chips.

**18 Faults.** The E-stop step is driven by assets/video/fault-scenario(-estop).timing.json through the video
clock (timeline strip + eState chip). 6/9/6/16 s count up when their row lights and are labelled as the
automated e2e test. Per-fault video variants are coming (estop, door, bridge, binfull); until then a different
poster per fault. Give the 20-min panel's space to the video (the stat moves to 02).

## Tier C: polish
- **03 System:** step 0 lights only the PLC (others ghosted, as on 11); each step pops its 3D prop and leaves a
  slow pulse looping on its link; hover a card to pulse its link; move the motto up to close the empty band;
  remove the second CODESYS cube from the HMI card.
- **06 PackML:** states reachable from the current one are clickable (a lime dot travels the edge, the chip
  rolls); clicking a mode pill in Execute shakes it with "Stopped · Idle · Aborted only", in Idle it switches
  and the speed bar animates 100→25 %; draw Execute in ink only when it is current.
- **14 Camera:** assets/video/camera-eye.mp4 replaces the static frame (keep the slide's PE1 label) or a 3-case
  switcher (cam_*_roi_1280 + ai_*.json); a scan sweep before the mask; bars grow in; one denominator (951).
- **15 Quality:** a lime ring around the rework dent.
- **17 Twin:** count-ups, a dot looping setpoints/feedback in the cycle panel, tab crossfade with a slight
  push-in, pins pop in one by one.
- **11 Roles:** only .tilt on the figures.
- **21 Thank you:** the chip rolls COMPLETING → COMPLETE on entry; clicking the QR enlarges it to ~800 px.

## Transitions
Chapter starts (04, 05, 10, 14, 17, 18) use the rail's chapter moment (E5). Keep two match-cuts: 07's part
dropping → 08's bins, and 17's gripper tab → 18's gripper poster.

## Final rules (consistency judge, 2026-11-30)
Measured on the built deck in `?static` at every slide's last step; any new or changed slide follows them.

1. **Titles.** Content slides 02–19: `.h-display.h-m`, 88 px, left 96, top 72, first baseline y 140 (no local
   `line-height` or `font-size` on the title; in a flex header row give the title `align-self: flex-start`).
   01, 20 and 21 are display covers with their own size. A period only on a full-sentence claim (02 "A PLC
   sorts a moving line.", 18 "Four faults. Zero parts lost.", 21 "Thank you."); questions keep "?"; noun
   phrases have none. The lime `.hl` sits on 8 titles, where one word carries the point: 01 Robot, 02 PLC,
   04 one part, 07 moving, 15 good?, 16 advice, 18 Zero parts lost., 19 team (the confetti swatch). 20's LIVE
   swatch is its own device. No other title gets one.
2. **Ink.** At most one ink element per slide (03 PLC card, 05 task strip, 07 belt, 09 the current key, 12 the
   arm, 14 "No training" tag, 15 accuracy panel, 17 bridge panel, 02 the zero tag). Not counted: chip value
   pills, media frames (video, camera) and the thin HMI device bezels around captures (10, 11, 12: ≤ 12 px).
3. **Type.** Labels ≥ 16 px, body ≥ 24 px (stat captions may use the 22 px `--fs-small`). Every mono caps
   label in a slide uses `letter-spacing: var(--ls-label)` (.14em). PLC values are engine `.chip`s; the
   callout cards (09, 10, 17) are one label component with a mono tag name, not chips; HMI-button mimics
   (11, 13) and the burnt-in video overlays (14's still) keep the HMI's or the video's look.
4. **Facts have one home.** 2.5 s decision deadline → 08; THX-02 ~175 ms → 15; "Stop and Abort for everyone"
   → 11; 78 sorted in the 20-minute run, 0 wrong → 02. Checked against docs/verification.md and
   experiments/results: 97 PLC tests (tests/plc), mAP 0.997 / 2.0 mm mean / 3.1 mm p95 / 951 parts / 0.138 /
   0.058, THX-02 0.42 → 0.92 and 0.33 → 0.95 (40/40, 5 → 40/40, 0 → 32/40), triage 12/13, 0.93–1.00, 142 ms
   median, 3 s limit, bridge 20 ms, watchdog 500 ms, FK 0.5 mm / 0.1° (11 poses), calibration 0.06 px,
   recovery 6 / 9 / 6 / 16 s.
5. **Sources.** The engine's `.sources` only (left 96, bottom 92, mono 15 px), written "Label: source (licence) ·
   Label: …", on every slide that shows part images or uses an outside model or standard: 02 04 07 08 09 14
   15 16 17. The full-bleed video slides (01, 18, 20) carry none; 02 credits the parts first.
6. **Click-steps: 42.** 01 0 · 02 0 · 03 4 · 04 0 · 05 2 · 06 4 · 07 0 · 08 6 · 09 3 · 10 3 · 11 3 · 12 3 · 13 3 ·
   14 0 · 15 2 · 16 2 · 17 3 · 18 3 · 19 0 · 20 1 · 21 0.
7. **Layout and radii.** Nothing visible below y 996. Radii: 44 slide panels, 30 cards and frames, 18 tiles
   and screens, 14 small boxes and callouts, 999 pills; a bezel is its screen's 18 + its padding (10: 30;
   11, 12: 26). HMI mimics keep the HMI's radii.
