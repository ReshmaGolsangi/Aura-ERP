# AURA ERP – Installation (Windows)

Extract this ZIP **directly into `D:\aura-erp`** (so that `D:\aura-erp\backend`, `D:\aura-erp\frontend` and `1_SETUP.bat` sit side by side – no extra folder inside). The ZIP excludes private `backend\.env` and `backend\db.sqlite3`; when extracting over your existing folder, those destination files remain untouched. Back up your database before migration.

## First-time install
1. Install **Python 3.11+** (tick "Add python.exe to PATH") and **Node.js LTS**.
2. Double-click **`1_SETUP.bat`**. It creates the virtual environment, installs packages, creates `backend\.env`, builds the database (`makemigrations` + `migrate`), offers to create the Admin login, and installs the React packages.
3. Double-click **`2_CONFIGURE_COMPANY.bat`** (name, address, GSTIN, **state**, bank – printed on every PDF; the state decides CGST+SGST vs IGST).
4. Optional: `3_CONFIGURE_EMAIL.bat`, `5_TEST_EMAIL.bat`, `4_CONFIGURE_WHATSAPP.bat`.
5. Double-click **`START_APP.bat`** → open <http://localhost:5173>. Keep the two black windows open.

## Upgrading from an earlier AURA build (keeps your data)
1. Run **`BACKUP_DATABASE.bat`** first.
2. Extract the new ZIP over `D:\aura-erp` (replace files).
3. Run **`1_SETUP.bat`** again (safe to repeat; it migrates the existing database – nothing is deleted).
4. Existing Admin / Sales Manager / Sales Executive logins keep working. Create the new logins (Purchase Manager, Accounts, HR) in **Settings › Staff Logins & Hierarchy**.

## Automatic payment reminders
Run **`SETUP_REMINDER_SCHEDULER.bat`** once. It creates Windows scheduled tasks at 09:00 and 17:00 that run `RUN_REMINDERS.bat` (the PC must be on). You can also press *Send due reminders now* on **Accounts › Payment Reminders**.

## Backup / restore
* `BACKUP_DATABASE.bat` → copies `backend\db.sqlite3` to `backups\db_<date>.sqlite3`. Run it daily and before every upgrade; copy `backups` to a pen drive/cloud.
* `RESTORE_DATABASE.bat` → restores a chosen backup (the current DB is saved as `before_restore.sqlite3`).
* PostgreSQL users: set `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST` in `backend\.env` and back up with `pg_dump`.

## Other scripts
`CREATE_ADMIN_USER.bat`, `EXCEL_TEMPLATE/IMPORT/EXPORT.bat`, `BUILD_FRONTEND.bat`, `RUN_TESTS.bat` (automated tests), `SEED_DEMO_DATA.bat` (**test copies only**).

## Troubleshooting
* Blank page / API errors → both black windows must be open; backend runs on :8000, frontend on :5173.
* "No module named …" → run `1_SETUP.bat` again.
* Emails only print in the backend window → SMTP not configured (`3_CONFIGURE_EMAIL.bat`).

## Accounts pending customer tax invoice queue (updated)
- Open **Accounts → Pending Customer Tax Invoices** from the sidebar, or use the **Pending Customer Tax Invoices** button on Accounts Dashboard.
- The page now shows loading and API-error states (so an access/network failure is not misrepresented as an empty queue). Use **Refresh queue** to retry.
- Queue eligibility is based on invoiceable quantities: catalogue stock lines become invoiceable only after distributor invoice receipt posts stock IN; quantities already billed are removed. Partial receipt and partial billing remain quantity-based.
- Legacy/hand-over OAFs in `PENDING_PURCHASE` are included only when a linked PO exists and an invoiceable quantity is present.
- Customer invoice creation accepts that legacy status only when the linked PO exists; it does not allow billing before Purchase creates a PO.
- Stock OUT is still created by issuing the customer tax invoice, not by opening, previewing, or printing it.
