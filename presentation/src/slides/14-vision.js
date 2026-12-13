/* 14 What the camera sees: the part scrubber, the PE1 flash and the scan sweep follow the video clock.
   Times and camera moves are those of video-src/compositions/camera-eye.html (20.8 s): each part starts at o
   and is captured at c (PE1 fires); 0.4 s later the camera pushes in for 1 s (power3.inOut) to a 1.5x hold on
   the part; the mask appears at c + 1.2 s. The sweep runs over the detector's 640 x 640 window (camera px
   678..1958 x 80..1360 of the 2560 x 1440 frame) from c + 0.35 s to c + 1.15 s, riding the push-in, so it
   ends as the mask lands. Coordinates are the 1920 x 1080 cut's px (.s14-stage maps them onto the square crop).
   A click on a part jumps the video to that part. ?static: the CSS shows the ok box's hold frame. */
(() => {
  const END = 20.8;
  const PARTS = [
    { o: 0, c: 1.6, hold: [-364.125, -401.625] },     // ok box: rides in, captured at 1.6 s
    { o: 8.0, c: 8.0, hold: [-482.25, -203.0625] },   // rework jar: starts on its capture frame
    { o: 14.4, c: 14.4, hold: [-473.25, -343.125] },  // scrap can: starts on its capture frame
  ];
  const WIN = [678, 80, 1958, 1360];   // detector window, camera px
  const K = 0.75;                      // camera px -> video px
  const SW = { a: 0.35, b: 1.15, w: 1000, h: 190 };   // sweep phase after c (s), element size (px)

  const clamp01 = (x) => Math.max(0, Math.min(1, x));
  const power3InOut = (p) => (p < 0.5 ? 8 * p ** 4 : 1 - (-2 * p + 2) ** 4 / 2);
  const partAt = (t) => (t >= PARTS[2].o ? 2 : t >= PARTS[1].o ? 1 : 0);
  function camAt(P, t) {   // the composition's camera transform (scale s, then x, y) at time t
    const e = power3InOut(clamp01((t - (P.c + 0.4)) / 1.0));
    return { s: 1 + 0.5 * e, x: P.hold[0] * e, y: P.hold[1] * e };
  }

  Deck.register(14, {
    enter(el, ctx) {
      const v = ctx.$('.s14-vid');
      const cases = ctx.$$('.s14-case');
      const fills = cases.map((b) => b.querySelector('.s14-case__fill'));
      const cam = ctx.$('.s14-cam');
      const sweep = ctx.$('.s14-sweep');
      let now = -1;
      let last = -1;

      function show(i, p) {
        if (i !== now) {
          cases.forEach((b, k) => {
            b.classList.toggle('is-now', k === i);
            b.setAttribute('aria-pressed', String(k === i));
          });
          fills.forEach((f, k) => { if (k !== i) f.style.transform = ''; });
          now = i;
        }
        if (p != null) fills[i].style.transform = `scaleX(${p.toFixed(4)})`;
      }
      function trig() {
        cam.classList.remove('is-trig');
        void cam.offsetWidth;   // restart the flash
        cam.classList.add('is-trig');
      }
      function reset() {
        show(0, null);
        fills.forEach((f) => { f.style.transform = ''; });
        sweep.style.opacity = '0';
        cam.classList.remove('is-trig');
      }

      if (Deck.static || !v) { show(0, null); return; }
      show(0, 0);

      function frame(t) {
        const i = partAt(t);
        const P = PARTS[i];
        const next = i < 2 ? PARTS[i + 1].o : END;
        show(i, clamp01((t - P.o) / (next - P.o)));

        const synced = Math.abs((v.duration || 0) - END) < 0.75;   // the 20.8 s cut, not an older render
        if (synced) PARTS.forEach((Q) => { if (last < Q.c && t >= Q.c && t - Q.c < 0.25) trig(); });
        last = t;

        const ph = t - P.c;
        if (!synced || Deck.reduced || ph < SW.a || ph > SW.b) { sweep.style.opacity = '0'; return; }
        const q = (ph - SW.a) / (SW.b - SW.a);
        const C = camAt(P, t);
        const k = C.s * K;
        const x0 = C.x + k * WIN[0];
        const x1 = C.x + k * WIN[2];
        const y = C.y + k * (WIN[1] + q * (WIN[3] - WIN[1]));
        sweep.style.transform = `translate(${x0.toFixed(1)}px, ${(y - SW.h).toFixed(1)}px) scaleX(${((x1 - x0) / SW.w).toFixed(4)})`;
        sweep.style.opacity = Math.min(1, q / 0.1, (1 - q) / 0.15).toFixed(3);
      }

      const clock = Deck.videoClock ? Deck.videoClock(v) : null;
      if (clock) clock.onFrame((t) => frame(t));
      else ctx.loop(() => { frame(v.currentTime || 0); });

      function onCase(e) {
        const b = e.currentTarget;
        const t = PARTS[+b.dataset.case].o;
        last = t - 0.01;   // a jump onto a capture frame fires PE1 too
        if (clock) clock.seek(t);
        else { try { v.currentTime = t; } catch (err) { /* not loaded yet */ } }
        const p = v.play();
        if (p && p.catch) p.catch(() => {});
        b.blur();
      }
      cases.forEach((b) => b.addEventListener('click', onCase));
      ctx.onLeave(() => {
        cases.forEach((b) => b.removeEventListener('click', onCase));
        reset();
      });
    },
  });
})();
