"""The PH workbook's design, read from the live PH sheet and expressed as data.

EVERY VALUE IN THIS FILE WAS READ, NOT CHOSEN. Source:
`1LBmCkHByjMDVHFTOO1zPKcHB3hu1O8GrqEYDsnDrkUk`, 2026-12-04, via
`spreadsheets.get` with the full format field mask. The six exceptions are
marked `CHOSEN` with the reason, and every one of them is a width for an
eBay-only column that PH has no counterpart for.

WHAT IS DELIBERATELY NOT COPIED
-------------------------------
* **PH's two publisher conditional rules.** They read
  `=OR($D5="<name>",$D5="<name>",$D5="<name>")` - three PH employees by name.
  Copying them would put PH staff names in the eBay workbook, which the brief
  forbids, and they would never match an eBay row anyway.
* **PH's `Assigned To` and `Publisher` dropdowns.** Same reason: both are
  lists of PH people. eBay's equivalents cannot be written yet either, because
  the employee identity mapping is UNRESOLVED and no eBay publisher is
  authorised. A dropdown of names that is one name wrong sends a task to
  nobody, which is a recorded failure mode, so the columns are left free-text
  until the mapping is confirmed.
* **`EOD Summary`'s row tints.** PH's are not a banded range: they are
  per-cell backgrounds applied by a script that bands the tab BY WORK DATE
  (`#C9DAF8` for the newest date, `#FCE8B2` for the one before). There is
  nothing to band on a tab with no rows, and inventing a static band would
  misrepresent what that colour means.

THE ONE PH VALUE DELIBERATELY NOT COPIED: THE PRIORITY LADDER
-------------------------------------------------------------
PH's SHEET dropdown offers `URGENT`, `TASK`, `NOTICE`, `INFO` alongside the
four coloured bands. This file first copied that verbatim and flagged it. The
business rule was then traced, 2026-12-04, and the SHEET is the side that is
wrong:

* `automation/sync_queue_to_board.py` -> `GoogleQueueReader.PRIORITY_MAP`
  has exactly EIGHT keys: the four coloured bands and `P0`-`P3`. The lookup
  is `PRIORITY_MAP.get(sheet_priority, "TASK")`.
* `collector/queue_rules.py` -> `PRIORITY_VALUES` is those same eight, and
  its comment says a label outside the set "is silently published as a plain
  TASK".
* `QV_RULES.priorityValues` in the Apps Script validator is the same eight,
  policed against the Python by
  `06_QA/tests/test_queue_rules_gs_parity.py`.

Three independent copies agree. So a task a lead marks `URGENT` from PH's
dropdown is **published as an ordinary TASK**, because plain `URGENT` is not
a key - only `\U0001F534 URGENT` is. `NOTICE` and `INFO` behave the same way,
and `P0`-`P3`, which ARE mappable, are missing from that dropdown
altogether.

This workbook therefore carries the approved eight. PH's own sheet is left
alone - it is not this project's to change - and the divergence is reported
for its owner. What is deliberately NOT done is the other repair, narrowing
`PRIORITY_VALUES` to match the sheet: that would make the silent downgrade
the rule.
"""
from __future__ import annotations

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------

#: The banner and header navy, and the EOD Summary's darker slate.
NAVY = "#1E3A5F"
SLATE = "#37474F"
WHITE = "#FFFFFF"
#: Banner note text.
NOTE_GREY = "#5B6B7C"
#: Body text on every data cell.
INK = "#1F2933"
#: Alternating row colours.
BAND_FIRST = "#FFFFFF"
BAND_SECOND = "#F5F8FC"
#: The two whole-row tints PH uses for task provenance.
TINT_GREEN = "#E2F0D9"
TINT_AMBER = "#FFF6C8"
#: Overdue / duplicate warning fill.
WARN_PINK = "#FCE4E4"


