import re
import tempfile
from decimal import Decimal
from io import StringIO
from pathlib import Path

from django.contrib.auth.models import Group, Permission, User
from django.core import mail
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse

from .models import Attendance, Department, EmployeeProfile, LeaveRequest, LeaveType, ManagerProfile
from .permissions import MANAGERS_GROUP, get_managers_group

STRONG_PASSWORD = "Tr1cky-Horse-Battery"


class BaseTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.it, _ = Department.objects.get_or_create(name="IT")
        cls.hr, _ = Department.objects.get_or_create(name="Human Resources")

        cls.admin = User.objects.create_superuser("boss", "boss@example.com", STRONG_PASSWORD)

        managers = get_managers_group()
        cls.it_manager = User.objects.create_user("it_mgr", password=STRONG_PASSWORD, first_name="Ira")
        cls.it_manager.groups.add(managers)
        ManagerProfile.objects.create(user=cls.it_manager, department=cls.it)
        cls.hr_manager = User.objects.create_user("hr_mgr", password=STRONG_PASSWORD, first_name="Hari")
        cls.hr_manager.groups.add(managers)
        ManagerProfile.objects.create(user=cls.hr_manager, department=cls.hr)

        cls.it_emp_user = User.objects.create_user("E100", password=STRONG_PASSWORD, first_name="Asha")
        cls.it_emp = EmployeeProfile.objects.create(
            user=cls.it_emp_user, employee_no="E100", salary=Decimal("50000"), department=cls.it
        )
        cls.hr_emp_user = User.objects.create_user("E200", password=STRONG_PASSWORD, first_name="Bala")
        cls.hr_emp = EmployeeProfile.objects.create(
            user=cls.hr_emp_user, employee_no="E200", salary=Decimal("40000"), department=cls.hr
        )

    def login_as(self, user):
        # Name the backend explicitly: django-axes is listed first in
        # AUTHENTICATION_BACKENDS and does not load users itself.
        self.client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")

    def employee_post_data(self, **overrides):
        data = {
            "employee_no": "E100",
            "name": "Asha",
            "email": "",
            "department": str(self.it.pk),
            "salary": "50000",
            "password": "",
            "confirm": "",
        }
        data.update(overrides)
        return data


class MigrationResultTests(TestCase):
    """The migrations themselves run when the test database is created."""

    def test_no_default_admin_is_created(self):
        self.assertFalse(User.objects.filter(username="admin").exists())

    def test_original_departments_exist(self):
        names = set(Department.objects.values_list("name", flat=True))
        self.assertTrue({"IT", "Human Resources", "Finance", "Sales", "Marketing"} <= names)

    def test_managers_group_has_employee_permissions(self):
        group = Group.objects.get(name=MANAGERS_GROUP)
        codenames = set(group.permissions.values_list("codename", flat=True))
        self.assertEqual(
            codenames,
            {
                "view_employeeprofile", "add_employeeprofile", "change_employeeprofile", "delete_employeeprofile",
                "view_leaverequest", "approve_leaverequest", "view_attendance",
            },
        )

    def test_default_leave_types_exist(self):
        self.assertEqual(LeaveType.objects.get(name="Casual Leave").days_per_year, 12)
        self.assertIsNone(LeaveType.objects.get(name="Unpaid Leave").days_per_year)


class RemovedRoutesTests(TestCase):
    def test_debug_and_public_registration_pages_are_gone(self):
        for url in ["/cookies/", "/manager/register/", "/employee/register/", "/add_manager11/"]:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)


class AnonymousAccessTests(BaseTestCase):
    def test_anonymous_cannot_edit_employee(self):
        url = reverse("edit_employee", args=[self.it_emp.pk])
        response = self.client.post(url, self.employee_post_data(salary="999999"))
        self.assertRedirects(response, reverse("role_select"), fetch_redirect_response=False)
        self.it_emp.refresh_from_db()
        self.assertEqual(self.it_emp.salary, Decimal("50000"))

    def test_anonymous_cannot_add_manager(self):
        response = self.client.post(reverse("add_manager"), {
            "username": "intruder", "name": "X", "department": str(self.it.pk),
            "password": STRONG_PASSWORD, "confirm": STRONG_PASSWORD,
        })
        self.assertEqual(response.status_code, 302)
        self.assertFalse(User.objects.filter(username="intruder").exists())

    def test_anonymous_cannot_see_dashboards(self):
        for name in ["admin_dashboard", "manager_dashboard", "employee_dashboard"]:
            with self.subTest(name=name):
                response = self.client.get(reverse(name))
                self.assertRedirects(response, reverse("role_select"), fetch_redirect_response=False)


