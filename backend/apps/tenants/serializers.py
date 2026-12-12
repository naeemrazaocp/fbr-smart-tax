from django.contrib.auth import get_user_model
from rest_framework import serializers
from .models import Tenant, Membership, TenantInvitation


User = get_user_model()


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


class TenantMemberSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email", read_only=True)
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "email", "username", "role", "is_active", "created_at"]
        read_only_fields = fields


class AddTenantMemberSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=[
        (Membership.Role.ADMIN, "Administrator"),
        (Membership.Role.ACCOUNTANT, "Accountant"),
        (Membership.Role.STAFF, "Staff"),
        (Membership.Role.VIEWER, "Viewer"),
    ], default=Membership.Role.STAFF)

    def validate_email(self, value):
        user = User.objects.filter(email__iexact=value).first()
        if not user:
            raise serializers.ValidationError("No registered account was found for this email.")
        self.context["member_user"] = user
        return user.email


class UpdateTenantMemberSerializer(serializers.Serializer):
    role = serializers.ChoiceField(
        choices=[
            (Membership.Role.ADMIN, "Administrator"),
            (Membership.Role.ACCOUNTANT, "Accountant"),
            (Membership.Role.STAFF, "Staff"),
            (Membership.Role.VIEWER, "Viewer"),
        ],
        required=False,
    )
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError("Provide at least one field to update.")
        return attrs


class CreateTenantInvitationSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(choices=[
        (Membership.Role.ADMIN, "Administrator"),
        (Membership.Role.ACCOUNTANT, "Accountant"),
        (Membership.Role.STAFF, "Staff"),
        (Membership.Role.VIEWER, "Viewer"),
    ], default=Membership.Role.STAFF)


class AcceptTenantInvitationSerializer(serializers.Serializer):
    token = serializers.CharField(trim_whitespace=True, max_length=200)


class TenantInvitationSerializer(serializers.ModelSerializer):
    class Meta:
        model = TenantInvitation
        fields = ["id", "email", "role", "created_at", "expires_at", "accepted_at", "revoked_at"]
        read_only_fields = fields
