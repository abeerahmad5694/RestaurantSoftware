from apps.configuration.models import Branch
from apps.configuration.models import Company
from django.utils import timezone
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.db import transaction
from apps.inventory.forms.inventory import InventoryForm
from apps.inventory.models import Inventory


from apps.myledger.services.helpers import get_user_perms
from apps.users.api.license import validate_license


from apps.inventory.services.image_service import process_product_image









# inventory/seed_laptop_masters.py
from django.db import transaction
from apps.inventory.models import ItemBrand, ItemCategory, Inventory
# Adjust import path to your app: from your_app.models import ...

# ============================================================
# MASTER LIST - Brand -> [Master Names]
# Master = Main Model + Screen Size ONLY
# Processor / RAM / SSD / Color goes in Serial Row (Variant)
# ============================================================

LAPTOP_MASTERS = {
    "HP": [
        "HP 14 (14\")",
        "HP 15 (15.6\")",
        "HP 17 (17.3\")",
        "HP Pavilion 14 (14\")",
        "HP Pavilion 15 (15.6\")",
        "HP Pavilion x360 14 (14\")",
        "HP OmniBook 5 15 (15.6\")",
        "HP OmniBook X 14 (14\")",
        "HP ProBook 440 G11 (14\")",
        "HP ProBook 450 G10 (15.6\")",
        "HP ProBook 450 G11 (15.6\")",
        "HP EliteBook 840 G10 (14\")",
        "HP EliteBook 840 G11 (14\")",
        "HP EliteBook 1040 G11 (14\")",
        "HP EliteBook x360 830 G11 (13.3\")",
        "HP Victus 15 (15.6\")",
        "HP Victus 16 (16\")",
        "HP OMEN 16 (16\")",
        "HP OMEN 17 (17.3\")",
        "HP ZBook Firefly 14 G11 (14\")",
        "HP ZBook Power 15 G11 (15.6\")",
    ],
    "Dell": [
        "Dell Inspiron 14 (14\")",
        "Dell Inspiron 15 (15.6\")",
        "Dell Inspiron 16 (16\")",
        "Dell Inspiron 14 2-in-1 (14\")",
        "Dell Vostro 14 (14\")",
        "Dell Vostro 15 (15.6\")",
        "Dell Latitude 3440 (14\")",
        "Dell Latitude 3540 (15.6\")",
        "Dell Latitude 5440 (14\")",
        "Dell Latitude 5540 (15.6\")",
        "Dell Latitude 7440 (14\")",
        "Dell Latitude 9450 2-in-1 (14\")",
        "Dell XPS 13 (13.4\")",
        "Dell XPS 14 (14.5\")",
        "Dell XPS 16 (16.3\")",
        "Dell Pro 14 (14\")",
        "Dell Pro 16 (16\")",
        "Dell G15 (15.6\")",
        "Dell G16 (16\")",
        "  Alienware m16 (16\")",
        "  Precision 3581 (15.6\")",
    ],
   "Lenovo": [
        "  IdeaPad 1 14 (14\")",
        "  IdeaPad 1 15 (15.6\")",
        "  IdeaPad Slim 3 14 (14\")",
        "  IdeaPad Slim 3 15 (15.6\")",
        "  IdeaPad Slim 5 14 (14\")",
        "  Yoga 7 2-in-1 14 (14\")",
        "  ThinkPad E14 Gen 5 (14\")",
        "  ThinkPad E15 Gen 4 (15.6\")",
        "  ThinkPad T14 Gen 4 (14\")",
        "  ThinkPad T14 Gen 5 (14\")",
        "  ThinkPad T16 Gen 3 (16\")",
        "  ThinkPad X1 Carbon Gen 11 (14\")",
        "  ThinkPad X1 Carbon Gen 12 (14\")",
        "  ThinkPad L14 Gen 4 (14\")",
        "  ThinkBook 14 Gen 7 (14\")",
        "  ThinkBook 15 Gen 5 (15.6\")",
        "  LOQ 15 (15.6\")",
        "  LOQ 16 (16\")",
        "  Legion 5 15 (15.6\")",
        "  Legion Pro 5 16 (16\")",
        "  Legion Slim 5 14 (14\")",
        "  ThinkPad P14s Gen 4 (14\")",
        "  ThinkPad P16 Gen 2 (16\")",
    ],
    "Apple": [
        "MacBook Air M1 13 (13.3\")",
        "MacBook Air M2 13 (13.6\")",
        "MacBook Air M2 15 (15.3\")",
        "MacBook Air M3 13 (13.6\")",
        "MacBook Air M3 15 (15.3\")",
        "MacBook Air M4 13 (13.6\")",
        "MacBook Air M4 15 (15.3\")",
        "MacBook Pro M1 13 (13.3\")",
        "MacBook Pro M2 13 (13.3\")",
        "MacBook Pro M3 14 (14.2\")",
        "MacBook Pro M3 Pro 14 (14.2\")",
        "MacBook Pro M4 16 (16.2\")",
    ],
    "Toshiba": [
        "Toshiba Dynabook Satellite Pro C40 (14\")",
        "Toshiba Dynabook Tecra A40 (14\")",
        "Toshiba Dynabook Portege X30 (13.3\")",
        "Toshiba Dynabook Portege X40 (14\")",
        "Toshiba Satellite L50 (15.6\")",
        "Toshiba Satellite Pro R50 (15.6\")",
    ],
    "Acer": [
        "   Aspire 3 14 (14\")",
        "   Aspire 5 15 (15.6\")",
        "   Swift 3 14 (14\")",
        "   Nitro 5 15 (15.6\")",
        "   Predator Helios 16 (16\")",
    ],
    "Asus": [
        "Asus VivoBook 14 (14\")",
        "Asus VivoBook 15 (15.6\")",
        "Asus ZenBook 14 (14\")",
        "Asus ROG Strix G15 (15.6\")",
        "Asus ROG Strix G16 (16\")",
        "Asus TUF Gaming F15 (15.6\")",
        "Asus TUF Gaming A15 (15.6\")",
    ],
    "MSI": [
        "MSI Modern 14 (14\")",
        "MSI Katana 15 (15.6\")",
        "MSI Cyborg 15 (15.6\")",
        "MSI Stealth 16 (16\")",
    ],
}

