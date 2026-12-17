from django.urls import path
from .reports import FinancialKpiRatiosView, ComparativeTrialBalanceView, TrialBalanceMovementView, ComparativeCashFlowView, ComparativeBalanceSheetView, ComparativeProfitAndLossView, AccountLedgerView, BalanceSheetView, CashFlowStatementView, GeneralLedgerView, ProfitAndLossView
from .operations import ComparativeFinancialReportsExportView, ComparativeTrialBalanceExportView, TrialBalanceMovementExportView, FinancialStatementsDocumentExportView, GeneralLedgerDocumentExportView, AccountLedgerDocumentExportView, AccountLedgerExportView, GeneralLedgerExportView, AccountingAuditTrailExportView, AccountingAuditTrailView, FiscalYearCloseView, OpeningBalanceView, ReverseJournalView, TrialBalanceExportView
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
    path("accounts/<int:account_id>/ledger/export/", AccountLedgerExportView.as_view(), name="account-ledger-export"),
    path("accounts/<int:account_id>/ledger/document-export/", AccountLedgerDocumentExportView.as_view(), name="account-ledger-document-export"),
    path("general-ledger/export/", GeneralLedgerExportView.as_view(), name="general-ledger-export"),
    path("general-ledger/document-export/", GeneralLedgerDocumentExportView.as_view(), name="general-ledger-document-export"),
    path("trial-balance/export/", TrialBalanceExportView.as_view(), name="trial-balance-export"),
    path("reports/trial-balance-movement/export/", TrialBalanceMovementExportView.as_view(), name="trial-balance-movement-export"),
    path("reports/comparative-trial-balance/export/", ComparativeTrialBalanceExportView.as_view(), name="comparative-trial-balance-export"),
    path("reports/comparative-financial-reports/export/", ComparativeFinancialReportsExportView.as_view(), name="comparative-financial-reports-export"),
    path("trial-balance/", TrialBalanceView.as_view(), name="trial-balance"),
    path("opening-balances/", OpeningBalanceView.as_view(), name="opening-balances"),
    path("fiscal-years/<int:fiscal_year_id>/close/", FiscalYearCloseView.as_view(), name="fiscal-year-close"),
    path("journals/<int:entry_id>/reverse/", ReverseJournalView.as_view(), name="journal-reverse"),
    path("audit-trail/export/", AccountingAuditTrailExportView.as_view(), name="accounting-audit-trail-export"),
    path("audit-trail/", AccountingAuditTrailView.as_view(), name="accounting-audit-trail"),
    path("general-ledger/", GeneralLedgerView.as_view(), name="general-ledger"),
    path("accounts/<int:account_id>/ledger/", AccountLedgerView.as_view(), name="account-ledger"),
    path("reports/financial-kpi-ratios/", FinancialKpiRatiosView.as_view(), name="financial-kpi-ratios"),
    path("reports/profit-and-loss/", ProfitAndLossView.as_view(), name="profit-and-loss"),
    path("reports/comparative-profit-and-loss/", ComparativeProfitAndLossView.as_view(), name="comparative-profit-and-loss"),
    path("reports/comparative-balance-sheet/", ComparativeBalanceSheetView.as_view(), name="comparative-balance-sheet"),
    path("reports/comparative-cash-flow/", ComparativeCashFlowView.as_view(), name="comparative-cash-flow"),
    path("reports/comparative-trial-balance/", ComparativeTrialBalanceView.as_view(), name="comparative-trial-balance"),
    path("reports/trial-balance-movement/", TrialBalanceMovementView.as_view(), name="trial-balance-movement"),
    path("reports/balance-sheet/", BalanceSheetView.as_view(), name="balance-sheet"),
    path("reports/cash-flow/", CashFlowStatementView.as_view(), name="cash-flow-statement"),
    path("reports/document-export/", FinancialStatementsDocumentExportView.as_view(), name="financial-statements-document-export"),
    path("journals/<int:entry_id>/", JournalEntryDetailView.as_view(), name="journal-entry-detail"),
    path("journals/<int:entry_id>/post/", JournalEntryPostView.as_view(), name="journal-entry-post"),
]
