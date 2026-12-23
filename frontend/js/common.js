// Shared helpers for Park Prahari frontend pages (plain JS, no build step)

const PP = {
  zoneLabel(type) {
    if (type === "ambulance_lane") return "Ambulance Lane";
    if (type === "footpath") return "Footpath Mode";
    return "No-Parking";
  },

  statusLabel(status) {
    const map = {
      warning: "Warning Timer",
      pending: "Pending Review",
      approved: "Approved",
      rejected: "Rejected",
      cancelled: "Auto-Cancelled",
    };
    return map[status] || status;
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
    this._toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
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