@transaction.atomic
def seed_laptop_masters(company, branch, user="admin"):
    """
    Creates 100+ Laptop Parent Masters.
    Run once per Company/Branch.
    Safe to run again - it will NOT duplicate.
    Usage:
        from inventory.seed_laptop_masters import seed_laptop_masters
        seed_laptop_masters(company_obj, branch_obj)
    """
    # 1. Category = Laptop (common for all)
    category = ItemCategory.objects.filter(
        company=company, branch=branch, name__iexact="Laptop"
    ).first()
    if not category:
        category = ItemCategory.objects.create(
            company=company, branch=branch, name="Laptop"
        )

    created = 0
    skipped = 0

    for brand_name, master_names in LAPTOP_MASTERS.items():
        # 2. Brand = HP /   /   ...
        brand_name = brand_name.strip()

        brand = ItemBrand.objects.filter(
            company=company, branch=branch, name__iexact=brand_name
        ).first()
        if not brand:
            brand = ItemBrand.objects.create(
                company=company, branch=branch, name=brand_name
            )

        for prod_name in master_names:
            # 3. Check if already exists - prevent duplicate
            exists = Inventory.objects.filter(
                company=company,
                branch=branch,
                prod_name=prod_name,
                brand=brand,
                is_variant=False,
                is_deleted=False,
            ).exists()

            if exists:
                skipped += 1
                continue

            # 4. Create PARENT Master
            # Parent has NO serial_no, NO stock, NO cost
            # It is only for grouping + searching
            Inventory.objects.create(
                company=company,
                branch=branch,
                prod_name=prod_name,
                alias_name=prod_name,  # for fast search
                brand=brand,
                category=category,
                # --- LAPTOP TRACKING ---
                tracking_type="SERIAL",  # SERIAL = Laptop/Mobile
                is_variant=False,        # False = Parent / Master
                parent_item=None,        # Parent has no parent
                variant_title="",        # Parent has no variant title
                # --- Specs empty on Parent ---
                # Processor / RAM / Storage / Color will go on CHILD Variant (serial row)
                processor="",
                ram="",
                storage="",
                color="",
                serial_no=None,
                serial_no2="",
                condition="NEW",
                status="IN_STOCK",
                # --- Stock / Price ---
                bal_qty=0,
                remaining_qty=0,
                cost=0,
                individual_cost=None,
                extra_cost=0,
                ws_price=None,
                market_price=None,
                active=True,
                is_deleted=False,
                user=user,
            )
            created += 1

    return {"created": created, "skipped": skipped, "total": created + skipped}

