    async function refreshAuth() {
      authState = await api("/api/auth/status");
      document.getElementById("readOnlyBanner").classList.toggle("hidden", !readOnly());
      applyStaticTranslations();
    }
