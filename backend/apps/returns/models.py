from decimal import Decimal
from django.conf import settings
from django.db import models
from django.db.models import Q


class CreditNote(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="sales_credit_notes")
    original_invoice = models.ForeignKey("sales.SalesInvoice", on_delete=models.PROTECT, related_name="credit_notes")
    credit_note_number = models.CharField(max_length=60)
    credit_date = models.DateField()
    return_account = models.ForeignKey("accounting.Account", on_delete=models.PROTECT, related_name="sales_credit_notes")
    subtotal = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    tax_total = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    stock_movement = models.OneToOneField("inventory.StockMovement", null=True, blank=True, on_delete=models.PROTECT, related_name="sales_credit_note")
    journal_entry = models.OneToOneField("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="sales_credit_note")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_sales_credit_notes")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-credit_date", "-id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "credit_note_number"], name="uq_credit_note_tenant_number")]


class CreditNoteLine(models.Model):
    credit_note = models.ForeignKey(CreditNote, on_delete=models.PROTECT, related_name="lines")
    invoice_line = models.ForeignKey("sales.SalesInvoiceLine", on_delete=models.PROTECT, related_name="credit_note_lines")
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit_price = models.DecimalField(max_digits=18, decimal_places=4)
    line_total = models.DecimalField(max_digits=18, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="ck_credit_line_qty_positive"),
            models.CheckConstraint(condition=Q(line_total__gte=0), name="ck_credit_line_total_nonnegative"),
            models.UniqueConstraint(fields=["credit_note", "invoice_line"], name="uq_credit_note_invoice_line"),
        ]


class PurchaseReturn(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="purchase_returns")
    original_invoice = models.ForeignKey("purchasing.PurchaseInvoice", on_delete=models.PROTECT, related_name="purchase_returns")
    return_number = models.CharField(max_length=60)
    return_date = models.DateField()
    subtotal = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    tax_total = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    stock_movement = models.OneToOneField("inventory.StockMovement", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_return")
    journal_entry = models.OneToOneField("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_return")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_purchase_returns")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-return_date", "-id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "return_number"], name="uq_purchase_return_tenant_number")]


class PurchaseReturnLine(models.Model):
    purchase_return = models.ForeignKey(PurchaseReturn, on_delete=models.PROTECT, related_name="lines")
    invoice_line = models.ForeignKey("purchasing.PurchaseInvoiceLine", on_delete=models.PROTECT, related_name="return_lines")
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4)
    line_total = models.DecimalField(max_digits=18, decimal_places=2)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="ck_purchase_return_qty_positive"),
            models.CheckConstraint(condition=Q(line_total__gte=0), name="ck_purchase_return_total_nonnegative"),
            models.UniqueConstraint(fields=["purchase_return", "invoice_line"], name="uq_purchase_return_invoice_line"),
        ]
