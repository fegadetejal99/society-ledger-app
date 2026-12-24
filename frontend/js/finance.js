    function openMonthMetaModal() {
      const m = currentSheet.month;
      document.getElementById("mDate").value = m.meeting_date;
      document.getElementById("mOpenCash").value = m.opening_cash;
      document.getElementById("mExtraAdj").value = m.extra_adjustment;
      document.getElementById("mExtraNote").value = m.extra_note || "";
      document.getElementById("mActualCash").value = m.actual_closing_cash ?? "";
      document.getElementById("mActualBank").value = m.actual_closing_bank ?? "";
      document.getElementById("mReconcileNote").value = m.reconciliation_note || "";
      document.getElementById("reconcileCloseBtn").classList.toggle("hidden", readOnly() || m.status === "CLOSED");
      openModal("cashModal");
    }

    async function saveMonthMeta(closeMonth = false) {
      const actualCash = document.getElementById("mActualCash").value;
      const actualBank = document.getElementById("mActualBank").value;
      if (closeMonth && (actualCash === "" || actualBank === "")) {
        alert("Enter both actual closing cash and bank balances before closing the month.");
        return;
      }
      await api(`/api/months/${currentMonthId}`, {
        method: "PATCH",
        body: JSON.stringify({
          meeting_date: document.getElementById("mDate").value,
          opening_cash: Number(document.getElementById("mOpenCash").value || 0),
          extra_adjustment: Number(document.getElementById("mExtraAdj").value || 0),
          extra_note: document.getElementById("mExtraNote").value,
          actual_closing_cash: actualCash === "" ? null : Number(actualCash),
          actual_closing_bank: actualBank === "" ? null : Number(actualBank),
          reconciliation_note: document.getElementById("mReconcileNote").value,
          ...(closeMonth ? { status: "CLOSED" } : {}),
        }),
      });
      closeModal("cashModal");
      toast(closeMonth ? "Month reconciled and closed" : "Cash reconciliation saved");
      await loadMonth(currentMonthId);
    }

    function openRolloverModal() {
      const month = currentSheet.month;
      const sourceNextOrdinal = month.year * 12 + month.month + 1;
      const today = new Date();
      const calendarNextOrdinal = today.getFullYear() * 12 + today.getMonth() + 2;
      const targetOrdinal = Math.max(sourceNextOrdinal, calendarNextOrdinal);
      const nextYear = Math.floor((targetOrdinal - 1) / 12);
      const nextMonth = (targetOrdinal - 1) % 12 + 1;
      const monthNames = lang === "en" ? MONTHS_EN : MONTHS_MR;
      const openingCash = month.actual_closing_cash != null && month.actual_closing_bank != null
        ? Number(month.actual_closing_cash) + Number(month.actual_closing_bank)
        : Number(currentSheet.summary.closing_cash);
      const targetValue = `${nextYear}-${String(nextMonth).padStart(2, "0")}`;

      document.getElementById("rolloverModalTitle").textContent = t("rolloverTitle");
      document.getElementById("rolloverCurrentLabel").textContent = t("rolloverCurrentLabel");
      document.getElementById("rolloverCurrentMonth").textContent = `${monthNames[month.month]} ${month.year}`;
      document.getElementById("rolloverNextLabel").textContent = t("rolloverNextLabel");
      document.getElementById("rolloverCashLabel").textContent = t("rolloverCashLabel");
      document.getElementById("rolloverCarryBalance").textContent = fmt(openingCash);
      document.getElementById("rolloverNotice").textContent = t("rolloverNotice");
      document.getElementById("rolloverTargetLabel").textContent = t("rolloverTargetLabel");
      const targetInput = document.getElementById("rolloverTargetMonth");
      const earliestOrdinal = sourceNextOrdinal;
      const earliestYear = Math.floor((earliestOrdinal - 1) / 12);
      const earliestMonth = (earliestOrdinal - 1) % 12 + 1;
      targetInput.min = `${earliestYear}-${String(earliestMonth).padStart(2, "0")}`;
      targetInput.value = targetValue;
      document.getElementById("rolloverCloseBtn").textContent = t("close");
      document.getElementById("rolloverCancelBtn").textContent = t("cancel");
      document.getElementById("rolloverConfirmBtn").textContent = t("rolloverConfirm");
      updateRolloverTargetPreview();
      openModal("rolloverModal");
    }

    function updateRolloverTargetPreview() {
      const targetValue = document.getElementById("rolloverTargetMonth").value;
      const [year, month] = targetValue.split("-").map(Number);
      const current = currentSheet.month;
      const targetIsLater = year && month >= 1 && month <= 12
        && year * 12 + month > current.year * 12 + current.month;
      const monthNames = lang === "en" ? MONTHS_EN : MONTHS_MR;

      document.getElementById("rolloverNextMonth").textContent = targetIsLater
        ? `${monthNames[month]} ${year}`
        : "—";
      document.getElementById("rolloverTargetHint").textContent = targetIsLater
        ? t("rolloverTargetHint")
        : t("rolloverInvalidTarget");
      document.getElementById("rolloverConfirmBtn").disabled = !targetIsLater;
    }

    async function rolloverMonth() {
      const confirmButton = document.getElementById("rolloverConfirmBtn");
      const [year, month] = document.getElementById("rolloverTargetMonth").value.split("-").map(Number);
      if (!year || !month || year * 12 + month <= currentSheet.month.year * 12 + currentSheet.month.month) {
        updateRolloverTargetPreview();
        return;
      }
      confirmButton.disabled = true;
      try {
        const next = await api(`/api/months/${currentMonthId}/rollover`, {
          method: "POST",
          body: JSON.stringify({ year, month }),
        });
        months = await api("/api/months");
        document.getElementById("monthSelect").innerHTML = months.map((m) => `<option value="${m.id}">${MONTHS_EN[m.month]} ${m.year}</option>`).join("");
        closeModal("rolloverModal");
        await loadMonth(next.month.id);
        toast(t("rolloverSuccess"));
      } catch (error) {
        toast(error.message || String(error));
      } finally {
        confirmButton.disabled = false;
      }
    }

    function openUndoRolloverModal() {
      if (!currentSheet.can_undo_rollover) return;
      const target = currentSheet.month;
      const source = months.find((month) => Number(month.id) === Number(target.rollover_source_month_id));
      if (!source) {
        toast(t("undoRolloverSourceMissing"));
        return;
      }
      const monthNames = lang === "en" ? MONTHS_EN : MONTHS_MR;
      document.getElementById("undoRolloverModalTitle").textContent = t("undoRolloverTitle");
      document.getElementById("undoRolloverSourceLabel").textContent = t("undoRolloverSourceLabel");
      document.getElementById("undoRolloverSourceMonth").textContent =
        `${monthNames[source.month]} ${source.year}`;
      document.getElementById("undoRolloverTargetLabel").textContent = t("undoRolloverTargetLabel");
      document.getElementById("undoRolloverTargetMonth").textContent =
        `${monthNames[target.month]} ${target.year}`;
      document.getElementById("undoRolloverWarning").textContent = t("undoRolloverWarning");
      document.getElementById("undoRolloverCloseBtn").textContent = t("close");
      document.getElementById("undoRolloverCancelBtn").textContent = t("cancel");
      document.getElementById("undoRolloverConfirmBtn").textContent = t("undoRolloverConfirm");
      openModal("undoRolloverModal");
    }

    async function undoRollover() {
      const confirmButton = document.getElementById("undoRolloverConfirmBtn");
      confirmButton.disabled = true;
      try {
        const restored = await api(`/api/months/${currentMonthId}/undo-rollover`, {
          method: "POST",
          body: JSON.stringify({}),
        });
        months = await api("/api/months");
        document.getElementById("monthSelect").innerHTML =
          months.map((month) => `<option value="${month.id}">${MONTHS_EN[month.month]} ${month.year}</option>`).join("");
        closeModal("undoRolloverModal");
        await loadMonth(restored.month.id);
        toast(t("undoRolloverSuccess"));
      } catch (error) {
        toast(error.message || String(error));
      } finally {
        confirmButton.disabled = false;
      }
    }
