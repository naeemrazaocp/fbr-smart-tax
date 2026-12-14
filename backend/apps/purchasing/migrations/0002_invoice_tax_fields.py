import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("purchasing", "0001_initial"), ("taxation", "0001_initial")]
    operations = [
        migrations.AddField(model_name="purchaseinvoice", name="tax_total", field=models.DecimalField(decimal_places=2, default=0, max_digits=18)),
        migrations.AddField(model_name="purchaseinvoiceline", name="tax_code", field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoice_lines", to="taxation.taxcode")),
        migrations.AddField(model_name="purchaseinvoiceline", name="tax_rate_snapshot", field=models.DecimalField(blank=True, decimal_places=4, max_digits=9, null=True)),
        migrations.AddField(model_name="purchaseinvoiceline", name="tax_amount", field=models.DecimalField(decimal_places=2, default=0, max_digits=18)),
    ]
