# AURA ERP – Accounts-first order workflow testing

Run after setup in Windows PowerShell / VS Code.

## 0. Backup and migration
- [ ] Run `BACKUP_DATABASE.bat`.
- [ ] Extract this ZIP directly into `D:\aura-erp`, with archive contents at root (no extra project folder).
- [ ] Run `1_SETUP.bat` and confirm migration `0005_accounts_first_oaf_workflow` completes.
- [ ] Confirm existing customers, quotations, users, products, receipts and HR records remain present.

## 1. Sales to Accounts
- [ ] Mark a quotation WON and create an OAF.
- [ ] Submit OAF.
- [ ] As Sales, refresh Order Approvals: the submitted OAF must not remain in Sales' actionable list.
- [ ] As Accounts, see it in Accounts' Order Approvals queue as `Awaiting Accounts`.

## 2. Accounts decisions
- [ ] Accounts approves an OAF.
- [ ] OAF disappears from Accounts review queue and appears in Purchase's Orders to Place queue.
- [ ] Accounts rejects another OAF with a reason; Sales sees it in Rejected and can reopen.
- [ ] Accounts holds another OAF with a future date and reason.
- [ ] Held OAF remains Accounts-visible and Purchase-invisible.
- [ ] Accounts manually releases a hold, OR test expiry by setting a hold date to a past date in test data and reopening Accounts queue; it should return to pending Accounts.

## 3. Purchase raises distributor PO(s)
- [ ] Purchase Manager sees only Accounts-approved OAFs in Orders to Place.
- [ ] Select distributor and cost for every stock line; cost auto-fills when distributor-product master price exists.
- [ ] Raise Distributor PO(s).
- [ ] OAF leaves Orders to Place queue and status changes to `Distributor PO Raised`.
- [ ] PO(s) appear under Purchase Orders, prefilled with distributor, end-user customer, project/reference, products, quantities, costs, GST.
- [ ] Confirm separate PO is created for each distributor when order lines use different distributors.
- [ ] Use PO PDF and Send actions; confirm email/WhatsApp configuration as required.

## 4. Distributor invoice -> stock -> Accounts pending customer invoice
- [ ] Purchase records distributor invoice with received quantities.
- [ ] Stock ledger shows inward movement only for quantity received.
- [ ] Accounts Pending Customer Invoices list increases for received, unbilled stock lines.
- [ ] Partial distributor receipts only make received quantity invoiceable.

## 5. Customer tax invoice -> stock deduction and queue removal
- [ ] Accounts generates a customer tax invoice for a received quantity.
- [ ] Stock ledger shows outward movement and on-hand quantity is reduced exactly once.
- [ ] Accounts Pending Customer Invoices quantity/list decreases accordingly.
- [ ] Invoice PDF salutation, item details, totals, payment terms, email/WhatsApp dispatch tested.
- [ ] Partial customer invoice leaves remaining received quantity pending.

## 6. Other existing functions
- [ ] Receipt module, partial receipts, installment allocation, credit-day reminders, reports, HR and UI are regression-tested.
- [ ] Run `RUN_TESTS.bat` and `BUILD_FRONTEND.bat`.
- [ ] Do not treat this build as production verified until all checks above pass on the target Windows PC.
