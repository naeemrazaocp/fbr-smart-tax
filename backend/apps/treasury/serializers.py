from decimal import Decimal
from rest_framework import serializers
from apps.accounting.models import Account
from apps.purchasing.models import PurchaseInvoice, Supplier
from apps.sales.models import Customer, SalesInvoice
from .models import CashBankAccount, CustomerReceipt, SupplierPayment
from apps.taxation.models import TaxCode
from apps.taxation.serializers import calculate_tax_amount


class CashBankAccountSerializer(serializers.ModelSerializer):
    class Meta:
        model = CashBankAccount
        fields = ["id", "code", "name", "account", "account_type", "bank_name", "account_number_last4", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_account(self, account):
        tenant = self.context["tenant"]
        if account.tenant_id != tenant.id or account.account_type != "asset" or not account.is_cash_account or not account.is_active or not account.allow_posting:
            raise serializers.ValidationError("Choose an active, postable cash/bank asset account belonging to this tenant.")
        return account

    def create(self, validated_data):
        return CashBankAccount.objects.create(tenant=self.context["tenant"], **validated_data)


class CustomerReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerReceipt
        fields = ["id", "receipt_number", "customer", "invoice", "cash_bank_account", "receipt_date", "amount", "withholding_tax_code", "withholding_tax_rate_snapshot", "withholding_tax_amount", "reference", "notes", "status", "journal_entry", "created_at", "posted_at"]
        read_only_fields = ["id", "withholding_tax_rate_snapshot", "withholding_tax_amount", "status", "journal_entry", "created_at", "posted_at"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        customer, invoice, cash = attrs["customer"], attrs["invoice"], attrs["cash_bank_account"]
        if customer.tenant_id != tenant.id or not customer.is_active:
            raise serializers.ValidationError({"customer": "Choose an active customer in this tenant."})
        if invoice.tenant_id != tenant.id or invoice.customer_id != customer.id or invoice.status != SalesInvoice.Status.POSTED:
            raise serializers.ValidationError({"invoice": "Choose a posted invoice belonging to this customer and tenant."})
        if cash.tenant_id != tenant.id or not cash.is_active:
            raise serializers.ValidationError({"cash_bank_account": "Choose an active cash/bank account in this tenant."})
        code = attrs.get("withholding_tax_code")
        if code and (code.tenant_id != tenant.id or not code.is_active or code.tax_type != TaxCode.TaxType.WITHHOLDING_RECEIVABLE or code.applies_to not in [TaxCode.AppliesTo.SALES, TaxCode.AppliesTo.BOTH]):
            raise serializers.ValidationError({"withholding_tax_code": "Choose an active customer withholding tax code for this tenant."})
        return attrs

    def create(self, validated_data):
        code = validated_data.get("withholding_tax_code")
        if code:
            rate, amount = calculate_tax_amount(code, validated_data["receipt_date"], validated_data["amount"])
            if amount >= validated_data["amount"]:
                raise serializers.ValidationError({"withholding_tax_code": "Withholding tax must be less than the gross settlement amount."})
            validated_data["withholding_tax_rate_snapshot"] = rate
            validated_data["withholding_tax_amount"] = amount
        return CustomerReceipt.objects.create(tenant=self.context["tenant"], created_by=self.context["request"].user, **validated_data)


class SupplierPaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupplierPayment
        fields = ["id", "payment_number", "supplier", "invoice", "cash_bank_account", "payment_date", "amount", "withholding_tax_code", "withholding_tax_rate_snapshot", "withholding_tax_amount", "reference", "notes", "status", "journal_entry", "created_at", "posted_at"]
        read_only_fields = ["id", "withholding_tax_rate_snapshot", "withholding_tax_amount", "status", "journal_entry", "created_at", "posted_at"]

    def validate(self, attrs):
        tenant = self.context["tenant"]
        supplier, invoice, cash = attrs["supplier"], attrs["invoice"], attrs["cash_bank_account"]
        if supplier.tenant_id != tenant.id or not supplier.is_active:
            raise serializers.ValidationError({"supplier": "Choose an active supplier in this tenant."})
        if invoice.tenant_id != tenant.id or invoice.supplier_id != supplier.id or invoice.status != PurchaseInvoice.Status.POSTED:
            raise serializers.ValidationError({"invoice": "Choose a posted invoice belonging to this supplier and tenant."})
        if cash.tenant_id != tenant.id or not cash.is_active:
            raise serializers.ValidationError({"cash_bank_account": "Choose an active cash/bank account in this tenant."})
        code = attrs.get("withholding_tax_code")
        if code and (code.tenant_id != tenant.id or not code.is_active or code.tax_type != TaxCode.TaxType.WITHHOLDING_PAYABLE or code.applies_to not in [TaxCode.AppliesTo.PURCHASES, TaxCode.AppliesTo.BOTH]):
            raise serializers.ValidationError({"withholding_tax_code": "Choose an active supplier withholding tax code for this tenant."})
        return attrs

    def create(self, validated_data):
        code = validated_data.get("withholding_tax_code")
        if code:
            rate, amount = calculate_tax_amount(code, validated_data["payment_date"], validated_data["amount"])
            if amount >= validated_data["amount"]:
                raise serializers.ValidationError({"withholding_tax_code": "Withholding tax must be less than the gross settlement amount."})
            validated_data["withholding_tax_rate_snapshot"] = rate
            validated_data["withholding_tax_amount"] = amount
        return SupplierPayment.objects.create(tenant=self.context["tenant"], created_by=self.context["request"].user, **validated_data)
