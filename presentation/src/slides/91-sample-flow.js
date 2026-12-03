/* 91 Sample: lane flow. Step k = the part has reached node k (0 conveyor ... 4 robot).
   Deck.flow() draws the wires and moves the part; the two chips follow the step. */
(function () {
    const PICK = ['StartTracking', 'Approach', 'Descend', 'Grip'];
    let flow = null;
    let timers = [];
    const clear = () => { timers.forEach(clearTimeout); timers = []; };

    Deck.register(91, {
        enter(el) {
            flow = flow ? flow.layout() : Deck.flow(el.querySelector('.s91-lanes'));
            flow.place(0);
        },
        step(k, dir, el) {
            clear();
            const pe1 = el.querySelector('[data-key="pe1"]');
            const pick = el.querySelector('[data-key="pick"]');
            Deck.chip(pe1, k >= 1 ? 'TRUE' : 'FALSE', k >= 1 ? 'ok' : 'off');
            el.querySelector('.part__tag').textContent = k >= 2 ? '#27 · can' : '#27';
            flow.go(k);
            if (k < 4) {
                Deck.chip(pick, 'WaitPart', 'off');
            } else if (Deck.instant || Deck.static) {
                Deck.chip(pick, 'Grip', 'ok');
            } else {
                /* the pick sequence ticks through its real E_PickStep values and ends on Grip */
                PICK.forEach((s, i) => timers.push(setTimeout(() => Deck.chip(pick, s, 'ok'), 450 + i * 620)));
            }
        },
        leave() {
            clear();
            if (flow) flow.stop();
        },
    });
})();
