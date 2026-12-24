    function openMonthMetaModal() {
      const m = currentSheet.month;
      document.getElementById("mDate").value = m.meeting_date;
      document.getElementById("mOpenCash").value = m.opening_cash;
      document.getElementById("mExtraAdj").value = m.extra_adjustment;
      document.getElementById("mExtraNote").value = m.extra_note || "";
      document.getElementById("cashModal").classList.add("open");
    }

    async function saveMonthMeta() {
      await api(`/api/months/${currentMonthId}`, {
        method: "PATCH",
        body: JSON.stringify({
          meeting_date: document.getElementById("mDate").value,
          opening_cash: Number(document.getElementById("mOpenCash").value || 0),
          extra_adjustment: Number(document.getElementById("mExtraAdj").value || 0),
          extra_note: document.getElementById("mExtraNote").value,
        }),
      });
      closeModal("cashModal");
      toast("Cash summary saved");
      await loadMonth(currentMonthId);
    }

    async function rolloverMonth() {
      if (!confirm("Close this month and create the next month? An automatic backup snapshot will be saved first.")) return;
      const next = await api(`/api/months/${currentMonthId}/rollover`, { method: "POST", body: "{}" });
      months = await api("/api/months");
      document.getElementById("monthSelect").innerHTML = months.map((m) => `<option value="${m.id}">${MONTHS_EN[m.month]} ${m.year}</option>`).join("");
      await loadMonth(next.month.id);
      toast("Month rolled over & backup saved");
    }
