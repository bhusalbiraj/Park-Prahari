// Shared Leaflet + OpenStreetMap helper (zero API keys, works from local vendor/)

const PPMap = {
  KATHMANDU_CENTER: [27.702, 85.32],

  initDefaultIcons() {
    if (typeof L === "undefined" || !L.Icon || !L.Icon.Default) return;
    L.Icon.Default.mergeOptions({
      iconUrl: "vendor/images/marker-icon.png",
      iconRetinaUrl: "vendor/images/marker-icon-2x.png",
      shadowUrl: "vendor/images/marker-shadow.png",
    });
  },

  createOsmMap(elementId, options = {}) {
    if (typeof L === "undefined") {
      const el = document.getElementById(elementId);
      if (el) {
        el.innerHTML = `<div class="map-fallback-box">Map library could not load. Please refresh the page. / नक्सा लोड हुन सकेन। कृपया पेज रिफ्रेस गर्नुहोस्।</div>`;
      }
      return null;
    }
    this.initDefaultIcons();

    const container = document.getElementById(elementId);
    if (!container) return null;

    const map = L.map(elementId, {
      scrollWheelZoom: options.scrollWheelZoom !== false,
      zoomControl: options.zoomControl !== false,
    }).setView(options.center || this.KATHMANDU_CENTER, options.zoom || 13);

    // Friendly tile error banner overlay
    let errorBanner = container.parentElement.querySelector(`.map-tile-banner[data-for="${elementId}"]`);
    if (!errorBanner) {
      errorBanner = document.createElement("div");
      errorBanner.className = "map-tile-banner";
      errorBanner.dataset.for = elementId;
      errorBanner.style.display = "none";
      container.parentElement.insertBefore(errorBanner, container);
    }

    let tileErrors = 0;
    let tilesLoaded = 0;

    const updateErrorBanner = () => {
      const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
      if (tileErrors >= 2 && tilesLoaded === 0) {
        errorBanner.style.display = "flex";
        errorBanner.innerHTML =
          lang === "ne"
            ? "<span>नक्साको पृष्ठभूमि लोड हुन सकेन (इन्टरनेट ढिलो वा अफलाइन हुनसक्छ)। पार्किङ पिन र दूरी भने देखिरहनेछ।</span>"
            : "<span>Map background tiles could not load right now (slow or offline internet). Parking pins, distances, and popups still work.</span>";
      } else if (tilesLoaded > 0) {
        errorBanner.style.display = "none";
      }
    };

    const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution:
        '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
    });

    tiles.on("tileload", () => {
      tilesLoaded += 1;
      if (tilesLoaded > 0) errorBanner.style.display = "none";
    });
    tiles.on("tileerror", () => {
      tileErrors += 1;
      updateErrorBanner();
    });
    tiles.addTo(map);

    return map;
  },

  directionsUrl(toLat, toLng, fromLat = null, fromLng = null) {
    if (fromLat != null && fromLng != null) {
      return `https://www.openstreetmap.org/directions?engine=fossgis_osrm_foot&route=${encodeURIComponent(`${fromLat},${fromLng};${toLat},${toLng}`)}`;
    }
    return `https://www.openstreetmap.org/directions?to=${encodeURIComponent(`${toLat},${toLng}`)}`;
  },

  parkingIcon(spot, rank = null) {
    const free = Boolean(spot.is_free);
    const bg = free ? "#18794e" : "#b42318";
    const ring = free ? "#ecfdf3" : "#fef3f2";
    const label = rank != null ? `#${rank} P` : `P ${free ? spot.free_spots : 0}`;
    return L.divIcon({
      className: "parking-pin-wrap",
      html: `<div class="pp-map-pin ${free ? "is-free" : "is-full"}" style="background:${bg};border-color:${ring};">${label}</div>`,
      iconSize: [rank != null ? 52 : 48, 26],
      iconAnchor: [rank != null ? 26 : 24, 13],
    });
  },

  destinationIcon(label = "Destination") {
    return L.divIcon({
      className: "dest-pin-wrap",
      html: `<div class="pp-dest-pin" title="${PP.escapeHtml(label)}" style="width:18px;height:18px;border-radius:50%;background:#143a6b;border:3px solid #fff;box-shadow:0 2px 6px rgba(0,0,0,0.3);"></div>`,
      iconSize: [18, 18],
      iconAnchor: [9, 9],
    });
  },

  parkingPopupHtml(spot, opts = {}) {
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    const free = Boolean(spot.is_free);
    const statusTxt = free ? (lang === "ne" ? "खाली (FREE)" : "FREE") : (lang === "ne" ? "भरि (FULL)" : "FULL");
    const statusCol = free ? "#18794e" : "#b42318";
    const area = spot.area || spot.address || "Kathmandu";
    const spotType = spot.type || "open lot";
    const dirUrl = this.directionsUrl(spot.lat, spot.lng, opts.fromLat, opts.fromLng);
    const distLine =
      spot.distance_m != null
        ? `<br/>${lang === "ne" ? "दूरी" : "Distance"}: <b>${Math.round(spot.distance_m)}m</b>${spot.walk_min ? ` (~${spot.walk_min} ${lang === "ne" ? "मिनेट हिँडाइ" : "min walk"})` : ""}`
        : "";
    return `
      <div style="min-width:200px;font-family:Inter,Noto Sans Devanagari,sans-serif;line-height:1.45;">
        <strong style="color:#143a6b;font-size:0.92rem;">${PP.escapeHtml(spot.name)}</strong><br/>
        <span style="font-size:12px;color:#556;">${PP.escapeHtml(area)} · ${PP.escapeHtml(spotType)}</span>
        <hr style="border:none;border-top:1px solid #eee;margin:6px 0;"/>
        <span style="font-size:12px;">
          ${lang === "ne" ? "अवस्था" : "Status"}: <b style="color:${statusCol};">${statusTxt}</b><br/>
          ${lang === "ne" ? "खाली ठाउँ" : "Free spots"}: <b>${spot.free_spots} / ${spot.capacity}</b>${distLine}<br/>
          <span style="color:#64748b;">${PP.escapeHtml(spot.fee_note || "Standard rate")}</span>
        </span>
        <div style="margin-top:8px;">
          <a href="${dirUrl}" target="_blank" rel="noopener" style="display:inline-block;background:#143a6b;color:#fff;padding:4px 10px;border-radius:6px;font-size:12px;font-weight:600;text-decoration:none;">
            ${lang === "ne" ? "बाटो हेर्नुहोस् →" : "Directions →"}
          </a>
        </div>
      </div>
    `;
  },
};

window.PPMap = PPMap;
