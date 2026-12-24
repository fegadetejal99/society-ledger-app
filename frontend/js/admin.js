    async function openBackupsModal() {
      const list = await api("/api/backups");
      document.getElementById("backupsList").innerHTML = list.length
        ? `<div class="table-scroll"><table data-sortable data-sort-key="backups"><thead><tr><th data-sort-type="text" tabindex="0">Snapshot</th><th data-sort-type="text" tabindex="0">Reason</th><th class="r" data-sort-type="number" tabindex="0">Size</th><th class="r">Actions</th></tr></thead><tbody>` +
          list.map((b) => `<tr><td data-sort-value="${esc(b.filename)}"><code style="font-size:12px;word-break:break-all;">${esc(b.filename)}</code></td><td data-sort-value="${esc(b.reason)}"><span class="note-badge">${esc(b.reason)}</span></td><td class="r" data-sort-value="${b.size_bytes}" style="white-space:nowrap;">${Math.max(1, Math.round(b.size_bytes/1024))} KB</td><td class="r" style="white-space:nowrap;"><button class="btn-primary btn-sm" onclick="restoreBackup('${esc(b.filename)}')">Restore</button> <button class="btn-ghost btn-sm" onclick="window.location='${API_BASE}/api/backups/${encodeURIComponent(b.filename)}/download?${societyQuery()}'">↓</button> <button class="btn-danger btn-sm" onclick="deleteBackup('${esc(b.filename)}')">✕</button></td></tr>`).join("") +
          `</tbody></table></div>`
        : `<div class="muted">No backups yet.</div>`;
      restoreTableSort(document.querySelector("#backupsList table[data-sort-key='backups']"));
      openModal("backupsModal");
    }

    async function openAuditHistory() {
      try {
        const events = await api("/api/audit?limit=200");
        document.getElementById("auditModalTitle").textContent = t("auditHistory");
        document.getElementById("auditHistoryBody").innerHTML = events.length
          ? `<div class="table-scroll"><table data-sortable data-sort-key="audit-history"><thead><tr><th data-sort-type="date" tabindex="0">${t("auditWhen")}</th><th data-sort-type="text" tabindex="0">${t("auditActor")}</th><th data-sort-type="text" tabindex="0">${t("auditAction")}</th><th data-sort-type="text" tabindex="0">Record</th><th>Details</th></tr></thead><tbody>${events.map((event) => {
            const before = event.old_value ? esc(JSON.stringify(event.old_value, null, 2)) : "—";
            const after = event.new_value ? esc(JSON.stringify(event.new_value, null, 2)) : "—";
            return `<tr><td data-sort-value="${esc(event.created_at)}">${esc(new Date(event.created_at).toLocaleString())}</td><td data-sort-value="${esc(event.actor)}">${esc(event.actor)}</td><td data-sort-value="${esc(`${event.action} ${event.entity_type}`)}">${esc(event.action)} ${esc(event.entity_type)}</td><td data-sort-value="${esc(event.entity_label)}">${esc(event.entity_label)}</td><td><details><summary>${t("before")} / ${t("after")}</summary><pre>${t("before")}: ${before}\n${t("after")}: ${after}</pre></details></td></tr>`;
          }).join("")}</tbody></table></div>`
          : `<div class="muted">${t("noAuditEvents")}</div>`;
        restoreTableSort(document.querySelector("#auditHistoryBody table[data-sort-key='audit-history']"));
        openModal("auditModal");
      } catch (error) {
        toast(error.message);
      }
    }

    async function createBackup() {
      await api("/api/backups", { method: "POST", body: JSON.stringify({ reason: "manual" }) });
      toast("Snapshot saved");
      await openBackupsModal();
    }

    async function restoreBackup(name) {
      if (!confirm(`Restore "${name}"? Current data will be backed up first.`)) return;
      await api(`/api/backups/${encodeURIComponent(name)}/restore`, { method: "POST", body: "{}" });
      closeModal("backupsModal");
      toast("Backup restored");
      await init();
    }

    async function deleteBackup(name) {
      if (!confirm(`Delete "${name}"?`)) return;
      await api(`/api/backups/${encodeURIComponent(name)}`, { method: "DELETE" });
      await openBackupsModal();
    }

    async function openSettings() {
      const s = await api("/api/settings");
      document.getElementById("sNameEn").value = s.society_name || "";
      document.getElementById("sNameLocal").value = s.society_name_local || "";
      document.getElementById("sCurrency").value = s.currency || "₹";
      document.getElementById("sLocale").value = s.locale || "en-IN";
      document.getElementById("sShare").value = s.monthly_share || "1000";
      document.getElementById("sRate").value = s.monthly_interest_rate_pct || "1.0";
      document.getElementById("sInterestBasis").value = s.interest_basis || "opening";
      document.getElementById("sInterestRounding").value = s.interest_rounding || "nearest";
      document.getElementById("sFinePerDay").value = s.fine_per_day || "10";
      document.getElementById("sDueDay").value = s.due_day || "20";
      document.getElementById("sMeetingDay").value = s.default_meeting_day || "21";
      document.getElementById("sMaxMembers").value = s.max_members ?? "30";
      document.getElementById("sSharePlan").value = s.share_plan_months || "36";
      document.getElementById("sBackupFreq").value = s.auto_backup_frequency || "daily";
      document.getElementById("sBackupKeep").value = s.auto_backup_keep || "10";
      document.getElementById("sReminderFooter").value = s.custom_reminder_footer || "";
      document.getElementById("sWhatsappTemplateEn").value = s.whatsapp_template_en || "";
      document.getElementById("sWhatsappTemplateMr").value = s.whatsapp_template_mr || "";
      document.getElementById("sReminderDays").value = s.reminder_days_before_due || "5";
      openModal("settingsModal");
    }

    async function saveSettings() {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({
          society_name: document.getElementById("sNameEn").value,
          society_name_local: document.getElementById("sNameLocal").value,
          currency: document.getElementById("sCurrency").value || "₹",
          locale: document.getElementById("sLocale").value || "en-IN",
          monthly_share: document.getElementById("sShare").value,
          monthly_interest_rate_pct: document.getElementById("sRate").value,
          interest_basis: document.getElementById("sInterestBasis").value,
          interest_rounding: document.getElementById("sInterestRounding").value,
          fine_per_day: document.getElementById("sFinePerDay").value,
          due_day: document.getElementById("sDueDay").value,
          default_meeting_day: document.getElementById("sMeetingDay").value,
          max_members: document.getElementById("sMaxMembers").value,
          share_plan_months: document.getElementById("sSharePlan").value,
          auto_backup_frequency: document.getElementById("sBackupFreq").value,
          auto_backup_keep: document.getElementById("sBackupKeep").value,
          custom_reminder_footer: document.getElementById("sReminderFooter").value,
          whatsapp_template_en: document.getElementById("sWhatsappTemplateEn").value,
          whatsapp_template_mr: document.getElementById("sWhatsappTemplateMr").value,
          reminder_days_before_due: document.getElementById("sReminderDays").value,
        }),
      });
      closeModal("settingsModal");
      toast("Settings saved");
      await loadSocieties();
      await loadMonth(currentMonthId);
    }

    async function openNewMonthModal() {
      const defs = await api("/api/months/next-defaults");
      document.getElementById("nmYear").value = defs.year;
      document.getElementById("nmMonth").value = defs.month;
      document.getElementById("nmCash").value = defs.opening_cash;
      document.getElementById("nmDate").value = defs.meeting_date;
      document.getElementById("nmHint").textContent = defs.source
        ? `Auto-filled from ${defs.source} closing balance (${fmt(defs.opening_cash)}).`
        : "First month — enter your starting opening cash balance.";
      openModal("newMonthModal");
    }

    async function createNewMonth() {
      const m = await api("/api/months", {
        method: "POST",
        body: JSON.stringify({
          year: Number(document.getElementById("nmYear").value),
          month: Number(document.getElementById("nmMonth").value),
          opening_cash: Number(document.getElementById("nmCash").value || 0),
          meeting_date: document.getElementById("nmDate").value,
        }),
      });
      closeModal("newMonthModal");
      months = await api("/api/months");
      document.getElementById("monthSelect").innerHTML = months.map((x) => `<option value="${x.id}">${MONTHS_EN[x.month]} ${x.year}</option>`).join("");
      await loadMonth(m.id);
      toast("Month created");
    }

    function openLockModal() {
      const body = document.getElementById("lockBody");
      const title = document.getElementById("lockTitle");
      if (authState.pin_enabled && !authState.unlocked) {
        title.textContent = "Unlock Treasurer Mode";
        body.innerHTML = `<p class="muted">Enter PIN to edit records.</p><div class="inline-pin-row"><input id="pinIn" type="password" inputmode="numeric" placeholder="PIN" /><button class="btn-primary" onclick="unlockPin()">Unlock</button></div>`;
      } else if (authState.pin_enabled) {
        title.textContent = "Treasurer Lock";
        body.innerHTML = `<p class="muted">Editing is currently unlocked.</p><div class="inline-pin-row" style="margin-bottom:10px;"><button class="btn-ghost" onclick="lockNow()">Lock Now</button><button class="btn-danger" onclick="removePin()">Remove PIN</button></div><div class="inline-pin-row"><input id="newPin" type="password" inputmode="numeric" placeholder="New PIN" /><button class="btn-primary" onclick="setPin()">Change</button></div>`;
      } else {
        title.textContent = "Enable Treasurer PIN";
        body.innerHTML = `<p class="muted">Protect edits with a PIN while keeping viewing open.</p><div class="inline-pin-row"><input id="newPin" type="password" inputmode="numeric" placeholder="e.g. 1234" /><button class="btn-primary" onclick="setPin()">Enable</button></div>`;
      }
      openModal("lockModal");
    }

    async function unlockPin() {
      try {
        const res = await api("/api/auth/unlock", { method: "POST", body: JSON.stringify({ pin: document.getElementById("pinIn").value }) });
        treasurerToken = res.token || "";
        sessionStorage.setItem(`treasurer_token_${activeSocietyId}`, treasurerToken);
        await refreshAuth();
        closeModal("lockModal");
        toast("Unlocked");
        renderAll();
      } catch (e) { alert(e.message); }
    }
    async function lockNow() {
      await api("/api/auth/lock", { method: "POST", body: "{}" });
      treasurerToken = "";
      sessionStorage.removeItem(`treasurer_token_${activeSocietyId}`);
      await refreshAuth();
      closeModal("lockModal");
      toast("Locked (read-only)");
      renderAll();
    }
    async function setPin() {
      const pin = document.getElementById("newPin").value.trim();
      if (!pin) return alert("Enter a PIN");
      const res = await api("/api/auth/pin", { method: "POST", body: JSON.stringify({ pin }) });
      treasurerToken = res.token || "";
      sessionStorage.setItem(`treasurer_token_${activeSocietyId}`, treasurerToken);
      await refreshAuth();
      closeModal("lockModal");
      toast("PIN saved");
      renderAll();
    }
    function removePin() {
      const body = document.getElementById("lockBody");
      body.innerHTML = `
        <p class="muted">Enter the current Treasurer PIN to remove PIN protection.</p>
        <label class="field">Current PIN<input id="currentPin" type="password" inputmode="numeric" autocomplete="current-password" placeholder="Current PIN" /></label>
        <div class="inline-pin-row" style="margin-top:12px;">
          <button class="btn-ghost" onclick="openLockModal()">Cancel</button>
          <button class="btn-danger" onclick="confirmRemovePin()">Remove PIN</button>
        </div>`;
      document.getElementById("currentPin").focus();
    }
    async function confirmRemovePin() {
      const currentPin = document.getElementById("currentPin").value.trim();
      if (!currentPin) return alert("Enter the current PIN");
      try {
        await api("/api/auth/pin", {
          method: "POST",
          body: JSON.stringify({ pin: "", current_pin: currentPin }),
        });
        treasurerToken = "";
        sessionStorage.removeItem(`treasurer_token_${activeSocietyId}`);
        await refreshAuth();
        closeModal("lockModal");
        toast("PIN removed");
        renderAll();
      } catch (error) {
        alert(error.message);
      }
    }
