/* 06 PackML: walks a real run through the state machine, one click per event, and lets the presenter
   drive the machine live (click a state reachable from the current one, or a mode pill).
   step 1  Reset            Stopped -> Resetting -> Idle
   step 2  Start            Idle -> Starting -> Execute
   step 3  a bin is full    Execute -> Suspending -> Suspended -> (bin emptied, auto Unsuspend) -> Unsuspending -> Execute
   step 4  E-stop           Abort -> Aborting -> Aborted -> (E-stop released, Clear) -> Clearing -> Stopped
   Live moves follow plc/src/Framework/FB_PackMLStateMachine.st exactly; a step change resets them to the
   step's scripted state. Facts: also Process/FB_SortingCell.st (Maintenance = 25 % speed). */
(function () {
  'use strict';

  var SEQ = {
    1: [['lab', 'reset'], ['go', 'stopped-resetting'], ['act', 950], ['go', 'resetting-idle']],
    2: [['lab', 'start'], ['go', 'idle-starting'], ['act', 950], ['go', 'starting-execute']],
    3: [['ev', 'bin', 'TRUE', 'is-warn'], ['wait', 550], ['lab', 'suspend'], ['go', 'execute-suspending'], ['act', 750],
        ['go', 'suspending-suspended'], ['wait', 900], ['ev', 'bin', 'FALSE', 'is-ok'], ['wait', 450],
        ['lab', 'unsuspend'], ['lab', 'auto'], ['go', 'suspended-unsuspending'], ['act', 750], ['go', 'unsuspending-execute']],
    4: [['ev', 'estop', 'FALSE', 'is-alarm'], ['flash', 'abort'], ['wait', 650], ['lab', 'abort'], ['go', 'zone-aborting'], ['act', 750],
        ['go', 'aborting-aborted'], ['wait', 900], ['ev', 'estop', 'TRUE', 'is-ok'], ['wait', 450],
        ['lab', 'clear'], ['go', 'aborted-clearing'], ['act', 850], ['go', 'clearing-stopped']]
  };
  var TONE = { EXECUTE: 'is-ok', SUSPENDING: 'is-warn', SUSPENDED: 'is-warn', HOLDING: 'is-warn', HELD: 'is-warn',
               ABORTING: 'is-alarm', ABORTED: 'is-alarm' };

  /* FB_PackMLStateMachine: commands per resting state [target, wire, label] ... */
  var CMD = {
    stopped: [['resetting', 'stopped-resetting', 'reset']],
    idle: [['starting', 'idle-starting', 'start']],
    execute: [['holding', 'execute-holding', 'hold'], ['suspending', 'execute-suspending', 'suspend'],
              ['completing', 'execute-completing', 'complete']],
    held: [['unholding', 'held-unholding', 'unhold']],
    suspended: [['unsuspending', 'suspended-unsuspending', 'unsuspend'], ['holding', 'suspended-holding', 'hold2']],
    complete: [['resetting', 'complete-resetting', 'reset2']],
    aborted: [['clearing', 'aborted-clearing', 'clear']]
  };
  /* ... acting states leave by themselves on xStateComplete ... */
  var AUTO = { resetting: 'resetting-idle', starting: 'starting-execute', holding: 'holding-held',
               unholding: 'unholding-execute', suspending: 'suspending-suspended', unsuspending: 'unsuspending-execute',
               completing: 'completing-complete', stopping: 'stopping-stopped', aborting: 'aborting-aborted',
               clearing: 'clearing-stopped' };
  /* ... Abort from every state but Aborting / Aborted, Stop not from these five, modes only in three */
  var NO_STOP = { stopped: 1, stopping: 1, aborting: 1, aborted: 1, clearing: 1 };
  var NO_ABORT = { aborting: 1, aborted: 1 };
  var MODE_OK = { stopped: 1, idle: 1, aborted: 1 };
  var ACT_MS = 850;

  var CANCEL = {};
  var states = new WeakMap();

  function quiet() { return !!(Deck.static || Deck.instant || Deck.reduced); }

  function moves(cur) {
    var out = {};
    (CMD[cur] || []).forEach(function (c) { out[c[0]] = { w: c[1], lab: c[2] }; });
    if (!NO_STOP[cur]) out.stopping = { w: 'zone-stopping', lab: 'stop', zone: 'stop' };
    if (!NO_ABORT[cur]) out.aborting = { w: 'zone-aborting', lab: 'abort', zone: 'abort' };
    return out;
  }

  function init(el) {
    var st = states.get(el);
    if (st) return st;
    st = { el: el, k: 0, gen: 0, numGen: 0, cur: null, moving: false, reach: {}, mode: 'production', speed: 100,
           timers: [], anims: [], wires: {}, trails: {}, labels: {}, nodes: {}, evs: {}, modes: {} };
    el.querySelectorAll('.pk-w').forEach(function (g) {
      st.wires[g.dataset.w] = {
        g: g, from: g.dataset.from, to: g.dataset.to,
        pts: g.dataset.pts.split(' ').map(function (p) { return p.split(',').map(Number); })
      };
    });
    el.querySelectorAll('.pk-t').forEach(function (p) { st.trails[p.dataset.w] = p; });
    el.querySelectorAll('.pk-lab').forEach(function (l) { st.labels[l.dataset.l] = l; });
    el.querySelectorAll('.pk-node').forEach(function (n) { st.nodes[n.dataset.id] = n; });
    el.querySelectorAll('.pk-ev').forEach(function (c) { st.evs[c.dataset.ev] = c; });
    el.querySelectorAll('.pk-mode').forEach(function (p) { st.modes[p.dataset.mode] = p; });
    var start = el.querySelector('.pk-node.is-cur');
    st.cur = start ? start.dataset.id : 'stopped';
    st.panel = el.querySelector('.pk');
    st.chip = el.querySelector('.pk-chip');
    st.token = el.querySelector('.pk-token');
    st.flashes = { abort: el.querySelector('.pk-flash--abort'), stop: el.querySelector('.pk-flash--stop') };
    st.deny = el.querySelector('.pk-deny');
    st.bar = el.querySelector('.pk-speed__bar > i');
    st.num = el.querySelector('.pk-speed__num');
    st.tags = el.querySelectorAll('.pk-tag');

    /* live: a state (or its command label) reachable from the current one */
    Object.keys(st.nodes).forEach(function (id) {
      var n = st.nodes[id];
      n.addEventListener('click', function () { drive(st, id); });
      n.addEventListener('mouseenter', function () { preview(st, id, true); });
      n.addEventListener('mouseleave', function () { preview(st, id, false); });
    });
    Object.keys(st.labels).forEach(function (l) {
      var lab = st.labels[l], to = st.wires[lab.dataset.w].to;
      lab.addEventListener('click', function () { drive(st, to); });
      lab.addEventListener('mouseenter', function () { preview(st, to, true); });
      lab.addEventListener('mouseleave', function () { preview(st, to, false); });
    });
    Object.keys(st.modes).forEach(function (id) {
      st.modes[id].addEventListener('click', function () { pickMode(st, id); });
    });
    states.set(el, st);
    return st;
  }

  /* ---------- what can the machine do from here? ---------- */
  function refresh(st) {
    st.reach = st.moving ? {} : moves(st.cur);
    var labs = {};
    Object.keys(st.reach).forEach(function (to) { labs[st.reach[to].lab] = 1; });
    Object.keys(st.nodes).forEach(function (id) {
      var on = !!st.reach[id];
      st.nodes[id].classList.toggle('is-reach', on);
      if (!on) st.nodes[id].classList.remove('is-preview');
    });
    Object.keys(st.labels).forEach(function (l) { st.labels[l].classList.toggle('is-reach', !!labs[l]); });
    if (st.hover) preview(st, st.hover, true);   // the pointer is still on it: show or drop its preview
  }

  function preview(st, to, on) {
    var m = st.reach[to];
    st.hover = on ? to : null;
    Object.keys(st.wires).forEach(function (w) { st.wires[w].g.classList.remove('is-preview'); });
    Object.keys(st.labels).forEach(function (l) { st.labels[l].classList.remove('is-preview'); });
    Object.keys(st.nodes).forEach(function (id) { st.nodes[id].classList.remove('is-preview'); });
    if (!on || !m) return;
    st.wires[m.w].g.classList.add('is-preview');
    st.labels[m.lab].classList.add('is-preview');
    st.nodes[to].classList.add('is-preview');
  }

  /* ---------- immediate state setters ---------- */
  /* The engine owns chip values (data-val + its roll); without it, write the text. */
  function setChip(chip, val, tone, tick) {
    chip.classList.remove('is-ok', 'is-warn', 'is-alarm', 'is-off');
    if (tone) chip.classList.add(tone);
    if (chip.dataset.val === val) return;
    chip.dataset.val = val;
    if (typeof Deck.chip !== 'function') {
      var box = chip.querySelector('.chip__val');
      box.textContent = val;
      if (tick && box.animate) box.animate([{ opacity: 0.2 }, { opacity: 1 }], { duration: 320, easing: 'ease-out' });
    }
  }

  function setCur(st, id, tick) {
    if (st.cur && st.nodes[st.cur]) st.nodes[st.cur].classList.remove('is-cur');
    st.cur = id;
    var n = st.nodes[id];
    n.classList.add('is-cur');
    var val = n.dataset.val;
    setChip(st.chip, val, TONE[val] || '', tick);
    if (tick && n.animate) {
      st.anims.push(n.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.16)', offset: 0.45 }, { transform: 'scale(1.08)' }],
        { duration: 420, easing: 'cubic-bezier(.16,1,.3,1)' }));
    }
    refresh(st);
  }

  function setEv(st, id, val, tone, tick) {
    var c = st.evs[id];
    Object.keys(st.evs).forEach(function (e) { if (e !== id) st.evs[e].classList.remove('is-shown'); });
    c.classList.add('is-shown');
    setChip(c, val, tone, tick);
  }

  function clearDyn(st) {
    Object.keys(st.trails).forEach(function (w) { st.trails[w].classList.remove('is-lit'); });
    Object.keys(st.labels).forEach(function (l) { st.labels[l].classList.remove('is-lit'); });
    Object.keys(st.evs).forEach(function (e) { st.evs[e].classList.remove('is-shown'); });
  }

  function cancel(st) {
    st.gen++;
    st.timers.forEach(clearTimeout);
    st.timers = [];
    st.anims.forEach(function (a) { try { a.cancel(); } catch (e) { /* already gone */ } });
    st.anims = [];
    if (window.gsap) window.gsap.killTweensOf(st.token);
    st.token.style.opacity = '0';
    st.moving = false;
    Object.keys(st.nodes).forEach(function (id) {
      st.nodes[id].querySelector('.pk-node__bar').style.opacity = '0';
    });
  }

  /* ---------- modes: Production 100 %, Maintenance 25 %, Manual (jog only) ---------- */
  function setMode(st, id, anim) {
    st.mode = id;
    Object.keys(st.modes).forEach(function (m) {
      st.modes[m].classList.toggle('is-active', m === id);
      st.modes[m].setAttribute('aria-checked', m === id ? 'true' : 'false');
    });
    var to = +st.modes[id].dataset.speed;
    if (!anim) st.bar.style.transition = 'none';
    st.bar.style.transform = 'scaleX(' + (to / 100) + ')';
    if (!anim) { void st.bar.offsetWidth; st.bar.style.transition = ''; }
    countSpeed(st, to, anim);
  }

  function countSpeed(st, to, anim) {
    var from = st.speed, el = st.num, t0 = 0, dur = 900, my = ++st.numGen;
    st.speed = to;
    if (!anim || from === to) { el.textContent = String(to); return; }
    function tick(now) {
      if (my !== st.numGen) return;
      if (!t0) t0 = now;
      var p = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(2, -10 * p);
      el.textContent = String(Math.round(from + (to - from) * (p >= 1 ? 1 : e)));
      if (p < 1) requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  function pickMode(st, id) {
    if (!st.ctx || id === st.mode) return;
    if (st.moving || !MODE_OK[st.cur]) { refuse(st, st.modes[id]); return; }
    setMode(st, id, true);
    if (st.modes[id].animate) {
      st.modes[id].animate([{ transform: 'scale(.94)' }, { transform: 'scale(1.04)', offset: 0.5 }, { transform: 'scale(1)' }],
        { duration: 420, easing: 'cubic-bezier(.16,1,.3,1)' });
    }
  }

  /* a mode change outside Stopped / Idle / Aborted: the pill shakes and says why */
  function refuse(st, pill) {
    if (pill.animate) {
      pill.animate([{ translate: '0 0' }, { translate: '-9px 0' }, { translate: '8px 0' }, { translate: '-6px 0' },
                    { translate: '4px 0' }, { translate: '-2px 0' }, { translate: '0 0' }],
        { duration: 480, easing: 'ease-out' });
    }
    st.deny.style.setProperty('--x', (pill.offsetLeft + pill.offsetWidth / 2) + 'px');
    st.deny.classList.add('is-on');
    st.panel.classList.add('is-deny');
    st.tags.forEach(function (t) {
      if (t.animate) t.animate([{ transform: 'scale(1)' }, { transform: 'scale(1.1)', offset: 0.35 }, { transform: 'scale(1)' }],
        { duration: 520, easing: 'cubic-bezier(.16,1,.3,1)' });
    });
    if (st.denyT) clearTimeout(st.denyT);
    st.denyT = st.ctx.later(function () { unrefuse(st); }, 1800);
  }

  function unrefuse(st) {
    if (st.denyT) clearTimeout(st.denyT);
    st.denyT = 0;
    st.deny.classList.remove('is-on');
    st.panel.classList.remove('is-deny');
  }

  /* a state that is not reachable from here: a small no */
  function nudge(n) {
    if (!n.animate) return;
    n.animate([{ translate: '0 0' }, { translate: '-5px 0' }, { translate: '4px 0' }, { translate: '-2px 0' }, { translate: '0 0' }],
      { duration: 320, easing: 'ease-out' });
  }

  /* ---------- the final look after k clicks ---------- */
  function snap(st, k) {
    cancel(st);
    clearDyn(st);
    unrefuse(st);
    preview(st, null, false);
    setMode(st, 'production', false);
    var cur = 'stopped';
    (SEQ[k] || []).forEach(function (op) {
      if (op[0] === 'lab') st.labels[op[1]].classList.add('is-lit');
      else if (op[0] === 'go') { st.trails[op[1]].classList.add('is-lit'); cur = st.wires[op[1]].to; }
      else if (op[0] === 'ev') setEv(st, op[1], op[2], op[3], false);
    });
    setCur(st, cur, false);
  }

  /* ---------- motion ---------- */
  /* timers go through the engine's ctx (stopped on leave); cancel() also clears them */
  function later(st, fn, ms) {
    var id = st.ctx && st.ctx.later ? st.ctx.later(fn, ms) : setTimeout(fn, ms);
    st.timers.push(id);
  }

  function sleep(st, g, ms) {
    return new Promise(function (resolve, reject) {
      later(st, function () { if (g !== st.gen) reject(CANCEL); else resolve(); }, ms);
    });
  }

  function finished(st, g, anim) {
    st.anims.push(anim);
    return anim.finished.then(function () { if (g !== st.gen) throw CANCEL; }, function () { throw CANCEL; });
  }

  /* the lime dot rides the edge (E4 Deck.travel along the trail path), then the target becomes current */
  function travel(st, g, wid) {
    var path = st.trails[wid];
    var len = path.getTotalLength ? path.getTotalLength() : 300;
    var dur = Math.max(450, Math.min(1250, len * 1.5));
    st.moving = true;
    refresh(st);
    path.classList.add('is-lit');
    var ride;
    if (window.gsap && window.MotionPathPlugin && typeof Deck.travel === 'function') {
      st.token.style.opacity = '1';
      ride = Deck.travel(st.token, path, { dur: dur, ease: 'power2.inOut' });
    } else {
      ride = slide(st, g, wid, dur);
    }
    return ride.then(function () {
      if (g !== st.gen) throw CANCEL;
      st.token.style.opacity = '0';
      st.moving = false;
      setCur(st, st.wires[wid].to, true);
    });
  }

  /* fallback without GSAP: Web Animations through the wire's corner points */
  function slide(st, g, wid, dur) {
    var pts = st.wires[wid].pts, len = [0], total = 0, i;
    for (i = 1; i < pts.length; i++) {
      total += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
      len.push(total);
    }
    var frames = pts.map(function (p, j) {
      return { transform: 'translate(' + (p[0] - 13) + 'px,' + (p[1] - 13) + 'px)', offset: total ? len[j] / total : j };
    });
    st.token.style.transform = frames[0].transform;
    st.token.style.opacity = '1';
    return finished(st, g, st.token.animate(frames, { duration: dur, easing: 'cubic-bezier(.65,0,.35,1)', fill: 'forwards' }));
  }

  function acting(st, g, ms) {
    var bar = st.nodes[st.cur].querySelector('.pk-node__bar');
    bar.style.opacity = '1';
    var a = bar.animate([{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }], { duration: ms, easing: 'linear', fill: 'forwards' });
    return finished(st, g, a).then(function () { bar.style.opacity = '0'; });
  }

  function flash(st, zone) {
    var peak = zone === 'abort' ? [0.14, 0.1] : [0.07, 0.05];
    st.anims.push(st.flashes[zone].animate([{ opacity: 0 }, { opacity: peak[0] }, { opacity: 0 }, { opacity: peak[1] }, { opacity: 0 }],
      { duration: 900, easing: 'ease-out' }));
  }

  /* the scripted walk from k-1 to k */
  function play(st, k) {
    snap(st, k - 1);          // start exactly from the look after k-1 clicks, even mid-animation
    var g = st.gen;
    clearDyn(st);
    var chain = Promise.resolve();
    SEQ[k].forEach(function (op) {
      chain = chain.then(function () {
        if (g !== st.gen) throw CANCEL;
        switch (op[0]) {
          case 'lab': st.labels[op[1]].classList.add('is-lit'); return sleep(st, g, 260);
          case 'go': return travel(st, g, op[1]);
          case 'act': return acting(st, g, op[1]);
          case 'wait': return sleep(st, g, op[1]);
          case 'ev': setEv(st, op[1], op[2], op[3], true); return null;
          case 'flash': flash(st, op[1]); return null;
        }
        return null;
      });
    });
    // let the last pop finish, then pin the exact final look
    chain.then(function () { return sleep(st, g, 500); })
      .then(function () { if (g === st.gen) snap(st, k); }, function (e) { if (e !== CANCEL) throw e; });
  }

  /* a live move: the command, the edge, then the acting state completes by itself */
  function drive(st, to) {
    if (!st.ctx || Deck.static || Deck.instant || st.moving) return;
    var m = st.reach[to];
    if (!m) { if (to !== st.cur) nudge(st.nodes[to]); return; }
    cancel(st);               // an acting bar or a scripted walk gives way
    var g = st.gen;
    clearDyn(st);             // only the latest move stays lit
    unrefuse(st);
    st.labels[m.lab].classList.add('is-lit');
    var chain = sleep(st, g, 200);
    if (m.zone) chain = chain.then(function () { flash(st, m.zone); return sleep(st, g, m.zone === 'abort' ? 320 : 160); });
    chain = chain.then(function () { return travel(st, g, m.w); });
    function settle() {
      var a = AUTO[st.cur];
      if (!a || g !== st.gen) return null;
      return acting(st, g, ACT_MS).then(function () { return travel(st, g, a); }).then(settle);
    }
    chain.then(settle).then(null, function (e) { if (e !== CANCEL) throw e; });
  }

  Deck.register(6, {
    enter: function (el, ctx) {
      var st = init(el);
      st.ctx = ctx;
      st.numGen++;
      snap(st, 0);
      st.k = 0;
    },
    leave: function (el) {
      var st = init(el);
      cancel(st);              // keep the look while the slide drifts out; enter() resets it
      unrefuse(st);
      st.numGen++;
      st.ctx = null;
    },
    step: function (k, dir, el, ctx) {
      var st = init(el);
      if (ctx) st.ctx = ctx;
      k = Math.max(0, Math.min(4, k | 0));
      if (!quiet() && dir > 0 && k === st.k + 1 && k > 0) play(st, k);
      else snap(st, k);
      st.k = k;
    }
  });
})();
