# Generated for the HR employee master foundation.
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [('erp', '0002_sales_manager_hierarchy')]
    operations = [
        migrations.CreateModel(
            name='Employee',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('staff_id', models.CharField(db_index=True, editable=False, max_length=20, unique=True)),
                ('first_name', models.CharField(max_length=100)), ('last_name', models.CharField(blank=True, max_length=100)),
                ('email', models.EmailField(blank=True, max_length=254)), ('phone', models.CharField(blank=True, max_length=20)),
                ('department', models.CharField(blank=True, db_index=True, max_length=100)),
                ('designation', models.CharField(blank=True, max_length=100)),
                ('joining_date', models.DateField(blank=True, null=True)),
                ('salary', models.DecimalField(blank=True, decimal_places=2, max_digits=12, null=True)),
                ('target_amount', models.DecimalField(blank=True, decimal_places=2, max_digits=14, null=True)),
                ('status', models.CharField(choices=[('ACTIVE', 'Active'), ('NOTICE', 'Notice Period'), ('RELIEVED', 'Relieved'), ('INACTIVE', 'Inactive')], db_index=True, default='ACTIVE', max_length=12)),
                ('resignation_date', models.DateField(blank=True, null=True)),
                ('notice_period_days', models.PositiveIntegerField(blank=True, null=True)),
                ('relieving_date', models.DateField(blank=True, null=True)),
                ('notes', models.TextField(blank=True)), ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('reporting_manager', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='direct_reports', to='erp.employee')),
                ('user', models.OneToOneField(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='employee_profile', to='erp.user')),
            ], options={'ordering': ['staff_id']},
        ),
    ]
