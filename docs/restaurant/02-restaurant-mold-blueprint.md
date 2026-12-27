# 02 — Restaurant Mold Blueprint (guidance only, no code)

> Companion to [`01-current-system-map.md`](01-current-system-map.md).
> **Nothing here has been implemented.** This is the decision document: what we
> build, in which order, reusing which existing parts, with the same coding
> style — and how every bit of it stays *configurable* so the same build still
> serves hardware stores, bakeries and grocery tenants.

---

## 1. Design Principles

1. **Never fork the money/stock engine.** `Invoice`, `Gledg`, `StockLot`,
   `StockLedger`, `Vchno`, `Accounts` stay the single source of financial truth.
   Restaurants get a *new layer on top*, not a parallel accounting system.
2. **Additive only.** `sale/` (retail POS) must keep working byte-identical for
   existing tenants. Restaurant UI is a **new app + new screens + new document
   types + new config module**.
3. **Same atoms, same style.** ES-module JS, `dom_elements.js`, `cart.js`,
   `payload.js`, `JsonResponse {'success','message'}`, `get_next_voucher`,
   `create_gledg_entries`, `window.companyConfigurations`, `SALE_CART_ROW_FIELDS`
   registry — reuse the *patterns*, copy the *shape*.
4. **Config-first, not code-first.** Every restaurant behaviour (which order
   types exist, does it need a table, is it prepaid, which printer gets the KOT,
   is there a token) must be a **setting**, not an `if` in Python. A bakery
   tenant should be able to switch on "Takeaway only" and get the same screen.
5. **Offline is normal.** Wi-Fi in a Pakistani kitchen dies. KOT printing must
   survive without the server (`data_source: 'local'`, IndexedDB queue).
6. **Urdu parity.** `prod_name_ur` exists on `Inventory` and receipt templates
   support Nastaleeq. Menu tiles + KOT must show/print both.

---

## 2. The One Architecture Decision That Matters: Where Does an Order Live?

An order in a restaurant exists **before** it is a bill, and it mutates
(add items, void item, move table) **after** it is already been sent to the
kitchen. `Invoice`'s flush-document design (delete + reinsert, single row per
line, no status column) cannot carry that without consequences.

### Option A — `Order` owns the pre-bill life, `Invoice` stays the bill ✅ recommended

```
Order (OPEN) ──< OrderLine (status: NEW / SENT / PREPARING / READY / SERVED / VOID)
   │  order_type, table, covers, waiter, customer phone, rider, token
   │  totals, service_charge, delivery_fee, tip, discount
   │
   ├─ KOT #1  (lines with sent_qty)   → kitchen printer / KDS
   ├─ KOT #2  (delta lines only)      → kitchen printer / KDS
   │
   └─ SETTLE ──► Invoice (bill_no from Vchno 'INV')  + Gledg + STOCK_OUT
                  Order.status = BILLED / PAID, Order.bill_no = <bill_no>
```

* Retail reports, invoice designer, daybook, P&L **keep working untouched**.
* Re-printing a bill = existing `get_bill`; re-printing a KOT = designer.
* Stock/COGS is posted **once**, at billing (matches existing
  `LAST_PUR_PRICE` / `STOCK_OUT` path).
* Cost: one new table pair + one conversion service.

### Option B — Add `order_type`/`table`/`status` columns to `Invoice`

Cheap for the first demo, expensive forever: every KOT forces a full
delete+reinsert of the bill row set (already the edit path), `header_total_items`
constraint fights partial states, and every existing report needs a
`WHERE status='billed'` guard. ❌ Not recommended.

### The low-risk bridge for Phase 1 (important)

Before the full `Order` table exists, ship the touch POS with:

* cart parked **per table** in IndexedDB (same store style as `salecart`),
* a tiny `restaurant.PosOrderMeta` row written **alongside** the invoice
  (`bill_no` → order_type, table, covers, phone, rider, token, app order no),
* billing through the **existing** `POST /sale/api/save_bills/` with zero
  changes to `Invoice`.

`PosOrderMeta` later becomes the join between `Order` and `Invoice`, so **no
data is thrown away**. This lets us demo a working restaurant POS in Phase 1
without touching accounting at all.

---

## 3. What We Do **Not** Build (reuse map)

