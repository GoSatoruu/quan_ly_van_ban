(function () {
  "use strict";
  const drawer = document.getElementById("drawer");
  const overlay = document.getElementById("overlay");
  const body = document.getElementById("drawer-body");

  // Tự ẩn thông báo thành công
  document.querySelectorAll(".msg-success, .msg-info").forEach((m) => setTimeout(() => m.remove(), 4000));

  // Xác nhận trước khi gửi
  document.addEventListener("submit", (e) => {
    const msg = (e.submitter && e.submitter.dataset.confirm) || e.target.dataset.confirm;
    if (msg && !window.confirm(msg)) e.preventDefault();
  });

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

  // Chọn văn bản đã có → ẩn phần tải văn bản mới
  document.addEventListener("change", (e) => {
    const s = e.target.closest("select[data-switch]");
    if (!s) return;
    const box = document.querySelector(s.dataset.switch);
    if (box) box.classList.toggle("hidden", !!s.value);
  });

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

  // Tạo nhanh nhiệm vụ từ 1 văn bản chỉ đạo bằng Hermes / LLM
  const aiCard = document.getElementById("ai-import-card");
  const aiFile = document.getElementById("ai-doc-file");
  const aiNote = document.getElementById("ai-doc-note");
  const aiBtn = document.getElementById("ai-extract-btn");
  const aiStatus = document.getElementById("ai-extract-status");
  const nvForm = document.getElementById("nv-form");

  if (aiCard && aiFile && aiBtn && aiStatus && nvForm) {
    function markFilled(el) {
      if (!el) return;
      el.classList.add("ai-filled");
      setTimeout(() => el.classList.remove("ai-filled"), 3500);
    }

    function setFieldVal(name, val) {
      if (val === null || val === undefined || val === "") return;
      const el = nvForm.querySelector(`[name="${name}"]`);
      if (!el) return;
      el.value = String(val);
      markFilled(el);
    }

    function fillDauRa(items) {
      if (!Array.isArray(items) || !items.length) return;
      const tbody = nvForm.querySelector("table.formset tbody");
      const totalInput = nvForm.querySelector('input[name="dau_ra-TOTAL_FORMS"]');
      if (!tbody || !totalInput) return;

      while (tbody.querySelectorAll("tr").length < items.length) {
        const idx = tbody.querySelectorAll("tr").length;
        const tpl = tbody.querySelector("tr");
        if (!tpl) break;
        const clone = tpl.cloneNode(true);
        clone.querySelectorAll("input, select, textarea").forEach((inp) => {
          if (inp.name) inp.name = inp.name.replace(/-\d+-/, `-${idx}-`);
          if (inp.id) inp.id = inp.id.replace(/-\d+-/, `-${idx}-`);
          if (inp.type === "checkbox") inp.checked = false;
          else inp.value = "";
        });
        tbody.appendChild(clone);
      }
      totalInput.value = String(tbody.querySelectorAll("tr").length);

      items.forEach((item, idx) => {
        setFieldVal(`dau_ra-${idx}-loai_van_ban`, item.loai_van_ban || "BC");
        setFieldVal(`dau_ra-${idx}-mo_ta`, item.mo_ta || "");
        setFieldVal(`dau_ra-${idx}-tieu_chi`, item.tieu_chi || "");
      });
    }

    aiBtn.addEventListener("click", async () => {
      if (!aiFile.files || !aiFile.files.length) {
        aiStatus.innerHTML = '<span class="error">Vui lòng chọn tệp văn bản chỉ đạo trước.</span>';
        aiFile.focus();
        return;
      }

      const csrf = nvForm.querySelector('input[name="csrfmiddlewaretoken"]');
      const fd = new FormData();
      fd.append("file", aiFile.files[0]);
      if (aiNote && aiNote.value.trim()) fd.append("yeu_cau", aiNote.value.trim());

      aiBtn.disabled = true;
      aiBtn.textContent = "Đang phân tích…";
      aiStatus.textContent = "Đang tải văn bản và gọi Hermes/LLM trích xuất thông tin 6 rõ…";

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

        // Gắn văn bản vừa lưu vào danh sách Văn bản đầu vào và tự động chọn
        const dauVaoSel = nvForm.querySelector('select[name="dau_vao"]');
        if (dauVaoSel && data.van_ban) {
          let opt = dauVaoSel.querySelector(`option[value="${data.van_ban.id}"]`);
          if (!opt) {
            opt = document.createElement("option");
            opt.value = String(data.van_ban.id);
            opt.textContent = data.van_ban.label;
            dauVaoSel.prepend(opt);
          }
          opt.selected = true;
          markFilled(dauVaoSel);
        }

        const nv = data.nhiem_vu || {};
        setFieldVal("tieu_de", nv.tieu_de);
        setFieldVal("noi_dung", nv.noi_dung);
        setFieldVal("pham_vi", nv.pham_vi);
        setFieldVal("nguon_giao_viec", nv.nguon_giao_viec);
        setFieldVal("chu_tri", nv.chu_tri_id);
        setFieldVal("don_vi", nv.don_vi);
        setFieldVal("han_hoan_thanh", nv.han_hoan_thanh);
        setFieldVal("uu_tien", nv.uu_tien);
        setFieldVal("nguoi_giao", nv.nguoi_giao_id);
        setFieldVal("nguoi_duyet", nv.nguoi_duyet_id);
        setFieldVal("quyen_quyet_dinh", nv.quyen_quyet_dinh);

        const phSel = nvForm.querySelector('select[name="phoi_hop"]');
        if (phSel && Array.isArray(nv.phoi_hop_ids) && nv.phoi_hop_ids.length) {
          const wanted = new Set(nv.phoi_hop_ids.map(String));
          Array.from(phSel.options).forEach((o) => {
            o.selected = wanted.has(o.value);
          });
          markFilled(phSel);
        }

        fillDauRa(nv.dau_ra);

        aiStatus.innerHTML = "";
        const okSpan = document.createElement("span");
        okSpan.className = "ok";
        okSpan.textContent = `Đã lưu văn bản và điền sẵn (${data.engine}).`;
        aiStatus.appendChild(okSpan);

        if (data.van_ban && data.van_ban.preview_url) {
          const pvBtn = document.createElement("button");
          pvBtn.type = "button";
          pvBtn.className = "doc-chip doc-chip-in";
          pvBtn.textContent = `📄 Xem trước ${data.van_ban.ten_ngan}`;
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
      } catch (err) {
        aiStatus.innerHTML = "";
        const errSpan = document.createElement("span");
        errSpan.className = "error";
        errSpan.textContent = `Không trích xuất được: ${err.message}`;
        aiStatus.appendChild(errSpan);
      } finally {
        aiBtn.disabled = false;
        aiBtn.textContent = "Phân tích & Điền tự động";
      }
    });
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
