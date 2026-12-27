"""
apps/sale/touch_pos.py
======================
Touch POS screen + open-order logic (Hold / KOT / settle).

WHY THIS FILE EXISTS
--------------------
The normal POS (`sale/views.py` + `sale/api/*`) bills immediately. A restaurant
needs an order that lives BEFORE the bill: it is opened on a table, sent to the
kitchen in pieces, then settled once. That lifecycle is implemented here only —
`quotation/views.py` and `quotation/api/*` are left completely untouched, so the
normal quotation screen keeps working exactly as before.

ONE PLACE TO CHANGE THE STORAGE
-------------------------------
Open orders are stored in `OPEN_ORDER_MODEL` (below). Everything in this file
talks to it through that name only, so moving open orders to a dedicated table
later is a one-line change:

    OPEN_ORDER_MODEL = Quotation          # today (no new table)
    OPEN_ORDER_MODEL = RestaurantOrder    # later, if ever needed

Billing is NOT re-implemented here: the client posts the finished bill to the
existing `/sale/api/save_bills/`, which does stock + ledger exactly like today.
This module only marks the open order as settled, once.
"""

import json
from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from apps.configuration.selectors import get_company_config
from apps.myglobal.services.helpers import get_next_voucher, get_user_perms
from apps.quotation.models import Quotation
from apps.sale.models import Invoice

# ══════════════════════════════════════════════════════════════════════════════
# The single model used for open orders. Change it here and nowhere else.
OPEN_ORDER_MODEL = Quotation
# ══════════════════════════════════════════════════════════════════════════════

DEFAULT_TABLES = ["T1", "T2", "T3", "T4", "T5", "T6", "T7", "T8"]
OPEN_STATUSES = ("OPEN", "KOT")


# ─── small helpers ────────────────────────────────────────────────────────────

def dec(value, default="0"):
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal(default)


def _tenant(request):
    profile = getattr(request.user, "userprofile", None)
    return (
        getattr(profile, "company", None),
        getattr(profile, "branch", None),
        getattr(profile, "terminal", None),
    )


def _restaurant_conf(company, branch):
    config, _obj = get_company_config(
        company.id if company else None, branch.id if branch else None
    )
    return config.get("restaurant", {}) or {}, config.get("pos", {}) or {}


def _table_list(restaurant_conf):
    tables = restaurant_conf.get("tables") or DEFAULT_TABLES
    out = []
    for entry in tables:
        if isinstance(entry, dict):
            name = str(entry.get("no") or entry.get("name") or "").strip()
            seats = entry.get("seats") or 0
        else:
            name = str(entry).strip()
            seats = 0
        if name:
            out.append({"no": name, "seats": int(seats or 0)})
    return out


def _line_key(item):
    """
    Stable identity of an order line across saves/reloads, used for the KOT
    delta. Client row ids change on reload, so we key on what the kitchen
    actually cares about: item + remark + rate.
    """
    return "|".join([
        str(item.get("inv_id") or ""),
        (item.get("row_notes") or "").strip().lower(),
        str(dec(item.get("rate"))),
    ])


def _line_display_name(item):
    name = (item.get("prod_name") or item.get("product_description") or "").strip()
    return name


def _is_fresh(lock_at, minutes):
    if not lock_at:
        return False
    return (timezone.now() - lock_at).total_seconds() < (minutes * 60)


