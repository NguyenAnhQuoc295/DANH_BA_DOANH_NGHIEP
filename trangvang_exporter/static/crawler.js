/* ═══════════════════════════════════════════════════════
   IMM BDA — Crawler Đa Nguồn  (JavaScript)
   ═══════════════════════════════════════════════════════ */

/* ── State ── */
const state = {
  sources: [],
  jobs: [],
  logs: [],
  summary: null,
  preview: null,
  estimate: null,
  selectedSourceId: null,
  activeJobId: null,
  jobPollTimer: null,
};

/* ── DOM refs ── */
const $ = (sel) => document.querySelector(sel);
const crStatus = $("#crStatus");
const sourceCount = $("#sourceCount");
const sourceList = $("#sourceList");
const jobList = $("#jobList");
const previewRows = $("#previewRows");
const previewCount = $("#previewCount");
const previewStats = $("#previewStats");
const crawlEstimate = $("#crawlEstimate");
const crawlSourceSelect = $("#crawlSourceSelect");
const startCrawlBtn = $("#startCrawlBtn");
const previewBtn = $("#previewBtn");
const addSourceBtn = $("#addSourceBtn");
const refreshJobsBtn = $("#refreshJobsBtn");
const toastContainer = $("#toastContainer");
const dashSources = $("#dashSources");
const dashSourcesSub = $("#dashSourcesSub");
const dashCompanies = $("#dashCompanies");
const dashCompaniesSub = $("#dashCompaniesSub");

// Modal: Source
const sourceModal = $("#sourceModal");
const sourceModalTitle = $("#sourceModalTitle");
const sourceForm = $("#sourceForm");
const sourceEditId = $("#sourceEditId");
const sourceNameInput = $("#sourceNameInput");
const sourceDomainInput = $("#sourceDomainInput");
const sourceUrlInput = $("#sourceUrlInput");
const sourceAdapterInput = $("#sourceAdapterInput");
const sourceAdapterHint = $("#sourceAdapterHint");
const sourceDelayInput = $("#sourceDelayInput");
const sourceNotesInput = $("#sourceNotesInput");
const sourceEnabledInput = $("#sourceEnabledInput");
const sourceModalClose = $("#sourceModalClose");
const sourceModalCancel = $("#sourceModalCancel");
const sourceSubmitBtn = $("#sourceSubmitBtn");

// Modal: Log
const logModal = $("#logModal");
const logModalTitle = $("#logModalTitle");
const logModalClose = $("#logModalClose");
const logList = $("#logList");

// Review advanced fields
const crawlMaxCategories = $("#crawlMaxCategories");
const crawlMaxCompanies = $("#crawlMaxCompanies");
const crawlStartUrl = $("#crawlStartUrl");
const crawlWorkers = $("#crawlWorkers");

