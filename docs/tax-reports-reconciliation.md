# Tax Reports & Reconciliation — Phase 1.24

## Endpoint

`GET /api/v1/tenants/{tenant_id}/taxation/reports/summary/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

The endpoint is tenant-scoped and requires the existing tax-management permission. Both dates are required; the end date cannot precede the start date.

## Report contents

- Output sales tax and recoverable input sales tax activity.
- Net sales tax payable position (output less input).
- Withholding tax payable and receivable positions.
- Tax-code summary with debit, credit, net position, and GL reconciliation amount.
- Transaction register sourced from posted journal lines in the selected date range.

The report includes tax amounts posted through sales/purchase invoices, sales credit-note reversals, customer receipt withholding, and supplier payment withholding, provided the relevant tax codes are mapped to their GL accounts.

## Accounting basis and limitations

Only posted journal entries are included. The report is a general-ledger activity report, not a statutory FBR return or filing. It does not create tax certificates, file returns, determine legal taxability, or validate configured rates against current legislation. Configure effective-dated rates and mappings using current official rules and professional review.

A tax code should have its own dedicated GL account for clear tax-code-level reconciliation. If multiple tax codes share one GL account, the report flags the shared mapping because the underlying journal lines cannot be reliably attributed to individual codes.

Amounts are in the tenant base currency. Multi-currency translation, tax-period locking, filing formats, and automated FBR submission are outside this phase.
