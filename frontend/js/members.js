    function renderMembersTable() {
      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const st = document.getElementById("statusFilter").value;
      const monthClosed = currentSheet.month.status === "CLOSED";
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
            <td class="c cell-status" data-no-label="1" data-sort-value="${e.paid_status} ${Number(e.closing_due || 0)} ${reminder.state}">
              <span class="tag status-indicator ${e.paid_status === "PAID" && !Number(e.closing_due || 0) ? "tag-paid" : "tag-pending"}">
                ${e.paid_status === "PAID" ? (Number(e.closing_due || 0) > 0 ? `${t("paid")} (${fmt(e.closing_due)} ${t("dueLbl")})` : t("paid")) : t("pending")}
              </span>
              ${reminderTag}
            </td>
            <td class="r cell-actions" data-no-label="1">
              <div class="member-row-actions">
                ${!readOnly() && e.paid_status !== "PAID" ? `<button class="btn-ghost btn-sm member-remind-btn" onclick="openMemberWhatsapp(${e.member_id})" title="Remind now" aria-label="Remind now"><span class="member-remind-icon" aria-hidden="true">WA</span></button>` : ""}
                ${e.paid_status === "PAID" ? `<button class="btn-ghost btn-sm member-action-icon-btn" onclick="printMemberReceipt(${e.member_id})" title="${esc(t("receipt"))}" aria-label="${esc(t("receipt"))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3.75h12v16.5l-3-1.8-3 1.8-3-1.8-3 1.8z"/><path d="M9 8h6M9 12h6M9 16h3"/></svg></button>` : ""}
                ${readOnly() || monthClosed
                  ? `<button class="btn-ghost btn-sm" style="white-space:nowrap;" onclick="openEntryModal(${e.member_id})">${t("view")}</button>`
                  : `<button class="btn-ghost btn-sm member-action-icon-btn" onclick="openEntryModal(${e.member_id})" title="${esc(t("recordShare"))}" aria-label="${esc(t("recordShare"))}"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 4.5h11.5v15H5z"/><path d="M8 8h5.5M8 11h5.5"/><circle cx="18" cy="17" r="4"/><path d="M18 15v4M16 17h4"/></svg></button>`}
              </div>
            </td>
          </tr>`;
      }).join("");
      restoreTableSort(document.querySelector("#tabPanelMembers table[data-sort-key='member-ledger']"));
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
      const priorPaid = Number(e.paid_amount || 0);
      const hasPriorPaid = priorPaid > 0;
      const paidBox = document.getElementById("alreadyPaidBox");
      paidBox.classList.toggle("hidden", !hasPriorPaid);
      // When a payment already exists, leave the box EMPTY so typing adds to it naturally!
      const recInput = document.getElementById("eReceived");
      recInput.value = "";
      if (hasPriorPaid) {
        const remaining = Math.max(0, Number(e.total_payable || 0) - priorPaid);
        paidBox.classList.toggle("partial", remaining > 0);
        document.getElementById("alreadyPaidLabel").textContent = remaining > 0 ? "Partially paid this month" : "Fully paid this month";
        document.getElementById("alreadyPaidValue").textContent = fmt(priorPaid);
        document.getElementById("alreadyRemainingValue").textContent = fmt(remaining);
        document.getElementById("alreadyRemainingValue").style.color = remaining > 0 ? "var(--amber)" : "var(--green)";
        document.getElementById("eReceivedLabel").textContent = `Pay Now (adds to ${fmt(priorPaid)} already paid)`;
        recInput.placeholder = remaining > 0 ? `e.g. ${remaining} (max ${fmt(remaining)})` : "Fully paid — leave blank to keep";
      } else {
        paidBox.classList.remove("partial");
        document.getElementById("eReceivedLabel").textContent = "Amount Received (auto-splits Share, Interest & Principal)";
        recInput.placeholder = "e.g. 2460 (optional — auto-fills Principal)";
      }
      document.getElementById("entryInlineError").classList.add("hidden");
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
      document.getElementById("eRemark").value = e.remark || "";

      const dis = readOnly() || currentSheet.month.status === "CLOSED";
      ["eReceived","eShare","eOrigLoan","eOpenBal","eRepaid","eInterest","ePayDate","eFine","eCredit","eDue","eTotalShare","eRemark"]
        .forEach((id) => { document.getElementById(id).disabled = dis; });
      document.getElementById("entrySaveBtn").classList.toggle("hidden", dis);
      updateEntryPreview(false);
      openModal("entryModal");
    }

    function getCurrentPriorPaid() {
      const existingEntry = currentSheet && currentSheet.entries.find((x) => x.member_id === editingMemberId);
      return existingEntry ? Math.max(0, Number(existingEntry.paid_amount || 0)) : 0;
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
      const fine = Math.max(0, Number(document.getElementById("eFine").value || 0));
      const existingEntry = currentSheet.entries.find((x) => x.member_id === editingMemberId);
      const openDue = existingEntry ? Math.max(0, Number(existingEntry.opening_due || 0)) : 0;
      const settings = currentSheet.settings;
      const rate = Number(settings.monthly_interest_rate_pct || 1);
      const rawInterest = loanBalance * (rate / 100);
      const interest = settings.interest_rounding === "up"
        ? Math.ceil(rawInterest)
        : settings.interest_rounding === "down"
          ? Math.floor(rawInterest)
          : Math.round(rawInterest);
      const maxAllowed = Math.round(share + loanBalance + interest + fine + openDue);
      const priorPaid = getCurrentPriorPaid();
      const maxAddNow = Math.max(0, maxAllowed - priorPaid);
      const receivedInput = document.getElementById("eReceived");
      if (receivedInput) {
        receivedInput.max = String(maxAddNow);
        document.getElementById("receivedLimitHint").textContent = priorPaid > 0
          ? `Maximum you can pay now: ${fmt(maxAddNow)} (total cap ${fmt(maxAllowed)}).`
          : t("paymentLimitHint").replace("{amount}", fmt(maxAllowed));
      }
      return maxAllowed;
    }

    function splitReceivedAmount() {
      clearEntryError();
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

      const priorPaid = getCurrentPriorPaid();
      const amountInput = document.getElementById("eReceived");
      const enteredPayNow = Number(rawRec || 0);
      const maxTotal = maxReceivedAmount();
      const maxPayNow = Math.max(0, maxTotal - priorPaid);
      const payNow = Math.min(Math.max(0, enteredPayNow), maxPayNow);
      const amountAdjusted = payNow !== enteredPayNow;
      if (amountAdjusted) amountInput.value = String(payNow);

      const received = priorPaid + payNow;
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
      if (priorPaid > 0) {
        document.getElementById("receivedLimitHint").textContent =
          `New total paid: ${fmt(priorPaid)} + ${fmt(payNow)} = ${fmt(received)} (max ${fmt(maxTotal)}).`;
      } else if (amountAdjusted) {
        document.getElementById("receivedLimitHint").textContent =
          t("paymentLimited").replace("{amount}", fmt(maxTotal));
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
      updateEntryUpiQr(total);
    }

    let currentEntryUpiUri = "";
    function buildClientUpiUri(amount, note, ref) {
      const s = currentSheet ? currentSheet.settings : {};
      if (String(s.upi_enabled ?? "1") === "0") return "";
      const upiId = String(s.upi_id || "").trim();
      if (!upiId) return "";
      const payee = (String(s.upi_payee_name || "").trim() || String(s.society_name || "Society")).slice(0, 80);
      const includeAmt = String(s.upi_include_amount ?? "1") !== "0";
      const prefix = String(s.upi_note_prefix || "").trim();
      const rawNote = prefix && note ? `${prefix} ${note}` : (note || prefix);
      const cleanNote = rawNote.replace(/[^a-zA-Z0-9 ._/#-]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 50);
      const cleanRef = String(ref || "").replace(/[^a-zA-Z0-9_-]+/g, "").slice(0, 35);
      const parts = [`pa=${encodeURIComponent(upiId).replace(/%40/g, "@")}`, `pn=${encodeURIComponent(payee)}`, "cu=INR"];
      if (includeAmt && amount > 0) parts.push(`am=${Number(amount).toFixed(2)}`);
      if (cleanNote) parts.push(`tn=${encodeURIComponent(cleanNote)}`);
      if (cleanRef) parts.push(`tr=${encodeURIComponent(cleanRef)}`);
      return `upi://pay?${parts.join("&")}`;
    }

    function updateEntryUpiQr(totalPayable) {
      const details = document.getElementById("entryUpiDetails");
      if (!details || !currentSheet) return;
      const s = currentSheet.settings || {};
      const upiId = String(s.upi_id || "").trim();
      const enabled = String(s.upi_enabled ?? "1") !== "0";
      const entry = currentSheet.entries.find((x) => x.member_id === editingMemberId);
      if (!enabled || !upiId || !entry) {
        details.classList.add("hidden");
        currentEntryUpiUri = "";
        return;
      }
      const priorPaid = getCurrentPriorPaid();
      const remaining = Math.max(0, Number(totalPayable || 0) - priorPaid);
      if (remaining <= 0 && entry.paid_status === "PAID") {
        details.classList.add("hidden");
        currentEntryUpiUri = "";
        return;
      }
      const m = currentSheet.month;
      const shortMonth = (MONTHS_BY_LANG.en[m.month] || "").slice(0, 3);
      const note = `${shortMonth} ${m.year} M${entry.sr_no || entry.member_id}`.trim();
      const ref = `SOC-${m.year}${String(m.month).padStart(2, "0")}-M${entry.member_id}`;
      currentEntryUpiUri = buildClientUpiUri(remaining, note, ref);
      const params = new URLSearchParams({
        ...Object.fromEntries(new URLSearchParams(societyQuery())),
        note,
        ref,
        size: "136",
      });
      if (remaining > 0) params.set("amount", String(remaining));
      document.getElementById("entryUpiQrImg").src = `${API_BASE}/api/upi/qr.svg?${params.toString()}`;
      document.getElementById("entryUpiIdText").textContent = upiId;
      document.getElementById("entryUpiAmountText").textContent = remaining > 0
        ? `Remaining due: ${fmt(remaining)}`
        : "Scan to pay";
      document.getElementById("entryUpiOpenBtn").href = currentEntryUpiUri;
      details.classList.remove("hidden");
    }

    async function copyEntryUpiId() {
      const upiId = currentSheet && currentSheet.settings ? (currentSheet.settings.upi_id || "") : "";
      if (!upiId) return;
      await navigator.clipboard.writeText(upiId);
      toast("UPI ID copied");
    }

    async function copyEntryUpiLink() {
      if (!currentEntryUpiUri) return;
      await navigator.clipboard.writeText(currentEntryUpiUri);
      toast("UPI link copied");
    }

    function showEntryError(msg) {
      const el = document.getElementById("entryInlineError");
      el.textContent = msg;
      el.classList.remove("hidden");
    }

    function clearEntryError() {
      const el = document.getElementById("entryInlineError");
      if (el) {
        el.textContent = "";
        el.classList.add("hidden");
      }
    }

    async function saveEntryModal() {
      clearEntryError();
      const receivedRaw = document.getElementById("eReceived").value;
      const priorPaid = getCurrentPriorPaid();
      const payNow = receivedRaw === "" ? 0 : Number(receivedRaw);
      const maxTotal = maxReceivedAmount();
      const maxPayNow = Math.max(0, maxTotal - priorPaid);
      if (payNow < 0) {
        showEntryError("Payment amount cannot be negative.");
        return;
      }
      if (payNow > maxPayNow) {
        document.getElementById("eReceived").value = String(maxPayNow);
        splitReceivedAmount();
        showEntryError(`Maximum you can pay now is ${fmt(maxPayNow)} (total cap ${fmt(maxTotal)}).`);
        return;
      }
      const newPaid = priorPaid + payNow;
      const openingLoan = Number(document.getElementById("eOpenBal").value || 0);
      const principal = Number(document.getElementById("eRepaid").value || 0);
      if (principal < 0 || principal > openingLoan) {
        showEntryError(t("principalLimit"));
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
        paid_amount: newPaid,
        remark: document.getElementById("eRemark").value,
        auto_calc: true,
      };
      if (interestManuallyEdited) payload.interest = Number(document.getElementById("eInterest").value || 0);
      if (fineManuallyEdited) payload.fine = Number(document.getElementById("eFine").value || 0);
      try {
        await api(`/api/months/${currentMonthId}/entries/${editingMemberId}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
      } catch (error) {
        showEntryError(error.message || String(error));
        return;
      }
      closeModal("entryModal");
      toast("Saved");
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
      const historyMonths = getMonthNames();
      const rows = data.entries.map((e) => `
        <tr>
          <td data-sort-value="${e.year}-${String(e.month).padStart(2, "0")}">${historyMonths[e.month]} ${e.year}</td>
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
      const societyName = lang === "en" ? settings.society_name : (settings.society_name_local || settings.society_name);
      const societySub = settings.society_name !== societyName ? settings.society_name : (settings.society_name_local && settings.society_name_local !== societyName ? settings.society_name_local : "");
      const monthName = getMonthNames()[month.month];
      const paidAmt = Number(entry.paid_amount || entry.total_payable || 0);
      const receiptMessage = `*${societyName}*\nPayment receipt: ${entry.receipt_no}\nMember: ${member.name}\nPeriod: ${monthName} ${month.year}\nAmount received: ${fmt(paidAmt)}\nThank you!`;
      const digits = String(member.phone || "").replace(/\D/g, "");
      const countryCode = String(settings.whatsapp_country_code || "91").replace(/\D/g, "");
      const normalizedPhone = digits.length === 10
        ? `${countryCode}${digits}`
        : digits.length === 11 && digits.startsWith("0")
          ? `${countryCode}${digits.slice(1)}`
          : digits;
      const whatsappUrl = `https://wa.me/${normalizedPhone}?text=${encodeURIComponent(receiptMessage)}`;
      const itemRows = [
        [t("sharesCollected"), fmt(entry.share || 0)],
        [t("principalRepaid"), fmt(entry.repaid_amount || 0)],
        [t("intLbl"), fmt(entry.interest || 0)],
      ];
      if (Number(entry.fine || 0)) itemRows.push([t("fineLbl"), fmt(entry.fine)]);
      if (Number(entry.opening_credit || 0)) itemRows.push([`${t("creditLbl")} (-)`, `-${fmt(entry.opening_credit)}`]);
      if (Number(entry.opening_due || 0)) itemRows.push([`${t("dueLbl")} (+)`, fmt(entry.opening_due)]);
      popup.document.write(`<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>${esc(entry.receipt_no)} — ${esc(societyName)}</title>
  <style>
    @page { size: A4 portrait; margin: 14mm; }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 28px 16px 40px;
      font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", "Noto Sans Devanagari", Roboto, sans-serif;
      background: #f1f5f9;
      color: #0f172a;
      font-size: 14px;
      line-height: 1.45;
      font-variant-numeric: tabular-nums;
    }
    .wrap { max-width: 620px; margin: 0 auto; }
    .receipt {
      background: #fff;
      border: 1px solid #cbd5e1;
      border-radius: 16px;
      overflow: hidden;
      box-shadow: 0 10px 32px rgba(15, 23, 42, 0.08);
    }
    .r-head {
      background: linear-gradient(135deg, #0f766e 0%, #0d9488 100%);
      color: #fff;
      padding: 22px 26px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      gap: 14px;
    }
    .r-head h1 { margin: 0; font-size: 21px; letter-spacing: -0.02em; }
    .r-head .sub { margin-top: 3px; font-size: 12.5px; opacity: 0.88; }
    .r-head .doc-label { margin-top: 8px; font-size: 11px; letter-spacing: 0.12em; text-transform: uppercase; font-weight: 700; opacity: 0.9; }
    .paid-stamp {
      border: 2px solid rgba(255, 255, 255, 0.88);
      background: rgba(255, 255, 255, 0.16);
      color: #fff;
      padding: 5px 14px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 800;
      letter-spacing: 0.1em;
      white-space: nowrap;
      flex-shrink: 0;
    }
    .r-body { padding: 22px 26px 24px; }
    .meta-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 12px 18px;
      padding-bottom: 18px;
      margin-bottom: 18px;
      border-bottom: 1px dashed #cbd5e1;
    }
    .meta-item .lbl { font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: #64748b; font-weight: 600; }
    .meta-item .val { font-size: 14px; font-weight: 600; color: #0f172a; margin-top: 2px; overflow-wrap: anywhere; }
    table { width: 100%; border-collapse: collapse; margin-bottom: 16px; }
    th {
      text-align: left;
      font-size: 11px;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: #64748b;
      padding: 8px 0;
      border-bottom: 1.5px solid #e2e8f0;
    }
    th.r, td.r { text-align: right; }
    td { padding: 9px 0; border-bottom: 1px solid #f1f5f9; font-size: 14px; }
    tbody tr:last-child td { border-bottom: none; }
    .total-box {
      background: #ecfdf5;
      border: 1px solid #99f6e4;
      border-radius: 12px;
      padding: 14px 18px;
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 16px;
    }
    .total-box .lbl { font-size: 13px; font-weight: 700; color: #115e59; }
    .total-box .amt { font-size: 26px; font-weight: 800; color: #0f766e; letter-spacing: -0.02em; }
    .bal-strip {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 18px;
    }
    .bal-tile {
      background: #f8fafc;
      border: 1px solid #e2e8f0;
      border-radius: 10px;
      padding: 10px 12px;
    }
    .bal-tile .lbl { font-size: 11px; color: #64748b; font-weight: 600; }
    .bal-tile .val { font-size: 15px; font-weight: 700; color: #0f172a; margin-top: 2px; }
    .r-foot {
      border-top: 1px dashed #cbd5e1;
      padding-top: 14px;
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      gap: 12px;
      font-size: 12px;
      color: #64748b;
    }
    .sig-line { text-align: right; min-width: 140px; }
    .sig-line .line { border-top: 1px solid #94a3b8; margin-bottom: 4px; height: 22px; }
    .actions {
      display: flex;
      flex-wrap: wrap;
      justify-content: flex-end;
      gap: 10px;
      margin-top: 18px;
    }
    .btn {
      display: inline-flex;
      align-items: center;
      justify-content: center;
      padding: 10px 18px;
      border-radius: 9px;
      font-family: inherit;
      font-size: 13.5px;
      font-weight: 600;
      text-decoration: none;
      cursor: pointer;
      border: 1px solid transparent;
      min-height: 42px;
    }
    .btn-primary { background: #0f766e; color: #fff; }
    .btn-primary:hover { background: #115e59; }
    .btn-wa { background: #15803d; color: #fff; }
    .btn-wa:hover { background: #166534; }
    .btn-ghost { background: #fff; color: #0f172a; border-color: #cbd5e1; }
    .btn-ghost:hover { background: #f8fafc; }
    @media (max-width: 520px) {
      body { padding: 14px 10px 28px; }
      .r-head { padding: 18px 18px; flex-direction: column; }
      .r-body { padding: 18px; }
      .meta-grid, .bal-strip { grid-template-columns: 1fr; }
      .total-box { flex-direction: column; align-items: flex-start; }
      .actions { flex-direction: column-reverse; }
      .actions .btn { width: 100%; }
      .r-foot { flex-direction: column; align-items: flex-start; }
      .sig-line { text-align: left; }
    }
    @media print {
      body { background: #fff; padding: 0; }
      .wrap { max-width: none; }
      .receipt { border: 1px solid #94a3b8; border-radius: 8px; box-shadow: none; }
      .actions { display: none !important; }
    }
  </style>
</head>
<body>
  <div class="wrap">
    <div class="receipt">
      <div class="r-head">
        <div>
          <h1>${esc(societyName)}</h1>
          ${societySub ? `<div class="sub">${esc(societySub)}</div>` : ""}
          <div class="doc-label">${esc(t("receiptOfficialTitle"))}</div>
        </div>
        <div class="paid-stamp">${esc(t("receiptPaidStamp"))}</div>
      </div>
      <div class="r-body">
        <div class="meta-grid">
          <div class="meta-item"><div class="lbl">${esc(t("receiptNoLabel"))}</div><div class="val">${esc(entry.receipt_no)}</div></div>
          <div class="meta-item"><div class="lbl">${esc(t("receiptPeriodLabel"))}</div><div class="val">${esc(monthName)} ${month.year}</div></div>
          <div class="meta-item"><div class="lbl">${esc(t("receiptMemberLabel"))}</div><div class="val">${esc(entry.sr_no)}. ${esc(member.name)}</div></div>
          <div class="meta-item"><div class="lbl">${esc(t("receiptPhoneLabel"))}</div><div class="val">${esc(member.phone || "—")}</div></div>
          <div class="meta-item"><div class="lbl">${esc(t("receiptDateLabel"))}</div><div class="val">${esc(entry.payment_date || "—")}</div></div>
          <div class="meta-item"><div class="lbl">${esc(t("receiptMethodLabel"))}</div><div class="val">${esc(entry.payment_method || "—")}</div></div>
        </div>

        <table>
          <thead><tr><th>${esc(t("receiptDescCol"))}</th><th class="r">${esc(t("receiptAmountCol"))}</th></tr></thead>
          <tbody>
            ${itemRows.map(([lbl, val]) => `<tr><td>${esc(lbl)}</td><td class="r"><strong>${esc(val)}</strong></td></tr>`).join("")}
          </tbody>
        </table>

        <div class="total-box">
          <div class="lbl">${esc(t("receiptTotalReceived"))}</div>
          <div class="amt">${esc(fmt(paidAmt))}</div>
        </div>

        <div class="bal-strip">
          <div class="bal-tile"><div class="lbl">${esc(t("receiptRemainingLoan"))}</div><div class="val">${esc(fmt(entry.closing_loan_balance || 0))}</div></div>
          <div class="bal-tile"><div class="lbl">${esc(t("receiptTotalShare"))}</div><div class="val">${esc(fmt(entry.total_share || 0))}</div></div>
        </div>

        <div class="r-foot">
          <div>
            <div><strong>${esc(t("receiptThankYou"))}</strong></div>
            <div>${esc(t("receiptComputerGenerated"))}</div>
          </div>
          <div class="sig-line">
            <div class="line"></div>
            <div>${esc(t("receiptTreasurerSig"))}</div>
          </div>
        </div>
      </div>
    </div>

    <div class="actions">
      <button type="button" class="btn btn-ghost" onclick="window.close()">${esc(t("close"))}</button>
      ${normalizedPhone.length >= 7 ? `<a class="btn btn-wa" href="${esc(whatsappUrl)}" target="_blank" rel="noopener">${esc(t("receiptShareWhatsapp"))}</a>` : ""}
      <button type="button" class="btn btn-primary" onclick="window.print()">${esc(t("receiptPrintPdf"))}</button>
    </div>
  </div>
</body>
</html>`);
      popup.document.close();
      if (needsReceiptRepair) {
        loadMonth(currentMonthId).catch((error) => toast(error.message || String(error)));
      }
    }

    function openMemberPassbook(memberId) {
      window.open(`${API_BASE}/passbook/${memberId}?${societyQuery()}`, "_blank", "noopener");
    }

    function openMemberStatement(memberId) {
      const from = document.getElementById("statementFrom").value;
      const to = document.getElementById("statementTo").value;
      if (from && to && from > to) {
        toast("The starting month must be before the ending month.");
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
