# AURA ERP – Document Standardisation Update

## Included changes

1. **Legal company name**
   - The PDF and email display name is standardised to `Aura Software Pvt Ltd`.
   - The SMTP mailbox remains controlled by the existing `COMPANY_EMAIL` / `DEFAULT_FROM_EMAIL` environment settings.
   - The configured SMTP address is retained; only the sender display name is standardised.

2. **Quotation terms**
   - New quotations are prefilled with standard commercial terms in the Sales > Create Quotation form.
   - The backend applies the same standard wording when a quotation is created through the API with blank terms.
   - The previous built-in one-line default is replaced in the generated PDF.
   - User-entered terms are preserved.

3. **Tax invoice terms and TDS declaration**
   - The tax invoice PDF includes standard invoice terms.
   - Any invoice-specific payment terms are retained before the standard terms.
   - A separate TDS Declaration section is printed before the authorised signature.
   - The wording is deliberately conditional on TDS being applicable and on the applicable Income-tax provisions.

4. **Quotation proposal heading**
   - The Create Quotation form shows a live heading preview in uppercase.
   - The quotation PDF heading is generated as `PROPOSAL FOR [PRODUCT NAME] REVISION R[NUMBER]`.
   - The PDF heading uses 13 pt; other document heading sizes remain unchanged.

## Database and configuration impact

- No database schema changes and no migrations are required.
- Existing customer, quotation, invoice, stock, ORC and demo records are not modified.
- Existing SMTP host, port, username, password and mailbox configuration are not included in this source package and must remain in the existing `backend/.env`.
- The package intentionally excludes `backend/.env`, SQLite databases, backups, virtual environments, `node_modules` and Git metadata. This prevents secrets and live/demo data from being overwritten when the source is applied.

## Important legal review

The quotation terms and invoice TDS declaration are general operational wording, not a legal or tax opinion. Before using them on live customer documents, have the final wording approved by the company's Chartered Accountant/legal adviser, especially the TDS treatment for the products/services and transaction type.

## Apply the update safely on Windows

1. Stop AURA ERP.
2. Take a fresh Git backup and a separate copy of the existing `backend/db.sqlite3` and `backend/.env`.
3. Extract this ZIP directly over the existing project root. The ZIP has `backend` and `frontend` at its root; it does not create an extra nested `aura-erp` folder.
4. Do not delete or replace the existing `backend/.env`, database, or backup files.
5. In the VS Code terminal, run from `backend`:
   - `venv\\Scripts\\python.exe manage.py check`
   - `venv\\Scripts\\python.exe manage.py test erp`
6. In a second terminal, run from `frontend`:
   - `npm run build`
7. If the checks pass, restart the app and generate one test quotation and one test tax invoice. Verify the sender display name and the PDFs before sending them to customers.

No migration command is needed for this update.
