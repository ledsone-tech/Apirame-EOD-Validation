"""Create the authoritative AH Central Task Queue workbook from the PH template.

Reuses `collector.dm_queue` - the canonical queue contract - rather than
retyping its columns. The only AH-specific changes are the Task ID prefix
(`TMP-AH-`), the queue ref prefix (`AH-QUEUE-`) and the roster the
`Assigned To` list offers. Everything else, including the band layout, the
help text and the two automatic formulas, comes from the PH definition, so
AH cannot drift from PH without the PH file changing first.

Two tabs, in the shape the live code expects:

  "Central Task Queue"  row 1 = merged band labels, row 2 = the 21 headers,
                        data from row 3 (that is the row
                        `dm_queue.required_fields_formula` is written for).
                        The Apps Script searches the first 12 rows for the
                        `Task ID` header, so row 2 is safe.
  "Publish Requests"    row 1 = the 10 headers the worker asserts, data from
                        row 2, worker heartbeat in L1.

It creates nothing if the workbook already exists in
`config/ah_queue_workbook.json`: a second queue would be a second opinion
about what Amazon has been asked to do.

Writes nothing to any employee's My Work sheet and publishes no task.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, r"C:/Users/LED 222/Peries-EOD-Validation-Team-Configurable/04_Build")

from collector import dm_queue as tmpl                        # noqa: E402
from collector import publish_requests as prq                 # noqa: E402

import publish_ah_workbook as pub                             # noqa: E402

SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
STATE = HERE.parent / "config" / "ah_queue_workbook.json"
MAPPINGS = HERE.parent / "config" / "ah_mywork_sources.json"

TITLE = "Amazon Team (AH) - Central Task Queue"
QUEUE_TAB = tmpl.TAB_TITLE                      # "Central Task Queue"
REQ_TAB = prq.TAB                               # "Publish Requests"
DATA_ROWS = 200

#: AH's own identity tokens, verified against collector.task_identity.
TASK_ID_PREFIX = "TMP-AH-"
QUEUE_REF_PREFIX = "AH-QUEUE-"


def roster() -> list[str]:
    """The five Amazon employees, from the verified My Work mappings.

    Read from the git-ignored file rather than typed here, so the dropdown
    cannot disagree with the delivery configuration.
    """
    if not MAPPINGS.is_file():
        raise SystemExit(
            f"{MAPPINGS.name} is missing. Run the My Work discovery first: "
            f"the Assigned To list must come from the verified mappings, not "
            f"from a list typed into this script.")
    d = json.loads(MAPPINGS.read_text(encoding="utf-8"))
    return [s["employee"] for s in d["sources"]]


def help_for(c) -> str:
    """The PH help text, with DM's wording made true for AH."""
    return (c.help_text
            .replace("{prefix}", TASK_ID_PREFIX)
            .replace("sixteen Digital Marketing employees",
                     "five Amazon Team employees")
            .replace("Digital Marketing", "Amazon Team"))


