"""The DM workbook is the Team 18 workbook, for a different team.

The project owner asked for the two workbooks to match. "Match" is not a
feeling, so it is pinned here as facts that fail when they drift:

* the banner is four rows, and `HEADER_ROW` in the styler agrees;
* every DM tab's columns BEGIN with the Team 18 tab's columns, in the
  Team 18 order, spelled the Team 18 way;
* every DM addition is APPENDED, never inserted;
* the frozen-column counts are the Team 18 counts.

The Team 18 column lists below were read from the live Utharsika
workbook on 2026-11-23. They are duplicated here deliberately: a test
that imported them from the same module it is checking would pass no
matter what either said.
"""

from __future__ import annotations

import pytest

from collector import dm_queue as dq
from collector import dm_workbook as dw

# --- read live from the Utharsika workbook, 2026-11-23 --------------------

T18_QUEUE = (
    "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields", "Missing", "Objective",
    "Objective How", "Value £/week", "Task Source",
)
T18_QA = (
    "Work Date", "Snapshot At", "Employee", "Staff ID",
    "Total Tasks in Scope", "New Assignments Today", "Open Actionable Tasks",
    "Overdue Tasks", "Completed Rows", "Escalated To Them",
    "Highest Priority", "Work on First Task ID", "Updates Verified by 09:00",
    "Feed Health", "Assignment QA Result",
)
T18_TODAY = (
    "Work Date", "Assigned At", "Actual Collected At", "Employee",
    "Staff ID", "BP Task ID", "Task Title / Description", "Priority",
    "Deadline", "Assignment Source", "Assigned By", "Attribution",
    "Publisher / Created By", "PostgreSQL Status",
    "Employee Sheet Visibility", "Verification Result",
)
T18_UPDATES = (
    "Work Date", "Collected At", "Employee", "Staff ID", "BP Task ID",
    "Task Title / Description", "Status (col A)", "Status Read As",
    "Work Notes (col J)", "Proof Link (col K)", "Evidence State",
    "Update Time", "Source Row", "Feed Health",
)
T18_EOD = (
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
)
T18_LATE = (
    "Arrival ID", "Work Date", "Detected At", "Employee", "Staff ID",
    "Queue Task ID", "BP Ref", "Task Title / Description", "Priority",
    "Assigned At", "Minutes After 09:00", "At 09:00 Checkpoint",
    "PostgreSQL Status", "Employee Sheet Visibility", "Sheet Row",
    "Reconciliation", "Note",
)
T18_ESC = (
    "Escalation ID", "Work Date", "Trigger", "Task ID", "Employee", "Tier",
    "Recipient", "Reason", "State", "Created At", "Acknowledged At",
    "Resolved At", "Blocker", "Employee Completion Review",
    "Proof Verified", "Reviewed By", "Reviewed At", "Review Note",
)
T18_ARCHIVE = (
    "Run Key", "Work Date", "Checkpoint", "Generated At", "Tasks",
    "Updates", "People", "Status", "Notes",
)
T18_LINKS = (
    "Employee Name", "Staff ID", "Team", "My Work Sheet Link",
    "Access / Verification Status", "Last Verified At",
)

#: Read from the live Team 18 `Publish Requests` tab, and identical to
#: `PRQ_COLUMNS` in the Apps Script that appends to it.
T18_REQUESTS = (
    "Request ID", "Task ID", "Requested By", "Requested At", "State",
    "Attempts", "BP Ref", "Processed At", "Worker Run", "Detail",
)

#: DM tab -> the Team 18 columns it must begin with.
PARITY = {
    "Publish Requests": T18_REQUESTS,
    "Central Task Queue": T18_QUEUE,
    "09-00 Assignment QA": T18_QA,
    "Today's Assignments": T18_TODAY,
    "Employee Task Updates": T18_UPDATES,
    "15-00 EOD Validation": T18_EOD,
    "Late Arrival Reconciliation": T18_LATE,
    "Escalation History": T18_ESC,
    "Daily Archive Index": T18_ARCHIVE,
    "DM Sheet Links": T18_LINKS,
}

#: Frozen columns, read from the Team 18 tab of the same name.
T18_FROZEN = {
    "Central Task Queue": 0,
    "09-00 Assignment QA": 4,
    "Escalation History": 5,
    "15-00 EOD Validation": 5,
    "Today's Assignments": 6,
    "Employee Task Updates": 5,
}


# ---------------------------------------------------------------------------
# The banner
# ---------------------------------------------------------------------------

def test_the_banner_is_four_rows_like_team18():
    assert (dw.R_TITLE, dw.R_NOTE, dw.R_SPACER, dw.R_HEADER, dw.R_DATA) == \
        (1, 2, 3, 4, 5)


def test_the_styler_agrees_about_which_row_the_header_is_on():
    """`style_team18_workbook` keys every rule on the text it reads from
    `HEADER_ROW`. A DM workbook whose header sat on row 3 would get no
    width, no wrap and no conditional formatting at all - which is
    exactly what happened before this was pinned."""
    import automation.style_team18_workbook as styler
    assert styler.HEADER_ROW == dw.R_HEADER
    assert styler.FIRST_DATA_ROW == dw.R_DATA


