"""Turn a raw Sheet reading into a table a panel can render.

Why this exists
---------------
The workspace was showing five counters where the workbooks hold twenty
to twenty-five columns. The data was always there; nothing read it.

Two rules shape every function here.

**Render the sheet's own header, verify against the expected one.** The
columns a panel shows come from the worksheet's real header row, read by
name, never from a list in this file. `SCHEMA` below is what was
verified on 2026-12-10 and is used only to *report drift* - a column
that has been renamed, added or dropped is named on the page instead of
quietly changing what the table means. A reader that trusted a
hard-coded list would mislabel every column after an insertion.

**The header is not always row 1.** Five of the six tabs carry a two-row
banner and a blank row above their header; `EOD Summary` does not. A
reader that assumed row 1 would take the banner as the header and every
real row as data - which is exactly how a tab renders "empty" while
holding two hundred rows. `ph_sheet.header_row_for` holds the mapping.

Verified across all five team workbooks before any of this was written:
one header signature per tab, five teams, no differences
(`07_Evidence/ui_screenshots/2026-12-10_production_ph_workspace/
tab_schemas.json`).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import ph_sheet

# --- states ------------------------------------------------------------------

OK = "OK"
#: The tab is not in the workbook at all.
ABSENT = "ABSENT"
#: The tab is there and has a header, but no data rows for this filter.
EMPTY = "EMPTY"
#: The header no longer matches what was verified. Rendered anyway, with
#: the difference named: a renamed column is a change to investigate, not
#: a reason to show nothing.
DRIFT = "SCHEMA_DRIFT"
#: The reading itself failed. Distinct from EMPTY, and the distinction is
#: the whole point: no rows is not zero rows.
UNAVAILABLE = "SOURCE_UNAVAILABLE"


#: The columns verified in all five workbooks on 2026-12-10. Used to
#: detect drift, never to decide what to render.
SCHEMA = {
    # 16 columns, header on row 4. Verified identical across all five
    # workbooks on 2026-12-10. This tab also carries the Add Task form,
    # so its KPI row and button stay; the worksheet's own table is shown
    # beneath them rather than instead of them.
    "Today's Assignments": (
        "Work Date", "Assigned At", "Actual Collected At", "Employee",
        "Staff ID", "BP Task ID", "Task Title / Description", "Priority",
        "Deadline", "Assignment Source", "Assigned By", "Attribution",
        "Publisher / Created By", "PostgreSQL Status",
        "Employee Sheet Visibility", "Verification Result"),
    "Central Task Queue": (
        "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher",
        "Task Title", "Instructions", "Deliverable", "Acceptance Criteria",
        "Priority", "Assignment Date", "Deadline", "Current Status",
        "Created At", "Sync Status", "Required Fields", "Missing",
        "Objective", "Objective How", "Value £/week", "Task Source"),
    "09-00 Assignment QA": (
        "Work Date", "Snapshot At", "Employee", "Staff ID",
        "Total Tasks in Scope", "New Assignments Today",
        "Open Actionable Tasks", "Overdue Tasks", "Highest Priority",
        "Work on First Task ID", "My Work - Assigned by 09:00",
        "My Work Count", "Central Queue - Published by 09:00",
        "Central Queue Count", "Feed Health", "Assignment QA Result",
        "Snapshot Basis"),
    "Escalation History": (
        "Escalation ID", "Work Date", "Trigger", "Task ID", "Employee",
        "Tier", "Recipient", "Reason", "State", "Created At",
        "Acknowledged At", "Resolved At", "Blocker",
        "Employee Completion Review", "Proof Verified", "Reviewed By",
        "Reviewed At", "Review Note", "Source", "Source Task Reference",
        "About", "Source Health"),
    "15-00 EOD Validation": (
        "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
        "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
        "Claimed done", "Evidence provided", "Evidence checked",
        "Verified completed", "Partial", "Blocked", "Not done",
        "No update", "Source unavailable", "System closed",
        "Unresolved high-priority (feed band)", "Feed", "Decision",
        "Reason"),
    "EOD Summary": (
        "Employee Key", "Work Date", "Employee Name", "Canonical Staff ID",
        "EOD Submission Status", "Submitted At (Asia/Colombo)",
        "Timeliness", "Assigned Task Count", "EOD Work Card Count",
        "Claimed Done", "In Progress", "Blocked",
        "System Closed / Excluded", "Work Categories",
        "Accounts / Marketplaces", "Total Reported Hours",
        "Task IDs / SKU / Listing References", "Work Summary",
        "Proof Provided Count", "Missing Proof Count",
        "Evidence Verification", "Validation Result",
        "Exact Validation Reason", "Details Link",
        "Assigned Task Reconciliation"),
}

#: Which column carries the work date, per tab. **Not the same name
#: everywhere**: the queue records the date work was assigned for, and
#: calls it so. A date filter that looked for "Work Date" on the queue
#: would match nothing and the tab would read empty.
DATE_COLUMN = {
    "Central Task Queue": "Assignment Date",
    "09-00 Assignment QA": "Work Date",
    "Escalation History": "Work Date",
    "15-00 EOD Validation": "Work Date",
    "EOD Summary": "Work Date",
    "Today's Assignments": "Work Date",
    "Employee Task Updates": "Work Date",
}

#: Which column names the person, per tab, for employee filtering.
PERSON_COLUMN = {
    "Central Task Queue": "Assigned To",
    "09-00 Assignment QA": "Employee",
    "Escalation History": "Employee",
    "15-00 EOD Validation": "Employee",
    "EOD Summary": "Employee Name",
    "Today's Assignments": "Employee",
    "Employee Task Updates": "Employee",
}

#: Columns worth showing before a reader scrolls. The rest stay in the
#: table and in the expandable detail; this only decides what is on
#: screen first, and it is a presentation choice, not a filter - every
#: column is always rendered and always reachable.
LEAD_COLUMNS = {
    "Central Task Queue": (
        "Task ID", "BP Ref (Phase 2)", "Assigned To", "Task Title",
        "Priority", "Current Status", "Sync Status", "Task Source"),
    "09-00 Assignment QA": (
        "Employee", "Staff ID", "Total Tasks in Scope",
        "New Assignments Today", "Open Actionable Tasks", "Overdue Tasks",
        "Feed Health", "Assignment QA Result"),
    "Escalation History": (
        "Escalation ID", "Work Date", "Employee", "Trigger", "Tier",
        "State", "Recipient", "Source"),
    "15-00 EOD Validation": (
        "Employee", "Staff ID", "Tasks in scope", "Claimed done",
        "Verified completed", "Blocked", "No update", "Decision"),
    "EOD Summary": (
        "Employee Name", "Canonical Staff ID", "EOD Submission Status",
        "Timeliness", "Assigned Task Count", "Claimed Done",
        "Evidence Verification", "Validation Result"),
}


@dataclass(frozen=True)
class Table:
    """One tab, ready to render."""

    tab: str
    state: str = OK
    header_row: int = 0
    #: The worksheet's OWN header, in its own order. What gets rendered.
    columns: tuple = ()
    #: One dict per data row, keyed by the columns above.
    rows: tuple = ()
    #: Rows before the date/person/status/search filters were applied.
    total_rows: int = 0
    missing: tuple = ()
    unexpected: tuple = ()
    note: str = ""
    #: Every distinct work date present, newest first.
    work_dates: tuple = ()
    #: Every distinct person present, for the employee filter.
    people: tuple = ()
    #: Every distinct status present, for the status filter.
    statuses: tuple = ()

    @property
    def ok(self) -> bool:
        return self.state in (OK, EMPTY, DRIFT)

    @property
    def has_rows(self) -> bool:
        return bool(self.rows)

    @property
    def lead_columns(self) -> tuple:
        """The columns to show first, intersected with what really exists."""
        want = LEAD_COLUMNS.get(self.tab, ())
        lead = tuple(c for c in want if c in self.columns)
        return lead or self.columns[:8]

    @property
    def rest_columns(self) -> tuple:
        lead = set(self.lead_columns)
        return tuple(c for c in self.columns if c not in lead)

    @property
    def display_rows(self) -> tuple:
        """Rows as ordered (column, value) pairs, ready for a template.

        Django's dot lookup cannot index a dict by a loop variable, and
        these column names contain spaces, so `{{ row.Task ID }}` is not
        expressible. A template filter would solve it, but a filter has
        to come from an installed app's `templatetags` - and this module
        is vendored into hosts whose INSTALLED_APPS and template
        `libraries` it does not control, so `{% load %}` is a coupling
        it must not take. The pairing is done here instead, where it is
        plain Python and testable.
        """
        lead = self.lead_columns
        return tuple({
            "lead": tuple((c, row.get(c, "")) for c in lead),
            "all": tuple((c, row.get(c, "")) for c in self.columns),
        } for row in self.rows)

    @property
    def date_column(self) -> str:
        return DATE_COLUMN.get(self.tab, "Work Date")

    @property
    def person_column(self) -> str:
        return PERSON_COLUMN.get(self.tab, "Employee")


def _header_and_body(raw, header_row):
    """Split a tab's rows into its header and the data below it."""
    if not raw:
        return [], []
    index = max(1, header_row) - 1
    if index >= len(raw):
        return [], []
    header = [str(c).strip() for c in raw[index]]
    while header and not header[-1]:
        header.pop()
    return header, [r for r in raw[index + 1:] if any(
        str(c).strip() for c in r)]


