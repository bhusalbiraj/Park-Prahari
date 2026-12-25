// Shared helpers, logo fallback, mobile nav, scroll reveal, and footer scooter

const PP = {
  cleanLabel(text) {
    if (text == null) return "";
    return String(text)
      .replace(/\s*\((?:demo|mock|prototype|sample|placeholder|डेमो|नमुना)\)\s*/gi, " ")
      .replace(/\s+/g, " ")
      .trim();
  },

  zoneLabel(type) {
    const t = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.t : null;
    if (type === "footpath") return t ? t("zone_footpath", "Footpath Blocked") : "Footpath Blocked";
    return t ? t("zone_no_parking", "No-Parking") : "No-Parking";
  },

  vehicleIcon(type) {
    const raw = String(type || "").toLowerCase();
    if (raw.includes("scooter")) return "Scooter";
    if (raw.includes("bike") || raw.includes("motor")) return "Bike";
    if (raw.includes("bicycle")) return "Bicycle";
    if (raw.includes("bus")) return "Bus";
    if (raw.includes("truck")) return "Truck";
    return "Car";
  },

  statusLabel(status) {
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    const en = {
      warning: "Warning",
      pending: "Pending",
      approved: "Approved",
      rejected: "Rejected",
      cancelled: "Cancelled",
    };
    const ne = {
      warning: "चेतावनी",
      pending: "बाँकी",
      approved: "स्वीकृत",
      rejected: "अस्वीकृत",
      cancelled: "रद्द",
    };
    return (lang === "ne" ? ne : en)[status] || status;
  },

  escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  },

  formatTime(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toLocaleString("en-GB", {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  },

  formatFine(npr) {
    const val = npr != null ? npr : 500;
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    return lang === "ne" ? `रु. ${val}` : `NPR ${val}`;
  },

  bayLoaderHtml(label = "Loading...") {
    return `<span class="pp-bay-loader" role="status"><span class="p-sign is-sm">P</span><span class="pp-bay-slots" aria-hidden="true"><i></i><i></i><i></i><i></i></span><span>${this.escapeHtml(label)}</span></span>`;
  },

  toast(message) {
    let el = document.getElementById("pp-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "pp-toast";
      el.className = "toast";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    el.textContent = message;
    el.classList.add("show");
    clearTimeout(this._toastTimer);
    this._toastTimer = setTimeout(() => el.classList.remove("show"), 2800);
  },

  async api(path, options = {}) {
    const res = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!res.ok) {
      let detail = `HTTP ${res.status}`;
      try {
        const err = await res.json();
        detail = err.detail || detail;
      } catch {}
      throw new Error(detail);
    }
    return res.json();
  },
};

function setupLogoFallbacks() {
  document.querySelectorAll("img.brand-logo, img.hero-logo").forEach((img) => {
    const hide = () => {
      img.style.display = "none";
      img.classList.add("is-missing");
    };
    img.addEventListener("error", hide, { once: true });
    if (img.complete && img.naturalWidth === 0) {
      hide();
    }
  });
}

function setupMobileNav() {
  const navWrap = document.querySelector(".nav-wrap");
  const navLinks = document.querySelector(".nav-links");
  const navRight = document.querySelector(".nav-right");
  if (!navWrap || !navLinks || !navRight) return;
  if (navWrap.querySelector(".nav-toggle")) return;

  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "nav-toggle";
  btn.setAttribute("aria-expanded", "false");
  btn.setAttribute("aria-label", "Toggle menu");
  btn.textContent = "Menu";
  btn.addEventListener("click", () => {
    const open = navLinks.classList.toggle("is-open");
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    btn.textContent = open ? "Close" : "Menu";
  });
  navRight.appendChild(btn);
}

function setupScrollReveal() {
  const els = document.querySelectorAll(".reveal");
  if (!els.length) return;
  if (!("IntersectionObserver" in window)) {
    els.forEach((el) => el.classList.add("is-visible"));
    return;
  }
  const io = new IntersectionObserver(
    (entries) => {
      entries.forEach((e) => {
        if (e.isIntersecting) {
          e.target.classList.add("is-visible");
          io.unobserve(e.target);
        }
      });
    },
    { threshold: 0.12 }
  );
  els.forEach((el) => io.observe(el));
}

function setupFooterScooter() {
  const footer = document.querySelector(".site-footer");
  if (!footer || footer.querySelector(".footer-road")) return;

  const road = document.createElement("div");
  road.className = "footer-road";
  road.setAttribute("aria-hidden", "true");
  road.innerHTML = `
    <svg class="footer-scooter" viewBox="0 0 64 34" fill="none" xmlns="http://www.w3.org/2000/svg">
      <circle cx="14" cy="26" r="6" fill="#1a2433" stroke="#fff" stroke-width="1.5"/>
      <circle cx="48" cy="26" r="6" fill="#1a2433" stroke="#fff" stroke-width="1.5"/>
      <path d="M12 24h16l5-10h9l4 10" stroke="#9e1b32" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"/>
      <path d="M14 21c3-7 13-8 19-4l-4 7H14z" fill="#9e1b32"/>
      <rect x="16" y="13" width="14" height="4" rx="2" fill="#0b2244"/>
      <path d="M40 8h6l-1 8" stroke="#13386b" stroke-width="3" stroke-linecap="round"/>
      <circle cx="48" cy="12" r="2.2" fill="#f2b632"/>
    </svg>
  `;
  const inner = document.createElement("div");
  inner.className = "footer-inner";
  while (footer.firstChild) {
    inner.appendChild(footer.firstChild);
  }
  footer.appendChild(road);
  footer.appendChild(inner);
}

async function loadHeaderConfig() {
  const el = document.getElementById("header-date-bs");
  if (!el) return;
  try {
    const cfg = await PP.api("/api/config");
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    const bsText = lang === "ne" ? cfg.date_bs.bs_ne : cfg.date_bs.bs_en;
    el.textContent = `${cfg.date_ad} AD · ${bsText} BS`;
  } catch {
    el.textContent = "";
  }
}

window.addEventListener("pp:langchange", loadHeaderConfig);
document.addEventListener("DOMContentLoaded", () => {
  setupLogoFallbacks();
  setupMobileNav();
  setupScrollReveal();
  setupFooterScooter();
  loadHeaderConfig();
});
