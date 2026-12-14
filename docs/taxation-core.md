# Taxation Core — Phase 1.21

All endpoints require authentication and active tenant membership. Configuration writes require Owner, Administrator, or Accountant access.

Base URL: `/api/v1/tenants/{tenant_id}/taxation/`

## Tax codes

`GET, POST codes/`

Example:
```json
{"code":"GST-OUTPUT","name":"Output sales tax","tax_type":"output_sales_tax","applies_to":"sales","description":"Tenant-defined tax treatment","is_active":true}
```

Supported tax types: `output_sales_tax` (liability), `input_sales_tax` (asset), `withholding_payable` (liability), and `withholding_receivable` (asset). `applies_to` is `sales`, `purchases`, or `both`.

## Effective-dated rates

`GET, POST rates/`

Example:
```json
{"tax_code":1,"rate":"18.0000","effective_from":"2026-07-01","effective_to":null,"is_compound":false}
```

Rates are percentages from 0 through 100. Overlapping effective date ranges for one tax code are rejected. Rates are selected using transaction date.

## Tax account mappings

`GET, POST account-mappings/`

Example:
```json
{"tax_code":1,"account":25}
```

The tax code and GL account must belong to the same tenant. Account type is validated against the tax type.

## Tax calculation

`POST calculate/`

Example:
```json
{"tax_code":1,"transaction_date":"2026-12-14","taxable_amount":"1000.00"}
```

The response includes the effective rate, rounded tax amount, and total including tax. Rounding uses two decimal places with half-up rounding.

## Scope and limitations

This phase implements tenant-scoped tax setup, effective-dated rates, GL mapping, and standalone calculation. It does not yet add tax fields to invoice lines, create tax journals, reverse tax on credit notes/returns, calculate withholding at settlement, or produce statutory tax returns. Compound rates are stored as metadata; the current calculator applies a simple percentage and does not calculate cascading taxes.

No statutory rates or FBR compliance claims are embedded. Verify registration, applicable rates, exemptions, valuation rules, withholding treatment, return format, and effective dates against current official FBR notifications and qualified professional advice before production use.
