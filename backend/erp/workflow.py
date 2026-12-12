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

from .models import (DistributorInvoice, DistributorInvoiceItem, DistributorProduct, NumberSequence, OrderApproval,
                     OrderApprovalItem, PaymentInstallment, PurchaseOrder, PurchaseOrderItem, ReminderLog,
                     StockMovement, TaxInvoice, TaxInvoiceItem, User, Orc, OrcLine, OrcRecipient, Receipt, money, stock_on_hand)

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
            raise ValidationError("Complete and save the ORC Declaration before submitting this OAF for Purchase preparation.")
        order.status = "PENDING_ORC_PURCHASE"
        order.save()
        notify_roles(["PURCHASE_MANAGER"], f"Order Approval {order.number} awaits Purchase ORC preparation",
                     f"{order.customer.name} / {order.project}\nCustomer PO: {order.customer_po_number}\nSubmitted by {user.username}.")
    else:
        order.status = "PENDING_PURCHASE"
        order.save()
        notify_roles(["PURCHASE_MANAGER"], f"Order Approval {order.number} awaits Purchase verification",
                     f"{order.customer.name} / {order.project}\nCustomer PO: {order.customer_po_number}\nPrepared by {user.username}.")
    return order


@transaction.atomic
def save_orc_declaration(order, user, declaration):
    """Save Sales-only ORC declaration data while the OAF is still a Draft.

    Purchase-only distributor and price fields are deliberately discarded here.
    """
    import re

    _require_status(order, "DRAFT")
    if not order.orc_applicable:
        raise ValidationError("ORC declaration is available only when ORC Applicable is Yes.")
    if not isinstance(declaration, dict):
        raise ValidationError("Invalid ORC declaration.")

    recipient_type = str(declaration.get("recipient_type") or "").upper()
    if recipient_type not in ("COMPANY", "INDIVIDUAL"):
        raise ValidationError({"recipient_type": "Select Company or Individual."})
    required = ("recipient_name", "contact_person", "contact_number", "end_user_company_name", "pan", "payment_mode")
    clean = {"recipient_type": recipient_type}
    for key in required:
        value = str(declaration.get(key) or "").strip()
        if not value:
            raise ValidationError({key: "This field is required."})
        clean[key] = value
    clean["pan"] = clean["pan"].upper()
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", clean["pan"]):
        raise ValidationError({"pan": "Enter a valid 10-character PAN."})
    if clean["payment_mode"] not in ("BANK_TRANSFER", "CASH", "UPI", "CHEQUE"):
        raise ValidationError({"payment_mode": "Select a valid payment mode."})

    rows = declaration.get("lines")
    if not isinstance(rows, list) or not rows:
        raise ValidationError({"lines": "Add at least one ORC item."})
    items = {str(i.pk): i for i in order.items.all()}
    clean_lines, seen = [], set()
    for row in rows:
        try:
            item_id = str(int(row.get("order_item")))
            qty = D(row.get("qty"))
            amount = D(row.get("orc_amount"))
        except (AttributeError, TypeError, ValueError):
            raise ValidationError("Each ORC line must identify an OAF item, quantity and ORC amount.")
        item = items.get(item_id)
        if not item or item_id in seen:
            raise ValidationError("Select each valid OAF item only once in the ORC declaration.")
        if qty <= 0 or qty > item.qty:
            raise ValidationError({"qty": f"ORC quantity for '{item.description}' must be above zero and cannot exceed the OAF quantity."})
        if amount <= 0:
            raise ValidationError({"orc_amount": "ORC amount must be greater than zero for each selected ORC item."})
        clean_lines.append({"order_item": item.pk, "qty": str(qty), "orc_amount": str(amount)})
        seen.add(item_id)

    clean["lines"] = clean_lines
    order.orc_declaration = clean
    order.save(update_fields=["orc_declaration", "updated_at"])
    return order


