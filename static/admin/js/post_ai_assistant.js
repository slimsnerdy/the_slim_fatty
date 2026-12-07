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
        const confirmed = window.confirm(
          "Replace existing Intro, Meta Description, and Image Alt with new AI-generated drafts? You can review and edit before saving."
        );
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
    const postStatus = toolbar.dataset.postStatus || "0";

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

    let forceBtn = null;
    if (forcePostUrl && postStatus === "1") {
      forceBtn = document.createElement("button");
      forceBtn.type = "button";
      forceBtn.id = "tsf-ig-force-post-btn";
      forceBtn.className = "tsf-ig-btn tsf-ig-btn--force";
      forceBtn.innerHTML = '<span aria-hidden="true">🚀</span> Force Post Now';
      actionsWrap.appendChild(forceBtn);
    }

    const igStatusEl = document.createElement("span");
    igStatusEl.id = "tsf-ig-status";
    igStatusEl.className = "tsf-ai-status";
    igStatusEl.setAttribute("role", "status");
    igStatusEl.setAttribute("aria-live", "polite");
    actionsWrap.appendChild(igStatusEl);

    captionInput.insertAdjacentElement("afterend", actionsWrap);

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
        const ok = window.confirm(
          "Replace the current Instagram caption with a new AI-generated preview?"
        );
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
        setIgStatus("✓ Preview populated — edit freely, then Save or Force Post.", "success");
      } catch (err) {
        setIgStatus(err && err.message ? err.message : "Failed to preview caption.", "error");
      } finally {
        previewBtn.disabled = false;
      }
    });

    if (forceBtn) {
      forceBtn.addEventListener("click", async function () {
        const confirmed = window.confirm(
          "Publish this recipe to @theslimfatty on Instagram right now?"
        );
        if (!confirmed) {
          return;
        }

        forceBtn.disabled = true;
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
          forceBtn.disabled = false;
        }
      });
    }
  }

  document.addEventListener("DOMContentLoaded", function () {
    initAiAssistant();
    initInstagramControls();
  });
})();
