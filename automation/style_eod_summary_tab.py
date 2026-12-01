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
       frozen        row 1, and the four identity columns
       banding       so a 24-column row is readable across
       filter        on the header row
       widths        Reason wide, counts narrow

   And the colours that carry meaning, as CONDITIONAL formats on the
   values rather than static fills:

       Timeliness    ON_TIME green  LATE amber  NOT_SUBMITTED red
                     NOT_VERIFIABLE grey
       EOD Submitted NO red
       Result        BLOCKED red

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

from collector import three_source_report as tsr       # noqa: E402

TAB = tsr.EOD_SUMMARY.title
NEIGHBOUR = "15-00 EOD Validation"

HEADER_BG = "#37474F"
HEADER_FG = "#FFFFFF"

GREEN = "#E8F5E9"
AMBER = "#FFF8E1"
RED = "#FFEBEE"
GREY = "#ECEFF1"

#: Per-column pixel widths. `Reason` carries a sentence and everything
#: else is a count or a short token, so a uniform width wastes the one
#: column that needs room.
#: Widths for the per-work-card layout (approved 2026-12-01). Work Details
#: gets by far the most room: it is the employee's own answer to "what did
#: you do?" and the reason the tab exists. The identity columns are narrow
#: because they are frozen and read at a glance.
WIDTHS = {
    "Card Key": 150, "Work Date": 95, "Employee": 115, "Staff ID": 75,
    "EOD Submitted": 135, "Submitted At": 165, "Timeliness": 120,
    "EOD Work Count": 85,
    "Work Category": 150, "Account": 180,
    #: The point of the redesign.
    "Work Details": 520,
    "IDs Worked On": 230, "Hours": 70,
    "Work Status": 105, "Priority": 85, "Proof Link": 260,
    "EOD Status": 95, "Validated At": 165, "Validation Notes": 320,
}

#: Columns whose text is long enough to need wrapping rather than clipping.
WRAPPED = ("Work Details", "IDs Worked On", "Proof Link",
           "Validation Notes", "Account")

#: Short, countable or coded columns, centred so a column of them scans.
CENTRED = ("Staff ID", "EOD Submitted", "Timeliness", "EOD Work Count",
           "Hours", "Work Status", "Priority", "EOD Status")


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
    for value, colour in (("ON_TIME", GREEN), ("LATE", AMBER),
                          ("NOT_SUBMITTED", RED),
                          ("NOT_VERIFIABLE", GREY)):
        reqs.append(text_rule(sheet_id, col["Timeliness"], value, colour,
                              rows))
    #: Phase 4 A: submission. UNKNOWN is GREY, never red - "the register
    #: did not answer" is not the employee's failing and must not look
    #: like one.
    for value, colour in ((tsr.SUBMITTED, GREEN),
                          (tsr.NOT_SUBMITTED, RED),
                          (tsr.SUBMISSION_UNKNOWN, GREY)):
        reqs.append(text_rule(sheet_id, col["EOD Submitted"], value,
                              colour, rows))
    #: Phase 4 B: the employee's OWN reported status, in the source's own
    #: words. Green here means "they said Done", never "verified done" -
    #: that distinction is the whole of Phase 4, and nothing on this tab
    #: claims verification.
    for value, colour in (("Done", GREEN), ("In Progress", AMBER)):
        reqs.append(text_rule(sheet_id, col["Work Status"], value, colour,
                              rows))
    #: Phase 4 C: the QA outcome. REVIEW is grey and BLOCKED red; there is
    #: no PASS rule, because no scoring policy is approved.
    reqs.append(text_rule(sheet_id, col["EOD Status"], "BLOCKED", RED, rows))
    reqs.append(text_rule(sheet_id, col["EOD Status"], "REVIEW", GREY, rows))
    #: A missing proof is amber, not red: it is a gap to chase, and the
    #: source has none on 2,032 of 4,839 rows.
    reqs.append(text_rule(sheet_id, col["Proof Link"], tsr.NO_PROOF,
                          AMBER, rows))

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
          and len(after.get("conditionalFormats", [])) == 12
          and len(after.get("bandedRanges", [])) == 0
          and "basicFilter" in after)
    print("\nSTYLE READ-BACK " + ("PASS" if ok else "MISMATCH"))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
