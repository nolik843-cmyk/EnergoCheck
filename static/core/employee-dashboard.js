const dashboardActions = document.querySelector("[data-dashboard-actions]");

if (dashboardActions) {
  let activeLink = dashboardActions.querySelector(".is-previewed");
  let touchedLink = null;
  let hoverTimer;

  function showPreview(link) {
    if (link === activeLink) {
      return;
    }

    document.getElementById(activeLink.dataset.preview).hidden = true;
    activeLink.classList.remove("is-previewed");
    document.getElementById(link.dataset.preview).hidden = false;
    link.classList.add("is-previewed");
    activeLink = link;
  }

  for (const link of dashboardActions.querySelectorAll("[data-preview]")) {
    link.addEventListener("pointerenter", (event) => {
      if (event.pointerType === "mouse") {
        hoverTimer = setTimeout(() => showPreview(link), 140);
      }
    });
    link.addEventListener("pointerleave", () => clearTimeout(hoverTimer));
    link.addEventListener("focus", () => {
      clearTimeout(hoverTimer);
      showPreview(link);
    });
    link.addEventListener("pointerdown", (event) => {
      touchedLink = event.pointerType === "touch" ? link : null;
    });
    link.addEventListener("click", (event) => {
      if (link === touchedLink && event.detail > 0) {
        event.preventDefault();
        showPreview(link);
        document.getElementById(link.dataset.preview).querySelector("h3").focus();
      }
      touchedLink = null;
    });
  }
}
