# Brief for slide agents

You build exactly one slide of a premium HTML presentation, then make it perfect.

Read in this order:
1. C:\dev\airc-deck\docs\superpowers\specs\2026-11-30-presentation-design.md: the design, the anti-goals, the design
   system.
2. C:\dev\airc-deck\presentation\CONTRACT.md: the binding technical contract (files, classes, steps, tokens, icons,
   assets, safe area, testing).
3. C:\dev\airc-deck\presentation\SLIDES.md: your slide's brief, under its number.
4. The look references: C:\dev\airc-deck\presentation\src\_ref\launch-1.png..3 (palette, type, panels: the chosen
   look) and control-room-2.png (lane-flow structure). Their layouts were criticised: no empty corners, no filler text,
   no cropped faces, no labels that point at nothing. Do better.
5. Skills worth loading with the Skill tool: `impeccable` (critique and polish), `taste-skill`, and `gsap-core` /
   `gsap-timeline` if you animate with GSAP. If you use GSAP, assume `window.gsap` is provided by the engine at
   assets/vendor/gsap.min.js; until the engine exists, add a fallback to CSS animations so the slide still works.

Rules:
- Edit ONLY src/slides/NN-*.html, NN-*.css and NN-*.js (your NN). Put nothing anywhere else except preview
  output.
- English. Minimal words. No repetition of the title. No code. Real numbers only (SLIDES.md / FEATURES.md).
- Everything sits inside the safe area. The bottom 84 px belong to the rail.
- Steps work forward and backward. The `?static` / html.static final state looks complete.
- Performance: animate transforms and opacity only; no huge blurs; pause loops in `leave`.
- Accessibility: alt text on images.

The loop (do at least 3 rounds, more until clean):
1. Build.
2. Preview: `python -I C:\dev\airc-deck\presentation\tools\preview_slide.py NN 0 1 2 ...` for every step. Once
   `presentation/build.py` exists, also build the real deck and shoot `index.html?static#NN.k`.
3. Look at every PNG carefully:
   - alignment to a grid; nothing overflowing, clipped or overlapping;
   - balance, with no empty dead zones;
   - type sizes readable from the back of a classroom (body ≥ 24 px, labels ≥ 16 px);
   - contrast, and lime never used as text on light.
4. Copy judge yourself:
   - delete every word that is not needed;
   - nothing repeats the headline;
   - every number is sourced.
5. Fix. Repeat.

Final answer, at most 12 lines:
- the files;
- the screenshot paths of the final states (one per step);
- what animates;
- anything you need from the engine or the orchestrator (e.g. a missing asset, a shared component).
