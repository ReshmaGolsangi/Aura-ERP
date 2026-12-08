# AURA ERP – Workflow update / test guide

This build changes the Order Approval workflow to Accounts-first and adds department queue tabs. It is an implementation update and must be locally tested before production use.

## Test the new OAF workflow
1. Sales: create OAF from a WON quotation, submit it, and confirm it disappears from Sales' actionable list.
2. Accounts: open Pending Accounts. Approve one OAF; reject a second with reason; hold a third with a future date.
3. Accounts: confirm held OAF appears in On Hold and is absent from Purchase. Release it manually; separately test expiry by setting the hold date to the past in a test database.
4. Purchase Manager: approved OAF appears in Orders to Place. Select distributors and costs; raise distributor PO(s).
5. Confirm the OAF leaves Orders to Place and moves to PO Raised. Confirm auto-generated distributor POs contain the end-user/customer, project/reference, line items, quantity, cost and GST.
6. Purchase: record distributor invoice receipt. Stock increases by received quantity.
7. Accounts: Pending Customer Invoices appears for received/unbilled quantity. Generate customer Tax Invoice. Stock decreases and the pending quantity is removed or reduced.
8. Run the existing regression tests and manually verify receipts, partial payment reminders, PDF generation, email and WhatsApp configuration, HR and reports.

## Commands
- Setup/upgrade: `1_SETUP.bat`
- Backend tests: `RUN_TESTS.bat`
- Frontend build: `BUILD_FRONTEND.bat`
- Start app: `START_APP.bat`

## Data safety
Back up `backend\db.sqlite3` before extracting the ZIP or applying migrations. The ZIP does not contain a database or private `.env`; extraction into the existing project leaves those destination files in place.