# ============================================================
# BONUS: Function to create a CHILD Variant (Serial Piece)
# Use this in your Purchase screen when user adds a serial row
# ============================================================

@transaction.atomic
def create_laptop_serial_piece(
    company, branch, parent_master, serial_no,
    processor, ram, storage, color,
    condition="NEW", individual_cost=0,
    warranty_end=None, user="admin"
):
    """
    Example:
        parent = Inventory.objects.get(prod_name='HP 15 (15.6")', is_variant=False)
        create_laptop_serial_piece(
            company, branch, parent,
            serial_no="5CG1234567",
            processor="Core i5 13th - 1335U",
            ram="16GB", storage="512GB SSD", color="Silver",
            condition="NEW", individual_cost=185000,
            warranty_end=date(2027, 11, 3)
        )
    """
    # 1. Prevent duplicate serial
    if Inventory.objects.filter(
        company=company, serial_no=serial_no, is_deleted=False
    ).exists():
        raise ValueError(f"Serial {serial_no} already exists!")

    # 2. Create Variant - Qty is always 1 for serial
    variant = Inventory.objects.create(
        company=company,
        branch=branch,
        prod_name=parent_master.prod_name,  # Same name as parent
        alias_name=f"{parent_master.prod_name} - {serial_no}",
        brand=parent_master.brand,
        category=parent_master.category,
        tracking_type="SERIAL",
        is_variant=True,  # True = Real piece
        parent_item=parent_master,
        variant_title=f"{processor} / {ram} / {storage} / {color}",
        processor=processor,
        ram=ram,
        storage=storage,
        color=color,
        serial_no=serial_no,
        condition=condition,
        status="IN_STOCK",
        individual_cost=individual_cost,
        extra_cost=0,
        bal_qty=1,  # 1 piece = 1 qty
        remaining_qty=1,
        warranty_end=warranty_end,
        active=True,
        user=user,
    )
    return variant

















"""
Electronics Store Dummy Inventory Generator
============================================

Creates master data only:
- Units
- Categories
- Subcategories
- Manufacturers
- Brands
- Inventory products

No purchase bills, sales invoices or ledger transactions.

Run in Django shell:

    from apps.myglobal.services.dummy_electronics import (
        create_electronics_dummy_data,
        clear_electronics_dummy_data,
    )

    create_electronics_dummy_data()

    # Remove only generated inventory products:
    clear_electronics_dummy_data()

TEST ON A COPY OF YOUR DATABASE FIRST.
"""

from decimal import Decimal

from django.apps import apps
from django.db import transaction

from apps.inventory.models import (
    Inventory,
    ItemBrand,
    ItemCategory,
    ItemCompany,
    ItemSubCategory,
    Unit,
)


USER = "demo"
MARK = "ELECTRONICS DUMMY DATA"


# ---------------------------------------------------------
# CATEGORIES AND SUBCATEGORIES
# ---------------------------------------------------------

CATEGORIES = {
    "Home Appliances": [
        "Refrigerators",
        "Deep Freezers",
        "Washing Machines",
        "Air Conditioners",
        "Air Coolers",
        "Water Dispensers",
        "Microwave Ovens",
        "Electric Ovens",
        "Water Heaters",
    ],

    "Solar & Inverters": [
        "Solar Inverters",
        "Hybrid Inverters",
        "On Grid Inverters",
        "Solar Panels",
        "Solar Accessories",
    ],

    "UPS & Batteries": [
        "UPS",
        "Tubular Batteries",
        "Lithium Batteries",
        "Dry Batteries",
        "Battery Chargers",
    ],

    "Fans & Cooling": [
        "Ceiling Fans",
        "Pedestal Fans",
        "Exhaust Fans",
        "Room Heaters",
    ],

    "Kitchen Appliances": [
        "Blenders",
        "Juicers",
        "Electric Kettles",
        "Toasters",
        "Rice Cookers",
        "Air Fryers",
    ],

    "Electrical Appliances": [
        "Electric Irons",
        "Voltage Stabilizers",
        "Extension Boards",
        "Water Pumps",
        "LED Lights",
    ],
}


