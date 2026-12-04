from decimal import Decimal

from django.contrib.auth.models import User
from django.db import models


class Department(models.Model):
    """A company department. Admins can add, rename and remove these in the app."""

    name = models.CharField(max_length=100, unique=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class EmployeeProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    employee_no = models.CharField(max_length=20, unique=True)
    salary = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,  # a department with employees cannot be deleted
        null=True,
        blank=True,
        related_name="employees",
    )

    class Meta:
        permissions = [
            ("manage_all_departments", "Can manage employees and managers in every department"),
        ]

    def __str__(self):
        return f"{self.employee_no} - {self.user.get_full_name() or self.user.username}"


class LeaveType(models.Model):
    """A kind of leave, e.g. "Casual Leave", with its yearly allowance."""

    name = models.CharField(max_length=50, unique=True)
    days_per_year = models.PositiveSmallIntegerField(
        null=True, blank=True, help_text="Working days allowed per calendar year. Leave empty for no limit."
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class LeaveRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CANCELLED = "cancelled", "Cancelled"

    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, related_name="leave_requests")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="requests")
    start_date = models.DateField()
    end_date = models.DateField()
    days = models.PositiveSmallIntegerField(help_text="Working days in the range, set when the request is made.")
    reason = models.TextField(max_length=1000, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True, related_name="leave_decisions"
    )
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-start_date", "-created_at"]
        permissions = [("approve_leaverequest", "Can approve or reject leave requests")]

    def __str__(self):
        return f"{self.employee.employee_no}: {self.leave_type} {self.start_date}–{self.end_date} ({self.status})"


class Attendance(models.Model):
    """One row per employee per day they checked in."""

    employee = models.ForeignKey(EmployeeProfile, on_delete=models.CASCADE, related_name="attendance")
    date = models.DateField()
    check_in = models.DateTimeField()
    check_out = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.UniqueConstraint(fields=["employee", "date"], name="one_attendance_per_employee_per_day"),
        ]

    def __str__(self):
        return f"{self.employee.employee_no} {self.date}"

    @property
    def hours_worked(self):
        if self.check_out is None:
            return None
        return round((self.check_out - self.check_in).total_seconds() / 3600, 2)


class ManagerProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    phone = models.CharField(max_length=15, blank=True, null=True)
    department = models.ForeignKey(
        Department,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="managers",
    )

    def __str__(self):
        return f"{self.user.get_full_name() or self.user.username} ({self.department or 'no department'})"
