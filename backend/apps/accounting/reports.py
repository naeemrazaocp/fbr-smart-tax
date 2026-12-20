from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.db.models import Sum
from django.shortcuts import get_object_or_404
from django.utils.dateparse import parse_date
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import Account, AccountGroup, JournalEntry, JournalLine
from .permissions import IsActiveAccountingMember


ZERO = Decimal("0.00")


def report_dates(request):
    start_raw = request.query_params.get("start_date")
    end_raw = request.query_params.get("end_date")
    try:
        start = parse_date(start_raw) if start_raw else None
        end = parse_date(end_raw) if end_raw else None
    except ValueError:
        raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
    if (start_raw and not start) or (end_raw and not end):
        raise ValidationError("Dates must be valid calendar dates in YYYY-MM-DD format.")
    if start and end and start > end:
        raise ValidationError("start_date cannot be after end_date.")
    return start, end


def posted_lines(tenant, start=None, end=None):
    qs = JournalLine.objects.filter(
        entry__tenant=tenant,
        entry__status=JournalEntry.Status.POSTED,
    ).select_related("entry", "account").order_by("entry__entry_date", "entry_id", "id")
    if start:
        qs = qs.filter(entry__entry_date__gte=start)
    if end:
        qs = qs.filter(entry__entry_date__lte=end)
    return qs


def account_totals(tenant, account_type=None, end=None, start=None):
    qs = JournalLine.objects.filter(
        entry__tenant=tenant,
        entry__status=JournalEntry.Status.POSTED,
    )
    if account_type:
        qs = qs.filter(account__account_type=account_type)
    if start:
        qs = qs.filter(entry__entry_date__gte=start)
    if end:
        qs = qs.filter(entry__entry_date__lte=end)
    values = qs.values("account_id", "account__code", "account__name", "account__account_type").annotate(
        debit_total=Sum("debit"), credit_total=Sum("credit")
    ).order_by("account__code")
    return list(values)


class TenantReportView(APIView):
    permission_classes = [IsActiveAccountingMember]

    def get_tenant(self):
        from django.shortcuts import get_object_or_404
        from apps.tenants.models import Tenant
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)


class GeneralLedgerView(TenantReportView):
    def get(self, request, tenant_id):
        start, end = report_dates(request)
        tenant = self.get_tenant()
        lines = posted_lines(tenant, start, end)
        return Response({
            "start_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else None,
            "entries": [{
                "entry_id": line.entry_id,
                "entry_number": line.entry.entry_number,
                "entry_date": line.entry.entry_date.isoformat(),
                "narration": line.entry.narration,
                "account_id": line.account_id,
                "account_code": line.account.code,
                "account_name": line.account.name,
                "description": line.description,
                "debit": f"{line.debit:.2f}",
                "credit": f"{line.credit:.2f}",
            } for line in lines],
        })


class AccountLedgerView(TenantReportView):
    def get(self, request, tenant_id, account_id):
        tenant = self.get_tenant()
        account = get_object_or_404(Account, pk=account_id, tenant=tenant)
        start, end = report_dates(request)
        all_lines = posted_lines(tenant, end=end).filter(account=account)
        opening = ZERO
        if start:
            prior = all_lines.filter(entry__entry_date__lt=start).aggregate(
                debit=Sum("debit"), credit=Sum("credit")
            )
            opening = (prior["debit"] or ZERO) - (prior["credit"] or ZERO)
            all_lines = all_lines.filter(entry__entry_date__gte=start)
        running = opening
        rows = []
        for line in all_lines:
            running += line.debit - line.credit
            rows.append({
                "entry_id": line.entry_id,
                "entry_number": line.entry.entry_number,
                "entry_date": line.entry.entry_date.isoformat(),
                "narration": line.entry.narration,
                "description": line.description,
                "debit": f"{line.debit:.2f}",
                "credit": f"{line.credit:.2f}",
                "running_balance": f"{running:.2f}",
            })
        return Response({
            "account_id": account.id,
            "account_code": account.code,
            "account_name": account.name,
            "start_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else None,
            "opening_balance_debit_positive": f"{opening:.2f}",
            "closing_balance_debit_positive": f"{running:.2f}",
            "entries": rows,
        })


