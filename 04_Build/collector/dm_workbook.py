"""The shape of the Digital Marketing reporting workbook.

Eight tabs, named and ordered here once, so that the dry run, the creation
step and the health check cannot disagree about what the workbook is. The
layout is the Team 18 layout reused - the same banner rows, the same
`Daily Archive Index`, the same append-only `Late Arrival Reconciliation`
- because that layout has been read by a lead every working day since
2026-11-16 and a second format would be a second thing to maintain.

Where DM differs from Team 18, and why
--------------------------------------
* `09-00 Assignment QA` keeps its fifteen approved column headings. Those
  headings are a published contract on the Team 18 tab and a DM tab that
  spelled them differently could not be read by the same eye. The 09:00 in
  the heading is the CHECKPOINT's name, not a claim about DM's cutoff,
  which is `PROPOSED` and contradicted by DM's own arrival pattern; the
  banner row carries the cutoff actually used.
* `Today's Assignments` gains two columns, `Post Class` and
  `Class Decided By`. DM boards carry a large share of process notices -
  the EOD alarm, sheet-fault notices - and `collector.dm_sources` classifies
  them rather than counting them. A row that was not counted is still
  shown, with the `created_by` that decided it, so every call can be
  checked and overturned. Nothing is dropped silently.
* `Source Health` is a tab in its own right rather than a note row,
  because DM has sixteen sheet sources instead of five and two of them
  were mid-refresh at the time of the first probe. Which sources answered
  is a daily question for DM in a way it is not for Team 18.

Nothing here writes anything
----------------------------
This module is a description. `collector.workbook_guard` decides whether a
given workbook may be written at all, and the runner decides whether this
run writes.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import dm_queue as dq

#: Row the banner occupies on every reporting tab, as Team 18 has it.
R_TITLE = 1
R_NOTE = 2
R_HEADER = 3
R_DATA = 4


@dataclass(frozen=True)
class TabSpec:
    title: str
    headers: tuple[str, ...]
    #: What this tab is for, in the words that go in its note row.
    purpose: str
    #: True when the tab keeps every work date instead of being cleared
    #: and copied to a dated archive tab.
    append_only: bool = False
    #: True when the tab is built from the task database, so the source
    #: gate must HOLD it rather than clear it when the database is down.
    db_derived: bool = False
    #: True when a HUMAN types into this tab. A checkpoint reads it and
    #: must never write it - the Team 18 runner has the same rule about
    #: its own queue tab, and it is the reason a lead can trust that what
    #: she typed this morning is still what she typed.
    is_input: bool = False


#: The fifteen approved Assignment QA columns, identical to Team 18's and
#: in the same order. `New By 09:00`, `Updates Verified by 09:00` and
#: `Minutes After 09:00` name the CHECKPOINT, not the clock; see the
#: module docstring.
#:
#: These fifteen are a published contract and are never edited here. DM's
#: own columns are APPENDED after them (`QA_EXTRA_HEADERS`), so a reader
#: who knows the Team 18 tab finds the first fifteen exactly where they
#: expect and meets the new ones at the right-hand end.
QA_HEADERS_APPROVED = (
    "Work Date", "Snapshot At", "Employee", "Staff ID",
    "Total Tasks in Scope", "New Assignments Today", "Open Actionable Tasks",
    "Overdue Tasks", "Completed Rows", "Escalated To Them",
    "Highest Priority", "Work on First Task ID", "Updates Verified by 09:00",
    "Feed Health", "Assignment QA Result",
)

#: The two Digital Marketing additions, and the reason they exist.
#:
#: A 09:00 checkpoint counts what is there. Saying that the count is
#: SHORT needs a second number - what was expected - and no source
#: supplies one for DM. So these two columns exist to print
#: `NOT_VERIFIABLE` honestly rather than to leave a reader inferring that
#: an unstated expectation was met. `collector.dm_expectation` fills
#: them, and fills them with the string, not a zero.
QA_EXTRA_HEADERS = (
    "Expected By 09:00", "Missing At 09:00",
)

QA_HEADERS = QA_HEADERS_APPROVED + QA_EXTRA_HEADERS

TODAY_HEADERS = (
    "Work Date", "Snapshot At", "Employee", "Staff ID", "BP Ref",
    "Priority", "Task", "Created At", "Due", "PostgreSQL Status",
    "Employee Sheet Visibility", "Verification Result",
    "Post Class", "Class Decided By", "Source",
    # Requirement A. `Arrival` is AT_OR_BEFORE_CUTOFF / LATE_ARRIVAL /
    # NOT_VERIFIABLE_NO_CREATED_AT, and `Employee Concern` is NO for
    # every late arrival unless a verified schedule says the work was
    # owed by the cutoff. A DM bot publishing at 13:00 is not a person
    # being late.
    "Arrival", "Minutes After Cutoff", "Employee Concern",
)

UPDATES_HEADERS = (
    "Work Date", "Collected At", "Employee", "Staff ID", "BP Ref",
    "Employee Update (col A)", "Employee Note (col J)",
    "Proof Link Present (col K)", "Evidence State", "Update Time Verifiable",
)

EOD_HEADERS = (
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
)

LATE_HEADERS = (
    "Arrival ID", "Work Date", "Employee", "Staff ID", "BP Ref",
    "Created At", "Minutes After 09:00", "Delivery State", "Notes",
)

ESC_HEADERS = (
    "Escalation ID", "Work Date", "Trigger", "Task ID", "Employee", "Tier",
    "Recipient", "Reason", "State", "Created At", "Acknowledged At",
    "Resolved At", "Blocker",
)

ARCHIVE_HEADERS = (
    "Run Key", "Work Date", "Checkpoint", "Generated At", "Tasks",
    "Updates", "People", "Status", "Notes",
)

HEALTH_HEADERS = (
    "Work Date", "Checked At", "Source", "Scope", "State", "Last Good Read",
    "Detail",
)


#: The tabs, in the order a reader meets them. The Central Task Queue
#: comes FIRST because it is the only one a human types into: a lead
#: opening the workbook should land on their own job, not on a report.
TABS: tuple[TabSpec, ...] = (
    TabSpec(dq.TAB_TITLE, dq.HEADINGS,
            "Where Muguntha, Sathees or someone acting on MD's authority "
            "types a task for one of the sixteen. An INPUT tab: the "
            "checkpoints read it and never write a word of it.",
            is_input=True),
    TabSpec("09-00 Assignment QA", QA_HEADERS,
            "One row per employee: what they were given, and whether the "
            "morning reading could be evidenced.",
            db_derived=True),
    TabSpec("Today's Assignments", TODAY_HEADERS,
            "Every post created today for a roster member, from every "
            "assignment path, with the class that decided whether it "
            "counted as work.",
            db_derived=True),
    TabSpec("Employee Task Updates", UPDATES_HEADERS,
            "Columns A, J and K from the employees' own My Work sheets. A "
            "proof link is reported as provided, never as checked."),
    TabSpec("15-00 EOD Validation", EOD_HEADERS,
            "The 15:00 outcome per employee over the same task set.",
            db_derived=True),
    TabSpec("Late Arrival Reconciliation", LATE_HEADERS,
            "Tasks that arrived after the morning cutoff. A late task "
            "never rewrites the morning snapshot.",
            append_only=True, db_derived=True),
    TabSpec("Escalation History", ESC_HEADERS,
            "What would have been escalated, and to whom. Nothing is "
            "transmitted: send_enabled is false for Digital Marketing.",
            append_only=True),
    TabSpec("Daily Archive Index", ARCHIVE_HEADERS,
            "One append-only row per run key. The proof that a checkpoint "
            "happened.",
            append_only=True),
    TabSpec("Source Health", HEALTH_HEADERS,
            "Which of the sixteen sheets and which database reads "
            "answered, and when each last did.",
            append_only=True),
)

TAB_TITLES: tuple[str, ...] = tuple(t.title for t in TABS)

#: The tabs a database failure must HOLD rather than clear, by name. The
#: 2026-11-18 incident is what this list is for: a source that did not
#: answer has no rows, and no rows is not zero rows.
DB_DERIVED_TABS: tuple[str, ...] = tuple(
    t.title for t in TABS if t.db_derived)

#: The tabs that keep every work date and must never be cleared.
APPEND_ONLY_TABS: tuple[str, ...] = tuple(
    t.title for t in TABS if t.append_only)

#: The tabs a checkpoint must NEVER write. One entry today, and it is the
#: queue: a run that rewrote it would overwrite whatever the lead typed
#: between the two checkpoints.
INPUT_TABS: tuple[str, ...] = tuple(t.title for t in TABS if t.is_input)

#: Every tab a checkpoint MAY write.
WRITABLE_TABS: tuple[str, ...] = tuple(
    t.title for t in TABS if not t.is_input)


def spec(title: str) -> TabSpec:
    for tab in TABS:
        if tab.title == title:
            return tab
    raise KeyError(
        f"{title!r} is not a Digital Marketing reporting tab; "
        f"configured: {', '.join(TAB_TITLES)}")


def note_row(cutoff_label: str, cutoff_state: str) -> str:
    """The note row every DM tab carries, with the cutoff it used.

    `cutoff_state` is `VERIFIED` or `PROPOSED`, and it is printed. A tab
    that shows a 09:00 figure without saying that 09:00 is unconfirmed for
    this team invites the reader to trust a number nobody approved.
    """
    return (
        f"NOT VERIFIED. Read from the sixteen Digital Marketing My Work "
        f"sheets and from staging_ai, read-only. Cutoff {cutoff_label} "
        f"({cutoff_state}). A source failure is never a finding about an "
        f"employee. The feed carries no per-task update time, so no update "
        f"is counted as made before the cutoff. A proof link is reported as "
        f"provided, never as checked. Process notices are shown with their "
        f"class and are not counted as assignments. No score, PASS or FAIL "
        f"is issued.")