class RoleAccessTests(BaseTestCase):
    def test_employee_cannot_open_admin_dashboard(self):
        self.login_as(self.it_emp_user)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)

    def test_manager_cannot_open_admin_dashboard(self):
        self.login_as(self.it_manager)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)

    def test_employee_cannot_edit_employees(self):
        self.login_as(self.it_emp_user)
        url = reverse("edit_employee", args=[self.it_emp.pk])
        self.assertEqual(self.client.post(url, self.employee_post_data(salary="1")).status_code, 403)

    def test_manager_cannot_open_employee_dashboard(self):
        self.login_as(self.it_manager)
        self.assertEqual(self.client.get(reverse("employee_dashboard")).status_code, 403)

    def test_managers_are_not_staff_and_cannot_use_django_admin(self):
        self.assertFalse(self.it_manager.is_staff)
        self.login_as(self.it_manager)
        response = self.client.get("/admin/")
        self.assertEqual(response.status_code, 302)
        self.assertIn("/admin/login/", response["Location"])

    def test_admin_dashboard_loads_for_admin(self):
        self.login_as(self.admin)
        response = self.client.get(reverse("admin_dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="dept-chart-data"')

    def test_non_superuser_with_all_departments_permission_is_admin(self):
        hr_lead = User.objects.create_user("hr_lead", password=STRONG_PASSWORD)
        hr_lead.user_permissions.add(Permission.objects.get(codename="manage_all_departments"))
        self.login_as(hr_lead)
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 200)


class ManagerScopeTests(BaseTestCase):
    def setUp(self):
        self.login_as(self.it_manager)

    def test_manager_only_sees_own_department(self):
        response = self.client.get(reverse("manager_dashboard"))
        self.assertContains(response, "E100")
        self.assertNotContains(response, "E200")

    def test_manager_can_edit_own_department_employee_without_changing_number(self):
        # Regression: editing used to fail with "Employee number already used".
        url = reverse("edit_employee", args=[self.it_emp.pk])
        response = self.client.post(url, self.employee_post_data(salary="55000"))
        self.assertRedirects(response, reverse("manager_dashboard"), fetch_redirect_response=False)
        self.it_emp.refresh_from_db()
        self.assertEqual(self.it_emp.salary, Decimal("55000"))

    def test_manager_cannot_move_employee_to_another_department(self):
        url = reverse("edit_employee", args=[self.it_emp.pk])
        self.client.post(url, self.employee_post_data(department=str(self.hr.pk)))
        self.it_emp.refresh_from_db()
        self.assertEqual(self.it_emp.department, self.it)

    def test_manager_cannot_edit_other_department_employee(self):
        url = reverse("edit_employee", args=[self.hr_emp.pk])
        response = self.client.post(url, self.employee_post_data(employee_no="E200", salary="1"))
        self.assertEqual(response.status_code, 404)
        self.hr_emp.refresh_from_db()
        self.assertEqual(self.hr_emp.salary, Decimal("40000"))

    def test_manager_cannot_delete_other_department_employee(self):
        response = self.client.post(reverse("delete_employee", args=[self.hr_emp.pk]))
        self.assertEqual(response.status_code, 404)
        self.assertTrue(EmployeeProfile.objects.filter(pk=self.hr_emp.pk).exists())

    def test_manager_adds_employee_into_own_department(self):
        response = self.client.post(reverse("add_employee"), self.employee_post_data(
            employee_no="E300", name="Chitra", department=str(self.hr.pk),
            password=STRONG_PASSWORD, confirm=STRONG_PASSWORD,
        ))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(EmployeeProfile.objects.get(employee_no="E300").department, self.it)

    def test_weak_password_is_rejected(self):
        self.client.post(reverse("add_employee"), self.employee_post_data(
            employee_no="E301", name="Dev", password="123456", confirm="123456",
        ))
        self.assertFalse(EmployeeProfile.objects.filter(employee_no="E301").exists())

    def test_manager_removed_from_group_loses_access(self):
        self.it_manager.groups.clear()
        self.assertEqual(self.client.get(reverse("manager_dashboard")).status_code, 403)
        url = reverse("edit_employee", args=[self.it_emp.pk])
        self.assertEqual(self.client.post(url, self.employee_post_data(salary="1")).status_code, 403)

    def test_manager_cannot_manage_departments(self):
        response = self.client.post(reverse("add_department"), {"name": "Legal"})
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Department.objects.filter(name="Legal").exists())


