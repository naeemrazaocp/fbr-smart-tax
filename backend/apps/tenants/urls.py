from django.urls import path
from .views import (
    MyTenantsView,
    TenantCreateView,
    TenantDetailView,
    TenantMemberDetailView,
    TenantMemberListCreateView,
)

urlpatterns = [
    path("", MyTenantsView.as_view(), name="my-tenants"),
    path("register/", TenantCreateView.as_view(), name="tenant-register"),
    path("<uuid:tenant_id>/", TenantDetailView.as_view(), name="tenant-detail"),
    path("<uuid:tenant_id>/members/", TenantMemberListCreateView.as_view(), name="tenant-members"),
    path("<uuid:tenant_id>/members/<int:membership_id>/", TenantMemberDetailView.as_view(), name="tenant-member-detail"),
]
