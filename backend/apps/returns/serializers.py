from decimal import Decimal, ROUND_HALF_UP
from rest_framework import serializers
from django.db.models import Sum
from apps.accounting.models import Account
from apps.sales.models import SalesInvoice, SalesInvoiceLine
from apps.purchasing.models import PurchaseInvoice, PurchaseInvoiceLine
from .models import CreditNote, CreditNoteLine, PurchaseReturn, PurchaseReturnLine


class CreditNoteLineInputSerializer(serializers.Serializer):
    invoice_line = serializers.PrimaryKeyRelatedField(queryset=SalesInvoiceLine.objects.all())
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=Decimal("0.001"))


class CreditNoteCreateSerializer(serializers.ModelSerializer):
    lines = CreditNoteLineInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = CreditNote
        fields = ["id", "original_invoice", "credit_note_number", "credit_date", "return_account", "subtotal", "tax_total", "status", "lines"]
        read_only_fields = ["id", "subtotal", "tax_total", "status"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        invoice = attrs["original_invoice"]
        account = attrs["return_account"]
        if invoice.tenant_id != tenant.id or invoice.status != SalesInvoice.Status.POSTED:
            raise serializers.ValidationError({"original_invoice": "Select a posted sales invoice belonging to this tenant."})
        if account.tenant_id != tenant.id or account.account_type != "income" or not account.is_active or not account.allow_posting:
            raise serializers.ValidationError({"return_account": "Choose an active, postable contra-revenue/income account for this tenant."})
        line_ids = [x["invoice_line"].id for x in attrs["lines"]]
        if len(line_ids) != len(set(line_ids)):
            raise serializers.ValidationError({"lines": "An invoice line may appear only once."})
        for item in attrs["lines"]:
            if item["invoice_line"].invoice_id != invoice.id or item["quantity"] > item["invoice_line"].quantity:
                raise serializers.ValidationError({"lines": "Each return line must reference a line on the selected invoice and not exceed its sold quantity."})
        return attrs

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        note = CreditNote.objects.create(tenant=self.context["tenant"], created_by=self.context["request"].user, **validated_data)
        total = Decimal("0.00")
        tax_total = Decimal("0.00")
        for item in lines:
            source = item["invoice_line"]
            value = (item["quantity"] * source.unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            tax_amount = Decimal("0.00")
            if source.tax_code_id:
                tax_amount = (value * source.tax_rate_snapshot / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            CreditNoteLine.objects.create(credit_note=note, invoice_line=source, quantity=item["quantity"], unit_price=source.unit_price, line_total=value, tax_amount=tax_amount)
            total += value
            tax_total += tax_amount
        note.subtotal = total
        note.tax_total = tax_total
        note.save(update_fields=["subtotal", "tax_total"])
        return note


class PurchaseReturnLineInputSerializer(serializers.Serializer):
    invoice_line = serializers.PrimaryKeyRelatedField(queryset=PurchaseInvoiceLine.objects.all())
    quantity = serializers.DecimalField(max_digits=18, decimal_places=3, min_value=Decimal("0.001"))


class PurchaseReturnCreateSerializer(serializers.ModelSerializer):
    lines = PurchaseReturnLineInputSerializer(many=True, allow_empty=False)

    class Meta:
        model = PurchaseReturn
        fields = ["id", "original_invoice", "return_number", "return_date", "subtotal", "tax_total", "status", "lines"]
        read_only_fields = ["id", "subtotal", "tax_total", "status"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        invoice = attrs["original_invoice"]
        if invoice.tenant_id != tenant.id or invoice.status != PurchaseInvoice.Status.POSTED:
            raise serializers.ValidationError({"original_invoice": "Select a posted purchase invoice belonging to this tenant."})
        line_ids = [x["invoice_line"].id for x in attrs["lines"]]
        if len(line_ids) != len(set(line_ids)):
            raise serializers.ValidationError({"lines": "An invoice line may appear only once."})
        for item in attrs["lines"]:
            if item["invoice_line"].invoice_id != invoice.id or item["quantity"] > item["invoice_line"].quantity:
                raise serializers.ValidationError({"lines": "Each return line must reference a line on the selected invoice and not exceed its received quantity."})
        return attrs

    def create(self, validated_data):
        lines = validated_data.pop("lines")
        note = PurchaseReturn.objects.create(tenant=self.context["tenant"], created_by=self.context["request"].user, **validated_data)
        total = Decimal("0.00")
        tax_total = Decimal("0.00")
        for item in lines:
            source = item["invoice_line"]
            value = (item["quantity"] * source.unit_cost).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            tax_amount = Decimal("0.00")
            if source.tax_code_id and source.tax_amount and source.quantity:
                prior = PurchaseReturnLine.objects.filter(
                    invoice_line=source, purchase_return__status=PurchaseReturn.Status.POSTED
                ).aggregate(quantity=Sum("quantity"), tax=Sum("tax_amount"))
                prior_quantity = prior["quantity"] or Decimal("0.000")
                prior_tax = prior["tax"] or Decimal("0.00")
                cumulative_tax = (
                    source.tax_amount * (prior_quantity + item["quantity"]) / source.quantity
                ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                tax_amount = cumulative_tax - prior_tax
            PurchaseReturnLine.objects.create(purchase_return=note, invoice_line=source, quantity=item["quantity"], unit_cost=source.unit_cost, line_total=value, tax_amount=tax_amount)
            total += value
            tax_total += tax_amount
        note.subtotal = total
        note.tax_total = tax_total
        note.save(update_fields=["subtotal", "tax_total"])
        return note
