"""Write today's rows into the EXISTING Google Sheet, without touching its design.

THE ONE SPREADSHEET. `SPREADSHEET_ID` is the sheet the project owner selected.
Nothing here creates a spreadsheet, copies one, or falls back to a new file if a
write fails - a failure is reported and the sheet is left as it was.

HOW THE DESIGN SURVIVES. Only `spreadsheets.values` is used: it writes CELL
VALUES and nothing else. Colours, fonts, column widths, merges, frozen panes,
filters and data-validation (dropdown) rules live in the grid's formatting, which
`values.update` never reads or writes. The alternative - uploading a rebuilt
.xlsx over the file - replaces the whole document and destroys all of it, which
is how six spare copies came to exist.

WHAT IS NEVER TOUCHED:

  rows 1, 3, 4  title, column-group bar, header row
  row 2         the provenance banner, UNTIL 2026-12-08. It is now rewritten
                to name the workday actually being published, because it had
                been reading "workday 2026-12-03" above rows for 2026-12-07 -
                a date a reader would take for the report's own. Only a banner
                that still matches the generated prefix is replaced; one
                somebody has edited is left alone and reported, exactly as the
                approved header renames behave. See `banner_text`.
  READ ME FIRST deleted from this workbook on purpose; `TABS` does not list it,
                so no run can bring it back
  other tabs    a tab absent from `TABS` is never addressed at all

DROPDOWN SAFETY. The template restricts Task Type to OPTIMIZATION / NEW_LISTING /
MANUAL and Final QA Decision to PASS / FAIL / REVIEW / SOURCE ERROR. A value
outside the list is shown as an error flag by Sheets, so `check_values` refuses
the whole write before a single cell changes, rather than leaving a half-written
tab behind.

OFFLINE BY DEFAULT. Everything above is pure data handling and is tested without
credentials or a network, against `FakeSheets`. Only `GoogleSheets` needs the
API, and it is the thinnest class in the file.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Protocol

from . import sheets_quota as sq

#: The project owner's selected workbook. Not configurable by accident.
SPREADSHEET_ID = "1hpz1ZoQKy6JDmXh4pov9bz-PSadjkxkNMnh46Y9NHrw"

#: First row of data. Rows 1-4 are title, banner, group bar and headers.
FIRST_DATA_ROW = 5

#: The tabs this writer may address, with the column count each one has in the
#: live sheet, read from it on 2026-12-03. A tab missing from here is untouched.
#: "READ ME FIRST" is deliberately absent: it was deleted from this workbook and
#: the brief forbids restoring it.
TABS: dict[str, int] = {
    "Daily Overview": 16,
    "Assigned Tasks": 16,
    "Activity & EOD": 18,
    "Task Reconciliation": 17,
    "Rules & Access": 4,
    "Task Evidence Details": 45,
}

#: Dropdown rules the live sheet enforces: (tab, 1-based column) -> allowed values.
#: Blank is always allowed - an unfinished task has no decision yet.
DROPDOWNS: dict[tuple[str, int], tuple[str, ...]] = {
    ("Assigned Tasks", 4): ("OPTIMIZATION", "NEW_LISTING", "MANUAL"),
    ("Task Reconciliation", 15): ("PASS", "FAIL", "REVIEW", "SOURCE ERROR"),
}

#: The source's display labels, mapped onto the three values the dropdown allows.
#: The subtype is not lost: it stays in the row's own Notes/Reason column.
TASK_TYPE = {
    "OPTIMIZE": "OPTIMIZATION",
    "OPTIMIZATION": "OPTIMIZATION",
    "Optimize": "OPTIMIZATION",
    "Optimization": "OPTIMIZATION",
    # A repeat attempt at a listing already optimized once. It is an
    # optimization as far as the dropdown is concerned; the attempt number is
    # kept in the row's own notes by `subtype()`, so the distinction survives.
    "RE_OPTIMIZE": "OPTIMIZATION",
    "Re-optimize": "OPTIMIZATION",
    "NEW_LISTING": "NEW_LISTING",
    "NEW LISTING": "NEW_LISTING",
    "New listing": "NEW_LISTING",
    "New Listing": "NEW_LISTING",
    "MANUAL": "MANUAL",
    "Manual": "MANUAL",
    "ADMIN_MANUAL_SKU": "MANUAL",
}


#: Header cells the project owner approved changing on 2026-12-03, and ONLY
#: these. The morning checkpoint moved from 09:00 to 11:30 and the labels still
#: named the old time. (tab, row, column, expected old text, new text) - the
#: expected text is checked before the write, so if a label has already been
#: edited by hand the writer leaves it alone instead of overwriting someone's work.
HEADER_FIXES: tuple[tuple[str, int, int, str, str], ...] = (
    ("Assigned Tasks", 4, 11, "Task State at 09:00", "Task State at 11:30"),
    ("Assigned Tasks", 4, 12, "09:00 Snapshot At", "11:30 Snapshot At"),
    ("Task Reconciliation", 4, 7, "09:00 Assigned?", "11:30 Assigned?"),
    # Approved 2026-12-04 (requirement 7): the reporting cutoff moved to 17:55,
    # so a header still saying 17:45 states a time that no longer governs
    # anything. The column's meaning is unchanged - it is the cutoff question.
    ("Task Reconciliation", 4, 10, "Submitted by 17:45?", "Submitted by 17:55?"),
)


#: Row 2 of every generated tab: the provenance banner.
BANNER_ROW = 2

#: A banner this tool wrote starts with exactly this. A row 2 that does not is
#: somebody else's sentence - the Task Evidence Details tab, for instance,
#: documents its own endpoint there - and is never overwritten.
BANNER_PREFIX = "POPULATED FROM GENUINE DASHBOARD DATA"

#: The standing fact about this source, restated in every banner because it is
#: the question a reader asks of an EOD report first.
BANNER_EOD_NOTE = ("every EOD column is empty: the Dashboard records no EOD "
                   "submission")


class WriteRefused(RuntimeError):
    """The write was rejected before anything was sent to the sheet."""


class SheetsApi(Protocol):
    """The calls this writer makes. Implemented for real and for tests.

    `prefetch` and `verify` are the quota-era additions: one batched read
    before the run answers every question below, and one batched read after it
    proves the sheet holds what was sent.
    """

    def values_update(self, a1: str, values: list[list]) -> dict: ...

    def values_clear(self, a1: str) -> dict: ...

    def read_cell(self, tab: str, row: int, col: int) -> str: ...

    def last_row(self, tab: str) -> int: ...

    def prefetch(self, tabs=None) -> dict: ...

    def verify(self, expected: dict[str, int]) -> list[str]: ...


# --- pure helpers, all tested offline ---------------------------------------------------------

def canonical_task_type(raw) -> str:
    """Map a source label onto a permitted dropdown value.

    An unmapped non-empty value raises rather than being written: it would show
    as a dropdown error in the sheet, which is the defect this replaces.
    """
    if raw in (None, ""):
        return ""
    text = str(raw).strip()
    if text in TASK_TYPE:
        return TASK_TYPE[text]
    upper = text.upper().replace(" ", "_")
    if upper in ("OPTIMIZATION", "NEW_LISTING", "MANUAL"):
        return upper
    raise WriteRefused(
        "task type %r maps to no permitted dropdown value. Add it to "
        "sheets_writer.TASK_TYPE rather than writing a value the sheet rejects."
        % raw)


def subtype(task: dict) -> str:
    """The detail the dropdown cannot carry, for the row's notes column.

    Three source work types collapse into OPTIMIZATION, and a re-optimization is
    a materially different thing from a first pass. The brief asks that mapping
    to the permitted values not lose meaningful subtype information, so whatever
    the dropdown flattens is written out here instead of being dropped.
    """
    raw = str(task.get("work_type") or "")
    label = str(task.get("work_type_label") or "").strip()
    attempt = task.get("optimization_attempt_number")
    bits = []
    if raw == "RE_OPTIMIZE" or label.lower().startswith("re-optimize"):
        bits.append(label or "re-optimization")
    if attempt not in (None, "", 1, "1"):
        bits.append("attempt %s" % attempt)
    return "; ".join(dict.fromkeys(bits))


def column_letter(index: int) -> str:
    """1 -> A, 26 -> Z, 27 -> AA."""
    if index < 1:
        raise ValueError("column index is 1-based")
    out = ""
    while index:
        index, rem = divmod(index - 1, 26)
        out = chr(65 + rem) + out
    return out


def a1(tab: str, first_row: int, last_row: int, columns: int) -> str:
    """An A1 range for a tab's data block. The tab name is quoted: ours contain '&'."""
    return "'%s'!A%d:%s%d" % (tab.replace("'", "''"), first_row,
                              column_letter(columns), last_row)


