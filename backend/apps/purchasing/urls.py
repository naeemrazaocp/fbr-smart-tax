from django.urls import path
from .views import PurchaseInvoiceListCreateView, PurchaseInvoicePostView, SupplierListCreateView

urlpatterns = [
    path("suppliers/", SupplierListCreateView.as_view(), name="purchasing-suppliers"),
    path("invoices/", PurchaseInvoiceListCreateView.as_view(), name="purchase-invoices"),
    path("invoices/<int:invoice_id>/post/", PurchaseInvoicePostView.as_view(), name="purchase-invoice-post"),
]
