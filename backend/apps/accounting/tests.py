from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient
from apps.tenants.models import Membership, Tenant
from .models import Account, AccountGroup, AccountingPeriod, FiscalYear, JournalEntry, JournalLine


User = get_user_model()


class AccountingApiTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="owner", email="owner@example.com", password="Strong-pass-123")
        self.other = User.objects.create_user(username="other", email="other@example.com", password="Strong-pass-123")
        self.tenant = Tenant.objects.create(name="Business One", slug="business-one")
        Membership.objects.create(tenant=self.tenant, user=self.user, role=Membership.Role.OWNER)
        self.other_tenant = Tenant.objects.create(name="Business Two", slug="business-two")
        Membership.objects.create(tenant=self.other_tenant, user=self.other, role=Membership.Role.OWNER)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.group = AccountGroup.objects.create(tenant=self.tenant, code="1000", name="Assets", account_type="asset")
        self.cash = Account.objects.create(tenant=self.tenant, group=self.group, code="1001", name="Cash", account_type="asset")
        self.capital_group = AccountGroup.objects.create(tenant=self.tenant, code="3000", name="Equity", account_type="equity")
        self.capital = Account.objects.create(tenant=self.tenant, group=self.capital_group, code="3001", name="Capital", account_type="equity")
        self.year = FiscalYear.objects.create(tenant=self.tenant, name="FY 2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        self.period = AccountingPeriod.objects.create(fiscal_year=self.year, name="December 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))

    def test_member_can_list_only_own_accounts(self):
        response = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        self.client.force_authenticate(self.other)
        response = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/")
        self.assertEqual(response.status_code, 403)

    def test_balanced_journal_can_be_created_and_posted(self):
        payload = {
            "entry_number": "JV-0001", "entry_date": "2026-12-12", "narration": "Initial capital",
            "fiscal_year": self.year.id, "period": self.period.id,
            "lines": [
                {"account": self.cash.id, "debit": "1000.00", "credit": "0.00"},
                {"account": self.capital.id, "debit": "0.00", "credit": "1000.00"},
            ],
        }
        response = self.client.post(f"/api/v1/tenants/{self.tenant.id}/accounting/journals/", payload, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        entry_id = response.data["id"]
        posted = self.client.post(f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{entry_id}/post/")
        self.assertEqual(posted.status_code, 200, posted.data)
        self.assertEqual(posted.data["status"], "posted")
        self.assertEqual(posted.data["total_debit"], "1000.00")
        self.assertEqual(posted.data["total_credit"], "1000.00")
        trial = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/trial-balance/")
        self.assertEqual(trial.status_code, 200)
        self.assertEqual(trial.data["total_debit"], "1000.00")
        self.assertEqual(trial.data["total_credit"], "1000.00")
        self.assertTrue(trial.data["is_balanced"])

    def test_unbalanced_journal_is_rejected(self):
        payload = {
            "entry_number": "JV-BAD", "entry_date": "2026-12-12", "narration": "Unbalanced",
            "fiscal_year": self.year.id, "period": self.period.id,
            "lines": [
                {"account": self.cash.id, "debit": "100.00", "credit": "0.00"},
                {"account": self.capital.id, "debit": "0.00", "credit": "90.00"},
            ],
        }
        response = self.client.post(f"/api/v1/tenants/{self.tenant.id}/accounting/journals/", payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_cross_tenant_account_is_rejected(self):
        other_group = AccountGroup.objects.create(tenant=self.other_tenant, code="1000", name="Assets", account_type="asset")
        other_cash = Account.objects.create(tenant=self.other_tenant, group=other_group, code="1001", name="Cash", account_type="asset")
        payload = {
            "entry_number": "JV-CROSS", "entry_date": "2026-12-12", "narration": "Cross tenant",
            "fiscal_year": self.year.id, "period": self.period.id,
            "lines": [
                {"account": other_cash.id, "debit": "100.00", "credit": "0.00"},
                {"account": self.capital.id, "debit": "0.00", "credit": "100.00"},
            ],
        }
        response = self.client.post(f"/api/v1/tenants/{self.tenant.id}/accounting/journals/", payload, format="json")
        self.assertEqual(response.status_code, 400)

    def test_posted_entry_cannot_be_edited(self):
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-POSTED", entry_date=date(2026, 12, 12),
            narration="Posted", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("10.00"))
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("10.00"))
        response = self.client.patch(f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{entry.id}/", {"narration": "Changed"}, format="json")
        self.assertEqual(response.status_code, 400)
