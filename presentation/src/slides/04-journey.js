/* 04 The journey of one part.
   One clock drives everything: render(t) is a pure function of the time since the loop started, so live
   play, ?static, re-entry and the case cards all agree. Three real parts loop (ids from the recording that
   made the camera frames): #11 box ok -> TypeA, #12 jar rework -> Rework, #40 can scrap -> Scrap.
   The part (a cutout) rides the wires ON TOP of the nodes and docks in each node's well; the node lights,
   and only its PLC tag is open. The robot carries the part to its bin along an arc (a local motion path,
   on the same clock, instead of Deck.travel's tween) and drops it in; the bin's count rises.
   The PLC lane shows the part's record, E_PartState Captured -> ... -> Placed (FB_PartTracker).
   Only events (a part landing: count, the part left in the bin) are not a function of t.
   ?static and reduced motion: part #11 at "Bin choice"; the case cards switch the part there. */
(function () {
    'use strict';

    /* ---------- geometry (stage px, same numbers as the markup) ---------- */
    const DOCK = {                                   // the centre of each node's well
        conv: [494, 261], pe1: [725, 261], cam: [956, 261],
        yoloe: [956, 517], thx: [1187, 517], plc: [1418, 773], robot: [1418, 261],
    };
    const R = 16;                                    // corner radius of the free bend
    const HALF = 38;                                 // half the part box (76 px)
    const RACK_X = [1533, 1631, 1729];               // bin glyphs: left x per column, top y per row
    const RACK_Y = [215, 312];
    const BIN_HALF = 43;
    const FRAME_W = 431;
    const ST_X = [0, 137, 274, 411, 548, 685];       // record stations (track px); centres at +62
    const LIFT = 5;                                  // a current node rises 5 px (CSS)

    const CASES = [
        { id: 11, img: 'box_ok', cls: '0 · box', q: 'Ok', lvl: 'ok', bin: 'TypeA', row: 0 },
        { id: 12, img: 'jar_rework', cls: '1 · jar', q: 'Rework', lvl: 'warn', bin: 'Rework', row: 3 },
        { id: 40, img: 'can_scrap', cls: '2 · can', q: 'Scrap', lvl: 'alarm', bin: 'Scrap', row: 4 },
    ];
    const SRC = (c) => `assets/renders/parts/cutouts/${c.img}.png`;
    const NODES = ['conv', 'pe1', 'cam', 'yoloe', 'thx', 'plc', 'robot'];
    const DWELL = { conv: 550, pe1: 700, cam: 800, yoloe: 1250, thx: 1000, plc: 1150, robot: 1600 };
    /* when each node's PLC tag has the new part's value (dwell progress): its tag opens then */
    const READY = { conv: 0, pe1: .2, cam: .35, yoloe: .85, thx: .6, plc: .45, robot: 0 };
    const LEAD = 350;
    const FLY = 750;
    const DROP = 500;
    const REST = 850;
    const SPEED = .85;                               // px per ms along the wire
    const MIN_MOVE = 330;
    const START_DELAY = 1100;                        // let the entrance settle before the first part
    /* ePickStep during the robot's dwell (E_PickStep), then MoveToBin (fly), Release (drop), Retract (rest) */
    const PICK = [[0, 'StartTracking'], [.18, 'Approach'], [.38, 'Descend'], [.55, 'Grip'], [.72, 'Lift']];

    /* ---------- the wire route: orthogonal, sharp turns hidden under the nodes, one rounded free bend ---- */
    function buildRoute() {
        const P = [
            [...DOCK.conv, 'conv'], [...DOCK.pe1, 'pe1'], [...DOCK.cam, 'cam'], [...DOCK.yoloe, 'yoloe'],
            [...DOCK.thx, 'thx'], [DOCK.thx[0], DOCK.plc[1], null, R], [...DOCK.plc, 'plc'], [...DOCK.robot, 'robot'],
        ];
        let [cx, cy] = P[0];
        let d = `M${cx} ${cy}`;
        let len = 0;
        const at = { conv: 0 };
        for (let i = 1; i < P.length; i++) {
            const [x, y, stop, r] = P[i];
            if (r) {
                const [nx, ny] = P[i + 1];
                const ix = Math.sign(x - cx), iy = Math.sign(y - cy);
                const ox = Math.sign(nx - x), oy = Math.sign(ny - y);
                const ax = x - ix * r, ay = y - iy * r;
                const bx = x + ox * r, by = y + oy * r;
                const sweep = ix * oy - iy * ox > 0 ? 1 : 0;
                len += Math.hypot(ax - cx, ay - cy) + Math.PI * r / 2;
                d += ` L${ax} ${ay} A${r} ${r} 0 0 ${sweep} ${bx} ${by}`;
                cx = bx; cy = by;
            } else {
                len += Math.hypot(x - cx, y - cy);
                d += ` L${x} ${y}`;
                cx = x; cy = y;
            }
            if (stop) at[stop] = len;
        }
        return { d, len, at };
    }
    const ROUTE = buildRoute();

    /* ---------- one part's timeline ---------- */
    function buildCase(c, idx) {
        const ph = [];
        let t = LEAD;
        let from = 0;
        ph.push({ k: 'lead', t0: 0, dur: LEAD });
        NODES.forEach((s, i) => {
            const to = ROUTE.at[s];
            if (i > 0) {
                const dur = Math.max(MIN_MOVE, (to - from) / SPEED);
                ph.push({ k: 'move', s, from, to, t0: t, dur });
                t += dur;
            }
            ph.push({ k: 'dwell', s, at: to, t0: t, dur: DWELL[s] });
            t += DWELL[s];
            from = to;
        });
        ph.push({ k: 'fly', t0: t, dur: FLY }); t += FLY;
        ph.push({ k: 'drop', t0: t, dur: DROP }); t += DROP;
        ph.push({ k: 'rest', t0: t, dur: REST }); t += REST;
        const dw = {};
        ph.forEach((p, i) => { if (p.k === 'dwell') dw[p.s] = p; });
        const fly = ph.find((p) => p.k === 'fly');
        const drop = ph.find((p) => p.k === 'drop');
        /* E_PartState: the time each state is reached, relative to the part's start */
        const states = [
            dw.pe1.t0 + dw.pe1.dur * .35,            // Captured: PE1 edge, new udiPartId
            dw.yoloe.t0 + dw.yoloe.dur * .85,        // Identified: the vision result
            dw.plc.t0 + dw.plc.dur * .45,            // Decided: F_SelectBin
            dw.robot.t0 + dw.robot.dur * .02,        // Scheduled: the pick sequence takes it
            dw.robot.t0 + dw.robot.dur * .6,         // Picked: gripped
            drop.t0 + drop.dur * .7,                 // Placed: released into the bin
        ];
        const col = c.row % 3;
        const row = Math.floor(c.row / 3);
        const bx = RACK_X[col] + BIN_HALF;
        const by = RACK_Y[row];
        return Object.assign({}, c, {
            idx, ph, dw, fly, drop, states, T: t,
            binTop: row === 0,
            above: [bx, by - 20], settle: [bx, by + 31],
        });
    }

    const MODEL = CASES.map(buildCase);
    const LOOP = MODEL.reduce((a, c) => a + c.T, 0);
    const START = MODEL.map((c, i) => MODEL.slice(0, i).reduce((a, x) => a + x.T, 0));
    /* the ?static frame of case k: the part at "Bin choice", decided */
    const T_AT_PLC = (k) => START[k] + MODEL[k].dw.plc.t0 + MODEL[k].dw.plc.dur * .7;

    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
    const easeIO = (x) => (x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2);
    const easeOut = (x) => 1 - Math.pow(1 - x, 3);
    const easeIn = (x) => x * x * x;
    const lerp = (a, b, u) => a + (b - a) * u;

    function locate(t) {
        t = Math.max(0, t);
        const n = Math.floor(t / LOOP);
        let lt = t - n * LOOP;
        let ci = 0;
        while (ci < MODEL.length - 1 && lt >= MODEL[ci].T) { lt -= MODEL[ci].T; ci++; }
        const C = MODEL[ci];
        let pi = C.ph.findIndex((p) => lt < p.t0 + p.dur);
        if (pi < 0) pi = C.ph.length - 1;
        const p = C.ph[pi];
        return { n, ci, C, lt, pi, p, u: clamp((lt - p.t0) / p.dur, 0, 1) };
    }
    /* progress of the dwell at node s: -1 before, 0..1 during, 2 after */
    function prog(L, s) {
        const d = L.C.dw[s];
        if (L.lt < d.t0) return -1;
        if (L.lt >= d.t0 + d.dur) return 2;
        return (L.lt - d.t0) / d.dur;
    }

    /* ---------- DOM ---------- */
    const S = { el: null, live: false, t0: 0, cache: new Map(), ready: false, epoch: 0, landed: '', counts: [0, 0, 0, 0, 0, 0], still: 0 };

    function bind(el) {
        const q = (s) => el.querySelector(s);
        const qa = (s) => [...el.querySelectorAll(s)];
        S.el = el;
        S.nodes = {};
        NODES.forEach((n) => {
            const node = q(`.j-node[data-node="${n}"]`);
            S.nodes[n] = { el: node, port: node.querySelector('.j-port'), chip: node.querySelector('.chip') };
        });
        S.cases = qa('.j-case');
        S.frame = q('.j-frame');
        S.raws = qa('.j-raw');
        S.ovls = qa('.j-ovl');
        S.wipe = q('.j-wipe');
        S.wipeIn = q('.j-wipe__in');
        S.scan = q('.j-scan');
        S.flash = q('.j-flash');
        S.frameTag = q('.j-frame__tag');
        S.rec = q('.j-rec');
        S.recId = q('.j-rec__id');
        S.recPill = q('.j-rec__pill');
        S.recFill = q('.j-rec__fill');
        S.sts = qa('.j-st');
        S.trail = q('.j-trail');
        S.part = q('.j-part');
        S.partImg = q('.j-part__img');
        S.shadow = q('.j-part__shadow');
        S.fronts = qa('.j-rack--front .j-bin');
        S.cnts = qa('.j-cnt');
        S.peeks = qa('.j-peek');
        S.ambient = qa('.ic-conveyor, .ic-lens-scan, .ic-plc');
        S.trail.setAttribute('d', ROUTE.d);
        S.trail.style.strokeDasharray = `${ROUTE.len} ${ROUTE.len}`;
        /* the parts left in the bins: same box and scale as the travelling part when it settles */
        S.peeks.forEach((im, i) => {
            const col = i % 3, row = Math.floor(i / 3);
            const x = RACK_X[col] + BIN_HALF, y = RACK_Y[row] + 31;
            im.style.transform = `translate(${x - HALF}px, ${y - HALF}px) scale(.7)`;
            im.style.zIndex = row === 0 ? '5' : '7';
        });
        S.cases.forEach((b) => b.addEventListener('click', () => pick(+b.dataset.case)));
        S.ready = true;
    }

    function put(key, v, fn) {
        if (S.cache.get(key) === v) return false;
        S.cache.set(key, v);
        fn(v);
        return true;
    }
    /* PLC tags: the engine writes the value (no .chip--tick: its background-colour flash crashed Chrome's
       renderer on this slide after ~20 s of fast updates); the tick here is a transform-only pop */
    function chip(el, key, val, lvl) {
        put(key, `${val}|${lvl}`, () => {
            if (window.Deck && typeof Deck.chip === 'function') {
                Deck.chip(el, val, lvl);
            } else {
                el.classList.remove('is-ok', 'is-warn', 'is-alarm', 'is-off');
                el.classList.add('is-' + lvl);
                el.dataset.val = val;
                const box = el.querySelector('.chip__val');
                if (box) box.textContent = val;
            }
            if (S.live && el.parentNode.classList.contains('is-open')) {
                el.classList.remove('is-tick');
                void el.offsetWidth;                                  // restart the pop
                el.classList.add('is-tick');
            }
        });
    }
    function cls(el, key, name, on) { put(key + ':' + name, !!on, (v) => el.classList.toggle(name, v)); }
    const binLvl = (c) => (c.row <= 2 ? 'ok' : c.lvl);

    /* ---------- render the whole slide at loop time t ---------- */
    function render(t) {
        const L = locate(t);
        const C = L.C;
        const prev = MODEL[(L.ci + MODEL.length - 1) % MODEL.length];   // the registers hold the last part's values
        const P = {};
        NODES.forEach((s) => { P[s] = prog(L, s); });
        const robotBusy = P.robot >= 0;                                 // the robot keeps the part to the bin
        const here = (s) => (s === 'robot' ? robotBusy && L.p.k !== 'rest' : P[s] >= 0 && P[s] <= 1);
        let cur = 'conv';                                               // the tag that is open: the newest value
        NODES.forEach((s) => { if (P[s] === 2 || P[s] >= READY[s]) cur = s; });

        /* which part runs */
        S.cases.forEach((e, i) => cls(e, 'case' + i, 'is-now', i === L.ci));

        /* nodes: lit while the part is there; the current node's tag is open */
        NODES.forEach((n) => {
            const N = S.nodes[n];
            cls(N.el, 'n-' + n, 'is-here', here(n));
            cls(N.el, 'n-' + n, 'is-done', P[n] === 2 && !(n === 'robot' && L.p.k !== 'rest'));
            cls(N.port, 'p-' + n, 'is-open', n === cur);
        });

        /* PLC tags (a register keeps the last part's value until the new one arrives) */
        const N = S.nodes;
        chip(N.conv.chip, 'conv', '100.0', 'ok');
        const blocked = P.pe1 > .2 && P.pe1 < .85;
        chip(N.pe1.chip, 'pe1', blocked ? 'TRUE' : 'FALSE', blocked ? 'ok' : 'off');
        chip(N.cam.chip, 'cam', String(C.id), 'ok');
        const got = (s) => P[s] === 2 || P[s] >= READY[s];
        chip(N.yoloe.chip, 'yoloe', got('yoloe') ? C.cls : prev.cls, 'ok');
        const q = got('thx') ? C : prev;
        chip(N.thx.chip, 'thx', q.q, q.lvl);
        const b = got('plc') ? C : prev;
        chip(N.plc.chip, 'plc', b.bin, binLvl(b));
        let step = 'WaitPart';
        if (L.p.k === 'dwell' && L.p.s === 'robot') PICK.forEach(([u, s]) => { if (L.u >= u) step = s; });
        else if (L.p.k === 'fly') step = 'MoveToBin';
        else if (L.p.k === 'drop') step = 'Release';
        else if (L.p.k === 'rest' && L.u < .5) step = 'Retract';
        chip(N.robot.chip, 'robot', step, step === 'WaitPart' ? 'off' : 'ok');

        /* camera frame: the capture flashes in; YOLOE's mask wipes across it while YOLOE reads it */
        const captured = P.cam === 2 || P.cam >= .35;
        const shown = captured ? C : prev;
        put('frame', shown.idx, (v) => {
            S.raws.forEach((im, i) => im.classList.toggle('is-shown', i === v));
            S.ovls.forEach((im, i) => im.classList.toggle('is-shown', i === v));
            S.frameTag.textContent = '#' + MODEL[v].id;
            if (captured && S.live) S.flash.animate([{ opacity: .85 }, { opacity: 0 }], { duration: 420, easing: 'ease-out' });
        });
        cls(S.frame, 'frame', 'is-old', !captured);
        let wp = 1;
        if (captured) wp = P.yoloe < 0 ? 0 : (P.yoloe === 2 ? 1 : clamp((P.yoloe - .08) / .72, 0, 1));
        put('wipe', Math.round(wp * 1000), () => {
            const x = (wp - 1) * FRAME_W;
            S.wipe.style.transform = `translateX(${x}px)`;
            S.wipeIn.style.transform = `translateX(${-x}px)`;
            S.scan.style.transform = `translateX(${wp * FRAME_W}px)`;
            S.scan.style.opacity = wp > 0 && wp < 1 ? '1' : '0';
        });

        /* the part record: the lime disc glides to the newest state */
        let k = -1;
        C.states.forEach((ts, i) => { if (L.lt >= ts) k = i; });
        cls(S.rec, 'rec', 'is-empty', k < 0);
        put('recid', k < 0 ? '' : String(C.id), (v) => { if (v) S.recId.textContent = '#' + v; });
        S.sts.forEach((e, i) => {
            cls(e, 'st' + i, 'is-done', i < k);
            cls(e, 'st' + i, 'is-now', i === k);
        });
        const g = k <= 0 ? 1 : easeOut(clamp((L.lt - C.states[k]) / 420, 0, 1));
        const px = k < 0 ? 0 : lerp(ST_X[Math.max(0, k - 1)], ST_X[k], g);
        put('pill', Math.round(px * 10), () => {
            S.recPill.style.transform = `translateX(${px.toFixed(1)}px)`;
            S.recFill.style.transform = `scaleX(${(px / ST_X[5]).toFixed(4)})`;
        });

        /* bins: the target lights once the PLC has decided; a landing counts (an event, once per pass) */
        S.fronts.forEach((f, i) => cls(f, 'bin' + i, 'is-current', i === C.row && k >= 2));
        if (L.p.k === 'rest' || (L.p.k === 'drop' && L.u >= .7)) {
            const key = `${S.epoch}:${L.n}:${L.ci}`;
            if (S.live && S.landed !== key) { S.landed = key; land(C); }
        }

        /* the travelling part */
        put('img', L.ci, () => { S.partImg.src = SRC(C); });
        let x, y, sc = 1, sh = 1, z = 5;
        const lift = (s, u) => -LIFT * easeOut(clamp(u * C.dw[s].dur / 380, 0, 1));
        if (L.p.k === 'lead') {
            [x, y] = DOCK.conv; sc = easeOut(L.u); sh = L.u;
        } else if (L.p.k === 'move') {
            const pt = S.trail.getPointAtLength(L.p.from + (L.p.to - L.p.from) * easeIO(L.u));
            x = pt.x; y = pt.y;
        } else if (L.p.k === 'dwell') {
            [x, y] = DOCK[L.p.s];
            y += lift(L.p.s, L.u);
            if (L.p.s === 'robot') y -= 16 * easeOut(clamp((L.u - .72) / .28, 0, 1));   // Lift
        } else if (L.p.k === 'fly') {
            const x0 = DOCK.robot[0], y0 = DOCK.robot[1] - LIFT - 16;
            const [x2, y2] = C.above;
            const cx = (x0 + x2) / 2, cy = Math.min(y0, y2) - 34;
            const u = easeIO(L.u);
            x = (1 - u) * (1 - u) * x0 + 2 * (1 - u) * u * cx + u * u * x2;
            y = (1 - u) * (1 - u) * y0 + 2 * (1 - u) * u * cy + u * u * y2;
            sc = lerp(1, .78, u); sh = 1 - u;
            if (!C.binTop) z = 7;
        } else {
            const u = L.p.k === 'drop' ? easeIn(L.u) : 1;
            x = C.above[0];
            y = lerp(C.above[1], C.settle[1], u);
            sc = lerp(.78, .7, u); sh = 0;
            if (!C.binTop) z = 7;
        }
        S.part.style.transform = `translate(${(x - HALF).toFixed(1)}px, ${(y - HALF).toFixed(1)}px) scale(${sc.toFixed(3)})`;
        put('z', z, (v) => { S.part.style.zIndex = String(v); });
        put('sh', Math.round(sh * 100), () => { S.shadow.style.opacity = sh.toFixed(2); });
        /* hand over to the part left in the bin at the end of the rest */
        put('pv', L.p.k === 'rest' && L.u > .9 ? 0 : 1, (v) => { S.part.style.opacity = String(v); });

        /* the trail: drawn up to where the part is, gone when the next part starts */
        let Lp = ROUTE.len;
        if (L.p.k === 'lead') Lp = 0;
        else if (L.p.k === 'move') Lp = L.p.from + (L.p.to - L.p.from) * easeIO(L.u);
        else if (L.p.k === 'dwell') Lp = L.p.at;
        S.trail.style.strokeDashoffset = String(ROUTE.len - Lp);
        put('trailop', L.p.k === 'rest' ? Math.round((1 - clamp(L.u / .8, 0, 1)) * 100) : 100, (v) => {
            S.trail.style.opacity = String(v / 100);
        });
    }

    /* a part lands in its bin: the count rises, the part stays in the bin */
    function land(C) {
        const i = C.row;
        S.counts[i] += 1;
        const cnt = S.cnts[i];
        cnt.textContent = String(S.counts[i]);
        const f = S.fronts[i];
        f.classList.add('has-n');
        f.classList.remove('is-hit');
        void f.offsetWidth;                                        // restart the pop
        f.classList.add('is-hit');
        const im = S.peeks[i];
        im.src = SRC(C);
        im.classList.add('is-on');
    }
    function clearBins() {
        S.counts = [0, 0, 0, 0, 0, 0];
        S.landed = '';
        S.cnts.forEach((c) => { c.textContent = '0'; });
        S.fronts.forEach((f) => f.classList.remove('has-n', 'is-hit'));
        S.peeks.forEach((im) => { im.classList.remove('is-on'); im.removeAttribute('src'); });
    }

    /* ---------- lifecycle ---------- */
    function setAmbient(on) { S.ambient.forEach((e) => e.classList.toggle('ic-live', on)); }

    function still(k) {                                           // a part at "Bin choice", no motion
        S.still = k;
        S.cache.clear();
        render(T_AT_PLC(k));
    }

    function pick(k) {
        if (!S.ready) return;
        if (S.live) {
            const now = performance.now();
            const n = Math.floor(Math.max(0, now - S.t0) / LOOP);
            S.epoch += 1;
            S.t0 = now - (n * LOOP + START[k]);
            return;
        }
        still(k);
    }

    function stop() {
        S.live = false;
        if (S.ready) setAmbient(false);
    }

    function start(el, ctx) {
        if (!S.ready || S.el !== el) bind(el);
        stop();
        clearBins();
        S.cache.clear();
        const isStatic = (window.Deck && Deck.static) || document.documentElement.classList.contains('static');
        const reduced = (window.Deck && Deck.reduced) || matchMedia('(prefers-reduced-motion: reduce)').matches;
        if (isStatic || reduced) { still(0); return; }
        S.live = true;
        setAmbient(true);
        S.t0 = performance.now() + (window.Deck && Deck.instant ? 300 : START_DELAY);
        render(0);
        ctx.loop(() => {
            if (!S.live) return false;
            render(performance.now() - S.t0);
            return true;
        });
    }

    Deck.register(4, {
        enter(el, ctx) { start(el, ctx); },
        step() {},
        leave() {
            stop();
            if (S.ready) { clearBins(); still(0); }               // back to the authored frame
        },
    });
})();
