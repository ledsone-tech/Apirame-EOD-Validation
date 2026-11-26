"""
Live sources for the Team 18 checkpoints: the five My Work Google Sheets and
`staging_ai` in `order_management_copy`.

Why this module exists
----------------------
`run_0900_mywork.py` proved the 09:00 logic against CSV exports a human had
downloaded, and `assignment_facts.load()` read a JSON file somebody had saved
from the database. Neither can run unattended, so no checkpoint could ever be
scheduled. This module supplies the two missing readers, and nothing else:

* `read_mywork_live()`   - the five employee sheets, read through gspread and
  handed to the existing `mywork_sheet.parse_csv` unchanged, so the live path
  and the export path cannot drift apart.
* `LiveDb`               - a READ ONLY session, every statement screened by
  `sources.assert_read_only`.

It also assembles the datasets the checkpoints report on:

* `todays_assignments()` - every task created today for a roster member, from
  **both** assignment paths, classified by what the database and the
  employee's own sheet each say about it.
* `employee_updates()`   - columns A, J and K from the employees' sheets.
* `eod_outcomes()`       - the 15:00 picture over the same unified task set.

Three rules are enforced here rather than described:

* **The source timestamp decides what is "today".** `person_board_post`
  `created_at` is the only record of when a task became someone's (there is no
  `assigned_at`; see `assignment_facts`). A task with no readable creation time
  reports NOT_VERIFIABLE and is never dated from the run clock.
* **A position row is not visibility.** `person_sheet_position` is reported as
  supporting evidence, but `Employee Sheet Visibility` is decided only by
  finding the BP reference on the employee's own sheet. When the feed cannot be
  read the answer is UNKNOWN, never NOT_VISIBLE.
* **A proof link is not checked evidence.** `employee_updates()` reports that a
  link is present and whether it is even addressable; it never reports it as
  verified, because nothing here opens it.

Nothing here writes to a database, and nothing here writes to an employee's
sheet.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime, time
from pathlib import Path
from . import assignment_facts as af
from . import checkpoints
from . import mywork_sheet as mw
from . import sources as src

#: The one configured zone (config/team18_pilot.json), never a
#: second opinion about where this team works.
SL = checkpoints.settings().tz

#: Where the task-database DSN lives. Outside the repository, like every
#: other credential. The value is never printed or logged.
DSN_FILE = Path(os.environ.get(
    "EOD_TEAM18_DSN_FILE",
    Path.home() / ".eod_secrets" / "team18_delivery.json"))

NOT_VERIFIABLE = af.NOT_VERIFIABLE
VERIFIED = af.VERIFIED

# Employee Sheet Visibility
VIS_VISIBLE = "VISIBLE"
VIS_NOT_VISIBLE = "NOT_VISIBLE"
VIS_UNKNOWN = "UNKNOWN_FEED_UNREADABLE"

# PostgreSQL Status
PG_OPEN = "OPEN"
PG_HELD = "QUALITY_HOLD"
PG_CLOSED = "SYSTEM_CLOSED"

# Verification Result (Today's Assignments)
V_DELIVERED = "DELIVERED_AND_VISIBLE"
V_HELD = "HELD_BY_GATE_NOT_DELIVERED"
V_NOT_VISIBLE = "REVIEW_CREATED_NOT_VISIBLE"
V_FEED_DOWN = "NOT_VERIFIABLE_FEED_UNREADABLE"
V_CLOSED = "CLOSED_BEFORE_DELIVERY"

# Evidence state (Employee Task Updates). Nothing here opens a link.
E_NONE = "NO_PROOF_LINK"
E_PRESENT = "LINK_PRESENT_NOT_INSPECTED"
E_NOT_A_LINK = "NOT_A_LINK"

#: Rows whose `priority` makes them something to read, not work to do.
TASK_PRIORITIES = ("TASK", "URGENT")

_URLISH = re.compile(r"^(https?://|/|\\\\)", re.I)


# ---------------------------------------------------------------------------
# The employees' sheets, read live
# ---------------------------------------------------------------------------

def values_to_csv(values: list[list[str]]) -> str:
    """Render a Sheets value range as the CSV the parser already reads."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in values:
        writer.writerow(["" if c is None else str(c) for c in row])
    return buf.getvalue()


