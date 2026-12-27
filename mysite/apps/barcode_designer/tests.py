import json
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from apps.configuration.models import Branch, Company, POSTerminal
from apps.inventory.models import Inventory, ItemCategory
from apps.purchase.models import Purchase
from apps.sale.models import Invoice
from apps.users.models import UserProfile

from .models import BarcodeTemplate
from .services.code128 import code128_encode, code128_svg, generate_structured_13


class Code128Tests(TestCase):
    def test_code128_svg_and_checksum(self):
        codes = code128_encode('SN-12345')
        self.assertEqual(codes[0], 104)  # Start B
        self.assertEqual(codes[-1], 106)  # Stop
        expected_chk = (codes[0] + sum(i * c for i, c in enumerate(codes[1:-2], start=1))) % 103
        self.assertEqual(codes[-2], expected_chk)

        svg = code128_svg('123456')
        self.assertIn('<svg ', svg)
        self.assertIn('<path d="', svg)
        self.assertIn('fill="#000"', svg)

    def test_generate_structured_13_format(self):
        code = generate_structured_13(54, 12)
        self.assertEqual(len(code), 13)
        self.assertTrue(code.isdigit())
        self.assertEqual(code[2:7], '00054')
        self.assertEqual(code[7:12], '12000')

        code_dec = generate_structured_13(54, Decimal('12.8'))
        self.assertEqual(len(code_dec), 13)
        self.assertEqual(code_dec[2:7], '00054')
        self.assertEqual(code_dec[7:12], '12800')

        code_small = generate_structured_13(54, Decimal('12.008'))
        self.assertEqual(code_small[7:12], '12008')

        # Truncates >5 digits inv_id and >2 int digits safely
        big = generate_structured_13(1234567, Decimal('987.25'))
        self.assertEqual(len(big), 13)
        self.assertEqual(big[2:7], '34567')
        self.assertEqual(big[7:12], '87250')


class BarcodeDesignerViewTests(TestCase):
    def setUp(self):
        self.company = Company.objects.create(name='Barcode Co')
        self.branch = Branch.objects.create(name='Main', company=self.company)
        self.terminal = POSTerminal.objects.create(name='POS-1', company=self.company, branch=self.branch)
        User = get_user_model()
        self.user = User.objects.create_user(username='bc_user', password='pw')
        UserProfile.objects.create(user=self.user, company=self.company, branch=self.branch, terminal=self.terminal)
        self.client.force_login(self.user)

        self.cat = ItemCategory.objects.create(name='Laptops', company=self.company, branch=self.branch)
        self.serial_item = Inventory.objects.create(
            company=self.company,
            branch=self.branch,
            category=self.cat,
            prod_name='Dell Latitude',
            tracking_type='SERIAL',
            serial_no='SN-DL-001',
            base_price=Decimal('95000.00'),
        )
        self.qty_item = Inventory.objects.create(
            company=self.company,
            branch=self.branch,
            category=self.cat,
            prod_name='USB Mouse',
            barcode='890123456',
            base_price=Decimal('500.00'),
        )

    def test_studio_page_loads(self):
        res = self.client.get(reverse('barcode_designer:index'))
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, 'Barcode Studio')
        self.assertContains(res, 'Generate &amp; Print')

    def test_load_purchase_and_sale_bills_detects_serial_and_qty(self):
        Purchase.objects.create(
            company=self.company, branch=self.branch, bill_no=55, is_header=True,
            inv_id=self.serial_item.inv_id, prod_name=self.serial_item.prod_name, qty=Decimal('1'),
        )
        Purchase.objects.create(
            company=self.company, branch=self.branch, bill_no=55, is_header=False,
            inv_id=self.qty_item.inv_id, prod_name=self.qty_item.prod_name, qty=Decimal('7'),
        )

        res = self.client.get(reverse('barcode_designer:load_bill'), {'bill_type': 'purchase', 'bill_no': 55})
        self.assertEqual(res.status_code, 200)
        items = res.json()['items']
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]['tracking_type'], 'SERIAL')
        self.assertEqual(items[0]['barcode_value'], 'SN-DL-001')
        self.assertEqual(items[0]['copies'], 1)
        self.assertEqual(items[1]['tracking_type'], 'QTY')
        self.assertEqual(items[1]['barcode_value'], '890123456')
        self.assertEqual(items[1]['copies'], 7)
        s13 = items[1]['structured_13_value']
        self.assertEqual(len(s13), 13)
        self.assertEqual(s13[2:7], str(self.qty_item.inv_id)[-5:].zfill(5))
        self.assertEqual(s13[7:12], '07000')
        # SERIAL keeps serial_no even for structured_13_value
        self.assertEqual(items[0]['structured_13_value'], 'SN-DL-001')

        Invoice.objects.create(
            company=self.company, branch=self.branch, bill_no=88, is_header=True,
            inv_id=self.qty_item.inv_id, prod_name=self.qty_item.prod_name, qty=Decimal('3'),
        )
        res_sale = self.client.get(reverse('barcode_designer:load_bill'), {'bill_type': 'sale', 'bill_no': 88})
        self.assertEqual(res_sale.status_code, 200)
        self.assertEqual(res_sale.json()['items'][0]['copies'], 3)

    def test_save_category_template(self):
        res = self.client.post(
            reverse('barcode_designer:save_template'),
            data=json.dumps({
                'category_id': self.cat.id,
                'show_product_name': True,
                'show_serial_no': True,
                'show_price': False,
                'show_category': True,
                'show_inv_id': True,
                'label_width_mm': 38,
                'label_height_mm': 25,
                'columns_per_row': 3,
                'gap_mm': 1.5,
                'barcode_mode': 'structured_13',
            }),
            content_type='application/json',
        )
        self.assertEqual(res.status_code, 200)
        tpl = BarcodeTemplate.objects.get(company=self.company, branch=self.branch, category=self.cat)
        self.assertEqual(float(tpl.label_width_mm), 38.0)
        self.assertEqual(tpl.columns_per_row, 3)
        self.assertFalse(tpl.show_price)
        self.assertEqual(tpl.barcode_mode, 'structured_13')
