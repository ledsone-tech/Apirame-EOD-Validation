"""The four PH-style tabs the eBay workbook does not have, as data.

WHY ONLY FOUR. The integration brief lists ten PH tabs. Six of them already
have a working equivalent in this workbook and the brief itself says "do not
create duplicate tabs if equivalent functions already exist":

    Today's Assignments      -> Assigned Tasks          (16 cols, both)
    09-00 Assignment QA      -> Daily Overview          (checkpoint undecided)
    15-00 EOD Validation     -> Task Reconciliation     (cutoff column already 17:55)
    Employee Task Updates    -> Activity & EOD
    Three-Source Task Detail -> Task Evidence Details   (45 cols vs PH's 21)
    Queue Archive            -> not operational in PH either (header only)

So this module carries the four that are genuinely missing: the queue, the
publish ledger, the employee-wise summary and the escalation record.

TWO TABS ARE DELIBERATELY ABSENT.

  * No `17-50 EOD Validation`. The approved reporting cutoff is 17:55
    (written approval 2026-12-04) and PH's own tab is `15-00 EOD
    Validation`, 15:00 being the company filing deadline. A tab named for a
    superseded time is the defect requirement 2 of that approval removed
    from the code; it is not being reintroduced as a tab name.
  * No `09-00 Assignment QA`. This system freezes its immutable baseline at
    11:30 and this workbook's own headers say so. Whether eBay moves to
    09:00 is an open question for the project owner, and freezing earlier
    would relabel every task assigned in between as a late addition.

THE HEADERS ARE NOT INVENTED. Every column of all four tabs was read from the
live PH workbook `1LBmCkHByjMDVHFTOO1zPKcHB3hu1O8GrqEYDsnDrkUk` on
2026-12-04, so a row written here is readable by the PH engine's own column
lookups, which address columns by header NAME and not by index.

Columns 21-24 of the queue are the only additions, and they carry values the
eBay Dashboard already holds (`account`, `marketplace`, `source_item_id`,
`source_sku`) rather than inventing a parallel truth. They sit to the RIGHT of
the PH contract so columns 1-20 keep their PH positions.

Nothing here writes anything. `automation/create_queue_tabs.py` is the only
caller that touches Google, and it refuses to touch a tab that already exists.
"""
from __future__ import annotations

#: Row 1 of every tab in this workbook: "eBay EOD Validation | <tab>".
TITLE_PREFIX = "eBay EOD Validation"

#: The PH Central Task Queue contract, columns 1-20, verbatim from the live
#: PH tab's header row 4. Column 2 really is labelled "(Phase 2)" in PH: PH
#: does not treat the BP reference as a Phase 1 field either.
PH_QUEUE_COLUMNS: tuple[str, ...] = (
    "Task ID",
    "BP Ref (Phase 2)",
    "Assigned To",
    "Publisher",
    "Task Title",
    "Instructions",
    "Deliverable",
    "Acceptance Criteria",
    "Priority",
    "Assignment Date",
    "Deadline",
    "Current Status",
    "Created At",
    "Sync Status",
    "Required Fields",
    "Missing",
    "Objective",
    "Objective How",
    "Value £/week",
    "Task Source",
)

#: Columns 21-24. Every one of these is a field the eBay Dashboard task
#: already carries, so the queue CARRIES the Dashboard's value and never
#: becomes a second source of truth for it.
EBAY_QUEUE_COLUMNS: tuple[str, ...] = (
    "Account",
    "Marketplace",
    "Listing ID",
    "SKU",
)

QUEUE_COLUMNS: tuple[str, ...] = PH_QUEUE_COLUMNS + EBAY_QUEUE_COLUMNS

#: PH `Publish Requests`, header row 1, verbatim. An append-only ledger: a
#: failed publish is recorded here with its exact error and the Task ID is
#: NOT spent, which is what lets the same row be published again once the
#: scope that refused it reopens.
PUBLISH_REQUEST_COLUMNS: tuple[str, ...] = (
    "Request ID",
    "Task ID",
    "Requested By",
    "Requested At",
    "State",
    "Attempts",
    "BP Ref",
    "Processed At",
    "Worker Run",
    "Detail",
)

