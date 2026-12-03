"""The Team 18 three-source checkpoint: collect, reconcile, report.

    python automation/run_three_source_checkpoint.py --status
    python automation/run_three_source_checkpoint.py --checkpoint 0900
    python automation/run_three_source_checkpoint.py --checkpoint 1500 --live

What it reads
-------------
* **A** `staging_ai.person_board_post` + `person_board_event`, READ ONLY
* **B** the `Central Task Queue` tab of the production workbook, read only
* **C** `ph_dashboard.public.daily_task`, READ ONLY

What it writes, and only with `--live`
-------------------------------------
The five prepared tabs of the **staging** workbook. Never the production
workbook: `ThreeSourceWriter` checks the target id before anything
moves, so pointing this at production is refused rather than done.

Why this is a separate runner
-----------------------------
`run_live_checkpoint.py` is the live Team 18 09:00 and 15:00 job. It has
been running unattended since 2026-11-17 and has been through three
incidents to get where it is. Adding a third source to it would put a
new database connection, a new Google read and a new set of writes
inside the job that produces the report a lead reads every morning - and
the first failure would be in production.

So this runs beside it, against staging, behind a flag
(`THREE_SOURCE_ENABLED` in the team's credential file). When the staging
output has been accepted, wiring it into the live runner is a small
change to one call site rather than a rewrite under load.

Honesty rules enforced in code
------------------------------
* `Snapshot Basis` records whether the reading was taken AT the cutoff
  or later. A midday run says `RETROSPECTIVE_NOT_A_CHECKPOINT_SNAPSHOT`.
  The brief forbids presenting a late query as a 09:00 observation and
  this is the column that stops it.
* A source that did not answer gives `NOT_VERIFIABLE`, never zero and
  never a finding about a person. The three healths are independent.
* `--checkpoint 1500` refuses to run before 15:00 unless `--force`,
  and says so.

Exit codes: 0 ok, 1 failed, 2 setup error, 3 nothing to do,
4 a required source was unavailable, 5 partial write.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from urllib.parse import urlsplit
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import checkpoints                      # noqa: E402
from collector import eod_previous_day as epd        # noqa: E402
from collector import escalation_source as es          # noqa: E402
from collector import evidence as ev                   # noqa: E402
from collector import eod_task_validation as etv      # noqa: E402
from collector import identity_bridge as ib            # noqa: E402
from collector import live_team18 as live              # noqa: E402
from collector import ph_daily_register as phdr        # noqa: E402
from collector import ph_reader as pr                  # noqa: E402
from collector import source_reconcile as sr           # noqa: E402
from collector import three_source_report as tsr       # noqa: E402
from collector import three_source_writer as tsw       # noqa: E402

#: Where the staging target and the PH Dashboard DSN live. Outside the
#: repo, beside the Team 18 credentials.
CONFIG = Path(os.environ.get(
    "EOD_THREE_SOURCE_CONFIG",
    Path.home() / ".eod_secrets" / "team18_three_source.json"))

#: The flag that turns this on. Absent or false means every run is a
#: dry run whatever flags it was given.
ENABLED_KEY = "three_source_enabled"

PREVIEW_DIR = ROOT / "03_Data"
TEAM_ID = 18
STAFF_IDS = [136, 325, 85, 122, 356]

#: The team this process is reporting on. Team 18 until `set_team` says
#: otherwise, so every command line and every import written before a
#: second PH team existed keeps meaning exactly what it meant before.
TEAM_KEY = "team18"


def set_team(key: str | None) -> str:
    """Point this module at one team, and return the key it settled on.

    Rebinds the four module globals the run reads - `TEAM_KEY`, `CONFIG`,
    `TEAM_ID` and `STAFF_IDS` - rather than threading a profile through
    every call site. The roster comes from the team's OWN sources file,
    which is the file the mappings were verified into; it is never
    inferred from a name and never falls back to another team's.

    `EOD_THREE_SOURCE_CONFIG` still wins for Team 18 so an existing
    override keeps working, but it is IGNORED for any other team: one
    environment variable cannot be right for five workbooks, and silently
    pointing team 23's run at team 18's credential file is exactly the
    cross-team leak `team_profile.load_profiles` exists to prevent.
    """
    global TEAM_KEY, CONFIG, TEAM_ID, STAFF_IDS
    from collector import team_profile as tp

    profile = tp.get_profile(key)
    TEAM_KEY = profile.key
    if profile.key == tp.DEFAULT_TEAM_KEY:
        CONFIG = Path(os.environ.get(
            "EOD_THREE_SOURCE_CONFIG",
            Path.home() / ".eod_secrets" / "team18_three_source.json"))
    else:
        CONFIG = (Path.home() / ".eod_secrets"
                  / ("%s_three_source.json" % profile.key))
    if not profile.sources_file.is_file():
        raise SetupError(
            f"{profile.display_name}: no source registry at "
            f"{profile.sources_file}. It carries the staff ids and the My "
            f"Work sheet id for each member; without it the run would have "
            f"no roster, and guessing one is how a report gets attributed "
            f"to the wrong team.")
    reg = json.loads(profile.sources_file.read_text(encoding="utf-8"))
    TEAM_ID = reg.get("team_id")
    STAFF_IDS = [int(s["staff_id"]) for s in (reg.get("sources") or [])
                 if s.get("staff_id") is not None]
    if not isinstance(TEAM_ID, int) or not STAFF_IDS:
        raise SetupError(
            f"{profile.sources_file} must carry an integer `team_id` and at "
            f"least one `sources[].staff_id`; got team_id={TEAM_ID!r} and "
            f"{len(STAFF_IDS)} staff id(s).")
    _load_staff_names(reg)
    _load_queue_resolver(reg)
    return TEAM_KEY


#: `staff_id -> name` and `alloc id -> name`, from the team's OWN
#: git-ignored source registry. The employee-wise `EOD Summary` has an
#: `Employee Name` column and `EodOutcome.employee` is `"staff 139"`,
#: because CLAUDE.md forbids COMMITTING staff names - it does not forbid
#: showing a lead the names of their own team on their own sheet.
#:
#: Empty when the registry carries no name, and then the row keeps the
#: `staff <id>` label it has always had. A name is never guessed, never
#: taken from another team's registry, and never derived from a match on
#: a name, which is how one EOD was resolved to the wrong person.
STAFF_NAMES: dict = {}
ALLOC_NAMES: dict = {}

#: Resolves a Central Task Queue `Assigned To` NAME to one member of THIS
#: team. Built per team by `set_team`, from the same verified registry as
#: STAFF_IDS, because the queue tab carries a name and no id at all - so
#: for a queue row a name is not a shortcut, it is the only key there is.
#: Exact match on a normalised string plus declared aliases; never fuzzy,
#: never a fallback to the employee being processed.
QUEUE_RESOLVER = None
ALIAS_FILE = Path(__file__).resolve().parents[1] / "config"     / "queue_assignee_aliases.json"


def _load_staff_names(registry: dict) -> None:
    global STAFF_NAMES, ALLOC_NAMES
    STAFF_NAMES = {}
    ALLOC_NAMES = {}
    for s in (registry.get("sources") or []):
        name = str(s.get("employee") or "").strip()
        if not name:
            continue
        if s.get("staff_id") is not None:
            STAFF_NAMES[int(s["staff_id"])] = name
        if s.get("alloc_employee_id") is not None:
            ALLOC_NAMES[int(s["alloc_employee_id"])] = name
    #: An unresolved member has no staff id, so their name can only be
    #: keyed on the allocation id. `alloc_name` is the live allocation's
    #: own spelling, recorded when the gap was written up.
    for m in (registry.get("unresolved_members") or []):
        name = str(m.get("alloc_name") or "").strip()
        if name and m.get("alloc_employee_id") is not None:
            ALLOC_NAMES[int(m["alloc_employee_id"])] = name


def employee_label(identity, alloc_id, staff_id) -> str:
    """The name to show, in order of how well it is verified.

    1. The team's own registry, keyed on the canonical staff id - the
       human-verified spelling, checked against the person's My Work
       sheet title when it was written.
    2. The registry, keyed on the allocation id, which is the only key an
       unresolved member has.
    3. **`ph_allocation_employee.name`**, the live allocation's own
       spelling, carried on the identity. This is the fallback that
       matters: team 19's registry listed 4 of that team's 6 live members
       on 2026-12-02, so two people who file work every day were reported
       as `staff 135` and `staff 134`. A registry falling behind the
       allocation must not cost an employee their name on their lead's
       dashboard.
    4. `staff <id>` / `alloc <id>`, as before, when no source has a name.

    A name is never guessed and never matched on - it is display only,
    and the identity it is shown beside was resolved on `staffUserId`.
    """
    if staff_id is not None and int(staff_id) in STAFF_NAMES:
        return STAFF_NAMES[int(staff_id)]
    if alloc_id is not None and int(alloc_id) in ALLOC_NAMES:
        return ALLOC_NAMES[int(alloc_id)]
    live = str(getattr(identity, "alloc_name", "") or "").strip()
    if live:
        return live
    return f"staff {staff_id}" if staff_id else f"alloc {alloc_id}"


class SetupError(RuntimeError):
    """Configuration is missing. The message says exactly what."""


def load_config() -> dict:
    if not CONFIG.is_file():
        raise SetupError(
            f"no three-source configuration at {CONFIG}. It needs a JSON "
            f"object with:\n"
            f"  staging_spreadsheet_id  the workbook holding the five "
            f"prepared tabs\n"
            f"  ph_dashboard_dsn        a READ-ONLY DSN for the "
            f"ph_dashboard database\n"
            f"  three_source_enabled    true, to permit live writes\n"
            f"The omc DSN is reused from ~/.eod_secrets/"
            f"team18_delivery.json.")
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def is_enabled(cfg: dict) -> tuple[bool, str]:
    if cfg.get(ENABLED_KEY) is True:
        return True, ""
    return False, (
        f"{CONFIG.name} does not set {ENABLED_KEY} true. Turning the "
        f"three-source report on is a deliberate human act: edit that "
        f"file, outside the repository.")


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

def collect(cfg: dict, checkpoint: str, *, work_date: str | None = None,
            force: bool = False) -> dict:
    """Read all three sources. Read-only throughout."""
    import google_credentials as gc

    ccfg = checkpoints.settings(team=TEAM_KEY, reload=True)
    now = datetime.now(ccfg.tz)
    work_date = work_date or now.date().isoformat()
    cutoff_time = ccfg.cutoff_for(checkpoint)
    #: The cutoff belongs to the WORK DATE, not to today. Anchoring it to
    #: `now.date()` meant a `--date 2026-11-25` run on the 26th recorded
    #: its cutoff as `2026-11-26T17:45` - a time in the future, stamped on
    #: every row of a report about the day before - and the early-run
    #: guard below then measured today's clock against today's cutoff, so
    #: re-running a finished day needed `--force` to get past a deadline
    #: that had passed fifteen hours earlier.
    cutoff_at = ccfg.at(date.fromisoformat(work_date), cutoff_time)

    if checkpoint in ("1500", "1745") and now < cutoff_at and not force:
        label = "15:00 deadline" if checkpoint == "1500" else (
            f"{cutoff_time:%H:%M} reconciliation time")
        raise SetupError(
            f"it is {now:%H:%M} and the {label} for {work_date} has not "
            f"passed. Running the official checkpoint early would judge "
            f"the day before it ended. Use --force only if you mean to.")

    out: dict = {
        "checkpoint": checkpoint,
        "work_date": work_date,
        "run_at": now.isoformat(timespec="seconds"),
        "cutoff_at": cutoff_at.isoformat(timespec="seconds"),
        "snapshot_basis": tsr.snapshot_basis(now, cutoff_at),
        "health": {},
        "wrote_to_google": False,
    }
    naive_cutoff = cutoff_at.replace(tzinfo=None)

    # --- the identity bridge, first. Nothing else is safe without it. --
    alloc_rows = map_rows = None
    ph_db = omc_db = None
    try:
        ph_db = _connect(_require_ph_dsn(cfg), "ph_dashboard")
        alloc_rows = ph_db.query(ib.ALLOC_SQL, {"team_id": TEAM_ID})
        out["health"]["ph_dashboard"] = "OK"
    except Exception as exc:                            # noqa: BLE001
        out["health"]["ph_dashboard"] = f"UNAVAILABLE: {_safe(exc)}"

    try:
        omc_db = live.LiveDb()
        if not omc_db.connect(attempts=2):
            raise RuntimeError(omc_db.blocker or "connect failed")
        out["health"]["order_management_copy"] = "OK"
        if alloc_rows is not None:
            suids = [r["staff_user_id"] for r in alloc_rows
                     if r.get("staff_user_id") is not None]
            #: Also fetch any map row filed under a person's SUPERSEDED
            #: PH Dashboard id. Without widening the query the alias in
            #: the registry can never match anything, because MAP_SQL
            #: only returns rows for the ids asked for.
            for older in _superseded_ids().values():
                suids += [int(o) for o in older]
            map_rows = omc_db.query(ib.MAP_SQL,
                                    {"staff_user_ids": sorted(set(suids))})
    except Exception as exc:                            # noqa: BLE001
        out["health"]["order_management_copy"] = \
            f"UNAVAILABLE: {_safe(exc)}"

    if alloc_rows is None:
        out["identities"] = {}
        out["health"][sr.MY_WORK] = "UNAVAILABLE"
        out["health"][sr.CENTRAL_TASK_QUEUE] = "UNAVAILABLE"
        out["health"][sr.PH_DAILY_REGISTER] = "UNAVAILABLE"
        out["fatal"] = ("ph_allocation_employee could not be read, so no "
                        "identity can be resolved and nothing can be "
                        "attributed to a person")
        _close(ph_db, omc_db)
        return out

    identities = ib.build(alloc_rows, map_rows,
                          superseded_ids=_superseded_ids())

    # Which allocation ids render `NO ID` instead of NOT_VERIFIABLE. READ
    # from the team's own registry, never inferred: deciding that an
    # absence is permanent is a human judgement about a person, and a
    # renderer that guessed it would be asserting something no source
    # says. See collector.three_source_report.NO_ID.
    try:
        from collector import team_profile as _tp
        _reg = json.loads(_tp.get_profile(TEAM_KEY).sources_file
                          .read_text(encoding="utf-8"))
        tsr.set_no_id_allocations(
            u.get("alloc_employee_id")
            for u in (_reg.get("unresolved_members") or [])
            if str(u.get("display_staff_id") or "").strip().upper() == "NO ID"
            and u.get("alloc_employee_id") is not None)
    except Exception as exc:                            # noqa: BLE001
        # A registry we cannot read must not silently turn every absence
        # into NOT_VERIFIABLE without saying so.
        tsr.set_no_id_allocations(())
        print("WARNING: could not read `display_staff_id` decisions from the "
              "team registry (%s: %s); every unresolved person will read "
              "NOT_VERIFIABLE." % (type(exc).__name__, exc))
    if tsr.NO_ID_ALLOCS:
        print("no-id allocations  %s  (Staff ID shows 'NO ID'; identity "
              "stays unresolved)" % sorted(tsr.NO_ID_ALLOCS))

    out["identities"] = {
        a: {"staff_id": i.staff_id, "staff_user_id": i.staff_user_id,
            "state": i.state, "confirmed": i.mapping_confirmed}
        for a, i in identities.items()}
    out["unresolved"] = [i.alloc_employee_id for i in ib.unresolved(identities)]

    # --- A. My Work -----------------------------------------------------
    posts = events = None
    if omc_db is not None and omc_db.status == "CONNECTED":
        try:
            posts = omc_db.query(
                live.POSTS_OPEN_SQL,
                live.query_params(staff_ids=STAFF_IDS))
            out["health"][sr.MY_WORK] = "OK"
        except Exception as exc:                        # noqa: BLE001
            out["health"][sr.MY_WORK] = f"UNAVAILABLE: {_safe(exc)}"
    else:
        out["health"][sr.MY_WORK] = "UNAVAILABLE"

    # --- C. the register ------------------------------------------------
    reg_rows = None
    if ph_db is not None:
        try:
            reg_rows = ph_db.query(
                phdr.ROWS_SQL,
                phdr.query_params(employee_ids=list(identities),
                                  work_date=work_date,
                                  tz=ccfg.timezone_name))
            out["health"][sr.PH_DAILY_REGISTER] = "OK"
        except Exception as exc:                        # noqa: BLE001
            out["health"][sr.PH_DAILY_REGISTER] = \
                f"UNAVAILABLE: {_safe(exc)}"
    else:
        out["health"][sr.PH_DAILY_REGISTER] = "UNAVAILABLE"

    registers = phdr.collect(
        reg_rows, identities=identities, cutoff_at=naive_cutoff,
        health=(phdr.HEALTH_OK if reg_rows is not None
                else phdr.HEALTH_UNAVAILABLE))

    # --- B. the queue ---------------------------------------------------
    # Read-only, from the PRODUCTION workbook's own queue tab, which is
    # where a lead types. Nothing is written to it, ever.
    queue_rows = None
    try:
        import run_live_checkpoint as rlc
        # `rlc.set_team` FIRST, and that is the whole fix for a
        # measured bug: `operational_sheet_id()` reads
        # `run_live_checkpoint`'s OWN module global `DELIVERY`, which this
        # module's `set_team` never touches - it rebinds TEAM_KEY, CONFIG,
        # TEAM_ID and STAFF_IDS and nothing in `rlc`. So every team read
        # TEAM 18's queue tab, and teams 19, 20, 22 and 23 reconciled
        # their own people against team 18's assignments. Proven by
        # calling set_team(t) then operational_sheet_id() for each team
        # and comparing with that team's own delivery id: four of five
        # returned team 18's workbook. `rlc.set_team` rebinds DELIVERY
        # among everything else, so one call puts each team on its own
        # queue - and the guard below refuses to read anyway if it did
        # not, because a wrong queue is a silent wrong answer.
        rlc.set_team(TEAM_KEY)
        sid = rlc.operational_sheet_id()
        own = _own_spreadsheet_id()
        if own and sid != own:
            raise SetupError(
                f"{TEAM_KEY}: the queue would be read from "
                f"...{sid[-8:]} but this team's own workbook is "
                f"...{own[-8:]}. Refusing - reading another team's queue "
                f"is how one task was attributed to five people.")
        book = gc.authorize().open_by_key(sid)
        queue_rows = _resolve_assignees(_read_queue(book), out)
        out["health"][sr.CENTRAL_TASK_QUEUE] = "OK"
    except Exception as exc:                            # noqa: BLE001
        out["health"][sr.CENTRAL_TASK_QUEUE] = \
            f"UNAVAILABLE: {_safe(exc)}"

    _close(ph_db, omc_db)

    out["identities_obj"] = identities
    out["registers"] = registers
    out["posts"] = posts
    out["events"] = events
    out["queue_rows"] = queue_rows
    out["cutoff_naive"] = naive_cutoff
    return out


def _read_queue(book) -> list:
    """The Central Task Queue tab, as reconciliation input. Read only."""
    ws = book.worksheet("Central Task Queue")
    values = ws.get_all_values()
    if len(values) < 5:
        return []
    header = [str(c).strip() for c in values[3]]

    def idx(name):
        return header.index(name) if name in header else None

    i_task, i_bp = idx("Task ID"), idx("BP Ref (Phase 2)")
    i_to, i_sync = idx("Assigned To"), idx("Sync Status")
    i_title, i_pri = idx("Task Title"), idx("Priority")
    i_date, i_due = idx("Assignment Date"), idx("Deadline")
    #: The listings a task actually covers live in these three columns,
    #: never in the title. Without them the EOD cannot be matched to the
    #: assigned task at all: the task detail carries the title alone, so
    #: BP-479516 looked like a task naming no listing while its
    #: Instructions listed eleven.
    i_inst, i_deliv = idx("Instructions"), idx("Deliverable")
    i_accept = idx("Acceptance Criteria")
    out = []
    for row in values[4:]:
        if not any(str(c).strip() for c in row):
            continue

        def cell(i):
            return str(row[i]).strip() if i is not None and i < len(row) \
                else ""
        out.append({"task_id": cell(i_task), "bp_ref": cell(i_bp),
                    "assigned_to": cell(i_to),
                    "sync_status": cell(i_sync), "title": cell(i_title),
                    "priority": cell(i_pri),
                    "assignment_date": cell(i_date),
                    "deadline": cell(i_due),
                    "instructions": cell(i_inst),
                    "deliverable": cell(i_deliv),
                    "acceptance_criteria": cell(i_accept)})
    return out


def _load_queue_resolver(registry: dict) -> None:
    """Build this team's name resolver from its own verified registry."""
    global QUEUE_RESOLVER
    from collector import queue_assignee as qa
    QUEUE_RESOLVER = qa.build(registry, TEAM_KEY, ALIAS_FILE)


