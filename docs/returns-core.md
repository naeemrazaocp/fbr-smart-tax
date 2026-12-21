# Credit Notes & Returns — Phase 1.20

Base URL: \`/api/v1/tenants/{tenant_id}/returns/\`

## Sales credit notes and customer returns

- \`GET, POST credit-notes/\`
- \`POST credit-notes/{note_id}/post/\`

Create a draft credit note against a posted sales invoice. Each line references an original sales invoice line and a return quantity. The credit note amount is calculated using the original invoice unit price.

On posting:
1. Validate cumulative returned quantity against the original sold quantity.
2. Restore returned stock to the original invoice warehouse using the original sale's recorded inventory cost.
3. Post the inventory journal (Dr Inventory Asset, Cr Cost of Goods Sold).
4. Post the commercial credit journal (Dr Sales Returns/Contra Revenue, Cr Customer Receivable).
5. Link journals and stock movement, update status, and write an audit event.

The configured return account must be an active, postable Income-type account in the same tenant. Create a dedicated contra-revenue account in the chart of accounts.

## Purchase returns

- \`GET, POST purchase-returns/\`
- \`POST purchase-returns/{return_id}/post/\`

Create a draft return against a posted purchase invoice. Each line references an original purchase invoice line and a return quantity.

On posting:
1. Validate cumulative returned quantity against the original received quantity.
2. Check available stock and issue returned goods from the original invoice warehouse at current moving weighted-average cost.
3. Calculate the return's commercial value from the original purchase-invoice unit costs, separately from the actual moving weighted-average inventory carrying value.
4. Post the inventory journal (Dr Goods Received Clearing, Cr Inventory Asset) at carrying value.
5. Post the supplier balance journal at original invoice value plus the proportional input-tax reversal. The difference between invoice value and carrying value is posted to the configured purchase-price variance expense account (debit for an unfavourable variance; credit for a favourable variance).
6. Reverse the original purchase line's input tax using its stored tax snapshot and the mapped input-tax account. Cumulative partial returns reconcile to the original tax amount.
7. Link journals and stock movement, update status, and write an audit event.

## Controls

- All endpoints are tenant-scoped.
- Only Owner, Administrator, and Accountant roles can create or post.
- Only posted returns reduce invoice quantities available for further returns.
- Posting is atomic across stock, journals, document status, and audit event.
- Return dates must fall in an open accounting period; stock movements cannot be backdated ahead of the latest posted movement.

## Scope

Returns remain single-currency. Sales credit notes reverse the original sales-line output-tax snapshot, and purchase returns reverse the original purchase-line input-tax snapshot proportionally. Purchase-return posting requires an active, postable, same-tenant purchase-price variance expense account whenever invoice return value differs from inventory carrying value. The feature does not implement FBR digital credit-note reporting, statutory tax returns, withholding on returns, settlement of customer/supplier credit balances, or return freight/restocking charges. Confirm applicable tax treatment and statutory requirements before production use.
