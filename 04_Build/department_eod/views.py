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

from dataclasses import replace

from django.http import Http404
from django.shortcuts import render

from . import (access, alignment, build_stamp, cache_store, contracts,
               groups, ph_reconcile, ph_report, ph_sheet, schedules,
               service, source)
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

    # Land on a day that has something to read. Only when the visitor asked
    # for no day at all: an explicitly requested date is never swapped for
    # another, which is a promise `service.parse_day` already makes.
    if not request.GET.get("day"):
        better, switch_note = service.landing_day(reports, day)
        if better != day:
            day = better
            reports, notes = service.overview(scope, day)
            notes.insert(0, switch_note)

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


def _age(seconds):
    """A human age for the freshness line. Never a bare number of seconds."""
    if seconds is None:
        return "an unknown time"
    seconds = int(seconds)
    if seconds < 90:
        return f"{seconds}s"
    if seconds < 5400:
        return f"{seconds // 60} min"
    return f"{seconds // 3600} h {(seconds % 3600) // 60} min"


@signed_in(PERMISSION)
def ph_utharsika(request):
    """PH / Utharsika, from the approved Google Sheet.

    The Sheet is the authority for EOD submission. The board snapshot is
    read afterwards for reconciliation only, and a board failure never stops
    the page: the Sheet figures render either way.
    """
    slug = "ph-utharsika"
    dept = contracts.department(slug)
    config = access.load_config()
    scope = _scope(request, config)
    if not scope.may_open(slug):
        raise Http404(f"no department tab named '{slug}' for this user")

    requested = (request.GET.get("day") or "").strip()

    # Ask for the archive pair of the date being looked at, so a past day
    # keeps its task detail. The reader only goes to the source when the
    # cache lacks them, so this costs nothing on a warm cache and is what
    # rehydrates one that a restart wiped.
    # Which cache is running is a deployment fact, not a code one: a shared
    # backend where one is configured, local disk otherwise. `cache_reason`
    # is non-empty only for the weaker choice, and it is shown on the page,
    # because a per-instance cache on a serverless host reads the source on
    # every request and meets the read quota.
    store, cache_reason = cache_store.active_store()

    extra = ph_sheet.archive_tabs_for(requested) if requested else ()
    reading = ph_sheet.cached(extra_tabs=extra, store=store)
    dates = ph_report.available_dates(reading) if reading.ok else ()
    work_date = requested if requested in dates else (dates[0] if dates
                                                      else requested)

    # With no explicit date the newest is shown, and its archives were not
    # asked for above because the date was not known yet. One more pass,
    # only when something is actually missing.
    if work_date and not requested:
        want = ph_sheet.archive_tabs_for(work_date)
        if any(tab not in reading.tabs for tab in want):
            reading = ph_sheet.cached(extra_tabs=want, store=store)

    report = ph_report.build(reading, work_date or None)

    # Only when live. On synthetic data there is no quota to meet, and the
    # warning would be noise on a page that already says it is a rehearsal.
    if cache_reason and ph_sheet.source_mode() == ph_sheet.LIVE:
        report = replace(report, notes=report.notes + (cache_reason,))

    # The same narrowing the board-backed tabs get. Without it a SELF-scope
    # employee opening their own tab would read the whole team's submission
    # record, which is the one thing SELF exists to prevent. Only SELF
    # narrows; DEPARTMENT and ALL were already decided by may_open above.
    visible = access.filter_rows(scope, report.rows)
    if len(visible) != len(report.rows):
        report = replace(
            report, rows=visible,
            notes=report.notes + (
                f"Showing {len(visible)} of {len(report.rows)} people: your "
                f"access is limited to your own row. That is an access "
                f"limit, not a statement about the rest of the team.",),
            roster_absent=())

    # Reconciliation, and only reconciliation. A board that cannot be read
    # leaves the Sheet's figures exactly as they are.
    reconciliation = None
    if report.is_available:
        board_rows, _latest = source.read_department(dept, report.work_date)
        reconciliation = ph_reconcile.build(
            report.rows, board_rows.rows,
            board_state=board_rows.state, board_error=board_rows.error,
            board_source=(f"staging_ai.eod_task_alignment_daily "
                          f"{report.work_date}"))
        report = replace(report, reconciliation=reconciliation)

    return render(request, "department_eod/ph.html", page_context(
        request, SECTION, "PH / Utharsika - EOD Validation",
        report=report,
        dates=dates,
        workbook_title=reading.title,
        team_label=ph_report.TEAM_LABEL,
        roster_size=len(ph_report.ROSTER),
        freshness={"state": reading.state,
                   "read_at": reading.read_at,
                   "age": _age(reading.age_seconds)},
        scope=scope,
        tabs=access.visible_departments(scope),
        current_slug=slug,
        day=report.work_date,
        recent_days=dates,
    ))


