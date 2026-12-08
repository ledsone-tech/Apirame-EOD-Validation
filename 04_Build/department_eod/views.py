"""The two pages. The only file in this module that imports Django.

Both views are reads. There is no form, no POST, no model and no migration
in this module, so there is nothing here that can alter the host's database
even by accident - which is why "read-only" is a property of the design and
not a promise in a comment.

Everything a reader could misread is decided in `alignment.py` and
`service.py`, which are plain Python and tested as such. These functions
resolve who is asking, which day, and which template.
"""

from __future__ import annotations

from django.http import Http404
from django.shortcuts import render

from . import access, alignment, contracts, service
from .compat import page_context, signed_in

#: The nav entry these pages mark as current.
SECTION = "department_eod"

#: None by default - see compat.py. Overridden by `"permission"` in the
#: access file once a permission exists and has been approved.
PERMISSION = None


def _scope(request, config):
    return access.resolve_scope(
        request.user.get_username(), config,
        is_superuser=bool(getattr(request.user, "is_superuser", False)))


def _permission():
    cfg = access.load_config()
    return cfg.get("permission") or PERMISSION


@signed_in(PERMISSION)
def index(request):
    """Department Overview: every department this user may open."""
    config = access.load_config()
    scope = _scope(request, config)
    day, day_note = service.parse_day(request.GET.get("day"))

    reports, notes = service.overview(scope, day)
    if day_note:
        notes.insert(0, day_note)

    return render(request, "department_eod/overview.html", page_context(
        request, SECTION, "Department EOD Validation",
        reports=reports,
        notes=notes,
        day=day,
        recent_days=service.recent_days(day),
        scope=scope,
        source_name=contracts.SOURCE_NAME,
        source_view=contracts.SOURCE_VIEW,
        tabs=access.visible_departments(scope),
        current_slug="",
    ))


@signed_in(PERMISSION)
def department(request, slug):
    """One department tab."""
    dept = contracts.department(slug)
    if dept is None:
        raise Http404(f"no department tab named '{slug}'")

    config = access.load_config()
    scope = _scope(request, config)
    if not scope.may_open(slug):
        # 404, not 403: whether a department exists is not something a user
        # without access to it needs to learn from this page.
        raise Http404(f"no department tab named '{slug}' for this user")

    day, day_note = service.parse_day(request.GET.get("day"))
    report = service.department_report(dept, day, scope=scope)

    notes = [day_note] if day_note else []
    if report.mapping_status != contracts.CONFIRMED:
        notes.append(
            f"Mapping is {report.mapping_status}. {report.mapping_note} "
            f"Needed: {report.mapping_owed}.")
    if report.roster_absent:
        notes.append(
            f"{len(report.roster_absent)} of "
            f"{len(dept.source_staff_ids)} people on this tab's roster have "
            f"no row in the source for this day (staff_id "
            f"{', '.join(str(i) for i in report.roster_absent)}). They are "
            f"absent from the reading, which is not the same as having "
            f"nothing to do - the table below is not the whole team.")
    if report.no_proof_anywhere:
        notes.append(
            "No proof event was recorded for anyone in this department on "
            "this day. That is a statement about how the task board was "
            "used, not about whether work was done.")
    notes.append(
        "Validation reads NOT VERIFIED for every row: no BLOS threshold for "
        "EOD validation has been approved, so there is nothing to judge "
        "against.")

    staleness = alignment.staleness_days(day, report.source_max_day)

    return render(request, "department_eod/department.html", page_context(
        request, SECTION, f"{dept.label} - EOD Validation",
        report=report,
        notes=notes,
        day=day,
        recent_days=service.recent_days(day),
        scope=scope,
        staleness=staleness,
        source_name=contracts.SOURCE_NAME,
        source_view=contracts.SOURCE_VIEW,
        tabs=access.visible_departments(scope),
        current_slug=slug,
    ))
