// Destination parking finder + full Kathmandu parking map on the home page.

let destMap = null;
let destLayer = null;
let allSpotsLayer = null;
let allParkingCache = [];
let lastDest = null;
let activeSuggestionIdx = -1;

function ensureDestMap() {
  if (destMap) return destMap;
  destMap = PPMap.createOsmMap("dest-map", { center: [27.702, 85.32], zoom: 13 });
  if (!destMap) return null;
  allSpotsLayer = L.layerGroup().addTo(destMap);
  destLayer = L.layerGroup().addTo(destMap);

  destMap.on("click", (e) => {
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    const label = lang === "ne" ? "छानिएको स्थान" : "Map point";
    pickDestination(label, e.latlng.lat, e.latlng.lng);
  });
  return destMap;
}

async function renderAllParkingPins() {
  const map = ensureDestMap();
  if (!map || !allSpotsLayer) return;
  try {
    if (!allParkingCache.length) {
      allParkingCache = await PP.api("/api/parking");
    }
    allSpotsLayer.clearLayers();
    allParkingCache.forEach((s) => {
      L.marker([s.lat, s.lng], { icon: PPMap.parkingIcon(s) })
        .bindPopup(PPMap.parkingPopupHtml(s))
        .addTo(allSpotsLayer);
    });
  } catch {}
}

function formatDistance(meters) {
  const m = Math.round(meters || 0);
  if (m >= 1000) return `${(m / 1000).toFixed(2)} km`;
  return `${m} m`;
}

function getMatches(query) {
  const places = window.KATHMANDU_PLACES || [];
  const q = (query || "").trim().toLowerCase();
  if (!q) return places.slice(0, 8);
  return places
    .filter(
      (p) =>
        p.name.toLowerCase().includes(q) ||
        (p.ne && p.ne.toLowerCase().includes(q)) ||
        (p.type && p.type.toLowerCase().includes(q))
    )
    .slice(0, 10);
}

function hideSuggestions() {
  const box = document.getElementById("dest-suggestions");
  if (box) box.style.display = "none";
  activeSuggestionIdx = -1;
}

function showSuggestions(matches) {
  const box = document.getElementById("dest-suggestions");
  if (!box) return;
  if (!matches.length) {
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    box.innerHTML = `<div class="dest-sugg-empty">${lang === "ne" ? "ठाउँ भेटिएन — नक्सामा थिच्नुहोस्।" : "No match — tap the map instead."}</div>`;
    box.style.display = "block";
    return;
  }
  box.innerHTML = matches
    .map(
      (p, i) => `
      <button type="button" class="dest-sugg-item ${i === activeSuggestionIdx ? "is-active" : ""}" data-idx="${i}">
        <div>
          <strong>${PP.escapeHtml(p.name)}</strong>
          <small>${PP.escapeHtml(p.ne || "")}</small>
        </div>
        <span class="plain-count">${PP.escapeHtml(p.type || "")}</span>
      </button>
    `
    )
    .join("");
  box.style.display = "block";

  box.querySelectorAll(".dest-sugg-item").forEach((btn) => {
    btn.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const idx = Number(btn.dataset.idx);
      const chosen = matches[idx];
      if (chosen) {
        document.getElementById("dest-search-input").value = chosen.name;
        hideSuggestions();
        pickDestination(chosen.name, chosen.lat, chosen.lng);
      }
    });
  });
}

async function pickDestination(name, lat, lng) {
  lastDest = { name, lat, lng };
  const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
  const statusEl = document.getElementById("dest-status-msg");
  const resultsEl = document.getElementById("dest-results");

  statusEl.style.display = "block";
  statusEl.className = "dest-status-note";
  statusEl.textContent = lang === "ne" ? `${name} नजिक पार्किङ खोज्दै...` : `Finding parking near ${name}...`;

  try {
    const data = await PP.api(
      `/api/parking/nearest?lat=${encodeURIComponent(lat)}&lng=${encodeURIComponent(lng)}&limit=5&include_full_fallback=true`
    );
    const spots = data.nearest_5 || [];

    if (data.all_nearby_full) {
      statusEl.className = "dest-status-note is-warn";
      statusEl.textContent =
        lang === "ne"
          ? "नजिकका सबै पार्किङ भरि छन्। अर्का नजिकका देखाइएका छन्।"
          : "All nearby spots are full. Showing the next closest.";
    } else {
      statusEl.className = "dest-status-note is-ok";
      statusEl.textContent =
        lang === "ne"
          ? `${name} नजिकका ${spots.length} पार्किङ`
          : `${spots.length} closest parking spots to ${name}`;
    }

    resultsEl.innerHTML = spots
      .map((s, idx) => {
        const free = Boolean(s.is_free);
        const dirUrl = PPMap.directionsUrl(s.lat, s.lng, lat, lng);
        const walkLabel = lang === "ne" ? `${s.walk_min} मि. हिँडाइ` : `${s.walk_min} min walk`;
        return `
          <article class="dest-spot-card ${free ? "is-free" : "is-full"}">
            <div class="dest-spot-head">
              <span class="p-sign is-sm ${free ? "is-free" : "is-full"}">${idx + 1}</span>
              <strong style="flex:1;">${PP.escapeHtml(PP.cleanLabel(s.name))}</strong>
              <span class="badge ${free ? "badge-free" : "badge-full"}">
                ${free ? (lang === "ne" ? "खाली" : "Free") : (lang === "ne" ? "भरि" : "Full")}
              </span>
            </div>
            <div class="dest-spot-meta">
              <span>${formatDistance(s.distance_m)}</span>
              <span>${walkLabel}</span>
              <span>${s.free_spots}/${s.capacity} ${lang === "ne" ? "खाली" : "open"}</span>
            </div>
            <a class="btn btn-secondary btn-sm" href="${dirUrl}" target="_blank" rel="noopener">
              ${lang === "ne" ? "बाटो हेर्नुहोस् →" : "Directions →"}
            </a>
          </article>
        `;
      })
      .join("");

    const map = ensureDestMap();
    if (map && destLayer) {
      destLayer.clearLayers();
      const bounds = [[lat, lng]];

      L.marker([lat, lng], { icon: PPMap.destinationIcon(name), zIndexOffset: 500 })
        .bindPopup(`<strong>${PP.escapeHtml(name)}</strong>`)
        .addTo(destLayer);

      spots.forEach((s, idx) => {
        bounds.push([s.lat, s.lng]);
        L.polyline(
          [
            [lat, lng],
            [s.lat, s.lng],
          ],
          {
            color: s.is_free ? "#137a4d" : "#9e1b32",
            weight: 2.5,
            opacity: 0.72,
            dashArray: "6 6",
          }
        ).addTo(destLayer);

        L.marker([s.lat, s.lng], { icon: PPMap.parkingIcon(s, idx + 1), zIndexOffset: 300 })
          .bindPopup(PPMap.parkingPopupHtml(s, { fromLat: lat, fromLng: lng }))
          .addTo(destLayer);
      });

      map.fitBounds(bounds, { padding: [36, 36], maxZoom: 16 });
    }
  } catch (err) {
    statusEl.className = "dest-status-note is-warn";
    statusEl.textContent = err.message;
  }
}

