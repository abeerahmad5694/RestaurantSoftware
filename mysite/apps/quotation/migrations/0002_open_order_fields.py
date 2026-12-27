from django.db import migrations, models


FIELDS = [
    ('is_restaurant_order', models.BooleanField(db_index=True, default=False)),
    ('header_order_type', models.CharField(blank=True, default='', max_length=20)),
    ('header_table_no', models.CharField(blank=True, default='', max_length=30)),
    ('header_status', models.CharField(
        choices=[('OPEN', 'Open (not sent to kitchen)'),
                 ('KOT', 'Sent to kitchen'),
                 ('BILLED', 'Converted to invoice')],
        db_index=True, default='OPEN', max_length=10)),
    ('client_uuid', models.CharField(blank=True, db_index=True, default='', max_length=80)),
    ('header_customer_info', models.CharField(blank=True, default='', max_length=255)),
    ('header_kot_no', models.IntegerField(blank=True, null=True)),
    ('header_kot_state', models.JSONField(blank=True, default=dict)),
    ('header_settled_bill_no', models.IntegerField(blank=True, null=True)),
    ('header_lock_user', models.CharField(blank=True, default='', max_length=150)),
    ('header_lock_at', models.DateTimeField(blank=True, null=True)),
    ('row_deal_items', models.JSONField(blank=True, default=list)),
]


def _field_ops():
    """Add the same fields to the live model and to its simple-history mirror."""
    ops = []
    for model_name in ('quotation', 'historicalquotation'):
        for name, field in FIELDS:
            ops.append(
                migrations.AddField(
                    model_name=model_name,
                    name=name,
                    field=field.clone(),
                )
            )
    return ops


class Migration(migrations.Migration):

    dependencies = [
        ('quotation', '0001_initial'),
    ]

    operations = _field_ops()
