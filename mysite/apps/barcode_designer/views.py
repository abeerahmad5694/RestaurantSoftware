import json
from decimal import Decimal

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from apps.configuration.selectors import get_company_config
from apps.inventory.models import Inventory, ItemCategory
from apps.purchase.models import Purchase
from apps.sale.models import Invoice

from .models import BarcodeTemplate
from .services.code128 import code128_svg, generate_structured_13


def _user_company_branch(request):
    profile = getattr(request.user, 'userprofile', None)
    return getattr(profile, 'company', None), getattr(profile, 'branch', None)


def _default_template_dict():
    return {
        'id': None,
        'category_id': None,
        'category_name': 'Default (All Categories)',
        'name': 'Default',
        'show_product_name': True,
        'show_serial_no': True,
        'show_price': True,
        'show_category': False,
        'show_inv_id': True,
        'label_width_mm': 50.0,
        'label_height_mm': 25.0,
        'columns_per_row': 2,
        'gap_mm': 2.0,
        'barcode_mode': 'structured_13',
    }


def _get_templates_map(company, branch):
    qs = BarcodeTemplate.objects.select_related('category')
    if company:
        qs = qs.filter(company=company)
    if branch:
        qs = qs.filter(branch=branch)

    templates_map = {'default': _default_template_dict()}
    for tpl in qs:
        key = str(tpl.category_id) if tpl.category_id else 'default'
        templates_map[key] = tpl.to_dict()
    return templates_map


def _serialize_inventory_for_label(inv, bill_qty=1):
    serial_no = (inv.serial_no or '').strip()
    is_serial = bool(serial_no) or inv.tracking_type == 'SERIAL'
    barcode_value = serial_no if is_serial else (inv.barcode or inv.manualbc or str(inv.inv_id))
    qty_dec = abs(Decimal(str(bill_qty or 1)))
    if qty_dec == 0:
        qty_dec = Decimal('1')
    copies = max(1, int(qty_dec) or 1)
    bill_qty_val = int(qty_dec) if qty_dec == int(qty_dec) else float(qty_dec)
    default_svg = code128_svg(barcode_value)
    if is_serial:
        s13_val = barcode_value
        s13_svg = default_svg
    else:
        s13_val = generate_structured_13(inv.inv_id, qty_dec)
        s13_svg = code128_svg(s13_val)
    return {
        'inv_id': inv.inv_id,
        'prod_name': inv.prod_name or '',
        'serial_no': serial_no,
        'tracking_type': 'SERIAL' if is_serial else 'QTY',
        'is_serial': is_serial,
        'barcode_value': barcode_value,
        'structured_13_value': s13_val,
        'price': float(inv.base_price or 0),
        'category_id': inv.category_id,
        'category_name': inv.category.name if inv.category_id and inv.category else '',
        'bill_qty': 1 if is_serial else bill_qty_val,
        'copies': 1 if is_serial else copies,
        'svg': default_svg,
        'structured_13_svg': s13_svg,
    }


@login_required
def barcode_studio(request):
    company, branch = _user_company_branch(request)
    categories_qs = ItemCategory.objects.all().order_by('name')
    if company:
        categories_qs = categories_qs.filter(company=company)
    if branch:
        categories_qs = categories_qs.filter(branch=branch)

    categories = list(categories_qs.values('id', 'name'))
    templates_map = _get_templates_map(company, branch)
    config_data, _ = get_company_config(
        company.id if company else None,
        branch.id if branch else None,
    )
    currency_symbol = (config_data.get('general') or {}).get('currency_symbol', 'Rs')

    return render(request, 'barcode_designer/index.html', {
        'categories': categories,
        'templates_json': json.dumps(templates_map),
        'default_template': templates_map['default'],
        'currency_symbol': currency_symbol,
    })


