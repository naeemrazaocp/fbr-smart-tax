from django.urls import path
from .views import CashBankAccountListCreateView, CustomerReceiptListCreateView, CustomerReceiptPostView, SupplierPaymentListCreateView, SupplierPaymentPostView

urlpatterns = [
    path("cash-bank-accounts/", CashBankAccountListCreateView.as_view(), name="treasury-cash-bank-accounts"),
    path("customer-receipts/", CustomerReceiptListCreateView.as_view(), name="treasury-customer-receipts"),
    path("customer-receipts/<int:receipt_id>/post/", CustomerReceiptPostView.as_view(), name="treasury-customer-receipt-post"),
    path("supplier-payments/", SupplierPaymentListCreateView.as_view(), name="treasury-supplier-payments"),
    path("supplier-payments/<int:payment_id>/post/", SupplierPaymentPostView.as_view(), name="treasury-supplier-payment-post"),
]
