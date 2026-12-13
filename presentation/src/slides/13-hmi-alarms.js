/* 13 HMI: Alarms. What the operator does when an alarm fires, in crops of the Alarms page.
   Step 1: the E-stop row lights (P1 critical) and the cell goes EXECUTE -> ABORTING -> ABORTED.
   Step 2: the advice "Release the emergency stop" lights, with its source (THX-02 (AI)) and THX-02's confidence.
   Step 3: the operator presses Acknowledge all, maintenance presses Clear: CLEARING -> STOPPED, and the rows go
   dark (the alarm is gone and acknowledged, so its advice is consumed: FB_HmiView).
   The capture (assets/hmi/alarms.png, values.json) is the lit state: E-stop pending, advice from THX-02, 96 %.
   A lit row is the capture itself; a dark row covers the lamp with its unlit twin from the row below and veils the
   label to the HMI's unlit grey, so the overlays never double the real lamp.
   Backward, deep links and ?static set the state at once, so every step looks the same however it is reached.
   Live: Acknowledge all / Clear on the crop jump to (or replay) step 3. */
Deck.register(13, (() => {
    /* Where things are on the Alarms page, in px of the 1920 x 1080 capture: [left, top, width, height].
       A crop is [left, top, width]: the window shows that width and as much height as it has (13-hmi-alarms.css).
       Every crop sits inside its card, 16 px above the card title, so the windows read as the HMI's cards. */
    const IMG = [1920, 1080];
    const MAP = {
        crop: {
            list: [156, 120, 360.9],        // P1 critical (window 536 x 600: rows to the card's bottom edge)
            advice: [156, 553, 446.7],      // Advice for the alarm, its left part (536 x 480: all 8 rows)
            from: [1039, 553, 216.7],       // Advice from (260 x 170)
            conf: [1044, 771, 216.7],       // THX-02 confidence (260 x 170; its title centred: it is the widest)
            handling: [1333.5, 666.5, 556], // Alarm handling: Acknowledge all, Clear / Abort, Empty full bins
        },
        /* a row: lamp = the lamp's circle, text = its label, row = the highlighter behind both */
        estop: { lamp: [172, 177, 23, 23], text: [206, 172, 230, 33], row: [165, 167, 280, 43] },    // Emergency stop pressed
        advice: { lamp: [172, 612, 23, 23], text: [206, 607, 264, 33], row: [165, 602, 314, 43] },   // Release the emergency stop
        source: {                                                                                      // Advice from
            thx02: { lamp: [1054, 612, 23, 23], text: [1086, 607, 113, 33], row: [1047, 602, 160, 43] },
        },
        conf: [1139, 852, 62, 52],          // the value "96" (the "%" stays)
        /* with no advice the HMI shows "0 %" (rTriageConfPct = 0): the same widget's "0" from overview.png
           (Quarantine, glyph 1751..1773 x 533..570), right-aligned where the "6" ends (1173..1195 x 860..897) */
        zero: { src: 'assets/hmi/overview.png', from: [1751, 533], to: [1173, 860] },
        ack: [1350, 701, 255, 67],          // Acknowledge all
        clear: [1619, 701, 255, 67],        // Clear
        pitch: 44,                          // row pitch: a lamp's unlit twin is the lamp below it
    };
    /* the source the capture shows for this advice (values.json: THX-02 (AI), confidence 0.962 -> 96 %);
       the Rule (fallback) row is dark in the capture and stays dark */
    const SOURCE = 'thx02';
    const STATE = [['EXECUTE', 'ok'], ['ABORTED', 'alarm'], ['ABORTED', 'alarm'], ['STOPPED', 'ok']];

    let ui = null;
    let ctx = null;
    let at = 0;
    let run = null;          // the step playing now: { k, ids }

    /* ---------- the marks on the crops, built once from MAP ---------- */
    const pct = (v, i) => `${(v / IMG[i] * 100).toFixed(4)}%`;
    function make(tag, cls, parent) {
        const n = document.createElement(tag);
        n.className = cls;
        parent.append(n);
        return n;
    }
    function place(node, r) {
        node.style.left = pct(r[0], 0);
        node.style.top = pct(r[1], 1);
        node.style.width = pct(r[2], 0);
        node.style.height = pct(r[3], 1);
    }
    /* a circle of the capture: the box r, showing the capture dy px lower (0: itself, pitch: the unlit twin) */
    function patch(parent, cls, img, r, dy) {
        const p = make('span', cls, parent);
        const im = img.cloneNode(false);
        im.alt = '';
        im.style.width = `${IMG[0] / r[2] * 100}%`;
        im.style.height = `${IMG[1] / r[3] * 100}%`;
        im.style.left = `${-r[0] / r[2] * 100}%`;
        im.style.top = `${-(r[1] + dy) / r[3] * 100}%`;
        p.append(im);
    }
    function row(page, m, tone) {
        const img = page.querySelector('img');
        const mark = make('i', 's13-mark', page);
        place(mark, m.row);
        const veil = make('i', 's13-veil', page);
        place(veil, m.text);
        const l = make('span', 's13-lamp', page);
        l.dataset.tone = tone;
        patch(l, 's13-lamp__on', img, m.lamp, 0);
        patch(l, 's13-lamp__off', img, m.lamp, MAP.pitch);
        make('b', '', l);
        place(l, m.lamp);
        return { lamp: l, parts: [l, mark, veil] };
    }
    function hit(page, r, label, link) {
        const b = make('button', 's13-hit', page);
        b.type = 'button';
        b.tabIndex = -1;
        b.dataset.gotoStep = '3';
        b.dataset.link = link;
        b.setAttribute('aria-label', label);
        make('span', 's13-fx', b);
        make('span', 's13-rip', b);
        make('i', 's13-ok', b);
        place(b, r);
        return b;
    }
    function build(root) {
        if (ui) return;
        const page = {};
        const scale = {};       // stage px per capture px, per window
        root.querySelectorAll('.s13-win').forEach((win) => {
            const name = win.dataset.crop;
            const [cx, cy, cw] = MAP.crop[name];
            win.style.setProperty('--cx', cx / IMG[0] * 100);
            win.style.setProperty('--cy', cy / IMG[1] * 100);
            win.style.setProperty('--cw', cw / IMG[0] * 100);
            page[name] = win.querySelector('.s13-page');
            scale[name] = parseFloat(getComputedStyle(win).getPropertyValue('--ww')) / cw;
        });
        const conf = make('i', 's13-veil s13-veil--solid', page.conf);
        place(conf, MAP.conf);
        const zero = document.createElement('img');      // "0" drawn in the veil: the value without advice
        const [vx, vy, vw, vh] = MAP.conf;
        const ox = MAP.zero.from[0] - (MAP.zero.to[0] - vx);
        const oy = MAP.zero.from[1] - (MAP.zero.to[1] - vy);
        zero.src = MAP.zero.src;
        zero.alt = '';
        zero.style.cssText = `width:${IMG[0] / vw * 100}%;height:${IMG[1] / vh * 100}%;`
            + `left:${-ox / vw * 100}%;top:${-oy / vh * 100}%`;
        conf.append(zero);
        ui = {
            frames: [...root.querySelectorAll('.s13-frame')],
            arrows: [...root.querySelectorAll('.s13-arrow')],
            estop: row(page.list, MAP.estop, 'alarm'),
            advice: row(page.advice, MAP.advice, 'accent'),
            source: row(page.from, MAP.source[SOURCE], 'accent'),
            conf,
            ack: hit(page.handling, MAP.ack, 'Acknowledge all', 's13-ack'),
            clear: hit(page.handling, MAP.clear, 'Clear', 's13-clear'),
            state: root.querySelector('.s13-state'),
            op: root.querySelectorAll('[data-link="s13-ack"]:not(.s13-hit)'),
            mt: root.querySelectorAll('[data-link="s13-clear"]:not(.s13-hit)'),
        };
        /* geometry from the table: the arrows level with the E-stop row, each person under their button */
        const lamp = MAP.estop.lamp;
        const rowY = (lamp[1] + lamp[3] / 2 - MAP.crop.list[1]) * scale.list;
        root.style.setProperty('--ay', `${rowY.toFixed(1)}px`);
        const bx = (r) => `${((r[0] + r[2] / 2 - MAP.crop.handling[0]) * scale.handling).toFixed(1)}px`;
        ui.op.forEach((n) => n.style.setProperty('--bx', bx(MAP.ack)));
        ui.mt.forEach((n) => n.style.setProperty('--bx', bx(MAP.clear)));
    }

    /* ---------- state ---------- */
    const quiet = () => Deck.static || Deck.instant || Deck.reduced;
    function focus(k) {
        ui.frames.forEach((f, i) => {
            const n = i + 1;
            f.classList.toggle('is-now', n === k);
            f.classList.toggle('is-later', k > 0 && n > k);
            f.classList.toggle('is-reached', n <= k);
        });
        ui.arrows.forEach((a, i) => a.classList.toggle('is-on', k >= i + 2));
    }
    const lit = (r, on) => r.parts.forEach((n) => n.classList.toggle('is-on', on));
    const setAlarm = (on) => lit(ui.estop, on);
    const setAdvice = (on) => lit(ui.advice, on);
    function setSource(on) {
        lit(ui.source, on);
        ui.conf.classList.toggle('is-on', on);
    }
    function setPerson(list, btn, on, done) {
        list.forEach((n) => n.classList.toggle('is-lit', on));
        btn.classList.toggle('is-done', done);
    }
    /* the look "after k clicks", however it was reached */
    function apply(k) {
        focus(k);
        setAlarm(k === 1 || k === 2);
        setAdvice(k === 2);
        setSource(k === 2);
        setPerson(ui.op, ui.ack, k === 3, k === 3);
        setPerson(ui.mt, ui.clear, k === 3, k === 3);
        Deck.chip(ui.state, STATE[k][0], STATE[k][1]);
    }

    /* ---------- motion ---------- */
    function ping(r) {
        if (quiet()) return;
        r.lamp.querySelector('b').animate(
            [{ opacity: 0.9, transform: 'scale(1)' }, { opacity: 0, transform: 'scale(3.4)' }],
            { duration: 900, easing: 'cubic-bezier(.2,.8,.2,1)', iterations: 2 });
    }
    function press(b, who) {
        if (quiet()) return;
        who.forEach((n) => {                     // the person leans in as they press
            const f = n.querySelector && n.querySelector('.s13-fig');
            if (f) f.animate([{ translate: '0 0' }, { translate: '0 -8px', offset: 0.4 }, { translate: '0 0' }],
                { duration: 520, easing: 'cubic-bezier(.2,.8,.2,1)' });
        });
        const ease = 'cubic-bezier(.2,.8,.2,1)';
        b.querySelector('.s13-fx').animate(
            [{ opacity: 0.95, transform: 'scale(.9)' }, { opacity: 0.8, transform: 'scale(.96)', offset: 0.35 },
                { opacity: 0, transform: 'scale(1)' }],
            { duration: 360, easing: ease });
        b.querySelector('.s13-rip').animate(
            [{ opacity: 0.55, transform: 'scale(.35)' }, { opacity: 0, transform: 'scale(1.6)' }],
            { duration: 480, easing: ease });
    }

    /* one step, forward: from the look of k-1 to the look of k */
    function play(k) {
        const r = { k, ids: [] };
        run = r;
        const later = (ms, fn) => r.ids.push(ctx.later(fn, ms));
        let end = 0;
        if (k === 1) {
            later(150, () => { setAlarm(true); ping(ui.estop); });
            later(300, () => Deck.chip(ui.state, 'ABORTING', 'alarm'));
            later(1500, () => Deck.chip(ui.state, 'ABORTED', 'alarm'));
            end = 1550;
        } else if (k === 2) {
            later(200, () => { setAdvice(true); ping(ui.advice); });
            later(650, () => { setSource(true); ping(ui.source); });
            end = 700;
        } else if (k === 3) {
            later(200, () => setPerson(ui.op, ui.ack, true, false));
            later(650, () => { press(ui.ack, ui.op); setPerson(ui.op, ui.ack, true, true); });
            later(1100, () => setPerson(ui.mt, ui.clear, true, false));
            later(1550, () => { press(ui.clear, ui.mt); setPerson(ui.mt, ui.clear, true, true); });
            later(1700, () => Deck.chip(ui.state, 'CLEARING', 'warn'));
            later(2150, () => { setAlarm(false); setAdvice(false); setSource(false); });
            later(2900, () => Deck.chip(ui.state, 'STOPPED', 'ok'));
            end = 2950;
        }
        later(end, () => { run = null; apply(k); });
    }
    function cancel() {
        if (!run) return;
        run.ids.forEach(clearTimeout);
        run = null;
    }
    function replay(k) {
        cancel();
        apply(k - 1);
        focus(k);
        play(k);
    }

    /* ---------- live ---------- */
    /* Acknowledge all / Clear: before step 3 the engine jumps there (data-goto-step); at step 3 they replay it.
       Clicked buttons give the focus back, so Space / Enter keep moving the deck. */
    function onHit(e) {
        const b = e.target.closest('.s13-hit');
        if (!b) return;
        b.blur();
        if (at === 3 && !run) replay(3);
    }

    if (document.querySelector('[data-slide="13"]')) build(document.querySelector('[data-slide="13"]'));

    return {
        enter(root, c) {
            ctx = c;
            build(root);
            at = 0;
            const crop = root.querySelector('[data-crop="handling"]');
            crop.addEventListener('click', onHit);
            c.onLeave(() => crop.removeEventListener('click', onHit));
        },
        step(k, dir) {
            at = k;
            if (dir < 0 || k === 0 || quiet()) {
                cancel();
                apply(k);
                return;
            }
            replay(k);
        },
        leave() {                // the look stays while the slide fades out; enter() starts again from step 0
            cancel();
        },
    };
})());
