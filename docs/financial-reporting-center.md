# Financial Reporting Center

## Overview

Phase 1.28 adds a dashboard interface for the tenant-scoped financial statement endpoints already provided by the Accounting API. It does not create or post accounting entries.

## Dashboard reports

From an authenticated workspace, select a start and end date and choose **Generate reports**. The dashboard requests:

- Profit & Loss for the selected start and end dates.
- Balance Sheet as of the selected end date.
- Cash Flow for the selected start and end dates.

All three reports use posted journal entries only. The Balance Sheet displays whether total assets equal liabilities plus equity and current/accumulated earnings.

## Cash-flow interpretation

Cash movements are grouped using the `cash_flow_category` configured on counterpart GL accounts. Mixed or missing categories remain in the unclassified section; the system does not guess a category. This is a foundational management report, not a full IAS 7 indirect-method statement or a statutory tax filing.

## Access and safety

The dashboard uses the existing authenticated accounting report endpoints and tenant membership permissions. It is read-only: generating reports does not alter accounts, journal entries, balances, or reconciliation status.

## API endpoints used

- `GET /api/v1/tenants/{tenant_id}/accounting/reports/profit-and-loss/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`
- `GET /api/v1/tenants/{tenant_id}/accounting/reports/balance-sheet/?end_date=YYYY-MM-DD`
- `GET /api/v1/tenants/{tenant_id}/accounting/reports/cash-flow/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

## Limitations

- Reports reflect posted journal entries only.
- Amounts are shown in the tenant's accounting currency context; multi-currency consolidation is not implemented.
- Cash-flow grouping depends on GL account classifications and can include unclassified amounts.
- Review account classifications and financial statement outputs with a qualified accountant before relying on them for statutory or external reporting.


## Trial Balance exports — Phase 1.32

The workspace dashboard includes a Trial Balance export panel with Excel (XLSX) and PDF downloads. Users can set an optional start and end posting date. Only posted journal entries for the active tenant are included; each account's debit or credit net balance is calculated within the selected date range. The endpoint is:

`GET /api/v1/tenants/{tenant_id}/accounting/trial-balance/export/?export_format=xlsx&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Use `export_format=pdf` for PDF. Dates are optional but must be valid calendar dates, and the start date cannot be after the end date. Access requires an active tenant membership. The feature is read-only and does not post or alter accounting records.


## Account ledger viewer — Phase 1.33

The workspace dashboard provides an Account Ledger panel. Load the active workspace's accounts, select an account, choose an optional posting-date range, and view its posted journal transactions. The ledger displays the debit-positive net opening balance before the selected start date, each transaction's debit and credit, and a running debit-positive net balance. Credit balances appear as negative net balances.

The viewer calls:

`GET /api/v1/tenants/{tenant_id}/accounting/accounts/{account_id}/ledger/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Dates are optional and must use valid `YYYY-MM-DD` values; the start date cannot follow the end date. The endpoint is tenant-scoped and requires active tenant membership. Draft journals are excluded. The panel is read-only and does not create, edit, reverse, or post accounting entries.


## General Ledger viewer — Phase 1.34

The workspace dashboard includes a General Ledger panel that lists journal lines across all tenant accounts for an optional posting-date range. Each row shows posting date, journal number, account code and name, narration/description, debit, and credit. Summary totals are calculated from the displayed lines.

The viewer calls:

`GET /api/v1/tenants/{tenant_id}/accounting/general-ledger/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Dates are optional and must be valid `YYYY-MM-DD` values; the start date cannot follow the end date. The endpoint is tenant-scoped and requires active tenant membership. Only posted journal entries are included. This is a read-only management report; it does not create or change accounting records.


## Financial statement downloads — Phase 1.39

After generating all three reports for a selected period, use **Export Excel** or **Export PDF**. The tenant-scoped export endpoint is:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/document-export/?export_format=xlsx&start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Use `export_format=pdf` for a printable landscape PDF. Both dates are required. Excel contains separate Profit and Loss, Balance Sheet, and Cash Flow worksheets; PDF combines the same management reports. Calculations are reused from the existing financial statement endpoints, so posted-entry-only rules and cash-flow classification behavior remain consistent. This export does not create or modify accounting records and is not a statutory FBR filing or a full IAS 7 indirect-method statement.


## Comparative Profit & Loss — Phase 1.40

The dashboard can compare the selected Profit & Loss period with the immediately preceding period of equal length. The comparison includes income, expenses, net profit, and account-level current/previous amounts, absolute variance, and percentage variance. Only posted journal entries from the active tenant are included.

API:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-profit-and-loss/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Both dates are required and must form a valid, non-reversed range. The previous period ends on the day before the selected start date and spans the same number of calendar days. Percentage variance is returned as null when the previous amount is zero, avoiding misleading or undefined percentages. The endpoint is read-only and does not alter accounting records. It is a management comparison, not a statutory filing.


