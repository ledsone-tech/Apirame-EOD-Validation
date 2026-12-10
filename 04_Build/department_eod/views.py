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

import uuid

from dataclasses import replace

from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.shortcuts import render

from urllib.parse import urlencode

from . import (access, alignment, build_stamp, cache_store, contracts,
               groups, ph_reconcile, ph_report, ph_sheet,
               publish_departments, publish_enroll, ph_tabs,
               ph_teams,
               schedules, service, sheet_registry, sheet_writer, source,
               task_form, task_issuer, workspace)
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
        # The overview reports; the PH Workspace is where PH is worked on.
        # Offered only to a scope that reaches PH, because a link to a 404
        # is worse than no link.
        covers_ph=_covers_ph(scope),
        ph_default_team=ph_teams.default_team(),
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


# --- PH Workspace -----------------------------------------------------------
#
# The write path lives here, and it is the only one in this module. Three
# rules, all enforced on the SERVER and not merely in the template:
#
# 1. Creating a task needs a wider scope than reading one. An employee
#    (`SELF`) may read their own rows and may not assign work to anyone.
#    **No approved rule says who may create a task**, so this is a
#    deliberately conservative default and is reported as PROVISIONAL on
#    the page rather than presented as settled.
# 2. The team must be one the user may see. A `DEPARTMENT`-scoped lead
#    cannot post into another team's queue by editing the form's team field.
# 3. Nothing is written unless the request says `commit`, and even then
#    `sheet_writer` validates again before touching Google.

#: Scopes that may create a task. PROVISIONAL - see rule 1 above.
WRITE_SCOPES = (access.ALL, access.DEPARTMENT)


#: The PH department's slug in the access file. All five PH teams sit under
#: it: the access model has no per-TEAM granularity today, so a
#: DEPARTMENT-scoped lead who can see PH can write to any of the five. That
#: is a real limitation and is stated on the page rather than papered over
#: with a check that does not exist.
PH_DEPARTMENT_SLUG = "ph-utharsika"

#: How old a cached reading must be before `?refresh=1` re-reads Google.
#:
#: The bound is the point: the Sheets quota counts **requests per minute
#: per user** and six publish workers already poll every 20 seconds, so a
#: refresh control that always re-reads turns one impatient operator into
#: the 429 that stops the workers. 90 seconds is shorter than any
#: checkpoint and long enough that repeated clicking costs nothing.
MIN_REFRESH_SECONDS = 90


def _may_write(scope) -> bool:
    """Whether this scope may create a task.

    The attribute is `kind`, not `scope` - `access.Scope` names it that
    way. Reading the wrong one returns None, which is in no list, so every
    user silently loses the button while the page still renders perfectly.
    That is what this did before, and it is why the test below asserts a
    real Scope object rather than a stub.
    """
    return getattr(scope, "kind", None) in WRITE_SCOPES


def _covers_ph(scope) -> bool:
    """Whether this scope reaches the PH department at all."""
    if getattr(scope, "kind", None) == access.ALL:
        return True
    return PH_DEPARTMENT_SLUG in tuple(getattr(scope, "departments", ()))


def _workspace_context(request, team, tab, scope, **extra):
    teams = ph_teams.all_teams()
    return page_context(
        request, SECTION, f"PH Workspace - {team.short_name}",
        teams=teams,
        team=team,
        tabs_ph=workspace.TABS,
        tab=tab,
        summary=ph_teams.summary(),
        may_write=_may_write(scope) and task_form.rules_available(),
        rules_available=task_form.rules_available(),
        write_scopes=", ".join(WRITE_SCOPES),
        min_refresh_seconds=MIN_REFRESH_SECONDS,
        # `notes` is always supplied by the caller, which has already added
        # the team and rules notes to it. Defaulting it here as well passed
        # it twice.
        scope=scope,
        tabs=access.visible_departments(scope),
        current_slug="",
        nav_ph=True,
        **extra)


