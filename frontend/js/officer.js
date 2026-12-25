// Officer Dashboard logic

let currentStatus = "pending";
let refreshTimer = null;

async function loadStats() {
  try {
    const s = await PP.api("/api/stats");
    document.getElementById("stat-pending").textContent = s.pending;
    document.getElementById("stat-footpath").textContent = s.footpath_pending ?? 0;
    document.getElementById("stat-warning").textContent = s.warning;
    document.getElementById("stat-cancelled").textContent = s.cancelled;
    document.getElementById("stat-approved").textContent = s.approved;
    document.getElementById("stat-free-lots").textContent = `${s.free_parking_spots}/${s.total_parking_spots}`;
  } catch (err) {
    console.error("stats error:", err);
  }
}

async function loadTelegramStatus() {
  try {
    const t = await PP.api("/api/telegram/status");
    const badge = document.getElementById("tg-badge");
    const note = document.getElementById("tg-note");
    if (!badge || !note) return;
    if (t.ok) {
      badge.className = "badge badge-free";
      badge.textContent = t.bot_username ? `@${t.bot_username}` : "Connected";
      note.innerHTML = `${PP.escapeHtml(t.message)} <a href="telegram.html" class="inline-link">Manage links</a>`;
    } else if (t.status === "invalid_token") {
      badge.className = "badge badge-full";
      badge.textContent = "Invalid token";
      note.innerHTML = `${PP.escapeHtml(t.message)} <a href="telegram.html" class="inline-link">Open Telegram</a>`;
    } else {
      badge.className = "badge badge-warning";
      badge.textContent = "SMS preview";
      note.innerHTML = `${PP.escapeHtml(t.message)} <a href="telegram.html" class="inline-link">Link Telegram</a>`;
    }
  } catch {}
}

function renderViolationCard(v) {
  const t = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.t : (k, f) => f || k;
  const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
  const isFootpath = v.zone_type === "footpath";
  const repeats = Number(v.current_repeat_count ?? v.repeat_count ?? 0);
  const repeatText =
    repeats > 0
      ? lang === "ne"
        ? `दोहोरिएको (${repeats})`
        : `Repeat (${repeats} prior)`
      : lang === "ne"
      ? "पहिलो पटक"
      : "First time";

  const photoHtml = v.photo_path
    ? `<img class="violation-photo" src="${PP.escapeHtml(v.photo_path)}" alt="Photo for ${PP.escapeHtml(v.plate)}" />`
    : `<div class="violation-photo">
         <strong>${PP.escapeHtml(PP.vehicleIcon(v.vehicle_type))}</strong>
         <span>${PP.escapeHtml(v.zone_code)} · no photo</span>
       </div>`;

  const spotInfo = v.spot_name
    ? `${PP.escapeHtml(PP.cleanLabel(v.spot_name))} (${Math.round(v.suggested_distance_m || 0)}m)`
    : "None open nearby";

  const bsLine = v.date_bs ? ` · ${PP.escapeHtml(v.date_bs)} BS` : "";
  const ownerName = PP.cleanLabel(v.owner_name || "Unregistered");

  let actionsHtml = "";
  if (v.status === "pending") {
    actionsHtml = `
      <button class="btn btn-approve btn-sm" onclick="handleAction(${v.id}, 'approve')">${t("approve", "Approve")}</button>
      <button class="btn btn-reject btn-sm" onclick="handleAction(${v.id}, 'reject')">${t("reject", "Reject")}</button>
    `;
  } else if (v.status === "warning") {
    actionsHtml = `
      <button class="btn btn-himal btn-sm" onclick="handleAction(${v.id}, 'escalate')">Send to Review</button>
      <button class="btn btn-secondary btn-sm" onclick="handleAction(${v.id}, 'cancel')">Cancel</button>
    `;
  }

  return `
    <article class="violation-card ${isFootpath ? "footpath-card" : ""}">
      <div>${photoHtml}</div>
      <div>
        <div class="violation-meta">
          <span class="plate-chip">${PP.escapeHtml(v.plate)}</span>
          ${v.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(v.plate_ne)}</span>` : ""}
          <span class="badge badge-${PP.escapeHtml(v.zone_type)}">${PP.zoneLabel(v.zone_type)}</span>
          <span class="badge badge-${PP.escapeHtml(v.status)}">${PP.statusLabel(v.status)}</span>
        </div>
        <div class="violation-details">
          <strong>${PP.escapeHtml(v.zone_name)}</strong> (${PP.escapeHtml(v.zone_location)}) · ${PP.formatFine(v.fine_npr)} · ${PP.escapeHtml(repeatText)}
        </div>
        <div class="violation-details">
          ${PP.formatTime(v.created_at)} AD${bsLine} · ${PP.escapeHtml(ownerName)}
        </div>
        <div class="violation-details">
          Nearest parking: ${spotInfo}
        </div>
        <details style="margin-top:6px;">
          <summary style="cursor:pointer; font-size:0.8rem; font-weight:600; color:var(--himal);">
            ${lang === "ne" ? "चेतावनी सन्देश हेर्नुहोस्" : "Message preview"}
          </summary>
          <div class="sms-box">${PP.escapeHtml(PP.cleanLabel(v.sms_preview || ""))}</div>
        </details>
        ${actionsHtml ? `<div class="violation-actions">${actionsHtml}</div>` : ""}
      </div>
    </article>
  `;
}

async function loadViolations() {
  const container = document.getElementById("violation-list");
  try {
    const query =
      currentStatus === "all"
        ? "/api/violations?limit=50"
        : `/api/violations?status=${encodeURIComponent(currentStatus)}&limit=50`;
    const rows = await PP.api(query);
    if (!rows.length) {
      container.innerHTML = `<div class="empty-state">No ${PP.statusLabel(currentStatus).toLowerCase()} records right now.</div>`;
      return;
    }
    container.innerHTML = rows.map(renderViolationCard).join("");
  } catch (err) {
    container.innerHTML = `<div class="empty-state">Failed to load records: ${PP.escapeHtml(err.message)}</div>`;
  }
}

async function handleAction(id, action) {
  try {
    await PP.api(`/api/violations/${id}/${action}`, { method: "POST", body: JSON.stringify({}) });
    PP.toast(`Record #${id} updated`);
    await refreshAll();
  } catch (err) {
    PP.toast(`Error: ${err.message}`);
  }
}

async function refreshAll() {
  await Promise.all([loadStats(), loadViolations()]);
  if (typeof window.loadParkingPanel === "function") {
    await window.loadParkingPanel();
  }
  const pill = document.getElementById("refresh-status");
  if (pill) {
    const now = new Date().toLocaleTimeString("en-GB", { hour12: false });
    pill.textContent = `Updated ${now}`;
  }
}

function initOfficerPage() {
  document.querySelectorAll("#status-tabs .tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#status-tabs .tab-btn").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      currentStatus = btn.dataset.status;
      loadViolations();
    });
  });

  document.getElementById("manual-refresh-btn").addEventListener("click", refreshAll);

  loadTelegramStatus();
  refreshAll();
  refreshTimer = setInterval(refreshAll, 5000);
}

window.handleAction = handleAction;
window.refreshOfficerAll = refreshAll;
window.addEventListener("pp:langchange", loadViolations);
document.addEventListener("DOMContentLoaded", initOfficerPage);
