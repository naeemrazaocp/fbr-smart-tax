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
