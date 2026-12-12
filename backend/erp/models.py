"""Data models: users, masters, auto-numbering, quotations (with revisions), targets."""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.db import models, transaction
from django.db.models import Sum

TWO = Decimal("0.01")


def money(v):
    """Round to 2 decimals (paise)."""
    return Decimal(v).quantize(TWO, rounding=ROUND_HALF_UP)


def fiscal_year(on=None):
    """Indian FY (Apr-Mar) label, e.g. '2026-27'."""
    on = on or date.today()
    start = on.year if on.month >= 4 else on.year - 1
    return f"{start}-{str(start + 1)[-2:]}"


class User(AbstractUser):
    """Login account; Sales Managers own a direct Sales Executive team."""
    ROLES = [("ADMIN", "Admin"), ("SALES_MANAGER", "Sales Manager"), ("SALES", "Sales Executive"),
             ("PURCHASE_MANAGER", "Purchase Manager"), ("ACCOUNTS", "Accounts"), ("HR", "HR")]
    role = models.CharField(max_length=20, choices=ROLES, default="SALES")
    sales_manager = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.SET_NULL,
        related_name="sales_executives",
        limit_choices_to={"role": "SALES_MANAGER"},
        help_text="Assign only for Sales Executives. Sales Managers have no manager."
    )

    @property
    def is_admin_role(self):
        return self.role == "ADMIN" or self.is_superuser


class NumberSequence(models.Model):
    """One running counter per (document type, financial year). Resets each April."""
    key = models.CharField(max_length=20)
    fy = models.CharField(max_length=10)
    last = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = ("key", "fy")

    @classmethod
    def next(cls, key, prefix, on=None):
        """Return next number like AUR/QT/2026-27/0001. Row-locked => no duplicates."""
        fy = fiscal_year(on)
        with transaction.atomic():
            seq, _ = cls.objects.select_for_update().get_or_create(key=key, fy=fy)
            seq.last += 1
            seq.save()
        return f"{settings.COMPANY_PREFIX}/{prefix}/{fy}/{seq.last:04d}"


class Customer(models.Model):
    TITLES = [("", "Mr./Ms."), ("Mr.", "Mr."), ("Ms.", "Ms."), ("Mrs.", "Mrs."), ("Dr.", "Dr.")]
    title = models.CharField("Salutation title", max_length=5, choices=TITLES, blank=True, default="",
                             help_text="Printed in 'Kind attention: <title> <contact person>' on documents.")
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    address = models.TextField(blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    code = models.CharField(max_length=40, unique=True)
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    hsn_sac = models.CharField("HSN/SAC", max_length=12, blank=True)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return f"{self.code} - {self.name}"


class Quotation(models.Model):
    """Header. Number never changes; each edit adds a QuotationRevision."""
    STATUS = [("DRAFT", "Draft"), ("SENT", "Sent"), ("NEGOTIATION", "Negotiation"),
              ("WON", "Won (PO received)"), ("LOST", "Lost")]
    number = models.CharField(max_length=40, unique=True, editable=False)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="quotations")
    status = models.CharField(max_length=12, choices=STATUS, default="DRAFT")
    is_hot = models.BooleanField(default=False)
    expected_close_date = models.DateField(null=True, blank=True)
    won_at = models.DateTimeField(null=True, blank=True)
    lost_reason = models.CharField(max_length=200, blank=True)
    po_number = models.CharField("Customer PO no.", max_length=60, blank=True)
    po_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def latest_revision(self):
        return self.revisions.order_by("-rev_no").first()

    def __str__(self):
        return self.number


class QuotationRevision(models.Model):
    """Full snapshot of a quotation. Only the highest rev_no counts in the funnel."""
    quotation = models.ForeignKey(Quotation, on_delete=models.CASCADE, related_name="revisions")
    rev_no = models.PositiveIntegerField()
    subject = models.CharField(max_length=200, blank=True)
    terms = models.TextField(blank=True, default="Payment: 100% advance. Prices are exclusive of GST unless stated.")
    notes = models.TextField(blank=True)
    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)   # before GST
    tax_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("quotation", "rev_no")
        ordering = ["-rev_no"]

    def recompute(self):
        """Recalculate totals from line items."""
        items = list(self.items.all())
        self.subtotal = sum((i.taxable for i in items), Decimal("0"))
        self.tax_total = sum((i.tax for i in items), Decimal("0"))
        self.grand_total = self.subtotal + self.tax_total
        self.save(update_fields=["subtotal", "tax_total", "grand_total"])


