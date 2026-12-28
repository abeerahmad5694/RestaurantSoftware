// sale/static/sale/js/touch_pos.js
// Restaurant touch POS — all interactive logic.
// The page (touch_pos.html) is only structure; everything below is plain JS
// modules/ES2020, no libraries and no build step.
//
// Server side:
//   /sale/touch/api/tables/        floor + open orders
//   /sale/touch/api/order/<no>/    resume one order
//   /sale/touch/api/save-order/    Hold + KOT (one save, delta KOT)
//   /sale/touch/api/close-order/   mark order BILLED (idempotent)
//   /sale/api/save_bills/          the real bill (stock + accounts)
//   /sale/deals/api/list/          deal contents (cached for offline KOT)

import { saveBillOffline, syncoffline_bills } from "./indexdb_crud.js";

const BOOT = window.TP_BOOT || {};
const URLS = BOOT.urls || {};
const REST = (BOOT.config && BOOT.config.restaurant) || {};
const POS = (BOOT.config && BOOT.config.pos) || {};

const MAX_TILES = 240;
const STORE_DEALS = "tp_deals_cache";

/* ─────────────────────────────── helpers ─────────────────────────────── */

const $ = (id) => document.getElementById(id);

function getCookie(name) {
  const hit = document.cookie
    .split(";")
    .map((part) => part.trim())
    .find((part) => part.startsWith(name + "="));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : "";
}

function num(value) {
  const parsed = parseFloat(value);
  return Number.isFinite(parsed) ? parsed : 0;
}

function money(value) {
  return (Math.round((num(value) + Number.EPSILON) * 100) / 100).toFixed(2);
}

function qtyText(value) {
  const rounded = Math.round(num(value) * 1000) / 1000;
  return Number.isInteger(rounded) ? String(rounded) : String(rounded);
}

function escapeHtml(text) {
  return String(text ?? "").replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch])
  );
}

function uuid() {
  if (window.crypto?.randomUUID) return window.crypto.randomUUID();
  return "TP-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10);
}

let toastEl = null;
function toast(message, kind = "") {
  if (!toastEl) {
    toastEl = document.createElement("div");
    toastEl.className = "tp-toast";
    document.body.appendChild(toastEl);
  }
  toastEl.textContent = message;
  toastEl.className = "tp-toast is-on" + (kind ? ` is-${kind}` : "");
  clearTimeout(toastEl._timer);
  toastEl._timer = setTimeout(() => (toastEl.className = "tp-toast"), 2600);
}

async function postJSON(url, payload) {
  const res = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-CSRFToken": getCookie("csrftoken"),
      "X-Requested-With": "XMLHttpRequest",
    },
    body: JSON.stringify(payload || {}),
  });
  let data = {};
  try {
    data = await res.json();
  } catch (err) {
    data = { success: false, message: `Server error (${res.status})` };
  }
  if (!res.ok && data.success === undefined) data.success = false;
  return data;
}

async function getJSON(url) {
  const res = await fetch(url, { headers: { "X-Requested-With": "XMLHttpRequest" } });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return res.json();
}

/* ─────────────────────────────── state ───────────────────────────────── */

const state = {
  // order
  bill_no: null,
  order_uuid: uuid(),
  rev: 0,
  status: "OPEN",
  order_type: REST.default_order_type || "dine_in",
  table_no: "",
  customer_info: "",
  remarks: "",
  locked_by: "",
  items: [],
  selected: null,
  discPct: 0,
  gstPct: num(POS.total_gst_percent || 0),
  delivery: 0,
  misc: 0,
  payMode: "cash",
  saving: false,
  // catalogue
  itemsCatalog: [],
  deals: {},
  categories: [],
  activeCategory: "__all",
  search: "",
};

const ORDER_TYPES = (REST.order_types && REST.order_types.length
  ? REST.order_types
  : ["dine_in", "takeaway", "delivery"]).map((code) => ({
  code,
  label: { dine_in: "Dine In", takeaway: "Takeaway", delivery: "Delivery" }[code] || code,
  icon: { dine_in: "fa-chair", takeaway: "fa-bag-shopping", delivery: "fa-motorcycle" }[code] || "fa-utensils",
}));

const TYPE_LABEL = Object.fromEntries(ORDER_TYPES.map((t) => [t.code, t.label]));

/* ───────────────────────────── catalogue ─────────────────────────────── */

function readDealCache() {
  try {
    const raw = localStorage.getItem(STORE_DEALS);
    return raw ? JSON.parse(raw) : {};
  } catch (err) {
    return {};
  }
}

function writeDealCache(map) {
  try {
    localStorage.setItem(STORE_DEALS, JSON.stringify(map));
  } catch (err) {
    /* quota — not fatal, deals just won't be available offline */
  }
}

async function loadDeals() {
  state.deals = readDealCache();
  if (!navigator.onLine) return;
  try {
    const data = await getJSON(URLS.deals);
    if (data.success) {
      const map = {};
      (data.deals || []).forEach((deal) => {
        map[String(deal.inv_id)] = deal;
      });
      state.deals = map;
      writeDealCache(map);
    }
  } catch (err) {
    /* keep the cached copy */
  }
}

async function loadCatalog() {
  let records = [];
  try {
    if (window.IndexDBConfig?.get_all) {
      records = await window.IndexDBConfig.get_all("inventory");
    }
  } catch (err) {
    records = [];
  }

  if (!records || !records.length) {
    // Same offline cache the normal POS uses was empty (fresh browser) —
    // ask the server for the full list once.
    try {
      const data = await getJSON(URLS.fullInventory);
      records = data.results || [];
    } catch (err) {
      records = [];
    }
  }

  state.itemsCatalog = records
    .filter((row) => row && row.prod_name)
    .map((row) => ({
      inv_id: String(row.inv_id),
      prod_name: row.prod_name,
      price: num(row.base_price),
      category: row.category_name || row.category || "Uncategorised",
      // Thumb first, then the full picture, then the raw stored path — an item
      // whose thumbnail was never generated must still show its photo.
      image:
        row.prod_picture_thumb_url ||
        row.prod_picture_url ||
        (row.prod_picture ? `/media/${String(row.prod_picture).replace(/^\/+/, "")}` : ""),
      // A deal may be flagged on the item, or known only from the deals API.
      is_deal: !!row.is_deal || !!state.deals[String(row.inv_id)],
      uom: row.base_uom_name || "",
    }));

  const seen = new Set();
  state.categories = [];
  state.itemsCatalog.forEach((row) => {
    if (row.is_deal) return;
    if (!seen.has(row.category)) {
      seen.add(row.category);
      state.categories.push(row.category);
    }
  });
  state.categories.sort((a, b) => a.localeCompare(b));

  renderCategories();
  renderGrid();
}

function dealContents(invId) {
  const deal = state.deals[String(invId)];
  if (!deal || !Array.isArray(deal.items)) return [];
  return deal.items.map((row) => ({
    inv_id: String(row.inv_id),
    name: row.name,
    qty: num(row.qty),
  }));
}

function dealPrice(invId, fallback) {
  const deal = state.deals[String(invId)];
  return deal ? num(deal.base_price) : fallback;
}

function matchesSearch(row, term) {
  if (!term) return true;
  const haystack = `${row.prod_name} ${row.inv_id} ${row.category}`.toLowerCase();
  return haystack.includes(term);
}

