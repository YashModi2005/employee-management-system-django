"""Public demo mode: shared demo logins and realistic sample data.

Only active when DJANGO_DEMO_MODE=True. Never turn it on for a deployment that
holds real company data: the demo logins are published on the sign-in pages,
and rebuilding the demo deletes every account that is not a superuser.
"""
import random
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.db import transaction
from django.utils import timezone

from . import leave
from .models import Attendance, Department, EmployeeProfile, LeaveRequest, LeaveType, ManagerProfile
from .permissions import MANAGER_PERMISSION_CODENAMES, get_managers_group

# Published on purpose: anyone may use these to try the site.
DEMO_PASSWORD = "Demo@2026"

DEMO_ACCOUNTS = [
    {"role": "Admin", "username": "demo_admin", "field": "username", "login_url": "admin_login",
     "icon": "bi-gear", "blurb": "Departments, managers, every employee and company stats"},
    {"role": "Manager", "username": "demo_manager", "field": "username", "login_url": "manager_login",
     "icon": "bi-shield-check", "blurb": "Approve leave and track the IT team's attendance"},
    {"role": "Employee", "username": "DEMO001", "field": "employee_no", "login_url": "employee_login",
     "icon": "bi-person", "blurb": "Check in, apply for leave, see your balance"},
]
DEMO_USERNAMES = {a["username"] for a in DEMO_ACCOUNTS}

DEFAULT_DEPARTMENTS = ["IT", "Human Resources", "Finance", "Sales", "Marketing"]

# The demo admin is not a superuser: it gets the app's admin role through
# permissions, so it can use every screen but not Django's /admin/ site.
DEMO_ADMIN_CODENAMES = MANAGER_PERMISSION_CODENAMES + ["manage_all_departments"]

SAMPLE_MANAGERS = [
    # username, name, department (demo_manager is created separately, for IT)
    ("kabir.singh", "Kabir Singh", "Sales"),
    ("meera.nair", "Meera Nair", "Human Resources"),
    ("rohan.das", "Rohan Das", "Finance"),
]

SAMPLE_EMPLOYEES = [
    # employee_no, name, department, monthly salary
    ("E101", "Ravi Kumar", "IT", 54000),
    ("E102", "Meena Iyer", "IT", 72000),
    ("E103", "Dev Shah", "IT", 49000),
    ("E104", "Neha Joshi", "IT", 61000),
    ("E201", "Bala Rao", "Sales", 45000),
    ("E202", "Sara Khan", "Sales", 47000),
    ("E203", "Arjun Reddy", "Sales", 52000),
    ("E301", "Tara Nair", "Human Resources", 52000),
    ("E302", "Ishaan Gupta", "Human Resources", 48000),
    ("E401", "Pooja Verma", "Finance", 66000),
    ("E402", "Vikram Rao", "Finance", 70000),
    ("E501", "Ananya Bose", "Marketing", 58000),
]


def demo_mode_on():
    return getattr(settings, "DEMO_MODE", False)


def is_protected(user):
    """Demo accounts that visitors must not edit, delete or lock others out of."""
    return demo_mode_on() and user is not None and user.username in DEMO_USERNAMES


# --- Building the demo data -------------------------------------------------


def _wipe():
    """Delete everything except superusers and the reference data (departments, leave types)."""
    LeaveRequest.objects.all().delete()
    Attendance.objects.all().delete()
    User.objects.filter(is_superuser=False).delete()  # profiles go with them (CASCADE)
    Department.objects.exclude(name__in=DEFAULT_DEPARTMENTS).delete()
    try:  # unlock anyone django-axes locked out of the demo logins
        from axes.models import AccessAttempt

        AccessAttempt.objects.all().delete()
    except Exception:  # pragma: no cover - axes not installed / table missing
        pass


def _user(username, name, *, password=None):
    # example.com is reserved for examples: nothing sent there reaches a real person.
    email = name.lower().replace(" ", ".") + "@example.com"
    user = User.objects.create_user(username=username, first_name=name, email=email)
    if password:
        user.set_password(password)
    else:
        user.set_unusable_password()  # sample people who never sign in
    user.save()
    return user


def _weekdays_back(today, count):
    """The last `count` working days before today, oldest first."""
    days, current = [], today - timedelta(days=1)
    weekend = set(settings.LEAVE_WEEKEND_DAYS)
    while len(days) < count:
        if current.weekday() not in weekend:
            days.append(current)
        current -= timedelta(days=1)
    return list(reversed(days))


def _next_weekday(start):
    weekend = set(settings.LEAVE_WEEKEND_DAYS)
    while start.weekday() in weekend:
        start += timedelta(days=1)
    return start


def _span(start, working_days):
    """A date range starting on a working day and covering `working_days` working days."""
    start = _next_weekday(start)
    end, counted = start, 1
    weekend = set(settings.LEAVE_WEEKEND_DAYS)
    while counted < working_days:
        end += timedelta(days=1)
        if end.weekday() not in weekend:
            counted += 1
    return start, end


