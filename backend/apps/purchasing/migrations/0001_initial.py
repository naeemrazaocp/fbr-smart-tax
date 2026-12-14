import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("accounting", "0002_initial"),
        ("inventory", "0002_inventory_accounting"),
        ("tenants", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Supplier",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=180)),
                ("contact_person", models.CharField(blank=True, max_length=120)),
                ("email", models.EmailField(blank=True, max_length=254)),
                ("phone", models.CharField(blank=True, max_length=40)),
                ("address", models.CharField(blank=True, max_length=500)),
                ("tax_registration_number", models.CharField(blank=True, max_length=64)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("payable_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="suppliers", to="accounting.account")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="suppliers", to="tenants.tenant")),
            ],
            options={"ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="PurchaseInvoice",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("supplier_invoice_number", models.CharField(max_length=60)),
                ("invoice_date", models.DateField()),
                ("due_date", models.DateField(blank=True, null=True)),
                ("notes", models.CharField(blank=True, max_length=500)),
                ("subtotal", models.DecimalField(decimal_places=2, default=0, max_digits=18)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted")], default="draft", max_length=10)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_purchase_invoices", to=settings.AUTH_USER_MODEL)),
                ("journal_entry", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoice", to="accounting.journalentry")),
                ("stock_movement", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoice", to="inventory.stockmovement")),
                ("supplier", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoices", to="purchasing.supplier")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoices", to="tenants.tenant")),
                ("warehouse", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoices", to="inventory.warehouse")),
            ],
            options={"ordering": ["-invoice_date", "-id"]},
        ),
        migrations.CreateModel(
            name="PurchaseInvoiceLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("unit_cost", models.DecimalField(decimal_places=4, max_digits=18)),
                ("line_total", models.DecimalField(decimal_places=2, max_digits=18)),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lines", to="purchasing.purchaseinvoice")),
                ("product", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="purchase_invoice_lines", to="inventory.product")),
            ],
        ),
        migrations.AddConstraint(
            model_name="supplier",
            constraint=models.UniqueConstraint(fields=("tenant", "code"), name="uq_supplier_tenant_code"),
        ),
        migrations.AddConstraint(
            model_name="purchaseinvoice",
            constraint=models.UniqueConstraint(fields=("tenant", "supplier", "supplier_invoice_number"), name="uq_purchase_supplier_invoice"),
        ),
        migrations.AddConstraint(
            model_name="purchaseinvoiceline",
            constraint=models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="ck_purchase_line_qty_positive"),
        ),
        migrations.AddConstraint(
            model_name="purchaseinvoiceline",
            constraint=models.CheckConstraint(condition=models.Q(("unit_cost__gte", 0)), name="ck_purchase_line_cost_nonnegative"),
        ),
        migrations.AddConstraint(
            model_name="purchaseinvoiceline",
            constraint=models.CheckConstraint(condition=models.Q(("line_total__gte", 0)), name="ck_purchase_line_total_nonnegative"),
        ),
        migrations.AddConstraint(
            model_name="purchaseinvoiceline",
            constraint=models.UniqueConstraint(fields=("invoice", "product"), name="uq_purchase_invoice_product"),
        ),
    ]
