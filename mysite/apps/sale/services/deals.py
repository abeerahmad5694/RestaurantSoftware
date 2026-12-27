"""
apps/sale/services/deals.py
===========================
Deal (bundle) support for POS / touch POS.

Design
------
* A deal is a **normal `inventory.Inventory` row** with its own price, picture,
  category and `is_deal=True`. Nothing special is stored on it besides the flag.
* What the deal contains lives in `sale.models.DealItem` (company + branch
  scoped): one row per included item and the qty of that item per ONE deal.
* The bill keeps **one line** for the deal (its own price) and a JSON snapshot
  of its contents in `Invoice.row_deal_items` / `Quotation.row_deal_items`.
  The snapshot is what printing and stock reversal use — never today's DealItem
  rows — so editing a deal later can never change an old bill.

Stock + cost happen only at final payment (sale save):
    LAST_PUR_PRICE  -> handle_inventory_valuation() on every component
    FIFO/FEFO/LIFO/AVERAGE -> STOCK_OUT() on every component (ledger rows are
                              keyed by voucher_bill_no, so the existing
                              _reverse_voucher_stock() reverses them exactly)

Reversal rules implemented here
    * Bill edit  (LAST_PUR_PRICE): old rows' snapshots are added back BEFORE the
      old rows are deleted (ledger methods reverse themselves by bill_no).
    * Sale return (negative qty): component qty is negative, so stock goes back.
"""

from decimal import Decimal, InvalidOperation

from apps.inventory.models import Inventory
from apps.sale.models import DealItem

ZERO = Decimal("0")


def dec(value):
    """Safe Decimal conversion (payloads carry strings/floats/None)."""
    if value in (None, ""):
        return ZERO
    try:
        return Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return ZERO


# ─── Deal definition helpers ────────────────────────────────────────────────────

def get_components(deal_id, company_id=None, branch_id=None):
    """DealItem rows of one deal (ordered), optionally tenant-scoped."""
    qs = DealItem.objects.filter(deal_id=deal_id)
    if company_id:
        qs = qs.filter(company_id=company_id)
    if branch_id:
        qs = qs.filter(branch_id=branch_id)
    return list(qs.select_related("component").order_by("sort_order", "id"))


def deal_ids_for(items):
    """Return the set of inv_ids in `items` that are deals (single query)."""
    inv_ids = [i.get("inv_id") for i in items if i.get("inv_id")]
    if not inv_ids:
        return set()
    return set(
        Inventory.objects.filter(inv_id__in=inv_ids, is_deal=True)
        .values_list("inv_id", flat=True)
    )


def scale_snapshot(unit_items, qty):
    """
    Multiply a per-ONE-deal composition by the line qty.

    A negative qty (sale return) produces a negative snapshot, which flows
    straight through post_deal_stock() as stock going back in.
    """
    multiplier = dec(qty)
    out = []
    for entry in unit_items or []:
        if not isinstance(entry, dict) or not entry.get("inv_id"):
            continue
        out.append({
            "inv_id": int(entry["inv_id"]),
            "name": str(entry.get("name") or ""),
            "qty": str(dec(entry.get("qty")) * multiplier),
            "rate_cost": str(dec(entry.get("rate_cost", 0))),
        })
    return out


def build_snapshot(deal_id, deal_qty, company_id=None, branch_id=None):
    """
    Snapshot of what ONE saved deal line contains, already multiplied by the
    line qty:

        [{"inv_id": 12, "name": "Chicken Karahi", "qty": "2.000", "rate_cost": "900.00"}]

    Built from the deal definition as it is RIGHT NOW — only used for new lines.
    """
    unit_items = []
    for row in get_components(deal_id, company_id, branch_id):
        comp = row.component
        unit_items.append({
            "inv_id": comp.inv_id,
            "name": comp.prod_name or "",
            "qty": str(dec(row.qty)),
            "rate_cost": str(dec(comp.last_pur_price or comp.cost or 0)),
        })
    return scale_snapshot(unit_items, deal_qty)


