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

    function showFatalErrorScreen() {
      const screen = document.getElementById("appErrorScreen");
      if (!screen) return;
      screen.classList.remove("hidden");
      screen.setAttribute("aria-hidden", "false");
      document.body.classList.add("app-error-active");
    }

    function openConfirmModal({ title, message, confirmText = "Confirm", danger = true, onConfirm }) {
      document.getElementById("appConfirmTitle").textContent = title || "Confirm";
      document.getElementById("appConfirmMessage").textContent = message || "";
      document.getElementById("appConfirmCancelBtn").textContent = t("cancel");
      const okBtn = document.getElementById("appConfirmOkBtn");
      okBtn.textContent = confirmText;
      okBtn.className = danger ? "btn-danger" : "btn-primary";
      okBtn.onclick = async () => {
        okBtn.disabled = true;
        try {
          closeModal("appConfirmModal");
          await onConfirm();
        } finally {
          okBtn.disabled = false;
        }
      };
      openModal("appConfirmModal");
    }

    async function api(url, opts = {}) {
      const headers = { "Content-Type": "application/json", "X-Society-Id": activeSocietyId, ...(opts.headers || {}) };
      if (treasurerToken) headers["X-Treasurer-Token"] = treasurerToken;
      let res;
      try {
        res = await fetch(`${API_BASE}${url}`, { ...opts, headers });
      } catch (error) {
        showFatalErrorScreen();
        throw error;
      }
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Request failed");
      return data;
    }

    const tableSortStates = new Map();

    function sortValue(cell, type) {
      const value = cell ? (cell.dataset.sortValue ?? cell.textContent.trim()) : "";
      if (type === "number") {
        const numeric = value.replace(/[^\d.-]/g, "");
        return numeric ? Number(numeric) : Number.NaN;
      }
      if (type === "month") {
        const match = value.match(/^(\d{4})-(\d{1,2})$/);
        return match ? Number(match[1]) * 12 + Number(match[2]) : Number.NaN;
      }
      if (type === "date") return Date.parse(value);
      return value;
    }

    function applyTableSort(table, columnIndex, direction) {
      const header = table.tHead?.rows[0]?.cells[columnIndex];
      const body = table.tBodies[0];
      if (!header || !body) return;

      const type = header.dataset.sortType || "text";
      const directionFactor = direction === "desc" ? -1 : 1;
      const rows = Array.from(body.rows).map((row, index) => ({ row, index }));
      rows.sort((left, right) => {
        const a = sortValue(left.row.cells[columnIndex], type);
        const b = sortValue(right.row.cells[columnIndex], type);
        let comparison;
        if (typeof a === "number" && typeof b === "number") {
          const aMissing = Number.isNaN(a);
          const bMissing = Number.isNaN(b);
          comparison = aMissing || bMissing
            ? Number(aMissing) - Number(bMissing)
            : a - b;
        } else {
          comparison = String(a).localeCompare(String(b), undefined, {
            numeric: true,
            sensitivity: "base",
          });
        }
        return comparison ? comparison * directionFactor : left.index - right.index;
      });

      rows.forEach(({ row }) => body.appendChild(row));
      Array.from(table.tHead.rows[0].cells).forEach((cell) => cell.removeAttribute("aria-sort"));
      header.setAttribute("aria-sort", direction === "asc" ? "ascending" : "descending");
      table.dataset.sortColumn = String(columnIndex);
      table.dataset.sortDirection = direction;
      updateMobileSortControl(table, columnIndex, direction);
      if (table.dataset.sortKey) {
        tableSortStates.set(table.dataset.sortKey, { columnIndex, direction });
      }
    }

    function restoreTableSort(table) {
      if (!table) return;
      const saved = tableSortStates.get(table.dataset.sortKey);
      const columnIndex = saved?.columnIndex ?? Number(table.dataset.sortColumn);
      const direction = saved?.direction ?? table.dataset.sortDirection;
      ensureMobileSortControl(table);
      if (Number.isInteger(columnIndex) && direction) {
        applyTableSort(table, columnIndex, direction);
      }
    }

    function ensureMobileSortControl(table) {
      if (!table) return;
      const sortableHeaders = Array.from(table.tHead?.rows[0]?.cells || [])
        .map((header, index) => ({ header, index }))
        .filter(({ header }) => header.dataset.sortType);
      if (!sortableHeaders.length) return;

      const existing = table.previousElementSibling?.classList.contains("table-sort-control")
        ? table.previousElementSibling
        : null;
      if (existing) {
        const select = existing.querySelector("select");
        const directionButton = existing.querySelector("button");
        select.setAttribute("aria-label", t("sortTableBy"));
        select.options[0].textContent = t("sortTableBy");
        sortableHeaders.forEach(({ header, index }) => {
          const option = select.querySelector(`option[value="${index}"]`);
          if (option) option.textContent = header.textContent.trim();
        });
        const direction = table.dataset.sortDirection;
        directionButton.setAttribute(
          "aria-label",
          direction === "asc"
            ? t("sortDescending")
            : direction === "desc" ? t("sortAscending") : t("reverseSortDirection"),
        );
        return;
      }

      const control = document.createElement("div");
      control.className = "table-sort-control";
      const select = document.createElement("select");
      select.setAttribute("aria-label", t("sortTableBy"));
      const placeholder = document.createElement("option");
      placeholder.value = "";
      placeholder.textContent = t("sortTableBy");
      select.appendChild(placeholder);
      sortableHeaders.forEach(({ header, index }) => {
        const option = document.createElement("option");
        option.value = String(index);
        option.textContent = header.textContent.trim();
        select.appendChild(option);
      });
      const directionButton = document.createElement("button");
      directionButton.type = "button";
      directionButton.className = "btn-ghost btn-sm";
      directionButton.textContent = "↑";
      directionButton.setAttribute("aria-label", t("reverseSortDirection"));
      directionButton.disabled = true;
      select.addEventListener("change", () => {
        const columnIndex = Number(select.value);
        if (!select.value) {
          directionButton.disabled = true;
          return;
        }
        applyTableSort(table, columnIndex, "asc");
      });
      directionButton.addEventListener("click", () => {
        if (select.value === "") return;
        const direction = table.dataset.sortDirection === "asc" ? "desc" : "asc";
        applyTableSort(table, Number(select.value), direction);
      });
      control.append(select, directionButton);
      table.parentElement.insertBefore(control, table);
    }

    function updateMobileSortControl(table, columnIndex, direction) {
      const control = table.previousElementSibling;
      if (!control?.classList.contains("table-sort-control")) return;
      const select = control.querySelector("select");
      const directionButton = control.querySelector("button");
      select.value = String(columnIndex);
      select.options[0].disabled = true;
      directionButton.disabled = false;
      directionButton.textContent = direction === "asc" ? "↑" : "↓";
      directionButton.setAttribute("aria-label", direction === "asc" ? t("sortDescending") : t("sortAscending"));
    }

    function sortFromHeader(header) {
      const table = header.closest("table[data-sortable]");
      if (!table) return;
      const columnIndex = Array.from(header.parentElement.cells).indexOf(header);
      const currentColumn = Number(table.dataset.sortColumn);
      const direction = currentColumn === columnIndex && table.dataset.sortDirection === "asc"
        ? "desc"
        : "asc";
      applyTableSort(table, columnIndex, direction);
    }

    document.addEventListener("click", (event) => {
      const header = event.target instanceof Element ? event.target.closest("th[data-sort-type]") : null;
      if (header?.closest("table[data-sortable]")) sortFromHeader(header);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" && event.key !== " ") return;
      const header = event.target instanceof Element ? event.target.closest("th[data-sort-type]") : null;
      if (!header?.closest("table[data-sortable]")) return;
      event.preventDefault();
      sortFromHeader(header);
    });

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
