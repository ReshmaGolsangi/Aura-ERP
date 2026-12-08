AURA ERP – PATCH 02: SALES ORC DECLARATION + OAF BACKEND CONNECTION

PURPOSE
- Connect the ORC Applicable Yes/No field from Patch 01 to the OAF backend.
- Save the Sales ORC declaration against the exact OAF (not as a detached record).
- Reuse the existing ORC module for later approval, TDS and payment stages. This patch does not create duplicate ORC approval/payment records.

FILES
- backend/erp/models.py
- backend/erp/serializers.py
- backend/erp/workflow.py
- backend/erp/views_workflow.py
- backend/erp/migrations/0009_orderapproval_orc_declaration.py
- frontend/src/pages/OrderApprovals.jsx

IMPORTANT
- This patch carries forward Patch 01's ORC Applicable field and migration 0008. Do not delete or skip migration 0008.
- Extract/merge into D:\aura-erp (not a nested folder).
- The new declaration is editable only while the OAF is Draft and the user has a Sales role (or Admin).
- It validates PAN, payment mode, 1–3 unique OAF product lines, quantities not exceeding OAF quantities, and ORC percentage from above 0 through 100.
- AURA BL is not invented at Sales entry time. It is calculated from selling rate less Purchase's actual cost rate once that cost is available. Existing ORC calculation remains the authoritative calculation when a formal ORC is later raised.
- No existing rows, receipts, invoices, payments, settings, media or database are deleted or reset. The migration is additive.

INSTALL
1. In VS Code terminal: cd D:\aura-erp
2. Take a Git backup before extracting. Suggested: git add -A; git commit -m "Backup before ORC Patch 02"
3. Extract this ZIP directly into D:\aura-erp and choose Merge/Replace when prompted.
4. Activate the same Python virtual environment used by AURA ERP.
5. Run: python manage.py migrate
6. Start backend and frontend as usual.

TEST
1. Open Sales > Order Approval Forms and create a new OAF from a WON quotation.
2. Set ORC Applicable = Yes and create the OAF.
3. Open the newly created Draft OAF. Complete all ORC declaration fields and save.
4. Refresh the page and confirm the declaration remains saved.
5. Try invalid PAN, more than 3 lines, duplicate product lines, and quantity above OAF quantity; the API should reject them.
6. Create another OAF with ORC Applicable = No; no ORC declaration editor should appear.
7. Confirm existing OAF, Purchase verification, Accounts approval, distributor PO, invoice and receipt workflows still work.

Do not proceed to Patch 03 until these tests pass.
