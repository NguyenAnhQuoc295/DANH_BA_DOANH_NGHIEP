const state = {
  categories: [],
  selectedIds: new Set(),
  rows: [],
  total: 0,
  loading: false,
};

const queryInput = document.querySelector("#queryInput");
const searchForm = document.querySelector("#searchForm");
const categoryList = document.querySelector("#categoryList");
const companyRows = document.querySelector("#companyRows");
const categorySummary = document.querySelector("#categorySummary");
const resultSummary = document.querySelector("#resultSummary");
const statusText = document.querySelector("#statusText");
const exportButton = document.querySelector("#exportButton");
const exportContactsButton = document.querySelector("#exportContactsButton");
const selectAllButton = document.querySelector("#selectAllButton");
const clearAllButton = document.querySelector("#clearAllButton");

function setStatus(message, isWarning = false) {
  statusText.textContent = message;
  statusText.classList.toggle("warn", isWarning);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function hrefFor(value) {
  const text = String(value ?? "").trim();
  if (!text) return "";
  if (/^(https?:\/\/|mailto:)/i.test(text)) return text;
  if (text.includes("@") && !text.includes(" ")) return `mailto:${text}`;
  return `https://${text}`;
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString("vi-VN");
}

function debounce(callback, delay) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => callback(...args), delay);
  };
}

function selectedIdList() {
  return Array.from(state.selectedIds).sort((left, right) => left - right);
}

function allCategoryIds() {
  return state.categories.flatMap((category) => category.ids);
}

function renderCategories() {
  const selectedCount = state.categories.filter((category) =>
    category.ids.some((id) => state.selectedIds.has(id)),
  ).length;
  categorySummary.textContent = `${selectedCount}/${state.categories.length} ngành`;

  if (!state.categories.length) {
    categoryList.innerHTML = '<div class="empty">Không có ngành phù hợp</div>';
    return;
  }

  categoryList.innerHTML = state.categories
    .map((category, index) => {
      const checked = category.ids.every((id) => state.selectedIds.has(id)) ? "checked" : "";
      return `
        <label class="category-item">
          <input type="checkbox" data-index="${index}" ${checked} />
          <span class="category-name">${escapeHtml(category.name)}</span>
          <span class="category-count">${formatNumber(category.company_count)}</span>
        </label>
      `;
    })
    .join("");
}

function renderCompanies() {
  resultSummary.textContent = `${formatNumber(state.rows.length)}/${formatNumber(state.total)} công ty`;
  exportButton.disabled = !state.total || state.loading;

  if (!state.rows.length) {
    companyRows.innerHTML = '<tr><td colspan="8" class="empty">Không có công ty đủ điều kiện</td></tr>';
    return;
  }

  companyRows.innerHTML = state.rows
    .map((row) => {
      const website = row.website
        ? `<a href="${escapeHtml(hrefFor(row.website))}" target="_blank" rel="noreferrer">${escapeHtml(row.website)}</a>`
        : "";
      const link = row.link
        ? `<a href="${escapeHtml(hrefFor(row.link))}" target="_blank" rel="noreferrer">${escapeHtml(row.link)}</a>`
        : "";
      return `
        <tr>
          <td>${row.stt}</td>
          <td>${escapeHtml(row.name)}</td>
          <td>${escapeHtml(row.address)}</td>
          <td>${escapeHtml(row.phone)}</td>
          <td>${escapeHtml(row.email)}</td>
          <td>${website}</td>
          <td>${escapeHtml(row.category)}</td>
          <td>${link}</td>
        </tr>
      `;
    })
    .join("");
}

async function fetchJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(error.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

async function loadCompanies() {
  const ids = selectedIdList();
  if (!ids.length) {
    state.rows = [];
    state.total = 0;
    renderCompanies();
    setStatus("Chưa chọn ngành", true);
    return;
  }

  state.loading = true;
  renderCompanies();
  setStatus("Đang tải preview");

  try {
    const query = queryInput.value.trim();
    const data = await fetchJson(
      `/api/companies?category_ids=${ids.join(",")}&q=${encodeURIComponent(query)}&limit=1000`,
    );
    state.rows = data.rows;
    state.total = data.total;
    renderCompanies();
    setStatus(`Đã tải ${formatNumber(data.rows.length)}/${formatNumber(data.total)} công ty`);
  } catch (error) {
    state.rows = [];
    state.total = 0;
    renderCompanies();
    setStatus(error.message, true);
  } finally {
    state.loading = false;
    renderCompanies();
  }
}

async function searchCategories() {
  const query = queryInput.value.trim();
  if (!query) {
    state.categories = [];
    state.selectedIds = new Set();
    state.rows = [];
    state.total = 0;
    renderCategories();
    renderCompanies();
    setStatus("Nhập từ khóa ngành", true);
    return;
  }

  state.loading = true;
  setStatus("Đang tìm ngành");

  try {
    const data = await fetchJson(`/api/categories?q=${encodeURIComponent(query)}`);
    state.categories = data.categories;
    state.selectedIds = new Set(allCategoryIds());
    renderCategories();
    await loadCompanies();
  } catch (error) {
    state.categories = [];
    state.selectedIds = new Set();
    renderCategories();
    state.rows = [];
    state.total = 0;
    renderCompanies();
    setStatus(error.message, true);
  } finally {
    state.loading = false;
  }
}

const debouncedSearch = debounce(searchCategories, 350);

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  searchCategories();
});

queryInput.addEventListener("input", debouncedSearch);

categoryList.addEventListener("change", async (event) => {
  const checkbox = event.target.closest("input[type='checkbox']");
  if (!checkbox) return;

  const category = state.categories[Number(checkbox.dataset.index)];
  for (const id of category.ids) {
    if (checkbox.checked) {
      state.selectedIds.add(id);
    } else {
      state.selectedIds.delete(id);
    }
  }
  renderCategories();
  await loadCompanies();
});

selectAllButton.addEventListener("click", async () => {
  state.selectedIds = new Set(allCategoryIds());
  renderCategories();
  await loadCompanies();
});

clearAllButton.addEventListener("click", async () => {
  state.selectedIds = new Set();
  renderCategories();
  await loadCompanies();
});

exportButton.addEventListener("click", () => {
  const ids = selectedIdList();
  if (!ids.length) return;

  const query = queryInput.value.trim();
  const url = `/api/export?category_ids=${ids.join(",")}&q=${encodeURIComponent(query)}`;
  setStatus("Đang tạo Excel");
  window.location.href = url;
});

exportContactsButton.addEventListener("click", () => {
  setStatus("Đang tạo Excel Phone/Email");
  window.location.href = "/api/export/contacts";
});

searchCategories();
