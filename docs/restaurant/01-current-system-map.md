# 01 — Current System Map (Audit)

> Scope: read-only audit of `abeerahmad5694/RestaurantSoftware` @ `c8f86fa`.
> No code was changed. Every claim below points at a real file in this repo.
> Purpose: before molding this ERP for restaurants, we must know exactly which
> bones we keep, which bones we bend, and which bones we add.

---

## 1. Runtime & Packaging

| Item | Reality in this repo | Why it matters for restaurants |
|---|---|---|
| Framework | Django 6.0.x, 17 apps under `mysite/apps/` | All new modules must be Django apps in the same folder |
| Config | `mysite/config.ini` read by `settings.py` (`_path()` helper) | DB engine (sqlite **or** mysql), timezone, paths all externalised — keep it that way |
| Desktop first | `mysite/launcher.py`, Nuitka/PyInstaller detection (`sys.frozen`), `waitress`, Chrome `--kiosk --kiosk-printing` (see `mysite/readme.md`) | A restaurant till is also one PC in a shop. Do **not** design a cloud-only POS |
| DB | `db.sqlite3` (6 MB, 46 tables) present; mysql supported | Cashier PC can run fully local → offline-first is already the house style |
| Time | `USE_TZ = False`, `TIME_ZONE = Asia/Karachi`, naive local datetimes (`now_karachi()` in `sale/services/helpers.py`) | Order timestamps are wall-clock PKT. Kitchen/peak-hour reports can rely on it |
| Static | `WhiteNoise` + `CompressedManifestStaticFilesStorage` | Any new JS file must be collectstatic-safe (no absolute build paths) |
| Auth | `loginrequiredmiddleware` (site-wide) + `AutoLogoutMiddleware` (idle > 1600 s ⇒ logout) | ⚠️ Kitchen Display / waiter tablet will sign out mid-shift. Must be handled (see §10) |
| History | `django-simple-history` on `Invoice`, `Quotation` | Free audit trail for restaurant bills too |

---

## 2. App Inventory (17 apps) — reuse verdict for a restaurant vertical

| App | What it really owns | Restaurant verdict |
|---|---|---|
| `configuration` | `Company`, `Branch`, `POSTerminal`, `CompanyConfiguration`, `DefaultAccounts`, `selectors.py` (defaults merge), settings screen + `/api/get-config/` | **Keep + extend** — this is where "restaurant mode" switches live |
| `inventory` | `Inventory` (inv_id PK, 4 price tiers, stock, `tracking_type`, serials), `StockLot`, `StockLedger`, valuation service, item screens | **Reuse as-is** for dishes. Dish = `Inventory` row, category = menu section |
| `sale` | POS screen, cart, payload, `Invoice`, `save_bill` API, IndexedDB offline queue, receipt | **Reuse engine, add new screen** (touch POS) beside it |
| `purchase` | Purchases, landed cost, stock-in, `PurchaseOrder` | Reuse untouched (raw material / supplies buying) |
| `quotation` | `Quotation` (same header/row shape as `Invoice`), convert-to-bill, `header_quo_con_no/by` | **This is the precedent** for "pending order → bill" — copy this pattern for KOT |
| `myaccounts` | `Accounts` chart (acc_code), quick accounts, COA tree | Reuse: customers, riders, app-companies become accounts |
| `myledger` | `Gledg` (double entry), `Vchno` (doc counters), vouchers, `create_gledg_entries` | **Reuse 100%** — every restaurant money event is a Gledg voucher |
| `users` | `UserProfile` (role/company/branch/terminal), `Role`, `Permission` (code strings) | **Extend** with restaurant permission codes |
| `myglobal` | base template helpers, `get_user_perms`, `get_next_voucher`, `dynamic_js_urls`, inline modal, backup/clear | Reuse |
| `mysearch` | `GlobalSearchModal` engine + `/mysearch/search/<app>/<model>/` | Reuse; per-app config pattern (`sale/js/config/global_search_modal.js`) |
| `reports` | daybook, P&L, stock, comprehensive sale, AR/AP, `global_table.html` partial, pdf/excel renderers | **Extend** with restaurant reports |
| `dashbaord` (sic) | KPIs, `api/stats/`, period selector | Extend (order-type split, top dishes, table turnover) |
| `diary` | Notes / tasks / payable-receivable reminders, follow-ups | Reuse for reservations & delivery-cash reminders |
| `invoice_designer` | `TemplateConfiguration(document_type, page_type, configuration JSON)` + `data_builders.py` + `renderer.py` + `document_printer.js` | **Reuse + add `KOT` document type** |
| `barcode_designer` | Code128 label designer | Not needed for food (keep for retail/bakery SKUs) |
| *(missing)* | — | **No `restaurant` app, no `Order`, no `Table`, no `KOT`, no `Rider`, no `Customer` entity, no recipes** |

