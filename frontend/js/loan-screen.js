window.LoanScreen = (() => {
  let historyData = null;
  let historyError = "";
  let historySocietyId = null;
  let historyRequest = 0;

  function renderHistory(context) {
    const body = document.getElementById("loanSummaryBody");
    const meta = document.getElementById("loanHistoryMeta");
    if (historySocietyId !== context.societyId || !historyData) {
      meta.textContent = "";
      const currentError = historySocietyId === context.societyId ? historyError : "";
      body.innerHTML = `<div class="${currentError ? "" : "muted"}">${currentError ? `${context.t("loanHistoryLoadError")}: ${context.esc(currentError)}` : context.t("loading")}</div>`;
      return;
    }

    const { summary, borrowers, history } = historyData;
    const historyByMember = new Map();
    for (const loan of history) {
      const memberHistory = historyByMember.get(loan.member_id) || [];
      memberHistory.push(loan);
      historyByMember.set(loan.member_id, memberHistory);
    }
    const loadError = historyError
      ? `<div style="color:var(--danger);margin-bottom:12px;">${context.t("loanHistoryLoadError")}: ${context.esc(historyError)}</div>`
      : "";
    const monthName = (year, month) => month > 0
      ? `${context.monthNames[month]} ${year}`
      : "—";
    const statusText = (status) => status === "ACTIVE"
      ? context.t("activeLoan")
      : status === "PENDING" ? context.t("pendingApproval") : context.t("closedLoan");
    const loanStatusText = (status) => status === "REQUESTED"
      ? context.t("pendingApproval")
      : status === "LEGACY" ? context.t("previousLoan") : context.t("disbursed");

    meta.textContent = context.lang === "en"
      ? `${summary.pending_requests} pending approval${summary.pending_requests === 1 ? "" : "s"}`
      : `${summary.pending_requests} ${context.t("pendingApproval")}`;

    body.innerHTML = `
      ${loadError}
      <div class="snapshot-grid">
        <div class="snapshot-tile"><span class="label">${context.t("totalBorrowers")}</span><span class="val">${summary.borrower_count}</span></div>
        <div class="snapshot-tile"><span class="label">${context.t("totalLoansTaken")}</span><span class="val">${summary.total_loans_taken}</span></div>
        <div class="snapshot-tile"><span class="label">${context.t("activeBorrowersLabel")}</span><span class="val">${summary.active_borrowers}</span></div>
        <div class="snapshot-tile"><span class="label">${context.t("currentOutstanding")}</span><span class="val">${context.fmt(summary.total_current_outstanding)}</span></div>
      </div>
      ${borrowers.length ? `
        <div class="table-scroll loan-history-scroll">
          <table class="responsive-cards borrower-history-table" data-sortable data-sort-key="borrower-history">
            <thead><tr>
              <th data-sort-type="text" tabindex="0">${context.t("thMember")}</th>
              <th class="r" data-sort-type="number" tabindex="0">${context.t("totalLoansTaken")}</th>
              <th class="r" data-sort-type="number" tabindex="0">${context.t("totalBorrowed")}</th>
              <th class="c" data-sort-type="text" tabindex="0">${context.t("currentStatus")}</th>
              <th class="r" data-sort-type="number" tabindex="0">${context.t("currentOutstanding")}</th>
              <th>${context.t("loanHistory")}</th>
            </tr></thead>
            <tbody>${borrowers.map((borrower) => `
              <tr class="borrower-history-row">
                <td class="cell-primary" data-label="${context.esc(context.t("thMember"))}" data-sort-value="${context.esc(borrower.name)}"><strong>${borrower.sr_no}. ${context.esc(borrower.name)}</strong></td>
                <td class="r" data-label="${context.esc(context.t("totalLoansTaken"))}" data-sort-value="${borrower.loans_taken}">${borrower.loans_taken}</td>
                <td class="r" data-label="${context.esc(context.t("totalBorrowed"))}" data-sort-value="${borrower.total_borrowed}">${context.fmt(borrower.total_borrowed)}</td>
                <td class="c" data-label="${context.esc(context.t("currentStatus"))}" data-sort-value="${borrower.current_status}"><span class="tag ${borrower.current_status === "ACTIVE" ? "tag-approved" : "tag-pending"}">${statusText(borrower.current_status)}</span></td>
                <td class="r" data-label="${context.esc(context.t("currentOutstanding"))}" data-sort-value="${borrower.current_loan_balance}">${context.fmt(borrower.current_loan_balance)}</td>
                <td class="cell-history" data-label="${context.esc(context.t("loanHistory"))}">
                  <button class="btn-ghost btn-sm loan-history-open" onclick="viewLoanHistory(${borrower.member_id})">${context.t("viewLoanHistory")} (${(historyByMember.get(borrower.member_id) || []).length})</button>
                  <button class="btn-ghost btn-sm" onclick="viewLoanSchedule(${borrower.member_id})">${context.t("loanSchedule")}</button>
                </td>
              </tr>`).join("")}</tbody>
          </table>
        </div>` : `<div class="muted">${context.t("noBorrowers")}</div>`}
    `;
    restoreTableSort(body.querySelector("table[data-sort-key='borrower-history']"));
  }

  function openHistory(memberId, context) {
    const borrower = historyData?.borrowers.find((item) => item.member_id === memberId);
    if (!borrower) return;
    const loans = historyData.history.filter((loan) => loan.member_id === memberId);
    const statusText = (status) => status === "ACTIVE"
    ? context.t("activeLoan")
    : status === "PENDING" ? context.t("pendingApproval") : context.t("closedLoan");
    const loanStatusText = (status) => status === "REQUESTED"
    ? context.t("pendingApproval")
    : status === "LEGACY" ? context.t("previousLoan") : context.t("disbursed");
    const monthName = (year, month) => month > 0
    ? `${context.monthNames[month]} ${year}`
    : "—";

    document.getElementById("loanHistoryModalTitle").textContent =
    `${borrower.name} · ${context.t("loanHistory")}`;
    document.getElementById("loanHistoryModalMeta").textContent =
    `${borrower.loans_taken} ${context.t("totalLoansTaken")} · ${context.t("totalBorrowed")}: ${context.fmt(borrower.total_borrowed)} · ${context.t("currentStatus")}: ${statusText(borrower.current_status)} · ${context.t("currentOutstanding")}: ${context.fmt(borrower.current_loan_balance)}`;
    document.getElementById("loanHistoryModalBody").innerHTML = `
    ${loans.length ? `
      <div class="table-scroll">
        <table class="responsive-cards loan-history-table" data-sortable data-sort-key="member-loan-history-${memberId}">
          <thead><tr>
            <th data-sort-type="month" tabindex="0">${context.t("monthLabel")}</th>
            <th class="r" data-sort-type="number" tabindex="0">${context.t("thAmount")}</th>
            <th data-sort-type="text" tabindex="0">${context.t("thPurpose")}</th>
            <th class="c" data-sort-type="text" tabindex="0">${context.t("loanStatus")}</th>
          </tr></thead>
          <tbody>${loans.map((loan) => `
            <tr>
              <td data-label="${context.esc(context.t("monthLabel"))}" data-sort-value="${loan.year}-${String(loan.month).padStart(2, "0")}">${monthName(loan.year, loan.month)}</td>
              <td class="r" data-label="${context.esc(context.t("thAmount"))}" data-sort-value="${loan.amount}">${context.fmt(loan.amount)}</td>
              <td data-label="${context.esc(context.t("thPurpose"))}" data-sort-value="${context.esc(loan.status === "LEGACY" ? "—" : loan.purpose || "—")}">${context.esc(loan.status === "LEGACY" ? "—" : loan.purpose || "—")}</td>
              <td class="c" data-label="${context.esc(context.t("loanStatus"))}" data-sort-value="${loan.status}"><span class="tag ${loan.status === "REQUESTED" ? "tag-pending" : "tag-approved"}">${loanStatusText(loan.status)}</span></td>
            </tr>`).join("")}</tbody>
        </table>
      </div>` : `<div class="muted">${context.t("noLoanHistory")}</div>`}
    `;
    restoreTableSort(document.querySelector(`#loanHistoryModalBody table[data-sort-key='member-loan-history-${memberId}']`));
    openModal("loanHistoryModal");
  }

  function openSchedule(schedule, context) {
    const member = schedule.member;
    document.getElementById("loanScheduleTitle").textContent =
      `${member.sr_no}. ${member.name} · ${context.t("loanSchedule")}`;
    const payoff = schedule.scheduled_payoff_month
      ? `${context.monthNames[schedule.scheduled_payoff_month]} ${schedule.scheduled_payoff_year}`
      : "—";
    document.getElementById("loanScheduleMeta").textContent =
      `${context.t("projectedPayoff")}: ${payoff} · ${context.t("overdueAmount")}: ${context.fmt(schedule.overdue_amount)}`;
    const statusLabels = {
      PAID: context.t("paid"),
      UPCOMING: context.t("upcoming"),
      PARTIAL: context.t("partial"),
      OVERDUE: context.t("overdue"),
    };
    document.getElementById("loanScheduleBody").innerHTML = schedule.installments.length
      ? `<div class="table-scroll"><table class="responsive-cards" data-sortable data-sort-key="loan-schedule-${member.id}"><thead><tr>
          <th data-sort-type="month" tabindex="0">${context.t("monthLabel")}</th><th class="r" data-sort-type="number" tabindex="0">${context.t("scheduledPrincipal")}</th>
          <th class="r" data-sort-type="number" tabindex="0">${context.t("scheduledInterest")}</th><th class="r" data-sort-type="number" tabindex="0">${context.t("overdueAmount")}</th><th data-sort-type="text" tabindex="0">${context.t("thStatus")}</th>
        </tr></thead><tbody>${schedule.installments.map((installment) => `
          <tr><td data-sort-value="${installment.year}-${String(installment.month).padStart(2, "0")}">${context.monthNames[installment.month]} ${installment.year}</td>
          <td class="r" data-sort-value="${installment.principal_due}">${context.fmt(installment.principal_due)}</td>
          <td class="r" data-sort-value="${installment.interest_due}">${context.fmt(installment.interest_due)}</td>
          <td class="r" data-sort-value="${installment.overdue_amount}">${context.fmt(installment.overdue_amount)}</td>
          <td data-sort-value="${installment.status}">${statusLabels[installment.status] || context.esc(installment.status)}</td></tr>`).join("")}</tbody></table></div>
        <p class="muted">${context.esc(schedule.note)}</p>
        ${schedule.unscheduled_loan_balance ? `<p class="muted">Flexible-term balance: ${context.fmt(schedule.unscheduled_loan_balance)}</p>` : ""}`
      : `<div class="muted">${context.t("noSchedule")}${schedule.unscheduled_loan_balance ? ` · Flexible-term balance: ${context.fmt(schedule.unscheduled_loan_balance)}` : ""}</div>`;
    openModal("loanScheduleModal");
    restoreTableSort(document.querySelector(`#loanScheduleBody table[data-sort-key='loan-schedule-${member.id}']`));
  }

  function renderLoans({ sheet, filter, readOnly, context }) {
    const sum = sheet.summary;
    const loansBody = document.getElementById("loansBody");
    const filtered = sheet.loans.filter((loan) => (
      filter === "ALL"
      || (filter === "DISBURSED" && ["APPROVED", "DISBURSED"].includes(loan.status))
      || loan.status === filter
    ));
    const requestedCount = sheet.loans.filter((loan) => loan.status === "REQUESTED").length;
    const disbursedLoans = sheet.loans.filter((loan) => ["APPROVED", "DISBURSED"].includes(loan.status));
    const disbursedCount = disbursedLoans.length;
    const disbursedAmount = disbursedLoans.reduce((total, loan) => total + Number(loan.amount || 0), 0);

    document.getElementById("loansSubMeta").textContent = context.lang === "en"
      ? `${disbursedCount} disbursed (${context.fmt(disbursedAmount)}) · ${requestedCount} pending`
      : `${disbursedCount} वितरित (${context.fmt(disbursedAmount)}) · ${requestedCount} बाकी`;

    if (!filtered.length) {
      loansBody.innerHTML = `<div class="muted" style="padding:28px 18px;text-align:center;">${context.t("noLoans")}</div>`;
      return;
    }

    loansBody.innerHTML = `
      <table class="responsive-cards loans-cards" data-sortable data-sort-key="current-loans">
        <thead>
          <tr>
            <th style="width:50px;">#</th>
            <th data-sort-type="text" tabindex="0">${context.t("thMember")}</th>
            <th class="r" data-sort-type="number" tabindex="0">${context.t("thAmount")}</th>
            <th class="c" data-sort-type="number" tabindex="0">${context.t("thTerm")}</th>
            <th class="c" data-sort-type="text" tabindex="0">${context.t("thStatus")}</th>
            <th class="r">${context.t("thActions")}</th>
          </tr>
        </thead>
        <tbody>
          ${filtered.map((loan) => `
            <tr>
              <td class="muted cell-sr" data-sort-value="${loan.sr_no}">${loan.sr_no}</td>
              <td class="cell-primary" data-no-label="1" data-sort-value="${context.esc(loan.member_name)}">
                <div class="loan-name-wrap">
                  <strong><span class="sr-inline">${loan.sr_no}.</span>${context.esc(loan.member_name)}</strong>
                  <span class="loan-term-badge">${loan.term_months > 0 ? `${loan.term_months} mo` : "12 mo"}</span>
                </div>
                <div class="breakdown">${context.esc(loan.purpose || context.t("tabLoans"))}</div>
              </td>
              <td class="r" data-label="${context.esc(context.t("thAmount"))}" data-sort-value="${loan.amount}"><strong>${context.fmt(loan.amount)}</strong></td>
              <td class="c" data-label="${context.esc(context.t("thTerm"))}" data-sort-value="${loan.term_months}"><span class="note-badge" style="margin-left:0;">${loan.term_months > 0 ? `${loan.term_months} mo` : context.t("flexible")}</span></td>
              <td class="c cell-status" data-no-label="1" data-sort-value="${loan.status}"><span class="tag ${["APPROVED", "DISBURSED"].includes(loan.status) ? "tag-approved" : "tag-pending"}">${["APPROVED", "DISBURSED"].includes(loan.status) ? context.t("disbursed") : context.t("pending")}</span></td>
              <td class="r cell-actions" data-no-label="1" style="white-space:nowrap;">
                ${!readOnly ? `
                  <div class="loan-action-group">
                    ${loan.status === "REQUESTED" ? `<button class="btn-primary btn-sm" onclick="disburseLoan(${loan.id})">${context.t("disburse")}</button>` : ""}
                    <button class="loan-icon-btn delete" onclick="deleteLoan(${loan.id})" title="${context.esc(context.t("del"))}" aria-label="${context.esc(context.t("del"))}">×</button>
                  </div>
                ` : ""}
              </td>
            </tr>
          `).join("")}
        </tbody>
      </table>`;
    restoreTableSort(loansBody.querySelector("table[data-sort-key='current-loans']"));
  }

  function render({ sheet, filter, readOnly, context }) {
    renderHistory(context);
    renderLoans({ sheet, filter, readOnly, context });
  }

  async function loadHistory(api, societyId, context) {
    const request = ++historyRequest;
    if (historySocietyId !== societyId) historyData = null;
    historyError = "";
    renderHistory(context);
    try {
      const data = await api("/api/loans/history");
      if (request !== historyRequest || societyId !== context.societyId) return;
      historyData = data;
      historySocietyId = societyId;
    } catch (error) {
      if (request !== historyRequest || societyId !== context.societyId) return;
      historyError = error.message || String(error);
      historySocietyId = societyId;
    }
    renderHistory(context);
  }

  return {
    render: render,
    loadHistory: loadHistory,
    openHistory: openHistory,
    openSchedule: openSchedule,
  };
})();
