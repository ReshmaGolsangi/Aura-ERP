"""Serializers: convert models <-> JSON and validate input."""
from django.utils.crypto import get_random_string
from django.utils import timezone
from rest_framework import serializers
from django.db import transaction
from django.db.models import Sum
from .models import (Attendance, Branch, Customer, Department, Distributor, DistributorInvoice, DistributorInvoiceItem,
                     DistributorProduct, Employee, EmployeeDocument, LeaveApplication, LeaveType, NumberSequence,
                     OrderApproval, OrderApprovalItem, Payroll, PaymentInstallment, PerformanceReview, Product, Promotion,
                     ProformaInvoice, PurchaseOrder, PurchaseOrderItem, Quotation, QuotationItem, QuotationRevision,
                     Orc, OrcLine, OrcPayment, OrcRecipient, Receipt, ReminderLog, StockMovement, Target, TaxInvoice, TaxInvoiceItem, User)


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=True)
    manager_name = serializers.CharField(source="sales_manager.username", read_only=True, allow_null=True)
    role_label = serializers.SerializerMethodField()

    def get_role_label(self, obj):
        return "Admin" if obj.is_admin_role else obj.get_role_display()

    class Meta:
        model = User
        fields = ["id", "username", "first_name", "last_name", "email", "role",
                  "sales_manager", "manager_name", "role_label", "is_active", "password"]

    def validate(self, attrs):
        # New accounts must have a password set explicitly; edits may leave it blank.
        if self.instance is None and not attrs.get("password"):
            raise serializers.ValidationError({"password": "Set a password when creating a staff login."})
        role = attrs.get("role", getattr(self.instance, "role", "SALES"))
        manager = attrs.get("sales_manager", getattr(self.instance, "sales_manager", None))
        if role == "SALES_MANAGER" and manager is not None:
            raise serializers.ValidationError({"sales_manager": "Sales Managers cannot report to another manager."})
        if role == "SALES" and manager is not None and manager.role != "SALES_MANAGER":
            raise serializers.ValidationError({"sales_manager": "Assign this executive to a Sales Manager."})
        if role != "SALES" and manager is not None:
            raise serializers.ValidationError({"sales_manager": "Only Sales Executives can have a Sales Manager."})
        if manager and self.instance and manager.pk == self.instance.pk:
            raise serializers.ValidationError({"sales_manager": "A staff member cannot report to themselves."})
        return attrs

    def create(self, data):
        pw = data.pop("password", None)
        user = User(**data)
        user.set_password(pw or get_random_string(16))
        user.save()
        return user

    def update(self, inst, data):
        pw = data.pop("password", None)
        for k, v in data.items():
            setattr(inst, k, v)
        if pw:
            inst.set_password(pw)
        inst.save()
        return inst


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = Customer
        fields = "__all__"


class ProductSerializer(serializers.ModelSerializer):
    class Meta:
        model = Product
        fields = "__all__"


class TargetSerializer(serializers.ModelSerializer):
    staff_name = serializers.CharField(source="staff.username", read_only=True)
    class Meta:
        model = Target
        fields = "__all__"


class ItemSerializer(serializers.ModelSerializer):
    taxable = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    tax = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    class Meta:
        model = QuotationItem
        fields = ["id", "product", "description", "hsn_sac", "qty", "rate",
                  "discount_percent", "gst_percent", "taxable", "tax"]


class RevisionSerializer(serializers.ModelSerializer):
    """Used for both output (history) and input (new revision payload)."""
    items = ItemSerializer(many=True)

    class Meta:
        model = QuotationRevision
        fields = ["id", "rev_no", "subject", "terms", "notes", "subtotal", "tax_total",
                  "grand_total", "created_at", "items"]
        read_only_fields = ["rev_no", "subtotal", "tax_total", "grand_total", "created_at"]

    def validate_items(self, items):
        if not items:
            raise serializers.ValidationError("Add at least one line item.")
        return items


class QuotationSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    owner_name = serializers.CharField(source="owner.username", read_only=True)
    latest = RevisionSerializer(source="latest_revision", read_only=True)

    class Meta:
        model = Quotation
        fields = ["id", "number", "customer", "customer_name", "owner", "owner_name", "status",
                  "is_hot", "expected_close_date", "po_number", "po_date", "lost_reason", "won_at", "created_at", "latest"]
        read_only_fields = ["number", "owner", "won_at", "created_at"]

    def update(self, inst, data):
        # Stamp the win date once, when status first becomes WON.
        if data.get("status") == "WON" and not inst.won_at:
            inst.won_at = timezone.now()
        return super().update(inst, data)


D = dict(max_digits=14, decimal_places=2, read_only=True)


class ProformaSerializer(serializers.ModelSerializer):
    quotation_number = serializers.CharField(source="quotation.number", read_only=True)
    customer_name = serializers.CharField(source="quotation.customer.name", read_only=True)
    po_number = serializers.CharField(source="quotation.po_number", read_only=True)
    total = serializers.DecimalField(**D)
    paid = serializers.DecimalField(**D)
    balance = serializers.DecimalField(**D)

    class Meta:
        model = ProformaInvoice
        fields = ["id", "number", "quotation", "quotation_number", "customer_name", "po_number",
                  "issue_date", "total", "paid", "balance"]
        read_only_fields = ["number", "quotation"]


class ReceiptSerializer(serializers.ModelSerializer):
    """A receipt is recorded against a customer tax invoice (partial payments allowed) or a legacy proforma."""
    against = serializers.SerializerMethodField()
    customer_name = serializers.SerializerMethodField()

    class Meta:
        model = Receipt
        fields = ["id", "number", "proforma", "tax_invoice", "against", "customer_name", "amount", "mode", "reference",
                  "received_on", "emailed_at", "whatsapp_at"]
        read_only_fields = ["number", "emailed_at", "whatsapp_at"]

    def get_against(self, obj):
        return obj.tax_invoice.number if obj.tax_invoice_id else (obj.proforma.number if obj.proforma_id else "")

    def get_customer_name(self, obj):
        if obj.tax_invoice_id:
            return obj.tax_invoice.customer.name
        return obj.proforma.quotation.customer.name if obj.proforma_id else ""

    def validate(self, data):
        target = data.get("tax_invoice") or data.get("proforma")
        if bool(data.get("tax_invoice")) == bool(data.get("proforma")):
            raise serializers.ValidationError("Choose exactly one of tax invoice or proforma.")
        if data["amount"] <= 0:
            raise serializers.ValidationError("Amount must be positive.")
        if getattr(target, "status", "ISSUED") != "ISSUED":
            raise serializers.ValidationError("Cannot receive payment against a cancelled invoice.")
        if data["amount"] > target.balance:
            raise serializers.ValidationError(f"Amount exceeds balance due ({target.balance}).")
        return data


class DistributorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Distributor
        fields = "__all__"


class DistributorProductSerializer(serializers.ModelSerializer):
    distributor_name = serializers.CharField(source="distributor.name", read_only=True)
    product_code = serializers.CharField(source="product.code", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    product_hsn = serializers.CharField(source="product.hsn_sac", read_only=True)
    product_gst = serializers.DecimalField(source="product.gst_percent", max_digits=5, decimal_places=2, read_only=True)

    class Meta:
        model = DistributorProduct
        fields = "__all__"


class POItemSerializer(serializers.ModelSerializer):
    taxable = serializers.DecimalField(**D)
    tax = serializers.DecimalField(**D)
    received_qty = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)

    class Meta:
        model = PurchaseOrderItem
        fields = ["id", "product", "description", "hsn_sac", "qty", "rate", "gst_percent", "order_item",
                  "received_qty", "taxable", "tax"]


