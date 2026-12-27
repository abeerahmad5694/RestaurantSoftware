// sale/static/sale/js/deal_form.js
// Deal create/edit: pick included items, set qty per deal, save.
// Sends multipart/form-data so the picture can be uploaded in the same request.

const CFG = window.DEAL_FORM || {};
const URLS = CFG.urls || {};

const state = {
  rows: (CFG.rows || []).map((row) => ({
    inv_id: String(row.inv_id),
    prod_name: row.prod_name,
    qty: Number(row.qty) || 1,
    price: Number(row.price) || 0,
  })),
  results: [],
  activeIndex: -1,
};

const $ = (id) => document.getElementById(id);
const money = (value) => (Number(value) || 0).toFixed(2);
const qtyText = (value) => {
  const num = Number(value) || 0;
  return Number.isInteger(num) ? String(num) : String(Number(num.toFixed(3)));
};

function getCookie(name) {
  const hit = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(name + "="));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : "";
}

let toastEl = null;
function toast(message, isError = false) {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.className = "deal-toast";
    document.body.appendChild(toastEl);
  }
  toastEl.textContent = message;
  toastEl.classList.toggle("is-error", !!isError);
  toastEl.classList.add("is-on");
  clearTimeout(toastEl._timer);
  toastEl._timer = setTimeout(() => toastEl.classList.remove("is-on"), 2600);
}

/* ── table rendering ─────────────────────────────────────────────────────── */
function renderRows() {
  const body = $("compBody");
  if (!body) return;

  if (!state.rows.length) {
    body.innerHTML =
      '<tr id="compEmpty"><td colspan="4" class="deals-empty">No items yet — search above to add.</td></tr>';
    updateSummary();
    return;
  }

  body.innerHTML = state.rows
    .map(
      (row, index) => `
      <tr data-row="${index}">
        <td>${escapeHtml(row.prod_name)}</td>
        <td>
          <input class="comp-qty" type="number" min="0.001" step="0.001"
                 value="${qtyText(row.qty)}" data-qty="${index}" aria-label="Qty per deal" />
        </td>
        <td class="ta-right">${money(row.price)}</td>
        <td class="ta-right">
          <button type="button" class="icon-btn icon-danger" data-remove="${index}" title="Remove">
            <i class="fa-solid fa-xmark"></i>
          </button>
        </td>
      </tr>`
    )
    .join("");
  updateSummary();
}

function escapeHtml(text) {
  return String(text ?? "").replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])
  );
}

function updateSummary() {
  const count = state.rows.length;
  const cost = state.rows.reduce((sum, row) => sum + Number(row.price) * Number(row.qty), 0);
  const price = Number($("dealPrice")?.value || 0);
  $("compCount").textContent = String(count);
  $("compCost").textContent = money(cost);
  $("dealPriceOut").textContent = money(price);
  $("compMargin").textContent = money(price - cost);
}

/* ── item search ─────────────────────────────────────────────────────────── */
let searchTimer = null;
const searchInput = $("compSearch");
const resultsBox = $("compResults");

if (searchInput) {
  searchInput.addEventListener("input", () => {
    clearTimeout(searchTimer);
    const term = searchInput.value.trim();
    if (!term) {
      hideResults();
      return;
    }
    searchTimer = setTimeout(() => runSearch(term), 160);
  });

  searchInput.addEventListener("keydown", (event) => {
    if (resultsBox.hidden) return;
    const buttons = resultsBox.querySelectorAll(".comp-result");
    if (!buttons.length) return;

    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      state.activeIndex = (state.activeIndex + step + buttons.length) % buttons.length;
      buttons.forEach((btn, index) =>
        btn.classList.toggle("is-active", index === state.activeIndex)
      );
    } else if (event.key === "Enter") {
      event.preventDefault();
      const pick = buttons[state.activeIndex >= 0 ? state.activeIndex : 0];
      if (pick) pick.dispatchEvent(new MouseEvent("click", { bubbles: true }));
    } else if (event.key === "Escape") {
      hideResults();
    }
  });
}

async function runSearch(term) {
  try {
    const res = await fetch(`${URLS.items}?q=${encodeURIComponent(term)}`, {
      headers: { "X-Requested-With": "XMLHttpRequest" },
    });
    const data = await res.json();
    state.results = data.results || [];
    state.activeIndex = -1;
    showResults();
  } catch (err) {
    hideResults();
  }
}

