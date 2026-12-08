"""The two things this module borrows from its host, and what it does without.

The module is developed in `Apirame-EOD-Validation` and runs in
`digitweb-eod`. Only two host helpers are needed, both from
`apps.dashboard`, and both are imported here rather than in `views.py` so
that the one awkward thing about this arrangement sits in one small file:

``signed_in(permission)``
    The host's whole authorization model - `login_required` plus a single
    `has_perm` check (`apps/dashboard/access.py`, verified on prod HEAD
    2026-12-08).
``page_context(request, section, title, **extra)``
    Builds the shell context the host's `dashboard/base.html` expects -
    `section` (which nav entry is current), `title`, `site_title`.

Reimplementing either would be a duplicate of the host's auth, which is the
one thing a bolted-on module must never carry its own copy of. So they are
imported, and the fallbacks below exist for exactly one reason: this package
is importable - and testable - in a checkout where `apps.dashboard` does not
exist. The fallbacks are not a second implementation of the policy:
`_fallback_signed_in` **denies**, so a module that somehow ran without its
host would serve nobody rather than serve everybody.

Note the permission the module checks is **not** hard-coded. On 2026-12-08
`auth_permission` held no row for any of the host's six app labels, so any
permission string would deny everyone including the people meant to use the
page. `PERMISSION` is therefore None by default - sign-in plus the module's
own access file - and the moment a permission is created and approved, it is
named in the access file under `"permission"` and enforced without a code
change.
"""

from __future__ import annotations

HOST_AVAILABLE = True

try:                                               # the real host
    from apps.dashboard.access import signed_in as _host_signed_in
    from apps.dashboard.views import page_context as _host_page_context
except Exception:                                  # noqa: BLE001
    HOST_AVAILABLE = False
    _host_signed_in = None
    _host_page_context = None


def _fallback_signed_in(permission=None):
    """Deny. Never a permissive stand-in for the host's decorator."""
    def decorator(view):
        def refuse(request, *args, **kwargs):
            from django.core.exceptions import PermissionDenied
            raise PermissionDenied(
                "department_eod could not import the host's authorization "
                "(apps.dashboard.access.signed_in), so it refuses to serve "
                "this page.")
        return refuse
    return decorator


def _fallback_page_context(request, section, title, **extra):
    return {"section": section, "title": title,
            "site_title": "Performance Measure", **extra}


def signed_in(permission=None):
    return (_host_signed_in(permission) if HOST_AVAILABLE
            else _fallback_signed_in(permission))


def page_context(request, section, title, **extra):
    fn = _host_page_context if HOST_AVAILABLE else _fallback_page_context
    return fn(request, section, title, **extra)
