# Resume plan (paused 2026-11-30 09:10; presentation at 15:00)

Everything is paused at a safe point. Each piece has its own note:
- fault robot clips: `presentation/tools/twin/PAUSED.md` (render agent; skips finished faults)
- fault videos: `presentation/video-src/PAUSED.md` (edit agent's offline runner; skips finished faults)
- HMI slides 10–13 review: `presentation/_shots/judge-1013-PAUSED.md`
- GitHub work, paused until AFTER the presentation (owner's order): PR #18 (`C:\dev\airc-docimg\PAUSED.md`),
  flaky PLC tests (`C:\dev\airc-flaky\PAUSED.md`)

## On "continue" (target: everything final by ~13:30, buffer until 15:00)
1. Resume the render agent (full priority): the remaining fault clips (~5 min each).
2. Resume the edit agent: its runner renders the remaining fault videos as clips land, then review frames.
3. Resume the HMI 10–13 judge.
4. When all four fault videos exist: remove `data-s18-pending` per video on slide 18, rebuild, check slide 18 live.
5. One video-judge pass on the four fault videos (honest time compression, rings on the right buttons, legibility).
6. Final build, a full forward/back walk (0 console errors), commit to `presentation`.
7. Before 15:00 (on the presentation laptop): `airc plc stop` / `airc plc start` from
   `C:\dev\codesys-ai-industrial-robot-control` (demo licence ~2 h), check internet for THX-02, open the deck
   (Desktop guide: `Teqdimat-beledcisi.md`), let the warm-up run, `F` fullscreen.

## After the owner says "the presentation is done"
PR #18 merge → flaky-test fix + PR + deploy → presentation PR (branch `presentation` → main) → video release,
copy videos into the main checkout → shut the laptop down.

Deck path for today: `C:\dev\airc-deck\presentation\index.html` (it has all the videos; the main checkout
does not yet).
