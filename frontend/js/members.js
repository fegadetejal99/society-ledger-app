    function renderMembersTable() {
      const q = document.getElementById("searchInput").value.trim().toLowerCase();
      const st = document.getElementById("statusFilter").value;
      const rows = currentSheet.entries.filter((e) => {
        if (q && !e.name.toLowerCase().includes(q)) return false;
        if (st !== "ALL" && e.paid_status !== st) return false;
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
        return `
          <tr>
            <td class="muted cell-sr">${e.sr_no}</td>
            <td class="cell-primary" data-no-label="1">
              <span class="member-name" onclick="openEntryModal(${e.member_id})"><span class="sr-inline">${e.sr_no}.</span>${esc(e.name)}</span>${remarkTag}
              <div class="breakdown">${parts.join(" · ") || t("noDues")}</div>
            </td>
            <td class="r col-wide">${e.share ? fmt(e.share) : '<span class="muted">—</span>'}</td>
            <td class="r col-wide">${e.repaid_amount ? fmt(e.repaid_amount) : '<span class="muted">—</span>'}</td>
            <td class="r col-wide">${intFineStr || '<span class="muted">—</span>'}</td>
            <td class="r" data-label="${esc(t("thTotal"))}"><strong>${fmt(e.total_payable)}</strong></td>
            <td class="r" data-label="${esc(t("thLoanBal"))}">${e.closing_loan_balance ? fmt(e.closing_loan_balance) : '<span class="muted">—</span>'}</td>
            <td class="c cell-status" data-no-label="1">
              <span class="tag ${e.paid_status === "PAID" ? "tag-paid" : "tag-pending"}"
                    onclick="${readOnly() ? "openLockModal()" : `togglePaid(${e.member_id}, '${e.paid_status}')`}">
                ${e.paid_status === "PAID" ? t("paid") : t("pending")}
              </span>
            </td>
            <td class="r cell-actions" data-no-label="1">
              <div class="member-row-actions">
                ${!readOnly() && e.paid_status !== "PAID" ? `<button class="btn-ghost btn-sm member-remind-btn" onclick="openMemberWhatsapp(${e.member_id})" title="Remind now" aria-label="Remind now"><span class="member-remind-icon" aria-hidden="true">WA</span></button>` : ""}
                <button class="btn-ghost btn-sm" style="white-space:nowrap;" onclick="openEntryModal(${e.member_id})">${readOnly() ? t("view") : t("recordShare")}</button>
              </div>
            </td>
          </tr>`;
      }).join("");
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
      document.getElementById("entryModal").classList.add("open");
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

    function splitReceivedAmount() {
      const rawRec = document.getElementById("eReceived").value;
      if (rawRec === "") {
        updateEntryPreview(true);
        return;
      }
      const received = Math.max(0, Number(rawRec || 0));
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
      const parts = [`${fmt(share)} share`];
      if (repaid) parts.push(`${fmt(repaid)} principal`);
      if (interest) parts.push(`${fmt(interest)} int`);
      if (fine) parts.push(`${fmt(fine)} fine`);
      document.getElementById("entryFormulaHint").textContent = parts.join(" + ");
    }

    async function saveEntryModal(forceStatus) {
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
      if (interestManuallyEdited) payload.interest = Number(document.getElementById("eInterest").value || 0);
      if (fineManuallyEdited) payload.fine = Number(document.getElementById("eFine").value || 0);
      await api(`/api/months/${currentMonthId}/entries/${editingMemberId}`, { method: "PUT", body: JSON.stringify(payload) });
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
      const rows = data.entries.map((e) => `
        <tr>
          <td>${MONTHS_EN[e.month]} ${e.year}</td>
          <td class="r">${fmt(e.share)}</td>
          <td class="r">${fmt(e.repaid_amount)}</td>
          <td class="r">${fmt(e.interest)}</td>
          <td class="r">${fmt(e.fine)}</td>
          <td class="r"><strong>${fmt(e.total_payable)}</strong></td>
          <td class="c"><span class="tag ${e.paid_status === "PAID" ? "tag-paid" : "tag-pending"}">${e.paid_status}</span></td>
        </tr>`).join("");
      document.getElementById("historyBody").innerHTML = `
        <div class="table-scroll"><table><thead><tr><th>Month</th><th class="r">Share</th><th class="r">Repaid</th><th class="r">Interest</th><th class="r">Fine</th><th class="r">Total</th><th class="c">Status</th></tr></thead>
        <tbody>${rows || '<tr><td colspan="7" class="c muted">No history yet.</td></tr>'}</tbody></table></div>`;
      document.getElementById("historyModal").classList.add("open");
    }
