// Officer Dashboard logic with Nepal plates, vehicle icons, AD/BS dates, NPR placeholder fine & 5s sync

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
      badge.textContent = t.bot_username ? `@${t.bot_username}` : "Bot connected";
      note.innerHTML = `${PP.escapeHtml(t.message)} <a href="telegram.html" style="color:var(--himal);font-weight:700;text-decoration:underline;">Manage links &amp; QR →</a>`;
    } else if (t.status === "invalid_token") {
      badge.className = "badge badge-full";
      badge.textContent = "Invalid token";
      note.innerHTML = `${PP.escapeHtml(t.message)} <a href="telegram.html" style="color:var(--himal);font-weight:700;text-decoration:underline;">Open Link Telegram →</a>`;
    } else {
      badge.className = "badge badge-warning";
      badge.textContent = "SMS preview mode";
      note.innerHTML = `${PP.escapeHtml(t.message)} Every alert still saves a Nepali + English SMS preview. <a href="telegram.html" style="color:var(--himal);font-weight:700;text-decoration:underline;">Link Telegram &amp; QR →</a>`;
    }
  } catch {}
}

function renderViolationCard(v) {
  const t = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.t : (k, f) => f || k;
  const lang = window.PP_I18N_UTIL ? window.PP_I18N_UTIL.getLang() : "en";
  const isFootpath = v.zone_type === "footpath";
  const repeats = Number(v.current_repeat_count ?? v.repeat_count ?? 0);
  const repeatBadge =
    repeats > 0
      ? `<span class="badge badge-repeat">${lang === "ne" ? `दोहोरिएको · ${repeats} पटक` : `Repeat · ${repeats} prior`}</span>`
      : `<span class="badge badge-rejected">${lang === "ne" ? "पहिलो पटक (डेमो)" : "First-time (demo)"}</span>`;

  const photoHtml = v.photo_path
    ? `<img class="violation-photo" src="${PP.escapeHtml(v.photo_path)}" alt="Photo proof for ${PP.escapeHtml(v.plate)}" />`
    : `<div class="violation-photo">
         <span style="font-size:1.5rem;">${PP.vehicleIcon(v.vehicle_type)}</span>
         <strong>Demo record</strong>
         <span>${PP.escapeHtml(v.zone_code)} · no clip frame</span>
       </div>`;

  const spotInfo = v.spot_name
    ? `${PP.escapeHtml(v.spot_name)} (~${Math.round(v.suggested_distance_m || 0)}m)`
    : "No free spot available";

  const bsLine = v.date_bs ? ` · ${PP.escapeHtml(v.date_bs)} BS` : "";

  let actionsHtml = "";
  if (v.status === "pending") {
    actionsHtml = `
      <button class="btn btn-approve" onclick="handleAction(${v.id}, 'approve')">✓ ${t("approve", "Approve")}</button>
      <button class="btn btn-reject" onclick="handleAction(${v.id}, 'reject')">✕ ${t("reject", "Reject")}</button>
    `;
  } else if (v.status === "warning") {
    actionsHtml = `
      <button class="btn btn-himal btn-sm" onclick="handleAction(${v.id}, 'escalate')">Escalate Now</button>
      <button class="btn btn-secondary btn-sm" onclick="handleAction(${v.id}, 'cancel')">Vehicle Left (Cancel)</button>
    `;
  }

  return `
    <article class="violation-card ${isFootpath ? "footpath-card" : ""}">
      <div>${photoHtml}</div>
      <div>
        <div class="violation-meta">
          <span class="vehicle-emoji" title="${PP.escapeHtml(v.vehicle_type || "vehicle")}">${PP.vehicleIcon(v.vehicle_type)}</span>
          <span class="plate-chip">${PP.escapeHtml(v.plate)}</span>
          ${v.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(v.plate_ne)}</span>` : ""}
          <span class="badge badge-${PP.escapeHtml(v.zone_type)}">${PP.zoneLabel(v.zone_type)}</span>
          <span class="badge badge-${PP.escapeHtml(v.status)}">${PP.statusLabel(v.status)}</span>
          ${repeatBadge}
          <span class="badge badge-fine">${PP.formatFine(v.fine_npr)}</span>
        </div>
        <div class="violation-details">
          <strong>Location:</strong> ${PP.escapeHtml(v.zone_code)} — ${PP.escapeHtml(v.zone_name)} (${PP.escapeHtml(v.zone_location)})
        </div>
        <div class="violation-details">
          <strong>Time:</strong> ${PP.formatTime(v.created_at)} AD${bsLine} ·
          <strong>Grace:</strong> ${v.warn_seconds}s ·
          <strong>Owner (demo):</strong> ${PP.escapeHtml(v.owner_name || "Unregistered")}
        </div>
        <div class="violation-details">
          <strong>Nearest free parking:</strong> ${spotInfo} ·
          <strong>Channel:</strong> SMS-ready (${PP.escapeHtml(v.telegram_status)})
        </div>
        <details style="margin-top:6px;">
          <summary style="cursor:pointer; font-size:0.8rem; font-weight:700; color:var(--himal);">
            ${lang === "ne" ? "नेपाली + अंग्रेजी चेतावनी सन्देश हेर्नुहोस्" : "Show Nepali + English warning preview"}
          </summary>
          <div class="sms-box">${PP.escapeHtml(v.sms_preview)}</div>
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
      container.innerHTML = `<div class="empty-state">No <strong>${PP.statusLabel(currentStatus)}</strong> violations right now.</div>`;
      return;
    }
    container.innerHTML = rows.map(renderViolationCard).join("");
  } catch (err) {
    container.innerHTML = `<div class="empty-state">Failed to load violations: ${PP.escapeHtml(err.message)}</div>`;
  }
}

async function handleAction(id, action) {
  try {
    await PP.api(`/api/violations/${id}/${action}`, { method: "POST", body: JSON.stringify({}) });
    PP.toast(`Violation #${id} → ${action}`);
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
    pill.textContent = `Synced ${now} · 5s`;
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
