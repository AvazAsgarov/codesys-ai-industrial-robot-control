// Slide 17: the udiFeedbackSeq chip counts bridge cycles live (one per 20 ms cycle, redrawn 10 times a
// second). Views, hotspots and tabs follow the engine's .is-on classes in CSS. The engine resets the chip
// to its authored value on leave and stops the ctx timer.
Deck.register(17, (() => {
  const START = 41250;   // the authored value in the HTML (shown in ?static)
  const CYCLE_MS = 20;   // bridge cycle, config/twin.yaml bridge_period_s

  const fmt = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, ' ');

  return {
    enter(el, ctx) {
      const chip = ctx.$('.t17-live');
      if (!chip || Deck.static) return;
      const t0 = performance.now();
      ctx.every(() => { chip.dataset.val = fmt(START + Math.floor((performance.now() - t0) / CYCLE_MS)); }, 100);
    },
    leave() {},
    step() { /* the CSS derives everything from .is-on, in both directions */ },
  };
})());
