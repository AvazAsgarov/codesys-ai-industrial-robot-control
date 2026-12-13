/* 02 What we built: the run's dots fill as the 78 rolls.
   The engine rolls .s02-num (data-count-to, data-count-delay, data-count-dur, expo out) from the moment the
   slide is entered; this follows the same clock and lights one dot per counted part. The dots of the three
   bins (A 30, B 23, C 25) are interleaved in proportion, so the three rows grow together and end together.
   The HTML is the final look (every dot on), so ?static, a backward arrival and reduced motion need nothing. */
Deck.register(2, {
    enter(el, ctx) {
        if (Deck.static || Deck.instant || Deck.reduced) return;
        const box = el.querySelector('.s02-dots');
        const num = el.querySelector('.s02-num');
        if (!box || !num) return;

        /* one fill order for all 78 dots: each row's k-th dot sits at (k + .5) / rowLength of the way */
        const order = [];
        box.querySelectorAll('.s02-row').forEach((row) => {
            const dots = [...row.querySelectorAll('i')];
            dots.forEach((d, k) => order.push({ d, at: (k + 0.5) / dots.length }));
        });
        order.sort((a, b) => a.at - b.at);

        const total = order.length;
        const to = parseFloat(num.dataset.countTo) || total;
        const delay = parseFloat(num.dataset.countDelay) || 0;
        const dur = parseFloat(num.dataset.countDur) || 1200;
        const t0 = performance.now() + delay;
        let lit = 0;

        const reset = () => {
            box.classList.remove('is-counting');
            order.forEach((o) => o.d.classList.remove('is-lit'));
        };
        box.classList.add('is-counting');
        ctx.onLeave(reset);
        ctx.loop(() => {
            const p = Math.min(Math.max((performance.now() - t0) / dur, 0), 1);
            const v = p >= 1 ? to : to * (1 - Math.pow(2, -10 * p));       // the engine's expo out
            const n = p >= 1 ? total : Math.min(total, Math.floor(v / to * total));  // the shown whole number
            while (lit < n) order[lit++].d.classList.add('is-lit');
            if (p >= 1) {
                ctx.later(reset, 600);                                          // let the last pops settle
                return false;
            }
            return true;
        });
    },
});
