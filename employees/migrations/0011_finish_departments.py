# Step 3 of 3: drop the old text columns, give the new foreign keys their final
# name ("department"), and tidy two other fields.

import decimal

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0010_copy_departments"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveField(model_name="employeeprofile", name="department"),
        migrations.RemoveField(model_name="managerprofile", name="department"),
        migrations.RenameField(model_name="employeeprofile", old_name="department_new", new_name="department"),
        migrations.RenameField(model_name="managerprofile", old_name="department_new", new_name="department"),
        migrations.AlterField(
            model_name="employeeprofile",
            name="department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="employees",
                to="employees.department",
            ),
        ),
        migrations.AlterField(
            model_name="managerprofile",
            name="department",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="managers",
                to="employees.department",
            ),
        ),
        # Every manager profile must belong to a user (empty ones were removed in 0010).
        migrations.AlterField(
            model_name="managerprofile",
            name="user",
            field=models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL),
        ),
        migrations.AlterField(
            model_name="employeeprofile",
            name="salary",
            field=models.DecimalField(decimal_places=2, default=decimal.Decimal("0.00"), max_digits=10),
        ),
        migrations.AlterModelOptions(
            name="employeeprofile",
            options={
                "permissions": [
                    ("manage_all_departments", "Can manage employees and managers in every department"),
                ]
            },
        ),
    ]
