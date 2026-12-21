from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q


class ProductCategory(models.Model):
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="inventory_categories")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=120)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "code"], name="uq_inv_category_tenant_code"),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Warehouse(models.Model):
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="warehouses")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=120)
    address = models.CharField(max_length=240, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "code"], name="uq_warehouse_tenant_code"),
        ]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Product(models.Model):
    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="inventory_products")
    category = models.ForeignKey(ProductCategory, null=True, blank=True, on_delete=models.PROTECT, related_name="products")
    sku = models.CharField(max_length=40)
    name = models.CharField(max_length=180)
    unit = models.CharField(max_length=16, default="pcs")
    reorder_level = models.DecimalField(max_digits=18, decimal_places=3, default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sku"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "sku"], name="uq_product_tenant_sku"),
            models.CheckConstraint(condition=Q(reorder_level__gte=0), name="ck_product_reorder_nonnegative"),
        ]
        indexes = [models.Index(fields=["tenant", "is_active", "sku"])]

    def clean(self):
        if self.category_id and self.tenant_id and self.category.tenant_id != self.tenant_id:
            raise ValidationError({"category": "Category must belong to this tenant."})

    def __str__(self):
        return f"{self.sku} - {self.name}"


class InventoryAccountMapping(models.Model):
    tenant = models.OneToOneField(
        "tenants.Tenant", on_delete=models.PROTECT, related_name="inventory_account_mapping"
    )
    inventory_asset_account = models.ForeignKey(
        "accounting.Account", on_delete=models.PROTECT, related_name="inventory_asset_mappings"
    )
    goods_received_clearing_account = models.ForeignKey(
        "accounting.Account", on_delete=models.PROTECT, related_name="inventory_grni_mappings"
    )
    cost_of_goods_sold_account = models.ForeignKey(
        "accounting.Account", on_delete=models.PROTECT, related_name="inventory_cogs_mappings"
    )
    adjustment_gain_account = models.ForeignKey(
        "accounting.Account", on_delete=models.PROTECT, related_name="inventory_gain_mappings"
    )
    adjustment_loss_account = models.ForeignKey(
        "accounting.Account", on_delete=models.PROTECT, related_name="inventory_loss_mappings"
    )
    purchase_price_variance_account = models.ForeignKey(
        "accounting.Account", on_delete=models.PROTECT, related_name="inventory_purchase_price_variance_mappings",
        null=True, blank=True,
    )
    updated_at = models.DateTimeField(auto_now=True)


class StockMovement(models.Model):
    class MovementType(models.TextChoices):
        RECEIPT = "receipt", "Receipt"
        ISSUE = "issue", "Issue"
        ADJUSTMENT_IN = "adjustment_in", "Adjustment In"
        ADJUSTMENT_OUT = "adjustment_out", "Adjustment Out"
        CUSTOMER_RETURN = "customer_return", "Customer Return"
        SUPPLIER_RETURN = "supplier_return", "Supplier Return"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        POSTED = "posted", "Posted"

    tenant = models.ForeignKey("tenants.Tenant", on_delete=models.PROTECT, related_name="stock_movements")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="stock_movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    reference = models.CharField(max_length=40)
    movement_date = models.DateField()
    notes = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_stock_movements")
    created_at = models.DateTimeField(auto_now_add=True)
    posted_at = models.DateTimeField(null=True, blank=True)
    journal_entry = models.OneToOneField(
        "accounting.JournalEntry", null=True, blank=True, on_delete=models.PROTECT,
        related_name="source_stock_movement",
    )

    class Meta:
        ordering = ["-movement_date", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["tenant", "reference"], name="uq_stock_movement_tenant_ref"),
        ]
        indexes = [models.Index(fields=["tenant", "warehouse", "movement_date", "status"])]

    def clean(self):
        if self.warehouse_id and self.tenant_id and self.warehouse.tenant_id != self.tenant_id:
            raise ValidationError({"warehouse": "Warehouse must belong to this tenant."})

    def __str__(self):
        return f"{self.reference} ({self.movement_type})"


class StockMovementLine(models.Model):
    movement = models.ForeignKey(StockMovement, on_delete=models.PROTECT, related_name="lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_movement_lines")
    quantity = models.DecimalField(max_digits=18, decimal_places=3)
    unit_cost = models.DecimalField(max_digits=18, decimal_places=4, default=0)
    description = models.CharField(max_length=240, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="ck_stock_line_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_cost__gte=0), name="ck_stock_line_cost_nonnegative"),
            models.UniqueConstraint(fields=["movement", "product"], name="uq_stock_movement_product"),
        ]

    def clean(self):
        if self.movement_id and self.product_id and self.movement.tenant_id != self.product.tenant_id:
            raise ValidationError({"product": "Product must belong to the movement tenant."})
        if self.quantity is not None and self.quantity <= 0:
            raise ValidationError({"quantity": "Quantity must be greater than zero."})
        if self.unit_cost is not None and self.unit_cost < 0:
            raise ValidationError({"unit_cost": "Unit cost cannot be negative."})
