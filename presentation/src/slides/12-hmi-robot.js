/* 12 HMI: Robot. Jog works only when it is allowed.
   Step 1 (Production): J2+ is pressed, the lamp stays "Jog locked", nothing moves; "Manual mode" is the
   missing condition. Step 2 (Manual): xJogPermitted turns TRUE, the lamp reads "Jog allowed", J2+ is held
   for 1 s and joint 2 turns -30° -> 0° at the jog speed (30°/s). Step 3: "-" is pressed seven times
   (override 1.0 -> 0.3), J2- is held and the same 30° take 3.3 s; the following-error limits show.
   Backward, deep links and ?static set each state at once. Live: every jog button can be held (it moves
   only while jog is permitted, at most 45° per press) and the override - / + work.
   Facts: FB_HmiView (xJogPermitted), FB_SortingCell (JOG_VELOCITY 30 deg/s, JOG_ACCELERATION 300 deg/s²,
   JOG_MAX_ANGULAR 45 deg per press), FB_HmiPanel + hmi/build_screens.py (override 0.1..1.0, step 0.1;
   Robot card lamps: Jog allowed/Jog locked (accent #2F5D8A), Moving, Vacuum on, Twin connected, Following
   error; the joint cards show the measured joints, GVL_Bridge.aJointPosFb, with the PLC setpoint as a
   marker), FB_Robot (the override scales all movements), GVL_CellGeometry (kinematics, HOME_ACS),
   GVL_Params (following error: warning 2°, fault 5°). */