class PurchaseOrderSerializer(serializers.ModelSerializer):
    items = POItemSerializer(many=True, required=False)
    distributor_name = serializers.CharField(source="distributor.name", read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True, default="")
    quotation_number = serializers.CharField(source="order.quotation.number", read_only=True, default="")
    revision_no = serializers.CharField(source="order.revision.rev_no", read_only=True, default="")
    customer_po_number = serializers.CharField(source="order.customer_po_number", read_only=True, default="")
    end_user_email = serializers.CharField(source="order.quotation.customer.email", read_only=True, default="")
    subtotal = serializers.DecimalField(**D)
    tax_total = serializers.DecimalField(**D)
    grand_total = serializers.DecimalField(**D)

    class Meta:
        model = PurchaseOrder
        fields = ["id", "number", "distributor", "distributor_name", "status", "order_date", "expected_delivery",
                  "reference", "end_user", "project", "order", "order_number", "quotation_number", "revision_no",
                  "customer_po_number", "end_user_email", "notes", "terms", "items",
                  "subtotal", "tax_total", "grand_total", "created_at"]
        read_only_fields = ["number", "order"]

    def validate_status(self, value):
        # Stock-affecting statuses are set ONLY by recording a distributor invoice (keeps stock and PO in sync).
        if value in ("PARTIAL", "RECEIVED") and (not self.instance or self.instance.status != value):
            raise serializers.ValidationError("Use 'Receive distributor invoice' to mark goods as received.")
        return value

    def validate(self, data):
        if not self.instance and not data.get("items"):
            raise serializers.ValidationError("Add at least one line item.")
        dist = data.get("distributor") or (self.instance.distributor if self.instance else None)
        auto = bool(self.instance and self.instance.order_id)   # auto-filled POs may use any approved product
        for it in data.get("items", []):
            p = it.get("product")
            if p and not auto and not DistributorProduct.objects.filter(distributor=dist, product=p).exists():
                raise serializers.ValidationError(f"{p.code} is not in this distributor's product list.")
            # A PO line linked to an OAF line may never push the total placed quantity above the ordered quantity.
            oi = it.get("order_item")
            if oi is not None:
                if oi.order.status not in ("APPROVED", "PURCHASE_ORDER_RAISED"):
                    raise serializers.ValidationError("POs can be linked only to Accounts-approved orders.")
                others = PurchaseOrderItem.objects.filter(order_item=oi).exclude(po__status="CANCELLED")
                if self.instance:
                    others = others.exclude(po=self.instance)
                placed = others.aggregate(s=Sum("qty"))["s"] or 0
                if placed + it["qty"] > oi.qty:
                    raise serializers.ValidationError(
                        f"'{oi.description}': {oi.qty - placed:g} left to place (ordered {oi.qty:g}).")
        return data

    def _items(self, po, items):
        if po.distributor_invoices.exists():
            raise serializers.ValidationError("Lines cannot be changed after a distributor invoice has been received.")
        po.items.all().delete()
        for it in items:
            PurchaseOrderItem.objects.create(po=po, **it)

    def create(self, data):
        items = data.pop("items")
        with transaction.atomic():
            po = PurchaseOrder.objects.create(number=NumberSequence.next("PO", "PO"),
                                              created_by=self.context["request"].user, **data)
            self._items(po, items)
        return po

    def update(self, inst, data):
        items = data.pop("items", None)
        with transaction.atomic():
            inst = super().update(inst, data)
            if items is not None:
                self._items(inst, items)
        return inst


class EmployeeSerializer(serializers.ModelSerializer):
    """HR employee master serializer. Staff ID and timestamps are server-managed."""
    reporting_manager_name = serializers.SerializerMethodField()
    user_name = serializers.CharField(source="user.username", read_only=True, allow_null=True)
    display_name = serializers.SerializerMethodField()

    def get_display_name(self, obj):
        return f"{obj.staff_id} - {obj.first_name} {obj.last_name}".strip()

    def get_reporting_manager_name(self, obj):
        if not obj.reporting_manager_id:
            return None
        return f"{obj.reporting_manager.staff_id} - {obj.reporting_manager.first_name} {obj.reporting_manager.last_name}".strip()



    class Meta:
        model = Employee
        fields = "__all__"
        read_only_fields = ["staff_id", "created_at", "updated_at", "reporting_manager_name", "user_name", "display_name"]





