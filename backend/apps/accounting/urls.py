from django.urls import path
from .reports import AccountLedgerView, BalanceSheetView, CashFlowStatementView, GeneralLedgerView, ProfitAndLossView
from .views import (
    AccountGroupListCreateView, AccountListCreateView, AccountingPeriodListCreateView,
    FiscalYearListCreateView, JournalEntryDetailView, JournalEntryListCreateView,
    JournalEntryPostView, TrialBalanceView,
)

urlpatterns = [
    path("account-groups/", AccountGroupListCreateView.as_view(), name="account-groups"),
    path("accounts/", AccountListCreateView.as_view(), name="accounts"),
    path("fiscal-years/", FiscalYearListCreateView.as_view(), name="fiscal-years"),
    path("periods/", AccountingPeriodListCreateView.as_view(), name="accounting-periods"),
    path("journals/", JournalEntryListCreateView.as_view(), name="journal-entries"),
    path("trial-balance/", TrialBalanceView.as_view(), name="trial-balance"),
    path("general-ledger/", GeneralLedgerView.as_view(), name="general-ledger"),
    path("accounts/<int:account_id>/ledger/", AccountLedgerView.as_view(), name="account-ledger"),
    path("reports/profit-and-loss/", ProfitAndLossView.as_view(), name="profit-and-loss"),
    path("reports/balance-sheet/", BalanceSheetView.as_view(), name="balance-sheet"),
    path("reports/cash-flow/", CashFlowStatementView.as_view(), name="cash-flow-statement"),
    path("journals/<int:entry_id>/", JournalEntryDetailView.as_view(), name="journal-entry-detail"),
    path("journals/<int:entry_id>/post/", JournalEntryPostView.as_view(), name="journal-entry-post"),
]
