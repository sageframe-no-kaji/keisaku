(function () {
  "use strict";
  const root = document.documentElement;
  const group = document.getElementById("theme-toggle");
  const buttons = group.querySelectorAll("[data-theme-choice]");
  const system = window.matchMedia("(prefers-color-scheme: dark)");

  function syncButtons() {
    const effective = root.dataset.theme || (system.matches ? "dark" : "light");
    buttons.forEach(button => button.setAttribute("aria-pressed", String(button.dataset.themeChoice === effective)));
  }
  function apply(choice) {
    if (choice === "light" || choice === "dark") root.dataset.theme = choice;
    else delete root.dataset.theme;
    syncButtons();
  }

  let saved;
  try { saved = localStorage.getItem("keisaku.theme"); } catch { /* Storage can be unavailable; the system theme applies. */ }
  apply(saved);
  buttons.forEach(button => button.addEventListener("click", () => {
    const choice = button.dataset.themeChoice;
    apply(choice);
    try { localStorage.setItem("keisaku.theme", choice); } catch { /* The choice still applies on this page. */ }
  }));
  system.addEventListener("change", syncButtons);
  window.addEventListener("storage", event => {
    if (event.key === "keisaku.theme" || event.key === null) apply(event.newValue);
  });
  group.hidden = false;
})();
