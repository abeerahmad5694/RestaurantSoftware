import { GlobalSearchModal } from "/static/mysearch/js/global_search_modal.js";

const BOOT = window.BARCODE_BOOT || {};
const LOCAL_TPL_KEY = "barcode_studio_templates_v1";

// Pure-JS Code 128B/C SVG fallback matching services/code128.py for 100% offline use
const C128_PATTERNS = [
  [2,1,2,2,2,2],[2,2,2,1,2,2],[2,2,2,2,2,1],[1,2,1,2,2,3],[1,2,1,3,2,2],
  [1,3,1,2,2,2],[1,2,2,2,1,3],[1,2,2,3,1,2],[1,3,2,2,1,2],[2,2,1,2,1,3],
  [2,2,1,3,1,2],[2,3,1,2,1,2],[1,1,2,2,3,2],[1,2,2,1,3,2],[1,2,2,2,3,1],
  [1,1,3,2,2,2],[1,2,3,1,2,2],[1,2,3,2,2,1],[2,2,3,2,1,1],[2,2,1,1,3,2],
  [2,2,1,2,3,1],[2,1,3,2,1,2],[2,2,3,1,1,2],[3,1,2,1,3,1],[3,1,1,2,2,2],
  [3,2,1,1,2,2],[3,2,1,2,2,1],[3,1,2,2,1,2],[3,2,2,1,1,2],[3,2,2,2,1,1],
  [2,1,2,1,2,3],[2,1,2,3,2,1],[2,3,2,1,2,1],[1,1,1,3,2,3],[1,3,1,1,2,3],
  [1,3,1,3,2,1],[1,1,2,3,1,3],[1,3,2,1,1,3],[1,3,2,3,1,1],[2,1,1,3,1,3],
  [2,3,1,1,1,3],[2,3,1,3,1,1],[1,1,2,1,3,3],[1,1,2,3,3,1],[1,3,2,1,3,1],
  [1,1,3,1,2,3],[1,1,3,3,2,1],[1,3,3,1,2,1],[3,1,3,1,2,1],[2,1,1,3,3,1],
  [2,3,1,1,3,1],[2,1,3,1,1,3],[2,1,3,3,1,1],[2,1,3,1,3,1],[3,1,1,1,2,3],
  [3,1,1,3,2,1],[3,3,1,1,2,1],[3,1,2,1,1,3],[3,1,2,3,1,1],[3,3,2,1,1,1],
  [3,1,4,1,1,1],[2,2,1,4,1,1],[4,3,1,1,1,1],[1,1,1,2,2,4],[1,1,1,4,2,2],
  [1,2,1,1,2,4],[1,2,1,4,2,1],[1,4,1,1,2,2],[1,4,1,2,2,1],[1,1,2,2,1,4],
  [1,1,2,4,1,2],[1,2,2,1,1,4],[1,2,2,4,1,1],[1,4,2,1,1,2],[1,4,2,2,1,1],
  [2,4,1,2,1,1],[2,2,1,1,1,4],[4,1,3,1,1,1],[2,4,1,1,1,2],[1,3,4,1,1,1],
  [1,1,1,2,4,2],[1,2,1,1,4,2],[1,2,1,2,4,1],[1,1,4,2,1,2],[1,2,4,1,1,2],
  [1,2,4,2,1,1],[4,1,1,2,1,2],[4,2,1,1,1,2],[4,2,1,2,1,1],[2,1,2,1,4,1],
  [2,1,4,1,2,1],[4,1,2,1,2,1],[1,1,1,1,4,3],[1,1,1,3,4,1],[1,3,1,1,4,1],
  [1,1,4,1,1,3],[1,1,4,3,1,1],[4,1,1,1,1,3],[4,1,1,3,1,1],[1,1,3,1,4,1],
  [1,1,4,1,3,1],[3,1,1,1,4,1],[4,1,1,1,3,1],[2,1,1,4,1,2],[2,1,1,2,1,4],
  [2,1,1,2,3,2],[2,3,3,1,1,1,2],
];

