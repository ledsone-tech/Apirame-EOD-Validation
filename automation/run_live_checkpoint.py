"""
Run a Team 18 checkpoint against the live sources, unattended.

    python automation/run_live_checkpoint.py --checkpoint 0900            # dry run
    python automation/run_live_checkpoint.py --checkpoint 0900 --live     # writes
    python automation/run_live_checkpoint.py --checkpoint 1500 --live
    python automation/run_live_checkpoint.py --status                     # what is configured

What it reads
-------------
* the five employees' My Work Google Sheets, live, read-only;
* `staging_ai` in the task database, READ ONLY, for the assignment facts and
  for every task created today or still open - which is where **both**
  assignment paths meet: the existing bots and PH Dashboard (Path A) and the
  Central Task Queue (Path B) both land in `person_board_post`.

What it writes, and only with `--live`
--------------------------------------
Four tabs of the operational workbook, as values:

    09-00 Assignment QA      the fifteen approved columns, one row per person
    Today's Assignments      every task created today, from either path
    Employee Task Updates    columns A, J and K per task
    15-00 EOD Validation     the 15:00 outcome per person (1500 only)

and one append-only row in `Daily Archive Index` per run key.

It never writes to an employee's sheet, never writes to the database, never
submits anything through `fn_task_submit`, and never touches the Central Task
Queue tab - that tab is an input for managers.

Honesty rules enforced in code
------------------------------
* `Snapshot At` is the moment the feeds were actually READ. A run at 10:46
  says 10:46. The logical cutoff is in the tab banner, labelled as the cutoff,
  and a run after the cutoff is additionally banner-marked LATE.
* A tab is never overwritten while it still holds another work date's report:
  that content is first archived to its own dated tab.
* One archive row per run key, so a retry cannot double-report.
* A read-back follows every live write, and the run fails if what came back
  is not what was sent.
* **A source that did not answer has no rows, and no rows is not zero.** If
  the task database cannot be read, the tabs derived from it
  (`DB_DERIVED_TABS`) are not written at all: the last verified reading
  stays on them, their note row says why, the run reports `DB_UNAVAILABLE`
  or `COLLECTION_FAILED` rather than OK, and the run key is not spent, so
  the checkpoint can be taken properly once the source is back. The rule
  lives in `collector.source_gate`. This is the 2026-11-18 15:00 incident:
  a rejected password became `posts_today = []`, which rewrote
  `Today's Assignments` down to its headers and reported five employees as
  having no tasks, with status OK and rc=0.

Exit codes: 0 ok, 1 run failed, 2 setup or usage error, 3 skipped,
4 a required source was unavailable so nothing was published.
"""

from __future__ import annotations

import argparse
import json

import gspread
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "03_Data"

sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import assignment_facts as af          # noqa: E402
from collector import checkpoints                     # noqa: E402
from collector import checks_0900_mywork as chk       # noqa: E402
from collector import checks_1500 as c15              # noqa: E402
from collector import escalation as esc               # noqa: E402
from collector import feed_health as fh               # noqa: E402
from collector import late_arrivals as la             # noqa: E402
from collector import live_team18 as live             # noqa: E402
from collector import mywork_sheet as mw              # noqa: E402
from collector import source_gate as sg               # noqa: E402
from collector import task_queue as tq                # noqa: E402

#: The configured checkpoint times, read from `config/team18_pilot.json`.
#:
#: The TIMES are configuration. The KEYS are not: `ASSIGNMENT_0900` and
#: `EOD_1500` are in the `Daily Archive Index` of every day already
#: published, so they stay exactly as they are whatever the cutoff becomes.
#: A run key identifies a run; it does not describe its clock.
CFG = checkpoints.settings()
SL = CFG.tz
CHECKPOINTS = {
    "0900": ("ASSIGNMENT_0900", CFG.assignment_cutoff),
    "1500": ("EOD_1500", CFG.eod_deadline),
}

TAB_QUEUE = "Central Task Queue"
TAB_QA = "09-00 Assignment QA"
TAB_TODAY = "Today's Assignments"
TAB_UPDATES = "Employee Task Updates"
TAB_EOD = "15-00 EOD Validation"
TAB_ESC = "Escalation History"
TAB_ARCHIVE = "Daily Archive Index"
TAB_LATE = "Late Arrival Reconciliation"

R_BANNER = 1
R_NOTE = 2
R_HEAD = 4
R_DATA = 5

#: The tabs whose rows come out of the task database. If it did not answer,
#: these are not written: not written empty, not written with a warning row
#: in place of the data. The last verified reading stays where it is and the
#: note row says why. `Employee Task Updates` and `09-00 Assignment QA` are
#: deliberately absent - they are read from the employees' own My Work
#: sheets, which were read successfully, and the one figure on the QA tab
#: that does come from the database already reads NOT_VERIFIABLE when it is
#: missing (`assignment_facts.unknown`) instead of 0.
DB_DERIVED_TABS = (TAB_TODAY, TAB_EOD, TAB_LATE)

#: The fifteen approved 09:00 columns, in the approved order. Held here so
#: the tab keeps its shape on a day when a row cannot be produced for
#: somebody; `EmployeeAssignmentResult.as_row` emits exactly these keys.
QA_HEADERS = [
    "Work Date", "Snapshot At", "Employee", "Staff ID",
    "Total Tasks in Scope", "New Assignments Today", "Open Actionable Tasks",
    "Overdue Tasks", "Completed Rows", "Escalated To Them",
    "Highest Priority", "Work on First Task ID", "Updates Verified by 09:00",
    "Feed Health", "Assignment QA Result",
]

LEDGER = DATA / "team18_live_runs.json"
SOURCES = ROOT / "config" / "team18_mywork_sources.json"
DELIVERY = Path.home() / ".eod_secrets" / "team18_delivery.json"

OK = "OK"
FAILED = "FAILED"
SKIPPED_NOT_WORKDAY = "SKIPPED_NOT_WORKDAY"

NOTE = ("NOT VERIFIED. Read from the employees' own My Work sheets and from "
        "staging_ai, read-only. A source failure is never a finding about an "
        "employee. The feed carries no per-task update time, so no update is "
        "counted as made before the cutoff. A proof link is reported as "
        "provided, never as checked. No score, PASS or FAIL is issued.")

EOD_HEADERS = [
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
]

