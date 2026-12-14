from rest_framework.permissions import BasePermission
from apps.tenants.models import Membership, Tenant


class InventoryAccessPermission(BasePermission):
    message = "You do not have access to this tenant's inventory."

    def has_permission(self, request, view):
        tenant_id = view.kwargs.get("tenant_id")
        if not tenant_id or not request.user or not request.user.is_authenticated:
            return False
        membership = Membership.objects.filter(
            tenant_id=tenant_id,
            user=request.user,
            is_active=True,
            tenant__status=Tenant.Status.ACTIVE,
        )
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return membership.exists()
        return membership.filter(
            role__in=[
                Membership.Role.OWNER,
                Membership.Role.ADMIN,
                Membership.Role.ACCOUNTANT,
                Membership.Role.STAFF,
            ]
        ).exists()

class InventorySetupPermission(InventoryAccessPermission):
    message = "An Owner, Administrator, or Accountant role is required to manage inventory master data."

    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return super().has_permission(request, view)
        tenant_id = view.kwargs.get("tenant_id")
        return bool(
            tenant_id and request.user and request.user.is_authenticated
            and Membership.objects.filter(
                tenant_id=tenant_id,
                user=request.user,
                is_active=True,
                tenant__status=Tenant.Status.ACTIVE,
                role__in=[Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.ACCOUNTANT],
            ).exists()
        )
