"""
apps/sale/deals.py
==================
Deals screens + APIs (list, create, edit, activate/deactivate, delete).

A deal is a normal `inventory.Inventory` row (`is_deal=True`) with its own
price, plus `sale.models.DealItem` rows describing what is included.
Stock and cost always come from the included items (see services/deals.py).
"""

import json
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_GET, require_POST

from apps.configuration.models import Company, Branch
from apps.inventory.models import Inventory, ItemCategory
from apps.myglobal.services.helpers import get_user_perms
from apps.sale.models import DealItem

DEAL_CATEGORY_NAME = "Deals"


# ─── helpers ───────────────────────────────────────────────────────────────────

def _tenant(request):
    profile = getattr(request.user, "userprofile", None)
    company = getattr(profile, "company", None) or Company.objects.first()
    branch = getattr(profile, "branch", None) or (
        Branch.objects.filter(company=company).first() if company else None
    )
    return company, branch


def _dec(value, default="0"):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _get_or_create_deal_category(company, branch):
    cat, _ = ItemCategory.objects.get_or_create(
        company=company, branch=branch, name=DEAL_CATEGORY_NAME
    )
    return cat


def _deal_payload(inv):
    return {
        "inv_id": inv.inv_id,
        "prod_name": inv.prod_name,
        "base_price": float(inv.base_price or 0),
        "active": bool(inv.active),
        "category": inv.category.name if inv.category_id else "",
        "has_image": bool(inv.prod_picture_thumb),
        "image_url": inv.prod_picture_thumb.url if inv.prod_picture_thumb else "",
    }


# ─── screens ───────────────────────────────────────────────────────────────────

@login_required
def deals_page(request):
    can_view, _msg = get_user_perms(request, "view_inventory")
    if not can_view:
        return redirect("page_not_found")

    company, branch = _tenant(request)

    deals = (
        Inventory.objects.filter(
            company=company, branch=branch, is_deal=True, is_deleted=False
        )
        .select_related("category")
        .annotate(component_count=Count("deal_components"))
        .order_by("-active", "prod_name")
    )

    # Components per deal in ONE query (no N+1)
    components = {}
    for row in (
        DealItem.objects.filter(deal__in=[d.inv_id for d in deals])
        .select_related("component")
        .order_by("sort_order", "id")
    ):
        components.setdefault(row.deal_id, []).append(
            {"name": row.component.prod_name, "qty": float(row.qty)}
        )

    cards = []
    for d in deals:
        item = _deal_payload(d)
        item["component_count"] = d.component_count
        item["components"] = components.get(d.inv_id, [])
        cards.append(item)

    return render(request, "sale/deals.html", {
        "user": request.user,
        "deals": cards,
        "config": {},
    })


@login_required
def deal_form(request, inv_id=None):
    can_add, _m = get_user_perms(request, "add_item")
    can_edit, _m2 = get_user_perms(request, "edit_item")
    if not (can_add or can_edit):
        return redirect("page_not_found")

    company, branch = _tenant(request)
    deal = None
    rows = []

    if inv_id:
        deal = Inventory.objects.filter(
            inv_id=inv_id, company=company, branch=branch, is_deal=True,
            is_deleted=False,
        ).first()
        if not deal:
            return redirect("sale:deals")
        rows = [
            {
                "inv_id": r.component_id,
                "prod_name": r.component.prod_name,
                "qty": float(r.qty),
                "price": float(r.component.base_price or 0),
            }
            for r in DealItem.objects.filter(deal_id=deal.inv_id)
            .select_related("component")
            .order_by("sort_order", "id")
        ]

    return render(request, "sale/deal_form.html", {
        "user": request.user,
        "deal": deal,
        "deal_card": _deal_payload(deal) if deal else None,
        "rows": rows,
        "rows_json": json.dumps(rows),
        "deal_json": json.dumps(_deal_payload(deal) if deal else None),
        "config": {},
    })


# ─── APIs ──────────────────────────────────────────────────────────────────────