def queue_requests(gid: int) -> list[dict]:
    """The Central Task Queue tab: bands, headers, formulas, validation."""
    cols = tmpl.COLUMNS
    reqs: list[dict] = []

    # row 1: the band labels, merged across each span
    band_cells = [{"userEnteredValue": {"stringValue": ""}} for _ in cols]
    for band, lo, hi in tmpl.band_spans():
        band_cells[lo] = {
            "userEnteredValue": {"stringValue": band},
            "userEnteredFormat": {
                "horizontalAlignment": "CENTER",
                "textFormat": {"bold": True},
                "backgroundColor": _rgb(tmpl.BAND_COLOURS.get(band))}}
        if hi > lo:
            reqs.append({"mergeCells": {"mergeType": "MERGE_ALL", "range": {
                "sheetId": gid, "startRowIndex": 0, "endRowIndex": 1,
                "startColumnIndex": lo, "endColumnIndex": hi + 1}}})
    # row 2: the headers, with the PH help text as a cell note
    head_cells = [{
        "userEnteredValue": {"stringValue": c.heading},
        "note": help_for(c),
        "userEnteredFormat": {
            "textFormat": {"bold": True},
            "wrapStrategy": "WRAP",
            "verticalAlignment": "MIDDLE"}} for c in cols]
    reqs.append({"updateCells": {
        "rows": [{"values": band_cells}, {"values": head_cells}],
        "fields": "userEnteredValue,userEnteredFormat,note",
        "start": {"sheetId": gid, "rowIndex": 0, "columnIndex": 0}}})

    # the two AUTOMATIC columns are formulas, written per data row
    oi, pi = tmpl.index_of("Required Fields"), tmpl.index_of("Missing")
    for i in range(DATA_ROWS):
        row = 3 + i
        reqs.append({"updateCells": {
            "rows": [{"values": [
                {"userEnteredValue": {
                    "formulaValue": tmpl.required_fields_formula(row)}}]}],
            "fields": "userEnteredValue",
            "start": {"sheetId": gid, "rowIndex": row - 1, "columnIndex": oi}}})
        reqs.append({"updateCells": {
            "rows": [{"values": [
                {"userEnteredValue": {
                    "formulaValue": tmpl.missing_fields_formula(row)}}]}],
            "fields": "userEnteredValue",
            "start": {"sheetId": gid, "rowIndex": row - 1, "columnIndex": pi}}})

    # dropdowns: the template's own choices, plus the verified roster
    def validation(idx, values):
        return {"setDataValidation": {
            "range": {"sheetId": gid, "startRowIndex": 2,
                      "endRowIndex": 2 + DATA_ROWS,
                      "startColumnIndex": idx, "endColumnIndex": idx + 1},
            "rule": {"condition": {"type": "ONE_OF_LIST",
                                   "values": [{"userEnteredValue": v}
                                              for v in values]},
                     "showCustomUi": True, "strict": False}}}
    for c in cols:
        if c.choices:
            reqs.append(validation(tmpl.index_of(c.heading), list(c.choices)))
    reqs.append(validation(tmpl.index_of("Assigned To"), roster()))

    # widths from the template, and freeze the two header rows
    for i, c in enumerate(cols):
        reqs.append({"updateDimensionProperties": {
            "range": {"sheetId": gid, "dimension": "COLUMNS",
                      "startIndex": i, "endIndex": i + 1},
            "properties": {"pixelSize": c.width}, "fields": "pixelSize"}})
    reqs.append({"updateSheetProperties": {
        "properties": {"sheetId": gid,
                       "gridProperties": {"frozenRowCount": 2}},
        "fields": "gridProperties.frozenRowCount"}})
    return reqs


def request_tab_requests(gid: int) -> list[dict]:
    """The Publish Requests tab: header on row 1, heartbeat in L1."""
    cells = [{"userEnteredValue": {"stringValue": h},
              "userEnteredFormat": {"textFormat": {"bold": True}}}
             for h in prq.COLUMNS]
    # L is column index 11; K carries the label so L1 can hold the stamp
    while len(cells) < 10:
        cells.append({"userEnteredValue": {"stringValue": ""}})
    cells.append({"userEnteredValue": {"stringValue": prq.HEARTBEAT_LABEL},
                  "userEnteredFormat": {"textFormat": {"bold": True}}})
    cells.append({"userEnteredValue": {
        "stringValue": "(no worker has run for AH yet)"}})
    return [
        {"updateCells": {
            "rows": [{"values": cells}],
            "fields": "userEnteredValue,userEnteredFormat",
            "start": {"sheetId": gid, "rowIndex": 0, "columnIndex": 0}}},
        {"updateSheetProperties": {
            "properties": {"sheetId": gid,
                           "gridProperties": {"frozenRowCount": 1}},
            "fields": "gridProperties.frozenRowCount"}},
    ]


