"""
Make the Team 18 operational workbook readable. Formatting only.

    python automation/style_team18_workbook.py                  # dry run
    python automation/style_team18_workbook.py --apply           # writes
    python automation/style_team18_workbook.py --apply --tabs "Today's Assignments"

What it changes
--------------
Column widths, row heights, header styling, alternating row bands, inner
horizontal borders, text wrap and alignment, frozen rows and columns, the
basic filter, and conditional formatting on status cells.

What it never changes
---------------------
A cell value, a formula, a data validation rule, a protected range, a tab
name, a column order, or anything in the database or an employee's own My
Work sheet. Every request it sends names an explicit `fields` mask under
`userEnteredFormat`, so a value or a dropdown cannot be overwritten even by
accident - `test_style_team18_workbook.py` asserts that statically.

It deletes no row, column or tab.

How it stays correct when a tab changes shape
---------------------------------------------
Every rule is keyed on the **header text**, read live from row 4, never on a
column position. So when the 15:00 run widens `15-00 EOD Validation` from 13
columns to 23, the same spec still finds `Decision` and `Reason` and styles
them, and a column this file has never heard of still gets a sensible width
from its name ("... At" is a timestamp, "Proof Link" is a link, and so on).

`run_live_checkpoint.py` calls `style_workbook()` after each live write, so
the formatting is reapplied to the shape that was just written rather than
decaying as the reports grow.

Idempotence
-----------
Running it twice changes nothing the second time. Banding and conditional
formatting are the only objects that could pile up, so before adding its own
it removes *only* the ones it recognises as its own: a band whose range it
would have created, and a rule whose condition value is one of the status
tokens in STATUS_COLOURS. A conditional format somebody else added is left
exactly where it is, and the dry run lists what would go.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "automation"))

HEADER_ROW = 4                 # 1-based: the real table header on every tab
FIRST_DATA_ROW = 5
BANNER_ROWS = 2                # row 1 title, row 2 the NOT VERIFIED note

# --- palette ---------------------------------------------------------------

NAVY = "#1E3A5F"
WHITE = "#FFFFFF"
BAND = "#F5F8FC"               # the "very light gray" alternate row
INK = "#1F2933"                # dark slate body text
MUTED = "#5B6B7C"
GRID = "#DCE3EC"               # subtle border
AUTO_COL = "#EEF2F7"           # "this column is written by the automation"

GREEN = "#E6F4EA"              # pale: the priority band, and generic "healthy"
GREEN_DONE = "#1E8E3E"         # DARK green: an employee's DONE claim, white text
GREEN_STRONG = "#0B5A26"       # darker still: VERIFIED, white AND bold
RED = "#FCE8E6"
AMBER = "#FFF4CE"
YELLOW = "#FFF7B2"             # clearly yellow, distinct from the amber
ORANGE = "#FFE5CC"
GREY = "#EFF1F3"
GREY_NEUTRAL = "#E6E8EB"

def text_on(bg: str) -> str:
    """WHITE or INK, whichever stays readable on `bg`.

    Added when DONE moved to a dark green. A status fill used to be pale, so the
    default dark body text was always fine; a dark fill with that same text is
    unreadable. Computing it from the colour rather than listing exceptions means
    a future palette change cannot reintroduce the problem.

    WCAG relative luminance, with the usual 0.5 split.
    """
    r, g, b = (int(bg[i:i + 2], 16) / 255 for i in (1, 3, 5))

    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    luminance = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    return WHITE if luminance < 0.5 else INK


#: status text -> background. The keys are matched case-insensitively and
#: whole-cell unless listed in CONTAINS_TOKENS.
#:
#: DONE is light green **as an employee's claim**. Verified completion is a
#: stronger green and bold, so a claim and a verification never look the
#: same even though both are green.
STATUS_COLOURS: dict[str, str] = {
    # evidenced / healthy
    "PASS": GREEN, "VERIFIED": GREEN_STRONG, "SYNCED": GREEN,
    "OK": GREEN, "ASSIGNED": GREEN, "VISIBLE": GREEN,
    "DELIVERED_AND_VISIBLE": GREEN, "NOTHING_TO_REVIEW": GREEN,
    "NOTHING TO REVIEW": GREEN, "VERIFIED_COMPLETED": GREEN_STRONG,
    # An employee's DONE claim is DARK green so it is visible at a glance on a
    # long tab. It is still NOT the same as a verification: VERIFIED is darker
    # again and bold, so the two can never be read as the same thing.
    "DONE": GREEN_DONE, "DONE_CLAIMED": GREEN_DONE, "VALIDATED": GREEN_DONE,
    # failure / held
    "FAIL": RED, "ERROR": RED, "QUALITY_HOLD": RED, "INCOMPLETE": RED,
    "HELD_BY_GATE_NOT_DELIVERED": RED, "LAYOUT_CHANGED": RED,
    "NOT_VISIBLE": RED, "P0": RED, "URGENT": RED,
    # needs a look
    "REVIEW": AMBER, "PARTIAL": AMBER, "REVIEW_NEEDED": AMBER,
    "REVIEW NEEDED": AMBER, "REVIEW_REQUIRED": AMBER,
    "REVIEW_CREATED_NOT_VISIBLE": AMBER, "CHALLENGE": AMBER,
    # PENDING_SYNC and NO ACTIONABLE TASK are here so the dead rules the
    # xlsx import left behind (NUMBER_EQ against text, which never matches)
    # are recognised as ours and replaced by rules that work.
    "PENDING_SYNC": AMBER,
    "LINK_PRESENT_NOT_INSPECTED": AMBER, "TASK": AMBER,
    # The Central Task Queue priority bands, in the words the employee sees
    # on their own sheet. Red is urgent, amber is due soon, yellow is the
    # ordinary one, green is later. The legacy P-codes keep the same colour
    # as the band they stand for, so an old row and a new one read alike.
    "🔴 URGENT": RED,
    "🟠 DUE SOON": ORANGE,
    "🟡 NEEDS TO BE DONE": YELLOW,
    "🟢 LATER": GREEN,
    "P2": YELLOW,
    # blocked / late
    "BLOCKED": ORANGE, "OVERDUE": ORANGE, "NOT_DONE": ORANGE,
    "IN_PROGRESS": ORANGE, "STARTED": ORANGE, "P1": ORANGE,
    "DUE SOON": ORANGE,
    # nothing can be concluded
    "NOT_VERIFIABLE": GREY, "SOURCE_UNAVAILABLE": GREY,
    "UNKNOWN_FEED_UNREADABLE": GREY, "LOADING": GREY, "EMPTY": GREY,
    "NO_UPDATE": GREY, "NO_UPDATE_FOUND": GREY, "NO UPDATE FOUND": GREY,
    "NO_TASK_IN_SCOPE": GREY, "NO TASK IN SCOPE": GREY,
    "NO_PROOF_LINK": GREY, "AS_OF_TIME_NOT_VERIFIABLE": GREY,
    "NOT_A_LINK": GREY, "UNSTRUCTURED": AMBER,
    "NO_ACTIONABLE_WORK": GREY, "SYSTEM_CLOSED": GREY,
    "NO ACTIONABLE TASK": GREY,
    "CLOSED_BEFORE_DELIVERY": GREY,
    "P3": GREEN,
    # escalation triggers (Escalation History, column Trigger). A feed
    # fault stays grey: it is never a finding about an employee.
    "CRITICAL_OVERDUE_P0": RED,
    "PARTIAL_OR_BLOCKED_1500": ORANGE,
    "NOT_DONE_1500": ORANGE,
    "NO_UPDATE_1500": AMBER,
    "DONE_WITHOUT_PROOF": AMBER,
    "UNSTRUCTURED_TASK_0900": AMBER,
    "MISSING_ASSIGNMENT_0900": AMBER,
    "SOURCE_FAILURE": GREY,
    # who assigned a task (Today's Assignments, column Attribution).
    # A named human is the strongest attribution there is here; a system is
    # ordinary and expected; nothing at all is grey.
    "HUMAN": GREEN,
    "SYSTEM": YELLOW,
    # recorded but deliberately not sent
    "SUPPRESSED_UNAPPROVED": GREY_NEUTRAL,
    "SUPPRESSED_DUPLICATE": GREY_NEUTRAL,
    "RECORDED_NOT_SENT": GREY_NEUTRAL,
}

#: Matched as "contains", because these arrive with a parenthesised reason
#: ("QUALITY_HOLD (MD-094): Q20") or a prefix.
CONTAINS_TOKENS = ("QUALITY_HOLD", "SUPPRESSED", "OVERDUE",
                   "SOURCE_UNAVAILABLE", "NOT_VERIFIABLE", "LOADING")

#: Bold the two that must never be mistaken for one another.
BOLD_TOKENS = ("VERIFIED_COMPLETED", "VERIFIED")

#: Conditional formatting is built one rule per COLOUR, not one per word.
#: A rule per token would be ~70 rules on a single column, which hits the
#: per-sheet rule ceiling and leaves a formatting pane nobody can read.
#: Each bucket becomes one CUSTOM_FORMULA rule per status column: exact
#: matches, plus SEARCH for the few tokens that arrive with a reason
#: appended ("QUALITY_HOLD (MD-094): Q20").
COLOUR_BUCKETS: tuple[tuple[str, str, bool], ...] = (
    ("verified", GREEN_STRONG, True),
    ("done", GREEN_DONE, False),
    ("good", GREEN, False),
    ("bad", RED, False),
    ("review", AMBER, False),
    ("ordinary", YELLOW, False),
    ("late", ORANGE, False),
    ("unknown", GREY, False),
    ("suppressed", GREY_NEUTRAL, False),
)

BUCKET_OF: dict[str, str] = {}
for _tok, _col in STATUS_COLOURS.items():
    BUCKET_OF[_tok] = {GREEN_STRONG: "verified", GREEN_DONE: "done",
                       GREEN: "good", RED: "bad",
                       AMBER: "review", YELLOW: "ordinary",
                       ORANGE: "late", GREY: "unknown",
                       GREY_NEUTRAL: "suppressed"}[_col]


def bucket_formula(bucket: str, col_letter: str) -> str:
    """One formula for every status in one colour, for one column.

    The column is absolute and the row relative, so the rule reads the cell
    it is colouring and nothing else.
    """
    cell = f"${col_letter}{FIRST_DATA_ROW}"
    exact = sorted(t for t, b in BUCKET_OF.items()
                   if b == bucket and t not in CONTAINS_TOKENS)
    loose = sorted(t for t in CONTAINS_TOKENS
                   if BUCKET_OF.get(t) == bucket)
    parts = [f'{cell}="{t}"' for t in exact]
    parts += [f'ISNUMBER(SEARCH("{t}",{cell}))' for t in loose]
    if not parts:
        return ""
    return f'=AND({cell}<>"",OR({",".join(parts)}))'

# --- column specs ----------------------------------------------------------

L, C, R = "LEFT", "CENTER", "RIGHT"

#: header text -> (width px, horizontal alignment, wrap)
#: Widths follow the content, never one size for everything.
COLUMN_SPEC: dict[str, tuple[int, str, bool]] = {
    "Work Date": (105, C, False),
    "Snapshot At": (170, C, False),
    "Cutoff At": (155, C, False),
    "Collected At": (155, C, False),
    "Actual Collected At": (155, C, False),
    "Assigned At": (155, C, False),
    "Generated At": (170, C, False),
    "Created At": (155, C, False),
    "Created at": (155, C, False),
    "Acknowledged At": (150, C, False),
    "Resolved At": (150, C, False),
    "Update Time": (185, C, False),
    "Employee": (165, L, False),
    "Assigned To": (150, L, False),
    "Publisher": (130, L, False),
    "Publisher / Created By": (220, L, True),
    "Staff ID": (80, C, False),
    "BP Task ID": (110, C, False),
    "Task ID": (115, C, False),
    "BP Ref (Phase 2)": (110, C, False),
    "Ref": (110, C, False),
    # A 40-character hash: no width makes it readable, so it gets just
    # enough to recognise ("2026-11-17:CRITICAL_OV...") and gives the rest
    # of its old width back to the frozen pane. The full value is still
    # there on click.
    "Escalation ID": (150, L, False),
    "Run Key": (235, L, False),
    "Checkpoint": (145, C, False),
    "Priority": (95, C, False),
    "Highest Priority": (110, C, False),
    "Deadline": (115, C, False),
    "Assignment Date": (125, C, False),
    "Due": (120, C, False),
    "When": (150, L, False),
    "Task Title": (330, L, True),
    "Task Title / Description": (380, L, True),
    "Task Title / Description ": (380, L, True),
    "Description": (360, L, True),
    "What to do": (360, L, True),
    "Instructions": (400, L, True),
    "Deliverable": (320, L, True),
    "Acceptance Criteria": (320, L, True),
    "Objective": (110, C, False),
    "Objective How": (340, L, True),
    "Reason": (420, L, True),
    "Exact Error / Reason": (420, L, True),
    "Note": (340, L, True),
    "Notes": (340, L, True),
    "Work Notes (col J)": (330, L, True),
    "Status (col A)": (125, C, False),
    "Status Read As": (165, C, False),
    "Proof Link (col K)": (260, L, False),
    "Evidence State": (200, C, False),
    "Proof Links (updates)": (125, C, False),
    "Assignment Source": (230, L, True),
    "Assigned By": (300, L, True),
    "Attribution": (120, C, False),
    "Employee Name": (185, L, False),
    "Team": (95, C, False),
    "My Work Sheet Link": (300, L, False),
    "Access / Verification Status": (420, L, True),
    "Last Verified At": (170, C, False),
    "Employee Sheet Visibility": (185, C, False),
    "PostgreSQL Status": (215, L, True),
    "Verification Result": (210, C, True),
    "Assignment QA Result": (175, C, False),
    "Feed Health": (130, C, False),
    "Feed": (120, C, False),
    "Decision": (165, C, False),
    "Current Status": (130, C, False),
    "Sync Status": (115, C, False),
    "Required Fields": (120, C, False),
    "Missing": (200, L, True),
    "State": (175, C, False),
    "Trigger": (205, C, False),
    "Tier": (60, C, False),
    "Recipient": (130, L, False),
    "Blocker": (320, L, True),
    "Source Row": (95, C, False),
    "Unresolved high-priority (feed band)": (260, L, True),
    "Unresolved P0/P1": (260, L, True),
    "Value £/week": (110, R, False),
    "Status": (130, C, False),
}

#: Anything not named above: decided from the header text, so a new column
#: is never left at a meaningless default.
def spec_for(header: str) -> tuple[int, str, bool]:
    if header in COLUMN_SPEC:
        return COLUMN_SPEC[header]
    h = header.strip().lower()
    if not h:
        return (100, C, False)
    if h.endswith(" at") or "time" in h or "date" in h:
        return (155, C, False)
    if "link" in h or "url" in h:
        return (260, L, False)
    if ("reason" in h or "detail" in h or "note" in h or "descri" in h
            or "error" in h):
        return (380, L, True)
    if "id" in h.split() or h.endswith(" id"):
        return (110, C, False)
    if "employee" in h or "person" in h or "name" in h:
        return (165, L, False)
    if any(w in h for w in ("tasks", "count", "total", "overdue", "done",
                            "claimed", "provided", "checked", "update",
                            "closed", "partial", "blocked", "sheet")):
        return (115, C, False)          # a numeric count
    return (150, L, False)


#: Which columns carry a status worth colouring, by header text.
STATUS_COLUMNS = {
    "Assignment QA Result", "Verification Result",
    "Employee Sheet Visibility", "PostgreSQL Status", "Feed Health", "Feed",
    "Decision", "Status", "Status (col A)", "Status Read As",
    "Evidence State", "Priority", "Highest Priority", "Current Status",
    "Sync Status", "Required Fields", "State", "Category", "Evidence",
    "Trigger", "Attribution",
}
#: Deliberately NOT coloured: "Update Time" and "When". Update Time holds
#: the same AS_OF_TIME_NOT_VERIFIABLE on every row, and When holds free
#: text from the feed; colouring either paints a whole column one shade and
#: tells the reader nothing.

#: Central Task Queue: the columns the automation fills, not the manager.
AUTO_WRITTEN_COLUMNS = {
    "Central Task Queue": {"BP Ref (Phase 2)", "Current Status",
                           "Created At", "Sync Status", "Required Fields",
                           "Missing"},
}

#: Frozen columns per tab: enough identity to read a wide row, no more.
#: 09-00 Assignment QA keeps the approved four and is never recomputed here.
FROZEN_COLUMNS = {
    "09-00 Assignment QA": 4,
    "Today's Assignments": 6,
    "Employee Task Updates": 5,
    "15-00 EOD Validation": 5,
    "Escalation History": 5,
    "Central Task Queue": 0,
    "Daily Archive Index": 0,
}

#: Tabs this script will not touch, whatever is asked.
SKIP_TABS: set[str] = set()

#: Rows that are reference material rather than records. Escalation History
#: carries five "(tier reference)" rows describing the escalation ladder;
#: they are deliberately kept (they are the tab's legend) but they are not
#: escalations, and left looking like data they invite someone to read them
#: as five suppressed escalations. They get their own faint, italic band.
#: This is the one case where colouring a whole row earns its keep.
LEGEND_MARKER = "(tier reference)"
LEGEND_BG = "#F0F2F5"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def rgb(hex_colour: str) -> dict:
    h = hex_colour.lstrip("#")
    return {"red": int(h[0:2], 16) / 255.0,
            "green": int(h[2:4], 16) / 255.0,
            "blue": int(h[4:6], 16) / 255.0}


def a1_col(n: int) -> str:
    out = ""
    while n:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _border(style="SOLID", colour=GRID) -> dict:
    return {"style": style, "color": rgb(colour)}


# --- row heights -----------------------------------------------------------
#
# `autoResizeDimensions` on ROWS was tried first and rejected: against the
# live sheet it left a 153-character cell in a 380 px wrapped column
# reporting 20 px and changed nothing when sent on its own, so there is no
# way to confirm from the API that the text is not being clipped. Guessing
# that Google will size it is not evidence, so the height is computed here
# from the content instead - deterministic, verifiable by reading it back,
# and recomputed on every styling pass (which runs after every write).

CHAR_PX = 6.0        # mean glyph width at font size 10
LINE_PX = 16         # one line of text
PAD_PX = 10          # breathing room above and below
MIN_ROW_PX = 32      # the "ordinary row" height
# The cap only ever binds on Central Task Queue, whose Instructions field
# is a manager's paragraph (the queue requires 80 characters and usually
# gets 900). Report tabs truncate at 300-400 characters, which needs 122 px
# at most, so raising the cap costs them nothing and stops the one tab that
# holds real prose from clipping it.
MAX_ROW_PX = 240


def lines_needed(text: str, width_px: int) -> int:
    """How many lines this cell takes in a column this wide."""
    if not text:
        return 1
    total = 0
    for para in str(text).split("\n"):
        per_line = max(1, int(width_px / CHAR_PX))
        total += max(1, -(-len(para) // per_line))      # ceil
    return total


def row_height(row: list, headers: list[str]) -> int:
    """The height a row needs: the tallest of its wrapped cells."""
    tallest = 1
    for j, header in enumerate(headers):
        px, _align, wrap = spec_for(header)
        if not wrap:
            continue
        cell = row[j] if j < len(row) else ""
        tallest = max(tallest, lines_needed(cell, px))
    return max(MIN_ROW_PX, min(MAX_ROW_PX, tallest * LINE_PX + PAD_PX))


def managed_rule(cf: dict) -> bool:
    """Is this conditional format one of ours, safe to replace?

    Only when every value it tests is a status token we manage. Anything
    else - a business rule somebody else added - is left alone.
    """
    rule = cf.get("booleanRule")
    if not rule:
        return False
    cond = rule.get("condition") or {}
    values = [(v.get("userEnteredValue") or "").strip()
              for v in (cond.get("values") or [])]
    if not values:
        return False
    if cond.get("type") == "CUSTOM_FORMULA":
        # One of ours: the bucket formula shape, carrying our own tokens.
        f = values[0]
        if not f.startswith("=AND($"):
            return False
        if f'"{LEGEND_MARKER}"' in f:
            return True
        return "OR(" in f and any(
            f'"{tok}"' in f for tok in STATUS_COLOURS)
    # The legacy rules written by the xlsx import: one token per rule, and
    # typed NUMBER_EQ against text, which never matches anything.
    known = {k.upper() for k in STATUS_COLOURS} | {
        k.upper() for k in CONTAINS_TOKENS}
    return all(v.upper() in known for v in values)


# ---------------------------------------------------------------------------
# the plan for one tab
# ---------------------------------------------------------------------------

def plan_tab(sheet_meta: dict, values: list[list[str]]) -> tuple[list, dict]:
    """Return (requests, report) for one tab. Sends nothing."""
    props = sheet_meta["properties"]
    title = props["title"]
    gid = props["sheetId"]
    grid = props.get("gridProperties", {})
    total_cols = grid.get("columnCount", 26)
    total_rows = grid.get("rowCount", 1000)

    header = values[HEADER_ROW - 1] if len(values) >= HEADER_ROW else []
    headers = [h.strip() for h in header]
    while headers and not headers[-1]:
        headers.pop()
    width = len(headers)

    data = [r for r in values[FIRST_DATA_ROW - 1:]
            if any((c or "").strip() for c in r)]
    last_data_row = FIRST_DATA_ROW + len(data) - 1 if data else HEADER_ROW

    report = {"tab": title, "headers": width, "data_rows": len(data),
              "requests": 0, "removed_bands": 0, "removed_rules": 0,
              "kept_foreign_rules": 0, "unmerged": 0, "skipped": None}

    if not width:
        report["skipped"] = "no header row 4, so nothing is styled"
        return [], report

    reqs: list[dict] = []
    full = {"sheetId": gid, "startRowIndex": 0, "endRowIndex": total_rows,
            "startColumnIndex": 0, "endColumnIndex": max(width, 1)}

    # -- frozen rows and columns ------------------------------------------
    frozen_cols = FROZEN_COLUMNS.get(title, 0)
    frozen_cols = min(frozen_cols, width)
    # A merge that crosses the freeze line is rejected by Google, so the
    # banner merges come out on any tab that freezes columns. The banner
    # text still reads across: every cell to its right is empty.
    if frozen_cols:
        for m in (sheet_meta.get("merges") or []):
            if m.get("startRowIndex", 0) < HEADER_ROW:
                reqs.append({"unmergeCells": {"range": m}})
                report["unmerged"] += 1
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": gid, "gridProperties": {
            "frozenRowCount": HEADER_ROW,
            "frozenColumnCount": frozen_cols}},
        "fields": ("gridProperties.frozenRowCount,"
                   "gridProperties.frozenColumnCount")}})

    # -- banner rows -------------------------------------------------------
    reqs.append({"repeatCell": {
        "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                  "startColumnIndex": 0, "endColumnIndex": max(width, 1)},
        "cell": {"userEnteredFormat": {
            "backgroundColor": rgb(NAVY),
            "verticalAlignment": "MIDDLE",
            "wrapStrategy": "CLIP",
            "textFormat": {"foregroundColor": rgb(WHITE), "bold": True,
                           "fontSize": 11}}},
        "fields": ("userEnteredFormat.backgroundColor,"
                   "userEnteredFormat.verticalAlignment,"
                   "userEnteredFormat.wrapStrategy,"
                   "userEnteredFormat.textFormat")}})
    reqs.append({"repeatCell": {
        "range": {"sheetId": gid, "startRowIndex": 1, "endRowIndex": 2,
                  "startColumnIndex": 0, "endColumnIndex": max(width, 1)},
        "cell": {"userEnteredFormat": {
            "backgroundColor": rgb(WHITE),
            "verticalAlignment": "MIDDLE",
            "wrapStrategy": "CLIP",
            "textFormat": {"foregroundColor": rgb(MUTED), "italic": True,
                           "bold": False, "fontSize": 9}}},
        "fields": ("userEnteredFormat.backgroundColor,"
                   "userEnteredFormat.verticalAlignment,"
                   "userEnteredFormat.wrapStrategy,"
                   "userEnteredFormat.textFormat")}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": 0, "endIndex": 1},
        "properties": {"pixelSize": 34}, "fields": "pixelSize"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": 1, "endIndex": 2},
        "properties": {"pixelSize": 30}, "fields": "pixelSize"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": 2, "endIndex": 3},
        "properties": {"pixelSize": 8}, "fields": "pixelSize"}})

    # -- the header row ----------------------------------------------------
    reqs.append({"repeatCell": {
        "range": {"sheetId": gid, "startRowIndex": HEADER_ROW - 1,
                  "endRowIndex": HEADER_ROW, "startColumnIndex": 0,
                  "endColumnIndex": width},
        "cell": {"userEnteredFormat": {
            "backgroundColor": rgb(NAVY),
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
            "wrapStrategy": "WRAP",
            "textFormat": {"foregroundColor": rgb(WHITE), "bold": True,
                           "fontSize": 10}}},
        "fields": ("userEnteredFormat.backgroundColor,"
                   "userEnteredFormat.horizontalAlignment,"
                   "userEnteredFormat.verticalAlignment,"
                   "userEnteredFormat.wrapStrategy,"
                   "userEnteredFormat.textFormat")}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": HEADER_ROW - 1, "endIndex": HEADER_ROW},
        "properties": {"pixelSize": 46}, "fields": "pixelSize"}})

    # -- one pass per column: width, alignment, wrap, body text -----------
    wraps_long_text = False
    for j, h in enumerate(headers):
        px, halign, wrap = spec_for(h)
        wraps_long_text = wraps_long_text or wrap
        reqs.append({"updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "COLUMNS",
                      "startIndex": j, "endIndex": j + 1},
            "properties": {"pixelSize": px}, "fields": "pixelSize"}})
        fmt = {"horizontalAlignment": halign,
               "verticalAlignment": "MIDDLE",
               "wrapStrategy": "WRAP" if wrap else "CLIP",
               "textFormat": {"foregroundColor": rgb(INK), "bold": False,
                              "italic": False, "fontSize": 10}}
        fields = ("userEnteredFormat.horizontalAlignment,"
                  "userEnteredFormat.verticalAlignment,"
                  "userEnteredFormat.wrapStrategy,"
                  "userEnteredFormat.textFormat")
        # Central Task Queue: shade the columns the automation fills, so a
        # manager can see at a glance which cells are theirs to type in.
        if h in AUTO_WRITTEN_COLUMNS.get(title, set()):
            fmt["backgroundColor"] = rgb(AUTO_COL)
            fields += ",userEnteredFormat.backgroundColor"
        reqs.append({"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                      "endRowIndex": total_rows,
                      "startColumnIndex": j, "endColumnIndex": j + 1},
            "cell": {"userEnteredFormat": fmt}, "fields": fields}})

    # -- alternating row bands --------------------------------------------
    band_range = {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                  "endRowIndex": max(last_data_row, FIRST_DATA_ROW) + 1,
                  "startColumnIndex": 0, "endColumnIndex": width}
    for b in (sheet_meta.get("bandedRanges") or []):
        r = b.get("range", {})
        if r.get("startRowIndex") == FIRST_DATA_ROW - 1:
            reqs.append({"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}})
            report["removed_bands"] += 1
    if data:
        reqs.append({"addBanding": {"bandedRange": {
            "range": band_range,
            "rowProperties": {"firstBandColor": rgb(WHITE),
                              "secondBandColor": rgb(BAND)}}}})
        # -- subtle horizontal rules over the real data extent only
        reqs.append({"updateBorders": {
            "range": band_range,
            "innerHorizontal": _border(),
            "top": _border(), "bottom": _border()}})

    # -- row heights -------------------------------------------------------
    # Every data row gets an explicit height: MIN_ROW_PX for an ordinary
    # row, taller only where a wrapped cell genuinely needs the lines. Runs
    # of equal height are sent as one request, so a 184-row tab costs a
    # handful of requests rather than 184.
    if data:
        if wraps_long_text:
            heights = [row_height(r, headers) for r in data]
        else:
            heights = [MIN_ROW_PX] * len(data)
        report["row_heights"] = {"min": min(heights), "max": max(heights),
                                 "distinct": len(set(heights))}
        start = 0
        for i in range(1, len(heights) + 1):
            if i == len(heights) or heights[i] != heights[start]:
                reqs.append({"updateDimensionProperties": {
                    "range": {"sheetId": gid, "dimension": "ROWS",
                              "startIndex": FIRST_DATA_ROW - 1 + start,
                              "endIndex": FIRST_DATA_ROW - 1 + i},
                    "properties": {"pixelSize": heights[start]},
                    "fields": "pixelSize"}})
                start = i

    # -- basic filter over the table, never over the banner ---------------
    reqs.append({"setBasicFilter": {"filter": {"range": {
        "sheetId": gid, "startRowIndex": HEADER_ROW - 1,
        "endRowIndex": max(last_data_row, HEADER_ROW),
        "startColumnIndex": 0, "endColumnIndex": width}}}})

    # -- conditional formatting on status cells ---------------------------
    for cf_index, cf in reversed(list(enumerate(
            sheet_meta.get("conditionalFormats") or []))):
        if managed_rule(cf):
            reqs.append({"deleteConditionalFormatRule":
                         {"sheetId": gid, "index": cf_index}})
            report["removed_rules"] += 1
        else:
            report["kept_foreign_rules"] += 1

    rule_rows = {"sheetId": gid, "startRowIndex": FIRST_DATA_ROW - 1,
                 "endRowIndex": total_rows}
    added = 0

    # Legend rows, if this tab has any. Added before the status rules so
    # that a status cell on a legend row still shows its own colour.
    if any((r[0] or "").strip() == LEGEND_MARKER for r in data if r):
        reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
            "ranges": [dict(rule_rows, startColumnIndex=0,
                            endColumnIndex=width)],
            "booleanRule": {
                "condition": {"type": "CUSTOM_FORMULA", "values": [
                    {"userEnteredValue":
                     f'=AND($A{FIRST_DATA_ROW}="{LEGEND_MARKER}")'}]},
                "format": {"backgroundColor": rgb(LEGEND_BG),
                           "textFormat": {"italic": True,
                                          "foregroundColor": rgb(MUTED)}}}}}})
        added += 1
        report["legend_rows"] = sum(
            1 for r in data if r and (r[0] or "").strip() == LEGEND_MARKER)

    status_cols = [j for j, h in enumerate(headers) if h in STATUS_COLUMNS]
    for j in status_cols:
        rng = dict(rule_rows, startColumnIndex=j, endColumnIndex=j + 1)
        letter = a1_col(j + 1)
        for bucket, colour, bold in COLOUR_BUCKETS:
            formula = bucket_formula(bucket, letter)
            if not formula:
                continue
            # The foreground is always stated, never left to the sheet's default:
            # a dark fill with default dark text is unreadable, which is exactly
            # what a dark DONE would have produced.
            fmt = {"backgroundColor": rgb(colour),
                   "textFormat": {"foregroundColor": rgb(text_on(colour)),
                                  "bold": bold}}
            reqs.append({"addConditionalFormatRule": {"index": 0, "rule": {
                "ranges": [rng],
                "booleanRule": {
                    "condition": {"type": "CUSTOM_FORMULA", "values": [
                        {"userEnteredValue": formula}]},
                    "format": fmt}}}})
            added += 1
    report["added_rules"] = added
    report["status_columns"] = [headers[j] for j in status_cols]
    report["frozen"] = {"rows": HEADER_ROW, "cols": frozen_cols}
    report["widths"] = {h: spec_for(h)[0] for h in headers}
    report["requests"] = len(reqs)
    return reqs, report


# ---------------------------------------------------------------------------
# applying
# ---------------------------------------------------------------------------

FIELDS = ("sheets(properties,merges,conditionalFormats,bandedRanges,"
          "protectedRanges,basicFilter),properties")


def http(client):
    """The HTTP client, whichever object we were handed.

    gspread's `Client` keeps it on `.http_client`; a `Spreadsheet` exposes
    it directly as `.client`. Taking either means callers need not know.
    """
    return getattr(client, "http_client", client)


def fetch(client, sheet_id: str) -> dict:
    return http(client).spreadsheets_get(sheet_id, params={"fields": FIELDS})


def style_workbook(book, *, tabs=None, apply=False, log=print,
                   values_by_tab=None) -> dict:
    """Style the workbook. `book` is a gspread Spreadsheet.

    Returns a report. With apply=False nothing is sent.

    `values_by_tab` lets the caller hand over values it has just written,
    so this function does not read them back a second time. Styling a tab
    cost two read requests (the worksheet lookup and a full read) purely to
    learn a shape the checkpoint already knew; with five tabs styled that
    was ten requests at the very end of a run, in the same minute as the
    writes. The 2026-11-19 09:00 run exhausted the per-minute read quota
    there and died on the next read. Nothing about the plan changes: the
    same values go to `plan_tab` either way.
    """
    import run_live_checkpoint as runner        # retry() lives there
    gcl = http(book.client)
    meta = runner.retry(lambda: fetch(gcl, book.id))
    wanted = set(tabs) if tabs else None
    known = dict(values_by_tab or {})

    all_requests: list[dict] = []
    reports = []
    for sheet_meta in meta["sheets"]:
        title = sheet_meta["properties"]["title"]
        if title in SKIP_TABS:
            continue
        if wanted is not None and title not in wanted:
            continue
        if title in known:
            values = [list(r) for r in known[title]]
        else:
            ws = runner.retry(lambda t=title: book.worksheet(t))
            values = runner.retry(lambda w=ws: w.get_all_values())
        reqs, report = plan_tab(sheet_meta, values)
        all_requests.extend(reqs)
        reports.append(report)
        log(f"  {title:<28} {report['data_rows']:>4} rows, "
            f"{report['headers']:>2} cols -> {report['requests']:>3} "
            f"requests"
            + (f"  [{report['skipped']}]" if report["skipped"] else ""))

    out = {"spreadsheet": meta["properties"]["title"],
           "tabs": reports, "requests": len(all_requests),
           "applied": False}
    if not apply or not all_requests:
        return out

    # Sheets caps a batch; send in chunks, each chunk retried on 429/5xx.
    CHUNK = 120
    for i in range(0, len(all_requests), CHUNK):
        part = all_requests[i:i + CHUNK]
        runner.retry(lambda p=part: gcl.batch_update(
            book.id, {"requests": p}))
    out["applied"] = True
    return out


def verify(book, tabs=None) -> dict:
    """Read the workbook back and report what actually took."""
    import run_live_checkpoint as runner
    meta = runner.retry(lambda: fetch(book.client, book.id))
    out = {}
    for s in meta["sheets"]:
        p = s["properties"]
        if tabs and p["title"] not in tabs:
            continue
        g = p.get("gridProperties", {})
        out[p["title"]] = {
            "frozenRows": g.get("frozenRowCount", 0),
            "frozenCols": g.get("frozenColumnCount", 0),
            "banded": len(s.get("bandedRanges") or []),
            "condFormats": len(s.get("conditionalFormats") or []),
            "basicFilter": bool(s.get("basicFilter")),
            "merges": len(s.get("merges") or []),
            "protected": len(s.get("protectedRanges") or []),
        }
    return out


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true",
                    help="send the formatting. Without it, nothing is sent.")
    ap.add_argument("--sheet-id", default=None)
    ap.add_argument("--expect-id", default=None,
                    help="refuse unless the target id starts with this")
    ap.add_argument("--tabs", nargs="*", default=None)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)

    import google_credentials as gc
    import run_live_checkpoint as runner

    try:
        sheet_id = runner.operational_sheet_id(args.sheet_id)
    except runner.RunError as exc:
        print(f"SETUP: {exc}")
        return 2
    if args.expect_id and not sheet_id.startswith(args.expect_id):
        print("REFUSED: the configured workbook is not the one named by "
              "--expect-id. Nothing was read or written.")
        return 2

    client = gc.authorize()
    book = client.open_by_key(sheet_id)
    print(f"workbook : {book.title}")
    print(f"mode     : {'APPLY' if args.apply else 'DRY RUN (nothing sent)'}")
    print()

    # Values before, so a formatting run can be proved not to have touched
    # a single cell.
    before = {ws.title: ws.get_all_values() for ws in book.worksheets()}

    out = style_workbook(book, tabs=args.tabs, apply=args.apply)
    print()
    print(f"{out['requests']} formatting requests "
          f"{'sent' if out['applied'] else 'planned'}")

    if args.apply:
        after = {ws.title: ws.get_all_values() for ws in book.worksheets()}
        changed = [t for t in before
                   if before[t] != after.get(t)]
        out["values_unchanged"] = not changed
        out["values_changed_tabs"] = changed
        print(f"values unchanged : {not changed}"
              + (f"  CHANGED: {changed}" if changed else ""))
        out["verified"] = verify(book, tabs=args.tabs)
        for title, v in out["verified"].items():
            print(f"  {title:<28} frozen r{v['frozenRows']}/c{v['frozenCols']}"
                  f"  bands={v['banded']}  CF={v['condFormats']}"
                  f"  filter={v['basicFilter']}  merges={v['merges']}")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(out, indent=2, default=str),
                             encoding="utf-8")
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
