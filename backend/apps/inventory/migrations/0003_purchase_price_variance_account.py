import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("accounting", "0002_initial"),
        ("inventory", "0003_stock_return_types"),
    ]

    operations = [
        migrations.AddField(
            model_name="inventoryaccountmapping",
            name="purchase_price_variance_account",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="inventory_purchase_price_variance_mappings",
                to="accounting.account",
            ),
        ),
    ]
