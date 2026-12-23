// Demo Mode simulate-detection panel for officer.html

async function initSimulatePanel() {
  const plateSelect = document.getElementById("sim-plate-select");
  const zoneSelect = document.getElementById("sim-zone-select");
  const btn = document.getElementById("sim-submit-btn");
  if (!plateSelect || !zoneSelect || !btn) return;

  try {
    const [owners, zones] = await Promise.all([
      PP.api("/api/owners"),
      PP.api("/api/zones"),
    ]);
    plateSelect.innerHTML = owners
      .map(
        (o) =>
          `<option value="${PP.escapeHtml(o.plate)}">${PP.escapeHtml(o.plate)} — ${PP.escapeHtml(o.full_name.replace(" (Mock)", ""))} (${o.approved_violations} prior)</option>`
      )
      .join("");
    zoneSelect.innerHTML = zones
      .map((z) => {
        const tag = z.zone_type === "ambulance_lane" ? "INSTANT 0s" : `${z.zone_type}, ${z.warn_seconds}s`;
        return `<option value="${PP.escapeHtml(z.code)}">${PP.escapeHtml(z.code)} · ${PP.escapeHtml(z.name)} (${tag})</option>`;
      })
      .join("");
  } catch (err) {
    console.error("simulate panel init failed:", err);
  }

  btn.addEventListener("click", async () => {
    const plate = plateSelect.value || "BA 01 PA 1001";
    const zone_code = zoneSelect.value || "Z1";
    const escalate_immediately = document.getElementById("sim-instant-check").checked;
    btn.disabled = true;
    btn.textContent = "Simulating...";
    try {
      const v = await PP.api("/api/violations/simulate", {
        method: "POST",
        body: JSON.stringify({ plate, zone_code, escalate_immediately }),
      });
      PP.toast(`Simulated #${v.id} (${v.zone_code}) -> ${PP.statusLabel(v.status)}`);
      // Jump to Warning tab if it started a countdown, otherwise stay/refresh Pending
      const targetTab = v.status === "warning" ? "warning" : "pending";
      const tabBtn = document.querySelector(`#status-tabs .tab-btn[data-status="${targetTab}"]`);
      if (tabBtn) tabBtn.click();
      if (typeof window.refreshOfficerAll === "function") {
        await window.refreshOfficerAll();
      }
    } catch (err) {
      PP.toast(`Simulation error: ${err.message}`);
    } finally {
      btn.disabled = false;
      btn.textContent = "Simulate Detection";
    }
  });
}

document.addEventListener("DOMContentLoaded", initSimulatePanel);