function code128Svg(value, height = 40, quietZone = 6) {
  const clean = String(value ?? "0").trim().replace(/[^\x20-\x7e]/g, " ") || "0";
  const codes = [];
  if (/^\d{4,}$/.test(clean) && clean.length % 2 === 0) {
    codes.push(105);
    for (let i = 0; i < clean.length; i += 2) codes.push(parseInt(clean.slice(i, i + 2), 10));
  } else {
    codes.push(104);
    for (let i = 0; i < clean.length; i++) codes.push(clean.charCodeAt(i) - 32);
  }
  let sum = codes[0];
  for (let i = 1; i < codes.length; i++) sum += i * codes[i];
  codes.push(sum % 103, 106);

  let x = quietZone;
  let path = "";
  for (const c of codes) {
    const pat = C128_PATTERNS[c];
    for (let i = 0; i < pat.length; i++) {
      if (i % 2 === 0) path += `M${x} 0h${pat[i]}v${height}h-${pat[i]}z`;
      x += pat[i];
    }
  }
  const w = x + quietZone;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${height}" preserveAspectRatio="none" class="bc-svg"><path d="${path}" fill="#000"/></svg>`;
}

function generateStructured13(invId, qty = 1) {
  const rand2 = String(Math.floor(Math.random() * 100)).padStart(2, "0");
  const id5 = String(Math.abs(parseInt(invId, 10) || 0)).slice(-5).padStart(5, "0");
  const q = Math.abs(Number(qty) || 0);
  let intPart = Math.floor(q);
  let decPart = Math.round((q - intPart) * 1000);
  if (decPart >= 1000) {
    intPart += 1;
    decPart = 0;
  }
  const qty5 = `${String(intPart).slice(-2).padStart(2, "0")}${String(decPart).padStart(3, "0")}`;
  const rand1 = String(Math.floor(Math.random() * 10));
  return `${rand2}${id5}${qty5}${rand1}`;
}

const esc = (s) => window.escapeHTML ? window.escapeHTML(s) : String(s ?? "");
const toast = (m, t = "info") => window.showToast ? window.showToast(m, t) : alert(m);

function getCsrfToken() {
  const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
  return m ? decodeURIComponent(m[1]) : "";
}

function loadTemplates() {
  let cached = {};
  try {
    cached = JSON.parse(localStorage.getItem(LOCAL_TPL_KEY) || "{}");
  } catch (_) {}
  const merged = { ...cached, ...(BOOT.templates || {}) };
  try {
    localStorage.setItem(LOCAL_TPL_KEY, JSON.stringify(merged));
  } catch (_) {}
  return merged;
}

const state = {
  queue: [],
  templates: loadTemplates(),
  currency: BOOT.currency || "Rs",
  modeOverride: "auto",
};

function getTemplateForCategory(categoryId) {
  const key = categoryId ? String(categoryId) : "default";
  return state.templates[key] || state.templates.default;
}

function resolveItemBarcode(item, tpl) {
  const mode = state.modeOverride !== "auto" ? state.modeOverride : (tpl.barcode_mode || "structured_13");
  if (mode === "structured_13" && !item.is_serial) {
    if (!item.structured_13_value) {
      item.structured_13_value = generateStructured13(item.inv_id, item.bill_qty || item.copies || 1);
      item.structured_13_svg = code128Svg(item.structured_13_value);
    }
    return {
      code: item.structured_13_value,
      svg: item.structured_13_svg || code128Svg(item.structured_13_value),
    };
  }
  return {
    code: item.barcode_value,
    svg: item.svg || code128Svg(item.barcode_value),
  };
}

