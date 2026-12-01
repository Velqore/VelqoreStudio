/* Velqore Studio — Cinematic 3D depth, spring tilt & volumetric ambient stage.
   Self-hosted, zero-dependency, CSP-compliant, respects prefers-reduced-motion. */
(function () {
  const REDUCED = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const FINE_POINTER = window.matchMedia && window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  /* ---------- 1. Spring-damped 3D Tilt + Specular Glare (event-delegated) */
  const TILT_SPEC = [
    { sel: ".phone", max: 11, lift: 18, scale: 1.03 },
    { sel: ".clip", max: 7, lift: 14, scale: 1.015 },
    { sel: ".tile", max: 6, lift: 10, scale: 1.012 },
    { sel: ".cell", max: 4.5, lift: 10, scale: 1.008 },
    { sel: ".mock", max: 5, lift: 10, scale: 1.01 },
    { sel: ".trio > div", max: 5, lift: 8, scale: 1.01 },
    { sel: ".plan", max: 6, lift: 8, scale: 1.012 },
    { sel: ".appcard", max: 3.5, lift: 6, scale: 1.005 },
    { sel: "[data-tilt]", max: 7, lift: 12, scale: 1.015 },
  ];

  const active = new Map();
  let rafId = 0;
  let lastTs = 0;

  function matchTilt(target) {
    if (!target || !target.closest) return null;
    for (let i = 0; i < TILT_SPEC.length; i++) {
      const el = target.closest(TILT_SPEC[i].sel);
      if (el && !el.closest("[inert]")) return { el, spec: TILT_SPEC[i] };
    }
    return null;
  }

  function ensureState(el, spec) {
    let s = active.get(el);
    if (!s) {
      s = { rx: 0, ry: 0, tx: 0, ty: 0, mx: 50, my: 50, tmx: 50, tmy: 50, p: 0, tp: 0, spec };
      active.set(el, s);
    }
    s.spec = spec;
    return s;
  }

  function tickTilt(ts) {
    const dt = lastTs ? Math.min(0.05, (ts - lastTs) / 1000) : 0.016;
    lastTs = ts;
    const k = 1 - Math.exp(-14 * dt);
    let any = false;

    active.forEach((s, el) => {
      if (!el.isConnected) {
        active.delete(el);
        return;
      }
      s.rx += (s.tx - s.rx) * k;
      s.ry += (s.ty - s.ry) * k;
      s.mx += (s.tmx - s.mx) * k;
      s.my += (s.tmy - s.my) * k;
      s.p += (s.tp - s.p) * k;

      const settled =
        Math.abs(s.tx - s.rx) < 0.02 &&
        Math.abs(s.ty - s.ry) < 0.02 &&
        Math.abs(s.tp - s.p) < 0.005;

      if (settled && s.tp === 0) {
        el.style.removeProperty("--rx");
        el.style.removeProperty("--ry");
        el.style.removeProperty("--tz");
        el.style.removeProperty("--ts");
        el.style.removeProperty("--ga");
        el.classList.remove("is-tilting");
        active.delete(el);
        return;
      }

      any = true;
      el.classList.add("is-tilting");
      el.style.setProperty("--rx", s.rx.toFixed(2) + "deg");
      el.style.setProperty("--ry", s.ry.toFixed(2) + "deg");
      el.style.setProperty("--mx", s.mx.toFixed(1) + "%");
      el.style.setProperty("--my", s.my.toFixed(1) + "%");
      el.style.setProperty("--tz", (s.p * s.spec.lift).toFixed(2) + "px");
      el.style.setProperty("--ts", (1 + s.p * (s.spec.scale - 1)).toFixed(4));
      el.style.setProperty("--ga", s.p.toFixed(3));
    });

    if (any) {
      rafId = requestAnimationFrame(tickTilt);
    } else {
      rafId = 0;
      lastTs = 0;
    }
  }

  function kickTilt() {
    if (!rafId) rafId = requestAnimationFrame(tickTilt);
  }

  if (!REDUCED && FINE_POINTER) {
    let hovered = null;

    document.addEventListener("pointermove", (e) => {
      if (e.pointerType && e.pointerType !== "mouse") return;
      const hit = matchTilt(e.target);
      if (hovered && (!hit || hit.el !== hovered)) {
        const prev = active.get(hovered);
        if (prev) { prev.tx = 0; prev.ty = 0; prev.tp = 0; kickTilt(); }
        hovered = null;
      }
      if (!hit) return;
      hovered = hit.el;
      const rect = hit.el.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
      const s = ensureState(hit.el, hit.spec);
      s.tx = (0.5 - ny) * 2 * hit.spec.max;
      s.ty = (nx - 0.5) * 2 * hit.spec.max;
      s.tmx = nx * 100;
      s.tmy = ny * 100;
      s.tp = 1;
      kickTilt();
    }, { passive: true });

    document.addEventListener("pointerleave", () => {
      if (hovered) {
        const s = active.get(hovered);
        if (s) { s.tx = 0; s.ty = 0; s.tp = 0; kickTilt(); }
        hovered = null;
      }
    });

    window.addEventListener("blur", () => {
      active.forEach((s) => { s.tx = 0; s.ty = 0; s.tp = 0; });
      if (active.size) kickTilt();
    });
  }

  /* ---------- 2. 3D Volumetric Particle & Cinema Ember Backdrop */
  function createBackdrop(host, opts) {
    if (!host || REDUCED) return () => {};
    const cfg = Object.assign({
      count: 34,
      palette: ["#FF8B33", "#FFB27A", "#FFD9BC", "#FFF2E8"],
      glowColor: "rgba(255, 139, 51, 0.14)",
      glowSecondary: "rgba(255, 178, 122, 0.08)",
      alpha: 0.72,
      speed: 0.24,
      mouse: true,
    }, opts || {});

    const canvas = document.createElement("canvas");
    canvas.className = "cinema-canvas";
    canvas.setAttribute("aria-hidden", "true");
    canvas.style.cssText = "position:absolute;inset:0;width:100%;height:100%;pointer-events:none;z-index:0;display:block";
    if (getComputedStyle(host).position === "static") host.style.position = "relative";
    host.prepend(canvas);

    const ctx = canvas.getContext("2d");
    if (!ctx) { canvas.remove(); return () => {}; }

    let w = 0, h = 0, dpr = 1, visible = true, stopped = false, raf = 0;
    let mx = 0.5, my = 0.45, smx = 0.5, smy = 0.45;

    const pts = Array.from({ length: cfg.count }, () => ({
      x: Math.random(),
      y: Math.random(),
      z: 0.25 + Math.random() * 0.95,
      vx: (Math.random() - 0.5) * 0.00045 * (cfg.speed / 0.24),
      vy: -(0.00018 + Math.random() * 0.00042) * (cfg.speed / 0.24),
      r: 1.1 + Math.random() * 2.6,
      phase: Math.random() * Math.PI * 2,
      color: cfg.palette[Math.floor(Math.random() * cfg.palette.length)],
    }));

    function resize() {
      const rect = host.getBoundingClientRect();
      w = Math.max(1, Math.round(rect.width));
      h = Math.max(1, Math.round(rect.height));
      dpr = Math.min(2, window.devicePixelRatio || 1);
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function onMove(e) {
      if (!cfg.mouse) return;
      const rect = host.getBoundingClientRect();
      if (!rect.width || !rect.height) return;
      mx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
      my = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    }

    let io = null;
    if ("IntersectionObserver" in window) {
      io = new IntersectionObserver((entries) => {
        visible = entries[0]?.isIntersecting ?? true;
        if (visible && !raf && !stopped) raf = requestAnimationFrame(draw);
      }, { threshold: 0.02 });
      io.observe(host);
    }

    const ro = "ResizeObserver" in window ? new ResizeObserver(resize) : null;
    if (ro) ro.observe(host);
    window.addEventListener("resize", resize, { passive: true });
    if (cfg.mouse && FINE_POINTER) window.addEventListener("pointermove", onMove, { passive: true });

    let t = 0;
    function draw() {
      if (stopped || !visible || document.hidden) { raf = 0; return; }
      t += 0.016;
      smx += (mx - smx) * 0.04;
      smy += (my - smy) * 0.04;

      ctx.clearRect(0, 0, w, h);

      // Volumetric light cones
      const gx1 = w * (0.25 + smx * 0.5);
      const gy1 = h * (0.18 + smy * 0.36);
      const rad1 = Math.max(w, h) * 0.62;
      const g1 = ctx.createRadialGradient(gx1, gy1, 0, gx1, gy1, rad1);
      g1.addColorStop(0, cfg.glowColor);
      g1.addColorStop(0.55, cfg.glowSecondary);
      g1.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = g1;
      ctx.fillRect(0, 0, w, h);

      // Subtle 3D perspective depth motes
      for (let i = 0; i < pts.length; i++) {
        const p = pts[i];
        p.x += p.vx * p.z + Math.sin(t * 0.6 + p.phase) * 0.00012;
        p.y += p.vy * p.z;
        if (p.y < -0.06) { p.y = 1.06; p.x = Math.random(); }
        if (p.x < -0.06) p.x = 1.06;
        if (p.x > 1.06) p.x = -0.06;

        const px = (p.x + (smx - 0.5) * 0.045 * p.z) * w;
        const py = (p.y + (smy - 0.5) * 0.035 * p.z) * h;
        const twinkle = 0.55 + 0.45 * Math.sin(t * 1.4 + p.phase);
        const rad = p.r * (0.65 + p.z * 0.7);

        ctx.save();
        ctx.globalAlpha = cfg.alpha * (0.28 + 0.52 * p.z) * twinkle;
        ctx.fillStyle = p.color;
        if (p.z > 0.8) {
          ctx.shadowColor = p.color;
          ctx.shadowBlur = rad * 4.5;
        }
        ctx.beginPath();
        ctx.arc(px, py, rad, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      }

      raf = requestAnimationFrame(draw);
    }

    const onVis = () => { if (!document.hidden && visible && !raf && !stopped) raf = requestAnimationFrame(draw); };
    document.addEventListener("visibilitychange", onVis);

    resize();
    raf = requestAnimationFrame(draw);

    return function stop() {
      stopped = true;
      if (raf) cancelAnimationFrame(raf);
      if (io) io.disconnect();
      if (ro) ro.disconnect();
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onMove);
      document.removeEventListener("visibilitychange", onVis);
      canvas.remove();
    };
  }

  /* ---------- 3. Smooth View Transition & Staggered Mount Choreography */
  function pulseView(container) {
    if (!container || REDUCED) return;
    container.classList.remove("view-enter");
    void container.offsetWidth;
    container.classList.add("view-enter");
  }

  /* ---------- 4. Cursor-reactive hero phone parallax (Landing page) */
  function initHeroStage(reelEl) {
    if (!reelEl || REDUCED || !FINE_POINTER) return;
    let rx = 0, ry = 0, trx = 0, try_ = 0, raf = 0;

    function loop() {
      rx += (trx - rx) * 0.08;
      ry += (try_ - ry) * 0.08;
      reelEl.style.setProperty("--stage-rx", rx.toFixed(2) + "deg");
      reelEl.style.setProperty("--stage-ry", ry.toFixed(2) + "deg");
      if (Math.abs(trx - rx) > 0.02 || Math.abs(try_ - ry) > 0.02) {
        raf = requestAnimationFrame(loop);
      } else {
        raf = 0;
      }
    }

    document.addEventListener("pointermove", (e) => {
      if (e.pointerType && e.pointerType !== "mouse") return;
      const nx = (e.clientX / (window.innerWidth || 1)) - 0.5;
      const ny = (e.clientY / (window.innerHeight || 1)) - 0.5;
      try_ = nx * 7;
      trx = -ny * 5;
      if (!raf) raf = requestAnimationFrame(loop);
    }, { passive: true });
  }

  window.VelqoreCinema = {
    backdrop: createBackdrop,
    pulseView,
    initHeroStage,
  };
})();
