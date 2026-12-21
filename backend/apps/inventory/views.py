from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import generics, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounting.models import AccountGroup, AccountingAuditEvent, AccountingPeriod, FiscalYear, JournalEntry, JournalLine
from apps.tenants.models import Membership, Tenant
from .models import InventoryAccountMapping, Product, ProductCategory, StockMovement, StockMovementLine, Warehouse
from .permissions import InventoryAccessPermission, InventorySetupPermission
from .serializers import (
    InventoryAccountMappingSerializer,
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


class InventoryAccountMappingView(TenantInventoryMixin, APIView):
    permission_classes = [InventorySetupPermission]

    def get(self, request, tenant_id):
        tenant = self.get_tenant()
        mapping = InventoryAccountMapping.objects.filter(tenant=tenant).first()
        if not mapping:
            return Response({"is_configured": False, "mapping": None})
        return Response({
            "is_configured": True,
            "mapping": InventoryAccountMappingSerializer(mapping).data,
        })

    def post(self, request, tenant_id):
        tenant = self.get_tenant()
        mapping = InventoryAccountMapping.objects.filter(tenant=tenant).first()
        serializer = InventoryAccountMappingSerializer(
            mapping, data=request.data, context={"request": request, "tenant": tenant}
        )
        serializer.is_valid(raise_exception=True)
        saved = serializer.save()
        return Response({
            "is_configured": True,
            "mapping": InventoryAccountMappingSerializer(saved).data,
        }, status=status.HTTP_200_OK if mapping else status.HTTP_201_CREATED)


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
    # Staff may prepare stock movements, but only finance-authorized roles may post them.
    # Enforce this at the endpoint even when GL mapping is not configured.
    permission_classes = [InventorySetupPermission]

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
            StockMovement.MovementType.SUPPLIER_RETURN,
        )
        # Acquire product row locks in a stable order to reduce deadlocks when
        # concurrent multi-product movements contain the same products in a
        # different request order.
        for line in sorted(lines, key=lambda item: item.product_id):
            product = Product.objects.select_for_update().get(pk=line.product_id, tenant=tenant)
            if not product.is_active:
                raise ValidationError(f"Product {product.sku} is inactive.")

            latest_line = StockMovementLine.objects.filter(
                movement__tenant=tenant,
                movement__warehouse=movement.warehouse,
                movement__status=StockMovement.Status.POSTED,
                product=product,
            ).order_by("-movement__movement_date", "-movement__posted_at", "-movement_id").first()
            if latest_line and movement.movement_date < latest_line.movement.movement_date:
                raise ValidationError(
                    f"Backdated posting is not allowed for {product.sku}; use a controlled valuation adjustment."
                )

            if movement.movement_type in outgoing_types:
                available = get_on_hand_quantity(
                    tenant=tenant, warehouse=movement.warehouse, product=product
                )
                if line.quantity > available:
                    raise ValidationError(
                        f"Insufficient stock for {product.sku}. Available: {available}; requested: {line.quantity}."
                    )
                line.unit_cost = get_weighted_average_cost(
                    tenant=tenant, warehouse=movement.warehouse, product=product
                )
                line.save(update_fields=["unit_cost"])

        mapping = InventoryAccountMapping.objects.filter(tenant=tenant).select_related(
            "inventory_asset_account", "goods_received_clearing_account",
            "cost_of_goods_sold_account", "adjustment_gain_account",
            "adjustment_loss_account",
        ).first()

        journal = None
        if mapping:
            if not Membership.objects.filter(
                tenant=tenant,
                user=request.user,
                is_active=True,
                role__in=[Membership.Role.OWNER, Membership.Role.ADMIN, Membership.Role.ACCOUNTANT],
            ).exists():
                raise PermissionDenied("An Owner, Administrator, or Accountant role is required to post inventory journals.")
            accounts = [
                mapping.inventory_asset_account,
                mapping.goods_received_clearing_account,
                mapping.cost_of_goods_sold_account,
                mapping.adjustment_gain_account,
                mapping.adjustment_loss_account,
            ]
            if mapping.purchase_price_variance_account:
                accounts.append(mapping.purchase_price_variance_account)
            if any(
                account.tenant_id != tenant.id or not account.is_active or not account.allow_posting
                for account in accounts
            ):
                raise ValidationError("Inventory account mapping contains an inactive, non-postable, or foreign account.")

            fiscal_year = FiscalYear.objects.filter(
                tenant=tenant,
                start_date__lte=movement.movement_date,
                end_date__gte=movement.movement_date,
                status=FiscalYear.Status.OPEN,
            ).first()
            if not fiscal_year:
                raise ValidationError("No open fiscal year covers this stock movement date.")
            period = AccountingPeriod.objects.filter(
                fiscal_year=fiscal_year,
                start_date__lte=movement.movement_date,
                end_date__gte=movement.movement_date,
                status=AccountingPeriod.Status.OPEN,
            ).first()
            if not period:
                raise ValidationError("No open accounting period covers this stock movement date.")

            amount = sum(
                (line.quantity * line.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                for line in lines
            )
            if amount <= Decimal("0.00"):
                raise ValidationError("A non-zero inventory value is required to create the accounting journal.")

            if movement.movement_type == StockMovement.MovementType.RECEIPT:
                debit_account, credit_account = mapping.inventory_asset_account, mapping.goods_received_clearing_account
                narration = f"Inventory receipt {movement.reference}"
            elif movement.movement_type == StockMovement.MovementType.ISSUE:
                debit_account, credit_account = mapping.cost_of_goods_sold_account, mapping.inventory_asset_account
                narration = f"Inventory issue / cost of goods sold {movement.reference}"
            elif movement.movement_type == StockMovement.MovementType.CUSTOMER_RETURN:
                debit_account, credit_account = mapping.inventory_asset_account, mapping.cost_of_goods_sold_account
                narration = f"Customer sales return {movement.reference}"
            elif movement.movement_type == StockMovement.MovementType.SUPPLIER_RETURN:
                debit_account, credit_account = mapping.goods_received_clearing_account, mapping.inventory_asset_account
                narration = f"Supplier purchase return {movement.reference}"
            elif movement.movement_type == StockMovement.MovementType.ADJUSTMENT_IN:
                debit_account, credit_account = mapping.inventory_asset_account, mapping.adjustment_gain_account
                narration = f"Inventory inward adjustment {movement.reference}"
            else:
                debit_account, credit_account = mapping.adjustment_loss_account, mapping.inventory_asset_account
                narration = f"Inventory outward adjustment {movement.reference}"

            journal = JournalEntry.objects.create(
                tenant=tenant,
                fiscal_year=fiscal_year,
                period=period,
                entry_number=f"INV-{movement.id}",
                entry_date=movement.movement_date,
                narration=narration[:500],
                status=JournalEntry.Status.POSTED,
                created_by=request.user,
                posted_at=timezone.now(),
                entry_kind="normal",
            )
            JournalLine.objects.bulk_create([
                JournalLine(entry=journal, account=debit_account, debit=amount, description=narration[:240]),
                JournalLine(entry=journal, account=credit_account, credit=amount, description=narration[:240]),
            ])
            AccountingAuditEvent.objects.create(
                tenant=tenant,
                actor=request.user,
                action="inventory_movement_journal_posted",
                object_type="StockMovement",
                object_id=str(movement.id),
                metadata={"journal_entry_id": journal.id, "amount": str(amount), "movement_type": movement.movement_type},
            )

        movement.status = StockMovement.Status.POSTED
        movement.posted_at = timezone.now()
        if journal:
            movement.journal_entry = journal
            movement.save(update_fields=["status", "posted_at", "journal_entry"])
        else:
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
