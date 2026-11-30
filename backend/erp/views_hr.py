"""HR module API: employees, branches, departments, attendance, leave, payroll, promotions, reviews, documents,
and the HRM dashboard. Access: Super Admin and HR role."""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework import viewsets
from rest_framework.decorators import action, api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .models import (Attendance, Branch, Department, Employee, EmployeeDocument, LeaveApplication, LeaveType,
                     Payroll, PerformanceReview, Promotion, money)
from .permissions import roles
from .serializers import (AttendanceSerializer, BranchSerializer, DepartmentSerializer, EmployeeDocumentSerializer,
                          EmployeeSerializer, LeaveApplicationSerializer, LeaveTypeSerializer, PayrollSerializer,
                          PerformanceReviewSerializer, PromotionSerializer)

HR = roles("HR")
ACTIVE = ("ACTIVE", "NOTICE")


class EmployeeViewSet(viewsets.ModelViewSet):
    """HR employee master; historical employee rows are retained (use status RELIEVED, do not delete)."""
    queryset = Employee.objects.select_related("reporting_manager", "user").all()
    serializer_class = EmployeeSerializer
    permission_classes = [HR]


class BranchViewSet(viewsets.ModelViewSet):
    queryset = Branch.objects.all()
    serializer_class = BranchSerializer
    permission_classes = [HR]


class DepartmentViewSet(viewsets.ModelViewSet):
    queryset = Department.objects.select_related("branch")
    serializer_class = DepartmentSerializer
    permission_classes = [HR]


class AttendanceViewSet(viewsets.ModelViewSet):
    serializer_class = AttendanceSerializer
    permission_classes = [HR]

    def get_queryset(self):
        qs = Attendance.objects.select_related("employee")
        q = self.request.query_params
        if q.get("date"):
            qs = qs.filter(date=q["date"])
        if q.get("month"):                       # YYYY-MM
            qs = qs.filter(date__year=q["month"][:4], date__month=q["month"][5:7])
        if q.get("employee"):
            qs = qs.filter(employee_id=q["employee"])
        return qs

    @action(detail=False, methods=["post"])
    def bulk(self, request):
        """Mark every active employee (who has no entry yet) for a date. Body: {date, status}."""
        day = request.data.get("date") or timezone.localdate().isoformat()
        status = request.data.get("status") or "PRESENT"
        if status not in dict(Attendance.STATUS):
            raise ValidationError("Invalid status.")
        made = 0
        for e in Employee.objects.filter(status__in=ACTIVE):
            _, created = Attendance.objects.get_or_create(employee=e, date=day, defaults={"status": status})
            made += created
        return Response({"created": made})


class LeaveTypeViewSet(viewsets.ModelViewSet):
    queryset = LeaveType.objects.all()
    serializer_class = LeaveTypeSerializer
    permission_classes = [HR]


class LeaveApplicationViewSet(viewsets.ModelViewSet):
    serializer_class = LeaveApplicationSerializer
    permission_classes = [HR]

    def get_queryset(self):
        return LeaveApplication.objects.select_related("employee", "leave_type")

    @action(detail=True, methods=["post"])
    @transaction.atomic
    def approve(self, request, pk=None):
        """Approve and mark the days as LEAVE in the attendance register."""
        lv = self.get_object()
        if lv.status != "PENDING":
            raise ValidationError("Already decided.")
        lv.status, lv.decided_by, lv.decided_at = "APPROVED", request.user, timezone.now()
        lv.save()
        for n in range(lv.days):
            Attendance.objects.update_or_create(employee=lv.employee, date=lv.from_date + timedelta(days=n),
                                                defaults={"status": "LEAVE", "notes": f"{lv.leave_type.name} (approved)"})
        return Response(self.get_serializer(lv).data)

    @action(detail=True, methods=["post"])
    def reject(self, request, pk=None):
        lv = self.get_object()
        if lv.status != "PENDING":
            raise ValidationError("Already decided.")
        lv.status, lv.decided_by, lv.decided_at = "REJECTED", request.user, timezone.now()
        lv.save()
        return Response(self.get_serializer(lv).data)


def _unpaid_days(emp, year, month):
    """Unpaid days in a month = ABSENT days + half-days/2 + days of approved UNPAID leave types."""
    first = date(year, month, 1)
    last = (date(year + (month == 12), (month % 12) + 1, 1) - timedelta(days=1))
    att = Attendance.objects.filter(employee=emp, date__range=(first, last))
    days = Decimal(att.filter(status="ABSENT").count()) + Decimal(att.filter(status="HALF").count()) / 2
    for lv in LeaveApplication.objects.filter(employee=emp, status="APPROVED", leave_type__is_paid=False,
                                              from_date__lte=last, to_date__gte=first):
        days += (min(lv.to_date, last) - max(lv.from_date, first)).days + 1
    return days