def _status_column(tab: str, columns) -> str:
    """The column a status filter should use, if the tab has one."""
    for name in ("Sync Status", "Current Status", "State",
                 "EOD Submission Status", "Decision",
                 "Assignment QA Result"):
        if name in columns:
            return name
    return ""


def table(reading, tab: str, *, work_date: str = "", person: str = "",
          status: str = "", search: str = "") -> Table:
    """The tab, filtered, with its own header and every column kept.

    A failed reading gives SOURCE_UNAVAILABLE, never an empty table: an
    empty table reads as "nobody had work", which is a different and
    much worse claim than "the source did not answer".
    """
    if reading is None or not getattr(reading, "ok", False):
        return Table(tab, state=UNAVAILABLE, note=(
            "The source did not answer, so no rows are shown. This is not "
            "zero rows: " + (getattr(reading, "error", "") or
                             "no reading was available")))

    if tab not in (getattr(reading, "tabs", ()) or ()):
        absent = tuple(getattr(reading, "absent", ()) or ())
        return Table(tab, state=ABSENT, note=(
            f"'{tab}' is not in this workbook."
            + (" It was requested and reported absent." if tab in absent
               else " It was not among the tabs read.")))

    header_row = ph_sheet.header_row_for(tab)
    header, body = _header_and_body(reading.rows(tab), header_row)
    if not header:
        return Table(tab, state=ABSENT, header_row=header_row, note=(
            f"'{tab}' has no header on row {header_row}, so its columns "
            f"cannot be named and nothing is rendered rather than "
            f"guessing which column is which."))

    expected = SCHEMA.get(tab, ())
    missing = tuple(c for c in expected if c not in header)
    unexpected = tuple(c for c in header if expected and c not in expected)

    records = []
    for cells in body:
        row = {}
        for index, name in enumerate(header):
            if not name:
                continue
            row[name] = (str(cells[index]).strip()
                         if index < len(cells) else "")
        records.append(row)

    date_col = DATE_COLUMN.get(tab, "Work Date")
    person_col = PERSON_COLUMN.get(tab, "Employee")
    status_col = _status_column(tab, header)

    dates = sorted({r.get(date_col, "") for r in records
                    if r.get(date_col, "")}, reverse=True)
    people = sorted({r.get(person_col, "") for r in records
                     if r.get(person_col, "")})
    statuses = sorted({r.get(status_col, "") for r in records
                       if status_col and r.get(status_col, "")})

    total = len(records)
    if work_date:
        records = [r for r in records
                   if r.get(date_col, "").startswith(work_date)]
    if person:
        records = [r for r in records
                   if r.get(person_col, "").casefold() == person.casefold()]
    if status and status_col:
        records = [r for r in records
                   if r.get(status_col, "").casefold() == status.casefold()]
    if search:
        needle = search.casefold()
        records = [r for r in records
                   if any(needle in str(v).casefold() for v in r.values())]

    state = OK if records else EMPTY
    notes = []
    if missing or unexpected:
        state = DRIFT
        if missing:
            notes.append("columns verified on 2026-12-10 that are no longer "
                         "present: " + ", ".join(missing))
        if unexpected:
            notes.append("columns present that were not verified: "
                         + ", ".join(unexpected))
        notes.append("Every column found is still rendered, under its own "
                     "name. Nothing was renamed or dropped to make it fit.")
    elif not records and total:
        notes.append(f"'{tab}' holds {total} row(s), none matching the "
                     f"current filter.")
    elif not total:
        notes.append(f"'{tab}' has its header but no data rows.")

    return Table(tab, state=state, header_row=header_row,
                 columns=tuple(header), rows=tuple(records),
                 total_rows=total, missing=missing, unexpected=unexpected,
                 note=" ".join(notes), work_dates=tuple(dates),
                 people=tuple(people), statuses=tuple(statuses))


