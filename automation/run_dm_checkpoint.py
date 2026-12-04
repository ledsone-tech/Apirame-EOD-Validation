"""Digital Marketing checkpoint: status, and a local preview.

    python automation/run_dm_checkpoint.py --status
    python automation/run_dm_checkpoint.py --preview --checkpoint 0900

    python automation/run_dm_checkpoint.py --live --checkpoint 0900

`--live` exists now that the workbook does and the morning cutoff is
approved, but **the flag alone cannot publish.** Live writing is turned
on by `live_reporting_enabled: true` in the team's credential file
outside the repository, so `--live` typed by accident - or left in a
scheduled job's arguments before anyone meant it - still runs dry. The
flag asks; the file permits.

What `--status` answers
-----------------------
Everything a production-readiness review asks, from the real files on
this machine: is the roster complete, do the sixteen sheets resolve, is
there a DM workbook configured, is it a different workbook from Team
18's, can the task database be reached, and which values are approved
rather than merely present.

What `--preview` does
---------------------
Reads the sixteen My Work sheets and - when a DM delivery file exists -
the task database, read-only, and renders the eight tabs to a local JSON
file. Google is never written to. The same `source_gate` rule applies as
in production: a source that did not answer produces no rows, and the
tabs built from it are reported HELD rather than empty.

Exit codes: 0 ok, 2 setup or usage error, 3 nothing to do,
4 a required source was unavailable.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                      # noqa: E402
from collector import dm_dashboard_eod as dd           # noqa: E402
from collector import dm_eod_match as dmm              # noqa: E402
from collector import dm_escalation as desc            # noqa: E402
from collector import dm_expectation as dex            # noqa: E402
from collector import dm_ledger as dl                   # noqa: E402
from collector import dm_queue as dq                    # noqa: E402
from collector import dm_roster                         # noqa: E402
from collector import dm_sources as ds                  # noqa: E402
from collector import dm_task_report as dtr             # noqa: E402
from collector import dm_workbook as dw                 # noqa: E402
from collector import dm_writer as dwr                  # noqa: E402
from collector import live_team18 as live              # noqa: E402
from collector import mywork_sheet as mw                # noqa: E402
from collector import source_gate as sg                # noqa: E402
from collector import team_profile as tp               # noqa: E402
import delivery_worker as dwk                          # noqa: E402
from collector import workbook_guard as wg             # noqa: E402

PREVIEW_DIR = ROOT / "03_Data"

#: The cross-job DM lock. Outside the repository, beside the
#: credential files, because it is machine state and not source.
DM_LOCK = Path.home() / ".eod_secrets" / "dm_checkpoint.lock"

#: The run-key labels. Identifiers, not clocks: `ASSIGNMENT_0900` keeps
#: naming the morning checkpoint whatever its cutoff becomes.
CHECKPOINT_LABELS = {"0900": "ASSIGNMENT_0900", "1500": "EOD_1500",
                     "1755": "DASHBOARD_EOD_1755"}

#: How far after a cutoff a reading still counts as that cutoff's snapshot.
#: The trigger fires at HH:MM:30 and collection takes a minute or two over
#: sixteen sheets and two queries, so a genuine run finishes a few minutes
#: past the hour. Beyond this the reading is labelled RETROSPECTIVE on the
#: `Daily Archive Index`, because a board read at 09:47 is not what the
#: employee saw at 09:00.
GRACE_MINUTES = 10

#: Which checkpoint OWNS each pinned tab. A checkpoint writes only its own.
#:
#: Without this the 09:00 run called `write_block` on `15-00 EOD Validation`
#: with zero rows, and `write_block` cleared the data region first - so
#: every morning run wiped the previous afternoon's EOD validation. The
#: history merge alone does not fix it: merging an empty block still
#: removes that work date's rows. The morning checkpoint simply has no
#: business writing the afternoon's tab.
SNAPSHOT_TAB_OWNER = {
    "09-00 Assignment QA": "0900",
    "15-00 EOD Validation": "1500",
    dw.DASHBOARD_TAB: "1755",
    # Owned by the 17:55 sweep as well, and this entry is what stops
    # every OTHER checkpoint writing it. Without it the 15:00 run wrote
    # the tab with zero rows on 2026-11-26 and destroyed the 24
    # November block - "no rows" is not "zero rows", and a tab nobody
    # at this checkpoint has data for must be left alone, not cleared.
    #
    # It is still APPEND-ONLY rather than a work-date snapshot: the
    # owner map answers "may this checkpoint write it", the append
    # answers "how".
    dw.EOD_SUMMARY_TAB: "1755",
}

#: Tabs whose figures are PINNED to a checkpoint's cutoff. `--only` may
#: never rewrite one.
#:
#: `09-00 Assignment QA` counts what each employee had AT 09:00 and
#: `15-00 EOD Validation` judges the day against the 15:00 deadline.
#: Rebuilding either at 11:53 from 11:53 data produces a number that
#: looks like a checkpoint reading and is not one - and on the Team 18
#: workbook that is precisely how a task created at 09:11 would have
#: walked into the morning snapshot.
#:
#: The other tabs are a picture of NOW and say so in their own
#: `Collected At` column, so refreshing them claims nothing about a
#: cutoff.
SNAPSHOT_TABS = ("09-00 Assignment QA", "15-00 EOD Validation",
                 dw.DASHBOARD_TAB, dw.REPORT_TAB)

#: What `--only` with no names refreshes: everything that is a picture
#: of now.
REFRESHABLE = ("Today's Assignments", "Employee Task Updates",
               "Late Arrival Reconciliation", "DM Sheet Links",
               "Source Health")


def _profile() -> tp.TeamProfile:
    return tp.get_profile("dm")


# ---------------------------------------------------------------------------
# --status
# ---------------------------------------------------------------------------

#: Roles an unattended job must never hold. Imported from the one list
#: rather than retyped, so this file cannot hold a second opinion about
#: it. The DM reader does NOT refuse them - see `_role_report`.
from collector import ph_reader as _phr                  # noqa: E402

FORBIDDEN_DB_ROLES = _phr.FORBIDDEN_USERS


def _role_report(db) -> dict:
    """Which role the DM task-database session actually holds.

    `--status` used to say `CONNECTED` and stop there, which is the
    smaller half of the answer. Connecting proves a socket opened and a
    password was accepted; it says nothing about what that password can
    do. On 2026-11-26 this session's role was `ops_admin`, holding 5,733
    INSERT / UPDATE / DELETE / TRUNCATE grants.

    Two things keep that from being a write path, and both are real:
    `live_team18.LiveDb` opens the session `readonly=True`, and
    `collector.sources.assert_read_only` refuses any statement that does
    not begin with a read verb. What is NOT in force is the name
    refusal: `ph_reader.build_dsn` screens against `FORBIDDEN_USERS` and
    the DM path does not go through it.

    This function only REPORTS. Turning the refusal on would stop the
    installed preview jobs reading the database from their next run, and
    which role they should hold is an owner's decision - `CONTRACT.md`
    open item DM-1 - not one to take inside a status command.
    """
    try:
        rows = db.query("SELECT current_user AS usr", {})
        role = str(rows[0]["usr"]) if rows else ""
    except Exception as exc:                            # noqa: BLE001
        return {"role": "UNKNOWN",
                "role_state": "UNKNOWN",
                "role_detail": f"could not read current_user: "
                               f"{type(exc).__name__}"}
    if role in FORBIDDEN_DB_ROLES:
        return {
            "role": role,
            "role_state": "FORBIDDEN_ROLE_IN_USE",
            "role_detail": (
                f"{role!r} is in collector.ph_reader.FORBIDDEN_USERS - a "
                f"role an unattended job must never hold. The DM reader "
                f"applies no name refusal (that guard is in "
                f"ph_reader.build_dsn, which the DM path does not use), "
                f"and config/dm_pilot.json records no privileged-role "
                f"authorisation. The session is still opened readonly=True "
                f"and every statement passes sources.assert_read_only, so "
                f"this is not a write path - but the grants are present "
                f"and nobody signed for them. CONTRACT.md DM-1."),
        }
    return {"role": role, "role_state": "OK",
            "role_detail": "not a role FORBIDDEN_USERS names"}


def _installed_report(*task_names: str) -> dict:
    """Whether the Windows tasks exist, asked of Windows.

    This was the literal string `"NOT INSTALLED (needs approval)"`, which
    was false from the moment the two preview jobs were registered and
    would have stayed false however many were added. The same family of
    fault as the D7 breach this project already fixed: a hard-coded value
    standing in for one that has to be derived.
    """
    import shutil
    import subprocess

    exe = shutil.which("schtasks")
    if not exe:
        return {"installed": "UNKNOWN (schtasks not available)",
                "installed_detail": "not a Windows host, or no schtasks"}
    found, missing = [], []
    for name in task_names:
        try:
            done = subprocess.run([exe, "/query", "/tn", name],
                                  capture_output=True, text=True,
                                  timeout=30)
        except Exception as exc:                        # noqa: BLE001
            return {"installed": "UNKNOWN (query failed)",
                    "installed_detail": f"{type(exc).__name__}: {exc}"}
        (found if done.returncode == 0 else missing).append(name)
    if not found:
        return {"installed": "NOT INSTALLED",
                "installed_detail": "neither task is registered"}
    state = "INSTALLED" if not missing else "PARTIALLY INSTALLED"
    return {"installed": state,
            "installed_detail": (
                f"registered: {', '.join(found)}"
                + (f"; absent: {', '.join(missing)}" if missing else "")
                + ". Registration is NOT approval to publish: the "
                  "installer registers --preview actions with no --live, "
                  "and live_reporting_enabled must permit a write as well. "
                  "Check the task actions, not only that they exist.")}


def status(profile: tp.TeamProfile) -> dict:
    """Everything a readiness review asks, from the real files."""
    out: dict = {"team": profile.key, "display_name": profile.display_name,
                 "source_scope": profile.source_scope,
                 "checked_at": datetime.now().isoformat(timespec="seconds")}

    # Configuration and roster
    try:
        cfg = checkpoints.settings(team=profile.key, reload=True)
        out["checkpoints"] = cfg.as_dict()
    except Exception as exc:                            # noqa: BLE001
        out["checkpoints"] = {"error": f"{type(exc).__name__}: {exc}"}

    raw = json.loads(profile.config_file.read_text(encoding="utf-8"))
    verification = raw.get("_checkpoint_verification", {})
    out["cutoff_states"] = {
        k: v.get("state") for k, v in verification.items()
        if isinstance(v, dict)}
    out["lead"] = raw.get("lead", {}).get("state", "UNKNOWN")
    # APPROVED, not merely present. An entry is authorised only when it
    # has a staff_id AND approved_by AND approved_at - the same rule
    # collector.task_queue.resolve_publisher applies. Counting entries
    # would report three authorised publishers for Digital Marketing
    # when the true answer is none.
    entries = raw.get("publishers", {}).get("entries", [])
    out["publishers_configured"] = len(entries)
    out["publishers_approved"] = sum(
        1 for e in entries
        if e.get("staff_id") is not None and e.get("approved_by")
        and e.get("approved_at"))
    out["task_classification_state"] = raw.get(
        "task_classification", {}).get("state", "NOT_CONFIGURED")

    try:
        roster = dm_roster.load(profile)
        out["roster"] = {
            "people": len(roster.members),
            "with_sheet": len(roster.resolved),
            "unresolved": [{"staff_id": s, "why": w}
                           for s, w in roster.unresolved],
            "complete": roster.is_complete,
            "notes": list(roster.notes),
        }
    except Exception as exc:                            # noqa: BLE001
        out["roster"] = {"error": f"{type(exc).__name__}: {exc}"}

    # Workbook: configured, and distinct from every other team's
    try:
        target = wg.configured_target(profile)
        out["workbook"] = {"configured": True,
                           "id_tail": target[-6:],
                           "state": "CONFIGURED"}
    except wg.CrossTeamWriteError as exc:
        out["workbook"] = {"configured": False, "state": "NOT_CONFIGURED",
                           "detail": str(exc)}
    try:
        wg.assert_distinct_targets()
        out["cross_team_isolation"] = "OK"
    except wg.CrossTeamWriteError as exc:
        out["cross_team_isolation"] = f"FAILED: {exc}"

    # Task database. The ROLE is reported, not only whether a socket
    # opened: on 2026-11-26 this connected as `ops_admin`, which
    # `collector.ph_reader.FORBIDDEN_USERS` names as a role an unattended
    # job must never hold - and the DM path applies no name guard, because
    # that guard lives in `ph_reader.build_dsn` and the DM reader is
    # `collector.live_team18`. A status that said only "CONNECTED" hid it.
    try:
        db = ds.connect(profile)
        out["database"] = {"reachable": db.connect(attempts=1),
                           "status": db.status, "blocker": db.blocker}
        out["database"].update(_role_report(db))
        db.close()
    except ds.DmSourceError as exc:
        out["database"] = {"reachable": False, "status": "NOT_CONFIGURED",
                           "blocker": str(exc)}

    # The expectation source, and whether live writing is turned on.
    try:
        schedule = dex.load(profile)
        out["expectation_state"] = schedule.state
        out["expectation_detail"] = schedule.detail
    except Exception as exc:                            # noqa: BLE001
        out["expectation_state"] = "ERROR"
        out["expectation_detail"] = f"{type(exc).__name__}: {exc}"

    enabled, why = dwr.is_activated(profile)
    out["live_reporting_enabled"] = enabled
    out["live_reporting_blocker"] = why

    reporting = raw.get("lead", {}).get("reporting", {})
    out["notification_state"] = reporting.get("notification_state",
                                              "NOT_VERIFIED")

    out["tabs"] = list(dw.TAB_TITLES)
    out["input_tabs"] = list(dw.INPUT_TABS)
    out["writable_tabs"] = list(dw.WRITABLE_TABS)
    out["scheduled_jobs"] = {"assignment": profile.assignment_task_name,
                             "eod": profile.eod_task_name}
    out["scheduled_jobs"].update(
        _installed_report(profile.assignment_task_name,
                          profile.eod_task_name))
    out["blockers"] = _blockers(out)
    return out


def _blockers(st: dict) -> list[str]:
    """What stands between this and a production DM checkpoint."""
    out: list[str] = []
    roster = st.get("roster", {})
    if roster.get("error"):
        out.append(f"roster will not load: {roster['error']}")
    elif not roster.get("complete"):
        out.append(f"{len(roster.get('unresolved', []))} of "
                   f"{roster.get('people')} employees have no My Work sheet")
    if not st.get("workbook", {}).get("configured"):
        out.append("no Digital Marketing workbook is configured, so there "
                   "is nowhere to publish and nothing for the write guard "
                   "to check against")
    if st.get("cross_team_isolation") != "OK":
        out.append(st.get("cross_team_isolation", "isolation unchecked"))
    if not st.get("database", {}).get("reachable"):
        out.append(f"task database not reachable: "
                   f"{st.get('database', {}).get('blocker')}")
    elif st.get("database", {}).get("role_state") == "FORBIDDEN_ROLE_IN_USE":
        # A reachable database is not a cleared blocker. Reporting only
        # `CONNECTED` here is what let a privileged, unsigned-for role
        # read production unnoticed.
        out.append(f"the task database connects as "
                   f"{st['database'].get('role')!r}, a role "
                   f"FORBIDDEN_USERS names and nothing in "
                   f"config/dm_pilot.json authorises: "
                   f"{st['database'].get('role_detail')}")
    # APPROVED is the project owner's decision; VERIFIED would mean a
    # source establishes it. Either clears the blocker; anything else
    # does not.
    if st.get("cutoff_states", {}).get("assignment_checkpoint") not in (
            "APPROVED", "VERIFIED"):
        out.append("the morning assignment cutoff is not approved; DM "
                   "task arrival is spread across the whole day")
    if st.get("lead") != "VERIFIED":
        out.append("the Digital Marketing lead is not verified, so there "
                   "is no confirmed recipient for the report")
    if st.get("expectation_state") != "VERIFIED":
        out.append("no expected pre-09:00 task schedule exists, so "
                   "`Expected By 09:00` and `Missing At 09:00` report "
                   "NOT_VERIFIABLE and no employee can be reported as "
                   "missing an assignment")
    if not st.get("live_reporting_enabled"):
        out.append(st.get("live_reporting_blocker",
                          "live reporting is not enabled"))
    if st.get("notification_state") != "VERIFIED":
        out.append("no approved notification channel for the lead, so "
                   "the report is published and nobody is messaged")
    return out


# ---------------------------------------------------------------------------
# --preview
# ---------------------------------------------------------------------------

def collect(profile: tp.TeamProfile, checkpoint: str, *,
            manual: bool = False) -> dict:
    """Read every live source and build every tab's rows.

    One function, used by both `--preview` and `--live`, so a preview
    cannot show something a publish would not write. Reads only: nothing
    here touches Google or the database except to SELECT.
    """
    import google_credentials as gc

    cfg = checkpoints.settings(team=profile.key, reload=True)
    now = datetime.now(cfg.tz)
    work_date = now.date().isoformat()
    label = CHECKPOINT_LABELS[checkpoint]
    gate = sg.SourceGate() if hasattr(sg, "SourceGate") else None

    out: dict = {
        "team": profile.key,
        "run_key": profile.run_key(label, work_date),
        "work_date": work_date,
        "snapshot_at": now.isoformat(timespec="seconds"),
        "cutoff": cfg.cutoff_for(checkpoint).strftime("%H:%M"),
        "cutoff_state": json.loads(
            profile.config_file.read_text(encoding="utf-8")
        ).get("_checkpoint_verification", {}).get(
            "assignment_checkpoint" if checkpoint == "0900"
            else "eod_checkpoint", {}).get("state", "UNKNOWN"),
        "wrote_to_google": False,
    }

    roster = dm_roster.load(profile)
    out["roster"] = {"people": len(roster.members),
                     "with_sheet": len(roster.resolved)}

    # The sixteen sheets, read-only.
    sheets = live.read_mywork_live(gc.authorize(), ds.sources_for(roster))
    by_state: dict[str, int] = {}
    health_rows = []
    for sheet in sheets:
        by_state[sheet.read_state] = by_state.get(sheet.read_state, 0) + 1
        health_rows.append([work_date, out["snapshot_at"], "My Work sheet",
                            f"staff {sheet.staff_id}", sheet.read_state,
                            "", (sheet.detail or "")[:160]])
    out["sheets"] = {"read": len(sheets), "by_state": by_state}

    # The task database, if this machine has a DM pointer for it.
    posts: list[dict] = []
    db_state = "NOT_CONFIGURED"
    db_detail = ""
    in_scope: list = []
    in_scope_state = "NOT_READ"
    display: dict = {}
    try:
        db = ds.connect(profile)
        if db.connect(attempts=2):
            db_state = "OK"
            posts = db.query(
                live.POSTS_CREATED_SQL,
                live.query_params(staff_ids=roster.staff_ids(),
                                  work_date=work_date,
                                  tz=cfg.timezone_name))
            # The EOD tab needs what the employee was CARRYING on the work
            # date, not what arrived on it. Same connection, one extra
            # query, and only at the checkpoint that judges the day.
            # Every checkpoint needs it now: the morning tab reports
            # what each employee is CARRYING, not only what arrived.
            # Names for the reports. A roster label reads `staff 358`
            # for anyone absent from the git-ignored sources file; the
            # employment directory has all sixteen. DISPLAY ONLY - the
            # label stays the identity key, because the DM Dashboard is
            # matched on it by exact name and a directory name is not the
            # same string.
            display = ds.display_names(
                db, [m.staff_id for m in roster.members])
            if True:
                in_scope = db.query(
                    live.POSTS_IN_SCOPE_SQL,
                    live.query_params(staff_ids=roster.staff_ids(),
                                      work_date=work_date,
                                      tz=cfg.timezone_name))
                in_scope_state = "OK"
        else:
            db_state = "UNAVAILABLE"
            db_detail = db.blocker or ""
            in_scope_state = "UNAVAILABLE"
        db.close()
    except ds.DmSourceError as exc:
        db_detail = str(exc)
        in_scope_state = "UNAVAILABLE"
    health_rows.append([work_date, out["snapshot_at"], "staging_ai",
                        "person_board_post", db_state, "", db_detail[:160]])

    work, notices, unknown = ds.split_posts(posts, profile=profile)
    out["posts"] = {"total": len(posts), "work": len(work),
                    "process_notices": len(notices),
                    "unclassifiable": len(unknown),
                    "database": db_state}

    # What was expected by the cutoff. Today: NOT_VERIFIABLE for
    # everybody, because no source says what was owed by 09:00.
    schedule = dex.load(profile)
    out["expectation"] = {"state": schedule.state,
                          "detail": schedule.detail}

    cut_at = dex.cutoff_at(now.date(), cfg.cutoff_for(checkpoint), cfg.tz)
    out["cutoff_at"] = cut_at.isoformat(timespec="seconds")

    # Arrival class per post, and the late-arrival record.
    classified = []
    late_rows = []
    for post in work + notices + unknown:
        created = post.get("created_at")
        exp = schedule.for_staff(post.get("staff_id") or 0)
        arrival = dex.classify_arrival(created, cut_at, expectation=exp)
        classified.append((post, arrival))
        if arrival.arrival_class == dex.LATE:
                late_rows.append(_late_row(work_date, out["snapshot_at"],
                                       roster, post, arrival))
    out["arrivals"] = {
        "on_time": sum(1 for _, a in classified
                       if a.arrival_class == dex.ON_TIME),
        "late": len(late_rows),
        "undated": sum(1 for _, a in classified
                       if a.arrival_class == dex.UNDATED),
        "employee_concerns": sum(1 for _, a in classified
                                 if a.is_employee_concern),
    }

    # The DM Dashboard EOD, read only for the 15:00 checkpoint - the 09:00
    # one judges assignment, and nobody has filed an EOD by then. It is a
    # SEPARATE database from order_management_copy, so its state is its own
    # Source Health row and its failure degrades nine columns rather than
    # holding the tab.
    # Posts IN SCOPE on the work date, for the EOD tab only.
    #
    # `posts` above is what was CREATED on the work date - right for
    # `Today's Assignments`, wrong for an EOD judgement, which must include
    # work assigned days earlier and still open. Read as its own query
    # rather than filtered out of `posts`, because the carried-over rows are
    # not in `posts` at all.
    if True:
        if in_scope_state == "OK":
            health_rows.append([
                work_date, out["snapshot_at"], "staging_ai",
                "person_board_post (in scope on work date)", "OK",
                out["snapshot_at"],
                f"{len(in_scope)} post(s) in scope across "
                f"{len(roster.members)} roster member(s); carried-over open "
                f"work included, posts closed before the date excluded"])
        out["in_scope"] = {"state": in_scope_state, "posts": len(in_scope)}

    eod_claims: dict = {}
    eod_claim_state = "NOT_READ"
    if checkpoint in ("1500", "1755"):
        eod_claims, eod_claim_state, eod_detail = _dm_eod_claims(
            roster, work_date)
        health_rows.append([
            work_date, out["snapshot_at"], "DM Dashboard eod.daily_reports",
            f"{len(roster.members)} roster member(s)", eod_claim_state,
            out["snapshot_at"] if eod_claim_state == "OK" else "",
            (f"{len(eod_claims)} member(s) resolved by exact name; "
             f"{sum(1 for r in eod_claims.values() if r is not None)} "
             f"report(s) found. {eod_detail}")[:400]])
    out["dm_dashboard_eod"] = {"state": eod_claim_state,
                               "resolved": len(eod_claims),
                               "reports": sum(1 for r in eod_claims.values()
                                              if r is not None)}

    # The tabs. A tab built from a source that did not answer is
    # HELD, never written empty.
    db_ok = db_state == "OK"

    # The EOD rows and the per-employee facts are computed ONCE, before the
    # tab loop, because `Escalation History` is specified BEFORE
    # `15-00 EOD Validation` in `dw.TABS` and would otherwise be built from
    # facts that did not exist yet. Computing them here also guarantees the
    # escalations and the EOD row carry the same numbers.
    eod_rows: list = []
    eod_facts: list = []
    dashboard_days: list = []
    sheets_by_staff = {s.staff_id: s for s in sheets}
    if checkpoint == "1500" and db_ok:
        eod_rows = _eod_rows(work_date, out["cutoff"], out["snapshot_at"],
                             roster, in_scope, sheets_by_staff,
                             profile=profile, claims=eod_claims,
                             claim_state=eod_claim_state,
                             facts_out=eod_facts, display=display)
        out["escalation_refusals"] = desc.refusals(eod_facts)
    if checkpoint == "1755" and db_ok:
        # Built from what this run already read: the in-scope posts, the
        # sheets and the DM Dashboard reports. Same builder as the any-date
        # report, so the daily tab and a later rebuild cannot disagree.
        dashboard_days = dtr.assemble_days(
            work_date=work_date, members=roster.members, posts=in_scope,
            sheets_by_staff=sheets_by_staff, reports_by_staff=eod_claims,
            reviews_by_item={},
            split_posts=lambda rows: ds.split_posts(rows, profile=profile),
            is_held=ds.is_held_or_undelivered, read_ok=mw.READ_OK,
            eod_state=eod_claim_state, db_state=db_state,
            validated_at=out["snapshot_at"],
            format_minutes=dd.format_minutes)
        out["dashboard_rows"] = len(dashboard_days)

    tabs = {}
    for tab in dw.TABS:
        if tab.is_input:
            tabs[tab.title] = {
                "state": "NOT_WRITTEN_BY_DESIGN", "rows": 0,
                "why": "an INPUT tab: the lead types here and a "
                       "checkpoint never writes it",
                "headers": list(tab.headers)}
            continue
        # An accumulating tab that NO checkpoint owns is written by its own
        # runner, not here. Letting a checkpoint write it with zero rows
        # would merge an empty block for the work date and so REMOVE that
        # date - the same way the 09:00 run used to wipe the 15:00 tab.
        if tab.title in dw.HISTORY_TABS and tab.title not in SNAPSHOT_TAB_OWNER:
            tabs[tab.title] = {
                "state": "NOT_WRITTEN_BY_DESIGN", "rows": 0,
                "why": "accumulates by work date and has its own runner; "
                       "no checkpoint writes it",
                "headers": list(tab.headers)}
            continue
        owner = SNAPSHOT_TAB_OWNER.get(tab.title)
        if owner is not None and owner != checkpoint:
            tabs[tab.title] = {
                "state": "NOT_WRITTEN_BY_DESIGN", "rows": 0,
                "why": f"pinned to the {owner} checkpoint; the "
                       f"{checkpoint} run does not write it",
                "headers": list(tab.headers)}
            continue
        if tab.db_derived and not db_ok:
            tabs[tab.title] = {"state": "HELD",
                               "why": f"database {db_state}: no rows, and "
                                      f"no rows is not zero rows",
                               "rows": 0, "headers": list(tab.headers)}
            continue
        if tab.title == "Source Health":
            rows = health_rows
        elif tab.title == "Today's Assignments":
            # A task the gate held and never rendered to a sheet was not
            # ASSIGNED to anybody - the employee has never seen it - so
            # it does not belong on a tab called Today's Assignments.
            #
            # On 2026-11-26 this tab showed 78 rows while 78 of the 84
            # posts created that day were held with `first_shown_at`
            # NULL and `QUALITY_HOLD (MD-094): Q19 no objective`. A lead
            # reading it saw a full day's work that had in fact reached
            # nobody. The same exclusion the 09:00 QA already applies.
            #
            # Nothing is hidden: the count stays on `09-00 Assignment
            # QA` under `Held / Never Delivered`, with the references.
            # Two exclusions, and both are about the word ASSIGNMENT.
            #
            # A gate-held post was never rendered to a sheet, so nobody
            # received it. On 2026-11-26 that was 78 of the 84 posts
            # created, all `QUALITY_HOLD (MD-094): Q19 no objective`
            # with `first_shown_at` NULL - a lead saw a full day's work
            # that had reached no one.
            #
            # A PROCESS NOTICE is not work either. The six that
            # survived the first exclusion all read "EOD not delivered
            # by 15:00 today" from `EOD sheet deadline (MD-064)`: the
            # system reminding people, not anyone assigning anything.
            # The 15:00 tab already states the rule - notices are shown
            # with their class and are not counted as assignments - and
            # this tab now follows it.
            #
            # Nothing is hidden: held counts stay on `09-00 Assignment
            # QA` under `Held / Never Delivered` with their references,
            # and the notices stay on `Late Arrival Reconciliation`.
            rows = [_today_row(work_date, out["snapshot_at"], roster, post,
                               arrival)
                    for post, arrival in classified
                    if not ds.is_held_or_undelivered(post)
                    and post.get("post_class") == ds.WORK]
        elif tab.title == "Employee Task Updates":
            rows = _update_rows(work_date, out["snapshot_at"], sheets)
        elif tab.title == "09-00 Assignment QA":
            rows = _qa_rows(work_date, out["snapshot_at"], roster,
                            classified, sheets_by_staff, schedule, cut_at,
                            in_scope=in_scope, profile=profile,
                            display=display)
        elif tab.title == "15-00 EOD Validation" and checkpoint == "1500":
            rows = eod_rows
        elif tab.title == dw.DASHBOARD_TAB and checkpoint == "1755":
            # The same builder the any-date report uses, so the daily
            # tab and a later rebuild of the same date cannot disagree.
            #
            # `dashboard_rows`, not `build`: this tab stopped being the
            # wide 25-column audit table on 2026-11-26 and became twelve
            # plain columns, one row per employee. `build` still emits
            # the audit shape, and on 2026-11-26 the 17:55 run used it
            # against a 12-column tab - it rewrote the header to 10
            # columns and laid 90 per-activity rows over 16 employees.
            # Two writers, one shape contract; this is the second one.
            rows = dtr.dashboard_rows(tab.headers, dashboard_days)
        elif tab.title == dw.EOD_SUMMARY_TAB and checkpoint == "1755":
            rows = dtr.summary_rows(
                tab.headers, dashboard_days,
                cutoff_at="%s %s" % (work_date, cfg.dashboard_eod_cutoff),
                basis="run_dm_checkpoint --checkpoint 1755")
        elif tab.title == "Escalation History" and checkpoint == "1500":
            rows = desc.rows(tab.headers, work_date, out["snapshot_at"],
                             eod_facts)
        elif tab.title == "Late Arrival Reconciliation":
            rows = late_rows
        elif tab.title == "DM Sheet Links":
            rows = _links_rows(roster, sheets_by_staff, out["snapshot_at"])
        else:
            rows = []
        tabs[tab.title] = {"state": "RENDERED", "rows": len(rows),
                           "headers": list(tab.headers),
                           "block": rows,
                           "sample": rows[:3]}
    out["tabs"] = tabs
    out["db_state"] = db_state
    out["note_row"] = dw.note_row(out["cutoff"], out["cutoff_state"])

    # Is this reading a genuine snapshot, or one taken after the cutoff?
    #
    # Derived from the two timestamps rather than asked for as a flag,
    # because a flag is the thing a hurried operator forgets, and an
    # unlabelled retrospective run is indistinguishable on the tab from a
    # real one. A reading taken at 09:47 against a 09:00 cutoff is not what
    # the employee's board looked like at 09:00.
    # A reading taken BEFORE the cutoff is the other half of the same
    # question, and it was not asked. `late_by <= GRACE_MINUTES` is true
    # for every negative number, so a run at 17:25 against a 17:45 cutoff
    # was labelled `AT_CUTOFF` - claiming to be a genuine 17:45 snapshot
    # taken twenty minutes before that cutoff existed - and
    # `max(0, late_by)` reported the gap as 0. Anything an employee filed
    # between the reading and the cutoff is simply absent, and nothing on
    # the tab said so. Found 2026-11-27 when the Friday trigger moved to
    # 17:25 so the team could leave at 17:30.
    late_by = int((now - cut_at).total_seconds() // 60)
    if late_by < 0:
        out["snapshot_kind"] = "PROSPECTIVE"
    elif late_by <= GRACE_MINUTES:
        out["snapshot_kind"] = "AT_CUTOFF"
    else:
        out["snapshot_kind"] = "RETROSPECTIVE"
    out["minutes_after_cutoff"] = max(0, late_by)
    out["minutes_before_cutoff"] = max(0, -late_by)
    # Two separate facts, deliberately not merged: HOW LATE the reading is,
    # and WHO took it. A hand-run taken at 09:02 is punctual but is not the
    # scheduled trigger, and a scheduled run that fired at 11:00 after the
    # PC woke up is automated but is not a 09:00 snapshot. A lead reading
    # the archive needs to know which of the two they are looking at.
    if out["snapshot_kind"] == "AT_CUTOFF":
        kind_note = ""
    elif out["snapshot_kind"] == "PROSPECTIVE":
        kind_note = (
            f"PROSPECTIVE: collected {out['minutes_before_cutoff']} min "
            f"BEFORE the {out['cutoff']} cutoff, so this is NOT a genuine "
            f"{out['cutoff']} snapshot. Anything filed between this "
            f"reading and {out['cutoff']} is not counted here and is not "
            f"late. ")
    else:
        kind_note = (
            f"RETROSPECTIVE: collected {out['minutes_after_cutoff']} min "
            f"after the {out['cutoff']} cutoff, so this is NOT a genuine "
            f"{out['cutoff']} snapshot. ")
    if manual:
        kind_note = ("MANUAL RUN, not the scheduled trigger. " + kind_note)

    out["archive_row"] = [
        out["run_key"], work_date, label, out["snapshot_at"],
        len(work), sum(t.get("rows", 0) for n, t in tabs.items()
                       if n == "Employee Task Updates"),
        len(roster.members),
        "OK" if db_ok else f"DB_{db_state}",
        kind_note
        + f"{out['arrivals']['late']} late arrivals, "
        f"{len(notices)} process notices not counted as work",
    ]
    return out


def _qa_rows(work_date, snapshot_at, roster, classified, sheets_by_staff,
             schedule, cut_at, in_scope=None, profile=None,
             display=None) -> list:
    """`09-00 Assignment QA`: Team 18's fifteen columns, then DM's two."""
    by_staff: dict[int, list] = {}
    for post, arrival in classified:
        by_staff.setdefault(post.get("staff_id"), []).append((post, arrival))

    # What each employee is CARRYING on the work date, which is a
    # different question from what arrived on it.
    #
    # This tab used to answer only the second. Every open and overdue
    # figure was computed over posts created that day, so on 2026-11-26 it
    # read 0 open and 0 overdue for all sixteen people while they were
    # actually carrying 49 open tasks, 30 of them overdue. A lead reading
    # it would have concluded the team had nothing to do.
    carried: dict[int, list] = {}
    for post in (in_scope or []):
        carried.setdefault(post.get("staff_id"), []).append(post)

    rows = []
    for member in roster.members:
        mine = by_staff.get(member.staff_id, [])
        work_posts = [(p, a) for p, a in mine
                      if p.get("post_class") == ds.WORK]

        # The carried set, with notices and undelivered work removed by
        # the same rules the arrival set uses.
        mine_carried = carried.get(member.staff_id, [])
        c_work, _c_notices, _c_unknown = ds.split_posts(
            mine_carried, profile=profile) if mine_carried else ([], [], [])
        c_open = [p for p in c_work
                  if not ds.is_held_or_undelivered(p)
                  and p.get("closed_at") is None]
        c_overdue = [p for p in c_open
                     if p.get("due_on") and str(p["due_on"]) < work_date]
        c_due_today = [p for p in c_open
                       if p.get("due_on") and str(p["due_on"]) == work_date]
        c_due_later = [p for p in c_open
                       if p.get("due_on") and str(p["due_on"]) > work_date]
        # A post the gates held and closed on insert, never rendered to the
        # employee's sheet, was never given to them. Counted apart and
        # excluded from every actionable figure - the same rule `_eod_rows`
        # applies. Including them made the first live run report 59 new
        # assignments and 59 completed for someone who was delivered none.
        held = [p for p, _ in work_posts if _is_held_or_undelivered(p)]
        held_ids = {p["post_id"] for p in held}
        work_only = [(p, a) for p, a in work_posts
                     if p["post_id"] not in held_ids]
        before = [(p, a) for p, a in work_only
                  if a.arrival_class == dex.ON_TIME]
        open_now = [p for p, _ in work_only if not p.get("closed_at")]
        overdue = [p for p, _ in work_only
                   if p.get("due_on") and str(p["due_on"]) < work_date
                   and not p.get("closed_at")]
        closed = [p for p, _ in work_only if p.get("closed_at")]
        sheet = sheets_by_staff.get(member.staff_id)
        feed = sheet.read_state if sheet else "NO_SHEET"
        priorities = [str(p.get("priority") or "") for p, _ in work_only]
        highest = ("URGENT" if "URGENT" in priorities
                   else ("TASK" if "TASK" in priorities else ""))
        first = f"BP-{before[0][0]['post_id']}" if before else ""

        if feed != mw.READ_OK:
            result = f"NOT_VERIFIABLE_{feed}"
        elif not member.is_resolved:
            result = "NOT_VERIFIABLE_NO_SHEET"
        else:
            result = "READ"

        rows.append([
            work_date, snapshot_at,
            (display or {}).get(member.staff_id, member.label),
            member.staff_id,
            # In scope = what they are carrying, not what arrived.
            len(c_open) if in_scope is not None else len(work_only),
            len(before),                        # new arrivals today
            len(c_open) if in_scope is not None else len(open_now),
            len(c_overdue) if in_scope is not None else len(overdue),
            len(closed), 0, highest, first,
            # `Updates Verified by 09:00`, `Expected By 09:00` and
            # `Missing At 09:00` were removed on 2026-11-26: each could
            # only ever read NOT_VERIFIABLE for DM. See
            # dm_workbook.QA_REMOVED_FROM_TEAM18 for why, and what would
            # bring the expectation columns back.
            feed, result, len(held),
            len(c_due_today) if in_scope is not None else 0,
            len(c_due_later) if in_scope is not None else 0,
        ])
    return rows


#: What the nine DM Dashboard columns read when that source did not answer.
#: Nine `NOT VERIFIED`, never nine zeros: CLAUDE.md, and a zero here would
#: say "this employee filed nothing", which is a finding about a person made
#: from a database outage.
_EOD_CLAIM_UNAVAILABLE = ["NOT VERIFIED"] * 8 + ["SOURCE_UNAVAILABLE"]

#: And what they read when the source answered but this employee's identity
#: did not resolve to exactly one Dashboard member.
_EOD_CLAIM_UNRESOLVED = ["NOT VERIFIED"] * 8 + ["IDENTITY_UNRESOLVED"]


#: Delivery classification lives in `collector.dm_sources` so the 09:00
#: QA rows, the 15:00 EOD rows and the task-wise report share ONE copy.
#: Re-exported under its old private name because the tests already
#: import it from here.
_is_held_or_undelivered = ds.is_held_or_undelivered
_HOLD_PREFIX = ds.HOLD_PREFIX


def _dm_eod_claims(roster, work_date) -> tuple[dict, str, str]:
    """Each roster member's own DM Dashboard EOD for the work date.

    This is a SECOND database, separate from `order_management_copy`. It
    failing must not blank the tab: the twenty-three My Work columns are
    still valid without it, so the nine Dashboard columns degrade to
    `SOURCE_UNAVAILABLE` and the rest of the row stands. That is why this
    catches rather than propagating - and why it returns a state the Source
    Health tab reports by name.

    Identity is matched on an EXACT, case-insensitive `member_name`. No
    fuzzy matching: one EOD id already resolves to two different people in
    the older EOD app, and a near-miss here would attribute one person's
    report to another. A member with no exact match is `IDENTITY_UNRESOLVED`,
    which is reported, not guessed.
    """
    claims: dict[int, object] = {}
    try:
        with dd.DmDashboardReader() as reader:
            known = {str(m.get("member_name", "")).strip().lower(): m
                     for m in reader.active_members()}
            for member in roster.members:
                # The CONFIRMED alias first, then the roster name. Both are
                # exact, case-insensitive lookups - the alias widens what
                # counts as known, it does not relax how a name is matched,
                # so the no-fuzzy rule above still holds. Without it ten of
                # fifteen DM employees never resolved and their dashboard
                # EOD was never read.
                alias = str(getattr(member, "dashboard_member_name", "")
                            or "").strip().lower()
                label = str(getattr(member, "label", "") or "").strip().lower()
                key = alias if alias in known else label
                if not key or key not in known:
                    continue
                name = str(known[key]["member_name"])
                claims[member.staff_id] = reader.report(name, work_date)
        return claims, "OK", "read read-only as the configured reader role"
    except dd.DmDashboardError as exc:
        return {}, "SOURCE_UNAVAILABLE", str(exc)[:200]
    except Exception as exc:                                  # noqa: BLE001
        return {}, "SOURCE_UNAVAILABLE", f"{type(exc).__name__}: {exc}"[:200]


def _eod_claim_cells(staff_id, claims, state, actionable_texts) -> list:
    """The nine DM Dashboard columns for one employee.

    `claims` holds `None` for a member whose identity resolved but who filed
    nothing - a real "not submitted" - which is why a missing KEY and a
    `None` VALUE mean different things here and are not collapsed.
    """
    if state != "OK":
        return list(_EOD_CLAIM_UNAVAILABLE)
    if staff_id not in claims:
        return list(_EOD_CLAIM_UNRESOLVED)

    report = claims[staff_id]
    if report is None:
        # Identity resolved, source answered, no report for this date. The
        # 15:00 run cannot call this late: see the scheduler note in
        # CONTRACT.md - a DM Dashboard submission deadline is NOT approved,
        # and MD-064's 15:00 governs the My Work sheet, not this source.
        return ["NOT_SUBMITTED", "", 0, "", "", 0, len(actionable_texts), 0,
                "no report for this work date"]

    result = dmm.match([(k, t) for k, t in actionable_texts],
                       [t.description for t in report.tasks],
                       report_blob=report.content or "")
    # `submitted_at` is the stored `created_at` column - the real submission
    # moment. The dataclass renames it so it cannot be mistaken for a row
    # creation time or a sheet build stamp.
    return [
        "LEAVE" if report.is_leave else "SUBMITTED",
        report.submitted_at.isoformat(timespec="seconds")
        if report.submitted_at else "",
        report.task_count,
        report.reported_total_raw or "NOT STATED",
        dd.format_minutes(report.calculated_minutes) or "",
        # A count only where the comparison could actually run. Digital
        # Marketing SEO tasks are written in prose with no SKU anywhere, so
        # for them neither side carries an identifier and "25 unmatched"
        # would read as a finding about the employee when it is a statement
        # about the source. NOT_VERIFIABLE says which it is.
        # All three, or none. The comparison needs an identifier on BOTH
        # sides: if the EOD is written in prose then every assigned task is
        # unmatched by construction, and publishing "25 unmatched" would
        # describe the report's writing style as though it described her
        # work.
        result.matched if result.comparable else "NOT_VERIFIABLE",
        result.unmatched_assigned if result.comparable else "NOT_VERIFIABLE",
        result.unmatched_eod if result.comparable else "NOT_VERIFIABLE",
        "dm_dashboard eod.daily_reports"
        + (" (edited after submission)" if report.edited_after_submission
           else "")
        + ("" if result.comparable
           else "; no task identifier on "
                + ("either side" if result.no_identifiers
                   else "the assigned side" if not
                   result.assigned_has_identifiers else "the EOD side")
                + ", so the identifier comparison could not run"),
    ]


def _eod_rows(work_date, cutoff, collected_at, roster, in_scope,
              sheets_by_staff, profile=None, claims=None,
              claim_state="SOURCE_UNAVAILABLE", facts_out=None,
              display=None) -> list:
    """`15-00 EOD Validation`: EXACTLY Team 18's 23 columns.

    Proof is reported as PROVIDED or not - never as checked. Nothing
    here opens a link: inspecting a proof page needs a per-employee
    access key this machine does not hold.

    This tab describes the My Work side only. The DM Dashboard side has
    its own two tabs, and the separation is the point: an employee who
    filed an EOD in the Dashboard is not missing one because My Work has
    no entry, and on 2026-11-24 folding the two together would have
    reported ten compliant people as delinquent.
    """
    by_staff: dict[int, list] = {}
    for post in in_scope:
        by_staff.setdefault(post.get("staff_id"), []).append(post)

    rows = []
    for member in roster.members:
        mine = by_staff.get(member.staff_id, [])
        work_posts, _notices, _unknown = ds.split_posts(mine, profile=profile)
        # Genuine workload only. A post the gates held and closed in the
        # same instant without it ever reaching the employee's sheet was
        # never given to them, so it is counted under `System closed` and
        # excluded here. Counting it would report someone as failing work
        # they were never shown - on 2026-11-25 that was 65 posts for one
        # employee.
        held = [p for p in work_posts if _is_held_or_undelivered(p)]
        held_ids = {p["post_id"] for p in held}
        work_only = [p for p in work_posts if p["post_id"] not in held_ids]
        sheet = sheets_by_staff.get(member.staff_id)
        feed = sheet.read_state if sheet else "NO_SHEET"
        tasks = {tk.bp_ref: tk for tk in (
            sheet.tasks if sheet and sheet.read_state == mw.READ_OK else ())}

        on_sheet = [p for p in work_only if f"BP-{p['post_id']}" in tasks]
        not_on_sheet = [p for p in work_only
                        if f"BP-{p['post_id']}" not in tasks]
        overdue = [p for p in work_only
                   if p.get("due_on") and str(p["due_on"]) < work_date
                   and not p.get("closed_at")]
        # SYSTEM_CLOSED is the engine closing a task, never the employee
        # completing it. Counted apart, deliberately. `held` is already
        # excluded from `work_only`, so it is added rather than re-derived.
        system_closed = held + [p for p in work_only
                                if p.get("closed_at")
                                and f"BP-{p['post_id']}" not in tasks]

        claimed, with_proof, blocked, partial, no_update = [], [], [], [], []
        for p in work_only:
            task = tasks.get(f"BP-{p['post_id']}")
            if task is None:
                continue
            update = (task.employee_update_raw or "").strip().upper()
            if not update:
                no_update.append(p)
            elif "BLOCK" in update:
                blocked.append(p)
            elif "DONE" in update or "100" in update:
                claimed.append(p)
                if task.proof_link:
                    with_proof.append(p)
            else:
                partial.append(p)

        not_done = max(0, len(work_only) - len(claimed) - len(blocked)
                       - len(partial) - len(no_update))

        if feed != mw.READ_OK:
            decision = "NOT_VERIFIABLE"
            reason = (f"the employee's sheet reported {feed}; a source "
                      f"fault is never a finding about a person")
        elif not work_only:
            decision = "NO_TASK_IN_SCOPE"
            reason = "no genuine work assignment in scope at the cutoff"
        else:
            decision = "REVIEW"
            reason = (f"{len(claimed)} claimed done, {len(with_proof)} with "
                      f"a proof link. Proof content was not inspected, so "
                      f"no PASS is issued.")

        claim_cells = _eod_claim_cells(
            member.staff_id, claims or {}, claim_state,
            [(p["post_id"], p.get("text") or "") for p in work_only])

        rows.append([
            work_date, cutoff, collected_at,
            (display or {}).get(member.staff_id, member.label),
            member.staff_id,
            len(work_only), len(on_sheet), len(not_on_sheet), len(overdue),
            len(claimed), len(with_proof),
            0,                                  # evidence CHECKED: none
            "NOT_VERIFIABLE",                   # verified completed
            len(partial), len(blocked), not_done, len(no_update),
            0 if feed == mw.READ_OK else len(work_only),
            len(system_closed),
            "NOT_VERIFIABLE", feed, decision, reason,
        ])
        # `claim_cells` is NOT appended any more. The 15:00 tab carries
        # exactly Team 18's 23 columns on the project owner's
        # instruction of 2026-11-26; the DM Dashboard side lives on
        # `DM EOD Summary` and `dm_dashboard`. The cells are still
        # COMPUTED, because `facts_out` below reports them.


        if facts_out is not None:
            # The SAME numbers the row above publishes. Handed over rather
            # than recomputed, so an escalation can never disagree with the
            # row printed beside it.
            facts_out.append(desc.EmployeeFacts(
                staff_id=member.staff_id, employee=member.label, feed=feed,
                tasks_in_scope=len(work_only),
                not_on_sheet=len(not_on_sheet), claimed=len(claimed),
                with_proof=len(with_proof), blocked=len(blocked),
                no_update=len(no_update), held=len(held),
                eod_state=str(claim_cells[0]), eod_source=str(claim_cells[-1]),
                held_refs=[f"BP-{p['post_id']}" for p in held],
                not_on_sheet_refs=[f"BP-{p['post_id']}"
                                   for p in not_on_sheet]))
    return rows


def _update_rows(work_date, collected_at, sheets) -> list:
    """`Employee Task Updates`: Team 18's fourteen columns, exactly."""
    rows = []
    for sheet in sheets:
        if sheet.read_state != mw.READ_OK:
            continue
        for task in sheet.tasks:
            raw = (task.employee_update_raw or "").strip()
            rows.append([
                work_date, collected_at, sheet.employee, sheet.staff_id,
                task.bp_ref, (task.description or "")[:300],
                raw, task.employee_update,
                task.note, task.proof_link,
                live.E_PRESENT if task.proof_link else live.E_NONE,
                # The feed carries ONE refresh time for the whole sheet,
                # not a per-task event time. Printing it here would
                # invite a reader to treat it as when this row was
                # updated, which it is not.
                "NOT_VERIFIABLE",
                task.row_number, sheet.read_state,
            ])
    return rows


