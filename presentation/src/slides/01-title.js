/* 01 Title: two live PLC chips. GVL_Bridge.eState goes IDLE -> EXECUTE, then GVL_Bridge.ePickStep runs the real
   pick cycle (E_PickStep, plc/src/Types/E_PickStep.st) at roughly the ~9 s pick cycle of the soft-PLC.
   Timers come from ctx (stopped by the engine on leave); the engine also puts the chips back to their authored
   values (IDLE / Idle, ring dot) on leave. */
(() => {
  const CYCLE = [
    ['WaitPart', 1300], ['StartTracking', 900], ['Approach', 900], ['Descend', 700], ['Grip', 700],
    ['Lift', 700], ['MoveToBin', 1600], ['Release', 600], ['Retract', 800],
  ];

  Deck.register(1, {
    enter(el, ctx) {
      const state = ctx.$('.t01-chip[data-key="state"]');
      const pick = ctx.$('.t01-chip[data-key="pick"]');

      if (Deck.static) {                    /* the final state: running, mid-pick */
        Deck.chip(state, 'EXECUTE', 'ok');
        Deck.chip(pick, 'Grip', 'ok');
        return;
      }

      let i = 0;
      const tick = () => {
        const [name, ms] = CYCLE[i];
        Deck.chip(pick, name, 'ok');
        i = (i + 1) % CYCLE.length;
        ctx.later(tick, ms);
      };
      ctx.later(() => {
        Deck.chip(state, 'EXECUTE', 'ok');
        ctx.later(() => { Deck.chip(pick, 'MoveReady', 'ok'); ctx.later(tick, 1100); }, 500);
      }, 2600);
    },
    leave() {},
    step() {},
  });
})();
