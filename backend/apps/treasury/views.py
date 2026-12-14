from decimal import Decimal
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounting.models import AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from apps.tenants.models import Tenant
from apps.sales.models import SalesInvoice
from apps.purchasing.models import PurchaseInvoice as PurchaseInvoiceModel
from apps.purchasing.models import PurchaseInvoice
from .models import CashBankAccount, CustomerReceipt, SupplierPayment
from .permissions import TreasuryManagePermission
from .serializers import CashBankAccountSerializer, CustomerReceiptSerializer, SupplierPaymentSerializer


class TenantTreasuryMixin:
    permission_classes = [TreasuryManagePermission]

    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class CashBankAccountListCreateView(TenantTreasuryMixin, generics.ListCreateAPIView):
    serializer_class = CashBankAccountSerializer

    def get_queryset(self):
        return CashBankAccount.objects.filter(tenant=self.get_tenant()).select_related("account")


class CustomerReceiptListCreateView(TenantTreasuryMixin, generics.ListCreateAPIView):
    serializer_class = CustomerReceiptSerializer

    def get_queryset(self):
        return CustomerReceipt.objects.filter(tenant=self.get_tenant()).select_related("customer", "invoice", "cash_bank_account", "journal_entry")


class SupplierPaymentListCreateView(TenantTreasuryMixin, generics.ListCreateAPIView):
    serializer_class = SupplierPaymentSerializer

    def get_queryset(self):
        return SupplierPayment.objects.filter(tenant=self.get_tenant()).select_related("supplier", "invoice", "cash_bank_account", "journal_entry")


def get_open_period(tenant, entry_date):
    year = FiscalYear.objects.filter(tenant=tenant, start_date__lte=entry_date, end_date__gte=entry_date, status=FiscalYear.Status.OPEN).first()
    if not year:
        raise ValidationError("No open fiscal year covers this transaction date.")
    period = AccountingPeriod.objects.filter(fiscal_year=year, start_date__lte=entry_date, end_date__gte=entry_date, status=AccountingPeriod.Status.OPEN).first()
    if not period:
        raise ValidationError("No open accounting period covers this transaction date.")
    return year, period


class CustomerReceiptPostView(APIView):
    permission_classes = [TreasuryManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, receipt_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        receipt = get_object_or_404(CustomerReceipt.objects.select_for_update().select_related("customer__receivable_account", "invoice", "cash_bank_account__account"), pk=receipt_id, tenant=tenant)
        if receipt.status != CustomerReceipt.Status.DRAFT:
            raise ValidationError("Only draft customer receipts can be posted.")
        invoice = SalesInvoice.objects.select_for_update().get(pk=receipt.invoice_id, tenant=tenant)
        if receipt.customer_id != invoice.customer_id or invoice.status != SalesInvoice.Status.POSTED:
            raise ValidationError("Receipt must reference a posted invoice for the selected customer.")
        if receipt.cash_bank_account.tenant_id != tenant.id or not receipt.cash_bank_account.is_active:
            raise ValidationError("Cash/bank account is unavailable.")
        received = CustomerReceipt.objects.filter(invoice=invoice, status=CustomerReceipt.Status.POSTED).exclude(pk=receipt.pk).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        if received + receipt.amount > invoice.subtotal:
            raise ValidationError("Receipt exceeds the remaining invoice balance.")
        account, cash = receipt.customer.receivable_account, receipt.cash_bank_account.account
        if any(not a.is_active or not a.allow_posting or a.tenant_id != tenant.id for a in [account, cash]) or not cash.is_cash_account:
            raise ValidationError("Receivable or cash/bank GL account is unavailable.")
        year, period = get_open_period(tenant, receipt.receipt_date)
        journal = JournalEntry.objects.create(tenant=tenant, fiscal_year=year, period=period, entry_number=f"RCPT-{receipt.id}", entry_date=receipt.receipt_date, narration=f"Customer receipt {receipt.receipt_number}"[:500], status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal")
        JournalLine.objects.bulk_create([
            JournalLine(entry=journal, account=cash, debit=receipt.amount, description=f"Receipt from {receipt.customer.name}"[:240]),
            JournalLine(entry=journal, account=account, credit=receipt.amount, description=f"Settle invoice {receipt.invoice.invoice_number}"[:240]),
        ])
        receipt.status = CustomerReceipt.Status.POSTED
        receipt.journal_entry = journal
        receipt.posted_at = timezone.now()
        receipt.save(update_fields=["status", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(tenant=tenant, actor=request.user, action="customer_receipt_posted", object_type="CustomerReceipt", object_id=str(receipt.id), metadata={"invoice_id": receipt.invoice_id, "journal_entry_id": journal.id, "amount": str(receipt.amount)})
        return Response(CustomerReceiptSerializer(receipt).data, status=status.HTTP_200_OK)


class SupplierPaymentPostView(APIView):
    permission_classes = [TreasuryManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, payment_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        payment = get_object_or_404(SupplierPayment.objects.select_for_update().select_related("supplier__payable_account", "invoice", "cash_bank_account__account"), pk=payment_id, tenant=tenant)
        if payment.status != SupplierPayment.Status.DRAFT:
            raise ValidationError("Only draft supplier payments can be posted.")
        invoice = PurchaseInvoiceModel.objects.select_for_update().get(pk=payment.invoice_id, tenant=tenant)
        if payment.supplier_id != invoice.supplier_id or invoice.status != PurchaseInvoiceModel.Status.POSTED:
            raise ValidationError("Payment must reference a posted invoice for the selected supplier.")
        if payment.cash_bank_account.tenant_id != tenant.id or not payment.cash_bank_account.is_active:
            raise ValidationError("Cash/bank account is unavailable.")
        paid = SupplierPayment.objects.filter(invoice=invoice, status=SupplierPayment.Status.POSTED).exclude(pk=payment.pk).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        if paid + payment.amount > invoice.subtotal:
            raise ValidationError("Payment exceeds the remaining supplier invoice balance.")
        account, cash = payment.supplier.payable_account, payment.cash_bank_account.account
        if any(not a.is_active or not a.allow_posting or a.tenant_id != tenant.id for a in [account, cash]) or not cash.is_cash_account:
            raise ValidationError("Payable or cash/bank GL account is unavailable.")
        year, period = get_open_period(tenant, payment.payment_date)
        journal = JournalEntry.objects.create(tenant=tenant, fiscal_year=year, period=period, entry_number=f"PAY-{payment.id}", entry_date=payment.payment_date, narration=f"Supplier payment {payment.payment_number}"[:500], status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal")
        JournalLine.objects.bulk_create([
            JournalLine(entry=journal, account=account, debit=payment.amount, description=f"Settle supplier invoice {payment.invoice.supplier_invoice_number}"[:240]),
            JournalLine(entry=journal, account=cash, credit=payment.amount, description=f"Payment to {payment.supplier.name}"[:240]),
        ])
        payment.status = SupplierPayment.Status.POSTED
        payment.journal_entry = journal
        payment.posted_at = timezone.now()
        payment.save(update_fields=["status", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(tenant=tenant, actor=request.user, action="supplier_payment_posted", object_type="SupplierPayment", object_id=str(payment.id), metadata={"invoice_id": payment.invoice_id, "journal_entry_id": journal.id, "amount": str(payment.amount)})
        return Response(SupplierPaymentSerializer(payment).data, status=status.HTTP_200_OK)
