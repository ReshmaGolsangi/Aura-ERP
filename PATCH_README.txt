AURA ERP — CONSOLIDATED ORC PATCH (Patch 1 + Patch 2 + Financial Calculation + Super Admin Gate)

TARGET FOLDER
Extract/merge the ZIP directly into: D:\aura-erp
The ZIP paths begin with backend/ and frontend/; do not extract into a nested project folder.

WHAT THIS PATCH RESTORES / ADDS
1. New Order Approval Form created from a WON quotation now requires an explicit ORC Applicable choice: Yes or No. Neither option is preselected; Create form remains disabled until one is selected.
2. ORC = YES: Sales must complete and save the ORC Declaration before submitting the OAF.
   - Includes recipient details, product-line selection, ORC quantity and ORC Amount.
   - Calculates Aura Gross Sales Price, Aura Gross Purchase Price, Aura Gross BL, Aura BL after ORC, and ORC % of total Aura Gross BL.
   - Purchase price defaults from Distributor/Product cost master.
   - Manual price is stored only in this OAF declaration and does not update the shared master or OAF cost_rate.
3. On submission with ORC = YES, the OAF moves to PENDING_ORC_APPROVAL. It is not available in the Purchase verification queue.
4. Only a user with the ADMIN (Super Admin) role can use “Approve ORC & release to Purchase”. On approval, the OAF moves to PENDING_PURCHASE and becomes available to Purchase verification.
5. ORC = NO: submission moves directly to PENDING_PURCHASE, without the Super Admin ORC approval stage.
6. Backend checks enforce the gate. A Purchase verification API call cannot proceed while an ORC-applicable OAF is awaiting Super Admin approval.

BACKUP FIRST — IMPORTANT
You said a Git backup has not been taken. Before replacing files:
- Close the running frontend/backend terminals.
- In File Explorer, make a full copy of D:\aura-erp and name it D:\aura-erp-backup-before-orc-consolidated.
- Do not delete the backup until both ORC = Yes and ORC = No flows are tested.

INSTALL
1. Extract this ZIP into D:\aura-erp.
2. Choose “Replace the files in the destination” when Windows asks. The patch intentionally replaces only:
   - backend/erp/models.py
   - backend/erp/serializers.py
   - backend/erp/workflow.py
   - backend/erp/views_workflow.py
   - backend/erp/migrations/0008_orderapproval_orc_applicable.py
   - backend/erp/migrations/0009_orderapproval_orc_declaration.py
   - backend/erp/migrations/0010_orderapproval_orc_superadmin_gate.py (new)
   - frontend/src/pages/OrderApprovals.jsx
3. In VS Code terminal, run:
   cd /d D:\aura-erp\backend
   python manage.py showmigrations erp
   python manage.py migrate
   If migrations 0008 and 0009 already show [X], they will not run again; migration 0010 will be applied. Do not delete or recreate existing migrations/database.
4. Restart backend and frontend using your normal project commands.

TEST IN THIS ORDER
A. Log in as Sales and open a WON quotation → New Order Approval Form.
   - Confirm both Yes and No are visible and neither is preselected.
   - Confirm Create form is disabled until one option is selected.
B. ORC = NO:
   - Create OAF, submit it.
   - Confirm status becomes Awaiting Purchase Verification and Purchase can open/verify it.
C. ORC = YES:
   - Create OAF, complete and save ORC Declaration.
   - Confirm calculations and manual/master price options.
   - Submit it; confirm it enters Awaiting Super Admin ORC Approval, not Purchase Verification.
   - Log in as Purchase Manager and confirm it is not in the verification queue.
   - Log in as Super Admin (role ADMIN), approve it; confirm it then appears in Purchase Verification.
   - Confirm Purchase can now verify it and the existing Accounts/PO workflow continues.

MIGRATION NOTE
Migrations 0008 and 0009 are included for patch completeness. If they have already been applied in this database, Django will skip them. Migration 0010 adds only the ORC approval audit fields. The status choice is a code-level choice and does not require a separate database alteration.

SCOPE / SAFETY
This is an incremental patch. It does not redesign the quotation workflow, Accounts approval, distributor PO workflow, stock, invoices, receipts, or existing ORC payment module. Existing OAF records are preserved. Existing OAFs default to ORC not applicable unless already marked otherwise.
