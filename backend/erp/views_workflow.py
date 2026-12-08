"""API for: Order Approval Form, distributor invoices, stock, customer tax invoices, receipts reminders, reports."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import filters, orc as orc_logic, workflow
from .documents import DocMixin, tax_invoice_doc
from .models import (DistributorInvoice, DistributorProduct, Orc, OrderApproval, Product, PurchaseOrder, Quotation, Receipt, ReminderLog,
                     StockMovement, TaxInvoice, fiscal_year, money, stock_on_hand)
from .permissions import SALES_ROLES, need, role_of, roles, team_ids
from .serializers import (DistributorInvoiceSerializer, OrderApprovalSerializer, ReminderLogSerializer,
                          StockMovementSerializer, TaxInvoiceSerializer)
from .views import visible

ZERO = Decimal("0")


# ============================================================ Order Approval Form
class OrderApprovalViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                           mixins.DestroyModelMixin, viewsets.GenericViewSet):
    """Sales submits -> Purchase VERIFIES -> Accounts approve/hold/reject -> Purchase raises distributor PO(s).
    Department queues are status-filtered so completed hand-offs disappear from the previous department's queue."""
    serializer_class = OrderApprovalSerializer
    permission_classes = [roles(*SALES_ROLES, "PURCHASE_MANAGER", "ACCOUNTS")]

    def get_queryset(self):
        # Expired Accounts holds are released on queue access, so dated holds cannot
        # permanently strand an OAF even if the reminder scheduler is not running.
        workflow.release_expired_accounts_holds()
        qs = OrderApproval.objects.select_related("quotation__customer", "quotation__owner", "prepared_by") \
            .prefetch_related("items__product", "items__distributor", "purchase_orders__distributor")
        role = role_of(self.request.user)
        if role == "ADMIN":
            pass
        elif role == "ACCOUNTS":
            qs = qs.filter(status__in=("PENDING_ACCOUNTS", "ON_HOLD"))
        elif role == "PURCHASE_MANAGER":
            qs = qs.filter(status__in=("PENDING_PURCHASE", "APPROVED", "PURCHASE_ORDER_RAISED"))
        else:
            # Sales only sees work they can still act on; once submitted, it leaves Sales.
            qs = qs.filter(quotation__owner_id__in=team_ids(self.request.user), status__in=("DRAFT", "REJECTED"))
        # optional date / month / year filter on the OAF creation date (?from= ?to= ?month= ?year=)
        return filters.filter_qs(qs, "created_at", filters.window(self.request.query_params), is_datetime=True)

    def create(self, request, *args, **kwargs):
        need(request, *SALES_ROLES)
        q = get_object_or_404(visible(request.user, Quotation.objects.all()), pk=request.data.get("quotation"))
        order = workflow.create_order(q, request.user, request.data)
        return Response(self.get_serializer(order).data, status=201)

    def destroy(self, request, *args, **kwargs):
        order = self.get_object()
        need(request, *SALES_ROLES)
        if order.status not in ("DRAFT", "REJECTED"):
            raise ValidationError("Only Draft or Rejected forms can be deleted.")
        order.delete()
        return Response(status=204)

    def _out(self, order):
        return Response(self.get_serializer(OrderApproval.objects.get(pk=order.pk)).data)

    @action(detail=True, methods=["patch"])
    def edit(self, request, pk=None):
        """Sales may edit header fields while the form is still a Draft."""
        order = self.get_object()
        need(request, *SALES_ROLES)
        if order.status != "DRAFT":
            raise ValidationError("Only Draft forms can be edited.")
        for f in ("project", "customer_po_number", "customer_po_date", "credit_days", "payment_terms"):
            if f in request.data:
                v = request.data[f]
                v = int(v or 0) if f == "credit_days" else ((v or None) if f == "customer_po_date" else (v or ""))
                setattr(order, f, v)
        if "orc_declaration" in request.data:
            if not order.orc_applicable:
                raise ValidationError({"orc_declaration": "This OAF is not marked ORC Applicable."})
            declaration = request.data.get("orc_declaration") or {}
            if not isinstance(declaration, dict):
                raise ValidationError({"orc_declaration": "Expected an ORC declaration object."})
            recipient_type = declaration.get("recipient_type")
            if recipient_type not in ("COMPANY", "INDIVIDUAL"):
                raise ValidationError({"recipient_type": "Select Company or Individual."})
            required_text = {
                "recipient_name": "Recipient company / individual name",
                "contact_person": "Contact person",
                "contact_number": "Contact number",
                "end_user_company_name": "End-user company name from customer PO",
                "pan": "PAN",
            }
            clean = {}
            for key, label in required_text.items():
                value = str(declaration.get(key, "") or "").strip()
                if not value:
                    raise ValidationError({key: f"{label} is required."})
                clean[key] = value
            pan = clean["pan"].upper()
            import re
            if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", pan):
                raise ValidationError({"pan": "Enter a valid 10-character PAN."})
            clean["pan"] = pan
            mode = declaration.get("payment_mode")
            if mode not in ("CASH", "BANK_TRANSFER"):
                raise ValidationError({"payment_mode": "Select Cash or Bank transfer."})
            clean["payment_mode"] = mode
            rows = declaration.get("lines") or []
            if not isinstance(rows, list) or not 1 <= len(rows) <= 3:
                raise ValidationError({"lines": "Add between 1 and 3 ORC product lines."})
            valid_items = {item.pk: item for item in order.items.select_related("product", "distributor").all()}
            seen = set(); clean_rows = []
            from decimal import Decimal, InvalidOperation
            for row in rows:
                try:
                    item_id = int(row.get("order_item"))
                    qty = Decimal(str(row.get("qty", "0")))
                    orc_amount = Decimal(str(row.get("orc_amount", "0")))
                    mode = str(row.get("purchase_price_mode", "MASTER")).upper()
                    distributor_id = int(row.get("distributor") or 0) or None
                except (TypeError, ValueError, InvalidOperation, AttributeError):
                    raise ValidationError({"lines": "Each line needs a valid OAF item, quantity, purchase price source and ORC amount."})
                item = valid_items.get(item_id)
                if not item or item_id in seen:
                    raise ValidationError({"lines": "Choose different product lines from this OAF only."})
                if qty <= 0 or qty > item.qty:
                    raise ValidationError({"lines": f"Quantity for {item.description} must be above zero and not exceed OAF quantity ({item.qty})."})
                if orc_amount < 0:
                    raise ValidationError({"lines": "ORC Amount cannot be negative."})
                if mode not in ("MASTER", "MANUAL"):
                    raise ValidationError({"lines": "Purchase price source must be Master price or Manual."})
                if mode == "MASTER":
                    if not item.product_id or not distributor_id:
                        raise ValidationError({"lines": f"Select a distributor cost master for {item.description}, or choose Manual price."})
                    master = DistributorProduct.objects.filter(distributor_id=distributor_id, product_id=item.product_id).first()
                    if not master:
                        raise ValidationError({"lines": f"No distributor/product cost master exists for {item.description}. Choose Manual price if this case needs an override."})
                    purchase_rate = master.cost_price
                else:
                    try:
                        purchase_rate = Decimal(str(row.get("purchase_price", "")))
                    except (TypeError, ValueError, InvalidOperation):
                        raise ValidationError({"lines": f"Enter a valid manual purchase price for {item.description}."})
                    if purchase_rate < 0:
                        raise ValidationError({"lines": f"Manual purchase price for {item.description} cannot be negative."})
                gross_sales = money(qty * item.net_rate)
                gross_purchase = money(qty * purchase_rate)
                gross_bl = gross_sales - gross_purchase
                if gross_bl <= 0 and orc_amount > 0:
                    raise ValidationError({"lines": f"ORC Amount for {item.description} must be zero because Aura Gross BL is not positive ({gross_bl})."})
                if gross_bl > 0 and orc_amount > gross_bl:
                    raise ValidationError({"lines": f"ORC Amount for {item.description} cannot exceed Aura Gross BL ({gross_bl})."})
                orc_pct = money((orc_amount / gross_bl) * 100) if gross_bl > 0 else Decimal("0.00")
                seen.add(item_id)
                clean_rows.append({
                    "order_item": item_id, "qty": str(qty), "distributor": distributor_id,
                    "purchase_price_mode": mode, "purchase_price": str(money(purchase_rate)),
                    "orc_amount": str(money(orc_amount)), "aura_gross_sales_price": str(gross_sales),
                    "aura_gross_purchase_price": str(gross_purchase), "aura_gross_bl": str(money(gross_bl)),
                    "aura_bl_after_orc": str(money(gross_bl - orc_amount)), "orc_percent": str(orc_pct),
                })
            clean["lines"] = clean_rows
            clean["totals"] = {
                "aura_gross_sales_price": str(money(sum((Decimal(x["aura_gross_sales_price"]) for x in clean_rows), Decimal("0")))),
                "aura_gross_purchase_price": str(money(sum((Decimal(x["aura_gross_purchase_price"]) for x in clean_rows), Decimal("0")))),
                "aura_gross_bl": str(money(sum((Decimal(x["aura_gross_bl"]) for x in clean_rows), Decimal("0")))),
                "orc_amount": str(money(sum((Decimal(x["orc_amount"]) for x in clean_rows), Decimal("0")))),
                "aura_bl_after_orc": str(money(sum((Decimal(x["aura_bl_after_orc"]) for x in clean_rows), Decimal("0")))),
            }
            total_bl = Decimal(clean["totals"]["aura_gross_bl"])
            clean["totals"]["orc_percent"] = str(money(Decimal(clean["totals"]["orc_amount"]) / total_bl * 100)) if total_bl > 0 else "0.00"
            order.orc_declaration = clean
        order.save()
        return self._out(order)

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        need(request, *SALES_ROLES)
        return self._out(workflow.submit_order(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def approve_orc(self, request, pk=None):
        """Only the Super Admin can release an ORC-applicable OAF to Purchase verification."""
        if role_of(request.user) != "ADMIN":
            raise ValidationError("Only the Super Admin can approve an ORC-applicable OAF.")
        return self._out(workflow.approve_orc_gate(self.get_object(), request.user, request.data.get("remarks", "")))

    @action(detail=True, methods=["post"])
    def purchase_verify(self, request, pk=None):
        """Body: {items: [{id, distributor, cost_rate}], remarks}."""
        need(request, "PURCHASE_MANAGER")
        return self._out(workflow.purchase_verify(self.get_object(), request.user, request.data.get("items", []),
                                                  request.data.get("remarks", "")))

    @action(detail=True, methods=["post"])
    def raise_pos(self, request, pk=None):
        """Purchase raises distributor PO(s). Body (all optional): {lines: [{id, qty, distributor?, cost_rate?}], notes}.
        Call it again later for the remaining quantity - one OAF can have many POs."""
        need(request, "PURCHASE_MANAGER")
        order = self.get_object()
        pos = workflow.raise_purchase_orders(order, request.user, request.data.get("lines"), request.data.get("notes", ""))
        data = self._out(order).data
        data["created_pos"] = [{"id": p.id, "number": p.number, "distributor": p.distributor.name} for p in pos]
        return Response(data, status=201)

    @action(detail=True, methods=["post"])
    def accounts_hold(self, request, pk=None):
        need(request, "ACCOUNTS")
        return self._out(workflow.accounts_hold(self.get_object(), request.user,
                                              request.data.get("hold_until"), request.data.get("reason", "")))

    @action(detail=True, methods=["post"])
    def accounts_resume_hold(self, request, pk=None):
        need(request, "ACCOUNTS")
        return self._out(workflow.accounts_resume_hold(self.get_object(), request.user))


    @action(detail=True, methods=["post"])
    def accounts_approve(self, request, pk=None):
        need(request, "ACCOUNTS")
        d = request.data
        return self._out(workflow.accounts_approve(self.get_object(), request.user, d.get("credit_days"),
                                                   d.get("payment_terms"), d.get("remarks", "")))

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        order = self.get_object()
        need(request, "PURCHASE_MANAGER" if order.status == "PENDING_PURCHASE" else "ACCOUNTS")
        return self._out(workflow.reject_order(order, request.user, request.data.get("reason", "")))

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        need(request, *SALES_ROLES)
        return self._out(workflow.reopen_order(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        """SUPER ADMIN ONLY: freezes the order (no approval, PO receipt or invoicing until resumed)."""
        if role_of(request.user) != "ADMIN":
            raise ValidationError("Only the Super Admin can stop an order.")
        return self._out(workflow.stop_order(self.get_object(), request.user, request.data.get("reason", "")))

    @action(detail=True, methods=["post"])
    def resume(self, request, pk=None):
        if role_of(request.user) != "ADMIN":
            raise ValidationError("Only the Super Admin can resume an order.")
        return self._out(workflow.resume_order(self.get_object(), request.user))


# ============================================================ Distributor invoice receipt (stock IN)
class DistributorInvoiceViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                                viewsets.GenericViewSet):
    serializer_class = DistributorInvoiceSerializer
    permission_classes = [roles("PURCHASE_MANAGER", read=("ACCOUNTS",))]
    queryset = DistributorInvoice.objects.select_related("po__distributor").prefetch_related("items__po_item")

    def create(self, request, *args, **kwargs):
        po = get_object_or_404(PurchaseOrder, pk=request.data.get("po"))
        inv = workflow.receive_distributor_invoice(po, request.data, request.user)
        return Response(self.get_serializer(inv).data, status=201)


# ============================================================ Stock
@api_view(["GET"])
@permission_classes([roles("PURCHASE_MANAGER", "ACCOUNTS")])
def stock_levels(request):
    """Stock on hand per product = SUM of the stock ledger."""
    rows = []
    sums = {r["product"]: r for r in StockMovement.objects.values("product").annotate(
        total=Sum("qty"), inward=Sum("qty", filter=Q(qty__gt=0)), outward=Sum("qty", filter=Q(qty__lt=0)))}
    for p in Product.objects.order_by("code"):
        r = sums.get(p.pk, {})
        rows.append({"product": p.pk, "code": p.code, "name": p.name, "on_hand": r.get("total") or ZERO,
                     "inward": r.get("inward") or ZERO, "outward": -(r.get("outward") or ZERO)})
    return Response(rows)


@api_view(["GET"])
@permission_classes([roles("PURCHASE_MANAGER", "ACCOUNTS")])
def stock_ledger(request):
    qs = StockMovement.objects.select_related("product")
    if request.query_params.get("product"):
        qs = qs.filter(product_id=request.query_params["product"])
    return Response(StockMovementSerializer(qs[:300], many=True).data)


@api_view(["POST"])
@permission_classes([roles()])       # Super Admin only
def stock_adjust(request):
    """Manual stock correction (e.g. physical count difference). qty may be negative."""
    p = get_object_or_404(Product, pk=request.data.get("product"))
    qty = workflow.D(request.data.get("qty"))
    if qty == 0:
        raise ValidationError("Quantity cannot be zero.")
    if qty < 0 and stock_on_hand(p) + qty < 0:
        raise ValidationError("Adjustment would make stock negative.")
    StockMovement.objects.create(product=p, qty=qty, kind="ADJ", created_by=request.user,
                                 reference=(request.data.get("reason") or "Manual adjustment")[:120])
    return Response({"on_hand": stock_on_hand(p)})


# ============================================================ Accounts: pending list + tax invoices
@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def invoice_queue(request):
    """Accounts invoice queue in three collapsible groups: pending (can invoice now), waiting (goods not yet
    received) and completed (fully invoiced). Filters: ?from= ?to= ?month=YYYY-MM ?year=YYYY."""
    q = workflow.invoice_queue(filters.window(request.query_params))
    ctx = {"with_invoice_state": True, "request": request}
    ser = lambda rows: OrderApprovalSerializer(rows, many=True, context=ctx).data
    return Response({"pending": ser(q["PENDING"]), "waiting": ser(q["WAITING"]), "completed": ser(q["COMPLETED"]),
                     "counts": {k.lower(): len(v) for k, v in q.items()}})


@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def pending_invoices(request):
    """Legacy flat list (pending only), kept so older screens / integrations keep working."""
    q = workflow.invoice_queue(filters.window(request.query_params))
    return Response(OrderApprovalSerializer(q["PENDING"], many=True, context={"with_invoice_state": True}).data)


class TaxInvoiceViewSet(DocMixin, mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin,
                        viewsets.GenericViewSet):
    serializer_class = TaxInvoiceSerializer
    permission_classes = [roles("ACCOUNTS", read=SALES_ROLES)]
    doc_builder = staticmethod(tax_invoice_doc)

    def get_queryset(self):
        qs = TaxInvoice.objects.select_related("customer", "order__quotation").prefetch_related("items", "installments", "receipts")
        u = self.request.user
        if role_of(u) not in ("ADMIN", "ACCOUNTS"):
            qs = qs.filter(order__quotation__owner_id__in=team_ids(u))
        qs = filters.filter_qs(qs, "invoice_date", filters.window(self.request.query_params))   # date / month / year
        status = self.request.query_params.get("status")
        return qs.filter(status=status) if status else qs

    def create(self, request, *args, **kwargs):
        order = get_object_or_404(OrderApproval, pk=request.data.get("order"))
        inv = workflow.create_tax_invoice(order, request.data, request.user)
        return Response(self.get_serializer(inv).data, status=201)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        inv = workflow.cancel_tax_invoice(self.get_object(), request.user, request.data.get("reason", ""))
        return Response(self.get_serializer(inv).data)


# ============================================================ Reminders
class ReminderLogViewSet(mixins.ListModelMixin, viewsets.GenericViewSet):
    serializer_class = ReminderLogSerializer
    permission_classes = [roles("ACCOUNTS")]
    queryset = ReminderLog.objects.select_related("installment__invoice__customer")[:500]


@api_view(["POST"])
@permission_classes([roles("ACCOUNTS")])
def run_reminders_now(request):
    """Same job as RUN_REMINDERS.bat / the scheduled task. Idempotent: never double-sends a slot."""
    return Response(workflow.run_reminders(dry_run=bool(request.data.get("dry_run"))))


# ============================================================ Reports
def _range(request):
    fy = fiscal_year()
    start = date(int(fy[:4]), 4, 1)
    def parse(k, default):
        v = request.query_params.get(k)
        try:
            return date.fromisoformat(v) if v else default
        except ValueError:
            raise ValidationError(f"Invalid date for '{k}'. Use YYYY-MM-DD.")
    return parse("from", start), parse("to", timezone.localdate())


def _split(tax, party_state):
    """(cgst, sgst, igst) - intra-state supplies split equally, inter-state is IGST."""
    if (party_state or "").strip().lower() == settings.COMPANY_STATE.lower():
        half = money(tax / 2)
        return half, tax - half, ZERO
    return ZERO, ZERO, tax


@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def report_gst(request):
    """GST summary: output GST (customer tax invoices) vs input GST (distributor invoices).
    net > 0 => GST PAYABLE to government; net < 0 => GST RECEIVABLE (input credit)."""
    start, end = _range(request)
    out_rows, in_rows = [], []
    t = defaultdict(lambda: ZERO)
    for inv in TaxInvoice.objects.filter(status="ISSUED", invoice_date__range=(start, end)).select_related("customer").prefetch_related("items"):
        tax = inv.tax_total
        c, s, i = _split(tax, inv.customer.state)
        out_rows.append({"number": inv.number, "date": inv.invoice_date, "party": inv.customer.name, "gstin": inv.customer.gstin,
                         "taxable": inv.subtotal, "cgst": c, "sgst": s, "igst": i, "gst": tax, "total": inv.grand_total})
        t["out_taxable"] += inv.subtotal; t["out_gst"] += tax
    for inv in DistributorInvoice.objects.filter(received_on__range=(start, end)).select_related("po__distributor").prefetch_related("items"):
        tax = inv.tax_total
        c, s, i = _split(tax, inv.po.distributor.state)
        in_rows.append({"number": inv.invoice_no, "date": inv.received_on, "party": inv.po.distributor.name, "gstin": inv.po.distributor.gstin,
                        "taxable": inv.subtotal, "cgst": c, "sgst": s, "igst": i, "gst": tax, "total": inv.grand_total})
        t["in_taxable"] += inv.subtotal; t["in_gst"] += tax
    net = t["out_gst"] - t["in_gst"]
    return Response({"from": start, "to": end, "output": out_rows, "input": in_rows,
                     "output_gst": t["out_gst"], "input_gst": t["in_gst"], "net": net,
                     "payable": max(net, ZERO), "receivable": max(-net, ZERO),
                     "output_taxable": t["out_taxable"], "input_taxable": t["in_taxable"]})


@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def report_profit(request):
    """Profit EXCLUDING GST: taxable sale value minus the purchase cost of the items actually sold."""
    start, end = _range(request)
    rows, sales, cost = [], ZERO, ZERO
    for inv in TaxInvoice.objects.filter(status="ISSUED", invoice_date__range=(start, end)).select_related("customer").prefetch_related("items"):
        s, c = inv.subtotal, inv.cost_total
        rows.append({"number": inv.number, "date": inv.invoice_date, "customer": inv.customer.name, "sales": s, "cost": c,
                     "profit": s - c, "margin": round((s - c) / s * 100, 1) if s else 0})
        sales += s; cost += c
    return Response({"from": start, "to": end, "rows": rows, "sales": sales, "cost": cost, "profit": sales - cost,
                     "margin": round((sales - cost) / sales * 100, 1) if sales else 0})


@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def report_receivables(request):
    """Outstanding invoices with ageing buckets and per-instalment due dates."""
    today = timezone.localdate()
    rows, buckets, total = [], defaultdict(lambda: ZERO), ZERO
    for inv in TaxInvoice.objects.filter(status="ISSUED").select_related("customer").prefetch_related("items", "receipts", "installments"):
        bal = inv.balance
        if bal <= 0:
            continue
        nxt = next((i for i, _p, o in inv.installment_status() if o > 0), None)
        due = nxt.due_date if nxt else inv.due_date
        late = (today - due).days
        bucket = "Not due" if late <= 0 else "1-30" if late <= 30 else "31-60" if late <= 60 else "60+"
        rows.append({"number": inv.number, "customer": inv.customer.name, "invoice_date": inv.invoice_date, "due_date": due,
                     "total": inv.grand_total, "paid": inv.paid, "balance": bal, "days_overdue": max(late, 0), "bucket": bucket})
        buckets[bucket] += bal; total += bal
    return Response({"rows": rows, "buckets": buckets, "total": total})


@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def accounts_dashboard(request):
    today = timezone.localdate()
    m0 = today.replace(day=1)
    live = TaxInvoice.objects.filter(status="ISSUED").prefetch_related("items", "receipts", "installments")
    outstanding = overdue = ZERO
    upcoming = []
    for inv in live:
        for inst, _p, out in inv.installment_status():
            if out <= 0:
                continue
            outstanding += out
            if inst.due_date < today:
                overdue += out
            elif inst.due_date <= today + timedelta(days=7):
                upcoming.append({"invoice": inv.number, "customer": inv.customer.name, "due_date": inst.due_date, "amount": out})
    queue = workflow.invoice_queue()            # same function as the queue screen => counts always agree
    pending = len(queue["PENDING"])
    collected = Receipt.objects.filter(received_on__gte=m0).aggregate(s=Sum("amount"))["s"] or ZERO
    return Response({
        "pending_orders_to_invoice": pending,
        "completed_orders": len(queue["COMPLETED"]),
        "orders_waiting_for_goods": len(queue["WAITING"]),
        "awaiting_purchase_verification": OrderApproval.objects.filter(status="PENDING_PURCHASE").count(),
        "orc_awaiting_approval": Orc.objects.filter(status="PENDING_APPROVAL").count(),
        "orc_payable_balance": sum((o.balance for o in Orc.objects.filter(status="APPROVED").prefetch_related("payments")), ZERO),
        "awaiting_accounts_approval": OrderApproval.objects.filter(status="PENDING_ACCOUNTS").count(),
        "outstanding": outstanding, "overdue": overdue, "collected_this_month": collected,
        "invoiced_this_month": sum((i.grand_total for i in live.filter(invoice_date__gte=m0)), ZERO),
        "upcoming_dues": sorted(upcoming, key=lambda r: r["due_date"]),
        "reminder_failures": ReminderLog.objects.filter(status="FAILED", sent_at__date__gte=today - timedelta(days=3)).count()})
