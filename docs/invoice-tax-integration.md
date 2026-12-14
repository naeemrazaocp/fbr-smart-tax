# Sales and Purchase Tax Integration — Phase 1.22

Tax is optional per invoice line. Configure the tenant tax code, effective-dated rate, and account mapping first. Invoice creation snapshots the selected percentage and calculated amount so later rate changes do not rewrite posted history.

## Sales invoice line

Add `tax_code` to a line in `POST /api/v1/tenants/{tenant_id}/sales/invoices/`:

```json
{
  "customer": 1,
  "warehouse": 1,
  "invoice_number": "SI-1001",
  "invoice_date": "2026-12-14",
  "revenue_account": 4,
  "lines": [
    {"product": 1, "quantity": "2.000", "unit_price": "250.0000", "tax_code": 3}
  ]
}
```

The invoice stores the net `subtotal` and `tax_total`. Posting debits customer receivable for subtotal plus tax, credits revenue for the net subtotal, and credits each mapped output-tax liability account. Inventory costing remains independent of sales tax.

## Purchase invoice line

Add `tax_code` to a line in `POST /api/v1/tenants/{tenant_id}/purchasing/invoices/`. It must reference an input-sales-tax code configured for purchases. The invoice stores net subtotal and tax total. Posting debits inventory/GRNI for net cost, debits mapped input-tax asset accounts, and credits supplier payable for the gross amount. Recoverable input tax is not included in stock valuation.

## Credit notes

Credit-note lines inherit the original invoice line's tax-rate snapshot. A partial return calculates the corresponding tax reversal from the original rate, not the current rate. Posting debits the output-tax liability for the reversed tax and credits customer receivable for the gross credit amount, alongside the net sales-return debit. Stock return costing remains governed by the inventory return workflow.

## Accounting controls and limitations

- Tax codes and GL mappings must belong to the same tenant.
- Only active output-tax codes are accepted on sales lines; only active input-tax codes are accepted on purchase lines.
- A configured effective rate and GL account mapping are required before a tax code can be used.
- Tax amount and rate are snapshotted at draft creation; invoices are posted atomically.
- This phase does not implement withholding at settlement, tax treatment of purchase returns, tax-period returns, exemptions/zero-rating workflows, compound tax calculation, or FBR electronic invoicing.
- Verify the tenant's applicable tax treatment, recoverability, rates, and filing obligations against current official FBR rules and qualified tax advice. This software phase is not a legal or tax-compliance certification.
