// Parking list/search/filter page with Leaflet OSM map

let pkMap = null;
let pkMarkers = null;
let pkAllAreasLoaded = false;

function ensureParkingMap() {
  if (pkMap) return pkMap;
  pkMap = PPMap.createOsmMap("parking-map", { center: [27.702, 85.32], zoom: 13 });
  if (!pkMap) return null;
  pkMarkers = L.layerGroup().addTo(pkMap);
  return pkMap;
}

async function loadAreasDropdown() {
  if (pkAllAreasLoaded) return;
  const sel = document.getElementById("pk-area-select");
  if (!sel) return;
  try {
    const areas = await PP.api("/api/parking/areas");
    sel.innerHTML =
      `<option value="all">All areas</option>` +
      areas.map((a) => `<option value="${PP.escapeHtml(a)}">${PP.escapeHtml(a)}</option>`).join("");
    pkAllAreasLoaded = true;
  } catch {}
}

function renderParkingCards(spots) {
  const grid = document.getElementById("pk-cards-grid");
  const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
  if (!spots.length) {
    grid.innerHTML = `<div class="empty-state">${lang === "ne" ? "कुनै पार्किङ भेटिएन।" : "No parking spots match your search."}</div>`;
    return;
  }

  grid.innerHTML = spots
    .map((s) => {
      const free = Boolean(s.is_free);
      const dirUrl = PPMap.directionsUrl(s.lat, s.lng);
      const fee = PP.cleanLabel(s.fee_note || "");
      return `
        <article class="pk-card ${free ? "is-free" : "is-full"}">
          <div class="pk-card-top">
            <div>
              <strong>${PP.escapeHtml(PP.cleanLabel(s.name))}</strong>
              <div class="pk-card-sub">${PP.escapeHtml(s.area || s.address)}</div>
            </div>
            <span class="badge ${free ? "badge-free" : "badge-full"}">
              ${free ? (lang === "ne" ? "खाली" : "Free") : (lang === "ne" ? "भरि" : "Full")}
            </span>
          </div>
          <div class="pk-card-meta">
            <span><strong>${s.free_spots}</strong> / ${s.capacity} ${lang === "ne" ? "खाली" : "open"}</span>
            ${fee ? `<span>${PP.escapeHtml(fee)}</span>` : ""}
          </div>
          <div class="pk-card-actions">
            <button type="button" class="btn btn-secondary btn-sm" onclick="focusParkingSpot(${s.lat}, ${s.lng})">
              ${lang === "ne" ? "नक्सामा" : "Map"}
            </button>
            <a class="btn btn-secondary btn-sm" href="${dirUrl}" target="_blank" rel="noopener">
              ${lang === "ne" ? "बाटो" : "Directions"}
            </a>
            <button type="button" class="btn btn-secondary btn-sm" onclick="toggleParkingPageSpot(${s.id}, '${PP.escapeHtml(s.code)}')">
              ${free ? (lang === "ne" ? "भरि बनाऊ" : "Mark full") : (lang === "ne" ? "खाली बनाऊ" : "Mark free")}
            </button>
          </div>
        </article>
      `;
    })
    .join("");
}

function focusParkingSpot(lat, lng) {
  const m = ensureParkingMap();
  if (!m) return;
  m.setView([lat, lng], 16, { animate: true });
  document.getElementById("parking-map").scrollIntoView({ behavior: "smooth", block: "center" });
}

async function toggleParkingPageSpot(id, code) {
  try {
    const updated = await PP.api(`/api/parking/${id}/toggle`, { method: "POST" });
    PP.toast(`${code}: ${updated.is_free ? `Free (${updated.free_spots} open)` : "Full"}`);
    await loadParkingListAndMap();
  } catch (err) {
    PP.toast(`Error: ${err.message}`);
  }
}

async function loadParkingListAndMap() {
  const q = (document.getElementById("pk-search-input")?.value || "").trim();
  const area = document.getElementById("pk-area-select")?.value || "all";
  const freeOnly = Boolean(document.getElementById("pk-free-only")?.checked);
  const badge = document.getElementById("pk-count-badge");

  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (area && area !== "all") params.set("area", area);
  if (freeOnly) params.set("free_only", "true");

  try {
    const spots = await PP.api(`/api/parking?${params.toString()}`);
    if (badge) {
      const freeCnt = spots.filter((s) => s.is_free).length;
      badge.textContent = `${spots.length} spots · ${freeCnt} free`;
    }
    renderParkingCards(spots);

    const activeMap = ensureParkingMap();
    if (activeMap && pkMarkers) {
      pkMarkers.clearLayers();
      const bounds = [];
      spots.forEach((s) => {
        bounds.push([s.lat, s.lng]);
        L.marker([s.lat, s.lng], { icon: PPMap.parkingIcon(s) })
          .bindPopup(PPMap.parkingPopupHtml(s))
          .addTo(pkMarkers);
      });
      if (bounds.length) {
        activeMap.fitBounds(bounds, { padding: [32, 32], maxZoom: 15 });
      }
    }
  } catch (err) {
    document.getElementById("pk-cards-grid").innerHTML =
      `<div class="empty-state" style="color:var(--crimson);">${PP.escapeHtml(err.message)}</div>`;
  }
}

window.focusParkingSpot = focusParkingSpot;
window.toggleParkingPageSpot = toggleParkingPageSpot;
window.addEventListener("pp:langchange", loadParkingListAndMap);

document.addEventListener("DOMContentLoaded", async () => {
  await loadAreasDropdown();
  await loadParkingListAndMap();

  document.getElementById("pk-search-input").addEventListener("input", () => {
    clearTimeout(window._pkSearchTimer);
    window._pkSearchTimer = setTimeout(loadParkingListAndMap, 180);
  });
  document.getElementById("pk-area-select").addEventListener("change", loadParkingListAndMap);
  document.getElementById("pk-free-only").addEventListener("change", loadParkingListAndMap);
  document.getElementById("pk-refresh-btn").addEventListener("click", loadParkingListAndMap);
});