class ProfitAndLossView(TenantReportView):
    def get(self, request, tenant_id):
        start, end = report_dates(request)
        tenant = self.get_tenant()
        income = account_totals(tenant, AccountGroup.AccountType.INCOME, end, start)
        expenses = account_totals(tenant, AccountGroup.AccountType.EXPENSE, end, start)
        income_rows = [{
            "account_id": row["account_id"], "code": row["account__code"],
            "name": row["account__name"],
            "amount": f"{((row['credit_total'] or ZERO) - (row['debit_total'] or ZERO)):.2f}",
        } for row in income]
        expense_rows = [{
            "account_id": row["account_id"], "code": row["account__code"],
            "name": row["account__name"],
            "amount": f"{((row['debit_total'] or ZERO) - (row['credit_total'] or ZERO)):.2f}",
        } for row in expenses]
        total_income = sum((Decimal(row["amount"]) for row in income_rows), ZERO)
        total_expenses = sum((Decimal(row["amount"]) for row in expense_rows), ZERO)
        return Response({
            "start_date": start.isoformat() if start else None,
            "end_date": end.isoformat() if end else None,
            "income": income_rows,
            "total_income": f"{total_income:.2f}",
            "expenses": expense_rows,
            "total_expenses": f"{total_expenses:.2f}",
            "net_profit": f"{(total_income - total_expenses):.2f}",
        })


class BalanceSheetView(TenantReportView):
    def get(self, request, tenant_id):
        tenant = self.get_tenant()
        _, end = report_dates(request)
        if not end:
            raise ValidationError("end_date is required for the Balance Sheet (as-of date).")
        assets = account_totals(tenant, AccountGroup.AccountType.ASSET, end=end)
        liabilities = account_totals(tenant, AccountGroup.AccountType.LIABILITY, end=end)
        equity = account_totals(tenant, AccountGroup.AccountType.EQUITY, end=end)
        income = account_totals(tenant, AccountGroup.AccountType.INCOME, end=end)
        expenses = account_totals(tenant, AccountGroup.AccountType.EXPENSE, end=end)

        def rows_for(items, normal_credit=False):
            result = []
            for item in items:
                debit = item["debit_total"] or ZERO
                credit = item["credit_total"] or ZERO
                balance = credit - debit if normal_credit else debit - credit
                result.append({
                    "account_id": item["account_id"], "code": item["account__code"],
                    "name": item["account__name"], "balance": f"{balance:.2f}",
                })
            return result

        asset_rows = rows_for(assets)
        liability_rows = rows_for(liabilities, True)
        equity_rows = rows_for(equity, True)
        accumulated_income = sum(((x["credit_total"] or ZERO) - (x["debit_total"] or ZERO) for x in income), ZERO)
        accumulated_expenses = sum(((x["debit_total"] or ZERO) - (x["credit_total"] or ZERO) for x in expenses), ZERO)
        current_earnings = accumulated_income - accumulated_expenses
        total_assets = sum((Decimal(x["balance"]) for x in asset_rows), ZERO)
        total_liabilities = sum((Decimal(x["balance"]) for x in liability_rows), ZERO)
        total_equity = sum((Decimal(x["balance"]) for x in equity_rows), ZERO)
        total_liabilities_equity = total_liabilities + total_equity + current_earnings
        return Response({
            "as_of_date": end.isoformat(),
            "assets": asset_rows, "total_assets": f"{total_assets:.2f}",
            "liabilities": liability_rows, "total_liabilities": f"{total_liabilities:.2f}",
            "equity": equity_rows, "total_equity": f"{total_equity:.2f}",
            "current_and_accumulated_earnings": f"{current_earnings:.2f}",
            "total_liabilities_and_equity": f"{total_liabilities_equity:.2f}",
            "is_balanced": total_assets == total_liabilities_equity,
        })


