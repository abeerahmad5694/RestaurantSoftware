# Restaurant demo menu (`restaurantdb.sqlite3`)

A ready-to-use Pakistani restaurant dataset: **49 menu items with real dish
photos** (desi + BBQ + fast food) and **6 POS deals**. Everything below can also
be added to *your own* database with one command.

---

## 1. What is in the demo database

| Category | Items | Examples |
|---|---|---|
| Desi Food | 9 | Chicken Karahi (Half/Full), Mutton Karahi, Chicken Handi, Beef Nihari, Chicken Haleem, Daal Fry / Makhani / Tarka |
| BBQ & Grill | 6 | Chicken Tikka, Chicken Boti, Malai Boti, Seekh Kebab, Gola Kebab, Mutton Chops |
| Rice & Biryani | 5 | Chicken Biryani, Biryani (Family), Chicken Pulao, Mutton Pulao, Plain Rice |
| Breads | 5 | Tandoori Naan, Garlic Naan, Roghni Naan, Tandoori Roti, Paratha |
| Fast Food | 12 | Zinger Burger, Cheese Burger, Patty Burger, Broast, Fries, Loaded Fries, Shawarma, Club Sandwich, Chowmein, Fajita Pizza (S/M/L) |
| Drinks | 6 | Sweet Lassi, Mango Lassi, Soft Drink (bottle/glass), Mint Margarita, Doodh Patti Chai |
| Desserts | 3 | Gulab Jamun (2/4 pcs), Kheer |
| Sides | 3 | Raita, Green Salad, Mint Chutney |
| Deals | 6 | see below |

Every item has: a 600 × 600 webp picture + 150 × 150 thumbnail (same paths the
inventory screen writes: `media/items/<company>/<branch>/<inv_id>.webp`), a sale
price, a cost, an opening stock qty (`bal_qty`), min/reorder levels, and a unit
(Pcs / Plate / Glass / Cup / Bottle).

### Deals

| Deal | Price | Contents (per deal) |
|---|---|---|
| Deal 1 — Karahi + 2 Naan + Drink | 1,699 | Chicken Karahi (Half) ×1, Tandoori Naan ×2, Soft Drink 345ml ×1 |
| Deal 2 — 2 Zinger + Fries + 2 Drinks | 1,750 | Zinger Burger ×2, French Fries ×1, Soft Drink ×2 |
| Deal 3 — Biryani + Raita + Drink | 599 | Chicken Biryani ×1, Raita ×1, Soft Drink ×1 |
| Deal 4 — Family BBQ Platter | 1,999 | Chicken Tikka ×1, Chicken Boti ×1, Seekh Kebab ×1, Tandoori Naan ×4 |
| Deal 5 — Broast + Fries + Drink | 849 | Broast (Quarter) ×1, French Fries ×1, Soft Drink ×1 |
| Deal 6 — 2 Shawarma + 2 Drinks | 1,299 | Chicken Shawarma ×2, Soft Drink ×2 |

A deal is a normal item (`is_deal = True`, category *Deals*, its own price) and
its contents live in `sale_dealitem`. The bill keeps one line with the deal
price and prints the contents underneath without prices; stock and cost are
posted from the components at payment.

The demo DB also turns restaurant mode on: 10 tables (T1–T10), dine-in /
takeaway / delivery, KOT + bill printing, 10-minute table lock.

---

## 2. Using the demo database

`mysite/restaurantdb.sqlite3` is a complete database (users, company, accounts,
invoice templates and this menu). To run the app on it, add one line to
`mysite/config.ini`:

```ini
[database]
engine = django.db.backends.sqlite3
name = restaurantdb.sqlite3      ; <-- add this line
user = root
```

Restart the server, log in with your usual users, open **Sale → Touch POS**
(`/sale/touch/`). The 54 old appliance demo items are still in the file but are
marked inactive, so the POS only shows the restaurant menu.

To go back, delete that line (the app uses `db.sqlite3` again).

> The pictures live in `mysite/media/items/1/1/` and are committed with the
> repo. If `media_root` in `config.ini` points somewhere else, re-run the seed
> command (below) to write them there.

---

## 3. Adding the menu to your own database

```bash
cd mysite
python manage.py seed_restaurant_demo                       # add / update the menu
python manage.py seed_restaurant_demo --deactivate-others   # also hide every other item
python manage.py seed_restaurant_demo --configure           # also switch on restaurant mode
python manage.py seed_restaurant_demo --refresh-images      # re-write all pictures
python manage.py seed_restaurant_demo --reset-deals         # rebuild deal contents
```

The command is **idempotent** — items are matched by name, so running it twice
updates the same rows, never duplicates them. Nothing is ever deleted.

Source pictures: `mysite/seed_data/restaurant/*.webp`. Add a new dish by
dropping `my-dish.webp` there and adding one line to `MENU` in
`apps/sale/management/commands/seed_restaurant_demo.py`.

---

## 4. Photos

The dish photos come from public recipe/food pages via image search and are
downscaled + re-encoded (webp, 640 × 480) for this demo. They are fine for
testing and screenshots; before a public launch replace them with your own
photography (same file names in `seed_data/restaurant/`, then
`--refresh-images`).