# ======================= Order approval / purchase / invoicing =======================
class OrderItemSerializer(serializers.ModelSerializer):
    taxable = serializers.DecimalField(**D)
    tax = serializers.DecimalField(**D)
    distributor_name = serializers.CharField(source="distributor.name", read_only=True, default="")
    received_qty = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    invoiced_qty = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    invoiceable_qty = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    po_qty = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    po_pending_qty = serializers.DecimalField(max_digits=12, decimal_places=2, read_only=True)
    product_code = serializers.CharField(source="product.code", read_only=True, default="")
    is_stock_item = serializers.BooleanField(read_only=True)

    class Meta:
        model = OrderApprovalItem
        fields = ["id", "product", "product_code", "description", "hsn_sac", "qty", "rate", "discount_percent",
                  "gst_percent", "distributor", "distributor_name", "cost_rate", "taxable", "tax", "is_stock_item",
                  "received_qty", "invoiced_qty", "invoiceable_qty", "po_qty", "po_pending_qty"]


class OrderApprovalSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    customer_name = serializers.CharField(source="quotation.customer.name", read_only=True)
    quotation_number = serializers.CharField(source="quotation.number", read_only=True)
    revision_no = serializers.CharField(source="revision.rev_no", read_only=True)
    owner_name = serializers.CharField(source="quotation.owner.username", read_only=True)
    prepared_by_name = serializers.CharField(source="prepared_by.username", read_only=True)
    purchase_checked_by_name = serializers.CharField(source="purchase_checked_by.username", read_only=True, default="")
    accounts_approved_by_name = serializers.CharField(source="accounts_approved_by.username", read_only=True, default="")
    stopped_by_name = serializers.CharField(source="stopped_by.username", read_only=True, default="")
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    orc_approved_by_name = serializers.CharField(source="orc_approved_by.username", read_only=True, allow_null=True)
    subtotal = serializers.DecimalField(**D)
    tax_total = serializers.DecimalField(**D)
    grand_total = serializers.DecimalField(**D)
    purchase_orders = serializers.SerializerMethodField()
    po_pending = serializers.SerializerMethodField()
    invoice_state = serializers.SerializerMethodField()
    last_invoice_date = serializers.SerializerMethodField()

    class Meta:
        model = OrderApproval
        fields = ["id", "number", "quotation", "quotation_number", "revision_no", "customer_name", "owner_name", "project",
                  "customer_po_number", "customer_po_date", "credit_days", "payment_terms", "orc_applicable", "orc_declaration", "orc_approved_by", "orc_approved_by_name", "orc_approved_at", "orc_approval_remarks", "status", "status_label",
                  "prepared_by_name", "purchase_checked_by_name", "purchase_checked_at", "purchase_remarks",
                  "accounts_approved_by_name", "accounts_approved_at", "accounts_remarks", "accounts_hold_until", "accounts_hold_reason", "status_before_hold", "rejection_reason",
                  "stopped_by_name", "stop_reason", "subtotal", "tax_total", "grand_total", "items",
                  "purchase_orders", "po_pending", "invoice_state", "last_invoice_date", "created_at"]
        read_only_fields = ["orc_approved_by", "orc_approved_at", "orc_approval_remarks"]

    def get_po_pending(self, obj):
        """True while any stock line still has quantity that is not on a distributor PO."""
        return any(i.po_pending_qty > 0 for i in obj.items.all())

    # invoice_state / last_invoice_date cost extra queries, so they are only computed on the Accounts queue screens
    def get_invoice_state(self, obj):
        if not self.context.get("with_invoice_state"):
            return None
        from .workflow import invoice_state
        return invoice_state(obj)

    def get_last_invoice_date(self, obj):
        if not self.context.get("with_invoice_state"):
            return None
        from .workflow import last_invoice_date
        return last_invoice_date(obj)

    def get_purchase_orders(self, obj):
        return [{"id": p.id, "number": p.number, "distributor": p.distributor.name, "status": p.status,
                 "invoices": [{"invoice_no": i.invoice_no, "invoice_date": i.invoice_date}
                              for i in p.distributor_invoices.all()]}
                for p in obj.purchase_orders.select_related("distributor")]


class DistributorInvoiceItemSerializer(serializers.ModelSerializer):
    description = serializers.CharField(source="po_item.description", read_only=True)
    taxable = serializers.DecimalField(**D)
    tax = serializers.DecimalField(**D)

    class Meta:
        model = DistributorInvoiceItem
        fields = ["id", "po_item", "description", "qty", "rate", "gst_percent", "taxable", "tax"]


