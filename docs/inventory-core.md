# Inventory & Stock Management — Phase 1.14

The tenant-scoped inventory API is available under:

`/api/v1/tenants/{tenant_id}/inventory/`

## Phase 1.13 quantity operations

- `GET, POST categories/` — product categories.
- `GET, POST products/` — SKU-based product master and reorder threshold.
- `GET, POST warehouses/` — warehouse master.
- `GET, POST movements/` — list or create draft stock movements.
- `POST movements/{movement_id}/post/` — atomically post a draft movement.
- `GET stock-on-hand/` — on-hand quantity and valuation by product and warehouse.
- Optional filters: `?warehouse_id={id}` and `?product_id={id}`.

Movement types are `receipt`, `issue`, `adjustment_in`, and `adjustment_out`. Only posted movements affect stock.

## Phase 1.14 moving weighted-average valuation

The inventory ledger now uses a **per-product, per-warehouse moving weighted-average cost**:

- Receipts and inward adjustments add quantity at the entered unit cost.
- Issues and outward adjustments are automatically assigned the current moving weighted-average unit cost when posted; a client-supplied cost on an outgoing line is not trusted.
- The outgoing line's calculated unit cost is persisted for auditability and future valuation calculations.
- The stock-on-hand response includes `average_unit_cost` (4 decimal places) and `inventory_value` (2 decimal places).
- Inventory value is calculated from the remaining quantity and weighted-average cost. Decimal arithmetic and explicit rounding are used.

Example response fields:

```json
{
  "quantity_on_hand": "15.000",
  "average_unit_cost": "15.0000",
  "inventory_value": "225.00"
}
```

For example, receiving 10 units at 10.00 and then 10 units at 20.00 gives an average cost of 15.00. Issuing 5 units records an outgoing unit cost of 15.00 and leaves 15 units valued at 225.00.

## Security and controls

- All inventory data is tenant-scoped and requires active tenant membership.
- Only authorized roles can manage master data; Staff may record movements.
- Stock posting remains atomic and rejects issues/outward adjustments that would create negative quantity.
- A draft movement does not affect either quantity or valuation.
- Posted movement records are not editable through the API.

## Accounting integration boundary

This phase establishes a defensible inventory valuation basis, but **does not yet create automatic general-ledger journals**. Automatic posting requires tenant-specific account mapping (inventory asset, goods-received clearing, cost of sales, and adjustment accounts), fiscal-period validation, and a traceable one-to-one journal link. Those controls are the next accounting-integration phase; do not treat the inventory valuation endpoint as a posted general-ledger balance.

The current moving-average method assumes stock movements are posted in chronological business-date order. Backdated receipts after later issues require a controlled valuation rebuild/reversal workflow, which is not part of this phase. Before using this for statutory accounts, reconcile the inventory subledger to the general ledger and review the cost-flow policy with an accounting professional.
