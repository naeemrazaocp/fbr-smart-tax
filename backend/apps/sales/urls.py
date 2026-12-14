from django.urls import path
from .views import CustomerListCreateView, SalesInvoiceListCreateView, SalesInvoicePostView

urlpatterns = [
    path("customers/", CustomerListCreateView.as_view(), name="sales-customers"),
    path("invoices/", SalesInvoiceListCreateView.as_view(), name="sales-invoices"),
    path("invoices/<int:invoice_id>/post/", SalesInvoicePostView.as_view(), name="sales-invoice-post"),
]