#: PH `EOD Summary`, header row 1, verbatim. Columns 21 and 22
#: (`Evidence Verification`, `Validation Result`) stay BLANK for eBay: no
#: approved eBay QA PASS/FAIL rule exists, and a verdict issued without one
#: would be this file's opinion about somebody's work.
EOD_SUMMARY_COLUMNS: tuple[str, ...] = (
    "Employee Key",
    "Work Date",
    "Employee Name",
    "Canonical Staff ID",
    "EOD Submission Status",
    "Submitted At (Asia/Colombo)",
    "Timeliness",
    "Assigned Task Count",
    "EOD Work Card Count",
    "Claimed Done",
    "In Progress",
    "Blocked",
    "System Closed / Excluded",
    "Work Categories",
    "Accounts / Marketplaces",
    "Total Reported Hours",
    "Task IDs / SKU / Listing References",
    "Work Summary",
    "Proof Provided Count",
    "Missing Proof Count",
    "Evidence Verification",
    "Validation Result",
    "Exact Validation Reason",
    "Details Link",
    "Assigned Task Reconciliation",
)

#: PH `Escalation History`, header row 4, verbatim.
ESCALATION_COLUMNS: tuple[str, ...] = (
    "Escalation ID",
    "Work Date",
    "Trigger",
    "Task ID",
    "Employee",
    "Tier",
    "Recipient",
    "Reason",
    "State",
    "Created At",
    "Acknowledged At",
    "Resolved At",
    "Blocker",
    "Employee Completion Review",
    "Proof Verified",
    "Reviewed By",
    "Reviewed At",
    "Review Note",
    "Source",
    "Source Task Reference",
    "About",
    "Source Health",
)

#: What row 2 says on each new tab. It states the tab is not operational,
#: because it is not: no eBay task has been published and none can be while
#: the Task ID namespace is PROPOSED and no publisher is authorised. A banner
#: that implied otherwise would be the first false record in a workbook whose
#: whole purpose is evidence.
#: The banner is a STATE claim, so its state is data rather than prose.
#: It was a frozen string until 2026-12-04, and the string said the
#: namespace was PROPOSED, publishers were NONE and the mapping was
#: UNRESOLVED. All three stopped being true that afternoon, and a test
#: pinned the old wording - so the workbook kept asserting, on its own
#: front row, the opposite of what had been approved. A tab whose purpose
#: is evidence must not carry a stale claim about itself.
BANNER_TEMPLATE = (
    "{headline} | banner updated {created_on} | Task ID namespace "
    "TMP-EBAY- is {namespace} | authorised publishers: {publishers} | "
    "employee identity mapping: {mapping} | {database}"
)

#: The verified state, with the date it was verified. Change these when the
#: state changes; `header_block` takes an override so a caller can state a
#: different one explicitly rather than by editing a constant.
BANNER_STATE = {
    "verified_on": "2026-12-04",
    "headline": "QUEUE OPEN FOR ENTRY, NOT YET PUBLISHING",
    "namespace": "APPROVED 2026-12-04, issuing MANUAL_ONLY "
                 "(a human types each Task ID)",
    "publishers": "1, the eBay lead only",
    "mapping": "7 of 8 staff resolved; staff 205 has no eBay Dashboard "
               "assignee id and is held out of the Assigned To dropdown",
    "database": "no row has ever been published from this queue and nothing "
                "here reaches the database yet: production writes are "
                "disabled (dsn, approved_by, enabled)",
}


def banner_text(created_on: str, state: dict | None = None) -> str:
    """The banner for a given day and state.

    Raises on a missing field rather than printing `{mapping}` onto the
    front row of a workbook people read as a record.
    """
    merged = dict(BANNER_STATE)
    merged.update(state or {})
    try:
        return BANNER_TEMPLATE.format(created_on=created_on, **merged)
    except KeyError as exc:
        raise KeyError(
            "the banner state is missing %s; refusing to write a banner "
            "with an unfilled field" % exc) from exc

#: The reporting layout: rows 1-4 are title, banner, spacer, headers. Every
#: tab a HUMAN reads uses it, in this workbook and in PH.
HEADER_ROW = 4
FROZEN_ROWS = 4