# ---------------------------------------------------------------------------
# Column parity
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("title", sorted(PARITY))
def test_dm_columns_begin_with_the_team18_columns(title):
    # DM must begin with the Team 18 columns, in order and spelled the
    # same, or the shared styler loses them. A column DM has dropped is
    # allowed only if it is DECLARED in QA_REMOVED_FROM_TEAM18 - that
    # list is the whole point: a quiet deletion and a deliberate one look
    # identical in the headers alone.
    removed = set(getattr(dw, "QA_REMOVED_FROM_TEAM18", ()))
    t18 = [h for h in PARITY[title] if h not in removed]
    mine = dw.spec(title).headers
    assert list(mine[:len(t18)]) == t18, (
        f"{title}: DM must begin with the Team 18 columns it still "
        f"carries, in order and spelled the same")


@pytest.mark.parametrize("title", sorted(PARITY))
def test_every_dm_addition_is_appended_never_inserted(title):
    """An inserted column shifts every Team 18 column after it."""
    t18 = PARITY[title]
    mine = dw.spec(title).headers
    extras = mine[len(t18):]
    assert set(extras).isdisjoint(t18)
    assert len(mine) == len(t18) + len(extras)


def test_the_additions_are_these_and_no_others():
    """Each one is listed so a new column has to be justified here."""
    # Measured against the Team 18 columns DM STILL CARRIES, not against
    # Team 18's full list: a removed column would otherwise shift the
    # slice and swallow the first genuine addition.
    removed = set(getattr(dw, "QA_REMOVED_FROM_TEAM18", ()))
    extras = {}
    for t in dw.TABS:
        if t.title not in PARITY:
            continue
        kept = [h for h in PARITY[t.title] if h not in removed]
        extras[t.title] = tuple(t.headers[len(kept):])
    assert extras == {
        "Central Task Queue": ("Authority Ref",),
        # `Held / Never Delivered` justification: gate-held posts had no
        # column, so they were counted as assignments AND as completions.
        # The first live run reported 59 new assignments and 59 completed
        # for an employee delivered none of them. Excluding them without
        # showing them would hide the delivery failure instead.
        # `Expected By 09:00` and `Missing At 09:00` were removed on
        # 2026-11-26: nothing records what a DM employee was due to
        # receive, so both could only ever read NOT_VERIFIABLE.
        # `Held / Never Delivered` so a gate-held task is visible instead
        # of being counted as an assignment; `Due Today` / `Due Later` so
        # a morning reading shows what is landing, not only what is late.
        "09-00 Assignment QA": ("Held / Never Delivered", "Due Today",
                                "Due Later"),
        "Today's Assignments": ("Post Class", "Class Decided By", "Arrival",
                                "Minutes After Cutoff", "Employee Concern"),
        "Employee Task Updates": (),
        # Justification: Digital Marketing people file their EOD in the DM
        # Dashboard, not on a My Work sheet, so Team 18's twenty-three
        # columns describe only half of a DM employee's day. These nine
        # carry the DM Dashboard half, and they are kept as separate
        # columns - never folded into the My Work ones - because on
        # 2026-11-24 the Dashboard held 10 submitted reports while the My
        # Work EOD system rated four of those same people MISSING.
        # `Reported Hours` and `Calculated Hours` are two columns because a
        # disagreement between what the employee stated and what their task
        # durations sum to is a finding, and one column could not show it.
        # Nothing. It carries EXACTLY the Team 18 columns again, on the
        # project owner's instruction of 2026-11-26: the nine DM
        # Dashboard columns that used to sit on the right moved to the
        # two tabs that exist for the Dashboard side.
        "15-00 EOD Validation": (),
        "Late Arrival Reconciliation": ("Employee Concern",),
        "Escalation History": (),
        "Daily Archive Index": (),
        "DM Sheet Links": (),
        "Publish Requests": (),
    }


def test_source_health_is_the_only_tab_team18_does_not_have():
    """`Publish Requests` IS a Team 18 tab - it is the request queue the
    Apps Script appends to and the Python worker drains - so it belongs
    in the parity set, not in the extras."""
    # Two DM-only tabs now. The readable task-wise report has no Team 18
    # counterpart either: Team 18's leads read the 23-column tab directly,
    # while DM's EOD lives in a second system, so DM needs the join spelled
    # out task by task.
    assert set(dw.TAB_TITLES) - set(PARITY) == {
        "Source Health", "DM Task vs EOD Validation Report",
        "dm_dashboard", "DM EOD Summary"}


