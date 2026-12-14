# Sales Core — Phase 1.17

Base route: `/api/v1/tenants/{tenant_id}/sales/`

## Customers

`GET, POST customers/`

Example:

```json
{
  "code": "CUS-001",
  "name": "Example Customer",
  "contact_person": "Accounts Department",
  "email": "accounts@example.invalid",
  "phone": "03000000000",
  "billing_address": "Lahore, Pakistan",
  "shipping_address": "Lahore, Pakistan",
  "tax_registration_number": "",
  "receivable_account": 15,
  "is_active": true
}
```

The receivable account must be an active, postable Asset account belonging to the tenant.

## Sales invoices

`GET, POST invoices/`

Example:

```json
{
  "customer": 1,
  "warehouse": 1,
  "invoice_number": "SI-2026-001",
  "invoice_date": "2026-12-14",
  "due_date": "2027-01-13",
  "notes": "Product sale",
  "revenue_account": 35,
  "lines": [
    {"product": 1, "quantity": "2.000", "unit_price": "250.0000"}
  ]
}
```

The API calculates a pre-tax subtotal. Each product may appear once per invoice. New invoices are drafts.

## Posting

`POST invoices/{invoice_id}/post/`

Posting runs atomically:

1. Validate customer, warehouse, revenue/receivable accounts, fiscal year, and open period.
2. Create an inventory issue in the invoice's warehouse.
3. Reuse the inventory posting workflow to check stock, calculate moving-average cost, and post the COGS / Inventory journal.
4. Create the sales journal: debit Customer Receivable and credit Sales Revenue.
5. Link the stock movement and sales journal to the invoice and record an audit event.

Insufficient stock, missing inventory account mapping, invalid accounts, or a closed accounting period prevents posting. The inventory movement and sales journal are committed or rolled back together.

## Access and limitations

- Reads require active tenant membership.
- Customer/invoice creation and posting require Owner, Administrator, or Accountant.
- Customer, product, warehouse, and account references are tenant-validated.
- Sales invoice totals are pre-tax in this phase. Sales tax, withholding tax, receipts/collections, customer credit notes, returns, discounts, and FBR e-invoicing are not implemented.
- Configure inventory account mapping before posting so the inventory issue creates its COGS journal.
- Validate tax treatment against current official requirements before production use or statutory filing.
