from decimal import Decimal
from django.test import TestCase
from rest_framework.test import APIClient

from apps.sales.tests import SalesApiTests
from apps.purchasing.tests import PurchasingApiTests
from apps.sales.models import SalesInvoice
from apps.purchasing.models import PurchaseInvoice
from apps.returns.models import CreditNote, PurchaseReturn


class CreditNoteApiTests(SalesApiTests):
    def test_credit_note_restores_stock_and_reduces_customer_receivable(self):
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-RETURN-01", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "2.000", "unit_price": "250.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        posted = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        source_line = invoice.lines.get()
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        draft = self.client.post(base + "credit-notes/", {
            "original_invoice": invoice.id, "credit_note_number": "CN-001",
            "credit_date": "2026-12-14", "return_account": self.accounts["4100"].id,
            "lines": [{"invoice_line": source_line.id, "quantity": "1.000"}],
        }, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        response = self.client.post(base + f"credit-notes/{draft.data['id']}/post/")
        self.assertEqual(response.status_code, 200, response.data)
        note = CreditNote.objects.get(pk=draft.data["id"])
        self.assertEqual(note.status, CreditNote.Status.POSTED)
        self.assertEqual(note.stock_movement.journal_entry.lines.get(account=self.accounts["1100"]).debit, Decimal("100.00"))
        self.assertEqual(note.stock_movement.journal_entry.lines.get(account=self.accounts["5100"]).credit, Decimal("100.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["4100"]).debit, Decimal("250.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["1200"]).credit, Decimal("250.00"))
        stock = self.client.get(self.inventory_base + "stock-on-hand/")
        self.assertEqual(stock.data["results"][0]["quantity_on_hand"], "9.000")

    def test_multiple_credit_notes_cannot_return_more_than_sold_quantity(self):
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-RETURN-03", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "1.000", "unit_price": "100.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        payload = {
            "original_invoice": invoice.id, "credit_note_number": "CN-PART-1",
            "credit_date": "2026-12-14", "return_account": self.accounts["4100"].id,
            "lines": [{"invoice_line": invoice.lines.get().id, "quantity": "1.000"}],
        }
        first = self.client.post(base + "credit-notes/", payload, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        posted = self.client.post(base + f"credit-notes/{first.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        payload["credit_note_number"] = "CN-PART-2"
        second = self.client.post(base + "credit-notes/", payload, format="json")
        self.assertEqual(second.status_code, 201, second.data)
        rejected = self.client.post(base + f"credit-notes/{second.data['id']}/post/")
        self.assertEqual(rejected.status_code, 400)

    def test_credit_note_cannot_return_more_than_original_invoice_quantity(self):
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-RETURN-02", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "1.000", "unit_price": "100.0000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        response = self.client.post(base + "credit-notes/", {
            "original_invoice": invoice.id, "credit_note_number": "CN-OVER",
            "credit_date": "2026-12-14", "return_account": self.accounts["4100"].id,
            "lines": [{"invoice_line": invoice.lines.get().id, "quantity": "2.000"}],
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_credit_note_reverses_output_tax_from_original_invoice(self):
        from datetime import date
        from apps.accounting.models import Account, AccountGroup
        from apps.taxation.models import TaxAccountMapping, TaxCode, TaxRate
        tax_group = AccountGroup.objects.create(tenant=self.tenant, code="GRTAX", name="Tax Liabilities", account_type=AccountGroup.AccountType.LIABILITY)
        tax_account = Account.objects.create(tenant=self.tenant, group=tax_group, code="2201", name="Output Tax Payable", account_type=AccountGroup.AccountType.LIABILITY)
        code = TaxCode.objects.create(tenant=self.tenant, code="GST-CN", name="Output GST", tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES)
        TaxRate.objects.create(tax_code=code, rate=Decimal("18.0000"), effective_from=date(2026, 1, 1))
        TaxAccountMapping.objects.create(tax_code=code, account=tax_account)
        created = self.client.post(self.base + "invoices/", {
            "customer": self.customer_id, "warehouse": self.warehouse.id,
            "invoice_number": "SI-CN-TAX", "invoice_date": "2026-12-14",
            "revenue_account": self.accounts["4000"].id,
            "lines": [{"product": self.product.id, "quantity": "2.000", "unit_price": "250.0000", "tax_code": code.id}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["tax_total"], "90.00")
        self.assertEqual(self.client.post(self.base + f"invoices/{created.data['id']}/post/").status_code, 200)
        invoice = SalesInvoice.objects.get(pk=created.data["id"])
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        draft = self.client.post(base + "credit-notes/", {
            "original_invoice": invoice.id, "credit_note_number": "CN-TAX-001",
            "credit_date": "2026-12-14", "return_account": self.accounts["4100"].id,
            "lines": [{"invoice_line": invoice.lines.get().id, "quantity": "1.000"}],
        }, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        self.assertEqual(draft.data["tax_total"], "45.00")
        posted = self.client.post(base + f"credit-notes/{draft.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        note = CreditNote.objects.get(pk=draft.data["id"])
        self.assertEqual(note.journal_entry.lines.get(account=tax_account).debit, Decimal("45.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["1200"]).credit, Decimal("295.00"))



class PurchaseReturnApiTests(PurchasingApiTests):
    def test_purchase_return_reduces_stock_and_supplier_payable(self):
        created = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-RET-001", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "12.5000"}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        posted = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = PurchaseInvoice.objects.get(pk=created.data["id"])
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        draft = self.client.post(base + "purchase-returns/", {
            "original_invoice": invoice.id, "return_number": "PR-001", "return_date": "2026-12-14",
            "lines": [{"invoice_line": invoice.lines.get().id, "quantity": "2.000"}],
        }, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        response = self.client.post(base + f"purchase-returns/{draft.data['id']}/post/")
        self.assertEqual(response.status_code, 200, response.data)
        note = PurchaseReturn.objects.get(pk=draft.data["id"])
        self.assertEqual(note.status, PurchaseReturn.Status.POSTED)
        self.assertEqual(note.subtotal, Decimal("25.00"))
        self.assertEqual(note.stock_movement.journal_entry.lines.get(account=self.accounts["2100"]).debit, Decimal("25.00"))
        self.assertEqual(note.stock_movement.journal_entry.lines.get(account=self.accounts["1100"]).credit, Decimal("25.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["2101"]).debit, Decimal("25.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["2100"]).credit, Decimal("25.00"))
        stock = self.client.get(f"/api/v1/tenants/{self.tenant.id}/inventory/stock-on-hand/")
        self.assertEqual(stock.data["results"][0]["quantity_on_hand"], "8.000")

    def test_taxable_purchase_return_reverses_input_tax_and_partial_rounding_reconciles(self):
        from apps.accounting.models import Account, AccountGroup
        from django.db.models import Sum
        from apps.taxation.models import TaxAccountMapping, TaxCode, TaxRate

        tax_group = AccountGroup.objects.create(
            tenant=self.tenant, code="GRETAX", name="Input Tax Assets",
            account_type=AccountGroup.AccountType.ASSET,
        )
        tax_account = Account.objects.create(
            tenant=self.tenant, group=tax_group, code="1301",
            name="Input Tax Receivable", account_type=AccountGroup.AccountType.ASSET,
        )
        code = TaxCode.objects.create(
            tenant=self.tenant, code="GST-RET", name="Input GST",
            tax_type=TaxCode.TaxType.INPUT, applies_to=TaxCode.AppliesTo.PURCHASES,
        )
        TaxRate.objects.create(tax_code=code, rate=Decimal("18.0000"), effective_from="2026-01-01")
        TaxAccountMapping.objects.create(tax_code=code, account=tax_account)

        created = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-RET-TAX", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "3.000", "unit_cost": "0.0333", "tax_code": code.id}],
        }, format="json")
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(created.data["tax_total"], "0.02")
        posted = self.client.post(self.base + f"invoices/{created.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        invoice = PurchaseInvoice.objects.get(pk=created.data["id"])
        source_line = invoice.lines.get()
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        tax_reversed = Decimal("0.00")

        for index in range(1, 4):
            draft = self.client.post(base + "purchase-returns/", {
                "original_invoice": invoice.id,
                "return_number": f"PR-TAX-{index}",
                "return_date": "2026-12-14",
                "tax_total": "999.99",
                "lines": [{"invoice_line": source_line.id, "quantity": "1.000"}],
            }, format="json")
            self.assertEqual(draft.status_code, 201, draft.data)
            posted_return = self.client.post(base + f"purchase-returns/{draft.data['id']}/post/")
            self.assertEqual(posted_return.status_code, 200, posted_return.data)
            self.assertIn("tax_total", draft.data)
            self.assertIn("tax_total", posted_return.data)
            note = PurchaseReturn.objects.get(pk=draft.data["id"])
            self.assertEqual(Decimal(draft.data["tax_total"]), note.tax_total)
            if index == 1:
                self.assertNotEqual(note.tax_total, Decimal("999.99"))
            self.assertEqual(Decimal(posted_return.data["tax_total"]), note.tax_total)
            tax_reversed += note.tax_total
            self.assertEqual(note.journal_entry.lines.get(account=tax_account).credit, note.tax_total)
            self.assertEqual(
                note.journal_entry.lines.get(account=self.accounts["2101"]).debit,
                note.subtotal + note.tax_total,
            )

        self.assertEqual(tax_reversed, invoice.tax_total)
        self.assertEqual(
            PurchaseReturn.objects.filter(original_invoice=invoice, status=PurchaseReturn.Status.POSTED).aggregate(total=Sum("tax_total"))["total"],
            invoice.tax_total,
        )


    def _create_purchase_price_variance_return(self, first_cost, second_cost, return_number):
        first = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": f"{return_number}-A", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": str(first_cost)}],
        }, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        first_post = self.client.post(self.base + f"invoices/{first.data['id']}/post/")
        self.assertEqual(first_post.status_code, 200, first_post.data)
        second = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": f"{return_number}-B", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": str(second_cost)}],
        }, format="json")
        self.assertEqual(second.status_code, 201, second.data)
        second_post = self.client.post(self.base + f"invoices/{second.data['id']}/post/")
        self.assertEqual(second_post.status_code, 200, second_post.data)
        invoice = PurchaseInvoice.objects.get(pk=first.data["id"])
        draft = self.client.post(f"/api/v1/tenants/{self.tenant.id}/returns/purchase-returns/", {
            "original_invoice": invoice.id, "return_number": return_number,
            "return_date": "2026-12-14",
            "lines": [{"invoice_line": invoice.lines.get().id, "quantity": "1.000"}],
        }, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)
        return draft.data["id"]

    def test_purchase_return_posts_favourable_price_variance_as_credit(self):
        from apps.returns.models import PurchaseReturn
        return_id = self._create_purchase_price_variance_return("20.0000", "10.0000", "PR-VAR-FAV")
        base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        response = self.client.post(base + f"purchase-returns/{return_id}/post/")
        self.assertEqual(response.status_code, 200, response.data)
        note = PurchaseReturn.objects.get(pk=return_id)
        self.assertEqual(Decimal(response.data["inventory_carrying_value"]), Decimal("15.00"))
        self.assertEqual(Decimal(response.data["purchase_price_variance"]), Decimal("5.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["2101"]).debit, Decimal("20.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["2100"]).credit, Decimal("15.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["5300"]).credit, Decimal("5.00"))

    def test_purchase_return_requires_variance_account_and_rolls_back_on_missing_mapping(self):
        from apps.inventory.models import InventoryAccountMapping, StockMovement
        from apps.returns.models import PurchaseReturn
        return_id = self._create_purchase_price_variance_return("10.0000", "20.0000", "PR-VAR-NO-ACCOUNT")
        mapping = InventoryAccountMapping.objects.get(tenant=self.tenant)
        mapping.purchase_price_variance_account = None
        mapping.save(update_fields=["purchase_price_variance_account"])
        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/returns/purchase-returns/{return_id}/post/"
        )
        self.assertEqual(response.status_code, 400, response.data)
        note = PurchaseReturn.objects.get(pk=return_id)
        self.assertEqual(note.status, PurchaseReturn.Status.DRAFT)
        self.assertIsNone(note.stock_movement_id)
        self.assertFalse(StockMovement.objects.filter(reference=f"PRN-{return_id}").exists())

    def test_purchase_return_posts_price_variance_between_invoice_cost_and_moving_average(self):
        first = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-VAR-001", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "10.0000"}],
        }, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        self.assertEqual(self.client.post(self.base + f"invoices/{first.data['id']}/post/").status_code, 200)

        second = self.client.post(self.base + "invoices/", {
            "supplier": self.supplier_id, "warehouse": self.warehouse.id,
            "supplier_invoice_number": "SUP-VAR-002", "invoice_date": "2026-12-14",
            "lines": [{"product": self.product.id, "quantity": "10.000", "unit_cost": "20.0000"}],
        }, format="json")
        self.assertEqual(second.status_code, 201, second.data)
        self.assertEqual(self.client.post(self.base + f"invoices/{second.data['id']}/post/").status_code, 200)

        original = PurchaseInvoice.objects.get(pk=first.data["id"])
        source_line = original.lines.get()
        returns_base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        draft = self.client.post(returns_base + "purchase-returns/", {
            "original_invoice": original.id,
            "return_number": "PR-VAR-001",
            "return_date": "2026-12-14",
            "lines": [{"invoice_line": source_line.id, "quantity": "1.000"}],
        }, format="json")
        self.assertEqual(draft.status_code, 201, draft.data)

        posted = self.client.post(returns_base + f"purchase-returns/{draft.data['id']}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        note = PurchaseReturn.objects.get(pk=draft.data["id"])

        # Invoice cost is 10.00; moving-average carrying value is 15.00.
        self.assertEqual(note.subtotal, Decimal("10.00"))
        self.assertEqual(Decimal(posted.data["inventory_carrying_value"]), Decimal("15.00"))
        self.assertEqual(Decimal(posted.data["purchase_price_variance"]), Decimal("-5.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["2101"]).debit, Decimal("10.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["2100"]).credit, Decimal("15.00"))
        self.assertEqual(note.journal_entry.lines.get(account=self.accounts["5300"]).debit, Decimal("5.00"))

    def test_staff_and_viewer_cannot_create_or_post_credit_notes(self):
        from django.contrib.auth import get_user_model
        from apps.tenants.models import Membership

        returns_base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        for role, username in [
            (Membership.Role.STAFF, "returns-staff"),
            (Membership.Role.VIEWER, "returns-viewer"),
        ]:
            user = get_user_model().objects.create_user(
                username=username, email=f"{username}@example.com", password="Strong-pass-123"
            )
            Membership.objects.create(tenant=self.tenant, user=user, role=role)
            self.client.force_authenticate(user)

            read_response = self.client.get(returns_base + "credit-notes/")
            self.assertEqual(read_response.status_code, 200, read_response.data)
            create_response = self.client.post(returns_base + "credit-notes/", {}, format="json")
            self.assertEqual(create_response.status_code, 403, create_response.data)
            post_response = self.client.post(returns_base + "credit-notes/999999/post/")
            self.assertEqual(post_response.status_code, 403, post_response.data)

        self.client.force_authenticate(self.user)

    def test_staff_and_viewer_cannot_create_or_post_purchase_returns(self):
        from django.contrib.auth import get_user_model
        from apps.tenants.models import Membership

        returns_base = f"/api/v1/tenants/{self.tenant.id}/returns/"
        for role, username in [
            (Membership.Role.STAFF, "purchase-returns-staff"),
            (Membership.Role.VIEWER, "purchase-returns-viewer"),
        ]:
            user = get_user_model().objects.create_user(
                username=username, email=f"{username}@example.com", password="Strong-pass-123"
            )
            Membership.objects.create(tenant=self.tenant, user=user, role=role)
            self.client.force_authenticate(user)

            read_response = self.client.get(returns_base + "purchase-returns/")
            self.assertEqual(read_response.status_code, 200, read_response.data)
            create_response = self.client.post(returns_base + "purchase-returns/", {}, format="json")
            self.assertEqual(create_response.status_code, 403, create_response.data)
            post_response = self.client.post(returns_base + "purchase-returns/999999/post/")
            self.assertEqual(post_response.status_code, 403, post_response.data)

        self.client.force_authenticate(self.user)
