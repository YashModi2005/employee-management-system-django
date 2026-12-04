"""Who is allowed to do what.

Roles
-----
Admin    -- any user with the `employees.manage_all_departments` permission.
            Superusers have every permission, so they are always admins. You can
            also give this permission to e.g. an HR person in /admin/.
Manager  -- a member of the "Managers" group. The group grants the
            view/add/change/delete permissions on employees; the manager's
            ManagerProfile decides which department they may act on.
Employee -- a user with an EmployeeProfile.
"""
from functools import wraps

from django.conf import settings
from django.contrib.auth.models import Group, Permission
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect

from .models import EmployeeProfile, ManagerProfile

MANAGERS_GROUP = "Managers"
MANAGER_PERMISSION_CODENAMES = [
    "view_employeeprofile",
    "add_employeeprofile",
    "change_employeeprofile",
    "delete_employeeprofile",
    "view_leaverequest",
    "approve_leaverequest",
    "view_attendance",
]
ALL_DEPARTMENTS_PERM = "employees.manage_all_departments"


def is_admin(user):
    return user.is_authenticated and user.has_perm(ALL_DEPARTMENTS_PERM)


def is_manager(user):
    return user.is_authenticated and user.groups.filter(name=MANAGERS_GROUP).exists()


def is_employee(user):
    return user.is_authenticated and EmployeeProfile.objects.filter(user=user).exists()


def get_managers_group():
    """Return the Managers group, recreating it (with its permissions) if it was deleted."""
    group, created = Group.objects.get_or_create(name=MANAGERS_GROUP)
    if created:
        group.permissions.set(
            Permission.objects.filter(
                content_type__app_label="employees", codename__in=MANAGER_PERMISSION_CODENAMES
            )
        )
    return group


def managed_department(user):
    """The department a non-admin user may act on, or None if they have none."""
    profile = ManagerProfile.objects.filter(user=user).select_related("department").first()
    return profile.department if profile else None


def employees_visible_to(user):
    """Employees an admin or manager may see and act on.

    Admins: everyone. Managers: their own department. A manager without a
    department gets a 403, never an empty list that looks like "no employees".
    """
    queryset = EmployeeProfile.objects.select_related("user", "department")
    if is_admin(user):
        return queryset
    department = managed_department(user)
    if department is None:
        raise PermissionDenied
    return queryset.filter(department=department)


def _require(check):
    """Send anonymous users to the login page; return 403 when `check` fails."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect(settings.LOGIN_URL)
            if not check(request.user):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


admin_required = _require(is_admin)
manager_required = _require(is_manager)
employee_required = _require(is_employee)


def permission_required(perm):
    """Like Django's permission_required, but 403 for logged-in users without it."""
    return _require(lambda user: user.has_perm(perm))
