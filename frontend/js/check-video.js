// Check a Video - 7-step animated pipeline UI with optional polygon adjustment

let currentJob = null;
let analysisData = null;
let defaultPolygons = {};
let customPolygon = [];
let frameImg = null;

function setStepState(num, state, label) {
  const el = document.querySelector(`.pipeline-step[data-step="${num}"]`);
  if (!el) return;
  el.classList.remove("is-active", "is-done", "is-warn");
  if (state === "active") el.classList.add("is-active");
  if (state === "done") el.classList.add("is-done");
  if (state === "warn") el.classList.add("is-warn");
  const badge = el.querySelector(".step-state");
  if (badge) badge.textContent = label || state;
}

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function drawPolygonCanvas() {
  const canvas = document.getElementById("zone-canvas");
  if (!canvas || !frameImg) return;
  const maxW = Math.min(820, canvas.parentElement.clientWidth || 720);
  const scale = maxW / frameImg.naturalWidth;
  canvas.width = Math.round(frameImg.naturalWidth * scale);
  canvas.height = Math.round(frameImg.naturalHeight * scale);
  const ctx = canvas.getContext("2d");
  ctx.drawImage(frameImg, 0, 0, canvas.width, canvas.height);

  if (customPolygon.length > 0) {
    const ztype = document.getElementById("cv-zone-type").value;
    const stroke = ztype === "footpath" ? "#9e1b32" : "#d99116";
    const fill = ztype === "footpath" ? "rgba(158, 27, 50, 0.22)" : "rgba(217, 145, 22, 0.24)";
    ctx.beginPath();
    customPolygon.forEach(([nx, ny], idx) => {
      const px = nx * canvas.width;
      const py = ny * canvas.height;
      if (idx === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    if (customPolygon.length >= 3) {
      ctx.closePath();
      ctx.fillStyle = fill;
      ctx.fill();
    }
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 3;
    ctx.stroke();

    customPolygon.forEach(([nx, ny], i) => {
      const px = nx * canvas.width;
      const py = ny * canvas.height;
      ctx.beginPath();
      ctx.arc(px, py, 6, 0, Math.PI * 2);
      ctx.fillStyle = "#f7c948";
      ctx.fill();
      ctx.strokeStyle = "#143a6b";
      ctx.lineWidth = 2;
      ctx.stroke();
      ctx.fillStyle = "#143a6b";
      ctx.font = "bold 11px Poppins, sans-serif";
      ctx.fillText(String(i + 1), px + 8, py - 6);
    });
  }
}

function loadFramePreview(url, meta) {
  const card = document.getElementById("zone-editor-card");
  card.style.display = "block";
  frameImg = new Image();
  frameImg.onload = () => drawPolygonCanvas();
  frameImg.src = url;
  if (meta) {
    document.getElementById("video-meta-line").textContent =
      `Frame 1 preview (${meta.width}×${meta.height}, ${meta.fps} fps, ~${meta.duration_sec}s). Click to redraw zone corners if needed, or leave the default polygon.`;
  }
}

async function handleVideoUpload(formData, labelText) {
  const note = document.getElementById("cv-status-note");
  const runBtn = document.getElementById("run-analysis-btn");
  note.textContent = "Uploading and reading frame 1...";
  setStepState(1, "active", "Uploading...");
  try {
    const res = await fetch("/api/video/upload", { method: "POST", body: formData });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    currentJob = data;
    defaultPolygons = data.default_polygons || defaultPolygons;
    const ztype = document.getElementById("cv-zone-type").value;
    customPolygon = (defaultPolygons[ztype] || []).map((p) => [...p]);
    document.getElementById("upload-label").textContent = labelText || data.filename;
    document.getElementById("s1-desc").textContent =
      `Loaded "${data.filename}" (${data.metadata.width}×${data.metadata.height}, ~${data.metadata.duration_sec}s).`;
    setStepState(1, "done", "Done");
    loadFramePreview(data.first_frame_url, data.metadata);
    runBtn.disabled = false;
    note.textContent = "Ready! Adjust the zone polygon above if needed, then click Run 7-Step Pipeline.";
    PP.toast("Video uploaded! Ready to analyze.");
  } catch (err) {
    setStepState(1, "warn", "Error");
    note.textContent = err.message;
    PP.toast(`Upload failed: ${err.message}`);
  }
}

async function runPipeline() {
  if (!currentJob) return;
  const runBtn = document.getElementById("run-analysis-btn");
  const zoneCode = document.getElementById("cv-zone-select").value || "Z1";
  const zoneType = document.getElementById("cv-zone-type").value || "no_parking";
  const sampleFps = Number(document.getElementById("cv-sample-fps").value || 3);
  const minSeconds = Number(document.getElementById("cv-min-seconds").value || 2);

  runBtn.disabled = true;
  runBtn.textContent = "Analyzing frames...";
  setStepState(2, "active", "Scanning...");
  setStepState(3, "waiting", "Waiting");
  setStepState(4, "waiting", "Waiting");
  setStepState(5, "waiting", "Waiting");
  setStepState(6, "waiting", "Waiting");
  setStepState(7, "waiting", "Waiting");

  try {
    const res = await PP.api("/api/video/analyze", {
      method: "POST",
      body: JSON.stringify({
        job_id: currentJob.job_id,
        zone_code: zoneCode,
        zone_type: zoneType,
        polygon: customPolygon.length >= 3 ? customPolygon : null,
        sample_fps: sampleFps,
        min_seconds: minSeconds,
      }),
    });
    analysisData = res;

    // Step 2: YOLO boxes frame
    await sleep(350);
    const countsTxt = Object.entries(res.vehicle_type_counts || {})
      .map(([k, v]) => `${PP.vehicleIcon(k)} ${k}: ${v}`)
      .join(" · ");
    document.getElementById("s2-desc").innerHTML = res.detector_error
      ? `<span style="color:var(--crimson);">${PP.escapeHtml(res.detector_error)}</span>`
      : `Sampled <strong>${res.sampled_frames} frames</strong> (~${res.sample_fps} fps). Key frame at ${res.detection_frame_time}s found <strong>${res.vehicle_count_in_key_frame}</strong> vehicle(s). ${countsTxt ? `<br/>${countsTxt}` : ""}`;
    const s2Media = document.getElementById("s2-media");
    if (res.detection_frame_url) {
      s2Media.style.display = "block";
      s2Media.innerHTML = `<img src="${PP.escapeHtml(res.detection_frame_url)}" alt="YOLO detections frame" class="pipeline-img" />`;
    }
    setStepState(2, res.detector_error ? "warn" : "done", res.detector_error ? "Needs weights" : "Done");

    // Step 3: Zone dwell check
    await sleep(420);
    document.getElementById("s3-desc").innerHTML =
      `${PP.escapeHtml(res.zone_note)} ` +
      `<span class="badge badge-${PP.escapeHtml(zoneType)}" style="margin-left:6px;">${PP.zoneLabel(zoneType)}</span>`;
    setStepState(
      3,
      res.vehicle_in_zone ? "done" : "warn",
      res.vehicle_in_zone ? `${res.offender_dwell_sec}s in zone` : "Check zone"
    );

    // Step 4: OCR crop + dual-script readout + manual fallback input
    await sleep(420);
    document.getElementById("s4-interactive").style.display = "block";
    const cropWrap = document.getElementById("s4-crop-wrap");
    cropWrap.innerHTML = res.plate_crop_url
      ? `<img src="${PP.escapeHtml(res.plate_crop_url)}" alt="Cropped plate" class="plate-crop-img" style="object-fit:contain;" />`
      : `<div class="plate-crop-empty">No crop<br/>(enter plate manually)</div>`;
    const input = document.getElementById("manual-plate-input");
    input.value = res.ocr_plate || "";
    const hint = document.getElementById("s4-hint");

    const scriptLabel =
      res.ocr_script === "ne"
        ? "नेपाली (Devanagari)"
        : res.ocr_script === "mixed"
        ? "Mixed script"
        : "English (Latin)";
    const confPct = res.ocr_confidence ? `${Math.round(res.ocr_confidence * 100)}%` : "";
    const candChips = (res.ocr_candidates || [])
      .map(
        (c) =>
          `<button type="button" class="dest-chip" data-cand-plate="${PP.escapeHtml(c.plate)}">${PP.escapeHtml(c.raw_text)} (${Math.round((c.confidence || 0) * 100)}%)</button>`
      )
      .join(" ");
    const candHtml = candChips
      ? `<div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:6px; align-items:center;"><span style="font-size:0.74rem; color:var(--ink-muted);">OCR candidates:</span>${candChips}</div>`
      : "";

    if (res.ocr_plate && res.owner_found) {
      hint.innerHTML =
        `Detected <strong>${PP.escapeHtml(res.ocr_raw_text || res.ocr_plate)}</strong> ` +
        `→ normalised <code>${PP.escapeHtml(res.ocr_plate)}</code> ` +
        `<span class="badge badge-free">${PP.escapeHtml(scriptLabel)}${confPct ? ` · ${confPct}` : ""}</span>` +
        ` — matched a mock owner!${candHtml}`;
      setStepState(4, "done", "OCR matched");
      await renderOwnerPreview(res.ocr_plate);
    } else if (res.ocr_plate) {
      hint.innerHTML =
        `Detected <strong>${PP.escapeHtml(res.ocr_raw_text || res.ocr_plate)}</strong> ` +
        `→ normalised <code>${PP.escapeHtml(res.ocr_plate)}</code> ` +
        `<span class="badge badge-info">${PP.escapeHtml(scriptLabel)}${confPct ? ` · ${confPct}` : ""}</span>. ` +
        `Not in mock database yet — click below to check or edit it.${candHtml}`;
      setStepState(4, "warn", "Detected · verify");
    } else {
      hint.innerHTML = "EasyOCR could not read a clear plate from these frames. Type a plate below — e.g. <code>Ba 1 Pa 2345</code> or <code>बा १ प २३४५</code>.";
      setStepState(4, "warn", "Manual entry");
      input.focus();
    }

    hint.querySelectorAll("[data-cand-plate]").forEach((btn) => {
      btn.addEventListener("click", () => {
        input.value = btn.getAttribute("data-cand-plate");
        renderOwnerPreview(input.value);
      });
    });

    // Show initial nearest parking preview even before confirm
    renderParkingOptions(res.parking_options || [], false);
    PP.toast("Pipeline scan finished! Confirm the plate in Step 4.");
  } catch (err) {
    setStepState(2, "warn", "Error");
    PP.toast(`Analysis failed: ${err.message}`);
  } finally {
    runBtn.disabled = false;
    runBtn.textContent = "Re-run 7-Step Pipeline";
  }
}

async function renderOwnerPreview(plateText) {
  const plate = (plateText || "").trim();
  if (!plate) return;
  const s5 = document.getElementById("s5-body");
  try {
    const info = await PP.api(`/api/owners/lookup?plate=${encodeURIComponent(plate)}`);
    if (info.found && info.owner) {
      const o = info.owner;
      s5.innerHTML = `
        <div class="owner-mini-card">
          <div>
            <span class="vehicle-emoji">${PP.vehicleIcon(o.vehicle_type)}</span>
            <strong>${PP.escapeHtml(o.full_name)}</strong>
            <span class="plate-chip">${PP.escapeHtml(o.plate)}</span>
            ${o.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(o.plate_ne)}</span>` : ""}
          </div>
          <div style="font-size:0.84rem; color:var(--ink-soft); margin-top:6px;">
            Phone (mock): <strong>${PP.escapeHtml(o.phone)}</strong> ·
            Type: <strong>${PP.escapeHtml(o.vehicle_type)}</strong> ·
            Prior approved: <strong>${info.repeat_count}</strong> ·
            Normalized key: <code>${PP.escapeHtml(info.plate_key)}</code>
          </div>
        </div>
      `;
      setStepState(5, "done", "Owner found");
    } else {
      const msgEn = info.message_en || "No vehicle found in the database for this number plate";
      const msgNe = info.message_ne || "यो नम्बर प्लेट डाटाबेसमा फेला परेन";
      s5.innerHTML = `
        <div class="not-found-banner">
          <div>
            <strong>${PP.escapeHtml(msgEn)}</strong>
            <div class="ne-sub">${PP.escapeHtml(msgNe)}</div>
            <div class="hint-line">Searched key: <code>${PP.escapeHtml(info.plate_key || plate)}</code> · No violation was created.</div>
          </div>
          <button type="button" class="btn btn-secondary btn-sm" id="edit-plate-retry-btn">
            Edit plate and retry
          </button>
        </div>
      `;
      const retryBtn = document.getElementById("edit-plate-retry-btn");
      if (retryBtn) {
        retryBtn.addEventListener("click", () => {
          const inp = document.getElementById("manual-plate-input");
          if (inp) {
            inp.focus();
            inp.select();
          }
          setStepState(6, "waiting", "Waiting");
          setStepState(7, "waiting", "Waiting");
        });
      }
      setStepState(4, "warn", "Try another plate");
      setStepState(5, "warn", "Not found");
      setStepState(6, "waiting", "Skipped");
      setStepState(7, "waiting", "Not saved");
      return;
    }
    setStepState(4, "done", "Plate set");
    await confirmAndSend(plate);
  } catch (err) {
    PP.toast(`Lookup error: ${err.message}`);
  }
}

async function confirmAndSend(plate) {
  if (!currentJob || !analysisData) return;
  const zoneCode = document.getElementById("cv-zone-select").value || "Z1";
  const zoneType = document.getElementById("cv-zone-type").value || "no_parking";

  setStepState(6, "active", "Sending...");
  try {
    const res = await PP.api("/api/video/confirm", {
      method: "POST",
      body: JSON.stringify({
        job_id: currentJob.job_id,
        plate,
        zone_code: zoneCode,
        zone_type: zoneType,
        photo_url: analysisData.evidence_photo_url || analysisData.detection_frame_url || null,
        note: `Check a Video pipeline (${analysisData.zone_note})`,
      }),
    });
    await sleep(300);

    // Step 6: Telegram or SMS preview card
    const sent = res.telegram_sent;
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    document.getElementById("s6-body").innerHTML = `
      <div class="sms-card">
        <div class="sms-card-head">
          <strong>${sent ? "Sent via Telegram Bot" : "SMS Preview (Demo Fallback)"}</strong>
          <span class="badge ${sent ? "badge-free" : "badge-no_parking"}">${PP.escapeHtml(res.telegram_status)}</span>
        </div>
        <div class="sms-lang-block">
          <small>नेपाली सन्देश</small>
          <p>${PP.escapeHtml(res.warning.ne)}</p>
        </div>
        <div class="sms-lang-block">
          <small>English message</small>
          <p>${PP.escapeHtml(res.warning.en)}</p>
        </div>
        <div style="font-size:0.76rem; color:var(--ink-muted); margin-top:6px;">
          Date: ${PP.escapeHtml(res.violation.created_at.slice(0, 10))} AD · ${PP.escapeHtml(res.date_bs.bs_en)} BS (${PP.escapeHtml(res.date_bs.bs_ne)}) ·
          Placeholder fine: <strong>NPR ${res.fine_npr}</strong> (demo only)
        </div>
      </div>
    `;
    setStepState(6, "done", sent ? "Telegram sent" : "SMS preview");

    // Step 7: Parking options + saved to Officer Dashboard
    await sleep(300);
    renderParkingOptions(res.parking_options || [], true, res.violation);
    setStepState(7, "done", `Saved #${res.violation.id}`);
    PP.toast(
      lang === "ne"
        ? `उल्लंघन #${res.violation.id} अधिकारी ड्यासबोर्डमा पठाइयो!`
        : `Violation #${res.violation.id} sent to Officer Dashboard!`
    );
  } catch (err) {
    setStepState(6, "warn", "Error");
    PP.toast(`Confirm failed: ${err.message}`);
  }
}

function renderParkingOptions(spots, saved, violation) {
  const s7 = document.getElementById("s7-body");
  const cards = (spots || [])
    .map(
      (s) => `
      <div class="mini-parking-card ${s.is_free ? "is-open" : "is-full"}">
        <div>
          <strong>${PP.escapeHtml(s.code)} · ${PP.escapeHtml(s.name)}</strong>
          <span>${PP.escapeHtml(s.address)} · ~${Math.round(s.distance_m || 0)}m</span>
        </div>
        <span class="badge ${s.is_free ? "badge-free" : "badge-full"}">
          ${s.is_free ? `${s.free_spots} free` : "FULL"}
        </span>
      </div>
    `
    )
    .join("");

  const savedBanner = saved && violation
    ? `<div class="saved-banner">
         <strong>✓ Saved to Officer Dashboard as #${violation.id}</strong> (with photo proof &amp; repeat count ${violation.current_repeat_count}).
         <a class="btn btn-primary btn-sm" href="officer.html">Open Officer Dashboard →</a>
       </div>`
    : "";

  s7.innerHTML = `<div class="mini-parking-grid">${cards || "<p class='step-desc'>No spots found.</p>"}</div>${savedBanner}`;
}

async function initCheckVideo() {
  try {
    const [zones, samplesData] = await Promise.all([
      PP.api("/api/zones"),
      PP.api("/api/video/samples"),
    ]);
    defaultPolygons = samplesData.default_polygons || {};
    const zSel = document.getElementById("cv-zone-select");
    zSel.innerHTML = zones
      .map((z) => `<option value="${PP.escapeHtml(z.code)}">${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)} (${z.zone_type})</option>`)
      .join("");
    zSel.addEventListener("change", () => {
      const found = zones.find((z) => z.code === zSel.value);
      if (found) {
        document.getElementById("cv-zone-type").value = found.zone_type;
        customPolygon = (defaultPolygons[found.zone_type] || []).map((p) => [...p]);
        drawPolygonCanvas();
      }
    });

    const sSel = document.getElementById("sample-video-select");
    if (samplesData.samples && samplesData.samples.length) {
      sSel.innerHTML = samplesData.samples
        .map((name) => `<option value="${PP.escapeHtml(name)}">${PP.escapeHtml(name)}</option>`)
        .join("");
    } else {
      sSel.innerHTML = `<option value="">No sample videos in data/videos/ yet</option>`;
      document.getElementById("load-sample-btn").disabled = true;
    }
  } catch (err) {
    console.error(err);
  }

  // File upload input + drag/drop
  const fileInput = document.getElementById("video-file-input");
  const drop = document.getElementById("upload-drop");
  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) {
      const fd = new FormData();
      fd.append("file", fileInput.files[0]);
      handleVideoUpload(fd, fileInput.files[0].name);
    }
  });
  drop.addEventListener("dragover", (e) => {
    e.preventDefault();
    drop.classList.add("drag-over");
  });
  drop.addEventListener("dragleave", () => drop.classList.remove("drag-over"));
  drop.addEventListener("drop", (e) => {
    e.preventDefault();
    drop.classList.remove("drag-over");
    const file = e.dataTransfer.files && e.dataTransfer.files[0];
    if (file) {
      const fd = new FormData();
      fd.append("file", file);
      handleVideoUpload(fd, file.name);
    }
  });

  // Load sample video
  document.getElementById("load-sample-btn").addEventListener("click", () => {
    const sample = document.getElementById("sample-video-select").value;
    if (!sample) return;
    const fd = new FormData();
    fd.append("sample_name", sample);
    handleVideoUpload(fd, sample);
  });

  // Optional zone polygon click editor
  const canvas = document.getElementById("zone-canvas");
  canvas.addEventListener("click", (e) => {
    if (!frameImg) return;
    const rect = canvas.getBoundingClientRect();
    const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
    const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
    customPolygon.push([Number(nx.toFixed(4)), Number(ny.toFixed(4))]);
    drawPolygonCanvas();
  });
  document.getElementById("poly-undo-btn").addEventListener("click", () => {
    customPolygon.pop();
    drawPolygonCanvas();
  });
  document.getElementById("poly-reset-btn").addEventListener("click", () => {
    const ztype = document.getElementById("cv-zone-type").value;
    customPolygon = (defaultPolygons[ztype] || []).map((p) => [...p]);
    drawPolygonCanvas();
  });
  document.getElementById("cv-zone-type").addEventListener("change", (e) => {
    customPolygon = (defaultPolygons[e.target.value] || []).map((p) => [...p]);
    drawPolygonCanvas();
  });

  // Run pipeline
  document.getElementById("run-analysis-btn").addEventListener("click", runPipeline);

  // Step 4 manual plate confirmation
  document.getElementById("lookup-plate-btn").addEventListener("click", () => {
    const plate = document.getElementById("manual-plate-input").value;
    renderOwnerPreview(plate);
  });
  document.getElementById("fill-demo-plate-btn").addEventListener("click", () => {
    document.getElementById("manual-plate-input").value = "बा १ प २३४५";
    renderOwnerPreview("बा १ प २३४५");
  });
}

document.addEventListener("DOMContentLoaded", initCheckVideo);