class DistributorInvoiceSerializer(serializers.ModelSerializer):
    items = DistributorInvoiceItemSerializer(many=True, read_only=True)
    po_number = serializers.CharField(source="po.number", read_only=True)
    order_number = serializers.CharField(source="po.order.number", read_only=True, default="")
    distributor_name = serializers.CharField(source="po.distributor.name", read_only=True)
    subtotal = serializers.DecimalField(**D)
    tax_total = serializers.DecimalField(**D)
    grand_total = serializers.DecimalField(**D)

    class Meta:
        model = DistributorInvoice
        fields = ["id", "po", "po_number", "order_number", "distributor_name", "invoice_no", "invoice_date", "received_on", "notes",
                  "subtotal", "tax_total", "grand_total", "items", "created_at"]


class InstallmentSerializer(serializers.ModelSerializer):
    paid = serializers.SerializerMethodField()
    outstanding = serializers.SerializerMethodField()

    class Meta:
        model = PaymentInstallment
        fields = ["id", "seq", "label", "due_date", "amount", "paid", "outstanding"]

    def _calc(self, obj):
        # allocation is computed once per invoice and cached on the serializer context
        cache = self.context.setdefault("_alloc", {})
        if obj.invoice_id not in cache:
            cache[obj.invoice_id] = {i.pk: (p, o) for i, p, o in obj.invoice.installment_status()}
        return cache[obj.invoice_id][obj.pk]

    def get_paid(self, obj):
        return self._calc(obj)[0]

    def get_outstanding(self, obj):
        return self._calc(obj)[1]


class TaxItemSerializer(serializers.ModelSerializer):
    taxable = serializers.DecimalField(**D)
    tax = serializers.DecimalField(**D)

    class Meta:
        model = TaxInvoiceItem
        fields = ["id", "order_item", "description", "hsn_sac", "qty", "rate", "discount_percent", "gst_percent",
                  "taxable", "tax"]