def test_the_tab_order_is_the_team18_order():
    """A lead who knows one workbook finds the tabs in the same places.

    Positions 1-10 are the Team 18 strip exactly, including `Publish
    Requests` at 10. `Source Health` is appended at 11 because Team 18
    has no counterpart for it - DM reads sixteen sheets to Team 18's
    five, so which sources answered is a daily question here.
    """
    # `EOD Summary` and `dm_dashboard` sit at 5 and 6, immediately after
    # `15-00 EOD Validation`, on the project owner's instruction of
    # 2026-11-26. They are read together and a reader should not have to
    # cross the workbook to compare them.
    #
    # They are TWO tabs, not one, because they hold two different things
    # that no single source can reconcile: `EOD Summary` is the work the
    # bot assigned through My Work, `dm_dashboard` is what the employee
    # reported in the DM Dashboard that evening. The DM Dashboard has no
    # task table - one row holds the whole markdown - so neither can
    # confirm the other. Carrying both on one tab, interleaved with
    # summary rows, is what made it unreadable.
    assert dw.TAB_TITLES == (
        "Central Task Queue", "09-00 Assignment QA", "Escalation History",
        "15-00 EOD Validation", "DM EOD Summary", "dm_dashboard",
        "Daily Archive Index",
        "Today's Assignments", "Employee Task Updates", "DM Sheet Links",
        "Late Arrival Reconciliation", "Publish Requests", "Source Health",
        "DM Task vs EOD Validation Report")


# ---------------------------------------------------------------------------
# Frozen columns
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("title, frozen", sorted(T18_FROZEN.items()))
def test_frozen_columns_match_team18(title, frozen):
    assert dw.spec(title).frozen_columns == frozen


# ---------------------------------------------------------------------------
# The queue
# ---------------------------------------------------------------------------

def test_the_queue_keeps_the_team18_spelling_of_the_bp_column():
    """Team 18 heads it `BP Ref (Phase 2)`. Phase 2 is a Team 18
    milestone and a tidier caption would be an improvement - but the
    styler keys on the text, and a shared styler is worth more."""
    assert dq.HEADINGS[1] == "BP Ref (Phase 2)"


def test_the_queue_still_carries_all_twelve_required_fields():
    dq.assert_contract()


def test_the_band_strip_covers_every_queue_column_once():
    covered = []
    for _band, start, end in dq.band_spans():
        covered.extend(range(start, end + 1))
    assert covered == list(range(len(dq.COLUMNS)))


# ---------------------------------------------------------------------------
# `Publish Requests` is an interface, not a report
# ---------------------------------------------------------------------------

def test_the_request_tab_has_its_header_on_row_one():
    """Team 18's `Publish Requests` reads: headers on row 1, data from
    row 2, `frozenRowCount` 1. It is not a report with a banner - it is
    an INTERFACE. The Apps Script writes that header row and appends
    below it; the Python worker reads the same row to find its columns;
    and `publish_requests.HEARTBEAT_CELL` is `L1`.

    Giving it the four-row reporting banner put the headers on row 4 and
    the workbook title in L1, and the worker refused the tab outright:

        blocked: the 'Publish Requests' tab is missing column(s):
        Request ID, Task ID, ... Refusing to guess their position.

    which was the right refusal to a tab shaped wrongly.
    """
    spec = dw.spec("Publish Requests")
    assert spec.header_row == 1
    assert spec.first_data_row == 2
    assert spec.has_banner is False


#: The two tabs whose header is row 1, each for its own reason.
#: `Publish Requests` is read by a program, which needs columns in row
#: 1. `DM EOD Summary` matches Team 18's own `EOD Summary`, whose header
#: is on row 1 and which carries no banner - read from the live Team 18
#: workbook on 2026-11-26, not assumed.
NO_BANNER = ("Publish Requests", "DM EOD Summary")


def test_every_other_tab_keeps_the_four_row_banner():
    for tab in dw.TABS:
        if tab.title in NO_BANNER:
            continue
        assert tab.header_row == dw.R_HEADER, tab.title
        assert tab.has_banner is True, tab.title


def test_a_tab_without_a_banner_gets_only_its_header_row():
    """No title, no note, no spacer - a program reading row 1 for its
    columns must find columns there."""
    rows = dw.banner(dw.spec("Publish Requests"), work_date="2026-11-23",
                     cutoff_label="09:00", cutoff_state="APPROVED")
    assert len(rows) == 1
    assert rows[0] == list(dw.spec("Publish Requests").headers)


def test_the_heartbeat_cell_is_not_inside_a_banner():
    """`publish_requests.HEARTBEAT_CELL` is L1. On a tab with a banner,
    L1 is part of the merged title row."""
    from collector import publish_requests as pr
    assert pr.HEARTBEAT_CELL == "L1"
    assert dw.spec("Publish Requests").header_row == 1, (
        "L1 would be inside the title row of a tab with a banner")


def test_the_request_columns_are_the_apps_script_columns():
    """The Apps Script creates the row, so its PRQ_COLUMNS decides the
    shape and the Python worker must agree with it."""
    import re
    from pathlib import Path
    gs = (Path(dw.__file__).resolve().parents[2] / "09_Documentation"
          / "dm_queue_request.gs").read_text(encoding="utf-8")
    block = re.search(r"PRQ_COLUMNS = \[(.*?)\];", gs, re.S).group(1)
    names = tuple(m.group(1) for m in re.finditer(r"'([^']+)'", block))
    assert names == dw.spec("Publish Requests").headers

    from collector import publish_requests as pr
    assert tuple(pr.COLUMNS) == names, (
        "the Python worker and the Apps Script disagree about the "
        "request tab's columns")