| Restaurant need | Reuse | Change needed |
|---|---|---|
| Dish / menu item | `inventory.Inventory` | none (maybe `is_menu_item`, `menu_section` proxy fields in Phase 6) |
| Menu section | `ItemCategory` / `ItemSubCategory` | none |
| Portion (Half/Full/Small/Large) | `packing_mode` 1–4 + `base_price/carton_price/dzn_price/ws_price` + `pack_qty` + `*_uom` + `*_disc_per` | **relabel via config only** (`pos.portion_labels: {1:"Regular",2:"Large",3:"Half",4:"Family"}`) |
| Customer (phone/address) | `myaccounts.Accounts` (`ACC_NAME`, `MOBILE_NO`, `ADDRESS`) via `Invoice.header_acc_code` | optional "quick customer" modal reusing `quick_accounts` |
| Credit / udhaar | existing ledger (Dr AR, Cr Sales) | a "bill not paid" flag + AR report already exists |
| Cashier / terminal | `POSTerminal`, `UserProfile.terminal` | none |
| Waiter | `Invoice.salesman` (text) + `UserProfile` | add `restaurant.waiter` or reuse `user.username`; assign to table session |
| Money movement | `Gledg` + `GledgLineDTO` + `create_gledg_entries` | new V_TYPE codes if needed (e.g. `TS` tip) or reuse `CR`/`CP` |
| Numbering | `Vchno` + `get_next_voucher` | new counters `KOT`, `TKN`, `DLV` |
| Printing | `invoice_designer` | new `DocumentType.KOT` / `TOKEN` / `RIDER_SLIP` + builders |
| Search | `mysearch` `GlobalSearchModal` + pipelines | new per-app config |
| Grid/tile caching | `indexdb_crud.js` (`inventory` store) | new store `menu` / `ordercart` |
| Settings | `configuration` + `config_data` JSON | new `restaurant` module + POST blob |
| Report shell | `global_table.html` + pdf/excel | new views only |
| Reminders (rider cash, app settlement) | `diary` | optional link by `acc_code` |

---

## 4. New App: `apps/restaurant`

Same anatomy as existing apps:

```
apps/restaurant/
├── __init__.py  apps.py  models.py  urls.py  admin.py
├── selectors.py                     # config helpers (mirror configuration/selectors.py)
├── services/
│   ├── order_engine.py              # create order, add lines, void, move/merge table
│   ├── kot_engine.py                # delta computation, ticket build, station routing
│   ├── settle.py                    # Order → Invoice (calls existing save_bill logic)
│   ├── delivery.py                  # dispatch, rider assignment, COD
│   ├── online_apps.py               # Foodpanda/Cheetay order intake + settlement
│   └── menu_builder.py              # tiles: category → items → modifier groups
├── api/
│   ├── order_crud.py                # create/add/void/transfer (JsonResponse style)
│   ├── kot_crud.py                  # print/void/ready
│   ├── settle_api.py                # bill + payment
│   ├── table_api.py                 # floor state, merge/split
│   └── menu_api.py                  # grid data, search, quick buttons
├── views/
│   ├── touch_pos.py  table_map.py  kds.py  dispatch.py  orders_inbox.py
├── forms/                           # only if a real form is needed
├── templates/restaurant/
│   ├── touch_pos.html  table_map.html  kds.html  dispatch.html  orders_inbox.html
│   └── includes/{order_bar.html, modifier_sheet.html, tender_pad.html, kot_slip.html}
└── static/restaurant/
    ├── css/{touch_pos.css, table_map.css, kds.css}
    └── js/
        ├── config/{constants.js, menu_grid.js, global_search_modal.js}
        ├── dom_elements.js
        ├── menu_grid.js        # tiles render + filter + pagination
        ├── cart.js             # IndexedDB store 'restaurant_carts' (per table!)
        ├── modifiers.js        # modal sheet, price deltas
        ├── payload.js          # buildOrderPayload / buildSettlePayload
        ├── order_crud.js       # save order, send KOT, void
        ├── bill_crud.js        # settle → /sale/api/save_bills/
        ├── helper_func.js      # totals, toasts, tender helpers
        ├── table_map.js  kds.js  dispatch.js
        └── vendor/qz/qz_tray.js   (reuse file from sale)
```

Register in `INSTALLED_APPS`, add `path('restaurant/', include('apps.restaurant.urls'))`,
add a permission-gated "Restaurant" block in `templates/main.html`, add the
permissions to the `post_migrate` list in `apps/myglobal/signals.py`.

---

## 5. Model Spec (concise, in the house style)

> All models: `company` + `branch` FKs, `dateent`/`updated_at`, plain
> `CharField`/`DecimalField`, JSON for extension. No fancy inheritance.

### 5.1 Order types as **data**, not choices

```
RestaurantOrderType
  company, branch
  code                # 'DINE_IN', 'TAKEAWAY', 'DELIVERY', 'ONLINE_APP', 'PHONE_PRE', 'CATERING'
  name, name_ur
  requires_table      bool
  requires_customer   bool      # name/phone at minimum
  requires_address    bool
  requires_rider      bool
  prepay_required     bool      # takeaway/app default true
  allow_credit        bool      # udhaar
  uses_token          bool
  token_series        # 'TKN'
  service_charge_pct  decimal
  delivery_fee_default decimal
  rider_commission_pct decimal
  app_commission_pct  decimal    # online apps
  kot_station_default # → KitchenStation
  sales_account_code, receivable_account_code
  sort_order, is_active
  settings            JSON      # future knobs without a migration
```

Seeded per company on first visit of Settings (idempotent, like
`signals.create_default_data`). Nothing in the code hardcodes "dine-in".

### 5.2 Floor

