"""Business logic for the Sales -> Purchase verification -> Accounts approval -> PO -> invoice workflow.

Every function here is transactional and framework-light (no request objects) so the same code is used by
the API views, the management commands and the tests. Money rules:
  * stock goes UP only when a distributor invoice is received,
  * stock goes DOWN only when a customer tax invoice is issued,
  * profit = taxable sale value - purchase cost (both ex-GST), GST is reported separately.
"""
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from .models import (DistributorInvoice, DistributorInvoiceItem, NumberSequence, OrderApproval,
                     OrderApprovalItem, PaymentInstallment, PurchaseOrder, PurchaseOrderItem, ReminderLog,
                     StockMovement, TaxInvoice, TaxInvoiceItem, User, money, stock_on_hand)

CENT = Decimal("0.01")
REMINDER_PRE_DAYS = (5, 4, 3, 2)          # days before due date
OVERDUE_PM_HOUR = 14                      # runs before 14:00 = "AM" slot, after = "PM" slot (twice-daily overdue)


def D(v, default="0"):
    """Safe Decimal conversion for API payload values."""
    try:
        return Decimal(str(v if v not in (None, "") else default))
    except Exception:
        raise ValidationError(f"Invalid number: {v!r}")


# ----------------------------------------------------------------------------- notifications
def notify_roles(roles, subject, body):
    """Best-effort internal e-mail to everybody holding one of the roles (never blocks the workflow)."""
    emails = list(User.objects.filter(is_active=True, role__in=roles).exclude(email="").values_list("email", flat=True))
    if "ADMIN" in roles:
        emails += list(User.objects.filter(is_active=True, is_superuser=True).exclude(email="").values_list("email", flat=True))
    emails = sorted(set(emails))
    if emails:
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, emails, fail_silently=True)
        except Exception:
            pass


# ----------------------------------------------------------------------------- order approval form
@transaction.atomic
def create_order(quotation, user, data):
    """Create an Order Approval Form from a WON quotation (snapshots the latest revision's lines)."""
    if "orc_applicable" not in data:
        raise ValidationError({"orc_applicable": "Select whether ORC is applicable (Yes or No)."})
    if quotation.status != "WON":
        raise ValidationError("Mark the quotation as WON (customer PO received) before preparing the Order Approval Form.")
    if not (data.get("customer_po_number") or "").strip():
        raise ValidationError({"customer_po_number": "Customer PO number is required."})
    if quotation.orders.exclude(status="REJECTED").exists():
        raise ValidationError("An Order Approval Form already exists for this quotation.")
    rev = quotation.latest_revision
    order = OrderApproval.objects.create(
        number=NumberSequence.next("OAF", "OAF"), quotation=quotation, revision=rev,
        project=data.get("project") or rev.subject or "", customer_po_number=data["customer_po_number"].strip(),
        customer_po_date=data.get("customer_po_date") or None, credit_days=int(data.get("credit_days") or 0),
        payment_terms=data.get("payment_terms") or "",
        orc_applicable=str(data.get("orc_applicable", False)).lower() in ("true", "1", "yes"),
        prepared_by=user)
    for it in rev.items.all():
        OrderApprovalItem.objects.create(
            order=order, product=it.product, description=it.description, hsn_sac=it.hsn_sac, qty=it.qty,
            rate=it.rate, discount_percent=it.discount_percent, gst_percent=it.gst_percent)
    # keep quotation header in sync (used by the legacy proforma screen too)
    quotation.po_number = order.customer_po_number
    quotation.po_date = order.customer_po_date
    quotation.save(update_fields=["po_number", "po_date"])
    return order


def _require_status(order, *allowed):
    if order.status == "STOPPED":
        raise ValidationError("This order is STOPPED by the Super Admin. Ask the Super Admin to resume it.")
    if order.status not in allowed:
        raise ValidationError(f"Not allowed in status '{order.get_status_display()}'.")