class QuotationItem(models.Model):
    revision = models.ForeignKey(QuotationRevision, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True, blank=True)
    description = models.CharField(max_length=300)
    hsn_sac = models.CharField(max_length=12, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)

    @property
    def taxable(self):
        return money(self.qty * self.rate * (1 - self.discount_percent / 100))

    @property
    def tax(self):
        return money(self.taxable * self.gst_percent / 100)


class Target(models.Model):
    """Annual sales target (ex-GST) per staff member per financial year."""
    staff = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    fy = models.CharField(max_length=10, default=fiscal_year)
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        unique_together = ("staff", "fy")


# ======================= Phase 2: Proforma + Receipts =======================
class ProformaInvoice(models.Model):
    """Created from a WON quotation. Freezes the revision that was current at PO time."""
    number = models.CharField(max_length=40, unique=True, editable=False)
    quotation = models.ForeignKey(Quotation, on_delete=models.PROTECT, related_name="proformas")
    revision = models.ForeignKey(QuotationRevision, on_delete=models.PROTECT)
    issue_date = models.DateField(default=date.today)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def total(self):
        return self.revision.grand_total

    @property
    def paid(self):
        return self.receipts.aggregate(s=Sum("amount"))["s"] or Decimal("0")

    @property
    def balance(self):
        return self.total - self.paid


class Receipt(models.Model):
    MODES = [("NEFT/RTGS", "NEFT/RTGS"), ("UPI", "UPI"), ("CHEQUE", "Cheque"), ("CASH", "Cash"), ("CARD", "Card")]
    number = models.CharField(max_length=40, unique=True, editable=False)
    # A receipt is recorded against EITHER a proforma (legacy flow, retained) OR a customer tax invoice.
    proforma = models.ForeignKey(ProformaInvoice, null=True, blank=True, on_delete=models.PROTECT, related_name="receipts")
    tax_invoice = models.ForeignKey("TaxInvoice", null=True, blank=True, on_delete=models.PROTECT, related_name="receipts")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    mode = models.CharField(max_length=12, choices=MODES, default="NEFT/RTGS")
    reference = models.CharField("UTR / Cheque no.", max_length=80, blank=True)
    received_on = models.DateField(default=date.today)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    whatsapp_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


# ======================= Phase 3: Distributors + Purchase Orders =======================
class Distributor(models.Model):
    TITLES = [("", "Mr./Ms."), ("Mr.", "Mr."), ("Ms.", "Ms."), ("Mrs.", "Mrs."), ("Dr.", "Dr.")]
    title = models.CharField("Salutation title", max_length=5, choices=TITLES, blank=True, default="",
                             help_text="Printed in 'Kind attention: <title> <contact person>' on documents.")
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    gstin = models.CharField("GSTIN", max_length=15, blank=True)
    address = models.TextField(blank=True)
    state = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class DistributorProduct(models.Model):
    """Which products a distributor supplies, and our buying (cost) price."""
    distributor = models.ForeignKey(Distributor, on_delete=models.CASCADE, related_name="products")
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        unique_together = ("distributor", "product")