#: Which column carries the canonical staff id, per tab. Several tabs
#: have **none** - the queue and the escalation log identify a person by
#: name only - which is why `narrow` has to fall back to the name and
#: why it refuses rather than guessing when it has neither.
STAFF_ID_COLUMN = {
    "09-00 Assignment QA": "Staff ID",
    "15-00 EOD Validation": "Staff ID",
    "EOD Summary": "Canonical Staff ID",
    "Today's Assignments": "Staff ID",
    "Employee Task Updates": "Staff ID",
}


def narrow(item: Table, *, staff_id: str = "", name: str = "") -> Table:
    """A SELF-scoped reader's own rows, and nobody else's.

    `access.filter_rows` matches `row.staff_id` on report objects; these
    rows are dicts straight off a worksheet, and two of the six tabs
    carry no staff id at all. So the id is used where it exists and the
    name where it does not.

    **It fails closed.** If the person cannot be identified on this tab -
    no id column and no name supplied - the result is no rows and a note
    saying so. The alternative is a page that renders every colleague's
    claimed-done and overdue figures to someone scoped to their own, and
    looks perfectly correct while doing it.
    """
    if not item.ok:
        return item

    id_col = STAFF_ID_COLUMN.get(item.tab, "")
    if id_col and id_col in item.columns and staff_id:
        kept = tuple(r for r in item.rows
                     if _same_id(r.get(id_col, ""), staff_id))
        basis = f"{id_col} == {staff_id}"
    elif name and item.person_column in item.columns:
        kept = tuple(r for r in item.rows
                     if r.get(item.person_column, "").casefold()
                     == name.casefold())
        basis = f"{item.person_column} == {name}"
    else:
        return Table(
            item.tab, state=EMPTY, header_row=item.header_row,
            columns=item.columns, rows=(), total_rows=item.total_rows,
            missing=item.missing, unexpected=item.unexpected,
            work_dates=item.work_dates, people=(), statuses=(),
            note=("You are scoped to your own work, and this tab carries "
                  "no column that identifies you"
                  + (f" - it has no {id_col} and your name is not known "
                     f"here. " if id_col else ". ")
                  + "No rows are shown rather than everyone's."))

    return Table(item.tab, state=OK if kept else EMPTY,
                 header_row=item.header_row, columns=item.columns,
                 rows=kept, total_rows=item.total_rows,
                 missing=item.missing, unexpected=item.unexpected,
                 work_dates=item.work_dates,
                 people=tuple(sorted({r.get(item.person_column, "")
                                      for r in kept
                                      if r.get(item.person_column, "")})),
                 statuses=item.statuses,
                 note=(item.note + f" Narrowed to your own rows ({basis}).")
                 .strip())


