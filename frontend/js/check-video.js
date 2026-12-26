// Check a Video - 7-step animated pipeline UI with:
//   - Multi-zone interactive drawing tool (zone-editor.js)
//   - Staged plate details (crop, raw OCR, normalised plate, script, confidence, method badge, candidate chips)
//   - Manual click-drag plate box fallback (plate-box.js)
//   - 3-tier fuzzy match confirmation ("Did you mean ...?" / bilingual not-found)

let currentJob = null;
let analysisData = null;
let zoneEditor = null;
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
let lastLockedBox = null; // { track_id, rel_box }
let scanTimerId = null;
let currentAnalysisId = null;

async function pollModelsStatus() {
  const bar = document.getElementById("models-status-bar");
  if (!bar) return;
  try {
    const s = await PP.api("/api/video/models-status");
    const y = s.yolo && s.yolo.ready ? "✓ YOLO" : "⏳ YOLO";
    const pd = s.plate_detector && s.plate_detector.loaded
      ? "✓ Plate Detector"
      : (s.plate_detector && s.plate_detector.error ? "⚠ Plate Fallback" : "⏳ Plate Detector");
    const oc = s.ocr && s.ocr.loaded
      ? "✓ EasyOCR"
      : (s.ocr && !s.ocr.available ? "⚠ EasyOCR missing" : "⏳ EasyOCR");
    bar.innerHTML = `Models: <strong>${y}</strong> · <strong>${pd}</strong> · <strong>${oc}</strong>` +
      (s.all_ready ? " — ready!" : ` (warming up… ${s.elapsed_sec || 0}s)`);
    if (!s.preload_done) {
      setTimeout(pollModelsStatus, 2500);
    }
  } catch {
    bar.textContent = "Models status unavailable — you can still upload and test.";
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
  const confPct = Math.round(Math.max(0, Math.min(1, Number(meta.confidence || 0))) * 100);
  const confClass = confPct >= 80 ? "is-high" : confPct >= 50 ? "is-mid" : "is-low";
  const methodLabel =
    meta.locator_method === "detector"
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
      : meta.locator_method === "manual" || meta.locator_method === "text_region"
      ? "badge-info"
      : "badge-no_parking";
  const scriptLabel =
    meta.script === "ne"
      ? "नेपाली (Devanagari)"
      : meta.script === "mixed"
      ? "Mixed script"
      : "English (Latin)";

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
      <small>Confidence score</small>
      <div class="conf-meter">
        <div class="conf-bar"><span class="${confClass}" style="width:${confPct}%"></span></div>
        <strong>${confPct}%</strong>
      </div>
    </div>
    <div class="plate-meta-item">
      <small>Plate finder method</small>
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
          <strong>✓ High-confidence match (${Math.round(fuzzy.score)}%)</strong>
          <p>${PP.escapeHtml(fuzzy.suggested_plate)} — ${PP.escapeHtml(fuzzy.matched_owner.full_name)}</p>
        </div>
        <span class="badge badge-free">Auto-matched</span>
      </div>
    `;
    return;
  }

  if (fuzzy.status === "confirm" && fuzzy.suggested_plate) {
    box.innerHTML = `
      <div class="fuzzy-card is-confirm">
        <div>
          <strong>Did you mean ${PP.escapeHtml(fuzzy.suggested_plate.toUpperCase())}?</strong>
          <p>Similarity score: <strong>${Math.round(fuzzy.score)}%</strong> (${PP.escapeHtml(fuzzy.engine)}) — confirmation required before creating a violation.</p>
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
        <p style="font-size:0.76rem; opacity:0.85;">Best score: ${Math.round(fuzzy.score || 0)}% — edit the plate below or draw a tighter box around the plate.</p>
      </div>
    </div>
  `;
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

    document.getElementById("upload-label").textContent = labelText || data.filename;
    document.getElementById("s1-desc").textContent =
      `Loaded "${data.filename}" (${data.metadata.width}×${data.metadata.height}, ~${data.metadata.duration_sec}s).`;
    setStepState(1, "done", "Done");

    // Full frame is always the no-parking zone; keep zone editor hidden
    document.getElementById("ze-preview-toggle").style.display = "none";
    zoneEditor.setSourceKey(data.filename);
    zoneEditor.setDefaultZones(data.default_zones || []);
    zoneEditor.setImage(data.first_frame_url);
    await zoneEditor.refreshPresets();

    if (data.matching_preset && (data.matching_preset.zones || []).length) {
      zoneEditor.loadZones(data.matching_preset.zones);
      PP.toast(`Loaded saved zones "${data.matching_preset.label}" for this video!`);
    } else {
      zoneEditor.loadZones(data.default_zones || []);
    }

    document.getElementById("video-meta-line").textContent =
      `Frame 1 (${data.metadata.width}×${data.metadata.height}, ${data.metadata.fps} fps, ~${data.metadata.duration_sec}s). ` +
      `Tap/click to add corners, drag vertices to adjust, or load a saved zone preset above.`;

    runBtn.disabled = false;
    note.textContent = "Ready! Edit or add zones below, then click Run 7-Step Pipeline.";
    PP.toast("Video uploaded! Ready to analyze.");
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
  const zoneCode = document.getElementById("cv-zone-select").value || "Z1";
  const sampleFps = Number(document.getElementById("cv-sample-fps").value || 2);
  const fullVideo = Boolean((document.getElementById("cv-full-video-toggle") || {}).checked);
  const minSeconds = Number(document.getElementById("cv-min-seconds").value || 2);
  const debugOn = Boolean(document.getElementById("cv-debug-toggle").checked);
  const activeZones = zoneEditor ? zoneEditor.getZones().filter((z) => z.visible && z.polygon.length >= 3) : [];
  const progWrap = document.getElementById("scan-progress-wrap");
  const progBar = document.getElementById("scan-progress-bar");
  const progText = document.getElementById("scan-progress-text");

  runBtn.disabled = true;
  runBtn.textContent = "Analyzing frames...";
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
  if (progText) progText.textContent = "Starting background job...";
  clearInterval(scanTimerId);

  try {
    const payload = {
      job_id: currentJob.job_id,
      zone_code: zoneCode,
      zones: activeZones,
      sample_fps: sampleFps,
      full_video: fullVideo,
      min_seconds: minSeconds,
      debug: debugOn,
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

    // Poll real backend progress until done / cancelled / error
    let res = null;
    while (true) {
      await sleep(800);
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
        if (progText) progText.textContent = `Analysis cancelled after ${sec}s.`;
        PP.toast("Video analysis cancelled.");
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
    if (progText) progText.textContent = `Done in ${Math.max(1, Math.round((Date.now() - startMs) / 1000))}s.`;
    analysisData = res;

    await sleep(300);
    const countsTxt = Object.entries(res.vehicle_type_counts || {})
      .map(([k, v]) => `${PP.vehicleIcon(k)} ${k}: ${v}`)
      .join(" · ");
    document.getElementById("s2-desc").innerHTML = res.detector_error
      ? `<span style="color:var(--crimson);">${PP.escapeHtml(res.detector_error)}</span>`
      : `Sampled <strong>${res.sampled_frames} frames</strong> (~${res.sample_fps} fps). Key frame at ${res.detection_frame_time}s found <strong>${res.vehicle_count_in_key_frame}</strong> vehicle(s). ${countsTxt ? `<br/>${countsTxt}` : ""}` +
        (res.debug_dir ? `<br/><small>Debug crops saved to <code>${PP.escapeHtml(res.debug_dir)}</code></small>` : "");
    const s2Media = document.getElementById("s2-media");
    if (res.detection_frame_url) {
      s2Media.style.display = "block";
      s2Media.innerHTML = `<img src="${PP.escapeHtml(res.detection_frame_url)}" alt="YOLO detections frame" class="pipeline-img" />`;
      const prevBtn = document.getElementById("ze-preview-toggle");
      prevBtn.style.display = "inline-flex";
      prevBtn.textContent = "Edit zones";
      zoneEditor.setLivePreviewImage(res.detection_frame_url);
    }
    setStepState(2, res.detector_error ? "warn" : "done", res.detector_error ? "Needs weights" : "Done");

    await sleep(350);
    const ztype = res.matched_zone_type || "no_parking";
    document.getElementById("s3-desc").innerHTML =
      `${PP.escapeHtml(res.zone_note)} ` +
      `<span class="badge badge-${PP.escapeHtml(ztype)}" style="margin-left:6px;">${PP.zoneLabel(ztype)}</span>`;
    setStepState(
      3,
      res.vehicle_in_zone ? "done" : "warn",
      res.vehicle_in_zone ? `${res.offender_dwell_sec}s in zone` : "Check zone"
    );

    await sleep(350);
    document.getElementById("s4-interactive").style.display = "block";
    const cropWrap = document.getElementById("s4-crop-wrap");
    cropWrap.innerHTML = res.plate_crop_url
      ? `<img src="${PP.escapeHtml(res.plate_crop_url)}" alt="Cropped plate" class="plate-crop-img" />`
      : `<div class="plate-crop-empty">No plate crop<br/>(draw box or type plate)</div>`;

    currentPlateMeta = {
      raw_ocr_text: res.raw_ocr_text || res.ocr_raw_text || "",
      normalized_plate: res.ocr_plate || "",
      confidence: res.plate_confidence || res.ocr_confidence || 0,
      locator_method: res.locator_method || "contour",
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
      hintHtml += `Voted across ${res.vote_info.total_observations} frame reading(s) (${res.vote_info.vote_count} agreed). `;
    }
    if (res.ocr_available === false) {
      hintHtml += "EasyOCR is not installed in this environment — type the plate below or use 'Draw box around plate' to crop it. ";
    }
    if (res.fuzzy_match && res.fuzzy_match.status === "auto_match" && res.ocr_confident) {
      hintHtml += `High-confidence OCR matched "${PP.escapeHtml(res.ocr_plate)}". Review and click Confirm to continue.`;
      setStepState(4, "done", "OCR matched");
    } else if (res.fuzzy_match && res.fuzzy_match.status === "confirm") {
      hintHtml += `Uncertain match — click Confirm or Edit above. We never create a violation automatically on low confidence.`;
      setStepState(4, "warn", "Needs confirm");
    } else {
      hintHtml += `No confident match yet — type a plate (e.g. <code>Ba 1 Pa 2345</code> or <code>बा १ प २३४५</code>) or drag a box around the plate.`;
      setStepState(4, "warn", "Manual check");
    }

    const candChips = (res.ocr_candidates || [])
      .map(
        (c) =>
          `<button type="button" class="dest-chip" data-cand-plate="${PP.escapeHtml(c.plate || c.normalized)}">${PP.escapeHtml(c.raw_text)} (${Math.round((c.confidence || 0) * 100)}%)</button>`
      )
      .join(" ");
    if (candChips) {
      hintHtml += `<div style="margin-top:6px; display:flex; flex-wrap:wrap; gap:6px; align-items:center;"><span style="font-size:0.74rem; color:var(--ink-muted);">OCR candidates:</span>${candChips}</div>`;
    }
    hint.innerHTML = hintHtml;
    hint.querySelectorAll("[data-cand-plate]").forEach((btn) => {
      btn.addEventListener("click", () => {
        input.value = btn.getAttribute("data-cand-plate");
        renderOwnerPreview(input.value, { matchConfirmed: true, manualOverride: true });
      });
    });

    renderParkingOptions(res.parking_options || [], false);
    PP.toast("Pipeline scan finished! Review plate in Step 4.");
  } catch (err) {
    setStepState(2, "warn", "Error");
    const msg =
      err.name === "AbortError"
        ? "Scanning timed out after 3 minutes. Try lowering the sample rate to 2 fps, using a shorter clip, or drawing/locking the plate box manually."
        : `Analysis failed: ${err.message}`;
    if (progText) progText.textContent = msg;
    PP.toast(msg);
  } finally {
    clearInterval(scanTimerId);
    currentAnalysisId = null;
    if (cancelBtn) {
      cancelBtn.style.display = "none";
      cancelBtn.disabled = false;
    }
    runBtn.disabled = false;
    runBtn.textContent = "Re-run 7-Step Pipeline";
  }
}

async function handleManualPlateBox(box) {
  if (!currentJob || !analysisData) return;
  const statusEl = document.getElementById("manual-box-status");
  statusEl.textContent = "Cropping box and running OCR across 3 preprocessed variants...";
  try {
    const res = await PP.api("/api/video/manual-plate", {
      method: "POST",
      body: JSON.stringify({
        job_id: currentJob.job_id,
        box,
        frame_file: analysisData.offender_raw_frame_file || null,
        vehicle_bbox: analysisData.offender_vehicle_bbox || null,
        track_id: analysisData.offender_track_id || null,
        debug: Boolean(document.getElementById("cv-debug-toggle").checked),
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
      statusEl.textContent = `Manual box cropped! OCR read "${res.normalized_plate}" (${Math.round((res.confidence || 0) * 100)}%).`;
    } else {
      statusEl.textContent = "Manual crop saved! EasyOCR couldn't read characters cleanly — please type the plate below.";
    }
  } catch (err) {
    statusEl.textContent = `Manual crop error: ${err.message}`;
    PP.toast(`Manual plate crop failed: ${err.message}`);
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
            <span class="vehicle-emoji">${PP.vehicleIcon(owner.vehicle_type)}</span>
            <strong>${PP.escapeHtml(owner.full_name)}</strong>
            <span class="plate-chip">${PP.escapeHtml(owner.plate)}</span>
            ${owner.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(owner.plate_ne)}</span>` : ""}
            <span class="badge badge-free" style="margin-left:6px;">${Math.round(fuzzy.score)}% match</span>
          </div>
          <div style="font-size:0.84rem; color:var(--ink-soft); margin-top:6px;">
            Phone (mock): <strong>${PP.escapeHtml(owner.phone)}</strong> ·
            Type: <strong>${PP.escapeHtml(owner.vehicle_type)}</strong> ·
            Prior approved: <strong>${fuzzy.repeat_count}</strong> ·
            Normalized key: <code>${PP.escapeHtml(fuzzy.normalized_plate)}</code>
          </div>
        </div>
      `;
      setStepState(5, "done", "Owner found");
    } else {
      s5.innerHTML = `
        <div class="not-found-banner">
          <div>
            <strong>${PP.escapeHtml(fuzzy.message_en || "No vehicle found in the database for this number plate")}</strong>
            <div class="ne-sub">${PP.escapeHtml(fuzzy.message_ne || "यो नम्बर प्लेट डाटाबेसमा फेला परेन")}</div>
            <div class="hint-line">Searched key: <code>${PP.escapeHtml(fuzzy.normalized_plate || plate)}</code> · No violation was created.</div>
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

    setStepState(4, "done", "Confirmed");
    await confirmAndSend(usePlate, opts);
  } catch (err) {
    PP.toast(`Lookup error: ${err.message}`);
  }
}