function renderCategories() {
  const box = $("tpCats");
  if (!box) return;

  const dealCount = state.itemsCatalog.filter((row) => row.is_deal).length;
  const parts = [];

  if (dealCount) {
    parts.push(
      `<button type="button" class="tp-rail-btn tp-rail-deal${
        state.activeCategory === "__deals" ? " is-active" : ""
      }" data-cat="__deals">Deals<br /><small>${dealCount}</small></button>`
    );
  }

  state.categories.forEach((cat) => {
    parts.push(
      `<button type="button" class="tp-rail-btn${
        state.activeCategory === cat ? " is-active" : ""
      }" data-cat="${escapeHtml(cat)}">${escapeHtml(cat)}</button>`
    );
  });

  box.innerHTML = parts.join("");

  const allBtn = document.querySelector('.tp-rail-btn[data-cat="__all"]');
  if (allBtn) allBtn.classList.toggle("is-active", state.activeCategory === "__all");
}

function visibleItems() {
  const term = state.search.trim().toLowerCase();
  return state.itemsCatalog.filter((row) => {
    if (state.activeCategory === "__deals") {
      if (!row.is_deal) return false;
    } else if (state.activeCategory === "__all") {
      if (row.is_deal) return false; // deals live in their own section
    } else if (row.is_deal || row.category !== state.activeCategory) {
      return false;
    }
    return matchesSearch(row, term);
  });
}

function renderGrid() {
  const grid = $("tpGrid");
  const empty = $("tpGridEmpty");
  if (!grid) return;

  const rows = visibleItems();
  const showImages = REST.show_images !== false;

  if (!state.itemsCatalog.length) {
    grid.innerHTML = "";
    if (empty) {
      empty.hidden = false;
      empty.innerHTML =
        "No items available.<br /><small>Sync the item cache from the normal POS (or Inventory) once, then reload.</small>";
    }
    return;
  }

  if (empty) empty.hidden = true;

  if (!rows.length) {
    grid.innerHTML = "";
    if (empty) {
      empty.hidden = false;
      empty.innerHTML = "Nothing matches this category / search.";
    }
    return;
  }

  const capped = rows.slice(0, MAX_TILES);
  grid.innerHTML = capped
    .map((row) => {
      // Picture + name only. The price is intentionally NOT on the tile — it
      // shows in the cart, so the card stays a clean picture/name block.
      const img = showImages && row.image
        ? `<img class="tp-tile-img" src="${escapeHtml(row.image)}" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'tp-tile-noimg',textContent:'No image'}))" />`
        : `<div class="tp-tile-noimg"><i class="fa-regular fa-image"></i> No image</div>`;
      return `<button type="button" class="tp-tile${row.is_deal ? " tp-tile-deal" : ""}"
                data-inv="${escapeHtml(row.inv_id)}" title="${escapeHtml(row.prod_name)}${showImages && row.image ? ` — ${escapeHtml(money(row.is_deal ? dealPrice(row.inv_id, row.price) : row.price))}` : ""}">
          ${img}
          <span class="tp-tile-name">${escapeHtml(row.prod_name)}</span>
        </button>`;
    })
    .join("");

  if (rows.length > capped.length) {
    grid.insertAdjacentHTML(
      "beforeend",
      `<div class="tp-empty" style="grid-column:1/-1;padding:10px">Showing ${capped.length} of ${rows.length} items — type in the search box to narrow it.</div>`
    );
  }
}

/* ─────────────────────────────── cart ────────────────────────────────── */

function lineKey(item) {
  return [item.inv_id, (item.note || "").toLowerCase(), num(item.rate)].join("|");
}

function addItem(row) {
  if (state.locked_by) {
    toast(`Order locked by ${state.locked_by}`, "error");
    return;
  }
  const isDeal = !!row.is_deal;
  const rate = isDeal ? dealPrice(row.inv_id, row.price) : row.price;
  const existing = state.items.find(
    (line) => line.inv_id === row.inv_id && !line.note && num(line.rate) === num(rate)
  );

  if (existing) {
    existing.qty = num(existing.qty) + 1;
    state.selected = existing.key;
  } else {
    const line = {
      inv_id: row.inv_id,
      prod_name: row.prod_name,
      category: row.category,
      rate,
      qty: 1,
      note: "",
      uom: row.uom || "",
      is_deal: isDeal,
      deal_contents: isDeal ? dealContents(row.inv_id) : [],
    };
    line.key = lineKey(line);
    state.items.push(line);
    state.selected = line.key;
  }

  renderCart();
}

function removeLine(key) {
  state.items = state.items.filter((line) => line.key !== key);
  if (state.selected === key) state.selected = state.items[0]?.key || null;
  renderCart();
}

function setQty(key, qty) {
  const line = state.items.find((row) => row.key === key);
  if (!line) return;
  const value = num(qty);
  if (value <= 0) {
    removeLine(key);
    return;
  }
  line.qty = Math.round(value * 1000) / 1000;
  renderCart();
}

function cartTotals() {
  const itemTotal = state.items.reduce((sum, line) => sum + num(line.qty) * num(line.rate), 0);
  const discount = (itemTotal * num(state.discPct)) / 100;
  const taxable = itemTotal - discount + num(state.delivery);
  const gst = (taxable * num(state.gstPct)) / 100;
  const net = taxable + gst + num(state.misc);
  return { itemTotal, discount, taxable, gst, net };
}