@transaction.atomic
def submit_order(order, user):
    """Step 1: Sales submits the OAF. It goes to PURCHASE for verification (Accounts is not involved yet)."""
    _require_status(order, "DRAFT")
    order.rejection_reason = ""
    if order.orc_applicable:
        if not isinstance(order.orc_declaration, dict) or not order.orc_declaration.get("lines"):
            raise ValidationError("Complete and save the ORC Declaration before submitting this OAF for Super Admin approval.")
        order.status = "PENDING_ORC_APPROVAL"
        order.save()
        notify_roles(["ADMIN"], f"Order Approval {order.number} awaits Super Admin ORC approval",
                     f"{order.customer.name} / {order.project}\nCustomer PO: {order.customer_po_number}\nSubmitted by {user.username}.")
    else:
        order.status = "PENDING_PURCHASE"
        order.save()
        notify_roles(["PURCHASE_MANAGER"], f"Order Approval {order.number} awaits Purchase verification",
                     f"{order.customer.name} / {order.project}\nCustomer PO: {order.customer_po_number}\nPrepared by {user.username}.")
    return order


@transaction.atomic
def approve_orc_gate(order, user, remarks=""):
    """Super Admin approval gate: ORC Yes OAFs enter Purchase only after approval."""
    _require_status(order, "PENDING_ORC_APPROVAL")
    if not order.orc_applicable or not (order.orc_declaration or {}).get("lines"):
        raise ValidationError("A saved ORC declaration is required for this approval.")
    order.orc_approved_by = user
    order.orc_approved_at = timezone.now()
    order.orc_approval_remarks = (remarks or "").strip()
    order.status = "PENDING_PURCHASE"
    order.save(update_fields=["orc_approved_by", "orc_approved_at", "orc_approval_remarks", "status", "updated_at"])
    notify_roles(["PURCHASE_MANAGER"], f"Order Approval {order.number} approved for Purchase verification",
                 f"{order.customer.name} / {order.project}\nORC approved by {user.username}.")
    return order


@transaction.atomic
def release_expired_accounts_holds():
    """Release dated Accounts holds when their end date is reached, preserving the order's prior stage."""
    today = timezone.localdate()
    held = OrderApproval.objects.filter(status="ON_HOLD", accounts_hold_until__lte=today)
    count = held.count()
    held.update(status="PENDING_ACCOUNTS", status_before_hold="", accounts_hold_until=None)
    return count



@transaction.atomic
def accounts_hold(order, user, until_date, reason=""):
    """Accounts places an OAF on hold until a date. It stays in Accounts, never Purchase."""
    _require_status(order, "PENDING_ACCOUNTS")
    if not until_date:
        raise ValidationError({"hold_until": "A hold-until date is required."})
    from datetime import date as _date
    if isinstance(until_date, str):
        try:
            until_date = _date.fromisoformat(until_date)
        except ValueError:
            raise ValidationError({"hold_until": "Use YYYY-MM-DD for the hold-until date."})
    if until_date <= timezone.localdate():
        raise ValidationError({"hold_until": "Hold-until date must be after today."})
    order.status_before_hold = order.status
    order.status = "ON_HOLD"
    order.accounts_hold_until = until_date
    order.accounts_hold_reason = (reason or "").strip()
    order.save()
    notify_roles(["ACCOUNTS"], f"Order Approval {order.number} placed on hold",
                 f"Hold until {until_date}.\n{order.accounts_hold_reason}")
    return order



@transaction.atomic
def accounts_resume_hold(order, user):
    """Accounts manually releases a held order back to the Accounts pending queue."""
    _require_status(order, "ON_HOLD")
    order.status = "PENDING_ACCOUNTS"
    order.status_before_hold = ""
    order.accounts_hold_until = None
    order.save()
    return order

