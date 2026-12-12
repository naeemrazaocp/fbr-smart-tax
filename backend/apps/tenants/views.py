from django.contrib.auth import get_user_model
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Membership, Tenant
from .permissions import IsActiveTenantMember, IsTenantAdmin
from .serializers import (
    AddTenantMemberSerializer,
    MembershipSerializer,
    TenantMemberSerializer,
    TenantSerializer,
    UpdateTenantMemberSerializer,
)


User = get_user_model()


class MyTenantsView(generics.ListAPIView):
    serializer_class = MembershipSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        return Membership.objects.filter(user=self.request.user, is_active=True, tenant__status=Tenant.Status.ACTIVE).select_related("tenant").order_by("tenant__name")


class TenantCreateView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        serializer = TenantSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tenant = serializer.save()
        Membership.objects.create(tenant=tenant, user=request.user, role=Membership.Role.OWNER)
        return Response(TenantSerializer(tenant).data, status=status.HTTP_201_CREATED)


class TenantDetailView(APIView):
    permission_classes = [IsAuthenticated, IsActiveTenantMember]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        return Response(TenantSerializer(tenant).data)


class TenantMemberListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsTenantAdmin]

    def get_tenant(self, tenant_id):
        return get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)

    def get(self, request, tenant_id):
        tenant = self.get_tenant(tenant_id)
        members = Membership.objects.filter(tenant=tenant).select_related("user").order_by("created_at")
        return Response(TenantMemberSerializer(members, many=True).data)

    @transaction.atomic
    def post(self, request, tenant_id):
        tenant = self.get_tenant(tenant_id)
        serializer = AddTenantMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = serializer.validated_data["role"]
        actor = Membership.objects.get(tenant=tenant, user=request.user, is_active=True)

        if role == Membership.Role.ADMIN and actor.role != Membership.Role.OWNER:
            return Response({"detail": "Only the tenant owner can grant administrator access."}, status=status.HTTP_403_FORBIDDEN)

        member_user = serializer.context["member_user"]
        membership, created = Membership.objects.get_or_create(
            tenant=tenant,
            user=member_user,
            defaults={"role": role, "is_active": True},
        )
        if not created:
            return Response({"detail": "This user is already a member of the tenant."}, status=status.HTTP_409_CONFLICT)

        return Response(TenantMemberSerializer(membership).data, status=status.HTTP_201_CREATED)


class TenantMemberDetailView(APIView):
    permission_classes = [IsAuthenticated, IsTenantAdmin]

    @transaction.atomic
    def patch(self, request, tenant_id, membership_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        actor = Membership.objects.select_for_update().get(tenant=tenant, user=request.user, is_active=True)
        target = get_object_or_404(
            Membership.objects.select_for_update().select_related("user"),
            pk=membership_id,
            tenant=tenant,
        )
        serializer = UpdateTenantMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = serializer.validated_data

        if target.role == Membership.Role.OWNER:
            return Response({"detail": "Owner membership cannot be changed through this endpoint."}, status=status.HTTP_403_FORBIDDEN)

        if actor.role == Membership.Role.ADMIN and (
            target.role == Membership.Role.ADMIN
            or changes.get("role") == Membership.Role.ADMIN
        ):
            return Response({"detail": "Administrators can manage non-administrator members only."}, status=status.HTTP_403_FORBIDDEN)

        if changes.get("role") == Membership.Role.ADMIN and actor.role != Membership.Role.OWNER:
            return Response({"detail": "Only the tenant owner can grant administrator access."}, status=status.HTTP_403_FORBIDDEN)

        if target.role == Membership.Role.OWNER and changes.get("is_active") is False:
            return Response({"detail": "The tenant owner cannot be deactivated here."}, status=status.HTTP_403_FORBIDDEN)

        for field, value in changes.items():
            setattr(target, field, value)
        target.save(update_fields=list(changes.keys()))
        return Response(TenantMemberSerializer(target).data)
