"""
Seed a ready-to-use Pakistani restaurant demo menu.

Creates (idempotently):

* units — Pcs / Plate / Glass / Cup / Bottle (only if missing)
* categories — Desi Food, BBQ & Grill, Rice & Biryani, Breads, Fast Food,
  Drinks, Desserts, Sides, Deals
* 49 menu items with picture + thumbnail, sale price, cost and opening stock
* 6 POS deals (a normal item flagged `is_deal`, contents in `sale.DealItem`)

Pictures come from `mysite/seed_data/restaurant/*.webp` (tracked in git) and are
converted to the same `items/<company>/<branch>/<inv_id>.webp` + `_thumb.webp`
files the inventory screen itself produces, so the POS, the inventory list and
the receipt designer all pick them up with no extra work.

Usage
-----
    python manage.py seed_restaurant_demo                  # add / update the demo menu
    python manage.py seed_restaurant_demo --refresh-images  # re-write every picture
    python manage.py seed_restaurant_demo --deactivate-others  # hide the old demo items
    python manage.py seed_restaurant_demo --reset-deals     # rebuild DealItem rows

Nothing is deleted. Running it twice updates the same rows (matched by name).
"""

from io import BytesIO
from decimal import Decimal

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from apps.configuration.models import Branch, Company, CompanyConfiguration
from apps.inventory.models import Inventory, ItemCategory, Unit
from apps.sale.models import DealItem

SEED_DIR = settings.BASE_DIR / "seed_data" / "restaurant"
DEAL_CATEGORY = "Deals"

# categories in the order the POS rail should show them
CATEGORIES = [
    "Desi Food",
    "BBQ & Grill",
    "Rice & Biryani",
    "Breads",
    "Fast Food",
    "Drinks",
    "Desserts",
    "Sides",
    DEAL_CATEGORY,
]

UNITS = ["Pcs", "Plate", "Glass", "Cup", "Bottle"]

