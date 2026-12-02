# Test results (AURA ERP v6)

Run date: 2 Dec 2026, in a Linux sandbox with Python 3.12, Django 5.2.19 and DRF/simplejwt from your own package set,
SQLite. **This is what was verified – and what was not.**

## Verified
| Check | Result |
|---|---|
| Backend automated tests (`manage.py test erp`) | **32 tests, 32 passed** (previous build: 4 of 11 failing) |
| `manage.py check`, `makemigrations --check` | No issues, no missing migrations |
| Migration `0006` applied to a **copy of your real database** | All 10 key tables had identical row counts before/after (7 users, 1 customer, 2 quotations, 2 products, 2 orders, 3 POs, 2 invoices, 1 receipt, 7 stock rows, 1 employee); ORC tables created |
| New endpoints on that migrated copy | Invoice queue, cases, dashboard, ORC report all respond; your 2 existing orders appear as *Completed*; 1 case shows *Closed* |
| Frontend bundle (esbuild, all 30 source files, real React/axios/router from your zip) | Compiles with no errors or warnings |
| Static check for undefined names in the frontend | None found |
| First-render of every new/changed page for each role (Accounts, Admin, Purchase, Sales) | Renders without errors |

Covered by the 32 tests: step order and role access, no PO at verification, multiple/partial POs, per-PO-item receipt →
invoiceable qty, stock IN/OUT, GST/profit figures, partial payments, STOP freeze, reminders, holds, queue
Pending/Waiting/Completed + dashboard agreement, date/month/year filters, PAN rules, ORC qty limits, BL re-snapshot,
Super-Admin-only approval/rejection (403 for others), TDS at/above/below threshold + the 3 config options, payments
(partial, over-payment refused), case red/open/closed transitions, cancel rules, all five ORC reports, migration remap.

## NOT verified (be aware before presenting)
* **No real browser click-through.** The UI compiles and first-paints, but I could not drive it with mouse/keyboard.
  Please run `TESTING_CHECKLIST.md` once.
* **`vite build` / `npm install` / the `.bat` scripts were not run** (sandbox is Linux, offline). The same source was
  bundled with esbuild instead. `1_SETUP.bat` changes are small (backup + migrate + check).
* **Email and WhatsApp sending were not exercised live** (code path unchanged from your build; needs your credentials).
* **PostgreSQL / production web server not tested** – SQLite only.
* Behaviour on very large data volumes (the invoice queue computes per order; fine for hundreds of orders).
* The AURA BL definition and TDS interpretation are assumptions – see `RELEASE_NOTES.md` §2.