class AdminActionsTests(BaseTestCase):
    def setUp(self):
        self.login_as(self.admin)

    def test_changing_employee_number_keeps_login_in_sync(self):
        url = reverse("edit_employee", args=[self.it_emp.pk])
        self.client.post(url, self.employee_post_data(employee_no="E101"))
        self.it_emp_user.refresh_from_db()
        self.assertEqual(self.it_emp_user.username, "E101")

    def test_admin_can_move_employee_to_another_department(self):
        url = reverse("edit_employee", args=[self.it_emp.pk])
        self.client.post(url, self.employee_post_data(department=str(self.hr.pk)))
        self.it_emp.refresh_from_db()
        self.assertEqual(self.it_emp.department, self.hr)

    def test_admin_add_manager_puts_user_in_group_without_staff(self):
        response = self.client.post(reverse("add_manager"), {
            "username": "fin_mgr", "name": "Farah", "email": "",
            "department": str(Department.objects.get(name="Finance").pk),
            "phone": "", "password": STRONG_PASSWORD, "confirm": STRONG_PASSWORD,
        })
        self.assertRedirects(response, reverse("admin_dashboard"), fetch_redirect_response=False)
        user = User.objects.get(username="fin_mgr")
        self.assertFalse(user.is_staff)
        self.assertTrue(user.groups.filter(name=MANAGERS_GROUP).exists())
        self.assertEqual(user.managerprofile.department.name, "Finance")

    def test_admin_adds_and_renames_department(self):
        self.client.post(reverse("add_department"), {"name": "Legal"})
        legal = Department.objects.get(name="Legal")
        self.client.post(reverse("edit_department", args=[legal.pk]), {"name": "Legal & Compliance"})
        legal.refresh_from_db()
        self.assertEqual(legal.name, "Legal & Compliance")

    def test_duplicate_department_name_is_rejected(self):
        response = self.client.post(reverse("add_department"), {"name": "it"})
        self.assertEqual(response.status_code, 200)  # form shown again with an error
        self.assertEqual(Department.objects.filter(name__iexact="it").count(), 1)

    def test_department_with_employees_cannot_be_deleted(self):
        response = self.client.post(reverse("delete_department", args=[self.it.pk]))
        self.assertRedirects(response, reverse("admin_dashboard"), fetch_redirect_response=False)
        self.assertTrue(Department.objects.filter(pk=self.it.pk).exists())

    def test_empty_department_can_be_deleted(self):
        empty = Department.objects.create(name="Temporary")
        self.client.post(reverse("delete_department", args=[empty.pk]))
        self.assertFalse(Department.objects.filter(pk=empty.pk).exists())


