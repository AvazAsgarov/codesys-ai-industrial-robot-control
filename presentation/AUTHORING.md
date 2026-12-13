# Authoring slides

The exact contract between the deck engine (`src/engine/`) and the slides (`src/slides/`). It extends
`CONTRACT.md` and stays backward compatible with it; the differences are listed at the end. The design is in
`docs/superpowers/specs/2026-11-30-presentation-design.md`. Working references: `src/slides/90-sample-hotspots.*`
and `src/slides/91-sample-flow.*`.

## 1. Files

| File | Required | Rule |
|---|---|---|
| `src/slides/NN-name.html` | yes | `NN` = two digits, `name` = lowercase words joined by `-` |
| `src/slides/NN-name.css` | no | same stem as the HTML |
| `src/slides/NN-name.js` | no | same stem as the HTML |

- A slide agent edits **only its own three files**. Shared styles or engine features are a request to the
  orchestrator.
- Slides are placed in `NN` order. `NN` is also the deep-link number: `#05` opens slide 05.
- A slide inserted later takes a letter: `03b-measure.*` sits between 03 and 04 without renumbering. Its id is `03b`
  everywhere (`data-slide="03b"`, `#03b.2`, `Deck.register('3b', ...)`, `Deck.go('03b')`, `shoot.py 03b.0-5`). The counter,
  the overview (O) and typed jumps (`12` Enter) use the position, so `#04` shows 05 / 22.
- Files starting with `_` are ignored by the build.
- `90`+ are reference samples: they stay out of `index.html` (build them with `--only 90` or `--samples`).

## 2. The slide root

Exactly one root element per HTML file:

```html
<section class="slide" data-slide="05" data-state="Execute" data-section="PLC" data-steps="3"
         data-title="The PLC">
  ...
</section>
```

| Attribute | Values | Meaning |
|---|---|---|
| `data-slide` | `NN` | must equal the file's `NN` |
| `data-state` | `Idle`, `Starting`, `Execute`, `Completing`, `Complete` | the PackML state lit on the rail |
| `data-section` | short word, e.g. `PLC`, `HMI`, `AI` | shown on the rail as `EXECUTE · PLC` |
| `data-steps` | `0`...`n` | number of click-steps (the engine also counts every `data-step="k"`) |
| `data-title` | text | the label in the overview grid (O) |
| `data-chrome` | `float` / `none` | `float`: rail on paper capsules over full-bleed media; `none`: hide the rail |

### Stage and safe area

- The stage is a fixed 1920 x 1080 px canvas; the engine scales it. Lay everything out in px; no `vw`, `vh` or
  breakpoints.
- Safe area: 96 px left and right, 72 px top. Nothing important below **y = 996**: the bottom 84 px hold the
  PackML rail and the counter.
- `.safe` is a ready-made absolute box for the safe area; `.grid-12` is a 12-column grid (16 px gutters).
- The slide background is the putty with a paper grain. Leave it unless the slide is full-bleed.

## 3. Scoping (CSS and JS)

- Every selector in `NN-name.css` starts with `[data-slide="NN"]`. No `:root`, no element-only selectors, no
  `@font-face`. The build warns about every unscoped selector.
- `@keyframes` names are global: prefix them, e.g. `@keyframes s05-pulse`.
- Prefix ids and private classes, e.g. `s05-...` (the build warns about duplicate ids).
- **Do not reuse icon ids as element ids** (`conveyor`, `camera`, `plc`, ... see `CONTRACT.md`): the sprite is
  inlined with those ids.
- `NN-name.js` only calls `Deck.register(NN, {...})` and keeps its state inside a closure. Each slide script runs in
  its own `<script>`, so an error stays inside the slide. Write the number as `5` or `'05'`, never `05`.

## 4. Motion

### Entrances (play every time the slide becomes current)

Add a class and stagger with `--d`:

| Class | Effect |
|---|---|
| `.rv` | rise and fade |
| `.rv-fade` | fade |
| `.rv-pop` | scale up |
| `.rv-left` | slide in from the left |
| `.rv-wipe` | panel wipe from the bottom |
| `.ln > span` | display line rises out of a mask: `<span class="ln"><span>Line</span></span>` |
| `.hl` | lime swatch behind a word; delay with `--hl-d` |

