from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path


def health_check(request):
    return JsonResponse({"status": "ok", "service": "fbr-smart-tax-api"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/v1/health/", health_check, name="health-check"),
    path("api/v1/auth/", include("apps.accounts.urls")),
    path("api/v1/tenants/", include("apps.tenants.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/accounting/", include("apps.accounting.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/inventory/", include("apps.inventory.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/purchasing/", include("apps.purchasing.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/sales/", include("apps.sales.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/treasury/", include("apps.treasury.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/returns/", include("apps.returns.urls")),
    path("api/v1/tenants/<uuid:tenant_id>/taxation/", include("apps.taxation.urls")),
]