@transaction.atomic
def prepare_orc_for_approval(order, user, rows):
    """Purchase selects distributor and case-only purchase price before Super Admin approval."""
    from decimal import Decimal

    _require_status(order, "PENDING_ORC_PURCHASE")
    if not order.orc_applicable:
        raise ValidationError("This OAF is not marked ORC applicable.")
    declaration = dict(order.orc_declaration or {})
    declared = declaration.get("lines") or []
    if not declared:
        raise ValidationError("Sales ORC declaration is missing.")
    if not isinstance(rows, list):
        raise ValidationError("Purchase ORC lines must be a list.")
    supplied = {str(r.get("order_item")): r for r in rows if isinstance(r, dict)}
    if len(supplied) != len(rows) or set(supplied) != {str(r["order_item"]) for r in declared}:
        raise ValidationError("Purchase must complete distributor and price details for every declared ORC item.")

    item_map = {str(i.pk): i for i in order.items.select_related("product")}
    final_lines = []
    for line in declared:
        item_id = str(line["order_item"])
        item = item_map.get(item_id)
        row = supplied[item_id]
        if not item or not item.product_id:
            raise ValidationError("ORC can be prepared only for catalogue product lines.")
        try:
            distributor_id = int(row.get("distributor"))
            master = DistributorProduct.objects.select_related("distributor").get(
                distributor_id=distributor_id, product_id=item.product_id)
        except (TypeError, ValueError, DistributorProduct.DoesNotExist):
            raise ValidationError({"distributor": f"Select a distributor with a Product Master price for '{item.description}'."})
        master_price = D(master.cost_price)
        mode = str(row.get("purchase_price_mode") or "MASTER").upper()
        if mode in ("MANUAL", "OVERRIDE"):
            mode = "OVERRIDE"
            effective_price = D(row.get("purchase_price"))
            if effective_price <= 0:
                raise ValidationError({"purchase_price": f"Enter a positive OAF-only override for '{item.description}'."})
        elif mode == "MASTER":
            effective_price = master_price
        else:
            raise ValidationError({"purchase_price_mode": "Use MASTER or OVERRIDE."})
        if effective_price <= 0:
            raise ValidationError({"purchase_price": f"Purchase price for '{item.description}' must be above zero."})

        qty = D(line.get("qty"))
        orc_amount = D(line.get("orc_amount"))
        sales_unit = D(item.rate) * (Decimal("1") - D(item.discount_percent) / Decimal("100"))
        gross_sales = (sales_unit * qty).quantize(Decimal("0.01"))
        gross_purchase = (effective_price * qty).quantize(Decimal("0.01"))
        gross_bl = gross_sales - gross_purchase
        if gross_bl <= 0:
            raise ValidationError({"purchase_price": f"Aura Gross BL must be positive for '{item.description}'. Check the distributor price."})
        if orc_amount > gross_bl:
            raise ValidationError({"orc_amount": f"ORC amount cannot exceed Aura Gross BL for '{item.description}'."})
        orc_percent = (orc_amount / gross_bl * Decimal("100")).quantize(Decimal("0.01"))
        net_bl = gross_bl - orc_amount

        # These fields belong to this OAF line only. DistributorProduct.cost_price is never updated.
        item.distributor_id = distributor_id
        item.cost_rate = effective_price
        item.save(update_fields=["distributor", "cost_rate"])
        final_lines.append({
            **line, "distributor": distributor_id, "distributor_name": master.distributor.name,
            "master_purchase_price": str(master_price), "purchase_price_mode": mode,
            "purchase_price": str(effective_price), "gross_sales_price": str(gross_sales),
            "gross_purchase_price": str(gross_purchase), "gross_bl": str(gross_bl),
            "orc_percent": str(orc_percent), "net_bl": str(net_bl),
        })

    declaration["lines"] = final_lines
    declaration["purchase_prepared_by"] = user.username
    declaration["purchase_prepared_at"] = timezone.now().isoformat()
    order.orc_declaration = declaration
    order.save(update_fields=["orc_declaration", "updated_at"])
    order.status = "PENDING_ORC_APPROVAL"
    order.save(update_fields=["status", "updated_at"])
    notify_roles(["ADMIN"], f"Order Approval {order.number} awaits Super Admin ORC approval",
                 f"{order.customer.name} / {order.project}\nPurchase preparation completed by {user.username}.")
    return order


