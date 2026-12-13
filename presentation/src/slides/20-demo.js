/* 20 Live demo: the rail follows the hand-over. Step 0 lights EXECUTE (data-state: the system runs, live);
   the click glides the lime pill on to COMPLETE while the footage sinks into the putty (CSS).
   The engine reads a slide's state once, on entry, so the step drives the rail's pill here. It runs in a
   microtask: on a deep link or a backward entry the engine places the rail after the step replay. */
(() => {
  const AT = ['Execute', 'Complete'];       // the rail state after 0 / 1 clicks

  function railTo(name, instant) {
    const rail = document.querySelector('.deck-rail');
    const pill = rail && rail.querySelector('.rail-pill');
    const states = rail ? [...rail.querySelectorAll('.rail-state')] : [];
    const si = states.findIndex((e) => (e.dataset.state || '').toLowerCase() === name.toLowerCase());
    if (!pill || si < 0) return;              // another rail: leave it to the engine
    const parts = [...pill.querySelectorAll('i')];
    if (instant) {
      [...states, ...parts].forEach((e) => e.getAnimations().forEach((a) => a.cancel()));
      pill.classList.add('no-anim');
    }
    states.forEach((e, k) => {
      e.classList.toggle('is-past', k < si);
      e.classList.toggle('is-now', k === si);
    });
    rail.querySelectorAll('.rail-link').forEach((l, k) => l.classList.toggle('is-past', k < si));
    const s = states[si];
    pill.style.setProperty('--x', s.offsetLeft + 'px');
    pill.style.setProperty('--w', s.offsetWidth + 'px');
    pill.style.setProperty('--sx', String(Math.max(0, (s.offsetWidth - 32) / 100)));
    pill.classList.add('is-on');
    if (instant) {
      void pill.offsetWidth;
      pill.classList.remove('no-anim');
    }
  }

  Deck.register(20, {
    step(k, dir) {
      if (k === 0 && dir > 0) return;         // entering: the engine lights EXECUTE itself
      const instant = Deck.instant || Deck.static || Deck.reduced;
      const name = AT[Math.min(k, AT.length - 1)];
      queueMicrotask(() => { if (Deck.slide === 20) railTo(name, instant); });
    },
  });
})();
