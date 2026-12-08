(function () {
  "use strict";

  const STORAGE_KEY = "tsf_admin_palette";

  function getCurrentPalette() {
    const attr = document.documentElement.dataset.adminPalette;
    if (attr === "classic" || attr === "uniform") {
      return attr;
    }
    try {
      return localStorage.getItem(STORAGE_KEY) === "classic" ? "classic" : "uniform";
    } catch (_err) {
      return "uniform";
    }
  }

  function applyPalette(palette) {
    const next = palette === "classic" ? "classic" : "uniform";
    document.documentElement.dataset.adminPalette = next;
    try {
      localStorage.setItem(STORAGE_KEY, next);
    } catch (_err) {
      // Ignore storage failures (e.g. private browsing restrictions)
    }

    // Keep any open same-origin related-object iframe in sync
    const modalIframe = document.querySelector("#tsf-related-modal iframe.tsf-related-modal__iframe");
    if (modalIframe && modalIframe.contentDocument && modalIframe.contentDocument.documentElement) {
      try {
        modalIframe.contentDocument.documentElement.dataset.adminPalette = next;
      } catch (_err) {
        // Ignore cross-origin errors
      }
    }

    return next;
  }

  function updateButton(btn, palette) {
    const isClassic = palette === "classic";
    btn.textContent = isClassic ? "Palette: Classic" : "Palette: Uniform";
    btn.setAttribute("aria-pressed", isClassic ? "true" : "false");
    btn.title = isClassic
      ? "Classic Django Admin colors active — click for Uniform palette"
      : "Uniform palette active — click to restore Classic Django Admin colors";
  }

  function initPaletteToggle() {
    const userTools = document.getElementById("user-tools");
    if (!userTools || document.getElementById("tsf-palette-toggle")) {
      return;
    }

    const current = applyPalette(getCurrentPalette());
    const btn = document.createElement("button");
    btn.type = "button";
    btn.id = "tsf-palette-toggle";
    btn.className = "tsf-palette-toggle";
    updateButton(btn, current);

    btn.addEventListener("click", function () {
      const next = getCurrentPalette() === "classic" ? "uniform" : "classic";
      const applied = applyPalette(next);
      updateButton(btn, applied);
    });

    const themeToggle = userTools.querySelector(".theme-toggle");
    if (themeToggle && themeToggle.parentNode === userTools) {
      userTools.insertBefore(btn, themeToggle);
    } else {
      userTools.appendChild(btn);
    }
  }

  document.addEventListener("DOMContentLoaded", initPaletteToggle);
})();
