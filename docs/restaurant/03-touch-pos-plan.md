# 03 — Touch POS Plan (awaiting approval — no code written)

## 0. What I studied

| Area | File(s) | What matters |
|---|---|---|
| Models | `sale/models.py` (`Invoice`), `quotation/models.py` (`Quotation`) | Both are one-table-per-document: `bill_no` + `is_header`, lines deleted & re-inserted on edit. `Quotation` has **no** ledger/stock side effects — ideal for Hold/KOT |
| Quotation save | `quotation/api/quotation_crud.py` | Already starts with `model_name = Quotation` (line 41) — the exact "set the model once" pattern requested |
| Quotation totals | `quotation/helpers.py` (`calculate_row_totals`, `calculate_header_totals`, `json_to_invoice`) | Reusable; `json_to_invoice` returns `Invoice(...)` instances which are bulk-inserted into the Quotation table (fields match) |
| POS screen | `sale/templates/sale/index.html` (491 lines) | Blocks `extra_css` / `content` / `extra_js`, `window.SALE_CART_ROW_FIELDS`, includes receipt modal + global search + QZ |
| POS JS | `sale/static/sale/js/` — `sale.js`, `cart.js` (805), `payload.js`, `bill_crud.js`, `helper_func.js`, `dom_elements.js`, `search_product_modal.js`, `indexdb_crud.js` | ES modules, DOM registry, delegated events, `salecart` IndexedDB store, `SALE_CART_ROW_FIELDS` for extra columns |
| Offline | `myglobal/.../session_storage_manager.js`, `indexdb_config.js`, `indexdb_crud.js` | `POS_DB` already has `pendingBills`, **`pendingQuotationBills`**, `salecart`, **`quotationcart`** → the store we need already exists |
| Menu cache | `indexdb_config.js` + `myglobal/views/local_storage_utills.py` | `globalsoft_db.inventory` already stores `prod_picture_thumb_url`, `category_name`, prices → **tile grid can render with zero network and zero new cache** |
| Images | `inventory/services/image_service.py`, `Inventory.prod_picture(_thumb)` | 600px + 150px WEBP, URLs already in the API/cache; `static/images/no-image.webp` exists for the placeholder |
| Print | `invoice_designer/js/document_printer.js`, `sale/js/waste/recept_modal.js`, `sale/templates/sale/receipt_modal.html`, `receipt_modal.css` | `ReceiptModal.print()` → QZ-Tray if connected, else `window.print()`; **no `@media print` rules for the modal** (today `window.print()` prints the whole page) |
| Settings | `configuration/templates/configuration/company_config.html` (1773), `views/company_config.py` | 7 tabs, `.config-card` / `.config-grid` / `.config-item` / `.toggle-switch`; POST is hand-mapped per key; `serial_fields_config_json` is the accepted "one JSON blob" escape hatch |
| Sale API | `sale/api/invoice_crud.py` | `save_bill` → policy checks → atomic → `get_next_voucher('INV')` → rows + `STOCK_OUT` + Gledg (thread) → `{"success":true,"header_voucher_no":bill_no}` |
| DB state | `db.sqlite3` | `quotation` = 0 rows, `invoice` = 5, `inventory` = 54 — safe to add nullable fields |

---

## 1. Files (no new app)

**New (all inside `sale`)**

```
sale/templates/sale/touch_pos.html          ← copy of index.html + tile grid / table view / order bar
sale/static/sale/js/touch_pos.js            ← ALL new front-end logic (single extra JS file)
sale/static/sale/css/touch_pos.css          ← grid/tiles/table map + @media print for KOT/bill
sale/views_touch.py                         ← page + tables + open orders + resume + close
sale/api/touch_order.py                     ← hold/KOT save, lock, close-order
```

**Edited (small diffs)**

```
sale/urls.py                    + 6 routes
sale/views.py                   (untouched)
sale/api/invoice_crud.py        + idempotency guard (~10 lines) for client_uuid
configuration/views/company_config.py   + one JSON-blob post key (~6 lines)
configuration/templates/configuration/company_config.html  + 1 tab (~180 lines, following existing card style)
templates/main.html             + 1 nav item (permission gated)
sale/models.py, quotation/models.py  + nullable fields (below)
```

**Not touched:** `sale/templates/sale/index.html`, all existing `sale/js/*` files, `cart.js`, `payload.js`, `bill_crud.js`, retail POS behaviour, purchase/quotation screens.

---

## 2. Model changes (minimum, all nullable → no data risk)