class PurchaseOrder(models.Model):
    STATUS = [("DRAFT", "Draft"), ("SENT", "Sent"), ("CONFIRMED", "Confirmed"),
              ("PARTIAL", "Partially Received"), ("RECEIVED", "Received"), ("CANCELLED", "Cancelled")]
    number = models.CharField(max_length=40, unique=True, editable=False)
    distributor = models.ForeignKey(Distributor, on_delete=models.PROTECT)
    status = models.CharField(max_length=10, choices=STATUS, default="DRAFT")
    # Link back to the approved Order Approval Form this PO was auto-generated from (blank for manual POs).
    order = models.ForeignKey("OrderApproval", null=True, blank=True, on_delete=models.PROTECT, related_name="purchase_orders")
    end_user = models.CharField("End-user company", max_length=200, blank=True)
    project = models.CharField("Project / subject", max_length=200, blank=True)
    order_date = models.DateField(default=date.today)
    expected_delivery = models.DateField(null=True, blank=True)
    reference = models.CharField("Customer / quotation ref", max_length=100, blank=True)
    notes = models.TextField(blank=True)
    terms = models.TextField(blank=True, default="Payment as per agreed terms. Delivery to registered address.")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def subtotal(self):
        return sum((i.taxable for i in self.items.all()), Decimal("0"))

    @property
    def tax_total(self):
        return sum((i.tax for i in self.items.all()), Decimal("0"))

    @property
    def grand_total(self):
        return self.subtotal + self.tax_total


class PurchaseOrderItem(models.Model):
    po = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True, blank=True)
    description = models.CharField(max_length=300)
    hsn_sac = models.CharField(max_length=12, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    order_item = models.ForeignKey("OrderApprovalItem", null=True, blank=True, on_delete=models.PROTECT, related_name="po_items")

    @property
    def received_qty(self):
        return self.invoice_items.aggregate(s=Sum("qty"))["s"] or Decimal("0")

    @property
    def taxable(self):
        return money(self.qty * self.rate)

    @property
    def tax(self):
        return money(self.taxable * self.gst_percent / 100)

# ======================= HR foundation =======================
class Employee(models.Model):
    """HR employee record, independent from login accounts so non-login staff are supported."""
    STATUS = [("ACTIVE", "Active"), ("NOTICE", "Notice Period"), ("RELIEVED", "Relieved"), ("INACTIVE", "Inactive")]
    staff_id = models.CharField(max_length=20, unique=True, editable=False, db_index=True)
    user = models.OneToOneField(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                               related_name="employee_profile")
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100, blank=True)
    email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    branch = models.CharField(max_length=100, blank=True)
    department = models.CharField(max_length=100, blank=True, db_index=True)
    designation = models.CharField(max_length=100, blank=True)
    reporting_manager = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="direct_reports")
    joining_date = models.DateField(null=True, blank=True)
    salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    target_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=12, choices=STATUS, default="ACTIVE", db_index=True)
    resignation_date = models.DateField(null=True, blank=True)
    notice_period_days = models.PositiveIntegerField(null=True, blank=True)
    relieving_date = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["staff_id"]


    def save(self, *args, **kwargs):
        # Allocate IDs in a transaction and use a database sequence row to avoid duplicate IDs.
        if not self.staff_id:
            with transaction.atomic():
                seq, _ = NumberSequence.objects.select_for_update().get_or_create(key="HRSTAFF", fy="ALL")
                seq.last += 1
                seq.save(update_fields=["last"])
                self.staff_id = f"SW-HR-{seq.last:05d}"
                super().save(*args, **kwargs)
        else:
            super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.staff_id} - {self.first_name} {self.last_name}".strip()