def rgb(hex_colour: str) -> dict:
    """'#1E3A5F' -> the Sheets colour object."""
    h = hex_colour.lstrip("#")
    return {"red": int(h[0:2], 16) / 255.0,
            "green": int(h[2:4], 16) / 255.0,
            "blue": int(h[4:6], 16) / 255.0}


# ---------------------------------------------------------------------------
# The nine state rules
# ---------------------------------------------------------------------------
#: PH applies this one palette to every column that holds a STATE, so the
#: same word means the same colour wherever it appears. Each entry is
#: (background, foreground, bold, exact values, SEARCH substrings).
#:
#: Read verbatim from the live rules on PH's `Central Task Queue` columns
#: I, L, N and O, which carry four identical copies of this set.
STATE_RULES: tuple[tuple[str, str, bool, tuple[str, ...], tuple[str, ...]], ...] = (
    # Recorded but not sent, and suppressed - neutral grey.
    ("#E6E8EB", INK, False,
     ("RECORDED_NOT_SENT", "SUPPRESSED_DUPLICATE", "SUPPRESSED_UNAPPROVED"), ()),
    # Nothing could be verified - lighter grey. A source failure is never a
    # finding about a person, so it must not look like one.
    ("#EFF1F3", INK, False,
     ("AS_OF_TIME_NOT_VERIFIABLE", "CLOSED_BEFORE_DELIVERY", "EMPTY",
      "NO ACTIONABLE TASK", "NO TASK IN SCOPE", "NO UPDATE FOUND",
      "NOT_A_LINK", "NO_ACTIONABLE_WORK", "NO_PROOF_LINK", "NO_TASK_IN_SCOPE",
      "NO_UPDATE", "NO_UPDATE_FOUND", "SOURCE_FAILURE", "SYSTEM_CLOSED",
      "UNKNOWN_FEED_UNREADABLE"),
     ("LOADING", "NOT_VERIFIABLE", "SOURCE_UNAVAILABLE")),
    # In play, needs attention - orange.
    ("#FFE5CC", INK, False,
     ("BLOCKED", "DUE SOON", "IN_PROGRESS", "NOT_DONE", "NOT_DONE_1500", "P1",
      "PARTIAL_OR_BLOCKED_1500", "STARTED", "\U0001F7E0 DUE SOON"),
     ("OVERDUE",)),
    # Mid priority - yellow.
    ("#FFF7B2", INK, False,
     ("P2", "SYSTEM", "\U0001F7E1 NEEDS TO BE DONE"), ()),
    # Needs a human to look - pale yellow.
    ("#FFF4CE", INK, False,
     ("CHALLENGE", "DONE_WITHOUT_PROOF", "LINK_PRESENT_NOT_INSPECTED",
      "MISSING_ASSIGNMENT_0900", "NO_UPDATE_1500", "PARTIAL", "PENDING_SYNC",
      "REVIEW", "REVIEW NEEDED", "REVIEW_CREATED_NOT_VISIBLE", "REVIEW_NEEDED",
      "REVIEW_REQUIRED", "TASK", "UNSTRUCTURED", "UNSTRUCTURED_TASK_0900"), ()),
    # Failed or critical - red.
    ("#FCE8E6", INK, False,
     ("CRITICAL_OVERDUE_P0", "ERROR", "FAIL", "HELD_BY_GATE_NOT_DELIVERED",
      "INCOMPLETE", "LAYOUT_CHANGED", "NOT_VISIBLE", "P0", "URGENT",
      "\U0001F534 URGENT"),
     ("QUALITY_HOLD",)),
    # Good - pale green.
    ("#E6F4EA", INK, False,
     ("ASSIGNED", "DELIVERED_AND_VISIBLE", "HUMAN", "NOTHING TO REVIEW",
      "NOTHING_TO_REVIEW", "OK", "P3", "PASS", "SYNCED", "VISIBLE",
      "\U0001F7E2 LATER"), ()),
    # Claimed done - solid green.
    ("#1E8E3E", WHITE, False, ("DONE", "DONE_CLAIMED", "VALIDATED"), ()),
    # Verified done - dark green, bold. The only bold state.
    ("#0B5A26", WHITE, True, ("VERIFIED", "VERIFIED_COMPLETED"), ()),
)