class LoginLogoutTests(BaseTestCase):
    def test_employee_login_works(self):
        response = self.client.post(reverse("employee_login"), {"employee_no": "E100", "password": STRONG_PASSWORD})
        self.assertRedirects(response, reverse("employee_dashboard"), fetch_redirect_response=False)

    def test_manager_login_works(self):
        response = self.client.post(reverse("manager_login"), {"username": "it_mgr", "password": STRONG_PASSWORD})
        self.assertRedirects(response, reverse("manager_dashboard"), fetch_redirect_response=False)

    def test_manager_cannot_log_in_on_employee_page(self):
        response = self.client.post(reverse("employee_login"), {"employee_no": "it_mgr", "password": STRONG_PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_logout_requires_post(self):
        self.login_as(self.it_emp_user)
        self.assertEqual(self.client.get(reverse("logout")).status_code, 405)
        self.client.post(reverse("logout"))
        self.assertNotIn("_auth_user_id", self.client.session)


class PasswordResetTests(BaseTestCase):
    def setUp(self):
        self.it_emp_user.email = "asha@example.com"
        self.it_emp_user.save()

    def test_reset_email_is_sent_to_known_address(self):
        response = self.client.post(reverse("password_reset"), {"email": "asha@example.com"})
        self.assertRedirects(response, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["asha@example.com"])
        self.assertIn("E100", mail.outbox[0].body)

    def test_unknown_address_sends_nothing_but_looks_the_same(self):
        response = self.client.post(reverse("password_reset"), {"email": "nobody@example.com"})
        self.assertRedirects(response, reverse("password_reset_done"), fetch_redirect_response=False)
        self.assertEqual(len(mail.outbox), 0)

    def test_full_reset_flow_sets_new_password(self):
        self.client.post(reverse("password_reset"), {"email": "asha@example.com"})
        link = re.search(r"https?://[^/]+(/password-reset/\S+/)", mail.outbox[0].body).group(1)
        # Django redirects the token URL to a "set-password" URL kept in the session.
        response = self.client.get(link, follow=True)
        self.assertTrue(response.context["validlink"])
        new_password = "Another-Strong-Pass-42"
        response = self.client.post(
            response.redirect_chain[-1][0],
            {"new_password1": new_password, "new_password2": new_password},
        )
        self.assertRedirects(response, reverse("password_reset_complete"), fetch_redirect_response=False)
        self.it_emp_user.refresh_from_db()
        self.assertTrue(self.it_emp_user.check_password(new_password))


class PasswordChangeTests(BaseTestCase):
    def test_change_password_requires_login(self):
        response = self.client.get(reverse("password_change"))
        self.assertEqual(response.status_code, 302)

    def test_logged_in_user_can_change_password(self):
        self.login_as(self.it_emp_user)
        new_password = "Brand-New-Secret-77"
        response = self.client.post(reverse("password_change"), {
            "old_password": STRONG_PASSWORD, "new_password1": new_password, "new_password2": new_password,
        })
        self.assertRedirects(response, reverse("password_change_done"), fetch_redirect_response=False)
        self.it_emp_user.refresh_from_db()
        self.assertTrue(self.it_emp_user.check_password(new_password))


class OperationsTests(BaseTestCase):
    def test_health_check(self):
        response = self.client.get(reverse("health_check"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"ok")

    def test_backup_writes_file_that_can_be_restored(self):
        with tempfile.TemporaryDirectory() as tmp:
            call_command("backup", dir=tmp, stdout=StringIO())
            backups = list(Path(tmp).glob("ems-*.json.gz"))
            self.assertEqual(len(backups), 1)
            # Restoring into the same database must succeed and keep the data.
            call_command("loaddata", str(backups[0]), verbosity=0)
        self.assertTrue(EmployeeProfile.objects.filter(employee_no="E100").exists())
        self.assertTrue(User.objects.get(username="it_mgr").groups.filter(name=MANAGERS_GROUP).exists())

    def test_backup_prunes_old_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            for stamp in ["20200101-000000", "20200102-000000", "20200103-000000"]:
                (Path(tmp) / f"ems-{stamp}.json.gz").write_bytes(b"")
            call_command("backup", dir=tmp, keep=2, stdout=StringIO())
            names = sorted(p.name for p in Path(tmp).glob("ems-*.json.gz"))
            self.assertEqual(len(names), 2)
            self.assertNotIn("ems-20200101-000000.json.gz", names)
            self.assertNotIn("ems-20200102-000000.json.gz", names)


# --- Phase 4: leave, attendance, export, search ------------------------------

from datetime import date, datetime, timedelta  # noqa: E402
from io import BytesIO  # noqa: E402
from unittest import mock  # noqa: E402

from django.test import override_settings  # noqa: E402
from django.utils import timezone  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from . import leave as leave_rules  # noqa: E402

# A fixed "today" so the tests never depend on the real date: Wednesday 10 June 2026.
TODAY = date(2026, 6, 10)
NOW = timezone.make_aware(datetime(2026, 6, 10, 9, 30))


def next_weekday(start, weekday):
    return start + timedelta(days=(weekday - start.weekday()) % 7)


@mock.patch("django.utils.timezone.localdate", lambda *a, **k: TODAY)
class LeaveRulesTests(BaseTestCase):
    def setUp(self):
        self.casual = LeaveType.objects.get(name="Casual Leave")

    def test_working_days_skip_weekends(self):
        monday = next_weekday(TODAY, 0)
        self.assertEqual(leave_rules.working_days(monday, monday + timedelta(days=6)), 5)

    @override_settings(LEAVE_WEEKEND_DAYS=[6])
    def test_six_day_week_is_configurable(self):
        monday = next_weekday(TODAY, 0)
        self.assertEqual(leave_rules.working_days(monday, monday + timedelta(days=6)), 6)

    def test_balance_counts_approved_and_pending(self):
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual, start_date=TODAY,
                                    end_date=TODAY, days=3, status="approved")
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual, start_date=TODAY,
                                    end_date=TODAY, days=2, status="pending")
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual, start_date=TODAY,
                                    end_date=TODAY, days=4, status="rejected")
        row = next(b for b in leave_rules.balances(self.it_emp, 2026) if b["leave_type"] == self.casual)
        self.assertEqual((row["used"], row["pending"], row["remaining"]), (3, 2, 7))


