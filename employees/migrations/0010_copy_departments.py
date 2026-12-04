# Step 2 of 3: copy data. Creates the five original departments, links every
# employee and manager to the matching Department row, and removes manager
# profiles that have no user (they could not be used for anything).

from django.db import migrations

# The old fixed choices: stored value -> display name.
OLD_CHOICES = {
    "IT": "IT",
    "HR": "Human Resources",
    "Finance": "Finance",
    "Sales": "Sales",
    "Marketing": "Marketing",
}
NAME_TO_OLD_VALUE = {name: value for value, name in OLD_CHOICES.items()}


def copy_forwards(apps, schema_editor):
    Department = apps.get_model("employees", "Department")
    EmployeeProfile = apps.get_model("employees", "EmployeeProfile")
    ManagerProfile = apps.get_model("employees", "ManagerProfile")

    ManagerProfile.objects.filter(user__isnull=True).delete()

    by_name = {}
    for name in OLD_CHOICES.values():
        by_name[name], _ = Department.objects.get_or_create(name=name)

    def department_for(old_value):
        if not old_value:
            return None
        name = OLD_CHOICES.get(old_value, old_value)
        if name not in by_name:
            by_name[name], _ = Department.objects.get_or_create(name=name)
        return by_name[name]

    for model in (EmployeeProfile, ManagerProfile):
        for profile in model.objects.all():
            profile.department_new = department_for(profile.department)
            profile.save(update_fields=["department_new"])


def copy_backwards(apps, schema_editor):
    EmployeeProfile = apps.get_model("employees", "EmployeeProfile")
    ManagerProfile = apps.get_model("employees", "ManagerProfile")
    for model in (EmployeeProfile, ManagerProfile):
        for profile in model.objects.select_related("department_new"):
            if profile.department_new is None:
                profile.department = None if model is EmployeeProfile else "IT"
            else:
                name = profile.department_new.name
                profile.department = NAME_TO_OLD_VALUE.get(name, name[:50])
            profile.save(update_fields=["department"])


class Migration(migrations.Migration):

    dependencies = [
        ("employees", "0009_department"),
    ]

    operations = [
        migrations.RunPython(copy_forwards, copy_backwards),
    ]