def _own_spreadsheet_id() -> str:
    """This team's OWN workbook id, for the queue-source guard."""
    from collector import team_profile as tp
    try:
        return json.loads(
            tp.get_profile(TEAM_KEY).delivery_file.read_text(
                encoding="utf-8")).get("spreadsheet_id") or ""
    except Exception:                                   # noqa: BLE001
        #: The guard is a safety net, not a new source of failure: if the
        #: delivery file cannot be read the caller's own error handling
        #: already covers it.
        return ""


def _resolve_assignees(rows: list, out: dict) -> list:
    """Attach the resolved staff id to each queue row. Never guesses.

    The row keeps its `assigned_to` text and gains `staff_id`,
    `assignee_state` and `assignee_note`. A row whose name does not
    resolve to exactly one member of THIS team gets `staff_id = None`:
    it is kept and reported, never dropped and never handed to whichever
    employee happens to be processed next. That default was the defect -
    `reconcile` did `staff_id=row.get("staff_id", staff_id)`, and because
    the queue has no staff id column it fired on every row.
    """
    resolver = QUEUE_RESOLVER
    unresolved = []
    if resolver is None:
        #: No roster means nothing can be attributed. Returning the rows
        #: unresolved is correct: the reconciliation will show them as
        #: belonging to nobody rather than to everybody.
        for row in rows:
            row["staff_id"] = None
            row["assignee_state"] = "UNRESOLVED_NO_ROSTER_LOADED"
            row["assignee_note"] = "set_team did not build a resolver"
            unresolved.append(row)
        out["queue_unresolved"] = unresolved
        return rows

    for row in rows:
        found = resolver.verify_against_roster(
            resolver.resolve(row.get("assigned_to")), row.get("staff_id"))
        row["staff_id"] = found.staff_id
        row["assignee_state"] = found.state
        row["assignee_note"] = found.note()
        if not found.is_resolved:
            unresolved.append(row)

    out["queue_unresolved"] = unresolved
    if resolver.duplicate_names:
        out["queue_duplicate_names"] = sorted(resolver.duplicate_names)
    if resolver.bad_aliases:
        out["queue_bad_aliases"] = dict(resolver.bad_aliases)
    return rows


