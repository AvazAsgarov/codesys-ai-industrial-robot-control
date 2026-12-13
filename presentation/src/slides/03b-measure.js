/* 03b What does the cell measure?: one clock (the video's) drives the five traces, the pins, the readings.
   Data: the video's inlined data-timing (assets/video/measure.timing.json, written by tools/twin/render_measure.py
   from a soft-PLC recording). Everything is painted by paint(t), so every state is a function of the time and the
   step; ?static and the overview show the poster's moment. A live step seeks the footage to its quantity. */
(function () {
  if (!window.Deck) return;
  var root = document.querySelector('[data-slide="03b"]');
  var video = root && root.querySelector('video');
  if (!video || !video.dataset.timing) return;
  var D = JSON.parse(video.dataset.timing);
  var P = D.px;
  var T = D.duration_s;
  var W = 264;
  var H = 84;
  var SEEK = { 1: 0.5, 2: 1.2, 3: 3, 4: 4.4, 5: 10.3 };      // just before the quantity changes
  var $ = function (s) { return root.querySelector(s); };
  var all = function (s) { return Array.prototype.slice.call(root.querySelectorAll(s)); };
  var X = function (t) { return (t / T * W).toFixed(1); };

  /* ---------- reading the recording ---------- */
  function on(sig, t) {
    var v = sig.v0;
    sig.at.forEach(function (e) { if (t >= e) v = 1 - v; });
    return !!v;
  }
  function lerp(a, t) {
    var u = Math.min(a.length - 1, Math.max(0, t / D.step_s));
    var i = Math.min(a.length - 2, Math.floor(u));
    return typeof a[i] === 'number' ? a[i] + (a[i + 1] - a[i]) * (u - i)
      : a[i].map(function (v, k) { return v + (a[i + 1][k] - v) * (u - i); });
  }
  function num(v, d) { return (v < 0 ? '−' : '') + Math.abs(v).toFixed(d); }
  function big(v) { return String(Math.round(v)).replace(/(\d)(?=(\d{3})+$)/g, '$1\u2009'); }
  function poseAt(t) { return D.pose.filter(function (p) { return p.at <= t; }).pop(); }

  /* ---------- the traces ---------- */
  function square(sig, lo, hi) {
    var v = sig.v0;
    var d = 'M0 ' + (v ? hi : lo);
    sig.at.forEach(function (e) { v = 1 - v; d += 'H' + X(e) + 'V' + (v ? hi : lo); });
    return '<path d="' + d + 'H' + W + '"/>';
  }
  function line(a) {
    var min = Math.min.apply(null, a);
    var max = Math.max.apply(null, a);
    return '<path d="M' + a.map(function (v, i) {
      return X(i * D.step_s) + ' ' + (H - 8 - (v - min) / (max - min) * (H - 16)).toFixed(1);
    }).join('L') + '"/>';
  }
  function held() {                                        // one reading per part, held until the next
    var ys = D.pose.map(function (p) { return p.y; });
    var min = Math.min.apply(null, ys);
    var max = Math.max.apply(null, ys);
    var y = function (v) { return (H - 14 - (v - min) / (max - min) * (H - 28)).toFixed(1); };
    var d = '';
    var dots = '';
    D.pose.forEach(function (p, i) {
      d += i ? 'H' + X(p.at) + 'V' + y(p.y) : 'M0 ' + y(p.y);
      if (p.at >= 0) dots += '<circle cx="' + X(p.at) + '" cy="' + y(p.y) + '" r="7"/>';
    });
    return '<path d="' + d + 'H' + W + '"/>' + dots;
  }
  var TRACE = {
    pe: square(D.pe1, 34, 10) + square(D.pe2, 76, 52),
    pose: held(),
    belt: line(D.belt),
    joint: line(D.joints[0]),
    vac: square(D.vac, 70, 16)
  };
  all('.s3m-plot').forEach(function (p) {
    var svg = '<svg viewBox="0 0 ' + W + ' ' + H + '">' + TRACE[p.dataset.plot] + '</svg>';
    p.innerHTML = svg + '<span class="s3m-win"><span class="s3m-past"><span>' + svg + '</span></span></span>';
  });
  var past = all('.s3m-past');
  var pastIn = all('.s3m-past > span');
  var cursor = $('.s3m-cursor');

  /* ---------- the markers on the footage ---------- */
  var O = {};
  all('[data-o]').forEach(function (n) { (O[n.dataset.o] = O[n.dataset.o] || []).push(n); });
  function path(name, pts, close) {
    var d = 'M' + pts.map(function (p) { return p[0].toFixed(1) + ' ' + p[1].toFixed(1); }).join('L') + (close ? 'Z' : '');
    O[name].forEach(function (n) { n.setAttribute('d', d); });
  }
  function dot(name, p) { O[name][0].setAttribute('cx', p[0].toFixed(1)); O[name][0].setAttribute('cy', p[1].toFixed(1)); }
  function pin(k, x, y) { pins[k].style.transform = 'translate(' + x.toFixed(1) + 'px,' + y.toFixed(1) + 'px)'; }
  var pins = {};
  all('.s3m-pin').forEach(function (n) { pins[n.dataset.k] = n; });
  path('beam1', P.pe1);
  path('beam2', P.pe2);
  dot('hit1', P.pe1[0]);
  dot('hit2', P.pe2[0]);
  path('view', P.view, true);
  path('cone', [P.lens, P.view[0], P.view[1], P.view[2], P.view[3]], true);
  dot('zero', P.zero);
  pin(1, P.pe1[0][0], P.pe1[0][1] + 50);
  pin(3, (P.pe1[0][0] + P.pe1[1][0] + P.pe2[0][0] + P.pe2[1][0]) / 4 - 18, (P.pe1[0][1] + P.pe1[1][1] + P.pe2[0][1] + P.pe2[1][1]) / 4 + 10);
  pin(4, P.joints[0][0], P.joints[0][1] + 62);              // on the base, J1 (the plotted joint)
  pin(2, P.lens[0] - 46, P.lens[1] - 40);

  var crops = all('.s3m-crop img');
  var travel = $('.s3m-travel');
  var vals = {};
  all('[data-v]').forEach(function (n) { vals[n.dataset.v] = n; });
  var chips = {};
  all('[data-c]').forEach(function (n) { chips[n.dataset.c] = n; });
  var shown = {};
  function text(key, node, v) { if (shown[key] !== v) { shown[key] = v; node.textContent = v; } }
  function chip(key, v, state) {
    if (shown['c' + key] === v) return;
    shown['c' + key] = v;
    Deck.chip(chips[key], v, state || 'ok');
  }
  function bool(key, v) {
    if (vals[key]) text(key, vals[key], (key === 'vac' ? '' : key.toUpperCase() + ' ') + (v ? 'TRUE' : 'FALSE'));
    chip(key, v ? 'TRUE' : 'FALSE', v ? 'ok' : 'off');
  }

  /* ---------- the whole slide at time t ---------- */
  var tick = -1;
  var at = 0;
  var now = 0;
  function paint(t, force) {
    t = now = Math.min(T, Math.max(0, t));
    var x = t / T * W;
    cursor.style.transform = 'translateX(' + x.toFixed(2) + 'px)';
    past.forEach(function (n) { n.style.transform = 'translateX(' + (x - W).toFixed(2) + 'px)'; });
    pastIn.forEach(function (n) { n.style.transform = 'translateX(' + (W - x).toFixed(2) + 'px)'; });

    var j = lerp(P.joints, t);
    var cup = lerp(P.cup, t);
    var end = lerp(P.ruler, t);
    var arm = [0, 1, 2, 3].map(function (i) { return [j[2 * i], j[2 * i + 1]]; });
    if (force || at === 4) {                               // only the lit marker moves
      path('arm', arm.concat([cup]));
      arm.forEach(function (p, i) { dot('a' + i, p); });
    }
    if (force || at === 5) dot('cup', cup);
    if (force || at === 3) { path('ruler', [P.zero, end]); dot('end', end); }
    pin(5, cup[0] + 56, cup[1]);
    travel.style.transform = 'translate(' + (P.zero[0] - 26) + 'px,' + (P.zero[1] - 18) + 'px) translateX(-100%)';

    /* readings: ten times a second is as fast as anyone can read */
    var n = Math.round(t * 10);
    if (n === tick && !force) return;
    tick = n;
    var pe1 = on(D.pe1, t);
    var pe2 = on(D.pe2, t);
    var vac = on(D.vac, t);
    bool('pe1', pe1);
    bool('pe2', pe2);
    bool('vac', vac);
    bool('von', on(D.vac_on, t));
    O.hit1[0].classList.toggle('is-true', pe1);
    O.hit2[0].classList.toggle('is-true', pe2);
    O.cup[0].classList.toggle('is-true', vac);
    text('travel', travel, Math.round(lerp(P.travel, t)) + ' mm since PE1');
    var p = poseAt(t);
    text('y', vals.y, num(p.y, 1) + ' mm');
    text('yaw', vals.yaw, num(p.yaw, 2) + '°');
    chip('x', num(p.x, 1));
    chip('y', num(p.y, 1));
    chip('yaw', num(p.yaw, 2));
    crops.forEach(function (c) { c.classList.toggle('is-now', +c.dataset.part === p.part); });
    var b = big(lerp(D.belt, t));
    text('belt', vals.belt, b + ' mm');
    chip('belt', b);
    D.joints.forEach(function (a, i) {
      var q = num(lerp(a, t), 1);
      if (i === 0) text('j1', vals.j1, q + '°');
      chip('j' + (i + 1), q);
    });
  }

  Deck.ready.then(function () { if (root.getAttribute('aria-hidden') === 'true' || Deck.static) paint(D.poster_s, true); });

  Deck.register('3b', {
    enter: function (el, ctx) {
      shown = {};
      var still = Deck.static || Deck.reduced;
      paint(still ? D.poster_s : 0, true);
      if (still) return;
      if (!video.requestVideoFrameCallback) { Deck.videoClock(video).onFrame(function (t) { paint(t); }); return; }
      /* the time of the frame on screen, so the markers stay on the moving arm */
      var id = 0;
      var loop = function (_, meta) { paint(meta.mediaTime); id = video.requestVideoFrameCallback(loop); };
      id = video.requestVideoFrameCallback(loop);
      ctx.onLeave(function () { video.cancelVideoFrameCallback(id); });
    },
    step: function (k) {
      at = k;
      paint(now, true);
      if (Deck.static || Deck.reduced || Deck.instant || !SEEK[k]) return;
      try { video.currentTime = SEEK[k]; } catch (e) { /* not loaded yet: it plays from the start */ }
    },
    leave: function () { tick = -1; at = 0; }
  });
})();