def column_index(letters: str) -> int:
    """A -> 1, Z -> 26, AA -> 27. The inverse of `column_letter`."""
    index = 0
    for char in letters.strip().upper():
        if not "A" <= char <= "Z":
            raise ValueError("%r is not a column reference" % letters)
        index = index * 26 + (ord(char) - 64)
    if index < 1:
        raise ValueError("%r is not a column reference" % letters)
    return index


def single_cell(a1_range: str) -> tuple[int, int] | None:
    """(row, column) when a range names ONE cell, else None.

    The four approved header renames are single-cell writes. Knowing that lets
    the client correct its cached copy of that one cell instead of throwing the
    tab's cache away and paying to read it again.
    """
    body = a1_range.split("!", 1)[-1].replace("$", "")
    if ":" in body or not body:
        return None
    letters = "".join(c for c in body if c.isalpha())
    digits = "".join(c for c in body if c.isdigit())
    if not letters or not digits or letters + digits != body:
        return None
    return int(digits), column_index(letters)


def grid_range(tab: str, columns: int | None = None) -> str:
    """A tab's whole designed grid, rows unbounded: `'Activity & EOD'!A1:R`.

    One of these per tab goes into a single `values:batchGet`, which is ONE
    read request however many tabs it names. That single call replaces what
    used to be two requests per tab (metadata + whole-grid read) plus one
    metadata request per filter check plus one per header cell - twenty-one
    reads where two now do. The 2026-12-07 publish died on the first of those
    twenty-one; see collector/sheets_quota.py.

    The range starts at row 1, not row 5, so the same cached block answers
    both "how far does this tab's data go?" and "what does its header cell
    say?" without a second request.
    """
    width = TABS[tab] if columns is None else columns
    return "'%s'!A1:%s" % (tab.replace("'", "''"), column_letter(width))


