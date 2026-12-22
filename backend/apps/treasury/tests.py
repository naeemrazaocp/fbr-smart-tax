from datetime import date
from decimal import Decimal
from django.utils import timezone
from apps.accounting.models import Account, AccountGroup, AccountingPeriod, FiscalYear
from apps.treasury.models import BankStatement, BankStatementLine, CashBankAccount, CustomerReceipt
from apps.sales.tests import SalesApiTests
from apps.purchasing.tests import PurchasingApiTests


class TreasuryApiTests(SalesApiTests):
    def setUp(self):
        super().setUp()
        group = AccountGroup.objects.create(tenant=self.tenant, code="G1000", name="Cash Group", account_type=AccountGroup.AccountType.ASSET)
        self.cash_gl = Account.objects.create(tenant=self.tenant, group=group, code="1000", name="Main Bank", account_type=AccountGroup.AccountType.ASSET, is_cash_account=True)
        cash = self.client.post(self.base.replace("/sales/", "/treasury/") + "cash-bank-accounts/", {
            "code": "BANK-01", "name": "Main Bank", "account": self.cash_gl.id, "account_type": "bank", "bank_name": "Test Bank", "account_number_last4": "1234",
        }, format="json")
        self.assertEqual(cash.status_code, 201, cash.data)
        self.cash_bank_id = cash.data["id"]
        self.treasury_base = self.base.replace("/sales/", "/treasury/")

    def _posted_sales_invoice(self, number="SI-RECEIPT"):
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id, "invoice_number": number,
            "invoice_date": "2026-12-14", "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "1.000", "unit_price": "250.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        posted = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        return created.data["id"]

    def test_customer_receipt_posts_cash_debit_and_receivable_credit(self):
        invoice_id = self._posted_sales_invoice()
        invoice = self.client.get(self.base + f"invoices/").data
        receipt = self.client.post(self.treasury_base + "customer-receipts/", {
            "receipt_number": "CR-001", "customer": self.customer_id, "invoice": invoice_id,
            "cash_bank_account": self.cash_bank_id, "receipt_date": "2026-12-14", "amount": "100.00",
        }, format="json")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        posted = self.client.post(self.treasury_base + f"customer-receipts/{receipt.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        row = CustomerReceipt.objects.get(pk=receipt.data["id"])
        self.assertEqual(row.journal_entry.lines.get(account=self.cash_gl).debit, Decimal("100.00"))
        self.assertEqual(row.journal_entry.lines.get(account=self.accounts["1200"]).credit, Decimal("100.00"))

    def test_customer_receipt_cannot_exceed_invoice_balance(self):
        invoice_id = self._posted_sales_invoice("SI-OVERPAY")
        receipt = self.client.post(self.treasury_base + "customer-receipts/", {
            "receipt_number": "CR-OVER", "customer": self.customer_id, "invoice": invoice_id,
            "cash_bank_account": self.cash_bank_id, "receipt_date": "2026-12-14", "amount": "300.00",
        }, format="json")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        response = self.client.post(self.treasury_base + f"customer-receipts/{receipt.data['id']}/post/")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CustomerReceipt.objects.get(pk=receipt.data["id"]).status, "draft")


    def test_receivables_aging_report_shows_remaining_balance(self):
        invoice_id = self._posted_sales_invoice("SI-AGING")
        receipt = self.client.post(self.treasury_base + "customer-receipts/", {
            "receipt_number": "CR-AGING", "customer": self.customer_id, "invoice": invoice_id,
            "cash_bank_account": self.cash_bank_id, "receipt_date": "2026-12-14", "amount": "100.00",
        }, format="json")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        posted = self.client.post(self.treasury_base + f"customer-receipts/{receipt.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        response = self.client.get(self.treasury_base + "reports/receivables-aging/?as_of=2026-12-14")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["summary"]["total"], "150.00")
        self.assertEqual(response.data["summary"]["current"], "150.00")
        self.assertEqual(response.data["invoices"][0]["outstanding_amount"], "150.00")
        self.assertEqual(response.data["invoices"][0]["bucket"], "current")
    
    def test_customer_withholding_tax_splits_net_cash_and_receivable(self):
        from apps.taxation.models import TaxAccountMapping, TaxCode, TaxRate
        tax_group = AccountGroup.objects.create(tenant=self.tenant, code="GWHTR", name="WHT Receivable Group", account_type=AccountGroup.AccountType.ASSET)
        tax_account = Account.objects.create(tenant=self.tenant, group=tax_group, code="1301", name="WHT Receivable", account_type=AccountGroup.AccountType.ASSET)
        code = TaxCode.objects.create(tenant=self.tenant, code="WHT-CUST", name="Customer Withholding", tax_type=TaxCode.TaxType.WITHHOLDING_RECEIVABLE, applies_to=TaxCode.AppliesTo.SALES)
        TaxRate.objects.create(tax_code=code, rate=Decimal("10.0000"), effective_from=date(2026, 1, 1))
        TaxAccountMapping.objects.create(tax_code=code, account=tax_account)
        invoice_id = self._posted_sales_invoice("SI-WHT-CUSTOMER")
        receipt = self.client.post(self.treasury_base + "customer-receipts/", {
            "receipt_number": "CR-WHT-001", "customer": self.customer_id, "invoice": invoice_id,
            "cash_bank_account": self.cash_bank_id, "receipt_date": "2026-12-14",
            "amount": "100.00", "withholding_tax_code": code.id,
        }, format="json")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        self.assertEqual(receipt.data["withholding_tax_amount"], "10.00")
        posted = self.client.post(self.treasury_base + f"customer-receipts/{receipt.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        row = CustomerReceipt.objects.get(pk=receipt.data["id"])
        self.assertEqual(row.journal_entry.lines.get(account=self.cash_gl).debit, Decimal("90.00"))
        self.assertEqual(row.journal_entry.lines.get(account=tax_account).debit, Decimal("10.00"))
        self.assertEqual(row.journal_entry.lines.get(account=self.accounts["1200"]).credit, Decimal("100.00"))
        aging = self.client.get(self.treasury_base + "reports/receivables-aging/?as_of=2026-12-14")
        self.assertEqual(aging.status_code, 200, aging.data)
        self.assertEqual(aging.data["invoices"][0]["paid_amount"], "100.00")
        self.assertEqual(aging.data["invoices"][0]["outstanding_amount"], "150.00")



    def test_bank_reconciliation_dashboard_returns_line_counts_and_balances(self):
        statement = BankStatement.objects.create(
            tenant=self.tenant, cash_bank_account_id=self.cash_bank_id,
            statement_number="DASH-001", start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31), opening_balance=Decimal("100.00"),
            closing_balance=Decimal("100.00"), book_opening_balance=Decimal("100.00"),
            created_by=self.user,
        )
        BankStatementLine.objects.create(
            statement=statement, transaction_date=date(2026, 12, 10),
            description="Unmatched deposit", reference="DASH-REF", amount=Decimal("25.00"),
        )
        response = self.client.get(self.treasury_base + "bank-statements/dashboard/")
        self.assertEqual(response.status_code, 200, response.data)
        row = response.data[0]
        self.assertEqual(row["total_lines"], 1)
        self.assertEqual(row["matched_lines"], 0)
        self.assertEqual(row["unmatched_lines"], 1)
        self.assertEqual(row["statement_movement"], "25.00")
        self.assertEqual(row["expected_bank_closing_balance"], "125.00")

    def test_bank_line_suggestions_return_exact_amount_posted_bank_entries_only(self):
        from apps.accounting.models import JournalEntry, JournalLine
        statement = BankStatement.objects.create(
            tenant=self.tenant, cash_bank_account_id=self.cash_bank_id,
            statement_number="SUG-001", start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31), opening_balance=Decimal("100.00"),
            closing_balance=Decimal("150.00"), book_opening_balance=Decimal("100.00"),
            created_by=self.user,
        )
        line = BankStatementLine.objects.create(
            statement=statement, transaction_date=date(2026, 12, 10),
            description="Customer deposit", reference="REF-SUG", amount=Decimal("50.00"),
        )
        invoice_id = self._posted_sales_invoice("SI-SUGGEST")
        journal = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=FiscalYear.objects.get(tenant=self.tenant), period=AccountingPeriod.objects.get(fiscal_year__tenant=self.tenant),
            entry_number="BANK-SUG-001", entry_date=date(2026, 12, 10),
            narration="Suggested bank deposit", status=JournalEntry.Status.POSTED,
            created_by=self.user, posted_at=timezone.now(), entry_kind="normal",
        )
        candidate = JournalLine.objects.create(
            entry=journal, account=self.cash_gl, debit=Decimal("50.00"),
            credit=Decimal("0.00"), description="REF-SUG customer deposit",
        )
        response = self.client.get(
            self.treasury_base + f"bank-statements/{statement.id}/lines/{line.id}/suggestions/"
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([item["journal_line"] for item in response.data["suggestions"]], [candidate.id])
        self.assertTrue(response.data["suggestions"][0]["reference_match"])

    def test_bank_statement_csv_import_and_duplicate_detection(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        statement = BankStatement.objects.create(
            tenant=self.tenant, cash_bank_account_id=self.cash_bank_id,
            statement_number="CSV-001", start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31), opening_balance=Decimal("100.00"),
            closing_balance=Decimal("150.00"), book_opening_balance=Decimal("100.00"),
            created_by=self.user,
        )
        url = self.treasury_base + f"bank-statements/{statement.id}/import-csv/"
        payload = b"transaction_date,description,reference,amount\n2026-12-10,Customer deposit,REF-1,50.00\n"
        response = self.client.post(url, {"file": SimpleUploadedFile("statement.csv", payload, content_type="text/csv")}, format="multipart")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["imported"], 1)
        duplicate = self.client.post(url, {"file": SimpleUploadedFile("again.csv", payload, content_type="text/csv")}, format="multipart")
        self.assertEqual(duplicate.status_code, 400)
        self.assertEqual(duplicate.data["imported"], 0)
        self.assertEqual(statement.lines.count(), 1)

    def test_bank_statement_csv_import_rejects_invalid_file_without_partial_rows(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        statement = BankStatement.objects.create(
            tenant=self.tenant, cash_bank_account_id=self.cash_bank_id,
            statement_number="CSV-002", start_date=date(2026, 12, 1),
            end_date=date(2026, 12, 31), opening_balance=Decimal("100.00"),
            closing_balance=Decimal("150.00"), book_opening_balance=Decimal("100.00"),
            created_by=self.user,
        )
        payload = b"transaction_date,description,reference,amount\n2026-12-10,Valid row,REF-1,50.00\n2027-01-01,Outside period,REF-2,10.00\n"
        response = self.client.post(
            self.treasury_base + f"bank-statements/{statement.id}/import-csv/",
            {"file": SimpleUploadedFile("statement.csv", payload, content_type="text/csv")},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["imported"], 0)
        self.assertEqual(statement.lines.count(), 0)


class SupplierWithholdingTaxTests(PurchasingApiTests):
    def setUp(self):
        super().setUp()
        from apps.treasury.models import CashBankAccount
        from apps.accounting.models import AccountGroup
        from apps.accounting.models import Account
        group = AccountGroup.objects.create(tenant=self.tenant, code="GBANKW", name="Bank Group", account_type=AccountGroup.AccountType.ASSET)
        self.bank_gl = Account.objects.create(tenant=self.tenant, group=group, code="1001", name="Settlement Bank", account_type=AccountGroup.AccountType.ASSET, is_cash_account=True)
        self.bank = CashBankAccount.objects.create(tenant=self.tenant, code="BANK-WHT", name="Settlement Bank", account=self.bank_gl, account_type="bank")
        self.treasury_base = f"/api/v1/tenants/{self.tenant.id}/treasury/"

    def test_supplier_withholding_tax_splits_net_bank_payment_and_liability(self):
        from apps.taxation.models import TaxAccountMapping, TaxCode, TaxRate
        from apps.treasury.models import SupplierPayment
        tax_group = AccountGroup.objects.create(tenant=self.tenant, code="GWHTP", name="WHT Payable Group", account_type=AccountGroup.AccountType.LIABILITY)
        tax_account = Account.objects.create(tenant=self.tenant, group=tax_group, code="2202", name="WHT Payable", account_type=AccountGroup.AccountType.LIABILITY)
        code = TaxCode.objects.create(tenant=self.tenant, code="WHT-SUP", name="Supplier Withholding", tax_type=TaxCode.TaxType.WITHHOLDING_PAYABLE, applies_to=TaxCode.AppliesTo.PURCHASES)
        TaxRate.objects.create(tax_code=code, rate=Decimal("10.0000"), effective_from=date(2026, 1, 1))
        TaxAccountMapping.objects.create(tax_code=code, account=tax_account)
        invoice = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-WHT-001", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "10.0000"}],
        }, format="json")
        self.assertEqual(invoice.status_code, 201, invoice.data)
        self.assertEqual(self.client.post(self.base + f"invoices/{invoice.data['id']}/post/").status_code, 200)
        payment = self.client.post(self.treasury_base + "supplier-payments/", {
            "payment_number": "PAY-WHT-001", "supplier": self.supplier_id, "invoice": invoice.data["id"],
            "cash_bank_account": self.bank.id, "payment_date": "2026-12-14",
            "amount": "50.00", "withholding_tax_code": code.id,
        }, format="json")
        self.assertEqual(payment.status_code, 201, payment.data)
        self.assertEqual(payment.data["withholding_tax_amount"], "5.00")
        posted = self.client.post(self.treasury_base + f"supplier-payments/{payment.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        row = SupplierPayment.objects.get(pk=payment.data["id"])
        self.assertEqual(row.journal_entry.lines.get(account=self.accounts["2101"]).debit, Decimal("50.00"))
        self.assertEqual(row.journal_entry.lines.get(account=self.bank_gl).credit, Decimal("45.00"))
        self.assertEqual(row.journal_entry.lines.get(account=tax_account).credit, Decimal("5.00"))




    def test_payables_aging_report_and_invalid_report_date(self):
        invalid = self.client.get(self.treasury_base + "reports/payables-aging/?as_of=not-a-date")
        self.assertEqual(invalid.status_code, 400)
        empty = self.client.get(self.treasury_base + "reports/payables-aging/?as_of=2026-12-14")
        self.assertEqual(empty.status_code, 200, empty.data)
        self.assertEqual(empty.data["summary"]["total"], "0.00")

def test_staff_and_viewer_can_read_but_cannot_create_treasury_records(self):
        from django.contrib.auth import get_user_model
        from apps.tenants.models import Membership

        user_model = get_user_model()
        for role, username in [
            (Membership.Role.STAFF, "treasury-auth-staff"),
            (Membership.Role.VIEWER, "treasury-auth-viewer"),
        ]:
            user = user_model.objects.create_user(
                username=username, email=f"{username}@example.com", password="Strong-pass-123"
            )
            Membership.objects.create(tenant=self.tenant, user=user, role=role)
            self.client.force_authenticate(user)

            read_response = self.client.get(self.treasury_base + "cash-bank-accounts/")
            self.assertEqual(read_response.status_code, 200, read_response.data)

            write_response = self.client.post(self.treasury_base + "cash-bank-accounts/", {
                "code": f"{username}-BANK", "name": "Unauthorized Bank",
                "account": self.cash_gl.id, "account_type": "bank",
                "bank_name": "Test Bank", "account_number_last4": "9876",
            }, format="json")
            self.assertEqual(write_response.status_code, 403, write_response.data)

        self.client.force_authenticate(self.user)
