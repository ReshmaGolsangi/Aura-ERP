# AURA ERP 0009 - Store the Sales ORC declaration against its OAF.
# Additive only: existing OAFs receive an empty declaration and existing records are preserved.
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("erp", "0008_orderapproval_orc_applicable")]
    operations = [
        migrations.AddField(
            model_name="orderapproval",
            name="orc_declaration",
            field=models.JSONField(blank=True, default=dict),
        ),
    ]