@transaction.atomic
def purchase_verify(order, user, items, remarks=""):
    """Step 2: Purchase VERIFIES the OAF - picks the distributor and buying (cost) rate of every stock line.
    This is only a verification. NO distributor PO is created here (see raise_purchase_orders)."""
    _require_status(order, "PENDING_PURCHASE")
    by_id = {i.pk: i for i in order.items.select_related("product")}
    for row in items:
        it = by_id.get(int(row.get("id", 0)))
        if not it:
            raise ValidationError("Unknown order line.")
        it.distributor_id = row.get("distributor") or None
        it.cost_rate = D(row.get("cost_rate"))
        it.save(update_fields=["distributor", "cost_rate"])
    for it in by_id.values():
        it.refresh_from_db()
        if it.is_stock_item and (not it.distributor_id or it.cost_rate <= 0):
            raise ValidationError(f"Select the distributor and a cost rate for '{it.description}'.")
    order.purchase_checked_by, order.purchase_checked_at = user, timezone.now()
    order.purchase_remarks = remarks or ""
    order.status = "PENDING_ACCOUNTS"
    order.save()
    notify_roles(["ACCOUNTS"], f"Order Approval {order.number} verified by Purchase - awaiting Accounts approval",
                 f"{order.customer.name} / {order.project}\nVerified by {user.username}.")
    return order


@transaction.atomic
def accounts_approve(order, user, credit_days=None, payment_terms=None, remarks=""):
    """Step 3: Accounts approval (only after Purchase verification). Releases the OAF to Purchase for PO raising."""
    _require_status(order, "PENDING_ACCOUNTS")
    if order.purchase_checked_at is None:
        raise ValidationError("Purchase verification is compulsory before Accounts approval.")
    if credit_days not in (None, ""):
        order.credit_days = int(credit_days)
    if payment_terms is not None:
        order.payment_terms = payment_terms
    order.accounts_approved_by, order.accounts_approved_at = user, timezone.now()
    order.accounts_remarks = remarks or ""
    order.accounts_hold_until = None
    order.accounts_hold_reason = ""
    order.status = "APPROVED"
    order.save()
    notify_roles(["PURCHASE_MANAGER"], f"Order {order.number} approved - raise distributor PO(s)",
                 f"{order.customer.name} / {order.project}\nApproved by Accounts: {user.username}.")
    return order


@transaction.atomic
def reject_order(order, user, reason):
    """Purchase may reject at verification; Accounts may reject at approval (or while on hold)."""
    _require_status(order, "PENDING_PURCHASE", "PENDING_ACCOUNTS", "ON_HOLD")
    if not (reason or "").strip():
        raise ValidationError("A rejection reason is required.")
    order.status, order.rejection_reason, order.rejected_by = "REJECTED", reason.strip(), user
    order.accounts_hold_until, order.accounts_hold_reason, order.status_before_hold = None, "", ""
    order.save()
    notify_roles(["SALES", "SALES_MANAGER"], f"Order Approval {order.number} rejected", reason)
    return order


@transaction.atomic
def reopen_order(order, user):
    _require_status(order, "REJECTED")
    order.status = "DRAFT"
    order.purchase_checked_at = order.accounts_approved_at = None
    order.save()
    return order


@transaction.atomic
def stop_order(order, user, reason):
    """Super Admin stop control: freezes every further step (approval, PO, invoicing)."""
    if order.status == "STOPPED":
        raise ValidationError("Already stopped.")
    order.status_before_stop, order.status = order.status, "STOPPED"
    order.stopped_by, order.stop_reason = user, reason or ""
    order.save()
    return order


@transaction.atomic
def resume_order(order, user):
    if order.status != "STOPPED":
        raise ValidationError("Order is not stopped.")
    order.status = order.status_before_stop or "DRAFT"
    order.status_before_stop = ""
    order.save()
    return order


