/* 03 The system at a glance: pulses on the live links.
   Each lane (.s03-lane) owns a small pool of lime pulses inside its run (.s03-lane__run: from the source
   box's edge to the arrow head's base; it clips them and fades them out at the head). Deck.travel moves a
   pulse across the whole run, so it seems to leave one box and be taken in by the arrow. A link that goes live gets a quick burst, then one slow pulse keeps looping
   on each of its lanes. Hovering a live card bursts its link; hovering the PLC bursts every live link.
   The look of each step is pure CSS (the .s03-step markers), so back = forward; the JS only adds motion.
   ?static and reduced motion: no JS motion, the CSS holds one pulse on each live lane. */
Deck.register(3, (() => {
    const W = 203;            // run width: the 220 px lane minus the 17 px arrow head
    const PW = 34;            // pulse width
    const SLOW = 2300;        // a looping pulse crosses in 2.3 s ...
    const GAP = 1500;         // ... then rests 1.5 s
    let ctx = null;
    let at = 0;
    let lanes = [];
    let wired = false;

    const moving = () => !!ctx && !Deck.static && !Deck.reduced && !!window.gsap;

    function setup(root) {
        lanes = [...root.querySelectorAll('.s03-link')].flatMap((link) => {
            const k = Number(link.dataset.s03);
            return [...link.querySelectorAll('.s03-lane')].map((lane, i) => ({
                k,
                i,
                ltr: lane.classList.contains('s03-lane--ltr'),
                pulses: [...lane.querySelectorAll('.s03-pulse')].map((p) => ({ el: p, busy: false })),
                looping: false,
            }));
        });
    }

    /* one pulse across the lane; resolves when it has arrived (never, if the slide is left meanwhile) */
    function shoot(lane, dur, ease, delay) {
        const p = lane.pulses.find((q) => !q.busy);
        if (!p || !moving()) return Promise.resolve();
        const x0 = lane.ltr ? -PW - 2 : W + 2;
        const x1 = lane.ltr ? W + 2 : -PW - 2;
        p.busy = true;
        ctx.gsap(() => window.gsap.set(p.el, { x: x0, y: 0 }));
        return Deck.travel(p.el, [{ x: x0, y: 0 }, { x: x1, y: 0 }], { dur, ease, delay: delay || 0, curviness: 0 })
            .then(() => { p.busy = false; });
    }

    function burst(k, n, dur, gap, wait) {
        lanes.filter((l) => l.k === k).forEach((lane) => {
            for (let j = 0; j < n; j++) shoot(lane, dur, 'power2.inOut', wait + lane.i * 140 + j * gap);
        });
    }

    /* the slow pulse that stays on a live lane; it stops by itself once the lane goes dark */
    function loop(lane) {
        if (lane.looping || !moving()) return;
        lane.looping = true;
        const c = ctx;
        const run = () => {
            if (ctx !== c || lane.k > at) { lane.looping = false; return; }
            shoot(lane, SLOW, 'sine.inOut', 0).then(() => { if (ctx === c) c.later(run, GAP); });
        };
        run();
    }
    function loopLater(lane, ms) {
        const c = ctx;
        c.later(() => { if (ctx === c && lane.k <= at) loop(lane); }, ms);
    }

    function wire(root) {
        if (wired) return;
        wired = true;
        root.querySelectorAll('.s03-sat').forEach((card) => {
            const k = Number(card.dataset.s03);
            card.addEventListener('mouseenter', () => { if (moving() && k <= at) burst(k, 3, 760, 170, 0); });
        });
        root.querySelector('.s03-plc').addEventListener('mouseenter', () => {
            if (!moving()) return;
            for (let k = 1; k <= at; k++) burst(k, 2, 820, 200, 0);
        });
    }

    return {
        enter(el, c) {
            ctx = c;
            at = 0;
            if (!lanes.length) setup(el);
            lanes.forEach((l) => { l.looping = false; l.pulses.forEach((p) => { p.busy = false; }); });
            wire(el);
        },
        step(k, dir, el, c) {
            ctx = c;
            at = k;
            if (!moving() || dir < 0 || k < 1) return;
            const fresh = lanes.filter((l) => l.k === k);
            if (Deck.instant) {
                // restoring a state: no burst; the loops start one after another
                fresh.forEach((lane) => loopLater(lane, 250 + (k - 1) * 520 + lane.i * 1800));
                return;
            }
            burst(k, 2, 950, 260, 420);               // after the line has drawn
            fresh.forEach((lane) => loopLater(lane, 2300 + lane.i * 1800));
        },
        leave() {
            ctx = null;
            lanes.forEach((l) => { l.looping = false; });
        },
    };
})());