---

## 3. The Data Spine

```
Company ──< Branch ──< POSTerminal
   │           │
   │           └──< CompanyConfiguration (company+branch unique) ── config_data JSON
   │           └──< DefaultAccounts      (company+branch unique) ── accounts_data JSON
   │
User ──1:1── UserProfile (role, company, branch, terminal)
                    └── Role <M2M> Permission (code strings, e.g. 'create_invoice')

Accounts  (ACC_CODE integer PK-ish, tree, cash/bank/supplier/customer/expense)
Gledg     (double-entry rows: ACC_CODE, REF_ACC_CODE, V_TYPE, VNO, AMOUNT, AMT_TYPE D/C)
Vchno     (one counter per document TYPE: 'INV', 'PUR', 'CR', 'CP', 'BR', 'BP', ...)

Inventory (inv_id, prod_name + prod_name_ur, category/subcategory/brand,
           base_price / ws_price / carton_price / dzn_price + disc% + uom + factors,
           bal_qty, expiry_date, tracking_type=SERIAL, condition, status)
StockLot / StockLedger  (valuation trail; FIFO/FEFO/LIFO/AVERAGE/LAST_PUR_PRICE)

Invoice   ── one table for a whole bill: bill_no + is_header (header row / line rows)
Quotation ── identical shape
Purchase  ── identical shape
```

### 3.1 The single most important structural fact: the "flush document" pattern

`Invoice` is **not** header-with-related-items. It is one flat table
(`apps/sale/models.py`):

* one row with `is_header=True` → totals, payment, customer, terminal
* N rows with `is_header=False`, same `bill_no` → the line items
* guarded by `CheckConstraint(total_items_only_on_header)`:
  `is_header=True ⇒ header_total_items ≥ 0`, `is_header=False ⇒ header_total_items = 0`

Consequences that directly affect restaurant design:

1. **Editing a bill is a delete-and-reinsert.** In `sale/api/invoice_crud.py`
   the `bill_no` path calls `_reverse_voucher_stock(...)` then
   `old_bill.delete()` before writing rows again.
2. There is **no per-line status column** — no `sent_to_kitchen`, no
   `void`, no `course`, no `seat`. A "partial" bill does not exist.
3. `bill_no` has `unique_together` **commented out**; numbering comes from
   `get_next_voucher('INV')` (`apps/myglobal/services/helpers.py`).
4. Reports and the invoice designer both assume "header row + line rows keyed
   by bill_no" — see `invoice_designer/services/data_builders.py`
   (`_fetch_line_items`, `build_pos_invoice_data`).

> ⇒ A restaurant needs **states before billing** (ordered → KOT → served →
> billed). That state cannot live inside `Invoice` without polluting POS
> reports and forcing full rewrites on every "add 2 more naan".
> **Recommendation: new `Order` table owns the pre-bill life; `Invoice` stays
> the financial record.** (Blueprint doc, §4.)

---

## 4. POS Request Pipeline — screen → DB → paper

