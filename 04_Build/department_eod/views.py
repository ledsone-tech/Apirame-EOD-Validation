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
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import render

from urllib.parse import urlencode

from . import (access, alignment, build_stamp, cache_store, contracts,
               groups, ph_kpis, ph_present, ph_reconcile, ph_report,
               ph_sheet,
               publish_departments, publish_enroll, ph_tabs,
               ph_teams,
               schedules, service, sheet_registry, sheet_writer, source,
               task_form, workspace)
from .compat import page_context, signed_in

#: The nav entry these pages mark as current.
SECTION = "department_eod"

#: None by default - see compat.py. Overridden by `"permission"` in the
#: access file once a permission exists and has been approved.
PERMISSION = None


def _visible_table(request, reading, team, tab, scope):
    """The rows this request may see: filtered, then narrowed by role.

    Extracted so the page and the CSV export cannot disagree about who
    may see what. They used to be one code path because there was only
    one; the moment the export was added, "the same filters and the same
    scope" became a claim that needed a single implementation to be true.
    Both callers get the same three values from here, in the same order.
    """
    source_tab = workspace.SOURCE_TAB[tab.key]
    wanted_date = (request.GET.get("date") or "").strip()
    table = ph_tabs.table(
        reading, source_tab,
        work_date=wanted_date,
        person=(request.GET.get("emp") or "").strip(),
        status=(request.GET.get("status") or "").strip(),
        search=(request.GET.get("q") or "").strip())

    # Role scope, on dict rows. access.filter_rows matches row.staff_id
    # on report objects and cannot be used here; two of the six
    # worksheets carry no staff id at all. `narrow` fails closed, so a
    # SELF reader this tab cannot identify sees nothing rather than
    # everyone.
    if scope.kind == access.SELF:
        own = ""
        for sid, member in ph_report.roster_for(team):
            if str(sid) == str(scope.staff_id):
                own = member
                break
        table = ph_tabs.narrow(table, staff_id=scope.staff_id, name=own)
    elif scope.kind == access.NONE:
        table = ph_tabs.narrow(table, staff_id="", name="")
    return source_tab, wanted_date, table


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
        sheet_panel=_department_sheet(dept, request),
    ))