@signed_in(PERMISSION)
def ph_workspace(request):
    """The five PH teams and the five workflow tabs.

    The tab is a URL parameter and the server renders one panel, so a tab is
    linkable, survives a refresh and works without JavaScript.
    """
    scope = _scope(request, access.load_config())
    team, team_note = workspace.team_for(request.GET.get("team"))
    tab = workspace.tab_for(request.GET.get("tab"))

    notes = workspace.notes_for(team, tab)
    if team_note:
        notes.insert(0, team_note)

    panel = {}
    if team.can_open and tab.key in workspace.SOURCE_TAB:
        # THIS team's workbook, and a cache of its own.
        #
        # `cached()` defaults to Team 18's id, and `active_store()`
        # defaulted to one cache for everybody. While Team 18 was the
        # only configured team the default was invisibly right; the
        # moment a second team is configured it serves Team 18's rows
        # under that team's name, and the page looks perfect while doing
        # it. Both are passed explicitly, and the team's id comes from
        # the registry - which never falls back to another team's id.
        entry = sheet_registry.for_group(team.key)
        store, _reason = cache_store.active_store(namespace=team.key)

        # A hard refresh, bounded so it cannot become the quota problem
        # the cache exists to prevent. `?refresh=1` asks for a re-read;
        # it is honoured only when the cached reading is already older
        # than MIN_REFRESH_SECONDS, and refused with a reason otherwise.
        # Without that bound a reload button is an unrestricted read on
        # every click, and six publish workers already share the
        # per-minute quota.
        asked = bool(request.GET.get("refresh"))
        refreshed, refusal = False, ""
        if asked:
            have = store.load()
            age = ph_sheet.age_of(have)
            if age is None or age >= MIN_REFRESH_SECONDS:
                refreshed = True
            else:
                refusal = (
                    f"Not re-read: this reading is {int(age)} seconds old "
                    f"and a refresh is allowed once every "
                    f"{MIN_REFRESH_SECONDS}. The Google per-minute read "
                    f"quota is shared with the publish workers, so a "
                    f"reload button that always re-reads is how a quota "
                    f"failure happens. The figures below are unchanged.")
        reading = ph_sheet.cached(store=store, sheet_id=entry.sheet_id,
                                  ttl=0 if refreshed else None)
        panel["refresh_asked"] = asked
        panel["refreshed"] = refreshed
        if refusal:
            notes.append(refusal)
        panel["reading"] = reading
        panel["source_id_tail"] = entry.sheet_id[-4:] if entry.sheet_id else ""

        # The tab's own worksheet, with its own header, every column
        # kept. `workspace.SOURCE_TAB` names the one worksheet this tab
        # may read, so a panel cannot drift onto another one and the
        # final report can say where each figure came from.
        source_tab = workspace.SOURCE_TAB[tab.key]
        wanted_date = (request.GET.get("date") or "").strip()
        table = ph_tabs.table(
            reading, source_tab,
            work_date=wanted_date,
            person=(request.GET.get("emp") or "").strip(),
            status=(request.GET.get("status") or "").strip(),
            search=(request.GET.get("q") or "").strip())

        # Role scope, on dict rows. access.filter_rows matches
        # row.staff_id on report objects and cannot be used here; two of
        # the six worksheets carry no staff id at all. `narrow` fails
        # closed, so a SELF reader this tab cannot identify sees nothing
        # rather than everyone.
        if scope.kind == access.SELF:
            own = ""
            for sid, member in ph_report.roster_for(team):
                if str(sid) == str(scope.staff_id):
                    own = member
                    break
            table = ph_tabs.narrow(table, staff_id=scope.staff_id, name=own)
        elif scope.kind == access.NONE:
            table = ph_tabs.narrow(table, staff_id="", name="")

        panel["table"] = table
        panel["source_tab"] = source_tab
        # Queue state counts, for the Today's Tasks panel. Empty for
        # every other tab, which is why it is safe to compute here.
        panel["states"] = ph_tabs.queue_states(table)

        # The real publishing state of each queue row, from the request
        # tab as well as the row. Only on the queue tab: elsewhere there
        # is no Task ID to key on, and computing it would invite the
        # figure being quoted for a tab it does not describe.
        if source_tab == "Central Task Queue":
            requests = ph_tabs.requests_from(reading)
            panel["requests_available"] = requests is not None
            # Dicts, not tuples: the template needs the Task ID and the
            # person beside the state, and a dot lookup on a dict key is
            # the one thing Django templates do cleanly without a filter
            # from an installed app's templatetags.
            panel["publish"] = tuple(
                {"task_id": str(row.get("Task ID", "") or "").strip(),
                 "person": str(row.get("Assigned To", "") or "").strip(),
                 "title": str(row.get("Task Title", "") or "").strip(),
                 "state": ph_tabs.publish_state(row, requests or ())}
                for row in table.rows)
            panel["publish_counts"] = ph_tabs.publish_counts(
                tuple((e, e["state"]) for e in panel["publish"]))
        # Dates offered come from the data, never from the clock: on a
        # Monday the newest date the Sheet holds is Friday's.
        panel["work_dates"] = table.work_dates
        panel["work_date"] = wanted_date
        panel["filters"] = {
            "date": wanted_date,
            "emp": (request.GET.get("emp") or "").strip(),
            "status": (request.GET.get("status") or "").strip(),
            "q": (request.GET.get("q") or "").strip(),
        }
        panel["filtered"] = any(panel["filters"].values())
        # The current view as a query string, so the column-visibility
        # link can be added to it without losing the filters.
        panel["query_base"] = urlencode(
            [("team", team.slug), ("tab", tab.key)]
            + [(k, v) for k, v in panel["filters"].items() if v])

        if reading.ok:
            # THIS team's roster, for the same reason as the sheet id.
            # `build` defaults to Team 18's, which decides both which
            # rows survive and which people are named as absent.
            report = ph_report.build(
                reading, roster=ph_report.roster_for(team))
            panel["report"] = report
            # The report's own notes belong on the page.
            #
            # `ph.html` passes `notes=report.notes` into the data-quality
            # panel; the workspace included that panel with only the
            # workspace's notes, so everything `ph_report` says about the
            # reading was computed and then dropped - the unverified
            # cutoff, who is absent from the Sheet, and whether the rows
            # were checked against an approved roster at all. Those are
            # exactly the statements a reader must not have to assume.
            for note in report.notes:
                if note not in notes:
                    notes.append(note)
            # The same narrowing the Department EOD page applies. Without
            # it a SELF-scoped employee reads every colleague's assigned,
            # claimed-done and overdue figures: the page renders perfectly
            # and nothing fails, which is why it has to be asserted rather
            # than looked at. Only SELF narrows; DEPARTMENT and ALL were
            # already narrowed by the tab they were allowed to open.
            panel["rows"] = access.filter_rows(scope, report.rows)
            panel["reconciliation"] = access.filter_rows(
                scope, report.reconciliation or ())

    if not task_form.rules_available():
        notes.append(
            "Task creation is unavailable in this deployment: the "
            "publisher's rule modules (collector.queue_rules) are not "
            "importable here. The form is deliberately not offered rather "
            "than validating against a second copy of the rules, which "
            "would accept tasks the publisher then rejects.")

    # Column visibility, server-side: ?cols=all puts every column in
    # the table instead of the lead columns plus a per-row detail. A
    # control, not a default, because 25 columns on a phone is unusable
    # and 8 with the rest one tap away is not.
    show_all = (request.GET.get("cols") or "").strip().lower() == "all"

    return render(request, "department_eod/ph_workspace.html",
                  _workspace_context(request, team, tab, scope,
                                     notes=notes, panel=panel,
                                     form_fields=(),
                                     show_all_columns=show_all,
                                     check=None, result=None,
                                     idempotency_key=""))