function syncBarcodeModeDropdown() {
  const sel = document.getElementById("bc-barcode-mode");
  if (!sel) return;
  const defMode = (state.templates.default && state.templates.default.barcode_mode) || "structured_13";
  const label = defMode === "structured_13" ? "Structured 13-Digit" : "Current Method";
  const autoOpt = sel.querySelector('option[value="auto"]');
  if (autoOpt) autoOpt.textContent = `Default (Settings: ${label})`;
}

function normalizeSearchItem(raw) {
  const serialNo = String(raw.serial_no || "").trim();
  const isSerial = Boolean(serialNo) || raw.tracking_type === "SERIAL";
  const barcodeValue = isSerial ? serialNo : String(raw.barcode || raw.manualbc || raw.inv_id || "");
  const s13 = isSerial ? barcodeValue : generateStructured13(raw.inv_id, 1);
  return {
    inv_id: raw.inv_id,
    prod_name: raw.prod_name || "",
    serial_no: serialNo,
    tracking_type: isSerial ? "SERIAL" : "QTY",
    is_serial: isSerial,
    barcode_value: barcodeValue,
    structured_13_value: s13,
    price: Number(raw.base_price || 0),
    category_id: raw.category ?? raw.category_id ?? null,
    category_name: raw.category_name || raw.category__name || "",
    bill_qty: 1,
    copies: 1,
    svg: code128Svg(barcodeValue),
    structured_13_svg: isSerial ? code128Svg(barcodeValue) : code128Svg(s13),
  };
}

function addItemToQueue(item) {
  if (item.is_serial) {
    const exists = state.queue.some((q) => q.is_serial && q.inv_id === item.inv_id && q.barcode_value === item.barcode_value);
    if (exists) {
      toast(`Serial ${item.serial_no || item.barcode_value} is already in the print queue.`, "warning");
      return;
    }
    state.queue.push({ ...item, copies: 1 });
  } else {
    const existing = state.queue.find((q) => !q.is_serial && q.inv_id === item.inv_id);
    if (existing) {
      existing.copies += item.copies || 1;
    } else {
      state.queue.push({ ...item, copies: Math.max(1, parseInt(item.copies, 10) || 1) });
    }
  }
  renderAll();
}

function buildLabelHtml(item, tpl, overrideBc = null) {
  const priceText = `${state.currency} ${Number(item.price || 0).toFixed(2)}`;
  const metaLeft = tpl.show_inv_id ? `#${esc(item.inv_id)}` : "";
  const metaRight = tpl.show_price ? esc(priceText) : "";
  const bc = overrideBc || resolveItemBarcode(item, tpl);
  const showSerial = tpl.show_serial_no && item.is_serial && item.serial_no;
  const codeText = showSerial ? `S/N: ${item.serial_no}` : bc.code;

  return `
    <div class="bc-label" style="--bc-w:${tpl.label_width_mm}mm;--bc-h:${tpl.label_height_mm}mm;">
      ${tpl.show_category && item.category_name ? `<div class="bc-label-cat">${esc(item.category_name)}</div>` : ""}
      ${tpl.show_product_name ? `<div class="bc-label-name">${esc(item.prod_name)}</div>` : ""}
      <div class="bc-label-bars">${bc.svg}</div>
      <div class="bc-label-code">${esc(codeText)}</div>
      <div class="bc-label-meta">${metaLeft ? `<span>${metaLeft}</span>` : "<span></span>"}${metaRight ? `<span>${metaRight}</span>` : ""}</div>
    </div>
  `;
}

