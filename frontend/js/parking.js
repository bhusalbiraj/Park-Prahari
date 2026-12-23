// Kathmandu demo parking finder panel + Free/Full demo toggle

async function loadParkingPanel() {
  const listEl = document.getElementById("parking-list");
  if (!listEl) return;
  const t = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.t : (k, f) => f || k;
  try {
    const spots = await PP.api("/api/parking");
    const select = document.getElementById("finder-zone-select");
    const zoneCode = select ? select.value || "Z1" : "Z1";
    let distMap = {};
    try {
      const ranked = await PP.api(`/api/parking/nearest?zone_code=${encodeURIComponent(zoneCode)}`);
      (ranked.all_ranked || []).forEach((r) => { distMap[r.id] = Math.round(r.distance_m || 0); });
    } catch {}

    listEl.innerHTML = spots
      .map((s) => {
        const dist = distMap[s.id] != null ? ` · ~${distMap[s.id]}m` : "";
        const openTxt = s.is_free ? `${s.free_spots}/${s.capacity} free` : `0/${s.capacity} free`;
        return `
        <div class="parking-item">
          <div>
            <h4>${PP.escapeHtml(s.code)} · ${PP.escapeHtml(s.name)}</h4>
            <p>${PP.escapeHtml(s.address)}${dist}</p>
            <p><strong>${openTxt}</strong> · ${PP.escapeHtml(s.fee_note)}</p>
          </div>
          <div style="display:flex; flex-direction:column; align-items:flex-end; gap:6px; flex-shrink:0;">
            <span class="badge ${s.is_free ? "badge-free" : "badge-full"}">${s.is_free ? t("free", "FREE") : t("full", "FULL")}</span>
            <button class="btn btn-secondary btn-sm" onclick="toggleSpot(${s.id}, '${PP.escapeHtml(s.code)}')">
              ${s.is_free ? t("flip_full", "Mark Full") : t("flip_free", "Mark Free")}
            </button>
          </div>
        </div>
      `;
      })
      .join("");
    await updateNearestPreview();
  } catch (err) {
    listEl.innerHTML = `<p style="color:var(--crimson); font-size:0.84rem;">${PP.escapeHtml(err.message)}</p>`;
  }
}

async function toggleSpot(id, code) {
  try {
    const updated = await PP.api(`/api/parking/${id}/toggle`, { method: "POST" });
    PP.toast(`${code} → ${updated.is_free ? `FREE (${updated.free_spots} open)` : "FULL"}`);
    await loadParkingPanel();
    if (typeof window.refreshOfficerAll === "function") await window.refreshOfficerAll();
  } catch (err) {
    PP.toast(`Error: ${err.message}`);
  }
}

async function updateNearestPreview() {
  const select = document.getElementById("finder-zone-select");
  const out = document.getElementById("nearest-result");
  if (!select || !out) return;
  const zoneCode = select.value || "Z1";
  try {
    const data = await PP.api(`/api/parking/nearest?zone_code=${encodeURIComponent(zoneCode)}`);
    if (!data.nearest_free) {
      out.innerHTML = `<strong style="color:var(--crimson);">All demo lots are FULL right now.</strong>`;
      return;
    }
    const n = data.nearest_free;
    out.innerHTML = `
      Nearest free spot from <strong>${PP.escapeHtml(zoneCode)}</strong>:<br/>
      <strong>${PP.escapeHtml(n.code)} · ${PP.escapeHtml(n.name)}</strong>
      <span style="color:var(--emerald); font-weight:700;">(~${Math.round(n.distance_m)}m · ${n.free_spots} open)</span>
    `;
  } catch (err) {
    out.textContent = err.message;
  }
}

async function initParkingPanel() {
  const select = document.getElementById("finder-zone-select");
  if (select) {
    try {
      const zones = await PP.api("/api/zones");
      select.innerHTML = zones
        .map((z) => `<option value="${PP.escapeHtml(z.code)}">${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)}</option>`)
        .join("");
    } catch {}
    select.addEventListener("change", loadParkingPanel);
  }
  await loadParkingPanel();
}

window.loadParkingPanel = loadParkingPanel;
window.toggleSpot = toggleSpot;
window.addEventListener("pp:langchange", loadParkingPanel);
document.addEventListener("DOMContentLoaded", initParkingPanel);
