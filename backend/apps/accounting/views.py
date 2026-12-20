from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.tenants.models import Tenant
from .models import Account, AccountGroup, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from .permissions import CanManageAccounting, CanManageAccountingOrReadOnly, IsActiveAccountingMember
from .serializers import (
    AccountGroupSerializer, AccountSerializer, AccountingPeriodSerializer,
    FiscalYearSerializer, JournalEntryCreateSerializer, JournalEntryReadSerializer,
)


class TenantAccountingMixin:
    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class AccountGroupListCreateView(TenantAccountingMixin, generics.ListCreateAPIView):
    permission_classes = [CanManageAccountingOrReadOnly]
    serializer_class = AccountGroupSerializer

    def get_queryset(self):
        return AccountGroup.objects.filter(tenant=self.get_tenant())


class AccountListCreateView(TenantAccountingMixin, generics.ListCreateAPIView):
    permission_classes = [CanManageAccountingOrReadOnly]
    serializer_class = AccountSerializer

    def get_queryset(self):
        return Account.objects.filter(tenant=self.get_tenant()).select_related("group", "parent")


class FiscalYearListCreateView(TenantAccountingMixin, generics.ListCreateAPIView):
    permission_classes = [CanManageAccountingOrReadOnly]
    serializer_class = FiscalYearSerializer

    def get_queryset(self):
        return FiscalYear.objects.filter(tenant=self.get_tenant())


class AccountingPeriodListCreateView(TenantAccountingMixin, generics.ListCreateAPIView):
    permission_classes = [CanManageAccountingOrReadOnly]
    serializer_class = AccountingPeriodSerializer

    def get_queryset(self):
        return AccountingPeriod.objects.filter(fiscal_year__tenant=self.get_tenant()).select_related("fiscal_year")


class JournalEntryListCreateView(TenantAccountingMixin, generics.ListCreateAPIView):
    permission_classes = [IsActiveAccountingMember]
    def get_queryset(self):
        return JournalEntry.objects.filter(tenant=self.get_tenant()).prefetch_related("lines")

    def get_serializer_class(self):
        return JournalEntryCreateSerializer if self.request.method == "POST" else JournalEntryReadSerializer

    def create(self, request, *args, **kwargs):
        if not self._can_write():
            return Response({"detail": "An Owner, Administrator, or Accountant role is required."}, status=status.HTTP_403_FORBIDDEN)
        return super().create(request, *args, **kwargs)

    def _can_write(self):
        from apps.tenants.models import Membership
        return Membership.objects.filter(
            tenant=self.get_tenant(), user=self.request.user, is_active=True,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.ACCOUNTANT],
        ).exists()


