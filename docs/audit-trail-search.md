# Accounting Audit Trail Search

The accounting audit-trail endpoint is available at:

`GET /api/v1/tenants/{tenant_id}/accounting/audit-trail/`

Only active tenant Owners, Administrators, and Accountants can access it. The endpoint is read-only and always scopes results to the tenant in the URL.

## Filters

| Query parameter | Purpose |
| --- | --- |
| `action` | Exact audit action match |
| `object_type` | Exact model/object type match |
| `object_id` | Exact object identifier match |
| `start_date` | Include events created on or after this date (`YYYY-MM-DD`) |
| `end_date` | Include events created on or before this date (`YYYY-MM-DD`) |
| `limit` | Page size; defaults to 50 and must be 1–100 |
| `offset` | Number of matching rows to skip; defaults to 0 |

Example:

```http
GET /api/v1/tenants/{tenant_id}/accounting/audit-trail/?action=journal_reversed&start_date=2026-01-01&end_date=2026-12-31&limit=25&offset=0
```

## Response

The response contains `count`, `limit`, `offset`, and a `results` array. Each result includes the event ID, actor ID and email (when available), action, object type and ID, metadata, and timestamp.

Events are ordered newest first. A request with invalid dates, a start date after the end date, a page size outside 1–100, or a negative offset returns a validation error.

## Security and limitations

- Tenant isolation is enforced in the database query; callers cannot request another tenant's events through query parameters.
- This endpoint does not create, edit, or delete audit events.
- It exposes the audit events currently written by application workflows. It does not imply that every read or every business action in the product is already audited.
- Audit metadata may contain business context; protect access to this endpoint and avoid placing secrets or credentials in audit metadata.

## Dashboard viewer

The workspace dashboard includes a read-only Audit Trail panel for Owner, Administrator, and Accountant roles. It supports the same action, object type, object ID, and date filters described above. The panel requests 25 events per page and provides Previous/Next navigation. It displays event time, actor, object reference, and JSON metadata.

The panel only appears for roles authorized to use the audit-trail API. The endpoint remains the security boundary and independently enforces active tenant membership and accounting-management permissions. The viewer does not expose create, update, or delete operations.

## CSV export — Phase 1.31

Authorized Owners, Administrators, and Accountants can export the audit trail as a UTF-8 CSV file:

`GET /api/v1/tenants/{tenant_id}/accounting/audit-trail/export/`

The export accepts the same filters as the viewer: `action`, `object_type`, `object_id`, `start_date`, and `end_date`. It exports every matching event (not only the currently visible 25-row page), ordered newest first. The response includes event ID, timestamp, actor, action, object reference, and metadata JSON. The endpoint is tenant-scoped and read-only.

The dashboard's **Export filtered CSV** action uses the currently entered filters. Apply the filters with Search first if you want the on-screen result count to reflect the export selection. CSV cells beginning with spreadsheet formula characters are prefixed to reduce spreadsheet formula-injection risk. Treat exported files as sensitive business records and store them securely.
