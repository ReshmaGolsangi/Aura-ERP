# AURA ERP v6 – Release notes

## 1. Requirement → where it is implemented
| # | Requirement | Implementation | Automated test |
|---|---|---|---|
| 1 | Sales → Purchase Verification → Accounts Approval | `workflow.submit_order / purchase_verify / accounts_approve`; role queues in `views_workflow.py` | `test_flow_order_is_enforced` |
| 2 | Purchase Verification separate from PO creation | verification creates **no** PO; `raise_purchase_orders` is a separate step/endpoint `raise_pos` | `test_flow_order_is_enforced`, `verified()` helper asserts 0 POs |
| 3 | Multiple Distributor POs per OAF | any lines/qty per call, repeatable, one PO per distributor per call, total capped at ordered qty (also enforced in the generic PO editor) | `test_multiple_distributor_pos_against_one_oaf`, `test_po_editor_cannot_overplace_an_oaf_line` |
| 4 | Distributor invoice receipt → stock IN | unchanged logic; now also blocked while an order is STOPPED | `test_full_order_to_cash_flow`, `test_stop_blocks_invoicing_and_receipt` |
| 5 | Invoiceable qty from each PO item received | `OrderApprovalItem.received_qty / invoiceable_qty` (sums every PO item of the line) | `test_invoiceable_qty_follows_received_qty_of_each_po_item` |
| 6 | Customer Tax Invoice → stock OUT | unchanged; allowed only for Accounts-approved orders | `test_full_order_to_cash_flow` |
| 7 | Partial payments, outstanding balances | unchanged (receipts / instalments) | `test_full_order_to_cash_flow`, `test_installments_and_reminder_schedule` |
| 8 | Receipt generation, email, WhatsApp | unchanged code path (Send buttons) | **not** exercised live – see TEST_RESULTS |
| 9 | Pending / Completed collapsible sections | `Accounts › Pending / Completed Invoices`: Pending, Waiting-for-goods, Completed | `test_queue_pending_waiting_completed_and_dashboard_agree` |
| 10 | Date, month, year filters | `erp/filters.py` (`from`,`to`,`month`,`year`) on invoice queue, tax invoices, order approvals, ORCs, cases, ORC reports | `test_date_month_year_filters` |
| 11 | ORC master with PAN | `OrcRecipient` – PAN compulsory, validated, upper-cased, unique; delete blocked once used (deactivate) | `test_recipient_master_requires_valid_unique_pan`, `test_recipient_with_orcs_cannot_be_deleted` |
| 12 | ORC against selected products and quantities | `Orc` + `OrcLine`; per-line qty ≤ ordered qty (across all live ORCs) | `test_orc_needs_an_approved_case_and_respects_line_quantity` |
| 13 | ORC calculated on AURA BL | see §2 | `test_orc_needs_…`, `test_bl_uses_actual_distributor_cost…` |
| 14 | Super Admin-only ORC approval | enforced in `orc.approve_orc / reject_orc` (API returns 403 for everyone else) | `test_only_super_admin_approves_or_rejects` |
| 15 | 10% TDS above ₹20,000, as configured | `orc.compute_tds`, settings `ORC_TDS_*`; frozen at approval | `test_tds_*` (5 tests) |
| 16 | Accounts ORC payment tracking | `OrcPayment` (partial payments, cannot exceed net balance) | `test_case_stays_open_and_red_until_orc_is_paid_then_closes` |
| 17 | Case stays open and red until ORC paid | `orc.case_summary`; Cases screen shows red rows | same test + `test_cancel_rules` |
| 18 | Case-wise / recipient / monthly / quarterly / yearly ORC reports | `reports/orc/?group=` + ORC Reports screen + CSV | `test_orc_reports_case_recipient_month_quarter_year` |
| 19 | Preserve existing data and modules | additive migration `0006`; tested on a copy of your real database (row counts identical) | `MigrationRemapTests` + manual copy test |
| 20 | Clean ZIP into `D:\aura-erp` | no outer folder; no db / `.env` / venv / node_modules | verified by extracting the ZIP |

## 2. Business rules as built (PLEASE CONFIRM the ones marked ⚠)
* ⚠ **AURA BL (bottom line) per unit = net selling rate after discount − purchase cost rate, both ex-GST.** Cost is the
  weighted *actual* distributor invoice rate once goods are received, otherwise the verified planned rate. Never below 0.
  If your "AURA BL" means something else, the only place to change is `OrderApprovalItem.bl_rate` in `models.py`.
* **ORC amount** = qty × AURA BL per unit × ORC %. The % is entered per line (no default).
  BL is re-snapshotted when the ORC is submitted and again at Super Admin approval; amounts freeze at approval.
* ⚠ **TDS**: applied when the ORC gross is **above** ₹20,000 (exactly ₹20,000 → no TDS), 10% of the **whole** amount.
  Net payable = gross − TDS; Accounts pays the net. Options (in `.env`): threshold per ORC (default) or per recipient per
  financial year; TDS on whole amount (default) or only the excess.
* ⚠ **Total ORC quantity per product line cannot exceed the ordered quantity** (across all live ORCs and recipients),
  to prevent double-paying commission on the same units. Rejected/cancelled ORCs release their quantity.
* **ORC can be raised only on Accounts-approved cases** (not stopped/rejected). Only Accounts and Super Admin see ORC data
  (Sales/Purchase get 403).
* **A case (= OAF) is CLOSED** only when: every line fully invoiced, every issued invoice fully paid, and every live ORC
  approved and fully paid. **RED** = an ORC exists that is not yet fully paid (draft/awaiting approval also counts, so
  cancel stale drafts). A case with no ORC closes after invoicing + customer payment. Closure is computed live – there is
  no manual "close" button that can drift out of sync.
* Reports count **approved** ORCs by **approval date**. "Quarter" and "Year" follow the Indian financial year (Apr–Mar);
  the date filters' `year` is the calendar year.
* Pending/Completed definition: **Pending** = some line has received-but-unbilled qty (or is a service line);
  **Completed** = every line fully invoiced; **Waiting** = approved but nothing billable yet.

## 3. Fixes found while rebuilding
* The previous build's own test-suite had **4 of 11 tests failing** (never passed as shipped).
* Dashboard "pending invoices" count and the queue list used different rules → both now use the same function.
* STOPPED orders could still receive distributor goods → now blocked.
* PO editor could link PO lines to an OAF line with no quantity cap → capped.
* `1_SETUP.bat` auto-generated migrations on every run → removed; only shipped migrations apply, with automatic backup.
* Shipped package contained `.env` and the database → excluded.

## 4. Changed workflow for users
Sales **Submit** → goes to **Purchase** (not Accounts). Purchase **Verify & send to Accounts**. Accounts **Approve** →
Purchase uses **Raise Distributor PO(s)** (enter quantities; repeat for the remainder).
