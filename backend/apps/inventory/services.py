from decimal import Decimal, ROUND_HALF_UP

from django.db.models import Case, DecimalField, F, Sum, When

from .models import StockMovement, StockMovementLine


ZERO_QTY = Decimal("0.000")
ZERO_VALUE = Decimal("0.0000")
COST_PRECISION = Decimal("0.0001")


def get_on_hand_quantity(*, tenant, warehouse, product):
    signed_quantity = Case(
        When(
            movement__movement_type__in=[
                StockMovement.MovementType.RECEIPT,
                StockMovement.MovementType.ADJUSTMENT_IN,
                StockMovement.MovementType.CUSTOMER_RETURN,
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
    return total if total is not None else ZERO_QTY


def get_weighted_average_cost(*, tenant, warehouse, product):
    """Return the moving weighted-average cost from posted movements only."""
    lines = StockMovementLine.objects.filter(
        movement__tenant=tenant,
        movement__warehouse=warehouse,
        movement__status=StockMovement.Status.POSTED,
        product=product,
    ).select_related("movement").order_by(
        "movement__movement_date", "movement__posted_at", "movement__id", "id"
    )

    quantity_on_hand = ZERO_QTY
    inventory_value = ZERO_VALUE

    for line in lines:
        movement_type = line.movement.movement_type
        if movement_type in (
            StockMovement.MovementType.RECEIPT,
            StockMovement.MovementType.ADJUSTMENT_IN,
            StockMovement.MovementType.CUSTOMER_RETURN,
        ):
            quantity_on_hand += line.quantity
            inventory_value += line.quantity * line.unit_cost
        else:
            if quantity_on_hand <= ZERO_QTY:
                continue
            average_cost = (inventory_value / quantity_on_hand).quantize(
                COST_PRECISION, rounding=ROUND_HALF_UP
            )
            quantity_on_hand -= line.quantity
            inventory_value -= line.quantity * average_cost
            if quantity_on_hand == ZERO_QTY:
                inventory_value = ZERO_VALUE

    if quantity_on_hand <= ZERO_QTY:
        return ZERO_VALUE
    return (inventory_value / quantity_on_hand).quantize(
        COST_PRECISION, rounding=ROUND_HALF_UP
    )


def get_stock_balances(*, tenant, warehouse_id=None, product_id=None):
    signed_quantity = Case(
        When(
            movement__movement_type__in=[
                StockMovement.MovementType.RECEIPT,
                StockMovement.MovementType.ADJUSTMENT_IN,
                StockMovement.MovementType.CUSTOMER_RETURN,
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
    return lines.values("product_id", "movement__warehouse_id").annotate(
        quantity=Sum(signed_quantity)
    ).order_by("movement__warehouse_id", "product_id")
