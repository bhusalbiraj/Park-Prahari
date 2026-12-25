// Check a Video — animated 7-step pipeline UI (full frame as no-parking zone).

let currentJob = null;
let analysisData = null;
let currentZoneCode = "Z1";
let currentPlateMeta = {
  raw_ocr_text: "",
  normalized_plate: "",
  confidence: 0,
  locator_method: "contour",
  script: "en",
};
let currentAnalysisId = null;

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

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

function setProgress(pct, text) {
  const wrap = document.getElementById("scan-progress-wrap");
  const bar = document.getElementById("scan-progress-bar");
  const label = document.getElementById("scan-progress-text");
  const pctEl = document.getElementById("scan-progress-pct");
  const clamped = Math.max(0, Math.min(100, Math.round(Number(pct || 0))));
  if (wrap) wrap.style.display = "block";
  if (bar) bar.style.width = `${clamped}%`;
  if (label && text != null) {
    if (clamped > 0 && clamped < 100 && !String(text).toLowerCase().startsWith("error") && !String(text).toLowerCase().startsWith("cancel")) {
      label.innerHTML = PP.bayLoaderHtml(String(text));
    } else {
      label.textContent = text;
    }
  }
  if (pctEl) pctEl.textContent = `${clamped}%`;
}

function renderPlateMetaCard(meta) {
  const wrap = document.getElementById("s4-plate-meta");
  if (!wrap) return;
  const confPct = Math.round(Math.max(0, Math.min(1, Number(meta.confidence || 0))) * 100);
  const confClass = confPct >= 80 ? "is-high" : confPct >= 50 ? "is-mid" : "is-low";
  const methodLabel =
    meta.locator_method === "detector"
      ? "Detector"
      : meta.locator_method === "model"
      ? "Model"
      : meta.locator_method === "text_region"
      ? "Text region"
      : meta.locator_method === "manual"
      ? "Manual"
      : "Contour";

  wrap.innerHTML = `
    <div class="plate-meta-item">
      <small>Raw text</small>
      <strong>${meta.raw_ocr_text ? PP.escapeHtml(meta.raw_ocr_text) : "—"}</strong>
    </div>
    <div class="plate-meta-item">
      <small>Final plate</small>
      <code>${meta.normalized_plate ? PP.escapeHtml(meta.normalized_plate) : "—"}</code>
    </div>
    <div class="plate-meta-item">
      <small>Confidence</small>
      <div class="conf-meter">
        <div class="conf-bar"><span class="${confClass}" style="width:${confPct}%"></span></div>
        <strong>${confPct}%</strong>
      </div>
    </div>
    <div class="plate-meta-item">
      <small>Method</small>
      <span>${PP.escapeHtml(methodLabel)}</span>
    </div>
  `;
}

function renderFuzzyBox(fuzzy) {
  const box = document.getElementById("s4-fuzzy-box");
  if (!box) return;
  if (!fuzzy) {
    box.innerHTML = "";
    return;
  }

  if (fuzzy.status === "auto_match" && fuzzy.matched_owner) {
    box.innerHTML = `
      <div class="fuzzy-card is-auto">
        <div>
          <strong>Matched (${Math.round(fuzzy.score)}%)</strong>
          <p>${PP.escapeHtml(fuzzy.suggested_plate)} — ${PP.escapeHtml(PP.cleanLabel(fuzzy.matched_owner.full_name))}</p>
        </div>
      </div>
    `;
    return;
  }

  if (fuzzy.status === "confirm" && fuzzy.suggested_plate) {
    box.innerHTML = `
      <div class="fuzzy-card is-confirm">
        <div>
          <strong>Did you mean ${PP.escapeHtml(fuzzy.suggested_plate.toUpperCase())}?</strong>
          <p>${Math.round(fuzzy.score)}% match — confirm or edit before creating a record.</p>
        </div>
        <div style="display:flex; gap:6px; flex-wrap:wrap;">
          <button type="button" class="btn btn-primary btn-sm" id="fuzzy-confirm-btn">Confirm</button>
          <button type="button" class="btn btn-secondary btn-sm" id="fuzzy-edit-btn">Edit</button>
        </div>
      </div>
    `;
    document.getElementById("fuzzy-confirm-btn").addEventListener("click", () => {
      const input = document.getElementById("manual-plate-input");
      input.value = fuzzy.suggested_plate;
      renderOwnerPreview(fuzzy.suggested_plate, { matchConfirmed: true, manualOverride: false });
    });
    document.getElementById("fuzzy-edit-btn").addEventListener("click", () => {
      const input = document.getElementById("manual-plate-input");
      input.focus();
      input.select();
    });
    return;
  }

  box.innerHTML = `
    <div class="fuzzy-card is-none">
      <div>
        <strong>No vehicle found in the database for this number plate</strong>
        <p class="fuzzy-ne">यो नम्बर प्लेट डाटाबेसमा फेला परेन</p>
      </div>
    </div>
  `;
}