def _tab_of(a1_range: str) -> str:
    """The tab a written range names, so its cached copy can be marked stale."""
    head = a1_range.split("!", 1)[0]
    if head.startswith("'") and head.endswith("'"):
        head = head[1:-1].replace("''", "'")
    return head


def check_values(tab: str, rows: list[list]) -> None:
    """Refuse the write if anything would break the tab's contract."""
    width = TABS.get(tab)
    if width is None:
        raise WriteRefused(
            "%r is not a tab this writer may address. Known tabs: %s"
            % (tab, ", ".join(TABS)))
    for n, row in enumerate(rows):
        if len(row) > width:
            raise WriteRefused(
                "%s row %d has %d cells but the tab has %d columns; a wider row "
                "would spill past the designed grid"
                % (tab, n + FIRST_DATA_ROW, len(row), width))
    # Every cell must be a scalar the API accepts. This check exists because
    # width alone was not enough: `requested_fields` arrives as a list, the row
    # passed validation, and the Sheets API rejected it MID-RUN with
    # "Invalid values[4][9]: list_value" - after three tabs had already been
    # written. Validation that lets a partial write happen is not validation.
    for n, row in enumerate(rows):
        for c, value in enumerate(row, start=1):
            if isinstance(value, (str, int, float, bool)) or value is None:
                continue
            raise WriteRefused(
                "%s!%s%d is a %s (%.60r), not a value a cell can hold. Convert "
                "it to text before publishing. Nothing was written."
                % (tab, column_letter(c), n + FIRST_DATA_ROW,
                   type(value).__name__, value))

    for (dv_tab, col), allowed in DROPDOWNS.items():
        if dv_tab != tab:
            continue
        for n, row in enumerate(rows):
            if len(row) < col:
                continue
            value = row[col - 1]
            if value in (None, ""):
                continue            # blank is always acceptable
            if str(value).strip() not in allowed:
                raise WriteRefused(
                    "%s!%s%d = %r is outside its dropdown (%s). Nothing was "
                    "written." % (tab, column_letter(col), n + FIRST_DATA_ROW,
                                  value, ", ".join(allowed)))


def pad(rows: list[list], width: int) -> list[list]:
    """Right-pad every row to the tab's width with empty strings.

    A short row would leave whatever was in those cells yesterday; an empty
    string clears the value and leaves the cell's formatting alone.
    """
    return [list(r) + [""] * (width - len(r)) for r in rows]


# --- the writer -------------------------------------------------------------------------------

