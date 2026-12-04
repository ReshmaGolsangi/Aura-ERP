"""AURA ERP - OAF / PO / Distributor Invoice / EU Tax Invoice workflow fix.
Run from the folder that contains 'backend' and 'frontend'. Safe to run once; it stops if anything does not match."""
import pathlib, shutil, sys

root = pathlib.Path(".").resolve()
erp = root / "backend" / "erp"
pages = root / "frontend" / "src" / "pages"
for p in (erp / "models.py", pages / "PendingInvoices.jsx"):
    if not p.exists():
        sys.exit(f"Not found: {p}\nRun this script from the folder that contains 'backend' and 'frontend'.")

PENDING = []

def patch(path, pairs):
    text = path.read_text(encoding="utf-8")
    if pairs[0][1] in text:
        print(f"SKIP (already applied): {path.name}")
        return
    for old, new in pairs:
        if text.count(old) != 1:
            sys.exit(f"STOPPED - nothing was changed. Could not find the expected code in {path.name}:\n{old[:120]}")
        text = text.replace(old, new)
    PENDING.append((path, text))

# ---------------------------------------------------------------- models: the OAF link can no longer be silently removed
patch(erp / "models.py", [
    ('order = models.ForeignKey("OrderApproval", null=True, blank=True, on_delete=models.SET_NULL, related_name="purchase_orders")',
     'order = models.ForeignKey("OrderApproval", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_orders")'),
    ('order_item = models.ForeignKey("OrderApprovalItem", null=True, blank=True, on_delete=models.SET_NULL, related_name="po_items")',
     'order_item = models.ForeignKey("OrderApprovalItem", null=True, blank=True, on_delete=models.PROTECT, related_name="po_items")'),
])

# ---------------------------------------------------------------- serializers: show OAF details everywhere
patch(erp / "serializers.py", [
    ('    order_number = serializers.CharField(source="order.number", read_only=True, default="")\n    subtotal = serializers.DecimalField(**D)\n    tax_total = serializers.DecimalField(**D)\n    grand_total = serializers.DecimalField(**D)\n\n    class Meta:\n        model = PurchaseOrder',
     '    order_number = serializers.CharField(source="order.number", read_only=True, default="")\n'
     '    quotation_number = serializers.CharField(source="order.quotation.number", read_only=True, default="")\n'
     '    revision_no = serializers.CharField(source="order.revision.rev_no", read_only=True, default="")\n'
     '    customer_po_number = serializers.CharField(source="order.customer_po_number", read_only=True, default="")\n'
     '    end_user_email = serializers.CharField(source="order.quotation.customer.email", read_only=True, default="")\n'
     '    subtotal = serializers.DecimalField(**D)\n    tax_total = serializers.DecimalField(**D)\n    grand_total = serializers.DecimalField(**D)\n\n    class Meta:\n        model = PurchaseOrder'),
    ('"reference", "end_user", "project", "order", "order_number", "notes", "terms", "items",',
     '"reference", "end_user", "project", "order", "order_number", "quotation_number", "revision_no",\n                  "customer_po_number", "end_user_email", "notes", "terms", "items",'),
    ('    po_number = serializers.CharField(source="po.number", read_only=True)\n    distributor_name = serializers.CharField(source="po.distributor.name", read_only=True)\n    subtotal',
     '    po_number = serializers.CharField(source="po.number", read_only=True)\n'
     '    order_number = serializers.CharField(source="po.order.number", read_only=True, default="")\n'
     '    distributor_name = serializers.CharField(source="po.distributor.name", read_only=True)\n    subtotal'),
    ('fields = ["id", "po", "po_number", "distributor_name", "invoice_no",',
     'fields = ["id", "po", "po_number", "order_number", "distributor_name", "invoice_no",'),
    ('    quotation_number = serializers.CharField(source="quotation.number", read_only=True)\n    owner_name',
     '    quotation_number = serializers.CharField(source="quotation.number", read_only=True)\n'
     '    revision_no = serializers.CharField(source="revision.rev_no", read_only=True)\n    owner_name'),
    ('fields = ["id", "number", "quotation", "quotation_number", "customer_name", "owner_name",',
     'fields = ["id", "number", "quotation", "quotation_number", "revision_no", "customer_name", "owner_name",'),
    ('        return [{"id": p.id, "number": p.number, "distributor": p.distributor.name, "status": p.status}\n                for p in obj.purchase_orders.select_related("distributor")]',
     '        return [{"id": p.id, "number": p.number, "distributor": p.distributor.name, "status": p.status,\n'
     '                 "invoices": [{"invoice_no": i.invoice_no, "invoice_date": i.invoice_date}\n'
     '                              for i in p.distributor_invoices.all()]}\n'
     '                for p in obj.purchase_orders.select_related("distributor")]'),
])

