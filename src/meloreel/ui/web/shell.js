(() => {
  "use strict";

  const workspaceByPage = {
    Home: "home",
    Music: "music",
    Studio: "studio",
    Cinema: "cinema",
    Analytics: "analytics",
    Settings: "settings"
  };

  let bridge = null;

  function setActivePage(pageName) {
    const workspace = workspaceByPage[pageName];
    if (!workspace) return;

    document.documentElement.dataset.workspace = workspace;
    document.querySelectorAll("[data-page]").forEach((button) => {
      const selected = button.dataset.page === pageName;
      if (selected) {
        button.setAttribute("aria-current", "page");
      } else {
        button.removeAttribute("aria-current");
      }
    });
  }

  function setCollapsed(collapsed) {
    const root = document.querySelector(".sidebar");
    const button = document.getElementById("collapseButton");
    if (!root || !button) return;

    root.classList.toggle("is-collapsed", Boolean(collapsed));
    button.setAttribute("aria-expanded", String(!collapsed));
    button.setAttribute(
      "aria-label",
      collapsed ? "Expand navigation" : "Collapse navigation"
    );
    button.title = collapsed ? "Expand navigation" : "Collapse navigation";
  }

  function connectBridge() {
    if (!window.qt || typeof QWebChannel === "undefined") return;
    new QWebChannel(qt.webChannelTransport, (channel) => {
      bridge = channel.objects.meloreelBridge;
      document.documentElement.dataset.bridgeReady = "true";
    });
  }

  document.querySelectorAll("[data-page]").forEach((button) => {
    button.addEventListener("click", () => {
      if (bridge) bridge.navigate(button.dataset.page);
    });
  });

  document.getElementById("collapseButton").addEventListener("click", () => {
    if (bridge) bridge.toggleSidebar();
  });

  document.getElementById("commandButton").addEventListener("click", () => {
    if (bridge) bridge.openCommandPalette();
  });

  window.meloreelShell = Object.freeze({
    setActivePage,
    setCollapsed
  });

  setActivePage("Home");
  setCollapsed(false);
  connectBridge();
})();