```
RestaurantArea       company, branch, name ('Family Hall', 'AC', 'Rooftop', 'Garden')
RestaurantTable      area FK, name ('T1'), seats int, shape ('round'|'square'|'rect'),
                     x, y, w, h            # floor-plan coordinates (drag in editor)
                     is_active, sort_order
TableSession         table FK, order FK→restaurant.Order (nullable), guests int,
                     waiter (FK user, null), opened_at, closed_at, status
```

Merge = `TableSession` points several tables to one `Order` (M2M
`Order.tables`), or `Order.parent_order` for joined tickets. Keep it a JSON
`linked_tables` list in Phase 3 if we want zero migrations.

### 5.3 Stations (multi-printer kitchens — very common in PK)

```
KitchenStation       name ('Kitchen', 'BBQ / Tandoor', 'Beverages', 'Bakery'),
                     printer_name (QZ), page_type, is_kds bool, sort_order
MenuRouting          category/subcategory FK → station FK   (or station per item)
```

### 5.4 The order

```
Order
  company, branch, posterminal
  order_no            # Vchno 'ORD' (or reuse bill_no only at settle)
  order_type FK
  status              # OPEN → SENT → PARTIALLY_SERVED → SERVED → BILLED → PAID
                      #       → CANCELLED (no bill), VOID
  table FK null, tables JSON (merged ids), area FK null
  guests int null
  waiter FK user null, cashier FK user null
  customer FK Accounts null, customer_name, customer_phone, customer_address
  rider FK Rider null, dispatched_at, delivered_at
  online_app FK OnlineApp null, app_order_no
  token_no int null
  # money (mirrors Invoice header names so the converter is 1:1)
  subtotal, discount_pct, discount_amt, service_charge_amt, delivery_fee,
  tax_pct, tax_amt, tip_amt, round_off, total, paid_amt, due_amt
  bill_no int null          # ← set when settled (links to Invoice.bill_no)
  notes, cancel_reason
  dateent, updated_at, opened_by, closed_by
  settings JSON

OrderLine
  order FK, line_no
  inv_id int, prod_name, prod_name_ur, category
  qty, rate, packing_mode (portion), uom, pack_qty
  modifiers JSON   # [{group:'Add-ons', name:'Extra Cheese', price:50}]
  row_discount_pct, row_discount_amt, row_total
  notes            # 'no onion', 'extra spicy'  → prints on KOT
  status           # NEW, SENT, PREPARING, READY, SERVED, VOID
  sent_qty         # how much already went to kitchen (delta KOT math)
  void_reason, void_by, void_at
  course           # 'starter' | 'main' | 'dessert'  (hold / fire by course)
  seat_no          # split-by-seat support
  kot_ref          # last KOT number that included this line
  is_complimentary bool, comp_approved_by
```

### 5.5 Kitchen

```
KotTicket
  company, branch, order FK, kot_no (Vchno 'KOT'), station FK
  status ('QUEUED','ACK','PREPARING','READY','SERVED','VOID')
  printed_at, ack_at, ready_at, void_reason
  reprint_count, created_by
KotTicketLine
  ticket FK, order_line FK, inv_id, prod_name, qty, notes, modifiers text
```

### 5.6 Delivery & online apps

```
Rider              company, branch, name, phone, cnic, vehicle, is_active,
                   acc_code (cash-in-hand account), commission_pct
RiderSettlement    rider FK, date, cash_collected, orders_count, commission_amt,
                   deposited_amt, voucher_vno (Gledg 'CP'/'CR'), status
OnlineApp          company, branch, name ('Foodpanda','Cheetay'),
                   commission_pct, acc_code (receivable), is_active
OnlineAppSettlement app FK, period_from, period_to, gross_sales, commission_amt,
                   net_receivable, voucher_vno, status
```

### 5.7 Modifiers (priced add-ons)

```
ModifierGroup   company, branch, name ('Add-ons', 'Spice Level', 'Drink Size'),
                min_select, max_select, is_required, sort_order
ModifierOption  group FK, name, name_ur, price_delta, is_default, sort_order
ModifierLink    group FK → category / item (M2M or simple FK) 
```

Stored on the line as **JSON** (`OrderLine.modifiers`) — no join at print time,
no migration when a restaurant invents a new question.

### 5.8 Bridge (Phase 1 only)

```
PosOrderMeta   bill_no (unique), order_type FK/code, table_name, guests,
               customer_phone, rider_name, token_no, app_name, app_order_no,
               order FK null (set in Phase 3), company, branch, dateent
```

---

## 6. Semantic Remap (this is the "mold" in one table)

