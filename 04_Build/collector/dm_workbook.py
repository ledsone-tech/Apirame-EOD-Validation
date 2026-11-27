"""The shape of the Digital Marketing reporting workbook.

**The Team 18 workbook is the specification.** Every column list below was
read from the live Utharsika workbook on 2026-11-23 and is reproduced
here in the same order with the same spelling, because a lead who has
learned one of these workbooks should be able to read the other without
being taught twice - and because `automation/style_team18_workbook.py`
keys every one of its rules on the HEADER TEXT. A heading spelled
differently here would silently lose its column width, its wrap, its
conditional formatting and its place in the frozen region.

The banner is four rows, not three
----------------------------------
Row 1 title, row 2 the NOT VERIFIED note, **row 3 deliberately blank**,
row 4 the header, row 5 the first data row. The blank row is not an
accident of layout: it is what lets the title and the note breathe
against a dark header bar, and the styler, the archiver and every
`--only` refresh all assume `HEADER_ROW = 4`. DM matched Team 18's three
-row banner at first and every tab came out one row short of the
formatting rules.

Where DM has columns Team 18 does not, and why
----------------------------------------------
Each addition is APPENDED at the right-hand end, never inserted, so the
first N columns of a DM tab are byte-for-byte the Team 18 tab:

* `09-00 Assignment QA` + `Expected By 09:00`, `Missing At 09:00` -
  Requirement A. Saying a count is SHORT needs a second number and no
  source supplies one, so these print `NOT_VERIFIABLE` rather than
  leaving a reader to infer that an unstated expectation was met.
* `Today's Assignments` + `Post Class`, `Class Decided By`, `Arrival`,
  `Minutes After Cutoff`, `Employee Concern` - DM boards carry a large
  share of process notices, and a late arrival is a statement about the
  clock. Both facts have to be visible on the row they describe.
* `Late Arrival Reconciliation` + `Employee Concern` - same reason.
* `Central Task Queue` + `Authority Ref` - MD has no staff account, so
  MD's authority is recorded beside the publisher who holds one.
* `Source Health` is a whole tab Team 18 does not have. DM reads sixteen
  sheets instead of five and two were mid-refresh on the first probe;
  which sources answered is a daily question here in a way it is not
  there.

`DM Sheet Links` is the counterpart of `Team 18 Sheet Links`, same six
columns, renamed only because the team is.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import dm_queue as dq

#: The banner, exactly as the Team 18 workbook has it. `HEADER_ROW = 4`
#: is also hard-coded in `automation/style_team18_workbook.py`; the two
#: must agree, and `test_dm_matches_team18_layout.py` checks that they do.
R_TITLE = 1
R_NOTE = 2
R_SPACER = 3
R_HEADER = 4
R_DATA = 5

#: How many rows a freshly created tab reserves.
ROWS_PER_TAB = 1000


@dataclass(frozen=True)
class TabSpec:
    title: str
    headers: tuple[str, ...]
    purpose: str
    #: Columns frozen alongside the four banner rows, copied from the
    #: Team 18 tab of the same name. 0 means none.
    frozen_columns: int = 0
    append_only: bool = False
    db_derived: bool = False
    #: A human types here; a checkpoint must never write it.
    is_input: bool = False
    #: True when the tab is a static reference rather than a report.
    is_reference: bool = False
    #: Which row the headers sit on. `R_HEADER` (4) for every tab a
    #: HUMAN reads, where the title and note rows above it say what the
    #: report is and when it was taken.
    #:
    #: `Publish Requests` is 1, because it is not a report - it is an
    #: INTERFACE between two programs. The Apps Script writes its header
    #: row and appends below it, the Python worker reads the same row to
    #: find its columns, and `publish_requests.HEARTBEAT_CELL` is `L1`.
    #: Giving it a reporting banner put the headers on row 4 and the
    #: workbook title in L1, so the worker refused the tab outright -
    #: "missing column(s) ... refusing to guess their position" - which
    #: was the right refusal to a tab I had shaped wrongly.
    header_row: int = R_HEADER

    @property
    def first_data_row(self) -> int:
        return self.header_row + 1

    @property
    def has_banner(self) -> bool:
        """A title and note row only make sense above a human report."""
        return self.header_row > 1


# ---------------------------------------------------------------------------
# The Team 18 column lists, read live 2026-11-23
# ---------------------------------------------------------------------------

#: The fifteen approved Assignment QA columns. A published contract.
QA_HEADERS_APPROVED = (
    "Work Date", "Snapshot At", "Employee", "Staff ID",
    "Total Tasks in Scope", "New Assignments Today", "Open Actionable Tasks",
    "Overdue Tasks", "Completed Rows", "Escalated To Them",
    "Highest Priority", "Work on First Task ID", "Updates Verified by 09:00",
    "Feed Health", "Assignment QA Result",
)
#: `Held / Never Delivered` appended 2026-11-26, and it is not cosmetic.
#:
#: Without it the gate-held posts had nowhere to go, so they were counted in
#: `Total Tasks in Scope`, `New Assignments Today` and `Completed Rows`. On
#: the first live run the pilot employee's row read 59 new assignments and
#: 59 completed, when all 59 carried `QUALITY_HOLD`, none had ever rendered
#: to her sheet, and the honest answer was 0 delivered. Excluding them
#: without showing them would have been the opposite error - the delivery
#: failure would have become invisible.
#: `Due Today` and `Due Later` appended 2026-11-26.
#:
#: The tab already carried `Overdue Tasks`, so a lead could see a backlog
#: but not what is landing. These two complete the picture a morning
#: reading is for: what is late, what is due today, what is coming.
#: Counted over what the employee is CARRYING, not over what arrived -
#: see `run_dm_checkpoint._qa_rows`.
QA_EXTRA_HEADERS = ("Held / Never Delivered", "Due Today", "Due Later")

#: Team 18 columns DM does NOT carry, removed 2026-11-26 on the project
#: owner's instruction. Declared rather than silently dropped, so the
#: parity guard still has something to check and the reason survives.
#:
#: `Updates Verified by 09:00` could never be anything but NOT_VERIFIABLE
#: for DM. A My Work sheet's column B is the feed's BUILD stamp, not a
#: per-task edit time, and `person_board_event` - which does carry a
#: per-task `at` - has recorded NOTHING for any of the sixteen DM staff
#: since 2026-11-25 15:50, while other teams were producing events the
#: same minute this was measured. A column that can only ever say "cannot
#: be checked" costs a reader attention and tells them nothing.
#:
#: `Expected By 09:00` and `Missing At 09:00` were DM-only and equally
#: empty: `expected_assignment_schedule` has `source: None`, so nothing
#: anywhere records what a DM employee was due to receive. Supplying that
#: schedule is what would bring them back, and `collector.dm_expectation`
#: still exists for when it is.
QA_REMOVED_FROM_TEAM18 = ("Updates Verified by 09:00",)

QA_HEADERS_APPROVED = tuple(h for h in QA_HEADERS_APPROVED
                            if h not in QA_REMOVED_FROM_TEAM18)
QA_HEADERS = QA_HEADERS_APPROVED + QA_EXTRA_HEADERS

TODAY_HEADERS_TEAM18 = (
    "Work Date", "Assigned At", "Actual Collected At", "Employee",
    "Staff ID", "BP Task ID", "Task Title / Description", "Priority",
    "Deadline", "Assignment Source", "Assigned By", "Attribution",
    "Publisher / Created By", "PostgreSQL Status",
    "Employee Sheet Visibility", "Verification Result",
)
TODAY_EXTRA_HEADERS = (
    "Post Class", "Class Decided By", "Arrival", "Minutes After Cutoff",
    "Employee Concern",
)
TODAY_HEADERS = TODAY_HEADERS_TEAM18 + TODAY_EXTRA_HEADERS

UPDATES_HEADERS = (
    "Work Date", "Collected At", "Employee", "Staff ID", "BP Task ID",
    "Task Title / Description", "Status (col A)", "Status Read As",
    "Work Notes (col J)", "Proof Link (col K)", "Evidence State",
    "Update Time", "Source Row", "Feed Health",
)

#: Team 18's twenty-three columns, in the published order. **Never
#: reordered and never inserted into**: a shifted column writes correct
#: cells into wrong meanings, and rows already published against this
#: order would silently change what they say.
EOD_HEADERS_TEAM18 = (
    "Work Date", "Cutoff At", "Collected At", "Employee", "Staff ID",
    "Tasks in scope", "On Employee Sheet", "Not On Sheet", "Overdue",
    "Claimed done", "Evidence provided", "Evidence checked",
    "Verified completed", "Partial", "Blocked", "Not done", "No update",
    "Source unavailable", "System closed",
    "Unresolved high-priority (feed band)", "Feed", "Decision", "Reason",
)

#: The DM Dashboard EOD facts, APPENDED at the right-hand end.
#:
#: Digital Marketing people file their EOD in the DM Dashboard, not on a My
#: Work sheet, so the twenty-three columns above describe only half of a DM
#: employee's day. These nine carry the other half.
#:
#: They are appended rather than inserted for the reason named above, and
#: this is the same shape `add_gate_columns.py` used on the Team 18 tab. The
#: lesson from that change is recorded here deliberately: the three Prime
#: gate columns were appended and the tab's `Required Fields` formula was
#: NOT widened, so it checked 9 of 12 fields and read a confident `OK` over
#: blanks for a whole day. **Widen every formula and every header check that
#: spans this tab when this tuple changes.**
#:
#: `EOD Submitted At` is the DM Dashboard's own `created_at`, the real
#: submission moment - not a sheet build stamp. `Reported Hours` is what the
#: employee stated; `Calculated Hours` is the sum of the parsed task
#: durations. They are kept apart because a disagreement between them is a
#: finding, and one column could not show it.
EOD_HEADERS_DM_DASHBOARD = (
    "EOD Submitted", "EOD Submitted At", "EOD Activities",
    "Reported Hours", "Calculated Hours", "Matched To Assigned",
    "Unmatched Assigned", "Unmatched EOD Activities", "EOD Source",
)

#: EXACTLY Team 18's columns, on the project owner's instruction of
#: 2026-11-26. The nine DM Dashboard columns used to be appended here and
#: a lead who knew the Team 18 sheet met a different sheet in DM.
#:
#: The DM Dashboard side did not go away - it moved to the two tabs that
#: exist for it, `DM EOD Summary` and `dm_dashboard`. Keeping it off this
#: tab is also what stops the two being folded together: an employee who
#: filed in the Dashboard is not missing an EOD because My Work has no
#: entry, and on 2026-11-24 folding them would have reported ten
#: compliant people as delinquent.
EOD_HEADERS = EOD_HEADERS_TEAM18

#: Tabs that ACCUMULATE one block per work date instead of being replaced.
#:
#: Both are pinned to a checkpoint's cutoff, so each day's block is a
#: reading that cannot be reproduced later - which is exactly why it must
#: not be destroyed by the next day's run. `dm_writer.write_block` merges
#: through `collector.history_block`, the same capability
#: `run_live_checkpoint` uses for the Team 18 workbook: today's block on
#: top, every other date underneath, newest first, and the block for a date
#: that is re-run is REPLACED rather than appended so a recovery run
#: corrects the day instead of showing it twice.
#:
#: Both carry `Work Date` in column A, which is what the merge groups on.
#: A tab added here whose first column is not the work date would group on
#: the wrong value, so `test_every_history_tab_has_the_work_date_first`
#: fails if that ever happens.
#: The readable task-wise report. The 24 columns are the approved request,
#: in its order, and `Record Type` is APPENDED as the 25th.
#:
#: Why a 25th column rather than label rows between sections. The request
#: asks for three clearly separated sections in one tab. Rows carrying
#: "--- SECTION B ---" in column A would have no work date, so the history
#: merge - which groups on column A - would treat them as undated, pile
#: them at the bottom and multiply them on every run. A `Record Type`
#: column separates the sections just as clearly, survives the merge, and
#: a lead can sort or filter on it, which a label row does not allow.
#:
#: `SUMMARY` is section A, `ASSIGNED_TASK` section B, `EOD_ACTIVITY`
#: section C, and rows are emitted in that order per employee.
REPORT_HEADERS = (
    "Work Date", "Employee Name", "Staff ID", "Assigned Task ID",
    "Assignment Date", "Assigned Task Description",
    "Delivered to My Work", "My Work Status", "My Work Notes",
    "My Work Proof Link", "DM EOD Submitted", "EOD Submitted At",
    "EOD Task / Activity Description", "EOD Reported Duration", "EOD Tier",
    "Matching Identifier", "Assignment ↔ EOD Match",
    "Evidence URL / Reference", "Evidence Check",
    "Independently Verified Completion", "Task Validation Result",
    "Exact Reason / Missing Evidence", "Source Health",
    "Last Validation Time", "Record Type",
)

REPORT_TAB = "DM Task vs EOD Validation Report"

#: The 17:55 daily tab. Same 25-column contract and the same builder as
#: REPORT_TAB, deliberately: one definition of what a task-and-its-EOD row
#: means, so the daily tab and the any-date rebuild cannot disagree.
#:
#: The two differ only in WHEN they are written. `dm_dashboard` is the
#: daily evening sweep for TODAY, taken at 17:55 once the DM Dashboard
#: EOD reports are in. `REPORT_TAB` is rebuilt on demand for any past
#: business date, which is why it has its own runner.
#: Eleven columns, because the question is small: did this person file
#: an EOD today, what did they say they did, and does any of it point at
#: a product we can name. The twenty-five column version carried three
#: different kinds of row and could not be read.
DASHBOARD_HEADERS = (
    "Work Date", "Employee", "Staff ID",
    "EOD Submitted", "Submitted At", "Activities Reported",
    # The EOD's own numbered task list, in full - a lead asked to see
    # WHAT was done, not a count of it.
    "Reported Work",
    # ONE evidence column, holding everything the employee submitted
    # as proof - the links AND the product ids, campaign names and
    # figures - in the order she wrote them.
    #
    # It was briefly two columns, `Evidence URLs` beside `All Evidence
    # Submitted`, and the lead's objection was immediate and right: a
    # reader checking one person's proof had to read two cells and
    # work out which links were repeated in the other. Evidence is one
    # thing. A link is not a separate KIND of proof, it is one of the
    # kinds, and the `[LINK]` tag already says so on its own line.
    "All Evidence Submitted",
    # `Evidence Matches Task` and `Resolves To` were here and were
    # taken off on 2026-11-27 at the lead's request. Both answered a
    # question about OUR link check - did a URL tie to a task, which
    # Shopify record did it resolve to - sitting beside the column
    # that shows the employee's own proof. Neither finding is lost:
    # both are stated in `Reason`, where every other qualification
    # about the row already lives.
    "Evidence Check", "Reason",
    # How much was submitted and of what kind, so a lead can see the
    # size of a submission without opening a 400-line cell.
    #
    # CHANGING THIS TUPLE CHANGES A PUBLISHED SHEET. The DM writer
    # writes the DATA block and never the header row, so a column
    # added, removed or moved here does NOT move on the live tab:
    # the rows change width, the headings do not, and the read-back
    # still passes because it checks that the cells sent came back,
    # not that they came back under the right names. Run
    # `automation/migrate_dm_dashboard_headers.py` against the live
    # workbook in the same change, and rewrite the data after it.
    "Evidence Summary",
)

DASHBOARD_TAB = "dm_dashboard"

#: The BOT side of the same day, on its own tab.
#:
#: These are two different universes and mixing them on one tab is what
#: made it unreadable. A task in `staging_ai.person_board_post` was
#: assigned by the bot and appears on the employee's My Work sheet. An
#: activity in `eod.daily_reports` is what she typed into the DM
#: Dashboard that evening. The DM Dashboard has NO task table at all -
#: one row holds the whole markdown - so neither source can confirm the
#: other, and each needs its own verdict.
#:
#: Named `DM EOD Summary`, not `EOD Summary`: that exact title is Team
#: 18's own tab, and `test_tc19b_the_new_tab_is_not_in_the_dm_workbook`
#: keeps the two from being conflated.
#:
#:   EOD_SUMMARY_TAB  the assigned tasks, and the day's totals
#:   DASHBOARD_TAB    the EOD she filed, and what its evidence resolves to
EOD_SUMMARY_TAB = "DM EOD Summary"

#: Team 18's own `EOD Summary` columns, imported rather than retyped, so
#: the two teams' summaries cannot drift apart. One row per employee per
#: work date: what was assigned, what came back, and whether the two
#: answer each other.
from .three_source_report import EOD_SUMMARY_HEADERS   # noqa: E402

#: Accumulating tabs: one block per work date, the older dates kept
#: underneath. The readable report joins them, so re-running a date
#: corrects that date and leaves every other one alone.
#: `DM EOD Summary` is NOT here: it is append-only and keyed, exactly as
#: Team 18's own EOD Summary is. Its column A is the summary key, and
#: this merge groups on column A, so putting it here would group per
#: employee-date instead of per date.
HISTORY_TABS = ("09-00 Assignment QA", "15-00 EOD Validation", REPORT_TAB,
                DASHBOARD_TAB)

LATE_HEADERS_TEAM18 = (
    "Arrival ID", "Work Date", "Detected At", "Employee", "Staff ID",
    "Queue Task ID", "BP Ref", "Task Title / Description", "Priority",
    "Assigned At", "Minutes After 09:00", "At 09:00 Checkpoint",
    "PostgreSQL Status", "Employee Sheet Visibility", "Sheet Row",
    "Reconciliation", "Note",
)
LATE_EXTRA_HEADERS = ("Employee Concern",)
LATE_HEADERS = LATE_HEADERS_TEAM18 + LATE_EXTRA_HEADERS

ESC_HEADERS = (
    "Escalation ID", "Work Date", "Trigger", "Task ID", "Employee", "Tier",
    "Recipient", "Reason", "State", "Created At", "Acknowledged At",
    "Resolved At", "Blocker", "Employee Completion Review",
    "Proof Verified", "Reviewed By", "Reviewed At", "Review Note",
)

ARCHIVE_HEADERS = (
    "Run Key", "Work Date", "Checkpoint", "Generated At", "Tasks",
    "Updates", "People", "Status", "Notes",
)

LINKS_HEADERS = (
    "Employee Name", "Staff ID", "Team", "My Work Sheet Link",
    "Access / Verification Status", "Last Verified At",
)

#: The request queue the Apps Script appends to and the Python worker
#: drains. Columns are `PRQ_COLUMNS` from the Apps Script, which is the
#: side that creates a row, so the two cannot disagree about its shape.
REQUESTS_HEADERS = (
    "Request ID", "Task ID", "Requested By", "Requested At", "State",
    "Attempts", "BP Ref", "Processed At", "Worker Run", "Detail",
)

#: DM's own tab. Seven columns, no Team 18 counterpart.
HEALTH_HEADERS = (
    "Work Date", "Checked At", "Source", "Scope", "State", "Last Good Read",
    "Detail",
)


#: The tabs, in the Team 18 order: the queue a human types into first,
#: then the morning report, then the rest. `frozen_columns` is copied
#: from the Team 18 tab of the same name.
TABS: tuple[TabSpec, ...] = (
    TabSpec(dq.TAB_TITLE, dq.HEADINGS,
            "Where Muguntha, Sathees or someone acting on MD's authority "
            "types a task for one of the sixteen. An INPUT tab: the "
            "checkpoints read it and never write a word of it.",
            frozen_columns=0, is_input=True),
    TabSpec("09-00 Assignment QA", QA_HEADERS,
            "One row per employee: what they were given, and whether the "
            "morning reading could be evidenced.",
            frozen_columns=4, db_derived=True),
    TabSpec("Escalation History", ESC_HEADERS,
            "What would have been escalated, and to whom. Nothing is "
            "transmitted: send_enabled is false for Digital Marketing.",
            frozen_columns=5, append_only=True),
    TabSpec("15-00 EOD Validation", EOD_HEADERS,
            "The 15:00 outcome per employee over the same task set.",
            frozen_columns=5, db_derived=True),
    TabSpec(EOD_SUMMARY_TAB, EOD_SUMMARY_HEADERS,
            "One row per employee per work date, in Team 18's own EOD "
            "Summary columns: what was assigned, what came back, and "
            "whether the two answer each other. Read it with "
            "dm_dashboard, which holds the EOD side in full. Neither "
            "tab can confirm the other - they come from two different "
            "systems - so each carries its own verdict.",
            # `header_row=1` with four frozen columns, because that is
            # what Team 18's own `EOD Summary` has on the LIVE workbook,
            # read on 2026-11-26 rather than reconstructed. A tab whose
            # header is row 1 carries no banner - there is nowhere to
            # put one - and Team 18's does not have one either.
            header_row=1, frozen_columns=4, db_derived=True,
            append_only=True),
    TabSpec(DASHBOARD_TAB, DASHBOARD_HEADERS,
            "The EMPLOYEE side of the day: the EOD she filed in the DM "
            "Dashboard, each activity beside the product or collection "
            "its evidence URL resolves to. DM people file in the evening "
            "- 17:49 and 17:47 SL on measured days - so the 15:00 "
            "checkpoint cannot see it and this is where it lands.",
            frozen_columns=4, db_derived=True),
    TabSpec("Daily Archive Index", ARCHIVE_HEADERS,
            "One append-only row per run key. The proof that a checkpoint "
            "happened.",
            append_only=True),
    TabSpec("Today's Assignments", TODAY_HEADERS,
            "Every post created today for a roster member, from every "
            "assignment path, with the class that decided whether it "
            "counted as work and when it arrived.",
            frozen_columns=6, db_derived=True),
    TabSpec("Employee Task Updates", UPDATES_HEADERS,
            "Columns A, J and K from the employees' own My Work sheets. A "
            "proof link is reported as provided, never as checked.",
            frozen_columns=5),
    TabSpec("DM Sheet Links", LINKS_HEADERS,
            "The sixteen My Work sheets, and whether the automation could "
            "open each one. A reference tab: no checkpoint figure is on it.",
            is_reference=True),
    TabSpec("Late Arrival Reconciliation", LATE_HEADERS,
            "Tasks that arrived after the morning cutoff. A late task "
            "never rewrites the morning snapshot, and is never an "
            "employee failure on the clock alone.",
            append_only=True, db_derived=True),
    TabSpec("Publish Requests", REQUESTS_HEADERS,
            "A lead's click, separated from its outcome. The Apps Script "
            "appends one PUBLISH_REQUESTED row; the Python worker on the "
            "authorised PC drains it, runs the whole validation and "
            "authorisation chain, and only then writes a real BP Ref. A "
            "click is a request, not a publication.",
            header_row=1, is_input=True),
    TabSpec("Source Health", HEALTH_HEADERS,
            "Which of the sixteen sheets and which database reads "
            "answered, and when each last did.",
            append_only=True),
    TabSpec("DM Task vs EOD Validation Report", REPORT_HEADERS,
            "Readable, TASK-WISE: one row per assigned task and one per "
            "unmatched EOD activity, with a summary row per employee. The "
            "32-column tab beside it stays the machine-readable audit "
            "record; this one answers 'which task is which' without a "
            "paragraph in a cell.",
            frozen_columns=4, db_derived=True),
)

TAB_TITLES: tuple[str, ...] = tuple(t.title for t in TABS)

#: The tabs a database failure must HOLD rather than clear. The
#: 2026-11-18 incident is what this list is for.
DB_DERIVED_TABS: tuple[str, ...] = tuple(
    t.title for t in TABS if t.db_derived)

APPEND_ONLY_TABS: tuple[str, ...] = tuple(
    t.title for t in TABS if t.append_only)

#: Which columns identify a row on an append-only tab, 1-based.
#:
#: `dm_writer.append_rows` reads these to decide what is already on the tab
#: and skips a row whose key is there, so a re-run neither duplicates nor
#: loses a reading. Column A is the right key for three of the four tabs,
#: because each carries its own id there: `Escalation ID`, `Run Key`,
#: `Arrival ID`.
#:
#: **`Source Health` is the exception, and it was wrong.** Its column A is
#: the WORK DATE, which every source row of that date shares. On a `(1,)`
#: key the first run of a date claimed the date and every later run of the
#: same date appended nothing: the 09:00 run wrote its source states, and
#: the 15:00 run - whose source states are the evidence for whether the
#: 15:00 reading can be trusted at all - wrote none, with no error and no
#: warning. `append_rows` returned 0 and the run carried on reporting OK.
#:
#: Why all four columns, and not a tidier two
#: ------------------------------------------
#: `(Work Date, Source)` was the first fix and it is not enough. `Source`
#: is COARSE: one run writes sixteen rows reading `My Work sheet`, told
#: apart only by `Scope` (`staff <id>`), and two reading `staging_ai`.
#: `(Work Date, Source, Scope)` identifies a reading, but it still
#: collapses the 09:00 and 15:00 readings of the same source into one -
#: so a source that answered at 09:00 and FAILED at 15:00 would have its
#: failure silently dropped. On this project a failed read that cannot be
#: seen is the worst of the available outcomes.
#:
#: `Checked At` is what distinguishes the two runs, so it is in the key.
#: The cost is that it is a wall clock, not the pinned cutoff, so a
#: genuine re-run of one checkpoint appends a second distinctly
#: timestamped set rather than being skipped. That is duplication, and it
#: is the lesser fault: two readable timestamped rows lose nothing, while
#: a dropped row loses the only evidence that a source failed.
#:
#: **Full re-run idempotency on this tab needs a checkpoint discriminator
#: it does not have** - a `Checkpoint` or `Run Key` column, which is a
#: change to a published schema and needs approval. Recorded as an open
#: item in `CONTRACT.md` §6.1 rather than decided here.
DEDUPE_KEY_COLUMNS: dict[str, tuple[int, ...]] = {
    # Work Date + Checked At + Source + Scope
    "Source Health": (1, 2, 3, 4),
}


#: Append-only tabs that must READ newest-work-date-first, and the
#: 1-based column holding that work date.
#:
#: An append-only tab grows downwards, so the oldest day ends up at
#: the top and the lead opens the tab on the day they care about
#: least. `dm_dashboard` does not have this problem because it is a
#: HISTORY tab and `history_block` lays it out by date on every write.
#: `DM EOD Summary` is append-only - its rows are deduplicated on
#: `Summary Key`, not replaced in date blocks - so the ordering has to
#: be done when the rows are written.
#:
#: Only the tabs named here pay for it. The others keep the plain
#: append, which is ONE request; re-ordering costs a full read and a
#: full rewrite, and `Escalation History` is not worth that.
NEWEST_FIRST_TABS: dict[str, int] = {
    # Column B. Column A is `Summary Key`, which happens to start with
    # the same date, but the date is the thing being ordered and the
    # code should say so rather than rely on how a key was formatted.
    "DM EOD Summary": 2,
}


def newest_first_column(title: str) -> int | None:
    """The 1-based work-date column to order this tab by, or None."""
    return NEWEST_FIRST_TABS.get(title)


def dedupe_key(title: str) -> tuple[int, ...]:
    """The 1-based columns that identify a row on an append-only tab.

    Column A unless the tab is named in `DEDUPE_KEY_COLUMNS`, because a
    tab whose first column is its own id needs nothing else and reading
    one column costs one request.
    """
    return DEDUPE_KEY_COLUMNS.get(title, (1,))

#: The tabs a checkpoint must NEVER write.
INPUT_TABS: tuple[str, ...] = tuple(t.title for t in TABS if t.is_input)

#: Every tab a checkpoint MAY write.
WRITABLE_TABS: tuple[str, ...] = tuple(
    t.title for t in TABS if not t.is_input)

#: Tabs that keep a full work date and are copied to `Archive <tab>
#: <date>` before being rewritten, exactly as Team 18 does it.
ARCHIVED_TABS: tuple[str, ...] = (
    "09-00 Assignment QA", "Today's Assignments", "Employee Task Updates",
    "15-00 EOD Validation",
)


def spec(title: str) -> TabSpec:
    for tab in TABS:
        if tab.title == title:
            return tab
    raise KeyError(
        f"{title!r} is not a Digital Marketing reporting tab; "
        f"configured: {', '.join(TAB_TITLES)}")


def title_row(tab: TabSpec, work_date: str = "") -> str:
    """Row 1, in the Team 18 phrasing.

    Team 18 reads `Yarl PH - Team 18 | 09-00 Assignment QA | work date
    2026-11-23`. The DM equivalent keeps the shape and changes the team.
    """
    stem = f"Yarl PH - Digital Marketing | {tab.title}"
    if tab.is_input:
        return f"{stem} | tab for the team lead, not written by any run"
    if tab.is_reference:
        return f"{stem} | reference tab, no checkpoint figure on it"
    return f"{stem} | work date {work_date}" if work_date else stem


def note_row(cutoff_label: str, cutoff_state: str) -> str:
    """Row 2. The NOT VERIFIED note every reporting tab carries."""
    return (
        f"NOT VERIFIED. Read from the sixteen Digital Marketing My Work "
        f"sheets and from staging_ai, read-only. Cutoff {cutoff_label} "
        f"({cutoff_state}). A source failure is never a finding about an "
        f"employee. The feed carries no per-task update time, so no update "
        f"is counted as made before the cutoff. A proof link is reported as "
        f"provided, never as checked. Process notices are shown with their "
        f"class and are not counted as assignments. A task that arrived "
        f"after the cutoff is late against the snapshot, which is a "
        f"statement about the clock, not about the employee. No score, "
        f"PASS or FAIL is issued.")


def banner(tab: TabSpec, *, work_date: str, cutoff_label: str,
           cutoff_state: str, band_strip=None) -> list[list[str]]:
    """Rows 1-4 of a tab, in the Team 18 shape.

    One definition, called by both the creator and the structure sync.
    Two copies of a four-row banner is exactly the drift that left the
    DM tabs one row short of every formatting rule the first time.

    `band_strip` is the queue tab's row-3 strip (`YOU FILL IN` and so
    on). Every other tab leaves row 3 blank, which is what gives the
    title and the note room against the dark header bar.

    A tab whose `header_row` is 1 gets NO banner: there is nowhere to
    put one, and a program reading row 1 for its columns would read the
    title instead. `Publish Requests` is that tab.
    """
    width = len(tab.headers)

    if not tab.has_banner:
        return [list(tab.headers)]

    if tab.is_input:
        note = ("Fill in the GREEN columns only. The grey ones fill "
                "themselves and the blue ones are written by the "
                "publisher. Nothing here is published yet: no publisher "
                "is approved for Digital Marketing, so a row you type is "
                "validated and goes no further.")
    else:
        note = note_row(cutoff_label, cutoff_state)

    row3 = [""] * width
    if band_strip:
        for label, start in band_strip:
            row3[start] = label

    return [
        [title_row(tab, work_date)] + [""] * (width - 1),
        [note] + [""] * (width - 1),
        row3,
        list(tab.headers),
    ]
