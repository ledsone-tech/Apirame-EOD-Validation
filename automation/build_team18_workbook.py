"""
Build the Team 18 operational spreadsheet as an .xlsx, for upload to Google.

    python automation/build_team18_workbook.py
    python automation/build_team18_workbook.py --out my.xlsx --no-sample

Phase 1 has no database. This builds the complete, usable Google Sheets
interface on its own: eight tabs, editable entry areas, dropdowns, required
field checks, formulas, conditional formatting, frozen headers, filters and
an append-only archive.

Why .xlsx and not the Sheets API
--------------------------------
The authorised Google connector available here can create and convert Drive
files but cannot call `spreadsheets.batchUpdate`, which is what sets data
validation, conditional formatting, frozen panes and protected ranges. An
.xlsx carries all of those in the file itself, and Drive converts them into
the native Google equivalents on upload. So the workbook is built here with
every rule baked in, uploaded once, and comes out the other side as a real
Google Spreadsheet with working dropdowns and formatting.

The handful of things .xlsx cannot carry - protected ranges with named
editor lists, and saved filter views - are in
`09_Documentation/team18_sheet_setup.gs`, an Apps Script to run once on the
converted sheet.

Identity
--------
Phase 1 issues **temporary task ids** (`TMP-18-0001`), not BP references.
Only PostgreSQL can mint a BP reference, and Phase 2 will fill the BP Ref
column in. The temporary id is the stable key that every employee update
points at; row position is never an identity.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[1]
SL = ZoneInfo("Asia/Colombo")

sys.path.insert(0, str(ROOT / "04_Build"))
from collector import task_identity as ti        # noqa: E402
from collector import task_queue as tq           # noqa: E402

TITLE = "Yarl PH - Utharsika Team Central Task Queue & EOD"

TAB_QUEUE = "Central Task Queue"
TAB_UPDATES = "Employee Task Updates"
TAB_QA = "09-00 Assignment QA"
TAB_EOD = "15-00 EOD Validation"
TAB_PRIORITY = "Priority Task Summary"
TAB_ESC = "Escalation History"
TAB_ERRORS = "Validation Errors"
TAB_ARCHIVE = "Daily Archive Index"

TABS = (TAB_QUEUE, TAB_UPDATES, TAB_QA, TAB_EOD, TAB_PRIORITY, TAB_ESC,
        TAB_ERRORS, TAB_ARCHIVE)

#: Row layout shared by every tab.
R_TITLE, R_NOTE, R_BLANK, R_HEAD = 1, 2, 3, 4
R_DATA = 5

#: How many entry rows to pre-format with validation and formulas.
QUEUE_ROWS = 200
UPDATE_ROWS = 400

DISCLAIMER = (
    "NOT VERIFIED. This sheet reports what could be evidenced at the stated "
    "time. A DONE claim is not verified work. 'Nothing to review' is not an "
    "approval. A source failure is never a finding about an employee. "
    "No score, PASS or FAIL is issued."
)

EMPLOYEE_STATUSES = ["IN_PROGRESS", "PARTIAL", "BLOCKED", "DONE_CLAIMED",
                     "NOT_DONE"]
QUEUE_STATUSES = ["ASSIGNED", "ACKNOWLEDGED", "IN_PROGRESS", "PARTIAL",
                  "BLOCKED", "DONE_CLAIMED", "NOT_DONE",
                  "VERIFIED_COMPLETED", "REVIEW_REQUIRED", "CANCELLED",
                  "SYSTEM_CLOSED"]

# --- palette --------------------------------------------------------------
C_TITLE = "1F3864"
C_HEAD = "2F5496"
C_BAND = "F2F5FA"
C_WARN = "FFF2CC"
C_BAD = "FCE4E4"
C_GOOD = "E6F4EA"
C_LOCK = "EDEDED"

F_TITLE = Font(bold=True, size=13, color="FFFFFF")
F_HEAD = Font(bold=True, size=10, color="FFFFFF")
F_NOTE = Font(italic=True, size=9, color="595959")
F_BODY = Font(size=10)
F_LOCK = Font(size=10, color="3C3C3C")

THIN = Side(style="thin", color="BFBFBF")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def _banner(ws, ncols: int, subtitle: str) -> None:
    ws.cell(R_TITLE, 1, f"{TITLE}  |  {subtitle}")
    ws.cell(R_TITLE, 1).font = F_TITLE
    ws.cell(R_TITLE, 1).fill = PatternFill("solid", fgColor=C_TITLE)
    ws.merge_cells(start_row=R_TITLE, start_column=1,
                   end_row=R_TITLE, end_column=ncols)
    ws.row_dimensions[R_TITLE].height = 24

    ws.cell(R_NOTE, 1, DISCLAIMER)
    ws.cell(R_NOTE, 1).font = F_NOTE
    ws.cell(R_NOTE, 1).alignment = Alignment(vertical="top", wrap_text=False)
    ws.merge_cells(start_row=R_NOTE, start_column=1,
                   end_row=R_NOTE, end_column=ncols)


def _header(ws, headers: list[str], widths: list[int]) -> None:
    for i, (h, w) in enumerate(zip(headers, widths), start=1):
        c = ws.cell(R_HEAD, i, h)
        c.font = F_HEAD
        c.fill = PatternFill("solid", fgColor=C_HEAD)
        c.alignment = Alignment(vertical="center", wrap_text=True)
        c.border = BORDER
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.row_dimensions[R_HEAD].height = 30
    ws.freeze_panes = ws.cell(R_DATA, 1)
    ws.auto_filter.ref = (f"A{R_HEAD}:"
                          f"{get_column_letter(len(headers))}{R_HEAD}")


def _dv(ws, formula: str, col: str, last_row: int, *, title: str,
        prompt: str, strict: bool = True) -> None:
    dv = DataValidation(type="list", formula1=formula, allow_blank=True,
                        showDropDown=False, showErrorMessage=strict)
    dv.errorTitle = title
    dv.error = prompt
    dv.promptTitle = title
    dv.prompt = prompt
    ws.add_data_validation(dv)
    dv.add(f"{col}{R_DATA}:{col}{last_row}")


def _band(ws, ncols: int, last_row: int) -> None:
    """Readable banding plus borders over the whole entry area."""
    for r in range(R_DATA, last_row + 1):
        for c in range(1, ncols + 1):
            cell = ws.cell(r, c)
            cell.border = BORDER
            cell.font = F_BODY
            if r % 2 == 0:
                cell.fill = PatternFill("solid", fgColor=C_BAND)


def _lock(ws, cols: list[int], last_row: int) -> None:
    """Shade a generated column so nobody types into a formula."""
    for c in cols:
        for r in range(R_DATA, last_row + 1):
            cell = ws.cell(r, c)
            cell.fill = PatternFill("solid", fgColor=C_LOCK)
            cell.font = F_LOCK


# ===========================================================================
# 1. Central Task Queue
# ===========================================================================

# Objective, Objective How and Value £/week exist because the live Prime
# gate demands them: MD-094 Q19 holds any TASK or URGENT without an
# objective and 20+ characters saying how, and MD-067 Q2 holds one with no
# value, no time saved and no honest NOT_MEASURED. Without these three
# columns every task published here would be accepted into
# person_board_post, immediately closed with QUALITY_HOLD, and would never
# reach the employee - which looks like success and is not.
QUEUE_HEADERS = [
    "Task ID", "BP Ref (Phase 2)", "Assigned To", "Publisher", "Task Title",
    "Instructions", "Deliverable", "Acceptance Criteria", "Priority",
    "Objective", "Objective How", "Value £/week",
    "Assignment Date", "Deadline", "Current Status", "Created At",
    "Sync Status", "Required Fields", "Missing",
]
QUEUE_WIDTHS = [13, 15, 14, 13, 30, 34, 30, 30, 9,
                11, 34, 12,
                15, 17, 18, 17, 14, 14, 38]

# Column letters, for the formulas below.
Q = {h: get_column_letter(i)
     for i, h in enumerate(QUEUE_HEADERS, start=1)}


def build_queue(wb, cfg, names, publishers, sample):
    ws = wb.create_sheet(TAB_QUEUE)
    last = R_DATA + QUEUE_ROWS - 1
    _banner(ws, len(QUEUE_HEADERS),
            "Tab 1 of 8 - task entry. Only Sathees, Utharsika and MD may "
            "add rows. Task ID is issued once and never reused.")
    _header(ws, QUEUE_HEADERS, QUEUE_WIDTHS)
    _band(ws, len(QUEUE_HEADERS), last)

    _dv(ws, '"' + ",".join(names) + '"', Q["Assigned To"], last,
        title="Assigned To",
        prompt="One of the five Team 18 members.")
    _dv(ws, '"' + ",".join(publishers) + '"', Q["Publisher"], last,
        title="Publisher",
        prompt="Only Sathees, Utharsika or MD may publish a task.")
    _dv(ws, '"OBJ-1,OBJ-2,BOTH"', Q["Objective"], last, title="Objective",
        prompt="MD-094: does this save staff time (OBJ-1) or raise value "
               "per hour (OBJ-2)? BOTH is allowed. Required - without it "
               "the task is held and never reaches the person.")
    _dv(ws, '"P0,P1,P2,P3"', Q["Priority"], last, title="Priority",
        prompt="P0 Critical, P1 High, P2 Normal, P3 Low. P0 needs a "
               "justification in Instructions.")
    _dv(ws, '"' + ",".join(QUEUE_STATUSES) + '"', Q["Current Status"], last,
        title="Current Status",
        prompt="Set by the workflow. VERIFIED_COMPLETED may only be set by "
               "a verifier who is not the assignee.")
    _dv(ws, '"' + ",".join(ti.SYNC_STATES) + '"', Q["Sync Status"], last,
        title="Sync Status",
        prompt="PENDING_SYNC until Phase 2 writes the task to PostgreSQL.")

    # Required-field check and the list of what is missing. Both are
    # formulas, so they cannot be talked out of.
    required = [("Assigned To", "assignee"), ("Publisher", "publisher"),
                ("Task Title", "title"), ("Instructions", "instructions"),
                ("Deliverable", "deliverable"),
                ("Acceptance Criteria", "acceptance criteria"),
                ("Priority", "priority"),
                ("Objective", "objective (OBJ-1/OBJ-2/BOTH)"),
                ("Objective How", "objective how"),
                ("Assignment Date", "assigned date"),
                ("Deadline", "deadline")]
    for r in range(R_DATA, last + 1):
        anyfill = "COUNTA(" + ",".join(
            f"{Q[h]}{r}" for h, _ in required) + ")"
        missing = ",".join(
            f'IF({Q[h]}{r}="","{label}","")' for h, label in required)
        deadline_bad = (f'IF(AND({Q["Deadline"]}{r}<>"",'
                        f'{Q["Assignment Date"]}{r}<>"",'
                        f'{Q["Deadline"]}{r}<{Q["Assignment Date"]}{r}),'
                        f'"deadline before assignment","")')
        ws.cell(r, QUEUE_HEADERS.index("Missing") + 1,
                f'=IF({anyfill}=0,"",'
                f'TEXTJOIN(", ",TRUE,{missing},{deadline_bad}))')
        ws.cell(r, QUEUE_HEADERS.index("Required Fields") + 1,
                f'=IF({anyfill}=0,"",'
                f'IF({Q["Missing"]}{r}="","OK","INCOMPLETE"))')
        # Task ID is a value, not a formula: a formula would recalculate
        # and an id must never change. It is issued by
        # automation/issue_task_ids.py and shaded below as generated, so
        # nobody types one.
        ws.cell(r, QUEUE_HEADERS.index("Created At") + 1).number_format = \
            "yyyy-mm-dd hh:mm"
        ws.cell(r, QUEUE_HEADERS.index("Assignment Date") + 1).number_format \
            = "yyyy-mm-dd"
        ws.cell(r, QUEUE_HEADERS.index("Deadline") + 1).number_format = \
            "yyyy-mm-dd hh:mm"

    _lock(ws, [QUEUE_HEADERS.index("Task ID") + 1,
               QUEUE_HEADERS.index("Required Fields") + 1,
               QUEUE_HEADERS.index("Missing") + 1,
               QUEUE_HEADERS.index("BP Ref (Phase 2)") + 1], last)

    rng = lambda col: f"{col}{R_DATA}:{col}{last}"      # noqa: E731

    # Required-field warning, on the whole row's status cell.
    ws.conditional_formatting.add(
        rng(Q["Required Fields"]),
        CellIsRule(operator="equal", formula=['"INCOMPLETE"'],
                   fill=PatternFill("solid", fgColor=C_WARN)))
    ws.conditional_formatting.add(
        rng(Q["Required Fields"]),
        CellIsRule(operator="equal", formula=['"OK"'],
                   fill=PatternFill("solid", fgColor=C_GOOD)))

    # Priority colour coding.
    for code, colour in (("P0", "F4B6B6"), ("P1", "FBD9A5"),
                         ("P2", "DCE6F1"), ("P3", "E8E8E8")):
        ws.conditional_formatting.add(
            rng(Q["Priority"]),
            CellIsRule(operator="equal", formula=[f'"{code}"'],
                       fill=PatternFill("solid", fgColor=colour)))

    # An overdue, still-open task.
    ws.conditional_formatting.add(
        rng(Q["Deadline"]),
        FormulaRule(
            formula=[f'AND({Q["Deadline"]}{R_DATA}<>"",'
                     f'{Q["Deadline"]}{R_DATA}<NOW(),'
                     f'NOT(OR({Q["Current Status"]}{R_DATA}='
                     f'"VERIFIED_COMPLETED",'
                     f'{Q["Current Status"]}{R_DATA}="CANCELLED",'
                     f'{Q["Current Status"]}{R_DATA}="SYSTEM_CLOSED")))'],
            fill=PatternFill("solid", fgColor=C_BAD)))

    # A duplicate task id.
    ws.conditional_formatting.add(
        rng(Q["Task ID"]),
        FormulaRule(
            formula=[f'AND({Q["Task ID"]}{R_DATA}<>"",'
                     f'COUNTIF({rng(Q["Task ID"])},'
                     f'{Q["Task ID"]}{R_DATA})>1)'],
            fill=PatternFill("solid", fgColor=C_BAD)))

    # Not yet in PostgreSQL.
    ws.conditional_formatting.add(
        rng(Q["Sync Status"]),
        CellIsRule(operator="equal", formula=['"PENDING_SYNC"'],
                   fill=PatternFill("solid", fgColor=C_WARN)))

    if sample:
        for i, row in enumerate(sample_queue(), start=R_DATA):
            for j, v in enumerate(row, start=1):
                ws.cell(i, j, v)
    return ws


# ===========================================================================
# 2. Employee Task Updates
# ===========================================================================

UPD_HEADERS = [
    "Update ID", "Task ID", "Employee", "Status", "Work Notes", "Proof Link",
    "Updated At", "Validation Result", "Why",
]
UPD_WIDTHS = [12, 13, 14, 15, 44, 30, 18, 18, 44]
U = {h: get_column_letter(i) for i, h in enumerate(UPD_HEADERS, start=1)}


def build_updates(wb, names, sample):
    ws = wb.create_sheet(TAB_UPDATES)
    last = R_DATA + UPDATE_ROWS - 1
    qlast = R_DATA + QUEUE_ROWS - 1
    _banner(ws, len(UPD_HEADERS),
            "Tab 2 of 8 - employees record their own progress. Always pick "
            "the Task ID; never rely on the row position.")
    _header(ws, UPD_HEADERS, UPD_WIDTHS)
    _band(ws, len(UPD_HEADERS), last)

    _dv(ws, '"' + ",".join(names) + '"', U["Employee"], last,
        title="Employee", prompt="You may only update your own tasks.")
    _dv(ws, '"' + ",".join(EMPLOYEE_STATUSES) + '"', U["Status"], last,
        title="Status",
        prompt="PARTIAL, BLOCKED and NOT_DONE need a reason in Work Notes. "
               "DONE_CLAIMED is a claim, not verified work.")
    # Task ID is chosen from the queue's issued ids.
    dv = DataValidation(
        type="list",
        formula1=f"='{TAB_QUEUE}'!${Q['Task ID']}${R_DATA}:"
                 f"${Q['Task ID']}${qlast}",
        allow_blank=True, showDropDown=False, showErrorMessage=True)
    dv.errorTitle = "Task ID"
    dv.error = "Pick a Task ID that exists in the Central Task Queue."
    dv.promptTitle = "Task ID"
    dv.prompt = "The stable id of the task this update is about."
    ws.add_data_validation(dv)
    dv.add(f"{U['Task ID']}{R_DATA}:{U['Task ID']}{last}")

    qid = f"'{TAB_QUEUE}'!${Q['Task ID']}${R_DATA}:${Q['Task ID']}${qlast}"
    qwho = f"'{TAB_QUEUE}'!${Q['Assigned To']}${R_DATA}:" \
           f"${Q['Assigned To']}${qlast}"

    for r in range(R_DATA, last + 1):
        exists = f'COUNTIF({qid},{U["Task ID"]}{r})'
        owner = f'IFERROR(INDEX({qwho},MATCH({U["Task ID"]}{r},{qid},0)),"")'
        checks = ",".join([
            # The task must exist.
            f'IF(AND({U["Task ID"]}{r}<>"",{exists}=0),'
            f'"task id not in the queue","")',
            # It must be the employee's own task.
            f'IF(AND({U["Task ID"]}{r}<>"",{U["Employee"]}{r}<>"",'
            f'{exists}>0,{owner}<>{U["Employee"]}{r}),'
            f'"this task belongs to "&{owner},"")',
            # Reasons where reasons are mandatory.
            f'IF(AND(OR({U["Status"]}{r}="PARTIAL",'
            f'{U["Status"]}{r}="BLOCKED",{U["Status"]}{r}="NOT_DONE"),'
            f'{U["Work Notes"]}{r}=""),"a reason is required","")',
            # A DONE claim with no proof is not a failure, but it is a gap.
            f'IF(AND({U["Status"]}{r}="DONE_CLAIMED",'
            f'{U["Proof Link"]}{r}=""),"no proof link - stays REVIEW","")',
            # Missing basics.
            f'IF(AND({U["Status"]}{r}<>"",{U["Employee"]}{r}=""),'
            f'"employee missing","")',
            f'IF(AND({U["Status"]}{r}<>"",{U["Task ID"]}{r}=""),'
            f'"task id missing","")',
        ])
        anyfill = (f'COUNTA({U["Task ID"]}{r},{U["Employee"]}{r},'
                   f'{U["Status"]}{r})')
        ws.cell(r, UPD_HEADERS.index("Why") + 1,
                f'=IF({anyfill}=0,"",TEXTJOIN("; ",TRUE,{checks}))')
        ws.cell(r, UPD_HEADERS.index("Validation Result") + 1,
                f'=IF({anyfill}=0,"",IF({U["Why"]}{r}="","OK","CHECK"))')
        ws.cell(r, UPD_HEADERS.index("Updated At") + 1).number_format = \
            "yyyy-mm-dd hh:mm"

    _lock(ws, [UPD_HEADERS.index("Validation Result") + 1,
               UPD_HEADERS.index("Why") + 1], last)

    rng = lambda col: f"{col}{R_DATA}:{col}{last}"      # noqa: E731
    ws.conditional_formatting.add(
        rng(U["Validation Result"]),
        CellIsRule(operator="equal", formula=['"CHECK"'],
                   fill=PatternFill("solid", fgColor=C_WARN)))
    ws.conditional_formatting.add(
        rng(U["Validation Result"]),
        CellIsRule(operator="equal", formula=['"OK"'],
                   fill=PatternFill("solid", fgColor=C_GOOD)))
    for status, colour in (("BLOCKED", "F4B6B6"), ("NOT_DONE", "F4B6B6"),
                           ("PARTIAL", "FBD9A5"),
                           ("DONE_CLAIMED", "DCE6F1"),
                           ("IN_PROGRESS", "EDEDED")):
        ws.conditional_formatting.add(
            rng(U["Status"]),
            CellIsRule(operator="equal", formula=[f'"{status}"'],
                       fill=PatternFill("solid", fgColor=colour)))

    if sample:
        for i, row in enumerate(sample_updates(), start=R_DATA):
            for j, v in enumerate(row, start=1):
                ws.cell(i, j, v)
    return ws


# ===========================================================================
# 3 and 4. The two checkpoints, by employee
# ===========================================================================

QA_HEADERS = ["Work Date", "Employee", "Assigned", "Structured",
              "Incomplete", "Overdue", "Highest Priority", "Updates Today",
              "Result", "Note"]
QA_WIDTHS = [13, 14, 10, 11, 11, 10, 15, 14, 20, 52]

#: The four claim columns count UPDATE ROWS of that status, not tasks: a
#: task can be updated more than once in a day. "No Update" is counted per
#: TASK, because that is the number anyone would read as an accusation.
EOD_HEADERS = ["Work Date", "Employee", "Tasks In Scope",
               "Done Claimed (updates)", "Proof Links (updates)",
               "Partial (updates)", "Blocked (updates)",
               "Not Done (updates)", "No Update (tasks)", "System Closed",
               "Unresolved P0/P1", "Decision", "Note"]
EOD_WIDTHS = [13, 14, 13, 15, 15, 11, 11, 11, 13, 13, 15, 20, 52]


def _checkpoint_refs():
    qlast = R_DATA + QUEUE_ROWS - 1
    ulast = R_DATA + UPDATE_ROWS - 1
    q = lambda h: (f"'{TAB_QUEUE}'!${Q[h]}${R_DATA}:${Q[h]}${qlast}")  # noqa
    u = lambda h: (f"'{TAB_UPDATES}'!${U[h]}${R_DATA}:${U[h]}${ulast}")  # noqa
    return q, u


def build_qa(wb, names):
    ws = wb.create_sheet(TAB_QA)
    _banner(ws, len(QA_HEADERS),
            "Tab 3 of 8 - the 09:00 Asia/Colombo assignment check. "
            "Recorded, not scored. 'No new task today' is not 'no work'.")
    _header(ws, QA_HEADERS, QA_WIDTHS)
    q, u = _checkpoint_refs()
    last = R_DATA + len(names) - 1
    _band(ws, len(QA_HEADERS), last)

    for i, name in enumerate(names):
        r = R_DATA + i
        ws.cell(r, 1, "=TODAY()").number_format = "yyyy-mm-dd"
        ws.cell(r, 2, name)
        who = f'$B{r}'
        open_ = (f'COUNTIFS({q("Assigned To")},{who},'
                 f'{q("Current Status")},"<>VERIFIED_COMPLETED",'
                 f'{q("Current Status")},"<>CANCELLED",'
                 f'{q("Current Status")},"<>SYSTEM_CLOSED")')
        ws.cell(r, 3, f"={open_}")
        # Structured and Incomplete count the SAME population as Assigned -
        # open, actionable tasks. Counting all of a person's tasks here
        # would let "Structured" exceed "Assigned" as soon as one task was
        # completed.
        still_open = (f'{q("Current Status")},"<>VERIFIED_COMPLETED",'
                      f'{q("Current Status")},"<>CANCELLED",'
                      f'{q("Current Status")},"<>SYSTEM_CLOSED"')
        ws.cell(r, 4, f'=COUNTIFS({q("Assigned To")},{who},'
                      f'{q("Required Fields")},"OK",{still_open})')
        ws.cell(r, 5, f'=COUNTIFS({q("Assigned To")},{who},'
                      f'{q("Required Fields")},"INCOMPLETE",{still_open})')
        ws.cell(r, 6, f'=SUMPRODUCT(({q("Assigned To")}={who})*'
                      f'({q("Deadline")}<>"")*({q("Deadline")}<NOW())*'
                      f'({q("Current Status")}<>"VERIFIED_COMPLETED")*'
                      f'({q("Current Status")}<>"CANCELLED")*'
                      f'({q("Current Status")}<>"SYSTEM_CLOSED"))')
        # Highest priority. MINIFS returns 0 over a text column, so the
        # codes are tested in order instead.
        open_f = (f'{q("Current Status")},"<>VERIFIED_COMPLETED",'
                  f'{q("Current Status")},"<>CANCELLED",'
                  f'{q("Current Status")},"<>SYSTEM_CLOSED"')
        highest = '""'
        for code in reversed(["P0", "P1", "P2", "P3"]):
            highest = (f'IF(COUNTIFS({q("Assigned To")},{who},'
                       f'{q("Priority")},"{code}",{open_f})>0,"{code}",'
                       f'{highest})')
        ws.cell(r, 7, f"={highest}")
        ws.cell(r, 8, f'=COUNTIFS({u("Employee")},{who},'
                      f'{u("Updated At")},">="&TODAY())')
        ws.cell(r, 9,
                f'=IF($E{r}>0,"UNSTRUCTURED",'
                f'IF($C{r}=0,"NO ACTIONABLE TASK","ASSIGNED"))')
        ws.cell(r, 10,
                f'=IF($C{r}=0,'
                f'"Recorded only. The 09:00 compliance rule is not approved '
                f'(Q6), and a quiet feed is not a quiet employee.",'
                f'IF($E{r}>0,"See the Missing column on the queue tab.",'
                f'$C{r}&" open and actionable, "&$F{r}&" overdue."))')
    _lock(ws, list(range(1, len(QA_HEADERS) + 1)), last)
    rng = f"I{R_DATA}:I{last}"
    ws.conditional_formatting.add(rng, CellIsRule(
        operator="equal", formula=['"UNSTRUCTURED"'],
        fill=PatternFill("solid", fgColor=C_WARN)))
    ws.conditional_formatting.add(rng, CellIsRule(
        operator="equal", formula=['"NO ACTIONABLE TASK"'],
        fill=PatternFill("solid", fgColor=C_BAD)))
    ws.conditional_formatting.add(rng, CellIsRule(
        operator="equal", formula=['"ASSIGNED"'],
        fill=PatternFill("solid", fgColor=C_GOOD)))
    return ws


def build_eod(wb, names):
    ws = wb.create_sheet(TAB_EOD)
    _banner(ws, len(EOD_HEADERS),
            "Tab 4 of 8 - the 15:00 Asia/Colombo EOD check. A DONE claim is "
            "never verified work, and a system closure is never credited.")
    _header(ws, EOD_HEADERS, EOD_WIDTHS)
    q, u = _checkpoint_refs()
    last = R_DATA + len(names) - 1
    _band(ws, len(EOD_HEADERS), last)

    for i, name in enumerate(names):
        r = R_DATA + i
        who = f"$B{r}"
        ws.cell(r, 1, "=TODAY()").number_format = "yyyy-mm-dd"
        ws.cell(r, 2, name)
        ws.cell(r, 3, f'=COUNTIFS({q("Assigned To")},{who})')
        for col, status in ((4, "DONE_CLAIMED"), (6, "PARTIAL"),
                            (7, "BLOCKED"), (8, "NOT_DONE")):
            ws.cell(r, col, f'=COUNTIFS({u("Employee")},{who},'
                            f'{u("Status")},"{status}")')
        ws.cell(r, 5, f'=COUNTIFS({u("Employee")},{who},'
                      f'{u("Proof Link")},"?*")')
        # No update, counted PER TASK and only crediting an update filed by
        # the task's own assignee. Two weaker versions were wrong:
        #   counting the person's update rows let an update filed against
        #   someone else's task cover one of their own;
        #   matching on task id alone let somebody else's misfiled update
        #   mask the assignee's missing one.
        # Both are the F-12 failure reappearing inside a formula.
        ws.cell(r, 9, f'=SUMPRODUCT(({q("Assigned To")}={who})*'
                      f'({q("Task ID")}<>"")*'
                      f'({q("Current Status")}<>"SYSTEM_CLOSED")*'
                      f'({q("Current Status")}<>"CANCELLED")*'
                      f'(COUNTIFS({u("Task ID")},{q("Task ID")},'
                      f'{u("Employee")},{who})=0))')
        ws.cell(r, 10, f'=COUNTIFS({q("Assigned To")},{who},'
                       f'{q("Current Status")},"SYSTEM_CLOSED")'
                       f'+COUNTIFS({q("Assigned To")},{who},'
                       f'{q("Current Status")},"CANCELLED")')
        ws.cell(r, 11, f'=SUMPRODUCT(({q("Assigned To")}={who})*'
                       f'(({q("Priority")}="P0")+({q("Priority")}="P1"))*'
                       f'({q("Current Status")}<>"VERIFIED_COMPLETED")*'
                       f'({q("Current Status")}<>"CANCELLED")*'
                       f'({q("Current Status")}<>"SYSTEM_CLOSED"))')
        ws.cell(r, 12,
                f'=IF($C{r}=0,"NO TASK IN SCOPE",'
                f'IF(OR($D{r}>0,$F{r}>0,$G{r}>0,$H{r}>0),"REVIEW NEEDED",'
                f'IF($I{r}>0,"NO UPDATE FOUND","NOTHING TO REVIEW")))')
        ws.cell(r, 13,
                f'=IF($C{r}=0,"No task in scope. This is not the same as no '
                f'work.",TEXTJOIN("; ",TRUE,'
                f'IF($D{r}>0,$D{r}&" claimed done (proof unchecked)",""),'
                f'IF($F{r}>0,$F{r}&" partial",""),'
                f'IF($G{r}>0,$G{r}&" blocked",""),'
                f'IF($H{r}>0,$H{r}&" not done",""),'
                f'IF($I{r}>0,$I{r}&" with no update",""),'
                f'IF($J{r}>0,$J{r}&" closed by the system, not credited","")'
                f'))')
    _lock(ws, list(range(1, len(EOD_HEADERS) + 1)), last)
    rng = f"L{R_DATA}:L{last}"
    for value, colour in (("REVIEW NEEDED", C_WARN),
                          ("NO UPDATE FOUND", C_BAD),
                          ("NOTHING TO REVIEW", C_GOOD)):
        ws.conditional_formatting.add(rng, CellIsRule(
            operator="equal", formula=[f'"{value}"'],
            fill=PatternFill("solid", fgColor=colour)))
    return ws


# ===========================================================================
# 5. Priority Task Summary
# ===========================================================================

PRI_HEADERS = ["Employee", "P0 Open", "P1 Open", "P2 Open", "P3 Open",
               "No Priority", "Overdue", "Earliest Deadline", "Next Task",
               "Note"]
PRI_WIDTHS = [14, 9, 9, 9, 9, 12, 10, 19, 14, 46]


def build_priority(wb, names):
    ws = wb.create_sheet(TAB_PRIORITY)
    _banner(ws, len(PRI_HEADERS),
            "Tab 5 of 8 - what each person should work on first. "
            "Order: priority, then deadline, then assignment time.")
    _header(ws, PRI_HEADERS, PRI_WIDTHS)
    q, _ = _checkpoint_refs()
    last = R_DATA + len(names) - 1
    _band(ws, len(PRI_HEADERS), last)

    for i, name in enumerate(names):
        r = R_DATA + i
        who = f"$A{r}"
        ws.cell(r, 1, name)
        open_filter = (f'{q("Current Status")},"<>VERIFIED_COMPLETED",'
                       f'{q("Current Status")},"<>CANCELLED",'
                       f'{q("Current Status")},"<>SYSTEM_CLOSED"')
        for col, code in ((2, "P0"), (3, "P1"), (4, "P2"), (5, "P3")):
            ws.cell(r, col, f'=COUNTIFS({q("Assigned To")},{who},'
                            f'{q("Priority")},"{code}",{open_filter})')
        ws.cell(r, 6, f'=COUNTIFS({q("Assigned To")},{who},'
                      f'{q("Priority")},"",{open_filter})')
        ws.cell(r, 7, f'=SUMPRODUCT(({q("Assigned To")}={who})*'
                      f'({q("Deadline")}<>"")*({q("Deadline")}<NOW())*'
                      f'({q("Current Status")}<>"VERIFIED_COMPLETED")*'
                      f'({q("Current Status")}<>"CANCELLED")*'
                      f'({q("Current Status")}<>"SYSTEM_CLOSED"))')
        c = ws.cell(r, 8, f'=IFERROR(MINIFS({q("Deadline")},'
                          f'{q("Assigned To")},{who},{open_filter}),"")')
        c.number_format = "yyyy-mm-dd hh:mm"
        ws.cell(r, 9, f'=IFERROR(INDEX({q("Task ID")},'
                      f'MATCH(1,({q("Assigned To")}={who})*'
                      f'({q("Deadline")}=$H{r}),0)),"")')
        ws.cell(r, 10,
                f'=IF(SUM($B{r}:$F{r})=0,"Nothing open.",'
                f'IF($B{r}>0,"P0 open - start here.",'
                f'IF($G{r}>0,$G{r}&" overdue.",'
                f'"Work "&$I{r}&" first.")))')
    _lock(ws, list(range(1, len(PRI_HEADERS) + 1)), last)
    ws.conditional_formatting.add(
        f"B{R_DATA}:B{last}",
        CellIsRule(operator="greaterThan", formula=["0"],
                   fill=PatternFill("solid", fgColor="F4B6B6")))
    ws.conditional_formatting.add(
        f"G{R_DATA}:G{last}",
        CellIsRule(operator="greaterThan", formula=["0"],
                   fill=PatternFill("solid", fgColor=C_WARN)))
    return ws


# ===========================================================================
# 6, 7, 8. Escalation, errors, archive
# ===========================================================================

ESC_HEADERS = ["Escalation ID", "Work Date", "Trigger", "Task ID",
               "Employee", "Tier", "Recipient", "Reason", "State",
               "Created At", "Acknowledged At", "Resolved At", "Blocker"]
ESC_WIDTHS = [14, 12, 24, 13, 14, 7, 16, 46, 22, 17, 17, 17, 46]

ERR_HEADERS = ["Error ID", "Source", "Task ID", "Employee", "Rule", "Detail",
               "Severity", "Owner", "Resolution"]
ERR_WIDTHS = [11, 22, 13, 14, 20, 56, 10, 22, 30]

ARC_HEADERS = ["Run Key", "Work Date", "Checkpoint", "Generated At",
               "Tasks", "Updates", "People", "Status", "Notes"]
ARC_WIDTHS = [30, 12, 20, 18, 9, 9, 8, 12, 46]

TIERS = [(1, "Utharsika", "Subleader"), (2, "Bietrick", "Main leader"),
         (3, "HR / Arun", "Management"), (4, "Suman", "Supervisor"),
         (5, "Rajiv", "Admin")]


def build_escalation(wb, cfg):
    ws = wb.create_sheet(TAB_ESC)
    _banner(ws, len(ESC_HEADERS),
            "Tab 6 of 8 - escalation decisions. Nothing is transmitted: "
            "recipients, channels and SLAs are not approved (Q4, Q9).")
    _header(ws, ESC_HEADERS, ESC_WIDTHS)
    last = R_DATA + 60
    _band(ws, len(ESC_HEADERS), last)
    _dv(ws, '"1,2,3,4,5"', "F", last, title="Tier",
        prompt="1 Utharsika, 2 Bietrick, 3 HR/Arun, 4 Suman, 5 Rajiv.")
    _dv(ws, '"RECORDED_NOT_SENT,SUPPRESSED_UNAPPROVED,SUPPRESSED_DUPLICATE,'
            'ACKNOWLEDGED,RESOLVED"', "I", last, title="State",
        prompt="Phase 1 records only. Nothing is sent.")
    for i, (tier, label, role) in enumerate(TIERS):
        r = R_DATA + i
        ws.cell(r, 1, f"(tier reference)")
        ws.cell(r, 6, tier)
        ws.cell(r, 7, f"{label} - {role}")
        ws.cell(r, 9, "SUPPRESSED_UNAPPROVED")
        ws.cell(r, 13, _tier_blocker(tier))
    ws.conditional_formatting.add(
        f"I{R_DATA}:I{last}",
        CellIsRule(operator="containsText", formula=['"SUPPRESSED"'],
                   fill=PatternFill("solid", fgColor=C_WARN)))
    return ws


def _tier_blocker(tier: int) -> str:
    return {
        1: "Utharsika resolves to staff 136 but B-07 is unconfirmed "
           "(confirmed_at is NULL on all 24 mapping rows).",
        2: "No staff record. The requirements spell this 'Bietruc', the "
           "brief 'Bietrick'; neither resolves.",
        3: "No HR department among the 17 in the directory. Arunraj 131 is "
           "a name-near candidate only. Parallel or sequential is Q4.",
        4: "Identity not supplied to the project.",
        5: "Identity not supplied to the project.",
    }[tier]


def build_errors(wb, names):
    ws = wb.create_sheet(TAB_ERRORS)
    _banner(ws, len(ERR_HEADERS),
            "Tab 7 of 8 - every integrity and source problem. A feed fault "
            "is owned by the feed owner, never by the employee.")
    _header(ws, ERR_HEADERS, ERR_WIDTHS)
    q, u = _checkpoint_refs()
    last = R_DATA + 120
    _band(ws, len(ERR_HEADERS), last)

    qlast = R_DATA + QUEUE_ROWS - 1
    ulast = R_DATA + UPDATE_ROWS - 1
    # Rows 5..(5+QUEUE_ROWS-1) mirror the queue's incomplete rows.
    for i in range(QUEUE_ROWS):
        r = R_DATA + i
        src = R_DATA + i
        cond = f"'{TAB_QUEUE}'!${Q['Required Fields']}${src}"
        ws.cell(r, 1, f'=IF({cond}="INCOMPLETE","E-Q{i + 1:03d}","")')
        ws.cell(r, 2, f'=IF({cond}="INCOMPLETE","Central Task Queue","")')
        ws.cell(r, 3, f"=IF({cond}=\"INCOMPLETE\","
                      f"'{TAB_QUEUE}'!${Q['Task ID']}${src},\"\")")
        ws.cell(r, 4, f"=IF({cond}=\"INCOMPLETE\","
                      f"'{TAB_QUEUE}'!${Q['Assigned To']}${src},\"\")")
        ws.cell(r, 5, f'=IF({cond}="INCOMPLETE","UNSTRUCTURED_TASK","")')
        ws.cell(r, 6, f"=IF({cond}=\"INCOMPLETE\",\"missing: \"&"
                      f"'{TAB_QUEUE}'!${Q['Missing']}${src},\"\")")
        ws.cell(r, 7, f'=IF({cond}="INCOMPLETE","MEDIUM","")')
        ws.cell(r, 8, f'=IF({cond}="INCOMPLETE","Publisher","")')
    # Then the update-side problems.
    for i in range(UPDATE_ROWS):
        r = R_DATA + QUEUE_ROWS + i
        src = R_DATA + i
        cond = f"'{TAB_UPDATES}'!${U['Validation Result']}${src}"
        ws.cell(r, 1, f'=IF({cond}="CHECK","E-U{i + 1:03d}","")')
        ws.cell(r, 2, f'=IF({cond}="CHECK","Employee Task Updates","")')
        ws.cell(r, 3, f"=IF({cond}=\"CHECK\","
                      f"'{TAB_UPDATES}'!${U['Task ID']}${src},\"\")")
        ws.cell(r, 4, f"=IF({cond}=\"CHECK\","
                      f"'{TAB_UPDATES}'!${U['Employee']}${src},\"\")")
        ws.cell(r, 5, f'=IF({cond}="CHECK","UPDATE_VALIDATION","")')
        ws.cell(r, 6, f"=IF({cond}=\"CHECK\","
                      f"'{TAB_UPDATES}'!${U['Why']}${src},\"\")")
        ws.cell(r, 7, f'=IF({cond}="CHECK","MEDIUM","")')
        ws.cell(r, 8, f'=IF({cond}="CHECK","Employee / Subleader","")')
    _lock(ws, list(range(1, 9)), R_DATA + QUEUE_ROWS + UPDATE_ROWS - 1)
    ws.column_dimensions["I"].width = ERR_WIDTHS[-1]
    return ws


def build_archive(wb):
    ws = wb.create_sheet(TAB_ARCHIVE)
    _banner(ws, len(ARC_HEADERS),
            "Tab 8 of 8 - APPEND ONLY. One row per checkpoint run. "
            "Never overwrite or delete a row here; history is the point.")
    _header(ws, ARC_HEADERS, ARC_WIDTHS)
    last = R_DATA + 200
    _band(ws, len(ARC_HEADERS), last)
    for r in range(R_DATA, last + 1):
        ws.cell(r, 4).number_format = "yyyy-mm-dd hh:mm"
        ws.cell(r, 2).number_format = "yyyy-mm-dd"
    _dv(ws, '"ASSIGNMENT_0900,EOD_1500"', "C", last, title="Checkpoint",
        prompt="Which checkpoint this run was.")
    _dv(ws, '"OK,FAILED,SKIPPED_NOT_WORKDAY,SKIPPED_DUPLICATE"', "H", last,
        title="Status", prompt="Outcome of the run.")
    return ws


# ===========================================================================
# Sample data
# ===========================================================================

def _d(day: str, hhmm: str = "09:00") -> datetime:
    y, m, dd = (int(x) for x in day.split("-"))
    h, mi = (int(x) for x in hhmm.split(":"))
    return datetime(y, m, dd, h, mi)


TODAY = "2026-11-16"
YESTERDAY = "2026-11-12"


def sample_queue() -> list[list]:
    """Nine tasks covering every case the Phase 1 tests exercise."""
    n = [
        # id, bp, who, publisher, title, instructions, deliverable,
        # acceptance, priority, objective, objective how, value, assigned
        # date, deadline, status, created, sync
        ["TMP-18-0001", "", "Utharsika", "Utharsika",
         "Publish the morning assignment list",
         "Confirm every member has work before 09:00.",
         "A posted list naming each member and their first task",
         "All five members appear with at least one task or a declaration",
         "P0", "OBJ-1",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "11:00"), "VERIFIED_COMPLETED",
         _d(TODAY, "08:05"), "PENDING_SYNC"],
        ["TMP-18-0002", "", "Utharsika", "Utharsika",
         "Review the overdue queue",
         "Work through everything past its deadline and reassign or close.",
         "A note against each overdue task",
         "No task is left overdue without a recorded decision",
         "P1", "OBJ-1",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "16:00"), "DONE_CLAIMED",
         _d(TODAY, "08:06"), "PENDING_SYNC"],
        ["TMP-18-0003", "", "Arudchelvi", "Utharsika",
         "Update the first batch of listing titles",
         "Apply the new title format to SKUs 1 to 40.",
         "40 titles updated and recorded",
         "Every SKU in the batch has its new title recorded",
         "P2", "OBJ-2",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "12:00"), "IN_PROGRESS",
         _d(TODAY, "08:10"), "PENDING_SYNC"],
        ["TMP-18-0004", "", "Arudchelvi", "Utharsika",
         "Update the second batch of listing titles",
         "Apply the new title format to SKUs 41 to 80.",
         "40 titles updated and recorded",
         "Every SKU in the batch has its new title recorded",
         "P2", "OBJ-2",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "16:30"), "PARTIAL",
         _d(TODAY, "08:11"), "PENDING_SYNC"],
        ["TMP-18-0005", "", "Arudchelvi", "Utharsika",
         "Tidy the completed SKU spreadsheet",
         "Remove duplicates and sort by date.",
         "A clean sheet with no duplicate rows",
         "A duplicate check returns nothing",
         "P3", "OBJ-2",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "17:00"), "DONE_CLAIMED",
         _d(TODAY, "08:12"), "PENDING_SYNC"],
        ["TMP-18-0006", "", "Abinaya", "Utharsika",
         "Re-check the flagged SKU list",
         "Go through the flagged list and confirm each flag still applies.",
         "A yes or no against every flagged SKU",
         "Every flagged SKU has a recorded decision",
         "P1", "OBJ-1",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "15:00"), "ASSIGNED",
         _d(TODAY, "08:14"), "PENDING_SYNC"],
        # Deliberately incomplete: no deliverable, no acceptance criteria.
        ["TMP-18-0007", "", "Jathisha", "Utharsika",
         "Look at the returns", "Have a look at the returns backlog.",
         "", "", "P2", "OBJ-2",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "16:00"), "ASSIGNED",
         _d(TODAY, "08:16"), "PENDING_SYNC"],
        ["TMP-18-0008", "", "Jathisha", "Utharsika",
         "Replace the discontinued SKU codes",
         "Swap the discontinued codes for their replacements.",
         "Every discontinued code replaced or listed as unavailable",
         "No discontinued code remains active",
         "P1", "OBJ-1",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(TODAY), _d(TODAY, "13:00"), "BLOCKED",
         _d(TODAY, "08:18"), "PENDING_SYNC"],
        # Carried forward from an earlier day, still open and overdue.
        ["TMP-18-0009", "", "Yathushan", "Utharsika",
         "Clear the critical pricing backlog",
         "Work through the pricing backlog from last week.",
         "The backlog list empty or every item explained",
         "No item older than seven days remains unexplained",
         "P0", "OBJ-1",
         "Removes a recurring data error so the same question is not asked again next week", 20, _d(YESTERDAY), _d(YESTERDAY, "17:00"), "IN_PROGRESS",
         _d(YESTERDAY, "09:00"), "PENDING_SYNC"],
    ]
    return n


def sample_updates() -> list[list]:
    """Six updates, including two that must be flagged."""
    return [
        ["U-0001", "TMP-18-0002", "Utharsika", "DONE_CLAIMED",
         "Went through every overdue task and reassigned four.",
         "https://example.invalid/proof/0002", _d(TODAY, "14:10")],
        ["U-0002", "TMP-18-0003", "Arudchelvi", "IN_PROGRESS",
         "Twenty-two of forty done so far.", "", _d(TODAY, "11:00")],
        ["U-0003", "TMP-18-0004", "Arudchelvi", "PARTIAL",
         "Half the batch is done; the rest needs new photographs.",
         "", _d(TODAY, "14:30")],
        # DONE_CLAIMED with no proof link - must read "no proof link".
        ["U-0004", "TMP-18-0005", "Arudchelvi", "DONE_CLAIMED",
         "Removed the duplicates and sorted the sheet.", "",
         _d(TODAY, "14:50")],
        ["U-0005", "TMP-18-0008", "Jathisha", "BLOCKED",
         "Waiting for the supplier to send the replacement codes.", "",
         _d(TODAY, "12:15")],
        # Wrong owner: TMP-18-0006 belongs to Abinaya, not Jathisha.
        ["U-0006", "TMP-18-0006", "Jathisha", "IN_PROGRESS",
         "Started on this one.", "", _d(TODAY, "13:20")],
    ]


# ===========================================================================
# Assembly
# ===========================================================================

def scenario_rows(shuffle_seed: int | None, extra: bool):
    """The sample data, optionally reordered and extended.

    Used by the acceptance tests: reordering the rows must change no
    result, and a task typed in at the bottom must behave like any other.
    """
    import random

    queue = sample_queue()
    updates = sample_updates()
    if extra:
        queue.append([
            "TMP-18-0010", "", "Yathushan", "Utharsika",
            "Re-count the damaged stock shelf",
            "Count the damaged shelf and record each SKU and quantity.",
            "A count sheet with a quantity against every damaged SKU",
            "Every SKU on the shelf appears with a number",
            "P1", _d(TODAY), _d(TODAY, "16:00"), "ASSIGNED",
            _d(TODAY, "09:40"), "PENDING_SYNC"])
        updates.append([
            "U-0007", "TMP-18-0010", "Yathushan", "PARTIAL",
            "Counted two shelves of four; finishing after lunch.", "",
            _d(TODAY, "13:30")])
    if shuffle_seed is not None:
        random.Random(shuffle_seed).shuffle(queue)
        random.Random(shuffle_seed + 1).shuffle(updates)
    return queue, updates


def build(out: Path, *, sample: bool = True, shuffle_seed: int | None = None,
          extra_task: bool = False) -> Path:
    cfg = tq.load_pilot_config()
    names = [cfg.roster[k] for k in sorted(cfg.roster)]
    publishers = [p.label for p in cfg.publishers]

    queue_rows_, update_rows_ = scenario_rows(shuffle_seed, extra_task)
    global sample_queue, sample_updates
    _sq, _su = sample_queue, sample_updates
    sample_queue = lambda: queue_rows_          # noqa: E731
    sample_updates = lambda: update_rows_       # noqa: E731

    wb = Workbook()
    wb.remove(wb.active)

    build_queue(wb, cfg, names, publishers, sample)
    build_updates(wb, names, sample)
    sample_queue, sample_updates = _sq, _su
    build_qa(wb, names)
    build_eod(wb, names)
    build_priority(wb, names)
    build_escalation(wb, cfg)
    build_errors(wb, names)
    build_archive(wb)

    assert [ws.title for ws in wb.worksheets] == list(TABS)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.
                                 RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path,
                    default=ROOT / "03_Data" / "team18_workbook.xlsx")
    ap.add_argument("--no-sample", action="store_true",
                    help="build the sheet empty, with formulas only")
    ap.add_argument("--shuffle", type=int, metavar="SEED",
                    help="reorder the sample rows (acceptance test 5)")
    ap.add_argument("--extra-task", action="store_true",
                    help="append one more task and update (tests 1 to 4)")
    args = ap.parse_args(argv)

    path = build(args.out, sample=not args.no_sample,
                 shuffle_seed=args.shuffle, extra_task=args.extra_task)
    size = path.stat().st_size
    print(f"built {path}  ({size:,} bytes)")
    print(f"tabs:  {', '.join(TABS)}")
    print("sample data: " + ("no" if args.no_sample else
                             "9 tasks, 6 updates"))
    print("\nNothing has been uploaded. This is a local file.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
