from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounting.models import AccountingAuditEvent, JournalEntry, JournalLine
from apps.inventory.models import InventoryAccountMapping, StockMovement, StockMovementLine
from apps.inventory.views import StockMovementPostView
from apps.sales.models import SalesInvoice, SalesInvoiceLine
from apps.purchasing.models import PurchaseInvoice, PurchaseInvoiceLine
from apps.tenants.models import Tenant
from apps.treasury.views import get_open_period
from apps.taxation.models import TaxAccountMapping
from apps.sales.permissions import SalesManagePermission
from .models import CreditNote, CreditNoteLine, PurchaseReturn, PurchaseReturnLine
from .serializers import CreditNoteCreateSerializer, PurchaseReturnCreateSerializer


class TenantReturnsMixin:
    permission_classes = [SalesManagePermission]

    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class CreditNoteListCreateView(TenantReturnsMixin, generics.ListCreateAPIView):
    serializer_class = CreditNoteCreateSerializer

    def get_queryset(self):
        return CreditNote.objects.filter(tenant=self.get_tenant()).select_related("original_invoice", "return_account").prefetch_related("lines")


class PurchaseReturnListCreateView(TenantReturnsMixin, generics.ListCreateAPIView):
    serializer_class = PurchaseReturnCreateSerializer

    def get_queryset(self):
        return PurchaseReturn.objects.filter(tenant=self.get_tenant()).select_related("original_invoice").prefetch_related("lines")


def _check_return_quantities(lines, model, relation_name, source_field, source_quantity):
    for line in lines:
        already = model.objects.filter(
            **{source_field: getattr(line, source_field)},
            **{f"{relation_name}__status": "posted"},
        ).aggregate(total=Sum("quantity"))["total"] or Decimal("0.000")
        if already + line.quantity > getattr(getattr(line, source_field), source_quantity):
            raise ValidationError(f"Return quantity exceeds the unreturned quantity for source line {getattr(line, source_field).id}.")


