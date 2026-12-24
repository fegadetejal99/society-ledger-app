    const societyQuery = () => `society=${encodeURIComponent(activeSocietyId)}`;

    const readOnly = () => authState.pin_enabled && !authState.unlocked;
    const fmt = (n) => {
      const sym = (currentSheet && currentSheet.settings.currency) || "₹";
      const loc = (currentSheet && currentSheet.settings.locale) || "en-IN";
      return sym + Number(n || 0).toLocaleString(loc);
    };
    const esc = (s) => String(s || "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

    function toast(msg) {
      const el = document.getElementById("toast");
      el.textContent = msg;
      el.classList.add("show");
      setTimeout(() => el.classList.remove("show"), 2200);
    }

    async function api(url, opts = {}) {
      const headers = { "Content-Type": "application/json", "X-Society-Id": activeSocietyId, ...(opts.headers || {}) };
      if (treasurerToken) headers["X-Treasurer-Token"] = treasurerToken;
      const res = await fetch(`${API_BASE}${url}`, { ...opts, headers });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Request failed");
      return data;
    }

    function toggleMenu(e) {
      e.stopPropagation();
      document.getElementById("mainMenu").classList.toggle("open");
    }
    document.addEventListener("click", () => document.getElementById("mainMenu").classList.remove("open"));

    function closeModal(id) { document.getElementById(id).classList.remove("open"); }

    function switchMainTab(tab) {
      mainTab = tab;
      document.querySelectorAll("[data-main-tab]").forEach((b) =>
        b.classList.toggle("active", b.dataset.mainTab === tab)
      );
      document.getElementById("tabPanelMembers").classList.toggle("hidden", tab !== "members");
      document.getElementById("tabPanelLoans").classList.toggle("hidden", tab !== "loans");
      document.getElementById("tabPanelCash").classList.toggle("hidden", tab !== "cash");
    }

    function setLoanFilter(filter) {
      loanFilter = filter;
      document.querySelectorAll("[data-loan-filter]").forEach((b) =>
        b.classList.toggle("active", b.dataset.loanFilter === filter)
      );
      renderLoansSection();
    }
