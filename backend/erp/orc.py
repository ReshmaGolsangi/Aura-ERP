"""ORC (commission) business rules + case closure + ORC reports.

DEFINITIONS (agreed requirements, all in this one file so they are easy to audit):

  AURA BL (bottom line) per unit = net selling rate after discount - actual purchase cost rate, both ex-GST
        (OrderApprovalItem.bl_rate in models.py).
  ORC line amount   = qty x AURA BL per unit x ORC %.
  ORC gross         = sum of its line amounts.
  TDS               = settings.ORC_TDS_PERCENT % when gross is ABOVE settings.ORC_TDS_THRESHOLD (default 10% / Rs 20,000);
                      see compute_tds() for the PER_ORC / FY_AGGREGATE / EXCESS_ONLY options. FROZEN at Super Admin approval.
  Net payable       = gross - TDS. Accounts pays the NET amount (partial payments allowed).

  ORC lifecycle     DRAFT -> PENDING_APPROVAL -> APPROVED (Super Admin ONLY) | REJECTED -> (reopen) DRAFT ; CANCELLED.

  CASE (= OAF) is CLOSED only when ALL of these hold, otherwise it is OPEN:
      1. every line is fully invoiced and at least one tax invoice is issued,
      2. every issued tax invoice has zero balance (customer paid in full),
      3. every live ORC (draft / awaiting approval / approved) is APPROVED and fully paid.
  A case is RED whenever condition 3 fails (an ORC exists that is not yet fully paid).
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from .models import (NumberSequence, Orc, OrcLine, OrcPayment, OrcRecipient, OrderApproval, OrderApprovalItem,
                     fiscal_year, money)
from .permissions import role_of
from .workflow import D, notify_roles

ORC_ORDER_STATUSES = ("APPROVED", "PURCHASE_ORDER_RAISED")      # an ORC can only be raised on an approved, live case


# ----------------------------------------------------------------------------- money rules
def recalc(orc, freeze=False):
    """Recompute gross / TDS / net from the lines. Until approval the TDS shown is a live preview;
    approve_orc() calls recalc(freeze=True) once and from then on the stored values never change."""
    # Always query the lines fresh: API querysets prefetch them, and a stale cache would hide a BL re-snapshot.
    gross = money(sum((l.amount for l in OrcLine.objects.filter(orc=orc)), Decimal("0")))
    orc.gross_amount = gross
    tds, pct = compute_tds(orc, gross)
    orc.tds_amount, orc.tds_percent = tds, pct
    orc.net_payable = gross - tds
    orc.save(update_fields=["gross_amount", "tds_amount", "tds_percent", "net_payable"])
    return orc


def compute_tds(orc, gross):
    """Return (tds_amount, tds_percent_applied). Rules come from settings (ORC_TDS_*), never hard-coded."""
    pct = D(settings.ORC_TDS_PERCENT)
    thr = D(settings.ORC_TDS_THRESHOLD)
    excess_only = settings.ORC_TDS_ON_EXCESS_ONLY
    zero = Decimal("0.00")
    if pct <= 0:
        return zero, zero
    if settings.ORC_TDS_BASIS == "FY_AGGREGATE":
        # Threshold tested on the recipient's total approved ORCs in the same financial year.
        when = (orc.approved_at or timezone.now()).date()
        fy = fiscal_year(when)
        prior = [o for o in Orc.objects.filter(recipient=orc.recipient, status="APPROVED").exclude(pk=orc.pk)
                 if fiscal_year(o.approved_at.date()) == fy]
        prior_gross = sum((o.gross_amount for o in prior), Decimal("0"))
        prior_tds = sum((o.tds_amount for o in prior), Decimal("0"))
        total = prior_gross + gross
        if total <= thr:
            return zero, zero
        base = total - thr if excess_only else total
        due = money(base * pct / 100) - prior_tds
        return min(max(due, zero), gross), pct
    # PER_ORC (default)
    if gross <= thr:
        return zero, zero
    base = gross - thr if excess_only else gross
    return money(base * pct / 100), pct


def _refresh_bl(orc):
    """Re-snapshot AURA BL per unit from the order line's CURRENT cost (actual distributor rate when known)."""
    for ln in OrcLine.objects.filter(orc=orc).select_related("order_item"):
        bl = ln.order_item.bl_rate
        if bl <= 0:
            raise ValidationError(f"'{ln.order_item.description}' has no positive AURA BL (selling rate does not exceed cost).")
        ln.bl_rate = bl
        ln.save(update_fields=["bl_rate"])