# ---------------------------------------------------------
# UNITS
# ---------------------------------------------------------

UNITS = [
    "Pcs",
    "Set",
    "Meter",
    "Box",
]


# ---------------------------------------------------------
# MANUFACTURERS
# ---------------------------------------------------------

MANUFACTURERS = [
    "Haier",
    "Dawlance",
    "PEL",
    "Orient",
    "Gree",
    "Kenwood",
    "Westpoint",
    "Super Asia",
    "Homage",
    "Inverex",
    "Knox",
    "Growatt",
    "Huawei",
    "Jinko Solar",
    "Longi Solar",
    "Canadian Solar",
    "Osaka",
    "Phoenix",
    "Exide",
    "Narada",
    "Crown",
    "Philips",
    "Panasonic",
    "EcoStar",
    "Generic",
]


BRANDS = MANUFACTURERS


# ---------------------------------------------------------
# INVENTORY ITEMS
#
# name, category, subcategory, manufacturer, brand,
# unit, cost, sale_price, opening_stock
# ---------------------------------------------------------

ITEMS = [

    # HOME APPLIANCES

    ("Haier Refrigerator 12 CFT", "Home Appliances", "Refrigerators", "Haier", "Haier", "Pcs", 95000, 108000, 5),
    ("Dawlance Refrigerator 14 CFT", "Home Appliances", "Refrigerators", "Dawlance", "Dawlance", "Pcs", 115000, 130000, 4),
    ("PEL Refrigerator 10 CFT", "Home Appliances", "Refrigerators", "PEL", "PEL", "Pcs", 78000, 90000, 5),
    ("Haier Deep Freezer 12 CFT", "Home Appliances", "Deep Freezers", "Haier", "Haier", "Pcs", 105000, 120000, 3),
    ("Dawlance Deep Freezer 15 CFT", "Home Appliances", "Deep Freezers", "Dawlance", "Dawlance", "Pcs", 125000, 140000, 3),
    ("Haier Washing Machine 10 KG", "Home Appliances", "Washing Machines", "Haier", "Haier", "Pcs", 65000, 75000, 5),
    ("Dawlance Washing Machine 12 KG", "Home Appliances", "Washing Machines", "Dawlance", "Dawlance", "Pcs", 72000, 85000, 4),
    ("Super Asia Washing Machine", "Home Appliances", "Washing Machines", "Super Asia", "Super Asia", "Pcs", 42000, 50000, 5),
    ("Gree Split AC 1 Ton", "Home Appliances", "Air Conditioners", "Gree", "Gree", "Pcs", 125000, 140000, 4),
    ("Haier Split AC 1.5 Ton", "Home Appliances", "Air Conditioners", "Haier", "Haier", "Pcs", 155000, 175000, 4),
    ("Orient Split AC 2 Ton", "Home Appliances", "Air Conditioners", "Orient", "Orient", "Pcs", 190000, 215000, 2),
    ("Super Asia Air Cooler", "Home Appliances", "Air Coolers", "Super Asia", "Super Asia", "Pcs", 22000, 27000, 8),
    ("Dawlance Water Dispenser", "Home Appliances", "Water Dispensers", "Dawlance", "Dawlance", "Pcs", 32000, 38000, 5),
    ("Haier Microwave Oven", "Home Appliances", "Microwave Ovens", "Haier", "Haier", "Pcs", 25000, 30000, 5),
    ("Kenwood Electric Oven", "Home Appliances", "Electric Ovens", "Kenwood", "Kenwood", "Pcs", 28000, 34000, 4),
    ("Electric Water Heater 30L", "Home Appliances", "Water Heaters", "Super Asia", "Super Asia", "Pcs", 18000, 23000, 5),

    # SOLAR AND INVERTERS

    ("Inverex Nitrox 3KW", "Solar & Inverters", "Hybrid Inverters", "Inverex", "Inverex", "Pcs", 145000, 165000, 3),
    ("Inverex Nitrox 6KW", "Solar & Inverters", "Hybrid Inverters", "Inverex", "Inverex", "Pcs", 235000, 265000, 3),
    ("Knox 5KW Hybrid Inverter", "Solar & Inverters", "Hybrid Inverters", "Knox", "Knox", "Pcs", 190000, 220000, 3),
    ("Growatt 5KW On Grid Inverter", "Solar & Inverters", "On Grid Inverters", "Growatt", "Growatt", "Pcs", 185000, 215000, 2),
    ("Huawei 10KW Solar Inverter", "Solar & Inverters", "On Grid Inverters", "Huawei", "Huawei", "Pcs", 350000, 390000, 2),
    ("Crown Solar Inverter 3KW", "Solar & Inverters", "Solar Inverters", "Crown", "Crown", "Pcs", 95000, 115000, 4),
    ("Jinko Solar Panel 550W", "Solar & Inverters", "Solar Panels", "Jinko Solar", "Jinko Solar", "Pcs", 18000, 22000, 30),
    ("Longi Solar Panel 585W", "Solar & Inverters", "Solar Panels", "Longi Solar", "Longi Solar", "Pcs", 19000, 23000, 30),
    ("Canadian Solar Panel 575W", "Solar & Inverters", "Solar Panels", "Canadian Solar", "Canadian Solar", "Pcs", 18500, 22500, 25),
    ("Solar DC Breaker", "Solar & Inverters", "Solar Accessories", "Generic", "Generic", "Pcs", 1200, 1800, 20),
    ("Solar Mounting Structure", "Solar & Inverters", "Solar Accessories", "Generic", "Generic", "Set", 12000, 16000, 10),
    ("Solar DC Cable 6mm", "Solar & Inverters", "Solar Accessories", "Generic", "Generic", "Meter", 180, 250, 200),

    # UPS AND BATTERIES

    ("Homage UPS 1000VA", "UPS & Batteries", "UPS", "Homage", "Homage", "Pcs", 22000, 27000, 5),
    ("Homage UPS 1500VA", "UPS & Batteries", "UPS", "Homage", "Homage", "Pcs", 32000, 38000, 4),
    ("Crown UPS 2000VA", "UPS & Batteries", "UPS", "Crown", "Crown", "Pcs", 42000, 49000, 3),
    ("Osaka Tubular Battery 185AH", "UPS & Batteries", "Tubular Batteries", "Osaka", "Osaka", "Pcs", 42000, 48000, 8),
    ("Phoenix Tubular Battery 200AH", "UPS & Batteries", "Tubular Batteries", "Phoenix", "Phoenix", "Pcs", 48000, 55000, 6),
    ("Exide Battery 150AH", "UPS & Batteries", "Tubular Batteries", "Exide", "Exide", "Pcs", 35000, 41000, 6),
    ("Lithium Battery 5.12KWH", "UPS & Batteries", "Lithium Batteries", "Narada", "Narada", "Pcs", 185000, 215000, 3),
    ("Lithium Battery 10KWH", "UPS & Batteries", "Lithium Batteries", "Narada", "Narada", "Pcs", 320000, 365000, 2),
    ("Dry Battery 12V 100AH", "UPS & Batteries", "Dry Batteries", "Generic", "Generic", "Pcs", 26000, 31000, 5),
    ("Battery Charger 20A", "UPS & Batteries", "Battery Chargers", "Generic", "Generic", "Pcs", 5500, 7500, 8),

    # FANS AND COOLING

    ("Royal Ceiling Fan", "Fans & Cooling", "Ceiling Fans", "Super Asia", "Super Asia", "Pcs", 6500, 8500, 12),
    ("Orient Ceiling Fan", "Fans & Cooling", "Ceiling Fans", "Orient", "Orient", "Pcs", 7200, 9500, 10),
    ("Pedestal Fan 18 Inch", "Fans & Cooling", "Pedestal Fans", "Super Asia", "Super Asia", "Pcs", 8500, 11000, 8),
    ("Exhaust Fan 12 Inch", "Fans & Cooling", "Exhaust Fans", "Generic", "Generic", "Pcs", 2800, 3800, 12),
    ("Electric Room Heater", "Fans & Cooling", "Room Heaters", "Westpoint", "Westpoint", "Pcs", 4500, 6500, 10),

    # KITCHEN APPLIANCES

    ("Kenwood Blender", "Kitchen Appliances", "Blenders", "Kenwood", "Kenwood", "Pcs", 6500, 8500, 8),
    ("Westpoint Juicer Machine", "Kitchen Appliances", "Juicers", "Westpoint", "Westpoint", "Pcs", 8500, 11000, 6),
    ("Philips Electric Kettle", "Kitchen Appliances", "Electric Kettles", "Philips", "Philips", "Pcs", 3500, 4800, 12),
    ("Westpoint Toaster", "Kitchen Appliances", "Toasters", "Westpoint", "Westpoint", "Pcs", 3200, 4500, 8),
    ("Rice Cooker 1.8L", "Kitchen Appliances", "Rice Cookers", "Westpoint", "Westpoint", "Pcs", 5500, 7500, 8),
    ("Air Fryer 5L", "Kitchen Appliances", "Air Fryers", "Philips", "Philips", "Pcs", 18000, 23000, 5),

    # ELECTRICAL APPLIANCES

    ("Electric Iron", "Electrical Appliances", "Electric Irons", "Philips", "Philips", "Pcs", 3500, 4800, 12),
    ("Voltage Stabilizer 5KVA", "Electrical Appliances", "Voltage Stabilizers", "Generic", "Generic", "Pcs", 8500, 11000, 5),
    ("Extension Board 6 Socket", "Electrical Appliances", "Extension Boards", "Generic", "Generic", "Pcs", 1200, 1800, 20),
    ("Water Pump 1HP", "Electrical Appliances", "Water Pumps", "Generic", "Generic", "Pcs", 18000, 23000, 5),
    ("LED Bulb 20W", "Electrical Appliances", "LED Lights", "Philips", "Philips", "Pcs", 350, 500, 50),
]