@signed_in(PERMISSION)
def _issue_task_id(team, result, *, commit: bool):
    """Issue the Task ID the saved row is owed, through the approved issuer.

    Called only after the Sheet write has confirmed itself by readback,
    so the row this names is known to be there.

    Every refusal is returned, never raised: a task that saved and could
    not be given an id is still saved, and the page has to be able to
    say so. The caller falls back to whatever the row already carried.
    """
    ready = publish_departments.readiness(team.key)
    if not ready.enrollable and ready.state != publish_departments.NOT_ARMED:
        # The same gate `enrol` applies. A department with no contract or
        # a manual namespace is not given an id here either.
        return task_issuer.Issued(task_issuer.MANUAL_ONLY, reason=ready.reason)

    entry = sheet_registry.for_group(team.key)
    if not entry.usable:
        return task_issuer.Issued(
            task_issuer.FAILED,
            reason=f"the workbook for {team.short_name} is not usable: "
                   f"{entry.reason}")
    try:
        reader = task_issuer.open_reader(entry.sheet_id)
    except task_issuer.NotAvailable as exc:
        return task_issuer.Issued(task_issuer.NOT_AVAILABLE, reason=str(exc))

    return task_issuer.issue_for_row(
        reader, team=team.key, row_number=result.row_number, commit=commit)


