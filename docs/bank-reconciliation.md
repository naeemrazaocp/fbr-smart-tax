# Bank Reconciliation — Phase 1.25

## Workflow

1. Create a statement for an active tenant cash/bank account with statement dates, bank opening/closing balances, and the book opening balance.
2. Add statement lines. Deposits are positive; withdrawals are negative.
3. Match each statement line to one posted general-ledger journal line for the same bank GL account, within the statement period, with the exact signed amount.
4. Reconcile the statement. All statement lines must be matched, the bank opening balance plus statement movement must equal the supplied bank closing balance, and the book opening balance plus posted GL movement must equal that same closing balance.

## API

- `GET, POST /api/v1/tenants/{tenant_id}/treasury/bank-statements/`
- `GET, POST /api/v1/tenants/{tenant_id}/treasury/bank-statements/{statement_id}/lines/`
- `POST /api/v1/tenants/{tenant_id}/treasury/bank-statements/{statement_id}/lines/{line_id}/match/` with `{"journal_line": 123}`
- `POST /api/v1/tenants/{tenant_id}/treasury/bank-statements/{statement_id}/reconcile/`

A statement remains open when the book closing balance differs from the bank closing balance. A successful reconciliation is locked as reconciled and emits an accounting audit event. Matched journal lines cannot be reused because the relationship is one-to-one.

## Controls and limitations

All records are tenant-scoped. Only posted journal lines on the selected bank GL account can be matched. Amounts must match exactly; deposits are debit-positive and withdrawals are credit-negative from the bank book's perspective. Statement lines cannot be edited after matching by this API, and reconciled statements cannot accept additional lines.

This phase supports manual statement-line entry; CSV/OFX/MT940 import, bank feeds, automatic fuzzy matching, transfers, bank fees, and automated adjustment journals remain future work. Investigate differences and post reviewed correcting journals through the accounting workflow rather than changing posted records.


## CSV import — Phase 1.26

Upload a UTF-8 CSV to `POST /api/v1/tenants/{tenant_id}/treasury/bank-statements/{statement_id}/import-csv/` as multipart form data with the file field named `file`.

Required headers: `transaction_date,description,reference,amount`. Dates use `YYYY-MM-DD`; deposits are positive and withdrawals negative. Amounts must be non-zero with at most two decimal places. Files are limited to 2 MB and 5,000 rows; dates must fall within the statement period.

The import is all-or-nothing: if any row is invalid or duplicated, the API returns row-level errors and imports no rows. Exact duplicate transactions already in the same statement and duplicates within the uploaded file are rejected. Only open statements can receive imports. The CSV is parsed in memory and is not retained.

## Dashboard and suggested matches — Phase 1.27

- `GET /api/v1/tenants/{tenant_id}/treasury/bank-statements/dashboard/` returns each statement with total, matched, and unmatched line counts, statement/book movement, expected closing balances, and the book-to-bank difference.
- `GET /api/v1/tenants/{tenant_id}/treasury/bank-statements/{statement_id}/lines/{line_id}/suggestions/` returns posted, unused journal lines for the same tenant, bank GL account, statement period, and exact signed amount. Reference text is shown as a ranking hint only.
- Suggestions are advisory. A user with Treasury manage permission must explicitly approve a candidate using the existing `/match/` endpoint. No automatic matching or posting occurs.
- Tenant members with treasury read access can view dashboard data and suggestions; Owner, Administrator, or Accountant access is required to confirm matches and reconcile.
