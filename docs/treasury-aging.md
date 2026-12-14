# Receivables & Payables Aging — Phase 1.19

Base URL: \`/api/v1/tenants/{tenant_id}/treasury/\`

## Endpoints

- \`GET reports/receivables-aging/?as_of=YYYY-MM-DD\`
- \`GET reports/payables-aging/?as_of=YYYY-MM-DD\`

The \`as_of\` parameter is optional and defaults to the application's local date. Invalid dates return HTTP 400.

## Aging rules

- Current: due date is on or after the report date.
- 1–30, 31–60, 61–90, and over 90 days: days past due.
- If an invoice has no due date, its invoice date is used.
- Only posted invoices and posted receipts/payments are counted.
- Fully settled invoices are omitted.
- The report includes invoice-level totals, amounts settled, outstanding balances, and bucket summaries.

## Example response

\`\`\`json
{
  "as_of": "2026-12-14",
  "summary": {
    "current": "150.00",
    "1_30": "0.00",
    "31_60": "0.00",
    "61_90": "0.00",
    "over_90": "0.00",
    "total": "150.00"
  },
  "invoices": [
    {
      "invoice_id": 12,
      "invoice_number": "SI-AGING",
      "party_name": "Example Customer",
      "invoice_date": "2026-12-14",
      "due_date": "2026-12-14",
      "age_days": 0,
      "bucket": "current",
      "invoice_total": "250.00",
      "paid_amount": "100.00",
      "outstanding_amount": "150.00"
    }
  ]
}
\`\`\`

Amounts are pre-tax and assume one tenant base currency. This operational report does not replace reviewed statutory or tax reporting.


## Credit notes and returns

Posted sales credit notes reduce receivables aging balances; posted purchase returns reduce payables aging balances. The report response includes \`credit_note_or_return_amount\` separately from \`paid_amount\`.
