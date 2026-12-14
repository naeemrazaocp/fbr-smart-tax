from decimal import Decimal
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class Supplier(models.Model):
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="suppliers")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=180)
    contact_person = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=500, blank=True)
    tax_registration_number = models.CharField(max_length=64, blank=True)
    payable_account = models.ForeignKey("accounting.Account", on_delete=models.PROTECT, related_name="suppliers")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="uq_supplier_tenant_code")]

    def clean(self):
        if self.payable_account_id and self.tenant_id:
            if self.payable_account.tenant_id != self.tenant_id:
                raise ValidationError({"payable_account": "Payable account must belong to this tenant."})
            if self.payable_account.account_type != "liability":
                raise ValidationError({"payable_account": "Supplier payable account must be a liability account."})

    def __str__(self):
        return f"{self.code} - {self.name}"


class PurchaseInvoice(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="purchase_invoices")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_invoices")
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT, related_name="purchase_invoices")
    supplier_invoice_number = models.CharField(max_length=60)
    invoice_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True)
    subtotal = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    tax_total = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    stock_movement = models.OneToOneField("inventory.StockMovement", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_invoice")
    journal_entry = models.OneToOneField("accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_invoice")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_purchase_invoices")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-invoice_date", "-id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "supplier", "supplier_invoice_number"], name="uq_purchase_supplier_invoice")]

    def clean(self):
        if self.supplier_id and self.tenant_id and self.supplier.tenant_id != self.tenant_id:
            raise ValidationError({"supplier": "Supplier must belong to this tenant."})
        if self.warehouse_id and self.tenant_id and self.warehouse.tenant_id != self.tenant_id:
            raise ValidationError({"warehouse": "Warehouse must belong to this tenant."})
        if self.due_date and self.invoice_date and self.due_date < self.invoice_date:
            raise ValidationError({"due_date": "Due date cannot be earlier than invoice date."})


class PurchaseInvoiceLine(models.Model):
    invoice = models.ForeignKey(PurchaseInvoice, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey("inventory.Product", on_delete=models.PROTECT, related_name="purchase_invoice_lines")
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4)
    line_total = models.DecimalField(max_digits=18, decimal_places=2)
    tax_code = models.ForeignKey("taxation.TaxCode", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_invoice_lines")
    tax_rate_snapshot = models.DecimalField(max_digits=9, decimal_places=4, null=True, blank=True)
    tax_amount = models.DecimalField(max_digits=18, decimal_places=2, default=Decimal("0.00"))

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="ck_purchase_line_qty_positive"),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name="ck_purchase_line_cost_nonnegative"),
            models.CheckConstraint(condition=Q(line_total__gte=0), name="ck_purchase_line_total_nonnegative"),
            models.UniqueConstraint(fields=["invoice", "product"], name="uq_purchase_invoice_product"),
        ]

    def clean(self):
        if self.invoice_id and self.product_id and self.invoice.tenant_id != self.product.tenant_id:
            raise ValidationError({"product": "Product must belong to the invoice tenant."})
