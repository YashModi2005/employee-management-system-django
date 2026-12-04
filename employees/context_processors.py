from .permissions import is_admin, is_employee, is_manager


def roles(request):
    """Expose the current user's roles to every template (used by the navigation bar)."""
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    return {
        "nav_is_admin": is_admin(user),
        "nav_is_manager": is_manager(user),
        "nav_is_employee": is_employee(user),
    }