class SheetWriter:
    """Writes data blocks into the selected spreadsheet. Never creates one."""

    def __init__(self, api: SheetsApi, *, dry_run: bool = False):
        self.api = api
        self.dry_run = dry_run
        self.planned: list[tuple[str, str, int]] = []

    def write_tab(self, tab: str, rows: list[list], *, previous_last_row: int | None = None) -> dict:
        """Replace this tab's data block with `rows`.

        `previous_last_row` is the last row the tab held before. When the new
        block is shorter, the leftover rows are CLEARED rather than left behind,
        so yesterday's tasks cannot linger under today's. Clearing values does
        not remove the rows' formatting or their dropdown rules.
        """
        check_values(tab, rows)
        width = TABS[tab]
        body = pad(rows, width)
        last = FIRST_DATA_ROW + len(body) - 1

        target = a1(tab, FIRST_DATA_ROW, max(last, FIRST_DATA_ROW), width)
        self.planned.append((tab, target, len(body)))
        if self.dry_run:
            return {"tab": tab, "range": target, "rows": len(body), "dry_run": True}

        result = {"tab": tab, "range": target, "rows": len(body)}
        if body:
            result["updated"] = self.api.values_update(target, body)
        if previous_last_row and previous_last_row > last:
            stale = a1(tab, last + 1, previous_last_row, width)
            result["cleared"] = self.api.values_clear(stale)
            result["cleared_range"] = stale
        return result


class FakeSheets:
    """An in-memory SheetsApi for tests. Records calls; talks to nothing."""

    def __init__(self, rows_present: dict[str, int] | None = None):
        self.updates: list[tuple[str, list[list]]] = []
        self.clears: list[str] = []
        #: how many rows each tab already holds, so a dry run can plan the
        #: same clear a live run would make.
        self.rows_present = rows_present or {}
        #: cell text a test or a dry run wants this fake to report back.
        self.cells: dict[tuple[str, int, int], str] = {}
        #: saved filter criteria per tab, as the API reports them.
        self.criteria: dict[str, dict] = {}
        self.filter_writes: list[tuple[str, dict]] = []
        #: the live client's API bill, so a dry run can be asked about it too.
        self.reads = 0
        self.writes = 0
        self.prefetched: list[list[str]] = []
        #: tab -> data rows a read-back should claim to find. Unset means
        #: "whatever was written", so the happy path needs no fixture.
        self.readback: dict[str, int] = {}

    def prefetch(self, tabs=None) -> dict:
        """The fake's whole API bill: one metadata read and one batched read."""
        wanted = [t for t in (tabs or TABS) if t in TABS]
        self.prefetched.append(wanted)
        self.reads += 2
        return {"tabs": sorted(wanted), "reads": self.reads,
                "rows": {t: self.rows_present.get(t, 0) for t in wanted}}

    def verify(self, expected: dict[str, int]) -> list[str]:
        self.reads += 1
        return ["%s holds %d data row(s), %d were written"
                % (tab, self.readback[tab], rows)
                for tab, rows in expected.items()
                if tab in self.readback and self.readback[tab] != rows]

    def values_update(self, a1_range: str, values: list[list]) -> dict:
        self.updates.append((a1_range, values))
        self.writes += 1
        return {"updatedRange": a1_range, "updatedRows": len(values)}

    def values_clear(self, a1_range: str) -> dict:
        self.clears.append(a1_range)
        self.writes += 1
        return {"clearedRange": a1_range}

    def last_row(self, tab: str) -> int:
        return self.rows_present.get(tab, 0)

    def filter_criteria(self, tab: str) -> dict:
        return self.criteria.get(tab, {})

    def set_filter_criteria(self, tab: str, keep: dict) -> None:
        self.filter_writes.append((tab, keep))

    def read_cell(self, tab: str, row: int, col: int) -> str:
        """The stale label a dry run should find, so the plan is realistic."""
        if (tab, row, col) in self.cells:
            return self.cells[(tab, row, col)]
        for t, r, c, old_text, _new in HEADER_FIXES:
            if (t, r, c) == (tab, row, col):
                return old_text
        if (row, col) == (BANNER_ROW, 1) and tab in TABS:
            # A dry run must preview the banner DECISION, not a blank cell: an
            # empty row 2 would be reported as "not a generated banner", which
            # is the opposite of what the live sheet holds.
            return banner_text("2026-12-03", source_captured="(stale)")
        return ""