```
GET /sale/
 └─ sale.views.sale_page
     @validate_license, get_user_perms('create_invoice')
     get_company_config(company, branch) → {"pos": {...}, ...} → template `config`
     render('sale/index.html')

sale/index.html  (extends main.html; 491 lines)
     ├─ includes myledger/modals/dynamic_voucher_modal.html
     ├─ includes sale/receipt_modal.html
     ├─ includes mysearch/global_search_modal.html
     ├─ inline: window.SALE_CART_ROW_FIELDS = { foc_qty, row_notes }   ← row registry
     ├─ invoice_designer/js/document_printer.js    (window.DocumentPrinter)
     └─ <script type=module src=sale/js/sale.js>

static/js/main.js (loaded by main.html)
     window.loadCompanyConfigurations() → GET /configuration/api/get-config/
     ⇒ window.companyConfigurations  (+ ._meta.company/.branch/.default_accounts)
     window.getDefaultAccount('cash_client_acc', 112000001)
     window.escapeHTML

sale/js modules (ES modules, no framework)
     sale.js            listeners, keyboard shortcuts, search orchestration
     search_product_modal.js  smart_search: "code/qty", "code*rate" inline syntax
     cart.js            IndexedDB store "salecart"; addToLocalCart / renderCart /
                        applyCalculation / loadBillIntoCart
     payload.js         buildBillPayload(cart, discount, received, ...) → JSON
     bill_crud.js       save_bill() → fetch POST /sale/api/save_bills/
                        fetchBill(), New_bill(), Edit_mode
     indexdb_crud.js    store "pendingBills" offline queue + sync
     helper_func.js     totals, payment-mode change, toasts, resetUI

POST /sale/api/save_bills/         (@csrf_exempt @require_POST)
 └─ sale/api/invoice_crud.py :: save_bill
     1. read pos config → enforce row/total discount caps, negative-stock,
        require_remarks, wipe delivery/tax/msc when disabled   (config = policy engine!)
     2. transaction.atomic()
     3. new  → bill_no = get_next_voucher('INV')   (Vchno, select_for_update)
        edit → reverse StockLot consumption, delete rows, keep dateent
     4. write header row + item rows via json_to_invoice()
     5. STOCK_OUT(...) → StockLot/StockLedger (skipped for LAST_PUR_PRICE)
     6. build GledgLineDTO list → create_gledg_entries(...)  ⇒ Dr Cash/Bank/AR, Cr Sales
     7. JsonResponse {success, ...}

Printing
     window.DocumentPrinter.printDocument({
        model_name:'Invoice', document_type:'pos_invoice',
        page_type: config.pos.default_page_size || 'thermal_80',
        data_source:'server' | 'local', payload, copies, directprint })
     ├─ server: invoice_designer TemplateConfiguration(configuration JSON)
     │          + data_builders.build_pos_invoice_data(header_row) → renderer
     └─ local : offline_template_engine.js (works with no network)
     QZ Tray  (sale/js/vendor/qz/qz_tray.js) for silent kiosk printing
```

**Why this matters:** the paper/PDF layer is *already document-type driven*. A
KOT slip, a token slip, a rider slip and a "settle with Foodpanda" statement are
all just **new `document_type` values + a data builder**, not new printing code.

---

## 5. Configuration System Anatomy

`apps/configuration/selectors.py` is the single source of truth:

* `DEFAULT_CONFIG_DATA` → modules `pos`, `purchase`, `quotation`, `vouchers`,
  `inventory`, `dashboard`, `general`
* `DEFAULT_ACCOUNTS_DATA` → account-code mapping (`cash_client_acc`,
  `sales_revenue_acc`, `sales_discount_acc`, `sales_tax_payable_acc`,
  `delivery_income_acc` *(commented out)*, `ar_control_parent`, …)
* `get_company_config(company_id, branch_id)` → **merged** dict (branch row →
  company row → global row → hard defaults). Never borrows another tenant's row
  when a tenant id is supplied.
* `get_default_account_code(key, ...)` → one account code with fallback
* `BUSINESS_TYPE_CHOICES` = hardware_store, garments, laptops, mobile,
  electric_store, **bakery**, grocery_store — **note: no restaurant/cafe**

Storage: `CompanyConfiguration.config_data` `JSONField` + `get_setting/set_setting`
helpers. Settings UI: `configuration/templates/configuration/company_config.html`
(1773 lines) with 7 tabs — **POS, Purchase, Quotation, Inventory, Vouchers,
General, Serial** — and `switchTab()` driven by `location.hash`.

⚠️ **Debt to know about:** `views/company_config.py` (`POST`) hand-maps **every
single key** by `request.POST.get('pos_xxx')`. Adding any new setting means
touching that block. The `inventory.serial_fields_config` key shows the accepted
escape hatch: one JSON blob posted as `serial_fields_config_json` and parsed
server-side. **Restaurant settings should use that same JSON-blob escape hatch.**

Reach of config into the browser:
`window.companyConfigurations` (loaded by `static/js/main.js`) is read all over
the JS (`window.companyConfigurations?.pos?.row_discount_allowed`,
`...general.online_software`, `...pos.default_page_size`) and the Django
templates (`{% if not config.pos.delivery_charges_allowed %}`). Dynamic row
columns are injected per-template via `window.<APP>_CART_ROW_FIELDS`
(`sale/index.html`, `purchase/templates/purchase.html`).

---

## 6. Reuse Catalogue — the "atoms" you must not re-invent

