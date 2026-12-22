from datetime import date
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.core.exceptions import ValidationError
from rest_framework.test import APIClient
from apps.tenants.models import Membership, Tenant
from .models import Account, AccountGroup, AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine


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
        self.cash = Account.objects.create(tenant=self.tenant, group=self.group, code="1001", name="Cash", account_type="asset", is_cash_account=True)
        self.capital_group = AccountGroup.objects.create(tenant=self.tenant, code="3000", name="Equity", account_type="equity")
        self.capital = Account.objects.create(tenant=self.tenant, group=self.capital_group, code="3001", name="Capital", account_type="equity")
        self.year = FiscalYear.objects.create(tenant=self.tenant, name="FY 2026", start_date=date(2026, 1, 1), end_date=date(2026, 12, 31))
        self.period = AccountingPeriod.objects.create(fiscal_year=self.year, name="December 2026", start_date=date(2026, 12, 1), end_date=date(2026, 12, 31))


    def test_overlapping_fiscal_year_is_rejected(self):
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/fiscal-years/"
        response = self.client.post(url, {
            "name": "Overlapping FY",
            "start_date": "2026-07-01",
            "end_date": "2027-06-30",
        }, format="json")
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(FiscalYear.objects.filter(tenant=self.tenant).count(), 1)

    def test_financial_kpi_ratios_use_posted_tenant_entries_and_guard_zero_denominators(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4000", name="Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4001", name="Sales", account_type="income")
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5000", name="Expenses", account_type="expense")
        expense = Account.objects.create(tenant=self.tenant, group=expense_group, code="5001", name="Operating Expense", account_type="expense")

        opening = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="KPI-OPEN", entry_date=date(2026, 12, 5), narration="Opening", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=opening, account=self.cash, debit=Decimal("200.00"))
        JournalLine.objects.create(entry=opening, account=self.capital, credit=Decimal("200.00"))
        activity = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="KPI-ACT", entry_date=date(2026, 12, 15), narration="Period activity", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=activity, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=activity, account=income, credit=Decimal("100.00"))
        JournalLine.objects.create(entry=activity, account=expense, debit=Decimal("50.00"))
        JournalLine.objects.create(entry=activity, account=self.cash, credit=Decimal("50.00"))
        draft = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="KPI-DRAFT", entry_date=date(2026, 12, 18), narration="Draft excluded", created_by=self.user)
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("900.00"))
        JournalLine.objects.create(entry=draft, account=income, credit=Decimal("900.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/financial-kpi-ratios/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["totals"]["income"], "100.00")
        self.assertEqual(response.data["totals"]["expenses"], "50.00")
        self.assertEqual(response.data["totals"]["net_profit"], "50.00")
        self.assertEqual(response.data["totals"]["closing_assets"], "250.00")
        self.assertEqual(response.data["metrics"]["net_profit_margin"]["value_percent"], "50.00")
        self.assertEqual(response.data["metrics"]["expense_to_income"]["value_percent"], "50.00")
        self.assertEqual(response.data["metrics"]["equity_to_assets"]["value_percent"], "100.00")
        self.assertEqual(response.data["metrics"]["return_on_average_assets"]["value_percent"], "22.22")
        self.assertEqual(response.data["period"]["start_date"], "2026-12-10")
        missing = self.client.get(url, {"start_date": "2026-12-10"})
        self.assertEqual(missing.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(forbidden.status_code, 403)

    def test_financial_kpi_trend_returns_monthly_points_and_limits_range(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4200", name="Trend Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4201", name="Trend Sales", account_type="income")
        entry = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="KPI-TREND-1", entry_date=date(2026, 12, 15), narration="Trend income", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("250.00"))
        JournalLine.objects.create(entry=entry, account=income, credit=Decimal("250.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/financial-kpi-trend/"
        response = self.client.get(url, {"start_date": "2026-11-15", "end_date": "2027-01-10"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["period_count"], 3)
        self.assertEqual(response.data["periods"][1]["label"], "Dec 2026")
        self.assertEqual(response.data["periods"][1]["income"], "250.00")
        too_long = self.client.get(url, {"start_date": "2024-01-01", "end_date": "2026-12-31"})
        self.assertEqual(too_long.status_code, 400)


    def test_financial_kpi_trend_export_supports_excel_pdf_and_validates_access_and_range(self):
        from io import BytesIO
        from openpyxl import load_workbook

        base = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/financial-kpi-trend/export/"
        params = {"start_date": "2026-11-15", "end_date": "2027-01-10"}
        excel = self.client.get(base, {**params, "export_format": "xlsx"})
        self.assertEqual(excel.status_code, 200, getattr(excel, "data", None))
        self.assertIn("spreadsheetml", excel["Content-Type"])
        self.assertIn("monthly-financial-kpi-trend.xlsx", excel["Content-Disposition"])
        workbook = load_workbook(BytesIO(excel.content), data_only=True)
        sheet = workbook["Monthly KPI Trend"]
        self.assertEqual(sheet["A1"].value, "Monthly Financial KPI Trend")
        self.assertEqual(sheet["A2"].value, "Month")
        self.assertEqual(sheet.max_row, 5)
        self.assertEqual(sheet["A4"].value, "Dec 2026")

        pdf = self.client.get(base, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn("monthly-financial-kpi-trend.pdf", pdf["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf.content), 500)

        invalid_format = self.client.get(base, {**params, "export_format": "csv"})
        self.assertEqual(invalid_format.status_code, 400)
        invalid_dates = self.client.get(base, {"start_date": "2026-13-01", "end_date": "2027-01-10"})
        self.assertEqual(invalid_dates.status_code, 400)
        missing_date = self.client.get(base, {"start_date": "2026-11-15"})
        self.assertEqual(missing_date.status_code, 400)
        too_long = self.client.get(base, {"start_date": "2024-01-01", "end_date": "2026-12-31"})
        self.assertEqual(too_long.status_code, 400)

        self.client.force_authenticate(self.other)
        forbidden = self.client.get(base, {**params, "export_format": "xlsx"})
        self.assertEqual(forbidden.status_code, 403)

    def test_comparative_financial_kpi_ratios_compare_equal_length_periods(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4100", name="KPI Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4101", name="KPI Sales", account_type="income")
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5100", name="KPI Expenses", account_type="expense")
        expense = Account.objects.create(tenant=self.tenant, group=expense_group, code="5101", name="KPI Expense", account_type="expense")
        previous = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CKPI-PREV", entry_date=date(2026, 12, 1), narration="Previous period", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=previous, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=previous, account=income, credit=Decimal("100.00"))
        current = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CKPI-CUR", entry_date=date(2026, 12, 15), narration="Current period", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=current, account=self.cash, debit=Decimal("200.00"))
        JournalLine.objects.create(entry=current, account=income, credit=Decimal("200.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-financial-kpi-ratios/"
        response = self.client.get(url, {"start_date": "2026-12-15", "end_date": "2026-12-15"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["previous_period"]["start_date"], "2026-12-14")
        self.assertEqual(response.data["previous_period"]["end_date"], "2026-12-14")
        self.assertEqual(response.data["metrics"]["net_profit_margin"]["current"], "100.00")
        self.assertEqual(response.data["metrics"]["net_profit_margin"]["previous"], None)
        self.assertIsNone(response.data["metrics"]["net_profit_margin"]["variance"])

    def test_financial_kpi_ratios_return_null_for_zero_denominators(self):
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/financial-kpi-ratios/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data["metrics"]["net_profit_margin"]["value_percent"])
        self.assertIsNone(response.data["metrics"]["expense_to_income"]["value_percent"])
        self.assertIsNone(response.data["metrics"]["liabilities_to_assets"]["value_percent"])

    def test_financial_kpi_export_supports_excel_pdf_and_rejects_unknown_format(self):
        base = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/financial-kpi-ratios/export/"
        params = {"start_date": "2026-12-10", "end_date": "2026-12-31"}
        excel = self.client.get(base, {**params, "export_format": "xlsx"})
        self.assertEqual(excel.status_code, 200)
        self.assertIn("spreadsheetml", excel["Content-Type"])
        self.assertIn("financial-kpi-ratios.xlsx", excel["Content-Disposition"])
        pdf = self.client.get(base, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        invalid = self.client.get(base, {**params, "export_format": "csv"})
        self.assertEqual(invalid.status_code, 400)

    def test_member_can_list_only_own_accounts(self):
        response = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
        self.client.force_authenticate(self.other)
        response = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/")
        self.assertEqual(response.status_code, 403)

    def test_inactive_membership_cannot_access_accounting(self):
        membership = Membership.objects.get(tenant=self.tenant, user=self.user)
        membership.is_active = False
        membership.save(update_fields=["is_active"])
        response = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/")
        self.assertEqual(response.status_code, 403)

    def test_suspended_tenant_rejects_accounting_access(self):
        self.tenant.status = Tenant.Status.SUSPENDED
        self.tenant.save(update_fields=["status"])
        response = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/")
        self.assertEqual(response.status_code, 403)

    def test_comparative_trial_balance_compares_selected_period_end_with_prior_day(self):
        prior = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CTB-PRIOR", entry_date=date(2026, 12, 5), narration="Prior balance", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=prior, account=self.cash, debit=Decimal("200.00"))
        JournalLine.objects.create(entry=prior, account=self.capital, credit=Decimal("200.00"))
        current = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CTB-CURRENT", entry_date=date(2026, 12, 15), narration="Current movement", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=current, account=self.cash, debit=Decimal("50.00"))
        JournalLine.objects.create(entry=current, account=self.capital, credit=Decimal("50.00"))
        draft = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CTB-DRAFT", entry_date=date(2026, 12, 16), narration="Draft excluded", created_by=self.user)
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("500.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-trial-balance/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200, response.data)
        cash = next(row for row in response.data["accounts"] if row["account_id"] == self.cash.id)
        capital = next(row for row in response.data["accounts"] if row["account_id"] == self.capital.id)
        self.assertEqual(cash["previous"], "200.00")
        self.assertEqual(cash["current"], "250.00")
        self.assertEqual(cash["variance"], "50.00")
        self.assertEqual(capital["previous"], "-200.00")
        self.assertEqual(capital["current"], "-250.00")
        self.assertTrue(response.data["current_totals"]["is_balanced"])
        self.assertTrue(response.data["previous_totals"]["is_balanced"])
        self.assertEqual(response.data["previous_as_of_date"], "2026-12-09")
        missing = self.client.get(url, {"start_date": "2026-12-10"})
        self.assertEqual(missing.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(forbidden.status_code, 403)

    def test_comparative_financial_reports_export_xlsx_pdf_and_access(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4600", name="Export Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4601", name="Export Sales", account_type="income", cash_flow_category="operating")
        entry = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CFRE-1", entry_date=date(2026, 12, 15), narration="Export report activity", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("125.00"))
        JournalLine.objects.create(entry=entry, account=income, credit=Decimal("125.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-financial-reports/export/"
        params = {"start_date": "2026-12-10", "end_date": "2026-12-20"}
        excel = self.client.get(url, {**params, "export_format": "xlsx"})
        self.assertEqual(excel.status_code, 200, getattr(excel, "data", None))
        self.assertIn("comparative-financial-reports.xlsx", excel["Content-Disposition"])
        from io import BytesIO
        from openpyxl import load_workbook
        workbook = load_workbook(BytesIO(excel.content), data_only=True)
        self.assertEqual(workbook.sheetnames, ["Profit and Loss", "Balance Sheet", "Cash Flow", "Trial Balance"])
        self.assertEqual(workbook["Trial Balance"]["A1"].value, "Comparative Trial Balance")
        self.assertEqual(excel["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        pdf = self.client.get(url, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        invalid = self.client.get(url, {**params, "export_format": "csv"})
        self.assertEqual(invalid.status_code, 400)
        missing = self.client.get(url, {"start_date": "2026-12-10"})
        self.assertEqual(missing.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, params)
        self.assertEqual(forbidden.status_code, 403)

    def test_comparative_trial_balance_export_xlsx_pdf_and_access(self):
        prior = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CTBE-PRIOR", entry_date=date(2026, 12, 5), narration="Prior balance", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=prior, account=self.cash, debit=Decimal("200.00"))
        JournalLine.objects.create(entry=prior, account=self.capital, credit=Decimal("200.00"))
        current = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="CTBE-CURRENT", entry_date=date(2026, 12, 15), narration="Current movement", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=current, account=self.cash, debit=Decimal("50.00"))
        JournalLine.objects.create(entry=current, account=self.capital, credit=Decimal("50.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-trial-balance/export/"
        params = {"start_date": "2026-12-10", "end_date": "2026-12-31"}
        excel = self.client.get(url, {**params, "export_format": "xlsx"})
        self.assertEqual(excel.status_code, 200, getattr(excel, "data", None))
        self.assertIn("comparative-trial-balance.xlsx", excel["Content-Disposition"])
        self.assertEqual(excel["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        pdf = self.client.get(url, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        invalid = self.client.get(url, {**params, "export_format": "csv"})
        self.assertEqual(invalid.status_code, 400)
        missing = self.client.get(url, {"start_date": "2026-12-10"})
        self.assertEqual(missing.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, params)
        self.assertEqual(forbidden.status_code, 403)

    def test_trial_balance_movement_reports_opening_period_and_closing_balances(self):
        opening = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number='TBM-OPEN', entry_date=date(2026, 12, 5), narration='Opening', created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=opening, account=self.cash, debit=Decimal('100.00'))
        JournalLine.objects.create(entry=opening, account=self.capital, credit=Decimal('100.00'))
        movement = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number='TBM-MOVE', entry_date=date(2026, 12, 15), narration='Period movement', created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=movement, account=self.cash, debit=Decimal('50.00'))
        JournalLine.objects.create(entry=movement, account=self.capital, credit=Decimal('50.00'))
        draft = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number='TBM-DRAFT', entry_date=date(2026, 12, 16), narration='Draft excluded', created_by=self.user)
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal('900.00'))
        url = f'/api/v1/tenants/{self.tenant.id}/accounting/reports/trial-balance-movement/'
        response = self.client.get(url, {'start_date': '2026-12-10', 'end_date': '2026-12-31'})
        self.assertEqual(response.status_code, 200, response.data)
        cash = next(row for row in response.data['accounts'] if row['account_id'] == self.cash.id)
        capital = next(row for row in response.data['accounts'] if row['account_id'] == self.capital.id)
        self.assertEqual(cash['opening_debit'], '100.00')
        self.assertEqual(cash['period_debit'], '50.00')
        self.assertEqual(cash['closing_debit'], '150.00')
        self.assertEqual(capital['opening_credit'], '100.00')
        self.assertEqual(capital['period_credit'], '50.00')
        self.assertEqual(capital['closing_credit'], '150.00')
        self.assertTrue(response.data['opening_is_balanced'])
        self.assertTrue(response.data['period_is_balanced'])
        self.assertTrue(response.data['closing_is_balanced'])
        invalid = self.client.get(url, {'start_date': '2026-12-10'})
        self.assertEqual(invalid.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {'start_date': '2026-12-10', 'end_date': '2026-12-31'})
        self.assertEqual(forbidden.status_code, 403)

    def test_trial_balance_movement_export_xlsx_pdf_and_validation(self):
        opening = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="TBME-OPEN", entry_date=date(2026, 12, 5), narration="Opening", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=opening, account=self.cash, debit=Decimal("125.00"))
        JournalLine.objects.create(entry=opening, account=self.capital, credit=Decimal("125.00"))
        movement = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number="TBME-MOVE", entry_date=date(2026, 12, 15), narration="Movement", created_by=self.user, status=JournalEntry.Status.POSTED)
        JournalLine.objects.create(entry=movement, account=self.cash, debit=Decimal("25.00"))
        JournalLine.objects.create(entry=movement, account=self.capital, credit=Decimal("25.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/trial-balance-movement/export/"
        params = {"start_date": "2026-12-10", "end_date": "2026-12-31"}
        excel = self.client.get(url, {**params, "export_format": "xlsx"})
        self.assertEqual(excel.status_code, 200)
        self.assertIn("trial-balance-movement.xlsx", excel["Content-Disposition"])
        self.assertEqual(excel["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        pdf = self.client.get(url, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        missing = self.client.get(url, {"start_date": "2026-12-10"})
        self.assertEqual(missing.status_code, 400)
        invalid = self.client.get(url, {"start_date": "2026-12-31", "end_date": "2026-12-10"})
        self.assertEqual(invalid.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, params)
        self.assertEqual(forbidden.status_code, 403)

    def test_trial_balance_rejects_invalid_date_format(self):
        response = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/trial-balance/",
            {"start_date": "2026-13-01"},
        )
        self.assertEqual(response.status_code, 400)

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
        self.assertEqual(posted.data["total_debit"], Decimal("1000.00"))
        self.assertEqual(posted.data["total_credit"], Decimal("1000.00"))
        trial = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/trial-balance/")
        self.assertEqual(trial.status_code, 200)
        self.assertEqual(trial.data["total_debit"], "1000.00")
        self.assertEqual(trial.data["total_credit"], "1000.00")
        self.assertTrue(trial.data["is_balanced"])

    def test_posting_rejects_zero_value_journal_line_created_outside_api(self):
        entry = JournalEntry.objects.create(
            tenant=self.tenant,
            fiscal_year=self.year,
            period=self.period,
            entry_number="JV-ZERO-LINE",
            entry_date=date(2026, 12, 12),
            narration="Reject zero-value line",
            created_by=self.user,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("100.00"))
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("0.00"), credit=Decimal("0.00"))

        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{entry.id}/post/"
        )

        self.assertEqual(response.status_code, 400, response.data)
        entry.refresh_from_db()
        self.assertEqual(entry.status, JournalEntry.Status.DRAFT)
        self.assertIsNone(entry.posted_at)

    def test_posting_rejects_entry_date_outside_selected_period(self):
        entry = JournalEntry.objects.create(
            tenant=self.tenant,
            fiscal_year=self.year,
            period=self.period,
            entry_number="JV-OUTSIDE-PERIOD",
            entry_date=date(2026, 11, 30),
            narration="Outside selected period",
            created_by=self.user,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("100.00"))

        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{entry.id}/post/"
        )

        self.assertEqual(response.status_code, 400, response.data)
        entry.refresh_from_db()
        self.assertEqual(entry.status, JournalEntry.Status.DRAFT)
        self.assertIsNone(entry.posted_at)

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


    def test_financial_statements_use_posted_journals(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4000", name="Revenue", account_type="income")
        income = Account.objects.create(
            tenant=self.tenant, group=income_group, code="4001", name="Sales Revenue",
            account_type="income", cash_flow_category="operating",
        )
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5000", name="Expenses", account_type="expense")
        expense = Account.objects.create(
            tenant=self.tenant, group=expense_group, code="5001", name="Office Expense",
            account_type="expense", cash_flow_category="operating",
        )
        sale = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-SALE", entry_date=date(2026, 12, 5),
            narration="Cash sale", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=sale, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=sale, account=income, credit=Decimal("100.00"))
        expense_entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-EXP", entry_date=date(2026, 12, 8),
            narration="Cash expense", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=expense_entry, account=expense, debit=Decimal("30.00"))
        JournalLine.objects.create(entry=expense_entry, account=self.cash, credit=Decimal("30.00"))

        pnl = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/reports/profit-and-loss/",
            {"start_date": "2026-12-01", "end_date": "2026-12-31"},
        )
        self.assertEqual(pnl.status_code, 200)
        self.assertEqual(pnl.data["total_income"], "100.00")
        self.assertEqual(pnl.data["total_expenses"], "30.00")
        self.assertEqual(pnl.data["net_profit"], "70.00")

        balance = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/reports/balance-sheet/",
            {"end_date": "2026-12-31"},
        )
        self.assertEqual(balance.status_code, 200)
        self.assertEqual(balance.data["total_assets"], "70.00")
        self.assertEqual(balance.data["current_and_accumulated_earnings"], "70.00")
        self.assertTrue(balance.data["is_balanced"])

        cash_flow = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/reports/cash-flow/",
            {"start_date": "2026-12-01", "end_date": "2026-12-31"},
        )
        self.assertEqual(cash_flow.status_code, 200)
        self.assertEqual(cash_flow.data["operating_cash_flow"], "70.00")
        self.assertEqual(cash_flow.data["closing_cash_and_bank"], "70.00")

        ledger = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/{self.cash.id}/ledger/",
            {"start_date": "2026-12-01", "end_date": "2026-12-31"},
        )
        self.assertEqual(ledger.status_code, 200)
        self.assertEqual(ledger.data["closing_balance_debit_positive"], "70.00")

        general = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/general-ledger/")
        self.assertEqual(general.status_code, 200)
        self.assertEqual(len(general.data["entries"]), 4)


    def test_cash_flow_reports_do_not_ignore_untagged_counterpart_accounts(self):
        income_group = AccountGroup.objects.create(
            tenant=self.tenant, code="4700", name="Cash Flow Classification", account_type="income",
        )
        tagged = Account.objects.create(
            tenant=self.tenant, group=income_group, code="4701", name="Tagged Revenue",
            account_type="income", cash_flow_category="operating",
        )
        untagged = Account.objects.create(
            tenant=self.tenant, group=income_group, code="4702", name="Untagged Revenue",
            account_type="income",
        )
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-CF-MIXED", entry_date=date(2026, 12, 12),
            narration="Mixed cash-flow mapping", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=entry, account=tagged, credit=Decimal("60.00"))
        JournalLine.objects.create(entry=entry, account=untagged, credit=Decimal("40.00"))

        params = {"start_date": "2026-12-01", "end_date": "2026-12-31"}
        base = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/"
        statement = self.client.get(base + "cash-flow/", params)
        self.assertEqual(statement.status_code, 200)
        self.assertEqual(statement.data["operating_cash_flow"], "0.00")
        self.assertEqual(statement.data["unclassified_cash_flow"], "100.00")

        trend = self.client.get(base + "cash-flow-trend/", params)
        self.assertEqual(trend.status_code, 200)
        self.assertEqual(trend.data["periods"][0]["operating_cash_flow"], "0.00")
        self.assertEqual(trend.data["periods"][0]["unclassified_cash_flow"], "100.00")

        comparative = self.client.get(base + "comparative-cash-flow/", params)
        self.assertEqual(comparative.status_code, 200)
        self.assertEqual(comparative.data["metrics"]["operating_cash_flow"]["current"], "0.00")
        self.assertEqual(comparative.data["metrics"]["unclassified_cash_flow"]["current"], "100.00")

    def test_opening_balances_post_once_and_are_tenant_scoped(self):
        AccountingPeriod.objects.create(
            fiscal_year=self.year, name="January 2026",
            start_date=date(2026, 1, 1), end_date=date(2026, 1, 31),
        )
        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/opening-balances/",
            {"fiscal_year": self.year.id, "lines": [
                {"account": self.cash.id, "debit": "500.00", "credit": "0.00"},
                {"account": self.capital.id, "debit": "0.00", "credit": "500.00"},
            ]},
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        entry = JournalEntry.objects.get(pk=response.data["journal_id"])
        self.assertEqual(entry.entry_kind, "opening")
        again = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/opening-balances/",
            {"fiscal_year": self.year.id, "lines": [
                {"account": self.cash.id, "debit": "1.00", "credit": "0.00"},
                {"account": self.capital.id, "debit": "0.00", "credit": "1.00"},
            ]}, format="json",
        )
        self.assertEqual(again.status_code, 400)

    def test_posted_journal_can_be_reversed_without_mutating_original(self):
        original = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-TO-REVERSE", entry_date=date(2026, 12, 10),
            narration="Original", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=original, account=self.cash, debit=Decimal("75.00"))
        JournalLine.objects.create(entry=original, account=self.capital, credit=Decimal("75.00"))
        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{original.id}/reverse/",
            {"entry_date": "2026-12-20"}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        original.refresh_from_db()
        self.assertEqual(original.status, JournalEntry.Status.POSTED)
        reversal = JournalEntry.objects.get(pk=response.data["reversal_journal_id"])
        self.assertEqual(reversal.reverses_id, original.id)
        self.assertEqual(reversal.entry_kind, "reversal")
        self.assertEqual(reversal.lines.get(account=self.cash).credit, Decimal("75.00"))
        duplicate = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{original.id}/reverse/",
            {"entry_date": "2026-12-21"}, format="json",
        )
        self.assertEqual(duplicate.status_code, 400)

    def test_fiscal_year_close_transfers_net_result_and_closes_periods(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4100", name="Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4101", name="Sales", account_type="income")
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5100", name="Expense", account_type="expense")
        expense = Account.objects.create(tenant=self.tenant, group=expense_group, code="5101", name="Rent", account_type="expense")
        sale = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="CLOSE-SALE", entry_date=date(2026, 12, 5),
            narration="Sale", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=sale, account=self.cash, debit=Decimal("200.00"))
        JournalLine.objects.create(entry=sale, account=income, credit=Decimal("200.00"))
        cost = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="CLOSE-EXP", entry_date=date(2026, 12, 6),
            narration="Rent", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=cost, account=expense, debit=Decimal("50.00"))
        JournalLine.objects.create(entry=cost, account=self.cash, credit=Decimal("50.00"))
        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/fiscal-years/{self.year.id}/close/",
            {"retained_earnings_account": self.capital.id}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.year.refresh_from_db()
        self.period.refresh_from_db()
        self.assertEqual(self.year.status, FiscalYear.Status.CLOSED)
        self.assertEqual(self.period.status, AccountingPeriod.Status.CLOSED)
        closing = JournalEntry.objects.get(pk=response.data["closing_journal_id"])
        self.assertEqual(closing.entry_kind, "closing")
        self.assertEqual(closing.lines.get(account=self.capital).credit, Decimal("150.00"))
        duplicate = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/fiscal-years/{self.year.id}/close/",
            {"retained_earnings_account": self.capital.id}, format="json",
        )
        self.assertEqual(duplicate.status_code, 400)

    def test_audit_events_reject_queryset_update_and_delete(self):
        event = AccountingAuditEvent.objects.create(
            tenant=self.tenant,
            actor=self.user,
            action="immutable_test",
            object_type="JournalEntry",
            object_id="123",
            metadata={"original": True},
        )

        with self.assertRaises(ValidationError):
            AccountingAuditEvent.objects.filter(pk=event.pk).update(action="tampered")

        with self.assertRaises(ValidationError):
            AccountingAuditEvent.objects.filter(pk=event.pk).delete()

        event.refresh_from_db()
        self.assertEqual(event.action, "immutable_test")
        self.assertEqual(event.metadata, {"original": True})

    def test_audit_trail_and_trial_balance_exports(self):
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-AUDIT", entry_date=date(2026, 12, 11),
            narration="Audit", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("25.00"))
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("25.00"))
        AccountingAuditEvent.objects.create(
            tenant=self.tenant, actor=self.user, action="test_event",
            object_type="JournalEntry", object_id=str(entry.id), metadata={"test": True},
        )
        AccountingAuditEvent.objects.create(
            tenant=self.tenant, actor=self.user, action="another_event",
            object_type="JournalEntry", object_id="999", metadata={},
        )
        audit_url = f"/api/v1/tenants/{self.tenant.id}/accounting/audit-trail/"
        audit_response = self.client.get(audit_url)
        self.assertEqual(audit_response.status_code, 200)
        self.assertEqual(audit_response.data["count"], 2)
        self.assertTrue(any(item["action"] == "test_event" for item in audit_response.data["results"]))

        filtered = self.client.get(audit_url, {"action": "test_event", "object_type": "JournalEntry", "limit": 1})
        self.assertEqual(filtered.status_code, 200)
        self.assertEqual(filtered.data["count"], 1)
        self.assertEqual(filtered.data["results"][0]["object_id"], str(entry.id))

        second_page = self.client.get(audit_url, {"limit": 1, "offset": 1})
        self.assertEqual(second_page.status_code, 200)
        self.assertEqual(len(second_page.data["results"]), 1)

        export_url = f"/api/v1/tenants/{self.tenant.id}/accounting/audit-trail/export/"
        csv_export = self.client.get(export_url, {"action": "test_event"})
        self.assertEqual(csv_export.status_code, 200)
        self.assertIn("text/csv", csv_export["Content-Type"])
        self.assertIn("test_event", csv_export.content.decode("utf-8-sig"))
        self.assertNotIn("another_event", csv_export.content.decode("utf-8-sig"))

        self.client.force_authenticate(self.other)
        export_forbidden = self.client.get(export_url)
        self.assertEqual(export_forbidden.status_code, 403)
        self.client.force_authenticate(self.user)

        invalid = self.client.get(audit_url, {"start_date": "2026-13-01"})
        self.assertEqual(invalid.status_code, 400)
        invalid_page = self.client.get(audit_url, {"limit": 101})
        self.assertEqual(invalid_page.status_code, 400)

        self.client.force_authenticate(self.other)
        forbidden = self.client.get(audit_url)
        self.assertEqual(forbidden.status_code, 403)
        self.client.force_authenticate(self.user)
        from django.urls import resolve, reverse
        export_url = reverse("trial-balance-export", kwargs={"tenant_id": self.tenant.id})
        resolved = resolve(export_url)
        view_class = getattr(resolved.func, "view_class", None)
        self.assertEqual(
            getattr(view_class, "__name__", ""),
            "TrialBalanceExportView",
            f"Export URL resolved to {resolved.view_name} ({view_class}) instead of TrialBalanceExportView.",
        )
        for fmt, content_type in [
            ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            ("pdf", "application/pdf"),
        ]:
            export = self.client.get(export_url, {"export_format": fmt, "start_date": "2026-01-01", "end_date": "2026-12-31"})
            self.assertEqual(
                export.status_code, 200,
                f"{fmt} export failed at {export_url} via {resolved.view_name}; "
                f"tenant_active={Tenant.objects.filter(pk=self.tenant.pk, status=Tenant.Status.ACTIVE).exists()}; "
                f"membership_active= {Membership.objects.filter(tenant=self.tenant, user=self.user, is_active=True).exists()}; "
                f"response={getattr(export, 'data', export.content[:500])}",
            )
            self.assertEqual(export["Content-Type"], content_type)
            self.assertTrue(len(export.content) > 100)
        invalid_export_date = self.client.get(export_url, {"export_format": "xlsx", "start_date": "2026-13-01"})
        self.assertEqual(invalid_export_date.status_code, 400)
        reversed_export_dates = self.client.get(export_url, {"start_date": "2026-12-31", "end_date": "2026-01-01"})
        self.assertEqual(reversed_export_dates.status_code, 400)


    def test_account_ledger_returns_opening_and_running_balances(self):
        earlier = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="LEDGER-OPEN", entry_date=date(2026, 12, 2),
            narration="Opening movement", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=earlier, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=earlier, account=self.capital, credit=Decimal("100.00"))
        current = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="LEDGER-CURRENT", entry_date=date(2026, 12, 12),
            narration="Cash receipt", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=current, account=self.cash, debit=Decimal("25.00"))
        JournalLine.objects.create(entry=current, account=self.capital, credit=Decimal("25.00"))
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="LEDGER-DRAFT", entry_date=date(2026, 12, 13),
            narration="Draft must be excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("900.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/{self.cash.id}/ledger/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["opening_balance_debit_positive"], "100.00")
        self.assertEqual(response.data["closing_balance_debit_positive"], "125.00")
        self.assertEqual(len(response.data["entries"]), 1)
        self.assertEqual(response.data["entries"][0]["entry_number"], "LEDGER-CURRENT")
        self.assertEqual(response.data["entries"][0]["running_balance"], "125.00")

        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url)
        self.assertEqual(forbidden.status_code, 403)
        foreign_url = f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/{self.capital.id + 99999}/ledger/"
        missing = self.client.get(foreign_url)
        self.assertEqual(missing.status_code, 403)


    def test_general_ledger_filters_posted_lines_by_date_and_tenant(self):
        before = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-BEFORE", entry_date=date(2026, 12, 2),
            narration="Before range", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=before, account=self.cash, debit=Decimal("80.00"))
        JournalLine.objects.create(entry=before, account=self.capital, credit=Decimal("80.00"))
        within = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-WITHIN", entry_date=date(2026, 12, 12),
            narration="Within range", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=within, account=self.cash, debit=Decimal("45.00"))
        JournalLine.objects.create(entry=within, account=self.capital, credit=Decimal("45.00"))
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-DRAFT", entry_date=date(2026, 12, 14),
            narration="Draft excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("700.00"))

        response = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/general-ledger/",
            {"start_date": "2026-12-10", "end_date": "2026-12-31"},
        )
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(response.data["entries"]), 2)
        self.assertEqual({row["entry_number"] for row in response.data["entries"]}, {"GL-WITHIN"})
        self.assertEqual(sum((Decimal(row["debit"]) for row in response.data["entries"])), Decimal("45.00"))

        invalid = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/general-ledger/",
            {"start_date": "2026-13-01"},
        )
        self.assertEqual(invalid.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(f"/api/v1/tenants/{self.tenant.id}/accounting/general-ledger/")
        self.assertEqual(forbidden.status_code, 403)

    def test_general_ledger_csv_export_is_filtered_tenant_scoped_and_safe(self):
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-CSV-001", entry_date=date(2026, 12, 12),
            narration="=SUM(1,1)", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(
            entry=entry, account=self.cash, debit=Decimal("125.50"),
            description="+formula-like description",
        )
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("125.50"))
        outside = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-CSV-OUTSIDE", entry_date=date(2026, 12, 2),
            narration="Outside range", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=outside, account=self.cash, debit=Decimal("10.00"))
        JournalLine.objects.create(entry=outside, account=self.capital, credit=Decimal("10.00"))
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-CSV-DRAFT", entry_date=date(2026, 12, 13),
            narration="Draft excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("999.00"))

        other_year = FiscalYear.objects.create(
            tenant=self.other_tenant, name="Other FY 2026",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        other_period = AccountingPeriod.objects.create(
            fiscal_year=other_year, name="Other December",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
        )
        other_group = AccountGroup.objects.create(
            tenant=self.other_tenant, code="1000", name="Other Assets", account_type="asset",
        )
        other_account = Account.objects.create(
            tenant=self.other_tenant, group=other_group, code="1001", name="Other Cash",
            account_type="asset",
        )
        other_entry = JournalEntry.objects.create(
            tenant=self.other_tenant, fiscal_year=other_year, period=other_period,
            entry_number="OTHER-TENANT-GL", entry_date=date(2026, 12, 12),
            narration="Must never leak", created_by=self.other, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=other_entry, account=other_account, debit=Decimal("500.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/general-ledger/export/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment; filename=\"general-ledger.csv\"", response["Content-Disposition"])
        csv_text = response.content.decode("utf-8-sig")
        self.assertIn("GL-CSV-001", csv_text)
        self.assertIn("'=SUM(1,1)", csv_text)
        self.assertIn("'+formula-like description", csv_text)
        self.assertNotIn("GL-CSV-OUTSIDE", csv_text)
        self.assertNotIn("GL-CSV-DRAFT", csv_text)
        self.assertNotIn("OTHER-TENANT-GL", csv_text)
        self.assertIn("125.50", csv_text)

        invalid = self.client.get(url, {"start_date": "2026-13-01"})
        self.assertEqual(invalid.status_code, 400)
        reversed_dates = self.client.get(url, {"start_date": "2026-12-31", "end_date": "2026-12-01"})
        self.assertEqual(reversed_dates.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url)
        self.assertEqual(forbidden.status_code, 403)


    def test_account_ledger_csv_export_includes_opening_running_balances_and_excludes_drafts(self):
        prior = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="ACCOUNT-CSV-OPEN", entry_date=date(2026, 12, 2),
            narration="Prior movement", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=prior, account=self.cash, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=prior, account=self.capital, credit=Decimal("100.00"))
        current = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="ACCOUNT-CSV-CURRENT", entry_date=date(2026, 12, 12),
            narration="=SUM(1,1)", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(
            entry=current, account=self.cash, debit=Decimal("25.00"),
            description="+safe description",
        )
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="ACCOUNT-CSV-DRAFT", entry_date=date(2026, 12, 13),
            narration="Draft excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("900.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/{self.cash.id}/ledger/export/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn("attachment; filename=\"account-ledger.csv\"", response["Content-Disposition"])
        csv_text = response.content.decode("utf-8-sig")
        self.assertIn("OPENING", csv_text)
        self.assertIn("100.00", csv_text)
        self.assertIn("ACCOUNT-CSV-CURRENT", csv_text)
        self.assertIn("125.00", csv_text)
        self.assertIn("'=SUM(1,1)", csv_text)
        self.assertIn("'+safe description", csv_text)
        self.assertNotIn("ACCOUNT-CSV-OPEN", csv_text)
        self.assertNotIn("ACCOUNT-CSV-DRAFT", csv_text)

        invalid = self.client.get(url, {"start_date": "2026-13-01"})
        self.assertEqual(invalid.status_code, 400)
        reversed_dates = self.client.get(url, {"start_date": "2026-12-31", "end_date": "2026-12-01"})
        self.assertEqual(reversed_dates.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url)
        self.assertEqual(forbidden.status_code, 403)


    def test_account_ledger_excel_and_pdf_exports_include_opening_running_totals_and_exclude_drafts(self):
        from io import BytesIO
        from openpyxl import load_workbook

        prior = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="ACCOUNT-DOC-OPEN", entry_date=date(2026, 12, 2),
            narration="Prior movement", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=prior, account=self.cash, debit=Decimal("100.00"))
        current = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="ACCOUNT-DOC-CURRENT", entry_date=date(2026, 12, 12),
            narration="Current receipt", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=current, account=self.cash, debit=Decimal("25.00"))
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="ACCOUNT-DOC-DRAFT", entry_date=date(2026, 12, 13),
            narration="Draft excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("900.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/{self.cash.id}/ledger/document-export/"
        xlsx = self.client.get(url, {"export_format": "xlsx", "start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(xlsx.status_code, 200, getattr(xlsx, "data", None))
        self.assertEqual(xlsx["Content-Type"], "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertIn('account-ledger.xlsx', xlsx["Content-Disposition"])
        sheet = load_workbook(BytesIO(xlsx.content), data_only=True).active
        values = list(sheet.values)
        self.assertEqual(values[6][0], "OPENING")
        self.assertEqual(values[6][7], 100)
        self.assertEqual(values[7][2], "ACCOUNT-DOC-CURRENT")
        self.assertEqual(values[7][7], 125)
        self.assertEqual(values[-1][0], "TOTAL")
        self.assertEqual(values[-1][5], 25)
        self.assertEqual(values[-1][7], 125)
        self.assertNotIn("ACCOUNT-DOC-DRAFT", str(values))
        self.assertNotIn("ACCOUNT-DOC-OPEN", str(values))

        pdf = self.client.get(url, {"export_format": "pdf", "start_date": "2026-12-10", "end_date": "2026-12-31"})
        self.assertEqual(pdf.status_code, 200, getattr(pdf, "data", None))
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf.content), 500)

        invalid = self.client.get(url, {"export_format": "xlsx", "start_date": "2026-13-01"})
        self.assertEqual(invalid.status_code, 400)
        reversed_dates = self.client.get(url, {"start_date": "2026-12-31", "end_date": "2026-12-01"})
        self.assertEqual(reversed_dates.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {"export_format": "xlsx"})
        self.assertEqual(forbidden.status_code, 403)
        self.client.force_authenticate(self.user)
        foreign_account = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/accounts/{self.capital.id + 99999}/ledger/document-export/",
            {"export_format": "pdf"},
        )
        self.assertEqual(foreign_account.status_code, 404)

    def test_general_ledger_excel_and_pdf_exports_are_filtered_and_exclude_drafts(self):
        from io import BytesIO
        from openpyxl import load_workbook

        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-DOC-CURRENT", entry_date=date(2026, 12, 12),
            narration="Current posting", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("80.00"), description="Cash in")
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("80.00"))
        outside = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-DOC-OUTSIDE", entry_date=date(2026, 12, 2),
            narration="Outside range", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=outside, account=self.cash, debit=Decimal("12.00"))
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="GL-DOC-DRAFT", entry_date=date(2026, 12, 13),
            narration="Draft", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("700.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/general-ledger/document-export/"
        params = {"start_date": "2026-12-10", "end_date": "2026-12-31"}
        xlsx = self.client.get(url, {**params, "export_format": "xlsx"})
        self.assertEqual(xlsx.status_code, 200, getattr(xlsx, "data", None))
        self.assertIn("spreadsheetml", xlsx["Content-Type"])
        sheet = load_workbook(BytesIO(xlsx.content), data_only=True).active
        values = list(sheet.values)
        self.assertEqual(values[4][1], "GL-DOC-CURRENT")
        self.assertEqual(values[-1][5], "TOTAL")
        self.assertEqual(values[-1][6], 80)
        self.assertEqual(values[-1][7], 80)
        self.assertNotIn("GL-DOC-DRAFT", str(values))
        self.assertNotIn("GL-DOC-OUTSIDE", str(values))

        pdf = self.client.get(url, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf.content), 500)

        invalid = self.client.get(url, {"start_date": "2026-13-01", "export_format": "xlsx"})
        self.assertEqual(invalid.status_code, 400)
        reversed_dates = self.client.get(url, {"start_date": "2026-12-31", "end_date": "2026-12-01"})
        self.assertEqual(reversed_dates.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {"export_format": "pdf"})
        self.assertEqual(forbidden.status_code, 403)


    def test_financial_statements_excel_and_pdf_exports_are_tenant_scoped_and_validate_dates(self):
        from io import BytesIO
        from openpyxl import load_workbook

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/document-export/"
        params = {"start_date": "2026-12-01", "end_date": "2026-12-31"}

        xlsx = self.client.get(url, {**params, "export_format": "xlsx"})
        self.assertEqual(xlsx.status_code, 200, getattr(xlsx, "data", None))
        self.assertIn("spreadsheetml", xlsx["Content-Type"])
        self.assertIn("financial-statements.xlsx", xlsx["Content-Disposition"])
        workbook = load_workbook(BytesIO(xlsx.content), data_only=True)
        self.assertEqual(workbook.sheetnames, ["Profit and Loss", "Balance Sheet", "Cash Flow"])
        self.assertEqual(workbook["Profit and Loss"]["A1"].value, "Profit & Loss")
        self.assertEqual(workbook["Balance Sheet"]["A1"].value, "Balance Sheet")
        self.assertEqual(workbook["Cash Flow"]["A1"].value, "Cash Flow Statement")

        pdf = self.client.get(url, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200, getattr(pdf, "data", None))
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn("financial-statements.pdf", pdf["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.assertGreater(len(pdf.content), 500)

        invalid = self.client.get(url, {"start_date": "2026-13-01", "end_date": "2026-12-31"})
        self.assertEqual(invalid.status_code, 400)
        reversed_dates = self.client.get(url, {"start_date": "2026-12-31", "end_date": "2026-12-01"})
        self.assertEqual(reversed_dates.status_code, 400)
        missing_dates = self.client.get(url, {"start_date": "2026-12-01"})
        self.assertEqual(missing_dates.status_code, 400)

        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {**params, "export_format": "pdf"})
        self.assertEqual(forbidden.status_code, 403)


    def test_comparative_profit_and_loss_compares_equal_previous_period(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4000", name="Income", account_type="income")
        income_account = Account.objects.create(tenant=self.tenant, group=income_group, code="4001", name="Sales", account_type="income")
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5000", name="Expenses", account_type="expense")
        expense_account = Account.objects.create(tenant=self.tenant, group=expense_group, code="5001", name="Rent", account_type="expense")

        def posted_pair(number, when, account, amount, account_debit):
            entry = JournalEntry.objects.create(
                tenant=self.tenant, fiscal_year=self.year, period=self.period,
                entry_number=number, entry_date=when, narration=number,
                created_by=self.user, status=JournalEntry.Status.POSTED,
            )
            JournalLine.objects.create(entry=entry, account=account, debit=amount if account_debit else Decimal("0.00"), credit=Decimal("0.00") if account_debit else amount)
            JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("0.00") if account_debit else amount, credit=amount if account_debit else Decimal("0.00"))

        posted_pair("PREV-SALES", date(2026, 12, 5), income_account, Decimal("100.00"), False)
        posted_pair("PREV-RENT", date(2026, 12, 6), expense_account, Decimal("40.00"), True)
        posted_pair("CUR-SALES", date(2026, 12, 15), income_account, Decimal("150.00"), False)
        posted_pair("CUR-RENT", date(2026, 12, 16), expense_account, Decimal("50.00"), True)
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="DRAFT-SALES", entry_date=date(2026, 12, 17),
            narration="Draft excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=income_account, credit=Decimal("900.00"))
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("900.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-profit-and-loss/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-19"})
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        self.assertEqual(response.data["previous_period"], {"start_date": "2026-11-30", "end_date": "2026-12-09"})
        self.assertEqual(response.data["income"]["current"], "150.00")
        self.assertEqual(response.data["income"]["previous"], "100.00")
        self.assertEqual(response.data["income"]["variance"], "50.00")
        self.assertEqual(response.data["expenses"]["variance"], "10.00")
        self.assertEqual(response.data["net_profit"]["current"], "100.00")
        self.assertEqual(response.data["net_profit"]["previous"], "60.00")
        self.assertEqual(response.data["net_profit"]["variance"], "40.00")
        self.assertEqual(response.data["net_profit"]["variance_percent"], "66.67")

        invalid = self.client.get(url, {"start_date": "2026-13-01", "end_date": "2026-12-19"})
        self.assertEqual(invalid.status_code, 400)
        missing = self.client.get(url, {"start_date": "2026-12-10"})
        self.assertEqual(missing.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-19"})
        self.assertEqual(forbidden.status_code, 403)

    def test_comparative_profit_and_loss_zero_previous_period_percentage_is_null(self):
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-profit-and-loss/"
        response = self.client.get(url, {"start_date": "2026-12-10", "end_date": "2026-12-19"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["net_profit"]["current"], "0.00")
        self.assertEqual(response.data["net_profit"]["previous"], "0.00")
        self.assertIsNone(response.data["net_profit"]["variance_percent"])


    def test_comparative_balance_sheet_compares_year_over_year_posted_balances(self):
        liability_group = AccountGroup.objects.create(tenant=self.tenant, code="2000", name="Liabilities", account_type="liability")
        payable = Account.objects.create(tenant=self.tenant, group=liability_group, code="2001", name="Payables", account_type="liability")

        def post_balance(number, when, amount, liability_amount):
            entry = JournalEntry.objects.create(
                tenant=self.tenant, fiscal_year=self.year, period=self.period,
                entry_number=number, entry_date=when, narration=number,
                created_by=self.user, status=JournalEntry.Status.POSTED,
            )
            equity_amount = amount - liability_amount
            JournalLine.objects.create(entry=entry, account=self.cash, debit=amount)
            JournalLine.objects.create(entry=entry, account=payable, credit=liability_amount)
            JournalLine.objects.create(entry=entry, account=self.capital, credit=equity_amount)

        post_balance("BS-PREV", date(2025, 12, 16), Decimal("100.00"), Decimal("20.00"))
        post_balance("BS-CURRENT", date(2026, 12, 16), Decimal("150.00"), Decimal("30.00"))
        draft = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="BS-DRAFT", entry_date=date(2026, 12, 17),
            narration="Draft excluded", created_by=self.user,
        )
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal("900.00"))
        JournalLine.objects.create(entry=draft, account=self.capital, credit=Decimal("900.00"))

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-balance-sheet/"
        response = self.client.get(url, {"as_of_date": "2026-12-16"})
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        self.assertEqual(response.data["previous_as_of_date"], "2025-12-16")
        # Balance sheet balances are cumulative through each as-of date.
        self.assertEqual(response.data["assets"]["current"], "250.00")
        self.assertEqual(response.data["assets"]["previous"], "100.00")
        self.assertEqual(response.data["assets"]["variance"], "150.00")
        self.assertEqual(response.data["liabilities"]["current"], "50.00")
        self.assertEqual(response.data["liabilities"]["previous"], "20.00")
        self.assertEqual(response.data["liabilities"]["variance"], "30.00")
        self.assertEqual(response.data["equity"]["current"], "200.00")
        self.assertEqual(response.data["equity"]["previous"], "80.00")
        self.assertEqual(response.data["equity"]["variance_percent"], "150.00")
        self.assertEqual(len(response.data["accounts"]), 3)

        invalid = self.client.get(url, {"as_of_date": "2026-02-30"})
        self.assertEqual(invalid.status_code, 400)
        missing = self.client.get(url)
        self.assertEqual(missing.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {"as_of_date": "2026-12-16"})
        self.assertEqual(forbidden.status_code, 403)


    def test_cash_flow_reports_include_inactive_historical_cash_accounts(self):
        old_cash = Account.objects.create(
            tenant=self.tenant, group=self.group, code="1002", name="Former Cash",
            account_type="asset", is_cash_account=True, is_active=False,
        )
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="CF-INACTIVE-CASH", entry_date=date(2026, 12, 15),
            narration="Historical cash account activity", created_by=self.user,
            status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=old_cash, debit=Decimal("75.00"))
        JournalLine.objects.create(entry=entry, account=self.capital, credit=Decimal("75.00"))

        base = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/"
        params = {"start_date": "2026-12-10", "end_date": "2026-12-31"}
        statement = self.client.get(base + "cash-flow/", params)
        self.assertEqual(statement.status_code, 200, statement.data)
        self.assertEqual(statement.data["unclassified_cash_flow"], "75.00")
        self.assertEqual(statement.data["closing_cash_and_bank"], "75.00")

        trend = self.client.get(base + "cash-flow-trend/", params)
        self.assertEqual(trend.status_code, 200, trend.data)
        self.assertEqual(trend.data["periods"][0]["unclassified_cash_flow"], "75.00")
        self.assertEqual(trend.data["periods"][0]["closing_cash_and_bank"], "75.00")

        comparative = self.client.get(base + "comparative-cash-flow/", params)
        self.assertEqual(comparative.status_code, 200, comparative.data)
        self.assertEqual(comparative.data["metrics"]["unclassified_cash_flow"]["current"], "75.00")

    def test_monthly_cash_flow_trend_tracks_opening_and_closing_cash_and_limits_range(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4350", name="Trend Cash Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4351", name="Trend Cash Sales", account_type="income", cash_flow_category="operating")
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5350", name="Trend Cash Expenses", account_type="expense")
        expense = Account.objects.create(tenant=self.tenant, group=expense_group, code="5351", name="Trend Cash Expense", account_type="expense", cash_flow_category="operating")

        def post_entry(number, entry_date, cash_debit, cash_credit, counterpart, status=JournalEntry.Status.POSTED):
            entry = JournalEntry.objects.create(
                tenant=self.tenant, fiscal_year=self.year, period=self.period,
                entry_number=number, entry_date=entry_date, narration=number,
                created_by=self.user, status=status,
            )
            if cash_debit:
                JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal(cash_debit))
            if cash_credit:
                JournalLine.objects.create(entry=entry, account=self.cash, credit=Decimal(cash_credit))
            amount = Decimal(cash_debit or cash_credit)
            JournalLine.objects.create(
                entry=entry, account=counterpart,
                debit=amount if cash_credit else Decimal("0.00"),
                credit=amount if cash_debit else Decimal("0.00"),
            )
            return entry

        post_entry("CFT-OPEN", date(2026, 11, 10), "500.00", None, self.capital)
        post_entry("CFT-NOV", date(2026, 11, 20), "100.00", None, income)
        post_entry("CFT-DEC", date(2026, 12, 12), None, "30.00", expense)
        post_entry("CFT-JAN", date(2027, 1, 5), "50.00", None, income)
        post_entry("CFT-DRAFT", date(2026, 12, 15), "900.00", None, income, JournalEntry.Status.DRAFT)

        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/cash-flow-trend/"
        response = self.client.get(url, {"start_date": "2026-11-15", "end_date": "2027-01-10"})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["period_count"], 3)
        nov, dec, jan = response.data["periods"]
        self.assertEqual((nov["start_date"], nov["end_date"]), ("2026-11-15", "2026-11-30"))
        self.assertEqual(nov["opening_cash_and_bank"], "500.00")
        self.assertEqual(nov["operating_cash_flow"], "100.00")
        self.assertEqual(nov["closing_cash_and_bank"], "600.00")
        self.assertEqual(dec["opening_cash_and_bank"], "600.00")
        self.assertEqual(dec["operating_cash_flow"], "-30.00")
        self.assertEqual(dec["closing_cash_and_bank"], "570.00")
        self.assertEqual(jan["start_date"], "2027-01-01")
        self.assertEqual(jan["end_date"], "2027-01-10")
        self.assertEqual(jan["opening_cash_and_bank"], "570.00")
        self.assertEqual(jan["closing_cash_and_bank"], "620.00")
        self.assertTrue(response.data["posted_entries_only"])

        too_long = self.client.get(url, {"start_date": "2024-01-01", "end_date": "2026-12-31"})
        self.assertEqual(too_long.status_code, 400)
        missing_dates = self.client.get(url, {"start_date": "2026-11-15"})
        self.assertEqual(missing_dates.status_code, 400)


    def test_monthly_cash_flow_trend_export_excel_pdf_validation_and_tenant_scope(self):
        from io import BytesIO
        from openpyxl import load_workbook

        group = AccountGroup.objects.create(tenant=self.tenant, code="4360", name="Trend Export Income", account_type="income")
        income = Account.objects.create(
            tenant=self.tenant, group=group, code="4361", name="Trend Export Sales",
            account_type="income", cash_flow_category="operating",
        )
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="CFT-EXPORT", entry_date=date(2026, 12, 8),
            narration="Cash flow trend export test", created_by=self.user,
            status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal("125.00"))
        JournalLine.objects.create(entry=entry, account=income, credit=Decimal("125.00"))

        base = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/cash-flow-trend/export/"
        params = {"start_date": "2026-12-01", "end_date": "2026-12-31"}
        excel = self.client.get(base, {**params, "export_format": "xlsx"})
        self.assertEqual(excel.status_code, 200, getattr(excel, "data", None))
        self.assertIn("spreadsheetml", excel["Content-Type"])
        self.assertIn("monthly-cash-flow-trend.xlsx", excel["Content-Disposition"])
        sheet = load_workbook(BytesIO(excel.content), data_only=True)["Monthly Cash Flow"]
        self.assertEqual(sheet["A1"].value, "Monthly Cash Flow Trend")
        self.assertEqual(sheet["A2"].value, "Month")
        self.assertEqual(sheet["E3"].value, 125)

        pdf = self.client.get(base, {**params, "export_format": "pdf"})
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn("monthly-cash-flow-trend.pdf", pdf["Content-Disposition"])
        self.assertTrue(pdf.content.startswith(b"%PDF"))

        invalid = self.client.get(base, {**params, "export_format": "csv"})
        self.assertEqual(invalid.status_code, 400)
        missing_dates = self.client.get(base, {"start_date": "2026-12-01"})
        self.assertEqual(missing_dates.status_code, 400)
        too_long = self.client.get(base, {"start_date": "2024-01-01", "end_date": "2026-12-31"})
        self.assertEqual(too_long.status_code, 400)

        self.client.force_authenticate(self.other)
        forbidden = self.client.get(base, {**params, "export_format": "xlsx"})
        self.assertEqual(forbidden.status_code, 403)

    def test_comparative_cash_flow_compares_equal_length_periods(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code='4300', name='Cash Sales', account_type='income')
        income = Account.objects.create(tenant=self.tenant, group=income_group, code='4301', name='Cash Sales', account_type='income', cash_flow_category='operating')
        for number, entry_date, amount in [('CF-PREV', date(2026, 12, 9), '100.00'), ('CF-CURR', date(2026, 12, 10), '150.00')]:
            entry = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number=number, entry_date=entry_date, narration=number, created_by=self.user, status=JournalEntry.Status.POSTED)
            JournalLine.objects.create(entry=entry, account=self.cash, debit=Decimal(amount))
            JournalLine.objects.create(entry=entry, account=income, credit=Decimal(amount))
        draft = JournalEntry.objects.create(tenant=self.tenant, fiscal_year=self.year, period=self.period, entry_number='CF-DRAFT', entry_date=date(2026, 12, 10), narration='Draft excluded', created_by=self.user)
        JournalLine.objects.create(entry=draft, account=self.cash, debit=Decimal('900.00'))
        url = f'/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-cash-flow/'
        response = self.client.get(url, {'start_date': '2026-12-10', 'end_date': '2026-12-10'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['previous_period'], {'start_date': '2026-12-09', 'end_date': '2026-12-09'})
        self.assertEqual(response.data['metrics']['operating_cash_flow']['current'], '150.00')
        self.assertEqual(response.data['metrics']['operating_cash_flow']['previous'], '100.00')
        self.assertEqual(response.data['metrics']['net_change_in_cash']['variance'], '50.00')
        invalid = self.client.get(url, {'start_date': '2026-12-10'})
        self.assertEqual(invalid.status_code, 400)
        self.client.force_authenticate(self.other)
        forbidden = self.client.get(url, {'start_date': '2026-12-10', 'end_date': '2026-12-10'})
        self.assertEqual(forbidden.status_code, 403)

    def test_comparative_balance_sheet_handles_leap_day_and_zero_prior_percentage(self):
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/comparative-balance-sheet/"
        response = self.client.get(url, {"as_of_date": "2024-02-29"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["previous_as_of_date"], "2023-02-28")
        self.assertIsNone(response.data["assets"]["variance_percent"])

    def test_accounting_period_cannot_be_created_in_closed_fiscal_year(self):
        self.year.status = FiscalYear.Status.CLOSED
        self.year.save(update_fields=["status"])
        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/periods/",
            {
                "fiscal_year": self.year.id,
                "name": "Late Period",
                "start_date": "2026-12-01",
                "end_date": "2026-12-31",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(AccountingPeriod.objects.filter(fiscal_year=self.year, name="Late Period").exists())

    def test_staff_and_viewer_can_read_accounting_reports_but_cannot_write_or_read_restricted_audit_trail(self):
        staff = User.objects.create_user(username="accounting-staff", email="staff@example.com", password="Strong-pass-123")
        viewer = User.objects.create_user(username="accounting-viewer", email="viewer@example.com", password="Strong-pass-123")
        Membership.objects.create(tenant=self.tenant, user=staff, role=Membership.Role.STAFF)
        Membership.objects.create(tenant=self.tenant, user=viewer, role=Membership.Role.VIEWER)

        base = f"/api/v1/tenants/{self.tenant.id}/accounting/"
        report_url = base + "trial-balance/"
        export_url = base + "trial-balance/export/"
        audit_url = base + "audit-trail/"
        audit_export_url = base + "audit-trail/export/"
        account_write_url = base + "accounts/"
        journal_write_url = base + "journals/"

        for user in (staff, viewer):
            with self.subTest(role=user.username):
                self.client.force_authenticate(user)
                report = self.client.get(report_url)
                self.assertEqual(report.status_code, 200, getattr(report, "data", None))

                export = self.client.get(export_url, {"export_format": "xlsx"})
                self.assertEqual(export.status_code, 200, getattr(export, "data", None))
                self.assertIn("spreadsheetml", export["Content-Type"])

                account_write = self.client.post(account_write_url, {}, format="json")
                self.assertEqual(account_write.status_code, 403)

                journal_write = self.client.post(journal_write_url, {}, format="json")
                self.assertEqual(journal_write.status_code, 403)

                audit = self.client.get(audit_url)
                self.assertEqual(audit.status_code, 403)

                audit_export = self.client.get(audit_export_url, {"export_format": "xlsx"})
                self.assertEqual(audit_export.status_code, 403)

        self.client.force_authenticate(self.user)


    def test_journal_reversal_rejects_earlier_dates_and_reversal_chains(self):
        original = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="JV-REVERSAL-GUARD", entry_date=date(2026, 12, 20),
            narration="Original journal", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=original, account=self.cash, debit=Decimal("25.00"))
        JournalLine.objects.create(entry=original, account=self.capital, credit=Decimal("25.00"))
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{original.id}/reverse/"

        earlier = self.client.post(url, {"entry_date": "2026-12-19"}, format="json")
        self.assertEqual(earlier.status_code, 400, earlier.data)
        self.assertFalse(JournalEntry.objects.filter(reverses=original).exists())

        reversed_response = self.client.post(url, {"entry_date": "2026-12-21"}, format="json")
        self.assertEqual(reversed_response.status_code, 200, reversed_response.data)
        reversal_id = reversed_response.data["reversal_journal_id"]
        chained = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{reversal_id}/reverse/",
            {"entry_date": "2026-12-22"}, format="json",
        )
        self.assertEqual(chained.status_code, 400, chained.data)
        self.assertFalse(JournalEntry.objects.filter(reverses_id=reversal_id).exists())

    def test_opening_balance_and_reversal_operations_reject_foreign_tenant_records(self):
        foreign_group = AccountGroup.objects.create(
            tenant=self.other_tenant, code="1100", name="Foreign Assets", account_type="asset",
        )
        foreign_account = Account.objects.create(
            tenant=self.other_tenant, group=foreign_group, code="1101", name="Foreign Cash",
            account_type="asset",
        )
        opening = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/opening-balances/",
            {"fiscal_year": self.year.id, "lines": [
                {"account": foreign_account.id, "debit": "10.00", "credit": "0.00"},
                {"account": self.capital.id, "debit": "0.00", "credit": "10.00"},
            ]}, format="json",
        )
        self.assertEqual(opening.status_code, 404, opening.data)
        self.assertFalse(JournalEntry.objects.filter(tenant=self.tenant, entry_kind="opening").exists())

        foreign_year = FiscalYear.objects.create(
            tenant=self.other_tenant, name="Foreign FY 2026",
            start_date=date(2026, 1, 1), end_date=date(2026, 12, 31),
        )
        foreign_period = AccountingPeriod.objects.create(
            fiscal_year=foreign_year, name="Foreign December",
            start_date=date(2026, 12, 1), end_date=date(2026, 12, 31),
        )
        foreign_entry = JournalEntry.objects.create(
            tenant=self.other_tenant, fiscal_year=foreign_year, period=foreign_period,
            entry_number="FOREIGN-JV", entry_date=date(2026, 12, 10),
            narration="Foreign tenant journal", created_by=self.other,
            status=JournalEntry.Status.POSTED,
        )
        reverse_foreign = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/journals/{foreign_entry.id}/reverse/",
            {"entry_date": "2026-12-20"}, format="json",
        )
        self.assertEqual(reverse_foreign.status_code, 404, reverse_foreign.data)
        self.assertFalse(JournalEntry.objects.filter(tenant=self.tenant, reverses=foreign_entry).exists())


    def test_trial_balance_excel_exports_store_formula_like_account_names_as_text(self):
        from io import BytesIO
        from openpyxl import load_workbook

        self.cash.name = "=1+1"
        self.cash.save(update_fields=["name"])

        trial_balance_url = f"/api/v1/tenants/{self.tenant.id}/accounting/trial-balance/export/"
        trial_balance = self.client.get(trial_balance_url, {"export_format": "xlsx"})
        self.assertEqual(trial_balance.status_code, 200, getattr(trial_balance, "data", None))
        tb_sheet = load_workbook(BytesIO(trial_balance.content), data_only=False).active
        self.assertEqual(tb_sheet["B2"].value, "'=1+1")
        self.assertEqual(tb_sheet["B2"].data_type, "s")

        movement_url = f"/api/v1/tenants/{self.tenant.id}/accounting/reports/trial-balance-movement/export/"
        movement = self.client.get(
            movement_url,
            {"start_date": "2026-12-01", "end_date": "2026-12-31", "export_format": "xlsx"},
        )
        self.assertEqual(movement.status_code, 200, getattr(movement, "data", None))
        movement_sheet = load_workbook(BytesIO(movement.content), data_only=False).active
        self.assertEqual(movement_sheet["B3"].value, "'=1+1")
        self.assertEqual(movement_sheet["B3"].data_type, "s")

    def test_opening_balance_rejects_malformed_and_out_of_range_amounts(self):
        url = f"/api/v1/tenants/{self.tenant.id}/accounting/opening-balances/"
        invalid_lines = [
            [{"account": self.cash.id, "debit": "not-a-number", "credit": "0"}, {"account": self.capital.id, "credit": "10"}],
            [{"account": self.cash.id, "debit": "NaN", "credit": "0"}, {"account": self.capital.id, "credit": "10"}],
            [{"account": self.cash.id, "debit": "Infinity", "credit": "0"}, {"account": self.capital.id, "credit": "10"}],
            [{"account": self.cash.id, "debit": "1.001", "credit": "0"}, {"account": self.capital.id, "credit": "1.001"}],
            [{"account": self.cash.id, "debit": "10000000000000000.00", "credit": "0"}, {"account": self.capital.id, "credit": "10000000000000000.00"}],
            [None, {"account": self.capital.id, "credit": "10"}],
            [{"account": self.cash.id, "debit": "10", "credit": "0", "description": "x" * 241}, {"account": self.capital.id, "credit": "10"}],
        ]

        for lines in invalid_lines:
            with self.subTest(lines=lines):
                response = self.client.post(
                    url, {"fiscal_year": self.year.id, "lines": lines}, format="json",
                )
                self.assertEqual(response.status_code, 400, getattr(response, "data", None))
                self.assertFalse(
                    JournalEntry.objects.filter(tenant=self.tenant, entry_kind="opening").exists()
                )

    def test_fiscal_year_close_transfers_net_loss_as_debit_to_retained_earnings(self):
        income_group = AccountGroup.objects.create(tenant=self.tenant, code="4190", name="Loss Test Income", account_type="income")
        income = Account.objects.create(tenant=self.tenant, group=income_group, code="4191", name="Loss Test Sales", account_type="income")
        expense_group = AccountGroup.objects.create(tenant=self.tenant, code="5190", name="Loss Test Expense", account_type="expense")
        expense = Account.objects.create(tenant=self.tenant, group=expense_group, code="5191", name="Loss Test Expense", account_type="expense")

        sale = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="CLOSE-LOSS-SALE", entry_date=date(2026, 12, 5),
            narration="Sale", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=sale, account=self.cash, debit=Decimal("50.00"))
        JournalLine.objects.create(entry=sale, account=income, credit=Decimal("50.00"))
        cost = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="CLOSE-LOSS-EXP", entry_date=date(2026, 12, 6),
            narration="Expense", created_by=self.user, status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=cost, account=expense, debit=Decimal("100.00"))
        JournalLine.objects.create(entry=cost, account=self.cash, credit=Decimal("100.00"))

        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/fiscal-years/{self.year.id}/close/",
            {"retained_earnings_account": self.capital.id}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        closing = JournalEntry.objects.get(pk=response.data["closing_journal_id"])
        retained_line = closing.lines.get(account=self.capital)
        self.assertEqual(retained_line.debit, Decimal("50.00"))
        self.assertEqual(retained_line.credit, Decimal("0.00"))
        self.assertEqual(
            sum((line.debit for line in closing.lines.all()), Decimal("0.00")),
            sum((line.credit for line in closing.lines.all()), Decimal("0.00")),
        )

    def test_fiscal_year_close_rejects_retained_earnings_account_from_another_tenant(self):
        foreign_group = AccountGroup.objects.create(
            tenant=self.other_tenant, code="3900", name="Foreign Equity", account_type="equity",
        )
        foreign_retained = Account.objects.create(
            tenant=self.other_tenant, group=foreign_group, code="3901",
            name="Foreign Retained Earnings", account_type="equity",
        )
        response = self.client.post(
            f"/api/v1/tenants/{self.tenant.id}/accounting/fiscal-years/{self.year.id}/close/",
            {"retained_earnings_account": foreign_retained.id}, format="json",
        )
        self.assertEqual(response.status_code, 404, response.data)
        self.year.refresh_from_db()
        self.assertEqual(self.year.status, FiscalYear.Status.OPEN)
        self.assertFalse(
            JournalEntry.objects.filter(tenant=self.tenant, fiscal_year=self.year, entry_kind="closing").exists()
        )

    def test_financial_statement_export_sanitizes_formula_like_expense_labels(self):
        from io import BytesIO
        from openpyxl import load_workbook

        expense_group = AccountGroup.objects.create(
            tenant=self.tenant, code="5290", name="Export Safety Expenses", account_type="expense",
        )
        expense = Account.objects.create(
            tenant=self.tenant, group=expense_group, code="=2+2",
            name="=1+1", account_type="expense",
        )
        entry = JournalEntry.objects.create(
            tenant=self.tenant, fiscal_year=self.year, period=self.period,
            entry_number="XLSX-EXPENSE-SAFETY", entry_date=date(2026, 12, 18),
            narration="Expense export safety", created_by=self.user,
            status=JournalEntry.Status.POSTED,
        )
        JournalLine.objects.create(entry=entry, account=expense, debit=Decimal("25.00"))
        JournalLine.objects.create(entry=entry, account=self.cash, credit=Decimal("25.00"))

        response = self.client.get(
            f"/api/v1/tenants/{self.tenant.id}/accounting/reports/document-export/",
            {"start_date": "2026-12-01", "end_date": "2026-12-31", "export_format": "xlsx"},
        )
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        sheet = load_workbook(BytesIO(response.content), data_only=False)["Profit and Loss"]
        self.assertEqual(sheet["A7"].value, "'=1+1")
        self.assertEqual(sheet["A7"].data_type, "s")
        self.assertEqual(sheet["B7"].value, "'=2+2")
        self.assertEqual(sheet["B7"].data_type, "s")

