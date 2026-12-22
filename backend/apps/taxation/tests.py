from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient
from apps.accounting.models import Account, AccountGroup, FiscalYear, AccountingPeriod, JournalEntry, JournalLine
from apps.tenants.models import Membership, Tenant
from .models import TaxAccountMapping, TaxCode, TaxRate


class TaxConfigurationApiTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="tax-owner", email="tax-owner@example.com", password="Strong-pass-123")
        self.user = user
        self.tenant = Tenant.objects.create(name="Tax Business", slug="tax-business")
        Membership.objects.create(tenant=self.tenant, user=user, role=Membership.Role.OWNER)
        self.client = APIClient()
        self.client.force_authenticate(user)
        self.base = f"/api/v1/tenants/{self.tenant.id}/taxation/"
        group = AccountGroup.objects.create(tenant=self.tenant, code="TAX-L", name="Tax Liabilities", account_type="liability")
        self.liability = Account.objects.create(tenant=self.tenant, group=group, code="2200", name="Output Tax Payable", account_type="liability")

    def test_create_tax_code_rate_and_calculate(self):
        code = self.client.post(self.base + "codes/", {
            "code": "GST-STD", "name": "Configurable Sales Tax", "tax_type": "output_sales_tax", "applies_to": "sales",
        }, format="json")
        self.assertEqual(code.status_code, 201, code.data)
        rate = self.client.post(self.base + "rates/", {
            "tax_code": code.data["id"], "rate": "18.0000", "effective_from": "2026-07-01",
        }, format="json")
        self.assertEqual(rate.status_code, 201, rate.data)
        result = self.client.post(self.base + "calculate/", {
            "tax_code": code.data["id"], "transaction_date": "2026-12-14", "taxable_amount": "1000.00",
        }, format="json")
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["tax_amount"], Decimal("180.00"))
        self.assertEqual(result.data["total_including_tax"], Decimal("1180.00"))

    def test_reject_overlapping_effective_rates(self):
        code = TaxCode.objects.create(tenant=self.tenant, code="GST-X", name="Tax", tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES)
        TaxRate.objects.create(tax_code=code, rate=Decimal("18.0000"), effective_from=date(2026, 1, 1), effective_to=date(2026, 12, 31))
        response = self.client.post(self.base + "rates/", {
            "tax_code": code.id, "rate": "17.0000", "effective_from": "2026-06-01", "effective_to": "2027-01-01",
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_tax_code_is_tenant_scoped(self):
        other = Tenant.objects.create(name="Other Business", slug="other-tax-business")
        other_code = TaxCode.objects.create(tenant=other, code="OTHER", name="Other", tax_type=TaxCode.TaxType.OUTPUT)
        response = self.client.post(self.base + "calculate/", {
            "tax_code": other_code.id, "transaction_date": "2026-12-14", "taxable_amount": "100.00",
        }, format="json")
        self.assertEqual(response.status_code, 400)

    def test_tax_summary_register_and_gl_reconciliation(self):
        code = TaxCode.objects.create(tenant=self.tenant, code="GST-OUT", name="Output GST", tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES)
        TaxAccountMapping.objects.create(tax_code=code, account=self.liability)
        year = FiscalYear.objects.create(tenant=self.tenant, name="FY-2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        period = AccountingPeriod.objects.create(fiscal_year=year, name="December", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))
        entry = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=year, period=period, entry_number="TAX-001", entry_date=date(2026, 12, 14), narration="Tax posting", status=JournalEntry.Status.POSTED, created_by=self.user, posted_at=None)
        JournalLine.objects.create(entry=entry, account=self.liability, credit=Decimal("180.00"), description="Output GST")
        response = self.client.get(self.base + "reports/summary/?start_date=2026-12-01&end_date=2026-12-31")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["summary"]["output_sales_tax"], "180.00")
        self.assertEqual(response.data["summary"]["net_sales_tax_payable"], "180.00")
        self.assertEqual(response.data["tax_codes"][0]["gl_reconciled_balance"], "180.00")
        self.assertEqual(len(response.data["transaction_register"]), 1)

    def test_tax_report_rejects_invalid_date_range(self):
        response = self.client.get(self.base + "reports/summary/?start_date=2026-12-31&end_date=2026-12-01")
        self.assertEqual(response.status_code, 400)

    def test_tax_gl_account_cannot_be_shared_between_tax_codes(self):
        first = TaxCode.objects.create(
            tenant=self.tenant, code="GST-OUT-1", name="Output GST One",
            tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES,
        )
        second = TaxCode.objects.create(
            tenant=self.tenant, code="GST-OUT-2", name="Output GST Two",
            tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES,
        )
        first_mapping = self.client.post(
            self.base + "account-mappings/", {"tax_code": first.id, "account": self.liability.id}, format="json"
        )
        self.assertEqual(first_mapping.status_code, 201, first_mapping.data)
        duplicate = self.client.post(
            self.base + "account-mappings/", {"tax_code": second.id, "account": self.liability.id}, format="json"
        )
        self.assertEqual(duplicate.status_code, 400, duplicate.data)
        self.assertIn("already mapped", str(duplicate.data).lower())

    def test_staff_and_viewer_cannot_change_tax_configuration(self):
        for role, username in [
            (Membership.Role.STAFF, "tax-staff"),
            (Membership.Role.VIEWER, "tax-viewer"),
        ]:
            user = get_user_model().objects.create_user(
                username=username, email=f"{username}@example.com", password="Strong-pass-123"
            )
            Membership.objects.create(tenant=self.tenant, user=user, role=role)
            self.client.force_authenticate(user)

            read_response = self.client.get(self.base + "codes/")
            self.assertEqual(read_response.status_code, 200, read_response.data)
            create_response = self.client.post(self.base + "codes/", {}, format="json")
            self.assertEqual(create_response.status_code, 403, create_response.data)
            mapping_response = self.client.post(self.base + "account-mappings/", {}, format="json")
            self.assertEqual(mapping_response.status_code, 403, mapping_response.data)

        self.client.force_authenticate(self.user)

    def test_database_rejects_duplicate_tax_gl_account_mapping(self):
        first = TaxCode.objects.create(
            tenant=self.tenant, code="GST-DB-1", name="Output GST DB One",
            tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES,
        )
        second = TaxCode.objects.create(
            tenant=self.tenant, code="GST-DB-2", name="Output GST DB Two",
            tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES,
        )
        TaxAccountMapping.objects.create(tax_code=first, account=self.liability)

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                TaxAccountMapping.objects.create(tax_code=second, account=self.liability)

    def test_compound_tax_rate_is_rejected_until_tax_stacking_is_supported(self):
        code = TaxCode.objects.create(
            tenant=self.tenant, code="GST-COMPOUND", name="Compound Tax",
            tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES,
        )
        TaxRate.objects.create(
            tax_code=code, rate=Decimal("18.0000"),
            effective_from=date(2026, 1, 1), is_compound=True,
        )
        response = self.client.post(
            self.base + "calculate/",
            {"tax_code": code.id, "transaction_date": "2026-12-14", "taxable_amount": "1000.00"},
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("compound tax rates are not supported", str(response.data).lower())

    def test_tax_calculation_rejects_inactive_gl_mapping(self):
        code = TaxCode.objects.create(
            tenant=self.tenant, code="GST-INACTIVE-GL", name="Inactive GL Tax",
            tax_type=TaxCode.TaxType.OUTPUT, applies_to=TaxCode.AppliesTo.SALES,
        )
        TaxRate.objects.create(
            tax_code=code, rate=Decimal("18.0000"), effective_from=date(2026, 1, 1),
        )
        TaxAccountMapping.objects.create(tax_code=code, account=self.liability)
        self.liability.is_active = False
        self.liability.save(update_fields=["is_active"])

        response = self.client.post(
            self.base + "calculate/",
            {"tax_code": code.id, "transaction_date": "2026-12-14", "taxable_amount": "1000.00"},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        from apps.taxation.serializers import calculate_tax_amount
        with self.assertRaises(Exception) as context:
            calculate_tax_amount(code, date(2026, 12, 14), Decimal("1000.00"))
        self.assertIn("inactive or invalid", str(context.exception).lower())

