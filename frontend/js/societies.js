    async function loadSocieties() {
      societies = await fetch(`${API_BASE}/api/societies`).then((r) => r.json());
      if (!societies.some((s) => s.id === activeSocietyId)) {
        activeSocietyId = societies[0] ? societies[0].id : "default";
        localStorage.setItem("active_society_id", activeSocietyId);
      }
      treasurerToken = sessionStorage.getItem(`treasurer_token_${activeSocietyId}`) || "";
      const sel = document.getElementById("societySelect");
      sel.innerHTML = societies.map((s) => `<option value="${esc(s.id)}">${esc(s.name)}</option>`).join("")
        + `<option value="__new__">+ New Society...</option>`;
      sel.value = activeSocietyId;
      sel.onchange = () => {
        if (sel.value === "__new__") {
          sel.value = activeSocietyId;
          openNewSocietyModal();
        } else {
          switchSociety(sel.value);
        }
      };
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
      document.getElementById("mainMenu").classList.remove("open");
      document.getElementById("newSocietyModal").classList.add("open");
    }

    async function createSociety() {
      const name = document.getElementById("nsName").value.trim();
      if (!name) return alert("Enter a society name");
      const now = new Date();
      const created = await fetch(`${API_BASE}/api/societies`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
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
      }).then(async (r) => { const d = await r.json(); if (!r.ok) throw new Error(d.error || "Failed"); return d; });
      document.getElementById("nsName").value = "";
      closeModal("newSocietyModal");
      await switchSociety(created.id);
      toast(`Created "${created.name}"`);
    }
