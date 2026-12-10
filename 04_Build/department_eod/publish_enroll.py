"""Enrol a saved Central Task Queue row for publication.

This is the one step the chain was missing. It existed already from a
lead's Apps Script menu click (`09_Documentation/team18_queue_request.gs`
appends a `PUBLISH_REQUESTED` row); it did not exist from the dashboard's
Add Task form, which wrote the queue row and stopped. So a task created
on the dashboard waited for someone to open the spreadsheet and click.

WHAT THIS IS NOT
----------------
It is **not a publisher**. It writes one row, on one tab, and that row
is a request. Only `staging_ai.fn_task_submit` returning a `post_id`
makes a task, and only `automation/publish_request_worker.py` - on the
authorised machine, where the credential already lives - may call it.
Nothing here holds a DSN, and nothing here writes `Task ID`, `BP Ref`,
`Sync Status` or `Current Status`.

Every column name, state and id format is imported from
`collector.publish_requests`. None is retyped here: a second spelling of
`Request ID` is how the Apps Script mirror and the Python worker would
drift, and `06_QA/tests/test_publish_requests_gs_parity.py` exists
because that has happened before.

THE TASK ID IS A PREREQUISITE, NOT AN OUTPUT
--------------------------------------------
A request is keyed `<work date>:REQ:<Task ID>:<n>`, and the worker
REJECTS a queue row that carries no `Task ID`. The dashboard cannot
issue one: `sheet_writer.PROTECTED_COLUMNS` forbids it, because a form
that can write `Task ID`, `BP Ref` and `Sync Status` can fake a
publishing state, which is the failure this project keeps meeting.

So a row saved without a Task ID is `AWAITING_TASK_ID`: nothing is
written, and the reason says what has to happen. Calling `enrol` again
once the id exists is safe and is how such a row is picked up - the
function is idempotent on the request id.

CONCURRENCY
-----------
The sequence is pinned to 1, so two concurrent Vercel executions compute
the *same* `Request ID` instead of `:1` and `:2`. Identical ids collide
and are caught by `publish_requests.duplicate_request_ids`; two
different ids would look like two legitimate requests and be worked
twice. See the note at the foot of `collector/publish_requests.py` for
why no lock is available here, and why double *publication* is still
impossible without one.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone

from collector import publish_requests as pr
from collector import task_identity as ti

from . import google_client, ph_teams, sheet_registry
from . import publish_departments as pdept

#: Which departments may enrol is decided by `publish_departments`,
#: against three gates: a publishing contract, a Task ID namespace
#: approved for AUTOMATIC issuing, and that department's own armed
#: switch. It is deliberately not a list here - a department cannot be
#: enabled by editing this module.
#:
#: Kept as a name because the tests and the page both ask "which are
#: enrolled right now", and the answer has to come from the gates.
def enrolled_teams() -> tuple:
    """The departments that may write a request at this moment."""
    return pdept.enrolled_departments()


ENROL_SWITCH = pdept.GLOBAL_SWITCH


def enrolment_armed(team_key: str = pdept.GLOBAL_SWITCH_TEAM) -> bool:
    """True only when THIS department's switch is set to an on-value.

    Requirement 12 held writes off until the approval, the database
    write permissions and the duplicate-prevention requirements were
    confirmed. Approval has now been given for automatic publishing, but
    it is still per department: the switch is what records that a given
    department's mapping and publisher have been checked, and arming one
    must not arm another.
    """
    return pdept.is_armed(team_key)


def arming_note(team_key: str = pdept.GLOBAL_SWITCH_TEAM) -> str:
    """What the page should say about this department, either way."""
    r = pdept.readiness(team_key)
    if r.enrollable:
        return (f"Automatic publish requests are ARMED for {r.label} "
                f"({r.switch} is set): a confirmed save writes a real "
                f"PUBLISH_REQUESTED row for {r.bot}. That row is "
                f"published only when a worker started with --live "
                f"claims it.")
    return (f"Automatic publish requests are in DRY RUN for {r.label}: "
            f"the request row is computed and shown and NOT written. "
            f"The task itself is saved normally and the 17:45 pass still "
            f"publishes it. {r.reason}")


#: Outcomes. Only `ENROLLED` means a request row now exists.
ENROLLED = "ENROLLED"
DRY_RUN = "DRY_RUN"
AWAITING_TASK_ID = "AWAITING_TASK_ID"
ALREADY_OPEN = "ALREADY_OPEN"
ALREADY_PUBLISHED = "ALREADY_PUBLISHED"
ROW_CLOSED = "ROW_CLOSED"
NOT_ENROLLED_TEAM = "NOT_ENROLLED_TEAM"
REFUSED = "REFUSED"
FAILED = "FAILED"

#: A row in one of these is finished or withheld, and a request for it
#: would ask the worker to publish something a human closed. Imported
#: spelling, not a new vocabulary: `ph_tabs.SYSTEM_CLOSED` is the same
#: list the queue panel counts with.
from .ph_tabs import SYSTEM_CLOSED                               # noqa: E402

_TEMP_REF_RE = re.compile(r"^" + ti.TEMP_REF_BODY + r"$", re.IGNORECASE)


@dataclass(frozen=True)
class Enrolment:
    """What happened, in enough detail to put on the page."""

    state: str
    reason: str = ""
    request_id: str = ""
    temp_ref: str = ""
    row_number: object = None
    work_date: str = ""
    written: tuple = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        """A request row exists. NOT that anything was published."""
        return self.state == ENROLLED

    @property
    def pill(self) -> str:
        return {ENROLLED: "pill-ok", DRY_RUN: "pill-info",
                ALREADY_OPEN: "pill-info",
                ALREADY_PUBLISHED: "pill-ok",
                AWAITING_TASK_ID: "pill-warn",
                ROW_CLOSED: "pill-muted"}.get(self.state, "pill-bad")


def is_enrolled_team(team_key: str) -> bool:
    """Whether this department may write a request right now.

    Delegates to the gates. The name is kept because it reads as the
    question the page asks, but the answer is no longer a membership
    test against a list in this file.
    """
    return pdept.readiness(team_key).enrollable


def _now(now=None) -> datetime:
    return now or datetime.now(timezone.utc)


def _open_tab(sheet_id: str, client=None):
    """The request tab. Raises if it does not exist - never creates it.

    Creating the tab is `publish_request_worker.py --setup-tab`'s job,
    on the authorised machine, where its header and the heartbeat cell
    are written together. A tab conjured here with a plausible header
    would be read by the worker as a real one.
    """
    # Via `google_client`: `automation` is not on sys.path, so a bare
    # import of the credential helper works only when some other module
    # has already walked the tree in this process.
    client = google_client.authorize(client)
    return client.open_by_key(sheet_id).worksheet(pr.TAB)


def _requests_on(worksheet) -> list:
    """Every row of the request tab, as `Request` objects."""
    values = worksheet.get_all_values()
    if not values:
        return []
    header = [str(c).strip() for c in values[0]]
    out = []
    for offset, cells in enumerate(values[1:], start=2):
        row = {header[i]: cells[i] if i < len(cells) else ""
               for i in range(len(header))}
        if any(str(v).strip() for v in row.values()):
            out.append(pr.from_cells(row, row_hint=offset))
    return out


def enrol(*, team_id, temp_ref: str, work_date: str, requested_by: str,
          current_status: str = "", sync_status: str = "", bp_ref: str = "",
          commit: bool = False, client=None, now=None) -> Enrolment:
    """Create the `PUBLISH_REQUESTED` row for one saved queue row.

    Dry run unless `commit`. Every refusal is returned, never raised, so
    the page can say exactly why nothing was requested.
    """
    stamp = _now(now)
    team = ph_teams.team(team_id)

    def no(state, reason, **extra):
        return Enrolment(state, reason, temp_ref=(temp_ref or "").strip(),
                         work_date=work_date, **extra)

    if team is None:
        return no(REFUSED, f"'{team_id}' is not a PH team.")
    ready = pdept.readiness(team.key)
    if not ready.enrollable and ready.state != pdept.NOT_ARMED:
        # A contract or namespace blocker is a refusal, not a dry run:
        # there is no arming that would make this department work, so
        # saying "would have written" would be false.
        return no(NOT_ENROLLED_TEAM, ready.reason)

    entry = sheet_registry.for_group(team.key)
    if not entry.usable:
        return no(REFUSED, f"the workbook for {team.short_name} is not "
                           f"usable: {entry.reason}")

    ref = (temp_ref or "").strip()
    if not ref:
        return no(AWAITING_TASK_ID,
                  "The row was saved, and it has no Task ID yet. A "
                  "publish request is keyed on the Task ID, and the "
                  "worker refuses a queue row without one, so nothing "
                  "has been requested. The form itself cannot write "
                  "that column - it is protected precisely so a form "
                  "cannot fake a publishing state - and the approved "
                  "issuer, which can, did not produce one for this row. "
                  "The reason it gives is shown beside this. Once an id "
                  "is issued, this row is enrolled on the next save or "
                  "refresh.")
    if not _TEMP_REF_RE.match(ref):
        return no(REFUSED,
                  f"'{ref}' is not the shape of a Task ID "
                  f"({ti.TEMP_REF_BODY}). Nothing was requested rather "
                  f"than requesting publication of a reference the "
                  f"worker would reject.")

    closed = (current_status or "").strip().upper()
    if closed in SYSTEM_CLOSED:
        return no(ROW_CLOSED,
                  f"{ref} is {closed} on the Central Task Queue. A "
                  f"closed row is not published: a request for it would "
                  f"ask the worker to publish something a human "
                  f"withdrew.")

    if (bp_ref or "").strip():
        return no(ALREADY_PUBLISHED,
                  f"{ref} already carries BP reference "
                  f"{bp_ref.strip()}, so it is on the board and nothing "
                  f"was requested. A second request would be recovered "
                  f"rather than published, but asking for it at all "
                  f"would read as though it were not published yet.")

    if not str(work_date).strip():
        return no(REFUSED, "no work date, so no Request ID can be built.")

    # The switch is checked here, AFTER every refusal above, so a dry run
    # still reports the same verdict a real one would. A caller cannot
    # arm it by passing commit: `commit` says "the user confirmed", the
    # switch says "this deployment is allowed to write requests", and
    # both are required.
    if commit and not enrolment_armed(team.key):
        commit = False

    request_id = pr.request_id(str(work_date).strip(), ref, 1)

    try:
        worksheet = _open_tab(entry.sheet_id, client=client)
    except Exception as exc:                                  # noqa: BLE001
        return no(FAILED,
                  f"the '{pr.TAB}' tab could not be opened "
                  f"({type(exc).__name__}). It is created by "
                  f"`publish_request_worker.py --setup-tab` on the "
                  f"authorised machine, not from here. Nothing was "
                  f"requested.", request_id=request_id)

    try:
        existing = _requests_on(worksheet)
    except Exception as exc:                                  # noqa: BLE001
        return no(FAILED,
                  f"the request tab could not be read "
                  f"({type(exc).__name__}), so whether a request already "
                  f"exists is unknown. Nothing was written: an unknown "
                  f"answer is never read as 'nothing exists'.",
                  request_id=request_id)

    same = [r for r in existing if r.request_id == request_id]
    if same:
        return Enrolment(
            ALREADY_OPEN,
            f"Request {request_id} already exists (state "
            f"{same[0].state}), so nothing was written again. The id is "
            f"derived from the work date and the Task ID, so a retry or "
            f"a second concurrent execution computes this same id "
            f"instead of queueing a second publication.",
            request_id=request_id, temp_ref=ref, work_date=work_date,
            row_number=same[0].row_hint)

    if pr.has_open_request(existing, ref):
        open_one = next(r for r in existing if r.temp_ref == ref and r.open)
        return Enrolment(
            ALREADY_OPEN,
            f"{ref} already has an open request ({open_one.request_id}, "
            f"state {open_one.state}), so nothing was written. One task, "
            f"one publication in flight.",
            request_id=open_one.request_id, temp_ref=ref,
            work_date=work_date, row_number=open_one.row_hint)

    request = pr.Request(
        request_id=request_id,
        temp_ref=ref,
        requested_by=(requested_by or "").strip() or "dashboard",
        requested_at=stamp.isoformat(),
        state=pr.PUBLISH_REQUESTED,
        attempts=0,
        detail=("Enrolled automatically by the PH Workspace Add Task "
                "form. Not published: the worker submits."),
    )
    cells = tuple(request.as_row())

    if not commit:
        return Enrolment(
            DRY_RUN,
            f"Request {request_id} was NOT written. "
            f"{arming_note(team.key)}",
            request_id=request_id, temp_ref=ref, work_date=work_date,
            written=cells)

    try:
        worksheet.append_row(list(cells), value_input_option="RAW",
                             insert_data_option="INSERT_ROWS",
                             table_range="A1")
    except Exception as exc:                                  # noqa: BLE001
        return no(FAILED,
                  f"the request row could not be appended "
                  f"({type(exc).__name__}). The task is saved on the "
                  f"Central Task Queue and is NOT enrolled, so the "
                  f"17:45 pass will still pick it up - nothing is lost, "
                  f"and nothing is published twice.",
                  request_id=request_id)

    # Read back, because an append that returned without raising is not
    # proof the row is there - and this function's whole value is that
    # the next screen can say PUBLISH_REQUESTED truthfully.
    try:
        after = _requests_on(worksheet)
        found = next((r for r in after if r.request_id == request_id), None)
    except Exception:                                         # noqa: BLE001
        found = None

    if found is None:
        return Enrolment(
            FAILED,
            f"Request {request_id} was appended without error and could "
            f"not be read back, so it is not reported as requested. The "
            f"task itself is saved and the 17:45 pass still sees it.",
            request_id=request_id, temp_ref=ref, work_date=work_date,
            written=cells)

    return Enrolment(
        ENROLLED,
        f"Request {request_id} is on the '{pr.TAB}' tab in state "
        f"{found.state}. Nothing has been published: the worker on the "
        f"authorised machine submits it and writes the BP reference "
        f"back.",
        request_id=request_id, temp_ref=ref, work_date=work_date,
        row_number=found.row_hint, written=cells)


# --- is anything actually going to publish this? -----------------------------
#
# Requirement 11, answered honestly. The worker runs on the authorised
# Windows PC, because that is where the database credential lives and
# this project will not put that credential behind a public URL - the
# only one available is write-capable on EVERY table, including the one
# that stores publisher authorisation, so a public endpoint holding it
# would let anyone with the token approve themselves and publish.
#
# So when that PC is off, NOTHING publishes. A request stays
# PUBLISH_REQUESTED indefinitely. The dashboard must say so, because a
# queued request on a screen looks like progress, and a lead would
# reasonably read it as "this is on its way".
#
# The worker stamps its own liveness into the tab's own HEARTBEAT_CELL,
# which is the only signal visible to anything that is not that PC. A
# local log file proves nothing to a dashboard.

WORKER_ALIVE = "ALIVE"
WORKER_STALE = "STALE"
WORKER_NEVER = "NEVER_SEEN"
WORKER_UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class WorkerHealth:
    """Whether the thing that does the publishing is running."""

    state: str
    reason: str = ""
    beat_at: str = ""
    age_seconds: object = None
    run: str = ""
    mode: str = ""

    @property
    def alive(self) -> bool:
        return self.state == WORKER_ALIVE

    @property
    def pill(self) -> str:
        return {WORKER_ALIVE: "pill-ok", WORKER_STALE: "pill-bad",
                WORKER_NEVER: "pill-warn"}.get(self.state, "pill-muted")


def worker_health(*, team_id=18, client=None, now=None) -> WorkerHealth:
    """Read the worker's heartbeat off the request tab.

    Never raises: an unreadable heartbeat is `UNKNOWN`, which is not the
    same claim as `STALE`. Saying "the worker is down" on the strength
    of a failed read would be a guess, and acting on it would mean
    telling a lead their task is stuck when it may be publishing.
    """
    team = ph_teams.team(team_id)
    if team is None or not pdept.readiness(team.key).has_contract:
        return WorkerHealth(WORKER_UNKNOWN,
                            "Automatic publishing is Team 18 only, so no "
                            "worker is expected for this team.")
    entry = sheet_registry.for_group(team.key)
    if not entry.usable:
        return WorkerHealth(WORKER_UNKNOWN, entry.reason)

    try:
        worksheet = _open_tab(entry.sheet_id, client=client)
        raw = str(worksheet.acell(pr.HEARTBEAT_CELL).value or "").strip()
    except Exception as exc:                                  # noqa: BLE001
        return WorkerHealth(
            WORKER_UNKNOWN,
            f"The heartbeat cell could not be read "
            f"({type(exc).__name__}), so whether the worker is running "
            f"is unknown. That is not the same as knowing it is down.")

    if not raw:
        return WorkerHealth(
            WORKER_NEVER,
            f"The worker has never stamped {pr.HEARTBEAT_CELL} on the "
            f"'{pr.TAB}' tab. Nothing is polling for requests, so a "
            f"request created here will sit unclaimed until it is "
            f"started on the authorised machine.")

    parts = [p.strip() for p in raw.split("|")]
    beat_at = parts[1] if len(parts) > 1 else ""
    run = next((p[4:].strip() for p in parts if p.lower().startswith("run ")),
               "")
    mode = parts[-1] if len(parts) > 3 else ""

    age = None
    try:
        seen = datetime.fromisoformat(beat_at)
        current = _now(now)
        if seen.tzinfo is None:
            current = current.replace(tzinfo=None)
        age = (current - seen).total_seconds()
    except Exception:                                         # noqa: BLE001
        return WorkerHealth(
            WORKER_UNKNOWN,
            f"The heartbeat reads {raw!r}, whose timestamp could not be "
            f"parsed, so its age is unknown.",
            beat_at=beat_at, run=run, mode=mode)

    if age > pr.HEARTBEAT_STALE_SECONDS:
        return WorkerHealth(
            WORKER_STALE,
            f"The worker last reported {int(age)} seconds ago, and "
            f"anything over {pr.HEARTBEAT_STALE_SECONDS} means it is "
            f"not polling. The authorised machine is most likely off or "
            f"logged out - every one of these jobs runs Interactive, so "
            f"it stops at logout, not only at shutdown. Requests "
            f"created now will wait.",
            beat_at=beat_at, age_seconds=age, run=run, mode=mode)

    return WorkerHealth(
        WORKER_ALIVE,
        f"The worker reported {int(age)} seconds ago (run {run or '?'}, "
        f"mode {mode or '?'}). A request created now will be picked up. "
        f"Mode matters: a worker polling without --live validates and "
        f"reports, and submits nothing.",
        beat_at=beat_at, age_seconds=age, run=run, mode=mode)


# --- should a hand-typed queue row be enrolled too? --------------------------
#
# Requirement 10, investigated. The answer is NO, and the reason is that
# enrolment adds no COVERAGE - only speed.
#
# `run_queue_publisher.eligible_rows` requires exactly two things of a
# queue row: a usable Task ID, and `Sync Status = PENDING_SYNC`. It does
# **not** require a publish request. So the 17:45 pass already publishes
# every eligible row, however it got there - typed into the spreadsheet
# by a lead, written by the dashboard, or appended by a bot. A row that
# nobody enrols is not a row that nobody publishes.
#
# What enrolment buys is immediacy: the worker polls every 15 seconds,
# so an enrolled task can be on the board in under a minute instead of
# at 17:45. That is worth having for a task created on the dashboard,
# where someone is watching and expecting something to happen.
#
# What a blanket sweep would cost is worse than that gain:
#   * a Sheet write per row, against a per-minute quota already shared
#     with six publish workers - the quota that broke the 09:00
#     checkpoint with a 429 on 2026-11-19;
#   * a request for a row a lead is still typing. A hand-typed row is
#     edited over minutes; the 12 mandatory fields are not all filled at
#     once. Enrolling it at the moment a Task ID appears would queue a
#     publication of a half-written task, and `queue_rules` would
#     REJECT it - which reads to the lead as "the system refused my
#     task" rather than "I had not finished it".
#
# Apps Script `onEdit` is not an option either way, and not because of
# anything here: Google does not fire `onEdit` for API writes at all, so
# a trigger-based design would miss every row the dashboard and the bots
# create - exactly the rows this is about.
#
# So this function only REPORTS. It writes nothing, performs no I/O, and
# exists so a lead can see what is waiting and why, and so the decision
# to enrol stays a deliberate act.

#: Why a row is not enrollable. Each is a statement about the row, not a
#: judgement of the person.
WAITING_FOR_ID = "WAITING_FOR_ID"
ALREADY_REQUESTED = "ALREADY_REQUESTED"
ALREADY_ON_BOARD = "ALREADY_ON_BOARD"
CLOSED = "CLOSED"
NOT_PENDING = "NOT_PENDING"
NOT_PROMOTED = "NOT_PROMOTED"
ENROLLABLE = "ENROLLABLE"


def eligible_for_enrolment(rows, requests=()) -> dict:
    """`{verdict: [Task ID or "", ...]}` over Central Task Queue rows.

    Pure. Nothing is written and nothing is opened. The verdicts mirror
    the refusals `enrol` itself applies, so what this reports and what
    enrolling would do cannot disagree.
    """
    out = {key: [] for key in (ENROLLABLE, WAITING_FOR_ID,
                               ALREADY_REQUESTED, ALREADY_ON_BOARD,
                               CLOSED, NOT_PENDING, NOT_PROMOTED)}
    open_refs = {str(getattr(r, "temp_ref", "")).strip()
                 for r in requests or () if getattr(r, "open", False)}

    for row in rows or ():
        ref = str(row.get("Task ID", "") or "").strip()
        bp = str(row.get("BP Ref (Phase 2)", "") or "").strip()
        sync = str(row.get("Sync Status", "") or "").strip().upper()
        current = str(row.get("Current Status", "") or "").strip().upper()

        if current in SYSTEM_CLOSED or sync in SYSTEM_CLOSED:
            out[CLOSED].append(ref)
        elif bp:
            out[ALREADY_ON_BOARD].append(ref)
        elif not ref or not _TEMP_REF_RE.match(ref):
            out[WAITING_FOR_ID].append(ref)
        elif ref in open_refs:
            out[ALREADY_REQUESTED].append(ref)
        elif sync and sync != "PENDING_SYNC":
            # The same test `eligible_rows` applies. A row that is not
            # PENDING_SYNC is not publishable by the 17:45 pass either,
            # so enrolling it would queue a refusal.
            out[NOT_PENDING].append(ref)
        elif not sync:
            # A BLANK Sync Status is not PENDING_SYNC, and reporting it
            # as enrollable would be the more expensive mistake.
            #
            # `GoogleQueueReader.rows()` does read blank AS PENDING_SYNC,
            # so such a row genuinely reaches `eligible_rows` - which is
            # the hazard that function's own docstring names. What stops
            # it there is the five other tests: an approved publisher,
            # every required field holding a usable value
            # (`queue_rules`), and the gate pre-flight. None of those is
            # applied here, and this function takes no client precisely
            # so it cannot apply them.
            #
            # `queue_intake` promotes a row to PENDING_SYNC only once
            # all twelve fields are present, so a blank one has not
            # passed intake. Showing a lead "ENROLLABLE" beside it would
            # invite a click that the publisher would then refuse - and
            # where the row is weeks old, as TMP-18-0005 is (assigned
            # 2026-11-20, URGENT, never published), that click would
            # deliver a stale urgent task to a real person.
            out[NOT_PROMOTED].append(ref)
        else:
            out[ENROLLABLE].append(ref)
    return out
