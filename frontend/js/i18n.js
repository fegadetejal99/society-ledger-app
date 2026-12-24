    const t = (key) => (I18N[lang] && I18N[lang][key]) || I18N.en[key] || key;

    function populateLangSelects() {
      const optionsHtml = LANG_OPTIONS.map(
        (opt) => `<option value="${opt.code}">${opt.label}</option>`
      ).join("");
      ["langSelect", "welcomeLangSelect", "welcomeLangSelectWizard"].forEach((id) => {
        const el = document.getElementById(id);
        if (!el) return;
        if (el.options.length !== LANG_OPTIONS.length) {
          el.innerHTML = optionsHtml;
        }
        el.value = lang;
      });
      document.documentElement.lang = lang;
    }

    function applyStaticTranslations() {
      populateLangSelects();
      document.getElementById("skipToContent").textContent = t("skipToContent");
      document.getElementById("exportTopBtn").textContent = t("export");
      document.getElementById("menuBtn").textContent = t("menu");
      document.getElementById("menuWhatsappBtn").textContent = t("menuWhatsapp");
      document.getElementById("menuMembersBtn").textContent = t("menuMembers");
      document.getElementById("auditMenuBtn").textContent = t("auditHistory");
      document.getElementById("dangerZoneTitle").textContent = t("dangerZoneTitle");
      document.getElementById("dangerZoneDesc").textContent = t("dangerZoneDesc");
      document.getElementById("deleteSocietyBtn").textContent = t("deleteSocietyBtn");
      document.getElementById("emptyMonthTitle").textContent = t("emptyMonthTitle");
      document.getElementById("emptyMonthSubtitle").textContent = t("emptyMonthSubtitle");
      document.getElementById("emptyMonthBtn").textContent = t("emptyMonthBtn");
      document.getElementById("menuBackupsBtn").textContent = t("menuBackups");
      document.getElementById("menuSettingsBtn").textContent = t("menuSettings");
      document.getElementById("searchInput").placeholder = t("searchPlaceholder");
      document.getElementById("rolloverBtn").textContent = t("closeMonth");
      document.getElementById("thMember").textContent = t("thMember");
      document.getElementById("thShareCol").textContent = t("thShare");
      document.getElementById("thRepaidCol").textContent = t("thRepaid");
      document.getElementById("thIntFineCol").textContent = t("thIntFine");
      document.getElementById("thDue").textContent = t("thTotal");
      document.getElementById("thLoan").textContent = t("thLoanBal");
      document.getElementById("thStatus").textContent = t("thStatus");
      document.getElementById("editCashBtn").textContent = t("edit");
      document.getElementById("railEditCashBtn").textContent = t("edit");
      document.getElementById("railViewLoansBtn").textContent = t("viewAll");
      document.getElementById("railCashTitle").textContent = t("cashTitle");
      document.getElementById("railLoansTitle").textContent = t("loansTitle");
      document.getElementById("loanSummaryTitle").textContent = t("loanHistoryTitle");
      document.getElementById("societySnapshotTitle").textContent = t("societySnapshot");
      document.getElementById("addLoanBtn").textContent = t("addLoan");
      document.getElementById("loanHistoryCloseBtn").textContent = t("close");
      document.getElementById("entrySaveBtn").textContent = t("saveRecord");
      document.getElementById("paymentStatusHint").textContent = t("paymentStatusHint");

      const lockTop = document.getElementById("lockTopBtn");
      lockTop.classList.remove("locked", "unlocked");
      if (!authState.pin_enabled) {
        lockTop.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg><span class="chip-label-hide-sm">${t("pinChipOff")}</span>`;
      } else if (authState.unlocked) {
        lockTop.classList.add("unlocked");
        lockTop.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 9.9-1"/></svg><span class="chip-label-hide-sm">${t("pinChipOpen")}</span>`;
      } else {
        lockTop.classList.add("locked");
        lockTop.innerHTML = `<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg><span class="chip-label-hide-sm">${t("pinChipReadOnly")}</span>`;
      }

      const statusSel = document.getElementById("statusFilter");
      statusSel.options[0].textContent = t("all");
      statusSel.options[1].textContent = t("paid");
      statusSel.options[2].textContent = t("pending");
      statusSel.options[3].textContent = t("dueSoon");
      statusSel.options[4].textContent = t("overdue");

      document.querySelector('[data-loan-filter="ALL"]').textContent = t("all");
      document.querySelector('[data-loan-filter="REQUESTED"]').textContent = t("pending");
      document.querySelector('[data-loan-filter="DISBURSED"]').textContent = t("disbursed");

      const banner = document.getElementById("readOnlyBanner");
      banner.querySelector("span").innerHTML = `<strong>${t("readOnlyBanner")}</strong>`;
      banner.querySelector("button").textContent = t("unlock");

      document.getElementById("lockMenuBtn").textContent = !authState.pin_enabled
        ? t("enablePin")
        : authState.unlocked ? t("pinUnlocked") : t("pinLocked");

      // Refresh month names in month picker
      const msel = document.getElementById("monthSelect");
      if (msel && months.length) {
        const names = getMonthNames();
        const cur = msel.value;
        msel.innerHTML = months.map((m) => `<option value="${m.id}">${names[m.month]} ${m.year}</option>`).join("");
        if (cur) msel.value = cur;
      }
      // Refresh "+ New Society" option in society picker
      const ssel = document.getElementById("societySelect");
      if (ssel && societies.length) {
        const newOpt = ssel.querySelector('option[value="__new__"]');
        if (newOpt) newOpt.textContent = t("newSocietyOption");
      }
    }

    function setLang(code) {
      if (!LANG_OPTIONS.some((opt) => opt.code === code)) return;
      lang = code;
      localStorage.setItem("app_lang", code);
      closeMenu();
      applyStaticTranslations();
      if (document.body.classList.contains("no-society")) {
        applyWelcomeTranslations();
        return;
      }
      if (currentSheet) renderAll();
    }

    function toggleLang() {
      const idx = LANG_OPTIONS.findIndex((opt) => opt.code === lang);
      const next = LANG_OPTIONS[(idx + 1) % LANG_OPTIONS.length].code;
      setLang(next);
    }