def _serialize_order(rows, restaurant_conf, request_user):
    """Turn one order's rows into the JSON the screen uses to resume."""
    header = next((r for r in rows if r.is_header), None)
    if not header:
        return None

    lock_minutes = int(restaurant_conf.get("lock_minutes") or 10)
    locked_by = ""
    if header.header_lock_user and _is_fresh(header.header_lock_at, lock_minutes):
        if header.header_lock_user != request_user.username:
            locked_by = header.header_lock_user

    # NOTE: like Invoice, the header row ALSO carries the first order line
    # (inv_id/qty/rate live on it). So we walk every row and keep the ones that
    # really are lines — skipping the header only when it holds no item.
    items = []
    for r in rows:
        if r.is_header and not r.inv_id and not (r.qty or 0):
            continue
        items.append({
            "inv_id": r.inv_id,
            "prod_name": r.prod_name,
            "category": r.category or "",
            "qty": float(r.qty or 0),
            "rate": float(r.rate or 0),
            "pack_qty": float(r.pack_qty or 1),
            "packing_mode": r.packing_mode or 1,
            "uom": r.uom or "",
            "row_discount_percent": float(r.row_discount_percent or 0),
            "row_discount_amount": float(r.row_discount_amount or 0),
            "row_net_total": float(r.row_net_total or 0),
            "row_notes": r.row_notes or "",
            "row_deal_items": r.row_deal_items or [],
        })

    return {
        "bill_no": header.bill_no,
        "order_uuid": header.client_uuid or "",
        "order_type": header.header_order_type or "",
        "table_no": header.header_table_no or "",
        "status": header.header_status or "OPEN",
        "customer_info": header.header_customer_info or "",
        "remarks": header.header_remarks or "",
        "rev": header.header_edit_count or 0,
        "kot_no": header.header_kot_no,
        "settled_bill_no": header.header_settled_bill_no,
        "locked_by": locked_by,
        "totals": {
            "item_total": float(header.header_item_total or 0),
            "discount_percent": float(header.header_discount_percent or 0),
            "discount_amount": float(header.header_discount_amount or 0),
            "delivery_charges": float(header.header_delivery_charges or 0),
            "gst_percent": float(header.header_gst_percent or 0),
            "gst_amount": float(header.header_gst_amount or 0),
            "msc_charges": float(header.header_msc_charges or 0),
            "net_total": float(header.header_net_total or 0),
            "total_items": header.header_total_items or 0,
        },
        "items": items,
        "opened_at": header.dateent.strftime("%H:%M") if header.dateent else "",
        "waiter": header.salesman or header.user or "",
    }


# ─── screen ───────────────────────────────────────────────────────────────────

@login_required
def touch_pos_page(request):
    can_create, _msg = get_user_perms(request, "create_invoice")
    if not can_create:
        return redirect("page_not_found")

    company, branch, terminal = _tenant(request)
    restaurant_conf, pos_conf = _restaurant_conf(company, branch)

    tables = _table_list(restaurant_conf)
    boot = {
        "today": timezone.now().strftime("%d/%m/%Y"),
        "tables": tables,
        "config": {"pos": pos_conf, "restaurant": restaurant_conf},
        "user": {
            "username": request.user.get_full_name() or request.user.username,
            "terminal": str(terminal) if terminal else "",
        },
    }

    return render(request, "sale/touch_pos.html", {
        "user": request.user,
        "date": boot["today"],
        "last_bill_amount": 0,
        "config": {
            "pos": pos_conf,
            "restaurant": restaurant_conf,
        },
        "restaurant_conf": restaurant_conf,
        "tables": tables,
        # JSON for the JS (never a Python repr — that is not valid JavaScript)
        "boot_json": json.dumps(boot, default=str),
    })


# ─── APIs ─────────────────────────────────────────────────────────────────────

