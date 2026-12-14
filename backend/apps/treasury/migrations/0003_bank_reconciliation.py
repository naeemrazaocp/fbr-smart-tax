import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("treasury", "0002_withholding_tax_settlements"),
    ]

    operations = [
        migrations.CreateModel(
            name="BankStatement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("statement_number", models.CharField(max_length=60)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                ("opening_balance", models.DecimalField(decimal_places=2, max_digits=18)),
                ("closing_balance", models.DecimalField(decimal_places=2, max_digits=18)),
                ("book_opening_balance", models.DecimalField(decimal_places=2, max_digits=18)),
                ("status", models.CharField(choices=[("open", "Open"), ("reconciled", "Reconciled")], default="open", max_length=12)),
                ("reconciled_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("cash_bank_account", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="statements", to="treasury.cashbankaccount")),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_bank_statements", to=settings.AUTH_USER_MODEL)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="bank_statements", to="tenants.tenant")),
            ],
            options={"ordering": ["-end_date", "-id"]},
        ),
        migrations.CreateModel(
            name="BankStatementLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("transaction_date", models.DateField()),
                ("description", models.CharField(blank=True, max_length=240)),
                ("reference", models.CharField(blank=True, max_length=120)),
                ("amount", models.DecimalField(decimal_places=2, max_digits=18)),
                ("matched_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("matched_journal_line", models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="bank_statement_match", to="accounting.journalline")),
                ("statement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lines", to="treasury.bankstatement")),
            ],
            options={"ordering": ["transaction_date", "id"]},
        ),
        migrations.AddConstraint(
            model_name="bankstatement",
            constraint=models.UniqueConstraint(fields=("tenant", "statement_number"), name="uq_bank_statement_tenant_number"),
        ),
        migrations.AddConstraint(
            model_name="bankstatement",
            constraint=models.CheckConstraint(condition=models.Q(("end_date__gte", models.F("start_date"))), name="ck_bank_statement_dates"),
        ),
        migrations.AddConstraint(
            model_name="bankstatementline",
            constraint=models.CheckConstraint(condition=~models.Q(("amount", 0)), name="ck_bank_statement_line_nonzero"),
        ),
    ]