# ---------------------------------------------------------------- workflow: stricter distributor-invoice receipt
patch(erp / "workflow.py", [
    ('    """Record a distributor\'s invoice against a PO and INCREASE stock for catalogue products."""\n    if po.status == "CANCELLED":',
     '    """Record a distributor\'s invoice against a PO and INCREASE stock for catalogue products."""\n'
     '    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)   # lock: no double processing of the same PO\n'
     '    if data.get("distributor") and int(data["distributor"]) != po.distributor_id:\n'
     '        raise ValidationError("The selected PO does not belong to that distributor.")\n'
     '    if po.status == "CANCELLED":'),
    ('    invoice_no = (data.get("invoice_no") or "").strip()\n    if not invoice_no:',
     '    if po.order_id and po.order.status not in ("APPROVED", "PURCHASE_ORDER_RAISED"):\n'
     '        raise ValidationError("The linked OAF is not in an approved state; goods receipt is not allowed.")\n'
     '    if all(i.qty <= i.received_qty for i in po.items.all()):\n'
     '        raise ValidationError("This PO is already fully received. Nothing is outstanding.")\n'
     '    invoice_no = (data.get("invoice_no") or "").strip()\n    if not invoice_no:'),
    ('        rate = D(r.get("rate"), str(pi.rate))\n',
     '        rate = D(r.get("rate"), str(pi.rate))\n        if rate < 0:\n            raise ValidationError(f"\'{pi.description}\': rate cannot be negative.")\n'),
])

# ---------------------------------------------------------------- React: dropdown fix (written together with the rest below)

# ---------------------------------------------------------------- React: Accounts queue shows OAF, quotation, POs, distributor invoices
patch(pages / "PendingInvoices.jsx", [
    ("order: o.id, number: o.number, customer: o.customer_name,", "order: o.id, ref: o, number: o.number, customer: o.customer_name,"),
    ("<h3>Generate Tax Invoice – {form.number} · {form.customer}</h3>",
     "<h3>Generate Tax Invoice – {form.number} · {form.customer}</h3>\n"
     "          <p className=\"muted\" style={{ marginTop: 0 }}><b>OAF:</b> {form.ref.number} · <b>Quotation:</b> {form.ref.quotation_number} (Rev {form.ref.revision_no}) · <b>Customer PO:</b> {form.ref.customer_po_number}{form.ref.customer_po_date ? ` dated ${dmy(form.ref.customer_po_date)}` : ''}<br /><b>Distributor PO(s):</b> {(form.ref.purchase_orders || []).map((p) => `${p.number} (${p.distributor}${(p.invoices || []).length ? '; inv ' + p.invoices.map((i) => i.invoice_no).join(', ') : ''})`).join('; ') || '–'}</p>"),
    ("<th>Order</th><th>Customer</th><th>Customer PO</th><th>Project</th><th>Ready to invoice</th><th>Credit days</th><th /></tr></thead>",
     "<th>OAF</th><th>Quotation / Rev</th><th>Customer</th><th>Customer PO</th><th>Distributor PO / invoice</th><th>Ready to invoice</th><th>Credit days</th><th /></tr></thead>"),
    ("<tr key={o.id}><td>{o.number}</td><td>{o.customer_name}</td><td>{o.customer_po_number}</td><td>{o.project}</td>\n              <td>{o.items.filter((i) => Number(i.invoiceable_qty) > 0)",
     "<tr key={o.id}><td>{o.number}</td><td>{o.quotation_number} / Rev {o.revision_no}</td><td>{o.customer_name}</td><td>{o.customer_po_number}</td>\n              <td>{(o.purchase_orders || []).map((p) => `${p.number}${(p.invoices || []).length ? ' / ' + p.invoices.map((i) => i.invoice_no).join(', ') : ''}`).join('; ')}</td>\n              <td>{o.items.filter((i) => Number(i.invoiceable_qty) > 0)"),
])
for path, text in PENDING:          # everything matched, so now write all files
    path.write_text(text, encoding="utf-8")
    print("patched:", path.name)
if PENDING:
    shutil.copyfile(pathlib.Path(__file__).parent / "DistributorInvoices.jsx", pages / "DistributorInvoices.jsx")
    print("replaced: DistributorInvoices.jsx")
print("\nDone. Next: run the migration command from the instructions.")
