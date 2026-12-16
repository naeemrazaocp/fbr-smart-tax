from django.urls import path
from .views import (
    BankStatementLineMatchView,
    BankStatementDashboardView,
    BankStatementLineSuggestionsView,
    BankStatementCsvImportView,
    BankStatementLinesView,
    BankStatementListCreateView,
    BankStatementReconcileView,
    CashBankAccountListCreateView,
    CustomerReceiptListCreateView,
    CustomerReceiptPostView,
    SupplierPaymentListCreateView,
    SupplierPaymentPostView,
    ReceivablesAgingView,
    PayablesAgingView,
)

urlpatterns = [
    path("bank-statements/", BankStatementListCreateView.as_view(), name="treasury-bank-statements"),
    path("bank-statements/dashboard/", BankStatementDashboardView.as_view(), name="treasury-bank-statement-dashboard"),
    path("bank-statements/<int:statement_id>/import-csv/", BankStatementCsvImportView.as_view(), name="treasury-bank-statement-import-csv"),
    path("bank-statements/<int:statement_id>/lines/", BankStatementLinesView.as_view(), name="treasury-bank-statement-lines"),
    path("bank-statements/<int:statement_id>/lines/<int:line_id>/suggestions/", BankStatementLineSuggestionsView.as_view(), name="treasury-bank-statement-line-suggestions"),
    path("bank-statements/<int:statement_id>/lines/<int:line_id>/match/", BankStatementLineMatchView.as_view(), name="treasury-bank-statement-line-match"),
    path("bank-statements/<int:statement_id>/reconcile/", BankStatementReconcileView.as_view(), name="treasury-bank-statement-reconcile"),
    path("reports/receivables-aging/", ReceivablesAgingView.as_view(), name="treasury-receivables-aging"),
    path("reports/payables-aging/", PayablesAgingView.as_view(), name="treasury-payables-aging"),
    path("cash-bank-accounts/", CashBankAccountListCreateView.as_view(), name="treasury-cash-bank-accounts"),
    path("customer-receipts/", CustomerReceiptListCreateView.as_view(), name="treasury-customer-receipts"),
    path("customer-receipts/<int:receipt_id>/post/", CustomerReceiptPostView.as_view(), name="treasury-customer-receipt-post"),
    path("supplier-payments/", SupplierPaymentListCreateView.as_view(), name="treasury-supplier-payments"),
    path("supplier-payments/<int:payment_id>/post/", SupplierPaymentPostView.as_view(), name="treasury-supplier-payment-post"),
]
