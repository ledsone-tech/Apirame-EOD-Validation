"""
The `Publish Requests` queue: a lead's click, separated from its outcome.

WHY A SEPARATE TAB AND NOT A SYNC STATUS
----------------------------------------
`task_identity.SYNC_STATES` is a closed vocabulary -
`PENDING_SYNC / SYNCED / SYNC_FAILED / SUPERSEDED`. `queue_intake` reads
anything else as `BAD_SYNC_STATUS`, and `eligible_rows` skips a row whose
Sync Status is not `PENDING_SYNC`. So writing `PUBLISH_REQUESTED` into
that column would not add a state: it would make the row unpublishable by
the 17:45 pass and report it as corrupt. The request therefore lives on
its own tab.

That separation is also the point of the design. **A request is not a
publication.** The lead's click records an intent; only
`staging_ai.fn_task_submit` returning a `post_id` makes it a task. The two
must never share a field, because the expensive failure in this project
has always been a cell that claims success the system has not earned -
`Sync Status = SYNCED` with no post, or a post that the gate held.

THE STATE MACHINE

    PUBLISH_REQUESTED   the lead clicked; nothing has been attempted
      -> PROCESSING     a worker has claimed it (stamped with its run id)
        -> SUBMITTED    fn_task_submit returned a post_id. Terminal.
        -> RECOVERED    a post already existed for this source_ref;
                        nothing was inserted. Terminal.
        -> WRITEBACK_PENDING
                        the database accepted it but the queue cell could
                        not be written. **The task exists.** Terminal for
                        the worker, owed to the 08:30 reconciliation.
        -> FAILED       a real failure, with the reason. Retryable.
        -> REJECTED     validation, authorisation or the gate refused it.
                        Terminal until a human changes the row.

`PROCESSING` is not a resting state. A row left in it means a worker died
mid-flight, and `stale_processing` finds those: the task may or may not
exist, so the only safe move is the `source_ref` lookup, never a blind
retry.

THE DUPLICATE GUARD, AT THREE LEVELS

1. `request_id` - `<work date>:REQ:<Task ID>:<n>` - is unique per row, so
   the same click appended twice is one request.
2. an open request for a Task ID blocks a second one (`has_open_request`),
   so a lead double-clicking the menu does not queue two submissions.
3. `task_delivery.existing_submission` on
   `source_ref = TEAM18-QUEUE-<Task ID>` runs inside `sync_one` before
   every submission, which is what makes "never insert twice" a property
   of the code rather than of timing.

Levels 1 and 2 save work. Level 3 is the one that is load-bearing, and it
is not reimplemented here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import task_identity as ti

# --- states -----------------------------------------------------------------
PUBLISH_REQUESTED = "PUBLISH_REQUESTED"
PROCESSING = "PROCESSING"
SUBMITTED = "SUBMITTED"
RECOVERED = "RECOVERED"
WRITEBACK_PENDING = "WRITEBACK_PENDING"
FAILED = "FAILED"
REJECTED = "REJECTED"

#: Anything a worker should pick up.
CLAIMABLE = (PUBLISH_REQUESTED,)

#: Nothing further will happen without a human.
TERMINAL = (SUBMITTED, RECOVERED, WRITEBACK_PENDING, REJECTED)

#: Every value the tab's State column may hold.
STATES = (PUBLISH_REQUESTED, PROCESSING, SUBMITTED, RECOVERED,
          WRITEBACK_PENDING, FAILED, REJECTED)

#: A request still in play for its Task ID: a second click must not queue.
OPEN = (PUBLISH_REQUESTED, PROCESSING, FAILED)

#: The tab, and its columns in order. The worker asserts this header.
TAB = "Publish Requests"
COLUMNS = (
    "Request ID",       # the duplicate guard
    "Task ID",          # TMP-18-nnnn, the queue row this is about
    "Requested By",     # the Google account that clicked
    "Requested At",     # ISO, Asia/Colombo
    "State",            # one of STATES
    "Attempts",         # integer
    "BP Ref",           # only ever written from a real post_id
    "Processed At",      # ISO, when a worker reached a terminal state
    "Worker Run",       # which run touched it, for forensics
    "Detail",           # the reason, verbatim, truncated
)

#: Where the worker stamps "I am alive" ON THE TAB, so Apps Script can
#: see it. A local heartbeat file proves nothing to a lead looking at a
#: spreadsheet, and "Test API Connection" has to answer the question they
#: actually have: is the thing that does the work running?
HEARTBEAT_CELL = "L1"
HEARTBEAT_LABEL = "WORKER HEARTBEAT"

#: A heartbeat older than this means the worker is not polling.
HEARTBEAT_STALE_SECONDS = 180

#: How often the worker may WRITE the heartbeat cell. Deliberately far
#: inside HEARTBEAT_STALE_SECONDS: a Sheets write costs quota and the 09:00
#: checkpoint has already died on a 429, so an idle worker must not spend
#: three writes a minute to say that nothing changed. A pass that did
#: something is stamped immediately regardless.
HEARTBEAT_WRITE_SECONDS = 60

#: How long a PROCESSING row may sit before it is considered abandoned.
STALE_PROCESSING_MINUTES = 10

#: Retry ceiling. A FAILED row is retried this many times in total before
#: it is left for a human. A gate refusal is REJECTED, not FAILED, so it
#: is never retried - retrying a held task just holds it again.
MAX_ATTEMPTS = 3

#: The task-id part is `task_identity`'s own shape, not a second spelling
#: of it. Retyped as `TMP-\d+-\d+` it silently rejected every Digital
#: Marketing id - `TMP-DM-0001` has letters where that pattern wants
#: digits - so `parse_request_id` would have returned None for a request
#: row it had just written, and the duplicate guard that keeps a second
#: click from queueing a second publish would have guarded nothing.
_REQ_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}):REQ:("
                     + ti.TEMP_REF_BODY + r"):(\d+)$", re.IGNORECASE)


def request_id(work_date: str, temp_ref: str, seq: int = 1) -> str:
    """`<work date>:REQ:<Task ID>:<n>`, mirroring the Arrival ID pattern."""
    return f"{work_date}:REQ:{temp_ref}:{seq}"


def parse_request_id(value: str) -> tuple[str, str, int] | None:
    m = _REQ_RE.match((value or "").strip())
    if not m:
        return None
    return m.group(1), m.group(2), int(m.group(3))


@dataclass
class Request:
    """One row of the Publish Requests tab."""

    request_id: str
    temp_ref: str
    requested_by: str = ""
    requested_at: str = ""
    state: str = PUBLISH_REQUESTED
    attempts: int = 0
    bp_ref: str | None = None
    processed_at: str = ""
    worker_run: str = ""
    detail: str = ""
    row_hint: int | None = None

    @property
    def claimable(self) -> bool:
        return self.state in CLAIMABLE

    @property
    def open(self) -> bool:
        return self.state in OPEN

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL

    @property
    def retryable(self) -> bool:
        return self.state == FAILED and self.attempts < MAX_ATTEMPTS

    @property
    def state_is_known(self) -> bool:
        return self.state in STATES

    def as_row(self) -> list:
        return [self.request_id, self.temp_ref, self.requested_by,
                self.requested_at, self.state, self.attempts,
                self.bp_ref or "", self.processed_at, self.worker_run,
                self.detail[:500]]


def from_cells(cells: dict, row_hint: int | None = None) -> Request:
    """Build a Request from a sheet row keyed by header."""
    def g(name, default=""):
        return str(cells.get(name, default) or "").strip()

    attempts_raw = g("Attempts", "0")
    try:
        attempts = int(float(attempts_raw)) if attempts_raw else 0
    except ValueError:
        attempts = 0
    return Request(
        request_id=g("Request ID"),
        temp_ref=g("Task ID"),
        requested_by=g("Requested By"),
        requested_at=g("Requested At"),
        state=g("State") or PUBLISH_REQUESTED,
        attempts=attempts,
        bp_ref=g("BP Ref") or None,
        processed_at=g("Processed At"),
        worker_run=g("Worker Run"),
        detail=g("Detail"),
        row_hint=row_hint,
    )


def has_open_request(requests: list[Request], temp_ref: str) -> bool:
    """Is a request for this Task ID already in play?"""
    return any(r.temp_ref == temp_ref and r.open for r in requests)


def next_sequence(requests: list[Request], work_date: str,
                  temp_ref: str) -> int:
    """The next free `n` for this date and Task ID."""
    used = []
    for r in requests:
        parsed = parse_request_id(r.request_id)
        if parsed and parsed[0] == work_date and parsed[1] == temp_ref:
            used.append(parsed[2])
    return (max(used) + 1) if used else 1


def claimable(requests: list[Request]) -> list[Request]:
    """What a worker should pick up, oldest first.

    Ordered by `Requested At` so a backlog is cleared in the order the
    leads actually clicked, not in sheet order.
    """
    out = [r for r in requests if r.claimable and r.temp_ref]
    return sorted(out, key=lambda r: (r.requested_at or "", r.row_hint or 0))


def stale_processing(requests: list[Request], *, now: datetime,
                     minutes: int = STALE_PROCESSING_MINUTES
                     ) -> list[Request]:
    """PROCESSING rows old enough that their worker is presumed dead.

    These are reported, never auto-retried: the submission may have
    reached the database before the worker died, and the only honest way
    to find out is the `source_ref` lookup.
    """
    cutoff = now - timedelta(minutes=minutes)
    out = []
    for r in requests:
        if r.state != PROCESSING:
            continue
        stamp = r.processed_at or r.requested_at
        try:
            when = datetime.fromisoformat(stamp)
        except (TypeError, ValueError):
            out.append(r)                  # unreadable stamp: suspect it
            continue
        if when.tzinfo is None and now.tzinfo is not None:
            when = when.replace(tzinfo=now.tzinfo)
        if when < cutoff:
            out.append(r)
    return out


def unknown_states(requests: list[Request]) -> list[Request]:
    """Rows whose State is not a word this module knows.

    Reported rather than ignored: a typo in that column must not make a
    request invisible, which is the shape of the id-less queue row that
    hid an urgent task for a day.
    """
    return [r for r in requests if not r.state_is_known]


@dataclass
class Outcome:
    """What a worker concluded about one request."""

    state: str
    detail: str
    bp_ref: str | None = None
    findings: list[dict] = field(default_factory=list)

    @property
    def task_exists(self) -> bool:
        """Did this outcome leave a real task in the database?"""
        return self.state in (SUBMITTED, RECOVERED, WRITEBACK_PENDING)


def with_delivery(outcome: Outcome, delivery) -> Outcome:
    """`outcome`, with the delivery report appended to its detail.

    Extracted from `publish_request_worker.process_one`, where it was an
    inline f-string reading `outcome.reason`. `Outcome` has never had a
    `reason` - it has `detail` - so the expression raised AttributeError,
    and it did so on the ONE path a dry run never reaches: after a LIVE
    submission that produced a delivery report. The task was already in
    `person_board_post` by then, so the request was recorded FAILED and
    the queue row stamped `SYNC_FAILED` while the task existed.

    Measured on 2026-12-04: team23 TMP-23-0004/0005 at 10:02/10:04 and
    team20 TMP-20-0004/0005/0006 at 17:24-17:26, three of them on the
    delivery state `SHEET_REFRESH_PENDING`, whose own text says "This is
    not a failed delivery". The sheet told the lead to retry a sync that
    had not failed, and hid the real reason.

    So it lives here, where a test can reach it: a crash in the sentence
    that EXPLAINS an outcome must never be able to change the outcome.
    """
    if delivery is None:
        return outcome
    return Outcome(
        outcome.state,
        f"{outcome.detail} | {delivery.state}: {delivery.reason}"[:500],
        outcome.bp_ref, outcome.findings)


def outcome_from_sync(result, *, writeback_failed_marker: str) -> Outcome:
    """Translate a `sync_queue_to_board.SyncResult` into a request state.

    The ordering here is the whole safety property: a `bp_ref` is the only
    thing that justifies `SUBMITTED`, and a failed write-back downgrades
    to `WRITEBACK_PENDING` rather than `FAILED`, because the task DOES
    exist and a retry would look for a second one.
    """
    bp = getattr(result, "bp_ref", None)
    reason = (getattr(result, "reason", "") or "")[:500]
    findings = list(getattr(result, "findings", []) or [])

    if not bp:
        # No reference means nothing was created. Whether a human has to
        # act decides FAILED (retry) from REJECTED (do not).
        codes = {f.get("code") for f in findings if isinstance(f, dict)}
        refused = {"PUBLISHER_NOT_AUTHORISED", "MISSING_TEMP_REF",
                   "REQUIRED_FIELDS_MISSING", "HELD_BY_GATE",
                   "WRONG_EMPLOYEE_ROUTING", "DUPLICATE_UNPROVEN"}
        if codes & refused or "would hold it" in reason:
            return Outcome(REJECTED, reason, None, findings)
        return Outcome(FAILED, reason, None, findings)

    if getattr(result, "writeback", None) == writeback_failed_marker:
        return Outcome(
            WRITEBACK_PENDING,
            f"{bp} EXISTS in the database but the queue cell could not be "
            f"written: {reason}. Do NOT retry - the 08:30 reconciliation "
            f"recovers the reference from source_ref.",
            bp, findings)

    if getattr(result, "recovered", False):
        return Outcome(RECOVERED,
                       f"a post already existed for this source_ref; "
                       f"nothing was inserted. {reason}", bp, findings)

    return Outcome(SUBMITTED, reason, bp, findings)


# --- concurrency: two appends, one publication -------------------------------
#
# Request CREATION cannot be mutually excluded with the resources this
# project has. The dashboard runs on Vercel, where:
#
#   * the filesystem does not outlive the request;
#   * the Django cache is LocMemCache, so per-process;
#   * the only PostgreSQL credential opens READ ONLY sessions at the
#     server (`department_eod.source`), so it cannot write a claim row;
#   * no Redis, KV or Blob store is provisioned.
#
# The Google Sheet is therefore the only durable medium the dashboard can
# write, and the Sheets API offers no compare-and-swap: check-then-append
# is two calls, and two concurrent executions both succeed.
#
# So this layer does not pretend to hold a lock. It makes a duplicate
# VISIBLE and at most one row CLAIMABLE, and it leaves the load-bearing
# guard where it already is - `task_delivery.existing_submission` on
# `source_ref` inside `sync_one`, which is a real lookup in
# `person_board_post` before every submission. Two duplicate requests
# cannot become two tasks; the second is RECOVERED, not inserted.


def duplicate_request_ids(requests: list[Request]) -> dict:
    """`{request_id: [Request, ...]}` for every id written more than once.

    A deterministic Request ID (`enrolment` uses sequence 1) means two
    concurrent writers produce the SAME id rather than two different
    ones. That is on purpose: identical ids collide here and are
    reported, where `1` and `2` would look like two legitimate requests
    and be worked twice.
    """
    seen = {}
    for request in requests:
        key = (request.request_id or "").strip()
        if key:
            seen.setdefault(key, []).append(request)
    return {key: rows for key, rows in seen.items() if len(rows) > 1}


def dedupe_claimable(requests: list[Request]) -> list[Request]:
    """`claimable`, with at most one row per Request ID and per Task ID.

    The tie-break is the row's own position, so every worker - and every
    retry of the same worker - chooses the SAME row from the same tab.
    An arbitrary or timestamp-only choice could pick differently on two
    passes and work both rows.

    Ordering from `claimable` is preserved, so a backlog is still
    cleared in the order the leads clicked.
    """
    kept, by_id, by_task = [], set(), set()
    for request in sorted(claimable(requests),
                          key=lambda r: (r.requested_at or "",
                                         r.row_hint or 0)):
        key = (request.request_id or "").strip()
        if key in by_id or request.temp_ref in by_task:
            continue
        by_id.add(key)
        by_task.add(request.temp_ref)
        kept.append(request)
    return kept


def superseded_duplicates(requests: list[Request]) -> list[Request]:
    """The claimable rows `dedupe_claimable` set aside.

    They are returned so a caller can mark them on the tab rather than
    leave them looking unprocessed forever. Nothing here writes.
    """
    chosen = {id(r) for r in dedupe_claimable(requests)}
    return [r for r in claimable(requests) if id(r) not in chosen]
