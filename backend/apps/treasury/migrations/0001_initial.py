import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("accounting", "0002_initial"),
        ("purchasing", "0001_initial"),
        ("sales", "0001_initial"),
        ("tenants", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CashBankAccount",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=120)),
                ("account_type", models.CharField(choices=[("cash", "Cash"), ("bank", "Bank")], max_length=10)),
                ("bank_name", models.CharField(blank=True, max_length=120)),
                ("account_number_last4", models.CharField(blank=True, max_length=4)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cash_bank_accounts", to="accounting.account")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="cash_bank_accounts", to="tenants.tenant")),
            ],
            options={"ordering": ["code"]},
        ),
        migrations.CreateModel(
            name="CustomerReceipt",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("receipt_number", models.CharField(max_length=60)),
                ("receipt_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=18)),
                ("reference", models.CharField(blank=True, max_length=120)),
                ("notes", models.CharField(blank=True, max_length=500)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted")], default="draft", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("cash_bank_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="customer_receipts", to="treasury.cashbankaccount")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_customer_receipts", to=settings.AUTH_USER_MODEL)),
                ("customer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="receipts", to="sales.customer")),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="receipts", to="sales.salesinvoice")),
                ("journal_entry", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="customer_receipt", to="accounting.journalentry")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="customer_receipts", to="tenants.tenant")),
            ],
            options={"ordering": ["-receipt_date", "-id"]},
        ),
        migrations.CreateModel(
            name="SupplierPayment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("payment_number", models.CharField(max_length=60)),
                ("payment_date", models.DateField()),
                ("amount", models.DecimalField(decimal_places=2, max_digits=18)),
                ("reference", models.CharField(blank=True, max_length=120)),
                ("notes", models.CharField(blank=True, max_length=500)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted")], default="draft", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("cash_bank_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_payments", to="treasury.cashbankaccount")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_supplier_payments", to=settings.AUTH_USER_MODEL)),
                ("invoice", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="purchasing.purchaseinvoice")),
                ("journal_entry", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="supplier_payment", to="accounting.journalentry")),
                ("supplier", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="payments", to="purchasing.supplier")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="supplier_payments", to="tenants.tenant")),
            ],
            options={"ordering": ["-payment_date", "-id"]},
        ),
        migrations.AddConstraint(model_name="cashbankaccount", constraint=models.UniqueConstraint(fields=("tenant", "code"), name="uq_cash_bank_tenant_code")),
        migrations.AddConstraint(model_name="cashbankaccount", constraint=models.UniqueConstraint(fields=("tenant", "account"), name="uq_cash_bank_gl_account")),
        migrations.AddConstraint(model_name="customerreceipt", constraint=models.UniqueConstraint(fields=("tenant", "receipt_number"), name="uq_customer_receipt_number")),
        migrations.AddConstraint(model_name="customerreceipt", constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="ck_customer_receipt_amount_positive")),
        migrations.AddConstraint(model_name="supplierpayment", constraint=models.UniqueConstraint(fields=("tenant", "payment_number"), name="uq_supplier_payment_number")),
        migrations.AddConstraint(model_name="supplierpayment", constraint=models.CheckConstraint(condition=models.Q(("amount__gt", 0)), name="ck_supplier_payment_amount_positive")),
    ]
