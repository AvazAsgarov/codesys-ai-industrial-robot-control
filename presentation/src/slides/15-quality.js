/* Slide 15: quality with THX-02. Visual state is pure CSS on .is-on; this script only moves the numbers,
   through the engine's counters (E1): every .s15-num has data-count-to = its step-0 value, so the engine
   counts it up from 0 on entry (plain count for the accuracies, roll for the whole counts).
   data-a = crop only (steps 0-1), data-b = + reference + new defect criteria (step 2).
   Values: experiments/results/quality_thx02_{401,402}.json (before) and quality_thx02_ref_{401,402}.json (after).
   Engine order: enter, then step(0..k, +1) replayed with Deck.instant (set at once), then the entry count;
   a click calls step(k, dir) and Deck.count rolls from the shown value to the new one. Leaving puts the
   authored values back (engine). */
Deck.register(15, (() => {
  const valueAt = (n, k) => parseFloat(k >= 2 ? n.dataset.b : n.dataset.a);
  /* without the engine helper (older engine): write the value */
  const count = (n, to, o) => (Deck.count ? Deck.count(n, to, o) : (n.textContent = String(to)));

  return {
    enter() {},
    leave() {},
    step(k, dir, el) {
      const acc = [...el.querySelectorAll('.s15-acc__num')];
      const outs = [...el.querySelectorAll('.s15-count .s15-num')];
      [...acc, ...outs].forEach((n) => {
        const to = valueAt(n, k);
        if (Deck.instant || Deck.static) {        /* restore: final value at once (the entry count follows) */
          n.dataset.target = to;
          count(n, to);
          return;
        }
        if (+n.dataset.target === to) return;      /* steps 0 <-> 1 change no number */
        n.dataset.target = to;
        /* in step with the lime bars (.3 s delay, 1.1 s): accuracies first, then the verdict counts */
        const a = acc.indexOf(n);
        count(n, to, { dur: 1100, delay: a >= 0 ? 300 + a * 80 : 480 + outs.indexOf(n) * 80 });
      });
    },
  };
})());