# ----------------------------------------------------------------------------- lines validation
def _build_lines(order, rows, exclude_orc=None):
    """Validate payload lines -> [(order_item, qty, percent)]. Total ORC qty per OAF line may not exceed the line qty."""
    if not rows:
        raise ValidationError("Select at least one product line for the ORC.")
    items = {i.pk: i for i in order.items.all()}
    seen, out = set(), []
    for r in rows:
        it = items.get(int(r.get("order_item") or 0))
        if not it:
            raise ValidationError("A selected line does not belong to this case.")
        if it.pk in seen:
            raise ValidationError(f"'{it.description}' is selected twice.")
        seen.add(it.pk)
        qty, pct = D(r.get("qty")), D(r.get("orc_percent"))
        if qty <= 0:
            raise ValidationError(f"'{it.description}': enter a quantity.")
        if not (0 < pct <= 100):
            raise ValidationError(f"'{it.description}': ORC % must be above 0 and at most 100.")
        used = it.orc_qty
        if exclude_orc is not None:
            used -= sum((l.qty for l in OrcLine.objects.filter(orc=exclude_orc, order_item=it)), Decimal("0"))
        if qty > it.qty - used:
            raise ValidationError(f"'{it.description}': only {max(it.qty - used, 0):g} left for ORC "
                                  f"(ordered {it.qty:g}, already under ORC {used:g}).")
        if it.bl_rate <= 0:
            raise ValidationError(f"'{it.description}' has no positive AURA BL (selling rate does not exceed cost).")
        out.append((it, qty, pct))
    return out


def _check_order(order):
    if order.status not in ORC_ORDER_STATUSES:
        raise ValidationError("ORC can be raised only on an Accounts-approved case (not stopped / rejected).")


# ----------------------------------------------------------------------------- lifecycle
@transaction.atomic
def create_orc(order, recipient, user, rows, remarks=""):
    order = OrderApproval.objects.select_for_update().get(pk=order.pk)
    _check_order(order)
    if not recipient.is_active:
        raise ValidationError("This ORC recipient is inactive.")
    built = _build_lines(order, rows)
    orc = Orc.objects.create(number=NumberSequence.next("ORC", "ORC"), order=order, recipient=recipient,
                             remarks=remarks or "", created_by=user)
    for it, qty, pct in built:
        OrcLine.objects.create(orc=orc, order_item=it, qty=qty, bl_rate=it.bl_rate, orc_percent=pct)
    return recalc(orc)


@transaction.atomic
def update_orc(orc, user, data):
    """Edit a DRAFT ORC (recipient / remarks / lines)."""
    if orc.status != "DRAFT":
        raise ValidationError("Only a Draft ORC can be edited.")
    if "recipient" in data and data["recipient"]:
        rec = OrcRecipient.objects.filter(pk=data["recipient"], is_active=True).first()
        if not rec:
            raise ValidationError("Recipient not found or inactive.")
        orc.recipient = rec
    if "remarks" in data:
        orc.remarks = data["remarks"] or ""
    orc.save()
    if "lines" in data:
        built = _build_lines(orc.order, data["lines"], exclude_orc=orc)
        orc.lines.all().delete()
        for it, qty, pct in built:
            OrcLine.objects.create(orc=orc, order_item=it, qty=qty, bl_rate=it.bl_rate, orc_percent=pct)
    return recalc(orc)


@transaction.atomic
def submit_orc(orc, user):
    if orc.status != "DRAFT":
        raise ValidationError("Only a Draft ORC can be submitted.")
    _check_order(orc.order)
    if not orc.lines.exists():
        raise ValidationError("The ORC has no lines.")
    _refresh_bl(orc)
    orc.status, orc.submitted_at, orc.rejection_reason = "PENDING_APPROVAL", timezone.now(), ""
    orc.save(update_fields=["status", "submitted_at", "rejection_reason"])
    recalc(orc)
    notify_roles(["ADMIN"], f"ORC {orc.number} awaits Super Admin approval",
                 f"{orc.recipient.name} ({orc.recipient.pan}) - case {orc.order.number} - gross {orc.gross_amount}.")
    return orc


