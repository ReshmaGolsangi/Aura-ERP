"""API routes. Everything is served under /api/ (see config/urls.py)."""
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView

from . import views, views_hr, views_orc as orcv, views_workflow as wf

router = DefaultRouter()
# --- masters / sales (existing) ---
router.register("users", views.UserViewSet)
router.register("customers", views.CustomerViewSet)
router.register("products", views.ProductViewSet)
router.register("targets", views.TargetViewSet)
router.register("quotations", views.QuotationViewSet, basename="quotation")
router.register("proformas", views.ProformaViewSet, basename="proforma")
router.register("receipts", views.ReceiptViewSet, basename="receipt")
# --- purchase ---
router.register("distributors", views.DistributorViewSet)
router.register("distributor-products", views.DistributorProductViewSet, basename="distributorproduct")
router.register("purchase-orders", views.PurchaseOrderViewSet)
router.register("distributor-invoices", wf.DistributorInvoiceViewSet, basename="distributorinvoice")
# --- order approval / accounts ---
router.register("orders", wf.OrderApprovalViewSet, basename="order")
router.register("tax-invoices", wf.TaxInvoiceViewSet, basename="taxinvoice")
# --- ORC (commission) ---
router.register("orc-recipients", orcv.OrcRecipientViewSet, basename="orcrecipient")
router.register("orcs", orcv.OrcViewSet, basename="orc")
router.register("reminder-logs", wf.ReminderLogViewSet, basename="reminderlog")
# --- HR ---
router.register("employees", views_hr.EmployeeViewSet, basename="employee")
router.register("branches", views_hr.BranchViewSet)
router.register("departments", views_hr.DepartmentViewSet)
router.register("attendance", views_hr.AttendanceViewSet, basename="attendance")
router.register("leave-types", views_hr.LeaveTypeViewSet)
router.register("leaves", views_hr.LeaveApplicationViewSet, basename="leave")
router.register("payroll", views_hr.PayrollViewSet, basename="payroll")
router.register("promotions", views_hr.PromotionViewSet)
router.register("performance", views_hr.PerformanceReviewViewSet)
router.register("employee-documents", views_hr.EmployeeDocumentViewSet)

urlpatterns = [
    path("auth/token/", TokenObtainPairView.as_view()),
    path("me/", views.me),
    path("funnel/", views.funnel),
    path("dashboard/", views.dashboard),
    path("hr/dashboard/", views_hr.hr_dashboard),
    path("accounts/dashboard/", wf.accounts_dashboard),
    path("pending-invoices/", wf.pending_invoices),
    path("invoice-queue/", wf.invoice_queue),
    path("cases/", orcv.cases),
    path("cases/<int:pk>/", orcv.case_detail),
    path("reports/orc/", orcv.report_orc),
    path("stock/", wf.stock_levels),
    path("stock/ledger/", wf.stock_ledger),
    path("stock/adjust/", wf.stock_adjust),
    path("reminders/run/", wf.run_reminders_now),
    path("reports/gst/", wf.report_gst),
    path("reports/profit/", wf.report_profit),
    path("reports/receivables/", wf.report_receivables),
    path("", include(router.urls)),
]
