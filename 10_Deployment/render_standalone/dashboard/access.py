"""Copied verbatim from digitweb-eod prod (apps/dashboard/access.py).

Do not edit to make a test pass. See README.md in this folder.
"""
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied

LOGIN_URL = 'dashboard:login'


def signed_in(permission=None):
    """Require a signed-in user, and optionally one permission."""
    def decorator(view):
        @wraps(view)
        def checked(request, *args, **kwargs):
            if permission and not request.user.has_perm(permission):
                raise PermissionDenied

            return view(request, *args, **kwargs)

        return login_required(checked, login_url=LOGIN_URL)

    return decorator
