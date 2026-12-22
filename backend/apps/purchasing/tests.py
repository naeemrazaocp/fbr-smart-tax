from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountGroup, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from apps.inventory.models import InventoryAccountMapping, Product, Warehouse
from apps.tenants.models import Membership, Tenant
from .models import PurchaseInvoice, Supplier


User = get_user_model()


class PurchasingApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="purchase-owner", email="purchase-owner@example.com", password="Strong-pass-123"
        )
        self.tenant = Tenant.objects.create(name="Purchase Business", slug="purchase-business")
        Membership.objects.create(tenant=self.tenant, user=self.user, role=Membership.Role.OWNER)
        self.warehouse = Warehouse.objects.create(tenant=self.tenant, code="MAIN", name="Main Warehouse")
        self.product = Product.objects.create(tenant=self.tenant, sku="P-001", name="Purchase Item")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/v1/tenants/{self.tenant.id}/purchasing/"

        self.accounts = {}
        specs = [
            ("1100", "Inventory Asset", AccountGroup.AccountType.ASSET),
            ("2100", "Goods Received Clearing", AccountGroup.AccountType.LIABILITY),
            ("2101", "Supplier Payable", AccountGroup.AccountType.LIABILITY),
            ("5100", "Cost of Goods Sold", AccountGroup.AccountType.EXPENSE),
            ("4100", "Adjustment Gain", AccountGroup.AccountType.INCOME),
            ("5200", "Adjustment Loss", AccountGroup.AccountType.EXPENSE),
            ("5300", "Purchase Price Variance", AccountGroup.AccountType.EXPENSE),
        ]
        for code, name, kind in specs:
            group = AccountGroup.objects.create(
                tenant=self.tenant, code=f"G{code}", name=f"{name} Group", account_type=kind
            )
            self.accounts[code] = Account.objects.create(
                tenant=self.tenant, group=group, code=code, name=name, account_type=kind
            )
        InventoryAccountMapping.objects.create(
            tenant=self.tenant,
            inventory_asset_account=self.accounts["1100"],
            goods_received_clearing_account=self.accounts["2100"],
            cost_of_goods_sold_account=self.accounts["5100"],
            adjustment_gain_account=self.accounts["4100"],
            adjustment_loss_account=self.accounts["5200"],
            purchase_price_variance_account=self.accounts["5300"],
        )
        year = FiscalYear.objects.create(
            tenant=self.tenant, name="FY 2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        AccountingPeriod.objects.create(
            fiscal_year=year, name="December 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)
        )
        supplier_response = self.client.post(self.base + "suppliers/", {
            "code": "SUP-001", "name": "Test Supplier", "payable_account": self.accounts["2101"].id,
        }, format="json")
        self.assertEqual(supplier_response.status_code, 201, supplier_response.data)
        self.supplier_id = supplier_response.data["id"]

    def test_purchase_invoice_post_receives_stock_and_recognizes_supplier_payable(self):
        response = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id,
            "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-INV-001",
            "invoice_date": "2026-12-14",
            "due_date": "2027-01-13",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "12.5000"}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        invoice_id = response.data["id"]
        self.assertEqual(response.data["subtotal"], "125.00")

        posted = self.client.post(self.base + f"invoices/{invoice_id}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = PurchaseInvoice.objects.get(pk=invoice_id)
        self.assertEqual(invoice.status, PurchaseInvoice.Status.POSTED)
        self.assertIsNotNone(invoice.stock_movement_id)
        self.assertIsNotNone(invoice.journal_entry_id)

        inventory_journal = invoice.stock_movement.journal_entry
        self.assertEqual(inventory_journal.lines.get(account=self.accounts["1100"]).debit, Decimal("125.00"))
        self.assertEqual(inventory_journal.lines.get(account=self.accounts["2100"]).credit, Decimal("125.00"))
        payable_journal = invoice.journal_entry
        self.assertEqual(payable_journal.lines.get(account=self.accounts["2100"]).debit, Decimal("125.00"))
        self.assertEqual(payable_journal.lines.get(account=self.accounts["2101"]).credit, Decimal("125.00"))

        stock = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/inventory/stock-on-hand/"
        )
        self.assertEqual(stock.status_code, 200)
        self.assertEqual(stock.data["results"][0]["quantity_on_hand"], "10.000")

    def test_posted_purchase_invoice_cannot_be_posted_twice(self):
        response = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id,
            "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-INV-002",
            "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "1.000", "unit_cost": "5.0000"}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        invoice_id = response.data["id"]
        first = self.client.post(self.base + f"invoices/{invoice_id}/post/")
        self.assertEqual(first.status_code, 200, first.data)
        second = self.client.post(self.base + f"invoices/{invoice_id}/post/")
        self.assertEqual(second.status_code, 400)
        self.assertEqual(JournalEntry.objects.filter(tenant=self.tenant, entry_number=f"PUR-{invoice_id}").count(), 1)


    def test_purchase_input_tax_is_excluded_from_inventory_cost_and_posted_to_asset(self):
        from apps.taxation.models import TaxAccountMapping, TaxCode, TaxRate
        tax_group = AccountGroup.objects.create(tenant=self.tenant, code="GTAXA", name="Input Tax Assets", account_type=AccountGroup.AccountType.ASSET)
        tax_account = Account.objects.create(tenant=self.tenant, group=tax_group, code="1300", name="Input Tax Receivable", account_type=AccountGroup.AccountType.ASSET)
        code = TaxCode.objects.create(tenant=self.tenant, code="GST-IN", name="Input GST", tax_type=TaxCode.TaxType.INPUT, applies_to=TaxCode.AppliesTo.PURCHASES)
        TaxRate.objects.create(tax_code=code, rate=Decimal("18.0000"), effective_from=date(2026, 1, 1))
        TaxAccountMapping.objects.create(tax_code=code, account=tax_account)
        response = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-TAX-001", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "100.0000", "tax_code": code.id}],
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["subtotal"], "1000.00")
        self.assertEqual(response.data["tax_total"], "180.00")
        posted = self.client.post(self.base + f"invoices/{response.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = PurchaseInvoice.objects.get(pk=response.data["id"])
        self.assertEqual(invoice.stock_movement.journal_entry.lines.get(account=self.accounts["1100"]).debit, Decimal("1000.00"))
        self.assertEqual(invoice.journal_entry.lines.get(account=self.accounts["2101"]).credit, Decimal("1180.00"))
        self.assertEqual(invoice.journal_entry.lines.get(account=tax_account).debit, Decimal("180.00"))

def test_staff_and_viewer_can_read_but_cannot_manage_or_post_purchases(self):
        from apps.tenants.models import Membership

        invoice_response = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id,
            "warehouse": self.warehouse.id,
            "supplier_invoice_number": "AUTH-INV-001",
            "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "1.000", "unit_cost": "10.0000"}],
        }, format="json")
        self.assertEqual(invoice_response.status_code, 201, invoice_response.data)
        invoice_id = invoice_response.data["id"]

        for role, username in [
            (Membership.Role.STAFF, "purchase-auth-staff"),
            (Membership.Role.VIEWER, "purchase-auth-viewer"),
        ]:
            user = User.objects.create_user(
                username=username, email=f"{username}@example.com", password="Strong-pass-123"
            )
            Membership.objects.create(tenant=self.tenant, user=user, role=role)
            self.client.force_authenticate(user)

            suppliers = self.client.get(self.base + "suppliers/")
            self.assertEqual(suppliers.status_code, 200, suppliers.data)
            invoices = self.client.get(self.base + "invoices/")
            self.assertEqual(invoices.status_code, 200, invoices.data)

            create_supplier = self.client.post(self.base + "suppliers/", {
                "code": f"{username}-SUP", "name": "Unauthorized Supplier",
                "payable_account": self.accounts["2101"].id,
            }, format="json")
            self.assertEqual(create_supplier.status_code, 403, create_supplier.data)

            create_invoice = self.client.post(self.base + "invoices/", {
                "supplier": self.supplier_id, "warehouse": self.warehouse.id,
                "supplier_invoice_number": f"{username}-INV", "invoice_date": "2026-12-14",
                "lines": [{"product": self.product.id, "quantity": "1.000", "unit_cost": "10.0000"}],
            }, format="json")
            self.assertEqual(create_invoice.status_code, 403, create_invoice.data)

            post_invoice = self.client.post(self.base + f"invoices/{invoice_id}/post/")
            self.assertEqual(post_invoice.status_code, 403, post_invoice.data)

        self.client.force_authenticate(self.user)