ARCHIVE_HEADERS = ["Run Key", "Work Date", "Checkpoint", "Generated At",
                   "Tasks", "Updates", "People", "Status", "Notes"]

ESC_HEADERS = ["Escalation ID", "Work Date", "Trigger", "Task ID",
               "Employee", "Tier", "Recipient", "Reason", "State",
               "Created At", "Acknowledged At", "Resolved At", "Blocker"]


class RunError(RuntimeError):
    """A run that must not publish. The message is safe to show."""


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def load_sources() -> list[dict]:
    if not SOURCES.is_file():
        raise RunError(f"source registry not found: {SOURCES}")
    return json.loads(SOURCES.read_text(encoding="utf-8"))["sources"]


def operational_sheet_id(explicit: str | None = None) -> str:
    """The workbook id. Never committed: it is read from outside the repo."""
    if explicit:
        return explicit
    if DELIVERY.is_file():
        sid = json.loads(DELIVERY.read_text(encoding="utf-8")).get(
            "spreadsheet_id")
        if sid:
            return sid
    raise RunError(
        f"no operational spreadsheet id. Put 'spreadsheet_id' in {DELIVERY} "
        f"or pass --sheet-id.")


def load_ledger(path: Path = LEDGER) -> dict:
    if not path.exists():
        return {"runs": {}}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {"runs": {}}


def save_ledger(ledger: dict, path: Path = LEDGER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger, indent=2, sort_keys=True),
                    encoding="utf-8")


def run_key(work_date: str, checkpoint: str, team_id: int = 18) -> str:
    """The idempotency key. Nothing about *this* run may enter it."""
    return f"{work_date}:{checkpoint}:T{team_id}"


def is_working_day(iso_date: str) -> bool:
    """Monday-Friday. No approved holiday calendar exists, so none is used."""
    return datetime.fromisoformat(iso_date).weekday() < 5


# ---------------------------------------------------------------------------
# Collection
# ---------------------------------------------------------------------------

def queue_publishers(book) -> dict:
    """`Task ID` -> the Publisher recorded on that Central Task Queue row.

    The only place a human actor exists for a queue submission: the database
    records the door it came through ("TEAM18_QUEUE via fn_task_submit"), not
    the manager. Read-only, and the columns are found by header text.
    """
    try:
        ws = retry(lambda: book.worksheet(TAB_QUEUE))
        values = retry(lambda: ws.get_all_values())
    except Exception:                                   # noqa: BLE001
        return {}
    header_i = None
    for i, row in enumerate(values[:12]):
        if any(str(c).strip() == "Task ID" for c in row):
            header_i = i
            break
    if header_i is None:
        return {}
    headers = [str(c).strip() for c in values[header_i]]
    if "Task ID" not in headers or "Publisher" not in headers:
        return {}
    ti, pi = headers.index("Task ID"), headers.index("Publisher")
    out = {}
    for row in values[header_i + 1:]:
        if len(row) <= max(ti, pi):
            continue
        task_id, publisher = row[ti].strip(), row[pi].strip()
        if task_id and publisher:
            out[task_id] = publisher
    return out


def key_is_spent(already: dict | None, *, force: bool = False,
                 only=None) -> bool:
    """Has this checkpoint already been taken, so that it must not re-run?

    Only a run that SUCCEEDED spends its key. A run that could not read its
    source produced no report, so the checkpoint has not been taken, and the
    retry after recovery must not need `--force` - least of all from a
    scheduled job, which would never pass it. Before this rule, the failed
    15:00 run of 2026-11-18 recorded itself as OK and would have refused the
    recovery run.
    """
    if not already or force or only:
        return False
    return already.get("status") == OK


def collect(*, work_date: str, cutoff: datetime, read_at: datetime,
            client, sources: list[dict], db: live.LiveDb | None,
            cfg, publishers: dict | None = None) -> dict:
    """Read every source once and build every dataset from that one read."""
    sheets = live.read_mywork_live(client, sources)
    staff_ids = [s["staff_id"] for s in sources]
    roster = {s["staff_id"]: s["employee"] for s in sources}

    facts: dict = {}
    posts_today: list[dict] = []
    posts_open: list[dict] = []
    db_state = "NOT_CONSULTED"
    db_detail = ("the task database was not consulted, so assignment counts "
                 "cannot be verified")
    query_error: str | None = None
    if db is not None and db.status == "CONNECTED":
        try:
            facts = live.assignment_facts_live(db, work_date=work_date,
                                               staff_ids=staff_ids)
            posts_today = db.query(
                live.POSTS_CREATED_SQL,
                live.query_params(work_date=work_date, staff_ids=staff_ids))
            posts_open = db.query(
                live.POSTS_OPEN_SQL,
                live.query_params(staff_ids=staff_ids))
            db_state = "CONNECTED"
            db_detail = (f"{len(posts_today)} posts made on {work_date}, "
                         f"{len(posts_open)} still open")
        except Exception as exc:                        # noqa: BLE001
            # A session that opened and then failed mid-read leaves a
            # PARTIAL row set, which is more dangerous than none at all
            # because it looks complete. Discard it and say so.
            query_error = f"{type(exc).__name__}: {str(exc).strip()[:200]}"
            facts, posts_today, posts_open = {}, [], []
            db_state = db.status
            db_detail = query_error
    elif db is not None:
        db_state = db.status
        db_detail = db.blocker or db_state

    # The one judgement: did the task database answer? Everything derived
    # from it is withheld when it did not, because an empty row list from
    # an unread source is not a count of zero.
    task_source = sg.task_source_state(
        db.status if db is not None else None,
        (db.blocker if db is not None else None) or db_detail,
        query_error=query_error)

    snap = chk.run(sheets, work_date=work_date, snapshot_at=cutoff,
                   assignment_facts=facts, read_at=read_at)

    return {
        "sheets": sheets,
        "roster": roster,
        "staff_ids": staff_ids,
        "facts": facts,
        "posts_today": posts_today,
        "posts_open": posts_open,
        "db_state": db_state,
        "db_detail": db_detail,
        "snapshot": snap,
        "qa_rows": snap.rows(),
        "publishers": dict(publishers or {}),
        "task_source": task_source,
        # Both of these are derived from `posts_today`. When the database
        # did not answer they are not computed at all, rather than computed
        # from an empty list: a row set nobody read has no derivatives, and
        # a `[]` sitting in this dict is one `len()` away from being
        # printed as a fact.
        "today_rows": live.todays_assignments(
            posts_today, sheets, work_date=work_date,
            collected_at=read_at, roster=roster,
            publishers=publishers) if task_source.usable else [],
        "update_rows": live.employee_updates(
            sheets, work_date=work_date, collected_at=read_at),
        # Tasks created AFTER the 09:00 reading. Always computed against
        # the 09:00 cutoff, whichever checkpoint is running, because the
        # question is "what did the 09:00 tab not have", and the answer
        # must not change depending on when it is asked.
        "late_rows": la.late_rows(
            posts_today, sheets, work_date=work_date,
            cutoff=datetime.combine(
                datetime.fromisoformat(work_date).date(),
                CHECKPOINTS["0900"][1], tzinfo=SL),
            detected_at=read_at, roster=roster)
        if task_source.usable else [],
    }