def prune_dead_filters(api, tab: str, rows: list[list]) -> list[str]:
    """Drop saved filter values that no longer exist in the tab's data.

    WHY THIS IS NEEDED. A saved filter hides a column's values by listing them
    in `hiddenValues`. Google stores the resulting hidden-row state and does NOT
    re-evaluate it when the API writes new values, so a filter set up against an
    earlier build keeps its rows hidden even after they hold entirely different
    data. That is how nine correctly written rows of today's tasks became
    invisible: the tab's filter still hid "26 days", "36 days" and sixteen other
    carry-age strings from a build whose rows no longer exist.

    WHAT IS AND IS NOT TOUCHED. Only values absent from the newly written data
    are removed, because those can no longer be hiding anything a person chose
    to hide - they are dangling references. A value still present in the column
    is left in place: somebody may have hidden it on purpose, and that decision
    is theirs. The filter itself, its range, and every other part of the tab's
    formatting are left alone.
    """
    if not hasattr(api, "filter_criteria"):
        return []
    criteria = api.filter_criteria(tab)
    if not criteria:
        return []

    notes, keep = [], {}
    for col_index, spec in sorted(criteria.items(), key=lambda kv: int(kv[0])):
        hidden = list((spec or {}).get("hiddenValues") or [])
        if not hidden:
            continue
        col = int(col_index)
        live = {str(r[col]) for r in rows if len(r) > col}
        still = [v for v in hidden if v in live]
        gone = [v for v in hidden if v not in live]
        if gone:
            notes.append(
                "%s!%s had %d saved filter value(s) that no longer appear in the "
                "column (%s%s); they were hiding rows that now hold different data, "
                "so they were dropped"
                % (tab, column_letter(col + 1), len(gone),
                   ", ".join(repr(g) for g in gone[:4]),
                   ", ..." if len(gone) > 4 else ""))
        if still:
            keep[col] = still
            notes.append("%s!%s kept %d deliberately hidden value(s)"
                         % (tab, column_letter(col + 1), len(still)))
    if not notes:
        return []
    api.set_filter_criteria(tab, keep)
    return notes


def banner_text(workday: str, *, source_captured: str = "",
                details_captured: str = "", note: str = "") -> str:
    """The provenance banner for a published tab.

    THE WORKDAY IS THE REPORT'S OWN, and it is first. The banner used to carry
    whichever workday was published when the tab was built, so on 2026-12-08 it
    read "workday 2026-12-03" above 68 rows of 2026-12-07 work. A reader has no
    way to tell a stale banner from a current one, so the wrong date simply
    reads as the report's date.

    THE CAPTURE INSTANTS STAY SEPARATE, in their own labelled fields and in
    full. They answer a different question - when the board was read - and
    collapsing them into the workday would lose the only record of how long
    before publication the evidence was taken.
    """
    parts = ["%s | workday %s" % (BANNER_PREFIX, workday)]
    if source_captured:
        parts.append("source captured %s" % source_captured)
    if details_captured:
        parts.append("details captured %s" % details_captured)
    if note:
        parts.append(note)
    parts.append(BANNER_EOD_NOTE)
    return " | ".join(parts)


def fix_banners(api: SheetsApi, tabs, text: str) -> list[str]:
    """Rewrite row 2 of each named tab, where this tool wrote it.

    A banner that does not start with `BANNER_PREFIX` is somebody's own words
    and is SKIPPED with a line saying so. One that already reads the new text
    is left alone, so a rerun writes nothing.
    """
    done = []
    for tab in tabs:
        if tab not in TABS:
            done.append("%s SKIPPED: not a tab this writer may address" % tab)
            continue
        current = (api.read_cell(tab, BANNER_ROW, 1) or "").strip()
        where = "%s!A%d" % (tab, BANNER_ROW)
        if current == text:
            done.append("%s already current" % where)
            continue
        if not current.startswith(BANNER_PREFIX):
            done.append("%s SKIPPED: row 2 is not a generated banner (%.60r)"
                        % (where, current))
            continue
        api.values_update("'%s'!A%d" % (tab.replace("'", "''"), BANNER_ROW),
                          [[text]])
        was = current.split(" | ")[1] if " | " in current else current[:40]
        done.append("%s refreshed (was %r)" % (where, was))
    return done


