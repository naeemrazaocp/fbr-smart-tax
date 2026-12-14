from django.shortcuts import get_object_or_404
from rest_framework import generics
from rest_framework.response import Response
from rest_framework.views import APIView
from apps.tenants.models import Tenant
from apps.sales.permissions import SalesManagePermission
from .models import TaxAccountMapping, TaxCode, TaxRate
from .serializers import TaxAccountMappingSerializer, TaxCalculationSerializer, TaxCodeSerializer, TaxRateSerializer


class TenantTaxMixin:
    permission_classes = [SalesManagePermission]

    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class TaxCodeListCreateView(TenantTaxMixin, generics.ListCreateAPIView):
    serializer_class = TaxCodeSerializer

    def get_queryset(self):
        return TaxCode.objects.filter(tenant=self.get_tenant())


class TaxRateListCreateView(TenantTaxMixin, generics.ListCreateAPIView):
    serializer_class = TaxRateSerializer

    def get_queryset(self):
        return TaxRate.objects.filter(tax_code__tenant=self.get_tenant()).select_related("tax_code")

    def perform_create(self, serializer):
        serializer.save()


class TaxAccountMappingListCreateView(TenantTaxMixin, generics.ListCreateAPIView):
    serializer_class = TaxAccountMappingSerializer

    def get_queryset(self):
        return TaxAccountMapping.objects.filter(tax_code__tenant=self.get_tenant()).select_related("tax_code", "account")


class TaxCalculateView(TenantTaxMixin, APIView):
    def post(self, request, tenant_id):
        serializer = TaxCalculationSerializer(data=request.data, context={"tenant": self.get_tenant()})
        serializer.is_valid(raise_exception=True)
        return Response(serializer.calculate())
