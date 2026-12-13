/* 19 Team: New Year snow. One canvas over the slide; the loop stops on leave. A still sprinkle in ?static
   and with reduced motion. */
Deck.register(19, (() => {
    const N = 110;
    let canvas = null;
    let raf = 0;
    let flakes = [];

    function draw(g) {
        g.clearRect(0, 0, 1920, 1080);
        for (const f of flakes) {
            g.beginPath();
            g.arc(f.x, f.y, f.r, 0, 6.2832);
            g.fillStyle = f.c;
            g.fill();
        }
    }

    function stop() {
        cancelAnimationFrame(raf);
        raf = 0;
        if (canvas) canvas.remove();
        canvas = null;
    }

    return {
        enter(el) {
            stop();
            canvas = document.createElement('canvas');
            canvas.className = 's19-snow';
            canvas.width = 1920;
            canvas.height = 1080;
            canvas.setAttribute('aria-hidden', 'true');
            el.appendChild(canvas);
            const g = canvas.getContext('2d');
            // white reads on the photos, the cool greys on the putty and the paper cards
            const colours = ['rgba(255,255,255,.95)', 'rgba(255,255,255,.85)', 'rgba(168,186,206,.7)', 'rgba(190,204,220,.75)'];
            const rnd = (a, b) => a + Math.random() * (b - a);
            flakes = Array.from({ length: N }, (_, i) => ({
                x: rnd(0, 1920), y: rnd(-20, 1080), r: rnd(2.5, 7), v: rnd(34, 92), w: rnd(8, 30), p: rnd(0, 6.28),
                c: colours[i % colours.length],
            }));
            draw(g);
            if (Deck.static || Deck.reduced) return;
            let last = performance.now();
            const tick = (now) => {
                const dt = Math.min(.05, (now - last) / 1000);
                last = now;
                for (const f of flakes) {
                    f.p += dt;
                    f.y += f.v * dt;
                    f.x += Math.sin(f.p) * f.w * dt;
                    if (f.y > 1090) { f.y = -10; f.x = rnd(0, 1920); }
                }
                draw(g);
                raf = requestAnimationFrame(tick);
            };
            raf = requestAnimationFrame(tick);
        },
        leave: stop,
    };
})());
