# Withholding Tax Settlements — Phase 1.23

## Scope

This phase connects the tenant-configured withholding tax codes to customer receipts and supplier payments. Rates remain effective-dated and tenant-configurable. No statutory rate is hard-coded.

The existing `amount` field on a receipt/payment represents the **gross amount settled against the invoice**, including the amount withheld. The system calculates withholding from that gross amount using the effective rate for the transaction date. The cash/bank movement is the gross amount less withholding.

## Configuration

1. Create a tax code under `/api/v1/tenants/{tenant_id}/taxation/codes/`.
2. For supplier deductions, use tax type `withholding_payable` and applicability `purchases` or `both`.
3. For customer deductions, use tax type `withholding_receivable` and applicability `sales` or `both`.
4. Create an effective-dated rate under `taxation/rates/`.
5. Map the code to an active, postable same-tenant GL account using `taxation/account-mappings/`.
   - Withholding payable requires a liability account.
   - Withholding receivable requires an asset account.

The API rejects an incorrect tax-code type, tenant mismatch, inactive code, missing effective rate, or missing mapping.

## Customer receipt

Create a receipt:

```json
{
  "receipt_number": "CR-2026-001",
  "customer": 12,
  "invoice": 45,
  "cash_bank_account": 3,
  "receipt_date": "2026-12-14",
  "amount": "10000.00",
  "withholding_tax_code": 8
}
```

If the configured rate is 10%, the stored withholding snapshot is 1,000.00 and the net bank receipt is 9,000.00.

Posting journal:

| Account | Debit | Credit |
|---|---:|---:|
| Cash/Bank | 9,000.00 | — |
| Withholding Tax Receivable | 1,000.00 | — |
| Customer Receivable | — | 10,000.00 |

## Supplier payment

Create a payment:

```json
{
  "payment_number": "PAY-2026-001",
  "supplier": 7,
  "invoice": 91,
  "cash_bank_account": 3,
  "payment_date": "2026-12-14",
  "amount": "10000.00",
  "withholding_tax_code": 9
}
```

If the configured rate is 10%, the stored withholding snapshot is 1,000.00 and the net bank payment is 9,000.00.

Posting journal:

| Account | Debit | Credit |
|---|---:|---:|
| Supplier Payable | 10,000.00 | — |
| Cash/Bank | — | 9,000.00 |
| Withholding Tax Payable | — | 1,000.00 |

## Controls

- Partial settlements are supported; each receipt/payment applies to one posted invoice.
- Cumulative gross settlement cannot exceed the invoice gross total (subtotal plus invoice tax).
- Aging reports deduct gross settlements, so withholding does not leave a false outstanding balance.
- Effective rate and calculated withholding amount are snapshotted on the settlement record.
- Posting is atomic, period-controlled, tenant-scoped, and audited.
- Existing API clients that omit `withholding_tax_code` continue to post without withholding.

## Not yet included

This phase does not generate withholding certificates, statutory WHT statements, FBR submissions, multi-invoice allocations, advance adjustments, or purchase-return input-tax reversals. The configured rate and treatment must be checked against current official FBR rules and reviewed by a qualified tax professional before production use. This feature is software support, not a tax-compliance certification.