def state_formula(col: str, row: int, values: tuple[str, ...],
                  searches: tuple[str, ...]) -> str:
    """PH's own formula shape, rebuilt for an arbitrary column.

    `=AND($O5<>"",OR($O5="A",$O5="B",ISNUMBER(SEARCH("X",$O5))))`
    """
    cell = "$%s%d" % (col, row)
    tests = ['%s="%s"' % (cell, v) for v in values]
    tests += ['ISNUMBER(SEARCH("%s",%s))' % (s, cell) for s in searches]
    return '=AND(%s<>"",OR(%s))' % (cell, ",".join(tests))


def boolean_rule(sheet_id: int, col_index: int, first_row: int, last_row: int,
                 formula: str, bg: str, fg: str | None = None,
                 bold: bool | None = None,
                 end_col_index: int | None = None) -> dict:
    """One `addConditionalFormatRule` request."""
    fmt: dict = {"backgroundColor": rgb(bg)}
    text: dict = {}
    if fg:
        text["foregroundColor"] = rgb(fg)
    if bold is not None:
        text["bold"] = bold
    if text:
        fmt["textFormat"] = text
    return {"addConditionalFormatRule": {"rule": {
        "ranges": [{"sheetId": sheet_id,
                    "startRowIndex": first_row - 1,
                    "endRowIndex": last_row,
                    "startColumnIndex": col_index,
                    "endColumnIndex": (end_col_index
                                       if end_col_index is not None
                                       else col_index + 1)}],
        "booleanRule": {"condition": {"type": "CUSTOM_FORMULA",
                                      "values": [{"userEnteredValue": formula}]},
                        "format": fmt}},
        "index": 0}}


# ---------------------------------------------------------------------------
# Dropdowns: system vocabularies only, never people
# ---------------------------------------------------------------------------
#: PER TAB, then by header name -> the exact allowed values, read from the
#: live PH tabs. `Assigned To` and `Publisher` are absent on purpose - see
#: the module docstring.
#:
#: PER TAB and not one flat table, for the same reason the widths are, and
#: this one was a live bug rather than a hypothetical: `State` is a column on
#: BOTH `Escalation History` and `Publish Requests`, and the two have nothing
#: in common. A flat table put the escalation vocabulary
#: (`RECORDED_NOT_SENT`, `SENT`, `RESOLVED`, ...) onto the publish ledger,
#: whose real states are `PUBLISH_REQUESTED`, `PROCESSING`, `SUBMITTED`,
#: `FAILED` and `REJECTED`. Every row the worker wrote would have been
#: flagged invalid, on a tab PH gives no validation at all.
DROPDOWNS: dict[str, dict[str, tuple[str, ...]]] = {
    "Central Task Queue": {
        # THE APPROVED LADDER, which is NOT what PH's sheet offers.
        # Resolved 2026-12-04 - see the module docstring.
        "Priority": ("🔴 URGENT", "🟠 DUE SOON",
                     "🟡 NEEDS TO BE DONE", "🟢 LATER",
                     "P0", "P1", "P2", "P3"),
        "Current Status": ("ASSIGNED", "ACKNOWLEDGED", "IN_PROGRESS",
                           "PARTIAL", "BLOCKED", "DONE_CLAIMED", "NOT_DONE",
                           "VERIFIED_COMPLETED", "REVIEW_REQUIRED",
                           "CANCELLED", "SYSTEM_CLOSED", "QUALITY_HOLD"),
        "Sync Status": ("PENDING_SYNC", "SYNCED", "SYNC_FAILED",
                        "SUPERSEDED"),
        "Objective": ("OBJ-1", "OBJ-2", "BOTH"),
    },
    "Escalation History": {
        "Tier": ("1", "2", "3", "4", "5"),
        "State": ("RECORDED_NOT_SENT", "SUPPRESSED_UNAPPROVED",
                  "SUPPRESSED_DUPLICATE", "SENT", "FAILED", "ACKNOWLEDGED",
                  "RESOLVED"),
        "Employee Completion Review": ("PENDING_REVIEW", "COMPLETED_VERIFIED",
                                       "COMPLETED_NO_PROOF", "NOT_COMPLETED",
                                       "IN_PROGRESS", "BLOCKED",
                                       "NEEDS_CLARIFICATION"),
        "Proof Verified": ("NOT_CHECKED", "PROOF_SEEN", "NO_PROOF_FOUND",
                           "NOT_APPLICABLE"),
    },
    # PH has NO data validation on either of these.
    #
    # `Publish Requests` is written by the worker, not typed into, and its
    # states are the worker's own. `EOD Summary` is where staff submit their
    # EOD, and PH constrains none of its columns.
    "Publish Requests": {},
    "EOD Summary": {},
}


