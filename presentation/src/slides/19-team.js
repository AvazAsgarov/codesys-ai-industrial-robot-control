/* 19 Team: confetti pops from the "team." swatch once per entry, as the swatch finishes its wipe.
   Deck.confetti itself plays nothing in ?static, with reduced motion, during a restore (arriving backward)
   or after the slide has been left. */
Deck.register(19, {
    enter(el) {
        if (typeof Deck.confetti !== 'function' || Deck.static || Deck.reduced || Deck.instant) return;
        const sw = el.querySelector('.s19-hl');
        if (!sw) return;
        // the swatch's layout box in stage px (offsets ignore the entrance transforms)
        let x = 0;
        let y = 0;
        for (let n = sw; n && n !== el; n = n.offsetParent) { x += n.offsetLeft; y += n.offsetTop; }
        const w = sw.offsetWidth;
        const h = sw.offsetHeight;
        // three small bursts along the swatch, left to right, following the wipe
        [[.2, 470], [.5, 530], [.8, 590]].forEach(([f, delay]) => {
            Deck.confetti(el, { x: x + w * f, y: y + h * .55, count: 36, spread: 140, power: .85, duration: 2400, delay });
        });
    },
});
