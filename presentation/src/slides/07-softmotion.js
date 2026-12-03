/* Slide 07: SoftMotion. One clock, the video, drives the step list, the ePickStep chip, the scrubber and the plan
   view (belt, parts, PCS_1, the cup and the arm). Click a step: the video jumps to it and pauses there; click it
   again (or the play button): it plays on. Click or drag the scrubber to seek.

   Times: the video's timing (assets/video/softmotion.timing.json, inlined by the build as the video's
   data-timing; read through Deck.videoClock) or, without it, the data-at of the list items (tools/sync_timing.py).
   Geometry, belt frame [mm] (+x along the flow, +y toward the bins): GVL_CellGeometry and GVL_Params.
   Motion shape from the recording the video is cut from (deck_quality_1): tracking starts as the part reaches
   PE2; the point-to-point moves swing around the base on the downstream side, out and back; the next part
   rides 918 mm behind. Without a playable video a timer stands in for it. */
(function () {
  if (!window.Deck) return;

  // --- the cell (belt frame, mm) ---
  var PE1 = 300, PE2 = 1050;                             // PE1_X, PE2_X (pick window start)
  var BASE = { x: 1500, y: 550 };                        // robot base: machine 0, 0 (BELT_ORIGIN -1500, -550)
  var READY = { x: 1400, y: 0, z: 300 };                 // READY_POSE (machine -100, -550, 300)
  var BIN_X = [1000, 1200, 1400, 1600, 1800, 2000];      // BIN_DROP X -500 .. 500: A B C R S Q
  var BIN_Y = 1100, BIN_Z = 300, RETRACT = 100;          // BIN_DROP Y 550, Z 300; RETRACT_HEIGHT
  var V = 100;                                           // GVL_Params.lrBeltSpeed [mm/s]
  var APPROACH = 80, DEPTH = 5;                          // lrApproachHeight, lrPickDepth
  var GRIP_H = { box: 56.39, jar: 81.19, can: 83.46 };   // PART_HEIGHTS (grip height per class)
  var SPACING = 918;                                     // next part behind the hero in the recording
  var PART_Y = 3;                                        // the parts ride on the belt's centre line

  // --- plan view px (inside .s07-plan; the CSS uses the same numbers) ---
  // x to scale; y eases from the belt past the base to the bins (one smooth curve, so arcs stay smooth)
  var X0 = 40, KX = 0.8, Y0 = 45, YA = 0.23118, YB = -7.3223e-5;
  function px(x) { return X0 + x * KX; }
  function py(y) { return Y0 + y * YA + y * y * YB; }
  var PART_PX = 66;                                      // cutout height on the belt
  var LID = -0.33;                                       // lid centre above the cutout centre (x height)
  var LIFT_PX = 0.1;                                     // px up per mm of height
  var CHEVRON = 120;                                     // belt pattern period [px]
  var DWELL = 230;                                       // ms a list row stays lit at least while playing
  var FADE = 0.4;                                        // s: the parts swap at the loop seam

  var s = null;                                          // nodes and state of the current entry

  function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }
  function c01(v) { return clamp(v, 0, 1); }
  function lerp(a, b, u) { return a + (b - a) * u; }
  function inOut(u) { u = c01(u); return u < .5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2; }
  function outBack(u) { u = c01(u); var c = 1.70158; return 1 + (c + 1) * Math.pow(u - 1, 3) + c * Math.pow(u - 1, 2); }
  // trapezoid velocity profile (PTP: short ramps, constant speed), as in the recording
  function trap(u, a) {
    u = c01(u); a = a || .09;
    var vm = 1 / (1 - a);
    if (u < a) return vm * u * u / (2 * a);
    if (u > 1 - a) return 1 - vm * (1 - u) * (1 - u) / (2 * a);
    return vm * (a / 2 + u - a);
  }
  function polar(p) { var dx = p.x - BASE.x, dy = p.y - BASE.y; return { a: Math.atan2(dy, dx), r: Math.sqrt(dx * dx + dy * dy) }; }
  // a joint-space move seen from above: J1 turns from a to b without wrapping (always past 0, downstream)
  function ptp(p0, p1, u) {
    var A = polar(p0), B = polar(p1), k = trap(u);
    var a = lerp(A.a, B.a, k), r = lerp(A.r, B.r, k);
    return { x: BASE.x + r * Math.cos(a), y: BASE.y + r * Math.sin(a) };
  }
  function cls(name) { return /^box/.test(name) ? 'box' : /^jar/.test(name) ? 'jar' : 'can'; }

  function place(node, x, y, sc, op, extra) {
    node.style.transform = 'translate3d(' + x.toFixed(2) + 'px,' + y.toFixed(2) + 'px,0)' + (extra || '') +
      (sc !== 1 ? ' scale(' + sc.toFixed(3) + ')' : '');
    node.style.opacity = op >= 1 ? '1' : op <= 0 ? '0' : op.toFixed(3);
  }

  // ---------- times: the video's timing JSON first, else the list's data-at ----------
  function readTimes(el, rows, timing) {
    var enums = rows.map(function (r) { return r.getAttribute('data-enum'); });
    var byEnum = {};
    if (timing && timing.steps) timing.steps.forEach(function (st) { byEnum[st.enum] = +st.data_at; });
    var at = rows.map(function (r, k) {
      var v = byEnum[enums[k]];
      return isFinite(v) ? v : parseFloat(r.getAttribute('data-at')) || 0;
    });
    var after = {};
    if (timing && timing.after_release) timing.after_release.forEach(function (st) { after[st.enum] = +st.at; });
    var cyc = (timing && +(timing.data_cycle || timing.duration_s)) ||
      parseFloat(el.querySelector('.s07-steps').getAttribute('data-cycle')) || 12;
    var T = {};
    enums.forEach(function (e, k) { T[e] = at[k]; });
    T.Retract = isFinite(after.Retract) ? after.Retract : T.Release + .22;
    T.MoveReady = isFinite(after.MoveReady) ? after.MoveReady : T.Retract + .58;
    T.Home = Math.min(T.MoveReady + (T.Release - T.MoveToBin) * .95, cyc - .3);   // back at Ready
    return { enums: enums, at: at, T: T, cycle: cyc };
  }

  function setup(el, ctx) {
    var video = el.querySelector('.vid');
    var vc = typeof Deck.videoClock === 'function' && video ? Deck.videoClock(video) : null;
    var timing = (vc && vc.timing) || null;
    if (!timing && video && video.dataset.timing) { try { timing = JSON.parse(video.dataset.timing); } catch (e) { timing = null; } }
    var rows = Array.prototype.slice.call(el.querySelectorAll('.s07-step'));
    var tm = readTimes(el, rows, timing);
    var plan = el.querySelector('.s07-plan');
    var hero = (timing && timing.hero_part) || plan.getAttribute('data-hero') || 'can_ok';
    var next = (timing && timing.next_part) || plan.getAttribute('data-next') || hero;
    var bin = clamp(parseInt((timing && timing.hero_bin != null ? timing.hero_bin : plan.getAttribute('data-bin')), 10) || 0, 0, 5);
    var parts = el.querySelectorAll('.s07-part');
    var shadows = el.querySelectorAll('.s07-shadow');
    var dir = 'assets/renders/parts/cutouts/';
    if (parts[0].getAttribute('src') !== dir + hero + '.png') parts[0].setAttribute('src', dir + hero + '.png');
    if (parts[1].getAttribute('src') !== dir + next + '.png') parts[1].setAttribute('src', dir + next + '.png');
    var ticks = Array.prototype.slice.call(el.querySelectorAll('.s07-tick'));
    var st = {
      el: el, ctx: ctx, video: video, vc: vc,
      rows: rows, buttons: rows.map(function (r) { return r.querySelector('button'); }),
      enums: tm.enums, at: tm.at, T: tm.T, cycle: tm.cycle,
      bin: bin, grip: GRIP_H[cls(hero)],
      pill: el.querySelector('.s07-pill'),
      chip: el.querySelector('.s07-step-chip'),
      P: parts[0], Q: parts[1], shP: shadows[0], shQ: shadows[1],
      pcs: el.querySelector('.s07-pcs'),
      vac: el.querySelector('.s07-vac'),
      tcp: el.querySelector('.s07-tcp'),
      arm: el.querySelector('.s07-arm'),
      surface: el.querySelector('.s07-belt__surface'),
      hit1: el.querySelector('.s07-beam--pe1 .s07-beam__hit'),
      hit2: el.querySelector('.s07-beam--pe2 .s07-beam__hit'),
      binFront: el.querySelector('.s07-bins--front .s07-bin[data-bin="' + bin + '"]'),
      scrub: el.querySelector('.s07-scrub'),
      fill: el.querySelector('.s07-scrub__fill'),
      head: el.querySelector('.s07-scrub__head'),
      ticks: ticks,
      spine: el.querySelector('.s07-spine'),
      spanRow: el.querySelector('.s07-step--span'),
      band: el.querySelector('.s07-scrub__span'),
      tops: [], shown: null, val: null, lastChange: 0, pinned: -1, hold: false,
      timer: { t: 0, t0: performance.now() },
      lastT: -1, paused: null, binLit: null
    };
    // ticks at the step times (a row and its tick light together on hover: data-link)
    ticks.forEach(function (tk, k) { tk.style.left = (st.at[k] / st.cycle * 960).toFixed(1) + 'px'; });
    st.band.style.left = (st.T.StartTracking / st.cycle * 960).toFixed(1) + 'px';
    st.band.style.width = ((st.T.MoveToBin - st.T.StartTracking) / st.cycle * 960).toFixed(1) + 'px';
    // a step that starts with the next one (StartTracking and Approach share a log sample) is skipped by the pill
    st.zero = st.at.map(function (a, k) { return k + 1 < st.at.length && st.at[k + 1] - a < 1e-3; });
    st.span = -1;
    st.scrub.setAttribute('aria-valuemax', String(st.cycle));
    return st;
  }

  // ---------- the clock ----------
  function videoUsable() {
    var v = s.video;
    return !!(v && v.getAttribute('src') && !v.error && v.readyState >= 2);
  }
  function now() {
    if (videoUsable()) return ((s.video.currentTime % s.cycle) + s.cycle) % s.cycle;
    var tm = s.timer;
    if (!s.hold) tm.t = ((performance.now() - tm.t0) / 1000) % s.cycle;
    return tm.t;
  }
  function seek(t) {
    t = clamp(t, 0, s.cycle - .02);
    s.timer.t = t;
    s.timer.t0 = performance.now() - t * 1000;
    if (s.video && s.video.getAttribute('src')) {
      if (s.vc) s.vc.seek(t);
      else { try { s.video.currentTime = t; } catch (e) { /* not loaded yet */ } }
    }
  }
  // only the presenter holds the video (a step or the scrubber); the engine plays it on entry
  function pause() {
    s.hold = true;
    if (s.video) s.video.pause();
  }
  function play() {
    s.timer.t0 = performance.now() - s.timer.t * 1000;
    s.hold = false;
    if (s.video && s.video.getAttribute('src')) {
      var p = s.video.play();
      if (p && p.catch) p.catch(function () {});
    }
  }

  // ---------- the list, the chip and the scrubber ----------
  function wantAt(t) {
    var T = s.T, i = 0;
    for (var k = 0; k < s.at.length; k++) if (t >= s.at[k] - 1e-3) i = k;
    if (t >= T.MoveReady) return 9;
    if (t >= T.Retract) return 8;
    return i;
  }
  function chipValue(i) { return i < 8 ? s.enums[i] : i === 8 ? 'Retract' : 'MoveReady'; }

  function showStep(i, playing, ms) {
    if (s.tops.length !== s.rows.length || !s.tops[s.tops.length - 1]) {
      s.tops = s.rows.map(function (r) { return r.offsetTop; });
      s.shown = null;
    }
    // while playing, a step that lasts a few ms (Grip: 40 ms) still lights for DWELL ms; a step that shares its
    // start with the next one (StartTracking) is passed over: its span shows it
    var show = i;
    if (playing && s.shown !== null && i > s.shown && s.shown < 8 && i - s.shown <= 3) {
      if (ms - s.lastChange < DWELL) show = s.shown;
      else { show = s.shown + 1; while (show < i && s.zero[show]) show++; }
    }
    if (show !== s.shown) {
      for (var k = 0; k < s.rows.length; k++) {
        if (s.rows[k] !== s.spanRow) s.rows[k].classList.toggle('is-done', k < show);   // the span has its own
        s.rows[k].classList.toggle('is-current', k === show);
        s.rows[k].classList.toggle('is-pinned', k === show && k === s.pinned);
        s.buttons[k].setAttribute('aria-pressed', k === s.pinned ? 'true' : 'false');
        s.ticks[k].classList.toggle('is-done', k <= show);
      }
      if (show < 8) {
        var back = s.shown === null || show < s.shown;
        if (back) s.pill.classList.add('is-jump');
        s.pill.style.transform = 'translateY(' + s.tops[show] + 'px)';
        s.pill.style.opacity = '1';
        if (back) { void s.pill.offsetWidth; s.pill.classList.remove('is-jump'); }
      } else {
        s.pill.style.opacity = '0';
      }
      s.shown = show;
      s.lastChange = ms;
    }
    var v = chipValue(show);
    if (v !== s.val) {
      if (typeof Deck.chip === 'function') Deck.chip(s.chip, v);
      else { s.chip.dataset.val = v; s.chip.querySelector('.chip__val').textContent = v; }
      s.val = v;
    }
  }

  // Track belt: MC_TrackConveyorBelt is on from StartTracking until the tracked lift is done (MoveToBin)
  function showSpan(t) {
    var st = t < s.T.StartTracking ? 0 : t < s.T.MoveToBin ? 1 : 2;
    if (st === s.span) return;
    s.span = st;
    s.spine.classList.toggle('is-active', st === 1);
    s.spine.classList.toggle('is-done', st === 2);
    s.spanRow.classList.toggle('is-active', st === 1);
    s.spanRow.classList.toggle('is-done', st === 2);
  }

  function showScrub(t) {
    var u = t / s.cycle;
    s.fill.style.transform = 'scaleX(' + u.toFixed(4) + ')';
    s.head.style.transform = 'translateX(' + (u * 960).toFixed(1) + 'px)';
    s.scrub.setAttribute('aria-valuenow', t.toFixed(1));
  }

  function showPaused(paused) {
    if (paused === s.paused) return;
    s.paused = paused;
    s.el.classList.toggle('s07-is-paused', paused);
    if (!paused && s.pinned >= 0) {
      var k = s.pinned;
      s.pinned = -1;
      s.rows[k].classList.remove('is-pinned');
      s.buttons[k].setAttribute('aria-pressed', 'false');
    }
  }

  // ---------- the plan view at time t ----------
  function heroX(t) { return PE2 + V * (t - s.T.StartTracking); }

  function render(t) {
    var T = s.T, cyc = s.cycle;
    var lidP = LID * PART_PX;

    // the hero part: on the belt (tracked from PE2), held, swung to its bin, dropped in
    var gx, gy, lift = 0, sink = 0, op = 1, held = false;
    var pBin = { x: BIN_X[s.bin], y: BIN_Y };
    var p0 = { x: heroX(T.MoveToBin), y: PART_Y };
    var zTcp = READY.z;
    if (t < T.MoveToBin) {
      gx = heroX(t); gy = PART_Y;
      if (t >= T.Grip) {
        held = true;
        lift = t < T.Lift ? 0 : lerp(0, APPROACH + DEPTH, inOut((t - T.Lift) / Math.max(.05, T.MoveToBin - T.Lift)));
      }
    } else if (t < T.Release) {
      var q = ptp(p0, pBin, (t - T.MoveToBin) / (T.Release - T.MoveToBin));
      gx = q.x; gy = q.y; held = true;
      lift = lerp(APPROACH + DEPTH, BIN_Z - s.grip, inOut((t - T.MoveToBin) / (T.Release - T.MoveToBin)));
    } else {
      gx = pBin.x; gy = pBin.y;
      var d = c01((t - T.Release) / .35);
      lift = (BIN_Z - s.grip) * (1 - d * d);
      sink = 30 * d * d;
      op = 1 - c01((t - T.Release - .9) / .35);
    }
    // the loop seam: the hero rides in again at its first position
    if (t > cyc - FADE) { gx = heroX(t - cyc); gy = PART_Y; lift = 0; sink = 0; held = false; op = c01((t - (cyc - FADE)) / FADE); }
    var hx = px(gx), hy = py(gy);
    var hs = 1 + lift * .0008;
    var hImgY = hy - lift * LIFT_PX + sink;
    place(s.P, hx, hImgY, hs, op, ' translate(-50%,-50%)');
    place(s.shP, hx, hy + PART_PX * .42, 1 - c01(lift / 600), op * (sink ? 0 : 1) * (1 - c01(lift / 400) * .5));

    // the next part, SPACING behind; it fades out at the seam (the video cuts back to the hero)
    var nx = heroX(t) - SPACING;
    var nOp = c01((nx - 30) / 40) * (t > cyc - FADE ? 1 - c01((t - (cyc - FADE)) / FADE) : 1);
    place(s.Q, px(nx), py(PART_Y), 1, nOp, ' translate(-50%,-50%)');
    place(s.shQ, px(nx), py(PART_Y) + PART_PX * .42, 1, nOp);

    // photo-eyes break while a part on the belt is in the beam
    var onBelt = !held && t < T.MoveToBin;
    s.hit1.style.opacity = Math.abs(nx - PE1) < 45 && nOp > .5 ? '1' : '0';
    s.hit2.style.opacity = (onBelt && Math.abs(gx - PE2) < 45) || Math.abs(nx - PE2) < 45 ? '1' : '0';

    // PCS_1: fixed to the part by MC_TrackConveyorBelt, from StartTracking until the tracked lift is done
    var pcsOp = t >= T.StartTracking && t < T.MoveToBin ? 1
      : t >= T.MoveToBin && t < T.MoveToBin + .25 ? 1 - c01((t - T.MoveToBin) / .25) : 0;
    if (t > cyc - FADE) pcsOp = 0;
    place(s.pcs, hx, hImgY, (1.5 - .5 * outBack((t - T.StartTracking) / .45)) * hs, pcsOp);

    // the cup (TCP): Ready, approach in PCS_1, down, grip, lift, PTP to the bin, release, retract, PTP to Ready
    var lid = { x: hx, y: hImgY + lidP * hs };
    var ready = { x: px(READY.x), y: py(READY.y) };
    var tcp = ready;
    if (t >= T.Approach && t < T.Descend) {
      var a = inOut((t - T.Approach) / (T.Descend - T.Approach));
      var lid0 = { x: px(heroX(T.Approach)), y: py(PART_Y) + lidP };
      tcp = { x: lid.x + (ready.x - lid0.x) * (1 - a), y: lid.y + (ready.y - lid0.y) * (1 - a) };   // in PCS_1
      zTcp = lerp(READY.z, s.grip + APPROACH, a);
    } else if (t >= T.Descend && t < T.Release) {
      tcp = lid;
      zTcp = t < T.Grip ? lerp(s.grip + APPROACH, s.grip - DEPTH, inOut((t - T.Descend) / (T.Grip - T.Descend))) : s.grip + lift;
    } else if (t >= T.Release && t < T.MoveReady) {
      tcp = { x: px(pBin.x), y: py(pBin.y) - (BIN_Z - s.grip) * LIFT_PX + lidP * (1 + (BIN_Z - s.grip) * .0008) };
      zTcp = BIN_Z + RETRACT * inOut((t - T.Retract) / (T.MoveReady - T.Retract));
    } else if (t >= T.MoveReady && t < T.Home) {
      var u = (t - T.MoveReady) / (T.Home - T.MoveReady);
      var r = ptp(pBin, READY, u);
      var from = { x: px(pBin.x), y: py(pBin.y) - (BIN_Z - s.grip) * LIFT_PX + lidP };
      var pr = { x: px(r.x), y: py(r.y) };
      var w = inOut(u);                                   // ease the cup's small offset at the bin into Ready
      tcp = { x: pr.x + (from.x - px(pBin.x)) * (1 - w), y: pr.y + (from.y - py(pBin.y)) * (1 - w) };
      zTcp = lerp(BIN_Z + RETRACT, READY.z, u);
    }
    place(s.tcp, tcp.x, tcp.y, .78 + zTcp * .0016, 1);
    var vacOp = t >= T.Grip && t < T.Release ? c01((t - T.Grip) / .08) : t >= T.Release ? 1 - c01((t - T.Release) / .2) : 0;
    if (t > cyc - FADE) vacOp = 0;
    place(s.vac, tcp.x, tcp.y, .9 + lift * .0008, vacOp);

    // the arm: from the base to the cup
    var bx = px(BASE.x), by = py(BASE.y);
    var dx = tcp.x - bx, dy = tcp.y - by;
    s.arm.style.transform = 'rotate(' + (Math.atan2(dy, dx) * 180 / Math.PI).toFixed(2) + 'deg) scaleX(' +
      (Math.sqrt(dx * dx + dy * dy) / 100).toFixed(4) + ')';

    // the bin lights when the part drops in
    var lit = t >= T.Release + .12 && t < T.Release + 1.5;
    if (lit !== s.binLit) { s.binFront.classList.toggle('is-current', lit); s.binLit = lit; }

    // the belt surface at the belt speed (0.8 px/mm: 960 px per 12 s, a whole number of patterns)
    var shift = ((V * KX * t) % CHEVRON + CHEVRON) % CHEVRON;
    s.surface.style.transform = 'translate3d(' + shift.toFixed(2) + 'px,0,0)';
  }

  function frame() {
    var ms = performance.now();
    var t = now();
    var playing = !s.hold;
    showPaused(s.hold);
    var i = s.pinned >= 0 ? s.pinned : wantAt(t);
    showStep(i, playing && s.pinned < 0, ms);
    showSpan(t);
    if (Math.abs(t - s.lastT) > 1e-4) {
      render(t);
      showScrub(t);
      s.lastT = t;
    }
  }

  // ---------- interaction ----------
  // where a click on row k holds the video: just inside the step (at its very start if the next step
  // starts at the same time)
  function seekTime(k) {
    var t0 = s.at[k], nxt = s.cycle;
    if (s.zero[k]) return t0 + .02;
    for (var j = 0; j < s.at.length; j++) if (s.at[j] > t0 + 1e-3) { nxt = s.at[j]; break; }
    return t0 + Math.min(.1, (nxt - t0) / 2);
  }
  function onRow(k) {
    if (s.pinned === k && s.hold) {                // second click: play on
      play();
      return;
    }
    s.pinned = k;
    seek(seekTime(k));
    pause();
    s.shown = null;
    frame();
  }
  function scrubTo(e) {
    var r = s.scrub.getBoundingClientRect();
    var u = c01((e.clientX - r.left) / r.width);
    if (s.pinned >= 0) { s.pinned = -1; s.shown = null; }
    seek(u * s.cycle);
  }

  function bind(ctx) {
    var el = s.el;
    var off = [];
    function on(node, ev, fn) { node.addEventListener(ev, fn); off.push(function () { node.removeEventListener(ev, fn); }); }
    s.buttons.forEach(function (b, k) {
      on(b, 'click', function (e) { e.stopPropagation(); b.blur(); if (s) onRow(k); });
    });
    var resume = el.querySelector('.s07-resume');
    on(resume, 'click', function (e) { e.stopPropagation(); resume.blur(); if (s) play(); });
    var drag = false;
    on(s.scrub, 'pointerdown', function (e) {
      if (!s || e.button !== 0) return;
      drag = true;
      try { s.scrub.setPointerCapture(e.pointerId); } catch (err) { /* old browser */ }
      scrubTo(e);
    });
    on(s.scrub, 'pointermove', function (e) { if (drag && s) scrubTo(e); });
    on(s.scrub, 'pointerup', function () { drag = false; });
    on(s.scrub, 'pointercancel', function () { drag = false; });
    on(s.scrub, 'click', function (e) { e.stopPropagation(); });
    ctx.onLeave(function () { off.forEach(function (f) { f(); }); });
  }

  Deck.register(7, {
    enter: function (el, ctx) {
      el.classList.remove('s07-is-paused');
      s = setup(el, ctx);
      if (Deck.static || document.documentElement.classList.contains('static')) {
        // ?static shows the poster: hold the whole slide at the poster's second
        var t = clamp(parseFloat(el.querySelector('.s07-video').getAttribute('data-poster-at')) || 0, 0, s.cycle - .02);
        render(t);
        showScrub(t);
        showStep(wantAt(t), false, 0);
        showSpan(t);
        return;
      }
      bind(ctx);
      frame();
      ctx.loop(function () { if (s) frame(); });     // the engine stops this loop on leave
    },
    leave: function (el) {
      el.classList.remove('s07-is-paused');
      if (s) s.binFront.classList.remove('is-current');
      s = null;
    }
  });
})();