def dropdown_for(tab: str, header: str) -> tuple[str, ...] | None:
    """The allowed values for one column of ONE tab, or None."""
    return (DROPDOWNS.get(tab) or {}).get(header)


#: Columns PH leaves as free text because their values are people. Named so
#: a reader can see the omission is a decision, not an oversight.
PEOPLE_COLUMNS: tuple[str, ...] = ("Assigned To", "Publisher", "Employee",
                                   "Recipient", "Reviewed By", "Employee Name")


def validation_request(sheet_id: int, col_index: int, first_row: int,
                       last_row: int, values: tuple[str, ...]) -> dict:
    """A ONE_OF_LIST dropdown, strict like PH's, with the arrow shown."""
    return {"setDataValidation": {
        "range": {"sheetId": sheet_id, "startRowIndex": first_row - 1,
                  "endRowIndex": last_row, "startColumnIndex": col_index,
                  "endColumnIndex": col_index + 1},
        "rule": {"condition": {"type": "ONE_OF_LIST",
                               "values": [{"userEnteredValue": v} for v in values]},
                 "strict": True, "showCustomUi": True}}}


# ---------------------------------------------------------------------------
# Column widths, by HEADER NAME
# ---------------------------------------------------------------------------
#: PH's pixel widths, PER TAB and by HEADER NAME - not by position, so
#: inserting a column cannot shift a width onto the wrong one.
#:
#: Per tab and not one flat table, because the same header is not the same
#: width everywhere: `Work Date` is 95px on `EOD Summary` and 105px on
#: `Escalation History`. A single table would have silently given one of them
#: the other's width.
WIDTHS: dict[str, dict[str, int]] = {
    "Central Task Queue": {
        "Task ID": 115, "BP Ref (Phase 2)": 110, "Assigned To": 150,
        "Publisher": 130, "Task Title": 330, "Instructions": 400,
        "Deliverable": 320, "Acceptance Criteria": 320, "Priority": 95,
        "Assignment Date": 125, "Deadline": 115, "Current Status": 130,
        "Created At": 155, "Sync Status": 115, "Required Fields": 120,
        "Missing": 200, "Objective": 110, "Objective How": 340,
        "Value £/week": 110, "Task Source": 60,
    },
    # PH's own `Publish Requests` has every column at the default 100px and
    # no formatting at all: it is a program-to-program interface, not a
    # report. Matching it means leaving it plain.
    "Publish Requests": {
        "Request ID": 100, "Task ID": 100, "Requested By": 100,
        "Requested At": 100, "State": 100, "Attempts": 100, "BP Ref": 100,
        "Processed At": 100, "Worker Run": 100, "Detail": 100,
    },
    "EOD Summary": {
        "Employee Key": 150, "Work Date": 95, "Employee Name": 130,
        "Canonical Staff ID": 95, "EOD Submission Status": 140,
        "Submitted At (Asia/Colombo)": 170, "Timeliness": 115,
        "Assigned Task Count": 85, "EOD Work Card Count": 90,
        "Claimed Done": 80, "In Progress": 80, "Blocked": 70,
        "System Closed / Excluded": 95, "Work Categories": 170,
        "Accounts / Marketplaces": 200, "Total Reported Hours": 90,
        "Task IDs / SKU / Listing References": 240, "Work Summary": 520,
        "Proof Provided Count": 90, "Missing Proof Count": 90,
        "Evidence Verification": 120, "Validation Result": 115,
        "Exact Validation Reason": 340, "Details Link": 220,
        "Assigned Task Reconciliation": 170,
    },
    "Escalation History": {
        "Escalation ID": 150, "Work Date": 105, "Trigger": 205,
        "Task ID": 115, "Employee": 165, "Tier": 60, "Recipient": 130,
        "Reason": 420, "State": 175, "Created At": 155,
        "Acknowledged At": 150, "Resolved At": 150, "Blocker": 320,
        "Employee Completion Review": 165, "Proof Verified": 150,
        "Reviewed By": 150, "Reviewed At": 155, "Review Note": 380,
        "Source": 150, "Source Task Reference": 150, "About": 150,
        "Source Health": 150,
    },
}