function renderOwnerCard(owner, fuzzy, repeatCount) {
  const s5 = document.getElementById("s5-body");
  if (!s5) return;
  if (owner) {
    s5.innerHTML = `
      <div class="owner-mini-card">
        <div style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
          <strong>${PP.escapeHtml(PP.cleanLabel(owner.full_name))}</strong>
          <span class="plate-chip">${PP.escapeHtml(owner.plate)}</span>
          ${owner.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(owner.plate_ne)}</span>` : ""}
        </div>
        <div style="font-size:0.84rem; color:var(--ink-soft); margin-top:6px;">
          Phone: <strong>${PP.escapeHtml(owner.phone)}</strong> ·
          Type: <strong>${PP.escapeHtml(owner.vehicle_type || "—")}</strong> ·
          Prior approved: <strong>${Number(repeatCount || 0)}</strong>
        </div>
      </div>
    `;
    return;
  }
  const msgEn = (fuzzy && fuzzy.message_en) || "No vehicle found in the database for this number plate";
  const msgNe = (fuzzy && fuzzy.message_ne) || "यो नम्बर प्लेट डाटाबेसमा फेला परेन";
  s5.innerHTML = `
    <div class="not-found-banner">
      <div>
        <strong>${PP.escapeHtml(msgEn)}</strong>
        <div class="ne-sub">${PP.escapeHtml(msgNe)}</div>
      </div>
      <button type="button" class="btn btn-secondary btn-sm" id="edit-plate-retry-btn">Edit plate</button>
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
    });
  }
}

function renderMessagePreviewCard(warning, opts = {}) {
  const s6 = document.getElementById("s6-body");
  if (!s6) return;
  if (!warning) {
    s6.innerHTML = `<p class="step-desc">Polite Nepali and English warning asking the driver to move within 5 minutes.</p>`;
    return;
  }
  const title = opts.sent ? "Sent via Telegram" : opts.isPreview ? "Message preview" : "SMS preview";
  const badgeText = opts.statusText || (opts.isPreview ? "Ready" : "Preview");
  const badgeClass = opts.sent ? "badge-free" : "badge-info";
  const dateLine = opts.dateLine
    ? `<div style="font-size:0.76rem; color:var(--ink-muted); margin-top:6px;">${PP.escapeHtml(opts.dateLine)}</div>`
    : "";

  s6.innerHTML = `
    <div class="sms-card">
      <div class="sms-card-head">
        <strong>${PP.escapeHtml(title)}</strong>
        <span class="badge ${badgeClass}">${PP.escapeHtml(badgeText)}</span>
      </div>
      <div class="sms-lang-block">
        <small>नेपाली सन्देश</small>
        <p style="white-space:pre-line;">${PP.escapeHtml(PP.cleanLabel(warning.ne || ""))}</p>
      </div>
      <div class="sms-lang-block" style="margin-bottom:0;">
        <small>English message</small>
        <p style="white-space:pre-line;">${PP.escapeHtml(PP.cleanLabel(warning.en || ""))}</p>
      </div>
      ${dateLine}
    </div>
  `;
}