# =============================================================================
# SALES -> PURCHASE VERIFICATION -> ACCOUNTS APPROVAL -> DISTRIBUTOR POs -> STOCK -> INVOICE -> CASH -> ORC
#   Quotation (WON) -> Sales Order Approval Form (OAF)
#   -> Purchase VERIFIES (distributor + cost per line; no PO yet)
#   -> Accounts approve / hold / reject
#   -> Purchase raises one or MORE distributor POs (any lines, any quantities, repeatable)
#   -> Distributor invoice received (stock IN) -> Accounts customer tax invoice (stock OUT)
#   -> Receipts / partial payments -> reminders -> reports
#   -> ORC (commission) raised against selected lines/qty, approved by Super Admin only, paid by Accounts
#   -> The CASE (= the OAF) stays OPEN (red while ORC is unpaid) until goods invoiced, customer paid and ORC paid.
# =============================================================================
class OrderApproval(models.Model):
    """Order Approval Form (OAF) = the business "case".
    Flow: Sales submits -> Purchase verification (compulsory) -> Accounts approval -> Purchase raises POs.
    Super Admin may STOP at any time."""
    STATUS = [("DRAFT", "Draft (Sales)"),
              ("PENDING_ORC_PURCHASE", "Awaiting Purchase ORC Preparation"),
              ("PENDING_ORC_APPROVAL", "Awaiting Super Admin ORC Approval"),
              ("PENDING_PURCHASE", "Awaiting Purchase Verification"),
              ("PENDING_ACCOUNTS", "Awaiting Accounts Approval"),
              ("ON_HOLD", "On Hold by Accounts"),
              ("APPROVED", "Approved - Distributor POs to be raised"),
              ("PURCHASE_ORDER_RAISED", "Distributor PO(s) Raised"),
              ("REJECTED", "Rejected"), ("STOPPED", "Stopped by Super Admin")]
    number = models.CharField(max_length=40, unique=True, editable=False)
    quotation = models.ForeignKey(Quotation, on_delete=models.PROTECT, related_name="orders")
    revision = models.ForeignKey(QuotationRevision, on_delete=models.PROTECT)
    project = models.CharField("Project / subject", max_length=200, blank=True)
    customer_po_number = models.CharField(max_length=60)
    customer_po_date = models.DateField(null=True, blank=True)
    credit_days = models.PositiveIntegerField(default=0, help_text="0 = payment due on invoice date.")
    payment_terms = models.TextField(blank=True)
    # Sales declares whether this OAF has an ORC arrangement.
    orc_applicable = models.BooleanField("ORC Applicable", default=False)
    # Sales declaration captured against this OAF; structured JSON keeps the existing ORC approval/payment module intact.
    orc_declaration = models.JSONField(default=dict, blank=True)
    orc_approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders_orc_approved")
    orc_approved_at = models.DateTimeField(null=True, blank=True)
    orc_approval_remarks = models.TextField(blank=True)
    status = models.CharField(max_length=24, choices=STATUS, default="DRAFT", db_index=True)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders_prepared")
    purchase_checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders_purchase_checked")
    purchase_checked_at = models.DateTimeField(null=True, blank=True)
    purchase_remarks = models.TextField(blank=True)
    accounts_approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders_accounts_approved")
    accounts_approved_at = models.DateTimeField(null=True, blank=True)
    accounts_remarks = models.TextField(blank=True)
    # Accounts can temporarily hold an order; it automatically returns to Accounts review
    # after the specified date when the department's order list is accessed.
    accounts_hold_until = models.DateField(null=True, blank=True)
    accounts_hold_reason = models.TextField(blank=True)
    status_before_hold = models.CharField(max_length=20, blank=True)
    rejection_reason = models.TextField(blank=True)
    rejected_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders_rejected")
    stopped_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orders_stopped")
    stop_reason = models.TextField(blank=True)
    status_before_stop = models.CharField(max_length=24, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def customer(self):
        return self.quotation.customer

    @property
    def subtotal(self):
        return sum((i.taxable for i in self.items.all()), Decimal("0"))

    @property
    def tax_total(self):
        return sum((i.tax for i in self.items.all()), Decimal("0"))

    @property
    def grand_total(self):
        return self.subtotal + self.tax_total

    def __str__(self):
        return self.number


class OrderApprovalItem(models.Model):
    """One line of the OAF. Sales fills sell data (copied from the quotation);
    the Purchase Manager adds the supplying distributor and buying (cost) rate."""
    order = models.ForeignKey(OrderApproval, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True, blank=True)
    description = models.CharField(max_length=300)
    hsn_sac = models.CharField(max_length=12, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=2, default=1)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    distributor = models.ForeignKey(Distributor, null=True, blank=True, on_delete=models.PROTECT)
    cost_rate = models.DecimalField("Cost rate (ex-GST)", max_digits=12, decimal_places=2, default=0)

    @property
    def taxable(self):
        return money(self.qty * self.rate * (1 - self.discount_percent / 100))

    @property
    def tax(self):
        return money(self.taxable * self.gst_percent / 100)

    @property
    def is_stock_item(self):
        """Only catalogue products move stock; free-text lines are treated as services."""
        return self.product_id is not None

    @property
    def received_qty(self):
        """Qty received from distributors against this line (distributor invoices)."""
        return DistributorInvoiceItem.objects.filter(po_item__order_item=self).aggregate(s=Sum("qty"))["s"] or Decimal("0")

    @property
    def invoiced_qty(self):
        return TaxInvoiceItem.objects.filter(order_item=self, invoice__status="ISSUED").aggregate(s=Sum("qty"))["s"] or Decimal("0")

    @property
    def invoiceable_qty(self):
        """Qty Accounts may invoice now: stock lines need goods received first; service lines need no receipt."""
        base = self.received_qty if self.is_stock_item else self.qty
        return max(min(base, self.qty) - self.invoiced_qty, Decimal("0"))

    @property
    def po_qty(self):
        """Qty already placed on distributor POs (cancelled POs do not count). Several POs may share one line."""
        return (PurchaseOrderItem.objects.filter(order_item=self).exclude(po__status="CANCELLED")
                .aggregate(s=Sum("qty"))["s"] or Decimal("0"))

    @property
    def po_pending_qty(self):
        """Stock qty still to be placed on a distributor PO. Service/custom lines never need a PO."""
        if not self.is_stock_item:
            return Decimal("0")
        return max(self.qty - self.po_qty, Decimal("0"))

    @property
    def net_rate(self):
        """Selling rate after discount, ex-GST."""
        return money(self.rate * (1 - self.discount_percent / 100))

    @property
    def bl_rate(self):
        """AURA BL (bottom line) per unit = net selling rate - actual purchase cost rate, both ex-GST.
        Never negative: a loss-making line earns no ORC. This is the ONE place the ORC base is defined."""
        return max(self.net_rate - self.actual_cost_rate, Decimal("0"))

    @property
    def orc_qty(self):
        """Qty of this line already covered by a live (not rejected / cancelled) ORC."""
        return (OrcLine.objects.filter(order_item=self, orc__status__in=Orc.LIVE)
                .aggregate(s=Sum("qty"))["s"] or Decimal("0"))

    @property
    def actual_cost_rate(self):
        """Weighted average distributor-invoice rate for this line; falls back to the planned cost rate."""
        rows = list(DistributorInvoiceItem.objects.filter(po_item__order_item=self))
        qty = sum((r.qty for r in rows), Decimal("0"))
        if qty > 0:
            return money(sum((r.qty * r.rate for r in rows), Decimal("0")) / qty)
        return self.cost_rate


class DistributorInvoice(models.Model):
    """Invoice received from a distributor against our PO. Saving it INCREASES stock."""
    po = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="distributor_invoices")
    invoice_no = models.CharField("Distributor invoice no.", max_length=60)
    invoice_date = models.DateField(default=date.today)
    received_on = models.DateField(default=date.today)
    notes = models.TextField(blank=True)
    received_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = ("po", "invoice_no")

    @property
    def subtotal(self):
        return sum((i.taxable for i in self.items.all()), Decimal("0"))

    @property
    def tax_total(self):
        return sum((i.tax for i in self.items.all()), Decimal("0"))

    @property
    def grand_total(self):
        return self.subtotal + self.tax_total