class CashFlowStatementView(TenantReportView):
    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for the Cash Flow Statement.")
        tenant = self.get_tenant()
        cash_accounts = Account.objects.filter(tenant=tenant, is_active=True, is_cash_account=True)
        cash_ids = list(cash_accounts.values_list("id", flat=True))
        if not cash_ids:
            raise ValidationError("Mark at least one Chart of Accounts record as a cash/bank account first.")

        opening_qs = JournalLine.objects.filter(
            entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
            account_id__in=cash_ids, entry__entry_date__lt=start,
        ).aggregate(debit=Sum("debit"), credit=Sum("credit"))
        opening = (opening_qs["debit"] or ZERO) - (opening_qs["credit"] or ZERO)

        grouped = defaultdict(lambda: ZERO)
        unclassified = ZERO
        period_entries = JournalEntry.objects.filter(
            tenant=tenant, status=JournalEntry.Status.POSTED,
            entry_date__gte=start, entry_date__lte=end,
        ).prefetch_related("lines__account")
        for entry in period_entries:
            lines = list(entry.lines.all())
            cash_delta = sum(((line.debit - line.credit) for line in lines if line.account_id in cash_ids), ZERO)
            if cash_delta == ZERO:
                continue
            counterpart_categories = [
                line.account.cash_flow_category
                for line in lines if line.account_id not in cash_ids
            ]
            categories = set(counterpart_categories)
            if counterpart_categories and len(categories) == 1 and None not in categories:
                grouped[next(iter(categories))] += cash_delta
            else:
                unclassified += cash_delta

        operating = grouped["operating"]
        investing = grouped["investing"]
        financing = grouped["financing"]
        net_change = operating + investing + financing + unclassified
        closing = opening + net_change
        return Response({
            "start_date": start.isoformat(), "end_date": end.isoformat(),
            "opening_cash_and_bank": f"{opening:.2f}",
            "operating_cash_flow": f"{operating:.2f}",
            "investing_cash_flow": f"{investing:.2f}",
            "financing_cash_flow": f"{financing:.2f}",
            "unclassified_cash_flow": f"{unclassified:.2f}",
            "net_change_in_cash": f"{net_change:.2f}",
            "closing_cash_and_bank": f"{closing:.2f}",
            "classification_note": "Cash movement is assigned when all non-cash journal lines share one cash-flow category. Mixed or untagged counterpart lines are reported as unclassified.",
        })