def _today_row(work_date, snapshot_at, roster, post, arrival) -> list:
    """`Today's Assignments`: Team 18's sixteen columns, then DM's five."""
    member = roster.by_staff_id().get(post.get("staff_id"))
    created = post.get("created_at")
    return [
        work_date, str(created or ""), snapshot_at,
        member.label if member else f"staff {post.get('staff_id')}",
        post.get("staff_id"), f"BP-{post.get('post_id')}",
        (post.get("text") or "")[:300], post.get("priority") or "",
        str(post.get("due_on") or ""),
        post.get("owner_bot") or "",
        post.get("created_by") or "",
        # `created_by` is the DOOR a task came through, never a person;
        # across every DM post it holds a bot or a job name. Saying
        # BOT_OR_JOB is more honest than printing it under "Assigned By"
        # and letting a reader take it for a colleague.
        "BOT_OR_JOB",
        post.get("created_by") or "",
        live.PG_CLOSED if post.get("closed_at") else live.PG_OPEN,
        live.VIS_VISIBLE if post.get("sheet_pos") else live.VIS_UNKNOWN,
        _verification_result(post),
        post.get("post_class", ""), post.get("class_decided_by", ""),
        arrival.arrival_class,
        "" if arrival.minutes_after_cutoff is None
        else arrival.minutes_after_cutoff,
        "YES" if arrival.is_employee_concern else "NO",
    ]