**`Quotation`** (open order / Hold / KOT)

| Field | Purpose |
|---|---|
| `header_order_type` | `dine_in` / `takeaway` / `delivery` |
| `header_table_no` | table id — **comment: "restaurant table"** |
| `header_status` | `OPEN` → `KOT` → `BILLED` (default `OPEN`) |
| `is_restaurant_order` | **true separation** from normal quotations (default `False`) |
| `client_uuid` | order identity from the client → duplicate-proof sync |
| `header_kot_no` | last KOT number |
| `header_kot_state` (JSON) | what was already sent to the kitchen `{line_key: qty}` |
| `header_settled_bill_no` | the invoice created from this order (set once) |
| `header_lock_user`, `header_lock_at` | table open-lock + heartbeat |
| `header_customer_info` | one text field: name / phone / address (takeaway & delivery) |

**`Invoice`**: `header_order_type`, `header_table_no` (comment: restaurant table), `client_uuid`.

**Reused as-is (no new columns):** `header_edit_count` = revision for optimistic locking, `header_remarks` = order remark, `row_notes` = item remark (prints on KOT), `salesman` = waiter, `header_gst_percent`/`header_msc_charges` = tax / service charge.

Migrations: `quotation/0002_*`, `sale/0016_*`.

---

## 3. Screen

`/sale/touch/` — same header/sidebar/theme (extends `main.html`), three zones:

```
┌───────────────────────────────────────────────────────────────────────┐
│ [Dine-in][Takeaway][Delivery]   Table: T-04 ▾    Order #Q-118  ⏱12m   │  order bar
├───────────────┬───────────────────────────────────┬───────────────────┤
│ menu sections │  TILE GRID (image + name + price)  │  CART (existing    │
│ (categories)  │  6 × 3, big touch targets          │  cart table, with  │
│ + search box  │  "No image" placeholder            │  Item remark col)  │
│               │                                    │  totals + buttons  │
│ [Tables]      │                                    │ [HOLD][KOT][PAY]   │
└───────────────┴───────────────────────────────────┴───────────────────┘
```

