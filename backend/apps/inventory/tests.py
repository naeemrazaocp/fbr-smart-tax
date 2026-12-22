from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounting.models import Account, AccountGroup, AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from apps.tenants.models import Membership, Tenant
from .models import Product, StockMovement, Warehouse


User = get_user_model()


class InventoryApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="inventory-owner",
            email="inventory-owner@example.com",
            password="Strong-pass-123",
        )
        self.tenant = Tenant.objects.create(name="Inventory Business", slug="inventory-business")
        Membership.objects.create(tenant=self.tenant, user=self.user, role=Membership.Role.OWNER)
        self.other_tenant = Tenant.objects.create(name="Other Business", slug="other-inventory-business")
        self.other_user = User.objects.create_user(
            username="other-inventory-owner",
            email="other-inventory-owner@example.com",
            password="Strong-pass-123",
        )
        Membership.objects.create(tenant=self.other_tenant, user=self.other_user, role=Membership.Role.OWNER)
        self.warehouse = Warehouse.objects.create(tenant=self.tenant, code="MAIN", name="Main Warehouse")
        self.product = Product.objects.create(
            tenant=self.tenant, sku="ITEM-001", name="Test Item", unit="pcs", reorder_level=Decimal("5.000")
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.base = f"/api/v1/tenants/{self.tenant.id}/inventory/"

    def create_movement(self, reference, movement_type, quantity, product=None, unit_cost="12.5000"):
        return self.client.post(
            self.base + "movements/",
            {
                "warehouse": self.warehouse.id,
                "movement_type": movement_type,
                "reference": reference,
                "movement_date": "2026-12-14",
                "notes": "Automated inventory test",
                "lines": [{
                    "product": (product or self.product).id,
                    "quantity": str(quantity),
                    "unit_cost": str(unit_cost),
                }],
            },
            format="json",
        )

    def post_movement(self, response):
        self.assertEqual(response.status_code, 201, response.data)
        result = self.client.post(self.base + f"movements/{response.data['id']}/post/")
        self.assertEqual(result.status_code, 200, result.data)
        return result

    def test_receipt_post_updates_stock_on_hand_and_valuation(self):
        receipt = self.post_movement(self.create_movement(
            "GRN-001", StockMovement.MovementType.RECEIPT, "12.000", unit_cost="10.0000"
        ))
        self.assertEqual(receipt.data["status"], StockMovement.Status.POSTED)
        stock = self.client.get(self.base + "stock-on-hand/")
        self.assertEqual(stock.status_code, 200)
        row = stock.data["results"][0]
        self.assertEqual(row["quantity_on_hand"], "12.000")
        self.assertEqual(row["average_unit_cost"], "10.0000")
        self.assertEqual(row["inventory_value"], "120.00")
        self.assertFalse(row["is_below_reorder_level"])

    def test_moving_weighted_average_updates_after_receipt_and_outgoing_issue(self):
        self.post_movement(self.create_movement(
            "GRN-AVG-1", StockMovement.MovementType.RECEIPT, "10.000", unit_cost="10.0000"
        ))
        self.post_movement(self.create_movement(
            "GRN-AVG-2", StockMovement.MovementType.RECEIPT, "10.000", unit_cost="20.0000"
        ))
        issue = self.post_movement(self.create_movement(
            "ISS-AVG-1", StockMovement.MovementType.ISSUE, "5.000", unit_cost="0.0000"
        ))
        self.assertEqual(issue.data["lines"][0]["unit_cost"], "15.0000")
        stock = self.client.get(self.base + "stock-on-hand/")
        row = stock.data["results"][0]
        self.assertEqual(row["quantity_on_hand"], "15.000")
        self.assertEqual(row["average_unit_cost"], "15.0000")
        self.assertEqual(row["inventory_value"], "225.00")

    def test_adjustment_out_uses_weighted_average_cost(self):
        self.post_movement(self.create_movement(
            "GRN-ADJ", StockMovement.MovementType.RECEIPT, "4.000", unit_cost="8.2500"
        ))
        adjustment = self.post_movement(self.create_movement(
            "ADJ-OUT", StockMovement.MovementType.ADJUSTMENT_OUT, "1.000", unit_cost="0.0000"
        ))
        self.assertEqual(adjustment.data["lines"][0]["unit_cost"], "8.2500")
        stock = self.client.get(self.base + "stock-on-hand/")
        self.assertEqual(stock.data["results"][0]["inventory_value"], "24.75")

    def test_issue_cannot_reduce_stock_below_zero(self):
        response = self.create_movement("ISS-001", StockMovement.MovementType.ISSUE, "1.000")
        self.assertEqual(response.status_code, 201, response.data)
        movement_id = response.data["id"]
        posted = self.client.post(self.base + f"movements/{movement_id}/post/")
        self.assertEqual(posted.status_code, 400)
        movement = StockMovement.objects.get(pk=movement_id)
        self.assertEqual(movement.status, StockMovement.Status.DRAFT)

    def test_issue_after_receipt_reduces_stock(self):
        self.post_movement(self.create_movement("GRN-002", StockMovement.MovementType.RECEIPT, "10.000"))
        self.post_movement(self.create_movement("ISS-002", StockMovement.MovementType.ISSUE, "3.000"))
        stock = self.client.get(self.base + "stock-on-hand/")
        self.assertEqual(stock.data["results"][0]["quantity_on_hand"], "7.000")

    def test_cross_tenant_product_is_rejected(self):
        other_product = Product.objects.create(
            tenant=self.other_tenant, sku="OTHER-001", name="Other Item"
        )
        response = self.create_movement("GRN-CROSS", StockMovement.MovementType.RECEIPT, "1.000", other_product)
        self.assertEqual(response.status_code, 400)

    def test_user_without_active_membership_cannot_read_inventory(self):
        self.client.force_authenticate(self.other_user)
        response = self.client.get(self.base + "products/")
        self.assertEqual(response.status_code, 403)

    def test_staff_can_record_stock_but_cannot_change_product_master_data(self):
        staff = User.objects.create_user(
            username="inventory-staff",
            email="inventory-staff@example.com",
            password="Strong-pass-123",
        )
        Membership.objects.create(tenant=self.tenant, user=staff, role=Membership.Role.STAFF)
        self.client.force_authenticate(staff)
        product_response = self.client.post(
            self.base + "products/",
            {"sku": "ITEM-002", "name": "Second Item", "unit": "pcs"},
            format="json",
        )
        self.assertEqual(product_response.status_code, 403)
        movement_response = self.create_movement(
            "GRN-STAFF", StockMovement.MovementType.RECEIPT, "2.000"
        )
        self.assertEqual(movement_response.status_code, 201, movement_response.data)
        post_response = self.client.post(
            self.base + f"movements/{movement_response.data['id']}/post/"
        )
        self.assertEqual(post_response.status_code, 403, post_response.data)
        self.assertEqual(
            StockMovement.objects.get(pk=movement_response.data["id"]).status,
            StockMovement.Status.DRAFT,
        )

    def test_configured_inventory_movements_create_linked_accounting_journals(self):
        account_specs = [
            ("1100", "Inventory Asset", AccountGroup.AccountType.ASSET),
            ("2100", "Goods Received Clearing", AccountGroup.AccountType.LIABILITY),
            ("5100", "Cost of Goods Sold", AccountGroup.AccountType.EXPENSE),
            ("4100", "Inventory Adjustment Gain", AccountGroup.AccountType.INCOME),
            ("5200", "Inventory Adjustment Loss", AccountGroup.AccountType.EXPENSE),
        ]
        accounts = {}
        for code, name, account_type in account_specs:
            group = AccountGroup.objects.create(
                tenant=self.tenant, code=f"G{code}", name=f"{name} Group", account_type=account_type
            )
            accounts[code] = Account.objects.create(
                tenant=self.tenant, group=group, code=code, name=name, account_type=account_type
            )

        FiscalYear.objects.create(
            tenant=self.tenant, name="FY 2026",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        year = FiscalYear.objects.get(tenant=self.tenant, name="FY 2026")
        AccountingPeriod.objects.create(
            fiscal_year=year, name="December 2026",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
        )
        mapping_response = self.client.post(
            self.base + "account-mapping/",
            {
                "inventory_asset_account": accounts["1100"].id,
                "goods_received_clearing_account": accounts["2100"].id,
                "cost_of_goods_sold_account": accounts["5100"].id,
                "adjustment_gain_account": accounts["4100"].id,
                "adjustment_loss_account": accounts["5200"].id,
            },
            format="json",
        )
        self.assertEqual(mapping_response.status_code, 201, mapping_response.data)

        receipt = self.create_movement(
            "GRN-GL-001", StockMovement.MovementType.RECEIPT, "10.000", unit_cost="10.0000"
        )
        self.assertEqual(receipt.status_code, 201, receipt.data)
        receipt_posted = self.client.post(self.base + f"movements/{receipt.data['id']}/post/")
        self.assertEqual(receipt_posted.status_code, 200, receipt_posted.data)
        receipt_journal = JournalEntry.objects.get(pk=receipt_posted.data["journal_entry"])
        self.assertEqual(receipt_journal.status, JournalEntry.Status.POSTED)
        self.assertEqual(receipt_journal.lines.get(account=accounts["1100"]).debit, Decimal("100.00"))
        self.assertEqual(receipt_journal.lines.get(account=accounts["2100"]).credit, Decimal("100.00"))

        issue = self.create_movement(
            "ISS-GL-001", StockMovement.MovementType.ISSUE, "4.000", unit_cost="0.0000"
        )
        self.assertEqual(issue.status_code, 201, issue.data)
        issue_posted = self.client.post(self.base + f"movements/{issue.data['id']}/post/")
        self.assertEqual(issue_posted.status_code, 200, issue_posted.data)
        issue_journal = JournalEntry.objects.get(pk=issue_posted.data["journal_entry"])
        self.assertEqual(issue_journal.lines.get(account=accounts["5100"]).debit, Decimal("40.00"))
        self.assertEqual(issue_journal.lines.get(account=accounts["1100"]).credit, Decimal("40.00"))
        self.assertEqual(
            AccountingAuditEvent.objects.filter(action="inventory_movement_journal_posted").count(), 2
        )
        stock_movement = StockMovement.objects.get(pk=issue.data["id"])
        self.assertEqual(stock_movement.journal_entry_id, issue_journal.id)

        inward = self.create_movement(
            "ADJ-IN-GL", StockMovement.MovementType.ADJUSTMENT_IN, "2.000", unit_cost="8.0000"
        )
        self.assertEqual(inward.status_code, 201, inward.data)
        inward_posted = self.client.post(self.base + f"movements/{inward.data['id']}/post/")
        self.assertEqual(inward_posted.status_code, 200, inward_posted.data)
        inward_journal = JournalEntry.objects.get(pk=inward_posted.data["journal_entry"])
        self.assertEqual(inward_journal.lines.get(account=accounts["1100"]).debit, Decimal("16.00"))
        self.assertEqual(inward_journal.lines.get(account=accounts["4100"]).credit, Decimal("16.00"))

        outward = self.create_movement(
            "ADJ-OUT-GL", StockMovement.MovementType.ADJUSTMENT_OUT, "1.000", unit_cost="0.0000"
        )
        self.assertEqual(outward.status_code, 201, outward.data)
        outward_posted = self.client.post(self.base + f"movements/{outward.data['id']}/post/")
        self.assertEqual(outward_posted.status_code, 200, outward_posted.data)
        outward_journal = JournalEntry.objects.get(pk=outward_posted.data["journal_entry"])
        self.assertEqual(outward_journal.lines.get(account=accounts["5200"]).debit, Decimal("9.50"))
        self.assertEqual(outward_journal.lines.get(account=accounts["1100"]).credit, Decimal("9.50"))
        self.assertEqual(
            AccountingAuditEvent.objects.filter(action="inventory_movement_journal_posted").count(), 4
        )

    def test_inventory_account_mapping_rejects_cross_tenant_accounts(self):
        other_group = AccountGroup.objects.create(
            tenant=self.other_tenant, code="OA", name="Other Assets", account_type=AccountGroup.AccountType.ASSET
        )
        other_asset = Account.objects.create(
            tenant=self.other_tenant, group=other_group, code="OA1", name="Other Inventory",
            account_type=AccountGroup.AccountType.ASSET,
        )
        response = self.client.post(
            self.base + "account-mapping/",
            {
                "inventory_asset_account": other_asset.id,
                "goods_received_clearing_account": 1,
                "cost_of_goods_sold_account": 1,
                "adjustment_gain_account": 1,
                "adjustment_loss_account": 1,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)


    def test_inventory_account_mapping_requires_distinct_gl_accounts(self):
        specs = [
            ("1100", AccountGroup.AccountType.ASSET),
            ("2100", AccountGroup.AccountType.LIABILITY),
            ("5100", AccountGroup.AccountType.EXPENSE),
            ("4100", AccountGroup.AccountType.INCOME),
        ]
        accounts = {}
        for code, kind in specs:
            group = AccountGroup.objects.create(tenant=self.tenant, code=f"GX{code}", name=f"Group {code}", account_type=kind)
            accounts[code] = Account.objects.create(tenant=self.tenant, group=group, code=f"X{code}", name=f"Account {code}", account_type=kind)
        response = self.client.post(self.base + "account-mapping/", {
            "inventory_asset_account": accounts["1100"].id,
            "goods_received_clearing_account": accounts["2100"].id,
            "cost_of_goods_sold_account": accounts["5100"].id,
            "adjustment_gain_account": accounts["4100"].id,
            "adjustment_loss_account": accounts["5100"].id,
        }, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("distinct", str(response.data).lower())

    def test_stock_filter_rejects_other_tenant_warehouse(self):
        other_warehouse = Warehouse.objects.create(
            tenant=self.other_tenant, code="OTHER", name="Other Warehouse"
        )
        response = self.client.get(self.base + "stock-on-hand/", {"warehouse_id": other_warehouse.id})
        self.assertEqual(response.status_code, 400)

def test_viewer_can_read_inventory_but_cannot_post_stock_movements(self):
        viewer = User.objects.create_user(
            username="inventory-viewer", email="inventory-viewer@example.com",
            password="Strong-pass-123",
        )
        Membership.objects.create(tenant=self.tenant, user=viewer, role=Membership.Role.VIEWER)
        draft = self.create_movement(
            "GRN-VIEWER-AUTH", StockMovement.MovementType.RECEIPT, "1.000"
        )
        self.assertEqual(draft.status_code, 201, draft.data)

        self.client.force_authenticate(viewer)
        read_response = self.client.get(self.base + "products/")
        self.assertEqual(read_response.status_code, 200, read_response.data)
        post_response = self.client.post(
            self.base + f"movements/{draft.data['id']}/post/"
        )
        self.assertEqual(post_response.status_code, 403, post_response.data)
        self.assertEqual(
            StockMovement.objects.get(pk=draft.data["id"]).status,
            StockMovement.Status.DRAFT,
        )
