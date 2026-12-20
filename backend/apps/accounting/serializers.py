from decimal import Decimal
from django.db import transaction
from rest_framework import serializers
from .models import Account, AccountGroup, AccountingPeriod, FiscalYear, JournalEntry, JournalLine


class AccountGroupSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountGroup
        fields = ["id", "code", "name", "account_type", "is_active"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        return AccountGroup.objects.create(tenant=self.context["tenant"], **validated_data)


class AccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = Account
        fields = ["id", "group", "parent", "code", "name", "account_type", "is_active", "allow_posting", "is_cash_account", "cash_flow_category", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        group = attrs.get("group", getattr(self.instance, "group", None))
        parent = attrs.get("parent", getattr(self.instance, "parent", None))
        account_type = attrs.get("account_type", getattr(self.instance, "account_type", None))
        if group and group.tenant_id != tenant.id:
            raise serializers.ValidationError({"group": "Select an account group from this tenant."})
        if group and account_type != group.account_type:
            raise serializers.ValidationError({"account_type": "Account type must match the selected group."})
        if parent and parent.tenant_id != tenant.id:
            raise serializers.ValidationError({"parent": "Select a parent account from this tenant."})
        if self.instance and parent and parent.pk == self.instance.pk:
            raise serializers.ValidationError({"parent": "An account cannot be its own parent."})
        return attrs

    def create(self, validated_data):
        return Account.objects.create(tenant=self.context["tenant"], **validated_data)


class FiscalYearSerializer(serializers.ModelSerializer):
    class Meta:
        model = FiscalYear
        fields = ["id", "name", "start_date", "end_date", "status"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end:
            qs = FiscalYear.objects.filter(tenant=tenant, start_date__lte=end, end_date__gte=start)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("Fiscal years for this tenant cannot overlap.")
        if self.instance and self.instance.status == FiscalYear.Status.CLOSED and attrs.get("status") == FiscalYear.Status.OPEN:
            raise serializers.ValidationError({"status": "A closed fiscal year cannot be reopened through this API."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        # Use the tenant row as a stable lock for all fiscal-year creations in
        # this tenant. Locking an existing fiscal-year row is insufficient when
        # two requests create overlapping years at the same time.
        tenant = self.context["tenant"].__class__.objects.select_for_update().get(
            pk=self.context["tenant"].pk,
        )
        start = validated_data["start_date"]
        end = validated_data["end_date"]
        if FiscalYear.objects.filter(
            tenant=tenant, start_date__lte=end, end_date__gte=start,
        ).exists():
            raise serializers.ValidationError("Fiscal years for this tenant cannot overlap.")
        return FiscalYear.objects.create(tenant=tenant, **validated_data)


class AccountingPeriodSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountingPeriod
        fields = ["id", "fiscal_year", "name", "start_date", "end_date", "status"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        fiscal_year = attrs.get("fiscal_year", getattr(self.instance, "fiscal_year", None))
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if fiscal_year and fiscal_year.tenant_id != tenant.id:
            raise serializers.ValidationError({"fiscal_year": "Select a fiscal year from this tenant."})
        if fiscal_year and start and end:
            if start < fiscal_year.start_date or end > fiscal_year.end_date or start > end:
                raise serializers.ValidationError("Period dates must be inside the selected fiscal year.")
            qs = AccountingPeriod.objects.filter(fiscal_year=fiscal_year, start_date__lte=end, end_date__gte=start)
            if self.instance:
                qs = qs.exclude(pk=self.instance.pk)
            if qs.exists():
                raise serializers.ValidationError("Accounting periods cannot overlap.")
        if self.instance and self.instance.status == AccountingPeriod.Status.CLOSED and attrs.get("status") == AccountingPeriod.Status.OPEN:
            raise serializers.ValidationError({"status": "A closed period cannot be reopened through this API."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        # Fiscal-year closing locks the same parent row before closing periods.
        # Lock and recheck it here so a period cannot be added concurrently to
        # a year that is being closed.
        fiscal_year = FiscalYear.objects.select_for_update().get(
            pk=validated_data["fiscal_year"].pk,
            tenant=self.context["tenant"],
        )
        if fiscal_year.status != FiscalYear.Status.OPEN:
            raise serializers.ValidationError(
                {"fiscal_year": "Accounting periods can only be created in an open fiscal year."}
            )
        start = validated_data["start_date"]
        end = validated_data["end_date"]
        if start < fiscal_year.start_date or end > fiscal_year.end_date or start > end:
            raise serializers.ValidationError("Period dates must be inside the selected fiscal year.")
        if AccountingPeriod.objects.filter(
            fiscal_year=fiscal_year, start_date__lte=end, end_date__gte=start,
        ).exists():
            raise serializers.ValidationError("Accounting periods cannot overlap.")
        return AccountingPeriod.objects.create(**{**validated_data, "fiscal_year": fiscal_year})


class JournalLineSerializer(serializers.ModelSerializer):
    class Meta:
        model = JournalLine
        fields = ["id", "account", "description", "debit", "credit"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        account = attrs["account"]
        tenant = self.context["tenant"]
        if account.tenant_id != tenant.id:
            raise serializers.ValidationError({"account": "Account must belong to this tenant."})
        if not account.is_active or not account.allow_posting:
            raise serializers.ValidationError({"account": "This account is inactive or does not allow posting."})
        debit = attrs.get("debit", Decimal("0.00"))
        credit = attrs.get("credit", Decimal("0.00"))
        if debit < 0 or credit < 0 or (debit > 0 and credit > 0) or (debit == 0 and credit == 0):
            raise serializers.ValidationError("Enter a positive debit or credit amount on one side only.")
        return attrs


class JournalEntryReadSerializer(serializers.ModelSerializer):
    lines = JournalLineSerializer(many=True, read_only=True)
    total_debit = serializers.SerializerMethodField()
    total_credit = serializers.SerializerMethodField()

    class Meta:
        model = JournalEntry
        fields = ["id", "entry_number", "entry_date", "narration", "fiscal_year", "period", "status", "posted_at", "created_at", "lines", "total_debit", "total_credit"]

    def get_total_debit(self, obj):
        return sum((line.debit for line in obj.lines.all()), Decimal("0.00"))

    def get_total_credit(self, obj):
        return sum((line.credit for line in obj.lines.all()), Decimal("0.00"))


class JournalEntryCreateSerializer(serializers.ModelSerializer):
    lines = JournalLineSerializer(many=True, min_length=2)

    class Meta:
        model = JournalEntry
        fields = ["id", "entry_number", "entry_date", "narration", "fiscal_year", "period", "lines"]
        read_only_fields = ["id"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        fiscal_year = attrs["fiscal_year"]
        period = attrs["period"]
        entry_date = attrs["entry_date"]
        if fiscal_year.tenant_id != tenant.id:
            raise serializers.ValidationError({"fiscal_year": "Fiscal year must belong to this tenant."})
        if period.fiscal_year_id != fiscal_year.id:
            raise serializers.ValidationError({"period": "Period must belong to the selected fiscal year."})
        if fiscal_year.status != FiscalYear.Status.OPEN or period.status != AccountingPeriod.Status.OPEN:
            raise serializers.ValidationError("Journal entries can only be created in open fiscal years and periods.")
        if not (fiscal_year.start_date <= entry_date <= fiscal_year.end_date and period.start_date <= entry_date <= period.end_date):
            raise serializers.ValidationError({"entry_date": "Entry date must fall within the selected open period."})
        debit = sum((line.get("debit", Decimal("0.00")) for line in attrs["lines"]), Decimal("0.00"))
        credit = sum((line.get("credit", Decimal("0.00")) for line in attrs["lines"]), Decimal("0.00"))
        if debit != credit:
            raise serializers.ValidationError({"lines": "Total debit must equal total credit."})
        if debit <= 0:
            raise serializers.ValidationError({"lines": "Journal entry total must be greater than zero."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop("lines")
        tenant = self.context["tenant"]
        # Serialize draft creation with fiscal-year/period closing. The initial
        # serializer validation runs before this transaction obtains its locks,
        # so repeat the critical checks against the locked records.
        fiscal_year = FiscalYear.objects.select_for_update().get(
            pk=validated_data["fiscal_year"].pk, tenant=tenant,
        )
        period = AccountingPeriod.objects.select_for_update().get(
            pk=validated_data["period"].pk, fiscal_year=fiscal_year,
        )
        entry_date = validated_data["entry_date"]
        if fiscal_year.status != FiscalYear.Status.OPEN or period.status != AccountingPeriod.Status.OPEN:
            raise serializers.ValidationError("Journal entries can only be created in open fiscal years and periods.")
        if not (
            fiscal_year.start_date <= entry_date <= fiscal_year.end_date
            and period.start_date <= entry_date <= period.end_date
        ):
            raise serializers.ValidationError({"entry_date": "Entry date must fall within the selected open period."})
        entry = JournalEntry.objects.create(
            tenant=tenant,
            created_by=self.context["request"].user,
            **{**validated_data, "fiscal_year": fiscal_year, "period": period},
        )
        JournalLine.objects.bulk_create([JournalLine(entry=entry, **line) for line in lines])
        return entry