def _verification_result(post) -> str:
    """What the gate and the feed together say about one post."""
    verdict = (post.get("gate_verdict") or "").upper()
    if post.get("closed_at") and not post.get("sheet_pos"):
        return live.V_CLOSED
    if verdict and verdict not in ("SENT", "OK", "ACCEPTED"):
        return live.V_HELD
    if post.get("sheet_pos"):
        return live.V_DELIVERED
    return live.V_NOT_VISIBLE


def _late_row(work_date, detected_at, roster, post, arrival) -> list:
    """`Late Arrival Reconciliation`: Team 18's seventeen, then DM's one."""
    member = roster.by_staff_id().get(post.get("staff_id"))
    return [
        f"{work_date}:LATE:BP-{post.get('post_id')}",
        work_date, detected_at,
        member.label if member else f"staff {post.get('staff_id')}",
        post.get("staff_id"), "", f"BP-{post.get('post_id')}",
        (post.get("text") or "")[:300], post.get("priority") or "",
        str(post.get("created_at") or ""),
        arrival.minutes_after_cutoff,
        "MISSING_AT_0900",
        live.PG_CLOSED if post.get("closed_at") else live.PG_OPEN,
        live.VIS_VISIBLE if post.get("sheet_pos") else live.VIS_UNKNOWN,
        "", _verification_result(post), arrival.reason,
        "YES" if arrival.is_employee_concern else "NO",
    ]


