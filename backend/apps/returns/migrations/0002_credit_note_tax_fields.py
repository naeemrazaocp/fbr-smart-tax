from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("returns", "0001_initial"),
        ("sales", "0002_invoice_tax_fields"),
    ]
    operations = [
        migrations.AddField(model_name="creditnote", name="tax_total", field=models.DecimalField(decimal_places=2, default=0, max_digits=18)),
        migrations.AddField(model_name="creditnoteline", name="tax_amount", field=models.DecimalField(decimal_places=2, default=0, max_digits=18)),
    ]