function renderCart() {
  const box = $("tpCartRows");
  if (!box) return;

  if (!state.items.length) {
    box.innerHTML =
      '<div class="tp-cart-empty">No items yet.<br />Tap any item to add it here.</div>';
  } else {
    box.innerHTML = state.items
      .map((line) => {
        const amount = num(line.qty) * num(line.rate);
        const contents = (line.deal_contents || [])
          .map((row) => `${qtyText(row.qty)} × ${row.name}`)
          .join(", ");
        return `<div class="tp-cart-row${line.key === state.selected ? " is-selected" : ""}${
          line.is_deal ? " is-deal" : ""
        }" data-line="${escapeHtml(line.key)}">
          <div class="tp-cart-row-top">
            <span class="tp-cart-name">${escapeHtml(line.prod_name)}</span>
            <span class="tp-cart-amount">${money(amount)}</span>
          </div>
          ${
            line.is_deal && contents
              ? `<div class="tp-cart-sub">${escapeHtml(contents)}</div>`
              : ""
          }
          ${
            line.note
              ? `<div class="tp-cart-sub"><i class="fa-solid fa-note-sticky"></i> ${escapeHtml(
                  line.note
                )}</div>`
              : ""
          }
          <div class="tp-cart-row-bot">
            <span class="tp-qty">
              <button type="button" data-step="-1" data-key="${escapeHtml(line.key)}">−</button>
              <input type="number" min="0" step="0.001" value="${qtyText(line.qty)}"
                     data-qtykey="${escapeHtml(line.key)}" aria-label="Quantity" />
              <button type="button" data-step="1" data-key="${escapeHtml(line.key)}">+</button>
            </span>
            <span style="display:flex;gap:6px;align-items:center">
              <span class="tp-cart-sub" style="margin:0">@ ${money(line.rate)}</span>
              <button type="button" class="tp-row-note${
                line.note ? " has-note" : ""
              }" data-note-key="${escapeHtml(line.key)}">Note</button>
              <button type="button" class="tp-row-note" data-del-key="${escapeHtml(
                line.key
              )}" title="Remove">&times;</button>
            </span>
          </div>
        </div>`;
      })
      .join("");
  }

  // A newly added item must be visible even when the list is already scrolled:
  // scroll to the bottom only when exactly one line was added, and keep the
  // selected line in view when the selection moves.
  const previousCount = state._cartCount || 0;
  const count = state.items.length;
  state._cartCount = count;
  if (count === previousCount + 1) {
    requestAnimationFrame(() => {
      box.scrollTop = box.scrollHeight;
    });
  } else if (state.selected && state.selected !== state._cartSelected) {
    const key = window.CSS && CSS.escape ? CSS.escape(state.selected) : String(state.selected).replace(/"/g, '\\"');
    box.querySelector(`[data-line="${key}"]`)?.scrollIntoView({ block: "nearest" });
  }
  state._cartSelected = state.selected;

  const totals = cartTotals();
  $("tpItemTotal").textContent = money(totals.itemTotal);
  $("tpNetTotal").textContent = money(totals.net);
  renderOrderFlag();
  // badge counts on the Order button, the panel head and the phone bar
  syncCartButton();
}

function renderOrderFlag() {
  // lets the narrow layout hide the "New order" pill while nothing is saved
  $("tpPage")?.classList.toggle("is-no-order", !state.bill_no);
  const no = $("tpOrderNo");
  if (no) no.textContent = state.bill_no ? `Order #${state.bill_no}` : "New order";
  const status = $("tpOrderStatus");
  if (status) {
    status.textContent = state.bill_no ? state.status.toLowerCase() : "new";
    status.className =
      "tp-pill " +
      (state.status === "KOT"
        ? "tp-pill-kot"
        : state.status === "BILLED"
        ? "tp-pill-billed"
        : "tp-pill-open");
  }
  const table = $("tpOrderTable");
  if (table) {
    const bits = [TYPE_LABEL[state.order_type] || state.order_type];
    if (state.table_no) bits.push(`Table ${state.table_no}`);
    bits.push(`${state.items.length} item${state.items.length === 1 ? "" : "s"}`);
    table.textContent = bits.join(" · ");
  }
}

/* ─────────────────────────── order types / tables ────────────────────── */

function renderOrderTypes() {
  const box = $("tpOrderTypes");
  if (!box) return;
  box.innerHTML = ORDER_TYPES.map(
    (type) => `<button type="button" class="tp-type${
      state.order_type === type.code ? " is-active" : ""
    }" data-type="${type.code}"><i class="fa-solid ${type.icon}"></i> ${type.label}</button>`
  ).join("");
}

function setOrderType(code) {
  if (state.items.length && state.bill_no) {
    toast("Hold the order first, then change the order type", "error");
    return;
  }
  state.order_type = code;
  if (code !== "dine_in") state.table_no = "";
  renderOrderTypes();
  renderOrderFlag();
  renderTables();
  if (code === "dine_in" && !state.table_no) {
    promptForTable();
  }
}

function renderTables() {
  const box = $("tpTables");
  if (!box) return;
  const tables = state._tables || [];
  if (!tables.length) {
    box.innerHTML = '<div class="tp-cart-empty" style="padding:14px 6px">No tables configured.<br /><small>Settings → Touch POS → Tables</small></div>';
    const free = $("tpFreeCount");
    if (free) free.textContent = "—";
    const btnCount = $("tpTablesBtnCount");
    if (btnCount) btnCount.textContent = "—";
    return;
  }

  box.innerHTML = tables
    .map((table) => {
      const mine = state.table_no === table.no && !!state.bill_no;
      const current = state.table_no === table.no;
      const classes = [
        "tp-table",
        table.occupied ? (mine ? "is-mine" : "is-busy") : "is-free",
        current ? "is-current" : "",
        table.order && table.order.locked_by ? "is-locked" : "",
      ]
        .filter(Boolean)
        .join(" ");
      const sub = table.occupied
        ? `${table.order.items || 0} items`
        : table.seats
        ? `${table.seats} seats`
        : "free";
      return `<button type="button" class="${classes}" data-table="${escapeHtml(table.no)}"
                title="${table.occupied ? `Order #${table.order.bill_no}` : "Free"}">
          <span>${escapeHtml(table.no)}</span>
          <small>${escapeHtml(sub)}</small>
        </button>`;
    })
    .join("");

  const freeCount = tables.filter((table) => !table.occupied).length;
  const free = $("tpFreeCount");
  if (free) free.textContent = `${freeCount}/${tables.length} free`;
  const btnCount = $("tpTablesBtnCount");
  if (btnCount) btnCount.textContent = `${freeCount}/${tables.length}`;
}

function renderOpenOrders(orders) {
  const box = $("tpOrders");
  const count = $("tpOrderCount");
  if (count) count.textContent = String((orders || []).length);
  if (!box) return;

  if (!orders || !orders.length) {
    box.innerHTML = '<div class="tp-cart-empty" style="padding:16px 8px">No open orders.</div>';
    return;
  }

  box.innerHTML = orders
    .map(
      (order) => `<button type="button" class="tp-order-card" data-bill="${order.bill_no}">
        <div class="tp-order-card-top">
          <span>#${order.bill_no}${order.table_no ? ` · ${escapeHtml(order.table_no)}` : ""}</span>
          <span class="tp-pill ${order.status === "KOT" ? "tp-pill-kot" : "tp-pill-open"}">${
        order.status === "KOT" ? "KOT" : "open"
      }</span>
        </div>
        <div class="tp-order-card-sub">
          <span>${escapeHtml(TYPE_LABEL[order.order_type] || order.order_type || "")} · ${
        order.items
      } items · ${order.minutes_open}m</span>
          <span>${money(order.net_total)}</span>
        </div>
        ${
          order.locked_by
            ? `<div class="tp-order-card-sub" style="color:#b91c1c">editing: ${escapeHtml(
                order.locked_by
              )}</div>`
            : ""
        }
      </button>`
    )
    .join("");
}

async function refreshFloor() {
  if (!navigator.onLine) return;
  try {
    const data = await getJSON(URLS.tables);
    if (!data.success) return;
    state._tables = data.tables || [];
    renderTables();
    renderOpenOrders(data.open_orders || []);
  } catch (err) {
    /* silent: a floor refresh failure must never disturb billing */
  }
}

/* ───────────────────────── resume / reset an order ───────────────────── */

function applyOrder(order) {
  state.bill_no = order.bill_no;
  state.order_uuid = order.order_uuid || state.order_uuid;
  state.rev = order.rev || 0;
  state.status = order.status || "OPEN";
  state.order_type = order.order_type || state.order_type;
  state.table_no = order.table_no || "";
  state.customer_info = order.customer_info || "";
  state.remarks = order.remarks || "";
  state.locked_by = order.locked_by || "";
  state.selected = null;

  const totals = order.totals || {};
  state.discPct = num(totals.discount_percent);
  state.gstPct = num(totals.gst_percent);
  state.delivery = num(totals.delivery_charges);
  state.misc = num(totals.msc_charges);

  $("tpDiscPct").value = qtyText(state.discPct);
  $("tpGstPct").value = qtyText(state.gstPct);
  $("tpDelivery").value = money(state.delivery);
  $("tpMisc").value = money(state.misc);

  state.items = (order.items || []).map((row) => {
    const isDeal = !!(row.row_deal_items && row.row_deal_items.length);
    const line = {
      inv_id: String(row.inv_id),
      prod_name: row.prod_name,
      category: row.category || "",
      rate: num(row.rate),
      qty: num(row.qty),
      note: row.row_notes || "",
      uom: row.uom || "",
      is_deal: isDeal,
      deal_contents: (row.row_deal_items || []).map((item) => ({
        inv_id: String(item.inv_id || ""),
        name: item.name,
        qty: num(item.qty),
      })),
    };
    line.key = lineKey(line);
    return line;
  });

  renderOrderTypes();
  renderCart();
  renderTables();
  renderLock();
}

function resetOrder(keepType = true) {
  state.bill_no = null;
  state.order_uuid = uuid();
  state.rev = 0;
  state.status = "OPEN";
  state.table_no = "";
  state.customer_info = "";
  state.remarks = "";
  state.locked_by = "";
  state.items = [];
  state.selected = null;
  state.discPct = 0;
  state.gstPct = num(POS.total_gst_percent || 0);
  state.delivery = 0;
  state.misc = 0;
  if (!keepType) state.order_type = REST.default_order_type || "dine_in";
  $("tpDiscPct").value = "0";
  $("tpGstPct").value = qtyText(state.gstPct);
  $("tpDelivery").value = "0";
  $("tpMisc").value = "0";
  renderOrderTypes();
  renderCart();
  renderLive();
  // a finished / fresh order must leave the cashier on the menu, not the sheet
  if (cartDrawerLayout()) setCartSheet(false);
}

function renderLock() {
  const banner = $("tpLockBanner");
  const locked = !!state.locked_by;
  if (banner) banner.hidden = !locked;
  if (locked) {
    const text = $("tpLockText");
    if (text) text.textContent = `${state.locked_by} is editing order #${state.bill_no}. You can look, but not change it.`;
  }
  ["tpHold", "tpKot", "tpPay", "tpMBPay"].forEach((id) => {
    const btn = $(id);
    if (btn) btn.disabled = locked || state.saving;
  });
}

/* ──────────────────────────── save (hold / KOT) ──────────────────────── */

function buildOrderPayload(mode) {
  const totals = cartTotals();
  return {
    order_uuid: state.order_uuid,
    bill_no: state.bill_no || undefined,
    rev: state.bill_no ? state.rev : undefined,
    mode,
    order_type: state.order_type,
    table_no: state.table_no,
    customer_info: state.customer_info,
    remarks: state.remarks,
    discount_percent: num(state.discPct),
    gst_percent: num(state.gstPct),
    delivery_charges: num(state.delivery),
    msc_charges: num(state.misc),
    items: state.items.map((line) => ({
      inv_id: line.inv_id,
      prod_name: line.prod_name,
      category: state.items.length && line.category ? line.category : "",
      qty: num(line.qty),
      rate: num(line.rate),
      uom: line.uom,
      packing_mode: 1,
      pack_qty: 1,
      row_discount_percent: 0,
      row_discount_amount: 0,
      row_net_total: num(line.qty) * num(line.rate),
      row_notes: line.note || "",
      row_deal_items: line.is_deal ? line.deal_contents : [],
      deal_contents: line.is_deal ? line.deal_contents : [],
    })),
    net_total: totals.net,
  };
}

async function saveOrder(mode) {
  if (state.saving) return;
  if (state.locked_by) {
    toast(`Order locked by ${state.locked_by}`, "error");
    return;
  }
  if (!state.items.length) {
    toast("Add at least one item", "error");
    return;
  }
  if (state.order_type === "dine_in" && REST.require_table !== false && !state.table_no) {
    promptForTable("error");
    return;
  }
  if (!navigator.onLine) {
    toast("Hold and KOT need the server. Everything else on screen still works.", "error");
    return;
  }

  const buttons = ["tpHold", "tpKot", "tpPay"];
  state.saving = true;
  buttons.forEach((id) => {
    const btn = $(id);
    if (btn) btn.disabled = true;
  });

  try {
    const data = await postJSON(URLS.save, buildOrderPayload(mode));

    if (!data.success) {
      if (data.code === "STALE") {
        toast("Someone changed this order. Reloading the latest version…", "error");
        await loadOrder(data.bill_no || state.bill_no);
        return;
      }
      if (data.code === "LOCKED") {
        toast(data.message || "Another user is editing this order", "error");
        await loadOrder(data.bill_no || state.bill_no);
        return;
      }
      if (data.code === "TABLE_TAKEN") {
        toast(data.message || "Table already taken", "error");
        await refreshFloor();
        return;
      }
      toast(data.message || "Could not save the order", "error");
      return;
    }

    const previousKot = state._lastKotNo;
    applyOrder(data.order);
    await refreshFloor();

    if (mode === "kot") {
      const kot = data.kot || {};
      if (kot.printed) {
        toast(`KOT ${kot.kot_no} sent to the kitchen`, "ok");
        if (REST.print_kot !== false) printKot(kot, data.order);
      } else {
        toast("Nothing new to send — no KOT printed", "");
      }
      state._lastKotNo = kot.kot_no || previousKot;
    } else {
      toast("Order held", "ok");
    }
  } catch (err) {
    toast("Network error — order not saved", "error");
  } finally {
    state.saving = false;
    buttons.forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = false;
    });
    renderLock();
  }
}

