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
      const menu = document.getElementById("mainMenu");
      const isOpen = menu.classList.toggle("open");
      document.getElementById("menuBtn").setAttribute("aria-expanded", String(isOpen));
    }

    function closeMenu(restoreFocus = false) {
      const menu = document.getElementById("mainMenu");
      if (!menu) return;
      menu.classList.remove("open");
      const menuButton = document.getElementById("menuBtn");
      menuButton.setAttribute("aria-expanded", "false");
      if (restoreFocus) menuButton.focus();
    }

    document.addEventListener("click", () => closeMenu());

    const modalReturnFocus = new Map();
    const focusableSelector =
      'button:not(:disabled), input:not(:disabled):not([type="hidden"]), select:not(:disabled), textarea:not(:disabled), a[href], [tabindex]:not([tabindex="-1"])';

    function getFocusableElements(modal) {
      return Array.from(modal.querySelectorAll(focusableSelector))
        .filter((element) => element.getClientRects().length > 0);
    }

    function openModal(id) {
      const backdrop = document.getElementById(id);
      const modal = backdrop && backdrop.querySelector(".modal");
      if (!backdrop || !modal) throw new Error(`Modal "${id}" was not found`);

      const activeElement = document.activeElement;
      if (activeElement instanceof HTMLElement && !modal.contains(activeElement)) {
        modalReturnFocus.set(id, activeElement);
      }

      const title = modal.querySelector(".modal-head h2, .modal-head h3");
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      if (title) {
        if (!title.id) title.id = `${id}Title`;
        modal.setAttribute("aria-labelledby", title.id);
      }
      if (!modal.hasAttribute("tabindex")) modal.tabIndex = -1;

      backdrop.classList.add("open");
      document.body.classList.add("modal-open");
      const firstFocusable = getFocusableElements(modal)[0];
      (firstFocusable || modal).focus({ preventScroll: true });
    }

    function closeModal(id) {
      const backdrop = document.getElementById(id);
      if (!backdrop) return;
      backdrop.classList.remove("open");
      if (!document.querySelector(".backdrop.open")) document.body.classList.remove("modal-open");
      const returnFocus = modalReturnFocus.get(id);
      modalReturnFocus.delete(id);
      if (returnFocus && returnFocus.isConnected) returnFocus.focus({ preventScroll: true });
    }

    document.addEventListener("keydown", (event) => {
      const openBackdrops = document.querySelectorAll(".backdrop.open");
      const backdrop = openBackdrops[openBackdrops.length - 1];
      if (backdrop) {
        if (event.key === "Escape") {
          event.preventDefault();
          closeModal(backdrop.id);
          return;
        }
        if (event.key === "Tab") {
          const modal = backdrop.querySelector(".modal");
          const focusable = getFocusableElements(modal);
          if (!focusable.length) {
            event.preventDefault();
            modal.focus();
            return;
          }
          const first = focusable[0];
          const last = focusable[focusable.length - 1];
          if (event.shiftKey && (document.activeElement === first || !modal.contains(document.activeElement))) {
            event.preventDefault();
            last.focus();
          } else if (!event.shiftKey && (document.activeElement === last || !modal.contains(document.activeElement))) {
            event.preventDefault();
            first.focus();
          }
          return;
        }
      }

      const menu = document.getElementById("mainMenu");
      if (event.key === "Escape" && menu && menu.classList.contains("open")) {
        closeMenu(true);
        return;
      }

      if (!(event.target instanceof HTMLElement) || !event.target.matches("[data-main-tab]")) return;
      const tabs = Array.from(document.querySelectorAll("[data-main-tab]"));
      const currentIndex = tabs.indexOf(event.target);
      let nextIndex;
      if (event.key === "ArrowRight") nextIndex = (currentIndex + 1) % tabs.length;
      else if (event.key === "ArrowLeft") nextIndex = (currentIndex - 1 + tabs.length) % tabs.length;
      else if (event.key === "Home") nextIndex = 0;
      else if (event.key === "End") nextIndex = tabs.length - 1;
      else return;
      event.preventDefault();
      tabs[nextIndex].focus();
      switchMainTab(tabs[nextIndex].dataset.mainTab);
    });

    function switchMainTab(tab) {
      mainTab = tab;
      document.querySelectorAll("[data-main-tab]").forEach((button) => {
        const isSelected = button.dataset.mainTab === tab;
        button.classList.toggle("active", isSelected);
        button.setAttribute("aria-selected", String(isSelected));
        button.tabIndex = isSelected ? 0 : -1;
      });
      document.querySelectorAll("[role='tabpanel']").forEach((panel) => {
        const isSelected = panel.id === `tabPanel${tab[0].toUpperCase()}${tab.slice(1)}`;
        panel.classList.toggle("hidden", !isSelected);
        panel.setAttribute("aria-hidden", String(!isSelected));
      });
    }

    function setLoanFilter(filter) {
      loanFilter = filter;
      document.querySelectorAll("[data-loan-filter]").forEach((button) => {
        const isSelected = button.dataset.loanFilter === filter;
        button.classList.toggle("active", isSelected);
        button.setAttribute("aria-pressed", String(isSelected));
      });
      renderLoansSection();
    }

    function getReminderStatus(entry) {
      if (entry.paid_status === "PAID") return { state: "PAID", daysUntilDue: null };
      const month = currentSheet.month;
      const settings = currentSheet.settings;
      const lastDay = new Date(month.year, month.month, 0).getDate();
      const dueDay = Math.min(Math.max(1, Number(settings.due_day || 20)), lastDay);
      const due = new Date(month.year, month.month - 1, dueDay);
      const today = new Date();
      today.setHours(0, 0, 0, 0);
      const daysUntilDue = Math.round((due - today) / 86400000);
      if (daysUntilDue < 0) return { state: "OVERDUE", daysUntilDue };
      if (daysUntilDue <= Number(settings.reminder_days_before_due || 0)) {
        return { state: "UPCOMING", daysUntilDue };
      }
      return { state: "NOT_DUE", daysUntilDue };
    }