Example: `<div class="panel rv-wipe" style="--d:.1s">`.

Your own entrances:

```css
[data-slide="05"].is-active .s05-bar { animation: s05-grow .9s var(--ease-out) var(--d, 0s) backwards; }
@keyframes s05-grow { from { transform: scaleX(0); } }
```

- **Always use `backwards` fill and `from`-only keyframes.** The element's own style is the final state, so the
  overview, `?static` and step states stay correct.
- `both` or `forwards` pins `opacity` / `transform` / `clip-path` forever. Steps on the same element then
  freeze.
- Animate `transform` and `opacity` only. No large blurs; no layout properties (`width`, `top`, `margin`).

### Click-steps

- `data-step="k"`: the element is hidden until step `k`.
  - The engine adds `.is-on` for every step `>= k` (both directions).
  - The element(s) of the latest step also get `.is-current`.
  - A hidden step cannot be hovered or clicked.
- `data-step-mode="highlight"`: always visible; style `.is-on` / `.is-current` yourself (`.hs-list` and `.lane` do
  it already).
- `data-reveal="fade | pop | left | wipe"` changes the reveal. Stagger elements of one step with `--step-d`.
- On the slide root:
  - `data-at="k"` (CSS: `[data-slide="05"][data-at="2"] ...`);
  - the custom property `--step`.
- A click on `.hs`, `.hs-list > [data-step]` or any `[data-goto-step="k"]` jumps to that step.

### Hooks

```js
Deck.register(5, {
    enter(el, ctx) { },          // the slide became current (entrance starts)
    step(k, dir, el, ctx) { },   // show the state "after k clicks"; dir is +1 or -1
    leave(el, ctx) { },          // the slide is going away: stop your own loops and timers
});
```

The engine's guarantees:

- Every entry calls `enter`, then `step(0, +1)`.
- When it restores step `k` (a deep link, or arriving backward from the next slide), it calls `step(1, +1)` ...
  `step(k, +1)` in a row with `Deck.instant === true`. Inside that replay, set the final state at once (no tweens).
- A click calls `step(k ± 1, ±1)`. A click on step 4 from step 1 calls 2, 3, 4 in order.
- `step(k)` must leave the slide looking exactly like "after k clicks", whichever way you arrive.
- Arriving backward lands on the last step at once: no entrance replay (`enter` runs with `Deck.instant === true`
  too). `Deck.config.backReplay = true` brings the replay back.
- Leaving: `leave` runs, `ctx` timers stop and videos pause at once; the slide keeps `.is-active` (plus
  `.is-leaving`) while it drifts out (about 0.3 s), then it is reset:
  - `.is-on` is removed;
  - chips go back to their authored values;
  - counters go back to their final text;
  - videos are rewound.
- **Warm-up:** after loading, the engine draws every other slide once, unseen (opacity 0, behind the current
  slide, inert, all steps on, no hooks), about 0.45 s each, pausing while anything moves and stepping aside for
  every press. The images get decoded and uploaded and the GPU shaders compiled before the talk needs them.
  Progress shows only in the help (?) and the overview (O). `Deck.config.warmup = false` turns it off; slide
  CSS sees `.is-warming` on that slide (do not style it).
- Once a slide's entrance has played, the engine decodes the images of the previous slide and the next two.
  Opt-in, `Deck.config.prime = true`: the next slide also waits **primed** (`.is-active.is-primed`, opacity 0,
  entrance paused on its first frame, rastered ahead; no hook runs for it). Either way, in JS "is this slide
  current?" is `ctx` / the hooks, not `.is-active` alone.
- Slide change: the new slide slides in by `--slide-shift` (56 px) and fades up over `--t-slide-in` (0.52 s,
  expo out) while the old one drifts out over `--t-slide-out` (0.3 s); a press during a change moves on at once
  (the slide still coming in goes out from where it is). Transform and opacity only.

`ctx` helpers stop by themselves on leave:

| Helper | Does |
|---|---|
| `ctx.later(fn, ms)` | a timeout |
| `ctx.every(fn, ms)` | an interval |
| `ctx.loop((elapsed, dt) => ...)` | a frame loop; return `false` to stop |
| `ctx.onLeave(fn)` | runs `fn` on leave |
| `ctx.gsap(() => { ... })` | GSAP code reverted on leave |
| `ctx.$(sel)`, `ctx.$$(sel)` | queries scoped to the slide |

