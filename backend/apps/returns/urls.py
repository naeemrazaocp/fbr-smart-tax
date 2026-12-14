from django.urls import path
from .views import CreditNoteListCreateView, CreditNotePostView, PurchaseReturnListCreateView, PurchaseReturnPostView

urlpatterns = [
    path("credit-notes/", CreditNoteListCreateView.as_view(), name="returns-credit-notes"),
    path("credit-notes/<int:note_id>/post/", CreditNotePostView.as_view(), name="returns-credit-note-post"),
    path("purchase-returns/", PurchaseReturnListCreateView.as_view(), name="returns-purchase-returns"),
    path("purchase-returns/<int:return_id>/post/", PurchaseReturnPostView.as_view(), name="returns-purchase-return-post"),
]