# ----------------------------------------------------------------------------- distributor POs (separate step)
@transaction.atomic
def raise_purchase_orders(order, user, lines=None, notes=""):
    """Step 4: Purchase raises distributor PO(s) from an Accounts-APPROVED OAF.

    * Can be called MANY times: every call creates new POs for the quantities chosen now, so one OAF can
      have several POs (also several to the same distributor, e.g. staggered deliveries).
    * lines = [{"id": <oaf line id>, "qty": <qty now>, optional "distributor", "cost_rate"}].
      Empty / None => every stock line, for its full still-unplaced quantity.
    * One PO is created per distributor in each call; PO qty can never exceed the OAF line qty in total.
    """
    _require_status(order, "APPROVED", "PURCHASE_ORDER_RAISED")
    items = {i.pk: i for i in order.items.select_related("product", "distributor")}
    chosen = []                                   # [(order_item, qty)]
    if lines:
        for row in lines:
            it = items.get(int(row.get("id", 0)))
            if not it:
                raise ValidationError("Unknown order line.")
            if "distributor" in row and row["distributor"]:
                it.distributor_id = int(row["distributor"])
            if row.get("cost_rate") not in (None, ""):
                it.cost_rate = D(row["cost_rate"])
            qty = D(row.get("qty"), str(it.po_pending_qty))
            if qty <= 0:
                continue
            chosen.append((it, qty))
    else:
        chosen = [(it, it.po_pending_qty) for it in items.values() if it.po_pending_qty > 0]
    if not chosen:
        raise ValidationError("Nothing left to place on a distributor PO for this order.")
    groups = defaultdict(list)
    for it, qty in chosen:
        if not it.is_stock_item:
            raise ValidationError(f"'{it.description}' is a service line and does not need a distributor PO.")
        if not it.distributor_id or it.cost_rate <= 0:
            raise ValidationError(f"'{it.description}' has no verified distributor / cost rate.")
        if qty > it.po_pending_qty:
            raise ValidationError(f"'{it.description}': only {it.po_pending_qty:g} is still unplaced "
                                  f"(ordered {it.qty:g}, already on POs {it.po_qty:g}).")
        it.save(update_fields=["distributor", "cost_rate"])
        groups[it.distributor_id].append((it, qty))
    created = []
    for entries in groups.values():
        po = PurchaseOrder.objects.create(
            number=NumberSequence.next("PO", "PO"), distributor=entries[0][0].distributor, status="DRAFT",
            reference=f"{order.customer.name} / {order.project or order.number}",
            end_user=order.customer.name, project=order.project, order=order, created_by=user,
            notes=(notes or f"Raised from Order Approval {order.number} (Customer PO {order.customer_po_number})."))
        for it, qty in entries:
            PurchaseOrderItem.objects.create(
                po=po, product=it.product, description=it.description, hsn_sac=it.hsn_sac, qty=qty,
                rate=it.cost_rate, gst_percent=it.gst_percent, order_item=it)
        created.append(po)
    if order.status != "PURCHASE_ORDER_RAISED":
        order.status = "PURCHASE_ORDER_RAISED"
        order.save(update_fields=["status", "updated_at"])
    notify_roles(["ACCOUNTS"], f"Distributor PO(s) raised for Order {order.number}",
                 f"{order.customer.name} / {order.project}\nPO(s): {', '.join(p.number for p in created)} (by {user.username}).")
    return created


