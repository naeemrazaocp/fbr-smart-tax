from datetime import date
from decimal import Decimal
from apps.accounting.models import Account, AccountGroup
from apps.treasury.models import CashBankAccount, CustomerReceipt
from apps.sales.tests import SalesApiTests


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

    def test_payables_aging_report_and_invalid_report_date(self):
        invalid = self.client.get(self.treasury_base + "reports/payables-aging/?as_of=not-a-date")
        self.assertEqual(invalid.status_code, 400)
        empty = self.client.get(self.treasury_base + "reports/payables-aging/?as_of=2026-12-14")
        self.assertEqual(empty.status_code, 200, empty.data)
        self.assertEqual(empty.data["summary"]["total"], "0.00")