* **Table view** (toggle or `/sale/touch/?view=tables`): tiles per table, green = free, red = occupied (table no, amount, age, waiter). Click free → confirm order type → open order; click occupied → resume.
* **Open orders list** panel: bill no, type, table, items, total, age, waiter → resume.
* **Item remark**: inline input on the cart row (already supported by `row_notes` + `SALE_CART_ROW_FIELDS`) — phone-friendly prompt on tap.
* **Order remark**: existing `#remarks-input` field.
* **Keyboard**: `F2` focus search, `F3` item search modal, `F4` hold, `F5` KOT, `F6` pay, `Esc` cancel, arrows/`Tab` move — all shown as hints on the buttons (same convention as today's `alt+d`, `Ctrl+D`). Every action also has a thumb-sized button → touch-only works.
* **Responsive**: CSS grid with `--tile-min` and `auto-fill`; ≥1200px grid + cart side by side, 768–1200 tablet (grid above cart), <768 mobile (cart toggled as a sheet). Uses existing CSS variables for theme compatibility.

---

## 4. Flows

```
Open table / new order (client_uuid generated once)
   └─ POST /sale/touch/api/save-order/ {mode:"hold"}      → quotation rows, no print
   └─ POST /sale/touch/api/save-order/ {mode:"kot"}       → rows + KOT number + delta → print KOT
        delta = current lines − header_kot_state → new qty (or full line) + CANCELLED qty for removals
   └─ add / remove items → KOT again (only deltas + cancels print)
   └─ PAY → POST /sale/api/save_bills/ (existing) with client_uuid="QOT-<bill_no>",
            header_order_type, header_table_no
            → then POST /sale/touch/api/close-order/ {bill_no, invoice_no}
               (select_for_update, only if not BILLED → set BILLED + settled_bill_no, free table)
```

* **Stock & accounts post only at PAY** — Hold/KOT never touch `StockLedger`, `StockLot` or `Gledg`.
* **Conversion exactly once**: the invoice carries `client_uuid = "QOT-<bill_no>"` (deterministic). A duplicate settle returns the existing `header_voucher_no` instead of creating a second bill. `close_order` is idempotent.
* **No overwrite**: client sends `rev` (= `header_edit_count`); server rejects with 409 if it changed → "order was changed, reload".
* **No shared table**: `save-order`/lock path runs inside `transaction.atomic()` and takes `Vchno('QOT')` lock first (already what `get_next_voucher` does) then re-checks `is_restaurant_order + header_status in (OPEN,KOT) + header_table_no`; second user is told who has it and since when; stale lock (> `lock_minutes`, default 10) can be taken over with a confirm.

---

## 5. Offline

* Reuse `pendingQuotationBills` (already defined, unused) for hold/KOT and `pendingBills` for invoices.
* Every save is a **full snapshot** of the order (delete + reinsert) → replaying it is naturally idempotent; `client_uuid` prevents a duplicate order even if the create response is lost.
* KOT while offline: printed from the local mirror of `header_kot_state` with slip number `LOCAL-<n>`; server assigns the official KOT number later (no reprint).

**Cannot work safely offline (will be stated in the UI):**

1. Seeing another terminal's open orders / table colours.
2. Guaranteeing "one table, one order" across terminals (single till: fine).
3. Official KOT / invoice numbers (local numbers until sync).
4. Stock availability and credit-limit checks.
5. Menu price / new-item changes made on another machine.
6. Final payment (default **disabled** offline — configurable; if enabled the bill is marked `LOCAL`).

---

## 6. Print

* **Bill** — unchanged path (`DocumentPrinter` / `ReceiptModal`) with `directprint` respecting `pos.default_direct_print_checked`, `general.multiple_bill_prints`.
* **KOT** — new small renderer in `touch_pos.js` into the existing `#receipt-modal-content`, then `window.print()` (browser print window, as asked). QZ-Tray is used only if already connected, exactly like `ReceiptModal.print` does today.
* Add `@media print` rules in `touch_pos.css` so only the slip prints (today's fallback prints the whole page — this is the one real fix).
* KOT slip: outlet, KOT #, table/type, time, waiter, qty × item (+portion), **bold item remarks**, `*** CANCEL ***` block. No prices on KOT (toggle in settings).

---

## 7. Settings — new "Touch POS" tab

Stored as one JSON blob `restaurant_config_json` (same pattern as `serial_fields_config_json`), merged into `config_data["restaurant"]`:

* **Order types** — enable dine-in / takeaway / delivery, label per type, "dine-in requires table" (forced on), prepay flag, service charge %.
* **Tables** — list of table numbers + seats (add/remove rows).
* **Layout** — grid columns (4/6/8), tile height, show images, show price, show Urdu name.
* **Colours** — tile background, tile text, accent, occupied/free colours.
* **Shortcuts** — which key does search / hold / KOT / pay / new.
* **KOT printing** — enabled, copies, auto-print on send, show prices, bold remarks, slip title.
* **Bill printing** — copies (reuses `general_multiple_bill_prints`), direct-print default.
* **Safety** — lock minutes, allow offline settle.

---

## 8. Speed plan (numbers will be reported)

Measurements on the same machine/DB, reported as a table before vs after:

| Metric | How |
|---|---|
| Page server time (current POS vs touch POS) | `manage.py shell` + `time.perf_counter` around the view, 10 runs, median |
| First meaningful tiles painted | browser `performance.mark` around menu fetch/render |
| Tap → item in cart | `performance.now()` around `addToLocalCart` + `renderCart` |
| Hold/KOT round trip | `performance.now()` around `fetch` |
| Settle round trip | same |
| Open-orders/table refresh | one aggregated query (no N+1), target < 50 ms server |

Design for speed: grid renders from the IndexedDB `inventory` cache first (no network wait), server only for open orders (single aggregate query), no new library, no extra requests on the retail POS.

---

## 9. Test plan (before I report back)

1. Retail POS unchanged: add item, save bill, print, offline save → sync (regression).
2. Quotation screen unchanged: create quotation, reload, edit.
3. Touch: dine-in open table → items → hold → resume → add → KOT (delta) → remove item → KOT (cancel) → pay → invoice + ledger + stock → table free.
4. Takeaway: no table, prepay, KOT.
5. Delivery: customer info, KOT, pay later.
6. Duplicate protection: same order saved twice → one order; settle twice → one invoice.
7. Two browsers, same table → second blocked; stale lock takeover works.
8. Offline: hold/KOT offline → prints → back online → syncs once, no duplicate.
9. `manage.py check` + `makemigrations --check`.

---

## 10. Out of scope (per your rules)

No new app · no table merge/split · no modifier tables (remarks only) · no new libraries · no KDS · no rider/app settlement · no changes to retail POS, purchase, reports · no recipe/stock changes.
