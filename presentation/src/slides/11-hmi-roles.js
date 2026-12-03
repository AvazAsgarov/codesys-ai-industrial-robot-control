/* 11 HMI: Roles. Step k logs role k in on the System-page crop, then lights it on the ladder:
   the role selector is pressed, the role's PIN key is tapped four times (the digit count fills as dots),
   Log in is pressed, GVL_HmiView.sUser switches and the role's slab and figure light (.is-lit).
   ~1.3 s per login; a click or key press during it finishes it. Backward, deep links and ?static set the
   state at once, so every step looks the same whichever way it is reached.
   Live: the keys, the role selector, Log in and Log out on the crop can be clicked to log in any role;
   as on the PLC, the PIN clears after every attempt and a wrong PIN logs out. */
Deck.register(11, (() => {
    /* Where the controls are on the System page, in px of the 1920 x 1080 capture: [left, top, width, height]
       (outer edge of each control's border). Measured on assets/hmi/system.png, the live WebVisu capture
       (assets/hmi/values.json). For a new capture, re-measure these lines. */
    const SHOT = [1920, 1080];
    const MAP = {
        crop: [142, 100, 880, 869],                   // the shown part: the left column, 8 px around its cards
        role: {
            1: [178, 198, 269, 66],                   // Operator (the capture shows it selected)
            2: [449, 198, 269, 66],                   // Maintenance
            3: [719, 198, 269, 66],                   // Engineer
        },
        keys: {                                       // one row, 62 x 67 px, 75.5 px apart
            1: [174, 415, 62, 67],
            2: [250, 415, 62, 67],
            3: [325, 415, 62, 67],
            4: [401, 415, 62, 67],
            5: [476, 415, 62, 67],
            6: [552, 415, 62, 67],
            7: [627, 415, 62, 67],
            8: [703, 415, 62, 67],
            9: [778, 415, 62, 67],
            0: [854, 415, 62, 67],
            C: [929, 415, 62, 67],
        },
        digits: [222, 624, 210, 74],                  // the "PIN digits typed" value "0 of 4" (covered by the dots)
        login: [615, 632, 181, 67],
        logout: [810, 632, 181, 67],
        unsel: [176, 196, 273, 72],                   // the Operator pill as unselected (from system_engineer.png)
    };
    const pct = (r) => [r[0] / SHOT[0] * 100, r[1] / SHOT[1] * 100, r[2] / SHOT[0] * 100, r[3] / SHOT[1] * 100];
    const PIN = { 1: '1111', 2: '2222', 3: '3333' };  // the public classroom demo PINs (README); never shown
    const USERS = ['Not logged in', 'Operator', 'Maintenance', 'Engineer'];
    const NAMES = ['', 'Operator', 'Maintenance', 'Engineer'];
    const T = { sel: 0, tap: 230, gap: 150, login: 880, lit: 1080 };   // login timeline, ms
    const NEXT_KEYS = new Set(['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter']);

    let el = null;
    let ui = null;          // built nodes
    let ctx = null;
    let at = 0;             // the engine's step = the logged-in role
    let sel = 0;            // the role shown on the selector
    let typed = '';         // the PIN typed live on the crop (never shown)
    let run = null;         // the login playing now: { k, ids }
    let manual = false;     // a live login is moving the deck: no replayed login animation
    let wrongId = 0;

    /* ---------- the marks on the crop, built once from MAP ---------- */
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
        const b = make('button', 's11-hit', parent);
        b.type = 'button';
        b.tabIndex = -1;
        b.dataset.t = t;
        b.dataset.v = v;
        b.setAttribute('aria-label', label);
        make('span', 's11-fx', b);
        make('span', 's11-rip', b);
        place(b, r);
        return b;
    }
    function build(root) {
        if (ui) return;
        const crop = root.querySelector('.s11-crop');
        const [cx, cy, cw, ch] = pct(MAP.crop);       // the CSS takes the crop in percent of the capture
        crop.style.setProperty('--cx', cx);
        crop.style.setProperty('--cy', cy);
        crop.style.setProperty('--cw', cw);
        crop.style.setProperty('--ch', ch);
        crop.dataset.noAdvance = '';                  // clicks on the crop never advance the deck
        /* the capture has Operator selected: when another role is, the Engineer capture's unselected Operator pill
           covers it (the two captures differ only in the selector) */
        const alt = crop.querySelector('.s11-alt');
        const [ux, uy, uw, uh] = pct(MAP.unsel);
        alt.style.clipPath = `inset(${uy}% ${100 - ux - uw}% ${100 - uy - uh}% ${ux}%)`;
        ui = { crop, alt, sel: {}, role: {}, key: {} };
        for (const r of [1, 2, 3]) {
            ui.sel[r] = make('i', 's11-sel', crop);
            ui.sel[r].setAttribute('aria-hidden', 'true');
            place(ui.sel[r], MAP.role[r]);
        }
        ui.dots = make('span', 's11-dots', crop);
        ui.dots.setAttribute('role', 'img');
        for (let i = 0; i < 4; i++) make('i', '', ui.dots);
        ui.wrong = make('b', 's11-wrong', ui.dots);
        ui.wrong.textContent = 'Wrong PIN';
        place(ui.dots, MAP.digits);
        for (const r of [1, 2, 3]) ui.role[r] = hit(crop, 'role', r, MAP.role[r], `Role ${NAMES[r]}`);
        for (const k of Object.keys(MAP.keys)) ui.key[k] = hit(crop, 'key', k, MAP.keys[k], k === 'C' ? 'Clear the PIN' : `Key ${k}`);
        ui.login = hit(crop, 'login', '', MAP.login, 'Log in');
        ui.logout = hit(crop, 'logout', '', MAP.logout, 'Log out');
        /* the numbered pins: 1 the role selector, 2 the keypad, 3 Log in (top-left corners) */
        [MAP.role[1], MAP.keys[1], MAP.login].forEach((r, i) => {
            const p = make('span', 's11-pin', crop);
            p.textContent = String(i + 1);
            p.setAttribute('aria-hidden', 'true');
            place(p, [r[0], r[1]]);
        });
        ui.chip = root.querySelector('.s11-user');
        ui.roles = [...root.querySelectorAll('.s11-role')];
        setDots(0);
    }

    /* ---------- state ---------- */
    function setSel(r) {
        for (const k of [1, 2, 3]) ui.sel[k].classList.toggle('is-sel', k === r);
        ui.alt.classList.toggle('is-on', r > 1);
    }
    function setDots(n) {
        ui.dots.dataset.n = String(n);
        ui.dots.setAttribute('aria-label', `PIN digits typed: ${n} of 4`);
    }
    function setChip(k) { Deck.chip(ui.chip, USERS[k], k ? 'ok' : 'off'); }
    /* the look of "logged in as role k": exactly what step k shows, however it was reached */
    function apply(k) {
        ui.roles.forEach((r) => r.classList.toggle('is-lit', Number(r.dataset.role) <= k));
        sel = k;
        setSel(k);
        typed = '';
        setDots(0);              // the PLC clears the PIN after every attempt (FB_HmiAccess)
        ui.dots.classList.remove('is-wrong');
        setChip(k);
    }

    /* ---------- motion ---------- */
    const quiet = () => Deck.static || Deck.instant || Deck.reduced;
    function press(node) {
        if (quiet() || !node) return;
        const ease = 'cubic-bezier(.2,.8,.2,1)';
        node.querySelector('.s11-fx').animate(
            [{ opacity: 0.95, transform: 'scale(.86)' }, { opacity: 0.8, transform: 'scale(.94)', offset: 0.35 },
                { opacity: 0, transform: 'scale(1)' }],
            { duration: 300, easing: ease });
        node.querySelector('.s11-rip').animate(
            [{ opacity: 0.55, transform: 'scale(.35)' }, { opacity: 0, transform: 'scale(1.5)' }],
            { duration: 420, easing: ease });
    }
    function pop(node) {
        if (quiet() || !node) return;
        node.animate([{ transform: 'scale(.9)' }, { transform: 'scale(1)' }],
            { duration: 320, easing: 'cubic-bezier(.34,1.56,.64,1)' });
    }

    /* one login, forward: selector, four taps, Log in, then the role lights */
    function login(k) {
        const r = { k, ids: [] };
        run = r;
        const later = (ms, fn) => r.ids.push(ctx.later(fn, ms));
        typed = '';
        setDots(0);
        ui.dots.classList.remove('is-wrong');
        later(T.sel, () => { sel = k; setSel(k); press(ui.role[k]); pop(ui.sel[k]); });
        for (let i = 0; i < 4; i++) {
            later(T.tap + i * T.gap, () => { press(ui.key[PIN[k][i]]); setDots(i + 1); });
        }
        later(T.login, () => { press(ui.login); setDots(0); });
        later(T.lit, () => { run = null; apply(k); });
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

    /* a click or a "next" key during a login finishes it instead of moving on (window capture, so the
       deck's own handlers never see it) */
    function onKeyCap(e) {
        if (!run || !NEXT_KEYS.has(e.key) || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return;
        e.preventDefault();
        e.stopPropagation();
        finish();
    }
    function onClickCap(e) {
        if (!run || e.button !== 0 || (e.target.closest && e.target.closest('[data-no-advance]'))) return;
        e.preventDefault();
        e.stopPropagation();
        finish();
    }

    /* ---------- live keypad ---------- */
    function goTo(k) {
        manual = true;
        try {
            if (k === at) apply(k); else Deck.go(11, k);
        } finally {
            manual = false;
        }
    }
    function wrongPin() {
        typed = '';
        setDots(0);
        ui.dots.classList.add('is-wrong');
        if (!Deck.reduced) {
            ui.dots.animate(
                [{ transform: 'none' }, { transform: 'translateX(-7px)' }, { transform: 'translateX(6px)' },
                    { transform: 'translateX(-4px)' }, { transform: 'translateX(3px)' }, { transform: 'none' }],
                { duration: 380, easing: 'ease-out' });
        }
        clearTimeout(wrongId);
        wrongId = ctx.later(() => ui.dots.classList.remove('is-wrong'), 1500);
    }
    function onHit(e) {
        const b = e.target.closest && e.target.closest('.s11-hit');
        if (!b || !ui.crop.contains(b)) return;
        finish();
        press(b);
        const v = b.dataset.v;
        switch (b.dataset.t) {
            case 'role':
                sel = Number(v);
                setSel(sel);
                pop(ui.sel[sel]);
                break;
            case 'key':
                ui.dots.classList.remove('is-wrong');
                if (v === 'C') typed = '';
                else if (typed.length < 4) typed += v;
                setDots(typed.length);
                break;
            case 'login': {
                /* nothing chosen on the selector: take the role whose demo PIN this is */
                const r = sel || Number(Object.keys(PIN).find((x) => PIN[x] === typed)) || 0;
                if (r && typed === PIN[r]) {
                    goTo(r);
                } else {                      /* a wrong PIN logs out (FB_HmiAccess); the selector keeps its role */
                    const keep = sel;
                    goTo(0);
                    sel = keep;
                    setSel(keep);
                    wrongPin();
                }
                break;
            }
            case 'logout':
                goTo(0);
                break;
            default:
        }
    }

    /* hover a lit role: the selector and the chip show it while the pointer is on it */
    function hoverRole(k, on) {
        if (run) return;
        setSel(on ? k : sel);
        setChip(on ? k : at);
    }

    if (document.querySelector('[data-slide="11"]')) build(document.querySelector('[data-slide="11"]'));

    return {
        enter(root, c) {
            el = root;
            ctx = c;
            build(root);
            at = 0;
            addEventListener('keydown', onKeyCap, true);
            addEventListener('click', onClickCap, true);
            ui.crop.addEventListener('click', onHit);
            const off = [];
            ui.roles.forEach((role) => {
                const who = role.querySelector('.s11-who');
                const k = Number(role.dataset.role);
                const over = () => { if (role.classList.contains('is-lit')) hoverRole(k, true); };
                const out = () => { if (role.classList.contains('is-lit')) hoverRole(k, false); };
                who.addEventListener('pointerenter', over);
                who.addEventListener('pointerleave', out);
                off.push(() => { who.removeEventListener('pointerenter', over); who.removeEventListener('pointerleave', out); });
            });
            c.onLeave(() => {
                removeEventListener('keydown', onKeyCap, true);
                removeEventListener('click', onClickCap, true);
                ui.crop.removeEventListener('click', onHit);
                off.forEach((f) => f());
            });
        },
        step(k, dir) {
            at = k;
            if (dir < 0 || k === 0 || manual || quiet()) {
                cancel();
                apply(k);
                return;
            }
            finish();          // a login still playing (several steps at once) ends first
            apply(k - 1);
            login(k);
        },
        leave() {               // the look stays while the slide fades out; enter() starts again from step 0
            cancel();
            clearTimeout(wrongId);
        },
    };
})());