function renderParkingOptions(spots, saved, violation) {
  const s7 = document.getElementById("s7-body");
  if (!s7) return;
  const cards = (spots || [])
    .map(
      (s) => `
      <div class="mini-parking-card ${s.is_free ? "is-open" : "is-full"}">
        <div>
          <strong>${PP.escapeHtml(PP.cleanLabel(s.name))}</strong>
          <span>${PP.escapeHtml(s.area || s.address)} · ${Math.round(s.distance_m || 0)}m</span>
        </div>
        <span class="badge ${s.is_free ? "badge-free" : "badge-full"}">
          ${s.is_free ? `${s.free_spots} open` : "Full"}
        </span>
      </div>
    `
    )
    .join("");

  const savedBanner =
    saved && violation
      ? `<div class="saved-banner">
           <strong>Saved to Officer Dashboard as #${violation.id}</strong>
           <a class="btn btn-primary btn-sm" href="officer.html">Open Officer Dashboard →</a>
         </div>`
      : "";

  s7.innerHTML = `<div class="mini-parking-grid">${cards || "<p class='step-desc'>No nearby spots found.</p>"}</div>${savedBanner}`;
}

async function handleVideoUpload(file) {
  if (!file) return;
  const label = document.getElementById("upload-label");
  const metaEl = document.getElementById("upload-meta");
  const runBtn = document.getElementById("run-analysis-btn");

  label.textContent = file.name;
  label.title = file.name;
  metaEl.textContent = "Uploading...";
  runBtn.disabled = true;
  setStepState(1, "active", "Uploading...");

  const fd = new FormData();
  fd.append("file", file);

  try {
    const res = await fetch("/api/video/upload", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    currentJob = data;

    label.textContent = data.filename;
    label.title = data.filename;
    metaEl.textContent = `${data.metadata.width}×${data.metadata.height} · ${data.metadata.duration_sec}s`;
    document.getElementById("s1-desc").textContent =
      `Loaded "${data.filename}" (${data.metadata.width}×${data.metadata.height}, ${data.metadata.duration_sec}s).`;
    setStepState(1, "done", "Done");
    runBtn.disabled = false;
  } catch (err) {
    setStepState(1, "warn", "Error");
    metaEl.textContent = `Upload failed: ${err.message}`;
    PP.toast(err.message);
  }
}

async function runPipeline() {
  if (!currentJob) return;
  const runBtn = document.getElementById("run-analysis-btn");
  const cancelBtn = document.getElementById("cancel-analysis-btn");

  runBtn.disabled = true;
  runBtn.textContent = "Running...";
  cancelBtn.style.display = "inline-flex";
  cancelBtn.disabled = false;
  cancelBtn.textContent = "Cancel";

  setStepState(2, "active", "Scanning...");
  setStepState(3, "waiting", "Waiting");
  setStepState(4, "waiting", "Waiting");
  setStepState(5, "waiting", "Waiting");
  setStepState(6, "waiting", "Waiting");
  setStepState(7, "waiting", "Waiting");

  const startMs = Date.now();
  setProgress(3, "Starting scan...");

  try {
    const startResp = await fetch("/api/video/analyze-start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        job_id: currentJob.job_id,
        zone_code: currentZoneCode,
      }),
    });
    if (!startResp.ok) {
      const err = await startResp.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${startResp.status}`);
    }
    const startData = await startResp.json();
    currentAnalysisId = startData.analysis_id;

    let res = null;
    while (true) {
      await sleep(600);
      const stResp = await fetch(`/api/video/analyze-status/${encodeURIComponent(currentAnalysisId)}`);
      if (!stResp.ok) {
        const err = await stResp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${stResp.status}`);
      }
      const st = await stResp.json();
      const sec = Math.floor((Date.now() - startMs) / 1000);
      setProgress(st.percent || 5, `${st.message || "Scanning..."} · ${sec}s`);

      if (st.phase === "ocr") setStepState(4, "active", st.message || "Reading plate...");
      else if (st.phase === "locating") setStepState(4, "active", st.message || "Finding plate...");
      else if (st.phase === "scanning") setStepState(2, "active", st.message || "Scanning...");

      if (st.status === "done") {
        res = st.result;
        break;
      }
      if (st.status === "cancelled") {
        setStepState(2, "warn", "Cancelled");
        setProgress(st.percent || 0, `Cancelled after ${sec}s.`);
        PP.toast("Scan cancelled.");
        return;
      }
      if (st.status === "error") {
        throw new Error(st.error || st.message || "Scan failed");
      }
    }

    if (!res) throw new Error("No result returned");
    const elapsed = Math.max(1, Math.round((Date.now() - startMs) / 1000));
    setProgress(100, `Done in ${elapsed}s.`);
    analysisData = res;

    // Step 2: Vehicles detected + annotated frame with boxes
    await sleep(220);
    const countsTxt = Object.entries(res.vehicle_type_counts || {})
      .map(([k, v]) => `${k}: ${v}`)
      .join(" · ");
    document.getElementById("s2-desc").innerHTML = res.detector_error
      ? `<span style="color:var(--crimson);">${PP.escapeHtml(res.detector_error)}</span>`
      : `Scanned <strong>${res.sampled_frames} frames</strong>. Key frame at ${res.detection_frame_time}s found <strong>${res.vehicle_count_in_key_frame}</strong> vehicle(s).${countsTxt ? ` ${PP.escapeHtml(countsTxt)}` : ""}`;
    const s2Media = document.getElementById("s2-media");
    if (res.detection_frame_url) {
      s2Media.style.display = "block";
      s2Media.innerHTML = `<img src="${PP.escapeHtml(res.detection_frame_url)}" alt="Detected vehicles frame" class="pipeline-img" />`;
    }
    setStepState(2, res.detector_error ? "warn" : "done", res.detector_error ? "Error" : "Done");

    // Step 3: Vehicle in no-parking zone
    await sleep(240);
    document.getElementById("s3-desc").innerHTML =
      `${PP.escapeHtml(res.zone_note)} <span class="badge badge-no_parking" style="margin-left:6px;">${PP.zoneLabel("no_parking")}</span>`;
    setStepState(
      3,
      res.vehicle_in_zone ? "done" : "warn",
      res.vehicle_in_zone ? `${res.offender_dwell_sec}s in frame` : "Check"
    );

    // Step 4: Plate read
    await sleep(240);
    document.getElementById("s4-interactive").style.display = "block";
    document.getElementById("s4-crop-wrap").innerHTML = res.plate_crop_url
      ? `<img src="${PP.escapeHtml(res.plate_crop_url)}" alt="Cropped plate" class="plate-crop-img" />`
      : `<div class="plate-crop-empty">No plate crop</div>`;

    currentPlateMeta = {
      raw_ocr_text: res.raw_ocr_text || res.ocr_raw_text || "",
      normalized_plate: res.ocr_plate || "",
      confidence: res.plate_confidence || res.ocr_confidence || 0,
      locator_method: res.locator_method || "contour",
      script: res.ocr_script || "en",
    };
    renderPlateMetaCard(currentPlateMeta);
    renderFuzzyBox(res.fuzzy_match);

    const input = document.getElementById("manual-plate-input");
    input.value = res.ocr_plate || "";

    const hint = document.getElementById("s4-hint");
    if (res.fuzzy_match && res.fuzzy_match.status === "auto_match" && res.ocr_confident) {
      setStepState(4, "done", "Matched");
      hint.textContent = "Review the plate and click Confirm plate & send alert to save.";
    } else if (res.fuzzy_match && res.fuzzy_match.status === "confirm") {
      setStepState(4, "warn", "Confirm");
      hint.textContent = "Uncertain match — confirm the suggestion or edit the plate above.";
    } else {
      setStepState(4, "warn", "Check plate");
      hint.textContent = "Type the number plate above to look up the owner and send the warning.";
    }

    // Step 5: Owner preview
    await sleep(200);
    if (res.owner) {
      renderOwnerCard(res.owner, res.fuzzy_match, res.repeat_count);
      setStepState(5, "done", "Found");
    } else {
      renderOwnerCard(null, res.fuzzy_match, res.repeat_count);
      setStepState(5, "warn", "Confirm plate");
    }

    // Step 6: Message preview (always shown with 5-minute wording, plate, location, nearest parking)
    await sleep(200);
    renderMessagePreviewCard(res.warning_preview, { isPreview: true, statusText: "Preview" });
    setStepState(6, "done", "Preview");

    // Step 7: Nearby parking options
    await sleep(200);
    renderParkingOptions(res.parking_options || [], false);
    setStepState(7, "done", "Ready");
  } catch (err) {
    setStepState(2, "warn", "Error");
    setProgress(0, `Error: ${err.message}`);
    PP.toast(err.message);
  } finally {
    currentAnalysisId = null;
    cancelBtn.style.display = "none";
    cancelBtn.disabled = false;
    runBtn.disabled = false;
    runBtn.textContent = "Run";
  }
}

