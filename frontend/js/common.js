// Shared helpers for Park Prahari frontend pages (plain JS, no build step)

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

  toast(message) {
    let el = document.getElementById("pp-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "pp-toast";
      el.className = "toast";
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
  loadHeaderConfig();
});