@mock.patch("django.utils.timezone.localdate", lambda *a, **k: TODAY)
class LeaveFlowTests(BaseTestCase):
    def setUp(self):
        self.casual = LeaveType.objects.get(name="Casual Leave")
        self.monday = next_weekday(TODAY + timedelta(days=7), 0)
        self.it_manager.email = "ira@example.com"
        self.it_manager.save()
        self.it_emp_user.email = "asha@example.com"
        self.it_emp_user.save()

    def apply(self, start, end, leave_type=None, **extra):
        self.login_as(self.it_emp_user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse("leave_apply"), {
                "leave_type": str((leave_type or self.casual).pk),
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "reason": "Family function",
                **extra,
            })

    def test_employee_applies_and_manager_is_emailed(self):
        response = self.apply(self.monday, self.monday + timedelta(days=4))
        self.assertRedirects(response, reverse("leave_my"), fetch_redirect_response=False)
        request = LeaveRequest.objects.get(employee=self.it_emp)
        self.assertEqual((request.days, request.status), (5, "pending"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["ira@example.com"])

    def test_cannot_exceed_allowance(self):
        # 3 full weeks = 15 working days > 12 casual days.
        self.apply(self.monday, self.monday + timedelta(days=18))
        self.assertFalse(LeaveRequest.objects.exists())

    def test_unpaid_leave_has_no_limit(self):
        unpaid = LeaveType.objects.get(name="Unpaid Leave")
        self.apply(self.monday, self.monday + timedelta(days=18), leave_type=unpaid)
        self.assertEqual(LeaveRequest.objects.get().days, 15)

    def test_overlapping_request_is_rejected(self):
        self.apply(self.monday, self.monday + timedelta(days=2))
        self.apply(self.monday + timedelta(days=1), self.monday + timedelta(days=3))
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_weekend_only_request_is_rejected(self):
        saturday = next_weekday(TODAY, 5)
        self.apply(saturday, saturday + timedelta(days=1))
        self.assertFalse(LeaveRequest.objects.exists())

    def test_end_before_start_is_rejected(self):
        self.apply(self.monday, self.monday - timedelta(days=1))
        self.assertFalse(LeaveRequest.objects.exists())

    def test_manager_approves_and_employee_is_emailed(self):
        self.apply(self.monday, self.monday)
        request = LeaveRequest.objects.get()
        mail.outbox.clear()
        self.login_as(self.it_manager)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("leave_decide", args=[request.pk]), {"decision": "approve", "note": "Enjoy"})
        request.refresh_from_db()
        self.assertEqual((request.status, request.decided_by, request.decision_note), ("approved", self.it_manager, "Enjoy"))
        self.assertEqual(mail.outbox[0].to, ["asha@example.com"])

    def test_manager_cannot_decide_other_department(self):
        hr_request = LeaveRequest.objects.create(employee=self.hr_emp, leave_type=self.casual,
                                                 start_date=self.monday, end_date=self.monday, days=1)
        self.login_as(self.it_manager)
        response = self.client.post(reverse("leave_decide", args=[hr_request.pk]), {"decision": "approve"})
        self.assertEqual(response.status_code, 404)
        hr_request.refresh_from_db()
        self.assertEqual(hr_request.status, "pending")

    def test_manager_only_sees_own_department_requests(self):
        LeaveRequest.objects.create(employee=self.hr_emp, leave_type=self.casual,
                                    start_date=self.monday, end_date=self.monday, days=1)
        self.apply(self.monday, self.monday)
        self.login_as(self.it_manager)
        response = self.client.get(reverse("leave_manage"))
        self.assertContains(response, "E100")
        self.assertNotContains(response, "E200")

    def test_employee_cannot_approve(self):
        self.apply(self.monday, self.monday)
        request = LeaveRequest.objects.get()
        response = self.client.post(reverse("leave_decide", args=[request.pk]), {"decision": "approve"})
        self.assertEqual(response.status_code, 403)

    def test_approval_rechecks_allowance(self):
        self.casual.days_per_year = 2
        self.casual.save()
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual, start_date=TODAY,
                                    end_date=TODAY, days=2, status="approved")
        request = LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual,
                                              start_date=self.monday, end_date=self.monday, days=1)
        self.login_as(self.it_manager)
        self.client.post(reverse("leave_decide", args=[request.pk]), {"decision": "approve"})
        request.refresh_from_db()
        self.assertEqual(request.status, "pending")

    def test_employee_cancels_pending_but_not_past_approved(self):
        pending = LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual,
                                              start_date=self.monday, end_date=self.monday, days=1)
        past = LeaveRequest.objects.create(employee=self.it_emp, leave_type=self.casual, status="approved",
                                           start_date=TODAY - timedelta(days=7), end_date=TODAY - timedelta(days=7), days=1)
        self.login_as(self.it_emp_user)
        self.client.post(reverse("leave_cancel", args=[pending.pk]))
        self.client.post(reverse("leave_cancel", args=[past.pk]))
        pending.refresh_from_db()
        past.refresh_from_db()
        self.assertEqual((pending.status, past.status), ("cancelled", "approved"))

    def test_employee_cannot_cancel_someone_elses_request(self):
        other = LeaveRequest.objects.create(employee=self.hr_emp, leave_type=self.casual,
                                            start_date=self.monday, end_date=self.monday, days=1)
        self.login_as(self.it_emp_user)
        self.assertEqual(self.client.post(reverse("leave_cancel", args=[other.pk])).status_code, 404)


