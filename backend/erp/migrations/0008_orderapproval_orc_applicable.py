# AURA ERP 0008 - Record ORC applicability on the Sales Order Approval Form.
# DATA SAFETY: adds one nullable-free boolean with a default of False; existing OAF rows remain unchanged in meaning.
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('erp', '0007_alter_purchaseorder_order_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='orderapproval',
            name='orc_applicable',
            field=models.BooleanField(default=False, verbose_name='ORC Applicable'),
        ),
    ]