def _leave(employee, leave_type, start, days, status, decided_by=None, reason="", note=""):
    start, end = _span(start, days)
    if start.year != end.year:  # keep every request inside one calendar year
        return None
    return LeaveRequest.objects.create(
        employee=employee,
        leave_type=leave_type,
        start_date=start,
        end_date=end,
        days=leave.working_days(start, end),
        reason=reason,
        status=status,
        decided_by=decided_by,
        decided_at=timezone.now() if decided_by else None,
        decision_note=note,
    )


def _at(day, hour, minute):
    return timezone.make_aware(datetime.combine(day, time(hour, minute)))


@transaction.atomic
def build_demo(today=None):
    """Delete all non-superuser data and create a fresh, realistic demo company."""
    today = today or timezone.localdate()
    now = timezone.now()
    rng = random.Random(2026)  # same "random" data every time

    _wipe()
    departments = {name: Department.objects.get_or_create(name=name)[0] for name in DEFAULT_DEPARTMENTS}
    managers_group = get_managers_group()

    # Demo admin: app-wide admin through a permission, not a superuser.
    demo_admin = _user("demo_admin", "Aarav Mehta", password=DEMO_PASSWORD)
    demo_admin.user_permissions.set(
        Permission.objects.filter(content_type__app_label="employees", codename__in=DEMO_ADMIN_CODENAMES)
    )

    # Managers
    demo_manager = _user("demo_manager", "Ira Sharma", password=DEMO_PASSWORD)
    demo_manager.groups.add(managers_group)
    ManagerProfile.objects.create(user=demo_manager, department=departments["IT"], phone="")
    for username, name, dept in SAMPLE_MANAGERS:
        manager = _user(username, name)
        manager.groups.add(managers_group)
        ManagerProfile.objects.create(user=manager, department=departments[dept])

    # Employees
    employees = {}
    demo_user = _user("DEMO001", "Asha Patel", password=DEMO_PASSWORD)
    employees["DEMO001"] = EmployeeProfile.objects.create(
        user=demo_user, employee_no="DEMO001", department=departments["IT"], salary=Decimal("68000")
    )
    for number, name, dept, salary in SAMPLE_EMPLOYEES:
        employees[number] = EmployeeProfile.objects.create(
            user=_user(number, name), employee_no=number, department=departments[dept], salary=Decimal(salary)
        )

    # Attendance: the last 10 working days, plus this morning when it's already past check-in time.
    for day in _weekdays_back(today, 10):
        for number, employee in employees.items():
            if rng.random() < 0.9:
                check_in = _at(day, 9, rng.randint(0, 40))
                Attendance.objects.create(
                    employee=employee, date=day, check_in=check_in,
                    check_out=check_in + timedelta(hours=8, minutes=rng.randint(0, 75)),
                )
    if today.weekday() not in set(settings.LEAVE_WEEKEND_DAYS):
        for number in ["E101", "E104", "E201", "E202", "E301", "E401", "E402"]:
            check_in = _at(today, 9, rng.randint(0, 40))
            if check_in < now:
                Attendance.objects.create(employee=employees[number], date=today, check_in=check_in)

    # Leave requests in every state, so each screen has something to show.
    types = {t.name: t for t in LeaveType.objects.all()}
    casual, sick, earned = types["Casual Leave"], types["Sick Leave"], types["Earned Leave"]
    last_month = today.replace(day=1) - timedelta(days=20)
    next_week = today + timedelta(days=7 - today.weekday())  # next Monday

    _leave(employees["DEMO001"], casual, last_month, 2, "approved", demo_manager, "Family wedding", "Enjoy!")
    _leave(employees["DEMO001"], sick, last_month + timedelta(days=9), 1, "approved", demo_manager, "Fever")
    _leave(employees["DEMO001"], earned, next_week + timedelta(days=7), 3, "pending", reason="Trip home")
    _leave(employees["E102"], sick, today, 1, "approved", demo_manager, "Migraine", "Get well soon")
    _leave(employees["E103"], casual, next_week, 2, "pending", reason="Sister's wedding")
    _leave(employees["E104"], earned, next_week + timedelta(days=2), 4, "pending", reason="Vacation with family")
    _leave(employees["E101"], casual, last_month + timedelta(days=3), 1, "rejected", demo_manager,
           "Personal work", "Release week — can we move this?")
    _leave(employees["E202"], casual, next_week + timedelta(days=1), 1, "pending", reason="Bank work")
    _leave(employees["E301"], earned, last_month + timedelta(days=5), 3, "approved", demo_admin, "Holiday")
    _leave(employees["E401"], sick, next_week, 2, "pending", reason="Doctor's appointment")

    return {
        "employees": EmployeeProfile.objects.count(),
        "managers": ManagerProfile.objects.count(),
        "leave_requests": LeaveRequest.objects.count(),
        "attendance": Attendance.objects.count(),
    }