class TaxInvoiceSerializer(serializers.ModelSerializer):
    items = TaxItemSerializer(many=True, read_only=True)
    installments = InstallmentSerializer(many=True, read_only=True)
    customer_name = serializers.CharField(source="customer.name", read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    customer_po_number = serializers.CharField(source="order.customer_po_number", read_only=True)
    subtotal = serializers.DecimalField(**D)
    tax_total = serializers.DecimalField(**D)
    grand_total = serializers.DecimalField(**D)
    paid = serializers.DecimalField(**D)
    balance = serializers.DecimalField(**D)

    class Meta:
        model = TaxInvoice
        fields = ["id", "number", "order", "order_number", "customer", "customer_name", "customer_po_number", "project",
                  "invoice_date", "credit_days", "due_date", "terms", "status", "cancel_reason", "subtotal",
                  "tax_total", "grand_total", "paid", "balance", "items", "installments", "emailed_at", "whatsapp_at"]


class StockMovementSerializer(serializers.ModelSerializer):
    product_code = serializers.CharField(source="product.code", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    kind_label = serializers.CharField(source="get_kind_display", read_only=True)

    class Meta:
        model = StockMovement
        fields = ["id", "product", "product_code", "product_name", "qty", "kind", "kind_label", "reference", "moved_at"]


class ReminderLogSerializer(serializers.ModelSerializer):
    invoice_number = serializers.CharField(source="installment.invoice.number", read_only=True)
    customer_name = serializers.CharField(source="installment.invoice.customer.name", read_only=True)
    due_date = serializers.DateField(source="installment.due_date", read_only=True)

    class Meta:
        model = ReminderLog
        fields = ["id", "invoice_number", "customer_name", "due_date", "slot", "channel", "status", "detail", "sent_at"]


# ======================= HR =======================
class BranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = "__all__"


class DepartmentSerializer(serializers.ModelSerializer):
    branch_name = serializers.CharField(source="branch.name", read_only=True, default="")

    class Meta:
        model = Department
        fields = "__all__"


class _EmpNamed(serializers.ModelSerializer):
    employee_name = serializers.SerializerMethodField()

    def get_employee_name(self, obj):
        e = obj.employee
        return f"{e.staff_id} - {e.first_name} {e.last_name}".strip()


class AttendanceSerializer(_EmpNamed):
    class Meta:
        model = Attendance
        fields = "__all__"


class LeaveTypeSerializer(serializers.ModelSerializer):
    class Meta:
        model = LeaveType
        fields = "__all__"


class LeaveApplicationSerializer(_EmpNamed):
    leave_type_name = serializers.CharField(source="leave_type.name", read_only=True)
    days = serializers.IntegerField(read_only=True)

    class Meta:
        model = LeaveApplication
        fields = "__all__"
        read_only_fields = ["status", "decided_by", "decided_at"]

    def validate(self, data):
        if data["to_date"] < data["from_date"]:
            raise serializers.ValidationError("'To date' cannot be before 'From date'.")
        return data


class PayrollSerializer(_EmpNamed):
    class Meta:
        model = Payroll
        fields = "__all__"
        read_only_fields = ["net_pay", "paid_on"]

    def _net(self, d, inst=None):
        g = lambda k: d.get(k, getattr(inst, k, 0)) or 0
        return g("basic") + g("allowances") - g("deductions")

    def create(self, data):
        data["net_pay"] = self._net(data)
        return super().create(data)

    def update(self, inst, data):
        data["net_pay"] = self._net(data, inst)
        return super().update(inst, data)


class PromotionSerializer(_EmpNamed):
    class Meta:
        model = Promotion
        fields = "__all__"


class PerformanceReviewSerializer(_EmpNamed):
    class Meta:
        model = PerformanceReview
        fields = "__all__"

    def validate_rating(self, v):
        if not 1 <= v <= 5:
            raise serializers.ValidationError("Rating must be between 1 and 5.")
        return v


class EmployeeDocumentSerializer(_EmpNamed):
    class Meta:
        model = EmployeeDocument
        fields = "__all__"



# ------------------------------------------------------------------ ORC module
class OrcRecipientSerializer(serializers.ModelSerializer):
    """ORC master. PAN is compulsory, upper-cased and unique."""

    class Meta:
        model = OrcRecipient
        fields = ["id", "name", "pan", "phone", "email", "address", "bank_name", "bank_account", "bank_ifsc",
                  "is_active", "created_at"]
        read_only_fields = ["created_at"]

    def to_internal_value(self, data):
        # upper-case BEFORE validation so the unique check and the PAN pattern see the final value
        data = data.copy() if hasattr(data, "copy") else dict(data)
        if data.get("pan"):
            data["pan"] = str(data["pan"]).strip().upper()
        return super().to_internal_value(data)


class OrcLineSerializer(serializers.ModelSerializer):
    description = serializers.CharField(source="order_item.description", read_only=True)
    bl_value = serializers.DecimalField(**D)
    amount = serializers.DecimalField(**D)

    class Meta:
        model = OrcLine
        fields = ["id", "order_item", "description", "qty", "bl_rate", "bl_value", "orc_percent", "amount"]


class OrcPaymentSerializer(serializers.ModelSerializer):
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)

    class Meta:
        model = OrcPayment
        fields = ["id", "amount", "paid_on", "mode", "reference", "remarks", "created_by_name", "created_at"]


class OrcSerializer(serializers.ModelSerializer):
    lines = OrcLineSerializer(many=True, read_only=True)
    payments = OrcPaymentSerializer(many=True, read_only=True)
    recipient_name = serializers.CharField(source="recipient.name", read_only=True)
    recipient_pan = serializers.CharField(source="recipient.pan", read_only=True)
    order_number = serializers.CharField(source="order.number", read_only=True)
    customer_name = serializers.CharField(source="order.quotation.customer.name", read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    created_by_name = serializers.CharField(source="created_by.username", read_only=True)
    approved_by_name = serializers.CharField(source="approved_by.username", read_only=True, default="")
    paid = serializers.DecimalField(**D)
    balance = serializers.DecimalField(**D)

    class Meta:
        model = Orc
        fields = ["id", "number", "order", "order_number", "customer_name", "recipient", "recipient_name",
                  "recipient_pan", "status", "status_label", "remarks", "lines", "gross_amount", "tds_percent",
                  "tds_amount", "net_payable", "paid", "balance", "payments", "created_by_name", "created_at",
                  "submitted_at", "approved_by_name", "approved_at", "rejection_reason"]
