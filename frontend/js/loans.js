    function openAddLoanModal() {
      document.getElementById("loanMemberSelect").innerHTML = currentSheet.entries
        .map((e) => `<option value="${e.member_id}">${e.sr_no}. ${esc(e.name)}</option>`).join("");
      openModal("loanModal");
    }

    async function addLoan() {
      const amount = Number(document.getElementById("loanAmount").value || 0);
      if (!amount || amount <= 0) return toast("Enter a valid loan amount");
      await api(`/api/months/${currentMonthId}/loans`, {
        method: "POST",
        body: JSON.stringify({
          member_id: Number(document.getElementById("loanMemberSelect").value),
          amount,
          term_months: document.getElementById("loanTerm").value ? Number(document.getElementById("loanTerm").value) : 0,
          purpose: document.getElementById("loanPurpose").value,
          status: document.getElementById("loanStatus").value,
        }),
      });
      document.getElementById("loanAmount").value = "";
      document.getElementById("loanTerm").value = "";
      document.getElementById("loanPurpose").value = "";
      closeModal("loanModal");
      toast("Loan added");
      await loadMonth(currentMonthId);
    }

    async function disburseLoan(id) {
      await api(`/api/loans/${id}`, { method: "PATCH", body: JSON.stringify({ status: "DISBURSED" }) });
      toast("Loan disbursed");
      await loadMonth(currentMonthId);
    }

    function deleteLoan(id) {
      openConfirmModal({
        title: "Delete Loan",
        message: "Permanently delete this loan record?",
        confirmText: t("del"),
        danger: true,
        onConfirm: async () => {
          try {
            await api(`/api/loans/${id}`, { method: "DELETE" });
            toast("Loan deleted");
            await loadMonth(currentMonthId);
          } catch (error) {
            toast(error.message);
          }
        },
      });
    }

    function loanScreenContext() {
      return {
        t: t,
        fmt: fmt,
        esc: esc,
        lang: lang,
        monthNames: getMonthNames(),
        societyId: activeSocietyId,
      };
    }

    function renderLoansSection() {
      const context = loanScreenContext();
      LoanScreen.render({
        sheet: currentSheet,
        filter: loanFilter,
        readOnly: readOnly(),
        context: context,
      });
    }

    function loadLoanHistory() {
      LoanScreen.loadHistory(api, activeSocietyId, loanScreenContext());
    }

    function viewLoanHistory(memberId) {
      LoanScreen.openHistory(memberId, loanScreenContext());
    }

    async function viewLoanSchedule(memberId) {
      try {
        const schedule = await api(`/api/members/${memberId}/loan-schedule`);
        LoanScreen.openSchedule(schedule, loanScreenContext());
      } catch (error) {
        toast(error.message);
      }
    }
