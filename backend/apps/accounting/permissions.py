from rest_framework.permissions import BasePermission
from apps.tenants.models import Membership, Tenant


class IsActiveAccountingMember(BasePermission):
    message = "You do not have access to this tenant's accounting records."

    def has_permission(self, request, view):
        tenant_id = view.kwargs.get("tenant_id")
        return bool(
            tenant_id and request.user and request.user.is_authenticated
            and Membership.objects.filter(
                tenant_id=tenant_id, user=request.user, is_active=True,
                tenant__status=Tenant.Status.ACTIVE,
            ).exists()
        )


class CanManageAccounting(BasePermission):
    message = "An Owner, Administrator, or Accountant role is required."

    def has_permission(self, request, view):
        tenant_id = view.kwargs.get("tenant_id")
        return bool(
            tenant_id and request.user and request.user.is_authenticated
            and Membership.objects.filter(
                tenant_id=tenant_id, user=request.user, is_active=True,
                role__in=[Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.ACCOUNTANT],
                tenant__status=Tenant.Status.ACTIVE,
            ).exists()
        )


class CanManageAccountingOrReadOnly(IsActiveAccountingMember):
    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return super().has_permission(request, view)
        return CanManageAccounting().has_permission(request, view)