class CashFlowTrendView(TenantReportView):
    """Return a bounded monthly cash-flow series using the cash-flow statement rules."""
    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for the monthly Cash Flow Trend.")
        month_cursor = start.replace(day=1)
        last_month = end.replace(day=1)
        month_count = (last_month.year - month_cursor.year) * 12 + last_month.month - month_cursor.month + 1
        if month_count > 24:
            raise ValidationError("Monthly Cash Flow Trend is limited to 24 calendar months.")
        tenant = self.get_tenant()
        cash_ids = list(Account.objects.filter(
            tenant=tenant, is_active=True, is_cash_account=True,
        ).values_list("id", flat=True))
        if not cash_ids:
            raise ValidationError("Mark at least one Chart of Accounts record as a cash/bank account first.")
        opening_data = JournalLine.objects.filter(
            entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
            account_id__in=cash_ids, entry__entry_date__lt=start,
        ).aggregate(debit=Sum("debit"), credit=Sum("credit"))
        running_cash = (opening_data["debit"] or ZERO) - (opening_data["credit"] or ZERO)
        entries = JournalEntry.objects.filter(
            tenant=tenant, status=JournalEntry.Status.POSTED,
            entry_date__gte=start, entry_date__lte=end,
        ).prefetch_related("lines__account").order_by("entry_date", "id")
        by_month = defaultdict(lambda: {
            "operating": ZERO, "investing": ZERO, "financing": ZERO, "unclassified": ZERO,
        })
        for entry in entries:
            lines = list(entry.lines.all())
            cash_delta = sum(
                (line.debit - line.credit for line in lines if line.account_id in cash_ids), ZERO,
            )
            if cash_delta == ZERO:
                continue
            counterpart_categories = [
                line.account.cash_flow_category
                for line in lines if line.account_id not in cash_ids
            ]
            categories = set(counterpart_categories)
            key = next(iter(categories)) if counterpart_categories and len(categories) == 1 and None not in categories else "unclassified"
            by_month[entry.entry_date.replace(day=1)][key] += cash_delta
        periods = []
        while month_cursor <= last_month:
            month_end = (month_cursor.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            covered_start = max(start, month_cursor)
            covered_end = min(end, month_end)
            amounts = by_month[month_cursor]
            operating = amounts["operating"]
            investing = amounts["investing"]
            financing = amounts["financing"]
            unclassified = amounts["unclassified"]
            net_change = operating + investing + financing + unclassified
            closing_cash = running_cash + net_change
            periods.append({
                "label": month_cursor.strftime("%b %Y"),
                "start_date": covered_start.isoformat(),
                "end_date": covered_end.isoformat(),
                "opening_cash_and_bank": f"{running_cash:.2f}",
                "operating_cash_flow": f"{operating:.2f}",
                "investing_cash_flow": f"{investing:.2f}",
                "financing_cash_flow": f"{financing:.2f}",
                "unclassified_cash_flow": f"{unclassified:.2f}",
                "net_change_in_cash": f"{net_change:.2f}",
                "closing_cash_and_bank": f"{closing_cash:.2f}",
            })
            running_cash = closing_cash
            month_cursor = (month_cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        return Response({
            "start_date": start.isoformat(), "end_date": end.isoformat(),
            "period_count": len(periods), "periods": periods,
            "classification_note": "Cash movement is assigned when all non-cash journal lines share one cash-flow category. Mixed or untagged counterpart lines are reported as unclassified.",
            "posted_entries_only": True,
        })



class TrialBalanceMovementView(TenantReportView):
    """Show opening balances, period movements and closing balances for each active account."""
    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for the Trial Balance movement report.")
        tenant = self.get_tenant()
        accounts = Account.objects.filter(tenant=tenant, is_active=True).order_by('code')
        rows = []
        totals = {key: ZERO for key in ('opening_debit', 'opening_credit', 'period_debit', 'period_credit', 'closing_debit', 'closing_credit')}
        for account in accounts:
            opening_data = JournalLine.objects.filter(account=account, entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED, entry__entry_date__lt=start).aggregate(debit=Sum('debit'), credit=Sum('credit'))
            period_data = JournalLine.objects.filter(account=account, entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED, entry__entry_date__gte=start, entry__entry_date__lte=end).aggregate(debit=Sum('debit'), credit=Sum('credit'))
            opening_net = (opening_data['debit'] or ZERO) - (opening_data['credit'] or ZERO)
            period_debit = period_data['debit'] or ZERO
            period_credit = period_data['credit'] or ZERO
            closing_net = opening_net + period_debit - period_credit
            opening_debit, opening_credit = max(opening_net, ZERO), max(-opening_net, ZERO)
            closing_debit, closing_credit = max(closing_net, ZERO), max(-closing_net, ZERO)
            values = {'opening_debit': opening_debit, 'opening_credit': opening_credit, 'period_debit': period_debit, 'period_credit': period_credit, 'closing_debit': closing_debit, 'closing_credit': closing_credit}
            for key, value in values.items():
                totals[key] += value
            rows.append({
                'account_id': account.id, 'account_code': account.code, 'account_name': account.name, 'account_type': account.account_type,
                **{key: f'{value:.2f}' for key, value in values.items()},
            })
        return Response({
            'start_date': start.isoformat(), 'end_date': end.isoformat(),
            'accounts': rows, **{key: f'{value:.2f}' for key, value in totals.items()},
            'opening_is_balanced': totals['opening_debit'] == totals['opening_credit'],
            'period_is_balanced': totals['period_debit'] == totals['period_credit'],
            'closing_is_balanced': totals['closing_debit'] == totals['closing_credit'],
            'posted_entries_only': True,
        })


class ComparativeTrialBalanceView(TenantReportView):
    """Compare cumulative trial-balance balances at the selected period end and prior day."""
    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for comparative Trial Balance.")
        if start > end:
            raise ValidationError({"start_date": "start_date cannot be after end_date."})
        from datetime import timedelta
        tenant = self.get_tenant()
        previous_date = start - timedelta(days=1)

        def balances(as_of):
            result = {}
            for item in account_totals(tenant, end=as_of):
                debit = item["debit_total"] or ZERO
                credit = item["credit_total"] or ZERO
                result[item["account_id"]] = {
                    "account_id": item["account_id"], "code": item["account__code"],
                    "name": item["account__name"], "category": item["account__account_type"],
                    "balance": debit - credit,
                }
            return result

        current, previous = balances(end), balances(previous_date)
        def metric(now, before):
            variance = now - before
            percent = variance / abs(before) * Decimal("100") if before != ZERO else None
            return {"current": f"{now:.2f}", "previous": f"{before:.2f}",
                    "variance": f"{variance:.2f}",
                    "variance_percent": f"{percent:.2f}" if percent is not None else None}
        accounts = []
        for account_id in sorted(set(current) | set(previous), key=lambda key: (current.get(key) or previous[key])["code"]):
            row = current.get(account_id) or previous[account_id]
            now = current.get(account_id, {}).get("balance", ZERO)
            before = previous.get(account_id, {}).get("balance", ZERO)
            accounts.append({"account_id": account_id, "code": row["code"], "name": row["name"],
                             "category": row["category"], **metric(now, before)})
        def totals(data):
            debit = sum((max(row["balance"], ZERO) for row in data.values()), ZERO)
            credit = sum((max(-row["balance"], ZERO) for row in data.values()), ZERO)
            return {"debit": f"{debit:.2f}", "credit": f"{credit:.2f}", "is_balanced": debit == credit}
        return Response({
            "current_period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "current_as_of_date": end.isoformat(), "previous_as_of_date": previous_date.isoformat(),
            "previous_period": {"start_date": previous_date.isoformat(), "end_date": previous_date.isoformat()},
            "current_totals": totals(current), "previous_totals": totals(previous),
            "accounts": accounts,
            "percentage_note": "Variance percentage is unavailable when the previous-period balance is zero.",
            "posted_entries_only": True,
        })


class ComparativeCashFlowView(TenantReportView):
    """Compare a selected cash-flow period with the preceding equal-length period."""

    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for comparative Cash Flow.")
        tenant = self.get_tenant()
        from datetime import timedelta
        period_days = (end - start).days + 1
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=period_days - 1)
        cash_ids = list(Account.objects.filter(tenant=tenant, is_active=True, is_cash_account=True).values_list('id', flat=True))
        if not cash_ids:
            raise ValidationError("Mark at least one Chart of Accounts record as a cash/bank account first.")

        def values_for(period_start, period_end):
            opening_data = JournalLine.objects.filter(
                entry__tenant=tenant, entry__status=JournalEntry.Status.POSTED,
                account_id__in=cash_ids, entry__entry_date__lt=period_start,
            ).aggregate(debit=Sum('debit'), credit=Sum('credit'))
            opening = (opening_data['debit'] or ZERO) - (opening_data['credit'] or ZERO)
            grouped = defaultdict(lambda: ZERO)
            unclassified = ZERO
            entries = JournalEntry.objects.filter(
                tenant=tenant, status=JournalEntry.Status.POSTED,
                entry_date__gte=period_start, entry_date__lte=period_end,
            ).prefetch_related('lines__account')
            for entry in entries:
                lines = list(entry.lines.all())
                cash_delta = sum((line.debit - line.credit for line in lines if line.account_id in cash_ids), ZERO)
                if cash_delta == ZERO:
                    continue
                counterpart_categories = [line.account.cash_flow_category for line in lines if line.account_id not in cash_ids]
                categories = set(counterpart_categories)
                if counterpart_categories and len(categories) == 1 and None not in categories:
                    grouped[next(iter(categories))] += cash_delta
                else:
                    unclassified += cash_delta
            operating, investing, financing = grouped['operating'], grouped['investing'], grouped['financing']
            net = operating + investing + financing + unclassified
            return {
                'opening_cash_and_bank': opening, 'operating_cash_flow': operating,
                'investing_cash_flow': investing, 'financing_cash_flow': financing,
                'unclassified_cash_flow': unclassified, 'net_change_in_cash': net,
                'closing_cash_and_bank': opening + net,
            }

        current, previous = values_for(start, end), values_for(previous_start, previous_end)
        def metric(now, before):
            variance = now - before
            percent = variance / abs(before) * Decimal('100') if before != ZERO else None
            return {'current': f'{now:.2f}', 'previous': f'{before:.2f}', 'variance': f'{variance:.2f}', 'variance_percent': f'{percent:.2f}' if percent is not None else None}
        labels = ('opening_cash_and_bank', 'operating_cash_flow', 'investing_cash_flow', 'financing_cash_flow', 'unclassified_cash_flow', 'net_change_in_cash', 'closing_cash_and_bank')
        return Response({
            'current_period': {'start_date': start.isoformat(), 'end_date': end.isoformat()},
            'previous_period': {'start_date': previous_start.isoformat(), 'end_date': previous_end.isoformat()},
            'metrics': {label: metric(current[label], previous[label]) for label in labels},
            'percentage_note': 'Variance percentage is unavailable when the previous-period amount is zero.',
            'classification_note': 'Mixed or untagged counterpart lines are reported as unclassified.',
        })


def financial_kpi_payload(tenant, start, end):
    income_rows = account_totals(tenant, AccountGroup.AccountType.INCOME, end=end, start=start)
    expense_rows = account_totals(tenant, AccountGroup.AccountType.EXPENSE, end=end, start=start)
    income = sum(((row["credit_total"] or ZERO) - (row["debit_total"] or ZERO) for row in income_rows), ZERO)
    expenses = sum(((row["debit_total"] or ZERO) - (row["credit_total"] or ZERO) for row in expense_rows), ZERO)
    net_profit = income - expenses

    def balance_at(account_type, as_of):
        rows = account_totals(tenant, account_type, end=as_of)
        total = ZERO
        for row in rows:
            debit, credit = row["debit_total"] or ZERO, row["credit_total"] or ZERO
            total += (credit - debit) if account_type in (
                AccountGroup.AccountType.LIABILITY, AccountGroup.AccountType.EQUITY
            ) else (debit - credit)
        return total

    assets_opening = balance_at(AccountGroup.AccountType.ASSET, start - timedelta(days=1))
    assets_closing = balance_at(AccountGroup.AccountType.ASSET, end)
    liabilities = balance_at(AccountGroup.AccountType.LIABILITY, end)
    equity = balance_at(AccountGroup.AccountType.EQUITY, end)
    equity_including_earnings = equity + (balance_at(AccountGroup.AccountType.INCOME, end) * -1) - balance_at(AccountGroup.AccountType.EXPENSE, end)

    def ratio(numerator, denominator):
        if denominator == ZERO:
            return None
        return f"{(numerator / denominator * Decimal('100')):.2f}"

    average_assets = (assets_opening + assets_closing) / Decimal("2")
    metrics = {
        "net_profit_margin": {"value_percent": ratio(net_profit, income), "numerator": f"{net_profit:.2f}", "denominator": f"{income:.2f}", "formula": "Net profit / total income × 100"},
        "expense_to_income": {"value_percent": ratio(expenses, income), "numerator": f"{expenses:.2f}", "denominator": f"{income:.2f}", "formula": "Total expenses / total income × 100"},
        "liabilities_to_assets": {"value_percent": ratio(liabilities, assets_closing), "numerator": f"{liabilities:.2f}", "denominator": f"{assets_closing:.2f}", "formula": "Total liabilities / closing total assets × 100"},
        "equity_to_assets": {"value_percent": ratio(equity_including_earnings, assets_closing), "numerator": f"{equity_including_earnings:.2f}", "denominator": f"{assets_closing:.2f}", "formula": "Equity including current and accumulated earnings / closing total assets × 100"},
        "return_on_average_assets": {"value_percent": ratio(net_profit, average_assets), "numerator": f"{net_profit:.2f}", "denominator": f"{average_assets:.2f}", "formula": "Period net profit / average opening and closing total assets × 100"},
    }
    return {
        "period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
        "totals": {
            "income": f"{income:.2f}", "expenses": f"{expenses:.2f}", "net_profit": f"{net_profit:.2f}",
            "opening_assets": f"{assets_opening:.2f}", "closing_assets": f"{assets_closing:.2f}",
            "liabilities": f"{liabilities:.2f}", "equity_including_earnings": f"{equity_including_earnings:.2f}",
        },
        "metrics": metrics,
        "notes": [
            "Only posted journal entries for the active tenant are included.",
            "A ratio is null when its denominator is zero.",
            "These management indicators do not infer current/non-current classifications or statutory accounting ratios.",
        ],
    }


class FinancialKpiRatiosView(TenantReportView):
    """Provide transparent, posted-entry financial ratios for a selected period."""

    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for financial KPI ratios.")
        return Response(financial_kpi_payload(self.get_tenant(), start, end))


class ComparativeFinancialKpiRatiosView(TenantReportView):
    """Compare KPI percentages with the immediately preceding equal-length period."""

    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for comparative financial KPI ratios.")
        tenant = self.get_tenant()
        period_days = (end - start).days + 1
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=period_days - 1)
        current = financial_kpi_payload(tenant, start, end)
        previous = financial_kpi_payload(tenant, previous_start, previous_end)
        metrics = {}
        for key, metric in current["metrics"].items():
            current_value = metric["value_percent"]
            previous_value = previous["metrics"][key]["value_percent"]
            if current_value is None or previous_value is None:
                variance = variance_percent = None
            else:
                current_decimal, previous_decimal = Decimal(current_value), Decimal(previous_value)
                variance = f"{current_decimal - previous_decimal:.2f}"
                variance_percent = (
                    f"{((current_decimal - previous_decimal) / abs(previous_decimal) * Decimal('100')):.2f}"
                    if previous_decimal != ZERO else None
                )
            metrics[key] = {
                "current": current_value, "previous": previous_value,
                "variance": variance, "variance_percent": variance_percent,
                "formula": metric["formula"],
            }
        return Response({
            "current_period": current["period"], "previous_period": previous["period"],
            "metrics": metrics,
            "percentage_note": "Variance is shown in percentage points; variance percentage is N/A when the previous ratio is zero or either ratio is unavailable.",
            "notes": current["notes"],
        })


