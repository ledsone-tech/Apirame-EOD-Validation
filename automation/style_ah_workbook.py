"""Give the single Amazon workbook a real design.

FORMATTING ONLY. This writes no cell VALUE anywhere, and in particular
nothing to '02 CENTRAL TASK QUEUE' but style - that tab is the Team Lead's
and its content is theirs.

Why the first attempt at this changed nothing a person could see, recorded
so it is not repeated: the workbook's headers were ALREADY navy
(0.09, 0.18, 0.34) from its original build, so restyling them navy was
invisible; the zebra was 0.96/0.97/0.98, which against white is no contrast
at all; and the font, gridlines and column widths - the three things that
actually decide whether a sheet looks designed - were left alone. Colour on
its own is not a design.

So this version changes the things that are visible from across a room:

    gridlines   hidden on every tab. One change, and the sheet stops
                looking like a spreadsheet grid and starts looking laid out.
    type        Montserrat for headings, Inter for data, instead of Arial 10
                everywhere. Sheets falls back gracefully if either is
                unavailable.
    rhythm      header rows 58px with 11pt white bold; data rows a fixed
                28px, so rows are even instead of jumping with wrapped text.
    contrast    zebra at 0.933/0.949/0.969 - visible, and still quiet enough
                to read 25 columns across.
    accent      a 3px amber rule under every header row, and the key first
                column in bold ink.
    width       generous, per-column widths on the reporting tabs, so values
                stop being clipped mid-word.
    anchor      the identifying columns frozen as well as the header, so a
                row still says who and when after scrolling right.

Durable, not cosmetic-until-tomorrow: the 17:50 and 09:00 phases refresh
with `values:batchUpdate` and `values:batchClear`, which touch values and
leave format, widths, frozen rows and filters alone.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, r"C:/Users/LED 222/Peries-EOD-Validation-Team-Configurable/04_Build")

import publish_ah_workbook as pub                     # noqa: E402
from collector import dm_queue as tmpl                # noqa: E402

API = "https://sheets.googleapis.com/v4/spreadsheets"

QUEUE = "02 CENTRAL TASK QUEUE"
MIRROR = "04 ASSIGNMENT MIRROR"
REQUESTS = "Publish Requests"
TAB01 = "01 DAILY TASK DETAILS"
TAB03 = "03 EOD VALIDATION"

HEAD_FONT = "Montserrat"
BODY_FONT = "Inter"

def rgb(h: str) -> dict:
    h = h.lstrip("#")
    return {"red": int(h[0:2], 16) / 255, "green": int(h[2:4], 16) / 255,
            "blue": int(h[4:6], 16) / 255}

NAVY = rgb("#13315C")        # headers
NAVY_DEEP = rgb("#0B2545")   # the band strip and the request tab's header
ACCENT = rgb("#F59E0B")      # the rule under every header
WHITE = rgb("#FFFFFF")
ZEBRA = rgb("#EEF2F7")       # visible, unlike the 0.98 it replaces
INK = rgb("#1F2937")
INK_SOFT = rgb("#4B5563")
GREEN = rgb("#D1FAE5")
GREEN_INK = rgb("#065F46")
AMBER = rgb("#FEF3C7")
AMBER_INK = rgb("#92400E")
RED = rgb("#FEE2E2")
RED_INK = rgb("#991B1B")
SYS = rgb("#F1F5F9")         # columns a person must not type in

#: Who assigned the row, as a full-row tint. Two colours only, because the
#: question a reader is asking is binary: did a person give me this, or did
#: a bot? Kept pale so 21 columns of text stay readable on top of them, and
#: so the status chips still stand out against them.
BY_BOT = rgb("#E3EDF9")      # a producer bot: Grok, Nelliyadi Office, Amazon
BY_LEAD = rgb("#E6F4EA")     # a human: the Team Lead

TAB_COLOURS = {
    QUEUE: rgb("#16A34A"), TAB01: rgb("#2563EB"), TAB03: rgb("#2563EB"),
    MIRROR: rgb("#64748B"), REQUESTS: rgb("#F59E0B"),
}

#: Per-tab column widths, by exact header text, read off the live sheet.
#: An unnamed column keeps whatever width it has.
WIDTHS = {
    TAB01: {
        "Work Date": 92, "Employee Name": 155, "Employee ID": 88,
        "Amazon Account / Marketplace": 185, "Dashboard Task ID": 120,
        "Task Category": 130, "Task Description": 340,
        "ASIN / Product Reference": 155, "Assigned Date": 105,
        "Due Date / Deadline": 125, "Dashboard Completion Status": 165,
        "Completion Timestamp": 150, "Remarks / Work Description": 340,
        "Evidence / Proof Link": 200, "Data Source": 130,
        "Last Synced At": 150, "Verification Status": 145,
    },
    TAB03: {
        # The six the tab now shows, given room to read: the other
        # entries below are harmless (widths_for only sizes headers it
        # finds) and are kept because the CSV and the .xlsx still carry
        # those columns as evidence.
        "Work Date": 100, "Employee": 150, "Employee ID": 110,
        "Amazon Account / Marketplace": 260, "Assigned Tasks": 150,
        "EOD Submitted": 300,
        "Carried-Over Tasks": 115, "Claimed Completed": 115,
        "Verified Completed": 115, "Pending / In Progress": 120,
        "Blocked": 90, "EOD Submitted - YES/NO/NOT VERIFIED": 175,
        "EOD Submitted At": 150, "Submission Deadline": 145,
        "On-Time / Late / NOT VERIFIED": 175, "EOD Work Description": 340,
        "ASIN / Task References": 175, "Evidence Submitted": 145,
        "Evidence Verified": 145, "Dashboard vs Task Reconciliation": 205,
        "Missing Information": 220,
        "Validation Result - PASS/FAIL/REVIEW/NOT VERIFIED": 205,
        "Reviewer Notes": 240, "Last Validated At": 150,
    },
    MIRROR: {
        "Task ID": 100, "BP Ref": 110, "Assigned To": 115, "Publisher": 140,
        "Task Title": 330, "Instructions": 380, "Deliverable": 300,
        "Acceptance Criteria": 300, "Priority": 150,
        "Assignment Date": 125, "Deadline": 115, "Current Status": 135,
        "Created At": 150, "Sync Status": 125,
        "Required Fields / Missing Fields": 205, "Objective": 115,
        "Business Value / Expected Benefit": 205, "Task Source": 145,
    },
    REQUESTS: {
        "Request ID": 230, "Task ID": 120, "Requested By": 215,
        "Requested At": 150, "State": 155, "Attempts": 85, "BP Ref": 110,
        "Processed At": 150, "Worker Run": 170, "Detail": 420,
    },
}

#: Headers beginning with this are diagnostics, not the report. They are
#: dimmed and narrowed rather than hidden: hiding them would make the sheet
#: look tidier while quietly removing the evidence a reader needs to tell
#: "no data" from "not collected".
DX = "(dx)"

#: How many conditional-format rules each tab carried BEFORE this project
#: styled anything, counted on the live workbook on 2026-12-07:
#:
#:   TAB 01  3  "NOT VERIFIED" red; "In progress" amber; "Done" green
#:   TAB 02  2  "BLOCKED" red; "DONE" green   (Current Status)
#:   TAB 03  3  "PASS" green; "FAIL" red; "NOT VERIFIED" amber
#:
#: Those eight are kept. Every rule this script adds goes in at index 0, so
#: the originals sit at the TAIL of each tab's list - which is what makes
#: "delete from the front until only the originals remain" both idempotent
#: and non-destructive. Without it a second run would stack another copy of
#: every rule, and a run that simply cleared them all would throw away the
#: colour that tells a reader which rows failed.
# TAB 03 was 3, for PASS / FAIL / NOT VERIFIED on the old "Validation
# Result" column U. The six-column change removed that column, so those
# three rules pointed at a column that no longer exists and could never
# match anything again. They went when the grid was narrowed to six, and
# this count went with them: preserving a rule for a deleted column is
# not preservation, it is a leftover.
ORIGINAL_CF = {TAB01: 3, TAB03: 0, QUEUE: 2, MIRROR: 0, REQUESTS: 0}

#: TAB 02's two zones. Must agree with ah_queue_mywork_block, which writes
#: the report half and refuses any range above RESERVED_FIRST_ROW.
#: The 2026-12-07 layout: report under the headings, lead's rows below it.
REPORT_FIRST_ROW = 3
REPORT_LAST_ROW = 32
SEPARATOR_ROW = 33
LEAD_FIRST_ROW = 35
LEAD_LAST_ROW = 84
DATA_FIRST_ROW = REPORT_FIRST_ROW


def _a1col(i: int) -> str:
    """0-based column index to its A1 letter(s)."""
    out = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        out = chr(65 + r) + out
    return out

#: How many leading columns stay on screen when scrolling right.
FREEZE_COLS = {TAB01: 2, TAB03: 2, MIRROR: 3, REQUESTS: 2, QUEUE: 1}


def header_block(gid, row, ncols, bg=None):
    """A heading row that reads as a heading: tall, large, white, ruled."""
    return [
        {"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": row - 1,
                      "endRowIndex": row, "startColumnIndex": 0,
                      "endColumnIndex": ncols},
            "cell": {"userEnteredFormat": {
                "backgroundColor": bg or NAVY,
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
                "padding": {"top": 6, "bottom": 6, "left": 8, "right": 8},
                "textFormat": {"foregroundColor": WHITE, "bold": True,
                               "fontSize": 11, "fontFamily": HEAD_FONT}}},
            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,"
                      "verticalAlignment,wrapStrategy,padding,textFormat)"}},
        {"updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "ROWS",
                      "startIndex": row - 1, "endIndex": row},
            "properties": {"pixelSize": 58}, "fields": "pixelSize"}},
        # the accent rule: what makes the header read as a band, not a row
        {"updateBorders": {
            "range": {"sheetId": gid, "startRowIndex": row - 1,
                      "endRowIndex": row, "startColumnIndex": 0,
                      "endColumnIndex": ncols},
            "bottom": {"style": "SOLID_THICK", "color": ACCENT}}},
    ]


def body_block(gid, first_row, ncols, last_row):
    """Data rows: even height, one typeface, no borders - the zebra does it."""
    return [
        {"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": first_row - 1,
                      "endRowIndex": last_row, "startColumnIndex": 0,
                      "endColumnIndex": ncols},
            "cell": {"userEnteredFormat": {
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "CLIP",
                "padding": {"top": 2, "bottom": 2, "left": 8, "right": 8},
                "textFormat": {"fontSize": 10, "fontFamily": BODY_FONT,
                               "foregroundColor": INK, "bold": False,
                               "italic": False}}},
            "fields": "userEnteredFormat(verticalAlignment,wrapStrategy,"
                      "padding,textFormat)"}},
        {"updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "ROWS",
                      "startIndex": first_row - 1, "endIndex": last_row},
            "properties": {"pixelSize": 28}, "fields": "pixelSize"}},
        # the first column anchors the row
        {"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": first_row - 1,
                      "endRowIndex": last_row, "startColumnIndex": 0,
                      "endColumnIndex": 1},
            "cell": {"userEnteredFormat": {
                "textFormat": {"bold": True, "fontSize": 10,
                               "fontFamily": BODY_FONT,
                               "foregroundColor": INK}}},
            "fields": "userEnteredFormat.textFormat"}},
    ]


def zebra(gid, first_row, ncols, last_row):
    return {"addBanding": {"bandedRange": {
        "range": {"sheetId": gid, "startRowIndex": first_row - 1,
                  "endRowIndex": last_row, "startColumnIndex": 0,
                  "endColumnIndex": ncols},
        "rowProperties": {"firstBandColor": WHITE, "secondBandColor": ZEBRA}}}}


def row_colour(gid, first_row, last_row, ncols, formula, bg):
    """Tint a WHOLE row, by a formula over that row.

    Added BEFORE the cell chips in the request list, which is what puts it
    AFTER them in the sheet: every rule here goes in at index 0, so each new
    one pushes the previous down, and the final order is the reverse of the
    order added. Sheets applies the FIRST matching rule to a cell, so the
    narrow chips on Priority, Sync Status and the rest must sit above this -
    otherwise a row tint would swallow them and the status colour that tells
    a reader what a row IS would disappear.
    """
    return [{"addConditionalFormatRule": {"rule": {
        "ranges": [{"sheetId": gid, "startRowIndex": first_row - 1,
                    "endRowIndex": last_row, "startColumnIndex": 0,
                    "endColumnIndex": ncols}],
        "booleanRule": {
            "condition": {"type": "CUSTOM_FORMULA",
                          "values": [{"userEnteredValue": formula}]},
            "format": {"backgroundColor": bg}}},
        "index": 0}}]


def chips(gid, col, first_row, last_row, pairs):
    """Status values as coloured chips, bold, in their own ink."""
    out = []
    for text, bg, ink in pairs:
        out.append({"addConditionalFormatRule": {"rule": {
            "ranges": [{"sheetId": gid, "startRowIndex": first_row - 1,
                        "endRowIndex": last_row, "startColumnIndex": col,
                        "endColumnIndex": col + 1}],
            "booleanRule": {
                "condition": {"type": "TEXT_CONTAINS",
                              "values": [{"userEnteredValue": text}]},
                "format": {"backgroundColor": bg,
                           "textFormat": {"bold": True,
                                          "foregroundColor": ink}}}},
            "index": 0}})
    return out


def widths_for(gid, headers, table):
    out = []
    for i, h in enumerate(headers):
        px = table.get(str(h).strip())
        if px:
            out.append({"updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS",
                          "startIndex": i, "endIndex": i + 1},
                "properties": {"pixelSize": px}, "fields": "pixelSize"}})
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--rename", default="")
    ap.add_argument("--overwrite-the-leads-design", action="store_true",
                    help="repaint even though the live design is not this "
                         "script's. Only with the lead's own say-so.")
    a = ap.parse_args()

    state = json.loads((HERE.parent / "config" /
                        "ah_queue_workbook.json").read_text(encoding="utf-8"))
    sid = state["spreadsheet_id"]
    s = pub.session()
    meta = s.get(f"{API}/{sid}?fields=properties.title,sheets(properties"
                 "(sheetId,title,gridProperties),bandedRanges,"
                 "conditionalFormats)", timeout=90).json()
    sheets = {sh["properties"]["title"]: sh for sh in meta["sheets"]}

    # ------------------------------------------- the design lock
    #
    # On 2026-12-08 the lead settled on a design and asked that a later
    # update never change it. Measuring the live workbook showed the
    # header colour is #1B3445 with a per-tab accent underline, and that
    # colour is in NO palette in this project - the design on the sheet
    # was applied BY HAND, and it is the lead's, not this script's.
    #
    # So the default behaviour of this script is now to refuse. Running
    # it would repaint those headers in NAVY / Montserrat and quietly
    # undo the lead's work, which is exactly what they asked not to
    # happen. config/ah_design_baseline.json records what is there;
    # automation/capture_ah_design.py re-records it when the lead
    # deliberately changes something.
    #
    # The daily refreshes are NOT affected and need no guard:
    # publish_ah_workbook --refresh returns straight after
    # values:batchUpdate, and its formatting block runs only when
    # creating a workbook. Data changes; design does not.
    live_bg = None
    try:
        import urllib.parse as _up
        _probe = s.get(
            f"{API}/{sid}?ranges={_up.quote(f'{TAB01}!A1')}"
            f"&fields=sheets(data(rowData(values(userEnteredFormat("
            f"backgroundColor)))))", timeout=60).json()
        live_bg = (((_probe["sheets"][0]["data"][0].get("rowData")
                     or [{}])[0].get("values") or [{}])[0]
                   .get("userEnteredFormat", {}).get("backgroundColor"))
    except Exception as exc:                        # refuse, never guess
        print(f"REFUSED: could not read the live design to compare "
              f"against ({exc}). Nothing was changed.")
        return 4
    mine = all(abs((live_bg or {}).get(k, -1) - NAVY[k]) < 0.01
               for k in ("red", "green", "blue"))
    if not mine and not a.overwrite_the_leads_design:
        here = [round((live_bg or {}).get(k, 0), 4)
                for k in ("red", "green", "blue")]
        print("REFUSED: the design on this workbook is not this script's.")
        print(f"   live header   {here}")
        print(f"   this script   {[round(NAVY[k], 4) for k in
                                   ('red', 'green', 'blue')]}")
        print("   The lead designed the live sheet by hand and asked that "
              "it not be changed.")
        print("   It is recorded in config/ah_design_baseline.json.")
        print("   Nothing was changed. To repaint anyway, and only with "
              "the lead's own")
        print("   say-so, pass --overwrite-the-leads-design.")
        return 5

    # header texts, to size columns by what they hold
    heads = {}
    for name in (TAB01, TAB03, MIRROR, REQUESTS):
        import urllib.parse
        q = urllib.parse.quote(f"'{name}'!1:1")
        heads[name] = s.get(f"{API}/{sid}/values/{q}",
                            timeout=60).json().get("values", [[]])[0]

    reqs: list[dict] = []
    for sh in meta["sheets"]:
        for b in (sh.get("bandedRanges") or []):
            reqs.append({"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}})

    # Drop this script's own earlier rules, keep the originals. See
    # ORIGINAL_CF for why deleting from the front is the safe direction.
    dropped = 0
    for sh in meta["sheets"]:
        name = sh["properties"]["title"]
        gid = sh["properties"]["sheetId"]
        have = len(sh.get("conditionalFormats") or [])
        keep = ORIGINAL_CF.get(name, have)
        for _ in range(max(0, have - keep)):
            reqs.append({"deleteConditionalFormatRule":
                         {"sheetId": gid, "index": 0}})
            dropped += 1
    preserved = sum(min(len(sh.get("conditionalFormats") or []),
                        ORIGINAL_CF.get(sh["properties"]["title"], 0))
                    for sh in meta["sheets"])

    # gridlines off everywhere: the single most visible change here
    for name, sh in sheets.items():
        reqs.append({"updateSheetProperties": {
            "properties": {"sheetId": sh["properties"]["sheetId"],
                           "gridProperties": {"hideGridlines": True},
                           "tabColor": TAB_COLOURS[name]},
            "fields": "gridProperties.hideGridlines,tabColor"}})

    # ---------------------------------------------------------------- TAB 02
    q = sheets[QUEUE]
    gid = q["properties"]["sheetId"]
    ncols = len(tmpl.COLUMNS)
    last = q["properties"]["gridProperties"]["rowCount"]
    reqs.append({"repeatCell": {
        "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                  "startColumnIndex": 0, "endColumnIndex": ncols},
        "cell": {"userEnteredFormat": {
            "backgroundColor": NAVY_DEEP,
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
            "textFormat": {"bold": True, "fontSize": 9,
                           "fontFamily": HEAD_FONT, "foregroundColor": WHITE}}},
        "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,"
                  "verticalAlignment,textFormat)"}})
    # each band keeps its PH meaning, as a coloured chip on the dark strip
    for band, lo, hi in tmpl.band_spans():
        reqs.append({"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": lo, "endColumnIndex": hi + 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": tmpl.BAND_COLOURS[band],
                "textFormat": {"foregroundColor": INK, "bold": True,
                               "fontSize": 9, "fontFamily": HEAD_FONT}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": 0, "endIndex": 1},
        "properties": {"pixelSize": 30}, "fields": "pixelSize"}})
    reqs += header_block(gid, 2, ncols)
    reqs += body_block(gid, 3, ncols, last)
    reqs.append(zebra(gid, 3, ncols, last))
    # the lead TYPES in these, so they get room and wrap
    for h in ("Task Title", "Instructions", "Deliverable",
              "Acceptance Criteria", "Objective How"):
        i = tmpl.index_of(h)
        reqs.append({"repeatCell": {
            "range": {"sheetId": gid,
                      "startRowIndex": LEAD_FIRST_ROW - 1,
                      "endRowIndex": LEAD_LAST_ROW,
                      "startColumnIndex": i, "endColumnIndex": i + 1},
            "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP"}},
            "fields": "userEnteredFormat.wrapStrategy"}})
    # columns the system owns: tinted and italic, so nobody types in them
    for _b, lo, hi in [b for b in tmpl.band_spans()
                       if b[0] in (tmpl.BAND_SYSTEM, tmpl.BAND_AUTO)]:
        reqs.append({"repeatCell": {
            "range": {"sheetId": gid,
                      "startRowIndex": LEAD_FIRST_ROW - 1,
                      "endRowIndex": LEAD_LAST_ROW,
                      "startColumnIndex": lo, "endColumnIndex": hi + 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": SYS,
                "textFormat": {"italic": True, "fontSize": 9,
                               "fontFamily": BODY_FONT,
                               "foregroundColor": INK_SOFT}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
    # ---- the two zones, so a reader can see where one ends
    # the summary line under the report
    reqs.append({"repeatCell": {
        "range": {"sheetId": gid, "startRowIndex": SEPARATOR_ROW - 1,
                  "endRowIndex": SEPARATOR_ROW, "startColumnIndex": 0,
                  "endColumnIndex": ncols},
        "cell": {"userEnteredFormat": {
            "backgroundColor": NAVY_DEEP, "wrapStrategy": "WRAP",
            "verticalAlignment": "MIDDLE", "horizontalAlignment": "LEFT",
            "textFormat": {"foregroundColor": WHITE, "bold": True,
                           "fontSize": 9, "fontFamily": HEAD_FONT}}},
        "fields": "userEnteredFormat(backgroundColor,wrapStrategy,"
                  "verticalAlignment,horizontalAlignment,textFormat)"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": SEPARATOR_ROW - 1, "endIndex": SEPARATOR_ROW},
        "properties": {"pixelSize": 30}, "fields": "pixelSize"}})
    # the blank row between the summary and the lead's first row
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": SEPARATOR_ROW, "endIndex": LEAD_FIRST_ROW - 1},
        "properties": {"pixelSize": 10}, "fields": "pixelSize"}})
    # the report rows read as a report: no wrapping, so eight rows stay
    # eight rows instead of becoming a wall of text
    reqs.append({"repeatCell": {
        "range": {"sheetId": gid, "startRowIndex": REPORT_FIRST_ROW - 1,
                  "endRowIndex": REPORT_LAST_ROW, "startColumnIndex": 0,
                  "endColumnIndex": ncols},
        "cell": {"userEnteredFormat": {
            "wrapStrategy": "CLIP", "verticalAlignment": "MIDDLE",
            "textFormat": {"fontSize": 10, "fontFamily": BODY_FONT,
                           "italic": False, "bold": False,
                           "foregroundColor": INK}}},
        "fields": "userEnteredFormat(wrapStrategy,verticalAlignment,"
                  "textFormat)"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": REPORT_FIRST_ROW - 1,
                  "endIndex": REPORT_LAST_ROW},
        "properties": {"pixelSize": 26}, "fields": "pixelSize"}})

    # ---- who assigned it, as a full-row tint (added first, so it ends up
    # BELOW the chips and cannot swallow them)
    # The report band splits on column A, not on Task Source: Task Source
    # now carries the table name, because owner_bot moved to Publisher
    # where it belongs. Column A is the better test anyway - it uses the
    # template's own BOT- marker, the same one its Required Fields formula
    # reads as MIRROR.
    reqs += row_colour(
        gid, DATA_FIRST_ROW, REPORT_LAST_ROW, ncols,
        f'=AND($A{DATA_FIRST_ROW}<>"", '
        f'LEFT($A{DATA_FIRST_ROW},4)="BOT-")', BY_BOT)
    reqs += row_colour(
        gid, DATA_FIRST_ROW, REPORT_LAST_ROW, ncols,
        f'=AND($A{DATA_FIRST_ROW}<>"", '
        f'LEFT($A{DATA_FIRST_ROW},4)<>"BOT-")', BY_LEAD)
    # In the LEAD zone every filled row is the lead's by definition - it is
    # their entry surface and nothing else writes there. The tint appears
    # only once they type, so an empty row still shows the grey SYSTEM
    # columns that tell them which columns are not theirs to fill.
    # The lead's filled rows. The test is the TEMPLATE's own idea of a
    # filled row, not COUNTA over the whole row: columns O and P hold
    # formulas that return "" when the row is empty, and COUNTA counts a
    # formula cell whether or not it returns anything. The first version
    # used COUNTA($A:$U) and painted all fifty empty rows solid green - the
    # tab opened on a blank green field with the real data far below it.
    filled = ",".join(f"${_a1col(tmpl.index_of(h))}{LEAD_FIRST_ROW}"
                      for h in ("Assigned To", "Publisher", "Task Title",
                                "Instructions", "Deliverable",
                                "Acceptance Criteria", "Priority",
                                "Assignment Date", "Deadline", "Objective",
                                "Objective How", "Task ID"))
    reqs += row_colour(gid, LEAD_FIRST_ROW, LEAD_LAST_ROW, ncols,
                       f"=COUNTA({filled})>0", BY_LEAD)

    reqs += chips(gid, tmpl.index_of("Required Fields"), 3, LEAD_LAST_ROW, [
        ("OK", GREEN, GREEN_INK), ("INCOMPLETE", AMBER, AMBER_INK),
        ("MIRROR", SYS, INK_SOFT)])
    reqs += chips(gid, tmpl.index_of("Priority"), 3, LEAD_LAST_ROW, [
        ("URGENT", RED, RED_INK), ("P0", RED, RED_INK),
        ("DUE SOON", AMBER, AMBER_INK), ("P1", AMBER, AMBER_INK),
        ("NEEDS TO BE DONE", AMBER, AMBER_INK),
        ("LATER", GREEN, GREEN_INK), ("P3", GREEN, GREEN_INK)])
    # Sync Status carries two different vocabularies, and both need chips.
    # In the lead's zone it is the publish state; in the report zone it is
    # what the row IS. These were added by hand once and then vanished -
    # correctly - when this script next ran and cleaned its own rules down
    # to the originals. Rules only live if they live HERE.
    reqs += chips(gid, tmpl.index_of("Sync Status"), 3, LEAD_LAST_ROW, [
        ("SYNCED", GREEN, GREEN_INK), ("FAILED", RED, RED_INK),
        ("EOD REMINDER", AMBER, AMBER_INK),
        ("LEAD NAG", AMBER, AMBER_INK),
        ("existing assigned task", GREEN, GREEN_INK),
        ("published from this tab", GREEN, GREEN_INK)])
    reqs += chips(gid, tmpl.index_of("BP Ref (Phase 2)"), 3, LEAD_LAST_ROW,
                  [("BP-", GREEN, GREEN_INK)])

    # ----------------------------------------------- the three other tabs
    for name in (TAB01, TAB03, MIRROR, REQUESTS):
        sh = sheets[name]
        g = sh["properties"]["gridProperties"]
        gi, nc, lr = sh["properties"]["sheetId"], g["columnCount"], g["rowCount"]
        reqs += header_block(gi, 1, nc,
                             bg=NAVY_DEEP if name == REQUESTS else NAVY)
        reqs += body_block(gi, 2, nc, lr)
        reqs.append(zebra(gi, 2, nc, lr))
        reqs += widths_for(gi, heads.get(name, []), WIDTHS.get(name, {}))

        # TAB 03's verdict column, as chips. Order matters twice over:
        # these go in BEFORE the zebra is read, and "NOT VERIFIED"
        # must be tested BEFORE "NO" - a rule matching the substring
        # "NO" would also match "NOT VERIFIED" and paint an unproven
        # cell red, which is the one misreading the whole six-column
        # change exists to prevent. Rules insert at index 0, so the
        # LAST added is tested first.
        if name == TAB03:
            hs = [str(h).strip() for h in heads.get(name, [])]
            if "EOD Submitted" in hs:
                reqs += chips(gi, hs.index("EOD Submitted"), 2, lr, [
                    ("NO", RED, RED_INK),
                    ("YES", GREEN, GREEN_INK),
                    ("NOT VERIFIED", AMBER, AMBER_INK),
                ])
        for i, h in enumerate(heads.get(name, [])):
            if not str(h).startswith(DX):
                continue
            reqs.append({"repeatCell": {
                "range": {"sheetId": gi, "startRowIndex": 1,
                          "endRowIndex": lr, "startColumnIndex": i,
                          "endColumnIndex": i + 1},
                "cell": {"userEnteredFormat": {
                    "backgroundColor": SYS,
                    "textFormat": {"fontSize": 9, "fontFamily": BODY_FONT,
                                   "italic": True,
                                   "foregroundColor": INK_SOFT}}},
                "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
            reqs.append({"updateDimensionProperties": {
                "range": {"sheetId": gi, "dimension": "COLUMNS",
                          "startIndex": i, "endIndex": i + 1},
                "properties": {"pixelSize": 120}, "fields": "pixelSize"}})

    # freeze the identifying columns too, so a row keeps its subject
    for name, cols in FREEZE_COLS.items():
        sh = sheets[name]
        rows = 2 if name == QUEUE else 1
        reqs.append({"updateSheetProperties": {
            "properties": {"sheetId": sh["properties"]["sheetId"],
                           "gridProperties": {"frozenRowCount": rows,
                                              "frozenColumnCount": cols}},
            "fields": "gridProperties(frozenRowCount,frozenColumnCount)"}})

    # the mirror's caption row reads as a caption
    mg = sheets[MIRROR]["properties"]["sheetId"]
    reqs.append({"repeatCell": {
        "range": {"sheetId": mg, "startRowIndex": 1, "endRowIndex": 2,
                  "startColumnIndex": 0, "endColumnIndex": 18},
        "cell": {"userEnteredFormat": {
            "backgroundColor": AMBER, "wrapStrategy": "WRAP",
            "textFormat": {"italic": True, "fontSize": 9,
                           "fontFamily": BODY_FONT,
                           "foregroundColor": AMBER_INK}}},
        "fields": "userEnteredFormat(backgroundColor,wrapStrategy,textFormat)"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": mg, "dimension": "ROWS",
                  "startIndex": 1, "endIndex": 2},
        "properties": {"pixelSize": 34}, "fields": "pixelSize"}})

    # every state the publish worker can write, coloured by what it means
    pg = sheets[REQUESTS]["properties"]["sheetId"]
    plr = sheets[REQUESTS]["properties"]["gridProperties"]["rowCount"]
    reqs += chips(pg, 4, 2, plr, [
        ("SUBMITTED", GREEN, GREEN_INK), ("RECOVERED", GREEN, GREEN_INK),
        ("PUBLISH_REQUESTED", AMBER, AMBER_INK),
        ("PROCESSING", AMBER, AMBER_INK),
        ("WRITEBACK_PENDING", AMBER, AMBER_INK),
        ("FAILED", RED, RED_INK), ("REJECTED", RED, RED_INK)])
    reqs.append({"repeatCell": {
        "range": {"sheetId": pg, "startRowIndex": 0, "endRowIndex": 1,
                  "startColumnIndex": 10, "endColumnIndex": 12},
        "cell": {"userEnteredFormat": {
            "backgroundColor": ACCENT,
            "textFormat": {"bold": True, "fontSize": 9,
                           "fontFamily": HEAD_FONT, "foregroundColor": INK}}},
        "fields": "userEnteredFormat(backgroundColor,textFormat)"}})

    if a.rename:
        reqs.append({"updateSpreadsheetProperties": {
            "properties": {"title": a.rename}, "fields": "title"}})

    print(f"workbook : {meta['properties']['title']}")
    print(f"preserving {preserved} original conditional-format rule(s); "
          f"replacing {dropped} of this script's own")
    print(f"{len(reqs)} formatting request(s). No cell VALUE is written.")
    if not a.apply:
        print("PLAN ONLY. Re-run with --apply.")
        return 0

    for i in range(0, len(reqs), 50):
        chunk = reqs[i:i + 50]
        r = s.post(f"{API}/{sid}:batchUpdate", json={"requests": chunk},
                   timeout=180)
        if r.status_code >= 300:
            print(f"FAILED on {i}-{i + len(chunk) - 1}: HTTP "
                  f"{r.status_code}\n{r.text[:600]}")
            return 2
        print(f"   applied {i}-{i + len(chunk) - 1}")
    print("\nstyled. Values untouched.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
