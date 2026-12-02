# AURA ERP 0006 - Purchase-verification-first flow + ORC module.
#
# DATA SAFETY: this migration only ADDS tables and re-labels the status of in-flight Order Approval Forms.
# No quotation, customer, product, order line, PO, invoice, receipt, stock or HR row is deleted or changed.

import datetime
import django.db.models.deletion
import erp.models
from django.conf import settings
from django.db import migrations, models


def remap_in_flight_orders(apps, schema_editor):
    """Map OAF statuses of the previous (Accounts-first) build onto the new flow.

    OLD meaning                                   -> NEW status
    PENDING_PURCHASE (Accounts-approved, PO due)  -> APPROVED (Purchase raises POs)
    PENDING_ACCOUNTS never verified by Purchase   -> PENDING_PURCHASE (Purchase must verify first)
    ON_HOLD never verified by Purchase            -> PENDING_PURCHASE (hold released)
    PENDING_ACCOUNTS already verified, PURCHASE_ORDER_RAISED, APPROVED, REJECTED, DRAFT -> unchanged
    STOPPED / ON_HOLD remember their previous status; those memories are remapped the same way.
    """
    OAF = apps.get_model("erp", "OrderApproval")
    # 1) must run first, otherwise step 2 would pick up the rows created by step 1's new meaning
    OAF.objects.filter(status="PENDING_PURCHASE").update(status="APPROVED")
    OAF.objects.filter(status="PENDING_ACCOUNTS", purchase_checked_at__isnull=True).update(status="PENDING_PURCHASE")
    OAF.objects.filter(status="ON_HOLD", purchase_checked_at__isnull=True).update(
        status="PENDING_PURCHASE", accounts_hold_until=None, accounts_hold_reason="", status_before_hold="")
    # 2) remembered "previous" statuses (STOPPED orders and remaining holds)
    for row in OAF.objects.filter(status="STOPPED").exclude(status_before_stop=""):
        prev = row.status_before_stop
        if prev == "PENDING_PURCHASE":
            row.status_before_stop = "APPROVED"
        elif prev in ("PENDING_ACCOUNTS", "ON_HOLD") and row.purchase_checked_at is None:
            row.status_before_stop = "PENDING_PURCHASE"
        row.save(update_fields=["status_before_stop"])


class Migration(migrations.Migration):

    dependencies = [
        ('erp', '0005_accounts_first_oaf_workflow'),
    ]

    operations = [
        migrations.RunPython(remap_in_flight_orders, migrations.RunPython.noop),
        migrations.CreateModel(
            name='OrcRecipient',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('name', models.CharField(max_length=200)),
                ('pan', models.CharField(max_length=10, unique=True, validators=[erp.models.validate_pan], verbose_name='PAN')),
                ('phone', models.CharField(blank=True, max_length=30)),
                ('email', models.EmailField(blank=True, max_length=254)),
                ('address', models.TextField(blank=True)),
                ('bank_name', models.CharField(blank=True, max_length=100)),
                ('bank_account', models.CharField(blank=True, max_length=40, verbose_name='Bank account no.')),
                ('bank_ifsc', models.CharField(blank=True, max_length=15, verbose_name='IFSC')),
                ('is_active', models.BooleanField(default=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
            ],
            options={
                'ordering': ['name'],
            },
        ),
        migrations.AlterField(
            model_name='orderapproval',
            name='status',
            field=models.CharField(choices=[('DRAFT', 'Draft (Sales)'), ('PENDING_PURCHASE', 'Awaiting Purchase Verification'), ('PENDING_ACCOUNTS', 'Awaiting Accounts Approval'), ('ON_HOLD', 'On Hold by Accounts'), ('APPROVED', 'Approved - Distributor POs to be raised'), ('PURCHASE_ORDER_RAISED', 'Distributor PO(s) Raised'), ('REJECTED', 'Rejected'), ('STOPPED', 'Stopped by Super Admin')], db_index=True, default='DRAFT', max_length=24),
        ),
        migrations.CreateModel(
            name='Orc',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('number', models.CharField(editable=False, max_length=40, unique=True)),
                ('status', models.CharField(choices=[('DRAFT', 'Draft'), ('PENDING_APPROVAL', 'Awaiting Super Admin approval'), ('APPROVED', 'Approved'), ('REJECTED', 'Rejected'), ('CANCELLED', 'Cancelled')], db_index=True, default='DRAFT', max_length=20)),
                ('remarks', models.TextField(blank=True)),
                ('gross_amount', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('tds_percent', models.DecimalField(decimal_places=2, default=0, max_digits=5)),
                ('tds_amount', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('net_payable', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('submitted_at', models.DateTimeField(blank=True, null=True)),
                ('approved_at', models.DateTimeField(blank=True, null=True)),
                ('rejection_reason', models.CharField(blank=True, max_length=300)),
                ('approved_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='orcs_approved', to=settings.AUTH_USER_MODEL)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='orcs_created', to=settings.AUTH_USER_MODEL)),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='orcs', to='erp.orderapproval')),
                ('recipient', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='orcs', to='erp.orcrecipient')),
            ],
            options={
                'ordering': ['-created_at'],
            },
        ),
        migrations.CreateModel(
            name='OrcLine',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('qty', models.DecimalField(decimal_places=2, max_digits=10)),
                ('bl_rate', models.DecimalField(decimal_places=2, max_digits=12, verbose_name='AURA BL per unit')),
                ('orc_percent', models.DecimalField(decimal_places=2, max_digits=5, verbose_name='ORC % of BL')),
                ('orc', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='lines', to='erp.orc')),
                ('order_item', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='orc_lines', to='erp.orderapprovalitem')),
            ],
        ),
        migrations.CreateModel(
            name='OrcPayment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount', models.DecimalField(decimal_places=2, max_digits=14)),
                ('paid_on', models.DateField(default=datetime.date.today)),
                ('mode', models.CharField(choices=[('NEFT/RTGS', 'NEFT/RTGS'), ('UPI', 'UPI'), ('CHEQUE', 'Cheque'), ('CASH', 'Cash'), ('CARD', 'Card')], default='NEFT/RTGS', max_length=12)),
                ('reference', models.CharField(blank=True, max_length=80, verbose_name='UTR / Cheque no.')),
                ('remarks', models.CharField(blank=True, max_length=200)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ('orc', models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, related_name='payments', to='erp.orc')),
            ],
            options={
                'ordering': ['-paid_on', '-id'],
            },
        ),
    ]
