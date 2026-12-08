# AURA ERP implementation notes – Accounts-first order workflow

## Updated workflow
1. Sales creates OAF from WON quotation.
2. Sales submits the OAF. It changes to `PENDING_ACCOUNTS`; it is no longer listed in Sales' actionable queue.
3. Accounts may approve, reject, or place on hold through a future date. Holds remain in the Accounts queue. Expired holds automatically return to `PENDING_ACCOUNTS` when the OAF queue, pending-invoice list, or Accounts dashboard is accessed.
4. Accounts approval changes the OAF to `PENDING_PURCHASE`, making it visible in Purchase's **Orders to Place** queue. Distributor POs are not created at Accounts approval.
5. Purchase selects distributor and cost for every stock line, then uses **Raise Distributor PO(s)**. This creates one auto-filled PO per distributor from OAF data and moves the OAF to `PURCHASE_ORDER_RAISED`. It disappears from Purchase's Orders to Place queue.
6. Purchase records distributor invoice(s). Receipt quantities add to stock using the stock ledger.
7. Accounts' Pending Customer Invoices queue includes orders with received quantities not yet customer-invoiced (and service lines) after PO raising.
8. Customer tax invoice issuance deducts stock for stock items and removes billed quantities from the Pending Customer Invoices list. Partial receipt and partial customer invoicing are supported by the existing ledger logic.

## OAF status values
- `DRAFT`: Sales draft
- `PENDING_ACCOUNTS`: Accounts review
- `ON_HOLD`: Accounts hold with required future date
- `PENDING_PURCHASE`: Accounts-approved, Purchase orders to place
- `PURCHASE_ORDER_RAISED`: Distributor PO(s) created by Purchase
- `APPROVED`: legacy status retained for existing historical orders/invoice compatibility
- `REJECTED`, `STOPPED`: rejection / Super Admin freeze

## Data migration
Migration `0005_accounts_first_oaf_workflow` converts existing records from the old `PENDING_PURCHASE` and `PENDING_ACCOUNTS` queues into `PENDING_ACCOUNTS` so they can be reviewed in the new Accounts-first flow. It preserves OAFs, line data, prior Purchase checks/remarks, quotations, and existing POs. It does not delete business records.

## Test checklist
See `TESTING_CHECKLIST.md`. Backend automated tests are included in `backend/erp/tests.py`. In this environment, Django dependencies could not be installed due to unavailable network access, so Django tests and migration execution were not run here. Python syntax compilation was checked.

## Accounts queue visibility and eligibility fix
- Pending Customer Tax Invoices is reachable from both the Accounts sidebar and Accounts Dashboard CTA.
- The React page now presents loading/API-error states and a refresh action, preventing failed requests from looking like a blank queue.
- API eligibility includes the `PENDING_PURCHASE` stage only when a linked distributor PO exists, and only when a line has invoiceable quantity. Received quantity is the source of stock-line invoiceability; already issued invoice quantities are deducted.
- Customer invoice creation allows the legacy `PENDING_PURCHASE` stage only if a linked PO exists. This maintains the PO gate.
- This build has been syntax-checked with Python compileall. Django tests and Vite production build were not run in this environment because dependencies could not be installed (network/package cache unavailable). Run the Windows test checklist before business use.