def feed_health_map(sheets: list, *, observed_at: datetime,
                    cfg) -> dict:
    """Translate each sheet's read state into the feed verdict the 15:00
    check already understands. A LOADING feed is unavailable."""
    out = {}
    for s in sheets:
        if s.read_state == mw.READ_OK:
            state, detail = fh.OK, s.detail
        else:
            state = fh.SOURCE_UNAVAILABLE
            detail = f"{s.read_state}: {s.detail}"
        out[s.staff_id] = fh.FeedHealth(
            staff_id=s.staff_id, state=state, detail=detail,
            observed_at=observed_at.isoformat(timespec="seconds"))
    return out


def eod_tasks(collected: dict, *, cutoff: datetime) -> dict:
    """The unified 15:00 task set: every open post, from either path, with
    the employee's own update attached by BP reference.

    Deduplicated on `post_id` - the authoritative identity - so a task that
    appears both in the database and on the sheet is one task.
    """
    by_staff: dict[int, list[dict]] = {}
    sheets = live.sheets_by_staff(collected["sheets"])
    for row in collected["posts_open"]:
        if live.is_mirror(row) or not live.is_task_row(row):
            continue
        staff_id = row["staff_id"]
        ref = live.bp_ref(row)
        sheet = sheets.get(staff_id)
        task = sheet.by_ref().get(ref) if (sheet and sheet.usable) else None
        status = tq.ASSIGNED
        evidence_url = ""
        if task is not None:
            evidence_url = task.proof_link
            # These must be `task_queue` statuses, not `checks_1500`
            # categories: `classify_task` compares `current_status` against
            # tq.*. The two sets happen to share their strings today, so
            # using the wrong one works by coincidence - and a rename of
            # either would silently turn a DONE claim into NO_UPDATE.
            #
            # An employee's "OK"/"validated" is A_VALIDATED, and it maps to
            # DONE_CLAIMED, never VERIFIED_COMPLETED: the person doing the
            # work cannot verify it.
            status = {
                mw.A_DONE: tq.DONE_CLAIMED,
                mw.A_PARTIAL: tq.PARTIAL,
                mw.A_STARTED: tq.IN_PROGRESS,
                mw.A_BLOCKED: tq.BLOCKED,
                mw.A_VALIDATED: tq.DONE_CLAIMED,
                # A_CHALLENGE and A_UNREADABLE deliberately fall through to
                # ASSIGNED, which classifies as NO_UPDATE: neither is a
                # report of progress.
            }.get(task.employee_update, tq.ASSIGNED)
        by_staff.setdefault(staff_id, []).append({
            "external_bp_ref": ref,
            "assignee_staff_id": staff_id,
            "current_status": status,
            # The feed's own colour band, mapped to a P-code for ordering
            # only. It is NOT the unapproved P0-P3 taxonomy, which is why
            # the column that reports it says "feed band".
            "priority_code": (task.priority_code if task else None),
            "evidence_url": evidence_url,
            "on_employee_sheet": task is not None,
            # No per-task event time exists in either source, so none is
            # supplied: `last_update_at` stays None and nothing is judged
            # late from an invented timestamp.
            "last_update_at": None,
            "overdue": bool(task.overdue) if task else False,
            "source_path": live.path_label(row),
        })
    return by_staff


def eod_rows(report, *, work_date: str, cutoff: datetime,
             collected_at: datetime, tasks_by_staff: dict,
             roster: dict) -> list[dict]:
    out = []
    for r in report.results:
        base = r.as_row()
        mine = tasks_by_staff.get(r.staff_id, [])
        overdue = sum(1 for t in mine if t.get("overdue"))
        on_sheet = sum(1 for t in mine if t.get("on_employee_sheet"))
        off_sheet = len(mine) - on_sheet

        # `decide_person` returns NO_UPDATE_FOUND for two different states:
        # "every task in scope is unupdated" and "there was no task at all".
        # Only the reason text tells them apart, and a reader scanning the
        # Decision column would read a person with no work as a person who
        # did not report. The Apps Script already separates them
        # (team18_1500_eod.gs: 'NO TASK IN SCOPE'), so the tab does too.
        # The engine's own contract is left alone: tests pin D_NO_UPDATE for
        # the empty case, and the distinction belongs to the report.
        decision = base["Decision"]
        if decision == c15.D_NO_UPDATE and r.tasks_in_scope == 0:
            decision = "NO_TASK_IN_SCOPE"

        reason = base["Reason"]
        if off_sheet:
            # A task that never reached the employee's sheet cannot carry
            # their update, so counting it as a missing update would be a
            # finding about the person for a delivery failure. The count is
            # stated here as well as in its own column; see
            # 11_Closure/BLOCKERS.md for the open decision on giving these
            # tasks their own category.
            reason = (f"{reason} {off_sheet} of these "
                      f"{'tasks were' if off_sheet != 1 else 'task was'} not "
                      f"on their My Work sheet, so no update could be "
                      f"expected for "
                      f"{'them' if off_sheet != 1 else 'it'}: that is a "
                      f"delivery gap, not a finding about the employee.")

        out.append({
            "Work Date": work_date,
            "Cutoff At": cutoff.isoformat(timespec="seconds"),
            "Collected At": collected_at.isoformat(timespec="seconds"),
            "Employee": base["Employee"],
            "Staff ID": r.staff_id,
            "Tasks in scope": base["Tasks in scope"],
            "On Employee Sheet": on_sheet,
            "Not On Sheet": off_sheet,
            "Overdue": overdue,
            "Claimed done": base["Claimed done"],
            "Evidence provided": base["Evidence provided"],
            "Evidence checked": base["Evidence checked"],
            "Verified completed": base["Verified completed"],
            "Partial": base["Partial"],
            "Blocked": base["Blocked"],
            "Not done": base["Not done"],
            "No update": base["No update"],
            "Source unavailable": base["Source unavailable"],
            "System closed": base["System closed"],
            "Unresolved high-priority (feed band)": base["Unresolved P0/P1"],
            "Feed": base["Feed"],
            "Decision": decision,
            "Reason": reason,
        })
    return out