@mock.patch("django.utils.timezone.localdate", lambda *a, **k: TODAY)
@mock.patch("django.utils.timezone.now", lambda: NOW)
class AttendanceTests(BaseTestCase):
    def test_check_in_and_out(self):
        self.login_as(self.it_emp_user)
        self.client.post(reverse("attendance_check_in"))
        self.client.post(reverse("attendance_check_in"))  # second click does nothing
        self.assertEqual(Attendance.objects.filter(employee=self.it_emp).count(), 1)
        self.client.post(reverse("attendance_check_out"))
        record = Attendance.objects.get(employee=self.it_emp)
        self.assertEqual((record.date, record.check_out), (TODAY, NOW))

    def test_check_out_without_check_in_does_nothing(self):
        self.login_as(self.it_emp_user)
        self.client.post(reverse("attendance_check_out"))
        self.assertFalse(Attendance.objects.exists())

    def test_check_in_requires_post(self):
        self.login_as(self.it_emp_user)
        self.assertEqual(self.client.get(reverse("attendance_check_in")).status_code, 405)

    def test_team_view_shows_present_on_leave_and_absent(self):
        Attendance.objects.create(employee=self.it_emp, date=TODAY, check_in=NOW)
        second = EmployeeProfile.objects.create(
            user=User.objects.create_user("E101", password=STRONG_PASSWORD, first_name="Ravi"),
            employee_no="E101", department=self.it,
        )
        third = EmployeeProfile.objects.create(
            user=User.objects.create_user("E102", password=STRONG_PASSWORD, first_name="Meena"),
            employee_no="E102", department=self.it,
        )
        LeaveRequest.objects.create(employee=second, leave_type=LeaveType.objects.first(), status="approved",
                                    start_date=TODAY, end_date=TODAY, days=1)
        self.login_as(self.it_manager)
        response = self.client.get(reverse("attendance_team"))
        statuses = {row["employee"].employee_no: row["status"] for row in response.context["rows"]}
        self.assertEqual(statuses["E100"], "Present")
        self.assertTrue(statuses["E101"].startswith("On leave"))
        self.assertEqual(statuses["E102"], "Absent")
        self.assertNotIn("E200", statuses)  # other department
        self.assertEqual(third.attendance.count(), 0)

    def test_employee_cannot_open_team_view(self):
        self.login_as(self.it_emp_user)
        self.assertEqual(self.client.get(reverse("attendance_team")).status_code, 403)


class ExportTests(BaseTestCase):
    def read_sheet(self, response):
        sheet = load_workbook(BytesIO(response.content)).active
        return [[c.value for c in row] for row in sheet.iter_rows()]

    def test_manager_export_contains_only_own_department(self):
        self.login_as(self.it_manager)
        response = self.client.get(reverse("export_employees"))
        self.assertEqual(response.status_code, 200)
        employee_numbers = [row[0] for row in self.read_sheet(response)[1:]]
        self.assertEqual(employee_numbers, ["E100"])

    def test_formula_like_text_is_stored_as_text(self):
        self.it_emp_user.first_name = "=HYPERLINK(\"http://evil\")"
        self.it_emp_user.save()
        self.login_as(self.admin)
        sheet = load_workbook(BytesIO(self.client.get(reverse("export_employees")).content)).active
        name_cell = sheet["B2"]
        self.assertEqual(name_cell.data_type, "s")

    def test_employee_cannot_export(self):
        self.login_as(self.it_emp_user)
        for name in ["export_employees", "export_attendance", "export_leave"]:
            with self.subTest(name=name):
                self.assertEqual(self.client.get(reverse(name)).status_code, 403)

    def test_attendance_and_leave_exports_work(self):
        Attendance.objects.create(employee=self.it_emp, date=date(2026, 3, 2),
                                  check_in=timezone.make_aware(datetime(2026, 3, 2, 9, 0)))
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=LeaveType.objects.first(),
                                    start_date=date(2026, 3, 3), end_date=date(2026, 3, 3), days=1)
        self.login_as(self.admin)
        attendance = self.read_sheet(self.client.get(reverse("export_attendance") + "?month=2026-03"))
        leave_rows = self.read_sheet(self.client.get(reverse("export_leave") + "?year=2026"))
        self.assertEqual(len(attendance), 2)
        self.assertEqual(attendance[1][1], "E100")
        self.assertEqual(len(leave_rows), 2)


class SearchAndPaginationTests(BaseTestCase):
    def test_search_filters_employees(self):
        self.login_as(self.admin)
        response = self.client.get(reverse("admin_dashboard"), {"q": "bala"})
        self.assertContains(response, "E200")
        self.assertNotContains(response, "E100")

    def test_list_is_paginated(self):
        for i in range(30):
            user = User.objects.create_user(f"P{i:03}", password=STRONG_PASSWORD, first_name=f"Person {i}")
            EmployeeProfile.objects.create(user=user, employee_no=f"P{i:03}", department=self.it)
        self.login_as(self.it_manager)
        response = self.client.get(reverse("manager_dashboard"))
        self.assertEqual(len(response.context["employees"].object_list), 25)
        self.assertContains(response, "Page 1 of 2")


class NavigationTests(BaseTestCase):
    def test_navigation_matches_role(self):
        self.login_as(self.it_emp_user)
        response = self.client.get(reverse("employee_dashboard"))
        self.assertContains(response, reverse("leave_my"))
        self.assertNotContains(response, reverse("leave_manage"))

        self.login_as(self.it_manager)
        response = self.client.get(reverse("manager_dashboard"))
        self.assertContains(response, reverse("leave_manage"))
        self.assertContains(response, reverse("attendance_team"))
        self.assertNotContains(response, f'href="{reverse("leave_my")}"')


