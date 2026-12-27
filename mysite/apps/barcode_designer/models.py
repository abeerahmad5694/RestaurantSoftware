from django.db import models


class BarcodeTemplate(models.Model):
    BARCODE_MODE_CHOICES = [
        ('default', 'Current Method (Barcode / SKU / Serial)'),
        ('structured_13', 'Structured 13-Digit'),
    ]

    company = models.ForeignKey(
        'configuration.Company',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    branch = models.ForeignKey(
        'configuration.Branch',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    category = models.ForeignKey(
        'inventory.ItemCategory',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        help_text='Null means default template for all categories',
    )
    name = models.CharField(max_length=100, default='Default')

    show_product_name = models.BooleanField(default=True)
    show_serial_no = models.BooleanField(default=True)
    show_price = models.BooleanField(default=True)
    show_category = models.BooleanField(default=False)
    show_inv_id = models.BooleanField(default=True)

    label_width_mm = models.DecimalField(max_digits=5, decimal_places=1, default=50.0)
    label_height_mm = models.DecimalField(max_digits=5, decimal_places=1, default=25.0)
    columns_per_row = models.PositiveSmallIntegerField(default=2)
    gap_mm = models.DecimalField(max_digits=4, decimal_places=1, default=2.0)
    barcode_mode = models.CharField(
        max_length=20,
        choices=BARCODE_MODE_CHOICES,
        default='structured_13',
    )

    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'barcode_template'
        ordering = ['category_id', 'id']

    def to_dict(self):
        return {
            'id': self.id,
            'category_id': self.category_id,
            'category_name': self.category.name if self.category_id and self.category else 'Default (All Categories)',
            'name': self.name,
            'show_product_name': self.show_product_name,
            'show_serial_no': self.show_serial_no,
            'show_price': self.show_price,
            'show_category': self.show_category,
            'show_inv_id': self.show_inv_id,
            'label_width_mm': float(self.label_width_mm),
            'label_height_mm': float(self.label_height_mm),
            'columns_per_row': int(self.columns_per_row),
            'gap_mm': float(self.gap_mm),
            'barcode_mode': self.barcode_mode or 'default',
        }

    def __str__(self):
        cat = self.category.name if self.category_id and self.category else 'Default'
        return f'{cat} ({self.label_width_mm}x{self.label_height_mm}mm)'
