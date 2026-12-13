      // ---- follow camera (shared by full-run, softmotion, defect-sorting; kept in sync by hand) ----
      // the hero part or the TCP from the clip.json sidecar (TRACKS), smoothed, held at a screen point
      function trackAt(shot, key, t, half) {
        const T = TRACKS[shot];
        if (!T) return null;
        let sx = 0, sy = 0, n = 0, best = null, bd = 1e9;
        T[key].forEach((p, i) => {
          const d = Math.abs(T.t0 + i * T.dt - t);
          if (!p) return;
          if (d <= half) { sx += p[0]; sy += p[1]; n++; }
          if (d < bd) { bd = d; best = p; }
        });
        return n ? [sx / n, sy / n] : best;
      }
      function ramp(keys) {                 // [[t, scale], ...] -> scale(t), eased in-out between keys
        return (t) => {
          if (t <= keys[0][0]) return keys[0][1];
          for (let i = 1; i < keys.length; i++) {
            if (t > keys[i][0]) continue;
            const [t0, a] = keys[i - 1], [t1, b] = keys[i], u = (t - t0) / Math.max(1e-6, t1 - t0);
            return a + (b - a) * (u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2);
          }
          return keys[keys.length - 1][1];
        };
      }
      // c = { s: scale(t), on: "hero" | "tcp" | null, fixed: [x, y] instead of a track, w: follow weight,
      //       at: [x, y] screen point for the tracked point, base: [cx, cy],
      //       smooth: half window (s), shift: clip time offset (loop-in layers) }
      function follow(id, shot, a, b, c) {
        const N = Math.max(2, Math.round((b - a) / 0.2)), st = [];
        for (let i = 0; i <= N; i++) {
          const t = a + ((b - a) * i) / N, s = c.s(t);
          let [cx, cy] = c.base;
          const p = c.fixed || (c.on ? trackAt(shot, c.on, t + (c.shift || 0), c.smooth || 0.4) : null);
          if (p) {
            cx += c.w * (p[0] - (c.at[0] - W / 2) / s - cx);
            cy += c.w * (p[1] - (c.at[1] - H / 2) / s - cy);
          }
          st.push(cam(s, cx, cy));
        }
        for (let i = 0; i < N; i++) {
          tw("#" + id, st[i], Object.assign({}, st[i + 1], { duration: (b - a) / N, ease: "none" }), a + ((b - a) * i) / N);
        }
      }
