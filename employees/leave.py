"""Leave rules: counting working days, balances, and email notifications."""
import logging
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.db.models import Sum
from django.urls import reverse

from .models import LeaveRequest, LeaveType, ManagerProfile

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = [LeaveRequest.Status.PENDING, LeaveRequest.Status.APPROVED]


def working_days(start, end):
    """Number of days from start to end (inclusive) that are not weekend days."""
    weekend = set(settings.LEAVE_WEEKEND_DAYS)
    days = 0
    current = start
    while current <= end:
        if current.weekday() not in weekend:
            days += 1
        current += timedelta(days=1)
    return days


def _days_in_year(employee, leave_type, year, statuses, exclude_pk=None):
    queryset = LeaveRequest.objects.filter(
        employee=employee, leave_type=leave_type, start_date__year=year, status__in=statuses
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.aggregate(total=Sum("days"))["total"] or 0


def balances(employee, year):
    """One row per leave type: allowance, approved (used), pending, and remaining days."""
    rows = []
    for leave_type in LeaveType.objects.all():
        used = _days_in_year(employee, leave_type, year, [LeaveRequest.Status.APPROVED])
        pending = _days_in_year(employee, leave_type, year, [LeaveRequest.Status.PENDING])
        allowance = leave_type.days_per_year
        rows.append({
            "leave_type": leave_type,
            "allowance": allowance,
            "used": used,
            "pending": pending,
            "remaining": None if allowance is None else max(allowance - used - pending, 0),
        })
    return rows


def days_available(employee, leave_type, year, *, count_pending, exclude_pk=None):
    """Days still available, or None when the leave type has no limit."""
    if leave_type.days_per_year is None:
        return None
    statuses = ACTIVE_STATUSES if count_pending else [LeaveRequest.Status.APPROVED]
    taken = _days_in_year(employee, leave_type, year, statuses, exclude_pk=exclude_pk)
    return leave_type.days_per_year - taken


def overlapping_requests(employee, start, end, exclude_pk=None):
    queryset = LeaveRequest.objects.filter(
        employee=employee, status__in=ACTIVE_STATUSES, start_date__lte=end, end_date__gte=start
    )
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset


# --- Notifications -----------------------------------------------------------


def _send(subject, body, recipients):
    """Send after the database transaction commits; never break the page if email fails."""
    recipients = [r for r in recipients if r]
    if not recipients:
        return

    def deliver():
        try:
            send_mail(subject, body, None, recipients)
        except Exception:  # SMTP down, bad address, ...
            logger.exception("Could not send email %r to %s", subject, recipients)

    transaction.on_commit(deliver)


def notify_submitted(leave_request, http_request):
    employee = leave_request.employee
    managers = ManagerProfile.objects.filter(department=employee.department).select_related("user")
    link = http_request.build_absolute_uri(reverse("leave_manage"))
    _send(
        f"Leave request from {employee.user.first_name} ({employee.employee_no})",
        (
            f"{employee.user.first_name} ({employee.employee_no}) asked for {leave_request.leave_type}:\n"
            f"{leave_request.start_date:%d %b %Y} to {leave_request.end_date:%d %b %Y} "
            f"({leave_request.days} working day(s)).\n\n"
            f"Reason: {leave_request.reason or '-'}\n\n"
            f"Review it here: {link}\n"
        ),
        [m.user.email for m in managers],
    )


def notify_decided(leave_request, http_request):
    link = http_request.build_absolute_uri(reverse("leave_my"))
    note = f"\nNote from your manager: {leave_request.decision_note}\n" if leave_request.decision_note else ""
    _send(
        f"Your leave request was {leave_request.get_status_display().lower()}",
        (
            f"Your {leave_request.leave_type} request for {leave_request.start_date:%d %b %Y} to "
            f"{leave_request.end_date:%d %b %Y} was {leave_request.get_status_display().lower()}.\n"
            f"{note}\nSee all your requests: {link}\n"
        ),
        [leave_request.employee.user.email],
    )