class DistributorInvoiceItem(models.Model):
    invoice = models.ForeignKey(DistributorInvoice, on_delete=models.CASCADE, related_name="items")
    po_item = models.ForeignKey(PurchaseOrderItem, on_delete=models.PROTECT, related_name="invoice_items")
    qty = models.DecimalField(max_digits=10, decimal_places=2)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)

    @property
    def taxable(self):
        return money(self.qty * self.rate)

    @property
    def tax(self):
        return money(self.taxable * self.gst_percent / 100)


class StockMovement(models.Model):
    """Append-only stock ledger. Stock on hand = SUM(qty) per product. IN = +, OUT = -."""
    KINDS = [("IN", "Distributor invoice received"), ("OUT", "Customer tax invoice"),
             ("REV", "Reversal (invoice cancelled)"), ("ADJ", "Manual adjustment")]
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_moves")
    qty = models.DecimalField(max_digits=12, decimal_places=2)   # signed
    kind = models.CharField(max_length=4, choices=KINDS)
    reference = models.CharField(max_length=120, blank=True)
    moved_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL)

    class Meta:
        ordering = ["-moved_at", "-id"]


def stock_on_hand(product):
    return StockMovement.objects.filter(product=product).aggregate(s=Sum("qty"))["s"] or Decimal("0")


