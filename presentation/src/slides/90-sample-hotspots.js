/* 90 Sample: hotspots. The engine drives the pins, the veil and the list (data-step);
   this hook only rolls the big step number. */
Deck.register(90, {
    step(k, dir, el) {
        const box = el.querySelector('.s90-count');
        const num = box.querySelector('b');
        const text = String(Math.max(k, 1)).padStart(2, '0');
        box.classList.toggle('is-idle', k === 0);
        if (num.textContent === text) return;
        num.textContent = text;
        if (Deck.instant || Deck.static || Deck.reduced) return;
        num.animate([{ transform: `translateY(${dir > 0 ? 60 : -60}%)`, opacity: 0 }, { transform: 'none', opacity: 1 }],
            { duration: 560, easing: 'cubic-bezier(.16,1,.3,1)' });
    },
});