async function renderOwnerPreview(plateText, opts = { matchConfirmed: true, manualOverride: true }) {
  const plate = (plateText || "").trim();
  if (!plate) {
    PP.toast("Enter a number plate first.");
    return;
  }
  try {
    const fuzzy = await PP.api(`/api/owners/match?plate=${encodeURIComponent(plate)}`);
    renderFuzzyBox(fuzzy);
    if (fuzzy.status === "confirm" && !opts.matchConfirmed) {
      setStepState(5, "warn", "Confirm");
      return;
    }

    const usePlate = opts.matchConfirmed && fuzzy.suggested_plate ? fuzzy.suggested_plate : plate;
    const owner = fuzzy.matched_owner;

    if (owner && (fuzzy.status === "auto_match" || opts.matchConfirmed)) {
      renderOwnerCard(owner, fuzzy, fuzzy.repeat_count);
      setStepState(4, "done", "Confirmed");
      setStepState(5, "done", "Found");
      await confirmAndSend(usePlate, opts);
    } else {
      renderOwnerCard(null, fuzzy, fuzzy.repeat_count);
      setStepState(5, "warn", "Not found");
    }
  } catch (err) {
    PP.toast(err.message);
  }
}

async function confirmAndSend(plate, opts = { matchConfirmed: true, manualOverride: true }) {
  if (!currentJob || !analysisData) return;
  setStepState(6, "active", "Sending...");
  try {
    const res = await PP.api("/api/video/confirm", {
      method: "POST",
      body: JSON.stringify({
        job_id: currentJob.job_id,
        plate,
        zone_code: currentZoneCode,
        zone_type: "no_parking",
        photo_url: analysisData.evidence_photo_url || analysisData.detection_frame_url || null,
        note: "Added from Check a Video",
        ocr_confidence: currentPlateMeta.confidence || 0,
        match_confirmed: Boolean(opts.matchConfirmed),
        manual_override: Boolean(opts.manualOverride),
      }),
    });

    const dateLine = `${res.violation.created_at.slice(0, 10)} AD · ${res.date_bs.bs_en} BS · NPR ${res.fine_npr}`;
    renderMessagePreviewCard(res.warning, {
      sent: Boolean(res.telegram_sent),
      statusText: res.telegram_sent ? "Sent" : "SMS preview",
      dateLine,
    });
    setStepState(6, "done", res.telegram_sent ? "Sent" : "SMS preview");

    renderParkingOptions(res.parking_options || [], true, res.violation);
    setStepState(7, "done", `Saved #${res.violation.id}`);
    PP.toast(`Saved to Officer Dashboard (#${res.violation.id}).`);
  } catch (err) {
    setStepState(6, "warn", "Blocked");
    PP.toast(err.message);
  }
}

async function initCheckVideo() {
  try {
    const zones = await PP.api("/api/zones");
    if (zones && zones.length) {
      currentZoneCode = zones[0].code;
    }
  } catch {}

  const fileInput = document.getElementById("video-file-input");
  const drop = document.getElementById("upload-drop");
  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) {
      handleVideoUpload(fileInput.files[0]);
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
    if (file) handleVideoUpload(file);
  });

  document.getElementById("run-analysis-btn").addEventListener("click", runPipeline);

  const cancelBtn = document.getElementById("cancel-analysis-btn");
  cancelBtn.addEventListener("click", async () => {
    if (!currentAnalysisId) return;
    cancelBtn.disabled = true;
    cancelBtn.textContent = "Cancelling...";
    try {
      await fetch(`/api/video/analyze-cancel/${encodeURIComponent(currentAnalysisId)}`, { method: "POST" });
    } catch {}
  });

  document.getElementById("lookup-plate-btn").addEventListener("click", () => {
    const plate = document.getElementById("manual-plate-input").value;
    renderOwnerPreview(plate, { matchConfirmed: true, manualOverride: true });
  });
}

document.addEventListener("DOMContentLoaded", initCheckVideo);
