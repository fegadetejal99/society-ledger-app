    let editingDirectoryMember = null;
    let pendingMemberPatch = null;
    let exitingMemberSettlement = null;

    async function openMembersModal() {
      const list = await api("/api/members");
      const totalShares = list.reduce((a, m) => a + Number(m.total_share || 0), 0);
      const totalLoans = list.reduce((a, m) => a + Number(m.current_loan_balance || 0), 0);
      const totalInt = list.reduce((a, m) => a + Number(m.total_interest_paid || 0), 0);
      const maxM = Number((currentSheet && currentSheet.settings.max_members) || 0);
      const isFull = maxM > 0 && list.length >= maxM;
      const formEl = document.getElementById("addMemberForm");
      const limitBanner = document.getElementById("memberLimitBanner");
      formEl.classList.toggle("hidden", readOnly() || isFull);
      limitBanner.classList.toggle("hidden", !isFull);
      if (isFull) {
        limitBanner.innerHTML = `<span><strong>${esc(t("memberLimitReached").replace("{count}", list.length).replace("{max}", maxM))}</strong></span>`;
      }
      const capLabel = maxM > 0 ? `<strong>${list.length} / ${maxM}</strong>` : `<strong>${list.length}</strong>`;
      document.getElementById("membersList").innerHTML = `
        <div class="muted" style="margin-bottom:10px;">
          ${capLabel} members · Total Shares: <strong>${fmt(totalShares)}</strong> · Active Loans: <strong>${fmt(totalLoans)}</strong> · Interest Paid: <strong>${fmt(totalInt)}</strong>
        </div>
        <div class="table-scroll">
          <table data-sortable data-sort-key="member-admin">
            <thead>
              <tr>
                <th>#</th>
                <th data-sort-type="text" tabindex="0">Member</th>
                <th class="r" data-sort-type="number" tabindex="0">Total Share</th>
                <th class="r" data-sort-type="number" tabindex="0">Loan Balance</th>
                <th class="r" data-sort-type="number" tabindex="0">Interest Paid</th>
                <th class="c" data-sort-type="number" tabindex="0">Paid Months</th>
                <th class="r"></th>
              </tr>
            </thead>
            <tbody>
              ${list.map((m) => {
                const sub = [];
                if (m.phone) sub.push(esc(m.phone));
                if (m.loans_taken) sub.push(`${m.loans_taken} loan(s)`);
                if (m.closing_credit) sub.push(`<span class="credit-txt">${fmt(m.closing_credit)} credit</span>`);
                if (m.closing_due) sub.push(`<span class="due-txt">${fmt(m.closing_due)} due</span>`);
                const actions = readOnly()
                  ? `<div class="member-dir-actions">
                       <button class="btn-ghost btn-sm" onclick="openMemberPassbook(${m.id})">Passbook</button>
                       <button class="btn-ghost btn-sm" onclick="closeModal('membersModal');showHistory(${m.id})">${t("view")}</button>
                     </div>`
                  : `<div class="member-dir-actions">
                       <button class="btn-ghost btn-sm" onclick="openMemberPassbook(${m.id})">Passbook</button>
                       <button class="btn-ghost btn-sm" onclick="closeModal('membersModal');showHistory(${m.id})">${t("historyBtn")}</button>
                       <button class="btn-ghost btn-sm" onclick="openEditMemberModal(${m.id})">${t("edit")}</button>
                       <button class="btn-danger btn-sm" onclick="openDeleteMemberModal(${m.id})">${t("del")}</button>
                     </div>`;
                return `
                  <tr>
                    <td class="muted" data-sort-value="${m.sr_no}">${m.sr_no}</td>
                    <td data-sort-value="${esc(m.name)}">
                      <strong>${esc(m.name)}</strong>
                      ${sub.length ? `<div class="breakdown">${sub.join(" · ")}</div>` : ""}
                    </td>
                    <td class="r" data-sort-value="${m.total_share}">${fmt(m.total_share)}</td>
                    <td class="r" data-sort-value="${m.current_loan_balance}">${m.current_loan_balance ? `<strong>${fmt(m.current_loan_balance)}</strong>` : '<span class="muted">—</span>'}</td>
                    <td class="r" data-sort-value="${m.total_interest_paid}">${m.total_interest_paid ? fmt(m.total_interest_paid) : '<span class="muted">—</span>'}</td>
                    <td class="c" data-sort-value="${m.months_paid}">${m.months_paid}/${m.months_recorded}</td>
                    <td class="r">${actions}</td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>`;
      window._lastDirectoryMembers = list;
      restoreTableSort(document.querySelector("#membersList table[data-sort-key='member-admin']"));
      openModal("membersModal");
    }

    function openEditMemberModal(memberId) {
      const list = window._lastDirectoryMembers || [];
      const member = list.find((m) => m.id === memberId);
      if (!member) return;
      editingDirectoryMember = member;
      pendingMemberPatch = null;
      document.getElementById("editMemberModalTitle").textContent = `${t("editMemberTitle")} · ${member.name}`;
      document.getElementById("emSr").value = member.sr_no;
      document.getElementById("emName").value = member.name || "";
      document.getElementById("emPhone").value = member.phone || "";
      document.getElementById("emNotes").value = member.notes || "";
      document.getElementById("emLabelSr").textContent = t("emLabelSr");
      document.getElementById("emLabelPhone").textContent = t("mobileNumber");
      document.getElementById("emLabelName").textContent = t("emLabelName");
      document.getElementById("emLabelNotes").textContent = t("emLabelNotes");
      document.getElementById("emCancelBtn").textContent = t("cancel");
      document.getElementById("emReviewBtn").textContent = t("saveChanges");
      document.getElementById("emConfirmIntro").textContent = t("emConfirmIntro");
      document.getElementById("emBackBtn").textContent = t("wBack");
      document.getElementById("emConfirmBtn").textContent = t("emConfirmBtn");
      document.getElementById("editMemberError").classList.add("hidden");
      document.getElementById("editMemberFormPane").classList.remove("hidden");
      document.getElementById("editMemberConfirmPane").classList.add("hidden");
      closeModal("membersModal");
      openModal("memberEditModal");
    }

    function reviewMemberEdit() {
      if (!editingDirectoryMember) return;
      const errEl = document.getElementById("editMemberError");
      errEl.classList.add("hidden");
      const sr_no = Number(document.getElementById("emSr").value);
      const name = document.getElementById("emName").value.trim();
      const phone = document.getElementById("emPhone").value.trim();
      const notes = document.getElementById("emNotes").value.trim();

      if (!name) {
        errEl.textContent = t("wEnterMemberName");
        errEl.classList.remove("hidden");
        return;
      }
      if (!Number.isInteger(sr_no) || sr_no < 1) {
        errEl.textContent = t("emInvalidSr");
        errEl.classList.remove("hidden");
        return;
      }
      if (phone) {
        const digits = phone.replace(/\D/g, "");
        if (digits.length < 7 || digits.length > 15) {
          errEl.textContent = t("enterMobile");
          errEl.classList.remove("hidden");
          return;
        }
      }

      const patch = {};
      const changes = [];
      if (sr_no !== Number(editingDirectoryMember.sr_no)) {
        patch.sr_no = sr_no;
        changes.push([t("emLabelSr"), editingDirectoryMember.sr_no, sr_no]);
      }
      if (name !== String(editingDirectoryMember.name || "")) {
        patch.name = name;
        changes.push([t("emLabelName"), editingDirectoryMember.name || "—", name]);
      }
      if (phone !== String(editingDirectoryMember.phone || "")) {
        patch.phone = phone;
        changes.push([t("mobileNumber"), editingDirectoryMember.phone || "—", phone || "—"]);
      }
      if (notes !== String(editingDirectoryMember.notes || "")) {
        patch.notes = notes;
        changes.push([t("emLabelNotes"), editingDirectoryMember.notes || "—", notes || "—"]);
      }
      if (!changes.length) {
        toast(t("emNoChanges"));
        closeModal("memberEditModal");
        openMembersModal();
        return;
      }

      pendingMemberPatch = patch;
      document.getElementById("emConfirmDiff").innerHTML = changes
        .map(([label, oldVal, newVal]) => `<div class="summary-row"><span>${esc(label)}</span><span><span class="muted">${esc(oldVal)}</span> → <strong>${esc(newVal)}</strong></span></div>`)
        .join("");
      document.getElementById("editMemberFormPane").classList.add("hidden");
      document.getElementById("editMemberConfirmPane").classList.remove("hidden");
    }

    function cancelMemberEditConfirm() {
      document.getElementById("editMemberConfirmPane").classList.add("hidden");
      document.getElementById("editMemberFormPane").classList.remove("hidden");
    }

    async function confirmMemberEdit() {
      if (!editingDirectoryMember || !pendingMemberPatch) return;
      try {
        await api(`/api/members/${editingDirectoryMember.id}`, {
          method: "PATCH",
          body: JSON.stringify(pendingMemberPatch),
        });
        closeModal("memberEditModal");
        editingDirectoryMember = null;
        pendingMemberPatch = null;
        toast(t("memberUpdated"));
        if (currentMonthId) await loadMonth(currentMonthId);
        await openMembersModal();
      } catch (err) {
        cancelMemberEditConfirm();
        const errEl = document.getElementById("editMemberError");
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    }

    async function openDeleteMemberModal(memberId) {
      try {
        const s = await api(`/api/members/${memberId}/settlement`);
        exitingMemberSettlement = s;
        document.getElementById("delMemberModalTitle").textContent = `${t("delMemberTitle")} · ${s.member.name}`;
        document.getElementById("delMemberNoteLabel").textContent = t("delMemberNoteLabel");
        document.getElementById("delMemberNote").value = "";
        document.getElementById("delMemberHint").textContent = t("delMemberHint");
        document.getElementById("delMemberCancelBtn").textContent = t("cancel");
        document.getElementById("delMemberConfirmBtn").textContent = t("delMemberConfirmBtn");

        const netCls = s.direction === "society_pays_member"
          ? "payout"
          : s.direction === "member_pays_society" ? "collect" : "even";
        const netLabel = s.direction === "society_pays_member"
          ? t("settlementSocietyPays")
          : s.direction === "member_pays_society" ? t("settlementMemberPays") : t("settlementEven");
        const netAmt = Math.abs(Number(s.net_payout || 0));

        document.getElementById("delMemberSettlementBody").innerHTML = `
          <div class="settlement-box">
            <div class="summary-row"><span>${t("settleShareRefund")}</span><span class="credit-txt">+ ${fmt(s.share_refund)}</span></div>
            ${s.advance_credit ? `<div class="summary-row"><span>${t("settleAdvanceCredit")}</span><span class="credit-txt">+ ${fmt(s.advance_credit)}</span></div>` : ""}
            <div class="summary-row"><span>${t("settleLoanBalance")}</span><span class="due-txt">− ${fmt(s.loan_balance)}</span></div>
            ${s.pending_interest_fine ? `<div class="summary-row"><span>${t("settlePendingIntFine")}</span><span class="due-txt">− ${fmt(s.pending_interest_fine)}</span></div>` : ""}
            ${s.shortfall_due ? `<div class="summary-row"><span>${t("settleShortfallDue")}</span><span class="due-txt">− ${fmt(s.shortfall_due)}</span></div>` : ""}
            <div class="settlement-net ${netCls}">
              <span>${netLabel}</span>
              <span>${fmt(netAmt)}</span>
            </div>
            <div class="muted" style="margin-top:8px;font-size:11.5px;">${t("settlementFormulaNote")}</div>
          </div>
        `;
        closeModal("membersModal");
        openModal("memberDeleteModal");
      } catch (err) {
        toast(err.message);
      }
    }

    async function confirmMemberSettlementExit() {
      if (!exitingMemberSettlement) return;
      const memberId = exitingMemberSettlement.member.id;
      const memberName = exitingMemberSettlement.member.name;
      const note = document.getElementById("delMemberNote").value.trim();
      const btn = document.getElementById("delMemberConfirmBtn");
      btn.disabled = true;
      try {
        await api(`/api/members/${memberId}/settle-delete`, {
          method: "POST",
          body: JSON.stringify({ note }),
        });
        closeModal("memberDeleteModal");
        exitingMemberSettlement = null;
        toast(t("memberSettledExited").replace("{name}", memberName));
        if (currentMonthId) await loadMonth(currentMonthId);
        await openMembersModal();
      } catch (err) {
        toast(err.message);
      } finally {
        btn.disabled = false;
      }
    }

    async function addMember() {
      const name = document.getElementById("newMemberName").value.trim();
      if (!name) return toast(t("wEnterMemberName"));
      const phone = document.getElementById("newMemberPhone").value.trim();
      const phoneDigits = phone.replace(/\D/g, "");
      if (phoneDigits.length < 7 || phoneDigits.length > 15) return toast(t("enterMobile"));
      try {
        await api("/api/members", {
          method: "POST",
          body: JSON.stringify({ sr_no: document.getElementById("newMemberSr").value || null, name, phone }),
        });
      } catch (err) {
        toast(err.message);
        return openMembersModal();
      }
      document.getElementById("newMemberName").value = "";
      document.getElementById("newMemberPhone").value = "";
      document.getElementById("newMemberSr").value = "";
      toast("Member added");
      await openMembersModal();
      await loadMonth(currentMonthId);
    }