# ---------------------------------------------------------------------------
# Writing (only with --live), with a read-back
# ---------------------------------------------------------------------------

def retry(call, *, attempts: int = 5, base: float = 2.0):
    """Run a Sheets call, backing off when the API says to slow down.

    One checkpoint makes a few dozen reads and writes, and the Sheets quota
    is per minute, so an unattended job will meet 429 sooner or later. A
    quota answer is not a failure of the run; being unable to tell the two
    apart is, which is why only 429 and 5xx are retried.
    """
    import time as _time
    last = None
    for i in range(attempts):
        try:
            return call()
        except gspread.exceptions.APIError as exc:
            code = getattr(exc.response, "status_code", None)
            if code not in (429, 500, 502, 503, 504):
                raise
            last = exc
            _time.sleep(base * (2 ** i))
    raise last


class SheetWriter:
    """Writes value blocks into the operational workbook, and reads back."""

    def __init__(self, book, *, dry_run: bool):
        self.book = book
        self.dry_run = dry_run
        self.written: list[str] = []
        self.preserved: list[str] = []
        self.read_back: dict[str, bool] = {}

    def tab(self, title: str, *, cols: int, rows: int = 400):
        """The worksheet, created only when it genuinely does not exist.

        Catching every exception here was a defect: a rate-limit or network
        error read as "the tab is missing", and the run then tried to create
        a tab that was already there and died on a confusing 400. Only
        `WorksheetNotFound` means missing; anything else must surface.
        """
        try:
            return retry(lambda: self.book.worksheet(title))
        except gspread.exceptions.WorksheetNotFound:
            if self.dry_run:
                return None
            return retry(lambda: self.book.add_worksheet(
                title=title, rows=rows, cols=max(cols, 20)))

    def archive_if_other_date(self, title: str, work_date: str) -> str | None:
        """Keep history: a report for another date is kept before a rewrite.

        The existing block is copied to `Archive <tab> <its date>`. If that
        archive already exists it is left exactly as it is, because history
        is never overwritten.
        """
        try:
            ws = retry(lambda: self.book.worksheet(title))
        except gspread.exceptions.WorksheetNotFound:
            return None
        values = ws.get_all_values()
        if len(values) < R_DATA:
            return None
        first = values[R_DATA - 1]
        existing_date = (first[0] or "").strip() if first else ""
        if not existing_date or existing_date == work_date:
            return None
        name = f"Archive {title} {existing_date}"[:99]
        if self.dry_run:
            return name
        try:
            retry(lambda: self.book.worksheet(name))
            return name                                 # already archived
        except gspread.exceptions.WorksheetNotFound:
            pass
        dest = self.book.add_worksheet(
            title=name, rows=max(len(values) + 5, 20),
            cols=max(max(len(r) for r in values), 10))
        dest.update(values, "A1", value_input_option="RAW")
        return name

    def write_block(self, title: str, headers: list[str], rows: list[dict],
                    *, banner: str) -> bool:
        cols = len(headers)
        ws = self.tab(title, cols=cols)
        body = [[("" if r.get(h) is None else r.get(h, "")) for h in headers]
                for r in rows]
        payload = [[banner] + [""] * (cols - 1),
                   [NOTE] + [""] * (cols - 1),
                   [""] * cols,
                   list(headers)] + body
        self.written.append(title)
        if self.dry_run or ws is None:
            return True
        # Clear the WHOLE grid, not just the new block's width. A previous
        # layout with more columns would otherwise leave its right-hand
        # columns behind, and the tab would read as if it still had them.
        before = ws.get_all_values()
        old_cols = max([len(r) for r in before] or [0])
        old_rows = len(before)
        wide = max(cols + 1, old_cols, ws.col_count or 0)
        deep = max(len(payload) + 1, old_rows, 400)
        ws.batch_clear([f"A1:{_a1(wide)}{deep}"])
        ws.update(payload, "A1", value_input_option="RAW")
        # Read back one column and one row BEYOND the block, so anything
        # left over from an older layout fails the check instead of hiding.
        got = ws.get_values(
            f"A{R_HEAD}:{_a1(cols + 1)}{R_HEAD + len(body) + 1}")
        want = ([list(headers) + [""]]
                + [[str(c) for c in r] + [""] for r in body]
                + [[""] * (cols + 1)])
        norm = [[str(c) for c in row] + [""] * (cols + 1 - len(row))
                for row in got]
        norm += [[""] * (cols + 1)] * (len(want) - len(norm))
        ok = norm == [[str(c) for c in row] for row in want]
        self.read_back[title] = ok
        return ok

    def preserve(self, title: str, *, notice: str,
                 headers: list[str] | None = None) -> bool:
        """Leave a tab's rows exactly as they are, and say why.

        This is the write path for a checkpoint whose source did not answer.
        It touches one cell - the note row - and clears nothing, so the last
        verified reading survives, including a reading taken earlier the
        same day, which `archive_if_other_date` would not have kept a copy
        of. Row 1 is left alone on purpose: it carries the cutoff and the
        read time of the rows that are still there, which is the provenance
        a reader needs in order to trust them.

        A tab that does not exist yet has nothing to preserve, so it is
        created with its headers and the notice, and no body: there is no
        data to lose and an absent tab would be its own puzzle.
        """
        self.preserved.append(title)
        if self.dry_run:
            return True
        try:
            ws = retry(lambda: self.book.worksheet(title))
        except gspread.exceptions.WorksheetNotFound:
            if headers is None:
                return True
            cols = len(headers)
            ws = retry(lambda: self.book.add_worksheet(
                title=title, rows=40, cols=max(cols, 20)))
            payload = [[notice] + [""] * (cols - 1),
                       [NOTE] + [""] * (cols - 1),
                       [""] * cols,
                       list(headers)]
            retry(lambda: ws.update(payload, "A1", value_input_option="RAW"))
            return True
        retry(lambda: ws.update([[notice]], f"A{R_NOTE}",
                                value_input_option="RAW"))
        got = retry(lambda: ws.get_values(f"A{R_NOTE}:A{R_NOTE}"))
        ok = bool(got) and (got[0][0] if got[0] else "") == notice
        self.read_back[title] = ok
        return ok

    def existing_escalation_keys(self) -> set[str]:
        """The escalation ids already on the tab.

        The tab is the duplicate guard, not just the local ledger: whatever
        machine raised an escalation, its id is here, so the same cause can
        never be raised twice for the same work date.
        """
        try:
            ws = retry(lambda: self.book.worksheet(TAB_ESC))
        except gspread.exceptions.WorksheetNotFound:
            return set()
        out = set()
        for line in ws.get_all_values()[R_DATA - 1:]:
            if line and line[0].strip() and line[0].strip() != \
                    "(tier reference)":
                out.add(line[0].strip())
        return out

    def append_escalations(self, rows: list[list]) -> bool:
        """Append new escalation rows. Nothing already there is touched."""
        if not rows:
            return True
        ws = self.tab(TAB_ESC, cols=len(ESC_HEADERS))
        if self.dry_run or ws is None:
            return True
        before = ws.get_all_values()
        ws.append_rows([[str(c) for c in r] for r in rows],
                       value_input_option="RAW",
                       table_range=f"A{max(len(before), R_HEAD)}")
        after = ws.get_all_values()
        ids = {line[0].strip() for line in after[R_DATA - 1:] if line}
        ok = all(str(r[0]) in ids for r in rows)
        self.read_back[TAB_ESC] = ok
        return ok

    def existing_late_arrival_ids(self) -> set[str]:
        """The Arrival IDs already on the reconciliation tab.

        The tab is the duplicate guard, exactly as it is for escalations:
        whatever machine ran the reconciliation, its ids are here, so the
        same late task cannot be logged twice for the same work date.
        """
        try:
            ws = retry(lambda: self.book.worksheet(TAB_LATE))
        except gspread.exceptions.WorksheetNotFound:
            return set()
        return {line[0].strip()
                for line in ws.get_all_values()[R_DATA - 1:]
                if line and line[0].strip()}

    def append_late_arrivals(self, rows: list[dict]) -> bool:
        """Append late-arrival rows. Nothing already there is touched.

        Append, never `write_block`: this tab is a log of what arrived after
        a reading was taken, and rewriting it would destroy the very history
        it exists to keep. The 09:00 tab is not touched by this method at
        all - that is the point of having a second tab.
        """
        headers = la.LATE_HEADERS
        ws = self.tab(TAB_LATE, cols=len(headers))
        body = [[("" if r.get(h) is None else str(r.get(h, "")))
                 for h in headers] for r in rows]
        self.written.append(TAB_LATE)
        if self.dry_run or ws is None:
            return True

        before = ws.get_all_values()
        fresh = len(before) < R_HEAD or not any(
            (before[R_HEAD - 1][i] if i < len(before[R_HEAD - 1]) else "")
            for i in range(len(headers))) if before else True
        if fresh:
            banner = (f"Yarl PH - Team 18 | {TAB_LATE} | append-only. Tasks "
                      f"created AFTER a checkpoint's reading. The 09:00 tab "
                      f"is never rewritten from here.")
            ws.update([[banner] + [""] * (len(headers) - 1),
                       [NOTE] + [""] * (len(headers) - 1),
                       [""] * len(headers),
                       list(headers)], "A1", value_input_option="RAW")
            before = ws.get_all_values()

        if not body:
            self.read_back[TAB_LATE] = True
            return True

        ws.append_rows(body, value_input_option="RAW",
                       table_range=f"A{max(len(before), R_HEAD)}")
        after = ws.get_all_values()
        ids = {line[0].strip() for line in after[R_DATA - 1:] if line}
        ok = all(str(r[0]) in ids for r in body)
        self.read_back[TAB_LATE] = ok
        return ok

    def append_archive(self, row: list) -> bool:
        ws = self.tab(TAB_ARCHIVE, cols=len(ARCHIVE_HEADERS))
        if self.dry_run or ws is None:
            return True
        existing = ws.get_all_values()
        # One row per run key, ever. A re-run of the same key updates that
        # row in place so the index shows the latest execution of it, and
        # a retry can never add a second report row.
        for n, line in enumerate(existing[R_DATA - 1:], start=R_DATA):
            if line and line[0].strip() == str(row[0]).strip():
                ws.update([[str(c) for c in row]],
                          f"A{n}:{_a1(len(row))}{n}",
                          value_input_option="RAW")
                back = ws.get_values(f"A{n}:{_a1(len(row))}{n}")
                ok = bool(back) and back[0][3] == str(row[3])
                self.read_back[TAB_ARCHIVE] = ok
                return ok
        ws.append_row([str(c) for c in row], value_input_option="RAW",
                      table_range=f"A{max(len(existing), R_HEAD)}")
        back = ws.get_all_values()
        ok = any(line and line[0].strip() == str(row[0]).strip()
                 for line in back[R_DATA - 1:])
        self.read_back[TAB_ARCHIVE] = ok
        return ok


