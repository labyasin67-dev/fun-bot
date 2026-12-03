(function () {
  const canvas = document.getElementById("space-bg");
  if (!canvas || !canvas.getContext) return;

  const ctx = canvas.getContext("2d", { alpha: false });
  const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const isMobile = window.matchMedia("(max-width: 800px)").matches;

  let width = 0;
  let height = 0;
  let dpr = 1;
  let motes = [];
  let last = 0;
  let running = false;
  let t0 = 0;

  function resize() {
    dpr = Math.min(window.devicePixelRatio || 1, 2);
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);
    canvas.style.width = width + "px";
    canvas.style.height = height + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    seed();
    if (reduced) draw(0);
  }

  function seed() {
    const count = isMobile ? 36 : 70;
    motes = [];
    for (let i = 0; i < count; i++) {
      motes.push({
        x: Math.random() * width,
        y: Math.random() * height,
        r: 0.4 + Math.random() * 1.3,
        a: 0.08 + Math.random() * 0.22,
        phase: Math.random() * Math.PI * 2,
        drift: 0.004 + Math.random() * 0.012,
        hue: Math.random() < 0.7 ? "200, 90%, 80%" : "204, 40%, 96%",
      });
    }
  }

  function fillBackground(t) {
    ctx.fillStyle = "#08090f";
    ctx.fillRect(0, 0, width, height);

    const pulse = reduced ? 1 : 0.85 + 0.15 * Math.sin((t || 0) * 0.00015);

    const top = ctx.createRadialGradient(
      width * 0.5,
      -height * 0.05,
      0,
      width * 0.5,
      -height * 0.05,
      Math.max(width, height) * 0.7
    );
    top.addColorStop(0, "rgba(56, 189, 248," + (0.14 * pulse) + ")");
    top.addColorStop(0.45, "rgba(37, 99, 170, 0.06)");
    top.addColorStop(1, "rgba(8, 9, 15, 0)");
    ctx.fillStyle = top;
    ctx.fillRect(0, 0, width, height);

    const left = ctx.createRadialGradient(
      -width * 0.05,
      height * 0.35,
      0,
      -width * 0.05,
      height * 0.35,
      width * 0.55
    );
    left.addColorStop(0, "rgba(14, 116, 144, 0.10)");
    left.addColorStop(1, "rgba(8, 9, 15, 0)");
    ctx.fillStyle = left;
    ctx.fillRect(0, 0, width, height);

    const right = ctx.createRadialGradient(
      width * 1.05,
      height * 0.85,
      0,
      width * 1.05,
      height * 0.85,
      width * 0.6
    );
    right.addColorStop(0, "rgba(30, 64, 175, 0.10)");
    right.addColorStop(1, "rgba(8, 9, 15, 0)");
    ctx.fillStyle = right;
    ctx.fillRect(0, 0, width, height);
  }

  function draw(t) {
    fillBackground(t);
    for (const m of motes) {
      const tw = reduced ? 1 : 0.65 + 0.35 * Math.sin((t || 0) * 0.0012 + m.phase);
      ctx.beginPath();
      ctx.fillStyle = "hsla(" + m.hue + "," + (m.a * tw) + ")";
      ctx.arc(m.x, m.y, m.r, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function frame(t) {
    if (!running) return;
    if (!t0) t0 = t;
    const dt = last ? Math.min(t - last, 40) : 16;
    last = t;
    if (!reduced) {
      for (const m of motes) {
        m.y += m.drift * dt;
        if (m.y > height + 2) {
          m.y = -2;
          m.x = Math.random() * width;
        }
      }
    }
    draw(t);
    requestAnimationFrame(frame);
  }

  function start() {
    if (reduced) {
      draw(0);
      return;
    }
    if (running) return;
    running = true;
    last = 0;
    t0 = 0;
    requestAnimationFrame(frame);
  }

  function stop() {
    running = false;
  }

  document.addEventListener("visibilitychange", function () {
    if (document.hidden) stop();
    else start();
  });

  window.addEventListener("resize", resize);
  resize();
  start();
})();
