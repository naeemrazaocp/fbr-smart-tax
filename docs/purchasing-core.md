# Purchasing Core — Phase 1.16

Base route: `/api/v1/tenants/{tenant_id}/purchasing/`

## Supplier records

`GET, POST suppliers/`

Example request:

```json
{
  "code": "SUP-001",
  "name": "Example Trading Company",
  "contact_person": "Accounts Department",
  "email": "accounts@example.invalid",
  "phone": "03000000000",
  "address": "Pakistan",
  "tax_registration_number": "",
  "payable_account": 25,
  "is_active": true
}
```

The payable account must be an active, postable Liability account in the same tenant. Account IDs are tenant-specific examples; use the IDs returned by that tenant's Chart of Accounts API.

## Purchase invoices

`GET, POST invoices/`

Example request:

```json
{
  "supplier": 1,
  "warehouse": 1,
  "supplier_invoice_number": "INV-2026-001",
  "invoice_date": "2026-12-14",
  "due_date": "2027-01-13",
  "notes": "Office supplies",
  "lines": [
    {"product": 1, "quantity": "10.000", "unit_cost": "125.0000"}
  ]
}
```

The API calculates the pre-tax subtotal from quantity × unit cost. A product can appear once per invoice. Invoices are initially drafts.

## Posting workflow

`POST invoices/{invoice_id}/post/`

Posting is one atomic database transaction:

1. Validate tenant, supplier, warehouse, open fiscal year/period, and inventory account mapping.
2. Create and post a stock receipt using the inventory posting workflow.
3. The inventory workflow debits Inventory Asset and credits Goods Received Clearing.
4. Create the supplier invoice journal: debit Goods Received Clearing and credit the supplier's Payable account.
5. Link both generated records to the purchase invoice and append an audit event.

This design keeps the GRNI clearing account balanced between receipt and supplier invoice recognition. If any step fails, all database changes roll back.

## Access and important limits

- Reads require active tenant membership.
- Creating suppliers/invoices and posting invoices require Owner, Administrator, or Accountant.
- Supplier and product references are tenant-scoped.
- Duplicate supplier invoice numbers are blocked per supplier and tenant.
- The invoice is a pre-tax purchase record in this phase. Sales tax/input tax, withholding, supplier payments, purchase returns, landed costs, and FBR e-invoicing are not implemented.
- Configure the tenant's Inventory Account Mapping before posting. Each supplier must have an active postable liability control account.
- Verify tax treatment against current official rules before using the system for statutory filing or production accounting.
