from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountGroup, AccountingPeriod, FiscalYear
from apps.inventory.models import InventoryAccountMapping, Product, StockMovement, StockMovementLine, Warehouse
from apps.tenants.models import Membership, Tenant
from .models import SalesInvoice, Customer


User = get_user_model()


class SalesApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="sales-owner", email="sales-owner@example.com", password="Strong-pass-123"
        )
        self.tenant = Tenant.objects.create(name="Sales Business", slug="sales-business")
        Membership.objects.create(tenant=self.tenant, user=self.user, role=Membership.Role.OWNER)
        self.warehouse = Warehouse.objects.create(tenant=self.tenant, code="MAIN", name="Main Warehouse")
        self.product = Product.objects.create(tenant=self.tenant, sku="SALE-001", name="Sale Item")
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/v1/tenants/{self.tenant.id}/sales/"
        self.inventory_base = f"/api/v1/tenants/{self.tenant.id}/inventory/"

        self.accounts = {}
        specs = [
            ("1100", "Inventory Asset", AccountGroup.AccountType.ASSET),
            ("1200", "Customer Receivable", AccountGroup.AccountType.ASSET),
            ("2100", "Goods Received Clearing", AccountGroup.AccountType.LIABILITY),
            ("5100", "Cost of Goods Sold", AccountGroup.AccountType.EXPENSE),
            ("4100", "Adjustment Gain", AccountGroup.AccountType.INCOME),
            ("5200", "Adjustment Loss", AccountGroup.AccountType.EXPENSE),
            ("4000", "Sales Revenue", AccountGroup.AccountType.INCOME),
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
        )
        year = FiscalYear.objects.create(
            tenant=self.tenant, name="FY 2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31)
        )
        AccountingPeriod.objects.create(
            fiscal_year=year, name="December 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31)
        )
        receipt = self.client.post(self.inventory_base + "movements/", {
            "warehouse": self.warehouse.id, "movement_type": "receipt", "reference": "OPENING-GRN",
            "movement_date": "2026-12-14", "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "100.0000"}],
        }, format="json")
        self.assertEqual(receipt.status_code, 201, receipt.data)
        self.client.post(self.inventory_base + f"movements/{receipt.data['id']}/post/")
        customer = self.client.post(self.base + "customers/", {
            "code": "CUS-001", "name": "Test Customer", "receivable_account": self.accounts["1200"].id,
        }, format="json")
        self.assertEqual(customer.status_code, 201, customer.data)
        self.customer_id = customer.data["id"]

    def test_sales_invoice_post_deducts_stock_and_posts_receivable_revenue_and_cogs(self):
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-001", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "2.000", "unit_price": "250.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["subtotal"], "500.00")
        posted = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        self.assertEqual(invoice.status, SalesInvoice.Status.POSTED)
        self.assertEqual(invoice.stock_movement.movement_type, StockMovement.MovementType.ISSUE)
        cogs_journal = invoice.stock_movement.journal_entry
        self.assertEqual(cogs_journal.lines.get(account=self.accounts["5100"]).debit, Decimal("200.00"))
        self.assertEqual(cogs_journal.lines.get(account=self.accounts["1100"]).credit, Decimal("200.00"))
        revenue_journal = invoice.journal_entry
        self.assertEqual(revenue_journal.lines.get(account=self.accounts["1200"]).debit, Decimal("500.00"))
        self.assertEqual(revenue_journal.lines.get(account=self.accounts["4000"]).credit, Decimal("500.00"))
        stock = self.client.get(self.inventory_base + "stock-on-hand/")
        self.assertEqual(stock.data["results"][0]["quantity_on_hand"], "8.000")

    def test_sales_posting_rejects_insufficient_stock_without_partial_records(self):
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-002", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "20.000", "unit_price": "10.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        response = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(response.status_code, 400)
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        self.assertEqual(invoice.status, SalesInvoice.Status.DRAFT)
        self.assertFalse(StockMovement.objects.filter(tenant=self.tenant, reference=f"SALE-{invoice.id}").exists())



    def test_sales_posting_requires_inventory_mapping_for_cogs(self):
        InventoryAccountMapping.objects.filter(tenant=self.tenant).delete()
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-NO-MAP", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "2.000", "unit_price": "250.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        response = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(response.status_code, 400, response.data)
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        self.assertEqual(invoice.status, SalesInvoice.Status.DRAFT)
        self.assertFalse(StockMovement.objects.filter(tenant=self.tenant, reference=f"SALE-{invoice.id}").exists())

    def test_sales_tax_is_snapshotted_and_posted_to_output_tax_account(self):
        from apps.taxation.models import TaxAccountMapping, TaxCode, TaxRate
        tax_group = AccountGroup.objects.create(tenant=self.tenant, code="GTAX", name="Tax Liabilities", account_type=AccountGroup.AccountType.LIABILITY)
        tax_account = Account.objects.create(tenant=self.tenant, group=tax_group, code="2200", name="Output Tax Payable", account_type=AccountGroup.AccountType.LIABILITY)
        code = TaxCode.objects.create(tenant=self.tenant, code="GST-OUT", name="Output GST", tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES)
        TaxRate.objects.create(tax_code=code, rate=Decimal("18.0000"), effective_from=date(2026, 1, 1))
        TaxAccountMapping.objects.create(tax_code=code, account=tax_account)
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-TAX-001", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "2.000", "unit_price": "250.0000", "tax_code": code.id}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["subtotal"], "500.00")
        self.assertEqual(created.data["tax_total"], "90.00")
        posted = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        self.assertEqual(invoice.journal_entry.lines.get(account=self.accounts["1200"]).debit, Decimal("590.00"))
        self.assertEqual(invoice.journal_entry.lines.get(account=self.accounts["4000"]).credit, Decimal("500.00"))
        self.assertEqual(invoice.journal_entry.lines.get(account=tax_account).credit, Decimal("90.00"))


