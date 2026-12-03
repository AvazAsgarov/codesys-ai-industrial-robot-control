/* Slide 08 · Which bin? F_SelectBin (plc/src/Process/F_SelectBin.st) as a tree a part rides through.
   The presenter picks one of nine parts (type x quality) and, optionally, what goes wrong upstream; the five
   click-steps drop five scripted parts the same way; step 6 slides the sorting film over the tree and its
   video clock drives eTargetBin, the lit bin and the twin's bin counts.
   step(k) always ends in the same state ("after k parts"), forward or backward. A single live forward click,
   or a pick, plays the ride: Deck.travel along the wires, each question lights and prints its answer,
   eTargetBin rolls, the part drops into its bin and the bin's count rolls +1. */
(function () {
  'use strict';

  var GX = 880;                         // the spine: the question sockets
  var NODE_Y = [0, 240, 400, 560];      // question centres 1..3
  var MOUTH = 712;                      // where every route ends (a bin's rim)
  var REST = 748;                       // a part lying in its bin
  var HALF = 40;                        // the rider box is 80 x 80
  var LIFT = 92 / 68;                   // picker cutout size / rider cutout size
  var BX = { A: 216, B: 480, C: 744, R: 1176, S: 1440, Q: 1704 };
  var BINS = ['A', 'B', 'C', 'R', 'S', 'Q'];
  var TYPES = ['box', 'jar', 'can'];
  var QUALS = ['ok', 'rework', 'scrap'];
  var E_QUALITY = ['Ok', 'Rework', 'Scrap'];
  var Q_LEVEL = { Ok: 'ok', Rework: 'warn', Scrap: 'alarm', Unknown: 'off' };
  var CLASS_TO_BIN = ['A', 'B', 'C'];   // GVL_Params.aClassToBin = [TypeA, TypeB, TypeC]
  var E_BIN = { A: 'TypeA', B: 'TypeB', C: 'TypeC', R: 'Rework', S: 'Scrap', Q: 'Quarantine' };
  var NAME_TO_BIN = { TypeA: 'A', TypeB: 'B', TypeC: 'C', Rework: 'R', Scrap: 'S', Quarantine: 'Q' };
  var BIN_LEVEL = { A: 'ok', B: 'ok', C: 'ok', R: 'warn', S: 'alarm', Q: 'warn' };
  var DEADLINE = 2500;                  // GVL_Params.tDecisionDeadline = T#2S500MS
  var TICKS = 25;                       // one tick per 0.1 s

  // The five scripted parts, in click order (m: what goes wrong upstream).
  var SCRIPT = [
    { t: 0, q: 0, m: {} },                  // a good box            -> TypeA
    { t: 1, q: 1, m: {} },                  // a stained jar         -> Rework
    { t: 2, q: 2, m: {} },                  // a burnt can           -> Scrap
    { t: 1, q: 0, m: { novision: 1 } },     // no vision result      -> Quarantine
    { t: 2, q: 0, m: { late: 1 } }          // THX-02 past 2.5 s     -> the rule: TypeC
  ];
  var EXCLUSIVE = { novision: 'lowconf', lowconf: 'novision', unsure: 'late', late: 'unsure' };

  /* ---------- the PLC logic ---------- */
  // ST_PartRecord as it is when FB_PartTracker calls Decide: either the AI decision arrived (source Ai), or
  // tDecisionDeadline passed first (source Fallback, eQuality := Unknown).
  function record(p) {
    var m = p.m || {};
    var late = !!m.late;
    return {
      xVisionValid: !m.novision,
      confLow: !m.novision && !!m.lowconf,          // rConfidence < rConfThreshold (0.6)
      usiClass: p.t,
      eDecisionSource: late ? 'Fallback' : 'Ai',
      xIdentReliable: !m.unsure,
      eQuality: late ? 'Unknown' : E_QUALITY[p.q]
    };
  }
  // F_SelectBin, branch for branch; node = the question that decides, a1 = what question 1 answers
  function selectBin(r) {
    if (!r.xVisionValid || r.confLow) return { bin: 'Q', node: 1, a1: r.xVisionValid ? 'conf' : 'vision' };
    if (r.eDecisionSource === 'Ai' && !r.xIdentReliable) return { bin: 'Q', node: 1, a1: 'ident' };
    if (r.eQuality === 'Scrap') return { bin: 'S', node: 2, a1: 'pass' };
    if (r.eQuality === 'Rework') return { bin: 'R', node: 2, a1: 'pass' };
    return { bin: CLASS_TO_BIN[r.usiClass], node: 3, a1: 'pass' };   // usiClass is 0..2 here
  }
  function decide(p) {
    var r = record(p);
    var d = selectBin(r);
    d.p = p;
    d.late = r.eDecisionSource === 'Fallback';
    d.unknown = !r.xVisionValid || r.confLow;
    d.q = r.eQuality;
    d.cls = r.usiClass + ' · ' + TYPES[r.usiClass];
    d.legs = d.node === 1 ? ['in', 'Q'] : d.node === 2 ? ['in', 's12', d.bin] : ['in', 's12', 's23', d.bin];
    return d;
  }

  /* ---------- state ---------- */
  var S = {
    el: null, ctx: null, k: 0, run: 0,
    sel: null, mods: {},
    counts: {}, last: {},
    ride: null,                            // the decision whose part is still on its way
    clock: null, filmKey: null, filmBin: undefined   // step 6: the film's clock and what it last showed
  };

  function $(sel) { return S.el.querySelector(sel); }
  function $$(sel) { return Array.prototype.slice.call(S.el.querySelectorAll(sel)); }
  function still() {
    var D = window.Deck || {};
    return !!(D.static || D.instant || D.reduced) || document.documentElement.classList.contains('static');
  }
  function src(t, q) { return 'assets/renders/parts/cutouts/' + TYPES[t] + '_' + QUALS[q] + '.png'; }
  function copy(m) { var o = {}; for (var k in m) if (m[k]) o[k] = 1; return o; }
  function wait(ms) {
    return new Promise(function (res) {
      if (S.ctx && S.ctx.later) S.ctx.later(res, ms); else setTimeout(res, ms);
    });
  }
  function chip(el, v, lvl) {
    if (!el) return;
    if (window.Deck && Deck.chip) { Deck.chip(el, v, lvl); return; }
    el.classList.remove('is-ok', 'is-warn', 'is-alarm', 'is-off');
    el.classList.add('is-' + lvl);
    el.dataset.val = v;
    var b = el.querySelector('.chip__val');
    if (b) b.textContent = v;
  }
  // stage px of an element's centre (offsets ignore the entrance transforms and the stage scale)
  function centre(node) {
    var x = node.offsetWidth / 2, y = node.offsetHeight / 2;
    for (var n = node; n && n !== S.el; n = n.offsetParent) { x += n.offsetLeft; y += n.offsetTop; }
    return { x: x, y: y };
  }

  /* ---------- the rider ---------- */
  function rider() { return $('.s08-rider'); }
  function put(x, y) {
    var r = rider();
    if (window.gsap) {
      window.gsap.killTweensOf(r);
      window.gsap.set(r, { x: x - HALF, y: y - HALF });
    } else {
      r.style.transform = 'translate(' + (x - HALF) + 'px,' + (y - HALF) + 'px)';
    }
  }
  function hideRider() {
    var r = rider();
    if (window.gsap) window.gsap.killTweensOf(r);
    r.classList.remove('is-on');
  }
  // along one lit leg (an SVG path in stage px) or through points (stage px of the centre)
  function along(seg, ms, ease) {
    var path = $('.s08-lit[data-seg="' + seg + '"] .k');
    if (window.Deck && Deck.travel && window.gsap) return Deck.travel(rider(), path, { dur: ms, ease: ease || 'power1.inOut' });
    var e = path.getPointAtLength(path.getTotalLength());
    return wait(ms).then(function () { put(e.x, e.y); });
  }
  function through(pts, ms, ease, curviness) {
    var tr = pts.map(function (p) { return { x: p.x - HALF, y: p.y - HALF }; });
    if (window.Deck && Deck.travel && window.gsap) {
      return Deck.travel(rider(), tr, { dur: ms, ease: ease || 'deck-out', curviness: curviness == null ? 1 : curviness });
    }
    var e = pts[pts.length - 1];
    return wait(ms).then(function () { put(e.x, e.y); });
  }

  /* ---------- scene setters (idempotent, no motion) ---------- */
  function setPick() {
    $$('.s08-cell').forEach(function (c) {
      c.classList.toggle('is-sel', !!S.sel && +c.dataset.t === S.sel.t && +c.dataset.q === S.sel.q);
    });
    $$('.s08-mod').forEach(function (b) {
      var on = !!S.mods[b.dataset.mod];
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  function setRing(left) {
    $$('.s08-ring line').forEach(function (l, i) { l.classList.toggle('is-gone', i < TICKS - left); });
  }
  function setClock(sec) { $('.s08-clock').textContent = sec.toFixed(1) + ' s'; }
  function setSilent(on) { $$('.s08-thx').forEach(function (b) { b.classList.toggle('is-silent', on); }); }
  function lit(seg, ms) {
    var g = $('.s08-lit[data-seg="' + seg + '"]');
    if (!g) return;
    g.style.transitionDuration = ms != null ? Math.max(140, ms) + 'ms' : '';
    g.classList.add('is-on');
  }
  function answer(n, d) {
    var key = n === 1 ? d.a1 : n === 2 ? 'q' : 't';
    $$('.s08-ans[data-node="' + n + '"] .chip').forEach(function (c) {
      var on = c.dataset.a === key;
      if (on && n === 2) chip(c, d.q, Q_LEVEL[d.q]);
      if (on && n === 3) chip(c, d.cls, 'ok');
      c.classList.toggle('is-on', on);
    });
  }
  function front(b) { return $('.s08-fronts .bin-glyph[data-bin="' + b + '"]'); }
  function setCount(b, live) {
    var f = front(b), n = S.counts[b] || 0, em = f.querySelector('.s08-n');
    f.classList.toggle('has-n', n > 0);
    if (window.Deck && Deck.count) Deck.count(em, n, live ? { dur: 900 } : { from: n });
    else em.textContent = String(n);
  }
  function setToken(b) {
    var tok = $('.s08-tok[data-bin="' + b + '"]'), p = S.last[b];
    if (!p) { tok.classList.remove('is-on'); return; }
    var img = tok.querySelector('img');
    var s = src(p.t, p.q);
    if (img.getAttribute('src') !== s) img.setAttribute('src', s);
    tok.classList.toggle('is-unknown', !!p.unknown);
    tok.classList.add('is-on');
  }
  function clearTree() {
    $$('.s08-node').forEach(function (n) { n.classList.remove('is-live', 'is-decided'); });
    $$('.s08-ans .chip').forEach(function (c) { c.classList.remove('is-on'); });
    $$('.s08-lit').forEach(function (g) { g.style.transitionDuration = ''; g.classList.remove('is-on'); });
    $$('.s08-fronts .bin-glyph').forEach(function (f) { f.classList.remove('is-current'); });
    setRing(TICKS);
    setClock(DEADLINE / 1000);
    setSilent(false);
  }
  function setTarget(d) {
    var c = $('.s08-target');
    if (d) chip(c, E_BIN[d.bin], BIN_LEVEL[d.bin]);
    else chip(c, '…', 'off');
  }
  // the final look of one decision
  function showDecision(d) {
    clearTree();
    d.legs.forEach(function (s) { lit(s); });
    for (var n = 1; n <= d.node; n++) answer(n, d);
    $('.s08-node[data-node="' + d.node + '"]').classList.add('is-decided');
    if (d.late) { setRing(0); setSilent(true); }
    front(d.bin).classList.add('is-current');
    setTarget(d);
  }

  /* ---------- landing ---------- */
  function land(d, live) {
    S.counts[d.bin] = (S.counts[d.bin] || 0) + 1;
    S.last[d.bin] = { t: d.p.t, q: d.p.q, unknown: d.unknown };
    setToken(d.bin);
    setCount(d.bin, live);
    hideRider();
    S.ride = null;
  }
  // a ride still under way (a new pick, a click, leaving) lands at once
  function landNow() {
    S.run++;
    var d = S.ride;
    if (!d) return;
    land(d, false);
    showDecision(d);
  }

  /* "after k clicks": k scripted parts in their bins; the tree shows part k's decision */
  function render(k) {
    S.run++;
    S.ride = null;
    hideRider();
    S.counts = {};
    S.last = {};
    for (var i = 0; i < Math.min(k, SCRIPT.length); i++) {
      var di = decide(SCRIPT[i]);
      S.counts[di.bin] = (S.counts[di.bin] || 0) + 1;
      S.last[di.bin] = { t: di.p.t, q: di.p.q, unknown: di.unknown };
    }
    BINS.forEach(function (b) { setToken(b); setCount(b, false); });
    if (k >= 1) {
      var p = SCRIPT[Math.min(k, SCRIPT.length) - 1];
      S.sel = { t: p.t, q: p.q };
      S.mods = copy(p.m);
      setPick();
      showDecision(decide(p));
    } else {
      S.sel = null;
      S.mods = {};
      setPick();
      clearTree();
      setTarget(null);
    }
  }

  /* ---------- the ride ---------- */
  function pulse(node) {
    if (node.animate) {
      node.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.045)' }, { transform: 'scale(1)' }],
        { duration: 460, easing: 'cubic-bezier(.3,0,.3,1)' });
    }
  }
  // THX-02 says nothing: the ticks go out one per 0.1 s and the badge counts down to 0.0 s
  function countdown(run) {
    return new Promise(function (res) {
      var t0 = performance.now();
      function tick() {
        if (run !== S.run) return false;
        var left = Math.max(0, DEADLINE - (performance.now() - t0));
        setRing(Math.ceil(left / DEADLINE * TICKS));
        setClock(Math.ceil(left / 100) / 10);
        if (left <= 0) { res(); return false; }
        return true;
      }
      if (S.ctx && S.ctx.loop) S.ctx.loop(tick);
      else (function f() { if (tick()) requestAnimationFrame(f); })();
    });
  }
  // the part docks at question n: it lights, (waits out the deadline,) prints its answer
  function ask(n, d, run) {
    var node = $('.s08-node[data-node="' + n + '"]');
    node.classList.add('is-live');
    pulse(node);
    var wait1 = n === 2 && d.late ? countdown(run).then(function () {
      if (run !== S.run) return;
      setSilent(true);
      setClock(DEADLINE / 1000);
    }) : wait(200);
    return wait1.then(function () {
      if (run !== S.run) return null;
      answer(n, d);
      if (n === d.node) setTarget(d);                // F_SelectBin returns: eTargetBin is set
      return wait(n === d.node ? 520 : 420);
    }).then(function () {
      if (run !== S.run) return;
      node.classList.remove('is-live');
      if (n === d.node) node.classList.add('is-decided');
    });
  }
  function ride(p) {
    landNow();
    var run = ++S.run;
    var d = decide(p);
    var r = rider();
    var cell = $('.s08-cell[data-t="' + p.t + '"][data-q="' + p.q + '"]');
    var from = centre(cell);
    var ok = function () { return run === S.run; };

    S.ride = d;
    clearTree();
    setTarget(null);
    var img = r.querySelector('img');
    img.setAttribute('src', src(p.t, p.q));
    r.classList.toggle('is-unknown', d.unknown);
    put(from.x, from.y);
    r.classList.add('is-on');
    var inner = r.querySelector('.s08-rider__in');
    if (inner.animate) {
      inner.animate([
        { transform: 'scale(' + LIFT + ')' },
        { transform: 'scale(' + (LIFT * 1.1) + ')', offset: 0.16 },
        { transform: 'scale(1)' }
      ], { duration: 760, easing: 'cubic-bezier(.3,0,.25,1)' });
    }

    // 1. it lifts off the picker and lands in the first socket
    var mid = { x: (from.x + GX) / 2 + 40, y: Math.min(from.y, NODE_Y[1]) - 90 };
    lit('in', 700);
    var chain = through([from, mid, { x: GX, y: NODE_Y[1] }], 760, 'power2.inOut', 1.1)
      .then(function () { return ok() && ask(1, d, run); });

    if (d.node === 1) {
      chain = chain.then(function () { if (!ok()) return null; lit('Q', 1150); return along('Q', 1150); });
    } else {
      chain = chain
        .then(function () { if (!ok()) return null; lit('s12', 340); return along('s12', 340, 'power2.inOut'); })
        .then(function () { return ok() && ask(2, d, run); });
      if (d.node === 2) {
        chain = chain.then(function () { if (!ok()) return null; lit(d.bin, 880); return along(d.bin, 880); });
      } else {
        chain = chain
          .then(function () { if (!ok()) return null; lit('s23', 340); return along('s23', 340, 'power2.inOut'); })
          .then(function () { return ok() && ask(3, d, run); })
          .then(function () { if (!ok()) return null; lit(d.bin, 920); return along(d.bin, 920); });
      }
    }

    // 2. it drops into the bin; the bin lights, nods, and counts it
    chain.then(function () {
      if (!ok()) return null;
      return through([{ x: BX[d.bin], y: MOUTH }, { x: BX[d.bin], y: REST }], 300, 'power2.in', 0);
    }).then(function () {
      if (!ok()) return;
      var f = front(d.bin);
      f.classList.add('is-current');
      if (f.animate) {
        f.animate([{ transform: 'none' }, { transform: 'translateY(9px)' }, { transform: 'none' }],
          { duration: 420, easing: 'cubic-bezier(.3,0,.3,1)' });
      }
      land(d, true);
    });
  }

  /* ---------- input ---------- */
  function bind(el) {
    if (el.dataset.s08Bound) return;
    el.dataset.s08Bound = '1';
    var layer = el.querySelector('.s08-parts');
    BINS.forEach(function (b) {
      var tok = document.createElement('span');
      tok.className = 's08-tok';
      tok.dataset.bin = b;
      tok.innerHTML = '<span class="s08-tok__in"><img alt=""><i>?</i></span>';
      tok.style.transform = 'translate(' + (BX[b] - HALF) + 'px,' + (REST - HALF) + 'px)';
      layer.appendChild(tok);
    });
    el.addEventListener('click', function (e) {
      if (!S.el) return;
      var cell = e.target.closest && e.target.closest('.s08-cell');
      var mod = e.target.closest && e.target.closest('.s08-mod');
      if (!cell && !mod) return;
      if (e.detail) (cell || mod).blur();            // a mouse click must not leave focus for Space / Enter
      if (cell) S.sel = { t: +cell.dataset.t, q: +cell.dataset.q };
      if (mod) {
        var k = mod.dataset.mod;
        if (S.mods[k]) delete S.mods[k];
        else { S.mods[k] = 1; delete S.mods[EXCLUSIVE[k]]; }
      }
      setPick();
      if (!S.sel) return;
      var p = { t: S.sel.t, q: S.sel.q, m: copy(S.mods) };
      if (still()) {
        landNow();
        var d = decide(p);
        S.ride = d;
        land(d, false);
        showDecision(d);
      } else {
        ride(p);
      }
    });
  }

  /* ---------- step 6: the film drives the chip, the lit bin and the counts ---------- */
  // assets/video/defect-sorting.timing.json (inlined as data-timing): eTargetBin [[t, E_Bin]], the twin's bin
  // counters (bin_counts_at snapshots, bin_changes when a part lands). Without it: Rework 0-8 s, Scrap 8-16 s.
  var FILM_FALLBACK = { eTargetBin: [[0, 'Rework'], [8, 'Scrap'], [16, null]] };
  function filmTiming() {
    var v = $('.s08-film video');
    if (S.clock && S.clock.timing) return S.clock.timing;
    try { if (v && v.dataset.timing) return JSON.parse(v.dataset.timing); } catch (e) { /* malformed */ }
    return FILM_FALLBACK;
  }
  function filmAt(tm, t) {
    var name = null, counts = null, t0 = -1, e = t + 1e-3;
    (tm.eTargetBin || []).forEach(function (x) { if (+x[0] <= e) name = x[1]; });
    (tm.bin_counts_at || []).forEach(function (c) { if (+c.t <= e) { counts = c.counts; t0 = +c.t; } });
    if (counts) {
      counts = Object.assign({}, counts);
      (tm.bin_changes || []).forEach(function (c) { if (+c.t >= t0 && +c.t <= e) counts[c.bin] = c.to; });
    }
    return { bin: name ? NAME_TO_BIN[name] || null : null, counts: counts };
  }
  function filmShow(st, live) {
    var key = (st.bin || '-') + JSON.stringify(st.counts);
    if (key === S.filmKey) return;
    var prevBin = S.filmBin;
    S.filmKey = key;
    S.filmBin = st.bin;
    $$('.s08-lit').forEach(function (g) { g.classList.toggle('is-on', g.dataset.seg === st.bin); });
    $$('.s08-fronts .bin-glyph').forEach(function (f) { f.classList.toggle('is-current', f.dataset.bin === st.bin); });
    if (st.bin !== prevBin || !live) setTarget(st.bin ? { bin: st.bin } : null);
    if (!st.counts) return;
    BINS.forEach(function (b) {
      var n = +st.counts[E_BIN[b]] || 0, was = S.counts[b] || 0;
      if (n === was && live) return;
      var up = live && n === was + 1;              // a part landed while the film runs
      S.counts[b] = n;
      setCount(b, up);
      var f = front(b);
      if (up && f.animate) {
        f.animate([{ transform: 'none' }, { transform: 'translateY(9px)' }, { transform: 'none' }],
          { duration: 420, easing: 'cubic-bezier(.3,0,.3,1)' });
      }
    });
  }
  function filmOn() {
    landNow();
    S.sel = null;
    S.mods = {};
    setPick();
    clearTree();
    hideRider();
    S.filmKey = null;
    S.filmBin = undefined;
    var v = $('.s08-film video');
    if (!S.clock && window.Deck && Deck.videoClock && v) {
      S.clock = Deck.videoClock(v);
      S.clock.onFrame(function (t) { if (S.k === 6) filmShow(filmAt(filmTiming(), t), true); });
    }
    filmShow(filmAt(filmTiming(), still() ? 0 : (v && v.currentTime) || 0), false);
  }
  function filmOff() {
    if (S.clock) S.clock.stop();
    S.clock = null;
  }

  Deck.register(8, {
    enter: function (el, ctx) {
      S.el = el;
      S.ctx = ctx || null;
      S.clock = null;
      bind(el);
      S.k = 0;
      render(0);
    },
    step: function (k, dir, el, ctx) {
      S.el = el;
      if (ctx) S.ctx = ctx;
      k = Math.max(0, Math.min(SCRIPT.length + 1, k | 0));
      var live = dir > 0 && k >= 1 && k <= SCRIPT.length && k === S.k + 1 && !still();
      if (k <= SCRIPT.length) filmOff();
      if (live) {
        render(k - 1);
        var p = SCRIPT[k - 1];
        S.sel = { t: p.t, q: p.q };
        S.mods = copy(p.m);
        setPick();
        ride(p);
      } else {
        render(Math.min(k, SCRIPT.length));
      }
      S.k = k;
      if (k > SCRIPT.length) filmOn();
    },
    leave: function () {
      landNow();                                     // nothing hangs in mid-air while the slide drifts out
      S.clock = null;                                // the engine stops the slide's clocks itself
      S.ctx = null;
    }
  });
})();