class ComparativeProfitAndLossView(TenantReportView):
    """Compare a selected P&L period with the immediately preceding equal-length period."""

    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for comparative Profit & Loss.")
        tenant = self.get_tenant()
        from datetime import timedelta

        period_days = (end - start).days + 1
        previous_end = start - timedelta(days=1)
        previous_start = previous_end - timedelta(days=period_days - 1)

        def period_values(period_start, period_end):
            income = account_totals(tenant, AccountGroup.AccountType.INCOME, period_end, period_start)
            expenses = account_totals(tenant, AccountGroup.AccountType.EXPENSE, period_end, period_start)
            rows = {}
            for row in income:
                amount = (row["credit_total"] or ZERO) - (row["debit_total"] or ZERO)
                rows[row["account_id"]] = {
                    "account_id": row["account_id"], "code": row["account__code"],
                    "name": row["account__name"], "category": "income", "amount": amount,
                }
            for row in expenses:
                amount = (row["debit_total"] or ZERO) - (row["credit_total"] or ZERO)
                rows[row["account_id"]] = {
                    "account_id": row["account_id"], "code": row["account__code"],
                    "name": row["account__name"], "category": "expense", "amount": amount,
                }
            total_income = sum((r["amount"] for r in rows.values() if r["category"] == "income"), ZERO)
            total_expenses = sum((r["amount"] for r in rows.values() if r["category"] == "expense"), ZERO)
            return rows, total_income, total_expenses, total_income - total_expenses

        current, current_income, current_expenses, current_profit = period_values(start, end)
        previous, previous_income, previous_expenses, previous_profit = period_values(previous_start, previous_end)

        def comparison(current_value, previous_value):
            variance = current_value - previous_value
            percentage = (variance / abs(previous_value) * Decimal("100")) if previous_value != ZERO else None
            return {
                "current": f"{current_value:.2f}",
                "previous": f"{previous_value:.2f}",
                "variance": f"{variance:.2f}",
                "variance_percent": f"{percentage:.2f}" if percentage is not None else None,
            }

        rows = []
        for account_id in sorted(set(current) | set(previous), key=lambda key: (current.get(key) or previous[key])["code"]):
            current_row = current.get(account_id) or previous[account_id]
            previous_row = previous.get(account_id) or current[account_id]
            current_amount = current.get(account_id, {}).get("amount", ZERO)
            previous_amount = previous.get(account_id, {}).get("amount", ZERO)
            rows.append({
                "account_id": account_id, "code": current_row["code"], "name": current_row["name"],
                "category": current_row["category"], **comparison(current_amount, previous_amount),
            })

        return Response({
            "current_period": {"start_date": start.isoformat(), "end_date": end.isoformat()},
            "previous_period": {"start_date": previous_start.isoformat(), "end_date": previous_end.isoformat()},
            "income": comparison(current_income, previous_income),
            "expenses": comparison(current_expenses, previous_expenses),
            "net_profit": comparison(current_profit, previous_profit),
            "accounts": rows,
            "percentage_note": "Variance percentage is unavailable when the previous-period amount is zero.",
        })