def _require_ph_dsn(cfg: dict) -> str:
    """The ph_dashboard DSN, or refuse. Never a fallback to another database.

    `live.LiveDb(None)` does `dsn or read_dsn()`, and `read_dsn()` returns
    the **order_management_copy** credential. So passing a missing
    `ph_dashboard_dsn` straight through silently opened the wrong database
    as `ops_admin` - a role `ph_reader.FORBIDDEN_USERS` exists to keep out
    of this job - and ran the allocation query there. It was caught only
    because `ph_allocation_employee` does not exist in that database; a
    name that happened to collide would have attributed one database's rows
    to the other's people. Found 2026-11-25 while validating the 17:50
    checkpoint.

    So: an absent DSN is a configuration failure, and a privileged role in
    it is refused by name. Raised inside the health try/except, so the run
    reports `ph_dashboard UNAVAILABLE` and exits 4 with the tabs preserved,
    exactly as any other unreachable source does.
    """
    dsn = (cfg.get("ph_dashboard_dsn") or "").strip()
    if not dsn:
        # The config may carry the parts instead of a whole DSN.
        # `ph_reader.build_dsn` is the one place that assembles them, and it
        # applies ph_reader's own guard on the way, so this does not become
        # a second opinion about which roles are allowed.
        try:
            dsn = pr.build_dsn(cfg)
        except pr.ReaderError as exc:
            raise RuntimeError(str(exc)) from exc
    if not dsn:
        raise RuntimeError(
            "no ph_dashboard connection is configured, and this refuses to "
            "fall back to another database. Set a READ-ONLY ph_dashboard "
            "DSN, or the ph_dashboard_host/_database/_user/_password parts, "
            "in ~/.eod_secrets/team18_three_source.json.")
    user = (urlsplit(dsn).username or "").lower()
    if user in pr.FORBIDDEN_USERS:
        allowed, why = pr.privileged_override(cfg)
        if allowed != user:
            raise RuntimeError(
                f"the configured ph_dashboard role {user!r} is privileged "
                f"and is refused for an unattended job "
                f"(ph_reader.FORBIDDEN_USERS). Use a dedicated read-only "
                f"role, or record an authorisation in "
                f"{pr.PRIVILEGED_OVERRIDE_KEY}. Current state: {why}.")
        # Authorised, and never quietly: the warning goes to stdout, which
        # the launcher appends to the run log, so every scheduled run
        # records that it used a privileged role and on whose authority.
        print(f"WARNING: ph_dashboard is being read as the privileged role "
              f"{user!r} - {why}. The session is still opened read-only, "
              f"but this role holds write grants. Replace it with a "
              f"dedicated read-only role when one is available.")
    return dsn