def read_mywork_live(client, sources: list[dict]) -> list[mw.MyWorkSheet]:
    """Read every configured My Work sheet. Read-only: values only.

    A sheet that cannot be opened becomes an unusable `MyWorkSheet` carrying
    the reason, never an empty task list that would read as "no work".
    """
    out: list[mw.MyWorkSheet] = []
    for s in sources:
        base = dict(staff_id=s["staff_id"], employee=s["employee"],
                    source_sheet_id=s["sheet_id"])
        try:
            book = client.open_by_key(s["sheet_id"])
            best = None
            for ws in book.worksheets():
                parsed = mw.parse_csv(values_to_csv(ws.get_all_values()),
                                      **base)
                if parsed.read_state == mw.READ_OK:
                    best = parsed
                    break
                best = best or parsed
            out.append(best or mw.MyWorkSheet(
                read_state=mw.READ_EMPTY,
                detail="the spreadsheet holds no worksheet", **base))
        except Exception as exc:                        # noqa: BLE001
            out.append(mw.MyWorkSheet(
                read_state=mw.READ_EMPTY,
                detail=f"the sheet could not be read: "
                       f"{type(exc).__name__}: {str(exc)[:160]}", **base))
    return out


def sheets_by_staff(sheets: list[mw.MyWorkSheet]) -> dict:
    return {s.staff_id: s for s in sheets}


# ---------------------------------------------------------------------------
# The task database, read-only
# ---------------------------------------------------------------------------

def read_dsn(path: Path | None = None) -> str:
    """Read the DSN from its file. The value is returned, never logged."""
    p = Path(path) if path else DSN_FILE
    if not p.is_file():
        raise RuntimeError(
            f"task database DSN file not found: {p}. Set "
            f"EOD_TEAM18_DSN_FILE to its location.")
    payload = json.loads(p.read_text(encoding="utf-8"))
    dsn = payload.get("dsn")
    if not dsn:
        raise RuntimeError(f"no 'dsn' key in {p}")
    return dsn


