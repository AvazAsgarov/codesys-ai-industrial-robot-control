# Slide contract (binding for the engine and every slide agent)

The engine (src/engine/*) and the slides (src/slides/*) are built in parallel. Both follow this contract exactly.
The authoritative design is docs/superpowers/specs/2026-11-30-presentation-design.md: read it first.

## Files
- `src/slides/NN-name.html`: exactly ONE root element:
  `<section class="slide" data-slide="NN" data-state="Idle|Starting|Execute|Completing|Complete" data-section="PLC" data-steps="K">`.
  - NN is two digits.
  - `data-section` is optional and is shown on the rail as "EXECUTE · PLC".
  - `data-steps` is the number of click-steps (0 if none).
- `src/slides/NN-name.css` (optional): every selector starts with `[data-slide="NN"]`. No global selectors, no
  `:root`, no element-only selectors.
- `src/slides/NN-name.js` (optional): only `Deck.register(NN, { enter(el){}, leave(el){}, step(k, dir, el){} })`.
  - `dir` is +1 or -1.
  - `step(k)` must make the slide look exactly like "after k clicks" whether you arrive forward or backward.
  - Clean up timers and intervals in `leave`.
- A slide agent edits ONLY its own NN-* files. Shared CSS/JS goes in a request to the orchestrator.

## Stage
- The stage is 1920x1080 px, fixed, and the engine scales it.
- Safe area: 96 px left/right, 72 px top. The **bottom 84 px are reserved for the PackML rail and the counter**.
  Nothing important goes below y = 996.
- The sources line (`.sources`) sits at left 96 px, bottom 92 px, in mono at 15 px. It is muted and only present when
  needed.

## Runtime classes set by the engine
- `.slide.is-active`: the slide is on screen. Start entrance animations with
  `[data-slide="NN"].is-active .x { animation: ... }`.
- `[data-step="k"]` elements get `.is-on` when the current step is >= k (the engine adds/removes it in both
  directions). Default style: hidden (opacity 0, translateY 16px) → shown with `.is-on`. Use
  `data-step-mode="highlight"` to keep an element visible and only highlight it.
- `html.static` (the URL has `?static`): every animation is disabled and shows its final state; every step up to the
  requested one is on.
- URLs: `#NN` opens a slide; `#NN.k` opens a slide at step k.
- Videos: `<video class="vid" data-src="assets/video/x.mp4" poster="assets/video/x.jpg" muted playsinline loop
  data-autoplay></video>`. The engine loads the source near the slide, plays it on enter and pauses and rewinds it on
  leave.

## Design tokens (CSS custom properties, defined by the engine in tokens.css)
| Group | Tokens |
|---|---|
| Colours | `--stage-bg #DEDCD4`, `--slide-bg #ECEBE4`, `--paper #FAF9F5`, `--ink #0C0C0D`, `--ink-2 #2B2B2D`, `--muted #5F5E59`, `--line rgba(12,12,13,.14)`, `--lime #D9FF5C`, `--lime-2 #C8F03A`, `--run #1F9D57`, `--warn #E3A008`, `--alarm #D2263B` |
| Fonts | `--f-display` (Bricolage Grotesque 800), `--f-text` (Instrument Sans), `--f-mono` (Geist Mono) |
| Radii | `--r-xl 44px`, `--r-lg 30px`, `--r-md 18px` |
| Easing | `--ease-out` cubic-bezier(.16,1,.3,1), `--ease-snap` cubic-bezier(.8,0,.2,1.22) |

Type scale (px): display XL 168, display L 120, display M 88, title 64, lead 36, body 28, small 22, mono label 18
(caps, letter-spacing .14em).

## Component classes (provided by the engine in components.css; use them, extend them locally if needed)
- **Panels:** `.panel`, `.panel--ink`, `.panel--lime`.
- **Text:** `.h-display` (+ `.h-xl` / `.h-l` / `.h-m`), `.hl` (lime highlight swatch behind a word, animated in when
  active), `.label` (mono caps), `.lead`.
- **Stats:** `.stat`, with `.stat__num[data-count-to="0.997"][data-decimals="3"]`, `.stat__unit` and `.stat__cap`. The
  engine counts up on enter.
- **Chips:** `.chip.is-ok|.is-warn|.is-alarm`, with `.chip__dot`, `.chip__name` (`GVL_Bridge.eState`) and `.chip__val`
  (`EXECUTE`). Add `.chip--tick` so the value flashes when JS changes it (`el.dataset.val = ...`).
- **Badges and frames:** `.logo-badge` (`<img>` or inline svg + optional text), `.video-frame` (rounded, holds a
  `.vid`), `.sources`.
- **Hotspots:** `.hotspots` (relative container with the `<img>`) holding
  `.hs[data-step="k"][style="left:..;top:..;width:..;height:.."]` (px in the image's own displayed box). When any
  `.hs.is-on` is the latest step, everything else in the container dims (engine logic: `.hotspots.has-focus`; the
  current one gets `.is-current`).
- **Lane flow:** `.lanes` > `.lane` (label column + track) with `.node` cards and `.wire` SVG paths. `.part` is the
  travelling element (the slide JS moves it).

## Icons
Use the sprite: `<svg class="ic"><use href="assets/icons/icons.svg#ID"/></svg>`. It is sized by CSS and
`currentColor`, with lime accents via `--ic-accent`. IDs (exact):
- line: `conveyor`, `photo-eye`, `camera`, `lens-scan`, `ai-chip`, `quality`, `compare`;
- PLC: `plc`, `state-machine`, `robot-arm`, `gripper`, `bin`, `bins`, `recipe`, `gauge`, `timer`, `test-pass`;
- safety: `estop`, `door`, `bridge`, `shield`, `bell`, `warning`;
- people: `operator`, `maintenance`, `engineer`, `keypad`, `lock`;
- other: `cloud`, `github`, `twin`, `sensor`, `eye`, `bolt`, `check`, `cross`.

Animatable sub-parts carry classes such as `.belt-rollers`, `.lens-sweep`, `.arm-upper`, `.arm-fore`, `.beam` and
`.lamp`. Until the sprite exists, the `<use>` renders nothing; that is fine.

## Assets available now
- `assets/brand/` (BHOS logos), `assets/logos/` (codesys, ultralytics, mujoco, huggingface; more coming),
  `assets/team/`.
- `assets/renders/recon/*.png`: provisional dressed renders and AI views. Final renders will replace them with the
  same names or similar ones in assets/renders/.
- Videos are not ready yet: use a poster from assets/renders/recon/ and write the `<video>` markup with the final
  name, e.g. `assets/video/title-loop.mp4`, `full-run.mp4`, `softmotion.mp4`, `camera-eye.mp4`,
  `fault-scenario.mp4`, `defect-sorting.mp4`.
- HMI screenshots are not ready: the HMI slides start later.

## Copy rules (the judge rejects violations)
- No filler, no marketing sentences.
- No text that repeats the title.
- Prefer no subtitle.
- At most about 12 words of body text per slide, unless they are labels.
- No code.
- Every number comes from the facts list in docs or the spec; never invent one.

## Testing one slide (until the real engine lands, use the stub)
`python -I presentation/build.py` once it exists. Before then, open `presentation/src/engine/stub.html?slide=NN&step=k`:
a minimal harness that loads the tokens, the stub components and your slide, and scales the stage. Screenshot with
headless Chrome:
`"C:\Program Files\Google\Chrome\Application\chrome.exe" --headless=new --disable-gpu --hide-scrollbars --window-size=1920,1080 --virtual-time-budget=6000 --screenshot=<png> "file:///C:/dev/airc-deck/presentation/src/engine/stub.html?slide=NN&step=k&static=1"`