class TaxInvoice(models.Model):
    """Customer Tax Invoice generated by Accounts from an APPROVED order. Saving it DEDUCTS stock."""
    STATUS = [("ISSUED", "Issued"), ("CANCELLED", "Cancelled")]
    number = models.CharField(max_length=40, unique=True, editable=False)
    order = models.ForeignKey(OrderApproval, on_delete=models.PROTECT, related_name="tax_invoices")
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT)
    project = models.CharField(max_length=200, blank=True)
    invoice_date = models.DateField(default=date.today)
    credit_days = models.PositiveIntegerField(default=0)
    due_date = models.DateField()
    terms = models.TextField(blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="ISSUED", db_index=True)
    cancel_reason = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    emailed_at = models.DateTimeField(null=True, blank=True)
    whatsapp_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def subtotal(self):
        return sum((i.taxable for i in self.items.all()), Decimal("0"))

    @property
    def tax_total(self):
        return sum((i.tax for i in self.items.all()), Decimal("0"))

    @property
    def grand_total(self):
        return self.subtotal + self.tax_total

    @property
    def paid(self):
        return self.receipts.aggregate(s=Sum("amount"))["s"] or Decimal("0")

    @property
    def balance(self):
        return self.grand_total - self.paid

    @property
    def cost_total(self):
        return sum((i.cost_taxable for i in self.items.all()), Decimal("0"))

    def installment_status(self):
        """Allocate payments to installments oldest-first. Returns [(installment, paid_part, outstanding)]."""
        remaining = self.paid
        out = []
        for inst in self.installments.order_by("due_date", "seq"):
            part = min(remaining, inst.amount)
            remaining -= part
            out.append((inst, part, inst.amount - part))
        return out


class TaxInvoiceItem(models.Model):
    invoice = models.ForeignKey(TaxInvoice, on_delete=models.CASCADE, related_name="items")
    order_item = models.ForeignKey(OrderApprovalItem, null=True, on_delete=models.SET_NULL, related_name="invoice_lines")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, null=True, blank=True)
    description = models.CharField(max_length=300)
    hsn_sac = models.CharField(max_length=12, blank=True)
    qty = models.DecimalField(max_digits=10, decimal_places=2)
    rate = models.DecimalField(max_digits=12, decimal_places=2)
    discount_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gst_percent = models.DecimalField(max_digits=5, decimal_places=2, default=18)
    cost_rate = models.DecimalField("Purchase cost rate snapshot", max_digits=12, decimal_places=2, default=0)

    @property
    def taxable(self):
        return money(self.qty * self.rate * (1 - self.discount_percent / 100))

    @property
    def tax(self):
        return money(self.taxable * self.gst_percent / 100)

    @property
    def cost_taxable(self):
        return money(self.qty * self.cost_rate)


class PaymentInstallment(models.Model):
    """Credit-terms / instalment schedule of a tax invoice. Drives the reminders."""
    invoice = models.ForeignKey(TaxInvoice, on_delete=models.CASCADE, related_name="installments")
    seq = models.PositiveIntegerField(default=1)
    label = models.CharField(max_length=60, blank=True)
    due_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["due_date", "seq"]


class ReminderLog(models.Model):
    """One row per reminder attempt. (installment, slot, channel) is de-duplicated so reruns never double-send."""
    STATUS = [("SENT", "Sent"), ("SKIPPED", "Skipped / not configured"), ("FAILED", "Failed")]
    installment = models.ForeignKey(PaymentInstallment, on_delete=models.CASCADE, related_name="reminders")
    slot = models.CharField(max_length=40)          # PRE5..PRE2, DUE, OVD-<date>-AM/PM
    channel = models.CharField(max_length=10)       # EMAIL / WHATSAPP
    status = models.CharField(max_length=8, choices=STATUS)
    detail = models.CharField(max_length=300, blank=True)
    sent_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sent_at"]