@login_required
@require_GET
def load_bill_items(request):
    bill_type = (request.GET.get('bill_type') or 'purchase').strip().lower()
    raw_bill_no = (request.GET.get('bill_no') or '').strip()

    if bill_type not in ('purchase', 'sale'):
        return JsonResponse({'success': False, 'message': 'Invalid bill type.'}, status=400)
    try:
        bill_no = int(raw_bill_no)
    except ValueError:
        return JsonResponse({'success': False, 'message': 'Enter a valid bill number.'}, status=400)

    company, branch = _user_company_branch(request)
    model = Purchase if bill_type == 'purchase' else Invoice
    rows_qs = model.objects.filter(bill_no=bill_no)
    if company:
        rows_qs = rows_qs.filter(company=company)
    if branch:
        rows_qs = rows_qs.filter(branch=branch)

    bill_rows = list(rows_qs.values('inv_id', 'prod_name', 'category', 'qty', 'rate').order_by('id'))
    if not bill_rows:
        return JsonResponse({
            'success': False,
            'message': f'{bill_type.title()} bill #{bill_no} not found.',
        }, status=404)

    inv_ids = [r['inv_id'] for r in bill_rows if r.get('inv_id')]
    inv_qs = Inventory.objects.filter(inv_id__in=inv_ids).select_related('category')
    if company:
        inv_qs = inv_qs.filter(company=company)
    inv_map = {inv.inv_id: inv for inv in inv_qs}

    items = []
    for row in bill_rows:
        inv_id = row.get('inv_id')
        if not inv_id:
            continue
        inv = inv_map.get(inv_id)
        if inv:
            items.append(_serialize_inventory_for_label(inv, bill_qty=row.get('qty') or 1))
        else:
            qty_dec = abs(Decimal(str(row.get('qty') or 1)))
            if qty_dec == 0:
                qty_dec = Decimal('1')
            copies = max(1, int(qty_dec) or 1)
            bill_qty_val = int(qty_dec) if qty_dec == int(qty_dec) else float(qty_dec)
            bc_val = str(inv_id)
            s13_val = generate_structured_13(inv_id, qty_dec)
            items.append({
                'inv_id': inv_id,
                'prod_name': row.get('prod_name') or f'Item #{inv_id}',
                'serial_no': '',
                'tracking_type': 'QTY',
                'is_serial': False,
                'barcode_value': bc_val,
                'structured_13_value': s13_val,
                'price': float(row.get('rate') or 0),
                'category_id': None,
                'category_name': row.get('category') or '',
                'bill_qty': bill_qty_val,
                'copies': copies,
                'svg': code128_svg(bc_val),
                'structured_13_svg': code128_svg(s13_val),
            })

    return JsonResponse({
        'success': True,
        'bill_type': bill_type,
        'bill_no': bill_no,
        'items': items,
    })


@login_required
@require_GET
def get_item_detail(request, inv_id):
    company, _ = _user_company_branch(request)
    qs = Inventory.objects.select_related('category').filter(inv_id=inv_id)
    if company:
        qs = qs.filter(company=company)
    inv = qs.first()
    if not inv:
        return JsonResponse({'success': False, 'message': 'Item not found.'}, status=404)
    return JsonResponse({'success': True, 'item': _serialize_inventory_for_label(inv, bill_qty=1)})


@login_required
@require_POST
def save_template(request):
    try:
        data = json.loads(request.body or b'{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'message': 'Invalid JSON payload.'}, status=400)

    company, branch = _user_company_branch(request)
    raw_cat_id = data.get('category_id')
    category = None
    if raw_cat_id not in (None, '', 'default'):
        try:
            cat_qs = ItemCategory.objects.filter(id=int(raw_cat_id))
            if company:
                cat_qs = cat_qs.filter(company=company)
            category = cat_qs.first()
            if not category:
                return JsonResponse({'success': False, 'message': 'Category not found.'}, status=404)
        except (ValueError, TypeError):
            return JsonResponse({'success': False, 'message': 'Invalid category.'}, status=400)

    def _dec(val, default, lo, hi):
        try:
            d = Decimal(str(val))
        except Exception:
            d = Decimal(str(default))
        return max(Decimal(str(lo)), min(Decimal(str(hi)), d))

    width_mm = _dec(data.get('label_width_mm'), 50.0, 15, 210)
    height_mm = _dec(data.get('label_height_mm'), 25.0, 10, 297)
    gap_mm = _dec(data.get('gap_mm'), 2.0, 0, 20)
    try:
        cols = max(1, min(10, int(data.get('columns_per_row') or 2)))
    except (ValueError, TypeError):
        cols = 2

    barcode_mode = (data.get('barcode_mode') or 'structured_13').strip()
    if barcode_mode not in ('default', 'structured_13'):
        barcode_mode = 'structured_13'

    lookup = {'company': company, 'branch': branch, 'category': category}
    tpl = BarcodeTemplate.objects.filter(**lookup).first() or BarcodeTemplate(**lookup)
    tpl.name = category.name if category else 'Default'
    tpl.show_product_name = bool(data.get('show_product_name', True))
    tpl.show_serial_no = bool(data.get('show_serial_no', True))
    tpl.show_price = bool(data.get('show_price', True))
    tpl.show_category = bool(data.get('show_category', False))
    tpl.show_inv_id = bool(data.get('show_inv_id', True))
    tpl.label_width_mm = width_mm
    tpl.label_height_mm = height_mm
    tpl.columns_per_row = cols
    tpl.gap_mm = gap_mm
    tpl.barcode_mode = barcode_mode
    tpl.save()

    return JsonResponse({'success': True, 'template': tpl.to_dict()})