def _links_rows(roster, sheets_by_staff, checked_at) -> list:
    """`DM Sheet Links`: Team 18's six columns, exactly.

    The link is a formula, so the sheet id never appears as text a
    reader could copy out of the cell - the same treatment Team 18's
    links tab gives it.
    """
    rows = []
    for member in roster.members:
        sheet = sheets_by_staff.get(member.staff_id)
        if member.sheet_id:
            url = f"https://docs.google.com/spreadsheets/d/{member.sheet_id}"
            link = f'=HYPERLINK("{url}","Open {member.label}\'s My Work sheet")'
        else:
            link = "NO SHEET MAPPED"
        state = sheet.read_state if sheet else "NOT_READ"
        rows.append([
            member.label, member.staff_id, "Digital Marketing", link,
            state, checked_at,
        ])
    return rows


def build_parser() -> argparse.ArgumentParser:
    """The runner's options, in a function so a test can inspect them."""
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true",
                    help="what is configured, and what blocks a DM run")
    ap.add_argument("--preview", action="store_true",
                    help="read the live sources and render the tabs "
                         "locally; writes nothing to Google")
    ap.add_argument("--live", action="store_true",
                    help="write the report to the DM workbook. Refused "
                         "unless live_reporting_enabled is true in the "
                         "team credential file, outside the repo")
    ap.add_argument("--force", action="store_true",
                    help="run even though this run key is already spent")
    ap.add_argument("--manual", action="store_true",
                    help="label this run on the Daily Archive Index as a "
                         "MANUAL run rather than the scheduled trigger")
    ap.add_argument("--only", nargs="*", default=None, metavar="TAB",
                    help="refresh only these tabs. No run key is spent "
                         "and no archive row is written, so the morning "
                         "snapshot is untouched. This is how you refresh "
                         "what is true NOW without claiming a checkpoint "
                         "happened at a time it did not.")
    ap.add_argument("--checkpoint", choices=sorted(CHECKPOINT_LABELS),
                    default="0900")
    ap.add_argument("--out", type=Path, default=None,
                    help="where to write the preview (default 03_Data)")
    return ap