async function loadOrder(billNo) {
  try {
    const url = URLS.order.replace(/0\/$/, `${billNo}/`);
    const data = await getJSON(url);
    if (!data.success) {
      toast(data.message || "Order not found", "error");
      return;
    }
    applyOrder(data.order);
    if (data.order.status === "BILLED") {
      toast("This order is already billed", "");
    }
    if (data.order.locked_by) {
      toast(`${data.order.locked_by} is editing this order`, "error");
    }
    renderLive();
  } catch (err) {
    toast("Could not load the order", "error");
  }
}

/* ──────────────────────────────── KOT print ──────────────────────────── */

function kotSheetHtml(kot, order) {
  const now = new Date();
  const stamp = `${now.toLocaleDateString()} ${now.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
  })}`;
  const rows = (kot.items || [])
    .map((item) => {
      const contents = (item.deal_contents || [])
        .map((row) => `<div class="kot-deal">+ ${escapeHtml(row.name)} × ${qtyText(row.qty)}</div>`)
        .join("");
      const note = item.notes ? `<div class="kot-note">* ${escapeHtml(item.notes)}</div>` : "";
      return `<div class="kot-row"><span>${escapeHtml(item.name)}</span><span>× ${qtyText(
        item.qty
      )}</span></div>${contents}${note}`;
    })
    .join("");

  const cancels = (kot.cancels || [])
    .map(
      (item) =>
        `<div class="kot-row kot-cancel"><span>CANCEL ${escapeHtml(item.name)}</span><span>× ${qtyText(
          item.qty
        )}</span></div>`
    )
    .join("");

  const typeLabel = TYPE_LABEL[kot.order_type] || kot.order_type || "";
  const tableLine = kot.table_no ? `Table ${escapeHtml(kot.table_no)}` : typeLabel;

  return `<div class="tp-kot-sheet">
    <h1>KITCHEN ORDER</h1>
    <div class="kot-meta">KOT #${escapeHtml(kot.kot_no || "")} &nbsp;|&nbsp; Order #${escapeHtml(
    (order && order.bill_no) || state.bill_no || ""
  )}</div>
    <div class="kot-meta"><strong>${tableLine}</strong> &nbsp;|&nbsp; ${escapeHtml(typeLabel)}</div>
    <div class="kot-meta">${escapeHtml(stamp)} &nbsp;|&nbsp; ${escapeHtml(
    (order && order.waiter) || ""
  )}</div>
    <hr />
    ${rows || "<div class='kot-meta'>No new items</div>"}
    ${cancels ? `<hr />${cancels}` : ""}
    ${order && order.remarks ? `<hr /><div class="kot-note">Order note: ${escapeHtml(order.remarks)}</div>` : ""}
    <hr />
    <div class="kot-foot">${escapeHtml(kot.order_type ? typeLabel : "")}</div>
  </div>`;
}

