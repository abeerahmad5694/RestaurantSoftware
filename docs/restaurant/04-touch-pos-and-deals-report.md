# Touch POS + Deals — what was built and how it behaves

_Written in plain words. Everything below is already in the code on branch
`arena/8a3b037e-restaurantsoftware`._

---

## 1. What you got

| Screen | Where | What it does |
|---|---|---|
| **Touch POS** | sidebar → **Touch POS** (`/sale/touch/`) | Full-screen restaurant till: item tiles, Deals section, table map, open orders, Hold / KOT / Payment |
| **Deals list** | sidebar → **Deals** (`/sale/deals/`) | All deals, search, activate/deactivate, remove |
| **Deal create / edit** | “New Deal” button and the pencil icon | Name, price, active/inactive, picture, and the list of included items with qty per deal |
| **Settings → Touch POS** | Configuration → new **Touch POS** tab | Order types, tables, lock minutes, tile size, colours, pictures, keyboard shortcuts, KOT & bill printing |

Nothing else changed: the normal POS, quotations, purchase, inventory screens
behave exactly as before.

---

## 2. How a deal works (the important part)

A **deal is a normal item** with its own price. What it *contains* is a small
list (`DealItem`: item + qty per one deal).

**Selling.** On the bill the deal is **one line** with its own price. Under that
line the contents are printed — for example:

```
Smoke Deal                          500.00
   1 x Chicken Karahi, 2 x Naan, 1 x Drink
```

No prices are printed for the contents (they are part of the deal price).

**Stock and cost.** Stock is **not** taken from the deal item; it is taken from
the **included items**, at final payment only:

* 1 deal sold → 1 × Chicken Karahi, 2 × Naan, 1 × Drink leave stock.
* The deal line’s cost on the bill is the sum of those items’ cost.

**The saved copy (“snapshot”).** When a deal is billed, the contents are copied
onto the bill line itself (`row_deal_items`). Everything afterwards reads that
copy, never today’s deal:

* **Editing the deal later** cannot change an old bill.
* **Editing an old bill** keeps the original contents, only multiplied by the
  new quantity. (Tested: a deal changed from “1 + 2 items” to “5 items” still
  reversed 2 + 4 for a bill edited to qty 2.)
* **Deleting a bill** puts back exactly what was taken.
* **A sale return** (negative qty) puts stock back for the contents.

**No popups.** Tapping a deal tile just adds the deal line. Contents are shown
under the line in the cart, on the KOT and on the bill.

---

## 3. How the touch screen works

**Order types** (from Settings): Dine In, Takeaway, Delivery. Dine In asks for a
table; the server also refuses a Dine In order without one.

**Tables.** Every configured table is a tile: green = free, orange = has an open
order, blue = the order you are editing, faded = another waiter is editing it.

**Open orders** are listed next to the tables (table, type, item count, minutes
open, total). Tapping one resumes it.

**Hold and “Send KOT” are the same save.** The order is stored on the server as
an open order. Only **Send KOT** prints, and it prints **only the difference**:

* new lines and increased quantities → printed;
* removed lines and reduced quantities → printed as **CANCEL** lines;
* nothing changed → **no paper** (verified).

**Payment** turns the open order into a real bill **once**: stock, cost, ledger
and accounts happen there and only there. The bill is printed with the existing
POS invoice template.

**Two waiters cannot overwrite each other:**

1. While you edit an order it is locked for `lock_minutes` (Settings, default
   10). Another waiter sees it as “editing: …” and cannot save.
2. Every save carries a revision number. A stale tab gets a clear “someone
   changed this order” and reloads instead of overwriting.