def per_unit_snapshot(snapshot, line_qty):
    """Turn a stored (already multiplied) snapshot back into a per-1-deal one."""
    qty = dec(line_qty)
    if qty == 0:
        return []
    return [
        {
            "inv_id": e.get("inv_id"),
            "name": e.get("name") or "",
            "qty": str(dec(e.get("qty")) / qty),
            "rate_cost": str(dec(e.get("rate_cost", 0))),
        }
        for e in (snapshot or [])
        if e.get("inv_id")
    ]


# ─── Stock + cost posting ──────────────────────────────────────────────────────

def post_deal_stock(
    *,
    company_id,
    branch_id,
    voucher_date,
    voucher_bill_no,
    voucher_row_id,
    deal_inv_id,
    deal_qty,
    snapshot,
    valuation_method,
):
    """
    Deduct (or return) component stock for one deal line and return
    (total_cost, per_unit_cost) for the deal line itself.

    Called only at final payment, inside the caller's transaction.
    """
    total_cost = ZERO
    total_qty = ZERO

    for entry in snapshot:
        comp_qty = dec(entry.get("qty"))
        if comp_qty == 0:
            continue
        comp_inv_id = entry.get("inv_id")
        if not comp_inv_id:
            continue

        total_qty += comp_qty

        if valuation_method == "LAST_PUR_PRICE":
            # Same maths the normal-item path uses: last purchase price (or cost).
            inv = Inventory.objects.filter(inv_id=comp_inv_id).only(
                "last_pur_price", "cost"
            ).first()
            unit_cost = dec(inv.last_pur_price or inv.cost or 0) if inv else ZERO
            # handle_inventory_valuation subtracts qty for called_from='INV',
            # so a negative comp_qty (sale return) adds stock back.
            from apps.purchase.services.purchase_helpers import handle_inventory_valuation
            handle_inventory_valuation(
                comp_inv_id, comp_qty, 0, called_from="INV", update=False
            )
            total_cost += unit_cost * comp_qty
        else:
            from apps.inventory.services.valuation import STOCK_OUT
            is_return = comp_qty < 0
            row_cogs, _unit = STOCK_OUT(
                company_id=company_id,
                branch_id=branch_id,
                inventory_item_id=comp_inv_id,
                base_quantity_required=comp_qty,
                voucher_date=voucher_date,
                voucher_type="SALE_RETURN" if is_return else "SALE",
                voucher_bill_no=voucher_bill_no,
                voucher_row_id=voucher_row_id,
                is_update=False,  # the caller already reversed this bill_no
            )
            total_cost += dec(row_cogs)

    qty = dec(deal_qty)
    per_unit = (total_cost / qty) if qty != 0 else ZERO
    return total_cost, per_unit


def reverse_snapshot(*, company_id, branch_id, snapshot, valuation_method):
    """
    Add back exactly what a previous save deducted.

    Only needed for LAST_PUR_PRICE, because ledger-based methods store one
    StockLedger row per component under the same voucher_bill_no and the
    existing `_reverse_voucher_stock()` already restores them.
    """
    if valuation_method != "LAST_PUR_PRICE":
        return

    from apps.purchase.services.purchase_helpers import handle_inventory_valuation

    for entry in snapshot or []:
        comp_qty = dec(entry.get("qty"))
        comp_inv_id = entry.get("inv_id")
        if not comp_inv_id or comp_qty == 0:
            continue
        # negative qty => bal_qty increases => exactly undoes the deduction
        handle_inventory_valuation(
            comp_inv_id, -comp_qty, 0, called_from="INV", update=False
        )


# ─── Presentation helpers ─────────────────────────────────────────────────────

def snapshot_to_lines(snapshot):
    """(name, qty) pairs for printing a deal's contents. No prices on KOT."""
    return [
        {"name": e.get("name") or "", "qty": dec(e.get("qty"))}
        for e in (snapshot or [])
        if dec(e.get("qty")) != 0
    ]


def active_deals(company_id, branch_id):
    """Active deal items for the POS 'Deals' section."""
    return (
        Inventory.objects.filter(
            company_id=company_id,
            branch_id=branch_id,
            is_deal=True,
            active=True,
            is_deleted=False,
        )
        .only("inv_id", "prod_name", "prod_name_ur", "base_price", "prod_picture_thumb", "category")
        .order_by("prod_name")
    )
