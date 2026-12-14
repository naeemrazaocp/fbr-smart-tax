from django.urls import path
from .views import CashBankAccountListCreateView, CustomerReceiptListCreateView, CustomerReceiptPostView, SupplierPaymentListCreateView, SupplierPaymentPostView, ReceivablesAgingView, PayablesAgingView

urlpatterns = [
    path("reports/receivables-aging/", ReceivablesAgingView.as_view(), name="treasury-receivables-aging"),
    path("reports/payables-aging/", PayablesAgingView.as_view(), name="treasury-payables-aging"),
    path("cash-bank-accounts/", CashBankAccountListCreateView.as_view(), name="treasury-cash-bank-accounts"),
    path("customer-receipts/", CustomerReceiptListCreateView.as_view(), name="treasury-customer-receipts"),
    path("customer-receipts/<int:receipt_id>/post/", CustomerReceiptPostView.as_view(), name="treasury-customer-receipt-post"),
    path("supplier-payments/", SupplierPaymentListCreateView.as_view(), name="treasury-supplier-payments"),
    path("supplier-payments/<int:payment_id>/post/", SupplierPaymentPostView.as_view(), name="treasury-supplier-payment-post"),
]