@transaction.atomic
def approve_orc_gate(order, user, remarks=""):
    """Approve the OAF ORC declaration and create its approved Accounts payable."""
    if not (getattr(user, "is_superuser", False) or getattr(user, "role", "") == "ADMIN"):
        raise ValidationError("Only the Super Admin can approve an ORC declaration.")

    order = OrderApproval.objects.select_for_update().get(pk=order.pk)
    _require_status(order, "PENDING_ORC_APPROVAL")

    declaration = order.orc_declaration or {}
    rows = declaration.get("lines") or []
    payment_mode = (declaration.get("payment_mode") or "").strip().upper()
    if payment_mode not in ("BANK_TRANSFER", "CASH", "UPI", "CHEQUE"):
        raise ValidationError("A valid payment mode from the OAF declaration is required before ORC approval.")
    if not order.orc_applicable or not rows:
        raise ValidationError("A complete Purchase-prepared ORC declaration is required.")

    for row in rows:
        for key in ("distributor", "master_purchase_price", "purchase_price",
                    "gross_bl", "orc_percent", "net_bl", "orc_amount",
                    "order_item", "qty"):
            if row.get(key) in (None, ""):
                raise ValidationError(f"Purchase ORC preparation is incomplete ({key}).")

    pan = (declaration.get("pan") or "").strip().upper()
    if not pan:
        raise ValidationError("The ORC recipient PAN is missing from the OAF declaration.")

    recipient = OrcRecipient.objects.filter(pan__iexact=pan).first()
    if not recipient:
        raise ValidationError(f"No ORC recipient master exists for PAN {pan}.")
    if not recipient.is_active:
        raise ValidationError("The ORC recipient master is inactive.")

    # One payable per OAF. Never silently create a second payable for the same case.
    if Orc.objects.filter(order=order).exists():
        raise ValidationError("An ORC payable already exists for this OAF. Duplicate creation stopped.")

    prepared_lines = []
    seen_items = set()
    expected_gross = Decimal("0.00")

    for row in rows:
        try:
            item_id = int(row.get("order_item"))
        except (TypeError, ValueError):
            raise ValidationError("An ORC declaration line has an invalid OAF item.")

        item = order.items.filter(pk=item_id).first()
        if not item:
            raise ValidationError("An ORC declaration line refers to an item outside this OAF.")
        if item_id in seen_items:
            raise ValidationError("The ORC declaration contains a duplicate OAF item.")
        seen_items.add(item_id)

        qty = D(row.get("qty"))
        pct = D(row.get("orc_percent"))
        bl_rate = item.bl_rate
        declared_bl = D(row.get("gross_bl"))
        declared_amount = money(D(row.get("orc_amount")))

        if qty <= 0 or qty > item.qty:
            raise ValidationError(f"Invalid ORC quantity for '{item.description}'.")
        if pct <= 0 or pct > 100:
            raise ValidationError(f"Invalid ORC percentage for '{item.description}'.")
        if bl_rate <= 0:
            raise ValidationError(f"'{item.description}' has no positive AURA BL.")

        calculated_bl = money(qty * bl_rate)
        calculated_amount = money(calculated_bl * pct / 100)

        if calculated_bl != money(declared_bl):
            raise ValidationError(
                f"AURA BL for '{item.description}' has changed since Purchase preparation. "
                "Please review the OAF before approving."
            )
        if calculated_amount != declared_amount:
            raise ValidationError(
                f"ORC amount for '{item.description}' does not match its approved declaration."
            )

        prepared_lines.append((item, qty, bl_rate, pct))
        expected_gross += calculated_amount

    if expected_gross <= 0:
        raise ValidationError("The ORC declaration has no payable amount.")

    approved_at = timezone.now()
    order.orc_approved_by = user
    order.orc_approved_at = approved_at
    order.orc_approval_remarks = (remarks or "").strip()
    order.status = "PENDING_PURCHASE"
    order.save(update_fields=[
        "orc_approved_by", "orc_approved_at", "orc_approval_remarks",
        "status", "updated_at"
    ])

    # The OAF Super Admin approval is also the ORC approval.
    orc = Orc.objects.create(
        number=NumberSequence.next("ORC", "ORC", on=approved_at.date()),
        order=order,
        recipient=recipient,
        approved_payment_mode=payment_mode,
        status="APPROVED",
        remarks=f"Created automatically from approved OAF {order.number}.",
        created_by=user,
        approved_by=user,
        approved_at=approved_at,
    )

    for item, qty, bl_rate, pct in prepared_lines:
        OrcLine.objects.create(
            orc=orc,
            order_item=item,
            qty=qty,
            bl_rate=bl_rate,
            orc_percent=pct,
        )

    # Import locally to avoid a circular import: orc.py uses workflow notifications.
    from .orc import recalc
    recalc(orc, freeze=True)

    if money(orc.gross_amount) != money(expected_gross):
        raise ValidationError("The generated ORC payable does not match the approved OAF declaration.")
    if orc.net_payable <= 0:
        raise ValidationError("ORC net payable works out to zero; approval cannot be completed.")

    notify_roles(
        ["ACCOUNTS"],
        f"ORC {orc.number} approved - payment due",
        f"{recipient.name} ({recipient.pan}): case {order.number}; "
        f"gross {orc.gross_amount}, TDS {orc.tds_amount}, net payable {orc.net_payable}."
    )
    notify_roles(
        ["PURCHASE_MANAGER"],
        f"Order Approval {order.number} approved for Purchase verification",
        f"{order.customer.name} / {order.project}\nORC approved by {user.username}."
    )
    return order


