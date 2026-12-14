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
from apps.inventory.serializers import StockMovementReadSerializer
from apps.inventory.views import StockMovementPostView
from apps.tenants.models import Tenant
from apps.taxation.models import TaxAccountMapping
from .models import PurchaseInvoice, Supplier
from .permissions import PurchasingAccessPermission, PurchasingManagePermission
from .serializers import SupplierSerializer, PurchaseInvoiceCreateSerializer, PurchaseInvoiceReadSerializer


class TenantPurchasingMixin:
    permission_classes = [PurchasingAccessPermission]

    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class SupplierListCreateView(TenantPurchasingMixin, generics.ListCreateAPIView):
    permission_classes = [PurchasingManagePermission]
    serializer_class = SupplierSerializer

    def get_queryset(self):
        return Supplier.objects.filter(tenant=self.get_tenant()).select_related("payable_account")


class PurchaseInvoiceListCreateView(TenantPurchasingMixin, generics.ListCreateAPIView):
    permission_classes = [PurchasingManagePermission]

    def get_queryset(self):
        return PurchaseInvoice.objects.filter(tenant=self.get_tenant()).select_related("supplier", "warehouse").prefetch_related("lines__product")

    def get_serializer_class(self):
        return PurchaseInvoiceCreateSerializer if self.request.method == "POST" else PurchaseInvoiceReadSerializer


class PurchaseInvoicePostView(APIView):
    permission_classes = [PurchasingManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, invoice_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        invoice = get_object_or_404(
            PurchaseInvoice.objects.select_for_update().select_related("supplier", "warehouse"),
            pk=invoice_id, tenant=tenant,
        )
        if invoice.status != PurchaseInvoice.Status.DRAFT:
            raise ValidationError("Only draft purchase invoices can be posted.")
        if not invoice.lines.exists() or invoice.subtotal <= Decimal("0.00"):
            raise ValidationError("A purchase invoice must have lines and a positive total.")
        mapping = InventoryAccountMapping.objects.filter(tenant=tenant).select_related("goods_received_clearing_account").first()
        if not mapping:
            raise ValidationError("Configure inventory account mapping before posting purchase invoices.")
        supplier = invoice.supplier
        payable = supplier.payable_account
        clearing = mapping.goods_received_clearing_account
        if any(a.tenant_id != tenant.id or not a.is_active or not a.allow_posting for a in [payable, clearing]):
            raise ValidationError("Supplier payable or goods-received clearing account is unavailable.")
        fiscal_year = FiscalYear.objects.filter(tenant=tenant, start_date__lte=invoice.invoice_date, end_date__gte=invoice.invoice_date, status=FiscalYear.Status.OPEN).first()
        if not fiscal_year:
            raise ValidationError("No open fiscal year covers this invoice date.")
        period = AccountingPeriod.objects.filter(fiscal_year=fiscal_year, start_date__lte=invoice.invoice_date, end_date__gte=invoice.invoice_date, status=AccountingPeriod.Status.OPEN).first()
        if not period:
            raise ValidationError("No open accounting period covers this invoice date.")

        movement = StockMovement.objects.create(
            tenant=tenant, warehouse=invoice.warehouse, movement_type=StockMovement.MovementType.RECEIPT,
            reference=f"PUR-{invoice.id}", movement_date=invoice.invoice_date,
            notes=f"Purchase invoice {invoice.supplier_invoice_number}", created_by=request.user,
        )
        StockMovementLine.objects.bulk_create([
            StockMovementLine(movement=movement, product=line.product, quantity=line.quantity, unit_cost=line.unit_cost, description=f"Purchase {invoice.supplier_invoice_number}")
            for line in invoice.lines.select_related("product").all()
        ])
        # Reuse the inventory posting service so stock valuation and the inventory/GRNI journal remain consistent.
        posted_response = StockMovementPostView().post(request, tenant_id, movement.id)
        if posted_response.status_code != status.HTTP_200_OK:
            raise ValidationError("The inventory receipt could not be posted.")
        movement.refresh_from_db()
        amount = invoice.subtotal
        payable_journal = JournalEntry.objects.create(
            tenant=tenant, fiscal_year=fiscal_year, period=period,
            entry_number=f"PUR-{invoice.id}", entry_date=invoice.invoice_date,
            narration=f"Supplier invoice {supplier.name} / {invoice.supplier_invoice_number}"[:500],
            status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal",
        )
        payable_lines = [
            JournalLine(entry=payable_journal, account=clearing, debit=amount, description="Clear goods received for supplier invoice"),
            JournalLine(entry=payable_journal, account=payable, credit=amount + invoice.tax_total, description=f"Payable to {supplier.name}"[:240]),
        ]
        tax_by_code = {}
        for line in invoice.lines.select_related("tax_code").all():
            if line.tax_code_id and line.tax_amount:
                tax_by_code[line.tax_code_id] = tax_by_code.get(line.tax_code_id, Decimal("0.00")) + line.tax_amount
        mappings = TaxAccountMapping.objects.filter(tax_code_id__in=tax_by_code).select_related("account", "tax_code")
        mapped = {item.tax_code_id: item for item in mappings}
        if set(tax_by_code) != set(mapped):
            raise ValidationError("Every purchase tax code must have an input-tax account mapping.")
        for code_id, tax_amount in tax_by_code.items():
            mapping_item = mapped[code_id]
            if mapping_item.account.tenant_id != tenant.id or not mapping_item.account.is_active or not mapping_item.account.allow_posting:
                raise ValidationError("A purchase tax account mapping is unavailable.")
            payable_lines.append(JournalLine(entry=payable_journal, account=mapping_item.account, debit=tax_amount, description=f"Input tax {mapping_item.tax_code.code}"))
        JournalLine.objects.bulk_create(payable_lines)
        invoice.status = PurchaseInvoice.Status.POSTED
        invoice.stock_movement = movement
        invoice.journal_entry = payable_journal
        invoice.posted_at = timezone.now()
        invoice.save(update_fields=["status", "stock_movement", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(
            tenant=tenant, actor=request.user, action="purchase_invoice_posted",
            object_type="PurchaseInvoice", object_id=str(invoice.id),
            metadata={"supplier_id": supplier.id, "stock_movement_id": movement.id, "journal_entry_id": payable_journal.id, "amount": str(amount)},
        )
        return Response(PurchaseInvoiceReadSerializer(invoice).data, status=status.HTTP_200_OK)
