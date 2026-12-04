from django.contrib import admin

from .models import Attendance, Department, EmployeeProfile, LeaveRequest, LeaveType, ManagerProfile


@admin.register(LeaveType)
class LeaveTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "days_per_year")


@admin.register(LeaveRequest)
class LeaveRequestAdmin(admin.ModelAdmin):
    list_display = ("employee", "leave_type", "start_date", "end_date", "days", "status", "decided_by")
    list_filter = ("status", "leave_type", "employee__department")
    list_select_related = ("employee__user", "leave_type", "decided_by")
    search_fields = ("employee__employee_no", "employee__user__first_name")
    date_hierarchy = "start_date"


@admin.register(Attendance)
class AttendanceAdmin(admin.ModelAdmin):
    list_display = ("employee", "date", "check_in", "check_out")
    list_filter = ("employee__department",)
    list_select_related = ("employee__user",)
    search_fields = ("employee__employee_no", "employee__user__first_name")
    date_hierarchy = "date"


@admin.register(Department)
class DepartmentAdmin(admin.ModelAdmin):
    list_display = ("name",)
    search_fields = ("name",)


@admin.register(EmployeeProfile)
class EmployeeProfileAdmin(admin.ModelAdmin):
    list_display = ("employee_no", "user", "department", "salary")
    list_filter = ("department",)
    list_select_related = ("user", "department")
    search_fields = ("employee_no", "user__username", "user__first_name", "user__last_name")
    ordering = ("employee_no",)
    list_per_page = 25


@admin.register(ManagerProfile)
class ManagerProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "department", "phone")
    list_filter = ("department",)
    list_select_related = ("user", "department")
    search_fields = ("user__username", "user__first_name", "user__last_name", "phone")
    ordering = ("user__username",)
    list_per_page = 25
