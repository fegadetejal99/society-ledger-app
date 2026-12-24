    async function init() {
      const hasSociety = await loadSocieties();
      if (!hasSociety) return;
      await refreshAuth();
      months = await api("/api/months");
      const sel = document.getElementById("monthSelect");
      const names = lang === "en" ? MONTHS_EN : MONTHS_MR;
      sel.innerHTML = months.map((m) => `<option value="${m.id}">${names[m.month]} ${m.year}</option>`).join("");
      sel.onchange = () => loadMonth(Number(sel.value));
      if (months.length > 0) {
        document.body.classList.remove("no-months");
        document.getElementById("emptyMonthView").classList.add("hidden");
        await loadMonth(months[0].id);
      } else {
        currentMonthId = null;
        currentSheet = null;
        document.body.classList.add("no-months");
        document.getElementById("emptyMonthView").classList.remove("hidden");
        applyStaticTranslations();
      }
    }

    async function loadMonth(id) {
      currentMonthId = id;
      document.getElementById("monthSelect").value = String(id);
      currentSheet = await api(`/api/months/${id}`);
      renderAll();
    }

    function renderAll() {
      const s = currentSheet.settings;
      const m = currentSheet.month;
      const sum = currentSheet.summary;
      const mName = lang === "en" ? MONTHS_EN[m.month] : MONTHS_MR[m.month];
      const title = lang === "en" ? s.society_name : (s.society_name_local || s.society_name);

      document.title = title;
      applyStaticTranslations();
      document.getElementById("sheetTitle").textContent = t("tabMembers");
      document.getElementById("sheetMeta").textContent = lang === "en"
        ? `${mName} ${m.year} · ${s.monthly_interest_rate_pct}%/mo (${s.interest_basis}) · Fine ${s.currency}${s.fine_per_day}/day after day ${s.due_day}`
        : `${mName} ${m.year} · ${s.monthly_interest_rate_pct}%/महिना (${s.interest_basis === "closing" ? "अखेरची बाकी" : "मागील बाकी"}) · दंड ${s.currency}${s.fine_per_day}/दिवस (तारीख ${s.due_day} नंतर)`;
      document.getElementById("mainTabMembers").textContent = `${t("tabMembers")} (${sum.member_count})`;
      document.getElementById("mainTabLoans").textContent =
        t("loansTabCount").replace("{c}", currentSheet.loans.length);
      document.getElementById("mainTabCash").textContent = t("tabCash");
      document.getElementById("cashCardTitle").textContent = t("cashTitle");
      document.getElementById("collectionCardTitle").textContent = t("collectionTitle");
      document.getElementById("loansCardTitle").textContent = t("loansTitle");

      document.getElementById("rolloverBtn").classList.toggle("hidden", readOnly() || m.status === "CLOSED");
      const undoRolloverBtn = document.getElementById("undoRolloverBtn");
      undoRolloverBtn.textContent = t("undoRollover");
      undoRolloverBtn.classList.toggle("hidden", readOnly() || !currentSheet.can_undo_rollover);
      document.getElementById("editCashBtn").classList.toggle("hidden", readOnly());
      document.getElementById("railEditCashBtn").classList.toggle("hidden", readOnly());
      document.getElementById("addLoanBtn").classList.toggle("hidden", readOnly());

      const paidPct = sum.member_count > 0 ? Math.round((sum.paid_members / sum.member_count) * 100) : 0;
      document.getElementById("workspaceMeta").innerHTML = `
        <span class="meta-pill">${mName} ${m.year}</span>
        <span class="meta-pill">${s.monthly_interest_rate_pct}% / ${lang === "en" ? "mo" : "महिना"}</span>
        <span class="meta-pill">${s.currency}${s.fine_per_day}/${lang === "en" ? "day fine" : "दिवस दंड"} · ${lang === "en" ? "Due" : "अंतिम तारीख"} ${s.due_day}</span>
      `;

      document.getElementById("statsRow").innerHTML = `
        <div class="stat primary">
          <div class="stat-top">
            <span class="label">${t("kpiClosing")}</span>
            <span class="stat-icon" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="6" width="20" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/></svg></span>
          </div>
          <div class="val">${fmt(sum.closing_cash)}</div>
          <div class="sub">${m.status === "CLOSED" ? t("monthClosed") : t("currentMonth")} · ${t("openCash")}: ${fmt(sum.opening_cash)}</div>
        </div>
        <div class="stat">
          <div class="stat-top">
            <span class="label">${t("kpiCollection")}</span>
            <span class="stat-icon" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3v12"/><path d="m7 10 5 5 5-5"/><path d="M5 20h14"/></svg></span>
          </div>
          <div class="val">${fmt(sum.total_collected)}</div>
          <div class="kpi-progress"><span style="width:${paidPct}%"></span></div>
          <div class="sub">${sum.paid_members} ${t("ofPaid").replace("{t}", sum.member_count)} (${paidPct}%)</div>
        </div>
        <div class="stat">
          <div class="stat-top">
            <span class="label">${t("kpiLoans")}</span>
            <span class="stat-icon" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M7 17 17 7"/><path d="M8 7h9v9"/></svg></span>
          </div>
          <div class="val">${fmt(sum.loans_disbursed)}</div>
          <div class="sub">${t("loansPendingSub").replace("{c}", currentSheet.loans.length).replace("{p}", fmt(sum.total_outstanding_loans))}</div>
        </div>
        <div class="stat">
          <div class="stat-top">
            <span class="label">${t("kpiIntFine")}</span>
            <span class="stat-icon" aria-hidden="true"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 5 5 19"/><circle cx="6.5" cy="6.5" r="2.5"/><circle cx="17.5" cy="17.5" r="2.5"/></svg></span>
          </div>
          <div class="val">${fmt(sum.total_interest + sum.total_fine)}</div>
          <div class="sub">${t("intFineSub").replace("{i}", fmt(sum.total_interest)).replace("{f}", fmt(sum.total_fine))}</div>
        </div>
      `;

      renderMembersTable();
      renderLoansSection();
      loadLoanHistory();

      const extraNote = m.extra_note ? ` <span class="muted">(${esc(m.extra_note)})</span>` : "";
      const isReconciled = m.actual_closing_cash != null && m.actual_closing_bank != null;
      const actualTotal = isReconciled ? Number(m.actual_closing_cash) + Number(m.actual_closing_bank) : 0;
      const variance = actualTotal - Number(sum.closing_cash);
      const reconciliationHtml = isReconciled
        ? `<div class="summary-row"><span>${t("actualCash")}</span><span>${fmt(m.actual_closing_cash)}</span></div>
           <div class="summary-row"><span>${t("actualBank")}</span><span>${fmt(m.actual_closing_bank)}</span></div>
           <div class="summary-row"><span>${t("variance")}</span><span class="${variance === 0 ? "" : "due-txt"}">${fmt(variance)}</span></div>
           ${m.reconciliation_note ? `<div class="muted" style="margin-top:8px;">${esc(m.reconciliation_note)}</div>` : ""}
           <div class="muted" style="margin-top:6px;">${m.status === "CLOSED" ? t("monthClosed") : t("reconciled")}</div>`
        : `<div class="muted" style="margin-top:8px;">${t("notReconciled")}</div>`;
      const cashHtml = `
        <div class="summary-row"><span>${t("openCash")}</span><span>${fmt(sum.opening_cash)}</span></div>
        <div class="summary-row"><span>${t("plusCollection")}</span><span>${fmt(sum.total_collected)}</span></div>
        <div class="summary-row"><span>${t("plusExtra")}${extraNote}</span><span>${fmt(sum.extra_adjustment)}</span></div>
        <div class="summary-row"><span>${t("eqAvailable")}</span><span><strong>${fmt(sum.total_available)}</strong></span></div>
        <div class="summary-row"><span>${t("minusLoans")}</span><span>${fmt(sum.loans_disbursed)}</span></div>
        <div class="summary-row total"><span>${t("closingBalance")}</span><span>${fmt(sum.closing_cash)}</span></div>
        ${reconciliationHtml}
      `;
      document.getElementById("cashSummaryBody").innerHTML = cashHtml;
      document.getElementById("railCashBody").innerHTML = cashHtml;

      const railLoansHtml = currentSheet.loans.length
        ? currentSheet.loans.slice(0, 6).map((l) => `
          <div class="rail-loan-item">
            <div style="min-width:0;">
              <strong style="display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">${l.sr_no}. ${esc(l.member_name)}</strong>
              <span class="muted">${l.term_months > 0 ? `${l.term_months} mo` : t("flexible")}</span>
            </div>
            <div style="text-align:right;flex-shrink:0;">
              <strong style="display:block;">${fmt(l.amount)}</strong>
              <span class="tag ${["APPROVED", "DISBURSED"].includes(l.status) ? "tag-approved" : "tag-pending"}" style="padding:1px 8px;font-size:11px;">${["APPROVED", "DISBURSED"].includes(l.status) ? t("disbursed") : t("pending")}</span>
            </div>
          </div>`).join("")
          + (!readOnly() ? `<button class="btn-ghost btn-sm" style="width:100%;margin-top:12px;" onclick="openAddLoanModal()">${t("addLoan")}</button>` : "")
        : `<div class="muted">${t("noLoansMonth")}</div>`
          + (!readOnly() ? `<button class="btn-ghost btn-sm" style="width:100%;margin-top:12px;" onclick="openAddLoanModal()">${t("addLoan")}</button>` : "");
      document.getElementById("railLoansBody").innerHTML = railLoansHtml;

      const totCol = Math.max(1, Number(sum.total_due || 0));
      const barPct = (v) => Math.max(0, Math.min(100, Math.round((Number(v || 0) / totCol) * 100)));
      document.getElementById("collectionBreakdownBody").innerHTML = `
        <div class="bar-row">
          <div class="bar-row-head"><span>${t("sharesCollected")}</span><strong>${fmt(sum.total_share_collected)}</strong></div>
          <div class="bar-track"><div class="bar-fill" style="width:${barPct(sum.total_share_collected)}%;background:#0f766e;"></div></div>
        </div>
        <div class="bar-row">
          <div class="bar-row-head"><span>${t("principalRepaid")}</span><strong>${fmt(sum.total_repaid)}</strong></div>
          <div class="bar-track"><div class="bar-fill" style="width:${barPct(sum.total_repaid)}%;background:#2563eb;"></div></div>
        </div>
        <div class="bar-row">
          <div class="bar-row-head"><span>${t("interestEarned")} (${s.monthly_interest_rate_pct}%)</span><strong>${fmt(sum.total_interest)}</strong></div>
          <div class="bar-track"><div class="bar-fill" style="width:${barPct(sum.total_interest)}%;background:#7c3aed;"></div></div>
        </div>
        <div class="bar-row">
          <div class="bar-row-head"><span>${t("lateFines")} (${s.currency}${s.fine_per_day}/day)</span><strong>${fmt(sum.total_fine)}</strong></div>
          <div class="bar-track"><div class="bar-fill" style="width:${barPct(sum.total_fine)}%;background:#d97706;"></div></div>
        </div>
        <div class="summary-row"><span>${t("totalDue")}</span><span>${fmt(sum.total_due)}</span></div>
        <div class="summary-row total" style="margin-top:14px;"><span>${t("totalCollected")}</span><span>${fmt(sum.total_collected)}</span></div>
      `;

      const membersWithLoans = currentSheet.entries.filter((e) => e.closing_loan_balance > 0).length;
      const totSharesAll = currentSheet.entries.reduce((a, e) => a + Number(e.total_share || 0), 0);
      const avgLoan = membersWithLoans > 0 ? Math.round(sum.total_outstanding_loans / membersWithLoans) : 0;
      document.getElementById("societySnapshotBody").innerHTML = `
        <div class="snapshot-grid">
          <div class="snapshot-tile"><span class="label">${t("collectionRate")}</span><span class="val">${paidPct}%</span></div>
          <div class="snapshot-tile"><span class="label">${t("membersWithLoans")}</span><span class="val">${membersWithLoans}</span></div>
          <div class="snapshot-tile"><span class="label">${t("totalSharesAcc")}</span><span class="val">${fmt(totSharesAll)}</span></div>
          <div class="snapshot-tile"><span class="label">${t("totalPendingLoan")}</span><span class="val">${fmt(sum.total_outstanding_loans)}</span></div>
          <div class="snapshot-tile"><span class="label">${t("avgLoan")}</span><span class="val">${fmt(avgLoan)}</span></div>
          <div class="snapshot-tile"><span class="label">${t("tabMembers")}</span><span class="val">${sum.member_count}${Number(s.max_members) > 0 ? ` / ${s.max_members}` : ""}</span></div>
        </div>
      `;
    }
