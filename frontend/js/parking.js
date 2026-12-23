// Parking finder panel + demo Free/Full flip button for officer.html

async function loadParkingPanel() {
  const listEl = document.getElementById("parking-list");
  if (!listEl) return;
  try {
    const spots = await PP.api("/api/parking");
    listEl.innerHTML = spots
      .map(
        (s) => `
        <div class="parking-item">
          <div>
            <h4>${PP.escapeHtml(s.code)} · ${PP.escapeHtml(s.name)}</h4>
            <p>${PP.escapeHtml(s.address)} · ${s.capacity} slots · ${PP.escapeHtml(s.fee_note)}</p>
          </div>
          <div style="display:flex; flex-direction:column; align-items:flex-end; gap:6px;">
            <span class="badge ${s.is_free ? "badge-free" : "badge-full"}">${s.is_free ? "FREE" : "FULL"}</span>
            <button class="btn btn-secondary btn-sm" onclick="toggleSpot(${s.id}, '${PP.escapeHtml(s.code)}')">
              Flip ${s.is_free ? "Full" : "Free"}
            </button>
          </div>
        </div>
      `
      )
      .join("");
    await updateNearestPreview();
  } catch (err) {
    listEl.innerHTML = `<p style="color:var(--crimson); font-size:0.84rem;">${PP.escapeHtml(err.message)}</p>`;
  }
}

async function toggleSpot(id, code) {
  try {
    const updated = await PP.api(`/api/parking/${id}/toggle`, { method: "POST" });
    PP.toast(`${code} flipped to ${updated.is_free ? "FREE" : "FULL"}`);
    await loadParkingPanel();
    if (typeof window.loadStats === "function") await window.loadStats();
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
      out.innerHTML = `<strong style="color:var(--crimson);">All listed lots are FULL right now.</strong>`;
      return;
    }
    const n = data.nearest_free;
    out.innerHTML = `
      Nearest free spot for <strong>${PP.escapeHtml(zoneCode)}</strong>:<br/>
      <strong>${PP.escapeHtml(n.code)} · ${PP.escapeHtml(n.name)}</strong>
      <span style="color:var(--emerald); font-weight:700;">(~${Math.round(n.distance_m)}m away)</span>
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
    select.addEventListener("change", updateNearestPreview);
  }
  await loadParkingPanel();
}

window.loadParkingPanel = loadParkingPanel;
window.toggleSpot = toggleSpot;
document.addEventListener("DOMContentLoaded", initParkingPanel);
