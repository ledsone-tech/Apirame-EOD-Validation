"""Place and format the `EOD Summary` tab.

Two jobs, both idempotent:

1. **Position.** Move it to sit directly beside `15-00 EOD Validation`,
   because that is the tab a lead opens for EOD, and a summary of the
   previous day's EOD belongs next to it rather than at the far right
   behind thirty archive tabs.

2. **Format.** The tab was created with a header row and nothing else -
   no frozen panes, no banding, no filter, 0 formatted cells - so it read
   as a raw dump next to the workbook's styled tabs. This gives it the
   same visual language the rest of the workbook already uses:

       header        #37474F on white, bold, wrapped    (as row 4 of the
                                                         live tabs)
       frozen        row 1, and the four identity columns through
                     `Canonical Staff ID`
       filter        on the header row
       widths        `Work Summary` widest, counts narrow

   And the colours that carry meaning, as CONDITIONAL formats on the
   values rather than static fills. The vocabulary is
   `collector.eod_employee_summary`'s, imported rather than retyped, so a
   renamed state cannot leave a rule matching a string nothing emits:

       Timeliness             ON TIME green   LATE amber
                              NOT SUBMITTED red   NOT VERIFIED grey
       EOD Submission Status  SUBMITTED green  NOT SUBMITTED red
                              NOT VERIFIED grey
       Evidence Verification  VERIFIED green  PARTIAL amber
                              NOT VERIFIED grey
       Validation Result      REVIEW amber    NOT VERIFIED grey
       Missing Proof Count    > 0 red

   **No PASS rule and no FAIL rule.** Neither value can be produced - no
   scoring policy is approved - and a green PASS cell would be the whole
   prohibited thing arriving through the styling instead of the data.

   Grey, never red, for every NOT VERIFIED: an unreadable source and an
   unresolved identity are system states, and the brief is explicit that
   a system error must not be presented as an employee failure.

   Conditional, not static, for the same reason `Escalation History` uses
   rules: a static fill has to be re-applied for every row the next run
   adds, and a run that dies between writing a row and colouring it
   leaves a row that looks like a different verdict. A rule colours
   whatever is there, including rows written months from now.

Idempotence
-----------
Conditional formats and banded ranges are additive, so applying this
twice would stack duplicate rules that are invisible in the UI and
impossible to reason about later - which is how the DM queue dropdowns
ended up on the wrong columns. So this script DELETES every rule and
band on this one tab before adding its own, and it only ever touches the
sheet whose title is `EOD Summary`.

    python automation/style_eod_summary_tab.py           # dry run
    python automation/style_eod_summary_tab.py --live
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "04_Build"))
sys.path.insert(0, str(ROOT / "automation"))

from collector import eod_employee_summary as ees      # noqa: E402
from collector import three_source_report as tsr       # noqa: E402

TAB = tsr.EOD_SUMMARY.title
NEIGHBOUR = "15-00 EOD Validation"

HEADER_BG = "#37474F"
HEADER_FG = "#FFFFFF"

GREEN = "#E8F5E9"
AMBER = "#FFF8E1"
RED = "#FFEBEE"
GREY = "#ECEFF1"

#: Per-column pixel widths for the EMPLOYEE-WISE layout (2026-12-02).
#: `Work Summary` gets by far the most room: it is every work card that
#: employee filed, aggregated, and the reason a manager opens the tab.
#: The counts are narrow so a column of them scans as a column, and the
#: identity columns are narrow because they are frozen and read at a
#: glance. A column named here that the layout does not carry is skipped,
#: so this map can hold both vocabularies without raising.
WIDTHS = {
    "Employee Key": 150, "Work Date": 95,
    "Employee Name": 130, "Canonical Staff ID": 95,
    "EOD Submission Status": 140, "Submitted At (Asia/Colombo)": 170,
    "Timeliness": 115,
    "Assigned Task Count": 85, "EOD Work Card Count": 90,
    "Claimed Done": 80, "In Progress": 80, "Blocked": 70,
    "System Closed / Excluded": 95,
    "Work Categories": 170, "Accounts / Marketplaces": 200,
    "Total Reported Hours": 90,
    "Task IDs / SKU / Listing References": 240,
    #: The point of the redesign.
    "Work Summary": 520,
    "Proof Provided Count": 90, "Missing Proof Count": 90,
    "Evidence Verification": 120, "Validation Result": 115,
    "Exact Validation Reason": 340, "Details Link": 220,
    #: Wide enough for "MATCH 2 / MISMATCH 0 / REVIEW 13 of 15"
    #: without wrapping, and no wider: it is a count, so it must
    #: not compete for attention with `Work Summary`.
    "Assigned Task Reconciliation": 260,
}

#: Columns whose text is long enough to need wrapping rather than clipping.
WRAPPED = ("Work Summary", "Task IDs / SKU / Listing References",
           "Accounts / Marketplaces", "Work Categories",
           "Exact Validation Reason", "Details Link")

#: Short, countable or coded columns, centred so a column of them scans.
CENTRED = ("Canonical Staff ID", "EOD Submission Status", "Timeliness",
           "Assigned Task Count", "EOD Work Card Count", "Claimed Done",
           "In Progress", "Blocked", "System Closed / Excluded",
           "Total Reported Hours", "Proof Provided Count",
           "Missing Proof Count", "Evidence Verification",
           "Validation Result")


def rgb(hex_colour: str) -> dict:
    h = hex_colour.lstrip("#")
    return {"red": int(h[0:2], 16) / 255, "green": int(h[2:4], 16) / 255,
            "blue": int(h[4:6], 16) / 255}


def _target(team_key: str = "team18") -> str:
    """That TEAM's workbook. Defaulting to team18 for every team is how
    one lead's tab gets styled four times and three are left raw."""
    from collector import team_profile as tp
    prof = tp.get_profile(team_key)
    cfg_file = Path.home() / ".eod_secrets" / f"{prof.key}_three_source.json"
    tid = None
    if cfg_file.is_file():
        tid = json.loads(cfg_file.read_text(encoding="utf-8")
                         ).get("staging_spreadsheet_id")
    if not tid:
        tid = json.loads(prof.delivery_file.read_text(encoding="utf-8")
                         )["spreadsheet_id"]
    return tid


