from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from apps.accounting.models import Account, AccountGroup
from apps.tenants.models import Membership, Tenant
from .models import TaxCode, TaxRate


class TaxConfigurationApiTests(TestCase):
    def setUp(self):
        user = get_user_model().objects.create_user(username="tax-owner", email="tax-owner@example.com", password="Strong-pass-123")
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