def _rgb(c):
    if not c:
        return {"red": 0.95, "green": 0.95, "blue": 0.95}
    if isinstance(c, dict):
        return c
    return {"red": c[0], "green": c[1], "blue": c[2]}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--create", action="store_true",
                    help="actually create it; without this, prints the plan")
    ap.add_argument("--share-with", default="",
                    help="an email to give writer access")
    a = ap.parse_args()

    tmpl.assert_contract()
    people = roster()
    print(f"template     : collector.dm_queue, contract OK, "
          f"{len(tmpl.COLUMNS)} columns")
    print(f"tabs         : '{QUEUE_TAB}' (header row 2) + "
          f"'{REQ_TAB}' (header row 1, heartbeat {prq.HEARTBEAT_CELL})")
    print(f"identity     : Task ID {TASK_ID_PREFIX}NNNN, "
          f"source_ref {QUEUE_REF_PREFIX}<Task ID>")
    print(f"roster       : {len(people)} employees from "
          f"{MAPPINGS.name} (verified mappings)")

    if STATE.is_file():
        st = json.loads(STATE.read_text(encoding="utf-8"))
        print(f"\nALREADY EXISTS: {st['url']}")
        print("Refusing to create a second queue workbook. A second queue "
              "would be a second opinion about what Amazon has been asked "
              "to do.")
        return 0

    if not a.create:
        print("\nPLAN ONLY. Nothing was created. Re-run with --create.")
        return 0

    s = pub.session()
    r = s.post(SHEETS, json={
        "properties": {"title": TITLE, "locale": "en_GB",
                       "timeZone": "Asia/Colombo"},
        "sheets": [{"properties": {"title": QUEUE_TAB, "index": 0,
                                   "gridProperties": {
                                       "rowCount": DATA_ROWS + 2,
                                       "columnCount": len(tmpl.COLUMNS)}}},
                   {"properties": {"title": REQ_TAB, "index": 1,
                                   "gridProperties": {"rowCount": 500,
                                                      "columnCount": 12}}}],
    }, timeout=120)
    if r.status_code >= 300:
        print(f"CREATE FAILED: HTTP {r.status_code}\n{r.text[:500]}")
        return 2
    meta = r.json()
    sid = meta["spreadsheetId"]
    gids = {sh["properties"]["title"]: sh["properties"]["sheetId"]
            for sh in meta["sheets"]}
    print(f"\ncreated      : {sid}")

    reqs = queue_requests(gids[QUEUE_TAB]) + request_tab_requests(gids[REQ_TAB])
    r2 = s.post(f"{SHEETS}/{sid}:batchUpdate",
                json={"requests": reqs}, timeout=180)
    if r2.status_code >= 300:
        print(f"FORMAT FAILED: HTTP {r2.status_code}\n{r2.text[:500]}")
        print(f"The workbook exists but is not laid out: {sid}")
        return 3
    print(f"laid out     : {len(reqs)} request(s) applied")

    shared = {}
    if a.share_with:
        d = s.post(f"https://www.googleapis.com/drive/v3/files/{sid}/permissions"
                   "?sendNotificationEmail=true",
                   json={"role": "writer", "type": "user",
                         "emailAddress": a.share_with}, timeout=90)
        shared = {"email_domain": a.share_with.split("@")[-1],
                  "role": "writer", "http": d.status_code}
        print(f"shared       : writer access, HTTP {d.status_code}")
        if d.status_code >= 300:
            print(f"               {d.text[:300]}")

    url = f"https://docs.google.com/spreadsheets/d/{sid}/edit"
    STATE.write_text(json.dumps({
        "_what": "The authoritative AH Central Task Queue workbook. "
                 "GIT-IGNORED: holds a real spreadsheet id.",
        "spreadsheet_id": sid, "url": url, "title": TITLE,
        "created_on": "2026-12-07",
        "tabs": {QUEUE_TAB: "header row 2, data from row 3",
                 REQ_TAB: f"header row 1, heartbeat {prq.HEARTBEAT_CELL}"},
        "task_id_prefix": TASK_ID_PREFIX,
        "queue_ref_prefix": QUEUE_REF_PREFIX,
        "template": "collector.dm_queue (the PH contract)",
        "shared": shared,
        "_not_enabled": "No publisher is authorised for AH, so a row typed "
                        "here cannot be published yet.",
    }, indent=2) + "\n", encoding="utf-8")
    print(f"state        : config/{STATE.name} (git-ignored)")
    print(f"\nURL: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
