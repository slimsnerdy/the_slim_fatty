(function () {
  "use strict";

  // Do not initialize nested modal logic inside an already-open popup iframe
  if (window.parent && window.parent !== window) {
    return;
  }

  let modalEl = null;
  let titleEl = null;
  let iframeEl = null;
  let closeBtn = null;
  let resizeObserver = null;
  let activeTargetName = "";
  let handledPopupResponse = false;

  function disconnectResizeObserver() {
    if (resizeObserver) {
      resizeObserver.disconnect();
      resizeObserver = null;
    }
  }

  function resizeIframeToContent() {
    if (!iframeEl || !modalEl || modalEl.hidden) {
      return;
    }
    try {
      const doc = iframeEl.contentDocument;
      if (!doc || !doc.body) {
        return;
      }
      const headerEl = modalEl.querySelector(".tsf-related-modal__header");
      const headerHeight = headerEl ? headerEl.offsetHeight : 56;
      const maxIframeHeight = Math.max(160, Math.floor(window.innerHeight * 0.85) - headerHeight - 8);
      const contentEl = doc.querySelector("#content") || doc.querySelector("form") || doc.body;
      const measuredHeight = Math.ceil(contentEl.offsetTop + contentEl.scrollHeight);
      if (measuredHeight > 0) {
        const targetHeight = Math.min(Math.max(measuredHeight + 16, 160), maxIframeHeight);
        const targetCss = targetHeight + "px";
        if (iframeEl.style.height !== targetCss) {
          iframeEl.style.height = targetCss;
        }
      }
    } catch (_err) {
      // Ignore cross-origin errors if any
    }
  }

  function ensureModal() {
    if (modalEl) {
      return modalEl;
    }

    modalEl = document.createElement("div");
    modalEl.id = "tsf-related-modal";
    modalEl.className = "tsf-related-modal";
    modalEl.hidden = true;
    modalEl.setAttribute("role", "dialog");
    modalEl.setAttribute("aria-modal", "true");
    modalEl.setAttribute("aria-labelledby", "tsf-related-modal-title");
    modalEl.innerHTML =
      '<div class="tsf-related-modal__dialog">' +
      '  <div class="tsf-related-modal__header">' +
      '    <h2 id="tsf-related-modal-title" class="tsf-related-modal__title">Edit Related Item</h2>' +
      '    <button type="button" class="tsf-related-modal__close" aria-label="Close">&times;</button>' +
      "  </div>" +
      '  <div class="tsf-related-modal__body">' +
      '    <iframe class="tsf-related-modal__iframe" src="about:blank"></iframe>' +
      "  </div>" +
      "</div>";

    document.body.appendChild(modalEl);

    titleEl = modalEl.querySelector(".tsf-related-modal__title");
    iframeEl = modalEl.querySelector(".tsf-related-modal__iframe");
    closeBtn = modalEl.querySelector(".tsf-related-modal__close");

    closeBtn.addEventListener("click", closeRelatedModal);
    modalEl.addEventListener("click", function (ev) {
      if (ev.target === modalEl) {
        closeRelatedModal();
      }
    });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && modalEl && !modalEl.hidden) {
        closeRelatedModal();
      }
    });

    iframeEl.addEventListener("load", function () {
      if (!modalEl || modalEl.hidden) {
        return;
      }
      try {
        const doc = iframeEl.contentDocument;
        const win = iframeEl.contentWindow;
        if (win) {
          win.opener = window;
          if (activeTargetName) {
            win.name = activeTargetName;
          }
        }
        if (doc) {
          // Fallback: if popup_response.html loaded without firing our dismiss wrapper, handle it directly
          const popupDataEl = doc.getElementById("django-admin-popup-response-constants");
          if (popupDataEl) {
            if (!handledPopupResponse && popupDataEl.dataset && popupDataEl.dataset.popupResponse) {
              try {
                const initData = JSON.parse(popupDataEl.dataset.popupResponse);
                hookDismissFunctions();
                if (initData.action === "change" && typeof window.dismissChangeRelatedObjectPopup === "function") {
                  window.dismissChangeRelatedObjectPopup(win, initData.value, initData.obj, initData.new_value);
                } else if (initData.action === "delete" && typeof window.dismissDeleteRelatedObjectPopup === "function") {
                  window.dismissDeleteRelatedObjectPopup(win, initData.value);
                } else if (typeof window.dismissAddRelatedObjectPopup === "function") {
                  window.dismissAddRelatedObjectPopup(win, initData.value, initData.obj);
                } else {
                  closeRelatedModal();
                }
              } catch (_parseErr) {
                closeRelatedModal();
              }
            } else {
              closeRelatedModal();
            }
            return;
          }

          const h1 = doc.querySelector("#content h1");
          if (h1 && h1.textContent.trim()) {
            titleEl.textContent = h1.textContent.trim();
          }
          doc.addEventListener("keydown", function (ev) {
            if (ev.key === "Escape") {
              closeRelatedModal();
            }
          });
          resizeIframeToContent();
          disconnectResizeObserver();
          const observeTarget = doc.querySelector("#content") || doc.body;
          if (typeof ResizeObserver === "function" && observeTarget) {
            resizeObserver = new ResizeObserver(function () {
              resizeIframeToContent();
            });
            resizeObserver.observe(observeTarget);
          }
        }
      } catch (_err) {
        // Ignore cross-origin errors if any
      }
    });

    return modalEl;
  }

  function closeRelatedModal() {
    if (!modalEl || modalEl.hidden) {
      return;
    }
    modalEl.hidden = true;
    activeTargetName = "";
    handledPopupResponse = false;
    disconnectResizeObserver();
    if (iframeEl) {
      iframeEl.src = "about:blank";
      iframeEl.name = "";
      try {
        if (iframeEl.contentWindow) {
          iframeEl.contentWindow.name = "";
        }
      } catch (_err) {
        // Ignore cross-origin errors
      }
      iframeEl.style.height = "";
    }
    document.body.classList.remove("tsf-related-modal-open");
  }

  function buildPopupUrl(rawHref) {
    try {
      const url = new URL(rawHref, window.location.origin);
      if (!url.searchParams.has("_popup")) {
        url.searchParams.set("_popup", "1");
      }
      return url.toString();
    } catch (_err) {
      return rawHref.indexOf("_popup=1") === -1
        ? rawHref + (rawHref.indexOf("?") === -1 ? "?_popup=1" : "&_popup=1")
        : rawHref;
    }
  }

  function openRelatedModal(link) {
    const rawHref = link.getAttribute("href");
    if (!rawHref || link.getAttribute("aria-disabled") === "true") {
      return;
    }

    ensureModal();
    hookDismissFunctions();

    // Match Django RelatedObjectLookups naming convention so dismiss* finds the target field
    const linkId = link.id || "";
    const targetName = linkId.replace(/^(change|add|delete|view)_/, "");
    activeTargetName = targetName;
    handledPopupResponse = false;

    titleEl.textContent = link.getAttribute("title") || "Related Item";
    iframeEl.name = targetName;
    try {
      if (iframeEl.contentWindow) {
        iframeEl.contentWindow.name = targetName;
        iframeEl.contentWindow.opener = window;
      }
    } catch (_err) {
      // Ignore cross-origin errors
    }
    iframeEl.src = buildPopupUrl(rawHref);

    modalEl.hidden = false;
    document.body.classList.add("tsf-related-modal-open");
    closeBtn.focus();
  }

  // Capture-phase listener intercepts before Django's RelatedObjectLookups.js calls window.open()
  document.addEventListener(
    "click",
    function (ev) {
      const link = ev.target && ev.target.closest("a.related-widget-wrapper-link");
      if (!link) {
        return;
      }
      if (link.getAttribute("aria-disabled") === "true" || !link.getAttribute("href")) {
        return;
      }
      ev.preventDefault();
      ev.stopPropagation();
      ev.stopImmediatePropagation();
      openRelatedModal(link);
    },
    true
  );

  function hookDismissFunctions() {
    [
      "dismissAddRelatedObjectPopup",
      "dismissChangeRelatedObjectPopup",
      "dismissDeleteRelatedObjectPopup",
    ].forEach(function (fnName) {
      const original = window[fnName];
      if (typeof original !== "function" || original.__tsfWrapped) {
        return;
      }
      const wrapped = function (win) {
        const isModalWin = Boolean(iframeEl && win && win === iframeEl.contentWindow);
        if (win && activeTargetName && (isModalWin || !win.name)) {
          try {
            win.name = activeTargetName;
          } catch (_err) {
            // Ignore cross-origin errors
          }
        }
        handledPopupResponse = true;
        try {
          return original.apply(this, arguments);
        } finally {
          closeRelatedModal();
        }
      };
      wrapped.__tsfWrapped = true;
      window[fnName] = wrapped;
    });
  }

  document.addEventListener("DOMContentLoaded", hookDismissFunctions);
  window.addEventListener("load", hookDismissFunctions);
})();
