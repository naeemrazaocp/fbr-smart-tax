# Inventory & Stock Management — Phase 1.13

The initial inventory foundation is tenant-scoped and available under:

`/api/v1/tenants/{tenant_id}/inventory/`

## Master data

- `GET, POST categories/` — product categories. Create/update access is reserved for tenant Owners, Administrators, and Accountants.
- `GET, POST products/` — product SKU, name, unit, category, and reorder threshold. SKU is unique within a tenant.
- `GET, POST warehouses/` — warehouse code, name, and address. Warehouse codes are unique within a tenant.

## Stock operations

- `GET, POST movements/` — list or create a draft stock movement.
- `POST movements/{movement_id}/post/` — validate and post a draft movement.
- `GET stock-on-hand/` — stock balance by product and warehouse.
- Optional stock filters: `?warehouse_id={id}` and `?product_id={id}`.

Movement types:

| Type | Effect on on-hand |
|---|---:|
| `receipt` | Increase |
| `issue` | Decrease |
| `adjustment_in` | Increase |
| `adjustment_out` | Decrease |

Create a draft movement with a payload such as:

```json
{
  "warehouse": 1,
  "movement_type": "receipt",
  "reference": "GRN-2026-0001",
  "movement_date": "2026-12-14",
  "notes": "Supplier delivery",
  "lines": [
    {
      "product": 1,
      "quantity": "25.000",
      "unit_cost": "125.0000",
      "description": "Received in good condition"
    }
  ]
}
```

Then post it using `POST movements/{movement_id}/post/`. Draft movements do not affect stock. Posting is atomic; issue and adjustment-out movements are rejected if they would make stock negative. Posted movements cannot be posted again.

## Security and controls

- All master data, warehouses, movements, and stock balances are filtered by the active tenant.
- Tenant membership and active tenant status are checked at the API boundary.
- Owners, Administrators, and Accountants manage product, category, and warehouse master data.
- Staff can create and post stock movements but cannot create product master records.
- Product and warehouse references from another tenant are rejected.
- Database constraints protect tenant-scoped SKU/category/warehouse/reference uniqueness and positive quantities.

## Current scope and next work

This phase establishes quantity tracking only. It does **not** yet create accounting journal entries, calculate FIFO or weighted-average inventory valuation, handle supplier/customer documents, GST/FBR tax, purchase/sales returns, transfers between warehouses, batch/serial tracking, or landed costs. These require separately designed workflows and accounting controls before production use.

The current stock balance is derived from posted movement lines. Use the ledger as an operational quantity record, not as a finalized inventory valuation or statutory accounting report.