def _connect(dsn: str, label: str):
    """A READ ONLY session, screened by the shared guard."""
    db = live.LiveDb(dsn)
    if not db.connect(attempts=2):
        raise RuntimeError(db.blocker or f"{label} connect failed")
    return db


def _close(*dbs) -> None:
    """Close deterministically. The omc role has a connection limit and
    has refused a checkpoint over it before."""
    for db in dbs:
        try:
            if db is not None:
                db.close()
        except Exception:                               # noqa: BLE001
            pass


def _safe(exc) -> str:
    """A message with no credential in it."""
    return f"{type(exc).__name__}: {str(exc).strip()[:140]}"


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------

def _superseded_ids() -> dict:
    """`{live staff_user_id: [older ids]}` for the ACTIVE team.

    Read from that team's git-ignored source registry, never from a
    constant here: it is a statement about named people and it belongs
    with the rest of their identity data. Absent or malformed is an empty
    map, which is the behaviour every team had before this existed.

    It supplies no staff_id. It only says which two PH Dashboard ids are
    the same person, and `identity_bridge.build` still takes the staff_id
    from the `ph_holder_staff_map` row it finds.
    """
    try:
        from collector import team_profile as _tp
        reg = json.loads(_tp.get_profile(TEAM_KEY).sources_file
                         .read_text(encoding="utf-8"))
        raw = reg.get("staff_user_id_aliases") or {}
        out = {}
        for live_id, older in raw.items():
            ids = [int(o) for o in (older or []) if str(o).strip()]
            if ids:
                out[int(live_id)] = ids
        return out
    except Exception:                                   # noqa: BLE001
        return {}


def _sweep_back(cfg: dict, args, collected: dict, blocks: dict) -> dict:
    """Re-read older work dates for work cards that arrived late.

    Why this exists: of 4,839 register rows, 44 were filed the day AFTER
    their work date and **41 of those after 09:00** - so the one morning
    read misses them, and nothing ever looked at a closed date again.
    Theepana's four cards for 2026-11-30 were filed at 10:07 on 12-01, 24
    minutes after the run that judged that date, and would have stayed
    invisible for good.

    Only the EOD Summary block is taken from the extra passes. The other
    tabs are a reading of ONE date and an older date's rows have no
    business in them; `write_tab` leaves a tab alone when its block is
    absent, so they are untouched.

    Idempotent by `Card Key`, which carries the register's own row id, so
    a card already on the tab is upserted and never appended twice. The
    work date and submission timestamp come from the source, so an older
    row keeps its own date and `classify_timeliness` marks a card filed
    after that date's cutoff LATE on its own - lateness is derived, not
    stamped on by this function.

    Depth is configuration, not a constant here: `eod_sweep_back_days` in
    the team's three-source config. The fallback of 1 is the requester's
    instruction of 2026-12-01 ("the previous day and the day before
    yesterday"), printed on every run so it is never silent.
    """
    if args.checkpoint != "1745":
        return blocks
    configured = cfg.get("eod_sweep_back_days")
    days = int(configured) if configured is not None else 1
    if days <= 0:
        print("sweep-back        disabled (eod_sweep_back_days = 0)")
        return blocks
    print(f"sweep-back        {days} older work date(s)"
          f"{'' if configured is not None else ' (requester default)'}")

    #: The three EOD tabs, and only those. `EOD_PER_EMPLOYEE` is
    #: deliberately NOT extended: `write_eod_to_1500_tab` merges one work
    #: date's block and checks that every other date it already held is
    #: unchanged, so handing it a second date would change that tab's
    #: behaviour - out of scope, and the brief says leave it alone unless
    #: compatibility demands it.
    #:
    #: BOTH together, never one of them: a card that arrives late is
    #: aggregated into its employee's `EOD Summary` row and counted in
    #: that date's KPI row. Sweeping the summary alone would leave the two
    #: tabs describing different days.
    #:
    #: `EOD Card Detail` was swept here too until 2026-12-02, when the
    #: requester had the tab removed and per-card rows retired. It is out
    #: of `tsr.TABS`, so there is no tab to sweep.
    swept = (tsr.EOD_SUMMARY.title, tsr.EOD_KPI.title)
    rows = {t: list(blocks.get(t) or []) for t in swept}
    date_cursor = collected["work_date"]
    #: The link and label the row builders need. Carried over rather than
    #: re-resolved, so an older date's rows cannot acquire a different
    #: workbook, team name or cutoff authority from the date beside them.
    carried = {k: collected.get(k) for k in
               ("target_spreadsheet_id", "team_name", "cutoff_authority")}
    for _ in range(days):
        date_cursor = epd.previous_business_date(date_cursor)
        try:
            older = collect(cfg, args.checkpoint, work_date=date_cursor,
                            force=True)
        except Exception as exc:                            # noqa: BLE001
            print(f"  sweep {date_cursor}  SKIPPED: "
                  f"{type(exc).__name__}: {str(exc).strip()[:100]}")
            continue
        if older.get("fatal"):
            #: A failed older read must never blank that date's rows. No
            #: block is contributed, so the tab keeps what it has.
            print(f"  sweep {date_cursor}  SOURCE UNAVAILABLE, kept as is")
            continue
        older.update(carried)
        extra = build_blocks(older)
        got = {t: list(extra.get(t) or []) for t in swept}
        for t in swept:
            rows[t] += got[t]
        print(f"  sweep {date_cursor}  "
              f"{len(got[tsr.EOD_SUMMARY.title])} employee row(s), "
              f"{len(got[tsr.EOD_KPI.title])} KPI row(s)")

    for t in swept:
        if rows[t]:
            blocks[t] = rows[t]
    return blocks


