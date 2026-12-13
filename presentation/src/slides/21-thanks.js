/* 21 Thank you.
   - GVL_Bridge.eState shows COMPLETING on entry and rolls to COMPLETE once "you." has landed (the authored
     value is COMPLETE, so ?static, reduced motion and restores show the end state at once; the engine puts it
     back on leave).
   - The QR: a click glides it to the middle of the stage at 800 px over a putty veil; a click on it or the
     veil, or Esc, closes it. Clicks there never advance the deck ([data-no-advance]). */
Deck.register(21, (() => {
    const ZOOM = 800 / 512;      // the paper box: 512 -> 800 px (the code inside: 444 -> about 694 px)
    let root = null;
    let qr = null;

    function setOpen(on) {
        if (!root || !qr) return;
        if (on) {
            /* stage px from the layout (offsets ignore the stage scale): the box centre -> the safe-area centre */
            const card = qr.offsetParent;
            const cx = card.offsetLeft + qr.offsetLeft + qr.offsetWidth / 2;
            const cy = card.offsetTop + qr.offsetTop + qr.offsetHeight / 2;
            qr.style.setProperty('--qx', `${Math.round(960 - cx)}px`);
            qr.style.setProperty('--qy', `${Math.round((72 + 996) / 2 - cy)}px`);
        }
        root.classList.toggle('is-qr', on);
        qr.setAttribute('aria-expanded', String(on));
    }
    const isOpen = () => !!root && root.classList.contains('is-qr');

    function onClick(e) {
        if (e.button !== 0) return;
        const t = e.target;
        if (t.closest('.t21-qr')) setOpen(!isOpen());
        else if (t.closest('.t21-veil')) setOpen(false);
    }
    /* capture, so the deck's own Esc (help, blank, laser) does not also run while the QR is open */
    function onKey(e) {
        if (e.key === 'Escape' && isOpen()) {
            e.preventDefault();
            e.stopPropagation();
            setOpen(false);
        } else if ((e.key === 'Enter' || e.key === ' ') && e.target === qr) {
            e.preventDefault();
            e.stopPropagation();
            setOpen(!isOpen());
        }
    }

    return {
        enter(el, ctx) {
            root = el;
            qr = el.querySelector('.t21-qr');
            setOpen(false);
            el.addEventListener('click', onClick);
            addEventListener('keydown', onKey, true);
            ctx.onLeave(() => {
                el.removeEventListener('click', onClick);
                removeEventListener('keydown', onKey, true);
            });

            const chip = el.querySelector('.t21-chip');
            if (!chip || Deck.static || Deck.reduced || Deck.instant) return;
            Deck.chip(chip, 'COMPLETING', 'ok');               // flushed quietly right after enter()
            ctx.later(() => Deck.chip(chip, 'COMPLETE', 'ok'), 1500);
        },
        step() {},
        leave() {
            setOpen(false);
        },
    };
})());