@login_required
@require_GET
def api_tables(request):
    """Floor state: every configured table + its open order (if any)."""
    company, branch, _terminal = _tenant(request)
    restaurant_conf, _pos = _restaurant_conf(company, branch)
    lock_minutes = int(restaurant_conf.get("lock_minutes") or 10)

    open_orders = OPEN_ORDER_MODEL.objects.filter(
        company=company,
        branch=branch,
        is_restaurant_order=True,
        is_header=True,
        header_status__in=OPEN_STATUSES,
    ).only(
        "bill_no", "header_table_no", "header_order_type", "header_status",
        "header_net_total", "header_total_items", "dateent", "salesman", "user",
        "header_lock_user", "header_lock_at", "header_customer_info",
    )

    by_table = {}
    open_list = []
    for o in open_orders:
        info = {
            "bill_no": o.bill_no,
            "table_no": o.header_table_no or "",
            "order_type": o.header_order_type or "",
            "status": o.header_status,
            "net_total": float(o.header_net_total or 0),
            "items": o.header_total_items or 0,
            "opened_at": o.dateent.strftime("%H:%M") if o.dateent else "",
            "waiter": o.salesman or o.user or "",
            "customer_info": o.header_customer_info or "",
            "locked_by": (
                o.header_lock_user
                if o.header_lock_user
                and _is_fresh(o.header_lock_at, lock_minutes)
                and o.header_lock_user != request.user.username
                else ""
            ),
            "minutes_open": int((timezone.now() - o.dateent).total_seconds() // 60)
            if o.dateent else 0,
        }
        open_list.append(info)
        if info["table_no"]:
            by_table[info["table_no"]] = info

    tables = []
    for t in _table_list(restaurant_conf):
        info = by_table.get(t["no"])
        tables.append({
            "no": t["no"],
            "seats": t["seats"],
            "occupied": bool(info),
            "order": info or None,
        })

    return JsonResponse({
        "success": True,
        "tables": tables,
        "open_orders": sorted(open_list, key=lambda r: r["minutes_open"]),
        "lock_minutes": lock_minutes,
    })


@login_required
@require_GET
def api_order(request, bill_no):
    """Resume one open order (by bill_no) or by client_uuid (?uuid=...)."""
    company, branch, _terminal = _tenant(request)
    restaurant_conf, _pos = _restaurant_conf(company, branch)

    qs = OPEN_ORDER_MODEL.objects.filter(
        company=company, branch=branch, is_restaurant_order=True
    )
    uuid = (request.GET.get("uuid") or "").strip()
    if uuid:
        qs = qs.filter(client_uuid=uuid)
    else:
        qs = qs.filter(bill_no=bill_no)

    rows = list(qs.order_by("is_header", "id"))
    if not rows:
        return JsonResponse({"success": False, "message": "Order not found"}, status=404)

    data = _serialize_order(rows, restaurant_conf, request.user)
    if not data:
        return JsonResponse({"success": False, "message": "Order header missing"}, status=404)

    return JsonResponse({"success": True, "order": data})


@login_required
@require_POST
def api_save_order(request):
    """
    Hold OR KOT — one save flow.

    Payload
    -------
    {order_uuid, bill_no?, order_type, table_no, customer_info, remarks,
     rev?, mode: "hold"|"kot", items: [...], header totals...

    Returns the saved order, plus (for mode="kot") the KOT delta:
    only NEW items / increased qty, and CANCELLED qty for removals.
    Printing happens on the client; the server never prints.
    """
    can_create, msg = get_user_perms(request, "create_invoice")
    if not can_create:
        return JsonResponse({"success": False, "message": msg}, status=403)

    company, branch, terminal = _tenant(request)
    restaurant_conf, _pos = _restaurant_conf(company, branch)

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return JsonResponse({"success": False, "message": "Invalid JSON"}, status=400)

    items = payload.get("items") or []
    if not items:
        return JsonResponse({"success": False, "message": "No items provided"}, status=400)

    order_type = (payload.get("order_type") or "dine_in").strip()
    table_no = (payload.get("table_no") or "").strip()
    order_uuid = (payload.get("order_uuid") or "").strip()
    mode = (payload.get("mode") or "hold").strip().lower()
    rev = payload.get("rev")

    if order_type == "dine_in" and not table_no:
        return JsonResponse(
            {"success": False, "message": "Dine-in needs a table."}, status=400
        )
    if order_type != "dine_in":
        table_no = ""

    # ── Find the existing order (by uuid first, then bill_no) ────────────────
    existing_qs = OPEN_ORDER_MODEL.objects.filter(
        company=company, branch=branch, is_restaurant_order=True
    )
    if order_uuid:
        existing_qs = existing_qs.filter(client_uuid=order_uuid)
    elif payload.get("bill_no"):
        existing_qs = existing_qs.filter(bill_no=payload.get("bill_no"))
    else:
        existing_qs = existing_qs.none()

    existing_rows = list(existing_qs.order_by("is_header", "id"))
    header = next((r for r in existing_rows if r.is_header), None)

    # ── Optimistic concurrency: refuse to overwrite someone else's edit ─────
    if header and rev is not None and str(header.header_edit_count) != str(rev):
        return JsonResponse({
            "success": False,
            "message": "This order was changed by another user. Reload it.",
            "code": "STALE",
            "current_rev": header.header_edit_count,
            "bill_no": header.bill_no,
        }, status=409)

    # ── Someone else is editing it right now? ───────────────────────────────
    # The screen already blocks this, but a stale tab (or a direct call) must
    # be refused by the server too, otherwise two waiters could overwrite each
    # other. The lock expires on its own after restaurant.lock_minutes.
    lock_minutes = int(restaurant_conf.get("lock_minutes") or 10)
    if (
        header
        and header.header_lock_user
        and header.header_lock_user != request.user.username
        and _is_fresh(header.header_lock_at, lock_minutes)
    ):
        return JsonResponse({
            "success": False,
            "code": "LOCKED",
            "message": (
                f"{header.header_lock_user} is editing order #{header.bill_no}. "
                f"Try again in a moment."
            ),
            "bill_no": header.bill_no,
            "locked_by": header.header_lock_user,
        }, status=409)

    # ── Table must be free (only when opening a new table order) ────────────
    def table_taken_by_other():
        if not table_no:
            return None
        others = OPEN_ORDER_MODEL.objects.filter(
            company=company,
            branch=branch,
            is_restaurant_order=True,
            is_header=True,
            header_status__in=OPEN_STATUSES,
            header_table_no=table_no,
        ).exclude(client_uuid=order_uuid or "-")
        return others.first()

    if not header:
        taken = table_taken_by_other()
        if taken:
            return JsonResponse({
                "success": False,
                "code": "TABLE_TAKEN",
                "message": f"Table {table_no} already has an open order (#{taken.bill_no}).",
                "bill_no": taken.bill_no,
            }, status=409)

    old_state = (header.header_kot_state or {}) if header else {}
    old_kot_no = header.header_kot_no if header else None
    bill_no = header.bill_no if header else None
    prev_edit_count = header.header_edit_count if header else 0

    kot_lines = []
    cancel_lines = []

    with transaction.atomic():
        if not bill_no:
            # get_next_voucher() locks the Vchno row: two tills creating a table
            # order at the same instant are serialised, then re-check the table.
            bill_no = get_next_voucher("QOT")
            again = table_taken_by_other()
            if again:
                return JsonResponse({
                    "success": False,
                    "code": "TABLE_TAKEN",
                    "message": f"Table {table_no} already has an open order (#{again.bill_no}).",
                    "bill_no": again.bill_no,
                }, status=409)
        else:
            OPEN_ORDER_MODEL.objects.filter(
                company=company, branch=branch, bill_no=bill_no
            ).delete()

        # ── Build the line rows ─────────────────────────────────────────────
        rows = []
        item_total = Decimal("0")
        header_fields = {
            "bill_no": bill_no,
            "date": timezone.now().date(),
            "dateent": header.dateent if header else timezone.now(),
            "dateedit": timezone.now() if header else None,
            "user": header.user if header else str(request.user),
            "edit_by": str(request.user) if header else None,
            "header_edit_count": prev_edit_count + 1,
            "salesman": payload.get("waiter") or (header.salesman if header else str(request.user)),
            "company": company,
            "branch": branch,
            "posterminal": terminal,
            # restaurant fields
            "is_restaurant_order": True,
            "client_uuid": order_uuid or f"LOCAL-{bill_no}",
            "header_order_type": order_type,
            "header_table_no": table_no,
            "header_customer_info": (payload.get("customer_info") or "").strip()[:255],
            "header_remarks": payload.get("remarks") or "",
            "header_kot_no": old_kot_no,
            "header_kot_state": old_state,
            "header_settled_bill_no": header.header_settled_bill_no if header else None,
            "header_lock_user": request.user.username,
            "header_lock_at": timezone.now(),
            "header_discount_percent": dec(payload.get("discount_percent")),
            "header_delivery_charges": dec(payload.get("delivery_charges")),
            "header_gst_percent": dec(payload.get("gst_percent")),
            "header_msc_charges": dec(payload.get("msc_charges")),
            "header_acc_code": header.header_acc_code if header else 112000001,
        }

        for index, item in enumerate(items):
            qty = dec(item.get("qty"))
            rate = dec(item.get("rate"))
            gross = qty * rate
            disc_pct = dec(item.get("row_discount_percent"))
            disc_amt = dec(item.get("row_discount_amount"))
            if disc_amt == 0 and disc_pct:
                disc_amt = gross * disc_pct / Decimal("100")
            net = gross - disc_amt
            item_total += net

            rows.append(OPEN_ORDER_MODEL(
                **header_fields,
                is_header=(index == 0),
                inv_id=item.get("inv_id"),
                prod_name=_line_display_name(item),
                category=item.get("category") or "",
                qty=qty,
                rate=rate,
                uom=item.get("uom") or "",
                packing_mode=item.get("packing_mode") or 1,
                pack_qty=dec(item.get("pack_qty") or 1),
                row_discount_percent=disc_pct,
                row_discount_amount=disc_amt,
                row_net_total=net,
                row_notes=item.get("row_notes") or "",
                row_deal_items=item.get("row_deal_items") or [],
            ))


        # header-only totals live on the first row
        header_disc_pct = dec(payload.get("discount_percent"))
        header_disc_amt = item_total * header_disc_pct / Decimal("100")
        taxable = item_total - header_disc_amt + dec(payload.get("delivery_charges"))
        gst_amt = taxable * dec(payload.get("gst_percent")) / Decimal("100")
        net_total = taxable + gst_amt + dec(payload.get("msc_charges"))

        first = rows[0]
        first.header_total_items = len(items)
        first.header_item_total = item_total
        first.header_discount_amount = header_disc_amt
        first.header_gst_amount = gst_amt
        first.header_net_total = net_total
        # Sending a KOT marks the order as KOT; a plain hold keeps the last state
        # (so editing a sent order still shows "sent to kitchen").
        if mode == "kot" or (header and header.header_status == "KOT"):
            first.header_status = "KOT"
        else:
            first.header_status = "OPEN"

        OPEN_ORDER_MODEL.objects.bulk_create(rows)

        # dateent is auto_now_add, so bulk_create would stamp "now" on every
        # save. Put the ORIGINAL open time back on the header row.
        if header and header.dateent:
            OPEN_ORDER_MODEL.objects.filter(
                company=company, branch=branch, bill_no=bill_no, is_header=True
            ).update(dateent=header.dateent)

        # ── KOT delta (only for mode="kot") ────────────────────────────────
        kot_no = None
        if mode == "kot":
            current = {}   # key -> {"qty": Decimal, "name": str}
            by_key = {}
            for item in items:
                key = _line_key(item)
                bucket = current.setdefault(key, {
                    "qty": Decimal("0"),
                    "name": _line_display_name(item),
                })
                bucket["qty"] += dec(item.get("qty"))
                by_key[key] = item

            def _sent_qty(entry):
                """old_state values are {"qty":..,"name":..} (bare numbers tolerated)."""
                if isinstance(entry, dict):
                    return dec(entry.get("qty", 0)), (entry.get("name") or "")
                return dec(entry), ""

            for key, bucket in current.items():
                sent, _name = _sent_qty(old_state.get(key, 0))
                qty_now = bucket["qty"]
                item = by_key.get(key, {})
                if qty_now > sent:
                    kot_lines.append({
                        "name": bucket["name"],
                        "qty": float(qty_now - sent),
                        "notes": (item.get("row_notes") or "").strip(),
                        "deal_contents": item.get("deal_contents") or [],
                        "category": item.get("category") or "",
                    })
                elif qty_now < sent:
                    cancel_lines.append({
                        "name": bucket["name"],
                        "qty": float(sent - qty_now),
                        "notes": (item.get("row_notes") or "").strip(),
                        "category": item.get("category") or "",
                    })

            # Lines that disappeared completely -> cancel whatever was sent
            for key, entry in (old_state or {}).items():
                sent, sent_name = _sent_qty(entry)
                if key not in current and sent > 0:
                    cancel_lines.append({
                        "name": sent_name or key.split("|")[0],
                        "qty": float(sent),
                        "notes": (key.split("|")[1] if "|" in key else ""),
                        "category": "",
                    })

            if kot_lines or cancel_lines:
                kot_no = get_next_voucher("KOT")
                OPEN_ORDER_MODEL.objects.filter(
                    company=company, branch=branch, bill_no=bill_no, is_header=True
                ).update(
                    header_kot_no=kot_no,
                    header_kot_state={
                        k: {"qty": str(v["qty"]), "name": v["name"]}
                        for k, v in current.items()
                    },
                    header_status="KOT",
                )

        saved = list(
            OPEN_ORDER_MODEL.objects.filter(
                company=company, branch=branch, bill_no=bill_no
            ).order_by("is_header", "id")
        )

    return JsonResponse({
        "success": True,
        "mode": mode,
        "bill_no": bill_no,
        "order": _serialize_order(saved, restaurant_conf, request.user),
        "kot": {
            "printed": bool(kot_lines or cancel_lines),
            "kot_no": kot_no,
            "items": kot_lines,
            "cancels": cancel_lines,
            "table_no": table_no,
            "order_type": order_type,
        } if mode == "kot" else None,
    })


@login_required
@require_POST
def api_close_order(request):
    """
    Mark the open order as BILLED, once. Called after the invoice was saved.

    Idempotent: calling it twice (or after a retry) keeps the first bill number.
    """
    company, branch, _terminal = _tenant(request)

    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        return JsonResponse({"success": False, "message": "Invalid JSON"}, status=400)

    order_uuid = (payload.get("order_uuid") or "").strip()
    bill_no = payload.get("bill_no")
    invoice_no = payload.get("invoice_no")

    if not invoice_no:
        return JsonResponse({"success": False, "message": "invoice_no required"}, status=400)

    with transaction.atomic():
        qs = OPEN_ORDER_MODEL.objects.select_for_update().filter(
            company=company, branch=branch, is_restaurant_order=True
        )
        if order_uuid:
            qs = qs.filter(client_uuid=order_uuid)
        else:
            qs = qs.filter(bill_no=bill_no)

        header = qs.filter(is_header=True).first()
        if not header:
            return JsonResponse({"success": False, "message": "Order not found"}, status=404)

        if header.header_status == "BILLED":
            return JsonResponse({
                "success": True,
                "already": True,
                "bill_no": header.bill_no,
                "invoice_no": header.header_settled_bill_no,
            })

        qs.update(
            header_status="BILLED",
            header_settled_bill_no=invoice_no,
            header_lock_user="",
            header_lock_at=None,
        )

        return JsonResponse({
            "success": True,
            "bill_no": header.bill_no,
            "invoice_no": invoice_no,
        })


@login_required
@require_POST
def api_release_table(request):
    """Release the edit lock of a table/order (e.g. waiter closed the browser)."""
    company, branch, _terminal = _tenant(request)
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except Exception:
        payload = {}

    qs = OPEN_ORDER_MODEL.objects.filter(
        company=company, branch=branch, is_restaurant_order=True, is_header=True
    )
    if payload.get("order_uuid"):
        qs = qs.filter(client_uuid=payload.get("order_uuid"))
    else:
        qs = qs.filter(bill_no=payload.get("bill_no"))

    updated = qs.update(header_lock_user="", header_lock_at=None)
    return JsonResponse({"success": True, "released": bool(updated)})


@login_required
@require_GET
def api_heal_settled(request):
    """
    Auto-close orders whose invoice was already saved but whose close call was
    lost (refresh, network drop). Pure cleanup, safe to call on page load.
    """
    company, branch, _terminal = _tenant(request)

    open_headers = list(OPEN_ORDER_MODEL.objects.filter(
        company=company,
        branch=branch,
        is_restaurant_order=True,
        is_header=True,
        header_status__in=OPEN_STATUSES,
    ).only("id", "bill_no", "client_uuid"))

    if not open_headers:
        return JsonResponse({"success": True, "healed": 0})

    uuids = [f"QOT-{h.bill_no}" for h in open_headers]
    settled = dict(
        Invoice.objects.filter(
            company=company, branch=branch, client_uuid__in=uuids, is_header=True
        ).values_list("client_uuid", "bill_no")
    )

    healed = 0
    for h in open_headers:
        invoice_no = settled.get(f"QOT-{h.bill_no}")
        if invoice_no:
            OPEN_ORDER_MODEL.objects.filter(
                company=company, branch=branch, bill_no=h.bill_no
            ).update(
                header_status="BILLED",
                header_settled_bill_no=invoice_no,
                header_lock_user="",
                header_lock_at=None,
            )
            healed += 1

    return JsonResponse({"success": True, "healed": healed})
