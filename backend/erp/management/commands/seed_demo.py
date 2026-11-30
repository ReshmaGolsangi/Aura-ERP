"""Create DEMO data so every workflow can be tested in 10 minutes (users for each role, products, customer,
distributor, a WON quotation, branches/departments/leave types).  Safe to run again; skips what exists.
NEVER run this on your live database - use a separate test copy (see TESTING_CHECKLIST.md)."""
from django.core.management.base import BaseCommand

from erp.models import (Branch, Customer, Department, Distributor, DistributorProduct, Employee, LeaveType,
                        NumberSequence, Product, Quotation, QuotationItem, QuotationRevision, User)

PASSWORD = "Aura@12345"
USERS = [("demo_admin", "ADMIN"), ("demo_manager", "SALES_MANAGER"), ("demo_sales", "SALES"),
         ("demo_purchase", "PURCHASE_MANAGER"), ("demo_accounts", "ACCOUNTS"), ("demo_hr", "HR")]


class Command(BaseCommand):
    help = "Create demo users, masters and one WON quotation for testing."

    def handle(self, *a, **o):
        mgr = None
        for name, role in USERS:
            u, new = User.objects.get_or_create(username=name, defaults=dict(role=role, email=f"{name}@example.com", is_staff=role == "ADMIN"))
            if new:
                u.set_password(PASSWORD); u.save()
            if role == "SALES_MANAGER":
                mgr = u
        User.objects.filter(username="demo_sales", sales_manager__isnull=True).update(sales_manager=mgr)

        cust, _ = Customer.objects.get_or_create(name="Demo Customer Pvt Ltd", defaults=dict(
            title="Mr.", contact_person="Rahul Sharma", email="customer@example.com", phone="9999999999",
            gstin="27AAAAA0000A1Z5", address="1 Demo Street", city="Pune", state="Maharashtra"))
        dist, _ = Distributor.objects.get_or_create(name="Demo Distributor Ltd", defaults=dict(
            title="Ms.", contact_person="Anita Rao", email="distributor@example.com", phone="8888888888",
            gstin="29BBBBB0000B1Z5", address="2 Supply Road", state="Karnataka"))
        prods = []
        for code, name, price, cost in (("LAP-001", "Business Laptop 14in", 60000, 52000), ("SW-LIC", "Software Licence (annual)", 12000, 9000)):
            p, _ = Product.objects.get_or_create(code=code, defaults=dict(name=name, unit_price=price, hsn_sac="8471", gst_percent=18))
            DistributorProduct.objects.get_or_create(distributor=dist, product=p, defaults=dict(cost_price=cost))
            prods.append(p)

        sales = User.objects.get(username="demo_sales")
        if not Quotation.objects.filter(customer=cust, owner=sales).exists():
            q = Quotation.objects.create(number=NumberSequence.next("QUO", "QT"), customer=cust, owner=sales, status="WON")
            rev = QuotationRevision.objects.create(quotation=q, rev_no=1, created_by=sales, subject="Laptops and licences for Pune office")
            for p, qty in zip(prods, (5, 5)):
                QuotationItem.objects.create(revision=rev, product=p, description=p.name, hsn_sac=p.hsn_sac, qty=qty,
                                             rate=p.unit_price, gst_percent=18)
            rev.recompute()

        b, _ = Branch.objects.get_or_create(name="Main Office", defaults=dict(city="Pune"))
        for d in ("Sales & Marketing", "Operations", "Accounts"):
            Department.objects.get_or_create(name=d, branch=b)
        for n, days, paid in (("Annual Leave", 18, True), ("Sick Leave", 12, True), ("Unpaid Leave", 0, False)):
            LeaveType.objects.get_or_create(name=n, defaults=dict(days_per_year=days, is_paid=paid))
        if not Employee.objects.exists():
            Employee.objects.create(first_name="Demo", last_name="Employee", department="Operations", designation="Executive",
                                    branch="Main Office", salary=30000, status="ACTIVE")
        self.stdout.write(self.style.SUCCESS("Demo data ready. Logins (password for all: %s): %s" % (PASSWORD, ", ".join(n for n, _ in USERS))))
