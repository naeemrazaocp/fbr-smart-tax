from rest_framework.permissions import BasePermission
from .models import Membership, Tenant


class IsActiveTenantMember(BasePermission):
    """Require an active membership for the tenant identified in the URL."""
    message = "You do not have access to this tenant."

    def has_permission(self, request, view):
        tenant_id = view.kwargs.get("tenant_id")
        if not tenant_id or not request.user or not request.user.is_authenticated:
            return False
        return Membership.objects.filter(tenant_id=tenant_id, user=request.user, is_active=True, tenant__status=Tenant.Status.ACTIVE).exists()


class IsTenantAdmin(BasePermission):
    """Allow only active tenant owners and administrators."""

    message = "An active tenant owner or administrator role is required."

    def has_permission(self, request, view):
        tenant_id = view.kwargs.get("tenant_id")
        if not tenant_id or not request.user or not request.user.is_authenticated:
            return False
        return Membership.objects.filter(
            tenant_id=tenant_id,
            user=request.user,
            is_active=True,
            role__in=[Membership.Role.OWNER, Membership.Role.ADMIN],
            tenant__status=Tenant.Status.ACTIVE,
        ).exists()