function printHtml(html, pageSize = "thermal_80", copies = 1) {
  const width = pageSize === "thermal_58" ? 58 : pageSize === "thermal_80" ? 80 : 148;
  const frame = document.createElement("iframe");
  frame.setAttribute("aria-hidden", "true");
  frame.style.cssText = "position:fixed;right:0;bottom:0;width:0;height:0;border:0;";
  document.body.appendChild(frame);

  const sheet = Array.from({ length: Math.max(1, copies) })
    .map(() => `<div style="page-break-after:always">${html}</div>`)
    .join("");

  const doc = frame.contentWindow.document;
  doc.open();
  doc.write(`<!doctype html><html><head><meta charset="utf-8" /><style>
      @page { size: ${width}mm auto; margin: 2mm; }
      body { margin: 0; font-family: ui-monospace, "Courier New", monospace; color: #000; }
      .tp-kot-sheet { padding: 0; }
      .tp-kot-sheet h1 { font-size: 15px; margin: 0 0 2px; text-align: center; letter-spacing: .06em; }
      .tp-kot-sheet .kot-meta { font-size: 11px; text-align: center; }
      .tp-kot-sheet hr { border: 0; border-top: 1px dashed #000; margin: 5px 0; }
      .tp-kot-sheet .kot-row { display: flex; justify-content: space-between; gap: 6px; font-size: 13px; }
      .tp-kot-sheet .kot-note { font-size: 11px; padding-inline-start: 8px; }
      .tp-kot-sheet .kot-deal { font-size: 11px; padding-inline-start: 8px; }
      .tp-kot-sheet .kot-cancel { font-size: 12px; text-decoration: line-through; }
      .tp-kot-sheet .kot-foot { font-size: 10.5px; text-align: center; }
    </style></head><body>${sheet}</body></html>`);
  doc.close();

  const run = () => {
    try {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } catch (err) {
      console.error("[touch_pos] KOT print failed", err);
    }
    setTimeout(() => frame.remove(), 1500);
  };
  setTimeout(run, 260);
}

function printKot(kot, order) {
  printHtml(kotSheetHtml(kot, order), REST.kot_page_size || "thermal_80", num(REST.kot_copies) || 1);
}

/* ──────────────────────────────── payment ────────────────────────────── */

function openPayment() {
  if (!state.items.length) {
    toast("Add at least one item", "error");
    return;
  }
  if (state.locked_by) {
    toast(`Order locked by ${state.locked_by}`, "error");
    return;
  }
  const totals = cartTotals();
  $("tpPayTotal").value = money(totals.net);
  $("tpReceived").value = money(totals.net);
  $("tpPayRemarks").value = state.remarks || "";
  state.payMode = "cash";
  document.querySelectorAll("#tpPayModes button").forEach((btn) => {
    btn.classList.toggle("is-active", btn.dataset.mode === "cash");
  });
  updateChange();
  $("tpPayModal").hidden = false;
  setTimeout(() => $("tpReceived")?.select(), 60);
}

function closePayment() {
  $("tpPayModal").hidden = true;
}

function updateChange() {
  const net = num($("tpPayTotal").value);
  const received = num($("tpReceived").value);
  const change = received - net;
  $("tpChange").textContent = money(change > 0 ? change : 0);
}

function billPayload(received, uuidOverride) {
  const totals = cartTotals();
  const net = totals.net;
  const paymentMode = state.payMode;
  let cashPaid = 0;
  let bankPaid = 0;

  if (paymentMode === "dual") {
    cashPaid = received;
    bankPaid = net - received;
  } else if (paymentMode === "card") {
    bankPaid = received;
  } else {
    cashPaid = received;
  }

  return {
    // idempotency: a repeated settle returns the same invoice
    client_uuid: uuidOverride || (state.bill_no ? `QOT-${state.bill_no}` : `QOT-OFF-${uuid()}`),
    header_total_items: state.items.length,
    header_item_total: totals.itemTotal,
    header_discount_percent: num(state.discPct),
    header_discount_amount: totals.discount,
    header_delivery_charges: num(state.delivery),
    header_gst_percent: num(state.gstPct),
    header_gst_amount: totals.gst,
    header_msc_charges: num(state.misc),
    header_net_total: net,
    header_remarks: [$("tpPayRemarks").value.trim(), state.customer_info]
      .filter(Boolean)
      .join(" · "),
    header_acc_code: 112000001,
    salesman: "",
    header_payment_mode: paymentMode === "card" ? 2 : paymentMode === "dual" ? 3 : 1,
    header_bank_paid: bankPaid,
    header_bank_name: "",
    header_cash_paid: cashPaid,
    header_card_last4: "",
    header_total_paid: paymentMode === "dual" ? cashPaid + bankPaid : received,
    header_change_amount: received - net > 0 ? received - net : 0,
    header_order_type: state.order_type,
    header_table_no: state.table_no,
    items: state.items.map((line) => {
      const contents = line.is_deal ? line.deal_contents || [] : [];
      const contentsText = contents.map((row) => `${row.name} × ${qtyText(row.qty)}`).join(", ");
      return {
        inv_id: line.inv_id,
        prod_name: line.prod_name,
        category: line.category || "",
        qty: num(line.qty),
        rate: num(line.rate),
        packing_mode: 1,
        uom: line.uom || null,
        pack_qty: 1,
        row_discount_percent: 0,
        row_discount_amount: 0,
        row_net_total: num(line.qty) * num(line.rate),
        row_notes: [line.note, contentsText].filter(Boolean).join(" | "),
        row_deal_items: contents,
      };
    }),
  };
}

async function queueOfflineBill(payload) {
  try {
    await saveBillOffline(payload);
  } catch (err) {
    toast("Could not store the bill on this device", "error");
    return;
  }
  closePayment();
  toast("Offline: bill saved on this device, it will sync when online", "ok");

  if (REST.print_bill !== false) {
    try {
      await window.DocumentPrinter?.printDocument({
        bill_no: payload.client_uuid || "OFFLINE",
        model_name: "Invoice",
        page_type: REST.bill_page_size || POS.default_page_size || "thermal_80",
        document_type: "pos_invoice",
        data_source: "local",
        rendering_source: "local",
        payload,
        allow_multiple_print: true,
        copies: window.companyConfigurations?.general?.multiple_bill_prints || 1,
        directprint: !!(window.companyConfigurations?.pos?.default_direct_print_checked ?? true),
      });
    } catch (printErr) {
      console.error("[touch_pos] offline print failed", printErr);
    }
  }

  resetOrder(true);
}

