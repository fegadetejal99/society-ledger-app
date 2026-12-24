    async function loadSocieties() {
      societies = await api("/api/societies");
      if (!societies.length) {
        activeSocietyId = "";
        localStorage.removeItem("active_society_id");
        treasurerToken = "";
        currentMonthId = null;
        currentSheet = null;
        showEmptySocietyView();
        return false;
      }
      hideEmptySocietyView();
      if (!societies.some((s) => s.id === activeSocietyId)) {
        activeSocietyId = societies[0].id;
        localStorage.setItem("active_society_id", activeSocietyId);
      }
      treasurerToken = sessionStorage.getItem(`treasurer_token_${activeSocietyId}`) || "";
      const sel = document.getElementById("societySelect");
      sel.innerHTML = societies.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("")
        + `<option value="__new__">${t("newSocietyOption")}</option>`;
      sel.value = activeSocietyId;
      sel.onchange = () => {
        if (sel.value === "__new__") {
          sel.value = activeSocietyId;
          openNewSocietyModal();
        } else {
          switchSociety(sel.value);
        }
      };
      return true;
    }

    let welcomeStep = 0;
    let wizardMembers = [];

    function showEmptySocietyView() {
      document.body.classList.add("no-society");
      document.body.classList.add("modal-open");
      document.body.classList.remove("no-months");
      const view = document.getElementById("emptySocietyView");
      view.classList.remove("hidden");
      view.classList.add("open");
      document.getElementById("emptyMonthView").classList.add("hidden");
      document.getElementById("welcomeError").classList.add("hidden");

      const now = new Date();
      const monthSel = document.getElementById("wMonth");
      const names = getMonthNames();
      const curVal = monthSel.value || String(now.getMonth() + 1);
      monthSel.innerHTML = Array.from({ length: 12 }, (_, i) => {
        const m = i + 1;
        return `<option value="${m}">${names[m]}</option>`;
      }).join("");
      monthSel.value = curVal;

      const yearInput = document.getElementById("wYear");
      if (!yearInput.value) yearInput.value = String(now.getFullYear());

      document.title = t("welcomeDocTitle");
      applyWelcomeTranslations();
      renderWizardMembers();
      setWelcomeStepUI(welcomeStep);
      updateWelcomePreview();
    }

    function hideEmptySocietyView() {
      document.body.classList.remove("no-society");
      document.body.classList.remove("modal-open");
      const el = document.getElementById("emptySocietyView");
      if (el) {
        el.classList.remove("open");
        el.classList.add("hidden");
      }
    }

    function setWelcomeStepUI(step) {
      welcomeStep = step;
      const modal = document.querySelector("#emptySocietyView .onboarding-modal");
      if (modal) modal.classList.toggle("notice-mode", step === 0);
      document.getElementById("welcomePane0").classList.toggle("hidden", step !== 0);
      document.getElementById("welcomeWizardChrome").classList.toggle("hidden", step === 0);
      [1, 2, 3].forEach((n) => {
        document.getElementById(`welcomePane${n}`).classList.toggle("hidden", n !== step);
        const pill = document.querySelector(`.wizard-step[data-wstep="${n}"]`);
        if (pill) {
          pill.classList.toggle("active", n === step);
          pill.classList.toggle("done", n < step);
        }
      });
      if (step === 3) updateWelcomePreview();
    }

    function goWelcomeStep(step) {
      document.getElementById("welcomeError").classList.add("hidden");
      if (step > 1) {
        const name = document.getElementById("wName").value.trim();
        if (!name) {
          showWelcomeError(t("enterSocietyName"));
          setWelcomeStepUI(1);
          document.getElementById("wName").focus();
          return;
        }
      }
      setWelcomeStepUI(step);
    }

    function skipWizardMembers() {
      goWelcomeStep(3);
    }

    function addWizardMember() {
      document.getElementById("welcomeError").classList.add("hidden");
      const nameEl = document.getElementById("wmName");
      const phoneEl = document.getElementById("wmPhone");
      const name = nameEl.value.trim();
      const phone = phoneEl.value.trim();
      if (!name) {
        showWelcomeError(t("wEnterMemberName"));
        nameEl.focus();
        return;
      }
      if (phone) {
        const digits = phone.replace(/\D/g, "");
        if (digits.length < 7 || digits.length > 15) {
          showWelcomeError(t("enterMobile"));
          phoneEl.focus();
          return;
        }
      }
      wizardMembers.push({ name, phone });
      nameEl.value = "";
      phoneEl.value = "";
      nameEl.focus();
      renderWizardMembers();
      updateWelcomePreview();
    }

    function addWizardBulkMembers() {
      document.getElementById("welcomeError").classList.add("hidden");
      const box = document.getElementById("wmBulkText");
      const lines = box.value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
      if (!lines.length) return;
      let added = 0;
      lines.forEach((line) => {
        const parts = line.split(/[,\t|]+/).map((p) => p.trim()).filter(Boolean);
        if (!parts.length) return;
        const name = parts[0];
        const phone = parts.length > 1 ? parts[1] : "";
        wizardMembers.push({ name, phone });
        added += 1;
      });
      box.value = "";
      if (added) toast(t("wBulkAddedToast").replace("{n}", added));
      renderWizardMembers();
      updateWelcomePreview();
    }

    function arrayBufferToBase64(buffer) {
      const bytes = new Uint8Array(buffer);
      let binary = "";
      const chunk = 0x8000;
      for (let i = 0; i < bytes.length; i += chunk) {
        binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
      }
      return btoa(binary);
    }

    async function importWizardMembersFile(input) {
      const file = input.files && input.files[0];
      if (!file) return;
      document.getElementById("welcomeError").classList.add("hidden");
      try {
        const buffer = await file.arrayBuffer();
        const result = await api("/api/import/parse", {
          method: "POST",
          body: JSON.stringify({
            filename: file.name,
            content_base64: arrayBufferToBase64(buffer),
          }),
        });
        const imported = result.members || [];
        if (!imported.length) {
          showWelcomeError("No member rows were found in that file.");
          return;
        }
        imported.forEach((m) => wizardMembers.push({ name: m.name, phone: m.phone || "" }));
        toast(`Imported ${imported.length} member(s) from ${file.name}`);
        renderWizardMembers();
        updateWelcomePreview();
      } catch (err) {
        showWelcomeError(err.message || "Could not import file.");
      } finally {
        input.value = "";
      }
    }

    function removeWizardMember(index) {
      wizardMembers.splice(index, 1);
      renderWizardMembers();
      updateWelcomePreview();
    }

    function renderWizardMembers() {
      const container = document.getElementById("wmMemberList");
      if (!container) return;
      if (!wizardMembers.length) {
        container.innerHTML = `<div class="wizard-member-empty">${esc(t("wNoMembersYet"))}</div>`;
        return;
      }
      container.innerHTML = `<div class="muted" style="margin-bottom:4px;"><strong>${t("wMembersCount").replace("{n}", wizardMembers.length)}</strong></div>`
        + wizardMembers.map((m, idx) => `
          <div class="wizard-member-item">
            <div class="wizard-member-meta">
              <span class="muted">${idx + 1}.</span>
              <strong>${esc(m.name)}</strong>
              ${m.phone ? `<span class="note-badge" style="margin-left:0;">${esc(m.phone)}</span>` : ""}
            </div>
            <button type="button" class="btn-danger btn-sm" onclick="removeWizardMember(${idx})">${t("del")}</button>
          </div>
        `).join("");
    }

    function applyWelcomeTranslations() {
      const el = document.getElementById("welcomeTitle");
      if (!el) return;
      document.getElementById("welcomeNoticeTitle").textContent = t("welcomeNoticeTitle");
      document.getElementById("welcomeNoticeBody").textContent = t("welcomeNoticeBody");
      document.getElementById("wStartWizardBtn").textContent = t("wStartWizard");
      populateLangSelects();
      document.getElementById("wBackToNoticeBtn").textContent = t("wBack");
      el.textContent = t("welcomeTitle");
      document.getElementById("welcomeSubtitle").textContent = t("welcomeSubtitle");
      document.getElementById("wStep1Label").textContent = t("wStep1");
      document.getElementById("wStep2Label").textContent = t("wStep2");
      document.getElementById("wStep3Label").textContent = t("wStep3");
      document.getElementById("wLabelName").textContent = t("wLabelName");
      document.getElementById("wLabelLocal").textContent = t("wLabelLocal");
      document.getElementById("wLabelCurrency").textContent = t("wLabelCurrency");
      document.getElementById("wLabelShare").textContent = t("wLabelShare");
      document.getElementById("wLabelRate").textContent = t("wLabelRate");
      document.getElementById("wLabelFine").textContent = t("wLabelFine");
      document.getElementById("wLabelDueDay").textContent = t("wLabelDueDay");
      document.getElementById("wLabelMaxMembers").textContent = t("wLabelMaxMembers");
      document.getElementById("wLabelBackupFreq").textContent = t("wLabelBackupFreq");
      document.getElementById("wLabelFooter").textContent = t("wLabelFooter");
      document.getElementById("wLabelCash").textContent = t("wLabelCash");
      document.getElementById("wLabelMonth").textContent = t("wLabelMonth");
      document.getElementById("wLabelYear").textContent = t("wLabelYear");
      document.getElementById("wNextToMembersBtn").textContent = t("wNextToMembers");
      document.getElementById("wMembersHint").textContent = t("wMembersHint");
      document.getElementById("wmAddBtn").textContent = t("wAddBtn");
      document.getElementById("wBulkToggle").textContent = t("wBulkToggle");
      document.getElementById("wmBulkAddBtn").textContent = t("wBulkAddBtn");
      document.getElementById("wBackToStep1Btn").textContent = t("wBack");
      document.getElementById("wSkipMembersBtn").textContent = t("wSkipMembers");
      document.getElementById("wNextToConfigBtn").textContent = t("wNextToConfig");
      document.getElementById("wBackToStep2Btn").textContent = t("wBack");
      document.getElementById("welcomeCreateBtn").textContent = t("welcomeCreateBtn");
      populateLangSelects();
      const monthSel = document.getElementById("wMonth");
      if (monthSel && monthSel.options.length === 12) {
        const names = getMonthNames();
        const cur = monthSel.value;
        Array.from(monthSel.options).forEach((opt, i) => { opt.textContent = names[i + 1]; });
        monthSel.value = cur;
      }
      renderWizardMembers();
      updateWelcomePreview();
    }

    function selectWelcomeCurrency(sym) {
      document.getElementById("wCurrency").value = sym;
      syncWelcomeCurrencyChip();
      updateWelcomePreview();
    }

    function syncWelcomeCurrencyChip() {
      const val = document.getElementById("wCurrency").value.trim();
      document.querySelectorAll(".chip-preset[data-cur]").forEach((btn) => {
        btn.classList.toggle("active", btn.dataset.cur === val);
      });
    }

    function updateWelcomePreview() {
      const preview = document.getElementById("welcomePreview");
      if (!preview) return;
      const name = document.getElementById("wName").value.trim() || t("welcomeDefaultName");
      const cur = document.getElementById("wCurrency").value.trim() || "₹";
      const numLocale = (LANG_OPTIONS.find((item) => item.code === lang) || LANG_OPTIONS[0]).locale;
      const share = Number(document.getElementById("wShare").value || 0).toLocaleString(numLocale);
      const rate = Number(document.getElementById("wRate").value || 0);
      const fine = Number(document.getElementById("wFine").value || 0);
      const dueDay = Number(document.getElementById("wDueDay").value || 20);
      const maxM = Number(document.getElementById("wMaxMembers").value || 0);
      const mNum = Number(document.getElementById("wMonth").value || new Date().getMonth() + 1);
      const yr = Number(document.getElementById("wYear").value || new Date().getFullYear());
      const mName = getMonthNames()[mNum] || "";
      const limitTxt = maxM > 0
        ? t("welcomeLimitCount").replace("{n}", maxM)
        : t("welcomeLimitUnlimited");
      const memberSummary = wizardMembers.length
        ? ` · <strong>${t("wMembersCount").replace("{n}", wizardMembers.length)}</strong>`
        : "";
      preview.innerHTML = t("welcomePreviewTpl")
        .replace("{name}", `<strong>${esc(name)}</strong>`)
        .replace("{cur}", esc(cur))
        .replace("{share}", share)
        .replace("{rate}", rate)
        .replace("{fine}", fine)
        .replace("{due}", dueDay)
        .replace("{limit}", limitTxt)
        .replace("{start}", `${mName} ${yr}`) + memberSummary;
    }

    function showWelcomeError(msg) {
      const errEl = document.getElementById("welcomeError");
      errEl.textContent = msg;
      errEl.classList.remove("hidden");
    }

    async function createSocietyFromWelcome() {
      const errEl = document.getElementById("welcomeError");
      errEl.classList.add("hidden");
      const name = document.getElementById("wName").value.trim();
      if (!name) {
        showWelcomeError(t("enterSocietyName"));
        setWelcomeStepUI(1);
        document.getElementById("wName").focus();
        return;
      }
      const btn = document.getElementById("welcomeCreateBtn");
      btn.disabled = true;
      try {
        let maxMembers = Number(document.getElementById("wMaxMembers").value || 0);
        if (maxMembers > 0 && wizardMembers.length > maxMembers) {
          maxMembers = wizardMembers.length;
        }
        const created = await api("/api/societies", {
          method: "POST",
          body: JSON.stringify({
            name,
            name_local: document.getElementById("wNameLocal").value.trim(),
            currency: document.getElementById("wCurrency").value.trim() || "₹",
            monthly_share: Number(document.getElementById("wShare").value || 0),
            monthly_interest_rate_pct: Number(document.getElementById("wRate").value || 0),
            fine_per_day: Number(document.getElementById("wFine").value || 0),
            due_day: Number(document.getElementById("wDueDay").value || 20),
            max_members: maxMembers,
            opening_cash: Number(document.getElementById("wCash").value || 0),
            start_year: Number(document.getElementById("wYear").value || new Date().getFullYear()),
            start_month: Number(document.getElementById("wMonth").value || (new Date().getMonth() + 1)),
          }),
        });

        const backupFreq = document.getElementById("wBackupFreq").value || "daily";
        const footer = document.getElementById("wReminderFooter").value.trim();
        const wUpiId = document.getElementById("wUpiId") ? document.getElementById("wUpiId").value.trim() : "";
        const wUpiPayee = document.getElementById("wUpiPayeeName") ? document.getElementById("wUpiPayeeName").value.trim() : "";
        const extraSettings = { auto_backup_frequency: backupFreq };
        if (footer) extraSettings.custom_reminder_footer = footer;
        if (wUpiId) {
          extraSettings.upi_enabled = "1";
          extraSettings.upi_id = wUpiId;
          if (wUpiPayee) extraSettings.upi_payee_name = wUpiPayee;
        }
        await api("/api/settings", {
          method: "PUT",
          headers: { "X-Society-Id": created.id },
          body: JSON.stringify(extraSettings),
        });

        for (let i = 0; i < wizardMembers.length; i += 1) {
          const mb = wizardMembers[i];
          await api("/api/members", {
            method: "POST",
            headers: { "X-Society-Id": created.id },
            body: JSON.stringify({ sr_no: i + 1, name: mb.name, phone: mb.phone || "" }),
          });
        }

        const addedCount = wizardMembers.length;
        wizardMembers = [];
        welcomeStep = 0;
        document.getElementById("wName").value = "";
        document.getElementById("wNameLocal").value = "";
        document.getElementById("wReminderFooter").value = "";
        if (document.getElementById("wUpiId")) document.getElementById("wUpiId").value = "";
        if (document.getElementById("wUpiPayeeName")) document.getElementById("wUpiPayeeName").value = "";
        await switchSociety(created.id);
        toast(addedCount
          ? t("societyCreatedWithMembers").replace("{name}", created.name).replace("{n}", addedCount)
          : t("societyCreated").replace("{name}", created.name));
      } catch (err) {
        showWelcomeError(err.message || "Could not create society.");
      } finally {
        btn.disabled = false;
      }
    }

    function openDeleteSocietyModal() {
      closeMenu();
      closeModal("settingsModal");
      const active = societies.find((s) => s.id === activeSocietyId);
      if (!active) return;
      document.getElementById("delSocModalTitle").textContent = t("deleteSocietyBtn");
      document.getElementById("delSocSummary").innerHTML = `
        <div class="summary-row"><span>${t("wLabelName").replace(" *", "")}</span><strong>${esc(active.name)}</strong></div>
        <div class="summary-row"><span>${t("tabMembers")}</span><strong>${active.member_count ?? 0}</strong></div>
        <div class="summary-row"><span>${t("monthsCountLbl")}</span><strong>${active.month_count ?? 0}</strong></div>
      `;
      document.getElementById("delSocWarning").textContent = t("deleteSocietyConfirmText").replace("{name}", active.name);
      document.getElementById("delSocCancelBtn").textContent = t("cancel");
      document.getElementById("delSocConfirmBtn").textContent = t("deleteSocietyConfirmBtn");
      openModal("deleteSocietyConfirmModal");
    }

    function promptDeleteSociety() {
      openDeleteSocietyModal();
    }

    function cancelDeleteSociety() {
      closeModal("deleteSocietyConfirmModal");
    }

    async function confirmDeleteSociety() {
      const sid = activeSocietyId;
      const active = societies.find((s) => s.id === sid);
      const name = active ? active.name : sid;
      try {
        await api(`/api/societies/${encodeURIComponent(sid)}`, { method: "DELETE" });
        sessionStorage.removeItem(`treasurer_token_${sid}`);
        localStorage.removeItem("active_society_id");
        closeModal("deleteSocietyConfirmModal");
        closeModal("settingsModal");
        currentMonthId = null;
        currentSheet = null;
        welcomeStep = 0;
        await init();
        toast(t("societyDeleted").replace("{name}", name));
      } catch (err) {
        toast(err.message);
      }
    }

    async function switchSociety(id) {
      activeSocietyId = id;
      localStorage.setItem("active_society_id", id);
      treasurerToken = sessionStorage.getItem(`treasurer_token_${id}`) || "";
      currentMonthId = null;
      currentSheet = null;
      await init();
      toast(`Switched society`);
    }

    function openNewSocietyModal() {
      closeMenu();
      openModal("newSocietyModal");
    }

    async function createSociety() {
      const name = document.getElementById("nsName").value.trim();
      if (!name) return toast(t("enterSocietyName"));
      const now = new Date();
      try {
        const created = await api("/api/societies", {
          method: "POST",
          body: JSON.stringify({
            name,
            currency: document.getElementById("nsCurrency").value || "₹",
            monthly_share: Number(document.getElementById("nsShare").value || 1000),
            monthly_interest_rate_pct: Number(document.getElementById("nsRate").value || 1),
            fine_per_day: Number(document.getElementById("nsFine").value || 10),
            due_day: Number(document.getElementById("nsDueDay").value || 20),
            max_members: Number(document.getElementById("nsMaxMembers").value || 0),
            opening_cash: Number(document.getElementById("nsCash").value || 0),
            start_year: now.getFullYear(),
            start_month: now.getMonth() + 1,
          }),
        });
        document.getElementById("nsName").value = "";
        closeModal("newSocietyModal");
        await switchSociety(created.id);
        toast(t("societyCreated").replace("{name}", created.name));
      } catch (err) {
        toast(err.message);
      }
    }
