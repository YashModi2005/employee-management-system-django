from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import leave
from .forms import LeaveDecisionForm, LeaveRequestForm
from .models import EmployeeProfile, LeaveRequest
from .permissions import employee_required, employees_visible_to, permission_required

APPROVE_PERM = "employees.approve_leaverequest"


def _own_profile(user):
    return EmployeeProfile.objects.select_related("user", "department").get(user=user)


# --- Employee ---------------------------------------------------------------


@employee_required
def my_leave(request):
    employee = _own_profile(request.user)
    year = timezone.localdate().year
    requests = employee.leave_requests.select_related("leave_type", "decided_by")
    return render(request, "leave/my_leave.html", {
        "year": year,
        "balances": leave.balances(employee, year),
        "requests": requests,
        "today": timezone.localdate(),
    })


@employee_required
def apply_leave(request):
    employee = _own_profile(request.user)
    form = LeaveRequestForm(request.POST or None, employee=employee)
    if request.method == "POST" and form.is_valid():
        leave_request = form.save()
        leave.notify_submitted(leave_request, request)
        messages.success(request, f"Leave request sent for {leave_request.days} working day(s).")
        return redirect("leave_my")
    return render(request, "object_form.html", {
        "form": form,
        "title": "Apply for Leave",
        "cancel_url": reverse("leave_my"),
    })


@require_POST
@employee_required
def cancel_leave(request, pk):
    leave_request = get_object_or_404(LeaveRequest, pk=pk, employee__user=request.user)
    today = timezone.localdate()
    can_cancel = leave_request.status == LeaveRequest.Status.PENDING or (
        leave_request.status == LeaveRequest.Status.APPROVED and leave_request.start_date > today
    )
    if not can_cancel:
        messages.error(request, "Only pending requests, or approved leave that hasn't started yet, can be cancelled.")
    else:
        leave_request.status = LeaveRequest.Status.CANCELLED
        leave_request.save(update_fields=["status"])
        messages.success(request, "Leave request cancelled.")
    return redirect("leave_my")


# --- Manager / admin --------------------------------------------------------


@permission_required(APPROVE_PERM)
def manage_leave(request):
    employees = employees_visible_to(request.user)
    scoped = LeaveRequest.objects.filter(employee__in=employees).select_related(
        "employee__user", "employee__department", "leave_type", "decided_by"
    )
    pending = scoped.filter(status=LeaveRequest.Status.PENDING).order_by("start_date")
    history = Paginator(scoped.exclude(status=LeaveRequest.Status.PENDING), 25).get_page(request.GET.get("page"))
    return render(request, "leave/manage_leave.html", {"pending": pending, "history": history})


@require_POST
@permission_required(APPROVE_PERM)
def decide_leave(request, pk):
    leave_request = get_object_or_404(
        LeaveRequest.objects.select_related("employee__user", "leave_type"),
        pk=pk,
        employee__in=employees_visible_to(request.user),
    )
    form = LeaveDecisionForm(request.POST)
    if leave_request.status != LeaveRequest.Status.PENDING:
        messages.error(request, "This request has already been decided or cancelled.")
        return redirect("leave_manage")
    if not form.is_valid():
        messages.error(request, "Please choose Approve or Reject.")
        return redirect("leave_manage")

    if form.cleaned_data["decision"] == "approve":
        # Check again: the allowance may have changed, or other leave been approved, since the request was made.
        available = leave.days_available(
            leave_request.employee, leave_request.leave_type, leave_request.start_date.year, count_pending=False
        )
        if available is not None and leave_request.days > available:
            messages.error(
                request,
                f"Cannot approve: {leave_request.employee.user.first_name} only has {max(available, 0)} "
                f"day(s) of {leave_request.leave_type} left.",
            )
            return redirect("leave_manage")
        leave_request.status = LeaveRequest.Status.APPROVED
    else:
        leave_request.status = LeaveRequest.Status.REJECTED

    leave_request.decided_by = request.user
    leave_request.decided_at = timezone.now()
    leave_request.decision_note = form.cleaned_data["note"]
    leave_request.save(update_fields=["status", "decided_by", "decided_at", "decision_note"])
    leave.notify_decided(leave_request, request)
    messages.success(
        request,
        f"{leave_request.employee.user.first_name}'s leave {leave_request.get_status_display().lower()}.",
    )
    return redirect("leave_manage")