#: Key in `build_blocks`' result that is NOT a tab title: the
#: per-employee EOD rows, kept for `write_eod_to_1500_tab`. Deliberately
#: prefixed so it can never collide with a tab name, and `write_all`
#: iterates `tsr.TABS` so it is never written anywhere.
EOD_PER_EMPLOYEE = "_eod_per_employee"


def eod_window_open(work_date: str, checkpoint: str) -> bool:
    """Is it still too early to call a missing EOD a non-submission?

    These employees file the *next* morning: on 2026-12-02 Ilakkiya's
    cards for 2026-12-01 arrived at 04:40, and at 08:43 on 2026-12-03 her
    cards for 2026-12-02 had still not arrived. So the window for a work
    date closes at the **next working day's 09:00 checkpoint**; anything
    earlier reports REVIEW rather than accusing somebody of not
    submitting.

    The 15:00 run of the work date itself is always inside the window,
    because the day is not over yet.
    """
    from datetime import date as _date, datetime as _dt
    try:
        wd = _date.fromisoformat(str(work_date)[:10])
    except (ValueError, TypeError):
        #: An unparseable work date is not evidence of anything.
        return True
    if checkpoint != "0900":
        return True
    #: Only a run on a day AFTER the work date can see a complete
    #: register for it; the 09:00 run of a later day closes the window.
    return _dt.now().date() <= wd


def build_blocks(collected: dict) -> dict:
    """The five tabs' rows, from one collection."""
    from collector import dm_expectation as dex

    identities = collected.get("identities_obj") or {}
    registers = collected.get("registers") or {}
    posts = collected.get("posts")
    queue_rows = collected.get("queue_rows")
    health = collected["health"]
    work_date = collected["work_date"]
    checkpoint = collected["checkpoint"]
    cutoff_naive = collected.get("cutoff_naive")
    basis = collected["snapshot_basis"]

    by_staff_posts: dict = {}
    for p in (posts or []):
        by_staff_posts.setdefault(p.get("staff_id"), []).append(p)

    qa0900, qa1500, detail, register_rows = [], [], [], []
    #: Evidence behind the one new validation column. It goes to
    #: the existing log, NOT into extra sheet columns.
    eod_validation_log: list = []
    eod_summary: list = []
    history = es.History.from_rows([])
    escalations: list = []

    mw_ok = health.get(sr.MY_WORK) == "OK"
    q_ok = health.get(sr.CENTRAL_TASK_QUEUE) == "OK"

    for alloc_id, ident in sorted(identities.items()):
        sid = ident.staff_id
        employee = f"staff {sid}" if sid else f"alloc {alloc_id}"
        reg = registers.get(alloc_id)

        board = []
        for p in by_staff_posts.get(sid, []):
            board.append({**p, "bp_ref": f"BP-{p['post_id']}"})
        #: The queue row's OWN resolved staff id, and nothing else.
        #: This used to test only that `assigned_to` was non-empty -
        #: never that it was THIS employee - so every member of the team
        #: received every queue row and one BP reference was claimed by
        #: five people. `_resolve_assignees` has already matched the
        #: typed name against this team's verified roster; a row it could
        #: not resolve carries `staff_id = None` and so matches nobody
        #: here, which is the intended outcome: it is reported as
        #: unresolved rather than given to whoever is next.
        #: `sid` is None for a member the identity bridge could not
        #: resolve - two teams have one, listed in the registry's
        #: `unresolved_members`. They receive NO queue rows, which is
        #: right: a queue row resolves to a staff id and they have none.
        #: Comparing the two Nones would hand them every unattributed
        #: row instead.
        mine_queue = [q for q in (queue_rows or [])
                      if sid is not None
                      and q.get("staff_id") is not None
                      and int(q["staff_id"]) == int(sid)]

        tasks = sr.reconcile(board_tasks=board if mw_ok else None,
                             queue_rows=mine_queue if q_ok else None,
                             register_tasks=reg.tasks if reg else None,
                             staff_id=sid)

        mw = sr.my_work_indicator(tasks, feed_ok=mw_ok)
        q = sr.queue_indicator(tasks, queue_ok=q_ok)
        rg = sr.register_indicator(reg, checkpoint=checkpoint)

        schedule = dex.load()
        expected, missing = schedule.for_staff(sid or 0).as_cells(
            mw.count if isinstance(mw.count, int) else 0)

        qa0900.append(tsr.qa_0900_row(
            work_date=work_date, snapshot_at=collected["run_at"],
            cutoff_at=collected["cutoff_at"], employee=employee,
            identity=ident, my_work=mw, queue=q, register=rg,
            expected=expected, missing=missing, health=health,
            basis=basis, checkpoint=checkpoint))

        #: The one new column, added 2026-12-03. Compare each assigned
        #: task with this employee's own EOD cards. The register's health
        #: is passed through so an unanswered source reports SOURCE ERROR
        #: and never "the employee did not submit".
        cards = [etv.EodCard(
            row_id=r.register_row_id, staff_id=r.staff_id,
            work_date=r.work_date, description=r.description,
            outcome=r.outcome, status=r.status, account=r.account,
            category=r.category,
            item_ids=tuple(str(p) for p in (r.product_ids or ())),
            has_proof=bool((r.proof or "").strip()),
        ) for r in (reg.tasks if reg else [])]
        reg_health = (reg.health if reg else phdr.HEALTH_OK)
        window_open = eod_window_open(work_date, checkpoint)

        for t in tasks:
            verdict = etv.classify(
                etv.AssignedTask(
                    bp_ref=t.bp_ref or "", staff_id=t.staff_id,
                    work_date=work_date, queue_task_id=t.queue_task_id,
                    title=t.description or "",
                    #: `detail` is deliberately EMPTY here. The item IDs
                    #: an assignment names live in
                    #: `person_board_post.detail`, which the My Work feed
                    #: does not carry and this checkpoint does not read -
                    #: the feed's "Details" is a link, not the text. That
                    #: costs nothing today, because the item-ID key is
                    #: NOT APPROVED and reports REVIEW either way; it
                    #: only changes REVIEW's wording. Plumbing `detail`
                    #: through is the prerequisite for approving that
                    #: key, and is a separate change.
                    detail="",
                    status=t.status or "", close_note=t.note or ""),
                cards, register_health=reg_health,
                window_open=window_open)
            eod_validation_log.append({
                **etv.log_record(
                    etv.AssignedTask(
                        bp_ref=t.bp_ref or "", staff_id=t.staff_id,
                        work_date=work_date, queue_task_id=t.queue_task_id),
                    verdict),
                #: Carried so `reconciliation_counts` can count ASSIGNED
                #: work only. `tasks` also holds the employee's OWN
                #: register cards (`SELF_REPORTED`), and counting those
                #: in a column called "Assigned Task Reconciliation"
                #: inflated the denominator with work nobody assigned -
                #: 21 instead of 14 for one employee, which makes a
                #: person's REVIEW count look worse than it is.
                "source_type": t.source_type,
            })
            detail.append(tsr.detail_row(
                task=t, work_date=work_date, employee=employee,
                source_health=health.get(sr.MY_WORK, "OK"),
                eod_validation=verdict.cell))

        if reg:
            for t in reg.tasks:
                register_rows.append(tsr.register_row(
                    task=t, work_date=work_date, employee=employee,
                    identity=ident,
                    late_label=("LATE" if t.late else "ON_TIME")))

        if checkpoint == "1500":
            approved = _approved_23(work_date, collected, employee, ident,
                                    tasks, mw_ok, health)
            qa1500.append(tsr.qa_1500_row(
                approved_23=approved, work_date=work_date, staff_id=sid,
                tasks=tasks, register=reg, my_work_updated=0))

        detected = collected["run_at"]
        for t in tasks:
            if sr.CENTRAL_TASK_QUEUE in t.sources:
                escalations += es.from_queue(
                    work_date=work_date, staff_id=sid, employee=employee,
                    task=t, detected_at=detected, checkpoint=checkpoint)
        escalations += es.from_register(
            work_date=work_date, staff_id=sid, employee=employee,
            register=reg,
            cutoff_label=collected["cutoff_at"][11:16],
            detected_at=detected, checkpoint=checkpoint)

        if checkpoint == "1745":
            #: The outcome AND the cards it was derived from. The tab is
            #: one row per card now, but `write_eod_to_1500_tab` still
            #: consumes the per-employee shape, so both are carried and
            #: neither is recomputed from the other.
            eod_summary.append((
                _eod_outcome(
                    work_date=work_date, employee=employee, identity=ident,
                    tasks=tasks, register=reg, health=health,
                    cutoff_at=collected["cutoff_at"],
                    queue_rows=mine_queue if q_ok else []),
                list(reg.tasks) if reg else [],
                health.get(sr.PH_DAILY_REGISTER) == "OK",
                #: The identity object and the allocation id, for the
                #: employee-wise tab: it keys on the canonical staff id
                #: and shows `NO ID` for a person who has none, neither
                #: of which can be recovered from the outcome alone.
                ident, alloc_id))

    history.merge(escalations)

    return {
        tsr.QA_0900.title: qa0900,
        tsr.QA_1500.title: qa1500 if checkpoint == "1500" else None,
        tsr.DETAIL.title: detail,
        tsr.REGISTER.title: register_rows,
        tsr.ESCALATIONS.title: tsr.escalation_rows(history),
        #: The TAB: exactly ONE row per employee per work date, every one
        #: of their work cards aggregated into it.
        tsr.EOD_SUMMARY.title: (
            _employee_rows(eod_summary, collected,
                           reconciliation_counts(eod_validation_log))
            if checkpoint == "1745" else None),
        #: `EOD Card Detail` used to be supplied here, one row per work
        #: card. Retired 2026-12-02 at the requester's instruction: the
        #: tab was deleted from all five workbooks and per-card rows are
        #: no longer maintained. The spec is out of `tsr.TABS`, so adding
        #: a block here would be refused as an unknown tab anyway.
        #: `EOD Summary` keeps the aggregated counts; the per-card record
        #: is gone.
        #:
        #: The §1 counters, summed from the employee rows above.
        tsr.EOD_KPI.title: (
            _kpi_rows(eod_summary, collected)
            if checkpoint == "1745" else None),
        #: NOT a tab. The per-employee shape, for `write_eod_to_1500_tab`,
        #: which has its own 23-column layout and is out of scope here.
        #: `write_all` ignores any key that is not a tab title.
        EOD_PER_EMPLOYEE: (
            [tsr.eod_summary_row(o, validated_at=collected["run_at"],
                                 basis=basis)
             for o, _c, _k, _i, _a in eod_summary]
            if checkpoint == "1745" else None),
    }