class JournalEntryPostView(APIView):
    permission_classes = [CanManageAccounting]

    @transaction.atomic
    def post(self, request, tenant_id, entry_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        # Lock the fiscal year and period before the journal. Fiscal-year closing
        # takes the fiscal-year lock first, so posting and closing serialize safely.
        entry_scope = get_object_or_404(
            JournalEntry.objects.filter(pk=entry_id, tenant=tenant)
            .values("fiscal_year_id", "period_id")
            .first() or {},
        )
        fiscal_year = get_object_or_404(
            FiscalYear.objects.select_for_update(), pk=entry_scope["fiscal_year_id"], tenant=tenant,
        )
        period = get_object_or_404(
            AccountingPeriod.objects.select_for_update(), pk=entry_scope["period_id"], fiscal_year=fiscal_year,
        )
        entry = get_object_or_404(
            JournalEntry.objects.select_for_update().prefetch_related("lines__account"),
            pk=entry_id, tenant=tenant, fiscal_year=fiscal_year, period=period,
        )
        if entry.status != JournalEntry.Status.DRAFT:
            raise ValidationError("Only draft journal entries can be posted.")
        if fiscal_year.status != FiscalYear.Status.OPEN or period.status != AccountingPeriod.Status.OPEN:
            raise ValidationError("The fiscal year and accounting period must both be open.")
        if (
            period.fiscal_year_id != fiscal_year.id
            or not (fiscal_year.start_date <= entry.entry_date <= fiscal_year.end_date)
            or not (period.start_date <= entry.entry_date <= period.end_date)
        ):
            raise ValidationError("Journal entry date must fall within its selected fiscal year and accounting period.")
        lines = list(entry.lines.all())
        if len(lines) < 2:
            raise ValidationError("A journal entry must contain at least two lines.")
        if any(line.account.tenant_id != tenant.id or not line.account.is_active or not line.account.allow_posting for line in lines):
            raise ValidationError("Every journal account must be active, postable, and belong to this tenant.")
        if any(
            line.debit < 0 or line.credit < 0
            or (line.debit > 0 and line.credit > 0)
            or (line.debit == 0 and line.credit == 0)
            for line in lines
        ):
            raise ValidationError("Every journal line must contain a positive debit or credit on one side only.")
        debit = sum((line.debit for line in lines))
        credit = sum((line.credit for line in lines))
        if debit <= 0 or debit != credit:
            raise ValidationError("Journal entry must have equal, positive debit and credit totals.")
        entry.status = JournalEntry.Status.POSTED
        entry.posted_at = timezone.now()
        entry.save(update_fields=["status", "posted_at"])
        return Response(JournalEntryReadSerializer(entry).data)


class JournalEntryDetailView(TenantAccountingMixin, APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id, entry_id):
        entry = get_object_or_404(
            JournalEntry.objects.filter(tenant=self.get_tenant()).prefetch_related("lines"),
            pk=entry_id,
        )
        return Response(JournalEntryReadSerializer(entry).data)

    def patch(self, request, tenant_id, entry_id):
        from apps.tenants.models import Membership
        if not Membership.objects.filter(
            tenant_id=tenant_id, user=request.user, is_active=True,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.ACCOUNTANT],
        ).exists():
            return Response({"detail": "An Owner, Administrator, or Accountant role is required."}, status=status.HTTP_403_FORBIDDEN)
        raise ValidationError("Journal entries are immutable through this endpoint. Create a correcting entry instead.")



class TrialBalanceView(TenantAccountingMixin, APIView):
    permission_classes = [IsActiveAccountingMember]

    def get(self, request, tenant_id):
        tenant = self.get_tenant()
        start_raw = request.query_params.get("start_date")
        end_raw = request.query_params.get("end_date")
        try:
            start_date = parse_date(start_raw) if start_raw else None
            end_date = parse_date(end_raw) if end_raw else None
        except ValueError:
            raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
        if (start_raw and not start_date) or (end_raw and not end_date):
            raise ValidationError("Dates must use YYYY-MM-DD format.")
        if start_date and end_date and start_date > end_date:
            raise ValidationError("start_date cannot be after end_date.")

        accounts = Account.objects.filter(tenant=tenant, is_active=True).order_by("code")
        rows = []
        total_debit = Decimal("0.00")
        total_credit = Decimal("0.00")
        for account in accounts:
            lines = JournalLine.objects.filter(
                account=account,
                entry__tenant=tenant,
                entry__status=JournalEntry.Status.POSTED,
            )
            if start_date:
                lines = lines.filter(entry__entry_date__gte=start_date)
            if end_date:
                lines = lines.filter(entry__entry_date__lte=end_date)
            totals = lines.aggregate(debit=Sum("debit"), credit=Sum("credit"))
            debit = totals["debit"] or Decimal("0.00")
            credit = totals["credit"] or Decimal("0.00")
            net = debit - credit
            debit_balance = max(net, Decimal("0.00"))
            credit_balance = max(-net, Decimal("0.00"))
            total_debit += debit_balance
            total_credit += credit_balance
            rows.append({
                "account_id": account.id,
                "account_code": account.code,
                "account_name": account.name,
                "account_type": account.account_type,
                "debit_balance": f"{debit_balance:.2f}",
                "credit_balance": f"{credit_balance:.2f}",
            })

        return Response({
            "tenant_id": str(tenant.id),
            "start_date": start_date.isoformat() if start_date else None,
            "end_date": end_date.isoformat() if end_date else None,
            "accounts": rows,
            "total_debit": f"{total_debit:.2f}",
            "total_credit": f"{total_credit:.2f}",
            "is_balanced": total_debit == total_credit,
        })
