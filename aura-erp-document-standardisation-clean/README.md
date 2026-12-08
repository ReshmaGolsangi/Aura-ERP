# AURA ERP – Final Build (v6)

Sales → Purchase Verification → Accounts Approval → Distributor POs → Stock → Customer Tax Invoice →
Receipts → ORC (commission) → Case closure. Django + React, SQLite by default.

| Read this | When |
|---|---|
| `INSTALL_AND_UPGRADE.md` | Installing, or upgrading an existing `D:\aura-erp` (your data is kept) |
| `RELEASE_NOTES.md` | What changed, every business rule, and the assumptions you must confirm |
| `TESTING_CHECKLIST.md` | Click-by-click walkthrough to rehearse before showing your senior |
| `TEST_RESULTS.md` | Exactly what was tested here, and what was NOT |

Daily use: double-click `START_APP.bat`, open http://localhost:5173.
Back up your data any time with `BACKUP_DATABASE.bat` (restore with `RESTORE_DATABASE.bat`).

Roles: **ADMIN** (Super Admin), **SALES / SALES_MANAGER**, **PURCHASE_MANAGER**, **ACCOUNTS**, **HR**.