class SalesEndpointAuthorizationTests(TestCase):
    def setUp(self):
        self.tenant = Tenant.objects.create(name="Sales Access Co", slug="sales-access-co")
        self.owner = User.objects.create_user(username="sales-access-owner", email="sales-access-owner@example.test")
        self.staff = User.objects.create_user(username="sales-access-staff", email="sales-access-staff@example.test")
        self.viewer = User.objects.create_user(username="sales-access-viewer", email="sales-access-viewer@example.test")
        self.outsider = User.objects.create_user(username="sales-access-outsider", email="sales-access-outsider@example.test")
        Membership.objects.create(tenant=self.tenant, user=self.owner, role=Membership.Role.OWNER)
        Membership.objects.create(tenant=self.tenant, user=self.staff, role=Membership.Role.STAFF)
        Membership.objects.create(tenant=self.tenant, user=self.viewer, role=Membership.Role.VIEWER)
        self.url = f"/api/v1/tenants/{self.tenant.id}/sales/invoices/"

    def test_staff_can_read_sales_but_cannot_create_invoice(self):
        client = APIClient()
        client.force_authenticate(self.staff)
        read_response = client.get(self.url)
        self.assertEqual(read_response.status_code, 200, read_response.data)
        write_response = client.post(self.url, {}, format="json")
        self.assertEqual(write_response.status_code, 403, write_response.data)

    def test_viewer_can_read_sales_but_cannot_create_invoice(self):
        client = APIClient()
        client.force_authenticate(self.viewer)
        read_response = client.get(self.url)
        self.assertEqual(read_response.status_code, 200, read_response.data)
        write_response = client.post(self.url, {}, format="json")
        self.assertEqual(write_response.status_code, 403, write_response.data)

    def test_user_without_membership_cannot_read_or_create_sales_invoice(self):
        client = APIClient()
        client.force_authenticate(self.outsider)
        read_response = client.get(self.url)
        self.assertEqual(read_response.status_code, 403, read_response.data)
        write_response = client.post(self.url, {}, format="json")
        self.assertEqual(write_response.status_code, 403, write_response.data)
