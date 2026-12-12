from django.urls import path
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
    path("journals/<int:entry_id>/", JournalEntryDetailView.as_view(), name="journal-entry-detail"),
    path("journals/<int:entry_id>/post/", JournalEntryPostView.as_view(), name="journal-entry-post"),
]
