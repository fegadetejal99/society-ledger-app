    function getRolloverPendingDetails() {
      const { month, settings, entries } = currentSheet;
      const lastDay = new Date(month.year, month.month, 0).getDate();
      const dueDay = Math.min(Math.max(1, Number(settings.due_day || 20)), lastDay);
      const dueDate = new Date(month.year, month.month - 1, dueDay);
      const today = new Date();
      const daysLate = Math.max(
        0,
        Math.floor(
          (Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())
            - Date.UTC(dueDate.getFullYear(), dueDate.getMonth(), dueDate.getDate()))
            / 86400000,
        ),
      );
      const finePerDay = Number(settings.fine_per_day || 10);
      const accruedFine = Math.round(daysLate * finePerDay);
      const items = [];
      let totalDue = 0;

      for (const entry of entries) {
        const unpaidDiff = Math.max(0, Number(entry.total_payable || 0) - Number(entry.paid_amount || 0));
        const shortfall = Math.max(0, Number(entry.closing_due || 0));
        const baseDue = Math.max(unpaidDiff, shortfall);
        const extraFine = baseDue > 0 ? Math.max(0, accruedFine - Number(entry.fine || 0)) : 0;
        const memberTotal = baseDue + extraFine;
        if (memberTotal > 0) {
          totalDue += memberTotal;
          items.push({
            member_id: entry.member_id,
            sr_no: entry.sr_no,
            name: entry.name,
            unpaid_diff: unpaidDiff,
            shortfall,
            base_due: baseDue,
            extra_fine: extraFine,
            days_late: daysLate,
            fine_per_day: finePerDay,
            total: memberTotal,
          });
        }
      }
      return { pending_member_count: items.length, total_due: totalDue, items };
    }

    function getRolloverPreview() {
      if (currentSheet.rollover_preview) return currentSheet.rollover_preview;
      const details = getRolloverPendingDetails();
      return { pending_member_count: details.pending_member_count, total_due: details.total_due };
    }

    function openPendingMemberFromRollover(memberId) {
      closeModal("rolloverModal");
      openEntryModal(memberId);
    }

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
      const pendingMemberCount = Number(getRolloverPreview().pending_member_count || 0);
      if (closeMonth && pendingMemberCount > 0) {
        toast(t("monthClosePending").replace("{count}", String(pendingMemberCount)));
        return;
      }
      if (closeMonth && (actualCash === "" || actualBank === "")) {
        toast("Enter both actual closing cash and bank balances before closing the month.");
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
      const monthNames = getMonthNames();
      const pendingCloseDate = new Date(month.year, month.month, 1);
      const rolloverPreview = getRolloverPreview();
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
      const rolloverDetails = getRolloverPendingDetails();
      const pendingCount = Number(rolloverPreview.pending_member_count || rolloverDetails.pending_member_count || 0);
      let duesLabel = t("rolloverDuesLabel").replace("{count}", String(pendingCount));
      if (pendingCount === 1) duesLabel = duesLabel.replace("1 members", "1 member");
      document.getElementById("rolloverDuesLabel").textContent = duesLabel;
      document.getElementById("rolloverDuesValue").textContent = fmt(rolloverPreview.total_due || 0);

      const pendingBox = document.getElementById("rolloverPendingMembers");
      if (rolloverDetails.items.length > 0) {
        pendingBox.classList.remove("hidden");
        pendingBox.innerHTML = rolloverDetails.items.map((item) => {
          const reasonParts = [];
          if (item.shortfall > 0 && item.shortfall >= item.unpaid_diff) {
            reasonParts.push(`${fmt(item.shortfall)} shortfall due`);
          } else if (item.unpaid_diff > 0) {
            reasonParts.push(`${fmt(item.unpaid_diff)} unpaid`);
          }
          if (item.extra_fine > 0) {
            reasonParts.push(`${fmt(item.extra_fine)} late fine (${item.days_late}d x ${fmt(item.fine_per_day)})`);
          }
          return `
            <div class="rollover-pending-item">
              <div style="min-width:0;">
                <strong>${item.sr_no}. ${esc(item.name)}</strong>
                <div class="breakdown">${reasonParts.join(" + ")} = <strong>${fmt(item.total)}</strong></div>
              </div>
              <button type="button" class="btn-ghost btn-sm" onclick="openPendingMemberFromRollover(${item.member_id})">${t("recordShare")}</button>
            </div>
          `;
        }).join("");
      } else {
        pendingBox.classList.add("hidden");
        pendingBox.innerHTML = "";
      }
      document.getElementById("rolloverPendingCloseLabel").textContent = t("rolloverPendingCloseLabel");
      document.getElementById("rolloverPendingCloseDate").textContent =
        `${pendingCloseDate.getDate()} ${monthNames[pendingCloseDate.getMonth() + 1]} ${pendingCloseDate.getFullYear()}`;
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
      const monthNames = getMonthNames();
      const pendingMemberCount = Number(getRolloverPreview().pending_member_count || 0);
      const eligibleCloseDate = new Date(current.year, current.month, 1);
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      const canCloseWithPending = !pendingMemberCount || today >= eligibleCloseDate;

      document.getElementById("rolloverNextMonth").textContent = targetIsLater
        ? `${monthNames[month]} ${year}`
        : "—";
      document.getElementById("rolloverTargetHint").textContent = targetIsLater
        ? t("rolloverTargetHint")
        : t("rolloverInvalidTarget");
      document.getElementById("rolloverEligibilityHint").textContent =
        pendingMemberCount && !canCloseWithPending
          ? t("rolloverPendingWait").replace("{date}", document.getElementById("rolloverPendingCloseDate").textContent)
          : "";
      document.getElementById("rolloverConfirmBtn").disabled = !targetIsLater || !canCloseWithPending;
    }

    async function rolloverMonth() {
      const confirmButton = document.getElementById("rolloverConfirmBtn");
      const [year, month] = document.getElementById("rolloverTargetMonth").value.split("-").map(Number);
      if (!year || !month || year * 12 + month <= currentSheet.month.year * 12 + currentSheet.month.month) {
        updateRolloverTargetPreview();
        return;
      }
      const pendingMemberCount = Number(getRolloverPreview().pending_member_count || 0);
      const eligibleCloseDate = new Date(currentSheet.month.year, currentSheet.month.month, 1);
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      if (pendingMemberCount && today < eligibleCloseDate) {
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
        document.getElementById("monthSelect").innerHTML = months.map((m) => `<option value="${m.id}">${monthNames[m.month]} ${m.year}</option>`).join("");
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
      const monthNames = getMonthNames();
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
        const undoMonths = getMonthNames();
        document.getElementById("monthSelect").innerHTML =
          months.map((month) => `<option value="${month.id}">${undoMonths[month.month]} ${month.year}</option>`).join("");
        closeModal("undoRolloverModal");
        await loadMonth(restored.month.id);
        toast(t("undoRolloverSuccess"));
      } catch (error) {
        toast(error.message || String(error));
      } finally {
        confirmButton.disabled = false;
      }
    }