def publish(profile: tp.TeamProfile, checkpoint: str, *,
            dry_run: bool, force: bool, only: list | None = None,
            manual: bool = False) -> dict:
    """Collect, then write the report into the DM workbook.

    The run key is checked BEFORE the sources are read, so a retry of a
    checkpoint that already succeeded costs nothing and - more
    importantly - cannot restamp the tabs with a later reading. A 10:17
    re-run of the 09:00 key would raise `New Assignments Today` for
    anything created after 09:00, which is exactly how a task created at
    09:11 would walk into the morning snapshot.
    """
    import google_credentials as gc

    cfg = checkpoints.settings(team=profile.key, reload=True)
    now = datetime.now(cfg.tz)
    work_date = now.date().isoformat()
    label = CHECKPOINT_LABELS[checkpoint]
    run_key = profile.run_key(label, work_date)

    # `--only` is NOT a checkpoint. It refreshes what is true now, so
    # it spends no run key, writes no archive row, and never touches the
    # tabs that carry a pinned snapshot. A 09:00 Assignment QA rebuilt
    # at 11:53 from 11:53 data would be a figure nobody could reproduce
    # and would quietly absorb every task created after the cutoff -
    # which is the exact trap `assignment_facts_live` was given a cutoff
    # parameter to avoid.
    refresh_only = [str(x) for x in (only or [])]
    if refresh_only:
        unknown = [x for x in refresh_only if x not in dw.TAB_TITLES]
        if unknown:
            return {"run_key": run_key, "status": "UNKNOWN_TAB",
                    "wrote_to_google": False,
                    "detail": f"not Digital Marketing tabs: {unknown}"}
        pinned = [x for x in refresh_only if x in SNAPSHOT_TABS]
        if pinned:
            return {"run_key": run_key, "status": "REFUSED_PINNED_TAB",
                    "wrote_to_google": False,
                    "detail": f"{pinned} carry a checkpoint snapshot "
                              f"pinned to its cutoff. Refreshing one now "
                              f"would restamp it with a later reading "
                              f"and silently pull in work created after "
                              f"the cutoff. Take the checkpoint at its "
                              f"own time instead."}

    ledger = dl.Ledger.load(profile)
    if refresh_only:
        pass                      # no run key is consulted or spent
    elif ledger.is_spent(run_key) and not force:
        return {"run_key": run_key, "status": "ALREADY_TAKEN",
                "ledger_status": ledger.status_of(run_key),
                "wrote_to_google": False,
                "detail": "this checkpoint has already been taken today. "
                          "Re-reading the sources now would restamp the "
                          "tabs with a later reading and move the "
                          "snapshot. Use --force only if you mean that."}

    if not dry_run:
        ok, why = dwr.is_activated(profile)
        if not ok:
            return {"run_key": run_key, "status": "NOT_ACTIVATED",
                    "wrote_to_google": False, "detail": why}

    result = collect(profile, checkpoint, manual=manual)
    result["status"] = "OK"

    # Retried like every other Sheets call. `open_by_key` fetches the
    # workbook metadata, so it is a READ against the per-minute quota and
    # fails exactly as a tab read does - but it sat outside `retry`, so a
    # quota-exhausted minute killed the run before a single tab was
    # touched. Found 2026-12-02, on the third 429 of the day: the first
    # two died inside `write_block`, this one before it.
    book = dwr.retry(lambda: gc.authorize().open_by_key(
        ds.operational_sheet_id(profile)))
    writer = dwr.DmSheetWriter(book=book, profile=profile, dry_run=dry_run)
    result["workbook_guard"] = "PASSED"

    held, written, skipped = [], [], []
    for title, tab in result["tabs"].items():
        if tab["state"] == "NOT_WRITTEN_BY_DESIGN":
            continue
        if refresh_only and title not in refresh_only:
            skipped.append(title)
            continue
        if tab["state"] == "HELD":
            writer.preserve(title, tab["why"])
            held.append(title)
            continue
        spec = dw.spec(title)
        rows = tab.get("block", [])
        if spec.append_only:
            tab["appended"] = writer.append_rows(title, rows)
        else:
            # `work_date` is what the history tabs merge on; the writer
            # refuses a history tab without it rather than collapsing every
            # previous business date into one block.
            writer.write_block(title, rows, work_date=work_date)
        written.append(title)

    # The index row is recorded BEFORE it is appended, so a failure
    # between the two is recoverable rather than invisible.
    archive_status = "NOT_APPLICABLE" if refresh_only else "OK"
    if not dry_run and not refresh_only:
        ledger.mark_pending(run_key, work_date=work_date, checkpoint=label,
                            generated_at=result["snapshot_at"],
                            row=result["archive_row"])
        try:
            writer.append_rows("Daily Archive Index",
                               [result["archive_row"]])
            ledger.mark_done(run_key, status=dl.OK)
        except Exception as exc:                        # noqa: BLE001
            archive_status = f"PARTIAL_WRITE: {type(exc).__name__}"
            ledger.mark_done(run_key, status=dl.PARTIAL_WRITE,
                             notes=str(exc)[:200])
            result["status"] = dl.PARTIAL_WRITE

    if held and result["status"] == "OK":
        result["status"] = (dl.DB_UNAVAILABLE
                            if result.get("db_state") != "OK" else "OK")
        if not dry_run and result["status"] != "OK":
            ledger.mark_failed(run_key, status=dl.DB_UNAVAILABLE,
                               blocker=f"tabs held: {', '.join(held)}")

    if refresh_only:
        result["status"] = "REFRESHED"
        result["run_key_spent"] = False

    result.update({
        "wrote_to_google": not dry_run, "dry_run": dry_run,
        "written": written, "held": held, "skipped": skipped,
        "archive": archive_status, "refresh_only": refresh_only,
        "read_back": writer.read_back,
    })
    return result


