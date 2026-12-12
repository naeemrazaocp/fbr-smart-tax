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
