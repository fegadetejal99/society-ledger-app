    function renderMembersTable() {
      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const st = document.getElementById("statusFilter").value;
      const rows = currentSheet.entries.filter((e) => {
        if (q && !e.name.toLowerCase().includes(q)) return false;
        if (st === "UPCOMING" || st === "OVERDUE") {
          if (getReminderStatus(e).state !== st) return false;
        } else if (st !== "ALL" && e.paid_status !== st) return false;
        return true;
      });

      document.getElementById("memberRows").innerHTML = rows.map((e) => {
        const parts = [];
        if (e.share) parts.push(`${fmt(e.share)} ${t("shareLbl")}`);
        if (e.repaid_amount) parts.push(`${fmt(e.repaid_amount)} ${t("repaidLbl")}`);
        if (e.interest) parts.push(`${fmt(e.interest)} ${t("intLbl")}`);
        if (e.fine) parts.push(`${fmt(e.fine)} ${t("fineLbl")}`);
        if (e.closing_credit) parts.push(`<span class="credit-txt">${fmt(e.closing_credit)} ${t("creditLbl")}</span>`);
        if (e.closing_due) parts.push(`<span class="due-txt">${fmt(e.closing_due)} ${t("dueLbl")}</span>`);

        const intFineStr = [e.interest ? fmt(e.interest) : "", e.fine ? `<span class="due-txt">+${fmt(e.fine)}</span>` : ""].filter(Boolean).join(" ");
        const remarkTag = e.remark ? `<span class="note-badge">${esc(e.remark)}</span>` : "";
        const reminder = getReminderStatus(e);
        const reminderTag = reminder.state === "OVERDUE"
          ? `<small class="due-txt">${t("overdue")} ${Math.abs(reminder.daysUntilDue)}d</small>`
          : reminder.state === "UPCOMING"
            ? `<small class="muted">${reminder.daysUntilDue === 0 ? t("dueToday") : `${t("dueIn")} ${reminder.daysUntilDue}d`}</small>`
            : "";
        return `
          <tr>
            <td class="muted cell-sr" data-sort-value="${e.sr_no}">${e.sr_no}</td>
            <td class="cell-primary" data-no-label="1" data-sort-value="${esc(e.name)}">
              <span class="member-name" onclick="openEntryModal(${e.member_id})"><span class="sr-inline">${e.sr_no}.</span>${esc(e.name)}</span>${remarkTag}
              <div class="breakdown">${parts.join(" · ") || t("noDues")}</div>
            </td>
            <td class="r col-wide" data-sort-value="${e.share}">${e.share ? fmt(e.share) : '<span class="muted">—</span>'}</td>
            <td class="r col-wide" data-sort-value="${e.repaid_amount}">${e.repaid_amount ? fmt(e.repaid_amount) : '<span class="muted">—</span>'}</td>
            <td class="r col-wide" data-sort-value="${Number(e.interest || 0) + Number(e.fine || 0)}">${intFineStr || '<span class="muted">—</span>'}</td>
            <td class="r" data-label="${esc(t("thTotal"))}" data-sort-value="${e.total_payable}"><strong>${fmt(e.total_payable)}</strong></td>
            <td class="r" data-label="${esc(t("thLoanBal"))}" data-sort-value="${e.closing_loan_balance}">${e.closing_loan_balance ? fmt(e.closing_loan_balance) : '<span class="muted">—</span>'}</td>
            <td class="c cell-status" data-no-label="1" data-sort-value="${e.paid_status} ${reminder.state}">
              <span class="tag ${e.paid_status === "PAID" ? "tag-paid" : "tag-pending"}"
                    onclick="${readOnly() ? "openLockModal()" : `togglePaid(${e.member_id}, '${e.paid_status}')`}">
                ${e.paid_status === "PAID" ? t("paid") : t("pending")}
              </span>
              ${reminderTag}
            </td>
            <td class="r cell-actions" data-no-label="1">
              <div class="member-row-actions">
                ${!readOnly() && e.paid_status !== "PAID" ? `<button class="btn-ghost btn-sm member-remind-btn" onclick="openMemberWhatsapp(${e.member_id})" title="Remind now" aria-label="Remind now"><span class="member-remind-icon" aria-hidden="true">WA</span></button>` : ""}
                ${e.paid_status === "PAID" ? `<button class="btn-ghost btn-sm member-action-icon-btn" onclick="printMemberReceipt(${e.member_id})" title="${esc(t("receipt"))}" aria-label="${esc(t("receipt"))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3.75h12v16.5l-3-1.8-3 1.8-3-1.8-3 1.8z"/><path d="M9 8h6M9 12h6M9 16h3"/></svg></button>` : ""}
                ${readOnly()
                  ? `<button class="btn-ghost btn-sm" style="white-space:nowrap;" onclick="openEntryModal(${e.member_id})">${t("view")}</button>`
                  : `<button class="btn-ghost btn-sm member-action-icon-btn" onclick="openEntryModal(${e.member_id})" title="${esc(t("recordShare"))}" aria-label="${esc(t("recordShare"))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h11.5v15H5z"/><path d="M8 8h5.5M8 11h5.5"/><circle cx="18" cy="17" r="4"/><path d="M18 15v4M16 17h4"/></svg></button>`}
              </div>
            </td>
          </tr>`;
      }).join("");
      restoreTableSort(document.querySelector("#tabPanelMembers table[data-sort-key='member-ledger']"));
    }

    async function togglePaid(memberId, status) {
      const next = status === "PAID" ? "PENDING" : "PAID";
      await api(`/api/months/${currentMonthId}/entries/${memberId}`, {
        method: "PUT",
        body: JSON.stringify({ paid_status: next, auto_calc: true }),
      });
      toast(`Marked ${next.toLowerCase()}`);
      await loadMonth(currentMonthId);
    }

    function openEntryModal(memberId) {
      const e = currentSheet.entries.find((x) => x.member_id === memberId);
      if (!e) return;
      editingMemberId = memberId;
      fineManuallyEdited = false;
      interestManuallyEdited = false;
      document.getElementById("entryMoreDetails").open = false;
      document.getElementById("entryTitle").textContent = `${e.sr_no}. ${e.name}`;
      const defaultShare = Number(currentSheet.settings.monthly_share || 1000);
      const initialShare = (e.paid_status !== "PAID" && !Number(e.share)) ? defaultShare : Number(e.share || 0);
      document.getElementById("eReceived").value = e.paid_amount > 0 ? e.paid_amount : "";
      document.getElementById("eShare").value = initialShare;
      document.getElementById("eOrigLoan").value = e.original_loan_amount;
      document.getElementById("eOpenBal").value = e.opening_loan_balance;
      document.getElementById("eRepaid").value = e.repaid_amount;
      document.getElementById("eInterest").value = e.interest;
      document.getElementById("ePayDate").value = e.payment_date || "";
      document.getElementById("eFine").value = e.fine;
      document.getElementById("eCredit").value = e.closing_credit || 0;
      document.getElementById("eDue").value = e.closing_due || 0;
      document.getElementById("eTotalShare").value = e.total_share;
      document.getElementById("eStatus").value = e.paid_status;
      document.getElementById("eRemark").value = e.remark || "";

      const dis = readOnly();
      ["eReceived","eShare","eOrigLoan","eOpenBal","eRepaid","eInterest","ePayDate","eFine","eCredit","eDue","eTotalShare","eStatus","eRemark"]
        .forEach((id) => { document.getElementById(id).disabled = dis; });
      document.getElementById("entrySaveBtn").classList.toggle("hidden", dis);
      document.getElementById("entryPayBtn").classList.toggle("hidden", dis);
      updateEntryPreview(false);
      openModal("entryModal");
    }

    function manualFineChanged() {
      fineManuallyEdited = true;
      updateEntryPreview(false);
    }

    function manualInterestChanged() {
      interestManuallyEdited = true;
      updateEntryPreview(false);
    }

    function manualPrincipalChanged() {
      // Clear auto-split field when treasurer manually edits Principal directly
      document.getElementById("eReceived").value = "";
      updateEntryPreview();
    }

    function maxReceivedAmount() {
      const share = Math.max(0, Number(document.getElementById("eShare").value || 0));
      const loanBalance = Math.max(0, Number(document.getElementById("eOpenBal").value || 0));
      const settings = currentSheet.settings;
      const rate = Number(settings.monthly_interest_rate_pct || 1);
      const rawInterest = loanBalance * (rate / 100);
      const interest = settings.interest_rounding === "up"
        ? Math.ceil(rawInterest)
        : settings.interest_rounding === "down"
          ? Math.floor(rawInterest)
          : Math.round(rawInterest);
      const receivedInput = document.getElementById("eReceived");
      if (receivedInput) {
        receivedInput.max = String(Math.round(share + loanBalance + interest));
        document.getElementById("receivedLimitHint").textContent =
          t("paymentLimitHint").replace("{amount}", fmt(Number(receivedInput.max)));
      }
      return Math.round(share + loanBalance + interest);
    }

    function splitReceivedAmount() {
      const rawRec = document.getElementById("eReceived").value;
      if (rawRec === "") {
        updateEntryPreview(true);
        return;
      }
      const s = currentSheet.settings;
      const m = currentSheet.month;
      const share = Number(document.getElementById("eShare").value || 0);
      const openBal = Number(document.getElementById("eOpenBal").value || 0);
      const rate = Number(s.monthly_interest_rate_pct || 1);

      // Compute late fine first if Payment Date is set and not manually overridden
      let fine = Number(document.getElementById("eFine").value || 0);
      const payDate = document.getElementById("ePayDate").value;
      if (!fineManuallyEdited && payDate) {
        const dueDay = Number(s.due_day || 20);
        const lastDay = new Date(m.year, m.month, 0).getDate();
        const due = new Date(m.year, m.month - 1, Math.min(dueDay, lastDay));
        const paid = new Date(payDate + "T00:00:00");
        const days = Math.max(0, Math.round((paid - due) / 86400000));
        fine = days * Number(s.fine_per_day || 10);
        document.getElementById("eFine").value = fine;
      }

      // Compute interest from opening balance (default basis)
      let interest = Number(document.getElementById("eInterest").value || 0);
      if (!interestManuallyEdited) {
        const rawInt = openBal > 0 ? openBal * (rate / 100) : 0;
        interest = s.interest_rounding === "up" ? Math.ceil(rawInt) : s.interest_rounding === "down" ? Math.floor(rawInt) : Math.round(rawInt);
        document.getElementById("eInterest").value = interest;
      }

      const amountInput = document.getElementById("eReceived");
      const enteredAmount = Number(rawRec || 0);
      const limit = maxReceivedAmount();
      const received = Math.min(Math.max(0, enteredAmount), limit);
      const amountAdjusted = received !== enteredAmount;
      if (amountAdjusted) amountInput.value = String(received);

      const afterFixed = received - share - interest - fine;
      if (afterFixed >= 0) {
        if (openBal > 0) {
          const principal = Math.min(openBal, afterFixed);
          const extra = Math.max(0, afterFixed - principal);
          document.getElementById("eRepaid").value = principal;
          document.getElementById("eCredit").value = extra;
          document.getElementById("eDue").value = 0;
        } else {
          document.getElementById("eRepaid").value = 0;
          document.getElementById("eCredit").value = afterFixed;
          document.getElementById("eDue").value = 0;
        }
      } else {
        document.getElementById("eRepaid").value = 0;
        document.getElementById("eCredit").value = 0;
        document.getElementById("eDue").value = Math.abs(afterFixed);
      }
      updateEntryPreview(false);
      if (amountAdjusted) {
        document.getElementById("receivedLimitHint").textContent =
          t("paymentLimited").replace("{amount}", fmt(limit));
      }
    }

    function updateEntryPreview(recalcAuto = true) {
      const s = currentSheet.settings;
      const m = currentSheet.month;
      const share = Number(document.getElementById("eShare").value || 0);
      const openBal = Number(document.getElementById("eOpenBal").value || 0);
      const repaid = Number(document.getElementById("eRepaid").value || 0);
      const rate = Number(s.monthly_interest_rate_pct || 1);
      const basis = s.interest_basis || "opening";
      const principal = basis === "closing" ? Math.max(0, openBal - repaid) : openBal;

      let interest = Number(document.getElementById("eInterest").value || 0);
      if (recalcAuto && !interestManuallyEdited) {
        const rawInt = principal > 0 ? principal * (rate / 100) : 0;
        interest = s.interest_rounding === "up" ? Math.ceil(rawInt) : s.interest_rounding === "down" ? Math.floor(rawInt) : Math.round(rawInt);
        document.getElementById("eInterest").value = interest;
      }

      let fine = Number(document.getElementById("eFine").value || 0);
      const payDate = document.getElementById("ePayDate").value;
      if (recalcAuto && !fineManuallyEdited && payDate) {
        const dueDay = Number(s.due_day || 20);
        const lastDay = new Date(m.year, m.month, 0).getDate();
        const due = new Date(m.year, m.month - 1, Math.min(dueDay, lastDay));
        const paid = new Date(payDate + "T00:00:00");
        const days = Math.max(0, Math.round((paid - due) / 86400000));
        fine = days * Number(s.fine_per_day || 10);
        document.getElementById("eFine").value = fine;
      }

      const newLoanBal = Math.max(0, openBal - repaid);
      document.getElementById("entryLoanContext").textContent = openBal > 0
        ? `Last month loan: ${fmt(openBal)} · Rate: ${rate}% (${basis})`
        : "No pending loan from last month";
      document.getElementById("entryBalanceHint").textContent = openBal > 0
        ? `Remaining loan after payment: ${fmt(newLoanBal)}`
        : "";

      const total = Math.max(0, share + repaid + interest + fine);
      document.getElementById("entryTotalPreview").textContent = fmt(total);
      maxReceivedAmount();
      const parts = [`${fmt(share)} share`];
      if (repaid) parts.push(`${fmt(repaid)} principal`);
      if (interest) parts.push(`${fmt(interest)} int`);
      if (fine) parts.push(`${fmt(fine)} fine`);
      document.getElementById("entryFormulaHint").textContent = parts.join(" + ");
    }

    async function saveEntryModal(forceStatus) {
      const receivedRaw = document.getElementById("eReceived").value;
      const received = receivedRaw === "" ? null : Number(receivedRaw);
      const receivedLimit = maxReceivedAmount();
      if (received !== null && (received < 0 || received > receivedLimit)) {
        document.getElementById("eReceived").value = String(Math.min(Math.max(0, received), receivedLimit));
        splitReceivedAmount();
        toast(t("paymentLimited").replace("{amount}", fmt(receivedLimit)));
        return;
      }
      const openingLoan = Number(document.getElementById("eOpenBal").value || 0);
      const principal = Number(document.getElementById("eRepaid").value || 0);
      if (principal < 0 || principal > openingLoan) {
        toast(t("principalLimit"));
        return;
      }
      const payload = {
        share: Number(document.getElementById("eShare").value || 0),
        original_loan_amount: Number(document.getElementById("eOrigLoan").value || 0),
        opening_loan_balance: Number(document.getElementById("eOpenBal").value || 0),
        repaid_amount: Number(document.getElementById("eRepaid").value || 0),
        payment_date: document.getElementById("ePayDate").value,
        closing_credit: Number(document.getElementById("eCredit").value || 0),
        closing_due: Number(document.getElementById("eDue").value || 0),
        total_share: Number(document.getElementById("eTotalShare").value || 0),
        paid_status: forceStatus || document.getElementById("eStatus").value,
        remark: document.getElementById("eRemark").value,
        auto_calc: true,
      };
      if (received !== null) payload.paid_amount = received;
      if (interestManuallyEdited) payload.interest = Number(document.getElementById("eInterest").value || 0);
      if (fineManuallyEdited) payload.fine = Number(document.getElementById("eFine").value || 0);
      try {
        await api(`/api/months/${currentMonthId}/entries/${editingMemberId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
      } catch (error) {
        toast(error.message || String(error));
        return;
      }
      closeModal("entryModal");
      toast(forceStatus === "PAID" ? "Saved & marked paid" : "Saved");
      await loadMonth(currentMonthId);
    }

    async function openMemberHistoryFromModal() {
      closeModal("entryModal");
      await showHistory(editingMemberId);
    }

    async function showHistory(memberId) {
      const data = await api(`/api/members/${memberId}/history`);
      document.getElementById("historyTitle").textContent = `${data.member.sr_no}. ${data.member.name}`;
      const monthValues = data.entries.map((entry) => `${entry.year}-${String(entry.month).padStart(2, "0")}`);
      const rows = data.entries.map((e) => `
        <tr>
          <td data-sort-value="${e.year}-${String(e.month).padStart(2, "0")}">${MONTHS_EN[e.month]} ${e.year}</td>
          <td class="r" data-sort-value="${e.share}">${fmt(e.share)}</td>
          <td class="r" data-sort-value="${e.repaid_amount}">${fmt(e.repaid_amount)}</td>
          <td class="r" data-sort-value="${e.interest}">${fmt(e.interest)}</td>
          <td class="r" data-sort-value="${e.fine}">${fmt(e.fine)}</td>
          <td class="r" data-sort-value="${e.total_payable}"><strong>${fmt(e.total_payable)}</strong></td>
          <td class="c" data-sort-value="${e.paid_status}"><span class="tag ${e.paid_status === "PAID" ? "tag-paid" : "tag-pending"}">${e.paid_status}</span></td>
        </tr>`).join("");
      document.getElementById("historyBody").innerHTML = `
        <div class="form-grid" style="align-items:end;margin-top:12px;">
          <label class="field">From month<input id="statementFrom" type="month" value="${monthValues.length ? monthValues[monthValues.length - 1] : ""}" /></label>
          <label class="field">To month<input id="statementTo" type="month" value="${monthValues.length ? monthValues[0] : ""}" /></label>
          <button class="btn-primary" onclick="openMemberStatement(${memberId})">${t("statement")} · PDF</button>
        </div>
        <div class="table-scroll"><table data-sortable data-sort-key="member-history-${memberId}"><thead><tr><th data-sort-type="month" tabindex="0">Month</th><th class="r" data-sort-type="number" tabindex="0">Share</th><th class="r" data-sort-type="number" tabindex="0">Repaid</th><th class="r" data-sort-type="number" tabindex="0">Interest</th><th class="r" data-sort-type="number" tabindex="0">Fine</th><th class="r" data-sort-type="number" tabindex="0">Total</th><th class="c" data-sort-type="text" tabindex="0">Status</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="7" class="c muted">No history yet.</td></tr>'}</tbody></table></div>`;
      restoreTableSort(document.querySelector(`#historyBody table[data-sort-key='member-history-${memberId}']`));
      openModal("historyModal");
    }

    function printMemberReceipt(memberId) {
      let entry = currentSheet.entries.find((item) => item.member_id === memberId);
      if (!entry || entry.paid_status !== "PAID") {
        toast(t("receiptRequiresPaid"));
        return;
      }
      const month = currentSheet.month;
      const needsReceiptRepair = !entry.receipt_no;
      if (!entry.receipt_no) {
        if (entry.entry_id != null) {
          entry.receipt_no = `RCT-${month.year}${String(month.month).padStart(2, "0")}-${String(entry.entry_id).padStart(6, "0")}`;
        }
      }
      if (!entry || entry.paid_status !== "PAID" || !entry.receipt_no) {
        toast(t("receiptUnavailable"));
        return;
      }
      const popup = window.open("", "_blank");
      if (!popup) {
        toast("Allow pop-ups to print or share the receipt.");
        return;
      }
      const member = entry;
      const settings = currentSheet.settings;
      const societyName = lang === "mr" ? settings.society_name_local || settings.society_name : settings.society_name;
      const monthName = lang === "mr" ? MONTHS_MR[month.month] : MONTHS_EN[month.month];
      const receiptMessage = `*${societyName}*\n✅ Payment receipt ${entry.receipt_no}\n${member.name} · ${monthName} ${month.year}\nAmount received: ${fmt(entry.paid_amount || entry.total_payable)}\nThank you!`;
      const digits = String(member.phone || "").replace(/\D/g, "");
      const countryCode = String(settings.whatsapp_country_code || "91").replace(/\D/g, "");
      const normalizedPhone = digits.length === 10
        ? `${countryCode}${digits}`
        : digits.length === 11 && digits.startsWith("0")
          ? `${countryCode}${digits.slice(1)}`
          : digits;
      const whatsappUrl = `https://wa.me/${normalizedPhone}?text=${encodeURIComponent(receiptMessage)}`;
      popup.document.write(`<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(entry.receipt_no)}</title>
        <style>body{font:16px system-ui,sans-serif;max-width:680px;margin:40px auto;padding:24px;color:#0f172a}.receipt{border:1px solid #cbd5e1;border-radius:16px;padding:28px}.muted{color:#64748b}.total{font-size:24px;font-weight:700;border-top:1px solid #e2e8f0;padding-top:16px}.actions{display:flex;gap:12px;margin:20px 0}.actions button,.actions a{padding:10px 14px;border:0;border-radius:8px;background:#0f766e;color:white;text-decoration:none;font:inherit;cursor:pointer}.row{display:flex;justify-content:space-between;padding:8px 0}.no-print{display:block}@media print{body{margin:0;padding:0}.receipt{border:0}.no-print{display:none}}</style>
        <div class="receipt"><h1>${esc(societyName)}</h1><p class="muted">Payment receipt</p><p><strong>Receipt No:</strong> ${esc(entry.receipt_no)}</p><p><strong>Member:</strong> ${esc(member.name)}</p><p><strong>Period:</strong> ${esc(monthName)} ${month.year}</p><p><strong>Payment date:</strong> ${esc(entry.payment_date || "—")}</p>
        <hr><div class="row"><span>Monthly share</span><strong>${esc(fmt(entry.share))}</strong></div><div class="row"><span>Principal repaid</span><strong>${esc(fmt(entry.repaid_amount))}</strong></div><div class="row"><span>Interest and fine</span><strong>${esc(fmt(Number(entry.interest || 0) + Number(entry.fine || 0)))}</strong></div>
        <div class="row total"><span>Amount received</span><span>${esc(fmt(entry.paid_amount || entry.total_payable))}</span></div><p class="muted">Payment method: ${esc(entry.payment_method || "—")}</p><p>Thank you for your payment.</p></div>
        <div class="actions no-print"><button onclick="window.print()">Print / Save PDF</button>${normalizedPhone.length >= 7 ? `<a href="${esc(whatsappUrl)}" target="_blank" rel="noopener">Share on WhatsApp</a>` : ""}</div></html>`);
      popup.document.close();
      if (needsReceiptRepair) {
        loadMonth(currentMonthId).catch((error) => toast(error.message || String(error)));
      }
    }

    function openMemberStatement(memberId) {
      const from = document.getElementById("statementFrom").value;
      const to = document.getElementById("statementTo").value;
      if (from && to && from > to) {
        alert("The starting month must be before the ending month.");
        return;
      }
      const params = new URLSearchParams({
        ...Object.fromEntries(new URLSearchParams(societyQuery())),
        from,
        to,
        print: "1",
      });
      window.open(`${API_BASE}/report/member/${memberId}?${params.toString()}`, "_blank");
    }