Deck.register(12, (() => {
    /* Where the controls are on the Robot page, in percent of the full screenshot: [left, top, width, height].
       Measured on assets/hmi/robot.png (1920x1080 WebVisu capture; image px in the comments); lampText and
       ovText are text sizes in percent of the image width. */
    const MAP = {
        crop: [7.396, 39.444, 91.823, 30.093],  // x 142..1905, y 426..751: the jog, Robot and Speed override cards
        jog: {                                  // the twelve jog buttons, 181 x 65 px each
            '1-': [9.063, 46.296, 9.427, 6.019], '1+': [19.219, 46.296, 9.427, 6.019],
            '2-': [9.063, 53.611, 9.427, 6.019], '2+': [19.219, 53.611, 9.427, 6.019],
            '3-': [9.063, 60.926, 9.427, 6.019], '3+': [19.219, 60.926, 9.427, 6.019],
            '4-': [32.031, 46.296, 9.427, 6.019], '4+': [42.188, 46.296, 9.427, 6.019],
            '5-': [32.031, 53.611, 9.427, 6.019], '5+': [42.188, 53.611, 9.427, 6.019],
            '6-': [32.031, 60.926, 9.427, 6.019], '6+': [42.188, 60.926, 9.427, 6.019],
        },
        lamp: [54.688, 46.204, 8.073, 3.056],   // lamp 1 of the Robot card (ring at 1055..1076, 505..526): "Jog locked" / "Jog allowed"
        lampText: 1.12,
        feBand: [65.729, 62.593, 8.854, 2.407], // right of the "Following error" lamp (x 1262..1432, y 689)
        ovMinus: [77.969, 53.611, 3.490, 6.204],  // speed override: "-", the set-point field, "+"
        ovValue: [82.031, 53.611, 11.458, 6.204],
        ovPlus: [94.063, 53.611, 3.490, 6.204],
        ovText: 1.93,
    };

    const K = { A1: 50, D1: 400, A2: 450, A3: 50, D4: 450, D6: 120 };   // mm, GVL_CellGeometry
    const HOME = [0, -30, 60, 0, 60, 0];                                   // HOME_ACS, deg
    const JOG = { v: 30, a: 300, max: 45 };                                // FB_SortingCell
    const RANGE = [[-170, 170], [-70, 75], [-10, 160], [-180, 180], [-125, 125], [-360, 360]];  // drawing only
    const PITCH = [false, true, true, false, true, false];                 // joints that turn in the side view

    const UP = [0, 0, 60, 0, 60, 0];          // after the step-2 jog
    const STATES = [
        { ov: 1.0, q: HOME, from: null, rings: [], blocked: false, manual: false },
        { ov: 1.0, q: HOME, from: null, rings: ['2+', 'lamp'], blocked: true, manual: false },
        { ov: 1.0, q: UP, from: { j: 1, q: HOME }, rings: ['2+', 'lamp'], blocked: false, manual: true },
        { ov: 0.3, q: HOME, from: { j: 1, q: UP }, rings: ['2-', 'ov'], blocked: false, manual: true },
    ];

    /* ---------- drawing (svg px; the arm faces left, toward the text) ---------- */
    const S = 0.61;                 // px per mm
    const O = { x: 340, y: 590 };   // the base origin on the floor (stage 1440, 630: on the strip's bezel)
    const LW = { up: 112, fore: 92, wrist: 66 };             // link widths, mm
    const JR = { sh: 74, el: 62, wr: 44 };                    // joint housing radii, mm

    let el = null;
    let ctx = null;
    let ui = null;
    let q = HOME.slice();
    let manualMode = false;
    let ov = 1.0;
    let ghost = null;               // the pose where the last jog started
    let sweep = null;               // { j, from }: the angle swept since
    let rj = 1;                     // the joint on the readout (0-based)
    let jog = null;                 // { j, dir, held, start, v, end }
    let looping = false;
    let run = null;                 // the step animation playing now: { k, ids }

    /* ---------- vectors ---------- */
    const rad = (d) => (d * Math.PI) / 180;
    const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
    const mul = (a, k) => [a[0] * k, a[1] * k, a[2] * k];
    const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
    const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
    function rot(v, k, deg) {                         // Rodrigues, right-handed about the unit axis k
        const c = Math.cos(rad(deg));
        const s = Math.sin(rad(deg));
        return add(add(mul(v, c), mul(cross(k, v), s)), mul(k, dot(k, v) * (1 - c)));
    }
    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
    const f1 = (n) => n.toFixed(1);

    /* forward kinematics, base frame X forward, Y into the screen, Z up (mm). Pitch angles are measured
       from up toward forward: the upper arm at q2, the forearm at q2 + 90 + q3, the tool turns by q5. */
    function fk(p) {
        const c1 = Math.cos(rad(p[0]));
        const s1 = Math.sin(rad(p[0]));
        const R1 = (x, y, z) => [x * c1 - y * s1, x * s1 + y * c1, z];
        const dir = (phi) => R1(Math.sin(rad(phi)), 0, Math.cos(rad(phi)));
        const sh = R1(K.A1, 0, K.D1);
        const p3 = p[1] + 90 + p[2];
        const elb = add(sh, mul(dir(p[1]), K.A2));
        const elb2 = add(elb, mul(dir(p3 - 90), K.A3));
        const f = dir(p3);
        const wr = add(elb2, mul(f, K.D4));
        const p4 = rot(R1(0, 1, 0), f, p[3]);
        const t = rot(f, p4, p[4]);
        const tcp = add(wr, mul(t, K.D6));
        const side = rot(cross(t, p4), t, p[5]);      // a mark on the cup, turned by joint 6
        return { sh, elb, elb2, wr, tcp, t, side };
    }
    const P = (v) => [O.x - S * v[0], O.y - S * v[2]];      // side view, mirrored: forward = left

    /* ---------- the arm (svg) ---------- */
    const NS = 'http://www.w3.org/2000/svg';
    function svg(tag, cls, parent, attrs = {}) {
        const n = document.createElementNS(NS, tag);
        if (cls) n.setAttribute('class', cls);
        for (const [a, v] of Object.entries(attrs)) n.setAttribute(a, v);
        parent.append(n);
        return n;
    }
    function buildArm(g, full) {
        const a = { full };
        if (full) {                       /* the base: plinth, column, the joint-1 ring, the shoulder block */
            const x = O.x;
            const y = O.y;
            svg('path', 's12-plinth', g, { d: `M${x - 104},${y} L${x + 104},${y} L${x + 92},${y - 26} L${x - 92},${y - 26} Z` });
            svg('rect', 's12-column', g, { x: x - 64, y: y - 150, width: 128, height: 128, rx: 22 });
            a.ring1 = svg('rect', 's12-j1', g, { x: x - 70, y: y - 160, width: 140, height: 16, rx: 8 });
            a.yoke = svg('path', 's12-yoke', g);
        }
        a.up = svg('line', 's12-link', g);
        a.fore = svg('path', 's12-link', g);
        a.wrist = svg('line', 's12-link', g);
        a.cup = svg('path', 's12-cup', g);
        if (full) {
            a.hiUp = svg('line', 's12-hi', g);
            a.hiFore = svg('line', 's12-hi', g);
            a.collar = svg('line', 's12-collar', g);
            a.mark = svg('circle', 's12-mark', g, { r: 3.2 });
            a.joints = ['sh', 'el', 'wr'].map((k) => {
                const j = svg('g', `s12-joint s12-joint--${k}`, g);
                svg('circle', 's12-joint__house', j, { r: f1(JR[k] * S) });
                svg('circle', 's12-joint__cap', j, { r: f1(JR[k] * S * 0.6) });
                svg('circle', 's12-joint__hub', j, { r: f1(JR[k] * S * 0.2) });
                return j;
            });
        }
        a.up.style.strokeWidth = f1(LW.up * S);
        a.fore.style.strokeWidth = f1(LW.fore * S);
        a.wrist.style.strokeWidth = f1(LW.wrist * S);
        return a;
    }
    function setLine(n, p1, p2) {
        n.setAttribute('x1', f1(p1[0])); n.setAttribute('y1', f1(p1[1]));
        n.setAttribute('x2', f1(p2[0])); n.setAttribute('y2', f1(p2[1]));
    }
    function drawArm(a, p) {
        const k = fk(p);
        const sh = P(k.sh);
        const e1 = P(k.elb);
        const wr = P(k.wr);
        const tip = P(k.tcp);
        const dx = tip[0] - wr[0];
        const dy = tip[1] - wr[1];
        const tl = Math.hypot(dx, dy) || 1;
        const tu = [dx / tl, dy / tl];                 // tool axis on screen (shorter when it points at us)
        const n = [-tu[1], tu[0]];
        const flange = [wr[0] + dx * 0.5, wr[1] + dy * 0.5];
        setLine(a.up, sh, e1);
        a.fore.setAttribute('d', `M${f1(e1[0])},${f1(e1[1])} L${f1(wr[0])},${f1(wr[1])}`);   // A3 (50 mm) drawn into the elbow
        setLine(a.wrist, wr, flange);
        /* the suction cup: a short bell across the tool axis */
        const c0 = [tip[0] - tu[0] * 16, tip[1] - tu[1] * 16];
        const w0 = 8;
        const w1 = 19;
        a.cup.setAttribute('d', `M${f1(c0[0] + n[0] * w0)},${f1(c0[1] + n[1] * w0)} L${f1(tip[0] + n[0] * w1)},${f1(tip[1] + n[1] * w1)} `
            + `L${f1(tip[0] - n[0] * w1)},${f1(tip[1] - n[1] * w1)} L${f1(c0[0] - n[0] * w0)},${f1(c0[1] - n[1] * w0)} Z`);
        if (!a.full) return;
        /* the shoulder block: from the column top up to the shoulder joint */
        const yx = O.x;
        const yy = O.y - 158;
        const shr = JR.sh * S;
        a.yoke.setAttribute('d', `M${f1(yx - 58)},${f1(yy)} L${f1(sh[0] - shr)},${f1(sh[1])} `
            + `A${f1(shr)},${f1(shr)} 0 0 1 ${f1(sh[0] + shr)},${f1(sh[1])} L${f1(yx + 58)},${f1(yy)} Z`);
        /* a soft top light along the long links */
        const hi = (line, p1, p2, w) => {
            const ddx = p2[0] - p1[0];
            const ddy = p2[1] - p1[1];
            const l = Math.hypot(ddx, ddy) || 1;
            let nx = -ddy / l;
            let ny = ddx / l;
            if (ny > 0 || (ny === 0 && nx > 0)) { nx = -nx; ny = -ny; }
            const o = w * S * 0.28;
            const cut = Math.min(0.45, (w * S * 0.95) / l);
            line.setAttribute('x1', f1(p1[0] + ddx * cut + nx * o)); line.setAttribute('y1', f1(p1[1] + ddy * cut + ny * o));
            line.setAttribute('x2', f1(p2[0] - ddx * cut + nx * o)); line.setAttribute('y2', f1(p2[1] - ddy * cut + ny * o));
        };
        hi(a.hiUp, sh, e1, LW.up);
        hi(a.hiFore, e1, wr, LW.fore);
        const col = [flange[0] + tu[0] * 3, flange[1] + tu[1] * 3];
        setLine(a.collar, [col[0] + n[0] * 12, col[1] + n[1] * 12], [col[0] - n[0] * 12, col[1] - n[1] * 12]);
        /* joint 6: an ink notch on the lime collar, seen while it is on our side */
        const m = P(add(add(k.wr, mul(k.t, K.D6 * 0.5 + 3 / S)), mul(k.side, 12 / S)));
        a.mark.setAttribute('cx', f1(m[0])); a.mark.setAttribute('cy', f1(m[1]));
        a.mark.style.opacity = k.side[1] <= 0.05 ? '1' : '0';
        [sh, e1, wr].forEach((pt, i) => a.joints[i].setAttribute('transform', `translate(${f1(pt[0])} ${f1(pt[1])})`));
    }
    /* the wedge a pitch joint swept since the jog started (sampled, so it follows joint 1 as well) */
    function sweepPath(j, from, p) {
        if (!PITCH[j] || Math.abs(p[j] - from) < 0.2) return '';
        const n = 30;
        const r = (j === 1 ? 0.72 * K.A2 : j === 2 ? 0.62 * K.D4 : 1.6 * K.D6) * S;
        let c = null;
        const pts = [];
        for (let i = 0; i <= n; i++) {
            const v = p.slice();
            v[j] = from + ((p[j] - from) * i) / n;
            const k = fk(v);
            const [a, b] = j === 1 ? [k.sh, k.elb] : j === 2 ? [k.elb2, k.wr] : [k.wr, k.tcp];
            const pa = P(a);
            const pb = P(b);
            const ddx = pb[0] - pa[0];
            const ddy = pb[1] - pa[1];
            const l = Math.hypot(ddx, ddy);
            if (l < 1e-3) continue;
            c = pa;
            pts.push(`${f1(pa[0] + (ddx / l) * r)},${f1(pa[1] + (ddy / l) * r)}`);
        }
        return c && pts.length > 1 ? `M${f1(c[0])},${f1(c[1])} L${pts.join(' L')} Z` : '';
    }

    /* ---------- the marks on the strip (from MAP) ---------- */
    function place(node, r) {
        const [cx, cy, cw, ch] = MAP.crop;
        node.style.left = `${((r[0] - cx) / cw) * 100}%`;
        node.style.top = `${((r[1] - cy) / ch) * 100}%`;
        if (r[2] != null) node.style.width = `${(r[2] / cw) * 100}%`;
        if (r[3] != null) node.style.height = `${(r[3] / ch) * 100}%`;
    }
    function make(tag, cls, parent) {
        const n = document.createElement(tag);
        n.className = cls;
        parent.append(n);
        return n;
    }
    function hit(parent, t, v, r, label) {
        const b = make('button', 's12-hit', parent);
        b.type = 'button';
        b.tabIndex = -1;
        b.dataset.t = t;
        b.dataset.v = v;
        b.setAttribute('aria-label', label);
        make('span', 's12-fx', b);
        place(b, r);
        return b;
    }
    function build(root) {
        if (ui) return;
        el = root;
        const crop = root.querySelector('.s12-crop');
        const [cx, cy, cw, ch] = MAP.crop;
        crop.style.setProperty('--cx', cx);
        crop.style.setProperty('--cy', cy);
        crop.style.setProperty('--cw', cw);
        crop.style.setProperty('--ch', ch);
        crop.style.setProperty('--lamp-t', MAP.lampText);
        crop.style.setProperty('--ov-t', MAP.ovText);
        crop.dataset.noAdvance = '';                  // clicks on the strip never advance the deck
        ui = { crop, jog: {}, ring: {} };

        ui.lamp = make('span', 's12-lamp', crop);     // the lamp, redrawn in both states
        ui.lamp.setAttribute('aria-hidden', 'true');
        make('i', '', ui.lamp);
        ui.lampLabel = make('span', '', ui.lamp);
        ui.lampLabel.textContent = 'Jog locked';
        place(ui.lamp, MAP.lamp);
        ui.ov = make('span', 's12-ov', crop);         // the override set-point, redrawn
        ui.ov.setAttribute('aria-hidden', 'true');
        place(ui.ov, MAP.ovValue);
        ui.fe = make('span', 's12-fe', crop);         // the following-error limits (GVL_Params)
        ui.fe.innerHTML = '<i class="s12-fe__warn"><em>Warning</em><small>2°</small></i>'
            + '<i class="s12-fe__fault"><em>Fault</em><small>5°</small></i>';
        ui.fe.setAttribute('role', 'img');
        ui.fe.setAttribute('aria-label', 'Following error limits: warning above 2 degrees, fault above 5 degrees');
        place(ui.fe, MAP.feBand);

        const ovBox = [MAP.ovMinus[0], MAP.ovMinus[1], MAP.ovValue[0] + MAP.ovValue[2] - MAP.ovMinus[0], MAP.ovMinus[3]];
        for (const [key, r] of [['2+', MAP.jog['2+']], ['2-', MAP.jog['2-']], ['lamp', MAP.lamp], ['ov', ovBox]]) {
            ui.ring[key] = make('i', 's12-ring', crop);
            ui.ring[key].setAttribute('aria-hidden', 'true');
            place(ui.ring[key], r);
        }
        for (const key of Object.keys(MAP.jog)) {
            ui.jog[key] = hit(crop, 'jog', key, MAP.jog[key], `Jog J${key[0]} ${key[1] === '+' ? 'plus' : 'minus'}`);
        }
        ui.minus = hit(crop, 'ov', '-1', MAP.ovMinus, 'Speed override down');
        ui.plus = hit(crop, 'ov', '1', MAP.ovPlus, 'Speed override up');

        ui.permit = root.querySelector('.s12-permit');
        ui.need = root.querySelector('.s12-need[data-need="mode"]');
        ui.deg = root.querySelector('.s12-read__deg');
        ui.j = root.querySelector('.s12-read__j');
        ui.meter = root.querySelector('.s12-meter i');
        ui.vOv = root.querySelector('.s12-read__v b');
        ui.sweep = root.querySelector('.s12-sweep');
        ui.ghostG = root.querySelector('.s12-ghost');
        ui.arm = buildArm(root.querySelector('.s12-robot'), true);
        ui.ghost = buildArm(ui.ghostG, false);
    }

    /* ---------- state ---------- */
    const permitted = () => manualMode;     // Execute and the Maintenance login hold throughout, as captured
    function setManual(on) {
        manualMode = on;
        ui.need.classList.toggle('is-met', on);
        ui.lamp.classList.toggle('is-on', on);
        ui.lampLabel.textContent = on ? 'Jog allowed' : 'Jog locked';
        Deck.chip(ui.permit, on ? 'TRUE' : 'FALSE', on ? 'ok' : 'off');
    }
    function setOv(v) {
        ov = Math.round(clamp(v, 0.1, 1.0) * 10) / 10;
        ui.ov.textContent = ov.toFixed(1);
        ui.vOv.textContent = ov.toFixed(1);
        ui.meter.style.transform = `scaleX(${ov})`;
    }
    function setRings(list) {
        for (const [key, r] of Object.entries(ui.ring)) r.classList.toggle('is-on', list.includes(key));
    }
    function render() {
        drawArm(ui.arm, q);
        ui.ghostG.classList.toggle('is-on', !!ghost);
        if (ghost) drawArm(ui.ghost, ghost);
        ui.sweep.setAttribute('d', sweep ? sweepPath(sweep.j, sweep.from, q) : '');
        const v = Math.round(q[rj]);
        ui.j.textContent = `Joint ${rj + 1}, measured`;
        ui.deg.textContent = `${v < 0 ? '−' : ''}${Math.abs(v)}°`;
    }
    /* the look of step k, at once */
    function apply(k) {
        stopJog();
        const s = STATES[k];
        setManual(s.manual);
        setOv(s.ov);
        q = s.q.slice();
        ghost = s.from ? s.from.q.slice() : null;
        sweep = s.from ? { j: s.from.j, from: s.from.q[s.from.j] } : null;
        rj = 1;
        setRings(s.rings);
        ui.need.classList.toggle('is-blocked', s.blocked);
        render();
    }

    /* ---------- the jog: accelerate, run, decelerate (SMC_GroupJog2), at most 45° per press ---------- */
    const key = (j, dir) => `${j + 1}${dir > 0 ? '+' : '-'}`;
    function startJog(j, dir, end) {
        stopJog();
        ghost = q.slice();
        sweep = PITCH[j] ? { j, from: q[j] } : null;
        rj = j;
        jog = { j, dir, held: true, start: q[j], v: 0, end };
        ui.jog[key(j, dir)].classList.add('is-held');
        el.classList.add('s12-moving');
        if (!looping) {
            looping = true;
            ctx.loop((t, dt) => tick(Math.min(dt, 50) / 1000));
        }
    }
    function releaseJog() {
        if (!jog) return;
        jog.held = false;
        ui.jog[key(jog.j, jog.dir)].classList.remove('is-held');
    }
    function stopJog() {
        if (jog) ui.jog[key(jog.j, jog.dir)].classList.remove('is-held');
        jog = null;
        if (el) el.classList.remove('s12-moving');
    }
    function tick(dt) {
        if (!jog) { looping = false; return false; }
        const target = jog.held ? jog.dir * JOG.v * ov : 0;
        const dv = JOG.a * dt;
        jog.v = jog.v < target ? Math.min(target, jog.v + dv) : Math.max(target, jog.v - dv);
        let x = q[jog.j] + jog.v * dt;
        const [lo, hi] = RANGE[jog.j];
        if (Math.abs(x - jog.start) >= JOG.max) {
            x = jog.start + Math.sign(x - jog.start) * JOG.max;
            jog.held = false;
            jog.v = 0;
        }
        if (x <= lo || x >= hi) { x = clamp(x, lo, hi); jog.held = false; jog.v = 0; }
        q[jog.j] = x;
        if (!jog.held && jog.v === 0) {
            if (jog.end != null) q[jog.j] = jog.end;      // a scripted jog ends exactly on its value
            stopJog();
        }
        render();
        return true;
    }

    /* ---------- motion helpers ---------- */
    const quiet = () => Deck.static || Deck.instant || Deck.reduced;
    function press(node) {
        if (quiet() || !node) return;
        node.querySelector('.s12-fx').animate(
            [{ opacity: 0.95, transform: 'scale(.88)' }, { opacity: 0.75, transform: 'scale(.95)', offset: 0.35 },
                { opacity: 0, transform: 'scale(1)' }],
            { duration: 300, easing: 'cubic-bezier(.2,.8,.2,1)' });
    }
    function shake(node) {
        if (Deck.reduced || !node) return;
        node.animate(
            [{ transform: 'none' }, { transform: 'translateX(-8px)' }, { transform: 'translateX(7px)' },
                { transform: 'translateX(-5px)' }, { transform: 'translateX(3px)' }, { transform: 'none' }],
            { duration: 440, easing: 'ease-out' });
    }
    /* the lamp answers "still locked": its ring blinks twice and the lime ring around it pops */
    function blink() {
        if (Deck.reduced) return;
        ui.lamp.firstChild.animate([{ opacity: 1 }, { opacity: 0.1 }, { opacity: 1 }, { opacity: 0.1 }, { opacity: 1 }],
            { duration: 720, easing: 'linear' });
        ui.ring.lamp.animate([{ transform: 'scale(1.18)' }, { transform: 'none' }],
            { duration: 520, easing: 'cubic-bezier(.34,1.56,.64,1)' });
    }
    function refuse(k) {
        if (quiet()) return;
        press(ui.jog[k]);
        shake(ui.need);
        ui.need.classList.add('is-blocked');
        ui.ring.lamp.classList.add('is-on');
        blink();
    }

    /* ---------- the step animations (forward only) ---------- */
    function play(k) {
        const r = { k, ids: [] };
        run = r;
        const later = (ms, fn) => r.ids.push(ctx.later(fn, ms));
        const s = STATES[k];
        setRings([]);
        if (k === 1) {
            later(250, () => { refuse('2+'); setRings(s.rings); });
            later(900, () => { run = null; });
        } else if (k === 2) {
            later(150, () => { setManual(true); setRings(['lamp']); });
            later(1000, () => { setRings(s.rings); startJog(1, +1, s.q[1]); });
            later(2000, () => releaseJog());
            later(2300, () => { run = null; });
        } else if (k === 3) {
            setRings(['ov']);
            for (let i = 0; i < 7; i++) later(150 + i * 120, () => { press(ui.minus); setOv(ov - 0.1); });
            later(1150, () => { setRings(['2-', 'ov']); startJog(1, -1, s.q[1]); });
            later(1150 + 3333, () => releaseJog());
            later(1150 + 3333 + 300, () => { run = null; });
        }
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
        apply(k);
    }

    /* ---------- live controls ---------- */
    function onDown(e) {
        const b = e.target.closest && e.target.closest('.s12-hit');
        if (!b || !ui.crop.contains(b) || e.button !== 0) return;
        e.preventDefault();
        finish();
        const v = b.dataset.v;
        if (b.dataset.t === 'jog') {
            if (!permitted()) { refuse(v); return; }
            setRings([]);
            startJog(Number(v[0]) - 1, v[1] === '+' ? 1 : -1);
            try { b.setPointerCapture(e.pointerId); } catch (err) { /* not capturable */ }
        } else {
            press(b);
            setOv(ov + Number(v) * 0.1);
        }
    }
    function onUp() {
        if (jog && jog.end == null) releaseJog();
    }

    /* draw at once (overview, primed slide); the chip keeps its authored value until the slide runs */
    const root0 = document.querySelector('[data-slide="12"]');
    if (root0) {
        build(root0);
        setOv(1.0);
        render();
    }

    return {
        enter(root, c) {
            ctx = c;
            build(root);
            looping = false;
            ui.crop.addEventListener('pointerdown', onDown);
            addEventListener('pointerup', onUp);
            addEventListener('pointercancel', onUp);
            c.onLeave(() => {
                ui.crop.removeEventListener('pointerdown', onDown);
                removeEventListener('pointerup', onUp);
                removeEventListener('pointercancel', onUp);
            });
        },
        step(k, dir) {
            if (dir < 0 || k === 0 || quiet()) {
                cancel();
                apply(k);
                return;
            }
            finish();
            apply(k - 1);
            play(k);
        },
        leave() {
            cancel();
            stopJog();
            looping = false;
        },
    };
})());
