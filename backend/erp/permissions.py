"""Role-based access control shared by every API module.

Roles: ADMIN (Super Admin), SALES_MANAGER, SALES, PURCHASE_MANAGER, ACCOUNTS, HR.
ADMIN can do everything (including STOP an order). Other roles get exactly the screens of their department.
"""
from rest_framework import permissions
from rest_framework.exceptions import PermissionDenied

SALES_ROLES = ("SALES", "SALES_MANAGER")


def role_of(user):
    """Effective role: Django superusers are always ADMIN."""
    return "ADMIN" if user.is_admin_role else user.role


def roles(*write, read=None):
    """Permission class factory.  roles("ACCOUNTS") => ADMIN+ACCOUNTS may do anything;
    roles("ACCOUNTS", read=("SALES",)) => SALES may additionally READ (GET/HEAD/OPTIONS)."""
    allowed_write = set(write) | {"ADMIN"}
    allowed_read = allowed_write | set(read or ())

    class _RolePermission(permissions.BasePermission):
        def has_permission(self, request, view):
            if not request.user.is_authenticated:
                return False
            allowed = allowed_read if request.method in permissions.SAFE_METHODS else allowed_write
            return role_of(request.user) in allowed

    return _RolePermission


def need(request, *allowed):
    """Inline check inside @action methods (e.g. only Purchase Manager may verify)."""
    if role_of(request.user) not in set(allowed) | {"ADMIN"}:
        raise PermissionDenied("Your role is not allowed to perform this step.")


def team_ids(user):
    """User ids whose sales data this user may see (self; plus team for managers)."""
    if user.role == "SALES_MANAGER":
        return [user.pk, *user.sales_executives.values_list("pk", flat=True)]
    return [user.pk]
