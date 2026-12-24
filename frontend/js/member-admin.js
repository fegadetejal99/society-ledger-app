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
        limitBanner.innerHTML = lang === "en"
          ? `<span><strong>Member limit reached (${list.length}/${maxM}).</strong> Increase Max Members in Settings to add more.</span>`
          : `<span><strong>सभासद मर्यादा पूर्ण (${list.length}/${maxM}).</strong> अधिक सभासद जोडण्यासाठी सेटिंग्जमध्ये मर्यादा वाढवा.</span>`;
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
                    <td class="r"><button class="btn-ghost btn-sm" onclick="closeModal('membersModal');showHistory(${m.id})">History</button></td>
                  </tr>`;
              }).join("")}
            </tbody>
          </table>
        </div>`;
      restoreTableSort(document.querySelector("#membersList table[data-sort-key='member-admin']"));
      openModal("membersModal");
    }

    async function addMember() {
      const name = document.getElementById("newMemberName").value.trim();
      if (!name) return alert("Enter member name");
      const phone = document.getElementById("newMemberPhone").value.trim();
      const phoneDigits = phone.replace(/\D/g, "");
      if (phoneDigits.length < 7 || phoneDigits.length > 15) return alert("Enter a valid mobile number (7–15 digits).");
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