@signed_in(PERMISSION)
def department(request, slug):
    """One department tab. PH is served by its own Sheet-backed view."""
    if slug == "ph-utharsika":
        return ph_utharsika(request)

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


@signed_in(PERMISSION)
def group_overview(request):
    """The eight configured groups, and how far each one actually is.

    This page exists to answer one question honestly: which of these can you
    open, and why not the rest. A configuration file is not a dashboard, so
    a group that has one is listed as `CONFIG_ONLY` and its link is absent
    rather than dead. Where two config files disagree about a roster, the
    disagreement is shown rather than resolved.
    """
    scope = _scope(request, access.load_config())
    all_groups = groups.all_groups()

    notes = [
        "A group is listed because this repository holds a pilot file for "
        "it. That proves configuration exists - not that a dashboard, a "
        "reachable source, a verified roster or an approved cutoff does.",
        "Only a group marked DASHBOARD_READY has a page built and tested "
        "against its real source. The rest are prepared, not delivered.",
    ]

    disagreements = groups.roster_disagreements()
    if disagreements:
        for key, name, in_teams, in_pilot in disagreements:
            notes.append(
                f"{name}: config/teams.json says {in_teams} members and the "
                f"pilot file says {in_pilot}. Both numbers are shown below "
                f"as they are stored. Neither has been corrected here - "
                f"which is right is a question for whoever owns those files.")

    return render(request, "department_eod/groups.html", page_context(
        request, SECTION, "Teams and departments",
        groups=all_groups,
        summary=groups.summary(),
        disagreements=disagreements,
        notes=notes,
        scope=scope,
        tabs=access.visible_departments(scope),
        current_slug="",
    ))


@signed_in(PERMISSION)
def schedule_monitor(request):
    """What the scheduled jobs were doing, and how old that knowledge is.

    Read-only, and read from a snapshot rather than from the scheduler: the
    jobs live on an operator workstation that this application cannot query.
    The page therefore states two things separately - the job states, and
    the age of the file they came from. A stale snapshot is labelled stale,
    never presented as current.

    No control is offered. Starting, stopping or re-registering a job from a
    web page would need an approved write contract and an audit trail, and
    neither exists yet.
    """
    scope = _scope(request, access.load_config())
    snapshot = schedules.load()

    notes = [
        "Job state is derived from execution evidence, not from "
        "registration. A task can be registered, enabled, and have never "
        "run - two of these have - so 'registered' is never shown as "
        "healthy.",
        "Exit codes carry the meanings in CONTRACT.md section 5.1. Exit 3 "
        "means the job ran correctly and is reporting that a row is owed a "
        "human; exit 4 means a source was unavailable and the job refused "
        "to invent a reading. Neither is a failure, and neither is counted "
        "as one.",
        "This page offers no controls. Starting or stopping a job from here "
        "would need an approved write contract and an audit trail.",
    ]

    if snapshot.ok:
        if snapshot.host:
            notes.append(
                f"Every job below runs on one machine ({snapshot.host}). "
                f"Publishing, validation and gate recovery stop when it is "
                f"off, and nothing here monitors whether it is on.")
        if not snapshot.is_fresh:
            notes.append(
                "This snapshot is older than an hour. The shortest cadence "
                "among these jobs is 15 minutes, so it has already missed "
                "several runs: treat every state below as last known, not "
                "as current.")

    return render(request, "department_eod/schedules.html", page_context(
        request, SECTION, "Schedule monitor",
        build=build_stamp.load(),
        snapshot=snapshot,
        counts=snapshot.counts() if snapshot.ok else {},
        not_covered=snapshot.not_covered if snapshot.ok else (),
        attention=snapshot.needing_attention if snapshot.ok else (),
        states=schedules,
        notes=notes,
        scope=scope,
        tabs=access.visible_departments(scope),
        current_slug="",
    ))
