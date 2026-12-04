from . import demo
from .permissions import is_admin, is_employee, is_manager


def roles(request):
    """Expose the current user's roles to every template (navigation bar, home page)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    admin, manager, employee = is_admin(user), is_manager(user), is_employee(user)
    if admin:
        home = "admin_dashboard"
    elif manager:
        home = "manager_dashboard"
    elif employee:
        home = "employee_dashboard"
    else:
        home = "role_select"
    return {
        "nav_is_admin": admin,
        "nav_is_manager": manager,
        "nav_is_employee": employee,
        "home_url_name": home,  # where "EMS" and "Go to your dashboard" lead
    }


def demo_mode(request):
    """Public demo details. The banner and demo controls appear only inside a demo session."""
    if not demo.demo_mode_on():
        return {"demo_mode": False, "demo_usernames": ()}
    user = getattr(request, "user", None)
    current = None
    if user is not None and user.is_authenticated:
        current = next((a for a in demo.DEMO_ACCOUNTS if a["username"] == user.username), None)
    return {
        "demo_mode": True,
        "demo_accounts": demo.DEMO_ACCOUNTS,
        "demo_password": demo.DEMO_PASSWORD,
        "demo_usernames": demo.DEMO_USERNAMES,
        "demo_account": current,  # the demo role being used right now, or None
    }
