# Phase 1.9 — Accounting Core

## Scope
This phase establishes tenant-scoped account groups, chart of accounts, fiscal years, accounting periods, and double-entry journal entry APIs.

## API
All endpoints require JWT authentication and an active membership in the URL tenant.

Base path: `/api/v1/tenants/{tenant_id}/accounting/`

| Method | Endpoint | Purpose |
|---|---|---|
| GET, POST | `account-groups/` | List/create account groups |
| GET, POST | `accounts/` | List/create chart-of-account records |
| GET, POST | `fiscal-years/` | List/create fiscal years |
| GET, POST | `periods/` | List/create periods within a fiscal year |
| GET, POST | `journals/` | List/create draft journal entries |
| GET | `trial-balance/` | Calculate account balances from posted journals only; optional `start_date` and `end_date` filters (`YYYY-MM-DD`) |
| GET | `journals/{entry_id}/` | Read a journal entry and its lines |
| PATCH | `journals/{entry_id}/` | Deliberately rejected; create a correcting entry instead |
| POST | `journals/{entry_id}/post/` | Validate and post a draft journal entry |

## Accounting controls
- Account codes and group codes are unique within a tenant.
- Account groups, accounts, fiscal years, periods, journals, and journal lines are tenant-scoped.
- Periods must be contained in their fiscal year; overlapping fiscal years/periods are rejected by API validation.
- Journal dates must fall within the selected open fiscal year and period.
- Each journal has at least two lines, positive total value, and equal debit and credit totals.
- A line can contain a debit or a credit, never both; values use fixed-point Decimal fields.
- Only Owner, Administrator, and Accountant roles can create or post journals. Active tenant members can read accounting records.
- Posting is atomic and locks the draft entry. Posted journals cannot be edited through the API; corrections should be recorded as new journal entries.
- Trial Balance aggregates posted journal lines only, applies debit/credit normal-balance rules by account type, and returns total debit/credit balances plus a balance flag.

## Migration and verification
Run from `backend/`:

```powershell
python manage.py check
python manage.py makemigrations accounts tenants accounting
python manage.py migrate
python manage.py test apps.accounting
```

CI currently generates initial migrations dynamically. Before production, generate and commit reviewed migration files in a controlled Django/MySQL environment. Database constraints supplement serializer validation; they do not replace role authorization, tenant isolation, or accounting review.

## Phase 1.10 — Financial Statements and Ledgers

The following tenant-scoped reports read posted journal entries only:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `general-ledger/` | Chronological posted journal lines across all accounts |
| GET | `accounts/{account_id}/ledger/` | Account activity, opening balance, and running/closing balance |
| GET | `reports/profit-and-loss/` | Income, expenses, and net profit for an optional date range |
| GET | `reports/balance-sheet/` | Assets, liabilities, equity, and accumulated/current earnings as of a required date |
| GET | `reports/cash-flow/` | Cash movement by operating, investing, financing, and unclassified categories |

Date filters use `YYYY-MM-DD`. Profit & Loss accepts optional `start_date` and `end_date`; Balance Sheet requires `end_date`; Cash Flow requires both dates.

### Cash flow account setup

Mark each cash or bank ledger account with `is_cash_account: true`. Set `cash_flow_category` on relevant non-cash counterpart accounts to one of `operating`, `investing`, or `financing`. When a journal contains multiple or missing counterpart categories, its cash movement is reported as unclassified rather than guessed. Review classification with an accountant before relying on the report for statutory or management reporting.

### Reporting assumptions

- General Ledger and Account Ledger include posted entries only; drafts are excluded.
- Account balances are presented as debit-positive in the Account Ledger.
- Profit & Loss presents income and expenses using their normal credit/debit balances.
- Balance Sheet calculates accumulated earnings from posted income and expense activity through the as-of date. A formal year-end closing/retained-earnings transfer workflow is not yet implemented.
- Cash Flow classification is a foundational categorization method, not yet a full IAS 7 indirect-method statement or a cash-flow mapping engine.