# ----------------------------------------------------------------------------- distributor invoice receipt
@transaction.atomic
def receive_distributor_invoice(po, data, user):
    """Record a distributor's invoice against a PO and INCREASE stock for catalogue products."""
    po = PurchaseOrder.objects.select_for_update().get(pk=po.pk)   # lock: no double processing of the same PO
    if data.get("distributor") and int(data["distributor"]) != po.distributor_id:
        raise ValidationError("The selected PO does not belong to that distributor.")
    if po.status == "CANCELLED":
        raise ValidationError("This purchase order is cancelled.")
    if po.order_id and po.order.status == "STOPPED":
        raise ValidationError("The linked order is STOPPED by the Super Admin; goods receipt is frozen.")
    if po.order_id and po.order.status not in ("APPROVED", "PURCHASE_ORDER_RAISED"):
        raise ValidationError("The linked OAF is not in an approved state; goods receipt is not allowed.")
    if all(i.qty <= i.received_qty for i in po.items.all()):
        raise ValidationError("This PO is already fully received. Nothing is outstanding.")
    invoice_no = (data.get("invoice_no") or "").strip()
    if not invoice_no:
        raise ValidationError({"invoice_no": "Distributor invoice number is required."})
    if DistributorInvoice.objects.filter(po=po, invoice_no=invoice_no).exists():
        raise ValidationError({"invoice_no": "This invoice number is already recorded for the PO."})
    po_items = {i.pk: i for i in po.items.select_related("product")}
    rows = [r for r in data.get("items", []) if D(r.get("qty")) > 0]
    if not rows:
        raise ValidationError("Enter a received quantity for at least one line.")
    inv = DistributorInvoice.objects.create(
        po=po, invoice_no=invoice_no, invoice_date=data.get("invoice_date") or timezone.localdate(),
        received_on=data.get("received_on") or timezone.localdate(), notes=data.get("notes") or "", received_by=user)
    for r in rows:
        pi = po_items.get(int(r.get("po_item", 0)))
        if not pi:
            raise ValidationError("Line does not belong to this PO.")
        qty = D(r["qty"])
        if qty > pi.qty - pi.received_qty:
            raise ValidationError(f"'{pi.description}': only {pi.qty - pi.received_qty:g} still pending on the PO.")
        rate = D(r.get("rate"), str(pi.rate))
        if rate < 0:
            raise ValidationError(f"'{pi.description}': rate cannot be negative.")
        DistributorInvoiceItem.objects.create(invoice=inv, po_item=pi, qty=qty, rate=rate, gst_percent=pi.gst_percent)
        if pi.product_id:
            StockMovement.objects.create(product_id=pi.product_id, qty=qty, kind="IN", created_by=user,
                                         reference=f"{po.distributor.name} inv {invoice_no} / {po.number}")
    full = all(i.qty <= i.received_qty for i in po.items.all())
    po.status = "RECEIVED" if full else "PARTIAL"
    po.save(update_fields=["status"])
    return inv


# ----------------------------------------------------------------------------- customer tax invoice
@transaction.atomic
def create_tax_invoice(order, data, user):
    """Accounts generates a Customer Tax Invoice for an Accounts-APPROVED order.

    Stock lines can only be invoiced up to the quantity actually RECEIVED against the distributor PO items of
    that line (OrderApprovalItem.invoiceable_qty); service lines need no receipt. Issuing the invoice is the
    stock OUT event and happens here exactly once.
    """
    if order.status == "STOPPED":
        raise ValidationError("This order is STOPPED by the Super Admin. Ask the Super Admin to resume it.")
    if order.status not in ("APPROVED", "PURCHASE_ORDER_RAISED"):
        raise ValidationError("Customer invoicing is allowed only after Purchase verification and Accounts approval.")
    order_items = {i.pk: i for i in order.items.select_related("product")}
    lines, need = [], defaultdict(Decimal)
    for row in data.get("items", []):
        qty = D(row.get("qty"))
        if qty <= 0:
            continue
        oi = order_items.get(int(row.get("order_item", 0)))
        if not oi:
            raise ValidationError("Line does not belong to this order.")
        if qty > oi.invoiceable_qty:
            raise ValidationError(f"'{oi.description}': only {oi.invoiceable_qty:g} can be invoiced now "
                                  "(goods must be received from the distributor first).")
        lines.append((oi, qty))
        if oi.is_stock_item:
            need[oi.product_id] += qty
    if not lines:
        raise ValidationError("Select at least one line to invoice.")
    for pid, qty in need.items():
        have = stock_on_hand(pid)
        if have < qty:
            raise ValidationError(f"Insufficient stock for product id {pid}: required {qty:g}, available {have:g}.")

    inv_date = data.get("invoice_date") or timezone.localdate()
    if isinstance(inv_date, str):
        from datetime import date as _d
        inv_date = _d.fromisoformat(inv_date)
    credit = int(data.get("credit_days") if data.get("credit_days") not in (None, "") else order.credit_days)
    inv = TaxInvoice.objects.create(
        number=NumberSequence.next("TI", "TI"), order=order, customer=order.customer, project=order.project,
        invoice_date=inv_date, credit_days=credit, due_date=inv_date + timedelta(days=credit),
        terms=data.get("terms") or order.payment_terms or "Payment as per agreed credit terms. Interest may be charged on overdue amounts.",
        created_by=user)
    for oi, qty in lines:
        TaxInvoiceItem.objects.create(
            invoice=inv, order_item=oi, product=oi.product, description=oi.description, hsn_sac=oi.hsn_sac, qty=qty,
            rate=oi.rate, discount_percent=oi.discount_percent, gst_percent=oi.gst_percent, cost_rate=oi.actual_cost_rate)
        if oi.is_stock_item:
            StockMovement.objects.create(product_id=oi.product_id, qty=-qty, kind="OUT", created_by=user, reference=inv.number)

    total = inv.grand_total
    plan = data.get("installments") or []
    if plan:
        if abs(sum((D(p.get("amount")) for p in plan), Decimal("0")) - total) > CENT:
            raise ValidationError(f"Instalments must add up to the invoice total ({total}).")
        for n, p in enumerate(plan, 1):
            due = p.get("due_date")
            if not due:
                raise ValidationError("Every instalment needs a due date.")
            PaymentInstallment.objects.create(invoice=inv, seq=n, label=p.get("label") or f"Instalment {n}",
                                              due_date=due, amount=D(p["amount"]))
    else:
        PaymentInstallment.objects.create(invoice=inv, seq=1, label="Full payment", due_date=inv.due_date, amount=total)
    return inv