class TabSpec:
    """One tab's layout, as PH has it.

    `header_row` is the field that matters most and the one that is easy to
    get wrong. It is 4 for a REPORT, where a title and a provenance note
    above the headers say what the report is and when it was taken. It is 1
    for an INTERFACE between two programs, which has no reader to inform
    and whose consumer looks for its columns on the first row.

    `Publish Requests` is an interface. Its Apps Script reads
    `getRange(1, 1, 1, lastCol)` for the header and appends from row 2, and
    the Python worker writes its heartbeat to **L1**. Shaped as a report, it
    puts the workbook title in L1 and the headers out of reach, and the
    worker refuses the tab outright - "refusing to write a row by guessing
    column positions". The DM project made exactly this mistake first and
    recorded it; this class exists so it cannot be made a third time.
    """

    def __init__(self, title: str, headers: tuple[str, ...], *,
                 header_row: int = HEADER_ROW, frozen_columns: int = 0,
                 grid_columns: int | None = None, grid_rows: int = 500,
                 header_bg: str = "#1E3A5F", data_row_height: int = 20,
                 banded: bool = False, is_input: bool = False,
                 note: str = ""):
        self.title = title
        self.headers = headers
        self.header_row = header_row
        self.frozen_columns = frozen_columns
        #: PH keeps spare columns to the right of the headers on three of the
        #: four tabs; `Publish Requests` NEEDS them, because the heartbeat
        #: cell is L1 and a grid exactly as wide as the headers puts it out
        #: of bounds.
        self.grid_columns = grid_columns or len(headers)
        self.grid_rows = grid_rows
        self.header_bg = header_bg
        self.data_row_height = data_row_height
        #: Whether PH gives this tab an alternating-row banded range. Taken
        #: from PH's live `bandedRanges`, per tab, NOT inferred: PH bands the
        #: queue and `Escalation History` and does NOT band `EOD Summary`,
        #: which it tints by WORK DATE from a script instead. Adding a static
        #: band there would fight that colouring and show a difference from
        #: PH on the one tab people type into.
        self.banded = banded
        #: True when a PERSON types here, so no checkpoint may write or clear
        #: it. `EOD Summary` is where eBay staff submit their EOD.
        self.is_input = is_input
        self.note = note

    @property
    def frozen_rows(self) -> int:
        """Freeze exactly the band above the data, as PH does."""
        return self.header_row

    @property
    def has_banner(self) -> bool:
        """A title and note row only make sense above a human report."""
        return self.header_row > 1

    @property
    def first_data_row(self) -> int:
        return self.header_row + 1


#: The four tabs, with the layout read from the live PH workbook on
#: 2026-12-04. The order is the order a task moves through them.
SPECS: tuple[TabSpec, ...] = (
    TabSpec("Central Task Queue", QUEUE_COLUMNS,
            header_row=4, frozen_columns=0, grid_columns=26, grid_rows=500,
            header_bg="#1E3A5F", data_row_height=20,
            banded=True, is_input=True,
            note="A human types here. PH: header row 4, frozen 4/0, 26 cols, "
                 "1 banded range."),
    TabSpec("Publish Requests", PUBLISH_REQUEST_COLUMNS,
            header_row=1, frozen_columns=0, grid_columns=12, grid_rows=500,
            header_bg="", data_row_height=20,
            banded=False, is_input=False,
            note="INTERFACE, not a report. PH: header row 1, frozen 1/0, "
                 "12 cols, NO formatting at all. The 12th column exists so "
                 "the worker's L1 heartbeat cell is in bounds."),
    TabSpec("EOD Summary", EOD_SUMMARY_COLUMNS,
            header_row=1, frozen_columns=4, grid_columns=27, grid_rows=500,
            header_bg="#37474F", data_row_height=20,
            banded=False, is_input=True,
            note="WHERE eBay STAFF SUBMIT THEIR EOD. PH: header row 1, "
                 "frozen 1/4, 27 cols, slate header, NO banded range - PH "
                 "tints its rows by work date from a script instead, so a "
                 "static band here would be a visible difference from PH on "
                 "the one tab people type into."),
    TabSpec("Escalation History", ESCALATION_COLUMNS,
            header_row=4, frozen_columns=5, grid_columns=26, grid_rows=1000,
            header_bg="#1E3A5F", data_row_height=42,
            banded=True, is_input=False,
            note="Append-only. PH: header row 4, frozen 4/5, 26 cols, "
                 "42px data rows, 1 banded range, NO merges (five frozen "
                 "columns forbid a banner merge)."),
)

SPEC_BY_TITLE: dict[str, TabSpec] = {s.title: s for s in SPECS}

#: tab name -> its header columns.
TABS: dict[str, tuple[str, ...]] = {s.title: s.headers for s in SPECS}


def header_block(tab: str, created_on: str,
                 state: dict | None = None) -> list[list[str]]:
    """The leading rows for one tab, as a rectangle.

    Four rows for a report (title, banner, spacer, headers); ONE row for an
    interface tab, which has no banner because there is nowhere to put one
    that its consumer would not read as a header.
    """
    spec = SPEC_BY_TITLE.get(tab)
    if spec is None:
        raise KeyError("no contract for tab %r" % tab)
    headers = list(spec.headers)
    width = len(headers)
    if not spec.has_banner:
        return [headers]
    title = ["%s | %s" % (TITLE_PREFIX, tab)] + [""] * (width - 1)
    banner = [banner_text(created_on, state)] + [""] * (width - 1)
    group = [""] * width
    return [title, banner, group, headers]
