from decimal import Decimal

from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.db import transaction

from . import leave
from .models import Department, EmployeeProfile, LeaveRequest, ManagerProfile
from .permissions import get_managers_group


class _PasswordFieldsMixin:
    """Shared "password + confirm" handling for create and edit forms.

    On create both fields are required. On edit they are optional and a blank
    password means "keep the current one".
    """

    def _setup_password_fields(self, is_create):
        self.fields["password"].required = is_create
        self.fields["confirm"].required = is_create
        if not is_create:
            self.fields["password"].label = "New Password"
            self.fields["password"].help_text = "Leave blank to keep the current password."

    def _clean_passwords(self, cleaned, user_for_similarity):
        password = cleaned.get("password")
        confirm = cleaned.get("confirm")
        if password or confirm:
            if password != confirm:
                self.add_error("confirm", "Passwords do not match.")
            else:
                try:
                    validate_password(password, user=user_for_similarity)
                except forms.ValidationError as exc:
                    self.add_error("password", exc)


def _department_field():
    return forms.ModelChoiceField(
        queryset=Department.objects.all(),
        empty_label="Select a department",
        label="Department",
    )


class DepartmentForm(forms.ModelForm):
    class Meta:
        model = Department
        fields = ["name"]

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if Department.objects.filter(name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A department with this name already exists.")
        return name


class EmployeeForm(_PasswordFieldsMixin, forms.Form):
    """Create or edit an employee (used by admins and managers).

    Pass `instance` (an EmployeeProfile) to edit. Pass `fixed_department` (a
    Department) when a manager is using the form: the department field is
    removed and the employee is always placed in that department.
    """

    employee_no = forms.CharField(
        max_length=20, label="Employee Number", help_text="Also used as the login username."
    )
    name = forms.CharField(max_length=150, label="Full Name")
    email = forms.EmailField(required=False, label="Email")
    department = _department_field()
    salary = forms.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0"), label="Salary"
    )
    password = forms.CharField(widget=forms.PasswordInput, strip=False, label="Password")
    confirm = forms.CharField(widget=forms.PasswordInput, strip=False, label="Confirm Password")

    def __init__(self, *args, instance=None, fixed_department=None, **kwargs):
        self.instance = instance
        self.fixed_department = fixed_department
        if instance is not None and "initial" not in kwargs:
            kwargs["initial"] = {
                "employee_no": instance.employee_no,
                "name": instance.user.first_name,
                "email": instance.user.email,
                "department": instance.department_id,
                "salary": instance.salary,
            }
        super().__init__(*args, **kwargs)
        if fixed_department is not None:
            del self.fields["department"]
        self._setup_password_fields(is_create=instance is None)

    def clean_employee_no(self):
        employee_no = self.cleaned_data["employee_no"].strip()
        current_user_id = self.instance.user_id if self.instance else None
        current_profile_id = self.instance.pk if self.instance else None
        if User.objects.filter(username=employee_no).exclude(pk=current_user_id).exists():
            raise forms.ValidationError("This employee number is already in use.")
        if EmployeeProfile.objects.filter(employee_no=employee_no).exclude(pk=current_profile_id).exists():
            raise forms.ValidationError("This employee number is already in use.")
        return employee_no

    def clean(self):
        cleaned = super().clean()
        similarity_user = User(
            username=cleaned.get("employee_no") or "",
            first_name=cleaned.get("name") or "",
            email=cleaned.get("email") or "",
        )
        self._clean_passwords(cleaned, similarity_user)
        return cleaned

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        department = self.fixed_department or data["department"]

        if self.instance is None:
            user = User.objects.create_user(
                username=data["employee_no"],
                email=data["email"],
                password=data["password"],
                first_name=data["name"],
            )
            return EmployeeProfile.objects.create(
                user=user,
                employee_no=data["employee_no"],
                salary=data["salary"],
                department=department,
            )

        profile = self.instance
        user = profile.user
        # Keep the login username in sync with the employee number.
        user.username = data["employee_no"]
        user.first_name = data["name"]
        user.email = data["email"]
        if data.get("password"):
            user.set_password(data["password"])
        user.save()

        profile.employee_no = data["employee_no"]
        profile.salary = data["salary"]
        profile.department = department
        profile.save()
        return profile


