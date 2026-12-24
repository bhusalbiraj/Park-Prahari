// Interactive touch-friendly multi-zone polygon editor for Park Prahari
// Supports: click/tap to add points, drag points to adjust, undo, clear, close shape,
// multiple zones per video, zone type picker (No Parking red, Footpath Blocked orange),
// name field, minutes allowed before warning, hide/show/rename/delete side panel,
// and save/load zone presets per video or camera.

(function () {
  const TYPE_META = {
    no_parking: {
      label: "No Parking",
      labelNe: "नो-पार्किङ",
      icon: "🚫",
      stroke: "#c92a2a",
      fill: "rgba(201, 42, 42, 0.24)",
      fillSelected: "rgba(201, 42, 42, 0.34)",
      badgeBg: "#fdecec",
    },
    footpath: {
      label: "Footpath Blocked",
      labelNe: "पैदल मार्ग अवरुद्ध",
      icon: "🚶",
      stroke: "#e86c00",
      fill: "rgba(232, 108, 0, 0.24)",
      fillSelected: "rgba(232, 108, 0, 0.35)",
      badgeBg: "#fff1e0",
    },
  };

  function makeId() {
    return "z_" + Math.random().toString(36).slice(2, 8);
  }

  function cloneZone(z, idx) {
    const ztype = z.zone_type === "footpath" ? "footpath" : "no_parking";
    const warnSec =
      z.warn_seconds != null
        ? Number(z.warn_seconds)
        : Math.round(Number(z.warn_minutes != null ? z.warn_minutes : 0.17) * 60);
    return {
      id: z.id || makeId(),
      code: (z.code || `Z${idx + 1}`).toUpperCase(),
      name: z.name || `Zone ${idx + 1}`,
      zone_type: ztype,
      warn_seconds: Math.max(0, warnSec),
      warn_minutes: Number((Math.max(0, warnSec) / 60).toFixed(2)),
      visible: z.visible !== false,
      closed: z.closed !== false && (z.polygon || []).length >= 3,
      polygon: (z.polygon || []).map((p) => [Number(p[0]), Number(p[1])]),
    };
  }

  class ZoneEditor {
    constructor(opts) {
      this.canvas = opts.canvas;
      this.sideListEl = opts.sideListEl;
      this.presetSelectEl = opts.presetSelectEl;
      this.nameInputEl = opts.nameInputEl;
      this.minutesInputEl = opts.minutesInputEl;
      this.typeBtnContainer = opts.typeBtnContainer;
      this.onChange = opts.onChange || (() => {});
      this.onToast = opts.onToast || (() => {});

      this.zones = [];
      this.selectedId = null;
      this.frameImg = null;
      this.previewOverlayUrl = null;
      this.showingLivePreview = false;
      this.sourceKey = "default";
      this.defaultZones = [];
      this.presets = [];

      // Drag state
      this.dragging = null; // { zoneId, pointIdx }
      this.hoverPoint = null;
      this.ctx = this.canvas.getContext("2d");

      this._bindEvents();
      window.addEventListener("resize", () => this.render());
    }

    getSelectedZone() {
      return this.zones.find((z) => z.id === this.selectedId) || null;
    }

    getZones() {
      return this.zones.map((z) => ({
        ...z,
        polygon: z.polygon.map((p) => [Number(p[0].toFixed(4)), Number(p[1].toFixed(4))]),
      }));
    }

    setSourceKey(key) {
      this.sourceKey = key || "default";
    }

    setDefaultZones(list) {
      this.defaultZones = (list || []).map((z, i) => cloneZone(z, i));
    }

    setImage(url) {
      this.previewOverlayUrl = null;
      this.showingLivePreview = false;
      const img = new Image();
      img.onload = () => {
        this.frameImg = img;
        this.render();
      };
      img.src = url;
    }

    setLivePreviewImage(url) {
      this.previewOverlayUrl = url;
      this.showingLivePreview = Boolean(url);
      this.render();
    }

    setShowLivePreview(show) {
      this.showingLivePreview = Boolean(show && this.previewOverlayUrl);
      this.render();
    }

    loadZones(list) {
      this.zones = (list || []).map((z, i) => cloneZone(z, i));
      this.selectedId = this.zones.length ? this.zones[0].id : null;
      this.syncFormFromSelected();
      this.render();
      this.renderSideList();
      this.onChange(this.getZones());
    }

    useDefaultZones() {
      if (this.defaultZones.length) {
        this.loadZones(this.defaultZones);
      } else {
        this.loadZones([
          {
            code: "Z1",
            name: "No Parking Curb",
            zone_type: "no_parking",
            warn_seconds: 10,
            polygon: [[0.08, 0.54], [0.46, 0.54], [0.48, 0.9], [0.06, 0.9]],
          },
          {
            code: "Z2",
            name: "Footpath Strip",
            zone_type: "footpath",
            warn_seconds: 10,
            polygon: [[0.54, 0.52], [0.94, 0.52], [0.96, 0.9], [0.52, 0.9]],
          },
        ]);
      }
      this.onToast("Loaded default zones.");
    }

    addNewZone(zoneType = "no_parking") {
      const nextNum = this.zones.length + 1;
      const z = cloneZone(
        {
          id: makeId(),
          code: `Z${nextNum}`,
          name: zoneType === "footpath" ? `Footpath ${nextNum}` : `No Parking ${nextNum}`,
          zone_type: zoneType,
          warn_seconds: 60,
          visible: true,
          closed: false,
          polygon: [],
        },
        nextNum - 1
      );
      this.zones.push(z);
      this.selectedId = z.id;
      this.showingLivePreview = false;
      this.syncFormFromSelected();
      this.render();
      this.renderSideList();
      this.onChange(this.getZones());
      this.onToast(`Tap/click on the frame to draw "${z.name}".`);
    }

    setSelectedType(ztype) {
      const z = this.getSelectedZone();
      if (!z) return;
      z.zone_type = ztype === "footpath" ? "footpath" : "no_parking";
      this._updateTypeButtons(z.zone_type);
      this.render();
      this.renderSideList();
      this.onChange(this.getZones());
    }

    undoPoint() {
      const z = this.getSelectedZone();
      if (!z || !z.polygon.length) return;
      z.polygon.pop();
      if (z.polygon.length < 3) z.closed = false;
      this.render();
      this.renderSideList();
      this.onChange(this.getZones());
    }

    clearSelected() {
      const z = this.getSelectedZone();
      if (!z) return;
      z.polygon = [];
      z.closed = false;
      this.showingLivePreview = false;
      this.render();
      this.renderSideList();
      this.onChange(this.getZones());
    }

    closeSelectedShape() {
      const z = this.getSelectedZone();
      if (!z) return;
      if (z.polygon.length < 3) {
        this.onToast("Add at least 3 points before closing the shape.");
        return;
      }
      z.closed = true;
      this.render();
      this.renderSideList();
      this.onChange(this.getZones());
      this.onToast(`Closed "${z.name}" (${z.polygon.length} points).`);
    }

    syncFormFromSelected() {
      const z = this.getSelectedZone();
      if (this.nameInputEl) this.nameInputEl.value = z ? z.name : "";
      if (this.minutesInputEl) {
        this.minutesInputEl.value = z ? (z.warn_seconds / 60).toFixed(2).replace(/\.00$/, "") : "1";
      }
      this._updateTypeButtons(z ? z.zone_type : "no_parking");
    }

    _updateTypeButtons(activeType) {
      if (!this.typeBtnContainer) return;
      this.typeBtnContainer.querySelectorAll("[data-zone-type-btn]").forEach((btn) => {
        const t = btn.getAttribute("data-zone-type-btn");
        btn.classList.toggle("is-active", t === activeType);
      });
    }

    renderSideList() {
      if (!this.sideListEl) return;
      if (!this.zones.length) {
        this.sideListEl.innerHTML = `<div class="ze-empty">No zones yet. Click <strong>+ New Zone</strong> to draw on frame 1.</div>`;
        return;
      }
      this.sideListEl.innerHTML = this.zones
        .map((z) => {
          const meta = TYPE_META[z.zone_type] || TYPE_META.no_parking;
          const isSel = z.id === this.selectedId;
          const waitText =
            z.warn_seconds >= 60
              ? `${(z.warn_seconds / 60).toFixed(z.warn_seconds % 60 ? 1 : 0)} min`
              : `${z.warn_seconds}s`;
          return `
            <div class="ze-item ${isSel ? "is-selected" : ""} ${z.visible ? "" : "is-hidden"}" data-ze-id="${escapeAttr(z.id)}">
              <div class="ze-item-top" data-ze-select="${escapeAttr(z.id)}">
                <span class="ze-dot" style="background:${meta.stroke};"></span>
                <span class="ze-icon">${meta.icon}</span>
                <div class="ze-meta">
                  <strong>${escapeHtml(z.name)}</strong>
                  <small>${meta.label} · ${waitText} · ${z.polygon.length} pts${z.closed ? "" : " (open)"}</small>
                </div>
              </div>
              <div class="ze-actions">
                <button type="button" class="ze-icon-btn" title="Rename" data-ze-rename="${escapeAttr(z.id)}">✏️</button>
                <button type="button" class="ze-icon-btn" title="${z.visible ? "Hide" : "Show"}" data-ze-toggle="${escapeAttr(z.id)}">${z.visible ? "👁️" : "🙈"}</button>
                <button type="button" class="ze-icon-btn is-danger" title="Delete" data-ze-delete="${escapeAttr(z.id)}">🗑️</button>
              </div>
            </div>
          `;
        })
        .join("");

      this.sideListEl.querySelectorAll("[data-ze-select]").forEach((el) => {
        el.addEventListener("click", () => {
          this.selectedId = el.getAttribute("data-ze-select");
          this.showingLivePreview = false;
          this.syncFormFromSelected();
          this.render();
          this.renderSideList();
        });
      });
      this.sideListEl.querySelectorAll("[data-ze-rename]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const id = btn.getAttribute("data-ze-rename");
          const z = this.zones.find((item) => item.id === id);
          if (!z) return;
          const next = window.prompt("Rename zone:", z.name);
          if (next && next.trim()) {
            z.name = next.trim();
            if (z.id === this.selectedId && this.nameInputEl) this.nameInputEl.value = z.name;
            this.render();
            this.renderSideList();
            this.onChange(this.getZones());
          }
        });
      });
      this.sideListEl.querySelectorAll("[data-ze-toggle]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const id = btn.getAttribute("data-ze-toggle");
          const z = this.zones.find((item) => item.id === id);
          if (!z) return;
          z.visible = !z.visible;
          this.render();
          this.renderSideList();
          this.onChange(this.getZones());
        });
      });
      this.sideListEl.querySelectorAll("[data-ze-delete]").forEach((btn) => {
        btn.addEventListener("click", (e) => {
          e.stopPropagation();
          const id = btn.getAttribute("data-ze-delete");
          this.zones = this.zones.filter((item) => item.id !== id);
          if (this.selectedId === id) {
            this.selectedId = this.zones.length ? this.zones[0].id : null;
          }
          this.syncFormFromSelected();
          this.render();
          this.renderSideList();
          this.onChange(this.getZones());
        });
      });
    }

    async refreshPresets() {
      if (!this.presetSelectEl) return;
      try {
        const res = await fetch(
          `/api/video/zone-presets?source_key=${encodeURIComponent(this.sourceKey || "default")}`
        );
        const data = await res.json();
        this.presets = data.presets || [];
        if (!this.presets.length) {
          this.presetSelectEl.innerHTML = `<option value="">No saved zones yet</option>`;
          return;
        }
        this.presetSelectEl.innerHTML =
          `<option value="">Load saved zone...</option>` +
          this.presets
            .map(
              (p) =>
                `<option value="${escapeAttr(p.id)}">${escapeHtml(p.label)} (${escapeHtml(p.source_key)} · ${(p.zones || []).length} zone(s))</option>`
            )
            .join("");
      } catch {
        this.presetSelectEl.innerHTML = `<option value="">Load saved zone...</option>`;
      }
    }

    loadPresetById(id) {
      const preset = this.presets.find((p) => p.id === id);
      if (!preset) return;
      this.loadZones(preset.zones || []);
      this.onToast(`Loaded saved zone set "${preset.label}".`);
    }

    async saveCurrentPreset(label) {
      const cleanLabel = (label || "").trim();
      if (!cleanLabel) {
        this.onToast("Enter a name to save these zones.");
        return null;
      }
      const res = await fetch("/api/video/zone-presets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          label: cleanLabel,
          source_key: this.sourceKey || "default",
          zones: this.getZones(),
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${res.status}`);
      }
      const saved = await res.json();
      await this.refreshPresets();
      this.onToast(`Saved "${saved.label}" for reuse!`);
      return saved;
    }

    _canvasNormCoords(clientX, clientY) {
      const rect = this.canvas.getBoundingClientRect();
      const nx = Math.max(0, Math.min(1, (clientX - rect.left) / Math.max(1, rect.width)));
      const ny = Math.max(0, Math.min(1, (clientY - rect.top) / Math.max(1, rect.height)));
      return [nx, ny];
    }

    _findHitPoint(nx, ny, radiusPx = 18) {
      const w = this.canvas.clientWidth || this.canvas.width || 1;
      const h = this.canvas.clientHeight || this.canvas.height || 1;
      const px = nx * w;
      const py = ny * h;
      // Search selected zone first so overlapping vertices prioritise active zone
      const ordered = [...this.zones].sort((a, b) => (a.id === this.selectedId ? -1 : b.id === this.selectedId ? 1 : 0));
      for (const z of ordered) {
        if (!z.visible) continue;
        for (let i = 0; i < z.polygon.length; i++) {
          const vx = z.polygon[i][0] * w;
          const vy = z.polygon[i][1] * h;
          if (Math.hypot(vx - px, vy - py) <= radiusPx) {
            return { zoneId: z.id, pointIdx: i };
          }
        }
      }
      return null;
    }

    _bindEvents() {
      this.canvas.style.touchAction = "none";

      this.canvas.addEventListener("pointerdown", (e) => {
        if (!this.frameImg || this.showingLivePreview) return;
        const [nx, ny] = this._canvasNormCoords(e.clientX, e.clientY);
        const hitRadius = e.pointerType === "touch" ? 24 : 15;
        const hit = this._findHitPoint(nx, ny, hitRadius);

        if (hit) {
          this.selectedId = hit.zoneId;
          this.dragging = hit;
          this.canvas.setPointerCapture(e.pointerId);
          this.syncFormFromSelected();
          this.renderSideList();
          this.render();
          return;
        }

        // Otherwise add a point to the currently selected zone (creating one if empty)
        let z = this.getSelectedZone();
        if (!z) {
          this.addNewZone("no_parking");
          z = this.getSelectedZone();
        }
        if (z) {
          z.visible = true;
          z.polygon.push([Number(nx.toFixed(4)), Number(ny.toFixed(4))]);
          if (z.polygon.length >= 3 && z.closed) {
            // Keep closed shape expanding smoothly as points are added
          }
          this.render();
          this.renderSideList();
          this.onChange(this.getZones());
        }
      });

      this.canvas.addEventListener("pointermove", (e) => {
        if (!this.frameImg || this.showingLivePreview) return;
        const [nx, ny] = this._canvasNormCoords(e.clientX, e.clientY);
        if (this.dragging) {
          const z = this.zones.find((item) => item.id === this.dragging.zoneId);
          if (z && z.polygon[this.dragging.pointIdx]) {
            z.polygon[this.dragging.pointIdx] = [Number(nx.toFixed(4)), Number(ny.toFixed(4))];
            this.render();
          }
          return;
        }
        const hit = this._findHitPoint(nx, ny, 15);
        this.hoverPoint = hit;
        this.canvas.style.cursor = hit ? "grab" : "crosshair";
      });

      const endDrag = () => {
        if (this.dragging) {
          this.dragging = null;
          this.renderSideList();
          this.onChange(this.getZones());
        }
      };
      this.canvas.addEventListener("pointerup", endDrag);
      this.canvas.addEventListener("pointercancel", endDrag);

      if (this.nameInputEl) {
        this.nameInputEl.addEventListener("input", () => {
          const z = this.getSelectedZone();
          if (!z) return;
          z.name = this.nameInputEl.value;
          this.render();
          this.renderSideList();
          this.onChange(this.getZones());
        });
      }

      if (this.minutesInputEl) {
        this.minutesInputEl.addEventListener("input", () => {
          const z = this.getSelectedZone();
          if (!z) return;
          const mins = Math.max(0, Number(this.minutesInputEl.value || 0));
          z.warn_minutes = Number(mins.toFixed(2));
          z.warn_seconds = Math.round(mins * 60);
          this.render();
          this.renderSideList();
          this.onChange(this.getZones());
        });
      }
    }

    render() {
      if (!this.canvas) return;
      const parentW = this.canvas.parentElement ? this.canvas.parentElement.clientWidth : 740;
      const maxW = Math.max(260, Math.min(880, parentW || 740));

      if (this.showingLivePreview && this.previewOverlayUrl) {
        const img = new Image();
        img.onload = () => {
          const scale = maxW / Math.max(1, img.naturalWidth);
          this.canvas.width = Math.round(img.naturalWidth * scale);
          this.canvas.height = Math.round(img.naturalHeight * scale);
          this.ctx.drawImage(img, 0, 0, this.canvas.width, this.canvas.height);
        };
        img.src = this.previewOverlayUrl;
        return;
      }

      if (!this.frameImg) return;
      const scale = maxW / Math.max(1, this.frameImg.naturalWidth);
      this.canvas.width = Math.round(this.frameImg.naturalWidth * scale);
      this.canvas.height = Math.round(this.frameImg.naturalHeight * scale);
      const ctx = this.ctx;
      ctx.drawImage(this.frameImg, 0, 0, this.canvas.width, this.canvas.height);

      // Draw every visible zone
      for (const z of this.zones) {
        if (!z.visible || !z.polygon.length) continue;
        const meta = TYPE_META[z.zone_type] || TYPE_META.no_parking;
        const isSel = z.id === this.selectedId;

        ctx.save();
        ctx.beginPath();
        z.polygon.forEach(([nx, ny], i) => {
          const px = nx * this.canvas.width;
          const py = ny * this.canvas.height;
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        });
        if (z.closed && z.polygon.length >= 3) {
          ctx.closePath();
          ctx.fillStyle = isSel ? meta.fillSelected : meta.fill;
          ctx.fill();
        }
        ctx.strokeStyle = meta.stroke;
        ctx.lineWidth = isSel ? 3.5 : 2;
        if (!z.closed) ctx.setLineDash([6, 5]);
        ctx.stroke();
        ctx.setLineDash([]);

        // Zone label pill at centroid / first vertex
        const anchor = z.polygon[0];
        const lx = Math.max(8, Math.min(this.canvas.width - 140, anchor[0] * this.canvas.width));
        const ly = Math.max(22, anchor[1] * this.canvas.height - 10);
        const label = `${meta.icon} ${z.name}`;
        ctx.font = "600 12px Poppins, sans-serif";
        const tw = ctx.measureText(label).width;
        ctx.fillStyle = meta.stroke;
        ctx.beginPath();
        roundRect(ctx, lx - 4, ly - 15, tw + 12, 21, 6);
        ctx.fill();
        ctx.fillStyle = "#fff";
        ctx.fillText(label, lx + 2, ly - 1);

        // Draggable vertex handles
        z.polygon.forEach(([nx, ny], i) => {
          const px = nx * this.canvas.width;
          const py = ny * this.canvas.height;
          const r = isSel ? 8 : 5.5;
          ctx.beginPath();
          ctx.arc(px, py, r, 0, Math.PI * 2);
          ctx.fillStyle = isSel ? "#fff" : meta.stroke;
          ctx.fill();
          ctx.lineWidth = isSel ? 3 : 1.5;
          ctx.strokeStyle = isSel ? meta.stroke : "#fff";
          ctx.stroke();

          if (isSel) {
            ctx.fillStyle = "#162235";
            ctx.font = "bold 10px Poppins, sans-serif";
            ctx.textAlign = "center";
            ctx.textBaseline = "middle";
            ctx.fillText(String(i + 1), px, py + 0.5);
            ctx.textAlign = "left";
            ctx.textBaseline = "alphabetic";
          }
        });
        ctx.restore();
      }
    }
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r);
    ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r);
    ctx.quadraticCurveTo(x, y, x + r, y);
  }

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function escapeAttr(text) {
    return escapeHtml(text).replace(/"/g, "&quot;");
  }

  window.ParkZoneEditor = ZoneEditor;
})();
