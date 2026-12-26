// Presentation-only animations for index.html (no API calls, no storage, no app state)
(() => {
  const hero = document.querySelector(".pp-hero");
  if (!hero) return;

  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const car = hero.querySelector(".pp-car");
  const cv = car ? car.querySelector("canvas") : null;
  const g = cv ? cv.getContext("2d") : null;
  const sign = hero.querySelector(".pp-sign");
  const phone = hero.querySelector(".phone");
  const push = hero.querySelector(".push");
  const pushText = document.getElementById("lp-push-text");
  const replayBtn = document.getElementById("lp-replay");

  // Phone clock and date
  const tickClock = () => {
    const tEl = document.getElementById("lp-time");
    const dEl = document.getElementById("lp-day");
    const dateEl = document.getElementById("lp-date");
    if (!tEl || !dEl || !dateEl) return;
    const d = new Date();
    tEl.textContent = `${d.getHours() % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")}`;
    dEl.textContent = d.toLocaleDateString("en", { weekday: "long" });
    dateEl.textContent = d.toLocaleDateString("en", { day: "numeric", month: "short" });
  };
  tickClock();
  setInterval(tickClock, 15000);

  // Place logo.png on the phone notification / Prahari app icon if present
  hero.querySelectorAll(".push i, .phone-apps i").forEach((el) => {
    if (el.textContent.trim() !== "P") return;
    const img = new Image();
    img.className = "applogo";
    img.alt = "";
    img.onload = () => el.appendChild(img);
    img.src = "assets/logo.png";
  });

  // Low-poly 3D car rendered on 2D canvas
  function drawCar(yaw, roll) {
    if (!g) return;
    const c = Math.cos(yaw);
    const sn = Math.sin(yaw);
    const T = 0.17;
    const P = ([x, y, z]) => {
      const X = x * c + z * sn;
      const Z = -x * sn + z * c;
      const k = 900 / (900 - Z);
      return [180 + X * k, 134 - (y - Z * T) * k];
    };
    const shape = (pts, fill) => {
      g.beginPath();
      pts.forEach((p, i) => g[i ? "lineTo" : "moveTo"](...P(p)));
      g.closePath();
      g.fillStyle = fill;
      g.fill();
    };
    const facing = (nx, ny, nz) => -nx * sn + nz * c + ny * T > 0;
    function solid(prof, w0, w1, y0, y1, decor) {
      const W = (y) => w0 + ((w1 - w0) * (y - y0)) / (y1 - y0);
      const mx = prof.reduce((a, p) => a + p[0], 0) / prof.length;
      const my = prof.reduce((a, p) => a + p[1], 0) / prof.length;
      prof.forEach((a, i) => {
        const b = prof[(i + 1) % prof.length];
        let nx = b[1] - a[1];
        let ny = a[0] - b[0];
        const l = Math.hypot(nx, ny) || 1;
        nx /= l;
        ny /= l;
        if (nx * ((a[0] + b[0]) / 2 - mx) + ny * ((a[1] + b[1]) / 2 - my) < 0) {
          nx = -nx;
          ny = -ny;
        }
        if (!facing(nx, ny, 0)) return;
        const li = Math.round(30 + 18 * Math.max(0, ny) + 8 * Math.max(0, nx * c));
        const q = [
          [a[0], a[1], W(a[1])],
          [b[0], b[1], W(b[1])],
          [b[0], b[1], -W(b[1])],
          [a[0], a[1], -W(a[1])],
        ];
        shape(q, `hsl(354 68% ${li}%)`);
        g.strokeStyle = g.fillStyle;
        g.stroke();
        decor.edge(i, q);
      });
      [1, -1].forEach((d) => {
        if (!facing(0, 0, d)) return;
        shape(
          prof.map((p) => [p[0], p[1], d * W(p[1])]),
          `hsl(354 68% ${d * c > 0 ? 42 : 36}%)`
        );
        decor.side(d, W);
      });
    }
    const mix = (q, u, v) => {
      const l = (a, b, t) => a.map((n, i) => n + (b[i] - n) * t);
      return l(l(q[0], q[1], u), l(q[3], q[2], u), v);
    };
    const patch = (q, u0, u1, v0, v1, f) =>
      shape([mix(q, u0, v0), mix(q, u1, v0), mix(q, u1, v1), mix(q, u0, v1)], f);
    function wheel(x, d) {
      const ring = (r, z, f) =>
        shape(
          Array.from({ length: 18 }, (_, i) => [x + r * Math.cos(i * 0.349), 24 + r * Math.sin(i * 0.349), z]),
          f
        );
      ring(24, d * 44, "#05070b");
      ring(24, d * 55, "#10131a");
      if (!facing(0, 0, d)) return;
      ring(15, d * 56, "#c3c8d1");
      g.strokeStyle = "#454c5a";
      g.lineWidth = 3;
      for (let i = 0; i < 5; i++) {
        const a = i * 1.2566 - roll;
        g.beginPath();
        g.moveTo(...P([x, 24, d * 57]));
        g.lineTo(...P([x + 13 * Math.cos(a), 24 + 13 * Math.sin(a), d * 57]));
        g.stroke();
      }
      g.lineWidth = 1;
      ring(4, d * 58, "#F4A623");
    }

    g.setTransform(2, 0, 0, 2, 0, 0);
    g.clearRect(0, 0, 360, 170);
    g.lineWidth = 1;
    shape(
      [
        [-160, 0, -62],
        [160, 0, -62],
        [160, 0, 62],
        [-160, 0, 62],
      ],
      "#0005"
    );
    const near = c >= 0 ? 1 : -1;
    const ends = [-88, 88].sort((a, b) => -a * sn + b * sn);
    ends.forEach((x) => wheel(x, -near));
    solid(
      [
        [-145, 24],
        [142, 24],
        [150, 40],
        [140, 60],
        [70, 72],
        [-105, 74],
        [-147, 66],
      ],
      54,
      52,
      24,
      74,
      {
        edge(i, q) {
          if (i === 1 || i === 2) {
            patch(q, 0.15, 0.8, 0.05, 0.25, "#fff1b8");
            patch(q, 0.15, 0.8, 0.75, 0.95, "#fff1b8");
          }
          if (i === 6) {
            patch(q, 0.3, 0.8, 0.04, 0.2, "#ff5a4d");
            patch(q, 0.3, 0.8, 0.8, 0.96, "#ff5a4d");
            patch(q, 0.2, 0.6, 0.35, 0.65, "#f5f3ed");
          }
        },
        side() {},
      }
    );
    solid(
      [
        [-100, 72],
        [68, 71],
        [28, 114],
        [-70, 116],
      ],
      50,
      39,
      72,
      116,
      {
        edge(i, q) {
          if (i === 1 || i === 3) patch(q, 0.1, 0.9, 0.08, 0.92, "#8fb0cf");
        },
        side(d, W) {
          const pane = (a) => shape(a.map((p) => [p[0], p[1], d * (W(p[1]) + 0.5)]), "#8fb0cf");
          pane([
            [-86, 78],
            [-28, 78],
            [-28, 108],
            [-66, 110],
          ]);
          pane([
            [-18, 78],
            [52, 78],
            [24, 108],
            [-18, 108],
          ]);
        },
      }
    );
    ends.forEach((x) => wheel(x, near));
  }

  let frame = 0;
  function updatePushMessage() {
    if (!pushText) return;
    const isNe = document.documentElement.lang === "ne";
    pushText.textContent = isNe
      ? "नो-पार्किङ क्षेत्रमा सवारी देखियो। कृपया नजिकको खाली पार्किङमा सार्नुहोस्।"
      : "No-parking warning. Please move to the nearest open legal parking spot.";
  }

  function play() {
    if (!car || !phone || !push) return;
    cancelAnimationFrame(frame);
    phone.classList.remove("on", "buzz");
    hero.classList.remove("lit");
    push.classList.remove("on");
    void phone.offsetWidth;
    updatePushMessage();

    const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - (2 - 2 * t) ** 2 / 2);
    const clamp = (t) => Math.max(0, Math.min(1, t));
    let t0 = null;
    let shown = false;
    let lx = null;
    let ly = 0;
    let roll = 0;

    const notify = () => {
      shown = true;
      hero.classList.add("lit");
      phone.classList.add("on", "buzz");
      push.classList.add("on");
    };

    function step(now) {
      if (t0 === null) t0 = now;
      const t = reduce ? 5000 : now - t0;
      const w = car.offsetWidth || 260;
      const W = hero.clientWidth || 1000;
      const x = Math.max(8, Math.min(W - w - 76, W * 0.64 - w / 2));
      const R = w * 0.16;
      if (sign) sign.style.left = `${Math.min(x + w, W - 66)}px`;

      let px = x;
      let up = 34;
      let yaw = 0;
      if (t < 3800) {
        const u = t / 3800;
        px = -w + (x + w) * (1 - (1 - u) ** 2);
        const m = clamp((u - 0.6) / 0.4);
        up = 34 * ease(m);
        yaw = 0.2 * Math.sin(Math.PI * m);
      } else if (t > 8800) {
        const u = ease(clamp((t - 8800) / 2100));
        yaw = -Math.PI * u;
        px = x + R * Math.sin(Math.PI * u);
        up = 34 * (1 - u);
        const v = clamp((t - 10900) / 2500);
        px -= (x + w + 20) * v * v;
      }

      if (lx !== null) roll += Math.hypot(px - lx, up - ly) / (w / 15);
      lx = px;
      ly = up;
      car.style.transform = `translate(${px}px, ${-up}px)`;
      drawCar(yaw, roll);

      if (t >= 4200 && !shown) notify();
      if (t < 13400 && !reduce) frame = requestAnimationFrame(step);
    }
    frame = requestAnimationFrame(step);
  }

  if (replayBtn) replayBtn.addEventListener("click", play);
  window.addEventListener("pp:langchange", updatePushMessage);
  play();

  // Prayer flag flutter + gentle skyline/ridge parallax & scroll reveals
  document.querySelectorAll('.pp-ridge path[d^="M"]').forEach((f) => {
    if ((f.getAttribute("d") || "").includes("l22 1")) {
      f.classList.add("flag");
      f.style.animationDelay = `${(-Math.random() * 2.4).toFixed(2)}s`;
    }
  });

  if (reduce) return;

  const layersImg = hero.querySelectorAll(".pp-layers img");
  hero.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse") return;
    const d = e.clientX / Math.max(1, window.innerWidth) - 0.5;
    layersImg.forEach((img) => {
      img.style.translate = `${(-d * 10).toFixed(1)}px 0`;
    });
  });

  const ridges = [...document.querySelectorAll(".pp-ridge path:not(.flag)")].slice(0, 3);
  if (ridges.length) {
    window.addEventListener(
      "scroll",
      () => {
        ridges.forEach((node, i) => {
          node.style.translate = `0 ${Math.max(0, 22 - window.scrollY / (14 + i * 8)).toFixed(1)}px`;
        });
      },
      { passive: true }
    );
  }

  const rvItems = document.querySelectorAll(".road-stop, .goal-card, .lp-card, .lp-flow li, .lp-faq details");
  if ("IntersectionObserver" in window && rvItems.length) {
    const obs = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("in");
            obs.unobserve(entry.target);
          }
        });
      },
      { threshold: 0.12 }
    );
    rvItems.forEach((el) => {
      el.classList.add("rv");
      obs.observe(el);
    });
  }
})();
