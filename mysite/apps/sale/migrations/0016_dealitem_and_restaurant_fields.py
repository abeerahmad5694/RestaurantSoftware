import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('configuration', '0012_companyconfiguration_stock_valuation_method'),
        ('inventory', '0028_inventory_is_deal'),
        ('sale', '0015_remove_invoice_valid_payment_mode_and_more'),
    ]

    operations = [
        # ── Restaurant / touch POS header info ──────────────────────────────
        migrations.AddField(
            model_name='invoice',
            name='header_order_type',
            field=models.CharField(
                blank=True, default='', max_length=20,
                help_text='dine_in / takeaway / delivery (restaurant touch POS)',
            ),
        ),
        migrations.AddField(
            model_name='invoice',
            name='header_table_no',
            field=models.CharField(
                blank=True, default='', max_length=30,
                help_text='Restaurant table number (dine-in only)',
            ),
        ),
        migrations.AddField(
            model_name='invoice',
            name='client_uuid',
            field=models.CharField(blank=True, db_index=True, default='', max_length=80),
        ),
        migrations.AddField(
            model_name='invoice',
            name='row_deal_items',
            field=models.JSONField(blank=True, default=list),
        ),
        migrations.AddField(
            model_name='historicalinvoice',
            name='header_order_type',
            field=models.CharField(
                blank=True, default='', max_length=20,
                help_text='dine_in / takeaway / delivery (restaurant touch POS)',
            ),
        ),
        migrations.AddField(
            model_name='historicalinvoice',
            name='header_table_no',
            field=models.CharField(
                blank=True, default='', max_length=30,
                help_text='Restaurant table number (dine-in only)',
            ),
        ),
        migrations.AddField(
            model_name='historicalinvoice',
            name='client_uuid',
            field=models.CharField(blank=True, db_index=True, default='', max_length=80),
        ),
        migrations.AddField(
            model_name='historicalinvoice',
            name='row_deal_items',
            field=models.JSONField(blank=True, default=list),
        ),
        # ── Deals: what is inside a deal item ───────────────────────────────
        migrations.CreateModel(
            name='DealItem',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('qty', models.DecimalField(decimal_places=3, default=1, help_text='Qty of this component per ONE deal', max_digits=12)),
                ('sort_order', models.IntegerField(default=0)),
                ('dateent', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('branch', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='configuration.branch')),
                ('company', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to='configuration.company')),
                ('component', models.ForeignKey(help_text='Item included in the deal', on_delete=django.db.models.deletion.PROTECT, related_name='used_in_deals', to='inventory.inventory')),
                ('deal', models.ForeignKey(help_text='The deal item (Inventory.is_deal = True)', on_delete=django.db.models.deletion.CASCADE, related_name='deal_components', to='inventory.inventory')),
            ],
            options={
                'verbose_name': 'Deal Item',
                'verbose_name_plural': 'Deal Items',
                'db_table': 'sale_dealitem',
                'ordering': ['sort_order', 'id'],
                'unique_together': {('deal', 'component')},
            },
        ),
    ]