# (category, name, sale price, cost, unit, opening stock, picture key)
MENU = [
    # ── Desi Food ──────────────────────────────────────────────────────────
    ("Desi Food", "Chicken Karahi (Half)", 1600, 1050, "Plate", 40, "chicken-karahi-half"),
    ("Desi Food", "Chicken Karahi (Full)", 3000, 1950, "Plate", 25, "chicken-karahi-full"),
    ("Desi Food", "Mutton Karahi", 3600, 2600, "Plate", 15, "mutton-karahi"),
    ("Desi Food", "Chicken Handi", 1500, 980, "Plate", 30, "chicken-handi"),
    ("Desi Food", "Beef Nihari", 1200, 780, "Plate", 30, "beef-nihari"),
    ("Desi Food", "Chicken Haleem", 700, 420, "Plate", 35, "chicken-haleem"),
    ("Desi Food", "Daal Fry", 450, 220, "Plate", 50, "daal-fry"),
    ("Desi Food", "Daal Makhani", 550, 280, "Plate", 40, "daal-makhani"),
    ("Desi Food", "Daal Tarka", 450, 220, "Plate", 45, "daal-tarka"),

    # ── BBQ & Grill ────────────────────────────────────────────────────────
    ("BBQ & Grill", "Chicken Tikka (Leg Piece)", 550, 330, "Pcs", 60, "chicken-tikka"),
    ("BBQ & Grill", "Chicken Boti (8 pcs)", 700, 430, "Plate", 40, "chicken-boti"),
    ("BBQ & Grill", "Malai Boti (8 pcs)", 780, 480, "Plate", 35, "malai-boti"),
    ("BBQ & Grill", "Seekh Kebab (4 pcs)", 600, 380, "Plate", 40, "seekh-kebab"),
    ("BBQ & Grill", "Chicken Gola Kebab", 650, 400, "Plate", 30, "gola-kebab"),
    ("BBQ & Grill", "Mutton Chops (4 pcs)", 1450, 1000, "Plate", 20, "mutton-chops"),

    # ── Rice & Biryani ─────────────────────────────────────────────────────
    ("Rice & Biryani", "Chicken Biryani", 450, 230, "Plate", 60, "chicken-biryani"),
    ("Rice & Biryani", "Chicken Biryani (Family)", 1600, 850, "Plate", 20, "chicken-biryani-family"),
    ("Rice & Biryani", "Chicken Pulao", 500, 260, "Plate", 40, "chicken-pulao"),
    ("Rice & Biryani", "Mutton Pulao", 900, 560, "Plate", 25, "mutton-pulao"),
    ("Rice & Biryani", "Plain Rice", 250, 90, "Plate", 50, "plain-rice"),

    # ── Breads ─────────────────────────────────────────────────────────────
    ("Breads", "Tandoori Naan", 60, 20, "Pcs", 200, "tandoori-naan"),
    ("Breads", "Garlic Naan", 120, 45, "Pcs", 120, "garlic-naan"),
    ("Breads", "Roghni Naan", 100, 38, "Pcs", 120, "roghni-naan"),
    ("Breads", "Tandoori Roti", 30, 10, "Pcs", 200, "tandoori-roti"),
    ("Breads", "Paratha", 80, 28, "Pcs", 120, "paratha"),

    # ── Fast Food ──────────────────────────────────────────────────────────
    ("Fast Food", "Zinger Burger", 650, 380, "Pcs", 60, "zinger-burger"),
    ("Fast Food", "Chicken Cheese Burger", 780, 460, "Pcs", 40, "cheese-burger"),
    ("Fast Food", "Chicken Patty Burger", 480, 270, "Pcs", 50, "patty-burger"),
    ("Fast Food", "Chicken Broast (Quarter)", 480, 290, "Pcs", 45, "chicken-broast"),
    ("Fast Food", "French Fries (Regular)", 350, 130, "Plate", 80, "french-fries"),
    ("Fast Food", "Loaded Cheese Fries", 550, 250, "Plate", 45, "loaded-fries"),
    ("Fast Food", "Chicken Shawarma", 350, 180, "Pcs", 70, "chicken-shawarma"),
    ("Fast Food", "Club Sandwich", 550, 280, "Plate", 40, "club-sandwich"),
    ("Fast Food", "Chicken Chowmein", 650, 340, "Plate", 35, "chicken-chowmein"),
    ("Fast Food", "Chicken Fajita Pizza (Small)", 900, 520, "Pcs", 25, "pizza-small"),
    ("Fast Food", "Chicken Fajita Pizza (Medium)", 1400, 820, "Pcs", 20, "pizza-medium"),
    ("Fast Food", "Chicken Fajita Pizza (Large)", 2100, 1250, "Pcs", 15, "pizza-large"),

    # ── Drinks ─────────────────────────────────────────────────────────────
    ("Drinks", "Sweet Lassi", 250, 90, "Glass", 60, "sweet-lassi"),
    ("Drinks", "Mango Lassi", 300, 120, "Glass", 50, "mango-lassi"),
    ("Drinks", "Soft Drink 345ml", 120, 70, "Bottle", 150, "soft-drink-bottle"),
    ("Drinks", "Soft Drink (Glass)", 90, 40, "Glass", 120, "soft-drink-glass"),
    ("Drinks", "Mint Margarita", 320, 120, "Glass", 50, "mint-margarita"),
    ("Drinks", "Doodh Patti Chai", 120, 45, "Cup", 100, "chai"),

    # ── Desserts ───────────────────────────────────────────────────────────
    ("Desserts", "Gulab Jamun (2 pcs)", 200, 80, "Plate", 50, "gulab-jamun-2"),
    ("Desserts", "Kheer", 250, 100, "Plate", 40, "kheer"),
    ("Desserts", "Gulab Jamun (4 pcs)", 380, 150, "Plate", 40, "gulab-jamun-4"),

    # ── Sides ──────────────────────────────────────────────────────────────
    ("Sides", "Raita", 80, 30, "Plate", 100, "raita"),
    ("Sides", "Green Salad", 100, 45, "Plate", 80, "green-salad"),
    ("Sides", "Mint Chutney", 50, 15, "Plate", 100, "mint-chutney"),
]

# name, price, picture key, [(component name, qty per deal), ...]
DEALS = [
    (
        "Deal 1 — Karahi + 2 Naan + Drink", 1699, "deal-karahi",
        [("Chicken Karahi (Half)", 1), ("Tandoori Naan", 2), ("Soft Drink 345ml", 1)],
    ),
    (
        "Deal 2 — 2 Zinger + Fries + 2 Drinks", 1750, "deal-zinger",
        [("Zinger Burger", 2), ("French Fries (Regular)", 1), ("Soft Drink 345ml", 2)],
    ),
    (
        "Deal 3 — Biryani + Raita + Drink", 599, "deal-biryani",
        [("Chicken Biryani", 1), ("Raita", 1), ("Soft Drink 345ml", 1)],
    ),
    (
        "Deal 4 — Family BBQ Platter", 1999, "deal-bbq",
        [("Chicken Tikka (Leg Piece)", 1), ("Chicken Boti (8 pcs)", 1),
         ("Seekh Kebab (4 pcs)", 1), ("Tandoori Naan", 4)],
    ),
    (
        "Deal 5 — Broast + Fries + Drink", 849, "deal-broast",
        [("Chicken Broast (Quarter)", 1), ("French Fries (Regular)", 1),
         ("Soft Drink 345ml", 1)],
    ),
    (
        "Deal 6 — 2 Shawarma + 2 Drinks", 1299, "deal-shawarma",
        [("Chicken Shawarma", 2), ("Soft Drink 345ml", 2)],
    ),
]


