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
    t18 = PARITY[title]
    mine = dw.spec(title).headers
    assert mine[:len(t18)] == t18, (
        f"{title}: DM must begin with the Team 18 columns, in order and "
        f"spelled the same, or the shared styler loses them")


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
    extras = {t.title: tuple(t.headers[len(PARITY[t.title]):])
              for t in dw.TABS if t.title in PARITY}
    assert extras == {
        "Central Task Queue": ("Authority Ref",),
        "09-00 Assignment QA": ("Expected By 09:00", "Missing At 09:00"),
        "Today's Assignments": ("Post Class", "Class Decided By", "Arrival",
                                "Minutes After Cutoff", "Employee Concern"),
        "Employee Task Updates": (),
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
    assert set(dw.TAB_TITLES) - set(PARITY) == {"Source Health"}


def test_the_tab_order_is_the_team18_order():
    """A lead who knows one workbook finds the tabs in the same places.

    Positions 1-10 are the Team 18 strip exactly, including `Publish
    Requests` at 10. `Source Health` is appended at 11 because Team 18
    has no counterpart for it - DM reads sixteen sheets to Team 18's
    five, so which sources answered is a daily question here.
    """
    assert dw.TAB_TITLES == (
        "Central Task Queue", "09-00 Assignment QA", "Escalation History",
        "15-00 EOD Validation", "Daily Archive Index", "Today's Assignments",
        "Employee Task Updates", "DM Sheet Links",
        "Late Arrival Reconciliation", "Publish Requests", "Source Health")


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