## Comparative Balance Sheet — Phase 1.41

The Financial Reporting Center supports a year-over-year Balance Sheet comparison at the selected as-of date and the same calendar date one year earlier. The report compares Assets, Liabilities, Equity, and each account's balance, showing current, previous-year, absolute variance, and percentage variance. Only posted journal entries are included.

API:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-balance-sheet/?as_of_date=YYYY-MM-DD`

The date is required and must be a valid calendar date. For February 29, the prior-year comparison uses February 28. Percentage variance is null when the previous-year balance is zero. The report is tenant-scoped and read-only; it is a management comparison, not a statutory filing.


## Comparative Cash Flow — Phase 1.42

The Financial Reporting Center can compare a selected Cash Flow period with the immediately preceding period of equal calendar length. The comparison includes opening and closing cash/bank, operating, investing, financing and unclassified cash flow, and net change in cash. Each metric shows current and previous amounts, absolute variance, and percentage variance. Only posted journals are included and the existing cash-flow account classification rules are retained.

API:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-cash-flow/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Both dates are required and must form a valid, non-reversed range. Percentage variance is null when the previous-period amount is zero. This tenant-scoped, read-only management comparison is not a full IAS 7 indirect-method statement or a statutory filing.

## Trial Balance Movement — Phase 1.43

The Trial Balance workspace includes a read-only movement report with opening debit/credit balances, period debit/credit activity, and closing debit/credit balances for every active account. The report uses posted journal entries only and shows totals and separate balance checks for opening, period movement, and closing balances.

API:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/trial-balance-movement/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Both dates are required. The opening balance includes posted entries before the selected start date; period movement includes posted entries within the inclusive selected range. Closing balance is opening balance plus period debits less period credits. This is a management report and does not change accounting records.

## Trial Balance Movement exports — Phase 1.44

The Trial Balance Movement panel supports Excel and PDF downloads for the selected date range. The export contains account code, account name, account type, opening debit/credit, period debit/credit, closing debit/credit, and grand totals. Opening balances include posted entries before the selected start date; period movement includes posted entries within the inclusive date range. Closing balances equal opening net balance plus period debits less period credits.

API:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/trial-balance-movement/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&export_format=xlsx`

Use `export_format=pdf` for a landscape PDF. Both valid dates are required, and start_date cannot follow end_date. Exports are tenant-scoped, include active accounts and posted journal entries only, and do not modify accounting data. These are management reports, not statutory filings.


## Comparative Trial Balance — Phase 1.45

The Financial Reporting Center includes an account-level comparative Trial Balance. It compares cumulative posted balances as of the selected period end with cumulative balances as of the day immediately before the selected period start. Each account displays signed debit-positive / credit-negative balances, absolute variance and variance percentage. Summary debit and credit totals are shown for both dates with balance checks. Percentage variance is null when the prior balance is zero.

API: `GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-trial-balance/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

The endpoint requires both valid dates, is tenant-scoped and read-only, and excludes draft journals. It includes accounts with posted activity by each comparison date. This is a management comparison, not a statutory filing.


## Comparative Trial Balance exports — Phase 1.46

After loading Comparative Trial Balance for a selected date range, use **Export Excel** or **Export PDF** to download account-level previous balance, current balance, variance, and variance percentage. The report compares cumulative posted balances at the day before the selected period with balances at the selected period end. It includes only active accounts and posted entries, and requires both dates.

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-trial-balance/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&export_format=xlsx`

Use `export_format=pdf` for PDF. Access is tenant-scoped and requires active membership. The export is read-only; it does not alter accounting records. A zero prior balance has no meaningful percentage variance and is shown as N/A.


## Comparative financial reports export — Phase 1.47

The Comparative Financial Reports export creates one Excel workbook with separate Profit and Loss, Balance Sheet, Cash Flow, and Trial Balance sheets, or one combined PDF with all four sections. It compares P&L and Cash Flow over the selected date range against the immediately preceding equal-length period, and compares Balance Sheet balances at the selected end date against the same calendar date one year earlier. All figures are based on posted journal entries and are tenant-scoped.

`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-financial-reports/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&export_format=xlsx`

Use `export_format=pdf` for the combined PDF. Both dates are required and must be valid; start date cannot be after end date. The export is read-only and does not submit statutory tax returns or certify regulatory compliance.


## One-click comparative financial dashboard — Phase 1.48