class ComparativeBalanceSheetView(TenantReportView):
    """Compare balance sheet balances at the selected date and same date one year earlier."""

    def get(self, request, tenant_id):
        tenant = self.get_tenant()
        raw = request.query_params.get("as_of_date", "").strip()
        try:
            current_date = date.fromisoformat(raw) if raw else None
        except ValueError:
            raise ValidationError("as_of_date must be a valid calendar date in YYYY-MM-DD format.")
        if not current_date or current_date.isoformat() != raw:
            raise ValidationError("A valid as_of_date in YYYY-MM-DD format is required.")
        try:
            previous_date = current_date.replace(year=current_date.year - 1)
        except ValueError:
            previous_date = current_date.replace(year=current_date.year - 1, day=28)

        def balances_at(as_of):
            result = {}
            for account_type, normal_credit in [
                (AccountGroup.AccountType.ASSET, False),
                (AccountGroup.AccountType.LIABILITY, True),
                (AccountGroup.AccountType.EQUITY, True),
            ]:
                for item in account_totals(tenant, account_type, end=as_of):
                    debit = item["debit_total"] or ZERO
                    credit = item["credit_total"] or ZERO
                    amount = credit - debit if normal_credit else debit - credit
                    result[item["account_id"]] = {
                        "account_id": item["account_id"], "code": item["account__code"],
                        "name": item["account__name"], "category": account_type,
                        "balance": amount,
                    }
            return result

        current = balances_at(current_date)
        previous = balances_at(previous_date)

        def metric(now, before):
            variance = now - before
            percent = variance / abs(before) * Decimal("100") if before != ZERO else None
            return {
                "current": f"{now:.2f}", "previous": f"{before:.2f}",
                "variance": f"{variance:.2f}",
                "variance_percent": f"{percent:.2f}" if percent is not None else None,
            }

        accounts = []
        for account_id in sorted(set(current) | set(previous), key=lambda key: (current.get(key) or previous[key])["code"]):
            row = current.get(account_id) or previous[account_id]
            now = current.get(account_id, {}).get("balance", ZERO)
            before = previous.get(account_id, {}).get("balance", ZERO)
            accounts.append({
                "account_id": account_id, "code": row["code"], "name": row["name"],
                "category": row["category"], **metric(now, before),
            })

        def category_total(data, category):
            return sum((row["balance"] for row in data.values() if row["category"] == category), ZERO)

        totals = {}
        for label, category in [
            ("assets", AccountGroup.AccountType.ASSET),
            ("liabilities", AccountGroup.AccountType.LIABILITY),
            ("equity", AccountGroup.AccountType.EQUITY),
        ]:
            totals[label] = metric(category_total(current, category), category_total(previous, category))

        return Response({
            "current_as_of_date": current_date.isoformat(),
            "previous_as_of_date": previous_date.isoformat(),
            "assets": totals["assets"], "liabilities": totals["liabilities"],
            "equity": totals["equity"], "accounts": accounts,
            "percentage_note": "Variance percentage is unavailable when the previous-year balance is zero.",
        })