/* ── Utilities ── */
function escapeHtml(v) {
  return String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function hrefFor(v) {
  const t = String(v ?? "").trim();
  if (!t) return "";
  if (/^(https?:\/\/|mailto:)/i.test(t)) return t;
  if (t.includes("@") && !t.includes(" ")) return `mailto:${t}`;
  return `https://${t}`;
}

function fmtNum(v) { return Number(v || 0).toLocaleString("vi-VN"); }
function fmtDate(v) { return String(v || "").replace("T", " "); }

function normalizeDomain(v) {
  return String(v || "")
    .trim()
    .toLowerCase()
    .replace(/^https?:\/\//, "")
    .split("/")[0]
    .replace(/^www\./, "");
}

function detectAdapter(domain, startUrl = "") {
  const sourceDomain = normalizeDomain(domain);
  const startDomain = normalizeDomain(startUrl);
  return sourceDomain === "trangvangvietnam.com" || startDomain === "trangvangvietnam.com"
    ? "trangvang"
    : "smart";
}

function adapterLabel(adapter) {
  const m = { trangvang: "Trang Vàng — cào live", smart: "Smart Adapter — tự động" };
  return m[adapter] || adapter;
}

function adapterBadge(adapter) {
  const cls = (adapter === "trangvang" || adapter === "smart") ? "cr-badge--ok" : "cr-badge--neutral";
  return `<span class="cr-badge ${cls}" style="font-size:11px">${adapterLabel(adapter)}</span>`;
}

function updateAdapterHint() {
  if (!sourceAdapterHint) return;
  const adapter = detectAdapter(sourceDomainInput.value, sourceUrlInput.value);
  sourceAdapterInput.value = adapter;
  if (adapter === "trangvang") {
    sourceAdapterHint.innerHTML = `<span class="cr-badge cr-badge--ok">Trang Vàng — có thể cào live</span>`;
  } else {
    sourceAdapterHint.innerHTML = `<span class="cr-badge cr-badge--ok">Smart Adapter — tự động cào bất kỳ website</span>`;
  }
}

function statusLabel(v) {
  const m = {
    queued: "Chờ",
    running: "Đang chạy",
    cancel_requested: "Đang dừng",
    cancelled: "Đã dừng",
    canceled: "Đã dừng",
    completed: "Hoàn tất",
    failed: "Lỗi",
  };
  return m[v] || v || "—";
}

function statusBadge(v) {
  const cls = {
    queued: "cr-badge--warn",
    running: "cr-badge--warn",
    cancel_requested: "cr-badge--warn",
    cancelled: "cr-badge--neutral",
    canceled: "cr-badge--neutral",
    completed: "cr-badge--ok",
    failed: "cr-badge--error",
  };
  return `<span class="cr-badge ${cls[v] || 'cr-badge--neutral'}">${statusLabel(v)}</span>`;
}

function isActiveJobStatus(status) {
  return ["queued", "running", "cancel_requested"].includes(status);
}

function previewStatusBadge(v) {
  const m = { new: ["Mới", "cr-badge--ok"], updated: ["Cập nhật", "cr-badge--warn"], unchanged: ["Không đổi", "cr-badge--neutral"], sample: ["Mẫu", "cr-badge--ok"] };
  const [label, cls] = m[v] || [v || "?", "cr-badge--neutral"];
  return `<span class="cr-badge ${cls}">${label}</span>`;
}

/* ── Toast ── */
function showToast(message, type = "") {
  const el = document.createElement("div");
  el.className = `cr-toast ${type === "error" ? "is-error" : type === "ok" ? "is-ok" : ""}`;
  el.textContent = message;
  toastContainer.appendChild(el);
  setTimeout(() => el.remove(), 3500);
}

/* ── Status bar ── */
function setStatus(msg, type = "") {
  crStatus.textContent = msg;
  crStatus.className = `cr-status ${type === "warn" ? "is-warn" : type === "error" ? "is-error" : type === "ok" ? "is-ok" : ""}`;
}

/* ── API helpers ── */
async function api(url, options = {}) {
  const opts = { ...options };
  opts.headers = { ...(options.headers || {}) };
  if (opts.body && !opts.headers["Content-Type"]) {
    opts.headers["Content-Type"] = "application/json";
  }
  const res = await fetch(url, opts);
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

/* ═══════════════════════════════════
   DASHBOARD
   ═══════════════════════════════════ */

async function loadDashboard() {
  try {
    state.summary = await api("/api/crawler-summary");
  } catch (e) {
    state.summary = null;
  }
  renderDashboard();
}

function renderDashboard() {
  const s = state.summary || {};
  dashSources.textContent = fmtNum(s.category_total);
  dashSourcesSub.textContent = "tổng ngành";
  dashCompanies.textContent = fmtNum(s.company_total);
  dashCompaniesSub.textContent = "tổng công ty";
}

/* ═══════════════════════════════════
   SOURCES
   ═══════════════════════════════════ */

async function loadSources(silent = false) {
  if (!silent) setStatus("Đang tải nguồn…");
  try {
    const data = await api("/api/sources");
    state.sources = data.sources;
    renderSources();
    updateCrawlSelect();
    if (!silent) setStatus(`${state.sources.length} nguồn`, "ok");
  } catch (e) {
    state.sources = [];
    renderSources();
    setStatus(e.message, "error");
  }
}

function renderSources() {
  sourceCount.textContent = `${state.sources.length} nguồn`;

  if (!state.sources.length) {
    sourceList.innerHTML = `<div class="cr-job-empty">Chưa có nguồn — Bấm <strong>Thêm</strong> để tạo</div>`;
    return;
  }

  sourceList.innerHTML = state.sources.map((s) => {
    const sel = s.id === state.selectedSourceId ? " is-selected" : "";
    const badge = s.enabled
      ? `<span class="cr-badge cr-badge--ok" style="font-size:11px">ON</span>`
      : `<span class="cr-badge cr-badge--neutral" style="font-size:11px">OFF</span>`;
    const lastJob = s.last_job_status ? statusBadge(s.last_job_status) : "";

    return `
      <div class="cr-source-card${sel}" data-source-id="${s.id}">
        <div class="cr-source-top">
          <span class="cr-source-name">${escapeHtml(s.name)}</span>
          ${badge}
        </div>
        <div class="cr-source-meta">
          <span>🌐 ${escapeHtml(s.domain)}</span>
          <span>📂 ${fmtNum(s.category_count)} ngành</span>
          <span>🏢 ${fmtNum(s.company_count)} CT</span>
          ${adapterBadge(s.adapter_key)}
        </div>
        ${lastJob ? `<div style="margin-bottom:8px">${lastJob}</div>` : ""}
        <div class="cr-source-btns">
          <button type="button" class="cr-btn cr-btn--ghost cr-btn--sm" data-edit-source="${s.id}">✏️ Sửa</button>
          <button type="button" class="cr-btn cr-btn--danger cr-btn--sm" data-delete-source="${s.id}">🗑 Xoá</button>
        </div>
      </div>
    `;
  }).join("");
}

function updateCrawlSelect() {
  const current = crawlSourceSelect.value;
  const supported = ["trangvang", "smart"];
  crawlSourceSelect.innerHTML = `<option value="">— Chọn nguồn —</option>` +
    state.sources.filter(s => s.enabled).map(s => {
      const ok = supported.includes(s.adapter_key);
      const suffix = ok ? "" : " - chưa hỗ trợ";
      return `<option value="${s.id}" ${ok ? "" : "disabled"}>${escapeHtml(s.name)} (${escapeHtml(s.domain)}${suffix})</option>`;
    }).join("");
  const currentSource = state.sources.find(s => String(s.id) === current);
  if (currentSource && supported.includes(currentSource.adapter_key)) {
    crawlSourceSelect.value = current;
  } else {
    crawlSourceSelect.value = "";
  }
  syncCrawlButtons();
}

function syncCrawlButtons() {
  const hasSource = !!crawlSourceSelect.value;
  startCrawlBtn.disabled = !hasSource;
  previewBtn.disabled = !hasSource;
}

function clearEstimate() {
  state.estimate = null;
  renderEstimate(null);
}

crawlSourceSelect.addEventListener("change", () => {
  clearEstimate();
  syncCrawlButtons();
});

document.querySelectorAll('input[name="crawlMode"]').forEach((input) => {
  input.addEventListener("change", clearEstimate);
});
[crawlMaxCategories, crawlMaxCompanies, crawlStartUrl, crawlWorkers].forEach((input) => {
  input?.addEventListener("input", clearEstimate);
});

/* ── Source card click → select ── */
sourceList.addEventListener("click", async (e) => {
  // Edit
  const editBtn = e.target.closest("[data-edit-source]");
  if (editBtn) {
    const id = Number(editBtn.dataset.editSource);
    openEditSourceModal(id);
    return;
  }

  // Delete
  const delBtn = e.target.closest("[data-delete-source]");
  if (delBtn) {
    const id = Number(delBtn.dataset.deleteSource);
    const src = state.sources.find(s => s.id === id);
    if (!confirm(`Xoá nguồn "${src?.name || id}"?\nTất cả jobs và dữ liệu liên quan sẽ bị xoá.`)) return;
    try {
      await api(`/api/sources/${id}`, { method: "DELETE" });
      showToast(`Đã xoá nguồn "${src?.name}"`, "ok");
      await loadSources(true);
      await loadJobs(true);
    } catch (err) {
      showToast(err.message, "error");
    }
    return;
  }

  // Select card
  const card = e.target.closest("[data-source-id]");
  if (card) {
    const id = Number(card.dataset.sourceId);
    const src = state.sources.find(s => s.id === id);
    const supported = ["trangvang", "smart"];
    if (src && !supported.includes(src.adapter_key)) {
      state.selectedSourceId = id;
      renderSources();
      crawlSourceSelect.value = "";
      syncCrawlButtons();
      showToast("Nguồn này chưa được hỗ trợ cào tự động.", "error");
      return;
    }
    state.selectedSourceId = id;
    crawlSourceSelect.value = String(id);
    syncCrawlButtons();
    renderSources();
  }
});

/* ── Source Modal ── */
function openAddSourceModal() {
  sourceEditId.value = "";
  sourceModalTitle.textContent = "Thêm Nguồn Mới";
  sourceSubmitBtn.textContent = "Thêm Nguồn";
  sourceForm.reset();
  sourceAdapterInput.value = "auto";
  sourceDelayInput.value = "1.0";
  sourceEnabledInput.checked = true;
  updateAdapterHint();
  sourceModal.classList.add("is-open");
}

function openEditSourceModal(sourceId) {
  const s = state.sources.find(src => src.id === sourceId);
  if (!s) return;
  sourceEditId.value = String(s.id);
  sourceModalTitle.textContent = `Sửa: ${s.name}`;
  sourceSubmitBtn.textContent = "Cập Nhật";
  sourceNameInput.value = s.name;
  sourceDomainInput.value = s.domain;
  sourceUrlInput.value = s.start_url;
  sourceAdapterInput.value = s.adapter_key;
  sourceDelayInput.value = String(s.crawl_delay_seconds);
  sourceNotesInput.value = s.notes;
  sourceEnabledInput.checked = s.enabled;
  updateAdapterHint();
  sourceModal.classList.add("is-open");
}

function closeSourceModal() { sourceModal.classList.remove("is-open"); }

addSourceBtn.addEventListener("click", openAddSourceModal);
sourceModalClose.addEventListener("click", closeSourceModal);
sourceModalCancel.addEventListener("click", closeSourceModal);

sourceModal.addEventListener("click", (e) => {
  if (e.target === sourceModal) closeSourceModal();
});

sourceDomainInput.addEventListener("input", updateAdapterHint);
sourceUrlInput.addEventListener("input", updateAdapterHint);

sourceForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const isEdit = !!sourceEditId.value;
  const payload = {
    name: sourceNameInput.value.trim(),
    domain: sourceDomainInput.value.trim(),
    start_url: sourceUrlInput.value.trim(),
    adapter_key: detectAdapter(sourceDomainInput.value, sourceUrlInput.value),
    enabled: sourceEnabledInput.checked,
    crawl_delay_seconds: parseFloat(sourceDelayInput.value) || 1.0,
    config: {},
    notes: sourceNotesInput.value.trim(),
  };

  if (!payload.name || !payload.domain) {
    showToast("Tên và domain không được để trống", "error");
    return;
  }

  if (payload.adapter_key === "smart" && !payload.start_url) {
    showToast("Nguồn tự động (Smart Adapter) bắt buộc phải có URL bắt đầu", "error");
    return;
  }

  try {
    let savedSource = null;
    if (isEdit) {
      savedSource = await api(`/api/sources/${sourceEditId.value}`, { method: "PUT", body: JSON.stringify(payload) });
    } else {
      savedSource = await api("/api/sources", { method: "POST", body: JSON.stringify(payload) });
    }
    const supported = ["trangvang", "smart"];
    if (savedSource && supported.includes(savedSource.adapter_key)) {
      showToast(isEdit ? "Đã cập nhật nguồn — có thể cào ngay" : "Đã thêm nguồn — có thể cào ngay", "ok");
    } else {
      showToast("Đã lưu nguồn.", "");
    }
    closeSourceModal();
    await loadSources(true);
  } catch (err) {
    showToast(err.message, "error");
  }
});

/* ═══════════════════════════════════
   JOBS
   ═══════════════════════════════════ */

async function loadJobs(silent = false) {
  try {
    const data = await api("/api/crawl-jobs?limit=30");
    state.jobs = data.jobs;
    renderJobs();
    await loadDashboard();
    if (!silent) setStatus(`${state.jobs.length} jobs`, "ok");
  } catch (e) {
    state.jobs = [];
    renderJobs();
    await loadDashboard();
    if (!silent) setStatus(e.message, "error");
  }
}

function renderJobs() {
  if (!state.jobs.length) {
    jobList.innerHTML = `<div class="cr-job-empty">Chưa có job nào</div>`;
    return;
  }

  jobList.innerHTML = state.jobs.map((j) => {
    const pct = j.total_companies > 0 ? Math.round((j.processed_companies / j.total_companies) * 100) : 0;
    const isActive = isActiveJobStatus(j.status);
    const canCancel = j.status === "running" || j.status === "queued";
    const progressHtml = j.total_companies > 0 ? `
      <div class="cr-progress">
        <div class="cr-progress-bar ${isActive ? "is-active" : ""}" style="width: ${pct}%"></div>
      </div>
    ` : "";

    return `
      <div class="cr-job-card" data-job-card="${j.id}">
        <div class="cr-job-top">
          <span class="cr-job-title">#${j.id} ${escapeHtml(j.source_name)}</span>
          ${statusBadge(j.status)}
        </div>
        <div class="cr-job-meta">
          <span>📝 ${escapeHtml(j.mode)}</span>
          <span>📊 ${escapeHtml(j.phase)}</span>
          ${j.total_companies > 0 ? `<span>🏢 ${fmtNum(j.processed_companies)}/${fmtNum(j.total_companies)}</span>` : ""}
          <span>🆕 ${fmtNum(j.new_count)}</span>
          <span>🔄 ${fmtNum(j.updated_count)}</span>
          ${j.error_count > 0 ? `<span>❌ ${fmtNum(j.error_count)}</span>` : ""}
          <span>🕐 ${fmtDate(j.updated_at)}</span>
        </div>
        ${progressHtml}
        ${j.error_message ? `<div class="cr-job-error">${escapeHtml(j.error_message)}</div>` : ""}
        <div class="cr-job-actions">
          ${canCancel ? `<button type="button" class="cr-btn cr-btn--danger cr-btn--sm" data-cancel-job="${j.id}">Dừng</button>` : ""}
          <button type="button" class="cr-btn cr-btn--ghost cr-btn--sm" data-view-log="${j.id}">📋 Log</button>
        </div>
      </div>
    `;
  }).join("");
}

/* ── Job polling ── */
function scheduleJobPoll() {
  clearTimeout(state.jobPollTimer);
  const hasActive = state.jobs.some(j => isActiveJobStatus(j.status));
  if (!hasActive) return;

  state.jobPollTimer = setTimeout(async () => {
    await loadJobs(true);
    await loadSources(true);
    scheduleJobPoll();
  }, 2500);
}

/* ── Job log modal ── */
jobList.addEventListener("click", async (e) => {
  const cancelBtn = e.target.closest("[data-cancel-job]");
  if (cancelBtn) {
    const jobId = Number(cancelBtn.dataset.cancelJob);
    if (!confirm(`Dừng job #${jobId}?`)) return;
    cancelBtn.disabled = true;
    try {
      await api(`/api/crawl-jobs/${jobId}/cancel`, { method: "POST" });
      showToast(`Đã gửi yêu cầu dừng job #${jobId}`, "ok");
      setStatus(`Đang dừng job #${jobId}`, "warn");
      await loadJobs(true);
      scheduleJobPoll();
    } catch (err) {
      showToast(err.message, "error");
      setStatus(err.message, "error");
      cancelBtn.disabled = false;
    }
    return;
  }

  const logBtn = e.target.closest("[data-view-log]");
  if (!logBtn) return;
  const jobId = Number(logBtn.dataset.viewLog);
  await openLogModal(jobId);
});

async function openLogModal(jobId) {
  logModalTitle.textContent = `Log Job #${jobId}`;
  logList.innerHTML = `<div class="cr-log-empty"><span class="cr-spinner"></span> Đang tải…</div>`;
  logModal.classList.add("is-open");

  try {
    const data = await api(`/api/crawl-jobs/${jobId}/logs`);
    state.logs = data.logs;
    renderLogs();
  } catch (err) {
    logList.innerHTML = `<div class="cr-log-empty" style="color:#fca5a5">${escapeHtml(err.message)}</div>`;
  }
}

function renderLogs() {
  if (!state.logs.length) {
    logList.innerHTML = `<div class="cr-log-empty">Chưa có log</div>`;
    return;
  }

  logList.innerHTML = state.logs.map(l => `
    <div class="cr-log-row ${l.level === "error" ? "is-error" : ""}">
      <span class="cr-log-time">${fmtDate(l.created_at)}</span>
      <span class="cr-badge ${l.level === "error" ? "cr-badge--error" : "cr-badge--neutral"}" style="font-size:11px">${escapeHtml(l.phase || l.level)}</span>
      <span>${escapeHtml(l.message)}</span>
    </div>
  `).join("");
}

logModalClose.addEventListener("click", () => logModal.classList.remove("is-open"));
logModal.addEventListener("click", (e) => {
  if (e.target === logModal) logModal.classList.remove("is-open");
});

refreshJobsBtn.addEventListener("click", async () => {
  await loadJobs();
  await loadDashboard();
  scheduleJobPoll();
});

/* ═══════════════════════════════════
   CRAWL ACTIONS
   ═══════════════════════════════════ */

function getCrawlMode() {
  const radios = document.querySelectorAll('input[name="crawlMode"]');
  for (const r of radios) {
    if (r.checked) return r.value;
  }
  return "live";
}

function buildCrawlParams() {
  const params = new URLSearchParams();
  const mode = getCrawlMode();
  params.set("mode", mode);
  const workers = parseInt(crawlWorkers.value);
  const maxCat = parseInt(crawlMaxCategories.value);
  const maxCompanies = parseInt(crawlMaxCompanies.value);
  const startUrl = crawlStartUrl.value.trim();
  if (Number.isFinite(workers) && workers > 0) params.set("workers", String(workers));
  if (Number.isFinite(maxCat) && maxCat > 0) params.set("max_categories", String(maxCat));
  if (Number.isFinite(maxCompanies) && maxCompanies > 0) params.set("max_companies", String(maxCompanies));
  if (startUrl) params.set("start_url", startUrl);
  return params;
}

function reviewCompanyLimit() {
  const value = parseInt(crawlMaxCompanies.value) || 10;
  return Math.max(1, Math.min(value, 1000));
}

function renderEstimate(estimate) {
  if (!crawlEstimate) return;
  if (!estimate) {
    crawlEstimate.hidden = true;
    crawlEstimate.innerHTML = "";
    return;
  }
  crawlEstimate.hidden = false;
  const notes = (estimate.notes || []).map(note => `<li>${escapeHtml(note)}</li>`).join("");
  crawlEstimate.innerHTML = `
    <div class="cr-estimate-grid">
      <span><strong>${fmtNum(estimate.company_total)}</strong> công ty</span>
      <span><strong>${fmtNum(estimate.category_total)}</strong> ngành</span>
      <span><strong>${fmtNum(estimate.listing_page_total)}</strong> trang danh sách</span>
      <span><strong>${escapeHtml(estimate.estimated_duration)}</strong></span>
      <span><strong>${fmtNum(estimate.workers)}</strong> luồng</span>
      <span>tin cậy: <strong>${escapeHtml(estimate.confidence)}</strong></span>
    </div>
    ${notes ? `<ul class="cr-estimate-notes">${notes}</ul>` : ""}
  `;
}

function estimateConfirmMessage(estimate) {
  return [
    `Ước lượng nguồn "${estimate.source_name}":`,
    `${fmtNum(estimate.company_total)} công ty từ ${fmtNum(estimate.category_total)} ngành.`,
    `Khoảng thời gian: ${estimate.estimated_duration}.`,
    `Độ tin cậy: ${estimate.confidence}.`,
    "",
    "Bắt đầu cào bây giờ?",
  ].join("\n");
}

/* ── Start Crawl ── */
startCrawlBtn.addEventListener("click", async () => {
  const sourceId = crawlSourceSelect.value;
  if (!sourceId) return;

  const src = state.sources.find(s => s.id === Number(sourceId));
  if (src && src.adapter_key === "smart" && !src.start_url) {
    showToast("Nguồn tự động (Smart Adapter) cần có URL bắt đầu để cào dữ liệu.", "error");
    setStatus("Thiếu URL bắt đầu", "error");
    return;
  }

  startCrawlBtn.disabled = true;
  setStatus("Đang ước lượng dữ liệu cần cào…", "warn");

  try {
    const params = buildCrawlParams();
    const estimate = await api(`/api/sources/${sourceId}/estimate?${params}`);
    state.estimate = estimate;
    renderEstimate(estimate);
    if (!confirm(estimateConfirmMessage(estimate))) {
      setStatus("Đã huỷ bắt đầu cào", "warn");
      return;
    }

    setStatus("Đang tạo job cào dữ liệu…", "warn");
    const job = await api(`/api/sources/${sourceId}/crawl?${params}`, { method: "POST" });
    state.activeJobId = job.id;
    showToast(`Đã tạo job #${job.id} — đang cào dữ liệu`, "ok");
    setStatus(`Job #${job.id} đang chạy`, "ok");
    await loadJobs(true);
    scheduleJobPoll();
  } catch (err) {
    showToast(err.message, "error");
    setStatus(err.message, "error");
  } finally {
    startCrawlBtn.disabled = false;
  }
});

/* ── Preview ── */
previewBtn.addEventListener("click", async () => {
  const sourceId = crawlSourceSelect.value;
  if (!sourceId) return;

  const src = state.sources.find(s => s.id === Number(sourceId));
  const startUrl = crawlStartUrl.value.trim();
  if (src && src.adapter_key === "smart" && !startUrl && !src.start_url) {
    showToast("Nguồn tự động (Smart Adapter) cần có URL bắt đầu để xem trước.", "error");
    setStatus("Thiếu URL bắt đầu", "error");
    return;
  }

  previewBtn.disabled = true;
  state.preview = null;
  renderPreview();
  const limit = reviewCompanyLimit();
  setStatus(`Đang review ${limit} công ty từ web thật…`, "warn");

  try {
    const mode = getCrawlMode();
    const live = mode === "live";
    const workers = parseInt(crawlWorkers.value) || 0;
    const maxCat = parseInt(crawlMaxCategories.value) || 0;
    const startUrl = crawlStartUrl.value.trim();

    let url = `/api/sources/${sourceId}/preview?limit=${limit}`;
    if (live) url += "&live=true";
    if (workers > 0) url += `&workers=${workers}`;
    if (maxCat > 0) url += `&max_categories=${maxCat}`;
    if (startUrl) url += `&start_url=${encodeURIComponent(startUrl)}`;

    const data = await api(url);
    state.preview = data;
    renderPreview();
    showToast(`Review ${data.rows.length} công ty xong`, "ok");
    setStatus(`Review xong: ${data.rows.length} công ty`, "ok");
  } catch (err) {
    state.preview = null;
    renderPreview();
    showToast(err.message, "error");
    setStatus(err.message, "error");
  } finally {
    previewBtn.disabled = false;
  }
});



/* ═══════════════════════════════════
   PREVIEW / RESULTS TABLE
   ═══════════════════════════════════ */

function renderPreview() {
  const p = state.preview;

  if (!p) {
    previewCount.textContent = "0 công ty";
    previewStats.innerHTML = "";
    previewRows.innerHTML = `<tr><td colspan="9" class="cr-empty">Chưa có dữ liệu — Chọn nguồn và bấm Review hoặc Cào</td></tr>`;
    return;
  }

  previewCount.textContent = `${fmtNum(p.rows.length)} / ${fmtNum(p.company_total)} công ty`;

  previewStats.innerHTML = [
    p.smart ? `<span class="cr-stat-chip">Smart Adapter thử nghiệm</span>` : "",
    p.live ? `<span class="cr-stat-chip">🔴 Live ${fmtNum(p.workers)} luồng</span>` : "",
    `<span class="cr-stat-chip">📂 ${fmtNum(p.category_total)} ngành</span>`,
    `<span class="cr-stat-chip">📋 ${fmtNum(p.listing_url_total)} URL danh sách</span>`,
    `<span class="cr-stat-chip">🏢 ${fmtNum(p.company_total)} công ty</span>`,
    `<span class="cr-stat-chip">🆕 ${fmtNum(p.new_count)} mới</span>`,
    `<span class="cr-stat-chip">📌 ${fmtNum(p.tracked_count)} đã có</span>`,
    p.missing_count > 0 ? `<span class="cr-stat-chip">⚠️ ${fmtNum(p.missing_count)} mất</span>` : "",
    p.errors?.length ? `<span class="cr-stat-chip">⚠️ ${fmtNum(p.errors.length)} lỗi</span>` : "",
  ].filter(Boolean).join("");

  if (!p.rows.length) {
    previewRows.innerHTML = `<tr><td colspan="9" class="cr-empty">Không tìm thấy công ty nào</td></tr>`;
    return;
  }

  previewRows.innerHTML = p.rows.map(r => {
    const website = r.website
      ? `<a href="${escapeHtml(hrefFor(r.website))}" target="_blank" rel="noreferrer">${escapeHtml(r.website)}</a>`
      : "";
    const link = r.link
      ? `<a href="${escapeHtml(hrefFor(r.link))}" target="_blank" rel="noreferrer">${escapeHtml(r.link)}</a>`
      : "";
    return `
      <tr>
        <td>${r.stt}</td>
        <td>${previewStatusBadge(r.status)}</td>
        <td>${escapeHtml(r.name)}</td>
        <td>${escapeHtml(r.address)}</td>
        <td>${escapeHtml(r.phone)}</td>
        <td>${escapeHtml(r.email)}</td>
        <td>${website}</td>
        <td>${escapeHtml(r.categories)}</td>
        <td>${link}</td>
      </tr>
    `;
  }).join("");
}

/* ═══════════════════════════════════
   INIT
   ═══════════════════════════════════ */

(async function init() {
  renderPreview();
  renderEstimate(null);
  await Promise.all([loadDashboard(), loadSources(true), loadJobs(true)]);
  scheduleJobPoll();
  setStatus("Sẵn sàng", "ok");
})();