function renderQueueTable() {
  const tbody = document.getElementById("bc-queue-body");
  if (!state.queue.length) {
    tbody.innerHTML = `<tr><td colspan="5" class="bc-empty">Load a Purchase / Sale bill or search an item to begin.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.queue.map((item, idx) => {
    const itemTpl = getTemplateForCategory(item.category_id);
    const activeBc = resolveItemBarcode(item, itemTpl);
    const badge = item.is_serial
      ? `<span class="bc-badge bc-badge-serial">SERIAL</span>`
      : `<span class="bc-badge bc-badge-qty">QTY</span>`;
    const sub = item.is_serial
      ? `S/N: <strong>${esc(item.serial_no)}</strong>`
      : `Code: <strong>${esc(activeBc.code)}</strong> (Bill Qty: ${item.bill_qty})`;

    const copiesCtrl = item.is_serial
      ? `<span class="bc-badge bc-badge-serial">1 label / serial</span>`
      : `<div class="bc-copies-cell">
          <input type="number" min="1" max="500" class="bc-input bc-copies-input" data-action="copies" data-idx="${idx}" value="${item.copies}">
          <button type="button" class="bc-btn bc-btn-xs hidden" data-action="preset" data-val="1" data-idx="${idx}">x1</button>
          <button type="button" class="bc-btn bc-btn-xs hidden" data-action="preset" data-val="5" data-idx="${idx}">x5</button>
          <button type="button" class="bc-btn bc-btn-xs hidden" data-action="preset" data-val="10" data-idx="${idx}">x10</button>
          <button type="button" class="bc-btn bc-btn-xs hidden" data-action="match" data-idx="${idx}">Match Qty (${item.bill_qty})</button>
        </div>`;

    return `
      <tr>
        <td>
          <div style="font-weight:700;">${esc(item.prod_name)}</div>
          <div style="font-size:0.74rem;color:var(--text-muted);">${sub}</div>
        </td>
        <td>${badge}</td>
        <td>${esc(state.currency)} ${Number(item.price || 0).toFixed(2)}</td>
        <td>${copiesCtrl}</td>
        <td>
          <button type="button" class="bc-btn bc-btn-xs bc-btn-danger" data-action="remove" data-idx="${idx}" title="Remove">
            <i class="fa-solid fa-trash"></i>
          </button>
        </td>
      </tr>
    `;
  }).join("");
}

function renderPrintSheet() {
  const sheet = document.getElementById("barcode-print-sheet");
  const countEl = document.getElementById("bc-total-labels");
  const tpl = state.templates.default;

  sheet.style.setProperty("--bc-cols", tpl.columns_per_row);
  sheet.style.setProperty("--bc-label-w", `${tpl.label_width_mm}mm`);
  sheet.style.setProperty("--bc-gap", `${tpl.gap_mm}mm`);

  let total = 0;
  const labels = [];
  for (const item of state.queue) {
    const itemTpl = getTemplateForCategory(item.category_id);
    const copies = item.is_serial ? 1 : Math.max(1, parseInt(item.copies, 10) || 1);
    const labelHtml = buildLabelHtml(item, itemTpl);
    for (let i = 0; i < copies; i++) labels.push(labelHtml);
    total += copies;
  }

  countEl.textContent = `${total} label${total === 1 ? "" : "s"}`;
  sheet.innerHTML = labels.length
    ? labels.join("")
    : `<div class="bc-empty bc-no-print" style="grid-column:1/-1;">Labels preview will appear here.</div>`;
}

function renderAll() {
  renderQueueTable();
  renderPrintSheet();
}

// ── Bill Loader ──────────────────────────────────────────────────────────────
async function handleLoadBill() {
  const billType = document.getElementById("bc-bill-type").value;
  const billNo = document.getElementById("bc-bill-no").value.trim();
  if (!billNo) return toast("Enter a bill number.", "warning");

  const btn = document.getElementById("bc-load-bill-btn");
  btn.disabled = true;
  try {
    const url = `${BOOT.urls.loadBill}?bill_type=${encodeURIComponent(billType)}&bill_no=${encodeURIComponent(billNo)}`;
    const res = await fetch(url);
    const data = await res.json();
    if (!data.success) return toast(data.message || "Could not load bill.", "error");

    state.queue = data.items || [];
    renderAll();
    toast(`Loaded ${state.queue.length} item(s) from ${billType} #${billNo}.`, "success");
  } catch (err) {
    toast("Network error loading bill.", "error");
  } finally {
    btn.disabled = false;
  }
}