def _same_id(cell, staff_id) -> bool:
    """Compare two staff ids that may be '136', '136.0' or ' 136 '."""
    left, right = str(cell).strip(), str(staff_id).strip()
    if not left or not right:
        return False
    if left == right:
        return True
    try:
        return int(float(left)) == int(float(right))
    except (TypeError, ValueError):
        return False


#: Queue rows that are closed by the system or by a decision, not by an
#: employee finishing work. Taken from `queue_reconcile.CLOSED_STATUSES`
#: plus the cancellation the approved cleanup procedure uses, and kept
#: separate for one reason: on seven days of Team 18 data, 434 of 466
#: closures were system closures within 60 seconds of posting. Counting
#: those as completions would read as a near-perfect team.
SYSTEM_CLOSED = ("CANCELLED", "SYSTEM_CLOSED", "WITHDRAWN", "SUPERSEDED",
                 "QUALITY_HOLD")


@dataclass(frozen=True)
class QueueStates:
    """What the queue rows are, counted without flattening the states."""

    total: int = 0
    #: Has a Task ID, no BP Ref: written to the Sheet, not yet published.
    saved_to_sheet: int = 0
    #: Awaiting the publisher. A blank Sync Status reads as this.
    pending_sync: int = 0
    #: Has a BP Ref read back from PostgreSQL.
    published: int = 0
    #: The publisher tried and failed.
    failed: int = 0
    #: Closed by the system or a decision, never an employee completion.
    system_closed: int = 0
    #: No Task ID yet - a row someone has just typed.
    awaiting_id: int = 0
    by_source: dict = field(default_factory=dict)