#: Widths for the four eBay-only queue columns. **CHOSEN, not copied**: PH
#: has no Account, Marketplace, Listing ID or SKU column, so there is nothing
#: to read. Each takes the width PH gives the column most like it, named here
#: so the choice is auditable rather than silent.
EBAY_WIDTHS: dict[str, tuple[int, str]] = {
    "Account": (130, "CHOSEN: PH's `Publisher` width - a short label column"),
    "Marketplace": (130, "CHOSEN: same as Account, the same kind of value"),
    "Listing ID": (115, "CHOSEN: PH's `Task ID` width - an identifier"),
    "SKU": (115, "CHOSEN: PH's `Task ID` width - an identifier"),
}


# ---------------------------------------------------------------------------
# Per-column data-cell style, by HEADER NAME
# ---------------------------------------------------------------------------
#: (horizontalAlignment, wrapStrategy) -> the headers PH gives that style.
#: Read from the first formatted data row of each live PH tab. The pattern is
#: consistent and worth stating: identifiers, dates and states are CENTER +
#: CLIP so a column scans as a column; prose is LEFT/CENTER + WRAP so it can
#: be read; money is RIGHT.
CELL_STYLE: dict[str, dict[tuple[str, str], tuple[str, ...]]] = {
    "Central Task Queue": {
        ("CENTER", "CLIP"): (
            "Task ID", "BP Ref (Phase 2)", "Priority", "Assignment Date",
            "Deadline", "Current Status", "Created At", "Sync Status",
            "Required Fields", "Objective"),
        ("LEFT", "CLIP"): ("Assigned To", "Publisher"),
        ("LEFT", "WRAP"): (
            "Task Title", "Instructions", "Deliverable",
            "Acceptance Criteria", "Missing", "Objective How"),
        ("RIGHT", "CLIP"): ("Value £/week",),
    },
    "Escalation History": {
        ("LEFT", "CLIP"): (
            "Escalation ID", "Employee", "Recipient",
            "Employee Completion Review", "Proof Verified", "Reviewed By",
            "Source", "Source Task Reference", "About", "Source Health"),
        ("CENTER", "CLIP"): (
            "Work Date", "Trigger", "Task ID", "Tier", "State", "Created At",
            "Acknowledged At", "Resolved At", "Reviewed At"),
        ("LEFT", "WRAP"): ("Reason", "Blocker", "Review Note"),
    },
    "EOD Summary": {
        ("CENTER", "CLIP"): (
            "Canonical Staff ID", "EOD Submission Status",
            "Submitted At (Asia/Colombo)", "Timeliness",
            "Assigned Task Count", "EOD Work Card Count", "Claimed Done",
            "In Progress", "Blocked", "System Closed / Excluded",
            "Total Reported Hours", "Proof Provided Count",
            "Missing Proof Count", "Evidence Verification",
            "Validation Result"),
        ("CENTER", "WRAP"): (
            "Work Categories", "Accounts / Marketplaces",
            "Task IDs / SKU / Listing References", "Work Summary",
            "Exact Validation Reason"),
    },
    # PH's own is entirely unstyled. Matching it means applying nothing.
    "Publish Requests": {},
}