async function confirmPayment() {
  if (state.saving) return;
  const btn = $("tpPayConfirm");
  if (btn) btn.disabled = true;

  const received = num($("tpReceived").value);
  const totals = cartTotals();
  if (received < totals.net - 0.009) {
    if (!confirm("Received amount is less than the bill total. Continue?")) {
      if (btn) btn.disabled = false;
      return;
    }
  }

  // One stable key for THIS payment attempt: if the request reaches the
  // server but the reply is lost, the retry/queued copy returns the same bill.
  state._payUuid = state.bill_no ? `QOT-${state.bill_no}` : `QOT-OFF-${uuid()}`;

  state.saving = true;
  try {
    // 1. Make sure the open order exists on the server. That gives us the
    //    QOT-<bill_no> key (so a repeated settle can never make two bills)
    //    and lets the table be closed afterwards.
    if (!state.bill_no && navigator.onLine) {
      try {
        const holdData = await postJSON(URLS.save, buildOrderPayload("hold"));
        if (!holdData.success) {
          toast(holdData.message || "Could not save the order", "error");
          return;
        }
        applyOrder(holdData.order);
      } catch (netErr) {
        // Connection dropped between the check and the call: fall through and
        // queue the bill locally, like the normal POS does.
        console.warn("[touch_pos] hold before payment failed, going offline", netErr);
      }
    }

    // 2. The real bill: stock + accounts happen here, once.
    const payload = billPayload(received, state._payUuid);
    state.remarks = payload.header_remarks;
    let data;
    try {
      const res = await fetch(URLS.saveBill, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": getCookie("csrftoken"),
          "X-Requested-With": "XMLHttpRequest",
        },
        body: JSON.stringify(payload),
      });
      data = await res.json();
    } catch (netErr) {
      // No connection: keep the bill on this device, exactly like the normal
      // POS does. client_uuid makes the sync safe (a repeat returns the same
      // invoice instead of creating a second one).
      await queueOfflineBill(payload);
      return;
    }

    if (!data.success) {
      toast(data.message || "Bill not saved", "error");
      return;
    }

    const invoiceNo = data.header_voucher_no;
    closePayment();

    // 3. Close the open order (idempotent).
    await postJSON(URLS.close, {
      order_uuid: state.order_uuid,
      bill_no: state.bill_no,
      invoice_no: invoiceNo,
    });

    toast(`Bill #${invoiceNo} saved`, "ok");

    // 4. Print the bill with the existing POS printer.
    if (REST.print_bill !== false) {
      try {
        await window.DocumentPrinter?.printDocument({
          bill_no: invoiceNo,
          model_name: "Invoice",
          page_type: REST.bill_page_size || POS.default_page_size || "thermal_80",
          document_type: "pos_invoice",
          data_source: "server",
          rendering_source: "local",
          payload,
          allow_multiple_print: true,
          copies: window.companyConfigurations?.general?.multiple_bill_prints || 1,
          directprint: !!(window.companyConfigurations?.pos?.default_direct_print_checked ?? true),
        });
      } catch (printErr) {
        console.error("[touch_pos] bill print failed", printErr);
        toast("Bill saved, but printing failed", "error");
      }
    }

    resetOrder(true);
    await refreshFloor();
  } catch (err) {
    console.error("[touch_pos] payment error", err);
    if (!navigator.onLine || err instanceof TypeError) {
      await queueOfflineBill(billPayload(received, state._payUuid));
    } else {
      toast("Bill not saved", "error");
    }
  } finally {
    state.saving = false;
    if (btn) btn.disabled = false;
    renderLock();
  }
}

/* ───────────────────────────── note modal ────────────────────────────── */

let noteTarget = null; // { kind: "line" | "order", key }

function openNoteModal(kind, key) {
  noteTarget = { kind, key };
  const title = $("tpNoteTitle");
  const input = $("tpNoteInput");
  if (kind === "order") {
    if (title) title.textContent = "Order note";
    if (input) input.value = state.remarks || "";
  } else {
    const line = state.items.find((row) => row.key === key);
    if (title) title.textContent = line ? `Note — ${line.prod_name}` : "Item note";
    if (input) input.value = line?.note || "";
  }
  $("tpNoteModal").hidden = false;
  setTimeout(() => input?.focus(), 50);
}

function saveNote() {
  const value = ($("tpNoteInput")?.value || "").trim();
  if (noteTarget?.kind === "order") {
    state.remarks = value;
  } else if (noteTarget?.kind === "line") {
    const line = state.items.find((row) => row.key === noteTarget.key);
    if (line) {
      line.note = value;
      line.key = lineKey(line);
      state.selected = line.key;
    }
  }
  $("tpNoteModal").hidden = true;
  noteTarget = null;
  renderCart();
}

/* ─────────────────────────── events wiring ───────────────────────────── */

function renderLive() {
  renderOrderTypes();
  renderCart();
  renderTables();
  renderLock();
}

document.addEventListener("click", async (event) => {
  // tapping anywhere outside the tables drawer closes it (phones / tablets)
  if (
    isNarrowLayout() &&
    $("tpSide")?.classList.contains("is-open") &&
    !event.target.closest("#tpSide") &&
    !event.target.closest("#tpFloorBtn")
  ) {
    setSideDrawer(false);
  }

  // catalogue category
  const catBtn = event.target.closest("[data-cat]");
  if (catBtn) {
    state.activeCategory = catBtn.dataset.cat;
    renderCategories();
    renderGrid();
    return;
  }

  // item tile
  const tile = event.target.closest("[data-inv]");
  if (tile) {
    const row = state.itemsCatalog.find((item) => item.inv_id === tile.dataset.inv);
    if (row) addItem(row);
    return;
  }

  // qty +/- and remove
  const stepBtn = event.target.closest("[data-step]");
  if (stepBtn) {
    const key = stepBtn.dataset.key;
    const line = state.items.find((row) => row.key === key);
    if (line) setQty(key, num(line.qty) + num(stepBtn.dataset.step));
    return;
  }
  const delBtn = event.target.closest("[data-del-key]");
  if (delBtn) {
    removeLine(delBtn.dataset.delKey);
    return;
  }
  const noteBtn = event.target.closest("[data-note-key]");
  if (noteBtn) {
    openNoteModal("line", noteBtn.dataset.noteKey);
    return;
  }

  // order type
  const typeBtn = event.target.closest("[data-type]");
  if (typeBtn) {
    setOrderType(typeBtn.dataset.type);
    return;
  }

  // table
  const tableBtn = event.target.closest("[data-table]");
  if (tableBtn) {
    const tableNo = tableBtn.dataset.table;
    const table = (state._tables || []).find((row) => row.no === tableNo);
    if (table?.occupied) {
      if (table.order.bill_no === state.bill_no) return;
      if (state.items.length && !state.bill_no) {
        toast("Hold or clear this order before opening another table", "error");
        return;
      }
      await loadOrder(table.order.bill_no);
      closeSideDrawer();
      return;
    }
    if (table?.order?.locked_by) {
      toast(`Table ${tableNo} is being edited by ${table.order.locked_by}`, "error");
      return;
    }
    if (state.bill_no) {
      toast("This order is already saved. Use another new order to open a table.", "error");
      return;
    }
    state.table_no = tableNo;
    if (state.order_type !== "dine_in") state.order_type = "dine_in";
    renderOrderTypes();
    renderOrderFlag();
    renderTables();
    closeSideDrawer();
    return;
  }

  // open order card
  const orderCard = event.target.closest("[data-bill]");
  if (orderCard) {
    if (state.items.length && !state.bill_no) {
      if (!confirm("Discard the unsaved order and open this one?")) return;
    }
    await loadOrder(orderCard.dataset.bill);
    closeSideDrawer();
    return;
  }

  // payment mode buttons
  const modeBtn = event.target.closest("#tpPayModes [data-mode]");
  if (modeBtn) {
    state.payMode = modeBtn.dataset.mode;
    document.querySelectorAll("#tpPayModes button").forEach((btn) => {
      btn.classList.toggle("is-active", btn === modeBtn);
    });
    return;
  }

  // note modal
  if (event.target.closest("[data-note-save]")) {
    saveNote();
    return;
  }
  if (event.target.closest("[data-note-cancel]")) {
    $("tpNoteModal").hidden = true;
    noteTarget = null;
    return;
  }
  if (event.target.closest("[data-pay-cancel]")) {
    closePayment();
    return;
  }
});

