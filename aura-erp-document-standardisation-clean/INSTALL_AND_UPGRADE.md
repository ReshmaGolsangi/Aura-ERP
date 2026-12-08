# Install / upgrade

The ZIP has **no** database, `.env`, virtual environment or node_modules, so extracting it can never overwrite
your data or settings.

## A. Upgrading your existing `D:\aura-erp` (recommended path)
1. Close the two black Aura windows (stop the app).
2. Double-click **BACKUP_DATABASE.bat** (extra safety copy in `D:\aura-erp\backups`).
3. Extract `aura-erp.zip` **directly into `D:\aura-erp`** and choose *Replace files* when asked.
   The ZIP has no outer folder, so you should see `1_SETUP.bat`, `backend`, `frontend` directly inside `D:\aura-erp`
   (not `D:\aura-erp\aura-erp`).
4. Double-click **1_SETUP.bat**. It copies the database to `backups\pre_upgrade_<time>.sqlite3`, installs packages,
   applies migration `0006` (adds ORC tables, re-labels in-flight orders – nothing is deleted), and runs a system check.
   Answer **N** when it offers to create the admin login / company details (you already have them).
5. Double-click **START_APP.bat**.

Old notes files from earlier builds (`FINAL_BUILD_NOTES.md`, `IMPLEMENTATION_NOTES.*`, `README_INSTALLATION.md`,
`BUILD_STATUS_AND_TEST_GUIDE.md`, the stray file `dsf`) are obsolete; you may delete them.

### What happens to orders already in the system
Orders that were Accounts-approved and waiting for a PO become **Approved – POs to be raised**; orders that Purchase
never verified go back to **Purchase Verification**; everything else (PO raised, rejected, stopped, drafts, invoices,
receipts, stock, HR) is untouched. Details: top of `backend/erp/migrations/0006_*.py`.

### If something goes wrong
Close the app, run **RESTORE_DATABASE.bat**, choose the `pre_upgrade_…` file.

## B. Fresh install
Install Python 3.11+ (tick *Add to PATH*) and Node.js LTS, extract into `D:\aura-erp`, run **1_SETUP.bat**
(creates the admin login and company details), then **START_APP.bat**.

## ORC / TDS settings (optional)
Defaults: 10% TDS when an ORC is **above ₹20,000**. Change in `backend\.env` (see `backend\.env.example`):
`ORC_TDS_PERCENT`, `ORC_TDS_THRESHOLD`, `ORC_TDS_BASIS` (`PER_ORC` or `FY_AGGREGATE`), `ORC_TDS_ON_EXCESS_ONLY`.
Restart the backend after editing.
