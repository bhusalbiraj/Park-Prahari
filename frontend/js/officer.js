// Officer Dashboard logic with 5-second auto-refresh

let currentStatus = "pending";
let refreshTimer = null;

async function loadStats() {
  try {
    const s = await PP.api("/api/stats");
    document.getElementById("stat-pending").textContent = s.pending;
    document.getElementById("stat-urgent").textContent = s.urgent_pending;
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
    const t = await PP.api("/api/owners/telegram/status");
    const badge = document.getElementById("tg-badge");
    const note = document.getElementById("tg-note");
    if (!badge || !note) return;
    if (t.configured) {
      badge.className = "badge badge-free";
      badge.textContent = "Bot connected";
      note.textContent = "TELEGRAM_BOT_TOKEN is configured in .env. Owners with a saved chat ID will receive bilingual Telegram warnings.";
    } else {
      badge.className = "badge badge-warning";
      badge.textContent = "SMS preview mode";
      note.textContent = "No Telegram token set in .env yet. Every alert still saves the full Nepali + English SMS preview below each violation.";
    }
  } catch {}
}

function renderViolationCard(v) {
  const isUrgent = v.zone_type === "ambulance_lane" && v.status === "pending";
  const repeats = Number(v.current_repeat_count ?? v.repeat_count ?? 0);
  const repeatBadge =
    repeats > 0
      ? `<span class="badge badge-repeat">Repeat offender · ${repeats} prior</span>`
      : `<span class="badge badge-rejected">First-time (mock)</span>`;

  const photoHtml = v.photo_path
    ? `<img class="violation-photo" src="${PP.escapeHtml(v.photo_path)}" alt="Violation snapshot for ${PP.escapeHtml(v.plate)}" />`
    : `<div class="violation-photo">
         <strong>No live frame</strong>
         <span>Seed / mock alert<br/>(${PP.escapeHtml(v.zone_code)})</span>
       </div>`;

  const spotInfo = v.spot_name
    ? `${PP.escapeHtml(v.spot_name)} (~${Math.round(v.suggested_distance_m || 0)}m)`
    : "No free spot available";

  let actionsHtml = "";
  if (v.status === "pending") {
    actionsHtml = `
      <button class="btn btn-approve btn-sm" onclick="handleAction(${v.id}, 'approve')">Approve Violation</button>
      <button class="btn btn-reject btn-sm" onclick="handleAction(${v.id}, 'reject')">Reject</button>
    `;
  } else if (v.status === "warning") {
    actionsHtml = `
      <button class="btn btn-primary btn-sm" onclick="handleAction(${v.id}, 'escalate')">Escalate Now</button>
      <button class="btn btn-secondary btn-sm" onclick="handleAction(${v.id}, 'cancel')">Vehicle Left (Cancel)</button>
    `;
  }

  return `
    <article class="violation-card ${isUrgent ? "urgent" : ""}">
      <div>${photoHtml}</div>
      <div>
        <div class="violation-meta">
          <span class="plate-chip">${PP.escapeHtml(v.plate)}</span>
          <span class="badge badge-${PP.escapeHtml(v.zone_type)}">${isUrgent ? "🚨 " : ""}${PP.zoneLabel(v.zone_type)}</span>
          <span class="badge badge-${PP.escapeHtml(v.status)}">${PP.statusLabel(v.status)}</span>
          ${repeatBadge}
        </div>
        <div class="violation-details">
          <strong>Zone:</strong> ${PP.escapeHtml(v.zone_code)} — ${PP.escapeHtml(v.zone_name)} (${PP.escapeHtml(v.zone_location)})
        </div>
        <div class="violation-details">
          <strong>Detected:</strong> ${PP.formatTime(v.created_at)} ·
          <strong>Grace:</strong> ${v.zone_type === "ambulance_lane" ? "0s (instant)" : `${v.warn_seconds}s`} ·
          <strong>Owner (mock):</strong> ${PP.escapeHtml(v.owner_name || "Unregistered")}
        </div>
        <div class="violation-details">
          <strong>Suggested free parking:</strong> ${spotInfo} ·
          <strong>Alert channel:</strong> SMS-ready (${PP.escapeHtml(v.telegram_status)})
        </div>
        <details style="margin-top:6px;">
          <summary style="cursor:pointer; font-size:0.8rem; font-weight:700; color:var(--brick);">Show Nepali + English SMS preview</summary>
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
    const query = currentStatus === "all" ? "/api/violations?limit=50" : `/api/violations?status=${encodeURIComponent(currentStatus)}&limit=50`;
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
    PP.toast(`Violation #${id} updated (${action})`);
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
    const t = new Date().toLocaleTimeString("en-GB", { hour12: false });
    pill.textContent = `Synced ${t} · 5s`;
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
document.addEventListener("DOMContentLoaded", initOfficerPage);