Flags: `Deck.static` (the URL has `?static`), `Deck.reduced` (prefers-reduced-motion), `Deck.instant` (restoring
a state).

- In `?static`, CSS transitions and animations jump to their end.
- `el.animate()` (Web Animations) and timers are **not** affected by `?static`. Check `Deck.static ||
  Deck.instant` and set the final state directly.

### GSAP (optional)

- `window.gsap`, `MotionPathPlugin` and `CustomEase` are loaded and registered from `assets/vendor/` (offline).
- Eases matching the tokens: `deck-out`, `deck-snap`, `deck-pop`.
- Prefer `ctx.gsap(() => ...)` so that inline styles are reverted when the slide is left.
- In `?static` the global timeline runs 1000x fast, so tweens end at once.

## 5. Components (`src/engine/components.css`)

### Panels and type

- Panels: `.panel` (paper), `.panel--ink`, `.panel--lime`, `.panel--outline`. Radius modifiers: `.panel--lg`,
  `.panel--md`. Default radius 44 px.
- Display: `.h-display` plus `.h-xl` (168), `.h-l` (120) or `.h-m` (88). `.h-title` (64), `.h-card` (34).
- Text:
  - `.label`: mono caps, 18 px (`.label--sm` 15 px, `.label--ink`);
  - `.lead` (36), `.body` (28), `.small` (22);
  - `.num`: tabular figures.
- Lime is never text on a light background: only fills, swatches, active states and the moving part.

### Stat block

Counts up from 0 on entry, or when its step appears:

```html
<div class="stat stat--l">
  <span class="stat__num" data-count-to="0.997" data-decimals="3">0.997</span><span class="stat__unit">mAP</span>
  <p class="stat__cap">on 951 rendered parts</p>
</div>
```

- Sizes: `--stat-size` or `.stat--l` / `.stat--m` / `.stat--s`.
- Options: `data-count-delay` (ms), `data-count-dur` (ms), `data-count-from`.
- Write the final value as the text, for `?static` and print.

### Count-up number (E1, any element)

```html
<span class="stat__num" data-count-to="78" data-count-style="roll">78</span>   <!-- odometer -->
<span data-count-to="0.997" data-delay="300">0.997</span>                         <!-- plain count -->
<span data-count-to="2.0" data-from="9.0">2.0</span> mm
```

- On every forward entry (or when its step appears) it counts from 0 (`data-from`) to the value, expo out over
  1.2 s (`data-dur` ms), after `data-delay` ms. Decimals follow the value as written (`2.0` keeps one;
  `data-decimals` overrides). `data-count` is the same as `data-count-to`.
- `data-count-style="roll"`: an odometer, one column per digit rolled with translateY (a wheel turns only
  when the ones below roll over; leading zeros fade in; the edges of each column fade). Use it for whole hero
  numbers. The element keeps its own font, size and display; the columns sit inside it.
- The text in the HTML is the final value: `?static`, reduced motion and backward entries show it at once.
- Tabular figures, width held at the final value: nothing around it moves while it counts.
- From JS: `Deck.count(el, 79)` counts from the shown value to 79 (`{ from, dur, delay, decimals }`, ms);
  `Deck.count(el)` replays the entry count. Works on any element, even one without `data-count-to`. Leaving
  the slide puts the authored value back.

### PLC tag chip

```html
<span class="chip is-ok chip--tick" data-val="EXECUTE">
  <span class="chip__name">GVL_Bridge.eState</span><span class="chip__val">EXECUTE</span>
</span>
```

- Short form: `<span class="chip is-ok" data-name="GVL_Bridge.eState" data-val="EXECUTE"></span>`.
- The dot and the `=` are added by the engine and CSS; do not type `=`.
- States, each with its own dot shape:
  - `.is-ok`: circle;
  - `.is-warn`: triangle;
  - `.is-alarm`: diamond;
  - `.is-off`: ring.
- Change a value with `Deck.chip(el, 'COMPLETE', 'ok')`, or `el.dataset.val = 'COMPLETE'`. `.chip--tick` rolls
  the value and flashes it. Values set during a restore or in `?static` change silently.