| # | Atom | Path | How the restaurant screen reuses it |
|---|---|---|---|
| 1 | Config merge + policy | `configuration/selectors.py`, `views/company_config.py` | new `restaurant` + `pos.pos_mode` modules |
| 2 | Browser config bus | `static/js/main.js` (`window.companyConfigurations`, `getDefaultAccount`) | tile grid reads `pos.touch_grid_*` |
| 3 | Doc numbering | `myglobal/services/helpers.py::get_next_voucher(vtype)` (`Vchno`) | `'INV'` bill, `'KOT'`, `'TKN'` token, `'DLV'` delivery, `'RID'` rider sheet |
| 4 | Accounting | `myledger` `Gledg` + `create_gledg_entries` + `GledgLineDTO` | tips, service charge, rider cash, app commission, delivery fee |
| 5 | Printing / PDF | `invoice_designer` (`TemplateConfiguration`, `data_builders`, `renderer`) + `document_printer.js` + QZ | add `KOT`, `TOKEN`, `RIDER_SLIP` document types |
| 6 | Product picker | `mysearch/js/global_search_modal.js` + `sale/js/config/global_search_modal.js` (pipelines/ranks/IndexedDB store) | menu search + barcode for packaged drinks |
| 7 | Cart engine | `sale/js/cart.js` (`addToLocalCart`, `renderCart`, `applyCalculation`, IndexedDB `salecart`) | new `restaurant/js/cart.js`, same API shape |
| 8 | Row/column registry | `window.SALE_CART_ROW_FIELDS` + `cart.js` render loop + `payload.js` loop | dinner/notes/modifier columns, no core JS edits |
| 9 | Offline queue | `sale/js/indexdb_crud.js` (`pendingBills`, `syncoffline_bills`) | offline KOT + offline bills on Wi-Fi loss |
| 10 | Permissions | `users/models.py` + `myglobal/signals.py` list + `get_user_perms` + `user_perms` context processor (`user_perm_codes`, `is_super_user`) | `take_order`, `send_kot`, `void_kot`, `settle_bill`, `manage_tables` |
| 11 | Nav gating | `templates/main.html` (`{% if 'x' in user_perm_codes %}` submenus) | "Restaurant" menu block |
| 12 | Report shell | `reports/templates/reports/partials/global_table.html`, `render_to_pdf/excell`, `comprehensive_sale` column-dict style | order-type / hourly / rider reports |
| 13 | Document conversion | `quotation` → `Invoice` (`header_quo_con_no/by`, `btn-convert-to-bill`) | **exact precedent** for `Order → Invoice` |

---

## 7. Screen Inventory (what exists today)

| Screen | Template | JS | URL name |
|---|---|---|---|
| Dashboard | `dashbaord/.../dashboard.html` | `dashbaord/js/*` | `dashboard` |
| POS (barcode/code-entry) | `sale/templates/sale/index.html` | `sale/js/*` (10 modules) | `sale:main_sale` |
| Quotation | `quotation/.../index.html` | `quotation/js/*` | `main_quotation` |
| Purchase | `purchase/templates/purchase.html` | `purchase/js/*` | `main_purchase` |
| Variation purchase | `purchase_for_variation_items.html` | same lib | `purchase_for_variation_items` |
| Inventory / Item ledger / Stock adjustment / Audit / Upgradation | `inventory/templates/inventory/*` | `inventory/js/*` | several |
| Chart of accounts / Quick accounts | `myaccounts/templates/*` | `myaccounts/js/*` | `chart_of_accounts`, `quick_accounts` |
| General ledger / Vouchers | `myledger/templates/*` | `myledger/js/*` | `general_ledger`, voucher pages |
| Reports (10) | `reports/templates/reports/*` | `reports/js/*` | `daybook`, `comprehensive_sale`, … |
| Diary | `diary/templates/diary/diary.html` | `diary/js/*` | `diary:home` |
| Settings (7 tabs) | `configuration/.../company_config.html` | inline | `company_config` |
| Default accounts | `configuration/.../default_accounts.html` | inline | `default_accounts` |
| Invoice designer | `invoice_designer/.../designer.html` | `designer.js`, `document_printer.js` | `invoice_designer:designer` |
| Users / Roles / Permissions | `users/templates/users/*` | inline | `permissions`, … |

**Observation:** every operational screen is a *single page* that `extends
main.html`, loads one ES-module bundle, and talks JSON to a `@csrf_exempt`
`api/` endpoint. That is the pattern a Touch POS must copy — not a SPA, not
React, not a separate service.

