from django.contrib.auth import views as auth_views
from django.urls import path

from . import attendance_views, export_views, leave_views, views

urlpatterns = [
    path("", views.role_select, name="role_select"),
    path("demo/", views.demo_page, name="demo"),
    path("demo/enter/<str:role>/", views.demo_enter, name="demo_enter"),
    path("logout/", views.user_logout, name="logout"),
    path("healthz/", views.health_check, name="health_check"),

    # Password reset by email (Django's built-in views; templates in templates/registration/)
    path("password-reset/", auth_views.PasswordResetView.as_view(), name="password_reset"),
    path("password-reset/sent/", auth_views.PasswordResetDoneView.as_view(), name="password_reset_done"),
    path(
        "password-reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path("password-reset/done/", auth_views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),

    # Change password while logged in
    path("password-change/", views.DemoSafePasswordChangeView.as_view(), name="password_change"),

    # Public demo: daily rebuild called by Vercel Cron (404 unless demo mode is on)
    path("cron/reset-demo/", views.reset_demo, name="reset_demo"),
    path("password-change/done/", auth_views.PasswordChangeDoneView.as_view(), name="password_change_done"),

    # Admin
    path("admin_login/", views.admin_login, name="admin_login"),
    path("admin_dashboard/", views.admin_dashboard, name="admin_dashboard"),
    path("admin_dashboard/add_manager/", views.add_manager, name="add_manager"),
    path("admin_dashboard/edit_manager/<int:manager_id>/", views.edit_manager, name="edit_manager"),
    path("admin_dashboard/delete_manager/<int:manager_id>/", views.delete_manager, name="delete_manager"),
    path("admin_dashboard/departments/add/", views.add_department, name="add_department"),
    path("admin_dashboard/departments/<int:dept_id>/edit/", views.edit_department, name="edit_department"),
    path("admin_dashboard/departments/<int:dept_id>/delete/", views.delete_department, name="delete_department"),

    # Manager (admins can also use the add/edit/delete employee pages)
    path("manager/login/", views.manager_login, name="manager_login"),
    path("manager/dashboard/", views.manager_dashboard, name="manager_dashboard"),
    path("manager/add/", views.add_employee, name="add_employee"),
    path("manager/edit/<int:emp_id>/", views.edit_employee, name="edit_employee"),
    path("manager/delete/<int:emp_id>/", views.delete_employee, name="delete_employee"),

    # Employee
    path("employee/login/", views.employee_login, name="employee_login"),
    path("employee/dashboard/", views.employee_dashboard, name="employee_dashboard"),

    # Leave
    path("leave/", leave_views.my_leave, name="leave_my"),
    path("leave/apply/", leave_views.apply_leave, name="leave_apply"),
    path("leave/<int:pk>/cancel/", leave_views.cancel_leave, name="leave_cancel"),
    path("leave/manage/", leave_views.manage_leave, name="leave_manage"),
    path("leave/<int:pk>/decide/", leave_views.decide_leave, name="leave_decide"),

    # Attendance
    path("attendance/", attendance_views.my_attendance, name="attendance_my"),
    path("attendance/check-in/", attendance_views.check_in, name="attendance_check_in"),
    path("attendance/check-out/", attendance_views.check_out, name="attendance_check_out"),
    path("attendance/team/", attendance_views.team_attendance, name="attendance_team"),

    # Excel exports
    path("export/employees.xlsx", export_views.export_employees, name="export_employees"),
    path("export/attendance.xlsx", export_views.export_attendance, name="export_attendance"),
    path("export/leave.xlsx", export_views.export_leave, name="export_leave"),
]
