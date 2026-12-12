"""Regression tests for sales hierarchy and achievement calculations."""
from decimal import Decimal

from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework.exceptions import ValidationError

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
from datetime import date, datetime, time, timedelta

from . import workflow
from .documents import po_doc, quotation_doc, salutation, tax_invoice_doc
from .models import (Distributor, DistributorProduct, Orc, OrcRecipient, OrderApproval, Product, PurchaseOrder,
                     PurchaseOrderItem, ReminderLog, StockMovement, TaxInvoice, stock_on_hand)


class WorkflowBase(TestCase):
    """Shared fixtures + helpers: one customer / distributor / product and the full Sales->...->PO flow."""

    def setUp(self):
        mk = lambda name, role, **kw: User.objects.create_user(username=name, password="pw-test-123", role=role, **kw)
        self.admin = User.objects.create_superuser(username="boss", password="pw-test-123")
        self.sales, self.purchase, self.accounts = mk("s1", "SALES"), mk("p1", "PURCHASE_MANAGER"), mk("a1", "ACCOUNTS")
        self.cust = Customer.objects.create(name="Acme Pvt Ltd", contact_person="Rahul Sharma", email="rahul@acme.test",
                                            phone="9999999999", state="Maharashtra")
        self.dist = Distributor.objects.create(name="Dist Ltd", contact_person="Anita Rao", email="d@dist.test", state="Karnataka")
        self.dist2 = Distributor.objects.create(name="Second Dist", contact_person="Ravi", email="d2@dist.test", state="Karnataka")
        self.prod = Product.objects.create(code="P1", name="Widget", unit_price=100, gst_percent=18, hsn_sac="8471")
        DistributorProduct.objects.create(distributor=self.dist, product=self.prod, cost_price=70)
        self._qn = 0
        self.q = self.make_quotation(10, 100)

    def api(self, user):
        c = APIClient(); c.force_authenticate(user); return c

    def make_quotation(self, qty=10, rate=100):
        self._qn += 1
        q = Quotation.objects.create(number=f"T/QT/{self._qn}", customer=self.cust, owner=self.sales, status="WON", won_at=timezone.now())
        rev = QuotationRevision.objects.create(quotation=q, rev_no=1, created_by=self.sales, subject="Widgets for Pune plant")
        QuotationItem.objects.create(revision=rev, product=self.prod, description="Widget", hsn_sac="8471", qty=qty, rate=rate, gst_percent=18)
        rev.recompute()
        return q

    # ---- one helper per workflow step; each asserts the status the step must leave behind ----
    def submitted(self, q=None, po_no="PO-77"):
        r = self.api(self.sales).post("/api/orders/", {"quotation": (q or self.q).id, "customer_po_number": po_no, "credit_days": 15, "orc_applicable": False}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        oid = r.data["id"]
        self.assertEqual(self.api(self.sales).post(f"/api/orders/{oid}/submit/").status_code, 200)
        order = OrderApproval.objects.get(pk=oid)
        self.assertEqual(order.status, "PENDING_PURCHASE")        # Sales -> PURCHASE first
        return order

    def verified(self, q=None, cost=70, po_no="PO-77"):
        order = self.submitted(q, po_no)
        line = order.items.first()
        r = self.api(self.purchase).post(f"/api/orders/{order.id}/purchase_verify/",
                                         {"items": [{"id": line.id, "distributor": self.dist.id, "cost_rate": cost}]}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        order.refresh_from_db()
        self.assertEqual(order.status, "PENDING_ACCOUNTS")        # then Accounts
        self.assertEqual(order.purchase_orders.count(), 0)         # verification creates NO PO
        return order

    def approved(self, q=None, cost=70, po_no="PO-77"):
        order = self.verified(q, cost, po_no)
        r = self.api(self.accounts).post(f"/api/orders/{order.id}/accounts_approve/", {"credit_days": 15}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        order.refresh_from_db()
        self.assertEqual(order.status, "APPROVED")
        self.assertEqual(order.purchase_orders.count(), 0)
        return order

    def approved_order(self, q=None, cost=70, po_no="PO-77"):
        """Fully approved case with ONE distributor PO for the whole quantity."""
        order = self.approved(q, cost, po_no)
        r = self.api(self.purchase).post(f"/api/orders/{order.id}/raise_pos/", {}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        order.refresh_from_db()
        self.assertEqual(order.status, "PURCHASE_ORDER_RAISED")
        return order

    def receive(self, po, qty, no, rate=70):
        r = self.api(self.purchase).post("/api/distributor-invoices/", {"po": po.id, "invoice_no": no,
                                         "items": [{"po_item": po.items.first().id, "qty": qty, "rate": rate}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return r

    def invoice(self, order, qty):
        r = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id,
                                         "items": [{"order_item": order.items.get().id, "qty": qty}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return TaxInvoice.objects.get(pk=r.data["id"])


class OrderToCashWorkflowTests(WorkflowBase):
    def test_roles_are_enforced(self):
        self.assertEqual(self.api(self.sales).get("/api/tax-invoices/").status_code, 200)   # read-only for sales
        self.assertEqual(self.api(self.sales).get("/api/stock/").status_code, 403)
        self.assertEqual(self.api(self.purchase).post("/api/tax-invoices/", {}, format="json").status_code, 403)
        self.assertEqual(self.api(self.accounts).post("/api/quotations/", {}, format="json").status_code, 403)

    def test_flow_order_is_enforced(self):
        """Sales -> Purchase verification -> Accounts approval -> PO. No step can be skipped."""
        order = self.submitted()
        # Accounts cannot approve before Purchase verified (it is not even in their queue); Purchase cannot raise POs yet
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{order.id}/accounts_approve/", {}, format="json").status_code, 404)
        self.assertEqual(self.api(self.admin).post(f"/api/orders/{order.id}/accounts_approve/", {}, format="json").status_code, 400)
        self.assertEqual(self.api(self.purchase).post(f"/api/orders/{order.id}/raise_pos/", {}, format="json").status_code, 400)
        self.assertNotIn(order.id, [r["id"] for r in self.api(self.accounts).get("/api/orders/").data])
        self.assertIn(order.id, [r["id"] for r in self.api(self.purchase).get("/api/orders/").data])
        # no customer invoice before approval
        self.assertEqual(self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": []}, format="json").status_code, 400)
        line = order.items.first()
        # verification needs a distributor + cost for stock lines
        bad = self.api(self.purchase).post(f"/api/orders/{order.id}/purchase_verify/", {"items": [{"id": line.id}]}, format="json")
        self.assertEqual(bad.status_code, 400)
        # Purchase can reject at verification; Accounts cannot (not their queue yet)
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{order.id}/reject/", {"reason": "x"}, format="json").status_code, 404)
        self.assertEqual(self.api(self.purchase).post(f"/api/orders/{order.id}/reject/", {"reason": "bad price"}, format="json").status_code, 200)

    def test_full_order_to_cash_flow(self):
        order = self.approved_order()
        self.assertEqual(order.status, "PURCHASE_ORDER_RAISED")
        po = order.purchase_orders.get()
        self.assertEqual((po.distributor, po.end_user), (self.dist, "Acme Pvt Ltd"))
        item = po.items.get()
        self.assertEqual((item.qty, item.rate), (10, 70))
        # nothing invoiceable before goods arrive
        self.assertEqual(self.api(self.accounts).get("/api/pending-invoices/").data, [])
        # distributor invoice: partial receipt raises stock
        self.receive(po, 6, "D-1")
        self.assertEqual(stock_on_hand(self.prod), 6)
        po.refresh_from_db(); self.assertEqual(po.status, "PARTIAL")
        self.assertEqual(len(self.api(self.accounts).get("/api/pending-invoices/").data), 1)
        oi = order.items.get()
        bad = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": [{"order_item": oi.id, "qty": 7}]}, format="json")
        self.assertEqual(bad.status_code, 400)                              # cannot invoice more than received
        inv = self.invoice(order, 6)
        self.assertEqual(stock_on_hand(self.prod), 0)
        self.assertEqual((inv.subtotal, inv.tax_total, inv.grand_total), (Decimal("600.00"), Decimal("108.00"), Decimal("708.00")))
        self.assertEqual(inv.due_date, inv.invoice_date + timedelta(days=15))
        self.assertEqual(inv.cost_total, Decimal("420.00"))                  # profit basis: 6 x 70, GST excluded
        r = self.api(self.accounts).post("/api/receipts/", {"tax_invoice": inv.id, "amount": "200", "mode": "UPI"}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(inv.balance, Decimal("508.00"))                     # partial payment + outstanding balance
        self.assertEqual(self.api(self.accounts).post("/api/receipts/", {"tax_invoice": inv.id, "amount": "9999"}, format="json").status_code, 400)
        p = self.api(self.accounts).get("/api/reports/profit/").data
        self.assertEqual(Decimal(str(p["profit"])), Decimal("180.00"))
        g = self.api(self.accounts).get("/api/reports/gst/").data
        self.assertEqual(Decimal(str(g["output_gst"])), Decimal("108.00"))
        self.assertEqual(Decimal(str(g["input_gst"])), Decimal("75.60"))
        self.assertEqual(self.api(self.accounts).post(f"/api/tax-invoices/{inv.id}/cancel/", {}, format="json").status_code, 400)

    def test_stop_blocks_invoicing_and_receipt(self):
        order = self.approved_order()
        po = order.purchase_orders.get()
        self.receive(po, 10, "D-2")
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{order.id}/stop/", {"reason": "x"}, format="json").status_code, 400)  # only Super Admin
        self.assertEqual(self.api(self.admin).post(f"/api/orders/{order.id}/stop/", {"reason": "credit hold"}, format="json").status_code, 200)
        r = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": [{"order_item": order.items.get().id, "qty": 1}]}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.api(self.purchase).post("/api/distributor-invoices/", {"po": po.id, "invoice_no": "D-2b", "items": [{"po_item": po.items.get().id, "qty": 1}]}, format="json")
        self.assertEqual(r.status_code, 400)                                  # goods receipt frozen too

    def test_installments_and_reminder_schedule(self):
        order = self.approved_order()
        po = order.purchase_orders.get()
        self.receive(po, 10, "D-3")
        oi = order.items.get()
        today = timezone.localdate()
        due = today + timedelta(days=3)
        plan = [{"label": "Advance", "due_date": str(due), "amount": "590"}, {"label": "Balance", "due_date": str(today + timedelta(days=40)), "amount": "590"}]
        r = self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "installments": plan, "items": [{"order_item": oi.id, "qty": 10}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)   # 10 x 100 x 1.18 = 1180 = 590 + 590
        morning = timezone.make_aware(datetime.combine(today, time(9, 0)))
        workflow.run_reminders(now=morning)
        self.assertEqual(ReminderLog.objects.filter(slot="PRE3").count(), 2)       # e-mail + WhatsApp
        s2 = workflow.run_reminders(now=morning)                                   # same slot again => no duplicates
        self.assertEqual(ReminderLog.objects.filter(slot="PRE3").count(), 2)
        self.assertEqual(s2["sent"] + s2["skipped"], 0)
        d = today
        self.assertEqual(workflow.reminder_slot(d + timedelta(days=5), d, morning), "PRE5")
        self.assertIsNone(workflow.reminder_slot(d + timedelta(days=1), d, morning))
        self.assertEqual(workflow.reminder_slot(d, d, morning), "DUE")
        self.assertTrue(workflow.reminder_slot(d - timedelta(days=2), d, morning).endswith("AM"))
        evening = timezone.make_aware(datetime.combine(today, time(17, 0)))
        self.assertTrue(workflow.reminder_slot(d - timedelta(days=2), d, evening).endswith("PM"))

    def test_accounts_hold_and_dated_release(self):
        order = self.verified(po_no="PO-HOLD")                  # held orders are an ACCOUNTS matter, after verification
        oid = order.id
        hold_until = (timezone.localdate() + timedelta(days=2)).isoformat()
        r = self.api(self.accounts).post(f"/api/orders/{oid}/accounts_hold/", {"hold_until": hold_until, "reason": "Clarification pending"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(r.data["status"], "ON_HOLD")
        self.assertNotIn(oid, [row["id"] for row in self.api(self.purchase).get("/api/orders/").data])   # held => not in Purchase
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{oid}/accounts_resume_hold/").status_code, 200)
        self.assertEqual(self.api(self.accounts).get("/api/orders/").data[0]["status"], "PENDING_ACCOUNTS")
        r = self.api(self.accounts).post(f"/api/orders/{oid}/accounts_hold/", {"hold_until": hold_until, "reason": "Expiry test"}, format="json")
        self.assertEqual(r.status_code, 200)
        OrderApproval.objects.filter(pk=oid).update(accounts_hold_until=timezone.localdate() - timedelta(days=1))
        queue = self.api(self.accounts).get("/api/orders/").data
        self.assertEqual(next(row for row in queue if row["id"] == oid)["status"], "PENDING_ACCOUNTS")


class MultiPurchaseOrderAndQueueTests(WorkflowBase):
    def test_multiple_distributor_pos_against_one_oaf(self):
        order = self.approved()
        line = order.items.get()
        pur = self.api(self.purchase)
        # PO #1: only 4 of 10 now
        r = pur.post(f"/api/orders/{order.id}/raise_pos/", {"lines": [{"id": line.id, "qty": 4}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(len(r.data["created_pos"]), 1)
        self.assertEqual(r.data["status"], "PURCHASE_ORDER_RAISED")
        self.assertTrue(r.data["po_pending"])                               # 6 still to place -> stays in Purchase's PO queue
        # cannot place more than what is left
        self.assertEqual(pur.post(f"/api/orders/{order.id}/raise_pos/", {"lines": [{"id": line.id, "qty": 7}]}, format="json").status_code, 400)
        # PO #2: the remaining 6, bought from a DIFFERENT distributor (override at PO time)
        r = pur.post(f"/api/orders/{order.id}/raise_pos/", {"lines": [{"id": line.id, "qty": 6, "distributor": self.dist2.id, "cost_rate": 68}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertFalse(r.data["po_pending"])
        # nothing left now
        self.assertEqual(pur.post(f"/api/orders/{order.id}/raise_pos/", {}, format="json").status_code, 400)
        pos = list(order.purchase_orders.order_by("id"))
        self.assertEqual([(p.distributor, p.items.get().qty, p.items.get().rate) for p in pos],
                         [(self.dist, 4, 70), (self.dist2, 6, 68)])
        line.refresh_from_db()
        self.assertEqual((line.po_qty, line.po_pending_qty), (10, 0))
        # only Purchase may raise POs
        self.assertEqual(self.api(self.accounts).post(f"/api/orders/{order.id}/raise_pos/", {}, format="json").status_code, 403)

    def test_invoiceable_qty_follows_received_qty_of_each_po_item(self):
        order = self.approved()
        line = order.items.get()
        pur = self.api(self.purchase)
        pur.post(f"/api/orders/{order.id}/raise_pos/", {"lines": [{"id": line.id, "qty": 4}]}, format="json")
        pur.post(f"/api/orders/{order.id}/raise_pos/", {"lines": [{"id": line.id, "qty": 6}]}, format="json")
        po1, po2 = list(order.purchase_orders.order_by("id"))
        self.assertEqual(self.api(self.accounts).get("/api/pending-invoices/").data, [])
        self.receive(po1, 3, "A-1")                      # 3 of PO1
        self.receive(po2, 2, "B-1")                      # 2 of PO2
        line.refresh_from_db()
        self.assertEqual((line.received_qty, line.invoiceable_qty), (5, 5))
        self.assertEqual(self.api(self.accounts).post("/api/tax-invoices/", {"order": order.id, "items": [{"order_item": line.id, "qty": 6}]}, format="json").status_code, 400)
        self.invoice(order, 5)
        line.refresh_from_db()
        self.assertEqual((line.invoiced_qty, line.invoiceable_qty), (5, 0))
        # cannot receive more than a PO item still has pending
        bad = self.api(self.purchase).post("/api/distributor-invoices/", {"po": po1.id, "invoice_no": "A-2", "items": [{"po_item": po1.items.get().id, "qty": 2}]}, format="json")
        self.assertEqual(bad.status_code, 400)

    def test_po_editor_cannot_overplace_an_oaf_line(self):
        order = self.approved()
        line = order.items.get()
        r = self.api(self.purchase).post("/api/purchase-orders/", {"distributor": self.dist.id, "items": [
            {"product": self.prod.id, "description": "Widget", "qty": 11, "rate": 70, "gst_percent": 18, "order_item": line.id}]}, format="json")
        self.assertEqual(r.status_code, 400)

    def test_queue_pending_waiting_completed_and_dashboard_agree(self):
        order = self.approved_order()
        acc = self.api(self.accounts)
        q = acc.get("/api/invoice-queue/").data
        self.assertEqual(q["counts"], {"pending": 0, "waiting": 1, "completed": 0})       # PO raised, goods not here yet
        self.assertEqual(q["waiting"][0]["invoice_state"], "WAITING")
        po = order.purchase_orders.get()
        self.receive(po, 4, "Q-1")
        q = acc.get("/api/invoice-queue/").data
        self.assertEqual(q["counts"], {"pending": 1, "waiting": 0, "completed": 0})
        self.assertEqual(acc.get("/api/accounts/dashboard/").data["pending_orders_to_invoice"], 1)   # dashboard == queue
        self.invoice(order, 4)
        self.assertEqual(acc.get("/api/invoice-queue/").data["counts"], {"pending": 0, "waiting": 1, "completed": 0})
        self.receive(po, 6, "Q-2")
        self.invoice(order, 6)
        q = acc.get("/api/invoice-queue/").data
        self.assertEqual(q["counts"], {"pending": 0, "waiting": 0, "completed": 1})
        self.assertEqual(q["completed"][0]["invoice_state"], "COMPLETED")
        dash = acc.get("/api/accounts/dashboard/").data
        self.assertEqual((dash["pending_orders_to_invoice"], dash["completed_orders"]), (0, 1))
        self.assertEqual(acc.get("/api/pending-invoices/").data, [])

    def test_date_month_year_filters(self):
        order = self.approved_order()
        po = order.purchase_orders.get()
        self.receive(po, 10, "F-1")
        inv = self.invoice(order, 10)                                   # queue: COMPLETED, dated today
        acc = self.api(self.accounts)
        t = timezone.localdate()
        this_month, this_year = t.strftime("%Y-%m"), str(t.year)
        self.assertEqual(acc.get(f"/api/invoice-queue/?month={this_month}").data["counts"]["completed"], 1)
        self.assertEqual(acc.get(f"/api/invoice-queue/?year={this_year}").data["counts"]["completed"], 1)
        self.assertEqual(acc.get("/api/invoice-queue/?year=2001").data["counts"]["completed"], 0)
        self.assertEqual(acc.get(f"/api/invoice-queue/?from={t}&to={t}").data["counts"]["completed"], 1)
        self.assertEqual(len(acc.get(f"/api/tax-invoices/?month={this_month}").data), 1)
        self.assertEqual(len(acc.get("/api/tax-invoices/?month=2001-01").data), 0)
        TaxInvoice.objects.filter(pk=inv.pk).update(invoice_date=date(2024, 5, 10))
        self.assertEqual(len(acc.get("/api/tax-invoices/?year=2024").data), 1)
        self.assertEqual(len(acc.get("/api/tax-invoices/?from=2024-06-01").data), 0)
        self.assertEqual(acc.get("/api/tax-invoices/?month=2024-13").status_code, 400)
        self.assertEqual(acc.get("/api/tax-invoices/?from=2025-01-01&to=2024-01-01").status_code, 400)


class OrcAndCaseTests(WorkflowBase):
    def recipient(self, name="Ravi Consultant", pan="ABCDE1234F"):
        r = self.api(self.accounts).post("/api/orc-recipients/", {"name": name, "pan": pan}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        return OrcRecipient.objects.get(pk=r.data["id"])

    def test_oaf_superadmin_approval_creates_one_approved_accounts_orc(self):
        recipient = self.recipient(name="Test Recipient", pan="ABCDE1234F")
        order = self.submitted(po_no="PO-AUTO-ORC")
        item = order.items.get()

        item.cost_rate = Decimal("70.00")
        item.save(update_fields=["cost_rate"])

        order.orc_applicable = True
        order.status = "PENDING_ORC_APPROVAL"
        order.orc_declaration = {
            "pan": recipient.pan,
            "recipient_name": recipient.name,
            "payment_mode": "CASH",
            "lines": [{
                "order_item": item.id,
                "qty": "10",
                "distributor": self.dist.id,
                "master_purchase_price": "70.00",
                "purchase_price": "70.00",
                "gross_bl": "300.00",
                "orc_amount": "30.00",
                "orc_percent": "10.00",
                "net_bl": "270.00",
            }],
        }
        order.save(update_fields=[
            "orc_applicable", "status", "orc_declaration", "updated_at"
        ])

        approved = workflow.approve_orc_gate(order, self.admin, "Test approval")
        approved.refresh_from_db()

        self.assertEqual(approved.status, "PENDING_PURCHASE")
        self.assertEqual(approved.orc_approved_by, self.admin)

        self.assertEqual(Orc.objects.filter(order=order).count(), 1)
        payable = Orc.objects.get(order=order)
        self.assertEqual(payable.recipient, recipient)
        self.assertEqual(payable.approved_payment_mode, "CASH")
        self.assertEqual(payable.status, "APPROVED")
        self.assertEqual(payable.approved_by, self.admin)
        self.assertEqual(payable.approved_at, approved.orc_approved_at)
        self.assertEqual(payable.gross_amount, Decimal("30.00"))
        self.assertEqual(payable.net_payable, Decimal("30.00"))
        self.assertEqual(payable.lines.count(), 1)
        self.assertEqual(payable.lines.get().amount, Decimal("30.00"))

        # Even if the OAF is manually returned to the approval status,
        # a second approval must not create another Accounts payable.
        approved.status = "PENDING_ORC_APPROVAL"
        approved.save(update_fields=["status"])
        with self.assertRaises(ValidationError):
            workflow.approve_orc_gate(approved, self.admin, "Duplicate test")

        self.assertEqual(Orc.objects.filter(order=order).count(), 1)

    def orc(self, order, rec, qty, pct, submit=True, approve=False):
        r = self.api(self.accounts).post("/api/orcs/", {"order": order.id, "recipient": rec.id, "remarks": "t",
                                         "lines": [{"order_item": order.items.get().id, "qty": qty, "orc_percent": pct}]}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        oid = r.data["id"]
        if submit or approve:
            self.assertEqual(self.api(self.accounts).post(f"/api/orcs/{oid}/submit/").status_code, 200)
        if approve:
            r = self.api(self.admin).post(f"/api/orcs/{oid}/approve/")
            self.assertEqual(r.status_code, 200, r.data)
        return Orc.objects.get(pk=oid)

    def test_recipient_master_requires_valid_unique_pan(self):
        acc = self.api(self.accounts)
        self.assertEqual(acc.post("/api/orc-recipients/", {"name": "X", "pan": "12345"}, format="json").status_code, 400)
        self.assertEqual(acc.post("/api/orc-recipients/", {"name": "X"}, format="json").status_code, 400)       # PAN compulsory
        r = acc.post("/api/orc-recipients/", {"name": "X", "pan": " abcde1234f "}, format="json")
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(r.data["pan"], "ABCDE1234F")                                                          # normalised
        self.assertEqual(acc.post("/api/orc-recipients/", {"name": "Y", "pan": "ABCDE1234F"}, format="json").status_code, 400)  # unique
        self.assertEqual(acc.post("/api/orc-recipients/", {"name": "Y", "pan": "abcde1234f"}, format="json").status_code, 400)
        self.assertEqual(self.api(self.sales).get("/api/orc-recipients/").status_code, 403)
        self.assertEqual(self.api(self.purchase).get("/api/orc-recipients/").status_code, 403)

    def test_orc_is_confidential_to_accounts_and_super_admin(self):
        for u in (self.sales, self.purchase):
            for url in ("/api/orcs/", "/api/cases/", "/api/reports/orc/"):
                self.assertEqual(self.api(u).get(url).status_code, 403, (u.username, url))
        self.assertEqual(self.api(self.admin).get("/api/orcs/").status_code, 200)

    def test_orc_needs_an_approved_case_and_respects_line_quantity(self):
        rec = self.recipient()
        draft = self.submitted()                                         # not yet approved
        r = self.api(self.accounts).post("/api/orcs/", {"order": draft.id, "recipient": rec.id,
                                         "lines": [{"order_item": draft.items.get().id, "qty": 1, "orc_percent": 10}]}, format="json")
        self.assertEqual(r.status_code, 400)
        order = self.approved_order(self.make_quotation(10, 100), po_no="PO-ORC")
        o1 = self.orc(order, rec, 4, 10, submit=False)
        # AURA BL per unit = 100 - 70 = 30 ; 4 x 30 x 10% = 12.00
        line = o1.lines.get()
        self.assertEqual((line.bl_rate, line.bl_value, line.amount), (Decimal("30.00"), Decimal("120.00"), Decimal("12.00")))
        self.assertEqual(o1.gross_amount, Decimal("12.00"))
        # only 6 left under ORC; 7 is refused, 6 is fine
        bad = self.api(self.accounts).post("/api/orcs/", {"order": order.id, "recipient": rec.id,
                                           "lines": [{"order_item": order.items.get().id, "qty": 7, "orc_percent": 10}]}, format="json")
        self.assertEqual(bad.status_code, 400)
        self.orc(order, rec, 6, 5, submit=False)
        # invalid percent / qty
        for qty, pct in ((1, 0), (1, 101), (0, 10)):
            r = self.api(self.accounts).post("/api/orcs/", {"order": order.id, "recipient": rec.id,
                                             "lines": [{"order_item": order.items.get().id, "qty": qty, "orc_percent": pct}]}, format="json")
            self.assertEqual(r.status_code, 400, (qty, pct))
        # rejected / cancelled ORCs free their quantity again
        self.assertEqual(self.api(self.accounts).post(f"/api/orcs/{o1.id}/cancel/").status_code, 200)
        self.orc(order, rec, 4, 10, submit=False)

    def test_bl_uses_actual_distributor_cost_once_goods_are_received(self):
        order = self.approved_order(po_no="PO-BL")
        rec = self.recipient()
        o = self.orc(order, rec, 10, 10)                                  # submitted with planned cost 70 -> BL 30
        self.assertEqual(o.lines.get().bl_rate, Decimal("30.00"))
        self.receive(order.purchase_orders.get(), 10, "BL-1", rate=60)    # actual cost turns out to be 60 -> BL 40
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o.id}/approve/").status_code, 200)
        o.refresh_from_db()
        self.assertEqual(o.lines.get().bl_rate, Decimal("40.00"))         # re-snapshotted at approval
        self.assertEqual(o.gross_amount, Decimal("40.00"))                # 10 x 40 x 10%

    def test_only_super_admin_approves_or_rejects(self):
        order = self.approved_order(po_no="PO-SA")
        rec = self.recipient()
        o = self.orc(order, rec, 10, 10)
        self.assertEqual(o.status, "PENDING_APPROVAL")
        for u in (self.accounts, self.purchase, self.sales):
            self.assertIn(self.api(u).post(f"/api/orcs/{o.id}/approve/").status_code, (403,))
            self.assertIn(self.api(u).post(f"/api/orcs/{o.id}/reject/", {"reason": "x"}, format="json").status_code, (403,))
        o.refresh_from_db(); self.assertEqual(o.status, "PENDING_APPROVAL")
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o.id}/reject/", {}, format="json").status_code, 400)   # reason needed
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o.id}/reject/", {"reason": "rate too high"}, format="json").status_code, 200)
        self.assertEqual(self.api(self.accounts).post(f"/api/orcs/{o.id}/reopen/").status_code, 200)
        self.assertEqual(self.api(self.accounts).post(f"/api/orcs/{o.id}/submit/").status_code, 200)
        r = self.api(self.admin).post(f"/api/orcs/{o.id}/approve/")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual((r.data["status"], r.data["approved_by_name"]), ("APPROVED", "boss"))
        # no payment before approval is possible
        o2 = self.orc(self.approved_order(self.make_quotation(5, 100), po_no="PO-SA2"), rec, 5, 10)
        self.assertEqual(self.api(self.accounts).post(f"/api/orcs/{o2.id}/pay/", {"amount": 1}, format="json").status_code, 400)

    def test_tds_rule_10_percent_only_above_20000(self):
        rec = self.recipient()
        # BL per unit 200 (rate 1000, cost 800). 1000 units x 200 x 10% = exactly 20,000 -> NOT above -> no TDS
        a = self.approved_order(self.make_quotation(1000, 1000), cost=800, po_no="PO-T1")
        o = self.orc(a, rec, 1000, 10, approve=True)
        self.assertEqual((o.gross_amount, o.tds_amount, o.net_payable), (Decimal("20000.00"), Decimal("0.00"), Decimal("20000.00")))
        # 10.01% -> 20,020 > 20,000 -> TDS 10% of the whole amount
        b = self.approved_order(self.make_quotation(1000, 1000), cost=800, po_no="PO-T2")
        o = self.orc(b, rec, 1000, "10.01", approve=True)
        self.assertEqual((o.gross_amount, o.tds_percent, o.tds_amount, o.net_payable),
                         (Decimal("20020.00"), Decimal("10.00"), Decimal("2002.00"), Decimal("18018.00")))

    @override_settings(ORC_TDS_ON_EXCESS_ONLY=True)
    def test_tds_on_excess_only_option(self):
        rec = self.recipient()
        a = self.approved_order(self.make_quotation(1000, 1000), cost=700, po_no="PO-E1")   # BL 300 x 1000 x 10% = 30,000
        o = self.orc(a, rec, 1000, 10, approve=True)
        self.assertEqual((o.gross_amount, o.tds_amount), (Decimal("30000.00"), Decimal("1000.00")))   # 10% of (30,000 - 20,000)

    @override_settings(ORC_TDS_BASIS="FY_AGGREGATE")
    def test_tds_financial_year_aggregate_option(self):
        rec = self.recipient()
        a = self.approved_order(self.make_quotation(1000, 1000), cost=800, po_no="PO-F1")   # BL 200
        o1 = self.orc(a, rec, 750, 10, approve=True)                                         # 15,000 -> still under 20,000
        self.assertEqual(o1.tds_amount, Decimal("0.00"))
        b = self.approved_order(self.make_quotation(1000, 1000), cost=800, po_no="PO-F2")
        o2 = self.orc(b, rec, 750, 10, approve=True)                                         # aggregate 30,000 -> TDS 10% = 3,000
        self.assertEqual((o2.gross_amount, o2.tds_amount, o2.net_payable), (Decimal("15000.00"), Decimal("3000.00"), Decimal("12000.00")))

    @override_settings(ORC_TDS_PERCENT="10", ORC_TDS_THRESHOLD="100")
    def test_tds_threshold_is_configurable(self):
        rec = self.recipient()
        a = self.approved_order(po_no="PO-C1")
        o = self.orc(a, rec, 10, 50, approve=True)                         # 10 x 30 x 50% = 150 > 100
        self.assertEqual((o.gross_amount, o.tds_amount, o.net_payable), (Decimal("150.00"), Decimal("15.00"), Decimal("135.00")))

    def test_case_stays_open_and_red_until_orc_is_paid_then_closes(self):
        acc = self.api(self.accounts)
        order = self.approved_order(po_no="PO-CASE")
        rec = self.recipient()
        # a case with no ORC is open (not red) until goods are invoiced and paid
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["red"]), ("OPEN", False))
        o = self.orc(order, rec, 10, 10)                                     # awaiting approval -> RED + blocks closure
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["red"], s["orc_unfinished"]), ("OPEN", True, 1))
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o.id}/approve/").status_code, 200)
        o.refresh_from_db()
        self.assertEqual(o.net_payable, Decimal("30.00"))                    # 10 x 30 x 10%, no TDS (below 20,000)
        # customer side completed in full
        self.receive(order.purchase_orders.get(), 10, "C-1")
        inv = self.invoice(order, 10)
        self.assertEqual(self.api(self.accounts).post("/api/receipts/", {"tax_invoice": inv.id, "amount": str(inv.grand_total)}, format="json").status_code, 201)
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["red"], s["invoicing_complete"], Decimal(str(s["receivable_balance"]))), ("OPEN", True, True, Decimal("0")))
        self.assertEqual(Decimal(str(s["orc_balance"])), Decimal("30.00"))
        # partial ORC payment: still red; over-payment refused
        r = acc.post(f"/api/orcs/{o.id}/pay/", {"amount": "10", "mode": "UPI", "reference": "UTR1"}, format="json")
        self.assertEqual(r.status_code, 200, r.data)
        self.assertEqual(Decimal(str(r.data["balance"])), Decimal("20.00"))
        self.assertEqual(acc.post(f"/api/orcs/{o.id}/pay/", {"amount": "20.01"}, format="json").status_code, 400)
        self.assertEqual(acc.post(f"/api/orcs/{o.id}/pay/", {"amount": "0"}, format="json").status_code, 400)
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["red"]), ("OPEN", True))
        # final payment -> case closes and turns un-red
        self.assertEqual(acc.post(f"/api/orcs/{o.id}/pay/", {"amount": "20"}, format="json").status_code, 200)
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["red"], s["closed"]), ("CLOSED", False, True))
        self.assertIsNotNone(s["closed_on"])
        self.assertEqual(acc.get("/api/cases/?state=closed").data["counts"]["closed"], 1)
        self.assertEqual(acc.get("/api/cases/?state=red").data["rows"], [])
        # an approved, fully-paid ORC can no longer be cancelled
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o.id}/cancel/").status_code, 400)

    def test_case_without_orc_closes_after_invoice_and_customer_payment(self):
        order = self.approved_order(po_no="PO-NOORC")
        self.receive(order.purchase_orders.get(), 10, "N-1")
        inv = self.invoice(order, 10)
        acc = self.api(self.accounts)
        self.assertEqual(acc.get(f"/api/cases/{order.id}/").data["state"], "OPEN")      # customer has not paid
        acc.post("/api/receipts/", {"tax_invoice": inv.id, "amount": str(inv.grand_total)}, format="json")
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["red"]), ("CLOSED", False))

    def test_partially_invoiced_case_cannot_close(self):
        order = self.approved_order(po_no="PO-PART")
        self.receive(order.purchase_orders.get(), 5, "P-1")
        inv = self.invoice(order, 5)
        acc = self.api(self.accounts)
        acc.post("/api/receipts/", {"tax_invoice": inv.id, "amount": str(inv.grand_total)}, format="json")
        s = acc.get(f"/api/cases/{order.id}/").data
        self.assertEqual((s["state"], s["invoicing_complete"]), ("OPEN", False))

    def test_cancel_rules(self):
        order = self.approved_order(po_no="PO-CAN")
        rec = self.recipient()
        o = self.orc(order, rec, 10, 10, approve=True)
        self.assertEqual(self.api(self.accounts).post(f"/api/orcs/{o.id}/cancel/").status_code, 403)   # approved: Super Admin only
        self.api(self.accounts).post(f"/api/orcs/{o.id}/pay/", {"amount": "1"}, format="json")
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o.id}/cancel/").status_code, 400)       # paid: cannot cancel
        o2 = self.orc(self.approved_order(self.make_quotation(5, 100), po_no="PO-CAN2"), rec, 5, 10, approve=True)
        self.assertEqual(self.api(self.admin).post(f"/api/orcs/{o2.id}/cancel/").status_code, 200)
        self.assertEqual(self.api(self.accounts).get(f"/api/cases/{o2.order_id}/").data["red"], False)   # cancelled ORC no longer blocks

    def test_recipient_with_orcs_cannot_be_deleted(self):
        order = self.approved_order(po_no="PO-DEL")
        rec = self.recipient()
        self.orc(order, rec, 1, 10, submit=False)
        self.assertEqual(self.api(self.accounts).delete(f"/api/orc-recipients/{rec.id}/").status_code, 400)
        self.assertEqual(self.api(self.accounts).patch(f"/api/orc-recipients/{rec.id}/", {"is_active": False}, format="json").status_code, 200)
        r = self.api(self.accounts).post("/api/orcs/", {"order": order.id, "recipient": rec.id,
                                         "lines": [{"order_item": order.items.get().id, "qty": 1, "orc_percent": 10}]}, format="json")
        self.assertEqual(r.status_code, 400)                                        # inactive recipient

    def test_orc_reports_case_recipient_month_quarter_year(self):
        r1, r2 = self.recipient("Ravi", "ABCDE1234F"), self.recipient("Meena", "PQRST6789K")
        a = self.approved_order(po_no="PO-R1")
        b = self.approved_order(self.make_quotation(5, 100), po_no="PO-R2")
        o1 = self.orc(a, r1, 10, 10, approve=True)            # 30.00
        o2 = self.orc(b, r2, 5, 20, approve=True)             # 5 x 30 x 20% = 30.00
        self.api(self.accounts).post(f"/api/orcs/{o1.id}/pay/", {"amount": "10"}, format="json")
        acc = self.api(self.accounts)
        d = timezone.localdate()
        fy = fiscal_year(d)
        by_case = acc.get("/api/reports/orc/?group=case").data
        self.assertEqual({r["key"] for r in by_case["rows"]}, {a.number, b.number})
        self.assertEqual((Decimal(str(by_case["total"]["gross"])), Decimal(str(by_case["total"]["paid"])), Decimal(str(by_case["total"]["balance"]))),
                         (Decimal("60.00"), Decimal("10.00"), Decimal("50.00")))
        by_rec = acc.get("/api/reports/orc/?group=recipient").data
        self.assertEqual({r["key"]: Decimal(str(r["net"])) for r in by_rec["rows"]}, {"ABCDE1234F": Decimal("30.00"), "PQRST6789K": Decimal("30.00")})
        self.assertEqual([r["key"] for r in acc.get("/api/reports/orc/?group=month").data["rows"]], [d.strftime("%Y-%m")])
        q = ((d.month - 4) % 12) // 3 + 1
        self.assertEqual([r["key"] for r in acc.get("/api/reports/orc/?group=quarter").data["rows"]], [f"{fy} Q{q}"])
        self.assertEqual([r["key"] for r in acc.get("/api/reports/orc/?group=year").data["rows"]], [fy])
        self.assertEqual(acc.get("/api/reports/orc/?group=year&year=2001").data["rows"], [])          # filter applied
        self.assertEqual(len(acc.get(f"/api/reports/orc/?group=case&recipient={r1.id}").data["rows"]), 1)
        self.assertEqual(acc.get("/api/reports/orc/?group=bogus").status_code, 400)
        # pending / rejected ORCs are NOT in the report (only approved liability)
        self.orc(self.approved_order(self.make_quotation(2, 100), po_no="PO-R3"), r1, 2, 10)
        self.assertEqual(Decimal(str(acc.get("/api/reports/orc/?group=case").data["total"]["gross"])), Decimal("60.00"))


class MigrationRemapTests(TestCase):
    """The 0006 data step must carry in-flight orders of the old Accounts-first build into the new flow."""

    def test_remap_function(self):
        import importlib
        from django.apps import apps as django_apps
        mod = importlib.import_module("erp.migrations.0006_orc_module_and_purchase_first_flow")
        admin = User.objects.create_superuser(username="m-boss", password="pw-test-123")
        cust = Customer.objects.create(name="C")
        q = Quotation.objects.create(number="M/QT/1", customer=cust, owner=admin, status="WON")
        rev = QuotationRevision.objects.create(quotation=q, rev_no=1, created_by=admin)

        def mk(n, status, checked):
            return OrderApproval.objects.create(number=f"M/OAF/{n}", quotation=q, revision=rev, customer_po_number=f"P{n}",
                                                status=status, prepared_by=admin,
                                                purchase_checked_at=timezone.now() if checked else None)
        old_approved_for_po = mk(1, "PENDING_PURCHASE", False)    # old meaning: accounts approved, PO due
        unverified = mk(2, "PENDING_ACCOUNTS", False)
        verified = mk(3, "PENDING_ACCOUNTS", True)
        raised = mk(4, "PURCHASE_ORDER_RAISED", True)
        held_unverified = mk(5, "ON_HOLD", False)
        mod.remap_in_flight_orders(django_apps, None)
        status = lambda o: OrderApproval.objects.get(pk=o.pk).status
        self.assertEqual(status(old_approved_for_po), "APPROVED")
        self.assertEqual(status(unverified), "PENDING_PURCHASE")        # must be verified by Purchase first
        self.assertEqual(status(verified), "PENDING_ACCOUNTS")
        self.assertEqual(status(raised), "PURCHASE_ORDER_RAISED")
        self.assertEqual(status(held_unverified), "PENDING_PURCHASE")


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
