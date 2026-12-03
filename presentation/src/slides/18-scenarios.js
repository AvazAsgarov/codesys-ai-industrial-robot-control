/* 18 Scenarios: one recording per fault (the operator HMI | the robot). The shown fault's video drives the
   recovery strip and the GVL_Bridge.eState chip through Deck.videoClock and its timing file
   (assets/video/fault-scenario-<fault>.timing.json, inlined by the build as data-timing: events + eState).
   A video marked data-s18-pending is not rendered yet: it is never requested, its poster shows and the strip
   rests in its scripted end state (cell back in Execute). The recovery times count up through the engine
   (data-count-to on each row, a [data-step] host), and again here when a row lights on the way back. The strip's
   last step also names the live run's own time (recovery_s: an operator walks the HMI, so it is longer). */
Deck.register(18, (() => {
  // before the engine boots: a pending video loses its source, so nothing asks for a file that is not there
  document.querySelectorAll('[data-slide="18"] video[data-s18-pending]').forEach((v) => {
    v.removeAttribute('data-src');
    v.classList.add('ken');
  });

  const REST = ['EXECUTE', 'ok'];
  let models = null;
  let head = null;
  let clock = null;
  let cur = 0;
  let queued = false;
  let shownState = REST[0];

  const clamp = (x) => (x < 0 ? 0 : x > 1 ? 1 : x);
  const evTime = (tm, name) => {
    const e = tm && (tm.events || []).find((x) => x.event === name);
    return e ? +e.t : NaN;
  };
  function readTiming(v) {
    try { return v.dataset.timing ? JSON.parse(v.dataset.timing) : null; } catch (e) { return null; }
  }

  // one model per fault: its video, its strip variant, the times of its steps
  function build(el) {
    head = el.querySelector('.s18-playhead');
    const strips = [...el.querySelectorAll('.s18-strip .sv')];
    return [...el.querySelectorAll('.s18-vid')].map((v, i) => {
      const tm = readTiming(v);
      const sv = strips[i];
      const all = [...sv.querySelectorAll('.st')].map((li) => ({
        li, t: evTime(tm, li.dataset.ev), fill: li.querySelector('.st__line > i'),
      }));
      // a step the recording does not show (no such event in its timing) is left out of the strip
      if (tm) all.forEach((n) => { n.li.hidden = !Number.isFinite(n.t); });
      // the live run's time back in Execute (recovery_s, the film's own clock); none in the timing: no label
      const op = sv.querySelector('.st__op');
      if (op && tm) {
        const r = +tm.recovery_s;
        if (Number.isFinite(r)) op.querySelector('[data-s18-live]').textContent = String(Math.round(r));
        else op.hidden = true;
      }
      return {
        v, sv, tm,
        nodes: all.filter((n) => !n.li.hidden),
        live: !!(v.dataset.src && tm),
        end: tm ? +tm.duration_s || 0 : 0,
        fixed: evTime(tm, 'fixed'),
        adv: sv.querySelector('.st--ai'),
        xs: null,
      };
    });
  }

  function stateAt(tm, t) {
    let s = REST;
    ((tm && tm.eState) || []).forEach((e) => { if (+e[0] <= t + 1e-3) s = [e[1], e[2] || 'ok']; });
    return s;
  }
  function setState(el, s) {
    if (s[0] === shownState) return;
    shownState = s[0];
    const chip = el.querySelector('.s18-chip');
    if (chip) Deck.chip(chip, s[0], s[1]);
  }

  // the strip at video time t: steps reached light up, the segments fill, the playhead rides the line
  function render(el, m, t) {
    const n = m.nodes;
    if (!m.xs) {
      m.xs = n.map((x) => x.li.offsetLeft + 10);
      m.xEnd = m.sv.clientWidth - 9;
    }
    let last = -1;
    n.forEach((node, i) => {
      const lit = t >= node.t - 1e-3;
      if (lit) last = i;
      node.li.classList.toggle('is-lit', lit);
      const t1 = i + 1 < n.length ? n[i + 1].t : m.end;
      node.fill.style.transform = `scaleX(${clamp((t - node.t) / Math.max(t1 - node.t, 0.05)).toFixed(4)})`;
    });
    n.forEach((node, i) => node.li.classList.toggle('is-now', i === last));
    if (m.adv) m.adv.classList.toggle('is-done', t >= m.fixed);
    if (last < 0) {
      head.style.opacity = '0';
    } else {
      const t0 = n[last].t;
      const t1 = last + 1 < n.length ? n[last + 1].t : m.end;
      const x0 = m.xs[last];
      const x1 = last + 1 < n.length ? m.xs[last + 1] : m.xEnd;
      const x = x0 + (x1 - x0) * clamp((t - t0) / Math.max(t1 - t0, 0.05));
      head.style.opacity = '1';
      head.style.transform = `translateX(${x.toFixed(1)}px)`;
    }
    setState(el, stateAt(m.tm, t));
  }

  // the scripted end state: every step done, the cell back in Execute (no recording, ?static, leaving)
  function rest(el, m) {
    m.sv.classList.remove('is-live');
    m.nodes.forEach((node) => {
      node.li.classList.remove('is-lit', 'is-now');
      node.fill.style.transform = '';
    });
    if (m.adv) m.adv.classList.remove('is-done');
  }

  function stopClock() {
    if (clock) clock.stop();
    clock = null;
  }

  // show fault k: its first frame at once (also inside a restore), the video itself right after
  function show(el, ctx, k) {
    const m = models[k];
    const live = m.live && !Deck.static;
    stopClock();
    head.style.opacity = '0';
    el.querySelector('.s18-video').classList.toggle('is-live', live);
    if (live) {
      m.sv.classList.add('is-live');
      render(el, m, 0);
    } else {
      rest(el, m);
      setState(el, REST);
    }
    if (!queued) {
      queued = true;
      ctx.later(() => { queued = false; play(el, cur); }, 0);
    }
  }

  function play(el, k) {
    models.forEach((x, i) => { if (i !== k && x.live) x.v.pause(); });
    const m = models[k];
    if (!m.live || Deck.static) return;
    try { m.v.currentTime = 0; } catch (e) { /* not loaded yet */ }
    const p = m.v.play();
    if (p && p.catch) p.catch(() => {});
    stopClock();
    clock = Deck.videoClock(m.v);
    clock.onFrame((t) => render(el, m, t));
  }

  return {
    enter(el) {
      if (!models) models = build(el);
      queued = false;
      shownState = REST[0];
    },
    step(k, dir, el, ctx) {
      if (!models) models = build(el);
      cur = Math.max(0, Math.min(models.length - 1, k));
      // forward, the engine counts the new row up; back, this row lights again, so it counts again
      if (dir < 0 && !Deck.instant && !Deck.static) {
        const num = el.querySelector(`.fault--${cur} .fault__num`);
        if (num) Deck.count(num);
      }
      show(el, ctx, cur);
    },
    leave(el) {
      stopClock();
      queued = false;
      if (!models) return;
      models.forEach((m) => rest(el, m));
      head.style.opacity = '0';
      el.querySelector('.s18-video').classList.remove('is-live');
    },
  };
})());
