from decimal import Decimal, InvalidOperation
from datetime import date
import csv
import io
from django.db import transaction
from django.db.models import Sum, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.accounting.models import AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from apps.tenants.models import Tenant
from apps.sales.models import SalesInvoice
from apps.purchasing.models import PurchaseInvoice
from apps.returns.models import CreditNote, PurchaseReturn
from .models import BankStatement, BankStatementLine, CashBankAccount, CustomerReceipt, SupplierPayment
from .permissions import TreasuryManagePermission
from .serializers import BankStatementLineSerializer, BankStatementSerializer, CashBankAccountSerializer, CustomerReceiptSerializer, SupplierPaymentSerializer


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
        invoice_total = invoice.subtotal + invoice.tax_total
        if received + receipt.amount > invoice_total:
            raise ValidationError("Receipt exceeds the remaining invoice balance.")
        account, cash = receipt.customer.receivable_account, receipt.cash_bank_account.account
        if any(not a.is_active or not a.allow_posting or a.tenant_id != tenant.id for a in [account, cash]) or not cash.is_cash_account:
            raise ValidationError("Receivable or cash/bank GL account is unavailable.")
        net_cash = receipt.amount - receipt.withholding_tax_amount
        journal_lines = [JournalLine(entry=None, account=cash, debit=net_cash, description=f"Net receipt from {receipt.customer.name}"[:240])]
        if receipt.withholding_tax_amount:
            code = receipt.withholding_tax_code
            mapping = getattr(code, "account_mapping", None)
            if mapping is None:
                raise ValidationError("Configure a GL account mapping for the customer withholding tax code.")
            tax_account = mapping.account
            if code.tax_type != "withholding_receivable" or code.tenant_id != tenant.id or not code.is_active or tax_account.tenant_id != tenant.id or not tax_account.is_active or not tax_account.allow_posting or tax_account.account_type != "asset":
                raise ValidationError("Customer withholding tax mapping must be an active, postable asset account in this tenant.")
            journal_lines.append(JournalLine(entry=None, account=tax_account, debit=receipt.withholding_tax_amount, description=f"Withholding receivable: {code.code}"[:240]))
        journal_lines.append(JournalLine(entry=None, account=account, credit=receipt.amount, description=f"Settle invoice {receipt.invoice.invoice_number}"[:240]))
        year, period = get_open_period(tenant, receipt.receipt_date)
        journal = JournalEntry.objects.create(tenant=tenant, fiscal_year=year, period=period, entry_number=f"RCPT-{receipt.id}", entry_date=receipt.receipt_date, narration=f"Customer receipt {receipt.receipt_number}"[:500], status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal")
        for line in journal_lines:
            line.entry = journal
        JournalLine.objects.bulk_create(journal_lines)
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
        invoice = PurchaseInvoice.objects.select_for_update().get(pk=payment.invoice_id, tenant=tenant)
        if payment.supplier_id != invoice.supplier_id or invoice.status != PurchaseInvoice.Status.POSTED:
            raise ValidationError("Payment must reference a posted invoice for the selected supplier.")
        if payment.cash_bank_account.tenant_id != tenant.id or not payment.cash_bank_account.is_active:
            raise ValidationError("Cash/bank account is unavailable.")
        paid = SupplierPayment.objects.filter(invoice=invoice, status=SupplierPayment.Status.POSTED).exclude(pk=payment.pk).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        invoice_total = invoice.subtotal + invoice.tax_total
        if paid + payment.amount > invoice_total:
            raise ValidationError("Payment exceeds the remaining supplier invoice balance.")
        account, cash = payment.supplier.payable_account, payment.cash_bank_account.account
        if any(not a.is_active or not a.allow_posting or a.tenant_id != tenant.id for a in [account, cash]) or not cash.is_cash_account:
            raise ValidationError("Payable or cash/bank GL account is unavailable.")
        net_cash = payment.amount - payment.withholding_tax_amount
        journal_lines = [JournalLine(entry=None, account=account, debit=payment.amount, description=f"Settle supplier invoice {payment.invoice.supplier_invoice_number}"[:240]),
                         JournalLine(entry=None, account=cash, credit=net_cash, description=f"Net payment to {payment.supplier.name}"[:240])]
        if payment.withholding_tax_amount:
            code = payment.withholding_tax_code
            mapping = getattr(code, "account_mapping", None)
            if mapping is None:
                raise ValidationError("Configure a GL account mapping for the supplier withholding tax code.")
            tax_account = mapping.account
            if code.tax_type != "withholding_payable" or code.tenant_id != tenant.id or not code.is_active or not tax_account.is_active or not tax_account.allow_posting or tax_account.tenant_id != tenant.id or tax_account.account_type != "liability":
                raise ValidationError("Supplier withholding tax mapping must be an active, postable liability account in this tenant.")
            journal_lines.append(JournalLine(entry=None, account=tax_account, credit=payment.withholding_tax_amount, description=f"Withholding payable: {code.code}"[:240]))
        year, period = get_open_period(tenant, payment.payment_date)
        journal = JournalEntry.objects.create(tenant=tenant, fiscal_year=year, period=period, entry_number=f"PAY-{payment.id}", entry_date=payment.payment_date, narration=f"Supplier payment {payment.payment_number}"[:500], status=JournalEntry.Status.POSTED, created_by=request.user, posted_at=timezone.now(), entry_kind="normal")
        for line in journal_lines:
            line.entry = journal
        JournalLine.objects.bulk_create(journal_lines)
        payment.status = SupplierPayment.Status.POSTED
        payment.journal_entry = journal
        payment.posted_at = timezone.now()
        payment.save(update_fields=["status", "journal_entry", "posted_at"])
        AccountingAuditEvent.objects.create(tenant=tenant, actor=request.user, action="supplier_payment_posted", object_type="SupplierPayment", object_id=str(payment.id), metadata={"invoice_id": payment.invoice_id, "journal_entry_id": journal.id, "amount": str(payment.amount)})
        return Response(SupplierPaymentSerializer(payment).data, status=status.HTTP_200_OK)


def _aging_report(tenant, as_of, invoice_model, party_field, invoice_number_field, date_field, due_field, amount_field, payment_model, adjustment_model):
    invoices = invoice_model.objects.filter(tenant=tenant, status="posted").select_related(party_field).order_by(due_field, date_field, "id")
    rows = []
    totals = {key: Decimal("0.00") for key in ["current", "1_30", "31_60", "61_90", "over_90", "total"]}
    for invoice in invoices:
        paid = payment_model.objects.filter(tenant=tenant, invoice=invoice, status="posted").aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        adjustment_queryset = adjustment_model.objects.filter(tenant=tenant, original_invoice=invoice, status="posted")
        credits = adjustment_queryset.aggregate(total=Sum("subtotal"))["total"] or Decimal("0.00")
        if any(field.name == "tax_total" for field in adjustment_model._meta.get_fields()):
            credits += adjustment_queryset.aggregate(total=Sum("tax_total"))["total"] or Decimal("0.00")
        invoice_total = getattr(invoice, amount_field) + getattr(invoice, "tax_total", Decimal("0.00"))
        outstanding = (invoice_total - paid - credits).quantize(Decimal("0.01"))
        if outstanding <= 0:
            continue
        due_date = getattr(invoice, due_field) or getattr(invoice, date_field)
        age_days = (as_of - due_date).days
        bucket = "current" if age_days <= 0 else "1_30" if age_days <= 30 else "31_60" if age_days <= 60 else "61_90" if age_days <= 90 else "over_90"
        totals[bucket] += outstanding
        totals["total"] += outstanding
        party = getattr(invoice, party_field)
        rows.append({
            "invoice_id": invoice.id,
            "invoice_number": getattr(invoice, invoice_number_field),
            "party_name": party.name,
            "invoice_date": getattr(invoice, date_field).isoformat(),
            "due_date": due_date.isoformat(),
            "age_days": age_days,
            "bucket": bucket,
            "invoice_total": str(invoice_total),
            "paid_amount": str(paid),
            "credit_note_or_return_amount": str(credits),
            "outstanding_amount": str(outstanding),
        })
    return {
        "as_of": as_of.isoformat(),
        "currency_note": "Amounts use the tenant base currency; multi-currency is not yet enabled.",
        "summary": {key: str(value.quantize(Decimal("0.01"))) for key, value in totals.items()},
        "invoices": rows,
    }


def _report_date(request):
    raw = request.query_params.get("as_of")
    if not raw:
        return timezone.localdate()
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValidationError({"as_of": "Use a valid date in YYYY-MM-DD format."})


class ReceivablesAgingView(APIView):
    permission_classes = [TreasuryManagePermission]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        result = _aging_report(tenant, _report_date(request), SalesInvoice, "customer", "invoice_number", "invoice_date", "due_date", "subtotal", CustomerReceipt, CreditNote)
        return Response(result)


class PayablesAgingView(APIView):
    permission_classes = [TreasuryManagePermission]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        result = _aging_report(tenant, _report_date(request), PurchaseInvoice, "supplier", "supplier_invoice_number", "invoice_date", "due_date", "subtotal", SupplierPayment, PurchaseReturn)
        return Response(result)


class BankStatementListCreateView(TenantTreasuryMixin, generics.ListCreateAPIView):
    serializer_class = BankStatementSerializer

    def get_queryset(self):
        return BankStatement.objects.filter(tenant=self.get_tenant()).select_related("cash_bank_account")




class BankStatementDashboardView(APIView):
    permission_classes = [TreasuryManagePermission]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        statements = BankStatement.objects.filter(tenant=tenant).select_related("cash_bank_account", "cash_bank_account__account")
        results = []
        for statement in statements:
            lines = statement.lines.all()
            total_lines = lines.count()
            matched_lines = lines.filter(matched_journal_line__isnull=False).count()
            statement_movement = lines.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
            book_lines = JournalLine.objects.filter(
                entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
                entry__entry_date__gte=statement.start_date,
                entry__entry_date__lte=statement.end_date,
                account=statement.cash_bank_account.account,
            )
            book_debits = book_lines.aggregate(total=Sum("debit"))["total"] or Decimal("0.00")
            book_credits = book_lines.aggregate(total=Sum("credit"))["total"] or Decimal("0.00")
            book_movement = (book_debits - book_credits).quantize(Decimal("0.01"))
            bank_expected = (statement.opening_balance + statement_movement).quantize(Decimal("0.01"))
            book_expected = (statement.book_opening_balance + book_movement).quantize(Decimal("0.01"))
            results.append({
                **BankStatementSerializer(statement).data,
                "total_lines": total_lines,
                "matched_lines": matched_lines,
                "unmatched_lines": total_lines - matched_lines,
                "statement_movement": str(statement_movement.quantize(Decimal("0.01"))),
                "book_movement": str(book_movement),
                "expected_bank_closing_balance": str(bank_expected),
                "expected_book_closing_balance": str(book_expected),
                "difference": str((statement.closing_balance - book_expected).quantize(Decimal("0.01"))),
            })
        return Response(results)


class BankStatementLineSuggestionsView(APIView):
    permission_classes = [TreasuryManagePermission]

    def get(self, request, tenant_id, statement_id, line_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        statement = get_object_or_404(
            BankStatement.objects.select_related("cash_bank_account__account"),
            pk=statement_id, tenant=tenant,
        )
        line = get_object_or_404(BankStatementLine, pk=line_id, statement=statement)
        if line.matched_journal_line_id:
            raise ValidationError("This bank statement line is already matched.")
        candidates = JournalLine.objects.filter(
            account=statement.cash_bank_account.account,
            entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
            entry__entry_date__gte=statement.start_date,
            entry__entry_date__lte=statement.end_date,
            debit=Max("debit"),
        ) if False else JournalLine.objects.filter(
            account=statement.cash_bank_account.account,
            entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
            entry__entry_date__gte=statement.start_date,
            entry__entry_date__lte=statement.end_date,
        ).select_related("entry", "account").order_by("entry__entry_date", "id")
        suggestions = []
        for candidate in candidates:
            if hasattr(candidate, "bank_statement_match") and candidate.bank_statement_match:
                continue
            signed_amount = (candidate.debit - candidate.credit).quantize(Decimal("0.01"))
            if signed_amount != line.amount:
                continue
            suggestions.append({
                "journal_line": candidate.id,
                "journal_entry": candidate.entry_id,
                "entry_number": candidate.entry.entry_number,
                "entry_date": candidate.entry.entry_date.isoformat(),
                "description": candidate.description or candidate.entry.narration,
                "debit": str(candidate.debit),
                "credit": str(candidate.credit),
                "amount": str(signed_amount),
                "reference_match": bool(line.reference and line.reference.lower() in (candidate.description or "").lower()),
            })
        suggestions.sort(key=lambda item: (not item["reference_match"], item["entry_date"], item["journal_line"]))
        return Response({"statement_line": line.id, "suggestions": suggestions})


class BankStatementLinesView(APIView):
    permission_classes = [TreasuryManagePermission]

    def get_statement(self, tenant_id, statement_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        return get_object_or_404(
            BankStatement.objects.select_related("cash_bank_account"),
            pk=statement_id, tenant=tenant,
        )

    def get(self, request, tenant_id, statement_id):
        statement = self.get_statement(tenant_id, statement_id)
        lines = statement.lines.select_related("matched_journal_line").all()
        return Response(BankStatementLineSerializer(lines, many=True).data)

    def post(self, request, tenant_id, statement_id):
        statement = self.get_statement(tenant_id, statement_id)
        serializer = BankStatementLineSerializer(
            data=request.data, context={"statement": statement}
        )
        serializer.is_valid(raise_exception=True)
        line = serializer.save()
        return Response(BankStatementLineSerializer(line).data, status=status.HTTP_201_CREATED)


class BankStatementLineMatchView(APIView):
    permission_classes = [TreasuryManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, statement_id, line_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        statement = get_object_or_404(
            BankStatement.objects.select_for_update().select_related("cash_bank_account"),
            pk=statement_id, tenant=tenant,
        )
        if statement.status != BankStatement.Status.OPEN:
            raise ValidationError("Only open bank statements can be matched.")
        line = get_object_or_404(
            BankStatementLine.objects.select_for_update(), pk=line_id, statement=statement
        )
        if line.matched_journal_line_id:
            raise ValidationError("This bank statement line is already matched.")
        journal_line_id = request.data.get("journal_line")
        if not journal_line_id:
            raise ValidationError({"journal_line": "Provide the posted journal line ID to match."})
        journal_line = get_object_or_404(
            JournalLine.objects.select_related("entry", "account"),
            pk=journal_line_id,
            account=statement.cash_bank_account.account,
            entry__tenant=tenant,
            entry__status=JournalEntry.Status.POSTED,
            entry__entry_date__gte=statement.start_date,
            entry__entry_date__lte=statement.end_date,
        )
        if journal_line.bank_statement_match if hasattr(journal_line, "bank_statement_match") else False:
            raise ValidationError("This journal line is already matched to another bank statement line.")
        signed_book_amount = (journal_line.debit - journal_line.credit).quantize(Decimal("0.01"))
        if signed_book_amount != line.amount:
            raise ValidationError({
                "journal_line": "The journal line amount does not match the statement line. Deposits are positive; withdrawals are negative."
            })
        line.matched_journal_line = journal_line
        line.matched_at = timezone.now()
        line.save(update_fields=["matched_journal_line", "matched_at"])
        return Response(BankStatementLineSerializer(line).data)


class BankStatementReconcileView(APIView):
    permission_classes = [TreasuryManagePermission]

    @transaction.atomic
    def post(self, request, tenant_id, statement_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        statement = get_object_or_404(
            BankStatement.objects.select_for_update().select_related("cash_bank_account__account"),
            pk=statement_id, tenant=tenant,
        )
        if statement.status != BankStatement.Status.OPEN:
            raise ValidationError("Only open bank statements can be reconciled.")
        lines = statement.lines.select_for_update()
        total_lines = lines.count()
        matched_lines = lines.filter(matched_journal_line__isnull=False).count()
        if total_lines == 0:
            raise ValidationError("Add bank statement lines before reconciliation.")
        if matched_lines != total_lines:
            raise ValidationError("All bank statement lines must be matched before reconciliation.")

        statement_movement = lines.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
        book_lines = JournalLine.objects.filter(
            entry__tenant=tenant,
            entry__status=JournalEntry.Status.POSTED,
            entry__entry_date__gte=statement.start_date,
            entry__entry_date__lte=statement.end_date,
            account=statement.cash_bank_account.account,
        )
        book_debits = book_lines.aggregate(total=Sum("debit"))["total"] or Decimal("0.00")
        book_credits = book_lines.aggregate(total=Sum("credit"))["total"] or Decimal("0.00")
        book_movement = (book_debits - book_credits).quantize(Decimal("0.01"))
        expected_book_closing = (statement.book_opening_balance + book_movement).quantize(Decimal("0.01"))
        difference = (statement.closing_balance - expected_book_closing).quantize(Decimal("0.01"))
        expected_bank_closing = (statement.opening_balance + statement_movement).quantize(Decimal("0.01"))

        if expected_bank_closing != statement.closing_balance:
            raise ValidationError({
                "closing_balance": "Bank statement opening balance plus statement lines does not equal the supplied closing balance."
            })
        if difference != Decimal("0.00"):
            return Response({
                "status": "not_reconciled",
                "statement_number": statement.statement_number,
                "statement_movement": str(statement_movement.quantize(Decimal("0.01"))),
                "book_movement": str(book_movement),
                "expected_book_closing_balance": str(expected_book_closing),
                "bank_closing_balance": str(statement.closing_balance),
                "difference": str(difference),
                "message": "The statement is balanced internally, but the bank closing balance does not match the book balance. Investigate missing or incorrect transactions.",
            }, status=status.HTTP_200_OK)

        statement.status = BankStatement.Status.RECONCILED
        statement.reconciled_at = timezone.now()
        statement.save(update_fields=["status", "reconciled_at"])
        AccountingAuditEvent.objects.create(
            tenant=tenant, actor=request.user, action="bank_statement_reconciled",
            object_type="BankStatement", object_id=str(statement.id),
            metadata={"statement_number": statement.statement_number, "closing_balance": str(statement.closing_balance), "matched_lines": matched_lines},
        )
        return Response({
            "status": "reconciled",
            "statement_number": statement.statement_number,
            "matched_lines": matched_lines,
            "statement_movement": str(statement_movement.quantize(Decimal("0.01"))),
            "book_movement": str(book_movement),
            "closing_balance": str(statement.closing_balance),
            "difference": "0.00",
        })



class BankStatementCsvImportView(APIView):
    permission_classes = [TreasuryManagePermission]

    MAX_UPLOAD_BYTES = 2 * 1024 * 1024
    MAX_ROWS = 5000
    REQUIRED_HEADERS = {"transaction_date", "description", "reference", "amount"}

    @transaction.atomic
    def post(self, request, tenant_id, statement_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        statement = get_object_or_404(
            BankStatement.objects.select_for_update(),
            pk=statement_id, tenant=tenant,
        )
        if statement.status != BankStatement.Status.OPEN:
            raise ValidationError("CSV import is allowed only for open bank statements.")
        uploaded = request.FILES.get("file")
        if uploaded is None:
            raise ValidationError({"file": "Upload a CSV file using the 'file' field."})
        if uploaded.size > self.MAX_UPLOAD_BYTES:
            raise ValidationError({"file": "CSV file must not exceed 2 MB."})
        if not uploaded.name.lower().endswith(".csv"):
            raise ValidationError({"file": "Only .csv files are accepted."})
        try:
            content = uploaded.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError({"file": "CSV must use UTF-8 encoding."})
        try:
            reader = csv.DictReader(io.StringIO(content, newline=""))
            if reader.fieldnames:
                reader.fieldnames = [header.strip().lower() if header else "" for header in reader.fieldnames]
            headers = set(reader.fieldnames or [])
            missing = sorted(self.REQUIRED_HEADERS - headers)
            if missing:
                raise ValidationError({"headers": f"Missing required columns: {', '.join(missing)}."})
            rows = list(reader)
        except csv.Error:
            raise ValidationError({"file": "CSV structure is invalid."})
        if not rows:
            raise ValidationError({"file": "CSV contains no transaction rows."})
        if len(rows) > self.MAX_ROWS:
            raise ValidationError({"file": f"CSV cannot contain more than {self.MAX_ROWS} rows."})

        parsed = []
        errors = []
        seen = set()
        for row_number, row in enumerate(rows, start=2):
            try:
                raw_date = (row.get("transaction_date") or "").strip()
                raw_amount = (row.get("amount") or "").strip()
                transaction_date = date.fromisoformat(raw_date)
                amount = Decimal(raw_amount)
                if not amount.is_finite() or amount == 0:
                    raise ValueError("Amount must be a finite, non-zero number.")
                if amount.as_tuple().exponent < -2:
                    raise ValueError("Amount may have at most two decimal places.")
                amount = amount.quantize(Decimal("0.01"))
                description = (row.get("description") or "").strip()
                reference = (row.get("reference") or "").strip()
                if len(description) > 240 or len(reference) > 120:
                    raise ValueError("Description or reference exceeds the allowed length.")
                if not statement.start_date <= transaction_date <= statement.end_date:
                    raise ValueError("Transaction date is outside the statement period.")
            except (ValueError, InvalidOperation, TypeError):
                errors.append({"row": row_number, "error": "Use YYYY-MM-DD date and a finite non-zero amount with at most 2 decimals; check text lengths and statement dates."})
                continue
            fingerprint = (transaction_date, reference, amount, description if not reference else "")
            if fingerprint in seen:
                errors.append({"row": row_number, "error": "Duplicate transaction row in this CSV."})
                continue
            seen.add(fingerprint)
            existing = BankStatementLine.objects.filter(
                statement__cash_bank_account_id=statement.cash_bank_account_id,
                transaction_date=transaction_date, reference=reference, amount=amount,
            )
            if reference:
                already_imported = existing.exists()
            else:
                already_imported = existing.filter(statement=statement, description=description).exists()
            if already_imported:
                errors.append({"row": row_number, "error": "This transaction already exists for this bank account."})
                continue
            parsed.append(BankStatementLine(
                statement=statement, transaction_date=transaction_date,
                description=description, reference=reference, amount=amount,
            ))

        if errors:
            return Response({
                "status": "rejected",
                "imported": 0,
                "row_errors": errors,
                "message": "No rows were imported. Correct the listed rows and upload the CSV again.",
            }, status=status.HTTP_400_BAD_REQUEST)
        BankStatementLine.objects.bulk_create(parsed)
        return Response({
            "status": "imported",
            "imported": len(parsed),
            "message": "CSV transactions imported successfully.",
        }, status=status.HTTP_201_CREATED)