@login_required
@require_GET
def api_items(request):
    """Item picker for the deal component rows (deals cannot contain deals)."""
    company, branch = _tenant(request)
    q = (request.GET.get("q") or "").strip()

    qs = Inventory.objects.filter(
        company=company, branch=branch, active=True, is_deleted=False
    ).exclude(is_deal=True)

    if q:
        qs = qs.filter(
            Q(prod_name__icontains=q)
            | Q(alias_name__icontains=q)
            | Q(barcode__icontains=q)
        )

    rows = qs.only("inv_id", "prod_name", "base_price", "category").order_by("prod_name")[:20]
    return JsonResponse({
        "success": True,
        "results": [
            {
                "inv_id": r.inv_id,
                "prod_name": r.prod_name,
                "base_price": float(r.base_price or 0),
            }
            for r in rows
        ],
    })


@login_required
@require_GET
def api_deals(request):
    """
    Deals + their contents, for the touch POS grid and for offline printing.
    Shape: {deals:[{inv_id, prod_name, price, items:[{inv_id,name,qty}]}], category}
    """
    company, branch = _tenant(request)

    deal_rows = list(
        Inventory.objects.filter(
            company=company, branch=branch, is_deal=True, active=True, is_deleted=False
        ).only("inv_id", "prod_name", "prod_name_ur", "base_price",
               "prod_picture_thumb", "category")
    )
    ids = [d.inv_id for d in deal_rows]

    contents = {}
    for row in (
        DealItem.objects.filter(deal_id__in=ids)
        .select_related("component")
        .order_by("sort_order", "id")
    ):
        contents.setdefault(row.deal_id, []).append({
            "inv_id": row.component_id,
            "name": row.component.prod_name,
            "qty": str(row.qty),
            "rate_cost": str(row.component.last_pur_price or row.component.cost or 0),
        })

    return JsonResponse({
        "success": True,
        "deals": [
            {
                "inv_id": d.inv_id,
                "prod_name": d.prod_name,
                "prod_name_ur": d.prod_name_ur or "",
                "base_price": str(d.base_price or 0),
                "category": d.category.name if d.category_id else DEAL_CATEGORY_NAME,
                "image": d.prod_picture_thumb.url if d.prod_picture_thumb else "",
                "items": contents.get(d.inv_id, []),
            }
            for d in deal_rows
        ],
    })


