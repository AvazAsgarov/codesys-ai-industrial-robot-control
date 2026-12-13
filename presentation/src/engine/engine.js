/* ==========================================================================
   DECK ENGINE
   One runtime for every slide. Slides never touch navigation; they declare
   markup (data-step, components) and, if they need code, register hooks:

       Deck.register(5, {
           enter(el, ctx)        { ... },   // the slide became current
           step(k, dir, el, ctx) { ... },   // render "after k clicks" (dir +1 / -1)
           leave(el, ctx)        { ... },   // stop loops; ctx timers stop by themselves
       });

   Contents
     1. Setup, helpers, public API
     2. Boot: collect slides, build chrome, initialise components
     3. Stage scaling
     4. Navigation: show / enter / leave / steps / settle
     5. Components: counters, chips, hotspots, videos, links
     6. Lane flow helper (Deck.flow)
     7. Chrome: PackML rail, counter, jump buffer, help, blank, laser, overview
     8. Input: keys, click, wheel, swipe, hash
   ========================================================================== */
(function () {
    'use strict';

    /* ===========================================
       1. SETUP, HELPERS, PUBLIC API
       =========================================== */
    const doc = document;
    const root = doc.documentElement;
    const query = new URLSearchParams(location.search);
    const STATIC = query.has('static');
    const REDUCED = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const PACKML = ['Stopped', 'Resetting', 'Idle', 'Starting', 'Execute', 'Completing', 'Complete'];
    const W = 1920;
    const H = 1080;
    /* Slide change: the new slide slides in by --slide-shift and fades up (expo out); the old one drifts the
       other way and fades out. Both are compositor-only (transform + opacity). Values come from tokens.css. */
    const MOVE = { inMs: 520, outMs: 300, inPx: 56, outPx: 36, inEase: 'cubic-bezier(.16,1,.3,1)', outEase: 'cubic-bezier(.4,0,.2,1)' };
    const PRIME_MS = 600;            // after a move, prepare the neighbours once the entrance has played
    const PRIME_MAX_MS = 2600;       // ... but never later than this

    const hooks = new Map();         // slide number -> hook object
    const slides = [];               // slide models in deck order
    let stage = null;
    let cur = -1;                    // index of the current slide
    let step = 0;                    // current step on it
    let scale = 1;
    let booted = false;
    let chipObserver = null;

    const pad = (n) => String(n).padStart(2, '0');
    const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
    const toNum = (v) => parseInt(String(v), 10);
    /* slide key: '05', 5 -> '5'; an inserted slide keeps its letter: '03b' -> '3b' */
    const toKey = (v) => { const t = /^0*(\d+[a-z]?)$/.exec(String(v).trim()); return t ? t[1] : ''; };
    const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
    const make = (tag, cls, html) => {
        const e = doc.createElement(tag);
        if (cls) e.className = cls;
        if (html != null) e.innerHTML = html;
        return e;
    };

    /* Cubic-bezier easing (same curves as the CSS tokens), for JS-driven motion. */
    function bezier(x1, y1, x2, y2) {
        const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
        const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
        const sx = (t) => ((ax * t + bx) * t + cx) * t;
        const sy = (t) => ((ay * t + by) * t + cy) * t;
        const dx = (t) => (3 * ax * t + 2 * bx) * t + cx;
        return function (x) {
            if (x <= 0) return 0;
            if (x >= 1) return 1;
            let t = x;
            for (let i = 0; i < 8; i++) {
                const e = sx(t) - x;
                if (Math.abs(e) < 1e-5) return sy(t);
                const d = dx(t);
                if (Math.abs(d) < 1e-6) break;
                t -= e / d;
            }
            let lo = 0, hi = 1;
            t = x;
            for (let i = 0; i < 30; i++) {
                const v = sx(t);
                if (Math.abs(v - x) < 1e-5) break;
                if (x > v) lo = t; else hi = t;
                t = (lo + hi) / 2;
            }
            return sy(t);
        };
    }
    const EASE = {
        out: bezier(.16, 1, .3, 1),
        snap: bezier(.8, 0, .2, 1.22),
        io: bezier(.65, 0, .35, 1),
        expo: (t) => (t >= 1 ? 1 : 1 - Math.pow(2, -10 * t)),
    };

    const Deck = {
        static: STATIC,
        reduced: REDUCED,
        instant: false,              // true while the engine restores a state without motion
        /* backReplay: arriving backward replays the entrance too; prime: raster the neighbours ahead (opt-in:
           on this laptop it measured no better than rastering on arrival, see AUTHORING.md) */
        config: { backReplay: false, prime: false, warmup: true },   // warmup: walk every slide once after load
        ease: EASE,
        bezier,
        register,
        go,                          // Deck.go(slideNumber, step)
        next,
        prev,
        chip: setChip,               // Deck.chip(el, value, level?)
        count: countTo,              // Deck.count(el, to?, { from, dur, delay }): count (again) to a value
        videoClock,                  // Deck.videoClock(video): time, cue, seek(t), onCue(fn)
        travel,                      // Deck.travel(node, path, { dur, ease }): along a motion path
        confetti,                    // Deck.confetti(slideEl, opts): one burst, gone on leave
        flow,                        // Deck.flow(lanesEl, opts) -> controller
        get slide() { return slides[cur] ? slides[cur].n : null; },
        get step() { return step; },
        get slides() { return slides.map((m) => ({ n: m.n, id: m.id, steps: m.steps, state: m.state })); },
        warmup: () => warmStart(true),   // Deck.warmup(): run the warm-up walk again
        get warm() { return { running: warm.running, done: warm.done, at: warm.i, total: warm.total }; },
        ready: null,
    };
    window.Deck = Deck;
    let readyResolve;
    Deck.ready = new Promise((r) => { readyResolve = r; });

    function register(n, h) {
        const key = toKey(n);
        if (!key) {
            console.error('[deck] Deck.register needs a slide number, got', n);
            return;
        }
        hooks.set(key, h || {});
        if (booted) {
            const m = slides.find((s) => s.key === key);
            if (m) m.steps = countSteps(m);
        }
    }

    /* Call a slide hook; an error in one slide never breaks the deck. */
    function call(m, name, ...args) {
        const h = hooks.get(m.key);
        if (!h || typeof h[name] !== 'function') return;
        try {
            h[name].apply(h, args);
        } catch (err) {
            console.error(`[deck] slide ${m.id} ${name}():`, err);
        }
    }

    /* ===========================================
       2. BOOT
       =========================================== */
    function boot() {
        if (booted) return;
        booted = true;
        stage = doc.querySelector('.deck-stage');
        if (!stage) {
            console.error('[deck] no .deck-stage');
            return;
        }
        if (STATIC) root.classList.add('static');
        if (REDUCED) root.classList.add('reduced');
        const cs = getComputedStyle(root);
        const token = (name, fallback) => {
            const v = parseFloat(cs.getPropertyValue(name));
            return Number.isFinite(v) ? v : fallback;
        };
        MOVE.inMs = token('--t-slide-in', MOVE.inMs / 1000) * 1000;
        MOVE.outMs = token('--t-slide-out', MOVE.outMs / 1000) * 1000;
        MOVE.inPx = token('--slide-shift', MOVE.inPx);
        MOVE.outPx = Math.round(MOVE.inPx * .65);
        if (REDUCED) Object.assign(MOVE, { inMs: 200, outMs: 160, inPx: 0, outPx: 0 });
        setupGsap();

        stage.querySelectorAll(':scope > .slide').forEach((el, index) => {
            const id = el.dataset.slide || pad(index + 1);
            const m = {
                el,
                index,
                id,
                n: toNum(id),
                key: toKey(id),
                state: (el.dataset.state || '').trim(),
                section: (el.dataset.section || '').trim(),
                chrome: (el.dataset.chrome || '').trim(),
                title: el.dataset.title || el.getAttribute('aria-label') || '',
                stepEls: [...el.querySelectorAll('[data-step]')].map((s) => ({ el: s, k: toNum(s.dataset.step) || 0 })),
                videos: [...el.querySelectorAll('video')],
                images: [...el.querySelectorAll('img')],
                counters: [],
                hotspots: [],
                chips: [],
                ctx: null,
                phase: 'hidden',         // hidden | primed | active | leaving
                primed: '',              // 'next': entrance paused on its first frame; 'prev': final look
                anim: null,              // the slide's own enter / exit animation
                decoded: false,
            };
            m.steps = countSteps(m);
            el.setAttribute('aria-hidden', 'true');
            el.inert = true;
            slides.push(m);
        });

        /* a logo badge without text is a round badge (CSS cannot see bare text nodes) */
        stage.querySelectorAll('.logo-badge').forEach((b) => {
            if (!b.textContent.trim()) b.classList.add('is-round');
        });
        slides.forEach((m) => {
            initCounters(m);
            initChips(m);
            initHotspots(m);
            initVideos(m);
        });
        initChipObserver();
        buildChrome();
        fit();
        addEventListener('resize', fit);
        bindInput();

        const fonts = doc.fonts && doc.fonts.ready ? doc.fonts.ready : Promise.resolve();
        const timeout = new Promise((r) => setTimeout(r, 2500));
        Promise.race([fonts, timeout]).then(start);
    }

    function start() {
        const t = parseHash(location.hash) || { i: 0, k: 0 };
        show(t.i, t.k, 1, 'enter');
        runNavParam().then(() => {
            root.dataset.deck = 'ready';
            readyResolve();
            if (Deck.config.warmup && !query.has('nav')) warmStart(false);
        });
    }

    /* The step count: the largest of data-steps, every data-step="k" and a hook's `steps`. */
    function countSteps(m) {
        const h = hooks.get(m.key) || {};
        let k = toNum(m.el.dataset.steps) || 0;
        m.stepEls.forEach((s) => { k = Math.max(k, s.k); });
        if (Number.isFinite(h.steps)) k = Math.max(k, h.steps);
        return k;
    }

    function setupGsap() {
        const g = window.gsap;
        if (!g) return;
        if (window.MotionPathPlugin) g.registerPlugin(window.MotionPathPlugin);
        if (window.CustomEase) {
            g.registerPlugin(window.CustomEase);
            window.CustomEase.create('deck-out', '.16,1,.3,1');
            window.CustomEase.create('deck-snap', '.8,0,.2,1.22');
            window.CustomEase.create('deck-pop', '.34,1.56,.64,1');
        }
        /* ?static: every GSAP tween reaches its end at once. */
        if (STATIC) g.globalTimeline.timeScale(1000);
    }

    /* ===========================================
       3. STAGE SCALING (fixed 1920x1080, letterboxed)
       =========================================== */
    function fit() {
        const vw = innerWidth;
        const vh = innerHeight;
        scale = Math.min(vw / W, vh / H);
        stage.style.transform = `translate(${(vw - W * scale) / 2}px, ${(vh - H * scale) / 2}px) scale(${scale})`;
        root.style.setProperty('--laser-size', `${Math.ceil(Math.hypot(vw, vh) * 2 + 40)}px`);
        root.style.setProperty('--laser-r', `${Math.round(118 * scale)}px`);
        if (overview.on) layoutOverview();
    }

    /* ===========================================
       4. NAVIGATION
       =========================================== */

    /* show(index, step, dir, mode): mode 'enter' plays the entrance, 'instant' restores the state at once.
       Never blocked by a running transition: a press mid-transition hurries the older exits along, turns the
       slide that was still coming in into the one going out (from where it is), and moves on. */
    function show(i, k, dir, mode) {
        if (!slides.length) return;
        warmPause();
        i = clamp(i, 0, slides.length - 1);
        const m = slides[i];
        k = clamp(k | 0, 0, m.steps);
        if (i === cur) {
            toStep(k, mode === 'instant');
            return;
        }
        slides.forEach((s) => {
            if (s.phase === 'leaving' && s.anim && s !== m) s.anim.updatePlaybackRate(4);
        });
        const old = slides[cur];
        if (old) leave(old, dir);
        cur = i;
        step = 0;
        enter(m, k, dir, mode);
        afterMove(true);
    }

    /* The slide's on-screen opacity and transform while its own animation runs (null when at rest). */
    function currentLook(m) {
        if (!m.anim || m.anim.playState !== 'running') return null;
        const cs = getComputedStyle(m.el);
        return { opacity: cs.opacity, transform: cs.transform || 'none' };
    }
    function animateSlide(m, from, to, ms, easing, fill) {
        if (m.anim) m.anim.cancel();
        m.anim = m.el.animate([from, to], { duration: ms, easing, fill });
        return m.anim;
    }

    function enter(m, k, dir, mode) {
        const el = m.el;
        const instant = STATIC || mode === 'instant';
        const look = currentLook(m);                     // coming back while it was still going out
        if (m.phase === 'leaving') {
            hide(m);
            if (!instant) void el.offsetWidth;           // restart the entrance animations
        }
        if (m.phase === 'primed') unprime(m, true);     // a primed 'next' keeps its paused entrance: it starts now
        m.phase = 'active';
        Deck.instant = instant;
        m.ctx = makeCtx(m);
        el.classList.add('is-active');                   // the entrance (re)plays
        el.removeAttribute('aria-hidden');
        el.inert = false;
        syncVideos();
        playVideos(m, 0);
        call(m, 'enter', el, m.ctx);

        /* Restore the step state without motion: render step 0, then replay the clicks 1..k (on jumps
           and when arriving backward), so step code that builds on the previous step is exact too.
           Only the step transitions are settled; the entrance animations keep playing. */
        Deck.instant = true;
        applySteps(m, 0);
        call(m, 'step', 0, 1, el, m.ctx);
        for (let j = 1; j <= k; j++) {
            step = j;
            applySteps(m, j);
            call(m, 'step', j, 1, el, m.ctx);
            playVideos(m, j);
        }
        step = k;
        updateHotspots(m, true);
        settle(m, !instant);
        flushChips(true);
        Deck.instant = false;
        startCounters(m, 0, k, instant);
        if (STATIC) return;
        const from = look || { opacity: 0, transform: `translateX(${dir * MOVE.inPx}px)` };
        animateSlide(m, from, { opacity: 1, transform: 'none' }, MOVE.inMs, MOVE.inEase, 'none');
    }

    /* Leaving: hooks and timers stop and videos pause at once; the slide keeps .is-active while it drifts
       out (its loops keep running, nothing snaps), then hide() resets it. */
    function leave(m, dir) {
        const el = m.el;
        call(m, 'leave', el, m.ctx);
        if (m.ctx) m.ctx._cleanup();
        m.ctx = null;
        (m.fx || []).slice().forEach((x) => x.stop());
        if (tilt.el && el.contains(tilt.el)) tiltTo(null);
        stopCounters(m);
        pauseVideos(m);
        el.setAttribute('aria-hidden', 'true');
        el.inert = true;
        if (STATIC) {
            hide(m);
            return;
        }
        const look = currentLook(m) || { opacity: 1, transform: 'none' };
        m.phase = 'leaving';
        el.classList.add('is-leaving');
        const ms = Math.max(140, MOVE.outMs * clamp(parseFloat(look.opacity) || 0, 0, 1));
        const a = animateSlide(m, look, { opacity: 0, transform: `translateX(${-dir * MOVE.outPx}px)` },
            ms, MOVE.outEase, 'forwards');
        a.onfinish = () => { if (m.anim === a) hide(m); };
    }

    /* Off screen: no classes, pristine state, videos rewound. */
    function hide(m) {
        if (m.anim) { m.anim.cancel(); m.anim = null; }
        m.el.classList.remove('is-active', 'is-leaving', 'is-primed');
        m.phase = 'hidden';
        m.primed = '';
        resetSlide(m);
        rewindVideos(m);
    }

    /* ---------- After a move, once the entrance has played: decode the neighbours' images ----------
       Always: the images (and posters) of the previous slide and the next two are decoded off the main thread.
       Opt-in (Deck.config.prime = true): the next slide also waits visible at opacity 0 (will-change: opacity,
       so the compositor rasters it) with .is-active and its entrance paused on its first frame, and the previous
       one waits in its final look. Measured on this laptop under load it did not beat rastering on arrival, so
       it is off by default. */
    let primeTimer = 0;
    function schedulePrime() {
        clearTimeout(primeTimer);
        if (STATIC) return;
        const at = cur;
        const t0 = performance.now();
        /* wait until the current slide's finite animations (its entrance) are done, so the extra raster
           work never competes with motion on screen; loops do not count */
        const later = () => {
            if (cur !== at || overview.on) return;
            const m = slides[cur];
            let left = 0;
            for (const a of m.el.getAnimations({ subtree: true })) {
                const tm = a.effect && a.effect.getComputedTiming();
                if (!tm || tm.endTime === Infinity || a.playState !== 'running') continue;
                left = Math.max(left, (tm.endTime - (tm.localTime || 0)) / (a.playbackRate || 1));
            }
            const waited = performance.now() - t0;
            if (left > 30 && waited + left < PRIME_MAX_MS) {
                primeTimer = setTimeout(later, left + 60);
                return;
            }
            const run = () => {
                if (cur !== at || overview.on) return;
                primeNeighbours();
                for (let d = -1; d <= 2; d++) decodeImages(slides[cur + d]);
            };
            if (window.requestIdleCallback) requestIdleCallback(run, { timeout: 500 }); else run();
        };
        primeTimer = setTimeout(later, PRIME_MS);
    }
    function primeNeighbours() {
        slides.forEach((s) => {
            if (s.phase === 'active' || s.phase === 'leaving') return;
            const near = s.index === cur + 1 ? 'next' : (s.index === cur - 1 ? 'prev' : '');
            const want = Deck.config.prime ? near : '';
            if (!want) { if (s.phase === 'primed') unprime(s); return; }
            if (s.phase === 'primed' && s.primed === want) return;
            if (s.phase === 'primed') unprime(s);
            s.el.classList.add('is-primed');
            if (want === 'next') s.el.classList.add('is-active');
            s.phase = 'primed';
            s.primed = want;
        });
    }
    function unprime(s, entering) {
        s.el.classList.remove('is-primed');
        if (!entering) s.el.classList.remove('is-active');
        s.phase = 'hidden';
        s.primed = '';
    }
    function unprimeAll() {
        clearTimeout(primeTimer);
        slides.forEach((s) => {
            if (s.phase === 'primed') unprime(s);
            else if (s.phase === 'leaving') hide(s);
        });
    }
    /* Decode a slide's images (and video posters) off the main thread before they are needed. */
    function decodeImages(m) {
        if (!m || m.decoded) return;
        m.decoded = true;
        m.images.forEach((img) => { if (img.decode) img.decode().catch(() => {}); });
        m.videos.forEach((v) => {
            if (!v.poster) return;
            const im = new Image();
            im.src = v.poster;
            if (im.decode) im.decode().catch(() => {});
        });
    }

    /* ---------- Warm-up: every slide drawn once, unseen, so the first real visit is cheap ----------
       After load (and with Shift+W) the engine walks the other slides one by one: each is drawn for a moment
       at opacity 0 behind the current slide (will-change: opacity, so the compositor rasters it), with all
       its steps on, its images decoded. That uploads the images, compiles the GPU shaders and fills the
       caches the first visit would otherwise pay for during the talk. The slide is inert and never on top;
       the walk waits while anything moves (a slide change, an entrance) and steps aside for every press.
       Progress shows only in the help (?) and the overview (O). */
    const WARM_HOLD_MS = 450;
    const warm = { list: [], i: 0, total: 0, cur: null, timer: 0, running: false, done: false, moved: 0 };
    function warmStart(force) {
        if (STATIC || !slides.length || (warm.running && !force)) return;
        const after = slides.filter((s) => s.index > cur).concat(slides.filter((s) => s.index < cur));
        Object.assign(warm, { list: after.map((s) => s.index), i: 0, total: after.length, running: true, done: false });
        warmLater(force ? 300 : 1500);
        warmHint();
    }
    function warmLater(ms) {
        clearTimeout(warm.timer);
        warm.timer = setTimeout(warmNext, ms);
    }
    /* not while a slide changes, its entrance plays (about 1.6 s) or a step was just taken */
    function warmBusy() {
        return overview.on || slides.some((s) => s.phase === 'leaving') || performance.now() - warm.moved < 1600;
    }
    function warmNext() {
        if (!warm.running) return;
        if (warm.cur) { warmEnd(warm.cur); warm.cur = null; }
        if (warmBusy()) { warmLater(400); return; }
        while (warm.i < warm.list.length) {
            const s = slides[warm.list[warm.i++]];
            if (s.index === cur || s.phase !== 'hidden') continue;
            s.el.classList.add('is-warming');
            applySteps(s, s.steps, true);
            settle(s);                                   // step reveals at their end at once
            decodeImages(s);
            warm.cur = s;
            warmHint();
            warmLater(WARM_HOLD_MS);
            return;
        }
        warm.running = false;
        warm.done = true;
        warmHint();
    }
    function warmEnd(s) {
        s.el.classList.remove('is-warming');
        resetSlide(s);
    }
    /* a press, the overview: the slide being warmed goes away at once and is retried later */
    function warmPause() {
        warm.moved = performance.now();
        if (!warm.running) return;
        if (warm.cur) { warmEnd(warm.cur); warm.cur = null; warm.i = Math.max(0, warm.i - 1); }
        warmLater(1800);
    }
    function warmHint() {
        if (!ui.warm) return;
        ui.warm.textContent = warm.running ? `Warm-up ${Math.min(warm.i, warm.total)} / ${warm.total}`
            : (warm.done ? 'Warm-up done' : 'Shift + W: warm up');
    }

    /* Back to the pristine authored state: no steps on, chips at their initial values. */
    function resetSlide(m) {
        applySteps(m, 0, true);
        m.hotspots.forEach((h) => { h.box.classList.remove('has-focus'); h.on = false; });
        m.chips.forEach((c) => {
            c.el.className = c.cls;
            if (c.el.dataset.val !== c.val) c.el.dataset.val = c.val;
            writeChip(c.el, c.val, false);
        });
        m.counters.forEach(resetCounter);
        flushChips(true);
        for (const a of m.el.getAnimations({ subtree: true })) {
            if (typeof CSSTransition !== 'undefined' && a instanceof CSSTransition) a.finish();
        }
    }

    function toStep(k, instant) {
        const m = slides[cur];
        if (!m) return;
        warm.moved = performance.now();
        k = clamp(k, 0, m.steps);
        if (k === step) return;
        const dir = k > step ? 1 : -1;
        const from = step;
        Deck.instant = !!instant || STATIC;
        while (step !== k) {
            step += dir;
            applySteps(m, step);
            call(m, 'step', step, dir, m.el, m.ctx);
            playVideos(m, step, dir);
        }
        if (dir > 0) startCounters(m, from + 1, k, Deck.instant);
        updateHotspots(m, Deck.instant);
        if (Deck.instant) settle(m);
        flushChips(Deck.instant);
        Deck.instant = false;
        afterMove(false);
    }

    function applySteps(m, k, quiet) {
        for (const s of m.stepEls) {
            s.el.classList.toggle('is-on', s.k <= k);
            s.el.classList.toggle('is-current', !quiet && k > 0 && s.k === k);
        }
        m.el.dataset.at = String(k);
        m.el.style.setProperty('--step', String(k));
    }

    /* Jump every finite CSS animation / transition inside the slide to its end (loops keep running).
       transitionsOnly: finish the CSS transitions (step reveals) but let the entrance animations play. */
    function settle(m, transitionsOnly) {
        for (const a of m.el.getAnimations({ subtree: true })) {
            if (a.effect && a.effect.target === m.el) continue;          // keep the slide cross-fade
            if (transitionsOnly && !(typeof CSSTransition !== 'undefined' && a instanceof CSSTransition)) continue;
            const t = a.effect ? a.effect.getComputedTiming() : null;
            if (t && t.endTime !== Infinity) {
                try { a.finish(); } catch (e) { /* not finishable */ }
            }
        }
    }

    function next() {
        const m = slides[cur];
        if (!m) return;
        if (step < m.steps) toStep(step + 1);
        else if (cur < slides.length - 1) show(cur + 1, 0, 1, 'enter');
    }
    function prev() {
        if (!slides[cur]) return;
        if (step > 0) toStep(step - 1);
        else if (cur > 0) {
            const p = slides[cur - 1];
            show(cur - 1, p.steps, -1, Deck.config.backReplay ? 'enter' : 'instant');
        }
    }
    function nextSlide() { if (cur < slides.length - 1) show(cur + 1, 0, 1, 'enter'); }
    function prevSlide() { if (cur > 0) show(cur - 1, 0, -1, 'enter'); }

    /* Deck.go(slideNumber, step): by the slide's data-slide number (falls back to its position). */
    function go(n, k = 0) {
        const i = indexOf(n);
        if (i < 0) return;
        show(i, k, i >= cur ? 1 : -1, 'enter');
    }
    function indexOf(n) {
        const v = toNum(n);
        if (!Number.isFinite(v)) return -1;
        const byNumber = slides.findIndex((m) => m.key === toKey(n));
        if (byNumber >= 0) return byNumber;
        return v >= 1 && v <= slides.length ? v - 1 : -1;
    }

    function afterMove(slideChanged) {
        updateRail(slideChanged);
        syncHash();
        if (slideChanged) schedulePrime();
    }

    function parseHash(hash) {
        const mt = /^#(\d+[a-z]?)(?:\.(\d+))?$/.exec(hash || '');
        if (!mt) return null;
        const i = indexOf(mt[1]);
        if (i < 0) return null;
        return { i, k: mt[2] ? toNum(mt[2]) : 0 };
    }
    function syncHash() {
        const m = slides[cur];
        if (!m) return;
        const h = '#' + m.id + (step ? '.' + step : '');
        if (location.hash !== h) history.replaceState(null, '', location.pathname + location.search + h);
    }

    /* ?nav=nnp  replays clicks after load: n = next, p = prev, N / P = next / previous slide.
       Live mode waits &navDelay=ms (default 900) between clicks. Used by tools/shoot.py. */
    function runNavParam() {
        const seq = (query.get('nav') || '').replace(/[^nNpP]/g, '');
        if (!seq) return Promise.resolve();
        const act = { n: next, p: prev, N: nextSlide, P: prevSlide };
        if (STATIC) {
            for (const c of seq) act[c]();
            return Promise.resolve();
        }
        const delay = toNum(query.get('navDelay')) || 900;
        return seq.split('').reduce((p, c) => p.then(() => new Promise((r) => setTimeout(() => { act[c](); r(); }, delay))),
            Promise.resolve());
    }

    /* Helpers handed to hooks as `ctx`; everything registered here stops when the slide is left. */
    function makeCtx(m) {
        const timers = new Set();
        const frames = new Set();
        const cleanups = [];
        let gctx = null;
        const ctx = {
            el: m.el,
            n: m.n,
            id: m.id,
            steps: m.steps,
            static: STATIC,
            reduced: REDUCED,
            get instant() { return Deck.instant; },
            get step() { return cur === m.index ? step : 0; },
            $: (sel) => m.el.querySelector(sel),
            $$: (sel) => [...m.el.querySelectorAll(sel)],
            later(fn, ms) {
                const id = setTimeout(() => { timers.delete(id); fn(); }, ms);
                timers.add(id);
                return id;
            },
            every(fn, ms) {
                const id = setInterval(fn, ms);
                timers.add(id);
                return id;
            },
            /* loop(fn): fn(elapsedMs, deltaMs) every frame until it returns false or the slide is left. */
            loop(fn) {
                const h = { id: 0 };
                const t0 = performance.now();
                let last = t0;
                const tick = (now) => {
                    const r = fn(now - t0, now - last);
                    last = now;
                    if (r === false) { frames.delete(h); return; }
                    h.id = requestAnimationFrame(tick);
                };
                h.id = requestAnimationFrame(tick);
                frames.add(h);
                return h;
            },
            onLeave(fn) { cleanups.push(fn); },
            /* gsap(fn): run GSAP code in a context that is reverted (inline styles restored) on leave. */
            gsap(fn) {
                if (!window.gsap) return null;
                if (!gctx) gctx = window.gsap.context(() => {}, m.el);
                gctx.add(fn);
                return gctx;
            },
            _cleanup() {
                timers.forEach((id) => { clearTimeout(id); clearInterval(id); });
                frames.forEach((h) => cancelAnimationFrame(h.id));
                timers.clear();
                frames.clear();
                cleanups.splice(0).forEach((fn) => {
                    try { fn(); } catch (err) { console.error(`[deck] slide ${m.id} onLeave:`, err); }
                });
                if (gctx) { gctx.revert(); gctx = null; }
            },
        };
        return ctx;
    }

    /* ===========================================
       5. COMPONENTS
       =========================================== */

    /* ---------- 5.1 Counters: [data-count] / [data-count-to] count up when they appear ----------
       <span data-count="0.997">0.997</span>: from 0 (data-from) to the value, expo out, 1.2 s (data-dur),
       after data-delay ms; decimals as written in the value (or data-decimals). The HTML text stays the
       final value (static, no JS); tabular figures and a min-width keep the width still while counting.
       data-count-style="roll": an odometer, one column of digits per place, rolled with translateY.
       Deck.count(el, to, { from, dur, delay }) counts an element to a new value (from the shown one). */
    function initCounters(m) {
        m.counters = [...m.el.querySelectorAll('[data-count-to], [data-count]')].map((el) => makeCounter(m, el));
    }
    function makeCounter(m, el) {
        const d = el.dataset;
        const raw = String(d.countTo != null ? d.countTo : (d.count != null ? d.count : el.textContent)).trim();
        const to = parseFloat(raw);
        const dec = d.decimals != null ? toNum(d.decimals) : ((raw.split('.')[1] || '').length);
        const host = el.closest('[data-step]');
        const delay = d.countDelay != null ? d.countDelay : d.delay;
        const c = {
            el,
            to,
            dec,
            from: parseFloat(d.countFrom != null ? d.countFrom : (d.from || '0')) || 0,
            k: host && m.el.contains(host) ? toNum(host.dataset.step) || 0 : 0,
            delay: delay != null ? toNum(delay) : null,
            dur: toNum(d.countDur != null ? d.countDur : d.dur) || 1200,
            raf: 0,
            minW: 0,
            text: '',
            shown: to,
            roll: d.countStyle === 'roll' ? [] : null,
        };
        c.text = format(c, to);
        c.orig = { to, text: c.text, dec };
        if (getComputedStyle(el).display === 'inline') el.style.display = 'inline-block';   // so min-width holds
        if (c.roll) buildRoll(c); else el.textContent = c.text;
        return c;
    }
    function format(c, v) { return v.toFixed(c.dec); }
    function findCounter(el) {
        for (const s of slides) {
            const c = s.counters.find((x) => x.el === el);
            if (c) return c;
        }
        return null;
    }
    /* the odometer: one clipped column per digit, symbols (. , -) stay put */
    function buildRoll(c) {
        const el = c.el;
        const s = c.text;
        const strip = '<i>0</i><i>1</i><i>2</i><i>3</i><i>4</i><i>5</i><i>6</i><i>7</i><i>8</i><i>9</i><i>0</i>';
        const box = make('span', 'roll');
        box.setAttribute('aria-hidden', 'true');
        let place = s.split('.')[0].replace(/[^0-9]/g, '').length - 1;
        c.roll = [];
        for (const ch of s) {
            if (ch >= '0' && ch <= '9') {
                const col = make('span', 'roll__col', `<span class="roll__strip">${strip}</span>`);
                box.append(col);
                c.roll.push({ col, strip: col.firstChild, place, lead: '' });
                place -= 1;
            } else {
                box.append(make('span', 'roll__sym', esc(ch)));
            }
        }
        el.setAttribute('aria-label', s);
        el.textContent = '';
        el.append(box);
        setRoll(c, c.to);
    }
    function setRoll(c, v) {
        const unit = Math.pow(10, -c.dec);
        const a = Math.round(Math.abs(v) / unit * 1e6) / 1e6 * unit;       // no float dust (0.997 stays 0.997)
        c.roll.forEach((r) => {
            const w = Math.pow(10, r.place);
            const q = a / w;
            let o;
            if (r.place === -c.dec) o = q % 10;                                // the last place spins freely
            else {
                /* a wheel turns only while every wheel below it rolls from 9 to 0 (a real odometer) */
                const below = a - Math.floor(q + 1e-9) * w;
                o = Math.floor(q + 1e-9) % 10 + clamp((below - (w - unit)) / unit, 0, 1);
            }
            r.strip.style.setProperty('--o', o.toFixed(3));
            const lead = r.place > 0 && q < 1 ? clamp(q * 1.6 - .6, 0, 1).toFixed(2) : '';  // leading zeros fade
            if (lead !== r.lead) { r.lead = lead; r.col.style.opacity = lead; }
        });
    }
    function showCount(c, v) {
        c.shown = v;
        if (c.roll) setRoll(c, v);
        else c.el.textContent = v === c.to ? c.text : format(c, v);
    }
    function startCounters(m, kFrom, kTo, instant) {
        m.counters.forEach((c) => {
            if (c.k < kFrom || c.k > kTo) return;
            runCounter(c, instant, c.k === 0 ? 350 : 200);
        });
    }
    function runCounter(c, instant, defDelay, from, dur) {
        if (c instanceof Element) {
            c = findCounter(c);
            if (!c) return;
        }
        cancelAnimationFrame(c.raf);
        if (instant || STATIC || REDUCED || !Number.isFinite(c.to)) {
            showCount(c, c.to);
            return;
        }
        const el = c.el;
        if (!c.roll) {
            el.textContent = c.text;
            if (!c.minW) c.minW = el.offsetWidth;                           // the final text's width, once
            el.style.minWidth = c.minW ? c.minW + 'px' : '';                // no jitter while counting
        }
        const v0 = from != null ? from : c.from;
        showCount(c, v0);
        const t0 = performance.now() + (c.delay != null ? c.delay : (defDelay || 0));
        const d = dur || c.dur;
        const tick = (now) => {
            const p = clamp((now - t0) / d, 0, 1);
            showCount(c, p >= 1 ? c.to : v0 + (c.to - v0) * EASE.expo(p));
            if (p < 1) c.raf = requestAnimationFrame(tick);
        };
        c.raf = requestAnimationFrame(tick);
    }
    /* Deck.count(el, to, { from, dur, delay, decimals }): count to a new value; Deck.count(el): replay. */
    function countTo(el, to, o = {}) {
        if (!el) return;
        let c = findCounter(el);
        if (!c) {
            const m = slides.find((s) => s.el.contains(el));
            if (!m) return;
            c = makeCounter(m, el);
            m.counters.push(c);
        }
        let from = o.from;
        if (to != null && Number.isFinite(+to)) {
            if (from == null) from = c.shown;
            if (o.decimals != null) c.dec = o.decimals;
            const oldText = c.text;
            c.to = +to;
            c.text = format(c, c.to);
            c.minW = 0;
            if (c.roll && c.text.replace(/[0-9]/g, '0') !== oldText.replace(/[0-9]/g, '0')) buildRoll(c);
        }
        const delay = c.delay;
        c.delay = o.delay != null ? o.delay : 0;
        runCounter(c, Deck.instant, 0, from, o.dur);
        c.delay = delay;
    }
    function resetCounter(c) {
        cancelAnimationFrame(c.raf);
        if (c.to !== c.orig.to || c.dec !== c.orig.dec) {
            const oldText = c.text;
            Object.assign(c, { to: c.orig.to, text: c.orig.text, dec: c.orig.dec, minW: 0 });
            if (c.roll && c.text.replace(/[0-9]/g, '0') !== oldText.replace(/[0-9]/g, '0')) buildRoll(c);
        }
        showCount(c, c.to);
    }
    function stopCounters(m) {
        m.counters.forEach((c) => { cancelAnimationFrame(c.raf); showCount(c, c.to); });
    }

    /* ---------- 5.2 PLC tag chips ---------- */
    function initChips(m) {
        m.chips = [...m.el.querySelectorAll('.chip')].map((el) => {
            if (!el.querySelector('.chip__dot')) el.prepend(make('i', 'chip__dot'));
            let name = el.querySelector('.chip__name');
            if (!name && el.dataset.name) {
                name = make('span', 'chip__name');
                name.textContent = el.dataset.name;
                el.querySelector('.chip__dot').after(name);
            }
            if (name && !name.querySelector('.chip__ns')) {
                const t = name.textContent.trim().replace(/\s*=\s*$/, '');
                const dot = t.lastIndexOf('.');
                name.innerHTML = dot > 0 ? `<span class="chip__ns">${esc(t.slice(0, dot + 1))}</span>${esc(t.slice(dot + 1))}` : esc(t);
            }
            let val = el.querySelector('.chip__val');
            if (!val) { val = make('span', 'chip__val'); el.append(val); }
            if (el.dataset.val == null) el.dataset.val = val.textContent.trim();
            val.innerHTML = '';
            val.append(make('span', 'chip__v', esc(el.dataset.val)));
            return { el, val: el.dataset.val, cls: el.className };
        });
    }
    function initChipObserver() {
        chipObserver = new MutationObserver((records) => handleChipRecords(records, false));
        chipObserver.observe(stage, { subtree: true, attributes: true, attributeFilter: ['data-val'] });
    }
    function handleChipRecords(records, quiet) {
        const seen = new Set();
        records.forEach((r) => {
            const el = r.target;
            if (seen.has(el) || !el.classList || !el.classList.contains('chip')) return;
            seen.add(el);
            const live = !quiet && !STATIC && !REDUCED && el.classList.contains('chip--tick')
                && !!el.closest('.slide.is-active');
            writeChip(el, el.dataset.val, live);
        });
    }
    /* Apply pending data-val changes now (quietly while restoring a state). */
    function flushChips(quiet) {
        if (chipObserver) handleChipRecords(chipObserver.takeRecords(), quiet);
    }
    function writeChip(el, v, live) {
        const box = el.querySelector('.chip__val');
        if (!box) return;
        v = v == null ? '' : String(v);
        const last = [...box.children].filter((x) => x.classList.contains('chip__v')).pop();
        if (last && last.textContent === v && !last.classList.contains('is-out')) return;
        box.querySelectorAll('.is-out, .chip__flash').forEach((x) => x.remove());
        const nu = make('span', 'chip__v', esc(v));
        if (!live || !last) {
            box.innerHTML = '';
            box.append(nu);
            return;
        }
        /* Compositor-only tick: the old value rolls out, the new one rolls in, and a lime copy of the box (ink
           text, rolling the same way) lies on top and fades out. Only transform and opacity animate: an animated
           background-color here crashed Chrome's renderer after ~20 s of ticking (slide 04). */
        const OUT = [{ transform: 'none', opacity: 1 }, { transform: 'translateY(-115%)', opacity: 0 }];
        const IN = [{ transform: 'translateY(115%)', opacity: 0 }, { transform: 'none', opacity: 1 }];
        const tOut = { duration: 360, easing: 'cubic-bezier(.6,0,.3,1)', fill: 'forwards' };
        const tIn = { duration: 520, easing: 'cubic-bezier(.16,1,.3,1)' };
        last.classList.add('is-out');
        last.animate(OUT, tOut).onfinish = () => last.remove();
        box.append(nu);
        nu.animate(IN, tIn);
        box.querySelectorAll('.chip__flash').forEach((x) => x.remove());
        const flash = make('span', 'chip__flash');
        flash.setAttribute('aria-hidden', 'true');
        const fOld = make('span', 'chip__v', esc(last.textContent));
        const fNew = make('span', 'chip__v', esc(v));
        flash.append(fOld, fNew);
        box.append(flash);
        fOld.animate(OUT, tOut);
        fNew.animate(IN, tIn);
        flash.animate([{ opacity: 1 }, { opacity: 1, offset: .25 }, { opacity: 0 }],
            { duration: 1100, easing: 'ease-out', fill: 'forwards' }).onfinish = () => flash.remove();
        const dot = el.querySelector('.chip__dot');
        if (dot) dot.animate([{ scale: '1.9' }, { scale: '1' }], { duration: 600, easing: 'cubic-bezier(.16,1,.3,1)' });
    }
    /* Deck.chip(el, value, level): level = 'ok' | 'warn' | 'alarm' | 'off' (optional). */
    function setChip(el, v, level) {
        if (!el) return;
        if (level) {
            el.classList.remove('is-ok', 'is-warn', 'is-alarm', 'is-off');
            el.classList.add('is-' + level);
        }
        el.dataset.val = v;
    }

    /* ---------- 5.3 Hotspots ---------- */
    const SVGNS = 'http://www.w3.org/2000/svg';
    function initHotspots(m) {
        m.el.querySelectorAll('.hotspots').forEach((box, bi) => {
            const items = [...box.querySelectorAll('.hs')].map((el) => {
                const k = toNum(el.dataset.step) || 0;
                if (!el.querySelector('.hs__pin')) {
                    const p = make('span', 'hs__pin');
                    p.textContent = el.dataset.pinLabel || String(k);
                    p.setAttribute('aria-hidden', 'true');
                    el.append(p);
                }
                el.setAttribute('role', 'button');
                el.setAttribute('tabindex', '-1');
                if (!el.dataset.link) el.dataset.link = 'hs-' + k;
                return { el, k };
            });
            const perStep = {};
            items.forEach((it) => { perStep[it.k] = (perStep[it.k] || 0) + 1; });
            const holes = Math.max(1, ...Object.values(perStep));
            const id = `deck-veil-${m.id}-${bi}`;
            const veil = make('div', 'hotspots__veil');
            const svg = doc.createElementNS(SVGNS, 'svg');
            svg.setAttribute('aria-hidden', 'true');
            let mask = '';
            let rings = '';
            for (let i = 0; i < holes; i++) {
                mask += '<rect class="veil-hole" rx="14" fill="#000"/>';
                rings += '<rect class="veil-ring" rx="14"/>';
            }
            svg.innerHTML = `<defs><mask id="${id}" maskUnits="userSpaceOnUse" x="0" y="0"><rect class="veil-base" fill="#fff"/>${mask}</mask></defs>`
                + `<rect class="veil-fill" mask="url(#${id})"/>${rings}`;
            veil.append(svg);
            const img = box.querySelector(':scope > img, :scope > video, :scope > picture');
            if (img) img.after(veil); else box.prepend(veil);
            m.hotspots.push({
                box, items, veil, svg, on: false,
                holes: [...svg.querySelectorAll('.veil-hole')],
                rings: [...svg.querySelectorAll('.veil-ring')],
            });
        });
        /* side lists link to their pins */
        m.el.querySelectorAll('.hs-list > [data-step]').forEach((li) => {
            if (!li.dataset.link) li.dataset.link = 'hs-' + (toNum(li.dataset.step) || 0);
        });
    }
    function updateHotspots(m, instant) {
        m.hotspots.forEach((h) => {
            const now = h.items.filter((it) => it.k === step && step > 0);
            if (!now.length) {
                h.box.classList.remove('has-focus');
                h.on = false;
                return;
            }
            const bw = h.box.offsetWidth;
            const bh = h.box.offsetHeight;
            h.svg.setAttribute('viewBox', `0 0 ${bw} ${bh}`);
            const base = h.svg.querySelector('.veil-base');
            const fill = h.svg.querySelector('.veil-fill');
            const maskEl = h.svg.querySelector('mask');
            [base, fill].forEach((r) => { r.setAttribute('width', bw); r.setAttribute('height', bh); });
            maskEl.setAttribute('width', bw);
            maskEl.setAttribute('height', bh);
            const P = 7;                                          // breathing room around each box
            const rects = now.map((it) => [it.el.offsetLeft - P, it.el.offsetTop - P,
                it.el.offsetWidth + 2 * P, it.el.offsetHeight + 2 * P]);
            const snap = instant || !h.on;
            if (snap) h.veil.classList.add('no-anim');
            h.holes.forEach((r, i) => {
                const [x, y, w, hh] = rects[i] || rects[0];
                const css = `x:${x}px;y:${y}px;width:${w}px;height:${hh}px`;
                r.setAttribute('style', css);
                h.rings[i].setAttribute('style', css);
            });
            if (snap) {
                void h.veil.getBoundingClientRect();
                h.veil.classList.remove('no-anim');
            }
            h.box.classList.add('has-focus');
            h.on = true;
        });
    }

    /* ---------- 5.4 Videos ----------
       The source loads only near the slide: the current and the next slide buffer (preload auto), the one
       after that reads its metadata, the previous one keeps what it has (paused), the rest are released
       (src removed, decoder freed; the poster stays). Nothing here ever waits: play() is fire and forget. */
    function initVideos(m) {
        m.videos.forEach((v) => {
            if (v.hasAttribute('muted')) v.muted = true;
            v.playsInline = true;
            if (!v.getAttribute('src') && v.dataset.src) v.preload = 'none';
            const frame = v.closest('.video-frame');
            if (frame) {
                v.addEventListener('playing', () => frame.classList.add('is-playing'));
                v.addEventListener('pause', () => frame.classList.remove('is-playing'));
                v.addEventListener('ended', () => frame.classList.remove('is-playing'));
            }
        });
    }
    function syncVideos() {
        if (STATIC) return;                                          // ?static shows the posters
        slides.forEach((s, i) => {
            const d = i - cur;
            const want = d === 0 || d === 1 ? 'auto' : d === 2 ? 'metadata' : d === -1 ? 'keep' : 'release';
            s.videos.forEach((v) => loadVideo(v, want));
        });
    }
    function loadVideo(v, want) {
        const src = v.dataset.src;
        if (!src || want === 'keep') return;
        const has = !!v.getAttribute('src');
        if (want === 'release') {
            if (!has) return;
            v.pause();
            v.removeAttribute('src');
            v.preload = 'none';
            v.load();                                                // drops the buffers, shows the poster
            return;
        }
        if (v.preload !== 'auto') v.preload = want;                  // metadata -> auto upgrades in place
        if (!has) v.src = src;
    }
    /* data-autoplay (or ="0") plays on enter; data-autoplay="k" plays from step k on. */
    function playVideos(m, k, dir) {
        if (STATIC) return;
        m.videos.forEach((v) => {
            if (!v.hasAttribute('data-autoplay')) return;
            const at = toNum(v.dataset.autoplay) || 0;
            if (at === k && (dir === undefined || dir > 0)) {
                if (v.currentTime) rewind(v);
                const p = v.play();
                if (p && p.catch) p.catch(() => {});
            } else if (dir < 0 && at > k) {
                v.pause();
                rewind(v);
            }
        });
    }
    function rewind(v) {
        try { if (v.currentTime) v.currentTime = 0; } catch (e) { /* not loaded yet */ }
    }
    function pauseVideos(m) { m.videos.forEach((v) => v.pause()); }
    function rewindVideos(m) { m.videos.forEach(rewind); }

    /* ---------- 5.5 Hover links: [data-link="key"] highlight together (.is-linked) ---------- */
    let linked = [];
    function linkOn(e) {
        const t = e.target.closest && e.target.closest('[data-link]');
        const m = slides[cur];
        if (!t || !m || !m.el.contains(t)) return;
        linkOff();
        linked = [...m.el.querySelectorAll(`[data-link="${CSS.escape(t.dataset.link)}"]`)];
        linked.forEach((x) => x.classList.add('is-linked'));
    }
    function linkOff() {
        linked.forEach((x) => x.classList.remove('is-linked'));
        linked = [];
    }

    /* ---------- 5.6 Confetti: Deck.confetti(originEl, opts) ----------
       One burst on a 2D canvas laid over the slide (pointer-events none), about 1.8 s, then the canvas is
       removed. It bursts from the centre of originEl (pass the slide itself for the middle, or x / y in stage
       px). Nothing in ?static, with reduced motion, while the engine restores a state or when the slide is
       not current; leaving the slide stops it. opts: n (<= 150, default 120), dur (ms), spread (degrees),
       power, delay (ms), colors. Returns { stop() } or null. */
    const CONFETTI = ['#D9FF5C', '#D9FF5C', '#D9FF5C', '#0C0C0D', '#0C0C0D', '#FAF9F5', '#1F9D57'];
    function confetti(origin, o = {}) {
        const host = origin && origin.closest ? origin.closest('.slide') : null;
        const m = host && slides.find((s) => s.el === host);
        if (!m || STATIC || REDUCED || Deck.instant || cur !== m.index) return null;
        if (origin !== host && o.x == null) {                               // burst from the element's centre
            const r = origin.getBoundingClientRect();
            const sr = host.getBoundingClientRect();
            o = Object.assign({}, o, {
                x: (r.left + r.width / 2 - sr.left) / scale,
                y: (r.top + r.height / 2 - sr.top) / scale,
            });
        }
        const cv = make('canvas', 'deck-confetti');
        cv.setAttribute('aria-hidden', 'true');
        const k = clamp(scale * (window.devicePixelRatio || 1), .5, 2);   // backing pixels per stage px
        cv.width = Math.round(W * k);
        cv.height = Math.round(H * k);
        const g = cv.getContext('2d');
        const n = clamp(o.n || o.count || 120, 1, 150);
        const x0 = o.x != null ? o.x : W / 2;
        const y0 = o.y != null ? o.y : H * .55;
        const spread = (o.spread != null ? o.spread : 80) * Math.PI / 180;
        const power = o.power || 1;
        /* as high as the room above the origin allows (an origin near the top still bursts on screen) */
        const vmax = Math.min(1700 * power, Math.sqrt(2 * 2200 * Math.max(140, y0 - 40)) * 1.25);
        const dur = o.dur || o.duration || 1800;
        const cols = o.colors || CONFETTI;
        const ps = [];
        for (let i = 0; i < n; i++) {
            const a = -Math.PI / 2 + (Math.random() - .5) * spread;
            const v = (.55 + Math.random() * .45) * vmax;                    // stage px per second
            ps.push({
                x: x0 + (Math.random() - .5) * 40, y: y0 + (Math.random() - .5) * 20,
                vx: Math.cos(a) * v, vy: Math.sin(a) * v,
                w: 10 + Math.random() * 10, h: 6 + Math.random() * 8, round: Math.random() < .22,
                r: Math.random() * Math.PI * 2, vr: (Math.random() - .5) * 14,
                f: Math.random() * Math.PI * 2, vf: 6 + Math.random() * 8,
                c: cols[i % cols.length],
            });
        }
        let raf = 0;
        let timer = 0;
        let t0 = 0;
        let last = 0;
        const ctl = {
            stop() {
                clearTimeout(timer);
                cancelAnimationFrame(raf);
                cv.remove();
                m.fx = (m.fx || []).filter((x) => x !== ctl);
            },
        };
        const tick = (now) => {
            if (!t0) { t0 = now; last = now; }
            const t = now - t0;
            const dt = Math.min(.05, (now - last) / 1000);
            last = now;
            g.setTransform(1, 0, 0, 1, 0, 0);
            g.clearRect(0, 0, cv.width, cv.height);
            g.globalAlpha = clamp((dur - t) / (dur * .35), 0, 1);           // fade over the last third
            for (const p of ps) {
                p.vy += 2200 * dt;                                           // gravity
                p.vx *= 1 - 2.2 * dt;                                        // air drag
                p.vy *= 1 - 1.6 * dt;
                p.x += p.vx * dt;
                p.y += p.vy * dt;
                p.r += p.vr * dt;
                p.f += p.vf * dt;
                if (p.y > H + 40) continue;
                g.fillStyle = p.c;
                g.setTransform(k, 0, 0, k, p.x * k, p.y * k);
                g.rotate(p.r);
                g.scale(1, Math.cos(p.f));                                   // the flutter
                if (p.round) { g.beginPath(); g.arc(0, 0, p.h * .6, 0, Math.PI * 2); g.fill(); }
                else g.fillRect(-p.w / 2, -p.h / 2, p.w, p.h);
            }
            if (t < dur) raf = requestAnimationFrame(tick); else ctl.stop();
        };
        const begin = () => { host.append(cv); raf = requestAnimationFrame(tick); };
        m.fx = (m.fx || []).concat(ctl);
        if (o.delay) timer = setTimeout(begin, o.delay); else begin();
        return ctl;
    }

    /* ---------- 5.7 Video clock: Deck.videoClock(video) ----------
       Reads the timing that build.py inlines from assets/video/<name>.timing.json (data-timing), and turns
       every timed entry (steps[].data_at, after_release[].at, events[].t, eState[[t, value, level]]) into
       one sorted list of cues { t, name, kind, value, level, raw }.
           const clock = Deck.videoClock(video);
           clock.onCue((cue) => Deck.chip(chip, cue.name, 'ok'));   // each time the current cue changes
           clock.onFrame((t) => ...);                                // every frame while it plays
           clock.time, clock.cue, clock.cues, clock.duration, clock.seek(4.6), clock.stop()
       Listeners stop when the slide is left. */
    function readTiming(v) {
        try { return v && v.dataset.timing ? JSON.parse(v.dataset.timing) : null; } catch (e) { return null; }
    }
    function cuesOf(tm) {
        const out = [];
        if (!tm) return out;
        (tm.steps || []).forEach((s) => out.push({ t: +s.data_at, name: s.enum || s.name || '', kind: 'step', raw: s }));
        (tm.after_release || []).forEach((s) => out.push({ t: +s.at, name: s.enum || s.name || '', kind: 'step', raw: s }));
        (tm.events || []).forEach((s) => out.push({ t: +s.t, name: s.event || s.name || '', kind: 'event', raw: s }));
        (tm.eState || []).forEach((s) => out.push({ t: +s[0], name: s[1], value: s[1], level: s[2], kind: 'state', raw: s }));
        (tm.cues || []).forEach((s) => out.push(Object.assign({ kind: 'cue' }, s, { t: +s.t, raw: s })));
        return out.filter((c) => Number.isFinite(c.t)).sort((a, b) => a.t - b.t);
    }
    function videoClock(v, o = {}) {
        const host = v && v.closest ? v.closest('.slide') : null;
        const m = host && slides.find((s) => s.el === host);
        const timing = readTiming(v) || o.timing || null;
        const cues = cuesOf(timing);
        const cueL = [];
        const frameL = [];
        let raf = 0;
        let idx = -2;
        const at = (t) => {
            let i = -1;
            while (i + 1 < cues.length && cues[i + 1].t <= t + 1e-3) i++;
            return i;
        };
        const clock = {
            video: v,
            timing,
            cues,
            get duration() { return (timing && (timing.duration_s || timing.data_cycle)) || (v && v.duration) || 0; },
            get time() { return v ? v.currentTime || 0 : 0; },
            get cue() { const i = at(clock.time); return i >= 0 ? cues[i] : null; },
            cueAt(t) { const i = at(t); return i >= 0 ? cues[i] : null; },
            seek(t) {
                if (!v) return clock;
                try { v.currentTime = Math.max(0, +t || 0); } catch (e) { /* not loaded yet */ }
                check(true);
                return clock;
            },
            onCue(fn) {
                cueL.push(fn);
                try { fn(clock.cue, clock); } catch (err) { console.error('[deck] videoClock onCue:', err); }
                return () => cueL.splice(cueL.indexOf(fn) >>> 0, 1);
            },
            onFrame(fn) { frameL.push(fn); return () => frameL.splice(frameL.indexOf(fn) >>> 0, 1); },
            stop() {
                cancelAnimationFrame(raf);
                raf = 0;
                cueL.length = 0;
                frameL.length = 0;
                if (m) m.fx = (m.fx || []).filter((x) => x !== clock);
            },
        };
        function check(force) {
            const t = clock.time;
            const i = at(t);
            if (i !== idx || force) {
                idx = i;
                cueL.forEach((fn) => {
                    try { fn(i >= 0 ? cues[i] : null, clock); } catch (err) { console.error('[deck] videoClock onCue:', err); }
                });
            }
            frameL.forEach((fn) => { try { fn(t, clock); } catch (err) { console.error('[deck] videoClock onFrame:', err); } });
        }
        idx = at(clock.time);                                               // listeners hear changes from now on
        const loop = () => { check(false); raf = requestAnimationFrame(loop); };
        if (v && !STATIC) raf = requestAnimationFrame(loop);
        if (m) m.fx = (m.fx || []).concat(clock);
        return clock;
    }

    /* ---------- 5.8 Travel: Deck.travel(node, path, { dur, ease, rotate, start, end }) ----------
       Moves node along an SVG path (element or selector; the node is aligned to it) or through points
       [{x, y}, ...] (px, relative to where the node is), with GSAP's MotionPathPlugin. dur in ms (default
       1200), ease a GSAP ease (default 'deck-out'). Under Deck.instant / ?static / reduced motion it jumps
       to the end. Runs in the slide's GSAP context, so leaving the slide reverts it. Returns a Promise. */
    function travel(node, path, o = {}) {
        const g = window.gsap;
        const host = node && node.closest ? node.closest('.slide') : null;
        const m = host && slides.find((s) => s.el === host);
        if (!g || !window.MotionPathPlugin || !node || !path) return Promise.resolve(node);
        const el = typeof path === 'string' ? (host || doc).querySelector(path) : path;
        const isPts = Array.isArray(path);
        const mp = isPts
            ? { path, curviness: o.curviness != null ? o.curviness : 1 }
            : { path: el, align: el, alignOrigin: o.origin || [0.5, 0.5] };
        if (o.rotate) mp.autoRotate = o.rotate === true ? true : o.rotate;
        if (o.start != null) mp.start = o.start;
        if (o.end != null) mp.end = o.end;
        const jump = STATIC || REDUCED || Deck.instant;
        return new Promise((resolve) => {
            const make1 = () => {
                const tw = g.to(node, {
                    motionPath: mp,
                    duration: (o.dur != null ? o.dur : 1200) / 1000,
                    ease: o.ease || 'deck-out',
                    delay: jump ? 0 : (o.delay || 0) / 1000,
                    onComplete: () => resolve(node),
                });
                if (jump) tw.progress(1);
                return tw;
            };
            if (m && m.ctx) m.ctx.gsap(make1); else make1();
        });
    }

    /* ===========================================
       6. LANE FLOW HELPER
       const f = Deck.flow(el.querySelector('.lanes'), { route: ['cv', 'pe', 'cam'] });
       f.place(i)          part at node i, no motion
       f.go(i, opts)       travel there along the wires (either direction) -> Promise
       f.layout()          re-measure (call after a layout change)
       =========================================== */
    function flow(lanes, opts = {}) {
        if (!lanes) return null;
        const routeIds = opts.route || (lanes.dataset.route ? lanes.dataset.route.split(/[\s,>]+/).filter(Boolean) : null);
        const nodes = routeIds
            ? routeIds.map((id) => lanes.querySelector(`[data-node="${CSS.escape(id)}"]`)).filter(Boolean)
            : [...lanes.querySelectorAll('.node')];
        const part = opts.part || lanes.querySelector('.part');
        const radius = opts.radius != null ? opts.radius : 18;
        let svg = lanes.querySelector(':scope > svg.wires');
        if (!svg) {
            svg = doc.createElementNS(SVGNS, 'svg');
            svg.setAttribute('class', 'wires');
            svg.setAttribute('aria-hidden', 'true');
            lanes.prepend(svg);
        }
        svg.innerHTML = '<path class="wire"/><path class="wire wire--trail"/><g class="wire-ports"></g>';
        const base = svg.children[0];
        const trail = svg.children[1];
        const portsG = svg.children[2];
        const f = { nodes, part, path: base, trail, at: [], ports: [], length: 0, pos: 0, index: -1, raf: 0, ready: false };

        function rel(el) {
            let x = 0, y = 0, e = el;
            while (e && e !== lanes) { x += e.offsetLeft; y += e.offsetTop; e = e.offsetParent; }
            return { x, y };
        }

        f.layout = function () {
            const gap = parseFloat(getComputedStyle(lanes).getPropertyValue('--port-gap')) || 30;
            const lw = lanes.offsetWidth;
            const lh = lanes.offsetHeight;
            svg.setAttribute('width', lw);
            svg.setAttribute('height', lh);
            svg.setAttribute('viewBox', `0 0 ${lw} ${lh}`);
            /* one wire line per lane: below the tallest node of that lane's track */
            const lineY = new Map();
            nodes.forEach((n) => {
                const y = rel(n).y + n.offsetHeight + gap;
                const key = n.parentElement;
                lineY.set(key, Math.max(lineY.get(key) || 0, y));
            });
            f.ports = nodes.map((n) => [rel(n).x + n.offsetWidth / 2, lineY.get(n.parentElement)]);
            /* orthogonal route: along the lane, down/up at the midpoint between two columns */
            const pts = [];
            const portIdx = [];
            f.ports.forEach((p, i) => {
                if (i > 0) {
                    const q = f.ports[i - 1];
                    if (Math.abs(q[1] - p[1]) > .5) {
                        const mx = (q[0] + p[0]) / 2;
                        pts.push([mx, q[1]], [mx, p[1]]);
                    }
                }
                portIdx.push(pts.length);
                pts.push(p);
            });
            /* path with rounded corners; lengths are summed analytically (lines + quarter arcs) */
            let d = `M${pts[0][0]} ${pts[0][1]}`;
            let len = 0;
            const lenAt = [0];
            let px = pts[0][0], py = pts[0][1];
            for (let i = 1; i < pts.length; i++) {
                const [x, y] = pts[i];
                const nx = pts[i + 1];
                const seg = Math.hypot(x - px, y - py);
                const turn = nx && Math.abs((x - px) * (nx[1] - y) - (y - py) * (nx[0] - x)) > 1e-6;
                if (turn) {
                    const segN = Math.hypot(nx[0] - x, nx[1] - y);
                    const r = Math.min(radius, seg / 2, segN / 2);
                    const ax = x - Math.sign(x - px) * r, ay = y - Math.sign(y - py) * r;
                    const bx = x + Math.sign(nx[0] - x) * r, by = y + Math.sign(nx[1] - y) * r;
                    const sweep = ((x - px) * (nx[1] - y) - (y - py) * (nx[0] - x)) > 0 ? 1 : 0;
                    d += ` L${ax} ${ay} A${r} ${r} 0 0 ${sweep} ${bx} ${by}`;
                    len += Math.hypot(ax - px, ay - py);
                    lenAt.push(len + r * Math.PI / 4);           // the corner point sits mid-arc
                    len += r * Math.PI / 2;
                    px = bx; py = by;
                } else {
                    d += ` L${x} ${y}`;
                    len += Math.hypot(x - px, y - py);
                    lenAt.push(len);
                    px = x; py = y;
                }
            }
            base.setAttribute('d', d);
            trail.setAttribute('d', d);
            f.length = base.getTotalLength();
            const k = len ? f.length / len : 1;                  // tiny correction to the browser's length
            f.at = portIdx.map((pi) => lenAt[pi] * k);
            trail.style.strokeDasharray = `${f.length} ${f.length}`;
            portsG.innerHTML = f.ports.map((p) => `<circle class="wire-port" r="7" cx="${p[0]}" cy="${p[1]}"/>`).join('');
            if (part) { f.pw = part.offsetWidth; f.ph = part.offsetHeight; }
            f.ready = true;
            f.set(f.pos);
            return f;
        };

        f.set = function (L) {
            f.pos = clamp(L, 0, f.length);
            const pt = f.length ? base.getPointAtLength(f.pos) : { x: 0, y: 0 };
            if (part) part.style.transform = `translate(${pt.x - f.pw / 2}px, ${pt.y - f.ph / 2}px)`;
            trail.style.strokeDashoffset = String(f.length - f.pos);
            const dots = portsG.children;
            nodes.forEach((n, i) => {
                const here = Math.abs(f.at[i] - f.pos) < 1.5;
                const done = f.at[i] < f.pos - 1.5;
                n.classList.toggle('is-here', here);
                n.classList.toggle('is-done', done);
                if (dots[i]) dots[i].classList.toggle('is-done', done || here);
            });
            return f;
        };

        f.place = function (i) {
            if (!f.ready) f.layout();
            cancelAnimationFrame(f.raf);
            f.index = clamp(i, 0, nodes.length - 1);
            return f.set(f.at[f.index]);
        };

        f.go = function (i, o = {}) {
            if (!f.ready) f.layout();
            cancelAnimationFrame(f.raf);
            i = clamp(i, 0, nodes.length - 1);
            const from = f.pos;
            const to = f.at[i];
            f.index = i;
            if (STATIC || Deck.instant || REDUCED || Math.abs(to - from) < .5) {
                f.set(to);
                return Promise.resolve(f);
            }
            const dist = Math.abs(to - from);
            const dur = o.duration || clamp(320 + dist * .9, 420, 1600);
            const ease = typeof o.ease === 'function' ? o.ease : (EASE[o.ease] || (dist > 600 ? EASE.io : EASE.snap));
            const t0 = performance.now();
            return new Promise((resolve) => {
                const tick = (now) => {
                    const p = clamp((now - t0) / dur, 0, 1);
                    f.set(from + (to - from) * ease(p));
                    if (p < 1) f.raf = requestAnimationFrame(tick);
                    else { f.set(to); resolve(f); }
                };
                f.raf = requestAnimationFrame(tick);
            });
        };
        f.stop = function () { cancelAnimationFrame(f.raf); return f; };

        f.layout();
        return f;
    }

    /* ===========================================
       7. CHROME
       =========================================== */
    const ui = {};
    const overview = { on: false, pick: 0, buttons: [] };
    let jumpBuf = '';
    let jumpTimer = 0;

    function buildChrome() {
        /* ---------- PackML rail ---------- */
        const rail = make('div', 'deck-rail deck-chrome');
        rail.setAttribute('aria-hidden', 'true');
        const chain = make('div', 'rail-chain');
        const pill = make('div', 'rail-pill', '<i class="cap-l"></i><i class="body"></i><i class="cap-r"></i>');
        chain.append(pill);
        ui.states = [];
        ui.links = [];
        PACKML.forEach((s, k) => {
            if (k) {
                const l = make('i', 'rail-link');
                chain.append(l);
                ui.links.push(l);
            }
            const e = make('span', 'rail-state');
            e.dataset.state = s;
            e.textContent = s;
            chain.append(e);
            ui.states.push(e);
        });
        const end = make('div', 'rail-end');
        ui.ticks = make('div', 'rail-steps');
        ui.count = make('div', 'rail-count', '<b>01</b><span>/ 01</span>');
        end.append(ui.ticks, ui.count);
        rail.append(chain, end);
        Object.assign(ui, { rail, chain, pill, end });

        /* ---------- jump buffer, help, overview hit areas (inside the stage) ---------- */
        ui.jump = make('div', 'deck-jump deck-chrome', 'Go to <b></b>');
        ui.help = make('div', 'deck-help deck-chrome', '<dl>'
            + '<dt>→ Space PgDn</dt><dd>next step / slide</dd>'
            + '<dt>← PgUp</dt><dd>back</dd>'
            + '<dt>Shift + ← →</dt><dd>skip the steps</dd>'
            + '<dt>12 Enter</dt><dd>go to slide 12 (12.3: step 3)</dd>'
            + '<dt>Home End</dt><dd>first / last slide</dd>'
            + '<dt>L</dt><dd>laser spotlight</dd>'
            + '<dt>F</dt><dd>fullscreen</dd>'
            + '<dt>B W</dt><dd>black / putty screen</dd>'
            + '<dt>O</dt><dd>overview</dd>'
            + '<dt>Shift + W</dt><dd>warm up every slide again</dd>'
            + '<dt>? H</dt><dd>this help</dd></dl>');
        ui.ov = make('div', 'deck-ov deck-chrome');
        ui.warm = make('div', 'deck-warm deck-chrome', 'Shift + W: warm up');
        stage.append(rail, ui.jump, ui.help, ui.ov, ui.warm);

        /* ---------- viewport overlays: blank, laser ---------- */
        ui.blank = make('div', 'deck-blank deck-chrome');
        ui.laser = make('div', 'deck-laser deck-chrome');
        ui.dot = make('div', 'deck-laser-dot deck-chrome');
        doc.body.append(ui.blank, ui.laser, ui.dot);
    }

    /* ---------- 7.1 Rail ---------- */
    let railPlaced = false;
    function updateRail(slideChanged) {
        const m = slides[cur];
        if (!m || !ui.rail) return;
        const si = PACKML.findIndex((s) => s.toLowerCase() === m.state.toLowerCase());
        const chrome = m.chrome.toLowerCase();
        ui.rail.classList.toggle('is-float', chrome === 'float');
        ui.rail.classList.toggle('is-hidden', chrome === 'none' || chrome === 'hide');

        if (slideChanged) {
            const chapter = railPlaced && (m.state !== ui.lastState || m.section !== ui.lastSection);
            ui.lastState = m.state;
            ui.lastSection = m.section;
            const items = [...ui.chain.children].filter((x) => x !== ui.pill);
            const before = ui.railPos || items.map((x) => x.offsetLeft);   // FLIP: first (from the last layout)
            ui.states.forEach((e, k) => {
                e.classList.toggle('is-past', si >= 0 && k < si);
                e.classList.toggle('is-now', k === si);
                const sec = k === si && m.section ? m.section : '';
                if ((e.dataset.sec || '') !== sec) {
                    e.dataset.sec = sec;
                    e.innerHTML = esc(PACKML[k]) + (sec ? `<span class="rail-sec">${esc(sec)}</span>` : '');
                }
            });
            ui.links.forEach((l, k) => l.classList.toggle('is-past', si >= 0 && k < si));
            const after = items.map((x) => x.offsetLeft);                  // last
            ui.railPos = after;
            const animate = railPlaced && !STATIC && !REDUCED;
            if (animate) {
                items.forEach((x, i) => {                                  // invert + play
                    const dx = before[i] - after[i];
                    if (Math.abs(dx) > .5) x.animate([{ transform: `translateX(${dx}px)` }, { transform: 'none' }],
                        { duration: 650, easing: 'cubic-bezier(.16,1,.3,1)' });
                });
            }
            if (si >= 0) {
                const s = ui.states[si];
                const x = s.offsetLeft;
                const w = s.offsetWidth;
                if (!animate) ui.pill.classList.add('no-anim');
                ui.pill.style.setProperty('--x', x + 'px');
                ui.pill.style.setProperty('--w', w + 'px');
                ui.pill.style.setProperty('--sx', String(Math.max(0, (w - 32) / 100)));
                ui.pill.classList.add('is-on');
                if (!animate) {
                    void ui.pill.offsetWidth;
                    ui.pill.classList.remove('no-anim');
                }
            } else {
                ui.pill.classList.remove('is-on');
            }
            if (chapter && animate && si >= 0) chapterMoment(ui.states[si]);
            railPlaced = true;
        }

        /* step ticks + counter */
        if (ui.ticks.children.length !== m.steps) {
            ui.ticks.innerHTML = m.steps > 0 ? '<i></i>'.repeat(m.steps) : '';
        }
        [...ui.ticks.children].forEach((t, i) => t.classList.toggle('is-on', i < step));
        ui.count.innerHTML = `<b>${pad(cur + 1)}</b><span>/ ${pad(slides.length)}</span>`;
    }
    /* E5 chapter moment (the state or the section changed): the section label rolls up into place and the
       pill, once it has glided over (with its small overshoot), gives one short squash-and-settle. */
    function chapterMoment(stateEl) {
        const sec = stateEl.querySelector('.rail-sec');
        if (sec) {
            sec.animate([{ transform: 'translateY(.95em)', opacity: 0 }, { transform: 'none', opacity: 1 }],
                { duration: 520, delay: 160, easing: 'cubic-bezier(.16,1,.3,1)', fill: 'backwards' });
        }
        stateEl.animate([{ opacity: .35 }, { opacity: 1 }], { duration: 420, delay: 90, easing: 'ease-out', fill: 'backwards' });
        ui.pill.querySelectorAll('i').forEach((i) => i.animate(
            [{ scale: '1 1' }, { scale: '1 1.2', offset: .35 }, { scale: '1 1' }],
            { duration: 520, delay: 520, easing: 'cubic-bezier(.34,1.56,.64,1)' }));
    }
    /* fonts can change label widths after the first layout */
    if (doc.fonts && doc.fonts.ready) {
        doc.fonts.ready.then(() => { if (booted && cur >= 0) { railPlaced = false; ui.railPos = null; updateRail(true); } });
    }

    /* ---------- 7.2 Jump buffer ---------- */
    function jumpType(ch) {
        if (ch === '.' && (!jumpBuf || jumpBuf.includes('.'))) return false;
        jumpBuf += ch;
        ui.jump.querySelector('b').textContent = jumpBuf;
        ui.jump.classList.add('is-on');
        clearTimeout(jumpTimer);
        jumpTimer = setTimeout(jumpClear, 2600);
        return true;
    }
    function jumpClear() {
        jumpBuf = '';
        clearTimeout(jumpTimer);
        ui.jump.classList.remove('is-on');
    }
    function jumpGo() {
        const [a, b] = jumpBuf.split('.');
        jumpClear();
        const v = toNum(a);                                 // the number on the counter = the position
        const i = v >= 1 && v <= slides.length ? v - 1 : indexOf(a);
        if (i >= 0) show(i, b ? toNum(b) : 0, i >= cur ? 1 : -1, 'enter');
    }

    /* ---------- 7.3 Blank, help, fullscreen ---------- */
    function blank(white) {
        const on = ui.blank.classList.contains('is-on');
        const same = ui.blank.classList.contains('is-white') === !!white;
        if (on && same) ui.blank.classList.remove('is-on');
        else {
            ui.blank.classList.toggle('is-white', !!white);
            ui.blank.classList.add('is-on');
        }
    }
    function fullscreen() {
        if (doc.fullscreenElement) doc.exitFullscreen().catch(() => {});
        else root.requestFullscreen().catch(() => {});
    }

    /* ---------- 7.4 Laser spotlight (transform-only, eased toward the mouse) ---------- */
    const laser = { on: false, x: innerWidth / 2, y: innerHeight / 2, tx: innerWidth / 2, ty: innerHeight / 2, raf: 0 };
    function toggleLaser() {
        laser.on = !laser.on;
        root.classList.toggle('is-laser', laser.on);
        laser.x = laser.tx;
        laser.y = laser.ty;
        placeLaser();
    }
    function placeLaser() {
        const t = `translate3d(${laser.x}px, ${laser.y}px, 0)`;
        ui.laser.style.transform = t;
        ui.dot.style.transform = t;
    }
    function laserTick() {
        laser.raf = 0;
        laser.x += (laser.tx - laser.x) * .32;
        laser.y += (laser.ty - laser.y) * .32;
        placeLaser();
        if (Math.abs(laser.tx - laser.x) + Math.abs(laser.ty - laser.y) > .4) laser.raf = requestAnimationFrame(laserTick);
    }

    /* ---------- 7.5 Overview grid ---------- */
    function openOverview() {
        if (overview.on || !slides.length) return;
        overview.on = true;
        overview.armed = false;
        overview.pick = cur;
        unprimeAll();
        warmPause();
        if (slides[cur].anim) { slides[cur].anim.cancel(); slides[cur].anim = null; }
        root.classList.add('is-overview');
        slides.forEach((m) => {
            if (m.index === cur) return;
            m.el.classList.add('is-active');
            applySteps(m, m.steps, true);
        });
        layoutOverview(true);
        stage.classList.add('is-overview');
        slides.forEach((m) => { if (m.index !== cur) settle(m); });
        const c = slides[cur];
        void c.el.offsetWidth;
        c.el.style.transform = c.el.dataset.ovT;
        markPick();
    }
    function layoutOverview(skipCurrent) {
        const n = slides.length;
        const areaW = W - 2 * 96;
        const areaH = H - 96 - 110;
        const gx = 36;
        const gy = 64;
        let best = null;
        for (let cols = 2; cols <= 9; cols++) {
            const rows = Math.ceil(n / cols);
            const tw = Math.min((areaW - (cols - 1) * gx) / cols, ((areaH - (rows - 1) * gy) / rows) * 16 / 9);
            if (!best || tw > best.tw) best = { cols, rows, tw };
        }
        const { cols, rows, tw } = best;
        const th = tw * 9 / 16;
        const s = tw / W;
        const totalW = cols * tw + (cols - 1) * gx;
        const totalH = rows * th + (rows - 1) * gy;
        const x0 = (W - totalW) / 2;
        const y0 = 96 + (areaH - totalH) / 2;
        ui.ov.innerHTML = '';
        overview.buttons = slides.map((m, i) => {
            const x = x0 + (i % cols) * (tw + gx);
            const y = y0 + Math.floor(i / cols) * (th + gy);
            const t = `translate(${x}px, ${y}px) scale(${s})`;
            m.el.dataset.ovT = t;
            if (!(skipCurrent && i === cur)) m.el.style.transform = t;
            const b = make('button', '');
            b.type = 'button';
            Object.assign(b.style, { left: x + 'px', top: y + 'px', width: tw + 'px', height: th + 'px' });
            b.innerHTML = `<span><b>${pad(m.index + 1)}</b>${esc(m.title || (m.el.dataset.file || '').replace(/^\d+-/, '').replace(/-/g, ' '))}</span>`;
            b.addEventListener('click', (e) => { e.stopPropagation(); overview.pick = i; closeOverview(true); });
            b.addEventListener('mouseenter', () => {
                if (!overview.armed) return;                 // only after the mouse really moved
                overview.pick = i;
                markPick();
            });
            ui.ov.append(b);
            return b;
        });
    }
    function markPick() {
        slides.forEach((m) => m.el.classList.toggle('is-picked', m.index === overview.pick));
    }
    function closeOverview(goPick) {
        if (!overview.on) return;
        overview.on = false;
        stage.classList.remove('is-overview');
        root.classList.remove('is-overview');
        slides.forEach((m) => {
            m.el.style.transform = '';
            m.el.classList.remove('is-picked');
            delete m.el.dataset.ovT;
            if (m.index !== cur) {
                m.el.classList.remove('is-active');
                resetSlide(m);
            }
        });
        ui.ov.innerHTML = '';
        if (goPick && overview.pick !== cur) show(overview.pick, 0, overview.pick > cur ? 1 : -1, 'enter');
        else schedulePrime();
    }
    function moveOverviewPick(d) {
        const cols = countCols();
        const delta = { left: -1, right: 1, up: -cols, down: cols }[d];
        overview.pick = clamp(overview.pick + delta, 0, slides.length - 1);
        markPick();
    }
    function countCols() {
        const top = overview.buttons[0].offsetTop;
        return overview.buttons.filter((b) => b.offsetTop === top).length;
    }

    /* ===========================================
       8. INPUT
       =========================================== */
    function bindInput() {
        addEventListener('keydown', onKey);
        addEventListener('click', onClick);
        addEventListener('wheel', onWheel, { passive: true });
        addEventListener('touchstart', onTouchStart, { passive: true });
        addEventListener('touchend', onTouchEnd, { passive: true });
        addEventListener('hashchange', () => {
            const t = parseHash(location.hash);
            if (t && (t.i !== cur || t.k !== step)) show(t.i, t.k, t.i >= cur ? 1 : -1, 'enter');
        });
        addEventListener('mousemove', (e) => {
            if (overview.on) overview.armed = true;
            laser.tx = e.clientX;
            laser.ty = e.clientY;
            if (laser.on && !laser.raf) laser.raf = requestAnimationFrame(laserTick);
        }, { passive: true });
        stage.addEventListener('mouseover', linkOn);
        if (!STATIC && !REDUCED) {
            stage.addEventListener('pointermove', onTilt, { passive: true });
            stage.addEventListener('pointerleave', () => tiltTo(null), { passive: true });
        }
        stage.addEventListener('mouseout', (e) => {
            const t = e.target.closest && e.target.closest('[data-link]');
            if (t && !(e.relatedTarget && t.contains(e.relatedTarget))) linkOff();
        });
    }

    const NAV_KEYS = new Set(['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter', 'ArrowLeft', 'ArrowUp',
        'PageUp', 'Backspace', 'Home', 'End']);
    function onKey(e) {
        const t = e.target;
        if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
        if (e.ctrlKey || e.metaKey || e.altKey) return;
        const k = e.key;

        if (overview.on) {
            const dirs = { ArrowLeft: 'left', ArrowRight: 'right', ArrowUp: 'up', ArrowDown: 'down' };
            if (dirs[k]) { e.preventDefault(); moveOverviewPick(dirs[k]); }
            else if (k === 'Enter' || k === ' ') { e.preventDefault(); closeOverview(true); }
            else if (k === 'Escape' || k === 'o' || k === 'O') closeOverview(false);
            return;
        }
        if (/^[0-9]$/.test(k) || (k === '.' && jumpBuf)) {
            if (jumpType(k)) { e.preventDefault(); return; }
        }
        if (jumpBuf) {
            if (k === 'Enter') { e.preventDefault(); jumpGo(); return; }
            if (k === 'Escape') { jumpClear(); return; }
            if (k === 'Backspace') {
                e.preventDefault();
                jumpBuf = jumpBuf.slice(0, -1);
                if (!jumpBuf) jumpClear(); else ui.jump.querySelector('b').textContent = jumpBuf;
                return;
            }
        }
        const blanked = ui.blank.classList.contains('is-on');
        /* a held key (or a clicker that auto-repeats) moves once, never twice */
        if (e.repeat && NAV_KEYS.has(k)) { e.preventDefault(); return; }
        switch (k) {
            case 'ArrowRight': case 'ArrowDown': case 'PageDown': case ' ': case 'Enter':
                e.preventDefault();
                if (blanked) { ui.blank.classList.remove('is-on'); return; }
                if (e.shiftKey && (k === 'ArrowRight' || k === 'ArrowDown')) nextSlide(); else next();
                break;
            case 'ArrowLeft': case 'ArrowUp': case 'PageUp': case 'Backspace':
                e.preventDefault();
                if (blanked) { ui.blank.classList.remove('is-on'); return; }
                if (e.shiftKey && (k === 'ArrowLeft' || k === 'ArrowUp')) prevSlide(); else prev();
                break;
            case 'Home': e.preventDefault(); show(0, 0, -1, 'enter'); break;
            case 'End': e.preventDefault(); show(slides.length - 1, 0, 1, 'enter'); break;
            case 'f': case 'F': fullscreen(); break;
            case 'b': case 'B': case '.': blank(false); break;
            case 'w': case 'W':
                if (e.shiftKey) warmStart(true); else blank(true);
                break;
            case 'l': case 'L': toggleLaser(); break;
            case 'o': case 'O': openOverview(); break;
            case '?': case 'h': case 'H': ui.help.classList.toggle('is-on'); break;
            case 'Escape':
                if (ui.help.classList.contains('is-on')) ui.help.classList.remove('is-on');
                else if (blanked) ui.blank.classList.remove('is-on');
                else if (laser.on) toggleLaser();
                break;
            default:
        }
    }

    function onClick(e) {
        if (overview.on) return;
        if (e.button !== 0) return;
        if (ui.blank.classList.contains('is-on')) { ui.blank.classList.remove('is-on'); return; }
        const t = e.target;
        if (!t.closest) return;
        if (t.closest('a, input, textarea, select, label, video[controls], [data-no-advance], .deck-help')) return;
        const sel = getSelection && getSelection();
        if (sel && String(sel).length) return;
        const m = slides[cur];
        const jumpTo = t.closest('[data-goto-step], .hs, .hs-list > [data-step]');
        if (m && jumpTo && m.el.contains(jumpTo)) {
            const k = toNum(jumpTo.dataset.gotoStep != null ? jumpTo.dataset.gotoStep : jumpTo.dataset.step);
            if (Number.isFinite(k)) { toStep(k); return; }
        }
        if (t.closest('button')) return;
        next();
    }

    /* E6 .tilt: the element leans toward the pointer, at most 4 degrees (data-tilt="3" for less); the CSS
       transition on transform smooths it on the compositor. */
    const tilt = { el: null, x: 0, y: 0, raf: 0 };
    function onTilt(e) {
        const m = slides[cur];
        const t = e.target.closest && e.target.closest('.tilt');
        if (overview.on || !m || !t || !m.el.contains(t)) { tiltTo(null); return; }
        const r = t.getBoundingClientRect();
        tilt.x = clamp((e.clientX - r.left) / r.width * 2 - 1, -1, 1);
        tilt.y = clamp((e.clientY - r.top) / r.height * 2 - 1, -1, 1);
        tiltTo(t);
    }
    function tiltTo(t) {
        if (tilt.el && tilt.el !== t) {
            tilt.el.style.removeProperty('--tilt-x');
            tilt.el.style.removeProperty('--tilt-y');
        }
        tilt.el = t;
        if (!t || tilt.raf) return;
        tilt.raf = requestAnimationFrame(() => {
            tilt.raf = 0;
            if (!tilt.el) return;
            const max = Math.min(4, parseFloat(tilt.el.dataset.tilt) || 4);
            tilt.el.style.setProperty('--tilt-x', `${(-tilt.y * max).toFixed(2)}deg`);
            tilt.el.style.setProperty('--tilt-y', `${(tilt.x * max).toFixed(2)}deg`);
        });
    }

    let wheelLock = 0;
    function onWheel(e) {
        if (overview.on) return;
        const now = Date.now();
        if (now < wheelLock || Math.abs(e.deltaY) < 24) return;
        wheelLock = now + 650;
        if (e.deltaY > 0) next(); else prev();
    }
    let touch = null;
    function onTouchStart(e) {
        touch = e.touches.length === 1 ? { x: e.touches[0].clientX, y: e.touches[0].clientY } : null;
    }
    function onTouchEnd(e) {
        if (!touch || overview.on) return;
        const dx = e.changedTouches[0].clientX - touch.x;
        const dy = e.changedTouches[0].clientY - touch.y;
        touch = null;
        if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy)) { if (dx < 0) next(); else prev(); }
    }

    /* Boot after every slide script has registered its hooks. */
    if (doc.readyState === 'loading') doc.addEventListener('DOMContentLoaded', boot);
    else setTimeout(boot, 0);
})();