def queue_states(item: Table) -> QueueStates:
    """Count the queue's rows by what they actually are.

    `published` is the only count that means PostgreSQL has the task,
    and it is decided by a BP reference being present - not by a Sync
    Status cell saying so. A Sheet write is not a publish, and the cell
    is written by the same code that would be wrong about it.
    """
    if not item.ok or item.tab != "Central Task Queue":
        return QueueStates()

    saved = pending = published = failed = closed = no_id = 0
    sources = {}
    for row in item.rows:
        task_id = row.get("Task ID", "").strip()
        bp_ref = row.get("BP Ref (Phase 2)", "").strip()
        sync = row.get("Sync Status", "").strip().upper()
        current = row.get("Current Status", "").strip().upper()

        origin = row.get("Task Source", "").strip() or "UNKNOWN"
        sources[origin] = sources.get(origin, 0) + 1

        if current in SYSTEM_CLOSED or sync in SYSTEM_CLOSED:
            closed += 1
            continue
        if not task_id:
            no_id += 1
            continue
        if bp_ref:
            published += 1
            continue
        if sync in ("SYNC_FAILED", "FAILED", "BAD_SYNC_STATUS"):
            failed += 1
            continue
        # A blank Sync Status is PENDING_SYNC by the approved reading,
        # but only for a row that has its Task ID.
        if sync in ("", "PENDING_SYNC", "READY_FOR_SYNC",
                    "AWAITING_APPROVAL"):
            pending += 1
        saved += 1

    return QueueStates(
        total=len(item.rows), saved_to_sheet=saved, pending_sync=pending,
        published=published, failed=failed, system_closed=closed,
        awaiting_id=no_id,
        by_source=dict(sorted(sources.items(), key=lambda kv: -kv[1])))


def latest_work_date(*tables) -> str:
    """The newest work date any of these tables knows about.

    Used to default the date selector. Taken from the data, never from
    the clock: the page must show the date the Sheet actually holds, and
    on a Monday that is Friday's.
    """
    seen = set()
    for item in tables:
        seen |= {d for d in getattr(item, "work_dates", ()) or () if d}
    return max(seen) if seen else ""
