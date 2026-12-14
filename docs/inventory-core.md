# Inventory & Stock Management — Phases 1.13–1.15

The tenant-scoped inventory API is available under:

`/api/v1/tenants/{tenant_id}/inventory/`

## Quantity and valuation

- `GET, POST categories/` — product categories.
- `GET, POST products/` — SKU-based product master and reorder threshold.
- `GET, POST warehouses/` — warehouse master.
- `GET, POST movements/` — list or create draft stock movements.
- `POST movements/{movement_id}/post/` — atomically post a draft movement.
- `GET stock-on-hand/` — on-hand quantity, moving-average unit cost, and inventory value.
- Optional stock filters: `?warehouse_id={id}` and `?product_id={id}`.

Movement types are `receipt`, `issue`, `adjustment_in`, and `adjustment_out`. Only posted movements affect stock.

Moving weighted-average cost is maintained per product and warehouse. Receipts and inward adjustments add value at the entered unit cost. Issues and outward adjustments are automatically costed at the current average; the calculated unit cost is stored on the posted movement line. Stock-on-hand returns `average_unit_cost` (4 decimals) and `inventory_value` (2 decimals).

The valuation sequence follows posted business-date order, then posting time. Backdated posting for a product/warehouse is rejected because it would require a valuation rebuild and journal correction workflow.

## Automatic general-ledger integration

Configure account mapping before enabling automatic accounting for a tenant:

- `GET account-mapping/` — check whether mapping is configured.
- `POST account-mapping/` — create or replace the complete mapping. Owner, Administrator, or Accountant role required.

Example payload (replace IDs with accounts from the same tenant):

```json
{
  "inventory_asset_account": 101,
  "goods_received_clearing_account": 202,
  "cost_of_goods_sold_account": 501,
  "adjustment_gain_account": 401,
  "adjustment_loss_account": 502
}
```

The mapped accounts must be active, postable, belong to the same tenant, and have these account types:

| Mapping | Required account type |
|---|---|
| Inventory asset | Asset |
| Goods-received clearing | Liability |
| Cost of goods sold | Expense |
| Inventory adjustment gain | Income |
| Inventory adjustment loss | Expense |

When a mapping exists, posting a stock movement also creates a balanced, posted journal in the same database transaction. The movement response includes `journal_entry`, and the linked journal is available from the Accounting API.

| Movement | Debit | Credit |
|---|---|---|
| Receipt | Inventory asset | Goods-received clearing |
| Issue | Cost of goods sold | Inventory asset |
| Inward adjustment | Inventory asset | Adjustment gain |
| Outward adjustment | Adjustment loss | Inventory asset |

The movement date must fall inside an open fiscal year and an open accounting period. If the mapping is configured but accounts, period, or valuation are invalid, the entire stock posting is rolled back; no partial stock or journal posting is retained.

For backward compatibility, tenants without an account mapping can still use quantity and valuation tracking without automatic journals. Configure the mapping before relying on the general ledger as the inventory subledger.

## Audit and safeguards

- A one-to-one link connects each integrated stock movement to its generated journal entry.
- When accounting mapping is enabled, only Owners, Administrators, and Accountants can post movements that generate journals; Staff can continue recording drafts but cannot trigger general-ledger postings.
- An application audit event records the source movement, journal ID, movement type, and value.
- All mapping accounts are revalidated during posting.
- Tenant membership, tenant status, and tenant-scoped references are checked.
- Stock posting and journal creation run atomically.
- Negative stock and backdated posting are rejected.
- Draft movements do not affect stock or accounting.
- Posted movements are immutable through the API.

This implementation does not yet include supplier invoices, customer sales documents, purchase/sales returns, warehouse transfers, GST/FBR tax calculations, landed costs, FIFO valuation, or valuation rebuilds. The goods-received clearing account is a control account; matching it to supplier invoices/payables is a later purchase workflow. Reconcile inventory valuation to the general ledger before using reports for statutory filings.


### Return movement types

Phase 1.20 adds \`customer_return\` (increases stock and reverses COGS at the original sale cost) and \`supplier_return\` (decreases stock at current moving weighted-average cost and clears goods-received clearing). These movement types are created by the Returns API rather than by direct manual movement creation.
