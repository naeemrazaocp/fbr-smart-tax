from decimal import Decimal
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounting.models import AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from apps.inventory.models import InventoryAccountMapping, StockMovement, StockMovementLine
from apps.inventory.views import StockMovementPostView
from apps.tenants.models import Tenant
from apps.taxation.models import TaxAccountMapping
from .models import SalesInvoice, Customer
from .permissions import SalesManagePermission
from .serializers import CustomerSerializer, SalesInvoiceCreateSerializer, SalesInvoiceReadSerializer


class TenantSalesMixin:
    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class CustomerListCreateView(TenantSalesMixin, generics.ListCreateAPIView):
    permission_classes = [SalesManagePermission]
    serializer_class = CustomerSerializer

    def get_queryset(self):
        return Customer.objects.filter(tenant=self.get_tenant()).select_related("receivable_account")


class SalesInvoiceListCreateView(TenantSalesMixin, generics.ListCreateAPIView):
    permission_classes = [SalesManagePermission]

    def get_queryset(self):
        return SalesInvoice.objects.filter(tenant=self.get_tenant()).select_related("customer", "revenue_account").prefetch_related("lines__product")

    def get_serializer_class(self):
        return SalesInvoiceCreateSerializer if self.request.method == "POST" else SalesInvoiceReadSerializer


class SalesInvoicePostView(APIView):
    permission_classes = [SalesManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, invoice_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        invoice = get_object_or_404(
            SalesInvoice.objects.select_for_update().select_related("customer", "revenue_account"),
            pk=invoice_id, tenant=tenant,
        )
        if invoice.status != SalesInvoice.Status.DRAFT:
            raise ValidationError("Only draft sales invoices can be posted.")
        lines = list(invoice.lines.select_related("product").all())
        if not lines or invoice.subtotal <= Decimal("0.00"):
            raise ValidationError("A sales invoice must have lines and a positive total.")
        customer, revenue = invoice.customer, invoice.revenue_account
        receivable = customer.receivable_account
        if any(a.tenant_id != tenant.id or not a.is_active or not a.allow_posting for a in [receivable, revenue]):
            raise ValidationError("Customer receivable or sales revenue account is unavailable.")
        if not InventoryAccountMapping.objects.filter(tenant=tenant).exists():
            raise ValidationError("Configure inventory account mapping before posting sales invoices so cost of goods sold is recorded.")
        fiscal_year = FiscalYear.objects.filter(tenant=tenant, start_date__lte=invoice.invoice_date, end_date__gte=invoice.invoice_date, status=FiscalYear.Status.OPEN).first()
        if not fiscal_year:
            raise ValidationError("No open fiscal year covers this invoice date.")
        period = AccountingPeriod.objects.filter(fiscal_year=fiscal_year, start_date__lte=invoice.invoice_date, end_date__gte=invoice.invoice_date, status=AccountingPeriod.Status.OPEN).first()
        if not period:
            raise ValidationError("No open accounting period covers this invoice date.")
        movement = StockMovement.objects.create(
            tenant=tenant, warehouse=invoice.warehouse,
            movement_type=StockMovement.MovementType.ISSUE, reference=f"SALE-{invoice.id}",
            movement_date=invoice.invoice_date, notes=f"Sales invoice {invoice.invoice_number}", created_by=request.user,
        )
        StockMovementLine.objects.bulk_create([
            StockMovementLine(movement=movement, product=line.product, quantity=line.quantity, unit_cost=Decimal("0.0000"), description=f"Sale {invoice.invoice_number}")
            for line in lines
        ])
        posted_response = StockMovementPostView().post(request, tenant_id, movement.id)
        if posted_response.status_code != status.HTTP_200_OK:
            raise ValidationError("The stock issue could not be posted. Check stock availability and inventory mapping.")
        movement.refresh_from_db()
        revenue_journal = JournalEntry.objects.create(
            tenant=tenant, fiscal_year=fiscal_year, period=period,
            entry_number=f"SALE-{invoice.id}", entry_date=invoice.invoice_date,
            narration=f"Sales invoice {invoice.invoice_number} / {customer.name}"[:500],
            status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal",
        )
        journal_lines = [
            JournalLine(entry=revenue_journal, account=receivable, debit=invoice.subtotal + invoice.tax_total, description=f"Receivable from {customer.name}"[:240]),
            JournalLine(entry=revenue_journal, account=revenue, credit=invoice.subtotal, description=f"Sales revenue {invoice.invoice_number}"[:240]),
        ]
        tax_by_code = {}
        for line in lines:
            if line.tax_code_id and line.tax_amount:
                tax_by_code[line.tax_code_id] = tax_by_code.get(line.tax_code_id, Decimal("0.00")) + line.tax_amount
        mappings = TaxAccountMapping.objects.filter(tax_code_id__in=tax_by_code).select_related("account", "tax_code")
        mapped = {item.tax_code_id: item for item in mappings}
        if set(tax_by_code) != set(mapped):
            raise ValidationError("Every sales tax code must have an active general-ledger account mapping.")
        for code_id, tax_amount in tax_by_code.items():
            mapping = mapped[code_id]
            if mapping.account.tenant_id != tenant.id or not mapping.account.is_active or not mapping.account.allow_posting:
                raise ValidationError("A sales tax account mapping is unavailable.")
            journal_lines.append(JournalLine(entry=revenue_journal, account=mapping.account, credit=tax_amount, description=f"Output tax {mapping.tax_code.code}"))
        JournalLine.objects.bulk_create(journal_lines)
        invoice.status = SalesInvoice.Status.POSTED
        invoice.stock_movement = movement
        invoice.journal_entry = revenue_journal
        invoice.posted_at = timezone.now()
        invoice.save(update_fields=["status", "stock_movement", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(
            tenant=tenant, actor=request.user, action="sales_invoice_posted",
            object_type="SalesInvoice", object_id=str(invoice.id),
            metadata={"customer_id": customer.id, "stock_movement_id": movement.id, "journal_entry_id": revenue_journal.id, "amount": str(invoice.subtotal)},
        )
        return Response(SalesInvoiceReadSerializer(invoice).data, status=status.HTTP_200_OK)

    def _default_warehouse(self, tenant):
        from apps.inventory.models import Warehouse
        warehouse = Warehouse.objects.filter(tenant=tenant, is_active=True).order_by("id").first()
        if not warehouse:
            raise ValidationError("Create an active warehouse before posting sales invoices.")
        return warehouse.id
