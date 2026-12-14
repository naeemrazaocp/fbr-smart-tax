import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("accounting", "0002_initial"),
        ("inventory", "0002_inventory_accounting"),
        ("purchasing", "0001_initial"),
        ("sales", "0001_initial"),
        ("tenants", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.CreateModel(
            name="CreditNote",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("credit_note_number", models.CharField(max_length=60)),
                ("credit_date", models.DateField()),
                ("subtotal", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted")], default="draft", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_sales_credit_notes", to=settings.AUTH_USER_MODEL)),
                ("journal_entry", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="sales_credit_note", to="accounting.journalentry")),
                ("original_invoice", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="credit_notes", to="sales.salesinvoice")),
                ("return_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="sales_credit_notes", to="accounting.account")),
                ("stock_movement", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="sales_credit_note", to="inventory.stockmovement")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="sales_credit_notes", to="tenants.tenant")),
            ],
            options={"ordering": ["-credit_date", "-id"]},
        ),
        migrations.CreateModel(
            name="PurchaseReturn",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("return_number", models.CharField(max_length=60)),
                ("return_date", models.DateField()),
                ("subtotal", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted")], default="draft", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_purchase_returns", to=settings.AUTH_USER_MODEL)),
                ("journal_entry", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="purchase_return", to="accounting.journalentry")),
                ("original_invoice", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_returns", to="purchasing.purchaseinvoice")),
                ("stock_movement", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="purchase_return", to="inventory.stockmovement")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_returns", to="tenants.tenant")),
            ],
            options={"ordering": ["-return_date", "-id"]},
        ),
        migrations.CreateModel(
            name="CreditNoteLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("unit_price", models.DecimalField(decimal_places=4, max_digits=18)),
                ("line_total", models.DecimalField(decimal_places=2, max_digits=18)),
                ("credit_note", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lines", to="returns.creditnote")),
                ("invoice_line", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="credit_note_lines", to="sales.salesinvoiceline")),
            ],
        ),
        migrations.CreateModel(
            name="PurchaseReturnLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("unit_cost", models.DecimalField(decimal_places=4, max_digits=18)),
                ("line_total", models.DecimalField(decimal_places=2, max_digits=18)),
                ("invoice_line", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="return_lines", to="purchasing.purchaseinvoiceline")),
                ("purchase_return", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lines", to="returns.purchasereturn")),
            ],
        ),
        migrations.AddConstraint(model_name="creditnote", constraint=models.UniqueConstraint(fields=("tenant", "credit_note_number"), name="uq_credit_note_tenant_number")),
        migrations.AddConstraint(model_name="purchasereturn", constraint=models.UniqueConstraint(fields=("tenant", "return_number"), name="uq_purchase_return_tenant_number")),
        migrations.AddConstraint(model_name="creditnoteline", constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="ck_credit_line_qty_positive")),
        migrations.AddConstraint(model_name="creditnoteline", constraint=models.CheckConstraint(condition=models.Q(("line_total__gte", 0)), name="ck_credit_line_total_nonnegative")),
        migrations.AddConstraint(model_name="creditnoteline", constraint=models.UniqueConstraint(fields=("credit_note", "invoice_line"), name="uq_credit_note_invoice_line")),
        migrations.AddConstraint(model_name="purchasereturnline", constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="ck_purchase_return_qty_positive")),
        migrations.AddConstraint(model_name="purchasereturnline", constraint=models.CheckConstraint(condition=models.Q(("line_total__gte", 0)), name="ck_purchase_return_total_nonnegative")),
        migrations.AddConstraint(model_name="purchasereturnline", constraint=models.UniqueConstraint(fields=("purchase_return", "invoice_line"), name="uq_purchase_return_invoice_line")),
        migrations.AlterField(
            model_name="stockmovement",
            name="movement_type",
            field=models.CharField(choices=[("receipt", "Receipt"), ("issue", "Issue"), ("adjustment_in", "Adjustment In"), ("adjustment_out", "Adjustment Out"), ("customer_return", "Customer Return"), ("supplier_return", "Supplier Return")], max_length=20),
        ),
    ]
