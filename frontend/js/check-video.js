// Simplified Check a Video page: upload, Run, progress bar + Cancel, and results.

let currentJob = null;
let analysisData = null;
let currentZoneCode = "Z1";
let currentPlateMeta = {
  raw_ocr_text: "",
  normalized_plate: "",
  confidence: 0,
  locator_method: "contour",
};
let currentAnalysisId = null;

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function setProgress(pct, text) {
  const wrap = document.getElementById("scan-progress-wrap");
  const bar = document.getElementById("scan-progress-bar");
  const label = document.getElementById("scan-progress-text");
  const pctEl = document.getElementById("scan-progress-pct");
  const clamped = Math.max(0, Math.min(100, Math.round(Number(pct || 0))));
  if (wrap) wrap.style.display = "block";
  if (bar) bar.style.width = `${clamped}%`;
  if (label && text != null) label.textContent = text;
  if (pctEl) pctEl.textContent = `${clamped}%`;
}

function renderMatchBox(fuzzy) {
  const box = document.getElementById("res-match-box");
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
          <p>${Math.round(fuzzy.score)}% match</p>
        </div>
        <div style="display:flex; gap:6px;">
          <button type="button" class="btn btn-primary btn-sm" id="fuzzy-confirm-btn">Confirm</button>
          <button type="button" class="btn btn-secondary btn-sm" id="fuzzy-edit-btn">Edit</button>
        </div>
      </div>
    `;
    document.getElementById("fuzzy-confirm-btn").addEventListener("click", () => {
      const input = document.getElementById("manual-plate-input");
      input.value = fuzzy.suggested_plate;
      confirmPlate(fuzzy.suggested_plate, { matchConfirmed: true, manualOverride: false });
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

function renderParkingOptions(spots) {
  const wrap = document.getElementById("res-parking-body");
  if (!wrap) return;
  const list = spots || [];
  if (!list.length) {
    wrap.innerHTML = `<p class="plain-count">No nearby parking spots found.</p>`;
    return;
  }
  wrap.innerHTML = list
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
}

function renderOwnerCard(owner, fuzzy, repeatCount) {
  const wrap = document.getElementById("res-owner-body");
  if (!wrap) return;
  if (owner) {
    wrap.className = "";
    wrap.innerHTML = `
      <div><strong>${PP.escapeHtml(PP.cleanLabel(owner.full_name))}</strong></div>
      <div style="font-size:0.86rem; color:var(--ink-soft); margin-top:4px;">
        <span class="plate-chip" style="font-size:0.8rem;">${PP.escapeHtml(owner.plate)}</span>
        ${owner.plate_ne ? `<span class="plate-chip ne" style="font-size:0.8rem; margin-left:4px;">${PP.escapeHtml(owner.plate_ne)}</span>` : ""}
      </div>
      <div style="font-size:0.84rem; color:var(--ink-soft); margin-top:8px;">
        Phone: ${PP.escapeHtml(owner.phone)}<br/>
        Vehicle: ${PP.escapeHtml(owner.vehicle_type || "—")}<br/>
        Prior approved: ${Number(repeatCount || 0)}
      </div>
    `;
    return;
  }
  const notFoundEn = (fuzzy && fuzzy.message_en) || "No vehicle found in the database for this number plate";
  const notFoundNe = (fuzzy && fuzzy.message_ne) || "यो नम्बर प्लेट डाटाबेसमा फेला परेन";
  wrap.className = "plain-callout";
  wrap.innerHTML = `<strong>${PP.escapeHtml(notFoundEn)}</strong><div class="fuzzy-ne" style="margin-top:4px;">${PP.escapeHtml(notFoundNe)}</div>`;
}

function renderWarningPreview(warning, statusText) {
  const body = document.getElementById("res-message-body");
  const statusEl = document.getElementById("res-msg-status");
  if (statusEl) statusEl.textContent = statusText || "";
  if (!body) return;
  if (!warning) {
    body.className = "plain-callout";
    body.textContent = "Confirm the plate to preview the warning message.";
    return;
  }
  body.className = "";
  body.innerHTML = `
    <div class="sms-lang-block">
      <small>नेपाली</small>
      <p>${PP.escapeHtml(PP.cleanLabel(warning.ne || ""))}</p>
    </div>
    <div class="sms-lang-block" style="margin-bottom:0;">
      <small>English</small>
      <p>${PP.escapeHtml(PP.cleanLabel(warning.en || ""))}</p>
    </div>
  `;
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
    runBtn.disabled = false;
  } catch (err) {
    metaEl.textContent = `Upload failed: ${err.message}`;
    PP.toast(err.message);
  }
}

async function runScan() {
  if (!currentJob) return;
  const runBtn = document.getElementById("run-analysis-btn");
  const cancelBtn = document.getElementById("cancel-analysis-btn");
  const resultsEl = document.getElementById("cv-results");

  runBtn.disabled = true;
  runBtn.textContent = "Running...";
  cancelBtn.style.display = "inline-flex";
  cancelBtn.disabled = false;
  cancelBtn.textContent = "Cancel";
  resultsEl.style.display = "none";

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

      if (st.status === "done") {
        res = st.result;
        break;
      }
      if (st.status === "cancelled") {
        setProgress(st.percent || 0, `Cancelled after ${sec}s.`);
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

    resultsEl.style.display = "grid";

    const cropWrap = document.getElementById("res-crop-wrap");
    cropWrap.innerHTML = res.plate_crop_url
      ? `<img src="${PP.escapeHtml(res.plate_crop_url)}" alt="Plate crop" class="plate-crop-img" />`
      : `<div class="plate-crop-empty">No plate crop</div>`;

    const rawText = res.raw_ocr_text || res.ocr_raw_text || "";
    const finalPlate = res.ocr_plate || "";
    const conf = Number(res.plate_confidence || res.ocr_confidence || 0);
    currentPlateMeta = {
      raw_ocr_text: rawText,
      normalized_plate: finalPlate,
      confidence: conf,
      locator_method: res.locator_method || "contour",
    };

    document.getElementById("res-raw-text").textContent = rawText || "—";
    document.getElementById("res-final-plate").textContent = finalPlate || "—";
    document.getElementById("res-conf-label").textContent = conf > 0 ? `${Math.round(conf * 100)}% confidence` : "";
    document.getElementById("manual-plate-input").value = finalPlate;

    renderMatchBox(res.fuzzy_match);
    renderOwnerCard(res.owner, res.fuzzy_match, res.repeat_count);
    renderWarningPreview(res.warning_preview, "Preview");
    renderParkingOptions(res.parking_options || []);

    const linkEl = document.getElementById("res-officer-link");
    if (linkEl) linkEl.style.display = "none";
  } catch (err) {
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

async function confirmPlate(plateText, opts = { matchConfirmed: true, manualOverride: true }) {
  const plate = (plateText || "").trim();
  if (!plate || !currentJob || !analysisData) {
    PP.toast("Enter a number plate first.");
    return;
  }

  try {
    const fuzzy = await PP.api(`/api/owners/match?plate=${encodeURIComponent(plate)}`);
    renderMatchBox(fuzzy);
    document.getElementById("res-final-plate").textContent = fuzzy.suggested_plate || plate;

    if (!fuzzy.matched_owner || (fuzzy.status === "confirm" && !opts.matchConfirmed)) {
      renderOwnerCard(null, fuzzy, fuzzy.repeat_count);
      renderWarningPreview(null, "");
      return;
    }

    const usePlate = opts.matchConfirmed && fuzzy.suggested_plate ? fuzzy.suggested_plate : plate;
    renderOwnerCard(fuzzy.matched_owner, fuzzy, fuzzy.repeat_count);

    const res = await PP.api("/api/video/confirm", {
      method: "POST",
      body: JSON.stringify({
        job_id: currentJob.job_id,
        plate: usePlate,
        zone_code: currentZoneCode,
        zone_type: "no_parking",
        photo_url: analysisData.evidence_photo_url || analysisData.detection_frame_url || null,
        note: "Added from Check a Video",
        ocr_confidence: currentPlateMeta.confidence || 0,
        match_confirmed: Boolean(opts.matchConfirmed),
        manual_override: Boolean(opts.manualOverride),
      }),
    });

    renderWarningPreview(res.warning, res.telegram_sent ? "Sent via Telegram" : "SMS preview");
    renderParkingOptions(res.parking_options || []);

    const linkEl = document.getElementById("res-officer-link");
    if (linkEl) linkEl.style.display = "inline";
    PP.toast(`Saved to Officer Dashboard (#${res.violation.id}).`);
  } catch (err) {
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

  document.getElementById("run-analysis-btn").addEventListener("click", runScan);

  const cancelBtn = document.getElementById("cancel-analysis-btn");
  cancelBtn.addEventListener("click", async () => {
    if (!currentAnalysisId) return;
    cancelBtn.disabled = true;
    cancelBtn.textContent = "Cancelling...";
    try {
      await fetch(`/api/video/analyze-cancel/${encodeURIComponent(currentAnalysisId)}`, { method: "POST" });
    } catch {}
  });

  document.getElementById("confirm-plate-btn").addEventListener("click", () => {
    const plate = document.getElementById("manual-plate-input").value;
    confirmPlate(plate, { matchConfirmed: true, manualOverride: true });
  });
}

document.addEventListener("DOMContentLoaded", initCheckVideo);