@transaction.atomic
def approve_orc(orc, user):
    """SUPER ADMIN ONLY. Re-snapshots AURA BL, computes TDS and FREEZES the amounts."""
    if role_of(user) != "ADMIN":
        raise PermissionDenied("Only the Super Admin can approve an ORC.")
    if orc.status != "PENDING_APPROVAL":
        raise ValidationError("Only an ORC awaiting approval can be approved.")
    _check_order(orc.order)
    # quantity limits are re-checked: another ORC may have been approved since this one was raised
    _build_lines(orc.order, [{"order_item": l.order_item_id, "qty": l.qty, "orc_percent": l.orc_percent}
                             for l in OrcLine.objects.filter(orc=orc)], exclude_orc=orc)
    _refresh_bl(orc)
    orc.status, orc.approved_by, orc.approved_at = "APPROVED", user, timezone.now()
    orc.save(update_fields=["status", "approved_by", "approved_at"])
    recalc(orc, freeze=True)
    if orc.net_payable <= 0:
        raise ValidationError("ORC amount works out to zero; nothing to approve.")
    notify_roles(["ACCOUNTS"], f"ORC {orc.number} approved - payment due",
                 f"{orc.recipient.name} ({orc.recipient.pan}): gross {orc.gross_amount}, TDS {orc.tds_amount}, net payable {orc.net_payable}.")
    return orc


@transaction.atomic
def reject_orc(orc, user, reason):
    if role_of(user) != "ADMIN":
        raise PermissionDenied("Only the Super Admin can reject an ORC.")
    if orc.status != "PENDING_APPROVAL":
        raise ValidationError("Only an ORC awaiting approval can be rejected.")
    if not (reason or "").strip():
        raise ValidationError("A rejection reason is required.")
    orc.status, orc.rejection_reason = "REJECTED", reason.strip()[:300]
    orc.save(update_fields=["status", "rejection_reason"])
    notify_roles(["ACCOUNTS"], f"ORC {orc.number} rejected", reason)
    return orc


@transaction.atomic
def reopen_orc(orc, user):
    if orc.status != "REJECTED":
        raise ValidationError("Only a rejected ORC can be re-opened.")
    orc.status, orc.rejection_reason = "DRAFT", ""
    orc.save(update_fields=["status", "rejection_reason"])
    return orc


@transaction.atomic
def cancel_orc(orc, user):
    """Draft / awaiting / rejected ORCs can be cancelled by Accounts; an APPROVED ORC only by the Super Admin and only if unpaid."""
    if orc.status == "CANCELLED":
        raise ValidationError("Already cancelled.")
    if orc.status == "APPROVED":
        if role_of(user) != "ADMIN":
            raise PermissionDenied("Only the Super Admin can cancel an approved ORC.")
        if orc.payments.exists():
            raise ValidationError("Payments exist against this ORC; it cannot be cancelled.")
    orc.status = "CANCELLED"
    orc.save(update_fields=["status"])
    return orc


@transaction.atomic
def record_payment(orc, user, data):
    """Accounts records a payment to the recipient (net of TDS). Cannot exceed the outstanding balance."""
    orc = Orc.objects.select_for_update().get(pk=orc.pk)
    if orc.status != "APPROVED":
        raise ValidationError("Payments can be recorded only against a Super Admin-approved ORC.")
    amount = money(D(data.get("amount")))
    if amount <= 0:
        raise ValidationError({"amount": "Amount must be positive."})
    if amount > orc.balance:
        raise ValidationError({"amount": f"Amount exceeds the outstanding balance of {orc.balance}."})
    paid_on = data.get("paid_on") or timezone.localdate()
    if isinstance(paid_on, str):
        try:
            paid_on = date.fromisoformat(paid_on)
        except ValueError:
            raise ValidationError({"paid_on": "Use YYYY-MM-DD."})
    mode = data.get("mode") or "NEFT/RTGS"
    if mode not in dict(OrcPayment.MODES):
        raise ValidationError({"mode": "Unknown payment mode."})
    return OrcPayment.objects.create(orc=orc, amount=amount, paid_on=paid_on, mode=mode,
                                     reference=(data.get("reference") or "")[:80],
                                     remarks=(data.get("remarks") or "")[:200], created_by=user)


