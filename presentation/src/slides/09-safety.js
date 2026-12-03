/* 09 Safety and alarms: the eState chip plays the PLC's reaction to each priority
   (P1 EXECUTE -> ABORTING -> ABORTED at once, P2 EXECUTE -> STOPPING -> STOPPED after the current part,
   P3 stays EXECUTE). On P2 the scene first comes back to colour, then drains slowly; P1 greys at once (CSS).
   Hovering the bin callout on P3 shows the one warning that changes the state: SUSPENDED.
   Restores, back steps and ?static set the final state at once. */
(function () {
  if (!window.Deck) return;

  var FINAL = { 0: ['EXECUTE', 'ok'], 1: ['ABORTED', 'alarm'], 2: ['STOPPED', 'warn'], 3: ['EXECUTE', 'ok'] };
  var pending = [];
  var drain = null;
  var at = 0;

  function chip(el, v, level) {
    if (!el) return;
    if (el.dataset.val === v && el.classList.contains('is-' + level)) return;
    Deck.chip(el, v, level);
  }

  function cancel() {
    pending.forEach(clearTimeout);
    pending = [];
    if (drain) { drain.cancel(); drain = null; }
  }

  Deck.register(9, {
    enter: function (el, ctx) {
      cancel();
      at = 0;
      var bin = el.querySelector('.s09-call--bin');
      var state = el.querySelector('.s09-state');
      if (!bin || Deck.static) return;
      var over = function () { if (at === 3) chip(state, 'SUSPENDED', 'warn'); };
      var out = function () { if (at === 3) chip(state, 'EXECUTE', 'ok'); };
      bin.addEventListener('pointerenter', over);
      bin.addEventListener('pointerleave', out);
      ctx.onLeave(function () {
        bin.removeEventListener('pointerenter', over);
        bin.removeEventListener('pointerleave', out);
      });
    },

    step: function (k, dir, el, ctx) {
      var state = el.querySelector('.s09-state');
      var grey = el.querySelector('.s09-img--grey');
      var from = at;
      at = k;
      cancel();
      var live = dir > 0 && !Deck.instant && !Deck.static && !Deck.reduced;
      if (!live || k === 0 || k === 3) {
        chip(state, FINAL[k][0], FINAL[k][1]);
        return;
      }
      chip(state, 'EXECUTE', 'ok');
      if (k === 1) {
        pending.push(ctx.later(function () { chip(state, 'ABORTING', 'alarm'); }, 160));
        pending.push(ctx.later(function () { chip(state, 'ABORTED', 'alarm'); }, 950));
      } else {
        // a new scenario: back to colour, then the line finishes its part and stops
        if (grey && grey.animate) {
          drain = grey.animate([
            { opacity: from === 1 ? 1 : 0 },
            { opacity: 0, offset: .14 },
            { opacity: 0, offset: .3 },
            { opacity: 1 }
          ], { duration: 2600, easing: 'ease-in-out' });
        }
        pending.push(ctx.later(function () { chip(state, 'STOPPING', 'warn'); }, 900));
        pending.push(ctx.later(function () { chip(state, 'STOPPED', 'warn'); }, 2500));
      }
    },

    leave: function () { cancel(); at = 0; }
  });
})();
