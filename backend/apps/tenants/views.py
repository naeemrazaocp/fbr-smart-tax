import hashlib
import secrets
from urllib.parse import urlencode
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.mail import send_mail
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from .models import Membership, Tenant, TenantInvitation
from .permissions import IsActiveTenantMember, IsTenantAdmin
from .serializers import (
    AcceptTenantInvitationSerializer,
    AddTenantMemberSerializer,
    CreateTenantInvitationSerializer,
    MembershipSerializer,
    TenantInvitationSerializer,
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
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "tenant_create"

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



class TenantInvitationListCreateView(APIView):
    permission_classes = [IsAuthenticated, IsTenantAdmin]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "tenant_invitation"

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        invitations = TenantInvitation.objects.filter(tenant=tenant).order_by("-created_at")
        return Response(TenantInvitationSerializer(invitations, many=True).data)

    @transaction.atomic
    def post(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        actor = Membership.objects.get(tenant=tenant, user=request.user, is_active=True)
        serializer = CreateTenantInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        email = serializer.validated_data["email"].strip().lower()
        role = serializer.validated_data["role"]

        if role == Membership.Role.ADMIN and actor.role != Membership.Role.OWNER:
            return Response({"detail": "Only the tenant owner can invite an administrator."}, status=status.HTTP_403_FORBIDDEN)

        invited_user = User.objects.filter(email__iexact=email).first()
        if invited_user and Membership.objects.filter(tenant=tenant, user=invited_user).exists():
            return Response({"detail": "This user already has a membership in the tenant."}, status=status.HTTP_409_CONFLICT)

        TenantInvitation.objects.filter(
            tenant=tenant, email__iexact=email, accepted_at__isnull=True, revoked_at__isnull=True
        ).update(revoked_at=timezone.now())

        raw_token = secrets.token_urlsafe(40)
        invitation = TenantInvitation.objects.create(
            tenant=tenant,
            email=email,
            role=role,
            token_digest=hashlib.sha256(raw_token.encode("utf-8")).hexdigest(),
            invited_by=request.user,
        )
        accept_url = settings.TENANT_INVITATION_FRONTEND_URL + "?" + urlencode({"token": raw_token})
        send_mail(
            subject=f"Invitation to join {tenant.name}",
            message=(
                f"You have been invited to join {tenant.name} as {invitation.get_role_display()}. "
                f"Sign in or create an account using {email}, then open this link to accept: {accept_url}\n"
                "This invitation expires in seven days. If you were not expecting it, you can ignore this email."
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )
        return Response(TenantInvitationSerializer(invitation).data, status=status.HTTP_201_CREATED)


class AcceptTenantInvitationView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "tenant_invitation_accept"

    @transaction.atomic
    def post(self, request):
        serializer = AcceptTenantInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        digest = hashlib.sha256(serializer.validated_data["token"].encode("utf-8")).hexdigest()
        invitation = get_object_or_404(
            TenantInvitation.objects.select_for_update().select_related("tenant"),
            token_digest=digest,
        )

        if not invitation.is_usable or invitation.tenant.status != Tenant.Status.ACTIVE:
            return Response({"detail": "This invitation is expired, revoked, or already used."}, status=status.HTTP_400_BAD_REQUEST)

        if request.user.email.strip().lower() != invitation.email.strip().lower():
            return Response({"detail": "Sign in with the email address that received this invitation."}, status=status.HTTP_403_FORBIDDEN)

        membership, created = Membership.objects.get_or_create(
            tenant=invitation.tenant,
            user=request.user,
            defaults={"role": invitation.role, "is_active": True},
        )
        if not created:
            return Response({"detail": "You already have a membership in this tenant."}, status=status.HTTP_409_CONFLICT)

        invitation.accepted_at = timezone.now()
        invitation.save(update_fields=["accepted_at"])
        return Response(TenantMemberSerializer(membership).data, status=status.HTTP_201_CREATED)
