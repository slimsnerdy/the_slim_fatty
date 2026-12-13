(function () {
  "use strict";

  function initCoverImagePreview() {
    const coverInput = document.getElementById("id_image");
    if (!coverInput) {
      return;
    }
    const widget = coverInput.closest(".tsf-cover-image-widget");
    const previewBox = widget ? widget.querySelector(".tsf-cover-preview") : null;
    const btnLabel = widget ? widget.querySelector(".tsf-file-btn") : null;
    const captionEl = widget ? widget.querySelector(".tsf-file-caption") : null;
    if (!previewBox) {
      return;
    }

    let activeCoverObjectUrl = null;
    coverInput.addEventListener("change", function () {
      const file = coverInput.files && coverInput.files[0];
      if (!file) {
        return;
      }
      if (activeCoverObjectUrl) {
        URL.revokeObjectURL(activeCoverObjectUrl);
      }
      activeCoverObjectUrl = URL.createObjectURL(file);
      const img = document.createElement("img");
      img.className = "tsf-admin-thumb";
      img.style.width = "110px";
      img.style.height = "110px";
      img.style.objectFit = "cover";
      img.style.borderRadius = "6px";
      img.style.display = "block";
      img.alt = file.name || "Cover image preview";
      img.src = activeCoverObjectUrl;
      img.dataset.fullSrc = activeCoverObjectUrl;
      previewBox.innerHTML = "";
      previewBox.appendChild(img);
      if (btnLabel) {
        btnLabel.textContent = "Replace";
      }
      if (captionEl) {
        captionEl.textContent = "Selected: " + file.name;
        captionEl.classList.add("is-selected");
      }
    });
  }

  function initBulkDropzone() {
    const dropzone = document.getElementById("tsf-bulk-dropzone");
    const fileInput = document.getElementById("tsf-bulk-gallery-input");
    const previewBar = document.getElementById("tsf-bulk-preview-bar");
    const previewGrid = document.getElementById("tsf-bulk-preview-grid");
    const countEl = document.getElementById("tsf-bulk-count");
    const clearBtn = document.getElementById("tsf-bulk-clear-btn");

    if (!dropzone || !fileInput || !previewGrid) {
      return;
    }

    let queuedFiles = [];
    let activeBulkObjectUrls = [];
    let draggedIndex = null;

    function syncInputFiles() {
      if (typeof DataTransfer === "undefined") {
        return;
      }
      const dt = new DataTransfer();
      queuedFiles.forEach(function (file) {
        dt.items.add(file);
      });
      fileInput.files = dt.files;
    }

    function renderPreviews() {
      activeBulkObjectUrls.forEach(function (u) {
        URL.revokeObjectURL(u);
      });
      activeBulkObjectUrls = [];
      previewGrid.innerHTML = "";
      if (queuedFiles.length === 0) {
        previewBar.hidden = true;
        countEl.textContent = "0 photos queued";
        return;
      }

      previewBar.hidden = false;
      countEl.textContent =
        queuedFiles.length === 1
          ? "1 photo queued for upload"
          : queuedFiles.length + " photos queued for upload";

      queuedFiles.forEach(function (file, index) {
        const card = document.createElement("div");
        card.className = "tsf-bulk-thumb-card";
        card.draggable = true;
        card.dataset.index = String(index);

        const badge = document.createElement("span");
        badge.className = "tsf-bulk-thumb-badge";
        badge.textContent = String(index + 1);

        const removeBtn = document.createElement("button");
        removeBtn.type = "button";
        removeBtn.className = "tsf-bulk-thumb-remove";
        removeBtn.title = "Remove photo from queue";
        removeBtn.setAttribute("aria-label", "Remove " + file.name);
        removeBtn.textContent = "×";
        removeBtn.addEventListener("click", function (ev) {
          ev.stopPropagation();
          queuedFiles.splice(index, 1);
          syncInputFiles();
          renderPreviews();
        });

        const img = document.createElement("img");
        img.alt = file.name;
        const objectUrl = URL.createObjectURL(file);
        activeBulkObjectUrls.push(objectUrl);
        img.src = objectUrl;
        img.dataset.fullSrc = objectUrl;

        const nameEl = document.createElement("div");
        nameEl.className = "tsf-bulk-thumb-name";
        nameEl.title = file.name;
        nameEl.textContent = file.name;

        card.addEventListener("dragstart", function (ev) {
          draggedIndex = index;
          card.classList.add("is-dragging");
          if (ev.dataTransfer) {
            ev.dataTransfer.effectAllowed = "move";
            ev.dataTransfer.setData("text/plain", String(index));
          }
        });

        card.addEventListener("dragover", function (ev) {
          ev.preventDefault();
          card.classList.add("is-dragover");
        });

        card.addEventListener("dragleave", function () {
          card.classList.remove("is-dragover");
        });

        card.addEventListener("drop", function (ev) {
          ev.preventDefault();
          card.classList.remove("is-dragover");
          if (draggedIndex === null || draggedIndex === index) {
            return;
          }
          const moved = queuedFiles.splice(draggedIndex, 1)[0];
          queuedFiles.splice(index, 0, moved);
          draggedIndex = null;
          syncInputFiles();
          renderPreviews();
        });

        card.addEventListener("dragend", function () {
          draggedIndex = null;
          card.classList.remove("is-dragging");
        });

        card.appendChild(badge);
        card.appendChild(removeBtn);
        card.appendChild(img);
        card.appendChild(nameEl);
        previewGrid.appendChild(card);
      });
    }

    function addFiles(fileList) {
      Array.from(fileList || []).forEach(function (file) {
        if (file && (!file.type || file.type.startsWith("image/"))) {
          queuedFiles.push(file);
        }
      });
      syncInputFiles();
      renderPreviews();
    }

    dropzone.addEventListener("click", function () {
      fileInput.click();
    });

    dropzone.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") {
        ev.preventDefault();
        fileInput.click();
      }
    });

    fileInput.addEventListener("change", function () {
      if (fileInput.files && fileInput.files.length > 0) {
        addFiles(fileInput.files);
      }
    });

    dropzone.addEventListener("dragover", function (ev) {
      ev.preventDefault();
      dropzone.classList.add("is-dragover");
    });

    dropzone.addEventListener("dragleave", function () {
      dropzone.classList.remove("is-dragover");
    });

    dropzone.addEventListener("drop", function (ev) {
      ev.preventDefault();
      dropzone.classList.remove("is-dragover");
      if (ev.dataTransfer && ev.dataTransfer.files && ev.dataTransfer.files.length > 0) {
        addFiles(ev.dataTransfer.files);
      }
    });

    if (clearBtn) {
      clearBtn.addEventListener("click", function () {
        queuedFiles = [];
        syncInputFiles();
        renderPreviews();
      });
    }
  }

  function initInlineDragAndDrop() {
    const inlineGroup = document.getElementById("postimage_set-group");
    if (!inlineGroup) {
      return;
    }

    const tbody = inlineGroup.querySelector("table tbody");
    if (!tbody) {
      return;
    }

    let draggedRow = null;

    function getDataRows() {
      return Array.from(tbody.querySelectorAll("tr.form-row")).filter(function (row) {
        return !row.classList.contains("empty-form");
      });
    }

    function clearDropIndicators() {
      getDataRows().forEach(function (row) {
        row.classList.remove("tsf-row-drop-above", "tsf-row-drop-below");
      });
    }

    function renumberOrders() {
      let orderNum = 1;
      getDataRows().forEach(function (row) {
        const orderInput = row.querySelector('input[name$="-order"]');
        const deleteCheckbox = row.querySelector('input[name$="-DELETE"]');
        if (!orderInput) {
          return;
        }
        if (deleteCheckbox && deleteCheckbox.checked) {
          return;
        }
        orderInput.value = String(orderNum);
        orderNum += 1;
      });
    }

    function bindRow(row) {
      if (row.dataset.tsfDndBound === "1" || row.classList.contains("empty-form")) {
        return;
      }
      row.dataset.tsfDndBound = "1";

      const handle = row.querySelector(".tsf-drag-handle");
      if (handle) {
        handle.addEventListener("mousedown", function () {
          row.draggable = true;
        });
        handle.addEventListener("mouseup", function () {
          row.draggable = false;
        });
      }

      // Upgrade DELETE? checkbox into a Remove / Undo toggle button
      const deleteCell = row.querySelector("td.delete");
      const deleteCheckbox = deleteCell
        ? deleteCell.querySelector('input[type="checkbox"][name$="-DELETE"]')
        : null;
      if (deleteCell && deleteCheckbox && !deleteCell.querySelector(".tsf-delete-toggle-btn")) {
        deleteCheckbox.classList.add("tsf-delete-checkbox-hidden");

        const toggleBtn = document.createElement("button");
        toggleBtn.type = "button";
        toggleBtn.className = "tsf-delete-toggle-btn";

        function syncDeleteState() {
          const isMarked = Boolean(deleteCheckbox.checked);
          row.classList.toggle("tsf-row-marked-delete", isMarked);
          toggleBtn.classList.toggle("is-undo", isMarked);
          toggleBtn.setAttribute("aria-pressed", isMarked ? "true" : "false");
          toggleBtn.title = isMarked
            ? "Keep this photo (undo removal)"
            : "Mark photo for removal on Save";
          toggleBtn.innerHTML = isMarked
            ? '<span aria-hidden="true">↩</span> Undo'
            : '<span aria-hidden="true">🗑</span> Remove';
        }

        toggleBtn.addEventListener("click", function () {
          deleteCheckbox.checked = !deleteCheckbox.checked;
          deleteCheckbox.dispatchEvent(new Event("change", { bubbles: true }));
          syncDeleteState();
          renumberOrders();
        });

        deleteCheckbox.addEventListener("change", function () {
          syncDeleteState();
          renumberOrders();
        });

        deleteCell.appendChild(toggleBtn);
        syncDeleteState();
      }

      row.addEventListener("dragstart", function (ev) {
        if (!row.draggable) {
          ev.preventDefault();
          return;
        }
        draggedRow = row;
        row.classList.add("tsf-row-dragging");
        if (ev.dataTransfer) {
          ev.dataTransfer.effectAllowed = "move";
          ev.dataTransfer.setData("text/plain", row.id || "row");
        }
      });

      row.addEventListener("dragover", function (ev) {
        if (!draggedRow || draggedRow === row) {
          return;
        }
        ev.preventDefault();
        clearDropIndicators();
        const rect = row.getBoundingClientRect();
        const midY = rect.top + rect.height / 2;
        if (ev.clientY < midY) {
          row.classList.add("tsf-row-drop-above");
        } else {
          row.classList.add("tsf-row-drop-below");
        }
      });

      row.addEventListener("drop", function (ev) {
        if (!draggedRow || draggedRow === row) {
          return;
        }
        ev.preventDefault();
        const rect = row.getBoundingClientRect();
        const midY = rect.top + rect.height / 2;
        if (ev.clientY < midY) {
          tbody.insertBefore(draggedRow, row);
        } else {
          tbody.insertBefore(draggedRow, row.nextSibling);
        }
        clearDropIndicators();
        renumberOrders();
      });

      row.addEventListener("dragend", function () {
        row.draggable = false;
        row.classList.remove("tsf-row-dragging");
        clearDropIndicators();
        draggedRow = null;
      });
    }

    // Delegated live preview for all inline file inputs (existing & dynamically added rows)
    const rowObjectUrls = new WeakMap();
    inlineGroup.addEventListener("change", function (ev) {
      const fileInput = ev.target;
      if (!fileInput || fileInput.tagName !== "INPUT" || fileInput.type !== "file") {
        return;
      }
      const row = fileInput.closest("tr.form-row");
      if (!row || row.classList.contains("empty-form")) {
        return;
      }
      const file = fileInput.files && fileInput.files[0];
      const previewCell = row.querySelector("td.field-image_preview");
      if (!file || !previewCell) {
        return;
      }

      const prevUrl = rowObjectUrls.get(row);
      if (prevUrl) {
        URL.revokeObjectURL(prevUrl);
      }
      const objectUrl = URL.createObjectURL(file);
      rowObjectUrls.set(row, objectUrl);

      const img = document.createElement("img");
      img.className = "tsf-admin-thumb";
      img.style.width = "110px";
      img.style.height = "110px";
      img.style.objectFit = "cover";
      img.style.display = "block";
      img.alt = file.name || "";
      img.src = objectUrl;
      img.dataset.fullSrc = objectUrl;
      previewCell.innerHTML = "";
      previewCell.appendChild(img);

      const rowBtn = row.querySelector(".tsf-inline-file-controls .tsf-file-btn");
      const rowCaption = row.querySelector(".tsf-inline-file-caption");
      if (rowBtn) {
        rowBtn.textContent = "Replace";
      }
      if (rowCaption) {
        rowCaption.textContent = file.name;
        rowCaption.classList.add("is-selected");
      }
    });

    getDataRows().forEach(bindRow);

    document.addEventListener("formset:added", function (event) {
      const detail = event.detail || {};
      const rowEl = event.target;
      if (
        (detail.formsetName === "postimage_set" || (rowEl && inlineGroup.contains(rowEl))) &&
        rowEl &&
        rowEl.classList &&
        rowEl.classList.contains("form-row")
      ) {
        bindRow(rowEl);
        renumberOrders();
      }
    });

    if (window.django && window.django.jQuery) {
      window.django.jQuery(document).on("formset:added", function (event, $row, formsetName) {
        if (formsetName === "postimage_set") {
          const rowEl = $row && $row[0] ? $row[0] : event.target;
          if (rowEl && rowEl.classList && rowEl.classList.contains("form-row")) {
            bindRow(rowEl);
            renumberOrders();
          }
        }
      });
    }
  }

  function initThumbnailLightbox() {
    if (document.getElementById("tsf-admin-lightbox")) {
      return;
    }

    const overlay = document.createElement("div");
    overlay.id = "tsf-admin-lightbox";
    overlay.className = "tsf-admin-lightbox";
    overlay.hidden = true;
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", "Image preview");

    overlay.innerHTML =
      '<div class="tsf-admin-lightbox__dialog">' +
      '  <button type="button" class="tsf-admin-lightbox__close" aria-label="Close preview">&times;</button>' +
      '  <img class="tsf-admin-lightbox__img" src="" alt="" />' +
      '  <div class="tsf-admin-lightbox__caption"></div>' +
      "</div>";

    document.body.appendChild(overlay);

    const imgEl = overlay.querySelector(".tsf-admin-lightbox__img");
    const captionEl = overlay.querySelector(".tsf-admin-lightbox__caption");
    const closeBtn = overlay.querySelector(".tsf-admin-lightbox__close");

    let loadRequestId = 0;

    function openLightbox(src, caption) {
      if (!src) {
        return;
      }
      const reqId = ++loadRequestId;
      imgEl.alt = caption || "Full image preview";
      captionEl.textContent = caption || "";
      captionEl.hidden = !caption;
      imgEl.src = src;

      function reveal() {
        if (reqId !== loadRequestId) {
          return;
        }
        overlay.hidden = false;
        document.body.classList.add("tsf-lightbox-open");
        closeBtn.focus();
      }

      const waitForLoad =
        imgEl.complete && imgEl.naturalWidth > 0
          ? Promise.resolve()
          : new Promise(function (resolve) {
              imgEl.addEventListener("load", resolve, { once: true });
              imgEl.addEventListener("error", resolve, { once: true });
            });

      waitForLoad
        .then(function () {
          return typeof imgEl.decode === "function" ? imgEl.decode() : undefined;
        })
        .catch(function () {
          // Fallback: still reveal if decode() rejects
        })
        .then(reveal);
    }

    function closeLightbox() {
      loadRequestId += 1;
      if (overlay.hidden) {
        return;
      }
      overlay.hidden = true;
      imgEl.src = "";
      document.body.classList.remove("tsf-lightbox-open");
    }

    closeBtn.addEventListener("click", closeLightbox);
    overlay.addEventListener("click", function (ev) {
      if (ev.target === overlay) {
        closeLightbox();
      }
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !overlay.hidden) {
        closeLightbox();
      }
    });

    document.addEventListener("click", function (ev) {
      const thumb = ev.target.closest(
        ".tsf-cover-preview img.tsf-admin-thumb, #postimage_set-group td.field-image_preview img.tsf-admin-thumb, #result_list td.field-image_preview img.tsf-admin-thumb, .tsf-bulk-thumb-card img"
      );
      if (!thumb) {
        return;
      }
      ev.preventDefault();
      let caption = thumb.alt || "";
      if (!caption) {
        const inlineRow = thumb.closest("tr.form-row");
        const altInput = inlineRow ? inlineRow.querySelector('input[name$="-image_alt"]') : null;
        if (altInput && altInput.value.trim()) {
          caption = altInput.value.trim();
        } else {
          const listRow = thumb.closest("#result_list tr");
          const titleCell = listRow
            ? listRow.querySelector("th.field-title, td.field-title")
            : null;
          if (titleCell && titleCell.textContent.trim()) {
            caption = titleCell.textContent.trim();
          }
        }
      }
      openLightbox(thumb.dataset.fullSrc || thumb.src, caption);
    });
  }

  function initDeletePostLabel() {
    const deleteLink = document.querySelector(".submit-row a.deletelink");
    if (deleteLink) {
      deleteLink.textContent = "Delete Post";
    }
  }

  function initChangelistDeleteButton() {
    const form = document.getElementById("changelist-form");
    if (!form) {
      return;
    }
    const actionsBar = form.querySelector(".actions");
    if (!actionsBar || actionsBar.querySelector(".tsf-delete-selected-btn")) {
      return;
    }

    const actionSelect = actionsBar.querySelector('select[name="action"]');
    const runBtn = actionsBar.querySelector('button[type="submit"][name="index"]');
    if (!actionSelect || !runBtn) {
      return;
    }

    const hasDeleteOption = Array.from(actionSelect.options).some(function (opt) {
      return opt.value === "delete_selected";
    });
    if (!hasDeleteOption) {
      return;
    }

    // Visually hide stock "Action:" label/select + "Run" button while keeping them functional
    const actionLabel = actionSelect.closest("label");
    if (actionLabel) {
      actionLabel.classList.add("tsf-action-hidden");
    } else {
      actionSelect.classList.add("tsf-action-hidden");
    }
    runBtn.classList.add("tsf-action-hidden");

    const deleteBtn = document.createElement("button");
    deleteBtn.type = "button";
    deleteBtn.className = "tsf-delete-selected-btn";
    deleteBtn.textContent = "Delete Selected";
    deleteBtn.disabled = true;

    const counter = actionsBar.querySelector(".action-counter");
    if (counter) {
      actionsBar.insertBefore(deleteBtn, counter);
    } else {
      actionsBar.prepend(deleteBtn);
    }

    // Build sharp-cornered in-page confirmation modal
    let modal = document.getElementById("tsf-delete-modal");
    if (!modal) {
      modal = document.createElement("div");
      modal.id = "tsf-delete-modal";
      modal.className = "tsf-confirm-modal";
      modal.hidden = true;
      modal.setAttribute("role", "dialog");
      modal.setAttribute("aria-modal", "true");
      modal.setAttribute("aria-labelledby", "tsf-delete-modal-title");
      modal.innerHTML =
        '<div class="tsf-confirm-modal__dialog">' +
        '  <div class="tsf-confirm-modal__header">' +
        '    <h2 id="tsf-delete-modal-title" class="tsf-confirm-modal__title">Delete Selected Posts?</h2>' +
        '    <button type="button" class="tsf-confirm-modal__close" aria-label="Close">&times;</button>' +
        "  </div>" +
        '  <div class="tsf-confirm-modal__body">' +
        '    <p class="tsf-confirm-modal__lead"></p>' +
        '    <ul class="tsf-confirm-modal__list"></ul>' +
        '    <p class="tsf-confirm-modal__warn">This action cannot be undone. Associated gallery images for these posts will also be deleted.</p>' +
        "  </div>" +
        '  <div class="tsf-confirm-modal__footer">' +
        '    <button type="button" class="tsf-confirm-modal__cancel">Cancel</button>' +
        '    <button type="button" class="tsf-confirm-modal__confirm">Yes, Delete</button>' +
        "  </div>" +
        "</div>";
      document.body.appendChild(modal);
    }

    const leadEl = modal.querySelector(".tsf-confirm-modal__lead");
    const listEl = modal.querySelector(".tsf-confirm-modal__list");
    const closeBtn = modal.querySelector(".tsf-confirm-modal__close");
    const cancelBtn = modal.querySelector(".tsf-confirm-modal__cancel");
    const confirmBtn = modal.querySelector(".tsf-confirm-modal__confirm");

    function closeModal() {
      if (modal.hidden) {
        return;
      }
      modal.hidden = true;
      document.body.classList.remove("tsf-lightbox-open");
      const stale = form.querySelector('input[type="hidden"][name="post"][data-tsf-direct-delete="1"]');
      if (stale) {
        stale.remove();
      }
    }

    function openDeleteModal() {
      const checkedBoxes = Array.from(form.querySelectorAll("input.action-select:checked"));
      const selectAcrossInput = form.querySelector('input[name="select_across"]');
      const acrossAll = selectAcrossInput && selectAcrossInput.value === "1";

      if (checkedBoxes.length === 0 && !acrossAll) {
        return;
      }

      const titles = checkedBoxes.map(function (cb) {
        const row = cb.closest("tr");
        const titleCell = row ? row.querySelector("th.field-title, td.field-title") : null;
        return titleCell ? titleCell.textContent.trim() : "Post #" + cb.value;
      });

      if (acrossAll) {
        leadEl.textContent = "You are about to permanently delete ALL selected posts across all pages:";
      } else if (titles.length === 1) {
        leadEl.textContent = "You are about to permanently delete this post:";
      } else {
        leadEl.textContent = "You are about to permanently delete these " + titles.length + " posts:";
      }

      listEl.innerHTML = "";
      titles.forEach(function (t) {
        const li = document.createElement("li");
        li.textContent = t;
        listEl.appendChild(li);
      });

      confirmBtn.textContent =
        acrossAll || titles.length > 1 ? "Yes, Delete Posts" : "Yes, Delete Post";

      modal.hidden = false;
      document.body.classList.add("tsf-lightbox-open");
      confirmBtn.focus();
    }

    closeBtn.addEventListener("click", closeModal);
    cancelBtn.addEventListener("click", closeModal);
    modal.addEventListener("click", function (ev) {
      if (ev.target === modal) {
        closeModal();
      }
    });
    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Escape" && !modal.hidden) {
        closeModal();
      }
    });

    confirmBtn.addEventListener("click", function () {
      let postInput = form.querySelector('input[type="hidden"][name="post"]');
      if (!postInput) {
        postInput = document.createElement("input");
        postInput.type = "hidden";
        postInput.name = "post";
        postInput.dataset.tsfDirectDelete = "1";
        form.appendChild(postInput);
      }
      postInput.value = "yes";
      actionSelect.value = "delete_selected";
      confirmBtn.disabled = true;
      confirmBtn.textContent = "Deleting…";
      runBtn.click();
    });

    function syncButtonState() {
      const checkedCount = form.querySelectorAll("input.action-select:checked").length;
      const selectAcrossInput = form.querySelector('input[name="select_across"]');
      const acrossAll = selectAcrossInput && selectAcrossInput.value === "1";
      const hasSelection = checkedCount > 0 || Boolean(acrossAll);
      deleteBtn.disabled = !hasSelection;
      actionsBar.classList.toggle("has-selection", hasSelection);
    }

    deleteBtn.addEventListener("click", function () {
      if (deleteBtn.disabled) {
        return;
      }
      openDeleteModal();
    });

    form.addEventListener("change", function (ev) {
      if (
        ev.target &&
        (ev.target.classList.contains("action-select") || ev.target.id === "action-toggle")
      ) {
        syncButtonState();
      }
    });

    actionsBar.addEventListener("click", function (ev) {
      if (ev.target && ev.target.closest(".all a, .clear a")) {
        setTimeout(syncButtonState, 0);
      }
    });

    syncButtonState();
  }

  document.addEventListener("DOMContentLoaded", function () {
    initCoverImagePreview();
    initBulkDropzone();
    initInlineDragAndDrop();
    initThumbnailLightbox();
    initDeletePostLabel();
    initChangelistDeleteButton();
  });
})();
