from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers
from .models import TaxAccountMapping, TaxCode, TaxRate


def calculate_tax_amount(tax_code, transaction_date, taxable_amount):
    from django.db.models import Q
    rate = tax_code.rates.filter(effective_from__lte=transaction_date).filter(Q(effective_to__isnull=True) | Q(effective_to__gte=transaction_date)).order_by("-effective_from").first()
    if not rate:
        raise serializers.ValidationError({"tax_code": f"No effective rate exists for {tax_code.code} on {transaction_date}."})
    if rate.is_compound:
        raise serializers.ValidationError({"tax_code": "Compound tax rates are not supported by the current single-rate invoice calculation."})
    try:
        mapping = tax_code.account_mapping
    except TaxAccountMapping.DoesNotExist:
        raise serializers.ValidationError({"tax_code": f"Configure a GL account mapping for {tax_code.code} before using it on an invoice."})
    if (
        mapping.account.tenant_id != tax_code.tenant_id
        or not mapping.account.is_active
        or not mapping.account.allow_posting
    ):
        raise serializers.ValidationError({"tax_code": f"The GL account mapping for {tax_code.code} is inactive or invalid."})
    amount = (taxable_amount * rate.rate / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return rate.rate, amount


class TaxCodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxCode
        fields = ["id", "code", "name", "tax_type", "applies_to", "description", "is_active", "created_at"]
        read_only_fields = ["id", "created_at"]

    def create(self, validated_data):
        obj = TaxCode(tenant=self.context["tenant"], **validated_data)
        try:
            obj.full_clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
        obj.save()
        return obj


class TaxRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxRate
        fields = ["id", "tax_code", "rate", "effective_from", "effective_to", "is_compound", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_tax_code(self, tax_code):
        if tax_code.tenant_id != self.context["tenant"].id or not tax_code.is_active:
            raise serializers.ValidationError("Choose an active tax code belonging to this tenant.")
        return tax_code

    @transaction.atomic
    def create(self, validated_data):
        # Serialize effective-date overlap checks for this tax code. Without a
        # parent-row lock, concurrent requests could both pass full_clean().
        tax_code = TaxCode.objects.select_for_update().get(
            pk=validated_data["tax_code"].pk,
            tenant=self.context["tenant"],
            is_active=True,
        )
        obj = TaxRate(**{**validated_data, "tax_code": tax_code})
        try:
            obj.full_clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
        obj.save()
        return obj


class TaxAccountMappingSerializer(serializers.ModelSerializer):
    account_code = serializers.CharField(source="account.code", read_only=True)
    account_name = serializers.CharField(source="account.name", read_only=True)

    class Meta:
        model = TaxAccountMapping
        fields = ["id", "tax_code", "account", "account_code", "account_name", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        tax_code = attrs["tax_code"]
        account = attrs["account"]
        if tax_code.tenant_id != self.context["tenant"].id:
            raise serializers.ValidationError({"tax_code": "Tax code must belong to this tenant."})
        if account.tenant_id != self.context["tenant"].id or not account.is_active or not account.allow_posting:
            raise serializers.ValidationError({"account": "Choose an active, postable account belonging to this tenant."})
        duplicate_mapping = TaxAccountMapping.objects.filter(
            tax_code__tenant=self.context["tenant"],
            account=account,
        ).exclude(pk=self.instance.pk if self.instance else None).exists()
        if duplicate_mapping:
            raise serializers.ValidationError({
                "account": "This GL account is already mapped to another tax code in this tenant. Use a dedicated tax account so tax-code reporting is not double-counted."
            })
        return attrs

    def create(self, validated_data):
        obj = TaxAccountMapping(**validated_data)
        try:
            obj.full_clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict if hasattr(exc, "message_dict") else exc.messages)
        obj.save()
        return obj


class TaxCalculationSerializer(serializers.Serializer):
    tax_code = serializers.PrimaryKeyRelatedField(queryset=TaxCode.objects.all())
    transaction_date = serializers.DateField()
    taxable_amount = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=Decimal("0.00"))

    def validate_tax_code(self, tax_code):
        if tax_code.tenant_id != self.context["tenant"].id or not tax_code.is_active:
            raise serializers.ValidationError("Choose an active tax code belonging to this tenant.")
        return tax_code

    def calculate(self):
        code = self.validated_data["tax_code"]
        day = self.validated_data["transaction_date"]
        amount = self.validated_data["taxable_amount"]
        rate = code.rates.filter(effective_from__lte=day).filter(
            models_q_end_date(day)
        ).order_by("-effective_from").first()
        if not rate:
            raise serializers.ValidationError({"tax_code": "No tax rate is configured for this transaction date."})
        if rate.is_compound:
            raise serializers.ValidationError({"tax_code": "Compound tax rates are not supported by the current single-rate calculation."})
        tax = (amount * rate.rate / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        return {
            "tax_code": code.code,
            "tax_type": code.tax_type,
            "transaction_date": day,
            "taxable_amount": amount,
            "rate_percent": rate.rate,
            "tax_amount": tax,
            "total_including_tax": amount + tax,
            "is_compound": rate.is_compound,
        }


def models_q_end_date(day):
    from django.db.models import Q
    return Q(effective_to__isnull=True) | Q(effective_to__gte=day)
