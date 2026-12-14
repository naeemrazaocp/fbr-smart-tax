from decimal import Decimal
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from rest_framework import generics, serializers
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.tenants.models import Tenant
from apps.sales.permissions import SalesManagePermission
from apps.accounting.models import JournalLine
from .models import TaxAccountMapping, TaxCode, TaxRate
from .serializers import TaxAccountMappingSerializer, TaxCalculationSerializer, TaxCodeSerializer, TaxRateSerializer


class TenantTaxMixin:
    permission_classes = [SalesManagePermission]

    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class TaxCodeListCreateView(TenantTaxMixin, generics.ListCreateAPIView):
    serializer_class = TaxCodeSerializer

    def get_queryset(self):
        return TaxCode.objects.filter(tenant=self.get_tenant())


class TaxRateListCreateView(TenantTaxMixin, generics.ListCreateAPIView):
    serializer_class = TaxRateSerializer

    def get_queryset(self):
        return TaxRate.objects.filter(tax_code__tenant=self.get_tenant()).select_related("tax_code")

    def perform_create(self, serializer):
        serializer.save()


class TaxAccountMappingListCreateView(TenantTaxMixin, generics.ListCreateAPIView):
    serializer_class = TaxAccountMappingSerializer

    def get_queryset(self):
        return TaxAccountMapping.objects.filter(tax_code__tenant=self.get_tenant()).select_related("tax_code", "account")


class TaxCalculateView(TenantTaxMixin, APIView):
    def post(self, request, tenant_id):
        serializer = TaxCalculationSerializer(data=request.data, context={"tenant": self.get_tenant()})
        serializer.is_valid(raise_exception=True)
        return Response(serializer.calculate())


class TaxReportFilterSerializer(serializers.Serializer):
    start_date = serializers.DateField()
    end_date = serializers.DateField()

    def validate(self, attrs):
        if attrs["end_date"] < attrs["start_date"]:
            raise serializers.ValidationError({"end_date": "End date cannot be before start date."})
        return attrs


class TaxSummaryReportView(TenantTaxMixin, APIView):
    """Tax register and GL reconciliation from posted journal lines only."""

    def get(self, request, tenant_id):
        tenant = self.get_tenant()
        filters = TaxReportFilterSerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        start_date = filters.validated_data["start_date"]
        end_date = filters.validated_data["end_date"]

        mappings = TaxAccountMapping.objects.filter(
            tax_code__tenant=tenant, tax_code__is_active=True
        ).select_related("tax_code", "account").order_by("tax_code__code")
        report_rows = []
        register = []
        totals = {
            "output_sales_tax": Decimal("0.00"),
            "input_sales_tax": Decimal("0.00"),
            "withholding_payable": Decimal("0.00"),
            "withholding_receivable": Decimal("0.00"),
        }
        shared_accounts = {}
        for mapping in mappings:
            shared_accounts.setdefault(mapping.account_id, []).append(mapping.tax_code.code)

        for mapping in mappings:
            code, account = mapping.tax_code, mapping.account
            lines = JournalLine.objects.filter(
                entry__tenant=tenant,
                entry__status="posted",
                entry__entry_date__gte=start_date,
                entry__entry_date__lte=end_date,
                account=account,
            ).select_related("entry").order_by("entry__entry_date", "entry__id", "id")
            debit = Decimal("0.00")
            credit = Decimal("0.00")
            for line in lines:
                debit += line.debit
                credit += line.credit
                register.append({
                    "date": line.entry.entry_date.isoformat(),
                    "journal_number": line.entry.entry_number,
                    "journal_id": line.entry_id,
                    "tax_code": code.code,
                    "tax_type": code.tax_type,
                    "account_code": account.code,
                    "account_name": account.name,
                    "description": line.description or line.entry.narration,
                    "debit": str(line.debit),
                    "credit": str(line.credit),
                })
            net = (credit - debit) if code.tax_type in (
                TaxCode.TaxType.OUTPUT, TaxCode.TaxType.WITHHOLDING_PAYABLE
            ) else (debit - credit)
            net = net.quantize(Decimal("0.01"))
            totals[code.tax_type] += net
            report_rows.append({
                "tax_code": code.code,
                "tax_name": code.name,
                "tax_type": code.tax_type,
                "account_code": account.code,
                "account_name": account.name,
                "debits": str(debit.quantize(Decimal("0.01"))),
                "credits": str(credit.quantize(Decimal("0.01"))),
                "net_tax_position": str(net),
                "gl_reconciled_balance": str(net),
                "shared_gl_mapping": len(shared_accounts[account.id]) > 1,
            })

        output_tax = totals["output_sales_tax"]
        input_tax = totals["input_sales_tax"]
        withholding_payable = totals["withholding_payable"]
        withholding_receivable = totals["withholding_receivable"]
        return Response({
            "period": {"start_date": start_date.isoformat(), "end_date": end_date.isoformat()},
            "basis": "Posted general-ledger journal lines for configured tax accounts only.",
            "summary": {
                "output_sales_tax": str(output_tax.quantize(Decimal("0.01"))),
                "input_sales_tax": str(input_tax.quantize(Decimal("0.01"))),
                "net_sales_tax_payable": str((output_tax - input_tax).quantize(Decimal("0.01"))),
                "withholding_tax_payable": str(withholding_payable.quantize(Decimal("0.01"))),
                "withholding_tax_receivable": str(withholding_receivable.quantize(Decimal("0.01"))),
                "net_withholding_payable_position": str((withholding_payable - withholding_receivable).quantize(Decimal("0.01"))),
            },
            "tax_codes": report_rows,
            "transaction_register": register,
            "reconciliation_note": "Each configured tax account's net position is reconciled to its posted GL activity for this date range. Shared GL mappings are flagged because they prevent reliable tax-code-level attribution.",
        })
