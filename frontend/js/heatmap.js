// Leaflet + leaflet.heat hotspot map for Kathmandu Valley (Ason, New Road, Thamel, Putalisadak, Baneshwor, Lagankhel)

let map = null;
let heatLayer = null;
let markerGroup = null;
let fittedOnce = false;

function zoneColor(type) {
  return type === "footpath" ? "#9e1b32" : "#d99116";
}

function ensureMap() {
  if (map) return map;
  map = L.map("map", { scrollWheelZoom: true }).setView([27.696, 85.322], 13);
  L.tileLayer("https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap &copy; CARTO",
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
        }).addTo(map);
      }

      const boundsPoints = [];

      // Custom glowing zone hotspot markers
      heatData.zones.forEach((z) => {
        boundsPoints.push([z.lat, z.lng]);
        const size = 26 + Math.min(18, (z.weight || 0) * 3);
        const col = zoneColor(z.zone_type);
        const icon = L.divIcon({
          className: "zone-pin-wrap",
          html: `<div style="width:${size}px;height:${size}px;border-radius:50%;background:${col};border:3px solid #fff;color:#fff;font-weight:800;font-size:11px;display:grid;place-items:center;box-shadow:0 4px 14px rgba(20,58,107,0.32);">${z.weight || 0}</div>`,
          iconSize: [size, size],
          iconAnchor: [size / 2, size / 2],
        });
        L.marker([z.lat, z.lng], { icon })
          .bindPopup(
            `<div style="min-width:190px;font-family:Poppins,Noto Sans Devanagari,sans-serif;">
               <strong style="color:#143a6b;">${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)}</strong><br/>
               <span style="font-size:12px;color:#556;">${PP.escapeHtml(z.location)}</span><hr style="border:none;border-top:1px solid #eee;margin:6px 0;"/>
               <span style="font-size:12px;">Type: <b>${PP.zoneLabel(z.zone_type)}</b><br/>
               Approved: <b>${z.approved_count}</b> · Pending: <b>${z.pending_count}</b><br/>
               Auto-cancelled: <b>${z.cancelled_count}</b></span>
             </div>`
          )
          .addTo(markerGroup);
      });

      // Custom P markers for Kathmandu demo parking lots
      spots.forEach((s) => {
        boundsPoints.push([s.lat, s.lng]);
        const bg = s.is_free ? "#143a6b" : "#8b2635";
        const icon = L.divIcon({
          className: "parking-pin-wrap",
          html: `<div style="background:${bg};color:#fff;font-weight:800;font-size:11px;padding:0 6px;height:24px;border-radius:7px;display:inline-flex;align-items:center;gap:3px;border:2px solid #f7c948;box-shadow:0 3px 10px rgba(0,0,0,0.28);white-space:nowrap;">P ${s.is_free ? s.free_spots : 0}</div>`,
          iconSize: [44, 24],
          iconAnchor: [22, 12],
        });
        L.marker([s.lat, s.lng], { icon })
          .bindPopup(
            `<div style="min-width:185px;font-family:Poppins,Noto Sans Devanagari,sans-serif;">
               <strong style="color:#143a6b;">${PP.escapeHtml(s.code)} · ${PP.escapeHtml(s.name)}</strong><br/>
               <span style="font-size:12px;color:#556;">${PP.escapeHtml(s.address)}</span><hr style="border:none;border-top:1px solid #eee;margin:6px 0;"/>
               <span style="font-size:12px;">Status: <b style="color:${s.is_free ? "#18794e" : "#9e1b32"};">${s.is_free ? "FREE" : "FULL"}</b><br/>
               Open spots: <b>${s.free_spots} / ${s.capacity}</b> (demo)<br/>
               ${PP.escapeHtml(s.fee_note)}</span>
             </div>`
          )
          .addTo(markerGroup);
      });

      if (!fittedOnce && boundsPoints.length) {
        map.fitBounds(boundsPoints, { padding: [36, 36] });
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
