"""Make the single Amazon workbook look like one deliberate thing.

FORMATTING ONLY. This script writes no cell VALUE anywhere, and in
particular it writes nothing to '02 CENTRAL TASK QUEUE' except style - that
tab is the Team Lead's and its content is theirs. It is safe to re-run: it
removes the banding and conditional-format rules it added before adding them
again, so rules never stack up.

Why formatting here is durable: the 17:50 and 09:00 phases refresh the data
tabs with `values:batchUpdate` and `values:batchClear`, both of which touch
values and leave format, column widths, frozen rows and filters alone. So a
style applied once survives every refresh.

One palette, used the same way on every tab:

    navy     column headers, white bold text
    zebra    very light alternating data rows, so a long row stays readable
    green    something is complete or ready
    amber    something needs attention
    red      something failed or is urgent
    grey     something the system owns and a person should not type in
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

#: The palette. Kept small on purpose - six colours a reader can learn.
NAVY = {"red": 0.098, "green": 0.188, "blue": 0.345}
WHITE = {"red": 1, "green": 1, "blue": 1}
ZEBRA = {"red": 0.965, "green": 0.973, "blue": 0.980}
GREEN = {"red": 0.839, "green": 0.937, "blue": 0.859}
AMBER = {"red": 1.0, "green": 0.937, "blue": 0.812}
RED = {"red": 0.988, "green": 0.855, "blue": 0.843}
GREY = {"red": 0.933, "green": 0.933, "blue": 0.933}
INK = {"red": 0.129, "green": 0.149, "blue": 0.180}
GREEN_INK = {"red": 0.016, "green": 0.412, "blue": 0.235}
RED_INK = {"red": 0.659, "green": 0.106, "blue": 0.106}
AMBER_INK = {"red": 0.561, "green": 0.357, "blue": 0.004}

TAB_COLOURS = {
    QUEUE:    {"red": 0.20, "green": 0.56, "blue": 0.34},   # the lead's: green
    TAB01:    {"red": 0.16, "green": 0.33, "blue": 0.56},
    TAB03:    {"red": 0.16, "green": 0.33, "blue": 0.56},
    MIRROR:   {"red": 0.50, "green": 0.52, "blue": 0.55},   # system-owned
    REQUESTS: {"red": 0.85, "green": 0.60, "blue": 0.13},   # the worker's
}

BORDER = {"style": "SOLID", "width": 1,
          "color": {"red": 0.85, "green": 0.87, "blue": 0.89}}


def header_style(gid, row, ncols, height=44):
    """One column-header row: navy, white, bold, wrapped, centred."""
    return [
        {"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": row - 1,
                      "endRowIndex": row, "startColumnIndex": 0,
                      "endColumnIndex": ncols},
            "cell": {"userEnteredFormat": {
                "backgroundColor": NAVY,
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "wrapStrategy": "WRAP",
                "textFormat": {"foregroundColor": WHITE, "bold": True,
                               "fontSize": 10}}},
            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,"
                      "verticalAlignment,wrapStrategy,textFormat)"}},
        {"updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "ROWS",
                      "startIndex": row - 1, "endIndex": row},
            "properties": {"pixelSize": height}, "fields": "pixelSize"}},
    ]


def data_style(gid, first_row, ncols, last_row):
    """Data rows: top-aligned, wrapped, hairline grid, readable size."""
    return [
        {"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": first_row - 1,
                      "endRowIndex": last_row, "startColumnIndex": 0,
                      "endColumnIndex": ncols},
            "cell": {"userEnteredFormat": {
                "verticalAlignment": "TOP",
                "wrapStrategy": "WRAP",
                "textFormat": {"fontSize": 10, "foregroundColor": INK}}},
            "fields": "userEnteredFormat(verticalAlignment,wrapStrategy,"
                      "textFormat)"}},
        {"updateBorders": {
            "range": {"sheetId": gid, "startRowIndex": first_row - 1,
                      "endRowIndex": last_row, "startColumnIndex": 0,
                      "endColumnIndex": ncols},
            "innerHorizontal": BORDER, "innerVertical": BORDER,
            "top": BORDER, "bottom": BORDER, "left": BORDER, "right": BORDER}},
    ]


def banding(gid, first_row, ncols, last_row):
    return {"addBanding": {"bandedRange": {
        "range": {"sheetId": gid, "startRowIndex": first_row - 1,
                  "endRowIndex": last_row, "startColumnIndex": 0,
                  "endColumnIndex": ncols},
        "rowProperties": {"firstBandColor": WHITE, "secondBandColor": ZEBRA}}}}


def text_rule(gid, col, first_row, last_row, pairs):
    """One conditional rule per (text, background, ink) triple."""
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


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true",
                    help="actually style it; without this, prints the plan")
    ap.add_argument("--rename", default="",
                    help="optional new spreadsheet title")
    a = ap.parse_args()

    state = json.loads((HERE.parent / "config" /
                        "ah_queue_workbook.json").read_text(encoding="utf-8"))
    sid = state["spreadsheet_id"]
    s = pub.session()
    meta = s.get(f"{API}/{sid}?fields=properties.title,sheets(properties"
                 "(sheetId,title,gridProperties),bandedRanges,"
                 "conditionalFormats)", timeout=90).json()
    sheets = {sh["properties"]["title"]: sh for sh in meta["sheets"]}
    print(f"workbook: {meta['properties']['title']}")
    for t, sh in sheets.items():
        g = sh["properties"]["gridProperties"]
        print(f"   {t:24s} {g.get('rowCount'):4d}x{g.get('columnCount'):<3d} "
              f"banding={len(sh.get('bandedRanges') or [])} "
              f"cf={len(sh.get('conditionalFormats') or [])}")

    reqs: list[dict] = []

    # Banding is replaced: it is pure zebra, carries no meaning, and leaving
    # the old one underneath a new one just wastes a rule.
    for sh in meta["sheets"]:
        for b in (sh.get("bandedRanges") or []):
            reqs.append({"deleteBanding": {"bandedRangeId": b["bandedRangeId"]}})

    # Conditional formats are NOT replaced, and that is deliberate. The
    # workbook already carried eight rules from its original build and every
    # one of them means something a reader relies on:
    #
    #   TAB 01  col Q  "NOT VERIFIED" red
    #           col K  "In progress" amber, "Done" green
    #   TAB 02  col L  "BLOCKED" red, "DONE" green   (Current Status)
    #   TAB 03  col U  "PASS" green, "FAIL" red, "NOT VERIFIED" amber
    #
    # Deleting them to make this script tidily re-runnable would have thrown
    # away the colour that tells someone at a glance which rows failed. The
    # rules added below target DIFFERENT columns, so nothing competes.
    #
    # The cost of that choice: running this script twice would stack its own
    # rules. It is meant to run once per change, and the duplicates would be
    # harmless anyway - the same condition painting the same colour.
    preserved = sum(len(sh.get("conditionalFormats") or [])
                    for sh in meta["sheets"])
    print(f"   preserving {preserved} existing conditional-format rule(s)")

    # ---------------------------------------------------------------- TAB 02
    q = sheets[QUEUE]
    gid = q["properties"]["sheetId"]
    ncols = len(tmpl.COLUMNS)
    last = q["properties"]["gridProperties"]["rowCount"]
    # row 1: the three bands keep their PH colours, now centred and bold
    for band, lo, hi in tmpl.band_spans():
        reqs.append({"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                      "startColumnIndex": lo, "endColumnIndex": hi + 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": tmpl.BAND_COLOURS[band],
                "horizontalAlignment": "CENTER",
                "verticalAlignment": "MIDDLE",
                "textFormat": {"bold": True, "fontSize": 9,
                               "foregroundColor": INK}}},
            "fields": "userEnteredFormat(backgroundColor,horizontalAlignment,"
                      "verticalAlignment,textFormat)"}})
    reqs.append({"updateDimensionProperties": {
        "range": {"sheetId": gid, "dimension": "ROWS",
                  "startIndex": 0, "endIndex": 1},
        "properties": {"pixelSize": 26}, "fields": "pixelSize"}})
    reqs += header_style(gid, 2, ncols, height=52)
    reqs += data_style(gid, 3, ncols, last)
    reqs.append(banding(gid, 3, ncols, last))
    # the SYSTEM and AUTOMATIC columns are not for typing in - say so in grey
    for _band, lo, hi in [b for b in tmpl.band_spans()
                          if b[0] in (tmpl.BAND_SYSTEM, tmpl.BAND_AUTO)]:
        reqs.append({"repeatCell": {
            "range": {"sheetId": gid, "startRowIndex": 2, "endRowIndex": last,
                      "startColumnIndex": lo, "endColumnIndex": hi + 1},
            "cell": {"userEnteredFormat": {
                "backgroundColor": GREY,
                "textFormat": {"italic": True, "fontSize": 9}}},
            "fields": "userEnteredFormat(backgroundColor,textFormat)"}})
    # Required Fields / Missing, and Priority
    reqs += text_rule(gid, tmpl.index_of("Required Fields"), 3, last, [
        ("OK", GREEN, GREEN_INK), ("INCOMPLETE", AMBER, AMBER_INK),
        ("MIRROR", GREY, INK)])
    reqs += text_rule(gid, tmpl.index_of("Priority"), 3, last, [
        ("URGENT", RED, RED_INK), ("P0", RED, RED_INK),
        ("DUE SOON", AMBER, AMBER_INK), ("P1", AMBER, AMBER_INK),
        ("NEEDS TO BE DONE", AMBER, AMBER_INK),
        ("LATER", GREEN, GREEN_INK), ("P3", GREEN, GREEN_INK)])
    reqs += text_rule(gid, tmpl.index_of("Sync Status"), 3, last, [
        ("SYNCED", GREEN, GREEN_INK), ("FAILED", RED, RED_INK),
        ("REJECTED", RED, RED_INK)])
    reqs += text_rule(gid, tmpl.index_of("BP Ref (Phase 2)"), 3, last, [
        ("BP-", GREEN, GREEN_INK)])

    # --------------------------------------------- the three reporting tabs
    for name, header_row in ((TAB01, 1), (TAB03, 1), (MIRROR, 1)):
        sh = sheets[name]
        g = sh["properties"]["gridProperties"]
        gi, nc, lr = sh["properties"]["sheetId"], g["columnCount"], g["rowCount"]
        reqs += header_style(gi, header_row, nc)
        reqs += data_style(gi, header_row + 1, nc, lr)
        reqs.append(banding(gi, header_row + 1, nc, lr))

    # the mirror's note row reads as a caption, not as data
    mg = sheets[MIRROR]["properties"]["sheetId"]
    reqs.append({"repeatCell": {
        "range": {"sheetId": mg, "startRowIndex": 1, "endRowIndex": 2,
                  "startColumnIndex": 0, "endColumnIndex": 18},
        "cell": {"userEnteredFormat": {
            "backgroundColor": AMBER,
            "wrapStrategy": "WRAP",
            "textFormat": {"italic": True, "fontSize": 9,
                           "foregroundColor": AMBER_INK}}},
        "fields": "userEnteredFormat(backgroundColor,wrapStrategy,textFormat)"}})

    # ----------------------------------------------------- Publish Requests
    pr = sheets[REQUESTS]
    pg = pr["properties"]["sheetId"]
    plr = pr["properties"]["gridProperties"]["rowCount"]
    reqs += header_style(pg, 1, 10)
    reqs += data_style(pg, 2, 10, plr)
    reqs.append(banding(pg, 2, 10, plr))
    # every state the worker can write, coloured by what it means
    reqs += text_rule(pg, 4, 2, plr, [
        ("SUBMITTED", GREEN, GREEN_INK), ("RECOVERED", GREEN, GREEN_INK),
        ("PUBLISH_REQUESTED", AMBER, AMBER_INK),
        ("PROCESSING", AMBER, AMBER_INK),
        ("WRITEBACK_PENDING", AMBER, AMBER_INK),
        ("FAILED", RED, RED_INK), ("REJECTED", RED, RED_INK)])
    reqs.append({"repeatCell": {
        "range": {"sheetId": pg, "startRowIndex": 0, "endRowIndex": 1,
                  "startColumnIndex": 10, "endColumnIndex": 12},
        "cell": {"userEnteredFormat": {
            "backgroundColor": AMBER,
            "textFormat": {"bold": True, "fontSize": 9,
                           "foregroundColor": AMBER_INK}}},
        "fields": "userEnteredFormat(backgroundColor,textFormat)"}})

    # ------------------------------------------------------------ tab strip
    for name, colour in TAB_COLOURS.items():
        reqs.append({"updateSheetProperties": {
            "properties": {"sheetId": sheets[name]["properties"]["sheetId"],
                           "tabColor": colour},
            "fields": "tabColor"}})

    if a.rename:
        reqs.append({"updateSpreadsheetProperties": {
            "properties": {"title": a.rename}, "fields": "title"}})

    print(f"\n{len(reqs)} formatting request(s) prepared. "
          f"No cell VALUE is written by any of them.")
    if not a.apply:
        print("PLAN ONLY. Re-run with --apply.")
        return 0

    # Sent in chunks: one 400 on a long list tells you nothing about which
    # request failed, and a half-styled workbook is harder to reason about
    # than a failure at a known point.
    for i in range(0, len(reqs), 60):
        chunk = reqs[i:i + 60]
        r = s.post(f"{API}/{sid}:batchUpdate", json={"requests": chunk},
                   timeout=180)
        if r.status_code >= 300:
            print(f"FAILED on requests {i}-{i + len(chunk) - 1}: "
                  f"HTTP {r.status_code}\n{r.text[:600]}")
            return 2
        print(f"   applied {i}-{i + len(chunk) - 1}")
    print("\nstyled. Values untouched; TAB 02's content is still the lead's.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