#: eBay-only columns. **CHOSEN, not copied** - PH has no counterpart.
#: `Account`/`Marketplace` take the short-label style PH gives `Publisher`;
#: `Listing ID`/`SKU` take the identifier style PH gives `Task ID`.
EBAY_CELL_STYLE: dict[str, tuple[str, str]] = {
    "Account": ("LEFT", "CLIP"),
    "Marketplace": ("LEFT", "CLIP"),
    "Listing ID": ("CENTER", "CLIP"),
    "SKU": ("CENTER", "CLIP"),
}

#: Headers PH itself leaves unstyled. Recorded so "no style applied" reads as
#: a faithful copy rather than an omission. `Task Source` on the queue, and
#: `Employee Key` / `Work Date` / `Employee Name` /
#: `Assigned Task Reconciliation` / `Details Link` on `EOD Summary`, carry no
#: horizontalAlignment in PH at all.
UNSTYLED_IN_PH: dict[str, tuple[str, ...]] = {
    "Central Task Queue": ("Task Source",),
    "EOD Summary": ("Employee Key", "Work Date", "Employee Name",
                    "Assigned Task Reconciliation", "Details Link"),
    "Escalation History": (),
    "Publish Requests": (),
}


def cell_style_for(tab: str, header: str) -> tuple[tuple[str, str] | None, bool]:
    """((halign, wrap) or None, was_read_from_PH).

    `None` means PH applies no alignment to that column and neither do we.
    """
    if header in (UNSTYLED_IN_PH.get(tab) or ()):
        return None, True
    for style, headers in (CELL_STYLE.get(tab) or {}).items():
        if header in headers:
            return style, True
    if header in EBAY_CELL_STYLE:
        return EBAY_CELL_STYLE[header], False
    return None, True


def width_for(tab: str, header: str) -> tuple[int, bool]:
    """(pixels, was_read_from_PH).

    Raises for an unrecorded header rather than applying a default: a silent
    default width is how a copied design drifts away from its source.
    """
    per_tab = WIDTHS.get(tab)
    if per_tab is None:
        raise KeyError("no widths recorded for tab %r" % tab)
    if header in per_tab:
        return per_tab[header], True
    if header in EBAY_WIDTHS:
        return EBAY_WIDTHS[header][0], False
    raise KeyError("no width recorded for %r on tab %r" % (header, tab))