// cart qty typing
document.addEventListener("input", (event) => {
  const qtyInput = event.target.closest("[data-qtykey]");
  if (qtyInput) {
    const line = state.items.find((row) => row.key === qtyInput.dataset.qtykey);
    if (line) {
      line.qty = Math.max(num(qtyInput.value), 0);
      // do not re-render while typing (would steal focus)
      const totals = cartTotals();
      if ($("tpItemTotal")) $("tpItemTotal").textContent = money(totals.itemTotal);
      if ($("tpNetTotal")) $("tpNetTotal").textContent = money(totals.net);
      const amountCell = qtyInput.closest(".tp-cart-row")?.querySelector(".tp-cart-amount");
      if (amountCell) amountCell.textContent = money(num(line.qty) * num(line.rate));
    }
    return;
  }

  if (event.target.id === "tpSearch") {
    state.search = event.target.value;
    renderGrid();
    return;
  }

  if (["tpDiscPct", "tpGstPct", "tpDelivery", "tpMisc"].includes(event.target.id)) {
    state.discPct = num($("tpDiscPct").value);
    state.gstPct = num($("tpGstPct").value);
    state.delivery = num($("tpDelivery").value);
    state.misc = num($("tpMisc").value);
    const totals = cartTotals();
    $("tpItemTotal").textContent = money(totals.itemTotal);
    $("tpNetTotal").textContent = money(totals.net);
    syncCartButton(); // the phone bar mirrors the net total
    return;
  }

  if (event.target.id === "tpReceived") updateChange();
});

// clicking a cart row selects it
document.addEventListener("click", (event) => {
  const row = event.target.closest(".tp-cart-row");
  if (row && !event.target.closest("button") && !event.target.closest("input")) {
    state.selected = row.dataset.line;
    renderCart();
  }
});

$("tpSearchClear")?.addEventListener("click", () => {
  const input = $("tpSearch");
  if (input) input.value = "";
  state.search = "";
  renderGrid();
  input?.focus();
});

$("tpOrderNote")?.addEventListener("click", () => openNoteModal("order"));

$("tpClearCart")?.addEventListener("click", () => {
  if (!state.items.length) return;
  if (!confirm("Remove all items from this order?")) return;
  state.items = [];
  state.selected = null;
  renderCart();
});

$("tpNewOrder")?.addEventListener("click", () => {
  if (state.items.length && !confirm("Start a new order? Current items are discarded.")) return;
  resetOrder(true);
});

$("tpHold")?.addEventListener("click", () => saveOrder("hold"));
$("tpKot")?.addEventListener("click", () => saveOrder("kot"));
$("tpPay")?.addEventListener("click", openPayment);
$("tpPayConfirm")?.addEventListener("click", confirmPayment);
$("tpLockReload")?.addEventListener("click", () => loadOrder(state.bill_no));
$("tpRefresh")?.addEventListener("click", refreshFloor);

/* ── tables / open orders section ──────────────────────────────────────
   Wide screens: the column can be folded away to give the menu more room.
   Tablet/phone: the same button slides the panel in as a drawer over the
   menu, so the layout always stays intact. */
function isNarrowLayout() {
  return window.matchMedia("(max-width: 1180px)").matches;
}

function sideDrawerOpen() {
  const drawer = $("tpSide");
  if (!drawer) return false;
  return isNarrowLayout()
    ? drawer.classList.contains("is-open")
    : !$("tpPage")?.classList.contains("is-side-hidden");
}

function syncTablesButton() {
  const btn = $("tpFloorBtn");
  if (!btn) return;
  const open = sideDrawerOpen();
  btn.classList.toggle("is-open", open);
  btn.setAttribute("aria-expanded", open ? "true" : "false");
}

function setSideDrawer(open) {
  const drawer = $("tpSide");
  const page = $("tpPage");
  if (!drawer) return;
  if (isNarrowLayout()) {
    page?.classList.remove("is-side-hidden");
    drawer.classList.toggle("is-open", !!open);
  } else {
    drawer.classList.remove("is-open");
    // keep the normal four-column layout unless it was folded away
    if (open) page?.classList.remove("is-side-hidden");
    else page?.classList.add("is-side-hidden");
  }
  syncTablesButton();
}

/* ── order panel (cart): the same button/drawer pattern as the tables ────
   Wide screens: the order column can be folded away.
   Tablet: slides in from the right over the menu.
   Phone:  bottom sheet with the totals and the action buttons pinned, so
           nothing can squash them — the rows scroll inside the sheet.
   Short landscape screens keep the old side-by-side column. */
function isShortLandscape() {
  return window.matchMedia("(max-height: 520px) and (min-width: 700px) and (max-width: 1024px)").matches;
}

function cartDrawerLayout() {
  return isNarrowLayout() && !isShortLandscape();
}

function cartOpen() {
  const panel = $("tpCartPanel");
  if (!panel) return false;
  if (cartDrawerLayout()) return panel.classList.contains("is-open");
  return !$("tpPage")?.classList.contains("is-cart-hidden");
}