class LiveDb:
    """A READ ONLY session against the task database.

    Every statement passes `sources.assert_read_only` first, and the session
    itself is opened read-only, so a mutating statement is refused twice.
    """

    def __init__(self, dsn: str | None = None):
        self._dsn = dsn or read_dsn()
        self._conn = None
        self.status = "NOT_CONNECTED"
        self.blocker: str | None = None
        self.queries_run = 0
        self.attempts = 0

    def connect(self, timeout: int = 30, *, attempts: int = 3,
                base: float = 2.0, sleep=None) -> bool:
        """Open the read-only session, trying again where that can help.

        A checkpoint runs unattended against a server over the internet, so
        a refused socket or a timeout is worth a second attempt. A rejected
        password is not: it will be rejected identically in five seconds,
        and the run has a cutoff to meet, so `source_gate.is_transient`
        decides and a permanent failure is reported at once.

        `self.attempts` records how many were made, so the log can show
        that the failure was not a single unlucky packet.
        """
        import time as _time
        from . import source_gate as sg
        snooze = sleep or _time.sleep
        self.attempts = 0
        for i in range(max(1, attempts)):
            self.attempts = i + 1
            try:
                import psycopg2
                self._conn = psycopg2.connect(self._dsn,
                                              connect_timeout=timeout)
                self._conn.set_session(readonly=True, autocommit=True)
                self.status = "CONNECTED"
                self.blocker = None
                return True
            except Exception as exc:                    # noqa: BLE001
                # The message only. A DSN carries a password.
                self.status = "UNAVAILABLE"
                self.blocker = f"{type(exc).__name__}: {str(exc).strip()[:200]}"
                if not sg.is_transient(self.blocker):
                    return False
                if i + 1 < max(1, attempts):
                    snooze(base * (2 ** i))
        return False

    def query(self, sql: str, params=None) -> list[dict]:
        src.assert_read_only(sql)
        if self._conn is None:
            raise RuntimeError("the task database is not connected")
        import psycopg2.extras
        with self._conn.cursor(
                cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            cur.execute(sql, params)
            self.queries_run += 1
            return [dict(r) for r in cur.fetchall()]

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            self.status = "CLOSED"


#: Every post made in the work date's day for a roster member, with the
#: gate's own verdict and the feed's position row beside it.
#: Bind %(staff_ids)s, %(work_date)s and %(tz)s - `query_params` builds all
#: three. The zone is bound, not pasted in, so the day boundary follows
#: `config/team18_pilot.json` instead of a literal in this file.
POSTS_CREATED_SQL = """
WITH b AS (
  SELECT (DATE %(work_date)s)::timestamp AT TIME ZONE %(tz)s
           AS day_start,
         ((DATE %(work_date)s) + 1)::timestamp AT TIME ZONE %(tz)s
           AS day_end
),
g AS (
  SELECT DISTINCT ON (post_id) post_id, verdict, rule, reason, decided_at
    FROM staging_ai.task_gate_log
   WHERE post_id IS NOT NULL
   ORDER BY post_id, decided_at DESC
),
-- ONE row per (staff, item). `person_sheet_position` holds a row per
-- RENDER, up to four for one task, so joining it raw multiplies the post.
-- Measured 2026-11-26: 92 rows came back for 76 distinct posts for one
-- employee, and those 16 duplicates were counted as real tasks.
sp AS (
  SELECT staff_id, item_id,
         min(first_shown_at) AS first_shown_at,
         min(pos)            AS pos
    FROM staging_ai.person_sheet_position
   GROUP BY staff_id, item_id
)
SELECT p.post_id, p.staff_id, p.priority, p.text, p.detail, p.due_on,
       p.created_at, p.created_by, p.owner_bot, p.author_llm, p.source_ref,
       p.closed_at, p.close_note,
       g.verdict AS gate_verdict, g.rule AS gate_rule,
       g.reason AS gate_reason, g.decided_at AS gate_decided_at,
       sp.first_shown_at, sp.pos AS sheet_pos
  FROM staging_ai.person_board_post p
  CROSS JOIN b
  LEFT JOIN g ON g.post_id = p.post_id
  LEFT JOIN sp ON sp.staff_id = p.staff_id
             AND sp.item_id = 'BP-' || p.post_id::text
 WHERE p.staff_id = ANY(%(staff_ids)s)
   AND p.created_at >= b.day_start
   AND p.created_at <  b.day_end
 ORDER BY p.staff_id, p.created_at, p.post_id
"""

#: Every post still open for a roster member, whenever it was made. This is
#: the 15:00 scope: carried-forward work counts.
#: Bind %(staff_ids)s.
#: Every post IN SCOPE on the work date, with its gate verdict and whether
#: it ever reached the employee's sheet.
#:
#: "In scope on a date" means the post **existed by then and had not already
#: been closed before it**. That is not the same question as
#: `POSTS_CREATED_SQL` answers, and the difference is the whole point:
#:
#: * `POSTS_CREATED_SQL` - what ARRIVED on the date. Right for a morning
#:   assignment snapshot and for `Today's Assignments`.
#: * this query - what the employee was CARRYING on the date. Right for an
#:   EOD judgement, which must include work assigned days earlier and still
#:   open, and must not include a post created that day and closed by a gate
#:   before anyone saw it.
#:
#: Using the created-today set for the EOD tab reported one employee as
#: having 65 tasks in scope and 65 "not done" on 2026-11-25 - all 65 being
#: posts a gate held and closed the same instant - while her 9 genuinely
#: open carried-over tasks were absent from the tab altogether.
#:
#: It is deliberately NOT "created in the last N days", which sweeps in
#: hundreds of long-closed posts.
POSTS_IN_SCOPE_SQL = """
WITH b AS (
  SELECT (DATE %(work_date)s)::timestamp AT TIME ZONE %(tz)s
           AS day_start,
         ((DATE %(work_date)s) + 1)::timestamp AT TIME ZONE %(tz)s
           AS day_end
),
g AS (
  SELECT DISTINCT ON (post_id) post_id, verdict, rule, reason, decided_at
    FROM staging_ai.task_gate_log
   WHERE post_id IS NOT NULL
   ORDER BY post_id, decided_at DESC
),
-- ONE row per (staff, item). `person_sheet_position` holds a row per
-- RENDER, up to four for one task, so joining it raw multiplies the post.
-- Measured 2026-11-26: 92 rows came back for 76 distinct posts for one
-- employee, and those 16 duplicates were counted as real tasks.
sp AS (
  SELECT staff_id, item_id,
         min(first_shown_at) AS first_shown_at,
         min(pos)            AS pos
    FROM staging_ai.person_sheet_position
   GROUP BY staff_id, item_id
)
SELECT p.post_id, p.staff_id, p.priority, p.text, p.detail, p.due_on,
       p.created_at, p.created_by, p.owner_bot, p.author_llm, p.source_ref,
       p.closed_at, p.close_note,
       g.verdict AS gate_verdict, g.rule AS gate_rule,
       g.reason AS gate_reason, g.decided_at AS gate_decided_at,
       sp.first_shown_at, sp.pos AS sheet_pos
  FROM staging_ai.person_board_post p
  CROSS JOIN b
  LEFT JOIN g ON g.post_id = p.post_id
  LEFT JOIN sp ON sp.staff_id = p.staff_id
             AND sp.item_id = 'BP-' || p.post_id::text
 WHERE p.staff_id = ANY(%(staff_ids)s)
   AND p.created_at < b.day_end
   AND (p.closed_at IS NULL OR p.closed_at >= b.day_start)
 ORDER BY p.staff_id, p.created_at, p.post_id
"""

POSTS_OPEN_SQL = """
WITH g AS (
  SELECT DISTINCT ON (post_id) post_id, verdict, decided_at
    FROM staging_ai.task_gate_log
   WHERE post_id IS NOT NULL
   ORDER BY post_id, decided_at DESC
)
SELECT p.post_id, p.staff_id, p.priority, p.text, p.due_on,
       p.created_at, p.created_by, p.owner_bot, p.source_ref,
       p.closed_at, p.close_note, g.verdict AS gate_verdict
  FROM staging_ai.person_board_post p
  LEFT JOIN g ON g.post_id = p.post_id
 WHERE p.staff_id = ANY(%(staff_ids)s)
   AND p.closed_at IS NULL
 ORDER BY p.staff_id, p.created_at, p.post_id
"""


def query_params(*, staff_ids: list[int], work_date: str | None = None,
                 cutoff: time | None = None, tz: str | None = None) -> dict:
    """The bound parameters the queries in this module expect.

    One place builds them so a call site cannot forget `tz` and leave a
    query half-configured. `cutoff` is only needed by
    `ASSIGNMENT_COUNTS_SQL` and defaults to the configured assignment
    cutoff; the extra keys are harmless to a query that does not name them
    only because psycopg ignores unused keys in a mapping.
    """
    cfg = checkpoints.settings()
    at = cutoff if cutoff is not None else cfg.assignment_cutoff
    # `tz` is overridable because `settings()` with no team returns TEAM 18's
    # config, and a second team's query would otherwise be windowed in Team
    # 18's zone. Digital Marketing happens to share Asia/Colombo, so this
    # was correct only by coincidence; a caller that knows its own zone
    # should say so rather than rely on that.
    params: dict = {"staff_ids": list(staff_ids),
                    "tz": tz or cfg.timezone_name,
                    "cutoff_time": at.strftime("%H:%M")}
    if work_date is not None:
        params["work_date"] = work_date
    return params


def assignment_facts_live(db: LiveDb, *, work_date: str,
                          staff_ids: list[int],
                          cutoff: time | None = None) -> dict:
    """The verified assignment counts, straight from the database.

    `cutoff` is the checkpoint the `new_before` / `new_after` split is
    measured against and defaults to the configured assignment cutoff. It
    is passed as a bound parameter, never pasted into the statement.
    """
    rows = db.query(af.ASSIGNMENT_COUNTS_SQL,
                    query_params(staff_ids=staff_ids, work_date=work_date,
                                 cutoff=cutoff))
    facts = af.from_rows(rows)
    # A person the query returned no row for genuinely had no post at all;
    # that is a measured zero, not an unknown, so record it as verified.
    for sid in staff_ids:
        facts.setdefault(sid, af.AssignmentFacts(staff_id=sid,
                                                 verification=af.VERIFIED))
    return facts


# ---------------------------------------------------------------------------
# Classification shared by the tabs
# ---------------------------------------------------------------------------

def bp_ref(row: dict) -> str:
    return f"BP-{row['post_id']}"


def pg_status(row: dict) -> str:
    note = (row.get("close_note") or "")
    if note.startswith("QUALITY_HOLD") or note.startswith(
            "HELD_BY_PRIME_GATE"):
        return PG_HELD
    if row.get("closed_at"):
        return PG_CLOSED
    return PG_OPEN


def is_held(row: dict) -> bool:
    return pg_status(row) == PG_HELD


def is_task_row(row: dict) -> bool:
    """A task to do, not a notice to read."""
    return (row.get("priority") or "").upper() in TASK_PRIORITIES


def is_mirror(row: dict) -> bool:
    """A lead's own copy of somebody else's task."""
    return "LEAD_REVIEW_MIRROR" in (row.get("created_by") or "")


def assignment_source(row: dict) -> str:
    """Which system assigned this, kept in the source's own words.

    `owner_bot` is the system of record for provenance; `created_by` is the
    door it came through. Both are reported, because "TEAM18_QUEUE via
    fn_task_submit" and "PH stopped-selling triage" are the difference
    between the two assignment paths.
    """
    bot = (row.get("owner_bot") or "").strip()
    by = (row.get("created_by") or "").strip()
    if bot and by:
        return f"{bot} / {by}"
    return bot or by or "UNKNOWN_SOURCE"


# --- who assigned it -------------------------------------------------------
#
# Verified against the live schema on 2026-11-17. The ONLY columns anywhere
# in staging_ai that could name an actor are
# `person_board_post.created_by` / `.owner_bot` / `.author_llm`, the same two
# on `task_gate_log`, and `person_board_post_data.added_by`. There is no
# `assigned_by`, no publisher staff id, and `person_board_event` records no
# actor at all.
#
# And `created_by` is never a person: across every Team 18 post ever made it
# holds a job or a bot - "PG job CONTENT_DELIVERY v2", "EOD Bot",
# "PH Bot daily portfolio (PH_DAILY_TO_BOARD)" - and for a Central Queue
# submission it holds "TEAM18_QUEUE via fn_task_submit", which is the door,
# not the manager who walked through it.
#
# So a human actor exists in exactly one place: the Publisher cell of the
# Central Task Queue row, reachable from the post by source_ref. That is a
# cell a human typed on a sheet, not a database fact, so it is reported as
# recorded rather than verified, and the attribution kind says which.

ATTRIB_HUMAN = "HUMAN"
ATTRIB_SYSTEM = "SYSTEM"
ATTRIB_NONE = "NOT_VERIFIABLE"

#: `TEAM18-QUEUE-TMP-18-0001` -> `TMP-18-0001`
QUEUE_REF_PREFIX = "TEAM18-QUEUE-"


def queue_task_id(row: dict) -> str | None:
    ref = (row.get("source_ref") or "").strip()
    if ref.startswith(QUEUE_REF_PREFIX):
        return ref[len(QUEUE_REF_PREFIX):] or None
    return None


def assigned_by(row: dict, publishers: dict | None = None) -> tuple[str, str]:
    """(what to show, attribution kind) for one post.

    `publishers` maps a Central Task Queue `Task ID` to the Publisher name
    recorded on that row. It is the only source of a human actor; without it
    a queue task still reports its system attribution rather than guessing.

    The employee who RECEIVES the task is never used: `staff_id` is the
    assignee, and reading it as the assigner would credit people with
    assigning work to themselves.
    """
    task_id = queue_task_id(row)
    if task_id and publishers:
        name = (publishers.get(task_id) or "").strip()
        if name:
            return (f"{name} (publisher recorded on Central Task Queue row "
                    f"{task_id})", ATTRIB_HUMAN)
    by = (row.get("created_by") or "").strip()
    bot = (row.get("owner_bot") or "").strip()
    if by:
        return (f"SYSTEM: {by}" + (f" (via {bot})" if bot and bot not in by
                                   else ""), ATTRIB_SYSTEM)
    if bot:
        return (f"SYSTEM: {bot}", ATTRIB_SYSTEM)
    return (ATTRIB_NONE, ATTRIB_NONE)


def is_central_queue(row: dict) -> bool:
    """Path B: a manager's submission through the Central Task Queue."""
    ref = (row.get("source_ref") or "")
    return ref.startswith("TEAM18-QUEUE-") or (
        (row.get("owner_bot") or "") == "TEAM18_QUEUE")


def path_label(row: dict) -> str:
    return "PATH_B_CENTRAL_QUEUE" if is_central_queue(row) \
        else "PATH_A_EXISTING_SYSTEM"


def visibility(ref: str, sheet) -> str:
    if sheet is None or not sheet.usable:
        return VIS_UNKNOWN
    return VIS_VISIBLE if ref in sheet.by_ref() else VIS_NOT_VISIBLE


def verification_result(row: dict, vis: str) -> str:
    """What can honestly be said about this task's delivery."""
    status = pg_status(row)
    if status == PG_HELD:
        return V_HELD
    if vis == VIS_UNKNOWN:
        return V_FEED_DOWN
    if vis == VIS_VISIBLE:
        return V_DELIVERED
    if status == PG_CLOSED:
        return V_CLOSED
    return V_NOT_VISIBLE


def evidence_state(link: str) -> str:
    """How far the evidence has been taken. Never 'verified' from here."""
    text = (link or "").strip()
    if not text:
        return E_NONE
    return E_PRESENT if _URLISH.match(text) else E_NOT_A_LINK


def iso(value, *, tz=SL) -> str:
    """A timestamp as the source gave it, in Colombo, or NOT_VERIFIABLE."""
    if value is None:
        return NOT_VERIFIABLE
    if isinstance(value, str):
        return value or NOT_VERIFIABLE
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.isoformat(timespec="seconds")
        return value.astimezone(tz).isoformat(timespec="seconds")
    return str(value)


# ---------------------------------------------------------------------------
# Today's Assignments
# ---------------------------------------------------------------------------

TODAYS_HEADERS = [
    "Work Date", "Assigned At", "Actual Collected At", "Employee",
    "Staff ID", "BP Task ID", "Task Title / Description", "Priority",
    "Deadline", "Assignment Source", "Assigned By", "Attribution",
    "Publisher / Created By", "PostgreSQL Status",
    "Employee Sheet Visibility", "Verification Result",
]


def todays_assignments(posts: list[dict], sheets: list, *, work_date: str,
                       collected_at: datetime, roster: dict,
                       publishers: dict | None = None) -> list[dict]:
    """One row per task genuinely created today, from either path.

    Deduplicated on `post_id`, which is the authoritative identity: the same
    task cannot appear twice because it was seen in two places. A row the
    database never dated is reported NOT_VERIFIABLE and excluded from the
    today-count rather than dated from the run clock.
    """
    by_staff = sheets_by_staff(sheets)
    seen: set[int] = set()
    out: list[dict] = []
    for row in posts:
        pid = row.get("post_id")
        if pid in seen:
            continue
        seen.add(pid)
        ref = bp_ref(row)
        sheet = by_staff.get(row.get("staff_id"))
        vis = visibility(ref, sheet)
        title = (row.get("text") or "").strip() or (
            row.get("detail") or "").strip()
        actor, kind = assigned_by(row, publishers)
        out.append({
            "Work Date": work_date,
            "Assigned At": iso(row.get("created_at")),
            "Actual Collected At": collected_at.isoformat(timespec="seconds"),
            "Employee": roster.get(row.get("staff_id"),
                                   f"staff {row.get('staff_id')}"),
            "Staff ID": row.get("staff_id"),
            "BP Task ID": ref,
            "Task Title / Description": title[:400],
            "Priority": (row.get("priority") or "").upper(),
            "Deadline": (row["due_on"].isoformat()
                         if row.get("due_on") else NOT_VERIFIABLE),
            # The system the assignment came FROM - kept separate from who
            # did it, which is the next column. `owner_bot` is the system of
            # record; the job or bot that acted is the actor.
            "Assignment Source": f"{path_label(row)} | "
                                 f"{(row.get('owner_bot') or '').strip() or 'UNKNOWN_SOURCE'}",
            "Assigned By": actor,
            "Attribution": kind,
            "Publisher / Created By": (row.get("created_by") or "").strip()
                                      or NOT_VERIFIABLE,
            "PostgreSQL Status": pg_status(row) + (
                f" ({(row.get('close_note') or '')[:60]})"
                if pg_status(row) != PG_OPEN else ""),
            "Employee Sheet Visibility": vis,
            "Verification Result": verification_result(row, vis),
        })
    return out


# ---------------------------------------------------------------------------
# Employee Task Updates
# ---------------------------------------------------------------------------

UPDATES_HEADERS = [
    "Work Date", "Collected At", "Employee", "Staff ID", "BP Task ID",
    "Task Title / Description", "Status (col A)", "Status Read As",
    "Work Notes (col J)", "Proof Link (col K)", "Evidence State",
    "Update Time", "Source Row", "Feed Health",
]


def employee_updates(sheets: list, *, work_date: str,
                     collected_at: datetime) -> list[dict]:
    """Columns A, J and K per task, read from the employees' own sheets.

    A feed that could not be read contributes one row saying so, so that an
    unreadable sheet is never silently absent from the tab.
    """
    out: list[dict] = []
    for sheet in sorted(sheets, key=lambda s: s.staff_id):
        if not sheet.usable:
            out.append({
                "Work Date": work_date,
                "Collected At": collected_at.isoformat(timespec="seconds"),
                "Employee": sheet.employee,
                "Staff ID": sheet.staff_id,
                "BP Task ID": "",
                "Task Title / Description": "",
                "Status (col A)": "",
                "Status Read As": "SOURCE_UNAVAILABLE",
                "Work Notes (col J)": "",
                "Proof Link (col K)": "",
                "Evidence State": E_NONE,
                "Update Time": NOT_VERIFIABLE,
                "Source Row": "",
                "Feed Health": f"{sheet.read_state}: {sheet.detail[:160]}",
            })
            continue
        for t in sheet.tasks:
            out.append({
                "Work Date": work_date,
                "Collected At": collected_at.isoformat(timespec="seconds"),
                "Employee": t.employee,
                "Staff ID": t.staff_id,
                "BP Task ID": t.bp_ref,
                "Task Title / Description": t.description[:300],
                "Status (col A)": t.employee_update_raw,
                "Status Read As": t.employee_update,
                "Work Notes (col J)": t.note[:300],
                "Proof Link (col K)": t.proof_link,
                "Evidence State": evidence_state(t.proof_link),
                # The sheet has no per-task event time: column B is the feed
                # refresh, one value for the whole sheet.
                "Update Time": "AS_OF_TIME_NOT_VERIFIABLE",
                "Source Row": t.row_number,
                "Feed Health": sheet.read_state,
            })
    return out
