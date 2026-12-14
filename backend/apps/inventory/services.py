from decimal import Decimal
from django.db.models import Case, DecimalField, F, Sum, When
from .models import StockMovement, StockMovementLine


def get_on_hand_quantity(*, tenant, warehouse, product):
    signed_quantity = Case(
        When(
            movement__movement_type__in=[
                StockMovement.MovementType.RECEIPT,
                StockMovement.MovementType.ADJUSTMENT_IN,
            ],
            then=F("quantity"),
        ),
        default=-F("quantity"),
        output_field=DecimalField(max_digits=18, decimal_places=3),
    )
    total = StockMovementLine.objects.filter(
        movement__tenant=tenant,
        movement__warehouse=warehouse,
        movement__status=StockMovement.Status.POSTED,
        product=product,
    ).aggregate(quantity=Sum(signed_quantity))["quantity"]
    return total if total is not None else Decimal("0.000")


def get_stock_balances(*, tenant, warehouse_id=None, product_id=None):
    signed_quantity = Case(
        When(
            movement__movement_type__in=[
                StockMovement.MovementType.RECEIPT,
                StockMovement.MovementType.ADJUSTMENT_IN,
            ],
            then=F("quantity"),
        ),
        default=-F("quantity"),
        output_field=DecimalField(max_digits=18, decimal_places=3),
    )
    lines = StockMovementLine.objects.filter(
        movement__tenant=tenant,
        movement__status=StockMovement.Status.POSTED,
    )
    if warehouse_id:
        lines = lines.filter(movement__warehouse_id=warehouse_id)
    if product_id:
        lines = lines.filter(product_id=product_id)
    return lines.values("product_id", "movement__warehouse_id").annotate(quantity=Sum(signed_quantity)).order_by(
        "movement__warehouse_id", "product_id"
    )
