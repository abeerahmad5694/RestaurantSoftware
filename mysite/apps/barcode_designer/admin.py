from django.contrib import admin
from .models import BarcodeTemplate


@admin.register(BarcodeTemplate)
class BarcodeTemplateAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'company',
        'branch',
        'category',
        'label_width_mm',
        'label_height_mm',
        'columns_per_row',
        'updated_at',
    )
    list_filter = ('company', 'branch', 'category')