- On ink panels the chip switches to light value boxes automatically (`.panel--ink`), or add `.chip--on-ink`.
- Size: `.chip--sm`.
- Use real variable names from `plc/src` only.

### Logo badge

- `<span class="logo-badge"><img src="assets/logos/mujoco.png" alt="MuJoCo">Digital twin</span>`.
- Without text it becomes a round white badge.
- `.logo-badge--lg` is the large size.

### Video frame

The source loads only near the slide: the current and the next slide buffer it, the one after reads its
metadata, slides further away release it (the poster stays). The video plays on entry, pauses on leave and is
rewound once the slide is off screen.

```html
<figure class="video-frame s07-video">
  <video class="vid" data-src="assets/video/softmotion.mp4" poster="assets/renders/recon/04_gripper_above_part.png"
         muted playsinline loop data-autoplay></video>
  <figcaption class="video-frame__cap">Pick close-up</figcaption>
</figure>
```

- Always give a `poster`: `?static` and screenshots show the poster.
- `data-autoplay="2"` starts the video at step 2 instead of on entry.
- Never put the file in `src`: use `data-src`.

### Sources line

```html
<p class="sources">Parts: Google Scanned Objects (CC BY 4.0)</p>
```

It sits at left 96 px, bottom 92 px, in mono at 15 px. Only add it for an outside fact or asset.

### Icons

- `<svg class="ic"><use href="assets/icons/icons.svg#robot-arm"/></svg>`. The build inlines the sprite and
  rewrites the reference to `#robot-arm`, because Chrome blocks external `<use>` on `file://`.
- Sizes: `.ic` 48 px, `.ic--sm` 32 px, `.ic--lg` 72 px.
- Animated icons: inline the markup of `assets/icons/<id>.svg` and add `.ic-live` (keyframes in
  `assets/icons/icons-anim.css`).

### Hotspots over a screenshot

The `.hs` boxes are px inside the displayed image box. See `90-sample-hotspots.html`.

```html
<div class="hotspots" style="width:1216px;height:684px">
  <img src="assets/shots/hmi_overview.png" alt="...">
  <div class="hs" data-step="1" data-pin="tl" style="left:212px;top:226px;width:80px;height:96px"></div>
</div>
<ol class="hs-list">
  <li data-step="1" data-step-mode="highlight"><b>Camera</b><p>Sees every part.</p></li>
</ol>
```

- The engine adds a numbered pin per box: `data-pin` = `tl tr bl br t b l r c` (default `tr`). `data-pin-label`
  overrides the number.
- It also adds the veil: the rest dims and a lime ring glides to the current box.
- Two `.hs` with the same step show two holes.
- The list numbers itself. List items and pins highlight each other on hover.

### Lane flow

See `91-sample-flow.*`.

- Markup: `.lanes` > `.lane` > `.lane__label` (`.lane__name`, `.lane__sub` or a logo) + `.lane__track`
  (`--cols`).
- A track holds `.node` cards (`--col`, `data-node="id"`; inside: `.node__ic`, `.node__name`, `.node__id`, optional
  `.node__logo`).
- One `.part` sits inside `.lanes`.
- Code:

  ```js
  const flow = Deck.flow(el.querySelector('.lanes'));   // route = data-route="a b c" or the DOM order
  flow.place(0);           // at node 0, no motion
  flow.go(k);              // travel to node k along the wires (forward or back); instant when Deck.instant
  flow.layout();           // re-measure after a layout change
  ```

- The wires run under each lane's nodes and turn at the midpoint between columns.
- Nodes get `.is-here` / `.is-done`. The part docks on the ports.
- Highlight a lane on a step with `data-step="k" data-step-mode="highlight"` on the `.lane`.

### Confetti (E2)

```js
enter(el, ctx) {
  ctx.later(() => Deck.confetti(el.querySelector('.hl'), { n: 120, dur: 1800 }), 500);   // from the swatch
}
```

- One burst from the centre of the element you pass (pass the slide for the middle, or `{ x, y }` in stage px):
  up to 150 pieces (lime, ink, paper, a little run green) on a 2D canvas over the slide, then it is removed.
