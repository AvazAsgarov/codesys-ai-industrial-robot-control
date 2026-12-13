/* 05 The PLC. Builds the task ticks and the test dots, and runs the heartbeat at step 2.
   The test count lives in ONE attribute: data-count on .s05-tests__num. The engine rolls the number from it;
   this file builds one dot per test from the same value and times each dot to light when the rolled number
   passes it (same delay, duration and expo-out ease as the engine's counter). */
(() => {
    const root = document.querySelector('.slide[data-slide="05"]');
    if (!root) return;

    /* ---------- ticks: one per task release inside the 0..100 ms window ---------- */
    root.querySelectorAll('.s05-lane').forEach((lane) => {
        const period = +lane.dataset.task;
        const trace = lane.querySelector('.s05-lane__trace');
        if (!period || !trace || trace.children.length) return;
        for (let t = 0; t <= 100; t += period) {
            const i = document.createElement('i');
            i.className = 's05-tick';
            i.style.setProperty('--t', t);
            i.dataset.t = t;
            trace.append(i);
        }
    });

    /* ---------- test dots: N from data-count, 4 rows, dot k lights when the count reaches k ---------- */
    const num = root.querySelector('.s05-tests__num');
    const dots = root.querySelector('.s05-dots');
    if (num && dots && !dots.children.length) {
        const n = Math.max(0, Math.round(parseFloat(num.dataset.count) || 0));
        const delay = parseFloat(num.dataset.countDelay) || 350;
        const dur = parseFloat(num.dataset.countDur) || 1200;
        const rows = 4;
        dots.style.setProperty('--cols', Math.max(1, Math.ceil(n / rows)));
        const frag = document.createDocumentFragment();
        for (let k = 1; k <= n; k++) {
            // the engine shows n * (1 - 2^(-10 p)); it reaches k at p = -log2(1 - k/n) / 10 (the last at p = 1)
            const p = k >= n ? 1 : Math.min(1, -Math.log2(1 - k / n) / 10);
            const i = document.createElement('i');
            i.style.setProperty('--at', Math.round(delay + p * dur) + 'ms');
            frag.append(i);
        }
        dots.append(frag);
    }

    /* ---------- the heartbeat: 0..100 ms in 2 s (20x slowed) ---------- */
    const WINDOW = 100;       // ms of PLC time across the track
    const SWEEP = 2000;       // ms of wall time per sweep
    const PARK = 48;          // ?static: the playhead waits on a MainTask release

    const head = root.querySelector('.s05-playhead i');
    const chip = root.querySelector('.s05-seq');
    const lanes = [...root.querySelectorAll('.s05-lane[data-task]')].map((lane) => ({
        period: +lane.dataset.task,
        id: lane.querySelector('.s05-lane__id'),
        ticks: [...lane.querySelectorAll('.s05-tick')],
    }));
    let run = null;
    let shown = null;

    const trackW = () => (head && head.parentElement ? head.parentElement.offsetWidth : 0);
    const place = (ms) => { if (head) head.style.transform = `translateX(${(ms / WINDOW * trackW()).toFixed(1)}px)`; };
    const setSeq = (v, level) => {
        if (!chip || v === shown) return;
        shown = v;
        Deck.chip(chip, String(v), level);
    };
    const flash = (lane, t) => {
        const tick = lane.ticks.find((x) => +x.dataset.t === t);
        if (tick) {
            tick.animate([{ opacity: 0.95 }, { opacity: 0 }], { duration: 420, easing: 'ease-out', pseudoElement: '::after' });
            tick.animate([{ transform: 'scaleY(1.35)' }, { transform: 'scaleY(1)' }], { duration: 420, easing: 'cubic-bezier(.16,1,.3,1)' });
        }
        if (lane.period > 4 && lane.id) {
            lane.id.animate([{ opacity: 0.35 }, { opacity: 1 }], { duration: 500, easing: 'ease-out' });
        }
    };

    function stop() {
        if (run) run.alive = false;
        run = null;
    }
    function start(ctx) {
        stop();
        if (Deck.static || Deck.reduced) {          // a still: parked on a MainTask release
            place(PARK);
            setSeq(Math.floor(PARK / 4) + 1, 'ok');
            return;
        }
        const r = { alive: true, prev: 0, seq: 1 };
        run = r;
        place(0);
        setSeq(r.seq, 'ok');
        lanes.forEach((lane) => flash(lane, 0));          // every task releases at 0
        ctx.loop((elapsed) => {
            if (!r.alive) return false;
            const total = elapsed / SWEEP * WINDOW;            // PLC ms since the start
            const ms = total % WINDOW;
            if (total - r.prev > WINDOW / 5) {              // a long frame gap (hidden tab): count, don't flash
                r.seq += Math.floor(total / 4) - Math.floor(r.prev / 4);
                r.prev = total;
            }
            // every release between the last frame and this one, across a wrap too
            for (let t = Math.floor(r.prev / 4) * 4 + 4; t <= total; t += 4) {
                const w = t % WINDOW;
                lanes.forEach((lane) => {
                    if (w % lane.period === 0) flash(lane, w === 0 ? WINDOW : w);   // 100 ms = the next 0
                });
                r.seq += 1;
            }
            r.prev = total;
            place(ms);
            setSeq(r.seq);
            return true;
        });
    }

    Deck.register(5, {
        enter() { stop(); shown = null; },
        step(k, dir, el, ctx) {
            if (k >= 2) { if (!run) start(ctx); } else { stop(); place(0); setSeq(0, 'off'); }
        },
        leave() { stop(); },
    });
})();
