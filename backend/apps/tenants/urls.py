from django.urls import path
from .views import MyTenantsView, TenantCreateView, TenantDetailView

urlpatterns = [
    path("", MyTenantsView.as_view(), name="my-tenants"),
    path("register/", TenantCreateView.as_view(), name="tenant-register"),
    path("<uuid:tenant_id>/", TenantDetailView.as_view(), name="tenant-detail"),
]
