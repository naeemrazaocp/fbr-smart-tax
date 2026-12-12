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