class EveryPageLoadsTests(BaseTestCase):
    """Open every screen as the role that uses it, to catch template errors."""

    def test_pages_render(self):
        casual = LeaveType.objects.get(name="Casual Leave")
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=casual, start_date=date(2026, 6, 1),
                                    end_date=date(2026, 6, 2), days=2)
        LeaveRequest.objects.create(employee=self.it_emp, leave_type=casual, start_date=date(2026, 5, 1),
                                    end_date=date(2026, 5, 1), days=1, status="approved", decided_by=self.it_manager)
        Attendance.objects.create(employee=self.it_emp, date=timezone.localdate(), check_in=timezone.now())

        pages = {
            self.it_emp_user: ["employee_dashboard", "leave_my", "leave_apply", "attendance_my", "password_change"],
            self.it_manager: ["manager_dashboard", "leave_manage", "attendance_team", "add_employee"],
            self.admin: ["admin_dashboard", "leave_manage", "attendance_team", "add_manager", "add_department"],
        }
        for user, names in pages.items():
            self.login_as(user)
            for name in names:
                with self.subTest(user=user.username, page=name):
                    self.assertEqual(self.client.get(reverse(name)).status_code, 200)


# --- Public demo mode --------------------------------------------------------

from django.core.management.base import CommandError  # noqa: E402

from . import demo as demo_module  # noqa: E402


