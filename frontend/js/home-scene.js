// Scroll + slider controller for the Kathmandu street scene and live counter.

(function () {
  function initStreetScene() {
    const stage = document.getElementById("street-stage");
    const slider = document.getElementById("scene-slider");
    const btnChaos = document.getElementById("scene-btn-chaos");
    const btnClean = document.getElementById("scene-btn-clean");
    if (!stage || !slider) return;

    let userLocked = false;
    const prefersReduced =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function setClean(val) {
      const clamped = Math.max(0, Math.min(1, Number(val)));
      const warnOpacity = Math.max(0, 1 - Math.abs(clamped - 0.48) * 3.2);
      stage.style.setProperty("--clean", clamped.toFixed(3));
      stage.style.setProperty("--warn-opacity", warnOpacity.toFixed(3));
      slider.value = String(Math.round(clamped * 100));
      if (btnChaos) btnChaos.classList.toggle("is-active", clamped < 0.35);
      if (btnClean) btnClean.classList.toggle("is-active", clamped > 0.65);
    }

    setClean(prefersReduced ? 1 : 0.08);

    slider.addEventListener("input", () => {
      userLocked = true;
      setClean(Number(slider.value) / 100);
    });

    if (btnChaos) {
      btnChaos.addEventListener("click", () => {
        userLocked = true;
        setClean(0);
      });
    }
    if (btnClean) {
      btnClean.addEventListener("click", () => {
        userLocked = true;
        setClean(1);
      });
    }

    if (!prefersReduced) {
      let ticking = false;
      window.addEventListener(
        "scroll",
        () => {
          if (userLocked || ticking) return;
          ticking = true;
          requestAnimationFrame(() => {
            const rect = stage.getBoundingClientRect();
            const vh = window.innerHeight || 800;
            const progress = Math.max(0, Math.min(1, (vh * 0.55 - rect.top) / (vh * 0.65)));
            setClean(Math.max(0.08, progress));
            ticking = false;
          });
        },
        { passive: true }
      );
    }
  }

  function animateCounter(el, target) {
    const end = Number(target || 0);
    if (!el || Number.isNaN(end)) return;
    const prefersReduced =
      window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced || end === 0) {
      el.textContent = String(end);
      return;
    }
    const start = performance.now();
    const duration = 900;
    function step(now) {
      const p = Math.min(1, (now - start) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      el.textContent = String(Math.round(end * eased));
      if (p < 1) requestAnimationFrame(step);
    }
    requestAnimationFrame(step);
  }

  async function initHomeStats() {
    const freeEl = document.getElementById("home-free-count");
    const pendEl = document.getElementById("teaser-pending-count");
    const apprEl = document.getElementById("teaser-approved-count");
    if (!freeEl && !pendEl && !apprEl) return;

    try {
      const s = await PP.api("/api/stats");
      if (pendEl) pendEl.textContent = String(s.pending ?? 0);
      if (apprEl) apprEl.textContent = String(s.approved ?? 0);

      if (freeEl) {
        const target = Number(s.free_parking_spots ?? 0);
        if ("IntersectionObserver" in window) {
          const io = new IntersectionObserver(
            (entries) => {
              if (entries[0].isIntersecting) {
                animateCounter(freeEl, target);
                io.disconnect();
              }
            },
            { threshold: 0.35 }
          );
          io.observe(freeEl);
        } else {
          freeEl.textContent = String(target);
        }
      }
    } catch {
      if (freeEl) freeEl.textContent = "—";
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    initStreetScene();
    initHomeStats();
  });
})();
