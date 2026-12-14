from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from rest_framework import serializers
from apps.accounting.models import Account
from apps.inventory.models import Product, Warehouse
from apps.taxation.models import TaxCode
from apps.taxation.serializers import calculate_tax_amount
from .models import Customer, SalesInvoice, SalesInvoiceLine


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = ["id", "code", "name", "contact_person", "email", "phone", "billing_address", "shipping_address", "tax_registration_number", "receivable_account", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_receivable_account(self, account):
        tenant = self.context["tenant"]
        if account.tenant_id != tenant.id or account.account_type != "asset" or not account.is_active or not account.allow_posting:
            raise serializers.ValidationError("Choose an active, postable asset account belonging to this tenant.")
        return account

    def create(self, validated_data):
        return Customer.objects.create(tenant=self.context["tenant"], **validated_data)


class SalesInvoiceLineInputSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.all())
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=Decimal("0.001"))
    unit_price = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=Decimal("0.0000"))
    tax_code = serializers.PrimaryKeyRelatedField(queryset=TaxCode.objects.all(), required=False, allow_null=True)

    def validate_product(self, product):
        if product.tenant_id != self.context["tenant"].id or not product.is_active:
            raise serializers.ValidationError("Choose an active product belonging to this tenant.")
        return product


class SalesInvoiceCreateSerializer(serializers.ModelSerializer):
    lines = SalesInvoiceLineInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = SalesInvoice
        fields = ["id", "customer", "warehouse", "invoice_number", "invoice_date", "due_date", "notes", "revenue_account", "subtotal", "tax_total", "status", "lines", "created_at"]
        read_only_fields = ["id", "subtotal", "tax_total", "status", "created_at"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        customer, warehouse, revenue = attrs["customer"], attrs["warehouse"], attrs["revenue_account"]
        if customer.tenant_id != tenant.id or not customer.is_active:
            raise serializers.ValidationError({"customer": "Choose an active customer belonging to this tenant."})
        if warehouse.tenant_id != tenant.id or not warehouse.is_active:
            raise serializers.ValidationError({"warehouse": "Choose an active warehouse belonging to this tenant."})
        if revenue.tenant_id != tenant.id or revenue.account_type != "income" or not revenue.is_active or not revenue.allow_posting:
            raise serializers.ValidationError({"revenue_account": "Choose an active, postable income account belonging to this tenant."})
        for item in attrs["lines"]:
            code = item.get("tax_code")
            if code and (code.tenant_id != tenant.id or not code.is_active or code.tax_type != TaxCode.TaxType.OUTPUT or code.applies_to not in (TaxCode.AppliesTo.SALES, TaxCode.AppliesTo.BOTH)):
                raise serializers.ValidationError({"lines": "Each sales tax code must be an active output-tax code for this tenant."})
        product_ids = [line["product"].id for line in attrs["lines"]]
        if len(product_ids) != len(set(product_ids)):
            raise serializers.ValidationError({"lines": "A product may appear only once on an invoice."})
        if attrs.get("due_date") and attrs["due_date"] < attrs["invoice_date"]:
            raise serializers.ValidationError({"due_date": "Due date cannot be earlier than invoice date."})
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        lines = validated_data.pop("lines")
        invoice = SalesInvoice.objects.create(tenant=self.context["tenant"], created_by=self.context["request"].user, **validated_data)
        total = Decimal("0.00")
        tax_total = Decimal("0.00")
        rows = []
        for item in lines:
            line_total = (item["quantity"] * item["unit_price"]).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            total += line_total
            code = item.get("tax_code")
            rate_snapshot, tax_amount = (None, Decimal("0.00"))
            if code:
                rate_snapshot, tax_amount = calculate_tax_amount(code, invoice.invoice_date, line_total)
            tax_total += tax_amount
            rows.append(SalesInvoiceLine(invoice=invoice, product=item["product"], quantity=item["quantity"], unit_price=item["unit_price"], line_total=line_total, tax_code=code, tax_rate_snapshot=rate_snapshot, tax_amount=tax_amount))
        SalesInvoiceLine.objects.bulk_create(rows)
        invoice.subtotal = total
        invoice.tax_total = tax_total
        invoice.save(update_fields=["subtotal", "tax_total"])
        return invoice


class SalesInvoiceLineReadSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)

    class Meta:
        model = SalesInvoiceLine
        fields = ["id", "product", "product_sku", "product_name", "quantity", "unit_price", "line_total", "tax_code", "tax_rate_snapshot", "tax_amount"]


class SalesInvoiceReadSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    revenue_account_name = serializers.CharField(source="revenue_account.name", read_only=True)
    lines = SalesInvoiceLineReadSerializer(many=True, read_only=True)

    class Meta:
        model = SalesInvoice
        fields = ["id", "customer", "customer_name", "warehouse", "invoice_number", "invoice_date", "due_date", "notes", "revenue_account", "revenue_account_name", "subtotal", "tax_total", "status", "stock_movement", "journal_entry", "lines", "created_at", "posted_at"]
