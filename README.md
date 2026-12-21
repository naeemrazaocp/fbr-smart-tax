# FBR Smart Tax ERP

**By OraSoft Technologies** — a Pakistan-focused, multi-tenant SaaS accounting and tax ERP.

## Technology baseline
- Backend: Python 3.12+ / Django 5.2 / Django REST Framework
- Frontend: React 19 + TypeScript + Vite
- Database: MySQL 8.4 LTS
- Background processing: Celery + Redis (planned)
- Deployment: Docker on a cloud VPS

## Repository structure

```text
backend/
  apps/
    accounts/       # Registration, email login, password reset
    tenants/        # Tenants, memberships, invitations
    accounting/     # Chart of accounts, periods, journals, financial statements
  config/           # Django settings and entrypoints
  manage.py
  requirements.txt
frontend/
  src/
    App.tsx         # Authentication and tenant team dashboard
    styles.css      # Responsive dashboard styling
  package.json
docs/
  phase-1-foundation.md
docker-compose.yml
```

## Start the database
Run these commands from the repository root (Windows PowerShell):

```powershell
Copy-Item .env.example .env
```

Edit the new `.env` file and replace `DJANGO_SECRET_KEY`, `MYSQL_PASSWORD`, and `MYSQL_ROOT_PASSWORD` with local development values. Keep the MySQL values consistent with the credentials used by Django. Then start MySQL:

```powershell
docker compose up -d mysql
docker compose ps
```

Wait until the MySQL service reports healthy before running backend migrations. The database is published on `127.0.0.1:3306` only.

## Set up the backend
Open a terminal at the repository root. For Windows PowerShell, run:

```powershell
Set-Location backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
python manage.py check
python manage.py migrate
python manage.py runserver
```

If PowerShell blocks virtual-environment activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` in that terminal, then activate again. On macOS/Linux, use `python3 -m venv .venv` and `source .venv/bin/activate` instead.

For local email testing, the console email backend prints messages in the terminal. Configure the SMTP variables in the root `.env` file to send real invitation and password-reset emails.

## Set up the frontend

Open a second terminal at the repository root (leave the backend running):

```powershell
Set-Location frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Vite serves the app at `http://localhost:5173`. The default API URL is `http://127.0.0.1:8000/api/v1`. Set `VITE_API_BASE_URL` in `frontend/.env` when the backend runs at another address. Django's `CORS_ALLOWED_ORIGINS` defaults to `http://localhost:5173`; add the exact frontend origin to the backend `.env` if you use another host or port.

## Phase 1.7 — Team management dashboard

The React dashboard currently provides:
- Account registration and email/password sign-in.
- Automatic access-token refresh while the refresh token remains valid; authentication data is kept in tab-scoped session storage and cleared when refresh fails.
- Listing and switching between the signed-in user's active workspaces.
- Creating a business workspace.
- Listing team members and their current roles/status.
- Inviting team members by email.
- Accepting an invitation from its email link after signing in with the invited email.
- Updating eligible member roles and activating/deactivating memberships.
- Viewing invitation history and status.

The UI respects the current API role boundaries: only Owners can grant Administrator access; Owners and Administrators can manage team access; an Owner membership cannot be edited through the member endpoint.

## API overview

Authentication routes are under `/api/v1/auth/`:
- `POST register/` — create an account.
- `POST token/` — obtain JWT tokens using email and password.
- `POST token/refresh/` — refresh an access token.
- `POST password-reset/` — request a password-reset email.
- `POST password-reset/confirm/` — confirm a reset with `uid`, `token`, and `new_password`.

Tenant routes are under `/api/v1/tenants/`:
- `GET /` — list the current user's active tenant memberships.
- `POST register/` — create a tenant and assign the current user as Owner.
- `GET /{tenant_id}/members/` — list tenant members (Owner/Admin).
- `POST /{tenant_id}/members/` — add an existing registered user (Owner/Admin).
- `PATCH /{tenant_id}/members/{membership_id}/` — update an eligible member's role or active status.
- `GET /{tenant_id}/invitations/` — list invitation records (Owner/Admin).
- `POST /{tenant_id}/invitations/` — send an invitation (Owner/Admin; only Owner can invite an Admin).
- `POST /invitations/accept/` — accept an invitation while authenticated as its invited email address.

