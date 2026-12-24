async function fetchComponent(path) {
  const response = await fetch(path);
  if (!response.ok) throw new Error(`Could not load ${path} (${response.status})`);
  return response.text();
}

async function boot() {
  const appRoot = document.getElementById("app-root");
  appRoot.innerHTML = await fetchComponent("components/app-shell.html");
  const [members, loans, cash, modals] = await Promise.all([
    fetchComponent("components/members.html"),
    fetchComponent("components/loans.html"),
    fetchComponent("components/cash.html"),
    fetchComponent("components/modals.html"),
  ]);
  document.getElementById("membersPanelMount").innerHTML = members;
  document.getElementById("loansPanelMount").innerHTML = loans;
  document.getElementById("cashPanelMount").innerHTML = cash;
  document.getElementById("modalMount").innerHTML = modals;
  switchMainTab("members");
  await init();
}

boot().catch((error) => {
  console.error("Application startup failed", error);
  const appRoot = document.getElementById("app-root");
  if (document.getElementById("toast")) toast(error.message || String(error));
  else appRoot.textContent = error.message || String(error);
});
