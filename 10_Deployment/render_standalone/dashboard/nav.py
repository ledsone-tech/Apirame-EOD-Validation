"""The sidebar, built from the scope that authorises the pages.

Three hard-coded links do not tell a team leader which teams are
theirs, and a sidebar that lists every department would be a map of
what exists rather than of what this person may open.

The important part is where the list comes from. It is NOT a separate
idea of who may see what: `visible_departments` and `visible_teams` are
the same functions `department_eod.views` calls before it serves a
department or a team, so a link can only appear here if the server
would honour it. Adding a department to the access file adds it to the
sidebar; removing it removes the link. The two cannot drift, because
there is only one of them.

Hiding a link is not the access control and never was - every view
re-checks the scope when the URL is requested, so typing a URL for a
team that is not yours still gets a 404. This decides what to DRAW.

Anonymous requests - the login page - get nothing at all, and so does
any request whose scope cannot be resolved. An empty sidebar is the
safe failure: it under-offers rather than over-offers.
"""
from __future__ import annotations


#: The host's own pages, which exist regardless of department scope.
SECTIONS = (
    ("dashboard", "dashboard:index", "Dashboard", "icon-home"),
    ("department_eod", "department_eod:index",
     "Department EOD Validation", "icon-report"),
)

#: How a scope kind reads to the person holding it. The deployed
#: three-role model, spelled the way the access file spells it.
ROLE_LABELS = {
    "ALL": "Main admin",
    "DEPARTMENT": "Department head",
    "TEAM": "Team leader",
    "SELF": "Own record",
    "NONE": "No access",
}


def sidebar(request):
    """Context processor: what this user may navigate to."""
    user = getattr(request, "user", None)
    if user is None or not getattr(user, "is_authenticated", False):
        return {}

    try:
        from department_eod import access
    except Exception:
        return {}

    try:
        config = access.load_config()
        scope = access.resolve_scope(
            user.get_username(), config,
            is_superuser=bool(getattr(user, "is_superuser", False)))
        departments = access.visible_departments(scope)
        teams = access.visible_teams(scope)
        kind = getattr(scope, "kind", "NONE")
    except Exception:
        # A sidebar that cannot work out the scope offers nothing. It
        # must never be the reason a page 500s, and it must never guess.
        return {}

    return {
        "nav_sections": SECTIONS,
        "nav_departments": departments,
        "nav_teams": teams,
        "nav_role": ROLE_LABELS.get(str(kind), str(kind)),
        "nav_ph_covered": access.covers_ph(scope),
    }
