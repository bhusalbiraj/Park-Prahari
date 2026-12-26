// Check a Video - step-by-step pipeline UI (full frame is checked as no-parking)

const DEFAULT_ZONE_CODE = "Z1";
const DEFAULT_SAMPLE_FPS = 2;
const DEFAULT_MIN_SECONDS = 2;

let currentJob = null;
let analysisData = null;
let plateBoxSelector = null;
let currentPlateMeta = {
  raw_ocr_text: "",
  normalized_plate: "",
  confidence: 0,
  locator_method: "contour",
  script: "en",
  crop_url: "",
};
let currentFuzzy = null;
let lastLockedBox = null;
let currentAnalysisId = null;

async function pollModelsStatus() {
  const bar = document.getElementById("models-status-bar");
  if (!bar) return;
  try {
    const s = await PP.api("/api/video/models-status");
    const y = s.yolo && s.yolo.ready ? "YOLO ready" : "YOLO loading";
    const pd = s.plate_detector && s.plate_detector.loaded
      ? "Plate detector ready"
      : (s.plate_detector && s.plate_detector.error ? "Plate fallback" : "Plate detector loading");
    const oc = s.ocr && s.ocr.loaded
      ? "OCR ready"
      : (s.ocr && !s.ocr.available ? "OCR unavailable" : "OCR loading");
    bar.textContent = s.all_ready
      ? "Models ready."
      : `${y} · ${pd} · ${oc} (${s.elapsed_sec || 0}s)`;
    if (!s.preload_done) {
      setTimeout(pollModelsStatus, 2500);
    }
  } catch {
    bar.textContent = "Model status unavailable.";
  }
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

function sleep(ms) {
  return new Promise((r) => setTimeout(r, ms));
}

function renderPlateMetaCard(meta) {
  const wrap = document.getElementById("s4-plate-meta");
  if (!wrap) return;
  const hasScore = meta.confidence !== null && meta.confidence !== undefined && meta.box_source !== "manual" && !Number.isNaN(Number(meta.confidence));
  const confPct = hasScore ? Math.round(Math.max(0, Math.min(1, Number(meta.confidence))) * 1000) / 10 : 0;
  const confPctDisplay = hasScore ? `${confPct % 1 === 0 ? confPct.toFixed(0) : confPct.toFixed(1)}%` : "n/a";
  const confClass = confPct >= 80 ? "is-high" : confPct >= 50 ? "is-mid" : "is-low";
  const methodLabel =
    meta.locator_method === "saved"
      ? (meta.box_source === "manual" ? "saved (manual box)" : "saved (detector)")
      : meta.locator_method === "detector"
      ? "detector (ONNX)"
      : meta.locator_method === "model"
      ? "model (plate.pt)"
      : meta.locator_method === "text_region"
      ? "text regions (EasyOCR)"
      : meta.locator_method === "manual"
      ? "manual / locked box"
      : "contour fallback";
  const methodClass =
    meta.locator_method === "detector" || meta.locator_method === "model"
      ? "badge-free"
      : meta.locator_method === "manual" || meta.locator_method === "text_region" || meta.locator_method === "saved"
      ? "badge-info"
      : "badge-no_parking";
  const scriptLabel =
    meta.script === "ne"
      ? "नेपाली (Devanagari)"
      : meta.script === "mixed"
      ? "Mixed script"
      : "English (Latin)";

  const confHtml = hasScore
    ? `<div class="conf-meter">
        <div class="conf-bar"><span class="${confClass}" style="width:${confPct}%"></span></div>
        <strong>${confPctDisplay}</strong>
      </div>`
    : `<strong>n/a</strong>`;

  wrap.innerHTML = `
    <div class="plate-meta-item">
      <small>Raw OCR text</small>
      <strong>${meta.raw_ocr_text ? PP.escapeHtml(meta.raw_ocr_text) : "—"}</strong>
      <span style="font-size:0.7rem; color:var(--ink-muted);">${PP.escapeHtml(scriptLabel)}</span>
    </div>
    <div class="plate-meta-item">
      <small>Normalised plate</small>
      <code>${meta.normalized_plate ? PP.escapeHtml(meta.normalized_plate) : "—"}</code>
    </div>
    <div class="plate-meta-item">
      <small>Confidence</small>
      ${confHtml}
    </div>
    <div class="plate-meta-item">
      <small>Method</small>
      <span class="badge ${methodClass}">${PP.escapeHtml(methodLabel)}</span>
    </div>
  `;
}

function renderFuzzyBox(fuzzy) {
  currentFuzzy = fuzzy || null;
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
          <strong>Match found (${Math.round(fuzzy.score)}%)</strong>
          <p>${PP.escapeHtml(fuzzy.suggested_plate)} — ${PP.escapeHtml(fuzzy.matched_owner.full_name)}</p>
        </div>
        <span class="badge badge-free">Matched</span>
      </div>
    `;
    return;
  }

  if (fuzzy.status === "confirm" && fuzzy.suggested_plate) {
    box.innerHTML = `
      <div class="fuzzy-card is-confirm">
        <div>
          <strong>Did you mean ${PP.escapeHtml(fuzzy.suggested_plate.toUpperCase())}?</strong>
          <p>Similarity: <strong>${Math.round(fuzzy.score)}%</strong>. Confirm before creating a record.</p>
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
        <p style="font-size:0.76rem; opacity:0.85;">Best score: ${Math.round(fuzzy.score || 0)}%. Edit the plate below or draw a box on the frame.</p>
      </div>
    </div>
  `;
}

async function handleVideoUpload(formData, labelText) {
  const note = document.getElementById("cv-status-note");
  const runBtn = document.getElementById("run-analysis-btn");
  note.textContent = "Uploading video...";
  setStepState(1, "active", "Uploading...");
  try {
    const res = await fetch("/api/video/upload", { method: "POST", body: formData });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    currentJob = data;

    const uploadLabel = document.getElementById("upload-label");
    const displayFile = labelText || data.filename;
    uploadLabel.textContent = displayFile;
    uploadLabel.title = displayFile;

    const s1Desc = document.getElementById("s1-desc");
    s1Desc.textContent = `Loaded "${displayFile}" (${data.metadata.width}×${data.metadata.height}, ~${data.metadata.duration_sec}s).`;
    s1Desc.title = displayFile;
    setStepState(1, "done", "Done");

    runBtn.disabled = false;
    runBtn.textContent = "Run";
    note.textContent = "Ready. Click Run to analyze the full frame.";
    PP.toast("Video uploaded.");
  } catch (err) {
    setStepState(1, "warn", "Error");
    note.textContent = err.message;
    PP.toast(`Upload failed: ${err.message}`);
  }
}

async function runPipeline(lockOpts = null) {
  if (!currentJob) return;
  const runBtn = document.getElementById("run-analysis-btn");
  const cancelBtn = document.getElementById("cancel-analysis-btn");
  const progWrap = document.getElementById("scan-progress-wrap");
  const progBar = document.getElementById("scan-progress-bar");
  const progText = document.getElementById("scan-progress-text");

  runBtn.disabled = true;
  runBtn.textContent = "Running...";
  if (cancelBtn) {
    cancelBtn.style.display = "inline-flex";
    cancelBtn.disabled = false;
  }
  setStepState(2, "active", "Scanning...");
  setStepState(3, "waiting", "Waiting");
  setStepState(4, "waiting", "Waiting");
  setStepState(5, "waiting", "Waiting");
  setStepState(6, "waiting", "Waiting");
  setStepState(7, "waiting", "Waiting");

  const startMs = Date.now();
  if (progWrap) progWrap.style.display = "block";
  if (progBar) progBar.style.width = "4%";
  if (progText) progText.textContent = "Starting...";

  try {
    const payload = {
      job_id: currentJob.job_id,
      zone_code: DEFAULT_ZONE_CODE,
      sample_fps: DEFAULT_SAMPLE_FPS,
      full_video: false,
      min_seconds: DEFAULT_MIN_SECONDS,
      debug: false,
    };
    if (lockOpts && lockOpts.rel_box) {
      payload.locked_track_id = lockOpts.track_id || null;
      payload.locked_rel_box = lockOpts.rel_box;
    }

    const startResp = await fetch("/api/video/analyze-start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!startResp.ok) {
      const err = await startResp.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${startResp.status}`);
    }
    const startData = await startResp.json();
    currentAnalysisId = startData.analysis_id;

    let res = null;
    let firstPoll = true;
    while (true) {
      await sleep(firstPoll ? 50 : 800);
      firstPoll = false;
      const stResp = await fetch(`/api/video/analyze-status/${encodeURIComponent(currentAnalysisId)}`);
      if (!stResp.ok) {
        const err = await stResp.json().catch(() => ({}));
        throw new Error(err.detail || `HTTP ${stResp.status}`);
      }
      const st = await stResp.json();
      const sec = Math.floor((Date.now() - startMs) / 1000);
      if (progBar) progBar.style.width = `${Math.max(4, Number(st.percent || 5))}%`;
      if (progText) progText.textContent = `${st.message || "Scanning..."} (${sec}s)`;
      if (st.phase === "ocr") setStepState(4, "active", st.message || "Reading plate...");
      else if (st.phase === "locating") setStepState(4, "active", st.message || "Finding plate...");
      else if (st.phase === "scanning") setStepState(2, "active", st.message || "Scanning...");

      if (st.status === "done") {
        res = st.result;
        break;
      }
      if (st.status === "cancelled") {
        setStepState(2, "warn", "Cancelled");
        if (progText) progText.textContent = `Cancelled after ${sec}s.`;
        PP.toast("Analysis cancelled.");
        return;
      }
      if (st.status === "error") {
        throw new Error(st.error || st.message || "Analysis failed");
      }
    }

    if (!res) {
      throw new Error("No analysis result returned");
    }
    if (progBar) progBar.style.width = "100%";
    const savedLabel = res.saved_result ? (res.saved_result_label || "Saved result (not a live scan)") : "";
    if (progText) {
      progText.textContent = res.saved_result
        ? savedLabel
        : `Done in ${Math.max(1, Math.round((Date.now() - startMs) / 1000))}s.`;
    }
    analysisData = res;

    await sleep(res.saved_result ? 0 : 250);
    const countsTxt = Object.entries(res.vehicle_type_counts || {})
      .map(([k, v]) => `${k}: ${v}`)
      .join(" · ");
    const savedBannerHtml = res.saved_result
      ? `<div style="margin-bottom:8px; padding:8px 12px; border:1px solid #e6cfa0; background:var(--gold-soft); color:#5e3e00; border-radius:var(--radius-sm); font-weight:600; font-size:0.84rem;">${PP.escapeHtml(savedLabel)}</div>`
      : "";
    document.getElementById("s2-desc").innerHTML = res.detector_error
      ? `<span style="color:var(--crimson);">${PP.escapeHtml(res.detector_error)}</span>`
      : savedBannerHtml + (res.saved_result
        ? `Target vehicle: <strong>${PP.escapeHtml(res.offender_vehicle_type || "vehicle")}</strong>.`
        : `Checked <strong>${res.sampled_frames} frames</strong>. Key frame at ${res.detection_frame_time}s found <strong>${res.vehicle_count_in_key_frame}</strong> vehicle(s).${countsTxt ? ` (${PP.escapeHtml(countsTxt)})` : ""}`);

    const s2Media = document.getElementById("s2-media");
    if (res.detection_frame_url) {
      s2Media.style.display = "block";
      s2Media.innerHTML = `<img src="${PP.escapeHtml(res.detection_frame_url)}" alt="Detected vehicle frame" class="pipeline-img" />`;
    }
    setStepState(2, res.detector_error ? "warn" : "done", res.saved_result ? "Saved result" : (res.detector_error ? "Error" : "Done"));

    await sleep(res.saved_result ? 0 : 300);
    document.getElementById("s3-desc").textContent = res.zone_note || "Checked full frame as a no-parking zone.";
    setStepState(
      3,
      res.vehicle_in_zone ? "done" : "warn",
      res.saved_result ? "Saved result" : (res.vehicle_in_zone ? `${res.offender_dwell_sec}s in frame` : "Check frame")
    );

    await sleep(res.saved_result ? 0 : 300);
    document.getElementById("s4-interactive").style.display = "block";
    const cropWrap = document.getElementById("s4-crop-wrap");
    cropWrap.innerHTML = res.plate_crop_url
      ? `<img src="${PP.escapeHtml(res.plate_crop_url)}" alt="Cropped plate" class="plate-crop-img" />`
      : `<div class="plate-crop-empty">${res.saved_result ? "Saved result<br/>(no live crop)" : "No plate crop"}</div>`;

    currentPlateMeta = {
      raw_ocr_text: res.raw_ocr_text || res.ocr_raw_text || "",
      normalized_plate: res.ocr_plate || "",
      confidence: (res.plate_confidence !== undefined && res.plate_confidence !== null)
        ? res.plate_confidence
        : (res.ocr_confidence !== undefined && res.ocr_confidence !== null ? res.ocr_confidence : null),
      locator_method: res.locator_method || "contour",
      box_source: res.box_source || null,
      script: res.ocr_script || "en",
      crop_url: res.plate_crop_url || "",
    };
    renderPlateMetaCard(currentPlateMeta);
    renderFuzzyBox(res.fuzzy_match);

    if (res.offender_raw_frame_url && plateBoxSelector) {
      plateBoxSelector.loadImage(res.offender_raw_frame_url);
    }

    const input = document.getElementById("manual-plate-input");
    input.value = res.ocr_plate || "";
    const hint = document.getElementById("s4-hint");

    let hintHtml = "";
    if (res.vote_info) {
      hintHtml += `Voted across ${res.vote_info.total_observations} reading(s) (${res.vote_info.vote_count} agreed). `;
    }
    if (res.ocr_available === false) {
      hintHtml += "OCR is unavailable — enter the plate below. ";
    }
    if (res.fuzzy_match && res.fuzzy_match.status === "auto_match" && res.ocr_confident) {
      hintHtml += `Matched "${PP.escapeHtml(res.ocr_plate)}". Review and confirm below.`;
      setStepState(4, "done", "Matched");
    } else if (res.fuzzy_match && res.fuzzy_match.status === "confirm") {
      hintHtml += `Uncertain match — confirm or edit before continuing.`;
      setStepState(4, "warn", "Needs confirm");
    } else {
      hintHtml += `Enter a plate (e.g. <code>Ba 1 Pa 2345</code> or <code>बा १ प २३४५</code>) or draw a box around the plate.`;
      setStepState(4, "warn", "Manual check");
    }

    const candChips = (res.ocr_candidates || [])
      .map(
        (c) =>
          `<button type="button" class="dest-chip" data-cand-plate="${PP.escapeHtml(c.plate || c.normalized)}">${PP.escapeHtml(c.raw_text)} (${Math.round((c.confidence || 0) * 100)}%)</button>`
      )
      .join(" ");
    if (candChips) {
      hintHtml += `<div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:6px; align-items:center;"><span style="font-size:0.74rem; color:var(--ink-muted);">Candidates:</span>${candChips}</div>`;
    }
    hint.innerHTML = hintHtml;
    hint.querySelectorAll("[data-cand-plate]").forEach((btn) => {
      btn.addEventListener("click", () => {
        input.value = btn.getAttribute("data-cand-plate");
        renderOwnerPreview(input.value, { matchConfirmed: true, manualOverride: true });
      });
    });

    renderParkingOptions(res.parking_options || [], false);

    if (res.saved_result) {
      if (res.owner) {
        document.getElementById("s5-body").innerHTML = `
          <div class="owner-mini-card">
            <div>
              <strong>${PP.escapeHtml(res.owner.full_name)}</strong>
              <span class="plate-chip">${PP.escapeHtml(res.owner.plate)}</span>
              ${res.owner.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(res.owner.plate_ne)}</span>` : ""}
              <span class="badge badge-info" style="margin-left:6px;">${PP.escapeHtml(savedLabel)}</span>
            </div>
            <div style="font-size:0.84rem; color:var(--ink-soft); margin-top:6px;">
              Phone: <strong>${PP.escapeHtml(res.owner.phone)}</strong> ·
              Vehicle: <strong>${PP.escapeHtml(res.owner.vehicle_type)}</strong> ·
              Prior approved: <strong>${res.repeat_count || 0}</strong>
            </div>
          </div>
        `;
        setStepState(5, "done", "Saved result");
      }
      if (res.warning_preview) {
        document.getElementById("s6-body").innerHTML = `
          <div class="sms-card">
            <div class="sms-card-head">
              <strong>SMS Preview</strong>
              <span class="badge badge-info">${PP.escapeHtml(savedLabel)}</span>
            </div>
            <div class="sms-lang-block">
              <small>नेपाली सन्देश</small>
              <p>${PP.escapeHtml(res.warning_preview.ne)}</p>
            </div>
            <div class="sms-lang-block">
              <small>English message</small>
              <p>${PP.escapeHtml(res.warning_preview.en)}</p>
            </div>
          </div>
        `;
        setStepState(6, "done", "Preview");
      }
      setStepState(7, "done", "Saved result");
      PP.toast(savedLabel);
    } else {
      PP.toast("Scan complete. Check the plate in Step 4.");
    }
  } catch (err) {
    setStepState(2, "warn", "Error");
    const msg =
      err.name === "AbortError"
        ? "Scanning timed out. Try a shorter clip or enter the plate manually."
        : `Analysis failed: ${err.message}`;
    if (progText) progText.textContent = msg;
    PP.toast(msg);
  } finally {
    currentAnalysisId = null;
    if (cancelBtn) {
      cancelBtn.style.display = "none";
      cancelBtn.disabled = false;
    }
    runBtn.disabled = false;
    runBtn.textContent = "Run again";
  }
}

async function handleManualPlateBox(box) {
  if (!currentJob || !analysisData) return;
  const statusEl = document.getElementById("manual-box-status");
  statusEl.textContent = "Reading selected plate box...";
  try {
    const res = await PP.api("/api/video/manual-plate", {
      method: "POST",
      body: JSON.stringify({
        job_id: currentJob.job_id,
        box,
        frame_file: analysisData.offender_raw_frame_file || null,
        vehicle_bbox: analysisData.offender_vehicle_bbox || null,
        track_id: analysisData.offender_track_id || null,
        debug: false,
      }),
    });

    const lockBtn = document.getElementById("lock-plate-rerun-btn");
    if (res.locked_rel_box && res.locked_rel_box.length === 4) {
      lastLockedBox = { track_id: res.track_id || analysisData.offender_track_id, rel_box: res.locked_rel_box };
      if (lockBtn) lockBtn.style.display = "inline-flex";
    } else if (lockBtn) {
      lockBtn.style.display = "none";
    }

    if (res.plate_crop_url) {
      document.getElementById("s4-crop-wrap").innerHTML =
        `<img src="${PP.escapeHtml(res.plate_crop_url)}" alt="Manual cropped plate" class="plate-crop-img" />`;
    }
    currentPlateMeta = {
      raw_ocr_text: res.raw_ocr_text || "",
      normalized_plate: res.normalized_plate || "",
      confidence: res.confidence || 0,
      locator_method: "manual",
      script: "en",
      crop_url: res.plate_crop_url || "",
    };
    renderPlateMetaCard(currentPlateMeta);
    renderFuzzyBox(res.fuzzy_match);

    if (res.normalized_plate) {
      document.getElementById("manual-plate-input").value = res.normalized_plate;
      statusEl.textContent = `Read "${res.normalized_plate}" (${Math.round((res.confidence || 0) * 100)}%).`;
    } else {
      statusEl.textContent = "Crop saved. Could not read text cleanly — type the plate below.";
    }
  } catch (err) {
    statusEl.textContent = `Error: ${err.message}`;
    PP.toast(`Plate crop failed: ${err.message}`);
  }
}

async function renderOwnerPreview(plateText, opts = { matchConfirmed: true, manualOverride: true }) {
  const plate = (plateText || "").trim();
  if (!plate) {
    PP.toast("Enter a number plate first.");
    return;
  }
  const s5 = document.getElementById("s5-body");
  try {
    const fuzzy = await PP.api(`/api/owners/match?plate=${encodeURIComponent(plate)}`);
    renderFuzzyBox(fuzzy);

    if (fuzzy.status === "confirm" && !opts.matchConfirmed) {
      setStepState(5, "warn", "Confirm match");
      PP.toast(`Did you mean ${fuzzy.suggested_plate}? Click Confirm or Edit.`);
      return;
    }

    const usePlate = opts.matchConfirmed && fuzzy.suggested_plate ? fuzzy.suggested_plate : plate;
    const owner = fuzzy.matched_owner;

    if (owner && (fuzzy.status === "auto_match" || opts.matchConfirmed)) {
      s5.innerHTML = `
        <div class="owner-mini-card">
          <div>
            <strong>${PP.escapeHtml(owner.full_name)}</strong>
            <span class="plate-chip">${PP.escapeHtml(owner.plate)}</span>
            ${owner.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(owner.plate_ne)}</span>` : ""}
            <span class="badge badge-free" style="margin-left:6px;">${Math.round(fuzzy.score)}% match</span>
          </div>
          <div style="font-size:0.84rem; color:var(--ink-soft); margin-top:6px;">
            Phone: <strong>${PP.escapeHtml(owner.phone)}</strong> ·
            Vehicle: <strong>${PP.escapeHtml(owner.vehicle_type)}</strong> ·
            Prior approved: <strong>${fuzzy.repeat_count}</strong>
          </div>
        </div>
      `;
      setStepState(5, "done", "Found");
    } else {
      s5.innerHTML = `
        <div class="not-found-banner">
          <div>
            <strong>${PP.escapeHtml(fuzzy.message_en || "No vehicle found in the database for this number plate")}</strong>
            <div class="ne-sub">${PP.escapeHtml(fuzzy.message_ne || "यो नम्बर प्लेट डाटाबेसमा फेला परेन")}</div>
            <div class="hint-line">Searched: <code>${PP.escapeHtml(fuzzy.normalized_plate || plate)}</code> · No record was created.</div>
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
      setStepState(4, "warn", "Retry");
      setStepState(5, "warn", "Not found");
      setStepState(6, "waiting", "Skipped");
      setStepState(7, "waiting", "Not saved");
      return;
    }

    setStepState(4, "done", "Confirmed");
    await confirmAndSend(usePlate, opts);
  } catch (err) {
    PP.toast(`Lookup error: ${err.message}`);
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
        zone_code: DEFAULT_ZONE_CODE,
        zone_type: "no_parking",
        photo_url: analysisData.evidence_photo_url || analysisData.detection_frame_url || null,
        note: `Check a Video (${analysisData.zone_note || "full frame"})`,
        ocr_confidence: currentPlateMeta.confidence || 0,
        match_confirmed: Boolean(opts.matchConfirmed),
        manual_override: Boolean(opts.manualOverride),
      }),
    });
    await sleep(200);

    const sent = res.telegram_sent;
    const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
    document.getElementById("s6-body").innerHTML = `
      <div class="sms-card">
        <div class="sms-card-head">
          <strong>${sent ? "Sent via Telegram" : "SMS Preview"}</strong>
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
          ${PP.escapeHtml(res.violation.created_at.slice(0, 10))} AD · ${PP.escapeHtml(res.date_bs.bs_en)} BS · NPR ${res.fine_npr}
        </div>
      </div>
    `;
    setStepState(6, "done", sent ? "Sent" : "Preview");

    await sleep(200);
    renderParkingOptions(res.parking_options || [], true, res.violation);
    setStepState(7, "done", `Saved #${res.violation.id}`);
    PP.toast(
      lang === "ne"
        ? `रेकर्ड #${res.violation.id} अधिकारी ड्यासबोर्डमा पठाइयो।`
        : `Record #${res.violation.id} saved to Officer Dashboard.`
    );
  } catch (err) {
    setStepState(6, "warn", "Blocked");
    PP.toast(err.message);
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

  const savedBanner =
    saved && violation
      ? `<div class="saved-banner">
           <strong>Saved to Officer Dashboard as #${violation.id}</strong> (prior approved: ${violation.current_repeat_count}).
           <a class="btn btn-primary btn-sm" href="officer.html">Open Officer Dashboard →</a>
         </div>`
      : "";

  s7.innerHTML = `<div class="mini-parking-grid">${cards || "<p class='step-desc'>No spots found.</p>"}</div>${savedBanner}`;
}

