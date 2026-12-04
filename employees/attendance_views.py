from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .models import Attendance, Department, EmployeeProfile, LeaveRequest
from .permissions import employee_required, employees_visible_to, is_admin, permission_required

VIEW_ATTENDANCE_PERM = "employees.view_attendance"


def _redirect_back(request):
    """Return to the page the button was on (dashboard or attendance page)."""
    target = request.POST.get("next")
    return redirect(target if target in {"employee_dashboard", "attendance_my"} else "attendance_my")


# --- Employee ---------------------------------------------------------------


@employee_required
def my_attendance(request):
    employee = EmployeeProfile.objects.get(user=request.user)
    today = timezone.localdate()
    records = employee.attendance.filter(date__gte=today - timedelta(days=30))
    return render(request, "attendance/my_attendance.html", {
        "today_record": records.filter(date=today).first(),
        "records": records,
    })


@require_POST
@employee_required
def check_in(request):
    employee = EmployeeProfile.objects.get(user=request.user)
    now = timezone.now()
    try:
        _, created = Attendance.objects.get_or_create(
            employee=employee, date=timezone.localdate(now), defaults={"check_in": now}
        )
    except IntegrityError:  # two clicks at the same moment
        created = False
    if created:
        messages.success(request, f"Checked in at {timezone.localtime(now):%H:%M}.")
    else:
        messages.info(request, "You have already checked in today.")
    return _redirect_back(request)


@require_POST
@employee_required
def check_out(request):
    record = Attendance.objects.filter(employee__user=request.user, date=timezone.localdate()).first()
    if record is None:
        messages.error(request, "Check in first.")
    elif record.check_out is not None:
        messages.info(request, f"You already checked out at {timezone.localtime(record.check_out):%H:%M}.")
    else:
        record.check_out = timezone.now()
        record.save(update_fields=["check_out"])
        messages.success(request, f"Checked out. You worked {record.hours_worked} hours today.")
    return _redirect_back(request)


# --- Manager / admin --------------------------------------------------------


def _parse_date(value, default):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return default


@permission_required(VIEW_ATTENDANCE_PERM)
def team_attendance(request):
    today = timezone.localdate()
    day = _parse_date(request.GET.get("date"), today)

    employees = employees_visible_to(request.user).order_by("employee_no")
    departments = None
    selected_department = None
    if is_admin(request.user):
        departments = Department.objects.all()
        selected_department = request.GET.get("department") or ""
        if selected_department.isdigit():
            employees = employees.filter(department_id=int(selected_department))

    records = {a.employee_id: a for a in Attendance.objects.filter(date=day, employee__in=employees)}
    on_leave = {
        lr.employee_id: lr
        for lr in LeaveRequest.objects.filter(
            employee__in=employees,
            status=LeaveRequest.Status.APPROVED,
            start_date__lte=day,
            end_date__gte=day,
        ).select_related("leave_type")
    }
    is_weekend = day.weekday() in settings.LEAVE_WEEKEND_DAYS

    rows = []
    counts = {"present": 0, "on_leave": 0, "absent": 0}
    for employee in employees:
        record = records.get(employee.id)
        if record:
            status = "Present"
            counts["present"] += 1
        elif employee.id in on_leave:
            status = f"On leave ({on_leave[employee.id].leave_type})"
            counts["on_leave"] += 1
        elif is_weekend:
            status = "Weekend"
        elif day > today:
            status = "—"
        else:
            status = "Absent"
            counts["absent"] += 1
        rows.append({"employee": employee, "record": record, "status": status})

    return render(request, "attendance/team_attendance.html", {
        "day": day,
        "previous_day": day - timedelta(days=1),
        "next_day": day + timedelta(days=1),
        "rows": rows,
        "counts": counts,
        "departments": departments,
        "selected_department": selected_department,
    })
