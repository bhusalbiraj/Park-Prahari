// Leaflet + leaflet.heat hotspot map for Kathmandu Valley using free OpenStreetMap tiles (no API key)

let map = null;
let heatLayer = null;
let markerGroup = null;
let fittedOnce = false;

function zoneColor(type) {
  return type === "footpath" ? "#9e1b32" : "#d99116";
}

function ensureMap() {
  if (map) return map;
  map = PPMap.createOsmMap("map", { center: [27.702, 85.32], zoom: 13 });
  if (!map) return null;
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

    const activeMap = ensureMap();
    if (activeMap) {
      markerGroup.clearLayers();
      if (heatLayer) {
        activeMap.removeLayer(heatLayer);
        heatLayer = null;
      }

      const maxWeight = Math.max(1, ...heatData.points.map((p) => p.weight || 0));
      const latLngIntensities = heatData.points.map((p) => [
        p.lat,
        p.lng,
        Math.max(0.32, (p.weight || 0) / maxWeight),
      ]);

      if (typeof L.heatLayer === "function") {
        heatLayer = L.heatLayer(latLngIntensities, {
          radius: 42,
          blur: 28,
          maxZoom: 16,
          gradient: {
            0.2: "#3b82c4",
            0.45: "#f0b429",
            0.75: "#c94c24",
            1.0: "#9e1b32",
          },
        }).addTo(activeMap);
      }

      const boundsPoints = [];

      // Zone hotspot pins
      heatData.zones.forEach((z) => {
        boundsPoints.push([z.lat, z.lng]);
        const size = 28 + Math.min(18, (z.weight || 0) * 3);
        const col = zoneColor(z.zone_type);
        const icon = L.divIcon({
          className: "zone-pin-wrap",
          html: `<div style="width:${size}px;height:${size}px;border-radius:50%;background:${col};border:3px solid #fff;color:#fff;font-weight:800;font-size:11px;display:grid;place-items:center;box-shadow:0 4px 14px rgba(20,58,107,0.32);">${z.weight || 0}</div>`,
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
        });
        L.marker([z.lat, z.lng], { icon })
          .bindPopup(
            `<div style="min-width:190px;font-family:'Plus Jakarta Sans','Noto Sans Devanagari',sans-serif;">
               <strong style="color:#13386b;">${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)}</strong><br/>
               <span style="font-size:12px;color:#556;">${PP.escapeHtml(z.location)}</span><hr style="border:none;border-top:1px solid #eee;margin:6px 0;"/>
               <span style="font-size:12px;">Type: <b>${PP.zoneLabel(z.zone_type)}</b><br/>
               Approved: <b>${z.approved_count}</b> · Pending: <b>${z.pending_count}</b><br/>
               Cancelled: <b>${z.cancelled_count}</b></span>
             </div>`
          )
          .addTo(markerGroup);
      });

      // Green (free) / Red (full) parking markers with OSM directions links
      spots.forEach((s) => {
        boundsPoints.push([s.lat, s.lng]);
        L.marker([s.lat, s.lng], { icon: PPMap.parkingIcon(s) })
          .bindPopup(PPMap.parkingPopupHtml(s))
          .addTo(markerGroup);
      });

      if (!fittedOnce && boundsPoints.length) {
        activeMap.fitBounds(boundsPoints, { padding: [36, 36] });
        fittedOnce = true;
      }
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

window.addEventListener("pp:langchange", loadHeatmap);
document.addEventListener("DOMContentLoaded", () => {
  const btn = document.getElementById("heatmap-refresh-btn");
  if (btn) btn.addEventListener("click", loadHeatmap);
  loadHeatmap();
});