class CreditNotePostView(APIView):
    permission_classes = [SalesManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, note_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        note = get_object_or_404(CreditNote.objects.select_for_update().select_related("original_invoice__customer", "original_invoice__warehouse", "return_account"), pk=note_id, tenant=tenant)
        if note.status != CreditNote.Status.DRAFT:
            raise ValidationError("Only draft credit notes can be posted.")
        invoice = SalesInvoice.objects.select_for_update().get(pk=note.original_invoice_id, tenant=tenant)
        if invoice.status != SalesInvoice.Status.POSTED:
            raise ValidationError("The original sales invoice must be posted.")
        lines = list(note.lines.select_related("invoice_line__product", "invoice_line__tax_code").all())
        if not lines:
            raise ValidationError("A credit note requires at least one line.")
        _check_return_quantities(lines, CreditNoteLine, "credit_note", "invoice_line", "quantity")
        movement = StockMovement.objects.create(
            tenant=tenant, warehouse=invoice.warehouse, movement_type=StockMovement.MovementType.CUSTOMER_RETURN,
            reference=f"CRN-{note.id}", movement_date=note.credit_date, notes=f"Sales return {note.credit_note_number}", created_by=request.user,
        )
        original_costs = {row.product_id: row.unit_cost for row in invoice.stock_movement.lines.select_related("product").all()}
        StockMovementLine.objects.bulk_create([
            StockMovementLine(movement=movement, product=line.invoice_line.product, quantity=line.quantity,
                unit_cost=original_costs[line.invoice_line.product_id], description=f"Customer return {note.credit_note_number}")
            for line in lines
        ])
        posted = StockMovementPostView().post(request, tenant_id, movement.id)
        if posted.status_code != status.HTTP_200_OK:
            raise ValidationError("Could not post returned stock.")
        movement.refresh_from_db()
        year, period = get_open_period(tenant, note.credit_date)
        receivable = invoice.customer.receivable_account
        account = note.return_account
        if any(a.tenant_id != tenant.id or not a.is_active or not a.allow_posting for a in [receivable, account]):
            raise ValidationError("Receivable or sales return account is unavailable.")
        journal = JournalEntry.objects.create(tenant=tenant, fiscal_year=year, period=period, entry_number=f"CRN-{note.id}", entry_date=note.credit_date, narration=f"Sales credit note {note.credit_note_number}"[:500], status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal")
        journal_lines = [
            JournalLine(entry=journal, account=account, debit=note.subtotal, description=f"Sales return {note.credit_note_number}"),
            JournalLine(entry=journal, account=receivable, credit=note.subtotal + note.tax_total, description=f"Credit customer {invoice.customer.name}"[:240]),
        ]
        tax_by_code = {}
        for line in lines:
            code_id = line.invoice_line.tax_code_id
            if code_id and line.tax_amount:
                tax_by_code[code_id] = tax_by_code.get(code_id, Decimal("0.00")) + line.tax_amount
        mappings = TaxAccountMapping.objects.filter(tax_code_id__in=tax_by_code).select_related("account", "tax_code")
        mapped = {item.tax_code_id: item for item in mappings}
        if set(tax_by_code) != set(mapped):
            raise ValidationError("Every credit-note tax code must have an output-tax account mapping.")
        for code_id, tax_amount in tax_by_code.items():
            mapping = mapped[code_id]
            journal_lines.append(JournalLine(entry=journal, account=mapping.account, debit=tax_amount, description=f"Reverse output tax {mapping.tax_code.code}"))
        JournalLine.objects.bulk_create(journal_lines)
        note.status = CreditNote.Status.POSTED
        note.stock_movement = movement
        note.journal_entry = journal
        note.posted_at = timezone.now()
        note.save(update_fields=["status", "stock_movement", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(tenant=tenant, actor=request.user, action="sales_credit_note_posted", object_type="CreditNote", object_id=str(note.id), metadata={"invoice_id": invoice.id, "stock_movement_id": movement.id, "journal_entry_id": journal.id, "amount": str(note.subtotal)})
        return Response({"id": note.id, "credit_note_number": note.credit_note_number, "status": note.status, "subtotal": str(note.subtotal), "tax_total": str(note.tax_total), "inventory_carrying_value": str(cost_value), "purchase_price_variance": str(price_variance), "stock_movement": movement.id, "journal_entry": journal.id}, status=200)


class PurchaseReturnPostView(APIView):
    permission_classes = [SalesManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, return_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        note = get_object_or_404(PurchaseReturn.objects.select_for_update().select_related("original_invoice__supplier", "original_invoice__warehouse"), pk=return_id, tenant=tenant)
        if note.status != PurchaseReturn.Status.DRAFT:
            raise ValidationError("Only draft purchase returns can be posted.")
        invoice = PurchaseInvoice.objects.select_for_update().get(pk=note.original_invoice_id, tenant=tenant)
        if invoice.status != PurchaseInvoice.Status.POSTED:
            raise ValidationError("The original purchase invoice must be posted.")
        lines = list(note.lines.select_related("invoice_line__product", "invoice_line__tax_code").all())
        if not lines:
            raise ValidationError("A purchase return requires at least one line.")
        _check_return_quantities(lines, PurchaseReturnLine, "purchase_return", "invoice_line", "quantity")
        tax_by_code = {}
        for line in lines:
            source = line.invoice_line
            if not source.tax_code_id or not source.tax_amount:
                line.tax_amount = Decimal("0.00")
                continue
            prior = PurchaseReturnLine.objects.filter(
                invoice_line=source, purchase_return__status=PurchaseReturn.Status.POSTED
            ).aggregate(quantity=Sum("quantity"), tax=Sum("tax_amount"))
            prior_quantity = prior["quantity"] or Decimal("0.000")
            prior_tax = prior["tax"] or Decimal("0.00")
            cumulative_quantity = prior_quantity + line.quantity
            cumulative_tax = (source.tax_amount * cumulative_quantity / source.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            line.tax_amount = cumulative_tax - prior_tax
            tax_by_code[source.tax_code_id] = tax_by_code.get(source.tax_code_id, Decimal("0.00")) + line.tax_amount
        note.tax_total = sum(tax_by_code.values(), Decimal("0.00"))
        mappings = TaxAccountMapping.objects.filter(tax_code_id__in=tax_by_code).select_related("account", "tax_code")
        mapped = {item.tax_code_id: item for item in mappings}
        if set(tax_by_code) != set(mapped):
            raise ValidationError("Every purchase-return tax code must have an input-tax account mapping.")
        for mapping_item in mapped.values():
            if mapping_item.tax_code.tenant_id != tenant.id or mapping_item.tax_code.tax_type != "input_sales_tax" or mapping_item.account.tenant_id != tenant.id or not mapping_item.account.is_active or not mapping_item.account.allow_posting:
                raise ValidationError("A purchase-return input-tax account mapping is unavailable.")
        PurchaseReturnLine.objects.bulk_update(lines, ["tax_amount"])
        movement = StockMovement.objects.create(
            tenant=tenant, warehouse=invoice.warehouse, movement_type=StockMovement.MovementType.SUPPLIER_RETURN,
            reference=f"PRN-{note.id}", movement_date=note.return_date, notes=f"Purchase return {note.return_number}", created_by=request.user,
        )
        StockMovementLine.objects.bulk_create([
            StockMovementLine(movement=movement, product=line.invoice_line.product, quantity=line.quantity,
                unit_cost=line.unit_cost, description=f"Supplier return {note.return_number}")
            for line in lines
        ])
        posted = StockMovementPostView().post(request, tenant_id, movement.id)
        if posted.status_code != status.HTTP_200_OK:
            raise ValidationError("Could not post returned stock.")
        movement.refresh_from_db()
        cost_value = sum((row.quantity * row.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) for row in movement.lines.all())
        invoice_return_value = sum(
            (line.quantity * line.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            for line in lines
        )
        price_variance = invoice_return_value - cost_value
        inventory_mapping = InventoryAccountMapping.objects.filter(tenant=tenant).select_related(
            "purchase_price_variance_account"
        ).first()
        variance_account = inventory_mapping.purchase_price_variance_account if inventory_mapping else None
        if price_variance and (
            variance_account is None
            or variance_account.tenant_id != tenant.id
            or variance_account.account_type != "expense"
            or not variance_account.is_active
            or not variance_account.allow_posting
        ):
            raise ValidationError(
                "The purchase return differs from inventory carrying value. Configure an active, postable purchase-price variance expense account before posting."
            )
        year, period = get_open_period(tenant, note.return_date)
        payable = invoice.supplier.payable_account
        clearing = invoice.stock_movement.journal_entry.lines.filter(credit__gt=0).first().account
        journal = JournalEntry.objects.create(tenant=tenant, fiscal_year=year, period=period, entry_number=f"PRN-{note.id}", entry_date=note.return_date, narration=f"Purchase return {note.return_number}"[:500], status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal")
        journal_lines = [
            JournalLine(entry=journal, account=payable, debit=invoice_return_value + note.tax_total, description=f"Reduce supplier payable {invoice.supplier.name}"[:240]),
            JournalLine(entry=journal, account=clearing, credit=cost_value, description=f"Supplier return {note.return_number}"),
        ]
        if price_variance > Decimal("0.00"):
            journal_lines.append(JournalLine(
                entry=journal, account=variance_account, credit=price_variance,
                description=f"Favourable purchase return price variance {note.return_number}",
            ))
        elif price_variance < Decimal("0.00"):
            journal_lines.append(JournalLine(
                entry=journal, account=variance_account, debit=-price_variance,
                description=f"Unfavourable purchase return price variance {note.return_number}",
            ))
        for code_id, tax_amount in tax_by_code.items():
            mapping_item = mapped[code_id]
            journal_lines.append(JournalLine(entry=journal, account=mapping_item.account, credit=tax_amount, description=f"Reverse input tax {mapping_item.tax_code.code}"))
        JournalLine.objects.bulk_create(journal_lines)
        note.subtotal = invoice_return_value
        note.status = PurchaseReturn.Status.POSTED
        note.stock_movement = movement
        note.journal_entry = journal
        note.posted_at = timezone.now()
        note.save(update_fields=["subtotal", "tax_total", "status", "stock_movement", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(tenant=tenant, actor=request.user, action="purchase_return_posted", object_type="PurchaseReturn", object_id=str(note.id), metadata={"invoice_id": invoice.id, "stock_movement_id": movement.id, "journal_entry_id": journal.id, "invoice_return_value": str(invoice_return_value), "inventory_carrying_value": str(cost_value), "purchase_price_variance": str(price_variance), "tax_total": str(note.tax_total)})
        return Response({"id": note.id, "return_number": note.return_number, "status": note.status, "subtotal": str(note.subtotal), "tax_total": str(note.tax_total), "inventory_carrying_value": str(cost_value), "purchase_price_variance": str(price_variance), "stock_movement": movement.id, "journal_entry": journal.id}, status=200)
