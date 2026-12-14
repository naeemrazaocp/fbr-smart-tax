# Generated for Django 5.2; reviewed inventory schema.
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("tenants", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ProductCategory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=120)),
                ("is_active", models.BooleanField(default=True)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_categories", to="tenants.tenant")),
            ],
            options={
                "ordering": ["code"],
                "constraints": [models.UniqueConstraint(fields=("tenant", "code"), name="uq_inv_category_tenant_code")],
            },
        ),
        migrations.CreateModel(
            name="Warehouse",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("code", models.CharField(max_length=30)),
                ("name", models.CharField(max_length=120)),
                ("address", models.CharField(blank=True, max_length=240)),
                ("is_active", models.BooleanField(default=True)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="warehouses", to="tenants.tenant")),
            ],
            options={
                "ordering": ["code"],
                "constraints": [models.UniqueConstraint(fields=("tenant", "code"), name="uq_warehouse_tenant_code")],
            },
        ),
        migrations.CreateModel(
            name="Product",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("sku", models.CharField(max_length=40)),
                ("name", models.CharField(max_length=180)),
                ("unit", models.CharField(default="pcs", max_length=16)),
                ("reorder_level", models.DecimalField(decimal_places=3, default=0, max_digits=18)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("category", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="products", to="inventory.productcategory")),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="inventory_products", to="tenants.tenant")),
            ],
            options={
                "ordering": ["sku"],
                "constraints": [
                    models.UniqueConstraint(fields=("tenant", "sku"), name="uq_product_tenant_sku"),
                    models.CheckConstraint(condition=models.Q(("reorder_level__gte", 0)), name="ck_product_reorder_nonnegative"),
                ],
                "indexes": [models.Index(fields=["tenant", "is_active", "sku"], name="inventory_p_tenant__1047f3_idx")],
            },
        ),
        migrations.CreateModel(
            name="StockMovement",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("movement_type", models.CharField(choices=[("receipt", "Receipt"), ("issue", "Issue"), ("adjustment_in", "Adjustment In"), ("adjustment_out", "Adjustment Out")], max_length=20)),
                ("reference", models.CharField(max_length=40)),
                ("movement_date", models.DateField()),
                ("notes", models.CharField(blank=True, max_length=500)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("posted", "Posted")], default="draft", max_length=10)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("posted_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="created_stock_movements", to=settings.AUTH_USER_MODEL)),
                ("tenant", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="stock_movements", to="tenants.tenant")),
                ("warehouse", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="stock_movements", to="inventory.warehouse")),
            ],
            options={
                "ordering": ["-movement_date", "-id"],
                "constraints": [models.UniqueConstraint(fields=("tenant", "reference"), name="uq_stock_movement_tenant_ref")],
                "indexes": [models.Index(fields=["tenant", "warehouse", "movement_date", "status"], name="inventory_s_tenant__ecf4ad_idx")],
            },
        ),
        migrations.CreateModel(
            name="StockMovementLine",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("quantity", models.DecimalField(decimal_places=3, max_digits=18)),
                ("unit_cost", models.DecimalField(decimal_places=4, default=0, max_digits=18)),
                ("description", models.CharField(blank=True, max_length=240)),
                ("movement", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="lines", to="inventory.stockmovement")),
                ("product", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name="stock_movement_lines", to="inventory.product")),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("quantity__gt", 0)), name="ck_stock_line_quantity_positive"),
                    models.CheckConstraint(condition=models.Q(("unit_cost__gte", 0)), name="ck_stock_line_cost_nonnegative"),
                    models.UniqueConstraint(fields=("movement", "product"), name="uq_stock_movement_product"),
                ],
            },
        ),
    ]
