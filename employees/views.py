from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import DatabaseError, connection
from django.db.models import Avg, Count, ProtectedError, Q
from django.contrib.auth import views as auth_views
from django.http import Http404, HttpResponse, JsonResponse
from django.utils.crypto import constant_time_compare
from django.utils.http import url_has_allowed_host_and_scheme
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import demo, leave
from .forms import DepartmentForm, EmployeeForm, ManagerForm
from .models import Department, EmployeeProfile, LeaveRequest, ManagerProfile
from .permissions import (
    MANAGERS_GROUP,
    admin_required,
    employee_required,
    employees_visible_to,
    is_admin,
    is_employee,
    is_manager,
    managed_department,
    manager_required,
    permission_required,
)

REMEMBER_ME_SECONDS = 7 * 24 * 60 * 60  # 7 days


def _dashboard_url_name(user):
    return "admin_dashboard" if is_admin(user) else "manager_dashboard"


def csrf_failure(request, reason=""):
    """Friendly page for an expired form (settings.CSRF_FAILURE_VIEW), instead of Django's plain one."""
    return render(request, "403_csrf.html", status=403)


def _demo_refusal(request):
    """Shown when a visitor tries to edit, delete or re-password a shared demo account."""
    messages.error(request, "Demo accounts are shared with every visitor, so they can't be changed or deleted.")
    back = request.META.get("HTTP_REFERER", "")
    if back and url_has_allowed_host_and_scheme(back, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return redirect(back)
    return redirect("role_select")


class DemoSafePasswordChangeView(auth_views.PasswordChangeView):
    """Django's password change, except shared demo accounts keep their published password."""

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated and demo.is_protected(request.user):
            return _demo_refusal(request)
        return super().dispatch(request, *args, **kwargs)


def reset_demo(request):
    """Daily demo rebuild, called by Vercel Cron with "Authorization: Bearer <CRON_SECRET>"."""
    secret = settings.CRON_SECRET
    if not demo.demo_mode_on() or not secret:
        raise Http404
    if not constant_time_compare(request.headers.get("Authorization", ""), f"Bearer {secret}"):
        return HttpResponse("unauthorized", status=401, content_type="text/plain")
    return JsonResponse({"status": "ok", **demo.build_demo()})


def _render_form(request, form, title, cancel_url):
    return render(request, "object_form.html", {"form": form, "title": title, "cancel_url": cancel_url})


# --- Public pages / authentication -----------------------------------------


@never_cache
def role_select(request):
    return render(request, "role_select.html")


@never_cache
def demo_page(request):
    """Pick a role to explore the public demo (only exists when demo mode is on)."""
    if not demo.demo_mode_on():
        raise Http404
    return render(request, "demo.html")


# Exempt from CSRF on purpose: a visitor may click a demo button on a page the
# browser restored from history, whose CSRF token is already stale (signing in
# rotates it). The only thing this can do is sign someone into a *public* demo
# account, which is harmless, and it does not exist unless demo mode is on.
@csrf_exempt
@require_POST
def demo_enter(request, role):
    """One-click sign-in as a public demo role (admin, manager or employee)."""
    if not demo.demo_mode_on():
        raise Http404
    account = next((a for a in demo.DEMO_ACCOUNTS if a["role"].lower() == role), None)
    if account is None:
        raise Http404
    user = User.objects.filter(username=account["username"], is_active=True).first()
    if user is None:
        messages.error(request, "The demo is being refreshed. Please try again in a minute.")
        return redirect("demo")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session.set_expiry(0)  # ends when the browser closes
    return redirect({"Admin": "admin_dashboard", "Manager": "manager_dashboard"}.get(account["role"], "employee_dashboard"))


def health_check(request):
    """For Docker / load balancers: 200 if the app and database respond, else 503."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
    except DatabaseError:
        return HttpResponse("database unavailable", status=503, content_type="text/plain")
    return HttpResponse("ok", content_type="text/plain")


def _login_view(request, *, template, username_field, cookie_name, role_check, error, success_url):
    remembered_username = request.COOKIES.get(cookie_name, "")

    if request.method == "POST":
        username = request.POST.get(username_field, "").strip()
        password = request.POST.get("password", "")
        remember_me = bool(request.POST.get("remember_me"))

        user = authenticate(request, username=username, password=password)
        if user is not None and role_check(user):
            login(request, user)
            # Session lasts 7 days with "remember me", otherwise until the browser closes.
            request.session.set_expiry(REMEMBER_ME_SECONDS if remember_me else 0)

            response = redirect(success_url)
            if remember_me:
                # Only the username is remembered, to pre-fill the login form.
                response.set_cookie(
                    cookie_name,
                    username,
                    max_age=REMEMBER_ME_SECONDS,
                    httponly=True,
                    samesite="Lax",
                    secure=not settings.DEBUG,
                )
            else:
                response.delete_cookie(cookie_name)
            return response

        messages.error(request, error)
        remembered_username = username

    return render(request, template, {"remembered_username": remembered_username})


@never_cache
def admin_login(request):
    return _login_view(
        request,
        template="admin_login.html",
        username_field="username",
        cookie_name="admin_username",
        role_check=is_admin,
        error="Invalid credentials or not an admin.",
        success_url="admin_dashboard",
    )


@never_cache
def manager_login(request):
    return _login_view(
        request,
        template="manager_login.html",
        username_field="username",
        cookie_name="manager_username",
        role_check=is_manager,
        error="Invalid credentials or not a manager.",
        success_url="manager_dashboard",
    )


@never_cache
def employee_login(request):
    return _login_view(
        request,
        template="employee_login.html",
        username_field="employee_no",
        cookie_name="employee_no",
        role_check=is_employee,
        error="Invalid credentials or not an employee.",
        success_url="employee_dashboard",
    )


@require_POST
def user_logout(request):
    logout(request)
    messages.info(request, "Logged out.")
    return redirect("role_select")


# --- Employee ---------------------------------------------------------------


def _search_and_paginate(request, employees):
    """Filter employees by the ?q= search box and split them into pages of 25."""
    query = request.GET.get("q", "").strip()
    if query:
        employees = employees.filter(
            Q(employee_no__icontains=query)
            | Q(user__first_name__icontains=query)
            | Q(user__email__icontains=query)
        )
    return query, Paginator(employees, 25).get_page(request.GET.get("page"))


def _pending_leave_count(user):
    return LeaveRequest.objects.filter(
        employee__in=employees_visible_to(user), status=LeaveRequest.Status.PENDING
    ).count()


@employee_required
def employee_dashboard(request):
    profile = EmployeeProfile.objects.select_related("user", "department").get(user=request.user)
    today = timezone.localdate()
    return render(request, "employee_dashboard.html", {
        "profile": profile,
        "today_record": profile.attendance.filter(date=today).first(),
        "balances": leave.balances(profile, today.year),
        "year": today.year,
    })


# --- Manager ----------------------------------------------------------------


@manager_required
def manager_dashboard(request):
    department = managed_department(request.user)
    if department is None:
        messages.error(request, "You have no department yet. Ask the admin to assign you one.")
        return redirect("role_select")

    employees = (
        EmployeeProfile.objects.filter(department=department)
        .select_related("user", "department")
        .order_by("employee_no")
    )
    avg_salary = employees.aggregate(avg=Avg("salary"))["avg"] or 0
    query, page = _search_and_paginate(request, employees)

    return render(request, "manager_dashboard.html", {
        "employees": page,
        "query": query,
        "manager_dept": department,
        "total_employees": employees.count(),
        "avg_salary": round(avg_salary, 2),
        "pending_leave": _pending_leave_count(request.user),
    })


# --- Employee management (admin or manager) --------------------------------


@permission_required("employees.add_employeeprofile")
def add_employee(request):
    fixed_department = None
    if not is_admin(request.user):
        fixed_department = managed_department(request.user)
        if fixed_department is None:
            raise PermissionDenied

    form = EmployeeForm(request.POST or None, fixed_department=fixed_department)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Employee added successfully.")
        return redirect(_dashboard_url_name(request.user))

    return _render_form(request, form, "Add Employee", reverse(_dashboard_url_name(request.user)))


@permission_required("employees.change_employeeprofile")
def edit_employee(request, emp_id):
    employee = get_object_or_404(employees_visible_to(request.user), pk=emp_id)
    if demo.is_protected(employee.user):
        return _demo_refusal(request)
    fixed_department = None if is_admin(request.user) else employee.department

    form = EmployeeForm(request.POST or None, instance=employee, fixed_department=fixed_department)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Employee updated successfully.")
        return redirect(_dashboard_url_name(request.user))

    return _render_form(request, form, "Edit Employee", reverse(_dashboard_url_name(request.user)))


@permission_required("employees.delete_employeeprofile")
def delete_employee(request, emp_id):
    employee = get_object_or_404(employees_visible_to(request.user), pk=emp_id)
    if demo.is_protected(employee.user):
        return _demo_refusal(request)

    if request.method == "POST":
        # Deleting the user also deletes the profile (on_delete=CASCADE).
        employee.user.delete()
        messages.success(request, "Employee deleted successfully.")
        return redirect(_dashboard_url_name(request.user))

    return render(request, "confirm_delete.html", {
        "object_label": f"{employee.user.first_name} ({employee.employee_no})",
        "warning": "This also deletes their login account and cannot be undone.",
        "cancel_url": reverse(_dashboard_url_name(request.user)),
    })


# --- Admin ------------------------------------------------------------------


@admin_required
def admin_dashboard(request):
    employees = EmployeeProfile.objects.select_related("user", "department").order_by("employee_no")
    query, page = _search_and_paginate(request, employees)
    managers = (
        User.objects.filter(groups__name=MANAGERS_GROUP)
        .select_related("managerprofile__department")
        .order_by("username")
    )

    manager_names = {}
    for profile in ManagerProfile.objects.select_related("user").exclude(department=None):
        manager_names.setdefault(profile.department_id, []).append(
            profile.user.first_name or profile.user.username
        )

    departments = Department.objects.annotate(
        total=Count("employees"), avg_salary=Avg("employees__salary")
    )
    dept_summary = [
        {
            "id": d.id,
            "department": d.name,
            "total": d.total,
            "avg_salary": round(d.avg_salary or 0, 2),
            "manager": ", ".join(manager_names.get(d.id, [])) or "N/A",
        }
        for d in departments
    ]
    unassigned = EmployeeProfile.objects.filter(department=None).aggregate(
        total=Count("id"), avg_salary=Avg("salary")
    )
    if unassigned["total"]:
        dept_summary.append({
            "id": None,
            "department": "Unassigned",
            "total": unassigned["total"],
            "avg_salary": round(unassigned["avg_salary"] or 0, 2),
            "manager": "N/A",
        })

    return render(request, "admin_dashboard.html", {
        "employees": page,
        "query": query,
        "pending_leave": _pending_leave_count(request.user),
        "total_employees": employees.count(),
        "total_departments": len(departments),
        "managers": managers,
        "dept_summary": dept_summary,
        # Rendered with |json_script in the template (safe against script injection).
        "dept_chart": [
            {"department": d["department"], "total": d["total"], "manager": d["manager"]}
            for d in dept_summary
        ],
    })


@admin_required
def add_manager(request):
    form = ManagerForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        messages.success(request, f"Manager {user.username} added successfully.")
        return redirect("admin_dashboard")
    return _render_form(request, form, "Add Manager", reverse("admin_dashboard"))


@admin_required
def edit_manager(request, manager_id):
    manager = get_object_or_404(User, id=manager_id, groups__name=MANAGERS_GROUP)
    if demo.is_protected(manager):
        return _demo_refusal(request)
    form = ManagerForm(request.POST or None, instance=manager)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Manager updated successfully.")
        return redirect("admin_dashboard")
    return _render_form(request, form, "Edit Manager", reverse("admin_dashboard"))


@admin_required
def delete_manager(request, manager_id):
    manager = get_object_or_404(User, id=manager_id, groups__name=MANAGERS_GROUP)
    if demo.is_protected(manager):
        return _demo_refusal(request)
    if request.method == "POST":
        manager.delete()
        messages.success(request, "Manager deleted successfully.")
        return redirect("admin_dashboard")
    return render(request, "confirm_delete.html", {
        "object_label": f"manager {manager.username}",
        "warning": "This also deletes their login account and cannot be undone.",
        "cancel_url": reverse("admin_dashboard"),
    })


@admin_required
def add_department(request):
    form = DepartmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        department = form.save()
        messages.success(request, f"Department {department.name} added.")
        return redirect("admin_dashboard")
    return _render_form(request, form, "Add Department", reverse("admin_dashboard"))


@admin_required
def edit_department(request, dept_id):
    department = get_object_or_404(Department, pk=dept_id)
    form = DepartmentForm(request.POST or None, instance=department)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Department renamed.")
        return redirect("admin_dashboard")
    return _render_form(request, form, "Rename Department", reverse("admin_dashboard"))


@admin_required
def delete_department(request, dept_id):
    department = get_object_or_404(Department, pk=dept_id)
    if request.method == "POST":
        try:
            department.delete()
        except ProtectedError:
            messages.error(
                request,
                f"{department.name} still has employees or managers. Move them to another department first.",
            )
        else:
            messages.success(request, f"Department {department.name} deleted.")
        return redirect("admin_dashboard")
    return render(request, "confirm_delete.html", {
        "object_label": f"department {department.name}",
        "warning": "A department can only be deleted when no employees or managers are in it.",
        "cancel_url": reverse("admin_dashboard"),
    })
