from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone


class AccountGroup(models.Model):
    class AccountType(models.TextChoices):
        ASSET = "asset", "Asset"
        LIABILITY = "liability", "Liability"
        EQUITY = "equity", "Equity"
        INCOME = "income", "Income"
        EXPENSE = "expense", "Expense"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="account_groups")
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=120)
    account_type = models.CharField(max_length=12, choices=AccountType.choices)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="uq_account_group_tenant_code")]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Account(models.Model):
    class CashFlowCategory(models.TextChoices):
        OPERATING = "operating", "Operating"
        INVESTING = "investing", "Investing"
        FINANCING = "financing", "Financing"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="accounts")
    group = models.ForeignKey(AccountGroup, on_delete=models.PROTECT, related_name="accounts")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=160)
    account_type = models.CharField(max_length=12, choices=AccountGroup.AccountType.choices)
    is_active = models.BooleanField(default=True)
    allow_posting = models.BooleanField(default=True)
    is_cash_account = models.BooleanField(default=False)
    cash_flow_category = models.CharField(max_length=12, choices=CashFlowCategory.choices, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.UniqueConstraint(fields=["tenant", "code"], name="uq_account_tenant_code")]
        indexes = [models.Index(fields=["tenant", "account_type", "is_active"])]

    def clean(self):
        if self.group_id and self.tenant_id and self.group.tenant_id != self.tenant_id:
            raise ValidationError({"group": "Account group must belong to the same tenant."})
        if self.group_id and self.account_type != self.group.account_type:
            raise ValidationError({"account_type": "Account type must match its account group."})
        if self.parent_id and self.tenant_id and self.parent.tenant_id != self.tenant_id:
            raise ValidationError({"parent": "Parent account must belong to the same tenant."})

    def __str__(self):
        return f"{self.code} - {self.name}"


class FiscalYear(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="fiscal_years")
    name = models.CharField(max_length=80)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["-start_date"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "name"], name="uq_fiscal_year_tenant_name"),
            models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="ck_fiscal_year_dates"),
        ]

    def clean(self):
        if self.start_date and self.end_date and self.start_date > self.end_date:
            raise ValidationError("Fiscal year end date must not be before its start date.")
        overlap = FiscalYear.objects.filter(
            tenant_id=self.tenant_id,
            start_date__lte=self.end_date,
            end_date__gte=self.start_date,
        ).exclude(pk=self.pk)
        if self.tenant_id and overlap.exists():
            raise ValidationError("Fiscal years for the same tenant cannot overlap.")

    def __str__(self):
        return self.name


class AccountingPeriod(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        CLOSED = "closed", "Closed"

    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT, related_name="periods")
    name = models.CharField(max_length=80)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)

    class Meta:
        ordering = ["start_date"]
        constraints = [
            models.UniqueConstraint(fields=["fiscal_year", "name"], name="uq_period_fiscal_year_name"),
            models.CheckConstraint(condition=Q(end_date__gte=models.F("start_date")), name="ck_period_dates"),
        ]

    @property
    def tenant_id(self):
        return self.fiscal_year.tenant_id

    def clean(self):
        if self.start_date and self.end_date:
            if self.start_date > self.end_date:
                raise ValidationError("Period end date must not be before its start date.")
            if self.fiscal_year_id and (
                self.start_date < self.fiscal_year.start_date or self.end_date > self.fiscal_year.end_date
            ):
                raise ValidationError("Accounting period must be within its fiscal year.")
            overlap = AccountingPeriod.objects.filter(
                fiscal_year_id=self.fiscal_year_id,
                start_date__lte=self.end_date,
                end_date__gte=self.start_date,
            ).exclude(pk=self.pk)
            if self.fiscal_year_id and overlap.exists():
                raise ValidationError("Accounting periods in a fiscal year cannot overlap.")


class JournalEntry(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="journal_entries")
    fiscal_year = models.ForeignKey(FiscalYear, on_delete=models.PROTECT, related_name="journal_entries")
    period = models.ForeignKey(AccountingPeriod, on_delete=models.PROTECT, related_name="journal_entries")
    entry_number = models.CharField(max_length=40)
    entry_date = models.DateField()
    narration = models.CharField(max_length=500)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_journal_entries")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    entry_kind = models.CharField(max_length=12, choices=[("normal", "Normal"), ("opening", "Opening Balance"), ("closing", "Year Closing"), ("reversal", "Reversal")], default="normal")
    reverses = models.OneToOneField("self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal_entry")

    class Meta:
        ordering = ["-entry_date", "-id"]
        constraints = [models.UniqueConstraint(fields=["tenant", "entry_number"], name="uq_journal_tenant_number")]
        indexes = [models.Index(fields=["tenant", "entry_date", "status"])]

    def clean(self):
        if self.fiscal_year_id and self.tenant_id and self.fiscal_year.tenant_id != self.tenant_id:
            raise ValidationError({"fiscal_year": "Fiscal year must belong to this tenant."})
        if self.period_id and self.fiscal_year_id and self.period.fiscal_year_id != self.fiscal_year_id:
            raise ValidationError({"period": "Period must belong to the selected fiscal year."})
        if self.period_id and self.entry_date and not (self.period.start_date <= self.entry_date <= self.period.end_date):
            raise ValidationError({"entry_date": "Entry date must be within the selected accounting period."})


class JournalLine(models.Model):
    entry = models.ForeignKey(JournalEntry, on_delete=models.PROTECT, related_name="lines")
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="journal_lines")
    description = models.CharField(max_length=240, blank=True)
    debit = models.DecimalField(max_digits=18, decimal_places=2, default=0)
    credit = models.DecimalField(max_digits=18, decimal_places=2, default=0)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(debit__gte=0) & Q(credit__gte=0), name="ck_journal_line_nonnegative"),
            models.CheckConstraint(condition=Q(debit=0) | Q(credit=0), name="ck_journal_line_one_side"),
        ]

    def clean(self):
        if self.account_id and self.entry_id and self.account.tenant_id != self.entry.tenant_id:
            raise ValidationError({"account": "Account must belong to the journal tenant."})
        if self.debit < 0 or self.credit < 0 or (self.debit > 0 and self.credit > 0):
            raise ValidationError("A journal line must have a non-negative amount on one side only.")
        if self.debit == 0 and self.credit == 0:
            raise ValidationError("A journal line must contain a debit or credit amount.")


class AccountingAuditEventQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Accounting audit events are append-only.")

    def delete(self):
        raise ValidationError("Accounting audit events cannot be deleted.")


class AccountingAuditEvent(models.Model):
    objects = models.Manager.from_queryset(AccountingAuditEventQuerySet)()

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="accounting_audit_events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="accounting_audit_events")
    action = models.CharField(max_length=60)
    object_type = models.CharField(max_length=80)
    object_id = models.CharField(max_length=80)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["tenant", "created_at"]), models.Index(fields=["tenant", "object_type", "object_id"])]

    def save(self, *args, **kwargs):
        if self.pk:
            raise ValidationError("Accounting audit events are append-only.")
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Accounting audit events cannot be deleted.")