The Financial Reporting Center provides **Load all comparative financial reports** to retrieve Comparative Profit & Loss, Comparative Balance Sheet, and Comparative Cash Flow together for the selected date range. The three requests run concurrently and the dashboard updates the comparison panels only after all three succeed. P&L and Cash Flow compare the selected range with the immediately preceding equal-length period; Balance Sheet compares the selected end date with the same calendar date one year earlier. The action is read-only and uses the existing tenant-scoped report APIs. Comparative Trial Balance remains available as a separate report.


## Complete comparative accounting export pack — Phase 1.49

The combined Comparative Financial Reports export includes a fourth **Trial Balance** section. It compares cumulative account balances at the selected end date with balances at the day before the selected start date. The Excel workbook contains a dedicated Trial Balance sheet with account-level current and previous signed balances, variance, and variance percentage, plus current and previous debit/credit totals. The combined PDF includes the same account-level comparison. A zero previous balance has no meaningful percentage variance and is displayed as N/A.


## Financial KPI ratios — Phase 1.50

The Financial Reporting API provides a tenant-scoped, read-only financial KPI ratios endpoint for a required start and end date:

`GET /api/v1/tenants/{tenant_id}/accounting/reports/financial-kpi-ratios/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

The response includes period income, expenses and net profit; opening and closing total assets; closing liabilities and equity including current/accumulated earnings; and these indicators:

- Net profit margin = net profit / total income × 100.
- Expense-to-income = total expenses / total income × 100.
- Liabilities-to-assets = closing total liabilities / closing total assets × 100.
- Equity-to-assets = closing equity including current/accumulated earnings / closing total assets × 100.
- Return on average assets = period net profit / average opening and closing total assets × 100.

All calculations use posted journal entries for the active tenant. The API returns the numerator, denominator, formula and percentage for each metric. A percentage is null when its denominator is zero; it does not substitute zero or an arbitrary value. Opening assets are measured on the day before the selected start date.

These are general management indicators, not a substitute for reviewed financial statements. The current chart of accounts does not distinguish current from non-current assets or liabilities, so this endpoint deliberately does not claim to calculate current ratio, quick ratio or working capital. It does not infer statutory classifications or submit tax returns.


## Financial KPI dashboard — Phase 1.51

The Financial Reporting Center includes a Financial KPI Dashboard. After selecting the reporting period, users can calculate and review five read-only indicators from the `financial-kpi-ratios` API:

- Net profit margin
- Expense-to-income
- Liabilities-to-assets
- Equity-to-assets
- Return on average assets

The dashboard displays each percentage, its formula, numerator and denominator, and supporting period totals. It shows N/A when the API returns a null percentage because the denominator is zero. The dashboard does not present current ratio or quick ratio because current/non-current account classifications are not yet available. Values are management indicators, not a statutory filing or assurance opinion.


## Financial KPI exports — Phase 1.52

After calculating the Financial KPI Dashboard for a selected date range, users can export the five management indicators and their calculation inputs to Excel or PDF.

API:
`GET /api/v1/tenants/{tenant_id}/accounting/reports/financial-kpi-ratios/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&export_format=xlsx`

Use `export_format=pdf` for a landscape PDF. Both dates are required and validated by the underlying KPI report. The export includes each indicator's numerator, denominator, formula and result, plus supporting period totals. Null ratios are shown as N/A. It is tenant-scoped, read-only, and based on posted journal entries; these management indicators are not statutory filings.


## Comparative Financial KPI ratios — Phase 1.53

The Financial Reporting Center can compare the five management KPI ratios for a selected date range with the immediately preceding equal-length calendar period.

API:
`GET /api/v1/tenants/{tenant_id}/accounting/reports/comparative-financial-kpi-ratios/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

The response provides current and previous ratio percentages, percentage-point variance, and relative variance percentage. Relative variance is N/A when the prior ratio is zero or either ratio is unavailable. Both periods use posted entries for the same tenant. These are management comparisons, not statutory financial ratios or filings.


## Monthly Financial KPI Trend — Phase 1.54

The Financial Reporting Center can load a month-by-month series of the five management KPI ratios and supporting income, expense, and net profit totals for the selected range.