def fix_headers(api: SheetsApi) -> list[str]:
    """Rename the three approved header cells. Changes nothing else.

    A cell that does not hold the expected old label is SKIPPED and reported:
    it has either been
    renamed already (so the job is done) or changed by a person, and silently
    overwriting either would be wrong.

    Writing one header cell's value does not touch its fill, font or the
    column's data-validation rule, which live in the grid's formatting.
    """
    done = []
    for tab, row, col, old, new in HEADER_FIXES:
        current = (api.read_cell(tab, row, col) or "").strip()
        where = "%s!%s%d" % (tab, column_letter(col), row)
        if current == new:
            done.append("%s already reads %r" % (where, new))
            continue
        if current != old:
            done.append("%s SKIPPED: expected %r, found %r" % (where, old, current))
            continue
        api.values_update("'%s'!%s%d" % (tab.replace("'", "''"),
                                         column_letter(col), row), [[new]])
        done.append("%s %r -> %r" % (where, old, new))
    return done


class GspreadSheets:
    """SheetsApi on top of an already-authorised gspread client.

    This PC already holds a Google credential scoped to
    `.../auth/spreadsheets`, which the Team 18 automation uses for its own
    workbooks. The project owner chose on 2026-12-03 to reuse it here rather
    than mint a second identity, so no new Cloud project or key is needed.

    WHAT THAT CHOICE MEANS, recorded because it is a real trade-off: the two
    automations now write under ONE Google identity, so the sheet's revision
    history attributes both to the same account. The scope is `spreadsheets`,
    not `drive`, so this reaches only spreadsheets that account can already
    open - never the rest of Drive - and this writer is pinned to one
    spreadsheet id besides.

    AND IT MEANS ONE QUOTA. Google counts read requests per MINUTE PER USER,
    so every PH publish worker, the DM evening job and this one spend from the
    same 60. On 2026-12-07 at 17:55:42 that bucket was empty when this class
    asked its first question and the whole publish died with rc=1. Three
    answers, all here:

      * ONE PREFETCH. `prefetch()` makes exactly two requests - one metadata,
        one batched values read of every tab - and `last_row`, `read_cell` and
        `filter_criteria` are then answered from that. Twenty-one reads became
        two. See `grid_range`.
      * PATIENCE. Every request goes through `sheets_quota.call`, which retries
        a 429 (and only a 429) with capped, jittered backoff and honours
        `Retry-After`. A neighbour's burst now delays this job instead of
        killing it.
      * RESTRAINT. Reads are also paced through a `ReadBudget` ledger shared by
        identity, so this project cannot itself be the burst.

    `reads` and `writes` count the requests this instance intended, so a run
    can report its own API bill.
    """

    def __init__(self, client, spreadsheet_id: str = SPREADSHEET_ID, *,
                 budget=None, attempts: int = sq.DEFAULT_ATTEMPTS,
                 sleep=time.sleep, log=None):
        self.book = client.open_by_key(spreadsheet_id)   # lazy in gspread 6: no request
        self.spreadsheet_id = spreadsheet_id
        self.log = log
        self.attempts = attempts
        self._sleep = sleep
        self.budget = sq.ReadBudget() if budget is None else budget
        self.reads = 0
        self.writes = 0
        self._meta: dict | None = None
        self._grid: dict[str, list[list[str]]] = {}
        #: tabs written during this run, so nothing serves them from a cache
        #: that predates the write.
        self.stale: set[str] = set()

    # --- the only two places an HTTP request is made ------------------------------------

    def _read(self, what: str, fn):
        self.reads += 1
        return sq.call(fn, what=what, attempts=self.attempts, sleep=self._sleep,
                       log=self.log, budget=self.budget)

    def _write(self, what: str, fn):
        # Writes are counted against a SEPARATE per-user quota and this run
        # makes about ten of them, so they are not paced - only retried.
        self.writes += 1
        return sq.call(fn, what=what, attempts=self.attempts, sleep=self._sleep,
                       log=self.log)

    # --- one prefetch answers every question this writer asks ---------------------------

    def prefetch(self, tabs=None) -> dict:
        """Two requests: the metadata, and one batched read of every tab.

        Call this once before a run. Everything the writer asks afterwards -
        how far a tab's data goes, what a header cell says, which filter values
        are saved - is answered from what this fetched.
        """
        wanted = [t for t in (tabs or TABS) if t in TABS]
        self._meta = self._read(
            "the spreadsheet metadata",
            lambda: self.book.fetch_sheet_metadata(
                {"fields": "sheets(properties(title,sheetId),basicFilter)"}))
        ranges = [grid_range(tab) for tab in wanted]
        got = self._read(
            "one batched read of %d tab(s)" % len(wanted),
            lambda: self.book.values_batch_get(
                ranges, params={"majorDimension": "ROWS"}))
        blocks = got.get("valueRanges") or []
        self._grid = {tab: [list(row) for row in (block.get("values") or [])]
                      for tab, block in zip(wanted, blocks)}
        self.stale.clear()
        return {"tabs": sorted(self._grid), "reads": self.reads,
                "rows": {t: len(g) for t, g in self._grid.items()}}

    def _fetch_tab(self, tab: str) -> list[list[str]]:
        """One targeted read of a tab, rather than a second whole-workbook batch."""
        got = self._read("a read of %r" % tab,
                         lambda: self.book.values_get(grid_range(tab)))
        grid = [list(row) for row in (got.get("values") or [])]
        self._grid[tab] = grid
        self.stale.discard(tab)
        return grid

    def _rows(self, tab: str, *, furniture_only: bool = False) -> list[list[str]]:
        """The cached grid, re-read only when the answer could have changed.

        A data write moves a tab's data extent, so `last_row` asked after one
        must ask the sheet again. It CANNOT change rows 1-4 - every data write
        starts at `FIRST_DATA_ROW` - so a header read is still answered from
        the prefetch, and the four approved header renames cost no read at all.
        """
        cached = self._grid.get(tab)
        if cached is not None and (furniture_only or tab not in self.stale):
            return cached
        return self._fetch_tab(tab)

    def _patch(self, tab: str, row: int, col: int, value) -> None:
        """Keep the cached copy of one cell honest after writing it."""
        grid = self._grid.get(tab)
        if grid is None:
            return
        while len(grid) < row:
            grid.append([])
        line = grid[row - 1]
        line.extend([""] * (col - len(line)))
        line[col - 1] = "" if value is None else str(value)

    def _note_write(self, a1_range: str, values: list[list] | None) -> None:
        tab = _tab_of(a1_range)
        cell = single_cell(a1_range)
        if cell is not None and values and values[0]:
            self._patch(tab, cell[0], cell[1], values[0][0])
            return
        self.stale.add(tab)

    def values_update(self, a1_range: str, values: list[list]) -> dict:
        result = self._write(
            "a write to %s" % a1_range,
            lambda: self.book.values_update(
                a1_range, params={"valueInputOption": "RAW"},
                body={"values": values}))
        self._note_write(a1_range, values)
        return result

    def values_clear(self, a1_range: str) -> dict:
        result = self._write("a clear of %s" % a1_range,
                             lambda: self.book.values_clear(a1_range))
        self.stale.add(_tab_of(a1_range))
        return result

    def read_cell(self, tab: str, row: int, col: int) -> str:
        grid = self._rows(tab, furniture_only=row < FIRST_DATA_ROW)
        if row > len(grid):
            return ""
        line = grid[row - 1]
        return line[col - 1] if col <= len(line) else ""

    def _sheet(self, tab: str) -> dict:
        if self._meta is None:
            self._meta = self._read(
                "the spreadsheet metadata",
                lambda: self.book.fetch_sheet_metadata(
                    {"fields": "sheets(properties(title,sheetId),basicFilter)"}))
        for sheet in self._meta["sheets"]:
            if sheet["properties"]["title"] == tab:
                return sheet
        raise WriteRefused("no tab named %r" % tab)

    def filter_criteria(self, tab: str) -> dict:
        return ((self._sheet(tab).get("basicFilter") or {}).get("criteria") or {})

    def verify(self, expected: dict[str, int]) -> list[str]:
        """Read the written tabs back and report anything that disagrees.

        ONE batched read, after the writes, taken fresh rather than from the
        cache - a verification that trusts what we hoped we wrote is not a
        verification. `expected` is tab -> number of data rows the run wrote.
        An empty list means the sheet holds what was sent.
        """
        tabs = [t for t in expected if t in TABS]
        if not tabs:
            return []
        got = self._read(
            "a read-back of %d written tab(s)" % len(tabs),
            lambda: self.book.values_batch_get(
                [grid_range(t) for t in tabs], params={"majorDimension": "ROWS"}))
        blocks = got.get("valueRanges") or []
        problems = []
        for tab, block in zip(tabs, blocks):
            grid = [list(row) for row in (block.get("values") or [])]
            self._grid[tab] = grid
            self.stale.discard(tab)
            live = max(0, len(grid) - (FIRST_DATA_ROW - 1))
            if live != expected[tab]:
                problems.append(
                    "%s holds %d data row(s), %d were written"
                    % (tab, live, expected[tab]))
        return problems

    def set_filter_criteria(self, tab: str, keep: dict) -> None:
        """Re-save the tab's filter over the same range, with `keep` only.

        setBasicFilter replaces the criteria and leaves the filter's range, the
        tab's formatting and its data untouched. It also makes Google
        re-evaluate which rows are hidden, which is the point.
        """
        sheet = self._sheet(tab)
        current = sheet.get("basicFilter") or {}
        body = {"range": current.get("range") or {
            "sheetId": sheet["properties"]["sheetId"]}}
        if keep:
            body["criteria"] = {str(col): {"hiddenValues": values}
                                for col, values in keep.items()}
        self._write("a filter rewrite on %r" % tab,
                    lambda: self.book.batch_update(
                        {"requests": [{"setBasicFilter": {"filter": body}}]}))

    def last_row(self, tab: str) -> int:
        """The last row holding anything, so a shorter write clears the rest.

        A hardcoded guess here is how stale rows survive: the tab was built
        once with 42 rows, a later run wrote 16, and whatever the guess missed
        stayed behind looking like today's data. Ask the sheet instead.

        It used to ask with `worksheet(tab).get_all_values()`, which is TWO
        requests - gspread fetches the workbook metadata to resolve the tab,
        then reads the grid - repeated for every tab. Now the answer comes
        from the one batched read `prefetch` already made.
        """
        return len(self._rows(tab))


