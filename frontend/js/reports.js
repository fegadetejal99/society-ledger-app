    function openExportModal() {
      const monthNames = getMonthNames();
      const opts = months.map((m) => `<option value="${m.id}">${monthNames[m.month]} ${m.year} (${m.status})</option>`);
      opts.push(`<option value="all">All Months (Complete Archive)</option>`);
      const sel = document.getElementById("exportTarget");
      sel.innerHTML = opts.join("");
      sel.value = String(currentMonthId);
      openModal("exportModal");
    }

    function runExport(kind) {
      const target = document.getElementById("exportTarget").value;
      const q = societyQuery();
      if (kind === "pdf") window.open(`${API_BASE}/report/${target}?${q}&print=1`, "_blank");
      if (kind === "preview") window.open(`${API_BASE}/report/${target}?${q}`, "_blank");
      if (kind === "xlsx") window.location = target === "all" ? `${API_BASE}/api/export/all.xlsx?${q}` : `${API_BASE}/api/months/${target}/export.xlsx?${q}`;
      if (kind === "csv") window.location = target === "all" ? `${API_BASE}/api/export/all.csv?${q}` : `${API_BASE}/api/months/${target}/export?${q}`;
      if (kind === "copy") { navigator.clipboard.writeText(`${API_BASE}/report/${target}?${q}`); toast("Report link copied"); }
      closeModal("exportModal");
    }