@transaction.atomic
def reject_orc_gate(order, user, reason=""):
    """Super Admin rejects the OAF's ORC declaration; Sales may reopen the OAF for correction."""
    if not (getattr(user, "is_superuser", False) or getattr(user, "role", "") == "ADMIN"):
        raise ValidationError("Only the Super Admin can reject an ORC declaration.")
    _require_status(order, "PENDING_ORC_APPROVAL")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("A rejection reason is required.")
    order.status = "REJECTED"
    order.rejection_reason = reason
    order.rejected_by = user
    order.save(update_fields=["status", "rejection_reason", "rejected_by", "updated_at"])
    notify_roles(["SALES", "SALES_MANAGER"], f"Order Approval {order.number} ORC rejected", reason)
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
    approved_orc_lines = {int(x["order_item"]): x for x in (order.orc_declaration or {}).get("lines", [])} if order.orc_applicable else {}
    for row in items:
        it = by_id.get(int(row.get("id", 0)))
        if not it:
            raise ValidationError("Unknown order line.")
        proposed_distributor = row.get("distributor") or None
        proposed_cost = D(row.get("cost_rate"))
        locked_orc = approved_orc_lines.get(it.pk)
        if locked_orc and (str(proposed_distributor) != str(locked_orc.get("distributor")) or proposed_cost != D(locked_orc.get("purchase_price"))):
            raise ValidationError(f"Distributor and purchase price for ORC-approved item '{it.description}' cannot be changed after Super Admin approval.")
        it.distributor_id = proposed_distributor
        it.cost_rate = proposed_cost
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
    order.rejection_reason = ""
    order.rejected_by = None
    order.purchase_checked_at = order.accounts_approved_at = None
    order.orc_approved_by = None
    order.orc_approved_at = None
    order.orc_approval_remarks = ""
    if order.orc_applicable and order.orc_declaration:
        declaration = dict(order.orc_declaration)
        declaration.pop("purchase_prepared_by", None)
        declaration.pop("purchase_prepared_at", None)
        for line in declaration.get("lines", []):
            for key in ("distributor", "distributor_name", "master_purchase_price", "purchase_price_mode", "purchase_price", "gross_sales_price", "gross_purchase_price", "gross_bl", "orc_percent", "net_bl"):
                line.pop(key, None)
        order.orc_declaration = declaration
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
    approved_orc_lines = {int(x["order_item"]): x for x in (order.orc_declaration or {}).get("lines", [])} if order.orc_applicable else {}
    chosen = []                                   # [(order_item, qty)]
    if lines:
        for row in lines:
            it = items.get(int(row.get("id", 0)))
            if not it:
                raise ValidationError("Unknown order line.")
            locked_orc = approved_orc_lines.get(it.pk)
            proposed_distributor = int(row["distributor"]) if row.get("distributor") else it.distributor_id
            proposed_cost = D(row["cost_rate"]) if row.get("cost_rate") not in (None, "") else it.cost_rate
            if locked_orc and (proposed_distributor != int(locked_orc["distributor"]) or proposed_cost != D(locked_orc["purchase_price"])):
                raise ValidationError(f"Distributor and purchase price for ORC-approved item '{it.description}' cannot be changed while raising POs.")
            it.distributor_id = proposed_distributor
            it.cost_rate = proposed_cost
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