async function initCheckVideo() {
  plateBoxSelector = new window.PlateBoxSelector(
    document.getElementById("manual-plate-canvas"),
    handleManualPlateBox
  );

  document.getElementById("toggle-manual-box-btn").addEventListener("click", () => {
    const panel = document.getElementById("manual-box-panel");
    const show = panel.style.display === "none";
    panel.style.display = show ? "block" : "none";
    if (show && analysisData && analysisData.offender_raw_frame_url) {
      plateBoxSelector.loadImage(analysisData.offender_raw_frame_url);
    }
  });
  document.getElementById("close-manual-box-btn").addEventListener("click", () => {
    document.getElementById("manual-box-panel").style.display = "none";
  });

  const lockRerunBtn = document.getElementById("lock-plate-rerun-btn");
  if (lockRerunBtn) {
    lockRerunBtn.addEventListener("click", () => {
      if (lastLockedBox) {
        PP.toast("Re-scanning with locked plate box...");
        runPipeline(lastLockedBox);
      }
    });
  }

  pollModelsStatus();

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

  document.getElementById("run-analysis-btn").addEventListener("click", () => runPipeline(null));
  const cancelBtn = document.getElementById("cancel-analysis-btn");
  if (cancelBtn) {
    cancelBtn.addEventListener("click", async () => {
      if (!currentAnalysisId) return;
      cancelBtn.disabled = true;
      cancelBtn.textContent = "Cancelling...";
      try {
        await fetch(`/api/video/analyze-cancel/${encodeURIComponent(currentAnalysisId)}`, { method: "POST" });
      } catch {}
      cancelBtn.textContent = "Cancel";
    });
  }

  document.getElementById("lookup-plate-btn").addEventListener("click", () => {
    const plate = document.getElementById("manual-plate-input").value;
    renderOwnerPreview(plate, { matchConfirmed: true, manualOverride: true });
  });
}

document.addEventListener("DOMContentLoaded", initCheckVideo);