class ManagerForm(_PasswordFieldsMixin, forms.Form):
    """Create or edit a manager (admin only). Pass `instance` (a User) to edit."""

    username = forms.CharField(max_length=150, label="Username")
    name = forms.CharField(max_length=150, label="Full Name")
    email = forms.EmailField(required=False, label="Email")
    department = _department_field()
    phone = forms.CharField(max_length=15, required=False, label="Phone")
    password = forms.CharField(widget=forms.PasswordInput, strip=False, label="Password")
    confirm = forms.CharField(widget=forms.PasswordInput, strip=False, label="Confirm Password")

    def __init__(self, *args, instance=None, **kwargs):
        self.instance = instance
        if instance is not None and "initial" not in kwargs:
            profile = ManagerProfile.objects.filter(user=instance).first()
            kwargs["initial"] = {
                "username": instance.username,
                "name": instance.first_name,
                "email": instance.email,
                "department": profile.department_id if profile else None,
                "phone": profile.phone if profile else "",
            }
        super().__init__(*args, **kwargs)
        self._setup_password_fields(is_create=instance is None)

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        current_id = self.instance.pk if self.instance else None
        if User.objects.filter(username=username).exclude(pk=current_id).exists():
            raise forms.ValidationError("This username is already taken.")
        return username

    def clean(self):
        cleaned = super().clean()
        similarity_user = User(
            username=cleaned.get("username") or "",
            first_name=cleaned.get("name") or "",
            email=cleaned.get("email") or "",
        )
        self._clean_passwords(cleaned, similarity_user)
        return cleaned

    @transaction.atomic
    def save(self):
        data = self.cleaned_data
        if self.instance is None:
            user = User.objects.create_user(
                username=data["username"],
                email=data["email"],
                password=data["password"],
                first_name=data["name"],
            )
            # Managers are NOT staff: they get no access to /admin/.
            user.groups.add(get_managers_group())
        else:
            user = self.instance
            user.username = data["username"]
            user.first_name = data["name"]
            user.email = data["email"]
            if data.get("password"):
                user.set_password(data["password"])
            user.save()

        ManagerProfile.objects.update_or_create(
            user=user,
            defaults={"department": data["department"], "phone": data["phone"]},
        )
        return user


class LeaveRequestForm(forms.ModelForm):
    """An employee asking for leave. Checks dates, overlaps and the yearly allowance."""

    class Meta:
        model = LeaveRequest
        fields = ["leave_type", "start_date", "end_date", "reason"]
        widgets = {
            "start_date": forms.DateInput(attrs={"type": "date"}),
            "end_date": forms.DateInput(attrs={"type": "date"}),
            "reason": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, employee, **kwargs):
        self.employee = employee
        super().__init__(*args, **kwargs)
        self.fields["leave_type"].empty_label = "Select a leave type"

    def clean(self):
        cleaned = super().clean()
        start, end, leave_type = cleaned.get("start_date"), cleaned.get("end_date"), cleaned.get("leave_type")
        if not (start and end and leave_type):
            return cleaned

        if end < start:
            raise forms.ValidationError("The end date cannot be before the start date.")
        if start.year != end.year:
            raise forms.ValidationError(
                "A request cannot span two calendar years. Please split it into two requests."
            )

        days = leave.working_days(start, end)
        if days == 0:
            raise forms.ValidationError("Those dates are all weekend days; no leave is needed.")

        if leave.overlapping_requests(self.employee, start, end).exists():
            raise forms.ValidationError("You already have a pending or approved request for some of those dates.")

        available = leave.days_available(self.employee, leave_type, start.year, count_pending=True)
        if available is not None and days > available:
            raise forms.ValidationError(
                f"Not enough {leave_type} left for {start.year}: you asked for {days} working day(s) "
                f"but have {max(available, 0)} available (pending requests are counted)."
            )

        cleaned["days"] = days
        return cleaned

    def save(self, commit=True):
        request = super().save(commit=False)
        request.employee = self.employee
        request.days = self.cleaned_data["days"]
        if commit:
            request.save()
        return request


class LeaveDecisionForm(forms.Form):
    decision = forms.ChoiceField(choices=[("approve", "Approve"), ("reject", "Reject")])
    note = forms.CharField(max_length=500, required=False)