@transaction.atomic
def cancel_tax_invoice(inv, user, reason):
    """Cancel an invoice that has no receipts and put the goods back into stock."""
    if inv.status != "ISSUED":
        raise ValidationError("Invoice is already cancelled.")
    if inv.receipts.exists():
        raise ValidationError("Receipts exist against this invoice; cannot cancel.")
    inv.status, inv.cancel_reason = "CANCELLED", (reason or "")[:200]
    inv.save(update_fields=["status", "cancel_reason"])
    for it in inv.items.all():
        if it.product_id:
            StockMovement.objects.create(product_id=it.product_id, qty=it.qty, kind="REV", created_by=user,
                                         reference=f"{inv.number} cancelled")
    return inv


# ----------------------------------------------------------------------------- Accounts invoice queue
def invoice_state(order):
    """Where an approved order stands for customer invoicing.
      PENDING   - at least one line has received/unbilled quantity (or is a service line): Accounts can invoice now.
      COMPLETED - every line is fully invoiced.
      WAITING   - nothing to invoice yet (goods not received from the distributor).
    Decided purely from quantities, so partial receipts / partial invoices behave correctly."""
    items = list(order.items.all())
    if any(i.invoiceable_qty > 0 for i in items):
        return "PENDING"
    if items and all(i.invoiced_qty >= i.qty for i in items):
        return "COMPLETED"
    return "WAITING"


def last_invoice_date(order):
    dates = [t.invoice_date for t in order.tax_invoices.all() if t.status == "ISSUED"]
    return max(dates) if dates else None


def invoice_queue(win=(None, None)):
    """Return {"PENDING": [...], "WAITING": [...], "COMPLETED": [...]} of approved orders.
    Date window: PENDING/WAITING by the OAF creation date, COMPLETED by the date of the last tax invoice.
    The SAME function feeds the queue screen and the Accounts dashboard, so their counts always agree."""
    from .filters import in_window
    release_expired_accounts_holds()
    qs = OrderApproval.objects.filter(status__in=("APPROVED", "PURCHASE_ORDER_RAISED")) \
        .select_related("quotation__customer", "quotation__owner") \
        .prefetch_related("items__product", "items__distributor", "purchase_orders__distributor", "tax_invoices")
    out = {"PENDING": [], "WAITING": [], "COMPLETED": []}
    for o in qs:
        state = invoice_state(o)
        ref = last_invoice_date(o) if state == "COMPLETED" else o.created_at
        if in_window(ref, win):
            out[state].append(o)
    return out


