from decimal import Decimal, ROUND_HALF_UP

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tenants.models import Tenant
from .models import Product, ProductCategory, StockMovement, Warehouse
from .permissions import InventoryAccessPermission, InventorySetupPermission
from .serializers import (
    ProductCategorySerializer,
    ProductSerializer,
    StockMovementCreateSerializer,
    StockMovementReadSerializer,
    WarehouseSerializer,
)
from .services import (
    get_on_hand_quantity,
    get_stock_balances,
    get_weighted_average_cost,
)


class TenantInventoryMixin:
    permission_classes = [InventoryAccessPermission]

    def get_tenant(self):
        return get_object_or_404(Tenant, pk=self.kwargs["tenant_id"], status=Tenant.Status.ACTIVE)

    def get_serializer_context(self):
        context = super().get_serializer_context()
        context["tenant"] = self.get_tenant()
        return context


class ProductCategoryListCreateView(TenantInventoryMixin, generics.ListCreateAPIView):
    permission_classes = [InventorySetupPermission]
    serializer_class = ProductCategorySerializer

    def get_queryset(self):
        return ProductCategory.objects.filter(tenant=self.get_tenant())


class ProductListCreateView(TenantInventoryMixin, generics.ListCreateAPIView):
    permission_classes = [InventorySetupPermission]
    serializer_class = ProductSerializer

    def get_queryset(self):
        return Product.objects.filter(tenant=self.get_tenant()).select_related("category")


class WarehouseListCreateView(TenantInventoryMixin, generics.ListCreateAPIView):
    permission_classes = [InventorySetupPermission]
    serializer_class = WarehouseSerializer

    def get_queryset(self):
        return Warehouse.objects.filter(tenant=self.get_tenant())


class StockMovementListCreateView(TenantInventoryMixin, generics.ListCreateAPIView):
    def get_queryset(self):
        return StockMovement.objects.filter(tenant=self.get_tenant()).select_related("warehouse").prefetch_related("lines__product")

    def get_serializer_class(self):
        return StockMovementCreateSerializer if self.request.method == "POST" else StockMovementReadSerializer


class StockMovementPostView(APIView):
    permission_classes = [InventoryAccessPermission]

    @transaction.atomic
    def post(self, request, tenant_id, movement_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        movement = get_object_or_404(
            StockMovement.objects.select_for_update().select_related("warehouse").prefetch_related("lines__product"),
            pk=movement_id,
            tenant=tenant,
        )
        if movement.status != StockMovement.Status.DRAFT:
            raise ValidationError("Only draft stock movements can be posted.")
        if not movement.warehouse.is_active:
            raise ValidationError("The warehouse is inactive.")
        lines = list(movement.lines.all())
        if not lines:
            raise ValidationError("A stock movement must contain at least one line.")

        outgoing_types = (
            StockMovement.MovementType.ISSUE,
            StockMovement.MovementType.ADJUSTMENT_OUT,
        )
        for line in lines:
            product = Product.objects.select_for_update().get(pk=line.product_id, tenant=tenant)
            if not product.is_active:
                raise ValidationError(f"Product {product.sku} is inactive.")

            if movement.movement_type in outgoing_types:
                available = get_on_hand_quantity(
                    tenant=tenant, warehouse=movement.warehouse, product=product
                )
                if line.quantity > available:
                    raise ValidationError(
                        f"Insufficient stock for {product.sku}. Available: {available}; requested: {line.quantity}."
                    )
                # Outgoing stock is valued at the current moving weighted-average cost.
                line.unit_cost = get_weighted_average_cost(
                    tenant=tenant, warehouse=movement.warehouse, product=product
                )
                line.save(update_fields=["unit_cost"])

        movement.status = StockMovement.Status.POSTED
        movement.posted_at = timezone.now()
        movement.save(update_fields=["status", "posted_at"])
        return Response(StockMovementReadSerializer(movement).data, status=status.HTTP_200_OK)


class StockOnHandView(APIView):
    permission_classes = [InventoryAccessPermission]

    def get(self, request, tenant_id):
        tenant = get_object_or_404(Tenant, pk=tenant_id, status=Tenant.Status.ACTIVE)
        warehouse_id = request.query_params.get("warehouse_id")
        product_id = request.query_params.get("product_id")
        warehouses = {item.id: item for item in Warehouse.objects.filter(tenant=tenant)}
        products = {item.id: item for item in Product.objects.filter(tenant=tenant)}
        if warehouse_id:
            if not warehouse_id.isdigit() or int(warehouse_id) not in warehouses:
                raise ValidationError({"warehouse_id": "Select a valid warehouse for this tenant."})
            warehouse_id = int(warehouse_id)
        if product_id:
            if not product_id.isdigit() or int(product_id) not in products:
                raise ValidationError({"product_id": "Select a valid product for this tenant."})
            product_id = int(product_id)

        rows = []
        for balance in get_stock_balances(tenant=tenant, warehouse_id=warehouse_id, product_id=product_id):
            product = products.get(balance["product_id"])
            warehouse = warehouses.get(balance["movement__warehouse_id"])
            if product and warehouse:
                average_cost = get_weighted_average_cost(
                    tenant=tenant, warehouse=warehouse, product=product
                )
                quantity = balance["quantity"]
                inventory_value = (quantity * average_cost).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                rows.append({
                    "product_id": product.id,
                    "sku": product.sku,
                    "product_name": product.name,
                    "unit": product.unit,
                    "warehouse_id": warehouse.id,
                    "warehouse_code": warehouse.code,
                    "warehouse_name": warehouse.name,
                    "quantity_on_hand": f"{quantity:.3f}",
                    "average_unit_cost": f"{average_cost:.4f}",
                    "inventory_value": f"{inventory_value:.2f}",
                    "reorder_level": f"{product.reorder_level:.3f}",
                    "is_below_reorder_level": quantity < product.reorder_level,
                })
        return Response({"tenant_id": str(tenant.id), "results": rows})
