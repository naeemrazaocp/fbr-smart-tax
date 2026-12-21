from django.db import transaction
from rest_framework import serializers
from apps.accounting.models import Account, AccountGroup
from .models import InventoryAccountMapping, Product, ProductCategory, StockMovement, StockMovementLine, Warehouse


class InventoryAccountMappingSerializer(serializers.ModelSerializer):
    class Meta:
        model = InventoryAccountMapping
        fields = [
            "inventory_asset_account", "goods_received_clearing_account",
            "cost_of_goods_sold_account", "adjustment_gain_account",
            "adjustment_loss_account", "purchase_price_variance_account", "updated_at",
        ]
        read_only_fields = ["updated_at"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        expected_types = {
            "inventory_asset_account": AccountGroup.AccountType.ASSET,
            "goods_received_clearing_account": AccountGroup.AccountType.LIABILITY,
            "cost_of_goods_sold_account": AccountGroup.AccountType.EXPENSE,
            "adjustment_gain_account": AccountGroup.AccountType.INCOME,
            "adjustment_loss_account": AccountGroup.AccountType.EXPENSE,
            "purchase_price_variance_account": AccountGroup.AccountType.EXPENSE,
        }
        selected_accounts = [attrs.get(field, getattr(self.instance, field, None)) for field in expected_types]
        selected_ids = [account.pk for account in selected_accounts if account is not None]
        if len(selected_ids) != len(set(selected_ids)):
            raise serializers.ValidationError("Each inventory posting purpose must use a distinct general-ledger account.")
        for field, expected_type in expected_types.items():
            account = attrs.get(field, getattr(self.instance, field, None))
            if account is None and field == "purchase_price_variance_account":
                continue
            if account is None:
                raise serializers.ValidationError({field: "This account mapping is required."})
            if account.tenant_id != tenant.id:
                raise serializers.ValidationError({field: "Account must belong to this tenant."})
            if not account.is_active or not account.allow_posting:
                raise serializers.ValidationError({field: "Account must be active and allow posting."})
            if account.account_type != expected_type:
                raise serializers.ValidationError({
                    field: f"Select an account with type '{expected_type}'."
                })
        return attrs

    def create(self, validated_data):
        return InventoryAccountMapping.objects.create(tenant=self.context["tenant"], **validated_data)

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save()
        return instance


class ProductCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductCategory
        fields = ["id", "code", "name", "is_active"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        return ProductCategory.objects.create(tenant=self.context["tenant"], **validated_data)


class WarehouseSerializer(serializers.ModelSerializer):
    class Meta:
        model = Warehouse
        fields = ["id", "code", "name", "address", "is_active"]
        read_only_fields = ["id"]

    def create(self, validated_data):
        return Warehouse.objects.create(tenant=self.context["tenant"], **validated_data)


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = ["id", "category", "sku", "name", "unit", "reorder_level", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_category(self, category):
        if category and category.tenant_id != self.context["tenant"].id:
            raise serializers.ValidationError("Category must belong to this tenant.")
        return category

    def validate_reorder_level(self, value):
        if value < 0:
            raise serializers.ValidationError("Reorder level cannot be negative.")
        return value

    def create(self, validated_data):
        return Product.objects.create(tenant=self.context["tenant"], **validated_data)


class StockMovementLineInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=0.001)
    unit_cost = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0, required=False, default=0)
    description = serializers.CharField(max_length=240, required=False, allow_blank=True, default="")

    def validate_product(self, product):
        if product.tenant_id != self.context["tenant"].id:
            raise serializers.ValidationError("Product must belong to this tenant.")
        if not product.is_active:
            raise serializers.ValidationError("Inactive products cannot be added to a stock movement.")
        return product


class StockMovementCreateSerializer(serializers.ModelSerializer):
    warehouse = serializers.PrimaryKeyRelatedField(queryset=Warehouse.objects.all())
    lines = StockMovementLineInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = StockMovement
        fields = ["id", "warehouse", "movement_type", "reference", "movement_date", "notes", "status", "lines", "created_at"]
        read_only_fields = ["id", "status", "created_at"]

    def validate_movement_type(self, value):
        if value in [StockMovement.MovementType.CUSTOMER_RETURN, StockMovement.MovementType.SUPPLIER_RETURN]:
            raise serializers.ValidationError("Return movements must be created through the Returns API and linked to an original invoice.")
        return value

    def validate_warehouse(self, warehouse):
        if warehouse.tenant_id != self.context["tenant"].id:
            raise serializers.ValidationError("Warehouse must belong to this tenant.")
        if not warehouse.is_active:
            raise serializers.ValidationError("Inactive warehouses cannot receive stock movements.")
        return warehouse

    def validate(self, attrs):
        lines = attrs.get("lines", [])
        product_ids = [line["product"].id for line in lines]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError({"lines": "A product may appear only once in a movement."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop("lines")
        movement = StockMovement.objects.create(
            tenant=self.context["tenant"],
            created_by=self.context["request"].user,
            **validated_data,
        )
        StockMovementLine.objects.bulk_create([
            StockMovementLine(movement=movement, **line) for line in lines
        ])
        return movement


class StockMovementLineReadSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = StockMovementLine
        fields = ["id", "product", "product_sku", "product_name", "quantity", "unit_cost", "description"]


class StockMovementReadSerializer(serializers.ModelSerializer):
    lines = StockMovementLineReadSerializer(many=True, read_only=True)
    warehouse_code = serializers.CharField(source="warehouse.code", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "warehouse", "warehouse_code", "warehouse_name", "movement_type",
            "reference", "movement_date", "notes", "status", "lines", "created_at", "posted_at", "journal_entry",
        ]