@login_required
@require_POST
def deal_save(request):
    """
    Create or update a deal.

    Accepts JSON (used by the touch POS / JS) or a normal form post (with an
    optional image upload, handled exactly like the inventory screen).
    """
    can_add, m_add = get_user_perms(request, "add_item")
    can_edit, m_edit = get_user_perms(request, "edit_item")

    company, branch = _tenant(request)
    if not company or not branch:
        return JsonResponse({"success": False, "message": "Company/Branch not set"}, status=400)

    try:
        if request.content_type and "application/json" in request.content_type:
            payload = json.loads(request.body.decode("utf-8") or "{}")
        else:
            payload = request.POST.dict()
            payload["components"] = json.loads(request.POST.get("components_json") or "[]")
            payload["active"] = request.POST.get("active") in ("on", "true", "1", "True")
    except Exception:
        return JsonResponse({"success": False, "message": "Invalid payload"}, status=400)

    deal_id = payload.get("deal_id") or payload.get("inv_id")
    name = (payload.get("prod_name") or payload.get("name") or "").strip()
    price = _dec(payload.get("base_price") or payload.get("price") or 0)
    is_active = payload.get("active", True)
    is_active = is_active in (True, "true", "1", 1, "on", "True")
    notes = (payload.get("notes") or "").strip()

    components_raw = payload.get("components") or []
    components = []
    seen = set()
    for row in components_raw:
        inv = row.get("inv_id") or row.get("id")
        qty = _dec(row.get("qty") or 0)
        if not inv:
            continue
        inv = int(inv)
        if inv in seen:
            return JsonResponse({"success": False, "message": "Same item added twice in the deal."})
        if qty <= 0:
            return JsonResponse({"success": False, "message": "Component qty must be greater than 0."})
        seen.add(inv)
        components.append((inv, qty))

    if not name:
        return JsonResponse({"success": False, "message": "Deal name is required."})
    if price < 0:
        return JsonResponse({"success": False, "message": "Deal price cannot be negative."})
    if not components:
        return JsonResponse({"success": False, "message": "Add at least one item to the deal."})

    # Components must be real, active, non-deal items of this tenant
    comp_items = Inventory.objects.filter(
        inv_id__in=[c[0] for c in components], company=company, branch=branch
    ).exclude(is_deal=True)
    comp_map = {i.inv_id: i for i in comp_items}
    missing = [c[0] for c in components if c[0] not in comp_map]
    if missing:
        return JsonResponse({
            "success": False,
            "message": f"Item(s) not found or not allowed: {missing}",
        })

    with transaction.atomic():
        if deal_id:
            if not can_edit:
                return JsonResponse({"success": False, "message": m_edit}, status=403)
            deal = Inventory.objects.filter(
                inv_id=deal_id, company=company, branch=branch, is_deal=True
            ).first()
            if not deal:
                return JsonResponse({"success": False, "message": "Deal not found"}, status=404)
        else:
            if not can_add:
                return JsonResponse({"success": False, "message": m_add}, status=403)
            deal = Inventory(company=company, branch=branch, is_deal=True)
            deal.user = request.user.username

        deal.prod_name = name
        deal.base_price = price
        deal.active = is_active
        deal.category = _get_or_create_deal_category(company, branch)
        deal.updated_by = request.user.username
        deal.save()

        # Replace the component list (simple + always consistent)
        DealItem.objects.filter(deal_id=deal.inv_id).delete()
        DealItem.objects.bulk_create([
            DealItem(
                company=company, branch=branch,
                deal_id=deal.inv_id, component_id=comp_id,
                qty=qty, sort_order=index,
            )
            for index, (comp_id, qty) in enumerate(components)
        ])

        # Optional picture — same pipeline as the inventory screen
        if "prod_picture" in request.FILES:
            try:
                from django.utils import timezone
                from apps.inventory.services.image_service import process_product_image
                deal.prod_picture = request.FILES["prod_picture"]
                deal.save(update_fields=["prod_picture"])
                process_product_image(deal)
                deal.image_updated_at = timezone.now()
                deal.save(update_fields=["prod_picture", "prod_picture_thumb", "image_updated_at"])
            except Exception as img_err:
                print("Deal image failed:", img_err)

    return JsonResponse({
        "success": True,
        "message": "Deal saved",
        "deal": _deal_payload(deal),
    })


@login_required
@require_POST
def deal_toggle(request):
    can_edit, msg = get_user_perms(request, "edit_item")
    if not can_edit:
        return JsonResponse({"success": False, "message": msg}, status=403)

    company, branch = _tenant(request)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        data = {}

    deal = Inventory.objects.filter(
        inv_id=data.get("inv_id"), company=company, branch=branch, is_deal=True
    ).first()
    if not deal:
        return JsonResponse({"success": False, "message": "Deal not found"}, status=404)

    deal.active = not bool(deal.active)
    deal.save(update_fields=["active"])
    return JsonResponse({"success": True, "active": bool(deal.active)})


@login_required
@require_POST
def deal_delete(request):
    can_edit, msg = get_user_perms(request, "edit_item")
    if not can_edit:
        return JsonResponse({"success": False, "message": msg}, status=403)

    company, branch = _tenant(request)
    try:
        data = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        data = {}

    deal = Inventory.objects.filter(
        inv_id=data.get("inv_id"), company=company, branch=branch, is_deal=True
    ).first()
    if not deal:
        return JsonResponse({"success": False, "message": "Deal not found"}, status=404)

    # Soft delete, exactly like inventory items (old bills keep their snapshot)
    deal.is_deleted = True
    deal.active = False
    deal.save(update_fields=["is_deleted", "active"])
    return JsonResponse({"success": True, "message": "Deal removed"})
