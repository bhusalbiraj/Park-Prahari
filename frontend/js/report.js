// Weekly Municipality Hotspot Report logic

async function loadWeeklyReport() {
  try {
    const r = await PP.api("/api/report/weekly");
    const cfg = await PP.api("/api/config").catch(() => null);
    const bsStr = cfg ? ` · ${cfg.date_bs.bs_en} BS` : "";
    document.getElementById("report-meta").textContent =
      `Window: last ${r.window_days} days · Generated ${PP.formatTime(r.generated_at)} AD${bsStr} · Placeholder fine: NPR ${cfg ? cfg.default_fine_npr : 500} (demo)`;

    document.getElementById("r-total").textContent = r.totals.total;
    document.getElementById("r-approved").textContent = r.totals.approved;
    document.getElementById("r-cancelled").textContent = r.totals.cancelled;
    document.getElementById("r-pending").textContent = r.totals.pending;
    document.getElementById("r-rejected").textContent = r.totals.rejected;

    const maxTotal = Math.max(1, ...r.by_zone.map((z) => z.total_events || 0));
    document.getElementById("report-zones-body").innerHTML = r.by_zone
      .map((z) => {
        const pct = Math.round(((z.total_events || 0) / maxTotal) * 100);
        return `
          <tr>
            <td><strong>${PP.escapeHtml(z.code)}</strong> · ${PP.escapeHtml(z.name)}<br/><span style="font-size:0.78rem;color:var(--ink-muted);">${PP.escapeHtml(z.location)}</span></td>
            <td><span class="badge badge-${PP.escapeHtml(z.zone_type)}">${PP.zoneLabel(z.zone_type)}</span></td>
            <td><strong>${z.approved}</strong></td>
            <td>${z.total_events}</td>
            <td>
              <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
            </td>
          </tr>
        `;
      })
      .join("");

    const maxType = Math.max(1, ...r.by_type.map((t) => t.total || 0));
    document.getElementById("report-types-list").innerHTML = r.by_type
      .map(
        (t) => `
        <div>
          <div style="display:flex; justify-content:space-between; font-size:0.86rem; margin-bottom:4px;">
            <span class="badge badge-${PP.escapeHtml(t.zone_type)}">${PP.zoneLabel(t.zone_type)}</span>
            <strong>${t.approved} approved / ${t.total} total</strong>
          </div>
          <div class="bar-track"><div class="bar-fill" style="width:${Math.round((t.total / maxType) * 100)}%"></div></div>
        </div>
      `
      )
      .join("");

    const repeatsEl = document.getElementById("report-repeats-list");
    if (!r.repeat_offenders.length) {
      repeatsEl.textContent = "No repeat offenders (2+ approved violations) in mock data.";
    } else {
      repeatsEl.innerHTML = r.repeat_offenders
        .map(
          (o) => `
          <div style="display:flex; justify-content:space-between; align-items:center; padding:7px 0; border-bottom:1px solid var(--border);">
            <div>
              <span class="plate-chip" style="font-size:0.78rem;">${PP.escapeHtml(o.plate)}</span>
              <div style="font-size:0.76rem; color:var(--ink-muted); margin-top:2px;">${PP.escapeHtml(o.owner_name)}</div>
            </div>
            <span class="badge badge-repeat">${o.approved_count} approved</span>
          </div>
        `
        )
        .join("");
    }

    const topZone = r.by_zone[0];
    const fp = r.by_type.find((t) => t.zone_type === "footpath");
    const recs = [];
    if (topZone) {
      recs.push(`Prioritize signage and extra legal bays near ${topZone.name} (${topZone.approved} approved in 7 days).`);
    }
    if (fp && fp.total > 0) {
      recs.push(`Add footpath bollards and pedestrian markings where footpaths were blocked (${fp.total} events recorded).`);
    }
    recs.push(
      `${r.totals.cancelled} driver(s) moved within the grace period — showing warn-first reduces unnecessary fines.`
    );
    document.getElementById("report-recommendations").innerHTML = recs
      .map((line) => `<li>${PP.escapeHtml(line)}</li>`)
      .join("");
  } catch (err) {
    document.getElementById("report-zones-body").innerHTML =
      `<tr><td colspan="5" style="color:var(--crimson);">Error loading report: ${PP.escapeHtml(err.message)}</td></tr>`;
  }
}

document.addEventListener("DOMContentLoaded", loadWeeklyReport);
