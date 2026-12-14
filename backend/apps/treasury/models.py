from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class CashBankAccount(models.Model):
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="cash_bank_accounts")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=120)
    account = models.ForeignKey("accounting.Account", on_delete=models.PROTECT, related_name="cash_bank_accounts")
    account_type = models.CharField(max_length=10, choices=[("cash", "Cash"), ("bank", "Bank")])
    bank_name = models.CharField(max_length=120, blank=True)
    account_number_last4 = models.CharField(max_length=4, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "code"], name="uq_cash_bank_tenant_code"),
            models.UniqueConstraint(fields=["tenant", "account"], name="uq_cash_bank_gl_account"),
        ]

    def clean(self):
        if self.account_id and self.tenant_id:
            if self.account.tenant_id != self.tenant_id:
                raise ValidationError({"account": "GL account must belong to this tenant."})
            if self.account.account_type != "asset" or not self.account.is_cash_account:
                raise ValidationError({"account": "Choose an asset account marked as a cash/bank account."})


class CustomerReceipt(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="customer_receipts")
    receipt_number = models.CharField(max_length=60)
    customer = models.ForeignKey("sales.Customer", on_delete=models.PROTECT, related_name="receipts")
    invoice = models.ForeignKey("sales.SalesInvoice", on_delete=models.PROTECT, related_name="receipts")
    cash_bank_account = models.ForeignKey(CashBankAccount, on_delete=models.PROTECT, related_name="customer_receipts")
    receipt_date = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    withholding_tax_code = models.ForeignKey("taxation.TaxCode", null=True, blank=True, on_delete=models.PROTECT, related_name="customer_receipts_withholding")
    withholding_tax_rate_snapshot = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True)
    withholding_tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    reference = models.CharField(max_length=120, blank=True)
    notes = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    journal_entry = models.OneToOneField("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="customer_receipt")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_customer_receipts")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-receipt_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "receipt_number"], name="uq_customer_receipt_number"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_customer_receipt_amount_positive"),
        ]


class SupplierPayment(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="supplier_payments")
    payment_number = models.CharField(max_length=60)
    supplier = models.ForeignKey("purchasing.Supplier", on_delete=models.PROTECT, related_name="payments")
    invoice = models.ForeignKey("purchasing.PurchaseInvoice", on_delete=models.PROTECT, related_name="payments")
    cash_bank_account = models.ForeignKey(CashBankAccount, on_delete=models.PROTECT, related_name="supplier_payments")
    payment_date = models.DateField()
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    withholding_tax_code = models.ForeignKey("taxation.TaxCode", null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_payments_withholding")
    withholding_tax_rate_snapshot = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True)
    withholding_tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    reference = models.CharField(max_length=120, blank=True)
    notes = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    journal_entry = models.OneToOneField("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="supplier_payment")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_supplier_payments")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-payment_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "payment_number"], name="uq_supplier_payment_number"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="ck_supplier_payment_amount_positive"),
        ]


class BankStatement(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        RECONCILED = "reconciled", "Reconciled"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="bank_statements")
    cash_bank_account = models.ForeignKey(CashBankAccount, on_delete=models.PROTECT, related_name="statements")
    statement_number = models.CharField(max_length=60)
    start_date = models.DateField()
    end_date = models.DateField()
    opening_balance = models.DecimalField(max_digits=18, decimal_places=2)
    closing_balance = models.DecimalField(max_digits=18, decimal_places=2)
    book_opening_balance = models.DecimalField(max_digits=18, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    reconciled_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_bank_statements")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-end_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "statement_number"], name="uq_bank_statement_tenant_number"),
            models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="ck_bank_statement_dates"),
        ]

    def clean(self):
        if self.cash_bank_account_id and self.tenant_id and self.cash_bank_account.tenant_id != self.tenant_id:
            raise ValidationError({"cash_bank_account": "Bank account must belong to this tenant."})
        if self.start_date and self.end_date and self.end_date < self.start_date:
            raise ValidationError({"end_date": "Statement end date cannot be before start date."})


class BankStatementLine(models.Model):
    statement = models.ForeignKey(BankStatement, on_delete=models.PROTECT, related_name="lines")
    transaction_date = models.DateField()
    description = models.CharField(max_length=240, blank=True)
    reference = models.CharField(max_length=120, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=2)
    matched_journal_line = models.OneToOneField("accounting.JournalLine", null=True, blank=True, on_delete=models.PROTECT, related_name="bank_statement_match")
    matched_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["transaction_date", "id"]
        constraints = [
            models.CheckConstraint(condition=~Q(amount=0), name="ck_bank_statement_line_nonzero"),
        ]

    @property
    def status(self):
        return "matched" if self.matched_journal_line_id else "unmatched"