class Command(BaseCommand):
    help = "Seed a Pakistani restaurant demo menu (items with pictures + deals)."

    def add_arguments(self, parser):
        parser.add_argument("--company-id", type=int, default=None)
        parser.add_argument("--branch-id", type=int, default=None)
        parser.add_argument("--refresh-images", action="store_true",
                            help="Re-write every product picture, even if it already exists.")
        parser.add_argument("--deactivate-others", action="store_true",
                            help="Deactivate every other inventory item so the POS only shows this menu.")
        parser.add_argument("--reset-deals", action="store_true",
                            help="Delete and rebuild the DealItem rows of the demo deals.")
        parser.add_argument("--configure", action="store_true",
                            help="Also switch the company to restaurant mode (tables, KOT, prints).")

    # ── helpers ────────────────────────────────────────────────────────────
    def _tenant(self, opts):
        company = (Company.objects.filter(pk=opts["company_id"]).first()
                   if opts.get("company_id") else Company.objects.first())
        if not company:
            raise CommandError("No company found — create a company first.")
        branch = (Branch.objects.filter(pk=opts["branch_id"]).first()
                  if opts.get("branch_id") else Branch.objects.filter(company=company).first())
        if not branch:
            raise CommandError("No branch found — create a branch first.")
        return company, branch

    def _image(self, item, picture_key, refresh):
        """Write <inv_id>.webp + <inv_id>_thumb.webp (same paths the inventory screen uses)."""
        source = SEED_DIR / f"{picture_key}.webp"
        base = f"items/{item.company_id}/{item.branch_id}"
        main_path = f"{base}/{item.inv_id}.webp"
        thumb_path = f"{base}/{item.inv_id}_thumb.webp"

        if not refresh and default_storage.exists(main_path) and default_storage.exists(thumb_path):
            if item.prod_picture.name != main_path or item.prod_picture_thumb.name != thumb_path:
                item.prod_picture.name = main_path
                item.prod_picture_thumb.name = thumb_path
                item.image_updated_at = timezone.now()
                item.save(update_fields=["prod_picture", "prod_picture_thumb", "image_updated_at"])
            return "kept"

        if not source.exists():
            return "missing"

        from PIL import Image  # local import: only needed when pictures are written

        image = Image.open(source)
        image.load()
        image = image.convert("RGB")

        main = image.copy()
        main.thumbnail((600, 600), Image.LANCZOS)
        thumb = image.copy()
        thumb.thumbnail((150, 150), Image.LANCZOS)

        for buffer, path, quality in ((main, main_path, 80), (thumb, thumb_path, 72)):
            data = BytesIO()
            buffer.save(data, format="WEBP", quality=quality, method=6)
            if default_storage.exists(path):
                default_storage.delete(path)
            default_storage.save(path, ContentFile(data.getvalue()))

        item.prod_picture.name = main_path
        item.prod_picture_thumb.name = thumb_path
        item.image_updated_at = timezone.now()
        item.save(update_fields=["prod_picture", "prod_picture_thumb", "image_updated_at"])
        return "written"

    def _upsert_item(self, company, branch, *, name, price, cost, unit, stock, category,
                     picture_key, is_deal, refresh_images):
        item = Inventory.objects.filter(
            company=company, branch=branch, prod_name=name, is_deal=is_deal
        ).order_by("inv_id").first()

        created = False
        if item is None:
            item = Inventory(company=company, branch=branch, prod_name=name, is_deal=is_deal)
            created = True

        item.category = category
        item.base_uom = unit
        item.base_price = Decimal(str(price))
        item.cost = Decimal(str(cost))
        item.last_pur_price = Decimal(str(cost))
        item.bal_qty = int(stock)
        item.min_stock = max(5, int(stock) // 5)
        item.reorder = max(10, int(stock) // 2)
        item.active = True
        item.is_deleted = False
        item.user = "seed"
        item.save()

        status = self._image(item, picture_key, refresh_images)
        return item, created, status

    def _configure_restaurant(self, company, branch):
        config = CompanyConfiguration.objects.filter(company=company).first()
        if not config:
            config = CompanyConfiguration.objects.create(company=company, branch=branch)

        data = config.config_data if isinstance(config.config_data, dict) else {}
        restaurant = data.get("restaurant") if isinstance(data.get("restaurant"), dict) else {}
        restaurant.update({
            "enabled": True,
            "order_types": ["dine_in", "takeaway", "delivery"],
            "tables": [{"no": f"T{i}", "seats": 4 if i <= 6 else 6} for i in range(1, 11)],
            "lock_minutes": 10,
            "tile_size": "medium",
            "show_images": True,
            "show_prices": True,
            "accent_color": "",
            "print_kot": True,
            "kot_copies": 1,
            "kot_page_size": "thermal_80",
            "print_bill": True,
            "bill_page_size": "",
            "default_order_type": "dine_in",
            "require_table": True,
        })
        data["restaurant"] = restaurant

        general = data.get("general") if isinstance(data.get("general"), dict) else {}
        general.setdefault("business_type", "restaurant")
        data["general"] = general

        config.config_data = data
        config.save(update_fields=["config_data"])

    # ── main ───────────────────────────────────────────────────────────────
    def handle(self, *args, **options):
        company, branch = self._tenant(options)

        if not SEED_DIR.exists():
            raise CommandError(f"Seed pictures not found at {SEED_DIR}")

        with transaction.atomic():
            units = {
                name: Unit.objects.get_or_create(company=company, branch=branch, name=name)[0]
                for name in UNITS
            }
            categories = {
                name: ItemCategory.objects.get_or_create(company=company, branch=branch, name=name)[0]
                for name in CATEGORIES
            }

            stats = {"created": 0, "updated": 0, "images": 0, "no_image": []}

            # ── menu items ──────────────────────────────────────────────
            for cat_name, name, price, cost, unit_name, stock, picture_key in MENU:
                item, created, image_status = self._upsert_item(
                    company, branch,
                    name=name, price=price, cost=cost, unit=units[unit_name], stock=stock,
                    category=categories[cat_name], picture_key=picture_key,
                    is_deal=False, refresh_images=options["refresh_images"],
                )
                stats["created" if created else "updated"] += 1
                if image_status == "written":
                    stats["images"] += 1
                elif image_status == "missing":
                    stats["no_image"].append(f"{name} ({picture_key})")

            # ── deals (normal item + DealItem contents) ─────────────────
            deals_created = 0
            for name, price, picture_key, contents in DEALS:
                # a deal's cost is the sum of its components' cost × qty
                component_rows = []
                for component_name, qty in contents:
                    component = Inventory.objects.filter(
                        company=company, branch=branch, prod_name=component_name, is_deal=False
                    ).first()
                    if not component:
                        raise CommandError(
                            f"Deal '{name}' needs '{component_name}' which is not in the menu."
                        )
                    component_rows.append((component, Decimal(str(qty))))

                deal_cost = sum((c.cost or Decimal("0")) * q for c, q in component_rows)
                deal, created, image_status = self._upsert_item(
                    company, branch,
                    name=name, price=price, cost=deal_cost, unit=units["Plate"],
                    stock=0, category=categories[DEAL_CATEGORY], picture_key=picture_key,
                    is_deal=True, refresh_images=options["refresh_images"],
                )
                deals_created += 1 if created else 0
                if image_status == "written":
                    stats["images"] += 1
                elif image_status == "missing":
                    stats["no_image"].append(f"{name} ({picture_key})")

                if options["reset_deals"]:
                    DealItem.objects.filter(deal=deal).delete()

                for sort_order, (component, qty) in enumerate(component_rows):
                    DealItem.objects.update_or_create(
                        deal=deal, component=component,
                        defaults={
                            "company": company, "branch": branch,
                            "qty": qty, "sort_order": sort_order,
                        },
                    )
                # keep exactly the components listed above
                DealItem.objects.filter(deal=deal).exclude(
                    component__in=[c for c, _ in component_rows]
                ).delete()

            if options["deactivate_others"]:
                keep = [row[1] for row in MENU] + [row[0] for row in DEALS]
                hidden = Inventory.objects.filter(
                    company=company, branch=branch, active=True
                ).exclude(prod_name__in=keep).update(active=False)
                self.stdout.write(f"Deactivated {hidden} non-restaurant item(s).")

            if options["configure"]:
                self._configure_restaurant(company, branch)
                self.stdout.write("Restaurant mode configured (10 tables, KOT + bill printing on).")

        self.stdout.write(self.style.SUCCESS(
            f"Menu ready for {company.name} / {branch.name}: "
            f"{stats['created']} created, {stats['updated']} updated, "
            f"{stats['images']} picture(s) written, {len(DEALS)} deals "
            f"({deals_created} new)."
        ))
        if stats["no_image"]:
            self.stdout.write(self.style.WARNING(
                "Pictures missing for: " + ", ".join(stats["no_image"])
            ))
