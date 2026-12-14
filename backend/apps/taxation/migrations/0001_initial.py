import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [("accounting", "0002_initial"), ("tenants", "0001_initial")]
    operations = [
        migrations.CreateModel(
            name="TaxCode",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=40)),
                ("name", models.CharField(max_length=160)),
                ("tax_type", models.CharField(choices=[("output_sales_tax", "Output sales tax"), ("input_sales_tax", "Input sales tax"), ("withholding_payable", "Withholding tax payable"), ("withholding_receivable", "Withholding tax receivable")], max_length=32)),
                ("applies_to", models.CharField(choices=[("sales", "Sales"), ("purchases", "Purchases"), ("both", "Both")], default="both", max_length=12)),
                ("description", models.CharField(blank=True, max_length=500)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="tax_codes", to="tenants.tenant")),
            ],
            options={"ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="TaxRate",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("rate", models.DecimalField(decimal_places=4, max_digits=9)),
                ("effective_from", models.DateField()),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("is_compound", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("tax_code", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="rates", to="taxation.taxcode")),
            ],
            options={"ordering": ["-effective_from"]},
        ),
        migrations.CreateModel(
            name="TaxAccountMapping",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="tax_mappings", to="accounting.account")),
                ("tax_code", models.OneToOneField(on_delete=django.db.models.deletion.PROTECT, related_name="account_mapping", to="taxation.taxcode")),
            ],
        ),
        migrations.AddConstraint(model_name="taxcode", constraint=models.UniqueConstraint(fields=("tenant", "code"), name="uq_tax_code_tenant_code")),
        migrations.AddConstraint(model_name="taxrate", constraint=models.UniqueConstraint(fields=("tax_code", "effective_from"), name="uq_tax_rate_effective_from")),
        migrations.AddConstraint(model_name="taxrate", constraint=models.CheckConstraint(condition=models.Q(("rate__gte", 0), ("rate__lte", 100)), name="ck_tax_rate_percent_range")),
        migrations.AddConstraint(model_name="taxrate", constraint=models.CheckConstraint(condition=models.Q(("effective_to__isnull", True), ("effective_to__gte", models.F("effective_from")), _connector="OR"), name="ck_tax_rate_date_range")),
    ]
