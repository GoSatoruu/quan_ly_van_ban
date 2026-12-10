(function () {
  "use strict";

  // Màn hình chờ khi chuyển tính năng (điều hướng nội bộ)
  const navLoading = document.getElementById("nav-loading");
  let navLoadingTimer = null;
  let navLoadingFallbackTimer = null;

  function hideNavLoading() {
    if (navLoadingTimer) {
      clearTimeout(navLoadingTimer);
      navLoadingTimer = null;
    }
    if (navLoadingFallbackTimer) {
      clearTimeout(navLoadingFallbackTimer);
      navLoadingFallbackTimer = null;
    }
    if (navLoading) {
      navLoading.classList.remove("open");
      navLoading.setAttribute("aria-hidden", "true");
    }
  }

  function showNavLoading() {
    if (!navLoading) return;
    if (navLoadingTimer) clearTimeout(navLoadingTimer);
    if (navLoadingFallbackTimer) clearTimeout(navLoadingFallbackTimer);
    navLoadingTimer = setTimeout(() => {
      navLoading.classList.add("open");
      navLoading.setAttribute("aria-hidden", "false");
    }, 150);
    navLoadingFallbackTimer = setTimeout(hideNavLoading, 15000);
  }

  document.addEventListener("click", (e) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest("a[href]");
    if (
      !a ||
      a.hasAttribute("download") ||
      a.hasAttribute("data-no-loading") ||
      a.hasAttribute("data-toggle") ||
      a.hasAttribute("data-close") ||
      a.dataset.previewUrl
    ) return;
    const href = a.getAttribute("href");
    if (!href || href.startsWith("#") || href.startsWith("javascript:")) return;
    if ((a.target || "").toLowerCase() === "_blank") return;
    let url;
    try { url = new URL(a.href, location.href); } catch (_) { return; }
    if (url.origin !== location.origin) return;
    if (url.searchParams.get("dl") === "1" || url.pathname.endsWith("/tai/")) return;
    if (url.pathname === location.pathname && url.search === location.search) return;
    showNavLoading();
  });
  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (e.defaultPrevented || !form || form.method.toLowerCase() !== "get") return;
    if (form.querySelector('input[type="file"]')) return;
    showNavLoading();
  });
  window.addEventListener("pageshow", hideNavLoading);
  window.addEventListener("pagehide", hideNavLoading);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && navLoading && navLoading.classList.contains("open")) hideNavLoading();
  });

  // Đóng băng màn hình + thanh tiến trình khi upload tệp (văn bản đi và văn bản đến)
  const uploadLock = document.getElementById("upload-lock");
  const uploadTitle = document.getElementById("upload-title");
  const uploadDetail = document.getElementById("upload-detail");
  const uploadBar = document.getElementById("upload-bar");
  const uploadPct = document.getElementById("upload-pct");
  let isUploading = false;

  function setUploadProgress(pct) {
    if (!uploadBar || !uploadPct) return;
    uploadBar.classList.remove("indeterminate");
    uploadBar.style.width = pct + "%";
    uploadPct.textContent = pct + "%";
  }

  function openUploadLock(title, detail) {
    if (!uploadLock) return;
    if (uploadTitle) uploadTitle.textContent = title;
    if (uploadDetail) uploadDetail.textContent = detail;
    setUploadProgress(0);
    uploadLock.classList.add("open");
    uploadLock.setAttribute("aria-hidden", "false");
  }

  function closeUploadLock() {
    if (!uploadLock) return;
    uploadLock.classList.remove("open");
    uploadLock.setAttribute("aria-hidden", "true");
    if (uploadBar) {
      uploadBar.classList.remove("indeterminate");
      uploadBar.style.width = "0%";
    }
  }

  function activeFileInputs(form) {
    return Array.from(form.querySelectorAll('input[type="file"]')).filter(
      (inp) => !inp.disabled && !inp.closest(".hidden")
    );
  }

  function formatBytes(bytes) {
    if (bytes < 1024) return `${bytes} B`;
    if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
    return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  }

  function fileSummary(form) {
    const files = activeFileInputs(form).flatMap((inp) => Array.from(inp.files || []));
    if (!files.length) return "";
    const total = files.reduce((s, f) => s + f.size, 0);
    const names = files.map((f) => f.name).join(", ");
    return `${files.length} tệp · ${formatBytes(total)} — ${names}`;
  }

  function uploadViaXhr(form, submitter, title, detail) {
    if (isUploading) return;
    isUploading = true;
    const xhr = new XMLHttpRequest();
    const fd = new FormData(form);
    if (submitter && submitter.name) {
      fd.append(submitter.name, submitter.value || "");
    }
    openUploadLock(title, detail);
    xhr.open((form.getAttribute("method") || "POST").toUpperCase(), form.getAttribute("action") || location.href);
    xhr.setRequestHeader("X-Requested-With", "fetch");
    xhr.setRequestHeader("X-Upload-Xhr", "1");
    xhr.upload.addEventListener("progress", (ev) => {
      if (ev.lengthComputable) {
        setUploadProgress(Math.round((ev.loaded / ev.total) * 100));
      } else if (uploadBar) {
        uploadBar.style.width = "";
        uploadBar.classList.add("indeterminate");
      }
    });
    xhr.upload.addEventListener("load", () => {
      if (uploadBar) {
        uploadBar.style.width = "";
        uploadBar.classList.add("indeterminate");
      }
      if (uploadPct) uploadPct.textContent = "100%";
      if (uploadTitle) uploadTitle.textContent = "Đang xử lý văn bản…";
    });
    xhr.addEventListener("load", () => {
      isUploading = false;
      const ct = (xhr.getResponseHeader("Content-Type") || "").toLowerCase();
      if (ct.includes("application/json")) {
        let data = null;
        try { data = JSON.parse(xhr.responseText); } catch (_) { data = null; }
        if (data && data.redirect) {
          location.assign(data.redirect);
        } else {
          closeUploadLock();
          window.alert((data && data.error) || "Tải tệp lên thất bại. Vui lòng thử lại.");
        }
        return;
      }
      if (xhr.status === 422) {
        closeUploadLock();
        document.open();
        document.write(xhr.responseText);
        document.close();
        return;
      }
      const dest = xhr.responseURL || form.getAttribute("action") || location.href;
      if (xhr.status >= 200 && xhr.status < 400) {
        location.assign(dest);
      } else {
        closeUploadLock();
        window.alert("Tải tệp lên thất bại (mã " + xhr.status + "). Vui lòng thử lại.");
      }
    });
    xhr.addEventListener("error", () => {
      isUploading = false;
      closeUploadLock();
      window.alert("Mất kết nối khi tải tệp lên. Vui lòng kiểm tra mạng và thử lại.");
    });
    xhr.addEventListener("abort", () => {
      isUploading = false;
      closeUploadLock();
    });
    xhr.send(fd);
  }

  let clickedSubmit = null;
  document.addEventListener("click", (e) => {
    const btn = e.target.closest("button, input[type='submit']");
    clickedSubmit = btn && btn.form ? btn : null;
  }, true);

  // Xác nhận trước khi gửi (chạy trước xử lý upload để có thể huỷ)
  document.addEventListener("submit", (e) => {
    const msg = (e.submitter && e.submitter.dataset.confirm) || e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

  document.addEventListener("submit", (e) => {
    const form = e.target;
    if (!form || e.defaultPrevented) return;
    if ((form.getAttribute("method") || "get").toLowerCase() !== "post") return;
    const files = activeFileInputs(form).flatMap((inp) => Array.from(inp.files || []));
    if (!files.length) return;
    e.preventDefault();
    if (isUploading) return;
    const submitter = e.submitter || (clickedSubmit && clickedSubmit.form === form ? clickedSubmit : null);
    const chieuSel = form.querySelector('select[name="chieu"], select[name="vb-chieu"]');
    const chieu = chieuSel ? chieuSel.value : "";
    const laDi = chieu === "di";
    const laDen = chieu === "den";
    const title = laDi ? "Đang tải văn bản đi…" : laDen ? "Đang tải văn bản đến…" : "Đang tải tệp văn bản…";
    uploadViaXhr(form, submitter, title, fileSummary(form));
  });

  const drawer = document.getElementById("drawer");
  const overlay = document.getElementById("overlay");
  const body = document.getElementById("drawer-body");

  // Tự ẩn thông báo thành công
  document.querySelectorAll(".msg-success, .msg-info").forEach((m) => setTimeout(() => m.remove(), 4000));

  // Ẩn/hiện các form phụ
  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-toggle]");
    if (!t) return;
    e.preventDefault();
    const el = document.querySelector(t.dataset.toggle);
    if (el) {
      el.classList.toggle("hidden");
      const first = el.querySelector("input:not([type=hidden]),textarea,select");
      if (!el.classList.contains("hidden") && first) first.focus();
    }
  });

  // Chọn văn bản đã có → ẩn phần tải văn bản mới và xoá tệp đã chọn (nếu có)
  document.addEventListener("change", (e) => {
    const s = e.target.closest("select[data-switch]");
    if (!s) return;
    const box = document.querySelector(s.dataset.switch);
    if (box) {
      const chonCoSan = !!s.value;
      box.classList.toggle("hidden", chonCoSan);
      if (chonCoSan) {
        box.querySelectorAll('input[type="file"]').forEach((inp) => { inp.value = ""; });
      }
    }
  });

  // Side panel suy nghĩ AI (think panel)
  const thinkPanel = document.getElementById("think-panel");
  const thinkLabel = document.getElementById("think-label");
  const thinkBody = document.getElementById("think-body");
  const thinkFooter = document.getElementById("think-footer");
  const thinkClose = document.getElementById("think-close");
  let thinkAutoHideTimer = null;

  function openThinkPanel(label) {
    if (!thinkPanel) return;
    clearTimeout(thinkAutoHideTimer);
    if (thinkLabel) thinkLabel.textContent = label || "Đang phân tích…";
    if (thinkBody) thinkBody.textContent = "";
    if (thinkFooter) thinkFooter.textContent = "";
    thinkPanel.classList.remove("closing");
    thinkPanel.classList.add("open", "running");
    thinkPanel.setAttribute("aria-hidden", "false");
  }

  function appendThinkLine(text) {
    if (!thinkBody) return;
    thinkBody.textContent += text;
    thinkBody.scrollTop = thinkBody.scrollHeight;
  }

  function closeThinkPanel(delay) {
    if (!thinkPanel) return;
    clearTimeout(thinkAutoHideTimer);
    thinkPanel.classList.remove("running");
    if (!delay) {
      thinkPanel.classList.remove("open");
      thinkPanel.setAttribute("aria-hidden", "true");
      return;
    }
    thinkAutoHideTimer = setTimeout(() => {
      thinkPanel.classList.add("closing");
      setTimeout(() => {
        thinkPanel.classList.remove("open", "closing");
        thinkPanel.setAttribute("aria-hidden", "true");
      }, 280);
    }, delay);
  }

  function finishThinkPanel(engine, sec, thinking) {
    if (!thinkPanel) return;
    thinkPanel.classList.remove("running");
    if (thinkLabel) thinkLabel.textContent = "Hoàn tất";
    if (thinkBody && thinking) thinkBody.textContent = thinking;
    if (thinkFooter) thinkFooter.textContent = engine ? `${engine}${sec ? " · " + sec + "s" : ""}` : "";
    closeThinkPanel(thinking ? 6000 : 2200);
  }

  if (thinkClose) {
    thinkClose.addEventListener("click", () => closeThinkPanel(0));
  }

  // Đồng hồ & ngày hiện tại trên header
  const clockEl = document.getElementById("live-clock");
  const dateEl = document.getElementById("live-date");
  const THU_VI = ["Chủ nhật", "Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy"];
  const pad2 = (n) => String(n).padStart(2, "0");

  function updateClock() {
    if (!clockEl && !dateEl) return;
    const now = new Date();
    if (clockEl) {
      clockEl.textContent = `${pad2(now.getHours())}:${pad2(now.getMinutes())}:${pad2(now.getSeconds())}`;
    }
    if (dateEl) {
      dateEl.textContent = `${THU_VI[now.getDay()]}, ${pad2(now.getDate())}/${pad2(now.getMonth() + 1)}/${now.getFullYear()}`;
    }
  }
  if (clockEl || dateEl) {
    updateClock();
    setInterval(updateClock, 1000);
  }

  // Lịch tháng mini trên header
  const calToggle = document.getElementById("calendar-toggle");
  const calPopover = document.getElementById("mini-calendar");
  if (calToggle && calPopover) {
    const now = new Date();
    let viewYear = now.getFullYear();
    let viewMonth = now.getMonth();

    function renderCalendar() {
      const today = new Date();
      const firstDay = new Date(viewYear, viewMonth, 1);
      const startOffset = (firstDay.getDay() + 6) % 7; // Thứ Hai = 0 ... Chủ nhật = 6
      const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
      const daysInPrev = new Date(viewYear, viewMonth, 0).getDate();
      const totalCells = Math.ceil((startOffset + daysInMonth) / 7) * 7;

      const cells = [];
      for (let i = 0; i < totalCells; i++) {
        let dayNum;
        let isOther = false;
        let isToday = false;
        if (i < startOffset) {
          dayNum = daysInPrev - startOffset + i + 1;
          isOther = true;
        } else if (i >= startOffset + daysInMonth) {
          dayNum = i - (startOffset + daysInMonth) + 1;
          isOther = true;
        } else {
          dayNum = i - startOffset + 1;
          isToday =
            dayNum === today.getDate() &&
            viewMonth === today.getMonth() &&
            viewYear === today.getFullYear();
        }
        const cls = ["cal-day", isOther ? "other-month" : "", isToday ? "today" : ""].filter(Boolean).join(" ");
        cells.push(`<div class="${cls}">${dayNum}</div>`);
      }

      calPopover.innerHTML = `
        <div class="cal-head">
          <span class="cal-title">Tháng ${viewMonth + 1}, ${viewYear}</span>
          <div class="cal-nav">
            <button type="button" class="cal-btn" data-cal="prev" aria-label="Tháng trước">&lsaquo;</button>
            <button type="button" class="cal-btn" data-cal="today">Hôm nay</button>
            <button type="button" class="cal-btn" data-cal="next" aria-label="Tháng sau">&rsaquo;</button>
          </div>
        </div>
        <div class="cal-grid">
          <div class="cal-wd">T2</div><div class="cal-wd">T3</div><div class="cal-wd">T4</div>
          <div class="cal-wd">T5</div><div class="cal-wd">T6</div><div class="cal-wd">T7</div><div class="cal-wd">CN</div>
          ${cells.join("")}
        </div>`;
    }

    function setCalendarOpen(open) {
      calPopover.classList.toggle("hidden", !open);
      calToggle.setAttribute("aria-expanded", open ? "true" : "false");
      if (open) renderCalendar();
    }

    calToggle.addEventListener("click", (e) => {
      e.stopPropagation();
      const willOpen = calPopover.classList.contains("hidden");
      if (willOpen) {
        const cur = new Date();
        viewYear = cur.getFullYear();
        viewMonth = cur.getMonth();
      }
      setCalendarOpen(willOpen);
    });

    calPopover.addEventListener("click", (e) => {
      e.stopPropagation();
      const btn = e.target.closest("[data-cal]");
      if (!btn) return;
      const action = btn.dataset.cal;
      if (action === "prev") {
        viewMonth -= 1;
        if (viewMonth < 0) {
          viewMonth = 11;
          viewYear -= 1;
        }
      } else if (action === "next") {
        viewMonth += 1;
        if (viewMonth > 11) {
          viewMonth = 0;
          viewYear += 1;
        }
      } else if (action === "today") {
        const cur = new Date();
        viewYear = cur.getFullYear();
        viewMonth = cur.getMonth();
      }
      renderCalendar();
    });

    document.addEventListener("click", (e) => {
      if (!calPopover.classList.contains("hidden") && !calPopover.contains(e.target) && !calToggle.contains(e.target)) {
        setCalendarOpen(false);
      }
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !calPopover.classList.contains("hidden")) {
        setCalendarOpen(false);
      }
    });
  }

  // Modal xem trước văn bản trực tiếp trên site
  const previewModal = document.getElementById("preview-modal");
  const previewOverlay = document.getElementById("preview-overlay");
  const previewTitle = document.getElementById("preview-title");
  const previewBadge = document.getElementById("preview-badge");
  const previewOpenTab = document.getElementById("preview-open-tab");
  const previewDownload = document.getElementById("preview-download");
  const previewBody = document.getElementById("preview-body");

  function openPreview(trigger) {
    if (!previewModal || !previewOverlay || !previewBody) return;
    const url = trigger.dataset.previewUrl;
    if (!url) return;
    const dlUrl = trigger.dataset.downloadUrl || url;
    const title = trigger.dataset.previewTitle || "Xem trước văn bản";
    const badge = trigger.dataset.previewBadge || "";
    const kind = trigger.dataset.previewType || "other";

    if (previewTitle) previewTitle.textContent = title;
    if (previewBadge) {
      if (badge) {
        previewBadge.textContent = badge;
        previewBadge.classList.remove("hidden");
      } else {
        previewBadge.classList.add("hidden");
      }
    }
    if (previewOpenTab) previewOpenTab.href = url;
    if (previewDownload) previewDownload.href = dlUrl;

    previewBody.innerHTML = "";
    if (kind === "image") {
      const img = document.createElement("img");
      img.src = url;
      img.alt = title;
      img.className = "preview-img";
      previewBody.appendChild(img);
    } else {
      const iframe = document.createElement("iframe");
      iframe.src = url;
      iframe.title = title;
      iframe.className = "preview-frame";
      previewBody.appendChild(iframe);
    }

    previewModal.classList.add("open");
    previewOverlay.classList.add("open");
    previewModal.setAttribute("aria-hidden", "false");
    previewOverlay.setAttribute("aria-hidden", "false");
  }

  function closePreview() {
    if (!previewModal || !previewOverlay || !previewBody) return;
    previewModal.classList.remove("open");
    previewOverlay.classList.remove("open");
    previewModal.setAttribute("aria-hidden", "true");
    previewOverlay.setAttribute("aria-hidden", "true");
    previewBody.innerHTML = "";
  }

  if (previewModal && previewOverlay) {
    document.addEventListener("click", (e) => {
      const trigger = e.target.closest("[data-preview-url]");
      if (trigger) {
        e.preventDefault();
        e.stopPropagation();
        openPreview(trigger);
        return;
      }
      if (e.target.closest("[data-preview-close]")) {
        closePreview();
      }
    });
    previewOverlay.addEventListener("click", closePreview);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && previewModal.classList.contains("open")) {
        e.stopImmediatePropagation();
        closePreview();
      }
    });
  }

  // Đóng/mở sidebar trên màn hình nhỏ
  const sidebar = document.getElementById("sidebar");
  const sidebarToggle = document.getElementById("sidebar-toggle");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  if (sidebar && sidebarToggle && sidebarBackdrop) {
    function setSidebarOpen(open) {
      sidebar.classList.toggle("open", open);
      sidebarBackdrop.classList.toggle("open", open);
      sidebarToggle.setAttribute("aria-expanded", open ? "true" : "false");
    }
    sidebarToggle.addEventListener("click", () => {
      setSidebarOpen(!sidebar.classList.contains("open"));
    });
    sidebarBackdrop.addEventListener("click", () => setSidebarOpen(false));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && sidebar.classList.contains("open")) {
        setSidebarOpen(false);
      }
    });
  }

  // Tạo nhanh nhiệm vụ từ văn bản chỉ đạo bằng AI Harness
  const aiCard = document.getElementById("ai-import-card");
  const aiFile = document.getElementById("ai-doc-file");
  const aiExistingVb = document.getElementById("ai-existing-vb");
  const aiDocText = document.getElementById("ai-doc-text");
  const aiNote = document.getElementById("ai-doc-note");
  const aiBtn = document.getElementById("ai-extract-btn");
  const aiStatus = document.getElementById("ai-extract-status");
  const aiResultPanel = document.getElementById("ai-result-panel");
  const aiRo6Pills = document.getElementById("ai-ro6-pills");
  const aiSummaryText = document.getElementById("ai-summary-text");
  const aiMocWrap = document.getElementById("ai-moc-wrap");
  const aiMocList = document.getElementById("ai-moc-list");
  const aiMocJson = document.getElementById("ai-moc-json");
  const nvForm = document.getElementById("nv-form");

  if (aiCard && aiBtn && aiStatus && nvForm) {
    let activeMode = "file";
    let lastUploadedVbId = "";

    function markFilled(el) {
      if (!el) return;
      el.classList.add("ai-filled");
      setTimeout(() => el.classList.remove("ai-filled"), 3500);
    }

    function setFieldVal(name, val, clearIfEmpty, fallbackVal) {
      const el = nvForm.querySelector(`[name="${name}"]`);
      if (!el) return;
      const isEmpty = val === null || val === undefined || val === "";
      if (isEmpty) {
        if (clearIfEmpty) {
          el.value = fallbackVal !== undefined ? String(fallbackVal) : "";
        }
        return;
      }
      const strVal = String(val);
      if (el.tagName === "SELECT") {
        const hasOpt = Array.from(el.options).some((o) => o.value === strVal);
        if (!hasOpt) {
          if (clearIfEmpty) el.value = fallbackVal !== undefined ? String(fallbackVal) : "";
          return;
        }
      }
      el.value = strVal;
      el.dispatchEvent(new Event("change", { bubbles: true }));
      markFilled(el);
    }

    function formatUnmatchedHints(hints) {
      if (!hints || typeof hints !== "object") return "";
      const parts = [];
      if (hints.chu_tri) parts.push(`Chủ trì: ${hints.chu_tri}`);
      if (hints.nguoi_giao) parts.push(`Người giao: ${hints.nguoi_giao}`);
      if (hints.nguoi_duyet) parts.push(`Người duyệt: ${hints.nguoi_duyet}`);
      if (Array.isArray(hints.phoi_hop) && hints.phoi_hop.length) {
        parts.push(`Phối hợp: ${hints.phoi_hop.join(", ")}`);
      }
      return parts.length ? `AI nhận diện nhưng chưa có trong danh bạ (${parts.join(" · ")}).` : "";
    }

    function fillDauRa(items) {
      const tbody = nvForm.querySelector("table.formset tbody");
      const totalInput = nvForm.querySelector('input[name="dau_ra-TOTAL_FORMS"]');
      if (!tbody || !totalInput) return;

      const list = Array.isArray(items) ? items : [];
      const targetCount = Math.max(1, list.length);

      while (tbody.querySelectorAll("tr").length < targetCount) {
        const idx = tbody.querySelectorAll("tr").length;
        const tpl = tbody.querySelector("tr");
        if (!tpl) break;
        const clone = tpl.cloneNode(true);
        clone.querySelectorAll("input, select, textarea").forEach((inp) => {
          if (inp.name) inp.name = inp.name.replace(/-\d+-/, `-${idx}-`);
          if (inp.id) inp.id = inp.id.replace(/-\d+-/, `-${idx}-`);
          if (inp.type === "checkbox") inp.checked = false;
          else if (inp.tagName === "SELECT") inp.value = "BC";
          else inp.value = "";
        });
        tbody.appendChild(clone);
      }
      while (tbody.querySelectorAll("tr").length > targetCount) {
        const last = tbody.querySelector("tr:last-child");
        const idInp = last ? last.querySelector('input[name$="-id"]') : null;
        if (!last || (idInp && idInp.value)) break;
        last.remove();
      }
      totalInput.value = String(tbody.querySelectorAll("tr").length);

      if (!list.length) {
        setFieldVal("dau_ra-0-loai_van_ban", "BC", true, "BC");
        setFieldVal("dau_ra-0-mo_ta", "", true, "");
        setFieldVal("dau_ra-0-tieu_chi", "", true, "");
        return;
      }

      list.forEach((item, idx) => {
        setFieldVal(`dau_ra-${idx}-loai_van_ban`, item.loai_van_ban || "BC", true, "BC");
        setFieldVal(`dau_ra-${idx}-mo_ta`, item.mo_ta || "", true, "");
        setFieldVal(`dau_ra-${idx}-tieu_chi`, item.tieu_chi || "", true, "");
      });
    }

    function renderRo6Pills(container, items) {
      if (!container || !Array.isArray(items)) return;
      container.innerHTML = "";
      items.forEach((it) => {
        const span = document.createElement("span");
        span.className = `ro6-pill ${it.dat ? "ok" : "miss"}`;
        span.textContent = `${it.dat ? "✓" : "!"} ${it.nhom}`;
        container.appendChild(span);
      });
    }

    aiCard.querySelectorAll("[data-ai-mode]").forEach((btn) => {
      btn.addEventListener("click", () => {
        activeMode = btn.dataset.aiMode || "file";
        aiCard.querySelectorAll("[data-ai-mode]").forEach((b) => b.classList.toggle("active", b === btn));
        aiCard.querySelectorAll("[data-ai-panel]").forEach((p) => {
          p.classList.toggle("hidden", p.dataset.aiPanel !== activeMode);
        });
      });
    });

    aiBtn.addEventListener("click", async () => {
      const csrf = nvForm.querySelector('input[name="csrfmiddlewaretoken"]');
      const fd = new FormData();

      if (activeMode === "file") {
        if (!aiFile || !aiFile.files || !aiFile.files.length) {
          aiStatus.innerHTML = '<span class="error">Vui lòng chọn tệp văn bản chỉ đạo trước.</span>';
          if (aiFile) aiFile.focus();
          return;
        }
        fd.append("file", aiFile.files[0]);
        if (lastUploadedVbId) fd.append("cap_nhat_vb_id", lastUploadedVbId);
      } else if (activeMode === "existing") {
        if (!aiExistingVb || !aiExistingVb.value) {
          aiStatus.innerHTML = '<span class="error">Vui lòng chọn một văn bản đầu vào có sẵn.</span>';
          if (aiExistingVb) aiExistingVb.focus();
          return;
        }
        fd.append("van_ban_id", aiExistingVb.value);
      } else {
        const rawTxt = aiDocText ? aiDocText.value.trim() : "";
        if (!rawTxt) {
          aiStatus.innerHTML = '<span class="error">Vui lòng dán nội dung chỉ đạo trước.</span>';
          if (aiDocText) aiDocText.focus();
          return;
        }
        fd.append("van_ban_tho", rawTxt);
      }

      if (aiNote && aiNote.value.trim()) fd.append("yeu_cau", aiNote.value.trim());

      aiBtn.disabled = true;
      aiBtn.textContent = "Đang phân tích…";
      aiStatus.textContent = "Đang phân tích văn bản và trích xuất thông tin 6 rõ…";
      openThinkPanel("Đang tạo nhiệm vụ…");
      const thinkSteps = [
        "• Đọc văn bản đầu vào…",
        "\n• Nhận diện số ký hiệu, ngày ban hành, cơ quan…",
        "\n• Xác định trích yếu làm tên nhiệm vụ…",
        "\n• Trích xuất nhiệm vụ được giao, chủ trì, phối hợp…",
        "\n• Đối chiếu danh bạ cán bộ…",
        "\n• Tạo đề xuất đầu ra yêu cầu…",
        "\n• Chuẩn hoá dữ liệu 6 rõ…",
      ];
      let stepIdx = 0;
      const thinkTimer = setInterval(() => {
        if (stepIdx < thinkSteps.length) {
          appendThinkLine(thinkSteps[stepIdx]);
          stepIdx += 1;
        }
      }, 700);
      try {
        const resp = await fetch(aiCard.dataset.extractUrl, {
          method: "POST",
          body: fd,
          headers: csrf ? { "X-CSRFToken": csrf.value } : {},
          credentials: "same-origin",
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          throw new Error((data && data.error) || `Lỗi máy chủ (${resp.status})`);
        }

        const dauVaoSel = nvForm.querySelector('select[name="dau_vao"]');
        if (dauVaoSel && data.van_ban) {
          if (activeMode === "file") lastUploadedVbId = String(data.van_ban.id);
          let opt = dauVaoSel.querySelector(`option[value="${data.van_ban.id}"]`);
          if (!opt) {
            opt = document.createElement("option");
            opt.value = String(data.van_ban.id);
            dauVaoSel.prepend(opt);
          }
          opt.textContent = data.van_ban.label;
          opt.selected = true;
          markFilled(dauVaoSel);
        }

        const nv = data.nhiem_vu || {};
        setFieldVal("tieu_de", nv.tieu_de, true);
        setFieldVal("noi_dung", nv.noi_dung, true);
        setFieldVal("pham_vi", nv.pham_vi, true);
        setFieldVal("nguon_giao_viec", nv.nguon_giao_viec, true);
        setFieldVal("chu_tri", nv.chu_tri_id, true);
        setFieldVal("don_vi", nv.don_vi, true);
        setFieldVal("han_hoan_thanh", nv.han_hoan_thanh, true);
        setFieldVal("uu_tien", nv.uu_tien, true, "2");
        setFieldVal("nguoi_giao", nv.nguoi_giao_id, true);
        setFieldVal("nguoi_duyet", nv.nguoi_duyet_id, true);
        setFieldVal("quyen_quyet_dinh", nv.quyen_quyet_dinh, true);

        const phSel = nvForm.querySelector('select[name="phoi_hop"]');
        if (phSel && Array.isArray(nv.phoi_hop_ids)) {
          const wanted = new Set(nv.phoi_hop_ids.map(String));
          Array.from(phSel.options).forEach((o) => {
            o.selected = wanted.has(o.value);
          });
          if (wanted.size) markFilled(phSel);
        }

        fillDauRa(nv.dau_ra);

        if (aiMocJson) {
          aiMocJson.value = Array.isArray(data.moc_tien_do) && data.moc_tien_do.length ? JSON.stringify(data.moc_tien_do) : "";
        }

        aiStatus.innerHTML = "";
        const okSpan = document.createElement("span");
        okSpan.className = "ok";
        const sec = data.thoi_gian_giay ? ` · ${data.thoi_gian_giay}s` : "";
        okSpan.textContent = `Đã điền sẵn (${data.engine}${sec}).`;
        aiStatus.appendChild(okSpan);
        clearInterval(thinkTimer);
        finishThinkPanel(data.engine, data.thoi_gian_giay, data.suy_nghi || "");

        if (data.nhan_phuong_thuc) {
          const modeBadge = document.createElement("span");
          modeBadge.className = "badge";
          modeBadge.textContent = data.nhan_phuong_thuc;
          aiStatus.appendChild(modeBadge);
        }

        if (data.van_ban && data.van_ban.preview_url) {
          const pvBtn = document.createElement("button");
          pvBtn.type = "button";
          pvBtn.className = "doc-chip doc-chip-in";
          pvBtn.textContent = `Xem trước ${data.van_ban.ten_ngan}`;
          pvBtn.dataset.previewUrl = data.van_ban.preview_url;
          pvBtn.dataset.downloadUrl = data.van_ban.download_url || data.van_ban.preview_url;
          pvBtn.dataset.previewTitle = data.van_ban.label || data.van_ban.ten_ngan;
          pvBtn.dataset.previewBadge = "VB đầu vào / Chỉ đạo";
          pvBtn.dataset.previewType = data.van_ban.preview_type || "other";
          aiStatus.appendChild(pvBtn);
        }
        if (data.warning) {
          const warnSpan = document.createElement("span");
          warnSpan.className = "muted";
          warnSpan.textContent = `Lưu ý: ${data.warning}`;
          aiStatus.appendChild(warnSpan);
        }

        if (aiResultPanel) {
          aiResultPanel.classList.remove("hidden");
          renderRo6Pills(aiRo6Pills, data.danh_gia_6_ro);
          if (aiSummaryText) {
            const pt = data.phan_tich || {};
            const unmatchedMsg = formatUnmatchedHints(data.goi_y_chua_khop);
            aiSummaryText.textContent = [pt.tom_tat, pt.luu_y ? `Lưu ý: ${pt.luu_y}` : "", unmatchedMsg]
              .filter(Boolean)
              .join(" — ");
          }
          if (aiMocWrap && aiMocList) {
            aiMocList.innerHTML = "";
            if (Array.isArray(data.moc_tien_do) && data.moc_tien_do.length) {
              data.moc_tien_do.forEach((m) => {
                const li = document.createElement("li");
                li.textContent = m.han ? `${m.ten} (hạn ${m.han})` : m.ten;
                aiMocList.appendChild(li);
              });
              aiMocWrap.classList.remove("hidden");
            } else {
              aiMocWrap.classList.add("hidden");
            }
          }
        }
      } catch (err) {
        clearInterval(thinkTimer);
        aiStatus.innerHTML = "";
        const errSpan = document.createElement("span");
        errSpan.className = "error";
        errSpan.textContent = `Không trích xuất được: ${err.message}`;
        aiStatus.appendChild(errSpan);
        if (thinkLabel) thinkLabel.textContent = "Thất bại";
        if (thinkBody) thinkBody.textContent = "Không trích xuất được: " + err.message;
        closeThinkPanel(3500);
      } finally {
        clearInterval(thinkTimer);
        aiBtn.disabled = false;
        aiBtn.textContent = "Phân tích & Điền tự động";
      }
    });
  }

  // Trích xuất thông tin nhanh trên trang Văn bản mới
  const vbAiBar = document.getElementById("vb-ai-bar");
  const vbAiBtn = document.getElementById("vb-ai-btn");
  const vbAiStatus = document.getElementById("vb-ai-status");
  const vbForm = document.getElementById("vb-form");
  if (vbAiBar && vbAiBtn && vbAiStatus && vbForm) {
    vbAiBtn.addEventListener("click", async () => {
      const fileInp = vbForm.querySelector('input[type="file"][name="file"]');
      if (!fileInp || !fileInp.files || !fileInp.files.length) {
        vbAiStatus.innerHTML = '<span class="error">Hãy chọn tệp ở ô “Tệp đính kèm” trước.</span>';
        if (fileInp) fileInp.focus();
        return;
      }
      const csrf = vbForm.querySelector('input[name="csrfmiddlewaretoken"]');
      const fd = new FormData();
      fd.append("file", fileInp.files[0]);

      vbAiBtn.disabled = true;
      vbAiBtn.textContent = "Đang đọc tệp…";
      vbAiStatus.textContent = "Đang trích xuất thông tin văn bản…";
      try {
        const resp = await fetch(vbAiBar.dataset.extractUrl, {
          method: "POST",
          body: fd,
          headers: csrf ? { "X-CSRFToken": csrf.value } : {},
          credentials: "same-origin",
        });
        const data = await resp.json();
        if (!resp.ok || !data.ok) {
          throw new Error((data && data.error) || `Lỗi máy chủ (${resp.status})`);
        }
        const vb = data.van_ban || {};
        ["so_ky_hieu", "ngay_ban_hanh", "loai", "chieu", "co_quan_ban_hanh", "trich_yeu", "ghi_chu"].forEach((k) => {
          const el = vbForm.querySelector(`[name="${k}"]`);
          if (!el) return;
          const val = vb[k] || "";
          if (el.tagName === "SELECT") {
            const hasOpt = val && Array.from(el.options).some((o) => o.value === String(val));
            if (!hasOpt) return;
          }
          el.value = val;
          if (val) {
            el.classList.add("ai-filled");
            setTimeout(() => el.classList.remove("ai-filled"), 3500);
          }
        });
        vbAiStatus.innerHTML = "";
        const okSpan = document.createElement("span");
        okSpan.className = "ok";
        const methodSuffix = data.nhan_phuong_thuc ? ` · ${data.nhan_phuong_thuc}` : "";
        okSpan.textContent = `Đã điền (${data.engine}${methodSuffix}).` + (data.warning ? ` Lưu ý: ${data.warning}` : "");
        vbAiStatus.appendChild(okSpan);
      } catch (err) {
        vbAiStatus.innerHTML = "";
        const errSpan = document.createElement("span");
        errSpan.className = "error";
        errSpan.textContent = err.message;
        vbAiStatus.appendChild(errSpan);
      } finally {
        vbAiBtn.disabled = false;
        vbAiBtn.textContent = "Trích xuất thông tin (AI)";
      }
    });
  }

  // Trang Quản trị -> Cấu hình AI / LLM & Playground
  const llmForm = document.getElementById("llm-config-form");
  const providerDataEl = document.getElementById("llm-provider-data");
  if (llmForm && providerDataEl) {
    let providers = {};
    try {
      providers = JSON.parse(providerDataEl.textContent || "{}");
    } catch (_) {
      providers = {};
    }
    const selProvider = llmForm.querySelector('[name="nha_cung_cap"]');
    const inpModel = llmForm.querySelector('[name="model"]');
    const inpUrl = llmForm.querySelector('[name="api_url"]');
    const inpKey = llmForm.querySelector('[name="api_key_moi"]');
    const toggleKeyBtn = document.getElementById("toggle-api-key");
    const datalist = document.getElementById("llm-model-suggestions");
    const hintEl = document.getElementById("llm-provider-hint");
    const testBtn = document.getElementById("llm-test-btn");
    const testResult = document.getElementById("llm-test-result");

    function syncProviderUI(code, replaceModel) {
      const info = providers[code];
      if (!info) return;
      document.querySelectorAll("[data-provider-card]").forEach((card) => {
        card.classList.toggle("active", card.dataset.providerCard === code);
      });
      if (datalist) {
        datalist.innerHTML = "";
        (info.models || []).forEach((m) => {
          const opt = document.createElement("option");
          opt.value = m;
          datalist.appendChild(opt);
        });
      }
      if (inpModel && (replaceModel || !inpModel.value.trim())) {
        inpModel.value = info.default_model || "";
      }
      if (inpUrl) {
        inpUrl.placeholder = info.default_url || "Ví dụ: http://localhost:11434/v1/chat/completions";
      }
      if (hintEl) {
        hintEl.textContent = `${info.hint || ""}${info.default_url ? ` (Mặc định: ${info.default_url})` : ""}`;
      }
    }

    if (selProvider) {
      syncProviderUI(selProvider.value, false);
      selProvider.addEventListener("change", () => syncProviderUI(selProvider.value, true));
      document.querySelectorAll("[data-provider-card]").forEach((card) => {
        card.addEventListener("click", () => {
          selProvider.value = card.dataset.providerCard;
          syncProviderUI(selProvider.value, true);
        });
      });
    }

    if (toggleKeyBtn && inpKey) {
      toggleKeyBtn.addEventListener("click", () => {
        const isPwd = inpKey.type === "password";
        inpKey.type = isPwd ? "text" : "password";
        toggleKeyBtn.textContent = isPwd ? "Ẩn" : "Hiện";
      });
    }

    if (testBtn && testResult) {
      testBtn.addEventListener("click", async () => {
        const csrf = llmForm.querySelector('input[name="csrfmiddlewaretoken"]');
        const fd = new FormData(llmForm);
        testBtn.disabled = true;
        testBtn.textContent = "Đang kiểm tra…";
        testResult.className = "small muted";
        testResult.textContent = "Đang gửi yêu cầu kiểm tra kết nối…";
        try {
          const resp = await fetch(testBtn.dataset.testUrl, {
            method: "POST",
            body: fd,
            headers: csrf ? { "X-CSRFToken": csrf.value } : {},
            credentials: "same-origin",
          });
          const data = await resp.json();
          if (data.ok) {
            testResult.className = "small ok";
            testResult.textContent = `Kết nối ${data.provider} (${data.model}) thành công sau ${data.latency_ms} ms.`;
          } else {
            testResult.className = "small error";
            testResult.textContent = `Thất bại (${data.latency_ms || 0} ms): ${data.error || "Không rõ lỗi"}`;
          }
        } catch (err) {
          testResult.className = "small error";
          testResult.textContent = `Lỗi kiểm tra: ${err.message}`;
        } finally {
          testBtn.disabled = false;
          testBtn.textContent = "Kiểm tra kết nối API";
        }
      });
    }

    const pgBox = document.getElementById("llm-playground");
    const pgFile = document.getElementById("pg-file");
    const pgText = document.getElementById("pg-text");
    const pgNote = document.getElementById("pg-note");
    const pgBtn = document.getElementById("pg-run-btn");
    const pgStatus = document.getElementById("pg-status");
    const pgResult = document.getElementById("pg-result");
    const pgMeta = document.getElementById("pg-meta");
    const pgRo6 = document.getElementById("pg-ro6");
    const pgSummary = document.getElementById("pg-summary");
    const pgJson = document.getElementById("pg-json");

    if (pgBox && pgBtn && pgStatus && pgResult) {
      pgBtn.addEventListener("click", async () => {
        const hasFile = pgFile && pgFile.files && pgFile.files.length > 0;
        const txt = pgText ? pgText.value.trim() : "";
        if (!hasFile && !txt) {
          pgStatus.className = "small error";
          pgStatus.textContent = "Chọn tệp hoặc nhập nội dung văn bản thử nghiệm.";
          return;
        }
        const csrf = llmForm.querySelector('input[name="csrfmiddlewaretoken"]');
        const fd = new FormData(llmForm);
        if (hasFile) fd.append("file", pgFile.files[0]);
        if (txt) fd.append("van_ban_tho", txt);
        if (pgNote && pgNote.value.trim()) fd.append("yeu_cau", pgNote.value.trim());

        pgBtn.disabled = true;
        pgBtn.textContent = "Đang chạy…";
        pgStatus.className = "small muted";
        pgStatus.textContent = "Đang chạy Harness phân tích 6 rõ…";
        try {
          const resp = await fetch(pgBox.dataset.testExtractUrl, {
            method: "POST",
            body: fd,
            headers: csrf ? { "X-CSRFToken": csrf.value } : {},
            credentials: "same-origin",
          });
          const data = await resp.json();
          if (!resp.ok || !data.ok) {
            throw new Error((data && data.error) || `Lỗi máy chủ (${resp.status})`);
          }
          const r = data.result || {};
          pgStatus.className = "small ok";
          pgStatus.textContent = `Hoàn tất trong ${r.thoi_gian_giay || 0}s.`;
          pgResult.classList.remove("hidden");

          if (pgMeta) {
            pgMeta.innerHTML = "";
            const badge = document.createElement("span");
            badge.className = "badge tt-dang_th";
            badge.textContent = r.engine || "LLM";
            pgMeta.appendChild(badge);
            if (r.nhan_phuong_thuc) {
              const mBadge = document.createElement("span");
              mBadge.className = "badge";
              mBadge.textContent = r.nhan_phuong_thuc;
              pgMeta.appendChild(mBadge);
            }
            if (r.warning) {
              const w = document.createElement("span");
              w.className = "muted";
              w.textContent = r.warning;
              pgMeta.appendChild(w);
            }
          }
          if (pgRo6 && Array.isArray(r.danh_gia_6_ro)) {
            pgRo6.innerHTML = "";
            r.danh_gia_6_ro.forEach((it) => {
              const span = document.createElement("span");
              span.className = `ro6-pill ${it.dat ? "ok" : "miss"}`;
              span.textContent = `${it.dat ? "✓" : "!"} ${it.nhom}`;
              pgRo6.appendChild(span);
            });
          }
          if (pgSummary) {
            const pt = r.phan_tich || {};
            const hints = r.goi_y_chua_khop || {};
            const hParts = [];
            if (hints.chu_tri) hParts.push(`Chủ trì: ${hints.chu_tri}`);
            if (hints.nguoi_giao) hParts.push(`Người giao: ${hints.nguoi_giao}`);
            if (hints.nguoi_duyet) hParts.push(`Người duyệt: ${hints.nguoi_duyet}`);
            if (Array.isArray(hints.phoi_hop) && hints.phoi_hop.length) hParts.push(`Phối hợp: ${hints.phoi_hop.join(", ")}`);
            const hMsg = hParts.length ? `Chưa có trong danh bạ (${hParts.join(" · ")})` : "";
            pgSummary.textContent = [pt.tom_tat, pt.luu_y ? `Lưu ý: ${pt.luu_y}` : "", hMsg].filter(Boolean).join(" — ");
          }
          if (pgJson) {
            pgJson.textContent = JSON.stringify(
              { van_ban: r.van_ban, nhiem_vu: r.nhiem_vu, moc_tien_do: r.moc_tien_do },
              null,
              2
            );
          }
        } catch (err) {
          pgStatus.className = "small error";
          pgStatus.textContent = err.message;
        } finally {
          pgBtn.disabled = false;
          pgBtn.textContent = "Chạy thử Harness";
        }
      });
    }
  }

  if (!drawer) return;

  function setOpen(id) {
    const u = new URL(location.href);
    if (id) u.searchParams.set("open", id);
    else u.searchParams.delete("open");
    history.replaceState(null, "", u);
  }

  function markRow(id) {
    document.querySelectorAll("tr.selected").forEach((r) => r.classList.remove("selected"));
    if (id) {
      const row = document.querySelector(`tr[data-id="${id}"]`);
      if (row) row.classList.add("selected");
    }
  }

  async function openDrawer(id) {
    if (!/^\d+$/.test(String(id))) return;
    const url = drawer.dataset.urlTemplate.replace("/0/", `/${id}/`);
    body.innerHTML = '<p class="muted pad">Đang tải…</p>';
    drawer.classList.add("open");
    overlay.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    setOpen(id);
    markRow(id);
    try {
      const r = await fetch(url, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
      if (r.status === 404) throw new Error("không tìm thấy hoặc không có quyền xem");
      if (!r.ok) throw new Error("lỗi " + r.status);
      body.innerHTML = await r.text();
      const here = location.pathname + location.search;
      body.querySelectorAll('input[name="next"]').forEach((i) => (i.value = here));
      drawer.scrollTop = 0;
    } catch (err) {
      body.innerHTML = `<div class="pad"><p class="error">Không tải được chi tiết: ${err.message}.</p><button class="btn" data-close>Đóng</button></div>`;
    }
  }

  function closeDrawer() {
    drawer.classList.remove("open");
    overlay.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    setOpen(null);
    markRow(null);
  }

  document.addEventListener("click", (e) => {
    if (e.target.closest("[data-close]")) return closeDrawer();
    const row = e.target.closest("tr[data-id]");
    if (row && !e.target.closest("a,button,input,select,textarea")) openDrawer(row.dataset.id);
  });
  overlay.addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && drawer.classList.contains("open")) closeDrawer();
    if (e.key === "Enter" && e.target.matches("tr[data-id]")) openDrawer(e.target.dataset.id);
  });

  const openId = new URL(location.href).searchParams.get("open");
  if (openId) openDrawer(openId);
})();
