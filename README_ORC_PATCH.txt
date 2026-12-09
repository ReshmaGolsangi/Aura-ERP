AURA ERP – OAF ORC WORKFLOW PATCH
=================================

Patch scope
-----------
This patch adds the confirmed ORC sequence to the existing OAF workflow:

1. Sales creates OAF and selects ORC Applicable Yes/No.
2. ORC = No: existing path remains DRAFT -> PENDING_PURCHASE -> PENDING_ACCOUNTS -> APPROVED -> distributor PO(s).
3. ORC = Yes: Sales saves declaration details and ORC amount(s) -> PENDING_ORC_PURCHASE.
4. Purchase selects distributor for each declared item. The standard DistributorProduct.cost_price is fetched read-only.
5. Purchase may choose an OAF-only purchase-price override. It is saved on the OAF line and ORC declaration; the DistributorProduct master is never updated.
6. The server calculates Aura Gross BL, ORC percentage and Aura Net BL and sends the case to PENDING_ORC_APPROVAL.
7. Super Admin approves or rejects. Approval releases the OAF to the existing Purchase verification step.
8. Purchase verification, Accounts approval, distributor PO creation, stock, invoices, receipts and the existing ORC accounting/payment module remain in place.

Files included
--------------
backend/erp/models.py
backend/erp/workflow.py
backend/erp/serializers.py
backend/erp/views_workflow.py
backend/erp/migrations/0008_oaf_orc_purchase_preparation.py
frontend/src/pages/OrderApprovals.jsx

No changes are made to views_orc.py, orc.py, the ORC accounting models, or the ORC payment endpoints.

Installation (Windows / VS Code)
---------------------------------
1. Stop the Django server and Vite development server.
2. Make a backup of these existing files before overwriting them:
   backend\erp\models.py
   backend\erp\workflow.py
   backend\erp\serializers.py
   backend\erp\views_workflow.py
   frontend\src\pages\OrderApprovals.jsx
3. Extract this patch ZIP into D:\aura-erp and allow the listed files to overwrite.
   The ZIP paths are relative to D:\aura-erp; do not extract into a nested aura-erp folder.
4. Open PowerShell in D:\aura-erp\backend and activate your existing virtual environment.
5. Run:
      python manage.py check
      python manage.py migrate
6. Open a second PowerShell in D:\aura-erp\frontend and run:
      npm run build
7. If both checks pass, restart the backend and frontend and test the cases below.

Important: do not run makemigrations for this patch. Migration 0008 is included.

Acceptance checks
-----------------
A. ORC = No
   - Create and submit an OAF.
   - It should go directly to Purchase Verification as before.
   - Accounts approval and PO raising should behave as before.

B. ORC = Yes
   - Sales enters recipient type/name, contact, end-user company, PAN, payment mode,
     selected OAF item(s), quantities and ORC amount(s).
   - Sales screen must not show distributor selection or editable purchase price.
   - Submit moves the OAF to Purchase ORC Preparation.
   - Purchase selects a distributor for each ORC item.
   - Master price must display from Distributor Product Master.
   - Purchase can use the master price or enter an OAF-only override.
   - Check Aura Gross Sales, Aura Gross Purchase, Aura Gross BL, ORC Amount,
     ORC % and Aura Net BL before submission to Super Admin.
   - Confirm the Distributor Product Master cost_price is unchanged after an override.
   - Super Admin can approve or reject; non-admin users must receive a permission error.
   - After approval, Purchase Verification opens. The distributor and cost price of
     ORC-approved items are locked and cannot be changed during verification or PO raising.
   - Accounts approval and distributor PO raising continue through the existing workflow.

C. ORC accounting
   - Existing /api/orcs/, /api/orc-recipients/, cases and payment workflows should remain
     available and unchanged. This patch does not create duplicate Orc/OrcLine/OrcPayment
     records from the OAF declaration.

Migration note
--------------
Migration 0008 adds the PENDING_ORC_PURCHASE status choice and routes any existing
PENDING_ORC_APPROVAL OAFs back to Purchase preparation, because their old Sales-entered
purchase-price data must be reviewed under the new role separation before Super Admin approval.
