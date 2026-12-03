# Orchestrator to-do (requests from the slide agents)

> **PAUSED (owner, 2026-11-30 ~09:00, leaving home):** fault-video rendering (render agent), fault-video edit (edit agent) and the flaky PLC test fix are paused; state notes in tools/twin/PAUSED.md, video-src/PAUSED.md, C:\dev\airc-flaky\PAUSED.md. When the owner says so, resume them with FULL machine priority (videos first), then slide 18 hookup, final PR, release, shutdown.


> **Owner, 2026-11-30 night:** when ALL work is finished (deck final, videos final, PRs merged, nothing running), shut the laptop down (`shutdown /s /t 120`, after closing agents and the soft-PLC cleanly).


## Renders (render agent)
- [x] title-loop.mp4 + title-loop.jpg (robot x 1061–1496, y 172–620)
- [x] 1280x1280 cam_inspect view of the ok box (slide 14 uses it)
- [ ] sharp 2x display render of the THX-02 reference good box (slide 15; the real reference is 169x179 and looks soft at 260 px)
- [ ] posters for full-run, softmotion, camera-eye, fault-scenario, defect-sorting

## Logos (icon agent)
- [x] OpenVINO logo on slide 14 (judge pass done)

## Engine
- [x] inline the icon sprite and rewrite hrefs; include icons-anim.css (build.py; checked in index.html)
- [x] `Deck.chip(el, val, state)` helper with `.chip.is-off` (slide 01 uses it if present)
- [x] the `.hl` animation must also work on inline-block (slide 19: deck-hl runs on entry, checked live)
- [x] sample slides 90/91 out of index.html (`build.py --samples` or `--only 90` builds them)
- [x] helpers E1-E7 from UPGRADE_PLAN.md (count roll + `Deck.count`, `Deck.confetti`, `Deck.videoClock` + inlined timing,
  `Deck.travel`, rail chapter moment, `.ken` / `.tilt`, `.bin-glyph`): in AUTHORING.md
- [x] number count-up and scan replay on re-entry (slide 14): both replay on every forward entry (checked live); a backward entry lands on the last step without them

## Owner decisions
- [x] Avaz photo: avaz.png (the current one)
- [x] slide 19: names only, no role lines (done)

## From slide 07
- [ ] softmotion.mp4: avoid the brand-label close-up; deliver the step timings (data-cycle = length, data-at per step) for the list sync
- [x] engine: `.logo-badge` `:only-child` rule ignores text nodes (the engine adds `.is-round` only when the badge has no text)

## From slide 09
- [x] engine: `.chip--on-ink.is-ok` contrast bug (lime value box, ink text)

## Facts to settle
- [ ] PLC test count: 97 were run green on 2026-11-29 (95 + the fixed hmi_review case + the keypad case). The Engineer-role PR adds 2 → 99. After it merges, put the final count from its full run on slides 05 (and 02 if used).
- [x] bridge cycle = 20 ms (SLIDES.md fixed; slides 03/04 told; 17 uses 20 ms)

## From the 04/18 judge
- [ ] slide 18: the 6/9/6/16 s recovery times come from test_e2e_faults_abort_and_recover on v0.7.0 (before AI advice). When the fault-scenario recording runs on the current soft-PLC, re-measure them or keep the slide as is (it makes no AI claim about the times)