# =============================================================================
# ORC (commission) MODULE
#   OrcRecipient (master, PAN compulsory) -> Orc (header) -> OrcLine (selected OAF lines + qty, % of AURA BL)
#   Super Admin approves (TDS frozen at approval) -> Accounts records OrcPayment rows against the NET payable.
# =============================================================================
import re as _re

_PAN_RE = _re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")


def validate_pan(value):
    from django.core.exceptions import ValidationError as DjangoValidationError
    if not _PAN_RE.match((value or "").strip().upper()):
        raise DjangoValidationError("Enter a valid 10-character PAN, e.g. ABCDE1234F.")


class OrcRecipient(models.Model):
    """ORC master: everyone who may receive an ORC. PAN is compulsory (needed for TDS filing)."""
    name = models.CharField(max_length=200)
    pan = models.CharField("PAN", max_length=10, unique=True, validators=[validate_pan])
    phone = models.CharField(max_length=30, blank=True)
    email = models.EmailField(blank=True)
    address = models.TextField(blank=True)
    bank_name = models.CharField(max_length=100, blank=True)
    bank_account = models.CharField("Bank account no.", max_length=40, blank=True)
    bank_ifsc = models.CharField("IFSC", max_length=15, blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def save(self, *args, **kwargs):
        self.pan = (self.pan or "").strip().upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.pan})"


class Orc(models.Model):
    """One ORC (commission) against ONE case (OAF) for ONE recipient."""
    STATUS = [("DRAFT", "Draft"), ("PENDING_APPROVAL", "Awaiting Super Admin approval"), ("APPROVED", "Approved"),
              ("REJECTED", "Rejected"), ("CANCELLED", "Cancelled")]
    LIVE = ("DRAFT", "PENDING_APPROVAL", "APPROVED")      # statuses that still count against the case / line quantities
    number = models.CharField(max_length=40, unique=True, editable=False)
    order = models.ForeignKey(OrderApproval, on_delete=models.PROTECT, related_name="orcs")
    recipient = models.ForeignKey(OrcRecipient, on_delete=models.PROTECT, related_name="orcs")
    status = models.CharField(max_length=20, choices=STATUS, default="DRAFT", db_index=True)
    approved_payment_mode = models.CharField(max_length=20, choices=[("BANK_TRANSFER", "Bank Transfer"), ("CASH", "Cash"), ("UPI", "UPI"), ("CHEQUE", "Cheque")], blank=True, default="")
    remarks = models.TextField(blank=True)
    # Amounts. Recomputed from the lines while DRAFT/PENDING; FROZEN when the Super Admin approves.
    gross_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    tds_percent = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    tds_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    net_payable = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orcs_created")
    created_at = models.DateTimeField(auto_now_add=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="orcs_approved")
    approved_at = models.DateTimeField(null=True, blank=True)
    rejection_reason = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-created_at"]

    @property
    def paid(self):
        return self.payments.aggregate(s=Sum("amount"))["s"] or Decimal("0")

    @property
    def balance(self):
        """Net still to be paid to the recipient (only meaningful once APPROVED)."""
        return self.net_payable - self.paid if self.status == "APPROVED" else Decimal("0")

    @property
    def is_cleared(self):
        """True when this ORC no longer blocks case closure."""
        if self.status in ("REJECTED", "CANCELLED"):
            return True
        return self.status == "APPROVED" and self.balance <= 0

    def __str__(self):
        return self.number


