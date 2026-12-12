from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.tenants.models import Tenant
from .models import Account, AccountGroup, AccountingPeriod, FiscalYear, JournalEntry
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
        entry = get_object_or_404(
            JournalEntry.objects.select_for_update().select_related("fiscal_year", "period").prefetch_related("lines__account"),
            pk=entry_id, tenant=tenant,
        )
        if entry.status != JournalEntry.Status.DRAFT:
            raise ValidationError("Only draft journal entries can be posted.")
        if entry.fiscal_year.status != FiscalYear.Status.OPEN or entry.period.status != AccountingPeriod.Status.OPEN:
            raise ValidationError("The fiscal year and accounting period must both be open.")
        lines = list(entry.lines.all())
        if len(lines) < 2:
            raise ValidationError("A journal entry must contain at least two lines.")
        if any(line.account.tenant_id != tenant.id or not line.account.is_active or not line.account.allow_posting for line in lines):
            raise ValidationError("Every journal account must be active, postable, and belong to this tenant.")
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
