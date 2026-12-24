// Link Telegram page: bot status, per-owner deep links + local QR codes, test message + SMS preview fallback

async function loadTelegramPage() {
  const badge = document.getElementById("tg-page-badge");
  const msgEl = document.getElementById("tg-page-message");
  const hint = document.getElementById("tg-setup-hint");
  const grid = document.getElementById("tg-owners-grid");

  try {
    const data = await PP.api("/api/telegram/links");
    const bot = data.bot || {};

    if (bot.ok) {
      badge.className = "badge badge-free";
      badge.textContent = `Connected · @${bot.bot_username}`;
      msgEl.innerHTML = `${PP.escapeHtml(bot.message)} <a href="${PP.escapeHtml(bot.bot_url)}" target="_blank" rel="noopener" style="color:var(--himal);font-weight:700;text-decoration:underline;">Open @${PP.escapeHtml(bot.bot_username)} →</a>`;
      hint.style.display = "none";
    } else if (bot.status === "invalid_token") {
      badge.className = "badge badge-full";
      badge.textContent = "Invalid token";
      msgEl.textContent = bot.message;
      hint.style.display = "block";
    } else if (bot.status === "missing_token") {
      badge.className = "badge badge-warning";
      badge.textContent = "SMS preview mode";
      msgEl.textContent = bot.message;
      hint.style.display = "block";
    } else {
      badge.className = "badge badge-warning";
      badge.textContent = "Offline / unreachable";
      msgEl.textContent = bot.message;
      hint.style.display = "block";
    }

    const owners = data.owners || [];
    if (!owners.length) {
      grid.innerHTML = `<div class="empty-state">No demo owners found. Run <code>python data/seed.py --reset</code>.</div>`;
      return;
    }

    grid.innerHTML = owners
      .map((o) => {
        const linked = Boolean(o.linked);
        const link = o.deep_link || "";
        return `
          <article class="tg-owner-card ${linked ? "is-linked" : ""}">
            <div class="tg-owner-top">
              <div>
                <strong>${PP.vehicleIcon(o.vehicle_type)} ${PP.escapeHtml(o.full_name)}</strong>
                <div class="tg-plate-row">
                  <span class="plate-chip">${PP.escapeHtml(o.plate_en || o.plate)}</span>
                  ${o.plate_ne ? `<span class="plate-chip ne">${PP.escapeHtml(o.plate_ne)}</span>` : ""}
                </div>
              </div>
              <span class="badge ${linked ? "badge-free" : "badge-warning"}">
                ${linked ? "Linked ✓" : "Not linked"}
              </span>
            </div>

            <div class="tg-qr-row">
              <div class="tg-qr-box" id="qr-owner-${o.id}">
                ${link ? "" : `<span class="tg-qr-empty">Add token<br/>to show QR</span>`}
              </div>
              <div class="tg-owner-actions">
                <div style="font-size:0.78rem; color:var(--ink-muted);">
                  Normalised: <code>${PP.escapeHtml(o.plate_key)}</code><br/>
                  ${linked ? `Chat ID: <code>${PP.escapeHtml(o.telegram_chat_id)}</code>` : "Press Start on the bot from your phone to link."}
                </div>
                ${
                  link
                    ? `<a class="btn btn-himal btn-sm" href="${PP.escapeHtml(link)}" target="_blank" rel="noopener">Open in Telegram →</a>`
                    : `<button class="btn btn-secondary btn-sm" disabled>Bot link needs token</button>`
                }
                <button class="btn btn-primary btn-sm" onclick="sendTestToOwner(${o.id})">Send test message</button>
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    // Render real scannable QR codes locally using vendor/qrcode.min.js
    if (typeof QRCode !== "undefined") {
      owners.forEach((o) => {
        if (!o.deep_link) return;
        const box = document.getElementById(`qr-owner-${o.id}`);
        if (!box) return;
        box.innerHTML = "";
        try {
          new QRCode(box, {
            text: o.deep_link,
            width: 108,
            height: 108,
            correctLevel: QRCode.CorrectLevel.M,
          });
        } catch {
          box.innerHTML = `<span class="tg-qr-empty">QR error</span>`;
        }
      });
    }
  } catch (err) {
    badge.className = "badge badge-full";
    badge.textContent = "Server error";
    const isNetwork = err && /failed to fetch|networkerror/i.test(String(err.message || ""));
    msgEl.textContent = isNetwork
      ? "Could not reach the backend server. Make sure uvicorn is running and open http://127.0.0.1:8000/telegram.html (then click Refresh)."
      : err.message;
    hint.style.display = "block";
    grid.innerHTML = `<div class="empty-state" style="color:var(--crimson);">${PP.escapeHtml(msgEl.textContent)}</div>`;
  }
}

async function sendTestToOwner(ownerId) {
  const out = document.getElementById("tg-test-result");
  out.style.display = "block";
  out.innerHTML = `<div class="card" style="padding:14px;">Sending test message...</div>`;
  try {
    const res = await PP.api("/api/telegram/test", {
      method: "POST",
      body: JSON.stringify({ owner_id: ownerId }),
    });
    const ok = Boolean(res.sent);
    out.innerHTML = `
      <div class="card" style="border-left:5px solid ${ok ? "var(--emerald)" : "var(--gold)"};">
        <div class="card-title" style="margin-bottom:6px;">
          <span>${ok ? "✓ Telegram Test Delivered" : "SMS Preview Fallback"}</span>
          <span class="badge ${ok ? "badge-free" : "badge-warning"}">${PP.escapeHtml(res.status)}</span>
        </div>
        <p style="margin:0 0 8px; font-size:0.9rem; color:var(--ink-soft);">${PP.escapeHtml(res.message)}</p>
        ${res.sms_preview ? `<div class="sms-box">${PP.escapeHtml(res.sms_preview)}</div>` : ""}
      </div>
    `;
    PP.toast(ok ? "Test message sent!" : "Fallback SMS preview shown.");
  } catch (err) {
    out.innerHTML = `
      <div class="card" style="border-left:5px solid var(--crimson);">
        <strong style="color:var(--crimson);">Could not send test message</strong>
        <p style="margin:4px 0 0; font-size:0.88rem;">${PP.escapeHtml(err.message)}</p>
      </div>
    `;
  }
}

window.sendTestToOwner = sendTestToOwner;
document.addEventListener("DOMContentLoaded", () => {
  const btn = document.getElementById("tg-refresh-btn");
  if (btn) btn.addEventListener("click", loadTelegramPage);
  loadTelegramPage();
});