| Existing thing | Retail meaning | Restaurant meaning | How |
|---|---|---|---|
| `Inventory` row | product | **menu item / dish** | same table, filter by category used as "Menu Section" |
| `ItemCategory` | product category | **menu section** (Karahi, BBQ, Drinks, Dessert) | same |
| `packing_mode` 1–4 | base / carton / dozen / wholesale | **Regular / Large / Half / Family** | `pos.portion_labels` config + `pos.show_portion_selector` |
| `pack_qty` | carton factor | portion multiplier (should be **1** for food) | set 1; keep for bakery tenants |
| `base_price` | retail price | menu price | same |
| `bal_qty` | stock on hand | dish stock (only if tracked) / –1 for unlimited | `inventory.allow_negative_stock` + `pos.untracked_items` |
| `Invoice.salesman` | salesperson | **waiter** | same column |
| `Invoice.header_acc_code` | customer | **customer / delivery account** | same |
| `Invoice.header_acc_code` default `112000001` (cash client) | walk-in | **walk-in / cash customer** | same |
| `Vchno 'INV'` | bill counter | bill counter | same |
| `Quotation` → `Invoice` | quote → bill | **Order → Bill** (same idea) | copy `header_quo_con_no/by` pattern (`order_no`) |
| `mysearch` picker | product lookup | dish lookup + barcode for bottled drinks | same |
| `section` in nav | Modules | + **Restaurant** group | `main.html` |

---

## 7. Scenario Matrix — flows the system must support

### 7.1 Core four (your table, expanded)

| | **Dine-in** | **Takeaway / Parcel** | **Delivery (own rider)** | **Online app** |
|---|---|---|---|---|
| Must select/enter | **Table** (guest count + waiter optional) | nothing (name/phone optional) | **phone, name, address, rider** | **app name + app order no** |
| Order type config | `requires_table=1`, prepay=0, token=0 | `requires_table=0`, prepay=1, token=1 | `requires_address=1`,`requires_rider=1`, prepay optional | `requires_customer=1`, `app_commission` |
| Flow | Order → KOT → add more items → **bill** → pay | Order → **pay** → KOT → token → hand over | Order → KOT → **dispatch** → collect cash *or* prepaid | Order → KOT → give to rider → settle with app later |
| Kitchen timing | KOT before payment | payment before KOT (fast food) | KOT → dispatch timer | KOT → handover timestamp |
| Stock posting | at bill | at bill | at bill | at bill |
| Ledger | Dr Cash/Bank, Cr Sales (+service charge) | same, no service charge | Dr Cash (COD) or Dr AR (prepaid card) + delivery fee income | Dr **App receivable**, Cr Sales; commission = Dr expense |
| Documents printed | KOT (station), Bill | **Token slip** + KOT + Bill | KOT + rider slip + Bill | KOT + app slip + Bill |
| Open item | move table, merge, split, void after KOT | token recall list | rider cash sheet | monthly settlement statement |

### 7.2 Pakistani realities to also support (same engine, different config)

| Scenario | Order type config | Extra notes |
|---|---|---|
| **Phone pre-order** ("1 kg biryani 8 baje") | `PHONE_PRE`, prepay partial, `scheduled_for` datetime | needs a "scheduled orders" list + reminder via `diary` |
| **Advance / catering / degh order** | `CATERING`, `requires_customer`, deposit, `scheduled_for` | deposit → Gledg 'CR' advance; balance at pickup |
| **Family hall vs AC vs rooftop** | not an order type — it's `RestaurantArea` | reports by area |
| **Counter / QSR self-service** | `COUNTER`, `prepay=1`, `uses_token=1`, no table | default for bakery tenants |
| **Home delivery by own bike + Bykea/InDrive** | `requires_rider=1`, third-party rider = free-text rider | rider commission only for own riders |
| **Udhaar / khata (regular customer)** | `allow_credit=1` on order type | Dr AR; AR report already exists |
| **Complimentary / owner's table** | `is_complimentary` per line + approval perm | posts Cr Sales with 0 cash; cost still captured |
| **Staff meal** | same as complimentary, separate account | optional |
| **Bill split by item / by seat** | `OrderLine.seat_no` + split UI | creates 2 invoices from 1 order (link both to `order_no`) |
| **Two tables merged for a party** | `Order.tables` JSON | one bill, two tables freed together |
| **Item transfer between tables** | `order_engine.move_line()` | KOT "MOVE" slip optional |
| **Void after KOT (item already cooking)** | permission `void_kot` + reason + manager PIN | never touches Gledg; may raise a "wastage" record (optional `sale/waste.py` exists) |
| **Half-plate pricing** | portion mode = 3 (`Half`) with `base_price` variant | already supported via packing modes |
| **Punjab/PRA food tax + 5–10% service charge** | `tax_pct` (per bill) + `service_charge_pct` (per order type) | both already have analogous fields (`header_gst_percent`, `header_msc_charges`) |
| **Round-off to nearest Rs 5** | `pos.round_off_step` | small addition to payload math |
| **Tips on card** | `tip_amt` + tip account | Gledg line to staff payable account |
| **Reorder / "same as last time" by phone** | lookup `Order` by phone | Phase 4 nicety |

### 7.3 Status machine (single source of truth for UI + KDS + reports)

```
Order:    OPEN ──send KOT──► SENT ──► PARTIALLY_SERVED ──► SERVED ──► BILLED ──► PAID
            │                   │                          │
            └──cancel──► CANCELLED        └──void all──► CANCELLED
OrderLine: NEW ─► SENT ─► PREPARING ─► READY ─► SERVED
              └─► VOID (reason, by, at)

KOT:      QUEUED ─► ACK ─► PREPARING ─► READY ─► SERVED
                      └─► VOID (reason)
Table:    FREE ─► OCCUPIED ─► BILL_PRINTED ─► CLEANING ─► FREE
```

