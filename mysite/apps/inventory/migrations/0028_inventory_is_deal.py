from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('inventory', '0027_alter_inventory_condition_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='inventory',
            name='is_deal',
            field=models.BooleanField(
                blank=True, db_index=True, default=False,
                help_text='True if this item is a POS deal/bundle (contents in DealItem)',
                null=True,
            ),
        ),
    ]