def _detail_link(collected: dict) -> str:
    """A URL to the workbook this row was written to, or "".

    It pointed at the `EOD Card Detail` tab's own gid until 2026-12-02,
    when that tab was deleted at the requester's instruction. There is no
    per-card tab to deep-link to any more, so the link names the workbook
    and stops there - an anchor to a `#gid=` that no longer exists would
    open a blank sheet and look like a fault.

    Written as a plain URL, never a `=HYPERLINK(...)` formula: the writer
    sends values with gspread's default RAW input option, so a formula
    would land on the tab as literal text reading `=HYPERLINK(...`.
    """
    book_id = collected.get("target_spreadsheet_id") or ""
    if not book_id:
        return ""
    return f"https://docs.google.com/spreadsheets/d/{book_id}/edit"


def reconciliation_counts(validation_log: list) -> dict:
    """`(staff_id, work_date) -> {status: n}`, from the column U log.

    Keyed on the work date as well as the person, because a 1745 run also
    SWEEPS earlier dates into `EOD Summary`; keyed on the staff id alone,
    a swept row would have borrowed the current date's counts and quietly
    reported the wrong day's reconciliation.
    """
    out: dict = {}
    for rec in (validation_log or []):
        #: ASSIGNED only. The column names assigned tasks, and the log
        #: also carries the employee's own SELF_REPORTED register cards.
        if rec.get("source_type") != sr.ASSIGNED:
            continue
        sid = rec.get("staff_id")
        if sid is None:
            #: A task whose assignee could not be resolved belongs to
            #: nobody, so it is counted for nobody. It is already
            #: reported in `out["queue_unresolved"]`.
            continue
        key = (sid, rec.get("work_date"))
        out.setdefault(key, {})
        status = rec.get("status")
        out[key][status] = out[key].get(status, 0) + 1
    return out


def _employee_rows(eod_summary: list, collected: dict,
                   recon: dict | None = None) -> list:
    """One row per employee, in the order the identities were read."""
    from collector import eod_employee_summary as ees

    link = _detail_link(collected)
    recon = recon or {}
    rows = []
    for o, cards, ok, ident, alloc_id in eod_summary:
        key = (ident.staff_id, getattr(o, "work_date", None))
        rows.append(ees.employee_summary_row(
            o, cards, ident,
            employee_name=employee_label(ident, alloc_id, ident.staff_id),
            source_ok=ok, detail_link=link,
            identity_detail=getattr(ident, "detail", ""),
            reconciliation_counts=recon.get(key)))
    return rows


def _kpi_rows(eod_summary: list, collected: dict) -> list:
    """The one KPI row for this work date. A list, because the writer
    takes a block of rows per tab and upserts it by key."""
    from collector import eod_employee_summary as ees

    rows = _employee_rows(eod_summary, collected)
    if not rows:
        return []
    health = collected["health"]
    reg_health = health.get(sr.PH_DAILY_REGISTER, "OK")
    return [ees.kpi_row(
        rows,
        work_date=collected["work_date"],
        team=collected.get("team_name") or f"team {TEAM_ID}",
        cutoff_at=collected["cutoff_at"],
        #: Where the cutoff came from, so nobody reads an ON TIME label
        #: without knowing what it was measured against. Unchanged by
        #: this redesign: no deadline is modified here.
        cutoff_authority=collected.get("cutoff_authority")
        or f"checkpoint {collected['checkpoint']}, "
           f"collector.checkpoints (approved value)",
        source_health=reg_health,
        validated_at=collected["run_at"])]


