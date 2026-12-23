// Leaflet + leaflet.heat hotspot map for Kathmandu

let map = null;
let heatLayer = null;
let markerGroup = null;

function zoneColor(type) {
  if (type === "ambulance_lane") return "#c62828";
  if (type === "footpath") return "#6d3fa0";
  return "#d98218";
}

function ensureMap() {
  if (map) return map;
  map = L.map("map").setView([27.7072, 85.3155], 15);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(map);
  markerGroup = L.layerGroup().addTo(map);
  return map;
}

async function loadHeatmap() {
  const tbody = document.getElementById("hotspot-table-body");
  try {
    const [heatData, spots] = await Promise.all([
      PP.api("/api/heatmap"),
      PP.api("/api/parking"),
    ]);

    if (typeof L !== "undefined") {
      ensureMap();
      markerGroup.clearLayers();
      if (heatLayer) {
        map.removeLayer(heatLayer);
        heatLayer = null;
      }

      const maxWeight = Math.max(1, ...heatData.points.map((p) => p.weight || 0));
      const latLngIntensities = heatData.points.map((p) => [
        p.lat,
        p.lng,
        Math.max(0.25, (p.weight || 0) / maxWeight),
      ]);

      if (typeof L.heatLayer === "function") {
        heatLayer = L.heatLayer(latLngIntensities, {
          radius: 44,
          blur: 28,
          maxZoom: 17,
          gradient: { 0.25: "#f7c377", 0.55: "#d98218", 0.8: "#b44027", 1.0: "#c62828" },
        }).addTo(map);
      }

      // Draw zone markers with popups
      heatData.zones.forEach((z) => {
        const radius = 8 + Math.min(16, (z.weight || 0) * 2.5);
        L.circleMarker([z.lat, z.lng], {
          radius,
          color: "#ffffff",
          weight: 2,
          fillColor: zoneColor(z.zone_type),
          fillOpacity: 0.88,
        })
          .bindPopup(
            `<strong>${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)}</strong><br/>` +
              `Type: ${PP.zoneLabel(z.zone_type)}<br/>` +
              `Approved: <b>${z.approved_count}</b> · Pending: <b>${z.pending_count}</b><br/>` +
              `Auto-cancelled: <b>${z.cancelled_count}</b>`
          )
          .addTo(markerGroup);
      });

      // Draw legal parking lot markers
      spots.forEach((s) => {
        const icon = L.divIcon({
          className: "parking-pin",
          html: `<div style="background:${s.is_free ? "#1f7a5a" : "#b44027"};color:#fff;font-weight:800;font-size:11px;width:24px;height:24px;border-radius:6px;display:grid;place-items:center;border:2px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,.25);">P</div>`,
          iconSize: [24, 24],
          iconAnchor: [12, 12],
        });
        L.marker([s.lat, s.lng], { icon })
          .bindPopup(
            `<strong>${PP.escapeHtml(s.code)} · ${PP.escapeHtml(s.name)}</strong><br/>` +
              `Status: <b>${s.is_free ? "FREE" : "FULL"}</b><br/>` +
              `${PP.escapeHtml(s.address)}<br/>${PP.escapeHtml(s.fee_note)}`
          )
          .addTo(markerGroup);
      });
    }

    tbody.innerHTML = heatData.zones
      .map(
        (z) => `
        <tr>
          <td><strong>${PP.escapeHtml(z.code)}</strong> · ${PP.escapeHtml(z.name)}</td>
          <td>${PP.escapeHtml(z.location)}</td>
          <td><span class="badge badge-${PP.escapeHtml(z.zone_type)}">${PP.zoneLabel(z.zone_type)}</span></td>
          <td>${z.approved_count}</td>
          <td>${z.pending_count}</td>
          <td>${z.cancelled_count}</td>
          <td><strong>${z.weight}</strong></td>
        </tr>
      `
      )
      .join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="7" style="color:var(--crimson);">Failed to load heatmap: ${PP.escapeHtml(err.message)}</td></tr>`;
  }
}

document.addEventListener("DOMContentLoaded", () => {
  document.getElementById("heatmap-refresh-btn").addEventListener("click", loadHeatmap);
  loadHeatmap();
});
