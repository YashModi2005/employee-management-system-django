# Creates the default leave types and lets the Managers group approve leave
# and see attendance for their department.

from django.contrib.auth.management import create_permissions
from django.db import migrations

DEFAULT_LEAVE_TYPES = [
    ("Casual Leave", 12),
    ("Sick Leave", 10),
    ("Earned Leave", 15),
    ("Unpaid Leave", None),  # no limit
]
NEW_MANAGER_PERMISSIONS = ["view_leaverequest", "approve_leaverequest", "view_attendance"]


def forwards(apps, schema_editor):
    LeaveType = apps.get_model("employees", "LeaveType")
    for name, days in DEFAULT_LEAVE_TYPES:
        LeaveType.objects.get_or_create(name=name, defaults={"days_per_year": days})

    app_config = apps.get_app_config("employees")
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0, using=schema_editor.connection.alias)
    app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    group, _ = Group.objects.get_or_create(name="Managers")
    group.permissions.add(
        *Permission.objects.filter(content_type__app_label="employees", codename__in=NEW_MANAGER_PERMISSIONS)
    )


def backwards(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    group = Group.objects.filter(name="Managers").first()
    if group:
        group.permissions.remove(
            *Permission.objects.filter(content_type__app_label="employees", codename__in=NEW_MANAGER_PERMISSIONS)
        )
    # Leave types are kept: requests may already point to them.


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0013_leave_attendance"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(forwards, backwards),
    ]