---

## 8. Coding Style Conventions (match these exactly)

**Backend**

* App layout: `models.py`, `urls.py`, `views/` **package** (or `views.py` for
  small apps), `api/` (JSON endpoints), `services/` (pure logic),
  `selectors.py` (config/query helpers), `forms/`, `templates/<app>/`,
  `static/<app>/{css,js}/`
* Views: function-based, `@login_required`, `get_user_perms(request, 'code')`
  gate → `redirect('page_not_found')`
* APIs: `@csrf_exempt` + `@require_POST`/`@require_GET`, manual
  `json.loads(request.body)`, return `JsonResponse({'success': bool,
  'message': str, ...})`
* Tenant scope **always** from `request.user.userprofile.company/branch`
  (never from the POST body)
* Money mutation inside `transaction.atomic()`; numbering via
  `get_next_voucher`; accounting via `GledgLineDTO` + `create_gledg_entries`
* JSONB-ish extensibility preferred over new columns (`config_data`,
  `accounts_data`, `serial_fields_config`)

**Frontend**

* ES modules, zero frameworks, no bundler. Shared globals on `window`
  (`companyConfigurations`, `escapeHTML`, `app_constants`, `DocumentPrinter`,
  `showToast`)
* One module = one responsibility; DOM lookups pre-hoisted in
  `dom_elements.js` (`export const cartBody = ...`) instead of inline
  `querySelector` calls
* Event delegation on containers (`cartBody.addEventListener`), delegated
  `change`/`click`, keyboard shortcuts documented in button labels
  ("alt+d", "F3", "Ctrl+D")
* Rendering = template literals + `innerHTML` on `<tbody>`; user text passed
  through `window.escapeHTML`
* Per-page config registry objects (`window.SALE_CART_ROW_FIELDS`,
  `GlobalSearchModal.init([...])`)
* CSS: per-app `sale_page.css`, CSS variables (`--color-primary`,
  `--color-secondary`, `--bg-sidebar`), utility classes from a Tailwind build
  already in `templates/main.html`

**Naming**

* `header_*` / `row_*` prefixes on document fields
* `V_TYPE` 2-letter codes (`CR`, `CP`, `BR`, `BP`, `JV`, `INV`)
* `snake_case` for functions in JS too (`addToLocalCart`, `save_bill`,
  `New_bill` — mixed, but file must feel the same)
* Urdu parity fields (`prod_name_ur`, `*_ur`) — already everywhere, keep it

---

## 9. Restaurant Gap Analysis (what does not exist)

| Need | Current state | Gap |
|---|---|---|
| Order types (dine-in/takeaway/delivery/app) | none | no field anywhere on `Invoice` |
| Table / floor / area | none | no model |
| Waiter / steward | `Invoice.salesman` (free text), `UserProfile.role` | no "waiter" concept, no per-table assignment |
| Guest count / covers | none | no field |
| Kitchen order ticket | none | no `KOT`, no line status, no printer routing |
| Course / sequence / hold | none | no field |
| Add items after first KOT | edit = delete+reinsert whole bill | would re-print / re-post stock & ledger each time |
| Void a single item after KOT | negative qty requires `return_sale` perm and creates a return row | no void-reason, no manager approval trail |
| Split bill / split by item | none | no linkage table |
| Merge / transfer table | none | — |
| Delivery: phone, address, rider | `Accounts` has ADDRESS/MOBILE_NO; `Invoice.header_acc_code` | no rider, no dispatch state, no COD reconciliation |
| Online app orders (Foodpanda/Cheetay) | none | no app entity, no commission, no settlement, no app-order-number |
| Token number | `Vchno` can mint it | no place to store it on the bill |
| Tips / service charge | `header_msc_charges` is a blunt instrument | no dedicated fields, no staff tip pooling |
| Prepaid vs COD | `header_payment_mode` + paid amounts | no explicit "unpaid/pending" state, no credit-bill flag |
| Modifiers ("extra cheese", "no onion") | `row_notes` free text | no priced modifiers, no kitchen-readable options |
| Portions (Half/Full, Small/Large) | **`packing_mode` 1–4 + `pack_qty` + per-mode price/disc/uom** | surprisingly good fit — see blueprint §3 |
| Recipes / raw material depletion | none | `Inventory.bal_qty` is dish-level only |
| Menu-by-time (breakfast/lunch) | none | no availability window |
| Table turnover / hourly sales / rider cash report | none | no data to report on |

