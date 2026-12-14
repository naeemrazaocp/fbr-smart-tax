from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("inventory", "0002_inventory_accounting")]
    operations = [
        migrations.AlterField(
            model_name="stockmovement",
            name="movement_type",
            field=models.CharField(
                choices=[
                    ("receipt", "Receipt"),
                    ("issue", "Issue"),
                    ("adjustment_in", "Adjustment In"),
                    ("adjustment_out", "Adjustment Out"),
                    ("customer_return", "Customer Return"),
                    ("supplier_return", "Supplier Return"),
                ],
                max_length=20,
            ),
        ),
    ]
