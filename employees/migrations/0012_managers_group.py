# Roles move from the is_staff flag to a "Managers" group with permissions.
# Existing managers (staff users who are not superusers) are moved into the
# group and lose is_staff, so they can no longer log in to /admin/.

from django.contrib.auth.management import create_permissions
from django.db import migrations

MANAGERS_GROUP = "Managers"
MANAGER_PERMISSION_CODENAMES = [
    "view_employeeprofile",
    "add_employeeprofile",
    "change_employeeprofile",
    "delete_employeeprofile",
]


def create_managers_group(apps, schema_editor):
    # Permissions are normally created after all migrations run; create them
    # now so the group can be given them on a brand-new database.
    app_config = apps.get_app_config("employees")
    app_config.models_module = True
    create_permissions(app_config, apps=apps, verbosity=0, using=schema_editor.connection.alias)
    app_config.models_module = None

    Group = apps.get_model("auth", "Group")
    Permission = apps.get_model("auth", "Permission")
    User = apps.get_model("auth", "User")

    group, _ = Group.objects.get_or_create(name=MANAGERS_GROUP)
    group.permissions.add(
        *Permission.objects.filter(
            content_type__app_label="employees", codename__in=MANAGER_PERMISSION_CODENAMES
        )
    )

    for user in User.objects.filter(is_staff=True, is_superuser=False):
        user.groups.add(group)
        user.is_staff = False
        user.save(update_fields=["is_staff"])


def remove_managers_group(apps, schema_editor):
    Group = apps.get_model("auth", "Group")
    group = Group.objects.filter(name=MANAGERS_GROUP).first()
    if group is None:
        return
    for user in group.user_set.all():
        user.is_staff = True
        user.save(update_fields=["is_staff"])
    group.delete()


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0011_finish_departments"),
        ("auth", "0012_alter_user_first_name_max_length"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(create_managers_group, remove_managers_group),
    ]
