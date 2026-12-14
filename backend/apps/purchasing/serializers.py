from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from rest_framework import serializers
from apps.accounting.models import Account
from apps.inventory.models import Product, Warehouse
from apps.taxation.models import TaxCode
from apps.taxation.serializers import calculate_tax_amount
from .models import PurchaseInvoice, PurchaseInvoiceLine, Supplier


class SupplierSerializer(serializers.ModelSerializer):
    class Meta:
        model = Supplier
        fields = ["id", "code", "name", "contact_person", "email", "phone", "address", "tax_registration_number", "payable_account", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_payable_account(self, account):
        tenant = self.context["tenant"]
        if account.tenant_id != tenant.id or account.account_type != "liability" or not account.is_active or not account.allow_posting:
            raise serializers.ValidationError("Choose an active, postable liability account belonging to this tenant.")
        return account

    def create(self, validated_data):
        return Supplier.objects.create(tenant=self.context["tenant"], **validated_data)


class PurchaseInvoiceLineInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=Decimal("0.001"))
    unit_cost = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0000"))
    tax_code = serializers.PrimaryKeyRelatedField(queryset=TaxCode.objects.all(), required=False, allow_null=True)

    def validate_product(self, product):
        if product.tenant_id != self.context["tenant"].id or not product.is_active:
            raise serializers.ValidationError("Choose an active product belonging to this tenant.")
        return product


class PurchaseInvoiceCreateSerializer(serializers.ModelSerializer):
    lines = PurchaseInvoiceLineInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = PurchaseInvoice
        fields = ["id", "supplier", "warehouse", "supplier_invoice_number", "invoice_date", "due_date", "notes", "subtotal", "tax_total", "status", "lines", "created_at"]
        read_only_fields = ["id", "subtotal", "tax_total", "status", "created_at"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        supplier, warehouse = attrs["supplier"], attrs["warehouse"]
        if supplier.tenant_id != tenant.id or not supplier.is_active:
            raise serializers.ValidationError({"supplier": "Choose an active supplier belonging to this tenant."})
        if warehouse.tenant_id != tenant.id or not warehouse.is_active:
            raise serializers.ValidationError({"warehouse": "Choose an active warehouse belonging to this tenant."})
        for item in attrs["lines"]:
            code = item.get("tax_code")
            if code and (code.tenant_id != tenant.id or not code.is_active or code.tax_type != TaxCode.TaxType.INPUT or code.applies_to not in (TaxCode.AppliesTo.PURCHASES, TaxCode.AppliesTo.BOTH)):
                raise serializers.ValidationError({"lines": "Each purchase tax code must be an active input-tax code for this tenant."})
        products = [line["product"].id for line in attrs["lines"]]
        if len(products) != len(set(products)):
            raise serializers.ValidationError({"lines": "A product may appear only once on an invoice."})
        if attrs.get("due_date") and attrs["due_date"] < attrs["invoice_date"]:
            raise serializers.ValidationError({"due_date": "Due date cannot be earlier than invoice date."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop("lines")
        invoice = PurchaseInvoice.objects.create(tenant=self.context["tenant"], created_by=self.context["request"].user, **validated_data)
        total = Decimal("0.00")
        tax_total = Decimal("0.00")
        rows = []
        for item in lines:
            line_total = (item["quantity"] * item["unit_cost"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total += line_total
            code = item.get("tax_code")
            rate_snapshot, tax_amount = (None, Decimal("0.00"))
            if code:
                rate_snapshot, tax_amount = calculate_tax_amount(code, invoice.invoice_date, line_total)
            tax_total += tax_amount
            rows.append(PurchaseInvoiceLine(invoice=invoice, product=item["product"], quantity=item["quantity"], unit_cost=item["unit_cost"], line_total=line_total, tax_code=code, tax_rate_snapshot=rate_snapshot, tax_amount=tax_amount))
        PurchaseInvoiceLine.objects.bulk_create(rows)
        invoice.subtotal = total
        invoice.tax_total = tax_total
        invoice.save(update_fields=["subtotal", "tax_total"])
        return invoice


class PurchaseInvoiceLineReadSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = PurchaseInvoiceLine
        fields = ["id", "product", "product_sku", "product_name", "quantity", "unit_cost", "line_total", "tax_code", "tax_rate_snapshot", "tax_amount"]


class PurchaseInvoiceReadSerializer(serializers.ModelSerializer):
    supplier_name = serializers.CharField(source="supplier.name", read_only=True)
    warehouse_name = serializers.CharField(source="warehouse.name", read_only=True)
    lines = PurchaseInvoiceLineReadSerializer(many=True, read_only=True)

    class Meta:
        model = PurchaseInvoice
        fields = ["id", "supplier", "supplier_name", "warehouse", "warehouse_name", "supplier_invoice_number", "invoice_date", "due_date", "notes", "subtotal", "tax_total", "status", "stock_movement", "journal_entry", "lines", "created_at", "posted_at"]