def text_rule(sheet_id: int, col: int, value: str, bg: str,
              rows: int) -> dict:
    """Colour one column's cell when its text equals `value` exactly."""
    return {"addConditionalFormatRule": {"rule": {
        "ranges": [{"sheetId": sheet_id, "startRowIndex": 1,
                    "endRowIndex": rows,
                    "startColumnIndex": col, "endColumnIndex": col + 1}],
        "booleanRule": {
            "condition": {"type": "TEXT_EQ",
                          "values": [{"userEnteredValue": value}]},
            "format": {"backgroundColor": rgb(bg)}}},
        "index": 0}}


def number_gt_rule(sheet_id: int, col: int, limit: int, bg: str,
                   rows: int) -> dict:
    """Colour one column's cell when its NUMBER exceeds `limit`.

    A count column cannot be coloured by text equality: `Missing Proof
    Count` is 0, 1, 2 or 4, and listing every value a team might ever
    reach is how a rule silently stops matching.
    """
    return {"addConditionalFormatRule": {"rule": {
        "ranges": [{"sheetId": sheet_id, "startRowIndex": 1,
                    "endRowIndex": rows,
                    "startColumnIndex": col, "endColumnIndex": col + 1}],
        "booleanRule": {
            "condition": {"type": "NUMBER_GREATER",
                          "values": [{"userEnteredValue": str(limit)}]},
            "format": {"backgroundColor": rgb(bg)}}},
        "index": 0}}