- Options: `n` (default 120), `dur` (ms, default 1800), `spread` (degrees, default 80), `power`, `delay` (ms),
  `colors`. It flies only as high as the room above the origin allows. Returns `{ stop() }` or `null`.
- Nothing in `?static`, with reduced motion, during a restore (`Deck.instant`) or when the slide is not
  current; leaving the slide stops it.

### Video clock (E3)

```js
const clock = Deck.videoClock(ctx.$('video'));
clock.onCue((cue) => cue && Deck.chip(chip, cue.name, cue.level || 'ok'));   // each time the cue changes
clock.onFrame((t) => playhead.style.transform = `translateX(${t / clock.duration * 600}px)`);
```

- The build inlines `assets/video/NAME.timing.json` (next to `data-src="assets/video/NAME.mp4"`, or the file
  named by `data-timing="..."`) as the video's `data-timing`: fetch is blocked on `file://`.
- `clock.cues`: every timed entry, sorted, as `{ t, name, kind, value, level, raw }` (from `steps[].data_at`,
  `after_release[].at`, `events[].t`, `eState[[t, value, level]]` and `cues[]`).
- `clock.time`, `clock.cue`, `clock.cueAt(t)`, `clock.duration`, `clock.timing` (the JSON), `clock.seek(t)`
  (seconds), `clock.stop()`. Listeners stop by themselves when the slide is left.
- In `?static` nothing ticks: set the final look yourself.

### Motion path (E4)

```js
await Deck.travel(part, ctx.$('.s08-wire'), { dur: 900, ease: 'deck-snap' });   // along an SVG path
Deck.travel(part, [{ x: 0, y: 0 }, { x: 240, y: -80 }, { x: 480, y: 0 }]);     // through points (px)
```

- GSAP MotionPathPlugin: with a path element (or a selector inside the slide) the node is aligned to the path;
  with points the motion is relative to where the node is. Options: `dur` (ms, default 1200), `ease` (default
  `deck-out`), `rotate`, `start` / `end` (0..1), `delay` (ms), `curviness` (points).
- Under `Deck.instant`, `?static` and reduced motion it jumps to the end. It runs in the slide's GSAP context,
  so leaving the slide reverts it. Returns a Promise that resolves at the end.

### Chapter moment on the rail (E5)

Automatic: when `data-state` or `data-section` differs from the previous slide, the rail plays its chapter
moment (the pill glides over with a small overshoot and settles with a short squash, the section label rolls up
into place). Nothing to write on the slide.

### Push-in and tilt (E6)

```html
<figure class="video-frame"><img class="ken" src="assets/video/title-loop.jpg" alt=""></figure>
<div class="tilt"><img src="assets/ai/plc.png" alt="PLC"></div>
```

