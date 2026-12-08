# Links existing orphan POs to their approved OAFs. No stock or invoice is touched.
# Run through "manage.py shell -c" (see instructions). APPLY must be defined by the caller:
#   APPLY=False -> dry run, prints what would change.   APPLY=True -> writes the changes.
from django.db import transaction
from erp.models import OrderApproval, PurchaseOrder

PAIRS = [
    ("AUR/PO/2026-27/0005", "AUR/OAF/2026-27/0004"),   # Anand Kulkarni
    ("AUR/PO/2026-27/0007", "AUR/OAF/2026-27/0005"),   # SW Systems
]

for po_no, oaf_no in PAIRS:
    print("-----", po_no, "->", oaf_no)
    try:
        po = PurchaseOrder.objects.get(number=po_no)
        oaf = OrderApproval.objects.get(number=oaf_no)
    except Exception as exc:
        print("SKIPPED: not found:", exc)
        continue
    if po.order_id is not None:
        print("SKIPPED: PO is already linked to an OAF.")
        continue
    if oaf.status != "APPROVED":
        print("SKIPPED: OAF status is", oaf.status, "- it must be APPROVED (submit, verify and approve it first).")
        continue
    plan, used, problem = [], set(), None
    for pi in po.items.all():
        match = None
        for oi in oaf.items.all():
            if oi.pk in used or not pi.product_id or oi.product_id != pi.product_id:
                continue
            if oi.po_qty > 0:
                continue
            if pi.qty > oi.qty:
                continue
            match = oi
            break
        if match is None:
            problem = "No free OAF line matches PO line '%s' (same product, quantity not above OAF)." % pi.description
            break
        used.add(match.pk)
        plan.append((pi, match))
    if problem:
        print("SKIPPED:", problem)
        continue
    for pi, oi in plan:
        print("  PO line '%s' x %s  ->  OAF line '%s' x %s" % (pi.description[:30], pi.qty, oi.description[:30], oi.qty))
    print("  OAF status will become PURCHASE_ORDER_RAISED")
    if APPLY:
        with transaction.atomic():
            for pi, oi in plan:
                pi.order_item = oi
                pi.save(update_fields=["order_item"])
            po.order = oaf
            po.save(update_fields=["order"])
            oaf.status = "PURCHASE_ORDER_RAISED"
            oaf.save(update_fields=["status", "updated_at"])
        print("  APPLIED.")
    else:
        print("  (dry run - nothing changed)")