class DemoOffTests(TestCase):
    def test_seed_refuses_when_demo_mode_is_off(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

    def test_no_demo_logins_shown_when_off(self):
        response = self.client.get(reverse("role_select"))
        self.assertNotContains(response, demo_module.DEMO_PASSWORD)

    def test_reset_url_is_hidden_when_off(self):
        self.assertEqual(self.client.get(reverse("reset_demo")).status_code, 404)

    def test_demo_page_and_button_hidden_when_off(self):
        self.assertEqual(self.client.get(reverse("demo")).status_code, 404)
        self.assertNotContains(self.client.get(reverse("role_select")), "Try the live demo")


@override_settings(DEMO_MODE=True, CRON_SECRET="test-cron-secret")
class DemoModeTests(TestCase):
    def setUp(self):
        self.keeper = User.objects.create_superuser("owner", "", STRONG_PASSWORD)
        call_command("seed_demo", stdout=StringIO())

    def demo_login(self, index):
        account = demo_module.DEMO_ACCOUNTS[index]
        return self.client.post(reverse(account["login_url"]), {
            account["field"]: account["username"], "password": demo_module.DEMO_PASSWORD,
        })

    def test_seed_builds_a_populated_company_and_keeps_superusers(self):
        self.assertTrue(User.objects.filter(username="owner").exists())
        self.assertGreaterEqual(EmployeeProfile.objects.count(), 10)
        self.assertTrue(LeaveRequest.objects.filter(status="pending").exists())
        self.assertTrue(Attendance.objects.exists())

    def test_seed_twice_does_not_duplicate(self):
        before = EmployeeProfile.objects.count()
        call_command("seed_demo", stdout=StringIO())
        self.assertEqual(EmployeeProfile.objects.count(), before)

    def test_each_demo_login_reaches_its_dashboard(self):
        for index, target in enumerate(["admin_dashboard", "manager_dashboard", "employee_dashboard"]):
            with self.subTest(target=target):
                self.client.logout()
                response = self.demo_login(index)
                self.assertRedirects(response, reverse(target), fetch_redirect_response=False)
                self.assertEqual(self.client.get(reverse(target)).status_code, 200)

    def test_demo_admin_is_not_a_superuser_and_cannot_use_django_admin(self):
        demo_admin = User.objects.get(username="demo_admin")
        self.assertFalse(demo_admin.is_superuser or demo_admin.is_staff)
        self.demo_login(0)
        self.assertEqual(self.client.get("/admin/").status_code, 302)

    def test_demo_accounts_cannot_be_deleted_or_edited(self):
        self.demo_login(0)
        demo_employee = EmployeeProfile.objects.get(employee_no="DEMO001")
        demo_manager = User.objects.get(username="demo_manager")
        self.client.post(reverse("delete_employee", args=[demo_employee.pk]))
        self.client.post(reverse("delete_manager", args=[demo_manager.pk]))
        self.client.post(reverse("edit_employee", args=[demo_employee.pk]), {
            "employee_no": "HIJACK", "name": "x", "department": str(demo_employee.department_id), "salary": "1",
        })
        self.assertTrue(EmployeeProfile.objects.filter(employee_no="DEMO001").exists())
        self.assertTrue(User.objects.filter(username="demo_manager").exists())

    def test_sample_employees_can_still_be_managed(self):
        self.demo_login(0)
        sample = EmployeeProfile.objects.get(employee_no="E103")
        self.client.post(reverse("delete_employee", args=[sample.pk]))
        self.assertFalse(EmployeeProfile.objects.filter(employee_no="E103").exists())

    def test_demo_password_cannot_be_changed(self):
        self.demo_login(2)
        self.client.post(reverse("password_change"), {
            "old_password": demo_module.DEMO_PASSWORD, "new_password1": "Locked-Out-123", "new_password2": "Locked-Out-123",
        })
        self.assertTrue(User.objects.get(username="DEMO001").check_password(demo_module.DEMO_PASSWORD))

    def test_landing_has_one_demo_button_and_demo_page_lists_roles(self):
        landing = self.client.get(reverse("role_select"))
        self.assertContains(landing, f'href="{reverse("demo")}"')
        self.assertNotContains(landing, demo_module.DEMO_PASSWORD)  # credentials only on the demo page
        demo_page = self.client.get(reverse("demo"))
        for account in demo_module.DEMO_ACCOUNTS:
            self.assertContains(demo_page, account["username"])

    def test_sign_in_pages_look_normal(self):
        for name in ["employee_login", "manager_login", "admin_login"]:
            with self.subTest(page=name):
                self.assertNotContains(self.client.get(reverse(name)), demo_module.DEMO_PASSWORD)

    def test_banner_only_inside_a_demo_session(self):
        self.assertNotContains(self.client.get(reverse("role_select")), "exploring as")
        self.client.force_login(self.keeper, backend="django.contrib.auth.backends.ModelBackend")
        self.assertNotContains(self.client.get(reverse("admin_dashboard")), "exploring as")
        self.client.logout()
        self.demo_login(1)
        page = self.client.get(reverse("manager_dashboard"))
        self.assertContains(page, "exploring as Manager")
        self.assertContains(page, "Exit demo")
        self.assertNotContains(page, reverse("password_change"))

    def test_demo_accounts_show_lock_instead_of_buttons(self):
        self.demo_login(0)
        page = self.client.get(reverse("admin_dashboard")).content.decode()
        demo_employee = EmployeeProfile.objects.get(employee_no="DEMO001")
        self.assertNotIn(reverse("delete_employee", args=[demo_employee.pk]), page)
        self.assertIn("Demo account", page)

    def test_signed_in_home_offers_dashboard(self):
        self.demo_login(2)
        landing = self.client.get(reverse("role_select"))
        self.assertContains(landing, "Go to your dashboard")
        self.assertContains(landing, f'href="{reverse("employee_dashboard")}"')

    def test_reset_url_requires_the_cron_secret(self):
        self.assertEqual(self.client.get(reverse("reset_demo")).status_code, 401)
        EmployeeProfile.objects.filter(employee_no="E101").delete()
        response = self.client.get(reverse("reset_demo"), HTTP_AUTHORIZATION="Bearer test-cron-secret")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(EmployeeProfile.objects.filter(employee_no="E101").exists())


@override_settings(DEMO_MODE=True)
class DemoEnterTests(TestCase):
    def setUp(self):
        call_command("seed_demo", stdout=StringIO())

    def test_one_click_entry_for_each_role(self):
        for role, target in [("admin", "admin_dashboard"), ("manager", "manager_dashboard"), ("employee", "employee_dashboard")]:
            with self.subTest(role=role):
                response = self.client.post(reverse("demo_enter", args=[role]))
                self.assertRedirects(response, reverse(target), fetch_redirect_response=False)
                self.assertEqual(self.client.get(reverse(target)).status_code, 200)

    def test_switching_roles_with_a_stale_page_still_works(self):
        # Reproduces the bug: real CSRF checks, enter one role, then click another
        # button on a page restored from history (no fresh token).
        client = self.client_class(enforce_csrf_checks=True)
        client.post(reverse("demo_enter", args=["admin"]))
        response = client.post(reverse("demo_enter", args=["manager"]))
        self.assertRedirects(response, reverse("manager_dashboard"), fetch_redirect_response=False)

    def test_entry_needs_post_and_a_known_role(self):
        self.assertEqual(self.client.get(reverse("demo_enter", args=["admin"])).status_code, 405)
        self.assertEqual(self.client.post(reverse("demo_enter", args=["root"])).status_code, 404)

    def test_demo_buttons_do_not_embed_the_password(self):
        page = self.client.get(reverse("demo")).content.decode()
        self.assertIn(reverse("demo_enter", args=["manager"]), page)
        self.assertNotIn('name="password"', page)

    def test_home_and_login_pages_are_not_cached(self):
        for name in ["role_select", "demo", "employee_login"]:
            with self.subTest(page=name):
                self.assertIn("no-store", self.client.get(reverse(name))["Cache-Control"])


class DemoEnterOffTests(TestCase):
    def test_entry_does_not_exist_when_demo_is_off(self):
        self.assertEqual(self.client.post(reverse("demo_enter", args=["admin"])).status_code, 404)


class CsrfFailurePageTests(TestCase):
    def test_expired_form_shows_friendly_page(self):
        client = self.client_class(enforce_csrf_checks=True)
        response = client.post(reverse("employee_login"), {"employee_no": "x", "password": "y"})
        self.assertEqual(response.status_code, 403)
        self.assertContains(response, "This page was out of date", status_code=403)