#: Where the shared credential helper lives. One module, one place to change.
SHARED_CRED_MODULE = (Path.home() / "Peries-EOD-Validation-Team-Configurable"
                      / "automation")


def open_api(key_file=None, spreadsheet_id: str = SPREADSHEET_ID, *, log=None):
    """The best credential available, preferring a dedicated key.

    1. a service-account key written for this project, if one exists;
    2. otherwise this PC's existing shared Google credential.

    A dedicated key always wins, so dropping one in later migrates this project
    onto its own identity with no code change. Nothing here creates or copies a
    spreadsheet, and no credential value is read, logged or returned.
    """
    if key_file is not None and Path(key_file).is_file():
        return GoogleSheets(key_file, spreadsheet_id)

    if str(SHARED_CRED_MODULE) not in sys.path:
        sys.path.insert(0, str(SHARED_CRED_MODULE))
    import google_credentials as gc                            # noqa: PLC0415

    # allow_browser stays False: an unattended 11:30 job must never block on a
    # consent screen nobody is there to click.
    #
    # This is the branch that runs in production, and it is the one that shares
    # its 60-reads-a-minute with every other Sheets job on this PC, so it gets
    # the quota discipline. A dedicated service-account key would have its own
    # bucket; minting one needs authorisation this code does not have.
    return GspreadSheets(gc.authorize(), spreadsheet_id, log=log)


class GoogleSheets:
    """The real API. Needs a service-account key; see docs/SHEETS_AUTH.md.

    Deliberately thin: everything that can be got wrong is in the pure helpers
    above, which are tested without credentials.
    """

    SCOPES = ("https://www.googleapis.com/auth/spreadsheets",)

    def __init__(self, key_file, spreadsheet_id: str = SPREADSHEET_ID):
        from google.oauth2.service_account import Credentials      # noqa: PLC0415
        from googleapiclient.discovery import build                # noqa: PLC0415

        creds = Credentials.from_service_account_file(
            str(key_file), scopes=list(self.SCOPES))
        self._values = build("sheets", "v4", credentials=creds,
                             cache_discovery=False).spreadsheets().values()
        self.spreadsheet_id = spreadsheet_id

    def values_update(self, a1_range: str, values: list[list]) -> dict:
        return self._values.update(
            spreadsheetId=self.spreadsheet_id, range=a1_range,
            valueInputOption="RAW", body={"values": values}).execute()

    def values_clear(self, a1_range: str) -> dict:
        return self._values.clear(
            spreadsheetId=self.spreadsheet_id, range=a1_range, body={}).execute()