class PayrollViewSet(viewsets.ModelViewSet):
    serializer_class = PayrollSerializer
    permission_classes = [HR]

    def get_queryset(self):
        qs = Payroll.objects.select_related("employee")
        return qs.filter(month=self.request.query_params["month"]) if self.request.query_params.get("month") else qs

    @action(detail=False, methods=["post"])
    def generate(self, request):
        """Create draft payroll for every active employee with a salary. Deduction = salary/30 x unpaid days."""
        month = request.data.get("month") or timezone.localdate().strftime("%Y-%m")
        try:
            y, m = int(month[:4]), int(month[5:7])
            assert 1 <= m <= 12
        except Exception:
            raise ValidationError("Month must look like 2026-11.")
        made = 0
        for e in Employee.objects.filter(status__in=ACTIVE, salary__isnull=False):
            if Payroll.objects.filter(employee=e, month=month).exists():
                continue
            unpaid = _unpaid_days(e, y, m)
            ded = money(e.salary / 30 * unpaid)
            Payroll.objects.create(employee=e, month=month, basic=e.salary, deductions=ded, unpaid_leave_days=unpaid,
                                   net_pay=e.salary - ded)
            made += 1
        return Response({"created": made})

    @action(detail=True, methods=["post"])
    def process(self, request, pk=None):
        p = self.get_object()
        if p.status != "DRAFT":
            raise ValidationError("Only draft payroll can be processed.")
        p.status = "PROCESSED"
        p.save(update_fields=["status"])
        return Response(self.get_serializer(p).data)

    @action(detail=True, methods=["post"])
    def mark_paid(self, request, pk=None):
        p = self.get_object()
        if p.status == "PAID":
            raise ValidationError("Already paid.")
        p.status, p.paid_on = "PAID", timezone.localdate()
        p.save(update_fields=["status", "paid_on"])
        return Response(self.get_serializer(p).data)


class PromotionViewSet(viewsets.ModelViewSet):
    queryset = Promotion.objects.select_related("employee")
    serializer_class = PromotionSerializer
    permission_classes = [HR]

    @transaction.atomic
    def perform_create(self, serializer):
        """Recording a promotion also updates the employee's current designation / salary."""
        emp = serializer.validated_data["employee"]
        promo = serializer.save(from_designation=serializer.validated_data.get("from_designation") or emp.designation)
        emp.designation = promo.to_designation
        if promo.new_salary:
            emp.salary = promo.new_salary
        emp.save()


class PerformanceReviewViewSet(viewsets.ModelViewSet):
    queryset = PerformanceReview.objects.select_related("employee")
    serializer_class = PerformanceReviewSerializer
    permission_classes = [HR]


class EmployeeDocumentViewSet(viewsets.ModelViewSet):
    queryset = EmployeeDocument.objects.select_related("employee")
    serializer_class = EmployeeDocumentSerializer
    permission_classes = [HR]


@api_view(["GET"])
@permission_classes([HR])
def hr_dashboard(request):
    """Cards + lists for the HRM dashboard."""
    today = timezone.localdate()
    active = Employee.objects.filter(status__in=ACTIVE)
    total = active.count()
    att_today = Attendance.objects.filter(date=today)
    present = att_today.filter(status__in=("PRESENT", "HALF")).count()
    on_leave_qs = LeaveApplication.objects.filter(status="APPROVED", from_date__lte=today, to_date__gte=today).select_related("employee", "leave_type")
    marked_ids = att_today.values_list("employee_id", flat=True)
    missing = active.exclude(pk__in=marked_ids).exclude(pk__in=on_leave_qs.values_list("employee_id", flat=True))
    dist = Counter(active.values_list("department", flat=True))
    year_start = date(today.year, 1, 1)
    return Response({
        "total_employees": total,
        "present_today": present,
        "attendance_rate": round(present / total * 100, 1) if total else 0,
        "absent_today": att_today.filter(status="ABSENT").count(),
        "on_leave": on_leave_qs.count(),
        "pending_leave_approvals": LeaveApplication.objects.filter(status="PENDING").count(),
        "branches": Branch.objects.filter(is_active=True).count(),
        "departments": Department.objects.filter(is_active=True).count(),
        "promotions_this_year": Promotion.objects.filter(effective_date__gte=year_start).count(),
        "terminations_this_month": Employee.objects.filter(
            Q(status="RELIEVED") & (Q(relieving_date__year=today.year, relieving_date__month=today.month))).count(),
        "department_distribution": [{"department": k or "Unassigned", "count": v} for k, v in dist.most_common()],
        "employees_on_leave": [{"name": f"{l.employee.first_name} {l.employee.last_name}".strip(), "staff_id": l.employee.staff_id,
                                "leave_type": l.leave_type.name, "days": l.days} for l in on_leave_qs],
        "missing_attendance": [{"name": f"{e.first_name} {e.last_name}".strip(), "staff_id": e.staff_id} for e in missing[:50]],
        "expiring_documents": [{"employee": d.employee.staff_id, "title": d.title, "expiry_date": d.expiry_date}
                               for d in EmployeeDocument.objects.filter(expiry_date__range=(today, today + timedelta(days=30))).select_related("employee")],
    })
