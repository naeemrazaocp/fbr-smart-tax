from django.urls import path
from .views import TaxAccountMappingListCreateView, TaxCalculateView, TaxCodeListCreateView, TaxRateListCreateView, TaxSummaryReportView

urlpatterns = [
    path("codes/", TaxCodeListCreateView.as_view(), name="tax-codes"),
    path("rates/", TaxRateListCreateView.as_view(), name="tax-rates"),
    path("account-mappings/", TaxAccountMappingListCreateView.as_view(), name="tax-account-mappings"),
    path("calculate/", TaxCalculateView.as_view(), name="tax-calculate"),
    path("reports/summary/", TaxSummaryReportView.as_view(), name="tax-summary-report"),
]