def _eod_outcome(*, work_date, employee, identity, tasks, register, health,
                 cutoff_at, queue_rows=()):
    """One employee's previous-day EOD outcome, from sources already read.

    Nothing here re-queries anything: the 17:45 collection has all of it.
    """
    reg_ok = health.get(sr.PH_DAILY_REGISTER) == "OK"
    reg_tasks = list(register.tasks) if register else []

    #: Earliest submission is the one that answers "did they file today",
    #: because `daily_task` stamps every row of a submission alike.
    stamps = [t.submitted_at for t in reg_tasks if t.submitted_at]
    submitted_at = min(stamps).isoformat(sep=" ") if stamps else ""

    verdict, why = epd.classify_timeliness(
        activities=len(reg_tasks), submitted_at=submitted_at,
        cutoff_at=cutoff_at, source_ok=reg_ok)

    #: An assigned task the employee never received is not their failure.
    actionable, excluded = [], []
    for t in tasks:
        skip, _why = epd.excluded_from_employee(
            delivered=sr.MY_WORK in t.sources, status=t.status, note=t.note)
        (excluded if skip else actionable).append(t)
    delivered = [t for t in actionable if sr.MY_WORK in t.sources]

    #: The two lists, side by side, for a reader to compare. No automatic
    #: per-task match is attempted: the employee types item IDs and prose,
    #: the assigned task carries a BP reference and a title, and
    #: `daily_task` has no reference column. A MATCHED count here read as
    #: authoritative while meaning nothing.
    assigned_refs = sorted({t.bp_ref for t in actionable if t.bp_ref})

    #: The text of each assigned task, so its listing ids can be found.
    #: The task DETAIL carries only the title; the listings a task covers
    #: live in the queue row's Instructions / Deliverable / Acceptance
    #: Criteria, which is why those are read here and not the title alone.
    text_by_ref: dict = {}
    for t in actionable:
        if t.bp_ref:
            text_by_ref.setdefault(t.bp_ref, []).append(t.description or "")
    for q in (queue_rows or []):
        ref = str(q.get("bp_ref") or "").strip()
        if not ref or ref not in text_by_ref:
            continue
        text_by_ref[ref].extend(
            str(q.get(k) or "") for k in
            ("title", "instructions", "deliverable", "acceptance_criteria"))
    assigned_text = {r: " ".join(v) for r, v in text_by_ref.items()}

    eod_ids = sorted({str(i).strip().upper()
                      for t in reg_tasks for i in (t.product_ids or ())
                      if str(i).strip()})
    covers = epd.coverage(assigned_text, eod_ids)

    reported_work = [
        f"[{t.category or 'uncategorised'} | {t.account or 'no account'}] "
        f"{t.description}".strip()
        for t in sorted(reg_tasks, key=lambda x: x.task_no)]

    claimed = sum(1 for t in reg_tasks if epd.is_completion_claim(t.status))
    verified = sum(1 for t in reg_tasks
                   if epd.verified_completion(
                       claim=epd.is_completion_claim(t.status),
                       proof_state=("URL" if t.proof else "NO_PROOF"),
                       proof_inspected="NO",
                       review_stored=t.review) == epd.VERIFIED)
    no_proof = sum(1 for t in reg_tasks if not t.proof)
    blocked = sum(1 for t in reg_tasks
                  if t.blocker or not epd.is_completion_claim(t.status))

    return epd.EodOutcome(
        work_date=work_date, employee=employee,
        staff_id=identity.staff_id if identity.is_resolved else "NOT VERIFIED",
        assigned_actionable=len(actionable), delivered=len(delivered),
        activities=len(reg_tasks), submitted_at=submitted_at,
        cutoff_at=cutoff_at, timeliness=verdict, timeliness_reason=why,
        assigned_refs=assigned_refs, reported_work=reported_work,
        eod_listing_ids=eod_ids, coverage=covers,
        claimed_done=claimed, verified_done=verified,
        pending_blocked=blocked, missing_proof=no_proof,
        source_health=health.get(sr.PH_DAILY_REGISTER, "OK"),
        excluded_not_employee_fault=len(excluded))


def _approved_23(work_date, collected, employee, ident, tasks, mw_ok,
                 health) -> list:
    """The 23 approved EOD values.

    Produced here only for the staging tab. The production
    `15-00 EOD Validation` tab is still written by the existing engine
    and is not touched by this runner.
    """
    assigned = [t for t in tasks if t.counts_as_assigned]
    on_sheet = [t for t in assigned if sr.MY_WORK in t.sources]
    feed = "OK" if mw_ok else health.get(sr.MY_WORK, "UNAVAILABLE")
    dec = ev.decide([t.assessment for t in assigned if t.assessment],
                    feed_ok=mw_ok, feed_state=feed)
    return [
        work_date, collected["cutoff_at"], collected["run_at"],
        employee, ident.staff_id if ident.is_resolved else tsr.NV,
        len(assigned), len(on_sheet), len(assigned) - len(on_sheet),
        0, 0, 0, 0, tsr.NV, 0, 0, 0, 0,
        0 if mw_ok else len(assigned), 0,
        tsr.NV, feed, dec.verdict, dec.reason,
    ]


# ---------------------------------------------------------------------------

def _target_workbook_id(cfg: dict) -> str | None:
    """The workbook this team's report goes to, from configuration alone.

    `staging_spreadsheet_id` wins, then the ACTIVE team's delivery file -
    never a hard-coded team18 one. Returns None rather than raising: a
    dry run has no business failing because a credential file is absent,
    and the live path still refuses when it cannot resolve a target.
    """
    target = cfg.get("staging_spreadsheet_id")
    if target:
        return target
    from collector import team_profile as tp
    delivery = tp.get_profile(TEAM_KEY).delivery_file
    if not delivery.exists():
        return None
    return json.loads(
        delivery.read_text(encoding="utf-8")).get("spreadsheet_id")


def _team_display_name() -> str:
    from collector import team_profile as tp
    try:
        return tp.get_profile(TEAM_KEY).display_name
    except Exception:                                   # noqa: BLE001
        return f"team {TEAM_ID}"