def build_requests(sheet_id: int, index_now: int, want_index: int,
                   rows: int, n_rules: int, n_bands: int) -> list:
    headers = list(tsr.EOD_SUMMARY.headers)
    ncols = len(headers)
    col = {h: i for i, h in enumerate(headers)}
    reqs: list = []

    # -- clear what we own, so a second run replaces instead of stacking
    for _ in range(n_rules):
        reqs.append({"deleteConditionalFormatRule":
                     {"sheetId": sheet_id, "index": 0}})

    # -- position and frozen panes
    if index_now != want_index:
        reqs.append({"updateSheetProperties": {
            "properties": {"sheetId": sheet_id, "index": want_index},
            "fields": "index"}})
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": sheet_id,
                       "gridProperties": {"frozenRowCount": 1,
                                          "frozenColumnCount": 4}},
        "fields": ("gridProperties.frozenRowCount,"
                   "gridProperties.frozenColumnCount")}})

    # -- header row
    reqs.append({"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1,
                  "startColumnIndex": 0, "endColumnIndex": ncols},
        "cell": {"userEnteredFormat": {
            "backgroundColor": rgb(HEADER_BG),
            "horizontalAlignment": "CENTER",
            "verticalAlignment": "MIDDLE",
            "wrapStrategy": "WRAP",
            "textFormat": {"bold": True, "fontSize": 10,
                           "foregroundColor": rgb(HEADER_FG)}}},
        "fields": ("userEnteredFormat(backgroundColor,horizontalAlignment,"
                   "verticalAlignment,wrapStrategy,textFormat)")}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": sheet_id, "dimension": "ROWS",
                  "startIndex": 0, "endIndex": 1},
        "properties": {"pixelSize": 56}, "fields": "pixelSize"}})

    # -- data rows: top-aligned and wrapped, so a long Reason does not
    #    push every other column's text out of sight
    reqs.append({"repeatCell": {
        "range": {"sheetId": sheet_id, "startRowIndex": 1,
                  "endRowIndex": rows, "startColumnIndex": 0,
                  "endColumnIndex": ncols},
        "cell": {"userEnteredFormat": {"verticalAlignment": "TOP",
                                       "wrapStrategy": "CLIP"}},
        "fields": "userEnteredFormat(verticalAlignment,wrapStrategy)"}})
    for name in WRAPPED:
        reqs.append({"repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1,
                      "endRowIndex": rows,
                      "startColumnIndex": col[name],
                      "endColumnIndex": col[name] + 1},
            "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP"}},
            "fields": "userEnteredFormat.wrapStrategy"}})

    # -- centre the counts; a right-ragged column of integers is hard to scan
    for name in CENTRED:
        reqs.append({"repeatCell": {
            "range": {"sheetId": sheet_id, "startRowIndex": 1,
                      "endRowIndex": rows, "startColumnIndex": col[name],
                      "endColumnIndex": col[name] + 1},
            "cell": {"userEnteredFormat": {"horizontalAlignment": "CENTER"}},
            "fields": "userEnteredFormat.horizontalAlignment"}})

    # -- widths
    for name, px in WIDTHS.items():
        if name not in col:
            continue
        reqs.append({"updateDimensionProperties": {
            "range": {"sheetId": sheet_id, "dimension": "COLUMNS",
                      "startIndex": col[name], "endIndex": col[name] + 1},
            "properties": {"pixelSize": px}, "fields": "pixelSize"}})

    # -- NO alternating banding. A banded range OVERRIDES the cell
    #    background, so the approved date banding - one colour per work
    #    date, the thing a lead navigates this tab by - would simply be
    #    invisible underneath it. Existing bands are still deleted by the
    #    caller. One row-colour system, and it is the date one.

    # -- the colours that carry meaning
    #: `Timeliness`. GREY for NOT VERIFIED, never red: "we could not tell"
    #: is not a failure and must not be dressed as one.
    for value, colour in ((ees.ON_TIME, GREEN), (ees.LATE, AMBER),
                          (ees.NOT_SUBMITTED, RED),
                          (ees.NOT_VERIFIED, GREY)):
        reqs.append(text_rule(sheet_id, col["Timeliness"], value, colour,
                              rows))
    #: Submission. Same rule, same reason: a register that did not answer
    #: and an unresolved identity are both NOT VERIFIED, and both grey.
    for value, colour in ((ees.SUBMITTED, GREEN),
                          (ees.NOT_SUBMITTED, RED),
                          (ees.NOT_VERIFIED, GREY)):
        reqs.append(text_rule(sheet_id, col["EOD Submission Status"], value,
                              colour, rows))
    #: Evidence. PARTIAL is amber - a proof link was filed and nobody has
    #: opened it - and a VERIFIED rule exists even though nothing can
    #: return VERIFIED today, so the colour is ready the day an inspector
    #: is built rather than being a second change to remember.
    for value, colour in ((ees.VERIFIED, GREEN), (ees.PARTIAL, AMBER),
                          (ees.NOT_VERIFIED, GREY)):
        reqs.append(text_rule(sheet_id, col["Evidence Verification"], value,
                              colour, rows))
    #: The outcome. REVIEW is amber (a human owes this row a look) and NOT
    #: VERIFIED grey. **There is no PASS rule and no FAIL rule**, because
    #: no scoring policy is approved - a green PASS cell would be the
    #: whole prohibited thing arriving through the styling.
    reqs.append(text_rule(sheet_id, col["Validation Result"], ees.REVIEW,
                          AMBER, rows))
    reqs.append(text_rule(sheet_id, col["Validation Result"],
                          ees.NOT_VERIFIED, GREY, rows))
    #: A missing proof is RED on this tab, not amber: the brief asks for
    #: red on confirmed missing proof, and the count is already an
    #: aggregate - a non-zero value means at least one card has no link.
    reqs.append(number_gt_rule(sheet_id, col["Missing Proof Count"], 0,
                               RED, rows))

    # -- filter on the header row
    reqs.append({"setBasicFilter": {"filter": {"range": {
        "sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": rows,
        "startColumnIndex": 0, "endColumnIndex": ncols}}}})
    return reqs


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--team", default="team18")
    args = ap.parse_args(argv)

    import google_credentials as gc

    sh = gc.authorize().open_by_key(_target(args.team))
    meta = sh.fetch_sheet_metadata()

    sheets = {s["properties"]["title"]: s for s in meta["sheets"]}
    if TAB not in sheets:
        print(f"{TAB!r} does not exist. Run add_eod_summary_tab.py --live "
              f"first.")
        return 2
    if NEIGHBOUR not in sheets:
        print(f"{NEIGHBOUR!r} not found, so there is nothing to sit beside.")
        return 2

    me = sheets[TAB]
    sheet_id = me["properties"]["sheetId"]
    index_now = me["properties"]["index"]
    rows = me["properties"]["gridProperties"]["rowCount"]
    want_index = sheets[NEIGHBOUR]["properties"]["index"] + 1
    n_rules = len(me.get("conditionalFormats", []))
    bands = me.get("bandedRanges", [])

    print(f"{TAB!r}: index {index_now} -> {want_index} "
          f"(beside {NEIGHBOUR!r})")
    print(f"  existing rules to replace : {n_rules}")
    print(f"  existing bands to replace : {len(bands)}")

    reqs = [{"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}}
            for b in bands]
    reqs += build_requests(sheet_id, index_now, want_index, rows,
                           n_rules, len(bands))
    print(f"  requests                  : {len(reqs)}")
    #: Counted from what is about to be SENT, not written as a literal.
    #: The old `== 12` had to be found and edited every time a rule was
    #: added, and a stale number turns a good style run into a MISMATCH.
    want_rules = sum(1 for r in reqs if "addConditionalFormatRule" in r)
    print(f"  conditional rules to add  : {want_rules}")

    if not args.live:
        print("DRY RUN: nothing was sent to Google.")
        return 0

    sh.batch_update({"requests": reqs})

    meta = sh.fetch_sheet_metadata()
    after = {s["properties"]["title"]: s for s in meta["sheets"]}[TAB]
    gp = after["properties"]["gridProperties"]
    print("\nread back from Google:")
    print(f"  index        : {after['properties']['index']} "
          f"(expected {want_index})")
    print(f"  frozenRows   : {gp.get('frozenRowCount')}")
    print(f"  frozenCols   : {gp.get('frozenColumnCount')}")
    print(f"  condFormats  : {len(after.get('conditionalFormats', []))}")
    print(f"  bandedRanges : {len(after.get('bandedRanges', []))}")
    print(f"  basicFilter  : {'basicFilter' in after}")
    print(f"  neighbour    : index "
          f"{ {s['properties']['title']: s for s in meta['sheets']}[NEIGHBOUR]['properties']['index'] }")

    ok = (after["properties"]["index"] == want_index
          and gp.get("frozenRowCount") == 1
          and gp.get("frozenColumnCount") == 4
          and len(after.get("conditionalFormats", [])) == want_rules
          and len(after.get("bandedRanges", [])) == 0
          and "basicFilter" in after)
    print("\nSTYLE READ-BACK " + ("PASS" if ok else "MISMATCH"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