function handleUseMyLocation() {
  const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
  if (!navigator.geolocation) {
    PP.toast(lang === "ne" ? "लोकेसन उपलब्ध छैन।" : "Location is not available in this browser.");
    return;
  }
  const btn = document.getElementById("dest-gps-btn");
  btn.disabled = true;
  navigator.geolocation.getCurrentPosition(
    (pos) => {
      btn.disabled = false;
      const label = lang === "ne" ? "मेरो लोकेसन" : "My location";
      document.getElementById("dest-search-input").value = label;
      pickDestination(label, pos.coords.latitude, pos.coords.longitude);
    },
    () => {
      btn.disabled = false;
      PP.toast(
        lang === "ne"
          ? "लोकेसन पाउन सकिएन। नाम खोज्नुहोस् वा नक्सामा थिच्नुहोस्।"
          : "Could not get your location. Search a place or tap the map."
      );
    },
    { timeout: 8000 }
  );
}

function initHomeFinder() {
  const input = document.getElementById("dest-search-input");
  const findBtn = document.getElementById("dest-find-btn");
  const gpsBtn = document.getElementById("dest-gps-btn");
  if (!input || !findBtn) return;

  ensureDestMap();
  renderAllParkingPins();

  input.addEventListener("focus", () => showSuggestions(getMatches(input.value)));
  input.addEventListener("input", () => {
    activeSuggestionIdx = -1;
    showSuggestions(getMatches(input.value));
  });
  input.addEventListener("keydown", (e) => {
    const matches = getMatches(input.value);
    if (e.key === "ArrowDown") {
      e.preventDefault();
      activeSuggestionIdx = Math.min(matches.length - 1, activeSuggestionIdx + 1);
      showSuggestions(matches);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      activeSuggestionIdx = Math.max(0, activeSuggestionIdx - 1);
      showSuggestions(matches);
    } else if (e.key === "Enter") {
      e.preventDefault();
      const chosen = activeSuggestionIdx >= 0 ? matches[activeSuggestionIdx] : matches[0];
      if (chosen) {
        input.value = chosen.name;
        hideSuggestions();
        pickDestination(chosen.name, chosen.lat, chosen.lng);
      }
    } else if (e.key === "Escape") {
      hideSuggestions();
    }
  });
  input.addEventListener("blur", () => setTimeout(hideSuggestions, 160));

  findBtn.addEventListener("click", () => {
    const matches = getMatches(input.value);
    if (matches[0]) {
      input.value = matches[0].name;
      hideSuggestions();
      pickDestination(matches[0].name, matches[0].lat, matches[0].lng);
    } else {
      PP.toast("Pick a place in Kathmandu or tap the map.");
    }
  });

  if (gpsBtn) gpsBtn.addEventListener("click", handleUseMyLocation);

  document.querySelectorAll("[data-quick-place]").forEach((chip) => {
    chip.addEventListener("click", () => {
      const targetName = chip.getAttribute("data-quick-place");
      const found = (window.KATHMANDU_PLACES || []).find((p) => p.name === targetName);
      if (found) {
        input.value = found.name;
        pickDestination(found.name, found.lat, found.lng);
      }
    });
  });

  const defaultPlace = (window.KATHMANDU_PLACES || []).find((p) => p.name === "Thamel");
  if (defaultPlace) {
    input.value = defaultPlace.name;
    pickDestination(defaultPlace.name, defaultPlace.lat, defaultPlace.lng);
  }
}

window.addEventListener("pp:langchange", () => {
  if (lastDest) pickDestination(lastDest.name, lastDest.lat, lastDest.lng);
});

document.addEventListener("DOMContentLoaded", initHomeFinder);