def _a1(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


# ---------------------------------------------------------------------------
# The run
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", choices=sorted(CHECKPOINTS))
    ap.add_argument("--live", action="store_true",
                    help="write the tabs. Without it, nothing is written.")
    ap.add_argument("--date", help="work date YYYY-MM-DD (Asia/Colombo)")
    ap.add_argument("--sheet-id", default=None)
    ap.add_argument("--json", type=Path, help="write the result as JSON")
    ap.add_argument("--status", action="store_true",
                    help="report what is configured and exit")
    ap.add_argument("--force", action="store_true",
                    help="re-run a key that already ran (the tab is "
                         "rewritten; the archive row is not duplicated)")
    ap.add_argument("--allow-weekend", action="store_true")
    ap.add_argument("--only", nargs="*", default=None, metavar="TAB",
                    help="write ONLY these tabs. A partial run: it records "
                         "no run key, appends no archive row and raises no "
                         "escalation, so it cannot be mistaken for a "
                         "checkpoint and cannot spend the real one's key.")
    ap.add_argument("--no-style", action="store_true",
                    help="skip reapplying the sheet formatting after the "
                         "write")
    ap.add_argument("--allow-early", action="store_true",
                    help="write a checkpoint's report before its cutoff. "
                         "The banner still says how early it was read.")
    args = ap.parse_args(argv)

    now = datetime.now(SL)
    work_date = args.date or now.date().isoformat()

    if args.status:
        return _status(args, now)
    if not args.checkpoint:
        ap.error("--checkpoint is required (or use --status)")

    label, cutoff_time = CHECKPOINTS[args.checkpoint]
    cutoff = datetime.combine(datetime.fromisoformat(work_date).date(),
                              cutoff_time, tzinfo=SL)
    key = run_key(work_date, label)

    if not is_working_day(work_date) and not args.allow_weekend:
        print(f"{SKIPPED_NOT_WORKDAY}: {work_date} is not a working day")
        return 3

    try:
        sources = load_sources()
        sheet_id = operational_sheet_id(args.sheet_id)
    except RunError as exc:
        print(f"SETUP: {exc}")
        return 2

    # A checkpoint's report is a reading AT its cutoff or later. Writing one
    # before the cutoff would publish a projection under the cutoff's name,
    # and - worse - the run key would then be spent, so the real run at the
    # cutoff would skip and leave the projection standing. Dry runs are
    # free: they write nothing.
    if args.live and now < cutoff and not args.only:
        early = int(round((cutoff - now).total_seconds() / 60.0))
        print(f"REFUSED: it is {now.strftime('%H:%M')}, which is {early} min "
              f"BEFORE the {cutoff_time.strftime('%H:%M')} cutoff. A "
              f"{cutoff_time.strftime('%H:%M')} report written now would be "
              f"a projection, not a reading, and it would spend the run key "
              f"so the real run would skip. Nothing was written. Use a dry "
              f"run to see the figures now, or --allow-early if you have "
              f"decided otherwise.")
        if not args.allow_early:
            return 3

    ledger = load_ledger()
    already = ledger["runs"].get(key)
    if key_is_spent(already, force=args.force, only=args.only):
        print(f"{key} already ran at {already.get('executed_at')} "
              f"({already.get('status')}). Use --force to re-run.")
        return 0
    if already and already.get("status") != OK and not args.force:
        print(f"{key} was attempted at {already.get('executed_at')} and "
              f"ended {already.get('status')}, so the checkpoint was not "
              f"taken. Running it again.")

    import google_credentials as gc
    try:
        client = gc.authorize()
    except Exception as exc:                            # noqa: BLE001
        print(f"SETUP: Google authorisation failed: "
              f"{type(exc).__name__}: {str(exc)[:200]}")
        return 2

    db = live.LiveDb()
    db.connect()

    cfg = tq.load_pilot_config()
    book = client.open_by_key(sheet_id)
    publishers = queue_publishers(book)
    collected = collect(work_date=work_date, cutoff=cutoff, read_at=now,
                        client=client, sources=sources, db=db, cfg=cfg,
                        publishers=publishers)

    late = now > cutoff
    stamp = now.isoformat(timespec="seconds")
    # The scheduled cutoff and the actual execution time are recorded
    # separately, with the gap between them stated, because a time-driven
    # trigger fires inside a window and never on the minute.
    delta_min = int(round((now - cutoff).total_seconds() / 60.0))
    if late:
        gap = (f" | LATE VERIFICATION: read {delta_min} min AFTER the "
               f"{cutoff_time.strftime('%H:%M')} cutoff, so it is a reading "
               f"at {now.strftime('%H:%M')}, not a "
               f"{cutoff_time.strftime('%H:%M')} observation")
    else:
        gap = (f" | read {abs(delta_min)} min before the "
               f"{cutoff_time.strftime('%H:%M')} cutoff")
    banner_tail = (f"cutoff {cutoff.isoformat(timespec='seconds')} | "
                   f"read {stamp}{gap}")

    writer = SheetWriter(book, dry_run=not args.live)
    only = set(args.only) if args.only else None

    def wanted(tab: str) -> bool:
        return only is None or tab in only

    results: dict[str, bool] = {}
    snap = collected["snapshot"]
    task_source = collected["task_source"]

    def may_write(tab: str) -> bool:
        """Both gates, in one place: did the caller ask for this tab, and is
        there a source behind it? The second question is the one that was
        never asked on 2026-11-18."""
        return wanted(tab) and sg.may_write(tab, task_source,
                                            db_derived=DB_DERIVED_TABS)

    def hold(tab: str, headers: list[str] | None = None) -> None:
        """Record that a tab was deliberately left alone, and say so on it."""
        results[tab] = writer.preserve(
            tab, headers=headers,
            notice=task_source.notice(tab=tab, label=label, stamp=stamp))

    if args.checkpoint == "0900" and wanted(TAB_QA):
        writer.archive_if_other_date(TAB_QA, work_date)
        results[TAB_QA] = writer.write_block(
            TAB_QA, list(QA_HEADERS), collected["qa_rows"],
            banner=f"Yarl PH - Team 18 | {TAB_QA} | work date {work_date} | "
                   f"{banner_tail}")

    # Today's Assignments comes from the task database. If the database did
    # not answer, the tab is held: the rows already on it are the last
    # verified reading of what this team was given, and they are not
    # replaced by the absence of an answer. This is the exact write that
    # destroyed the 09:00 reading on 2026-11-18.
    if may_write(TAB_TODAY):
        writer.archive_if_other_date(TAB_TODAY, work_date)
        results[TAB_TODAY] = writer.write_block(
        TAB_TODAY, live.TODAYS_HEADERS, collected["today_rows"],
        banner=f"Yarl PH - Team 18 | {TAB_TODAY} | work date {work_date} | "
               f"{banner_tail} | both assignment paths, deduplicated on "
               f"post_id")
    elif wanted(TAB_TODAY):
        hold(TAB_TODAY, live.TODAYS_HEADERS)

    if wanted(TAB_UPDATES):
        writer.archive_if_other_date(TAB_UPDATES, work_date)
        results[TAB_UPDATES] = writer.write_block(
        TAB_UPDATES, live.UPDATES_HEADERS, collected["update_rows"],
        banner=f"Yarl PH - Team 18 | {TAB_UPDATES} | work date {work_date} | "
               f"{banner_tail} | columns A, J and K as the employee left "
               f"them")

    # Late arrivals. Appended, never written as a block, and the 09:00 tab
    # above is left exactly as the 09:00 reading wrote it: a task created
    # at 09:27 was not missed by the 09:00 report, it did not exist yet.
    # The tab's own Arrival IDs are the duplicate guard, so this is safe to
    # run on both checkpoints and on a partial run.
    late_new: list[dict] = []
    late_all: list[dict] = list(collected["late_rows"])
    if wanted(TAB_LATE) and not may_write(TAB_LATE):
        # Appending nothing would be indistinguishable from "nothing
        # arrived late today", which is the same mistake in a quieter form.
        hold(TAB_LATE)
    elif may_write(TAB_LATE):
        pending = list(collected["late_rows"])
        # The 15:00 run is the last of the day, so a task created at 16:00
        # falls outside every run of its own work date. The 09:00 run
        # therefore sweeps up the previous working day as well - otherwise
        # an evening arrival is never reported at all, which is the exact
        # class of silence this tab exists to end.
        if args.checkpoint == "0900" and collected["db_state"] == "CONNECTED":
            prev = la.previous_workday(work_date)
            try:
                prev_posts = db.query(
                    live.POSTS_CREATED_SQL,
                    live.query_params(work_date=prev,
                                      staff_ids=collected["staff_ids"]))
                pending += la.late_rows(
                    prev_posts, collected["sheets"], work_date=prev,
                    cutoff=datetime.combine(
                        datetime.fromisoformat(prev).date(),
                        CHECKPOINTS["0900"][1], tzinfo=SL),
                    detected_at=now, roster=collected["roster"])
            except Exception as exc:                # noqa: BLE001
                print(f"  previous-day sweep skipped: "
                      f"{type(exc).__name__}: {str(exc)[:120]}")
        late_all = pending
        late_new = la.new_rows(pending,
                               writer.existing_late_arrival_ids())
        results[TAB_LATE] = writer.append_late_arrivals(late_new)

    eod_report = None
    eod_out: list[dict] = []
    if (args.checkpoint == "1500" and wanted(TAB_EOD)
            and not may_write(TAB_EOD)):
        # Without the open-task set, every person would reconcile to zero
        # tasks and read NO_UPDATE_FOUND - a finding about five employees
        # manufactured out of a failed login. No report is built, so no
        # escalation can be raised from one either.
        hold(TAB_EOD, EOD_HEADERS)
    elif args.checkpoint == "1500" and may_write(TAB_EOD):
        tasks = eod_tasks(collected, cutoff=cutoff)
        health = feed_health_map(collected["sheets"], observed_at=now,
                                 cfg=cfg)
        eod_report = c15.reconcile(tasks, cfg, work_date=work_date,
                                   cutoff=cutoff, health=health)
        eod_out = eod_rows(eod_report, work_date=work_date, cutoff=cutoff,
                           collected_at=now, tasks_by_staff=tasks,
                           roster=collected["roster"])
        writer.archive_if_other_date(TAB_EOD, work_date)
        results[TAB_EOD] = writer.write_block(
            TAB_EOD, EOD_HEADERS, eod_out,
            banner=f"Yarl PH - Team 18 | {TAB_EOD} | work date {work_date} | "
                   f"{banner_tail} | both assignment paths, reconciled on "
                   f"the BP id")

    # --- escalation (Phase 7) --------------------------------------------
    # The existing engine, the existing tiers, and the existing suppression:
    # nothing is transmitted, because no recipient, channel or SLA is
    # approved. The tab's own ids seed the engine, so a repeat run of the
    # same cause on the same work date raises nothing.
    raised = []
    esc_summary = {"raised": 0, "skipped": "partial run (--only)"}
    seen = set()
    if not only:
        seen = writer.existing_escalation_keys()
    engine = esc.EscalationEngine(cfg, work_date=work_date, now=now,
                                  existing_keys=seen)
    if only:
        pass
    elif args.checkpoint == "0900":
        raised = esc.route_mywork_snapshot(snap, engine)
    else:
        raised = esc.route_eod_report(eod_report, engine) \
            if eod_report is not None else []
    esc_rows = [[
        r.dedupe_key, r.work_date, r.trigger_code, r.task_ref or "",
        cfg.name(r.subject_staff_id) if r.subject_staff_id else "",
        r.tier, r.recipient_label, r.reason, r.state,
        r.created_at or stamp, r.acknowledged_at or "",
        r.resolved_at or "", r.blocker or "",
    ] for r in raised]
    if not only:
        results[TAB_ESC] = writer.append_escalations(esc_rows)
        esc_summary = engine.summary()

    # --- formatting ------------------------------------------------------
    # Reapply the styling to the shape that was just written. Without this,
    # a layout change - the 15:00 tab going from 13 columns to 23 - would
    # leave the new columns at a default width with no header styling, and
    # the sheet would decay a little every day. Formatting never decides
    # anything, so a failure here is reported and does not fail the run.
    styled: str | None = None
    if args.live and not args.no_style:
        try:
            import style_team18_workbook as style
            # The two append-only tabs are included as well: they grow by
            # rows rather than being rewritten, so their banding, borders
            # and filter range would otherwise stop at yesterday's last
            # row and the new rows would sit outside the table.
            touched = list(dict.fromkeys(
                writer.written + [TAB_ESC, TAB_ARCHIVE]))
            out = style.style_workbook(book, tabs=touched,
                                       apply=True, log=lambda *a: None)
            styled = f"{out['requests']} requests"
        except Exception as exc:                        # noqa: BLE001
            styled = f"FAILED: {type(exc).__name__}: {str(exc)[:160]}"

    totals = snap.totals()
    status = OK if all(results.values()) else FAILED
    # A checkpoint that could not read its source did not succeed, whatever
    # Google said about the writes that were still safe to make.
    if status == OK and not task_source.usable:
        status = task_source.state
    archive_row = [
        key, work_date, label, stamp,
        len(collected["today_rows"]) if task_source.usable
        else "NOT_COLLECTED",
        len(collected["update_rows"]),
        len(collected["qa_rows"]), status,
        f"live={args.live}; db={collected['db_state']}; late={late}; "
        f"styled={styled or 'skipped'}; "
        f"tabs={','.join(writer.written)}"
        + (f"; HELD (not written, not cleared): "
           f"{','.join(writer.preserved)}" if writer.preserved else ""),
    ]
    if not only:
        results[TAB_ARCHIVE] = writer.append_archive(archive_row)
    if not all(results.values()):
        status = FAILED

    # --- report -----------------------------------------------------------
    print(f"run key      {key}")
    print(f"work date    {work_date}   cutoff "
          f"{cutoff.isoformat(timespec='seconds')}")
    print(f"executed at  {stamp}"
          + ("   LATE (after the cutoff)" if late else "   on time"))
    print(f"mode         {'LIVE WRITE' if args.live else 'DRY RUN'}")
    print(f"database     {collected['db_state']} after "
          f"{getattr(db, 'attempts', 1)} attempt(s): "
          f"{collected['db_detail']}")
    print()
    for s in collected["sheets"]:
        print(f"  feed {s.staff_id:>4} {s.employee[:22]:<22} "
              f"{s.read_state:<16} {len(s.tasks):>3} rows")
    print()
    print(f"09:00 QA rows            {len(collected['qa_rows'])}")
    if not task_source.usable:
        # Never print a figure for something that was not read. A "0" in
        # this log is what made the 2026-11-18 run look survivable.
        print(f"task source              {task_source.state}: "
              f"{task_source.detail}")
        print(f"Today's Assignments rows NOT COLLECTED (tab held, not "
              f"cleared)")
        print(f"late arrivals (post 09:00) NOT COLLECTED")
        print(f"Employee Updates rows    {len(collected['update_rows'])}  "
              f"(read from the employees' own sheets, unaffected)")
    else:
        print(f"Today's Assignments rows {len(collected['today_rows'])}")
        from collections import Counter as _C
        print(f"  attribution            "
              f"{dict(_C(r['Attribution'] for r in collected['today_rows']))}"
              f"  (publishers on the queue: {len(collected['publishers'])})")
        print(f"Employee Updates rows    {len(collected['update_rows'])}")
        print(f"late arrivals (post 09:00) {len(late_all)}  "
              f"{la.summary(late_all)}")
        print(f"  appended this run      {len(late_new)} "
              f"(the rest were already on {TAB_LATE})")
    for r in late_all:
        print(f"    {r['Work Date']} {r['BP Ref']:<12} "
              f"{str(r['Queue Task ID'] or '-'):<12} "
              f"{r['Employee'][:12]:<12} +{r['Minutes After 09:00']:>3} min "
              f"{r['At 09:00 Checkpoint']} -> {r['Reconciliation']}"
              f"  sheet row {r['Sheet Row'] or '-'}")
    if eod_out:
        print(f"15:00 EOD rows           {len(eod_out)}")
        print(f"15:00 decisions          {eod_report.counts()}")
    print(f"escalations              {esc_summary}")
    print(f"  already on the tab     {len(seen)} id(s), so repeats were "
          f"suppressed")
    print(f"totals                   {totals}")
    print()
    if styled:
        print(f"formatting               {styled}")
    for tab, ok in results.items():
        mark = "ok" if ok else "READ-BACK MISMATCH"
        if tab in writer.preserved:
            print(f"  {tab:<24} HELD - not written, not cleared - {mark}")
        else:
            print(f"  {tab:<24} {'written' if args.live else 'would write'} "
                  f"- {mark}")
    print(f"\nstatus {status}")
    if not task_source.usable:
        print(f"The {label} reading was NOT taken: no figure above is a "
              f"task figure for this checkpoint, and the tabs marked HELD "
              f"still hold the last verified reading. Re-run this "
              f"checkpoint once the source is back - the run key was not "
              f"spent.")

    if args.live and not only:
        ledger["runs"][key] = {"executed_at": stamp, "status": status,
                               "late": late, "tabs": writer.written,
                               "held": writer.preserved,
                               "source": task_source.state}
        save_ledger(ledger)

    if args.json:
        payload = {
            "run_key": key, "work_date": work_date, "checkpoint": label,
            "cutoff_at": cutoff.isoformat(timespec="seconds"),
            "executed_at": stamp, "late": late, "live": args.live,
            "status": status, "db_state": collected["db_state"],
            "db_detail": collected["db_detail"],
            "task_source": task_source.state,
            "task_source_detail": task_source.detail,
            "tabs_held": writer.preserved,
            "feeds": [{"staff_id": s.staff_id, "employee": s.employee,
                       "read_state": s.read_state, "tasks": len(s.tasks),
                       "detail": s.detail} for s in collected["sheets"]],
            "qa_rows": collected["qa_rows"],
            "today_rows": collected["today_rows"],
            "update_rows": collected["update_rows"],
            "eod_rows": eod_out,
            "escalations": [r.as_row() for r in raised],
            "escalation_summary": esc_summary,
            "totals": totals,
            "read_back": writer.read_back,
        }
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(payload, indent=2, default=str),
                             encoding="utf-8")
        print(f"wrote {args.json}")

    db.close()
    if status == OK:
        return 0
    # 4 separates "the source was not there" from "the run itself failed",
    # so the scheduler's own history distinguishes an incident in this
    # pipeline from an incident in the database it reads.
    return 4 if status in sg.UNUSABLE else 1


def _status(args, now: datetime) -> int:
    print(f"now             {now.isoformat(timespec='seconds')} "
          f"(Asia/Colombo)")
    try:
        sources = load_sources()
        print(f"source registry {SOURCES.name}: {len(sources)} employee "
              f"sheets configured")
    except RunError as exc:
        print(f"source registry BLOCKED: {exc}")
    try:
        print(f"workbook id     configured "
              f"({'from --sheet-id' if args.sheet_id else DELIVERY.name})")
    except RunError as exc:
        print(f"workbook id     BLOCKED: {exc}")
    db = live.LiveDb()
    print(f"task database   {'CONNECTED' if db.connect() else db.blocker}")
    db.close()
    ledger = load_ledger()
    print(f"runs recorded   {len(ledger['runs'])}")
    for k, v in sorted(ledger["runs"].items())[-6:]:
        print(f"  {k}  {v.get('executed_at')}  {v.get('status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