3. Two tills cannot open the same table: the second one is refused with
   “Table T1 already has an open order (#12)”.

**Mouse, finger or keyboard:** F2 search, F4 hold, F5 KOT, F9 payment (all
configurable), Enter in the search box adds the first match, Esc closes dialogs.

**Keyboards / item pictures:** item tiles use the same thumbnail the normal POS
uses; a grey **“No image”** box is shown when a picture is missing.

**Remarks instead of modifiers:** each cart line has a **Note** button and the
order has an **Order note**. Both are printed on the KOT (item note under the
item, order note at the bottom).

---

## 4. KOT printing rules

```
KITCHEN ORDER
KOT #7   |   Order #12
Table T2  |  Dine In
27/12/2026 20:41  |  z
--------------------------------
Smoke Deal                    × 1
+ Chicken Karahi × 1
+ Naan × 2
* no onion, extra spicy
--------------------------------
CANCEL 1 x Naan               (struck through)
```

* One ticket per send; copies and paper size come from Settings.
* The KOT number is stored on the order (`header_kot_no`) together with what has
  already been sent (`header_kot_state`), which is what makes the “delta only”
  logic possible.
* The KOT is a printed ticket, not a separate voucher table — no new table was
  created for it.

---

## 5. Offline

| Works offline | Needs the server |
|---|---|
| Browsing items and Deals (from the same offline cache the normal POS uses) | Opening/holding an order |
| Building the cart, discounts, totals | Sending a KOT (it must reach the kitchen and the order) |
| **Taking payment** — the bill is stored on this device and printed | The live table map / open orders list |
| Printing the last known bill template | Editing a deal |

**No duplicates on sync.** Every offline bill carries a key
(`QOT-<order>` / `QOT-OFF-<random>`). The server checks that key first: a
repeated send returns the **same** bill number instead of creating a second one
(test: a double settle produced one bill and no extra stock movement).

**What is honestly limited offline:**

* The item/price list is only as fresh as the last cache sync.
* Another terminal cannot see an offline order, so two terminals that are both
  offline could open the same table; the server refuses the second one when it
  comes back online.
* An offline bill is printed with a local number; the real bill number appears
  after the sync.

---

## 6. Speed (measured on the real data, server side)

Same machine, same database copy, 8–10 repetitions each:

| Operation | Average | Median |
|---|---|---|
| Table map + open orders refresh (`GET`) | 6 ms | 5.6 ms |
| Touch POS page shell (after first load) | 8 ms | 8.4 ms |
| Hold order — 11 lines incl. 1 deal | 15.5 ms | 15.1 ms |
| Send KOT — first send (prints) | 28 ms | 27.7 ms |
| Send KOT — nothing new (no print) | 35 ms | 25.4 ms |
| Resume an open order (11 lines) | 7 ms | 7.0 ms |
| **Final bill — 11 normal lines** | **63 ms** | **57.7 ms** |
| **Final bill — 10 normal lines + 1 deal** | **73 ms** | **70.2 ms** |
| Extra cost of a deal line (2 components) | **+9 ms** | — |

So the touch screen adds **no extra delay** to the normal sale path: the final
bill uses exactly the same endpoint as today, and a deal costs about 9 ms extra
because its two components are taken out of stock one by one.

Client side, the grid only renders up to **240 tiles** at a time (with a “type in
the search box” hint), so a shop with 10 000+ items stays responsive. The floor
map refreshes every 20 seconds in the background.

_(These numbers are server timings measured with Django’s test client; a browser
measurement of the tile rendering was not possible in this environment.)_

---

## 7. What was tested (and passed)

| Test | Result |
|---|---|
| Create deal with 2 items (JSON and normal form upload) | ✅ |
| Validation: no name, no items, same item twice, qty 0, deal inside a deal | ✅ all refused with clear messages |
| Hold an order on a table | ✅ |
| Send KOT → only new items | ✅ |
| Send KOT again with no change | ✅ no paper |
| Reduce/remove a line → CANCEL lines on KOT | ✅ |
| Dine In without a table | ✅ refused |
| Two orders on the same table | ✅ second refused |
| Another waiter’s fresh lock | ✅ refused (`LOCKED`) |
| Old revision | ✅ refused (`STALE`) |
| Payment → bill, deal snapshot saved, components deducted | ✅ exact quantities |
| Paying twice (same key) | ✅ one bill, no double stock |
| Edit bill qty 1 → 2 | ✅ components 2 / 4, snapshot rescaled |
| Deal changed after the sale, then bill edited | ✅ original contents used, not the new deal |
| Sale return of a deal | ✅ stock came back |
| Delete a bill | ✅ everything restored, rows gone |
| Bill print data | ✅ one deal line + contents, no extra prices |
| Settings → Touch POS save (order types, tables, lock, keys, printing) | ✅ stored and used by the screen |

---

## 8. Where the code is

New files:

```
mysite/apps/sale/touch_pos.py                     touch screen + open-order logic
mysite/apps/sale/deals.py                         deals screens + APIs
mysite/apps/sale/services/deals.py                deal snapshot / stock / cost
mysite/apps/sale/templates/sale/touch_pos.html    screen structure
mysite/apps/sale/static/sale/js/touch_pos.js      all screen logic (one file)
mysite/apps/sale/static/sale/css/touch_pos.css    theme-aware styling
mysite/apps/sale/templates/sale/deals.html        deals list
mysite/apps/sale/templates/sale/deal_form.html    deal create/edit
mysite/apps/sale/static/sale/js/deals.js          list actions
mysite/apps/sale/static/sale/js/deal_form.js      item picker + save
mysite/apps/sale/static/sale/css/deals.css        shared deals styling
mysite/apps/sale/migrations/0016_...              deal + restaurant fields
mysite/apps/inventory/migrations/0028_...         is_deal
mysite/apps/quotation/migrations/0002_...         open-order fields
```

Edited (small, targeted):

```
mysite/apps/inventory/models.py                   is_deal flag
mysite/apps/sale/models.py                        DealItem + restaurant/order fields
mysite/apps/quotation/models.py                   open-order fields + deal snapshot
mysite/apps/sale/api/invoice_crud.py              deal-aware, idempotent bill save + exact reversal
mysite/apps/sale/services/helpers.py              row_deal_items on the bill row
mysite/apps/invoice_designer/services/data_builders.py   deal contents under the deal line
mysite/apps/configuration/selectors.py            restaurant defaults
mysite/apps/configuration/views/company_config.py Touch POS settings save
mysite/apps/configuration/templates/.../company_config.html   Touch POS tab
mysite/templates/main.html                        sidebar entries
mysite/apps/sale/urls.py                          new routes
```

**One place to change the storage:** `mysite/apps/sale/touch_pos.py` has
`OPEN_ORDER_MODEL = Quotation` at the top. Everything in that file talks to that
name only, so moving open orders to a dedicated table later is a one-line change.

---

## 9. Deliberately not done (as agreed)

* No table merge and no bill split.
* No modifiers — remarks only.
* No new Django app and no new JavaScript library.
* The KOT is a printed paper ticket only (no KOT screen/report).
* Deal contents are printed through the existing “item notes” line of the bill
  template, so no template designer change was needed.