# ----------------------------------------------------------------------------- case (OAF) status
def case_summary(order):
    """Everything Accounts / Super Admin needs to see whether a case is OPEN / CLOSED / RED."""
    items = list(order.items.all())
    invoices = [t for t in order.tax_invoices.all() if t.status == "ISSUED"]
    invoicing_complete = bool(invoices) and bool(items) and all(i.invoiced_qty >= i.qty for i in items)
    invoiced = sum((t.grand_total for t in invoices), Decimal("0"))
    receivable = sum((t.balance for t in invoices), Decimal("0"))
    orcs = list(order.orcs.all())
    live = [o for o in orcs if o.status in Orc.LIVE]
    approved = [o for o in live if o.status == "APPROVED"]
    unfinished = [o for o in live if o.status in ("DRAFT", "PENDING_APPROVAL")]
    orc_net = sum((o.net_payable for o in approved), Decimal("0"))
    orc_paid = sum((o.paid for o in approved), Decimal("0"))
    orc_balance = orc_net - orc_paid
    orc_cleared = not unfinished and orc_balance <= 0
    reasons = []
    if not invoicing_complete:
        reasons.append("Goods not fully invoiced to the customer.")
    if receivable > 0:
        reasons.append(f"Customer balance outstanding: {receivable}.")
    for o in unfinished:
        reasons.append(f"ORC {o.number} is not yet approved ({o.get_status_display()}).")
    if orc_balance > 0:
        reasons.append(f"ORC payable balance outstanding: {orc_balance}.")
    closed = invoicing_complete and receivable <= 0 and orc_cleared
    dates = [t.invoice_date for t in invoices]
    dates += [r.received_on for t in invoices for r in t.receipts.all()]
    dates += [p.paid_on for o in approved for p in o.payments.all()]
    return {
        "order": order.pk, "number": order.number, "customer": order.customer.name, "project": order.project,
        "customer_po_number": order.customer_po_number, "created_at": order.created_at,
        "state": "CLOSED" if closed else "OPEN", "closed": closed,
        "red": not orc_cleared,                       # ORC exists and payment is not complete
        "closed_on": max(dates) if closed and dates else None,
        "invoicing_complete": invoicing_complete, "invoiced_total": invoiced, "receivable_balance": receivable,
        "orc_count": len(live), "orc_unfinished": len(unfinished), "orc_net_payable": orc_net,
        "orc_paid": orc_paid, "orc_balance": orc_balance, "reasons": reasons,
    }


def cases_queryset():
    return OrderApproval.objects.filter(status__in=ORC_ORDER_STATUSES) \
        .select_related("quotation__customer").prefetch_related("items", "tax_invoices__items", "tax_invoices__receipts",
                                                                "orcs__payments", "orcs__lines")


# ----------------------------------------------------------------------------- reports
def _quarter_label(d):
    q = ((d.month - 4) % 12) // 3 + 1
    return f"{fiscal_year(d)} Q{q}"


def orc_report(group, win, recipient=None):
    """ORC liability / payment report over APPROVED ORCs whose APPROVAL date falls in the window.
    group: case | recipient | month | quarter | year  (quarter and year follow the Indian financial year, Apr-Mar)."""
    from .filters import in_window
    if group not in ("case", "recipient", "month", "quarter", "year"):
        raise ValidationError({"group": "Use case, recipient, month, quarter or year."})
    qs = Orc.objects.filter(status="APPROVED").select_related("order__quotation__customer", "recipient") \
        .prefetch_related("payments")
    if recipient:
        qs = qs.filter(recipient_id=recipient)
    buckets = defaultdict(lambda: {"orc_count": 0, "gross": Decimal("0"), "tds": Decimal("0"),
                                   "net": Decimal("0"), "paid": Decimal("0"), "balance": Decimal("0")})
    labels = {}
    for o in qs:
        d = o.approved_at.date()
        if not in_window(d, win):
            continue
        if group == "case":
            key = o.order.number
            labels[key] = f"{o.order.quotation.customer.name} / {o.order.project or '-'}"
        elif group == "recipient":
            key = o.recipient.pan
            labels[key] = o.recipient.name
        elif group == "month":
            key = d.strftime("%Y-%m"); labels[key] = d.strftime("%B %Y")
        elif group == "quarter":
            key = _quarter_label(d); labels[key] = "Financial-year quarter"
        else:
            key = fiscal_year(d); labels[key] = "Financial year (Apr-Mar)"
        b = buckets[key]
        b["orc_count"] += 1
        b["gross"] += o.gross_amount; b["tds"] += o.tds_amount; b["net"] += o.net_payable
        b["paid"] += o.paid; b["balance"] += o.balance
    rows = [{"key": k, "label": labels[k], **v} for k, v in sorted(buckets.items())]
    total = {f: sum((r[f] for r in rows), Decimal("0")) for f in ("orc_count", "gross", "tds", "net", "paid", "balance")}
    return {"group": group, "rows": rows, "total": total}