# ---------------------------------------------------------
# HELPERS
# ---------------------------------------------------------

def _clean(model, **kwargs):
    """Only pass fields available on the model."""
    fields = {f.name for f in model._meta.get_fields()}
    return {
        key: value
        for key, value in kwargs.items()
        if key in fields
    }


def _money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"))


# ---------------------------------------------------------
# CREATE DUMMY INVENTORY
# ---------------------------------------------------------

@transaction.atomic
def create_electronics_dummy_data(company_id=None, branch_id=None):

    Company = apps.get_model("configuration", "Company")
    Branch = apps.get_model("configuration", "Branch")

    company = (
        Company.objects.filter(pk=company_id).first()
        if company_id else Company.objects.first()
    )

    branch = (
        Branch.objects.filter(pk=branch_id).first()
        if branch_id else Branch.objects.first()
    )

    if not company or not branch:
        raise ValueError(
            "Create a Company and Branch first, "
            "or pass company_id and branch_id."
        )

    # -----------------------------------------------------
    # 1. UNITS
    # -----------------------------------------------------

    units = {}

    for name in UNITS:
        units[name] = Unit.objects.get_or_create(
            company=company,
            branch=branch,
            name=name,
        )[0]

    # -----------------------------------------------------
    # 2. CATEGORIES AND SUBCATEGORIES
    # -----------------------------------------------------

    cats = {}
    subs = {}

    for category, subcategories in CATEGORIES.items():

        cats[category] = ItemCategory.objects.get_or_create(
            company=company,
            branch=branch,
            name=category,
        )[0]

        for subcategory in subcategories:

            subs[subcategory] = ItemSubCategory.objects.get_or_create(
                company=company,
                branch=branch,
                name=subcategory,
            )[0]

    # -----------------------------------------------------
    # 3. MANUFACTURERS
    # -----------------------------------------------------

    makers = {}

    for name in MANUFACTURERS:

        makers[name] = ItemCompany.objects.get_or_create(
            company=company,
            branch=branch,
            name=name,
        )[0]

    # -----------------------------------------------------
    # 4. BRANDS
    # -----------------------------------------------------

    brands = {}

    for name in BRANDS:

        brands[name] = ItemBrand.objects.get_or_create(
            company=company,
            branch=branch,
            name=name,
        )[0]

    # -----------------------------------------------------
    # 5. INVENTORY PRODUCTS
    # -----------------------------------------------------

    created = 0
    existing = 0

    for idx, item in enumerate(ITEMS, start=1):

        (
            name,
            category,
            subcategory,
            manufacturer,
            brand,
            uom,
            cost,
            price,
            stock,
        ) = item

        inv, was_created = Inventory.objects.get_or_create(
            company=company,
            branch=branch,
            prod_name=name,

            defaults=_clean(
                Inventory,

                prod_name=name,
                alias_name=name.lower(),

                base_price=_money(price),
                ws_price=_money(price * 0.93),
                market_price=_money(price),

                cost=_money(cost),
                last_pur_price=_money(cost),
                min_base_sale_price=_money(cost),

                base_uom=units[uom],

                category=cats[category],
                subcategory=subs[subcategory],

                manufacturer=makers[manufacturer],
                brand=brands[brand],

                barcode=f"89601{idx:08d}",

                active=True,
                is_deleted=False,

                min_stock=max(1, stock * 0.20),
                max_stock=stock * 3,
                reorder=max(1, stock // 2),

                bal_qty=stock,
                sold_qty=0,
                purchase_qty=0,

                user=USER,
                date=None,
            ),
        )

        if was_created:
            created += 1
        else:
            existing += 1

    return {
        "company": str(company),
        "branch": str(branch),
        "units": len(units),
        "categories": len(cats),
        "subcategories": len(subs),
        "manufacturers": len(makers),
        "brands": len(brands),
        "total_products": len(ITEMS),
        "inventory_created": created,
        "inventory_existing": existing,
    }


# ---------------------------------------------------------
# CLEAR DUMMY INVENTORY
# ---------------------------------------------------------

@transaction.atomic
def clear_electronics_dummy_data(company_id=None, branch_id=None):

    Company = apps.get_model("configuration", "Company")
    Branch = apps.get_model("configuration", "Branch")

    company = (
        Company.objects.filter(pk=company_id).first()
        if company_id else Company.objects.first()
    )

    branch = (
        Branch.objects.filter(pk=branch_id).first()
        if branch_id else Branch.objects.first()
    )

    if not company or not branch:
        raise ValueError("Company and Branch are required.")

    # Delete only products belonging to this generator.
    # No transactions or master records are deleted.

    product_names = [item[0] for item in ITEMS]

    deleted, _ = Inventory.objects.filter(
        company=company,
        branch=branch,
        user=USER,
        prod_name__in=product_names,
    ).delete()

    return {
        "deleted_inventory_records": deleted,
        "message": "Electronics dummy inventory cleared.",
    }


@validate_license
@transaction.atomic
def inventory(request):
    
    # company = Company.objects.first()
    # branch = Branch.objects.first()
    # result = seed_laptop_masters(company, branch
    # create_electronics_dummy_data()

    
    
    
    can_view, message = get_user_perms(request, 'view_inventory')
    if not can_view:
        return redirect('page_not_found')
    
    # Inventory.objects.all().delete()
    company = request.user.userprofile.company
    branch = request.user.userprofile.branch
    form = InventoryForm()
    if request.method=='POST':
        try:
            with transaction.atomic():
                old_inv_id = request.POST.get('inv_id')
                if old_inv_id:
                    try:
                        old_inv_obj = Inventory.objects.get(inv_id=old_inv_id)
                        form = InventoryForm(request.POST, request.FILES, instance=old_inv_obj)
                    except Inventory.DoesNotExist:
                        form = InventoryForm(request.POST, request.FILES)
                else:
                    form = InventoryForm(request.POST, request.FILES)
                if form.is_valid():
                    inv_instance = form.save(commit=False)
                    inv_instance.company = company
                    inv_instance.branch = branch
                    has_new_image = 'prod_picture' in request.FILES
                    delete_image = request.POST.get('delete_image') == 'true'

                    if delete_image and not has_new_image:
                        inv_instance.prod_picture.delete(save=False)
                        inv_instance.prod_picture_thumb.delete(save=False)
                        inv_instance.image_updated_at = None

                    inv_instance.save()
                    if has_new_image:
                        process_product_image(inv_instance)
                        inv_instance.image_updated_at = timezone.now()
                        inv_instance.save(update_fields=['prod_picture','prod_picture_thumb','image_updated_at'])




                    # inv_instance.save()
                    return redirect('inventory')
                else:
                    print(form.errors)
                    return redirect('inventory')
        except Exception as e:
            print(f"Error saving inventory item: {e}")
            return redirect('inventory')

    some_inventory_products = Inventory.objects.filter(company =company, branch = branch).values('inv_id','prod_name', 'prod_picture_thumb').order_by('-inv_id')[:15] 
    context = {
        'form': form,
        'company_id': company.id,
        'branch_id': branch.id,
        'some_inventory_products':some_inventory_products
    }
    return render(request, 'inventory/inventory.html', context)




def get_item_by_id(request, inv_id):
    inventory = Inventory.objects.filter(
        company=request.user.userprofile.company, 
        branch=request.user.userprofile.branch, 
        inv_id=inv_id
    ).first()
    
    if not inventory:
        return JsonResponse({'success':False, 'message':'Item not found. Please Refresh Your Offline Inventory!'})

    # FIXED: Build data manually, skip file fields
    data = {}
    
    # Get all concrete fields except files
    for field in Inventory._meta.concrete_fields:
        field_name = field.name
        if field_name in ['company', 'branch', 'prod_picture', 'prod_picture_thumb']:
            continue
            
        value = getattr(inventory, field_name)
        
        if value is None:
            data[field_name] = None
        elif hasattr(value, 'strftime'):  # date/datetime
            data[field_name] = value.strftime('%Y-%m-%d')
        elif hasattr(field, 'related_model') and field.related_model:  # FK
            data[field_name] = value.pk if value else None
        else:
            data[field_name] = value

    data['inv_id'] = inventory.inv_id
    
    # Add image urls separately as strings
    try:
        data['prod_picture_url'] = inventory.prod_picture.url if inventory.prod_picture else None
    except:
        data['prod_picture_url'] = None
        
    try:
        data['prod_picture_thumb_url'] = inventory.prod_picture_thumb.url if getattr(inventory, 'prod_picture_thumb', None) and inventory.prod_picture_thumb else None
    except:
        data['prod_picture_thumb_url'] = None

    # For backward compatibility, don't send file objects
    data['prod_picture'] = None
    data['prod_picture_thumb'] = None

    return JsonResponse({'success':True, 'data':data})




# def get_item_by_id(request , inv_id):
#     inventory = Inventory.objects.filter(company = request.user.userprofile.company, branch = request.user.userprofile.branch, inv_id=inv_id).first()
#     if not inventory:
#         return JsonResponse({'success':False, 'message':'Item not found. Pleae Refresh Your Offline Inventory!'})

#     form = InventoryForm(instance=inventory)
#     data = {}
#     for field in form:
#         # print(field.name)
#         data[field.name] = field.value()
#         if field.name == 'date' and field.value() is not None:
#             data[field.name] = field.value().strftime('%Y-%m-%d')
#         elif field.name == 'expiry_date' and field.value() is not None:
#             data[field.name] = field.value().strftime('%Y-%m-%d')
#         else:
#             data[field.name] = field.value()

#     data['inv_id'] = inventory.inv_id
#     if inventory.prod_picture:
#         data['prod_picture_url'] = inventory.prod_picture.url
#     if inventory.prod_picture_thumb:
#         data['prod_picture_thumb_url'] = inventory.prod_picture_thumb.url
#     return JsonResponse({'success':True, 'data':data})