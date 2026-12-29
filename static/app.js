(() => {
  const state = {
    data: null,
    mode: "strict", // "strict" | "inclusive"
    filter: "all",
    search: "",
    newestFirst: true,
    expandedIds: new Set(),
    showAll: false,
  };

  const DEFAULT_VISIBLE = 60;

  const TAG_META = {
    give_isk: { label: "give isk", cls: "tag-give" },
    gimme_isk: { label: "gimme isk", cls: "tag-gimme" },
    isk_variant: { label: "isk variant", cls: "tag-variant" },
    idoru_fine_explicit: { label: "idoru + fine", cls: "tag-fine" },
    idoru_fine_context: { label: "contextual fine", cls: "tag-ctx" },
    fined: { label: "fined", cls: "tag-fined" },
    wallet_raid: { label: "wallet raid", cls: "tag-wallet" },
    wallet_variant: { label: "wallet / corp cash", cls: "tag-wallet-var" },
    ymir_request: { label: "idoru wants Ymir", cls: "tag-ymir" },
    ymir_variant: { label: "Ymir variant", cls: "tag-ymir-var" },
    vargur_request: { label: "idoru wants Vargur", cls: "tag-vargur" },
    vargur_variant: { label: "Vargur variant", cls: "tag-vargur-var" },
  };

  const $ = (id) => document.getElementById(id);

  function escapeHtml(str) {
    return String(str)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function fmt(num) {
    return Number(num || 0).toLocaleString("en-US");
  }

  function highlightBody(body, searchTerm) {
    let html = escapeHtml(body);
    // Highlight ISK begging phrases
    html = html.replace(
      /\b((?:give|gimme|gib|gtive)(?:\s+(?:me|the|some|dank|us)){0,2}\s+isk(?:ies?|ie\.s)?|giv\s+eme\s+isk(?:ies?)?)\b/gi,
      '<mark class="hl-gold">$1</mark>'
    );
    // Highlight fine / fined / idoru
    html = html.replace(/\b(fined|fines|fining|fine)\b/gi, '<mark class="hl-lav">$1</mark>');
    // Highlight corp wallet raid terms
    html = html.replace(
      /\b(corp\s+wallet|raid(?:ing|ed|s)?|radi|pil[fg]er(?:ing|ed)?|pillag(?:e|ing|ed)|ransack(?:ing|ed)?|corp\s+(?:cash|funds?|isk))\b/gi,
      '<mark class="hl-coral">$1</mark>'
    );
    // Highlight ship requests
    html = html.replace(/\b(ymirs?)\b/gi, '<mark class="hl-sky">$1</mark>');
    html = html.replace(/\b(vargurs?)\b/gi, '<mark class="hl-green">$1</mark>');
    if (searchTerm) {
      const safe = searchTerm.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      try {
        html = html.replace(
          new RegExp(`(${safe})(?![^<]*>)`, "gi"),
          '<mark class="hl-search">$1</mark>'
        );
      } catch (_) {
        // ignore invalid regex fragments
      }
    }
    return html;
  }

  function formatMonthLabel(ym) {
    const [y, m] = ym.split("-");
    const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return `${names[Number(m) - 1] || m} '${y.slice(2)}`;
  }

  function showTooltip(evt, title, rows) {
    const tt = $("tooltip");
    tt.innerHTML =
      `<div class="tt-title">${escapeHtml(title)}</div>` +
      rows
        .map(
          (r) =>
            `<div class="tt-row"><span style="color:${r.color}">${escapeHtml(r.label)}</span><strong>${escapeHtml(r.value)}</strong></div>`
        )
        .join("");
    tt.hidden = false;
    const pad = 14;
    let x = evt.clientX + pad;
    let y = evt.clientY + pad;
    const rect = tt.getBoundingClientRect();
    if (x + rect.width > window.innerWidth - 10) x = evt.clientX - rect.width - pad;
    if (y + rect.height > window.innerHeight - 10) y = evt.clientY - rect.height - pad;
    tt.style.left = `${x}px`;
    tt.style.top = `${y}px`;
  }

  function hideTooltip() {
    $("tooltip").hidden = true;
  }

  function shortSourceLabel(meta) {
    const raw = meta.source_label || meta.log_dir || "";
    if (!raw) return "Unknown source";
    if (meta.source_type === "upload") return raw;
    const trimmed = raw.replace(/\/+$/, "");
    const parts = trimmed.split("/");
    return parts[parts.length - 1] || trimmed;
  }

  function renderMeta() {
    const { meta } = state.data;
    const srcEl = $("meta-source");
    const refreshBtn = $("refresh-btn");
    if (meta.needs_source) {
      srcEl.textContent = "Source: Not selected";
      srcEl.title = "";
      srcEl.classList.remove("custom");
      $("subtitle").textContent = 'No log source loaded yet — click "Choose Log" to pick HTML log file(s) or a folder.';
      $("meta-files").textContent = "0 HTML logs";
      $("meta-dedupe").textContent = "0 unique msgs";
      $("meta-range").textContent = "—";
      $("footer-updated").textContent = "Waiting for log selection";
      refreshBtn.textContent = "Rescan Logs";
      refreshBtn.disabled = true;
      return;
    }
    refreshBtn.disabled = false;
    const start = (meta.date_start || "").slice(0, 10);
    const end = (meta.date_end || "").slice(0, 10);
    const srcShort = shortSourceLabel(meta);
    const srcPrefix = meta.source_type === "file" ? "File" : meta.source_type === "upload" ? "Selected" : "Folder";
    srcEl.textContent = `${srcPrefix}: ${srcShort}`;
    srcEl.title = meta.source_label || meta.log_dir || "";
    srcEl.classList.toggle("custom", meta.has_default_source && meta.is_default_source === false);
    const fileNoun = meta.file_count === 1 ? "HTML log" : "HTML logs";
    $("subtitle").textContent = start && end
      ? `${fmt(meta.lavender_messages)} unique messages by Lavender across ${meta.span_weeks} weeks (${start} to ${end}).`
      : `${fmt(meta.lavender_messages)} unique messages by Lavender found in the selected log source.`;
    $("meta-files").textContent = `${fmt(meta.file_count)} ${fileNoun}`;
    $("meta-dedupe").textContent = `${fmt(meta.unique_messages)} unique msgs (${fmt(meta.duplicates_removed)} backlog dups removed)`;
    $("meta-range").textContent = start && end ? `${start} → ${end}` : "—";
    $("footer-updated").textContent = `Last scanned: ${meta.generated_at}`;
    refreshBtn.textContent = meta.source_type === "upload" ? "Re-analyze" : "Rescan Logs";
  }

  function renderKPIs() {
    const { meta, summary } = state.data;
    const { isk, fine, wallet } = summary;
    const isInc = state.mode === "inclusive";

    // ISK card
    const iskTotal = isInc ? isk.inclusive_total_msgs : isk.strict_total_msgs;
    const iskPct = isInc ? isk.pct_of_lavender_inclusive : isk.pct_of_lavender_strict;
    const iskPerWk = meta.span_weeks ? (iskTotal / meta.span_weeks).toFixed(1) : "0";
    $("isk-mode-badge").textContent = isInc ? "Inclusive" : "Exact";
    $("kpi-isk-total").textContent = fmt(iskTotal);
    $("kpi-isk-rate").textContent = `${iskPct}% of Lavender's messages · ~${iskPerWk}/week`;
    $("kpi-isk-breakdown").innerHTML = [
      `<span class="mini-stat">give isk <strong>${fmt(isk.give_isk_msgs)}</strong></span>`,
      `<span class="mini-stat">gimme isk <strong>${fmt(isk.gimme_isk_msgs)}</strong></span>`,
      `<span class="mini-stat">iskies/variants <strong>+${fmt(isk.variant_isk_msgs)}</strong></span>`,
    ].join("");

    // Fine card
    const fineTotal = isInc ? fine.inclusive_total_msgs : fine.explicit_msgs;
    const finePct = isInc ? fine.pct_of_lavender_inclusive : fine.pct_of_lavender_explicit;
    const finePerWk = meta.span_weeks ? (fineTotal / meta.span_weeks).toFixed(1) : "0";
    const finedCount = isInc
      ? fine.explicit_fined_msgs + fine.contextual_fined_msgs
      : fine.explicit_fined_msgs;
    $("fine-mode-badge").textContent = isInc ? "Incl. context" : "Explicit";
    $("kpi-fine-total").textContent = fmt(fineTotal);
    $("kpi-fine-rate").textContent = `${finePct}% of Lavender's messages · ~${finePerWk}/week`;
    $("kpi-fine-breakdown").innerHTML = [
      `<span class="mini-stat">explicit idoru <strong>${fmt(fine.explicit_msgs)}</strong></span>`,
      `<span class="mini-stat">contextual <strong>+${fmt(fine.contextual_msgs)}</strong></span>`,
      `<span class="mini-stat">"fined" <strong>${fmt(finedCount)}</strong></span>`,
    ].join("");

    // Corp Wallet Raid card
    const walletTotal = isInc ? wallet.inclusive_total_msgs : wallet.strict_total_msgs;
    const walletPct = isInc ? wallet.pct_of_lavender_inclusive : wallet.pct_of_lavender_strict;
    const walletPerWk = meta.span_weeks ? (walletTotal / meta.span_weeks).toFixed(1) : "0";
    $("wallet-mode-badge").textContent = isInc ? "Incl. variants" : "Explicit";
    $("kpi-wallet-total").textContent = fmt(walletTotal);
    $("kpi-wallet-rate").textContent = `${walletPct}% of Lavender's messages · ~${walletPerWk}/week`;
    $("kpi-wallet-breakdown").innerHTML = [
      `<span class="mini-stat">"raid/radi" <strong>${fmt(wallet.raid_word_msgs)}</strong></span>`,
      `<span class="mini-stat">rob/steal/pilfer <strong>${fmt(wallet.other_strict_msgs)}</strong></span>`,
      `<span class="mini-stat">variants <strong>+${fmt(wallet.variant_msgs)}</strong></span>`,
    ].join("");

    // Ship request cards (shares are of idoru's messages, not Lavender's)
    ["ymir", "vargur"].forEach((ship) => {
      const req = summary[ship];
      const total = isInc ? req.inclusive_total_msgs : req.strict_total_msgs;
      const pct = isInc ? req.pct_of_idoru_inclusive : req.pct_of_idoru_strict;
      const perWk = meta.span_weeks ? (total / meta.span_weeks).toFixed(1) : "0";
      $(`${ship}-mode-badge`).textContent = isInc ? "Incl. variants" : "Explicit";
      $(`kpi-${ship}-total`).textContent = fmt(total);
      $(`kpi-${ship}-rate`).textContent = `${pct}% of idoru's messages · ~${perWk}/week`;
      $(`kpi-${ship}-breakdown`).innerHTML = [
        `<span class="mini-stat">gib/give <strong>${fmt(req.give_msgs)}</strong></span>`,
        `<span class="mini-stat">"where are my" <strong>${fmt(req.where_msgs)}</strong></span>`,
        `<span class="mini-stat">variants <strong>+${fmt(req.variant_msgs)}</strong></span>`,
      ].join("");
    });

    // Activity card
    const lavShare = meta.unique_messages
      ? ((meta.lavender_messages / meta.unique_messages) * 100).toFixed(1)
      : "0";
    $("kpi-lav-msgs").textContent = fmt(meta.lavender_messages);
    $("kpi-lav-meta").textContent = `${lavShare}% of all ${fmt(meta.unique_messages)} unique room messages`;
    $("kpi-lav-breakdown").innerHTML = [
      `<span class="mini-stat">idoru msgs <strong>${fmt(meta.idoru_messages)}</strong></span>`,
      `<span class="mini-stat">both in 1 line <strong>${fmt(summary.both_isk_and_fine_msgs)}</strong></span>`,
      `<span class="mini-stat">excl. "fine" <strong>${fmt(fine.ordinary_fine_excluded)}</strong></span>`,
    ].join("");
  }

  function renderMonthlyChart() {
    const monthly = state.data.monthly || [];
    const isInc = state.mode === "inclusive";
    const container = $("monthly-chart");
    if (!monthly.length) {
      container.innerHTML = `<div class="hint">No monthly data available.</div>`;
      return;
    }

    const W = 620;
    const H = 225;
    const pad = { top: 14, right: 12, bottom: 34, left: 32 };
    const innerW = W - pad.left - pad.right;
    const innerH = H - pad.top - pad.bottom;

    const rows = monthly.map((m) => ({
      month: m.month,
      label: formatMonthLabel(m.month),
      isk: m.give_isk + m.gimme_isk + (isInc ? m.isk_variant : 0),
      fine: m.idoru_fine_explicit + (isInc ? m.idoru_fine_context : 0),
      wallet: (m.wallet_raid_strict || 0) + (isInc ? m.wallet_raid_variant || 0 : 0),
      ymir: m.ymir_strict + (isInc ? m.ymir_variant : 0),
      vargur: m.vargur_strict + (isInc ? m.vargur_variant : 0),
    }));

    const maxVal = Math.max(4, ...rows.map((r) => Math.max(r.isk, r.fine, r.wallet, r.ymir, r.vargur)));
    const yMax = Math.ceil(maxVal / 5) * 5;
    const groupW = innerW / rows.length;
    const gap = 3;
    const barW = Math.min(18, Math.max(5, (groupW * 0.78 - gap * 4) / 5));
    const totalGroupBarW = barW * 5 + gap * 4;

    const gridSteps = 4;
    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Monthly ISK begs, idoru fines, corp wallet raids, and Ymir and Vargur requests">`;
    for (let i = 0; i <= gridSteps; i++) {
      const val = Math.round((yMax / gridSteps) * i);
      const y = pad.top + innerH - (val / yMax) * innerH;
      svg += `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="#252a3d" stroke-width="1" stroke-dasharray="${i === 0 ? "none" : "3 3"}"/>`;
      svg += `<text x="${pad.left - 8}" y="${y + 4}" text-anchor="end" fill="#666d85" font-size="11">${val}</text>`;
    }

    rows.forEach((r, idx) => {
      const cx = pad.left + groupW * idx + groupW / 2;
      const startX = cx - totalGroupBarW / 2;
      const iskH = (r.isk / yMax) * innerH;
      const fineH = (r.fine / yMax) * innerH;
      const walletH = (r.wallet / yMax) * innerH;
      const ymirH = (r.ymir / yMax) * innerH;
      const vargurH = (r.vargur / yMax) * innerH;
      const iskX = startX;
      const fineX = startX + barW + gap;
      const walletX = startX + (barW + gap) * 2;
      const ymirX = startX + (barW + gap) * 3;
      const vargurX = startX + (barW + gap) * 4;

      svg += `<g class="bar-hover" data-idx="${idx}">`;
      svg += `<rect x="${cx - groupW / 2}" y="${pad.top}" width="${groupW}" height="${innerH}" fill="transparent"/>`;
      svg += `<rect x="${iskX}" y="${pad.top + innerH - iskH}" width="${barW}" height="${Math.max(iskH, r.isk ? 2 : 0)}" rx="3" fill="#f5c451"/>`;
      svg += `<rect x="${fineX}" y="${pad.top + innerH - fineH}" width="${barW}" height="${Math.max(fineH, r.fine ? 2 : 0)}" rx="3" fill="#b794f4"/>`;
      svg += `<rect x="${walletX}" y="${pad.top + innerH - walletH}" width="${barW}" height="${Math.max(walletH, r.wallet ? 2 : 0)}" rx="3" fill="#fb7185"/>`;
      svg += `<rect x="${ymirX}" y="${pad.top + innerH - ymirH}" width="${barW}" height="${Math.max(ymirH, r.ymir ? 2 : 0)}" rx="3" fill="#38bdf8"/>`;
      svg += `<rect x="${vargurX}" y="${pad.top + innerH - vargurH}" width="${barW}" height="${Math.max(vargurH, r.vargur ? 2 : 0)}" rx="3" fill="#22c55e"/>`;
      svg += `<text x="${cx}" y="${H - 12}" text-anchor="middle" fill="#8f96ae" font-size="11">${escapeHtml(r.label)}</text>`;
      svg += `</g>`;
    });
    svg += `</svg>`;
    container.innerHTML = svg;

    container.querySelectorAll(".bar-hover").forEach((el) => {
      const r = rows[Number(el.dataset.idx)];
      el.addEventListener("mousemove", (evt) => {
        showTooltip(evt, r.label, [
          { label: "ISK begs", value: `${r.isk}`, color: "#f5c451" },
          { label: "Idoru fines", value: `${r.fine}`, color: "#b794f4" },
          { label: "Wallet raids", value: `${r.wallet}`, color: "#fb7185" },
          { label: "Ymir requests", value: `${r.ymir}`, color: "#38bdf8" },
          { label: "Vargur requests", value: `${r.vargur}`, color: "#22c55e" },
        ]);
      });
      el.addEventListener("mouseleave", hideTooltip);
    });
  }

  function renderHourlyChart() {
    const container = $("hourly-chart");
    const isInc = state.mode === "inclusive";
    const events = state.data.events || [];
    const isk = new Array(24).fill(0);
    const fine = new Array(24).fill(0);
    const wallet = new Array(24).fill(0);
    const ymir = new Array(24).fill(0);
    const vargur = new Array(24).fill(0);

    events.forEach((ev) => {
      const hitIsk = isInc ? ev.inclusive_isk : ev.strict_isk;
      const hitFine = isInc ? ev.inclusive_fine : ev.strict_fine;
      const hitWallet = isInc ? ev.inclusive_wallet : ev.strict_wallet;
      if (hitIsk) isk[ev.hour] += 1;
      if (hitFine) fine[ev.hour] += 1;
      if (hitWallet) wallet[ev.hour] += 1;
      if (isInc ? ev.inclusive_ymir : ev.strict_ymir) ymir[ev.hour] += 1;
      if (isInc ? ev.inclusive_vargur : ev.strict_vargur) vargur[ev.hour] += 1;
    });

    const W = 450;
    const H = 225;
    const pad = { top: 14, right: 10, bottom: 34, left: 28 };
    const innerW = W - pad.left - pad.right;
    const innerH = H - pad.top - pad.bottom;

    const totals = isk.map((v, i) => v + fine[i] + wallet[i] + ymir[i] + vargur[i]);
    const maxVal = Math.max(2, ...totals);
    const stepW = innerW / 24;
    const barW = Math.max(6, stepW * 0.68);

    let svg = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Hourly distribution of ISK begs, fines, corp wallet raids, and Ymir and Vargur requests">`;
    for (let i = 0; i <= 2; i++) {
      const val = Math.round((maxVal / 2) * i);
      const y = pad.top + innerH - (val / maxVal) * innerH;
      svg += `<line x1="${pad.left}" y1="${y}" x2="${W - pad.right}" y2="${y}" stroke="#252a3d" stroke-width="1" stroke-dasharray="${i === 0 ? "none" : "3 3"}"/>`;
      svg += `<text x="${pad.left - 6}" y="${y + 4}" text-anchor="end" fill="#666d85" font-size="11">${val}</text>`;
    }

    for (let h = 0; h < 24; h++) {
      const x = pad.left + h * stepW + (stepW - barW) / 2;
      const iskH = (isk[h] / maxVal) * innerH;
      const fineH = (fine[h] / maxVal) * innerH;
      const walletH = (wallet[h] / maxVal) * innerH;
      const ymirH = (ymir[h] / maxVal) * innerH;
      const vargurH = (vargur[h] / maxVal) * innerH;
      svg += `<g class="bar-hover" data-hour="${h}">`;
      svg += `<rect x="${pad.left + h * stepW}" y="${pad.top}" width="${stepW}" height="${innerH}" fill="transparent"/>`;
      svg += `<rect x="${x}" y="${pad.top + innerH - iskH}" width="${barW}" height="${iskH}" rx="2" fill="#f5c451"/>`;
      svg += `<rect x="${x}" y="${pad.top + innerH - iskH - fineH}" width="${barW}" height="${fineH}" rx="2" fill="#b794f4"/>`;
      svg += `<rect x="${x}" y="${pad.top + innerH - iskH - fineH - walletH}" width="${barW}" height="${walletH}" rx="2" fill="#fb7185"/>`;
      svg += `<rect x="${x}" y="${pad.top + innerH - iskH - fineH - walletH - ymirH}" width="${barW}" height="${ymirH}" rx="2" fill="#38bdf8"/>`;
      svg += `<rect x="${x}" y="${pad.top + innerH - iskH - fineH - walletH - ymirH - vargurH}" width="${barW}" height="${vargurH}" rx="2" fill="#22c55e"/>`;
      if (h % 3 === 0) {
        svg += `<text x="${x + barW / 2}" y="${H - 12}" text-anchor="middle" fill="#8f96ae" font-size="10.5">${String(h).padStart(2, "0")}</text>`;
      }
      svg += `</g>`;
    }
    svg += `</svg>`;
    container.innerHTML = svg;

    container.querySelectorAll(".bar-hover").forEach((el) => {
      const h = Number(el.dataset.hour);
      const label = `${String(h).padStart(2, "0")}:00 – ${String(h).padStart(2, "0")}:59`;
      el.addEventListener("mousemove", (evt) => {
        showTooltip(evt, label, [
          { label: "ISK begs", value: `${isk[h]}`, color: "#f5c451" },
          { label: "Idoru fines", value: `${fine[h]}`, color: "#b794f4" },
          { label: "Wallet raids", value: `${wallet[h]}`, color: "#fb7185" },
          { label: "Ymir requests", value: `${ymir[h]}`, color: "#38bdf8" },
          { label: "Vargur requests", value: `${vargur[h]}`, color: "#22c55e" },
        ]);
      });
      el.addEventListener("mouseleave", hideTooltip);
    });
  }

  function getFilteredEvents() {
    const isInc = state.mode === "inclusive";
    const q = state.search.trim().toLowerCase();
    let list = (state.data.events || []).filter((ev) => {
      if (state.filter === "all") {
        const matchesMode = isInc
          ? ev.inclusive_isk || ev.inclusive_fine || ev.inclusive_wallet || ev.inclusive_ymir || ev.inclusive_vargur
          : ev.strict_isk || ev.strict_fine || ev.strict_wallet || ev.strict_ymir || ev.strict_vargur;
        if (!matchesMode) return false;
      } else {
        if (!ev.categories.includes(state.filter)) return false;
      }
      if (q) {
        const hay = `${ev.ts} ${ev.body} ${ev.categories.join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (!state.newestFirst) {
      list = list.slice().reverse();
    }
    return list;
  }

  function renderTable() {
    const filtered = getFilteredEvents();
    const tbody = $("events-tbody");
    $("table-count").textContent = fmt(filtered.length);

    if (!filtered.length) {
      tbody.innerHTML = `<tr><td colspan="3" class="empty-cell">No messages match this filter.</td></tr>`;
      $("showing-label").textContent = "Showing 0 messages";
      $("show-more-btn").hidden = true;
      return;
    }

    const visible = state.showAll ? filtered : filtered.slice(0, DEFAULT_VISIBLE);
    const searchTerm = state.search.trim();

    tbody.innerHTML = visible
      .map((ev) => {
        const tags = ev.categories
          .map((cat) => {
            const meta = TAG_META[cat] || { label: cat, cls: "tag-ctx" };
            return `<span class="tag ${meta.cls}">${escapeHtml(meta.label)}</span>`;
          })
          .join("");
        const expanded = state.expandedIds.has(ev.id);
        let rowHtml = `
          <tr class="event-row" data-id="${ev.id}">
            <td class="ts-cell">${escapeHtml(ev.ts)}</td>
            <td><div class="tag-list">${tags}</div></td>
            <td>${highlightBody(ev.body, searchTerm)}</td>
          </tr>
        `;
        if (expanded) {
          const ctxHtml = ev.context
            .map(
              (c) => `
                <div class="ctx-line ${c.is_target ? "target" : ""}">
                  <span class="ctx-ts">${escapeHtml(c.ts)}</span>
                  <span class="ctx-sender">${escapeHtml(c.sender)}</span>
                  <span>${escapeHtml(c.body)}</span>
                </div>
              `
            )
            .join("");
          rowHtml += `
            <tr class="context-row">
              <td colspan="3">
                <div class="context-box">
                  ${ctxHtml}
                  <div class="ctx-file">source: ${escapeHtml(ev.file)}</div>
                </div>
              </td>
            </tr>
          `;
        }
        return rowHtml;
      })
      .join("");

    tbody.querySelectorAll("tr.event-row").forEach((tr) => {
      tr.addEventListener("click", () => {
        const id = Number(tr.dataset.id);
        if (state.expandedIds.has(id)) state.expandedIds.delete(id);
        else state.expandedIds.add(id);
        renderTable();
      });
    });

    $("showing-label").textContent = `Showing ${fmt(visible.length)} of ${fmt(filtered.length)} messages`;
    const moreBtn = $("show-more-btn");
    if (filtered.length > DEFAULT_VISIBLE) {
      moreBtn.hidden = false;
      moreBtn.textContent = state.showAll ? `Show first ${DEFAULT_VISIBLE}` : `Show all ${fmt(filtered.length)}`;
    } else {
      moreBtn.hidden = true;
    }
  }

  function renderExcluded() {
    const items = state.data.ordinary_fine_excluded || [];
    $("excluded-count").textContent = fmt(items.length);
    $("excluded-list").innerHTML = items.length
      ? items
          .map(
            (x) =>
              `<li><span class="ex-ts">${escapeHtml(x.ts)}</span><span>${escapeHtml(x.body)}</span></li>`
          )
          .join("")
      : `<li style="color:#666d85">None excluded.</li>`;
  }

  function renderAll() {
    if (!state.data) return;
    renderMeta();
    renderKPIs();
    renderMonthlyChart();
    renderHourlyChart();
    renderTable();
    renderExcluded();
  }

  function exportCsv() {
    if (!state.data) return;
    const rows = getFilteredEvents();
    const esc = (v) => `"${String(v).replace(/"/g, '""')}"`;
    const lines = [
      ["timestamp", "sender", "categories", "message", "file"].join(","),
      ...rows.map((r) =>
        [esc(r.ts), esc(r.sender), esc(r.categories.join("|")), esc(r.body), esc(r.file)].join(",")
      ),
    ];
    const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `lavender-tracker-${state.mode}-${state.filter}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function loadData(refresh = false) {
    const btn = $("refresh-btn");
    const banner = $("error-banner");
    btn.disabled = true;
    btn.textContent = refresh ? "Scanning…" : "Loading…";
    banner.hidden = true;

    try {
      const res = await fetch(refresh ? "/api/data?refresh=1" : "/api/data");
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || `HTTP ${res.status}`);
      state.data = json;
      renderAll();
    } catch (err) {
      banner.hidden = false;
      banner.textContent = `Could not load chat logs: ${err.message}`;
    } finally {
      const needsSource = Boolean(state.data?.meta?.needs_source);
      btn.disabled = needsSource;
      const isUpload = state.data?.meta?.source_type === "upload";
      btn.textContent = isUpload ? "Re-analyze" : "Rescan Logs";
    }
  }

  function setSourceStatus(message, isError = false) {
    const el = $("source-status");
    if (!message) {
      el.hidden = true;
      el.textContent = "";
      el.classList.remove("error");
      return;
    }
    el.hidden = false;
    el.textContent = message;
    el.classList.toggle("error", isError);
  }

  function setSourceBusy(busy) {
    $("load-path-btn").disabled = busy;
    $("reset-source-btn").disabled = busy;
    $("log-file-input").disabled = busy;
    $("log-dir-input").disabled = busy;
  }

  function openSourceModal() {
    const meta = state.data?.meta;
    if (meta && meta.source_type !== "upload" && meta.source_type !== "none") {
      $("log-path-input").value = meta.source_label || meta.log_dir || "";
    }
    $("reset-source-btn").hidden = !meta?.has_default_source;
    $("reset-source-btn").disabled = !meta?.has_default_source || Boolean(meta?.is_default_source);
    setSourceStatus("");
    $("source-modal").hidden = false;
  }

  function closeSourceModal() {
    $("source-modal").hidden = true;
    setSourceStatus("");
    $("log-file-input").value = "";
    $("log-dir-input").value = "";
  }

  async function applySourceRequest(payload, statusText) {
    setSourceBusy(true);
    setSourceStatus(statusText);
    try {
      const res = await fetch("/api/source", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.error || `HTTP ${res.status}`);
      state.data = json;
      state.expandedIds.clear();
      state.showAll = false;
      renderAll();
      closeSourceModal();
    } catch (err) {
      setSourceStatus(err.message || "Failed to load selected log source.", true);
    } finally {
      setSourceBusy(false);
    }
  }

  async function handlePickedFiles(fileList, isDirectory) {
    const allFiles = Array.from(fileList || []);
    const htmlFiles = allFiles.filter((f) => /\.(html|htm)$/i.test(f.name));
    if (!htmlFiles.length) {
      setSourceStatus("No .html or .htm log files found in your selection.", true);
      return;
    }

    let label = "";
    if (isDirectory && htmlFiles[0].webkitRelativePath) {
      label = htmlFiles[0].webkitRelativePath.split("/")[0] || "Selected folder";
    } else if (htmlFiles.length === 1) {
      label = htmlFiles[0].name;
    } else {
      label = `${htmlFiles.length} selected files`;
    }

    setSourceBusy(true);
    setSourceStatus(`Reading ${fmt(htmlFiles.length)} ${htmlFiles.length === 1 ? "file" : "files"}…`);
    try {
      const files = await Promise.all(
        htmlFiles.map(async (f) => ({
          name: f.name,
          content: await f.text(),
        }))
      );
      await applySourceRequest({ files, label }, `Analyzing ${fmt(files.length)} ${files.length === 1 ? "file" : "files"}…`);
    } catch (err) {
      setSourceStatus(`Could not read selected files: ${err.message}`, true);
      setSourceBusy(false);
    }
  }

  // Wire controls
  document.querySelectorAll(".seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.mode = btn.dataset.mode;
      document.querySelectorAll(".seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      renderKPIs();
      renderMonthlyChart();
      renderHourlyChart();
      renderTable();
    });
  });

  document.querySelectorAll("#filter-bar .chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      state.filter = chip.dataset.filter;
      state.showAll = false;
      document.querySelectorAll("#filter-bar .chip").forEach((c) => c.classList.toggle("active", c === chip));
      renderTable();
    });
  });

  $("search-input").addEventListener("input", (e) => {
    state.search = e.target.value;
    state.showAll = false;
    renderTable();
  });

  $("sort-btn").addEventListener("click", () => {
    state.newestFirst = !state.newestFirst;
    $("sort-btn").textContent = state.newestFirst ? "Newest first ↓" : "Oldest first ↑";
    renderTable();
  });

  $("show-more-btn").addEventListener("click", () => {
    state.showAll = !state.showAll;
    renderTable();
  });

  $("refresh-btn").addEventListener("click", () => loadData(true));
  $("export-btn").addEventListener("click", exportCsv);
  $("choose-log-btn").addEventListener("click", openSourceModal);
  $("close-source-btn").addEventListener("click", closeSourceModal);
  $("cancel-source-btn").addEventListener("click", closeSourceModal);
  $("source-modal").addEventListener("click", (e) => {
    if (e.target === $("source-modal")) closeSourceModal();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && !$("source-modal").hidden) closeSourceModal();
  });
  $("log-file-input").addEventListener("change", (e) => handlePickedFiles(e.target.files, false));
  $("log-dir-input").addEventListener("change", (e) => handlePickedFiles(e.target.files, true));
  $("load-path-btn").addEventListener("click", () => {
    const path = $("log-path-input").value.trim();
    if (!path) {
      setSourceStatus("Enter a path to an .html log file or log folder.", true);
      return;
    }
    applySourceRequest({ path }, "Scanning path…");
  });
  $("log-path-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter") $("load-path-btn").click();
  });
  $("reset-source-btn").addEventListener("click", () => {
    applySourceRequest({ action: "reset" }, "Loading default logs…");
  });

  loadData(false);
})();
