# Adds the Purchase preparation stage before Super Admin ORC approval.
from django.db import migrations, models


def route_existing_pending_orc_to_purchase(apps, schema_editor):
    """Old pending ORC declarations must be re-prepared by Purchase under the new permissions."""
    OrderApproval = apps.get_model("erp", "OrderApproval")
    pending = OrderApproval.objects.filter(status="PENDING_ORC_APPROVAL", orc_applicable=True)
    for order in pending.iterator():
        declaration = dict(order.orc_declaration or {})
        # Old UI allowed Sales to enter distributor and purchase-price data. Discard it
        # so Purchase must re-select and verify those values under the new role split.
        declaration["lines"] = [
            {key: line.get(key) for key in ("order_item", "qty", "orc_amount")}
            for line in (declaration.get("lines") or [])
        ]
        for key in ("purchase_prepared_by", "purchase_prepared_at"):
            declaration.pop(key, None)
        order.status = "PENDING_ORC_PURCHASE"
        order.orc_declaration = declaration
        order.save(update_fields=["status", "orc_declaration"])


def restore_pending_orc_approval(apps, schema_editor):
    OrderApproval = apps.get_model("erp", "OrderApproval")
    OrderApproval.objects.filter(status="PENDING_ORC_PURCHASE", orc_applicable=True).update(status="PENDING_ORC_APPROVAL")


class Migration(migrations.Migration):

    dependencies = [
        ("erp", "0007_alter_purchaseorder_order_and_more"),
    ]

    operations = [
        migrations.AlterField(
            model_name="orderapproval",
            name="status",
            field=models.CharField(
                choices=[
                    ("DRAFT", "Draft (Sales)"),
                    ("PENDING_ORC_PURCHASE", "Awaiting Purchase ORC Preparation"),
                    ("PENDING_ORC_APPROVAL", "Awaiting Super Admin ORC Approval"),
                    ("PENDING_PURCHASE", "Awaiting Purchase Verification"),
                    ("PENDING_ACCOUNTS", "Awaiting Accounts Approval"),
                    ("ON_HOLD", "On Hold by Accounts"),
                    ("APPROVED", "Approved - Distributor POs to be raised"),
                    ("PURCHASE_ORDER_RAISED", "Distributor PO(s) Raised"),
                    ("REJECTED", "Rejected"),
                    ("STOPPED", "Stopped by Super Admin"),
                ],
                db_index=True,
                default="DRAFT",
                max_length=24,
            ),
        ),
        migrations.RunPython(route_existing_pending_orc_to_purchase, restore_pending_orc_approval),
    ]
