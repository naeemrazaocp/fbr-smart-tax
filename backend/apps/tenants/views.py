from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import Membership, Tenant
from .permissions import IsActiveTenantMember
from .serializers import MembershipSerializer, TenantSerializer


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