# ----------------------------------------------------------------------------- reminders
def reminder_slot(due_date, today, now):
    """Which reminder (if any) is due today?  5/4/3/2 days before, on the due date, then twice daily when overdue."""
    gap = (due_date - today).days
    if gap in REMINDER_PRE_DAYS:
        return f"PRE{gap}"
    if gap == 0:
        return "DUE"
    if gap < 0:
        return f"OVD-{today.isoformat()}-{'AM' if now.hour < OVERDUE_PM_HOUR else 'PM'}"
    return None


def reminder_text(inv, inst, outstanding, today):
    gap = (inst.due_date - today).days
    contact = inv.customer.contact_person or inv.customer.name
    due = inst.due_date.strftime("%d-%m-%Y")
    if gap > 0:
        line = f"This is a gentle reminder that payment of Rs. {outstanding} against Tax Invoice {inv.number} is due on {due} ({gap} day(s) from today)."
        subject = f"Payment reminder: Invoice {inv.number} due on {due}"
    elif gap == 0:
        line = f"Payment of Rs. {outstanding} against Tax Invoice {inv.number} is due today ({due})."
        subject = f"Payment due today: Invoice {inv.number}"
    else:
        line = f"Payment of Rs. {outstanding} against Tax Invoice {inv.number} was due on {due} and is now overdue by {-gap} day(s)."
        subject = f"OVERDUE: Invoice {inv.number} - payment pending"
    body = (f"Dear {contact},\n\nGreetings from {settings.COMPANY_NAME}.\n\n{line} "
            f"Please arrange the payment at the earliest and share the UTR / cheque details with us. "
            f"The invoice is attached for your reference. If you have already paid, kindly ignore this message.\n\n"
            f"Warm regards,\n{settings.COMPANY_NAME}")
    return subject, body


def run_reminders(now=None, dry_run=False):
    """Send due reminders by e-mail and WhatsApp. Safe to run any number of times a day:
    each (instalment, slot, channel) is sent at most once. Schedule it twice daily (09:00 and 17:00)."""
    from .documents import send_email, send_whatsapp, tax_invoice_doc   # local import: avoids import cycle
    now = timezone.localtime(now or timezone.now())
    today = now.date()
    summary = {"checked": 0, "sent": 0, "skipped": 0, "failed": 0, "details": []}
    qs = PaymentInstallment.objects.filter(invoice__status="ISSUED").select_related("invoice__customer")
    for inv_id in sorted(set(qs.values_list("invoice_id", flat=True))):
        inv = TaxInvoice.objects.select_related("customer").get(pk=inv_id)
        doc = None
        for inst, _paid, outstanding in inv.installment_status():
            if outstanding <= 0:
                continue
            summary["checked"] += 1
            slot = reminder_slot(inst.due_date, today, now)
            if not slot:
                continue
            subject, body = reminder_text(inv, inst, money(outstanding), today)
            for channel in ("EMAIL", "WHATSAPP"):
                if ReminderLog.objects.filter(installment=inst, slot=slot, channel=channel, status__in=["SENT", "SKIPPED"]).exists():
                    continue
                if dry_run:
                    summary["details"].append(f"{inv.number} {slot} {channel} (dry run)")
                    continue
                status, detail = "SENT", ""
                try:
                    doc = doc or tax_invoice_doc(inv)
                    msg = dict(doc, subject=subject, body=body)
                    if channel == "EMAIL":
                        if not msg["email"]:
                            status, detail = "SKIPPED", "No customer email on record"
                        else:
                            send_email(msg)
                    else:
                        sent, link = send_whatsapp(msg)
                        if not sent:
                            status, detail = "SKIPPED", "WhatsApp API not configured or no phone; link: " + link[:200]
                except Exception as exc:  # network / SMTP problems must not stop the batch
                    status, detail = "FAILED", str(exc)[:290]
                ReminderLog.objects.create(installment=inst, slot=slot, channel=channel, status=status, detail=detail)
                summary[{"SENT": "sent", "SKIPPED": "skipped", "FAILED": "failed"}[status]] += 1
                summary["details"].append(f"{inv.number} {slot} {channel}: {status} {detail}".strip())
    return summary
