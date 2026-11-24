"""Adding the three-source columns to the four live Utharsika tabs.

Additive only. The migration appends columns to the right-hand end of
four tabs and widens two grids to fit them. It writes no data row, moves
no existing column, and deletes nothing.

What is at stake
----------------
These are the live tabs. As at 2026-11-24 they hold:

    09-00 Assignment QA      30 data rows, work dates 17-24 Nov
    Today's Assignments       7 data rows
    15-00 EOD Validation     20 data rows, 17-20 Nov
    Escalation History      652 data rows, 17-23 Nov

The 652 escalation rows are the most valuable thing in the workbook and
the least replaceable. So the migration touches **row 4 only** - the
header row - plus the grid's column count. Every existing value in rows
5 and below keeps its column, because nothing before the append point
moves.

Why append and never insert
---------------------------
`style_team18_workbook.py` keys every formatting rule on the header
TEXT, and the archiver copies a tab by range. Inserting a column in the
middle would shift every value after it one place right while the
headers above them stayed put - each row still looking plausible, every
figure attached to the wrong label. Appending cannot do that: columns
1..N are untouched by definition.

Two grids need widening
-----------------------
`Today's Assignments` has 20 columns and uses 16; `15-00 EOD
Validation` has 26 and uses 23. Both need more room, so the migration
appends columns to the grid first. `appendDimension` adds empty columns
at the right-hand end and cannot displace data.

Reversibility
-------------
Each step has an inverse, listed in `rollback_plan()`. The honest
caveat: deleting a column deletes whatever is in it, so a rollback after
data has been written loses that data - which is why the verified
backup is taken first and why `--apply` refuses without one.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import three_source_report as tsr

#: The live tabs' header row. The whole workbook uses a four-row banner.
HEADER_ROW = 4

#: What each tab gains. Appended in this order, after whatever it has.
#:
#: Named here rather than derived, because these go onto tabs a lead
#: already reads and each one had to be justified against the columns
#: already there.
ADDITIONS: dict = {
    "09-00 Assignment QA": (
        # The three indicators the brief asks for, each with its count,
        # then the three healths kept apart so one dead source cannot
        # blank the other two, then how the reading was obtained.
        "My Work - Assigned by 09:00",
        "My Work Count",
        "Central Queue - Published by 09:00",
        "Central Queue Count",
        "PH Register - Registered by 09:00",
        "PH Register Count",
        "My Work Health",
        "Central Queue Health",
        "PH Register Health",
        "Snapshot Basis",
    ),
    "Today's Assignments": (
        "Source",
        "Source Type",
        "Canonical Task Key",
        "Queue Task ID",
        "PH Register Row ID",
        "Proof State",
        "Reconciliation",
        "Source Health",
    ),
    # The fourteen from the report spec, so the staging tab and the live
    # tab cannot drift apart.
    "15-00 EOD Validation": tuple(tsr.EOD_EXTRA_14),
    "Escalation History": (
        "Source",
        "Source Task Reference",
        "About",
        "Source Health",
    ),
}

#: What each tab holds today, read live 2026-11-24. The migration
#: asserts these before it changes anything: a tab that has moved on
#: since is a tab this plan was not written for.
EXPECTED_WIDTH: dict = {
    "09-00 Assignment QA": 15,
    "Today's Assignments": 16,
    "15-00 EOD Validation": 23,
    "Escalation History": 18,
}

EXPECTED_GRID: dict = {
    "09-00 Assignment QA": 26,
    "Today's Assignments": 20,
    "15-00 EOD Validation": 26,
    "Escalation History": 26,
}


class MigrationError(RuntimeError):
    """The workbook is not in the state this plan was written for."""


@dataclass
class TabPlan:
    title: str
    sheet_id: int
    current_headers: tuple
    additions: tuple
    grid_columns: int

    @property
    def final_headers(self) -> tuple:
        return tuple(self.current_headers) + tuple(self.additions)

    @property
    def needs_widening(self) -> bool:
        return len(self.final_headers) > self.grid_columns

    @property
    def columns_to_add(self) -> int:
        return max(0, len(self.final_headers) - self.grid_columns)

    @property
    def first_new_column(self) -> int:
        """1-based index of the first appended column."""
        return len(self.current_headers) + 1

    @property
    def already_migrated(self) -> bool:
        tail = tuple(self.current_headers[-len(self.additions):]) \
            if len(self.current_headers) >= len(self.additions) else ()
        return tail == tuple(self.additions)


@dataclass
class Plan:
    tabs: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def is_noop(self) -> bool:
        return all(t.already_migrated for t in self.tabs)


def build_plan(live: dict) -> Plan:
    """`live` is `{title: {sheet_id, headers, grid_columns}}`.

    Raises rather than adapting when a tab is not the shape this plan
    was written against. A migration that adjusts itself to an
    unexpected layout is a migration nobody reviewed.
    """
    plan = Plan()
    for title, additions in ADDITIONS.items():
        info = live.get(title)
        if info is None:
            raise MigrationError(
                f"the live workbook has no {title!r} tab. This migration "
                f"edits four existing tabs and creates none.")
        headers = tuple(h for h in info["headers"] if str(h).strip())
        tab = TabPlan(title=title, sheet_id=info["sheet_id"],
                      current_headers=headers, additions=additions,
                      grid_columns=info["grid_columns"])

        if tab.already_migrated:
            plan.tabs.append(tab)
            plan.warnings.append(
                f"{title}: already migrated; nothing to do")
            continue

        expected = EXPECTED_WIDTH[title]
        if len(headers) != expected:
            raise MigrationError(
                f"{title} has {len(headers)} headers; this plan was "
                f"written for {expected}. Something has changed the tab "
                f"since 2026-11-24 and the plan must be re-checked "
                f"rather than applied. Current tail: "
                f"{list(headers[-3:])}")
        if any(a in headers for a in additions):
            clash = [a for a in additions if a in headers]
            raise MigrationError(
                f"{title} already has {clash}, but not as its final "
                f"columns. Appending would create a duplicate heading "
                f"and `style_team18_workbook` keys on heading text.")
        plan.tabs.append(tab)
    return plan


def requests_for(plan: Plan) -> list:
    """The batchUpdate requests. Grid widening only; no value writes."""
    out = []
    for tab in plan.tabs:
        if tab.already_migrated or not tab.needs_widening:
            continue
        out.append({"appendDimension": {
            "sheetId": tab.sheet_id,
            "dimension": "COLUMNS",
            "length": tab.columns_to_add}})
    return out


def header_writes(plan: Plan) -> list:
    """`[(title, a1_range, [values])]` — the header cells only.

    Writes ONLY the appended cells, starting at `first_new_column`.
    Nothing before it is in range, so no existing heading can be
    overwritten even if this is run twice.
    """
    out = []
    for tab in plan.tabs:
        if tab.already_migrated:
            continue
        start = tab.first_new_column
        end = start + len(tab.additions) - 1
        rng = (f"{_a1(tab.title)}!{_col(start)}{HEADER_ROW}:"
               f"{_col(end)}{HEADER_ROW}")
        out.append((tab.title, rng, [list(tab.additions)]))
    return out


def verify(plan: Plan, after: dict) -> tuple[bool, list]:
    """Did the migration land? `after` is a fresh live reading."""
    problems = []
    for tab in plan.tabs:
        info = after.get(tab.title)
        if info is None:
            problems.append(f"{tab.title}: missing after migration")
            continue
        headers = tuple(h for h in info["headers"] if str(h).strip())

        # The original columns come FIRST, before the generic width
        # check. A displaced original column is the serious failure -
        # every value in those rows now sits under the wrong heading -
        # and reporting it as "expected 22 headers, found 22" would
        # bury the one thing somebody must act on.
        moved = None
        for i, h in enumerate(tab.current_headers):
            if i >= len(headers) or headers[i] != h:
                moved = (i, h, headers[i] if i < len(headers) else None)
                break
        if moved is not None:
            i, was, now = moved
            problems.append(
                f"{tab.title}: original column {i + 1} was {was!r} and "
                f"is now {now!r}. An existing column moved, which this "
                f"migration must never do. Every data row in that tab "
                f"now reads against the wrong heading - restore from "
                f"the backup rather than patching the header.")
            continue

        if headers != tab.final_headers:
            missing = [h for h in tab.final_headers if h not in headers]
            problems.append(
                f"{tab.title}: expected {len(tab.final_headers)} "
                f"headers, found {len(headers)}"
                + (f"; missing {missing}" if missing else ""))
    return not problems, problems


def rollback_plan(plan: Plan) -> list:
    """How to undo each step, and what undoing costs."""
    steps = []
    for tab in plan.tabs:
        if tab.already_migrated:
            continue
        start = tab.first_new_column
        steps.append(
            f"{tab.title}: clear {_col(start)}{HEADER_ROW}:"
            f"{_col(start + len(tab.additions) - 1)}{HEADER_ROW} "
            f"(the appended headings). Columns 1-"
            f"{len(tab.current_headers)} are untouched by the migration "
            f"and need no rollback.")
        if tab.needs_widening:
            steps.append(
                f"{tab.title}: optionally delete the "
                f"{tab.columns_to_add} appended grid column(s). NOT "
                f"required - empty columns are harmless - and DELETING "
                f"A COLUMN DELETES WHAT IS IN IT, so do this only "
                f"before any report has written to them.")
    steps.append(
        "Full restore: the verified backup recorded in "
        "~/.eod_secrets/team18_backups.json holds every value from "
        "before the migration. Restore it with valueInputOption "
        "USER_ENTERED so copied formulas become formulas again.")
    return steps


def _col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _a1(title: str) -> str:
    return "'" + title.replace("'", "''") + "'"
