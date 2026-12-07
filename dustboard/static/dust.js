/* The dust field: slow ambient dust that drifts, drifts aside for the pointer, and (on the dashboard) reacts to the robot.
 * DustField(canvas, host, { robotEl, baseEl, reduceMotion }) -> { setMode(mode), stats() }
 * modes: away, run, evac, dock, stuck, offline. Without robotEl/baseEl only the ambient drift runs.
 * Shared by the dashboard, the sign-in page and the setup wizard. */
window.DustField = function DustField(canvas, host, opts = {}) {
    const ctx = canvas.getContext("2d");
    const stage = host, robotEl = opts.robotEl || null, baseEl = opts.baseEl || null, reduceMotion = !!opts.reduceMotion;
    let W = 0, H = 0, dpr = 1, parts = [], mode = "away", raf = 0, mouse = null, t = 0;
    const rnd = (a, b) => a + Math.random() * (b - a);

    function make(edge) {
      // dust lies thicker low in the room: bias y toward the floor
      const big = Math.random() < 0.18;
      const p = { x: rnd(0, W), y: H * Math.pow(Math.random(), 0.6), vx: rnd(-0.08, 0.08), vy: rnd(-0.08, 0.08),
                  r: big ? rnd(1.6, 3.2) : rnd(0.5, 1.3), a: big ? rnd(0.05, 0.14) : rnd(0.1, 0.38),
                  ph: rnd(0, 6.28), stream: false };
      if (edge) { // enter from a random edge
        const side = Math.floor(Math.random() * 4);
        if (side === 0) p.y = -4; else if (side === 1) p.y = H + 4; else if (side === 2) p.x = -4; else p.x = W + 4;
      }
      return p;
    }
    function resize() {
      const r = stage.getBoundingClientRect();
      dpr = Math.min(2, window.devicePixelRatio || 1);
      W = r.width; H = r.height;
      canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const want = Math.round(Math.min(520, (W * H) / 1500));
      while (parts.length < want) parts.push(make(false));
      parts.length = want;
      if (reduceMotion || !raf) draw();
    }
    function centre(el) {
      if (!el) return { x: -9999, y: -9999, rad: 0 };                  // no robot on this page: the air just drifts
      const s = stage.getBoundingClientRect(), r = el.getBoundingClientRect();
      return { x: r.left - s.left + r.width / 2, y: r.top - s.top + r.height / 2, rad: r.width / 2 };
    }
    function step() {
      t += 1;
      const rb = centre(robotEl), bs = centre(baseEl);
      const speed = mode === "offline" ? 0 : mode === "stuck" ? 0.25 : 1;
      for (const p of parts) {
        p.ph += 0.01;
        // ambient air: slow drift with a little wander
        p.vx += Math.cos(p.ph + p.y * 0.01) * 0.004;
        p.vy += Math.sin(p.ph + p.x * 0.01) * 0.004;
        const dx = rb.x - p.x, dy = rb.y - p.y, d = Math.hypot(dx, dy) || 1;
        if (mode === "run") { // drawn in, swirling round the brush, then gone
          const pull = Math.min(0.12, 30 / (d * d) + 0.012);
          p.vx += (dx / d) * pull - (dy / d) * 0.035;
          p.vy += (dy / d) * pull + (dx / d) * 0.035;
          if (d < rb.rad * 0.7) Object.assign(p, make(true));
        } else if (mode === "evac") { // from the robot up into the base
          if (p.stream) {
            const ex = bs.x - p.x, ey = bs.y - p.y, e = Math.hypot(ex, ey) || 1;
            p.vx += (ex / e) * 0.25; p.vy += (ey / e) * 0.25;
            if (e < 10) { Object.assign(p, make(false)); p.stream = false; }
          } else if (Math.random() < 0.004) {
            p.x = rb.x + rnd(-rb.rad * 0.3, rb.rad * 0.3); p.y = rb.y + rnd(-rb.rad * 0.2, 0);
            p.vx = 0; p.vy = -1; p.stream = true;
          }
        } else if (d < rb.rad * 0.95) { // dust settles round the robot, never on it
          p.vx -= (dx / d) * 0.02; p.vy -= (dy / d) * 0.02;
        }
        if (mouse) { // a hand through the air pushes dust aside
          const mx = p.x - mouse.x, my = p.y - mouse.y, m = Math.hypot(mx, my);
          if (m < 90 && m > 0.1) { const f = (1 - m / 90) * 0.18; p.vx += (mx / m) * f; p.vy += (my / m) * f; }
        }
        const damp = mode === "run" ? 0.94 : mode === "evac" && p.stream ? 0.9 : 0.97;
        p.vx *= damp; p.vy *= damp;
        const cap = mode === "run" ? 2.6 : p.stream ? 4 : 0.6;
        const v = Math.hypot(p.vx, p.vy); if (v > cap) { p.vx *= cap / v; p.vy *= cap / v; }
        p.x += p.vx * speed; p.y += p.vy * speed;
        if (p.x < -6) p.x = W + 6; else if (p.x > W + 6) p.x = -6;
        if (p.y < -6) p.y = H + 6; else if (p.y > H + 6) p.y = -6;
      }
    }
    function draw() {
      ctx.clearRect(0, 0, W, H);
      const dim = mode === "offline" ? 0.4 : 1;
      for (const p of parts) {
        const tw = 0.8 + 0.2 * Math.sin(p.ph * 1.3);
        const a = p.a * tw * dim;
        if (p.r > 1.5) { // a soft fluff: faint halo round a denser core
          ctx.fillStyle = `rgba(${DUST}, ${(a * 0.5).toFixed(3)})`;
          ctx.beginPath(); ctx.arc(p.x, p.y, p.r * 1.8, 0, 6.2832); ctx.fill();
        }
        ctx.fillStyle = `rgba(${DUST}, ${a.toFixed(3)})`;
        ctx.beginPath(); ctx.arc(p.x, p.y, p.r, 0, 6.2832); ctx.fill();
      }
    }
    const DUST = getComputedStyle(document.documentElement).getPropertyValue("--color-dust").trim() || "222,214,200";
    function loop() {
      if (document.hidden) { raf = 0; return; }
      step(); draw(); raf = requestAnimationFrame(loop);
    }
    function start() { if (!reduceMotion && !raf) raf = requestAnimationFrame(loop); }
    new ResizeObserver(resize).observe(stage);
    document.addEventListener("visibilitychange", () => { if (!document.hidden) start(); });
    stage.addEventListener("pointermove", e => { const r = stage.getBoundingClientRect(); mouse = { x: e.clientX - r.left, y: e.clientY - r.top }; });
    stage.addEventListener("pointerleave", () => { mouse = null; });
    resize(); start();
    return {
      setMode(m) { mode = m; if (reduceMotion) draw(); },
      stats() { const rb = centre(robotEl); return { mode, n: parts.length, raf: !!raf, t, rb,
        near: parts.filter(p => Math.hypot(p.x - rb.x, p.y - rb.y) < rb.rad * 2).length, stream: parts.filter(p => p.stream).length }; },
    };
};
