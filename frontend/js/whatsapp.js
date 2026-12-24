    async function openWhatsappModal() {
      const d = await api(`/api/months/${currentMonthId}/whatsapp`);
      document.getElementById("waRem").value = d[`reminder_${lang}`] || d.reminder_en;
      document.getElementById("waSum").value = d[`summary_${lang}`] || d.summary_en;
      openModal("waModal");
    }

    async function openMemberWhatsapp(memberId) {
      try {
        memberWhatsappPayload = await api(`/api/months/${currentMonthId}/whatsapp`);
        memberWhatsappMember = memberWhatsappPayload.members.find((member) => member.member_id === memberId);
        if (!memberWhatsappMember) throw new Error("Member WhatsApp message not found");

        document.getElementById("memberWhatsappTitle").textContent = `${t("whatsappTitle")} · ${memberWhatsappMember.name}`;
        document.getElementById("memberWhatsappPhoneLabel").childNodes[0].textContent = `${t("mobileNumber")} `;
        document.getElementById("memberWhatsappPhone").value = memberWhatsappMember.phone || "";
        const waLangSel = document.getElementById("memberWhatsappLanguage");
        waLangSel.innerHTML = LANG_OPTIONS.map((opt) => `<option value="${opt.code}">${opt.label}</option>`).join("");
        waLangSel.value = lang;
        document.getElementById("memberWhatsappMessageLabel").childNodes[0].textContent = `${t("whatsappMessage")} `;
        document.getElementById("memberWhatsappNote").textContent = t("whatsappNote");
        document.getElementById("memberWhatsappSendBtn").textContent = t("openWhatsapp");
        const upiBox = document.getElementById("memberWhatsappUpiBox");
        if (upiBox) {
          if (memberWhatsappPayload.upi_enabled && memberWhatsappMember.upi_uri && currentSheet) {
            const m = currentSheet.month;
            const shortMonth = (MONTHS_BY_LANG.en[m.month] || "").slice(0, 3);
            const note = `${shortMonth} ${m.year} M${memberWhatsappMember.sr_no || memberWhatsappMember.member_id}`.trim();
            const ref = `SOC-${m.year}${String(m.month).padStart(2, "0")}-M${memberWhatsappMember.member_id}`;
            const params = new URLSearchParams({
              ...Object.fromEntries(new URLSearchParams(societyQuery())),
              note,
              ref,
              size: "120",
            });
            if (memberWhatsappMember.remaining_due > 0) params.set("amount", String(memberWhatsappMember.remaining_due));
            document.getElementById("memberWhatsappUpiQrImg").src = `${API_BASE}/api/upi/qr.svg?${params.toString()}`;
            document.getElementById("memberWhatsappUpiIdText").textContent = memberWhatsappPayload.upi_id || "";
            document.getElementById("memberWhatsappUpiAmountText").textContent = memberWhatsappMember.remaining_due > 0
              ? `Due: ${fmt(memberWhatsappMember.remaining_due)}`
              : "";
            document.getElementById("memberWhatsappUpiOpenBtn").href = memberWhatsappMember.upi_uri;
            upiBox.classList.remove("hidden");
          } else {
            upiBox.classList.add("hidden");
          }
        }
        updateMemberWhatsappPreview();
        openModal("memberWhatsappModal");
      } catch (err) {
        toast(err.message);
      }
    }

    async function copyMemberWhatsappUpiLink() {
      if (!memberWhatsappMember || !memberWhatsappMember.upi_uri) return;
      await navigator.clipboard.writeText(memberWhatsappMember.upi_uri);
      toast("UPI link copied");
    }

    function updateMemberWhatsappPreview() {
      if (!memberWhatsappMember) return;
      const langKey = document.getElementById("memberWhatsappLanguage").value;
      document.getElementById("memberWhatsappMessage").value = memberWhatsappMember[`message_${langKey}`] || "";
    }

    async function sendMemberWhatsapp() {
      const phone = document.getElementById("memberWhatsappPhone").value.trim();
      const phoneDigits = phone.replace(/\D/g, "");
      if (phoneDigits.length < 7 || phoneDigits.length > 15) {
        toast(t("enterMobile"));
        return;
      }
      const popup = window.open("about:blank", "_blank");
      if (!popup) {
        toast("Allow pop-ups to open WhatsApp.");
        return;
      }

      try {
        if (phone !== memberWhatsappMember.phone) {
          await api(`/api/members/${memberWhatsappMember.member_id}`, {
            method: "PATCH",
            body: JSON.stringify({ phone }),
          });
        }
        const messages = await api(`/api/months/${currentMonthId}/whatsapp`);
        const member = messages.members.find((entry) => entry.member_id === memberWhatsappMember.member_id);
        const langKey = document.getElementById("memberWhatsappLanguage").value;
        const message = document.getElementById("memberWhatsappMessage").value;
        const url = member && member[`wa_url_${langKey}`];
        if (!url) throw new Error("Enter a valid phone number, including its country code.");

        const destination = new URL(url);
        destination.searchParams.set("text", message);
        popup.opener = null;
        popup.location.href = destination.toString();
        closeModal("memberWhatsappModal");
        toast("WhatsApp opened. Tap Send to deliver the message.");
      } catch (err) {
        popup.close();
        toast(err.message);
      }
    }

    function copyEl(id) {
      const el = document.getElementById(id);
      el.select();
      navigator.clipboard.writeText(el.value);
      toast("Copied!");
    }