def main() -> int:
    ap = build_parser()
    args = ap.parse_args()

    profile = _profile()

    if args.status:
        st = status(profile)
        print(json.dumps(st, indent=2, default=str))
        print(f"\n{len(st['blockers'])} blocker(s) before a DM checkpoint "
              f"can be scheduled:")
        for b in st["blockers"]:
            print(f"  - {b}")
        return 0

    if args.live or args.preview:
        # One DM pass at a time, across ALL the DM jobs - not just across
        # repeats of one job, which is what Windows' IgnoreNew already
        # gives. Four DM jobs now share this machine and the 30-minute
        # refresh can land on top of a checkpoint; two passes reading the
        # sixteen sheets together is roughly 60 Google requests in a
        # minute, and the read quota is counted per minute per user. That
        # contention is what broke a 09:00 checkpoint on 2026-11-19.
        #
        # A refresh that finds the lock held exits 0 and quietly does
        # nothing: the next one is thirty minutes away and the tab it
        # would have rewritten is about to be rewritten by whoever holds
        # the lock. A CHECKPOINT that finds it held exits 5, because a
        # missed pinned snapshot is not something to pass over in silence.
        lock = dwk.SingleInstanceLock(DM_LOCK)
        if not lock.acquire():
            held = "another DM pass is running"
            if args.only is not None:
                print(f"skipped: {held}; the next refresh is in 30 minutes "
                      f"and the tabs are about to be rewritten anyway")
                return 0
            print(f"REFUSED: {held}, so this checkpoint did not run. Its "
                  f"snapshot is MISSING, not empty.", file=sys.stderr)
            return 5
        try:
            result = publish(profile, args.checkpoint,
                             dry_run=not args.live, force=args.force,
                             only=args.only, manual=args.manual)
        finally:
            lock.release()
        dest = args.out or (PREVIEW_DIR /
                            f"_dm_{'live' if args.live else 'preview'}_"
                            f"{args.checkpoint}.json")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(result, indent=2, default=str),
                        encoding="utf-8")

        print(f"run key          {result['run_key']}")
        print(f"status           {result['status']}")
        if result["status"] in ("ALREADY_TAKEN", "NOT_ACTIVATED",
                                "UNKNOWN_TAB", "REFUSED_PINNED_TAB"):
            print(f"detail           {result['detail']}")
            print(f"wrote to Google  False")
            return 3 if result["status"] == "ALREADY_TAKEN" else 2
        print(f"cutoff           {result['cutoff']} "
              f"({result['cutoff_state']})")
        print(f"expectation      {result['expectation']['state']}")
        print(f"sheets read      {result['sheets']['read']} "
              f"{result['sheets']['by_state']}")
        print(f"posts            {result['posts']}")
        print(f"arrivals         {result['arrivals']}")
        print(f"workbook guard   {result.get('workbook_guard')}")
        print(f"wrote to Google  {result['wrote_to_google']}")
        for title, tab in result["tabs"].items():
            mark = tab["state"]
            extra = ""
            if mark == "HELD":
                extra = f"  ({tab['why']})"
            elif mark == "NOT_WRITTEN_BY_DESIGN":
                extra = f"  ({tab['why']})"
            print(f"  {title:<30} {mark:<22} {tab['rows']:>4} rows{extra}")
        print("")
        print(f"written to {dest}")
        if result["status"] in ("OK", "REFRESHED"):
            return 0
        if result["status"] == dl.PARTIAL_WRITE:
            return 5
        return 4

    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