Rules to encode once in `services/order_engine.py`:

* KOT only carries lines where `sent_qty < qty` (delta). Never re-send billed qty.
* Editing qty upward after KOT → new delta KOT. Editing downward → "void qty"
  record on the next KOT (marked **CANCEL**).
* Settling only allowed from `SENT` / `PARTIALLY_SERVED` / `SERVED` (and OPEN if
  the order type doesn't use KOT, e.g. drinks-only counter).
* Voiding a whole order before any KOT = delete (no numbering consumed).

---

## 8. Touch POS Screen — design guidance

### 8.1 Layout (1024×768 → 1920×1080, finger-first)

```
┌───────────────────────────────────────────────────────────────────────────┐
│ ORDER #A-14  DINE-IN │ T-07 · 4 guests · Waiter: Ali │ OPEN 12:41        │  ← order bar
├──────────────┬──────────────────────────────────────────┬─────────────────┤
│ MENU RAIL    │  TILE GRID (6 × 4 = 24 large tiles)      │  CURRENT ORDER  │
│ ▸ Karahi     │  ┌──────┐ ┌──────┐ ┌──────┐ ┌──────┐    │ 2× Chicken Krhi │
│ ▸ BBQ        │  │ img  │ │ img  │ │ img  │ │ img  │    │ 1× Naan         │
│ ▸ Fast Food  │  │Chicken│ │ Mutton│ │ Nihari│ │ Biryani│  ├─────────────────┤
│ ▸ Drinks     │  │Karahi │ │Karahi │ │      │ │       │  │ Subtotal  2,450 │
│ ▸ Dessert    │  │ 1450  │ │ 2100  │ │ 950   │ │ 480   │  │ Disc  (-) 100   │
│ ▸ Deals      │  └──────┘ └──────┘ └──────┘ └──────┘    │ Svc 5%    117   │
│              │  [🔍 search]  [⌨ code]  [📷 barcode]    │ Tax 16%   394   │
│  ── quick ── │                                          │ TOTAL   2,861   │
│  T1 T2 T3 T4 │  …paged 24 at a time, swipe / arrows     ├─────────────────┤
│              │                                          │ [SEND KOT]      │
│              │                                          │ [HOLD][BILL]    │
│              │                                          │ [Print] [Pay]   │
└──────────────┴──────────────────────────────────────────┴─────────────────┘
```

### 8.2 Interaction rules (copy the retail POS's discipline)

* **Tile tap** = add 1 (or open **modifier sheet** if the item has modifier
  groups or portions). Long-press = qty keypad. Tap same tile again = qty+1
  (identical to `multiline.checked === false` behaviour in `cart.js`).
* **Bottom action bar** always shows the four primary verbs, each ≥ 64 px:
  `SEND KOT` · `HOLD / PARK` · `BILL` · `PAY`, with keyboard aliases
  (`F5`, `F6`, `F7`, `F8`) exactly like existing `alt+d`, `F3`, `Ctrl+D` hints.
* **Search never blocks the grid.** `GlobalSearchModal` (F3) on top; barcode
  input stays available for bottled drinks (reuse `scan_barcode`).
* **No free-text rate editing for waiters** unless
  `pos.allow_to_decrease_price` (already exists) — price tampering is the #1
  fraud vector in restaurant POS.
* **Tender pad** with big note buttons (`pos.quick_tender_buttons:
  [100,500,1000,5000]`) → auto change amount (already computed in `payload.js`).
* **Offline banner**: reuse `indexdb_crud.js` queue; KOT prints locally.

### 8.3 Data source for tiles (fast + offline)

`GET /restaurant/api/menu-grid/?category=<id>&q=<text>`

```json
{ "success": true,
  "categories": [{"id": 3, "name": "BBQ", "name_ur": "بار بی کیو", "count": 12}],
  "items": [
    {"inv_id": 101, "prod_name": "Chicken Karahi", "prod_name_ur": "چکن کڑاہی",
     "category": "Karahi", "tile_color": "#f59e0b",
     "thumb": "/media/items/1/1/101.webp",
     "base_price": 1450, "carton_price": 2800, "mode_labels": {"1":"Full","2":"Family"},
     "has_modifiers": true, "station": "Kitchen", "is_available": true}
  ]}
```

* Response cached in IndexedDB store `menu` (same pattern as `inventory` store in
  `indexdb_crud.js`) → grid renders with zero network on Wi-Fi loss.
* Images: `Inventory.prod_picture_thumb` (150×150 webp) already exists, generated
  by `inventory/services/image_service.py`. No new image pipeline needed.
* Availability: `active`, `is_deleted`, `bal_qty > -allowed` or
  `pos.untracked_items` (food is usually untracked).

### 8.4 Cart storage — **per table**, not one global cart

Today `cart.js` uses a single IndexedDB store `salecart`. Restaurant needs:

```
store 'restaurant_carts'   key = cart_key
cart_key = "T07" | "TAKEAWAY-3" | "DLV-9" | "APP-FP-88213"
```

So a waiter can park table 3, take table 7, and come back. `HOLD` writes the
cart, `RESUME` reads it. Phase 3 replaces this with server-side `Order` rows for
multi-terminal truth (two waiters, one table) — the UI stays identical.

---

## 9. KOT & KDS

**KOT generation** (`services/kot_engine.py`):

1. Take order lines where `qty > sent_qty` (delta), group by `KitchenStation`
   (via category routing), one ticket per station (`kot_no` from `Vchno('KOT')`).
2. Print via `invoice_designer` with `document_type = kot` and
   `data_source='local'` for offline, `payload = build_kot_data(order, ticket)`.
3. Mark `sent_qty`, line `status='SENT'`, order `status='SENT'`.
4. **No Gledg, no stock** at KOT time.

**KOT slip content:** outlet name, `KOT #`, order # / table, waiter, time,
qty × item (+ portion), notes ("no onion") in **bold/large**, modifiers,
"**CANCEL**" banner for void tickets. 80 mm thermal.

**KDS** (`/restaurant/kds/`): poll `?since=<ts>` every 3–5 s (no websockets —
matches the no-build-step stack). Big cards per ticket, color by age
(green < 5 min, amber 5–10, red > 10), buttons `ACK` / `READY` / `SERVED`.
Filter by station. ⚠️ Must bypass `AutoLogoutMiddleware` (see audit §10.1).

---

## 10. Delivery, Rider & Online App Settlement

**Dispatch board** (`/restaurant/dispatch/`): columns
`NEW → COOKING → READY → ASSIGNED → PICKED → DELIVERED → SETTLED`, per-rider
cash badge (cash collected − deposited), phone-call link (just `tel:` links),
"assign rider" dropdown from `Rider`.

**Money rules**

| Event | Gledg |
|---|---|
| COD delivery billed | Dr Cash-in-Hand(Rider) / Cr Sales + Cr Delivery fee income |
| Prepaid delivery | Dr Cash(Bank/Online) / Cr Sales |
| Rider hands cash to cashier | Dr Cash / Cr Cash-in-Hand(Rider) — voucher `CP`/`CR` |
| Rider commission | Dr Delivery expense / Cr Cash |
| Online app order billed | Dr **App Receivable** / Cr Sales |
| App commission (monthly) | Dr Commission expense / Cr App Receivable |
| App pays net receivable | Dr Bank / Cr App Receivable |

**Rider cash sheet** = one screen listing orders per rider per day with
`collected`, `deposited`, `difference`, plus a "close day" button that creates a
single voucher. This is the #1 cash-leak area in Pakistani delivery operations;
do not skip it.

---

## 11. Making It Configurable in Settings (the part you asked for specifically)

### 11.1 Business type → POS screen routing

Extend `BUSINESS_TYPE_CHOICES` in `configuration/selectors.py`:

```python
BUSINESS_TYPE_CHOICES = [
    ('hardware_store', 'Hardware Store'),
    ('garments', 'Garments'),
    ('laptops', 'Laptops'),
    ('mobile', 'Mobile'),
    ('electric_store', 'Electric Store'),
    ('bakery', 'Bakery / Confectionery'),
    ('grocery_store', 'Grocery Store'),
    ('restaurant', 'Restaurant (Dine-in)'),
    ('cafe', 'Café / Coffee Shop'),
    ('fast_food', 'Fast Food / QSR'),
    ('pizza', 'Pizza / Burger Chain'),
    ('bbq', 'BBQ / Karahi'),
    ('catering', 'Catering / Degh Orders'),
    ('pharmacy', 'Pharmacy'),          # was the original MedSoft vertical
    ('superstore', 'Super Store'),
]
```

`general.business_type` → decides the default `pos.pos_mode` and seeds the
default order types + areas + stations. **Nothing is hardcoded per business**;
the type only picks sensible defaults the owner can then override.

### 11.2 New config module (proposal — exact JSON shape)

```json
{
  "pos": {
    "pos_mode": "table_map",
    "pos_mode_choices": ["classic_code", "touch_grid", "table_map", "hybrid"],
    "touch_grid_columns": 6,
    "touch_grid_show_images": true,
    "touch_grid_tile_height": 96,
    "touch_grid_default_category": null,
    "portion_labels": { "1": "Regular", "2": "Large", "3": "Half", "4": "Family" },
    "show_portion_selector": true,
    "allow_rate_edit": false,
    "quick_tender_buttons": [100, 500, 1000, 5000],
    "enable_tips": true,
    "round_off_step": 1,
    "untracked_items": true,
    "require_manager_pin_discount": true,
    "require_manager_pin_void": true,
    "service_charge_percent": 5,
    "service_charge_taxable": true,
    "default_page_size": "thermal_80",
    "default_direct_print_checked": true
  },

  "restaurant": {
    "enabled": true,
    "kot_enabled": true,
    "kot_document_page_type": "thermal_80",
    "kot_print_copies": 1,
    "kot_print_on_save": true,
    "kot_include_urdu": true,
    "kot_show_notes_bold": true,
    "kds_enabled": true,
    "kds_poll_seconds": 5,
    "kds_warn_minutes": 5,
    "kds_late_minutes": 10,
    "table_map_enabled": true,
    "table_require_covers": false,
    "table_require_waiter": false,
    "table_auto_free_after_bill": true,
    "token_enabled": true,
    "token_series": "TKN",
    "token_reset_daily": true,
    "delivery_enabled": true,
    "delivery_fee_default": 150,
    "rider_commission_percent": 5,
    "online_apps_enabled": true,
    "order_types": {
      "DINE_IN":    { "name": "Dine-in",     "requires_table": true,  "prepay": false, "token": false, "service_charge": true  },
      "TAKEAWAY":   { "name": "Takeaway",    "requires_table": false, "prepay": true,  "token": true,  "service_charge": false },
      "DELIVERY":   { "name": "Delivery",    "requires_table": false, "prepay": false, "token": false, "requires_address": true, "requires_rider": true },
      "ONLINE_APP": { "name": "Online App",  "requires_table": false, "prepay": true,  "token": false, "requires_app_order_no": true },
      "PHONE_PRE":  { "name": "Phone Order", "requires_table": false, "prepay": false, "scheduled": true },
      "CATERING":   { "name": "Catering",    "requires_table": false, "prepay": false, "scheduled": true, "deposit": true }
    }
  },

  "general": {
    "business_type": "restaurant",
    "show_urdu_on_screens": true
  }
}
```

**How to persist it without bloating `company_config.py`:**
follow the `serial_fields_config_json` precedent — post the whole
`restaurant` block as **one JSON string** field
(`restaurant_config_json`) and merge it in the view. One new POST line instead
of forty.

### 11.3 Settings UI

Add **one tab** to `company_config.html`: `Restaurant / Touch POS`
(`<button class="erp-tab-btn" onclick="switchTab('tab-restaurant')">`), placed
after *POS*, with cards:

1. **Business & Mode** — business_type (already there), `pos_mode` radio
2. **Touch Grid** — columns, images, tile height, portion labels, rate-edit lock
3. **Order Types** — repeatable rows (name, flags, service charge %, prepay,
   token, delivery fee) writing into `restaurant.order_types`
4. **Kitchen** — KOT on/off, page size, copies, stations table, KDS timings
5. **Tables** — enable, require covers/waiters, reset behaviour, area list
6. **Delivery & Apps** — fee, rider commission, app list with commission %
7. **Tender & Taxes** — quick tender buttons, tips, service charge, round-off,
   food tax %

Everything renders from `config.restaurant.*` / `config.pos.*` which the template
already receives (`context['config']`).

### 11.4 How this makes the build multi-business

| Tenant type | `pos_mode` | What they see |
|---|---|---|
| Hardware / garments / grocery | `classic_code` | today's POS exactly (zero change) |
| Bakery / sweets / fast food | `touch_grid` | tile grid, no tables, token ON, prepay ON |
| Café / restaurant / BBQ | `table_map` | floor plan → grid → KOT → bill |
| Superstore | `hybrid` | code entry + tiles side by side |
| Catering | `touch_grid` + `scheduled` | advance orders list |

Same code paths, same database, different settings. **That is the mold.**

---

## 12. Permissions to Add (`apps/myglobal/signals.py`)

```
module: restaurant
  take_order             Place / edit an order
  send_kot               Send items to kitchen
  void_kot               Void a sent item (needs reason + PIN)
  settle_bill            Convert order to invoice and take payment
  apply_discount         Apply discounts beyond configured caps
  mark_complimentary     Comp a line / table
  manage_tables          Floor plan + merge/split/transfer
  manage_kitchen         Stations, routing, KDS settings
  view_kitchen_display   Access the KDS screen
  assign_rider           Dispatch and rider assignment
  close_rider_cash       Post rider cash settlement voucher
  settle_online_apps     Post app settlement + commission
```

Gate nav in `templates/main.html` with `{% if 'take_order' in user_perm_codes %}`.

---

## 13. Reports to Add (`apps/reports/`)

Reuse `partials/global_table.html` + `render_to_pdf`/`render_to_excell`, the
column-dict style of `comprehensive_sale.py`:

1. **Sales by order type** (dine-in / takeaway / delivery / app) — today the
   biggest missing number in every Pakistani restaurant.
2. **Hourly / day-part sales** (lunch vs dinner rush) — `TruncHour` already used
   in `dashbaord/views.py`.
3. **Item-wise menu engineering** (stars / plough-horses / dogs) using existing
   `item_wise_profit_and_loss`.
4. **Table turnover / average cover** (covers ÷ tables ÷ open hours).
5. **Waiter performance** (sales, avg ticket, voids) — `Invoice.salesman` exists.
6. **Void & complimentary audit** (who, when, why).
7. **Rider cash reconciliation** (collected / deposited / difference).
8. **Online app reconciliation** (gross, commission, net, received, gap).
9. **KOT time report** (order → KOT → ready minutes) for kitchen staffing.

---

## 14. Build Plan (phased, each phase shippable)

### Phase 0 — Freeze & prepare (0.5 week)
- Confirm §15 open questions with you.
- Add `business_type` values, permissions, nav placeholder, `restaurant` config
  module keys **with defaults only** (no UI yet).
- No schema change yet.

**Acceptance:** existing POS behaves identically; `/restaurant/` returns 404-not-yet.

### Phase 1 — Touch POS (grid) that bills through today's engine (1.5–2 weeks)
- New screen `touch_pos.html` + `menu_grid.js` + `cart.js` (per-table IndexedDB)
  + `modifiers.js` + `payload.js` + `bill_crud.js`.
- `GET /restaurant/api/menu-grid/`, `POST` settle → **existing**
  `/sale/api/save_bills/`.
- `PosOrderMeta` written after a successful bill (order type / table / covers /
  phone / token).
- Settings tab: *Touch Grid* + *Order Types* only.
- Receipt prints through the existing designer; add order type + table + token
  lines to a **new** `pos_invoice_restaurant` template variant (leave the old one
  untouched).

**Acceptance:** a cashier can run a full day of takeaway + dine-in on tiles,
receipts and ledger identical in shape to today's bills; retail POS untouched.

### Phase 2 — KOT + KDS (1–1.5 weeks)
- `kot_engine.py`, `DocumentType.KOT` + `build_kot_data()`, station routing,
  KDS screen with polling, delta KOT on "add items", CANCEL slip on void.
- Settings: Kitchen card, station table.

**Acceptance:** dine-in flow Order → KOT → add items (delta KOT) → bill works
end-to-end; KOT survives network loss.

### Phase 3 — Order lifecycle + tables (2 weeks)
- `Order`/`OrderLine`/`Area`/`Table`/`TableSession`, `order_engine.py`,
  floor plan screen (drag positions), merge/split/transfer, server-side cart for
  multi-terminal.
- `PosOrderMeta` links to `Order`.

**Acceptance:** two terminals, one floor, no lost tickets; table status visible
from any till.

### Phase 4 — Delivery, riders, online apps (1.5–2 weeks)
- `Rider`, `RiderSettlement`, `OnlineApp`, `OnlineAppSettlement`, dispatch board,
  token screen, COD voucher, app inbox + settlement statement.

**Acceptance:** rider cash sheet reconciles to the rupee; app settlement posts
commission + receivable.

### Phase 5 — Reports & polish (1 week)
- The nine reports, dashboard cards, Urdu on tiles/KOT, receipt variants.

### Phase 6 — Optional / later
- Recipes & raw-material depletion (`BillOfMaterials` → `STOCK_OUT` on components),
  menu-by-time availability, loyalty/phone lookup, online ordering web page,
  self-order QR menu.

---

## 15. Open Questions I Need Answered Before Phase 1 Coding

1. **Scope of first release** — is Phase 1 (touch grid + bill, no tables/KOT)
   acceptable as a demo, or must the very first screen already include tables?
2. **Multi-terminal?** Will a waiter tablet and a cashier PC both run against one
   DB (→ Phase 3 must come earlier), or is it a single all-in-one touch PC?
3. **Portion strategy** — repurpose `packing_mode` (Regular/Large/Half) as
   proposed, or create separate `Inventory` rows per portion (e.g. "Karahi Half"
   / "Karahi Full")? (Recommend packing_mode: fewer rows, one menu tile.)
4. **Dish stock** — is stock tracked per dish (rare), per raw material (needs
   recipes), or "untracked, always available" (most common)?
5. **KOT printers** — one printer or per-station (Kitchen / BBQ / Drinks)? USB via
   QZ Tray or network (IP) printers?
6. **Online apps** — only Foodpanda, or also Cheetay/others? Do you need manual
   entry of app orders, or a later API/CSV import?
7. **Tax** — fixed GST % per bill, or Punjab Restaurants tax slabs? Service
   charge taxable or not?
8. **Existing tenants** — are there live bakery/grocery users whose screens must
   not change? (Determines how strictly we keep `sale/` frozen.)

---

## 16. Summary in Five Lines

1. Keep `Invoice` / `Gledg` / `StockLot` / `Vchno` / `invoice_designer` exactly as
   they are — they already are the restaurant engine you need.
2. Add **one new app** (`apps/restaurant`) that owns order lifecycle, tables,
   KOT, riders and app settlements, and **converts to the existing bill** at
   settle time.
3. Build **one new screen family** (touch grid → table map → KDS → dispatch)
   using the *same* module layout and style as `sale/js/`.
4. Make every behaviour a **setting** (`pos.pos_mode`, `restaurant.order_types`,
   stations, tokens, fees) so the identical build serves hardware stores,
   bakeries and restaurants.
5. Ship in phases: grid-that-bills → KOT/KDS → tables → delivery/apps →
   reports; never a big-bang rewrite.
