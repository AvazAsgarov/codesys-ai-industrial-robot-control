/* 10 HMI: Overview. A camera over the Overview page: step 1 zooms into the line, step 2 frames the bin
   counters and the OEE, step 3 the mode and the commands. The veil (dim, holes, lime rings) is drawn in the
   zoomed layer; the callouts are placed for their own step's view. Step 2 counts its values up; step 3
   replays Reset then Start on the command bar while GVL_HmiView.sState walks Stopped -> Execute.
   Live at step 3: Reset, Start, Stop and the Pause card's Suspend / Unsuspend can be clicked; the state
   follows the PLC's PackML rules (FB_PackMLStateMachine). */
Deck.register(10, (() => {
    /* ======== Everything that depends on the screenshot (assets/hmi/overview.png) ========
       Rectangles [left, top, width, height] and points [left, top], in percent of the image, measured on the
       1920x1080 capture (card and button borders included; null = not on the page). */
    const MAP = {
        stations: [18.96, 16.11, 68.07, 20.56],   // the five station tiles of the Line card
        bins: [7.81, 40.19, 90.42, 18.61],        // the six bin counters
        oee: [7.81, 60.37, 14.27, 28.61],         // Efficiency (OEE)
        mode: [7.76, 92.41, 20.26, 6.48],         // mode selector Production / Maintenance / Manual
        cmds: [65.89, 92.5, 32.34, 6.2],          // Reset, Start, Stop
        reset: [65.89, 92.5, 10.31, 6.2],
        start: [76.93, 92.5, 10.31, 6.2],
        stop: [87.92, 92.5, 10.31, 6.2],
        pause: [83.96, 60.37, 14.27, 28.61],      // Pause card
        suspend: [85.16, 69.91, 11.88, 6.2],      // its Suspend button
        unsuspend: [85.16, 77.41, 11.88, 6.2],    // its Unsuspend button
        // callout dots
        belt: [23.8, 31.94],     // Conveyor tile, under its symbol
        robot: [53.02, 31.94],   // Robot tile, under its symbol
        binA: [20.42, 51.11],    // right of Type A's count
        oeeV: [16.41, 74.07],    // right of the OEE value
        cmdsL: [65.6, 95.6],     // left end of the command buttons
    };
    // the values the screenshot shows, as the callouts print them (assets/hmi/values.json, overview.png)
    const VALUES = { belt: 'TRUE', robot: 'TRUE', bin: '8', oee: '82', state: 'Execute' };
    // the camera per step: v = [left, top, width] of the image in view (zoom = 100 / width); holes = MAP keys.
    // The screen is 1360 px wide and the capture 1920, so a width of 70.8 or more never upscales; each edge
    // falls between two glyphs of the dimmed page.
    const VIEWS = [
        { v: [0, 0, 100], holes: [] },
        { v: [14.85, 7.78, 76.2], holes: ['stations'] },
        { v: [6.65, 7.4, 92.6], holes: ['bins', 'oee'] },
        { v: [6.65, 7.4, 92.6], holes: ['mode', 'cmds', 'pause'] },
    ];
    const PAD = [0.45, 0.8];   // room around each hole, % of the image

    /* PackML as the PLC runs it, for the live buttons: command -> { from: [acting, settled] } */
    const RUNNING = ['Idle', 'Resetting', 'Starting', 'Execute', 'Suspending', 'Suspended', 'Unsuspending'];
    const PACKML = {
        Reset: { Stopped: ['Resetting', 'Idle'] },
        Start: { Idle: ['Starting', 'Execute'] },
        Stop: Object.fromEntries(RUNNING.map((s) => [s, ['Stopping', 'Stopped']])),
        Suspend: { Execute: ['Suspending', 'Suspended'] },
        Unsuspend: { Suspended: ['Unsuspending', 'Execute'] },
    };
    const ACT_MS = 520;        // an acting state, then the settled one

    let ui = null;
    let ctx = null;
    let at = 0;
    let state = VALUES.state;
    let ids = [];              // timers of the replay or of a live command

    /* ---------- build once, from the tables ---------- */
    const pct = (n) => `${+n.toFixed(3)}%`;
    function place(node, r) {
        node.style.left = pct(r[0]);
        node.style.top = pct(r[1]);
        node.style.width = pct(r[2]);
        node.style.height = pct(r[3]);
    }
    function build(root) {
        if (ui) return;
        ui = {
            root,
            zoom: root.querySelector('.s10-zoom'),
            holes: [...root.querySelectorAll('.s10-hole')],
            rings: [...root.querySelectorAll('.s10-ring')],
            state: root.querySelector('.s10-state'),
            hit: {},
        };
        root.querySelectorAll('[data-v]').forEach((em) => { em.textContent = VALUES[em.dataset.v]; });
        root.querySelectorAll('.s10-pin').forEach((pin) => {
            const p = MAP[pin.dataset.at];
            if (!p) { pin.remove(); return; }                 // not on this capture
            const [vx, vy, vw] = VIEWS[Number(pin.dataset.step)].v;
            pin.style.setProperty('--x', pct(((p[0] - vx) / vw) * 100));
            pin.style.setProperty('--y', pct(((p[1] - vy) / vw) * 100));
            pin.style.setProperty('--len', `${pin.dataset.len}px`);
        });
        root.querySelectorAll('.s10-hit').forEach((b) => {
            const r = MAP[b.dataset.at];
            if (!r) { b.remove(); return; }
            place(b, r);
            ui.hit[b.dataset.cmd] = b;
        });
    }

    /* ---------- the camera and the veil for step k ---------- */
    function frame(k, instant) {
        const { v, holes } = VIEWS[k];
        const z = 100 / v[2];
        const rects = holes.map((key) => MAP[key]).filter(Boolean)
            .map(([x, y, w, h]) => [x - PAD[0], y - PAD[1], w + 2 * PAD[0], h + 2 * PAD[1]]);
        const focus = rects.length > 0;
        const snap = instant || !ui.zoom.classList.contains('has-focus');   // holes jump when the veil appears
        if (instant) ui.zoom.classList.add('no-anim');
        else if (snap) ui.holes.concat(ui.rings).forEach((r) => r.classList.add('no-anim'));
        ui.zoom.style.setProperty('--z', z.toFixed(4));
        ui.zoom.style.transform = `scale(${z.toFixed(4)}) translate(${-v[0]}%, ${-v[1]}%)`;
        if (focus) {
            ui.holes.forEach((hole, i) => {
                const [x, y, w, h] = rects[i] || rects[0];
                const css = `x:${pct(x)};y:${pct(y)};width:${pct(w)};height:${pct(h)}`;
                hole.setAttribute('style', css);
                ui.rings[i].setAttribute('style', css);
            });
        }
        ui.zoom.classList.toggle('has-focus', focus);
        void ui.zoom.offsetWidth;                                // commit, then let transitions run again
        ui.zoom.classList.remove('no-anim');
        ui.holes.concat(ui.rings).forEach((r) => r.classList.remove('no-anim'));
    }

    /* ---------- the state value on the Commands callout ---------- */
    const quiet = () => Deck.static || Deck.instant || Deck.reduced;
    function setState(s) {
        state = s;
        if (!ui.state || ui.state.textContent === s) return;
        ui.state.textContent = s;
        if (quiet()) return;
        ui.state.animate([{ transform: 'translateY(45%)', opacity: 0 }, { transform: 'none', opacity: 1 }],
            { duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)' });
    }
    function press(cmd) {
        const b = ui.hit[cmd];
        if (!b || quiet()) return;
        b.querySelector('.s10-fx').animate(
            [{ opacity: 0.95, transform: 'scale(.9)' }, { opacity: 0.8, transform: 'scale(.97)', offset: 0.35 },
                { opacity: 0, transform: 'scale(1)' }],
            { duration: 340, easing: 'cubic-bezier(.2,.8,.2,1)' });
    }
    function refuse() {
        if (!ui.state || Deck.reduced) return;
        ui.state.animate(
            [{ transform: 'none' }, { transform: 'translateX(-6px)' }, { transform: 'translateX(5px)' },
                { transform: 'translateX(-3px)' }, { transform: 'none' }],
            { duration: 340, easing: 'ease-out' });
    }
    function cancel() {
        ids.forEach(clearTimeout);
        ids = [];
    }
    const later = (ms, fn) => ids.push(ctx.later(fn, ms));

    /* one command, as the PLC takes it: press, the acting state, then the settled one */
    function command(cmd, t0 = 0) {
        const to = (PACKML[cmd] || {})[state];
        if (!to) { later(t0, refuse); return false; }
        later(t0, () => { press(cmd); setState(to[0]); });
        later(t0 + ACT_MS, () => setState(to[1]));
        return true;
    }
    /* step 3, forward: from Stopped, Reset then Start (the screenshot shows the result: Execute). It starts
       once the callout is in (CSS: .35 s + .64 s) */
    function replay() {
        cancel();
        setState('Stopped');
        later(1000, () => command('Reset'));
        later(1000 + ACT_MS + 480, () => command('Start'));
    }

    function onHit(e) {
        const b = e.target.closest && e.target.closest('.s10-hit');
        if (!b || at !== 3) return;
        cancel();
        command(b.dataset.cmd);
    }

    if (document.querySelector('[data-slide="10"]')) build(document.querySelector('[data-slide="10"]'));

    return {
        enter(root, c) {
            ctx = c;
            build(root);
            at = 0;
            frame(0, true);         // the camera of the last visit snaps back before the entrance
            const hits = root.querySelector('.s10-hits');
            hits.addEventListener('click', onHit);
            c.onLeave(() => hits.removeEventListener('click', onHit));
        },
        step(k, dir, root, c) {
            ctx = c || ctx;
            at = k;
            cancel();
            frame(k, Deck.instant || Deck.static);
            if (k !== 3) setState(VALUES.state);
            if (dir < 0 || quiet()) {
                setState(VALUES.state);
                return;
            }
            if (k === 2) {
                ui.root.querySelectorAll('.s10-pin[data-step="2"] [data-s10-count]').forEach((em, i) => {
                    Deck.count(em, Number(VALUES[em.dataset.v]), { from: 0, delay: 650 + i * 160, dur: 1100 });
                });
            }
            if (k === 3) replay();
        },
        leave() {
            cancel();
        },
    };
})());