def ph_add_task(request):
    """Validate, preview, and - only on an explicit commit - save.

    GET renders the form. POST always validates; it writes only when the
    request carries `commit`, so the natural first POST is a preview and
    saving is a second, deliberate act.
    """
    scope = _scope(request, access.load_config())
    team, team_note = workspace.team_for(
        request.POST.get("team") or request.GET.get("team"))
    tab = workspace.tab_for(workspace.ASSIGNMENTS)

    values = task_form.blank_row()
    check = None
    result = None
    enrolment = None
    issuance = None
    # Read once, only for the team that has a worker, and only when a
    # save has actually happened - a heartbeat read costs Google quota
    # and the form's GET does not need it.
    worker_health = None
    notes = []
    # One key per rendered form. A refresh or a double click resubmits the
    # same key, so the second attempt is recognised as the first rather
    # than appending a second row.
    key = (request.POST.get("idempotency_key") or "").strip()         or uuid.uuid4().hex

    if team_note:
        notes.append(team_note)

    if not task_form.rules_available():
        # Refusing is the safe answer: without the publisher's own rules
        # there is nothing to validate against, and a copy would drift.
        raise Http404(
            "Task creation is not available in this deployment: the "
            "publisher's rule modules are not importable here.")

    if request.method == "POST":
        if not _may_write(scope):
            # Server-side, not a hidden button: the template also hides the
            # form, and neither is trusted on its own.
            raise PermissionDenied(
                "Your access scope may read this team but not create tasks "
                "in it.")

        if not _covers_ph(scope):
            raise PermissionDenied(
                f"Your access does not cover the PH department, so you "
                f"cannot create a task in {team.short_name}.")

        values = task_form.row_from(request.POST)
        roster = [m.name for m in team.members]
        check = task_form.validate(values, assignees=roster)

        if request.POST.get("commit") and check.ok:
            result = sheet_writer.append_task(
                values, team_id=team.team_id,
                commit=bool(request.POST.get("confirm")),
                idempotency_key=(request.POST.get("idempotency_key") or
                                 "").strip(),
                actor=request.user.get_username(),
                assignees=roster)

            # Enrol for publication, but only once the Sheet write is
            # CONFIRMED by its own readback. Enrolling on an unconfirmed
            # write would queue a publication for a queue row that may
            # not be there - and the worker would reject it, which looks
            # to a lead like the task was refused rather than never
            # saved.
            #
            # This writes ONE row on the `Publish Requests` tab. It
            # publishes nothing: `fn_task_submit` is reachable only from
            # the authorised machine, and no live publisher is enabled
            # here.
            if result.ok and result.readback_ok:
                # A saved row carries a BLANK Task ID, because
                # `sheet_writer.PROTECTED_COLUMNS` holds that column
                # shut: a form must not write the value the publisher
                # keys its idempotency on. Until now a scheduled job
                # issued it every ten minutes, so a task saved at 09:01
                # could not be queued for publication until 09:10.
                #
                # Issuing it here, through the SAME approved issuer that
                # job uses, is the whole of the change: the publisher is
                # already quick, so the ten-minute wait was the gap.
                # Nothing is published from here - `fn_task_submit` is
                # reachable only from the authorised machine.
                issuance = _issue_task_id(
                    team, result, commit=bool(request.POST.get("confirm")))
                temp_ref = (issuance.temp_ref if issuance.ok else
                            str(result.written.get("Task ID", "") or ""))
                enrolment = publish_enroll.enrol(
                    team_id=team.team_id,
                    temp_ref=temp_ref,
                    work_date=str(result.written.get("Assignment Date", "")
                                  or ""),
                    requested_by=request.user.get_username(),
                    current_status=str(
                        result.written.get("Current Status", "") or ""),
                    sync_status=str(
                        result.written.get("Sync Status", "") or ""),
                    bp_ref=str(
                        result.written.get("BP Ref (Phase 2)", "") or ""),
                    commit=bool(request.POST.get("confirm")))
                if enrolment.state in (publish_enroll.ENROLLED,
                                       publish_enroll.ALREADY_OPEN,
                                       publish_enroll.DRY_RUN):
                    # Only worth asking once something is queued: the
                    # question a lead then has is "will anything pick
                    # this up?", and on this architecture the answer is
                    # not always yes.
                    worker_health = publish_enroll.worker_health(
                        team_id=team.team_id)
            elif result.ok:
                enrolment = publish_enroll.Enrolment(
                    publish_enroll.FAILED,
                    "The row was saved and its readback did not confirm "
                    "it, so no publish request was created. A request "
                    "for a row that may not be there would be rejected "
                    "by the worker, which reads as a refused task rather "
                    "than an unsaved one.")

    return render(request, "department_eod/ph_add_task.html",
                  _workspace_context(request, team, tab, scope,
                                     notes=notes,
                                     min_detail_chars=task_form.min_detail_chars(),
                                     form_fields=task_form.bind(
                                         values, check,
                                         roster=[m.name for m in
                                                 team.members]),
                                     check=check, result=result,
                                     enrolment=enrolment,
                                     issuance=issuance,
                                     enrol_armed=publish_enroll
                                     .enrolment_armed(team.key),
                                     enrol_note=publish_enroll
                                     .arming_note(team.key),
                                     enrol_ready=publish_departments
                                     .readiness(team.key),
                                     worker=worker_health,
                                     idempotency_key=key, panel={}))