API:
`GET /api/v1/tenants/{tenant_id}/accounting/reports/financial-kpi-trend/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

The endpoint returns one point per calendar month, including partial first and last months when the selected range begins or ends mid-month. It is limited to 24 calendar months to bound query cost. Balance-sheet ratios use each month's closing balances; return on average assets uses that period's opening and closing assets. Posted entries only; management use, not statutory reporting.


## Monthly KPI trend visualization — Phase 1.55

The Financial KPI dashboard adds a grouped monthly column chart for income and expenses over the selected reporting range. Both series share a common vertical scale so their relative movement can be compared month by month. Exact amounts and all five KPI percentages remain available in the adjacent data table. The chart is read-only and uses the existing tenant-scoped Phase 1.54 trend response.


## Monthly Financial KPI trend exports — Phase 1.56

After loading the monthly KPI trend, users can download the complete selected range as a formatted Excel workbook or landscape PDF. Each month includes its actual covered start/end dates, income, expenses, net profit, and all five management KPI percentages. Partial first and last calendar months are retained exactly as in the Phase 1.54 trend endpoint.

API:
`GET /api/v1/tenants/{tenant_id}/accounting/reports/financial-kpi-trend/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&export_format=xlsx`

Use `export_format=pdf` for PDF. Both dates are required; the same 24-calendar-month limit applies. Exports are tenant-scoped, read-only, and based on posted journal entries. These are management reports, not statutory financial statements or FBR filings.


## Monthly Cash Flow Trend — Phase 1.57

The Financial Reporting Center can load a month-by-month cash and bank movement series for a selected date range.

API:
`GET /api/v1/tenants/{tenant_id}/accounting/reports/cash-flow-trend/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD`

Each monthly point includes the actual covered dates, opening and closing cash/bank, operating, investing, financing and unclassified cash flow, and net change. Closing cash for each month becomes the next month's opening cash. Partial first and last months are supported; the range is limited to 24 calendar months. The classification logic matches the existing Cash Flow Statement: a cash movement is classified only when all non-cash counterpart lines share one category; mixed or untagged movements remain unclassified. Only posted entries for the active tenant are included. This is a management trend, not a statutory IAS 7 statement or filing.


## Monthly Cash Flow Trend exports — Phase 1.58

After loading the monthly cash flow trend, users can download the selected range as a formatted Excel workbook or landscape PDF.

API:
`GET /api/v1/tenants/{tenant_id}/accounting/reports/cash-flow-trend/export/?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&export_format=xlsx`

Use `export_format=pdf` for PDF. Both dates are required; the same 24-calendar-month limit applies. Exports include opening/closing cash and bank, operating, investing, financing, unclassified and net movements for each covered month, plus the classification note. Data is tenant-scoped and based only on posted entries. These are management reports, not a statutory IAS 7 statement or filing.


## Monthly cash flow trend chart — Phase 1.59

After loading the monthly cash flow trend, the Financial Reporting Center displays a grouped chart for operating, investing, financing, unclassified, and net cash movements. Positive and negative values are plotted on opposite sides of a shared zero baseline so outflows remain visually distinct from inflows. Hovering a bar reveals its category and value. The chart complements the detailed table and Excel/PDF exports; it is read-only and uses the same tenant-scoped, posted-entry-only API data. It is a management visualization, not a statutory IAS 7 statement.


## Monthly cash flow trend summary — Phase 1.60

The monthly cash flow trend now includes period-level summary figures: summed operating, investing, financing, unclassified and net cash movements, plus the final month's closing cash/bank balance. Movement totals are calculated from the loaded monthly periods; the ending balance is taken from the last covered month and is not summed. The summary uses the same tenant-scoped, posted-entry-only trend response and does not change accounting records or calculations.


## Month-over-month cash flow movement analysis — Phase 1.61

The monthly cash flow trend now includes a read-only analysis table comparing each month's net cash movement with the immediately preceding month. It displays the current net movement, absolute change, and percentage change. The first month has no comparison; percentage change is N/A when the previous month's net movement is zero. Otherwise, percentage change is calculated as the movement difference divided by the absolute previous-month movement. The analysis uses the existing tenant-scoped, posted-entry-only trend response and does not change accounting records.


## Monthly cash flow trend CSV export — Phase 1.62

The Financial Reporting Center now offers a CSV download directly from the loaded monthly trend, with one row per month and the covered dates, opening/closing cash, each cash-flow category, and net movement. Text cells are quoted and formula-like text is neutralized; numeric amounts remain numeric CSV values. The export uses the existing tenant-scoped, posted-entry-only trend response and does not change accounting records.


## Month-over-month cash flow analysis in CSV — Phase 1.63

The monthly cash flow trend CSV now includes two additional columns: the absolute change in net cash movement compared with the immediately preceding month, and the corresponding percentage change. The first month has blank comparison values; percentage change is blank when the preceding month's net movement is zero. Otherwise, percentage change is calculated as the difference divided by the absolute preceding-month movement and is rounded to two decimal places. These columns follow the same rules as the on-screen Phase 1.61 analysis. The export remains client-side, read-only, and uses the loaded tenant-scoped, posted-entry-only trend data.

## Cumulative net cash movement — Phase 1.64

The monthly cash flow trend table and CSV export now include cumulative net cash movement from the first month in the selected range through each displayed month. The cumulative amount is the running sum of monthly net cash movements, calculated to two decimal places; it is distinct from the closing cash/bank balance, which includes the opening balance before the selected range. The calculation is read-only and uses the existing tenant-scoped, posted-entry-only trend response.
