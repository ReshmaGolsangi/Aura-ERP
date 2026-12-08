# AURA ERP 0010 - Require Super Admin approval before Purchase verification for ORC-applicable OAFs.
# Additive audit fields; existing OAFs and their current workflow states are preserved.
from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("erp", "0009_orderapproval_orc_declaration"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="orderapproval",
            name="orc_approved_by",
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="orders_orc_approved", to=settings.AUTH_USER_MODEL),
        ),
        migrations.AddField(
            model_name="orderapproval",
            name="orc_approved_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="orderapproval",
            name="orc_approval_remarks",
            field=models.TextField(blank=True),
        ),
    ]