def _cutoff_authority(checkpoint: str) -> str:
    """Where this checkpoint's cutoff comes from, in words.

    Printed on the KPI tab so nobody reads an ON TIME label without
    knowing what it was measured against. This redesign changes NO
    deadline: the value is whatever `collector.checkpoints` already
    approved for the checkpoint being run.
    """
    try:
        c = checkpoints.settings(team=TEAM_KEY, reload=True)
    except Exception as exc:                            # noqa: BLE001
        return f"cutoff authority unreadable: {type(exc).__name__}"
    if checkpoint == "1745":
        return (f"checkpoint 1745 reconciliation cutoff - "
                f"{c.reconciliation_detail}")
    if checkpoint == "1500":
        return f"EOD deadline - {c.dashboard_eod_detail}"
    return f"assignment cutoff {c.assignment_cutoff_hhmm}"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--checkpoint", choices=("0900", "1500", "1745"),
                    default="0900",
                    help="1745 is the assigned-task vs PH-register "
                         "reconciliation. It refuses until its time is "
                         "approved in config/team18_pilot.json.")
    ap.add_argument("--live", action="store_true",
                    help="write the five staging tabs. Refused unless "
                         "three_source_enabled is true in the config.")
    ap.add_argument("--force", action="store_true",
                    help="run the 15:00 checkpoint before its deadline")
    ap.add_argument("--date", default=None, help="work date, YYYY-MM-DD")
    ap.add_argument("--eod-previous-day", action="store_true",
                    help="the previous APPROVED WORKING day's EOD: implies "
                         "--checkpoint 1745 and --date <previous working "
                         "day>, so a Monday run reads Friday. This is what "
                         "the single 09:00 scheduler uses, and it needs no "
                         "--force because yesterday's cutoff has passed.")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--team", default=None,
                    help="a collector.team_profile key: team18 (default), "
                         "team19, team22 or team23. Each has its own config, "
                         "roster, workbook, ledger and run-key prefix, so two "
                         "teams cannot overwrite each other's rows. Omitted, "
                         "this is Team 18 exactly as before.")
    args = ap.parse_args()

    # Before anything reads a config, a roster or a workbook id.
    try:
        key = set_team(args.team)
    except Exception as exc:                            # noqa: BLE001
        print(f"blocked: {exc}")
        return 2
    print(f"team              {key}  (team_id {TEAM_ID}, "
          f"{len(STAFF_IDS)} member(s))")

    if args.eod_previous_day:
        if args.date:
            print("blocked: --eod-previous-day derives the work date, so it "
                  "cannot be combined with --date. Drop one of them.")
            return 2
        today = datetime.now(checkpoints.settings(
            team=TEAM_KEY, reload=True).tz).date().isoformat()
        args.checkpoint = "1745"
        args.date = epd.previous_business_date(today)
        print(f"eod-previous-day  run date {today} -> EOD work date "
              f"{args.date}")
        if not epd.is_working_day(today):
            print(f"{today} is not a working day (Mon-Fri; no approved "
                  f"holiday calendar exists). Nothing run.")
            return 3

    try:
        cfg = load_config()
    except SetupError as exc:
        print(f"blocked: {exc}")
        return 2

    enabled, why = is_enabled(cfg)

    if args.status:
        print(f"config            {CONFIG}")
        print(f"staging workbook  "
              f"{'set' if cfg.get('staging_spreadsheet_id') else 'NOT SET'}")
        print(f"ph_dashboard dsn  "
              f"{'set' if cfg.get('ph_dashboard_dsn') else 'NOT SET'}")
        print(f"live writes       {enabled}")
        if not enabled:
            print(f"                  {why}")
        print(f"tabs              {', '.join(tsr.TAB_TITLES)}")
        print(f"schema version    {tsr.SCHEMA_VERSION}")
        try:
            _c = checkpoints.settings(team=TEAM_KEY, reload=True)
            _t = (_c.reconciliation_cutoff.strftime("%H:%M")
                  if _c.reconciliation_cutoff else "NOT CONFIGURED")
            print(f"1745 checkpoint   {_t} "
                  f"{'APPROVED' if _c.reconciliation_approved else 'REFUSED'}"
                  f" - {_c.reconciliation_detail}")
        except Exception as _exc:                             # noqa: BLE001
            print(f"1745 checkpoint   unreadable: "
                  f"{type(_exc).__name__}: {_exc}")
        return 0

    if args.live and not enabled:
        print(f"blocked: {why}")
        return 2

    try:
        collected = collect(cfg, args.checkpoint, work_date=args.date,
                            force=args.force)
    except SetupError as exc:
        print(f"blocked: {exc}")
        return 2
    except checkpoints.CheckpointConfigError as exc:
        # An unapproved or malformed checkpoint time is a setup problem, not
        # a crash. A scheduled run must say so on one line and exit 2; a
        # traceback in Task Scheduler is how the 2026-11-19 failure hid.
        print(f"blocked: {exc}")
        return 2

    if collected.get("fatal"):
        print(f"source failure: {collected['fatal']}")
        for k, v in collected["health"].items():
            print(f"  {k:<26} {v}")
        return 4

    #: Resolved BEFORE the rows are built, because `Details Link` is a
    #: cell value and a cell value cannot be back-filled after a write.
    collected["target_spreadsheet_id"] = _target_workbook_id(cfg) or ""
    collected["team_name"] = _team_display_name()
    collected["cutoff_authority"] = _cutoff_authority(args.checkpoint)

    #: A live run opens the workbook HERE and reuses the handle for the
    #: write, so the run authorises once.
    #:
    #: It used to read the `EOD Card Detail` tab's gid at this point so
    #: `Details Link` could deep-link to it. That tab was deleted on
    #: 2026-12-02 and the link now names the workbook, so there is no gid
    #: to look up and no reason for this block to fail a run.
    _book = None
    if args.live:
        try:
            import google_credentials as gc_early
            _book = gc_early.authorize().open_by_key(
                collected["target_spreadsheet_id"])
        except Exception as exc:                        # noqa: BLE001
            print(f"note: the workbook could not be opened early "
                  f"({type(exc).__name__}: {str(exc)[:90]}); it will be "
                  f"opened again for the write.")
            _book = None

    blocks = build_blocks(collected)
    blocks = _sweep_back(cfg, args, collected, blocks)

    print(f"checkpoint        {args.checkpoint}")
    print(f"work date         {collected['work_date']}")
    print(f"cutoff            {collected['cutoff_at']}")
    print(f"snapshot basis    {collected['snapshot_basis']}")
    for k, v in collected["health"].items():
        print(f"  health {k:<26} {v}")
    print(f"identities        "
          f"{sum(1 for i in collected['identities'].values() if i['state'] == 'RESOLVED')}"
          f"/{len(collected['identities'])} resolved, "
          f"unresolved {collected.get('unresolved')}")
    for title, rows in blocks.items():
        print(f"  {title:<32} "
              f"{'(not this checkpoint)' if rows is None else f'{len(rows)} rows'}")

    dest = args.out or (PREVIEW_DIR /
                        f"_three_source_{args.checkpoint}.json")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(
        {"meta": {k: v for k, v in collected.items()
                  if k not in ("identities_obj", "registers", "posts",
                               "events", "queue_rows", "cutoff_naive")},
         "blocks": {k: v for k, v in blocks.items()}},
        indent=2, default=str), encoding="utf-8")
    print(f"\nrendered to {dest}")

    if not args.live:
        print("DRY RUN: nothing was sent to Google")
        return 0

    import google_credentials as gc
    # The staging workbook was cancelled on 2026-11-24 (403 PERMISSION_DENIED
    # for the automation account), and the decision recorded in the credential
    # file is that reporting goes to the production Utharsika workbook, which
    # that account can already write. So `staging_spreadsheet_id` is the
    # override and the team's own workbook is the default; an absent staging
    # id used to reach `open_by_key(None)` and fail with a bare 404.
    #
    # The five tabs exist there as at 2026-11-25 and the writer still refuses
    # any workbook whose id is not the target it was given, and any tab whose
    # headers do not match `three_source_report.TABS` exactly.
    # The ACTIVE team's delivery file, never a hard-coded team18 one:
    # writing team 23's report into Utharsika's workbook is the exact
    # cross-team accident this whole expansion has to not make.
    target = collected.get("target_spreadsheet_id") or _target_workbook_id(cfg)
    if not target:
        raise SetupError(
            "no target workbook: neither staging_spreadsheet_id nor the "
            "team's spreadsheet_id is set in the credential files.")
    book = _book if _book is not None else gc.authorize().open_by_key(target)
    writer = tsw.ThreeSourceWriter(book=book,
                                   expected_spreadsheet_id=target,
                                   dry_run=False)
    report = writer.write_all({k: v for k, v in blocks.items()
                               if v is not None})
    for r in report.results:
        print(f"  {r.title:<32} {r.state:<28} "
              f"+{r.rows_appended} ~{r.rows_updated}  {r.detail[:60]}")
    print(f"wrote to Google   {report.wrote_to_google}")
    if report.refused:
        return 1
    return 0 if report.ok else 5


if __name__ == "__main__":
    raise SystemExit(main())