class FinancialKpiTrendView(TenantReportView):
    """Return monthly KPI snapshots for a bounded date range."""
    MAX_MONTHS = 24

    def get(self, request, tenant_id):
        start, end = report_dates(request)
        if not start or not end:
            raise ValidationError("Both start_date and end_date are required for financial KPI trends.")
        month_count = (end.year - start.year) * 12 + end.month - start.month + 1
        if month_count > self.MAX_MONTHS:
            raise ValidationError("Financial KPI trends are limited to 24 calendar months.")
        tenant = self.get_tenant()
        periods = []
        cursor_year, cursor_month = start.year, start.month
        while (cursor_year, cursor_month) <= (end.year, end.month):
            month_start = date(cursor_year, cursor_month, 1)
            if cursor_month == 12:
                next_month = date(cursor_year + 1, 1, 1)
            else:
                next_month = date(cursor_year, cursor_month + 1, 1)
            month_end = next_month - timedelta(days=1)
            period_start = max(start, month_start)
            period_end = min(end, month_end)
            payload = financial_kpi_payload(tenant, period_start, period_end)
            periods.append({
                "label": month_start.strftime("%b %Y"),
                "start_date": period_start.isoformat(),
                "end_date": period_end.isoformat(),
                "metrics": {key: value["value_percent"] for key, value in payload["metrics"].items()},
                "income": payload["totals"]["income"],
                "expenses": payload["totals"]["expenses"],
                "net_profit": payload["totals"]["net_profit"],
            })
            cursor_year, cursor_month = (cursor_year + 1, 1) if cursor_month == 12 else (cursor_year, cursor_month + 1)
        return Response({
            "start_date": start.isoformat(), "end_date": end.isoformat(),
            "period_count": len(periods), "periods": periods,
            "notes": [
                "Each point is calculated for the portion of its calendar month inside the selected date range.",
                "Balance-sheet ratios use each period's closing balances; return on average assets uses opening and closing assets for that period.",
                "Only posted entries for the active tenant are included. These are management indicators, not statutory ratios.",
            ],
        })