function showResults() {
  if (!resultsBox) return;
  if (!state.results.length) {
    resultsBox.innerHTML = '<div class="comp-result"><span>No matching items</span></div>';
    resultsBox.hidden = false;
    return;
  }
  resultsBox.innerHTML = state.results
    .map(
      (item, index) => `
      <div class="comp-result" data-pick="${index}">
        <span>${escapeHtml(item.prod_name)}</span>
        <span class="cr-price">${money(item.base_price)}</span>
      </div>`
    )
    .join("");
  resultsBox.hidden = false;
}

function hideResults() {
  if (resultsBox) resultsBox.hidden = true;
  state.results = [];
  state.activeIndex = -1;
}

if (resultsBox) {
  resultsBox.addEventListener("mousedown", (event) => {
    const pick = event.target.closest("[data-pick]");
    if (!pick) return;
    event.preventDefault();
    addItem(state.results[Number(pick.dataset.pick)]);
  });
}

function addItem(item) {
  if (!item) return;
  const exists = state.rows.find((row) => row.inv_id === String(item.inv_id));
  if (exists) {
    exists.qty = Number(exists.qty) + 1;
    toast("Already in the deal — quantity increased");
  } else {
    state.rows.push({
      inv_id: String(item.inv_id),
      prod_name: item.prod_name,
      qty: 1,
      price: Number(item.base_price) || 0,
    });
  }
  if (searchInput) searchInput.value = "";
  hideResults();
  renderRows();
  if (searchInput) searchInput.focus();
}

/* ── table events ────────────────────────────────────────────────────────── */
document.addEventListener("input", (event) => {
  const qtyInput = event.target.closest("[data-qty]");
  if (qtyInput) {
    const index = Number(qtyInput.dataset.qty);
    const value = Number(qtyInput.value);
    if (state.rows[index]) state.rows[index].qty = value > 0 ? value : 0.001;
    updateSummary();
    return;
  }
  if (event.target.id === "dealPrice") updateSummary();
});

document.addEventListener("mousedown", (event) => {
  const removeBtn = event.target.closest("[data-remove]");
  if (removeBtn) {
    state.rows.splice(Number(removeBtn.dataset.remove), 1);
    renderRows();
  }
});

document.addEventListener("click", (event) => {
  if (
    resultsBox &&
    !resultsBox.hidden &&
    !event.target.closest("#compSearch") &&
    !event.target.closest("#compResults")
  ) {
    hideResults();
  }
});

/* ── save ────────────────────────────────────────────────────────────────── */
async function saveDeal() {
  const form = $("dealForm");
  const name = ($("dealName")?.value || "").trim();
  const price = Number($("dealPrice")?.value || 0);

  if (!name) {
    toast("Deal name is required", true);
    $("dealName")?.focus();
    return;
  }
  if (!state.rows.length) {
    toast("Add at least one item to the deal", true);
    return;
  }
  const badQty = state.rows.some((row) => !(Number(row.qty) > 0));
  if (badQty) {
    toast("Every item needs a quantity greater than 0", true);
    return;
  }

  const payload = new FormData(form);
  payload.set("components_json", JSON.stringify(
    state.rows.map((row) => ({ inv_id: row.inv_id, qty: row.qty }))
  ));
  payload.set("prod_name", name);
  payload.set("base_price", String(price));
  payload.set("active", $("dealActive")?.checked ? "on" : "off");
  if (CFG.dealId) payload.set("deal_id", String(CFG.dealId));

  const btn = $("dealSaveBtn");
  if (btn) btn.disabled = true;
  try {
    const res = await fetch(URLS.save, {
      method: "POST",
      headers: { "X-CSRFToken": getCookie("csrftoken"), "X-Requested-With": "XMLHttpRequest" },
      body: payload,
    });
    const data = await res.json().catch(() => ({ success: false, message: "Server error" }));
    if (!data.success) {
      toast(data.message || "Could not save the deal", true);
      return;
    }
    toast("Deal saved");
    setTimeout(() => {
      window.location.href = URLS.list;
    }, 550);
  } catch (err) {
    toast("Network error — deal not saved", true);
  } finally {
    if (btn) btn.disabled = false;
  }
}

$("dealSaveBtn")?.addEventListener("click", saveDeal);

// Ctrl/Cmd+S saves
document.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
    event.preventDefault();
    saveDeal();
  }
});

// draw the rows that came from the server
renderRows();
