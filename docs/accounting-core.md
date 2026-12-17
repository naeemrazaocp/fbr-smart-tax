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


## Phase 1.11 — Opening Balances, Year Closing, Reversals, Audit and Exports

The following controls are available under the same tenant accounting base path:

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `opening-balances/` | Post one balanced opening-balance journal for a fiscal year |
| POST | `fiscal-years/{fiscal_year_id}/close/` | Close income/expense balances to a selected retained-earnings equity account |
| POST | `journals/{entry_id}/reverse/` | Create a new posted journal with debit/credit sides swapped |
| GET | `audit-trail/` | Read the latest 500 accounting audit events (Owner/Admin/Accountant) |
| GET | `trial-balance/export/?export_format=xlsx` | Download Trial Balance as Excel |
| GET | `trial-balance/export/?export_format=pdf` | Download Trial Balance as PDF |

### Opening balance controls
Submit `fiscal_year` and at least two `lines`, each containing an account ID and exactly one positive `debit` or `credit`. The API posts a balanced journal dated on the fiscal-year start date. Only one opening-balance journal is allowed per fiscal year. Ensure the opening balances are approved and reconciled before posting.

### Fiscal year closing
Submit `retained_earnings_account` with an active, postable Equity account ID. The API refuses to close a year that contains draft journals, calculates the net balances of Income and Expense accounts, posts a closing journal dated on the fiscal-year end date, transfers the net result to retained earnings, and closes the year's accounting periods. The operation is atomic and a closed year cannot be closed again. Review the Trial Balance and Balance Sheet before running this operation. Closing treatment should be reviewed by a qualified accountant against the entity's accounting policy and applicable reporting requirements.

### Journal reversal
Submit an optional `entry_date` in `YYYY-MM-DD` format; if omitted, the server's local date is used. The reversal is a new posted journal in an open fiscal year/period, with every original debit and credit swapped. The original posted journal is retained unchanged, and the one-to-one reversal link prevents a second reversal through this API.

### Audit trail
Operational events are stored as append-only `AccountingAuditEvent` rows. The model rejects ordinary update/delete calls; application access is read-only through the audit endpoint. This is an application-level audit log, not a tamper-proof external/WORM archive. Production deployments should additionally restrict database privileges and export audit records to protected external storage.

### Exports
Trial Balance exports are tenant-scoped and use posted journals only. Excel uses numeric debit/credit cells; PDF is a printable landscape report. The exports currently include the full available posted balance and do not yet support date filters or custom report templates.


## Phase 1.35 — General Ledger CSV Export

Download the complete filtered General Ledger as a UTF-8 CSV file:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `general-ledger/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Export posted journal lines for the optional posting-date range |

The export is tenant-scoped, read-only, and available to active tenant members. It includes posting date, journal number, account code/name, journal narration, line description, debit, and credit. Draft entries are excluded. Either date may be omitted; invalid calendar dates and reversed ranges are rejected. Text fields are protected against spreadsheet formula injection. The dashboard enables **Export CSV** after the General Ledger has been loaded and uses the same date filters.


## Phase 1.36 — Account Ledger CSV Export

Download an account-specific ledger using the same optional posting-date filters as the Account Ledger viewer:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `accounts/{account_id}/ledger/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Export one tenant account's posted ledger activity |

The UTF-8 CSV contains an explicit opening-balance row followed by posted transactions and their debit-positive running balances. It includes account and journal details, debit, and credit. Drafts are excluded; account and tenant ownership are validated; invalid calendar dates and reversed ranges are rejected. Text fields are protected against spreadsheet formula injection. The dashboard enables **Export CSV** after the selected account ledger has loaded.



## Phase 1.37 — Account Ledger Excel and PDF Export

The selected account ledger can now be downloaded as Excel or PDF, using the same optional date range and debit-positive opening/running balance logic as the viewer:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `accounts/{account_id}/ledger/document-export/?export_format=xlsx` | Download a formatted Excel workbook |
| GET | `accounts/{account_id}/ledger/document-export/?export_format=pdf` | Download a printable landscape PDF |

Both formats include account identity, selected period, an explicit opening balance, posted transactions, debit and credit totals, and the closing debit-positive balance. Draft journals are excluded. The endpoint validates tenant/account ownership, active membership, calendar dates, and date-range order. The dashboard exposes both downloads after an account ledger has been loaded. These are read-only management reports, not statutory financial statements.


## Phase 1.38 — General Ledger Excel and PDF Export

The workspace-wide General Ledger supports formatted Excel and printable PDF exports alongside CSV:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `general-ledger/document-export/?export_format=xlsx` | Download a formatted Excel workbook |
| GET | `general-ledger/document-export/?export_format=pdf` | Download a printable landscape PDF |

Both formats use the selected posting-date range, include posted journal lines across all tenant accounts, and show debit and credit totals. Draft journals are excluded. The endpoint validates active tenant membership and date ranges; spreadsheet text cells are protected against formula injection. The dashboard exposes both downloads after loading the General Ledger. This is a read-only management report, not a statutory filing.



## Phase 1.39 — Financial Statement Excel and PDF Export

The Financial Reporting Center can export Profit & Loss, Balance Sheet, and Cash Flow together as a formatted Excel workbook or printable landscape PDF:

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `reports/document-export/?export_format=xlsx&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Download a workbook with separate Profit and Loss, Balance Sheet, and Cash Flow sheets |
| GET | `reports/document-export/?export_format=pdf&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` | Download a combined printable financial statement report |

Both dates are required and validated. The export reuses the existing tenant-scoped report calculations and includes posted journal entries only. The dashboard enables Excel/PDF downloads after all three reports have loaded. These are read-only management reports, not statutory financial statements or FBR filings. Cash-flow classification limitations continue to apply.


## Comparative Profit & Loss — Phase 1.40

Use **Compare with previous period** in the Financial Reporting Center after choosing a valid date range. The API compares the selected dates against the immediately preceding equal-length period and returns summary and account-level income, expense, and net-profit variances.

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-profit-and-loss/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Both dates are required. Draft journals are excluded. When the previous amount is zero, percentage variance is null. The endpoint is tenant-scoped and read-only.


## Comparative Balance Sheet — Phase 1.41

Choose a report end date and use **Compare Balance Sheet year over year**. The comparison date is the same calendar day one year earlier (February 29 maps to February 28 in a non-leap year). Summary totals and account-level balances show current, previous-year, absolute variance, and percentage variance.

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-balance-sheet/?as_of_date=YYYY-MM-DD`

Only posted journal entries from the active tenant are included. A zero prior-year balance produces a null percentage variance.


## Phase 1.42 — Comparative Cash Flow

`GET reports/comparative-cash-flow/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` compares cash-flow metrics for the selected date range with the immediately preceding equal-length calendar period. It returns opening and closing cash/bank, operating, investing, financing, unclassified and net cash movement, with current/previous amounts and variances. Only posted journals are included. The same active cash/bank account selection and counterpart cash-flow category rules as the Cash Flow Statement are applied. A zero previous-period amount yields a null percentage variance. The report is tenant-scoped and read-only; it is not a full IAS 7 indirect-method statement or statutory filing.

## Phase 1.43 — Trial Balance Movement

`GET reports/trial-balance-movement/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` returns each active account's opening debit/credit balance, period debit/credit movement, and closing debit/credit balance. Opening is derived from posted entries before the period start; period movement uses posted entries within the inclusive range; closing equals opening plus period debits less period credits. Totals and balance checks are returned for all three stages. The endpoint is tenant-scoped, read-only, and requires both dates.