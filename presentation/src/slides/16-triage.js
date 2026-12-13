/* 16 AI advice on alarms: advice against a 3 s deadline.
   Step 1: an E-stop is raised, a pulse runs into THX-02, the hand sweeps the median answer time (142 ms of the
   3 s, about 5 %) and the advice card lights. Step 2: THX-02 gives no answer (the chip greys), the hand runs
   the full 3 s, then the rule table answers the same alarm (tag RULE, confidence 1.0).
   The 13 dots are the 13 alarm types of the THX-02 test; hovering one shows its case in the cards.
   A click or "next" key during a sequence finishes it. Backward, deep links and ?static set the state at
   once, so a step looks the same whichever way it is reached. */
Deck.register(16, (() => {
    const DEADLINE_MS = 3000;   // config/cell.yaml decision.triage_deadline_s = 3.0
    const TICK_MS = 25;         // the dial: 120 ticks of 25 ms
    const TICKS = DEADLINE_MS / TICK_MS;
    const MEDIAN_MS = 142;      // triage_thx02.json: median client round trip of the 13 calls
    /* The 13 alarm types of experiments/results/triage_thx02.json (2026-11-29), in the file's order.
       label: the HMI text (hmi/build_screens.py ALARMS); cls: the alarm class (GVL_AlarmDefs); state: the PackML
       state in the test context; ai: THX-02's choice as the HMI shows it (E_TriageAdvice); conf: its
       probability; rule: the bridge's rule (src/airc/decision/triage.py RULES), given only where it differs. */
    const ROWS = [
        { label: 'Emergency stop pressed', cls: 'Critical', state: 'ABORTING', icon: 'estop', ai: 'Release the emergency stop', conf: '0.9744' },
        { label: 'Safety door open', cls: 'Critical', state: 'ABORTING', icon: 'door', ai: 'Close the safety door', conf: '0.9991' },
        { label: 'Twin bridge lost', cls: 'Critical', state: 'ABORTED', icon: 'bridge', ai: 'Check the twin bridge', conf: '0.9971' },
        { label: 'Joint feedback stale', cls: 'Critical', state: 'ABORTING', icon: 'sensor', ai: 'Check the twin bridge', conf: '0.9323' },
        { label: 'A bin is full', cls: 'Warning', state: 'SUSPENDED', icon: 'bin', ai: 'Empty the full bin', conf: '0.9981' },
        { label: 'No vacuum at grip', cls: 'Error', state: 'STOPPING', icon: 'gripper', ai: 'Check the gripper', conf: '0.9903' },
        { label: 'Vacuum lost in transfer', cls: 'Error', state: 'STOPPING', icon: 'gripper', ai: 'Check the gripper', conf: '0.9928' },
        { label: 'No vision result', cls: 'Warning', state: 'STOPPING', icon: 'camera', ai: 'Check the camera', conf: '0.9907' },
        { label: 'Low vision confidence', cls: 'Warning', state: 'STOPPING', icon: 'lens-scan', ai: 'Check the camera', conf: '0.9890' },
        { label: 'Robot axis error', cls: 'Critical', state: 'ABORTING', icon: 'robot-arm', ai: 'Check the robot', conf: '0.9965' },
        { label: 'Following error fault', cls: 'Critical', state: 'ABORTING', icon: 'gauge', ai: 'Check the robot', conf: '0.9837' },
        { label: 'Conveyor axis error', cls: 'Error', state: 'STOPPING', icon: 'conveyor', ai: 'Call maintenance', conf: '0.9769' },
        { label: 'Part queue full', cls: 'Error', state: 'STOPPING', icon: 'conveyor', ai: 'Empty the full bin', conf: '0.5935', rule: 'Call maintenance' },
    ];
    const PRIO = { Critical: 'P1 · Critical', Error: 'P2 · Error', Warning: 'P3 · Warning' };
    const LEVEL = { EXECUTE: 'ok', ABORTING: 'alarm', ABORTED: 'alarm', STOPPING: 'warn', SUSPENDED: 'warn' };
    /* what each click-step shows: no alarm; the E-stop answered by THX-02; the same alarm answered by the rule */
    const STEPS = [{ row: -1 }, { row: 0, src: 'ai' }, { row: 0, src: 'rule' }];
    const NEXT_KEYS = new Set(['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter']);
    const SVGNS = 'http://www.w3.org/2000/svg';

    let ui = null;
    let ctx = null;
    let at = 0;             // the engine's step
    let run = null;         // the sequence playing now: { k, ids, live }
    let hover = -1;         // the dot being previewed

    /* ---------- build once: the dial's ticks and the 13 dots ---------- */
    function line(g, i, r1, r2, cls) {
        const a = (i * 360 / TICKS) * Math.PI / 180;
        const l = document.createElementNS(SVGNS, 'line');
        l.setAttribute('x1', (r1 * Math.sin(a)).toFixed(2));
        l.setAttribute('y1', (-r1 * Math.cos(a)).toFixed(2));
        l.setAttribute('x2', (r2 * Math.sin(a)).toFixed(2));
        l.setAttribute('y2', (-r2 * Math.cos(a)).toFixed(2));
        if (cls) l.setAttribute('class', cls);
        l.style.setProperty('--i', i);
        g.append(l);
        return l;
    }
    function inner(i) { return i % 40 === 0 ? 207 : (i % 20 === 0 ? 213 : 221); }   // 1 s, 0.5 s, 25 ms
    function build(root) {
        if (ui) return;
        const $ = (s) => root.querySelector(s);
        ui = {
            alarm: $('.t16-alarm'), lamp: $('.t16-lamp use'), prio: $('.t16-prio'), alarmText: $('.t16-alarm__text'),
            state: $('.t16-state'),
            dial: $('.t16-dial'), hand: $('.t16-hand'), num: $('.t16-read__num'), cap: $('.t16-read__cap'),
            limit: $('.t16-limit'), led: $('.t16-led'),
            rule: $('.t16-rule'),
            advice: $('.t16-advice'), src: $('.t16-src'), adviceText: $('.t16-advice__text'),
            miss: $('.t16-miss b'), conf: $('.t16-conf'),
            w: { in: $('.t16-w--in'), out: $('.t16-w--out'), drop: $('.t16-w--drop'), rule: $('.t16-w--rule') },
            p: { in: $('.t16-pulse--in'), out: $('.t16-pulse--out'), rule: $('.t16-pulse--rule') },
            dots: [],
        };
        const svg = $('.t16-ticks');
        const g = (cls) => { const n = document.createElementNS(SVGNS, 'g'); n.setAttribute('class', cls); svg.append(n); return n; };
        const base = g('t16-tk-base');
        const ai = g('t16-tk-ai');
        const late = g('t16-tk-late');
        ui.ai = [];
        ui.late = [];
        for (let i = 0; i < TICKS; i++) {
            line(base, i, inner(i), 235, i % 20 === 0 ? 'is-major' : '');
            ui.late.push(line(late, i, inner(i), 235));
            if (i * TICK_MS < MEDIAN_MS) ui.ai.push(line(ai, i, inner(i), 235));
        }
        /* the dots pop as the 12 rolls (the engine's count: 350 ms delay, 1.2 s, expo out): dot i when the
           number passes i + 0.5; the one that differs comes last */
        const box = $('.t16-dots');
        const matches = ROWS.filter((r) => !r.rule).length;
        ROWS.forEach((r, i) => {
            const b = document.createElement('button');
            b.type = 'button';
            b.tabIndex = -1;
            b.className = 't16-dot' + (r.rule ? ' is-miss' : '');
            b.setAttribute('aria-label', `${r.label}: ${r.ai} (${r.conf})${r.rule ? `; rule: ${r.rule}` : ''}`);
            const p = r.rule ? 1 : -Math.log2(1 - (Math.min(i, matches - 1) + 0.5) / matches) / 10;
            b.style.setProperty('--t', `${Math.round(r.rule ? 1350 : 350 + 1200 * p)}ms`);
            if (r.rule) {
                const tag = document.createElement('span');
                tag.className = 't16-dot__tag';
                tag.textContent = r.label;
                b.append(tag);
            }
            b.dataset.row = i;
            box.append(b);
            ui.dots.push(b);
        });
    }

    /* ---------- the look of one scene, set at once ---------- */
    const quiet = () => Deck.static || Deck.instant || Deck.reduced;
    function setDial(mode, sweepMs) {
        const d = ui.dial;
        const animate = sweepMs != null && !quiet();
        if (!animate) d.classList.add('is-quiet');
        d.classList.toggle('is-ai', mode === 'ai');
        d.classList.toggle('is-late', mode === 'late');
        ui.ai.forEach((l) => l.classList.toggle('is-in', mode === 'ai'));
        ui.late.forEach((l) => l.classList.toggle('is-in', mode === 'late'));
        ui.hand.style.setProperty('--sweep', animate ? `${sweepMs}ms` : '0s');
        ui.hand.style.setProperty('--a', mode === 'ai' ? `${(MEDIAN_MS / DEADLINE_MS) * 360}deg` : (mode === 'late' ? '360deg' : '0deg'));
        if (mode === 'ai') ui.cap.textContent = 'median';
        if (mode === 'late') ui.cap.textContent = 'no answer';
        if (!animate && mode === 'ai') ui.num.textContent = `${MEDIAN_MS} ms`;               // else the caller counts
        if (!animate && mode === 'late') ui.num.textContent = `${(DEADLINE_MS / 1000).toFixed(1)} s`;
        if (!animate) {
            void d.offsetWidth;     // apply without transitions, then give them back
            d.classList.remove('is-quiet');
        }
    }
    function setAlarm(row) {
        const on = row >= 0;
        const r = ROWS[row];
        ui.alarm.classList.toggle('is-on', on);
        ui.alarm.classList.toggle('is-warn', on && r.cls === 'Warning');
        ui.lamp.setAttribute('href', `#${on ? r.icon : 'bell'}`);
        ui.prio.textContent = on ? PRIO[r.cls] : 'No alarm';
        if (on) ui.alarmText.textContent = r.label;
        const st = on ? r.state : 'EXECUTE';
        Deck.chip(ui.state, st, LEVEL[st]);
    }
    function setAdvice(row, src) {
        const on = row >= 0 && !!src;
        const r = ROWS[row];
        ui.advice.classList.toggle('is-on', on);
        ui.advice.classList.toggle('is-miss', on && src === 'ai' && !!r.rule);
        if (!on) return;
        ui.src.textContent = src === 'ai' ? 'THX-02' : 'Rule';
        ui.adviceText.textContent = src === 'ai' ? r.ai : (r.rule || r.ai);
        ui.miss.textContent = r.rule || '';
        const conf = src === 'ai' ? r.conf : '1.0';                       // the rule's confidence is 1.0
        Deck.chip(ui.conf, conf, parseFloat(conf) < 0.6 ? 'warn' : 'ok');
    }
    function setWires(row, src) {
        ui.w.in.classList.toggle('is-on', row >= 0);
        ui.w.out.classList.toggle('is-on', src === 'ai');
        ui.w.drop.classList.toggle('is-on', src === 'rule');
        ui.w.rule.classList.toggle('is-on', src === 'rule');
        ui.rule.classList.toggle('is-on', src === 'rule');
    }
    function setDots(row) { ui.dots.forEach((d, i) => d.classList.toggle('is-cur', i === row)); }
    function apply(s) {
        setAlarm(s.row);
        setDial(s.row < 0 ? 'idle' : (s.src === 'rule' ? 'late' : 'ai'));
        setAdvice(s.row, s.src);
        setWires(s.row, s.src);
        setDots(s.row);
    }

    /* ---------- motion ---------- */
    const SNAP = 'cubic-bezier(.34,1.56,.64,1)';
    function pop(node, from = 0.95) {
        if (quiet() || !node) return;
        node.animate([{ transform: `scale(${from})` }, { transform: 'none' }], { duration: 460, easing: SNAP });
    }
    function rise(node) {
        if (quiet() || !node) return;
        node.animate([{ opacity: 0, transform: 'translateY(12px)' }, { opacity: 1, transform: 'none' }],
            { duration: 420, easing: 'cubic-bezier(.16,1,.3,1)' });
    }
    /* a pulse along a wire: points are [dx, dy] from its start; the last leg ends where the wire ends */
    function pulse(node, pts, ms) {
        if (quiet() || !node) return;
        const len = [];
        let total = 0;
        let prev = [0, 0];
        pts.forEach((p) => { const l = Math.hypot(p[0] - prev[0], p[1] - prev[1]); len.push(l); total += l; prev = p; });
        const frames = [{ opacity: 0, transform: 'translate(0px, 0px) scale(.5)', offset: 0 },
            { opacity: 1, transform: 'translate(0px, 0px) scale(1)', offset: 0.08 }];
        let acc = 0;
        pts.forEach((p, i) => {
            acc += len[i];
            frames.push({ opacity: 1, transform: `translate(${p[0]}px, ${p[1]}px) scale(1)`, offset: 0.08 + 0.84 * (acc / total) });
        });
        const end = pts[pts.length - 1];
        frames.push({ opacity: 0, transform: `translate(${end[0]}px, ${end[1]}px) scale(.5)`, offset: 1 });
        node.animate(frames, { duration: ms, easing: 'cubic-bezier(.45,0,.35,1)' });
    }
    function flash(node) {
        if (quiet() || !node) return;
        node.animate([{ opacity: 1, transform: 'scale(1.25)' }, { opacity: 1, transform: 'scale(1)', offset: 0.4 }, { opacity: 1, transform: 'scale(1)' }],
            { duration: 700, easing: 'ease-out' });
    }
    /* the readout counts with the hand */
    function countRead(r, ms, fmt) {
        const t0 = performance.now();
        ctx.loop(() => {
            if (run !== r) return false;
            const p = Math.min(1, (performance.now() - t0) / ms);
            ui.num.textContent = fmt(p);
            return p < 1;
        });
    }

    /* step 1 from 0: alarm -> THX-02 -> advice in about a second */
    function seqAi(k) {
        const r = { k, ids: [] };
        run = r;
        const later = (ms, fn) => r.ids.push(ctx.later(() => { if (run === r) fn(); }, ms));
        setAlarm(0);
        pop(ui.alarm, 0.96);
        rise(ui.alarmText);
        setDots(0);
        later(140, () => { ui.w.in.classList.add('is-on'); pulse(ui.p.in, [[117, 0]], 420); });
        later(520, () => {
            flash(ui.led);
            setDial('ai', MEDIAN_MS);
            countRead(r, MEDIAN_MS, (p) => `${Math.round(p * MEDIAN_MS)} ms`);
        });
        later(760, () => { ui.w.out.classList.add('is-on'); pulse(ui.p.out, [[117, 0]], 420); });
        later(1120, () => { setAdvice(0, 'ai'); pop(ui.advice, 0.94); rise(ui.adviceText); });
        later(1500, () => { run = null; apply(STEPS[k]); });
    }
    /* step 2 from 1: the same alarm, no answer from THX-02; at 3 s the rule table answers */
    function seqRule(k) {
        const r = { k, ids: [] };
        run = r;
        const later = (ms, fn) => r.ids.push(ctx.later(() => { if (run === r) fn(); }, ms));
        setAdvice(-1);
        setWires(0, null);
        setDial('idle');
        ui.dial.classList.add('is-late');       // the chip greys first: THX-02 is not answering
        ui.num.textContent = '0.0 s';
        ui.cap.textContent = 'no answer';
        pop(ui.alarm, 0.97);
        later(160, () => pulse(ui.p.in, [[117, 0]], 420));
        later(520, () => {
            setDial('late', DEADLINE_MS);
            countRead(r, DEADLINE_MS, (p) => `${(p * DEADLINE_MS / 1000).toFixed(1)} s`);
        });
        later(520 + DEADLINE_MS, () => {
            flash(ui.limit);
            ui.w.drop.classList.add('is-on');
            ui.rule.classList.add('is-on');
            pop(ui.rule, 0.9);
        });
        later(720 + DEADLINE_MS, () => {
            ui.w.rule.classList.add('is-on');
            pulse(ui.p.rule, [[476, 0], [500, -24], [500, -66]], 560);
        });
        later(1260 + DEADLINE_MS, () => { setAdvice(0, 'rule'); pop(ui.advice, 0.94); rise(ui.adviceText); });
        later(1600 + DEADLINE_MS, () => { run = null; apply(STEPS[k]); });
    }
    function cancel() {
        if (!run) return;
        run.ids.forEach(clearTimeout);
        run = null;
    }
    function finish() {
        if (!run) return;
        const k = run.k;
        cancel();
        apply(STEPS[k]);
    }

    /* a click or a "next" key during a sequence finishes it instead of moving on */
    function onKeyCap(e) {
        if (!run || !NEXT_KEYS.has(e.key) || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return;
        e.preventDefault();
        e.stopPropagation();
        finish();
    }
    function onClickCap(e) {
        if (!run || e.button !== 0) return;
        e.preventDefault();
        e.stopPropagation();
        finish();
    }

    /* ---------- hover a dot: its case in the cards (THX-02's answer); leave: back to the step ---------- */
    function preview(i) {
        if (i === hover) return;
        finish();
        hover = i;
        apply(i >= 0 ? { row: i, src: 'ai' } : STEPS[at]);
        if (i >= 0) { rise(ui.alarmText); rise(ui.adviceText); }
    }
    function onOver(e) {
        const b = e.target.closest && e.target.closest('.t16-dot');
        if (b) preview(Number(b.dataset.row));
    }
    function onOut(e) {
        const b = e.target.closest && e.target.closest('.t16-dot');
        const to = e.relatedTarget && e.relatedTarget.closest ? e.relatedTarget.closest('.t16-dot') : null;
        if (b && !to) preview(-1);
    }

    if (document.querySelector('[data-slide="16"]')) build(document.querySelector('[data-slide="16"]'));

    return {
        enter(root, c) {
            ctx = c;
            build(root);
            at = 0;
            hover = -1;
            addEventListener('keydown', onKeyCap, true);
            addEventListener('click', onClickCap, true);
            const box = root.querySelector('.t16-dots');
            box.addEventListener('pointerover', onOver);
            box.addEventListener('pointerout', onOut);
            box.addEventListener('focusin', onOver);
            box.addEventListener('focusout', onOut);
            c.onLeave(() => {
                removeEventListener('keydown', onKeyCap, true);
                removeEventListener('click', onClickCap, true);
                box.removeEventListener('pointerover', onOver);
                box.removeEventListener('pointerout', onOut);
                box.removeEventListener('focusin', onOver);
                box.removeEventListener('focusout', onOut);
            });
        },
        step(k, dir) {
            at = k;
            hover = -1;
            if (dir < 0 || k === 0 || quiet()) {
                cancel();
                apply(STEPS[k]);
                return;
            }
            finish();              // a sequence still playing (several steps at once) ends first
            apply(STEPS[k - 1]);
            if (k === 1) seqAi(k); else seqRule(k);
        },
        leave() { cancel(); },     // the look stays while the slide fades out; enter() starts again from step 0
    };
})());
