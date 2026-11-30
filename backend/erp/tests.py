"""Regression tests for sales hierarchy and achievement calculations."""
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from .models import Customer, Quotation, QuotationRevision, QuotationItem, Target, User, fiscal_year


class SalesHierarchyDashboardTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(username="admin", password="test-password")
        self.manager = User.objects.create_user(username="manager", password="test-password", role="SALES_MANAGER")
        self.exec1 = User.objects.create_user(username="exec1", password="test-password", role="SALES", sales_manager=self.manager)
        self.exec2 = User.objects.create_user(username="exec2", password="test-password", role="SALES", sales_manager=self.manager)
        self.other_manager = User.objects.create_user(username="manager2", password="test-password", role="SALES_MANAGER")
        self.other_exec = User.objects.create_user(username="exec3", password="test-password", role="SALES", sales_manager=self.other_manager)
        self.customer = Customer.objects.create(name="Test Customer")

    def add_won(self, owner, amount):
        q = Quotation.objects.create(number=f"TEST-{owner.username}-{amount}", customer=self.customer, owner=owner, status="WON", won_at=timezone.now())
        rev = QuotationRevision.objects.create(quotation=q, rev_no=1, created_by=self.admin, subtotal=amount, grand_total=amount)
        QuotationItem.objects.create(revision=rev, description="Test line", qty=1, rate=amount, gst_percent=0)
        return q

    def test_manager_achievement_includes_own_and_direct_team_only(self):
        self.add_won(self.manager, Decimal("100"))
        self.add_won(self.exec1, Decimal("50"))
        self.add_won(self.exec2, Decimal("25"))
        self.add_won(self.other_exec, Decimal("900"))
        Target.objects.create(staff=self.manager, fy=fiscal_year(), amount=Decimal("200"))
        Target.objects.create(staff=self.exec1, fy=fiscal_year(), amount=Decimal("300"))
        Target.objects.create(staff=self.exec2, fy=fiscal_year(), amount=Decimal("500"))

        client = APIClient()
        client.force_authenticate(self.manager)
        response = client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(str(response.data["achieved"])), Decimal("175"))
        self.assertEqual(Decimal(str(response.data["target"])), Decimal("1000"))
        self.assertEqual({row["staff"] for row in response.data["team"]}, {"manager", "exec1", "exec2"})

    def test_sales_executive_achievement_is_personal_only(self):
        self.add_won(self.exec1, Decimal("50"))
        self.add_won(self.exec2, Decimal("25"))
        client = APIClient()
        client.force_authenticate(self.exec1)
        response = client.get("/api/dashboard/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Decimal(str(response.data["achieved"])), Decimal("50"))
        self.assertEqual(len(response.data["team"]), 1)

    def test_manager_can_view_assigned_team_quotations_but_not_other_team(self):
        team_q = self.add_won(self.exec1, Decimal("50"))
        other_q = self.add_won(self.other_exec, Decimal("900"))
        client = APIClient()
        client.force_authenticate(self.manager)
        response = client.get("/api/quotations/")
        self.assertEqual(response.status_code, 200)
        ids = {row["id"] for row in response.data}
        self.assertIn(team_q.id, ids)
        self.assertNotIn(other_q.id, ids)


# =============================================================================
# Workflow tests: Quotation -> Order Approval -> PO -> Distributor invoice -> Tax invoice -> Receipts -> Reminders
# Run with:  backend\venv\Scripts\python.exe manage.py test erp
# =============================================================================
from datetime import datetime, time, timedelta

from . import workflow
from .documents import po_doc, quotation_doc, salutation, tax_invoice_doc
from .models import (Distributor, DistributorProduct, OrderApproval, Product, PurchaseOrder, PurchaseOrderItem,
                     ReminderLog, StockMovement, TaxInvoice, stock_on_hand)


class OrderToCashWorkflowTests(TestCase):
    def setUp(self):
        mk = lambda name, role, **kw: User.objects.create_user(username=name, password="pw-test-123", role=role, **kw)
        self.admin = User.objects.create_superuser(username="boss", password="pw-test-123")
        self.sales, self.purchase, self.accounts = mk("s1", "SALES"), mk("p1", "PURCHASE_MANAGER"), mk("a1", "ACCOUNTS")
        self.cust = Customer.objects.create(name="Acme Pvt Ltd", contact_person="Rahul Sharma", email="rahul@acme.test",
                                            phone="9999999999", state="Maharashtra")
        self.dist = Distributor.objects.create(name="Dist Ltd", contact_person="Anita Rao", email="d@dist.test", state="Karnataka")
        self.prod = Product.objects.create(code="P1", name="Widget", unit_price=100, gst_percent=18, hsn_sac="8471")
        DistributorProduct.objects.create(distributor=self.dist, product=self.prod, cost_price=70)
        self.q = Quotation.objects.create(number="T/QT/1", customer=self.cust, owner=self.sales, status="WON", won_at=timezone.now())
        rev = QuotationRevision.objects.create(quotation=self.q, rev_no=1, created_by=self.sales, subject="Widgets for Pune plant")
        QuotationItem.objects.create(revision=rev, product=self.prod, description="Widget", hsn_sac="8471", qty=10, rate=100, gst_percent=18)
        rev.recompute()

    def api(self, user):
        c = APIClient(); c.force_authenticate(user); return c

    def approved_order(self):
        r = self.api(self.sales).post("/api/orders/", {"quotation": self.q.id, "customer_po_number": "PO-77", "credit_days": 15}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        oid = r.data["id"]
        self.assertEqual(self.api(self.sales).post(f"/api/orders/{oid}/submit/").status_code, 200)
        line = OrderApproval.objects.get(pk=oid).items.first()
        # Sales submission must leave Sales and enter the Accounts approval queue.
        order = OrderApproval.objects.get(pk=oid)
        self.assertEqual(order.status, "PENDING_ACCOUNTS")
        self.assertEqual(self.api(self.purchase).post(f"/api/orders/{oid}/purchase_verify/", {"items": [{"id": line.id, "distributor": self.dist.id, "cost_rate": 70}]}, format="json").status_code, 400)
        r = self.api(self.accounts).post(f"/api/orders/{oid}/accounts_approve/", {"credit_days": 15}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        order.refresh_from_db()
        self.assertEqual(order.status, "PENDING_PURCHASE")
        # Distributor PO is not generated until Purchase explicitly raises it.
        self.assertEqual(order.purchase_orders.count(), 0)
        r = self.api(self.purchase).post(f"/api/orders/{oid}/purchase_verify/", {"items": [{"id": line.id, "distributor": self.dist.id, "cost_rate": 70}]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        order.refresh_from_db()
        self.assertEqual(order.status, "PURCHASE_ORDER_RAISED")
        return order

    def test_roles_are_enforced(self):
        self.assertEqual(self.api(self.sales).get("/api/tax-invoices/").status_code, 200)   # read-only for sales
        self.assertEqual(self.api(self.sales).get("/api/stock/").status_code, 403)
        self.assertEqual(self.api(self.purchase).post("/api/tax-invoices/", {}, format="json").status_code, 403)
        self.assertEqual(self.api(self.accounts).post("/api/quotations/", {}, format="json").status_code, 403)

    def test_accounts_pending_invoice_queue_includes_received_stock_while_order_status_is_pending_purchase(self):
        """Regression: received stock must appear in Accounts even if OAF status is still PENDING_PURCHASE."""
        order = self.approved_order()
        po = order.purchase_orders.get()
        po_item = po.items.get()
        # Record an actual goods receipt; stock-in is the only event that makes
        # catalogue stock lines invoiceable to the customer.
        r = self.api(self.purchase).post("/api/distributor-invoices/", {
            "po": po.id, "invoice_no": "D-QUEUE-1",
            "items": [{"po_item": po_item.id, "qty": 2, "rate": 70}],
        }, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        # Some legacy/manual purchase handovers can leave the order in this stage.
        # The invoice queue is quantity-driven, not solely status-driven.
        OrderApproval.objects.filter(pk=order.pk).update(status="PENDING_PURCHASE")
        queue = self.api(self.accounts).get("/api/pending-invoices/").data
        self.assertIn(order.id, [row["id"] for row in queue])
        # The queue and issue endpoint must agree for this legacy status: it has
        # a linked PO and goods receipt, so Accounts is permitted to invoice.
        oi = order.items.get()
        issue = self.api(self.accounts).post("/api/tax-invoices/", {
            "order": order.id, "items": [{"order_item": oi.id, "qty": 2}],
        }, format="json")
        self.assertEqual(issue.status_code, 201, issue.data)
        # Once issued, the invoiced quantity is no longer present in the queue.
        queue_after_issue = self.api(self.accounts).get("/api/pending-invoices/").data
        self.assertNotIn(order.id, [row["id"] for row in queue_after_issue])

    def test_full_order_to_cash_flow(self):
        order = self.approved_order()
        self.assertEqual(order.status, "PURCHASE_ORDER_RAISED")
        # distributor PO auto-filled from the approved order
        po = order.purchase_orders.get()
        self.assertEqual((po.distributor, po.end_user), (self.dist, "Acme Pvt Ltd"))
        item = po.items.get()
        self.assertEqual((item.qty, item.rate), (10, 70))
        # nothing invoiceable before goods arrive
        self.assertEqual(self.api(self.accounts).get("/api/pending-invoices/").data, [])
        # distributor invoice: partial receipt raises stock
        r = self.api(self.purchase).post("/api/distributor-invoices/", {"po": po.id, "invoice_no": "D-1", "items": [{"po_item": item.id, "qty": 6, "rate": 70}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(stock_on_hand(self.prod), 6)
        po.refresh_from_db(); self.assertEqual(po.status, "PARTIAL")
        self.assertEqual(len(self.api(self.accounts).get("/api/pending-invoices/").data), 1)
        # cannot invoice more than received
        oi = order.items.get()
        bad = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": [{"order_item": oi.id, "qty": 7}]}, format="json")
        self.assertEqual(bad.status_code, 400)
        # invoice 6 units: stock goes down, 15 credit days, GST 18% (Maharashtra = intra-state if company state matches)
        r = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": [{"order_item": oi.id, "qty": 6}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        inv = TaxInvoice.objects.get(pk=r.data["id"])
        self.assertEqual(stock_on_hand(self.prod), 0)
        self.assertEqual((inv.subtotal, inv.tax_total, inv.grand_total), (Decimal("600.00"), Decimal("108.00"), Decimal("708.00")))
        self.assertEqual(inv.due_date, inv.invoice_date + timedelta(days=15))
        self.assertEqual(inv.cost_total, Decimal("420.00"))            # profit basis: 6 x 70, GST excluded
        # partial payments
        r = self.api(self.accounts).post("/api/receipts/", {"tax_invoice": inv.id, "amount": "200", "mode": "UPI"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(inv.balance, Decimal("508.00"))
        over = self.api(self.accounts).post("/api/receipts/", {"tax_invoice": inv.id, "amount": "9999"}, format="json")
        self.assertEqual(over.status_code, 400)
        # reports
        p = self.api(self.accounts).get("/api/reports/profit/").data
        self.assertEqual(Decimal(str(p["profit"])), Decimal("180.00"))
        g = self.api(self.accounts).get("/api/reports/gst/").data
        self.assertEqual(Decimal(str(g["output_gst"])), Decimal("108.00"))
        self.assertEqual(Decimal(str(g["input_gst"])), Decimal("75.60"))   # 6 x 70 x 18%
        # cancelling is blocked once a receipt exists
        self.assertEqual(self.api(self.accounts).post(f"/api/tax-invoices/{inv.id}/cancel/", {}, format="json").status_code, 400)

    def test_stop_blocks_invoicing(self):
        order = self.approved_order()
        po = order.purchase_orders.get(); it = po.items.get()
        self.api(self.purchase).post("/api/distributor-invoices/", {"po": po.id, "invoice_no": "D-2", "items": [{"po_item": it.id, "qty": 10}]}, format="json")
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{order.id}/stop/", {"reason": "x"}, format="json").status_code, 400)  # only Super Admin
        self.assertEqual(self.api(self.admin).post(f"/api/orders/{order.id}/stop/", {"reason": "credit hold"}, format="json").status_code, 200)
        r = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": [{"order_item": order.items.get().id, "qty": 1}]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_installments_and_reminder_schedule(self):
        order = self.approved_order()
        po = order.purchase_orders.get(); it = po.items.get()
        self.api(self.purchase).post("/api/distributor-invoices/", {"po": po.id, "invoice_no": "D-3", "items": [{"po_item": it.id, "qty": 10}]}, format="json")
        oi = order.items.get()
        today = timezone.localdate()
        due = today + timedelta(days=3)
        plan = [{"label": "Advance", "due_date": str(due), "amount": "590"}, {"label": "Balance", "due_date": str(today + timedelta(days=40)), "amount": "590"}]
        r = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "installments": plan, "items": [{"order_item": oi.id, "qty": 10}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)   # 10 x 100 x 1.18 = 1180 = 590 + 590
        morning = timezone.make_aware(datetime.combine(today, time(9, 0)))
        s1 = workflow.run_reminders(now=morning)
        self.assertEqual(ReminderLog.objects.filter(slot="PRE3").count(), 2)       # e-mail + WhatsApp
        s2 = workflow.run_reminders(now=morning)                                   # same slot again => no duplicates
        self.assertEqual(ReminderLog.objects.filter(slot="PRE3").count(), 2)
        self.assertEqual(s2["sent"] + s2["skipped"], 0)
        # slot rules
        d = today
        self.assertEqual(workflow.reminder_slot(d + timedelta(days=5), d, morning), "PRE5")
        self.assertIsNone(workflow.reminder_slot(d + timedelta(days=1), d, morning))
        self.assertEqual(workflow.reminder_slot(d, d, morning), "DUE")
        self.assertTrue(workflow.reminder_slot(d - timedelta(days=2), d, morning).endswith("AM"))
        evening = timezone.make_aware(datetime.combine(today, time(17, 0)))
        self.assertTrue(workflow.reminder_slot(d - timedelta(days=2), d, evening).endswith("PM"))

    def test_accounts_hold_and_dated_release(self):
        r = self.api(self.sales).post("/api/orders/", {"quotation": self.q.id, "customer_po_number": "PO-HOLD"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        oid = r.data["id"]
        self.assertEqual(self.api(self.sales).post(f"/api/orders/{oid}/submit/").status_code, 200)
        hold_until = (timezone.localdate() + timedelta(days=2)).isoformat()
        r = self.api(self.accounts).post(f"/api/orders/{oid}/accounts_hold/", {"hold_until": hold_until, "reason": "Clarification pending"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["status"], "ON_HOLD")
        # Held OAF is not visible in the Purchase Manager queue.
        self.assertNotIn(oid, [row["id"] for row in self.api(self.purchase).get("/api/orders/").data])
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{oid}/accounts_resume_hold/").status_code, 200)
        self.assertEqual(self.api(self.accounts).get("/api/orders/").data[0]["status"], "PENDING_ACCOUNTS")
        # A hold date in the past is automatically released when a queue is accessed.
        r = self.api(self.accounts).post(f"/api/orders/{oid}/accounts_hold/", {"hold_until": hold_until, "reason": "Expiry test"}, format="json")
        self.assertEqual(r.status_code, 200)
        OrderApproval.objects.filter(pk=oid).update(accounts_hold_until=timezone.localdate() - timedelta(days=1))
        queue = self.api(self.accounts).get("/api/orders/").data
        self.assertEqual(next(row for row in queue if row["id"] == oid)["status"], "PENDING_ACCOUNTS")


class DocumentSalutationTests(TestCase):
    def test_salutation_text_for_every_document_type(self):
        c = Customer.objects.create(name="Acme", contact_person="Rahul Sharma")
        self.assertEqual(salutation("quotation", c, "Laptops"),
                         ("Kind attention: Mr./Ms. Rahul Sharma",
                          "As per our discussion, please find below our quotation for Laptops for your kind perusal."))
        c.title = "Mr."
        self.assertEqual(salutation("invoice", c, "Laptops")[0], "Kind attention: Mr. Rahul Sharma")
        self.assertIn("Tax Invoice for Laptops for your reference and payment processing", salutation("invoice", c, "Laptops")[1])
        self.assertIn("Purchase Order for Laptops for your necessary action and confirmation", salutation("po", c, "Laptops")[1])

    def test_pdfs_build(self):
        admin = User.objects.create_superuser(username="boss2", password="pw-test-123")
        c = Customer.objects.create(name="Acme", contact_person="Rahul", state="Maharashtra")
        q = Quotation.objects.create(number="T/QT/9", customer=c, owner=admin)
        rev = QuotationRevision.objects.create(quotation=q, rev_no=1, created_by=admin, subject="Test")
        QuotationItem.objects.create(revision=rev, description="Item", qty=1, rate=100, gst_percent=18)
        rev.recompute()
        self.assertTrue(quotation_doc(q)["pdf"].startswith(b"%PDF"))
        d = Distributor.objects.create(name="D", contact_person="Anita", state="Karnataka")
        po = PurchaseOrder.objects.create(number="T/PO/1", distributor=d, created_by=admin, reference="Acme / Test", end_user="Acme")
        PurchaseOrderItem.objects.create(po=po, description="Item", qty=1, rate=50, gst_percent=18)
        self.assertTrue(po_doc(po)["pdf"].startswith(b"%PDF"))
