# Accounts-first Order Approval workflow. Keeps old statuses for existing records.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("erp", "0004_branch_leavetype_paymentinstallment_customer_title_and_more")]

    def normalize_legacy_queues(apps, schema_editor):
        """Both old pending queues must return to Accounts for the new Accounts-first approval order."""
        OAF = apps.get_model("erp", "OrderApproval")
        OAF.objects.filter(status__in=("PENDING_PURCHASE", "PENDING_ACCOUNTS")).update(status="PENDING_ACCOUNTS")

    operations = [
        migrations.RunPython(normalize_legacy_queues, migrations.RunPython.noop),
        migrations.AlterField(
            model_name="orderapproval", name="status",
            field=models.CharField(choices=[
                ("DRAFT", "Draft (Sales)"), ("PENDING_ACCOUNTS", "Awaiting Accounts"),
                ("ON_HOLD", "On Hold by Accounts"), ("PENDING_PURCHASE", "Approved - Orders to Place"),
                ("PURCHASE_ORDER_RAISED", "Distributor PO Raised"), ("APPROVED", "Legacy Approved"),
                ("REJECTED", "Rejected"), ("STOPPED", "Stopped by Super Admin")],
                db_index=True, default="DRAFT", max_length=24),
        ),
        migrations.AlterField(model_name="orderapproval", name="status_before_stop",
                             field=models.CharField(blank=True, max_length=24)),
        migrations.AddField(model_name="orderapproval", name="accounts_hold_until",
                         field=models.DateField(blank=True, null=True)),
        migrations.AddField(model_name="orderapproval", name="accounts_hold_reason",
                         field=models.TextField(blank=True)),
        migrations.AddField(model_name="orderapproval", name="status_before_hold",
                         field=models.CharField(blank=True, max_length=20)),
    ]