## Render swap (after the render agent)
- [x] slide 17: swap recon renders for the dressed ones (assets/renders/hero, sensors, parts, gripper) and re-place the hotspots; the provisional renders have jagged edges and two white specks
- [x] slides 02, 04, 08, 14, 20: recheck crops and hotspots against the dressed renders
- [x] slide 15: the ok/rework/scrap thumbnails are jagged recon renders; use assets/renders/thx02/*_2x or parts/tiles (box: ok, rework, scrap)

## From slide 15
- [x] honesty legend on slide 15 (judge pass done)
- [x] engine: stage.css `img { max-height: 100% }` crushes positioned crops (slide 15 overrode it locally). Scoped to `.slide > img` only.

## After the real HMI captures (assets/hmi/*.png at 1920x1080)
- [x] slide 10: update the chip values copied from the old shot (aBins[1].uiCount=2, rOeePct=31) to what the capture shows; check the top-bar and button hotspots
- [x] slide 12 (robot): check the 7 hotspots and the two lamp rings (lamp order "Jog locked" first, "Following error" fourth)
- [x] slide 13 (alarms): the advice card's new source label (THX-02 / rule) from the HMI fix; check hotspots
- [x] slide 11 (roles): the PIN keypad crop (MAP table in 11-hmi-roles.js) rectangle (keypad fixed so the "0" key fits)
- [ ] then one judge pass over 10–13 (order now: 10 overview, 11 roles, 12 robot, 13 alarms) with the real captures

## Video hosting (from the video judge)
- [ ] slide 14: camera-eye.mp4 replaces the static camera frame (slot ~936×868); keep the slide's PE1 label
- [ ] slide 08: defect-sorting.mp4 as the last click-step (what happens physically after the rework/scrap cases)
- [ ] slide 18: drive the eState chip and the recovery strip from video.currentTime + assets/video/fault-scenario.timing.json (like slide 07); per-fault video variants or pause/dim on the door/bridge/bin-full steps; say what the 6/9/6/16 s measure (automated e2e test) since the video's operator walk-through takes ~11 s
- [ ] slides 02, 07, 18: posters = frame 0 of their video

## Performance before the talk (from the engine agent)
- [x] engine: a warm-up pass (automatic ~10 s after load, again with Shift+W; W stays the putty screen) that draws every slide once, unseen, so GPU raster/shader caches and images are warm; first-visit jank was 38–82 ms raster flushes + up to 75 ms shader compiles
- [ ] final review: trim blurred shadows and filter: drop-shadow where they cost GPU time (e.g. slide 02 cutouts)
- [ ] rerun `python -I tools/perf.py --slides --passes 2` on an idle machine; record numbers
- [ ] demo guide (Desktop\PLC Project\Teqdimat-beledcisi.md): open the deck in the same Chrome profile, run the warm-up once, keys (arrows/clicker, L laser, O overview, F fullscreen, B blank)

## Slide 18 fault videos
- [ ] when assets/video/fault-scenario-<fault>.mp4 lands, delete that video's `data-s18-pending` in src/slides/18-scenarios.html (or make build.py drop it when the file exists)

## Hand-over
- [x] demo guide updated (Desktop\PLC Project\Teqdimat-beledcisi.md): before-talk steps, keys, live slides, new roles, 103 tests, numbers
- [ ] after the presentation PR merges: copy assets/video/*.mp4 (gitignored) into C:\dev\codesys-ai-industrial-robot-control\presentation\assets\video so the guide's path works; publish the videos + recordings as a GitHub release asset; open index.html from the main checkout once to verify

## Soft-PLC after the live captures
- [x] tell the HMI-fix agent "soft-PLC free" → it deploys main (39b54d1+, CommTask removed) → DEPLOY OK in Stopped
- [x] the runtime (pid 15636) was started from C:\dev\airc-hmifix: adopt it with `airc plc start` from the main checkout (or taskkill), then delete C:\dev\airc-hmifix after the next runtime restart

## Paused until the owner says "the presentation is done" (GitHub work)
- [ ] PR #18 "Docs: current HMI screenshots" (branch docs/hmi-screenshots, worktree C:\dev\airc-docimg, PAUSED.md there): on resume wait for CI green, squash-merge, pull main, remove the worktree (--force, it has a .venv)
- [ ] flaky PLC tests (branch fix/flaky-plc-tests, worktree C:\dev\airc-flaky, PAUSED.md there): likely cause FB_HmiPanel clears a button at cycle end even if it was written mid-cycle; reproduce, failing test, fix, 10× runs, full suite, PR, merge, then a soft-PLC deploy
- [ ] then the presentation PR (branch presentation → main), the video release, copy videos into the main checkout