# ---------------------------------------------------------------------------
# `EOD Summary` has its OWN palette and its own rule form
# ---------------------------------------------------------------------------
#: Read from PH's 13 live rules. Two things here were got wrong by assuming
#: the queue's design carried over, and both are recorded so the assumption
#: is not made again:
#:
#: 1. These are plain TEXT_EQ / NUMBER_GREATER rules, not the queue's
#:    CUSTOM_FORMULA `=AND($X5<>"",OR(...))` shape.
#: 2. The colours are a SOFTER, separate palette - `#ECEFF1`, `#FFEBEE`,
#:    `#FFF8E1`, `#E8F5E9` - not the queue's `#E6E8EB` / `#FCE8E6` /
#:    `#FFF4CE` / `#E6F4EA`. Applying the queue's nine-state set here would
#:    put 36 rules on a tab PH gives 13, in the wrong colours.
#:
#: (header, condition type, value, background)
SUMMARY_RULES: tuple[tuple[str, str, str, str], ...] = (
    ("Missing Proof Count", "NUMBER_GREATER", "0", "#FFEBEE"),
    ("Validation Result", "TEXT_EQ", "NOT VERIFIED", "#ECEFF1"),
    ("Validation Result", "TEXT_EQ", "REVIEW", "#FFF8E1"),
    ("Evidence Verification", "TEXT_EQ", "NOT VERIFIED", "#ECEFF1"),
    ("Evidence Verification", "TEXT_EQ", "PARTIAL", "#FFF8E1"),
    ("Evidence Verification", "TEXT_EQ", "VERIFIED", "#E8F5E9"),
    ("EOD Submission Status", "TEXT_EQ", "NOT VERIFIED", "#ECEFF1"),
    ("EOD Submission Status", "TEXT_EQ", "NOT SUBMITTED", "#FFEBEE"),
    ("EOD Submission Status", "TEXT_EQ", "SUBMITTED", "#E8F5E9"),
    ("Timeliness", "TEXT_EQ", "NOT VERIFIED", "#ECEFF1"),
    ("Timeliness", "TEXT_EQ", "NOT SUBMITTED", "#FFEBEE"),
    ("Timeliness", "TEXT_EQ", "LATE", "#FFF8E1"),
    ("Timeliness", "TEXT_EQ", "ON TIME", "#E8F5E9"),
)


def simple_rule(sheet_id: int, col_index: int, first_row: int, last_row: int,
                cond_type: str, value: str, bg: str) -> dict:
    """A TEXT_EQ or NUMBER_GREATER rule, PH's form on `EOD Summary`."""
    return {"addConditionalFormatRule": {"rule": {
        "ranges": [{"sheetId": sheet_id, "startRowIndex": first_row - 1,
                    "endRowIndex": last_row, "startColumnIndex": col_index,
                    "endColumnIndex": col_index + 1}],
        "booleanRule": {
            "condition": {"type": cond_type,
                          "values": [{"userEnteredValue": value}]},
            "format": {"backgroundColor": rgb(bg)}}},
        "index": 0}}


# ---------------------------------------------------------------------------
# `Escalation History`'s five rules that are not the nine-state set
# ---------------------------------------------------------------------------
#: Whole-row tints by SOURCE, read from PH. `$S` is the `Source` column.
#: These are system source names, not people, so they carry over safely. Only
#: `CENTRAL_TASK_QUEUE` and `MY_WORK` can occur for eBay;
#: `PH_DAILY_REGISTER` is kept so the rule set matches PH exactly and a row
#: from that source would still be coloured if one ever appeared.
ESCALATION_SOURCE_TINTS: tuple[tuple[str, str], ...] = (
    ("CENTRAL_TASK_QUEUE", "#E3F2FD"),
    ("PH_DAILY_REGISTER", "#EDE7F6"),
    ("MY_WORK", "#FCE4EC"),
)

#: PH holds each of these TWICE - rules 21/22 are repeated as 23/24, an
#: accidental double-add. They are applied ONCE here: a duplicate rule
#: changes nothing visually and only makes the next reader wonder which one
#: is authoritative. The divergence is deliberate and recorded.
ESCALATION_REVIEW_RULES: tuple[tuple[str, str, str, str, bool], ...] = (
    # (first header, last header, formula template, background, bold)
    ("Reviewed By", "Reviewed By",
     '=AND($%(review)s%(row)d<>"",$%(by)s%(row)d="")', "#FFF3CC", False),
    ("Employee Completion Review", "Proof Verified",
     '=AND($%(review)s%(row)d="COMPLETED_VERIFIED",'
     '$%(proof)s%(row)d<>"PROOF_SEEN")', "#FBE8E6", True),
)
