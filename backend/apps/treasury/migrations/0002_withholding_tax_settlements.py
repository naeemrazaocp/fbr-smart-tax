from decimal import Decimal
import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("taxation", "0001_initial"),
        ("treasury", "0001_initial"),
    ]

    operations = [
        migrations.AddField(
            model_name="customerreceipt",
            name="withholding_tax_code",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="customer_receipts_withholding", to="taxation.taxcode"),
        ),
        migrations.AddField(
            model_name="customerreceipt",
            name="withholding_tax_rate_snapshot",
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=9, null=True),
        ),
        migrations.AddField(
            model_name="customerreceipt",
            name="withholding_tax_amount",
            field=models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=18),
        ),
        migrations.AddField(
            model_name="supplierpayment",
            name="withholding_tax_code",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="supplier_payments_withholding", to="taxation.taxcode"),
        ),
        migrations.AddField(
            model_name="supplierpayment",
            name="withholding_tax_rate_snapshot",
            field=models.DecimalField(blank=True, decimal_places=4, max_digits=9, null=True),
        ),
        migrations.AddField(
            model_name="supplierpayment",
            name="withholding_tax_amount",
            field=models.DecimalField(decimal_places=2, default=Decimal("0.00"), max_digits=18),
        ),
    ]