- `.ken`: a slow push-in from 1 to 1.035 over 14 s while the slide is on screen (the `scale` property, so the
  element's own transform is kept). Put it inside a clipping frame; `--ken-origin` moves the focus. Off in
  `?static` and reduced motion.
- `.tilt`: leans toward the pointer, at most 4 degrees (`data-tilt="2"` for less), smoothed on the compositor.
  It sets `transform`, so put it on a wrapper when the element has a transform of its own.

### Bin glyph (E7)

```html
<div class="bin-glyph" data-bin="A"><b>A</b><span>Box</span></div>
<div class="bin-glyph bin-glyph--sm is-current"><b>R</b></div>
```

- Slide 08's lettered bin: the mouth (a trapezoid rim) on top, the front with the letter and a mono label.
- `--bin-w` sets the size (default 240 px); `.bin-glyph--sm` (150) and `--xs` (96) show the letter only.
- `.is-current`: lime front. `.bin-glyph--mouth` / `.bin-glyph--front` draw one half, so a part can drop
  between the mouth (behind) and the front (in front).

### Hover helpers

- `.hover-lift`: lifts on hover.
- `.hover-group`: hovering one child dims its siblings.
- `data-link="key"`: hovering one element adds `.is-linked` to every element with the same key.

## 6. Copy rules (the judge rejects a slide that breaks one)

- No filler words, no marketing sentences.
- No text that repeats the title or a subtitle. Prefer no subtitle at all.
- Body text only when it adds a fact the visual cannot show: about 12 words of body per slide at most (labels
  excepted).
- No code listings, no code explanations, no kinematics maths.
- Every number comes from `experiments/results/`, `docs/verification.md`, `SLIDES.md` or a fresh measurement.
  Never invent one.
- No team names before the team slide.
- No empty corners or unbalanced panels, no cropped faces, no dark theme.
- No label below 16 px; body text at least 24 px.

## 7. Build and test one slide

Run every command from `C:\dev\airc-deck\presentation`.

```powershell
python -I build.py                    # whole deck -> index.html (prints warnings)
python -I build.py --only 05          # only slide 05 -> _slide-05.html (fast, isolated from others)
python -I tools/shoot.py 5.0-3        # static shots of #05.0 ... #05.3 -> _shots/05.0.png ...
python -I tools/shoot.py --html _slide-05.html --build 5.0-3      # build that file first, then shoot it
python -I tools/shoot.py --walk 5 nnnpppP                          # click through: forward, back, previous slide
python -I tools/shoot.py --live --wait 2500 5.2                    # real motion, shot after 2.5 s
python -I tools/perf.py                                             # frame times over a walk through every step
```

- `shoot.py` uses Python Playwright when installed and the Chrome command line otherwise.
- `--walk` names each file after the hash it landed on, e.g. `walk-05-04-p-05.2.png`. A shot reached by clicks
  must match the deep-link shot of the same state.
- Direct Chrome command (one shot):

  ```powershell
  & "C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --disable-gpu --hide-scrollbars `
    --allow-file-access-from-files --window-size=1920,1080 --virtual-time-budget=6000 `
    --screenshot="$PWD\_shots\05.2.png" "file:///C:/dev/airc-deck/presentation/index.html?static#05.2"
  ```

- URL options:
  - `?static`: final state of every animation;
  - `#NN.k`: slide and step;
  - `?nav=nnp`: replay clicks after load (`n` next, `p` back, `N` / `P` next / previous slide); add
    `&navDelay=ms` in live mode.

Check every shot:

- nothing outside the safe area or under the rail band;
- no overflow, overlap or clipping;
- no empty dead zones;
- labels readable;
- the same state looks the same reached forward, backward and by deep link.

## 8. Presenting

| Key | Action |
|---|---|
| → ↓ Space PgDn Enter, click, swipe | next step or slide (a held key moves once) |
| ← ↑ PgUp Backspace | back (lands on the previous slide's last step) |
| Shift + ← / → | previous / next slide, skipping the steps |
| `12` Enter, `12.3` Enter | go to slide 12 (at step 3) |
| Home / End | first / last slide |
| L | laser spotlight |
| F | fullscreen |
| B (or `.`) / W | black / putty screen |
| Shift + W | warm up every slide again (it also runs once by itself, about 10 s after loading) |
| O | overview grid (arrows + Enter, or click) |
| ? or H | key help |

## 9. Differences from CONTRACT.md (all backward compatible)

- Hooks get an extra last argument `ctx`: `enter(el, ctx)`, `step(k, dir, el, ctx)`, `leave(el, ctx)`.
- `step(0, +1)` runs on every entry. Restored states replay `step(1..k, +1)` with `Deck.instant`. Arriving backward
  shows the last step at once, without the entrance (forward entries and jumps replay it).
- `#NN` resolves the `data-slide` number first and falls back to the position.
- Entrances must use `fill-mode: backwards`. The engine's own entrances changed to it; `both` caused the clip-path
  freeze seen on slide 03.
- `img`, `video`, `svg` max-size rule: only for media placed directly on `.slide`, not for nested crops.
- Chip additions:
  - the `=` comes from CSS, and a typed trailing `=` is removed;
  - `data-name` short form;
  - `.is-off` style;
  - every state readable on ink and on paper;
  - `Deck.chip(el, value, state)`.
- `.logo-badge` without text is round (the engine adds `.is-round`; or write `.logo-badge--round`).
- Sprite hrefs become `#ID` (unprefixed), so a slide must not use an icon id as an element id.
- New and optional:
  - `data-title`, `data-chrome`, `data-reveal`, `data-goto-step`, `data-link`;
  - `data-autoplay="k"`;
  - `Deck.flow`;
  - `ctx` helpers;
  - `build.py --only`.
