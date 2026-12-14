# Treasury Core — Phase 1.18

Tenant-scoped cash/bank accounts, customer receipts, and supplier payments.

Base URL: `/api/v1/tenants/{tenant_id}/treasury/`

## Endpoints

- `GET, POST cash-bank-accounts/` — register a cash or bank book account against an active, postable GL asset account marked `is_cash_account=true`.
- `GET, POST customer-receipts/` — create/list draft receipts against posted customer invoices.
- `POST customer-receipts/{receipt_id}/post/` — Dr Cash/Bank, Cr Customer Receivable.
- `GET, POST supplier-payments/` — create/list draft payments against posted supplier invoices.
- `POST supplier-payments/{payment_id}/post/` — Dr Supplier Payable, Cr Cash/Bank.

Only Owners, Administrators, and Accountants can create or post treasury records; active tenant members can read them. Posting requires an open fiscal year and accounting period. All posting, journal creation, status updates, and audit events are atomic.

Receipts and payments can be partial. The initial implementation applies each transaction to one invoice and prevents total posted receipts/payments from exceeding that invoice's pre-tax subtotal. Unapplied/on-account receipts, multi-invoice allocations, bank reconciliation, transfers, fees, cheque lifecycle, and tax treatment are future work. Cash/bank book accounts are mappings to existing GL accounts; create the GL asset account first and mark it as a cash account.

## Example

```json
{
  "receipt_number": "CR-0001",
  "customer": 1,
  "invoice": 1,
  "cash_bank_account": 1,
  "receipt_date": "2026-12-14",
  "amount": "1000.00",
  "reference": "Bank transfer"
}
```

Do not use this initial pre-tax receivables/payables workflow as a substitute for jurisdiction-specific tax or statutory review.