Invitation tokens are random, stored only as SHA-256 digests, expire after seven days, and are single-use. A newly issued invitation to the same address revokes its previous pending invitation. SMTP must be configured for deployed email delivery.

## Verification and production readiness

GitHub Actions workflow run [#526](https://github.com/naeemrazaocp/fbr-smart-tax/actions/runs/50475756347) passed on commit `2692813`: Django system checks, committed-migration consistency, clean MySQL migrations, automated backend tests, and the React TypeScript/Vite production build all succeeded. This run also verifies the current Windows setup documentation commit. This verifies that commit in Linux CI; it does not replace local Windows integration testing or a production-readiness review.

This remains an early foundation, not a production-ready tax/accounting system. Before real business data is used, complete and independently verify committed database migrations, tenant-isolation tests, API throttling, secure token storage, email verification/delivery, backups, accounting controls, FBR integration compliance, and production deployment hardening. Do not commit real credentials or production secrets.

## Phase 1.9 — Accounting Core

The tenant-scoped Accounting Core is available under `/api/v1/tenants/{tenant_id}/accounting/`:
- `GET, POST account-groups/` — create and list account groups (Asset, Liability, Equity, Income, Expense).
- `GET, POST accounts/` — create and list the Chart of Accounts, including parent accounts and posting controls.
- `GET, POST fiscal-years/` — manage tenant fiscal years.
- `GET, POST periods/` — manage accounting periods within a fiscal year.
- `GET, POST journals/` — list and create balanced draft journal entries.
- `GET journals/{entry_id}/` — read journal details and debit/credit totals.
- `GET trial-balance/` — calculate the Trial Balance from posted journal lines, with optional date filters.
- `POST journals/{entry_id}/post/` — atomically validate and post a draft journal.

All accounting reads require active tenant membership. Setup writes and journal creation/posting require Owner, Administrator, or Accountant membership. Journal lines use Decimal amounts, must balance, and cannot cross tenant boundaries. Posted entries cannot be edited through the API; use a correcting journal entry.

See [Accounting Core documentation](docs/accounting-core.md) for payload guidance and verification commands. Committed migrations are maintained under each app's `migrations/` directory. CI now runs `python manage.py makemigrations --check --dry-run` before applying migrations, so model changes without matching migration files fail the build.

### Phase 1.10 — Financial Statements

The Accounting API now also exposes:
- `GET general-ledger/` — chronological posted journal lines across accounts.
- `GET accounts/{account_id}/ledger/` — account ledger with opening and running balances.
- `GET reports/profit-and-loss/` — income, expenses, and net profit.
- `GET reports/balance-sheet/?end_date=YYYY-MM-DD` — assets, liabilities, equity, and accumulated earnings as of a date.
- `GET reports/cash-flow/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD` — cash movement by operating, investing, financing, and unclassified categories.

Reports are tenant-scoped and use posted journal entries only. Configure cash/bank accounts with `is_cash_account=true` and assign cash-flow categories to counterpart accounts for better cash-flow classification. Mixed or untagged journal categories remain unclassified. See [Accounting Core documentation](docs/accounting-core.md) for assumptions and limitations.

### Phase 1.11 — Accounting controls and exports

The Accounting API now supports:
- Posting one balanced opening-balance journal per fiscal year.
- Fiscal-year closing that posts income/expense closing lines to a selected retained-earnings equity account and closes accounting periods.
- Reversing a posted journal by creating a linked, opposite-sided posted journal; the original is never edited.
- Tenant-scoped append-only application audit events.
- Trial Balance downloads in Excel (`export_format=xlsx`) and PDF (`export_format=pdf`).

See [Accounting Core documentation](docs/accounting-core.md) for payloads, controls, and limitations. Fiscal-year closing is an accounting-sensitive operation: review the balances and retained-earnings account before executing it. Audit events are application-level append-only records and should be exported to protected external storage for stronger tamper resistance.

### Phase 1.12 — Migration and tenant-access hardening

- Committed initial migrations for the custom accounts and tenant models, plus the accounting migration graph (`0001_initial` and `0002_initial`).
- CI no longer generates migrations dynamically. It checks that committed migrations match the current Django models, then applies those migrations to a clean MySQL database.
- Added regression tests confirming inactive memberships and suspended tenants cannot access accounting APIs, and malformed Trial Balance date filters return a validation error.
- The CI workflow for this phase is running against the latest commit; check the Actions run linked from the repository before treating this phase as verified.

### Phase 1.13 — Inventory & Stock Management

The initial tenant-scoped inventory foundation is available under `/api/v1/tenants/{tenant_id}/inventory/`:
- Product categories, SKU-based product master, and warehouses.
- Draft stock receipts, issues, and inward/outward adjustments.
- Atomic posting with negative-stock prevention for issue transactions.
- Stock-on-hand balances grouped by product and warehouse, with reorder-level indicators.
- Role separation: Owners, Administrators, and Accountants manage master data; Staff can record and post stock movements.
- Tenant-scoped querysets, membership checks, and cross-tenant reference validation.

Phase 1.14 adds moving weighted-average valuation: posted receipts/inward adjustments add value at entered cost, while issues/outward adjustments are costed at the current average. The stock-on-hand endpoint now includes average unit cost and inventory value. Phase 1.15 adds tenant account mapping and automatic balanced journals for receipts, issues, and stock adjustments. Stock movements link to their generated journals; journal creation is atomic with stock posting and requires an open fiscal period. Purchase/sales documents, warehouse transfers, and tax handling remain future phases. See [Inventory Core documentation](docs/inventory-core.md) for assumptions and limitations.


### Phase 1.16 — Supplier & Purchase Management

The tenant-scoped Purchasing API is available under `/api/v1/tenants/{tenant_id}/purchasing/`:
- `GET, POST suppliers/` — manage supplier records and their liability control accounts.
- `GET, POST invoices/` — create and list draft supplier purchase invoices with warehouse, products, quantities, unit costs, invoice date, and due date.
- `POST invoices/{invoice_id}/post/` — receive stock, create the inventory/GRNI journal through the inventory posting workflow, then clear GRNI to the supplier payable account with a second balanced journal.
- Posting is atomic: stock, both journals, invoice status, and audit event roll back together if any step fails.
- Only Owner, Administrator, and Accountant roles can create or post supplier/purchase records; active tenant members can read them.

Purchase invoices currently use a **pre-tax subtotal**. Sales tax, input tax credits, withholding tax, supplier payments, purchase returns, and FBR e-invoicing are intentionally not included in this phase; tax treatment must be configured and verified against applicable official rules before production use. Configure Inventory Account Mapping and an active, postable liability account for each supplier before posting.
See [Purchasing Core documentation](docs/purchasing-core.md).


### Phase 1.17 — Customer Management & Sales Invoicing

The tenant-scoped Sales API is available under `/api/v1/tenants/{tenant_id}/sales/`:
- `GET, POST customers/` — manage customer records and their receivable control accounts.
- `GET, POST invoices/` — create and list draft sales invoices with a selected warehouse, product quantities, unit prices, and revenue account.
- `POST invoices/{invoice_id}/post/` — create a stock issue, calculate moving-average cost, post the COGS/Inventory journal, then post the Customer Receivable/Sales Revenue journal.
- Posting is atomic: inventory deduction, journals, invoice status, and audit event roll back together if posting fails.
- Only Owner, Administrator, and Accountant roles can create or post sales records; active tenant members can read them.

Sales invoice totals are pre-tax in this phase. Sales tax, withholding tax, customer receipts, credit notes, sales returns, discounts, and FBR e-invoicing are future work. Configure inventory account mapping and active customer receivable/revenue accounts before posting. See [Sales Core documentation](docs/sales-core.md).



### Phase 1.18 — Cash/Bank, Customer Receipts & Supplier Payments

The tenant-scoped Treasury API is available under `/api/v1/tenants/{tenant_id}/treasury/`:
- `GET, POST cash-bank-accounts/` — map cash/bank book accounts to existing cash-designated GL asset accounts.
- `GET, POST customer-receipts/` and `POST customer-receipts/{id}/post/` — record partial/full customer invoice receipts (Dr Cash/Bank, Cr Receivable).
- `GET, POST supplier-payments/` and `POST supplier-payments/{id}/post/` — record partial/full supplier invoice payments (Dr Payable, Cr Cash/Bank).
- Posting requires an open accounting period, enforces tenant scope and invoice balances, and atomically creates balanced journals and audit events.
- Only Owner, Administrator, and Accountant roles can create or post treasury records; active tenant members can read them.

This first version applies each receipt/payment to one posted invoice, uses pre-tax invoice totals, and does not yet include bank reconciliation, transfers, fees, multi-invoice allocation, or tax handling. See [Treasury Core documentation](docs/treasury-core.md).


### Phase 1.19 — Receivables & Payables Aging Reports

The Treasury API now provides:
- \`GET reports/receivables-aging/?as_of=YYYY-MM-DD\` — posted customer invoices, posted receipts, remaining balances, and aging buckets.
- \`GET reports/payables-aging/?as_of=YYYY-MM-DD\` — posted supplier invoices, posted payments, remaining balances, and aging buckets.
- Aging uses due date (or invoice date when no due date is set), grouped into current, 1–30, 31–60, 61–90, and over-90-day buckets.
- Reports exclude draft invoices and draft receipts/payments, omit fully settled invoices, and remain tenant-scoped.

These reports use the existing single-invoice allocation model and pre-tax invoice totals. Multi-currency, tax-inclusive balances, credit/debit notes, and unapplied payments are not included. See [Treasury Aging documentation](docs/treasury-aging.md).


### Phase 1.20 — Sales Credit Notes & Purchase Returns

The tenant-scoped Returns API is available under \`/api/v1/tenants/{tenant_id}/returns/\`:
- \`GET, POST credit-notes/\` and \`POST credit-notes/{note_id}/post/\` — issue customer credit notes against posted sales invoices, restore returned stock at the original sale cost, and post Sales Returns/Receivable and Inventory/COGS journals.
- \`GET, POST purchase-returns/\` and \`POST purchase-returns/{return_id}/post/\` — return received goods against posted purchase invoices; reduce inventory at moving weighted-average carrying value, supplier payable at original invoice price, reverse proportional input tax, and post any difference to a configured purchase-price variance expense account.
- Cumulative returned quantities cannot exceed the original invoice quantities.
- Posting is atomic and creates audit events; only Owner, Administrator, and Accountant roles can create or post returns.

Returns are single-currency. Sales credit notes reverse original output tax and purchase returns reverse proportional original input tax. Purchase returns require a configured variance expense account when invoice return value differs from inventory carrying value. FBR digital credit-note reporting and settlement of credit balances remain future work. See [Returns Core documentation](docs/returns-core.md).


### Phase 1.21 — Configurable Tax Management Foundation

The tenant-scoped Taxation API is available under `/api/v1/tenants/{tenant_id}/taxation/`:
- `GET, POST codes/` — define output sales tax, input sales tax, withholding payable, and withholding receivable codes.
- `GET, POST rates/` — configure percentage rates with effective-from/effective-to dates; overlapping periods for one tax code are rejected.
- `GET, POST account-mappings/` — map tax codes to same-tenant posting accounts with the expected asset/liability account type.
- `POST calculate/` — calculate tax for a tax code, transaction date, and taxable amount using the effective rate.

Rates are tenant-configurable; no statutory Pakistan/FBR percentage is preloaded. This phase provides tax setup and calculation only: invoice posting, withholding settlement, tax-period returns, and FBR digital integration are not yet connected. Verify tax rates, exemptions, and filing treatment against current official FBR guidance before use. See [Taxation Core documentation](docs/taxation-core.md).


### Phase 1.22 — Sales/Purchase Tax Posting and Credit-Note Reversal

Sales and purchase invoice lines can optionally reference tenant-configured output/input tax codes. The selected effective rate and tax amount are stored as immutable line snapshots. Sales posting debits receivables gross and credits output tax; purchase posting debits recoverable input tax separately while keeping tax out of inventory cost. Sales credit notes reverse the original line's tax snapshot, and purchase returns reverse the original input-tax snapshot proportionally with cumulative rounding reconciliation. Statutory tax returns and FBR electronic invoicing remain future work. See [Sales and Purchase Tax Integration](docs/invoice-tax-integration.md).


### Phase 1.23 — Withholding Tax on Customer Receipts & Supplier Payments

Treasury receipts and payments now accept an optional configured withholding tax code. The system snapshots the effective rate and calculated withholding amount. The receipt/payment `amount` is the gross invoice balance settled; the actual cash/bank movement is the net amount after withholding.

- Customer receipt: Dr Cash/Bank (net), Dr Withholding Receivable, Cr Customer Receivable (gross).
- Supplier payment: Dr Supplier Payable (gross), Cr Cash/Bank (net), Cr Withholding Payable.
- Partial settlements remain supported, and invoice balance checks use gross invoice totals including invoice sales/input tax.
- Aging reports deduct gross settlement amounts so WHT does not remain incorrectly outstanding.
- Tax-code type, applicability, tenant, effective rate, and GL mapping are validated at creation and posting.

WHT rates are not hard-coded. Certificates, statutory statements, FBR submissions, and purchase-return input-tax reversals remain future work. Review configured treatment against current FBR rules before production use. See [Withholding Tax Settlements documentation](docs/withholding-tax-settlements.md).



### Phase 1.24 — Tax Reports & Reconciliation

The Taxation API now exposes `GET /api/v1/tenants/{tenant_id}/taxation/reports/summary/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`:
- Output and input sales-tax activity, net sales-tax payable position, and withholding payable/receivable positions.
- Tax-code summary with debit/credit activity and general-ledger reconciliation.
- Transaction register sourced from posted journal lines, including invoice tax postings, sales credit-note reversals, and withholding settlement journals.
- Required date-range validation, tenant scoping, and posted-entry-only reporting.

This is a GL-based management report, not a statutory FBR return or filing. Use dedicated GL accounts per tax code for reliable attribution. Shared mappings are flagged. Rates remain configurable and must be verified against current official rules. See [Tax Reports & Reconciliation](docs/tax-reports-reconciliation.md).



### Phase 1.25 — Bank Reconciliation & Cash Management

The Treasury API now supports manual bank-statement reconciliation:
- Create tenant-scoped bank statements with statement opening/closing balances and book opening balance.
- Add statement lines with positive deposits and negative withdrawals.
- Match each statement line to one posted journal line on the selected bank GL account; exact amount, date range, tenant, and account are validated.
- Reconcile only when all statement lines are matched, statement movement agrees to the bank closing balance, and posted GL movement agrees to that same closing balance.
- Successful reconciliations are locked and create an accounting audit event; unmatched or out-of-balance statements remain open.

CSV/OFX/MT940 imports, bank feeds, automatic fuzzy matching, fees, and adjustment journals remain future work. See [Bank Reconciliation](docs/bank-reconciliation.md).


### Phase 1.26 — Bank Statement CSV Import

Bank statements can now import UTF-8 CSV transaction rows through the Treasury API. The import validates required columns, dates, signed non-zero amounts, decimal precision, file/row limits, statement period, and duplicate transactions. Imports are all-or-nothing; invalid or duplicate rows reject the entire file. Raw CSV files are parsed in memory and not stored. See [Bank Reconciliation documentation](docs/bank-reconciliation.md).



### Phase 1.27 — Bank Reconciliation Dashboard & Suggested Matching

The Treasury workspace now exposes statement-level reconciliation metrics, matched/unmatched counts, bank/book movement and closing-balance differences. It also suggests unused posted GL journal lines only when tenant, bank account, statement period, and exact signed amount match. Reference similarity is a ranking hint, not a matching rule. Users must explicitly approve each match; no automatic matching or journal posting occurs. See [Bank Reconciliation](docs/bank-reconciliation.md).


### Phase 1.28 — Financial Reporting Center

The workspace dashboard now includes a Financial Reporting Center that runs the existing tenant-scoped Profit & Loss, Balance Sheet, and Cash Flow reports for a selected date range. The Balance Sheet uses the selected end date as its as-of date. Reports use posted journal entries only and display the cash-flow classification note and unclassified movements. This is a management reporting interface, not a statutory filing or a full IAS 7 indirect-method statement. See [Financial Reporting Center](docs/financial-reporting-center.md).

### Phase 1.29 — Accounting Audit Trail Search & Pagination

The accounting audit-trail endpoint now supports tenant-scoped filtering by action, object type, object ID, and creation-date range. Results are returned newest first in a paginated response with a total count; page size is configurable from 1 to 100. Invalid date ranges and pagination values are rejected. Access remains restricted to Owners, Administrators, and Accountants. See [Audit Trail Search](docs/audit-trail-search.md).

### Phase 1.30 — Accounting Audit Trail Viewer

The workspace dashboard now provides a read-only Accounting Audit Trail for Owners, Administrators, and Accountants. Users can filter by action, object type, object ID, and date range, then browse results in pages of 25. The viewer displays event time, actor, target record, and recorded metadata. It uses the tenant-scoped Phase 1.29 endpoint; it does not modify or delete audit events. See [Accounting Audit Trail Viewer](docs/audit-trail-search.md#dashboard-viewer).


### Phase 1.31 — Accounting Audit Trail CSV Export

Owners, Administrators, and Accountants can export all audit events matching the viewer's action, object type, object ID, and date filters as a UTF-8 CSV file. The tenant-scoped read-only export includes event time, actor, action, object reference, and metadata. It exports the full filtered result set rather than only the visible page, and applies spreadsheet formula-injection safeguards to text fields. The dashboard provides an **Export filtered CSV** action. See [Audit Trail Search and CSV Export](docs/audit-trail-search.md#csv-export--phase-131).


### Phase 1.32 — Trial Balance Export Center

The workspace dashboard now provides Excel (XLSX) and PDF Trial Balance downloads with optional posting-date filters. Exports are tenant-scoped, include posted journal entries only, and require an active tenant membership. Invalid date ranges are rejected. The export is read-only and does not modify accounting records. See [Financial Reporting Center](docs/financial-reporting-center.md#trial-balance-exports--phase-132).


### Phase 1.33 — Account Ledger Viewer

The workspace dashboard now includes an Account Ledger panel. Users can load active tenant accounts, select an account, choose an optional posting-date range, and review posted transactions with opening and running debit-positive net balances. Draft entries are excluded; the viewer is tenant-scoped and read-only. See [Financial Reporting Center](docs/financial-reporting-center.md#account-ledger-viewer--phase-133).


### Phase 1.34 — General Ledger Viewer

The workspace dashboard includes a General Ledger panel for viewing posted journal lines across all tenant accounts, filtered by optional posting dates. It displays journal/account details, debit and credit amounts, and summary totals. The report is read-only and tenant-scoped. See [Financial Reporting Center](docs/financial-reporting-center.md#general-ledger-viewer--phase-1-34).


### Phase 1.35 — General Ledger CSV Export

The workspace General Ledger now supports downloading the loaded date-filtered report as a UTF-8 CSV file. The export includes posted journal lines across all accounts, with journal and account details, debit, and credit. It is tenant-scoped and read-only, excludes drafts, validates date ranges, and protects text fields against spreadsheet formula injection. See [Accounting Core documentation](docs/accounting-core.md#phase-135--general-ledger-csv-export).


### Phase 1.36 — Account Ledger CSV Export

The Account Ledger panel now supports exporting the selected account and date-filtered activity to UTF-8 CSV. The file starts with an explicit opening-balance row, then lists posted transactions with debit-positive running balances. It is tenant-scoped, read-only, excludes drafts, validates date ranges, and protects spreadsheet text fields against formula injection. See [Accounting Core documentation](docs/accounting-core.md#phase-136--account-ledger-csv-export).


### Phase 1.37 — Account Ledger Excel and PDF Export

The account ledger now supports formatted Excel and printable PDF downloads for the selected account and date range. Both include opening balance, posted transactions, debit/credit totals, and closing running balance; drafts are excluded. See [Accounting Core documentation](docs/accounting-core.md).


### Phase 1.38 — General Ledger Excel and PDF Export

The workspace-wide General Ledger now supports formatted Excel and printable PDF downloads in addition to CSV. Exports respect the selected date range, include posted journal lines and debit/credit totals, and exclude drafts. See [Accounting Core documentation](docs/accounting-core.md).


### Phase 1.39 — Financial Statement Excel and PDF Export

The Financial Reporting Center now exports Profit & Loss, Balance Sheet, and Cash Flow together as a formatted Excel workbook (three worksheets) or printable PDF. Downloads use the selected reporting period and reuse the existing posted-journal-only report calculations. Both dates are required; tenant membership and date validation apply. These are read-only management reports, not statutory financial statements or FBR filings. See [Financial Reporting Center](docs/financial-reporting-center.md#financial-statement-downloads--phase-139).


### Phase 1.40 — Comparative Profit & Loss

Added current-versus-previous equal-length period comparison to the Financial Reporting Center. Displays income, expenses, net profit, and account-level variance amounts and percentages. Only posted entries are included; percentage variance is null where the previous-period amount is zero. The API requires a valid start/end date range and is tenant-scoped and read-only. See [Financial Reporting Center](docs/financial-reporting-center.md#comparative-profit--loss--phase-140).


### Phase 1.41 — Comparative Balance Sheet

Added a year-over-year Balance Sheet comparison at the selected as-of date against the same calendar date one year earlier. Includes Assets, Liabilities, Equity and account-level balances with absolute and percentage variance. Leap-day dates map to February 28 in the prior non-leap year; zero prior balances have no percentage variance. Tenant-scoped, posted-entry-only and read-only. See [Financial Reporting Center](docs/financial-reporting-center.md#comparative-balance-sheet--phase-141).


### Phase 1.55 — Monthly Financial KPI Trend Chart

The Financial KPI dashboard now visualizes the monthly income and expenses series returned by the Phase 1.54 trend endpoint. The grouped column chart scales both series against a shared range, provides accessible chart labeling and per-bar values on hover, and retains the detailed monthly KPI table for exact figures. This is a read-only management visualization; it does not alter accounting data or change the underlying KPI calculations.


### Phase 1.56 — Monthly Financial KPI Trend Export

The monthly KPI trend can now be downloaded as a formatted Excel workbook or landscape PDF. Exports include each month’s covered dates, income, expenses, net profit, and all five KPI percentages, preserve partial first/last months, and enforce the existing 24-calendar-month limit. The export is read-only and tenant-scoped; these are management indicators, not statutory filings. See [Financial Reporting Center](docs/financial-reporting-center.md#monthly-financial-kpi-trend-exports--phase-156).


### Phase 1.57 — Monthly Cash Flow Trend

Added a tenant-scoped monthly cash flow trend API and Financial Reporting Center table. It shows opening/closing cash and bank plus operating, investing, financing, unclassified and net cash movements for each covered month. Partial-month ranges are supported, the 24-calendar-month limit is enforced, and posted-entry classification follows the existing cash-flow statement logic. Management reporting only; not a statutory cash flow statement or filing.


### Phase 1.58 — Monthly Cash Flow Trend Export

Added formatted Excel and landscape PDF downloads for the monthly cash flow trend, including opening/closing balances, all cash-flow categories, unclassified movements and net change. Existing date-range and tenant access restrictions apply; only posted entries are included. This management report is not a statutory IAS 7 statement or filing.


### Phase 1.59 — Monthly Cash Flow Trend Chart

The Financial Reporting Center now visualizes monthly operating, investing, financing, unclassified, and net cash movements in a grouped chart. Positive and negative values appear on opposite sides of a shared zero baseline; hover labels expose category values. The existing monthly detail table and Excel/PDF exports remain available. This is a read-only management visualization, not a statutory IAS 7 statement.


### Phase 1.60 — Monthly Cash Flow Trend Summary

Added period summary figures to the monthly cash flow trend: total operating, investing, financing, unclassified and net cash movements, plus the final covered month's closing cash/bank balance. Movement figures are summed across covered months; closing cash is taken from the final month, not added. The read-only summary uses the existing tenant-scoped posted-entry trend data.


### Phase 1.61 — Month-over-Month Cash Flow Movement Analysis

The monthly cash flow trend now includes a month-over-month analysis of net cash movement, showing each month's net change, its absolute variance from the previous month, and percentage variance. The first month has no comparison, and percentage variance is N/A when the previous month's movement is zero. This read-only analysis uses the existing tenant-scoped, posted-entry-only trend data.


### Phase 1.62 — Monthly Cash Flow Trend CSV Export

The Financial Reporting Center now supports downloading the loaded monthly cash flow trend as CSV alongside Excel and PDF. The CSV includes each month's covered dates, opening and closing cash/bank, operating, investing, financing and unclassified cash flow, and net cash movement. Text fields are quoted and formula-like text is neutralized; numeric amounts remain numeric. The export uses the already loaded tenant-scoped, posted-entry-only trend data and does not modify accounting records.


### Phase 1.63 — Month-over-Month Cash Flow Analysis in CSV

Extended the monthly cash flow trend CSV with the absolute change in net cash movement versus the preceding month and its percentage change. The first month has blank comparison values; percentage change is blank when the preceding month's movement is zero. The calculation matches the on-screen month-over-month analysis and uses the existing loaded tenant-scoped, posted-entry-only data. This remains a read-only client-side export.

### Phase 1.64 — Cumulative Net Cash Movement

The monthly cash flow trend table and CSV now show the running cumulative total of net cash movements from the first covered month through each month. This is shown separately from closing cash/bank, which includes the opening balance before the selected range. Amounts are accumulated to two decimal places from the existing tenant-scoped, posted-entry-only trend data. The feature is read-only.
