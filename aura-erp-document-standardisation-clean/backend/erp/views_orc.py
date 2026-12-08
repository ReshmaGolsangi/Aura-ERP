"""API for the ORC module: recipient master (PAN), ORCs, payments, cases (open/closed/red) and ORC reports.

Access: Accounts and Super Admin only (commission data is confidential - Sales / Purchase never see it).
Only the Super Admin may approve / reject an ORC (enforced in orc.py, not just hidden in the UI).
"""
from django.shortcuts import get_object_or_404
from rest_framework import mixins, viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from . import filters, orc as orc_logic
from .models import Orc, OrcRecipient, OrderApproval
from .permissions import roles
from .serializers import OrcRecipientSerializer, OrcSerializer


class OrcRecipientViewSet(viewsets.ModelViewSet):
    """ORC master database. Recipients that already have ORCs are deactivated, never deleted."""
    queryset = OrcRecipient.objects.all()
    serializer_class = OrcRecipientSerializer
    permission_classes = [roles("ACCOUNTS")]

    def get_queryset(self):
        qs = OrcRecipient.objects.all()
        if self.request.query_params.get("active") == "1":
            qs = qs.filter(is_active=True)
        return qs

    def destroy(self, request, *args, **kwargs):
        rec = self.get_object()
        if rec.orcs.exists():
            raise ValidationError("This recipient has ORCs. Mark it inactive instead of deleting it.")
        return super().destroy(request, *args, **kwargs)


class OrcViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    serializer_class = OrcSerializer
    permission_classes = [roles("ACCOUNTS")]

    def get_queryset(self):
        qs = Orc.objects.select_related("order__quotation__customer", "recipient", "created_by", "approved_by") \
            .prefetch_related("lines__order_item", "payments__created_by")
        p = self.request.query_params
        for param, field in (("status", "status"), ("order", "order_id"), ("recipient", "recipient_id")):
            if p.get(param):
                qs = qs.filter(**{field: p[param]})
        return filters.filter_qs(qs, "created_at", filters.window(p), is_datetime=True)   # date / month / year

    def _out(self, orc, status=200):
        return Response(self.get_serializer(Orc.objects.get(pk=orc.pk)).data, status=status)

    def create(self, request, *args, **kwargs):
        d = request.data
        order = get_object_or_404(OrderApproval, pk=d.get("order"))
        rec = get_object_or_404(OrcRecipient, pk=d.get("recipient"))
        return self._out(orc_logic.create_orc(order, rec, request.user, d.get("lines") or [], d.get("remarks", "")), 201)

    @action(detail=True, methods=["patch"])
    def edit(self, request, pk=None):
        return self._out(orc_logic.update_orc(self.get_object(), request.user, request.data))

    @action(detail=True, methods=["post"])
    def submit(self, request, pk=None):
        return self._out(orc_logic.submit_orc(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def approve(self, request, pk=None):
        """SUPER ADMIN ONLY (checked inside orc.approve_orc)."""
        return self._out(orc_logic.approve_orc(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        """SUPER ADMIN ONLY (checked inside orc.reject_orc)."""
        return self._out(orc_logic.reject_orc(self.get_object(), request.user, request.data.get("reason", "")))

    @action(detail=True, methods=["post"])
    def reopen(self, request, pk=None):
        return self._out(orc_logic.reopen_orc(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        return self._out(orc_logic.cancel_orc(self.get_object(), request.user))

    @action(detail=True, methods=["post"])
    def pay(self, request, pk=None):
        """Accounts records a payment to the recipient (net of TDS). Body: amount, paid_on, mode, reference, remarks."""
        orc_logic.record_payment(self.get_object(), request.user, request.data)
        return self._out(self.get_object())


# ------------------------------------------------------------------ cases
@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def cases(request):
    """All approved cases with their OPEN / CLOSED / RED state.
    Filters: ?state=open|closed|red  plus ?from= ?to= ?month= ?year= on the case (OAF) creation date."""
    qs = filters.filter_qs(orc_logic.cases_queryset(), "created_at", filters.window(request.query_params), is_datetime=True)
    rows = [orc_logic.case_summary(o) for o in qs]
    state = (request.query_params.get("state") or "").lower()
    if state == "red":
        rows = [r for r in rows if r["red"]]
    elif state in ("open", "closed"):
        rows = [r for r in rows if r["state"] == state.upper()]
    # red cases first, then open, then closed
    rows.sort(key=lambda r: (not r["red"], r["closed"], r["number"]))
    return Response({"rows": rows, "counts": {"red": sum(r["red"] for r in rows), "open": sum(not r["closed"] for r in rows),
                                              "closed": sum(r["closed"] for r in rows)}})


@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def case_detail(request, pk):
    """One case: summary + each line with the quantity still available for ORC and its AURA BL per unit."""
    order = get_object_or_404(orc_logic.cases_queryset(), pk=pk)
    lines = [{"id": i.id, "description": i.description, "qty": i.qty, "net_rate": i.net_rate, "cost_rate": i.actual_cost_rate,
              "bl_rate": i.bl_rate, "orc_qty": i.orc_qty, "orc_available_qty": max(i.qty - i.orc_qty, 0)} for i in order.items.all()]
    return Response({**orc_logic.case_summary(order), "lines": lines})


# ------------------------------------------------------------------ reports
@api_view(["GET"])
@permission_classes([roles("ACCOUNTS")])
def report_orc(request):
    """?group=case|recipient|month|quarter|year  + ?from= ?to= ?month= ?year=  (+ ?recipient=<id>).
    Counts APPROVED ORCs by approval date. Quarter / year follow the Indian financial year (April-March)."""
    p = request.query_params
    return Response(orc_logic.orc_report(p.get("group", "case"), filters.window(p), p.get("recipient") or None))
