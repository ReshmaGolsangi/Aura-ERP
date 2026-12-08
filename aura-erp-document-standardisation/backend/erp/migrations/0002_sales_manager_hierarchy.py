# Adds the Sales Manager hierarchy while preserving all existing staff records.
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("erp", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="user",
            name="role",
            field=models.CharField(
                choices=[("ADMIN", "Admin"), ("SALES_MANAGER", "Sales Manager"), ("SALES", "Sales Executive")],
                default="SALES",
                max_length=16,
            ),
        ),
        migrations.AddField(
            model_name="user",
            name="sales_manager",
            field=models.ForeignKey(
                blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL,
                related_name="sales_executives", to="erp.user",
                limit_choices_to={"role": "SALES_MANAGER"},
                help_text="Assign only for Sales Executives. Sales Managers have no manager.",
            ),
        ),
    ]