---

## 10. Risks & Traps Found While Reading (fix before/while molding)

1. **`AutoLogoutMiddleware` (1600 s idle)** will log out a Kitchen Display and
   waiter tablets. Needs a `path.startswith('/restaurant/kds')` exemption *or* a
   station-token session. Otherwise the KDS is unusable in a real shift.
2. **`Arrow`/`validate_license` gate on `sale_page`** (`@validate_license` in
   `sale/views.py`) — every new operational page must be added to whatever the
   license check allows, or it will bounce.
3. **`get_user_perms` requires `request.user.userprofile`** — new roles/pages
   must never be reachable by a user without a profile (raises `AttributeError`).
4. **`company_config.py` POST is hand-mapped** — new settings require edits
   there. Use the `serial_fields_config_json` blob pattern instead of 40 more
   `request.POST.get` lines.
5. **`Invoice` edit path reverses stock and rewrites rows.** If KOT is emitted
   from the invoice, every "add 1 coke" re-prints the ticket. ⇒ KOT must come
   from the order layer, with delta tracking.
6. **Print pipeline has two data sources** (`server` / `local`) — a restaurant
   KOT must work in `local` mode too (kitchen printer on the same PC).
7. **`print()` debug noise** in `sale/api/cart.py` (per-request timing prints) —
   fine for dev, do not copy into hot paths for the grid.
8. **`window.companyConfigurations` is loaded async** (`main.js`), and tiles may
   render before it lands. Existing screens read it lazily
   (`?.pos?.x !== false`). Keep that defensive style; listen to
   `companyConfigurationsLoaded` if a screen must wait.
9. **`Features` model** (`sale/models.py`) is a legacy per-user flag table
   (`pos_discount_per_item`, `pos_load_prv_bill`, `pos_disc_flat_limit`) that
   overlaps `CompanyConfiguration`. Don't extend it; route new flags to
   `CompanyConfiguration.config_data`.
10. **`business_type` is saved but never enforced.** `BUSINESS_TYPE_CHOICES`
    has no `restaurant`, and nothing in the codebase reads
    `general.business_type`. It is a placeholder waiting to drive the UI —
    that is our main hook (§ blueprint 5).

---

## 11. Where Restaurant Assumptions Collide with the Current Design

| Current assumption | Naive restaurant attempt | Correct move |
|---|---|---|
| "A sale is created complete and paid in one shot" | one bill per order, re-edited on every add | Order header lives before billing; bill created once at settle |
| "Barcode / code entry is the fastest input" | keep barcode-first POS for waiters | second screen: touch tile grid + table map |
| "packing_mode = carton/dozen/wholesale" | ignore it | **rename semantics via config**: mode 1 = Regular, 2 = Large, 3 = Half, 4 = Family — price/uom/factor fields already exist |
| "discount % is a POS privilege" | allow waiter to discount | already guarded by `max_row_discount_percent` / `max_total_discount_percent` — add a "manager PIN" action |
| "stock is decremented per invoice line" | decrement per KOT | keep deduction at bill time (`STOCK_OUT`), unless recipes are enabled |
| "customer = ledger account code" | create customers on the fly | reuse `myaccounts.Accounts` for credit/khata + delivery address book |
| "one payment, one mode" | split cash+card, part payment, udhaar | `header_cash_paid` / `header_bank_paid` / `header_change_amount` already support dual; add "amount due" |
| "one terminal = one cashier" | waiter + cashier + KDS | server-side order state (Phase 3) with `POSTerminal` as the station identity |

---

## 12. Bottom Line of the Audit

* The **financial + stock + printing + config layers are strong and reusable
  as-is**. There is no reason to fork `Invoice`, `Gledg`, `StockLot` or the
  designer.
* The **retail UX layer** (`sale/index.html` + `sale/js/*`) is barcode-first and
  bill-centric. It must stay untouched for retail/bakery tenants, and a
  **parallel restaurant screen** must be added next to it.
* The **only missing concepts** are: order lifecycle, order type, table,
  kitchen ticket, rider, online-app settlement, modifiers, tips.
  All of them can be added as a **new `restaurant` app + new document types +
  new config module** — i.e. additive, not invasive.
* `general.business_type` already exists and is currently unused: it is the
  natural switch to decide *which* POS screen a tenant gets.

👉 Continue to: [`02-restaurant-mold-blueprint.md`](02-restaurant-mold-blueprint.md)
