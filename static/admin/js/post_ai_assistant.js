(function () {
  "use strict";

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i += 1) {
      const part = cookies[i].trim();
      if (part.startsWith(name + "=")) {
        return decodeURIComponent(part.slice(name.length + 1));
      }
    }
    return "";
  }

  function getProseEditor(textareaId) {
    const map = window.__TSF_PROSE_EDITORS__ || {};
    return map[textareaId] || null;
  }

  function readProseHtml(textareaId) {
    const editor = getProseEditor(textareaId);
    if (editor && typeof editor.getHTML === "function") {
      return editor.getHTML();
    }
    const el = document.getElementById(textareaId);
    return el ? el.value : "";
  }

  function flashUpdated(el) {
    if (!el) {
      return;
    }
    el.classList.remove("tsf-ai-updated");
    void el.offsetWidth;
    el.classList.add("tsf-ai-updated");
  }

  function showAdminModal(options) {
    const opts = options || {};
    const title = opts.title || "Confirm Action";
    const body = opts.body || "";
    const note = opts.note || "";
    const confirmText = opts.confirmText || "Confirm";
    const cancelText = opts.cancelText || "Cancel";
    const accent = opts.accent || "purple"; // "purple" | "green" | "danger"
    const onConfirm = typeof opts.onConfirm === "function" ? opts.onConfirm : null;

    return new Promise(function (resolve) {
      let modal = document.getElementById("tsf-admin-confirm-modal");
      if (!modal) {
        modal = document.createElement("div");
        modal.id = "tsf-admin-confirm-modal";
        modal.className = "tsf-confirm-modal";
        modal.hidden = true;
        modal.setAttribute("role", "dialog");
        modal.setAttribute("aria-modal", "true");
        modal.setAttribute("aria-labelledby", "tsf-admin-confirm-title");
        modal.innerHTML =
          '<div class="tsf-confirm-modal__dialog">' +
          '  <div class="tsf-confirm-modal__header">' +
          '    <h2 id="tsf-admin-confirm-title" class="tsf-confirm-modal__title"></h2>' +
          '    <button type="button" class="tsf-confirm-modal__close" aria-label="Close">&times;</button>' +
          "  </div>" +
          '  <div class="tsf-confirm-modal__body">' +
          '    <p class="tsf-confirm-modal__lead"></p>' +
          '    <p class="tsf-confirm-modal__warn"></p>' +
          "  </div>" +
          '  <div class="tsf-confirm-modal__footer">' +
          '    <button type="button" class="tsf-confirm-modal__cancel"></button>' +
          '    <button type="button" class="tsf-confirm-modal__confirm"></button>' +
          "  </div>" +
          "</div>";
        document.body.appendChild(modal);
      }

      modal.classList.remove("tsf-confirm-modal--purple", "tsf-confirm-modal--ig");
      if (accent === "purple") {
        modal.classList.add("tsf-confirm-modal--purple");
      } else if (accent === "green") {
        modal.classList.add("tsf-confirm-modal--ig");
      }

      const titleEl = modal.querySelector(".tsf-confirm-modal__title");
      const leadEl = modal.querySelector(".tsf-confirm-modal__lead");
      const warnEl = modal.querySelector(".tsf-confirm-modal__warn");
      const closeBtn = modal.querySelector(".tsf-confirm-modal__close");
      const cancelBtn = modal.querySelector(".tsf-confirm-modal__cancel");
      const confirmBtn = modal.querySelector(".tsf-confirm-modal__confirm");

      titleEl.textContent = title;
      leadEl.textContent = body;
      warnEl.textContent = note;
      cancelBtn.textContent = cancelText;
      confirmBtn.textContent = confirmText;

      function cleanup() {
        modal.hidden = true;
        document.body.classList.remove("tsf-lightbox-open");
        closeBtn.removeEventListener("click", handleCancel);
        cancelBtn.removeEventListener("click", handleCancel);
        confirmBtn.removeEventListener("click", handleConfirm);
        modal.removeEventListener("click", handleBackdrop);
        document.removeEventListener("keydown", handleKeydown);
      }

      function handleCancel() {
        cleanup();
        resolve(false);
      }

      function handleConfirm() {
        cleanup();
        if (onConfirm) {
          onConfirm();
        }
        resolve(true);
      }

      function handleBackdrop(ev) {
        if (ev.target === modal) {
          handleCancel();
        }
      }

      function handleKeydown(ev) {
        if (ev.key === "Escape" && !modal.hidden) {
          handleCancel();
        }
      }

      closeBtn.addEventListener("click", handleCancel);
      cancelBtn.addEventListener("click", handleCancel);
      confirmBtn.addEventListener("click", handleConfirm);
      modal.addEventListener("click", handleBackdrop);
      document.addEventListener("keydown", handleKeydown);

      modal.hidden = false;
      document.body.classList.add("tsf-lightbox-open");
      confirmBtn.focus();
    });
  }

  window.tsfShowAdminModal = showAdminModal;

  function writeProseHtml(textareaId, htmlValue) {
    const editor = getProseEditor(textareaId);
    const textarea = document.getElementById(textareaId);

    if (editor && editor.commands && typeof editor.commands.setContent === "function") {
      editor.commands.setContent(htmlValue || "", { emitUpdate: true });
      flashUpdated(textarea ? textarea.closest(".prose-editor") : null);
    }

    if (textarea) {
      textarea.value = htmlValue || "";
      textarea.dispatchEvent(new Event("input", { bubbles: true }));
      textarea.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  function attachCharCounter(inputEl, maxLen) {
    if (!inputEl) {
      return function () {};
    }
    const counter = document.createElement("span");
    counter.className = "tsf-char-counter";
    inputEl.insertAdjacentElement("afterend", counter);

    function update() {
      const len = (inputEl.value || "").length;
      counter.textContent = len + " / " + maxLen;
      counter.classList.toggle("is-over", len > maxLen);
    }

    inputEl.addEventListener("input", update);
    update();
    return update;
  }

  function initAiAssistant() {
    const toolbar = document.getElementById("tsf-ai-toolbar");
    const button = document.getElementById("tsf-generate-ai-btn");
    const statusEl = document.getElementById("tsf-ai-status");

    if (!toolbar || !button || !statusEl) {
      return;
    }

    const endpointUrl = toolbar.dataset.generateAiUrl;
    const postId = toolbar.dataset.postId || "";
    const labelEl = button.querySelector(".tsf-ai-btn__label");

    const titleInput = document.getElementById("id_title");
    const categoryInput = document.getElementById("id_category");
    const metaInput = document.getElementById("id_meta_description");
    const altInput = document.getElementById("id_image_alt");
    const notesInput = document.getElementById("tsf-ai-author-notes");

    const updateMetaCounter = attachCharCounter(metaInput, 150);
    const updateAltCounter = attachCharCounter(altInput, 150);
    let hasGeneratedOnce = false;

    function setStatus(message, type) {
      statusEl.textContent = message || "";
      statusEl.classList.remove("is-success", "is-error");
      if (type === "success") {
        statusEl.classList.add("is-success");
      } else if (type === "error") {
        statusEl.classList.add("is-error");
      }
    }

    function stripHtmlText(rawHtml) {
      const div = document.createElement("div");
      div.innerHTML = rawHtml || "";
      return (div.textContent || div.innerText || "").trim();
    }

    button.addEventListener("click", async function () {
      const title = titleInput ? titleInput.value.trim() : "";
      const recipeHtml = readProseHtml("id_recipe");
      const existingIntroHtml = readProseHtml("id_intro");
      const existingMeta = metaInput ? metaInput.value.trim() : "";
      const existingAlt = altInput ? altInput.value.trim() : "";
      const authorNotes = notesInput ? notesInput.value.trim() : "";

      if (!title && !stripHtmlText(recipeHtml)) {
        setStatus("Please enter a Title and Recipe ingredients/instructions first.", "error");
        return;
      }

      const hasExisting = Boolean(stripHtmlText(existingIntroHtml) || existingMeta || existingAlt);
      if (hasExisting) {
        const confirmed = await showAdminModal({
          title: "Replace Existing AI Drafts?",
          body: "Replace existing Intro, Meta Description, and Image Alt with new AI-generated drafts?",
          note: "You can review and edit everything before saving.",
          confirmText: "Replace Drafts",
          cancelText: "Cancel",
          accent: "purple",
        });
        if (!confirmed) {
          return;
        }
      }

      button.disabled = true;
      button.classList.add("is-loading");
      if (labelEl) {
        labelEl.textContent = "Generating…";
      }
      setStatus("Calling Gemini…", null);

      try {
        const csrfInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
        const csrfToken = (csrfInput && csrfInput.value) || getCookie("csrftoken");

        const categoryText =
          categoryInput && categoryInput.selectedOptions && categoryInput.selectedOptions[0]
            ? categoryInput.selectedOptions[0].textContent.trim()
            : "";

        const response = await fetch(endpointUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": csrfToken,
          },
          body: JSON.stringify({
            title: title,
            recipe_html: recipeHtml,
            existing_intro: existingIntroHtml,
            author_notes: authorNotes,
            category: categoryText,
            post_id: postId || null,
            regenerate: hasGeneratedOnce,
          }),
        });

        const data = await response.json().catch(function () {
          return {};
        });

        if (!response.ok) {
          throw new Error(data.error || "AI generation failed (HTTP " + response.status + ").");
        }

        if (data.intro_html) {
          writeProseHtml("id_intro", data.intro_html);
        }
        if (metaInput && typeof data.meta_description === "string") {
          metaInput.value = data.meta_description;
          metaInput.dispatchEvent(new Event("input", { bubbles: true }));
          metaInput.dispatchEvent(new Event("change", { bubbles: true }));
          updateMetaCounter();
          flashUpdated(metaInput);
        }
        if (altInput && typeof data.image_alt === "string") {
          altInput.value = data.image_alt;
          altInput.dispatchEvent(new Event("input", { bubbles: true }));
          altInput.dispatchEvent(new Event("change", { bubbles: true }));
          updateAltCounter();
          flashUpdated(altInput);
        }

        const allowSamplingInput = document.getElementById("id_allow_ai_sampling");
        if (allowSamplingInput && allowSamplingInput.checked) {
          allowSamplingInput.checked = false;
          allowSamplingInput.dispatchEvent(new Event("change", { bubbles: true }));
        }

        hasGeneratedOnce = true;
        const modelTag = data.model ? " (" + data.model + ")" : "";
        setStatus("✓ Draft populated" + modelTag + " — review & edit before saving.", "success");
      } catch (err) {
        setStatus(err && err.message ? err.message : "Failed to generate AI draft.", "error");
      } finally {
        button.disabled = false;
        button.classList.remove("is-loading");
        if (labelEl) {
          labelEl.textContent = "Generate with AI";
        }
      }
    });
  }

  function initInstagramControls() {
    const toolbar = document.getElementById("tsf-ai-toolbar");
    const captionInput = document.getElementById("id_instagram_caption");
    if (!toolbar || !captionInput) {
      return;
    }

    // Move Instagram then Publishing (Status) after GALLERY, right above .submit-row
    const igFieldset = document.querySelector("fieldset.tsf-instagram-fieldset");
    const pubFieldset = document.querySelector("fieldset.tsf-publishing-fieldset");
    const submitRow = document.querySelector("#post_form .submit-row");
    const galleryGroup = document.getElementById("postimage_set-group");
    const bottomFieldsets = [igFieldset, pubFieldset].filter(Boolean);
    if (bottomFieldsets.length > 0) {
      if (submitRow && submitRow.parentNode) {
        bottomFieldsets.forEach(function (fs) {
          submitRow.parentNode.insertBefore(fs, submitRow);
        });
      } else if (galleryGroup && galleryGroup.parentNode) {
        let anchor = galleryGroup;
        bottomFieldsets.forEach(function (fs) {
          anchor.insertAdjacentElement("afterend", fs);
          anchor = fs;
        });
      }
    }

    const previewUrl = toolbar.dataset.igPreviewUrl || "";
    const forcePostUrl = toolbar.dataset.igForcePostUrl || "";
    const savedStatus = toolbar.dataset.postStatus || "0";
    let isPosted = toolbar.dataset.igPosted === "1";
    const savedCaption = captionInput.value;
    const statusSelect = document.getElementById("id_status");

    const fieldRow = captionInput.closest(".form-row");
    if (!fieldRow || fieldRow.querySelector(".tsf-ig-actions")) {
      return;
    }

    const actionsWrap = document.createElement("div");
    actionsWrap.className = "tsf-ig-actions";

    const previewBtn = document.createElement("button");
    previewBtn.type = "button";
    previewBtn.id = "tsf-ig-preview-btn";
    previewBtn.className = "tsf-ig-btn";
    previewBtn.innerHTML = '<span aria-hidden="true">✨</span> Preview AI Caption';
    actionsWrap.appendChild(previewBtn);

    const postIgBtn = document.createElement("button");
    postIgBtn.type = "button";
    postIgBtn.id = "tsf-ig-force-post-btn";
    postIgBtn.className = "tsf-ig-btn tsf-ig-btn--force";
    actionsWrap.appendChild(postIgBtn);

    const helperNoteEl = document.createElement("span");
    helperNoteEl.id = "tsf-ig-helper-note";
    helperNoteEl.className = "tsf-ig-helper-note";
    actionsWrap.appendChild(helperNoteEl);

    const igStatusEl = document.createElement("span");
    igStatusEl.id = "tsf-ig-status";
    igStatusEl.className = "tsf-ai-status";
    igStatusEl.setAttribute("role", "status");
    igStatusEl.setAttribute("aria-live", "polite");
    actionsWrap.appendChild(igStatusEl);

    captionInput.insertAdjacentElement("afterend", actionsWrap);

    function syncPostIgButton() {
      const currentStatus = statusSelect ? String(statusSelect.value) : savedStatus;
      const captionDirty = captionInput.value !== savedCaption;
      const statusDirty = currentStatus !== savedStatus;

      if (isPosted) {
        postIgBtn.disabled = true;
        postIgBtn.classList.add("is-posted");
        postIgBtn.innerHTML = '<span aria-hidden="true">✓</span> Posted to Instagram';
        helperNoteEl.textContent = "";
        return;
      }

      postIgBtn.classList.remove("is-posted");
      postIgBtn.innerHTML = '<span aria-hidden="true">🚀</span> Post to Instagram Now';

      if (currentStatus !== "1") {
        postIgBtn.disabled = true;
        helperNoteEl.textContent = "Publish to site first.";
        return;
      }

      if (!forcePostUrl || savedStatus !== "1" || statusDirty || captionDirty) {
        postIgBtn.disabled = true;
        helperNoteEl.textContent = "Save changes first.";
        return;
      }

      postIgBtn.disabled = false;
      helperNoteEl.textContent = "";
    }

    const queueOrderRow = document.querySelector(".form-row.field-ig_queue_order");
    const queueOrderInput = document.getElementById("id_ig_queue_order");
    let queueOrderNoteEl = null;
    if (queueOrderRow && queueOrderInput) {
      queueOrderNoteEl = document.createElement("span");
      queueOrderNoteEl.id = "tsf-queue-order-note";
      queueOrderNoteEl.className = "tsf-queue-note";
      queueOrderInput.insertAdjacentElement("afterend", queueOrderNoteEl);
    }

    function syncQueueOrderVisibility() {
      if (!queueOrderRow) {
        return;
      }
      const currentStatus = statusSelect ? String(statusSelect.value) : savedStatus;
      if (currentStatus === "1") {
        queueOrderRow.classList.add("tsf-queue-hidden");
        queueOrderRow.classList.remove("tsf-queue-dimmed");
        if (queueOrderNoteEl) {
          queueOrderNoteEl.textContent = "";
        }
      } else if (currentStatus === "0") {
        queueOrderRow.classList.remove("tsf-queue-hidden");
        queueOrderRow.classList.add("tsf-queue-dimmed");
        if (queueOrderNoteEl) {
          queueOrderNoteEl.textContent = "Applies when Status is set to Scheduled.";
        }
      } else {
        queueOrderRow.classList.remove("tsf-queue-hidden", "tsf-queue-dimmed");
        if (queueOrderNoteEl) {
          queueOrderNoteEl.textContent = "";
        }
      }
    }

    if (statusSelect) {
      statusSelect.addEventListener("change", syncPostIgButton);
      statusSelect.addEventListener("change", syncQueueOrderVisibility);
    }
    captionInput.addEventListener("input", syncPostIgButton);
    captionInput.addEventListener("change", syncPostIgButton);
    syncPostIgButton();
    syncQueueOrderVisibility();

    function setIgStatus(msg, type) {
      igStatusEl.textContent = msg || "";
      igStatusEl.classList.remove("is-success", "is-error");
      if (type === "success") {
        igStatusEl.classList.add("is-success");
      } else if (type === "error") {
        igStatusEl.classList.add("is-error");
      }
    }

    function getCsrfToken() {
      const csrfInput = document.querySelector('input[name="csrfmiddlewaretoken"]');
      return (csrfInput && csrfInput.value) || getCookie("csrftoken");
    }

    previewBtn.addEventListener("click", async function () {
      const titleInput = document.getElementById("id_title");
      const title = titleInput ? titleInput.value.trim() : "";
      if (!title) {
        setIgStatus("Please enter a Title first.", "error");
        return;
      }

      if (captionInput.value.trim()) {
        const ok = await showAdminModal({
          title: "Replace Instagram Caption?",
          body: "Replace the current Instagram caption with a new AI-generated preview?",
          note: "This only updates the preview box—nothing is posted yet.",
          confirmText: "Replace Caption",
          cancelText: "Cancel",
          accent: "purple",
        });
        if (!ok) {
          return;
        }
      }

      const tagsSelect = document.getElementById("id_tags");
      const selectedTags = tagsSelect
        ? Array.from(tagsSelect.selectedOptions || [])
            .map(function (opt) {
              return opt.textContent.trim();
            })
            .filter(Boolean)
        : [];

      previewBtn.disabled = true;
      previewBtn.classList.add("is-loading");
      setIgStatus("Generating caption preview…", null);

      try {
        const resp = await fetch(previewUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: JSON.stringify({
            title: title,
            intro_html: readProseHtml("id_intro"),
            recipe_html: readProseHtml("id_recipe"),
            tags: selectedTags,
          }),
        });
        const data = await resp.json().catch(function () {
          return {};
        });
        if (!resp.ok) {
          throw new Error(data.error || "Caption preview failed (HTTP " + resp.status + ").");
        }
        captionInput.value = data.caption || "";
        captionInput.dispatchEvent(new Event("input", { bubbles: true }));
        captionInput.dispatchEvent(new Event("change", { bubbles: true }));
        flashUpdated(captionInput);
        setIgStatus("✓ Preview populated — edit freely, then Save.", "success");
      } catch (err) {
        setIgStatus(err && err.message ? err.message : "Failed to preview caption.", "error");
      } finally {
        previewBtn.disabled = false;
        previewBtn.classList.remove("is-loading");
      }
    });

    postIgBtn.addEventListener("click", async function () {
      if (postIgBtn.disabled || !forcePostUrl) {
        return;
      }
      const titleInput = document.getElementById("id_title");
      const recipeTitle = titleInput ? titleInput.value.trim() : "";
      const confirmed = await showAdminModal({
        title: "Post to Instagram Now?",
        body: recipeTitle
          ? 'Publish "' + recipeTitle + '" to @theslimfatty right now?'
          : "Publish this recipe to @theslimfatty right now?",
        note: "This will immediately publish the recipe photos and caption to @theslimfatty on Instagram.",
        confirmText: "Yes, Post to Instagram",
        cancelText: "Cancel",
        accent: "green",
      });
      if (!confirmed) {
        return;
      }

      postIgBtn.disabled = true;
      postIgBtn.classList.add("is-loading");
      setIgStatus("Publishing to Instagram…", null);

      try {
        const resp = await fetch(forcePostUrl, {
          method: "POST",
          credentials: "same-origin",
          headers: {
            "Content-Type": "application/json",
            "X-CSRFToken": getCsrfToken(),
          },
          body: "{}",
        });
        const data = await resp.json().catch(function () {
          return {};
        });
        if (!resp.ok) {
          throw new Error(data.error || "Instagram publish failed (HTTP " + resp.status + ").");
        }
        if (typeof data.caption === "string") {
          captionInput.value = data.caption;
          flashUpdated(captionInput);
        }
        const postedAtCell = document.querySelector(".field-instagram_posted_at .readonly");
        if (postedAtCell && data.posted_at) {
          postedAtCell.textContent = data.posted_at;
        }
        isPosted = true;
        setIgStatus(
          "✓ Posted to Instagram (" +
            data.slides +
            " slide" +
            (data.slides === 1 ? "" : "s") +
            ", Meta ID: " +
            (data.id || "ok") +
            ").",
          "success"
        );
      } catch (err) {
        setIgStatus(err && err.message ? err.message : "Instagram publish failed.", "error");
      } finally {
        postIgBtn.classList.remove("is-loading");
        syncPostIgButton();
      }
    });
  }

  function initStatusSegmentedControl() {
    const statusSelect = document.getElementById("id_status");
    if (!statusSelect || statusSelect.tagName !== "SELECT") {
      return;
    }
    const statusRow = statusSelect.closest(".form-row");
    if (!statusRow || statusRow.querySelector(".tsf-status-segmented")) {
      return;
    }

    const options = Array.from(statusSelect.options || []);
    if (options.length === 0) {
      return;
    }

    statusSelect.classList.add("tsf-status-select-hidden");

    const group = document.createElement("div");
    group.className = "tsf-status-segmented";
    group.setAttribute("role", "radiogroup");
    group.setAttribute("aria-label", "Status");

    const buttons = options.map(function (opt) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "tsf-status-seg-btn";
      btn.setAttribute("role", "radio");
      btn.dataset.statusValue = String(opt.value);
      btn.textContent = opt.textContent.trim();

      btn.addEventListener("click", function () {
        if (statusSelect.disabled) {
          return;
        }
        if (String(statusSelect.value) !== String(opt.value)) {
          statusSelect.value = opt.value;
          statusSelect.dispatchEvent(new Event("change", { bubbles: true }));
        }
        syncSegmentedState();
      });

      btn.addEventListener("keydown", function (ev) {
        if (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft") {
          return;
        }
        ev.preventDefault();
        const idx = buttons.indexOf(btn);
        const delta = ev.key === "ArrowRight" ? 1 : -1;
        const nextBtn = buttons[(idx + delta + buttons.length) % buttons.length];
        if (nextBtn) {
          nextBtn.focus();
          nextBtn.click();
        }
      });

      group.appendChild(btn);
      return btn;
    });

    statusSelect.insertAdjacentElement("afterend", group);

    function syncSegmentedState() {
      const currentVal = String(statusSelect.value);
      buttons.forEach(function (btn) {
        const isActive = btn.dataset.statusValue === currentVal;
        btn.classList.toggle("is-active", isActive);
        btn.setAttribute("aria-checked", isActive ? "true" : "false");
        btn.tabIndex = isActive ? 0 : -1;
      });
    }

    statusSelect.addEventListener("change", syncSegmentedState);
    syncSegmentedState();
  }

  document.addEventListener("DOMContentLoaded", function () {
    initAiAssistant();
    initStatusSegmentedControl();
    initInstagramControls();
  });
})();