function cartQtyLabel() {
  const qty = state.items.reduce((sum, line) => sum + (num(line.qty) || 0), 0);
  if (Number.isInteger(qty)) return String(qty);
  return qty.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function syncCartButton() {
  const open = cartOpen();
  const btn = $("tpCartBtn");
  if (btn) {
    btn.classList.toggle("is-open", open);
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  }
  const label = cartQtyLabel();
  if ($("tpCartBtnCount")) $("tpCartBtnCount").textContent = label;
  if ($("tpCartHeadCount")) $("tpCartHeadCount").textContent = label;
  if ($("tpMBCount")) $("tpMBCount").textContent = label;
  if ($("tpMBTotal")) $("tpMBTotal").textContent = $("tpNetTotal")?.textContent || "0.00";

  const sheet = open && cartDrawerLayout();
  $("tpPage")?.classList.toggle("is-cart-open", sheet);
  $("tpVeil")?.classList.toggle("is-open", sheet);
}

function setCartSheet(open) {
  const panel = $("tpCartPanel");
  const page = $("tpPage");
  if (!panel) return;
  if (cartDrawerLayout()) {
    page?.classList.remove("is-cart-hidden");
    panel.classList.toggle("is-open", !!open);
    if (open) {
      setSideDrawer(false);
      // a cashier who opens the order wants to see what was added last
      const box = $("tpCartRows");
      if (box) requestAnimationFrame(() => { box.scrollTop = box.scrollHeight; });
    }
  } else {
    panel.classList.remove("is-open");
    if (open) page?.classList.remove("is-cart-hidden");
    else page?.classList.add("is-cart-hidden");
  }
  syncCartButton();
}

/* ── on-screen keyboard ──────────────────────────────────────────────────
   The page height follows the *visible* viewport (--tp-vvh) and the phone
   bar / bottom sheet lift by the keyboard inset (--tp-kb-inset), so the
   keyboard can never hide the totals or the payment button. */
function syncViewportHeight() {
  const vv = window.visualViewport;
  const visible = Math.round(vv ? vv.height : window.innerHeight);
  const inset = vv ? Math.max(0, Math.round(window.innerHeight - vv.height - (vv.offsetTop || 0))) : 0;
  const root = document.documentElement;
  root.style.setProperty("--tp-vvh", `${visible}px`);
  root.style.setProperty("--tp-kb-inset", `${inset}px`);
  root.classList.toggle("tp-kb", inset > 120);
}

function watchViewport() {
  syncViewportHeight();
  const vv = window.visualViewport;
  if (vv) {
    vv.addEventListener("resize", syncViewportHeight);
    vv.addEventListener("scroll", syncViewportHeight);
  }
  window.addEventListener("resize", syncViewportHeight);
  window.addEventListener("orientationchange", () => setTimeout(syncViewportHeight, 260));
  document.addEventListener("focusin", (event) => {
    if (!event.target.matches?.("input, textarea, select")) return;
    // some mobile browsers open the keyboard without firing a viewport resize
    document.documentElement.classList.add("tp-kb");
    setTimeout(syncViewportHeight, 140);
    setTimeout(syncViewportHeight, 420);
  });
  document.addEventListener("focusout", (event) => {
    if (!event.target.matches?.("input, textarea, select")) return;
    setTimeout(() => {
      const active = document.activeElement;
      if (!active || !active.matches?.("input, textarea, select")) {
        document.documentElement.classList.remove("tp-kb");
      }
      syncViewportHeight();
    }, 140);
  });
}

/* Dine-in without a table: say where the tables are, and on a narrow screen
   open the tables drawer instead of pointing "on the right". */
function promptForTable(kind = "") {
  if (isNarrowLayout()) {
    setSideDrawer(true);
    toast("Dine-in needs a table — pick one from the tables list", kind);
  } else {
    toast("Pick a free table on the right", kind);
  }
}

/* On tablet/phone the tables panel is a drawer, so it must get out of the way
   as soon as a table or an open order is picked. Nothing to do on desktop. */
function closeSideDrawer() {
  if (isNarrowLayout() && $("tpSide")?.classList.contains("is-open")) {
    setSideDrawer(false);
  }
}

$("tpFloorBtn")?.addEventListener("click", () => {
  setSideDrawer(!sideDrawerOpen());
});

$("tpSideClose")?.addEventListener("click", () => setSideDrawer(false));

/* order panel: same button toggles the panel on every screen size */
$("tpCartBtn")?.addEventListener("click", () => setCartSheet(!cartOpen()));
$("tpCartClose")?.addEventListener("click", () => setCartSheet(false));
$("tpMBCart")?.addEventListener("click", () => setCartSheet(true));
$("tpVeil")?.addEventListener("click", () => setCartSheet(false));
$("tpMBPay")?.addEventListener("click", () => {
  setCartSheet(false);
  openPayment();
});

window.addEventListener("resize", () => {
  // switching between drawer and column mode must not leave a stale state
  if (isNarrowLayout()) $("tpPage")?.classList.remove("is-side-hidden");
  else $("tpSide")?.classList.remove("is-open");
  syncTablesButton();
  // the order panel is a drawer below 1181px and a column above it
  if (cartDrawerLayout()) $("tpPage")?.classList.remove("is-cart-hidden");
  else $("tpCartPanel")?.classList.remove("is-open");
  syncCartButton();
});

watchViewport();

// keyboard: Enter in the search box adds the first match, Esc clears
$("tpSearch")?.addEventListener("keydown", (event) => {
  if (event.key === "Enter") {
    event.preventDefault();
    const first = visibleItems()[0];
    if (first) {
      addItem(first);
      event.target.select();
    }
  } else if (event.key === "Escape") {
    event.target.value = "";
    state.search = "";
    renderGrid();
  }
});

/* ─────────────────────── shortcuts (from settings) ───────────────────── */

function shortcutMap() {
  const keys = REST.keys || {};
  const map = {};
  Object.entries(keys).forEach(([action, value]) => {
    String(value || "")
      .split("/")
      .map((key) => key.trim().toUpperCase())
      .filter(Boolean)
      .forEach((key) => {
        map[key] = action;
      });
  });
  return map;
}

const SHORTCUTS = shortcutMap();

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    if (!$("tpNoteModal").hidden) {
      $("tpNoteModal").hidden = true;
      noteTarget = null;
      return;
    }
    if (!$("tpPayModal").hidden) {
      closePayment();
      return;
    }
    if (cartDrawerLayout() && cartOpen()) {
      setCartSheet(false);
      return;
    }
  }

  const key = event.key.toUpperCase();
  const action = SHORTCUTS[key];
  if (!action) return;

  // never steal keys while typing in a field
  const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
  if (typing && action !== "search") return;

  event.preventDefault();
  if (action === "search") {
    $("tpSearch")?.focus();
    $("tpSearch")?.select();
  } else if (action === "hold") {
    saveOrder("hold");
  } else if (action === "kot") {
    saveOrder("kot");
  } else if (action === "pay") {
    openPayment();
  }
});

/* ───────────────────────────── network state ─────────────────────────── */

function renderNet() {
  const online = navigator.onLine;
  const badge = $("tpNet");
  if (badge) {
    badge.textContent = online ? "Online" : "Offline";
    badge.classList.toggle("is-off", !online);
  }
  const banner = $("tpOfflineBanner");
  if (banner) banner.hidden = online;
  if (!online) {
    // Hold and KOT write the order on the server; Payment can be queued.
    ["tpHold", "tpKot"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = true;
    });
  } else {
    renderLock();
  }
}

window.addEventListener("online", async () => {
  renderNet();
  try {
    await syncoffline_bills();
  } catch (err) {
    console.error("[touch_pos] offline bill sync failed", err);
  }
  try {
    await getJSON(URLS.heal);
  } catch (err) {
    /* not fatal */
  }
  await refreshFloor();
});
window.addEventListener("offline", renderNet);

function tickClock() {
  const el = $("tpClock");
  if (!el) return;
  const now = new Date();
  el.textContent = now.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/* ──────────────────────────────── boot ───────────────────────────────── */

/* Pick black or white text for a filled accent button, so "selected" payment
   modes stay readable even when the accent is a light colour. */
function accentInk(color) {
  const raw = String(color || "").trim().replace("#", "");
  const hex = raw.length === 3 ? raw.split("").map((c) => c + c).join("") : raw;
  if (!/^[0-9a-f]{6}$/i.test(hex)) return "";
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.62 ? "#101828" : "#ffffff";
}

async function boot() {
  const page = document.getElementById("tpPage");
  // Set the accent on <html>: the payment / note modals are rendered outside
  // #tpPage, so they must inherit the colour (and its readable text colour)
  // from the document root, otherwise a filled button there would be blank.
  const root = document.documentElement;
  if (REST.accent_color) {
    root.style.setProperty("--tp-accent", REST.accent_color);
  }
  if (page) {
    const accent =
      (REST.accent_color || "").trim() ||
      getComputedStyle(page).getPropertyValue("--color-primary").trim();
    const ink = accentInk(accent);
    if (ink) root.style.setProperty("--tp-accent-ink", ink);
  }
  const size = REST.tile_size || "medium";
  $("tpPage")?.classList.add(`tp-tiles-${size}`);

  renderNet();
  renderOrderTypes();
  renderCart();
  tickClock();
  setInterval(tickClock, 20000);

  await loadDeals();
  await loadCatalog();
  await refreshFloor();
  syncTablesButton();
  syncCartButton();

  // close orders whose invoice was saved but whose close call was lost
  if (navigator.onLine) {
    try {
      await getJSON(URLS.heal);
      await refreshFloor();
    } catch (err) {
      /* not fatal */
    }
  }

  setInterval(() => {
    if (navigator.onLine) refreshFloor();
  }, 20000);

  // Auto-focusing the search box on a phone used to open the keyboard on load,
  // which shortened the page before the cashier had tapped anything.
  const touch = window.matchMedia("(pointer: coarse)").matches || isNarrowLayout();
  if (!touch) $("tpSearch")?.focus();
}

boot();
