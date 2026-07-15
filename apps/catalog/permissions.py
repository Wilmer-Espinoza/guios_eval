from functools import wraps

from django.core.exceptions import PermissionDenied

from apps.accounts.models import UserRole


def can_manage_catalog(user):
    if not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    return getattr(getattr(user, "profile", None), "role", None) == UserRole.ADMINISTRADOR


def catalog_admin_required(view_func):
    @wraps(view_func)
    def wrapped(request, *args, **kwargs):
        if not can_manage_catalog(request.user):
            raise PermissionDenied("No tiene permisos para modificar el catálogo.")
        return view_func(request, *args, **kwargs)

    return wrapped
