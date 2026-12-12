from rest_framework import serializers
from .models import Tenant, Membership


class TenantSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tenant
        fields = ["id", "name", "slug", "legal_name", "tax_registration_number", "status", "created_at"]
        read_only_fields = ["id", "status", "created_at"]


class MembershipSerializer(serializers.ModelSerializer):
    tenant = TenantSerializer(read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "tenant", "role", "is_active", "created_at"]
        read_only_fields = fields
