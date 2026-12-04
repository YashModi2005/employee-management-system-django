"""Download data as Excel (.xlsx) files. Every export respects the same
department scoping as the screens: managers only get their own department."""
from datetime import date, timedelta
from io import BytesIO

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from .models import Attendance, LeaveRequest
from .permissions import employees_visible_to, permission_required

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _local(dt):
    """Excel cannot store time zones: convert to local time without tz info."""
    return timezone.localtime(dt).replace(tzinfo=None) if dt else None


def xlsx_response(filename, sheet_title, headers, rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sheet_title
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True)

    for row in rows:
        sheet.append(row)
        for cell in sheet[sheet.max_row]:
            # A text value starting with "=" would otherwise be saved as a formula
            # (formula injection): always store text as plain text.
            if isinstance(cell.value, str):
                cell.data_type = "s"

    for index, header in enumerate(headers, start=1):
        width = max([len(str(header))] + [len(str(c.value or "")) for c in sheet[get_column_letter(index)]])
        sheet.column_dimensions[get_column_letter(index)].width = min(width + 2, 50)
    sheet.freeze_panes = "A2"

    buffer = BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


@permission_required("employees.view_employeeprofile")
def export_employees(request):
    employees = employees_visible_to(request.user).order_by("employee_no")
    rows = [
        [e.employee_no, e.user.first_name, e.user.email, str(e.department or ""), e.salary]
        for e in employees
    ]
    return xlsx_response(
        f"employees-{timezone.localdate():%Y-%m-%d}.xlsx",
        "Employees",
        ["Employee No", "Name", "Email", "Department", "Salary"],
        rows,
    )


@permission_required("employees.view_attendance")
def export_attendance(request):
    today = timezone.localdate()
    try:
        month_start = date.fromisoformat(f"{request.GET.get('month', '')}-01")
    except ValueError:
        month_start = today.replace(day=1)
    next_month = (month_start.replace(day=28) + timedelta(days=4)).replace(day=1)

    records = (
        Attendance.objects.filter(
            employee__in=employees_visible_to(request.user), date__gte=month_start, date__lt=next_month
        )
        .select_related("employee__user", "employee__department")
        .order_by("date", "employee__employee_no")
    )
    rows = [
        [
            r.date,
            r.employee.employee_no,
            r.employee.user.first_name,
            str(r.employee.department or ""),
            _local(r.check_in),
            _local(r.check_out),
            r.hours_worked,
        ]
        for r in records
    ]
    return xlsx_response(
        f"attendance-{month_start:%Y-%m}.xlsx",
        "Attendance",
        ["Date", "Employee No", "Name", "Department", "Check in", "Check out", "Hours"],
        rows,
    )


@permission_required("employees.view_leaverequest")
def export_leave(request):
    year_param = request.GET.get("year", "")
    year = int(year_param) if year_param.isdigit() else timezone.localdate().year
    requests = (
        LeaveRequest.objects.filter(employee__in=employees_visible_to(request.user), start_date__year=year)
        .select_related("employee__user", "employee__department", "leave_type", "decided_by")
        .order_by("start_date")
    )
    rows = [
        [
            r.employee.employee_no,
            r.employee.user.first_name,
            str(r.employee.department or ""),
            r.leave_type.name,
            r.start_date,
            r.end_date,
            r.days,
            r.get_status_display(),
            r.reason,
            r.decided_by.get_username() if r.decided_by else "",
            _local(r.decided_at),
            r.decision_note,
        ]
        for r in requests
    ]
    return xlsx_response(
        f"leave-{year}.xlsx",
        "Leave",
        ["Employee No", "Name", "Department", "Leave type", "From", "To", "Working days",
         "Status", "Reason", "Decided by", "Decided at", "Note"],
        rows,
    )