async function confirmAndSend(plate, opts = { matchConfirmed: true, manualOverride: true }) {
  if (!currentJob || !analysisData) return;
  const zoneCode = document.getElementById("cv-zone-select").value || "Z1";
  const zoneType = analysisData.matched_zone_type || "no_parking";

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
        note: `Check a Video pipeline (${analysisData.zone_note}; locator=${currentPlateMeta.locator_method}, conf=${Math.round((currentPlateMeta.confidence || 0) * 100)}%)`,
        ocr_confidence: currentPlateMeta.confidence || 0,
        match_confirmed: Boolean(opts.matchConfirmed),
        manual_override: Boolean(opts.manualOverride),
      }),
    });
    await sleep(250);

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

    await sleep(250);
    renderParkingOptions(res.parking_options || [], true, res.violation);
    setStepState(7, "done", `Saved #${res.violation.id}`);
    PP.toast(
      lang === "ne"
        ? `उल्लंघन #${res.violation.id} अधिकारी ड्यासबोर्डमा पठाइयो!`
        : `Violation #${res.violation.id} sent to Officer Dashboard!`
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
           <strong>✓ Saved to Officer Dashboard as #${violation.id}</strong> (with photo proof &amp; repeat count ${violation.current_repeat_count}).
           <a class="btn btn-primary btn-sm" href="officer.html">Open Officer Dashboard →</a>
         </div>`
      : "";

  s7.innerHTML = `<div class="mini-parking-grid">${cards || "<p class='step-desc'>No spots found.</p>"}</div>${savedBanner}`;
}

async function initCheckVideo() {
  zoneEditor = new window.ParkZoneEditor({
    canvas: document.getElementById("zone-canvas"),
    sideListEl: document.getElementById("ze-side-list"),
    presetSelectEl: document.getElementById("ze-preset-select"),
    nameInputEl: document.getElementById("ze-name-input"),
    minutesInputEl: document.getElementById("ze-minutes-input"),
    typeBtnContainer: document.getElementById("ze-type-picker"),
    onToast: (msg) => PP.toast(msg),
  });

  document.getElementById("ze-new-btn").addEventListener("click", () => zoneEditor.addNewZone("no_parking"));
  document.getElementById("ze-close-btn").addEventListener("click", () => zoneEditor.closeSelectedShape());
  document.getElementById("ze-undo-btn").addEventListener("click", () => zoneEditor.undoPoint());
  document.getElementById("ze-clear-btn").addEventListener("click", () => zoneEditor.clearSelected());
  document.getElementById("ze-default-btn").addEventListener("click", () => zoneEditor.useDefaultZones());

  document.getElementById("ze-type-picker").querySelectorAll("[data-zone-type-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      zoneEditor.setSelectedType(btn.getAttribute("data-zone-type-btn"));
    });
  });

  document.getElementById("ze-preset-select").addEventListener("change", (e) => {
    if (e.target.value) {
      zoneEditor.loadPresetById(e.target.value);
    }
  });

  document.getElementById("ze-save-btn").addEventListener("click", async () => {
    const labelInput = document.getElementById("ze-save-label");
    try {
      await zoneEditor.saveCurrentPreset(labelInput.value || (currentJob ? currentJob.filename : "Custom Zone"));
      labelInput.value = "";
    } catch (err) {
      PP.toast(`Save failed: ${err.message}`);
    }
  });

  const prevToggle = document.getElementById("ze-preview-toggle");
  prevToggle.addEventListener("click", () => {
    const next = !zoneEditor.showingLivePreview;
    zoneEditor.setShowLivePreview(next);
    prevToggle.textContent = next ? "Edit zones" : "Live preview";
  });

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
        PP.toast("Locking your plate box relative to this vehicle and re-scanning…");
        runPipeline(lastLockedBox);
      }
    });
  }
  pollModelsStatus();

  try {
    const [zones, samplesData] = await Promise.all([
      PP.api("/api/zones"),
      PP.api("/api/video/samples"),
    ]);
    zoneEditor.setDefaultZones(samplesData.default_zones || []);
    const zSel = document.getElementById("cv-zone-select");
    zSel.innerHTML = zones
      .map((z) => `<option value="${PP.escapeHtml(z.code)}">${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)} (${z.zone_type})</option>`)
      .join("");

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

  document.getElementById("load-sample-btn").addEventListener("click", () => {
    const sample = document.getElementById("sample-video-select").value;
    if (!sample) return;
    const fd = new FormData();
    fd.append("sample_name", sample);
    handleVideoUpload(fd, sample);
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
      } catch {
        // ignore network error; polling handles completion
      }
      cancelBtn.textContent = "Cancel";
    });
  }

  document.getElementById("lookup-plate-btn").addEventListener("click", () => {
    const plate = document.getElementById("manual-plate-input").value;
    renderOwnerPreview(plate, { matchConfirmed: true, manualOverride: true });
  });
  document.getElementById("fill-demo-plate-btn").addEventListener("click", () => {
    document.getElementById("manual-plate-input").value = "बा १ प २३४५";
    renderOwnerPreview("बा १ प २३४५", { matchConfirmed: true, manualOverride: true });
  });
}

document.addEventListener("DOMContentLoaded", initCheckVideo);
