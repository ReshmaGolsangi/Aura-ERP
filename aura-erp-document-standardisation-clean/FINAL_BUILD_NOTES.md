# AURA ERP – Accounts-first Order Approval Workflow Update

## Archive structure and data safety
- ZIP root contains project files directly; no wrapper/nested project folder.
- Extract directly into `D:\aura-erp`.
- `backend\.env`, `backend\db.sqlite3`, backups, `.git`, virtual environments and `frontend\node_modules` are intentionally excluded. This avoids packaging credentials, overwriting the live database, and shipping OS-specific dependency folders.
- Existing `.env` and database files in the destination are not deleted by extraction. Back up the database before upgrading.
- `backend\.env.example` is a placeholder-only template; use the configure batch files for real settings.

## Updated Order Approval workflow
1. Sales creates an OAF from a WON quotation and submits it. Status becomes `PENDING_ACCOUNTS`; the OAF disappears from Sales' actionable queue.
2. Accounts can Approve, Reject (reason required), or Hold (future date required). Held OAFs remain in Accounts' queue and never appear in Purchase.
3. A hold expires automatically on the hold date. Expired records are released when the Accounts order queue, pending-invoice list, or Accounts dashboard is accessed. Accounts can also release a hold manually.
4. Accounts approval sets `PENDING_PURCHASE`. The OAF appears in Purchase's **Orders to Place** tab. No distributor PO is generated yet.
5. Purchase selects a distributor and cost rate for each stock line. Distributor-product master prices auto-fill when a match exists. Purchase clicks **Raise Distributor PO(s)**. The backend creates one auto-filled PO per distributor from OAF data and moves the OAF to `PURCHASE_ORDER_RAISED`. The OAF leaves the **Orders to Place** tab and moves to **PO Raised**.
6. Distributor invoices received against POs increase stock via the stock ledger. Received, unbilled quantities become available in Accounts' **Pending Customer Invoices**.
7. Customer Tax Invoice issuance decreases stock via the stock ledger. Fully invoiced quantities leave Accounts' Pending Customer Invoices. Partial receipt/invoicing remains supported.

## Department queue behavior
- Sales: Drafts and Rejected (team visibility retained). Submitted OAFs no longer appear in Sales' actionable list.
- Accounts: Pending Accounts and On Hold. Approved/rejected OAFs leave this queue.
- Purchase Manager: Orders to Place and PO Raised. A raised OAF leaves the Orders to Place tab.
- Super Admin: All OAFs and administrative actions.

## Statuses
`DRAFT`, `PENDING_ACCOUNTS`, `ON_HOLD`, `PENDING_PURCHASE`, `PURCHASE_ORDER_RAISED`, legacy `APPROVED`, `REJECTED`, `STOPPED`.

## Migration
Migration `0005_accounts_first_oaf_workflow` adds Accounts hold fields, updates status labels, and moves old pending records from either previous pending queue to `PENDING_ACCOUNTS` for review under the new approval order. It preserves order and line data, existing PO links and other modules. No business rows are deleted.

## Existing features retained
This update is limited to OAF queue order, Accounts hold/approval controls, Purchase PO raising and status/queue transitions, related tests and notes. Existing quotations, quotation revisions, sales team hierarchy, receipts, partial payment, reminder scheduling, HR, stock, PDFs, tax invoice and reports source files are retained.

## Verification performed in this build environment
- Python source compilation passed (`compileall`).
- Babel parser syntax validation passed for all 20 frontend JS/JSX source files.
- Vite production build could not be run here because the uploaded `node_modules` does not contain the Linux Rollup optional binary; dependency installation also cannot reach the package network in this environment. Run `npm install`/`npm run build` on Windows during local testing.
- Django migration execution and backend tests could not be run here because Django/DRF are not installed and network access to package index is unavailable. Run `RUN_TESTS.bat` after setup on Windows before business use.

**This ZIP is an implementation update with syntax checks, not a fully verified production release. Follow `TESTING_CHECKLIST.md` and back up the database before applying migration.**