// ── Settings Tab ─────────────────────────────────────────────────────────────
function readSettingsForm() {
  const catVal = document.getElementById("set-category").value;
  return {
    category_id: catVal === "default" ? null : Number(catVal),
    show_product_name: document.getElementById("set-show-name").checked,
    show_serial_no: document.getElementById("set-show-serial").checked,
    show_price: document.getElementById("set-show-price").checked,
    show_category: document.getElementById("set-show-category").checked,
    show_inv_id: document.getElementById("set-show-id").checked,
    label_width_mm: Number(document.getElementById("set-width").value) || 50,
    label_height_mm: Number(document.getElementById("set-height").value) || 25,
    columns_per_row: Math.max(1, parseInt(document.getElementById("set-cols").value, 10) || 2),
    gap_mm: Number(document.getElementById("set-gap").value) || 2,
    barcode_mode: document.getElementById("set-barcode-mode").value || "structured_13",
  };
}

function populateSettingsForm(catKey) {
  const tpl = state.templates[catKey] || state.templates.default;
  document.getElementById("set-show-name").checked = Boolean(tpl.show_product_name);
  document.getElementById("set-show-serial").checked = Boolean(tpl.show_serial_no);
  document.getElementById("set-show-price").checked = Boolean(tpl.show_price);
  document.getElementById("set-show-category").checked = Boolean(tpl.show_category);
  document.getElementById("set-show-id").checked = Boolean(tpl.show_inv_id);
  document.getElementById("set-width").value = tpl.label_width_mm;
  document.getElementById("set-height").value = tpl.label_height_mm;
  document.getElementById("set-cols").value = tpl.columns_per_row;
  document.getElementById("set-gap").value = tpl.gap_mm;
  document.getElementById("set-barcode-mode").value = tpl.barcode_mode || "structured_13";
  renderSettingsPreview();
}

function renderSettingsPreview() {
  const tpl = readSettingsForm();
  const is13 = tpl.barcode_mode === "structured_13";
  const sampleCode = is13 ? generateStructured13(1042, 12) : "SN-987654321";
  const sample = {
    inv_id: 1042,
    prod_name: "Sample Product 16GB",
    serial_no: is13 ? "" : "SN-987654321",
    is_serial: !is13,
    barcode_value: sampleCode,
    price: 4500,
    category_name: "Electronics",
    svg: code128Svg(sampleCode),
  };
  const stage = document.getElementById("bc-settings-preview");
  stage.innerHTML = `<div class="bc-print-sheet" style="--bc-cols:1;--bc-label-w:${tpl.label_width_mm}mm;--bc-gap:0mm;">${buildLabelHtml(sample, tpl, { code: sampleCode, svg: sample.svg })}</div>`;
}

async function handleSaveSettings(e) {
  e.preventDefault();
  const payload = readSettingsForm();
  const key = payload.category_id ? String(payload.category_id) : "default";

  // Persist locally right away so offline mode always keeps settings
  state.templates[key] = payload;
  try {
    localStorage.setItem(LOCAL_TPL_KEY, JSON.stringify(state.templates));
  } catch (_) {}
  syncBarcodeModeDropdown();
  renderAll();

  try {
    const res = await fetch(BOOT.urls.saveTemplate, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrfToken(),
      },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!data.success) return toast(data.message || "Failed to save template.", "error");
    state.templates[key] = data.template;
    localStorage.setItem(LOCAL_TPL_KEY, JSON.stringify(state.templates));
    syncBarcodeModeDropdown();
    renderAll();
    toast("Barcode label template saved.", "success");
  } catch (_) {
    toast("Saved locally (offline). Sync when online.", "warning");
  }
}

