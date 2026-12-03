# Brief for review-and-fix (judge) agents

You did NOT build these slides. You are the fresh, critical eye. For each assigned slide, judge it, then fix it
yourself, then re-check, until it is clean. Edit only the assigned slides' files: src/slides/NN-*.

Read first:
- docs/superpowers/specs/2026-11-30-presentation-design.md (anti-goals!);
- presentation/CONTRACT.md and presentation/AUTHORING.md (the engine's rules, including deviations from CONTRACT);
- presentation/SLIDES.md (the briefs);
- presentation/TODO.md (open items for your slides);
- the facts: the feature catalogue (local working file, not in the repo).

Tools (run from C:\dev\airc-deck\presentation):
- `python -I build.py`
- `python -I tools/shoot.py NN.0-K` (static shots into _shots/)
- `python -I tools/shoot.py --walk NN nnnpppP` (click forward and back)
- `python -I tools/shoot.py --live --wait 2500 NN.k` (real motion)

Do not use the Playwright MCP or the browser pane.

## Checklist (every item, every slide, every step)
1. **Copy:**
   - Is each word needed? Delete filler.
   - Does any text repeat the title or another element? Remove it.
   - Is there a subtitle that says nothing? Remove it.
   - Body text at most ~12 words besides labels.
   - No code.
   - Plain English a classmate understands.
2. **Facts:** every number and name matches FEATURES.md, the repo or the result files. Known corrections:
   - the bridge is 20 ms;
   - the THX-02 "after" accuracy came from the reference image AND the new defect criteria;
   - PLC tests: say "97 PLC tests" with no pass ratio unless TODO says otherwise.
3. **Layout:**
   - aligned to a clear grid;
   - no overflow, clipping or overlap;
   - no empty dead zones; balanced;
   - nothing below y = 996;
   - type readable from the back of a classroom: body at least 24 px, labels at least 16 px.
4. **Visual quality:**
   - premium and calm; the Launch palette; lime only as fill/highlight;
   - every label points at something real;
   - images not blurry or squashed;
   - no obvious "AI slop" decoration.
5. **Motion:**
   - entrances use `backwards` fill and from-only keyframes (AUTHORING.md: `both`/`forwards` freeze clip-path and transforms). Grep the slide CSS for `both` and `forwards` and fix them.
   - Steps are identical forward and backward (use --walk).
   - `?static` is complete.
   - Loops stop on leave.
   - Only transforms and opacity are animated.
6. **Engine compatibility:**
   - `Deck.register(n, …)` with `ctx` timers;
   - no element id that clashes with an icon id;
   - images not hurt by engine rules;
   - videos have a poster plus data-src.
7. **Consistency with the other slides:** title style, label style, chip style, spacing rhythm and the corner radii.

## Output
Fix everything you can. Report at most 15 lines per slide group:
- what you changed per slide;
- the final shot paths;
- anything you could not fix, and why (e.g. a missing asset).

Be ruthless about words and honest about facts.
