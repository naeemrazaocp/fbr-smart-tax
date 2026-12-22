from decimal import Decimal
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class TaxCode(models.Model):
    class TaxType(models.TextChoices):
        OUTPUT = "output_sales_tax", "Output sales tax"
        INPUT = "input_sales_tax", "Input sales tax"
        WITHHOLDING_PAYABLE = "withholding_payable", "Withholding tax payable"
        WITHHOLDING_RECEIVABLE = "withholding_receivable", "Withholding tax receivable"

    class AppliesTo(models.TextChoices):
        SALES = "sales", "Sales"
        PURCHASES = "purchases", "Purchases"
        BOTH = "both", "Both"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="tax_codes")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=160)
    tax_type = models.CharField(max_length=32, choices=TaxType.choices)
    applies_to = models.CharField(max_length=12, choices=AppliesTo.choices, default=AppliesTo.BOTH)
    description = models.CharField(max_length=500, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="uq_tax_code_tenant_code")]

    def clean(self):
        if self.tax_type == self.TaxType.OUTPUT and self.applies_to == self.AppliesTo.PURCHASES:
            raise ValidationError({"applies_to": "Output sales tax must apply to sales or both."})
        if self.tax_type == self.TaxType.INPUT and self.applies_to == self.AppliesTo.SALES:
            raise ValidationError({"applies_to": "Input sales tax must apply to purchases or both."})

    def __str__(self):
        return f"{self.code} - {self.name}"


class TaxRate(models.Model):
    tax_code = models.ForeignKey(TaxCode, on_delete=models.PROTECT, related_name="rates")
    rate = models.DecimalField(max_digits=9, decimal_places=4)
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    is_compound = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_from"]
        constraints = [
            models.UniqueConstraint(fields=["tax_code", "effective_from"], name="uq_tax_rate_effective_from"),
            models.CheckConstraint(condition=Q(rate__gte=0) & Q(rate__lte=100), name="ck_tax_rate_percent_range"),
            models.CheckConstraint(condition=Q(effective_to__isnull=True) | Q(effective_to__gte=models.F("effective_from")), name="ck_tax_rate_date_range"),
        ]

    def clean(self):
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValidationError({"effective_to": "Effective-to date cannot be before effective-from date."})
        overlapping = TaxRate.objects.filter(
            tax_code_id=self.tax_code_id,
            effective_from__lte=self.effective_to or "9999-12-31",
        ).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=self.effective_from)).exclude(pk=self.pk)
        if self.tax_code_id and overlapping.exists():
            raise ValidationError("Tax rate effective dates cannot overlap for the same tax code.")

    def __str__(self):
        return f"{self.tax_code.code}: {self.rate}% from {self.effective_from}"


class TaxAccountMapping(models.Model):
    tax_code = models.OneToOneField(TaxCode, on_delete=models.PROTECT, related_name="account_mapping")
    account = models.ForeignKey("accounting.Account", on_delete=models.PROTECT, related_name="tax_mappings")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["account"], name="uq_tax_mapping_account")]

    def clean(self):
        if not self.tax_code_id or not self.account_id:
            return
        if self.account.tenant_id != self.tax_code.tenant_id:
            raise ValidationError({"account": "Tax account must belong to the same tenant as the tax code."})
        expected = {
            TaxCode.TaxType.OUTPUT: "liability",
            TaxCode.TaxType.INPUT: "asset",
            TaxCode.TaxType.WITHHOLDING_PAYABLE: "liability",
            TaxCode.TaxType.WITHHOLDING_RECEIVABLE: "asset",
        }[self.tax_code.tax_type]
        if self.account.account_type != expected:
            raise ValidationError({"account": f"This tax code requires an {expected} account."})