class OrcLine(models.Model):
    """ORC against a selected OAF line and quantity: amount = qty x AURA BL per unit x ORC %."""
    orc = models.ForeignKey(Orc, on_delete=models.CASCADE, related_name="lines")
    order_item = models.ForeignKey(OrderApprovalItem, on_delete=models.PROTECT, related_name="orc_lines")
    qty = models.DecimalField(max_digits=10, decimal_places=2)
    bl_rate = models.DecimalField("AURA BL per unit", max_digits=12, decimal_places=2)
    orc_percent = models.DecimalField("ORC % of BL", max_digits=5, decimal_places=2)

    @property
    def bl_value(self):
        return money(self.qty * self.bl_rate)

    @property
    def amount(self):
        return money(self.bl_value * self.orc_percent / 100)


class OrcPayment(models.Model):
    """Accounts records each payment made to the recipient (net of TDS). Partial payments allowed."""
    MODES = Receipt.MODES
    orc = models.ForeignKey(Orc, on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    paid_on = models.DateField(default=date.today)
    mode = models.CharField(max_length=12, choices=MODES, default="NEFT/RTGS")
    reference = models.CharField("UTR / Cheque no.", max_length=80, blank=True)
    remarks = models.CharField(max_length=200, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_on", "-id"]


# =============================================================================
# HR MODULE (Employee master is above)
# =============================================================================
class Branch(models.Model):
    name = models.CharField(max_length=100, unique=True)
    city = models.CharField(max_length=80, blank=True)
    address = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Department(models.Model):
    name = models.CharField(max_length=100)
    branch = models.ForeignKey(Branch, null=True, blank=True, on_delete=models.SET_NULL, related_name="departments")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]
        unique_together = ("name", "branch")

    def __str__(self):
        return self.name


class Attendance(models.Model):
    STATUS = [("PRESENT", "Present"), ("ABSENT", "Absent"), ("HALF", "Half day"), ("LEAVE", "On leave")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField(default=date.today, db_index=True)
    status = models.CharField(max_length=8, choices=STATUS, default="PRESENT")
    check_in = models.TimeField(null=True, blank=True)
    check_out = models.TimeField(null=True, blank=True)
    notes = models.CharField(max_length=200, blank=True)

    class Meta:
        unique_together = ("employee", "date")
        ordering = ["-date", "employee__staff_id"]


class LeaveType(models.Model):
    name = models.CharField(max_length=60, unique=True)
    days_per_year = models.PositiveIntegerField(default=12)
    is_paid = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LeaveApplication(models.Model):
    STATUS = [("PENDING", "Pending"), ("APPROVED", "Approved"), ("REJECTED", "Rejected")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="leaves")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT)
    from_date = models.DateField()
    to_date = models.DateField()
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default="PENDING", db_index=True)
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    decided_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-from_date"]

    @property
    def days(self):
        return (self.to_date - self.from_date).days + 1


class Payroll(models.Model):
    STATUS = [("DRAFT", "Draft"), ("PROCESSED", "Processed"), ("PAID", "Paid")]
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="payrolls")
    month = models.CharField(max_length=7, help_text="YYYY-MM", db_index=True)
    basic = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    allowances = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    deductions = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    unpaid_leave_days = models.DecimalField(max_digits=5, decimal_places=1, default=0)
    net_pay = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=10, choices=STATUS, default="DRAFT")
    paid_on = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("employee", "month")
        ordering = ["-month", "employee__staff_id"]


class Promotion(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="promotions")
    effective_date = models.DateField(default=date.today)
    from_designation = models.CharField(max_length=100, blank=True)
    to_designation = models.CharField(max_length=100)
    new_salary = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    remarks = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-effective_date"]


class PerformanceReview(models.Model):
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="reviews")
    period = models.CharField(max_length=30, help_text="e.g. 2026-27 H1")
    rating = models.PositiveSmallIntegerField(default=3, help_text="1 (low) to 5 (high)")
    reviewer = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.SET_NULL, related_name="reviews_given")
    comments = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class EmployeeDocument(models.Model):
    """HR document register (appointment letter, ID proof, certificates...). Stores details + expiry, not the file."""
    employee = models.ForeignKey(Employee, on_delete=models.CASCADE, related_name="documents")
    title = models.CharField(max_length=120)
    doc_type = models.CharField(max_length=60, blank=True)
    reference_no = models.CharField(max_length=80, blank=True)
    expiry_date = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["employee__staff_id", "title"]