// ── Init & GlobalSearchModal ─────────────────────────────────────────────────
document.addEventListener("DOMContentLoaded", () => {
  GlobalSearchModal.init([
    {
      modalId: "barcodeItemSearch",
      triggerSelector: "#btn-search-barcode-item",
      triggerKey: "F3",
      title: "Find Product for Barcode",
      placeholder: "Search by name, serial, barcode, ID...",
      appLabel: "inventory",
      modelName: "Inventory",
      primaryKey: "inv_id",
      indexdbStore: "inventory",
      searchFields: ["prod_name", "serial_no", "alias_name", "barcode", "manualbc", "inv_id"],
      displayColumns: [
        { key: "inv_id", header: "ID", width: "70px" },
        { key: "prod_name", header: "Product Name", width: "240px" },
        { key: "serial_no", header: "Serial No", width: "140px" },
        { key: "category_name", header: "Category", width: "150px" },
        { key: "base_price", header: "Price", width: "100px" },
      ],
      excludeFilters: { active: false },
      pageSize: 14,
      onSelect: async (raw) => {
        // If result came from server fallback without serial_no/category_id, enrich once online
        if (raw.serial_no === undefined && navigator.onLine) {
          try {
            const res = await fetch(`${BOOT.urls.itemBase}${raw.inv_id}/`);
            const data = await res.json();
            if (data.success && data.item) {
              addItemToQueue(data.item);
              return;
            }
          } catch (_) {}
        }
        addItemToQueue(normalizeSearchItem(raw));
      },
    },
  ]);

  // Tab switching
  document.querySelectorAll(".bc-tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".bc-tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".bc-tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(btn.dataset.tab).classList.add("active");
    });
  });

  // Bill loading
  document.getElementById("bc-load-bill-btn").addEventListener("click", handleLoadBill);
  document.getElementById("bc-bill-no").addEventListener("keydown", (e) => {
    if (e.key === "Enter") handleLoadBill();
  });

  // Queue actions (event delegation)
  const queueBody = document.getElementById("bc-queue-body");
  queueBody.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const idx = parseInt(btn.dataset.idx, 10);
    const item = state.queue[idx];
    if (!item) return;

    if (btn.dataset.action === "remove") {
      state.queue.splice(idx, 1);
      renderAll();
    } else if (btn.dataset.action === "preset") {
      item.copies = parseInt(btn.dataset.val, 10) || 1;
      renderAll();
    } else if (btn.dataset.action === "match") {
      item.copies = Math.max(1, Math.trunc(Number(item.bill_qty) || 1) || 1);
      renderAll();
    }
  });

  queueBody.addEventListener("input", (e) => {
    const inp = e.target.closest("input[data-action='copies']");
    if (!inp) return;
    const idx = parseInt(inp.dataset.idx, 10);
    if (!state.queue[idx]) return;
    state.queue[idx].copies = Math.max(1, parseInt(inp.value, 10) || 1);
    renderPrintSheet();
  });

  document.getElementById("bc-clear-queue").addEventListener("click", () => {
    state.queue = [];
    renderAll();
  });

  document.getElementById("bc-print-btn").addEventListener("click", () => {
    if (!state.queue.length) return toast("Add at least one item before printing.", "warning");
    window.print();
  });

  document.getElementById("bc-barcode-mode").addEventListener("change", (e) => {
    state.modeOverride = e.target.value || "auto";
    renderAll();
  });

  // Settings events
  document.getElementById("set-category").addEventListener("change", (e) => {
    populateSettingsForm(e.target.value);
  });
  document.getElementById("bc-settings-form").addEventListener("input", renderSettingsPreview);
  document.getElementById("bc-settings-form").addEventListener("change", renderSettingsPreview);
  document.getElementById("bc-settings-form").addEventListener("submit", handleSaveSettings);

  syncBarcodeModeDropdown();
  populateSettingsForm("default");
  renderAll();
});