def _department_sheet(dept, request):
    """The department's own workbook, rendered like a PH tab, or None.

    A department tab was built on the Postgres source. Some teams keep
    their EOD in a Google Sheet instead, and where that workbook uses
    the layout this application already has a schema for, there is no
    reason to show the team an empty table and no reason to write a
    second renderer: the same tabs, KPI and paging code serves it.

    Returns None when the department names no workbook. That is the
    normal case and not a failure - it is why this returns None rather
    than an error panel.
    """
    if not getattr(dept, "sheet_group", ""):
        return None
    entry = sheet_registry.for_group(dept.sheet_group)
    panel = {"group": dept.sheet_group, "configured": entry.usable,
             "reason": entry.reason}
    if not entry.usable:
        return panel

    reading = ph_sheet.cached(sheet_id=entry.sheet_id)
    table = ph_tabs.table(reading, ph_kpis.TAB)
    panel["source_state"] = reading.state
    panel["tab"] = ph_kpis.TAB
    panel["table"] = table

    wanted_date = request.GET.get("work_date", "")
    panel["kpis"] = ph_kpis.kpis_for(table, chosen_date=wanted_date)
    panel["kpi_groups"] = ph_kpis.groups_for(table)

    picked = ph_present.chosen_columns(table, request.GET.getlist("cols"))
    shown = picked or table.lead_columns
    panel["column_choices"] = ph_present.column_choices(table, shown)
    panel["all_rows"] = len(table.rows or ())
    table, page = ph_present.paginate(
        table, page=request.GET.get("page"), per_page=request.GET.get("per"))
    panel["page"] = page
    panel["shown_columns"] = shown
    panel["rows_view"] = ph_present.rows_for(table, shown)
    panel["hidden_columns"] = max(
        0, len(table.columns or ()) - len(shown or ()))
    return panel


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
    # Narrowed. This page used to render every configured group to every
    # signed-in user - eight names, eight roster sizes and eight
    # readiness states - with `scope` used for the navigation only. A
    # team leader could read the whole company's delivery posture from a
    # page that was never meant to be a disclosure.
    all_groups = tuple(g for g in groups.all_groups()
                       if access.may_open_group(scope, g.key))
    hidden = len(groups.all_groups()) - len(all_groups)

    notes = [
        "A group is listed because this repository holds a pilot file for "
        "it. That proves configuration exists - not that a dashboard, a "
        "reachable source, a verified roster or an approved cutoff does.",
        "Only a group marked DASHBOARD_READY has a page built and tested "
        "against its real source. The rest are prepared, not delivered.",
    ]

    if hidden:
        notes.append(
            f"{hidden} further group(s) exist and are not shown, because "
            f"your access does not include them. The count is given so "
            f"that a short list is not mistaken for the whole company.")

    disagreements = groups.roster_disagreements()
    if disagreements:
        disagreements = tuple(
            d for d in disagreements if access.may_open_group(scope, d[0]))
        for key, name, in_teams, in_pilot in disagreements:
            notes.append(
                f"{name}: config/teams.json says {in_teams} members and the "
                f"pilot file says {in_pilot}. Both numbers are shown below "
                f"as they are stored. Neither has been corrected here - "
                f"which is right is a question for whoever owns those files.")

    return render(request, "department_eod/groups.html", page_context(
        request, SECTION, "Teams and departments",
        groups=all_groups,
        summary=groups.summary(all_groups),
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

    # Narrowed by the job's own `group`, which the exporter already
    # records. Before this the page handed every signed-in user all 26
    # Windows jobs across every department - their names, their last run
    # and their failures. `Snapshot` derives its counts, `not_covered`
    # and `needing_attention` from `jobs`, so replacing `jobs` narrows
    # the whole page rather than only the table.
    hidden_jobs = 0
    if snapshot.ok:
        from dataclasses import replace as _replace
        visible = tuple(j for j in snapshot.jobs
                        if access.may_open_group(scope, j.group))
        hidden_jobs = len(snapshot.jobs) - len(visible)
        snapshot = _replace(snapshot, jobs=visible)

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

    if hidden_jobs:
        notes.append(
            f"{hidden_jobs} further scheduled job(s) exist on this host "
            f"and are not shown, because your access does not include "
            f"the team or department they belong to. A job this build "
            f"cannot place against either is shown to the main admin "
            f"only, so a short list here is not evidence that the rest "
            f"are healthy.")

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
    """Whether this scope reaches any PH team at all.

    Delegates, so that "can this user reach PH" has one answer in one
    module. It used to ask whether the PH department slug was in
    `scope.departments`, which a TEAM_LEADER never holds - a team leader
    would have been told they do not cover PH while holding a PH team.
    """
    return access.covers_ph(scope)


def _team_for(request, scope, raw):
    """The team this request may open, or `Http404`.

    THE team check for the whole module. Both PH views call it and
    neither resolves a team any other way, because the hole it closes was
    exactly a resolver that did not ask: `workspace.team_for` honours
    whatever `?team=` says, so before this every signed-in reader of the
    PH Workspace could page through all five teams' workbooks by editing
    one query parameter, whatever their scope said.

    `Http404`, not `PermissionDenied`: a 403 on `?team=23` confirms that
    team 23 exists and has a workbook, which is the first thing worth
    knowing if you are trying the parameter in the first place. An
    unauthorised team is answered exactly as a nonexistent one.
    """
    raw = (raw or "").strip()
    if not raw:
        team = access.default_team_for(scope)
        if team is None:
            # Not a 404: the page itself is not the secret, and a reader
            # with no team at all is owed the reason rather than a dead
            # end they will report as a bug.
            raise PermissionDenied(
                "Your access does not include any PH team, so the PH "
                "Workspace has nothing to show you. Ask the main admin "
                "to assign a team or a department.")
        return team, ""

    team, note = workspace.team_for(raw)
    # `workspace.team_for` falls back to the default team when the value
    # is not a team at all. That fallback must be re-checked, or an
    # unauthorised user types `?team=nonsense` and is handed the default
    # team's workbook by the error path.
    if not scope.may_open_team(team.key):
        raise Http404(
            f"no PH team named '{raw}' for this user")
    return team, note


def _workspace_context(request, team, tab, scope, **extra):
    # The switcher, narrowed. The server refuses an unauthorised `?team=`
    # whatever is drawn here, but a switcher offering four teams that
    # answer 404 is its own bug report.
    teams = access.visible_teams(scope)
    return page_context(
        request, SECTION, f"PH Workspace - {team.short_name}",
        teams=teams,
        team=team,
        # The shared sidebar marks the open team with
        # aria-current; it cannot reach into `team` from the host
        # template, so the key is passed plainly.
        current_team_key=team.key,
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
    team, team_note = _team_for(request, scope, request.GET.get("team"))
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
        source_tab, wanted_date, table = _visible_table(
            request, reading, team, tab, scope)

        panel["table"] = table
        panel["source_tab"] = source_tab
        # Summary figures for the validation panel, computed from the
        # table AFTER access.narrow, so a SELF reader's totals describe
        # only the rows that reader may see. Empty for every other tab.
        # One engine for all six tabs, so the cards stay consistent and
        # every one of them is a real figure from a real column.
        panel["kpis"] = ph_kpis.kpis_for(table, chosen_date=wanted_date)
        panel["kpi_groups"] = ph_kpis.groups_for(table)

        # Column choice, then paging - in that order, and both AFTER the
        # KPIs. The figures describe every row the reader may see, not
        # the 25 of them on this page: a card that changed when you
        # turned the page would be read as the day's total and be wrong
        # on every page but the first.
        picked = ph_present.chosen_columns(
            table, request.GET.getlist("cols"))
        panel["picked_columns"] = picked
        shown = picked or table.lead_columns
        panel["column_choices"] = ph_present.column_choices(table, shown)
        panel["all_rows"] = len(table.rows or ())

        table, page = ph_present.paginate(
            table,
            page=request.GET.get("page"),
            per_page=request.GET.get("per"))
        panel["page"] = page
        panel["shown_columns"] = shown
        panel["rows_view"] = ph_present.rows_for(table, shown)
        panel["hidden_columns"] = max(
            0, len(table.columns or ()) - len(shown or ()))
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
def ph_export_csv(request):
    """The rows on screen, as CSV, for the reader who may see them.

    The authorisation is not a repeat of the page's: it is the same
    call. `_visible_table` applies the filters and then `ph_tabs.narrow`,
    so a SELF-scoped reader exports their own rows and a NONE-scoped one
    exports a header and nothing else. Hiding the export button would
    not be a control; this is, because the rows are chosen server-side
    before a byte is written.

    It never re-reads Google. The export is taken from the cached
    reading, so a reader pressing Export repeatedly cannot spend the
    per-minute quota the publish workers share.
    """
    scope = _scope(request, access.load_config())
    team, _note = _team_for(request, scope, request.GET.get("team"))
    tab = workspace.tab_for(request.GET.get("tab"))

    if not team.can_open or tab.key not in workspace.SOURCE_TAB:
        return HttpResponseBadRequest(
            "That team and tab pair has no worksheet to export.")

    entry = sheet_registry.for_group(team.key)
    store, _reason = cache_store.active_store(namespace=team.key)
    # ttl=None: whatever is cached. Never a refresh - see the docstring.
    reading = ph_sheet.cached(store=store, sheet_id=entry.sheet_id)

    source_tab, wanted_date, table = _visible_table(
        request, reading, team, tab, scope)

    if not ph_present.is_ok(table) and not getattr(table, "columns", ()):
        return HttpResponseBadRequest(
            f"The {source_tab} worksheet did not answer, so there is "
            f"nothing to export. This is not an empty export: it is a "
            f"source that could not be read.")

    body = ph_present.to_csv(table)
    name = ph_present.csv_filename(team.slug, tab.key, wanted_date)
    response = HttpResponse(body, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{name}"'
    # The count the file holds, so a truncated download is detectable
    # without opening it.
    response["X-Row-Count"] = str(len(table.rows or ()))
    return response


@signed_in(PERMISSION)
def ph_add_task(request):
    """Validate, preview, and - only on an explicit commit - save.

    GET renders the form. POST always validates; it writes only when the
    request carries `commit`, so the natural first POST is a preview and
    saving is a second, deliberate act.
    """
    scope = _scope(request, access.load_config())
    team, team_note = _team_for(
        request, scope,
        request.POST.get("team") or request.GET.get("team"))
    tab = workspace.tab_for(workspace.ASSIGNMENTS)

    values = task_form.blank_row()
    check = None
    result = None
    enrolment = None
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

        # Per TEAM, not per department. `_team_for` has already refused a
        # team this scope may not open, so this is the second of two
        # checks on the same fact and deliberately so: the read path and
        # the write path must not be able to disagree about who may touch
        # a team's queue, and a future edit that loosens one will still
        # meet the other.
        if not scope.may_open_team(team.key):
            raise PermissionDenied(
                f"Your access does not include {team.short_name}, so you "
                f"cannot create a task in that team.")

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
                enrolment = publish_enroll.enrol(
                    team_id=team.team_id,
                    temp_ref=str(result.written.get("Task ID", "") or ""),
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
                                     enrol_armed=publish_enroll
                                     .enrolment_armed(team.key),
                                     enrol_note=publish_enroll
                                     .arming_note(team.key),
                                     enrol_ready=publish_departments
                                     .readiness(team.key),
                                     worker=worker_health,
                                     idempotency_key=key, panel={}))
